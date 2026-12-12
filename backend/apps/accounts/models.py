from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Platform user. Tenant access is granted through explicit memberships."""
    email = models.EmailField(unique=True)
    phone_number = models.CharField(max_length=32, blank=True)

    REQUIRED_FIELDS = ["email"]

    def __str__(self):
        return self.email
