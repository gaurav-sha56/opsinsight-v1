import time
import sys
import os
from typing import Optional, Dict, Any

from opsinsight.core.detector import detect_file_type
from opsinsight.core.compilers import get_run_command
from opsinsight.core.runner import run_program
from opsinsight.cli.commands import handle_start, handle_init, handle_config_command
from opsinsight.config.manager import load_merged_config
from opsinsight.ai.brain import start_chat_session
from opsinsight.ai.prompts import get_prompt


def analyze_error(
    error_message: str,
    file_name: Optional[str] = None,
    baseline_result: Optional[dict] = None,
    auto_approve: bool = False,
    explain_only: bool = False,
    no_stream: bool = False,
    cli_args: Optional[list] = None
) -> None:
    """
    Analyzes error. If target file is known and exists, launches bounded self-healing patch loop.
    Otherwise falls back to interactive chat session.
    """
    if file_name is None and len(sys.argv) > 1:
        raw_args = sys.argv[1:]
        if raw_args[0].lower() == "run":
            raw_args = raw_args[1:]
        non_flags = [a for a in raw_args if not a.startswith("--")]
        if non_flags:
            candidate = non_flags[0]
            if os.path.exists(candidate) and candidate not in ("start", "init", "config", "run"):
                file_name = candidate
                if len(non_flags) > 1 and cli_args is None:
                    cli_args = non_flags[1:]

    auto_approve = auto_approve or ("--auto-approve" in sys.argv)
    explain_only = explain_only or ("--explain-only" in sys.argv)
    no_stream = no_stream or ("--no-stream" in sys.argv)

    if file_name and os.path.exists(file_name):
        from opsinsight.cli.commands import run_patch_workflow
        base_res = baseline_result or {"success": False, "error": error_message, "stage": "runtime"}
        run_patch_workflow(
            file_name=file_name,
            baseline_result=base_res,
            auto_approve=auto_approve,
            explain_only=explain_only,
            no_stream=no_stream,
            cli_args=cli_args
        )
        return

    prompts = get_prompt(error_message)
    messages = [{"role": "user", "content": prompts}]
    start_chat_session(messages)


def handle_run(args: list) -> None:
    """
    Executes and debugs a target file under Stage 1 & Stage 2 pipeline:
    Usage: ops run <filename> [extra_args...] [--auto-approve] [--no-stream] [--explain-only]
    """
    if not args:
        print("❌ Error: Missing target file to run.")
        print("Usage: ops run <filename> [extra_args...] [--auto-approve] [--no-stream]")
        return

    auto_approve = "--auto-approve" in args
    no_stream = "--no-stream" in args
    explain_only = "--explain-only" in args

    clean_args = [a for a in args if a not in ("--auto-approve", "--no-stream", "--explain-only")]
    if not clean_args:
        print("❌ Error: Missing target file to run.")
        print("Usage: ops run <filename> [extra_args...] [--auto-approve] [--no-stream]")
        return

    file_name = clean_args[0]
    extra_args = clean_args[1:]

    if not os.path.exists(file_name):
        print(f"❌ Error: File '{file_name}' not found.")
        return

    # Check configuration
    merged = load_merged_config()
    provider, _ = merged.get("OPS_PROVIDER", (None, "unset"))
    api_key, _ = merged.get("OPS_API_KEY", (None, "unset"))
    api_base, _ = merged.get("OPS_API_BASE", (None, "unset"))
    provider = (provider or "gemini").lower()

    if provider == "ollama":
        # Local Ollama does not require an API key
        pass
    elif provider == "openai-compatible":
        if not api_base:
            print("❌ OpsInsight Error: 'OPS_API_BASE' (OpenAI-compatible base URL) is required!")
            print("👉 Please run `ops config set OPS_API_BASE <URL>` or `ops start` to configure your endpoint.")
            return
    elif provider == "ollama-cloud":
        if not api_key:
            print("❌ OpsInsight Error: API key is required for 'ollama-cloud'!")
            print("👉 Please run `ops config set OPS_API_KEY` or `ops start` to configure your Ollama Cloud API key.")
            return
    elif not api_key:
        print("❌ OpsInsight is not configured with an API key!")
        print("👉 Please run `ops start` or `ops config` to setup your provider and API key.")
        return

    time.sleep(0.5)
    file_type = detect_file_type(file_name)

    try:
        run_program_command = get_run_command(file_name, file_type)
    except ValueError as ve:
        print(f"❌ Error: {ve}")
        return

    program_output = run_program(
        run_program_command,
        extra_args=extra_args if extra_args else None,
        return_details=True
    )
    if program_output["success"]:
        pass
    else:
        print("\nError detected!. Analyzing with OpsInsight...")
        time.sleep(0.5)
        analyze_error(program_output["error"])


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: ops run <file> [extra_args...] [--auto-approve] [--no-stream]")
        print("Usage: ops <file> OR ops start OR ops init OR ops config")
        return

    arg = sys.argv[1].lower()

    if arg == "start":
        handle_start()
        return
    elif arg == "init":
        handle_init()
        return
    elif arg == "config":
        handle_config_command(sys.argv[2:])
        return
    elif arg == "run":
        handle_run(sys.argv[2:])
        return

    # Direct shorthand: ops <file> [extra_args...]
    handle_run(sys.argv[1:])


if __name__ == "__main__":
    main()
