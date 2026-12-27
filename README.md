<div align="center">
  <img src="assets/logo.svg" alt="ModelFit Logo" width="110" height="110" />
  <h1>🎯 ModelFit</h1>
  <p><strong>Zero-Cost LLM Fit &amp; Quota Advisor for Google Antigravity (&amp; VS Code)</strong></p>
  <p><em>Right-size your active model for every prompt — in <code>&lt;5ms</code> and <code>0</code> extra LLM tokens.</em></p>
</div>

---

## ⚡ What Is ModelFit?

Modern AI IDEs expose a dropdown full of native and Bring-Your-Own-Key (BYOK) models—from fast, low-cost executors (**Gemini Hydrogen**, **Haiku**, **Flash**, **Mini**, local **7B/8B** models) to balanced daily drivers (**Gemini Carbon**, **Sonnet**, **Codestral**, **DeepSeek V3**) and heavy frontier reasoners (**Gemini Neon**, **Orchestrator**, **Claude Opus**, **o3**, **DeepSeek R1**).

Developers routinely run into two costly friction points:
1. **Frontier Overkill:** Leaving a heavy reasoning model selected from an earlier design session and burning quota + latency on *"write a commit message"* or *"fix this typo"*.
2. **Underpowered Loops:** Leaving a lightweight model selected while tackling a multi-file concurrency bug or hitting 2+ consecutive test failures.

**ModelFit** runs locally in **`<5ms`** via Antigravity's `PreInvocation` hook, compares your prompt + recent session trajectory (`transcript.jsonl`) against **your active dropdown pool (including custom/BYOK LLMs)**, and renders a **gentle, non-blocking inline UI tip** when another model is a clearly better fit.

---

## 🧠 Architecture, Zero-Token Rendering &amp; Privacy

```mermaid
flowchart TB
    subgraph LOCAL["🔒 100% Local On-Device Boundary (Zero Network Calls · Zero LLM Cost)"]
        U["👤 User Prompt + Active modelName"] --> H["⚡ PreInvocation Hook (invocationNum == 0)\nscripts/modelfit_engine.py (<5ms)\nPython 3.9+ Stdlib Only"]
        T[("📜 Local transcript.jsonl\n• Failure-spiral check\n• Auto-learned dropdown models")] --> H
        M[("🗂️ models.json + config.json\nDefault Dropdown + User BYOK LLMs")] --> H
        H --> D{"Clear Tier Mismatch\nor Failure Spiral?"}
        D -->|"Good Fit / Cooldown /\nAuto or Orchestrator"| P["🟢 Silent Pass-Through ({})"]
        D -->|"Clear Mismatch Only"| N["🎯 Zero-Token UI Banner\nsystemMessage: ''\nmetadata.user_markdown: '🎯 ModelFit · ...'"]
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
- **Out-of-the-Box Default + BYOK Ready:** Starts immediately with the **Default Antigravity Dropdown** (`antigravity-default`), lets users add custom/BYOK models during `./install.sh` (or anytime via `/modelfit-setup`), and passively learns new models observed in sessions.
- **Cache-Friendly Debouncing:** Skips mid-turn tool calls (`invocationNum > 0`), short confirmations (*"yes"*, *"proceed"*, *"lgtm"*), `Auto` / `Orchestrator` modes, and mid-conversation step-downs that would invalidate prompt caches.

---

## 🤫 Quiet by Default — Only Speaks Up When It Clearly Matters

ModelFit is a nudge, not a nag. On everyday coding it stays completely silent, whatever model you pick.

| Situation | What You See |
| :--- | :--- |
| Frontier model on the **first message** of a chat that's clearly lightweight (commit message, typo, format, docstring, quick lookup) | `🎯 ModelFit · Seems like you're drafting a commit message — Gemini Hydrogen (Medium) is lighter and faster for that.` |
| Lightweight model on a clearly **deep-reasoning** prompt (architecture, concurrency, security, migrations) | `🎯 ModelFit · Seems like you're designing architecture — Gemini Neon (Medium) is a stronger fit for that.` |
| Lighter model **stuck on repeated errors** | `🎯 ModelFit · Seems like you're hitting the same error again — Gemini Neon (Medium) might help break through.` |
| Everyday coding, good fit, `Auto` / `Orchestrator`, confirmations (*"yes"*, *"lgtm"*), slash commands | *Nothing* |

