"""Shared configuration keys and effect names."""

DOMAIN = "lightflow"
MANAGE_GROUPS = "manage_zigbee_groups"
OPTIMIZE_GROUPS = "optimize_zigbee_groups"
CONF_MEMBERS = "members"
CONF_HIDE_MEMBERS = "hide_members"
CONF_HIDDEN_MEMBER_IDS = "hidden_member_ids"
CONF_RAW_NAMES = "raw_names"
CONF_MAPPINGS = "mappings"
CONF_DEFAULT_TRANSITION = "default_transition"
CONF_FADE_LIMIT = "fade_limit"
CONF_JOIN_TIME = "join_time"
CONF_CIRCADIAN = "circadian"
CONF_DIM_TO_WARM = "dim_to_warm"
CONF_WEIGHTS = "weights"
CONF_OVERLAP = "overlap"
DEFAULT_TRANSITION = 1
DEFAULT_FADE_LIMIT = 60
DEFAULT_JOIN_TIME = 0.5

SCENES = ("breathe", "spectrum")
PULSE = "warm_double_pulse"

HUB = "hub"
COMPOSITE = "composite"


def wrapper_id(entry_id: str, member: str) -> str:
    return f"{entry_id}:{member}"
