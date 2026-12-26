import json

import pytest

from knowledge_graph.sources.atom_sources import (
    assess_objective_support,
    build_source_passages,
    component_support,
    objective_components,
)
from knowledge_graph.sources.source_support import make_semantic_verifier


def chunk(chunk_id, page, text, quality="ok"):
    return {
        "chunk_id": chunk_id, "page_number": page, "content": text,
        "provenance": "document",
        "extraction_metadata": {"quality_status": quality, "extractor": "pypdf"},
    }


def atom(title="Mahalanobis distance", summary="Euclidean distance formula",
         objective="The learner can explain Mahalanobis distance", **extra):
    return {"title": title, "summary": summary, "learning_objective": objective,
            "type": "concept", **extra}


def passages(*items):
    return build_source_passages(list(items), "doc")


def supported_verifier(chunk_ids, evidence=None):
    def verify(atom_, accepted, components):
        return {
            "status": "supported",
            "components": [{
                "component": components[0]["component"] if components else "component",
                "status": "supported",
                "supporting_chunk_ids": list(chunk_ids),
                "evidence": list(evidence or []),
            }],
            "notes": "",
        }
    return verify


# ----------------------------- deterministic support -----------------------------

def test_relevant_passage_with_sufficient_evidence_is_verified():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance is defined using the covariance matrix. "
                       "Euclidean distance formula uses identity covariance."))
    verdict = assess_objective_support(a, p)
    assert verdict["status"] == "verified"
    assert verdict["support_method"] == "deterministic"
    assert verdict["accepted_chunk_ids"] == ["doc_p85_c1"]


def test_relevant_passage_with_insufficient_evidence_is_not_verified():
    a = atom(objective="The learner can derive the Mahalanobis distance from the covariance matrix")
    # Mentions the concept but not the derivation/interpretation the objective needs.
    p = passages(chunk("doc_p85_c1", 85, "Mahalanobis distance."))
    verdict = assess_objective_support(a, p)
    assert verdict["status"] in {"unverified", "insufficient"}
    assert verdict["status"] != "verified"


def test_several_passages_collectively_cover_the_objective():
    a = atom(summary="Euclidean distance", objective="The learner can compare Euclidean and Mahalanobis distances")
    p = passages(
        chunk("doc_p78_c1", 78, "Mahalanobis distance uses the covariance matrix."),
        chunk("doc_p85_c1", 85, "Euclidean distance formula in the transformed space."),
    )
    verdict = assess_objective_support(a, p)
    assert verdict["status"] == "verified"
    assert set(verdict["accepted_chunk_ids"]) == {"doc_p78_c1", "doc_p85_c1"}


def test_keyword_overlap_without_conceptual_support_is_downgraded():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance Euclidean distance formula mention only."))
    # Deterministic relevance passes on keyword overlap...
    deterministic = assess_objective_support(a, p)
    assert deterministic["status"] == "verified"
    # ...but a semantic verifier that finds no actual conceptual support downgrades it.
    verdict = assess_objective_support(a, p, semantic_verifier=lambda atom_, acc, comps: {
        "status": "insufficient",
        "components": [{"component": comps[0]["component"], "status": "unsupported",
                        "supporting_chunk_ids": [], "evidence": []}],
    })
    assert verdict["status"] == "insufficient"
    assert verdict["support_method"] == "semantic"


def test_exercise_only_source_for_theoretical_atom_is_insufficient():
    a = atom()
    p = passages(chunk("doc_p96_c1", 96,
                       "تمرینات: Mahalanobis distance and Euclidean distance problems."))
    verdict = assess_objective_support(a, p)
    assert verdict["status"] == "insufficient"
    assert verdict["accepted_chunk_ids"] == []


def test_toc_only_source_is_insufficient():
    a = atom()
    p = passages(chunk("doc_p2_c1", 2,
                       "Mahalanobis distance .... 85\nEuclidean distance .... 86"))
    verdict = assess_objective_support(a, p)
    assert verdict["status"] == "insufficient"
    assert any(item["reason"] == "toc_entry" for item in verdict["rejected"])


def test_degraded_extraction_is_surfaced_not_rejected():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance is defined using the covariance matrix. "
                       "Euclidean distance formula uses identity covariance.", quality="degraded"))
    verdict = assess_objective_support(a, p)
    assert verdict["status"] == "verified"
    assert verdict["extraction_quality"]["has_degraded_extraction"] is True
    assert verdict["extraction_quality"]["degraded_chunk_ids"] == ["doc_p85_c1"]


