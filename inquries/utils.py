"""Inquiry query helpers. Each filter takes a queryset and returns a narrower one,
so they can be combined in any order."""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Call, Escalation, Inquiry, RoutingRule, CaseAction, SmsLog
from servicedesk.models import AdminUnit
from servicedesk.models import FarmerRef


# AdminUnit and FarmerRef live in the other database (kiamisdb), and one query cannot join across
# databases. So a place filter works in two steps: find the matching IDs there, then filter our own
# tables on those IDs.


def _unit_ids(*conditions, **lookups):
    """IDs of the counties / sub-counties / wards that match, from the other database."""
    return list(
        AdminUnit.objects.filter(*conditions, **lookups).values_list("pk", flat=True)
    )


def _farmer_ids_among(qs, *conditions, **lookups):
    """Of the KIAMIS farmers who appear in qs, the IDs of those matching the conditions."""
    present = list(
        qs.filter(farmer_id__isnull=False)
        .order_by()
        .values_list("farmer_id", flat=True)
        .distinct()
    )
    found = []
    for i in range(0, len(present), 5000):  # keep each query a sensible size
        found += FarmerRef.objects.filter(
            *conditions, pk__in=present[i : i + 5000], **lookups
        ).values_list("pk", flat=True)
    return found


def all_inquiries():
    """Newest first, with related rows loaded in one query instead of one per ticket."""
    return Inquiry.objects.order_by("-pk")
    # select_related(
    #     "category",
    #     "sub_category",
    #     "commodity",
    #     "assigned_to",
    #     "farmer__county",
    #     "farmer__sub_county",
    #     "provisional_caller__county",
    #     "provisional_caller__sub_county",
    # )


def by_category(qs, category_id):
    return qs.filter(category_id=category_id)


def by_sub_category(qs, sub_category_id):
    return qs.filter(sub_category_id=sub_category_id)


def by_county(qs, county):
    """county = a name (Kisii) or a code (045)."""
    return qs.filter(
        Q(
            farmer_id__in=_farmer_ids_among(
                qs, Q(county__iexact=county) | Q(county_code=county)
            )
        )
        | Q(
            provisional_caller__county__in=_unit_ids(
                Q(name__iexact=county) | Q(code=county), level="county"
            )
        )
    )


def by_sub_county(qs, sub_county):
    """sub_county = a name or a code. Names repeat across counties, so also pass county."""
    return qs.filter(
        Q(
            farmer_id__in=_farmer_ids_among(
                qs, Q(subcounty__iexact=sub_county) | Q(subcounty_code=sub_county)
            )
        )
        | Q(
            provisional_caller__sub_county__in=_unit_ids(
                Q(name__iexact=sub_county) | Q(code=sub_county), level="sub_county"
            )
        )
    )


def by_ward(qs, ward):
    """ward = a name or a code.
    If the model has its own ward field (an inquiry's ward, which can differ from the caller's home
    ward when a farmer calls about another farm), that decides first. Only when it is empty does the
    caller's own ward count: a KIAMIS farmer's (kept as text) or a provisional caller's (an ID).
    """
    ward_ids = _unit_ids(Q(name__iexact=ward) | Q(code=ward), level="ward")
    caller_match = Q(
        farmer_id__in=_farmer_ids_among(qs, Q(ward__iexact=ward) | Q(ward_code=ward))
    ) | Q(provisional_caller__ward__in=ward_ids)
    if any(f.name == "ward" for f in qs.model._meta.concrete_fields):
        return qs.filter(Q(ward__in=ward_ids) | (Q(ward__isnull=True) & caller_match))
    return qs.filter(caller_match)


def by_farmer(qs, farmer_id):
    return qs.filter(farmer_id=farmer_id)  # KIAMIS farmer ID


def by_priority(qs, priority):
    return qs.filter(priority=priority)


def by_county_priority(qs, county, priority):
    return by_county(by_priority(qs, priority), county)


