
import math
import re
from collections import Counter

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by",
    "for", "from", "has", "have", "in", "is", "it",
    "of", "on", "or", "that", "the", "this", "to",
    "was", "were", "will", "with", "what", "which",
    "who", "where", "when", "does", "do", "how",
}
CONTRACT_QUERY_SYNONYMS = {
    "payment": {
        "pay", "paid", "invoice", "invoices",
        "receipt", "due", "days", "undisputed",
    },
    "deadline": {
        "due", "within", "before", "after",
        "days", "notice", "period",
    },
    "renewal": {
        "renew", "renews", "renewal", "automatic",
        "automatically", "successive", "term",
        "notice", "days",
    },
    "liability": {
        "liable", "damages", "loss",
        "limited", "cap", "capped",
    },
    "termination": {
        "terminate", "termination", "notice",
        "convenience", "days", "end",
    },
}


def expand_contract_query(query):
    """Expand contract questions with related legal terminology."""
    terms = tokenize(query)
    expanded = list(terms)

    for term in terms:
        expanded.extend(CONTRACT_QUERY_SYNONYMS.get(term, set()))

    return list(dict.fromkeys(expanded))

def tokenize(text):
    """Convert text into normalized searchable terms."""
    words = re.findall(r"\b[a-zA-Z0-9]+\b", str(text).lower())

    return [
        word for word in words
        if word not in STOP_WORDS and len(word) > 1
    ]


def search_chunks(chunks, query, limit=5):
    """
    Rank contract chunks using BM25-style relevance,
    exact phrase matching, and query term coverage.

    Original chunk text and source metadata are preserved.
    """
    if not isinstance(query, str) or not query.strip():
        return []

    if not isinstance(limit, int) or limit <= 0:
        return []

    if not chunks:
        return []

    query_terms = expand_contract_query(query)

    if not query_terms:
        return []

    documents = []

    for chunk in chunks:
        text = str(chunk.get("text", ""))
        section = str(chunk.get("section", ""))
        terms = tokenize(f"{section} {text}")

        if not terms:
            continue

        documents.append({
            "chunk": chunk,
            "text": text,
            "terms": terms,
            "frequencies": Counter(terms),
        })

    if not documents:
        return []

    total_docs = len(documents)
    average_length = (
        sum(len(doc["terms"]) for doc in documents) / total_docs
    )

    document_frequency = Counter()

    for doc in documents:
        document_frequency.update(set(doc["terms"]))

    unique_query_terms = set(query_terms)
    query_phrase = " ".join(query_terms)

    k1 = 1.5
    b = 0.75
    results = []

    for doc in documents:
        score = 0.0
        doc_length = len(doc["terms"])
        frequencies = doc["frequencies"]

        for term in unique_query_terms:
            frequency = frequencies.get(term, 0)

            if frequency == 0:
                continue

            df = document_frequency[term]

            inverse_frequency = math.log(
                1 + (total_docs - df + 0.5) / (df + 0.5)
            )

            denominator = frequency + k1 * (
                1 - b + b * doc_length / max(average_length, 1)
            )

            score += inverse_frequency * (
                frequency * (k1 + 1) / denominator
            )

        matched_terms = unique_query_terms.intersection(
            frequencies.keys()
        )

        coverage = len(matched_terms) / len(unique_query_terms)

        score += coverage * 2.0

        normalized_text = " ".join(doc["terms"])

        if query_phrase and query_phrase in normalized_text:
            score += 3.0

        if score <= 0:
            continue

        result = dict(doc["chunk"])
        result["score"] = round(score, 4)
        result["matched_terms"] = sorted(matched_terms)
        result["coverage"] = round(coverage, 4)

        results.append(result)

    results.sort(
        key=lambda item: (
            item["score"],
            item.get("page", 0),
        ),
        reverse=True,
    )

    return results[:limit]


def hybrid_search_chunks(chunks, query, doc_id, limit=5):
    """
    Combine BM25 keyword retrieval with semantic similarity.

    Falls back to BM25 whenever semantic search is disabled
    or an embedding operation fails.
    """
    import embeddings

    # Always retain BM25 as the fallback.
    keyword_results = search_chunks(
        chunks,
        query,
        limit=limit,
        )

    if not embeddings.EMBEDDINGS_ENABLED:
        return keyword_results[:limit]

    if not chunks or not query.strip():
        return keyword_results[:limit]

    try:
        chunk_ids = [
            chunk.get("chunk_id")
            for chunk in chunks
        ]

        if any(not chunk_id for chunk_id in chunk_ids):
            return keyword_results[:limit]

        # Load cached contract embeddings.
        chunk_vectors = embeddings.load_embeddings(
            doc_id,
            chunk_ids,
        )

        # Generate and cache embeddings if unavailable.
        if chunk_vectors is None:
            texts = [
                f"{chunk.get('section', '')} {chunk.get('text', '')}"
                for chunk in chunks
            ]

            chunk_vectors = embeddings.get_embeddings(texts)

            if not chunk_vectors:
                return keyword_results[:limit]

            embeddings.save_embeddings(
                doc_id,
                chunks,
                chunk_vectors,
            )

        # Generate an embedding for the search query.
        query_vectors = embeddings.get_embeddings([query])

        if not query_vectors:
            return keyword_results[:limit]

        query_vector = query_vectors[0]

        def cosine_similarity(vector_a, vector_b):
            if len(vector_a) != len(vector_b):
                return 0.0
            dot_product = sum(
                a * b for a, b in zip(vector_a, vector_b)
                )
            norm_a = math.sqrt(sum(a * a for a in vector_a))
            norm_b = math.sqrt(sum(b * b for b in vector_b))
            if norm_a == 0 or norm_b == 0:
                return 0.0
            return dot_product / (norm_a * norm_b)

        if len(chunk_vectors) != len(chunks):
            return keyword_results[:limit]
        semantic_results = []

        # Reject weak semantic matches to prevent irrelevant results.
        SEMANTIC_SIMILARITY_THRESHOLD = 0.30

        for chunk, vector in zip(chunks, chunk_vectors):
            similarity = cosine_similarity(
                query_vector,
                vector,
            )

            if similarity < SEMANTIC_SIMILARITY_THRESHOLD:
                continue

            result = dict(chunk)
            result["semantic_similarity"] = round(
                similarity, 4
            )

            semantic_results.append(result)

        semantic_results.sort(
            key=lambda item: item["semantic_similarity"],
            reverse=True,
        )

        # Reciprocal Rank Fusion combines both rankings.
        combined = {}

        for rank, result in enumerate(keyword_results, start=1):
            chunk_id = result["chunk_id"]

            combined[chunk_id] = {
                **result,
                "hybrid_score": 1 / (60 + rank),
            }

        for rank, result in enumerate(semantic_results, start=1):
            chunk_id = result["chunk_id"]

            if chunk_id not in combined:
                combined[chunk_id] = {
                    **result,
                    "score": 0.0,
                    "matched_terms": [],
                    "coverage": 0.0,
                    "hybrid_score": 0.0,
                }

            combined[chunk_id]["hybrid_score"] += (
                1 / (60 + rank)
            )

            combined[chunk_id]["semantic_similarity"] = (
                result["semantic_similarity"]
            )

        results = list(combined.values())

        results.sort(
            key=lambda item: item["hybrid_score"],
            reverse=True,
        )

        return results[:limit]

    except Exception:
        # Never interrupt contract search if embeddings fail.
        return keyword_results[:limit]
