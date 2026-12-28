from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, J7_BUTTONS, MANUFACTURER, MODEL

# Compteurs d'appuis du RMS, remis à zéro à son démarrage.
COUNTERS = {"nc": "appui_court", "nl": "appui_long"}


async def async_setup_entry(hass, entry: ConfigEntry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(
        VERouterJ7ButtonEvent(coordinator, entry, gpio)
        for gpio in (32, 33)
        if f"J7_{gpio}_nc" in (coordinator.data or {})
    )


class VERouterJ7ButtonEvent(CoordinatorEntity, EventEntity):
    """Appuis sur un bouton de J7, même si la borne n'en fait rien elle-même."""

    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = list(COUNTERS.values())

    def __init__(self, coordinator, entry: ConfigEntry, gpio: int) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._gpio = gpio
        self._attr_name = f"Bouton GPIO {gpio}"
        self._attr_unique_id = f"{entry.entry_id}_j7_{gpio}_event"
        self._counts = self._read_counts()

    def _read_counts(self) -> dict[str, int]:
        data = self.coordinator.data or {}
        return {key: int(data.get(f"J7_{self._gpio}_{key}", 0) or 0) for key in COUNTERS}

    @property
    def available(self) -> bool:
        function = (self.coordinator.data or {}).get(f"J7_{self._gpio}")
        return super().available and function in J7_BUTTONS

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.last_update_success:
            previous, self._counts = self._counts, self._read_counts()
            for key, event_type in COUNTERS.items():
                # Compteur plus petit : le RMS a redémarré et repart de zéro.
                start = previous[key] if self._counts[key] >= previous[key] else 0
                if count := self._counts[key] - start:
                    # Un seul événement par lecture, avec le nombre d'appuis depuis la précédente.
                    self._trigger_event(event_type, {"nombre": count})
                    self.async_write_ha_state()
        super()._handle_coordinator_update()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )
