"""Tests contre une borne simulée qui reproduit Server.ino (firmware VE 3.0.6)."""

import pytest
from aiohttp import web
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

DATE_FIN = 1798300000000
GS, RS = chr(29), chr(30)


class FakeRms:
    def __init__(self):
        self.params = {
            "I_min_c": 6.0, "I_max": 30.0, "U_reseau": 240, "P_charge_min": 1300,
            "P_charge_max": -300, "t_depassement": 300, "t_delay_boucle": 1000,
            "ecran_type": 2, "maxWhInput": 5000, "DateHoraireDeFin": DATE_FIN,
            "P_seuil_regul": 150, "fact_Icharge": 0.95, "PAbonneReseau": 8500.0,
            "I_min_c1": 6.0, "I_max1": 16.0, "I_charge_manual1": 12.0,
            "modeChargeDefaut": 2, "I_charge_manualDef": 8.0, "bandeMorte": 0.0,
        }
        self.mode = 3
        self.manual = 6.0
        self.second_set = False
        self.enab_int_hc = 1
        self.state = "A"
        self.saves = []
        # Actions du RMS : programmation (On/Off à cette heure) et forçage en minutes.
        self.plan = {2: False, 3: False}
        self.force = {2: 0, 3: 0}
        self.forced = []

    async def data(self, _):
        p = self.params
        return web.json_response({
            "I_charge": 0.0, "state": self.state, "cp_pwm_charging": 100.0,
            "PuissanceI_M": 153, "PuissanceS_M": 0, "EnergieCharge_Wh": 0,
            "mode": self.mode, "maxWhInput": p["maxWhInput"],
            "DateHoraireDeFin": p["DateHoraireDeFin"], "P_seuil_regul": p["P_seuil_regul"],
            "enabIntHC": self.enab_int_hc,
            "I_min_c": p["I_min_c1"] if self.second_set else p["I_min_c"],
            "I_max": p["I_max1"] if self.second_set else p["I_max"],
            "I_charge_manual": self.manual, "fact_Icharge": p["fact_Icharge"],
            "TempsCharge_ms": 0, "enab": 0, "U_reseau": p["U_reseau"],
            "nb_depassement_soft": 0, "nb_depassement_hard": 0,
            "Version": "x", "DateVersion": "x", "CarteVersion": "x",
        })

    async def get_params(self, _):
        return web.json_response(self.params)

    async def save(self, request):
        doc = await request.json()
        self.saves.append(doc)
        # ArduinoJson 6 : 16 octets par champ + copie de chaque clé.
        if sum(16 + len(k) + 1 for k in doc) > 512:
            return web.Response(status=400, text="Erreur JSON")
        ints = {"t_depassement": 15, "t_delay_boucle": 1000, "ecran_type": 0,
                "maxWhInput": 0, "DateHoraireDeFin": 0, "modeChargeDefaut": 0}
        floats = {"I_max": 16.0, "U_reseau": 230.0, "P_charge_min": 1300.0,
                  "P_charge_max": -500.0, "P_seuil_regul": 0.0, "fact_Icharge": 0.0,
                  "PAbonneReseau": 0.0, "I_min_c1": 0.0, "I_max1": 0.0, "I_charge_manual1": 0.0}
        for key, default in ints.items():
            v = doc.get(key)
            ok = isinstance(v, int) and -(2**31) <= v < 2**31
            self.params[key] = v if ok else default
        for key, default in floats.items():
            self.params[key] = doc.get(key, default)
        for key in ("I_min_c", "I_charge_manualDef", "bandeMorte"):
            self.params[key] = doc.get(key, self.params[key])
        return web.Response(text="ok")

    async def set_mode(self, request):
        mode = int(request.query["mode"])
        self.mode = mode if 0 <= mode <= 3 else 0
        return web.Response(text="ok")

    async def set_current(self, request):
        self.manual = float(request.query["amp"])
        return web.Response(text="ok")

    async def set_energie(self, request):
        self.params["maxWhInput"] = int(request.query["maxWh"])
        self.params["DateHoraireDeFin"] = int(request.query["dateFin"])
        return web.json_response({})

    async def actions(self, _):
        groups = [
            RS.join([str(n), f"a{n}", "On" if self.action_on(n) else "Off", str(self.force[n]), "0", ""])
            for n in self.plan
        ]
        return web.Response(text=GS.join(["", "UxIx2", "", str(len(groups)), *groups, ""]))

    def action_on(self, n):
        return self.force[n] > 0 or (self.plan[n] and self.force[n] == 0)

    async def force_action(self, request):
        n, force = int(request.query["NumAction"]), int(request.query["Force"])
        self.force[n] = force
        self.forced.append((n, force))
        return web.Response(text="Force")


