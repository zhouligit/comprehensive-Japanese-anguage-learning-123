#!/usr/bin/env python3
"""从两本扫描版 PDF 里抽出课文和生词，写成 data/course.json。"""

import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
YANQU = ROOT.parent
BOOK = next(YANQU.glob("*教材.pdf"))
VOCAB = next(YANQU.glob("*单词分册*.pdf"))
CACHE = ROOT / "data" / "ocr"
BIN = ROOT / "tools" / "visionocr"
SRC = ROOT / "tools" / "visionocr.m"

CIRCLED = {"⓪": "0", "◎": "0", "①": "1", "②": "2", "③": "3", "④": "4",
           "⑤": "5", "⑥": "6", "⑦": "7", "⑧": "8", "⑨": "9", "⑩": "10"}
# 平板的双圈常被认成拉丁字母 O 或 @。只认贴在假名、括号后面的那一个。
HEIBAN_MISREAD = re.compile(r"(?<=[ぁ-んァ-ヶー）)】])\s*[@＠Oo〇]\s*$")
ACCENT_RUN = re.compile(
    r"(?:[⓪◎①②③④⑤⑥⑦⑧⑨⑩](?:\s*[-－−–—]?\s*[⓪◎①②③④⑤⑥⑦⑧⑨⑩0-9])*"
    r"|[0-9]\s*[⓪◎①②③④⑤⑥⑦⑧⑨⑩](?:\s*[-－−–—]?\s*[⓪◎①②③④⑤⑥⑦⑧⑨⑩0-9])*)"
)
NOT_SPEAKER = {
    "意义", "意義", "意必", "译文", "洋文", "功能", "注意", "说明", "説明",
    "例句", "例词", "例文", "接续", "接練", "表达", "表現", "解说", "解説",
    "参考", "提示", "重点", "用法", "注", "例如", "解析", "词义", "连接", "意思",
    "练习", "練習",
}
KANA = re.compile(r"[ぁ-んァ-ヶ]")
HAN = re.compile(r"[\u4e00-\u9fff]")
DIGIT = str.maketrans("０１２３４５６７８９", "0123456789")


def ensure_bin():
    if BIN.exists():
        return
    subprocess.check_call([
        "clang", "-fobjc-arc", "-O2",
        "-framework", "Foundation", "-framework", "AppKit", "-framework", "Vision",
        str(SRC), "-o", str(BIN),
    ])


def ocr(image, langs, cache):
    if cache.exists():
        return json.loads(cache.read_text())
    proc = subprocess.run(
        [str(BIN), str(image), langs],
        check=True, capture_output=True,
    )
    data = json.loads(proc.stdout.decode())
    cache.write_text(json.dumps(data, ensure_ascii=False))
    return data


def render(page, path, clip, scale):
    if path.exists():
        return
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
    pix.save(path)


def rows_of(items, thresh=0.018):
    ranked = []
    for item in items:
        top = 1 - item["y"] - item["h"]
        ranked.append({**item, "top": top, "mid": top + item["h"] / 2})
    ranked.sort(key=lambda item: (item["mid"], item["x"]))
    rows = []
    for item in ranked:
        if item["h"] < 0.008 or not item["t"].strip():
            continue
        if not rows or abs(item["mid"] - rows[-1]["mid"]) > thresh:
            rows.append({"mid": item["mid"], "items": [item]})
        else:
            rows[-1]["items"].append(item)
            rows[-1]["mid"] = sum(i["mid"] for i in rows[-1]["items"]) / len(rows[-1]["items"])
    for row in rows:
        row["items"].sort(key=lambda i: i["x"])
        row["text"] = clean("".join(i["t"] for i in row["items"]))
    return [row for row in rows if row["text"]]


def clean(text):
    text = text.translate(DIGIT)
    for src, dst in (("＜", "<"), ("＞", ">"), ("〈", "<"), ("〉", ">"), ("《", "<"), ("》", ">")):
        text = text.replace(src, dst)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def hira(text):
    out = []
    for ch in text:
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


def pos_norm(pos):
    pos = pos.strip("<> ").replace(" ", "")
    pos = pos.replace("自皿", "自Ⅲ").replace("自田", "自Ⅲ").replace("自III", "自Ⅲ")
    pos = pos.replace("自II", "自Ⅱ").replace("自I", "自Ⅰ")
    pos = pos.replace("固名", "固有名")
    return pos


def pick_title(titles):
    pool = []
    for title in titles:
        if title and not re.search(r"[0-9①②③④⑤⑥⑦⑧⑨⑩⓪<>「」]", title):
            pool.append(title)
    if not pool:
        pool = [title for title in titles if title]
    if not pool:
        return ""
    return sorted(pool, key=lambda title: (-len(KANA.findall(title)), len(title)))[0]


def short_title(text):
    text = re.split(r"[\s。．.、，,：:（(<\[【]", text or "")[0]
    text = text.strip(" ·・")
    if not text or len(text) > 16:
        return ""
    return text


def lesson_of(text):
    match = re.search(r"第\s*(\d+)\s*課\s*(.*)", text)
    if not match:
        return None
    return int(match.group(1)), short_title(match.group(2))


def unit_of(text):
    match = re.search(r"ユニット\s*(\d+)\s*(.*)", text)
    if not match:
        return None
    return int(match.group(1)), short_title(match.group(2))


def norm_head(text):
    """词条开头的项目符号不是词的一部分。"""
    return re.sub(r"^[•·○●\s]+", "", text or "")


def split_accent(text):
    """声调在词尾。带连字符的是复合词前后两截，挨在一起的是两种都可的读法。"""
    text = re.sub(r"\s*[<＜][^>＞]{0,16}[>＞]", " ", text).strip()
    text = HEIBAN_MISREAD.sub(" 0", text)
    cut = ACCENT_RUN.search(text)
    if cut:
        text = text[:cut.end()].strip()
    match = re.search(
        r"((?:[⓪◎①②③④⑤⑥⑦⑧⑨⑩0-9])(?:\s*[-－−–—]?\s*(?:[⓪◎①②③④⑤⑥⑦⑧⑨⑩0-9]))*)\s*$",
        text,
    )
    if not match or not KANA.search(text[:match.start()] or ""):
        return text, ""
    tokens = re.findall(r"[⓪◎①②③④⑤⑥⑦⑧⑨⑩0-9]|[-－−–—]", match.group(1))
    if any(token in "-－−–—" for token in tokens):
        accent = "".join("-" if token in "-－−–—" else CIRCLED.get(token, token) for token in tokens)
        accent = re.sub(r"-+", "-", accent).strip("-")
    else:
        nums = [CIRCLED.get(token, token) for token in tokens]
        if len(nums) == 2 and nums[0] == nums[1]:
            nums = nums[:1]
        accent = nums[0] if len(nums) == 1 else "/".join(nums)
    return text[:match.start()].strip(), accent


def parse_word(text):
    text = clean(norm_head(text))
    if not text or text in {"新出単語", "新出单語"}:
        return None
    if re.fullmatch(r"[0-9]+-[0-9]+", text) or unit_of(text):
        return None
    pos = ""
    pos_match = re.search(r"[<＜]([^>＞]{1,16})[>＞]", text)
    if pos_match:
        pos = pos_norm(pos_match.group(1))
        text = (text[:pos_match.start()] + " " + text[pos_match.end():]).strip()
    text, accent = split_accent(text)
    reading = ""
    surface = text
    paren = re.match(r"^(.+?)[（(]([^）)]+)[）)]\s*(.*)$", text)
    if paren:
        surface = clean(paren.group(1))
        inside = clean(paren.group(2))
        tail = clean(paren.group(3))
        if KANA.search(inside) and not re.search(r"[A-Za-z]", inside):
            reading = hira(inside)
        elif re.fullmatch(r"[A-Za-z][A-Za-z .'-]*", inside):
            reading = hira(surface) if KANA.search(surface) else inside.lower()
        else:
            surface = clean(paren.group(0))
        if tail and not reading:
            surface = clean(surface + tail)
    surface = surface.strip("・· ")
    if not surface:
        return None
    if not reading and KANA.search(surface) and not HAN.search(surface):
        reading = hira(surface)
    if not reading or not KANA.search(reading):
        return None
    if len(surface) > 30 or len(reading) > 40:
        return None
    return {"jp": surface, "reading": reading, "accent": accent, "pos": pos, "zh": ""}


def nearest(mid, rows, limit=0.02):
    best = None
    best_d = limit
    for row in rows:
        dist = abs(row["mid"] - mid)
        if dist < best_d:
            best = row
            best_d = dist
    return best


