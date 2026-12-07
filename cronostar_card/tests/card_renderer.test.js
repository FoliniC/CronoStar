// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";

// ─── Mock: lit ────────────────────────────────────────────────────────────────
vi.mock("lit", () => ({
  html: (strings, ...values) => ({ strings, values, __litHtml: true }),
}));

// ─── Mock: ../src/config.js ───────────────────────────────────────────────────────
vi.mock("../src/config.js", () => ({
  CARD_CONFIG_PRESETS: { thermostat: { title: "Boiler" }, boiler: {}, cooling: {} },
  TIMEOUTS: { editingGraceMs: 5000 },
  VERSION: "1.2.3",
  LOGO_URL: "/local/cronostar_card/cronostar-logo.png",
  PREVIEW_IMAGE_URL: "/local/cronostar_card/cronostar-preview.png",
}));

import { CardRenderer } from "../src/core/CardRenderer.js";

function serialize(node) {
  if (node === null || node === undefined) return "";
  if (typeof node === "boolean") return "";
  if (typeof node === "function") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(serialize).join("");
  if (node && node.__litHtml) {
    return node.strings.reduce((acc, str, i) => acc + str + serialize(node.values[i]), "");
  }
  return "";
}

function buildCard(overrides = {}) {
  const base = {
    language: "en",
    config: { target_entity: "sensor.temp", global_prefix: "p_" },
    isEditorInternal: false,
    editorStep: null,
    _lastGoodConfig: null,
    hass: {
        states: {
            "p_enabled": { state: "on" },
            "p_current_profile": { attributes: { options: ["p1"] } }
        },
        callService: vi.fn(),
        localize: vi.fn((k) => k)
    },
    isEnabled: true,
    isEnabledControlled: true,
    isPreview: false,
    isStartup: false,
    isMenuOpen: false,
    isExpandedV: false,
    isExpandedH: false,
    selectedProfile: "default",
    profileOptions: ["default"],
    selectedPreset: "thermostat",
    loggingEnabled: false,
    initialLoadComplete: true,
    cronostarReady: true,
    missingEntities: [],
    awaitingAutomation: false,
    hasUnsavedChanges: false,
    isDragging: false,
    overlaySuppressionUntil: 0,
    lastEditAt: null,
    contextMenu: { show: false },
    outOfSyncDetails: "",
    showUnsavedChangesDialog: false,
    pendingProfileChange: null,
    versionCheckEnabled: false,
    integrationVersion: "1.2.3",

    handleEditConfig: vi.fn(),
    handleDeleteController: vi.fn(),
    handleAddProfile: vi.fn(),
    handleDeleteProfile: vi.fn(),
    setConfig: vi.fn(),
    requestUpdate: vi.fn(),
    updateComplete: Promise.resolve(),

    cardLifecycle: {
      isEditorContext: vi.fn(() => false),
      isPickerPreviewContext: vi.fn(() => false),
      reinitializeCard: vi.fn(),
      registerCard: vi.fn(),
    },
    isEditorContext: vi.fn(() => false),
    isPickerPreviewContext: vi.fn(() => false),
    toggleChart: vi.fn(),
    cardSync: {
        getAwaitingAutomationText: vi.fn(() => "Syncing..."),
        updateAutomationSync: vi.fn()
    },
    profileManager: {
        handleProfileSelection: vi.fn(),
        loadProfile: vi.fn(),
        saveProfile: vi.fn()
    },
    eventHandlers: {
        handlePresetChange: vi.fn(),
        handleSaveProfile: vi.fn(),
        handleApplyNow: vi.fn(),
        handleLoggingToggle: vi.fn(),
        handleLanguageSelect: vi.fn(),
        toggleMenu: vi.fn(),
        handleCardClick: vi.fn(),
        handleSelectAll: vi.fn(),
        handleClearSelection: vi.fn(),
        handleDeleteSelected: vi.fn(),
        handleAlignLeft: vi.fn(),
        handleAlignRight: vi.fn(),
        handleCopySelection: vi.fn(),
        handlePasteSelection: vi.fn(),
        handleHelp: vi.fn()
    },
    localizationManager: {
        localize: vi.fn((lang, key) => key)
    },
    selectionManager: {
        handlePointerMove: vi.fn(),
        handlePointerDown: vi.fn(),
        handlePointerUp: vi.fn()
    }
  };
  return Object.assign(base, overrides);
}