**Built-in restraint:**
- **Per-chat budget:** at most 2 nudges per conversation; after a nudge it stays quiet unless you switch models (one debugging-loop rescue allowed).
- **Learns from you:** if you ignore the same kind of nudge 3 times (e.g. *"Neon → lighter model"*), it snoozes that nudge for 7 days. Reset with `--reset-snoozes`.
- **Cache-friendly:** quota-saver nudges only appear on the first message of a chat, so it never pushes a mid-thread model switch.

---

## 💻 System Requirements

| Target Platform | Branch | Runtime Required | Third-Party Packages |
| :--- | :--- | :--- | :--- |
| **Google Antigravity** *(v1 — Active)* | `main` / `antigravity-extension` | **Python 3.9+** (compatible through **Python 3.14+**) | **None** (Python standard library only) |
| **VS Code Extension** *(Phase 2)* | `vscode-extension` | **Node.js 18+** &amp; **npm** *(build time)* + **Python 3.9+** *(shared core)* | Bundled via `esbuild` for `.vsix` packaging |

---

## 🚀 Installation &amp; Install-Time Dropdown / BYOK Setup

```bash
git clone https://github.com/damiththa/ModelFit.git
cd ModelFit

# Interactive install: press Enter for the Default Antigravity Dropdown,
# or pick an option to add your own Custom / BYOK LLMs right away
./install.sh

# Non-interactive install (CI / scripts — uses Default Antigravity Dropdown automatically)
./install.sh --defaults

# Re-run the interactive Dropdown & BYOK setup wizard anytime
./install.sh --setup

# Or install into a specific project workspace (.agents/plugins/modelfit)
./install.sh --workspace /path/to/your/repo
```

### Bringing Your Own Custom / BYOK LLMs
ModelFit recognizes **Antigravity** (`Hydrogen`, `Helium`, `Carbon`, `Neon`, `Orchestrator`), **Anthropic** (`Haiku`, `Sonnet`, `Opus`), **OpenAI** (`GPT-4o`, `Mini`, `o1/o3/o4`), **Google** (`Flash-Lite`, `Flash`, `Pro`), **DeepSeek** (`V3`, `R1`), **Qwen** (`Coder`, `QwQ`), **Mistral/Codestral**, **Llama**, and **Grok** out of the box.

For **any custom, fine-tuned, local Ollama, or enterprise LLM**, simply tag its tier (`:1` Fast/Light, `:2` Balanced, `:3` Deep Reasoning) during `./install.sh`, `/modelfit-setup`, or via CLI:
```bash
python3 scripts/modelfit_engine.py --add-custom-model "Acme-Internal-Reasoner:3, Local-Ollama-Fast:1"
```

---

## 📋 Slash Commands

| Slash Command | Purpose |
| :--- | :--- |
| **`/modelfit-check [prompt]`** | Dry-run any prompt (or audit the active conversation) against your available dropdown models with a visual fit breakdown. |
| **`/modelfit-setup`** | Switch presets, customize your exact dropdown checklist, or add custom / BYOK LLMs. |
| **`/modelfit-mode`** | Toggle `nudge` / `off`, choose nudge direction (`both`, `upgrade`, `downgrade`), or adjust `sensitivity` (`conservative`, `balanced`, `strict`). |

---

## ⚙️ CLI Reference

```bash
# Run bundle & environment health doctor
python3 scripts/modelfit_engine.py --doctor

# View current config, custom BYOK models, and effective dropdown pool
python3 scripts/modelfit_engine.py --status

# Add custom / BYOK models on top of the default Antigravity dropdown
python3 scripts/modelfit_engine.py --add-custom-model "Claude Opus:3, DeepSeek-R1:3, Local-Qwen-7B:1"

# Or lock in an exact custom dropdown list
python3 scripts/modelfit_engine.py --set-models "Gemini Hydrogen (Low), Gemini Carbon (High), Gemini Neon (High)"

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
