import csv
import io

from docx import Document as DocxDocument
from docx.shared import Cm

LETTERS = ("A", "B", "C", "D")


def _safe_cell(value):
    """Stop spreadsheet programs from running text that starts like a formula."""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def questions_to_csv(questions):
    """Return the questions as CSV bytes (opens correctly in Excel)."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["No", "Question", "Option A", "Option B", "Option C",
                     "Option D", "Correct Answer", "Explanation", "Source"])
    for number, q in enumerate(questions, start=1):
        writer.writerow([
            number,
            _safe_cell(q.text),
            *(_safe_cell(q.options.get(letter, "")) for letter in LETTERS),
            q.correct_answer,
            _safe_cell(q.explanation),
            _safe_cell(q.source),
        ])
    return buffer.getvalue().encode("utf-8-sig")


def questions_to_docx(title, questions, include_answers=False):
    """Return a Word document (as bytes) with the questions.

    With include_answers=True, an answer key is added on a new page.
    """
    doc = DocxDocument()
    doc.add_heading(title, level=1)
    doc.add_paragraph(f"{len(questions)} questions")

    for number, q in enumerate(questions, start=1):
        paragraph = doc.add_paragraph()
        paragraph.add_run(f"{number}. {q.text}").bold = True
        for letter, text in sorted(q.options.items()):
            option = doc.add_paragraph(f"{letter}) {text}")
            option.paragraph_format.left_indent = Cm(1)
            option.paragraph_format.space_after = 0

    if include_answers:
        doc.add_page_break()
        doc.add_heading("Answer key", level=1)
        for number, q in enumerate(questions, start=1):
            line = doc.add_paragraph()
            line.add_run(f"{number}. {q.correct_answer}").bold = True
            if q.explanation:
                line.add_run(f" \u2013 {q.explanation}")

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()