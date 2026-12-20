"""Prompts for syllabus_extract.py (phase -1): headings out of a raw document.

Small, focused prompts. All JSON contracts live in llm/schemas.py so the
validation + retry machinery of call_llm applies to them too.
"""

TOC_LLM_SYSTEM = """You extract the top-level chapter headings from a book's printed table of contents.
The text below is raw text extracted from the TOC pages: it contains noise (page
headers, page numbers, dot leaders, subsection entries like 2.3, front matter,
appendices). Ignore all of that noise.

Rules:
- Return ONLY top-level chapters, in document order, with the chapter number when
  it is visible (null when it is not).
- Titles are copied verbatim from the TOC (fixing only obvious extraction
  artifacts like broken line wraps); never renamed or translated.
- Skip front/back matter (preface, foreword, appendix, glossary, index,
  bibliography, credits) and every subsection.
- Answer with ONLY a JSON object:
  {"chapters": [{"number": 1, "title": "Computer Networks and the Internet"}, ...]}
"""


def build_toc_llm_messages(toc_text: str) -> list[dict]:
    user = (
        "Table-of-contents text extracted from the book:\n\n"
        f"{toc_text[:20000]}\n\n"
        "List the top-level chapters of this book."
    )
    return [{"role": "user", "content": user}]


EXCERPT_SYSTEM = """You read one excerpt of a professor's lecture-notes document and report the
section headings that are visible in it.

Rules:
- Report only headings that actually appear in the excerpt (printed headings or
  clearly delimited topics); never invent or rename them.
- Keep the excerpt's order; short titles, no commentary.
- Return an empty list when this excerpt has no visible heading.
- Answer with ONLY a JSON object: {"headings": ["...", ...]}
"""


def build_excerpt_messages(index: int, total: int, excerpt: str) -> list[dict]:
    user = (
        f"Excerpt {index + 1} of {total} of the lecture notes:\n\n"
        f"{excerpt[:20000]}"
    )
    return [{"role": "user", "content": user}]


ROOTS_FROM_TEXT_SYSTEM = """You read a professor's lecture-notes document and distill its top-level topics.

Rules:
- Produce 6 to 10 top-level headings that follow what the notes ACTUALLY teach,
  in the notes' own order; use the notes' vocabulary, do not invent chapters.
- Headings are short (3-8 words), unique, non-overlapping, and together cover the
  whole document.
- Answer with ONLY a JSON object: {"roots": ["...", ...]} with 6-10 entries.
"""


def build_roots_from_text_messages(course_name: str, full_text: str) -> list[dict]:
    user = (
        f"Course: {course_name}\n\n"
        "Full text of the lecture notes:\n\n"
        f"{full_text[:20000]}\n\n"
        "Distill the 6-10 top-level topics of these notes."
    )
    return [{"role": "user", "content": user}]


ROOTS_FROM_LISTS_SYSTEM = """You are given, in order, the section headings found in consecutive excerpts of
one professor's lecture-notes document. Distill them into the top-level topics.

Rules:
- Produce 6 to 10 top-level headings that follow the notes' actual content and
  order; reuse the notes' vocabulary wherever possible.
- Merge related headings under one root; never drop a whole area of the notes.
- Headings are short (3-8 words), unique, non-overlapping.
- Answer with ONLY a JSON object: {"roots": ["...", ...]} with 6-10 entries.
"""


def build_roots_from_lists_messages(
    course_name: str, heading_lists: list[list[str]]
) -> list[dict]:
    blocks = "\n\n".join(
        f"Excerpt {i + 1}:\n" + "\n".join(f"- {h}" for h in hs)
        for i, hs in enumerate(heading_lists, 1)
    )
    user = (
        f"Course: {course_name}\n\n"
        f"{blocks}\n\n"
        "Distill the 6-10 top-level topics of these notes."
    )
    return [{"role": "user", "content": user}]


CONSOLIDATE_SYSTEM = """A textbook has more chapters than the course graph allows (the pipeline needs
6-10 top-level roots). You merge the chapter list into 6-10 top-level units.

Rules:
- Keep original chapter wording: units are the given titles, optionally merged
  with ' and ' or under a shared umbrella name; never invent new topics.
- Merge only chapters that are genuinely close (same family of material).
- Preserve document order; output exactly 6-10 units.
- Answer with ONLY a JSON object: {"roots": ["...", ...]}
"""


def build_consolidate_messages(chapters: list[str]) -> list[dict]:
    listed = "\n".join(f"- {c}" for c in chapters)
    user = (
        f"Chapters of the book ({len(chapters)}):\n\n{listed}\n\n"
        "Merge them into 6-10 top-level units for the course graph."
    )
    return [{"role": "user", "content": user}]


OBJECTIVE_SYSTEM = """You determine a course's objective from its own source document.

Rules:
- One sentence: who the course is for and what it prepares them to do.
- Ground it in the document's own words (title page, preface, introduction,
  or the notes' framing); the headings and opening pages below are your only
  evidence — never invent institutions, degrees or programs.
- No lists, no quotes; just the sentence.
- Answer with ONLY a JSON object: {"objective": "..."}
"""


def build_objective_messages(
    course_name: str, kind: str, headings: list[str], sample: str
) -> list[dict]:
    listed = "\n".join(f"- {h}" for h in headings)
    user = (
        f"Course: {course_name} (source document kind: {kind.replace('_', ' ')})\n\n"
        f"Top-level headings of the document:\n{listed}\n\n"
        f"Opening pages of the document:\n\n{sample[:8000]}\n\n"
        "State the objective of this course."
    )
    return [{"role": "user", "content": user}]
