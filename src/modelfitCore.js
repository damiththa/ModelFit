// @ts-check
"use strict";

/**
 * ModelFit Core Engine (Zero-Dependency CommonJS for VS Code).
 *
 * 1:1 port of scripts/modelfit_engine.py sharing ../models.json as the single
 * source of truth across Writing, Research/Strategy, Math/Science, Everyday,
 * and Software Engineering prompts.
 */

const fs = require("fs");
const path = require("path");

const MODELS_PATH = path.resolve(__dirname, "..", "models.json");

const DEFAULT_CONFIG = Object.freeze({
  mode: "nudge", // "nudge" | "off"
  directions: "both", // "both" | "upgrade" | "downgrade"
  sensitivity: "balanced", // "conservative" | "balanced" | "strict"
  maxNudgesPerConversation: 2,
  snoozeAfterIgnored: 3,
  snoozeDays: 7,
  spiralEscalation: true,
  maxTranscriptTurns: 12,
  availableModels: [],
  customModels: {},
});

const TIER_DEFAULTS = Object.freeze({
  1: {
    capability: 1.3,
    cost: 1.05,
    strengths: "Fast responses and low cost for quick questions, short drafts, summaries, and edits",
  },
  2: {
    capability: 2.35,
    cost: 2.15,
    strengths: "Balanced everyday writing, research, analysis, planning, and coding",
  },
  3: {
    capability: 3.1,
    cost: 3.1,
    strengths: "Deep analytical reasoning, strategy, math/logic, policy nuance, and complex architecture",
  },
});

const DOMAIN_LABELS = Object.freeze({
  general: "General & Everyday",
  writing: "Writing & Communication",
  research: "Research, Strategy & Business",
  math_science: "Math, Science & Data",
  coding: "Software & Technical",
});

const BYPASS_PHRASES = new Set([
  "y",
  "yes",
  "yep",
  "yeah",
  "n",
  "no",
  "nope",
  "ok",
  "okay",
  "k",
  "sure",
  "proceed",
  "continue",
  "go ahead",
  "go for it",
  "do it",
  "run it",
  "try it",
  "looks good",
  "sounds good",
  "lgtm",
  "thanks",
  "thank you",
  "thx",
  "done",
  "ship it",
  "approved",
  "approve",
  "confirmed",
  "confirm",
]);

/** @type {Array<[RegExp, number, string, string]>} */
const LIGHT_TASK_PATTERNS = [
  [
    /\b(?:write|draft|generate|suggest)\s+(?:a\s+|the\s+)?(?:git\s+)?(?:commit\s+message|pr\s+title|changelog\s+entry)\b/i,
    -24,
    "drafting a commit message",
    "coding",
  ],
  [
    /\b(?:fix|correct|check|proofread)\s+(?:a\s+|the\s+|this\s+|my\s+)?(?:typo|typos|spelling|grammar|punctuation|indentation|whitespace)\b/i,
    -26,
    "fixing grammar or a typo",
    "writing",
  ],
  [
    /\b(?:write|draft|send)\s+(?:a\s+|an\s+)?(?:quick|short|brief|one-?line)\s+(?:email|reply|response|message|note|slack|dm|subject\s+line|caption|headline|title)\b/i,
    -22,
    "drafting a quick message",
    "writing",
  ],
  [
    /\b(?:rewrite|rephrase|shorten|condense|paraphrase)\s+(?:this\s+)?(?:sentence|line|phrase|paragraph|email|message)\b/i,
    -20,
    "polishing wording",
    "writing",
  ],
  [
    /\btranslate\s+(?:this\s+)?(?:phrase|sentence|line|word|greeting|message|text)\b/i,
    -20,
    "translating text",
    "writing",
  ],
  [
    /\b(?:summarize|tl;?dr)\s+(?:this\s+)?(?:short|brief|paragraph|note|email|message)\b|\bin\s+(?:one|1|two|2|three|3)\s+(?:short\s+)?(?:sentences?|bullets?|lines?|words?)\b/i,
    -20,
    "making a quick summary",
    "general",
  ],
  [
    /\b(?:turn|convert|format|put)\s+(?:this|these|my)?\s*(?:notes?|text|items?|list)?\s*(?:into|as)\s+(?:bullet\s+points?|bullets|a\s+numbered\s+list|a\s+checklist|a\s+simple\s+table)\b/i,
    -20,
    "formatting notes into a list",
    "general",
  ],
  [
    /\bconvert\s+\d+(?:\.\d+)?\s*[a-zA-Z%°]+\s+(?:to|into|in)\s+[a-zA-Z°]+\b/i,
    -24,
    "doing a quick unit conversion",
    "math_science",
  ],
  [
    /^(?:what\s+(?:is|are|does|command|time|day|year)|who\s+(?:is|was|invented|wrote|founded)|when\s+(?:did|was|is)|where\s+is|define\b|meaning\s+of\b|capital\s+of\b|how\s+many\b|how\s+do\s+i\b|show\s+me\s+the\s+command|give\s+me\s+a\s+regex)\b/i,
    -18,
    "looking up a quick answer",
    "general",
  ],
  [
    /\b(?:rename|reformat|prettify|format|indent|sort)\s+(?:this|the|these|all)?\b/i,
    -18,
    "doing a quick rename or format",
    "coding",
  ],
  [
    /\b(?:add|write|update)\s+(?:a\s+|the\s+)?(?:docstring|docstrings|jsdoc|comment|comments|type\s+hint|type\s+annotations?)\b/i,
    -16,
    "adding docstrings or comments",
    "coding",
  ],
  [
    /\b(?:convert|translate)\s+(?:this\s+)?(?:json|yaml|yml|csv|toml|xml|curl)\s+(?:to|into)\b/i,
    -20,
    "converting data formats",
    "coding",
  ],
];