@pytest.fixture
async def rms(hass, aiohttp_server, socket_enabled):
    fake = FakeRms()
    app = web.Application()
    app.router.add_get("/data", fake.data)
    app.router.add_get("/getParams", fake.get_params)
    app.router.add_post("/saveParams", fake.save)
    app.router.add_get("/setMode", fake.set_mode)
    app.router.add_get("/setCurrent", fake.set_current)
    app.router.add_get("/setEnergie", fake.set_energie)
    app.router.add_get("/ajax_etatActions", fake.actions)
    app.router.add_get("/ForceAction", fake.force_action)
    server = await aiohttp_server(app)
    fake.entry = MockConfigEntry(
        domain="ve_router", title="Borne",
        data={"name": "Borne", "host": f"{server.host}:{server.port}", "scan_interval": 60,
              "gpio14_action_number": 0, "gpio5_action_number": 0},
    )
    fake.entry.add_to_hass(hass)
    return fake


async def setup(hass, rms):
    assert await hass.config_entries.async_setup(rms.entry.entry_id)
    await hass.async_block_till_done()


def eid(hass, rms, domain, suffix):
    entity_id = er.async_get(hass).async_get_entity_id(
        domain, "ve_router", f"{rms.entry.entry_id}_{suffix}"
    )
    assert entity_id, f"{domain} {suffix} absent"
    return entity_id


async def set_number(hass, rms, suffix, value):
    entity_id = eid(hass, rms, "number", suffix)
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
    )


@pytest.mark.parametrize("key,value", [
    ("PAbonneReseau", 7700),
    ("bandeMorte", 60),
    ("I_charge_manualDef", 10),
    ("I_min_c", 7),
    ("t_depassement", 20),
])
async def test_changer_un_parametre_preserve_les_autres(hass, rms, key, value):
    await setup(hass, rms)
    before = dict(rms.params)
    await set_number(hass, rms, key, value)
    assert rms.params == {**before, key: value}


async def test_mode_au_demarrage(hass, rms):
    await setup(hass, rms)
    entity = eid(hass, rms, "select", "modeChargeDefaut")
    assert hass.states.get(entity).state == "Manuel"
    before = dict(rms.params)
    await hass.services.async_call(
        "select", "select_option", {"entity_id": entity, "option": "Semi-auto"}, blocking=True
    )
    assert rms.params == {**before, "modeChargeDefaut": 1}


async def test_rien_n_est_ecrit_si_un_parametre_manque(hass, rms):
    await setup(hass, rms)
    del rms.params["modeChargeDefaut"]
    with pytest.raises(HomeAssistantError):
        await set_number(hass, rms, "PAbonneReseau", 7700)
    assert rms.saves == []


async def test_limites_actives_du_second_jeu(hass, rms):
    rms.second_set = True
    await setup(hass, rms)
    assert hass.states.get(eid(hass, rms, "sensor", "I_max")).state == "16.0"
    assert hass.states.get(eid(hass, rms, "number", "manual_current")).attributes["max"] == 16
    assert hass.states.get(eid(hass, rms, "number", "I_max")).state == "30.0"


@pytest.mark.parametrize("option,mode", [("Auto", 0), ("Semi-auto", 1), ("Manuel", 2), ("Arrêt", 3)])
async def test_changement_de_mode(hass, rms, option, mode):
    await setup(hass, rms)
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": eid(hass, rms, "select", "mode_select"), "option": option}, blocking=True,
    )
    assert rms.mode == mode


async def test_action_non_configuree_indisponible(hass, rms):
    await setup(hass, rms)
    assert hass.states.get(eid(hass, rms, "switch", "gpio5_hchp")).state == "unavailable"


@pytest.mark.parametrize("value,expected", [(0, False), (1, False), (2, True)])
def test_heures_creuses_internes(value, expected):
    from types import SimpleNamespace

    from custom_components.ve_router.binary_sensor import VERouterInternalHCBinarySensor

    coordinator = SimpleNamespace(data={"enabIntHC": value})
    entry = SimpleNamespace(entry_id="x", title="x")
    assert VERouterInternalHCBinarySensor(coordinator, entry).is_on is expected


async def change_liaison(hass, rms, state):
    rms.state = state
    await hass.data["ve_router"][rms.entry.entry_id]["coordinator"].async_refresh()
    await hass.async_block_till_done()


@pytest.mark.parametrize("action,expected", [("auto", 0), ("arret", 3), ("none", 2)])
async def test_action_au_debranchement(hass, rms, action, expected):
    hass.config_entries.async_update_entry(rms.entry, options={"on_unplug_action": action})
    rms.state, rms.mode = "C", 2
    await setup(hass, rms)
    await change_liaison(hass, rms, "A")
    assert rms.mode == expected


async def test_le_branchement_ne_change_pas_le_mode(hass, rms):
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "select", "ve_router", f"{rms.entry.entry_id}_on_plug_action_select",
        config_entry=rms.entry,
    )
    hass.config_entries.async_update_entry(rms.entry, options={"on_plug_action": "auto"})
    await setup(hass, rms)
    assert registry.async_get(old.entity_id) is None
    assert "on_plug_action" not in rms.entry.options
    await change_liaison(hass, rms, "B")
    assert rms.mode == 3


