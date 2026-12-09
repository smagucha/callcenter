from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import FaqArticle
from .serializers import FaqArticleSerializer


class StandardPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"  # e.g. ?page_size=50
    max_page_size = 100


# Create your views here.
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def faq_list(request):
    """
    FAQ list with optional filters:

    ?category=3
    ?status=approved
    ?search=maize
    ?category=3&status=approved
    ?page=2&page_size=50

    POST creates a new FAQ article.

    Example:
    {
        "category": 3,
        "title": "How do I control fall armyworm?",
        "content_en": "Farmers should monitor their crops regularly...",
        "content_sw": "Wakulima wanapaswa kukagua mimea yao mara kwa mara...",
        "status": "draft"
    }

    Status defaults to draft.
    """

    if request.method == "POST":
        serializer = FaqArticleSerializer(
            data=request.data, context={"request": request}
        )

        serializer.is_valid(raise_exception=True)

        faq = serializer.save()

        return Response(
            FaqArticleSerializer(faq, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    p = request.query_params

    qs = (
        FaqArticle.objects.select_related("category", "approved_by")
        .all()
        .order_by("-created_at")
    )

    # Category filter
    if p.get("category"):
        if not p["category"].isdigit():
            return Response(
                {"detail": "category must be a number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = qs.filter(category_id=int(p["category"]))

    # Status filter
    if p.get("status"):
        valid_statuses = [value for value, _ in FaqArticle.Status.choices]

        if p["status"] not in valid_statuses:
            return Response(
                {
                    "detail": (
                        f"status must be one of: " f"{', '.join(valid_statuses)}."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = qs.filter(status=p["status"])

    # Search filter
    if p.get("search"):
        search = p["search"]

        qs = qs.filter(
            Q(title__icontains=search)
            | Q(content_en__icontains=search)
            | Q(content_sw__icontains=search)
        )

    # Summary counts for filtered FAQs
    today = timezone.localdate()

    summary = qs.aggregate(
        today=Count("pk", filter=Q(created_at__date=today)),
        last_7_days=Count(
            "pk", filter=Q(created_at__date__gte=today - timedelta(days=7))
        ),
        last_30_days=Count(
            "pk", filter=Q(created_at__date__gte=today - timedelta(days=30))
        ),
        total=Count("pk"),
        drafts=Count("pk", filter=Q(status=FaqArticle.Status.DRAFT)),
        pending=Count("pk", filter=Q(status=FaqArticle.Status.PENDING)),
        approved=Count("pk", filter=Q(status=FaqArticle.Status.APPROVED)),
        archived=Count("pk", filter=Q(status=FaqArticle.Status.ARCHIVED)),
    )

    paginator = StandardPagination()

    page = paginator.paginate_queryset(qs, request)

    data = FaqArticleSerializer(page, many=True, context={"request": request}).data

    response = paginator.get_paginated_response(data)

    response.data["summary"] = summary

    return response


@api_view(["GET", "PUT", "PATCH", "DELETE"])
# @permission_classes([IsAuthenticated])
def faq_detail(request, pk):
    try:
        faq = FaqArticle.objects.select_related("category", "approved_by").get(pk=pk)

    except FaqArticle.DoesNotExist:
        return Response(
            {"detail": "FAQ article not found."}, status=status.HTTP_404_NOT_FOUND
        )

    if request.method == "GET":
        serializer = FaqArticleSerializer(faq)

        return Response(serializer.data)

    elif request.method in ["PUT", "PATCH"]:
        serializer = FaqArticleSerializer(
            faq,
            data=request.data,
            partial=request.method == "PATCH",
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        faq = serializer.save()

        return Response(FaqArticleSerializer(faq).data)

    elif request.method == "DELETE":
        faq.delete()

        return Response(
            {"detail": "FAQ article deleted successfully."}, status=status.HTTP_200_OK
        )


@api_view(["POST"])
# @permission_classes([IsAuthenticated])
def faq_approve(request, pk):
    try:
        faq = FaqArticle.objects.get(pk=pk)

    except FaqArticle.DoesNotExist:
        return Response(
            {"detail": "FAQ article not found."}, status=status.HTTP_404_NOT_FOUND
        )

    if faq.status == FaqArticle.Status.APPROVED:
        return Response(
            {"detail": "FAQ article is already approved."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    faq.status = FaqArticle.Status.APPROVED
    faq.approved_by = request.user
    faq.save(update_fields=["status", "approved_by", "updated_at"])

    return Response(FaqArticleSerializer(faq).data, status=status.HTTP_200_OK)


# psql -U postgres -h localhost -p 5432 -d callcenter -f "callcenter.sql"
# psql -U postgres -h localhost -p 5432 -d callcenter -f "kiamisdb.sql"
