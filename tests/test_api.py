
from fastapi.testclient import TestClient

from api import main as api_main


client = TestClient(api_main.app)


def mock_saved_analysis(analysis_id, owner_session_id=None):
    """Return a saved analysis for export endpoint tests."""
    return {
        "aid": analysis_id,
        "name": "sample_contract.txt",
        "summary": "Test contract analyzed.",
        "stats": {},
        "checks": [],
        "flags": [],
        "findings": [],
        "chunks": [],
        "policy": {},
    }


def test_pdf_export_endpoint_success(monkeypatch):
    captured = {}

    monkeypatch.setattr(
        api_main.db,
        "load_analysis",
        mock_saved_analysis,
    )

    def fake_pdf_generator(data):
        captured.update(data)
        return b"%PDF-test-content"

    monkeypatch.setattr(api_main, "generate_pdf_report", fake_pdf_generator)

    response = client.post(
        "/api/export/pdf",
        json={"analysis_id": 10},
    )

    assert response.status_code == 200
    assert response.content == b"%PDF-test-content"
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    assert captured["name"] == "sample_contract.txt"


def test_docx_export_endpoint_success(monkeypatch):
    captured = {}

    monkeypatch.setattr(
        api_main.db,
        "load_analysis",
        mock_saved_analysis,
    )

    def fake_docx_generator(data):
        captured.update(data)
        return b"DOCX-test-content"

    monkeypatch.setattr(
        api_main,
        "generate_counter_proposal_docx",
        fake_docx_generator,
    )

    response = client.post(
        "/api/export/docx",
        json={"analysis_id": 10},
    )

    expected_type = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    assert response.status_code == 200
    assert response.content == b"DOCX-test-content"
    assert response.headers["content-type"] == expected_type
    assert "attachment" in response.headers["content-disposition"]
    assert captured["name"] == "sample_contract.txt"


def test_pdf_export_endpoint_handles_generator_error(monkeypatch):
    monkeypatch.setattr(
        api_main.db,
        "load_analysis",
        mock_saved_analysis,
    )

    def failing_generator(data):
        raise ValueError("PDF generation failed")

    monkeypatch.setattr(api_main, "generate_pdf_report", failing_generator)

    response = client.post(
        "/api/export/pdf",
        json={"analysis_id": 10},
    )

    assert response.status_code == 500
    assert "PDF export failed" in response.json()["detail"]


def test_docx_export_endpoint_handles_generator_error(monkeypatch):
    monkeypatch.setattr(
        api_main.db,
        "load_analysis",
        mock_saved_analysis,
    )

    def failing_generator(data):
        raise ValueError("DOCX generation failed")

    monkeypatch.setattr(
        api_main,
        "generate_counter_proposal_docx",
        failing_generator,
    )

    response = client.post(
        "/api/export/docx",
        json={"analysis_id": 10},
    )

    assert response.status_code == 500
    assert "DOCX export failed" in response.json()["detail"]



