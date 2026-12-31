// @ts-check
"use strict";

/**
 * ModelFit — VS Code Extension Host (Combined Solution A + Solution B).
 *
 * - Solution A (Passive Copilot Nudges): Lazily syncs the user's live VS Code
 *   dropdown (`vscode.lm.selectChatModels()`) to `~/.modelfit/vscode_dropdown.json`
 *   and offers 1-click global registration of a `UserPromptSubmit` hook via
 *   VS Code's `chat.hookFilesLocations` user setting (zero `.github/` repo clutter).
 * - Solution B (Instant Turn-1 Pre-Flight Advisor): `Cmd+Alt+M` Quick Check,
 *   Status Bar pill, Interactive Fit Card Webview, `#modelfit` LM Tool, and a
 *   non-sticky, zero-token `@modelfit` advisor (never replaces Copilot Agent mode).
 */

const cp = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const vscode = require("vscode");
const core = require("./modelfitCore");

const STATE_DIR = path.join(os.homedir(), ".modelfit");
const SETTINGS_CACHE_PATH = path.join(STATE_DIR, "vscode_settings.json");
const DROPDOWN_CACHE_PATH = path.join(STATE_DIR, "vscode_dropdown.json");
const HOOK_STATE_PATH = path.join(STATE_DIR, "vscode_state.json");
const HOOKS_CONFIG_PATH = path.join(STATE_DIR, "vscode-hooks.json");

const sessionState = {
  /** @type {Array<{ id: string, name: string, family: string, vendor: string, maxInputTokens?: number }>} */
  liveModels: [],
  hasConsentedLm: false,
  /** @type {vscode.Disposable | undefined} */
  lmChangeListener: undefined,
  /** @type {string[]} */
  recentErrors: [],
  consecutiveTerminalErrors: 0,
  lastDraft: "",
};

/** @type {vscode.StatusBarItem | undefined} */
let statusBarItem;

/** @type {vscode.WebviewPanel | undefined} */
let fitCardPanel;

/** @type {vscode.OutputChannel | undefined} */
let outputChannel;

function writeJsonFile(filePath, data) {
  try {
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    fs.writeFileSync(filePath, JSON.stringify(data, null, 2) + "\n", "utf8");
  } catch (_err) {
    // Non-fatal local cache write error
  }
}

function readJsonFile(filePath, fallback) {
  try {
    if (!fs.existsSync(filePath)) return fallback;
    const parsed = JSON.parse(fs.readFileSync(filePath, "utf8"));
    return parsed && typeof parsed === "object" ? parsed : fallback;
  } catch (_err) {
    return fallback;
  }
}

/**
 * Reads ModelFit configuration from VS Code Settings.
 */
function getActiveConfig() {
  const cfg = vscode.workspace.getConfiguration("modelfit");
  return {
    ...core.DEFAULT_CONFIG,
    mode: cfg.get("mode", "nudge"),
    directions: cfg.get("directions", "both"),
    sensitivity: cfg.get("sensitivity", "balanced"),
    maxNudgesPerConversation: cfg.get("maxNudgesPerConversation", 2),
    snoozeAfterIgnored: cfg.get("snoozeAfterIgnored", 3),
    snoozeDays: cfg.get("snoozeDays", 7),
    spiralEscalation: cfg.get("spiralEscalation", true),
    customModels: cfg.get("customModels", {}),
  };
}

/**
 * Mirrors VS Code Settings into ~/.modelfit/vscode_settings.json for hookRunner.js.
 */
function syncSettingsToDisk() {
  const cfg = getActiveConfig();
  writeJsonFile(SETTINGS_CACHE_PATH, cfg);
  return cfg;
}

/**
 * Detects whether Copilot Chat hooks are disabled in VS Code settings (e.g. managed by organization policy).
 */
function isHooksDisabledInSettings() {
  try {
    const chatCfg = vscode.workspace.getConfiguration("chat");
    if (chatCfg.get("useHooks") === false) return true;
    if (chatCfg.get("hooks.enabled") === false) return true;
  } catch (_err) {
    // Ignore on older VS Code / fork builds
  }
  return false;
}

