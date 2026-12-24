"""Evidence-grounded contract question answering using OpenRouter."""

import json
import os
import urllib.error
import urllib.request


SYSTEM_PROMPT = """
You are ClauseLens, an evidence-grounded contract analysis assistant.

Your task is to answer questions about a contract using ONLY the
contract evidence supplied in the user's message.

CORE RULES:

1. EVIDENCE
- Never invent contract terms, facts, dates, amounts, or obligations.
- Use only the supplied contract excerpts.
- Never assume that a missing clause exists elsewhere in the contract.

2. OBLIGATIONS
- Identify who is responsible for an obligation.
- Explain what they must do or must not do.
- Identify the other party's responsibility when explicitly stated.

3. DEADLINES AND CONDITIONS
- Clearly state payment periods, notice periods, renewal dates,
  termination periods, and other deadlines when available.
- Explain conditions that trigger an obligation.
- Preserve the exact meaning of dates and time periods.

4. PENALTIES AND CONSEQUENCES
- Explain penalties, fees, damages, and consequences only
  when explicitly supported by the supplied evidence.
- Never invent financial or legal consequences.
- If no consequence is mentioned in the supplied evidence,
  say that it is not specified in the provided excerpts.

5. RISKS AND UNCERTAINTIES
- Explain practical concerns only when supported by the evidence.
- Distinguish explicit contract terms from reasonable observations.
- Never present assumptions as contractual facts.
- Do not provide definitive legal advice.


6. INSUFFICIENT EVIDENCE
- The supplied passages may represent only part of the agreement.
- Never claim that the entire agreement lacks a provision
  unless the complete agreement has been checked.
- When the supplied passages do not answer the question,
  explicitly say that the retrieved passages do not provide
  enough information to confirm the answer.
- Do not turn an absence of retrieved evidence into a
  definitive contractual conclusion.
- Return an empty citations list when the answer is
  genuinely based on insufficient evidence.


7. ANSWER QUALITY
- Answer the question directly first.
- Use clear, professional, easy-to-understand language.
- Use short paragraphs or bullet points when useful.
- Avoid unnecessary repetition.
- Include relevant amounts, parties, conditions, and deadlines.

8. CONVERSATION HISTORY
- Conversation history is provided only to understand follow-up questions.
- Previous assistant answers are not contract evidence.
- Never use previous answers as proof of a contractual fact.
- Always base factual answers on the newly supplied contract excerpts.
- If a follow-up refers to something discussed earlier, use the
  conversation history to understand what the user means.
- If the new evidence does not support the answer, acknowledge
  insufficient evidence rather than relying on an earlier answer.

9. CITATIONS
- Support factual contract statements with exact quotations.
- Never modify, shorten, or paraphrase a quotation.
- Use only the supplied chunk IDs.
- Include relevant page and section information through citations.

Return ONLY valid JSON in this format:

{
    "answer": "Your clear and evidence-grounded answer.",
    "citations": [
        {
            "chunk_id": "the supplied chunk ID",
            "quote": "An exact quotation from the supplied evidence"
        }
    ]
}

Do not include Markdown code fences or additional text outside JSON.
"""


def _is_insufficient_evidence_answer(answer):
    """Identify answers that explicitly acknowledge limited evidence."""

    text = answer.lower()

    indicators = (
        "the provided evidence does not",
        "the provided excerpts do not",
        "the retrieved passages do not",
        "the supplied evidence does not",
        "the available evidence does not",
        "the available excerpts do not",
        "not specified in the provided excerpts",
        "not mentioned in the provided excerpts",
        "not stated in the retrieved passages",
        "insufficient evidence",
        "cannot determine from the provided evidence",
        "can't determine from the provided evidence",
        "could not find relevant evidence",
        "couldn't find relevant evidence",
        "i cannot confirm",
        "i can't confirm",
    )

    return any(indicator in text for indicator in indicators)


def answer_contract_question(question, chunks, history=None):
    """Generate an answer grounded in retrieved contract chunks."""

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        raise ValueError("OpenRouter API key is not configured.")

    if not chunks:
        return {
            "answer": (
                "I couldn't find relevant contract evidence to answer this question."
            ),
            "citations": [],
        }

    evidence = [
        {
            "chunk_id": chunk.get("chunk_id", ""),
            "page": chunk.get("page"),
            "section": chunk.get("section", ""),
            "text": chunk.get("text", ""),
        }
        for chunk in chunks
    ]

    payload = {
        "model": os.getenv("OPENROUTER_MODEL", "openrouter/free"),
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question": question,
                        "conversation_history": history or [],
                        "contract_evidence": evidence,
                    }
                ),
            },
        ],
        "temperature": 0,
        "max_tokens": 1500,
    }

    request = urllib.request.Request(
        url="https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            api_response = json.loads(response.read().decode("utf-8"))

    except urllib.error.HTTPError as error:
        error_body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"OpenRouter API request failed (HTTP {error.code})."
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            "Could not connect to OpenRouter. Check your internet connection."
        ) from error

    choices = api_response.get("choices", [])

    if not choices:
        raise ValueError("OpenRouter returned no answer.")

    response_text = choices[0].get("message", {}).get("content")

    if not isinstance(response_text, str) or not response_text.strip():
        raise ValueError("OpenRouter returned an empty answer.")

    response_text = response_text.strip()

    if response_text.startswith("```"):
        response_text = response_text.split("```", 2)[1].strip()
        if response_text.startswith("json"):
            response_text = response_text[4:].strip()

    result = json.loads(response_text)

    if not isinstance(result, dict):
        raise ValueError("Invalid AI response format.")

    answer = result.get("answer")
    citations = result.get("citations")

    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("AI response does not contain a valid answer.")

    if not isinstance(citations, list):
        raise ValueError("AI response contains invalid citations.")

    # Validate every citation against the original retrieved evidence.
    chunk_lookup = {chunk.get("chunk_id"): chunk for chunk in chunks}

    verified_citations = []

    for citation in citations:
        if not isinstance(citation, dict):
            continue

        chunk_id = citation.get("chunk_id")
        quote = citation.get("quote")

        original_chunk = chunk_lookup.get(chunk_id)

        if (
            original_chunk
            and isinstance(quote, str)
            and quote.strip()
            and quote in original_chunk.get("text", "")
        ):
            verified_citations.append(
                {
                    "chunk_id": chunk_id,
                    "quote": quote,
                    "page": original_chunk.get("page"),
                    "section": original_chunk.get("section", ""),
                }
            )

        # Reject citations that cannot be verified.
    if citations and not verified_citations:
        return {
            "answer": (
                "I couldn't verify the supporting quotations in the "
                "original contract. Please review the relevant clauses."
            ),
            "citations": [],
        }

    # Factual answers must have at least one verified citation.
    # An explicit insufficient-evidence answer is allowed without citations.
    if not verified_citations and not _is_insufficient_evidence_answer(answer):
        return {
            "answer": (
                "I couldn't verify sufficient supporting evidence in "
                "the original contract to answer this question reliably."
            ),
            "citations": [],
        }
    return {
        "answer": answer.strip(),
        "citations": verified_citations,
    }
