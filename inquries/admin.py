from django.contrib import admin
from .models import (
    Commodity,
    Category,
    SubCategory,
    SubSubCategory,
    RoutingRule,
    Call,
    Inquiry,
    CaseAction,
    Escalation,
    SmsLog,
    Feedback,
)


admin.site.register(Commodity)
admin.site.register(Category)
admin.site.register(SubCategory)
admin.site.register(SubSubCategory)
admin.site.register(RoutingRule)
# admin.site.register(Inquiry)
admin.site.register(CaseAction)
admin.site.register(Escalation)
admin.site.register(SmsLog)
admin.site.register(Feedback)


@admin.register(Call)
class CallAdmin(admin.ModelAdmin):
    list_display = (
        "phone_number",
        "agent",
        "direction",
        "farmer",
        "provisional_caller",
    )  # Replace with actual Call fields
    list_filter = ("phone_number", "agent", "direction", "farmer", "provisional_caller")
    search_fields = (
        "phone_number",
        "agent",
        "direction",
        "farmer",
        "provisional_caller",
    )


"""
Admin for Inquiry (paste into admin.py, replacing the current InquiryAdmin).

Why the old one failed: ?q=closed searches every field in search_fields with "icontains", and a
ForeignKey cannot be searched that way (search_fields = [..., "farmer", ...] or "ward" etc.).
Search a text field of the related table instead (category__name), or the ticket's own text fields.

Two more rules for this project: the admin must never JOIN into the other database (so no
"farmer__full_name" or "ward__name" in search_fields, list_filter, list_display or ordering), and
farmers / wards must be typed by ID (raw_id_fields), not picked from a dropdown of thousands.
"""


_COLUMNS = {f.name for f in Inquiry._meta.concrete_fields}


def _present(*names):
    """Only the fields this model really has, so one missing field cannot stop the admin loading."""
    return tuple(n for n in names if n in _COLUMNS)


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    list_display = (
        "ticket_no",
        "category",
        "priority",
        "status",
        "caller",
        "assigned_to",
        "created_at",
        "overdue",
    )
    list_filter = _present("status", "priority", "category", "escalation_level")
    list_select_related = _present(
        "category", "sub_category", "assigned_to"
    )  # local tables only
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

    # Text fields of this table, and of related tables that are in OUR database. Never a bare
    # foreign key, and nothing that reaches farmers or admin units (they are in kiamisdb).
    search_fields = (
        "ticket_no",
        "description",
        "status",
        "priority",
        "category__name",
        "sub_category__name",
        "provisional_caller__full_name",
        "provisional_caller__phone_number",
    )

    raw_id_fields = _present(
        "call",
        "farmer",
        "provisional_caller",
        "ward",
        "commodity",
        "assigned_to",
        "created_by",
    )
    readonly_fields = _present(
        "ticket_no",
        "created_at",
        "updated_at",
        "resolved_at",
        "closed_at",
        "first_response_due",
        "resolution_due",
        "first_response_at",
        "overdue_alerted_at",
    )

    @admin.display(description="Caller")
    def caller(self, obj):
        # the KIAMIS farmer is shown by ID: looking up the name would be one query per row
        return obj.farmer_id or (
            f"PENDING-{obj.provisional_caller_id}" if obj.provisional_caller_id else "-"
        )

    @admin.display(boolean=True, description="Overdue")
    def overdue(self, obj):
        return obj.is_overdue

    def get_search_results(self, request, queryset, search_term):
        results, may_have_duplicates = super().get_search_results(
            request, queryset, search_term
        )
        # a KIAMIS farmer ID typed exactly also finds that farmer's tickets
        return results | queryset.filter(farmer_id=search_term), may_have_duplicates
