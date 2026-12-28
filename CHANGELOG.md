# Changelog

All notable changes to **ModelFit** will be documented in this file.

## [1.0.0] - 2026-12-28

### Added
- **Zero-Token Pre-Invocation Advisor (`hooks.json` + `scripts/modelfit_engine.py`)**:
  - Runs locally in `<5ms` using Python 3.9+ standard library only (zero external packages, zero network calls).
  - Renders non-blocking inline banners via Antigravity's `metadata.user_markdown` (`systemMessage: ""`) so **0 extra tokens** are sent to the host LLM.
- **General Multi-Domain Intelligence (Beyond Coding)**:
  - Evaluates prompts across **Writing & Communication**, **Research, Strategy & Business**, **Math, Science & Data**, **General & Everyday**, and **Software & Technical** work.
  - Domain-specialty tie-breaking picks the best-fit model in your dropdown for the specific type of prompt.
- **Quiet-by-Default Restraint**:
  - Stays silent on everyday balanced prompts, `Auto` / `Orchestrator` modes, short confirmations, and mid-turn tool calls (`invocationNum > 0`).
  - Built-in per-conversation nudge budget (max 2 nudges per chat) and automatic 7-day snooze after a nudge type is ignored 3 times.
- **Out-of-the-Box Dropdown Preset + Custom / BYOK LLM Support**:
  - Ships with `antigravity-default` ready on Day 1, interactive install-time setup (`./install.sh`), and support for custom/BYOK models (`ModelName:1|2|3`).
- **Slash Commands**:
  - `/modelfit-check` — Find the #1 best model in your dropdown for any prompt with an interactive visual fit card.
  - `/modelfit-setup` — Customize your available dropdown models or add custom/BYOK LLMs.
  - `/modelfit-mode` — Configure nudge mode, direction, and sensitivity.
