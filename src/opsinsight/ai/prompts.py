import json
from typing import List, Dict, Any, Optional
from opsinsight.ai.schemas import PatchProposal


def get_prompt(error_text: str) -> str:
    """Generates the debugging and code-analysis prompt for the LLM Brain."""
    prompt = f"""
    You are an encouraging, friendly programming tutor for a beginner coder.

    Your user just ran their code and it crashed with the following error/output:
    ---
    {error_text}
    ---

    Your task:
    1. Provide a VERY clear, beginner-friendly explanation of why it broke. Scale your explanation to the complexity of the bug (e.g., 1 sentence for a missing semicolon).
    2. IMMEDIATELY call your tools to fix the issue! Do NOT ask the user for permission in your text response.
    3. If the error traceback contains the file name, use the `open_file` tool to read the code, formulate a fix, and then use the `write_file` tool to apply it.
    4. You must actively attempt to use your tools to fix the code on every single error unless you literally do not know the file name.
    """
    return prompt


def get_patch_system_prompt() -> str:
    """System prompt enforcing strict PatchProposal JSON output with beginner-friendly explanations."""
    return (
        "You are an expert programming mentor and automated debugger for beginner programmers.\n"
        "Your task is to analyze code crashes/errors and generate a targeted PatchProposal.\n\n"
        "Rules for Explanations (Strict):\n"
        "- 'what_went_wrong': Plain-English summary of the error/crash without heavy jargon so a complete beginner understands.\n"
        "- 'why_it_happened': Step-by-step breakdown of how the user's code caused the crash or bug.\n"
        "- 'how_the_fix_works': Clear explanation of how your targeted patch resolves the bug safely.\n\n"
        "Rules for Code Edits (Strict):\n"
        "- 'file_path': Relative path to the target file.\n"
        "- 'search_block': EXACT verbatim snippet from the current file to replace. Must match indentation, whitespace, and newlines exactly and appear uniquely in the file.\n"
        "- 'replace_block': Exact replacement code to insert.\n"
        "- Never return full-file rewrites unless the file has only 1-2 lines. Keep edits minimal, precise, and targeted.\n"
        "- 'confidence': Float between 0.0 and 1.0 indicating your confidence in this fix.\n\n"
        "Respond ONLY with valid JSON conforming to the PatchProposal schema."
    )


def get_patch_messages(
    error_message: str,
    file_path: str,
    file_content: str,
    retry_feedback: Optional[str] = None
) -> List[Dict[str, str]]:
    """Constructs prompt messages for generating a PatchProposal, including retry feedback if present."""
    system_prompt = get_patch_system_prompt()

    user_prompt_lines = [
        f"The program encountered an error during execution.",
        f"\nFile: {file_path}",
        f"--- Current File Content ---",
        file_content,
        f"--- Error / Crash Output ---",
        error_message,
        "-----------------------------"
    ]

    if retry_feedback:
        user_prompt_lines.extend([
            "\n⚠️ PREVIOUS ATTEMPT FAILED VERIFICATION / APPLICATION:",
            retry_feedback,
            "Please fix the issues noted above and generate a revised, corrected PatchProposal."
        ])

    user_prompt = "\n".join(user_prompt_lines)

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ]
