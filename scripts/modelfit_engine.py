#!/usr/bin/env python3
"""ModelFit — Zero-Cost LLM Fit & Quota Advisor for Google Antigravity (& VS Code).

Operates in two modes:
1. PreInvocation Lifecycle Hook (stdin JSON -> stdout PreInvocationHookResult JSON)
   Uses Antigravity's `metadata.user_markdown` with `systemMessage: ""` so gentle
   model nudges render inline in the UI while sending 0 tokens to the LLM.
2. CLI Utility (--analyze, --status, --set-mode, --set-directions, --set-sensitivity,
   --set-preset, --set-models, --clear-models, --list-catalog, --html-widget, --doctor).

Requires Python 3.9+ standard library only (zero external packages, zero network calls).
"""

from __future__ import annotations

import argparse
from collections import deque
import html
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple


PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PLUGIN_ROOT / "config.json"
MODELS_PATH = PLUGIN_ROOT / "models.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "mode": "nudge",  # "nudge" | "off"
    "directions": "both",  # "both" | "upgrade" | "downgrade"
    "sensitivity": "balanced",  # "conservative" | "balanced" | "strict"
    "maxNudgesPerConversation": 2,
    "snoozeAfterIgnored": 3,
    "snoozeDays": 7,
    "iconStyle": "emoji",  # "emoji" (🎯) | "logo" (experimental inline SVG)
    "spiralEscalation": True,
    "maxTranscriptTurns": 12,
    "planPreset": "antigravity-default",  # "antigravity-default" | "antigravity-free" | "antigravity-paid" | "auto"
    "availableModels": [],
    "customModels": {},  # Optional BYOK map: {"My Custom LLM": {"tier": 1|2|3, "strengths": "..."}}
}

TIER_DEFAULTS: Dict[int, Tuple[float, float, str]] = {
    1: (1.30, 1.05, "Fast responses and low cost for quick questions, short drafts, summaries, and edits"),
    2: (2.35, 2.15, "Balanced everyday writing, research, analysis, planning, and coding"),
    3: (3.10, 3.10, "Deep analytical reasoning, strategy, math/logic, policy nuance, and complex architecture"),
}

DOMAIN_LABELS: Dict[str, str] = {
    "general": "General & Everyday",
    "writing": "Writing & Communication",
    "research": "Research, Strategy & Business",
    "math_science": "Math, Science & Data",
    "coding": "Software & Technical",
}

# Short conversational confirmations/continuations that should NEVER trigger a model nudge
BYPASS_PHRASES = {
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
}

# Signals indicating lightweight / quick-lookup / routine tasks across all domains (Tier 1)
LIGHT_TASK_PATTERNS: List[Tuple[str, int, str, str]] = [
    # Specific output-artifact requests first (so "commit message for fixing a typo" -> commit message)
    (
        r"\b(?:write|draft|generate|suggest)\s+(?:a\s+|the\s+)?(?:git\s+)?(?:commit\s+message|pr\s+title|changelog\s+entry)\b",
        -24,
        "drafting a commit message",
        "coding",
    ),
    # Writing & communication
    (
        r"\b(?:fix|correct|check|proofread)\s+(?:a\s+|the\s+|this\s+|my\s+)?(?:typo|typos|spelling|grammar|punctuation|indentation|whitespace)\b",
        -26,
        "fixing grammar or a typo",
        "writing",
    ),
    (
        r"\b(?:write|draft|send)\s+(?:a\s+|an\s+)?(?:quick|short|brief|one-?line)\s+(?:email|reply|response|message|note|slack|dm|subject\s+line|caption|headline|title)\b",
        -22,
        "drafting a quick message",
        "writing",
    ),
    (
        r"\b(?:rewrite|rephrase|shorten|condense|paraphrase)\s+(?:this\s+)?(?:sentence|line|phrase|paragraph|email|message)\b",
        -20,
        "polishing wording",
        "writing",
    ),
    (
        r"\btranslate\s+(?:this\s+)?(?:phrase|sentence|line|word|greeting|message|text)\b",
        -20,
        "translating text",
        "writing",
    ),
    # General & everyday lookups / formatting
    (
        r"\b(?:summarize|tl;?dr)\s+(?:this\s+)?(?:short|brief|paragraph|note|email|message)\b|\bin\s+(?:one|1|two|2|three|3)\s+(?:short\s+)?(?:sentences?|bullets?|lines?|words?)\b",
        -20,
        "making a quick summary",
        "general",
    ),
    (
        r"\b(?:turn|convert|format|put)\s+(?:this|these|my)?\s*(?:notes?|text|items?|list)?\s*(?:into|as)\s+(?:bullet\s+points?|bullets|a\s+numbered\s+list|a\s+checklist|a\s+simple\s+table)\b",
        -20,
        "formatting notes into a list",
        "general",
    ),
    (
        r"\bconvert\s+\d+(?:\.\d+)?\s*[a-zA-Z%°]+\s+(?:to|into|in)\s+[a-zA-Z°]+\b",
        -24,
        "doing a quick unit conversion",
        "math_science",
    ),
    (
        r"^(?:what\s+(?:is|are|does|command|time|day|year)|who\s+(?:is|was|invented|wrote|founded)|when\s+(?:did|was|is)|where\s+is|define\b|meaning\s+of\b|capital\s+of\b|how\s+many\b|how\s+do\s+i\b|show\s+me\s+the\s+command|give\s+me\s+a\s+regex)\b",
        -18,
        "looking up a quick answer",
        "general",
    ),
    # Coding lightweight tasks
    (
        r"\b(?:rename|reformat|prettify|format|indent|sort)\s+(?:this|the|these|all)?\b",
        -18,
        "doing a quick rename or format",
        "coding",
    ),
    (
        r"\b(?:add|write|update)\s+(?:a\s+|the\s+)?(?:docstring|docstrings|jsdoc|comment|comments|type\s+hint|type\s+annotations?)\b",
        -16,
        "adding docstrings or comments",
        "coding",
    ),
    (
        r"\b(?:convert|translate)\s+(?:this\s+)?(?:json|yaml|yml|csv|toml|xml|curl)\s+(?:to|into)\b",
        -20,
        "converting data formats",
        "coding",
    ),
]

# Signals indicating balanced everyday work across writing, research, data, and coding (Tier 2)
STANDARD_TASK_PATTERNS: List[Tuple[str, int, str, str]] = [
    # Writing & content
    (
        r"\b(?:write|draft|create|outline)\s+(?:a\s+|an\s+|the\s+)?(?:blog\s+post|article|essay|newsletter|press\s+release|proposal|report|memo|whitepaper|cover\s+letter|speech|presentation|slide\s+deck|case\s+study)\b",
        14,
        "drafting an article or document",
        "writing",
    ),
    # Research, business & planning
    (
        r"\b(?:compare\s+and\s+contrast|pros\s+and\s+cons|swot|competitive\s+analysis|market\s+overview|prd|product\s+requirements|user\s+stories|project\s+plan|roadmap|meeting\s+agenda|go-?to-?market\s+plan)\b",
        14,
        "putting together a plan or comparison",
        "research",
    ),
    (
        r"\b(?:lesson\s+plan|study\s+guide|curriculum|training\s+plan|onboarding\s+guide|runbook|sop|itinerary|workout\s+plan)\b",
        12,
        "creating a structured guide",
        "general",
    ),
    # Data & quantitative analysis
    (
        r"\b(?:analyze|interpret|break\s+down|chart|visualize)\s+(?:this\s+|these\s+|the\s+|our\s+)?(?:data|dataset|metrics|numbers|survey|csv|spreadsheet|results|trends|kpis?)\b",
        14,
        "analyzing data or metrics",
        "math_science",
    ),
    # Software engineering
    (
        r"\b(?:implement|build|create|add|wire|integrate|expose)\s+(?:a\s+|an\s+|the\s+|new\s+)?(?:endpoint|route|handler|component|hook|service|cli|command|script|middleware|feature|function|class|module)\b",
        14,
        "building a feature",
        "coding",
    ),
    (
        r"\b(?:write|add|update|fix)\s+(?:unit\s+|integration\s+|e2e\s+)?tests?\b",
        12,
        "writing tests",
        "coding",
    ),
    (
        r"\b(?:refactor|extract|decouple|modularize|clean\s+up)\b",
        12,
        "refactoring code",
        "coding",
    ),
    (
        r"\b(?:bug|error|exception|traceback|failing|broken|crash)\b",
        10,
        "chasing a bug",
        "coding",
    ),
]

