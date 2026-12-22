"""Engine-independent capabilities attached to placed instances."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Component:
    action: str
    trigger: str
    geometry: bool = False
    consume: bool = False


COMPONENTS = {
    "Destination": Component("reach", "enter"),
    "Interactable": Component("interact", "use", geometry=True),
    "Pickup": Component("pickup", "use", geometry=True, consume=True),
}


def capabilities(item):
    """An explicit component list restricts the legacy geometry-based defaults."""
    available = {name for name, c in COMPONENTS.items()
                 if not c.geometry or (item.get("instance_objects") and item["type"] != "player_spawn")}
    if "components" not in item:
        return available
    requested = item["components"]
    if (not isinstance(requested, list) or not all(isinstance(n, str) for n in requested)
            or len(set(requested)) != len(requested) or not set(requested) <= available):
        raise ValueError(f"Unknown, duplicate or unsupported components for {item['id']}")
    return set(requested)


def registry(items):
    result = {}
    for item in items:
        key = item["id"]
        if key in result:
            raise ValueError(f"Duplicate entity: {key}")
        result[key] = {COMPONENTS[name].action: name for name in sorted(capabilities(item))}
    return result
