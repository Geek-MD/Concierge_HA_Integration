"""Account filtering regressions across mail, PDF archives and stored history."""
import ast
from contextlib import nullcontext
from datetime import date, datetime, timezone
import email
from email.utils import parsedate_to_datetime
import imaplib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from test_billing import _MODULE as billing
from test_pdf_downloader import _MODULE as downloader
from test_panel_documents import documents
from test_cost_history import _MODULE as history
from test_panel import panel_namespace

_ROOT = Path(__file__).parents[1] / "custom_components/concierge_ha_integration"


class CustomerFilterTests(unittest.TestCase):
    def test_normalization_preserves_identity(self):
        self.assertTrue(billing.matches_customer_number("001.234-5", "0012345"))
        self.assertTrue(billing.matches_customer_number("123-K", "123k"))
        self.assertFalse(billing.matches_customer_number("00123", "123"))
        self.assertFalse(billing.matches_customer_number("123", "1234"))
        self.assertFalse(billing.matches_customer_number("123", None))
        self.assertTrue(billing.matches_customer_number("", None))
        slug = billing.customer_document_slug("water", "001.234-5")
        self.assertEqual(slug, billing.customer_document_slug("water", "0012345"))
        self.assertNotEqual(slug, billing.customer_document_slug("water", "12345"))
        self.assertEqual(billing.customer_document_slug("water", None), "water")

    def _scan(self, bills, *, collect_history=False, pdf_customers=None, full_scan=False, cached=False, match_service=True):
        """Run the real mail scanning method with only external boundaries stubbed."""
        tree = ast.parse((_ROOT / "sensor.py").read_text())
        owner_class = next(node for node in tree.body if getattr(node, "name", "") == "ConciergeServicesCoordinator")
        method = next(node for node in owner_class.body if getattr(node, "name", "") == "_find_latest_email_for_service")
        source = ast.unparse(method).replace("from .cost_history import months_ending", "pass")
        namespace = {
            "remember_document_customer": documents.remember_document_customer,
            "preserve_document": documents.preserve_document,
            "_build_filename": downloader._build_filename,
            "email": email, "imaplib": imaplib, "datetime": datetime,
            "parsedate_to_datetime": parsedate_to_datetime, "_LOGGER": Mock(),
            "normalize_service_id": lambda value: value,
            "resolve_bill_date": billing.resolve_bill_date,
            "parse_bill_date": billing.parse_bill_date,
            "customer_document_slug": billing.customer_document_slug,
            "matches_customer_number": billing.matches_customer_number,
            "Path": Path, "shutil": shutil,
            "TemporaryDirectory": TemporaryDirectory, "nullcontext": nullcontext,
            "months_ending": history.months_ending,
            "extract_attributes_from_email_body": lambda subject, body, kind: json.loads(body),
            "dt_util": SimpleNamespace(DEFAULT_TIME_ZONE=timezone.utc, now=lambda: SimpleNamespace(date=lambda: date(2026, 10, 26))),
        }
        self.last_log = namespace["_LOGGER"]
        exec((_ROOT / "const.py").read_text(), namespace)
        exec("from __future__ import annotations\n" + source, namespace)
        imap = Mock()
        imap.select.return_value = ("OK", [b"1"])
        self.last_imap = imap
        ids = [str(i).encode() for i in range(len(bills))]
        imap.search.return_value = ("OK", [b" ".join(ids)])
        messages = {key: f'From: gas@example.test\nSubject: gas\nMessage-ID: {key.decode()}\n\n{json.dumps(bill)}'.encode() for key, bill in zip(ids, bills)}
        imap.fetch.side_effect = lambda key, mode: ("OK", [(b"RFC822", messages[key])])
        download = Mock(return_value=None)
        namespace["download_pdf_from_email"] = download
        pdf_extract = Mock()
        namespace["extract_attributes_from_pdf"] = pdf_extract
        namespace["should_attempt_addon"] = lambda *args, **kwargs: False
        with TemporaryDirectory() as archive:
            if cached:
                name = downloader._build_filename(billing.customer_document_slug("gas", "00123"), None, bills[0])
                (Path(archive) / name).write_bytes(b"%PDF-0")
            if pdf_customers is not None:
                def save_pdf(msg, directory, slug, *args, **kwargs):
                    # Identical names deliberately exercise overwrite isolation.
                    target = Path(directory) / f"{slug}_2026-10.pdf"
                    target.write_bytes(b"%PDF-" + msg["Message-ID"].encode())
                    return str(target)
                download.side_effect = save_pdf
                pdf_extract.side_effect = lambda path, *args, **kwargs: {"customer_number": pdf_customers[int(Path(path).read_bytes()[5:])]}
            owner = SimpleNamespace(
                _decode_mime_words=lambda value: value,
                _get_email_body=lambda msg: msg.get_payload(),
                _matches_service=lambda *args: "test" if match_service else None, _cached_data_is_complete=lambda data: True,
                _pdf_dir=archive, _json_dir=archive, _cfg={},
                _addon_available=False, _force_addon_attempt=False,
                _recompute_water_derived_attrs=lambda attrs: None,
                _recompute_gc_derived_attrs=lambda attrs: None,
            )
            result = namespace["_find_latest_email_for_service"](
                owner, imap, {"service_type": "gas", "service_id": "gas", "customer_number": "00123"},
                "gas", collect_history=collect_history, full_scan=full_scan,
            )
            files = {file.name: file.read_bytes() for file in Path(archive).glob("*.pdf")}
        return result, download, files

    def test_newer_foreign_and_missing_accounts_do_not_hide_valid_bill(self):
        result, download, _ = self._scan([
            {"customer_number": "001-23", "emission_date": "2026-09-01", "total_amount": 90},
            {"customer_number": "999", "emission_date": "2026-10-01", "total_amount": 200},
            {"emission_date": "2026-10-02", "total_amount": 300},
        ])
        self.assertEqual(result["attributes"]["total_amount"], 90)
        self.assertEqual(result["email_fingerprint"], "0")
        self.assertEqual(download.call_count, 2)  # Known foreign account needs no download.

    def test_no_valid_account_returns_no_sensor_values(self):
        result, _, _ = self._scan([
            {"customer_number": "999", "emission_date": "2026-10-01", "total_amount": 200},
        ])
        self.assertEqual(result, {"last_updated": None, "attributes": {}})

    def test_history_ignores_foreign_and_unknown_accounts(self):
        result, _, _ = self._scan([
            {"customer_number": "00123", "emission_date": "2026-09-01", "total_amount": 90},
            {"customer_number": "00123", "emission_date": "2026-10-01", "total_amount": 100},
            {"emission_date": "2026-10-02", "total_amount": 200},
        ], collect_history=True)
        self.assertEqual(result["attributes"]["total_amount"], 100)
        self.assertEqual(result["email_fingerprint"], "1")
        self.assertEqual([bill["attributes"]["total_amount"] for bill in result["historical_bills"]], [90, 100])

    def test_pdf_only_account_is_checked_before_archiving(self):
        result, _, files = self._scan([
            {"emission_date": "2026-10-01", "total_amount": 100},
            {"emission_date": "2026-10-02", "total_amount": 200},
        ], collect_history=True, pdf_customers=["00123", "999"])
        self.assertEqual(result["attributes"]["total_amount"], 100)
        self.assertEqual(list(files.values()), [b"%PDF-0"])
        self.assertEqual(Path(result["attributes"]["pdf_path"]).name, next(iter(files)))

    def test_missing_bill_warning_distinguishes_foreign_and_unreadable_customer_numbers(self):
        self._scan([
            {"customer_number": "999", "emission_date": "2026-10-01"},
            {"emission_date": "2026-10-01"},
        ])
        warning = self.last_log.warning.call_args.args
        self.assertIn("No bill accepted", warning[0])
        self.assertEqual(warning[3:8], (2, 2, 1, 1, 0))
        self.assertTrue(warning[8])

    def test_missing_bill_warning_identifies_absence_of_service_matches(self):
        self._scan([{}, {}], match_service=False)
        self.assertEqual(self.last_log.warning.call_args.args[3:8], (2, 0, 0, 0, 0))

    def test_receipts_without_folios_do_not_overwrite_each_other(self):
        result, _, files = self._scan([
            {"customer_number": "00123", "emission_date": "2026-10-01", "total_amount": 100},
            {"customer_number": "00123", "emission_date": "2026-10-02", "total_amount": 200},
        ], collect_history=True, pdf_customers=["00123", "00123"])
        self.assertEqual(len(files), 2)
        self.assertEqual(set(files.values()), {b"%PDF-0", b"%PDF-1"})
        self.assertEqual(len(result["historical_bills"]), 2)

    def test_full_rescan_reuses_saved_pdf_without_downloading(self):
        result, download, files = self._scan([
            {"customer_number": "00123", "emission_date": "2026-10-01", "billing_period_start": "2026-10-01", "total_amount": 100},
        ], collect_history=True, pdf_customers=["00123"], full_scan=True, cached=True)
        download.assert_not_called()
        self.assertEqual(result["attributes"]["total_amount"], 100)
        self.assertEqual(len(files), 1)
        self.assertTrue(result["scan_completed"])
        self.last_imap.search.assert_called_once_with(None, "ALL")

    def test_full_rescan_downloads_pdf_only_when_absent(self):
        result, download, files = self._scan([
            {"customer_number": "00123", "emission_date": "2026-10-01", "billing_period_start": "2026-10-01", "total_amount": 100},
        ], collect_history=True, pdf_customers=["00123"], full_scan=True)
        download.assert_called_once()
        self.assertEqual(result["attributes"]["total_amount"], 100)
        self.assertEqual(len(files), 1)

    def test_full_rescan_reads_older_messages_and_uses_bill_date_for_live_values(self):
        bills = [
            {"customer_number": "00123", "emission_date": "2026-10-01", "total_amount": 100},
            *[{"customer_number": "999", "emission_date": "2026-10-01"} for _ in range(101)],
            {"customer_number": "00123", "emission_date": "2026-09-01", "total_amount": 90},
        ]
        result, _, _ = self._scan(bills, collect_history=True, full_scan=True)
        self.assertEqual(self.last_imap.fetch.call_count, 103)
        self.last_imap.search.assert_called_once_with(None, "ALL")
        self.assertEqual(result["attributes"]["total_amount"], 100)
        self.assertEqual(result["email_fingerprint"], "0")
        self.assertEqual(len(result["historical_bills"]), 2)


class AccountHistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_changing_account_rebuilds_only_affected_history(self):
        namespace = panel_namespace()
        entry = SimpleNamespace(entry_id="entry", subentries={
            "gas": SimpleNamespace(data={"customer_number": "00123"}),
            "water": SimpleNamespace(data={}),
        })
        hass = SimpleNamespace(config=SimpleNamespace(path=lambda path: "/tmp/" + path))
        panel = namespace["ConciergePanel"](hass, entry, Mock())
        panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "pdfs_per_service": 12,
            "bills": {"gas": {"old": {}}, "water": {"keep": {}}},
            "backfilled": ["gas", "water"], "customer_numbers": {"gas": "999"},
        })
        await panel.async_load_history()
        self.assertEqual(panel.history, {"water": {"keep": {}}})
        self.assertEqual(panel.backfilled, {"water"})
        self.assertEqual(panel._stored_history()["customer_numbers"], {"gas": "00123"})
        self.assertEqual(panel._service_slugs()["gas"], billing.customer_document_slug("gas", "00123"))

    async def test_same_formatted_account_preserves_history(self):
        namespace = panel_namespace()
        entry = SimpleNamespace(entry_id="entry", subentries={
            "gas": SimpleNamespace(data={"customer_number": "001-23"}),
        })
        hass = SimpleNamespace(config=SimpleNamespace(path=lambda path: "/tmp/" + path))
        panel = namespace["ConciergePanel"](hass, entry, Mock())
        panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "pdfs_per_service": 12,
            "bills": {"gas": {"keep": {}}}, "backfilled": ["gas"],
            "customer_numbers": {"gas": "00123"},
        })
        await panel.async_load_history()
        self.assertEqual(panel.history, {"gas": {"keep": {}}})
        self.assertEqual(panel.backfilled, {"gas"})

    async def test_removing_filter_rebuilds_unfiltered_history(self):
        namespace = panel_namespace()
        entry = SimpleNamespace(entry_id="entry", subentries={"gas": SimpleNamespace(data={})})
        hass = SimpleNamespace(config=SimpleNamespace(path=lambda path: "/tmp/" + path))
        panel = namespace["ConciergePanel"](hass, entry, Mock())
        panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "pdfs_per_service": 12,
            "bills": {"gas": {"old": {}}}, "backfilled": ["gas"],
            "customer_numbers": {"gas": "00123"},
        })
        await panel.async_load_history()
        self.assertEqual(panel.history, {})
        self.assertEqual(panel.backfilled, set())
