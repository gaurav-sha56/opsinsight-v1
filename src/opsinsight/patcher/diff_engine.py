import difflib
import os
import sys
from typing import Dict, List, Tuple, Callable, Optional
from opsinsight.ai.schemas import PatchProposal, CodeEdit


class PatchMatchError(Exception):
    """
    Raised when a proposed search_block is missing or ambiguous (matches multiple times)
    within the target file content, without modifying disk.
    """
    pass


def apply_edits_to_content(content: str, edits: List[CodeEdit], file_path: str) -> str:
    """
    Applies a list of CodeEdit objects sequentially to the provided file content in memory.
    Raises PatchMatchError if search_block is missing or non-unique.
    """
    current_content = content
    for idx, edit in enumerate(edits):
        search = edit.search_block
        replace = edit.replace_block

        if search not in current_content:
            raise PatchMatchError(
                f"Search block #{idx + 1} not found in file '{file_path}'.\n"
                f"Target search block:\n---\n{search}\n---"
            )

        match_count = current_content.count(search)
        if match_count > 1:
            raise PatchMatchError(
                f"Ambiguous search block #{idx + 1} in file '{file_path}': matched {match_count} times.\n"
                f"Target search block must be unique:\n---\n{search}\n---"
            )

        current_content = current_content.replace(search, replace, 1)

    return current_content


def compute_candidate_files(
    proposal: PatchProposal,
    read_file_fn: Optional[Callable[[str], str]] = None
) -> Dict[str, Tuple[str, str]]:
    """
    Computes the in-memory candidate file content for each file touched by proposal.edits.
    Returns a dictionary mapping:
        file_path -> (original_content, candidate_content)
    Raises PatchMatchError if any search_block is missing or ambiguous. Disk is never touched.
    """
    if read_file_fn is None:
        def default_read(path: str) -> str:
            if not os.path.exists(path):
                raise PatchMatchError(f"Target file does not exist: '{path}'")
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        read_file_fn = default_read

    # Group edits by target file
    edits_by_file: Dict[str, List[CodeEdit]] = {}
    for edit in proposal.edits:
        norm_path = os.path.normpath(edit.file_path)
        edits_by_file.setdefault(norm_path, []).append(edit)

    results: Dict[str, Tuple[str, str]] = {}
    for file_path, edits in edits_by_file.items():
        original_content = read_file_fn(file_path)
        candidate_content = apply_edits_to_content(original_content, edits, file_path)
        results[file_path] = (original_content, candidate_content)

    return results


def compute_unified_diff(original_content: str, candidate_content: str, file_path: str) -> str:
    """
    Generates a standard unified diff between original_content and candidate_content.
    """
    orig_lines = original_content.splitlines(keepends=True)
    cand_lines = candidate_content.splitlines(keepends=True)

    # Ensure last line ends with newline for clean diff display
    if orig_lines and not orig_lines[-1].endswith("\n"):
        orig_lines[-1] = orig_lines[-1] + "\n"
    if cand_lines and not cand_lines[-1].endswith("\n"):
        cand_lines[-1] = cand_lines[-1] + "\n"

    diff = difflib.unified_diff(
        orig_lines,
        cand_lines,
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}"
    )
    return "".join(diff)


def _colorize_diff(diff_text: str) -> str:
    """Applies ANSI terminal colors to unified diff output."""
    colorized_lines = []
    # ANSI color codes
    COLOR_RESET = "\033[0m"
    COLOR_RED = "\033[91m"
    COLOR_GREEN = "\033[92m"
    COLOR_CYAN = "\033[96m"
    COLOR_BOLD = "\033[1m"

    for line in diff_text.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            colorized_lines.append(f"{COLOR_BOLD}{line}{COLOR_RESET}")
        elif line.startswith("+"):
            colorized_lines.append(f"{COLOR_GREEN}{line}{COLOR_RESET}")
        elif line.startswith("-"):
            colorized_lines.append(f"{COLOR_RED}{line}{COLOR_RESET}")
        elif line.startswith("@@"):
            colorized_lines.append(f"{COLOR_CYAN}{line}{COLOR_RESET}")
        else:
            colorized_lines.append(line)
    return "\n".join(colorized_lines)


