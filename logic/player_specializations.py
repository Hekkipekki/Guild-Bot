import config


def spec_roles(wow_class: str, spec: str) -> tuple[str, ...]:
    roles = config.CLASS_SPECS.get(wow_class, {}).get(spec, ())
    return (roles,) if isinstance(roles, str) else roles


def spec_choices(wow_class: str) -> list[tuple[str, str]]:
    return [
        (spec, role)
        for spec in config.CLASS_SPECS.get(wow_class, {})
        for role in spec_roles(wow_class, spec)
    ]


def canonical_spec(spec: str) -> str:
    if spec in ("Guardian", "Feral"):
        return config.FERAL_DRUID
    return spec


def normalize_player_spec(entry: dict) -> dict:
    spec = entry.get("spec")
    if entry.get("class") == "Hunter" and spec == "Survival" and entry.get("role") != "Melee":
        return {**entry, "role": "Melee"}
    if entry.get("class") != "Druid" or spec not in ("Guardian", "Feral"):
        return entry

    role = entry.get("role")
    if role not in spec_roles("Druid", config.FERAL_DRUID):
        role = "Tank" if spec == "Guardian" else "Melee"
    return {**entry, "spec": config.FERAL_DRUID, "role": role}
