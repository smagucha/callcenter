import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS-MODULE", "callcenter.settings")
app = Celery("callcenter")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
