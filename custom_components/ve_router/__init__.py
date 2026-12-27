from __future__ import annotations

from pathlib import Path
import logging
import voluptuous as vol

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_ID, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import VERouterApi
from .const import (
    ATTR_CURRENT,
    ATTR_ENTRY_ID,
    ATTR_MODE,
    CONF_HOST,
    CONF_GPIO14_ACTION_NUMBER,
    CONF_GPIO5_ACTION_NUMBER,
    CONF_ON_UNPLUG_ACTION,
    CONF_SOC_LIMIT_ENABLED,
    CONF_TARGET_SOC,
    CONF_VEHICLE_SOC_ENTITY,
    CONF_SCAN_INTERVAL,
    DEFAULT_GPIO14_ACTION_NUMBER,
    DEFAULT_GPIO5_ACTION_NUMBER,
    DEFAULT_ON_UNPLUG_ACTION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MODE_AUTO,
    MODE_LABELS,
    MODE_MANUEL,
    MODE_SEMI_AUTO,
    PLUG_ACTION_TO_MODE,
    SERVICE_SET_CURRENT,
    SERVICE_SET_MODE,
)
from .coordinator import VERouterCoordinator
from .gpio_logic import action_is_on, async_stop_action, async_sync_gpio14_for_intensity_source

PLATFORMS = ["sensor", "binary_sensor", "number", "datetime", "select", "switch", "text"]
_LOGGER = logging.getLogger(__name__)


def _normalize_mode(value: str | int) -> int:
    if isinstance(value, int):
        if value in MODE_LABELS:
            return value
        raise vol.Invalid(f"Mode invalide: {value}")

    text = str(value).strip()
    if text.isdigit():
        number = int(text)
        if number in MODE_LABELS:
            return number
        raise vol.Invalid(f"Mode invalide: {value}")

    for mode, label in MODE_LABELS.items():
        if text.casefold() == label.casefold():
            return mode

    raise vol.Invalid(f"Mode invalide: {value}")


def _entry_id_from_call(hass: HomeAssistant, call: ServiceCall) -> str:
    entry_id = call.data.get(ATTR_ENTRY_ID)
    if entry_id:
        if entry_id in hass.data.get(DOMAIN, {}):
            return entry_id
        raise vol.Invalid(f"entry_id inconnu: {entry_id}")

    device_id = call.data.get(ATTR_DEVICE_ID)
    if device_id:
        device_registry = dr.async_get(hass)
        device = device_registry.async_get(device_id)
        if device:
            for identifier_domain, identifier in device.identifiers:
                if identifier_domain == DOMAIN and identifier in hass.data.get(DOMAIN, {}):
                    return identifier
        raise vol.Invalid("Aucun équipement RMS VE correspondant à ce device_id")

    entries = list(hass.data.get(DOMAIN, {}).keys())
    if len(entries) == 1:
        return entries[0]

    raise vol.Invalid("Précise entry_id ou target.device_id")


async def async_setup(hass: HomeAssistant, config) -> bool:
    frontend_path = Path(__file__).parent / "frontend"
    if hass.http is not None:
        await hass.http.async_register_static_paths(
            [StaticPathConfig("/ve_router/frontend", str(frontend_path), False)]
        )

    @callback
    def _register_resource(_event) -> None:
        hass.async_create_task(_async_register_card_resource(hass))

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _register_resource)
    return True


def _coerce_mode(value) -> int | None:
    try:
        mode = int(value)
    except (TypeError, ValueError):
        return None
    return mode if mode in MODE_LABELS else None


def _vehicle_connected(coordinator: VERouterCoordinator) -> bool:
    state = str((coordinator.data or {}).get("state", "")).strip().upper()
    return state in {"B", "C"}


