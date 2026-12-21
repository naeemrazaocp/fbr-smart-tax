from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()


class AccountApiTests(APITestCase):
    def test_registration_creates_user_with_hashed_password(self):
        response = self.client.post(reverse("account-register"), {
            "username": "new-user",
            "email": "NEW@example.test",
            "password": "Unique-Strong-Pass-984!",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email="new@example.test")
        self.assertTrue(user.check_password("Unique-Strong-Pass-984!"))

    def test_registration_rejects_duplicate_email_case_insensitively(self):
        User.objects.create_user(username="existing", email="existing@example.test", password="Existing-Strong-984!")
        response = self.client.post(reverse("account-register"), {
            "username": "another",
            "email": "EXISTING@example.test",
            "password": "Unique-Strong-Pass-984!",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_accepts_email(self):
        User.objects.create_user(username="login-user", email="login@example.test", password="Login-Strong-Pass-984!")
        response = self.client.post(reverse("token-obtain-pair"), {
            "email": "LOGIN@example.test",
            "password": "Login-Strong-Pass-984!",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_request_sends_email_for_existing_account(self):
        User.objects.create_user(username="reset-user", email="reset@example.test", password="Reset-Strong-Pass-984!")
        response = self.client.post(reverse("password-reset-request"), {"email": "reset@example.test"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

    def test_password_reset_confirm_changes_password(self):
        user = User.objects.create_user(username="confirm-user", email="confirm@example.test", password="Old-Strong-Pass-984!")
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        response = self.client.post(reverse("password-reset-confirm"), {
            "uid": uid,
            "token": token,
            "new_password": "New-Strong-Pass-984!",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.check_password("New-Strong-Pass-984!"))


class AccountThrottleTests(APITestCase):
    @override_settings(
        REST_FRAMEWORK={
            "DEFAULT_THROTTLE_CLASSES": [
                "rest_framework.throttling.ScopedRateThrottle",
            ],
            "DEFAULT_THROTTLE_RATES": {"registration": "1/min"},
        },
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": "account-registration-throttle-tests",
            }
        },
    )
    def test_registration_is_rate_limited(self):
        cache.clear()
        headers = {"HTTP_X_FORWARDED_FOR": "203.0.113.10"}
        payload = {
            "username": "throttle-user",
            "email": "throttle@example.test",
            "password": "Unique-Strong-Pass-984!",
        }
        first = self.client.post(reverse("account-register"), payload, format="json", **headers)
        second_payload = {
            "username": "throttle-user-two",
            "email": "throttle-two@example.test",
            "password": "Unique-Strong-Pass-984!",
        }
        second = self.client.post(reverse("account-register"), second_payload, format="json", **headers)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
