from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Form(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    slug = models.SlugField(unique=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="forms",
    )
    is_published = models.BooleanField(default=False)
    closes_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    @property
    def is_open(self):
        if not self.is_published:
            return False
        return not self.closes_at or self.closes_at > timezone.now()

    def get_absolute_url(self):
        return reverse("fill", args=[self.slug])


class Question(models.Model):
    TEXT, PARAGRAPH, CHOICE, CHECKBOX, DROPDOWN, RATING, DATE = (
        "text", "paragraph", "choice", "checkbox", "dropdown", "rating", "date",
    )
    TYPES = [
        (TEXT, "Short answer"),
        (PARAGRAPH, "Long answer"),
        (CHOICE, "Single choice"),
        (CHECKBOX, "Multiple choice"),
        (DROPDOWN, "Dropdown"),
        (RATING, "Rating (1-5)"),
        (DATE, "Date"),
    ]
    CHOICE_TYPES = {CHOICE, CHECKBOX, DROPDOWN}

    form = models.ForeignKey(Form, on_delete=models.CASCADE, related_name="questions")
    label = models.CharField(max_length=300)
    help_text = models.CharField(max_length=300, blank=True)
    type = models.CharField(max_length=20, choices=TYPES, default=TEXT)
    required = models.BooleanField(default=False)
    choices_text = models.TextField(
        "Options", blank=True,
        help_text="One option per line. Only for choice and dropdown questions.",
    )
    order = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.label

    @property
    def choices(self):
        return [c.strip() for c in self.choices_text.splitlines() if c.strip()]

    @property
    def field_name(self):
        return f"q_{self.pk}"


class Response(models.Model):
    form = models.ForeignKey(Form, on_delete=models.CASCADE, related_name="responses")
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"{self.form.title} · {self.submitted_at:%Y-%m-%d %H:%M}"


class Answer(models.Model):
    response = models.ForeignKey(Response, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="answers")
    value = models.JSONField(null=True, blank=True)

    def display_value(self):
        v = self.value
        if isinstance(v, list):
            return ", ".join(map(str, v))
        return "" if v is None else str(v)