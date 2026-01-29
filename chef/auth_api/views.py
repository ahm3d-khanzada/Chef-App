from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken, OutstandingToken, BlacklistedToken
from rest_framework_simplejwt.exceptions import TokenError

from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.encoding import force_str, force_bytes
from django.template.loader import render_to_string
from django.utils import timezone
from django.core.mail import EmailMultiAlternatives

from .serializers import SignUpSerializer, CustomTokenObtainPairSerializer, PasswordResetRequestSerializer, PasswordResetSerializer , UserDeviceSerializer
from .models import User ,UserDevice
from .utils import EmailThread
from django.contrib.auth.signals import user_logged_in

class SignUpView(generics.CreateAPIView):
    """
    Register a new user and send email verification link
    """
    serializer_class = SignUpSerializer
    permission_classes = [AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        return Response(
            {
                "message": "Account created successfully!",
                "detail": "Please check your email and click the verification link to activate your account.",
                "email": user.email,
            },
            status=status.HTTP_201_CREATED,
        )



class SignInView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:  # Successful login
            # Get user (from serializer or request)
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)  # Already done in super, but safe
            user = serializer.user  # From CustomTokenObtainPairSerializer
            
            # Send the user_logged_in signal
            user_logged_in.send(sender=self.__class__, request=request, user=user)

        return response


class VerifyEmailView(APIView):
    """
    Verify email using uidb64 + token from email link
    """
    permission_classes = [AllowAny]

    def get(self, request, uidb64, token, *args, **kwargs):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {"detail": "Invalid or malformed verification link."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if default_token_generator.check_token(user, token):
            if not user.email_verified:
                user.is_active = True
                user.email_verified = True
                user.save(update_fields=["is_active", "email_verified"])

            return Response(
                {
                    "message": "Email verified successfully!",
                    "detail": "You can now log in with your credentials.",
                    "email": user.email,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {"detail": "Invalid or expired verification token."},
            status=status.HTTP_400_BAD_REQUEST,
        )


# ────────────────────────────────────────────────
# Logout (blacklist refresh token)
# ────────────────────────────────────────────────
class LogoutView(APIView):
    """
    Blacklist the refresh token → logs user out from this device
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh = request.data.get("refresh")

        if not refresh:
            return Response(
                {"detail": "Refresh token is required in the request body."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            token = RefreshToken(refresh)
            token.blacklist()

            return Response(
                {"detail": "Successfully logged out."},
                status=status.HTTP_205_RESET_CONTENT,
            )

        except TokenError as e:
            return Response(
                {"detail": f"Invalid or expired refresh token: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


# Logout from all devices (stronger logout)
class LogoutAllView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            tokens = OutstandingToken.objects.filter(user_id=request.user.id)
            for token in tokens:
                BlacklistedToken.objects.get_or_create(token=token)

            UserDevice.objects.filter(user=request.user).delete()

            return Response(
                {"detail": "Logged out from all devices successfully."},
                status=status.HTTP_205_RESET_CONTENT,
            )
        except Exception as e:
            return Response(
                {"detail": f"Error: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class PasswordResetRequestView(APIView):
    """
    Request password reset: send email with reset link if user exists
    """
    permission_classes = [AllowAny]
    serializer_class = PasswordResetRequestSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        try:
            user = User.objects.get(email__iexact=email)
            if user.is_active and user.email_verified:
                # Generate token and uid
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                token = default_token_generator.make_token(user)
                reset_link = f"http://127.0.0.1:8000/api/auth/password-reset-confirm/{uid}/{token}/"

                html_content = render_to_string('password_reset.html', {  # Assume you have this template
                    'full_name': user.full_name,
                    'reset_link': reset_link,
                    'year': timezone.now().year,
                })

                text_content = "Please reset your password using the link below."

                email_obj = EmailMultiAlternatives(
                    subject="Reset Your Password - Chef App",
                    body=text_content,
                    from_email="Chef App <no-reply@chefapp.com>",
                    to=[user.email],
                )
                email_obj.attach_alternative(html_content, "text/html")
                EmailThread(email_obj).start()  # Send asynchronously

            # Always return success message for security (don't reveal if email exists)
            return Response(
                {"message": "If an account exists with this email, a password reset link has been sent."},
                status=status.HTTP_200_OK
            )
        except User.DoesNotExist:
            return Response(
                {"message": "If an account exists with this email, a password reset link has been sent."},
                status=status.HTTP_200_OK
            )


class PasswordResetView(APIView):
    """
    Confirm password reset using uidb64 + token and set new password
    """
    permission_classes = [AllowAny]
    serializer_class = PasswordResetSerializer

    def post(self, request, uidb64, token, *args, **kwargs):
        data = request.data.copy()
        data['uid'] = uidb64
        data['token'] = token

        serializer = self.serializer_class(data=data)
        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data['user']
        user.set_password(serializer.validated_data['password'])
        user.save()

        return Response(
            {"message": "Password reset successfully! You can now log in with your new password."},
            status=status.HTTP_200_OK
        )
    
class ActiveDevicesListView(generics.ListAPIView):

    permission_classes = [IsAuthenticated]
    serializer_class = UserDeviceSerializer

    def get_queryset(self):
        # Only show devices of the current user, ordered by most recent
        return UserDevice.objects.filter(user=self.request.user).order_by('-last_login')
    
# auth_api/views.py

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from .models import UserDevice
from .utils import blacklist_device_tokens

class LogoutSpecificDeviceView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk, *args, **kwargs):
        try:
            device = UserDevice.objects.get(id=pk, user=request.user)
        except UserDevice.DoesNotExist:
            return Response(
                {"detail": "Device not found or not yours."},
                status=status.HTTP_404_NOT_FOUND
            )

        # Optional: Block if trying to logout current device
        current_ua = request.META.get('HTTP_USER_AGENT', '')
        current_ip = request.META.get('REMOTE_ADDR', None)
        if device.user_agent == current_ua and device.ip_address == current_ip:
            return Response(
                {"detail": "Cannot logout current device via this endpoint. Use /logout/ for current session."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Blacklist related tokens
        blacklisted_count = blacklist_device_tokens(device)

        # Delete the device record (clean up)
        device.delete()

        return Response({
            "detail": f"Successfully logged out from that device. {blacklisted_count} token(s) blacklisted."
        }, status=status.HTTP_200_OK)