from django.urls import path
from . import views

urlpatterns = [
    # FAQ list and create
    path("faqs/", views.faq_list, name="faq-list"),
    # FAQ detail, update and delete
    path("faqs/<int:pk>/", views.faq_detail, name="faq-detail"),
    # Approve FAQ
    path("faqs/<int:pk>/approve/", views.faq_approve, name="faq-approve"),
]
