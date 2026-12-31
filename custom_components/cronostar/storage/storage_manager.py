# custom_components/cronostar/storage/storage_manager.py
"""
Storage Manager - handles profile persistence
Manages JSON files with caching and backup support
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from ..utils.filename_builder import build_profile_filename
from ..utils.targets import collect_targets

_LOGGER = logging.getLogger(__name__)


class StorageManager:
    """Manages profile storage with caching and backups"""

    def __init__(self, hass: HomeAssistant, profiles_dir: str | Path, enable_backups: bool = False):
        """
        Initialize StorageManager

        Args:
            hass: Home Assistant instance
            profiles_dir: Directory for profile files
            enable_backups: Enable automatic backups
        """
        self.hass = hass
        self.profiles_dir = Path(profiles_dir)
        self.enable_backups = enable_backups

        # Cache for loaded profiles
        self._cache = {}
        self._cache_mtimes = {}
        self._cache_lock = asyncio.Lock()

        # Ensure directory exists
        self.profiles_dir.mkdir(parents=True, exist_ok=True)

        _LOGGER.info(
            "StorageManager initialized: %s (backups: %s)",
            self.profiles_dir.as_posix().replace(self.hass.config.path(), "/config"),
            "enabled" if enable_backups else "disabled",
        )

    async def save_profile(self, profile_name: str, preset_type: str, profile_data: dict, metadata: dict, global_prefix: str = "") -> bool:
        """
        Save a profile to storage

        Args:
            profile_name: Profile name
            preset_type: Preset type
            profile_data: Profile data (schedule, etc.)
            metadata: Metadata dictionary
            global_prefix: Global prefix for filename

        Returns:
            True if successful
        """
        try:
            clean_name = (profile_name or "").strip()
            if clean_name.lower() in {"", "unavailable", "unknown", "none", "null", "undefined"}:
                _LOGGER.warning("Refusing to save reserved/invalid profile name: %r", profile_name)
                return False
            profile_name = clean_name
            filename = build_profile_filename(preset_type, global_prefix)
            filepath = self.profiles_dir / filename

            # Load existing container or create new
            container = await self._load_container(filepath)

            # Update metadata
            container["meta"] = {
                **container.get("meta", {}),
                **metadata,
                "preset_type": preset_type,
                "global_prefix": global_prefix,
                "updated_at": (dt_util.now().isoformat() if isinstance(getattr(dt_util.now(), "year", None), int) else datetime.now().isoformat()),
            }

            # Add entity info to profile data as requested
            profile_entry = {**profile_data, "updated_at": (dt_util.now().isoformat() if isinstance(getattr(dt_util.now(), "year", None), int) else datetime.now().isoformat())}
            if "enabled_entity" in metadata:
                profile_entry["enabled_entity"] = metadata["enabled_entity"]
            if "profiles_select_entity" in metadata:
                profile_entry["profiles_select_entity"] = metadata["profiles_select_entity"]
            if "target_entity" in metadata:
                profile_entry["target_entity"] = metadata["target_entity"]
            if metadata.get("target_entities"):
                profile_entry["target_entities"] = metadata["target_entities"]

            # Consolidated entities list for easy discovery
            profile_entry["entities"] = [
                *collect_targets(metadata),
                metadata.get("enabled_entity"),
                metadata.get("profiles_select_entity"),
            ]
            # Filter out None values
            profile_entry["entities"] = [e for e in profile_entry["entities"] if e]

            container["profiles"] = container.get("profiles", {})
            container["profiles"][profile_name] = profile_entry

            # Backup if enabled
            if self.enable_backups and await self.hass.async_add_executor_job(filepath.exists):
                await self._create_backup(filepath)

            # Write to disk
            await self._write_json(filepath, container)

            # Update cache
            async with self._cache_lock:
                self._cache[filename] = container
                try:
                    self._cache_mtimes[filename] = await self.hass.async_add_executor_job(os.path.getmtime, filepath)
                except OSError:
                    self._cache_mtimes[filename] = 0

            _LOGGER.info("Profile saved: %s/%s (%d points)", filename, profile_name, len(profile_data.get("schedule", [])))

            return True

        except Exception as e:
            _LOGGER.error("Error saving profile %s: %s", profile_name, e, exc_info=True)
            return False

    async def load_profile_cached(self, filename: str, force_reload: bool = False) -> dict | None:
        """
        Load profile container with caching based on file mtime.

        Args:
            filename: Profile filename
            force_reload: Bypass cache

        Returns:
            Profile container or None
        """
        filepath = self.profiles_dir / filename

        async with self._cache_lock:
            # Check cache if not forcing reload
            if not force_reload and filename in self._cache:
                try:
                    current_mtime = await self.hass.async_add_executor_job(os.path.getmtime, filepath)
                    if current_mtime <= self._cache_mtimes.get(filename, 0):
                        return self._cache[filename]
                except OSError:
                    # File might have been deleted, proceed to load attempt which handles it
                    pass

            # Load from disk
            container = await self._load_container(filepath)

            if container:
                self._cache[filename] = container
                try:
                    self._cache_mtimes[filename] = await self.hass.async_add_executor_job(os.path.getmtime, filepath)
                except OSError:
                    self._cache_mtimes[filename] = 0

            return container

    async def delete_profile(self, profile_name: str, preset_type: str, global_prefix: str = "") -> bool:
        """
        Delete a profile from storage

        Args:
            profile_name: Profile name
            preset_type: Preset type
            global_prefix: Global prefix

        Returns:
            True if successful
        """
        try:
            filename = build_profile_filename(preset_type, global_prefix)
            filepath = self.profiles_dir / filename

            # Load container
            container = await self._load_container(filepath)

            if not container or "profiles" not in container:
                _LOGGER.warning("Profile container not found: %s", filename)
                return False

            # Remove profile
            if profile_name not in container["profiles"]:
                _LOGGER.warning("Profile not found: %s in %s", profile_name, filename)
                return False

            del container["profiles"][profile_name]

            # If empty, delete file
            if not container["profiles"]:
                await self.hass.async_add_executor_job(filepath.unlink, True)
                _LOGGER.info("Deleted empty container: %s", filename)

                # Clear cache
                async with self._cache_lock:
                    self._cache.pop(filename, None)
                    self._cache_mtimes.pop(filename, None)
            else:
                # Update file
                await self._write_json(filepath, container)

                # Update cache
                async with self._cache_lock:
                    self._cache[filename] = container
                    try:
                        self._cache_mtimes[filename] = await self.hass.async_add_executor_job(os.path.getmtime, filepath)
                    except OSError:
                        self._cache_mtimes[filename] = 0

            _LOGGER.info("Profile deleted: %s from %s", profile_name, filename)
            return True

        except Exception as e:
            _LOGGER.error("Error deleting profile %s: %s", profile_name, e, exc_info=True)
            return False

    async def list_profiles(self, preset_type: str | None = None, prefix: str | None = None, force_reload: bool = False) -> list[str]:
        """
        List profile files

        Args:
            preset_type: Filter by preset type
            prefix: Filter by prefix
            force_reload: Clear cache before listing

        Returns:
            List of filenames
        """
        if force_reload:
            await self.clear_cache()

        try:
            matches: list[str] = []

            # Normalize optional prefix once (ensure trailing underscore when comparing to meta)
            norm_prefix_meta = None
            if prefix:
                norm_prefix_meta = prefix if prefix.endswith("_") else f"{prefix}_"

            def _get_files():
                self.profiles_dir.mkdir(parents=True, exist_ok=True)
                return list(self.profiles_dir.glob("cronostar_*.json"))

            # Must run on executor because glob is I/O blocking
            filepaths = await self.hass.async_add_executor_job(_get_files)

            for filepath in filepaths:
                filename = filepath.name
                if "_deleted_" in filename:
                    continue

                # If no filters, include quickly
                if not preset_type and not norm_prefix_meta:
                    matches.append(filename)
                    continue

                # Load container to reliably filter by meta
                data = await self.load_profile_cached(filename)
                if not data:
                    continue

                meta = data.get("meta", {}) if isinstance(data, dict) else {}

                # Check preset filter (prefer meta.preset_type; fall back to root key if needed)
                if preset_type:
                    # Normalize preset types via utility so only 'generic_switch' remains canonical for switch family
                    file_preset = meta.get("preset_type") or data.get("preset_type")
                    try:
                        from ..utils.prefix_normalizer import normalize_preset_type

                        normalized_file_preset = normalize_preset_type(str(file_preset or ""))
                        normalized_requested = normalize_preset_type(str(preset_type))
                    except Exception:
                        normalized_file_preset = str(file_preset or "")
                        normalized_requested = str(preset_type)
                    if normalized_file_preset != normalized_requested:
                        continue

                # Check prefix filter (prefer meta.global_prefix)
                if norm_prefix_meta:
                    file_prefix = meta.get("global_prefix")
                    if file_prefix != norm_prefix_meta:
                        # Fallback to filename-based match only if meta missing
                        if not file_prefix:
                            base_noext = filename[:-5] if filename.endswith(".json") else filename
                            if base_noext.startswith("cronostar_"):
                                rest = base_noext[len("cronostar_") :]
                                base_part, sep, _suffix = rest.rpartition("_")
                                
                                # Compare base parts without 'cronostar_' prefix
                                wanted_base = norm_prefix_meta
                                if wanted_base.startswith("cronostar_"):
                                    wanted_base = wanted_base[len("cronostar_") :]
                                wanted_base = wanted_base.rstrip("_")
                                
                                if base_part != wanted_base:
                                    continue
                            else:
                                continue
                        else:
                            continue

                matches.append(filename)

            matches.sort()
            return matches

        except Exception as e:
            _LOGGER.error("Error listing profiles: %s", e, exc_info=True)
            return []

    async def get_profile_list(self, preset_type: str, global_prefix: str = "") -> list[str]:
        """
        Get list of profile names in a container

        Args:
            preset_type: Preset type
            global_prefix: Global prefix

        Returns:
            List of profile names
        """
        try:
            filename = build_profile_filename(preset_type, global_prefix)
            container = await self.load_profile_cached(filename)

            if not container or "profiles" not in container:
                return []

            return list(container["profiles"].keys())

        except Exception as e:
            _LOGGER.error("Error getting profile list: %s", e, exc_info=True)
            return []

    async def clear_cache(self) -> None:
        """Clear profile cache"""
        async with self._cache_lock:
            self._cache.clear()
            self._cache_mtimes.clear()
            _LOGGER.info("Profile cache cleared")

    async def get_cached_containers(
        self,
        preset_type: str | None = None,
        global_prefix: str | None = None,
    ) -> list[tuple[str, dict]]:
        """Return cached profile containers filtered by meta.

        Args:
            preset_type: Optional preset type to match exactly against meta.preset_type
            global_prefix: Optional global prefix to match exactly against meta.global_prefix

        Returns:
            List of (filename, container) tuples from cache matching the filters.
        """
        norm_prefix = None
        wanted_base = None
        if global_prefix:
            norm_prefix = global_prefix if global_prefix.endswith("_") else f"{global_prefix}_"
            wanted_base = norm_prefix
            if wanted_base.startswith("cronostar_"):
                wanted_base = wanted_base[len("cronostar_") :]
            wanted_base = wanted_base.rstrip("_")

        async with self._cache_lock:
            results: list[tuple[str, dict]] = []
            for fname, container in self._cache.items():
                if not isinstance(container, dict):
                    continue
                meta = container.get("meta", {}) if isinstance(container, dict) else {}
                
                # Filter by preset_type if provided
                if preset_type:
                    # Normalize preset types for comparison
                    file_preset = meta.get("preset_type") or container.get("preset_type")
                    if file_preset != preset_type:
                        # Fallback normalization check
                        try:
                            from ..utils.prefix_normalizer import normalize_preset_type
                            if normalize_preset_type(str(file_preset or "")) != normalize_preset_type(str(preset_type)):
                                continue
                        except Exception:
                            continue

                # Filter by global_prefix if provided
                if norm_prefix:
                    file_prefix = meta.get("global_prefix")
                    if file_prefix != norm_prefix:
                        # Fallback to filename-based match if meta prefix is missing or different
                        # (Handles legacy files or prefix changes)
                        base_noext = fname[:-5] if fname.endswith(".json") else fname
                        if base_noext.startswith("cronostar_"):
                            rest = base_noext[len("cronostar_") :]
                            base_part, _sep, _suffix = rest.rpartition("_")
                            if base_part != wanted_base:
                                continue
                        else:
                            continue

                results.append((fname, container))

            return results

    async def update_active_profile(self, preset_type: str, global_prefix: str, active_profile: str) -> bool:
        """Update the active profile in the container metadata."""
        try:
            from ..utils.filename_builder import build_profile_filename

            filename = build_profile_filename(preset_type, global_prefix)
            filepath = self.profiles_dir / filename

            container = await self._load_container(filepath)
            if not container:
                return False

            container.setdefault("meta", {})
            container["meta"]["last_active_profile"] = active_profile
            container["meta"]["updated_at"] = (dt_util.now().isoformat() if isinstance(getattr(dt_util.now(), "year", None), int) else datetime.now().isoformat())

            await self._write_json(filepath, container)

            # Update cache
            async with self._cache_lock:
                self._cache[filename] = container
                try:
                    self._cache_mtimes[filename] = await self.hass.async_add_executor_job(os.path.getmtime, filepath)
                except OSError:
                    self._cache_mtimes[filename] = 0

            _LOGGER.debug("Updated active profile to '%s' in %s", active_profile, filename)
            return True
        except Exception as e:
            _LOGGER.error("Error updating active profile: %s", e)
            return False

    async def update_enabled_state(self, preset_type: str, global_prefix: str, is_enabled: bool) -> bool:
        """Update the enabled state in the container metadata."""
        try:
            from ..utils.filename_builder import build_profile_filename

            filename = build_profile_filename(preset_type, global_prefix)
            filepath = self.profiles_dir / filename

            container = await self._load_container(filepath)
            if not container:
                return False

            container.setdefault("meta", {})
            container["meta"]["is_enabled"] = is_enabled
            container["meta"]["updated_at"] = (dt_util.now().isoformat() if isinstance(getattr(dt_util.now(), "year", None), int) else datetime.now().isoformat())

            await self._write_json(filepath, container)

            # Update cache
            async with self._cache_lock:
                self._cache[filename] = container
                try:
                    self._cache_mtimes[filename] = await self.hass.async_add_executor_job(os.path.getmtime, filepath)
                except OSError:
                    self._cache_mtimes[filename] = 0

            _LOGGER.debug("Updated enabled state to '%s' in %s", is_enabled, filename)
            return True
        except Exception as e:
            _LOGGER.error("Error updating enabled state: %s", e)
            return False

    async def delete_controller_files(self, global_prefix: str, preset_type: str | None = None) -> bool:
        """
        Delete all profile files associated with a controller prefix.

        Args:
            global_prefix: Controller prefix
            preset_type: Optional preset type to narrow search

        Returns:
            True if any file was deleted
        """
        try:
            files_to_delete = []
            if preset_type:
                filename = build_profile_filename(preset_type, global_prefix)
                files_to_delete.append(filename)
            else:
                files_to_delete = await self.list_profiles(prefix=global_prefix)

            deleted_any = False
            for filename in files_to_delete:
                filepath = self.profiles_dir / filename
                if await self.hass.async_add_executor_job(filepath.exists):
                    await self.hass.async_add_executor_job(filepath.unlink)
                    async with self._cache_lock:
                        self._cache.pop(filename, None)
                        self._cache_mtimes.pop(filename, None)
                    deleted_any = True
                    _LOGGER.info("Deleted controller file: %s", filename)

            return deleted_any
        except Exception as e:
            _LOGGER.error("Error deleting controller files for %s: %s", global_prefix, e)
            return False

    async def _load_container(self, filepath: Path) -> dict:
        """
        Load profile container from disk

        Args:
            filepath: File path

        Returns:
            Profile container or empty dict
        """
        if not await self.hass.async_add_executor_job(filepath.exists):
            return {}

        try:
            content = await self.hass.async_add_executor_job(filepath.read_text, "utf-8")
            data = json.loads(content)

            # Validate structure
            if not isinstance(data, dict):
                _LOGGER.warning("Invalid container format in %s", filepath.name)
                return {}

            return data

        except json.JSONDecodeError as e:
            _LOGGER.error("JSON decode error in %s: %s", filepath.name, e)
            return {}
        except Exception as e:
            _LOGGER.error("Error loading %s: %s", filepath.name, e, exc_info=True)
            return {}

    async def _write_json(self, filepath: Path, data: dict) -> None:
        """
        Write JSON data atomically to disk via a temporary file + os.replace.

        Args:
            filepath: File path
            data: Data to write
        """
        try:
            json_str = json.dumps(data, indent=2, ensure_ascii=False)

            def _atomic_write() -> None:
                filepath.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = filepath.with_suffix(f"{filepath.suffix}.tmp")
                try:
                    tmp_path.write_text(json_str, encoding="utf-8")
                    os.replace(tmp_path, filepath)
                except (PermissionError, FileNotFoundError):
                    # Fallback if parent directory does not allow creating new files but existing file is writable
                    if tmp_path.exists():
                        tmp_path.unlink(missing_ok=True)
                    filepath.write_text(json_str, encoding="utf-8")

            await self.hass.async_add_executor_job(_atomic_write)
        except Exception as e:
            _LOGGER.error("Error writing %s: %s", filepath.name, e, exc_info=True)
            raise

    async def _create_backup(self, filepath: Path) -> None:
        """
        Create backup of existing file

        Args:
            filepath: File to backup
        """
        try:
            timestamp = dt_util.now().strftime("%Y%m%d_%H%M%S")
            backup_name = f"{filepath.stem}_backup_{timestamp}{filepath.suffix}"
            backup_path = filepath.parent / "backups" / backup_name

            def _copy_backup() -> None:
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                backup_path.write_bytes(filepath.read_bytes())

            await self.hass.async_add_executor_job(_copy_backup)

            _LOGGER.debug("Backup created: %s", backup_name)

            # Clean old backups (keep last 10)
            await self._cleanup_old_backups(filepath.stem)

        except Exception as e:
            _LOGGER.warning("Backup creation failed: %s", e, exc_info=True)

    async def _cleanup_old_backups(self, stem: str) -> None:
        """
        Remove old backup files

        Args:
            stem: File stem to match
        """
        try:
            backup_dir = self.profiles_dir / "backups"

            def _get_sorted_backups():
                if not backup_dir.exists():
                    return []
                # Find matching backups
                backups = list(backup_dir.glob(f"{stem}_backup_*.json"))
                # Sort by mtime (stat is blocking)
                backups.sort(key=lambda p: p.stat().st_mtime, reverse=True)
                return backups

            # Must run on executor because glob/stat are I/O blocking
            backups = await self.hass.async_add_executor_job(_get_sorted_backups)

            # Keep only last 10
            for old_backup in backups[10:]:
                await self.hass.async_add_executor_job(old_backup.unlink, True)
                _LOGGER.debug("Removed old backup: %s", old_backup.name)

        except Exception as e:
            _LOGGER.warning("Backup cleanup failed: %s", e, exc_info=True)
