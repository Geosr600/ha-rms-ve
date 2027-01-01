from __future__ import annotations

import asyncio
from typing import Any

from aiohttp import ClientSession

# Paramètres que /saveParams remet à une valeur par défaut codée en dur quand
# ils sont absents du JSON (handleSaveParams, Server.ino) : toujours les renvoyer.
# Le type compte : ArduinoJson ignore un flottant là où il attend un entier.
SAVE_PARAMS_REQUIRED: dict[str, type] = {
    "I_max": float,
    "U_reseau": float,
    "P_charge_min": float,
    "P_charge_max": float,
    "t_depassement": int,
    "t_delay_boucle": int,
    "ecran_type": int,
    "maxWhInput": int,
    "P_seuil_regul": float,
    "fact_Icharge": float,
    "DateHoraireDeFin": int,
    "PAbonneReseau": float,
    "I_min_c1": float,
    "I_max1": float,
    "I_charge_manual1": float,
    "modeChargeDefaut": int,
}

# Paramètres que /saveParams conserve quand ils sont absents. On ne les envoie
# que s'ils changent, car le RMS n'alloue que 512 octets pour lire ce JSON.
SAVE_PARAMS_OPTIONAL: dict[str, type] = {
    "I_min_c": float,
    "I_charge_manualDef": float,
    "bandeMorte": float,
}