# Signals indicating deep reasoning across math/science, strategy/policy, and complex systems (Tier 3)
DEEP_REASONING_PATTERNS: List[Tuple[str, int, str, str]] = [
    # Math, science & formal logic
    (
        r"\b(?:mathematical\s+proof|prove\s+(?:that|by|why|formally|rigorously)|by\s+induction|by\s+contradiction|theorem|lemma|formal\s+logic|bayesian|causal\s+inference|differential\s+equations?|linear\s+programming|convex\s+optimization|game\s+theory|markov|monte\s+carlo|stochastic)\b",
        34,
        "working through a math or logic proof",
        "math_science",
    ),
    (
        r"\b(?:derive\s+step[- ]by[- ]step|first[- ]principles\s+derivation|constraint\s+satisfaction|logical\s+fallac(?:y|ies)|multi-?step\s+(?:deduction|proof|derivation))\b",
        30,
        "working through a formal derivation",
        "math_science",
    ),
    # Legal, policy & high-stakes editorial synthesis
    (
        r"\b(?:legal\s+(?:analysis|review|risk)|contract\s+(?:clause|review|redline|indemnification)|regulatory\s+compliance|liability\s+exposure|policy\s+implications|fiduciary|antitrust)\b",
        34,
        "reviewing legal or policy nuances",
        "writing",
    ),
    # Strategy, economics & multi-source research synthesis
    (
        r"\b(?:strategic\s+trade-?offs?|financial\s+model(?:ing)?|unit\s+economics|dcf\s+valuation|risk\s+matrix|scenario\s+modeling|decision\s+framework|literature\s+review|systematic\s+review|meta-?analysis|multi-?document\s+synthesis)\b",
        32,
        "evaluating strategy and trade-offs",
        "research",
    ),
    # Software architecture, concurrency, performance & security
    (
        r"\b(?:architect(?:ure|ural)?|system\s+design|design\s+doc|rfc|trade-?offs?|feasibility|scalab(?:le|ility)|distributed|microservice|consensus|event-?driven|state\s+machine)\b",
        26,
        "designing architecture",
        "coding",
    ),
    (
        r"\b(?:race\s+condition|deadlock|livelock|concurrency|thread-?safe|atomic|mutex|lock-?free|async\s+bug|event\s+loop\s+block|flaky|intermittent|heisenbug)\b",
        30,
        "debugging a race condition",
        "coding",
    ),
    (
        r"\b(?:memory\s+leak|bottleneck|profil(?:e|ing)|time\s+complexity|o\(n\^?\d*\)|latency\s+spike|throughput|zero-?copy|cache\s+invalidation)\b",
        24,
        "tuning performance",
        "coding",
    ),
    (
        r"\b(?:security\s+audit|threat\s+model|vulnerabilit(?:y|ies)|auth(?:entication|orization)\s+bypass|(?:sql|command|code|prompt|ldap|xml|template)\s+injection|xss|csrf|ssrf|privilege\s+escalation|cryptograph\w*)\b",
        28,
        "reviewing security",
        "coding",
    ),
    (
        r"\b(?:migration\s+plan|zero-?downtime|backwards?-?compatible|breaking\s+changes?|cross-?cutting|end-?to-?end\s+redesign|multi-?repo|monorepo)\b",
        24,
        "planning a migration",
        "coding",
    ),
    (
        r"\b(?:root\s+cause|postmortem|deep\s+dive|prove|formal(?:ly)?|invariant|edge\s+cases?)\b",
        16,
        "digging into a root cause",
        "research",
    ),
]

FRUSTRATION_PATTERNS = [
    r"\bstill\s+(?:not\s+working|broken|failing|fails|wrong|same|getting|crashing)\b",
    r"\bsame\s+(?:error|issue|bug|problem|output|failure|exception)\b",
    r"\bdidn'?t\s+(?:work|fix\s+it|help|solve)\b",
    r"\bdoesn'?t\s+work\b",
    r"\bwhy\s+is\s+it\s+still\b",
    r"\bthat\s+broke\b",
    r"\btry\s+(?:something\s+else|another\s+way|again)\b",
]


