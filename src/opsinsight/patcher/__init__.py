"""OpsInsight Patcher module."""

from opsinsight.patcher.diff_engine import (
    PatchMatchError,
    apply_edits_to_content,
    compute_candidate_files,
    compute_unified_diff,
    render_patch_panel,
    display_patch_proposal,
)
from opsinsight.patcher.transaction import PatchTransaction, ensure_gitignore_entries

__all__ = [
    "PatchMatchError",
    "apply_edits_to_content",
    "compute_candidate_files",
    "compute_unified_diff",
    "render_patch_panel",
    "display_patch_proposal",
    "PatchTransaction",
    "ensure_gitignore_entries",
]