def words_from_page(ja_items, zh_items, lesson, unit):
    ja_rows = rows_of([item for item in ja_items if item["x"] < 0.82])
    zh_rows = [row for row in rows_of(zh_items) if not re.fullmatch(r"[0-9]+-[0-9]+", row["text"])]
    found = []
    seen_unit = unit
    kept = []
    for row in ja_rows:
        text = row["text"]
        found_unit = unit_of(text)
        if found_unit and len(text) < 18:
            seen_unit = found_unit
            continue
        word = parse_word(text)
        if not word or lesson is None:
            continue
        kept.append((row, word))
    buckets = {id(word): [] for _row, word in kept}
    for gloss in zh_rows:
        if not kept:
            break
        row, word = min(kept, key=lambda pair: abs(pair[0]["mid"] - gloss["mid"]))
        if abs(row["mid"] - gloss["mid"]) > 0.035:
            continue
        zh = re.sub(r"^自[^>]{0,6}>", "", gloss["text"]).strip(" ;；")
        if zh and not re.fullmatch(r"[0-9]+", zh):
            buckets[id(word)].append((gloss["mid"], zh))
    for _row, word in kept:
        parts = [zh for _mid, zh in sorted(buckets[id(word)])]
        word["zh"] = "".join(parts)
        word["lesson"] = lesson[0]
        word["lessonTitle"] = lesson[1]
        word["unit"] = seen_unit[0] if seen_unit else 1
        word["unitTitle"] = seen_unit[1] if seen_unit else ""
        found.append(word)
    return found, lesson, seen_unit


def kana_count(text):
    return len(KANA.findall(text))


def peel(text):
    notes = []

    def keep(match):
        inner = match.group(1)
        if HAN.search(inner) and kana_count(inner) <= 1:
            notes.append(inner)
            return ""
        return match.group(0)

    ja = re.sub(r"[（(]([^）)]*)[）)]", keep, text)
    ja = re.sub(r"\s+", "", ja)
    ja = ja.strip("・·| ")
    return ja, "".join(notes)


def speaker_of(text):
    """只认括号外的冒号。场景说明里的「7：50」不是人名。玉、土是王的误识。"""
    raw = text.strip()
    if re.match(r"^[玉土][：:]", raw):
        raw = "王" + raw[1:]
    depth = 0
    cut = None
    for index, ch in enumerate(raw):
        if ch in "（(":
            depth += 1
        elif ch in "）)" and depth:
            depth -= 1
        elif ch in "：:" and depth == 0:
            cut = index
            break
    if cut is None or cut < 1 or cut > 8:
        return None
    name, rest = clean(raw[:cut]), raw[cut + 1:].strip()
    if name in NOT_SPEAKER or "。" in name or HAN.search(name) and kana_count(name):
        return None
    if len(name) > 5:
        return None
    if len(name) == 1 and name not in "王李张張赵趙陈陳林周吴吳刘劉孙孫杨楊黄黃朱胡郭何高":
        return None
    if not re.search(r"[\u4e00-\u9fffA-Za-zぁ-んァ-ン]", name):
        return None
    return name, rest


def borrow_notes(ja, zh):
    """日文行里的中文旁白，用同一行简体识别的括号换掉。假名不动。"""
    if not ja or not zh:
        return ja
    sources = [
        group for group in bracket_groups(zh)
        if HAN.search(group[3]) and kana_count(group[3]) <= 1 and chinese_quality(group[3]) >= 2
    ]
    targets = [
        group for group in bracket_groups(ja)
        if HAN.search(group[3]) and kana_count(group[3]) <= 1
    ]
    if not sources or not targets:
        return ja
    out = ja
    for (start, end, opener, inner, close), src in reversed(list(zip(targets, sources))):
        src_inner = src[3]
        better = chinese_quality(src_inner) > chinese_quality(inner)
        same = chinese_quality(src_inner) >= chinese_quality(inner) and src_inner != inner and len(src_inner) + 1 >= len(inner)
        if not better and not same:
            continue
        use_close = close or src[4] or "）"
        out = out[:start] + opener + src[3] + use_close + out[end + (1 if close else 0):]
    return out


FIELD_RE = re.compile(
    r"^(功能|译文|洋文|说明|説明|接续|接練|意义|意義|意必|注意|例句|例词|例文|文)[:：]\s*(.*)$"
)
FIELD_NAME = {
    "功能": "功能", "译文": "译文", "洋文": "译文", "文": "译文",
    "说明": "说明", "説明": "说明", "接续": "接续", "接練": "接续",
    "意义": "意义", "意義": "意义", "意必": "意义", "注意": "注意",
    "例句": "例句", "例词": "例词", "例文": "例文",
}
CIRCLED_MARK = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


CN_HINT = re.compile("[的了是在和与把被这那对为能会要就也都而及或从以将按称例因此所以如果]")


def spoken_line(text):
    kana = kana_count(text)
    han = len(HAN.findall(text))
    if kana < 2 or han > kana + 1:
        return False
    if len(CN_HINT.findall(text)) >= 2:
        return False
    return True


def level_of(x):
    if x >= 0.18:
        return 2
    if x >= 0.095:
        return 1
    return 0


def canon_banner(text):
    compact = re.sub(r"\s+", "", text)
    if len(compact) <= 8 and compact.startswith("学") and "目" in compact:
        return "学习目标"
    if "要点" in compact and len(compact) <= 14:
        if re.search(r"[语語法]", compact):
            return "语法学习要点"
        return "学习要点"
    folded = compact.replace("，", "·").replace(",", "·").replace("、", "·").replace("・", "·")
    section = re.fullmatch(r"(解说|解説)[·]?(表达|表現|文法|语音|音声|词汇|語彙)", folded)
    if section:
        right = {"表达": "表达", "表現": "表达", "文法": "文法", "语音": "语音", "音声": "语音", "词汇": "词汇", "語彙": "词汇"}
        return "解说·" + right[section.group(2)]
    if compact in ("练习", "練習"):
        return "练习"
    if compact in ("五十音図", "五十音图", "特殊发音", "特殊発音", "清音", "浊音", "濁音", "半浊音", "半濁音", "拗音", "促音", "长音", "長音", "拨音", "撥音"):
        return compact
    return ""


def role(text, x, h):
    compact = re.sub(r"\s+", "", text)
    banner = canon_banner(text)
    if banner:
        return {"type": "title", "text": banner}
    if re.fullmatch(r"[あかさたなはまやらわがざだばぱ]行", compact):
        block = {"type": "head", "text": compact}
        if 0.28 <= x <= 0.72:
            block["align"] = "center"
        return block
    unit = re.match(r"^ユニット\s*(\d+)\s*(.*)$", text)
    if unit:
        title = unit.group(2).strip(" ・·")
        label = f"单元 {unit.group(1)}"
        if title:
            label += "　" + title
        return {"type": "head", "text": label}
    field = FIELD_RE.match(compact)
    if field and (field.group(2) or field.group(1) != "文"):
        return {"type": "field", "name": FIELD_NAME[field.group(1)], "text": field.group(2), "level": level_of(x)}
    if re.match(r"^[A-DＡ-Ｄ]", compact) and len(compact) <= 18 and "。" not in compact:
        return {"type": "head", "text": text.strip()}
    if re.fullmatch(r"例[\u4e00-\u9fff]?", compact) or re.fullmatch(r"例\d+", compact):
        label = "例句" if compact in ("例句", "例文") else "例词" if len(compact) == 2 else compact
        return {"type": "label", "text": label, "level": level_of(x)}
    if re.match(r"^(参考例句|仿照例句|照例句|按照例句)", compact):
        return {"type": "label", "text": text.strip()}
    if re.match(r"^(平假名|片假名|平仮名|片仮名|罗马字|罗马音)[:：]?", compact) and len(compact) <= 28:
        return {"type": "label", "text": text.strip(), "level": level_of(x)}
    if "能够" in compact and "？" not in text and "?" not in text and (re.match(r"^\d+[.．、]", text) or len(compact) <= 42):
        return {"type": "goal", "text": text.strip()}
    if compact[:1] in CIRCLED_MARK and len(compact) <= 48:
        return {"type": "point", "text": text.strip(), "level": level_of(x)}
    if (
        re.match(r"^\d+[.．、]\s*\S", text)
        and len(compact) <= 32
        and not re.search(r"[。！？→]|能够|例句", text)
    ):
        return {"type": "head", "text": text.strip()}
    return None


