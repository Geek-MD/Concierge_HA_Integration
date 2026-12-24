"""Panel lifecycle tests with Home Assistant boundaries replaced by fakes."""
import ast
import asyncio
import math
import logging
from contextlib import nullcontext
from tempfile import TemporaryDirectory
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from test_cost_history import _MODULE as history_module
from test_billing import _MODULE as billing_module
from test_addon_structured_extraction import diagnostics

_ROOT = Path(__file__).parents[1] / "custom_components/concierge_ha_integration"


def panel_namespace():
    """Load actual panel classes without requiring a running HA installation."""
    tree = ast.parse((_ROOT / "panel.py").read_text())
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    async def register_panel(hass, **kwargs):
        hass.data.setdefault("frontend_panels", {})[kwargs["frontend_url_path"]] = True

    namespace = {
        "recover_hot_water_amount": diagnostics.recover_hot_water_amount,
        "matches_customer_number": billing_module.matches_customer_number,
        "normalize_customer_number": billing_module.normalize_customer_number,
        "customer_document_slug": billing_module.customer_document_slug,
        "normalize_service_id": lambda value: value,
        "_LOGGER": logging.getLogger("test_panel"),
        "CONF_ADDRESS": "address",
        "CONF_CUSTOMER_NUMBER": "customer_number", "CONF_SERVICE_ID": "service_id",
        "nullcontext": nullcontext, "TemporaryDirectory": TemporaryDirectory,
        "math": math,
        "asyncio": asyncio, "Store": Mock(), "callback": lambda fn: fn,
        "ToggleEntity": type("ToggleEntity", (), {}),
        "RestoreEntity": type("RestoreEntity", (), {}),
        "DOMAIN": "concierge_ha_integration", "PANEL_PATH": "concierge",
        "VISIBILITY_ENTITY": "input_boolean.concierge_show_panel",
        "MODULE_URL": "/concierge_panel/concierge-panel.js",
        "HISTORY_MONTHS": history_module.HISTORY_MONTHS,
        "PDF_FILES_PER_SERVICE": 12,
        "HomeAssistantView": type("HomeAssistantView", (), {}),
        "DOCUMENTS_URL": "/api/concierge_ha_integration/documents",
        "Path": Path, "PDF_SUBDIR": "concierge_ha_integration/pdfs",
        "CONF_SERVICE_NAME": "service_name", "CONF_SERVICE_TYPE": "service_type",
        "DATA_INSTANCES": "entity_components",
        "dt_util": SimpleNamespace(now=lambda: SimpleNamespace(date=lambda: date(2026, 10, 26))),
        "parse_bill_date": lambda value: date.fromisoformat(value) if value else None,
        "record_bill": history_module.record_bill,
        "frontend": SimpleNamespace(
            DATA_PANELS="frontend_panels",
            async_remove_panel=Mock(side_effect=lambda hass, path: hass.data.get("frontend_panels", {}).pop(path, None)),
        ),
        "panel_custom": SimpleNamespace(async_register_panel=AsyncMock(side_effect=register_panel)),
    }
    exec("from __future__ import annotations\n" + ast.unparse(ast.Module(body=classes, type_ignores=[])), namespace)
    return namespace