def get_data_dir() -> Path:
    """Returns persistent data directory (`PLUGIN_DATA` if set by Antigravity, else `PLUGIN_ROOT`)."""
    env_dir = os.environ.get("PLUGIN_DATA", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    return PLUGIN_ROOT


def get_learned_models_path(data_dir: Optional[Path] = None) -> Path:
    base = data_dir if data_dir is not None else get_data_dir()
    return base / ".learned_models.json"


def load_catalog(models_path: Path = MODELS_PATH) -> Dict[str, Any]:
    """Loads the editable model-family capability catalog (`models.json`)."""
    if models_path.exists():
        try:
            data = json.loads(models_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("families"), list):
                return data
        except Exception:
            pass
    return {"schemaVersion": "1.0.0", "thinkingLevels": {}, "planPresets": {}, "families": []}


def load_config(
    config_path: Optional[Path] = None,
    workspace_paths: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Loads global plugin config and merges optional `<workspace>/.agents/modelfit.json` overrides."""
    target_path = config_path if config_path is not None else CONFIG_PATH
    cfg = dict(DEFAULT_CONFIG)
    if target_path.exists():
        try:
            loaded = json.loads(target_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass

    if workspace_paths:
        for wp in workspace_paths:
            if not wp:
                continue
            ws_cfg = Path(wp).expanduser() / ".agents" / "modelfit.json"
            if ws_cfg.exists():
                try:
                    ws_loaded = json.loads(ws_cfg.read_text(encoding="utf-8"))
                    if isinstance(ws_loaded, dict):
                        cfg.update(ws_loaded)
                except Exception:
                    pass
    return cfg


def save_config(updates: Dict[str, Any], config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Persists user configuration updates inside the plugin's own `config.json`."""
    target_path = config_path if config_path is not None else CONFIG_PATH
    cfg = load_config(config_path=target_path)
    cfg.pop("cooldownTurns", None)
    cfg.update(updates)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return cfg


def load_learned_models(data_dir: Optional[Path] = None) -> List[str]:
    """Loads distinct model names passively observed on this machine."""
    path = get_learned_models_path(data_dir)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("models"), list):
            return [str(m) for m in data["models"] if str(m).strip()]
    except Exception:
        pass
    return []


def record_learned_models(
    raw_names: List[str],
    catalog: Dict[str, Any],
    data_dir: Optional[Path] = None,
    custom_models: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Normalizes and records observed concrete models without clobbering user config."""
    existing = load_learned_models(data_dir)
    seen_lower = {m.lower() for m in existing}
    changed = False

    for raw in raw_names:
        if not raw or raw.strip().lower() in {"", "none", "auto", "inherit"}:
            continue
        resolved = resolve_model(raw, catalog, custom_models=custom_models)
        if not resolved["known"]:
            continue
        canonical = resolved["displayName"]
        if canonical.lower() not in seen_lower:
            existing.append(canonical)
            seen_lower.add(canonical.lower())
            changed = True

    if changed:
        path = get_learned_models_path(data_dir)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"models": existing[-40:]}, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass
    return existing


def _build_custom_resolution(
    raw: str,
    display_name: str,
    tier: int,
    strengths: str = "",
    domains: Optional[List[str]] = None,
) -> Dict[str, Any]:
    clamped_tier = max(1, min(3, int(tier)))
    default_cap, default_cost, default_strengths = TIER_DEFAULTS[clamped_tier]
    slug = re.sub(r"[^a-z0-9]+", "-", display_name.lower()).strip("-") or "custom-model"
    return {
        "rawName": raw,
        "familyId": f"custom-{slug}",
        "familyName": display_name,
        "displayName": display_name,
        "vendor": "byok",
        "thinkingLevel": None,
        "baseTier": clamped_tier,
        "capability": default_cap,
        "cost": default_cost,
        "dynamicRouter": False,
        "universalInAntigravity": False,
        "domains": list(domains) if domains else ["general", "writing", "research", "math_science", "coding"],
        "strengths": strengths.strip() or default_strengths,
        "known": True,
    }


def _infer_heuristic_tier(name: str) -> int:
    lower = name.lower()
    if re.search(r"\b(?:mini|lite|small|fast|nano|flash|haiku|1b|3b|7b|8b)\b", lower):
        return 1
    if re.search(r"\b(?:reason\w*|think\w*|r1|opus|ultra|pro[-_\s]*max|xhigh|405b|deep)\b", lower):
        return 3
    return 2


def resolve_model(
    raw_model_name: Optional[str],
    catalog: Dict[str, Any],
    custom_models: Optional[Dict[str, Any]] = None,
    allow_heuristic_fallback: bool = False,
) -> Dict[str, Any]:
    """Resolves a raw model slug, UI label, or BYOK/custom LLM name into tier, capability, and cost."""
    raw = (raw_model_name or "").strip()
    if not raw:
        return {
            "rawName": "",
            "familyId": "unknown",
            "familyName": "Unknown Model",
            "displayName": "Unknown Model",
            "vendor": "unknown",
            "thinkingLevel": None,
            "baseTier": 2,
            "capability": 2.0,
            "cost": 2.0,
            "dynamicRouter": False,
            "universalInAntigravity": False,
            "domains": ["general"],
            "strengths": "",
            "known": False,
        }

    # 1. Support inline "Model Name:1|2|3" notation (e.g. from CLI or BYOK setup)
    inline_match = re.match(r"^(.+?):([123])$", raw)
    if inline_match:
        clean_name = inline_match.group(1).strip()
        inline_tier = int(inline_match.group(2))
        return _build_custom_resolution(raw, clean_name, inline_tier)

    # 2. Check user-registered customModels / BYOK overrides in config.json
    if isinstance(custom_models, dict) and custom_models:
        raw_lower = raw.lower()
        for cname, cmeta in custom_models.items():
            cname_clean = str(cname).strip()
            if not cname_clean:
                continue
            if raw_lower == cname_clean.lower() or cname_clean.lower() in raw_lower:
                if isinstance(cmeta, dict):
                    ctier = int(cmeta.get("tier", 2))
                    cstrengths = str(cmeta.get("strengths", ""))
                elif isinstance(cmeta, int):
                    ctier = cmeta
                    cstrengths = ""
                else:
                    ctier = 2
                    cstrengths = ""
                return _build_custom_resolution(raw, cname_clean, ctier, cstrengths)

    matched_family: Optional[Dict[str, Any]] = None
    for fam in catalog.get("families", []):
        for pat in fam.get("patterns", []):
            if re.search(pat, raw, flags=re.IGNORECASE):
                matched_family = fam
                break
        if matched_family is not None:
            break

    if matched_family is None:
        if allow_heuristic_fallback:
            inferred_tier = _infer_heuristic_tier(raw)
            return _build_custom_resolution(raw, raw, inferred_tier)
        return {
            "rawName": raw,
            "familyId": "unknown",
            "familyName": raw,
            "displayName": raw,
            "vendor": "unknown",
            "thinkingLevel": None,
            "baseTier": 2,
            "capability": 2.0,
            "cost": 2.0,
            "dynamicRouter": False,
            "universalInAntigravity": False,
            "domains": ["general"],
            "strengths": "",
            "known": False,
        }

    # Special display formatting for Orchestrator variants like "Orchestrator (Neon)"
    if matched_family.get("dynamicRouter"):
        if re.search(r"\borchestrator\b", raw, flags=re.IGNORECASE):
            paren = re.search(r"\(([^)]+)\)", raw)
            disp = f"Orchestrator ({paren.group(1).strip()})" if paren else "Orchestrator"
        else:
            disp = "Auto"
        return {
            "rawName": raw,
            "familyId": matched_family["id"],
            "familyName": matched_family["displayName"],
            "displayName": disp,
            "vendor": matched_family.get("vendor", "antigravity"),
            "thinkingLevel": None,
            "baseTier": int(matched_family.get("baseTier", 3)),
            "capability": float(matched_family.get("baseCapability", 3.2)),
            "cost": float(matched_family.get("baseCost", 2.0)),
            "dynamicRouter": True,
            "universalInAntigravity": False,
            "domains": list(matched_family.get("domains") or ["general"]),
            "strengths": matched_family.get("strengths", ""),
            "known": True,
        }

    thinking_key: Optional[str] = None
    thinking_label: Optional[str] = None
    tier_delta = 0.0
    cost_delta = 0.0

    if matched_family.get("supportsThinkingLevels"):
        # Check xhigh before high so "-xhigh" never mis-matches "-high"
        ordered_levels = ["xhigh", "high", "medium", "low"]
        levels_cfg = catalog.get("thinkingLevels", {})
        for lvl in ordered_levels:
            linfo = levels_cfg.get(lvl)
            if not isinstance(linfo, dict):
                continue
            for pat in linfo.get("patterns", []):
                if re.search(pat, raw, flags=re.IGNORECASE):
                    thinking_key = lvl
                    thinking_label = str(linfo.get("label", lvl.title()))
                    tier_delta = float(linfo.get("tierDelta", 0.0))
                    cost_delta = float(linfo.get("costDelta", 0.0))
                    break
            if thinking_key is not None:
                break

    base_cap = float(matched_family.get("baseCapability", 2.0))
    base_cost = float(matched_family.get("baseCost", 2.0))
    capability = round(max(0.8, min(3.8, base_cap + tier_delta)), 2)
    cost = round(max(0.6, min(3.8, base_cost + cost_delta)), 2)

    fam_display = str(matched_family.get("displayName", raw))
    display_name = f"{fam_display} ({thinking_label})" if thinking_label else fam_display

    return {
        "rawName": raw,
        "familyId": str(matched_family.get("id", "unknown")),
        "familyName": fam_display,
        "displayName": display_name,
        "vendor": str(matched_family.get("vendor", "unknown")),
        "thinkingLevel": thinking_key,
        "baseTier": int(matched_family.get("baseTier", 2)),
        "capability": capability,
        "cost": cost,
        "dynamicRouter": False,
        "universalInAntigravity": bool(matched_family.get("universalInAntigravity", False)),
        "domains": list(matched_family.get("domains") or ["general"]),
        "strengths": str(matched_family.get("strengths", "")),
        "known": True,
    }


def extract_user_request(raw_content: str) -> str:
    """Extracts user prompt inside <USER_REQUEST>...</USER_REQUEST> tags when present."""
    if not raw_content:
        return ""
    match = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", raw_content, flags=re.DOTALL)
    if match:
        return match.group(1).strip()
    return raw_content.strip()


def extract_settings_models(raw_content: str) -> Tuple[List[str], Optional[str]]:
    """Extracts observed dropdown models from <USER_SETTINGS_CHANGE> blocks in USER_INPUT steps."""
    if not raw_content or "<USER_SETTINGS_CHANGE>" not in raw_content:
        return [], None
    observed: List[str] = []
    latest_selected: Optional[str] = None
    pattern = r"changed setting `Model Selection` from ([^\n.]+?) to ([^\n.]+?)\."
    for m in re.finditer(pattern, raw_content):
        src = m.group(1).strip()
        dst = m.group(2).strip()
        if src and src.lower() != "none":
            observed.append(src)
        if dst and dst.lower() != "none":
            observed.append(dst)
            latest_selected = dst
    return observed, latest_selected


def clean_json_arg(val: Any) -> str:
    if not isinstance(val, str):
        return str(val) if val is not None else ""
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            unquoted = json.loads(s)
            if isinstance(unquoted, str):
                return unquoted
        except Exception:
            return s[1:-1]
    return s


def is_internal_path(file_path: str) -> bool:
    if not file_path:
        return True
    ignored = (
        "/.system_generated/",
        "/.gemini/antigravity/brain/",
        "/.gemini/antigravity/builtin/",
    )
    return any(seg in file_path for seg in ignored)


def parse_transcript(transcript_path: Optional[str], max_turns: int = 12) -> Dict[str, Any]:
    """Parses the tail of Antigravity's transcript.jsonl for debugging spirals & model history."""
    trajectory: Dict[str, Any] = {
        "latest_user_prompt": "",
        "prior_user_prompts": [],
        "turn_count": 0,
        "last_step_type": "",
        "recent_files": [],
        "active_errors": [],
        "consecutive_errors": 0,
        "observed_models": [],
        "latest_model": "",
    }
    if not transcript_path:
        return trajectory

    path = Path(transcript_path).expanduser()
    if not path.exists():
        return trajectory

    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            recent_lines = deque(f, maxlen=250)
    except Exception:
        return trajectory

    user_prompts: List[str] = []
    files_seen: List[str] = []
    active_errors: List[str] = []
    observed_models: List[str] = []
    latest_model = ""
    consecutive_errors = 0

    for raw_line in recent_lines:
        line = raw_line.strip()
        if not line:
            continue
        try:
            step = json.loads(line)
        except Exception:
            continue

        step_type = str(step.get("type", ""))
        status = str(step.get("status", ""))
        content = str(step.get("content", "") or "")
        trajectory["last_step_type"] = step_type

        if step_type == "USER_INPUT":
            extracted = extract_user_request(content)
            if extracted:
                user_prompts.append(extracted)
            obs, selected = extract_settings_models(content)
            for om in obs:
                if om not in observed_models:
                    observed_models.append(om)
            if selected:
                latest_model = selected

        elif step_type == "PLANNER_RESPONSE":
            step_model = str(step.get("model", "") or "").strip()
            if step_model:
                if step_model not in observed_models:
                    observed_models.append(step_model)
                latest_model = step_model

            for tc in step.get("tool_calls") or []:
                tc_name = str(tc.get("name", ""))
                args = tc.get("args") or {}
                if tc_name in {
                    "read_file",
                    "write_file",
                    "edit_file",
                    "view_file",
                    "replace_file_content",
                    "write_to_file",
                    "multi_replace_file_content",
                }:
                    raw_path = args.get("Path") or args.get("AbsolutePath") or args.get("TargetFile") or ""
                    cleaned = clean_json_arg(raw_path)
                    if cleaned and not is_internal_path(cleaned):
                        if cleaned in files_seen:
                            files_seen.remove(cleaned)
                        files_seen.append(cleaned)

        elif step_type == "GENERIC":
            exit_code = step.get("exit_code")
            nonzero_exit = isinstance(exit_code, int) and exit_code != 0
            zero_exit = isinstance(exit_code, int) and exit_code == 0

            is_err = (
                nonzero_exit
                or status == "ERROR"
                or "Encountered error in tool execution:" in content
                or bool(re.search(r"(?:The\s+)?[Cc]ommand exited with code [1-9]\d*", content))
            )
            is_ok_cmd = zero_exit or bool(re.search(r"(?:The\s+)?[Cc]ommand exited with code 0\b", content))

            if is_err:
                consecutive_errors += 1
                snippet = content.strip().splitlines()[-1][:140] if content.strip() else "Tool execution failed"
                active_errors.append(snippet)
            elif is_ok_cmd:
                consecutive_errors = 0
                active_errors.clear()

    trajectory["turn_count"] = len(user_prompts)
    if user_prompts:
        trajectory["latest_user_prompt"] = user_prompts[-1]
        trajectory["prior_user_prompts"] = user_prompts[:-1][-max_turns:]
    trajectory["recent_files"] = files_seen[-8:]
    trajectory["active_errors"] = active_errors[-3:]
    trajectory["consecutive_errors"] = consecutive_errors
    trajectory["observed_models"] = observed_models
    trajectory["latest_model"] = latest_model
    return trajectory


def classify_task_demand(
    prompt_text: str,
    trajectory: Dict[str, Any],
    spiral_escalation: bool = True,
) -> Dict[str, Any]:
    """Deterministically scores prompt & trajectory reasoning demand (0-100 -> Tier 1/2/3) across all domains."""
    text = prompt_text.strip()
    lower = text.lower()
    words = re.findall(r"\b\w+\b", lower)
    word_count = len(words)

    score = 38  # Baseline sits near the lower end of Tier 2
    signals: List[str] = []
    domain_votes: Dict[str, int] = {}

    def _vote(dom: str, weight: int) -> None:
        domain_votes[dom] = domain_votes.get(dom, 0) + weight

    # 1. Pattern-based task intent signals across general, writing, research, math/science, and coding
    light_hits = 0
    for pat, delta, label, dom in LIGHT_TASK_PATTERNS:
        if re.search(pat, lower):
            score += delta
            light_hits += 1
            signals.append(label)
            _vote(dom, 2)

    std_hits = 0
    for pat, delta, label, dom in STANDARD_TASK_PATTERNS:
        if re.search(pat, lower):
            score += delta
            std_hits += 1
            signals.append(label)
            _vote(dom, 2)

    deep_hits = 0
    for pat, delta, label, dom in DEEP_REASONING_PATTERNS:
        if re.search(pat, lower):
            score += delta
            deep_hits += 1
            signals.append(label)
            _vote(dom, 3)

    # 2. Structural & scope complexity signals
    file_mentions = re.findall(
        r"\b[\w./-]+\.(?:py|ts|tsx|js|jsx|go|rs|java|kt|swift|cpp|c|h|cs|rb|php|sql|proto|yaml|yml|json|toml|sh|md|csv|pdf|docx|xlsx)\b",
        text,
    )
    unique_files = {f.lower() for f in file_mentions}
    if len(unique_files) >= 3:
        score += 16
        signals.append(f"working across {len(unique_files)} files")
    elif len(unique_files) == 2:
        score += 7

    has_stack_trace = bool(
        re.search(
            r"(?:Traceback \(most recent call last\)|at\s+[\w.$<>]+\s*\([^)]*:\d+:\d+\)|panic:|Exception in thread|Segmentation fault)",
            text,
        )
    )
    if has_stack_trace:
        score += 16
        signals.append("reading a stack trace")
        _vote("coding", 3)

    code_fence_count = text.count("```") // 2
    if code_fence_count >= 2 or (code_fence_count == 1 and len(text.splitlines()) >= 18):
        score += 10
        signals.append("analyzing multi-line content or logs")

    numbered_items = len(re.findall(r"(?:^|\n)\s*(?:\d+[.)]|[-*])\s+\S+", text))
    if numbered_items >= 4:
        score += 12
        signals.append(f"working through a {numbered_items}-part checklist")

    if word_count <= 9 and deep_hits == 0 and std_hits == 0 and not has_stack_trace:
        score -= 16
        if not signals:
            signals.append("asking something quick")
    elif word_count <= 16 and deep_hits == 0 and std_hits == 0 and light_hits == 0 and "?" in text:
        score -= 12
        signals.append("asking a quick question")
    elif word_count >= 85:
        score += 12
        signals.append("working through a detailed brief")
    elif word_count >= 45 and deep_hits > 0:
        score += 8

    # 3. Trajectory failure-spiral escalation
    consecutive_errors = int(trajectory.get("consecutive_errors", 0))
    frustration = any(re.search(pat, lower) for pat in FRUSTRATION_PATTERNS)
    is_failure_spiral = spiral_escalation and (
        (consecutive_errors >= 2) or (frustration and (consecutive_errors >= 1 or bool(trajectory.get("active_errors"))))
    )

    if is_failure_spiral:
        score = max(score + 28, 76)
        signals.insert(0, "hitting the same error again")

    score = max(5, min(98, score))

    if score < 35:
        tier = 1
        tier_label = "Tier 1 — Fast / Lightweight"
        target_capability = 1.25
    elif score < 68:
        tier = 2
        tier_label = "Tier 2 — Balanced Everyday Work"
        target_capability = 2.35
    else:
        tier = 3
        tier_label = "Tier 3 — Deep Reasoning & Analysis"
        target_capability = 3.10

    if not signals:
        signals.append("working on a standard request")

    if domain_votes:
        detected_domain = max(domain_votes.items(), key=lambda kv: kv[1])[0]
    else:
        detected_domain = "general"

    # Deduplicate signals preserving order
    dedup_signals: List[str] = []
    for s in signals:
        if s not in dedup_signals:
            dedup_signals.append(s)

    return {
        "demandScore": score,
        "recommendedTier": tier,
        "tierLabel": tier_label,
        "targetCapability": target_capability,
        "domain": detected_domain,
        "domainLabel": DOMAIN_LABELS.get(detected_domain, "General & Everyday"),
        "isFailureSpiral": is_failure_spiral,
        "hasLightSignal": light_hits > 0,
        "signals": dedup_signals[:4],
    }


def build_candidate_pool(
    config: Dict[str, Any],
    catalog: Dict[str, Any],
    learned_models: List[str],
    active_model: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], str]:
    """Builds the list of models currently available to the user for comparison.

    Priority:
    1. Explicit `availableModels` in config.json (set during install.sh or /modelfit-setup)
       plus any user-registered `customModels`.
    2. Named `planPreset` (default: `antigravity-default`, or `antigravity-free`, `antigravity-paid`)
       plus any user-registered `customModels` (BYOK) and `learned_models` (except `antigravity-free`,
       which stays strictly restricted unless custom BYOK models were explicitly added).
    3. `auto`: combines passively observed `learned_models` + `customModels` + universal
       Antigravity baseline (`Gemini Hydrogen`).
    """
    explicit = [str(m).strip() for m in (config.get("availableModels") or []) if str(m).strip()]
    custom_models = config.get("customModels") if isinstance(config.get("customModels"), dict) else {}
    preset_name = str(config.get("planPreset", "antigravity-default") or "antigravity-default").strip()
    presets = catalog.get("planPresets", {})

    raw_pool: List[Tuple[str, bool]] = []  # (model_str, allow_heuristic_fallback)
    pool_source = "preset:antigravity-default"

    if explicit:
        for m in explicit:
            raw_pool.append((m, True))
        for cm in custom_models.keys():
            raw_pool.append((str(cm), True))
        pool_source = "configured"
    elif preset_name != "auto" and isinstance(presets.get(preset_name), dict):
        preset_models = presets[preset_name].get("models") or []
        for m in preset_models:
            if str(m).strip():
                raw_pool.append((str(m).strip(), False))
        # Always include any BYOK / custom models the user explicitly registered
        for cm in custom_models.keys():
            raw_pool.append((str(cm), True))
        # For default/paid presets, also merge any extra BYOK models passively observed in sessions
        if preset_name != "antigravity-free":
            for lm in learned_models:
                raw_pool.append((lm, False))
        pool_source = f"preset:{preset_name}"
    else:
        for lm in learned_models:
            raw_pool.append((lm, False))
        for cm in custom_models.keys():
            raw_pool.append((str(cm), True))
        if active_model.get("vendor") in {"antigravity", "byok", "unknown"}:
            for baseline in ("Gemini Hydrogen (Low)", "Gemini Hydrogen (Medium)", "Gemini Hydrogen (High)"):
                raw_pool.append((baseline, False))
        pool_source = "auto-learned"

    # Always ensure the currently selected model itself is represented in the pool
    if active_model.get("known") and active_model.get("displayName"):
        raw_pool.append((active_model["displayName"], True))

    resolved_pool: List[Dict[str, Any]] = []
    seen_names = set()
    for item, allow_fallback in raw_pool:
        res = resolve_model(
            item,
            catalog,
            custom_models=custom_models,
            allow_heuristic_fallback=allow_fallback,
        )
        if not res["known"]:
            continue
        key = res["displayName"].lower()
        if key not in seen_names:
            seen_names.add(key)
            resolved_pool.append(res)

    return resolved_pool, pool_source


def load_conv_state(state_path: Optional[Path]) -> Dict[str, Any]:
    if not state_path or not state_path.exists():
        return {}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_conv_state(state_path: Optional[Path], state: Dict[str, Any]) -> None:
    if not state_path:
        return
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def get_conv_state_path(hook_input: Dict[str, Any]) -> Optional[Path]:
    artifact_dir = str(hook_input.get("artifactDirectoryPath", "") or "").strip()
    if artifact_dir:
        return Path(artifact_dir).expanduser() / "scratch" / ".modelfit_state.json"
    return None


def should_bypass_hook(
    hook_input: Dict[str, Any],
    prompt_text: str,
    config: Dict[str, Any],
    trajectory: Dict[str, Any],
    active_model: Dict[str, Any],
) -> Tuple[bool, str]:
    """Determines whether PreInvocation should return {} immediately."""
    if str(config.get("mode", "nudge")).lower() == "off":
        return True, "ModelFit mode is off"

    # Gate strictly on start of user turn (invocationNum == 0)
    if "invocationNum" in hook_input:
        inv = hook_input.get("invocationNum", 0)
        if isinstance(inv, int) and inv > 0:
            return True, f"Mid-turn tool continuation (invocationNum={inv})"
    else:
        last_step = trajectory.get("last_step_type", "")
        if last_step and last_step != "USER_INPUT":
            return True, f"Mid-turn tool continuation (last_step_type={last_step})"

    cleaned = prompt_text.strip()
    if not cleaned:
        return True, "Empty prompt"

    if cleaned.startswith("/"):
        return True, "Slash command"

    normalized = re.sub(r"[^\w\s]", "", cleaned.lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    if normalized in BYPASS_PHRASES:
        return True, "Short conversational confirmation"

    if not active_model.get("known"):
        return True, "Active model is unknown or unspecified"

    if active_model.get("dynamicRouter"):
        return True, f"Active model ({active_model['displayName']}) already routes dynamically"

    return False, ""


def _nudge_icon(config: Dict[str, Any]) -> str:
    """Returns the ModelFit brand mark used at the start of every nudge banner.

    `iconStyle: "emoji"` (default) uses the 🎯 brand emoji, which renders everywhere.
    `iconStyle: "logo"` is an opt-in experiment that embeds the plugin's own SVG logo via
    an inline <img> tag; whether it renders depends on the host chat renderer.
    """
    style = str(config.get("iconStyle", "emoji") or "emoji").lower()
    if style == "logo":
        logo_path = PLUGIN_ROOT / "assets" / "logo.svg"
        if logo_path.exists():
            return f'<img src="{logo_path.as_uri()}" width="16" height="16" alt="ModelFit" />'
    return "🎯"


def build_nudge_markdown(config: Dict[str, Any], intent: str, model_name: str, kind: str) -> str:
    """Builds a short, friendly, single-sentence nudge."""
    if kind == "downgrade":
        tail = "is lighter and faster for that."
    elif kind == "spiral":
        tail = "might help break through."
    elif kind == "generic-upgrade":
        tail = "(if you have them) are a stronger fit for that."
    else:
        tail = "is a stronger fit for that."
    return f"{_nudge_icon(config)} **ModelFit** · Seems like you're {intent} — **{model_name}** {tail}"


def _domain_bonus(model: Dict[str, Any], domain: str) -> float:
    """Returns a specialty tie-breaker bonus when a model excels in a specific domain."""
    if not domain or domain == "general":
        return 0.0
    domains = model.get("domains") or ["general"]
    if not domains:
        return 0.0
    if domains[0] == domain:
        return 0.55
    if domain in domains[:2]:
        return 0.25
    if domain in domains:
        return 0.08
    return 0.0


def pick_best_model_for_prompt(
    pool: List[Dict[str, Any]],
    demand: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Selects the single best-fit model in the user's dropdown for this prompt's tier & domain."""
    concrete = [m for m in pool if not m.get("dynamicRouter")]
    if not concrete:
        return pool[0] if pool else None

    rec_tier = int(demand.get("recommendedTier", 2))
    target_cap = float(demand.get("targetCapability", 2.35))
    domain = str(demand.get("domain", "general"))

    if rec_tier == 1:
        tier1 = [m for m in concrete if int(m["baseTier"]) == 1]
        candidates = tier1 if tier1 else concrete
        candidates.sort(
            key=lambda m: (
                abs(float(m["capability"]) - 1.30) - _domain_bonus(m, domain) * 0.25,
                float(m["cost"]),
            )
        )
        return candidates[0]

    if rec_tier == 2:
        tier2 = [m for m in concrete if 2.00 <= float(m["capability"]) <= 2.75]
        candidates = tier2 if tier2 else concrete
        candidates.sort(
            key=lambda m: (
                abs(float(m["capability"]) - target_cap) - _domain_bonus(m, domain) * 0.35,
                float(m["cost"]),
            )
        )
        return candidates[0]

    # Tier 3: Deep reasoning & complex synthesis
    meeting = [m for m in concrete if float(m["capability"]) >= target_cap - 0.15]
    if meeting:
        meeting.sort(
            key=lambda m: (
                float(m["cost"]) - _domain_bonus(m, domain),
                -float(m["capability"]),
            )
        )
        return meeting[0]
    concrete.sort(key=lambda m: (float(m["capability"]) + _domain_bonus(m, domain)), reverse=True)
    return concrete[0]


def recommend_model(
    active_model: Dict[str, Any],
    demand: Dict[str, Any],
    pool: List[Dict[str, Any]],
    pool_source: str,
    config: Dict[str, Any],
    trajectory: Dict[str, Any],
    include_setup_hint: bool = False,
) -> Dict[str, Any]:
    """Decides whether a nudge is clearly worth showing, and identifies the best model for the prompt.

    Balanced (default) stays quiet on everyday turns and only nudges clear-cut mismatches:
    - Step-up: a lightweight model (capability < 2.0) on a strongly deep-reasoning prompt
      (Tier 3, demand >= 72 across math/science, strategy/policy, or complex systems),
      or a repeated-error loop on a non-frontier model.
    - Step-down: a frontier model on the FIRST message of a conversation that clearly matches
      a lightweight task (quick lookup, grammar/typo fix, short reply, summary, commit message...).
    """
    directions = str(config.get("directions", "both")).lower()
    sensitivity = str(config.get("sensitivity", "balanced")).lower()
    turn_count = int(trajectory.get("turn_count", 1) or 1)
    active_errors = trajectory.get("active_errors") or []
    is_spiral = bool(demand.get("isFailureSpiral"))
    rec_tier = int(demand["recommendedTier"])
    target_cap = float(demand["targetCapability"])
    demand_score = int(demand["demandScore"])
    domain = str(demand.get("domain", "general"))
    domain_label = str(demand.get("domainLabel", "General & Everyday"))
    has_light_signal = bool(demand.get("hasLightSignal"))
    active_cap = float(active_model["capability"])
    active_cost = float(active_model["cost"])

    concrete_candidates = [m for m in pool if not m.get("dynamicRouter")]
    best_overall = pick_best_model_for_prompt(pool, demand)
    best_for_prompt_name = best_overall["displayName"] if best_overall else active_model["displayName"]
    best_for_prompt_why = (
        f"Best match in your dropdown for {domain_label} ({demand['tierLabel']}): "
        f"{best_overall['strengths']}"
        if best_overall and best_overall.get("strengths")
        else f"Best match in your dropdown for {demand['tierLabel']}."
    )

    if sensitivity == "strict":
        upgrade_ok = (target_cap - active_cap) >= 0.55
        down_min_cost, down_saving, down_max_turn, down_max_score, down_need_light = 2.20, 0.85, 999, 34, False
    elif sensitivity == "conservative":
        upgrade_ok = False  # Repeated-error loop rescues only
        down_min_cost, down_saving, down_max_turn, down_max_score, down_need_light = 3.20, 1.40, 1, 14, True
    else:  # balanced (default)
        upgrade_ok = rec_tier == 3 and demand_score >= 72 and active_cap < 2.0
        down_min_cost, down_saving, down_max_turn, down_max_score, down_need_light = 2.75, 1.15, 1, 22, True

    spiral_ok = is_spiral and active_cap < 3.0
    intent = demand.get("signals", ["working on this"])[0]
    signals_summary = ", ".join(demand.get("signals", [])[:2])

    def _result(direction: str, model_name: str, kind: str) -> Dict[str, Any]:
        markdown = build_nudge_markdown(config, intent, model_name, kind)
        return {
            "shouldNudge": True,
            "direction": direction,
            "recommendedModel": model_name,
            "bestForPrompt": best_for_prompt_name,
            "bestForPromptReason": best_for_prompt_why,
            "alternativeRouter": None,
            "reason": f"Seems like you're {intent}; {model_name} fits that better than {active_model['displayName']}.",
            "userMarkdown": markdown,
            "poolSource": pool_source,
        }

    # --- 1. Step-Up ---
    if directions in {"both", "upgrade"} and (upgrade_ok or spiral_ok):
        stronger = [m for m in concrete_candidates if float(m["capability"]) >= active_cap + 0.35]
        if stronger:
            meeting = [m for m in stronger if float(m["capability"]) >= target_cap - 0.15]
            if meeting:
                meeting.sort(
                    key=lambda m: (
                        float(m["cost"]) - _domain_bonus(m, domain),
                        float(m["capability"]),
                    )
                )
                best = meeting[0]
            else:
                stronger.sort(
                    key=lambda m: (float(m["capability"]) + _domain_bonus(m, domain)),
                    reverse=True,
                )
                best = stronger[0]
            return _result("upgrade", best["displayName"], "spiral" if spiral_ok and not upgrade_ok else "upgrade")

        if pool_source == "auto-learned" and active_model["baseTier"] == 1 and (rec_tier == 3 or spiral_ok):
            return _result("upgrade", "Gemini Neon or Orchestrator", "generic-upgrade")

    # --- 2. Step-Down (Quota & Latency Saver) ---
    can_downgrade = (
        directions in {"both", "downgrade"}
        and rec_tier == 1
        and demand_score <= down_max_score
        and (has_light_signal or not down_need_light)
        and turn_count <= down_max_turn
        and not is_spiral
        and not active_errors
        and active_cost >= down_min_cost
    )
    if can_downgrade:
        lighter = [
            m
            for m in concrete_candidates
            if m["baseTier"] == 1 and active_cost - float(m["cost"]) >= down_saving
        ]
        if not lighter:
            lighter = [
                m
                for m in concrete_candidates
                if float(m["capability"]) >= 1.1 and active_cost - float(m["cost"]) >= down_saving
            ]
        if lighter:
            lighter.sort(
                key=lambda m: (
                    abs(float(m["capability"]) - 1.3) - _domain_bonus(m, domain) * 0.4,
                    float(m["cost"]),
                )
            )
            return _result("downgrade", lighter[0]["displayName"], "downgrade")

    return {
        "shouldNudge": False,
        "direction": "none",
        "recommendedModel": active_model["displayName"],
        "bestForPrompt": best_for_prompt_name,
        "bestForPromptReason": best_for_prompt_why,
        "alternativeRouter": None,
        "reason": f"{active_model['displayName']} is a good fit for {demand['tierLabel']} ({signals_summary}).",
        "userMarkdown": "",
        "poolSource": pool_source,
    }


def nudge_allowed_in_conversation(
    conv_entry: Optional[Dict[str, Any]],
    active_model_name: str,
    is_spiral: bool,
    max_per_conversation: int,
) -> bool:
    """Per-conversation nudge budget so ModelFit never feels like it is always there.

    - At most `maxNudgesPerConversation` nudges per conversation (default 2).
    - After a nudge, stay quiet unless the user switches models (a fresh situation),
      except one debugging-loop rescue per conversation.
    """
    if not isinstance(conv_entry, dict) or not conv_entry:
        return True
    if is_spiral and not conv_entry.get("spiralShown"):
        return True
    if int(conv_entry.get("count", 0)) >= max(1, max_per_conversation):
        return False
    if conv_entry.get("lastModel") and conv_entry.get("lastModel") != active_model_name:
        return True
    return False


def get_feedback_path(data_dir: Optional[Path] = None) -> Path:
    base = data_dir if data_dir is not None else get_data_dir()
    return base / ".nudge_feedback.json"


def load_feedback(data_dir: Optional[Path] = None) -> Dict[str, Any]:
    path = get_feedback_path(data_dir)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("pairs"), dict):
                return data
        except Exception:
            pass
    return {"pairs": {}}


def save_feedback(feedback: Dict[str, Any], data_dir: Optional[Path] = None) -> None:
    path = get_feedback_path(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(feedback, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def feedback_key(active_model_name: str, direction: str) -> str:
    return f"{active_model_name.lower()}|{direction}"


def record_nudge_feedback(
    key: str,
    followed: bool,
    config: Dict[str, Any],
    data_dir: Optional[Path] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Learns from ignored nudges: after N ignores of the same nudge, snooze it for D days."""
    now_ts = time.time() if now is None else now
    feedback = load_feedback(data_dir)
    pair = feedback["pairs"].get(key) or {"ignored": 0, "snoozedUntil": 0}
    if followed:
        pair["ignored"] = 0
    else:
        pair["ignored"] = int(pair.get("ignored", 0)) + 1
        if pair["ignored"] >= max(1, int(config.get("snoozeAfterIgnored", 3))):
            pair["snoozedUntil"] = now_ts + 86400 * max(1, int(config.get("snoozeDays", 7)))
            pair["ignored"] = 0
    feedback["pairs"][key] = pair
    save_feedback(feedback, data_dir)
    return pair


def is_snoozed(key: str, data_dir: Optional[Path] = None, now: Optional[float] = None) -> bool:
    now_ts = time.time() if now is None else now
    pair = load_feedback(data_dir)["pairs"].get(key) or {}
    return float(pair.get("snoozedUntil", 0) or 0) > now_ts


def generate_html_widget(
    prompt_text: str,
    active_model: Dict[str, Any],
    demand: Dict[str, Any],
    recommendation: Dict[str, Any],
    pool: List[Dict[str, Any]],
    output_path: Path,
) -> Path:
    """Generates a standalone interactive HTML fit-card for `/modelfit-check`."""
    score = int(demand["demandScore"])
    should_nudge = bool(recommendation.get("shouldNudge"))
    direction = recommendation.get("direction", "none")

    if not should_nudge:
        badge_text = "Optimal Fit"
        badge_cls = "text-[var(--success)] border-[var(--success)]"
    elif direction == "upgrade":
        badge_text = "Step-Up Suggested"
        badge_cls = "text-[var(--warning)] border-[var(--warning)]"
    else:
        badge_text = "Quota-Saver Available"
        badge_cls = "text-[var(--primary)] border-[var(--primary)]"

    signals_html = "".join(
        f'<span class="text-xs px-2 py-0.5 rounded border border-[var(--card-border)] bg-[var(--card)] text-[var(--muted-foreground)]">{html.escape(sig)}</span>'
        for sig in demand.get("signals", [])
    )

    pool_rows = []
    best_name = str(recommendation.get("bestForPrompt") or recommendation.get("recommendedModel", "")).lower()
    rec_name = str(recommendation.get("recommendedModel", "")).lower()
    act_name = str(active_model.get("displayName", "")).lower()
    for m in sorted(pool, key=lambda x: float(x["capability"])):
        m_disp = m["displayName"]
        is_rec = m_disp.lower() == rec_name and should_nudge
        is_best = m_disp.lower() == best_name
        is_act = m_disp.lower() == act_name
        tag = ""
        row_border = "border-[var(--card-border)]"
        if is_act and is_best and not should_nudge:
            tag = '<span class="text-xs font-semibold text-[var(--success)]">Active &amp; Best Pick</span>'
            row_border = "border-[var(--success)]"
        elif is_act and not should_nudge:
            tag = '<span class="text-xs font-semibold text-[var(--success)]">Active (Good Fit)</span>'
        elif is_act:
            tag = '<span class="text-xs text-[var(--muted-foreground)]">Current Selection</span>'
        elif is_rec or is_best:
            label = "Recommended" if is_rec else "Best Pick for Prompt"
            tag = f'<span class="text-xs font-semibold text-[var(--primary)]">{label}</span>'
            row_border = "border-[var(--primary)]"
        pool_rows.append(
            f'<div class="flex flex-wrap items-center justify-between gap-2 text-xs px-2.5 py-1.5 rounded border {row_border} bg-[var(--card)]">'
            f'<div><span class="font-medium text-[var(--foreground)]">{html.escape(m_disp)}</span> '
            f'<span class="text-[var(--muted-foreground)]">(Tier {m["baseTier"]} · cap {m["capability"]} · cost {m["cost"]})</span></div>'
            f"<div>{tag}</div></div>"
        )

    pool_html = "\n".join(pool_rows) or '<div class="text-xs text-[var(--muted-foreground)]">No models configured yet.</div>'
    domain_label = str(demand.get("domainLabel", "General & Everyday"))
    best_pick_display = str(recommendation.get("bestForPrompt") or recommendation.get("recommendedModel"))

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ModelFit Diagnostic</title>
  <script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>
</head>
<body class="bg-transparent text-[var(--foreground)] antialiased p-0 m-0">
  <div class="py-2 space-y-2.5 min-w-0">
    <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--card-border)]">
      <div>
        <div class="text-sm font-semibold">🎯 ModelFit Prompt &amp; Dropdown Evaluation</div>
        <div class="text-xs text-[var(--muted-foreground)]">{html.escape(domain_label)} · {html.escape(demand["tierLabel"])} · Score: <b>{score}/100</b></div>
      </div>
      <span class="text-xs font-semibold px-2.5 py-0.5 rounded-full border {badge_cls}">{html.escape(badge_text)}</span>
    </div>
    <div class="text-xs font-mono text-[var(--muted-foreground)] bg-[var(--card)] border border-[var(--card-border)] rounded px-2.5 py-1.5 break-words">&ldquo;{html.escape(prompt_text[:240])}&rdquo;</div>
    <div class="w-full h-2 rounded-full bg-[var(--card)] border border-[var(--card-border)] overflow-hidden">
      <div class="h-full bg-[var(--primary)]" style="width: {score}%;"></div>
    </div>
    <div class="flex flex-wrap gap-1.5">{signals_html}</div>
    <div class="text-xs">
      Active: <b>{html.escape(active_model["displayName"])}</b> &middot; Best Pick for Prompt: <b>{html.escape(best_pick_display)}</b>
    </div>
    <div class="text-xs text-[var(--muted-foreground)]">Dropdown Pool Evaluated ({html.escape(recommendation["poolSource"])}):</div>
    <div class="space-y-1.5">{pool_html}</div>
  </div>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(doc, encoding="utf-8")
    return output_path


SUPPORTED_PLUGIN_MANIFEST_KEYS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}