/**
 * Checks whether ModelFit's global UserPromptSubmit hook is currently active and allowed.
 */
function isPassiveHooksEnabled() {
  if (isHooksDisabledInSettings()) return false;
  try {
    const chatCfg = vscode.workspace.getConfiguration("chat");
    const locs = chatCfg.get("hookFilesLocations");
    if (locs && typeof locs === "object") {
      return Boolean(locs[HOOKS_CONFIG_PATH]);
    }
  } catch (_err) {
    // Ignore on older VS Code / fork builds without chat.hookFilesLocations
  }
  return false;
}

/**
 * Builds a cross-platform fail-open hook command pointing to src/hookRunner.js.
 * Prefers `node` on PATH; falls back to VS Code's own bundled Electron runtime (`ELECTRON_RUN_AS_NODE=1`)
 * so users never need Node.js or Python installed externally.
 * @param {string} extensionPath
 */
function buildHookCommand(extensionPath) {
  const runnerPath = path.join(extensionPath, "src", "hookRunner.js");
  let hasNode = false;
  try {
    const check = cp.spawnSync("node", ["-v"], { timeout: 1500, stdio: "ignore" });
    hasNode = check && check.status === 0;
  } catch (_err) {
    hasNode = false;
  }

  if (process.platform === "win32") {
    if (hasNode) {
      return `node "${runnerPath}" 2>nul || echo {"continue":true}`;
    }
    return `cmd /c "set ELECTRON_RUN_AS_NODE=1 && \\"${process.execPath}\\" \\"${runnerPath}\\" 2>nul || echo {\\"continue\\":true}"`;
  }

  if (hasNode) {
    return `node "${runnerPath}" 2>/dev/null || echo '{"continue":true}'`;
  }
  return `ELECTRON_RUN_AS_NODE=1 "${process.execPath}" "${runnerPath}" 2>/dev/null || echo '{"continue":true}'`;
}

/**
 * Registers ~/.modelfit/vscode-hooks.json in VS Code global user settings (chat.hookFilesLocations).
 * @param {vscode.ExtensionContext} context
 */
async function enablePassiveHooks(context) {
  syncSettingsToDisk();
  await refreshDropdownCache(context, true);

  if (isHooksDisabledInSettings()) {
    updateStatusBar();
    vscode.window.showInformationMessage(
      "🎯 ModelFit: Copilot Chat hooks (`chat.useHooks`) are disabled by your settings or organization policy. No problem — Cmd+Alt+M, #modelfit, and @modelfit /check work 100% locally without hooks!"
    );
    return false;
  }

  const hookCommand = buildHookCommand(context.extensionPath);
  const hooksPayload = {
    hooks: {
      UserPromptSubmit: [
        {
          type: "command",
          command: hookCommand,
          timeout: 5,
        },
      ],
    },
  };
  writeJsonFile(HOOKS_CONFIG_PATH, hooksPayload);

  try {
    const chatCfg = vscode.workspace.getConfiguration("chat");
    const existing = chatCfg.get("hookFilesLocations");
    const nextLocations = existing && typeof existing === "object" ? { ...existing } : {};
    nextLocations[HOOKS_CONFIG_PATH] = true;
    await chatCfg.update("hookFilesLocations", nextLocations, vscode.ConfigurationTarget.Global);
    updateStatusBar();
    vscode.window.showInformationMessage(
      "🎯 ModelFit: Passive Copilot Chat nudges enabled globally (via chat.hookFilesLocations)."
    );
    return true;
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    vscode.window.showWarningMessage(
      `🎯 ModelFit wrote ${HOOKS_CONFIG_PATH}, but could not update chat.hookFilesLocations automatically (${msg}). You can still use Cmd+Alt+M and @modelfit /check.`
    );
    return false;
  }
}

/**
 * Unregisters ModelFit's global hook from chat.hookFilesLocations without touching other user hooks.
 */
