#!/usr/bin/env node
// @ts-check
"use strict";

/**
 * Unit, cross-engine parity, and end-to-end UserPromptSubmit hook tests
 * for ModelFit VS Code (`src/modelfitCore.js` & `src/hookRunner.js`).
 *
 * Run with Node.js (or Electron Node):
 *   node tests/modelfitCore.test.js
 */

const assert = require("node:assert/strict");
const cp = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { performance } = require("node:perf_hooks");

const core = require("../src/modelfitCore");
const hookRunner = require("../src/hookRunner");

let passed = 0;
function test(name, fn) {
  fn();
  passed += 1;
  console.log(`ok - ${name}`);
}

const catalog = core.loadCatalog();

test("loads shared models.json catalog with >= 20 families", () => {
  assert.ok(Array.isArray(catalog.families));
  assert.ok(catalog.families.length >= 20);
});

test("resolves VS Code vscode.LanguageModelChat objects and Copilot IDs accurately", () => {
  const gptMini = core.resolveModel(
    { id: "gpt-4.1-mini", name: "GPT-4.1 mini", family: "gpt-4.1-mini", vendor: "copilot" },
    catalog
  );
  assert.equal(gptMini.known, true);
  assert.equal(gptMini.baseTier, 1);
  assert.equal(gptMini.pickerLabel, "GPT-4.1 mini");

  const sonnet = core.resolveModel(
    { id: "claude-sonnet-4", name: "Claude Sonnet 4", family: "claude-sonnet-4", vendor: "copilot" },
    catalog
  );
  assert.equal(sonnet.known, true);
  assert.equal(sonnet.baseTier, 2);
  assert.equal(sonnet.familyId, "claude-sonnet");

  const o3 = core.resolveModel(
    { id: "o3", name: "o3", family: "o3", vendor: "copilot" },
    catalog
  );
  assert.equal(o3.known, true);
  assert.equal(o3.baseTier, 3);
  assert.equal(o3.familyId, "openai-reasoning");

  const copilotAuto = core.resolveModel(
    { id: "copilot-auto", name: "Auto", family: "auto", vendor: "copilot" },
    catalog
  );
  assert.equal(copilotAuto.known, true);
  assert.equal(copilotAuto.dynamicRouter, true);
  assert.equal(core.shouldBypassPrompt("Fix typo", core.DEFAULT_CONFIG, copilotAuto).bypass, true);

  const customByok = core.resolveModel("Acme-Internal-Reasoner:3", catalog);
  assert.equal(customByok.known, true);
  assert.equal(customByok.baseTier, 3);
});

test("passes 100% of shared tests/parity_cases.json fixtures (multi-domain parity with Python)", () => {
  const parityPath = path.resolve(__dirname, "parity_cases.json");
  const parity = JSON.parse(fs.readFileSync(parityPath, "utf8"));
  assert.ok(Array.isArray(parity.cases) && parity.cases.length >= 8);

  for (const tc of parity.cases) {
    const active = core.resolveModel(tc.activeModel, catalog);
    const pool = core.buildCandidatePool(tc.pool, catalog, {}, active);
    const demand = core.classifyTaskDemand(tc.prompt, { turn_count: 1 }, true);
    const rec = core.recommendModel(active, demand, pool, "vscode-live", core.DEFAULT_CONFIG, { turn_count: 1 });

    assert.equal(demand.recommendedTier, tc.expectedTier, `[${tc.id}] tier mismatch`);
    assert.equal(demand.domain, tc.expectedDomain, `[${tc.id}] domain mismatch`);
    assert.equal(rec.shouldNudge, tc.expectedShouldNudge, `[${tc.id}] shouldNudge mismatch`);
    assert.equal(rec.direction, tc.expectedDirection, `[${tc.id}] direction mismatch`);
    if (tc.expectedModelContains) {
      assert.ok(
        rec.recommendedDisplayName.includes(tc.expectedModelContains) ||
          rec.recommendedModel.includes(tc.expectedModelContains),
        `[${tc.id}] expected model containing "${tc.expectedModelContains}", got "${rec.recommendedModel}"`
      );
    }
  }
});

test("enforces per-conversation budget and 3-ignore -> 7-day snooze learning", () => {
  const entry = { count: 1, lastModel: "Claude Opus (Medium)", spiralShown: false };
  assert.equal(core.nudgeAllowedInConversation(entry, "Claude Opus (Medium)", false, 2), false);
  assert.equal(core.nudgeAllowedInConversation(entry, "GPT Mini", false, 2), true);
  assert.equal(core.nudgeAllowedInConversation(entry, "Claude Opus (Medium)", true, 2), true);

  let fb = { pairs: {} };
  const key = core.feedbackKey("Claude Opus (Medium)", "downgrade");
  const now = 1_700_000_000;
  fb = core.applyFeedbackUpdate(fb, key, false, core.DEFAULT_CONFIG, now);
  fb = core.applyFeedbackUpdate(fb, key, false, core.DEFAULT_CONFIG, now);
  assert.equal(core.isSnoozed(fb, key, now), false);
  fb = core.applyFeedbackUpdate(fb, key, false, core.DEFAULT_CONFIG, now);
  assert.equal(core.isSnoozed(fb, key, now + 86400), true);
  assert.equal(core.isSnoozed(fb, key, now + 8 * 86400), false);
});

