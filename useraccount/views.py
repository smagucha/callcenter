from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from .permissions import forbid, role_capabilities
from django.shortcuts import get_object_or_404
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from .serializers import LoginSerializer, SetPasswordSerializer
from .invites import send_invite
from .models import User
from .permissions import forbid


@api_view(["POST"])
@authentication_classes(
    []
)  # an old or broken token in the request must not block a login
@permission_classes([AllowAny])
def login_user(request):
    """
    POST /auth/login/   {"email": "jane@example.go.ke", "password": "..."}
    Returns {"access": "...", "refresh": "...", "user": {id, name, email, role, role_display, capabilities}}.
    Send the access token on every later request:  Authorization: Bearer <access>
    """
    serializer = LoginSerializer(data=request.data)
    try:
        serializer.is_valid(raise_exception=True)
    except TokenError as exc:
        raise InvalidToken(exc.args[0])
    return Response(serializer.validated_data)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def set_password(request):
    """
    POST /auth/set-password/   {"uid": "...", "token": "...", "password": "...", "confirm_password": "..."}
    The uid and token come from the link in the invite email.
    """
    serializer = SetPasswordSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response({"detail": "Your password has been set. You can now log in."})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def user_send_invite(request, user_id):
    """
    A system administrator sends a user a fresh set-password link. Use it when the first invite
    expired, or as a password reset: the administrator never sees or sets the password.
      POST /users/9/invite/
    """
    denied = forbid(request, "manage_users")
    if denied:
        return denied
    user = get_object_or_404(User, pk=user_id, is_active=True)
    sent = send_invite(user)
    return Response(
        {
            "invite_sent": sent,
            "detail": "Invite sent."
            if sent
            else "The email could not be sent. Check the mail settings.",
        },
        status=200 if sent else 502,
    )


# Create your views here.
class UserPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


