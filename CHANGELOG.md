# Changelog

All notable changes to **ModelFit for VS Code** will be documented in this file.

## [1.0.0] - 2026-12-31

### Added
- **Live VS Code Dropdown Discovery (`src/extension.js`):**
  - Lazily reads the user's real dropdown models via `vscode.lm.selectChatModels()` on user interaction (zero startup consent dialogs) and auto-syncs changes via `onDidChangeChatModels`.
  - Supports custom / BYOK model tier overrides via `modelfit.customModels` (`:1` Fast, `:2` Balanced, `:3` Deep Reasoning).
- **Passive Copilot Chat Nudges (`src/hookRunner.js` — Solution A):**
  - 1-click global registration via VS Code's `chat.hookFilesLocations` user setting (no `.github/hooks/` clutter in project repos).
  - Fail-open `<5ms` `UserPromptSubmit` hook delivering friendly 1-line inline `systemMessage` tips at **0 extra LLM tokens** without replacing Copilot Agent mode.
  - Automatic detection of organization-managed VS Code environments where `chat.useHooks` is locked off, keeping `Cmd+Alt+M`, Status Bar, `#modelfit`, and `@modelfit /check` seamless.
- **Instant Turn-1 Pre-Flight Advisor (Solution B):**
  - `Cmd+Alt+M` (`Ctrl+Alt+M`) Quick Check, quiet `🎯 ModelFit` Status Bar pill, native theme-aware Fit Card Webview, `#modelfit` Language Model Tool, and strictly read-only, non-sticky `@modelfit` advisor (`/check`, `/setup`, `/mode`, `/doctor`).
- **General Multi-Domain Scoring (`src/modelfitCore.js` + shared `models.json`):**
  - Evaluates prompts across **Writing & Communication**, **Research, Strategy & Business**, **Math, Science & Data**, **General & Everyday**, and **Software & Technical** domains with quiet-by-default restraint (max 2 nudges/chat, 3-ignore → 7-day snooze).
- **Zero-Dependency Packaging (`scripts/build_vsix.py`):**
  - Packages `modelfit-1.0.0.vsix` cleanly with zero runtime `npm` packages and graceful degradation for Open VSX editors.