def render_patch_panel(proposal: PatchProposal, diff_map: Dict[str, str]) -> str:
    """
    Renders a clean, structured terminal panel displaying:
      1. What Went Wrong (proposal.explanation.what_went_wrong)
      2. Why It Happened (proposal.explanation.why_it_happened)
      3. How This Fix Works (proposal.explanation.how_the_fix_works)
      4. Proposed Unified Diff (syntax-highlighted diff preview)
    """
    COLOR_RESET = "\033[0m"
    COLOR_BOLD = "\033[1m"
    COLOR_CYAN = "\033[96m"
    COLOR_YELLOW = "\033[93m"
    COLOR_GREEN = "\033[92m"

    width = 76
    sep_line = "═" * width
    thin_sep = "─" * width

    panel_lines = []
    panel_lines.append(f"\n{COLOR_CYAN}{sep_line}{COLOR_RESET}")
    panel_lines.append(f"{COLOR_BOLD}{COLOR_CYAN}  🛠️  OpsInsight Patch Proposal  (Confidence: {proposal.confidence * 100:.0f}%){COLOR_RESET}")
    panel_lines.append(f"{COLOR_CYAN}{sep_line}{COLOR_RESET}")

    # 1. What Went Wrong
    panel_lines.append(f"\n{COLOR_BOLD}{COLOR_YELLOW}🔍 1. WHAT WENT WRONG:{COLOR_RESET}")
    for line in proposal.explanation.what_went_wrong.strip().splitlines():
        panel_lines.append(f"   {line}")

    # 2. Why It Happened
    panel_lines.append(f"\n{COLOR_BOLD}{COLOR_YELLOW}💡 2. WHY IT HAPPENED:{COLOR_RESET}")
    for line in proposal.explanation.why_it_happened.strip().splitlines():
        panel_lines.append(f"   {line}")

    # 3. How The Fix Works
    panel_lines.append(f"\n{COLOR_BOLD}{COLOR_GREEN}🔧 3. HOW THIS FIX WORKS:{COLOR_RESET}")
    for line in proposal.explanation.how_the_fix_works.strip().splitlines():
        panel_lines.append(f"   {line}")

    # 4. Proposed Unified Diff
    panel_lines.append(f"\n{COLOR_BOLD}{COLOR_CYAN}📝 4. PROPOSED UNIFIED DIFF:{COLOR_RESET}")
    panel_lines.append(f"{thin_sep}")

    if not diff_map:
        panel_lines.append("   (No code edits in proposal)")
    else:
        for file_path, diff_str in diff_map.items():
            panel_lines.append(f"File: {COLOR_BOLD}{file_path}{COLOR_RESET}")
            if diff_str.strip():
                panel_lines.append(_colorize_diff(diff_str))
            else:
                panel_lines.append("   (No changes detected)")
            panel_lines.append(f"{thin_sep}")

    panel_lines.append(f"{COLOR_CYAN}{sep_line}{COLOR_RESET}\n")
    return "\n".join(panel_lines)


def display_patch_proposal(
    proposal: PatchProposal,
    diff_map: Dict[str, str],
    no_stream: bool = False,
    word_delay: float = 0.03
) -> None:
    """
    Renders and displays the patch proposal:
    - Streams the 3 explanation sections word-by-word via stream_text for typewriter live output.
    - Prints the unified diff block instantaneously so diff alignment remains crisp.
    """
    from opsinsight.cli.ui import stream_text

    COLOR_RESET = "\033[0m"
    COLOR_BOLD = "\033[1m"
    COLOR_CYAN = "\033[96m"
    COLOR_YELLOW = "\033[93m"
    COLOR_GREEN = "\033[92m"

    width = 76
    sep_line = "═" * width
    thin_sep = "─" * width

    # Top header block (instantaneous)
    print(f"\n{COLOR_CYAN}{sep_line}{COLOR_RESET}")
    print(f"{COLOR_BOLD}{COLOR_CYAN}  🛠️  OpsInsight Patch Proposal  (Confidence: {proposal.confidence * 100:.0f}%){COLOR_RESET}")
    print(f"{COLOR_CYAN}{sep_line}{COLOR_RESET}")

    # 1. What Went Wrong (streamed)
    print(f"\n{COLOR_BOLD}{COLOR_YELLOW}🔍 1. WHAT WENT WRONG:{COLOR_RESET}")
    stream_text(proposal.explanation.what_went_wrong, word_delay=word_delay, indent="   ", no_stream=no_stream)

    # 2. Why It Happened (streamed)
    print(f"\n{COLOR_BOLD}{COLOR_YELLOW}💡 2. WHY IT HAPPENED:{COLOR_RESET}")
    stream_text(proposal.explanation.why_it_happened, word_delay=word_delay, indent="   ", no_stream=no_stream)

    # 3. How This Fix Works (streamed)
    print(f"\n{COLOR_BOLD}{COLOR_GREEN}🔧 3. HOW THIS FIX WORKS:{COLOR_RESET}")
    stream_text(proposal.explanation.how_the_fix_works, word_delay=word_delay, indent="   ", no_stream=no_stream)

    # 4. Proposed Unified Diff (instantaneous)
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}📝 4. PROPOSED UNIFIED DIFF:{COLOR_RESET}")
    print(f"{thin_sep}")
    if not diff_map:
        print("   (No code edits in proposal)")
    else:
        for file_path, diff_str in diff_map.items():
            print(f"File: {COLOR_BOLD}{file_path}{COLOR_RESET}")
            if diff_str.strip():
                print(_colorize_diff(diff_str))
            else:
                print("   (No changes detected)")
            print(f"{thin_sep}")

    print(f"{COLOR_CYAN}{sep_line}{COLOR_RESET}\n")
