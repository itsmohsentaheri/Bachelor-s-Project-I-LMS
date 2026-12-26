import json

from knowledge_graph.sources.atom_sources import (
    SOURCE_COVERAGE_STATUSES,
    build_source_passage,
    build_source_passages,
    classify_source_type,
    content_hash,
    extraction_metadata,
    validate_passage,
    verify_source_relevance,
)
from knowledge_graph.stages.stage_05_metadata.source_retrieval import (
    build_atom_query,
    hybrid_retrieve,
)


def chunk(chunk_id, page, text, provenance="document"):
    return {"chunk_id": chunk_id, "page_number": page, "content": text, "provenance": provenance}


def atom(title="Mahalanobis distance", summary="", objective="", **extra):
    return {
        "title": title,
        "summary": summary,
        "learning_objective": objective,
        "type": "concept",
        **extra,
    }


# ----------------------------- snapshots -----------------------------

def test_complete_chunk_text_is_embedded_not_truncated():
    long_text = "Mahalanobis distance " + ("explanation " * 600)
    passage = build_source_passage(chunk("doc_p85_c1", 85, long_text), "doc")
    assert len(passage["text"]) == len(long_text)
    assert passage["text"] == long_text
    assert passage["content_hash"] == content_hash(long_text)


def test_page_number_and_provenance_are_preserved():
    passage = build_source_passage(chunk("doc_p85_c1", 85, "Euclidean distance"), "doc")
    assert passage["page_number"] == 85
    assert passage["provenance"] == "document"
    assert passage["document_id"] == "doc"


def test_graph_metadata_never_gets_a_synthetic_page():
    passage = build_source_passage(
        chunk("doc_graph_1", 1, "Atom title", provenance="graph_metadata"), "doc"
    )
    assert passage["provenance"] == "graph_metadata"
    assert passage["page_number"] is None


def test_multiple_chunks_keep_order_and_dedupe():
    passages = build_source_passages([
        chunk("doc_p85_c1", 85, "first"),
        chunk("doc_p78_c1", 78, "second"),
        chunk("doc_p85_c1", 85, "first"),
    ], "doc")
    assert [p["chunk_id"] for p in passages] == ["doc_p85_c1", "doc_p78_c1"]
    assert [p["order"] for p in passages] == [0, 1]


def test_one_chunk_can_support_multiple_atoms():
    shared = chunk("doc_p85_c1", 85, "Mahalanobis distance formula")
    first = build_source_passages([shared], "doc")
    second = build_source_passages([shared], "doc")
    assert first[0]["chunk_id"] == second[0]["chunk_id"]
    assert first[0]["content_hash"] == second[0]["content_hash"]


def test_content_hash_matches_original_chunk():
    original = chunk("doc_p85_c1", 85, "Euclidean distance formula")
    passage = build_source_passage(original, "doc")
    assert passage["content_hash"] == content_hash(original["content"])
    assert validate_passage(passage) == []


def test_tampered_text_fails_validation():
    passage = build_source_passage(chunk("doc_p85_c1", 85, "original text"), "doc")
    passage["text"] = "tampered text"
    errors = validate_passage(passage)
    assert any("content_hash mismatch" in error for error in errors)


def test_extraction_metadata_distinguishes_ok_degraded_failed_unknown():
    # Text-only fallback (no PDF ToUnicode signal) must not claim success.
    assert extraction_metadata("good text " * 20)["quality_status"] == "unknown"
    # A clean ToUnicode signal makes the passage "ok".
    assert extraction_metadata("good text " * 20, unmapped_glyph_ratio=0.0)["quality_status"] == "ok"
    # Incomplete ToUnicode mapping flags degraded extraction even with no
    # invalid characters at all.
    assert extraction_metadata("good text " * 20, unmapped_glyph_ratio=0.2)["quality_status"] == "degraded"
    # Replacement characters are a hard failure.
    assert extraction_metadata("\ufffd" * 10 + "text")["quality_status"] == "failed"


def test_legacy_extraction_metadata_without_new_fields_still_validates():
    passage = build_source_passage(
        {"chunk_id": "doc_p5_c1", "page_number": 5, "content": "clean text",
         "provenance": "document",
         "extraction_metadata": {"quality_status": "ok", "extractor": "pypdf"}},
        "doc",
    )
    assert passage["extraction_metadata"] == {"quality_status": "ok", "extractor": "pypdf"}
    assert validate_passage(passage) == []


def test_semantically_verified_is_a_supported_coverage_status():
    assert "semantically_verified" in SOURCE_COVERAGE_STATUSES
    a = atom("Mahalanobis distance", summary="Euclidean distance")
    passages = build_source_passages([
        chunk("doc_p85_c1", 85, "Mahalanobis distance and covariance context."),
    ], "doc")
    # A custom verifier may downgrade but never promote above deterministic.
    verdict = verify_source_relevance(
        a, passages,
        verify_fn=lambda atom_, ps: {"status": "semantically_verified"},
    )
    assert verdict["status"] == "verified"


