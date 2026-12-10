import math
import os
import re
from abc import ABC, abstractmethod

from dotenv import load_dotenv
from google import genai
from google.genai import types

from app.models import Question
from app.parser import chunk_text
from app.validators import (DEFAULT_QUESTIONS, ValidationError,
                            validate_ai_questions, validate_difficulty,
                            validate_focus, validate_question_count,
                            validate_question_type, validate_text_length)

load_dotenv()

DEFAULT_MODEL = "gemini-3.8-flash"
CHUNK_SIZE = 6000   # characters of notes sent per AI request
MAX_CHUNKS = 4      # limit requests so the free quota lasts
MAX_ATTEMPTS = 2    # retries when the AI returns unusable output

PROMPT_TEMPLATE = """You are an expert teacher writing a quiz.

Using ONLY the study notes below, write exactly {count} questions.
{difficulty_line}{focus_line}
Question format:
{type_rules}

Rules:
- Make wrong options plausible. Never use "all of the above" or "none of the above".
- Options must be plain text, without letters such as "A)" in front.
- "answer" must be the letter of the correct option (A or B for true or false, A to D otherwise).
- "explanation" must be one or two sentences saying why the answer is correct.
- "source" must be a short phrase (under 25 words) copied exactly from the notes that supports the answer.
- Test understanding of the ideas, not trivial details. Do not repeat questions.

STUDY NOTES:
\"\"\"
{notes}
\"\"\"
"""

TYPE_RULES = {
    "multiple_choice": "- Every question is multiple choice with exactly 4 options and exactly ONE correct option.",
    "true_false": '- Every question is a true or false statement with exactly 2 options: "True" and "False".',
    "mixed": '- Use a mix: about half multiple choice with exactly 4 options, and about half true or false statements with exactly 2 options ("True" and "False").',
}
DIFFICULTY_LINES = {
    "mixed": "Vary the difficulty.\n",
    "easy": "Make the questions easy: recall of key facts and definitions.\n",
    "medium": "Make the questions medium difficulty: understanding and applying ideas.\n",
    "hard": "Make the questions hard: analysis, comparison and multi-step reasoning.\n",
}

RESPONSE_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "question": {"type": "STRING"},
            "options": {"type": "ARRAY", "items": {"type": "STRING"}},
            "answer": {"type": "STRING"},
            "explanation": {"type": "STRING"},
            "source": {"type": "STRING"},
        },
        "required": ["question", "options", "answer", "explanation", "source"],
    },
}


class GenerationError(Exception):
    """Raised when questions cannot be generated."""


