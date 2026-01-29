# utils.py  (or wherever you keep utilities)
import dns.resolver
from django.core.mail import EmailMessage
import threading

from rest_framework_simplejwt.tokens import OutstandingToken, BlacklistedToken
from django.utils import timezone
from datetime import timedelta

def blacklist_device_tokens(device):

    # Approximate time window: last_login ± 1 day (adjust as needed)
    time_window_start = device.last_login - timedelta(days=1)
    time_window_end = device.last_login + timedelta(days=1)

    tokens = OutstandingToken.objects.filter(
        user=device.user,
        created_at__gte=time_window_start,
        created_at__lte=time_window_end
    )

    count = 0
    for token in tokens:
        BlacklistedToken.objects.get_or_create(token=token)
        count += 1

    return count

class EmailThread(threading.Thread):
    def __init__(self, email):
        super().__init__()
        self.email = email

    def run(self):
        try:
            self.email.send(fail_silently=False)
        except Exception as e:
            # In production → log this error (don't just swallow it)
            print(f"Email sending failed: {e}")


class Util:
    @staticmethod
    def send_email(data):
        """Async email sending utility"""
        email = EmailMessage(
            subject=data['email_subject'],
            body=data['email_body'],
            from_email=None,  # uses DEFAULT_FROM_EMAIL
            to=[data['to_email']],
        )
        # Optional: add html_message if you have HTML version
        # email.content_subtype = "html"
        EmailThread(email).start()


def has_valid_mx_record(domain: str) -> bool:
    """Check if domain has at least one MX record"""
    try:
        answers = dns.resolver.resolve(domain, 'MX')
        return len(answers) > 0
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.Timeout):
        return False
    except Exception:
        return False


def is_likely_valid_email(email: str) -> bool:
    """Basic syntax + MX check"""
    if '@' not in email:
        return False
    try:
        _, domain = email.rsplit('@', 1)
        return has_valid_mx_record(domain)
    except Exception:
        return False