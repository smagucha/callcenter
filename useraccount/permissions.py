"""
Who may do what.

Four roles (User.role):
  agent        Call centre agent       receives calls, views farmer profiles, logs and categorises
                                       inquiries, resolves or escalates them. Sees only their own work.
  supervisor   Supervisor              monitors queues, reassigns cases, reviews quality and agent
                                       performance. Sees everything, and can do an agent's work.
  management   Ministry management    read-only dashboards for planning and early warning. Sees
                                       trends and tickets, but callers' names and numbers are hidden.
  admin        System administrator    manages users, categories, routing, integrations and security.

The table below is the one place that decides it. To change what a role may do, edit it here.
"""
from django.db.models import Q

# ---- every capability, with the roles that have it ---------------------------------------------
AGENT, SUPERVISOR, MANAGEMENT, ADMIN = "agent", "supervisor", "management", "admin"

CAPABILITIES = {
    # taking calls and looking people up
    "receive_calls": {AGENT, SUPERVISOR, ADMIN},
    "view_farmers": {AGENT, SUPERVISOR, ADMIN},  # farmer profiles, search, numbers
    # working on cases
    "log_inquiries": {AGENT, SUPERVISOR, ADMIN},  # create / edit inquiries and callers
    "handle_cases": {
        AGENT,
        SUPERVISOR,
        ADMIN,
    },  # change status, add notes, record feedback
    "escalate": {AGENT, SUPERVISOR, ADMIN},
    "reassign_cases": {SUPERVISOR, ADMIN},
    "send_sms": {AGENT, SUPERVISOR, ADMIN},
    "verify_registrations": {SUPERVISOR, ADMIN},  # mark a caller registered / rejected
    "edit_farmer_contacts": {
        SUPERVISOR,
        ADMIN,
    },  # change or delete a farmer's saved numbers
    # looking at things (scoped by the functions below)
    "view_inquiries": {AGENT, SUPERVISOR, MANAGEMENT, ADMIN},
    "view_escalations": {AGENT, SUPERVISOR, MANAGEMENT, ADMIN},
    "view_calls": {AGENT, SUPERVISOR, MANAGEMENT, ADMIN},
    "view_quality": {
        SUPERVISOR,
        MANAGEMENT,
        ADMIN,
    },  # audit trail, feedback, performance
    "view_reports": {
        SUPERVISOR,
        MANAGEMENT,
        ADMIN,
    },  # dashboards (for when they are built)
    "view_sms_log": {SUPERVISOR, ADMIN},
    "view_users": {SUPERVISOR, ADMIN},  # to pick who to assign a case to
    "manage_feedback": {SUPERVISOR, ADMIN},  # correct or delete feedback
    # configuration and security
    "manage_users": {ADMIN},
    "manage_config": {ADMIN},  # categories, SLA targets, routing rules
    "manage_integrations": {ADMIN},  # phone system, SMS gateway, KIAMIS link
}

ALL_CAPABILITIES = frozenset(CAPABILITIES)


def role_capabilities(role):
    return sorted(c for c, roles in CAPABILITIES.items() if role in roles)


def can(user, capability):
    if capability not in ALL_CAPABILITIES:
        raise ValueError(
            f"Unknown capability: {capability}"
        )  # catches typos in the views
    return bool(
        getattr(user, "is_authenticated", False)
        and getattr(user, "is_active", False)
        and getattr(user, "role", None) in CAPABILITIES[capability]
    )


def forbid(request, *capabilities):
    """None if the user has at least one of the capabilities, otherwise a 403 response to return."""
    if any(can(request.user, c) for c in capabilities):
        return None
    from rest_framework.response import Response

    role = getattr(request.user, "role", "unknown")
    return Response(
        {"detail": f"Your role ({role}) is not allowed to do this."}, status=403
    )


# ---- what each role gets to see ----------------------------------------------------------------
def scope_inquiries(qs, user):
    """Agents see their own tickets (the ones they created or that are assigned to them);
    everyone else sees all."""
    if getattr(user, "role", None) == AGENT:
        return qs.filter(Q(created_by=user) | Q(assigned_to=user))
    return qs


def scope_calls(qs, user):
    return qs.filter(agent=user) if getattr(user, "role", None) == AGENT else qs


def scope_escalations(qs, user):
    if getattr(user, "role", None) == AGENT:
        return qs.filter(
            Q(assigned_to=user)
            | Q(ticket__created_by=user)
            | Q(ticket__assigned_to=user)
        )
    return qs


def can_see_ticket(user, ticket):
    from .models import Inquiry

    return scope_inquiries(Inquiry.objects.filter(pk=ticket.pk), user).exists()


# ---- privacy for ministry management ------------------------------------------------------------
def hides_callers(user):
    """Management sees trends, not who the callers are."""
    return getattr(user, "role", None) == MANAGEMENT


def mask_phone(number):
    number = str(number or "")
    return "*" * max(len(number) - 3, 0) + number[-3:]