async def _apply_vehicle_actions(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: VERouterCoordinator,
    api: VERouterApi,
) -> None:
    state = str((coordinator.data or {}).get("state", "")).strip().upper()
    if state not in {"A", "B", "C"}:
        # En défaut (F), le RMS force l'Arrêt : ce n'est pas un débranchement.
        return
    connected = _vehicle_connected(coordinator)

    entry_state = hass.data[DOMAIN][entry.entry_id]
    previous_connected = entry_state.get("vehicle_connected")
    entry_state["vehicle_connected"] = connected

    if previous_connected is None or previous_connected == connected:
        return

    if connected:
        # Au branchement, la borne garde son mode.
        return

    action_key = entry.options.get(CONF_ON_UNPLUG_ACTION, DEFAULT_ON_UNPLUG_ACTION)
    mode = PLUG_ACTION_TO_MODE.get(action_key)
    if mode is None:
        return

    current_mode = _coerce_mode(coordinator.data.get("mode"))
    if current_mode == mode:
        return

    _LOGGER.info(
        "Débranchement du véhicule sur %s: action '%s' -> mode %s",
        entry.title,
        action_key,
        MODE_LABELS[mode],
    )
    await api.set_mode(mode)
    await async_sync_gpio14_for_intensity_source(
        coordinator,
        api,
        entry,
        target_mode=mode,
    )
    await coordinator.async_request_refresh()


async def _apply_manual_current_reset(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: VERouterCoordinator,
    api: VERouterApi,
) -> None:
    """Ramène I charge manual au courant minimum quand on quitte le mode Manuel."""
    entry_state = hass.data[DOMAIN][entry.entry_id]
    mode = _coerce_mode(coordinator.data.get("mode"))
    previous_mode = entry_state.get("last_mode")
    num_gpio14 = int(entry.data.get(CONF_GPIO14_ACTION_NUMBER, DEFAULT_GPIO14_ACTION_NUMBER) or 0)
    if previous_mode == MODE_MANUEL and action_is_on(
        (coordinator.data or {}).get("actions", {}), num_gpio14
    ):
        # Le second jeu est actif : /setCurrent écraserait I charge manual 2.
        # On attend le retour au premier jeu.
        return
    entry_state["last_mode"] = mode

    if mode is None or previous_mode is None:
        return
    if previous_mode != MODE_MANUEL or mode == MODE_MANUEL:
        return

    try:
        i_min = float(coordinator.data.get("I_min_c", 6) or 6)
    except (TypeError, ValueError):
        i_min = 6.0
    if i_min < 1:
        i_min = 1.0

    try:
        current_manual = float(coordinator.data.get("I_charge_manual", i_min))
    except (TypeError, ValueError):
        current_manual = i_min

    if current_manual == i_min:
        return

    _LOGGER.info(
        "Sortie du mode Manuel sur %s: I charge manual %.0f A -> %.0f A",
        entry.title,
        current_manual,
        i_min,
    )
    await api.set_current(i_min)
    await coordinator.async_request_refresh()


async def _apply_target_soc_limit(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: VERouterCoordinator,
    api: VERouterApi,
) -> None:
    """Arrête la charge forcée quand le SOC externe du véhicule atteint la cible.

    Manuel et Semi-auto repassent en Auto. En Auto pendant les heures creuses,
    c'est l'action HC/HP du RMS qui force la charge : on la coupe.
    """
    if not bool(entry.options.get(CONF_SOC_LIMIT_ENABLED, False)):
        return

    current_mode = int(coordinator.data.get("mode", MODE_AUTO) or MODE_AUTO)
    num_gpio5 = int(entry.data.get(CONF_GPIO5_ACTION_NUMBER, DEFAULT_GPIO5_ACTION_NUMBER) or 0)
    hc_on = num_gpio5 > 0 and action_is_on((coordinator.data or {}).get("actions", {}), num_gpio5)
    forced_by_hc = current_mode == MODE_AUTO and hc_on and _vehicle_connected(coordinator)
    if current_mode not in {MODE_MANUEL, MODE_SEMI_AUTO} and not forced_by_hc:
        return

    entity_id = str(entry.options.get(CONF_VEHICLE_SOC_ENTITY, "") or "").strip()
    if not entity_id:
        return

    state = hass.states.get(entity_id)
    if state is None:
        _LOGGER.debug("Entité SOC véhicule introuvable: %s", entity_id)
        return

    try:
        current_soc = float(str(state.state).replace(",", "."))
    except (TypeError, ValueError):
        _LOGGER.debug("SOC véhicule non numérique pour %s: %s", entity_id, state.state)
        return

    try:
        target_soc = float(entry.options.get(CONF_TARGET_SOC, 80))
    except (TypeError, ValueError):
        target_soc = 80.0

    if current_soc < target_soc:
        return

    _LOGGER.info(
        "SOC véhicule atteint %.1f%% / %.1f%% sur %s: passage en Auto",
        current_soc,
        target_soc,
        entry.title,
    )
    if hc_on:
        await async_stop_action(coordinator, api, num_gpio5)
    if current_mode != MODE_AUTO:
        await api.set_mode(MODE_AUTO)
    await async_sync_gpio14_for_intensity_source(
        coordinator,
        api,
        entry,
        target_mode=MODE_AUTO,
        hchp_target_on=False,
    )
    await coordinator.async_request_refresh()


