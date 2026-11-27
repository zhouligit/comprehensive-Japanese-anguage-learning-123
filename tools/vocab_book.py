#!/usr/bin/env python3
"""单词分册单独成册：目录、分课生词、练习用词、出场人名，以及页上的黄笔和红笔。"""

import json
import re
import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract as ex

ROOT = ex.ROOT
CACHE = ex.CACHE
OUT = ROOT / "data" / "vocab.json"

LESSONS = [
    (2, "新生活", [(1, 1), (2, 4), (3, 6)]),
    (3, "キャンパス・スケジュール", [(1, 9), (2, 11), (3, 14)]),
    (4, "日本語の勉強", [(1, 17), (2, 19), (3, 21)]),
    (5, "高橋さんの留学生活", [(1, 23), (2, 25), (3, 27)]),
    (6, "スピーチコンテスト応援", [(1, 30), (2, 32), (3, 34)]),
    (7, "案内", [(1, 38), (2, 40), (3, 43)]),
    (8, "学生生活", [(1, 46), (2, 47), (3, 50)]),
    (9, "買い物", [(1, 52), (2, 55), (3, 57)]),
    (10, "ルールとマナー", [(1, 59), (2, 60), (3, 62)]),
    (11, "京劇と歌舞伎", [(1, 64), (2, 67), (3, 69)]),
    (12, "年末", [(1, 73), (2, 74), (3, 75)]),
]
TOC_PAGE = {
    (lesson, unit): page
    for lesson, _title, units in LESSONS
    for unit, page in units
}

CAST = [
    (2, [
        ("王宇翔", "おううしょう", "1-1", "固名", "王宇翔"),
        ("高橋美穂", "たかはしみほ", "2-1", "固名", "高桥美穗"),
        ("鈴木真一", "すずきしんいち", "0-0", "固名", "铃木真一"),
        ("張光輝", "ちょうこうき", "1-1", "固名", "张光辉"),
        ("キム", "きむ", "1", "固名", "（韩国姓氏）金"),
        ("トム", "とむ", "1", "固名", "汤姆"),
        ("スミス", "すみす", "1", "固名", "史密斯"),
    ]),
    (3, [
        ("赵媛媛", "ちょうえんえん", "1-1", "固名", "赵媛媛"),
        ("山田香織", "やまだかおり", "0-0", "固名", "山田香织"),
        ("呉", "ご", "1", "固名", "吴"),
    ]),
    (4, [
        ("陳", "ちん", "1", "固名", "陈"),
        ("黄", "こう", "1", "固名", "黄"),
        ("劉", "りゅう", "1", "固名", "刘"),
        ("孫", "そん", "1", "固名", "孙"),
        ("三保健介", "みほけんすけ", "0-1", "固名", "三保健介"),
        ("林", "りん", "1", "固名", "林"),
    ]),
    (5, [("李東", "りとう", "1-1", "固名", "李东")]),
    (6, [
        ("胡", "こ", "1", "固名", "胡"),
        ("遠藤", "えんどう", "1", "固名", "远藤"),
        ("鄭", "てい", "1", "固名", "郑"),
        ("鄭文秀", "ていぶんしゅう", "1-1", "固名", "郑文秀"),
    ]),
    (7, [
        ("毛沢東", "もうたくとう", "5", "固名", "毛泽东（1893–1976）"),
        ("始皇帝", "しこうてい", "2", "固名", "秦始皇"),
    ]),
    (8, [("村井", "むらい", "1", "固名", "村井")]),
    (9, [("加藤直子", "かとうなおこ", "5", "固名", "加藤直子")]),
    (10, [("渡辺美咲", "わたなべみさき", "0-4", "固名", "渡边美咲")]),
    (11, [("お国", "おくに", "0", "固名", "阿国（出云阿国，约1572–?）")]),
]

ACCENT_RE = re.compile(
    r"(?:[⓪◎①②③④⑤⑥⑦⑧⑨⑩0-9]+(?:[-－−–—][⓪◎①②③④⑤⑥⑦⑧⑨⑩0-9]+)+|[⓪◎①②③④⑤⑥⑦⑧⑨⑩])\s*$"
)


def printed_page(number):
    return number - 3


def take_accent(text):
    match = ACCENT_RE.search(text)
    if not match or not ex.KANA.search(text[:match.start()] or text):
        return text, ""
    raw = match.group(0).strip()
    accent = "".join(ex.CIRCLED.get(ch, ch) for ch in raw)
    for src in ("－", "−", "–", "—"):
        accent = accent.replace(src, "-")
    return text[:match.start()].strip(), accent


def lesson_head(text):
    if re.search(r"[（(]", text):
        return None
    match = re.match(r"^第\s*(\d+)\s*課\s*(.*)$", text.strip())
    if not match or len(text) > 22:
        return None
    return int(match.group(1))


