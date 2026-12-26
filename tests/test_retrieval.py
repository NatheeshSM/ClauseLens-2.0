import embeddings
from retrieval import search_chunks, tokenize, hybrid_search_chunks


SAMPLE_CHUNKS = [
    {
        "chunk_id": "c0",
        "page": 1,
        "section": "Payment Terms",
        "text": "The client shall pay all invoices within 30 days.",
        "char_start": 0,
    },
    {
        "chunk_id": "c1",
        "page": 2,
        "section": "Liability",
        "text": "The supplier's total liability shall be limited to fees paid.",
        "char_start": 100,
    },
    {
        "chunk_id": "c2",
        "page": 3,
        "section": "Termination",
        "text": "Either party may terminate this agreement with 30 days notice.",
        "char_start": 200,
    },
]


def test_tokenize_removes_stop_words():
    assert tokenize("What are the payment terms?") == [
        "payment",
        "terms",
    ]


def test_search_finds_relevant_payment_chunk():
    results = search_chunks(
        SAMPLE_CHUNKS,
        "payment terms",
    )

    assert results
    assert results[0]["chunk_id"] == "c0"


def test_search_returns_original_evidence_metadata():
    results = search_chunks(
        SAMPLE_CHUNKS,
        "supplier liability",
    )

    assert results
    assert results[0]["page"] == 2
    assert results[0]["section"] == "Liability"
    assert "limited to fees paid" in results[0]["text"]


def test_search_respects_result_limit():
    results = search_chunks(
        SAMPLE_CHUNKS,
        "30 days",
        limit=1,
    )

    assert len(results) <= 1


def test_search_handles_empty_query():
    assert search_chunks(SAMPLE_CHUNKS, "") == []


def test_search_handles_no_matching_terms():
    assert (
        search_chunks(
            SAMPLE_CHUNKS,
            "quantum spaceship",
        )
        == []
    )


def test_search_does_not_modify_original_chunks():
    original_text = SAMPLE_CHUNKS[0]["text"]

    search_chunks(SAMPLE_CHUNKS, "payment")

    assert SAMPLE_CHUNKS[0]["text"] == original_text
    assert "score" not in SAMPLE_CHUNKS[0]


def test_hybrid_search_uses_bm25_when_semantic_disabled(monkeypatch):
    monkeypatch.setattr(embeddings, "EMBEDDINGS_ENABLED", False)

    results = hybrid_search_chunks(
        SAMPLE_CHUNKS,
        "payment terms",
        doc_id=1,
    )

    assert results
    assert results[0]["chunk_id"] == "c0"


def test_hybrid_search_falls_back_when_embeddings_fail(monkeypatch):
    monkeypatch.setattr(embeddings, "EMBEDDINGS_ENABLED", True)

    monkeypatch.setattr(
        embeddings,
        "load_embeddings",
        lambda doc_id, chunk_ids: None,
    )

    monkeypatch.setattr(
        embeddings,
        "get_embeddings",
        lambda texts: None,
    )

    results = hybrid_search_chunks(
        SAMPLE_CHUNKS,
        "payment terms",
        doc_id=1,
    )

    assert results
    assert results[0]["chunk_id"] == "c0"


def test_hybrid_search_combines_semantic_and_keyword_results(monkeypatch):
    monkeypatch.setattr(embeddings, "EMBEDDINGS_ENABLED", True)

    monkeypatch.setattr(
        embeddings,
        "load_embeddings",
        lambda doc_id, chunk_ids: [
            [0.0, 1.0],
            [0.8, 0.2],
            [0.99, 0.01],
        ],
    )

    monkeypatch.setattr(
        embeddings,
        "get_embeddings",
        lambda texts: [[1.0, 0.0]],
    )

    results = hybrid_search_chunks(
        SAMPLE_CHUNKS,
        "payment terms",
        doc_id=1,
    )

    result_ids = [result["chunk_id"] for result in results]

    assert "c0" in result_ids
    assert "c1" in result_ids
    assert "c2" in result_ids

    semantic_result = next(result for result in results if result["chunk_id"] == "c2")

    assert semantic_result["semantic_similarity"] > 0.9
    assert "hybrid_score" in semantic_result


def test_broad_payment_question_finds_invoice_clause():
    chunks = [
        {
            "chunk_id": "payment",
            "page": 1,
            "section": "Payment",
            "text": (
                "The Client shall pay each undisputed invoice "
                "within 60 days after receipt of the invoice."
            ),
        },
        {
            "chunk_id": "termination",
            "page": 2,
            "section": "Termination",
            "text": (
                "Either party may terminate this Agreement with 30 days written notice."
            ),
        },
    ]

    results = search_chunks(
        chunks,
        "What is the payment deadline specified in this agreement?",
    )

    assert results
    assert results[0]["chunk_id"] == "payment"


def test_renewal_question_finds_automatic_renewal_clause():
    chunks = [
        {
            "chunk_id": "renewal",
            "page": 1,
            "section": "Renewal",
            "text": (
                "This Agreement automatically renews for "
                "successive 12-month terms unless either party "
                "gives written notice at least 90 days before "
                "the end of the current term."
            ),
        },
        {
            "chunk_id": "payment",
            "page": 2,
            "section": "Payment",
            "text": "Invoices must be paid within 30 days.",
        },
    ]

    results = search_chunks(
        chunks,
        "Does this agreement automatically renew?",
    )

    assert results
    assert results[0]["chunk_id"] == "renewal"


def test_query_expansion_does_not_create_irrelevant_results():
    results = search_chunks(
        SAMPLE_CHUNKS,
        "quantum spaceship",
    )

    assert results == []
