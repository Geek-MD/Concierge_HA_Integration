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

    def test_verified_legacy_gas_receipt_remains_visible_and_readable_after_filtering(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            name = "gas_2026-09_42.pdf"
            (directory / name).write_bytes(_PDF)
            target = "gas_account_3030313233"
            accounts = {"gas": (target, "001-23")}
            self.assertEqual(documents.list_documents(directory, {target}, accounts), {})
            documents.remember_document_customer(directory, name, "00123")
            groups = documents.list_documents(directory, {target}, accounts)
            self.assertEqual(len(groups[target]), 1)
            self.assertEqual(documents.read_document(directory, name, {target}, accounts), _PDF)
            foreign = {"gas": (target, "999")}
            self.assertEqual(documents.list_documents(directory, {target}, foreign), {})
            self.assertIsNone(documents.read_document(directory, name, {target}, foreign))

    def test_replaced_pdf_invalidates_previously_verified_customer(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            name = "gas_2026-09_42.pdf"
            (directory / name).write_bytes(_PDF)
            documents.remember_document_customer(directory, name, "00123")
            (directory / name).write_bytes(_PDF + b"different bill")
            accounts = {"gas": ("gas_account_test", "00123")}
            self.assertEqual(documents.list_documents(directory, {"gas_account_test"}, accounts), {})
            self.assertIsNone(documents.read_document(directory, name, {"gas_account_test"}, accounts))

    def test_migrated_copy_and_verified_original_are_listed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = "gas_2026-09_42.pdf"
            target = "gas_account_3030313233"
            copy = f"{target}_2026-09_42.pdf"
            (directory / original).write_bytes(_PDF)
            (directory / copy).write_bytes(_PDF)
            documents.remember_document_customer(directory, original, "00123")
            groups = documents.list_documents(directory, {target}, {"gas": (target, "00123")})
            self.assertEqual(len(groups[target]), 1)
            self.assertTrue(groups[target][0]["path"].endswith(copy))

    def test_ownership_symlink_is_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            name = "gas_2026-09_42.pdf"
            (directory / name).write_bytes(_PDF)
            documents.remember_document_customer(directory, name, "00123")
            sidecar = directory / f"{name}.customer.json"
            other = directory / "other.json"
            other.write_bytes(sidecar.read_bytes())
            sidecar.unlink()
            sidecar.symlink_to(other)
            accounts = {"gas": ("gas_account_test", "00123")}
            self.assertEqual(documents.list_documents(directory, {"gas_account_test"}, accounts), {})

    def test_different_receipts_with_same_filename_are_preserved_and_repeats_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source = directory / "download.tmp"
            name = "gas_2026-10.pdf"
            source.write_bytes(b"%PDF-first")
            first = documents.preserve_document(source, directory, name)
            source.write_bytes(b"%PDF-second")
            second = documents.preserve_document(source, directory, name)
            self.assertNotEqual(first, second)
            self.assertEqual(Path(first).read_bytes(), b"%PDF-first")
            self.assertEqual(Path(second).read_bytes(), b"%PDF-second")
            self.assertEqual(documents.preserve_document(source, directory, name), second)
            self.assertEqual(len(documents.list_documents(directory, {"gas"})["gas"]), 2)
            self.assertEqual(documents.read_document(directory, Path(second).name, {"gas"}), b"%PDF-second")
