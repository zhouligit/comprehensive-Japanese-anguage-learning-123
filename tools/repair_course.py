#!/usr/bin/env python3
"""修好课文里被 OCR 粘在一起、或被换行拆开的句子和例词。"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COURSE = ROOT / "data" / "course.json"

ACCENT = r"[⓪①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳◎®]"
ACCENT_TAIL = rf"(?:{ACCENT}|[0-9Oo〇])(?:\s*[-－−–—]\s*(?:{ACCENT}|[0-9]))*"
KANA = r"[ぁ-んァ-ヶー・]"
HAN = r"[\u4e00-\u9fff]"


def clean_accent(raw: str) -> str:
    text = (raw or "").strip()
    text = text.replace("®", "③").replace("€", "③").replace("＠", "⓪").replace("@", "⓪")
    text = re.sub(r"も\s*3\b", "③", text)
    text = re.sub(r"(?<![0-9①-⑩])3{1,2}$", "③", text)
    text = re.sub(rf"^[^①-⑩⓪◎0-9]*$", "", text)  # noop safety
    text = re.sub(r"\s+", "", text)
    # keep only accent-looking suffix
    matched = re.fullmatch(rf"((?:{ACCENT}|[0-9])(?:[-－−–—]?(?:{ACCENT}|[0-9]))*)", text)
    if matched:
        return matched.group(1).replace("1", "①").replace("2", "②").replace("3", "③").replace("4", "④").replace("0", "⓪")
    # normalize leading arabic digit accents like ③3 → ③
    text = re.sub(r"([①②③④⑤⑥⑦⑧⑨⑩⓪])[0-9]+$", r"\1", text)
    text = text.replace("（2", "②").replace("(2", "②")
    return text


def split_pron_chunk(text: str) -> list[tuple[str, str, str]]:
    """把『7時しちじ②8時はちじ②』拆成若干（表面, 读音, 声调）。"""
    raw = re.sub(r"\s+", "", text or "")
    raw = raw.replace("：", "").replace(":", "")
    if not raw:
        return []
    # already 漢字（かな）accent
    ready = re.fullmatch(
        rf"((?:[0-9０-９]+|[一-龥々]+)+)[（(]({KANA}+)[）)]({ACCENT_TAIL})?",
        raw,
    )
    if ready:
        return [(ready.group(1), ready.group(2), clean_accent(ready.group(3) or ""))]

    parts: list[tuple[str, str, str]] = []
    pattern = re.compile(
        rf"((?:[0-9０-９]+|[一-龥々]+)(?:時半|時間半|時間|時|分|曜日|年生|年|月|日|コマ)?)"
        rf"({KANA}+)"
        rf"({ACCENT_TAIL})?"
        rf"(?:[/／]({KANA}+)({ACCENT_TAIL})?)?"
    )
    pos = 0
    for match in pattern.finditer(raw):
        if match.start() > pos:
            # leftover junk before this entry
            gap = raw[pos:match.start()]
            if re.search(r"[ぁ-んァ-ヶ一-龥0-9]", gap):
                return []  # cannot safely parse
        surface, reading, accent = match.group(1), match.group(2), match.group(3) or ""
        alt_reading, alt_accent = match.group(4), match.group(5) or ""
        reading = reading.replace("（", "").replace("）", "")
        item_accent = clean_accent(accent)
        if alt_reading:
            alt = clean_accent(alt_accent)
            item_accent = f"{item_accent}/{alt}" if item_accent and alt else (item_accent or alt)
            reading = f"{reading}/{alt_reading}"
        parts.append((surface, reading, item_accent))
        pos = match.end()
    if not parts or pos < len(raw) - 1:
        # try looser: 漢字+かな+accent repeated without clear surface digits
        loose = re.findall(
            rf"((?:[0-9０-９]+|[一-龥々])+(?:時半|時間半|時間|時|分|曜日)?{KANA}+{ACCENT_TAIL}?)",
            raw,
        )
        if len(loose) >= 2:
            out = []
            for chunk in loose:
                got = split_pron_chunk(chunk)
                if len(got) != 1:
                    return []
                out.extend(got)
            return out
        return []
    return parts


def format_pron(surface: str, reading: str, accent: str) -> str:
    readings = [part for part in reading.split("/") if part]
    if len(readings) > 1 and "/" in (accent or ""):
        accents = accent.split("/")
        bits = []
        for index, kana in enumerate(readings):
            mark = accents[index] if index < len(accents) else (accents[-1] if accents else "")
            bits.append(f"{surface}（{kana}）{mark}" if index == 0 else f"（{kana}）{mark}")
        # first surface once: 14時（じゅうよじ）③／（じゅう・よじ）①-①
        first = f"{surface}（{readings[0]}）{accents[0] if accents else ''}"
        rest = []
        for index, kana in enumerate(readings[1:], 1):
            mark = accents[index] if index < len(accents) else ""
            rest.append(f"（{kana}）{mark}")
        return first + ("／" + "／".join(rest) if rest else "")
    if len(readings) > 1:
        body = f"{surface}（{readings[0]}）"
        body += "／" + "／".join(f"（{kana}）" for kana in readings[1:])
        return body + (accent or "")
    return f"{surface}（{reading}）{accent or ''}"


def is_pron_line(block: dict) -> bool:
    if block.get("type") != "line":
        return False
    ja = block.get("ja") or ""
    if "。" in ja or "？" in ja or "?" in ja:
        return False
    if block.get("speaker") in ("意文", "意火", "意义", "意義", "意必"):
        return False
    if re.search(rf"{ACCENT}|時|分|曜|年生", ja) and re.search(r"[ぁ-んァ-ヶ]", ja):
        return True
    if re.fullmatch(rf".{{0,18}}{KANA}+{ACCENT_TAIL}", re.sub(r"\s+", "", ja)):
        return True
    return False


def normalize_pron_block(block: dict) -> list[dict]:
    ja = block.get("ja") or ""
    speaker = block.get("speaker") or ""
    # speaker misread as label: 7時 / 疑向司
    prefix = ""
    if speaker and re.fullmatch(r"[0-9０-９]+時半?|[0-9０-９]+分|疑[问問同河向][词詞司洞]?", speaker):
        if speaker.startswith("疑"):
            prefix = "疑问词："
        else:
            ja = speaker + ja
        speaker = ""
    text = prefix + ja
    text = text.replace("疑向司", "疑问词").replace("疑同司", "疑问词").replace("疑河洞", "疑问词").replace("疑同：", "疑问词：")
    text = re.sub(r"疑问词：：+", "疑问词：", text)
    text = re.sub(r"疑问词：\s*", "疑问词：", text)

    label = ""
    if text.startswith("疑问词："):
        label = "疑问词："
        text = text[len("疑问词：") :]

    # sentence note glued after accent: …①-（2「～時間」…
    note = ""
    cut = re.search(r"[「『].*一律", text)
    if cut:
        note = text[cut.start() :]
        text = text[: cut.start()]
        # incomplete accent before quote
        text = re.sub(r"①-\(?$|①-$", "①-②", text)

    chunks = split_pron_chunk(text)
    if not chunks:
        # いちじはん② alone after body "1时半"
        alone = re.fullmatch(rf"({KANA}+)({ACCENT_TAIL})?", re.sub(r"\s+", "", text))
        if alone:
            block = {
                "type": "line",
                "speaker": "",
                "ja": f"（{alone.group(1)}）{clean_accent(alone.group(2) or '')}",
                "note": "",
            }
            return [block]
        return [block]

    out = []
    for surface, reading, accent in chunks:
        ja = format_pron(surface, reading, accent)
        if label:
            ja = label + ja
            label = ""
        out.append({"type": "line", "speaker": "", "ja": ja, "note": ""})
    if note:
        note = note.replace("速成", "读成").replace("漢成", "读成")
        note = re.sub(r"し3し型|し3型", "③型", note)
        out.append({"type": "body", "text": note, "level": 0})
    return out


def looks_like_example(text: str) -> bool:
    return bool(re.match(r"^（\d+）|^\(\d+\)", text or ""))


def join_wraps(blocks: list[dict]) -> list[dict]:
    """只接编号例句被翻页/换行切开的后半截，不动五十音表和活用表。"""
    out: list[dict] = []
    index = 0
    while index < len(blocks):
        block = dict(blocks[index])
        while index + 1 < len(blocks):
            nxt = blocks[index + 1]
            left = block.get("ja") if block.get("type") == "line" else block.get("text")
            right = nxt.get("ja") if nxt.get("type") == "line" else nxt.get("text")
            if not left or not right:
                break
            if not looks_like_example(left):
                break
            if re.search(r"[。！？!?]$", left):
                break
            if looks_like_example(right) or re.match(r"^(解说|练习|ユニット|\d+\.)", right):
                break
            if len(right) > 48:
                break
            if not re.match(r"^[ぁ-んァ-ヶーはがをにでとへもやからまでです。、）)]", right):
                break
            if block.get("type") == "body" and nxt.get("type") == "line":
                ja = re.sub(r"\s+", "", left + right)
                tr = (block.get("tr") or "") + (nxt.get("tr") or "")
                block = {"type": "line", "speaker": "", "ja": ja, "note": "", **({"tr": tr} if tr else {})}
            elif block.get("type") == "line" and nxt.get("type") in ("line", "body"):
                block["ja"] = (block.get("ja") or "") + re.sub(r"^\s+", "", right)
                if nxt.get("tr"):
                    block["tr"] = (block.get("tr") or "") + nxt.get("tr")
                block.pop("tokens", None)
                block.pop("speakerTokens", None)
            else:
                break
            index += 1
        if block.get("type") == "body":
            text = block.get("text") or ""
            if looks_like_example(text) and len(re.findall(r"[ぁ-んァ-ヶ]", text)) >= 4:
                block = {
                    "type": "line",
                    "speaker": "",
                    "ja": re.sub(r"\s+", "", text),
                    "note": "",
                    **({"tr": block["tr"]} if block.get("tr") else {}),
                }
        out.append(block)
        index += 1
    return out


def polish_notes(blocks: list[dict]) -> list[dict]:
    out = []
    for block in blocks:
        if block.get("type") == "body" and block.get("text"):
            text = block["text"]
            text = text.replace("速成", "读成").replace("漢成", "读成").replace("一律速成", "一律读成")
            text = re.sub(r"し3し型|し3型", "③型", text)
            text = text.replace("（し3し型。", "③型。").replace("（し③型。", "③型。")
            block = {**block, "text": text}
        out.append(block)
    return out


def repair_blocks(blocks: list[dict]) -> list[dict]:
    blocks = join_wraps(blocks)
    rebuilt: list[dict] = []
    for block in blocks:
        if is_pron_line(block):
            rebuilt.extend(normalize_pron_block(block))
        else:
            rebuilt.append(block)
    # second pass: join again after pron split created note bodies
    return polish_notes(join_wraps(rebuilt))


# 书上第3课单元2语音表（OCR 粘连严重时用这份替换）
VOICE_3_2 = [
    {"type": "title", "text": "解说·语音"},
    {"type": "head", "text": "1.～時"},
    *[{"type": "line", "speaker": "", "ja": ja, "note": ""} for ja in [
        "1時（いちじ）②", "2時（にじ）①", "3時（さんじ）①", "4時（よじ）①",
        "5時（ごじ）①", "6時（ろくじ）②", "7時（しちじ）②", "8時（はちじ）②",
        "9時（くじ）①", "10時（じゅうじ）①", "11時（じゅういちじ）④", "12時（じゅうにじ）③",
        "13時（じゅうさんじ）③", "14時（じゅうよじ）③／（じゅう・よじ）①-①",
        "15時（じゅうごじ）①／（じゅうごじ）③", "16時（じゅうろくじ）④",
        "17時（じゅうしちじ）④／（じゅうななじ）④", "18時（じゅうはちじ）④",
        "19時（じゅうくじ）③／（じゅう・くじ）①-①", "20時（にじゅうじ）②",
        "21時（にじゅう・いちじ）①-②", "22時（にじゅう・にじ）①-①",
        "23時（にじゅう・さんじ）①-①", "24時（にじゅう・よじ）①-①", "0時（れいじ）①",
        "疑问词：何時（なんじ）①",
    ]],
    {"type": "body", "text": "「～時半」一律读成②型。", "level": 0},
    *[{"type": "line", "speaker": "", "ja": ja, "note": ""} for ja in [
        "1時半（いちじはん）②", "4時半（よじはん）②", "9時半（くじはん）②",
        "23時半（にじゅう・さんじはん）①-②",
    ]],
    {"type": "body", "text": "「～時間」一律读成③型。", "level": 0},
    *[{"type": "line", "speaker": "", "ja": ja, "note": ""} for ja in [
        "1時間（いちじかん）③", "3時間（さんじかん）③", "10時間（じゅうじかん）③",
        "24時間（にじゅう・よじかん）①-③", "疑问词：何時間（なんじかん）③",
    ]],
    {"type": "body", "text": "「～時間半」一律读成②型。", "level": 0},
    *[{"type": "line", "speaker": "", "ja": ja, "note": ""} for ja in [
        "1時間半（いちじかんはん）②", "8時間半（はちじかんはん）②",
        "17時間半（じゅうななじかんはん）②", "24時間半（にじゅう・よじかんはん）①-②",
    ]],
    {"type": "head", "text": "2.～分"},
    {"type": "body", "text": "个位为1、6、8、10时发生促音变，即读成「～っぷん」，此外，个位为3和4时也读成「～ぷん」。", "level": 1},
    *[{"type": "line", "speaker": "", "ja": ja, "note": ""} for ja in [
        "1分（いっぷん）①", "2分（にふん）①", "3分（さんぷん）①", "4分（よんぷん）①",
        "5分（ごふん）①", "6分（ろっぷん）①", "7分（ななふん）②",
        "8分（はっぷん）①／（はちふん）②", "9分（きゅうふん）①", "10分（じゅっぷん）①",
        "11分（じゅういっぷん）③", "14分（じゅうよんぷん）③",
        "15分（じゅうごふん）①／（じゅうごふん）③", "20分（にじゅっぷん）②",
        "25分（にじゅう・ごふん）①-①", "30分（さんじゅっぷん）③",
        "33分（さんじゅう・さんぷん）①-①", "100分（ひゃっぷん）①",
        "疑问词：何分（なんぷん）①",
    ]],
    {"type": "head", "text": "3.～曜日"},
    {"type": "body", "text": "「～曜日」一律读成③型。", "level": 0},
    *[{"type": "line", "speaker": "", "ja": ja, "note": ""} for ja in [
        "月曜日（げつようび）③", "火曜日（かようび）③", "水曜日（すいようび）③",
        "木曜日（もくようび）③", "金曜日（きんようび）③", "土曜日（どようび）③",
        "日曜日（にちようび）③", "疑问词：何曜日（なんようび）③",
    ]],
]


def replace_voice_section(blocks: list[dict]) -> list[dict]:
    start = next((i for i, b in enumerate(blocks) if b.get("type") == "title" and b.get("text") == "解说·语音"), -1)
    end = next((i for i, b in enumerate(blocks) if i > start >= 0 and b.get("type") == "title" and str(b.get("text", "")).startswith("解说")), -1)
    if start < 0 or end < 0:
        return blocks
    return blocks[:start] + VOICE_3_2 + blocks[end:]


def fix_grammar_examples(blocks: list[dict]) -> list[dict]:
    """第3课单元2「でも」例句等已知断行。"""
    fixes = {
        "（1）私の授業は4時40分までです。でも、木曜日は6時40分まで": (
            "（1）私の授業は4時40分までです。でも、木曜日は6時40分までです。",
            "（1）我的课到4点40分。不过星期四到6点40分为止。",
        ),
        "（2）中国の大学の授业は一コマ100分です。でも、日本の大学の授业": (
            "（2）中国の大学の授業は一コマ100分です。でも、日本の大学の授業は90分です。",
            "（2）中国大学的课一节是100分钟。不过日本大学的课是90分钟。",
        ),
        "（2） 中国の大学の授业は一コマ100分です。でも、日本の大学の授业": (
            "（2）中国の大学の授業は一コマ100分です。でも、日本の大学の授業は90分です。",
            "（2）中国大学的课一节是100分钟。不过日本大学的课是90分钟。",
        ),
        "（3） 夕方7时から选择科目の授业です。": (
            "（3）夕方7時から選択科目の授業です。",
            "（3）从傍晚7点开始是选修课。",
        ),
    }
    out = []
    skip = 0
    for index, block in enumerate(blocks):
        if skip:
            skip -= 1
            continue
        key = block.get("ja") or block.get("text") or ""
        if key in fixes:
            ja, tr = fixes[key]
            # drop following continuation fragment if present
            if index + 1 < len(blocks):
                nxt = blocks[index + 1]
                frag = nxt.get("ja") or nxt.get("text") or ""
                if frag in ("です。", "は90分です。", "为止。", "是90分钟。") or re.fullmatch(r"は90分です。?", frag):
                    skip = 1
            out.append({"type": "line", "speaker": "", "ja": ja, "note": "", "tr": tr})
            continue
        out.append(block)
    return out


def repair_unit(unit: dict) -> dict:
    blocks = unit.get("blocks") or []
    if unit.get("id") == "3-2":
        blocks = replace_voice_section(blocks)
        blocks = fix_grammar_examples(blocks)
    blocks = repair_blocks(blocks)
    if unit.get("id") == "3-2":
        blocks = fix_grammar_examples(blocks)
    unit = {**unit, "blocks": blocks}
    return unit


def main():
    course = json.loads(COURSE.read_text())
    for lesson in course["lessons"]:
        lesson["units"] = [repair_unit(unit) for unit in lesson["units"]]
    if "--write" not in sys.argv:
        unit = next(u for lesson in course["lessons"] if lesson["id"] == 3 for u in lesson["units"] if u["id"] == "3-2")
        for block in unit["blocks"]:
            if block.get("type") == "title" and block.get("text") == "解说·语音":
                start = True
            text = block.get("ja") or block.get("text") or ""
            if "解说·语音" in (block.get("text") or "") or "～時" in text or "げつようび" in text or "でも、木曜日" in text or "一コマ100" in text or "でも、日本" in text:
                print(block.get("type"), text[:120], block.get("tr", "")[:40])
            if block.get("type") == "title" and block.get("text") == "解说·词汇":
                break
        print("dry-run ok; pass --write to save")
        return
    text = json.dumps(course, ensure_ascii=False, indent=1)
    if not text.endswith("\n"):
        text += "\n"
    COURSE.write_text(text)
    print("wrote", COURSE)


if __name__ == "__main__":
    main()