def check_environment() -> Dict[str, Any]:
    """Verifies Python 3.9+ runtime, stdlib availability, Marketplace manifest schema, and bundle integrity."""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 9)
    plugin_json_path = PLUGIN_ROOT / "plugin.json"
    plugin_json_ok = plugin_json_path.exists()
    manifest_schema_ok = False
    unknown_manifest_keys: List[str] = []
    if plugin_json_ok:
        try:
            manifest = json.loads(plugin_json_path.read_text(encoding="utf-8"))
            if isinstance(manifest, dict):
                unknown_manifest_keys = sorted(set(manifest.keys()) - SUPPORTED_PLUGIN_MANIFEST_KEYS)
                prompts = manifest.get("suggestedPrompts")
                prompts_ok = isinstance(prompts, list) and 1 <= len(prompts) <= 3
                required_present = all(
                    bool(manifest.get(k))
                    for k in ("name", "displayName", "version", "description", "logo", "author", "repository")
                )
                manifest_schema_ok = (not unknown_manifest_keys) and prompts_ok and required_present
        except Exception:
            manifest_schema_ok = False

    hooks_json_ok = (PLUGIN_ROOT / "hooks.json").exists()
    models_json_ok = (PLUGIN_ROOT / "models.json").exists()
    logo_ok = (PLUGIN_ROOT / "assets" / "logo.svg").exists()
    rules_ok = (PLUGIN_ROOT / "rules" / "AGENTS.md").exists()
    skills_ok = all(
        (PLUGIN_ROOT / "skills" / s / "SKILL.md").exists()
        for s in ("modelfit-check", "modelfit-setup", "modelfit-mode")
    )
    catalog = load_catalog()
    catalog_ok = len(catalog.get("families", [])) >= 5
    all_ok = (
        py_ok
        and plugin_json_ok
        and manifest_schema_ok
        and hooks_json_ok
        and models_json_ok
        and logo_ok
        and rules_ok
        and skills_ok
        and catalog_ok
    )
    return {
        "status": "healthy" if all_ok else "error",
        "pythonVersion": py_ver,
        "pythonRequirementMet": py_ok,
        "requiredMinimumPython": "3.9.0",
        "externalPipDependencies": "None (Python standard library only)",
        "bundleIntegrity": {
            "pluginJson": plugin_json_ok,
            "marketplaceManifestSchema": manifest_schema_ok,
            "unknownManifestKeys": unknown_manifest_keys,
            "hooksJson": hooks_json_ok,
            "modelsJson": models_json_ok,
            "catalogLoaded": catalog_ok,
            "logoSvg": logo_ok,
            "rulesAgentsMd": rules_ok,
            "skills": skills_ok,
        },
        "pluginRoot": str(PLUGIN_ROOT),
        "config": load_config(),
        "learnedModels": load_learned_models(),
    }


