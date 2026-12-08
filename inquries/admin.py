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
    Feedback
)


admin.site.register(Commodity)
admin.site.register(Category)
admin.site.register(SubCategory)
admin.site.register(SubSubCategory)
admin.site.register(RoutingRule)
admin.site.register(Inquiry)
admin.site.register(CaseAction)
admin.site.register(Escalation)
admin.site.register(SmsLog)
admin.site.register(Feedback)


@admin.register(Call)
class CallAdmin(admin.ModelAdmin):
    list_display = ("phone_number", "agent", "direction", "farmer", "provisional_caller")  # Replace with actual Call fields
    list_filter = ("phone_number", "agent", "direction", "farmer", "provisional_caller")
    search_fields = ("phone_number", "agent", "direction", "farmer", "provisional_caller")
