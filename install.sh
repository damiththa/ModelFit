#!/usr/bin/env bash
set -euo pipefail

# 🎯 ModelFit — 1-Command Installer, Pre-Flight Checker & Dropdown/BYOK Setup
# Usage:
#   ./install.sh                           -> Checks requirements, installs globally, and offers optional dropdown/BYOK setup (Enter = default)
#   ./install.sh --defaults (-y / --yes)   -> Non-interactive install using the default Antigravity dropdown preset
#   ./install.sh --setup                   -> Re-run interactive dropdown & custom/BYOK LLM setup
#   ./install.sh --workspace /path/to/repo -> Installs to /path/to/repo/.agents/plugins/modelfit
#   ./install.sh --check                   -> Runs pre-flight requirement check only (Python 3.9+)
#   ./install.sh --check-vscode            -> Runs pre-flight requirement check for Phase 2 VS Code extension (Node 18+, npm, Python 3.9+)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${HOME}/.gemini/config/plugins/modelfit"
MODE="install"
USE_DEFAULTS=0
FORCE_SETUP=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)
      MODE="check-only"
      shift
      ;;
    --check-vscode)
      MODE="check-vscode"
      shift
      ;;
    --workspace)
      if [[ -z "${2:-}" ]]; then
        echo "❌ Error: --workspace requires a target repository path."
        exit 1
      fi
      TARGET_DIR="$2/.agents/plugins/modelfit"
      shift 2
      ;;
    --defaults|-y|--yes)
      USE_DEFAULTS=1
      shift
      ;;
    --setup)
      FORCE_SETUP=1
      shift
      ;;
    *)
      echo "❌ Unknown flag: $1"
      echo "   Supported flags: --defaults (-y), --setup, --workspace <path>, --check, --check-vscode"
      exit 1
      ;;
  esac
done

echo "🎯 ModelFit — Pre-Flight System & Requirement Check"
echo "────────────────────────────────────────────────────────────"

MISSING_REQS=0

# 1. Check Python 3.9+ (compatible with Python 3.9 through 3.14+; stdlib only, zero pip packages)
if ! command -v python3 >/dev/null 2>&1; then
  echo "❌ MISSING REQUIREMENT: 'python3' was not found in your PATH."
  echo "   ModelFit requires Python 3.9+ (standard library only, zero pip packages)."
  echo "   How to install Python 3:"
  echo "     • macOS:   xcode-select --install   OR   brew install python"
  echo "     • Ubuntu:  sudo apt update && sudo apt install -y python3"
  echo "     • Windows: winget install Python.Python.3.12"
  MISSING_REQS=1
else
  PY_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
  if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    echo "❌ OUTDATED REQUIREMENT: Python ${PY_VERSION} detected, but Python 3.9+ is required."
    echo "   Please upgrade Python 3 (e.g., 'brew upgrade python' on macOS)."
    MISSING_REQS=1
  else
    echo "✅ Python 3 requirement met: Python ${PY_VERSION} (>= 3.9, zero pip packages needed)"
  fi
fi

# 2. Check Python Standard Library Modules
if [[ "${MISSING_REQS}" -eq 0 ]]; then
  if ! python3 -c 'import argparse, collections, html, json, os, pathlib, re, sys, typing' >/dev/null 2>&1; then
    echo "❌ BROKEN PYTHON STDLIB: One or more standard library modules failed to import."
    MISSING_REQS=1
  else
    echo "✅ Python standard library modules verified"
  fi
fi

# 3. Check Git (Optional — used for cloning/updating & branch switching)
if command -v git >/dev/null 2>&1; then
  GIT_VER="$(git --version | awk '{print $3}')"
  echo "✅ Git detected: v${GIT_VER}"
else
  echo "⚠️  OPTIONAL: 'git' not found in PATH (only needed for cloning/updating the repo)."
fi