class PanelTests(unittest.IsolatedAsyncioTestCase):
    """Verify real registration, restoration and recording decisions."""

    def setUp(self):
        self.ns = panel_namespace()
        self.hass = Mock()
        self.hass.data = {}
        self.hass.config.path.return_value = "/config/concierge_ha_integration/pdfs"
        self.hass.states.is_state.return_value = True
        self.entry = SimpleNamespace(entry_id="entry", subentries={})
        self.panel = self.ns["ConciergePanel"](self.hass, self.entry, Mock())

    async def test_toggle_registers_and_removes_panel(self):
        await self.panel.async_visibility()
        register = self.ns["panel_custom"].async_register_panel
        self.assertEqual(register.await_count, 1)
        self.hass.states.is_state.return_value = False
        await self.panel.async_visibility()
        self.assertEqual(register.await_count, 1)
        self.assertEqual(self.ns["frontend"].async_remove_panel.call_count, 1)

    async def test_repeated_visibility_updates_do_not_remove_or_reregister_a_visible_panel(self):
        self.assertFalse(hasattr(self.ns["frontend"], "async_panel_exists"))
        await self.panel.async_visibility()
        await self.panel.async_visibility()
        self.ns["panel_custom"].async_register_panel.assert_awaited_once()
        self.ns["frontend"].async_remove_panel.assert_not_called()

    async def test_hiding_an_unregistered_panel_does_not_request_removal(self):
        self.hass.states.is_state.return_value = False
        await self.panel.async_visibility()
        self.ns["frontend"].async_remove_panel.assert_not_called()
        self.ns["panel_custom"].async_register_panel.assert_not_awaited()

    async def test_unload_flushes_history_and_prevents_reregistration(self):
        self.panel.store.async_save = AsyncMock()
        self.panel.history = {"water": {"2026-10-01": {"amount": 100, "month": "2026-10"}}}
        await self.panel.async_unload()
        self.panel.store.async_save.assert_awaited_once_with({
            "window_months": 24, "pdfs_per_service": 12,
            "bills": self.panel.history, "backfilled": [], "customer_numbers": {},
            "common_expenses_split": True, "common_expenses_include_hot_water": True,
            "archive_recovery_version": 1, "archive_recovered": [],
        })
        await self.panel.async_visibility()
        self.ns["panel_custom"].async_register_panel.assert_not_awaited()

    def test_backfill_and_current_totals_use_service_specific_amounts(self):
        self.entry.subentries = {"gc": SimpleNamespace(data={"service_type": "common_expenses"})}
        self.panel.coordinator.data = {"services": {"gc": {
            "historical_bills": [{"attributes": {"emission_date": "2026-09-01", "gc_total": 90}}],
            "attributes": {"emission_date": "2026-10-01", "gc_total": 100, "total_amount": 999},
        }}}
        self.panel._updated()
        self.assertEqual(self.panel.history["gc"]["2026-10-01"]["amount"], 100)
        self.assertEqual(self.panel.history["gc"]["2026-09-01"]["amount"], 90)
        self.panel._updated()
        self.assertEqual(len(self.panel.history["gc"]), 2)
        self.assertEqual(self.panel.backfilled, {"gc"})

    async def test_legacy_history_preserved_and_eligible_for_expanded_backfill(self):
        legacy = {"water": {"2026-10-01": {"amount": 100, "month": "2026-10"}}}
        self.panel.store.async_load = AsyncMock(return_value=legacy)
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history, legacy)
        self.assertEqual(self.panel.backfilled, set())

    async def test_completed_empty_backfill_is_persisted(self):
        self.entry.subentries = {"water": SimpleNamespace(data={"service_type": "water"})}
        self.panel.coordinator.data = {"services": {"water": {"historical_bills": []}}}
        self.panel._updated()
        stored = self.panel._stored_history()
        self.panel.store.async_load = AsyncMock(return_value=stored)
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history, {})
        self.assertEqual(self.panel.backfilled, {"water"})

    async def test_upgrade_rescans_archive_without_discarding_saved_totals(self):
        bills = {"gas": {"2026-10-01": {"amount": 100, "month": "2026-10"}}}
        self.panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "bills": bills, "backfilled": ["gas"],
        })
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history, bills)
        self.assertEqual(self.panel.backfilled, set())


class BackfillTests(unittest.TestCase):
    """Historical scans must not replace the live sensors with the oldest bill."""

    def test_backfill_preserves_latest_and_returns_all_bills(self):
        import email
        import imaplib
        import json
        from datetime import datetime, timezone
        from email.utils import parsedate_to_datetime

        namespace = panel_namespace()
        exec((_ROOT / "const.py").read_text(), namespace)
        tree = ast.parse((_ROOT / "sensor.py").read_text())
        coordinator = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ConciergeServicesCoordinator")
        method = next(node for node in coordinator.body if isinstance(node, ast.FunctionDef) and node.name == "_find_latest_email_for_service")
        namespace.update({
            "email": email, "imaplib": imaplib, "datetime": datetime,
            "parsedate_to_datetime": parsedate_to_datetime, "_LOGGER": Mock(),
            "normalize_service_id": lambda value: value,
            "resolve_bill_date": lambda attrs, **kwargs: (date.fromisoformat(attrs["emission_date"]), "emission_date"),
            "Path": Path,
            "extract_attributes_from_email_body": lambda subject, body, kind: json.loads(body),
            "download_pdf_from_email": lambda *args, **kwargs: None,
            "dt_util": SimpleNamespace(DEFAULT_TIME_ZONE=timezone.utc),
        })
        exec("from __future__ import annotations\n" + ast.unparse(method), namespace)
        owner = SimpleNamespace(
            _decode_mime_words=lambda value: value,
            _get_email_body=lambda msg: msg.get_payload(),
            _matches_service=lambda *args: "test",
            _pdf_dir="/tmp", _cfg={},
        )
        imap = Mock()
        imap.search.return_value = ("OK", [b"1 2"])
        messages = {
            b"1": b'From: gas@example.test\nSubject: gas\n\n{"emission_date":"2026-09-01","total_amount":90}',
            b"2": b'From: gas@example.test\nSubject: gas\n\n{"emission_date":"2026-10-01","total_amount":100}',
        }
        imap.fetch.side_effect = lambda key, mode: ("OK", [(b"RFC822", messages[key])])
        # Avoid a relative import in the isolated function while retaining the
        # actual search, parsing, preservation and historical traversal code.
        method_source = ast.unparse(method).replace("from .cost_history import months_ending", "pass")
        namespace["months_ending"] = history_module.months_ending
        namespace["dt_util"].now = lambda: SimpleNamespace(date=lambda: date(2026, 10, 26))
        exec("from __future__ import annotations\n" + method_source, namespace)
        result = namespace["_find_latest_email_for_service"](
            owner, imap, {"service_type": "gas", "service_id": "gas"}, "gas", collect_history=True
        )
        self.assertEqual(result["attributes"]["total_amount"], 100)
        self.assertEqual([bill["attributes"]["total_amount"] for bill in result["historical_bills"]], [90, 100])
        self.assertEqual(result["last_updated"].date(), date(2026, 10, 1))
        imap.search.assert_called_once_with(None, "SINCE", "01-Nov-2024")


