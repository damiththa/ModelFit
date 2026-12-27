---
name: modelfit-check
description: >-
  Evaluate whether the currently selected LLM is optimal for a draft prompt or the
  active conversation trajectory, comparing against the user's available dropdown
  models and explaining the reasoning. Triggered by /modelfit-check.
---

# ModelFit Check (`/modelfit-check`) — Prompt & Dropdown Fit Diagnostic

Use this skill when the user invokes `/modelfit-check` (with an optional draft prompt) or asks which model in their dropdown best fits a task.

## Locating the Engine Script

Resolve [modelfit_engine.py](../../scripts/modelfit_engine.py) relative to this `SKILL.md` file (for global installs: `~/.gemini/config/plugins/modelfit/scripts/modelfit_engine.py`; for workspace installs: `<workspace>/.agents/plugins/modelfit/scripts/modelfit_engine.py`).

## Steps

1. **Run the Analyzer**:
   Determine the current conversation's `transcript.jsonl` (`<appDataDir>/brain/<conversation-id>/.system_generated/logs/transcript.jsonl`). Run the engine with `--analyze` and `--transcript` (plus `--html-widget` in scratch if rendering the inline card):

   ```bash
   python3 <ENGINE_PATH> \
     --analyze "<USER_DRAFT_OR_EMPTY>" \
     --transcript "<TRANSCRIPT_JSONL_PATH>" \
     --html-widget "<ARTIFACT_DIR>/scratch/modelfit_preview.html"
   ```

2. **Render the Interactive Fit Gauge Inline (Optional)**:
   To display the visual fit gauge inline in chat, read `<ARTIFACT_DIR>/scratch/modelfit_preview.html` and save it to `<ARTIFACT_DIR>/modelfit_card.html` using `write_file` with `Overwrite: true` and `ArtifactMetadata: { "UserFacing": true, "RequestFeedback": false, "Summary": "ModelFit Prompt & Dropdown Evaluation" }`, then embed it:

   ```markdown
   <agent-embed src="file:///<ARTIFACT_DIR>/modelfit_card.html"></agent-embed>
   ```

3. **Present Concise Reasoning**:
   - State the **Task Demand Tier** (`Tier 1 — Fast / Lightweight`, `Tier 2 — Balanced Engineering`, or `Tier 3 — Deep Reasoning / Frontier`) and the detected signals.
   - Compare the **Active Model** against the **Evaluated Dropdown Pool** and explain why keeping the current model, stepping up, or stepping down is recommended.
   - If `poolSource` is `"auto-learned"`, mention once that `/modelfit-setup` can lock in their exact dropdown list.