def _normalise(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


class BaseQuestionGenerator(ABC):
    """Parent class. A new AI provider only has to implement _call_ai()."""

    @abstractmethod
    def _call_ai(self, prompt):
        """Send the prompt to the AI and return its raw text reply."""

    @staticmethod
    def build_prompt(notes, count, difficulty="mixed", qtype="multiple_choice", focus=""):
        focus_line = f'Focus mainly on this topic from the notes: "{focus}".\n' if focus else ""
        return PROMPT_TEMPLATE.format(
            count=count, notes=notes, focus_line=focus_line,
            difficulty_line=DIFFICULTY_LINES[difficulty], type_rules=TYPE_RULES[qtype])

    @staticmethod
    def _select_chunks(chunks):
        """Keep at most MAX_CHUNKS pieces, spread evenly across the notes."""
        if len(chunks) <= MAX_CHUNKS:
            return chunks
        step = (len(chunks) - 1) / (MAX_CHUNKS - 1)
        return [chunks[round(i * step)] for i in range(MAX_CHUNKS)]

    @staticmethod
    def _source_in_notes(notes, source):
        """A quoted source is only kept if it really appears in the notes."""
        source = _normalise(source or "")
        return len(source) >= 8 and source in _normalise(notes)

    def _questions_for_chunk(self, notes, count, difficulty, qtype, focus):
        last_error = None
        for _ in range(MAX_ATTEMPTS):
            raw = self._call_ai(self.build_prompt(notes, count, difficulty, qtype, focus))
            try:
                items = validate_ai_questions(raw)
            except ValidationError as error:
                last_error = error
                continue
            for item in items:
                if not self._source_in_notes(notes, item.get("source", "")):
                    item["source"] = ""  # drop invented quotes
            return items
        raise last_error

    def generate(self, document_id, text, count=DEFAULT_QUESTIONS,
                 difficulty="mixed", qtype="multiple_choice", focus=""):
        """Return a list of validated Question objects for a document."""
        count = validate_question_count(count)
        difficulty = validate_difficulty(difficulty)
        qtype = validate_question_type(qtype)
        focus = validate_focus(focus)
        validate_text_length(text)

        chunks = self._select_chunks(chunk_text(text, CHUNK_SIZE))
        per_chunk = math.ceil(count / len(chunks))

        results, seen, last_error = [], set(), None
        for chunk in chunks:
            try:
                items = self._questions_for_chunk(chunk, per_chunk, difficulty, qtype, focus)
            except GenerationError as error:   # service problem: stop here
                last_error = error
                break
            except ValidationError as error:   # bad output: try next chunk
                last_error = error
                continue
            fresh = []
            for item in items:
                key = item["text"].lower()
                if key not in seen:
                    seen.add(key)
                    fresh.append(item)
            results.append(fresh)

        if not any(results):
            raise GenerationError(
                str(last_error) if last_error else "No questions were generated.")

        # Interleave so every part of the notes is represented
        ordered = []
        for i in range(max(len(r) for r in results)):
            for r in results:
                if i < len(r):
                    ordered.append(r[i])
        return [Question(document_id, **item) for item in ordered[:count]]


class GeminiGenerator(BaseQuestionGenerator):
    """Generates questions with Google's Gemini API.

    If the first model is overloaded or missing, the next one is tried.
    """

    ATTEMPT_TIMEOUT_MS = 45000  # per model, so all models fit in one request
    DEFAULT_FALLBACKS = "gemini-3.5-flash-lite,gemini-3.7-flash"

    def __init__(self, api_key=None, model=None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise GenerationError(
                "GEMINI_API_KEY is missing. Add it to your .env file.")

        primary = model or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL
        fallbacks = os.getenv("GEMINI_FALLBACK_MODELS", self.DEFAULT_FALLBACKS)
        self.models = [primary]
        for name in fallbacks.split(","):
            name = name.strip()
            if name and name not in self.models:
                self.models.append(name)
        self.model = primary

        self.client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(timeout=self.ATTEMPT_TIMEOUT_MS),
        )

    def _call_ai(self, prompt):
        last_error = None
        for model in self.models:
            try:
                response = self.client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.4,
                        response_mime_type="application/json",
                        response_schema=RESPONSE_SCHEMA,
                    ),
                )
                return response.text or ""
            except Exception as error:
                last_error = error
                if not self._can_try_next_model(error):
                    break
        raise GenerationError(self._friendly_error(last_error)) from last_error

    @staticmethod
    def _can_try_next_model(error):
        """Overload, quota, timeout or missing model: another model may work.
        A rejected API key will fail on every model, so stop there."""
        code = getattr(error, "code", None)
        return (code in (404, 429, 500, 502, 503, 504)
                or "Timeout" in type(error).__name__)

    def _friendly_error(self, error):
        code = getattr(error, "code", None)
        message = str(error)
        kind = type(error).__name__

        if code == 429 or "RESOURCE_EXHAUSTED" in message:
            return "The AI service is busy or the free quota is used up. Please wait a minute and try again."
        if code in (500, 502, 503, 504) or "DEADLINE_EXCEEDED" in message or "UNAVAILABLE" in message:
            return "The AI service is overloaded or too slow right now. Please wait a minute and try again."
        if code in (401, 403) or "API key" in message or "API_KEY_INVALID" in message:
            return "The Gemini API key was rejected. Check GEMINI_API_KEY in your .env file."
        if code == 404:
            return f"The AI model '{self.model}' was not found. Check GEMINI_MODEL in your .env file."
        if "Connect" in kind or "Timeout" in kind or isinstance(error, (ConnectionError, TimeoutError)):
            return "Could not reach the AI service. Check your internet connection and try again."
        return f"The AI service returned an error: {message[:200]}"