def test_source_type_classification_is_evidence_based():
    assert classify_source_type("فهرست مطالب\nفصل اول .... 3\nفصل دوم .... 9") == "toc_entry"
    assert classify_source_type("تمرینات فصل ۴: مسائل زیر را حل کنید") == "exercise"
    assert classify_source_type("Example: compute the Euclidean distance between two points.") == "worked_example"
    assert classify_source_type("Mahalanobis distance is defined as (X - mu)^T Sigma^-1 (X - mu).") == "theoretical_explanation"


# ----------------------------- retrieval -----------------------------

def test_query_uses_summary_objective_and_formulas():
    a = atom("Distance symbols", summary="Euclidean and Mahalanobis formulas",
             objective="The learner can compare distances", formulas=["(X-mu)^T Sigma^-1 (X-mu)"])
    query = build_atom_query(a)
    assert "Distance symbols" in query
    assert "Mahalanobis" in query
    assert "compare distances" in query
    assert "Sigma^-1" in query


def test_title_only_is_not_enough_for_retrieval():
    a = atom("Classification", summary="Mahalanobis distance and covariance")
    chunks = [
        chunk("doc_p90_c1", 90, "Classification of data with naive Bayes."),
        chunk("doc_p85_c1", 85, "Mahalanobis distance uses the covariance matrix."),
    ]
    results = hybrid_retrieve(a, all_chunks=chunks, k=1, expand_neighbors=False)
    assert [r["chunk_id"] for r in results] == ["doc_p85_c1"]


def test_neighbor_expansion_reaches_adjacent_chunk():
    a = atom("Mahalanobis distance", summary="Euclidean distance")
    chunks = [
        chunk("doc_p86_c1", 86, "Mahalanobis distance derivation."),
        chunk("doc_p86_c2", 86, "Euclidean distance in transformed space."),
    ]
    results = hybrid_retrieve(a, all_chunks=chunks, k=1, expand_neighbors=True)
    assert {r["chunk_id"] for r in results} == {"doc_p86_c1", "doc_p86_c2"}


# ----------------------------- relevance -----------------------------

def test_exercise_only_is_insufficient_for_theoretical_objective():
    a = atom("Mahalanobis distance", summary="Euclidean distance")
    passages = build_source_passages([
        chunk("doc_p96_c1", 96, "Exercise: Mahalanobis distance and Euclidean distance problems."),
    ], "doc")
    verdict = verify_source_relevance(a, passages)
    assert verdict["status"] == "insufficient"
    assert verdict["accepted_chunk_ids"] == []


def test_toc_entry_is_never_accepted_as_evidence():
    a = atom("Mahalanobis distance", summary="Euclidean distance")
    passages = build_source_passages([
        chunk("doc_p2_c1", 2, "Mahalanobis distance .... 85\nEuclidean distance .... 86"),
    ], "doc")
    verdict = verify_source_relevance(a, passages)
    assert verdict["status"] == "insufficient"
    assert any(item["reason"] == "toc_entry" for item in verdict["rejected"])


def test_multiple_pages_collectively_support_one_atom():
    a = atom("Mahalanobis distance", summary="Euclidean distance and covariance")
    passages = build_source_passages([
        chunk("doc_p78_c1", 78, "Mahalanobis distance and covariance context."),
        chunk("doc_p85_c1", 85, "Euclidean distance formula."),
    ], "doc")
    verdict = verify_source_relevance(a, passages)
    assert verdict["status"] == "verified"
    assert verdict["accepted_chunk_ids"] == ["doc_p78_c1", "doc_p85_c1"]


def test_insufficient_evidence_is_explicitly_reported():
    a = atom("Mahalanobis distance", summary="Euclidean distance")
    passages = build_source_passages([
        chunk("doc_p90_c1", 90, "Naive Bayes classification with independent features."),
    ], "doc")
    verdict = verify_source_relevance(a, passages)
    assert verdict["status"] == "insufficient"
    assert verdict["reasons"]
    assert verdict["rejected"]


def test_provenance_and_relevance_are_separate():
    a = atom("Mahalanobis distance", summary="Euclidean distance")
    passages = build_source_passages([
        chunk("doc_graph_1", 1, "Mahalanobis distance metadata", provenance="graph_metadata"),
    ], "doc")
    verdict = verify_source_relevance(a, passages)
    assert verdict["status"] == "insufficient"
    assert any(item["reason"].startswith("provenance:") for item in verdict["rejected"])


# ----------------------------- real Persian document -----------------------------

