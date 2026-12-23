"""Embedded hot-water costs and sensors must form their own panel service."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from test_panel import panel_namespace
from test_cost_history import _MODULE as history_module


class HotWaterPanelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ns = panel_namespace()
        self.entry = SimpleNamespace(entry_id="entry", subentries={
            "gc": SimpleNamespace(title="Gastos comunes", data={
                "service_type": "common_expenses", "service_id": "common_expenses",
            }),
        })
        self.hass = SimpleNamespace(
            config=SimpleNamespace(path=lambda path: "/tmp/" + path),
            async_add_executor_job=AsyncMock(return_value={"common_expenses": [{"path": "/receipt.pdf"}]}),
        )
        self.data = {"attributes": {"emission_date": "2026-10-01", "gc_total": 150, "hot_water_amount": 30}}
        self.coordinator = SimpleNamespace(data={"services": {"gc": self.data}})
        self.panel = self.ns["ConciergePanel"](self.hass, self.entry, self.coordinator)
        self.entities = [
            SimpleNamespace(config_subentry_id="gc", entity_id="sensor.total_renamed", unique_id="entry_gc_gc_total", disabled_by=None),
            SimpleNamespace(config_subentry_id="gc", entity_id="sensor.renamed_water", unique_id="entry_gc_gc_hw_amount", disabled_by=None),
            SimpleNamespace(config_subentry_id="gc", entity_id="sensor.water_usage", unique_id="entry_gc_gc_hw_consumption", disabled_by="user"),
            SimpleNamespace(config_subentry_id="other", entity_id="sensor.other", unique_id="entry_other_gc_hw_amount", disabled_by=None),
        ]
        self.ns.update({
            "er": SimpleNamespace(async_get=Mock(), async_entries_for_config_entry=Mock(return_value=self.entities)),
            "list_documents": Mock(),
            "monthly_totals": history_module.monthly_totals,
        })

    async def test_full_receipt_total_and_renamed_entities_without_copying_receipt(self):
        self.panel._updated()
        services = (await self.panel.payload())["services"]
        self.assertEqual([service["service_type"] for service in services], ["common_expenses", "hot_water"])
        common, hot_water = services
        self.assertEqual(common["months"][-1]["amount"], 150)
        self.assertEqual(hot_water["months"][-1]["amount"], 30)
        self.assertEqual([entity["entity_id"] for entity in common["entities"]], ["sensor.total_renamed"])
        self.assertEqual(hot_water["entities"], [
            {"entity_id": "sensor.renamed_water", "disabled": False},
            {"entity_id": "sensor.water_usage", "disabled": True},
        ])
        self.assertEqual(hot_water["parent_id"], "gc")
        self.assertTrue(common["includes_hot_water"])
        self.assertEqual(len(common["documents"]), 1)
        self.assertEqual(hot_water["documents"], [])
        self.assertEqual(self.data["attributes"]["gc_total"], 150)

    async def test_no_hot_water_data_does_not_add_empty_service(self):
        self.data["attributes"].pop("hot_water_amount")
        self.panel._updated()
        services = (await self.panel.payload())["services"]
        self.assertEqual(len(services), 1)
        self.assertFalse(services[0]["includes_hot_water"])
        self.assertEqual(services[0]["months"][-1]["amount"], 150)
        self.assertEqual(len(services[0]["entities"]), 1)

    async def test_zero_charge_is_real_data_and_corrects_previous_charge(self):
        self.panel._updated()
        self.data["attributes"]["hot_water_amount"] = 0
        self.panel._updated()
        services = (await self.panel.payload())["services"]
        self.assertEqual(len(services), 2)
        self.assertEqual(services[0]["months"][-1]["amount"], 150)
        self.assertEqual(services[1]["months"][-1]["amount"], 0)
        self.assertEqual(len(self.panel.history["gc:hot_water"]), 1)

    async def test_historical_hot_water_remains_visible_after_partial_ocr(self):
        self.panel._updated()
        self.data["attributes"].pop("hot_water_amount")
        self.panel._updated()
        services = (await self.panel.payload())["services"]
        self.assertEqual(services[0]["months"][-1]["amount"], 150)
        self.assertEqual(services[1]["months"][-1]["amount"], 30)

    async def test_backfill_preserves_full_totals_and_hot_water_without_duplicate_polling(self):
        self.data["historical_bills"] = [
            {"attributes": {"emission_date": "2026-09-01", "gc_total": 100, "hot_water_amount": 20}},
            dict(self.data),
        ]
        self.panel._updated()
        self.panel._updated()
        services = (await self.panel.payload())["services"]
        self.assertEqual([month["amount"] for month in services[0]["months"][-2:]], [100, 150])
        self.assertEqual([month["amount"] for month in services[1]["months"][-2:]], [20, 30])
        self.assertEqual(self.panel.backfilled, {"gc"})

    async def test_upgrade_rebuilds_common_expenses_and_preserves_other_services(self):
        self.entry.subentries["gas"] = SimpleNamespace(data={"service_type": "gas"})
        self.panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "pdfs_per_service": 12,
            "bills": {"gc": {"old": {"amount": 150}}, "gas": {"keep": {}}},
            "backfilled": ["gc", "gas"],
        })
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history, {"gas": {"keep": {}}})
        self.assertEqual(self.panel.backfilled, {"gas"})
        stored = self.panel._stored_history()
        self.assertTrue(stored["common_expenses_split"])

    async def test_customer_change_discards_both_cost_histories(self):
        self.entry.subentries["gc"].data["customer_number"] = "00123"
        self.panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "pdfs_per_service": 12, "common_expenses_split": True,
            "bills": {"gc": {"old": {}}, "gc:hot_water": {"old": {}}},
            "backfilled": ["gc"], "customer_numbers": {"gc": "999"},
        })
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history, {})
        self.assertEqual(self.panel.backfilled, set())

    async def test_foreign_customer_cannot_add_either_cost_series(self):
        self.entry.subentries["gc"].data["customer_number"] = "00123"
        self.data["attributes"]["customer_number"] = "999"
        self.panel._updated()
        self.assertEqual(self.panel.history, {})
        self.assertEqual(len((await self.panel.payload())["services"]), 1)

    async def test_upgrade_restores_full_totals_once_without_rescanning(self):
        self.panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "pdfs_per_service": 12, "common_expenses_split": True,
            "bills": {
                "gc": {
                    "2026-10-01": {"month": "2026-10", "amount": 120},
                    "2026-10-15": {"month": "2026-10", "amount": 80},
                    "2026-09-01": {"month": "2026-09", "amount": 0},
                },
                "gc:hot_water": {
                    "2026-10-01": {"month": "2026-10", "amount": 30},
                    "2026-10-15": {"month": "2026-10", "amount": 20},
                    "2026-09-01": {"month": "2026-09", "amount": 0},
                },
            },
            "backfilled": ["gc"],
        })
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history["gc"]["2026-10-01"]["amount"], 150)
        self.assertEqual(self.panel.history["gc"]["2026-10-15"]["amount"], 100)
        self.assertEqual(self.panel.history["gc"]["2026-09-01"]["amount"], 0)
        self.assertEqual(self.panel.history["gc:hot_water"]["2026-10-01"]["amount"], 30)
        self.assertEqual(self.panel.backfilled, {"gc"})
        saved = self.panel._stored_history()
        self.assertTrue(saved["common_expenses_include_hot_water"])
        self.panel.store.async_load = AsyncMock(return_value=saved)
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history["gc"]["2026-10-01"]["amount"], 150)
        self.assertEqual(self.panel.history["gc"]["2026-10-15"]["amount"], 100)

    async def test_upgrade_never_adds_hot_water_from_another_bill_date(self):
        self.panel.store.async_load = AsyncMock(return_value={
            "window_months": 24, "pdfs_per_service": 12, "common_expenses_split": True,
            "bills": {
                "gc": {"2026-10-01": {"month": "2026-10", "amount": 150}},
                "gc:hot_water": {"2026-10-15": {"month": "2026-10", "amount": 30}},
            },
            "backfilled": ["gc"],
        })
        await self.panel.async_load_history()
        self.assertEqual(self.panel.history["gc"]["2026-10-01"]["amount"], 150)

    async def test_all_readable_common_expenses_months_recover_their_hot_water_breakdown(self):
        self.data["historical_bills"] = [
            {"attributes": {"emission_date": f"2026-{month:02}-01", "gc_total": 150,
                            "total_amount": 150, "subtotal": 100, "fixed_charge": 20}}
            for month in range(1, 11)
        ]
        self.panel._updated()
        self.assertEqual(len(self.panel.history["gc"]), 10)
        self.assertEqual(len(self.panel.history["gc:hot_water"]), 10)
        self.assertEqual(self.panel.history["gc"]["2026-03-01"]["amount"], 150)
        self.assertEqual(self.panel.history["gc:hot_water"]["2026-03-01"]["amount"], 30)
        self.assertEqual(self.panel.history["gc"]["2026-03-01"]["hot_water_amount"], 30)
        # The paired breakdown can be rebuilt from storage without another OCR pass.
        stored = self.panel._stored_history()
        stored["bills"].pop("gc:hot_water")
        self.panel.store.async_load = AsyncMock(return_value=stored)
        await self.panel.async_load_history()
        self.assertEqual(len(self.panel.history["gc:hot_water"]), 10)

    async def test_an_unreadable_breakdown_does_not_become_a_zero_bar(self):
        self.data["historical_bills"] = [{"attributes": {"emission_date": "2026-09-01", "gc_total": 150}}]
        self.panel._updated()
        self.assertIn("2026-09-01", self.panel.history["gc"])
        self.assertNotIn("2026-09-01", self.panel.history["gc:hot_water"])
