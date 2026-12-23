"""Recovery reads local receipts first, scopes accounts and handles inbox failures."""
import ast
from datetime import datetime, timezone
import logging
import math
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock
import urllib.parse

from test_billing import _MODULE as billing
from test_addon_structured_extraction import diagnostics
from test_panel_documents import documents

_ROOT = Path(__file__).parents[1] / "custom_components/concierge_ha_integration"


def method_namespace(name):
    tree = ast.parse((_ROOT / "sensor.py").read_text())
    coordinator = next(node for node in tree.body if getattr(node, "name", "") == "ConciergeServicesCoordinator")
    method = next(node for node in coordinator.body if getattr(node, "name", "") == name)
    namespace = {
        "math": math, "merge_missing_extracted_attributes": diagnostics.merge_missing_extracted_attributes,
        "shutil": shutil, "Path": Path, "urllib": urllib, "datetime": datetime,
        "dt_util": SimpleNamespace(DEFAULT_TIME_ZONE=timezone.utc),
        "normalize_service_id": lambda value: value,
        "customer_document_slug": billing.customer_document_slug,
        "matches_customer_number": billing.matches_customer_number,
        "parse_bill_date": billing.parse_bill_date, "resolve_bill_date": billing.resolve_bill_date,
        "list_documents": documents.list_documents, "prune_service_documents": Mock(),
        "_LOGGER": logging.getLogger("test_rebuild"),
    }
    exec((_ROOT / "const.py").read_text(), namespace)
    exec("from __future__ import annotations\n" + ast.unparse(method), namespace)
    return namespace


class ServiceRebuildTests(unittest.TestCase):
    def test_local_pdfs_read_before_inbox_and_pruning_and_account_filter_applies(self):
        ns = method_namespace("_rebuild_service_data")
        imap = Mock()
        ns["imaplib"] = SimpleNamespace(IMAP4_SSL=Mock(return_value=imap))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("gas_2026-09_10.pdf", "gas_2026-10_11.pdf", "water_2026-10.pdf"):
                (root / name).write_bytes(b"%PDF-fixture")
            owner = SimpleNamespace(
                config_entry=SimpleNamespace(subentries={"selected": SimpleNamespace(data={
                    "service_type": "gas", "service_id": "gas", "customer_number": "00123",
                })}), _pdf_dir=directory, _mail_scan_lock=RLock(),
                _cfg={"imap_server": "example.test", "imap_port": 993, "email": "user", "password": "test-only"},
            )
            owner._extract_archived_bill = Mock(side_effect=lambda path, kind: {
                "customer_number": "00123" if "-09_" in path else "999",
                "emission_date": "2026-09-01" if "-09_" in path else "2026-10-01",
                "total_amount": 90,
            })

            def scan(*args, **kwargs):
                self.assertEqual(owner._extract_archived_bill.call_count, 2)
                ns["prune_service_documents"].assert_not_called()
                self.assertTrue(kwargs["full_scan"])
                self.assertTrue(kwargs["allow_cached_pdf"])
                self.assertEqual(kwargs["archived_by_folio"], {"10": str(root / f"{billing.customer_document_slug('gas', '00123')}_2026-09_10.pdf")})
                return {"scan_completed": True, "scan_errors": 0, "historical_bills": []}

            owner._find_latest_email_for_service = Mock(side_effect=scan)
            result = ns["_rebuild_service_data"](owner, "selected")
            self.assertEqual(result["archive_pdfs"], 2)
            self.assertEqual(len(result["historical_bills"]), 1)
            self.assertEqual(result["attributes"]["customer_number"], "00123")
            self.assertTrue(result["email_scan_complete"])
            ns["prune_service_documents"].assert_called_once()
            imap.logout.assert_called_once()

    def test_scoped_local_pdf_can_recover_history_when_mail_is_unavailable(self):
        ns = method_namespace("_rebuild_service_data")
        ns["imaplib"] = SimpleNamespace(IMAP4_SSL=Mock(side_effect=OSError("offline")))
        with TemporaryDirectory() as directory:
            slug = billing.customer_document_slug("common_expenses", "00123")
            (Path(directory) / f"{slug}_2026-09.pdf").write_bytes(b"%PDF-fixture")
            owner = SimpleNamespace(
                config_entry=SimpleNamespace(subentries={"gc": SimpleNamespace(data={
                    "service_type": "common_expenses", "service_id": "common_expenses", "customer_number": "00123",
                })}), _pdf_dir=directory, _mail_scan_lock=RLock(),
                _cfg={"imap_server": "example.test", "imap_port": 993, "email": "user", "password": "test-only"},
                _extract_archived_bill=Mock(return_value={"gc_total": 150, "hot_water_amount": 30}),
            )
            with self.assertLogs("test_rebuild", level="WARNING"):
                result = ns["_rebuild_service_data"](owner, "gc")
            self.assertEqual(result["last_updated"].date().isoformat(), "2026-09-01")
            self.assertEqual(result["attributes"]["customer_number"], "00123")
            self.assertEqual(result["attributes"]["hot_water_amount"], 30)
            self.assertFalse(result["email_scan_complete"])


class RebuildPublicationTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_empty_rebuild_preserves_live_values_and_retry_eligibility(self):
        ns = method_namespace("async_rebuild_service")
        previous = {"last_updated": datetime(2026, 10, 1, tzinfo=timezone.utc), "attributes": {"total_amount": 100}}
        result = {"last_updated": None, "attributes": {}, "historical_bills": [], "archive_pdfs": 0, "email_scan_complete": False, "scan_errors": 0}
        owner = SimpleNamespace(
            data={"services": {"gas": previous}}, _async_manage_addon_notification=AsyncMock(),
            _rebuild_service_data=Mock(), _async_save_data=AsyncMock(), async_set_updated_data=Mock(),
            hass=SimpleNamespace(async_add_executor_job=AsyncMock(return_value=result)),
        )
        await ns["async_rebuild_service"](owner, "gas")
        published = owner.async_set_updated_data.call_args.args[0]["services"]["gas"]
        self.assertEqual(published, previous)
        self.assertNotIn("historical_bills", published)

    async def test_older_recovered_bill_does_not_replace_newer_sensor_values(self):
        ns = method_namespace("async_rebuild_service")
        previous = {"last_updated": datetime(2026, 10, 1, tzinfo=timezone.utc), "attributes": {"total_amount": 100}}
        recovered = {"last_updated": datetime(2026, 9, 1, tzinfo=timezone.utc), "attributes": {"total_amount": 90}}
        result = {**recovered, "historical_bills": [recovered], "archive_pdfs": 1, "email_scan_complete": True, "scan_errors": 0}
        owner = SimpleNamespace(
            data={"services": {"gas": previous}}, _async_manage_addon_notification=AsyncMock(),
            _rebuild_service_data=Mock(), _async_save_data=AsyncMock(), async_set_updated_data=Mock(),
            hass=SimpleNamespace(async_add_executor_job=AsyncMock(return_value=result)),
        )
        await ns["async_rebuild_service"](owner, "gas")
        published = owner.async_set_updated_data.call_args.args[0]["services"]["gas"]
        self.assertEqual(published["attributes"], previous["attributes"])
        self.assertEqual(published["historical_bills"], [recovered])

    async def test_partial_extraction_preserves_omitted_values_for_same_bill(self):
        ns = method_namespace("async_rebuild_service")
        stamp = datetime(2026, 10, 1, tzinfo=timezone.utc)
        previous = {"last_updated": stamp, "attributes": {"total_amount": 100, "consumption": 3}}
        recovered = {"last_updated": stamp, "attributes": {"total_amount": 120}}
        result = {**recovered, "historical_bills": [recovered], "archive_pdfs": 1, "email_scan_complete": True, "scan_errors": 0}
        owner = SimpleNamespace(
            data={"services": {"gas": previous}}, _async_manage_addon_notification=AsyncMock(),
            _rebuild_service_data=Mock(), _async_save_data=AsyncMock(), async_set_updated_data=Mock(),
            hass=SimpleNamespace(async_add_executor_job=AsyncMock(return_value=result)),
        )
        await ns["async_rebuild_service"](owner, "gas")
        attrs = owner.async_set_updated_data.call_args.args[0]["services"]["gas"]["attributes"]
        self.assertEqual(attrs["total_amount"], 120)
        self.assertEqual(attrs["consumption"], 3)
