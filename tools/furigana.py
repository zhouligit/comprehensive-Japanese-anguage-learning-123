#!/usr/bin/env python3
"""给课文里的汉字补上假名，写回 data/course.json。"""

import json
import re
from pathlib import Path

from fugashi import Tagger

ROOT = Path(__file__).resolve().parents[1]
COURSE = ROOT / "data" / "course.json"
KANJI = re.compile(r"[\u4e00-\u9fff]")
TAGGER = Tagger()


def hira_char(ch):
    code = ord(ch)
    if 0x30A1 <= code <= 0x30F6:
        return chr(code - 0x60)
    return ch


def hira(text):
    return "".join(hira_char(ch) for ch in text)


def is_kana(ch):
    return "\u3040" <= ch <= "\u30ff" or ch == "ー"


def split_ruby(surface, reading):
    reading = hira(reading or "")
    if not surface or not KANJI.search(surface) or not reading or KANJI.search(reading):
        return [{"t": surface}] if surface else []
    i = 0
    while i < len(surface) and i < len(reading) and is_kana(surface[i]) and hira_char(surface[i]) == reading[i]:
        i += 1
    j = 0
    while (
        j < len(surface) - i
        and j < len(reading) - i
        and is_kana(surface[-1 - j])
        and hira_char(surface[-1 - j]) == reading[-1 - j]
    ):
        j += 1
    pre = surface[:i]
    suf = surface[len(surface) - j:] if j else ""
    mid = surface[i:len(surface) - j if j else len(surface)]
    mid_reading = reading[i:len(reading) - j if j else len(reading)]
    parts = []
    if pre:
        parts.append({"t": pre})
    if mid:
        if KANJI.search(mid) and mid_reading:
            parts.append({"t": mid, "r": mid_reading})
        else:
            parts.append({"t": mid})
    if suf:
        parts.append({"t": suf})
    if "".join(part["t"] for part in parts) != surface:
        return [{"t": surface, "r": reading}]
    return parts


def tokens_of(text):
    parts = []
    for word in TAGGER(text):
        reading = getattr(word.feature, "kana", None) or ""
        parts.extend(split_ruby(word.surface, reading))
    if "".join(part["t"] for part in parts) != text:
        return []
    return parts


def main():
    course = json.loads(COURSE.read_text())
    marked = 0
    lines = 0
    for lesson in course["lessons"]:
        for unit in lesson["units"]:
            for block in unit["blocks"]:
                if block.get("type") != "line" or not block.get("ja"):
                    block.pop("tokens", None)
                    continue
                lines += 1
                tokens = tokens_of(block["ja"])
                if any(token.get("r") for token in tokens):
                    block["tokens"] = tokens
                    marked += 1
                else:
                    block.pop("tokens", None)
    COURSE.write_text(json.dumps(course, ensure_ascii=False, indent=1))
    sample = tokens_of("王さん、昨日の試験はどうでしたか。")
    print("lines", lines, "with furigana", marked)
    print(sample)


if __name__ == "__main__":
    main()
