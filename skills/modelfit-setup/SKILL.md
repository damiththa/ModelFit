---
name: modelfit-setup
description: >-
  Configure which LLMs are available in the user's model dropdown—starting from
  the default Antigravity preset, selecting an exact checklist, or adding custom
  / BYOK LLMs—so ModelFit only compares models the user has access to. Triggered
  by /modelfit-setup.
---

# ModelFit Setup (`/modelfit-setup`) — Configure Dropdown & Custom / BYOK LLMs

Use this skill when the user invokes `/modelfit-setup` or wants to customize their dropdown models or register Bring-Your-Own-Key (BYOK) / custom LLMs.

## Locating the Engine Script

Resolve [modelfit_engine.py](../../scripts/modelfit_engine.py) relative to this `SKILL.md` file (`~/.gemini/config/plugins/modelfit/scripts/modelfit_engine.py` for global installs, or `<workspace>/.agents/plugins/modelfit/scripts/modelfit_engine.py` for workspace installs).

## Steps

1. **Inspect Current Pool, Custom BYOK Models & Learned Models**:
   ```bash
   python3 <ENGINE_PATH> --status
   ```
   Show the user their current `planPreset` (defaults out-of-the-box to `antigravity-default`), any registered `customModels` (BYOK), any explicit `availableModels`, and their `effectiveDropdownPool`.

2. **Ask How They Want to Configure Their Dropdown**:
   Call `ask_question` (unless they already specified the exact change in their message):
   - **Dropdown configuration mode**:
     - `(Recommended) Default Antigravity Dropdown + Add Custom / BYOK LLMs`
     - `Default Antigravity Dropdown (Hydrogen, Helium, Carbon, Neon, Orchestrator)`
     - `Select exact checklist of models in my dropdown`
     - `Antigravity Free / Starter Dropdown (Gemini Hydrogen variants only)`
   - If they want to **add Custom / BYOK LLMs** (e.g., Claude, GPT, DeepSeek, Qwen, Llama, Mistral, Ollama, or internal enterprise models), ask for the model name(s) and their capability tier:
     - `1` = Fast / Lightweight (`Name:1`)
     - `2` = Balanced Everyday Work — Writing, Research, Analysis & Coding (`Name:2`)
     - `3` = Deep Reasoning & Complex Analysis (`Name:3`)
     *(Built-in families like Claude, GPT, o3, DeepSeek-R1, Qwen, Mistral/Codestral, Llama, and Grok are auto-tiered automatically even without `:1|2|3`.)*

3. **Apply & Verify**:
   - **Default Antigravity preset + extra BYOK models**:
     ```bash
     python3 <ENGINE_PATH> --clear-models --set-preset antigravity-default --add-custom-model "Claude Sonnet 4.5, My-Custom-Reasoner:3"
     ```
   - **Exact custom dropdown list** (supports mixing built-in and `CustomName:1|2|3`):
     ```bash
     python3 <ENGINE_PATH> --clear-custom-models --set-models "Gemini Hydrogen (Low), Gemini Carbon (High), DeepSeek-R1:3"
     ```
   - **Reset to out-of-the-box default**:
     ```bash
     python3 <ENGINE_PATH> --clear-models --clear-custom-models --set-preset antigravity-default
     ```
   Confirm the updated `effectiveDropdownPool` from the JSON output.
