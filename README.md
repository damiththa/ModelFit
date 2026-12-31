<div align="center">
  <img src="https://raw.githubusercontent.com/damiththa/ModelFit/vscode-extension/assets/logo.png" alt="ModelFit Logo" width="108" height="108" />
  <h1>🎯 ModelFit for VS Code</h1>
  <p><strong>Pick the right AI model in your VS Code dropdown for every prompt — across writing, research, strategy, math, everyday questions, and coding.</strong></p>
  <p><em>Quiet sidekick &middot; Never hijacks Copilot Agent mode &middot; Runs locally in <code>&lt;5ms</code> &middot; Costs <strong>$0</strong> and <strong>0 extra LLM tokens</strong>.</em></p>
</div>

---

## 👋 Why ModelFit?

VS Code's model picker gives you fast lightweight models (**GPT-4o mini**, **Claude Haiku**, **Gemini Flash**), balanced daily drivers (**Claude Sonnet**, **GPT-4o**, **Gemini Pro**), and heavy deep-thinking models (**Claude Opus**, **o3**, **DeepSeek R1**, **Gemini Neon**).

It's easy to leave the wrong model selected:
- **Overpaying quota & speed** when you leave a frontier reasoning model on for a quick email reply, grammar fix, unit conversion, or commit message.
- **Getting stuck on hard problems** when you leave a lightweight model selected for math proofs, legal/policy review, strategic trade-offs, or debugging loops.

**ModelFit** reads your **live VS Code dropdown automatically** (`vscode.lm.selectChatModels()`), stays **completely silent** on everyday prompts, and gently nudges only when another model in your picker is clearly better.

---

## 🚀 Quick Install

