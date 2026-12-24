import json
import urllib.request

import pytest

import qna


SAMPLE_CHUNKS = [
    {
        "chunk_id": "c1",
        "page": 2,
        "section": "Payment Terms",
        "text": "The client shall pay invoices within 30 days.",
    }
]


def mock_openrouter(monkeypatch, response_text):
    api_response = {"choices": [{"message": {"content": response_text}}]}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self):
            return json.dumps(api_response).encode("utf-8")

    def fake_urlopen(request, timeout=60):
        assert request.full_url == ("https://openrouter.ai/api/v1/chat/completions")
        assert request.get_header("Authorization") == "Bearer test-key"

        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)


def test_qna_accepts_exact_contract_citation(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    mock_openrouter(
        monkeypatch,
        json.dumps(
            {
                "answer": "Invoices must be paid within 30 days.",
                "citations": [
                    {
                        "chunk_id": "c1",
                        "quote": "The client shall pay invoices within 30 days.",
                    }
                ],
            }
        ),
    )

    result = qna.answer_contract_question(
        "What are the payment terms?",
        SAMPLE_CHUNKS,
    )

    assert result["answer"] == "Invoices must be paid within 30 days."
    assert len(result["citations"]) == 1
    assert result["citations"][0]["page"] == 2


def test_qna_rejects_fabricated_citation(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    mock_openrouter(
        monkeypatch,
        json.dumps(
            {
                "answer": "Invoices must be paid within 10 days.",
                "citations": [
                    {
                        "chunk_id": "c1",
                        "quote": "Invoices must be paid within 10 days.",
                    }
                ],
            }
        ),
    )

    result = qna.answer_contract_question(
        "What are the payment terms?",
        SAMPLE_CHUNKS,
    )

    assert result["citations"] == []
    assert "couldn't verify" in result["answer"]


def test_qna_requires_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    with pytest.raises(ValueError, match="OpenRouter API key"):
        qna.answer_contract_question(
            "What are the payment terms?",
            SAMPLE_CHUNKS,
        )


def test_qna_rejects_factual_answer_without_citations(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    mock_openrouter(
        monkeypatch,
        json.dumps(
            {
                "answer": "Invoices must be paid within 30 days.",
                "citations": [],
            }
        ),
    )

    result = qna.answer_contract_question(
        "What are the payment terms?",
        SAMPLE_CHUNKS,
    )

    assert result["citations"] == []
    assert "couldn't verify sufficient supporting evidence" in result["answer"]


def test_qna_accepts_insufficient_evidence_without_citations(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    mock_openrouter(
        monkeypatch,
        json.dumps(
            {
                "answer": "The retrieved passages do not specify a late payment penalty.",
                "citations": [],
            }
        ),
    )

    result = qna.answer_contract_question(
        "What is the late payment penalty?",
        SAMPLE_CHUNKS,
    )

    assert result["answer"] == (
        "The retrieved passages do not specify a late payment penalty."
    )
    assert result["citations"] == []
