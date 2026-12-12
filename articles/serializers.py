from rest_framework import serializers
from .models import FaqArticle


class FaqArticleSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    status_display = serializers.CharField(source="get_status_display", read_only=True)

    approved_by_name = serializers.SerializerMethodField()

    class Meta:
        model = FaqArticle

        fields = [
            "id",
            "category",
            "category_name",
            "title",
            "content_en",
            "content_sw",
            "status",
            "status_display",
            "approved_by",
            "approved_by_name",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "approved_by",
            "created_at",
            "updated_at",
        ]

    def get_approved_by_name(self, obj):
        if obj.approved_by:
            return obj.approved_by.short_full_name() or obj.approved_by.username

        return None

    def validate_title(self, value):
        if not value.strip():
            raise serializers.ValidationError("FAQ title cannot be empty.")

        return value

    def validate_content_en(self, value):
        if not value.strip():
            raise serializers.ValidationError("English content cannot be empty.")

        return value

    def validate(self, attrs):
        content_en = attrs.get("content_en", getattr(self.instance, "content_en", ""))

        if not content_en.strip():
            raise serializers.ValidationError(
                {"content_en": "English content is required."}
            )

        return attrs