def segments(items):
    found = []
    for row in rows_of(items, 0.014):
        chunk = []
        prev = None
        for item in row["items"]:
            if prev is not None and item["x"] - (prev["x"] + prev["w"]) > 0.08 and chunk:
                found.append(chunk)
                chunk = []
            chunk.append(item)
            prev = item
        if chunk:
            found.append(chunk)
    lines = []
    for chunk in found:
        parts = []
        prev = None
        for item in chunk:
            if prev is not None and item["x"] - (prev["x"] + prev["w"]) > 0.012:
                parts.append(" ")
            parts.append(item["t"])
            prev = item
        text = clean("".join(parts))
        if not text:
            continue
        lines.append({
            "text": text,
            "x": min(item["x"] for item in chunk),
            "h": max(item["h"] for item in chunk),
            "mid": sum(item["mid"] for item in chunk) / len(chunk),
        })
    return lines


def nearest_zh(row, zh_segs):
    best = None
    best_d = 0.016
    for seg in zh_segs:
        if abs(seg["x"] - row["x"]) > 0.16:
            continue
        dist = abs(seg["mid"] - row["mid"])
        if dist < best_d:
            best = seg
            best_d = dist
    return best["text"] if best else ""


READ_RUN = re.compile(r"[ぁ-んァ-ヶーA-Za-z0-9]+")
BRACKET_OPEN = {"「": "」", "『": "』", "（": "）", "(": ")"}


def word_row(text):
    return bool(re.search(r"[（(][ぁ-んァ-ヶー]{1,16}[）)]", text or "")) and len(text or "") <= 28


def kata_count(text):
    return len(re.findall(r"[ァ-ヶー]", text or ""))


def reading_score(text):
    return kana_count(text) + len(re.findall(r"[A-Za-z]", text or ""))


def bracket_groups(text):
    found = []
    i = 0
    while i < len(text):
        if text[i] in BRACKET_OPEN:
            close = BRACKET_OPEN[text[i]]
            end = text.find(close, i + 1)
            inner = text[i + 1:end] if end >= 0 else text[i + 1:]
            found.append((i, end if end >= 0 else len(text), text[i], inner, close if end >= 0 else ""))
            i = end + 1 if end >= 0 else len(text)
        else:
            i += 1
    return found


def insert_by_anchor(ja, zh, pos, snippet):
    anchor = ""
    k = pos - 1
    while k >= 0 and len(anchor) < 4:
        if HAN.match(ja[k]) or ja[k] in "：:、，":
            anchor = ja[k] + anchor
        elif anchor:
            break
        k -= 1
    anchor = anchor[-2:]
    if anchor and anchor in zh:
        at = zh.rfind(anchor) + len(anchor)
        return zh[:at] + snippet + zh[at:]
    return zh + snippet


def fill_brackets(ja, zh):
    """简体行里丢掉的假名、罗马字，按原行的括号补回去。"""
    sources = [group for group in bracket_groups(ja) if reading_score(group[3]) > 0]
    targets = bracket_groups(zh)
    if not sources:
        return zh
    out = []
    cursor = 0
    used = 0
    for start, end, opener, inner, close in targets:
        out.append(zh[cursor:start])
        use_inner, use_close = inner, close
        if used < len(sources) and sources[used][2] == opener:
            src_inner = sources[used][3]
            # 简体行会把假名读成拉丁字母。只要原行假名更多，就用原行括号里的内容。
            if kana_count(src_inner) > kana_count(inner) or reading_score(src_inner) > reading_score(inner):
                use_inner = src_inner
                use_close = close or sources[used][4]
            used += 1
        out.append(opener + use_inner + use_close)
        cursor = end + (1 if close else 0)
    out.append(zh[cursor:])
    blended = "".join(out)
    for start, _end, opener, inner, close in sources[used:]:
        snippet = opener + inner + close
        if inner and inner not in blended:
            blended = insert_by_anchor(ja, blended, start, snippet)
    return blended


def _is_subseq(short, long):
    it = iter(long)
    return all(ch in it for ch in short)


def restore_runs(ja, zh):
    """括号外面成段的假名也补回去。单独一个、被简体行换成汉字的假名视为误识。"""
    ja_runs = list(READ_RUN.finditer(ja))
    zh_runs = list(READ_RUN.finditer(zh))
    n, m = len(ja_runs), len(zh_runs)
    inf = 10 ** 6
    dp = [[inf] * (m + 1) for _ in range(n + 1)]
    bp = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0
    for i in range(n + 1):
        for j in range(m + 1):
            if dp[i][j] >= inf:
                continue
            if i < n and j < m:
                left, right = ja_runs[i].group(), zh_runs[j].group()
                if left == right or (len(right) < len(left) and _is_subseq(right, left)) or (len(left) < len(right) and _is_subseq(left, right)):
                    if dp[i][j] < dp[i + 1][j + 1]:
                        dp[i + 1][j + 1] = dp[i][j]
                        bp[i + 1][j + 1] = "pair"
            if i < n:
                token = ja_runs[i].group()
                cost = 0.2 if len(token) == 1 and not re.search(r"[A-Za-z0-9]", token) else 1.2
                if dp[i][j] + cost < dp[i + 1][j]:
                    dp[i + 1][j] = dp[i][j] + cost
                    bp[i + 1][j] = "dropja"
            if j < m and dp[i][j] + 0.4 < dp[i][j + 1]:
                dp[i][j + 1] = dp[i][j] + 0.4
                bp[i][j + 1] = "keepzh"
    repl = {}
    insert_before = {}
    insert_after = []
    i, j = n, m
    while i or j:
        step = bp[i][j]
        if step == "pair":
            left, right = ja_runs[i - 1].group(), zh_runs[j - 1].group()
            repl[j - 1] = left if len(left) >= len(right) else right
            i, j = i - 1, j - 1
        elif step == "dropja":
            token = ja_runs[i - 1].group()
            idx = ja_runs[i - 1].start()
            neigh = ja[max(0, idx - 1):idx + 2]
            keep = len(token) >= 2 or re.search(r"[A-Za-z]", token) or any(ch in neigh for ch in "「」『』（）()")
            if keep and token not in zh:
                if j < m:
                    insert_before.setdefault(j, []).insert(0, token)
                else:
                    insert_after.insert(0, token)
            i -= 1
        elif step == "keepzh":
            j -= 1
        else:
            break
    out = []
    cursor = 0
    for index, match in enumerate(zh_runs):
        out.append(zh[cursor:match.start()])
        out.extend(insert_before.get(index, []))
        out.append(repl.get(index, match.group()))
        cursor = match.end()
    out.append(zh[cursor:])
    out.extend(insert_after)
    return "".join(out)


def kana_is_misread(ja, zh, idx):
    """单假名如果占着简体行多出来的那个汉字的位置，就是认错了，不补。"""
    end = idx + 1
    while end < len(ja) and not HAN.match(ja[end]):
        if KANA.match(ja[end]):
            return False
        end += 1
    if end >= len(ja):
        return False
    nxt = ja[end]
    pos = zh.find(nxt)
    if pos <= 0 or not HAN.match(zh[pos - 1]):
        return False
    prev = ja[idx - 1] if idx else ""
    return prev != zh[pos - 1]


def restore_particles(ja, zh):
    """语法里的单个假名（に行く、来る的く）补回汉字前面。"""
    idx = 0
    while idx < len(ja):
        if KANA.match(ja[idx]) and not (idx and KANA.match(ja[idx - 1])) and not (idx + 1 < len(ja) and KANA.match(ja[idx + 1])):
            end = idx + 1
            while end < len(ja) and not HAN.match(ja[end]):
                end += 1
            if end < len(ja) and not kana_is_misread(ja, zh, idx):
                nxt = ja[end]
                if nxt in zh and ja[idx] + nxt not in zh:
                    zh = zh.replace(nxt, ja[idx] + nxt, 1)
        idx += 1
    return zh


def stitch_split_quote(ja, zh):
    """行首是被换行切开的假名加闭引号时，把假名放回引号前，丢掉识别多出来的一两个字。"""
    matched = re.match(r"([ぁ-んァ-ヶー]{1,8})([」』])", ja or "")
    if not matched or not zh:
        return zh
    kana, close = matched.group(1), matched.group(2)
    if zh.startswith(kana + close):
        return zh
    pos = zh.find(close)
    if 0 <= pos <= 4:
        return kana + zh[pos:]
    return zh


def tighten(text):
    text = re.sub(r"(?<![A-Za-z]) +(?![A-Za-z])", "", text)
    return re.sub(r" {2,}", " ", text)


def blend(ja, zh):
    if not zh or word_row(ja):
        return ja
    return tighten(restore_particles(ja, restore_runs(ja, fill_brackets(ja, stitch_split_quote(ja, zh)))))


def chinese_quality(text):
    han = HAN.findall(text or "")
    if not han:
        return -100
    bad = len(re.findall(r"[込龱圏図発週係伝価対銭黒単司油抜]", text))
    punct = len(re.findall(r"[，。、；：]", text))
    return len(han) + punct * 3 - bad * 4


