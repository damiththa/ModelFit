---
name: modelfit-mode
description: >-
  View or update ModelFit's operating mode (nudge vs. off), nudge direction
  (both, upgrade-only, downgrade-only), and sensitivity (conservative, balanced,
  strict). Triggered by /modelfit-mode.
---

# ModelFit Mode (`/modelfit-mode`) — Nudge Behavior & Sensitivity

Use this skill when the user invokes `/modelfit-mode` or asks to turn ModelFit nudges on/off, restrict nudge directions, or change sensitivity.

## Locating the Engine Script

Resolve [modelfit_engine.py](../../scripts/modelfit_engine.py) relative to this `SKILL.md` file (`~/.gemini/config/plugins/modelfit/scripts/modelfit_engine.py` for global installs, or `<workspace>/.agents/plugins/modelfit/scripts/modelfit_engine.py` for workspace installs).

## Settings Reference

- **`mode`**:
  - `nudge` *(Default)* — Renders a zero-token inline tip (`metadata.user_markdown`) when a clear model mismatch or debugging loop is detected.
  - `off` — Disables automatic `PreInvocation` nudges; `/modelfit-check` remains available on demand.
- **`directions`**:
  - `both` *(Default)* — Nudges both step-ups (hard tasks / debugging spirals) and step-downs (quota & latency savers on early turns).
  - `upgrade` — Only nudges when a stronger model is recommended.
  - `downgrade` — Only nudges when a lighter/faster model can save quota.
- **`sensitivity`**:
  - `balanced` *(Default)* — Nudges on clear tier gaps without nagging daily-driver models on mid-thread follow-ups.
  - `conservative` — Only nudges extreme mismatches (Tier 1 vs. Tier 3) or active failure spirals.
  - `strict` — Tighter quota-saving and capability matching across all turns.

## Steps

1. Check current configuration:
   ```bash
   python3 <ENGINE_PATH> --status
   ```
2. If the user did not specify exact settings in their prompt, call `ask_question` to let them pick `mode`, `directions`, and `sensitivity`.
3. Apply updates:
   ```bash
   python3 <ENGINE_PATH> --set-mode <nudge|off> --set-directions <both|upgrade|downgrade> --set-sensitivity <conservative|balanced|strict>
   ```
4. Confirm the active configuration to the user.