async function disablePassiveHooks() {
  try {
    const chatCfg = vscode.workspace.getConfiguration("chat");
    const existing = chatCfg.get("hookFilesLocations");
    if (existing && typeof existing === "object" && HOOKS_CONFIG_PATH in existing) {
      const nextLocations = { ...existing };
      delete nextLocations[HOOKS_CONFIG_PATH];
      await chatCfg.update("hookFilesLocations", nextLocations, vscode.ConfigurationTarget.Global);
    }
    updateStatusBar();
    vscode.window.showInformationMessage("🎯 ModelFit: Passive Copilot Chat nudges disabled.");
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    vscode.window.showWarningMessage(`🎯 ModelFit: Could not update chat.hookFilesLocations (${msg}).`);
  }
}

/**
 * Lazily queries vscode.lm.selectChatModels() on user interaction and caches the live dropdown.
 * Never called eagerly inside activate() to avoid unsolicited startup consent popups.
 * @param {vscode.ExtensionContext} context
 * @param {boolean} [userInitiated]
 */
async function refreshDropdownCache(context, userInitiated = false) {
  if (!userInitiated && !sessionState.hasConsentedLm) {
    const cached = readJsonFile(DROPDOWN_CACHE_PATH, { models: [] });
    if (Array.isArray(cached.models) && cached.models.length > 0) {
      sessionState.liveModels = cached.models;
    }
    return sessionState.liveModels;
  }

  if (!vscode.lm || typeof vscode.lm.selectChatModels !== "function") {
    return sessionState.liveModels;
  }

  try {
    const models = await vscode.lm.selectChatModels();
    sessionState.hasConsentedLm = true;
    const normalized = (models || []).map((m) => ({
      id: String(m.id || ""),
      name: String(m.name || m.id || ""),
      family: String(m.family || ""),
      vendor: String(m.vendor || ""),
      maxInputTokens: typeof m.maxInputTokens === "number" ? m.maxInputTokens : undefined,
    }));
    sessionState.liveModels = normalized;
    writeJsonFile(DROPDOWN_CACHE_PATH, {
      updatedAt: new Date().toISOString(),
      models: normalized,
    });

    // Subscribe to live dropdown changes after initial user-initiated discovery
    if (!sessionState.lmChangeListener && typeof vscode.lm.onDidChangeChatModels === "function") {
      sessionState.lmChangeListener = vscode.lm.onDidChangeChatModels(() => {
        refreshDropdownCache(context, true).catch(() => {});
      });
      context.subscriptions.push(sessionState.lmChangeListener);
    }
  } catch (_err) {
    // Gracefully fall back to cached / custom models if user declines consent or provider unavailable
  }
  return sessionState.liveModels;
}

/**
 * Collects live workspace diagnostics + recent terminal errors for error-loop awareness.
 */
function getWorkspaceTrajectory(turnCount = 1) {
  /** @type {string[]} */
  const diagErrors = [];
  try {
    const all = vscode.languages.getDiagnostics();
    for (const [uri, diags] of all) {
      if (uri.scheme !== "file") continue;
      for (const d of diags) {
        if (d.severity === vscode.DiagnosticSeverity.Error) {
          diagErrors.push(`${path.basename(uri.fsPath)}:${d.range.start.line + 1} — ${d.message.slice(0, 100)}`);
          if (diagErrors.length >= 3) break;
        }
      }
      if (diagErrors.length >= 3) break;
    }
  } catch (_err) {
    // Ignore diagnostics errors
  }

  return {
    turn_count: turnCount,
    active_errors: [...diagErrors, ...sessionState.recentErrors.slice(-2)].slice(-3),
    consecutive_errors: sessionState.consecutiveTerminalErrors,
  };
}

/**
 * Evaluates a draft prompt against the user's live dropdown pool (+ custom BYOK models).
 * @param {vscode.ExtensionContext} context
 * @param {string} promptText
 * @param {string | Record<string, any> | null} [activeModelInput]
 * @param {number} [turnCount]
 */
