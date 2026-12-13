import csv
import io
from xml.sax.saxutils import escape

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .services import build_summaries

NAVY = colors.HexColor("#172554")
PURPLE = colors.HexColor("#7C3AED")
TINT = colors.HexColor("#F3EEFF")
MUTED = colors.HexColor("#5B6488")
LINE = colors.HexColor("#D9D6EA")

DANGEROUS_START = ("=", "+", "-", "@", "\t", "\r")


def _responses(form_obj):
    return form_obj.responses.order_by("submitted_at").prefetch_related("answers")


def _local(dt):
    return timezone.localtime(dt)


# ---------------------------------------------------------------- CSV
def build_csv(form_obj):
    """UTF-8 with BOM so Excel shows accents and dashes correctly."""
    def safe(v):
        # stop spreadsheet apps from running answers that start with = + - @ as formulas
        return "'" + v if isinstance(v, str) and v.startswith(DANGEROUS_START) else v

    questions = list(form_obj.questions.all())
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Submitted at"] + [safe(q.label) for q in questions])
    for r in _responses(form_obj):
        by_q = {a.question_id: a.display_value() for a in r.answers.all()}
        w.writerow([_local(r.submitted_at).strftime("%Y-%m-%d %H:%M")]
                   + [safe(by_q.get(q.id, "")) for q in questions])
    return out.getvalue().encode("utf-8-sig")


# ---------------------------------------------------------------- Excel
def _put(ws, row, col, value):
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str):
        cell.data_type = "s"          # always plain text, never a formula
    return cell


def build_xlsx(form_obj):
    summaries = build_summaries(form_obj)
    total = form_obj.responses.count()
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="172554")
    tint_fill = PatternFill("solid", fgColor="F3EEFF")

    wb = Workbook()

    # Sheet 1: summary
    ws = wb.active
    ws.title = "Summary"
    _put(ws, 1, 1, form_obj.title).font = Font(bold=True, size=14, color="172554")
    _put(ws, 2, 1, f"{total} response{'s' if total != 1 else ''}. Share = percentage of people who answered the question.")
    row = 4
    for i, s in enumerate(summaries, 1):
        c = _put(ws, row, 1, f"{i}. {s['question'].label}")
        c.font = Font(bold=True, color="172554")
        for col in range(1, 5):
            ws.cell(row=row, column=col).fill = tint_fill
        _put(ws, row, 4, f"{s['count']} answered").alignment = Alignment(horizontal="right")
        row += 1
        if "bars" in s:
            for b in s["bars"]:
                _put(ws, row, 2, b["label"])
                ws.cell(row=row, column=3, value=b["n"])
                p = ws.cell(row=row, column=4, value=b["pct"] / 100)
                p.number_format = "0%"
                row += 1
        else:
            _put(ws, row, 2, "Written answers are in the Responses sheet.").font = Font(italic=True, color="5B6488")
            row += 1
        row += 1
    for col, width in zip("ABCD", (60, 52, 12, 14)):
        ws.column_dimensions[col].width = width

    # Sheet 2: every response, one row each
    ws2 = wb.create_sheet("Responses")
    questions = [s["question"] for s in summaries]
    headers = ["#", "Submitted at"] + [q.label for q in questions]
    for col, h in enumerate(headers, 1):
        c = _put(ws2, 1, col, h)
        c.font, c.fill = head_font, head_fill
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for n, r in enumerate(_responses(form_obj), 1):
        by_q = {a.question_id: a.display_value() for a in r.answers.all()}
        ws2.cell(row=n + 1, column=1, value=n)
        d = ws2.cell(row=n + 1, column=2, value=_local(r.submitted_at).replace(tzinfo=None))
        d.number_format = "yyyy-mm-dd hh:mm"
        for col, q in enumerate(questions, 3):
            _put(ws2, n + 1, col, by_q.get(q.id, "")).alignment = Alignment(wrap_text=True, vertical="top")
    ws2.freeze_panes = "C2"
    ws2.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(total + 1, 2)}"
    ws2.column_dimensions["A"].width = 5
    ws2.column_dimensions["B"].width = 17
    for col in range(3, len(headers) + 1):
        ws2.column_dimensions[get_column_letter(col)].width = 28
    ws2.row_dimensions[1].height = 60

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- PDF
def _bar(pct, width):
    d = Drawing(width, 8)
    d.add(Rect(0, 0, width, 8, fillColor=TINT, strokeColor=None))
    if pct:
        d.add(Rect(0, 0, width * pct / 100, 8, fillColor=PURPLE, strokeColor=None))
    return d


def build_pdf(form_obj):
    summaries = build_summaries(form_obj)
    total = form_obj.responses.count()
    page_w = A4[0]
    margin = 18 * mm
    content_w = page_w - 2 * margin

    ss = getSampleStyleSheet()
    title = ParagraphStyle("title", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=20,
                           leading=24, textColor=NAVY, alignment=0, spaceAfter=4)
    muted = ParagraphStyle("muted", parent=ss["Normal"], fontSize=9, leading=12, textColor=MUTED)
    qstyle = ParagraphStyle("q", parent=ss["Normal"], fontName="Helvetica-Bold", fontSize=11,
                            leading=14, textColor=NAVY, spaceBefore=14, spaceAfter=1)
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=9.5, leading=12.5, textColor=NAVY)

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, A4[1] - 7 * mm, page_w, 7 * mm, stroke=0, fill=1)
        canvas.setFillColor(PURPLE)
        canvas.rect(0, A4[1] - 7 * mm, 38 * mm, 7 * mm, stroke=0, fill=1)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(margin, 10 * mm, form_obj.title[:90])
        canvas.drawRightString(page_w - margin, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    story = [
        Spacer(1, 4 * mm),
        Paragraph(escape(form_obj.title), title),
        Paragraph(
            f"{total} response{'s' if total != 1 else ''}. {len(summaries)} questions. "
            f"Generated {_local(timezone.now()):%d %b %Y, %H:%M}. "
            "Share is the percentage of people who answered each question.", muted),
    ]

    for i, s in enumerate(summaries, 1):
        block = [
            Paragraph(f"{i}. {escape(s['question'].label)}", qstyle),
            Paragraph(f"{s['count']} of {total} answered", muted),
            Spacer(1, 3 * mm),
        ]
        if s["count"] == 0:
            block.append(Paragraph("No answers yet.", body))
        elif "bars" in s:
            rows = [["Option", "Answers", "Share", ""]]
            for b in s["bars"]:
                rows.append([Paragraph(escape(b["label"]), body), str(b["n"]), f"{b['pct']}%",
                             _bar(b["pct"], 50 * mm)])
            t = Table(rows, colWidths=[content_w - 96 * mm, 20 * mm, 20 * mm, 56 * mm], repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (1, 0), (2, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAF8FF")]),
                ("LINEBELOW", (0, 0), (-1, -1), 0.25, LINE),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            block.append(t)
        else:
            rows = [[Paragraph(escape(t).replace("\n", "<br/>"), body)] for t in s["texts"]]
            t = Table(rows, colWidths=[content_w])
            t.setStyle(TableStyle([
                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [TINT, colors.white]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))
            block.append(t)
            if s["extra"]:
                block += [Spacer(1, 2 * mm),
                          Paragraph(f"and {s['extra']} more in the Excel export.", muted)]
        if "bars" in s:
            story.append(KeepTogether(block))   # keep a question and its table on one page
        else:
            story.extend(block)

    buf = io.BytesIO()
    SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=16 * mm,
        bottomMargin=18 * mm, title=f"{form_obj.title} results", author="Formly",
    ).build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buf.getvalue()