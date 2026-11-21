import os
from typing import Dict, Any, Optional, List
from opsinsight.core.detector import detect_file_type
from opsinsight.core.compilers import get_run_command
from opsinsight.core.runner import run_program


def verify_patch(
    file_name: str,
    file_type: Optional[str] = None,
    timeout: float = 5.0,
    cli_args: Optional[List[str]] = None,
    env: Optional[Dict[str, str]] = None,
    stdin_data: Optional[str] = None
) -> Dict[str, Any]:
    """
    Re-invokes Stage 1's compilation and sandboxed execution pipeline from
    opsinsight.core.runner / compilers under a strict watchdog timeout,
    replaying exact target file, CLI args, environment variables, and captured stdin payload.
    Returns extended dictionary with returncode, stdout, stderr, raw_output.
    """
    resolved_type = file_type or detect_file_type(file_name)
    command_info = get_run_command(file_name, resolved_type)

    result = run_program(
        command_info=command_info,
        timeout=timeout,
        stdin_data=stdin_data,
        env=env,
        extra_args=cli_args,
        return_details=True
    )
    return result
