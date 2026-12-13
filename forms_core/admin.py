from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline

from .models import Answer, Form, Question, Response


class QuestionInline(TabularInline):
    model = Question
    extra = 1
    fields = ("label", "type", "required", "choices_text", "help_text", "order")
    ordering_field = "order"          # Unfold's built-in drag-to-reorder
    hide_ordering_field = True
    tab = True


@admin.register(Form)
class FormAdmin(ModelAdmin):
    list_display = ("title", "is_published", "closes_at", "response_count", "links")
    list_filter = ("is_published",)
    search_fields = ("title",)
    prepopulated_fields = {"slug": ("title",)}
    inlines = [QuestionInline]
    exclude = ("owner",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs if request.user.is_superuser else qs.filter(owner=request.user)

    def save_model(self, request, obj, form, change):
        if not obj.owner_id:
            obj.owner = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description="Responses")
    def response_count(self, obj):
        return obj.responses.count()

    @admin.display(description="Open")
    def links(self, obj):
        return format_html(
            '<a class="text-primary-600 underline" href="{}" target="_blank">Form</a> &nbsp; '
            '<a class="text-primary-600 underline" href="{}" target="_blank">Results</a>',
            reverse("fill", args=[obj.slug]), reverse("results", args=[obj.slug]),
        )


class AnswerInline(TabularInline):
    model = Answer
    extra = 0
    can_delete = False
    readonly_fields = ("question", "value")
    fields = ("question", "value")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Response)
class ResponseAdmin(ModelAdmin):
    list_display = ("form", "submitted_at")
    list_filter = ("form",)
    inlines = [AnswerInline]