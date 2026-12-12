from django.urls import path

from . import views

urlpatterns = [
    # path(
    #     "webhooks/call/", views.call_webhook
    # ),  # give these two URLs to the phone provider
    # path("webhooks/call-ended/", views.call_ended_webhook),
    # path("agent/", views.agent_screen),  # agents keep this page open
    path("callers/", views.callers),  # search (GET) / create provisional (POST)
    path(
        "callers/<str:kind>/<str:ref>/", views.caller_detail
    ),  # farmer: GET | provisional: GET PUT PATCH DELETE
    path(
        "callers/provisional/<int:pk>/status/", views.caller_status
    ),  # registered / rejected / pending
    path("farmer-phones/", views.farmer_phone_list),  # cached numbers: list, add
    path(
        "farmer-phones/<int:pk>/", views.farmer_phone_detail
    ),  # one number: view, edit, delete
    path("caller_status/<int:pk>/", views.caller_status),
]
