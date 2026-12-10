"""The Concierge Services integration."""
from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    CONF_EMAIL,
    CONF_IMAP_PORT,
    CONF_IMAP_SERVER,
    CONF_PASSWORD,
    CONF_SERVICE_ID,
    CONF_SERVICE_TYPE,
    DOMAIN,
    SERVICE_TYPE_COMMON_EXPENSES,
    SERVICE_TYPE_UNKNOWN,
    SERVICE_TYPE_WATER,
)
from .panel import ConciergePanel
from .sensor import ConciergeServicesCoordinator, attr_key_from_uid_suffix
from .service_detector import detect_services_from_imap, normalize_service_id
from .task_logbook import async_log_task

_LOGGER = logging.getLogger(__name__)

# List of platforms to support
PLATFORMS: list[str] = ["sensor", "binary_sensor", "button"]

# HA service name for the force-refresh action
SERVICE_FORCE_REFRESH = "force_refresh"

# HA service name for the value-override action
SERVICE_SET_VALUE = "set_value"

# HA service name for the derived-attribute recomputation action
SERVICE_RECALCULATE = "recalculate"

# Field name passed in the service call data
_ATTR_DEVICE_ID = "device_id"
_ATTR_ENTITY_ID = "entity_id"
_ATTR_ATTRIBUTE = "attribute"
_ATTR_VALUE = "value"

_SERVICE_FORCE_REFRESH_SCHEMA = vol.Schema(
    {vol.Required(_ATTR_DEVICE_ID): cv.string}
)

_SERVICE_RECALCULATE_SCHEMA = vol.Schema(
    {vol.Required(_ATTR_DEVICE_ID): cv.string}
)

_SERVICE_SET_VALUE_SCHEMA = vol.Schema(
    {
        # entity_id is passed via the HA target mechanism and merged into data
        vol.Optional(_ATTR_ENTITY_ID): vol.Any(cv.string, [cv.string]),
        vol.Optional(_ATTR_ATTRIBUTE): cv.string,
        vol.Required(_ATTR_VALUE): vol.Any(vol.Coerce(float), str),
    },
    extra=vol.REMOVE_EXTRA,
)

# How often to re-scan the inbox for new services
_DISCOVERY_INTERVAL = timedelta(hours=1)

