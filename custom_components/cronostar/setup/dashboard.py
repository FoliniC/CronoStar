import json
import logging
import os
from pathlib import Path
from datetime import datetime
from homeassistant.components.frontend import async_register_built_in_panel
from homeassistant.core import HomeAssistant
from ..const import DOMAIN, STORAGE_DIR
from ..utils.filename_builder import build_profile_filename
from ..utils.targets import collect_targets
from datetime import timedelta
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
PANEL_URL_PATH = "cronostar-admin"
DASHBOARD_YAML_FILENAME = "cronostar_dashboard_v600.yaml"
CURRENT_VERSION = "v6.8.8"

def _is_real_datetime(obj) -> bool:
    """Strict check for datetime to avoid MagicMock interference."""
    return isinstance(obj, datetime)

def _get_orphaned_profiles(profiles_dir: Path, seen_prefixes: set):
    """Scan for orphaned profile files in the executor."""
    orphaned_info = []
    if not profiles_dir.exists():
        return orphaned_info

    try:
        for f in profiles_dir.glob("cronostar_*_data.json"):
            if "_deleted_" in f.name or "_j_u_n_k_" in f.name:
                continue

            try:
                with open(f, encoding="utf-8") as file:
                    data = json.load(file)
                    meta = data.get("meta", {})
                    prefix = meta.get("global_prefix")
                    target = meta.get("target_entity")

                    if not prefix:
                        prefix = f.name.replace("_data.json", "_")

                    if prefix in seen_prefixes:
                        continue

                    orphaned_info.append({
                        "type": "file",
                        "title": meta.get("name") or meta.get("title") or f.name,
                        "prefix": prefix,
                        "target": target,
                        "target_entities": collect_targets(meta),
                        "preset": meta.get("preset_type")
                    })
                    # Add to seen_prefixes to avoid duplicates within the file scan itself
                    seen_prefixes.add(prefix)
            except Exception:
                continue
    except Exception as e:
        _LOGGER.error("Error scanning orphaned profiles for dashboard: %s", e)
    
    return orphaned_info

