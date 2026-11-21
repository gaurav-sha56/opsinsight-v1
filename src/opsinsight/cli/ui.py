import re
import sys
import time


def stream_text(
    text: str,
    word_delay: float = 0.03,
    indent: str = "   ",
    no_stream: bool = False
) -> None:
    """
    Streams text word-by-word to sys.stdout with natural pacing.
    - Tokenizes text preserving spacing using `re.findall(r"\\S+\\s*", line)`.
    - Flushes sys.stdout on each token.
    - Adds a slightly longer pause (word_delay * 2.5) on sentence-ending tokens ('.', '!', '?').
    - Automatically sets word_delay = 0.0 when not sys.stdout.isatty() or when no_stream is True.
    """
    if no_stream or not sys.stdout.isatty():
        word_delay = 0.0

    lines = text.strip().splitlines()
    for line in lines:
        if indent:
            sys.stdout.write(indent)
            sys.stdout.flush()

        tokens = re.findall(r"\S+\s*", line)
        for token in tokens:
            sys.stdout.write(token)
            sys.stdout.flush()
            if word_delay > 0:
                stripped = token.rstrip()
                if stripped and stripped[-1] in (".", "!", "?"):
                    time.sleep(word_delay * 2.5)
                else:
                    time.sleep(word_delay)
        sys.stdout.write("\n")
        sys.stdout.flush()
