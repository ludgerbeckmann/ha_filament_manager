"""Constants for the Filament Manager integration."""
from __future__ import annotations

from typing import Final

DOMAIN: Final = "ha_filament_manager"

CONF_NAME: Final = "name"
CONF_MATERIAL: Final = "material"
CONF_VARIANT: Final = "variant"
CONF_COLOR: Final = "color"
CONF_MANUFACTURER: Final = "manufacturer"
CONF_DIAMETER: Final = "diameter"
CONF_TOTAL_WEIGHT: Final = "total_weight"
CONF_INITIAL_REMAINING_WEIGHT: Final = "initial_remaining_weight"
CONF_HUMIDITY_SENSOR: Final = "humidity_sensor"
CONF_HUMIDITY_MAX: Final = "humidity_max"
CONF_HUMIDITY_DELAY: Final = "humidity_delay"
CONF_LOW_STOCK_THRESHOLD: Final = "low_stock_threshold"
CONF_NOTIFY_TARGETS: Final = "notify_targets"
CONF_PERSISTENT_NOTIFICATION: Final = "persistent_notification"
# Optional upper limit on the number of spools in a hub (empty = unlimited).
CONF_SPOOL_LIMIT: Final = "spool_limit"
# A spool's AMS slot: a tray sensor of the Bambu Lab printer integration (ha-bambulab).
CONF_AMS_SLOT: Final = "ams_slot"
# Bambu cloud account (a config entry of its own, next to the hubs)
CONF_CLOUD: Final = "cloud"
CONF_CLOUD_REGION: Final = "region"
CONF_CLOUD_EMAIL: Final = "email"
CONF_CLOUD_TOKEN: Final = "token"
CONF_CLOUD_SPOOL: Final = "cloud_spool"
CONF_CLOUD_SYNC: Final = "cloud_sync_remaining"
CLOUD_REGIONS: Final = ["global", "china"]
CLOUD_SCAN_MINUTES: Final = 30
SIGNAL_CLOUD_UPDATED: Final = f"{DOMAIN}_cloud_updated"

CONF_AMS_SYNC: Final = "ams_sync_remaining"

# Only used to read the data of versions before 1.0, where a config entry was
# a box and every spool a subentry (see migrate.py).
SUBENTRY_TYPE_SPOOL: Final = "spool"
SUBENTRY_TYPE_BOX: Final = "box"
CONF_MAIN: Final = "main"

DEFAULT_TOTAL_WEIGHT: Final = 1000
DEFAULT_HUMIDITY_MAX: Final = 40
DEFAULT_HUMIDITY_DELAY: Final = 30
DEFAULT_MATERIAL: Final = "PETG"
DEFAULT_DIAMETER: Final = "1.75"

# The kind of a material: PLA Matte, PETG-CF, ... The base material (PLA, PETG) decides
# humidity limits and weights; the variant is only a label.
VARIANT_OPTIONS: Final[list[str]] = [
    "Basic",
    "Matte",
    "Silk",
    "Plus (+)",
    "Pro",
    "HF (High Flow)",
    "Tough",
    "CF (Kohlefaser)",
    "GF (Glasfaser)",
    "Galaxy",
    "Sparkle",
    "Marble",
    "Metallic",
    "Glow",
    "Wood",
    "Sonstige",
]

MATERIAL_OPTIONS: Final[list[str]] = [
    "PLA",
    "PETG",
    "ABS",
    "ASA",
    "TPU",
    "PC",
    "Nylon",
    "PVA",
    "HIPS",
    "Sonstiges",
]

COLOR_OPTIONS: Final[list[str]] = [
    "Schwarz",
    "Weiß",
    "Grau",
    "Silber",
    "Rot",
    "Blau",
    "Himmelblau",
    "Grün",
    "Meeresgrün",
    "Gelb",
    "Orange",
    "Lila",
    "Pink",
    "Braun",
    "Holzfarbe",
    "Beige",
    "Cyan",
    "Magenta",
    "Transparent",
    "Gold",
    "Sonstige",
]

MANUFACTURER_OPTIONS: Final[list[str]] = [
    "Prusament",
    "Bambu Lab",
    "eSUN",
    "SUNLU",
    "Polymaker",
    "Overture",
    "Devil Design",
    "Extrudr",
    "Fillamentum",
    "Formfutura",
    "ColorFabb",
    "3DJake",
    "Das Filament",
    "Elegoo",
    "Anycubic",
    "BIQU",
    "Sonstiges",
]

DIAMETER_OPTIONS: Final[list[dict[str, str]]] = [
    {"value": "1.75", "label": "1.75 mm"},
    {"value": "2.85", "label": "2.85 mm"},
]

# Total-weight suggestions, most specific match wins:
#   1. MANUFACTURER_MATERIAL_WEIGHTS[manufacturer][material]
#   2. MATERIAL_DEFAULT_WEIGHTS[material]
#   3. DEFAULT_TOTAL_WEIGHT
#
# MANUFACTURER_MATERIAL_WEIGHTS starts empty on purpose: real per-manufacturer
# spool weights vary by product line and change over time, so it should only
# ever contain values someone has actually verified (e.g. from their own
# spools) - add entries as you confirm them, in grams:
#   "Bambu Lab": {"PLA": 1000},
MANUFACTURER_MATERIAL_WEIGHTS: Final[dict[str, dict[str, int]]] = {}