async def write_dashboard_yaml(hass: HomeAssistant, filename: str):
    yaml_path = hass.config.path(filename)
    profiles_dir = Path(hass.config.path(STORAGE_DIR))
    cards = []

    # 1. Gather all sources (ConfigEntries + Orphaned JSON files)
    controllers_info = []
    target_counts = {}
    seen_prefixes = set()

    # Get data from ConfigEntries
    entries = hass.config_entries.async_entries(DOMAIN)
    for entry in entries:
        if entry.data.get("component_installed"):
            continue
        prefix = entry.data.get("global_prefix")
        target = entry.data.get("target_entity")
        if prefix:
            controllers_info.append({
                "type": "entry",
                "entry_id": entry.entry_id,
                "title": entry.title,
                "prefix": prefix,
                "target": target,
                "target_entities": collect_targets(entry.data),
                "preset": entry.data.get("preset_type")
            })
            seen_prefixes.add(prefix)
            if target:
                target_counts[target] = target_counts.get(target, 0) + 1

    # Get data from Orphaned JSON files (offload to executor)
    orphaned_profiles = await hass.async_add_executor_job(
        _get_orphaned_profiles, profiles_dir, set(seen_prefixes)
    )
    
    for info in orphaned_profiles:
        controllers_info.append(info)
        prefix = info["prefix"]
        target = info["target"]
        seen_prefixes.add(prefix)
        if target:
            target_counts[target] = target_counts.get(target, 0) + 1

    # 1.5 Sort controllers alphabetically by target_entity
    # Controllers without a target are sorted to the end
    controllers_info.sort(key=lambda x: (x["target"] is None or x["target"] == "", x["target"] or "", x["title"] or ""))

    # 2. Build Cards
    now = dt_util.utcnow()
    grace_period = timedelta(minutes=15)
    counter = 0

    for info in controllers_info:
        prefix = info["prefix"]
        target = info["target"]
        is_orphaned = info["type"] == "file"
        # Normalise preset: use stored value or fall back to "thermostat".
        # NOTE: must use `or` instead of dict.get(key, default) because
        # info["preset"] can be explicitly None (not a missing key), and
        # dict.get returns None in that case instead of the default value.
        preset = info.get("preset") or "thermostat"

        # Check target duplication
        target_display = target or "—"
        if target and target_counts.get(target, 0) > 1:
            target_display = f"{target} ⚠️ [DUPLICATO]"

        # Check if JSON exists for entries
        if not is_orphaned:
            json_filename = build_profile_filename(preset, prefix)
            json_path = profiles_dir / json_filename
            if not await hass.async_add_executor_job(json_path.exists):
                # Grace period logic
                entry = hass.config_entries.async_get_entry(info["entry_id"])
                created_at = getattr(entry, "created_at", now)
                is_within_grace = False
                if _is_real_datetime(created_at):
                    try:
                        delta = now - created_at
                        is_within_grace = delta < grace_period
                    except TypeError:
                        is_within_grace = False

                if is_within_grace:
                    continue
                else:
                    _LOGGER.warning("Controller entry '%s' has no JSON file. Removing.", info["title"])
                    await hass.config_entries.async_remove(info["entry_id"])
                    continue

        counter += 1

        status_tag = ""
        if is_orphaned:
            status_tag = " [ORFANO]"

        # Costruisco un titolo parlante per l'header del controller
        targets = info.get("target_entities") or ([target] if target else [])
        display_targets = ", ".join(targets) if len(targets) > 1 else target_display
        full_title = f"{info['title']}{status_tag} → {display_targets}"

        card_def = {
            "type": "custom:cronostar-card",
            "view_mode": "admin",
            "global_prefix": prefix,
            "preset": preset,
            "target_entity": target or "",
            "title": full_title,
            "card_id": f"admin-{prefix.replace('_', '-')}",
            "initially_collapsed": True
        }
        if len(targets) > 1:
            card_def["target_entities"] = targets
        cards.append(card_def)

    # Add header card at the top (once)
    cards.insert(0, {
        "type": "markdown",
        "content": f"## CronoStar Admin {CURRENT_VERSION}"
    })

    # Add footer card at the end
    is_it = hass.config.language == "it"
    cards.append({
        "type": "custom:cronostar-card",
        "view_mode": "admin",
        "not_configured": True,
        "global_prefix": None,
        "title": "Aggiungi Controller" if is_it else "Add Controller",
        "card_id": "admin-footer-add-new"
    })

    def _write_file():
        try:
            import yaml
            with open(yaml_path, "w", encoding="utf-8") as f:
                yaml.dump({
                    "title": f"CronoStar Admin {CURRENT_VERSION}",
                    "views": [{
                        "title": "Admin",
                        "cards": cards
                    }]
                }, f, sort_keys=False)
        except (ImportError, OSError) as e:
            # Fallback to json if yaml is not available (it should be in HA)
            _LOGGER.debug("YAML library not available or write error, using JSON fallback: %s", e)
            try:
                with open(yaml_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "title": f"CronoStar Admin {CURRENT_VERSION}",
                        "views": [{
                            "title": "Admin",
                            "cards": cards
                        }]
                    }, f, indent=2)
            except OSError as ex:
                _LOGGER.error("Failed to write dashboard file: %s", ex)
    await hass.async_add_executor_job(_write_file)

async def setup_dashboard(hass):
    _LOGGER.info("CRONOSTAR_SYSTEM: Starting setup_dashboard task")
    try:
        await write_dashboard_yaml(hass, DASHBOARD_YAML_FILENAME)

        # 🚀 Registrazione Sidebar Panel
        async_register_built_in_panel(
            hass,
            component_name="lovelace",
            sidebar_title="CronoStar",
            sidebar_icon="mdi:calendar-star",
            url_path=PANEL_URL_PATH,
            config={"mode": "yaml", "title": "CronoStar", "show_in_sidebar": True, "filename": DASHBOARD_YAML_FILENAME},
            require_admin=True
        )
        _LOGGER.info("✅ CronoStar: Sidebar panel registered at /%s", PANEL_URL_PATH)
    except Exception as e:
        _LOGGER.error("Failed to setup dashboard panel: %s", e)