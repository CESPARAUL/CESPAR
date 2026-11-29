from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models

from apps.core.models import TimeStampedModel, UUIDModel


class UserManager(BaseUserManager):
    """Users log in with email, not username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address.")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("email_verified", True)
        extra_fields.setdefault("role", User.Role.ADMIN)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, UUIDModel, TimeStampedModel):
    """CESPAR account — researchers requesting data, and admins who review
    those requests. `role` is a plain flag rather than Django's group/perm
    system since there are exactly two kinds of account here."""

    class Role(models.TextChoices):
        RESEARCHER = "RESEARCHER", "Researcher"
        ADMIN = "ADMIN", "Admin"

    email = models.EmailField(unique=True, db_index=True)
    name = models.CharField(max_length=200)
    institution = models.CharField(max_length=200, blank=True, null=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True, null=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.RESEARCHER)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    email_verified = models.BooleanField(
        default=False, help_text="Email has been verified via OTP."
    )

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} <{self.email}>"


class UserAvatar(TimeStampedModel):
    """A user's profile picture, stored in the database as a small JPEG.

    Kept out of MEDIA_ROOT on purpose: Render's disk is wiped on every
    deploy/restart (and media isn't served at all when DEBUG is off), so
    file-based avatars 404'd on the live site. `version` goes in the URL
    so browsers can cache an image forever and still pick up a new one."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="avatar_image")
    data = models.BinaryField()
    content_type = models.CharField(max_length=50, default="image/jpeg")
    version = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"Avatar for {self.user}"


class EmailOTP(TimeStampedModel):
    """One-time 6-digit numeric code, scoped to a `purpose` so an email-
    verification code can't double as a password-reset code or vice versa."""

    class Purpose(models.TextChoices):
        EMAIL_VERIFY = "EMAIL_VERIFY", "Email verification"
        PASSWORD_RESET = "PASSWORD_RESET", "Password reset"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="email_otps")
    purpose = models.CharField(max_length=20, choices=Purpose.choices, default=Purpose.EMAIL_VERIFY)
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "purpose", "is_used", "-created_at"])]

    def __str__(self):
        return f"OTP for {self.user.email}"
