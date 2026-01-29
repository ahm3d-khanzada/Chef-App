# auth_api/urls.py
from django.urls import path
from .views import (
    SignUpView, SignInView, VerifyEmailView, LogoutView,
    PasswordResetRequestView, PasswordResetView , LogoutAllView , ActiveDevicesListView , LogoutSpecificDeviceView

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
]