from django.urls import path

from . import views

urlpatterns = [
    path("inquiries/", views.inquiry_list),
    path("calls/latest/", views.call_list),
    path("calls/<int:pk>/", views.call_detail, name="call-detail"),
    path("escalations/", views.escalation_list),
    path("escalations/<int:pk>/", views.escalation_detail, name="escalation-detail"),
    #     path("routingrule/", views.routingrule),
    path(
        "case-actions/", views.case_action_list
    ),  # audit trail (filtered); POST adds a note
    path("sms/", views.sms_list),  # SMS log (GET) and send a text (POST)
    path("webhooks/sms-delivery/", views.sms_delivery_webhook),
    path("feedback_list/", views.feedback_list),
    path("feedback_detail/<int:pk>/", views.feedback_detail),
    path("escalations/check-overdue/", views.trigger_overdue_check),
    path("inquiries/<int:pk>/", views.inquiry_detail, name="inquiry-detail"),
]
