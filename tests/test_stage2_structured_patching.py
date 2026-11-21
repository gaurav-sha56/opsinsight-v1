import os
import stat
import json
import pytest
from unittest.mock import patch, MagicMock
from pydantic import ValidationError

from opsinsight.ai.schemas import ErrorExplanation, CodeEdit, PatchProposal
from opsinsight.patcher.diff_engine import (
    PatchMatchError,
    apply_edits_to_content,
    compute_candidate_files,
    compute_unified_diff,
    render_patch_panel
)
from opsinsight.patcher.transaction import PatchTransaction, ensure_gitignore_entries
from opsinsight.verifier.evaluator import evaluate_verification, VerificationResult
from opsinsight.verifier.runner import verify_patch
from opsinsight.cli.commands import run_patch_workflow


# ============================================================================
# Part A: Schema & Diff Engine Tests
# ============================================================================

class TestPatchProposalSchema:
    """Tests for Pydantic v2 PatchProposal, ErrorExplanation, and CodeEdit schemas."""

    def test_valid_patch_proposal_instantiation(self):
        proposal = PatchProposal(
            explanation=ErrorExplanation(
                what_went_wrong="The array index was out of bounds.",
                why_it_happened="The loop iterated up to i <= n instead of i < n.",
                how_the_fix_works="Changed the loop condition to i < n to prevent invalid memory access."
            ),
            confidence=0.95,
            edits=[
                CodeEdit(
                    file_path="main.cpp",
                    search_block="for (int i = 0; i <= n; i++)",
                    replace_block="for (int i = 0; i < n; i++)"
                )
            ]
        )
        assert proposal.confidence == 0.95
        assert proposal.explanation.what_went_wrong == "The array index was out of bounds."
        assert len(proposal.edits) == 1
        assert proposal.edits[0].file_path == "main.cpp"

    def test_json_roundtrip_and_validation(self):
        data = {
            "explanation": {
                "what_went_wrong": "Division by zero.",
                "why_it_happened": "Variable denom was 0 when calling divide().",
                "how_the_fix_works": "Added an if check to ensure denom is non-zero."
            },
            "confidence": 0.9,
            "edits": [
                {
                    "file_path": "calc.py",
                    "search_block": "return a / b",
                    "replace_block": "return a / b if b != 0 else 0"
                }
            ]
        }
        json_str = json.dumps(data)
        proposal = PatchProposal.model_validate_json(json_str)
        assert proposal.explanation.why_it_happened == "Variable denom was 0 when calling divide()."
        assert proposal.edits[0].replace_block == "return a / b if b != 0 else 0"

    def test_missing_explanation_fields_fails_validation(self):
        # Missing how_the_fix_works
        with pytest.raises(ValidationError):
            PatchProposal(
                explanation={  # type: ignore
                    "what_went_wrong": "Crash",
                    "why_it_happened": "Bug"
                },
                confidence=0.8,
                edits=[]
            )

    def test_confidence_out_of_bounds_fails_validation(self):
        with pytest.raises(ValidationError):
            PatchProposal(
                explanation=ErrorExplanation(
                    what_went_wrong="A", why_it_happened="B", how_the_fix_works="C"
                ),
                confidence=1.5,  # > 1.0
                edits=[]
            )

        with pytest.raises(ValidationError):
            PatchProposal(
                explanation=ErrorExplanation(
                    what_went_wrong="A", why_it_happened="B", how_the_fix_works="C"
                ),
                confidence=-0.1,  # < 0.0
                edits=[]
            )

    def test_ollama_json_schema_generation(self):
        schema = PatchProposal.model_json_schema()
        assert "properties" in schema
        assert "explanation" in schema["properties"]
        assert "edits" in schema["properties"]
        assert "confidence" in schema["properties"]


