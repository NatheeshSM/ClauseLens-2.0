"""ClauseLens SQLite database operations."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime


DB_PATH = os.getenv(
    "CLAUSELENS_DB",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "clauselens.db"),
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT,
    created_at TEXT,
    pages INTEGER,
    full_text TEXT
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER,
    chunk_id TEXT,
    page INTEGER,
    section TEXT,
    char_start INTEGER,
    source TEXT,
    bbox TEXT,
    text TEXT
);

CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER,
    type TEXT,
    chunk_id TEXT,
    quote TEXT,
    char_start INTEGER,
    char_end INTEGER,
    page INTEGER,
    value_json TEXT
);

CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER,
    created_at TEXT,
    mode TEXT,
    policy_json TEXT,
    stats_json TEXT,
    summary TEXT,
    checks_json TEXT,
    owner_session_id TEXT
);

CREATE TABLE IF NOT EXISTS flags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER,
    severity TEXT,
    kind TEXT,
    category TEXT,
    rule TEXT,
    message TEXT,
    quote TEXT,
    page INTEGER,
    section TEXT,
    flag_json TEXT
);
CREATE TABLE IF NOT EXISTS chunk_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL,
    chunk_id TEXT NOT NULL,
    model TEXT NOT NULL,
    embedding_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(doc_id, chunk_id, model)
);

CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_document
ON chunk_embeddings(doc_id);

CREATE INDEX IF NOT EXISTS idx_flags_analysis
ON flags(analysis_id);

"""


