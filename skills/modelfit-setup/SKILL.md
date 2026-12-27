---
name: modelfit-setup
description: >-
  Configure which LLMs are available in the user's model dropdown (via an exact
  checklist or plan preset) so ModelFit only compares and recommends models the
  user actually has access to. Triggered by /modelfit-setup.
---

# ModelFit Setup (`/modelfit-setup`) — Configure Available Dropdown Models

Use this skill when the user invokes `/modelfit-setup` or wants to set/update the models available in their UI dropdown.

## Locating the Engine Script

Resolve [modelfit_engine.py](../../scripts/modelfit_engine.py) relative to this `SKILL.md` file (`~/.gemini/config/plugins/modelfit/scripts/modelfit_engine.py` for global installs, or `<workspace>/.agents/plugins/modelfit/scripts/modelfit_engine.py` for workspace installs).

## Steps

1. **Inspect Current Pool & Learned Models**:
   ```bash
   python3 <ENGINE_PATH> --status
   ```
   Show the user their current `planPreset`, any custom `availableModels`, and any models passively auto-observed so far in `learnedModels`.

2. **Ask How They Want to Configure Their Dropdown**:
   Call `ask_question` with two concise questions (or follow what they already specified):
   - **Configuration approach**:
     - `(Recommended) Select exact models from my dropdown`
     - `Use Antigravity Paid preset (Hydrogen, Helium, Carbon, Neon, Orchestrator)`
     - `Use Antigravity Free / Starter preset (Gemini Hydrogen variants only)`
     - `Auto-discover from usage (reset custom list)`
   - If selecting exact models, present a multi-select (`is_multi_select: true`) of common dropdown entries (including any `learnedModels`) so they can check every model visible in their dropdown (they can also type custom/BYOK models via Other).

3. **Apply & Verify**:
   - For an exact model list:
     ```bash
     python3 <ENGINE_PATH> --set-models "Model 1, Model 2, Model 3"
     ```
   - For a plan preset (clearing custom overrides first if switching presets):
     ```bash
     python3 <ENGINE_PATH> --clear-models --set-preset <auto|antigravity-free|antigravity-paid>
     ```
   Confirm the updated `effectiveDropdownPool` from the command output.