def run_hook_from_stdin() -> int:
    """Entrypoint when invoked by Antigravity's PreInvocation lifecycle hook."""
    raw_stdin = sys.stdin.read().strip()
    if not raw_stdin:
        print("{}")
        return 0

    try:
        hook_input = json.loads(raw_stdin)
        if not isinstance(hook_input, dict):
            print("{}")
            return 0
    except Exception:
        print("{}")
        return 0

    workspace_paths = hook_input.get("workspacePaths") or []
    config = load_config(workspace_paths=workspace_paths)
    if str(config.get("mode", "nudge")).lower() == "off":
        print("{}")
        return 0

    # Only ever act at the start of a user turn (invocationNum == 0)
    inv = hook_input.get("invocationNum", 0)
    if isinstance(inv, int) and inv > 0:
        print("{}")
        return 0

    catalog = load_catalog()
    transcript_path = hook_input.get("transcriptPath")
    trajectory = parse_transcript(
        transcript_path,
        max_turns=int(config.get("maxTranscriptTurns", 12)),
    )

    # Prefer lastUserInput from PreInvocation payload, falling back to transcript tail
    raw_last_input = str(hook_input.get("lastUserInput", "") or "").strip()
    prompt_text = extract_user_request(raw_last_input) if raw_last_input else trajectory.get("latest_user_prompt", "")

    raw_model_name = str(hook_input.get("modelName", "") or "").strip()
    if not raw_model_name:
        raw_model_name = trajectory.get("latest_model", "")

    custom_models = config.get("customModels") if isinstance(config.get("customModels"), dict) else {}
    explicit_list = [str(m).lower() for m in (config.get("availableModels") or [])]
    in_explicit_pool = raw_model_name.lower() in explicit_list
    active_model = resolve_model(
        raw_model_name,
        catalog,
        custom_models=custom_models,
        allow_heuristic_fallback=in_explicit_pool,
    )

    # Passively record observed models from this session for auto-discovery
    to_learn = list(trajectory.get("observed_models", []))
    if raw_model_name:
        to_learn.append(raw_model_name)
    learned_models = record_learned_models(to_learn, catalog, custom_models=custom_models)

    state_path = get_conv_state_path(hook_input)
    conv_state = load_conv_state(state_path)
    conversation_id = str(hook_input.get("conversationId", "") or "").strip()
    conv_entry = conv_state.get(conversation_id) if conversation_id else None
    turn_count = max(1, int(trajectory.get("turn_count", 1) or 1))

    # Learn from the previous nudge: did the user switch models on the next turn, or keep going?
    if isinstance(conv_entry, dict) and conv_entry.get("awaitingFeedback"):
        if turn_count > int(conv_entry.get("lastTurn", turn_count)):
            followed = active_model["displayName"] != conv_entry.get("lastModel")
            record_nudge_feedback(str(conv_entry.get("feedbackKey", "")), followed, config)
            conv_entry["awaitingFeedback"] = False
            conv_state[conversation_id] = conv_entry
            save_conv_state(state_path, conv_state)

    bypass, _ = should_bypass_hook(hook_input, prompt_text, config, trajectory, active_model)
    if bypass:
        print("{}")
        return 0

    demand = classify_task_demand(
        prompt_text,
        trajectory,
        spiral_escalation=bool(config.get("spiralEscalation", True)),
    )
    pool, pool_source = build_candidate_pool(config, catalog, learned_models, active_model)

    recommendation = recommend_model(
        active_model=active_model,
        demand=demand,
        pool=pool,
        pool_source=pool_source,
        config=config,
        trajectory=trajectory,
    )
    if not recommendation["shouldNudge"]:
        print("{}")
        return 0

    is_spiral = bool(demand.get("isFailureSpiral"))
    if not nudge_allowed_in_conversation(
        conv_entry,
        active_model["displayName"],
        is_spiral,
        int(config.get("maxNudgesPerConversation", 2)),
    ):
        print("{}")
        return 0

    fb_key = feedback_key(active_model["displayName"], recommendation["direction"])
    if not is_spiral and is_snoozed(fb_key):
        print("{}")
        return 0

    if conversation_id:
        prev = conv_entry if isinstance(conv_entry, dict) else {}
        conv_state[conversation_id] = {
            "count": int(prev.get("count", 0)) + 1,
            "lastTurn": turn_count,
            "lastModel": active_model["displayName"],
            "recommendedModel": recommendation["recommendedModel"],
            "direction": recommendation["direction"],
            "spiralShown": bool(prev.get("spiralShown")) or is_spiral,
            "awaitingFeedback": True,
            "feedbackKey": fb_key,
        }
        save_conv_state(state_path, conv_state)

    # Strict PreInvocationHookResult contract:
    # systemMessage == "" sends ZERO tokens to the LLM; metadata.user_markdown renders inline to the user.
    output = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": "",
                    "metadata": {
                        "user_markdown": recommendation["userMarkdown"],
                    },
                }
            }
        ]
    }
    print(json.dumps(output))
    return 0