def unit_head(text):
    match = re.match(r"^ユニット\s*(\d+)\s*$", text.strip())
    return int(match.group(1)) if match else None


def section_of(text):
    compact = re.sub(r"\s+", "", text)
    if compact in {"新出単語", "新出单語", "新出語"}:
        return "new"
    if compact.startswith("練習用") or compact.startswith("练习用"):
        return "drill"
    return None


def clean_gloss(text):
    text = (text or "").replace("〉", ">").replace("〈", "<")
    if ">" in text:
        text = text.rsplit(">", 1)[-1]
    text = re.sub(r"^[<＜][^>＞]{0,14}", "", text)
    text = ex.simplify_text(text)
    text = re.sub(r"^<[^>]{0,16}>", "", text).strip(" ;；")
    text = re.sub(r"\s+", "", text)
    return text


def ink_rows(page):
    pix = page.get_pixmap(matrix=fitz.Matrix(0.7, 0.7), alpha=False)
    width, height, channels = pix.width, pix.height, pix.n
    data = pix.samples
    yellow = [0] * height
    red_left = [0] * height
    red_word = [0] * height
    stop = int(width * 0.78) * channels
    margin = int(width * 0.12) * channels
    for yy in range(height):
        row = data[yy * width * channels:(yy + 1) * width * channels]
        for index in range(0, stop, channels):
            red_ch, green, blue = row[index], row[index + 1], row[index + 2]
            if red_ch > 200 and green > 175 and blue < 200 and (red_ch + green) / 2 - blue > 35:
                yellow[yy] += 1
            if red_ch > 145 and red_ch > green + 45 and red_ch > blue + 45 and green < 150 and blue < 150:
                if index < margin:
                    red_left[yy] += 1
                else:
                    red_word[yy] += 1
    return yellow, red_left, red_word, height


def marked(yellow, red_left, red_word, height, mid):
    center = int(mid * height)
    # 页眉的黄注、页脚的红色装订花边不算在词上。
    fresh = mid > 0.15 and sum(yellow[max(0, center - 5):center + 6]) > 40
    # 红笔圈得很细，和页脚花边的颜色混在一起，标出来会把没改过的词也圈上。黄底是书上写明的新增。
    return fresh, False


def page_words(number, page, lesson, unit, section):
    ja = ex.load(CACHE / f"vocab-{number}-ja.json")
    zh = ex.load(CACHE / f"vocab-{number}-zh.json")
    ja_rows = ex.rows_of([item for item in ja if item["x"] < 0.82])
    zh_rows = [row for row in ex.rows_of(zh) if not re.fullmatch(r"[0-9]+-[0-9]+", row["text"])]
    yellow, red_left, red_word, height = ink_rows(page)
    kept = []
    for row in ja_rows:
        text = re.sub(r"^[•·○●\s]+", "", row["text"])
        found = section_of(text)
        if found:
            section = found
            continue
        head = lesson_head(text)
        if head:
            lesson = (head, dict((no, title) for no, title, _units in LESSONS).get(head, ""))
            continue
        found_unit = unit_head(text)
        if found_unit:
            unit = (found_unit, "")
            continue
        pos = ""
        pos_match = re.search(r"<([^>]{1,16})>", text)
        if pos_match:
            pos = ex.pos_norm(pos_match.group(1))
            text = (text[:pos_match.start()] + " " + text[pos_match.end():]).strip()
        bare, accent = take_accent(text)
        word = ex.parse_word(bare)
        if not word or lesson is None:
            continue
        if accent:
            word["accent"] = accent
        if pos and not word["pos"]:
            word["pos"] = pos
        word["sub"] = row["items"][0]["x"] >= 0.125
        word["section"] = section
        fresh, ink = marked(yellow, red_left, red_word, height, row["mid"])
        word["fresh"] = fresh
        word["ink"] = ink
        word["page"] = printed_page(number)
        kept.append((row, word))
    buckets = {id(word): [] for _row, word in kept}
    for gloss in zh_rows:
        if not kept:
            break
        row, word = min(kept, key=lambda pair: abs(pair[0]["mid"] - gloss["mid"]))
        if abs(row["mid"] - gloss["mid"]) > 0.035:
            continue
        zh_text = clean_gloss(gloss["text"])
        if zh_text and not re.fullmatch(r"[0-9]+", zh_text):
            buckets[id(word)].append((gloss["mid"], zh_text))
    found = []
    for _row, word in kept:
        word["zh"] = "".join(part for _mid, part in sorted(buckets[id(word)]))
        word["lesson"] = lesson[0]
        word["unit"] = unit[0] if unit else 1
        found.append(word)
    return found, lesson, unit, section