async def test_un_defaut_n_est_pas_un_debranchement(hass, rms):
    hass.config_entries.async_update_entry(rms.entry, options={"on_unplug_action": "auto"})
    rms.state, rms.mode = "C", 2
    await setup(hass, rms)
    rms.mode = 3  # le RMS force l'Arrêt en défaut
    await change_liaison(hass, rms, "F")
    assert rms.mode == 3
    await change_liaison(hass, rms, "A")
    assert rms.mode == 0


def with_actions(hass, rms, **options):
    hass.config_entries.async_update_entry(
        rms.entry,
        data={**rms.entry.data, "gpio14_action_number": 2, "gpio5_action_number": 3},
        options={"hchp_intensity_source": "intensity1", **options},
    )


async def refresh(hass, rms):
    await hass.data["ve_router"][rms.entry.entry_id]["coordinator"].async_refresh()
    await hass.async_block_till_done()


async def test_utiliser_hc_est_retire(hass, rms):
    registry = er.async_get(hass)
    old = [
        registry.async_get_or_create(
            domain, "ve_router", f"{rms.entry.entry_id}_{suffix}", config_entry=rms.entry
        ).entity_id
        for domain, suffix in [("switch", "hc_enabled"), ("time", "hc_start_time"), ("time", "hc_end_time")]
    ]
    with_actions(hass, rms, hc_enabled=True, hc_start_time="00:00", hc_end_time="23:59")
    rms.state = "B"
    await setup(hass, rms)
    await refresh(hass, rms)
    assert [registry.async_get(e) for e in old] == [None] * 3
    assert dict(rms.entry.options) == {"hchp_intensity_source": "intensity1"}
    assert (rms.mode, rms.forced) == (3, [])


@pytest.mark.parametrize("mode", [0, 2])
async def test_la_programmation_du_rms_n_est_pas_touchee(hass, rms, mode):
    with_actions(hass, rms)
    rms.plan, rms.mode, rms.state = {2: True, 3: True}, mode, "C"
    await setup(hass, rms)
    await refresh(hass, rms)
    assert (rms.mode, rms.forced) == (mode, [])


async def test_le_forcage_du_gpio14_est_retire_hors_manuel(hass, rms):
    with_actions(hass, rms)
    rms.force[2], rms.mode = 100, 0
    await setup(hass, rms)
    await refresh(hass, rms)
    assert rms.force[2] == 0


@pytest.mark.parametrize("planned,force,expected", [
    (False, 100, 0), (True, 0, -480), (True, 100, -480), (False, 0, 0),
])
async def test_couper_hc(hass, rms, monkeypatch, planned, force, expected):
    async def no_wait(_):
        pass

    monkeypatch.setattr("custom_components.ve_router.gpio_logic.asyncio.sleep", no_wait)
    with_actions(hass, rms)
    rms.plan[3], rms.force[3], rms.mode = planned, force, 0
    await setup(hass, rms)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": eid(hass, rms, "switch", "gpio5_hchp")}, blocking=True
    )
    assert rms.force[3] == expected


@pytest.mark.parametrize("soc,state,expected", [("80", "C", -480), ("60", "C", 0), ("80", "A", 0)])
async def test_soc_cible_pendant_les_heures_creuses(hass, rms, soc, state, expected):
    hass.states.async_set("sensor.soc", soc)
    with_actions(hass, rms, soc_limit_enabled=True, target_soc=70, vehicle_soc_entity="sensor.soc")
    rms.plan, rms.mode, rms.state = {2: True, 3: True}, 0, state
    await setup(hass, rms)
    await refresh(hass, rms)
    assert (rms.mode, rms.force[3]) == (0, expected)


async def test_sortie_de_manuel_ne_change_pas_le_courant_de_nuit(hass, rms):
    with_actions(hass, rms)
    rms.plan, rms.mode, rms.manual = {2: True, 3: True}, 2, 30.0
    await setup(hass, rms)
    await refresh(hass, rms)
    rms.mode = 0
    await refresh(hass, rms)
    assert rms.manual == 30.0
    # Fin des heures creuses : le premier jeu revient, puis est ramené au minimum.
    rms.plan, rms.manual = {2: False, 3: False}, 16.0
    await refresh(hass, rms)
    assert rms.manual == 6.0


async def test_la_ressource_de_l_ancienne_carte_est_retiree(hass, rms):
    from types import SimpleNamespace

    from homeassistant.components.lovelace.dashboard import LovelaceStorage
    from homeassistant.components.lovelace.resources import ResourceStorageCollection

    resources = ResourceStorageCollection(hass, LovelaceStorage(hass, None))
    await resources.async_get_info()
    for url in ("/ve_router/frontend/rms-ve-card.js?v=0.13.0", "/hacsfiles/autre.js"):
        await resources.async_create_item({"res_type": "module", "url": url})
    hass.config.components.add("lovelace")
    hass.data["lovelace"] = SimpleNamespace(resources=resources)
    await setup(hass, rms)
    assert [item["url"] for item in resources.async_items()] == ["/hacsfiles/autre.js"]