class TestDiffEngine:
    """Tests for in-memory patching, PatchMatchError, and unified diff preview."""

    def test_successful_in_memory_edit(self):
        original = "int x = 0;\nx += 5;\nreturn x;\n"
        edits = [
            CodeEdit(
                file_path="main.cpp",
                search_block="x += 5;",
                replace_block="x += 10;"
            )
        ]
        result = apply_edits_to_content(original, edits, "main.cpp")
        assert result == "int x = 0;\nx += 10;\nreturn x;\n"

    def test_sequential_edits_on_same_file(self):
        original = "int a = 1;\nint b = 2;\nint c = a + b;\n"
        edits = [
            CodeEdit(file_path="test.cpp", search_block="int a = 1;", replace_block="int a = 10;"),
            CodeEdit(file_path="test.cpp", search_block="int b = 2;", replace_block="int b = 20;")
        ]
        result = apply_edits_to_content(original, edits, "test.cpp")
        assert result == "int a = 10;\nint b = 20;\nint c = a + b;\n"

    def test_missing_search_block_raises_patch_match_error(self, tmp_path):
        target = tmp_path / "code.py"
        target.write_text("def solve():\n    return 42\n")

        proposal = PatchProposal(
            explanation=ErrorExplanation(what_went_wrong="W", why_it_happened="H", how_the_fix_works="F"),
            confidence=0.8,
            edits=[
                CodeEdit(
                    file_path=str(target),
                    search_block="def nonexistent():",
                    replace_block="def exists():"
                )
            ]
        )

        with pytest.raises(PatchMatchError) as exc_info:
            compute_candidate_files(proposal)
        assert "Search block #1 not found" in str(exc_info.value)
        # Disk content must remain untouched
        assert target.read_text() == "def solve():\n    return 42\n"

    def test_ambiguous_search_block_raises_patch_match_error(self, tmp_path):
        target = tmp_path / "code.py"
        target.write_text("x = 1\nx = 1\n")

        proposal = PatchProposal(
            explanation=ErrorExplanation(what_went_wrong="W", why_it_happened="H", how_the_fix_works="F"),
            confidence=0.8,
            edits=[
                CodeEdit(
                    file_path=str(target),
                    search_block="x = 1",
                    replace_block="x = 2"
                )
            ]
        )

        with pytest.raises(PatchMatchError) as exc_info:
            compute_candidate_files(proposal)
        assert "Ambiguous search block" in str(exc_info.value)
        assert "matched 2 times" in str(exc_info.value)
        # Disk content untouched
        assert target.read_text() == "x = 1\nx = 1\n"

    def test_unified_diff_generation(self):
        original = "line 1\nline 2\nline 3\n"
        candidate = "line 1\nline 2 MODIFIED\nline 3\n"
        diff = compute_unified_diff(original, candidate, "test.txt")
        assert "--- a/test.txt" in diff
        assert "+++ b/test.txt" in diff
        assert "-line 2" in diff
        assert "+line 2 MODIFIED" in diff

    def test_render_patch_panel_contains_required_sections(self):
        proposal = PatchProposal(
            explanation=ErrorExplanation(
                what_went_wrong="Index out of range on empty list.",
                why_it_happened="Accessing items[0] when len is 0.",
                how_the_fix_works="Checks if len(items) > 0 before indexing."
            ),
            confidence=0.92,
            edits=[
                CodeEdit(file_path="app.py", search_block="items[0]", replace_block="items[0] if items else None")
            ]
        )
        diff_map = {
            "app.py": "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-items[0]\n+items[0] if items else None\n"
        }
        panel = render_patch_panel(proposal, diff_map)
        assert "WHAT WENT WRONG" in panel
        assert "WHY IT HAPPENED" in panel
        assert "HOW THIS FIX WORKS" in panel
        assert "PROPOSED UNIFIED DIFF" in panel
        assert "Index out of range on empty list." in panel
        assert "92%" in panel


# ============================================================================
# Part B: Stage 2 — Atomic Snapshot, Verification & Rollback Tests
# ============================================================================

