class BaseModel:
    """Parent class: gives every model a to_dict() method."""

    def to_dict(self):
        return dict(self.__dict__)


class Document(BaseModel):
    """A study document (uploaded file or pasted notes)."""

    def __init__(self, filename, content, doc_id=None, uploaded_at=None,
                 workspace_id=None, share_token=None):
        if not filename or not filename.strip():
            raise ValueError("Filename cannot be empty.")
        if not content or not content.strip():
            raise ValueError("Document content cannot be empty.")
        self.id = doc_id
        self.filename = filename.strip()
        self.content = content
        self.uploaded_at = uploaded_at
        self.workspace_id = workspace_id
        self.share_token = share_token


class Question(BaseModel):
    """A multiple-choice (A-D) or true/false (A-B) question."""

    VALID_ANSWERS = ("A", "B", "C", "D")
    OPTION_SETS = ({"A", "B"}, {"A", "B", "C", "D"})

    def __init__(self, document_id, text, options, correct_answer,
                 explanation="", question_id=None, source=""):
        if not text or not text.strip():
            raise ValueError("Question text cannot be empty.")
        if not isinstance(options, dict) or set(options) not in self.OPTION_SETS:
            raise ValueError("Options must be A, B, C and D (or A and B for true/false).")
        if any(not str(v).strip() for v in options.values()):
            raise ValueError("Options cannot be blank.")
        answer = str(correct_answer).strip().upper()
        if answer not in options:
            raise ValueError("The correct answer must be one of the options.")

        self.id = question_id
        self.document_id = document_id
        self.text = text.strip()
        self.options = {k: str(v).strip() for k, v in sorted(options.items())}
        self.correct_answer = answer
        self.explanation = explanation.strip() if explanation else ""
        self.source = (source or "").strip()[:300]