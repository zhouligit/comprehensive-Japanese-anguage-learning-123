#!/usr/bin/env python3
"""给课文正文里的汉字标上假名，写回 data/course.json 的 tokens。"""

import json
import re
import sys
from pathlib import Path

import pykakasi

ROOT = Path(__file__).resolve().parents[1]
COURSE = ROOT / "data" / "course.json"
VOCAB = ROOT / "data" / "vocab.json"
KANJI = re.compile(r"[\u4e00-\u9fff]")
KANA = re.compile(r"^[\u3040-\u30ffー]+$")
DIGITS = re.compile(r"^[0-9０-９]+")
KKS = pykakasi.kakasi()

# 钟点和分钟按课本的读法，不用通用转换。通用转换会把「8時」读成「とき」、「100分」读成「ふん」。
HOUR_ONES = {0: "れい", 1: "いち", 2: "に", 3: "さん", 4: "よ", 5: "ご", 6: "ろく", 7: "しち", 8: "はち", 9: "く"}
KNUM = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def hira_char(ch):
    code = ord(ch)
    if 0x30A1 <= code <= 0x30F6:
        return chr(code - 0x60)
    return ch


def hira(text):
    return "".join(hira_char(ch) for ch in text or "")


def is_kana(ch):
    return "\u3040" <= ch <= "\u30ff" or ch == "ー"


def norm_digits(text):
    return "".join(chr(ord(ch) - 0xFEE0) if "０" <= ch <= "９" else ch for ch in text)


def hour_reading(n):
    if n < 0 or n > 24:
        return None
    if n < 10:
        return HOUR_ONES[n] + "じ"
    if n < 20:
        tail = "" if n == 10 else HOUR_ONES[n - 10]
        return "じゅう" + tail + "じ"
    tail = "" if n == 20 else HOUR_ONES[n - 20]
    return "にじゅう" + tail + "じ"