class TestPatchTransaction:
    """Tests for PatchTransaction context manager, atomic rollback, and .gitignore safeguards."""

    def test_gitignore_safeguard(self, tmp_path):
        workspace = str(tmp_path)
        ensure_gitignore_entries(workspace)

        gitignore = tmp_path / ".gitignore"
        assert gitignore.exists()
        content = gitignore.read_text()
        assert ".opsinsight/" in content
        assert ".ops.config" in content

        # Re-running does not duplicate
        ensure_gitignore_entries(workspace)
        lines = [l.strip() for l in gitignore.read_text().splitlines() if l.strip() in (".opsinsight/", ".ops.config")]
        assert lines.count(".opsinsight/") == 1
        assert lines.count(".ops.config") == 1

    def test_commit_removes_backup_directory(self, tmp_path):
        f1 = tmp_path / "main.cpp"
        f1.write_text("int main() { return 0; }")

        tx = PatchTransaction([str(f1)], workspace_dir=str(tmp_path))
        with tx:
            assert os.path.exists(tx.session_backup_dir)
            f1.write_text("int main() { return 1; }")
            tx.commit()

        # Target file retains new content
        assert f1.read_text() == "int main() { return 1; }"
        # Backup session dir cleaned up
        assert not os.path.exists(tx.session_backup_dir)

    def test_rollback_on_compile_error(self, tmp_path):
        cpp_file = tmp_path / "main.cpp"
        original_bytes = b"int main() { return 0; }\n"
        cpp_file.write_bytes(original_bytes)
        orig_mode = os.stat(cpp_file).st_mode

        tx = PatchTransaction([str(cpp_file)], workspace_dir=str(tmp_path))
        with tx:
            # Overwrite with invalid syntax
            cpp_file.write_text("syntax error broken;")
            # Verification simulates compile error
            baseline = {"stage": "runtime", "error": "SIGSEGV"}
            post_result = {
                "success": False,
                "stage": "compile",
                "error": "error: expected initializer before 'syntax'",
                "returncode": 1
            }
            eval_res = evaluate_verification(baseline, post_result)
            assert eval_res.passed is False
            assert eval_res.status == "REGRESSION"
            tx.rollback()

        # File must be restored to exact pre-patch bytes and mode
        assert cpp_file.read_bytes() == original_bytes
        assert os.stat(cpp_file).st_mode == orig_mode

    def test_rollback_on_asan_failure(self, tmp_path):
        cpp_file = tmp_path / "buffer.cpp"
        original_bytes = b"#include <vector>\nint main() { std::vector<int> v(5); return 0; }\n"
        cpp_file.write_bytes(original_bytes)

        tx = PatchTransaction([str(cpp_file)], workspace_dir=str(tmp_path))
        with tx:
            cpp_file.write_text("#include <vector>\nint main() { int* p = new int[5]; return p[10]; }\n")
            baseline = {"stage": "runtime", "error": "IndexError"}
            post_result = {
                "success": False,
                "stage": "runtime",
                "error": "AddressSanitizer: heap-buffer-overflow on address 0x123",
                "raw_output": "ERROR: AddressSanitizer: heap-buffer-overflow on address 0x123",
                "returncode": 1
            }
            eval_res = evaluate_verification(baseline, post_result)
            assert eval_res.passed is False
            assert eval_res.status == "SANITIZER_ERROR"
            tx.rollback()

        assert cpp_file.read_bytes() == original_bytes

    def test_rollback_on_timeout(self, tmp_path):
        py_file = tmp_path / "infinite.py"
        original_code = b"print('done')\n"
        py_file.write_bytes(original_code)

        tx = PatchTransaction([str(py_file)], workspace_dir=str(tmp_path))
        with tx:
            py_file.write_text("while True: pass\n")
            baseline = {"stage": "runtime", "error": "ZeroDivisionError"}
            post_result = {
                "success": False,
                "stage": "runtime",
                "timeout": True,
                "error": "[TIMEOUT ERROR]: Execution exceeded 5.0 seconds.",
                "returncode": -9
            }
            eval_res = evaluate_verification(baseline, post_result)
            assert eval_res.passed is False
            assert eval_res.status == "TIMEOUT"
            tx.rollback()

        assert py_file.read_bytes() == original_code

    def test_rollback_multi_file_failure(self, tmp_path):
        f1 = tmp_path / "file1.cpp"
        f2 = tmp_path / "file2.h"
        f3 = tmp_path / "file3.cpp"

        f1.write_bytes(b"// File 1 original")
        f2.write_bytes(b"// File 2 original")
        f3.write_bytes(b"// File 3 original")

        tx = PatchTransaction([str(f1), str(f2), str(f3)], workspace_dir=str(tmp_path))
        with tx:
            f1.write_bytes(b"// File 1 modified")
            f2.write_bytes(b"// File 2 modified")
            f3.write_bytes(b"// File 3 modified")
            # Trigger rollback
            tx.rollback()

        # All 3 files must be restored
        assert f1.read_bytes() == b"// File 1 original"
        assert f2.read_bytes() == b"// File 2 original"
        assert f3.read_bytes() == b"// File 3 original"

    def test_rollback_on_unhandled_exception(self, tmp_path):
        f = tmp_path / "test.py"
        f.write_text("x = 1\n")

        try:
            with PatchTransaction([str(f)], workspace_dir=str(tmp_path)):
                f.write_text("x = 2\n")
                raise RuntimeError("Unexpected pipeline crash")
        except RuntimeError:
            pass

        assert f.read_text() == "x = 1\n"

    def test_rollback_removes_newly_created_file(self, tmp_path):
        new_file = tmp_path / "new_helper.py"
        assert not new_file.exists()

        tx = PatchTransaction([str(new_file)], workspace_dir=str(tmp_path))
        with tx:
            new_file.write_text("def helper(): pass\n")
            assert new_file.exists()
            tx.rollback()

        # Must be deleted on rollback
        assert not new_file.exists()