def test_failed_extraction_is_rejected():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance is defined using the covariance matrix.", quality="failed"))
    verdict = assess_objective_support(a, p)
    assert verdict["accepted_chunk_ids"] == []
    assert any(item["reason"] == "extraction_failed" for item in verdict["rejected"])


def test_missing_source_is_explicitly_insufficient():
    verdict = assess_objective_support(atom(), [])
    assert verdict["status"] == "insufficient"
    assert verdict["accepted_chunk_ids"] == []


# ----------------------------- semantic verification -----------------------------

def test_semantic_verifier_timeout_fails_closed():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance is defined using the covariance matrix. "
                       "Euclidean distance formula uses identity covariance."))

    def timeout(atom_, accepted, components):
        raise TimeoutError("verifier timed out")

    verdict = assess_objective_support(a, p, semantic_verifier=timeout)
    assert verdict["status"] == "unverified"
    assert verdict["semantic"]["status"] == "unavailable"


def test_semantic_verifier_malformed_response_fails_closed():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance is defined using the covariance matrix. "
                       "Euclidean distance formula uses identity covariance."))
    verdict = assess_objective_support(a, p, semantic_verifier=lambda atom_, acc, comps: {"components": []})
    assert verdict["status"] == "unverified"
    assert verdict["semantic"]["status"] == "unavailable"


def test_semantic_verifier_supported_with_real_evidence_is_verified():
    a = atom()
    text = "Mahalanobis distance is defined using the covariance matrix. Euclidean distance formula uses identity covariance."
    p = passages(chunk("doc_p85_c1", 85, text))
    verdict = assess_objective_support(
        a, p, semantic_verifier=supported_verifier(["doc_p85_c1"], ["defined using the covariance matrix"]),
    )
    assert verdict["status"] == "verified"
    assert verdict["components"][0]["status"] == "supported"


def test_fabricated_citation_is_rejected():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance is defined using the covariance matrix. "
                       "Euclidean distance formula uses identity covariance."))
    verdict = assess_objective_support(a, p, semantic_verifier=supported_verifier(["invented_chunk"], ["x"]))
    assert verdict["status"] == "insufficient"
    assert "invented_chunk" in verdict["semantic"]["fabricated_chunk_ids"]
    assert verdict["components"][0]["status"] == "unsupported"


def test_fabricated_evidence_quote_downgrades_component():
    a = atom()
    p = passages(chunk("doc_p85_c1", 85,
                       "Mahalanobis distance is defined using the covariance matrix. "
                       "Euclidean distance formula uses identity covariance."))
    verdict = assess_objective_support(
        a, p, semantic_verifier=supported_verifier(["doc_p85_c1"], ["a quote that is nowhere in the passage"]),
    )
    assert verdict["status"] == "unverified"
    assert verdict["components"][0]["status"] == "partial"
    assert verdict["components"][0]["evidence"] == []


def test_semantic_verifier_cannot_promote_a_rejected_passage():
    a = atom()
    p = passages(
        chunk("doc_p2_c1", 2, "Mahalanobis distance .... 85\nEuclidean distance .... 86"),  # TOC
        chunk("doc_p85_c1", 85,
              "Mahalanobis distance is defined using the covariance matrix. "
              "Euclidean distance formula uses identity covariance."),
    )
    verdict = assess_objective_support(
        a, p, semantic_verifier=supported_verifier(["doc_p2_c1", "doc_p85_c1"], ["covariance matrix"]),
    )
    # The TOC passage stays rejected even though the verifier cited it.
    assert "doc_p2_c1" in {item["chunk_id"] for item in verdict["rejected"]}
    assert "doc_p2_c1" not in verdict["accepted_chunk_ids"]
    assert verdict["status"] == "verified"


def test_objective_components_are_verified_individually():
    a = atom(objective="The learner can compare Euclidean distance and Mahalanobis distance")
    components = objective_components(a)
    assert len(components) >= 2
    p = passages(chunk("doc_p85_c1", 85, "Euclidean distance and Mahalanobis distance formulas."))
    support = component_support(components, p)
    assert all(item["status"] in {"supported", "partial", "unsupported"} for item in support)
    assert any(item["supporting_chunk_ids"] for item in support)


