from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_GPIO5_ACTION_NUMBER, DEFAULT_GPIO5_ACTION_NUMBER, DOMAIN

_LOGGER = logging.getLogger(__name__)

# Les plages HC/HP changent rarement et /ParaFixe est un gros fichier pour l'ESP32.
HC_PERIODS_INTERVAL = 600
HC_PERIODS_RETRY = 60


class VERouterCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(
        self,
        hass: HomeAssistant,
        api,
        scan_interval: int,
        config_entry: ConfigEntry | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{config_entry.entry_id if config_entry else 'default'}",
            update_interval=timedelta(seconds=scan_interval),
            config_entry=config_entry,
        )
        self.api = api
        self.config_entry = config_entry
        self._hc_periods: list[dict[str, str]] | None = None
        self._hc_periods_next = 0.0

    async def _async_hc_periods(self) -> list[dict[str, str]] | None:
        """Plages de l'action HC/HP, relues toutes les 10 minutes."""
        num_action = int(
            self.config_entry.data.get(CONF_GPIO5_ACTION_NUMBER, DEFAULT_GPIO5_ACTION_NUMBER) or 0
        ) if self.config_entry else 0
        if num_action <= 0:
            return None
        if time.monotonic() >= self._hc_periods_next:
            try:
                self._hc_periods = await self.api.get_on_periods(num_action)
                self._hc_periods_next = time.monotonic() + HC_PERIODS_INTERVAL
            except Exception as err:
                # Les dernières plages connues restent valables. Le contenu reçu
                # ne doit pas aller dans les journaux, donc seulement le type d'erreur.
                _LOGGER.debug("Lecture des plages HC/HP impossible : %s", type(err).__name__)
                self._hc_periods_next = time.monotonic() + HC_PERIODS_RETRY
        return self._hc_periods

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self.api.get_data()
            params = await self.api.get_params()

            # /data donne les valeurs actives, /getParams le premier jeu enregistré.
            # I_min_c et I_max diffèrent quand le GPIO14 active le second jeu :
            # les valeurs actives priment, le jeu enregistré reste dans "params".
            merged = {**params, **data}
            merged["params"] = params
            merged["energie_maxWh"] = data.get("maxWhInput")
            merged["energie_dateFin"] = data.get("DateHoraireDeFin")

            try:
                actions = await self.api.get_actions()
                merged.update(actions)
            except Exception as err:
                _LOGGER.debug("Unable to fetch /ajax_etatActions: %s", err)
                merged.setdefault("actions", {})

            merged["hc_periods"] = await self._async_hc_periods()
            return merged
        except Exception as err:
            raise UpdateFailed(f"Error communicating with VE router: {err}") from err