/** @type {Array<[RegExp, number, string, string]>} */
const STANDARD_TASK_PATTERNS = [
  [
    /\b(?:write|draft|create|outline)\s+(?:a\s+|an\s+|the\s+)?(?:blog\s+post|article|essay|newsletter|press\s+release|proposal|report|memo|whitepaper|cover\s+letter|speech|presentation|slide\s+deck|case\s+study)\b/i,
    14,
    "drafting an article or document",
    "writing",
  ],
  [
    /\b(?:compare\s+and\s+contrast|pros\s+and\s+cons|swot|competitive\s+analysis|market\s+overview|prd|product\s+requirements|user\s+stories|project\s+plan|roadmap|meeting\s+agenda|go-?to-?market\s+plan)\b/i,
    14,
    "putting together a plan or comparison",
    "research",
  ],
  [
    /\b(?:lesson\s+plan|study\s+guide|curriculum|training\s+plan|onboarding\s+guide|runbook|sop|itinerary|workout\s+plan)\b/i,
    12,
    "creating a structured guide",
    "general",
  ],
  [
    /\b(?:analyze|interpret|break\s+down|chart|visualize)\s+(?:this\s+|these\s+|the\s+|our\s+)?(?:data|dataset|metrics|numbers|survey|csv|spreadsheet|results|trends|kpis?)\b/i,
    14,
    "analyzing data or metrics",
    "math_science",
  ],
  [
    /\b(?:implement|build|create|add|wire|integrate|expose)\s+(?:a\s+|an\s+|the\s+|new\s+)?(?:endpoint|route|handler|component|hook|service|cli|command|script|middleware|feature|function|class|module)\b/i,
    14,
    "building a feature",
    "coding",
  ],
  [
    /\b(?:write|add|update|fix)\s+(?:unit\s+|integration\s+|e2e\s+)?tests?\b/i,
    12,
    "writing tests",
    "coding",
  ],
  [/\b(?:refactor|extract|decouple|modularize|clean\s+up)\b/i, 12, "refactoring code", "coding"],
  [/\b(?:bug|error|exception|traceback|failing|broken|crash)\b/i, 10, "chasing a bug", "coding"],
];

/** @type {Array<[RegExp, number, string, string]>} */
const DEEP_REASONING_PATTERNS = [
  [
    /\b(?:mathematical\s+proof|prove\s+(?:that|by|why|formally|rigorously)|by\s+induction|by\s+contradiction|theorem|lemma|formal\s+logic|bayesian|causal\s+inference|differential\s+equations?|linear\s+programming|convex\s+optimization|game\s+theory|markov|monte\s+carlo|stochastic)\b/i,
    34,
    "working through a math or logic proof",
    "math_science",
  ],
  [
    /\b(?:derive\s+step[- ]by[- ]step|first[- ]principles\s+derivation|constraint\s+satisfaction|logical\s+fallac(?:y|ies)|multi-?step\s+(?:deduction|proof|derivation))\b/i,
    30,
    "working through a formal derivation",
    "math_science",
  ],
  [
    /\b(?:legal\s+(?:analysis|review|risk)|contract\s+(?:clause|review|redline|indemnification)|regulatory\s+compliance|liability\s+exposure|policy\s+implications|fiduciary|antitrust)\b/i,
    34,
    "reviewing legal or policy nuances",
    "writing",
  ],
  [
    /\b(?:strategic\s+trade-?offs?|financial\s+model(?:ing)?|unit\s+economics|dcf\s+valuation|risk\s+matrix|scenario\s+modeling|decision\s+framework|literature\s+review|systematic\s+review|meta-?analysis|multi-?document\s+synthesis)\b/i,
    32,
    "evaluating strategy and trade-offs",
    "research",
  ],
  [
    /\b(?:architect(?:ure|ural)?|system\s+design|design\s+doc|rfc|trade-?offs?|feasibility|scalab(?:le|ility)|distributed|microservice|consensus|event-?driven|state\s+machine)\b/i,
    26,
    "designing architecture",
    "coding",
  ],
  [
    /\b(?:race\s+condition|deadlock|livelock|concurrency|thread-?safe|atomic|mutex|lock-?free|async\s+bug|event\s+loop\s+block|flaky|intermittent|heisenbug)\b/i,
    30,
    "debugging a race condition",
    "coding",
  ],
  [
    /\b(?:memory\s+leak|bottleneck|profil(?:e|ing)|time\s+complexity|o\(n\^?\d*\)|latency\s+spike|throughput|zero-?copy|cache\s+invalidation)\b/i,
    24,
    "tuning performance",
    "coding",
  ],
  [
    /\b(?:security\s+audit|threat\s+model|vulnerabilit(?:y|ies)|auth(?:entication|orization)\s+bypass|(?:sql|command|code|prompt|ldap|xml|template)\s+injection|xss|csrf|ssrf|privilege\s+escalation|cryptograph\w*)\b/i,
    28,
    "reviewing security",
    "coding",
  ],
  [
    /\b(?:migration\s+plan|zero-?downtime|backwards?-?compatible|breaking\s+changes?|cross-?cutting|end-?to-?end\s+redesign|multi-?repo|monorepo)\b/i,
    24,
    "planning a migration",
    "coding",
  ],
  [
    /\b(?:root\s+cause|postmortem|deep\s+dive|prove|formal(?:ly)?|invariant|edge\s+cases?)\b/i,
    16,
    "digging into a root cause",
    "research",
  ],
];

const FRUSTRATION_PATTERNS = [
  /\bstill\s+(?:not\s+working|broken|failing|fails|wrong|same|getting|crashing)\b/i,
  /\bsame\s+(?:error|issue|bug|problem|output|failure|exception)\b/i,
  /\bdidn'?t\s+(?:work|fix\s+it|help|solve)\b/i,
  /\bdoesn'?t\s+work\b/i,
  /\bwhy\s+is\s+it\s+still\b/i,
  /\bthat\s+broke\b/i,
  /\btry\s+(?:something\s+else|another\s+way|again)\b/i,
];

let _cachedCatalog = null;

/**
 * Loads models.json from disk (cached in-process).
 * @param {string} [modelsPath]
 */
function loadCatalog(modelsPath = MODELS_PATH) {
  if (!modelsPath || modelsPath === MODELS_PATH) {
    if (_cachedCatalog) return _cachedCatalog;
  }
  try {
    const raw = fs.readFileSync(modelsPath, "utf8");
    const parsed = JSON.parse(raw);
    if (parsed && Array.isArray(parsed.families)) {
      if (modelsPath === MODELS_PATH) _cachedCatalog = parsed;
      return parsed;
    }
  } catch (_err) {
    // Fall through to empty catalog
  }
  return { schemaVersion: "1.2.0", thinkingLevels: {}, planPresets: {}, families: [] };
}

/**
 * @param {string} name
 * @returns {number}
 */
function inferHeuristicTier(name) {
  const lower = String(name || "").toLowerCase();
  if (/\b(?:mini|lite|small|fast|nano|flash|haiku|1b|3b|7b|8b)\b/.test(lower)) {
    return 1;
  }
  if (/\b(?:reason\w*|think\w*|r1|opus|ultra|pro[-_\s]*max|xhigh|405b|deep)\b/.test(lower)) {
    return 3;
  }
  return 2;
}

/**
 * @param {string} raw
 * @param {string} displayName
 * @param {number} tier
 * @param {string} [strengths]
 * @param {string[]} [domains]
 * @param {string} [pickerLabel]
 */