def adopt_zh(ja, row, zh_segs):
    if word_row(ja):
        return ja
    compact = re.sub(r"\s+", "", ja)
    if CHART_LABEL.match(compact):
        return ja
    if len(compact) <= 4 and kana_count(ja):
        return ja
    zh = nearest_zh(row, zh_segs)
    if not zh:
        return ja
    merged = blend(ja, zh)
    # 整句都是场景说明时，简体识别更可信，哪怕少一两个字。
    if (
        ja.strip()[:1] in "（("
        and merged.strip()[:1] in "（("
        and merged.strip()[-1:] in "）)"
        and chinese_quality(merged) + 4 >= chinese_quality(ja)
    ):
        return merged
    if kata_count(merged) < kata_count(ja):
        return ja
    if len(HAN.findall(merged)) < len(HAN.findall(ja)):
        return ja
    # 假名少了两个以上，说明简体行把日文吃掉了。
    if kana_count(ja) >= 2 and kana_count(merged) + 1 < kana_count(ja):
        return ja
    if chinese_quality(merged) < chinese_quality(ja):
        return ja
    return merged


CHART_LABEL = re.compile(r"^(平假名|片假名|平仮名|片仮名|罗马字|罗马音)[:：]")


def glue_chart(lines):
    """五十音表同一行被列距切开时，假名接回平假名／片假名／罗马字后面。"""
    merged = []
    index = 0
    while index < len(lines):
        text = lines[index]["text"].strip()
        if CHART_LABEL.match(re.sub(r"\s+", "", text)):
            parts = [text]
            nxt = index + 1
            while nxt < len(lines) and abs(lines[nxt]["mid"] - lines[index]["mid"]) < 0.012:
                bit = lines[nxt]["text"].strip()
                if len(bit) > 12 or re.search(r"[（(]", bit):
                    break
                parts.append(bit)
                nxt += 1
            glued = dict(lines[index])
            glued["text"] = parts[0] + (" " + " ".join(parts[1:]) if len(parts) > 1 else "")
            merged.append(glued)
            index = nxt
        else:
            merged.append(lines[index])
            index += 1
    return merged


def paren_balance(text):
    return text.count("（") + text.count("(") - text.count("）") - text.count(")")


def join_open_parens(lines):
    """场景说明被换行切开时，接到闭合括号为止，不把下一句对白吞进去。"""
    merged = []
    index = 0
    while index < len(lines):
        line = dict(lines[index])
        balance = paren_balance(line["text"])
        nxt = index + 1
        while balance > 0 and nxt < len(lines):
            piece = lines[nxt]["text"].strip()
            if role(piece, lines[nxt]["x"], lines[nxt]["h"]):
                break
            if speaker_of(piece):
                break
            line["text"] += piece
            balance += paren_balance(piece)
            nxt += 1
        merged.append(line)
        index = nxt
    return merged


def continues_body(prev, nxt):
    if word_row(prev) or word_row(nxt):
        return False
    prev_text, nxt_text = prev.strip(), nxt.strip()
    if re.search(r"[。！？!?：:]$", prev_text):
        return False
    if re.search(r"[）)]$", prev_text) and re.match(r"^[（(]", nxt_text):
        return False
    if len(prev.strip()) <= 4:
        return False
    if re.match(r"^（\d+）|^\(\d+\)|^\d+[.．、]|[①②③④⑤⑥⑦⑧⑨⑩]", nxt.strip()):
        return False
    if re.match(r"^(单元|例|平假名|片假名|罗马)", nxt.strip()):
        return False
    return True


def join_bodies(blocks):
    joined = []
    for block in blocks:
        prev = joined[-1] if joined else None
        if prev and prev.get("type") == "body" and block.get("type") == "body" and continues_body(prev.get("text", ""), block.get("text", "")):
            prev["text"] += block["text"]
        else:
            joined.append(block)
    return joined


def blocks_from_page(items, zh_items=None):
    zh_segs = join_open_parens(segments(zh_items)) if zh_items else []
    blocks = []
    pending = None

    def flush():
        nonlocal pending
        if pending:
            blocks.append(pending)
            pending = None

    for row in join_open_parens(glue_chart(segments(items))):
        line = row["text"]
        if re.fullmatch(r"[0-9]{1,3}", line):
            continue
        if re.match(r"^第\s*\d+\s*課", line):
            continue
        if "综合日语" in line or "総合日本語" in line:
            continue
        if not re.search(r"[ぁ-んァ-ヶ\u4e00-\u9fffA-Za-z0-9]", line):
            continue
        spec = role(line, row["x"], row["h"])
        if spec:
            flush()
            better = adopt_zh(line, row, zh_segs)
            if better != line:
                replaced = role(better, row["x"], row["h"])
                if replaced:
                    spec = replaced
            if row["x"] >= 0.28 and spec.get("type") == "head" and len(spec.get("text", "")) <= 6:
                spec["align"] = "center"
            blocks.append(spec)
            continue
        spoken = speaker_of(line)
        if spoken:
            flush()
            zh = nearest_zh(row, zh_segs)
            if zh:
                candidate = borrow_notes(line, zh)
                if kana_count(line) < 2 and speaker_of(zh) and chinese_quality(zh) > chinese_quality(line):
                    candidate = zh
                spoken = speaker_of(candidate) or spoken
            name, rest = spoken
            ja, note = peel(rest)
            pending = {"type": "line", "speaker": name, "ja": ja, "note": note}
            continue
        if pending and kana_count(line) and not re.search(r"[。！？]$", pending["ja"]):
            ja, note = peel(line)
            pending["ja"] += ja
            pending["note"] += note
            continue
        flush()
        if not spoken_line(line):
            line = adopt_zh(line, row, zh_segs)
        ja, note = peel(line)
        if spoken_line(line):
            blocks.append({"type": "line", "speaker": "", "ja": ja or line, "note": note})
        else:
            blocks.append({"type": "body", "text": line, "level": level_of(row["x"])})
    flush()
    cleaned = []
    for block in blocks:
        if block["type"] == "line":
            block["ja"] = re.sub(r"[　 ]+", "", block["ja"])
            if kana_count(block["ja"]) < 1:
                if block.get("speaker") and HAN.search(block["ja"]):
                    cleaned.append(block)
                    continue
                if block["note"]:
                    cleaned.append({"type": "body", "text": block["note"]})
                continue
        cleaned.append(block)
    return join_bodies(repair_romaji_table(repair_charts(cleaned)))


def _fold_kana(text):
    chars = []
    for ch in text or "":
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            ch = chr(code - 0x60)
        chars.append(ch)
    folded = "".join(chars).translate(str.maketrans("ゃゅょぁぃぅぇぉ", "やゆよあいうえお"))
    return re.sub(r"[^ぁ-ん]", "", folded)


def _is_subseq(short, long):
    it = iter(long)
    return all(ch in it for ch in short)


def _chart(hira, kata, roma):
    return {
        "type": "chart",
        "rows": [
            {"name": "平假名", "cells": hira},
            {"name": "片假名", "cells": kata},
            {"name": "罗马字", "cells": roma},
        ],
    }


def _pair(base, note=""):
    return base if not note else base + "\n" + note


