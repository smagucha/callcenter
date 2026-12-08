from celery import shared_task
from django.utils import timezone
from .models import Escalation


@shared_task
def mark_overdue_escalations():
    now = timezone.now()
    # find escalations past due at that arestill open or acknowledged
    overdue_qs = Escalation.objects.filter(
        due_at__lt=now,
        status__in=[Escalation.Status.OPEN, Escalation.Status.ACKNOWLEDGED],
    )
    updated_count = overdue_qs.update(status=Escalation.Status.OVERDUE)
    return f"MARKED{updated_count} escalation as overdue"