async function analyzePrompt(context, promptText, activeModelInput = null, turnCount = 1) {
  const config = getActiveConfig();
  const catalog = core.loadCatalog();
  const customModels = config.customModels || {};
  const liveModels = await refreshDropdownCache(context, true);

  const activeModel = activeModelInput
    ? core.resolveModel(activeModelInput, catalog, customModels, true)
    : {
        rawName: "",
        displayName: "None selected",
        pickerLabel: "None selected",
        baseTier: 2,
        capability: 2.0,
        cost: 2.0,
        known: false,
      };

  const fallbackDefaults =
    liveModels.length === 0 && Object.keys(customModels).length === 0
      ? ["GPT-4o mini", "Claude Sonnet", "GPT-4o", "o3", "Claude Opus"]
      : [];

  const rawPool = [...liveModels, ...fallbackDefaults];
  const pool = core.buildCandidatePool(rawPool, catalog, customModels, activeModel.known ? activeModel : null);
  const poolSource =
    liveModels.length > 0
      ? "vscode-live"
      : Object.keys(customModels).length > 0
      ? "custom-settings"
      : "default-reference";

  const trajectory = getWorkspaceTrajectory(turnCount);
  const demand = core.classifyTaskDemand(promptText, trajectory, Boolean(config.spiralEscalation));

  const evalActive = activeModel.known
    ? activeModel
    : core.pickBestModelForPrompt(pool, demand) || activeModel;

  const recommendation = core.recommendModel(evalActive, demand, pool, poolSource, config, trajectory);

  return { config, catalog, activeModel, demand, recommendation, pool, poolSource, trajectory };
}

function updateStatusBar() {
  if (!statusBarItem) return;
  const config = getActiveConfig();
  const hooksOn = isPassiveHooksEnabled();
  if (config.mode === "off") {
    statusBarItem.text = "🎯 ModelFit (Off)";
    statusBarItem.tooltip = "ModelFit nudges are off. Click to check a prompt (Cmd+Alt+M).";
  } else if (hooksOn) {
    statusBarItem.text = "🎯 ModelFit";
    statusBarItem.tooltip = `ModelFit Active (${config.sensitivity}, Passive Copilot Nudges: ON). Click to check best model for a prompt (Cmd+Alt+M).`;
  } else {
    statusBarItem.text = "🎯 ModelFit";
    statusBarItem.tooltip = `ModelFit Ready (${config.sensitivity}). Click to check best model for a prompt (Cmd+Alt+M).`;
  }
  statusBarItem.show();
}

/**
 * Opens or updates the Interactive ModelFit Fit Card Webview Panel.
 */
async function openFitCardWebview(context, draftPrompt, activeModelInput = null) {
  const promptText =
    (draftPrompt && draftPrompt.trim()) ||
    sessionState.lastDraft ||
    "Evaluate which model in my dropdown is best for this task";
  sessionState.lastDraft = promptText;

  const { activeModel, demand, recommendation, pool } = await analyzePrompt(
    context,
    promptText,
    activeModelInput,
    1
  );

  if (!fitCardPanel) {
    fitCardPanel = vscode.window.createWebviewPanel(
      "modelfitCard",
      "🎯 ModelFit — Dropdown Fit Evaluation",
      vscode.ViewColumn.Beside,
      { enableScripts: true }
    );
    fitCardPanel.onDidDispose(() => {
      fitCardPanel = undefined;
    });
    fitCardPanel.webview.onDidReceiveMessage(async (msg) => {
      if (!msg || typeof msg !== "object") return;
      if (msg.type === "copyModel" && msg.value) {
        await vscode.env.clipboard.writeText(String(msg.value));
        vscode.window.showInformationMessage(`🎯 ModelFit: Copied "${msg.value}" to clipboard.`);
      } else if (msg.type === "checkAnother") {
        await vscode.commands.executeCommand("modelfit.checkPrompt");
      } else if (msg.type === "toggleHooks") {
        if (isPassiveHooksEnabled()) {
          await disablePassiveHooks();
        } else {
          await enablePassiveHooks(context);
        }
        await openFitCardWebview(context, sessionState.lastDraft, activeModelInput);
      } else if (msg.type === "configureCustom") {
        await vscode.commands.executeCommand("modelfit.configureCustomModels");
      }
    });
  } else {
    fitCardPanel.reveal(vscode.ViewColumn.Beside);
  }

  fitCardPanel.webview.html = core.buildWebviewFitCardHtml(
    promptText,
    activeModel,
    demand,
    recommendation,
    pool,
    isPassiveHooksEnabled(),
    isHooksDisabledInSettings()
  );
}

