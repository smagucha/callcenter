from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from .permissions import role_capabilities

User = get_user_model()


# ------------------------------------------------------------------- login
class LoginSerializer(TokenObtainPairSerializer):
    """Email + password in; access and refresh tokens out, plus who the user is and what they may do.
    A wrong password, an unknown email and a switched-off account all give the same answer, so nobody
    can use the form to find out which emails have accounts."""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role  # the front end can read these without another call
        # token["name"] = user.name
        return token

    def validate(self, attrs):
        attrs[self.username_field] = attrs[self.username_field].strip()
        data = super().validate(
            attrs
        )  # raises 401 for bad credentials or an inactive user
        update_last_login(None, self.user)
        data["user"] = {
            "id": self.user.pk,
            # "name": self.user.name,
            "email": self.user.email,
            "role": self.user.role,
            "role_display": self.user.get_role_display(),
            "capabilities": role_capabilities(self.user.role),
        }
        return data


# ------------------------------------------------------------ creating users
class CreateUserSerializer(serializers.ModelSerializer):
    """A system administrator creates the account. There is no password field: the user is emailed
    a link and chooses their own."""

    phone = serializers.CharField(required=False, allow_blank=True, max_length=20)

    class Meta:
        model = User
        fields = [
            "first_name",
            "middle_name",
            "last_name",
            "email",
            "phone",
            "employee_no",
            "role",
        ]

    def validate_email(self, value):
        email = value.strip()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return email

    def validate_phone(self, value):
        return clean_phone(value) if value else ""  # 0712345678 -> 254712345678

    def create(self, validated_data):
        return User.objects.create_user(
            password=None, **validated_data
        )  # unusable password until they set one


# ------------------------------------------------------------- set password
class SetPasswordSerializer(serializers.Serializer):
    """Used with the link from the invite email (also for an administrator-sent reset link)."""

    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        try:
            user = User.objects.get(
                pk=force_str(urlsafe_base64_decode(attrs["uid"])), is_active=True
            )
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            raise serializers.ValidationError({"detail": "This link is not valid."})
        if not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError(
                {"detail": "This link has expired or has already been used."}
            )
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {"confirm_password": "The two passwords do not match."}
            )
        try:
            validate_password(attrs["password"], user)  # Django's strength rules
        except Exception as exc:
            raise serializers.ValidationError(
                {"password": list(getattr(exc, "messages", [str(exc)]))}
            )
        attrs["user"] = user
        return attrs

    def save(self, **kwargs):
        user = self.validated_data["user"]
        user.set_password(self.validated_data["password"])
        user.save(update_fields=["password"])  # this also uses up the link
        return user


class UserSerializer(serializers.ModelSerializer):
    role_display = serializers.CharField(source="get_role_display", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "first_name",
            "middle_name",
            "last_name",
            "email",
            "phone",
            "role",
            "role_display",
            "is_active",
        ]
        read_only_fields = fields


User = get_user_model()


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)


class ResetPasswordSerializer(serializers.Serializer):
    uidb64 = serializers.CharField(required=True, write_only=True)
    token = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
        help_text="Enter a secure, unique new password structure.",
    )

    def validate_new_password(self, value):
        try:
            # Using a blank user instance context to evaluate baseline password security rules
            validate_password(value, user=None)
        except ValidationError as error:
            raise serializers.ValidationError(list(error.messages))
        return value


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(
        required=True, write_only=True, style={"input_type": "password"}
    )

    def validate_new_password(self, value):
        try:
            validate_password(value, user=None)
        except ValidationError as error:
            raise serializers.ValidationError(list(error.messages))
        return value


class ResendEmailVerificationSerializer(serializers.Serializer):
    email = serializers.EmailField(
        required=True,
        error_messages={
            "required": "The email field cannot be blank.",
            "invalid": "Please enter a valid email address format.",
        },
    )

    def validate_email(self, value):
        """
        Normalizes the email address to lowercase format.
        """
        return value.lower().strip()