class VERouterApi:
    def __init__(self, session: ClientSession, host: str) -> None:
        self._session = session
        self._host = host.rstrip("/")
        self._params_lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        return f"http://{self._host}"

    async def get_data(self) -> dict[str, Any]:
        async with self._session.get(f"{self.base_url}/data", timeout=10) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
            if not isinstance(data, dict):
                raise ValueError("Invalid JSON payload from /data")
            return data

    async def get_params(self) -> dict[str, Any]:
        async with self._session.get(f"{self.base_url}/getParams", timeout=10) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
            if not isinstance(data, dict):
                raise ValueError("Invalid JSON payload from /getParams")
            return data

    async def save_params(self, params: dict[str, Any]) -> None:
        async with self._session.post(
            f"{self.base_url}/saveParams",
            json=params,
            timeout=10,
        ) as resp:
            resp.raise_for_status()
            await resp.text()

    async def update_param(self, key: str, value: float) -> None:
        """Modifie un seul paramètre sans altérer les autres.

        Les valeurs sont relues sur le RMS juste avant l'écriture. S'il en manque
        une, rien n'est écrit : aucune valeur n'est supposée.
        """
        types = {**SAVE_PARAMS_REQUIRED, **SAVE_PARAMS_OPTIONAL}
        if key not in types:
            raise ValueError(f"Paramètre inconnu du RMS : {key}")

        async with self._params_lock:
            current = await self.get_params()
            missing = [name for name in SAVE_PARAMS_REQUIRED if name not in current]
            if missing:
                raise ValueError(
                    "Écriture annulée, paramètres absents de /getParams : "
                    + ", ".join(missing)
                )

            payload = {name: cast(current[name]) for name, cast in SAVE_PARAMS_REQUIRED.items()}
            payload[key] = types[key](value)
            await self.save_params(payload)

            # /saveParams lit DateHoraireDeFin sur 32 bits : une date en
            # millisecondes déborde et devient 0. On la rétablit par /setEnergie.
            date_fin = payload["DateHoraireDeFin"]
            if date_fin > 0:
                await self.set_energie(payload["maxWhInput"], date_fin)

    async def get_energie(self) -> dict[str, Any]:
        async with self._session.get(f"{self.base_url}/getEnergie", timeout=10) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
            if not isinstance(data, dict):
                raise ValueError("Invalid JSON payload from /getEnergie")
            return data

    async def set_energie(self, max_wh: int, date_fin: int) -> None:
        async with self._session.get(
            f"{self.base_url}/setEnergie?maxWh={int(max_wh)}&dateFin={int(date_fin)}",
            timeout=10,
        ) as resp:
            resp.raise_for_status()
            await resp.text()

    async def set_mode(self, mode: int) -> None:
        async with self._session.get(f"{self.base_url}/setMode?mode={mode}", timeout=10) as resp:
            resp.raise_for_status()
            await resp.text()

    async def set_current(self, amp: float) -> None:
        async with self._session.get(f"{self.base_url}/setCurrent?amp={amp}", timeout=10) as resp:
            resp.raise_for_status()
            await resp.text()

    async def set_night_request(self, on: bool) -> None:
        async with self._session.get(
            f"{self.base_url}/setNuit?on={int(on)}", timeout=10
        ) as resp:
            resp.raise_for_status()
            await resp.text()

    async def set_hc_mode(self, mode: int) -> None:
        """Heures creuses : 0 = HC/HP standard, 1 = HC une fois."""
        async with self._session.get(
            f"{self.base_url}/setNuit?mode={int(mode)}", timeout=10
        ) as resp:
            resp.raise_for_status()
            await resp.text()

    async def set_j7(self, gpio: int, key: str, value: int) -> None:
        """Règle un GPIO de J7 : « f » (fonction), « court » ou « long » (actions du bouton)."""
        async with self._session.get(
            f"{self.base_url}/setJ7?gpio={int(gpio)}&{key}={int(value)}", timeout=10
        ) as resp:
            resp.raise_for_status()
            await resp.text()

    async def set_gpio(self, gpio: int, out: bool | int) -> None:
        value = 1 if bool(out) else 0
        async with self._session.get(
            f"{self.base_url}/SetGPIO?gpio={int(gpio)}&out={value}",
            timeout=10,
        ) as resp:
            resp.raise_for_status()
            await resp.text()

    async def force_action(self, num_action: int, force: int) -> None:
        async with self._session.get(
            f"{self.base_url}/ForceAction?Force={int(force)}&NumAction={int(num_action)}",
            timeout=10,
        ) as resp:
            resp.raise_for_status()
            await resp.text()

    async def get_actions(self) -> dict[str, Any]:
        async with self._session.get(f"{self.base_url}/ajax_etatActions", timeout=10) as resp:
            resp.raise_for_status()
            text = await resp.text()
        return self._parse_actions_payload(text)

    async def get_on_periods(self, num_action: int) -> list[dict[str, str]] | None:
        """Plages ON programmées d'une action, ou None si elle n'existe pas.

        /ParaFixe contient aussi les mots de passe du RMS : seules les heures de
        l'action demandée sortent d'ici, le reste n'est ni gardé ni journalisé.
        """
        async with self._session.get(f"{self.base_url}/ParaFixe", timeout=10) as resp:
            resp.raise_for_status()
            conf = await resp.json(content_type=None)
        actions = conf.get("Actions") or []
        if not 0 < num_action < len(actions):
            return None
        return self._parse_on_periods(actions[num_action])

    @staticmethod
    def _parse_on_periods(action: dict[str, Any]) -> list[dict[str, str]]:
        if not action.get("Actif"):
            return []
        # Chaque période commence où finit la précédente. Hfin est en centièmes
        # d'heure (2250 = 22 h 30) et Type 2 veut dire ON (Actions.h).
        periods = action.get("Periodes") or action.get("Périodes") or []
        on: list[list[int]] = []
        start = 0
        for period in periods[: int(action.get("NbPeriode", len(periods)))]:
            end = round(int(period["Hfin"]) * 60 / 100)
            if int(period["Type"]) == 2 and end > start:
                if on and on[-1][1] == start:
                    on[-1][1] = end
                else:
                    on.append([start, end])
            start = end
        # Les deux morceaux autour de minuit forment une seule plage.
        if len(on) > 1 and on[0][0] == 0 and on[-1][1] == 1440:
            on[-1][1] = on.pop(0)[1]
        return [
            {"debut": f"{a // 60:02d}:{a % 60:02d}", "fin": f"{b // 60:02d}:{b % 60:02d}"}
            for a, b in on
        ]

    @staticmethod
    def _parse_actions_payload(text: str) -> dict[str, Any]:
        gs = chr(29)
        rs = chr(30)
        groups = text.split(gs)
        actions: dict[int, dict[str, Any]] = {}

        for group in groups[4:]:
            if not group:
                continue
            fields = group.split(rs)
            if len(fields) < 5:
                continue
            try:
                num_action = int(fields[0])
            except (TypeError, ValueError):
                continue

            raw_state = fields[2].strip()
            state_lower = raw_state.lower()
            if state_lower == "on":
                is_on = True
            elif state_lower == "off":
                is_on = False
            else:
                try:
                    is_on = int(float(raw_state)) > 0
                except (TypeError, ValueError):
                    is_on = None

            try:
                force = int(float(fields[3]))
            except (TypeError, ValueError):
                force = 0

            try:
                hequiv = int(float(fields[4]))
            except (TypeError, ValueError):
                hequiv = 0

            actions[num_action] = {
                "num_action": num_action,
                "title": fields[1],
                "raw_state": raw_state,
                "is_on": is_on,
                "force": force,
                "hequiv": hequiv,
            }

        return {"actions": actions}

    async def async_test_connection(self) -> dict[str, Any]:
        data = await self.get_data()
        params = await self.get_params()

        merged: dict[str, Any] = {}
        merged.update(data)
        merged.update(params)

        try:
            energie = await self.get_energie()
            merged["energie_maxWh"] = energie.get("maxWh", 0)
            merged["energie_dateFin"] = energie.get("dateFin", 0)
            merged["energie_actif"] = energie.get("actif", False)
        except Exception:
            pass

        return merged