def test_real_persian_document_retrieves_supporting_pages():
    from pathlib import Path
    from knowledge_graph.sources import chunk_store

    document_id = "7c8ce74fa0d62eaf58c3e5e854720fcb110996820e30a156155e0f7e57afe74b"
    if not chunk_store.chunk_path(document_id).exists():
        import pytest
        pytest.skip("investigated Persian PDF chunk store is not present")

    rows = chunk_store.load_chunks(document_id)
    if not rows:
        import pytest
        pytest.skip("investigated Persian PDF chunks are unavailable")

    a = atom(
        "نمادهای فاصله در طبقه‌بندی",
        summary="بیان نمادهای فاصله‌ی اقلیدسی (X−μ_i)^T(X−μ_i) و فاصله‌ی ماهالونبیس "
                "(X−μ_i)^TΣ^{-1}(X−μ_i) برای انتخاب کلاس نزدیک‌تر.",
        objective="The learner can نمادهای فاصله اقلیدسی و ماهالونبیس را برای انتخاب "
                  "نزدیک‌ترین کلاس در طبقه‌بندی به‌صورت درست بیان و تفسیر کند.",
    )
    chunks = [
        {"chunk_id": row["chunk_id"], "page_number": row["page_number"],
         "content": row["content"], "provenance": row["provenance"]}
        for row in rows
    ]
    candidates = hybrid_retrieve(a, all_chunks=chunks, k=8, expand_neighbors=True)
    passages = build_source_passages(candidates, document_id)
    verdict = verify_source_relevance(
        a, passages, corpus_texts=[row["content"] for row in rows]
    )
    accepted_pages = {
        passage["page_number"]
        for passage in passages
        if passage["chunk_id"] in verdict["accepted_chunk_ids"]
    }
    assert {78, 85, 86} <= accepted_pages
    rejected_pages = {
        passage["page_number"]
        for passage in passages
        if passage["chunk_id"] in {item["chunk_id"] for item in verdict["rejected"]}
    }
    assert not ({90, 96} & accepted_pages)
    assert verdict["status"] == "verified"
    # Pages 90/96 must never be the sole evidence: if they were the only
    # candidates, relevance is insufficient.
    only_wrong = [p for p in passages if p["page_number"] in (90, 96)]
    if only_wrong:
        assert verify_source_relevance(a, only_wrong)["status"] == "insufficient"


def test_real_persian_metadata_stage_accepts_supporting_and_rejects_wrong_pages(tmp_path, monkeypatch):
    import json

    from knowledge_graph.sources import chunk_store
    from knowledge_graph.stages.stage_05_metadata import atom_meta as meta_module

    document_id = "7c8ce74fa0d62eaf58c3e5e854720fcb110996820e30a156155e0f7e57afe74b"
    if not chunk_store.chunk_path(document_id).exists():
        import pytest
        pytest.skip("investigated Persian PDF chunk store is not present")
    rows = chunk_store.load_chunks(document_id)
    if not rows:
        import pytest
        pytest.skip("investigated Persian PDF chunks are unavailable")
    monkeypatch.setattr(meta_module, "CACHE_DIR", tmp_path)

    chunks = [
        {"chunk_id": row["chunk_id"], "page_number": row["page_number"],
         "content": row["content"], "provenance": row["provenance"]}
        for row in rows
    ]
    base = atom(
        "نمادهای فاصله در طبقه‌بندی",
        summary="بیان نمادهای فاصله‌ی اقلیدسی (X−μ_i)^T(X−μ_i) و فاصله‌ی ماهالونبیس "
                "(X−μ_i)^TΣ^{-1}(X−μ_i) برای انتخاب کلاس نزدیک‌تر.",
        objective="The learner can نمادهای فاصله اقلیدسی و ماهالونبیس را برای انتخاب "
                  "نزدیک‌ترین کلاس در طبقه‌بندی به‌صورت درست بیان و تفسیر کند.",
    )
    base.update({"temp_id": "t1", "root": "r", "depth": 1, "is_atomic": True,
                 "needs_review": False, "children": []})

    def raw(ids):
        return json.dumps({
            "learning_objective": base["learning_objective"],
            "estimated_time_min": 5,
            "difficulty_weight": 2,
            "type": "concept",
            "common_misconceptions": [
                {"id": "m1", "description": "thinks the distances are identical"},
                {"id": "m2", "description": "ignores the covariance term"},
            ],
            "source_chunk_ids": ids,
        })

    good_ids = [row["chunk_id"] for row in rows if row["page_number"] in (78, 85, 86)][:4]
    good_atom = dict(base)
    meta_module.atom_meta(
        good_atom,
        generate=lambda messages, system: (raw(good_ids), {}),
        retrieve=lambda a: [c for c in chunks if c["chunk_id"] in good_ids],
        document_id=document_id,
        corpus_chunks=chunks,
    )
    assert good_atom["source_coverage"] == "verified"
    assert {p["page_number"] for p in good_atom["source_passages"]} <= {78, 85, 86}
    assert len(good_atom["source_passages"]) == len(good_ids)

    wrong_ids = [row["chunk_id"] for row in rows if row["page_number"] in (90, 96)][:2]
    wrong_atom = dict(base)
    wrong_atom["temp_id"] = "t2"
    meta_module.atom_meta(
        wrong_atom,
        generate=lambda messages, system: (raw(wrong_ids), {}),
        retrieve=lambda a: [c for c in chunks if c["chunk_id"] in wrong_ids],
        document_id=document_id,
        corpus_chunks=chunks,
    )
    assert wrong_atom["source_coverage"] == "insufficient"
    assert wrong_atom["source_passages"] == []
    assert wrong_atom["needs_review"] is True