function buildCustomResolution(raw, displayName, tier, strengths = "", domains = null, pickerLabel = "") {
  const clamped = Math.max(1, Math.min(3, Number(tier) || 2));
  const defaults = TIER_DEFAULTS[clamped] || TIER_DEFAULTS[2];
  const slug =
    displayName
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "custom-model";
  return {
    rawName: raw,
    familyId: `custom-${slug}`,
    familyName: displayName,
    displayName,
    pickerLabel: pickerLabel || displayName,
    vendor: "byok",
    thinkingLevel: null,
    baseTier: clamped,
    capability: defaults.capability,
    cost: defaults.cost,
    dynamicRouter: false,
    universalInAntigravity: false,
    domains: Array.isArray(domains) && domains.length > 0
      ? [...domains]
      : ["general", "writing", "research", "math_science", "coding"],
    strengths: (strengths || "").trim() || defaults.strengths,
    known: true,
  };
}

/**
 * Normalizes either a string or a vscode.LanguageModelChat-like object into search strings.
 * @param {string | Record<string, any> | null | undefined} input
 */
function extractModelCandidates(input) {
  if (!input) return { raw: "", pickerLabel: "", candidates: [] };
  if (typeof input === "string") {
    const trimmed = input.trim();
    return { raw: trimmed, pickerLabel: trimmed, candidates: trimmed ? [trimmed] : [] };
  }
  if (typeof input === "object") {
    const id = String(input.id || "").trim();
    const family = String(input.family || "").trim();
    const name = String(input.name || "").trim();
    const vendor = String(input.vendor || "").trim();
    const pickerLabel = name || id || family;
    const raw = id || name || family;
    const candidates = [];
    for (const v of [id, family, name, vendor && family ? `${vendor}-${family}` : ""]) {
      if (v && !candidates.includes(v)) candidates.push(v);
    }
    return { raw, pickerLabel, candidates };
  }
  return { raw: "", pickerLabel: "", candidates: [] };
}

/**
 * Resolves a model string or vscode.LanguageModelChat object into capability, cost, tier, and domains.
 * @param {string | Record<string, any> | null | undefined} modelInput
 * @param {Record<string, any>} [catalog]
 * @param {Record<string, any>} [customModels]
 * @param {boolean} [allowHeuristicFallback]
 */
function resolveModel(modelInput, catalog = loadCatalog(), customModels = null, allowHeuristicFallback = false) {
  const { raw, pickerLabel, candidates } = extractModelCandidates(modelInput);
  if (!raw) {
    return {
      rawName: "",
      familyId: "unknown",
      familyName: "Unknown Model",
      displayName: "Unknown Model",
      pickerLabel: "Unknown Model",
      vendor: "unknown",
      thinkingLevel: null,
      baseTier: 2,
      capability: 2.0,
      cost: 2.0,
      dynamicRouter: false,
      universalInAntigravity: false,
      domains: ["general"],
      strengths: "",
      known: false,
    };
  }

  // 1. Inline "Model Name:1|2|3" notation
  const inlineMatch = raw.match(/^(.+?):([123])$/);
  if (inlineMatch) {
    const cleanName = inlineMatch[1].trim();
    return buildCustomResolution(raw, cleanName, Number(inlineMatch[2]));
  }

  // 2. User-registered customModels / BYOK overrides
  if (customModels && typeof customModels === "object") {
    for (const [cname, cmeta] of Object.entries(customModels)) {
      const cleanCname = String(cname || "").trim();
      if (!cleanCname) continue;
      const cnameLower = cleanCname.toLowerCase();
      const matched = candidates.some((c) => {
        const cl = c.toLowerCase();
        return cl === cnameLower || cl.includes(cnameLower);
      });
      if (matched) {
        let ctier = 2;
        let cstrengths = "";
        let cdomains = null;
        if (typeof cmeta === "number") {
          ctier = cmeta;
        } else if (cmeta && typeof cmeta === "object") {
          ctier = Number(cmeta.tier) || 2;
          cstrengths = String(cmeta.strengths || "");
          if (Array.isArray(cmeta.domains)) cdomains = cmeta.domains;
        }
        return buildCustomResolution(raw, cleanCname, ctier, cstrengths, cdomains, pickerLabel || cleanCname);
      }
    }
  }

  // 3. Match against catalog families
  let matchedFamily = null;
  let matchedString = raw;
  for (const fam of catalog.families || []) {
    for (const patStr of fam.patterns || []) {
      let rx;
      try {
        rx = new RegExp(patStr, "i");
      } catch (_rxErr) {
        continue;
      }
      for (const cand of candidates) {
        if (rx.test(cand)) {
          matchedFamily = fam;
          matchedString = cand;
          break;
        }
      }
      if (matchedFamily) break;
    }
    if (matchedFamily) break;
  }

  if (!matchedFamily) {
    if (allowHeuristicFallback) {
      return buildCustomResolution(raw, pickerLabel || raw, inferHeuristicTier(pickerLabel || raw), "", null, pickerLabel || raw);
    }
    return {
      rawName: raw,
      familyId: "unknown",
      familyName: pickerLabel || raw,
      displayName: pickerLabel || raw,
      pickerLabel: pickerLabel || raw,
      vendor: "unknown",
      thinkingLevel: null,
      baseTier: 2,
      capability: 2.0,
      cost: 2.0,
      dynamicRouter: false,
      universalInAntigravity: false,
      domains: ["general"],
      strengths: "",
      known: false,
    };
  }

  if (matchedFamily.dynamicRouter) {
    let disp = "Auto";
    if (/\borchestrator\b/i.test(matchedString)) {
      const paren = matchedString.match(/\(([^)]+)\)/);
      disp = paren ? `Orchestrator (${paren[1].trim()})` : "Orchestrator";
    }
    return {
      rawName: raw,
      familyId: String(matchedFamily.id),
      familyName: String(matchedFamily.displayName || disp),
      displayName: disp,
      pickerLabel: pickerLabel || disp,
      vendor: String(matchedFamily.vendor || "antigravity"),
      thinkingLevel: null,
      baseTier: Number(matchedFamily.baseTier || 3),
      capability: Number(matchedFamily.baseCapability || 3.2),
      cost: Number(matchedFamily.baseCost || 2.0),
      dynamicRouter: true,
      universalInAntigravity: false,
      domains: Array.isArray(matchedFamily.domains) ? [...matchedFamily.domains] : ["general"],
      strengths: String(matchedFamily.strengths || ""),
      known: true,
    };
  }

  let thinkingKey = null;
  let thinkingLabel = null;
  let tierDelta = 0.0;
  let costDelta = 0.0;

  if (matchedFamily.supportsThinkingLevels) {
    const levelsCfg = catalog.thinkingLevels || {};
    for (const lvl of ["xhigh", "high", "medium", "low"]) {
      const linfo = levelsCfg[lvl];
      if (!linfo || typeof linfo !== "object") continue;
      for (const patStr of linfo.patterns || []) {
        let rx;
        try {
          rx = new RegExp(patStr, "i");
        } catch (_e) {
          continue;
        }
        if (candidates.some((c) => rx.test(c))) {
          thinkingKey = lvl;
          thinkingLabel = String(linfo.label || lvl);
          tierDelta = Number(linfo.tierDelta || 0);
          costDelta = Number(linfo.costDelta || 0);
          break;
        }
      }
      if (thinkingKey) break;
    }
  }

  const baseCap = Number(matchedFamily.baseCapability || 2.0);
  const baseCost = Number(matchedFamily.baseCost || 2.0);
  const capability = Math.round(Math.max(0.8, Math.min(3.8, baseCap + tierDelta)) * 100) / 100;
  const cost = Math.round(Math.max(0.6, Math.min(3.8, baseCost + costDelta)) * 100) / 100;

  const famDisplay = String(matchedFamily.displayName || raw);
  const displayName = thinkingLabel ? `${famDisplay} (${thinkingLabel})` : famDisplay;

  return {
    rawName: raw,
    familyId: String(matchedFamily.id || "unknown"),
    familyName: famDisplay,
    displayName,
    pickerLabel: typeof modelInput === "object" && modelInput && modelInput.name ? String(modelInput.name) : displayName,
    vendor: String(matchedFamily.vendor || "unknown"),
    thinkingLevel: thinkingKey,
    baseTier: Number(matchedFamily.baseTier || 2),
    capability,
    cost,
    dynamicRouter: false,
    universalInAntigravity: Boolean(matchedFamily.universalInAntigravity),
    domains: Array.isArray(matchedFamily.domains) ? [...matchedFamily.domains] : ["general"],
    strengths: String(matchedFamily.strengths || ""),
    known: true,
  };
}

