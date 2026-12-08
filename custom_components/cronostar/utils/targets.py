"""Helpers to work with one or many target entities of a CronoStar controller.

Backward compatibility rules:
- ``target_entity`` always holds the *primary* (first) target entity ID.
- ``target_entities`` (optional) holds the full ordered list, primary first.
- A single string may contain several entity IDs separated by commas,
  semicolons, whitespace or new lines (``"climate.a, climate.b"``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import re
from typing import Any

_SPLIT_RE = re.compile(r"[,;\s]+")


def parse_targets(value: Any) -> list[str]:
    """Return a de-duplicated, ordered list of entity IDs from a string/list/None."""
    if value is None:
        return []

    if isinstance(value, str):
        items: Iterable[Any] = _SPLIT_RE.split(value)
    elif isinstance(value, Iterable):
        items = []
        for item in value:
            if isinstance(item, str):
                items.extend(_SPLIT_RE.split(item))
    else:
        return []

    result: list[str] = []
    for item in items:
        entity_id = item.strip()
        if entity_id and entity_id not in result:
            result.append(entity_id)
    return result


def collect_targets(data: Mapping[str, Any] | None, primary: Any = None) -> list[str]:
    """Collect every target entity from ``target_entity`` and ``target_entities``.

    ``primary`` overrides ``data["target_entity"]`` when provided.
    """
    data = data or {}
    base = primary if primary is not None else data.get("target_entity")
    return parse_targets([*parse_targets(base), *parse_targets(data.get("target_entities"))])


def merge_target_update(meta: Mapping[str, Any], entry_data: Mapping[str, Any]) -> list[str]:
    """Return the target list after applying profile ``meta`` on top of a config entry.

    - When ``meta`` carries ``target_entities`` it is authoritative (an empty list
      clears the extra targets).
    - Otherwise (e.g. an older cached card) the extra targets already stored in the
      entry are kept, but only while the primary target did not change.
    """
    primary_src = meta.get("target_entity", entry_data.get("target_entity"))
    primary_list = parse_targets(primary_src)

    if "target_entities" in meta:
        extra_src = meta.get("target_entities")
    elif primary_list[:1] == parse_targets(entry_data.get("target_entity"))[:1]:
        extra_src = entry_data.get("target_entities")
    else:
        extra_src = None

    return parse_targets([*primary_list, *parse_targets(extra_src)])


def invalid_targets(targets: Iterable[str]) -> list[str]:
    """Return the entries that do not look like ``domain.object_id``."""
    return [t for t in targets if "." not in t]


def normalize_target_fields(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return ``target_entity`` / ``target_entities`` normalized for storage.

    ``target_entity`` becomes the first target; ``target_entities`` is only set
    when more than one target is configured (keeps legacy entries untouched).
    """
    targets = collect_targets(data)
    out: dict[str, Any] = {"target_entity": targets[0] if targets else ""}
    if len(targets) > 1:
        out["target_entities"] = targets
    return out
