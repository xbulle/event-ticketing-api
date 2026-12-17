from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user for the ticketing API"""

    class Role(models.TextChoices):
        ORGANIZER = "organizer", "Organizer"
        BUYER = "buyer", "Buyer"
        ADMIN = "admin", "Admin"
    
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.BUYER,
    )

    # Override AbstractUser's email uniqueness
    email = models.EmailField(unique=True)

    @property
    def is_organizer(self):
        return self.role == self.Role.ORGANIZER

    @property
    def is_buyer(self):
        return self.role == self.Role.BUYER

    @property
    def is_platform_admin(self):
        return self.role == self.Role.ADMIN or self.is_superuser

    def __str__(self):
        return self.username