/**
 * Classifies prompt & trajectory reasoning demand (0-100 -> Tier 1/2/3) across all domains.
 * @param {string} promptText
 * @param {Record<string, any>} [trajectory]
 * @param {boolean} [spiralEscalation]
 */
function classifyTaskDemand(promptText, trajectory = {}, spiralEscalation = true) {
  const text = String(promptText || "").trim();
  const lower = text.toLowerCase();
  const words = lower.match(/\b\w+\b/g) || [];
  const wordCount = words.length;

  let score = 38;
  /** @type {string[]} */
  const signals = [];
  /** @type {Record<string, number>} */
  const domainVotes = {};

  function vote(dom, weight) {
    domainVotes[dom] = (domainVotes[dom] || 0) + weight;
  }

  let lightHits = 0;
  for (const [rx, delta, label, dom] of LIGHT_TASK_PATTERNS) {
    if (rx.test(lower)) {
      score += delta;
      lightHits += 1;
      signals.push(label);
      vote(dom, 2);
    }
  }

  let stdHits = 0;
  for (const [rx, delta, label, dom] of STANDARD_TASK_PATTERNS) {
    if (rx.test(lower)) {
      score += delta;
      stdHits += 1;
      signals.push(label);
      vote(dom, 2);
    }
  }

  let deepHits = 0;
  for (const [rx, delta, label, dom] of DEEP_REASONING_PATTERNS) {
    if (rx.test(lower)) {
      score += delta;
      deepHits += 1;
      signals.push(label);
      vote(dom, 3);
    }
  }

  const fileMatches =
    text.match(
      /\b[\w./-]+\.(?:py|ts|tsx|js|jsx|go|rs|java|kt|swift|cpp|c|h|cs|rb|php|sql|proto|yaml|yml|json|toml|sh|md|csv|pdf|docx|xlsx)\b/g
    ) || [];
  const uniqueFiles = new Set(fileMatches.map((f) => f.toLowerCase()));
  if (uniqueFiles.size >= 3) {
    score += 16;
    signals.push(`working across ${uniqueFiles.size} files`);
  } else if (uniqueFiles.size === 2) {
    score += 7;
  }

  const hasStackTrace =
    /(?:Traceback \(most recent call last\)|at\s+[\w.$<>]+\s*\([^)]*:\d+:\d+\)|panic:|Exception in thread|Segmentation fault)/.test(
      text
    );
  if (hasStackTrace) {
    score += 16;
    signals.push("reading a stack trace");
    vote("coding", 3);
  }

  const fenceCount = Math.floor((text.split("```").length - 1) / 2);
  if (fenceCount >= 2 || (fenceCount === 1 && text.split(/\r?\n/).length >= 18)) {
    score += 10;
    signals.push("analyzing multi-line content or logs");
  }

  const numberedItems = (text.match(/(?:^|\n)\s*(?:\d+[.)]|[-*])\s+\S+/g) || []).length;
  if (numberedItems >= 4) {
    score += 12;
    signals.push(`working through a ${numberedItems}-part checklist`);
  }

  if (wordCount <= 9 && deepHits === 0 && stdHits === 0 && !hasStackTrace) {
    score -= 16;
    if (signals.length === 0) signals.push("asking something quick");
  } else if (wordCount <= 16 && deepHits === 0 && stdHits === 0 && lightHits === 0 && text.includes("?")) {
    score -= 12;
    signals.push("asking a quick question");
  } else if (wordCount >= 85) {
    score += 12;
    signals.push("working through a detailed brief");
  } else if (wordCount >= 45 && deepHits > 0) {
    score += 8;
  }

  const consecutiveErrors = Number(trajectory.consecutive_errors || 0);
  const activeErrors = Array.isArray(trajectory.active_errors) ? trajectory.active_errors : [];
  const frustration = FRUSTRATION_PATTERNS.some((rx) => rx.test(lower));
  const isFailureSpiral =
    Boolean(spiralEscalation) &&
    (consecutiveErrors >= 2 || (frustration && (consecutiveErrors >= 1 || activeErrors.length > 0)));

  if (isFailureSpiral) {
    score = Math.max(score + 28, 76);
    signals.unshift("hitting the same error again");
  }

  score = Math.max(5, Math.min(98, score));

  let tier;
  let tierLabel;
  let targetCapability;
  if (score < 35) {
    tier = 1;
    tierLabel = "Tier 1 — Fast / Lightweight";
    targetCapability = 1.25;
  } else if (score < 68) {
    tier = 2;
    tierLabel = "Tier 2 — Balanced Everyday Work";
    targetCapability = 2.35;
  } else {
    tier = 3;
    tierLabel = "Tier 3 — Deep Reasoning & Analysis";
    targetCapability = 3.1;
  }

  if (signals.length === 0) {
    signals.push("working on a standard request");
  }

  let detectedDomain = "general";
  let bestVotes = -1;
  for (const [dom, v] of Object.entries(domainVotes)) {
    if (v > bestVotes) {
      bestVotes = v;
      detectedDomain = dom;
    }
  }

  const dedupSignals = [];
  for (const s of signals) {
    if (!dedupSignals.includes(s)) dedupSignals.push(s);
  }

  return {
    demandScore: score,
    recommendedTier: tier,
    tierLabel,
    targetCapability,
    domain: detectedDomain,
    domainLabel: DOMAIN_LABELS[detectedDomain] || "General & Everyday",
    isFailureSpiral,
    hasLightSignal: lightHits > 0,
    signals: dedupSignals.slice(0, 4),
  };
}

/**
 * @param {Record<string, any>} model
 * @param {string} domain
 */
function domainBonus(model, domain) {
  if (!domain || domain === "general") return 0.0;
  const domains = Array.isArray(model.domains) ? model.domains : ["general"];
  if (domains.length === 0) return 0.0;
  if (domains[0] === domain) return 0.55;
  if (domains.slice(0, 2).includes(domain)) return 0.25;
  if (domains.includes(domain)) return 0.08;
  return 0.0;
}

/**
 * Selects the single best-fit model in the dropdown pool for this prompt's tier & domain.
 * @param {Array<Record<string, any>>} pool
 * @param {Record<string, any>} demand
 */
function pickBestModelForPrompt(pool, demand) {
  const concrete = (pool || []).filter((m) => !m.dynamicRouter);
  if (concrete.length === 0) return pool && pool.length > 0 ? pool[0] : null;

  const recTier = Number(demand.recommendedTier || 2);
  const targetCap = Number(demand.targetCapability || 2.35);
  const domain = String(demand.domain || "general");

  if (recTier === 1) {
    const tier1 = concrete.filter((m) => Number(m.baseTier) === 1);
    const cands = tier1.length > 0 ? [...tier1] : [...concrete];
    cands.sort((a, b) => {
      const ka = Math.abs(Number(a.capability) - 1.3) - domainBonus(a, domain) * 0.25;
      const kb = Math.abs(Number(b.capability) - 1.3) - domainBonus(b, domain) * 0.25;
      if (ka !== kb) return ka - kb;
      return Number(a.cost) - Number(b.cost);
    });
    return cands[0];
  }

  if (recTier === 2) {
    const tier2 = concrete.filter((m) => Number(m.capability) >= 2.0 && Number(m.capability) <= 2.75);
    const cands = tier2.length > 0 ? [...tier2] : [...concrete];
    cands.sort((a, b) => {
      const ka = Math.abs(Number(a.capability) - targetCap) - domainBonus(a, domain) * 0.35;
      const kb = Math.abs(Number(b.capability) - targetCap) - domainBonus(b, domain) * 0.35;
      if (ka !== kb) return ka - kb;
      return Number(a.cost) - Number(b.cost);
    });
    return cands[0];
  }

  const meeting = concrete.filter((m) => Number(m.capability) >= targetCap - 0.15);
  if (meeting.length > 0) {
    const cands = [...meeting];
    cands.sort((a, b) => {
      const ka = Number(a.cost) - domainBonus(a, domain);
      const kb = Number(b.cost) - domainBonus(b, domain);
      if (ka !== kb) return ka - kb;
      return Number(b.capability) - Number(a.capability);
    });
    return cands[0];
  }

  const fallback = [...concrete];
  fallback.sort(
    (a, b) => Number(b.capability) + domainBonus(b, domain) - (Number(a.capability) + domainBonus(a, domain))
  );
  return fallback[0];
}

/**
 * Checks whether a prompt should be bypassed (empty, slash command, short confirmation, off, auto).
 * @param {string} promptText
 * @param {Record<string, any>} config
 * @param {Record<string, any> | null} activeModel
 */
function shouldBypassPrompt(promptText, config = DEFAULT_CONFIG, activeModel = null) {
  if (String(config.mode || "nudge").toLowerCase() === "off") {
    return { bypass: true, reason: "ModelFit mode is off" };
  }
  const cleaned = String(promptText || "").trim();
  if (!cleaned) return { bypass: true, reason: "Empty prompt" };
  if (cleaned.startsWith("/")) return { bypass: true, reason: "Slash command" };

  const normalized = cleaned
    .toLowerCase()
    .replace(/[^\w\s]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (BYPASS_PHRASES.has(normalized)) {
    return { bypass: true, reason: "Short conversational confirmation" };
  }
  if (activeModel) {
    if (!activeModel.known) return { bypass: true, reason: "Active model is unknown or unspecified" };
    if (activeModel.dynamicRouter) {
      return { bypass: true, reason: `Active model (${activeModel.displayName}) routes dynamically` };
    }
  }
  return { bypass: false, reason: "" };
}

/**
 * Builds the short, friendly 1-line nudge message.
 * @param {string} intent
 * @param {string} modelLabel
 * @param {string} kind
 * @param {boolean} [plainText]
 */
function buildNudgeText(intent, modelLabel, kind, plainText = false) {
  let tail;
  if (kind === "downgrade") {
    tail = "is lighter and faster for that.";
  } else if (kind === "spiral") {
    tail = "might help break through.";
  } else {
    tail = "is a stronger fit for that.";
  }
  if (plainText) {
    return `🎯 ModelFit · Seems like you're ${intent} — ${modelLabel} ${tail}`;
  }
  return `🎯 **ModelFit** · Seems like you're ${intent} — **${modelLabel}** ${tail}`;
}

/**
 * Builds a deduplicated resolved pool from live VS Code models + custom BYOK models.
 * @param {Array<string | Record<string, any>>} rawModels
 * @param {Record<string, any>} [catalog]
 * @param {Record<string, any>} [customModels]
 * @param {Record<string, any> | null} [activeModel]
 */
function buildCandidatePool(rawModels, catalog = loadCatalog(), customModels = {}, activeModel = null) {
  /** @type {Array<[string | Record<string, any>, boolean]>} */
  const items = [];
  for (const m of rawModels || []) {
    if (m) items.push([m, true]);
  }
  if (customModels && typeof customModels === "object") {
    for (const cm of Object.keys(customModels)) {
      if (cm && cm.trim()) items.push([cm.trim(), true]);
    }
  }
  if (activeModel && activeModel.known) {
    items.push([activeModel.rawName || activeModel.displayName, true]);
  }

  const resolved = [];
  const seen = new Set();
  for (const [item, allowFallback] of items) {
    const res = resolveModel(item, catalog, customModels, allowFallback);
    if (!res.known) continue;
    const key = (res.pickerLabel || res.displayName).toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      resolved.push(res);
    }
  }
  return resolved;
}

