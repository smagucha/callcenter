from django.contrib import admin
from .models import (
    AdminUnit,
    FarmerRef,
    FarmerPhone,
    ProvisionalCaller,
)

admin.site.register(AdminUnit)
admin.site.register(FarmerRef)
admin.site.register(FarmerPhone)
admin.site.register(ProvisionalCaller)
