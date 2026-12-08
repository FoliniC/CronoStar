import { describe, it, expect, vi } from "vitest";
import {
  parseTargets,
  getTargetEntities,
  formatTargetEntities,
} from "../src/utils/target_utils.js";
import { validateConfig, extractCardConfig } from "../src/config.js";
import { CardEventHandlers } from "../src/core/CardEventHandlers.js";
import { Step1Preset } from "../src/editor/steps/Step1Preset.js";

describe("target_utils", () => {
  it("parseTargets handles strings, arrays, deduplication, and empty inputs", () => {
    expect(parseTargets(null)).toEqual([]);
    expect(parseTargets("")).toEqual([]);
    expect(parseTargets("switch.a")).toEqual(["switch.a"]);
    expect(parseTargets("switch.a, switch.b; switch.a\nswitch.c")).toEqual([
      "switch.a",
      "switch.b",
      "switch.c",
    ]);
    expect(parseTargets(["climate.a", " climate.b , climate.c ", "climate.a"])).toEqual([
      "climate.a",
      "climate.b",
      "climate.c",
    ]);
  });

  it("getTargetEntities merges target_entity and target_entities preserving primary first", () => {
    expect(getTargetEntities(null)).toEqual([]);
    expect(getTargetEntities({ target_entity: "switch.a" })).toEqual(["switch.a"]);
    expect(
      getTargetEntities({
        target_entity: "switch.a",
        target_entities: ["switch.b", "switch.a", "switch.c"],
      }),
    ).toEqual(["switch.a", "switch.b", "switch.c"]);
    expect(
      getTargetEntities({
        target_entities: ["climate.living", "climate.bedroom"],
      }),
    ).toEqual(["climate.living", "climate.bedroom"]);
  });

  it("formatTargetEntities formats cleanly with fallback", () => {
    expect(formatTargetEntities({}, "—")).toBe("—");
    expect(formatTargetEntities({ target_entity: "switch.a" })).toBe("switch.a");
    expect(
      formatTargetEntities({
        target_entity: "switch.a",
        target_entities: ["switch.a", "switch.b"],
      }),
    ).toBe("switch.a, switch.b");
  });
});

describe("config multi-target normalization", () => {
  it("validateConfig normalizes comma-separated target_entity into target_entities", () => {
    const cfg = validateConfig({
      type: "custom:cronostar-card",
      preset_type: "generic_switch",
      target_entity: "switch.a, switch.b",
    });
    expect(cfg.target_entity).toBe("switch.a");
    expect(cfg.target_entities).toEqual(["switch.a", "switch.b"]);
  });

  it("validateConfig keeps single target without target_entities key", () => {
    const cfg = validateConfig({
      type: "custom:cronostar-card",
      preset_type: "generic_switch",
      target_entity: "switch.a",
      target_entities: ["switch.a"],
    });
    expect(cfg.target_entity).toBe("switch.a");
    expect(cfg.target_entities).toBeUndefined();
  });

  it("extractCardConfig preserves target_entities", () => {
    const extracted = extractCardConfig({
      type: "custom:cronostar-card",
      preset_type: "generic_switch",
      target_entity: "switch.a",
      target_entities: ["switch.a", "switch.b"],
      unknown_key: "ignore",
    });
    expect(extracted.target_entity).toBe("switch.a");
    expect(extracted.target_entities).toEqual(["switch.a", "switch.b"]);
    expect(extracted.unknown_key).toBeUndefined();
  });
});

describe("CardEventHandlers.handleApplyNow multi-target", () => {
  it("sends target_entities when multiple targets are configured", async () => {
    const callService = vi.fn().mockResolvedValue({});
    const card = {
      hass: { callService },
      cronostarReady: true,
      config: {
        target_entity: "switch.a",
        target_entities: ["switch.a", "switch.b"],
        preset_type: "generic_switch",
        global_prefix: "cronostar_test_",
      },
      selectedProfile: "Default",
      hasUnsavedChanges: false,
      stateManager: { getData: () => [{ time: "00:00", value: 1 }] },
      localizationManager: { localize: (_lang, key) => key },
      language: "en",
      requestUpdate: vi.fn(),
    };

    const handlers = new CardEventHandlers(card);
    await handlers.handleApplyNow();

    expect(callService).toHaveBeenCalledWith(
      "cronostar",
      "apply_now",
      expect.objectContaining({
        target_entity: "switch.a",
        target_entities: ["switch.a", "switch.b"],
        profile_name: "Default",
      }),
    );
  });
});

describe("Step1Preset extra targets management", () => {
  it("adds and removes extra targets cleanly", () => {
    const editor = {
      _config: {
        preset_type: "generic_switch",
        target_entity: "switch.a",
      },
      _dispatchConfigChanged: vi.fn(),
      requestUpdate: vi.fn(),
    };
    const step = new Step1Preset(editor);

    step._addExtraTarget("switch.b");
    expect(editor._config.target_entity).toBe("switch.a");
    expect(editor._config.target_entities).toEqual(["switch.a", "switch.b"]);
    expect(editor._dispatchConfigChanged).toHaveBeenCalledWith(true);

    // Duplicate is ignored
    step._addExtraTarget("switch.b");
    expect(editor._config.target_entities).toEqual(["switch.a", "switch.b"]);

    // Add third target
    step._addExtraTarget("switch.c");
    expect(editor._config.target_entities).toEqual([
      "switch.a",
      "switch.b",
      "switch.c",
    ]);

    // Remove second target
    step._removeExtraTarget("switch.b");
    expect(editor._config.target_entities).toEqual(["switch.a", "switch.c"]);

    // Remove last extra target -> target_entities deleted
    step._removeExtraTarget("switch.c");
    expect(editor._config.target_entity).toBe("switch.a");
    expect(editor._config.target_entities).toBeUndefined();

    // _setExtraTargets (used by native ha-selector multiple: true)
    step._setExtraTargets(["switch.b", "switch.a", "switch.c"]);
    expect(editor._config.target_entity).toBe("switch.a");
    expect(editor._config.target_entities).toEqual([
      "switch.a",
      "switch.b",
      "switch.c",
    ]);

    // Clearing extras removes target_entities cleanly
    step._setExtraTargets([]);
    expect(editor._config.target_entity).toBe("switch.a");
    expect(editor._config.target_entities).toBeUndefined();
  });
});