def test_make_semantic_verifier_parses_llm_verdict():
    a = atom()
    text = "Mahalanobis distance is defined using the covariance matrix. Euclidean distance formula uses identity covariance."
    p = passages(chunk("doc_p85_c1", 85, text))
    raw = json.dumps({
        "components": [{
            "component": "explain Mahalanobis distance",
            "status": "supported",
            "supporting_chunk_ids": ["doc_p85_c1"],
            "evidence": ["defined using the covariance matrix"],
        }],
        "notes": "ok",
    })
    verifier = make_semantic_verifier(generate=lambda messages, system: (raw, {}))
    verdict = assess_objective_support(a, p, semantic_verifier=verifier)
    assert verdict["status"] == "verified"
    assert verdict["semantic"]["status"] == "supported"


def test_semantic_verifier_accepts_evidence_objects():
    a = atom()
    text = "Mahalanobis distance is defined using the covariance matrix. Euclidean distance formula uses identity covariance."
    p = passages(chunk("doc_p85_c1", 85, text))
    raw = json.dumps({
        "components": [{
            "component": "explain Mahalanobis distance",
            "status": "supported",
            "supporting_chunk_ids": ["doc_p85_c1"],
            "evidence": [{"chunk_id": "doc_p85_c1", "quote": "defined using the covariance matrix"}],
        }],
        "notes": "ok",
    })
    verifier = make_semantic_verifier(generate=lambda messages, system: (raw, {}))
    verdict = assess_objective_support(a, p, semantic_verifier=verifier)
    assert verdict["status"] == "verified"
    assert verdict["components"][0]["evidence"] == ["defined using the covariance matrix"]


# ----------------------------- controlled semantic upgrade -----------------------------

UNVERIFIED_ATOM = {
    "title": "Mahalanobis distance",
    "summary": "Euclidean distance formula in transformed space",
    "learning_objective": "The learner can compare Euclidean and Mahalanobis distances",
    "type": "concept",
}
UNVERIFIED_TEXT = "Mahalanobis distance uses covariance; Euclidean distance appears here."

VERIFIED_ATOM = {
    "title": "Euclidean and Mahalanobis distance",
    "summary": "Euclidean distance and Mahalanobis distance formulas",
    "learning_objective": "The learner can compare Euclidean distance and Mahalanobis distance",
    "type": "concept",
}
VERIFIED_TEXT = "Euclidean distance and Mahalanobis distance formulas using covariance."


def _component_verdicts(components, chunk_ids, quotes, *, include=None, extra=None):
    verdicts = []
    for index, component in enumerate(components):
        if include is not None and component["component_id"] not in include:
            continue
        verdicts.append({
            "component_id": component["component_id"],
            "component": component["component"],
            "status": "supported",
            "supporting_chunk_ids": list(chunk_ids),
            "evidence": [quotes[index % len(quotes)]],
        })
    if extra:
        verdicts.extend(extra)
    return {"components": verdicts, "notes": "ok"}


def _unverified_passage():
    return passages(chunk("doc_p85_c1", 85, UNVERIFIED_TEXT))


def _verified_passage():
    return passages(chunk("doc_p85_c1", 85, VERIFIED_TEXT))


def test_unverified_plus_complete_semantic_confirmation_is_semantically_verified():
    p = _unverified_passage()
    deterministic = assess_objective_support(UNVERIFIED_ATOM, p)
    assert deterministic["deterministic_status"] == "unverified"
    assert deterministic["theoretical_coverage"] < 0.4

    def verifier(atom_, accepted, components):
        return _component_verdicts(
            components, ["doc_p85_c1"],
            ["Mahalanobis distance uses covariance", "Euclidean distance appears here"],
        )

    verdict = assess_objective_support(UNVERIFIED_ATOM, p, semantic_verifier=verifier)
    assert verdict["status"] == "semantically_verified"
    assert verdict["deterministic_status"] == "unverified"
    assert verdict["semantic_status"] == "supported"
    assert verdict["semantic_upgrade"] is True
    assert verdict["semantic"]["complete"] is True


