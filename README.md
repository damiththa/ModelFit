<div align="center">
  <img src="assets/logo.svg" alt="ModelFit Logo" width="108" height="108" />
  <h1>🎯 ModelFit</h1>
  <p><strong>Pick the right AI model for every prompt — across writing, research, math, everyday questions, and coding.</strong></p>
  <p><em>Quiet by default &middot; Runs locally in <code>&lt;5ms</code> &middot; Costs <strong>$0</strong> and <strong>0 extra LLM tokens</strong>.</em></p>
</div>

---

## 👋 Why ModelFit Exists

Today's AI dropdowns give you everything from fast, lightweight models (**Gemini Hydrogen**, **Flash**, **Haiku**, **Mini**) to balanced all-rounders (**Gemini Carbon**, **Sonnet**, **GPT-4o**) and heavy deep-thinking models (**Gemini Neon**, **Claude Opus**, **o3**, **DeepSeek R1**, **Orchestrator**).

It's easy to leave the wrong model selected without noticing:
- **Using a sledgehammer on a thumbtack:** You used a heavy reasoning model earlier, forgot to switch back, and now you're burning slow frontier quota just to **fix grammar in an email**, **translate a sentence**, or **draft a commit message**.
- **Underpowering a hard problem:** You're on a fast lightweight model while trying to **evaluate business strategy trade-offs**, **review legal contract risks**, **prove a math theorem**, or **untangle a repeated error loop**.

**ModelFit** quietly checks your prompt against **only the models available in your dropdown**. Most of the time it stays completely out of your way—and when another model is clearly a better choice, it gives you a friendly one-line nudge.

---

## ✨ What a Nudge Looks Like (Across Different Areas)

ModelFit works for **any topic**—not just programming:

| Area | Example Prompt | Active Model | What You See |
| :--- | :--- | :--- | :--- |
| **Writing & Email** | *"Write a quick reply thanking Sarah for sending the meeting notes"* | Gemini Neon (High) | `🎯 ModelFit · Seems like you're drafting a quick message — Gemini Hydrogen (Medium) is lighter and faster for that.` |
| **Strategy & Business** | *"Build a decision framework evaluating strategic trade-offs and unit economics for entering the EU market"* | Gemini Hydrogen (Low) | `🎯 ModelFit · Seems like you're evaluating strategy and trade-offs — Gemini Neon (Medium) is a stronger fit for that.` |
| **Math & Science** | *"Prove by induction that the sum of the first n odd integers equals n^2"* | Gemini Hydrogen (Low) | `🎯 ModelFit · Seems like you're working through a math or logic proof — Gemini Neon (Medium) is a stronger fit for that.` |
| **Legal & Policy** | *"Review this indemnification contract clause for liability exposure and regulatory compliance risks"* | Gemini Hydrogen (Low) | `🎯 ModelFit · Seems like you're reviewing legal or policy nuances — Claude Opus (Medium) / Gemini Neon (Medium) is a stronger fit for that.` |
| **Everyday Lookups** | *"Convert 75 miles to kilometers"* | Claude Opus (Medium) | `🎯 ModelFit · Seems like you're doing a quick unit conversion — Gemini Hydrogen (Medium) is lighter and faster for that.` |
| **Coding & Systems** | *"Write a git commit message for fixing a typo in README.md"* | Gemini Neon (High) | `🎯 ModelFit · Seems like you're drafting a commit message — Gemini Hydrogen (Medium) is lighter and faster for that.` |
| **Normal Everyday Work** | *"Draft a blog post on remote teamwork"*, *"Compare Notion vs Linear"*, *"Build a webhook handler"* | *Any reasonable model* | **Nothing at all** *(quiet by default)* |

> **Want to ask directly before sending a big prompt?** Run **`/modelfit-check <your prompt>`** anytime to see the **#1 best pick in your dropdown** for that exact topic and depth.

---

## 🤫 Quiet by Default (Never Nags You)

ModelFit is built to feel like a helpful nudge, never a lecture:
- **Stays silent on everyday prompts:** Normal writing, brainstorming, research, and coding run with zero interruption.
- **Per-chat limit:** Shows at most **2 nudges per conversation**. Once nudged, it stays quiet unless you switch models (plus one rescue if you get stuck on repeated errors).
- **Learns your habits:** Ignore the same kind of nudge **3 times** and ModelFit automatically snoozes it for **7 days**.
- **Respects dynamic routers:** Stays completely silent when **`Auto`** or **`Orchestrator`** is selected.
- **Protects prompt caches:** Quota-saver nudges only appear on the **first message** of a new chat, so you aren't pushed to switch models mid-conversation.

---