def by_subcounty_priority(qs, sub_county, priority):
    return by_sub_county(by_priority(qs, priority), sub_county)


def by_ward_priority(qs, ward, priority):
    return by_ward(by_priority(qs, priority), ward)


# ---------------------------------------------------------------------------
# Calls. by_county, by_sub_county, by_ward and by_farmer above also work on
# call querysets, because Call has the same farmer / provisional_caller fields.
# ---------------------------------------------------------------------------
PERIOD_DAYS = {"daily": 0, "weekly": 7, "monthly": 30}  # daily = today only


def all_calls():
    """Newest first, with related rows loaded in one query."""
    return Call.objects.select_related("agent", "provisional_caller").order_by(
        "-start_time"
    )


def calls_in_period(qs, period):
    """period: daily (today), weekly (last 7 days) or monthly (last 30 days)."""
    today = timezone.localdate()
    return qs.filter(
        start_time__date__gte=today - timedelta(days=PERIOD_DAYS[period]),
        start_time__date__lte=today,
    )


def calls_in_period(qs, period):
    """period: daily (today), weekly (last 7 days) or monthly (last 30 days)."""
    today = timezone.localdate()
    return qs.filter(
        start_time__date__gte=today - timedelta(days=PERIOD_DAYS[period]),
        start_time__date__lte=today,
    )


def by_agent(qs, agent_id):
    return qs.filter(agent_id=agent_id)


def by_provisional_caller(qs, provisional_caller_id):
    return qs.filter(provisional_caller_id=provisional_caller_id)


def by_caller_type(qs, caller_type):
    """farmer = found in KIAMIS, provisional = not in KIAMIS, unknown = lookup did not run."""
    if caller_type == "farmer":
        return qs.filter(farmer__isnull=False)
    if caller_type == "provisional":
        return qs.filter(provisional_caller__isnull=False)
    return qs.filter(farmer__isnull=True, provisional_caller__isnull=True)


def by_county_call(qs, county):
    return by_county(qs, county)


def by_sub_county_call(qs, sub_county):
    return by_sub_county(qs, sub_county)


def by_ward_call(qs, ward):
    return by_ward(qs, ward)


# ---------------------------------------------------------------------------
# Escalations
# ---------------------------------------------------------------------------
def all_escalations():
    return Escalation.objects.select_related("ticket", "assigned_to").order_by(
        "-assigned_at"
    )


def escalations_by_status(qs, status):
    """open / acknowledged / resolved as stored. 'overdue' also catches open or acknowledged
    escalations whose due time has passed, so it is right even if the 15-minute job is late.
    """
    if status == "overdue":
        return qs.filter(
            Q(status="overdue")
            | Q(status__in=["open", "acknowledged"], due_at__lt=timezone.now())
        )
    return qs.filter(status=status)


def escalations_by_level(qs, level):
    return qs.filter(level=level)


def escalations_by_assignee(qs, user_id):
    return qs.filter(assigned_to_id=user_id)


def escalations_by_ticket(qs, ticket_id):
    return qs.filter(ticket_id=ticket_id)


def escalations_assigned_between(qs, start=None, end=None):
    if start:
        qs = qs.filter(assigned_at__date__gte=start)
    if end:
        qs = qs.filter(assigned_at__date__lte=end)
    return qs


def escalations_due_between(qs, start=None, end=None):
    if start:
        qs = qs.filter(due_at__date__gte=start)
    if end:
        qs = qs.filter(due_at__date__lte=end)
    return qs


def escalations_by_county(qs, county):
    """county = a name (Kisii) or a code (045)."""
    return qs.filter(ticket__in=by_county(_tickets_of(qs), county))


def escalations_by_sub_county(qs, sub_county):
    """sub_county = a name or a code. Names repeat across counties, so also pass county."""
    return qs.filter(ticket__in=by_sub_county(_tickets_of(qs), sub_county))


