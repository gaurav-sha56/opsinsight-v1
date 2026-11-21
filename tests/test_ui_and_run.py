import io
import sys
import os
import pytest
from unittest.mock import patch, MagicMock

from opsinsight.cli.ui import stream_text
from opsinsight.patcher.diff_engine import display_patch_proposal
from opsinsight.ai.schemas import PatchProposal, ErrorExplanation, CodeEdit
from opsinsight.cli.main import main, handle_run


class TestStreamText:
    """Tests for word-by-word streaming in opsinsight.cli.ui."""

    def test_stream_text_tokenization_and_indentation(self):
        buf = io.StringIO()
        with patch("sys.stdout", buf):
            stream_text("The quick brown fox jumps.", word_delay=0.0, indent="   ", no_stream=True)

        assert buf.getvalue() == "   The quick brown fox jumps.\n"

    def test_stream_text_multiline_indentation(self):
        buf = io.StringIO()
        text = "Line one.\nLine two!"
        with patch("sys.stdout", buf):
            stream_text(text, word_delay=0.0, indent=">> ", no_stream=True)

        assert buf.getvalue() == ">> Line one.\n>> Line two!\n"

    def test_stream_text_natural_pauses_on_punctuation(self):
        buf = io.StringIO()
        sleep_calls = []

        with patch("sys.stdout", buf), \
             patch("sys.stdout.isatty", return_value=True), \
             patch("time.sleep", side_effect=lambda s: sleep_calls.append(s)):

            stream_text("Hello world! How are you? Fine.", word_delay=0.02, indent="", no_stream=False)

        # Sentence-ending tokens ('world!', 'you?', 'Fine.') should have delay * 2.5 = 0.05
        # Regular tokens ('Hello ', 'How ', 'are ') should have delay = 0.02
        assert 0.05 in sleep_calls
        assert 0.02 in sleep_calls

    def test_stream_text_no_stream_disables_sleep(self):
        buf = io.StringIO()
        sleep_calls = []

        with patch("sys.stdout", buf), \
             patch("sys.stdout.isatty", return_value=True), \
             patch("time.sleep", side_effect=lambda s: sleep_calls.append(s)):

            stream_text("No streaming allowed.", word_delay=0.05, no_stream=True)

        assert len(sleep_calls) == 0
        assert "No streaming allowed." in buf.getvalue()

    def test_stream_text_non_tty_disables_sleep(self):
        buf = io.StringIO()
        sleep_calls = []

        with patch("sys.stdout", buf), \
             patch("sys.stdout.isatty", return_value=False), \
             patch("time.sleep", side_effect=lambda s: sleep_calls.append(s)):

            stream_text("Piped output without sleep.", word_delay=0.05, no_stream=False)

        assert len(sleep_calls) == 0
        assert "Piped output without sleep." in buf.getvalue()


class TestDisplayPatchProposalStreaming:
    """Tests for display_patch_proposal streaming behavior and instantaneous diff display."""

    def test_display_patch_proposal_invokes_stream_text(self):
        proposal = PatchProposal(
            explanation=ErrorExplanation(
                what_went_wrong="Null dereference.",
                why_it_happened="Pointer ptr was nullptr.",
                how_the_fix_works="Initialized pointer."
            ),
            confidence=0.9,
            edits=[CodeEdit(file_path="test.cpp", search_block="int* p;", replace_block="int* p = nullptr;")]
        )
        diff_map = {
            "test.cpp": "--- a/test.cpp\n+++ b/test.cpp\n@@ -1 +1 @@\n-int* p;\n+int* p = nullptr;\n"
        }

        buf = io.StringIO()
        with patch("sys.stdout", buf), \
             patch("opsinsight.cli.ui.stream_text") as mock_stream:

            display_patch_proposal(proposal, diff_map, no_stream=True)

            # stream_text must be called 3 times (for what_went_wrong, why_it_happened, how_the_fix_works)
            assert mock_stream.call_count == 3
            calls = [c[0][0] for c in mock_stream.call_args_list]
            assert "Null dereference." in calls
            assert "Pointer ptr was nullptr." in calls
            assert "Initialized pointer." in calls

        output = buf.getvalue()
        # Diff and headers must still be printed
        assert "PROPOSED UNIFIED DIFF" in output
        assert "test.cpp" in output