async function executeAllHandlersRecursive(node, customEvent = null) {
  if (!node) return;
  if (Array.isArray(node)) {
    for (const item of node) await executeAllHandlersRecursive(item, customEvent);
    return;
  }
  if (node.__litHtml) {
    for (const val of node.values) {
      if (typeof val === "function") {
        const e = customEvent || {
          stopPropagation: vi.fn(),
          preventDefault: vi.fn(),
          detail: { 
            value: "test-val", 
            config: { some: "cfg", _close_wizard: true }
          },
          target: {
              value: "test-target-val",
              closest: vi.fn(() => ({ open: true, menuOpen: true }))
          }
        };
        try {
          const res = val(e);
          if (res instanceof Promise) await res;
        } catch (err) {
          // ignore
        }
      } else if (typeof val === "object") {
        await executeAllHandlersRecursive(val, customEvent);
      }
    }
  }
}

// Helper to fire with specific detail.config
async function executeWithConfig(node, detailConfig) {
  const customEvent = {
    stopPropagation: vi.fn(),
    preventDefault: vi.fn(),
    detail: { value: "v", config: detailConfig },
    target: { value: "tv", closest: vi.fn(() => ({ open: true })) }
  };
  await executeAllHandlersRecursive(node, customEvent);
}

describe("CardRenderer Exhaustive Coverage", () => {
  it("covers admin validation errors (line 147)", () => {
    const card = buildCard({
      config: {
        view_mode: "admin",
        target_entity: "sensor.x",
        global_prefix: "p_",
        validation: { valid: false, errors: ["Error A", "Error B"] },
      },
    });
    const renderer = new CardRenderer(card);
    const html = serialize(renderer.render());
    expect(html).toContain("Error A");
    expect(html).toContain("Error B");
  });

  it("covers wizard closing 'else' branch (line 282)", async () => {
    const card = buildCard({ isEditorInternal: true, _lastGoodConfig: {} });
    const renderer = new CardRenderer(card);
    const template = renderer.render();
    
    // Call handlers with config but WITHOUT _close_wizard to hit the 'else' branch
    await executeWithConfig(template, { some: "new_cfg" });
    expect(card.requestUpdate).toHaveBeenCalled();
  });

  it("covers main render and all conditional branches", async () => {
    const card = buildCard({
        isMenuOpen: true,
        contextMenu: { show: true },
        missingEntities: ["e1"],
        awaitingAutomation: true,
        showUnsavedChangesDialog: true,
        config: { 
            target_entity: "s.t", 
            enabled_entity: "ib.e",
            profiles_select_entity: "is.p"
        }
    });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers isEditorInternal branch", async () => {
    const card = buildCard({ isEditorInternal: true, _lastGoodConfig: {} });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers view_mode admin branch", async () => {
    const card = buildCard({ config: { view_mode: "admin" } });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
    
    card.config.not_configured = true;
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers not_configured standard branch", async () => {
    const card = buildCard({ config: { not_configured: true } });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
    
    card.cardLifecycle.isEditorContext.mockReturnValue(true);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers isBroken branch", async () => {
    const card = buildCard({ 
        initialLoadComplete: true, 
        config: { target_entity: null } 
    });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("handles null lifecycle and hass in template handlers", async () => {
    const card = buildCard({ 
        isEditorInternal: true, 
        _lastGoodConfig: {},
        cardLifecycle: null,
        hass: null
    });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers missing config branch", () => {
    const card = buildCard();
    card.config = null; // Force null
    const renderer = new CardRenderer(card);
    const result = renderer.render();
    expect(result.strings).toEqual(['']);
  });

  it("covers suffix in title logic", () => {
    const card = buildCard({
      selectedPreset: "thermostat",
      config: {
        global_prefix: "cronostar_thermostat_kitchen_",
        title: undefined
      }
    });
    card.localizationManager.localize.mockImplementation((l, k) => {
        if (k === 'ui.title') return "CronoStar";
        if (k === 'preset.thermostat') return "Thermostat";
        return k;
    });
    const renderer = new CardRenderer(card);
    renderer.render();
  });

  it("covers isPickerPreview variations", async () => {
    const card = buildCard({
      config: { preview_image: "custom.png" }
    });
    card.cardLifecycle.isPickerPreviewContext.mockReturnValue(true);
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers version check and expansion toggles", async () => {
    const card = buildCard({
      versionCheckEnabled: true,
      integrationVersion: "2.0.0",
      isExpandedV: true,
      isExpandedH: true
    });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers context menu item 'Close Menu'", async () => {
    const card = buildCard({
      contextMenu: { show: true, x: 10, y: 10 }
    });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers startup and missing entities overlays", async () => {
    const card = buildCard({
      initialLoadComplete: true,
      cronostarReady: false,
      missingEntities: ["sensor.missing"]
    });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("covers chart rendering when _showChart is true", async () => {
    const card = buildCard({ _showChart: true });
    const renderer = new CardRenderer(card);
    await executeAllHandlersRecursive(renderer.render());
  });

  it("switches to pendingProfileChange via handleProfileSelection after saving in unsaved dialog", async () => {
    const card = buildCard({
      showUnsavedChangesDialog: true,
      pendingProfileChange: "Default",
      selectedProfile: "MassimaDallaRete",
      hasUnsavedChanges: true,
      lastEditAt: 0,
      keyboardHandler: { enable: vi.fn() },
    });
    card.profileManager.lastLoadedProfile = "MassimaDallaRete";

    const renderer = new CardRenderer(card);
    const tree = renderer.render();

    let saveHandler = null;
    const findSaveHandler = (node) => {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) {
        node.forEach(findSaveHandler);
        return;
      }
      if (node.__litHtml) {
        const idx = node.strings.findIndex((s) => s.includes('class="save-btn"'));
        if (idx !== -1) {
          saveHandler = node.values[idx];
          return;
        }
        node.values.forEach(findSaveHandler);
      }
    };
    findSaveHandler(tree);

    expect(typeof saveHandler).toBe("function");
    await saveHandler();

    expect(card.profileManager.saveProfile).toHaveBeenCalledWith("MassimaDallaRete");
    expect(card.profileManager.handleProfileSelection).toHaveBeenCalledWith({
      target: { value: "Default" },
    });
    expect(card.showUnsavedChangesDialog).toBe(false);
    expect(card.pendingProfileChange).toBeNull();
    expect(card.lastEditAt).toBeGreaterThan(0);
  });

  it("switches to pendingProfileChange via handleProfileSelection when discarding in unsaved dialog", async () => {
    const card = buildCard({
      showUnsavedChangesDialog: true,
      pendingProfileChange: "Default",
      selectedProfile: "MassimaDallaRete",
      hasUnsavedChanges: true,
      lastEditAt: 0,
      keyboardHandler: { enable: vi.fn() },
    });
    card.profileManager.lastLoadedProfile = "MassimaDallaRete";

    const renderer = new CardRenderer(card);
    const tree = renderer.render();

    let discardHandler = null;
    const findDiscardHandler = (node) => {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) {
        node.forEach(findDiscardHandler);
        return;
      }
      if (node.__litHtml) {
        const idx = node.strings.findIndex((s) => s.includes('class="discard-btn"'));
        if (idx !== -1) {
          discardHandler = node.values[idx];
          return;
        }
        node.values.forEach(findDiscardHandler);
      }
    };
    findDiscardHandler(tree);

    expect(typeof discardHandler).toBe("function");
    await discardHandler();

    expect(card.profileManager.saveProfile).not.toHaveBeenCalled();
    expect(card.hasUnsavedChanges).toBe(false);
    expect(card.profileManager.handleProfileSelection).toHaveBeenCalledWith({
      target: { value: "Default" },
    });
    expect(card.showUnsavedChangesDialog).toBe(false);
    expect(card.pendingProfileChange).toBeNull();
    expect(card.lastEditAt).toBeGreaterThan(0);
  });

  it("resets ha-select value on Cancel in unsaved dialog", async () => {
    const mockSelect = { value: "Default" };
    const card = buildCard({
      showUnsavedChangesDialog: true,
      pendingProfileChange: "Default",
      selectedProfile: "MassimaDallaRete",
      shadowRoot: { querySelector: vi.fn(() => mockSelect) },
    });

    const renderer = new CardRenderer(card);
    const tree = renderer.render();

    let cancelHandler = null;
    const findCancelHandler = (node) => {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) {
        node.forEach(findCancelHandler);
        return;
      }
      if (node.__litHtml) {
        const idx = node.strings.findIndex((s) => s.includes("Cancel"));
        if (idx > 0 && typeof node.values[idx - 1] === "function") {
          cancelHandler = node.values[idx - 1];
          return;
        }
        node.values.forEach(findCancelHandler);
      }
    };
    findCancelHandler(tree);

    expect(typeof cancelHandler).toBe("function");
    cancelHandler();

    expect(card.showUnsavedChangesDialog).toBe(false);
    expect(card.pendingProfileChange).toBeNull();
    expect(mockSelect.value).toBe("MassimaDallaRete");
  });

  it("shows unsaved * indicator on title, listbox option, and menu after add_profile", async () => {
    const dirtyCard = buildCard({
      hasUnsavedChanges: true,
      isMenuOpen: true,
      selectedProfile: "MassimaDallaRete",
      profileOptions: ["Default", "MassimaDallaRete"],
      config: { target_entity: "sensor.temp", global_prefix: "p_", title: "My Card" },
    });
    const dirtyTree = new CardRenderer(dirtyCard).render();
    const dirtyHtml = serialize(dirtyTree);
    expect(dirtyHtml).toContain("unsaved-indicator");
    expect(dirtyHtml).toContain(" *");
    expect(dirtyHtml).toContain("MassimaDallaRete *");
    expect(dirtyHtml).toContain("Default");
    expect(dirtyHtml).not.toContain("Default *");

    // Verify ha-select .options prop exposes dirty label for closed field display
    let foundOptions = null;
    const findSelectOptions = (node) => {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) {
        node.forEach(findSelectOptions);
        return;
      }
      if (node.__litHtml) {
        for (const v of node.values) {
          if (Array.isArray(v) && v.some((x) => x?.value === "MassimaDallaRete")) {
            foundOptions = v;
            return;
          }
          findSelectOptions(v);
        }
      }
    };
    findSelectOptions(dirtyTree);
    expect(foundOptions).toEqual([
      { value: "Default", label: "Default" },
      { value: "MassimaDallaRete", label: "MassimaDallaRete *" },
    ]);

    const addIdx = dirtyHtml.indexOf("menu.add_profile");
    const saveIdx = dirtyHtml.indexOf("menu.save_profile");
    const delIdx = dirtyHtml.indexOf("menu.delete_profile");
    expect(addIdx).toBeGreaterThan(-1);
    expect(saveIdx).toBeGreaterThan(addIdx);
    expect(delIdx).toBeGreaterThan(saveIdx);

    const cleanCard = buildCard({
      hasUnsavedChanges: false,
      isMenuOpen: true,
      selectedProfile: "MassimaDallaRete",
      profileOptions: ["Default", "MassimaDallaRete"],
      config: { target_entity: "sensor.temp", global_prefix: "p_", title: "My Card" },
    });
    const cleanHtml = serialize(new CardRenderer(cleanCard).render());
    expect(cleanHtml).not.toContain("unsaved-indicator");
    expect(cleanHtml).not.toContain("MassimaDallaRete *");
    expect(cleanHtml).toContain("menu.save_profile");

    await executeAllHandlersRecursive(new CardRenderer(dirtyCard).render());
    expect(dirtyCard.eventHandlers.handleSaveProfile).toHaveBeenCalled();
  });
});
