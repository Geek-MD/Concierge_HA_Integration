"""Concierge sidebar panel, native input_boolean and persistent bill history."""
from __future__ import annotations

import asyncio
import math
import logging
from pathlib import Path
from typing import Any

from aiohttp import web

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import ToggleEntity
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .schema import vol
from .billing import (
    customer_document_slug, matches_customer_number, normalize_customer_number, parse_bill_date,
)
from .const import (
    CONF_ADDRESS, CONF_CUSTOMER_NUMBER, CONF_SERVICE_ID, CONF_SERVICE_NAME, CONF_SERVICE_TYPE, DOMAIN, PDF_FILES_PER_SERVICE,
    PDF_SUBDIR,
)
from .extraction_diagnostics import recover_hot_water_amount
from .cost_history import HISTORY_MONTHS, monthly_totals, record_bill
from .panel_documents import DOCUMENTS_URL, PanelDocument, list_documents, read_document
from .service_detector import normalize_service_id

_LOGGER = logging.getLogger(__name__)

PANEL_PATH = "concierge"
VISIBILITY_ENTITY = "input_boolean.concierge_show_panel"
MODULE_URL = "/concierge_panel/concierge-panel.js"


class PanelVisibility(ToggleEntity, RestoreEntity):
    """A real input_boolean served by the native input_boolean actions."""

    _attr_should_poll = False
    _attr_name = "Concierge: mostrar panel"
    _attr_icon = "mdi:view-dashboard"
    _attr_is_on = True

    def __init__(self) -> None:
        """Reserve a stable ID without creating a user-editable helper."""
        self.entity_id = VISIBILITY_ENTITY

    async def async_added_to_hass(self) -> None:
        """Restore the user's visibility choice across restarts and reloads."""
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None:
            self._attr_is_on = state.state == "on"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Show the sidebar panel."""
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Hide the sidebar panel."""
        self._attr_is_on = False
        self.async_write_ha_state()


