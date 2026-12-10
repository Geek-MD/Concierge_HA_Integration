"""Verify grouping and safe, inline access to the panel's cached documents."""
from pathlib import Path
import os
import tempfile
import unittest

from test_addon_structured_extraction import _load_module

_load_module("service_detector")
documents = _load_module("panel_documents")
_PDF = b"%PDF-1.7\nfixture"


class PanelDocumentsTests(unittest.TestCase):
    def test_inventory_groups_exact_service_and_sorts_by_period(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name in (
                "water_2026-05.pdf",
                "aguas_andinas_2026-10_123.pdf",
                "hot_water_2026-08.pdf",
                "water_commercial_2026-09.pdf",
                "water_2026-13.pdf",
                "water_2026-03.txt",
            ):
                (directory / name).write_bytes(_PDF)
            (directory / "water_2026-11.pdf").mkdir()
            (directory / "water_2026-12.pdf").symlink_to("water_2026-05.pdf")

            groups = documents.list_documents(directory, {"water", "hot_water"})
            self.assertEqual(set(groups), {"water", "hot_water"})
            self.assertEqual([doc["month"] for doc in groups["water"]], ["2026-10", "2026-05"])
            self.assertEqual(groups["water"][0]["folio"], "123")
            self.assertEqual(
                groups["water"][0]["path"],
                documents.DOCUMENTS_URL + "/aguas_andinas_2026-10_123.pdf",
            )

    def test_reader_rejects_unconfigured_service_paths_and_invalid_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "water_2026-10.pdf").write_bytes(_PDF)
            (directory / "gas_2026-10.pdf").write_bytes(_PDF)
            (directory / "water_2026-11.pdf").write_bytes(b"not a PDF")
            (directory / "water_2026-12.pdf").symlink_to("water_2026-10.pdf")
            (directory / "water_2026-09.pdf").mkdir()
            self.assertEqual(documents.read_document(directory, "water_2026-10.pdf", {"water"}), _PDF)
            for filename in (
                "gas_2026-10.pdf",
                "../water_2026-10.pdf",
                "water_2026-09.pdf",
                "water_2026-11.pdf",
                "water_2026-12.pdf",
            ):
                with self.subTest(filename=filename):
                    self.assertIsNone(documents.read_document(directory, filename, {"water"}))

    def test_missing_cache_returns_no_documents(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(documents.list_documents(Path(tmp) / "missing", {"water"}), {})

    def test_archive_keeps_twelve_per_service_by_billing_month(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            old = directory / "aguas_andinas_2024-12.pdf"
            old.write_bytes(_PDF)
            separate = directory / "hot_water_2024-01.pdf"
            separate.write_bytes(_PDF)
            for month in range(1, 13):
                bill = directory / f"water_2025-{month:02}.pdf"
                bill.write_bytes(_PDF)
                os.utime(bill, (0, 0))

            self.assertEqual(documents.prune_service_documents(directory, "water", 12), 1)
            self.assertFalse(old.exists())
            self.assertTrue(separate.exists())
            groups = documents.list_documents(directory, {"water", "hot_water"})
            self.assertEqual(len(groups["water"]), 12)
            self.assertEqual(len(groups["hot_water"]), 1)