def test_unrelated_rejected_toc_chunk_does_not_block_semantic_upgrade():
    p = passages(
        chunk("doc_p2_c1", 2, "Mahalanobis distance .... 85\nEuclidean distance .... 86"),
        chunk("doc_p85_c1", 85, UNVERIFIED_TEXT),
    )

    def verifier(atom_, accepted, components):
        return _component_verdicts(
            components, ["doc_p85_c1"],
            ["Mahalanobis distance uses covariance", "Euclidean distance appears here"],
        )

    verdict = assess_objective_support(UNVERIFIED_ATOM, p, semantic_verifier=verifier)
    assert any(item["reason"] == "toc_entry" for item in verdict["rejected"])
    assert "doc_p2_c1" not in verdict["accepted_chunk_ids"]
    assert verdict["status"] == "semantically_verified"


def test_unverified_plus_incomplete_semantic_confirmation_stays_unverified():
    p = _unverified_passage()

    def verifier(atom_, accepted, components):
        # Omit the second component entirely.
        return _component_verdicts(
            components, ["doc_p85_c1"],
            ["Mahalanobis distance uses covariance"],
            include={"c1"},
        )

    verdict = assess_objective_support(UNVERIFIED_ATOM, p, semantic_verifier=verifier)
    assert verdict["status"] == "unverified"
    assert verdict["semantic_status"] == "partial"
    assert verdict["semantic_upgrade"] is False
    assert verdict["semantic"]["complete"] is False
    assert "c2" in verdict["semantic"]["missing_component_ids"]


def test_unverified_plus_fabricated_chunk_id_is_insufficient():
    p = _unverified_passage()

    def verifier(atom_, accepted, components):
        return _component_verdicts(
            components, ["invented_chunk"],
            ["Mahalanobis distance uses covariance", "Euclidean distance appears here"],
        )

    verdict = assess_objective_support(UNVERIFIED_ATOM, p, semantic_verifier=verifier)
    assert verdict["status"] == "insufficient"
    assert verdict["semantic_status"] == "insufficient"
    assert verdict["semantic_upgrade"] is False
    assert "invented_chunk" in verdict["semantic"]["fabricated_chunk_ids"]


def test_insufficient_relevance_is_never_upgraded_by_semantic_verifier():
    a = atom()
    p = passages(chunk("doc_p90_c1", 90, "Naive Bayes classification with independent features."))
    called = {"n": 0}

    def verifier(atom_, accepted, components):
        called["n"] += 1
        return _component_verdicts(
            components, ["doc_p90_c1"], ["Naive Bayes classification"]
        )

    verdict = assess_objective_support(a, p, semantic_verifier=verifier)
    assert verdict["status"] == "insufficient"
    assert verdict["deterministic_status"] == "insufficient"
    assert verdict["semantic_status"] == "not_run"
    assert verdict["support_method"] == "deterministic"
    assert called["n"] == 0


def test_verified_plus_semantic_timeout_fails_closed():
    p = _verified_passage()

    def timeout(atom_, accepted, components):
        raise TimeoutError("verifier timed out")

    verdict = assess_objective_support(VERIFIED_ATOM, p, semantic_verifier=timeout)
    assert verdict["status"] == "unverified"
    assert verdict["deterministic_status"] == "verified"
    assert verdict["semantic_status"] == "unavailable"


def test_verified_plus_unsupported_quote_downgrades():
    p = _verified_passage()

    def verifier(atom_, accepted, components):
        return _component_verdicts(
            components, ["doc_p85_c1"], ["a quote that is nowhere in the passage"],
        )

    verdict = assess_objective_support(VERIFIED_ATOM, p, semantic_verifier=verifier)
    assert verdict["status"] == "unverified"
    assert verdict["semantic_status"] == "partial"
    assert all(component["evidence"] == [] for component in verdict["components"])


def test_verified_plus_missing_component_is_never_verified():
    p = _verified_passage()

    def verifier(atom_, accepted, components):
        return _component_verdicts(
            components, ["doc_p85_c1"],
            ["Euclidean distance and Mahalanobis distance formulas"],
            include={"c1"},
        )

    verdict = assess_objective_support(VERIFIED_ATOM, p, semantic_verifier=verifier)
    assert verdict["status"] == "unverified"
    assert verdict["semantic_status"] == "partial"
    assert verdict["semantic"]["complete"] is False
    assert verdict["semantic"]["missing_component_ids"] == ["c2"]


