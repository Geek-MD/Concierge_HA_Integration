"""Settings changes and per-source recovery must remain isolated and admin-only."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from test_panel import panel_namespace

_ROOT = Path(__file__).parents[1] / "custom_components/concierge_ha_integration"


class PanelSettingsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ns = panel_namespace()
        self.sub = SimpleNamespace(title="Gas", data={"service_type": "gas", "customer_number": "00123", "sample_from": "bill@example.test"})
        self.entry = SimpleNamespace(
            entry_id="entry", data={"email": "private@example.test", "password": "secret"},
            options={"addon_api_token": "private-token"}, subentries={"gas": self.sub},
        )
        self.hass = SimpleNamespace(config=SimpleNamespace(path=lambda path: "/tmp/" + path), config_entries=Mock())
        self.coordinator = SimpleNamespace(data={"services": {"gas": {"attributes": {"customer_number": "00999"}}}})
        self.panel = self.ns["ConciergePanel"](self.hass, self.entry, self.coordinator)
        self.panel.store.async_save = AsyncMock()

    def test_settings_expose_saved_and_detected_numbers_without_credentials(self):
        result = self.panel.settings_payload()
        self.assertEqual(result["services"][0]["customer_number"], "00123")
        self.assertEqual(result["services"][0]["detected_customer_number"], "00999")
        self.assertNotIn("secret", str(result))
        self.assertNotIn("private-token", str(result))
        self.assertNotIn("private@example.test", str(result))

    def test_save_address_preserves_other_options(self):
        self.panel.save_settings({"address": "  42 Main Street  "})
        self.hass.config_entries.async_update_entry.assert_called_once_with(
            self.entry, options={"addon_api_token": "private-token", "address": "42 Main Street"},
        )

    def test_save_customer_preserves_service_matching_fields_and_leading_zeros(self):
        self.panel.save_settings({"subentry_id": "gas", "customer_number": " 00012-3 "})
        self.hass.config_entries.async_update_subentry.assert_called_once_with(
            self.entry, self.sub, data={**self.sub.data, "customer_number": "00012-3"},
        )

    def test_invalid_service_and_saving_during_recovery_are_rejected(self):
        with self.assertRaises(ValueError):
            self.panel.save_settings({"subentry_id": "other", "customer_number": "123"})
        self.panel.rescans["gas"] = {"state": "running"}
        with self.assertRaises(ValueError):
            self.panel.save_settings({"address": "42 Main Street"})
        self.hass.config_entries.async_update_entry.assert_not_called()

    async def test_rescan_is_per_source_and_duplicate_jobs_are_rejected(self):
        tasks = []
        self.entry.async_create_background_task = lambda hass, coro, **kwargs: tasks.append(asyncio.create_task(coro))
        self.coordinator.async_rebuild_service = AsyncMock(return_value={
            "bills_found": 2, "archive_pdfs": 1, "email_scan_complete": True, "scan_errors": 0,
        })
        self.panel.start_rescan("gas")
        with self.assertRaises(ValueError):
            self.panel.start_rescan("gas")
        with self.assertRaises(ValueError):
            self.panel.start_rescan("gas:hot_water")
        await asyncio.gather(*tasks)
        self.coordinator.async_rebuild_service.assert_awaited_once_with("gas")
        self.assertEqual(self.panel.rescans["gas"]["state"], "complete")
        self.panel.store.async_save.assert_awaited_once()

    async def test_incomplete_scan_is_reported_without_removing_history(self):
        self.panel.history = {"gas": {"2026-10-01": {"month": "2026-10", "amount": 100}}}
        self.coordinator.async_rebuild_service = AsyncMock(return_value={
            "bills_found": 1, "archive_pdfs": 1, "email_scan_complete": False, "scan_errors": 2,
        })
        await self.panel._async_rescan("gas")
        self.assertEqual(self.panel.rescans["gas"]["state"], "partial")
        self.assertEqual(self.panel.history["gas"]["2026-10-01"]["amount"], 100)

    def test_all_settings_and_rescan_websockets_require_admin(self):
        module = ast.parse((_ROOT / "panel.py").read_text())
        for name in ("websocket_panel_settings", "websocket_panel_save_settings", "websocket_panel_rescan"):
            node = next(item for item in module.body if getattr(item, "name", "") == name)
            self.assertIn("websocket_api.require_admin", [ast.unparse(decorator) for decorator in node.decorator_list])

    async def test_upgrade_recovery_runs_once_and_is_persisted(self):
        self.coordinator.async_rebuild_service = AsyncMock(return_value={
            "bills_found": 2, "archive_pdfs": 2, "email_scan_complete": True, "scan_errors": 0,
        })
        await self.panel.async_recover_archives()
        await self.panel.async_recover_archives()
        self.coordinator.async_rebuild_service.assert_awaited_once_with("gas")
        self.assertEqual(self.panel._stored_history()["archive_recovered"], ["gas"])

    async def test_incomplete_upgrade_recovery_remains_eligible_for_retry(self):
        self.coordinator.async_rebuild_service = AsyncMock(return_value={
            "bills_found": 0, "archive_pdfs": 2, "email_scan_complete": False, "scan_errors": 1,
        })
        await self.panel.async_recover_archives()
        self.assertEqual(self.panel.archive_recovered, set())
        self.assertEqual(self.panel.rescans["gas"]["state"], "partial")