def minute_reading(n):
    """0–180 分的读法。个位决定ふん / ぷん，整十和带促音的数字要变音。"""
    if n < 0 or n > 180:
        return None

    def ones_fun(d):
        return {0: "れい", 1: "いち", 2: "に", 3: "さん", 4: "よん", 5: "ご", 6: "ろく", 7: "なな", 8: "はち", 9: "きゅう"}[d]

    def tens_plain(t):
        if t == 1:
            return "じゅう"
        return ones_fun(t) + "じゅう"

    last = n % 10
    if n == 0:
        return "れいふん"
    if n == 100:
        return "ひゃっぷん"
    if n < 10:
        head = {1: "いっ", 6: "ろっ", 8: "はっ"}.get(n, ones_fun(n))
        tail = "ぷん" if n in (1, 3, 4, 6, 8) else "ふん"
        return head + tail
    if n < 100 and last == 0:
        head = {10: "じゅっ", 20: "にじゅっ", 30: "さんじゅっ", 40: "よんじゅっ", 50: "ごじゅっ", 60: "ろくじゅっ", 70: "ななじゅっ", 80: "はちじゅっ", 90: "きゅうじゅっ"}[n]
        return head + "ぷん"
    if n < 100:
        head = tens_plain(n // 10)
        if last in (1, 6, 8):
            head += {1: "いっ", 6: "ろっ", 8: "はっ"}[last]
            return head + "ぷん"
        if last in (3, 4):
            return head + ones_fun(last) + "ぷん"
        return head + ones_fun(last) + "ふん"
    # 101–180：百之后接上面的两位数
    rest = minute_reading(n - 100)
    if rest is None:
        return None
    if n - 100 < 10 and (n - 100) in (1, 6, 8):
        return "ひゃく" + rest
    if (n - 100) % 10 == 0:
        return "ひゃく" + rest
    return "ひゃく" + rest


def person_reading(n):
    if n == 1:
        return "ひとり"
    if n == 2:
        return "ふたり"
    if n < 0 or n > 99:
        return None
    if n == 4:
        return "よにん"
    if n < 10:
        word = {0: "れい", 3: "さん", 5: "ご", 6: "ろく", 7: "しち", 8: "はち", 9: "きゅう"}.get(n)
        if n == 1:
            return "ひとり"
        return (word or "") + "にん" if word else None
    return None


def parse_number(text):
    matched = DIGITS.match(text)
    if matched:
        raw = norm_digits(matched.group(0))
        try:
            return int(raw), matched.group(0)
        except ValueError:
            return None
    # 简单的汉字数字：一、十、十一、二十、二十四
    if not text or text[0] not in KNUM and text[0] != "十" and text[0] != "百":
        return None
    i = 0
    total = 0
    if text[0] == "十":
        total = 10
        i = 1
        if i < len(text) and text[i] in KNUM and KNUM[text[i]] < 10:
            total += KNUM[text[i]]
            i += 1
        return total, text[:i]
    if text[0] == "百":
        return None
    n = KNUM.get(text[0])
    if n is None or n > 9:
        return None
    if len(text) > 1 and text[1] == "十":
        total = n * 10
        i = 2
        if i < len(text) and text[i] in KNUM and KNUM[text[i]] < 10:
            total += KNUM[text[i]]
            i += 1
        return total, text[:i]
    return n, text[0]


def counter_token(text):
    parsed = parse_number(text)
    if not parsed:
        return None
    number, raw = parsed
    rest = text[len(raw):]
    if rest.startswith("時半"):
        reading = hour_reading(number)
        if not reading:
            return None
        return raw + "時半", reading[:-1] + "はん"
    if rest.startswith("時間"):
        reading = hour_reading(number)
        if not reading:
            return None
        return raw + "時間", reading + "かん"
    if rest.startswith("時"):
        reading = hour_reading(number)
        if not reading:
            return None
        return raw + "時", reading
    if rest.startswith("分間"):
        reading = minute_reading(number)
        if not reading:
            return None
        return raw + "分間", reading + "かん"
    if rest.startswith("分"):
        reading = minute_reading(number)
        if not reading:
            return None
        return raw + "分", reading
    if rest.startswith("人"):
        reading = person_reading(number)
        if not reading:
            return None
        return raw + "人", reading
    return None


def load_vocab():
    data = json.loads(VOCAB.read_text())
    counts = {}
    for lesson in data["lessons"]:
        for unit in lesson["units"]:
            for group in unit.get("groups") or []:
                for word in group.get("words") or []:
                    jp = (word.get("jp") or "").strip()
                    reading = hira((word.get("reading") or "").strip())
                    if len(jp) < 2 or not KANJI.search(jp):
                        continue
                    if not reading or not KANA.match(reading):
                        continue
                    if reading == hira(jp):
                        continue
                    counts.setdefault(jp, {})
                    counts[jp][reading] = counts[jp].get(reading, 0) + 1
    vocab = {}
    for jp, readings in counts.items():
        vocab[jp] = max(readings, key=readings.get)
    # 课本里写明的读法，词表没单列或通用转换会读错的
    vocab.setdefault("一人っ子", "ひとりっこ")
    vocab.setdefault("景山公園", "けいざんこうえん")
    return vocab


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
        return [{"t": surface, "r": reading}] if KANJI.search(surface) else [{"t": surface}]
    return parts


def fix_person_kata(parts):
    """「の方です」里的方是かた，不是方向的ほう。"""
    for index, part in enumerate(parts):
        if part.get("t") != "方":
            continue
        prev = "".join(item["t"] for item in parts[:index])
        nxt = "".join(item["t"] for item in parts[index + 1:index + 4])
        if prev.endswith("の") and nxt.startswith(("です", "でし", "は", "も", "、", "。", "？", "?", "！", "!")):
            part["r"] = "かた"
        elif nxt.startswith(("へ", "に")):
            part["r"] = "ほう"
    return parts


def tokens_of(text, vocab):
    parts = []
    i = 0
    longest = max((len(word) for word in vocab), default=2)
    while i < len(text):
        hit = None
        for size in range(min(longest, len(text) - i), 1, -1):
            word = text[i:i + size]
            if word in vocab:
                hit = word
                break
        if hit:
            parts.extend(split_ruby(hit, vocab[hit]))
            i += len(hit)
            continue
        counted = counter_token(text[i:])
        if counted:
            surface, reading = counted
            split_at = 0
            while split_at < len(surface) and not KANJI.search(surface[split_at]):
                split_at += 1
            if split_at and split_at < len(surface):
                parts.append({"t": surface[:split_at]})
                parts.extend(split_ruby(surface[split_at:], reading))
            else:
                parts.extend(split_ruby(surface, reading))
            i += len(surface)
            continue
        converted = KKS.convert(text[i:])
        if not converted:
            parts.append({"t": text[i:]})
            break
        first = converted[0]
        surface = first["orig"]
        if not surface:
            parts.append({"t": text[i:]})
            break
        parts.extend(split_ruby(surface, first.get("hira") or ""))
        i += len(surface)
    if "".join(part["t"] for part in parts) != text:
        return []
    return fix_person_kata(parts)


def is_section(block):
    text = (block.get("text") or "").strip()
    return text.startswith("解说") or text == "练习" or text.startswith("练习")


def main():
    vocab = load_vocab()
    course = json.loads(COURSE.read_text())
    marked = 0
    checked = 0
    samples = []
    for lesson in course["lessons"]:
        for unit in lesson["units"]:
            if unit["id"].startswith("1-") or unit["id"].endswith("goal"):
                continue
            for block in unit["blocks"]:
                if is_section(block):
                    break
                if block.get("type") != "line" or not block.get("ja"):
                    continue
                ja = block["ja"]
                if not KANJI.search(ja) or not re.search(r"[ぁ-んァ-ン]", ja):
                    block.pop("tokens", None)
                    block.pop("speakerTokens", None)
                    continue
                checked += 1
                tokens = tokens_of(ja, vocab)
                speaker = block.get("speaker") or ""
                speaker_tokens = tokens_of(speaker, vocab) if speaker and KANJI.search(speaker) else []
                if any(token.get("r") for token in tokens):
                    block["tokens"] = tokens
                    marked += 1
                else:
                    block.pop("tokens", None)
                if any(token.get("r") for token in speaker_tokens):
                    block["speakerTokens"] = speaker_tokens
                else:
                    block.pop("speakerTokens", None)
                want = (
                    "学部の授業" in ja
                    or ja.startswith("100分")
                    or ja.startswith("朝8時")
                    or "天安門" in ja
                    or "一人っ子" in ja
                    or "漢字は簡単" in ja
                    or "助詞が難しい" in ja
                    or "4時40分" in ja
                    or "90分" in ja
                )
                if want:
                    samples.append((unit["id"], speaker, tokens, speaker_tokens))
    if "--write" not in sys.argv:
        for uid, speaker, tokens, speaker_tokens in samples:
            print(uid, speaker, " ".join(f"{t['t']}({t['r']})" if t.get("r") else t["t"] for t in tokens))
        print("would mark", marked, "of", checked)
        return
    text = json.dumps(course, ensure_ascii=False, indent=1)
    if not text.endswith("\n"):
        text += "\n"
    COURSE.write_text(text)
    print("lines", checked, "with furigana", marked)


if __name__ == "__main__":
    main()