def parse_models_csv(raw_csv: str) -> List[str]:
    items = [part.strip() for part in raw_csv.split(",")]
    dedup: List[str] = []
    seen = set()
    for it in items:
        if it and it.lower() not in seen:
            seen.add(it.lower())
            dedup.append(it)
    return dedup


def parse_custom_models_spec(raw_spec: str, catalog: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Parses comma-separated 'Model Name' or 'Model Name:Tier' entries into customModels metadata."""
    entries = parse_models_csv(raw_spec)
    parsed_custom: Dict[str, Dict[str, Any]] = {}
    clean_names: List[str] = []

    for entry in entries:
        m = re.match(r"^(.+?):([123])$", entry)
        if m:
            cname = m.group(1).strip()
            ctier = int(m.group(2))
            parsed_custom[cname] = {"tier": ctier}
            clean_names.append(cname)
        else:
            cname = entry.strip()
            res = resolve_model(cname, catalog)
            if res["known"]:
                # Already recognized in catalog; still track clean name for availableModels if needed
                clean_names.append(cname)
            else:
                # Unrecognized BYOK model without explicit :tier -> infer heuristic tier & register
                parsed_custom[cname] = {"tier": _infer_heuristic_tier(cname)}
                clean_names.append(cname)
    return parsed_custom, clean_names


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="ModelFit — Zero-Cost LLM Fit & Quota Advisor")
    parser.add_argument("--analyze", type=str, help="Analyze prompt complexity and model fit")
    parser.add_argument("--model", type=str, default="", help="Current model name/slug to evaluate against")
    parser.add_argument("--transcript", type=str, default="", help="Optional path to transcript.jsonl")
    parser.add_argument("--html-widget", type=str, default="", help="Optional output path for HTML fit card")
    parser.add_argument("--set-mode", choices=["nudge", "off"], help="Enable gentle nudges or turn off")
    parser.add_argument(
        "--set-directions",
        choices=["both", "upgrade", "downgrade"],
        help="Control whether ModelFit nudges step-ups, step-downs, or both",
    )
    parser.add_argument(
        "--set-sensitivity",
        choices=["conservative", "balanced", "strict"],
        help="Adjust mismatch threshold sensitivity",
    )
    parser.add_argument(
        "--set-preset",
        choices=["antigravity-default", "antigravity-free", "antigravity-paid", "auto"],
        help="Select a dropdown plan preset",
    )
    parser.add_argument(
        "--set-models",
        type=str,
        help="Comma-separated list of exact models available in your dropdown (supports 'Model:1|2|3' for custom BYOK)",
    )
    parser.add_argument(
        "--add-custom-model",
        type=str,
        help="Comma-separated BYOK / custom LLM(s) to add, e.g. 'DeepSeek-R1:3, My-Fast-Coder:1'",
    )
    parser.add_argument(
        "--clear-custom-models",
        action="store_true",
        help="Clear custom BYOK model tier overrides",
    )
    parser.add_argument(
        "--clear-models",
        action="store_true",
        help="Clear custom availableModels list and fall back to planPreset",
    )
    parser.add_argument(
        "--set-icon",
        choices=["emoji", "logo"],
        help="Nudge brand mark: 'emoji' (🎯, default) or 'logo' (experimental inline SVG)",
    )
    parser.add_argument(
        "--reset-snoozes",
        action="store_true",
        help="Clear learned nudge snoozes (nudges you ignored 3+ times)",
    )
    parser.add_argument("--list-catalog", action="store_true", help="Print model families and plan presets")
    parser.add_argument("--status", action="store_true", help="Print current ModelFit config and learned models")
    parser.add_argument("--doctor", action="store_true", help="Verify runtime requirements and bundle integrity")

    args = parser.parse_args(argv)

    if args.doctor:
        report = check_environment()
        print(json.dumps(report, indent=2))
        return 0 if report["status"] == "healthy" else 1

    if args.reset_snoozes:
        save_feedback({"pairs": {}})
        print(json.dumps({"status": "snoozes cleared"}, indent=2))
        return 0

    if args.list_catalog:
        catalog = load_catalog()
        summary = {
            "planPresets": catalog.get("planPresets", {}),
            "families": [
                {
                    "id": f.get("id"),
                    "displayName": f.get("displayName"),
                    "vendor": f.get("vendor"),
                    "baseTier": f.get("baseTier"),
                    "supportsThinkingLevels": f.get("supportsThinkingLevels"),
                    "strengths": f.get("strengths"),
                }
                for f in catalog.get("families", [])
            ],
        }
        print(json.dumps(summary, indent=2))
        return 0

    if (
        args.set_mode
        or args.set_directions
        or args.set_sensitivity
        or args.set_preset
        or args.set_models is not None
        or args.add_custom_model is not None
        or args.clear_custom_models
        or args.clear_models
        or args.set_icon
    ):
        current_cfg = load_config()
        catalog = load_catalog()
        updates: Dict[str, Any] = {}
        custom_map: Dict[str, Any] = (
            dict(current_cfg.get("customModels", {}))
            if isinstance(current_cfg.get("customModels"), dict)
            else {}
        )
        if args.clear_custom_models:
            custom_map = {}

        if args.set_mode:
            updates["mode"] = args.set_mode
        if args.set_directions:
            updates["directions"] = args.set_directions
        if args.set_sensitivity:
            updates["sensitivity"] = args.set_sensitivity
        if args.set_preset:
            updates["planPreset"] = args.set_preset
        if args.set_icon:
            updates["iconStyle"] = args.set_icon
        if args.clear_models:
            updates["availableModels"] = []
        elif args.set_models is not None:
            parsed_custom, clean_list = parse_custom_models_spec(args.set_models, catalog)
            custom_map.update(parsed_custom)
            updates["availableModels"] = clean_list

        if args.add_custom_model is not None:
            parsed_custom, clean_added = parse_custom_models_spec(args.add_custom_model, catalog)
            for cname in clean_added:
                if cname not in parsed_custom:
                    res = resolve_model(cname, catalog)
                    parsed_custom[cname] = {"tier": res["baseTier"]}
            custom_map.update(parsed_custom)
            # If user maintains an explicit availableModels list, append the newly added BYOK models there too
            active_explicit = list(
                updates.get("availableModels", current_cfg.get("availableModels") or [])
            )
            if active_explicit:
                seen_lower = {str(x).lower() for x in active_explicit}
                for cname in clean_added:
                    if cname.lower() not in seen_lower:
                        active_explicit.append(cname)
                        seen_lower.add(cname.lower())
                updates["availableModels"] = active_explicit

        updates["customModels"] = custom_map
        cfg = save_config(updates)
        print(json.dumps({"status": "updated", "config": cfg, "learnedModels": load_learned_models()}, indent=2))
        return 0

    if args.status:
        cfg = load_config()
        catalog = load_catalog()
        learned = load_learned_models()
        custom_models = cfg.get("customModels") if isinstance(cfg.get("customModels"), dict) else {}
        dummy_active = resolve_model("Gemini Hydrogen (Medium)", catalog, custom_models=custom_models)
        pool, source = build_candidate_pool(cfg, catalog, learned, dummy_active)
        print(
            json.dumps(
                {
                    "plugin": "modelfit",
                    "config": cfg,
                    "learnedModels": learned,
                    "effectivePoolSource": source,
                    "effectiveDropdownPool": [m["displayName"] for m in pool],
                    "snoozedNudges": [
                        k for k in load_feedback()["pairs"].keys() if is_snoozed(k)
                    ],
                },
                indent=2,
            )
        )
        return 0

    if args.analyze is not None or args.html_widget:
        cfg = load_config()
        catalog = load_catalog()
        custom_models = cfg.get("customModels") if isinstance(cfg.get("customModels"), dict) else {}
        trajectory = parse_transcript(
            args.transcript or None,
            max_turns=int(cfg.get("maxTranscriptTurns", 12)),
        )
        learned = record_learned_models(
            trajectory.get("observed_models", []),
            catalog,
            custom_models=custom_models,
        )

        draft = args.analyze if args.analyze else trajectory.get("latest_user_prompt", "")
        if not draft:
            draft = "Check which model best fits this conversation"

        raw_model = args.model or trajectory.get("latest_model", "") or "Gemini Carbon (Medium)"
        active_model = resolve_model(
            raw_model,
            catalog,
            custom_models=custom_models,
            allow_heuristic_fallback=True,
        )
        demand = classify_task_demand(
            draft,
            trajectory,
            spiral_escalation=bool(cfg.get("spiralEscalation", True)),
        )
        pool, pool_source = build_candidate_pool(cfg, catalog, learned, active_model)
        rec = recommend_model(
            active_model=active_model,
            demand=demand,
            pool=pool,
            pool_source=pool_source,
            config=cfg,
            trajectory=trajectory,
            include_setup_hint=False,
        )

        result: Dict[str, Any] = {
            "prompt": draft,
            "activeModel": active_model,
            "demand": demand,
            "recommendation": rec,
            "evaluatedPool": [
                {
                    "displayName": m["displayName"],
                    "baseTier": m["baseTier"],
                    "capability": m["capability"],
                    "cost": m["cost"],
                }
                for m in pool
            ],
        }
        if args.html_widget:
            widget_path = generate_html_widget(
                prompt_text=draft,
                active_model=active_model,
                demand=demand,
                recommendation=rec,
                pool=pool,
                output_path=Path(args.html_widget).expanduser(),
            )
            result["htmlWidgetPath"] = str(widget_path)

        print(json.dumps(result, indent=2))
        return 0

    return run_hook_from_stdin()


if __name__ == "__main__":
    sys.exit(main())