/**
 * Compares activeModel against task demand & available dropdown pool.
 * @param {Record<string, any>} activeModel
 * @param {Record<string, any>} demand
 * @param {Array<Record<string, any>>} pool
 * @param {string} poolSource
 * @param {Record<string, any>} [config]
 * @param {Record<string, any>} [trajectory]
 */
function recommendModel(
  activeModel,
  demand,
  pool,
  poolSource = "vscode-live",
  config = DEFAULT_CONFIG,
  trajectory = {}
) {
  const directions = String(config.directions || "both").toLowerCase();
  const sensitivity = String(config.sensitivity || "balanced").toLowerCase();
  const turnCount = Number(trajectory.turn_count || 1) || 1;
  const activeErrors = Array.isArray(trajectory.active_errors) ? trajectory.active_errors : [];
  const isSpiral = Boolean(demand.isFailureSpiral);
  const recTier = Number(demand.recommendedTier || 2);
  const targetCap = Number(demand.targetCapability || 2.35);
  const demandScore = Number(demand.demandScore || 40);
  const domain = String(demand.domain || "general");
  const domainLabel = String(demand.domainLabel || "General & Everyday");
  const hasLightSignal = Boolean(demand.hasLightSignal);
  const activeCap = Number(activeModel.capability || 2.0);
  const activeCost = Number(activeModel.cost || 2.0);

  const concrete = (pool || []).filter((m) => !m.dynamicRouter);
  const bestOverall = pickBestModelForPrompt(pool, demand);
  const bestName = bestOverall ? bestOverall.pickerLabel || bestOverall.displayName : activeModel.displayName;
  const bestWhy =
    bestOverall && bestOverall.strengths
      ? `Best match in your dropdown for ${domainLabel} (${demand.tierLabel}): ${bestOverall.strengths}`
      : `Best match in your dropdown for ${demand.tierLabel}.`;

  let upgradeOk;
  let downMinCost;
  let downSaving;
  let downMaxTurn;
  let downMaxScore;
  let downNeedLight;

  if (sensitivity === "strict") {
    upgradeOk = targetCap - activeCap >= 0.55;
    downMinCost = 2.2;
    downSaving = 0.85;
    downMaxTurn = 999;
    downMaxScore = 34;
    downNeedLight = false;
  } else if (sensitivity === "conservative") {
    upgradeOk = false;
    downMinCost = 3.2;
    downSaving = 1.4;
    downMaxTurn = 1;
    downMaxScore = 14;
    downNeedLight = true;
  } else {
    upgradeOk = recTier === 3 && demandScore >= 72 && activeCap < 2.0;
    downMinCost = 2.75;
    downSaving = 1.15;
    downMaxTurn = 1;
    downMaxScore = 22;
    downNeedLight = true;
  }

  const spiralOk = isSpiral && activeCap < 3.0;
  const intent = (demand.signals && demand.signals[0]) || "working on this";
  const signalsSummary = (demand.signals || []).slice(0, 2).join(", ");

  function makeNudge(direction, modelObj, kind) {
    const label = modelObj.pickerLabel || modelObj.displayName;
    return {
      shouldNudge: true,
      direction,
      recommendedModel: label,
      recommendedDisplayName: modelObj.displayName,
      bestForPrompt: bestName,
      bestForPromptReason: bestWhy,
      reason: `Seems like you're ${intent}; ${label} fits that better than ${activeModel.pickerLabel || activeModel.displayName}.`,
      userMarkdown: buildNudgeText(intent, label, kind, false),
      plainSystemMessage: buildNudgeText(intent, label, kind, true),
      poolSource,
    };
  }

  // 1. Step-Up
  if ((directions === "both" || directions === "upgrade") && (upgradeOk || spiralOk)) {
    const stronger = concrete.filter((m) => Number(m.capability) >= activeCap + 0.35);
    if (stronger.length > 0) {
      const meeting = stronger.filter((m) => Number(m.capability) >= targetCap - 0.15);
      let best;
      if (meeting.length > 0) {
        meeting.sort((a, b) => {
          const ka = Number(a.cost) - domainBonus(a, domain);
          const kb = Number(b.cost) - domainBonus(b, domain);
          if (ka !== kb) return ka - kb;
          return Number(a.capability) - Number(b.capability);
        });
        best = meeting[0];
      } else {
        stronger.sort(
          (a, b) => Number(b.capability) + domainBonus(b, domain) - (Number(a.capability) + domainBonus(a, domain))
        );
        best = stronger[0];
      }
      return makeNudge("upgrade", best, spiralOk && !upgradeOk ? "spiral" : "upgrade");
    }
  }

  // 2. Step-Down (Quota & Latency Saver)
  const canDowngrade =
    (directions === "both" || directions === "downgrade") &&
    recTier === 1 &&
    demandScore <= downMaxScore &&
    (hasLightSignal || !downNeedLight) &&
    turnCount <= downMaxTurn &&
    !isSpiral &&
    activeErrors.length === 0 &&
    activeCost >= downMinCost;

  if (canDowngrade) {
    let lighter = concrete.filter(
      (m) => Number(m.baseTier) === 1 && activeCost - Number(m.cost) >= downSaving
    );
    if (lighter.length === 0) {
      lighter = concrete.filter(
        (m) => Number(m.capability) >= 1.1 && activeCost - Number(m.cost) >= downSaving
      );
    }
    if (lighter.length > 0) {
      lighter.sort((a, b) => {
        const ka = Math.abs(Number(a.capability) - 1.3) - domainBonus(a, domain) * 0.4;
        const kb = Math.abs(Number(b.capability) - 1.3) - domainBonus(b, domain) * 0.4;
        if (ka !== kb) return ka - kb;
        return Number(a.cost) - Number(b.cost);
      });
      return makeNudge("downgrade", lighter[0], "downgrade");
    }
  }

  return {
    shouldNudge: false,
    direction: "none",
    recommendedModel: activeModel.pickerLabel || activeModel.displayName,
    recommendedDisplayName: activeModel.displayName,
    bestForPrompt: bestName,
    bestForPromptReason: bestWhy,
    reason: `${activeModel.pickerLabel || activeModel.displayName} is a good fit for ${demand.tierLabel} (${signalsSummary}).`,
    userMarkdown: "",
    plainSystemMessage: "",
    poolSource,
  };
}

/**
 * Per-conversation nudge budget (max 2 nudges per chat; silent until model switch, +1 spiral rescue).
 */