def test_verified_plus_all_components_supported_stays_verified():
    p = _verified_passage()

    def verifier(atom_, accepted, components):
        return _component_verdicts(
            components, ["doc_p85_c1"],
            ["Euclidean distance and Mahalanobis distance formulas"],
        )

    verdict = assess_objective_support(VERIFIED_ATOM, p, semantic_verifier=verifier)
    assert verdict["status"] == "verified"
    assert verdict["semantic_status"] == "supported"
    assert verdict["semantic"]["complete"] is True
    assert verdict["semantic_upgrade"] is False


def test_failed_extraction_with_positive_semantic_response_stays_insufficient():
    a = atom()
    p = passages(chunk(
        "doc_p85_c1", 85,
        "Mahalanobis distance is defined using the covariance matrix.",
        quality="failed",
    ))
    called = {"n": 0}

    def verifier(atom_, accepted, components):
        called["n"] += 1
        return _component_verdicts(
            components, ["doc_p85_c1"], ["Mahalanobis distance is defined"]
        )

    verdict = assess_objective_support(a, p, semantic_verifier=verifier)
    assert verdict["status"] == "insufficient"
    assert verdict["accepted_chunk_ids"] == []
    assert verdict["semantic_status"] == "not_run"
    assert called["n"] == 0
    assert any(item["reason"] == "extraction_failed" for item in verdict["rejected"])


def test_duplicate_unknown_and_malformed_components_cannot_produce_verified():
    p = _verified_passage()

    def duplicate(atom_, accepted, components):
        first = _component_verdicts(
            components, ["doc_p85_c1"],
            ["Euclidean distance and Mahalanobis distance formulas"],
            include={"c1"},
        )["components"][0]
        return {"components": [first, dict(first)], "notes": "dup"}

    verdict = assess_objective_support(VERIFIED_ATOM, p, semantic_verifier=duplicate)
    assert verdict["status"] != "verified"
    assert verdict["semantic"]["complete"] is False
    assert "c1" in verdict["semantic"]["duplicate_component_ids"]

    def unknown(atom_, accepted, components):
        return _component_verdicts(
            components, ["doc_p85_c1"],
            ["Euclidean distance and Mahalanobis distance formulas"],
            extra=[{
                "component_id": "c9",
                "component": "invented component",
                "status": "supported",
                "supporting_chunk_ids": ["doc_p85_c1"],
                "evidence": ["Euclidean distance and Mahalanobis distance formulas"],
            }],
        )

    verdict = assess_objective_support(VERIFIED_ATOM, p, semantic_verifier=unknown)
    assert verdict["status"] != "verified"
    assert verdict["semantic"]["complete"] is False
    assert "c9" in verdict["semantic"]["unknown_component_ids"]

    def malformed(atom_, accepted, components):
        return {"components": ["not-an-object"], "notes": "bad"}

    verdict = assess_objective_support(VERIFIED_ATOM, p, semantic_verifier=malformed)
    assert verdict["semantic"]["status"] == "unavailable"
    assert verdict["status"] == "unverified"


def test_fabricated_evidence_chunk_id_is_not_remapped_to_a_real_passage():
    a = atom()
    text = "Mahalanobis distance is defined using the covariance matrix. Euclidean distance formula uses identity covariance."
    p = passages(chunk("doc_p85_c1", 85, text))

    def verifier(atom_, accepted, components):
        return {"components": [{
            "component_id": components[0]["component_id"],
            "component": components[0]["component"],
            "status": "supported",
            "supporting_chunk_ids": ["doc_p85_c1"],
            "evidence": [{"chunk_id": "invented_chunk",
                          "quote": "defined using the covariance matrix"}],
        }]}

    verdict = assess_objective_support(a, p, semantic_verifier=verifier)
    assert verdict["components"][0]["evidence"] == []
    assert verdict["components"][0]["status"] == "partial"
    assert verdict["status"] == "unverified"
    assert "invented_chunk" in verdict["semantic"]["fabricated_chunk_ids"]


def test_semantic_verification_cannot_rely_solely_on_exercise_passages():
    a = atom()
    p = passages(
        chunk("doc_p85_c1", 85,
              "Mahalanobis distance is defined using the covariance matrix. "
              "Euclidean distance formula uses identity covariance."),
        chunk("doc_p96_c1", 96,
              "Exercise: Mahalanobis distance and Euclidean distance problems."),
    )

    def verifier(atom_, accepted, components):
        return {"components": [{
            "component_id": components[0]["component_id"],
            "component": components[0]["component"],
            "status": "supported",
            "supporting_chunk_ids": ["doc_p96_c1"],
            "evidence": ["Mahalanobis distance and Euclidean distance problems"],
        }]}

    verdict = assess_objective_support(a, p, semantic_verifier=verifier)
    assert verdict["status"] == "unverified"
    assert verdict["semantic_status"] == "supported"
    assert any("no theoretical passage" in reason for reason in verdict["reasons"])


