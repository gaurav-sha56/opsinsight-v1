import os
import subprocess
from typing import Dict, Any, Union, List, Optional


def run_program(
    command_info: Union[List[str], Dict[str, List[str]]],
    timeout: float = 5.0,
    stdin_data: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
    extra_args: Optional[List[str]] = None,
    return_details: bool = False
) -> Dict[str, Any]:
    """
    Executes a program using subprocess.
    Supports compiled and interpreted languages with timeout and crash detection.
    When return_details is True, returns extended execution details including
    returncode, stdout, stderr, and raw_output.
    """
    proc_env = dict(os.environ)
    if env:
        proc_env.update(env)

    try:
        # CASE 1: compiled languages (cpp, c, java)
        if isinstance(command_info, dict):
            # Step 1: Compile with 15s safety timeout
            try:
                compile_process = subprocess.run(
                    command_info["compile"],
                    capture_output=True,
                    text=True,
                    timeout=15.0,
                    env=proc_env
                )
            except subprocess.TimeoutExpired:
                err_msg = "[COMPILE TIMEOUT]: Compilation exceeded 15 seconds."
                if return_details:
                    return {
                        "success": False,
                        "stage": "compile",
                        "error": err_msg,
                        "returncode": -1,
                        "stdout": "",
                        "stderr": err_msg,
                        "raw_output": err_msg,
                        "timeout": True
                    }
                return {
                    "success": False,
                    "stage": "compile",
                    "error": err_msg
                }

            if compile_process.returncode != 0:
                err_msg = compile_process.stderr
                if return_details:
                    return {
                        "success": False,
                        "stage": "compile",
                        "error": err_msg,
                        "returncode": compile_process.returncode,
                        "stdout": compile_process.stdout,
                        "stderr": compile_process.stderr,
                        "raw_output": f"{compile_process.stdout}\n{compile_process.stderr}".strip()
                    }
                return {
                    "success": False,
                    "stage": "compile",
                    "error": err_msg
                }

            # Step 2: Run the compiled binary
            run_cmd = list(command_info["run"])
            if extra_args:
                run_cmd.extend(extra_args)

            run_process = subprocess.Popen(
                run_cmd,
                stdin=subprocess.PIPE if stdin_data is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=proc_env
            )

        # CASE 2: interpreted languages (python, js)
        else:
            run_cmd = list(command_info)
            if extra_args:
                run_cmd.extend(extra_args)

            run_process = subprocess.Popen(
                run_cmd,
                stdin=subprocess.PIPE if stdin_data is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=proc_env
            )

        # Capture output with Watchdog Timeout
        try:
            stdout, stderr = run_process.communicate(input=stdin_data, timeout=timeout)
        except subprocess.TimeoutExpired:
            run_process.kill()
            stdout, stderr = run_process.communicate()
            timeout_msg = (
                f"[TIMEOUT ERROR]: Execution exceeded {timeout} seconds. "
                "Possible infinite loop, deadlock, or waiting for user input (cin/input)."
            )
            if return_details:
                return {
                    "success": False,
                    "stage": "runtime",
                    "error": timeout_msg,
                    "returncode": -9,
                    "stdout": stdout or "",
                    "stderr": stderr or timeout_msg,
                    "raw_output": f"{stdout or ''}\n{stderr or timeout_msg}".strip(),
                    "timeout": True
                }
            return {
                "success": False,
                "stage": "runtime",
                "error": timeout_msg
            }

        # Check for runtime errors or silent crashes
        if run_process.returncode != 0:
            code = run_process.returncode

            # If binary crashed without stderr (e.g., Segfault, Arithmetic, Abort)
            if not stderr or not stderr.strip():
                # -11 / 139 = Linux SIGSEGV, 3221225477 / -1073741819 = Windows Access Violation
                if code in (-11, 139, 3221225477, -1073741819):
                    stderr = (
                        f"[RUNTIME CRASH]: Segmentation Fault / Memory Access Violation (Exit Code {code}). "
                        "Inspect the code for null pointer dereferences, uninitialized pointers, or out-of-bounds array/vector access."
                    )
                # -8 / 136 = Floating Point Exception (Division by zero)
                elif code in (-8, 136, 3221225620, -1073741676):
                    stderr = (
                        f"[RUNTIME CRASH]: Arithmetic / Floating Point Exception (Exit Code {code}). "
                        "Check for division or modulo by zero."
                    )
                # -6 / 134 = SIGABRT (assert failure, double free, abort())
                elif code in (-6, 134):
                    stderr = (
                        f"[RUNTIME CRASH]: Process Aborted / SIGABRT (Exit Code {code}). "
                        "Check for failed assertions, memory corruption, or unhandled C++ exceptions."
                    )
                else:
                    stderr = f"[RUNTIME CRASH]: Process terminated abnormally with exit code {code} (no stderr output)."

            if return_details:
                return {
                    "success": False,
                    "stage": "runtime",
                    "error": stderr,
                    "returncode": code,
                    "stdout": stdout or "",
                    "stderr": stderr or "",
                    "raw_output": f"{stdout or ''}\n{stderr or ''}".strip()
                }
            return {
                "success": False,
                "stage": "runtime",
                "error": stderr
            }

        if return_details:
            return {
                "success": True,
                "returncode": 0,
                "stdout": stdout or "",
                "stderr": stderr or "",
                "raw_output": f"{stdout or ''}\n{stderr or ''}".strip()
            }
        return {"success": True}

    except Exception as e:
        if return_details:
            return {
                "success": False,
                "stage": "system",
                "error": str(e),
                "returncode": -1,
                "stdout": "",
                "stderr": str(e),
                "raw_output": str(e)
            }
        return {
            "success": False,
            "stage": "system",
            "error": str(e)
        }
