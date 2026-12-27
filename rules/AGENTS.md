# ModelFit — Zero-Cost LLM Fit Advisor Rules

ModelFit runs passively via its `PreInvocation` hook (`scripts/modelfit_engine.py`) before each new user turn (`invocationNum == 0`).

- **Zero-Token Inline Nudges**: Passive ModelFit tips are rendered directly to the user in the chat UI via `metadata.user_markdown` with `systemMessage: ""`. The host LLM receives zero injected tokens on passive turns and does **not** need to repeat, summarize, or comment on ModelFit tips unless the user explicitly asks about model selection.
- **Slash Commands**: When the user invokes `/modelfit-check`, `/modelfit-setup`, or `/modelfit-mode`, read and follow the corresponding `SKILL.md` instructions in this plugin.