class TestVerificationEvaluator:
    """Tests for evaluate_verification classifying statuses and detecting regressions."""

    def test_evaluate_verified_clean(self):
        baseline = {"stage": "runtime", "error": "ZeroDivisionError"}
        post = {"success": True, "returncode": 0, "stdout": "All tests passed\n", "stderr": ""}
        res = evaluate_verification(baseline, post)
        assert res.passed is True
        assert res.status == "VERIFIED"

    def test_evaluate_sanitizer_error(self):
        baseline = {"stage": "runtime", "error": "Crash"}
        post = {
            "success": False,
            "returncode": 1,
            "stderr": "UndefinedBehaviorSanitizer: runtime error: load of misaligned address",
            "error": "UB error"
        }
        res = evaluate_verification(baseline, post)
        assert res.passed is False
        assert res.status == "SANITIZER_ERROR"

    def test_evaluate_timeout(self):
        baseline = {"stage": "runtime", "error": "Crash"}
        post = {
            "success": False,
            "stage": "runtime",
            "timeout": True,
            "error": "[TIMEOUT ERROR]: Execution exceeded 5.0 seconds."
        }
        res = evaluate_verification(baseline, post)
        assert res.passed is False
        assert res.status == "TIMEOUT"

    def test_evaluate_regression_new_runtime_error(self):
        baseline = {"stage": "runtime", "error": "ZeroDivisionError: division by zero"}
        post = {
            "success": False,
            "stage": "runtime",
            "returncode": 1,
            "error": "IndexError: list index out of range"
        }
        res = evaluate_verification(baseline, post)
        assert res.passed is False
        assert res.status == "REGRESSION"

    def test_evaluate_runtime_crash_persisted(self):
        baseline = {"stage": "runtime", "error": "ZeroDivisionError: division by zero"}
        post = {
            "success": False,
            "stage": "runtime",
            "returncode": 1,
            "error": "ZeroDivisionError: division by zero"
        }
        res = evaluate_verification(baseline, post)
        assert res.passed is False
        assert res.status == "RUNTIME_CRASH"


# ============================================================================
# Part C: Bounded Self-Healing Workflow Tests
# ============================================================================

