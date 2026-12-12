from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Call, FarmerRef, ProvisionalCaller


@receiver(post_save, sender=Call)
def attach_caller_to_call(sender, instance, created, **kwargs):
    # Only run on newly created calls, and skip if a caller is already attached
    if not created or instance.farmer_id or instance.provisional_caller_id:
        return

    phone = (instance.phone_number or "").strip()
    if not phone:
        return

    # Build format variants (e.g. 254712345678, +254712345678, 0712345678)
    digits = phone.lstrip("+")
    if digits.startswith("254") and len(digits) == 12:
        local_phone = "0" + digits[3:]
        intl_phone = digits
    elif digits.startswith("0") and len(digits) == 10:
        local_phone = digits
        intl_phone = "254" + digits[1:]
    else:
        local_phone = phone
        intl_phone = digits

    variants = list({phone, intl_phone, f"+{intl_phone}", local_phone})

    # Adjust 'phone_number' below if FarmerRef / ProvisionalCaller uses a different field name
    farmer = FarmerRef.objects.filter(phone__in=variants).first()
    if farmer:
        Call.objects.filter(pk=instance.pk).update(farmer=farmer)
        return

    provisional = ProvisionalCaller.objects.filter(phone_number__in=variants).first()
    if not provisional:
        provisional = ProvisionalCaller.objects.create(phone_number=intl_phone)

    Call.objects.filter(pk=instance.pk).update(provisional_caller=provisional)