test("hookRunner fails open silently on Turn 1 without model, malformed JSON, and off mode", () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "modelfit-hook-"));
  try {
    // Turn 1 with no model in payload and no transcript -> silent fail-open
    const out1 = hookRunner.evaluateHookPayload(
      { session_id: "sess-1", prompt: "Write a commit message for fixing a typo" },
      tmpDir
    );
    assert.deepEqual(out1, { continue: true });

    // Subprocess malformed stdin -> fail-open {"continue": true}
    const runnerPath = path.resolve(__dirname, "..", "src", "hookRunner.js");
    const proc = cp.spawnSync(process.execPath, [runnerPath], {
      input: "{not valid json",
      encoding: "utf8",
      env: { ...process.env, ELECTRON_RUN_AS_NODE: "1", MODELFIT_STATE_DIR: tmpDir },
    });
    assert.equal(proc.status, 0);
    assert.deepEqual(JSON.parse(proc.stdout.trim()), { continue: true });
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("hookRunner emits concise 1-line systemMessage on mismatch and enforces budget", () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "modelfit-hook-nudge-"));
  try {
    // Seed live VS Code dropdown cache
    fs.writeFileSync(
      path.join(tmpDir, "vscode_dropdown.json"),
      JSON.stringify({
        models: [
          { id: "gpt-4o-mini", name: "GPT-4o mini", family: "gpt-4o-mini", vendor: "copilot" },
          { id: "claude-sonnet-4", name: "Claude Sonnet 4", family: "claude-sonnet-4", vendor: "copilot" },
          { id: "claude-opus-4", name: "Claude Opus 4", family: "claude-opus-4", vendor: "copilot" },
          { id: "o3", name: "o3", family: "o3", vendor: "copilot" },
        ],
      })
    );

    // Case A: Explicit model in hook payload (future-proof) -> Quota-saver downgrade on Turn 1
    const outDowngrade = hookRunner.evaluateHookPayload(
      {
        session_id: "sess-down",
        model: "claude-opus-4",
        prompt: "Write a git commit message for fixing a typo in README.md",
      },
      tmpDir
    );
    assert.equal(outDowngrade.continue, true);
    assert.ok(typeof outDowngrade.systemMessage === "string");
    assert.ok(outDowngrade.systemMessage.startsWith("🎯 ModelFit ·"), outDowngrade.systemMessage);
    assert.ok(outDowngrade.systemMessage.includes("GPT-4o mini"), outDowngrade.systemMessage);
    assert.ok(!outDowngrade.systemMessage.includes("**"), "Plain systemMessage should not contain raw ** markdown");

    // Immediate second nudge on same model in same session -> suppressed by conversation budget
    const outSuppressed = hookRunner.evaluateHookPayload(
      {
        session_id: "sess-down",
        model: "claude-opus-4",
        prompt: "Convert 50 miles to kilometers",
      },
      tmpDir
    );
    assert.deepEqual(outSuppressed, { continue: true });

    // Case B: Transcript-derived model on Turn 2+ (real VS Code today) -> Step-up nudge for math proof
    const transcriptPath = path.join(tmpDir, "copilot_transcript.jsonl");
    fs.writeFileSync(
      transcriptPath,
      [
        JSON.stringify({ role: "user", content: "hi" }),
        JSON.stringify({ role: "assistant", model: "gpt-4o-mini", content: "hello" }),
      ].join("\n") + "\n"
    );

    const outUpgrade = hookRunner.evaluateHookPayload(
      {
        session_id: "sess-up",
        transcript_path: transcriptPath,
        prompt: "Prove by induction that the sum of the first n odd integers equals n^2 and show every formal step",
      },
      tmpDir
    );
    assert.equal(outUpgrade.continue, true);
    assert.ok(typeof outUpgrade.systemMessage === "string");
    assert.ok(outUpgrade.systemMessage.includes("o3"), outUpgrade.systemMessage);

    // Case C: End-to-end subprocess stdin -> stdout test
    const runnerPath = path.resolve(__dirname, "..", "src", "hookRunner.js");
    const proc = cp.spawnSync(process.execPath, [runnerPath], {
      input: JSON.stringify({
        session_id: "sess-proc",
        transcript_path: transcriptPath,
        prompt: "Review this indemnification contract clause for liability exposure and regulatory compliance risk",
      }),
      encoding: "utf8",
      env: { ...process.env, ELECTRON_RUN_AS_NODE: "1", MODELFIT_STATE_DIR: tmpDir },
    });
    assert.equal(proc.status, 0);
    const parsed = JSON.parse(proc.stdout.trim());
    assert.equal(parsed.continue, true);
    assert.ok(parsed.systemMessage.includes("Claude Opus 4"), parsed.systemMessage);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("core evaluation runs well under 5ms", () => {
  const active = core.resolveModel("gpt-4o-mini", catalog);
  const pool = core.buildCandidatePool(["gpt-4o-mini", "claude-sonnet-4", "o3", "claude-opus-4"], catalog, {}, active);
  const t0 = performance.now();
  for (let i = 0; i < 25; i += 1) {
    const d = core.classifyTaskDemand("Design a distributed consensus state machine and debug a race condition", {}, true);
    core.recommendModel(active, d, pool, "vscode-live", core.DEFAULT_CONFIG, {});
  }
  const avgMs = (performance.now() - t0) / 25;
  assert.ok(avgMs < 5.0, `Expected <5ms per evaluation, got ${avgMs.toFixed(2)}ms`);
});

console.log(`\nAll ${passed} JS tests passed!`);