# 书上的五十音、浊音、拗音表。识别把同一行的假名拆开或漏读，这里按行补齐。
CHARTS = {
    "あいうえお": _chart(list("あいうえお"), list("アイウエオ"), list("aiueo")),
    "かきくけこ": _chart(list("かきくけこ"), list("カキクケコ"), ["ka", "ki", "ku", "ke", "ko"]),
    "さしすせそ": _chart(list("さしすせそ"), list("サシスセソ"), ["sa", _pair("si", "(shi)"), "su", "se", "so"]),
    "たちつてと": _chart(list("たちつてと"), list("タチツテト"), ["ta", _pair("ti", "(chi)"), _pair("tu", "(tsu)"), "te", "to"]),
    "なにぬねの": _chart(list("なにぬねの"), list("ナニヌネノ"), ["na", "ni", "nu", "ne", "no"]),
    "はひふへほ": _chart(list("はひふへほ"), list("ハヒフヘホ"), ["ha", "hi", _pair("hu", "(fu)"), "he", "ho"]),
    "まみむめも": _chart(list("まみむめも"), list("マミムメモ"), ["ma", "mi", "mu", "me", "mo"]),
    "やいゆえよ": _chart(["や", "（い）", "ゆ", "（え）", "よ"], ["ヤ", "（イ）", "ユ", "（エ）", "ヨ"], ["ya", "", "yu", "", "yo"]),
    "らりるれろ": _chart(list("らりるれろ"), list("ラリルレロ"), ["ra", "ri", "ru", "re", "ro"]),
    "わいうえを": _chart(
        ["わ", "（い）\n（ゐ）", "（う）", "（え）\n（ゑ）", "を"],
        ["ワ", "（イ）\n（ヰ）", "（ウ）", "（エ）\n（ヱ）", "ヲ"],
        ["wa", "（i）\n（wi）", "（u）", "（e）\n（we）", "o\n（wo）"],
    ),
    "がぎぐげご": _chart(list("がぎぐげご"), list("ガギグゲゴ"), ["ga", "gi", "gu", "ge", "go"]),
    "ざじずぜぞ": _chart(list("ざじずぜぞ"), list("ザジズゼゾ"), ["za", _pair("zi", "(ji)"), "zu", "ze", "zo"]),
    "だぢづでど": _chart(list("だぢづでど"), list("ダヂヅデド"), ["da", _pair("zi", "(ji)"), "zu", "de", "do"]),
    "ばびぶべぼ": _chart(list("ばびぶべぼ"), list("バビブベボ"), ["ba", "bi", "bu", "be", "bo"]),
    "ぱぴぷぺぽ": _chart(list("ぱぴぷぺぽ"), list("パピプペポ"), ["pa", "pi", "pu", "pe", "po"]),
    "ん": _chart(["ん"], ["ン"], ["n"]),
    "きやきゆきよ": _chart(["きゃ", "きゅ", "きょ"], ["キャ", "キュ", "キョ"], ["kya", "kyu", "kyo"]),
    "ぎやぎゆぎよ": _chart(["ぎゃ", "ぎゅ", "ぎょ"], ["ギャ", "ギュ", "ギョ"], ["gya", "gyu", "gyo"]),
    "しやしゆしよ": _chart(["しゃ", "しゅ", "しょ"], ["シャ", "シュ", "ショ"], [_pair("sya", "(sha)"), _pair("syu", "(shu)"), _pair("syo", "(sho)")]),
    "じやじゆじよ": _chart(["じゃ", "じゅ", "じょ"], ["ジャ", "ジュ", "ジョ"], [_pair("zya", "(ja)"), _pair("zyu", "(ju)"), _pair("zyo", "(jo)")]),
    "ちやちゆちよ": _chart(["ちゃ", "ちゅ", "ちょ"], ["チャ", "チュ", "チョ"], [_pair("tya", "(cha)"), _pair("tyu", "(chu)"), _pair("tyo", "(cho)")]),
    "ぢやぢゆぢよ": _chart(["ぢゃ", "ぢゅ", "ぢょ"], ["ヂャ", "ヂュ", "ヂョ"], [_pair("zya", "(ja)"), _pair("zyu", "(ju)"), _pair("zyo", "(jo)")]),
    "にやにゆによ": _chart(["にゃ", "にゅ", "にょ"], ["ニャ", "ニュ", "ニョ"], ["nya", "nyu", "nyo"]),
    "ひやひゆひよ": _chart(["ひゃ", "ひゅ", "ひょ"], ["ヒャ", "ヒュ", "ヒョ"], ["hya", "hyu", "hyo"]),
    "びやびゆびよ": _chart(["びゃ", "びゅ", "びょ"], ["ビャ", "ビュ", "ビョ"], ["bya", "byu", "byo"]),
    "ぴやぴゆぴよ": _chart(["ぴゃ", "ぴゅ", "ぴょ"], ["ピャ", "ピュ", "ピョ"], ["pya", "pyu", "pyo"]),
    "みやみゆみよ": _chart(["みゃ", "みゅ", "みょ"], ["ミャ", "ミュ", "ミョ"], ["mya", "myu", "myo"]),
    "りやりゆりよ": _chart(["りゃ", "りゅ", "りょ"], ["リャ", "リュ", "リョ"], ["rya", "ryu", "ryo"]),
}


def match_chart(text):
    folded = _fold_kana(text)
    if folded in CHARTS:
        return CHARTS[folded]
    if len(folded) < 3:
        return None
    found = []
    for key, chart in CHARTS.items():
        if key != folded and _is_subseq(folded, key) and len(key) - len(folded) <= 2:
            found.append((len(key) - len(folded), -len(key), chart))
    if not found:
        return None
    found.sort()
    if len(found) == 1 or found[0][0] < found[1][0]:
        return found[0][2]
    return None


def _chart_crumb(block):
    if block.get("type") == "chart":
        return False
    text = (block.get("text") or "").strip()
    if not text:
        return False
    if text.startswith("例") or text.startswith("平假名") or block.get("type") in ("head", "title", "goal", "point"):
        return False
    compact = re.sub(r"\s+", "", text)
    if re.match(r"^(片假名|罗马字|罗马音|要写字|男字|券字)", compact):
        return True
    if HAN.search(re.sub(r"[平片假名罗马字音要写男券：:]", "", compact)):
        return False
    return len(compact) <= 24


def repair_charts(blocks):
    """平假名、片假名、罗马字按同一列对齐。"""
    out = []
    index = 0
    while index < len(blocks):
        block = blocks[index]
        text = block.get("text") or ""
        chart = match_chart(text) if block.get("type") == "label" and text.strip().startswith("平假名") else None
        if not chart:
            if block.get("type") == "body" and re.fullmatch(r"[がざだばぱ]行", text.strip()):
                block = {"type": "head", "text": text.strip(), "align": "center"}
            out.append(block)
            index += 1
            continue
        index += 1
        while index < len(blocks) and _chart_crumb(blocks[index]):
            index += 1
        if index < len(blocks) and blocks[index].get("type") == "body":
            nxt = blocks[index].get("text") or ""
            row = re.search(r"([がざだばぱあかさたなはまやらわ]行)\s*$", nxt)
            prefix = nxt[:row.start()] if row else ""
            if row and not HAN.search(re.sub(r"[A-Za-z\s（）()]", "", prefix)):
                blocks[index] = {"type": "head", "text": row.group(1), "align": "center"}
        out.append(chart)
    return out


ROMAJI_INTRO = (
    "罗马字是书写日语时使用的文字之一，通常用来标记日语的读音，其功能类似汉语中的拼音。"
    "罗马字一般用于名片、商标、路标、站牌等。"
    "罗马字有“黑本式（「ヘボン式」）”“训令式（「訓令式」）”和“日本式（「日本式」）”三种形式，"
    "其中“黑本式”较为常用。这三种形式在标记假名的读音时略有差异，下表列出了三者的主要不同之处。"
    "本教材中采用的是训令式，当黑本式与训令式不同时，在括弧中注出前者。"
)

ROMAJI_TABLE = {
    "type": "chart",
    "variant": "table",
    "head": ["", "ヘボン式", "訓令式", "日本式"],
    "rows": [
        {"cells": list(row)}
        for row in [
            ("し", "shi", "si", "si"),
            ("しゃ", "sha", "sya", "sya"),
            ("しゅ", "shu", "syu", "syu"),
            ("しょ", "sho", "syo", "syo"),
            ("じ", "ji", "zi", "zi"),
            ("じゃ", "ja", "zya", "zya"),
            ("じゅ", "ju", "zyu", "zyu"),
            ("じょ", "jo", "zyo", "zyo"),
            ("ち", "chi", "ti", "ti"),
            ("つ", "tsu", "tu", "tu"),
            ("ちゃ", "cha", "tya", "tya"),
            ("ちゅ", "chu", "tyu", "tyu"),
            ("ちょ", "cho", "tyo", "tyo"),
            ("ぢ", "ji", "zi", "di"),
            ("づ", "zu", "zu", "du"),
            ("ぢゃ", "ja", "zya", "dya"),
            ("ぢゅ", "ju", "zyu", "dyu"),
            ("ぢょ", "jo", "zyo", "dyo"),
            ("ふ", "fu", "hu", "hu"),
            ("を", "o", "o", "wo"),
        ]
    ],
}


def _romaji_crumb(block):
    if block.get("type") in ("title", "head", "goal", "point", "chart"):
        return False
    text = (block.get("text") or block.get("ja") or "").strip()
    if not text or text.startswith("练习"):
        return False
    if block.get("type") == "body" and len(HAN.findall(text)) >= 12:
        return False
    return True