# 4. Check Node.js & npm (ONLY required if --check-vscode is passed for Phase 2 VS Code Extension dev)
if [[ "${MODE}" == "check-vscode" ]]; then
  echo "────────────────────────────────────────────────────────────"
  echo "🔍 Checking Phase 2 VS Code Extension Build Requirements (Node.js 18+ & npm)..."
  if ! command -v node >/dev/null 2>&1; then
    echo "❌ MISSING REQUIREMENT (VS Code Extension): 'node' was not found in your PATH."
    echo "   Building the Phase 2 VS Code extension requires Node.js 18+ and npm."
    echo "   Install via: brew install node   OR   https://nodejs.org/"
    MISSING_REQS=1
  else
    NODE_VER="$(node -v)"
    NODE_MAJOR="$(node -e 'console.log(process.versions.node.split(".")[0].replace(/^v/, ""))')"
    if [[ "${NODE_MAJOR}" -lt 18 ]]; then
      echo "❌ OUTDATED REQUIREMENT (VS Code Extension): Node ${NODE_VER} detected, but Node.js 18+ is required."
      MISSING_REQS=1
    else
      echo "✅ Node.js requirement met: ${NODE_VER} (>= v18)"
    fi
  fi

  if ! command -v npm >/dev/null 2>&1; then
    echo "❌ MISSING REQUIREMENT (VS Code Extension): 'npm' was not found in your PATH."
    MISSING_REQS=1
  else
    NPM_VER="$(npm -v)"
    echo "✅ npm requirement met: v${NPM_VER}"
  fi
else
  echo "ℹ️  Note: Node.js / npm is NOT required for the Google Antigravity plugin."
fi

echo "────────────────────────────────────────────────────────────"

if [[ "${MISSING_REQS}" -ne 0 ]]; then
  echo "🛑 Pre-flight check failed. Please install the missing requirement(s) listed above and re-run ./install.sh."
  exit 1
fi

if [[ "${MODE}" == "check-only" || "${MODE}" == "check-vscode" ]]; then
  echo "✅ All checked requirements are satisfied!"
  exit 0
fi

# 5. Install Plugin Bundle
HAD_EXISTING_CONFIG=0
if [[ -f "${TARGET_DIR}/config.json" ]]; then
  HAD_EXISTING_CONFIG=1
fi

echo "🎯 Installing ModelFit plugin to: ${TARGET_DIR}"
mkdir -p "${TARGET_DIR}"

cp -R "${SCRIPT_DIR}/plugin.json" "${TARGET_DIR}/"
cp -R "${SCRIPT_DIR}/hooks.json" "${TARGET_DIR}/"
cp -R "${SCRIPT_DIR}/models.json" "${TARGET_DIR}/"
cp -R "${SCRIPT_DIR}/README.md" "${TARGET_DIR}/"
if [[ -f "${SCRIPT_DIR}/LICENSE" ]]; then
  cp -R "${SCRIPT_DIR}/LICENSE" "${TARGET_DIR}/"
fi
if [[ -f "${SCRIPT_DIR}/CHANGELOG.md" ]]; then
  cp -R "${SCRIPT_DIR}/CHANGELOG.md" "${TARGET_DIR}/"
fi
cp -R "${SCRIPT_DIR}/assets" "${TARGET_DIR}/"
cp -R "${SCRIPT_DIR}/rules" "${TARGET_DIR}/"
cp -R "${SCRIPT_DIR}/scripts" "${TARGET_DIR}/"
cp -R "${SCRIPT_DIR}/skills" "${TARGET_DIR}/"

# Seed default config.json if not already present; otherwise backfill new default keys cleanly
if [[ "${HAD_EXISTING_CONFIG}" -eq 0 ]]; then
  cp "${SCRIPT_DIR}/config.json" "${TARGET_DIR}/config.json"
fi

chmod +x "${TARGET_DIR}/scripts/modelfit_engine.py"
ENGINE_PY="${TARGET_DIR}/scripts/modelfit_engine.py"

if [[ "${HAD_EXISTING_CONFIG}" -eq 1 ]]; then
  python3 -c 'import sys, pathlib; sys.path.insert(0, str(pathlib.Path(sys.argv[1]).parent)); import modelfit_engine as mf; mf.save_config({}, pathlib.Path(sys.argv[2]))' "${ENGINE_PY}" "${TARGET_DIR}/config.json" >/dev/null 2>&1 || true
fi

