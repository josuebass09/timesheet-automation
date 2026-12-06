#!/usr/bin/env python3
"""Extract {"note", "skip", "reason"} from `claude -p --output-format json` output on stdin.

Prints the normalised JSON object; exits 1 when the output is unusable.
"""
from __future__ import annotations

import json
import re
import sys


def normalize_lines(note: str) -> str:
    """Trim lines and collapse inner spaces; keep bullets and single blank lines between sections."""
    out = []
    for line in note.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = " ".join(line.split())
        if line or (out and out[-1]):
            out.append(line)
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


def extract(raw: str) -> dict:
    outer = json.loads(raw)
    if isinstance(outer, list):  # stream-style output: take the final result event
        outer = next((e for e in reversed(outer) if isinstance(e, dict) and e.get("type") == "result"), {})
    if outer.get("is_error"):
        raise ValueError(f"claude reported an error: {str(outer.get('result'))[:300]}")
    text = str(outer.get("result", "")).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in result: {text[:300]}")
    inner = json.loads(text[start:end + 1])
    note = normalize_lines(str(inner.get("note", "")))
    skip = bool(inner.get("skip")) or not note
    return {"note": note, "skip": skip, "reason": str(inner.get("reason", "")) or ("empty note" if not note else "")}


def main() -> int:
    try:
        print(json.dumps(extract(sys.stdin.read()), ensure_ascii=False))
        return 0
    except (ValueError, json.JSONDecodeError) as err:
        print(f"parse_note: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
