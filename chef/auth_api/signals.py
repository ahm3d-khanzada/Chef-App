from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils import timezone
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from .models import UserDevice
from .utils import EmailThread
import hashlib

@receiver(user_logged_in)
def notify_new_device(sender, request, user, **kwargs):
    # Get device info
    user_agent = request.META.get('HTTP_USER_AGENT', '')
    ip_address = request.META.get('REMOTE_ADDR', None)
    # Strengthen detection: Create a unique device fingerprint (hash)
    device_fingerprint = hashlib.sha256(f"{user_agent}{ip_address}".encode()).hexdigest()

    # Check if this device fingerprint is new
    device_exists = UserDevice.objects.filter(user=user, fingerprint=device_fingerprint).exists()
    if not device_exists:
        # Save new device
        UserDevice.objects.create(
            user=user,
            user_agent=user_agent,
            ip_address=ip_address,
            fingerprint=device_fingerprint
        )
        
        device_info = f"User Agent: {user_agent}, IP: {ip_address}"
        html_content = render_to_string('new_device_login.html', {
            'full_name': user.full_name,
            'device_info': device_info,
            'login_time': timezone.now(),
            'year': timezone.now().year,
        })
        text_content = f"A new device has logged into your account: {device_info} at {timezone.now()}."
        email = EmailMultiAlternatives(
            subject="New Device Login Detected - Chef App",
            body=text_content,
            from_email="Chef App <no-reply@chefapp.com>",
            to=[user.email],
        )
        email.attach_alternative(html_content, "text/html")
        EmailThread(email).start()  # Async send