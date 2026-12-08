from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email), **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()  # they set their own through an invite link
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra[
            "role"
        ] = self.model.Role.ADMIN  # a superuser is always a system administrator
        return self.create_user(email, password, **extra)