# 6. Optional Interactive Dropdown & BYOK Setup (only in an interactive TTY unless --defaults is passed)
run_interactive_setup() {
  echo "────────────────────────────────────────────────────────────"
  echo "🗂️  Dropdown & Custom / BYOK LLM Setup"
  echo "   Choose your starting model pool (press Enter for [1] Default):"
  echo "     [1] Default Antigravity Dropdown (Hydrogen, Helium, Carbon, Neon, Orchestrator)"
  echo "     [2] Default Antigravity Dropdown + Add My Own Custom / BYOK LLMs"
  echo "     [3] Antigravity Free / Starter Dropdown (Gemini Hydrogen variants only)"
  echo "     [4] Custom Dropdown List Only (enter exact models & BYOK LLMs)"
  echo "     [5] Pure Auto-Discovery (learn models passively as you use them)"
  printf "   Select [1-5] (default 1): "
  read -r SETUP_CHOICE
  SETUP_CHOICE="${SETUP_CHOICE:-1}"

  case "${SETUP_CHOICE}" in
    2)
      echo ""
      echo "   Enter your extra / BYOK LLMs (comma-separated)."
      echo "   Optional: append :1 (Fast/Light), :2 (Balanced), or :3 (Deep Reasoning) for custom models."
      echo "   Example: Claude Sonnet 4.5, DeepSeek-R1:3, My-Company-Coder:2"
      printf "   BYOK models: "
      read -r BYOK_INPUT
      if [[ -n "${BYOK_INPUT// }" ]]; then
        python3 "${ENGINE_PY}" --clear-models --set-preset antigravity-default --add-custom-model "${BYOK_INPUT}" >/dev/null
        echo "   ✅ Default Antigravity dropdown + custom BYOK models saved!"
      else
        python3 "${ENGINE_PY}" --clear-models --set-preset antigravity-default >/dev/null
        echo "   ✅ Default Antigravity dropdown configured."
      fi
      ;;
    3)
      python3 "${ENGINE_PY}" --clear-models --clear-custom-models --set-preset antigravity-free >/dev/null
      printf "   Do you also bring any custom / BYOK LLMs? (comma-separated, or Enter to skip): "
      read -r FREE_BYOK
      if [[ -n "${FREE_BYOK// }" ]]; then
        python3 "${ENGINE_PY}" --add-custom-model "${FREE_BYOK}" >/dev/null
        echo "   ✅ Antigravity Free dropdown + custom BYOK models saved!"
      else
        echo "   ✅ Antigravity Free dropdown configured."
      fi
      ;;
    4)
      echo ""
      echo "   Enter the exact models in your dropdown (comma-separated)."
      echo "   Optional: append :1 (Fast/Light), :2 (Balanced), or :3 (Deep Reasoning) for custom models."
      echo "   Example: Gemini Hydrogen (Low), Gemini Carbon (High), Claude Opus:3, Local-Qwen-7B:1"
      printf "   Dropdown models: "
      read -r EXACT_INPUT
      if [[ -n "${EXACT_INPUT// }" ]]; then
        python3 "${ENGINE_PY}" --clear-custom-models --set-models "${EXACT_INPUT}" >/dev/null
        echo "   ✅ Custom dropdown model list saved!"
      else
        echo "   ℹ️  No models entered; keeping Default Antigravity dropdown."
      fi
      ;;
    5)
      python3 "${ENGINE_PY}" --clear-models --set-preset auto >/dev/null
      echo "   ✅ Auto-discovery mode enabled."
      ;;
    *)
      python3 "${ENGINE_PY}" --clear-models --set-preset antigravity-default >/dev/null
      echo "   ✅ Default Antigravity dropdown configured."
      ;;
  esac
}

if [[ "${USE_DEFAULTS}" -eq 0 && -t 0 ]]; then
  if [[ "${FORCE_SETUP}" -eq 1 ]]; then
    run_interactive_setup
  elif [[ "${HAD_EXISTING_CONFIG}" -eq 1 ]]; then
    printf "ℹ️  Existing ModelFit config found. Reconfigure dropdown / BYOK models? [y/N]: "
    read -r RECONF
    if [[ "${RECONF}" =~ ^[Yy]$ ]]; then
      run_interactive_setup
    fi
  else
    run_interactive_setup
  fi
elif [[ "${USE_DEFAULTS}" -eq 1 && "${HAD_EXISTING_CONFIG}" -eq 0 ]]; then
  echo "ℹ️  Using out-of-the-box Default Antigravity Dropdown preset (run ./install.sh --setup or /modelfit-setup anytime to customize)."
fi

# 7. Post-Install Health Verification (--doctor)
echo "────────────────────────────────────────────────────────────"
if python3 "${ENGINE_PY}" --doctor >/dev/null 2>&1; then
  echo "✅ Post-install health check (--doctor) passed!"
else
  echo "⚠️  Warning: Post-install health check reported an issue. Run:"
  echo "   python3 ${ENGINE_PY} --doctor"
  exit 1
fi

echo "✅ ModelFit installed successfully!"
echo "   • Slash commands registered: /modelfit-check, /modelfit-setup, /modelfit-mode"
echo "   • Reconfigure or add BYOK models anytime: /modelfit-setup  (or ./install.sh --setup)"
