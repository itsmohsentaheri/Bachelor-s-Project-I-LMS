"""Prompts for syllabus_extract.py (phase -1): headings out of a raw document.

Small, focused prompts. All JSON contracts live in llm/schemas.py so the
validation + retry machinery of call_llm applies to them too.
"""

TOC_LLM_SYSTEM = """You extract the top-level chapter headings from a book's printed table of contents.
The text below is raw text extracted from the TOC pages: it contains noise (page
headers, page numbers, dot leaders, subsection entries like 2.3, front matter,
and unrelated front matter). Ignore that noise, but retain appendix titles.

Rules:
- Return ONLY top-level chapters, in document order, with the chapter number when
  it is visible (null when it is not).
- Titles are copied verbatim from the TOC (fixing only obvious extraction
  artifacts like broken line wraps); never renamed or translated.
- Include appendices with their titles. Skip other front/back matter (preface, foreword, glossary, index,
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
- Exclude appendices, acknowledgments, dedications, references, administrative
  material, and other material that is not a course learning topic.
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
- Produce 1 to 10 top-level headings that follow what the notes ACTUALLY teach,
  in the notes' own order; use the notes' vocabulary, do not invent chapters.
- Headings are short (3-8 words), unique, non-overlapping, and cover the relevant
  instructional material, not appendices, acknowledgments, or other back matter.
- Answer with ONLY a JSON object: {"roots": ["...", ...]} with 1-10 entries.
"""


def build_roots_from_text_messages(course_name: str, full_text: str) -> list[dict]:
    user = (
        f"Course: {course_name}\n\n"
        "Full text of the lecture notes:\n\n"
        f"{full_text[:20000]}\n\n"
        "Distill up to 10 top-level topics of these notes without inventing topics."
    )
    return [{"role": "user", "content": user}]


ROOTS_FROM_LISTS_SYSTEM = """You are given, in order, the section headings found in consecutive excerpts of
one professor's lecture-notes document. Distill them into the top-level topics.

Rules:
- Produce 1 to 10 top-level headings that follow the notes' actual content and
  order; reuse the notes' vocabulary wherever possible.
- Merge related instructional headings under one root. Exclude appendices,
  acknowledgments, references, and other non-instructional material.
- Headings are short (3-8 words), unique, non-overlapping.
- Answer with ONLY a JSON object: {"roots": ["...", ...]} with 1-10 entries.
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
        "Distill up to 10 top-level topics of these notes without inventing topics."
    )
    return [{"role": "user", "content": user}]


CONSOLIDATE_SYSTEM = """A textbook has more chapters than the course graph allows (the pipeline needs
at most 10 top-level roots). You merge the chapter list into up to 10 top-level units.

Rules:
- Keep original chapter wording: units are the given titles, optionally merged
  with ' and ' or under a shared umbrella name; never invent new topics.
- Merge only chapters that are genuinely close (same family of material).
- Exclude non-instructional or irrelevant material, including appendices and acknowledgments.
- Preserve document order; output between 1 and 10 units.
- Answer with ONLY a JSON object: {"roots": ["...", ...]}
"""


RELEVANCE_SYSTEM = """Select the headings that represent instructional topics relevant to the named course.
Return only indices of provided headings, in document order. Do not invent or rename headings.
Exclude appendices and supplementary material, acknowledgments or thanks, dedications,
prefaces, biographies, references, indexes, and administrative or promotional content,
even when their titles contain course terminology. Retain genuine instructional topics;
do not exclude a topic merely because its relevance is uncertain or its title contains
a word such as references in a technical sense. Apply these rules in any language.
Answer with ONLY a JSON object: {"indices": [1, 2, 3]}. An empty list is allowed.
"""


def build_relevance_messages(course_name: str, headings: list[str]) -> list[dict]:
    listed = "\n".join(f"{index}. {heading}" for index, heading in enumerate(headings, 1))
    return [{"role": "user", "content": f"Course: {course_name}\n\nCandidate headings:\n{listed}"}]


def build_consolidate_messages(chapters: list[str], max_roots: int = 10) -> list[dict]:
    listed = "\n".join(f"- {c}" for c in chapters)
    user = (
        f"Chapters of the book ({len(chapters)}):\n\n{listed}\n\n"
        f"Merge them into at most {max_roots} top-level units for the course graph."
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
