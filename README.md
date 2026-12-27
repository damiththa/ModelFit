<div align="center">
  <img src="assets/logo.svg" alt="ModelFit Logo" width="110" height="110" />
  <h1>🎯 ModelFit</h1>
  <p><strong>Zero-Cost LLM Fit &amp; Quota Advisor for Google Antigravity (&amp; VS Code)</strong></p>
  <p><em>Right-size your active model for every prompt — in <code>&lt;5ms</code> and <code>0</code> extra LLM tokens.</em></p>
</div>

---

## ⚡ What Is ModelFit?

Modern AI IDEs expose a dropdown full of models and thinking effort levels—from fast, low-cost executors (**Gemini Hydrogen**) to balanced daily drivers (**Gemini Carbon**) and heavy frontier reasoners (**Gemini Neon**, **Orchestrator**, **Claude Opus**, **o-series**).

Developers routinely run into two costly friction points:
1. **Frontier Overkill:** Leaving a heavy reasoning model selected from an earlier design session and burning quota + latency on *"write a commit message"* or *"fix this typo"*.
2. **Underpowered Loops:** Leaving a lightweight model selected while tackling a multi-file concurrency bug or hitting 2+ consecutive test failures.

**ModelFit** runs locally in **`<5ms`** via Antigravity's `PreInvocation` hook, compares your prompt + recent session trajectory (`transcript.jsonl`) against **only the models available in your dropdown**, and renders a **gentle, non-blocking inline UI tip** when another model is a clearly better fit.

---

## 🧠 Architecture, Zero-Token Rendering &amp; Privacy

```mermaid
flowchart TB
    subgraph LOCAL["🔒 100% Local On-Device Boundary (Zero Network Calls · Zero LLM Cost)"]
        U["👤 User Prompt + Active modelName"] --> H["⚡ PreInvocation Hook (invocationNum == 0)\nscripts/modelfit_engine.py (<5ms)\nPython 3.9+ Stdlib Only"]
        T[("📜 Local transcript.jsonl\n• Failure-spiral check\n• Auto-learned dropdown models")] --> H
        M[("🗂️ models.json + config.json\nUser's Available Dropdown Pool")] --> H
        H --> D{"Clear Tier Mismatch\nor Failure Spiral?"}
        D -->|"Good Fit / Cooldown /\nAuto or Orchestrator"| P["🟢 Silent Pass-Through ({})"]
        D -->|"Step-Up or Quota-Saver"| N["💡 Zero-Token UI Banner\nsystemMessage: ''\nmetadata.user_markdown: '💡 ModelFit Tip...'"]
    end

    subgraph HOST["🧠 Host IDE Turn (Uninterrupted)"]
        LLM["Selected Host LLM Runs Immediately\n(Receives 0 Extra Tokens from ModelFit)"]
    end

    P --> LLM
    N --> LLM
```

### Why It Costs Literally \$0 and Zero Context Window
- **Deterministic Local Python:** No secondary classifier LLM call and zero external API keys.
- **Zero Context Pollution:** In Google Antigravity, `PreInvocation` supports `{"systemMessage": {"systemMessage": "", "metadata": {"user_markdown": "..."}}}` — Antigravity renders the Markdown banner inline to you while passing `""` (**0 tokens**) to the model.
- **Cache-Friendly Debouncing:** Skips mid-turn tool calls (`invocationNum > 0`), short confirmations (*"yes"*, *"proceed"*, *"lgtm"*), `Auto` / `Orchestrator` modes, and mid-conversation step-downs that would invalidate prompt caches.

---

## 💻 System Requirements

| Target Platform | Branch | Runtime Required | Third-Party Packages |
| :--- | :--- | :--- | :--- |
| **Google Antigravity** *(v1 — Active)* | `main` / `antigravity-extension` | **Python 3.9+** (compatible through **Python 3.14+**) | **None** (Python standard library only) |
| **VS Code Extension** *(Phase 2)* | `vscode-extension` | **Node.js 18+** &amp; **npm** *(build time)* + **Python 3.9+** *(shared core)* | Bundled via `esbuild` for `.vsix` packaging |

---

## 🚀 Installation (Google Antigravity)

```bash
git clone https://github.com/damiththa/ModelFit.git
cd ModelFit

# Verify Python 3.9+ and stdlib pre-flight checks
./install.sh --check

# Install globally to ~/.gemini/config/plugins/modelfit
./install.sh

# Or install into a specific project workspace (.agents/plugins/modelfit)
./install.sh --workspace /path/to/your/repo
```

---

## 📋 Slash Commands

| Slash Command | Purpose |
| :--- | :--- |
| **`/modelfit-check [prompt]`** | Dry-run any prompt (or audit the active conversation) against your available dropdown models with a visual fit breakdown. |
| **`/modelfit-setup`** | Lock in the exact models visible in your dropdown (or choose a plan preset) and inspect passively auto-learned models. |
| **`/modelfit-mode`** | Toggle `nudge` / `off`, choose nudge direction (`both`, `upgrade`, `downgrade`), or adjust `sensitivity` (`conservative`, `balanced`, `strict`). |

---

## ⚙️ CLI Reference

```bash
# Run bundle & environment health doctor
python3 scripts/modelfit_engine.py --doctor

# View current config, auto-learned models, and effective dropdown pool
python3 scripts/modelfit_engine.py --status

# Analyze a prompt against a specific active model
python3 scripts/modelfit_engine.py --analyze "Design a lock-free work-stealing queue across 4 worker threads" --model "Gemini Hydrogen (Low)"

# Lock in your exact dropdown models
python3 scripts/modelfit_engine.py --set-models "Gemini Hydrogen (Low), Gemini Carbon (High), Gemini Neon (High), Orchestrator (Neon)"

# Run unit tests
python3 -m unittest discover -s tests -v
```

---

## 🌿 Multi-Platform Branch Structure

| Branch | Purpose | Status |
| :--- | :--- | :--- |
| **`main`** | Primary release branch &amp; cross-platform documentation | ✅ Active |
| **`antigravity-extension`** | Google Antigravity native plugin (`plugin.json`, `hooks.json`, `skills/`, `rules/`) | ✅ v1 Ready |
| **`vscode-extension`** | VS Code extension (`vscode.lm.selectChatModels()` live dropdown sync + `@modelfit`) | 🚧 Phase 2 |

---

## 📄 License
MIT