function nudgeAllowedInConversation(convEntry, activeModelName, isSpiral, maxPerConversation = 2) {
  if (!convEntry || typeof convEntry !== "object" || Object.keys(convEntry).length === 0) {
    return true;
  }
  if (isSpiral && !convEntry.spiralShown) return true;
  if (Number(convEntry.count || 0) >= Math.max(1, Number(maxPerConversation) || 2)) {
    return false;
  }
  if (convEntry.lastModel && convEntry.lastModel !== activeModelName) {
    return true;
  }
  return false;
}

function feedbackKey(activeModelName, direction) {
  return `${String(activeModelName || "").toLowerCase()}|${String(direction || "").toLowerCase()}`;
}

/**
 * Updates in-memory snooze feedback map; after N ignores of same nudge type, snooze for D days.
 */
function applyFeedbackUpdate(feedbackState, key, followed, config = DEFAULT_CONFIG, nowSec = Date.now() / 1000) {
  const next = { pairs: { ...(feedbackState && feedbackState.pairs ? feedbackState.pairs : {}) } };
  const pair = { ...(next.pairs[key] || { ignored: 0, snoozedUntil: 0 }) };
  if (followed) {
    pair.ignored = 0;
  } else {
    pair.ignored = Number(pair.ignored || 0) + 1;
    const limit = Math.max(1, Number(config.snoozeAfterIgnored || 3));
    if (pair.ignored >= limit) {
      const days = Math.max(1, Number(config.snoozeDays || 7));
      pair.snoozedUntil = nowSec + 86400 * days;
      pair.ignored = 0;
    }
  }
  next.pairs[key] = pair;
  return next;
}

function isSnoozed(feedbackState, key, nowSec = Date.now() / 1000) {
  const pair = feedbackState && feedbackState.pairs ? feedbackState.pairs[key] : null;
  return Boolean(pair && Number(pair.snoozedUntil || 0) > nowSec);
}

/**
 * Fail-open parser for VS Code / Copilot JSON or JSONL transcripts.
 * Never throws; extracts best-effort latest model ID, turn count, and consecutive error count.
 * @param {string | null | undefined} transcriptPath
 */
function parseVSCodeTranscript(transcriptPath) {
  const empty = {
    turn_count: 1,
    latest_model: "",
    consecutive_errors: 0,
    active_errors: [],
    observed_models: [],
  };
  if (!transcriptPath || typeof transcriptPath !== "string") return empty;
  try {
    if (!fs.existsSync(transcriptPath)) return empty;
    const raw = fs.readFileSync(transcriptPath, "utf8").trim();
    if (!raw) return empty;

    /** @type {any[]} */
    let entries = [];
    if (raw.startsWith("[") || raw.startsWith("{")) {
      try {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          entries = parsed;
        } else if (parsed && Array.isArray(parsed.requests)) {
          entries = parsed.requests;
        } else if (parsed && Array.isArray(parsed.turns)) {
          entries = parsed.turns;
        } else if (parsed && Array.isArray(parsed.messages)) {
          entries = parsed.messages;
        } else if (parsed && typeof parsed === "object") {
          entries = [parsed];
        }
      } catch (_jsonErr) {
        // Fall through to JSONL line-by-line parsing
      }
    }

    if (entries.length === 0) {
      const lines = raw.split(/\r?\n/).slice(-200);
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        try {
          entries.push(JSON.parse(trimmed));
        } catch (_lineErr) {
          // Ignore unparseable line
        }
      }
    }

    let latestModel = "";
    let userTurns = 0;
    let consecutiveErrors = 0;
    /** @type {string[]} */
    const activeErrors = [];
    /** @type {string[]} */
    const observedModels = [];

    function captureModel(val) {
      if (!val) return;
      let m = "";
      if (typeof val === "string") m = val.trim();
      else if (typeof val === "object") m = String(val.id || val.family || val.name || "").trim();
      if (m && m.toLowerCase() !== "none") {
        latestModel = m;
        if (!observedModels.includes(m)) observedModels.push(m);
      }
    }

    for (const item of entries) {
      if (!item || typeof item !== "object") continue;

      const role = String(item.role || item.type || "").toLowerCase();
      if (role === "user" || role === "user_input" || typeof item.message === "object" || typeof item.prompt === "string") {
        userTurns += 1;
      }

      captureModel(item.model);
      captureModel(item.modelId);
      captureModel(item.modelName);
      captureModel(item.selectedModel);
      if (item.result && typeof item.result === "object") {
        captureModel(item.result.model);
        captureModel(item.result.modelId);
        if (item.result.metadata && typeof item.result.metadata === "object") {
          captureModel(item.result.metadata.model);
          captureModel(item.result.metadata.modelId);
        }
      }
      if (item.metadata && typeof item.metadata === "object") {
        captureModel(item.metadata.model);
        captureModel(item.metadata.modelId);
      }

      const exitCode = item.exit_code !== undefined ? item.exit_code : item.exitCode;
      const content = String(item.content || item.error || "");
      const isErr =
        (typeof exitCode === "number" && exitCode !== 0) ||
        String(item.status || "").toUpperCase() === "ERROR" ||
        /(?:The\s+)?[Cc]ommand exited with code [1-9]\d*/.test(content);
      const isOk =
        (typeof exitCode === "number" && exitCode === 0) ||
        /(?:The\s+)?[Cc]ommand exited with code 0\b/.test(content);

      if (isErr) {
        consecutiveErrors += 1;
        activeErrors.push(content.slice(0, 120) || "Tool error");
      } else if (isOk) {
        consecutiveErrors = 0;
        activeErrors.length = 0;
      }
    }

    return {
      turn_count: Math.max(1, userTurns),
      latest_model: latestModel,
      consecutive_errors: consecutiveErrors,
      active_errors: activeErrors.slice(-3),
      observed_models: observedModels,
    };
  } catch (_err) {
    return empty;
  }
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Builds the VS Code Webview HTML for the ModelFit Interactive Fit Card.
 */
