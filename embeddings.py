
"""Optional OpenRouter embedding service for ClauseLens."""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime


EMBEDDINGS_ENABLED = (
    os.getenv("CLAUSELENS_SEMANTIC_SEARCH", "false").lower()
    == "true"
)

EMBEDDING_MODEL = os.getenv(
    "CLAUSELENS_EMBEDDING_MODEL",
    "openai/text-embedding-3-small",
)

OPENROUTER_URL = "https://openrouter.ai/api/v1/embeddings"


def get_embeddings(texts):
    """Generate embeddings only when semantic search is explicitly enabled."""

    if not EMBEDDINGS_ENABLED:
        return None

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        return None

    if not texts:
        return []

    payload = {
        "model": EMBEDDING_MODEL,
        "input": texts,
    }

    request = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))

        data = result.get("data", [])
        data.sort(key=lambda item: item.get("index", 0))

        if len(data) != len(texts):
            return None

        return [
            item["embedding"]
            for item in data
        ]

    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        TimeoutError,
        ValueError,
        KeyError,
        TypeError,
    ):
        return None


def save_embeddings(doc_id, chunks, vectors):
    """Store chunk embeddings in the existing SQLite database."""

    if len(chunks) != len(vectors):
        return False

    import db

    connection = db._conn()

    try:
        for chunk, vector in zip(chunks, vectors):
            connection.execute(
                """
                INSERT INTO chunk_embeddings (
                    doc_id,
                    chunk_id,
                    model,
                    embedding_json,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(doc_id, chunk_id, model)
                DO UPDATE SET
                    embedding_json = excluded.embedding_json,
                    created_at = excluded.created_at
                """,
                (
                    doc_id,
                    chunk.get("chunk_id"),
                    EMBEDDING_MODEL,
                    json.dumps(vector),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )

        connection.commit()
        return True

    except Exception:
        connection.rollback()
        return False

    finally:
        connection.close()


def load_embeddings(doc_id, chunk_ids):
    """Load cached embeddings in the requested chunk order."""

    if not chunk_ids:
        return []

    import db

    connection = db._conn()

    try:
        placeholders = ",".join("?" for _ in chunk_ids)

        rows = connection.execute(
            f"""
            SELECT chunk_id, embedding_json
            FROM chunk_embeddings
            WHERE doc_id = ?
              AND model = ?
              AND chunk_id IN ({placeholders})
            """,
            (doc_id, EMBEDDING_MODEL, *chunk_ids),
        ).fetchall()

        cached = {
            row["chunk_id"]: json.loads(row["embedding_json"])
            for row in rows
        }

        if any(chunk_id not in cached for chunk_id in chunk_ids):
            return None

        return [cached[chunk_id] for chunk_id in chunk_ids]

    except Exception:
        return None

    finally:
        connection.close()