# Key used inside hass.data[DOMAIN][entry_id] to track queued discoveries
_PENDING_DISCOVERIES_KEY = "pending_discoveries"


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate older config entries to the current version.

    Version history:
    - 1.1 (≤ v0.4.x): entities registered without config_subentry_id; hub device
      associated with the main config entry.
    - 1.2 (≥ v0.5.x): service entities carry config_subentry_id; hub device removed.
    - 1.3 (≥ v0.7.0): single service sensor split into binary_sensor + 4 sensors;
      old sensor.concierge_services_* entities removed from entity registry.
    - 1.4 (≥ v0.9.1): redundant total_amount sensor removed from common_expenses
      devices (duplicated the gc_total billing-breakdown sensor).
    - 1.5 (≥ v0.9.7): service IDs renamed from Spanish to English generic names
      (e.g. gastos_comunes → common_expenses, agua → water); entity registry entries
      are renamed to match the new English entity IDs.
    - 1.6 (≥ v1.2.8): redundant combined water_consumption sensor removed; replaced
      by individual water_non_peak_charge and water_peak_charge sensors.
    """
    _LOGGER.info(
        "Migrating Concierge Services config entry from version %s.%s",
        entry.version,
        entry.minor_version,
    )

    if entry.version == 1 and entry.minor_version < 2:
        _migrate_1_1_to_1_2(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=2)  # type: ignore[call-arg]
        _LOGGER.info("Concierge Services migration to version 1.2 completed")

    if entry.version == 1 and entry.minor_version < 3:
        _migrate_1_2_to_1_3(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=3)  # type: ignore[call-arg]
        _LOGGER.info("Concierge Services migration to version 1.3 completed")

    if entry.version == 1 and entry.minor_version < 4:
        _migrate_1_3_to_1_4(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=4)  # type: ignore[call-arg]
        _LOGGER.info("Concierge Services migration to version 1.4 completed")

    if entry.version == 1 and entry.minor_version < 5:
        _migrate_1_4_to_1_5(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=5)  # type: ignore[call-arg]
        _LOGGER.info("Concierge Services migration to version 1.5 completed")

    if entry.version == 1 and entry.minor_version < 6:
        _migrate_1_5_to_1_6(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=6)  # type: ignore[call-arg]
        _LOGGER.info("Concierge Services migration to version 1.6 completed")

    return True


@callback
def _migrate_1_1_to_1_2(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Migrate entity/device registry from v1.1 (≤ v0.4.x) to v1.2 (≥ v0.5.x).

    - Assigns config_subentry_id to service entities so they appear under
      their respective subentry in the HA device registry.
    - Updates service device associations from the main config entry to their
      own subentry (fixes "Devices that don't belong to a sub-entry").
    - Removes the legacy hub device that was tied to the main config entry.
    """
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    # Build mapping: unique_id → subentry_id for all known subentries.
    # config_entry.subentries requires HA ≥ 2025.2 (subentry API).
    subentry_id_map: dict[str, str] = {}
    subentries = entry.subentries  # type: ignore[attr-defined]
    for sub_id in subentries:
        subentry_id_map[f"{entry.entry_id}_{sub_id}"] = sub_id

    # 1. Migrate entity registry: assign config_subentry_id to service entities
    for entity_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity_entry.config_subentry_id is not None:  # type: ignore[attr-defined]
            continue  # Already migrated
        sub_id = subentry_id_map.get(entity_entry.unique_id)
        if sub_id:
            ent_reg.async_update_entity(  # type: ignore[call-arg]
                entity_entry.entity_id,
                config_subentry_id=sub_id,
            )
            _LOGGER.debug(
                "Migrated entity %s → subentry %s",
                entity_entry.entity_id,
                sub_id,
            )

    # 2. Remove legacy hub device (identifiers tied to main config entry)
    hub_device = dev_reg.async_get_device(  # type: ignore[call-arg]
        identifiers={(DOMAIN, entry.entry_id)}
    )
    if hub_device is not None:
        dev_reg.async_remove_device(hub_device.id)
        _LOGGER.debug("Removed legacy hub device %s", hub_device.id)

    # 3. Migrate service devices: move from main-entry association to subentry
    for sub_id in subentries:
        device = dev_reg.async_get_device(  # type: ignore[call-arg]
            identifiers={(DOMAIN, f"{entry.entry_id}_{sub_id}")}
        )
        if device is None:
            continue
        # Only migrate devices still associated with the main entry (None subentry)
        current_subentries: set[str | None] = (
            device.config_entries_subentries.get(entry.entry_id, set())  # type: ignore[attr-defined]
        )
        if None not in current_subentries:
            continue  # Already correctly associated with the subentry
        # Add the proper subentry association first…
        dev_reg.async_update_device(  # type: ignore[call-arg]
            device.id,
            add_config_entry_id=entry.entry_id,
            add_config_subentry_id=sub_id,
        )
        # …then remove the stale main-entry (None) association
        dev_reg.async_update_device(  # type: ignore[call-arg]
            device.id,
            remove_config_entry_id=entry.entry_id,
            remove_config_subentry_id=None,
        )
        _LOGGER.debug(
            "Migrated device for subentry %s to subentry association", sub_id
        )