def pack_words(words):
    groups = []
    for word in words:
        name = "练习用单词" if word["section"] == "drill" else "新出单词"
        if not groups or groups[-1]["name"] != name:
            groups.append({"name": name, "words": []})
        groups[-1]["words"].append({
            "jp": word["jp"],
            "reading": word["reading"],
            "accent": word["accent"],
            "pos": word["pos"],
            "zh": word["zh"],
            "sub": word["sub"],
            "fresh": word["fresh"],
            "ink": word["ink"],
            "page": word["page"],
        })
    return groups


def build():
    vocab = fitz.open(ex.VOCAB)
    lesson = (2, "新生活")
    unit = (1, "")
    section = "new"
    by_unit = {}
    for number in range(4, 81):
        _head_lesson, _head_unit, header = ex.page_header(ex.load(CACHE / f"vocab-{number}-head.json"))
        head_lesson = ex.lesson_of(header)
        if head_lesson and head_lesson[0] in dict((no, title) for no, title, _u in LESSONS):
            lesson = (head_lesson[0], dict((no, title) for no, title, _u in LESSONS)[head_lesson[0]])
        found_unit = ex.unit_of(header)
        if found_unit:
            unit = found_unit
        code = re.search(r"(\d{1,2})\s*[-－]\s*(\d)", header)
        if code and int(code.group(1)) == lesson[0]:
            unit = (int(code.group(2)), "")
        words, lesson, unit, section = page_words(number, vocab[number - 1], lesson, unit, section)
        for word in words:
            by_unit.setdefault((word["lesson"], word["unit"]), []).append(word)

    lessons = []
    for lesson_no, title, units in LESSONS:
        packed = []
        for unit_no, toc_page in units:
            words = by_unit.get((lesson_no, unit_no), [])
            pages = sorted({word["page"] for word in words})
            packed.append({
                "id": f"{lesson_no}-{unit_no}",
                "no": unit_no,
                "page": toc_page,
                "pages": pages,
                "groups": pack_words(words),
            })
        lessons.append({"id": lesson_no, "title": title, "units": packed})

    cast_units = []
    for lesson_no, people in CAST:
        cast_units.append({
            "id": f"cast-{lesson_no}",
            "no": lesson_no,
            "page": 78 if lesson_no <= 8 else 79,
            "pages": [78 if lesson_no <= 8 else 79],
            "groups": [{
                "name": f"第{lesson_no}课",
                "words": [
                    {
                        "jp": jp, "reading": reading, "accent": accent, "pos": pos, "zh": zh,
                        "sub": False, "fresh": False, "ink": False,
                        "page": 78 if lesson_no <= 8 else 79,
                    }
                    for jp, reading, accent, pos, zh in people
                ],
            }],
        })
    lessons.append({
        "id": "cast",
        "title": "出场人名",
        "units": cast_units,
    })

    book = {
        "title": "综合日语 第一册",
        "edition": "第三版",
        "part": "单词分册",
        "note": "黄底是书上用黄色标出的新增词。红笔圈在声调上的改动比较细，这一页没有逐个另标，声调仍照这一行印出来的数字。",
        "lessons": lessons,
    }
    OUT.write_text(json.dumps(book, ensure_ascii=False, indent=1))
    total = sum(len(group["words"]) for lesson in lessons for unit in lesson["units"] for group in unit["groups"])
    fresh = sum(1 for lesson in lessons for unit in lesson["units"] for group in unit["groups"] for word in group["words"] if word["fresh"])
    ink = sum(1 for lesson in lessons for unit in lesson["units"] for group in unit["groups"] for word in group["words"] if word["ink"])
    print(f"写出 {OUT}  词 {total}  新增 {fresh}  红笔 {ink}", flush=True)
    return book


def check(book):
    def words_of(unit_id):
        for lesson in book["lessons"]:
            for unit in lesson["units"]:
                if unit["id"] == unit_id:
                    return [word for group in unit["groups"] for word in group["words"]]
        return []

    first = words_of("2-1")
    assert any(word["reading"] == "しんしゅったんご" and not word["fresh"] for word in first), first[:2]
    dai = next(word for word in first if word["jp"] == "第2課")
    assert dai["accent"] == "1-1", dai
    assert any(word["jp"] == "新出" and word["sub"] for word in first)
    drill = [word for group in next(unit for lesson in book["lessons"] if lesson["id"] == 2 for unit in lesson["units"] if unit["id"] == "2-1")["groups"] if group["name"] == "练习用单词" for word in group["words"]]
    watashi = next(word for word in drill if word["reading"].startswith("わたし"))
    assert watashi["zh"].endswith("我") and ">" not in watashi["zh"]
    assert words_of("7-3"), "第7课单元3是空的"
    names = words_of("cast-2")
    assert names[0]["jp"] == "王宇翔" and names[0]["zh"] == "王宇翔"
    assert any(word["jp"] == "お国" for word in words_of("cast-11"))
    assert all(len(lesson["units"]) == 3 for lesson in book["lessons"] if isinstance(lesson["id"], int))
    print("vocab check ok")


if __name__ == "__main__":
    check(build())
