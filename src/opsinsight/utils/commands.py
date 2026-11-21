"""
Aliases and re-exports for Stage 1 execution pipeline components,
ensuring backward and forward compatibility.
"""

from opsinsight.core.compilers import get_run_command, get_file_name
from opsinsight.core.detector import detect_file_type
from opsinsight.core.runner import run_program

__all__ = [
    "get_run_command",
    "get_file_name",
    "detect_file_type",
    "run_program",
]
