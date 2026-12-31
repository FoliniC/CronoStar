"""DataUpdateCoordinator for CronoStar."""

import logging
from datetime import datetime, timedelta

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ALLOW_MAX_VALUE,
    CONF_FRONTEND_VERSION_CHECK,
    CONF_LOGGING_ENABLED,
    CONF_MAX_VALUE,
    CONF_MIN_VALUE,
    CONF_NAME,
    CONF_PRESET_TYPE,
    CONF_STEP_VALUE,
    CONF_TARGET_ENTITY,
    CONF_TITLE,
    CONF_UNIT_OF_MEASUREMENT,
    CONF_Y_AXIS_LABEL,
    DOMAIN,
)
from .storage.storage_manager import StorageManager
from .utils.error_handler import log_operation
from .utils.prefix_normalizer import clamp_to_entity_bounds
from .utils.targets import collect_targets

_LOGGER = logging.getLogger(__name__)


class CronoStarCoordinator(DataUpdateCoordinator):
    """Coordinator to manage fetching data and applying schedule for a CronoStar controller."""

    def __init__(self, hass: HomeAssistant, entry):
        """Initialize CronoStar coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(minutes=1),
        )
        self.entry = entry

        # Get logging preference (Global setting overrides/defaults, fallback to entry for legacy)
        global_logging = hass.data.get(DOMAIN, {}).get("logging_enabled", False)
        global_config = hass.data.get(DOMAIN, {}).get("global_config", {})

        # Check both options and data for the logging flag
        entry_logging = entry.options.get(CONF_LOGGING_ENABLED, entry.data.get(CONF_LOGGING_ENABLED, False))
        self.logging_enabled = global_logging or entry_logging

        # Version check preference
        self.version_check_enabled = entry.options.get(CONF_FRONTEND_VERSION_CHECK, global_config.get(CONF_FRONTEND_VERSION_CHECK, True))

        if self.logging_enabled:
            _LOGGER.info("CronoStarCoordinator initialized for '%s' (entry_id: %s, logging=%s)", entry.title, entry.entry_id, self.logging_enabled)

        # Controller configuration from entry
        self.name = entry.data.get(CONF_NAME, entry.title)
        self.preset_type = entry.data.get(CONF_PRESET_TYPE, entry.data.get("preset", "thermostat"))
        self.target_entity = entry.data[CONF_TARGET_ENTITY]
        # All controlled entities (primary first); `target_entity` stays the primary one
        self.target_entities = collect_targets(entry.data)
        if self.target_entities:
            self.target_entity = self.target_entities[0]

        # Card configuration from entry
        self.card_config = {
            CONF_TITLE: entry.data.get(CONF_TITLE),
            CONF_MIN_VALUE: entry.data.get(CONF_MIN_VALUE),
            CONF_MAX_VALUE: entry.data.get(CONF_MAX_VALUE),
            CONF_STEP_VALUE: entry.data.get(CONF_STEP_VALUE),
            CONF_UNIT_OF_MEASUREMENT: entry.data.get(CONF_UNIT_OF_MEASUREMENT),
            CONF_Y_AXIS_LABEL: entry.data.get(CONF_Y_AXIS_LABEL),
            CONF_ALLOW_MAX_VALUE: entry.data.get(CONF_ALLOW_MAX_VALUE),
        }

        # Controller state
        self.selected_profile = "Default"
        self.is_enabled = True
        self.current_value = 0.0
        self.available_profiles = ["Default"]
        self.interpolation_mode = str(entry.data.get("interpolation_mode", "linear")).lower()
        self._last_applied_values: dict[str, float] = {}

        # Storage manager (use global instance)
        if DOMAIN in hass.data and "storage_manager" in hass.data[DOMAIN]:
            self.storage_manager = hass.data[DOMAIN]["storage_manager"]
        else:
            # Fallback: create local instance (shouldn't happen if setup is correct)
            _LOGGER.warning("Storage manager not found in hass.data, creating fallback instance")
            profiles_dir = hass.config.path("cronostar/profiles")
            self.storage_manager = StorageManager(hass, profiles_dir)

        # Build prefix for this controller instance
        # Format: cronostar_{preset_type}_{sanitized_name}_
        if "global_prefix" in entry.data:
            self.prefix = entry.data["global_prefix"]
        else:
            sanitized_name = self.name.lower().replace(" ", "_").replace("-", "_")
            self.prefix = f"cronostar_{self.preset_type}_{sanitized_name}_"

        if self.logging_enabled:
            _LOGGER.debug("Controller config: name=%s, preset_type=%s, target=%s, prefix=%s", self.name, self.preset_type, self.target_entity, self.prefix)

    async def _async_update_data(self):
        """Fetch data and apply schedule - called every update_interval."""
        # Mark entities unavailable if target entity missing/unavailable
        # Quick check: if target entity not in state machine, skip apply and keep last value
        if not any(self.hass.states.get(entity_id) is not None for entity_id in self._all_targets()):
            if self.logging_enabled:
                _LOGGER.debug("Target entities %s not found in states; skipping update", self._all_targets())
            return {
                "selected_profile": self.selected_profile,
                "is_enabled": self.is_enabled,
                "current_value": self.current_value,
                "available_profiles": self.available_profiles,
                "card_config": self.card_config,
                "integration_version": self.hass.data.get(DOMAIN, {}).get("version", "unknown"),
                "version_check_enabled": self.version_check_enabled,
            }
        if self.logging_enabled:
            _LOGGER.debug("Update cycle for '%s'", self.name)

        # Apply current schedule value
        await self.apply_schedule()

        # Return current state for entities
        return {
            "selected_profile": self.selected_profile,
            "is_enabled": self.is_enabled,
            "current_value": self.current_value,
            "available_profiles": self.available_profiles,
            "card_config": self.card_config,
            "integration_version": self.hass.data.get(DOMAIN, {}).get("version", "unknown"),
            "version_check_enabled": self.version_check_enabled,
        }

    async def async_initialize(self):
        """Initialize controller - load profiles and set initial state."""
        _LOGGER.info("🔧 [COORDINATOR] [%s] Initializing with prefix: %s", self.name, self.prefix)
        try:
            # List profile files matching this controller's prefix/preset_type
            files = await self.storage_manager.list_profiles(preset_type=self.preset_type, prefix=self.prefix)
            _LOGGER.debug("🔍 [COORDINATOR] [%s] Found %d matching profile files", self.name, len(files))

            if files:
                # Load first matching container
                _LOGGER.info("📂 [COORDINATOR] [%s] Loading profile container: %s", self.name, files[0])
                container = await self.storage_manager.load_profile_cached(files[0])

                if container and "profiles" in container:
                    meta = container.get("meta", {})
                    if meta.get("interpolation_mode"):
                        self.interpolation_mode = str(meta["interpolation_mode"]).lower()
                    for cfg_key in (CONF_MIN_VALUE, CONF_MAX_VALUE, CONF_STEP_VALUE):
                        if self.card_config.get(cfg_key) is None and meta.get(cfg_key) is not None:
                            self.card_config[cfg_key] = meta.get(cfg_key)
                    # ✅ SYNC target_entity if missing in entry or coordinator but present in profile meta
                    profile_target = meta.get("target_entity")
                    if profile_target and (not self.target_entity or self.target_entity == ""):
                        _LOGGER.info("🎯 [COORDINATOR] [%s] Recovered missing target_entity from profile: %s", self.name, profile_target)
                        self.target_entity = profile_target
                        self.target_entities = collect_targets(container.get("meta", {}), primary=profile_target)
                        
                        # Also update entry data so it persists and disappears from "problematic" list
                        new_data = {**self.entry.data, CONF_TARGET_ENTITY: profile_target}
                        self.hass.config_entries.async_update_entry(self.entry, data=new_data)

                    self.available_profiles = list(container["profiles"].keys())
                    _LOGGER.debug("📋 [COORDINATOR] [%s] Available profiles: %s", self.name, self.available_profiles)

                    # Restore last active profile if available
                    last_active = container.get("meta", {}).get("last_active_profile")
                    if last_active and last_active in self.available_profiles:
                        self.selected_profile = last_active
                        _LOGGER.info("✅ [COORDINATOR] [%s] Restored active profile: %s", self.name, last_active)

                    # Restore enabled state if available
                    is_enabled = container.get("meta", {}).get("is_enabled")
                    if is_enabled is not None:
                        self.is_enabled = bool(is_enabled)
                        _LOGGER.info("✅ [COORDINATOR] [%s] Restored enabled state: %s", self.name, self.is_enabled)

                    # Set initial profile selection (fallback)
                    if self.selected_profile not in self.available_profiles:
                        if "Default" in self.available_profiles:
                            self.selected_profile = "Default"
                        elif self.available_profiles:
                            self.selected_profile = self.available_profiles[0]
                        _LOGGER.info("⚠️ [COORDINATOR] [%s] Active profile not found; fallback to: %s", self.name, self.selected_profile)

                    _LOGGER.info(
                        "✅ [COORDINATOR] [%s] Initialization complete (%d profiles, active: %s)", 
                        self.name, len(self.available_profiles), self.selected_profile
                    )
            else:
                _LOGGER.info("ℹ️ [COORDINATOR] [%s] Initialized with no profiles found", self.name)

        except Exception as e:  # noqa: BLE001
            _LOGGER.error("❌ [COORDINATOR] [%s] Error during initialization: %s", self.name, e, exc_info=True)

        # Apply initial schedule
        _LOGGER.debug("📡 [COORDINATOR] [%s] Triggering initial schedule application", self.name)
        await self.apply_schedule()

    async def async_refresh_profiles(self):
        """Refresh available profiles list (called after profile changes)."""
        if self.logging_enabled:
            _LOGGER.debug("Refreshing profiles for '%s'", self.name)

        try:
            files = await self.storage_manager.list_profiles(preset_type=self.preset_type, prefix=self.prefix)

            if files:
                # Force reload from disk
                container = await self.storage_manager.load_profile_cached(files[0], force_reload=True)

                if container and "profiles" in container:
                    meta = container.get("meta", {})
                    if meta.get("interpolation_mode"):
                        self.interpolation_mode = str(meta["interpolation_mode"]).lower()
                    for cfg_key in (CONF_MIN_VALUE, CONF_MAX_VALUE, CONF_STEP_VALUE):
                        if meta.get(cfg_key) is not None:
                            self.card_config[cfg_key] = meta.get(cfg_key)
                    self._last_applied_values.clear()
                    self.available_profiles = list(container["profiles"].keys())

                    # Ensure selected profile still exists
                    if self.selected_profile not in self.available_profiles:
                        if "Default" in self.available_profiles:
                            self.selected_profile = "Default"
                        elif self.available_profiles:
                            self.selected_profile = self.available_profiles[0]

                    refreshed_targets = collect_targets(container.get("meta", {})) or collect_targets(self.entry.data)
                    if refreshed_targets:
                        self.target_entities = refreshed_targets
                        self.target_entity = refreshed_targets[0]
                    if self.logging_enabled:
                        _LOGGER.info("Refreshed profiles for '%s': %s", self.name, self.available_profiles)

        except Exception as e:  # noqa: BLE001
            _LOGGER.warning("Error during initialization of '%s': %s", self.name, e)

        # Trigger first update immediately to populate state for entities
        await self.async_refresh()

    async def set_profile(self, profile_name: str):
        """Set the active profile and apply immediately."""
        if self.logging_enabled:
            _LOGGER.info("[PERSIST_TRACE] Setting profile '%s' for '%s'", profile_name, self.name)

        if profile_name not in self.available_profiles:
            _LOGGER.warning("[PERSIST_TRACE] Profile '%s' not found in available profiles for '%s'", profile_name, self.name)
            return

        self.selected_profile = profile_name
        self._last_applied_values.clear()

        # Persist selection to metadata
        success = await self.storage_manager.update_active_profile(self.preset_type, self.prefix, self.selected_profile)
        if self.logging_enabled:
            _LOGGER.info("[PERSIST_TRACE] update_active_profile result: %s", success)

        await self.async_refresh()

    async def set_enabled(self, enabled: bool):
        """Set enabled state."""
        if self.logging_enabled:
            _LOGGER.info("Setting enabled=%s for '%s'", enabled, self.name)

        self.is_enabled = enabled
        self._last_applied_values.clear()

        # Persist enabled state to metadata
        await self.storage_manager.update_enabled_state(self.preset_type, self.prefix, self.is_enabled)

        await self.async_refresh()

    async def apply_schedule(self):
        """Calculate and apply the current scheduled value to target entity."""
        if not self.is_enabled:
            if self.logging_enabled:
                _LOGGER.debug("Controller '%s' is disabled, skipping schedule application", self.name)
            return

        # Skip targets that are unknown/unavailable; stop if none is usable
        active_targets = []
        for entity_id in self._all_targets():
            state = self.hass.states.get(entity_id)
            if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                if self.logging_enabled:
                    _LOGGER.debug("Target entity '%s' is %s; skipping service call", entity_id, state and state.state)
                continue
            active_targets.append(entity_id)
        if not active_targets:
            return

        # Load current profile's schedule
        schedule = []
        try:
            files = await self.storage_manager.list_profiles(preset_type=self.preset_type, prefix=self.prefix)

            if files:
                container = await self.storage_manager.load_profile_cached(files[0])

                if container and "profiles" in container:
                    # Sync available profiles if they changed on disk
                    new_profiles = list(container["profiles"].keys())
                    if set(new_profiles) != set(self.available_profiles):
                        self.available_profiles = new_profiles
                        if self.logging_enabled:
                            _LOGGER.info("Available profiles for '%s' synchronized from filesystem: %s", self.name, self.available_profiles)

                    profile_data = container["profiles"].get(self.selected_profile)

                    if profile_data:
                        schedule = profile_data.get("schedule", [])

                        if self.logging_enabled:
                            _LOGGER.debug("Loaded schedule for '%s' / '%s': %d points", self.name, self.selected_profile, len(schedule))
                    else:
                        if self.logging_enabled:
                            _LOGGER.warning("Profile '%s' not found in container for '%s'", self.selected_profile, self.name)
        except Exception as e:  # noqa: BLE001
            _LOGGER.error("Error loading schedule for '%s': %s", self.name, e)
            return

        # Interpolate current value
        value = self._interpolate_schedule(schedule)

        if value is not None:
            self.current_value = value

            # Compute next change time based on current schedule and value
            next_change = self._get_next_change(schedule, value)

            for entity_id in active_targets:
                await self._update_target_entity(value, next_change, entity_id=entity_id)
        else:
            if self.logging_enabled:
                _LOGGER.debug("No value interpolated for '%s', schedule may be empty", self.name)

    def _all_targets(self) -> list[str]:
        """Return every controlled entity ID (primary first, never empty strings)."""
        targets = list(getattr(self, "target_entities", None) or [])
        if self.target_entity and self.target_entity not in targets:
            targets.insert(0, self.target_entity)
        return targets

    def _effective_target_value(self, entity_id: str, domain: str, value: float) -> float:
        """Normalize scheduled value to the domain-specific effective target value."""
        if domain in ("switch", "light", "fan"):
            return 1.0 if value > 0 else 0.0
        if domain == "input_number":
            return float(clamp_to_entity_bounds(self.hass, entity_id, value))
        if domain == "cover":
            return float(int(value))
        return float(value)

    def _target_already_matches(self, entity_id: str, domain: str, effective_val: float) -> bool:
        """Check whether the target entity is already at the desired scheduled value."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return False
        try:
            if domain == "climate":
                cur_temp = state.attributes.get("temperature")
                return cur_temp is not None and abs(float(cur_temp) - effective_val) < 0.01
            if domain in ("switch", "light", "fan"):
                desired = "on" if effective_val > 0 else "off"
                return state.state == desired
            if domain == "input_number":
                return abs(float(state.state) - effective_val) < 1e-3
            if domain == "cover":
                cur_pos = state.attributes.get("current_position")
                return cur_pos is not None and int(cur_pos) == int(effective_val)
        except (TypeError, ValueError):
            return False
        return False

    async def _update_target_entity(self, value: float, next_change: tuple[str, int] | None = None, entity_id: str | None = None):
        """Update a target entity (default: the primary one) only when the scheduled value transitions."""
        entity_id = entity_id or self.target_entity
        domain = entity_id.split(".")[0]
        effective_val = self._effective_target_value(entity_id, domain, value)
        already_matches = self._target_already_matches(entity_id, domain, effective_val)
        last_val = self._last_applied_values.get(entity_id)

        if last_val is not None and abs(last_val - effective_val) < 1e-4:
            if not already_matches and self.logging_enabled:
                _LOGGER.debug(
                    "[COORDINATOR] Manual override detected on %s (scheduled=%s); keeping manual state until next schedule change",
                    entity_id,
                    effective_val,
                )
            return

        if last_val is None and already_matches:
            self._last_applied_values[entity_id] = effective_val
            if self.logging_enabled:
                _LOGGER.debug("[COORDINATOR] Target %s already matches scheduled value %s; skipping redundant call", entity_id, effective_val)
            return

        success = False
        service_called = "none"

        try:
            if domain == "climate":
                service_called = "climate.set_temperature"
                await self.hass.services.async_call("climate", "set_temperature", {"entity_id": entity_id, "temperature": effective_val}, blocking=False)
                success = True
            elif domain in ["switch", "light", "fan"]:
                service = "turn_on" if effective_val > 0 else "turn_off"
                service_called = f"{domain}.{service}"
                await self.hass.services.async_call(domain, service, {"entity_id": entity_id}, blocking=False)
                success = True
            elif domain == "input_number":
                service_called = "input_number.set_value"
                await self.hass.services.async_call("input_number", "set_value", {"entity_id": entity_id, "value": effective_val}, blocking=False)
                success = True
            elif domain == "cover":
                service_called = "cover.set_cover_position"
                await self.hass.services.async_call("cover", "set_cover_position", {"entity_id": entity_id, "position": int(effective_val)}, blocking=False)
                success = True
            else:
                if self.logging_enabled:
                    _LOGGER.warning("Unsupported domain %s for target entity %s", domain, entity_id)

            if success:
                self._last_applied_values[entity_id] = effective_val
                status = "ON" if (domain in ["switch", "light", "fan"] and effective_val > 0) else "OFF" if (domain in ["switch", "light", "fan"]) else str(effective_val)
                log_fn = _LOGGER.info if self.logging_enabled else _LOGGER.debug
                log_fn(
                    "🔷 [COORDINATOR] Applied %s to %s (Profile: %s, Status: %s, Service: %s)",
                    effective_val,
                    entity_id,
                    self.selected_profile,
                    status,
                    service_called,
                )

                if next_change:
                    next_time_str, minutes_until = next_change
                    log_fn(
                        "🔶⏱️ Next scheduled change for profile %s on %s at %s (in %d min)",
                        self.selected_profile,
                        entity_id,
                        next_time_str,
                        minutes_until,
                    )
                else:
                    log_fn("🔶⏱️ No further changes scheduled for profile %s on %s", self.selected_profile, entity_id)

                log_operation(
                    "Apply scheduled value",
                    True,
                    name=self.name,
                    entity=entity_id,
                    value=effective_val,
                    service=service_called,
                    profile=self.selected_profile,
                )

        except Exception as e:  # noqa: BLE001
            _LOGGER.error("Failed to update target entity %s: %s", entity_id, e)
            if self.logging_enabled:
                log_operation("Apply scheduled value", False, name=self.name, entity=entity_id, error=str(e))

    @staticmethod
    def _local_now() -> datetime:
        """Return current local datetime via HA dt_util, falling back to datetime.now() in mocked tests."""
        now = dt_util.now()
        if isinstance(getattr(now, "hour", None), int) and isinstance(getattr(now, "minute", None), int):
            return now
        return datetime.now()

    def _quantize_to_step(self, value: float) -> float:
        """Quantize value to configured step_value (relative to min_value) for continuous presets."""
        if str(self.preset_type).lower() == "generic_switch":
            return 1.0 if value > 0 else 0.0
        try:
            step_raw = self.card_config.get(CONF_STEP_VALUE)
            step = float(step_raw) if step_raw is not None else 0.0
        except (TypeError, ValueError):
            step = 0.0
        if step > 0:
            try:
                min_raw = self.card_config.get(CONF_MIN_VALUE)
                base = float(min_raw) if min_raw is not None else 0.0
            except (TypeError, ValueError):
                base = 0.0
            value = base + round((value - base) / step) * step
        return round(value, 2)

    def _interpolate_schedule(self, schedule: list) -> float | None:
        """Interpolate schedule value for current Home Assistant local time."""
        if not schedule:
            return None

        now = self._local_now()
        current_minutes = now.hour * 60 + now.minute

        # Parse schedule into (minutes, value) tuples
        points = []
        for item in schedule:
            time_str = item.get("time")
            value = item.get("value")

            if not time_str or value is None:
                continue

            try:
                hours, minutes = map(int, time_str.split(":"))
                total_minutes = hours * 60 + minutes
                points.append((total_minutes, float(value)))
            except (ValueError, AttributeError) as e:
                if self.logging_enabled:
                    _LOGGER.warning("Invalid schedule point in %s: %s - %s", self.name, item, e)
                continue

        if not points:
            return None

        # Sort by time
        points.sort(key=lambda x: x[0])

        # Find surrounding points for interpolation
        prev_point = None
        next_point = None

        for minute, value in points:
            if minute <= current_minutes:
                prev_point = (minute, value)
            if minute > current_minutes and next_point is None:
                next_point = (minute, value)

        # Handle midnight wrap-around
        if prev_point is None:
            prev_point = points[-1]  # Last point of previous day

        if next_point is None:
            next_point = points[0]  # First point of next day

        # Exact match
        if prev_point[0] == current_minutes:
            return self._quantize_to_step(prev_point[1])

        # Stepped mode (always for generic_switch, or when interpolation_mode is step/stepped)
        if str(self.preset_type).lower() == "generic_switch" or self.interpolation_mode in ("step", "stepped"):
            return self._quantize_to_step(prev_point[1])

        # Linear interpolation for continuous presets
        t1, v1 = prev_point
        t2, v2 = next_point

        # Adjust for midnight crossing
        if t2 < t1:
            t2 += 1440  # Add 24 hours
            if current_minutes < t1:
                current_minutes += 1440

        if t2 == t1:
            return self._quantize_to_step(v1)

        # Interpolate and quantize to step_value
        ratio = (current_minutes - t1) / (t2 - t1)
        interpolated_value = v1 + (v2 - v1) * ratio

        return self._quantize_to_step(interpolated_value)

    def _minutes_to_time(self, total_minutes: int) -> str:
        """Convert minutes since midnight to HH:MM string."""
        total_minutes = total_minutes % 1440
        hours = (total_minutes // 60) % 24
        minutes = total_minutes % 60
        return f"{hours:02d}:{minutes:02d}"

    def _get_next_change(self, schedule: list, current_value: float) -> tuple[str, int] | None:
        """Return next change time (HH:MM) and minutes until it occurs, or None if no change.

        A change is defined as the next schedule point whose value differs from the current interpolated value.
        """
        try:
            now = self._local_now()
            current_minutes = now.hour * 60 + now.minute

            # Parse and sort points
            points: list[tuple[int, float]] = []
            for item in schedule:
                time_str = item.get("time")
                value = item.get("value")
                if not time_str or value is None:
                    continue
                try:
                    hours, minutes = map(int, time_str.split(":"))
                    total = hours * 60 + minutes
                    points.append((total, self._quantize_to_step(float(value))))
                except Exception:  # noqa: BLE001
                    continue

            if not points:
                return None

            points.sort(key=lambda x: x[0])

            # Search forward for next differing value
            for m, v in points:
                if m > current_minutes and v != current_value:
                    return (self._minutes_to_time(m), m - current_minutes)

            # Wrap-around to next day
            for m, v in points:
                if v != current_value:
                    delta = (1440 - current_minutes) + m
                    return (self._minutes_to_time(m), delta)

            # No differing value found; no change expected
            return None
        except Exception:  # noqa: BLE001
            return None
