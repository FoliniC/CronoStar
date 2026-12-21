# CronoStar for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/FoliniC/CronoStar.svg)](https://github.com/FoliniC/CronoStar/releases)
[![License](https://img.shields.io/github/license/FoliniC/CronoStar.svg)](LICENSE)
[![Coverage Backend](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/FoliniC/821edf10816a25498418dc71aaa05d5e/raw/cronostar_coverage.json&maxAge=60)](https://github.com/FoliniC/CronoStar)
[![Coverage Frontend](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/FoliniC/821edf10816a25498418dc71aaa05d5e/raw/cronostar_frontend_coverage.json&maxAge=60)](https://github.com/FoliniC/CronoStar)

## 🚀 Quick Start

1. **Install**: Via HACS - add `https://github.com/FoliniC/CronoStar` as custom integration
2. **Run**: Add the CronoStar card to your dashboard via the visual wizard
3. **First result**: See your 24-hour schedule curve appear on the card

**CronoStar** is a visual 24-hour (`00:00–23:59`) scheduler for Home Assistant. Draw interactive time curves or step schedules on a Lovelace card—for thermostats, EV chargers, switches, or covers—save multiple named profiles (such as `Default`, `Eco`, `Weekend`, `Solar`), and let CronoStar automatically apply the scheduled value to your target entity throughout the day with no manual YAML automations required.

![CronoStar](docs/images/CronostarScreenshot.png)

---

## ✨ Key Concepts & What CronoStar Creates

- **Controller**: One CronoStar instance linked to a single Home Assistant `target_entity` (e.g., `climate.living_room`, `input_number.ev_power_kw`, `switch.garden_pump`, `cover.shutter`).
- **Profiles**: Each controller stores one or more 24-hour schedules in `/config/cronostar/profiles/*.json`. Switch profiles manually from the card or dynamically from Home Assistant automations.
- **Native Controller Entities**: Every controller automatically creates three Home Assistant entities under its `global_prefix` (e.g. `cronostar_ev_`):
  - `sensor.<prefix>current`: Current scheduled target value.
  - `switch.<prefix>enabled`: Enables or pauses schedule execution (`Automation enabled` toggle on the card).
  - `select.<prefix>current_profile`: Active profile selector.
- **Admin Dashboard**: CronoStar registers a **CronoStar** panel in the sidebar (`/cronostar-admin`) to inspect and manage all controllers in one place.

![CronoStar Dashboard](docs/images/admin_dashboard.png)

---

## 🚀 Installation

### Via HACS (Recommended)

1. Open **HACS → Integrations**.
2. Click **⋮ → Custom repositories**.
3. Add `https://github.com/FoliniC/CronoStar` with category **Integration**.
4. Download **CronoStar** and **Restart Home Assistant**.
5. Go to **Settings → Devices & Services → Add Integration → CronoStar** and click **Submit** to install the global component.

---

## 🎯 Quick Start: Creating Your First Controller

### Option A — Directly from Any Dashboard (Visual Card Wizard)

1. Open the Home Assistant dashboard where you want to place the scheduler.
2. In the top-right corner, click the **Edit** (pencil) button—or click the **three dots (`⋮`) → Edit dashboard**.
3. Click **+ Add card** (or **+** inside a section), switch to the **By card** tab, search for and select **`CronoStar`** (**🌟 CronoStar Card**), and add it to your view.
4. Click **Save** to close the card picker if needed, click **Done** to exit edit mode, and then click **Configure Now** on the new card (or open the card editor directly) to run the **Visual Wizard**:
   - **Dashboard / Preset**: Choose **New Configuration** and select your preset (`Thermostat`, `EV charging`, `Generic kWh`, `Generic temperature`, or `Generic switch`).
   - **Basic configuration**: Pick the **Target Entity** you want to control and set a unique **Global Prefix** (e.g., `cronostar_living_`).
   - **Advanced & Display options**: Optionally adjust pause/profile entities, card title, `min_value`, `max_value`, `step_value`, and labels.
   - **Summary & verification**: Review the settings and finish/save to create the controller entities and initial profile JSON file.

![CronoStar Wizard](docs/images/wizard_setup.png)

### Option B — Via Home Assistant Integrations (Config Flow)

1. Start the CronoStar setup in either of two ways:
   - From any dashboard: click **`+`** in the top-right bar → **Add device**, then search for and select **`CronoStar`**.
   - Or go to **Settings → Devices & Services → Add Integration** and select **`CronoStar`** (after installing the global component).
2. Configure the controller:
   - **Name**: Friendly name (e.g., `Living Room`).
   - **Preset**: Choose the entity type (`thermostat`, `ev_charging`, `generic_kwh`, `generic_temperature`, `generic_switch`, or `cover`).
   - **Target Entity**: The Home Assistant entity CronoStar will control.
   - **Global Prefix**: Unique prefix for its entities and JSON file (e.g., `cronostar_living_`).
3. Adjust card limits (`title`, `min_value`, `max_value`, `step_value`, `unit_of_measurement`, `y_axis_label`, `allow_max_value`, `language`).
4. Optionally enable **Add to Dashboard** and select the target dashboard and view (supports both modern `sections` views and classic `cards` views).

### Supported Presets

| Preset | Use Case | Default Range | Unit |
|--------|----------|---------------|------|
| 🌡️ `thermostat` | Climate temperature setpoints | 15 – 30 | °C |
| 🔌 `ev_charging` | EV charging power target | 0 – 8 (with optional Max step) | kW |
| ⚡ `generic_kwh` | Energy limits / budgets | 0 – 7 | kWh |
| 🌡️ `generic_temperature` | General temperature schedules | 0 – 40 | °C |
| 💡 `generic_switch` | On / Off (`1` / `0`) scheduling | 0 – 1 | - |
| 🪟 `cover` | Blind / shutter position | 0 – 100 | % |

---

## 🎛️ Everyday Usage: Editing, Saving & Profiles

### How Editing & Saving Works
- **In-memory edits**: Moving, adding, or deleting points edits the chart in memory first—your live profile file is not overwritten until you save.
- **Unsaved changes indicator (`*`)**: When there are unsaved changes, **`*`** is shown:
  - next to the card title,
  - next to **Save profile** in the menu,
  - at the end of the active profile name in the profile selector (both when collapsed and open).
- **Ways to save**:
  1. **Menu (☰) → Save profile** (`Salva profilo`): Saves the current schedule to JSON without forcing an immediate apply.
  2. **Re-select the active profile** in the profile dropdown: Saves the current profile state immediately.
  3. **Menu (☰) → Apply now** (`Applica ora`): Saves the profile **and** immediately applies the current hour's value to `target_entity`.
  4. **Switch profile**: Selecting another profile while unsaved edits are pending prompts you to **Save**, **Discard**, or **Cancel** before switching.
- **Pause / Resume**: Toggle **Automation enabled** (`switch.<prefix>enabled`) on the card to temporarily pause schedule updates without deleting your profiles.
- **Manage profiles**: Use **Menu (☰) → Add profile** and **Delete profile** to maintain multiple schedules per controller.

### 🖱️ Mouse & Touch Controls
- **Add Point**: Left-click on empty chart space.
- **Select Point**: Click on a point.
- **Multiple Selection**:
  - **Ctrl / Cmd + Click**: Toggle individual points.
  - **Shift + Click**: Select a contiguous range of points.
  - **Selection Box**: Drag on empty space to draw a selection rectangle.
- **Adjust Value / Time**: Drag selected point(s) vertically (value) or horizontally (time).
- **Delete Point**: Right-click on a point.
- **Align Selected Points**: **Alt + Left Click** aligns to the leftmost value; **Alt + Right Click** aligns to the rightmost value.
- **Zoom & Pan**:
  - Scroll/pinch on the **X-axis** (bottom) or **Y-axis** (left) to zoom.
  - Drag along either axis to pan.

### ⌨️ Keyboard Controls
Click the chart area to focus it (shortcuts apply only to the focused CronoStar card):
- **UP / DOWN**: Increase or decrease selected point values.
- **LEFT / RIGHT**: Shift selected points in time (1-minute steps, or 30-minute steps with **Shift**).
- **Modifiers**:
  - **Ctrl / Cmd**: Fine adjustment step.
  - **Shift**: Snap to larger steps / 30-minute intervals.
- **Shortcuts**:
  - **Ctrl + Z / Ctrl + Y**: Undo / Redo.
  - **Ctrl + A**: Select all points in the focused card.
  - **Alt + Q**: Insert a point halfway between the selected point and the next point.
  - **Alt + W**: Delete selected point(s).
  - **Esc**: Clear selection.
  - **Enter**: Apply changes.

---

## 📖 Card YAML Reference & Services

Most users don't need to write YAML by hand. When configuring manually:

### Card Parameters
| Option | Required | Default | Description |
|--------|----------|---------|-------------|
| `type` | Yes | — | Must be `custom:cronostar-card`. |
| `preset_type` | Yes | `thermostat` | Scheduler preset (`preset` is also accepted and migrated). |
| `global_prefix` | Yes | — | Unique controller prefix (e.g., `cronostar_living_`). |
| `target_entity` | Yes | — | Target entity ID controlled by the schedule. |
| `title` | No | Preset title | Custom card header title. |
| `enabled_entity` | No | Auto from prefix | `switch` or `input_boolean` controlling schedule execution. |
| `profiles_select_entity` | No | Auto from prefix | `select` or `input_select` tracking the active profile. |
| `min_value` | No | Preset default | Minimum Y-axis value. |
| `max_value` | No | Preset default | Maximum Y-axis value. |
| `step_value` | No | Preset default | Increment step for edits and snapping. |
| `unit_of_measurement` | No | Preset default | Display unit shown on chart tooltips/axes. |
| `y_axis_label` | No | Preset default | Label for the chart Y-axis. |
| `allow_max_value` | No | `false` | Adds a top `Max` step (`max_value + step_value`). |
| `initially_collapsed` | No | `false` | Start card with the chart collapsed. |
| `logging_enabled` | No | `false` | Enable verbose browser console logs (`[CRONOSTAR]`). |
| `language` | No | `default` | UI language override (`default`, `en`, `it`). |

### Available Services
- `cronostar.apply_now`: Apply the scheduled value for the current time to `target_entity`.
- `cronostar.save_profile`: Save a schedule and card metadata to JSON storage.
- `cronostar.load_profile`: Load profile schedule data from JSON storage.
- `cronostar.add_profile` / `cronostar.delete_profile`: Create or delete named profiles.
- `cronostar.list_all_profiles`: List stored profile files and diagnostics.
- `cronostar.delete_controller`: Remove a controller entry and its associated profiles.
- `cronostar.save_settings` / `cronostar.load_settings`: Persist global integration settings.

### Storage Locations
- **Profiles**: `/config/cronostar/profiles/` (JSON)
- **Settings**: `/config/cronostar/settings.json` (JSON)

---

## 🎯 Highlights in v7.0.0

- **Explicit Save & Dirty State**: Added `*` indicators on card title, menu **Save profile** (placed after **Add profile**), and `<ha-select>` profile selector (live even when collapsed), plus one-click saving when re-selecting the active profile.
- **Home Assistant 2026+ Compatibility**: Added `brand/` local brand assets (`icon.png`, `logo.png`), `after_dependencies: ["lovelace"]` for `hassfest`, and support for Lovelace `sections` views in Config Flow dashboard card creation.
- **Bug Fixes**: Preserved `allow_max_value` upper bounds on backend saves, scoped `Ctrl+A` strictly to the focused card, fixed `/local/cronostar_card/` image paths, and prevented `unit_of_measurement` attribute leaks on `CronoStarCurrentSensor`.

See [changelog.md](changelog.md) and [GitHub Releases](https://github.com/FoliniC/CronoStar/releases) for full version history.

---

## 🗑️ Removal

1. **Remove Integration Entries**: Go to **Settings → Devices & Services → CronoStar**, open the **⋮** menu on each entry (Controllers and global Component), and click **Delete**.
2. **Remove from HACS**: Go to **HACS → Integrations → CronoStar → ⋮ → Remove**, then restart Home Assistant.
3. **Cleanup (Optional)**: Delete `/config/cronostar/` if you want to remove saved profile JSON files.

---

## 🛠️ For Developers

### Project Structure

#### Backend (`custom_components/cronostar/`)
```
├── __init__.py                 # Integration setup & coordinator lifecycle
├── config_flow.py              # Config & Options flows (incl. dashboard card add)
├── coordinator.py              # Controller coordinator & schedule execution
├── diagnostics.py              # Diagnostics export
├── manifest.json               # Integration metadata
├── sensor.py / select.py / switch.py  # Native HA controller entities
├── services.yaml               # Service definitions
│
├── brand/                      # Local brand assets (icon.png, logo.png)
├── setup/                      # Setup modules (dashboard, events, panel_websocket, services, validators)
├── services/                   # Service handlers (profile_service.py)
├── storage/                    # Storage & settings managers
├── translations/               # UI & integration localization (en, it)
└── utils/                      # Prefix normalization, filename & error helpers
```

#### Frontend (`cronostar_card/src/`)
```
├── main.js                     # Card & editor element registration
├── config.js                   # Presets, asset URLs & config validation
│
├── core/                       # Core card orchestration
│   ├── CronoStar.js            # Main Lit card component
│   ├── CardLifecycle.js        # Lifecycle, HA sync & dropdown binding
│   ├── CardRenderer.js         # Standard & admin templates, menus, dialogs
│   ├── CardEventHandlers.js    # Menu, save, apply & clipboard actions
│   ├── CardSync.js             # Backend state synchronization
│   └── EventBus.js             # Internal event bus
│
├── handlers/                   # Keyboard & pointer interaction handlers
├── editor/                     # Multi-step visual configuration wizard
└── managers/                   # State, Selection, Profile, Chart & Localization managers
```

### Local Frontend Build & Deployment
For manual development outside HACS (not needed for normal HACS users):
1. Run tests and build in `cronostar_card/`:
   ```bash
   cd cronostar_card
   npx vitest run
   npm run build
   ```
2. Copy the built `cronostar-card.js` bundle to `/config/www/cronostar_card/` (served at `/local/cronostar_card/cronostar-card.js`).
3. Run backend tests from repo root:
   ```bash
   pytest tests/ -q
   ```
4. Restart Home Assistant when backend files or `manifest.json` change, and hard-refresh (`Ctrl+F5`) the browser for frontend updates.

---

## 💬 Support

- 🐛 [Report Issues](https://github.com/FoliniC/CronoStar/issues)
- 💬 [Discussions](https://github.com/FoliniC/CronoStar/discussions)

---
**Made with ❤️ for Home Assistant**
