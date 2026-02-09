# auth_api/models.py (updated)
from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator

class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if not password:
            raise ValueError("Superuser must have a password.")
        return self.create_user(email, password, **extra_fields)

class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=150, unique=True)
    full_name = models.CharField(max_length=150)

    phone_number = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        null=True,
        validators=[
            RegexValidator(
                regex=r'^03\d{9}$',
                message="Phone number must be in Pakistani format: 03xxxxxxxxx (11 digits)"
            )
        ],
        help_text="Unique Pakistani mobile number"
    )
    
    city = models.CharField(max_length=100, blank=True, null=True)

    age = models.PositiveIntegerField(blank=True, null=True)
    weight_kg = models.FloatField(blank=True, null=True)
    height_cm = models.FloatField(blank=True, null=True)

    DIET_CHOICES = [
        ("veg", "Vegetarian"), ("non_veg", "Non-Vegetarian"),
        ("vegan", "Vegan"), ("keto", "Keto"), ("balanced", "Balanced"),
    ]
    diet_type = models.CharField(max_length=20, choices=DIET_CHOICES, blank=True, null=True)

    allergies = models.TextField(blank=True, null=True)
    health_goal = models.CharField(max_length=100, blank=True, null=True)

    ROLE_CHOICES = [
        ("user", "User"), 
        ("admin", "Admin"),
        ]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="user")

    is_active = models.BooleanField(default=False)  # inactive until email verified
    email_verified = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    profile_image = models.ImageField(upload_to='profiles/', blank=True, null=True)
    last_email_changed = models.DateTimeField(null=True, blank=True)
    pending_email = models.EmailField(blank=True, null=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username", "full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.email})"

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        ordering = ['-date_joined']

class UserDevice(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='devices')
    user_agent = models.TextField()  # Browser/OS info
    ip_address = models.GenericIPAddressField(null=True)
    fingerprint = models.CharField(max_length=64, unique=True)  # SHA256 hash
    last_login = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'fingerprint')  # Unique per user-device