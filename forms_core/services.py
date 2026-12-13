from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Count, Max
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import Answer, Form, Question, Response

TEXT_LIMIT = 20


def forms_for(user):
    """Forms a staff user may see, with counts for the dashboard."""
    qs = Form.objects.all() if user.is_superuser else Form.objects.filter(owner=user)
    return qs.annotate(
        response_count=Count("responses", distinct=True),
        question_count=Count("questions", distinct=True),
        last_response=Max("responses__submitted_at"),
    )


def form_status(form_obj):
    if not form_obj.is_published:
        return "draft"
    return "open" if form_obj.is_open else "closed"


def daily_counts(form_ids, days=14):
    """Responses per day for the last `days` days, with a bar height for each."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = (
        Response.objects.filter(form_id__in=form_ids, submitted_at__date__gte=start)
        .annotate(day=TruncDate("submitted_at"))
        .values("day").annotate(n=Count("id"))
    )
    counts = {r["day"]: r["n"] for r in rows}
    series = []
    for i in range(days):
        d = start + timedelta(days=i)
        series.append({"day": d, "label": f"{d.day} {d:%b}", "n": counts.get(d, 0)})
    peak = max((s["n"] for s in series), default=0) or 1
    for s in series:
        s["pct"] = max(round(s["n"] * 100 / peak), 4)
    return series


def _is_empty(v):
    return v is None or v == "" or v == []


def build_summaries(form_obj):
    """One summary per question: option counts for choices/ratings, texts otherwise."""
    by_question = defaultdict(list)
    answers = Answer.objects.filter(response__form=form_obj).values_list("question_id", "value")
    for question_id, value in answers:
        if not _is_empty(value):
            by_question[question_id].append(value)

    summaries = []
    for q in form_obj.questions.all():
        values = by_question.get(q.id, [])
        item = {"question": q, "count": len(values)}
        if q.type in Question.CHOICE_TYPES or q.type == Question.RATING:
            flat = [str(x) for v in values for x in (v if isinstance(v, list) else [v])]
            counts = Counter(flat)
            keys = [str(i) for i in range(1, 6)] if q.type == Question.RATING else q.choices
            total = max(len(values), 1)          # share of people who answered
            item["bars"] = [
                {"label": k, "n": counts.get(k, 0), "pct": round(counts.get(k, 0) * 100 / total)}
                for k in keys
            ]
        else:
            item["texts"] = [str(v) for v in values[:TEXT_LIMIT]]
            item["extra"] = max(len(values) - TEXT_LIMIT, 0)
        summaries.append(item)
    return summaries