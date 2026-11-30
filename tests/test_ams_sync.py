"""The AMS comparison (spools follow the AMS) and the memory of the last AMS state."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.ha_filament_manager.ams_sync import color_name, material_of
from custom_components.ha_filament_manager.const import DOMAIN

from .common import setup_inventory
from .test_ams import RFID_A, RFID_B, SLOT, SLOT2, register_slot


def set_tray(hass: HomeAssistant, entity_id: str = SLOT, *, rfid: str | None = RFID_A, remain: int = 80, **extra) -> None:
    attrs = {
        "empty": False,
        "unknown": False,
        "tray_uuid": rfid or "0" * 32,
        "tag_uid": "1234567890ABCDEF" if rfid else "0" * 16,
        "remain": remain,
        "type": "PLA",
        "sub_brands": "PLA Matte",
        "color": "#FFFFFFFF",
        "name": "Bambu PLA Matte",
        "active": False,
        **extra,
    }
    hass.states.async_set(entity_id, "Bambu PLA Matte", attrs)


def set_empty(hass: HomeAssistant, entity_id: str = SLOT) -> None:
    hass.states.async_set(entity_id, "Empty", {"empty": True, "unknown": False})


async def settle(hass: HomeAssistant, freezer, seconds: float = 4) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def setup_comparison(hass: HomeAssistant):
    """The inventory with the two AMS slots registered (their states are set by the test, then the comparison is switched on)."""
    register_slot(hass, SLOT, "P1S_0309_AMS_1_tray_1")
    register_slot(hass, SLOT2, "P1S_0309_AMS_1_tray_2")
    _, runtime = await setup_inventory(hass)
    return runtime


def test_trays_are_named_the_way_the_inventory_names_things() -> None:
    assert material_of({"type": "PETG-CF", "sub_brands": "PETG-CF"}) == ("PETG", "CF (Kohlefaser)")
    assert material_of({"type": "PLA", "sub_brands": "PLA Matte"}) == ("PLA", "Matte")
    assert material_of({"type": "PA6-CF"}) == ("Nylon", "CF (Kohlefaser)")
    assert material_of({"type": "PLA", "sub_brands": "PLA Basic"}) == ("PLA", "Basic")
    assert material_of({"type": "XYZ"}) == ("Sonstiges", "")
    assert color_name("#FFFFFFFF") == "Weiß" and color_name("E53935FF") == "Rot" and color_name(None) == "Sonstige"


async def test_a_spool_found_in_the_ams_is_taken_over(hass: HomeAssistant, freezer) -> None:
    runtime = await setup_comparison(hass)
    set_tray(hass, remain=80)
    runtime.manager.set_ams_settings(enabled=True)
    await settle(hass, freezer)

    (box,) = runtime.manager.boxes.values()
    (spool,) = runtime.manager.spools.values()
    assert box.name == "AMS" and spool.box_id == box.id
    assert (spool.manufacturer, spool.material, spool.variant, spool.color) == ("Bambu Lab", "PLA", "Matte", "Weiß")
    assert spool.name == "Bambu Lab PLA Matte Weiß"
    assert spool.remaining_weight == 800 and spool.ams_slot == SLOT

    await settle(hass, freezer)  # nothing is created twice
    assert len(runtime.manager.spools) == 1


async def test_nothing_happens_while_the_comparison_is_off(hass: HomeAssistant, freezer) -> None:
    runtime = await setup_comparison(hass)
    set_tray(hass)
    await settle(hass, freezer, 30)
    assert not runtime.manager.spools and not runtime.manager.boxes


async def test_a_free_spool_that_fits_is_bound_instead_of_a_new_one(hass: HomeAssistant, freezer) -> None:
    runtime = await setup_comparison(hass)
    set_tray(hass)
    manager = runtime.manager
    box = manager.add_box("Meine Box")
    mine = manager.add_spool(
        name="Bambu PLA Matte Weiß", material="PLA", color="Weiß", manufacturer="Bambu Lab", variant="Matte", box_id=box.id
    )
    other = manager.add_spool(name="Elegoo PLA Weiß", material="PLA", color="Weiß", manufacturer="Elegoo", box_id=box.id)
    manager.set_ams_settings(enabled=True)
    await settle(hass, freezer)

    assert len(manager.spools) == 2 and len(manager.boxes) == 1
    assert manager.spools[mine.id].ams_slot == SLOT and manager.spools[other.id].ams_slot is None


async def test_a_known_spool_follows_it_to_another_slot(hass: HomeAssistant, freezer) -> None:
    runtime = await setup_comparison(hass)
    set_tray(hass, SLOT, rfid=RFID_A)
    runtime.manager.set_ams_settings(enabled=True)
    await settle(hass, freezer)
    (spool,) = runtime.manager.spools.values()
    assert spool.ams_slot == SLOT

    set_empty(hass, SLOT)  # the spool is moved to the second slot
    set_tray(hass, SLOT2, rfid=RFID_A)
    await settle(hass, freezer)
    assert len(runtime.manager.spools) == 1 and spool.ams_slot == SLOT2

    set_tray(hass, SLOT, rfid=RFID_B)  # a different spool goes into the first slot
    await settle(hass, freezer)
    assert len(runtime.manager.spools) == 2
    assert {s.ams_slot for s in runtime.manager.spools.values()} == {SLOT, SLOT2}


async def test_an_empty_slot_releases_its_spool_after_a_while(hass: HomeAssistant, freezer) -> None:
    runtime = await setup_comparison(hass)
    set_tray(hass, SLOT, rfid=RFID_A)
    runtime.manager.set_ams_settings(enabled=True)
    await settle(hass, freezer)
    (spool,) = runtime.manager.spools.values()

    set_empty(hass, SLOT)
    await settle(hass, freezer, 10)
    assert spool.ams_slot == SLOT  # filament changes leave the slot empty for a moment
    await settle(hass, freezer, 61)
    assert spool.ams_slot is None


async def test_an_unreachable_printer_changes_nothing(hass: HomeAssistant, freezer) -> None:
    runtime = await setup_comparison(hass)
    set_tray(hass, SLOT, rfid=RFID_A)
    runtime.manager.set_ams_settings(enabled=True)
    await settle(hass, freezer)
    (spool,) = runtime.manager.spools.values()

    hass.states.async_set(SLOT, "unavailable")
    await settle(hass, freezer, 120)
    assert spool.ams_slot == SLOT and len(runtime.manager.spools) == 1


async def test_the_last_known_state_is_shown_while_the_printer_is_unreachable(hass: HomeAssistant, hass_ws_client) -> None:
    runtime = await setup_comparison(hass)
    set_tray(hass, SLOT, rfid=None, remain=42, color="#E53935FF", type="PETG", name="Mein PETG")
    await hass.async_block_till_done()

    hass.states.async_set(SLOT, "unavailable")
    await hass.async_block_till_done()
    assert runtime.ams_memory.tray(SLOT)["remain"] == 42  # remembered before it went away

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]
    snapshot = (await client.receive_json())["event"]
    assert snapshot["ams_sync"] == {"enabled": False, "box": None}
    unit = next(unit for unit in snapshot["ams"] if any(slot["entity_id"] == SLOT for slot in unit["slots"]))
    slot = next(slot for slot in unit["slots"] if slot["entity_id"] == SLOT)
    assert slot["last"]["name"] == "Mein PETG" and slot["last"]["remain"] == 42 and slot["last"]["color"] == "#E53935FF"


async def test_the_comparison_is_set_with_a_service(hass: HomeAssistant) -> None:
    runtime = await setup_comparison(hass)
    box = runtime.manager.add_box("Ziel")
    await hass.services.async_call(DOMAIN, "set_ams_sync", {"enabled": True, "box": box.id}, blocking=True)
    assert runtime.manager.ams_settings.enabled and runtime.manager.ams_settings.box == box.id
    await hass.services.async_call(DOMAIN, "set_ams_sync", {"box": ""}, blocking=True)
    assert runtime.manager.ams_settings.enabled and runtime.manager.ams_settings.box is None
