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
from typing import Any, Dict, List, Optional, Tuple


PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PLUGIN_ROOT / "config.json"
MODELS_PATH = PLUGIN_ROOT / "models.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "mode": "nudge",  # "nudge" | "off"
    "directions": "both",  # "both" | "upgrade" | "downgrade"
    "sensitivity": "balanced",  # "conservative" | "balanced" | "strict"
    "cooldownTurns": 3,
    "spiralEscalation": True,
    "maxTranscriptTurns": 12,
    "planPreset": "antigravity-default",  # "antigravity-default" | "antigravity-free" | "antigravity-paid" | "auto"
    "availableModels": [],
    "customModels": {},  # Optional BYOK map: {"My Custom LLM": {"tier": 1|2|3, "strengths": "..."}}
}

TIER_DEFAULTS: Dict[int, Tuple[float, float, str]] = {
    1: (1.30, 1.05, "Fast responses, low cost, routine edits, and quick lookups"),
    2: (2.35, 2.15, "Balanced daily coding, feature implementation, and tests"),
    3: (3.10, 3.10, "Deep multi-file reasoning, architecture, and complex root-cause debugging"),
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

# Signals indicating lightweight / mechanical / quick-lookup tasks (Tier 1)
LIGHT_TASK_PATTERNS: List[Tuple[str, int, str]] = [
    (
        r"\b(?:write|draft|generate|suggest)\s+(?:a\s+|the\s+)?(?:git\s+)?(?:commit\s+message|pr\s+title|changelog\s+entry)\b",
        -24,
        "draft a commit message or PR summary",
    ),
    (
        r"\b(?:fix|correct)\s+(?:a\s+|the\s+|this\s+)?(?:typo|typos|spelling|grammar|indentation|whitespace)\b",
        -26,
        "fix a quick typo or formatting issue",
    ),
    (
        r"\b(?:rename|reformat|prettify|format|indent|sort)\s+(?:this|the|these|all)?\b",
        -18,
        "do a quick rename or format cleanup",
    ),
    (
        r"\b(?:add|write|update)\s+(?:a\s+|the\s+)?(?:docstring|docstrings|jsdoc|comment|comments|type\s+hint|type\s+annotations?)\b",
        -16,
        "add docstrings, comments, or type hints",
    ),
    (
        r"\b(?:convert|translate)\s+(?:this\s+)?(?:json|yaml|yml|csv|toml|xml|curl)\s+(?:to|into)\b",
        -20,
        "convert between data formats",
    ),
    (
        r"^(?:what\s+(?:is|does|command)|how\s+do\s+i|show\s+me\s+the\s+command|give\s+me\s+a\s+regex)\b",
        -15,
        "look up a quick command or syntax question",
    ),
]

# Signals indicating standard multi-step software engineering tasks (Tier 2)
STANDARD_CODING_PATTERNS: List[Tuple[str, int, str]] = [
    (
        r"\b(?:implement|build|create|add|wire|integrate|expose)\s+(?:a\s+|an\s+|the\s+|new\s+)?(?:endpoint|route|handler|component|hook|service|cli|command|script|middleware|feature|function|class|module)\b",
        14,
        "implement a feature or component",
    ),
    (
        r"\b(?:write|add|update|fix)\s+(?:unit\s+|integration\s+|e2e\s+)?tests?\b",
        12,
        "write or update tests",
    ),
    (
        r"\b(?:refactor|extract|decouple|modularize|clean\s+up)\b",
        12,
        "refactor existing code",
    ),
    (
        r"\b(?:bug|error|exception|traceback|failing|broken|crash)\b",
        10,
        "investigate a bug or error",
    ),
]

# Signals indicating deep reasoning, architecture, or hard systems problems (Tier 3)
DEEP_REASONING_PATTERNS: List[Tuple[str, int, str]] = [
    (
        r"\b(?:architect(?:ure|ural)?|system\s+design|design\s+doc|rfc|trade-?offs?|feasibility|scalab(?:le|ility)|distributed|microservice|consensus|event-?driven|state\s+machine)\b",
        26,
        "design system architecture or evaluate trade-offs",
    ),
    (
        r"\b(?:race\s+condition|deadlock|livelock|concurrency|thread-?safe|atomic|mutex|lock-?free|async\s+bug|event\s+loop\s+block|flaky|intermittent|heisenbug)\b",
        30,
        "debug a concurrency or race-condition issue",
    ),
    (
        r"\b(?:memory\s+leak|bottleneck|profil(?:e|ing)|time\s+complexity|o\(n\^?\d*\)|latency\s+spike|throughput|zero-?copy|cache\s+invalidation)\b",
        24,
        "solve a performance or algorithmic bottleneck",
    ),
    (
        r"\b(?:security\s+audit|threat\s+model|vulnerabilit(?:y|ies)|auth(?:entication|orization)\s+bypass|injection|xss|csrf|ssrf|privilege\s+escalation|cryptograph\w*)\b",
        28,
        "run a security or vulnerability analysis",
    ),
    (
        r"\b(?:migration\s+plan|zero-?downtime|backwards?-?compatible|breaking\s+changes?|cross-?cutting|end-?to-?end\s+redesign|multi-?repo|monorepo)\b",
        24,
        "plan a complex multi-file migration",
    ),
    (
        r"\b(?:root\s+cause|deep\s+dive|prove|formal(?:ly)?|invariant|edge\s+cases?)\b",
        16,
        "do deep root-cause or edge-case analysis",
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
    """Deterministically scores prompt & trajectory reasoning demand (0-100 -> Tier 1/2/3)."""
    text = prompt_text.strip()
    lower = text.lower()
    words = re.findall(r"\b\w+\b", lower)
    word_count = len(words)

    score = 38  # Baseline sits near the lower end of Tier 2
    signals: List[str] = []

    # 1. Pattern-based task intent signals
    light_hits = 0
    for pat, delta, label in LIGHT_TASK_PATTERNS:
        if re.search(pat, lower):
            score += delta
            light_hits += 1
            signals.append(label)

    std_hits = 0
    for pat, delta, label in STANDARD_CODING_PATTERNS:
        if re.search(pat, lower):
            score += delta
            std_hits += 1
            signals.append(label)

    deep_hits = 0
    for pat, delta, label in DEEP_REASONING_PATTERNS:
        if re.search(pat, lower):
            score += delta
            deep_hits += 1
            signals.append(label)

    # 2. Structural & scope complexity signals
    file_mentions = re.findall(
        r"\b[\w./-]+\.(?:py|ts|tsx|js|jsx|go|rs|java|kt|swift|cpp|c|h|cs|rb|php|sql|proto|yaml|yml|json|toml|sh|md)\b",
        text,
    )
    unique_files = {f.lower() for f in file_mentions}
    if len(unique_files) >= 3:
        score += 16
        signals.append(f"multi-file scope ({len(unique_files)} files referenced)")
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
        signals.append("stack trace / crash dump")

    code_fence_count = text.count("```") // 2
    if code_fence_count >= 2 or (code_fence_count == 1 and len(text.splitlines()) >= 18):
        score += 10
        signals.append("embedded multi-line code/logs")

    numbered_items = len(re.findall(r"(?:^|\n)\s*(?:\d+[.)]|[-*])\s+\S+", text))
    if numbered_items >= 4:
        score += 12
        signals.append(f"multi-constraint checklist ({numbered_items} items)")

    if word_count <= 9 and deep_hits == 0 and std_hits == 0 and not has_stack_trace:
        score -= 16
        if not signals:
            signals.append("run a quick single-step request")
    elif word_count <= 16 and deep_hits == 0 and std_hits == 0 and light_hits == 0 and "?" in text:
        score -= 12
        signals.append("answer a quick lookup question")
    elif word_count >= 85:
        score += 12
        signals.append("work through a detailed multi-requirement spec")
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
        err_note = f"{consecutive_errors} recent error(s)" if consecutive_errors >= 1 else "unresolved retry"
        signals.insert(0, f"break out of a repeated debugging loop ({err_note})")

    score = max(5, min(98, score))

    if score < 35:
        tier = 1
        tier_label = "Tier 1 — Fast / Lightweight"
        target_capability = 1.25
    elif score < 68:
        tier = 2
        tier_label = "Tier 2 — Balanced Engineering"
        target_capability = 2.35
    else:
        tier = 3
        tier_label = "Tier 3 — Deep Reasoning / Frontier"
        target_capability = 3.10

    if not signals:
        signals.append("standard coding / conversational turn")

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
        "isFailureSpiral": is_failure_spiral,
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


def recommend_model(
    active_model: Dict[str, Any],
    demand: Dict[str, Any],
    pool: List[Dict[str, Any]],
    pool_source: str,
    config: Dict[str, Any],
    trajectory: Dict[str, Any],
    include_setup_hint: bool = False,
) -> Dict[str, Any]:
    """Compares active_model against task demand & available pool to decide if a gentle nudge helps."""
    directions = str(config.get("directions", "both")).lower()
    sensitivity = str(config.get("sensitivity", "balanced")).lower()
    turn_count = int(trajectory.get("turn_count", 1) or 1)
    active_errors = trajectory.get("active_errors") or []
    is_spiral = bool(demand.get("isFailureSpiral"))
    rec_tier = int(demand["recommendedTier"])
    target_cap = float(demand["targetCapability"])
    demand_score = int(demand["demandScore"])

    concrete_candidates = [m for m in pool if not m.get("dynamicRouter")]
    router_candidates = [m for m in pool if m.get("dynamicRouter")]

    # Sensitivity thresholds
    if sensitivity == "strict":
        upgrade_gap_min = 0.55
        downgrade_min_cost = 2.20
        downgrade_cost_saving = 0.85
        allow_midthread_downgrade = True
    elif sensitivity == "conservative":
        upgrade_gap_min = 1.25
        downgrade_min_cost = 3.20
        downgrade_cost_saving = 1.40
        allow_midthread_downgrade = False
    else:  # balanced (default)
        upgrade_gap_min = 0.85
        downgrade_min_cost = 2.75
        downgrade_cost_saving = 1.15
        allow_midthread_downgrade = False

    primary_intent = demand.get("signals", ["complete this task"])[0]
    extra_signals = demand.get("signals", [])[1:2]
    intent_phrase = (
        f"{primary_intent} ({extra_signals[0]})" if extra_signals else primary_intent
    )
    signals_summary = ", ".join(demand.get("signals", [])[:2])

    # --- 1. Check Step-Up (Upgrade) ---
    cap_gap = round(target_cap - float(active_model["capability"]), 2)
    needs_upgrade = (cap_gap >= upgrade_gap_min) or (
        is_spiral and float(active_model["capability"]) < 3.0
    )

    if directions in {"both", "upgrade"} and needs_upgrade:
        stronger = [
            m
            for m in concrete_candidates
            if float(m["capability"]) >= float(active_model["capability"]) + max(0.35, upgrade_gap_min * 0.6)
        ]
        if stronger:
            # Prefer the cleanest fit that satisfies target_cap without overshooting unnecessarily,
            # or the strongest available model if none reaches target_cap.
            meeting = [m for m in stronger if float(m["capability"]) >= target_cap - 0.15]
            if meeting:
                meeting.sort(key=lambda m: (float(m["cost"]), float(m["capability"])))
                best = meeting[0]
            else:
                stronger.sort(key=lambda m: float(m["capability"]), reverse=True)
                best = stronger[0]

            alt_router = router_candidates[0]["displayName"] if (router_candidates and rec_tier == 3) else None
            alt_text = f" (or **{alt_router}**)" if alt_router else ""
            why_better = best["strengths"].lower() or "deeper reasoning"
            reason = (
                f"It seems like you're trying to **{intent_phrase}** (currently on **{active_model['displayName']}**). "
                f"For tasks like that, **{best['displayName']}**{alt_text} is a better choice — optimized for {why_better}."
            )
            markdown = (
                f"💡 **ModelFit Tip:** Seems like you're trying to **{intent_phrase}** "
                f"(currently on **{active_model['displayName']}**). "
                f"For tasks like that, **{best['displayName']}**{alt_text} is a better choice — "
                f"built for {why_better}."
            )
            if include_setup_hint and pool_source == "auto-learned":
                markdown += " *(Run `/modelfit-setup` anytime to customize your dropdown models.)*"

            return {
                "shouldNudge": True,
                "direction": "upgrade",
                "recommendedModel": best["displayName"],
                "alternativeRouter": alt_router,
                "reason": reason,
                "userMarkdown": markdown,
                "poolSource": pool_source,
            }

        # Only if pool is auto-learned (user hasn't locked their dropdown yet) and we hit Tier 3 on Tier 1
        if pool_source == "auto-learned" and active_model["baseTier"] == 1 and rec_tier == 3:
            reason = (
                f"It seems like you're trying to **{intent_phrase}** (currently on **{active_model['displayName']}**). "
                "For deep-reasoning tasks like that, **Gemini Neon** or **Orchestrator** (if in your dropdown) is a better choice."
            )
            markdown = (
                f"💡 **ModelFit Tip:** Seems like you're trying to **{intent_phrase}** "
                f"(currently on **{active_model['displayName']}**). "
                "For tasks like that, **Gemini Neon** or **Orchestrator** (if available in your dropdown) is a better choice. "
                "*(Use `/modelfit-setup` once to set your exact dropdown list.)*"
            )
            return {
                "shouldNudge": True,
                "direction": "upgrade",
                "recommendedModel": "Gemini Neon / Orchestrator (if available)",
                "alternativeRouter": "Orchestrator",
                "reason": reason,
                "userMarkdown": markdown,
                "poolSource": pool_source,
            }

    # --- 2. Check Step-Down (Quota & Latency Saver) ---
    # Avoid mid-conversation step-down nudges that would bust prompt caches on quick follow-ups
    early_turn_ok = (turn_count <= 2) or allow_midthread_downgrade
    can_downgrade = (
        directions in {"both", "downgrade"}
        and rec_tier == 1
        and not is_spiral
        and not active_errors
        and early_turn_ok
        and float(active_model["cost"]) >= downgrade_min_cost
        and (sensitivity != "conservative" or demand_score <= 22)
    )

    if can_downgrade:
        lighter = [
            m
            for m in concrete_candidates
            if m["baseTier"] == 1
            and float(active_model["cost"]) - float(m["cost"]) >= downgrade_cost_saving
        ]
        if not lighter:
            # Fall back to a Tier 2 low-cost model if user has no Tier 1 in a custom pool
            lighter = [
                m
                for m in concrete_candidates
                if float(m["capability"]) >= 1.1
                and float(active_model["cost"]) - float(m["cost"]) >= downgrade_cost_saving
            ]

        if lighter:
            # Pick a comfortable Tier 1 model (prefer Medium/default over ultra-low if available)
            lighter.sort(key=lambda m: (abs(float(m["capability"]) - 1.3), float(m["cost"])))
            best = lighter[0]
            reason = (
                f"It seems like you're trying to **{intent_phrase}** (currently on **{active_model['displayName']}**). "
                f"For lightweight prompts like that, **{best['displayName']}** is a better choice — faster response and saves frontier quota."
            )
            markdown = (
                f"💡 **ModelFit Tip:** Seems like you're trying to **{intent_phrase}** "
                f"(currently on **{active_model['displayName']}**). "
                f"For lightweight tasks like that, **{best['displayName']}** is a better choice — "
                "it responds faster and saves your frontier quota."
            )
            if include_setup_hint and pool_source == "auto-learned":
                markdown += " *(Run `/modelfit-setup` anytime to customize your dropdown list.)*"

            return {
                "shouldNudge": True,
                "direction": "downgrade",
                "recommendedModel": best["displayName"],
                "alternativeRouter": None,
                "reason": reason,
                "userMarkdown": markdown,
                "poolSource": pool_source,
            }

    return {
        "shouldNudge": False,
        "direction": "none",
        "recommendedModel": active_model["displayName"],
        "alternativeRouter": None,
        "reason": f"**{active_model['displayName']}** is a good fit for {demand['tierLabel']} ({signals_summary}).",
        "userMarkdown": "",
        "poolSource": pool_source,
    }


def check_cooldown(
    conv_state: Dict[str, Any],
    conversation_id: str,
    turn_count: int,
    active_model_name: str,
    recommendation: Dict[str, Any],
    demand: Dict[str, Any],
    cooldown_turns: int,
) -> bool:
    """Returns True if cooldown suppresses this nudge to prevent alert fatigue."""
    if not conversation_id:
        return False
    entry = conv_state.get(conversation_id)
    if not isinstance(entry, dict):
        return False

    # Always allow a newly triggered failure-spiral rescue nudge if we haven't already nudged for a spiral
    if demand.get("isFailureSpiral") and not entry.get("wasSpiral"):
        return False

    # If the user changed models since the last nudge, reset cooldown
    if entry.get("activeModel") and entry.get("activeModel") != active_model_name:
        return False

    last_turn = int(entry.get("turnCount", -999))
    if turn_count > 0 and (turn_count - last_turn) < max(1, cooldown_turns):
        return True

    return False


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
    rec_name = str(recommendation.get("recommendedModel", "")).lower()
    act_name = str(active_model.get("displayName", "")).lower()
    for m in sorted(pool, key=lambda x: float(x["capability"])):
        m_disp = m["displayName"]
        is_rec = m_disp.lower() == rec_name and should_nudge
        is_act = m_disp.lower() == act_name
        tag = ""
        row_border = "border-[var(--card-border)]"
        if is_act and not should_nudge:
            tag = '<span class="text-xs font-semibold text-[var(--success)]">Active &amp; Matched</span>'
        elif is_act:
            tag = '<span class="text-xs text-[var(--muted-foreground)]">Current Selection</span>'
        elif is_rec:
            tag = '<span class="text-xs font-semibold text-[var(--primary)]">Recommended</span>'
            row_border = "border-[var(--primary)]"
        pool_rows.append(
            f'<div class="flex flex-wrap items-center justify-between gap-2 text-xs px-2.5 py-1.5 rounded border {row_border} bg-[var(--card)]">'
            f'<div><span class="font-medium text-[var(--foreground)]">{html.escape(m_disp)}</span> '
            f'<span class="text-[var(--muted-foreground)]">(Tier {m["baseTier"]} · cap {m["capability"]} · cost {m["cost"]})</span></div>'
            f"<div>{tag}</div></div>"
        )

    pool_html = "\n".join(pool_rows) or '<div class="text-xs text-[var(--muted-foreground)]">No models configured yet.</div>'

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
        <div class="text-xs text-[var(--muted-foreground)]">{html.escape(demand["tierLabel"])} · Demand Score: <b>{score}/100</b></div>
      </div>
      <span class="text-xs font-semibold px-2.5 py-0.5 rounded-full border {badge_cls}">{html.escape(badge_text)}</span>
    </div>
    <div class="text-xs font-mono text-[var(--muted-foreground)] bg-[var(--card)] border border-[var(--card-border)] rounded px-2.5 py-1.5 break-words">&ldquo;{html.escape(prompt_text[:240])}&rdquo;</div>
    <div class="w-full h-2 rounded-full bg-[var(--card)] border border-[var(--card-border)] overflow-hidden">
      <div class="h-full bg-[var(--primary)]" style="width: {score}%;"></div>
    </div>
    <div class="flex flex-wrap gap-1.5">{signals_html}</div>
    <div class="text-xs">
      Active: <b>{html.escape(active_model["displayName"])}</b> &rarr; Recommended: <b>{html.escape(str(recommendation["recommendedModel"]))}</b>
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


def check_environment() -> Dict[str, Any]:
    """Verifies Python 3.9+ runtime, stdlib availability, and plugin bundle integrity."""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 9)
    plugin_json_ok = (PLUGIN_ROOT / "plugin.json").exists()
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

    state_path = get_conv_state_path(hook_input)
    conv_state = load_conv_state(state_path)
    conversation_id = str(hook_input.get("conversationId", "") or "").strip()
    already_hinted_setup = bool(conv_state.get(conversation_id, {}).get("setupHintShown", False))

    recommendation = recommend_model(
        active_model=active_model,
        demand=demand,
        pool=pool,
        pool_source=pool_source,
        config=config,
        trajectory=trajectory,
        include_setup_hint=(not already_hinted_setup),
    )

    if not recommendation["shouldNudge"]:
        print("{}")
        return 0

    turn_count = max(1, int(trajectory.get("turn_count", 1) or 1))
    cooldown_turns = int(config.get("cooldownTurns", 3))
    if check_cooldown(
        conv_state=conv_state,
        conversation_id=conversation_id,
        turn_count=turn_count,
        active_model_name=active_model["displayName"],
        recommendation=recommendation,
        demand=demand,
        cooldown_turns=cooldown_turns,
    ):
        print("{}")
        return 0

    if conversation_id:
        conv_state[conversation_id] = {
            "turnCount": turn_count,
            "activeModel": active_model["displayName"],
            "recommendedModel": recommendation["recommendedModel"],
            "direction": recommendation["direction"],
            "wasSpiral": bool(demand.get("isFailureSpiral")),
            "setupHintShown": True,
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
    parser.add_argument("--list-catalog", action="store_true", help="Print model families and plan presets")
    parser.add_argument("--status", action="store_true", help="Print current ModelFit config and learned models")
    parser.add_argument("--doctor", action="store_true", help="Verify runtime requirements and bundle integrity")

    args = parser.parse_args(argv)

    if args.doctor:
        report = check_environment()
        print(json.dumps(report, indent=2))
        return 0 if report["status"] == "healthy" else 1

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