def repair_romaji_table(blocks):
    """黑本式、训令式、日本式对照表。识别结果是散碎的字母，按书补成一张表。"""
    out = []
    index = 0
    while index < len(blocks):
        text = blocks[index].get("text") or ""
        if blocks[index].get("type") == "body" and "标记法" in text and ("本式" in text or "ローマ" in text):
            out.append({"type": "head", "text": "罗马字（ローマ字）标记法", "align": "center"})
            out.append({"type": "body", "text": ROMAJI_INTRO})
            out.append(ROMAJI_TABLE)
            index += 1
            while index < len(blocks):
                nxt = blocks[index]
                follow = (nxt.get("text") or nxt.get("ja") or "")
                if nxt.get("type") == "body" and ("本式" in follow or "标记法" in follow or follow.startswith("要字")):
                    index += 1
                    continue
                if not _romaji_crumb(nxt):
                    break
                index += 1
            continue
        out.append(blocks[index])
        index += 1
    return out


def load_han2s():
    path = ROOT / "tools" / "han2s.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    data.setdefault("龱", "图")
    return data


HAN2S = load_han2s()


def simplify_text(text):
    """中文说明按原书用简体。日文词条，以及「」里的日文，保持原样。"""
    if not text or not HAN2S or not HAN.search(text):
        return text
    if re.fullmatch(r"\s*.{0,12}[（(][ぁ-んァ-ヶー]+[）)][⓪①②③④⑤⑥⑦⑧⑨⑩◎0-9\s]*", text):
        return text
    out = []
    hold = 0
    for ch in text:
        if ch in "「『":
            hold += 1
            out.append(ch)
            continue
        if ch in "」』" and hold:
            hold -= 1
            out.append(ch)
            continue
        out.append(ch if hold else HAN2S.get(ch, ch))
    return polish_prose("".join(out))


def polish_prose(text):
    """中文说明里稳定的识别错误。引号里的日文不动。"""
    if not text:
        return text
    parts = re.split(r"(「[^」]*」|『[^』]*』)", text)
    for index, part in enumerate(parts):
        if index % 2 == 0:
            parts[index] = part.replace("捕音", "辅音")
    text = "".join(parts)
    text = text.replace("王字翔", "王宇翔").replace("王字期", "王宇翔")
    text = text.replace("媽然一笑", "嫣然一笑").replace("場然一笑", "嫣然一笑").replace("妈然一笑", "嫣然一笑")
    # 夹在日文里的旁白，整页简体识别经常跳过。对照书页逐条改。
    for wrong, right in (
        ("野子地的活文春了者高，筒住了", "听了她的话；又看了看高桥，简直呆住了"),
        ("回辻光着者身后", "回过头看身后"),
        ("没有那衞单", "也没有那么简单"),
        ("小王有当失望", "小王有些失望"),
        ("大家看业单", "给大家看菜单"),
        ("逆给高赤的母", "递给高桥的母亲"),
        ("正妻脱", "正要脱鞋"),
        ("声音有料", "声音有些发抖"),
        ("桂了活以合", "挂了电话以后"),
        ("浦自活", "喃喃自语"),
        ("3点左右怎祥？", "3点左右怎么样？"),
        ("打兵丘球", "打乒乓球"),
        ("你込泽那介人？", "你认识那个人吗？"),
        ("私は我喜北茶，不辻不喜放喝咖啡。", "我喜欢喝乌龙茶，不过不喜欢喝咖啡。"),
    ):
        text = text.replace(wrong, right)
    text = re.sub(r"（([A-Za-z]+)0）", lambda match: "（" + match.group(1) + "o）", text)
    text = re.sub(r" +([」』])", r"\1", text)
    return text


def simplify_heading(text):
    if not text:
        return text
    # 标题里往往夹着日文。只改不挨着假名的连续中文，日文词留着。
    return simplify_chinese_runs(text)


def simplify_chinese_runs(text):
    """连续两字以上、左右都不是假名的汉字，按简体改。日文词一般紧挨假名，不动。"""
    if not text or not HAN2S:
        return text
    out = list(text)
    hold = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "「『":
            hold += 1
            i += 1
            continue
        if ch in "」』" and hold:
            hold -= 1
            i += 1
            continue
        if hold or not HAN.match(ch):
            i += 1
            continue
        j = i
        while j < n and HAN.match(text[j]):
            j += 1
        before = text[i - 1] if i else ""
        after = text[j] if j < n else ""
        if j - i >= 2 and not KANA.match(before or "") and not KANA.match(after or ""):
            for k in range(i, j):
                out[k] = HAN2S.get(text[k], text[k])
        i = j
    return "".join(out)


def simplify_course(course):
    for lesson in course["lessons"]:
        if lesson.get("title"):
            lesson["title"] = simplify_heading(lesson["title"])
        for unit in lesson["units"]:
            if unit.get("title"):
                unit["title"] = simplify_heading(unit["title"])
            for block in unit["blocks"]:
                kind = block.get("type")
                if kind in ("body", "goal", "field", "point") and block.get("text"):
                    block["text"] = simplify_text(block["text"])
                elif kind in ("title", "head", "label") and block.get("text"):
                    block["text"] = simplify_heading(block["text"])
                elif kind == "line":
                    if block.get("note"):
                        block["note"] = simplify_text(block["note"])
                    if block.get("ja"):
                        block["ja"] = block["ja"].replace("をしをし", "もしもし")
            for word in unit.get("words") or []:
                if word.get("zh"):
                    word["zh"] = simplify_text(word["zh"])
    for person in course.get("cast") or []:
        for key in ("name", "reading"):
            if person.get(key):
                person[key] = person[key]
        person["lines"] = [simplify_text(line) for line in person.get("lines") or []]
    return course


CAST = [
    {
        "name": "王宇翔",
        "reading": "おう うしょう",
        "lines": [
            "学校：京华大学外语系日语专业2年级",
            "出生地：长春（中国）",
            "爱好：烹饪、运动、旅游",
            "性格：善良、认真",
            "志向：立志从事国际文化交流方面的工作",
            "家庭：父亲（公司白领）、母亲（医生）",
        ],
    },
    {
        "name": "高橋美穂",
        "reading": "たかはし みほ",
        "lines": [
            "学校：京华大学语言留学生",
            "出生地：东京（日本）",
            "爱好：戏剧、电影、音乐",
            "性格：热情、开朗",
            "志向：希望考入艺术系戏剧专业，学习中国戏剧",
            "家庭：父亲（公司职员）、母亲（教师）、祖母、姐姐（护士）、弟弟（高中生）",
        ],
    },
    {
        "name": "李策",
        "reading": "り さく",
        "lines": [
            "学校：京华大学电子工程系2年级，辅修日语",
            "出生地：上海（中国）",
            "爱好：音乐、动漫、旅游",
            "性格：心直口快、滑稽幽默",
            "志向：立志开发最酷的游戏软件",
        ],
    },
    {
        "name": "鈴木真",
        "reading": "すずき まこと",
        "lines": [
            "学校：京华大学历史系中国史专业2年级，高桥高中时代的学长",
            "出生地：北海道（日本）",
            "爱好：旅游、读书",
            "性格：大大咧咧、冒失",
        ],
    },
    {
        "name": "赵媛媛",
        "reading": "ちょう えんえん",
        "lines": [
            "学校：京华大学外语系日语专业2年级",
            "出生地：厦门（中国）",
            "爱好：读书、烹饪",
            "性格：善良、文静",
        ],
    },
    {
        "name": "山田香織",
        "reading": "やまだ かおり",
        "lines": [
            "学校：京华大学经济系中国经济专业4年级，遣唐使会会长",
            "出生地：熊本（日本）",
            "性格：成熟、稳重",
            "志向：希望将来从事中日经济贸易方面的工作",
        ],
    },
    {
        "name": "渡辺美咲",
        "reading": "わたなべ みさき",
        "lines": [
            "学校：京华大学语言留学生，高桥的同班同学、室友",
            "出生地：名古屋（日本）",
            "爱好：音乐、文学、旅游",
            "性格：机灵、情绪化",
        ],
    },
]


def is_front(blocks):
    if any(block.get("type") == "line" and block.get("speaker") for block in blocks):
        return False
    return any(block.get("text") in ("学习目标", "学习要点", "语法学习要点") for block in blocks)


def page_header(items):
    text = " ".join(row["text"] for row in rows_of(items)[:4])
    return lesson_of(text), unit_of(text), text


def blank(page):
    pix = page.get_pixmap(matrix=fitz.Matrix(0.15, 0.15), colorspace=fitz.csGRAY, alpha=False)
    return sum(pix.samples) / len(pix.samples) > 253.5


def jobs_for(doc, kind, start, scale, clip_of):
    jobs = []
    for index in range(start, doc.page_count):
        page = doc[index]
        if blank(page):
            continue
        number = index + 1
        for name, langs, clip in clip_of(page):
            image = CACHE / f"{kind}-{number}-{name}.png"
            cache = CACHE / f"{kind}-{number}-{name}.json"
            jobs.append((page, image, clip, scale, langs, cache, number, name))
    return jobs