def _conn():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)

    # Safely migrate existing databases.
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(analyses)")}

    if "owner_session_id" not in columns:
        connection.execute("ALTER TABLE analyses ADD COLUMN owner_session_id TEXT")

    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_analyses_owner_session
        ON analyses(owner_session_id)
    """)

    connection.commit()
    return connection


def save_analysis(filename, chunks, res, policy, owner_session_id=None):
    now = datetime.now().isoformat(timespec="seconds")

    from doc_parser import full_text

    with closing(_conn()) as connection, connection:
        document_id = connection.execute(
            """
            INSERT INTO documents(filename, created_at, pages, full_text)
            VALUES (?, ?, ?, ?)
            """,
            (
                filename,
                now,
                max((chunk.page for chunk in chunks), default=1),
                full_text(chunks),
            ),
        ).lastrowid

        connection.executemany(
            """
            INSERT INTO chunks(
                doc_id, chunk_id, page, section,
                char_start, source, bbox, text
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    document_id,
                    chunk.chunk_id,
                    chunk.page,
                    chunk.section,
                    getattr(chunk, "char_start", 0),
                    getattr(chunk, "source", "text"),
                    json.dumps(getattr(chunk, "bbox", [])),
                    chunk.text,
                )
                for chunk in chunks
            ],
        )

        connection.executemany(
            """
            INSERT INTO findings(
                doc_id, type, chunk_id, quote,
                char_start, char_end, page, value_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    document_id,
                    finding["type"],
                    finding["chunk_id"],
                    finding["quote"],
                    finding.get("char_start", 0),
                    finding.get("char_end", 0),
                    finding.get("page", 0),
                    json.dumps(finding.get("value", {})),
                )
                for finding in res["findings"]
            ],
        )

        analysis_id = connection.execute(
            """
            INSERT INTO analyses(
                doc_id, created_at, mode,
                policy_json, stats_json, summary, checks_json,
                owner_session_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document_id,
                now,
                res["stats"]["mode"],
                json.dumps(policy),
                json.dumps(res["stats"]),
                res["summary"],
                json.dumps(res["checks"]),
                owner_session_id,
            ),
        ).lastrowid

        connection.executemany(
            """
            INSERT INTO flags(
                analysis_id, severity, kind, category,
                rule, message, quote, page, section, flag_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    analysis_id,
                    flag.severity,
                    flag.kind,
                    flag.category,
                    flag.rule,
                    flag.message,
                    flag.quote,
                    flag.page,
                    flag.section,
                    json.dumps(flag.to_dict()),
                )
                for flag in res["flags"]
            ],
        )

    return analysis_id


def list_analyses(search="", owner_session_id=None):
    sql = """
        SELECT
            a.id,
            d.filename,
            a.created_at,
            a.summary,
            (
                SELECT COUNT(*)
                FROM flags f
                WHERE f.analysis_id = a.id
                AND f.severity = 'High'
            ) AS high_flags
        FROM analyses a
        JOIN documents d ON d.id = a.doc_id
    """

    conditions = []
    args = []

    if owner_session_id is not None:
        conditions.append("a.owner_session_id = ?")
        args.append(owner_session_id)

    if search and search.strip():
        like = f"%{search.strip()}%"
        conditions.append("""
            (
                d.filename LIKE ?
                OR d.full_text LIKE ?
                OR a.id IN (
                    SELECT analysis_id
                    FROM flags
                    WHERE quote LIKE ?
                    OR rule LIKE ?
                    OR message LIKE ?
                )
            )
        """)
        args.extend([like] * 5)

    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    with closing(_conn()) as connection:
        rows = connection.execute(
            sql + " ORDER BY a.id DESC",
            args,
        ).fetchall()

        return [dict(row) for row in rows]


def get_document_id(analysis_id, owner_session_id=None):
    """Get the document ID associated with an owned analysis."""

    sql = "SELECT doc_id FROM analyses WHERE id = ?"
    args = [analysis_id]

    if owner_session_id is not None:
        sql += " AND owner_session_id = ?"
        args.append(owner_session_id)

    with closing(_conn()) as connection:
        row = connection.execute(sql, args).fetchone()
        return row["doc_id"] if row else None


def load_analysis_context(aid, owner_session_id=None):
    """Load document metadata and chunks for an owned analysis."""

    sql = """
        SELECT a.doc_id, d.filename
        FROM analyses a
        JOIN documents d ON d.id = a.doc_id
        WHERE a.id = ?
    """
    args = [aid]

    if owner_session_id is not None:
        sql += " AND a.owner_session_id = ?"
        args.append(owner_session_id)

    with closing(_conn()) as connection:
        analysis = connection.execute(sql, args).fetchone()

        if analysis is None:
            return None

        chunks = [
            {
                "chunk_id": row["chunk_id"],
                "page": row["page"],
                "section": row["section"],
                "text": row["text"],
                "char_start": row["char_start"],
                "source": row["source"],
                "bbox": json.loads(row["bbox"] or "[]"),
            }
            for row in connection.execute(
                "SELECT * FROM chunks WHERE doc_id = ? ORDER BY id",
                (analysis["doc_id"],),
            )
        ]

    return {
        "aid": aid,
        "doc_id": analysis["doc_id"],
        "name": analysis["filename"],
        "chunks": chunks,
    }


def load_analysis(aid, owner_session_id=None):
    sql = """
        SELECT a.*, d.filename
        FROM analyses a
        JOIN documents d ON d.id = a.doc_id
        WHERE a.id = ?
    """
    args = [aid]

    if owner_session_id is not None:
        sql += " AND a.owner_session_id = ?"
        args.append(owner_session_id)

    with closing(_conn()) as connection:
        analysis = connection.execute(sql, args).fetchone()

        if analysis is None:
            return None

        chunks = [
            {
                "chunk_id": row["chunk_id"],
                "page": row["page"],
                "section": row["section"],
                "text": row["text"],
                "char_start": row["char_start"],
                "source": row["source"],
                "bbox": json.loads(row["bbox"] or "[]"),
            }
            for row in connection.execute(
                "SELECT * FROM chunks WHERE doc_id = ? ORDER BY id",
                (analysis["doc_id"],),
            )
        ]

        flags = [
            json.loads(row["flag_json"])
            for row in connection.execute(
                """
                SELECT flag_json
                FROM flags
                WHERE analysis_id = ?
                ORDER BY id
                """,
                (aid,),
            )
        ]

        findings = [
            {
                "id": row["id"],
                "type": row["type"],
                "chunk_id": row["chunk_id"],
                "quote": row["quote"],
                "char_start": row["char_start"],
                "char_end": row["char_end"],
                "page": row["page"],
                "value": json.loads(row["value_json"] or "{}"),
            }
            for row in connection.execute(
                """
                SELECT *
                FROM findings
                WHERE doc_id = ?
                ORDER BY id
                """,
                (analysis["doc_id"],),
            )
        ]

    return {
        "aid": aid,
        "name": analysis["filename"],
        "created_at": analysis["created_at"],
        "summary": analysis["summary"],
        "policy": json.loads(analysis["policy_json"]),
        "stats": json.loads(analysis["stats_json"]),
        "checks": json.loads(analysis["checks_json"]),
        "chunks": chunks,
        "flags": flags,
        "findings": findings,
        "data": None,
    }


def delete_analysis(aid, owner_session_id=None):
    sql = "SELECT doc_id FROM analyses WHERE id = ?"
    args = [aid]

    if owner_session_id is not None:
        sql += " AND owner_session_id = ?"
        args.append(owner_session_id)

    with closing(_conn()) as connection, connection:
        analysis = connection.execute(sql, args).fetchone()

        if analysis is None:
            return False

        document_id = analysis["doc_id"]

        connection.execute(
            "DELETE FROM chunk_embeddings WHERE doc_id = ?",
            (document_id,),
        )
        connection.execute(
            "DELETE FROM flags WHERE analysis_id = ?",
            (aid,),
        )
        connection.execute(
            "DELETE FROM analyses WHERE id = ?",
            (aid,),
        )
        connection.execute(
            "DELETE FROM findings WHERE doc_id = ?",
            (document_id,),
        )
        connection.execute(
            "DELETE FROM chunks WHERE doc_id = ?",
            (document_id,),
        )
        connection.execute(
            "DELETE FROM documents WHERE id = ?",
            (document_id,),
        )

    return True


def get_portfolio_stats(owner_session_id=None):
    with closing(_conn()) as connection:
        if owner_session_id is None:
            total_documents = connection.execute(
                "SELECT COUNT(*) FROM documents"
            ).fetchone()[0]

            total_analyses = connection.execute(
                "SELECT COUNT(*) FROM analyses"
            ).fetchone()[0]

            severity_rows = connection.execute(
                """
                SELECT severity, COUNT(*) AS count
                FROM flags
                GROUP BY severity
                """
            ).fetchall()

        else:
            total_documents = connection.execute(
                """
                SELECT COUNT(DISTINCT a.doc_id)
                FROM analyses a
                WHERE a.owner_session_id = ?
                """,
                (owner_session_id,),
            ).fetchone()[0]

            total_analyses = connection.execute(
                """
                SELECT COUNT(*)
                FROM analyses
                WHERE owner_session_id = ?
                """,
                (owner_session_id,),
            ).fetchone()[0]

            severity_rows = connection.execute(
                """
                SELECT f.severity, COUNT(*) AS count
                FROM flags f
                JOIN analyses a ON a.id = f.analysis_id
                WHERE a.owner_session_id = ?
                GROUP BY f.severity
                """,
                (owner_session_id,),
            ).fetchall()

        severity_counts = {row["severity"]: row["count"] for row in severity_rows}

    return {
        "total_documents": total_documents,
        "total_analyses": total_analyses,
        "high_flags": severity_counts.get("High", 0),
        "medium_flags": severity_counts.get("Medium", 0),
        "low_flags": severity_counts.get("Low", 0),
        "total_flags": sum(severity_counts.values()),
    }
