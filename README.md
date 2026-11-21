# 🚀 OpsInsight

**OpsInsight** is a supercharged, beginner-friendly Command Line Interface (CLI) that automatically runs your code, live-streams a plain-English explanation if your program crashes, and uses a bounded self-healing loop with Stage 2 auto-verification and byte-level atomic rollback to safely patch your code.

No more confusing compiler commands. No more copying and pasting stack traces into a browser window. OpsInsight does it all right from your terminal!

---

## ✨ Features

- **🪄 Zero-Config Execution**: Run your code with `ops run <filename>` (or `ops <filename>`). Whether it's Python, C++, C, JavaScript, or Java, OpsInsight automatically handles compiling (with AddressSanitizer and UndefinedBehaviorSanitizer enabled for C/C++) and sandboxed execution under a watchdog timer.
- **🤖 Structured Pydantic Diff Engine**: Enforces strict `PatchProposal` schemas via `response_format` across LiteLLM providers and local Ollama models. Instead of full-file overwrites, OpsInsight produces targeted, in-memory `search_block` and `replace_block` edits with exact unified diff previews.
- **🎙️ Live Typewriter Explanation Streaming**: Streams beginner-friendly breakdown sections (`What Went Wrong`, `Why It Happened`, `How This Fix Works`) word-by-word with natural punctuation pacing, while printing the unified diff block instantaneously.
- **🛡️ Stage 2 Auto-Verification & Atomic Rollback**: All patch proposals are wrapped in an atomic `PatchTransaction` context manager:
  - Snapshots exact pre-patch bytes and file permissions in memory and `.opsinsight/backups/<session_id>/`.
  - Re-executes the compiled/interpreted code under the Stage 1 watchdog watchdog.
  - Verifies zero exit codes, absence of AddressSanitizer/UBSan violations, and checks for regressions.
  - Automatically performs byte-level atomic rollback if verification fails, feeding the failure diagnostic back to the LLM for bounded self-healing retries (up to 2 retries).
- **⚙️ Flexible Configuration**: Easily manage settings globally or per-project using dotenv-style `.ops.config` files with seamless per-key merging.
- **🔒 Built-In Security**: API keys are masked in terminal outputs, global configuration files are secured with `600` permissions on Unix/macOS, and local project `.ops.config` and `.opsinsight/` directories are automatically added to `.gitignore`.
- **⌨️ Interactive CLI Flags**: Support for `--auto-approve`, `--no-stream`, and `--explain-only`.

---

## 🛠️ Prerequisites