@api_view(["POST"])
@permission_classes([AllowAny])
def login_user(request):
    serializer = LoginSerializer(data=request.data)
    try:
        serializer.is_valid(raise_exception=True)
    except TokenError as exc:
        raise InvalidToken(exc.args[0])
    return Response(serializer.validated_data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    """
    Who am I, and what may I do? The front end uses "capabilities" to show or hide buttons.
      GET /me/
    """
    data = dict(UserSerializer(request.user).data)
    data["capabilities"] = role_capabilities(request.user.role)
    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def user_list(request):
    """
    Staff list, mainly for choosing who to assign a ticket to.
      ?role=agent|supervisor|management|admin
      ?q=jane                         partial match on name, email or phone
      ?active=false                   include people who have been switched off (default: active only)
      ?page=2&page_size=50
    Supervisors see agents and supervisors. System administrators see everyone.
    """
    denied = forbid(request, "view_users")
    if denied:
        return denied

    p = request.query_params
    qs = User.objects.order_by("name")
    if request.user.role != User.Role.ADMIN:
        qs = qs.filter(role__in=[User.Role.AGENT, User.Role.SUPERVISOR])
    if p.get("active", "true").lower() != "false":
        qs = qs.filter(is_active=True)
    if p.get("role"):
        if p["role"] not in User.Role.values:
            return Response(
                {"detail": f"role must be one of: {', '.join(User.Role.values)}."},
                status=400,
            )
        qs = qs.filter(role=p["role"])
    if p.get("q"):
        qs = qs.filter(
            Q(name__icontains=p["q"])
            | Q(email__icontains=p["q"])
            | Q(phone__icontains=p["q"])
        )
    paginator = UserPagination()
    page = paginator.paginate_queryset(qs, request)
    return paginator.get_paginated_response(UserSerializer(page, many=True).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def user_profile(request):
    user = request.user
    return Response(
        {
            "message": "Authentication successful!",
            "user_profile": {
                "email": user.email,
                "full_name": f"{user.first_name} {user.middle_name or ''} {user.last_name}".strip(),
                "role": user.role,
                "jurisdiction": {
                    "county": user.assigned_county.name
                    if user.assigned_county
                    else None,
                    "sub_county": user.assigned_sub_county.name
                    if user.assigned_sub_county
                    else None,
                    "ward": user.assigned_ward.name if user.assigned_ward else None,
                },
            },
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def forgot_password(request):
    serializer = ForgotPasswordSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    email = serializer.validated_data["email"]
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        # Security best practice: Don't reveal if an email exists or not to prevent user enumeration
        return Response(
            {
                "message": "If a matching account exists, a password reset link has been dispatched."
            },
            status=status.HTTP_200_OK,
        )

    # Generate secure reset tokens bound to this specific user profile instance
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)

    # In a production environment, send this out via django.core.mail.send_mail()
    # Your frontend dashboard client landing URL structure will look like:
    # https://yourfrontend.com...
    reset_link = f"http://127.0.0.1:8000/useraccounts/auth/reset_password_confirm/{uidb64}/{token}/"

    # Printing link to terminal console for debugging locally
    print("\n" + "=" * 50)
    print(f"PASSWORD RESET LINK GENERATED FOR: {email}")
    print(reset_link)
    print("=" * 50 + "\n")

    return Response(
        {
            "message": "If a matching account exists, a password reset link has been dispatched."
        },
        status=status.HTTP_200_OK,
    )
    # {"email":"smagucha@gmail.com"}


@api_view(["POST"])
@permission_classes([AllowAny])
def reset_password_confirm(request, uidb64, token):
    serializer = ResetPasswordSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    uidb64 = serializer.validated_data["uidb64"]
    token = serializer.validated_data["token"]
    new_password = serializer.validated_data["new_password"]

    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is not None and default_token_generator.check_token(user, token):
        user.set_password(new_password)
        user.save()
        return Response(
            {"message": "Password has been successfully updated."},
            status=status.HTTP_200_OK,
        )

    return Response(
        {"error": "The reset link is invalid, altered, or has expired."},
        status=status.HTTP_400_BAD_REQUEST,
    )
    # {"uidb64":"MQ", "token":"dhs0xd-e7d694bba6ad109598b511ce5e9a5df8", "new_password":"P@ssWord123!"}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_password(request):
    user = request.user
    old_password = request.data.get("old_password")
    new_password = request.data.get("new_password")

    if not old_password or not new_password:
        return Response(
            {"error": "old_password and new_password are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not user.check_password(old_password):
        return Response(
            {"error": "Current password is incorrect."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if old_password == new_password:
        return Response(
            {"error": "New password must be different from the temporary one."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        validate_password(new_password, user)
    except ValidationError as e:
        return Response({"error": list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)

    user.set_password(new_password)
    user.must_change_password = False
    user.save()
    return Response({"message": "Password changed successfully."})
    # {"old_password": "P@ssWord123!","new_password": "MyNewSecurePass456!"}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout_user(request):
    """
    Accepts a refresh token and blacklists it.
    """
    refresh_token = request.data.get("refresh")
    print(refresh_token)

    if not refresh_token:
        return Response(
            {"error": "Refresh token is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        token = RefreshToken(refresh_token)
        token.blacklist()
    except TokenError:
        return Response(
            {"error": "Invalid or expired token."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        {"message": "Logged out successfully."},
        status=status.HTTP_200_OK,
    )


@api_view(["GET", "PUT", "PATCH"])
def user_detail(request, pk):
    user = get_scoped_user_or_404(request.user, pk)

    if request.method == "GET":
        return Response(UserAdminSerializer(user, context={"request": request}).data)

    serializer = UserAdminSerializer(
        user,
        data=request.data,
        partial=(request.method == "PATCH"),
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["POST"])
def user_deactivate(request, pk):
    user = get_scoped_user_or_404(request.user, pk)

    if user == request.user:
        return Response(
            {"detail": "You can't deactivate yourself."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if user.is_national_admin and not other_active_national_admin_exists(user):
        return Response(
            {"detail": "You can't deactivate the last National Admin."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    user.is_active = False
    if not user.has_usable_password():
        user.set_unusable_password()  # invalidates any outstanding invite link
        user.save(update_fields=["is_active", "password"])
    else:
        user.save(update_fields=["is_active"])
    return Response(UserAdminSerializer(user, context={"request": request}).data)


@api_view(["POST"])
def user_activate(request, pk):
    user = get_scoped_user_or_404(request.user, pk)
    user.is_active = True
    user.save(update_fields=["is_active"])
    return Response(UserAdminSerializer(user, context={"request": request}).data)


def send_invite_email(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = f"http://127.0.0.1:8000/useraccounts/auth/set-password/{uid}/{token}/"
    send_mail(
        subject="You've been invited. Set your password",
        message=(
            "An administrator has created an account for you.\n\n"
            f"Email: {user.email}\n\n"
            f"Set your password here to activate it:\n{link}\n\n"
            "This link expires in 3 days."
        ),
        from_email=None,
        recipient_list=[user.email],
        fail_silently=False,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def set_password(request):
    uid = str(request.data.get("uid", ""))
    token = str(request.data.get("token", ""))
    password = str(request.data.get("password", ""))

    try:
        user = User.objects.get(pk=urlsafe_base64_decode(uid).decode())
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None

    # Only accounts that never set a password can use an invite link
    if (
        user is None
        or user.has_usable_password()
        or not default_token_generator.check_token(user, token)
    ):
        return Response(
            {"detail": "This link is invalid or has expired."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        validate_password(password, user)
    except DjangoValidationError as e:
        return Response({"password": e.messages}, status=status.HTTP_400_BAD_REQUEST)

    user.set_password(password)
    user.is_active = True
    user.must_change_password = False
    user.save(update_fields=["password", "is_active", "must_change_password"])
    return Response({"message": "Password set. You can now log in."})


#     {
#   "uid": "Mw",
#   "token": "cabc12-8f3e...",
#   "password": "MyOwn!Passw0rd#2026"
# }


@api_view(["POST"])
def user_resend_invite(request, pk):
    user = get_scoped_user_or_404(request.user, pk)
    if user.has_usable_password():
        return Response(
            {"detail": "This user has already set a password."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    user.set_unusable_password()  # new random hash, so older links stop working
    user.save(update_fields=["password"])
    try:
        send_invite_email(user)
    except Exception:
        logger.exception("Failed to send invite email")
        return Response(
            {"detail": "Could not send the email. Try again."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return Response({"message": "Invite email sent."})


@api_view(["POST"])
@permission_classes([AllowAny])
def refresh_token(request):
    """
    Accepts a valid refresh token to issue a new short-lived access token.
    """
    return TokenRefreshView.as_view()(request._request)
