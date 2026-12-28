---
name: modelfit-check
description: >-
  Evaluate which LLM in the user's dropdown is the best choice for any prompt
  (writing, research, strategy, math/science, everyday tasks, or coding) and
  render an interactive fit breakdown. Triggered by /modelfit-check.
---

# ModelFit Check (`/modelfit-check`) — Best Model Finder & Fit Diagnostic

Use this skill when the user invokes `/modelfit-check` (with an optional draft prompt) or asks which model in their dropdown is best for a prompt.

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
   To display the visual fit card inline in chat, read `<ARTIFACT_DIR>/scratch/modelfit_preview.html` and save it to `<ARTIFACT_DIR>/modelfit_card.html` using `write_file` with `Overwrite: true` and `ArtifactMetadata: { "UserFacing": true, "RequestFeedback": false, "Summary": "ModelFit Prompt & Dropdown Evaluation" }`, then embed it:

   ```markdown
   <agent-embed src="file:///<ARTIFACT_DIR>/modelfit_card.html"></agent-embed>
   ```

3. **Present Clear, Friendly Recommendations**:
   - State the detected **Domain** (`demand.domainLabel` — e.g. *Writing & Communication*, *Research, Strategy & Business*, *Math, Science & Data*, *General & Everyday*, or *Software & Technical*) and **Depth Tier** (`demand.tierLabel`).
   - Highlight the **Best Pick in Your Dropdown** (`recommendation.bestForPrompt`) and explain in 1–2 plain sentences why it suits this prompt (`recommendation.bestForPromptReason`), alongside whether their currently selected model is already a good fit or worth switching.