class ConciergePanel:
    """Own entry-scoped history and subscriptions."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, coordinator: Any) -> None:
        """Initialize runtime state."""
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self.pdf_dir = Path(hass.config.path(PDF_SUBDIR))
        self.store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.cost_history")
        self.history: dict[str, dict[str, dict[str, Any]]] = {}
        self.backfilled: set[str] = set()
        self.lock = asyncio.Lock()
        self.active = True
        self.owns_helper = False
        self.archive_recovered: set[str] = set()
        self.rescans: dict[str, dict[str, Any]] = {}
        self.rebuild_lock = asyncio.Lock()

    async def async_load_history(self) -> None:
        """Read both the legacy flat history and the expanded history format."""
        stored = await self.store.async_load() or {}
        if stored.get("window_months") == HISTORY_MONTHS:
            self.history = stored.get("bills", {})
            if stored.get("pdfs_per_service") == PDF_FILES_PER_SERVICE:
                self.backfilled = set(stored.get("backfilled", []))
        else:
            self.history = stored
        if stored.get("archive_recovery_version") == 1:
            self.archive_recovered = set(stored.get("archive_recovered", []))
        # Totals from a previous account (or the unfiltered archive) cannot be trusted.
        saved_customers = stored.get("customer_numbers", {})
        for sub_id, sub in self.entry.subentries.items():  # type: ignore[attr-defined]
            current = normalize_customer_number(sub.data.get(CONF_CUSTOMER_NUMBER))
            account_changed = current != saved_customers.get(sub_id, "")
            needs_split = (
                sub.data.get(CONF_SERVICE_TYPE) == "common_expenses"
                and not stored.get("common_expenses_split")
            )
            if account_changed or needs_split:
                self.history.pop(sub_id, None)
                self.history.pop(self._hot_water_id(sub_id), None)
                self.backfilled.discard(sub_id)
                self.archive_recovered.discard(sub_id)
            elif (
                sub.data.get(CONF_SERVICE_TYPE) == "common_expenses"
                and not stored.get("common_expenses_include_hot_water")
            ):
                # v2.2.0 stored common expenses net of the matching hot-water
                # charge. Restore full receipt amounts without rescanning mail.
                hot_water_bills = self.history.get(self._hot_water_id(sub_id), {})
                for issued, bill in self.history.get(sub_id, {}).items():
                    hot_water = hot_water_bills.get(issued, {}).get("amount")
                    if self._valid_amount(bill.get("amount")) and self._valid_amount(hot_water):
                        bill["amount"] += hot_water
            if sub.data.get(CONF_SERVICE_TYPE) == "common_expenses":
                for issued, bill in self.history.get(sub_id, {}).items():
                    bill_date = parse_bill_date(issued)
                    if bill_date is not None:
                        record_bill(
                            self.history, self._hot_water_id(sub_id), bill_date,
                            bill.get("hot_water_amount"), dt_util.now().date(),
                        )

    def _stored_history(self) -> dict[str, Any]:
        """Save coverage separately so an empty scan is still remembered."""
        return {
            "window_months": HISTORY_MONTHS,
            "pdfs_per_service": PDF_FILES_PER_SERVICE,
            "archive_recovery_version": 1,
            "archive_recovered": sorted(self.archive_recovered),
            "common_expenses_split": True,
            "common_expenses_include_hot_water": True,
            "bills": self.history,
            "backfilled": sorted(self.backfilled),
            "customer_numbers": {
                sub_id: normalize_customer_number(sub.data.get(CONF_CUSTOMER_NUMBER))
                for sub_id, sub in self.entry.subentries.items()  # type: ignore[attr-defined]
                if normalize_customer_number(sub.data.get(CONF_CUSTOMER_NUMBER))
            },
        }

    async def async_setup(self) -> None:
        """Register assets once and bind panel lifecycle to the config entry."""
        # History is loaded before the coordinator's first refresh.
        # HTTP routes survive config-entry reloads.
        if not self.hass.data.get(f"{DOMAIN}_panel_static"):
            await self.hass.http.async_register_static_paths([
                StaticPathConfig(
                    MODULE_URL,
                    str(Path(__file__).parent / "frontend" / "concierge-panel.js"),
                    False,
                )
            ])
            websocket_api.async_register_command(self.hass, websocket_panel_data)
            websocket_api.async_register_command(self.hass, websocket_panel_settings)
            websocket_api.async_register_command(self.hass, websocket_panel_save_settings)
            websocket_api.async_register_command(self.hass, websocket_panel_rescan)
            self.hass.http.register_view(ConciergeDocumentView(self.hass))
            self.hass.data[f"{DOMAIN}_panel_static"] = True
        component = self.hass.data[DATA_INSTANCES]["input_boolean"]
        if component.get_entity(VISIBILITY_ENTITY) is None:
            await component.async_add_entities([PanelVisibility()])
            self.owns_helper = True
        self.entry.async_on_unload(async_track_state_change_event(
            self.hass, [VISIBILITY_ENTITY], self._visibility_changed
        ))
        self.entry.async_on_unload(self.coordinator.async_add_listener(self._updated))
        self._updated()
        await self.async_visibility()

    @staticmethod
    def _hot_water_id(sub_id: str) -> str:
        """Give the embedded service a stable ID scoped to its source account."""
        return f"{sub_id}:hot_water"

    def _is_hot_water_entity(self, entity: Any, sub_id: str) -> bool:
        """Use registry unique IDs so renaming a sensor never changes its group."""
        prefix = f"{self.entry.entry_id}_{sub_id}_gc_hw_"
        return entity.unique_id in {
            prefix + suffix
            for suffix in ("consumption", "cost_per_m3", "amount", "prev_reading", "curr_reading")
        }

    @staticmethod
    def _valid_amount(value: object) -> bool:
        """Keep missing, boolean and non-finite extraction results out of charts."""
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

    @callback
    def _updated(self) -> None:
        """Record only valid bill amounts, including manual corrections."""
        if not self.active:
            return
        changed = False
        services = (self.coordinator.data or {}).get("services", {})
        for sub_id, sub in self.entry.subentries.items():  # type: ignore[attr-defined]
            data = services.get(sub_id, {})
            key = {"common_expenses": "gc_total", "hot_water": "hot_water_amount"}.get(
                str(sub.data.get(CONF_SERVICE_TYPE) or ""), "total_amount"
            )
            historical_bills = data.pop("historical_bills", None)
            if historical_bills is not None and sub_id not in self.backfilled:
                self.backfilled.add(sub_id)
                changed = True
            for bill in [*(historical_bills or []), data]:
                attrs = bill.get("attributes", {})
                if not matches_customer_number(sub.data.get(CONF_CUSTOMER_NUMBER), attrs.get("customer_number")):
                    continue
                issued = parse_bill_date(attrs.get("emission_date")) or parse_bill_date(bill.get("last_updated"))
                if issued:
                    amount = attrs.get(key)
                    hot_water = None
                    if sub.data.get(CONF_SERVICE_TYPE) == "common_expenses":
                        hot_water = recover_hot_water_amount(attrs)
                        if hot_water is None:
                            hot_water = self.history.get(sub_id, {}).get(issued.isoformat(), {}).get("hot_water_amount")
                        if self._valid_amount(hot_water):
                            changed |= record_bill(
                                self.history, self._hot_water_id(sub_id), issued,
                                hot_water, dt_util.now().date(),
                            )
                    changed |= record_bill(
                        self.history, sub_id, issued, amount, dt_util.now().date()
                    )
                    recorded = self.history.get(sub_id, {}).get(issued.isoformat())
                    if recorded is not None and self._valid_amount(hot_water) and recorded.get("hot_water_amount") != hot_water:
                        recorded["hot_water_amount"] = hot_water
                        changed = True
        if changed:
            self.store.async_delay_save(self._stored_history, 2)

    async def _visibility_changed(self, event: Any) -> None:
        """Serialize rapid toggles using the current state."""
        await self.async_visibility()

    async def async_visibility(self) -> None:
        """Register or remove the panel according to the helper state."""
        async with self.lock:
            # DATA_PANELS also exists in HA 2025.1, which CI still uses.
            registered = PANEL_PATH in self.hass.data.get(frontend.DATA_PANELS, {})
            visible = self.active and self.hass.states.is_state(VISIBILITY_ENTITY, "on")
            if not visible:
                if registered:
                    frontend.async_remove_panel(self.hass, PANEL_PATH)
                return
            if not registered:
                await panel_custom.async_register_panel(
                    self.hass,
                    frontend_url_path=PANEL_PATH,
                    webcomponent_name="concierge-panel",
                    sidebar_title="Concierge",
                    sidebar_icon="mdi:receipt-text",
                    module_url=f"{MODULE_URL}?v=2.3.2",
                )

    def _service_slugs(self) -> dict[str, str]:
        return {
            sub_id: customer_document_slug(
                normalize_service_id(sub.data.get(CONF_SERVICE_ID, sub_id)),
                sub.data.get(CONF_CUSTOMER_NUMBER),
            )
            for sub_id, sub in self.entry.subentries.items()  # type: ignore[attr-defined]
        }

    def _legacy_accounts(self) -> dict[str, tuple[str, str]]:
        """Route only verified legacy documents to the configured customer."""
        return {
            normalize_service_id(sub.data.get(CONF_SERVICE_ID, sub_id)): (
                customer_document_slug(normalize_service_id(sub.data.get(CONF_SERVICE_ID, sub_id)), number),
                number,
            )
            for sub_id, sub in self.entry.subentries.items()  # type: ignore[attr-defined]
            if (number := sub.data.get(CONF_CUSTOMER_NUMBER, ""))
        }

    async def payload(self) -> dict[str, Any]:
        """Use registry IDs so user-renamed entities keep appearing."""
        slugs = self._service_slugs()
        documents: dict[str, list[PanelDocument]] = await self.hass.async_add_executor_job(
            list_documents, self.pdf_dir, set(slugs.values()), self._legacy_accounts()
        )
        registry = er.async_get(self.hass)
        entities = er.async_entries_for_config_entry(registry, self.entry.entry_id)
        today = dt_util.now().date()
        services: list[dict[str, Any]] = []
        current_services = (self.coordinator.data or {}).get("services", {})
        for sub_id, sub in self.entry.subentries.items():  # type: ignore[attr-defined]
            common_expenses = sub.data.get(CONF_SERVICE_TYPE) == "common_expenses"
            hot_water_id = self._hot_water_id(sub_id)
            hot_water_history = self.history.get(hot_water_id, {})
            current_attrs = current_services.get(sub_id, {}).get("attributes", {})
            has_hot_water = common_expenses and (
                bool(hot_water_history)
                or (
                    matches_customer_number(
                        sub.data.get(CONF_CUSTOMER_NUMBER), current_attrs.get("customer_number")
                    )
                    and any(
                        self._valid_amount(current_attrs.get(key))
                        for key in (
                            "hot_water_amount", "hot_water_consumption", "hot_water_cost_per_m3",
                            "hot_water_reading_prev", "hot_water_reading_curr",
                        )
                    )
                )
            )
            service_entities = [
                entity for entity in entities
                if entity.config_subentry_id == sub_id  # type: ignore[attr-defined]
            ]
            main_entities = []
            hot_water_entities = []
            for entity in service_entities:
                item = {"entity_id": entity.entity_id, "disabled": bool(entity.disabled_by)}
                if common_expenses and self._is_hot_water_entity(entity, sub_id):
                    hot_water_entities.append(item)
                else:
                    main_entities.append(item)
            services.append({
                "id": sub_id,
                "name": sub.data.get(CONF_SERVICE_NAME, sub.title),
                "service_type": sub.data.get(CONF_SERVICE_TYPE),
                "months": monthly_totals(self.history.get(sub_id, {}), today),
                "documents": documents.get(slugs.get(sub_id, ""), []),
                "entities": main_entities,
                "includes_hot_water": bool(has_hot_water),
            })
            if has_hot_water:
                services.append({
                    "id": hot_water_id,
                    "parent_id": sub_id,
                    "name": "Hot Water",
                    "service_type": "hot_water",
                    "months": monthly_totals(hot_water_history, today),
                    # The shared receipt stays under its source service.
                    "documents": [],
                    "entities": hot_water_entities,
                })
        return {"services": services, "rescans": self.rescans}

    def settings_payload(self) -> dict[str, Any]:
        """Expose editable household settings without email credentials."""
        current = (self.coordinator.data or {}).get("services", {})
        return {
            "address": self.entry.options.get(CONF_ADDRESS, self.entry.data.get(CONF_ADDRESS, "")),
            "services": [
                {
                    "id": sub_id,
                    "name": sub.data.get(CONF_SERVICE_NAME, sub.title),
                    "service_type": sub.data.get(CONF_SERVICE_TYPE),
                    "customer_number": sub.data.get(CONF_CUSTOMER_NUMBER, ""),
                    "detected_customer_number": current.get(sub_id, {}).get("attributes", {}).get("customer_number"),
                }
                for sub_id, sub in self.entry.subentries.items()  # type: ignore[attr-defined]
            ],
        }

    def save_settings(self, changes: dict[str, Any]) -> None:
        """Persist validated changes via HA's config-entry/subentry APIs."""
        if any(job["state"] in ("queued", "running") for job in self.rescans.values()):
            raise ValueError("Wait for the running rescan before changing settings")
        if "address" in changes:
            if "subentry_id" in changes or "customer_number" in changes:
                raise ValueError("Save address and service settings separately")
            self.hass.config_entries.async_update_entry(
                self.entry, options={**self.entry.options, CONF_ADDRESS: changes["address"].strip()},
            )
            return
        sub_id = changes.get("subentry_id")
        if not isinstance(sub_id, str):
            raise ValueError("Unknown service or missing customer number")
        sub = self.entry.subentries.get(sub_id)  # type: ignore[attr-defined]
        if sub is None or "customer_number" not in changes:
            raise ValueError("Unknown service or missing customer number")
        self.hass.config_entries.async_update_subentry(  # type: ignore[attr-defined]
            self.entry, sub,
            data={**sub.data, CONF_CUSTOMER_NUMBER: changes["customer_number"].strip()},
        )

    def start_rescan(self, sub_id: str) -> None:
        """Queue exactly one recovery job for the selected source service."""
        if sub_id not in self.entry.subentries:  # type: ignore[attr-defined]
            raise ValueError("Unknown service")
        if self.rescans.get(sub_id, {}).get("state") in ("queued", "running"):
            raise ValueError("This service already has a rescan in progress")
        self.rescans[sub_id] = {"state": "queued"}
        self.entry.async_create_background_task(
            self.hass, self._async_rescan(sub_id),
            name=f"{DOMAIN} rebuild {sub_id}",
        )

    async def async_recover_archives(self) -> None:
        """Run the upgrade recovery once per source, before routine archive pruning."""
        for sub_id in self.entry.subentries:  # type: ignore[attr-defined]
            if not self.active:
                return
            if sub_id in self.archive_recovered or self.rescans.get(sub_id, {}).get("state") in ("queued", "running"):
                continue
            self.rescans[sub_id] = {"state": "queued"}
            await self._async_rescan(sub_id)

    async def _async_rescan(self, sub_id: str) -> None:
        """Publish status while rebuilding without blocking the WebSocket request."""
        async with self.rebuild_lock:
            if not self.active:
                return
            self.rescans[sub_id] = {"state": "running"}
            try:
                summary = await self.coordinator.async_rebuild_service(sub_id)
                if self.entry.subentries[sub_id].data.get(CONF_SERVICE_TYPE) == "common_expenses":  # type: ignore[attr-defined]
                    water = self.history.get(self._hot_water_id(sub_id), {})
                    if water:
                        summary["missing_hot_water"] = len(set(self.history.get(sub_id, {})) - set(water))
                state = "complete"
                if not summary["email_scan_complete"] or summary["scan_errors"] or summary.get("missing_hot_water"):
                    state = "partial"
                elif not summary["bills_found"]:
                    state = "empty"
                self.rescans[sub_id] = {"state": state, **summary}
                if state in ("complete", "empty"):
                    self.archive_recovered.add(sub_id)
                await self.store.async_save(self._stored_history())
            except asyncio.CancelledError:
                self.rescans[sub_id] = {"state": "cancelled"}
                raise
            except Exception:
                _LOGGER.exception("Could not rebuild service %s", sub_id)
                self.rescans[sub_id] = {"state": "failed"}

    async def async_read_document(self, filename: str) -> bytes | None:
        """Read a cached document off the Home Assistant event loop."""
        return await self.hass.async_add_executor_job(
            read_document, self.pdf_dir, filename, set(self._service_slugs().values()), self._legacy_accounts()
        )

    async def async_unload(self) -> None:
        """Flush history and remove owned UI resources."""
        self.active = False
        await self.async_visibility()
        await self.store.async_save(self._stored_history())
        if self.owns_helper:
            await self.hass.data[DATA_INSTANCES]["input_boolean"].async_remove_entity(
                VISIBILITY_ENTITY
            )