class PanelStartupTests(unittest.IsolatedAsyncioTestCase):
    """A slow first inbox scan must never hold open config entry setup."""

    async def _setup_entry(self, *, restored, backfilled):
        tree = ast.parse((_ROOT / "__init__.py").read_text())
        setup = next(node for node in tree.body if getattr(node, "name", None) == "async_setup_entry")
        refresh_started = asyncio.Event()
        release_refresh = asyncio.Event()

        async def refresh():
            panel.async_recover_archives.assert_awaited_once()
            refresh_started.set()
            await release_refresh.wait()

        coordinator = SimpleNamespace(
            async_restore_data=AsyncMock(return_value=restored),
            async_request_refresh=Mock(side_effect=refresh),
        )
        panel = SimpleNamespace(
            backfilled=backfilled, async_load_history=AsyncMock(), async_setup=AsyncMock(), async_recover_archives=AsyncMock(),
        )
        namespace = {
            "DOMAIN": "concierge", "_PENDING_DISCOVERIES_KEY": "discoveries",
            "ConciergeServicesCoordinator": Mock(return_value=coordinator),
            "ConciergePanel": Mock(return_value=panel), "PLATFORMS": [],
            "_async_update_listener": Mock(), "_async_register_force_refresh_service": Mock(),
            "_async_register_recalculate_service": Mock(), "_async_register_set_value_service": Mock(),
            "_async_discover_services": AsyncMock(), "async_track_time_interval": Mock(),
            "callback": lambda fn: fn, "_DISCOVERY_INTERVAL": None,
            "_LOGGER": Mock(), "async_log_task": Mock(),
        }
        exec("from __future__ import annotations\n" + ast.unparse(setup), namespace)
        hass = SimpleNamespace(
            data={}, config_entries=SimpleNamespace(async_forward_entry_setups=AsyncMock()),
        )
        tasks = []

        def create_background_task(_hass, coroutine, *, name):
            panel.async_setup.assert_awaited_once()
            tasks.append(asyncio.create_task(coroutine, name=name))

        entry = SimpleNamespace(
            entry_id="entry", options={}, data={}, subentries={"gas": {}},
            async_on_unload=Mock(), add_update_listener=Mock(),
            async_create_background_task=create_background_task,
        )
        try:
            self.assertTrue(await asyncio.wait_for(namespace["async_setup_entry"](hass, entry), 1))
            await asyncio.wait_for(refresh_started.wait(), 1)
            self.assertEqual(coordinator.collect_bill_history, {"gas"} - backfilled)
            self.assertFalse(tasks[0].done())
            namespace["_async_discover_services"].assert_not_awaited()
            release_refresh.set()
            await asyncio.wait_for(tasks[0], 1)
            namespace["_async_discover_services"].assert_awaited_once_with(hass, entry)
        finally:
            release_refresh.set()
            for task in tasks:
                await task

    async def test_no_cache_still_registers_panel_before_slow_refresh(self):
        await self._setup_entry(restored=False, backfilled=set())

    async def test_existing_cache_starts_backfill_if_history_is_missing(self):
        await self._setup_entry(restored=True, backfilled=set())

    async def test_complete_cache_still_reconnects_in_background(self):
        await self._setup_entry(restored=True, backfilled={"gas"})
