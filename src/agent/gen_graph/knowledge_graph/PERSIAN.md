# Persian graph inputs

For uploaded PDFs, the pipeline detects the dominant Persian or English script in the extracted document text and requests that language for the graph, lessons, assessments, and chat. JSON keys and referenced IDs remain unchanged. For standalone graph-stage calls, `GRAPH_OUTPUT_LANGUAGE=fa` or `en` selects a language explicitly. Use a model that supports the selected language and check the generated content: language instructions do not guarantee quality. Mixed-language documents follow the dominant script; scanned documents require readable OCR text.

Select a multilingual embedding model compatible with Persian and the existing 1024-dimensional vector format. For example, configure `EMBEDDING_SOURCE=gapgpt`, `GAPGPT_EMBEDDING_MODEL=text-embedding-3-small` and `GAPGPT_EMBEDDING_DIMENSIONS=1024` if your provider supports that model and dimension. Alternatively configure a compatible multilingual local or Cloudflare model. The default BGE model is English-oriented. Reprocess every document when changing models or normalization; query and document vectors must come from the same model and preprocessing.

For scanned PDFs, install `pdftoppm`, Tesseract and its Persian and English language data, then set `GRAPH_PDF_OCR=auto` and `GRAPH_OCR_LANG=fas+eng`. Auto mode runs OCR only on pages with no extractable text; use `GRAPH_PDF_OCR=always` when an existing text layer is unusable. Inspect extracted text: neither mode can automatically guarantee correct reading order or OCR accuracy. Blank pages can also cause warnings or OCR attempts.

Graph stages use cached model outputs and checkpoints. Start a fresh graph job and clear the relevant caches/checkpoints when changing language, OCR, normalization, or models; otherwise prior outputs may be reused. Keep existing published graph IDs and data in mind when rebuilding.

Run `.venv/bin/pytest -q src/agent/gen_graph/knowledge_graph/tests/test_persian.py` for offline regression checks. These checks mock OCR and the model; validate real digital and scanned Persian PDFs, retrieval results, and a complete generated graph with the selected services before production use.
