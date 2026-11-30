"""Remember the last known state of the AMS trays and their climate sensors.

While the printer is switched off or Home Assistant has just started, the
sensors of the Bambu Lab integration are "unavailable". The card then shows
what the AMS reported last instead of empty slots. Only what the sensors say
is remembered (not the inventory), and it is saved across restarts.
"""
from __future__ import annotations

from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store

from .ams import ams_units, slot_entities
from .const import DOMAIN, SIGNAL_SNAPSHOT_DIRTY

SAVE_DELAY = 5
_TRAY_ATTRIBUTES = ("type", "sub_brands", "color", "remain")


class AmsMemory:
    """The last values the AMS sensors reported."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[dict[str, dict[str, Any]]] = Store(hass, 1, f"{DOMAIN}.ams_last")
        self._data: dict[str, dict[str, Any]] = {"trays": {}, "climate": {}}
        self._unsubscribe: CALLBACK_TYPE | None = None
        self._tracked: tuple[str, ...] = ()
        self._trays: set[str] = set()

    async def async_start(self) -> None:
        """Load what was remembered, then follow the sensors."""
        loaded = await self._store.async_load() or {}
        self._data = {"trays": dict(loaded.get("trays", {})), "climate": dict(loaded.get("climate", {}))}
        self.reconfigure()

    @callback
    def async_stop(self) -> None:
        """Stop following the sensors."""
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self._tracked = ()

    @callback
    def reconfigure(self) -> None:
        """Follow the current tray and climate sensors and note what they say now."""
        trays = slot_entities(self._hass)
        climate = [
            entity_id
            for unit in ams_units(self._hass)
            for entity_id in (unit["humidity_entity"], unit["temperature_entity"])
            if entity_id
        ]
        tracked = tuple(sorted({*trays, *climate}))
        if tracked != self._tracked:
            if self._unsubscribe is not None:
                self._unsubscribe()
                self._unsubscribe = None
            if tracked:
                self._unsubscribe = async_track_state_change_event(self._hass, list(tracked), self._handle_event)
            self._tracked = tracked
        self._trays = set(trays)
        if any(self._remember(entity_id) for entity_id in tracked):
            self._changed()

    # --------------------------------------------------------------- queries

    def tray(self, entity_id: str) -> dict[str, Any] | None:
        """What the tray reported last (name, type, colour, remaining percentage, empty), if ever."""
        return self._data["trays"].get(entity_id)

    def climate(self, entity_id: str | None) -> dict[str, Any] | None:
        """The last value of a humidity or temperature sensor ({"value", "unit"}), if ever."""
        return self._data["climate"].get(entity_id) if entity_id else None

    # ---------------------------------------------------------------- follow

    @callback
    def _handle_event(self, event: Event) -> None:
        if self._remember(event.data["entity_id"]):
            self._changed()

    def _remember(self, entity_id: str) -> bool:
        """Note what a sensor says (unless it is unavailable); True when that is something new."""
        state = self._hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return False
        if entity_id in self._trays:
            attrs = state.attributes
            record: dict[str, Any] = {
                "name": attrs.get("name") or "",
                "empty": bool(attrs.get("empty")),
                **{key: attrs.get(key) for key in _TRAY_ATTRIBUTES},
            }
            table = self._data["trays"]
        else:
            record = {"value": state.state, "unit": state.attributes.get("unit_of_measurement")}
            table = self._data["climate"]
        if table.get(entity_id) == record:
            return False
        table[entity_id] = record
        return True

    @callback
    def _changed(self) -> None:
        self._store.async_delay_save(lambda: self._data, SAVE_DELAY)
        async_dispatcher_send(self._hass, SIGNAL_SNAPSHOT_DIRTY)

    async def async_flush(self) -> None:
        """Write what was remembered now (before an unload)."""
        await self._store.async_save(self._data)