async def _async_register_card_resource(hass: HomeAssistant) -> None:
    """Safely add/update only the RMS VE Lovelace card resource.

    Uses exclusively the resource collection loaded by Home Assistant
    (never writes .storage directly) and never touches unrelated resources.
    """
    resource_url = "/ve_router/frontend/rms-ve-card.js?v=0.13.0"
    resource_base = "/ve_router/frontend/rms-ve-card.js"

    try:
        lovelace_data = hass.data.get("lovelace")
        resource_collection = getattr(lovelace_data, "resources", None)
        if resource_collection is None and isinstance(lovelace_data, dict):
            resource_collection = lovelace_data.get("resources")

        if resource_collection is None or not hasattr(resource_collection, "async_items"):
            _LOGGER.info(
                "Collection de ressources Lovelace indisponible (mode YAML ?). "
                "Ajoutez manuellement la ressource %s (type: module) si nécessaire.",
                resource_url,
            )
        else:
            items = list(resource_collection.async_items())
            rms_items = [
                item
                for item in items
                if resource_base in str(item.get("url", ""))
                or "rms-ve-card.js" in str(item.get("url", ""))
            ]

            # Le schéma officiel n'accepte que `res_type` et `url`.
            payload = {"res_type": "module", "url": resource_url}

            if not rms_items:
                await resource_collection.async_create_item(payload)
                _LOGGER.info("Ressource Lovelace RMS VE ajoutée: %s", resource_url)
            else:
                first = rms_items[0]
                first_id = first.get("id")
                current_type = first.get("type") or first.get("res_type")
                if first_id and (first.get("url") != resource_url or current_type != "module"):
                    await resource_collection.async_update_item(first_id, payload)
                    _LOGGER.info("Ressource Lovelace RMS VE mise à jour: %s", resource_url)

                # Remove only duplicate RMS VE resources, never unrelated resources.
                if hasattr(resource_collection, "async_delete_item"):
                    for duplicate in rms_items[1:]:
                        duplicate_id = duplicate.get("id")
                        if duplicate_id:
                            await resource_collection.async_delete_item(duplicate_id)
    except Exception as err:
        _LOGGER.warning(
            "Impossible d'enregistrer automatiquement la carte RMS VE (%s). "
            "Ajoutez manuellement la ressource %s (type: module) dans "
            "Paramètres > Tableaux de bord > Ressources.",
            err,
            resource_url,
        )

# Entités et options retirées : « Action au branchement » (0.12.0),
# « Utiliser HC » et ses deux heures (0.13.0, programmées dans les Actions du RMS).
_REMOVED_ENTITIES = (
    ("select", "on_plug_action_select"),
    ("switch", "hc_enabled"),
    ("time", "hc_start_time"),
    ("time", "hc_end_time"),
)
_REMOVED_OPTIONS = {"on_plug_action", "hc_enabled", "hc_start_time", "hc_end_time"}