# ----------------------------- real Persian document regression -----------------------------

PERSIAN_DOC_ID = "7c8ce74fa0d62eaf58c3e5e854720fcb110996820e30a156155e0f7e57afe74b"


def _persian_pdf():
    from pathlib import Path
    import hashlib

    root = Path(__file__).resolve().parents[5]
    for candidate in sorted((root / ".graph_jobs").glob("*/upload.pdf")):
        try:
            if hashlib.sha256(candidate.read_bytes()).hexdigest() == PERSIAN_DOC_ID:
                return candidate
        except OSError:
            continue
    return None


def _persian_atom():
    return {
        "title": "نمادهای فاصله در طبقه‌بندی",
        "summary": (
            "بیان نمادهای فاصله‌ی اقلیدسی (X−μ_i)^T(X−μ_i) و فاصله‌ی ماهالونبیس "
            "(X−μ_i)^TΣ^{-1}(X−μ_i) برای انتخاب کلاس نزدیک‌تر."
        ),
        "learning_objective": (
            "The learner can نمادهای فاصله اقلیدسی و ماهالونبیس را برای انتخاب "
            "نزدیک‌ترین کلاس در طبقه‌بندی به‌صورت درست بیان و تفسیر کند."
        ),
        "type": "concept",
    }


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_persian_pdf_end_to_end_retrieval_support_and_extraction_quality():
    from pypdf import PdfReader

    from knowledge_graph.sources import chunk_store, pdf_text
    from knowledge_graph.stages.stage_05_metadata.source_retrieval import hybrid_retrieve

    if not chunk_store.chunk_path(PERSIAN_DOC_ID).exists():
        pytest.skip("investigated Persian PDF chunk store is not present")
    pdf = _persian_pdf()
    if pdf is None:
        pytest.skip("investigated Persian PDF is not present")
    rows = chunk_store.load_chunks(PERSIAN_DOC_ID)
    if not rows:
        pytest.skip("investigated Persian PDF chunks are unavailable")

    reader = PdfReader(str(pdf))
    metadata_by_page: dict[int, dict] = {}
    chunks = []
    for row in rows:
        page = row["page_number"]
        if page not in metadata_by_page:
            _, metadata = pdf_text.extract_page(reader.pages[page - 1], pdf, page - 1, reader=reader)
            metadata_by_page[page] = metadata
        chunks.append({
            "chunk_id": row["chunk_id"], "page_number": page,
            "content": row["content"], "provenance": row["provenance"],
            "extraction_metadata": metadata_by_page[page],
        })

    atom = _persian_atom()
    candidates = hybrid_retrieve(atom, all_chunks=chunks, k=8, expand_neighbors=True)
    passages = build_source_passages(candidates, PERSIAN_DOC_ID)
    verdict = assess_objective_support(
        atom, passages, corpus_texts=[chunk["content"] for chunk in chunks],
    )

    accepted_pages = {
        passage["page_number"]
        for passage in passages
        if passage["chunk_id"] in set(verdict["accepted_chunk_ids"])
    }
    rejected_pages = {
        passage["page_number"]
        for passage in passages
        if passage["chunk_id"] in {item["chunk_id"] for item in verdict["rejected"]}
    }
    assert {78, 85, 86} <= accepted_pages
    assert not ({90, 96} & accepted_pages)
    assert verdict["status"] == "verified"
    # Real extraction quality is carried into the support verdict.
    assert verdict["extraction_quality"]["has_degraded_extraction"] is True
    assert verdict["extraction_quality"]["counts"]["degraded"] > 0

    # Pages 90 and 96 are not sufficient theoretical evidence on their own.
    wrong = [chunk for chunk in chunks if chunk["page_number"] in (90, 96)]
    wrong_passages = build_source_passages(wrong, PERSIAN_DOC_ID)
    wrong_verdict = assess_objective_support(
        atom, wrong_passages, corpus_texts=[chunk["content"] for chunk in chunks],
    )
    assert wrong_verdict["status"] == "insufficient"
    assert wrong_verdict["accepted_chunk_ids"] == []