- **VS Code Marketplace (Recommended):** Search for **`ModelFit`** in the Extensions view (`Cmd+Shift+X` / `Ctrl+Shift+X`), open the [Visual Studio Marketplace listing](https://marketplace.visualstudio.com/items?itemName=MDMS.modelfit), or run in Quick Open (`Cmd+P` / `Ctrl+P`):
  ```text
  ext install MDMS.modelfit
  ```
- **Offline / Sideload (`.vsix`):** Download [`modelfit-1.0.0.vsix`](https://github.com/damiththa/ModelFit/raw/vscode-extension/modelfit-1.0.0.vsix) and run:
  ```bash
  code --install-extension modelfit-1.0.0.vsix
  ```
  *(Or in VS Code: **Extensions** → **`⋯`** menu → **Install from VSIX...**)*

> **Requirements:** VS Code `1.95+`. Zero external packages, API keys, or runtime dependencies required.

---

## 🧠 How It Works (Combined Passive Hook + Instant Turn-1 Check)

<p align="center">
  <a href="https://github.com/damiththa/ModelFit">
    <img src="https://raw.githubusercontent.com/damiththa/ModelFit/vscode-extension/assets/how-it-works-diagram.png" alt="ModelFit for VS Code Architecture" width="800" />
  </a>
</p>

1. **Passive Nudges Inside Normal Copilot Chat *(1-Click Global Setup)*:**
   - Run **`ModelFit: Enable Passive Copilot Chat Nudges`** (or click **Enable Passive Nudges** on install).
   - ModelFit registers a global `UserPromptSubmit` hook in your VS Code User Settings (`chat.hookFilesLocations`)—**never touching `.github/hooks/` in your repositories**.
   - You keep typing normally in full Copilot Agent mode. When a clear mismatch is detected, ModelFit displays a friendly 1-line inline banner at **0 extra tokens**:
     > `🎯 ModelFit · Seems like you're drafting a commit message — GPT-4o mini is lighter and faster for that.`
     > `🎯 ModelFit · Seems like you're working through a math or logic proof — o3 is a stronger fit for that.`
2. **Instant Turn-1 Pre-Flight Check *(Works Anywhere, Even Without Hooks)*:**
   - Press **`Cmd+Alt+M`** (`Ctrl+Alt+M` on Windows/Linux), click **`🎯 ModelFit`** in the Status Bar, reference **`#modelfit`**, or ask **`@modelfit /check <prompt>`**.
   - Shows the **#1 Best Pick in your live dropdown** inside a native theme-aware Fit Card—at **0 tokens** and without ever replacing Copilot.

---

## ✨ Works Across All Areas (Not Just Coding)

| Area | Example Prompt | Active Model | ModelFit Behavior |
| :--- | :--- | :--- | :--- |
| **Writing & Email** | *"Write a quick reply thanking Sarah for sending the meeting notes"* | Claude Opus | Gently nudges to a lighter Tier 1 model in your dropdown |
| **Strategy & Business** | *"Build a decision framework evaluating strategic trade-offs and unit economics"* | GPT-4o mini | Gently nudges to a Tier 3 reasoning model in your dropdown |
| **Math & Science** | *"Prove by induction that the sum of the first n odd integers equals n^2"* | GPT-4o mini | Gently nudges to `o3` / `Gemini Neon` / `DeepSeek R1` |
| **Legal & Policy** | *"Review this indemnification contract clause for liability exposure"* | Claude Haiku | Gently nudges to `Claude Opus` / Tier 3 model |
| **Everyday Lookups** | *"Convert 75 miles to kilometers"* | Claude Opus | Gently nudges to a fast Tier 1 model |
| **Coding & Systems** | *"Write a git commit message for fixing a typo in README.md"* | Claude Opus | Gently nudges to a fast Tier 1 model |
| **Everyday Work** | *"Draft a blog post"*, *"Compare Notion vs Linear"*, *"Refactor to DI"* | *Any reasonable model* | **Completely silent** *(quiet by default)* |

---

## 🤫 Quiet by Default &amp; 100% Private

- **Never nags:** Silent on normal everyday work, `Auto` mode, slash commands, and short replies (*"yes"*, *"looks good"*, *"proceed"*).
- **Per-chat budget:** At most **2 nudges per chat** (plus one rescue if repeated errors occur).
- **Learns your habits:** Ignore the same nudge type **3 times** and ModelFit automatically snoozes it for **7 days** (reset anytime via `ModelFit: Reset Learned 7-Day Nudge Snoozes`).
- **Zero network calls & zero external dependencies:** Runs 100% locally in `<5ms`—no API keys, no telemetry, no prompts ever leave your machine.
- **Enterprise / Managed VS Code friendly:** If your organization locks `chat.useHooks` to disabled, ModelFit detects it automatically and stays cleanly out of the way while `Cmd+Alt+M`, the Status Bar, `#modelfit`, and `@modelfit /check` keep working 100% locally.
- **Compatible across editors:** Gracefully degrades on Open VSX / VS Code forks (Cursor, Windsurf, Antigravity IDE) even when `vscode.lm` or Copilot Chat hooks aren't present.

---

## ⌨️ Commands &amp; Shortcuts

| Command / Shortcut | What It Does |
| :--- | :--- |
| **`Cmd+Alt+M`** / **`Ctrl+Alt+M`** | **Check Best Model for Prompt** — instant 0-token Fit Card against your live dropdown |
| **`Cmd+Alt+Shift+M`** | **Open Dropdown Fit Card** side panel |
| **`@modelfit /check <prompt>`** | Read-only advisor inside VS Code Chat (never hijacks Copilot Agent mode) |
| **`#modelfit`** | Language Model Tool returning the best dropdown pick as structured JSON |
| **`ModelFit: Enable Passive Copilot Chat Nudges`** | 1-click global `UserPromptSubmit` hook setup via `chat.hookFilesLocations` |
| **`ModelFit: Add Custom / BYOK Models...`** | Register local Ollama or custom models with `:1` (Fast), `:2` (Balanced), `:3` (Deep) |
| **`ModelFit: Run Health Check (--doctor)`** | Inspect live dropdown count, passive hook status, and active settings |

---

## ⚙️ Settings

Configure in VS Code Settings (`Settings → Extensions → ModelFit`):
- `modelfit.mode`: `"nudge"` *(default)* or `"off"`
- `modelfit.directions`: `"both"` *(default)*, `"upgrade"`, or `"downgrade"`
- `modelfit.sensitivity`: `"balanced"` *(default, quiet)*, `"conservative"`, or `"strict"`
- `modelfit.maxNudgesPerConversation`: `2` *(default)*
- `modelfit.snoozeAfterIgnored`: `3` *(default)* · `modelfit.snoozeDays`: `7` *(default)*
- `modelfit.customModels`: e.g. `{ "DeepSeek-R1": { "tier": 3 }, "Local-Ollama-7B": { "tier": 1 } }`

---

## 🌿 Multi-Platform Repository &amp; Development

- **`main` / `antigravity-extension`:** Google Antigravity native plugin (`v1.0.0`)
- **`vscode-extension`:** VS Code / Open VSX extension (`v1.0.0`, publisher `MDMS`)

### Package &amp; Test Locally (`vscode-extension`)
```bash
# Run JS + shared multi-domain parity tests & Python engine tests
node tests/modelfitCore.test.js
python3 -m unittest discover -s tests -v

# Package a validated Marketplace .vsix (zero npm dependencies required)
./install.sh --package-vscode
# or: python3 scripts/build_vsix.py
```

## 📄 License
MIT