def _remove_old_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Supprime les entités et options des anciennes versions."""
    registry = er.async_get(hass)
    for domain, suffix in _REMOVED_ENTITIES:
        entity_id = registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{suffix}")
        if entity_id:
            registry.async_remove(entity_id)
    if _REMOVED_OPTIONS & entry.options.keys():
        options = {k: v for k, v in entry.options.items() if k not in _REMOVED_OPTIONS}
        hass.config_entries.async_update_entry(entry, options=options)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    _remove_old_entities(hass, entry)
    session = async_get_clientsession(hass)
    api = VERouterApi(session, entry.data[CONF_HOST])
    scan_interval = entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    coordinator = VERouterCoordinator(hass, api, scan_interval, config_entry=entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "api": api,
        "coordinator": coordinator,
        "vehicle_connected": _vehicle_connected(coordinator),
        "last_mode": None,
        "logic_running": False,
    }
    # Try again here: async_setup can run before Lovelace resources are initialized.
    hass.async_create_task(_async_register_card_resource(hass))

    async def _async_run_logic() -> None:
        """Run all per-tick logic sequentially to avoid racing API calls."""
        entry_state = hass.data.get(DOMAIN, {}).get(entry.entry_id)
        if entry_state is None or entry_state.get("logic_running"):
            return
        entry_state["logic_running"] = True
        try:
            await _apply_vehicle_actions(hass, entry, coordinator, api)
            await async_sync_gpio14_for_intensity_source(coordinator, api, entry)
            await _apply_manual_current_reset(hass, entry, coordinator, api)
            await _apply_target_soc_limit(hass, entry, coordinator, api)
        except Exception as err:
            _LOGGER.warning("Erreur dans la logique RMS VE pour %s: %s", entry.title, err)
        finally:
            entry_state["logic_running"] = False

    @callback
    def _handle_coordinator_update() -> None:
        hass.async_create_task(_async_run_logic())

    remove_listener = coordinator.async_add_listener(_handle_coordinator_update)
    hass.data[DOMAIN][entry.entry_id]["remove_listener"] = remove_listener

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if not hass.services.has_service(DOMAIN, SERVICE_SET_MODE):

        async def handle_set_mode(call: ServiceCall) -> None:
            target_entry_id = _entry_id_from_call(hass, call)
            data = hass.data[DOMAIN][target_entry_id]
            mode = _normalize_mode(call.data[ATTR_MODE])
            await data["api"].set_mode(mode)
            await async_sync_gpio14_for_intensity_source(
                data["coordinator"],
                data["api"],
                hass.config_entries.async_get_entry(target_entry_id),
                target_mode=mode,
            )
            await data["coordinator"].async_request_refresh()

        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_MODE,
            handle_set_mode,
            schema=vol.Schema(
                {
                    vol.Optional(ATTR_ENTRY_ID): cv.string,
                    vol.Optional(ATTR_DEVICE_ID): cv.string,
                    vol.Required(ATTR_MODE): vol.Any(cv.string, vol.Coerce(int)),
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, SERVICE_SET_CURRENT):

        async def handle_set_current(call: ServiceCall) -> None:
            target_entry_id = _entry_id_from_call(hass, call)
            data = hass.data[DOMAIN][target_entry_id]
            current = float(call.data[ATTR_CURRENT])
            if current < 1:
                raise vol.Invalid("Le courant doit être supérieur ou égal à 1 A")
            await data["api"].set_current(current)
            await data["coordinator"].async_request_refresh()

        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_CURRENT,
            handle_set_current,
            schema=vol.Schema(
                {
                    vol.Optional(ATTR_ENTRY_ID): cv.string,
                    vol.Optional(ATTR_DEVICE_ID): cv.string,
                    vol.Required(ATTR_CURRENT): vol.Coerce(float),
                }
            ),
        )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    entry_data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if unload_ok and entry_data:
        remove_listener = entry_data.get("remove_listener")
        if remove_listener:
            remove_listener()

        hass.data[DOMAIN].pop(entry.entry_id, None)

        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, SERVICE_SET_MODE)
            hass.services.async_remove(DOMAIN, SERVICE_SET_CURRENT)

    return unload_ok
