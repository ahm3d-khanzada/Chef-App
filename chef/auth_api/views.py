# auth_api/views.py (updated)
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

from .serializers import SignUpSerializer, CustomTokenObtainPairSerializer, PasswordResetRequestSerializer, PasswordResetSerializer , UserDeviceSerializer, ProfileSerializer, ProfileUpdateSerializer, GoogleLoginSerializer , ProfileCompletionSerializer
from .models import User ,UserDevice
from .utils import EmailThread, blacklist_device_tokens
from django.contrib.auth.signals import user_logged_in
import os
import requests
import urllib.request
from django.core.files.base import ContentFile
import random

class SignUpView(generics.CreateAPIView):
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
        if response.status_code == 200:
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            user = serializer.user
            user_logged_in.send(sender=self.__class__, request=request, user=user)

        return response

class VerifyEmailView(APIView):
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

class LogoutView(APIView):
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
    permission_classes = [AllowAny]
    serializer_class = PasswordResetRequestSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        try:
            user = User.objects.get(email__iexact=email)
            if user.is_active and user.email_verified:
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                token = default_token_generator.make_token(user)
                print(uid, token)  # For debugging purposes
                reset_link = f"http://127.0.0.1:8000/api/auth/password-reset-confirm/{uid}/{token}/"

                html_content = render_to_string('password_reset.html', {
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
                EmailThread(email_obj).start()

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
        return UserDevice.objects.filter(user=self.request.user).order_by('-last_login')
    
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

        current_ua = request.META.get('HTTP_USER_AGENT', '')
        current_ip = request.META.get('REMOTE_ADDR', None)
        if device.user_agent == current_ua and device.ip_address == current_ip:
            return Response(
                {"detail": "Cannot logout current device via this endpoint. Use /logout/ for current session."},
                status=status.HTTP_400_BAD_REQUEST
            )

        blacklisted_count = blacklist_device_tokens(device)

        device.delete()

        return Response({
            "detail": f"Successfully logged out from that device. {blacklisted_count} token(s) blacklisted."
        }, status=status.HTTP_200_OK)

class ProfileView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user

    def get_serializer_class(self):
        if self.request.method == 'PATCH':
            return ProfileUpdateSerializer
        return ProfileSerializer

class VerifyNewEmailView(APIView):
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
            if user.pending_email:
                user.email = user.pending_email
                user.pending_email = None
                user.email_verified = True
                user.last_email_changed = timezone.now()
                user.save()
                return Response(
                    {"message": "Email changed successfully!"},
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {"detail": "No pending email change."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        return Response(
            {"detail": "Invalid or expired verification token."},
            status=status.HTTP_400_BAD_REQUEST,
        )

class GoogleLoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = GoogleLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data['code']

        token_url = 'https://oauth2.googleapis.com/token'
        data = {
            'code': code,
            'client_id': os.getenv('GOOGLE_CLIENT_ID'),
            'client_secret': os.getenv('GOOGLE_CLIENT_SECRET'),
            'redirect_uri': 'http://127.0.0.1:8000/',  # Adjust to your actual redirect URI
            'grant_type': 'authorization_code'
        }
        response = requests.post(token_url, data=data)
        if response.status_code != 200:
            return Response({"detail": "Invalid code."}, status=status.HTTP_400_BAD_REQUEST)

        tokens = response.json()
        access_token = tokens['access_token']

        userinfo_url = 'https://www.googleapis.com/oauth2/v1/userinfo'
        headers = {'Authorization': f'Bearer {access_token}'}
        user_response = requests.get(userinfo_url, headers=headers)
        user_data = user_response.json()

        email = user_data['email']
        full_name = user_data.get('name', '')
        profile_pic = user_data.get('picture', None)

        try:
            user = User.objects.get(email=email)
            if not user.email_verified:
                user.email_verified = True
                user.is_active = True
                user.save()
        except User.DoesNotExist:
            username = email.split('@')[0]
            original_username = username
            count = 1
            while User.objects.filter(username=username).exists():
                username = f"{original_username}{count}"
                count += 1
            user = User.objects.create(
                email=email,
                username=username,
                full_name=full_name,
                email_verified=True,
                is_active=True,
                role='user'
            )
            if profile_pic:
                response = urllib.request.urlopen(profile_pic)
                user.profile_image.save(f"{user.username}.jpg", ContentFile(response.read()))
                user.save()

        refresh = RefreshToken.for_user(user)
        return Response({
            'refresh': str(refresh),
            'access': str(refresh.access_token),
            'user': {
                "id": user.id,
                "email": user.email,
                "username": user.username,
                "full_name": user.full_name,
                "role": user.role,
            }
        })
    
    # auth_api/views.py

class ProfileCompletionView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ProfileCompletionSerializer

    def get_object(self):
        return self.request.user