#!/usr/bin/env python3
"""Seal the owner's letters: drafts in, redacted letters out.

Write letters in demo/letters/drafts/ (gitignored -- it never leaves this
machine), with `-word-` wherever something should be redacted. `make seal`
copies each draft to demo/letters/<same name>, every `-word-` replaced by
blocks of the same length. The sealed copy is what gets committed and built;
the original words exist only in the draft.

Re-run it after editing a draft: the sealed copy is overwritten. A sealed
letter with no draft is left alone. See scripts/letters_redact.py for the rule.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from letters_redact import PATTERN, seal  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LETTERS = ROOT / "demo" / "letters"
DRAFTS = LETTERS / "drafts"


def main() -> None:
    drafts = sorted(p for p in DRAFTS.glob("*.md") if not p.name.startswith("_"))
    if not drafts:
        print(f"seal: no drafts in {DRAFTS.relative_to(ROOT)}/")
        return
    for draft in drafts:
        text = draft.read_text(encoding="utf-8")
        sealed = seal(text)
        out = LETTERS / draft.name
        changed = not out.exists() or out.read_text(encoding="utf-8") != sealed
        if changed:
            out.write_text(sealed, encoding="utf-8")
        spans = len(PATTERN.findall(text))
        print(f"seal: {draft.name} -> {out.relative_to(ROOT)}"
              f"{'' if changed else ' (unchanged)'}, {spans} redaction(s)")


if __name__ == "__main__":
    main()
