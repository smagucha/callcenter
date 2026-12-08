import re

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import ReadOnlyPasswordHashField

from .invites import send_invite
from .models import User


def _normalise_phone(raw):
    """0712345678, +254 712 345 678, 712345678 -> 254712345678"""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0"):
        digits = "254" + digits[1:]
    elif len(digits) == 9:
        digits = "254" + digits
    return digits


class PhoneMixin(forms.ModelForm):
    # Clean the number before the model's format check runs, so staff can type it any way.
    phone = forms.CharField(
        required=False,
        max_length=20,
        help_text="Any format, e.g. 0712345678. Saved as 254712345678.",
    )

    def clean_phone(self):
        phone = self.cleaned_data.get("phone", "")
        return _normalise_phone(phone) if phone else ""


class UserCreationForm(PhoneMixin):
    """No password here: the new user is emailed a link and chooses their own."""

    class Meta:
        model = User
        fields = (
            "email",
            "first_name",
            "middle_name",
            "last_name",
            "phone",
        )

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_unusable_password()
        if commit:
            user.save()
        return user


class UserChangeForm(PhoneMixin):
    password = ReadOnlyPasswordHashField(
        label="Password",
        help_text="Users choose their own password through an emailed link. To send a new link, tick "
        "the user in the list and use the 'Send set-password link' action.",
    )

    class Meta:
        model = User
        fields = "__all__"

    def clean_password(self):
        return self.initial.get("password")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = UserChangeForm
    add_form = UserCreationForm

    list_display = (
        "first_name",
        "middle_name",
        "last_name",
        "email",
        "role",
        "phone",
        "is_active",
        "last_login",
    )
    list_filter = ("role", "is_active")
    search_fields = (
        "first_name",
        "middle_name",
        "last_name",
        "email",
        "phone",
    )
    ordering = ("first_name",)
    filter_horizontal = ("groups", "user_permissions")
    # AdminUnit is in the other database: type its ID
    readonly_fields = ("last_login", "date_joined", "is_staff", "is_superuser")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Person",
            {
                "fields": (
                    "first_name",
                    "middle_name",
                    "last_name",
                    "national_id",
                    "phone",
                )
            },
        ),
        (
            "Role",
            {
                "fields": ("role",),
                "description": "The role decides what the person can do in the system. "
                "System administrators automatically get access to this admin site.",
            },
        ),
        (
            "Status",
            {
                "fields": (
                    "is_active",
                    "last_login",
                    "date_joined",
                    "is_staff",
                    "is_superuser",
                )
            },
        ),
        (
            "Django permissions (rarely needed)",
            {"classes": ("collapse",), "fields": ("groups", "user_permissions")},
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "middle_name",
                    "last_name",
                    "national_id",
                    "role",
                    "phone",
                ),
                "description": "The new user is emailed a link to choose their own password.",
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.pk == request.user.pk:
            fields += [
                "role",
                "is_active",
            ]  # you cannot demote or switch off your own account
        return fields

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:  # a new user: send the set-password email
            if send_invite(obj):
                messages.success(request, f"Invite emailed to {obj.email}.")
            else:
                messages.warning(
                    request,
                    f"{obj.name} was created, but the invite email could not be sent. "
                    "Check the mail settings, then use 'Send set-password link'.",
                )

    # ---- actions
    @admin.action(description="Send set-password link (new invite or password reset)")
    def send_invite_links(self, request, queryset):
        sent = failed = 0
        for user in queryset.filter(is_active=True):
            if send_invite(user):
                sent += 1
            else:
                failed += 1
        if sent:
            self.message_user(request, f"Sent {sent} link(s).", messages.SUCCESS)
        if failed:
            self.message_user(
                request,
                f"{failed} email(s) could not be sent. Check the mail settings.",
                messages.ERROR,
            )

    @admin.action(description="Switch off selected users (they can no longer log in)")
    def deactivate_users(self, request, queryset):
        updated = queryset.exclude(pk=request.user.pk).update(
            is_active=False
        )  # never yourself
        self.message_user(request, f"Switched off {updated} user(s).", messages.SUCCESS)

    @admin.action(description="Switch on selected users")
    def activate_users(self, request, queryset):
        self.message_user(
            request,
            f"Switched on {queryset.update(is_active=True)} user(s).",
            messages.SUCCESS,
        )

    actions = ["send_invite_links", "deactivate_users", "activate_users"]
