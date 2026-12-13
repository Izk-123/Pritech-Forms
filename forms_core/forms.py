from django import forms

from .models import Question as Q


def build_form(form_obj):
    """Turn a Form's questions into a Django form class at request time."""
    fields = {}
    for q in form_obj.questions.all():
        kw = {"label": q.label, "required": q.required, "help_text": q.help_text}
        opts = [(c, c) for c in q.choices]
        if q.type == Q.TEXT:
            f = forms.CharField(max_length=500, **kw)
        elif q.type == Q.PARAGRAPH:
            f = forms.CharField(max_length=5000, widget=forms.Textarea, **kw)
        elif q.type in (Q.CHOICE, Q.DROPDOWN):
            f = forms.ChoiceField(choices=opts, **kw)
        elif q.type == Q.CHECKBOX:
            f = forms.MultipleChoiceField(choices=opts, **kw)
        elif q.type == Q.RATING:
            f = forms.IntegerField(min_value=1, max_value=5, **kw)
        else:
            f = forms.DateField(**kw)
        fields[q.field_name] = f
    return type("DynamicForm", (forms.Form,), fields)