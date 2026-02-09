# auth_api/serializers.py (updated)
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone
from datetime import timedelta
import re
from .models import UserDevice, User
from dotenv import load_dotenv
import os
load_dotenv()  

from .utils import EmailThread, is_likely_valid_email

User = get_user_model()


class SignUpSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={'input_type': 'password'}
    )
    password2 = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )

    class Meta:
        model = User
        fields = [
            'email', 'username', 'full_name', 'password', 'password2',
            'phone_number', 'city', 'diet_type',
            'age', 'weight_kg', 'height_cm'
        ]
        extra_kwargs = {
            'city': {'required': False, 'allow_blank': True},
            'full_name': {'required': True, 'allow_blank': False},
            'email': {'required': True},
            'username': {'required': True},
            'phone_number': {'required': False},
            'diet_type': {'required': False},
            'age': {'required': False},
            'weight_kg': {'required': False},
            'height_cm': {'required': False},
        }

    def validate_email(self, value):
        value = value.strip().lower()
        if not is_likely_valid_email(value):
            raise serializers.ValidationError("Invalid email address or domain.")
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("This email is already registered.")
        return value

    def validate_username(self, value):
        value = value.strip()
        if not re.match(r'^[a-zA-Z0-9_]+$', value):
            raise serializers.ValidationError("Username can only contain letters, numbers, and underscores.")
        if len(value) < 3:
            raise serializers.ValidationError("Username must be at least 3 characters.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("This username is already taken.")
        return value

    def validate_full_name(self, value):
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError("Full name must be at least 3 characters long.")
        if len(value.split()) < 2:
            raise serializers.ValidationError("Full name should contain at least first and last name.")
        return value

    def validate_phone_number(self, value):
        if not value:
            return value
        value = value.strip()
        if not re.match(r'^03\d{9}$', value):
            raise serializers.ValidationError("Phone number must be 11 digits in format: 03xxxxxxxxx")
        if User.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("This phone number is already registered.")
        return value

    def validate_city(self, value):
        if value:
            value = value.strip()
            if len(value) < 2:
                raise serializers.ValidationError("City name must be at least 2 characters.")
        return value

    def validate_age(self, value):
        if value is not None and not (12 <= value <= 100):
            raise serializers.ValidationError("Age must be between 12 and 100 years.")
        return value

    def validate_weight_kg(self, value):
        if value is not None and not (20 <= value <= 300):
            raise serializers.ValidationError("Weight must be between 20kg and 300kg.")
        return value

    def validate_height_cm(self, value):
        if value is not None and not (100 <= value <= 250):
            raise serializers.ValidationError("Height must be between 100cm and 250cm.")
        return value

    def validate_diet_type(self, value):
        if value:
            valid_diets = ['veg', 'non_veg', 'vegan', 'keto', 'balanced']
            if value not in valid_diets:
                raise serializers.ValidationError(f"Diet type must be one of: {', '.join(valid_diets)}")
        return value

    def validate(self, attrs):
        if attrs['password'] != attrs['password2']:
            raise serializers.ValidationError({"password": "Passwords do not match."})
        return attrs

    def create(self, validated_data):
        password = validated_data.pop('password')
        validated_data.pop('password2', None)

        validated_data['role'] = 'user'

        user = User(**validated_data)

        user.set_password(password)

        user.is_active = False
        user.email_verified = False

        user.save()

        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        verification_link = f"http://127.0.0.1:8000/api/auth/verify-email/{uid}/{token}/"

        html_content = render_to_string('email_verification.html', {
            'full_name': user.full_name,
            'verification_link': verification_link,
            'year': timezone.now().year,
        })

        text_content = "Please verify your email address."

        email = EmailMultiAlternatives(
            subject="Verify Your Email - Chef App",
            body=text_content,
            from_email=os.getenv('DEFAULT_FROM_EMAIL'),
            to=[user.email],
        )
        email.attach_alternative(html_content, "text/html")
        EmailThread(email).start()

        return user


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        if 'email' in attrs:
            attrs['email'] = attrs['email'].strip().lower()

        data = super().validate(attrs)

        if not self.user.email_verified:
            raise serializers.ValidationError(
                {"detail": "Please verify your email address before logging in."}
            )

        data['user'] = {
            "id": self.user.id,
            "email": self.user.email,
            "username": self.user.username,
            "full_name": self.user.full_name,
            "role": self.user.role,
        }

        return data


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        value = value.strip().lower()
        try:
            user = User.objects.get(email__iexact=value)
            if not user.is_active or not user.email_verified:
                pass
        except User.DoesNotExist:
            pass
        return value


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={'input_type': 'password'}
    )
    password2 = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )
    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)

    def validate(self, attrs):
        if attrs['password'] != attrs['password2']:
            raise serializers.ValidationError({"password": "Passwords do not match."})

        try:
            uid = force_str(urlsafe_base64_decode(attrs['uid']))
            user = User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            raise serializers.ValidationError({"detail": "Invalid reset link."})

        if not default_token_generator.check_token(user, attrs['token']):
            raise serializers.ValidationError({"detail": "Invalid or expired reset token."})

        attrs['user'] = user
        return attrs
    