# Material-only fallback for well-documented, brand-independent industry
# conventions: flexible (TPU) and water-soluble support material (PVA) are
# commonly sold in smaller spools than the standard 1000 g across most
# manufacturers, due to higher cost and printing difficulty. Not a guarantee
# for any specific product - MANUFACTURER_MATERIAL_WEIGHTS above always wins
# when a real value is known.
MATERIAL_DEFAULT_WEIGHTS: Final[dict[str, int]] = {
    "TPU": 500,
    "PVA": 500,
}


def suggested_total_weight(manufacturer: str | None, material: str | None) -> int:
    """Suggest a spool's total weight from its manufacturer and material."""
    manufacturer = (manufacturer or "").strip()
    material = (material or "").strip()
    if manufacturer and material:
        weight = MANUFACTURER_MATERIAL_WEIGHTS.get(manufacturer, {}).get(material)
        if weight is not None:
            return weight
    if material in MATERIAL_DEFAULT_WEIGHTS:
        return MATERIAL_DEFAULT_WEIGHTS[material]
    return DEFAULT_TOTAL_WEIGHT


# Suggested maximum relative humidity (%) per material, i.e. the value above
# which storing that filament becomes a problem. Rules of thumb from common
# manufacturer guidance: hygroscopic materials (Nylon, PVA) need to be kept
# far drier than PLA/ABS. Only a suggestion - always freely adjustable, and
# a specific manufacturer's datasheet takes precedence.
MATERIAL_HUMIDITY_MAX: Final[dict[str, int]] = {
    "PLA": 50,
    "ABS": 50,
    "ASA": 50,
    "HIPS": 50,
    "PETG": 40,
    "TPU": 30,
    "PC": 30,
    "Nylon": 20,
    "PVA": 20,
}


def suggested_humidity_max(material: str | None) -> int:
    """Suggest a maximum humidity threshold (%) for a filament material."""
    return MATERIAL_HUMIDITY_MAX.get((material or "").strip(), DEFAULT_HUMIDITY_MAX)


# Suggested grace period (minutes) the humidity has to stay above the limit
# before the alert fires, per material. Filament absorbs moisture over hours
# to days, so a short spike (opening the box, swapping a spool) is harmless;
# the more hygroscopic the material, the sooner it should be flagged.
MATERIAL_HUMIDITY_DELAY: Final[dict[str, int]] = {
    "PLA": 60,
    "ABS": 60,
    "ASA": 60,
    "HIPS": 60,
    "PETG": 30,
    "TPU": 20,
    "PC": 20,
    "Nylon": 10,
    "PVA": 10,
}


def suggested_humidity_delay(material: str | None) -> int:
    """Suggest how many minutes humidity must stay too high before alerting."""
    return MATERIAL_HUMIDITY_DELAY.get((material or "").strip(), DEFAULT_HUMIDITY_DELAY)


SERVICE_CONSUME_FILAMENT: Final = "consume_filament"
SERVICE_REFILL_SPOOL: Final = "refill_spool"
SERVICE_LOAD_SPOOL: Final = "load_spool"
SERVICE_UPDATE_SPOOL: Final = "update_spool"
SERVICE_OPEN_SPOOL: Final = "open_spool"
SERVICE_SET_PRINT_NOTIFICATION: Final = "set_print_notification"
SERVICE_TEST_PRINT_NOTIFICATION: Final = "test_print_notification"
SERVICE_SET_ALERT_NOTIFICATIONS: Final = "set_alert_notifications"
SERVICE_SET_AMS_SYNC: Final = "set_ams_sync"
SERVICE_ADD_BOX: Final = "add_box"
SERVICE_UPDATE_BOX: Final = "update_box"
SERVICE_REMOVE_BOX: Final = "remove_box"
SERVICE_UNLOAD_SPOOL: Final = "unload_spool"
SERVICE_MOVE_SPOOL: Final = "move_spool"
SERVICE_ADD_SPOOL: Final = "add_spool"
SERVICE_REMOVE_SPOOL: Final = "remove_spool"

ATTR_AMOUNT: Final = "amount"

CARD_FILENAME: Final = "filament-manager-card.js"
CARD_URL_PATH: Final = f"/{DOMAIN}_files/{CARD_FILENAME}"
# Bump whenever the card's JS changes, to bust browser caching of the
# static file (independent of the integration's own manifest version).
CARD_VERSION: Final = "34"


SIGNAL_SNAPSHOT_DIRTY: Final = f"{DOMAIN}_snapshot_dirty"
# Some spool's AMS state changed (the cloud comparison may find a match then).
SIGNAL_AMS_ANY: Final = f"{DOMAIN}_ams_any"


def signal_box_updated(box_id: str) -> str:
    """Return the dispatcher signal name for changes of a box."""
    return f"{DOMAIN}_box_{box_id}_updated"


def signal_ams_updated(subentry_id: str) -> str:
    """Return the dispatcher signal name for changes of a spool's AMS slot state."""
    return f"{DOMAIN}_{subentry_id}_ams_updated"


def signal_ams_remaining(subentry_id: str) -> str:
    """Return the dispatcher signal name for a new AMS remaining percentage of a spool."""
    return f"{DOMAIN}_{subentry_id}_ams_remaining"


def signal_spool_updated(subentry_id: str) -> str:
    """Return the dispatcher signal name used for a spool's live updates."""
    return f"{DOMAIN}_{subentry_id}_updated"


def signal_cloud_remaining(subentry_id: str) -> str:
    """Return the dispatcher signal name for a new cloud remaining percentage of a spool."""
    return f"{DOMAIN}_{subentry_id}_cloud_remaining"


def signal_cloud_matched(subentry_id: str) -> str:
    """Return the dispatcher signal name for changes of a spool's matched cloud spool."""
    return f"{DOMAIN}_{subentry_id}_cloud_matched"
