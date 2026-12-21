from __future__ import annotations

import re


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    compact = re.sub(r"\s+", " ", text).strip()
    latin = sum(ch.isascii() and ch.isalnum() for ch in compact)
    cjk = sum("\u4e00" <= ch <= "\u9fff" for ch in compact)
    other = max(0, len(compact) - latin - cjk)
    return max(1, round(latin / 4 + cjk / 1.8 + other / 3))