class TestOpsRunSubcommand:
    """Tests for the `ops run <filename>` CLI subcommand and flags."""

    def test_ops_run_success(self, monkeypatch, tmp_path):
        dummy_file = tmp_path / "hello.py"
        dummy_file.write_text("print('hello')")
        monkeypatch.setattr(sys, "argv", ["ops", "run", str(dummy_file)])

        mock_config = {
            "OPS_PROVIDER": ("openai", "global"),
            "OPS_API_KEY": ("sk-test-key", "global")
        }

        with patch("opsinsight.cli.main.load_merged_config", return_value=mock_config), \
             patch("opsinsight.cli.main.time.sleep"), \
             patch("opsinsight.cli.main.run_program", return_value={"success": True}) as mock_run:

            stdout_capture = io.StringIO()
            with patch("sys.stdout", stdout_capture):
                main()

            mock_run.assert_called_once()
            call_kwargs = mock_run.call_args[1]
            assert call_kwargs.get("extra_args") is None

    def test_ops_run_with_extra_args_and_flags(self, monkeypatch, tmp_path):
        dummy_file = tmp_path / "script.py"
        dummy_file.write_text("import sys\nprint(sys.argv)")
        monkeypatch.setattr(
            sys, "argv",
            ["ops", "run", str(dummy_file), "arg1", "arg2", "--auto-approve", "--no-stream"]
        )

        mock_config = {
            "OPS_PROVIDER": ("openai", "global"),
            "OPS_API_KEY": ("sk-test-key", "global")
        }

        with patch("opsinsight.cli.main.load_merged_config", return_value=mock_config), \
             patch("opsinsight.cli.main.time.sleep"), \
             patch("opsinsight.cli.main.run_program", return_value={"success": True}) as mock_run:

            stdout_capture = io.StringIO()
            with patch("sys.stdout", stdout_capture):
                main()

            mock_run.assert_called_once()
            call_kwargs = mock_run.call_args[1]
            assert call_kwargs.get("extra_args") == ["arg1", "arg2"]

    def test_ops_run_missing_filename(self, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["ops", "run", "--auto-approve"])

        stdout_capture = io.StringIO()
        with patch("sys.stdout", stdout_capture):
            main()

        output = stdout_capture.getvalue()
        assert "Missing target file to run" in output
        assert "Usage: ops run <filename>" in output

    def test_ops_run_nonexistent_file(self, monkeypatch, tmp_path):
        missing = str(tmp_path / "missing.py")
        monkeypatch.setattr(sys, "argv", ["ops", "run", missing])

        stdout_capture = io.StringIO()
        with patch("sys.stdout", stdout_capture):
            main()

        output = stdout_capture.getvalue()
        assert "❌ Error: File" in output
        assert "not found" in output

    def test_ops_run_failure_triggers_patch_workflow(self, monkeypatch, tmp_path):
        target = tmp_path / "bad.py"
        target.write_text("x = 1 / 0\n")
        monkeypatch.setattr(sys, "argv", ["ops", "run", str(target), "--auto-approve", "--no-stream"])

        mock_config = {
            "OPS_PROVIDER": ("gemini", "global"),
            "OPS_API_KEY": ("gemini-key", "global")
        }

        with patch("opsinsight.cli.main.load_merged_config", return_value=mock_config), \
             patch("opsinsight.cli.main.time.sleep"), \
             patch("opsinsight.cli.main.run_program", return_value={"success": False, "error": "ZeroDivisionError"}), \
             patch("opsinsight.cli.commands.run_patch_workflow") as mock_workflow:

            stdout_capture = io.StringIO()
            with patch("sys.stdout", stdout_capture):
                main()

            mock_workflow.assert_called_once()
            _, kwargs = mock_workflow.call_args
            assert kwargs.get("auto_approve") is True
            assert kwargs.get("no_stream") is True
            assert kwargs.get("file_name") == str(target)
            assert "Error detected!. Analyzing with OpsInsight..." in stdout_capture.getvalue()

    def test_main_usage_includes_ops_run(self, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["ops"])
        stdout_capture = io.StringIO()
        with patch("sys.stdout", stdout_capture):
            main()

        output = stdout_capture.getvalue()
        assert "Usage: ops run <file>" in output
        assert "Usage: ops <file>" in output
