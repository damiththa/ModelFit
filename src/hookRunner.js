#!/usr/bin/env node
// @ts-check
"use strict";

/**
 * ModelFit — Zero-Cost VS Code `UserPromptSubmit` Hook Runner (Solution A).
 *
 * Reads Copilot Agent Hook stdin JSON (`prompt`, `session_id`, `transcript_path`,
 * and optional `model` / `modelName` / `modelId`), evaluates model fit locally
 * in <5ms against the user's live cached dropdown (`~/.modelfit/vscode_dropdown.json`),
 * and emits:
 *   - `{"continue": true}` on good fits, unknown Turn-1 model, Auto, or cooldown/snooze
 *   - `{"continue": true, "systemMessage": "🎯 ModelFit · ..."}` on clear mismatches
 *
 * Strictly fail-open: never throws, never blocks chat, sends 0 tokens to any LLM.
 */

const fs = require("fs");
const os = require("os");
const path = require("path");
const core = require("./modelfitCore");

function getStateDir() {
  if (process.env.MODELFIT_STATE_DIR && process.env.MODELFIT_STATE_DIR.trim()) {
    return path.resolve(process.env.MODELFIT_STATE_DIR.trim());
  }
  return path.join(os.homedir(), ".modelfit");
}

function readJsonSafe(filePath, fallback) {
  try {
    if (!fs.existsSync(filePath)) return fallback;
    const data = JSON.parse(fs.readFileSync(filePath, "utf8"));
    return data && typeof data === "object" ? data : fallback;
  } catch (_err) {
    return fallback;
  }
}

function writeJsonSafe(filePath, data) {
  try {
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    fs.writeFileSync(filePath, JSON.stringify(data, null, 2) + "\n", "utf8");
  } catch (_err) {
    // Ignore persistence errors; hook must remain fail-open
  }
}

/**
 * Evaluates a single UserPromptSubmit hook payload and returns the hook output object.
 * Exported for direct unit testing as well as stdin CLI execution.
 *
 * @param {Record<string, any>} hookInput
 * @param {string} [stateDir]
 */
