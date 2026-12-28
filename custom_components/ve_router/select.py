from __future__ import annotations

from aiohttp import ClientError
from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .gpio_logic import async_sync_gpio14_for_intensity_source

from .const import (
    CONF_ON_UNPLUG_ACTION,
    CONF_HCHP_INTENSITY_SOURCE,
    CONF_MANUAL_INTENSITY_SOURCE,
    DEFAULT_INTENSITY_SOURCE,
    DEFAULT_ON_UNPLUG_ACTION,
    DOMAIN,
    INTENSITY_SOURCE_BY_LABEL,
    INTENSITY_SOURCE_LABELS,
    J7_BUTTONS,
    MANUFACTURER,
    MODEL,
    MODE_BY_LABEL,
    MODE_AUTO,
    MODE_MANUEL,
    MODE_LABELS,
    MODE_SEMI_AUTO,
    PLUG_ACTIONS,
)

# Fonctions des GPIO 32 et 33 (connecteur J7), numérotées par le programme du RMS.
J7_FUNCTIONS = {
    0: "Rien",
    1: "Bouton tactile TTP223",
    2: "LED - HC une fois demandé",
    3: "LED - voiture en charge",
    4: "LED - voiture branchée",
    5: "LED - erreur",
    6: "Bouton poussoir (contact au GND)",
}


def j7_functions(data: dict) -> dict[int, str]:
    """Fonctions connues du programme de la borne, qui les annonce depuis la version .hc6."""
    last = data.get("J7_max")
    if last is None:
        last = 5 if "J7_32_court" in data else 3
    return {key: label for key, label in J7_FUNCTIONS.items() if key <= last}


# Actions du bouton, avec le programme qui permet de les choisir.
J7_PRESS_ACTIONS = {
    0: "Home Assistant seulement",
    1: "Couper la charge",
    2: "Passer au mode suivant",
    3: "Demander ou annuler HC une fois",
}
J7_PRESSES = {"court": "appui court", "long": "appui long"}

HC_MODES = {0: "HC/HP standard", 1: "HC une fois"}

# Seuls modes proposés par la page BorneVE du RMS pour le démarrage.
DEFAULT_MODES = (MODE_AUTO, MODE_SEMI_AUTO, MODE_MANUEL)


async def async_setup_entry(hass, entry: ConfigEntry, async_add_entities) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    entities: list[SelectEntity] = [
        VERouterModeSelect(data["coordinator"], data["api"], entry),
        VERouterDefaultModeSelect(data["coordinator"], data["api"], entry),
        VERouterOnUnplugActionSelect(entry),
        VERouterManualIntensitySourceSelect(entry),
        VERouterHchpIntensitySourceSelect(entry),
    ]
    # Absents du programme d'origine du RMS.
    entities.extend(
        VERouterJ7FunctionSelect(data["coordinator"], data["api"], entry, gpio)
        for gpio in (32, 33)
        if f"J7_{gpio}" in (data["coordinator"].data or {})
    )
    entities.extend(
        VERouterJ7PressSelect(data["coordinator"], data["api"], entry, gpio, press)
        for gpio in (32, 33)
        for press in J7_PRESSES
        if f"J7_{gpio}_{press}" in (data["coordinator"].data or {})
    )
    if "modeHC" in (data["coordinator"].data or {}):
        entities.append(VERouterHcModeSelect(data["coordinator"], data["api"], entry))
    async_add_entities(entities)


class VERouterModeSelect(CoordinatorEntity, SelectEntity):
    _attr_name = "Mode de fonctionnement"
    _attr_icon = "mdi:cog"

    def __init__(self, coordinator, api, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._api = api
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_mode_select"
        self._attr_options = list(MODE_BY_LABEL.keys())

    @property
    def current_option(self):
        try:
            mode = int(self.coordinator.data.get("mode"))
        except (TypeError, ValueError):
            mode = None
        return MODE_LABELS.get(mode)

    async def async_select_option(self, option: str) -> None:
        mode = MODE_BY_LABEL[option]
        await self._api.set_mode(mode)
        await async_sync_gpio14_for_intensity_source(
            self.coordinator,
            self._api,
            self._entry,
            target_mode=mode,
        )
        await self.coordinator.async_request_refresh()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )


class VERouterDefaultModeSelect(CoordinatorEntity, SelectEntity):
    """Mode repris par le RMS à son redémarrage (modeChargeDefaut)."""

    _attr_name = "Mode au démarrage du RMS"
    _attr_icon = "mdi:restart"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, api, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._api = api
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_modeChargeDefaut"
        self._attr_options = [MODE_LABELS[mode] for mode in DEFAULT_MODES]

    @property
    def current_option(self):
        mode = self.coordinator.data.get("params", {}).get("modeChargeDefaut")
        return MODE_LABELS[mode] if mode in DEFAULT_MODES else None

    async def async_select_option(self, option: str) -> None:
        try:
            await self._api.update_param("modeChargeDefaut", MODE_BY_LABEL[option])
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )


class VERouterJ7FunctionSelect(CoordinatorEntity, SelectEntity):
    """Rôle d'un GPIO libre du connecteur J7, mémorisé par le RMS."""

    _attr_icon = "mdi:gesture-tap-button"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, api, entry: ConfigEntry, gpio: int) -> None:
        super().__init__(coordinator)
        self._api = api
        self._entry = entry
        self._gpio = gpio
        self._attr_name = f"GPIO {gpio} - fonction"
        self._attr_unique_id = f"{entry.entry_id}_j7_{gpio}"
        self._functions = j7_functions(coordinator.data or {})
        self._attr_options = list(self._functions.values())

    @property
    def _function(self):
        return (self.coordinator.data or {}).get(f"J7_{self._gpio}")

    @property
    def available(self) -> bool:
        # -1 : le RMS utilise déjà ce GPIO (source UxI, sonde, écran).
        return super().available and self._function in self._functions

    @property
    def current_option(self):
        return self._functions.get(self._function)

    async def async_select_option(self, option: str) -> None:
        function = next(key for key, label in self._functions.items() if label == option)
        try:
            await self._api.set_j7(self._gpio, "f", function)
        except ClientError as err:
            raise HomeAssistantError(f"Le RMS a refusé le réglage : {err}") from err
        await self.coordinator.async_request_refresh()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )


class VERouterJ7PressSelect(CoordinatorEntity, SelectEntity):
    """Ce que fait la borne à l'appui court ou long d'un bouton de J7."""

    _attr_icon = "mdi:gesture-tap"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, api, entry: ConfigEntry, gpio: int, press: str) -> None:
        super().__init__(coordinator)
        self._api = api
        self._entry = entry
        self._gpio = gpio
        self._press = press
        self._attr_name = f"GPIO {gpio} - {J7_PRESSES[press]}"
        self._attr_unique_id = f"{entry.entry_id}_j7_{gpio}_{press}"
        self._attr_options = list(J7_PRESS_ACTIONS.values())

    @property
    def available(self) -> bool:
        # Sans objet si ce GPIO n'est pas réglé sur un bouton.
        function = (self.coordinator.data or {}).get(f"J7_{self._gpio}")
        return super().available and function in J7_BUTTONS

    @property
    def current_option(self):
        return J7_PRESS_ACTIONS.get(
            (self.coordinator.data or {}).get(f"J7_{self._gpio}_{self._press}")
        )

    async def async_select_option(self, option: str) -> None:
        action = next(key for key, label in J7_PRESS_ACTIONS.items() if label == option)
        try:
            await self._api.set_j7(self._gpio, self._press, action)
        except ClientError as err:
            raise HomeAssistantError(f"Le RMS a refusé le réglage : {err}") from err
        await self.coordinator.async_request_refresh()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )


class VERouterHcModeSelect(CoordinatorEntity, SelectEntity):
    """Charge à chaque plage HC/HP, ou une seule fois sur demande."""

    _attr_name = "Charge en heures creuses"
    _attr_icon = "mdi:weather-night"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, api, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._api = api
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_hc_mode"
        self._attr_options = list(HC_MODES.values())

    @property
    def current_option(self):
        return HC_MODES.get((self.coordinator.data or {}).get("modeHC"))

    async def async_select_option(self, option: str) -> None:
        mode = next(key for key, label in HC_MODES.items() if label == option)
        try:
            await self._api.set_hc_mode(mode)
        except ClientError as err:
            raise HomeAssistantError(f"Le RMS a refusé le réglage : {err}") from err
        await self.coordinator.async_request_refresh()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )


class _BaseActionSelect(SelectEntity, RestoreEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _option_key = ""
    _default_option = DEFAULT_ON_UNPLUG_ACTION

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_options = list(PLUG_ACTIONS.values())

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if (
            last_state is not None
            and self._entry.options.get(self._option_key) is None
            and last_state.state in self._attr_options
        ):
            action_key = next(
                (key for key, label in PLUG_ACTIONS.items() if label == last_state.state),
                None,
            )
            if action_key is not None:
                self.hass.config_entries.async_update_entry(
                    self._entry,
                    options={
                        **self._entry.options,
                        self._option_key: action_key,
                    },
                )

    @property
    def current_option(self):
        action = self._entry.options.get(self._option_key, self._default_option)
        return PLUG_ACTIONS.get(action, PLUG_ACTIONS[self._default_option])

    async def async_select_option(self, option: str) -> None:
        action_key = next((key for key, label in PLUG_ACTIONS.items() if label == option), None)
        if action_key is None:
            return

        self.hass.config_entries.async_update_entry(
            self._entry,
            options={
                **self._entry.options,
                self._option_key: action_key,
            },
        )
        self.async_write_ha_state()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )


class VERouterOnUnplugActionSelect(_BaseActionSelect):
    _attr_name = "Action au débranchement"
    _attr_icon = "mdi:power-plug-off"
    _option_key = CONF_ON_UNPLUG_ACTION
    _default_option = DEFAULT_ON_UNPLUG_ACTION

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_on_unplug_action_select"


class _BaseIntensitySourceSelect(SelectEntity, RestoreEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _option_key = ""
    _default_option = DEFAULT_INTENSITY_SOURCE

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_options = list(INTENSITY_SOURCE_BY_LABEL.keys())

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if (
            last_state is not None
            and self._entry.options.get(self._option_key) is None
            and last_state.state in self._attr_options
        ):
            source_key = INTENSITY_SOURCE_BY_LABEL.get(last_state.state)
            if source_key is not None:
                self.hass.config_entries.async_update_entry(
                    self._entry,
                    options={
                        **self._entry.options,
                        self._option_key: source_key,
                    },
                )

    @property
    def current_option(self):
        source = self._entry.options.get(self._option_key, self._default_option)
        return INTENSITY_SOURCE_LABELS.get(source, INTENSITY_SOURCE_LABELS[self._default_option])

    async def async_select_option(self, option: str) -> None:
        source_key = INTENSITY_SOURCE_BY_LABEL.get(option)
        if source_key is None:
            return
        self.hass.config_entries.async_update_entry(
            self._entry,
            options={
                **self._entry.options,
                self._option_key: source_key,
            },
        )
        self.async_write_ha_state()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )


class VERouterManualIntensitySourceSelect(_BaseIntensitySourceSelect):
    _attr_name = "Mode Manuel - source intensité"
    _attr_icon = "mdi:current-ac"
    _option_key = CONF_MANUAL_INTENSITY_SOURCE

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_manual_intensity_source"


class VERouterHchpIntensitySourceSelect(_BaseIntensitySourceSelect):
    _attr_name = "HC/HP - source intensité"
    _attr_icon = "mdi:current-ac"
    _option_key = CONF_HCHP_INTENSITY_SOURCE

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_hchp_intensity_source"
