from django.urls import path

from . import views

urlpatterns = [
    # path(
    #     "webhooks/call/", views.call_webhook
    # ),  # give these two URLs to the phone provider
    # path("webhooks/call-ended/", views.call_ended_webhook),
    # path("agent/", views.agent_screen),  # agents keep this page open
    # path("admin-units/", views.admin_unit_list),  # counties, sub-counties, wards
    # path("farmers/", views.farmer_list),  # KIAMIS farmers (search)
    # path("farmers/<str:farmer_id>/", views.farmer_detail),
    # path("farmer-phones/", views.farmer_phone_list),  # cached numbers: list, add
    # path(
    #     "farmer-phones/<int:pk>/", views.farmer_phone_detail
    # ),  # one number: view, edit, delete
    # path(
    #     "provisional-callers/", views.provisional_caller_list
    # ),  # callers not in KIAMIS: list, create
    # path("provisional-callers/<int:pk>/", views.provisional_caller_detail),
    # path("provisional-callers/<int:pk>/status/", views.provisional_caller_status),
    # path("calls/<int:call_id>/register/", views.complete_registration),
    path("callers/", views.callers),                                       # search (GET) / create provisional (POST)
    path("callers/<str:kind>/<str:ref>/", views.caller_detail),             # farmer: GET | provisional: GET PUT PATCH DELETE
    path("callers/provisional/<int:pk>/status/", views.caller_status),      # registered / rejected / pending
    path("farmer-phones/", views.farmer_phone_list),              # cached numbers: list, add
    path("farmer-phones/<int:pk>/", views.farmer_phone_detail),   # one number: view, edit, delete
    path('caller_status/<int:pk>/', views.caller_status),
]
