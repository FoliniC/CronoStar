# CronoStar Architecture Documentation

## Overview

CronoStar is a Home Assistant integration that provides advanced time-based scheduling with visual profile management. As of **v7.1.1**, CronoStar uses a **hybrid component + per-controller entity architecture**:

- A **global component setup** registers shared storage, profile services, global settings, the admin dashboard, and the Lovelace frontend card resources.
- **Per-controller config entries** spawn native Home Assistant entities (`sensor`, `switch`, `select`) managed by `CronoStarCoordinator`.
- **Lovelace cards (`custom:cronostar-card`)** provide the visual schedule editor, profile management UI, and synchronization with backend services and controller entities.

## Architecture Model

### Hybrid Component + Controller Entities

```
┌─────────────────────────────────────────────────────────────┐
│                       Home Assistant                        │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐  │
│  │           CronoStar Global Setup (__init__.py)        │  │
│  │  - StorageManager (cronostar/profiles/*.json)         │  │
│  │  - Global Services (services.yaml / profile_service)  │  │
│  │  - Static Frontend Resources (/cronostar_card/*)      │  │
│  │  - Admin Dashboard (cronostar-admin)                  │  │
│  └───────────────────────────────────────────────────────┘  │
│                             │                               │
│          ┌──────────────────┴──────────────────┐            │
│          ▼                                     ▼            │
│  ┌───────────────────────────┐   ┌────────────────────────┐ │
│  │ Controller Config Entry   │   │ Lovelace Dashboard     │ │
│  │ (per global_prefix)       │   │ (custom:cronostar-card)│ │
│  │                           │   │                        │ │
│  │ - CronoStarCoordinator    │◄─►│ - Visual Chart Editor  │ │
│  │ - sensor.*_current        │   │ - Profile Menu / UI    │ │
│  │ - switch.*_enabled        │   │ - Calls cronostar.*    │ │
│  │ - select.*_current_profile│   │   services             │ │
│  └───────────────────────────┘   └────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### Key Characteristics
- **Global setup (`async_setup` / `async_setup_entry`)**: Initializes `StorageManager`, preloads profile JSON files, registers services, and serves `/cronostar_card/cronostar-card.js` with cache-busting (`?v=<version>&b=<boot_id>`).
- **Per-controller entities (`PLATFORMS = ["sensor", "switch", "select"]`)**: Each configured controller exposes:
  - `sensor.<prefix>current` — current interpolated schedule value
  - `switch.<prefix>enabled` — enables/pauses automatic schedule application
  - `select.<prefix>current_profile` — active schedule profile selector
- **Automatic & Service-based application**: `CronoStarCoordinator` tracks schedules and entities, while `cronostar.apply_now` allows explicit/automation-driven application.

## File Structure

```
custom_components/cronostar/
├── __init__.py                  # Component & config entry setup
├── manifest.json                # Integration metadata (v7.1.1)
├── config_flow.py               # Component + controller config/options flow
├── const.py                     # Domain, platforms, config & service constants
├── coordinator.py               # CronoStarCoordinator for controller entities
├── diagnostics.py               # HA diagnostics support
├── exceptions.py                # Custom exception definitions
├── select.py                    # select.<prefix>current_profile entity
├── sensor.py                    # sensor.<prefix>current entity
├── switch.py                    # switch.<prefix>enabled entity
├── services.yaml                # Service schemas
├── cronostar_architecture_readme.md
├── cronostar_changelog.md
│
├── setup/                       # Global setup modules
│   ├── __init__.py              # Static resources, storage & cache preloading
│   ├── dashboard.py             # Admin dashboard generation (cronostar-admin)
│   ├── services.py              # Service registration
│   └── validators.py            # Environment validation
│
├── services/                    # Service implementations
│   ├── profile_service.py       # Profile CRUD + apply_now
│   └── settings_service.py      # Global settings persistence (settings.json)
│
├── storage/                     # Data persistence
│   └── storage_manager.py       # JSON file management + caching
│
├── utils/                       # Utilities
│   ├── prefix_normalizer.py     # Preset/prefix handling
│   ├── filename_builder.py      # Filename conventions
│   └── error_handler.py         # Error handling utilities
│
├── translations/                # UI & entity translations
│   ├── en.json
│   └── it.json
│
└── www/cronostar_card/          # Frontend resources (served at /cronostar_card)
    ├── cronostar-card.js        # Lovelace card & visual editor
    ├── cronostar-logo.png
    └── cronostar-preview.png
```

## Card Configuration & Integration

### Example Lovelace Card Configuration

```yaml
type: custom:cronostar-card
preset: ev_charging
title: "Programmazione Oraria"
global_prefix: cronostar_ev_
target_entity: input_number.ev_charge_2025_cronostar_power_target
enabled_entity: switch.cronostar_ev_enabled
profiles_select_entity: select.cronostar_ev_current_profile
y_axis_label: "Potenza (kW)"
unit_of_measurement: "kW"
min_value: 0
max_value: 12
step_value: 0.5
allow_max_value: true
logging_enabled: true
```

### Frontend Compatibility (HA 2026.12+)
- Home Assistant 2026.12+ removed legacy `@material/mwc-list-item` components from the core frontend bundle.
- `cronostar-card.js` uses **`<ha-list-item>`** for the card menu (`.menu-content`), context menu (`.context-menu`), and `<ha-select>` dropdown options, with a `:not(:defined)` CSS flex fallback so menu items always render vertically and never collapse inline.

## Service Architecture

All services are defined in `services.yaml` and registered globally:

| Service | Description |
|---------|-------------|
| `cronostar.save_profile` | Save/update a schedule profile and metadata in JSON storage |
| `cronostar.load_profile` | Load profile schedule data |
| `cronostar.add_profile` | Create a new empty profile |
| `cronostar.delete_profile` | Delete an existing profile |
| `cronostar.delete_controller` | Delete a controller and all of its profiles |
| `cronostar.list_all_profiles` | List all profiles across preset types (supports `force_reload`) |
| `cronostar.apply_now` | Force-apply current scheduled value to `target_entity` / `target_entities` |
| `cronostar.save_settings` | Save global settings to `cronostar/settings.json` |
| `cronostar.load_settings` | Load global settings from `cronostar/settings.json` |

## Storage Format

Profiles are stored under `config/cronostar/profiles/` as `cronostar_{prefix}_data.json` (storage version 2):

```json
{
  "meta": {
    "preset_type": "ev_charging",
    "global_prefix": "cronostar_ev_",
    "target_entity": "input_number.ev_charge_2025_cronostar_power_target",
    "enabled_entity": "switch.cronostar_ev_enabled",
    "profiles_select_entity": "select.cronostar_ev_current_profile",
    "language": "it",
    "last_active_profile": "solar",
    "updated_at": "2026-12-31T08:00:00"
  },
  "profiles": {
    "Default": {
      "schedule": [
        {"time": "00:00", "value": 5.0},
        {"time": "23:59", "value": 5.0}
      ],
      "updated_at": "2026-12-31T08:00:00"
    }
  },
  "version": 2
}
```

> **Note on `meta.language` and `meta.enabled_entity`**: On card registration, `cronostar-card.js` reads `meta.language` from the backend profile file to set the card's menu language. Keeping `meta.language` and `meta.enabled_entity` aligned with the Lovelace card YAML avoids mixed-language menus or mismatched entity references.

---
**Version**: 7.1.1  
**Last Updated**: 2026-12-31
