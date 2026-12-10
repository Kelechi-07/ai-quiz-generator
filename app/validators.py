import json
import os
import re

from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
MIN_TEXT_LENGTH = 50
MAX_PASTED_CHARS = 60000
DIFFICULTIES = ("mixed", "easy", "medium", "hard")
QUESTION_TYPES = ("multiple_choice", "true_false", "mixed")
MIN_QUESTIONS = 1
MAX_QUESTIONS = 20
DEFAULT_QUESTIONS = 5
LETTERS = ("A", "B", "C", "D")


class ValidationError(Exception):
    """Raised when user input or AI output fails a check."""


# ---------- User input ----------
def validate_upload(filename, size_in_bytes):
    """Check an uploaded file and return a safe filename."""
    if not filename or not filename.strip():
        raise ValidationError("No file selected.")

    extension = os.path.splitext(filename)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValidationError("Unsupported file type. Upload a PDF, DOCX or TXT file.")

    if size_in_bytes <= 0:
        raise ValidationError("The uploaded file is empty.")
    if size_in_bytes > MAX_FILE_SIZE:
        raise ValidationError(
            f"File is too large. Maximum size is {MAX_FILE_SIZE // (1024 * 1024)} MB.")

    safe_name = secure_filename(filename)
    if not safe_name.lower().endswith(extension):
        safe_name = "upload" + extension
    return safe_name


def validate_text_length(text):
    """Make sure the notes are long enough to build questions from."""
    if not text or len(text.strip()) < MIN_TEXT_LENGTH:
        raise ValidationError(
            "The document has too little text to generate questions from.")
    return text


def validate_question_count(value):
    """Turn the 'how many questions' input into a safe integer."""
    if value is None or str(value).strip() == "":
        return DEFAULT_QUESTIONS
    try:
        count = int(str(value).strip())
    except ValueError:
        raise ValidationError("Number of questions must be a whole number.")
    if not MIN_QUESTIONS <= count <= MAX_QUESTIONS:
        raise ValidationError(
            f"Number of questions must be between {MIN_QUESTIONS} and {MAX_QUESTIONS}.")
    return count


def validate_pasted_text(text):
    """Check notes that were pasted instead of uploaded."""
    text = (text or "").strip()
    if len(text) > MAX_PASTED_CHARS:
        raise ValidationError(
            f"Pasted text is too long. Keep it under {MAX_PASTED_CHARS:,} characters.")
    return text


def validate_title(title):
    """Name for pasted notes; falls back to a default."""
    title = re.sub(r"\s+", " ", (title or "")).strip()[:80]
    return title or "Pasted notes"


def validate_difficulty(value):
    value = (value or "mixed").strip().lower()
    if value not in DIFFICULTIES:
        raise ValidationError("Choose a valid difficulty.")
    return value


def validate_question_type(value):
    value = (value or "multiple_choice").strip().lower()
    if value not in QUESTION_TYPES:
        raise ValidationError("Choose a valid question type.")
    return value


def validate_focus(value):
    """Optional topic to concentrate on (kept short and on one line)."""
    return re.sub(r"\s+", " ", (value or "")).strip()[:100]


# ---------- AI output ----------
def _load_json(raw):
    if not raw or not raw.strip():
        raise ValidationError("The AI returned an empty response.")

    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(),
                  flags=re.IGNORECASE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass
    raise ValidationError("The AI response was not valid JSON.")


def _clean_options(options):
    """Return {'A': ..., 'B': ...} (true/false) or A to D, or None."""
    if isinstance(options, list) and len(options) in (2, 4):
        options = {letter: re.sub(r"^[A-Da-d][\).:]\s+", "", str(option).strip())
                   for letter, option in zip(LETTERS, options)}
    if not isinstance(options, dict):
        return None

    cleaned = {str(k).strip().upper(): str(v).strip() for k, v in options.items()}
    if set(cleaned) not in ({"A", "B"}, set(LETTERS)) or any(not v for v in cleaned.values()):
        return None
    if len({v.lower() for v in cleaned.values()}) < len(cleaned):
        return None  # duplicate options make a bad question
    return dict(sorted(cleaned.items()))


def _clean_answer(answer, options):
    """Accept 'B', 'b', 'B) text' or the full option text; return a letter."""
    answer = str(answer).strip()
    if not answer:
        return None
    first = answer[:1].upper()
    if first in options and (len(answer) == 1 or answer[1] in ").:- "):
        return first
    for letter, option in options.items():
        if option.lower() == answer.lower():
            return letter
    return None


def validate_ai_questions(raw_response):
    """Turn the AI's raw reply into a clean list of question dictionaries.

    Bad or incomplete items are skipped. If nothing usable is left,
    a ValidationError is raised.
    """
    data = _load_json(raw_response)
    if isinstance(data, dict):
        data = data.get("questions", [])
    if not isinstance(data, list):
        raise ValidationError("The AI response did not contain a list of questions.")

    valid, seen = [], set()
    for item in data:
        if not isinstance(item, dict):
            continue
        text = str(item.get("question") or item.get("text") or "").strip()
        options = _clean_options(item.get("options") or item.get("choices"))
        if not text or options is None or text.lower() in seen:
            continue
        correct = _clean_answer(
            item.get("answer") or item.get("correct_answer") or "", options)
        if correct is None:
            continue

        seen.add(text.lower())
        valid.append({
            "text": text,
            "options": options,
            "correct_answer": correct,
            "explanation": str(item.get("explanation") or "").strip(),
            "source": str(item.get("source") or item.get("excerpt") or "").strip()[:300],
        })

    if not valid:
        raise ValidationError("The AI did not return any usable questions. Please try again.")
    return valid