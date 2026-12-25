import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

import db


class TestDatabase(unittest.TestCase):

    def setUp(self):
        """Create an isolated temporary database for each test."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name,
            "test_clauselens.db",
        )

        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

        with closing(db._conn()) as connection, connection:
            connection.execute(
                """
                INSERT INTO documents
                (filename, created_at, pages, full_text)
                VALUES (?, ?, ?, ?)
                """,
                (
                    "sample_contract.txt",
                    "2026-12-20",
                    2,
                    "This is a sample contract.",
                ),
            )

            self.document_id = connection.execute(
                "SELECT id FROM documents"
            ).fetchone()["id"]

            connection.execute(
                """
                INSERT INTO analyses
                (doc_id, created_at, mode, policy_json,
                 stats_json, summary, checks_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.document_id,
                    "2026-12-20",
                    "offline",
                    "{}",
                    '{"mode": "offline"}',
                    "Sample analysis summary",
                    "[]",
                ),
            )

            self.analysis_id = connection.execute(
                "SELECT id FROM analyses"
            ).fetchone()["id"]

            connection.execute(
                """
                INSERT INTO chunks
                (doc_id, chunk_id, page, section,
                 char_start, source, bbox, text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.document_id,
                    "chunk_1",
                    1,
                    "Payment Terms",
                    0,
                    "text",
                    "[]",
                    "Payment must be completed within 30 days.",
                ),
            )

            connection.execute(
                """
                INSERT INTO findings
                (doc_id, type, chunk_id, quote,
                 char_start, char_end, page, value_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.document_id,
                    "payment",
                    "chunk_1",
                    "Payment must be completed within 30 days.",
                    0,
                    44,
                    1,
                    '{"days": 30}',
                ),
            )

            connection.execute(
                """
                INSERT INTO flags
                (analysis_id, severity, kind, category,
                 rule, message, quote, page, section, flag_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.analysis_id,
                    "High",
                    "risk",
                    "payment",
                    "payment_limit",
                    "Payment period exceeds policy.",
                    "Payment must be completed within 30 days.",
                    1,
                    "Payment Terms",
                    '{"severity": "High", "kind": "risk"}',
                ),
            )

    def tearDown(self):
        """Restore original database configuration and clean up."""
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_list_analyses(self):
        results = db.list_analyses()

        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["filename"],
            "sample_contract.txt",
        )
        self.assertEqual(results[0]["high_flags"], 1)

    def test_search_analyses(self):
        results = db.list_analyses("sample_contract")

        self.assertEqual(len(results), 1)

    def test_load_analysis(self):
        result = db.load_analysis(self.analysis_id)

        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "sample_contract.txt")
        self.assertEqual(len(result["chunks"]), 1)
        self.assertEqual(len(result["flags"]), 1)
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["findings"][0]["type"], "payment")

    def test_load_missing_analysis(self):
        result = db.load_analysis(99999)

        self.assertIsNone(result)

    def test_delete_analysis(self):
        result = db.delete_analysis(self.analysis_id)

        self.assertTrue(result)
        self.assertIsNone(db.load_analysis(self.analysis_id))

    def test_delete_missing_analysis(self):
        result = db.delete_analysis(99999)

        self.assertFalse(result)

    def test_portfolio_stats(self):
        result = db.get_portfolio_stats()

        self.assertEqual(result["total_documents"], 1)
        self.assertEqual(result["total_analyses"], 1)
        self.assertEqual(result["high_flags"], 1)
        self.assertEqual(result["total_flags"], 1)
    def _create_owned_analysis(self, owner_session_id, filename):
        with closing(db._conn()) as connection, connection:
            document_id = connection.execute(
                """
                INSERT INTO documents
                (filename, created_at, pages, full_text)
                VALUES (?, ?, ?, ?)
                """,
                (
                    filename,
                    "2026-12-25",
                    1,
                    "Private contract content.",
                ),
            ).lastrowid

            analysis_id = connection.execute(
                """
                INSERT INTO analyses
                (doc_id, created_at, mode, policy_json,
                 stats_json, summary, checks_json, owner_session_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    "2026-12-25",
                    "offline",
                    "{}",
                    '{"mode": "offline"}',
                    "Private analysis",
                    "[]",
                    owner_session_id,
                ),
            ).lastrowid

            connection.execute(
                """
                INSERT INTO chunks
                (doc_id, chunk_id, page, section,
                 char_start, source, bbox, text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    "private_chunk",
                    1,
                    "Private Section",
                    0,
                    "text",
                    "[]",
                    "Private contract content.",
                ),
            )

            connection.execute(
                """
                INSERT INTO flags
                (analysis_id, severity, kind, category,
                 rule, message, quote, page, section, flag_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis_id,
                    "High",
                    "risk",
                    "privacy",
                    "private_rule",
                    "Private finding",
                    "Private contract content.",
                    1,
                    "Private Section",
                    '{"severity": "High"}',
                ),
            )

        return analysis_id

    def test_visitor_can_only_list_own_analyses(self):
        visitor_a = "visitor-a"
        visitor_b = "visitor-b"

        analysis_a = self._create_owned_analysis(
            visitor_a, "visitor_a.txt"
        )
        self._create_owned_analysis(
            visitor_b, "visitor_b.txt"
        )

        results_a = db.list_analyses(owner_session_id=visitor_a)
        results_b = db.list_analyses(owner_session_id=visitor_b)

        self.assertEqual([row["id"] for row in results_a], [analysis_a])
        self.assertEqual(len(results_b), 1)
        self.assertEqual(results_b[0]["filename"], "visitor_b.txt")

    def test_search_cannot_bypass_visitor_filter(self):
        self._create_owned_analysis(
            "visitor-a", "visitor_a_unique_marker.txt"
            )
        self._create_owned_analysis(
            "visitor-b", "visitor_b_document.txt"
            )
        results = db.list_analyses(
            search="visitor_a_unique_marker",
            owner_session_id="visitor-b",
            )
        self.assertEqual(results, [])

    def test_visitor_cannot_load_another_visitors_analysis(self):
        analysis_a = self._create_owned_analysis(
            "visitor-a", "visitor_a.txt"
        )

        self.assertIsNone(
            db.load_analysis(
                analysis_a,
                owner_session_id="visitor-b",
            )
        )

    def test_visitor_cannot_load_another_visitors_context(self):
        analysis_a = self._create_owned_analysis(
            "visitor-a", "visitor_a.txt"
        )

        self.assertIsNone(
            db.load_analysis_context(
                analysis_a,
                owner_session_id="visitor-b",
            )
        )

    def test_visitor_cannot_get_another_visitors_document_id(self):
        analysis_a = self._create_owned_analysis(
            "visitor-a", "visitor_a.txt"
        )

        self.assertIsNone(
            db.get_document_id(
                analysis_a,
                owner_session_id="visitor-b",
            )
        )

    def test_visitor_cannot_delete_another_visitors_analysis(self):
        analysis_a = self._create_owned_analysis(
            "visitor-a", "visitor_a.txt"
        )

        result = db.delete_analysis(
            analysis_a,
            owner_session_id="visitor-b",
        )

        self.assertFalse(result)
        self.assertIsNotNone(
            db.load_analysis(
                analysis_a,
                owner_session_id="visitor-a",
            )
        )

    def test_visitor_dashboard_stats_are_isolated(self):
        self._create_owned_analysis("visitor-a", "visitor_a.txt")
        self._create_owned_analysis("visitor-b", "visitor_b.txt")

        stats_a = db.get_portfolio_stats("visitor-a")
        stats_b = db.get_portfolio_stats("visitor-b")

        self.assertEqual(stats_a["total_analyses"], 1)
        self.assertEqual(stats_a["total_documents"], 1)
        self.assertEqual(stats_a["high_flags"], 1)

        self.assertEqual(stats_b["total_analyses"], 1)
        self.assertEqual(stats_b["total_documents"], 1)
        self.assertEqual(stats_b["high_flags"], 1)

    def test_legacy_analysis_is_not_visible_to_visitor(self):
        results = db.list_analyses(
            owner_session_id="visitor-a"
        )

        self.assertEqual(results, [])

        self.assertIsNone(
            db.load_analysis(
                self.analysis_id,
                owner_session_id="visitor-a",
            )
        )


if __name__ == "__main__":
    unittest.main()
