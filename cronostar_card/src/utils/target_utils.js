/**
 * Helpers for handling single or multiple target entities on CronoStar cards.
 *
 * Conventions (matching backend utils/targets.py):
 * - `target_entity` always holds the primary (first) entity ID.
 * - `target_entities` (optional array) holds all controlled entity IDs, primary first.
 */

const SPLIT_RE = /[,;\s]+/;

export function parseTargets(value) {
  if (!value) return [];

  const rawItems = [];
  if (typeof value === "string") {
    rawItems.push(...value.split(SPLIT_RE));
  } else if (Array.isArray(value)) {
    for (const item of value) {
      if (typeof item === "string") {
        rawItems.push(...item.split(SPLIT_RE));
      }
    }
  }

  const out = [];
  for (const item of rawItems) {
    const id = item.trim();
    if (id && !out.includes(id)) {
      out.push(id);
    }
  }
  return out;
}

export function getTargetEntities(config) {
  if (!config || typeof config !== "object") return [];
  return parseTargets([
    ...parseTargets(config.target_entity),
    ...parseTargets(config.target_entities),
  ]);
}

export function formatTargetEntities(config, fallback = "N/A") {
  const targets = getTargetEntities(config);
  return targets.length > 0 ? targets.join(", ") : fallback;
}