- Python 3.8+ (Linux, macOS, or Windows)
- C/C++ compiler (`g++` / `gcc`), Node.js, or Java JDK (for compiled/interpreted languages)
- An API key or local model endpoint for your preferred provider:
  - **Google Gemini**: Get one from [Google AI Studio](https://aistudio.google.com/app/apikey)
  - **OpenAI**: [platform.openai.com](https://platform.openai.com)
  - **Anthropic**: [console.anthropic.com](https://console.anthropic.com)
  - **Groq**: [console.groq.com](https://console.groq.com)
  - **Ollama (Local)**: [ollama.ai](https://ollama.ai) (Free, offline, no API key required, runs via `ollama serve`)
  - **Ollama Cloud**: [docs.ollama.com/cloud](https://docs.ollama.com/cloud) (Hosted models via API key at `https://ollama.com/v1`)
  - **OpenAI-Compatible**: Any custom server (e.g. LocalAI, vLLM, LM Studio)

---

## 📦 Installation

To install OpsInsight globally on your computer so you can use the `ops` command anywhere:

1. **Clone the repository:**
   ```bash
   git clone https://github.com/gaurav-sha56/opsinsight-v1.git
   cd opsinsight-v1
   ```

2. **Install the package:**
   ```bash
   pip install -e .
   ```

---

## ⚙️ Configuration & Setup

OpsInsight includes an interactive setup wizard and a full configuration management system.

### 1. `ops start` (Global Setup Wizard)
Run `ops start` anywhere on your computer for first-time global setup:
```bash
ops start
```
The wizard prompts for:
- Preferred LLM provider (`gemini`, `openai`, `anthropic`, `groq`, `ollama`, `ollama-cloud`, or `openai-compatible`)
- Suggested model (or custom model name)
- API Key (secure hidden input)
- Base URL (for Ollama or OpenAI-compatible custom endpoints)

This saves your global configuration securely at `~/.opsinsight/.ops.config` with user-only read/write permissions (`600`).

---

### 2. `ops init` (Local Project Workspace Initialization)
Run `ops init` in your project folder:
```bash
ops init
```
- Configures project-specific provider, model, or API key overrides in `.ops.config`.
- **Automatic Git Protection**: Automatically creates or updates your `.gitignore` to safeguard `.ops.config` and `.opsinsight/` backups.

---

### 3. `ops config` (Interactive Settings & Subcommands)

#### Interactive Arrow-Key Menu
```bash
ops config
```
```text
? What do you want to do?
> Change provider
  Change model
  Change API key
  Change API base URL (Ollama / custom endpoints)
  View current config
  Exit
```

#### Scriptable Direct Subcommands
| Subcommand | Description |
|------------|-------------|
| `ops config list` | Displays all settings, active values, masked keys, and source tags (`(env)`, `(local)`, `(global)`) |
| `ops config get <KEY>` | Retrieves active value for a configuration key (e.g., `ops config get OPS_MODEL`) |
| `ops config set <KEY> <VALUE> [--local]` | Sets a configuration value globally (or locally with `--local`) |
| `ops config set OPS_API_KEY [--local]` | Securely enters an API key via hidden prompt |
| `ops config path` | Displays absolute paths for local and global configuration files |

---

## 🎮 How to Use

### Running & Debugging Code (`ops run`)

Execute your files using `ops run`:

```bash
# Standard execution
ops run main.cpp
ops run script.py
ops run app.js

# Pass custom arguments to your program
ops run solver.py input.txt --verbose

# Auto-apply verified patches without interactive confirmation
ops run main.cpp --auto-approve

# Disable typewriter streaming (useful in CI/CD or piped shells)
ops run main.cpp --no-stream

# Preview explanation and unified diff without touching disk
ops run main.cpp --explain-only
```

*(Note: `ops <filename>` is also supported as a convenient shorthand for `ops run <filename>`.)*

---

## 🔄 Self-Healing & Verification Workflow

When an error occurs during execution, OpsInsight initiates the Stage 2 auto-verification pipeline:

```
[Program Crashes]
       │
       ▼
[1. Request PatchProposal]
   - Structured Pydantic schema validation
   - Beginner-friendly explanations
   - Targeted search_block / replace_block edits
       │
       ▼
[2. Typewriter Live Explanation & Diff Preview]
   - Streams What Went Wrong, Why It Happened, How The Fix Works
   - Instantly renders colorized unified diff
       │
       ▼
[3. User Confirmation] ──(Decline)──> [Exit without modifying disk]
       │ (Approve or --auto-approve)
       ▼
[4. Enter PatchTransaction]
   - Memory & disk byte snapshots (.opsinsight/backups/<session>/)
   - Apply candidate edits in memory and write to disk
       │
       ▼
[5. Re-Run Verification Watchdog]
   - Compiles & runs code under strict 5s watchdog
   - Checks exit code == 0
   - Scans for AddressSanitizer / UBSan violations
   - Evaluates for regressions
       │
   ┌───┴───────────────────────────────┐
   ▼                                   ▼
[Passed == True]                 [Passed == False / Crash]
   │                                   │
   ├─ tx.commit()                      ├─ tx.rollback() (atomic byte restoration)
   ├─ Clean up temporary backups       ├─ If retries remain (max 2):
   └─ Success message & clean exit     │  Feed failure trace back to LLM & retry
                                       └─ If retries exhausted:
                                          Restore original state & display diagnostic
```

---

## 🧪 Testing

OpsInsight includes a comprehensive pytest suite covering all CLI commands, diff matching, transaction rollback, sanitizer detection, and self-healing loops:

```bash
pytest -v
```

All 167 tests pass cleanly across Linux, macOS, and Windows.

---

Happy debugging with OpsInsight! 🍿
