"""The `-word-` redaction rule for it's still love after all.

A word (or several) wrapped in hyphens is redacted: replaced, character for
character, with U+2588 FULL BLOCK. It is a *true* redaction -- the text is
gone, not hidden -- so it has to happen before anything is committed (this
repo is public, and Pages serves demo/ as-is). See scripts/seal-letters.py
for when that happens to the owner's letters; the letters Worker applies the
same rule to visitors' letters before they reach the database.

The rule:
  - opens with "-" at the start of a line, or after whitespace or opening
    punctuation -- never straight after a letter, digit, "-" or "\\"
  - the inside does not begin or end with a space, and stays on one line
  - closes with "-" followed by whitespace, punctuation or the end
  - "\\-" keeps a literal hyphen

So `-you-`, `-'you'-` and `-it was fine-` are redacted; `self-aware`, `x-ray`,
`a - b`, `--`, `- list item` and `-5 to -3` are not.

scripts/redaction-cases.tsv holds the cases both implementations (this one
and the Worker's) are tested against, so the two can't drift apart.
"""

from __future__ import annotations

import re

BLOCK = "█"

PATTERN = re.compile(
    r"(?<![\w\\-])"           # not glued to a word, a hyphen or an escape
    r"-(?=[^\s-])"            # the opening hyphen, then a non-space at once
    r"([^\n]*?[^\s\\-]|[^\s\\-])"  # the redacted text, one line, no edge spaces
    r"-(?![\w-])"             # the closing hyphen, not glued to a word
)


def seal(text: str) -> str:
    """Every `-word-` in text, replaced by blocks of the same length."""
    return PATTERN.sub(lambda m: BLOCK * len(m.group(1)), text)


def unsealed(text: str) -> list[str]:
    """The `-word-` spans still in text (empty if it is fully sealed)."""
    return [m.group(0) for m in PATTERN.finditer(text)]