@callback
def _migrate_1_2_to_1_3(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Migrate entity registry from v1.2 (≤ v0.6.x) to v1.3 (≥ v0.7.0).

    Removes the old single-sensor entities (unique_id = entry_id + "_" + subentry_id)
    that have been replaced by binary_sensor + 4 dedicated sensors.
    """
    ent_reg = er.async_get(hass)
    subentries = entry.subentries  # type: ignore[attr-defined]

    old_unique_ids: set[str] = {
        f"{entry.entry_id}_{sub_id}" for sub_id in subentries
    }

    for entity_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity_entry.unique_id in old_unique_ids:
            ent_reg.async_remove(entity_entry.entity_id)
            _LOGGER.debug(
                "Removed legacy service sensor entity %s (unique_id: %s)",
                entity_entry.entity_id,
                entity_entry.unique_id,
            )


@callback
def _migrate_1_3_to_1_4(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Migrate entity registry from v1.3 (≤ v0.9.0) to v1.4 (≥ v0.9.1).

    Removes the redundant ``total_amount`` sensor for common_expenses subentries.
    That sensor read ``gc_total`` — identical to the ``total`` billing-breakdown
    sensor — so the two were duplicates.  Only the breakdown sensor is kept.
    """
    ent_reg = er.async_get(hass)
    subentries = entry.subentries  # type: ignore[attr-defined]

    for sub_id, subentry in subentries.items():
        if subentry.data.get(CONF_SERVICE_TYPE) != SERVICE_TYPE_COMMON_EXPENSES:
            continue
        old_unique_id = f"{entry.entry_id}_{sub_id}_total_amount"
        entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, old_unique_id)
        if entity_id is not None:
            ent_reg.async_remove(entity_id)
            _LOGGER.debug(
                "Removed duplicate total_amount sensor for common_expenses "
                "subentry %s (entity: %s)",
                sub_id,
                entity_id,
            )


# Mapping of Spanish/legacy service IDs → canonical English service IDs.
# Must stay in sync with service_detector._LEGACY_SERVICE_IDS.
_SERVICE_ID_RENAMES: dict[str, str] = {
    "aguas_andinas": "water",
    "agua_caliente": "hot_water",
    "agua": "water",
    "electricidad": "electricity",
    "telecomunicaciones": "telecom",
    "internet_tv": "telecom",
    "gastos_comunes": "common_expenses",
}


