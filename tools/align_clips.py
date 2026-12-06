#!/usr/bin/env python3
"""把课文、单词录音按句、按词切开，写成 data/clips.json。"""
import array
import json
import re
import subprocess
import wave
from pathlib import Path

import mlx_whisper
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
def audio_root():
    directory = ROOT / "mp3"
    for _ in range(4):
        if (directory / "正文").is_dir():
            return directory
        nested = directory / "综合日语第一册第三版MP3"
        if not nested.is_dir():
            break
        directory = nested
    return ROOT / "mp3"


AUDIO = audio_root()
WAV = Path("/tmp/yanqu-audio")
MODEL = "mlx-community/whisper-small-mlx"
BOOK_ALIAS = {
    "4-2": "4-2课文音频.mp3",
    "4-3": "4-3课文音频.mp3",
    "10-3": "10-3课文音频.mp3",
    "11-1": "11-1课文音频.mp3",
}


def hira(text):
    return "".join(chr(ord(ch) - 0x60) if "\u30a1" <= ch <= "\u30f6" else ch for ch in text or "")


def clean(text):
    return re.sub(r"[^0-9a-z\u3040-\u309f\u4e00-\u9fff]", "", hira(text).lower())


def dist(a, b):
    if abs(len(a) - len(b)) > 1:
        return 9
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def score(word, text):
    jp, rd, token = clean(word["jp"]), clean(word["reading"]), clean(text)
    if not token:
        return -2
    if rd and token == rd:
        return 8
    if jp and token == jp:
        return 8
    if jp and len(jp) >= 2 and len(token) >= 2 and len(jp) == len(token) and dist(token, jp) <= 1:
        return 6
    if rd and len(rd) >= 3 and len(token) >= 3 and abs(len(token) - len(rd)) <= 1 and (rd in token or token in rd):
        return 5
    if jp and len(jp) >= 2 and jp in token and len(token) - len(jp) <= 1:
        return 5
    return -2


def silence(path):
    wav = wave.open(str(path))
    rate = wav.getframerate()
    count = wav.getnframes()
    samples = array.array("h")
    samples.frombytes(wav.readframes(count))
    win = 0.02
    step = int(rate * win)
    flags = []
    for i in range(0, len(samples) - step, step):
        chunk = samples[i:i + step]
        flags.append((sum(x * x for x in chunk) / len(chunk)) ** 0.5 > 500)
    spans = []
    start = None
    for i, flag in enumerate(flags):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            spans.append([start, i])
            start = None
    if start is not None:
        spans.append([start, len(flags)])
    merged = []
    for begin, end in spans:
        if merged and (begin - merged[-1][1]) * win < 0.40:
            merged[-1][1] = end
        else:
            merged.append([begin, end])
    total = count / rate
    clips = []
    for begin, end in merged:
        if (end - begin) * win < 0.12:
            continue
        clips.append((round(max(0.0, begin * win - 0.08), 2), round(min(total, end * win + 0.18), 2)))
    return clips


def load_audio(path):
    wav = wave.open(str(path))
    rate = wav.getframerate()
    audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if rate == 16000:
        return audio
    size = int(len(audio) * 16000 / rate)
    return np.interp(np.linspace(0, len(audio) - 1, size), np.arange(len(audio)), audio).astype(np.float32)


def to_wav(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1000 and dest.stat().st_mtime >= src.stat().st_mtime:
        return dest
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@44100", "-c", "1", str(src), str(dest)],
        check=True,
    )
    return dest


def transcribe(path, clips=None):
    options = {
        "path_or_hf_repo": MODEL,
        "language": "ja",
        "temperature": 0,
        "verbose": False,
        "condition_on_previous_text": False,
    }
    if clips:
        flat = []
        for start, end in clips:
            flat.extend([start, end])
        options["clip_timestamps"] = flat
    result = mlx_whisper.transcribe(load_audio(path), **options)
    return result["segments"]