def _active_panel(hass: HomeAssistant) -> ConciergePanel | None:
    for data in hass.data.get(DOMAIN, {}).values():
        panel = data.get("panel")
        if isinstance(panel, ConciergePanel) and panel.active:
            return panel
    return None


class ConciergeDocumentView(HomeAssistantView):
    """Serve PDFs only through Home Assistant's authenticated HTTP layer."""

    url = f"{DOCUMENTS_URL}/{{filename}}"
    name = f"api:{DOMAIN}:document"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, filename: str) -> web.Response:
        """Display a cached PDF inline in a browser tab."""
        panel = _active_panel(self.hass)
        document = await panel.async_read_document(filename) if panel else None
        if document is None:
            raise web.HTTPNotFound
        return web.Response(
            body=document,
            content_type="application/pdf",
            headers={
                "Content-Disposition": "inline",
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/panel_data"})
@websocket_api.async_response
async def websocket_panel_data(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return panel data over the authenticated Home Assistant connection."""
    if panel := _active_panel(hass):
        connection.send_result(msg["id"], await panel.payload())
    else:
        connection.send_error(msg["id"], "not_loaded", "Concierge is not loaded")


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/panel_settings"})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_panel_settings(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return household configuration to administrators only."""
    if panel := _active_panel(hass):
        connection.send_result(msg["id"], panel.settings_payload())
    else:
        connection.send_error(msg["id"], "not_loaded", "Concierge is not loaded")


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel_save_settings",
    vol.Optional("address"): vol.All(str, vol.Length(max=500)),
    vol.Optional("subentry_id"): str,
    vol.Optional("customer_number"): vol.All(str, vol.Length(max=100)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_panel_save_settings(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save one household address or one service's customer filter."""
    if panel := _active_panel(hass):
        try:
            panel.save_settings(msg)
        except ValueError as err:
            connection.send_error(msg["id"], "invalid_settings", str(err))
        else:
            connection.send_result(msg["id"], {"saved": True})
    else:
        connection.send_error(msg["id"], "not_loaded", "Concierge is not loaded")


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel_rescan",
    vol.Required("subentry_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_panel_rescan(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Start a service-specific rebuild and immediately return its queued status."""
    if panel := _active_panel(hass):
        try:
            panel.start_rescan(msg["subentry_id"])
        except ValueError as err:
            connection.send_error(msg["id"], "invalid_service", str(err))
        else:
            connection.send_result(msg["id"], {"state": "queued"})
    else:
        connection.send_error(msg["id"], "not_loaded", "Concierge is not loaded")