function evaluateHookPayload(hookInput, stateDir = getStateDir()) {
  if (!hookInput || typeof hookInput !== "object") {
    return { continue: true };
  }

  const settingsPath = path.join(stateDir, "vscode_settings.json");
  const dropdownPath = path.join(stateDir, "vscode_dropdown.json");
  const statePath = path.join(stateDir, "vscode_state.json");

  const storedSettings = readJsonSafe(settingsPath, {});
  const config = { ...core.DEFAULT_CONFIG, ...storedSettings };
  if (String(config.mode || "nudge").toLowerCase() === "off") {
    return { continue: true };
  }

  const catalog = core.loadCatalog();
  const customModels = config.customModels && typeof config.customModels === "object" ? config.customModels : {};

  const promptText = String(hookInput.prompt || hookInput.lastUserInput || "").trim();
  const sessionId = String(hookInput.session_id || hookInput.sessionId || hookInput.conversationId || "").trim();
  const transcriptPath = hookInput.transcript_path || hookInput.transcriptPath || "";

  const trajectory = core.parseVSCodeTranscript(transcriptPath);

  // Prefer explicit model field from hook payload (if provided by VS Code), else fall back to transcript
  const explicitModel = hookInput.model || hookInput.modelName || hookInput.modelId || "";
  const rawActiveModel = explicitModel || trajectory.latest_model || "";

  const dropdownCache = readJsonSafe(dropdownPath, { models: [] });
  const cachedModels = Array.isArray(dropdownCache.models) ? dropdownCache.models : [];

  const activeModel = core.resolveModel(rawActiveModel, catalog, customModels, false);

  const state = readJsonSafe(statePath, { conversations: {}, feedback: { pairs: {} } });
  if (!state.conversations || typeof state.conversations !== "object") state.conversations = {};
  if (!state.feedback || typeof state.feedback !== "object") state.feedback = { pairs: {} };

  const convEntry = sessionId ? state.conversations[sessionId] || null : null;
  const turnCount = Math.max(1, Number(trajectory.turn_count || 1));

  // Learn from previous nudge in this conversation: did the user switch models?
  if (sessionId && convEntry && convEntry.awaitingFeedback && activeModel.known) {
    if (turnCount > Number(convEntry.lastTurn || turnCount) || activeModel.displayName !== convEntry.lastModel) {
      const followed = activeModel.displayName !== convEntry.lastModel;
      state.feedback = core.applyFeedbackUpdate(state.feedback, convEntry.feedbackKey || "", followed, config);
      convEntry.awaitingFeedback = false;
      state.conversations[sessionId] = convEntry;
      writeJsonSafe(statePath, state);
    }
  }

  const bypass = core.shouldBypassPrompt(promptText, config, activeModel);
  if (bypass.bypass) {
    return { continue: true };
  }

  // Build dropdown pool from live VS Code cache + custom BYOK + any transcript-observed models
  const rawPool = [...cachedModels, ...(trajectory.observed_models || [])];
  if (Array.isArray(config.availableModels) && config.availableModels.length > 0) {
    rawPool.push(...config.availableModels);
  }
  const pool = core.buildCandidatePool(rawPool, catalog, customModels, activeModel);
  if (pool.length <= 1) {
    return { continue: true };
  }

  const demand = core.classifyTaskDemand(promptText, trajectory, Boolean(config.spiralEscalation));
  const poolSource = cachedModels.length > 0 ? "vscode-live" : "observed";
  const rec = core.recommendModel(activeModel, demand, pool, poolSource, config, trajectory);

  if (!rec.shouldNudge) {
    return { continue: true };
  }

  const isSpiral = Boolean(demand.isFailureSpiral);
  if (
    !core.nudgeAllowedInConversation(
      convEntry,
      activeModel.displayName,
      isSpiral,
      Number(config.maxNudgesPerConversation || 2)
    )
  ) {
    return { continue: true };
  }

  const fbKey = core.feedbackKey(activeModel.displayName, rec.direction);
  if (!isSpiral && core.isSnoozed(state.feedback, fbKey)) {
    return { continue: true };
  }

  if (sessionId) {
    const prev = convEntry || {};
    state.conversations[sessionId] = {
      count: Number(prev.count || 0) + 1,
      lastTurn: turnCount,
      lastModel: activeModel.displayName,
      recommendedModel: rec.recommendedModel,
      direction: rec.direction,
      spiralShown: Boolean(prev.spiralShown) || isSpiral,
      awaitingFeedback: true,
      feedbackKey: fbKey,
    };
    // Keep conversation map bounded
    const keys = Object.keys(state.conversations);
    if (keys.length > 60) {
      for (const oldKey of keys.slice(0, keys.length - 60)) {
        delete state.conversations[oldKey];
      }
    }
    writeJsonSafe(statePath, state);
  }

  return {
    continue: true,
    systemMessage: rec.plainSystemMessage || rec.userMarkdown,
  };
}

function runStdinMain() {
  let raw = "";
  try {
    raw = fs.readFileSync(0, "utf8").trim();
  } catch (_err) {
    process.stdout.write(JSON.stringify({ continue: true }) + "\n");
    return;
  }
  if (!raw) {
    process.stdout.write(JSON.stringify({ continue: true }) + "\n");
    return;
  }
  try {
    const parsed = JSON.parse(raw);
    const out = evaluateHookPayload(parsed);
    process.stdout.write(JSON.stringify(out) + "\n");
  } catch (_err) {
    process.stdout.write(JSON.stringify({ continue: true }) + "\n");
  }
}

if (require.main === module) {
  runStdinMain();
}

module.exports = {
  getStateDir,
  evaluateHookPayload,
};
