"""Detect the document's dominant writing system and share it within a request."""
from contextvars import ContextVar
from contextlib import contextmanager

_language = ContextVar("document_language", default=None)
_teaching_language = ContextVar("teaching_language", default=None)


def detect_language(texts) -> str | None:
    persian = 0
    latin = 0
    for text in texts:
        for character in str(text or ""):
            if not character.isalpha():
                continue
            if "\u0600" <= character <= "\u06ff" or "\u0750" <= character <= "\u077f" or "\ufb50" <= character <= "\ufeff":
                persian += 1
            elif "a" <= character.lower() <= "z":
                latin += 1
    if not persian and not latin:
        return None
    return "fa" if persian > latin else "en"


def set_document_language(language: str | None):
    return _language.set(language)


def document_language() -> str | None:
    return _language.get()


def validate_teaching_language(language: str | None) -> str | None:
    if language is not None and language not in ("fa", "en"):
        raise ValueError("Teaching language must be fa or en.")
    return language


def teaching_language() -> str | None:
    return _teaching_language.get() or document_language()


def set_teaching_language(language: str | None):
    return _teaching_language.set(validate_teaching_language(language))


@contextmanager
def teaching_language_context(language: str | None):
    token = set_teaching_language(language)
    try:
        yield
    finally:
        _teaching_language.reset(token)


def language_instruction(language: str | None = None) -> str:
    language = language or teaching_language()
    if language not in {"fa", "en"}:
        return ""
    name = "Persian (فارسی)" if language == "fa" else "English"
    return (f"Write all learner-facing text in {name}, regardless of the source document language. "
            "Keep JSON keys, IDs, exact source quotations, and technical notation unchanged; "
            "use original technical terms when helpful. Accept mixed Persian and English technical terminology "
            "and do not penalize spelling or grammar unless language is the learning objective. "
            "Use natural academic Persian when Persian is selected; preserve mathematical notation in LaTeX.")
