import json

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView

from . import exports, services
from .forms import build_form
from .models import Answer, Form, Response


# ------------------------------------------------------------ Public
class HomeView(ListView):
    template_name = "forms_core/home.html"
    context_object_name = "forms"

    def get_queryset(self):
        return [f for f in Form.objects.filter(is_published=True) if f.is_open]


class FormFillView(View):
    """GET renders the React page; POST validates JSON answers and saves them."""

    def get_form_obj(self, slug):
        return get_object_or_404(
            Form.objects.prefetch_related("questions"), slug=slug, is_published=True
        )

    def get(self, request, slug):
        form_obj = self.get_form_obj(slug)
        if not form_obj.is_open:
            return render(request, "forms_core/closed.html", {"form_obj": form_obj}, status=410)
        questions = [
            {
                "name": q.field_name, "label": q.label, "help": q.help_text,
                "type": q.type, "required": q.required, "choices": q.choices,
            }
            for q in form_obj.questions.all()
        ]
        return render(request, "forms_core/fill.html",
                      {"form_obj": form_obj, "questions": questions})

    def post(self, request, slug):
        form_obj = self.get_form_obj(slug)
        if not form_obj.is_open:
            return JsonResponse(
                {"ok": False, "errors": {"__all__": ["This form is closed."]}}, status=403)
        try:
            data = json.loads(request.body or "{}")
        except json.JSONDecodeError:
            return JsonResponse(
                {"ok": False, "errors": {"__all__": ["Invalid data."]}}, status=400)

        django_form = build_form(form_obj)(data)
        if not django_form.is_valid():
            errors = {k: [str(e) for e in v] for k, v in django_form.errors.items()}
            return JsonResponse({"ok": False, "errors": errors}, status=422)

        questions = {q.field_name: q for q in form_obj.questions.all()}
        with transaction.atomic():
            response = Response.objects.create(form=form_obj)
            Answer.objects.bulk_create(
                Answer(
                    response=response,
                    question=questions[name],
                    value=value.isoformat() if hasattr(value, "isoformat") else value,
                )
                for name, value in django_form.cleaned_data.items()
            )
        return JsonResponse({"ok": True, "redirect": reverse("thanks", args=[slug])})


class ThanksView(DetailView):
    model = Form
    template_name = "forms_core/thanks.html"
    context_object_name = "form_obj"


# ------------------------------------------------------------ Staff
class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Logged-in staff only. Anonymous users go to login, other users get 403."""

    def test_func(self):
        return self.request.user.is_staff


class FormOwnerMixin(StaffRequiredMixin):
    """Staff who own the form (superusers may open any form)."""

    model = Form

    def test_func(self):
        u = self.request.user
        return u.is_staff and (u.is_superuser or self.get_object().owner_id == u.id)


class DashboardView(StaffRequiredMixin, TemplateView):
    template_name = "forms_core/dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        forms = list(services.forms_for(self.request.user))
        for f in forms:
            f.status = services.form_status(f)
        series = services.daily_counts([f.pk for f in forms])
        ctx.update(
            forms=forms,
            form_total=len(forms),
            response_total=sum(f.response_count for f in forms),
            last_7_days=sum(s["n"] for s in series[-7:]),
            series=series,
            series_total=sum(s["n"] for s in series),
        )
        return ctx


class ResultsView(FormOwnerMixin, DetailView):
    template_name = "forms_core/results.html"
    context_object_name = "form_obj"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["summaries"] = services.build_summaries(self.object)
        ctx["total"] = self.object.responses.count()
        return ctx


class ExportView(FormOwnerMixin, DetailView):
    """Base for downloads. Subclasses set mime, extension and build()."""

    mime = ""
    extension = ""

    def build(self, form_obj):
        raise NotImplementedError

    def render_to_response(self, context, **kwargs):
        form_obj = self.object
        resp = HttpResponse(self.build(form_obj), content_type=self.mime)
        resp["Content-Disposition"] = f'attachment; filename="{form_obj.slug}-results.{self.extension}"'
        return resp


class ResultsPdfView(ExportView):
    mime, extension = "application/pdf", "pdf"

    def build(self, form_obj):
        return exports.build_pdf(form_obj)


class ResultsXlsxView(ExportView):
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    extension = "xlsx"

    def build(self, form_obj):
        return exports.build_xlsx(form_obj)


class ResultsCsvView(ExportView):
    mime, extension = "text/csv; charset=utf-8", "csv"

    def build(self, form_obj):
        return exports.build_csv(form_obj)