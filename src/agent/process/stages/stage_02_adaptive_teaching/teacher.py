"""Depth-aware lesson generation for one Teaching Unit.

This module only builds prompts and validates model output; the course stage owns
LLM calls, persistence, and state changes. Keeping it pure makes the contract
testable: a lesson is accepted only when it covers every atom of the unit, and an
unstructured response degrades to a readable plain lesson instead of blocking the
learner.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Iterable, Mapping

from knowledge_graph.language import teaching_language, language_instruction
from . import config as adaptive_config


_DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_PAGE_MARKER_RE = re.compile(
    r"(?<![A-Za-z])(?:page\b|pp?\.|صفح[هۀ])\s*[:#]?\s*"
    r"(\d+(?:\s*(?:و|and|[-–])\s*\d+)*)",
    flags=re.IGNORECASE,
)
_PAGE_BLOCK_RE = re.compile(r"\[(?:page|صفح[هۀ])\s+([^\]]+)\]", flags=re.IGNORECASE)


class LessonError(ValueError):
    """Raised when model output cannot be accepted as a structured lesson."""


def normalize_digits(value: Any) -> str:
    return str(value or "").translate(_DIGIT_TRANSLATION).strip()


def _normalize_citation_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    return text.translate(_DIGIT_TRANSLATION)


def normalize_page(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    page = normalize_digits(value)
    if not page or not page.isdecimal():
        return None
    number = int(page)
    return str(number) if number >= 1 else None


def page_numbers_from_ref(value: Any) -> list[str]:
    text = _normalize_citation_text(value)
    numbers: list[str] = []
    found_marker = False
    for match in _PAGE_MARKER_RE.finditer(text):
        found_marker = True
        for number in re.findall(r"\d+", match.group(1)):
            normalized = normalize_page(number)
            if normalized and normalized not in numbers:
                numbers.append(normalized)
    if not found_marker:
        bare = normalize_page(text)
        if bare:
            numbers.append(bare)
    return numbers


def pages_from_source(source: Any) -> list[str]:
    text = _normalize_citation_text(source)
    pages: list[str] = []
    for match in _PAGE_BLOCK_RE.finditer(text):
        for number in re.findall(r"\d+", match.group(1)):
            normalized = normalize_page(number)
            if normalized and normalized not in pages:
                pages.append(normalized)
    return pages


def _page_values(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _add_diagnostic(lesson: dict, code: str, message: str,
                    atoms: Iterable[str] | None = None) -> None:
    entry: dict[str, Any] = {"code": code, "message": message}
    normalized = [str(atom) for atom in (atoms or []) if atom]
    if normalized:
        entry["atoms"] = normalized
    diagnostics = lesson.setdefault("diagnostics", [])
    if entry not in diagnostics:
        diagnostics.append(entry)


def _json(raw: str) -> dict:
    if not isinstance(raw, str):
        raise LessonError("The teaching agent did not return JSON.")
    start = raw.find("{")
    if start < 0:
        raise LessonError("The teaching agent did not return JSON.")
    try:
        value, _ = json.JSONDecoder().raw_decode(raw[start:])
    except json.JSONDecodeError as exc:
        raise LessonError(f"The teaching agent returned invalid JSON: {exc.msg}.") from None
    if not isinstance(value, dict):
        raise LessonError("The teaching agent did not return a JSON object.")
    return value


def _line(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _block(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    return text[:limit]


def _lines(value: Any, limit: int, maximum: int = 12) -> list[str]:
    if isinstance(value, str):
        items: Iterable[Any] = [part for part in value.split("\n")]
    elif isinstance(value, (list, tuple)):
        items = value
    else:
        items = []
    cleaned = []
    for item in items:
        text = _line(item, limit)
        if text:
            cleaned.append(text)
    return cleaned[:maximum]


def _depth_instructions(depth: str) -> str:
    if depth == "brief":
        return ("This is a BRIEF lesson. Explain the essential concept only: a definition, a "
                "short explanation, one simple example, and a key takeaway. Do not pad.")
    if depth == "deep":
        return ("This is a DEEP lesson. Explain the concept thoroughly: motivation, full "
                "definition, mechanism and internal logic, mathematical derivation or formulas "
                "when the source supports them, worked examples, practical applications, common "
                "mistakes, and the link to prerequisite and later concepts. Completeness comes "
                "from understanding, not from word count.")
    return ("This is a STANDARD lesson. Give a systematic explanation with the details a "
            "learner needs, one or two examples, and the relationships between the concepts.")


def build_unit_prompt(course: Any, chapter_title: str, unit: Mapping,
                      atom_sources: list[Mapping], prerequisites: Iterable[Mapping] | None,
                      learner_evidence: Mapping | None,
                      config: Mapping | None = None) -> tuple[str, str, int]:
    """Return ``(system, user, max_tokens)`` for one Teaching Unit lesson."""
    cfg = config or adaptive_config.CONFIG
    depth = str(unit.get("teaching_depth") or "standard")
    structure = list(unit.get("content_structure") or adaptive_config.lesson_spec(depth, cfg))
    persian = teaching_language() == "fa"
    if persian:
        translations = {
            "Concept definition": "تعریف مفهوم", "Short explanation": "توضیح کوتاه",
            "One simple example": "یک مثال ساده", "Key takeaway": "نکته کلیدی",
            "Introduction and motivation": "مقدمه و اهمیت موضوع",
            "Clear conceptual explanation": "توضیح روشن مفهوم",
            "Step-by-step explanation where needed": "توضیح گام‌به‌گام در صورت نیاز",
            "One or two examples": "یک یا دو مثال", "Relationship to related concepts": "ارتباط با مفاهیم مرتبط",
            "Summary": "جمع‌بندی", "Motivation: why this concept matters": "اهمیت مفهوم و دلیل یادگیری آن",
            "Detailed definition": "تعریف دقیق", "Full conceptual explanation": "توضیح کامل مفهوم",
            "Mechanism and internal logic": "سازوکار و منطق درونی",
            "Mathematical derivation or formulas when relevant": "استخراج ریاضی یا فرمول‌های مرتبط",
            "Worked examples": "مثال‌های حل‌شده", "Practical applications": "کاربردهای عملی",
            "Common mistakes and misconceptions": "اشتباه‌ها و برداشت‌های نادرست رایج",
            "Connection to prerequisite and subsequent concepts": "ارتباط با مفاهیم پیش‌نیاز و بعدی",
            "Summary and key takeaways": "جمع‌بندی و نکات کلیدی",
        }
        structure = [translations.get(item, item) for item in structure]
    limit = int(cfg["lesson"]["max_source_chars"])
    budget = int(cfg["lesson"]["max_tokens"].get(depth, cfg["lesson"]["max_tokens"]["standard"]))
    max_text = int(cfg["lesson"]["max_text_chars"])

    parts: list[str] = []
    used = 0
    sources: list[dict] = []
    for atom in atom_sources:
        label = f"Atom {atom.get('node_id')}: {atom.get('title')}"
        pages = atom.get("pages") or []
        page_label = f" (pages {', '.join(str(page) for page in pages)})" if pages else ""
        text = str(atom.get("source") or "").strip()
        block = f"### {label}{page_label}\n{text}"
        if used + len(block) > limit:
            block = block[: max(0, limit - used)]
        if block:
            parts.append(block)
            used += len(block)
        for page in pages:
            entry = {"atom_id": atom.get("node_id"), "page": page, "ref": f"{'صفحه' if persian else 'Page'} {page}"}
            if entry not in sources:
                sources.append(entry)

    atom_rows = [{
        "node_id": atom.get("node_id"),
        "title": atom.get("title"),
        "learning_objective": atom.get("objective"),
    } for atom in atom_sources]

    system = (
        "You are a course teaching agent. Teach only the specified atoms, using only the "
        "supplied book passages. Never add outside knowledge and never invent facts, "
        "formulas, or citations. If the passages do not support a point, say so in "
        "limitations instead of guessing. " + _depth_instructions(depth) + " "
        "Use one section per learning objective, and list the atom ids each section teaches. "
        "Follow the supplied lesson_blueprint components when supported by the passages; "
        "identify unsupported components in limitations rather than inventing material. "
        "Every atom of the unit must be taught by at least one section. "
        "Keep source page citations for the claims you make. "
        "Do not include any formula, definition, or claim that is not explicitly stated in the supplied "
        "passages. If a learning objective asks for material absent from the passages, do not supply it "
        "from memory; state that limitation and teach only the supported portion. "
        f"Answer with JSON only: {{unit_id:string, title:string, depth:string, "
        f"introduction:string, sections:[{{title:string, atom_ids:[string], content:string, "
        f"formulas:[string], examples:[string], source_refs:[string]}}], "
        f"worked_examples:[string], common_mistakes:[string], summary:[string], "
        f"key_takeaways:[string], covered_atom_ids:[string], sources:"
        f"[{{atom_id:string, page:number|string, ref:string}}], limitations:string}}. "
        f"Write introduction and section content in readable Markdown, using short paragraphs, "
        f"subheadings, and bullet or numbered lists where they improve clarity. Do not put the "
        f"whole lesson into one paragraph. Each content string must be at most {max_text} characters."
    )
    if persian:
        system += ("\n" + language_instruction("fa") + " توضیحات، عنوان بخش‌ها، مثال‌ها و جمع‌بندی را "
                   "به فارسی روان و آموزشی بنویس. اصطلاحات تخصصی را در صورت نیاز همراه معادل اصلی بیاور.")
    else:
        system += "\n" + language_instruction("en")
    user = json.dumps({
        "course": course,
        "chapter": chapter_title,
        "unit_id": unit.get("unit_id"),
        "unit_title": unit.get("title"),
        "depth": depth,
        "required_content_structure": structure,
        "lesson_blueprint": unit.get("blueprint"),
        "atoms": atom_rows,
        "prerequisites": [{
            "title": item.get("title"),
            "objective": item.get("objective"),
            "status": item.get("status"),
        } for item in (prerequisites or [])][:12],
        "learner": {
            "prior_knowledge": (learner_evidence or {}).get("prior_knowledge") or "",
            "scores": (learner_evidence or {}).get("scores") or {},
        },
        "source_passages": "\n\n".join(parts),
        "derived_sources": sources,
    }, ensure_ascii=False)
    return system, user, budget


def _validate_lesson(data: Mapping, unit: Mapping, config: Mapping, allow_partial: bool = False) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    unit_atoms = [str(node_id) for node_id in unit.get("atom_ids") or []]
    atom_set = set(unit_atoms)
    depth = str(unit.get("teaching_depth") or "standard")
    max_text = int(config["lesson"]["max_text_chars"])

    raw_sections = data.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise LessonError("The lesson has no sections.")

    sections: list[dict] = []
    covered: set[str] = set()
    for index, section in enumerate(raw_sections, start=1):
        if not isinstance(section, Mapping):
            warnings.append(f"section {index} was not an object and was dropped")
            continue
        content = _block(section.get("content"), max_text)
        if not content:
            warnings.append(f"section {index} had no content and was dropped")
            continue
        atom_ids = section.get("atom_ids")
        if not isinstance(atom_ids, list):
            atom_ids = []
        cleaned_ids = []
        for node_id in atom_ids:
            node_id = str(node_id)
            if node_id in atom_set and node_id not in cleaned_ids:
                cleaned_ids.append(node_id)
            elif node_id not in atom_set:
                warnings.append(f"section {index} referenced an atom outside the unit")
        if not cleaned_ids:
            warnings.append(f"section {index} named no valid atom id")
        for node_id in cleaned_ids:
            index_in_unit = unit_atoms.index(node_id)
            objectives = unit.get("learning_objectives") or []
            objective = str(objectives[index_in_unit]) if index_in_unit < len(objectives) else ""
            title = str((unit.get("atom_titles") or {}).get(node_id) or (unit.get("title") if len(unit_atoms) == 1 else "") or "")
            normalized = lambda value: re.sub(r"[^\w]+", "", value.casefold())
            remaining = normalized(content)
            for metadata in sorted({normalized(objective), normalized(title)} - {""}, key=len, reverse=True):
                remaining = remaining.replace(metadata, "")
            if remaining:
                covered.add(node_id)
            else:
                warnings.append(f"section {index} only repeats metadata for {node_id}")
        sections.append({
            "title": _line(section.get("title"), 200) or f"Section {index}",
            "atom_ids": cleaned_ids,
            "content": content,
            "formulas": _lines(section.get("formulas"), max_text),
            "examples": _lines(section.get("examples"), max_text),
            "source_refs": _lines(section.get("source_refs"), 200),
        })

    if not sections:
        raise LessonError("The lesson had no usable section content.")
    missing = [node_id for node_id in unit_atoms if node_id not in covered]
    if missing and not allow_partial:
        raise LessonError("The lesson does not teach every atom of this unit.")
    if missing:
        warnings.append("The lesson lacks substantive sections for: " + ", ".join(missing))

    sources: list[dict] = []
    for item in data.get("sources") or []:
        if not isinstance(item, Mapping):
            continue
        node_id = str(item.get("atom_id") or "")
        if node_id and node_id not in atom_set:
            warnings.append("a source reference pointed outside the unit and was dropped")
            continue
        sources.append({
            "atom_id": node_id or None,
            "page": item.get("page"),
            "ref": _line(item.get("ref"), 200) or (f"Page {item.get('page')}" if item.get("page") else ""),
        })
    sources = sources[:40]

    lesson = {
        "unit_id": str(unit.get("unit_id") or ""),
        "title": _line(data.get("title"), 200) or str(unit.get("title") or ""),
        "depth": depth,
        "introduction": _block(data.get("introduction"), max_text),
        "sections": sections,
        "worked_examples": _lines(data.get("worked_examples"), max_text),
        "common_mistakes": _lines(data.get("common_mistakes"), max_text),
        "summary": _lines(data.get("summary"), max_text),
        "key_takeaways": _lines(data.get("key_takeaways"), max_text),
        "covered_atom_ids": [node_id for node_id in unit_atoms if node_id in covered],
        "sources": sources,
        "limitations": _line(data.get("limitations"), 600),
        "format": "structured",
        "validated": not missing,
        "warnings": warnings,
        "diagnostics": [],
    }
    if depth == "deep" and not lesson["worked_examples"]:
        warnings.append("the deep lesson did not include a worked example")
    if not lesson["summary"] and depth != "brief":
        warnings.append("the lesson did not include a summary")
    return lesson, warnings


def parse_lesson(raw: str, unit: Mapping, config: Mapping | None = None, *, allow_partial: bool = False) -> tuple[dict, list[str]]:
    """Parse and validate a structured lesson; raises :class:`LessonError`."""
    cfg = config or adaptive_config.CONFIG
    data = _json(raw)
    if not isinstance(data, Mapping):
        raise LessonError("The teaching agent did not return a lesson object.")
    lesson, warnings = _validate_lesson(data, unit, cfg, allow_partial)
    return lesson, warnings


def validate_grounded_coverage(lesson: dict, unit: Mapping, atom_sources: list[Mapping], complete) -> None:
    candidates = [str(node_id) for node_id in lesson.get("covered_atom_ids") or []]
    sources = {str(item.get("node_id")): item for item in atom_sources}
    normalized_pages = {
        node_id: {page for page in (normalize_page(value) for value in _page_values(source.get("pages"))) if page}
        for node_id, source in sources.items()
    }
    all_pages = {page for pages in normalized_pages.values() for page in pages}
    eligible = []
    source_missing: list[str] = []
    citation_invalid: list[str] = []
    for node_id in candidates:
        source = sources.get(node_id) or {}
        pages = normalized_pages.get(node_id, set())
        sections = [section for section in lesson["sections"] if node_id in section.get("atom_ids", [])]
        page_refs: list[str] = []
        invalid_ref = False
        for section in sections:
            for ref in section.get("source_refs") or []:
                numbers = page_numbers_from_ref(ref)
                if str(ref or "").strip() and not numbers:
                    invalid_ref = True
                page_refs.extend(numbers)
            page_refs.extend(page_numbers_from_ref(section.get("content", "")))
        for item in lesson.get("sources", []):
            if str(item.get("atom_id") or "") == node_id:
                for value in (item.get("ref"), item.get("page")):
                    if value is None or not str(value).strip():
                        continue
                    numbers = page_numbers_from_ref(value)
                    if not numbers:
                        invalid_ref = True
                    page_refs.extend(numbers)
        if not str(source.get("source") or "").strip() or not pages:
            source_missing.append(node_id)
            continue
        if invalid_ref or not page_refs or any(page not in pages for page in page_refs):
            citation_invalid.append(node_id)
            continue
        eligible.append(node_id)

    if source_missing:
        message = "No verified instructional source is available for: " + ", ".join(source_missing)
        _add_diagnostic(lesson, "source_unavailable", message, source_missing)
        lesson["warnings"].append(message)
    if citation_invalid:
        message = "The lesson cites pages that were not supplied for: " + ", ".join(citation_invalid)
        _add_diagnostic(lesson, "citation_invalid", message, citation_invalid)
        lesson["warnings"].append(message)

    invalid_source_refs: list[str] = []
    for item in lesson.get("sources", []):
        atom_id = str(item.get("atom_id") or "")
        numbers: list[str] = []
        numbers.extend(page_numbers_from_ref(item.get("ref")))
        numbers.extend(page_numbers_from_ref(item.get("page")))
        numbers = list(dict.fromkeys(numbers))
        if atom_id:
            target_pages = normalized_pages.get(atom_id, set())
            has_value = bool(item.get("ref") or item.get("page"))
            if has_value and (not numbers or not target_pages
                              or any(number not in target_pages for number in numbers)):
                invalid_source_refs.append(atom_id)
        elif (item.get("ref") or item.get("page")) and (
                not numbers or any(number not in all_pages for number in numbers)):
            invalid_source_refs.append("unscoped")
    if invalid_source_refs:
        message = "A source reference does not match the supplied passages."
        _add_diagnostic(lesson, "citation_invalid", message, invalid_source_refs)
        lesson["warnings"].append(message)
        eligible = []

    accepted = []
    if eligible:
        system = ("Lesson coverage verifier v1. Assess each atom independently using only its supplied source. "
                  "Return JSON {assessments:[{atom_id:string, explains:boolean, grounded:boolean}]} with exactly "
                  "one assessment per supplied atom. "
                  "explains is true only when the sections actually explain the learning objective, not merely "
                  "repeat the title, describe missing material, or assert coverage. grounded is true only if "
                  "the source supports the explanation and citations. Do not award benefit of the doubt.")
        payload = [{"atom_id": node_id, "title": sources[node_id].get("title"),
                    "objective": sources[node_id].get("objective"), "source": sources[node_id].get("source"),
                    "pages": sorted(normalized_pages.get(node_id, set()), key=int),
                    "sections": [section for section in lesson["sections"] if node_id in section.get("atom_ids", [])]}
                   for node_id in eligible]
        try:
            result = _json(complete(system, json.dumps({"atoms": payload}, ensure_ascii=False), 1200))
            assessments = result.get("assessments") if isinstance(result, Mapping) else None
            if not isinstance(assessments, list):
                raise LessonError("Invalid coverage assessment.")
            by_id = {}
            for item in assessments:
                if not isinstance(item, Mapping):
                    raise LessonError("Invalid coverage assessment.")
                atom_id = str(item.get("atom_id") or "")
                if (atom_id not in eligible or not isinstance(item.get("explains"), bool)
                        or not isinstance(item.get("grounded"), bool)):
                    raise LessonError("Invalid coverage assessment.")
                assessment = {"explains": item["explains"], "grounded": item["grounded"]}
                if atom_id in by_id and by_id[atom_id] != assessment:
                    raise LessonError("Conflicting coverage assessment.")
                by_id[atom_id] = assessment
            if set(by_id) != set(eligible):
                raise LessonError("Invalid coverage assessment.")
            objective_missing: list[str] = []
            ungrounded: list[str] = []
            for node_id in eligible:
                explains = by_id[node_id]["explains"]
                grounded = by_id[node_id]["grounded"]
                if not explains:
                    objective_missing.append(node_id)
                if not grounded:
                    ungrounded.append(node_id)
                if explains and grounded:
                    accepted.append(node_id)
            if objective_missing:
                message = "The lesson does not explain the learning objective for: " + ", ".join(objective_missing)
                _add_diagnostic(lesson, "objective_not_explained", message, objective_missing)
                lesson["warnings"].append(message)
            if ungrounded:
                message = ("The lesson's explanation is not supported by the supplied source passages for: "
                           + ", ".join(ungrounded))
                _add_diagnostic(lesson, "semantic_ungrounded", message, ungrounded)
                lesson["warnings"].append(message)
        except LessonError:
            message = "Semantic verification returned an invalid response."
            _add_diagnostic(lesson, "verifier_invalid_response", message, eligible)
            lesson["warnings"].append(message)
        except Exception:
            message = "Semantic verification service is unavailable."
            _add_diagnostic(lesson, "verifier_unavailable", message, eligible)
            lesson["warnings"].append(message)
    missing = [str(node_id) for node_id in unit.get("atom_ids", []) if str(node_id) not in accepted]
    lesson["covered_atom_ids"] = accepted
    lesson["validated"] = not missing
    lesson["provenance"] = "source_grounded" if accepted else "unverified"
    if missing:
        lesson["warnings"].append("Teaching coverage is unverified for: " + ", ".join(missing))
        diagnosed = {
            str(atom)
            for diagnostic in lesson.get("diagnostics", [])
            for atom in diagnostic.get("atoms") or []
        }
        unexplained = [node_id for node_id in missing if node_id not in diagnosed]
        if unexplained:
            message = "The lesson does not explain the learning objective for: " + ", ".join(unexplained)
            _add_diagnostic(lesson, "objective_not_explained", message, unexplained)


def plain_lesson(raw: str, unit: Mapping, config: Mapping | None = None) -> dict:
    """Backward-compatible name for a readable Markdown lesson recovery."""
    return markdown_lesson(raw, unit, config)


def contains_lesson_json(raw: str) -> bool:
    return bool(re.search(r'\{\s*"(?:unit_?id|title|introduction|sections)"\s*:', str(raw or "")))


def _partial_lesson(raw: str, unit: Mapping) -> str:
    fields = re.finditer(r'"(title|introduction|content)"\s*:\s*("(?:\\.|[^"\\])*")', raw)
    title = str(unit.get("title") or "Lesson")
    blocks = []
    section_title = None
    for match in fields:
        try:
            value = json.loads(match.group(2)).strip()
        except (ValueError, AttributeError):
            continue
        if not value:
            continue
        key = match.group(1)
        if key == "title":
            if not blocks:
                title = value
            else:
                section_title = value
        elif key == "introduction":
            blocks.append(value)
        else:
            blocks.extend([f"## {section_title or 'Explanation'}", value])
            section_title = None
    if not blocks:
        raise LessonError("The lesson response was incomplete and contained no readable explanation. Please rework this unit.")
    return "\n\n".join([f"# {title}", *blocks,
                        "**This lesson was incomplete. Rework the unit to generate the full lesson.**"])


def markdown_lesson(raw: str, unit: Mapping, config: Mapping | None = None) -> dict:
    """Recover usable model output as rendered Markdown after schema repair fails."""
    cfg = config or adaptive_config.CONFIG
    limit = int(cfg["lesson"]["max_text_chars"])
    text = str(raw or "").strip()
    if not text:
        raise LessonError("The teaching agent returned an empty lesson.")

    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3].rstrip()

    blocks: list[str] = []
    try:
        data = _json(text)
    except LessonError:
        data = None
    if isinstance(data, Mapping):
        title = _line(data.get("title"), 200) or str(unit.get("title") or "Lesson")
        blocks.append(f"# {title}")
        intro = _block(data.get("introduction"), limit)
        if intro:
            blocks.append(intro)
        for index, section in enumerate(data.get("sections") or [], start=1):
            if isinstance(section, Mapping):
                section_title = _line(section.get("title"), 200) or f"Section {index}"
                content = _block(section.get("content"), limit)
                formulas = _lines(section.get("formulas"), 1000)
                examples = _lines(section.get("examples"), limit)
            else:
                section_title = f"Section {index}"
                content = _block(section, limit)
                formulas, examples = [], []
            if not content:
                continue
            blocks.extend([f"## {section_title}", content])
            if formulas:
                blocks.extend(["### Formulas", *[f"- {formula}" for formula in formulas]])
            if examples:
                blocks.extend(["### Examples", *[f"- {example}" for example in examples]])
        for key, heading in (("worked_examples", "Worked examples"),
                             ("common_mistakes", "Common mistakes"),
                             ("summary", "Summary"), ("key_takeaways", "Key takeaways")):
            values = _lines(data.get(key), limit)
            if values:
                blocks.extend([f"## {heading}", *[f"- {value}" for value in values]])
        source_refs = _lines(data.get("source_refs"), 200)
        if not source_refs:
            source_refs = _lines(data.get("sources"), 200)
        if source_refs:
            blocks.extend(["## Sources", *[f"- {value}" for value in source_refs]])
        if len(blocks) == 1:
            alternate = _block(data.get("markdown") or data.get("content") or data.get("explanation")
                               or data.get("lesson") or data.get("text"), limit)
            if alternate:
                blocks.append(alternate)
        text = "\n\n".join(blocks).strip()
    elif contains_lesson_json(text):
        text = _partial_lesson(text, unit)

    title = str(unit.get("title") or "Lesson")
    if not text.startswith("# "):
        text = f"# {title}\n\n## Explanation\n\n{text}"
    elif not re.search(r"^#{2,6}\s+", text, flags=re.MULTILINE):
        first_line, _, body = text.partition("\n")
        text = f"{first_line}\n\n## Explanation\n\n{body.strip()}"
    return {
        "unit_id": str(unit.get("unit_id") or ""),
        "title": title,
        "depth": str(unit.get("teaching_depth") or "standard"),
        "introduction": "",
        "sections": [{
            "title": title,
            "atom_ids": [],
            "content": text[:limit],
            "formulas": [],
            "examples": [],
            "source_refs": [],
        }],
        "markdown": text[:limit],
        "worked_examples": [],
        "common_mistakes": [],
        "summary": [],
        "key_takeaways": [],
        "covered_atom_ids": [],
        "sources": [],
        "limitations": "",
        "format": "plain",
        "validated": False,
        "warnings": ["This lesson could not be verified for complete topic coverage. Rework the unit if anything is missing."],
        "diagnostics": [],
    }


def build_expansion_prompt(course: Any, chapter_title: str, unit: Mapping | None,
                           atom: Mapping, source: str, prerequisites: Iterable[Mapping] | None,
                           score: Any, reason: str,
                           config: Mapping | None = None) -> tuple[str, str, int]:
    """Return ``(system, user, max_tokens)`` for targeted extra help on one atom."""
    cfg = config or adaptive_config.CONFIG
    budget = int(cfg["expansion"]["max_tokens"])
    limit = int(cfg["lesson"]["max_source_chars"])
    system = (
        "You are a course teaching agent helping a learner who struggled with ONE concept. "
        "Use only the supplied book passages; never add outside knowledge, never invent "
        "formulas, and state a limitation when the passages do not support an explanation. "
        "Explain the concept again in a different, more concrete way, add one new worked "
        "example the source supports, and give one practice question with its answer. "
        "Do not repeat the whole lesson. Answer with JSON only: {introduction:string, "
        "key_points:[string], example:string, practice:string, answer:string, "
        "source_refs:[string], limitations:string}."
    )
    user = json.dumps({
        "course": course,
        "chapter": chapter_title,
        "unit": (unit or {}).get("title"),
        "atom": {"node_id": atom.get("node_id"), "title": atom.get("title"),
                 "learning_objective": atom.get("learning_objective")},
        "previous_score": score,
        "struggle_reason": reason,
        "prerequisites": [{"title": item.get("title"), "status": item.get("status")}
                          for item in (prerequisites or [])][:8],
        "source_passages": str(source or "")[:limit],
    }, ensure_ascii=False)
    return system, user, budget


def parse_expansion(raw: str, atom: Mapping, config: Mapping | None = None) -> dict:
    """Validate targeted-help output, degrading to plain text when needed."""
    cfg = config or adaptive_config.CONFIG
    limit = int(cfg["lesson"]["max_text_chars"])
    try:
        data = _json(raw)
        if not isinstance(data, Mapping):
            raise LessonError("The extra explanation was not an object.")
        return {
            "atom_id": str(atom.get("node_id") or ""),
            "title": str(atom.get("title") or ""),
            "introduction": _block(data.get("introduction"), limit),
            "key_points": _lines(data.get("key_points"), limit),
            "example": _block(data.get("example"), limit),
            "practice": _block(data.get("practice"), limit),
            "answer": _block(data.get("answer"), limit),
            "source_refs": _lines(data.get("source_refs"), 200),
            "limitations": _line(data.get("limitations"), 600),
            "format": "structured",
        }
    except LessonError:
        content = str(raw or "").strip()[:limit]
        if not content:
            raise LessonError("The teaching agent returned an empty explanation.") from None
        return {
            "atom_id": str(atom.get("node_id") or ""),
            "title": str(atom.get("title") or ""),
            "introduction": "",
            "key_points": [],
            "example": "",
            "practice": "",
            "answer": "",
            "source_refs": [],
            "limitations": "",
            "content": content,
            "format": "plain",
        }
