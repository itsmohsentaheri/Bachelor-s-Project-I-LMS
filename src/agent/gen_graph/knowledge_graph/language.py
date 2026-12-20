"""Detect the document's dominant writing system and share it within a request."""
from contextvars import ContextVar

_language = ContextVar("document_language", default=None)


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


def language_instruction(language: str | None = None) -> str:
    language = language or _language.get()
    if language not in {"fa", "en"}:
        return ""
    name = "Persian (فارسی)" if language == "fa" else "English"
    return (f"Write all learner-facing text in {name}, matching the language of the course document. "
            "Keep JSON keys, IDs, exact source quotations, and technical notation unchanged; "
            "use original technical terms when helpful.")