/**
 * @param {vscode.ExtensionContext} context
 */
function activate(context) {
  syncSettingsToDisk();

  // Keep disk mirror in sync when user changes VS Code settings
  context.subscriptions.push(
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("modelfit") || e.affectsConfiguration("chat.hookFilesLocations")) {
        syncSettingsToDisk();
        updateStatusBar();
      }
    })
  );

  // Track terminal command failures (VS Code 1.93+ Shell Integration)
  if (typeof vscode.window.onDidEndTerminalShellExecution === "function") {
    context.subscriptions.push(
      vscode.window.onDidEndTerminalShellExecution((event) => {
        if (typeof event.exitCode === "number") {
          if (event.exitCode !== 0) {
            sessionState.consecutiveTerminalErrors += 1;
            const cmd =
              event.execution && event.execution.commandLine ? event.execution.commandLine.value : "command";
            sessionState.recentErrors.push(`${cmd} exited with code ${event.exitCode}`);
            if (sessionState.recentErrors.length > 5) sessionState.recentErrors.shift();
          } else {
            sessionState.consecutiveTerminalErrors = 0;
            sessionState.recentErrors = [];
          }
        }
      })
    );
  }

  // Status Bar Item
  statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 95);
  statusBarItem.command = "modelfit.checkPrompt";
  context.subscriptions.push(statusBarItem);
  updateStatusBar();

  // Command 1: Cmd+Alt+M — Check Best Model for Prompt (0 tokens)
  context.subscriptions.push(
    vscode.commands.registerCommand("modelfit.checkPrompt", async () => {
      const editor = vscode.window.activeTextEditor;
      const selected =
        editor && !editor.selection.isEmpty ? editor.document.getText(editor.selection).trim() : "";

      const draft = await vscode.window.showInputBox({
        title: "🎯 ModelFit — Best Model Check (0 tokens)",
        prompt: "Enter any prompt (writing, strategy, math, everyday question, or coding) to find the best model in your dropdown",
        value: selected || sessionState.lastDraft || "",
        placeHolder: "e.g., Prove by induction... or Write a quick reply thanking Sarah...",
      });
      if (!draft || !draft.trim()) return;
      await openFitCardWebview(context, draft.trim());
    })
  );

  // Command 2: Cmd+Alt+Shift+M — Open Fit Card
  context.subscriptions.push(
    vscode.commands.registerCommand("modelfit.openFitCard", async (draft) => {
      await openFitCardWebview(context, typeof draft === "string" ? draft : sessionState.lastDraft);
    })
  );

  // Command 3 & 4: Enable / Disable Passive Copilot Chat Nudges (Solution A)
  context.subscriptions.push(
    vscode.commands.registerCommand("modelfit.enablePassiveHooks", async () => {
      await enablePassiveHooks(context);
    }),
    vscode.commands.registerCommand("modelfit.disablePassiveHooks", async () => {
      await disablePassiveHooks();
    })
  );

  // Command 5: Configure Mode & Sensitivity
  context.subscriptions.push(
    vscode.commands.registerCommand("modelfit.configureMode", async () => {
      const cfg = vscode.workspace.getConfiguration("modelfit");
      const currentMode = cfg.get("mode", "nudge");
      const currentSens = cfg.get("sensitivity", "balanced");
      const pick = await vscode.window.showQuickPick(
        [
          { label: "nudge — Balanced (Recommended, quiet by default)", mode: "nudge", sensitivity: "balanced" },
          { label: "nudge — Conservative (error loops & extreme quota-savers only)", mode: "nudge", sensitivity: "conservative" },
          { label: "nudge — Strict (tighter matching across turns)", mode: "nudge", sensitivity: "strict" },
          { label: "off — Disable passive nudges (Cmd+Alt+M still works)", mode: "off", sensitivity: currentSens },
        ],
        {
          title: `🎯 ModelFit Mode (Current: ${currentMode} / ${currentSens})`,
          placeHolder: "Select ModelFit nudge behavior",
        }
      );
      if (!pick) return;
      await cfg.update("mode", pick.mode, vscode.ConfigurationTarget.Global);
      await cfg.update("sensitivity", pick.sensitivity, vscode.ConfigurationTarget.Global);
      syncSettingsToDisk();
      updateStatusBar();
      vscode.window.showInformationMessage(`🎯 ModelFit updated: ${pick.mode} (${pick.sensitivity}).`);
    })
  );

  // Command 6: Register Custom / BYOK Models
  context.subscriptions.push(
    vscode.commands.registerCommand("modelfit.configureCustomModels", async () => {
      const input = await vscode.window.showInputBox({
        title: "🎯 ModelFit — Add Custom / BYOK Models",
        prompt: "Enter comma-separated models with optional tier (:1 Fast, :2 Balanced, :3 Deep Reasoning)",
        placeHolder: "e.g., DeepSeek-R1:3, Local-Ollama-7B:1, Company-Writer:2",
      });
      if (!input || !input.trim()) return;
      const cfg = vscode.workspace.getConfiguration("modelfit");
      const existing = { ...(cfg.get("customModels", {}) || {}) };
      for (const rawPart of input.split(",")) {
        const part = rawPart.trim();
        if (!part) continue;
        const m = part.match(/^(.+?):([123])$/);
        if (m) {
          existing[m[1].trim()] = { tier: Number(m[2]) };
        } else {
          existing[part] = { tier: 2 };
        }
      }
      await cfg.update("customModels", existing, vscode.ConfigurationTarget.Global);
      syncSettingsToDisk();
      vscode.window.showInformationMessage(
        `🎯 ModelFit saved ${Object.keys(existing).length} custom/BYOK model(s).`
      );
    })
  );

  // Command 7: Reset Learned 7-Day Snoozes
  context.subscriptions.push(
    vscode.commands.registerCommand("modelfit.resetSnoozes", () => {
      const state = readJsonFile(HOOK_STATE_PATH, { conversations: {}, feedback: { pairs: {} } });
      state.feedback = { pairs: {} };
      writeJsonFile(HOOK_STATE_PATH, state);
      vscode.window.showInformationMessage("🎯 ModelFit: Cleared all learned 7-day nudge snoozes.");
    })
  );

  // Command 8: Health Check / Doctor
  context.subscriptions.push(
    vscode.commands.registerCommand("modelfit.runDoctor", async () => {
      const liveModels = await refreshDropdownCache(context, true);
      const catalog = core.loadCatalog();
      const cfg = getActiveConfig();
      const hooksOn = isPassiveHooksEnabled();
      const hooksDisabledBySettings = isHooksDisabledInSettings();
      const report = {
        status: (catalog.families || []).length >= 5 ? "healthy" : "error",
        platform: process.platform,
        nodeVersion: process.version,
        catalogFamilies: (catalog.families || []).length,
        liveDropdownModelsDetected: liveModels.length,
        liveDropdownModels: liveModels.map((m) => m.name || m.id),
        passiveCopilotHooksEnabled: hooksOn,
        passiveCopilotHooksBlockedByPolicyOrSettings: hooksDisabledBySettings,
        hooksFilePath: HOOKS_CONFIG_PATH,
        config: cfg,
      };
      if (!outputChannel) {
        outputChannel = vscode.window.createOutputChannel("ModelFit");
        context.subscriptions.push(outputChannel);
      }
      outputChannel.clear();
      outputChannel.appendLine("🎯 ModelFit — VS Code Health Check (--doctor)");
      outputChannel.appendLine("────────────────────────────────────────────────");
      outputChannel.appendLine(JSON.stringify(report, null, 2));
      outputChannel.show(true);
      vscode.window.showInformationMessage(
        `🎯 ModelFit Doctor: ${report.status} (${liveModels.length} dropdown models, passive hooks: ${hooksOn ? "ON" : "OFF"}).`
      );
    })
  );

  // Strictly Advisory, Non-Sticky @modelfit Chat Participant (0 extra LLM tokens)
  if (vscode.chat && typeof vscode.chat.createChatParticipant === "function") {
    const participant = vscode.chat.createChatParticipant(
      "modelfit.participant",
      async (request, chatContext, stream, _token) => {
        const cmd = String(request.command || "").trim().toLowerCase();
        const promptText = String(request.prompt || "").trim();

        if (cmd === "mode") {
          const cfg = getActiveConfig();
          const hookStateLabel = isHooksDisabledInSettings()
            ? "Disabled by settings / organization policy"
            : isPassiveHooksEnabled()
            ? "ON"
            : "OFF";
          stream.markdown(
            `### 🎯 ModelFit Settings\n` +
              `- **Mode:** \`${cfg.mode}\`\n` +
              `- **Directions:** \`${cfg.directions}\`\n` +
              `- **Sensitivity:** \`${cfg.sensitivity}\`\n` +
              `- **Passive Copilot Hooks:** \`${hookStateLabel}\`\n`
          );
          stream.button({ command: "modelfit.configureMode", title: "⚙️ Change Mode / Sensitivity" });
          return { metadata: { command: "mode" } };
        }

        if (cmd === "setup") {
          const live = await refreshDropdownCache(context, true);
          const cfg = getActiveConfig();
          const hooksBlocked = isHooksDisabledInSettings();
          const hookNote = hooksBlocked
            ? "Disabled by organization/settings (use `Cmd+Alt+M`, `#modelfit`, or `@modelfit /check`)"
            : isPassiveHooksEnabled()
            ? "Enabled"
            : "Not enabled yet";
          stream.markdown(
            `### 🎯 ModelFit Dropdown & BYOK Setup\n` +
              `- **Live Dropdown Models Detected:** ${live.length}\n` +
              `- **Custom / BYOK Overrides:** ${Object.keys(cfg.customModels || {}).length}\n` +
              `- **Passive Copilot Nudges:** ${hookNote}\n`
          );
          stream.button({ command: "modelfit.configureCustomModels", title: "➕ Add Custom / BYOK Models" });
          if (!hooksBlocked && !isPassiveHooksEnabled()) {
            stream.button({ command: "modelfit.enablePassiveHooks", title: "⚡ Enable Passive Copilot Nudges" });
          }
          return { metadata: { command: "setup" } };
        }

        if (cmd === "doctor") {
          await vscode.commands.executeCommand("modelfit.runDoctor");
          stream.markdown("🎯 Opened **ModelFit** health check in the Output panel.");
          return { metadata: { command: "doctor" } };
        }

        // Default or /check: strictly read-only evaluation (0 tokens, never hijacks Copilot!)
        const draft = promptText || "Evaluate my current dropdown selection";
        sessionState.lastDraft = draft;
        const turnCount = Array.isArray(chatContext && chatContext.history)
          ? chatContext.history.filter((t) => "prompt" in t).length + 1
          : 1;

        const { activeModel, demand, recommendation, pool } = await analyzePrompt(
          context,
          draft,
          request.model || null,
          turnCount
        );

        const activeLabel = activeModel.known ? activeModel.pickerLabel || activeModel.displayName : "Not detected";
        const headline = recommendation.shouldNudge
          ? recommendation.userMarkdown
          : `🎯 **ModelFit** · **${activeLabel}** is a good fit here — best pick in your dropdown is **${recommendation.bestForPrompt}**.`;

        stream.markdown(
          `${headline}\n\n` +
            `- **Area:** ${demand.domainLabel} · **Depth:** ${demand.tierLabel} (${demand.demandScore}/100)\n` +
            `- **Best Pick in Dropdown (${pool.length} models):** **${recommendation.bestForPrompt}**\n` +
            `- *${recommendation.bestForPromptReason}*\n\n` +
            `*(0 extra tokens used — switch models in the picker if you'd like, then run normally in Copilot Chat.)*\n`
        );

        stream.button({
          command: "modelfit.openFitCard",
          arguments: [draft],
          title: "📊 Open Fit Card",
        });
        if (!isHooksDisabledInSettings() && !isPassiveHooksEnabled()) {
          stream.button({
            command: "modelfit.enablePassiveHooks",
            title: "⚡ Enable Passive Nudges in Normal Chat",
          });
        }
        return { metadata: { command: cmd || "check", demand, recommendation } };
      }
    );

    participant.iconPath = vscode.Uri.file(path.join(context.extensionPath, "assets", "logo.png"));
    context.subscriptions.push(participant);
  }

  // Register #modelfit Read-Only Language Model Tool (0 extra LLM calls)
  if (
    vscode.lm &&
    typeof vscode.lm.registerTool === "function" &&
    typeof vscode.LanguageModelToolResult === "function" &&
    typeof vscode.LanguageModelTextPart === "function"
  ) {
    context.subscriptions.push(
      vscode.lm.registerTool("modelfit_check", {
        async invoke(options, _token) {
          const input = (options && options.input) || {};
          const draft = String(input.draftPrompt || "").trim();
          const { demand, recommendation, pool, poolSource } = await analyzePrompt(context, draft, null, 1);
          const payload = {
            domain: demand.domainLabel,
            tier: demand.tierLabel,
            demandScore: demand.demandScore,
            bestModelForPrompt: recommendation.bestForPrompt,
            whyBestFit: recommendation.bestForPromptReason,
            poolSource,
            evaluatedModels: pool.map((m) => ({
              name: m.pickerLabel || m.displayName,
              tier: m.baseTier,
            })),
          };
          return new vscode.LanguageModelToolResult([
            new vscode.LanguageModelTextPart(JSON.stringify(payload, null, 2)),
          ]);
        },
      })
    );
  }

  // Polite, one-time welcome notification (adapts cleanly when org policy disables hooks)
  const welcomedKey = "modelfit.welcomed.v1";
  if (!context.globalState.get(welcomedKey) && !isPassiveHooksEnabled()) {
    context.globalState.update(welcomedKey, true);
    if (isHooksDisabledInSettings()) {
      vscode.window
        .showInformationMessage(
          "🎯 ModelFit is ready! Press Cmd+Alt+M (or use @modelfit /check / #modelfit) anytime to find the best model in your dropdown at 0 tokens.",
          "Check a Prompt (Cmd+Alt+M)",
          "Dismiss"
        )
        .then((choice) => {
          if (choice === "Check a Prompt (Cmd+Alt+M)") {
            vscode.commands.executeCommand("modelfit.checkPrompt");
          }
        });
    } else {
      vscode.window
        .showInformationMessage(
          "🎯 ModelFit installed! Want quiet, zero-token model nudges automatically inside Copilot Chat?",
          "Enable Passive Nudges",
          "Check a Prompt (Cmd+Alt+M)",
          "Not Now"
        )
        .then((choice) => {
          if (choice === "Enable Passive Nudges") {
            vscode.commands.executeCommand("modelfit.enablePassiveHooks");
          } else if (choice === "Check a Prompt (Cmd+Alt+M)") {
            vscode.commands.executeCommand("modelfit.checkPrompt");
          }
        });
    }
  }
}

function deactivate() {
  if (statusBarItem) {
    statusBarItem.dispose();
  }
}

module.exports = {
  activate,
  deactivate,
};