@callback
def _migrate_1_4_to_1_5(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Migrate entity registry from v1.4 (≤ v0.9.6) to v1.5 (≥ v0.9.7).

    Service IDs (and therefore entity IDs) are renamed from Spanish/legacy
    slugs to canonical English generic names:

    - ``agua`` / ``aguas_andinas``  → ``water``
    - ``agua_caliente``             → ``hot_water``
    - ``electricidad``              → ``electricity``
    - ``telecomunicaciones``        → ``telecom``
    - ``internet_tv``               → ``telecom``
    - ``gastos_comunes``            → ``common_expenses``

    Each affected entity registry entry is renamed so that automations and
    history referencing the old entity_id continue to work transparently.
    """
    ent_reg = er.async_get(hass)

    for entity_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        old_entity_id = entity_entry.entity_id
        new_entity_id = old_entity_id
        for old_slug, new_slug in _SERVICE_ID_RENAMES.items():
            segment = f"concierge_{old_slug}_"
            if segment in old_entity_id:
                new_entity_id = old_entity_id.replace(segment, f"concierge_{new_slug}_", 1)
                break
        if new_entity_id != old_entity_id:
            # Skip if the target entity_id is already occupied to avoid conflicts.
            if ent_reg.async_get(new_entity_id) is not None:
                _LOGGER.warning(
                    "Cannot rename entity %s → %s: target already exists; skipping",
                    old_entity_id,
                    new_entity_id,
                )
                continue
            ent_reg.async_update_entity(old_entity_id, new_entity_id=new_entity_id)
            _LOGGER.debug(
                "Renamed entity %s → %s (service ID language migration)",
                old_entity_id,
                new_entity_id,
            )


@callback
def _migrate_1_5_to_1_6(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Migrate entity registry from v1.5 (≤ v1.2.7) to v1.6 (≥ v1.2.8).

    Two redundant water sensors are removed:

    - ``water_consumption_charge``: the combined potable-water charge ($) that
      duplicated the sum of the new ``water_non_peak_charge`` +
      ``water_peak_charge`` sensors.
    - ``water_cost_per_unit``: the combined cost-per-m³ that duplicated the
      more granular ``water_cost_per_unit_non_peak`` and
      ``water_cost_per_unit_peak`` sensors.
    """
    ent_reg = er.async_get(hass)
    subentries = entry.subentries  # type: ignore[attr-defined]

    obsolete_suffixes = ("water_consumption_charge", "water_cost_per_unit")
    for sub_id, subentry in subentries.items():
        if subentry.data.get(CONF_SERVICE_TYPE) != SERVICE_TYPE_WATER:
            continue
        for suffix in obsolete_suffixes:
            old_unique_id = f"{entry.entry_id}_{sub_id}_{suffix}"
            entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, old_unique_id)
            if entity_id is not None:
                ent_reg.async_remove(entity_id)
                _LOGGER.debug(
                    "Removed obsolete water sensor %s (unique_id: %s)",
                    entity_id,
                    old_unique_id,
                )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Concierge Services from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN].setdefault(entry.entry_id, {})
    hass.data[DOMAIN][entry.entry_id][_PENDING_DISCOVERIES_KEY] = set()

    # Effective config merges original data with any options overrides
    effective_cfg = {**entry.data, **entry.options}

    # Initialise the shared coordinator here so that both the sensor and
    # binary_sensor platforms can access it from hass.data without a race.
    coordinator = ConciergeServicesCoordinator(hass, entry, effective_cfg)
    panel = ConciergePanel(hass, entry, coordinator)
    await panel.async_load_history()
    coordinator.collect_bill_history = set(entry.subentries) - panel.backfilled  # type: ignore[attr-defined]
    restored = await coordinator.async_restore_data()
    hass.data[DOMAIN][entry.entry_id]["coordinator"] = coordinator

    # Forward the setup to sensor, binary_sensor, and button platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    hass.data[DOMAIN][entry.entry_id]["panel"] = panel
    await panel.async_setup()

    # Reload the entry whenever it is updated (options changed, subentries
    # added/removed) so that sensors are recreated with the latest config.
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    # Register the force_refresh service.  The service is tied to this config
    # entry so it is automatically removed when the entry is unloaded.
    _async_register_force_refresh_service(hass, entry)

    # Register the recalculate (derived-attribute recomputation) service.
    _async_register_recalculate_service(hass, entry)

    # Register the set_value manual-override service.
    _async_register_set_value_service(hass, entry)

    async def _initial_mail_work() -> None:
        """Refresh bills and discover services without blocking startup."""
        if not restored or coordinator.collect_bill_history:
            await coordinator.async_request_refresh()
        await _async_discover_services(hass, entry)

    # A history scan can download and parse many PDFs. Start it only after
    # the entities and panel are registered, outside HA's bootstrap tasks.
    entry.async_create_background_task(
        hass,
        _initial_mail_work(),
        name=f"{DOMAIN} initial inbox scan {entry.entry_id}",
    )

    # Schedule periodic re-scans so newly-received bills are noticed.
    @callback
    def _schedule_discovery(_now: object) -> None:
        """Create a discovery task on each interval tick."""
        entry.async_create_background_task(
            hass,
            _async_discover_services(hass, entry),
            name=f"{DOMAIN} periodic discovery {entry.entry_id}",
        )

    entry.async_on_unload(
        async_track_time_interval(hass, _schedule_discovery, _DISCOVERY_INTERVAL)
    )

    _LOGGER.info(
        "Concierge Services integration loaded for %s",
        entry.data.get("email"),
    )
    async_log_task(
        hass,
        f"Integración iniciada para {entry.data.get('email')}",
    )

    return True


