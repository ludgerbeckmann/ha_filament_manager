"""Keep the inventory in step with what the AMS reports (optional "AMS comparison").

The AMS knows which spool sits in which slot - at least for spools with an
RFID tag (original Bambu spools). With the comparison switched on:

* a spool that is known by its RFID follows its slot: it is put into the slot it
  now sits in, wherever the user moved it (also into another AMS);
* a spool that is not known yet is taken over: a free spool in the boxes that fits
  (maker Bambu Lab, same material and colour) is bound to the RFID, otherwise a
  new spool is created from the tray data in the box for the AMS;
* a slot that stays empty releases its spool.

Spools without RFID cannot be recognised and are only ever changed by hand. The
remaining amount of an assigned spool is followed by the AMS coupling (ams.py),
a new spool starts with the amount the AMS reports.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .ams import AmsTracker, read_slot, slot_entities
from .const import COLOR_OPTIONS, CONF_COLOR, CONF_MANUFACTURER, CONF_MATERIAL, CONF_VARIANT, DOMAIN, MATERIAL_OPTIONS, VARIANT_OPTIONS
from .choices import suggest_name
from .store import FilamentError, FilamentManager, Spool

_LOGGER = logging.getLogger(__name__)

SETTLE_SECONDS = 3  # several slot updates come in a burst
START_DELAY = 20  # the slot sensors need a moment after a start
EMPTY_GRACE = 60  # a slot is empty for a moment while the filament is changed or pulled back
AMS_BOX_NAME = "AMS"
BAMBU = "Bambu Lab"

# Approximate colours of the colour choices, to name the colour of a tray.
_COLOR_RGB: dict[str, tuple[int, int, int]] = {
    "Schwarz": (0, 0, 0),
    "Weiß": (255, 255, 255),
    "Grau": (128, 128, 128),
    "Silber": (192, 192, 192),
    "Rot": (220, 30, 30),
    "Blau": (42, 69, 192),
    "Himmelblau": (79, 195, 247),
    "Grün": (67, 160, 71),
    "Meeresgrün": (46, 139, 87),
    "Gelb": (253, 216, 53),
    "Orange": (251, 140, 0),
    "Lila": (142, 36, 170),
    "Pink": (216, 27, 96),
    "Braun": (109, 76, 65),
    "Holzfarbe": (193, 154, 107),
    "Beige": (232, 220, 196),
    "Cyan": (0, 188, 212),
    "Magenta": (212, 24, 154),
    "Gold": (201, 162, 39),
}

# Keywords of a tray's sub-brand ("PLA Matte", "PETG HF") -> variant.
_VARIANT_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("BASIC", "Basic"),
    ("MATTE", "Matte"),
    ("SILK", "Silk"),
    ("METAL", "Metallic"),
    ("GALAXY", "Galaxy"),
    ("SPARKLE", "Sparkle"),
    ("MARBLE", "Marble"),
    ("GLOW", "Glow"),
    ("WOOD", "Wood"),
    ("TOUGH", "Tough"),
    ("PRO", "Pro"),
    ("HF", "HF (High Flow)"),
)


def color_name(value: Any) -> str:
    """The colour choice that is closest to a tray colour ("#RRGGBB" or "RRGGBBAA")."""
    text = str(value or "").lstrip("#")
    try:
        red, green, blue = (int(text[index : index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        return COLOR_OPTIONS[-1]  # "Sonstige"
    return min(
        _COLOR_RGB,
        key=lambda name: sum((a - b) ** 2 for a, b in zip(_COLOR_RGB[name], (red, green, blue), strict=True)),
    )


def material_of(attrs: dict[str, Any]) -> tuple[str, str]:
    """(material, variant) of a tray from its type ("PLA", "PETG-CF", "PA6-CF") and sub-brand ("PLA Matte")."""
    kind = str(attrs.get("type") or "").strip().upper()
    base, _, suffix = kind.partition("-")
    if base.startswith("PA"):
        base = "NYLON"
    elif base == "PET":
        base = "PETG"
    material = next((option for option in MATERIAL_OPTIONS if option.upper() == base), "Sonstiges")
    variant = ""
    if suffix.startswith("CF"):
        variant = "CF (Kohlefaser)"
    elif suffix.startswith("GF"):
        variant = "GF (Glasfaser)"
    else:
        words = str(attrs.get("sub_brands") or "").upper().split()
        variant = next((name for keyword, name in _VARIANT_KEYWORDS if keyword in words), "")
    return material, variant if variant in VARIANT_OPTIONS else ""


class AmsSync:
    """Compares the AMS slots with the spools and brings them in step."""

    def __init__(self, hass: HomeAssistant, manager: FilamentManager, ams: AmsTracker) -> None:
        self._hass = hass
        self._manager = manager
        self._ams = ams
        self._store: Store[dict[str, str]] = Store(hass, 1, f"{DOMAIN}.ams_sync")
        self._rfids: dict[str, str] = {}  # RFID -> spool id
        self._empty_since: dict[str, datetime] = {}
        self._unsubscribe: CALLBACK_TYPE | None = None
        self._tracked: tuple[str, ...] = ()
        self._timer: CALLBACK_TYPE | None = None
        self._busy = False

    async def async_start(self) -> None:
        """Load the RFIDs that are known, then follow the slots (if switched on)."""
        self._rfids = await self._store.async_load() or {}
        self.reconfigure(delay=START_DELAY)

    @callback
    def async_stop(self) -> None:
        """Stop following the slots."""
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        if self._timer is not None:
            self._timer()
            self._timer = None
        self._tracked = ()

    @callback
    def reconfigure(self, delay: float = SETTLE_SECONDS) -> None:
        """Follow the slots while the comparison is on; compare once when it is switched on."""
        if not self._manager.ams_settings.enabled:
            self.async_stop()
            return
        tracked = tuple(slot_entities(self._hass))
        if tracked != self._tracked:
            if self._unsubscribe is not None:
                self._unsubscribe()
                self._unsubscribe = None
            if tracked:
                self._unsubscribe = async_track_state_change_event(self._hass, list(tracked), self._schedule)
            self._tracked = tracked
        self._schedule(None, delay)

    @callback
    def _schedule(self, _event: Any = None, delay: float = SETTLE_SECONDS) -> None:
        if self._busy:
            return  # our own changes must not start another comparison
        if self._timer is not None:
            self._timer()
        self._timer = async_call_later(self._hass, delay, self._run)

    # ---------------------------------------------------------------- compare

    @callback
    def _run(self, _now: Any = None) -> None:
        self._timer = None
        manager = self._manager
        if not manager.ams_settings.enabled:
            return
        self._busy = True
        try:
            changed = self._compare()
        finally:
            self._busy = False
        if changed:
            self._hass.async_create_task(self._store.async_save(dict(self._rfids)))

    def _compare(self) -> bool:
        manager = self._manager
        now = dt_util.utcnow()
        changed = False
        # What the AMS coupling has learned for manually assigned spools is known from now on, too.
        for spool in manager.spools.values():
            if spool.ams_slot and (rfid := self._ams.learned_rfid(spool.id)) and self._rfids.get(rfid) != spool.id:
                self._rfids[rfid] = spool.id
                changed = True
        for rfid in [key for key, spool_id in self._rfids.items() if spool_id not in manager.spools]:
            del self._rfids[rfid]
            changed = True

        wait = False
        for entity_id in slot_entities(self._hass):
            status = read_slot(self._hass, entity_id)
            if not status.available:
                continue
            holder = next((spool for spool in manager.spools.values() if spool.ams_slot == entity_id), None)
            if not status.loaded:
                if holder is None:
                    self._empty_since.pop(entity_id, None)
                    continue
                since = self._empty_since.setdefault(entity_id, now)
                if now - since >= timedelta(seconds=EMPTY_GRACE):
                    manager.assign_slot(holder.id, None)
                    del self._empty_since[entity_id]
                else:
                    wait = True
                continue
            self._empty_since.pop(entity_id, None)
            if status.rfid is None:
                continue  # without RFID the spool cannot be recognised

            spool = manager.spools.get(self._rfids.get(status.rfid, ""))
            if spool is None or spool.sealed:
                spool = self._bind_or_create(entity_id, status.rfid, status.remain)
                if spool is None:
                    continue
                self._rfids[status.rfid] = spool.id
                changed = True
            if spool.ams_slot != entity_id:
                manager.assign_slot(spool.id, entity_id)
        if wait:
            self._timer = async_call_later(self._hass, EMPTY_GRACE + 1, self._run)
        return changed

    def _bind_or_create(self, entity_id: str, rfid: str, remain: int | None) -> Spool | None:
        """The spool for a new RFID: a free matching one from the boxes, else a new one."""
        manager = self._manager
        attrs = self._hass.states.get(entity_id).attributes  # type: ignore[union-attr]
        material, variant = material_of(attrs)
        color = color_name(attrs.get("color"))
        taken = set(self._rfids.values())
        candidates = [
            spool
            for spool in manager.spools.values()
            if not spool.sealed
            and spool.ams_slot is None
            and spool.id not in taken
            and spool.manufacturer == BAMBU
            and spool.material == material
            and spool.color == color
        ]
        if len(candidates) == 1:
            return candidates[0]

        try:
            box_id = self._target_box()
            total = 1000
            weight = attrs.get("tray_weight")
            if isinstance(weight, (int, float)) or (isinstance(weight, str) and weight.isdigit()):
                total = float(weight) or 1000
            return manager.add_spool(
                name=suggest_name(
                    {CONF_MANUFACTURER: BAMBU, CONF_MATERIAL: material, CONF_VARIANT: variant, CONF_COLOR: color}
                ),
                material=material,
                color=color,
                box_id=box_id,
                manufacturer=BAMBU,
                variant=variant,
                total_weight=total,
                remaining_weight=round(total * remain / 100) if remain is not None else total,
            )
        except FilamentError as err:
            _LOGGER.warning("A spool of the AMS (%s) could not be taken over: %s", entity_id, err)
            return None

    def _target_box(self) -> str:
        manager = self._manager
        box_id = manager.ams_settings.box
        if box_id in manager.boxes:
            return box_id  # type: ignore[return-value]
        for box in manager.boxes.values():
            if box.name == AMS_BOX_NAME:
                return box.id
        return manager.add_box(AMS_BOX_NAME).id
