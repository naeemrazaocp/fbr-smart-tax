from django.urls import path
from .views import (
    EmailTokenObtainPairView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegistrationView,
)

urlpatterns = [
    path("register/", RegistrationView.as_view(), name="account-register"),
    path("token/", EmailTokenObtainPairView.as_view(), name="token-obtain-pair"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
]