class UserDeviceSerializer(serializers.ModelSerializer):
    is_current_device = serializers.SerializerMethodField()

    class Meta:
        model = UserDevice
        fields = [
            'id',
            'user_agent',
            'ip_address',
            'last_login',
            'is_current_device',
        ]
        read_only_fields = fields

    def get_is_current_device(self, obj):
        request = self.context.get('request')
        if not request:
            return False
        
        current_ua = request.META.get('HTTP_USER_AGENT', '')
        current_ip = request.META.get('REMOTE_ADDR', None)
        
        return (
            obj.user_agent == current_ua and
            obj.ip_address == current_ip
        )

class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'full_name', 'phone_number', 'city', 'age',
            'weight_kg', 'height_cm', 'diet_type', 'allergies', 'health_goal', 'profile_image', 'role'
        ]
        read_only_fields = ['id', 'role', 'email']  # email read only in profile get

class ProfileUpdateSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=False)

    class Meta:
        model = User
        fields = [
            'email', 'username', 'full_name', 'phone_number', 'city', 'age',
            'weight_kg', 'height_cm', 'diet_type', 'allergies', 'health_goal', 'profile_image'
        ]

    def validate_email(self, value):
        if value:
            value = value.strip().lower()
            if not is_likely_valid_email(value):
                raise serializers.ValidationError("Invalid email address or domain.")
        return value

    def validate_username(self, value):
        if value and value != self.instance.username:
            value = value.strip()
            if not re.match(r'^[a-zA-Z0-9_]+$', value):
                raise serializers.ValidationError("Username can only contain letters, numbers, and underscores.")
            if len(value) < 3:
                raise serializers.ValidationError("Username must be at least 3 characters.")
            if User.objects.filter(username__iexact=value).exists():
                raise serializers.ValidationError("This username is already taken.")
        return value

    def validate_phone_number(self, value):
        if value and value != self.instance.phone_number:
            value = value.strip()
            if not re.match(r'^03\d{9}$', value):
                raise serializers.ValidationError("Phone number must be 11 digits in format: 03xxxxxxxxx")
            if User.objects.filter(phone_number=value).exists():
                raise serializers.ValidationError("This phone number is already registered.")
        return value

    def validate(self, attrs):
        if 'email' in attrs and attrs['email'] != self.instance.email:
            if self.instance.last_email_changed and (timezone.now() - self.instance.last_email_changed) < timedelta(days=90):
                raise serializers.ValidationError({"email": "You can change your email only after 90 days from the last change."})
            if User.objects.filter(email__iexact=attrs['email']).exists():
                raise serializers.ValidationError({"email": "This email is already registered."})
        return attrs

    def update(self, instance, validated_data):
        new_email = validated_data.pop('email', None)
        if new_email and new_email != instance.email:
            instance.pending_email = new_email
            instance.save()

            uid = urlsafe_base64_encode(force_bytes(instance.pk))
            token = default_token_generator.make_token(instance)
            verification_link = f"http://127.0.0.1:8000/api/auth/verify-new-email/{uid}/{token}/"

            html_content = render_to_string('email_change_verification.html', {
                'full_name': instance.full_name,
                'verification_link': verification_link,
                'year': timezone.now().year,
            })

            text_content = "Please verify your new email address."

            email_obj = EmailMultiAlternatives(
                subject="Verify Your New Email - Chef App",
                body=text_content,
                from_email=os.getenv('DEFAULT_FROM_EMAIL'),
                to=[new_email],
            )
            email_obj.attach_alternative(html_content, "text/html")
            EmailThread(email_obj).start()

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance

class GoogleLoginSerializer(serializers.Serializer):
    code = serializers.CharField(required=True)


# Profile Completion Serializer
class ProfileCompletionSerializer(serializers.ModelSerializer):
    completion_percentage = serializers.SerializerMethodField()
    is_profile_complete = serializers.SerializerMethodField()
    has_profile_image = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'completion_percentage',
            'is_profile_complete',
            'has_profile_image',
            'email',           # always filled
            'username',
            'full_name',
            'phone_number',
            'city',
            'age',
            'weight_kg',
            'height_cm',
            'diet_type',
            'allergies',
            'health_goal',
            'profile_image',
        ]
        read_only_fields = fields  # we don't allow updates here

    def get_completion_percentage(self, obj):
        """
        Calculate profile completion % based on important fields
        You can adjust weights or required fields as needed
        """
        required_fields = [
            'full_name',
            'city',
            'age',
            'weight_kg',
            'height_cm',
            'diet_type',
        ]

        optional_but_nice = [
            'phone_number',
            'allergies',
            'health_goal',
            'profile_image',
        ]

        total_points = len(required_fields) * 2 + len(optional_but_nice)  # required = 2 pts, optional = 1 pt
        points = 0

        for field in required_fields:
            value = getattr(obj, field)
            if value is not None and value != "":
                points += 2

        for field in optional_but_nice:
            value = getattr(obj, field)
            if value is not None and value != "":
                points += 1

        if total_points == 0:
            return 0

        percentage = (points / total_points) * 100
        return round(percentage, 1)

    def get_is_profile_complete(self, obj):
        required = ['full_name', 'city', 'age', 'weight_kg', 'height_cm', 'diet_type']
        return all(
            getattr(obj, field) is not None and getattr(obj, field) != ""
            for field in required
        )

    def get_has_profile_image(self, obj):
        return bool(obj.profile_image)