function buildWebviewFitCardHtml(
  promptText,
  activeModel,
  demand,
  recommendation,
  pool,
  hooksEnabled = false,
  hooksDisabledByPolicy = false
) {
  const score = Number(demand.demandScore || 0);
  const bestName = String(recommendation.bestForPrompt || recommendation.recommendedModel || "");
  const shouldNudge = Boolean(recommendation.shouldNudge);
  const direction = String(recommendation.direction || "none");

  let badgeText = "Good Fit";
  let badgeColor = "var(--vscode-charts-green, #34d399)";
  if (shouldNudge && direction === "upgrade") {
    badgeText = "Stronger Model Suggested";
    badgeColor = "var(--vscode-charts-yellow, #fbbf24)";
  } else if (shouldNudge && direction === "downgrade") {
    badgeText = "Lighter Model Available";
    badgeColor = "var(--vscode-charts-blue, #38bdf8)";
  }

  const signalsHtml = (demand.signals || [])
    .map((s) => `<span class="chip">${escapeHtml(s)}</span>`)
    .join("");

  const sortedPool = [...(pool || [])].sort((a, b) => Number(a.capability) - Number(b.capability));
  const bestLower = bestName.toLowerCase();
  const activeLabel = activeModel && activeModel.known ? activeModel.pickerLabel || activeModel.displayName : "";
  const activeLower = activeLabel.toLowerCase();

  const rowsHtml =
    sortedPool
      .map((m) => {
        const label = m.pickerLabel || m.displayName;
        const isBest = label.toLowerCase() === bestLower;
        const isAct = activeLower && label.toLowerCase() === activeLower;
        let tag = "";
        if (isBest && isAct) tag = `<span class="tag ok">Active &amp; Best Pick</span>`;
        else if (isBest) tag = `<span class="tag best">★ Best Pick</span>`;
        else if (isAct) tag = `<span class="tag cur">Current</span>`;
        return (
          `<div class="row ${isBest ? "best-row" : ""}">` +
          `<div><strong>${escapeHtml(label)}</strong> <span class="muted">Tier ${m.baseTier} · ${escapeHtml(
            (m.strengths || "").slice(0, 72)
          )}</span></div>` +
          `<div>${tag}</div></div>`
        );
      })
      .join("\n") || `<div class="muted">No dropdown models detected yet. Click Refresh Dropdown below.</div>`;

  const hookBtnHtml = hooksDisabledByPolicy
    ? ""
    : `<button class="sec" onclick="send('toggleHooks')">${
        hooksEnabled ? "Passive Copilot Nudges: ON" : "Enable Passive Copilot Nudges"
      }</button>`;

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ModelFit Evaluation</title>
  <style>
    body {
      font-family: var(--vscode-font-family, -apple-system, BlinkMacSystemFont, sans-serif);
      color: var(--vscode-foreground);
      background: var(--vscode-editor-background);
      margin: 0;
      padding: 16px;
      line-height: 1.45;
    }
    .hdr { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--vscode-widget-border, rgba(128,128,128,0.25)); }
    .title { font-size: 16px; font-weight: 700; }
    .muted { color: var(--vscode-descriptionForeground); font-size: 12px; }
    .badge { padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; border: 1px solid ${badgeColor}; color: ${badgeColor}; }
    .prompt-box { margin: 12px 0; padding: 10px 12px; border-radius: 6px; background: var(--vscode-editorWidget-background); border: 1px solid var(--vscode-widget-border, rgba(128,128,128,0.25)); font-family: var(--vscode-editor-font-family, monospace); font-size: 12px; }
    .bar-bg { height: 8px; border-radius: 999px; background: var(--vscode-editorWidget-background); overflow: hidden; margin: 8px 0 12px; border: 1px solid var(--vscode-widget-border, rgba(128,128,128,0.2)); }
    .bar-fill { height: 100%; width: ${score}%; background: ${badgeColor}; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
    .chip { font-size: 11px; padding: 2px 8px; border-radius: 4px; background: var(--vscode-badge-background); color: var(--vscode-badge-foreground); }
    .summary { padding: 10px 12px; border-radius: 6px; background: var(--vscode-editorWidget-background); border-left: 3px solid ${badgeColor}; margin-bottom: 14px; font-size: 13px; }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
    button { cursor: pointer; border: none; border-radius: 4px; padding: 6px 12px; font-size: 12px; font-weight: 600; background: var(--vscode-button-background); color: var(--vscode-button-foreground); }
    button.sec { background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); }
    .rows { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; }
    .row { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 6px; background: var(--vscode-editorWidget-background); border: 1px solid var(--vscode-widget-border, rgba(128,128,128,0.2)); font-size: 12px; }
    .best-row { border-color: ${badgeColor}; }
    .tag { font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 999px; white-space: nowrap; }
    .tag.ok { color: var(--vscode-charts-green, #34d399); border: 1px solid var(--vscode-charts-green, #34d399); }
    .tag.best { color: ${badgeColor}; border: 1px solid ${badgeColor}; }
    .tag.cur { color: var(--vscode-descriptionForeground); border: 1px solid var(--vscode-widget-border, rgba(128,128,128,0.35)); }
  </style>
</head>
<body>
  <div class="hdr">
    <div>
      <div class="title">🎯 ModelFit — Dropdown Fit Evaluation</div>
      <div class="muted">${escapeHtml(demand.domainLabel)} · ${escapeHtml(demand.tierLabel)} · Score: <b>${score}/100</b></div>
    </div>
    <span class="badge">${escapeHtml(badgeText)}</span>
  </div>
  <div class="prompt-box">&ldquo;${escapeHtml(promptText.slice(0, 260))}&rdquo;</div>
  <div class="bar-bg"><div class="bar-fill"></div></div>
  <div class="chips">${signalsHtml}</div>
  <div class="summary">
    <div><b>Best Pick in Your Dropdown:</b> ${escapeHtml(bestName)}</div>
    <div class="muted" style="margin-top:4px;">${escapeHtml(recommendation.bestForPromptReason || recommendation.reason)}</div>
  </div>
  <div class="actions">
    <button onclick="send('copyModel', ${JSON.stringify(bestName)})">Copy Model Name</button>
    <button class="sec" onclick="send('checkAnother')">Check Another Prompt</button>
    ${hookBtnHtml}
    <button class="sec" onclick="send('configureCustom')">Custom / BYOK Models</button>
  </div>
  <div class="muted">Evaluated Dropdown Pool (${escapeHtml(recommendation.poolSource)} · ${sortedPool.length} model(s)):</div>
  <div class="rows">${rowsHtml}</div>
  <script>
    const vscode = acquireVsCodeApi();
    function send(type, value) { vscode.postMessage({ type, value }); }
  </script>
</body>
</html>`;
}

module.exports = {
  MODELS_PATH,
  DEFAULT_CONFIG,
  TIER_DEFAULTS,
  DOMAIN_LABELS,
  loadCatalog,
  resolveModel,
  classifyTaskDemand,
  pickBestModelForPrompt,
  shouldBypassPrompt,
  buildNudgeText,
  buildCandidatePool,
  recommendModel,
  nudgeAllowedInConversation,
  feedbackKey,
  applyFeedbackUpdate,
  isSnoozed,
  parseVSCodeTranscript,
  buildWebviewFitCardHtml,
};
