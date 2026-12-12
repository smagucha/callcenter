# users/urls.py
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView, TokenVerifyView

from . import views

urlpatterns = [
    path("auth/login/", views.login_user, name="login"),  # use your current path here
    path("auth/forgot_password/", views.forgot_password, name="forgot_password"),
    path("auth/change_password/", views.change_password, name="change_password"),
    path(
        "auth/reset_password_confirm/<str:uidb64>/<str:token>/",
        views.reset_password_confirm,
        name="reset_password_confirm",
    ),
    path("auth/logout/", views.logout_user, name="logout"),
    path("auth/set_password/", views.set_password, name="set-password"),
    path(
        "users/<int:pk>/resend-invite/",
        views.user_resend_invite,
        name="user-resend-invite",
    ),
    path("userprofile/", views.me),
    path("refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("verify-token/", TokenVerifyView.as_view(), name="token_verify"),
    path("user_detail/<int:pk>/", views.user_detail, name="user_detail"),
    path("deactivate_user/<int:pk>/", views.user_deactivate, name="deactivate_user"),
    path("activate_user/<int:pk>/", views.user_activate, name="activate_user"),
    path(
        "auth/set-password/<str:uid>/<str:token>/",
        views.set_password,
        name="set-password",
    ),
    path("users/", views.user_list),
]