def escalations_by_ward(qs, ward):
    """ward = a name or a code."""
    return qs.filter(ticket__in=by_ward(_tickets_of(qs), ward))


# escalations_by_county(qs, "045")
# escalations_by_sub_county(escalations_by_county(qs, "045"), "04701")
# escalations_by_ward(qs, "0721")


# ---------------------------------------------------------------------------
# Routing rules. A rule sits on one admin unit (ward, sub-county or county), so
# "in a county" means the county itself or any sub-county / ward below it.
# ---------------------------------------------------------------------------
def all_routing_rules():
    return RoutingRule.objects.select_related(
        "category", "admin_unit__parent__parent"
    ).order_by("category__name", "level", "admin_unit__name")


def rules_by_category(qs, category_id):
    return qs.filter(category_id=category_id)


def rules_by_level(qs, level):
    return qs.filter(level=level)


def rules_in_ward(qs, ward):
    return qs.filter(admin_unit__level="ward", admin_unit__name__iexact=ward)


def rules_in_sub_county(qs, sub_county):
    return qs.filter(
        Q(admin_unit__level="sub_county", admin_unit__name__iexact=sub_county)
        | Q(admin_unit__level="ward", admin_unit__parent__name__iexact=sub_county)
    )


def rules_in_county(qs, county):
    return qs.filter(
        Q(admin_unit__level="county", admin_unit__name__iexact=county)
        | Q(admin_unit__level="sub_county", admin_unit__parent__name__iexact=county)
        | Q(admin_unit__level="ward", admin_unit__parent__parent__name__iexact=county)
    )


def rules_by_officer(qs, text):
    """Matches the officer's name, email or phone number."""
    return qs.filter(
        Q(officer__icontains=text)
        | Q(officer_email__icontains=text)
        | Q(officer_phone__icontains=text)
    )


# ---------------------------------------------------------------------------
# Case actions (audit trail)
# ---------------------------------------------------------------------------
def all_case_actions():
    return CaseAction.objects.select_related("ticket", "user").order_by("-timestamp")


def actions_by_ticket(qs, ticket_id):
    return qs.filter(ticket_id=ticket_id)


def actions_by_user(qs, user_id):
    return qs.filter(user_id=user_id)


def system_actions(qs):
    """Things the system did on its own: routing, SLA flags, automatic escalation."""
    return qs.filter(user__isnull=True)


def actions_by_type(qs, action_type):
    return qs.filter(action_type=action_type)


def actions_in_period(qs, period):
    """period: daily (today), weekly (last 7 days) or monthly (last 30 days)."""
    today = timezone.localdate()
    return qs.filter(
        timestamp__date__gte=today - timedelta(days=PERIOD_DAYS[period]),
        timestamp__date__lte=today,
    )


def actions_between(qs, start=None, end=None):
    if start:
        qs = qs.filter(timestamp__date__gte=start)
    if end:
        qs = qs.filter(timestamp__date__lte=end)
    return qs


# ---------------------------------------------------------------------------
# SMS log
# ---------------------------------------------------------------------------
def all_sms_logs():
    return SmsLog.objects.order_by("-pk")
    # select_related("ticket", "sent_by")


def sms_by_status(qs, status):
    return qs.filter(status=status)


def sms_by_ticket(qs, ticket_id):
    return qs.filter(ticket_id=ticket_id)


def sms_by_phone(qs, text):
    return qs.filter(phone_number__icontains=text)


def sms_by_sender(qs, user_id):
    return qs.filter(sent_by_id=user_id)


def sms_in_period(qs, period):
    today = timezone.localdate()
    return qs.filter(
        created_at__date__gte=today - timedelta(days=PERIOD_DAYS[period]),
        created_at__date__lte=today,
    )


def sms_between(qs, start=None, end=None):
    if start:
        qs = qs.filter(created_at__date__gte=start)
    if end:
        qs = qs.filter(created_at__date__lte=end)
    return qs