def run_jobs(jobs):
    pending = []
    for page, image, clip, scale, langs, cache, number, name in jobs:
        render(page, image, clip, scale)
        if not cache.exists():
            pending.append((image, langs, cache, number, name))
    if not pending:
        return
    workers = 3

    def one(item):
        image, langs, cache, number, name = item
        try:
            ocr(image, langs, cache)
        except Exception as error:
            print(f"跳过 第{number}页 {name}: {error}", flush=True)
            cache.write_text("[]")
        return number, name

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(one, item) for item in pending]
        done = 0
        for future in as_completed(futures):
            number, name = future.result()
            done += 1
            if done % 10 == 0 or done == len(pending):
                print(f"识别 {done}/{len(pending)}  {name} 第{number}页", flush=True)


def ocr_book_zh():
    pending = []
    for png in sorted(CACHE.glob("book-*-body.png")):
        cache = CACHE / png.name.replace("-body.png", "-zh.json")
        if cache.exists() and cache.stat().st_size > 2:
            continue
        pending.append((png, cache))
    if not pending:
        return
    print(f"简体识别 {len(pending)} 页", flush=True)

    def one(item):
        png, cache = item
        try:
            proc = subprocess.run([str(BIN), str(png), "zh-Hans"], check=True, capture_output=True)
            cache.write_bytes(proc.stdout)
        except Exception as error:
            print(f"简体跳过 {png.name}: {error}", flush=True)
            cache.write_text("[]")
        return png.name

    with ThreadPoolExecutor(max_workers=3) as pool:
        done = 0
        for future in as_completed(pool.submit(one, item) for item in pending):
            future.result()
            done += 1
            if done % 20 == 0 or done == len(pending):
                print(f"简体 {done}/{len(pending)}", flush=True)


def load(cache):
    if not cache.exists():
        return []
    return json.loads(cache.read_text())


def last_cached(kind, part):
    nums = []
    for path in CACHE.glob(f"{kind}-*-{part}.json"):
        try:
            nums.append(int(path.name.split("-")[1]))
        except ValueError:
            pass
    return max(nums) if nums else 0


def build():
    ensure_bin()
    CACHE.mkdir(parents=True, exist_ok=True)
    book = fitz.open(BOOK)
    vocab = fitz.open(VOCAB)

    def vocab_clips(page):
        rect = page.rect
        top, bottom = rect.y0 + rect.height * 0.14, rect.y0 + rect.height * 0.93
        left = fitz.Rect(rect.x0 + rect.width * 0.06, top, rect.x0 + rect.width * 0.62, bottom)
        right = fitz.Rect(rect.x0 + rect.width * 0.50, top, rect.x0 + rect.width * 0.97, bottom)
        return [("ja", "ja-JP", left), ("zh", "zh-Hans", right)]

    def book_clips(page):
        rect = page.rect
        head = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + rect.height * 0.18)
        body = fitz.Rect(rect.x0 + rect.width * 0.06, rect.y0 + rect.height * 0.08,
                         rect.x0 + rect.width * 0.94, rect.y0 + rect.height * 0.94)
        return [("head", "ja-JP,zh-Hans", head), ("body", "ja-JP,zh-Hans", body)]

    def vocab_head(page):
        rect = page.rect
        head = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + rect.height * 0.14)
        return [("head", "ja-JP,zh-Hans", head)]

    print("单词分册", vocab.page_count, "页", flush=True)
    run_jobs(jobs_for(vocab, "vocab", 3, 2.1, vocab_clips))
    run_jobs(jobs_for(vocab, "vocab", 3, 2.0, vocab_head))
    print("教材", book.page_count, "页", flush=True)
    run_jobs(jobs_for(book, "book", 12, 1.85, book_clips))

    words = []
    lesson = None
    unit = None
    for number in range(4, last_cached("vocab", "ja") + 1):
        head_lesson, head_unit, _header = page_header(load(CACHE / f"vocab-{number}-head.json"))
        if head_lesson:
            lesson = head_lesson
        if head_unit:
            unit = head_unit
        ja = load(CACHE / f"vocab-{number}-ja.json")
        zh = load(CACHE / f"vocab-{number}-zh.json")
        if not ja and not zh:
            continue
        page_words, lesson, unit = words_from_page(ja, zh, lesson, unit)
        for word in page_words:
            word["page"] = number
        words.extend(page_words)

    ocr_book_zh()

    units = {}
    lesson_title = {}
    lesson_front = {}
    current_lesson = None
    current_unit = None
    order = []
    for number in range(13, last_cached("book", "body") + 1):
        head_lesson, head_unit, _header = page_header(load(CACHE / f"book-{number}-head.json"))
        body = load(CACHE / f"book-{number}-body.json")
        body_rows = rows_of(body)[:6] if body else []
        body_head = " ".join(row["text"] for row in body_rows)
        if head_lesson is None:
            head_lesson = lesson_of(body_head)
        if head_unit is None:
            head_unit = unit_of(body_head)
        if head_lesson:
            current_lesson = head_lesson
            if current_lesson[1] and not lesson_title.get(current_lesson[0]):
                lesson_title[current_lesson[0]] = current_lesson[1]
        if head_unit:
            current_unit = head_unit
        if current_lesson is None:
            continue
        blocks = blocks_from_page(body, load(CACHE / f"book-{number}-zh.json"))
        if any(block.get("text") == "目次" for block in blocks):
            continue
        unit_heads = [block for block in blocks if block.get("type") == "head" and str(block.get("text", "")).startswith("单元")]
        if len(unit_heads) >= 4:
            continue
        if is_front(blocks):
            if not any(block.get("text") == "学习目标" for block in blocks) and any(block.get("type") == "goal" for block in blocks):
                blocks.insert(0, {"type": "title", "text": "学习目标"})
            front = lesson_front.setdefault(current_lesson[0], {"blocks": [], "pages": []})
            front["blocks"].extend(blocks)
            front["pages"].append(number)
            continue
        unit_no = current_unit[0] if current_unit else 0
        unit_title = current_unit[1] if current_unit else ""
        key = (current_lesson[0], unit_no)
        if key not in units:
            units[key] = {"titles": [], "blocks": [], "pages": []}
            order.append(key)
        bucket = units[key]
        if unit_title:
            bucket["titles"].append(unit_title)
        bucket["pages"].append(number)
        bucket["blocks"].extend(blocks)

    by_unit = {}
    for word in words:
        by_unit.setdefault((word["lesson"], word["unit"]), []).append(word)
        if word.get("lessonTitle"):
            lesson_title[word["lesson"]] = word["lessonTitle"]

    keys = list(dict.fromkeys(order + list(by_unit)))
    lessons = {}
    for lesson_no, unit_no in keys:
        slot = lessons.setdefault(lesson_no, {
            "id": lesson_no,
            "title": lesson_title.get(lesson_no, ""),
            "units": [],
        })
        if lesson_title.get(lesson_no) and not slot["title"]:
            slot["title"] = lesson_title[lesson_no]
        bucket = units.get((lesson_no, unit_no), {"titles": [], "blocks": [], "pages": []})
        vocab_words = []
        if not bucket["blocks"] and not by_unit.get((lesson_no, unit_no)):
            continue
        seen = set()
        for word in by_unit.get((lesson_no, unit_no), []):
            mark = (word["reading"], word["jp"])
            if mark in seen:
                continue
            seen.add(mark)
            vocab_words.append({
                "jp": word["jp"], "reading": word["reading"], "accent": word["accent"],
                "pos": word["pos"], "zh": word["zh"],
            })
        title = simplify_text(pick_title(bucket.get("titles") or []) or "")
        if not title:
            same = [w["unitTitle"] for w in by_unit.get((lesson_no, unit_no), []) if w.get("unitTitle")]
            title = same[0] if same else ("单词" if unit_no else "课文")
        slot["units"].append({
            "id": f"{lesson_no}-{unit_no}",
            "no": unit_no,
            "title": title,
            "pages": bucket["pages"],
            "blocks": bucket["blocks"],
            "words": vocab_words,
        })

    for lesson_no, front in lesson_front.items():
        slot = lessons.setdefault(lesson_no, {
            "id": lesson_no,
            "title": lesson_title.get(lesson_no, ""),
            "units": [],
        })
        slot["units"].append({
            "id": f"{lesson_no}-goal",
            "no": -1,
            "title": "学习目标",
            "pages": front["pages"],
            "blocks": front["blocks"],
            "words": [],
        })

    for lesson in lessons.values():
        lesson["units"].sort(key=lambda unit: unit["no"])
    course = {
        "title": "综合日语 第一册",
        "edition": "第三版",
        "cast": CAST,
        "lessons": [lessons[key] for key in sorted(lessons)],
    }
    simplify_course(course)
    out = ROOT / "data" / "course.json"
    out.write_text(json.dumps(course, ensure_ascii=False, indent=1))
    n_words = sum(len(unit["words"]) for lesson in course["lessons"] for unit in lesson["units"])
    n_lines = sum(1 for lesson in course["lessons"] for unit in lesson["units"]
                  for block in unit["blocks"] if block["type"] == "line")
    n_goals = sum(1 for lesson in course["lessons"] for unit in lesson["units"]
                  for block in unit["blocks"] if block["type"] in ("goal", "title", "head", "label"))
    print(f"写出 {out}  {len(course['lessons'])} 课  生词 {n_words}  对话 {n_lines}  标题 {n_goals}", flush=True)


