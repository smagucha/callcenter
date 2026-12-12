from django.apps import AppConfig


class InquriesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "inquries"

    def ready(self):
        import inquries.signals  # noqa: F401