@callback
def _async_register_force_refresh_service(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Register the ``force_refresh`` service and schedule its removal on unload.

    The service is registered only once (guarded by ``has_service``). Because
    ``single_config_entry: true`` is set in the manifest, ``async_setup_entry``
    is called at most once per HA session, so this guard is a safety net for
    potential future changes.
    """
    if hass.services.has_service(DOMAIN, SERVICE_FORCE_REFRESH):
        return

    async def _handle_force_refresh(service_call: ServiceCall) -> None:
        """Force an immediate email scan and PDF analysis for a service device.

        The caller must pass ``device_id`` — the HA device registry ID of a
        Concierge service device.  The handler locates the matching subentry,
        asks the coordinator to refresh only that service, and returns once
        the refresh is complete (or has failed with a warning).
        """
        device_id: str = service_call.data[_ATTR_DEVICE_ID]
        dev_reg = dr.async_get(hass)

        for entry_id, entry_data in hass.data.get(DOMAIN, {}).items():
            coordinator: ConciergeServicesCoordinator | None = entry_data.get(
                "coordinator"
            )
            if coordinator is None:
                continue
            config_entry = hass.config_entries.async_get_entry(entry_id)
            if config_entry is None:
                continue
            for sub_id in config_entry.subentries:  # type: ignore[attr-defined]
                sub_device = dev_reg.async_get_device(
                    identifiers={(DOMAIN, f"{entry_id}_{sub_id}")}
                )
                if sub_device is not None and sub_device.id == device_id:
                    _LOGGER.info(
                        "Concierge Services: force refresh requested for "
                        "device %s (subentry %s)",
                        device_id,
                        sub_id,
                    )
                    await coordinator.async_refresh_service(sub_id)
                    return

        raise HomeAssistantError(
            f"Device '{device_id}' is not a Concierge HA Integration service device."
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_FORCE_REFRESH,
        _handle_force_refresh,
        schema=_SERVICE_FORCE_REFRESH_SCHEMA,
    )
    entry.async_on_unload(
        lambda: hass.services.async_remove(DOMAIN, SERVICE_FORCE_REFRESH)
    )


@callback
def _async_register_recalculate_service(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Register the ``recalculate`` service and schedule its removal on unload.

    The service recomputes all formula-derived attributes (e.g.
    ``gc_total = subtotal_departamento + cargo_fijo``) for a Concierge service
    device **without** triggering a new IMAP scan or PDF download.  It is
    equivalent to pressing the per-device *Recalculate* button.

    The service is registered only once (guarded by ``has_service``).
    """
    if hass.services.has_service(DOMAIN, SERVICE_RECALCULATE):
        return

    async def _handle_recalculate(service_call: ServiceCall) -> None:
        """Recompute derived attributes for a Concierge service device.

        The caller must pass ``device_id`` — the HA device registry ID of a
        Concierge service device.  The handler locates the matching subentry
        and asks the coordinator to recompute the derived attributes for that
        service only.
        """
        device_id: str = service_call.data[_ATTR_DEVICE_ID]
        dev_reg = dr.async_get(hass)

        for entry_id, entry_data in hass.data.get(DOMAIN, {}).items():
            coordinator: ConciergeServicesCoordinator | None = entry_data.get(
                "coordinator"
            )
            if coordinator is None:
                continue
            config_entry = hass.config_entries.async_get_entry(entry_id)
            if config_entry is None:
                continue
            for sub_id in config_entry.subentries:  # type: ignore[attr-defined]
                sub_device = dev_reg.async_get_device(
                    identifiers={(DOMAIN, f"{entry_id}_{sub_id}")}
                )
                if sub_device is not None and sub_device.id == device_id:
                    _LOGGER.info(
                        "Concierge Services: recalculate requested for "
                        "device %s (subentry %s)",
                        device_id,
                        sub_id,
                    )
                    async_log_task(
                        hass,
                        (
                            "recalculate solicitado para "
                            f"dispositivo {device_id} (subentry {sub_id})"
                        ),
                    )
                    await coordinator.async_recompute_derived(sub_id)
                    async_log_task(
                        hass,
                        (
                            "recalculate completado para "
                            f"dispositivo {device_id} (subentry {sub_id})"
                        ),
                    )
                    return

        raise HomeAssistantError(
            f"Device '{device_id}' is not a Concierge HA Integration service device."
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_RECALCULATE,
        _handle_recalculate,
        schema=_SERVICE_RECALCULATE_SCHEMA,
    )
    entry.async_on_unload(
        lambda: hass.services.async_remove(DOMAIN, SERVICE_RECALCULATE)
    )


@callback
def _async_register_set_value_service(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Register the ``set_value`` service for in-memory attribute overrides.

    The service is registered only once (guarded by ``has_service``).  It
    overwrites the in-memory value of a named attribute for a specific service
    entity and immediately propagates the change to all related sensors without
    waiting for the next polling cycle.  The override is not persisted — it is
    lost when HA restarts or when a force-refresh scan replaces the coordinator
    data.
    """
    if hass.services.has_service(DOMAIN, SERVICE_SET_VALUE):
        return

    async def _handle_set_value(service_call: ServiceCall) -> None:
        """Overwrite an attribute value for a Concierge service entity in memory.

        Parameters
        ----------
        entity_id : str | list[str]
            HA entity registry ID of any entity belonging to the target
            Concierge service subentry.  Provided via the HA service target
            mechanism, which merges it into ``service_call.data`` under the
            key ``entity_id``.  May be a single string or a one-element list.
        attribute : str | None
            Internal attribute key to override (e.g. ``fixed_charge``,
            ``gastos_comunes_amount``).  When omitted the key is inferred
            from the entity's unique_id suffix so the caller does not need to
            know the internal name.
        value : float | str
            The new value.  Integers are stored as-is; floats that are
            whole numbers (e.g. ``9638.0``) are coerced to ``int`` to match
            the type expected by the sensor.
        """
        # HA merges target entity_id into service_call.data.
        entity_id_raw = service_call.data.get(_ATTR_ENTITY_ID)
        if not entity_id_raw:
            raise HomeAssistantError(
                "No entity_id provided. Select a Concierge HA Integration entity as the target."
            )
        if isinstance(entity_id_raw, list):
            if len(entity_id_raw) != 1:
                raise HomeAssistantError(
                    "The set_value service only supports one entity at a time. "
                    f"Please select exactly one entity (got {len(entity_id_raw)})."
                )
            entity_id: str = entity_id_raw[0]
        else:
            entity_id = entity_id_raw
        attribute: str | None = service_call.data.get(_ATTR_ATTRIBUTE)
        raw_value = service_call.data[_ATTR_VALUE]

        # Coerce whole-number floats to int so sensors receive the expected type.
        if isinstance(raw_value, float) and raw_value.is_integer():
            value: Any = int(raw_value)
        else:
            value = raw_value

        ent_reg = er.async_get(hass)
        entity_entry = ent_reg.async_get(entity_id)

        if entity_entry is None or entity_entry.platform != DOMAIN:
            raise HomeAssistantError(
                f"Entity '{entity_id}' is not a Concierge HA Integration entity."
            )

        sub_id: str | None = entity_entry.config_subentry_id  # type: ignore[attr-defined]
        entry_id: str | None = entity_entry.config_entry_id  # type: ignore[attr-defined]

        if sub_id is None or entry_id is None:
            raise HomeAssistantError(
                f"Entity '{entity_id}' is not associated with a Concierge "
                "service subentry."
            )

        entry_data = hass.data.get(DOMAIN, {}).get(entry_id, {})
        coordinator: ConciergeServicesCoordinator | None = entry_data.get(
            "coordinator"
        )
        if coordinator is None:
            raise HomeAssistantError(
                f"No coordinator found for entity '{entity_id}'."
            )

        # Infer the attribute key from the entity's unique_id when not provided.
        if attribute is None:
            config_entry = hass.config_entries.async_get_entry(entry_id)
            service_type: str = SERVICE_TYPE_UNKNOWN
            if config_entry is not None and sub_id in config_entry.subentries:  # type: ignore[attr-defined]
                service_type = config_entry.subentries[sub_id].data.get(  # type: ignore[attr-defined]
                    CONF_SERVICE_TYPE, SERVICE_TYPE_UNKNOWN
                )
            unique_id: str = entity_entry.unique_id or ""
            prefix = f"{entry_id}_{sub_id}_"
            uid_suffix = (
                unique_id[len(prefix):]
                if unique_id.startswith(prefix)
                else unique_id
            )
            attribute = attr_key_from_uid_suffix(uid_suffix, service_type)

        _LOGGER.info(
            "Concierge Services: set_value for entity %s (subentry %s), %s=%r",
            entity_id,
            sub_id,
            attribute,
            value,
        )
        await coordinator.async_set_manual_value(sub_id, attribute, value)
        async_log_task(
            hass,
            (
                f"set_value aplicado en {entity_id}: "
                f"{attribute}={value!r} (subentry {sub_id})"
            ),
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_VALUE,
        _handle_set_value,
        schema=_SERVICE_SET_VALUE_SCHEMA,
    )
    entry.async_on_unload(
        lambda: hass.services.async_remove(DOMAIN, SERVICE_SET_VALUE)
    )


async def _async_discover_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Scan the IMAP inbox and trigger discovery flows for new services.

    A discovery subentry flow is initiated for every service found in the
    inbox that is not yet configured as a subentry and does not already have
    a pending discovery flow in progress.  The user then decides whether to
    add the device from the integration card in Configuration → Integrations.
    """
    cfg = {**entry.data, **entry.options}
    async_log_task(hass, "Escaneo de descubrimiento de servicios iniciado")

    try:
        services = await hass.async_add_executor_job(
            detect_services_from_imap,
            cfg[CONF_IMAP_SERVER],
            cfg[CONF_IMAP_PORT],
            cfg[CONF_EMAIL],
            cfg[CONF_PASSWORD],
            100,
        )
    except Exception as err:  # pylint: disable=broad-except
        _LOGGER.debug("Concierge Services discovery scan failed: %s", err)
        async_log_task(hass, f"Escaneo de descubrimiento falló: {err}")
        return

    # IDs already configured as subentries.
    # Normalise legacy IDs (e.g. "aguas_andinas" → "agua") to avoid
    # re-offering services that were configured under an older display name.
    existing_ids: set[str | None] = {
        normalize_service_id(sub.data.get(CONF_SERVICE_ID, ""))
        for sub in entry.subentries.values()  # type: ignore[attr-defined]
    }

    # IDs for which a discovery flow is already in progress (avoid duplicates)
    pending: set[str] = (
        hass.data.get(DOMAIN, {})
        .get(entry.entry_id, {})
        .get(_PENDING_DISCOVERIES_KEY, set())
    )

    # Retrieve the subentry flow manager (requires HA ≥ 2025.4)
    subentries_mgr = getattr(hass.config_entries, "subentries", None)
    if subentries_mgr is None:
        _LOGGER.debug(
            "Concierge Services: subentry discovery requires HA 2025.4 or newer"
        )
        return

    discovered_count = 0
    for service in services:
        if service.service_id in existing_ids or service.service_id in pending:
            continue

        _LOGGER.info(
            "Concierge Services: discovered new service '%s' (%s)",
            service.service_name,
            service.service_id,
        )
        discovered_count += 1
        async_log_task(
            hass,
            f"Servicio descubierto: {service.service_name} ({service.service_id})",
        )
        pending.add(service.service_id)

        try:
            hass.async_create_task(
                subentries_mgr.async_init(  # type: ignore[attr-defined]
                    (entry.entry_id, "service"),
                    context={"source": "discovery"},
                    data=asdict(service),
                ),
                f"concierge_ha_integration discovery flow {service.service_id}",
            )
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.debug(
                "Concierge Services: failed to init discovery flow for '%s': %s",
                service.service_name,
                err,
            )
            pending.discard(service.service_id)

    async_log_task(
        hass,
        (
            "Escaneo de descubrimiento finalizado: "
            f"{discovered_count} servicio(s) nuevo(s)"
        ),
    )


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the config entry when options or subentries change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        if panel := hass.data[DOMAIN][entry.entry_id].get("panel"):
            await panel.async_unload()
        hass.data[DOMAIN].pop(entry.entry_id, None)

    return unload_ok