def align_words(words, clips, texts):
    rows, cols = len(words), len(texts)
    neg = -10**9
    best = [[neg] * (cols + 1) for _ in range(rows + 1)]
    back = [[None] * (cols + 1) for _ in range(rows + 1)]
    best[0][0] = 0
    for i in range(rows + 1):
        for j in range(cols + 1):
            if best[i][j] <= neg / 2:
                continue
            if j < cols and best[i][j] > best[i][j + 1]:
                best[i][j + 1] = best[i][j]
                back[i][j + 1] = (i, j, False)
            if i < rows and best[i][j] - 0.4 > best[i + 1][j]:
                best[i + 1][j] = best[i][j] - 0.4
                back[i + 1][j] = (i, j, False)
            if i < rows and j < cols:
                gained = score(words[i], texts[j])
                if gained > 0 and best[i][j] + gained > best[i + 1][j + 1]:
                    best[i + 1][j + 1] = best[i][j] + gained
                    back[i + 1][j + 1] = (i, j, True)
    pairs = {}
    i, j = rows, cols
    while back[i][j]:
        prev_i, prev_j, matched = back[i][j]
        if matched:
            pairs[str(prev_i)] = [clips[prev_j][0], clips[prev_j][1]]
        i, j = prev_i, prev_j
    return pairs


def align_lines(lines, segments):
    chars = []
    for seg in segments:
        text = clean(seg["text"])
        if not text:
            continue
        span = max(0.2, seg["end"] - seg["start"])
        for index, ch in enumerate(text):
            chars.append((ch, seg["start"] + span * index / len(text), seg["start"] + span * (index + 1) / len(text)))
    stream = "".join(ch for ch, _, _ in chars)
    pos = 0
    found = {}
    for index, ja in lines:
        key = clean(ja)
        if len(key) < 4:
            continue
        kana = "".join(ch for ch in key if "\u3040" <= ch <= "\u309f")
        hits = []
        if len(key) >= 2:
            at = stream.find(key, pos)
            if at >= 0:
                hits.append((at, len(key)))
        for length in range(4, len(kana) + 1):
            for start in range(0, len(kana) - length + 1):
                at = stream.find(kana[start:start + length], pos)
                if at >= 0:
                    hits.append((at, length))
        if not hits:
            continue
        at, used = max(hits, key=lambda item: item[1] * 4 - (item[0] - pos) * 0.08)
        start = max(0, chars[at][1] - 0.12)
        if found:
            previous = list(found.values())[-1][1]
            if start < previous - 0.35:
                continue
        end = chars[min(at + used - 1, len(chars) - 1)][2] + 0.28
        limit = max(2.2, len(key) * 0.38)
        if end - start > limit:
            end = start + limit
        found[str(index)] = [round(start, 2), round(end, 2)]
        pos = at + max(1, used // 2)
    return found


def book_file(unit_id):
    name = BOOK_ALIAS.get(unit_id, f"{unit_id}.mp3")
    path = AUDIO / "正文" / name
    return path if path.exists() else None


def vocab_file(unit_id):
    path = AUDIO / "单词表" / f"{unit_id}.mp3"
    return path if path.exists() else None


def main():
    course = json.loads((DATA / "course.json").read_text())
    vocab = json.loads((DATA / "vocab.json").read_text())
    clips = {"book": {}, "vocab": {}}
    only = set(__import__("sys").argv[1:])
    for lesson in course["lessons"]:
        for unit in lesson["units"]:
            if only and unit["id"] not in only:
                continue
            src = book_file(unit["id"])
            if not src:
                continue
            wav = to_wav(src, WAV / f"book-{unit['id']}.wav")
            lines = [(i, block.get("ja") or "") for i, block in enumerate(unit["blocks"]) if block.get("type") == "line"]
            found = align_lines(lines, transcribe(wav))
            clips["book"][unit["id"]] = found
            print(f"课文 {unit['id']} {len(found)}/{len(lines)}", flush=True)
    for lesson in vocab["lessons"]:
        if lesson.get("id") == "cast":
            continue
        for unit in lesson["units"]:
            if only and unit["id"] not in only:
                continue
            src = vocab_file(unit["id"])
            if not src:
                continue
            wav = to_wav(src, WAV / f"vocab-{unit['id']}.wav")
            words = [word for group in unit["groups"] for word in group["words"]]
            pieces = silence(wav)
            texts = [seg["text"].strip() for seg in transcribe(wav, pieces)]
            found = align_words(words, pieces, texts)
            clips["vocab"][unit["id"]] = found
            print(f"单词 {unit['id']} {len(found)}/{len(words)}", flush=True)
    if only:
        print(json.dumps(clips, ensure_ascii=False, indent=2))
        return
    (DATA / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, separators=(",", ":")))
    print("wrote", DATA / "clips.json", flush=True)


if __name__ == "__main__":
    main()