## 🔒 Zero Cost, Zero Extra Tokens &amp; 100% Private

```mermaid
flowchart LR
    A["👤 Your Prompt +\nSelected Model"] --> B["⚡ Local ModelFit Check (<5ms)\n100% On-Device Python · No Internet"]
    B -->|"Already a Good Fit"| C["🟢 Silent Pass-Through"]
    B -->|"Clear Better Choice"| D["🎯 Friendly 1-Line UI Tip\n(0 Tokens Sent to AI)"]
    C --> E["🧠 Your Chosen AI Responds Normally"]
    D --> E
```

- **No extra AI calls or API keys:** Runs 100% locally on your computer in under `5ms` using standard Python.
- **Zero tokens used:** Uses Antigravity's `metadata.user_markdown` banner (`systemMessage: ""`), meaning **you see the tip, while the AI receives 0 extra tokens**.
- **Complete privacy:** Zero network code, zero telemetry—your prompts never leave your machine.

---

## 🚀 Quick Install (Google Antigravity)

**Requirement:** **Python 3.9 or newer** (pre-installed on macOS/Linux; compatible through Python 3.14+). **Zero `pip` packages or Node.js required.**

```bash
git clone https://github.com/damiththa/ModelFit.git
cd ModelFit

# Install globally — press Enter to use the Default Antigravity Dropdown,
# or pick an option to add your own custom / BYOK models right away:
./install.sh
```

Other handy install options:
```bash
./install.sh --defaults                 # Non-interactive install with default dropdown
./install.sh --setup                    # Re-run the dropdown & BYOK setup wizard anytime
./install.sh --workspace /path/to/repo  # Install for a specific project/team repo
./install.sh --check                    # Verify Python 3.9+ requirements only
```

---

## 🗂️ Works With Your Dropdown &amp; Custom / BYOK Models

Out of the box, ModelFit starts with the **Default Antigravity Dropdown** (`Gemini Hydrogen`, `Gemini Helium`, `Gemini Carbon`, `Gemini Neon`, `Orchestrator`) and automatically learns new models you use.

Bringing your own models?
- **Recognized automatically:** `Claude Haiku / Sonnet / Opus`, `GPT-4o / Mini / o1 / o3 / o4`, `Gemini Flash-Lite / Flash / Pro`, `DeepSeek V3 / R1`, `Qwen / QwQ`, `Mistral / Codestral`, `Llama`, and `Grok`.
- **Any custom, local Ollama, or company LLM:** Tag its tier (`:1` Fast/Light, `:2` Balanced, `:3` Deep Reasoning) during `./install.sh`, via `/modelfit-setup`, or from the terminal:
  ```bash
  python3 ~/.gemini/config/plugins/modelfit/scripts/modelfit_engine.py \
    --add-custom-model "Company-Writer:2, Local-Fast-7B:1, Deep-Analyst:3"
  ```

---

## 💬 Slash Commands Inside Antigravity

| Command | What It Does |
| :--- | :--- |
| **`/modelfit-check [prompt]`** | Shows which model in your dropdown is the **#1 best pick** for a prompt (with an optional visual fit card). |
| **`/modelfit-setup`** | Choose your dropdown preset (Default, Free/Starter, Exact Checklist) or add custom / BYOK models. |
| **`/modelfit-mode`** | Switch mode (`nudge` / `off`), choose direction (`both`, `upgrade`, `downgrade`), or adjust sensitivity (`conservative`, `balanced`, `strict`). |

---

## 🛠️ Terminal Commands (Optional)

```bash
# Check installation & Marketplace manifest health
python3 scripts/modelfit_engine.py --doctor

# View active settings, custom BYOK models, and active dropdown pool
python3 scripts/modelfit_engine.py --status

# Test how any prompt scores against a model
python3 scripts/modelfit_engine.py \
  --analyze "Evaluate strategic trade-offs and unit economics for a B2B subscription launch" \
  --model "Gemini Hydrogen (Low)"

# Reset any 7-day snoozed nudges
python3 scripts/modelfit_engine.py --reset-snoozes

# Run the automated test suite
python3 -m unittest discover -s tests -v
```

---

## 🌿 Repository Branches

| Branch | Platform | Status |
| :--- | :--- | :--- |
| **`main`** | Primary release branch &amp; documentation | ✅ Active (`v1.0.0`) |
| **`antigravity-extension`** | Google Antigravity native plugin | ✅ Ready for Antigravity Marketplace (`v1.0.0`) |
| **`vscode-extension`** | VS Code extension (`vscode.lm` live dropdown sync + `@modelfit`) | 🚧 Phase 2 |

---

## 📄 License
[MIT](LICENSE)
