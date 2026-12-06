class BaseModel:
    """Parent class: gives every model a to_dict() method."""

    def to_dict(self):
        return dict(self.__dict__)


class Document(BaseModel):
    """An uploaded study document."""

    def __init__(self, filename, content, doc_id=None, uploaded_at=None):
        if not filename or not filename.strip():
            raise ValueError("Filename cannot be empty.")
        if not content or not content.strip():
            raise ValueError("Document content cannot be empty.")
        self.id = doc_id
        self.filename = filename.strip()
        self.content = content
        self.uploaded_at = uploaded_at


class Question(BaseModel):
    """A multiple-choice question generated from a document."""

    VALID_ANSWERS = ("A", "B", "C", "D")

    def __init__(self, document_id, text, options, correct_answer,
                 explanation="", question_id=None):
        if not text or not text.strip():
            raise ValueError("Question text cannot be empty.")
        if not isinstance(options, dict) or set(options) != set(self.VALID_ANSWERS):
            raise ValueError("Options must be exactly A, B, C and D.")
        if any(not str(v).strip() for v in options.values()):
            raise ValueError("Options cannot be blank.")
        answer = str(correct_answer).strip().upper()
        if answer not in self.VALID_ANSWERS:
            raise ValueError("Correct answer must be A, B, C or D.")

        self.id = question_id
        self.document_id = document_id
        self.text = text.strip()
        self.options = options
        self.correct_answer = answer
        self.explanation = explanation.strip() if explanation else ""