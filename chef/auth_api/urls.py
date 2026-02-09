# auth_api/urls.py (updated)
from django.urls import path
from .views import (
    SignUpView, SignInView, VerifyEmailView, LogoutView,
    PasswordResetRequestView, PasswordResetView , LogoutAllView , ActiveDevicesListView , LogoutSpecificDeviceView,
    ProfileView, VerifyNewEmailView, GoogleLoginView , ProfileCompletionView
)

urlpatterns = [
    path("signup/", SignUpView.as_view(), name="signup"),
    path("signin/", SignInView.as_view(), name="signin"),
    path("verify-email/<uidb64>/<token>/", VerifyEmailView.as_view(), name="verify-email"),
    path("logout/", LogoutView.as_view(), name="logout-single"),
    path("logout/all/", LogoutAllView.as_view(), name="logout-all"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password-reset"),
    path("password-reset-confirm/<uidb64>/<token>/", PasswordResetView.as_view(), name="password-reset-confirm"),
    path("devices/", ActiveDevicesListView.as_view(), name="active-devices"),
    path("devices/<int:pk>/", LogoutSpecificDeviceView.as_view(), name="logout-device"),
    path("profile/", ProfileView.as_view(), name="profile"),
    path("verify-new-email/<uidb64>/<token>/", VerifyNewEmailView.as_view(), name="verify-new-email"),
    path("google/login/", GoogleLoginView.as_view(), name="google-login"),
    path("profile/completion/", ProfileCompletionView.as_view(), name="profile-completion"),
]