"""Concierge sidebar panel, native input_boolean and persistent bill history."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import voluptuous as vol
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

from .billing import parse_bill_date
from .const import (
    CONF_SERVICE_ID, CONF_SERVICE_NAME, CONF_SERVICE_TYPE, DOMAIN, PDF_FILES_PER_SERVICE,
    PDF_SUBDIR,
)
from .cost_history import HISTORY_MONTHS, monthly_totals, record_bill
from .panel_documents import DOCUMENTS_URL, PanelDocument, list_documents, read_document
from .service_detector import normalize_service_id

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

    async def async_load_history(self) -> None:
        """Read both the legacy flat history and the expanded history format."""
        stored = await self.store.async_load() or {}
        if stored.get("window_months") == HISTORY_MONTHS:
            self.history = stored.get("bills", {})
            if stored.get("pdfs_per_service") == PDF_FILES_PER_SERVICE:
                self.backfilled = set(stored.get("backfilled", []))
        else:
            self.history = stored

    def _stored_history(self) -> dict[str, Any]:
        """Save coverage separately so an empty scan is still remembered."""
        return {
            "window_months": HISTORY_MONTHS,
            "pdfs_per_service": PDF_FILES_PER_SERVICE,
            "bills": self.history,
            "backfilled": sorted(self.backfilled),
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

    @callback
    def _updated(self) -> None:
        """Record only valid bill amounts, including manual corrections."""
        if not self.active:
            return
        changed = False
        services = (self.coordinator.data or {}).get("services", {})
        # CI pins HA 2025.1; subentry types were introduced in later HA releases.
        for sub_id, sub in self.entry.subentries.items():  # type: ignore[attr-defined]
            data = services.get(sub_id, {})
            key = {"common_expenses": "gc_total", "hot_water": "hot_water_amount"}.get(
                sub.data.get(CONF_SERVICE_TYPE), "total_amount"
            )
            historical_bills = data.pop("historical_bills", None)
            if historical_bills is not None and sub_id not in self.backfilled:
                self.backfilled.add(sub_id)
                changed = True
            for bill in [*(historical_bills or []), data]:
                attrs = bill.get("attributes", {})
                issued = parse_bill_date(attrs.get("emission_date")) or parse_bill_date(bill.get("last_updated"))
                if issued:
                    changed |= record_bill(
                        self.history, sub_id, issued, attrs.get(key), dt_util.now().date()
                    )
        if changed:
            self.store.async_delay_save(self._stored_history, 2)

    async def _visibility_changed(self, event: Any) -> None:
        """Serialize rapid toggles using the current state."""
        await self.async_visibility()

    async def async_visibility(self) -> None:
        """Register or remove the panel according to the helper state."""
        async with self.lock:
            frontend.async_remove_panel(self.hass, PANEL_PATH)
            if self.active and self.hass.states.is_state(VISIBILITY_ENTITY, "on"):
                await panel_custom.async_register_panel(
                    self.hass,
                    frontend_url_path=PANEL_PATH,
                    webcomponent_name="concierge-panel",
                    sidebar_title="Concierge",
                    sidebar_icon="mdi:receipt-text",
                    module_url=f"{MODULE_URL}?v=2.1.2",
                )

    def _service_slugs(self) -> dict[str, str]:
        return {
            sub_id: normalize_service_id(sub.data.get(CONF_SERVICE_ID, sub_id))
            for sub_id, sub in self.entry.subentries.items()  # type: ignore[attr-defined]
        }

    async def payload(self) -> dict[str, Any]:
        """Use registry IDs so user-renamed entities keep appearing."""
        slugs = self._service_slugs()
        documents: dict[str, list[PanelDocument]] = await self.hass.async_add_executor_job(
            list_documents, self.pdf_dir, set(slugs.values())
        )
        registry = er.async_get(self.hass)
        entities = er.async_entries_for_config_entry(registry, self.entry.entry_id)
        today = dt_util.now().date()
        return {"services": [
            {
                "id": sub_id,
                "name": sub.data.get(CONF_SERVICE_NAME, sub.title),
                "service_type": sub.data.get(CONF_SERVICE_TYPE),
                "months": monthly_totals(self.history.get(sub_id, {}), today),
                "documents": documents.get(slugs.get(sub_id, ""), []),
                "entities": [
                    {"entity_id": entity.entity_id, "disabled": bool(entity.disabled_by)}
                    for entity in entities if entity.config_subentry_id == sub_id  # type: ignore[attr-defined]
                ],
            }
            for sub_id, sub in self.entry.subentries.items()  # type: ignore[attr-defined]
        ]}

    async def async_read_document(self, filename: str) -> bytes | None:
        """Read a cached document off the Home Assistant event loop."""
        return await self.hass.async_add_executor_job(
            read_document, self.pdf_dir, filename, set(self._service_slugs().values())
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