def selftest():
    word = parse_word("新出（しんしゅつ）⓪ <名>")
    assert word["jp"] == "新出" and word["reading"] == "しんしゅつ" and word["accent"] == "0"
    word = parse_word("はじめまして④初氿")
    assert word["reading"] == "はじめまして" and word["accent"] == "4"
    word = parse_word("父（ちち） ①②")
    assert word["accent"] == "1/2" and word["reading"] == "ちち"
    word = parse_word("おいしい 0③")
    assert word["accent"] == "0/3" and word["reading"] == "おいしい"
    word = parse_word("第2課 （だいにか） ①-①")
    assert word["accent"] == "1-1"
    word = parse_word("私（わたし）@")
    assert word["jp"] == "私" and word["reading"] == "わたし" and word["accent"] == "0"
    word = parse_word("友達（ともだち）O")
    assert word["reading"] == "ともだち" and word["accent"] == "0"
    word = parse_word("赤（あか） ①")
    assert word["accent"] == "1"
    word = parse_word("ユニット（unit）① <名>")
    assert word["jp"] == "ユニット" and "ゆ" in word["reading"]
    spoken = speaker_of("高橋：すみません！")
    assert spoken[0] == "高橋" and spoken[1] == "すみません！"
    assert speaker_of("意义：表示疑问。") is None
    assert speaker_of("（清晨7：50。她迟到了）") is None
    assert speaker_of("玉：あ、日本の方ですか。")[0] == "王"
    wrapped = join_open_parens([
        {"text": "（清晨7：50。不巧差一", "x": 0.03, "h": 0.02, "mid": 0.17},
        {"text": "点撞上骑自行车的王宇翔）", "x": 0.03, "h": 0.02, "mid": 0.20},
        {"text": "王：啊一！", "x": 0.03, "h": 0.02, "mid": 0.23},
    ])
    assert wrapped[0]["text"].endswith("王宇翔）") and wrapped[1]["text"] == "王：啊一！"
    assert borrow_notes("土：（京務地）あ、昨日の方ですね。", "王：（惊讶地）、昨日の方。") == "土：（惊讶地）あ、昨日の方ですね。"
    kept = join_bodies([
        {"type": "body", "text": "（王呆呆地目送高桥远去）"},
        {"type": "body", "text": "（次日，在校园内遇上了王）"},
    ])
    assert len(kept) == 2
    ja, note = peel("あ、日本の方ですか。（又看了看）こちらこそ。")
    assert "日本の方" in ja and "又看了看" in note and "（" not in ja
    assert role("学可目", 0.1, 0.025)["text"] == "学习目标"
    assert role("語法学刁要点", 0.1, 0.025)["text"] == "语法学习要点"
    assert role("あ行", 0.49, 0.021)["type"] == "head"
    assert role("練習", 0.44, 0.026)["text"] == "练习"
    assert role("照例句，完成句子。", 0.08, 0.024)["type"] == "label"
    assert role("功能：表示疑问。", 0.14, 0.024)["name"] == "功能"
    assert role("①NはNです", 0.1, 0.02)["type"] == "point"
    assert role("单元标题不会被当成目标", 0.1, 0.02) is None
    front = [{"type": "title", "text": "学习目标"}, {"type": "goal", "text": "能够用日语介绍自己。"}]
    assert is_front(front)
    assert not is_front(front + [{"type": "line", "speaker": "王", "ja": "はい。"}])
    assert simplify_text("日語的単是有声的，声週") == "日语的单是有声的，声周"
    assert simplify_text("见「簡単」") == "见「簡単」"
    assert simplify_text("絵（え） ①") == "絵（え） ①"
    assert simplify_heading("五十音図") == "五十音图"
    assert simplify_heading("1.学以下交用語") == "1.学以下交用语"
    fixed = repair_charts([
        {"type": "head", "text": "あ行"},
        {"type": "label", "text": "平假名：あいうえお"},
        {"type": "label", "text": "片假名： イウ エオ"},
        {"type": "label", "text": "例词"},
    ])
    assert fixed[1]["rows"][1]["cells"] == list("アイウエオ")
    assert fixed[2]["text"] == "例词"
    ka = repair_charts([
        {"type": "label", "text": "平假名：か きくけこ"},
        {"type": "label", "text": "片假名："},
    ])
    assert ka[0]["rows"][0]["cells"] == list("かきくけこ")
    assert ka[0]["rows"][1]["cells"] == list("カキクケコ")
    youon = repair_charts([
        {"type": "label", "text": "平假名：きゃ きゅ きょ"},
        {"type": "label", "text": "片假名：キャ"},
        {"type": "label", "text": "平假名：ぎや ぎゅ ぎょ"},
        {"type": "label", "text": "片假名："},
    ])
    assert youon[0]["rows"][0]["cells"] == ["きゃ", "きゅ", "きょ"]
    assert youon[1]["rows"][0]["cells"] == ["ぎゃ", "ぎゅ", "ぎょ"]
    assert youon[1]["rows"][1]["cells"][0] == "ギャ"
    ja_row = match_chart("平假名： じゃ じゅ じよ")
    assert ja_row["rows"][0]["cells"] == ["じゃ", "じゅ", "じょ"]
    assert ja_row["rows"][1]["cells"] == ["ジャ", "ジュ", "ジョ"]
    roma = repair_romaji_table([
        {"type": "body", "text": "罗马字标记法。黑本式和训令式不同。"},
        {"type": "body", "text": "shi"},
        {"type": "line", "ja": "じゃ"},
        {"type": "title", "text": "练习"},
    ])
    assert roma[0]["text"] == "罗马字（ローマ字）标记法"
    assert roma[2]["rows"][0]["cells"] == ["し", "shi", "si", "si"]
    assert roma[2]["rows"][-1]["cells"] == ["を", "o", "o", "wo"]
    assert roma[3]["text"] == "练习"
    assert simplify_chinese_runs("日本語の勉強") == "日本語の勉強"
    assert simplify_chinese_runs("買い物") == "買い物"
    assert simplify_chinese_runs("<変化的結果>") == "<变化的结果>"
    assert blend(
        "将假名按照音規律列成的表称“五十音圏”。日有「あいうえお」5↑",
        "将假名按照发音规律列成的表称为“五十音图”。日语有「 」5个",
    ) == "将假名按照发音规律列成的表称为“五十音图”。日语有「あいうえお」5个"
    assert blend(
        "1. 能够込速、お写日語五十音。",
        "1.能够认读、书写日语五十音图。",
    ) == "1.能够认读、书写日语五十音图。"
    assert blend("③この、その、あの、どの<指示）", "③ の、 の、 の、 の<指示）") == "③この、その、あの、どの<指示）"
    assert blend("柿（かき） ⓪", "柿（ ）①") == "柿（かき） ⓪"
    assert blend("いえ」表示否定。", "之」表示否定。").startswith("いえ」表示否定")
    assert blend(
        "え」品得郷重。在名詞語旬中，二者通常与「そうです」用、表示同意、込",
        "」显得郑重。在名词谓语句中，二者通常与「 」连用，表示同意、认",
    ).startswith("え」显得郑重")
    fixed = blend(
        "接練：司的第一達用形＋に行く／来る",
        "接续：动词的第一连用形＋ 行 来",
    )
    assert "に行" in fixed and "く来" in fixed, fixed
    assert simplify_text("元音相同捕音不同的称“段”，例如「あ（aiue0）」") == "元音相同辅音不同的称“段”，例如「あ（aiueo）」"
    joined = join_bodies([
        {"type": "body", "text": "日语有「あいうえお」5个"},
        {"type": "body", "text": "元音，在五十音图中。"},
        {"type": "body", "text": "絵（え） ①"},
    ])
    assert len(joined) == 2 and joined[0]["text"].endswith("元音，在五十音图中。")
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        selftest()
        build()