class TestSelfHealingLoop:
    """Tests for run_patch_workflow CLI bounded retry loop."""

    def test_workflow_clean_first_try(self, tmp_path):
        target = tmp_path / "main.py"
        target.write_text("x = 1 / 0\n")

        valid_proposal = PatchProposal(
            explanation=ErrorExplanation(
                what_went_wrong="Division by zero crash.",
                why_it_happened="Dividing 1 by 0 raises ZeroDivisionError.",
                how_the_fix_works="Changes denominator to 1."
            ),
            confidence=0.99,
            edits=[CodeEdit(file_path=str(target), search_block="1 / 0", replace_block="1 / 1")]
        )

        with patch("opsinsight.cli.commands.request_patch_proposal", return_value=valid_proposal), \
             patch("opsinsight.cli.commands.verify_patch", return_value={"success": True, "returncode": 0, "stdout": "", "stderr": ""}):

            success = run_patch_workflow(
                file_name=str(target),
                baseline_result={"success": False, "error": "ZeroDivisionError", "stage": "runtime"},
                max_retries=2,
                auto_approve=True
            )
            assert success is True
            assert target.read_text() == "x = 1 / 1\n"

    def test_workflow_retry_and_succeed(self, tmp_path):
        target = tmp_path / "main.py"
        target.write_text("x = 1 / 0\n")

        # First proposal causes regression, second succeeds
        proposal_1 = PatchProposal(
            explanation=ErrorExplanation(what_went_wrong="W1", why_it_happened="H1", how_the_fix_works="F1"),
            confidence=0.5,
            edits=[CodeEdit(file_path=str(target), search_block="1 / 0", replace_block="syntax error")]
        )
        proposal_2 = PatchProposal(
            explanation=ErrorExplanation(what_went_wrong="W2", why_it_happened="H2", how_the_fix_works="F2"),
            confidence=0.95,
            edits=[CodeEdit(file_path=str(target), search_block="1 / 0", replace_block="1 / 2")]
        )

        verify_results = [
            # First attempt fails compilation
            {"success": False, "stage": "compile", "error": "SyntaxError: invalid syntax", "returncode": 1},
            # Second attempt passes
            {"success": True, "returncode": 0, "stdout": "", "stderr": ""}
        ]

        with patch("opsinsight.cli.commands.request_patch_proposal", side_effect=[proposal_1, proposal_2]), \
             patch("opsinsight.cli.commands.verify_patch", side_effect=verify_results):

            success = run_patch_workflow(
                file_name=str(target),
                baseline_result={"success": False, "error": "ZeroDivisionError", "stage": "runtime"},
                max_retries=2,
                auto_approve=True
            )
            assert success is True
            assert target.read_text() == "x = 1 / 2\n"

    def test_workflow_retries_exhausted_restores_initial_state(self, tmp_path):
        target = tmp_path / "main.py"
        original_code = "x = 1 / 0\n"
        target.write_text(original_code)

        failing_proposal = PatchProposal(
            explanation=ErrorExplanation(what_went_wrong="W", why_it_happened="H", how_the_fix_works="F"),
            confidence=0.5,
            edits=[CodeEdit(file_path=str(target), search_block="1 / 0", replace_block="raise RuntimeError('new bug')")]
        )

        failing_verify = {
            "success": False,
            "stage": "runtime",
            "error": "RuntimeError: new bug",
            "returncode": 1
        }

        with patch("opsinsight.cli.commands.request_patch_proposal", return_value=failing_proposal), \
             patch("opsinsight.cli.commands.verify_patch", return_value=failing_verify):

            success = run_patch_workflow(
                file_name=str(target),
                baseline_result={"success": False, "error": "ZeroDivisionError", "stage": "runtime"},
                max_retries=2,
                auto_approve=True
            )
            assert success is False
            # Disk state must be completely restored
            assert target.read_text() == original_code

    def test_workflow_explain_only_mode_does_not_modify_disk(self, tmp_path):
        target = tmp_path / "calc.py"
        target.write_text("val = None\nprint(val.upper())\n")

        proposal = PatchProposal(
            explanation=ErrorExplanation(
                what_went_wrong="AttributeError on None.",
                why_it_happened="Called .upper() on None.",
                how_the_fix_works="Defaults to empty string."
            ),
            confidence=0.9,
            edits=[CodeEdit(file_path=str(target), search_block="val.upper()", replace_block="(val or '').upper()")]
        )

        with patch("opsinsight.cli.commands.request_patch_proposal", return_value=proposal), \
             patch("opsinsight.cli.commands.verify_patch") as mock_verify:

            success = run_patch_workflow(
                file_name=str(target),
                baseline_result={"success": False, "error": "AttributeError", "stage": "runtime"},
                explain_only=True
            )
            assert success is True
            # Verification must not have been executed
            mock_verify.assert_not_called()
            # Disk must remain unchanged
            assert target.read_text() == "val = None\nprint(val.upper())\n"
