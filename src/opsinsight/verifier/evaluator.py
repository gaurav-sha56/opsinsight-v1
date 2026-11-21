from typing import Literal, Dict, Any
from pydantic import BaseModel, Field

VerificationStatus = Literal[
    "VERIFIED",
    "COMPILE_ERROR",
    "RUNTIME_CRASH",
    "SANITIZER_ERROR",
    "TIMEOUT",
    "REGRESSION"
]

SANITIZER_SIGNATURES = [
    "AddressSanitizer",
    "UndefinedBehaviorSanitizer",
    "LeakSanitizer",
    "ThreadSanitizer",
    "MemorySanitizer",
    "ASan",
    "UBSan",
    "runtime error:",
    "heap-buffer-overflow",
    "stack-buffer-overflow",
    "global-buffer-overflow",
    "use-after-free",
    "SEGV on unknown address",
    "SUMMARY: AddressSanitizer",
    "SUMMARY: UndefinedBehaviorSanitizer"
]


class VerificationResult(BaseModel):
    """
    Outcome of evaluating post-patch execution against baseline execution.
    """
    passed: bool = Field(
        ...,
        description="True if verification passed with exit code 0 and no sanitizer/runtime errors."
    )
    status: VerificationStatus = Field(
        ...,
        description="Structured verification classification status."
    )
    summary: str = Field(
        ...,
        description="Human-readable summary of the evaluation."
    )
    raw_output: str = Field(
        default="",
        description="Raw output (stdout + stderr) captured during verification."
    )


def evaluate_verification(
    baseline_result: Dict[str, Any],
    post_patch_result: Dict[str, Any]
) -> VerificationResult:
    """
    Evaluates whether the patch successfully resolved the issue by checking:
      1. Exit code is 0.
      2. No AddressSanitizer or UndefinedBehaviorSanitizer signatures exist in stderr/raw_output.
      3. Execution did not hit the 5-second watchdog timeout.
      4. Compares baseline_result vs post_patch_result to detect whether the original
         error was fixed, persisted, or mutated into a new regression.
    """
    raw_output = post_patch_result.get("raw_output") or ""
    stderr = post_patch_result.get("stderr") or ""
    error_msg = post_patch_result.get("error") or ""
    combined_err = f"{raw_output}\n{stderr}\n{error_msg}".strip()

    # 1. Sanitizer Violation Check
    for sig in SANITIZER_SIGNATURES:
        if sig.lower() in combined_err.lower():
            return VerificationResult(
                passed=False,
                status="SANITIZER_ERROR",
                summary=f"Sanitizer violation detected ({sig}): The code caused a memory safety or undefined behavior error.",
                raw_output=combined_err
            )

    # 2. Watchdog Timeout Check
    is_timeout = (
        post_patch_result.get("timeout") is True or
        "[TIMEOUT ERROR]" in combined_err or
        "[COMPILE TIMEOUT]" in combined_err
    )
    if is_timeout:
        return VerificationResult(
            passed=False,
            status="TIMEOUT",
            summary="Watchdog timeout exceeded: Execution exceeded the 5.0 second safety watchdog.",
            raw_output=combined_err
        )

    # 3. Compilation Failure Check
    stage = post_patch_result.get("stage")
    if stage == "compile":
        baseline_stage = baseline_result.get("stage")
        if baseline_stage != "compile":
            # Code previously compiled, but patch broke compilation -> Regression!
            return VerificationResult(
                passed=False,
                status="REGRESSION",
                summary="Regression: The patch broke compilation. Code previously compiled.",
                raw_output=combined_err
            )
        return VerificationResult(
            passed=False,
            status="COMPILE_ERROR",
            summary="Compilation failed after applying patch.",
            raw_output=combined_err
        )

    # 4. Runtime Failure / Non-Zero Exit Code Check
    returncode = post_patch_result.get("returncode", 0 if post_patch_result.get("success") else 1)
    if not post_patch_result.get("success") or returncode != 0:
        baseline_error = str(baseline_result.get("error", "")).strip()
        current_error = str(post_patch_result.get("error", "")).strip()

        # Check for regression (new/different crash signature)
        if baseline_error and current_error and baseline_error != current_error:
            return VerificationResult(
                passed=False,
                status="REGRESSION",
                summary=f"Regression: Bug mutated into a new error:\n{current_error[:120]}",
                raw_output=combined_err
            )

        return VerificationResult(
            passed=False,
            status="RUNTIME_CRASH",
            summary="Runtime crash persisted: The program failed with non-zero exit code.",
            raw_output=combined_err
        )

    # 5. All checks passed cleanly
    return VerificationResult(
        passed=True,
        status="VERIFIED",
        summary="Verification passed cleanly: Program exited 0 with no sanitizer violations or regressions.",
        raw_output=raw_output
    )