def test_search_analysis_endpoint_success(monkeypatch):
    sample_chunks = [
        {
            "chunk_id": "c1",
            "page": 1,
            "section": "Payment Terms",
            "text": "The client shall pay invoices within 30 days.",
            "char_start": 0,
        }
    ]

    monkeypatch.setattr(
        api_main.db,
        "load_analysis_context",
        lambda analysis_id, owner_session_id=None: {
            "aid": analysis_id,
            "doc_id": 1,
            "name": "sample_contract.pdf",
            "chunks": sample_chunks,
        },
    )

    response = client.get(
        "/api/analyses/10/search",
        params={"q": "payment terms", "limit": 5},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["analysis_id"] == 10
    assert data["filename"] == "sample_contract.pdf"
    assert data["query"] == "payment terms"
    assert data["result_count"] == 1
    assert data["results"][0]["chunk_id"] == "c1"
    assert data["results"][0]["page"] == 1


def test_search_analysis_endpoint_not_found(monkeypatch):
    monkeypatch.setattr(
        api_main.db,
        "load_analysis_context",
        lambda analysis_id, owner_session_id=None: None,
    )

    response = client.get(
        "/api/analyses/999/search",
        params={"q": "payment terms"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Analysis not found."


def test_search_analysis_endpoint_empty_query():
    response = client.get(
        "/api/analyses/10/search",
        params={"q": ""},
    )

    assert response.status_code == 422


def test_search_analysis_endpoint_invalid_limit():
    response = client.get(
        "/api/analyses/10/search",
        params={"q": "payment", "limit": 25},
    )

    assert response.status_code == 422


def test_search_analysis_endpoint_no_matching_terms(monkeypatch):
    monkeypatch.setattr(
        api_main.db,
        "load_analysis_context",
        lambda analysis_id, owner_session_id=None: {
            "aid": analysis_id,
            "doc_id": 1,
            "name": "sample_contract.pdf",
            "chunks": [
                {
                    "chunk_id": "c1",
                    "page": 1,
                    "section": "Payment Terms",
                    "text": "The client shall pay invoices within 30 days.",
                    "char_start": 0,
                }
            ],
        },
    )

    response = client.get(
        "/api/analyses/10/search",
        params={"q": "quantum physics"},
    )

    assert response.status_code == 200
    assert response.json()["result_count"] == 0
    assert response.json()["results"] == []

def test_ask_analysis_endpoint_success(monkeypatch):
    sample_chunks = [
        {
            "chunk_id": "c1",
            "page": 2,
            "section": "Payment Terms",
            "text": "The client shall pay invoices within 30 days.",
            "char_start": 0,
        }
    ]

    monkeypatch.setattr(
        api_main.db,
        "load_analysis_context",
        lambda analysis_id, owner_session_id=None: {
            "aid": analysis_id,
            "doc_id": 1,
            "name": "sample_contract.pdf",
            "chunks": sample_chunks,
        },
    )

    monkeypatch.setattr(
        api_main,
        "hybrid_search_chunks",
        lambda chunks, query, doc_id, limit=5: chunks,
    )

    monkeypatch.setattr(
        api_main,
        "answer_contract_question",
        lambda question, chunks, history=None: {
            "answer": "Invoices must be paid within 30 days.",
            "citations": [
                {
                    "chunk_id": "c1",
                    "quote": "The client shall pay invoices within 30 days.",
                    "page": 2,
                    "section": "Payment Terms",
                }
            ],
        },
    )

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    response = client.post(
        "/api/analyses/10/ask",
        json={"question": "What are the payment terms?"},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["analysis_id"] == 10
    assert data["filename"] == "sample_contract.pdf"
    assert data["answer"] == "Invoices must be paid within 30 days."
    assert data["evidence_count"] == 1
    assert data["citations"][0]["page"] == 2


def test_ask_analysis_endpoint_not_found(monkeypatch):
    monkeypatch.setattr(
    api_main.db,
    "save_analysis",
    lambda *args, **kwargs: 123,
    )

    response = client.post(
        "/api/analyses/999/ask",
        json={"question": "What are the payment terms?"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Analysis not found."


def test_ask_analysis_endpoint_empty_question():
    response = client.post(
        "/api/analyses/10/ask",
        json={"question": "   "},
    )

    assert response.status_code == 422


def test_ask_analysis_endpoint_missing_api_key(monkeypatch):
    monkeypatch.setattr(
        api_main.db,
        "load_analysis_context",
        lambda analysis_id, owner_session_id=None: {
            "aid": analysis_id,
            "doc_id": 1,
            "name": "sample_contract.pdf",
            "chunks": [],
        },
    )

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    response = client.post(
        "/api/analyses/10/ask",
        json={"question": "What are the payment terms?"},
    )

    assert response.status_code == 503
    assert "API key is not configured" in response.json()["detail"]


def test_ask_analysis_endpoint_no_relevant_evidence(monkeypatch):
    monkeypatch.setattr(
        api_main.db,
        "load_analysis_context",
        lambda analysis_id, owner_session_id=None: {
            "aid": analysis_id,
            "doc_id": 1,
            "name": "sample_contract.pdf",
        },
    )

    monkeypatch.setattr(
        api_main,
        "hybrid_search_chunks",
        lambda chunks, query, doc_id, limit=5: [],
    )

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    response = client.post(
        "/api/analyses/10/ask",
        json={"question": "What are the payment terms?"},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["evidence_count"] == 0
    assert data["citations"] == []
    assert "couldn't find relevant contract evidence" in data["answer"]



# -------------------------------
# File upload security tests
# -------------------------------

def test_analyze_rejects_invalid_pdf():
    response = client.post(
        "/api/analyze",
        files={"file": ("invalid.pdf", b"not a PDF document", "application/pdf")},
    )

    assert response.status_code == 400


def test_analyze_rejects_invalid_docx():
    response = client.post(
        "/api/analyze",
        files={"file": ("invalid.docx", b"not a valid DOCX archive", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )

    assert response.status_code == 400


def test_analyze_rejects_invalid_utf8_txt():
    response = client.post(
        "/api/analyze",
        files={"file": ("invalid.txt", b"\xff\xfe\xfa", "text/plain")},
    )

    assert response.status_code == 400


def test_analyze_rejects_unsupported_file_type():
    response = client.post(
        "/api/analyze",
        files={"file": ("malicious.exe", b"sample content", "application/octet-stream")},
    )

    assert response.status_code == 400


def test_analyze_accepts_valid_txt(monkeypatch):
    monkeypatch.setattr(api_main, "parse_file", lambda path: [])
    monkeypatch.setattr(
        api_main,
        "analyze",
        lambda chunks, policy: {
            "summary": "Test contract analyzed.",
            "findings": [],
            "flags": [],
            "checks": [],
            "stats": {},
        },
    )
    monkeypatch.setattr(
    api_main.db,
    "save_analysis",
    lambda *args, **kwargs: 123,
    )
    monkeypatch.setattr(
    api_main.db,
    "delete_analysis",
    lambda aid, owner_session_id=None: False,
    )

    response = client.post(
        "/api/analyze",
        files={"file": ("valid.txt", b"This is a valid contract.", "text/plain")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["analysis_id"] == 123
    assert data["filename"] == "valid.txt"
    assert data["status"] == "success"

# -------------------------------
# Analysis deletion security tests
# -------------------------------

def test_delete_analysis_success(monkeypatch):
    monkeypatch.setattr(
    api_main.db,
    "delete_analysis",
    lambda aid, owner_session_id=None: True,
)

    response = client.delete("/api/analyses/10")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["analysis_id"] == 10


def test_delete_analysis_not_found(monkeypatch):
    monkeypatch.setattr(
        api_main.db,
        "delete_analysis",
        lambda aid, owner_session_id=None: False,
    )

    response = client.delete("/api/analyses/999")

    assert response.status_code == 404


def test_delete_analysis_rejects_non_integer_id():
    response = client.delete("/api/analyses/invalid")

    assert response.status_code == 422
