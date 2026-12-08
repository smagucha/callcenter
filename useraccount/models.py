# =====================================================================
# user (custom model: set AUTH_USER_MODEL = "useraccount.User" before the first migrate)
# =====================================================================
from django.contrib.auth.models import AbstractBaseUser
from django.db import models
from .managers import UserManager
from django.contrib.auth.models import PermissionsMixin
from phonenumber_field.modelfields import PhoneNumberField
from django.utils import timezone


class User(AbstractBaseUser, PermissionsMixin):
    """What each role may do is decided in permissions.py (CAPABILITIES)."""

    class Role(models.TextChoices):
        AGENT = "agent", "Call centre agent"
        SUPERVISOR = "supervisor", "Supervisor"
        MANAGEMENT = "management", "Ministry management"
        ADMIN = "admin", "System administrator"

    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=150, blank=False)
    middle_name = models.CharField(
        max_length=150, null=True, blank=True, verbose_name="Middle Name"
    )
    last_name = models.CharField(max_length=150, blank=False)
    national_id = models.CharField(
        max_length=20, unique=True, verbose_name="National ID"
    )
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.AGENT, db_index=True
    )
    phone = PhoneNumberField(unique=True, region="KE")
    is_active = models.BooleanField(
        default=True
    )  # switch off instead of deleting a leaver
    is_staff = models.BooleanField(default=False)  # can open the Django admin site
    date_joined = models.DateTimeField(default=timezone.now)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = [
        "first_name",
        "middle_name",
        "last_name",
        "phone",
    ]
    objects = UserManager()

    class Meta:
        ordering = ["first_name"]

    def __str__(self):
        return self.first_name or self.email

    def save(self, *args, **kwargs):
        # system administrators get the Django admin; nobody else becomes a superuser by accident
        if self.is_superuser:
            self.role = self.Role.ADMIN
        if self.role == self.Role.ADMIN:
            self.is_staff = self.is_superuser = True
        super().save(*args, **kwargs)

    # ---- what this user may do
    def can(self, capability):
        from .permissions import can

        return can(self, capability)

    @property
    def capabilities(self):
        from .permissions import role_capabilities

        return role_capabilities(self.role)
    @property
    def short_full_name(self):
        parts = [self.first_name, self.last_name]
        name = " ".join(part.strip() for part in parts if part)
        return name or None

    is_agent = property(lambda self: self.role == self.Role.AGENT)
    is_supervisor = property(lambda self: self.role == self.Role.SUPERVISOR)
    is_management = property(lambda self: self.role == self.Role.MANAGEMENT)
    is_system_admin = property(lambda self: self.role == self.Role.ADMIN)
