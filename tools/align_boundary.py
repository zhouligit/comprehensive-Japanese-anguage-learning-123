#!/usr/bin/env python3
"""单元交界处的练习词记在下一单元，录音在上一单元末尾。把这些词对到上一单元。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from align_clips import WAV, align_words, silence, transcribe

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def texts_for(wav, pieces):
    texts = [""] * len(pieces)
    if not pieces:
        return texts
    for seg in transcribe(wav, pieces):
        mid = (float(seg["start"]) + float(seg["end"])) / 2
        best = min(range(len(pieces)), key=lambda i: abs((pieces[i][0] + pieces[i][1]) / 2 - mid))
        texts[best] = (texts[best] + " " + seg["text"]).strip()
    return texts


def main():
    vocab = json.loads((DATA / "vocab.json").read_text())
    clips = json.loads((DATA / "clips.json").read_text())
    added = 0
    for lesson in vocab["lessons"]:
        if lesson.get("id") == "cast":
            continue
        units = lesson["units"]
        for index, unit in enumerate(units):
            if index == 0:
                continue
            prev = units[index - 1]
            row = clips["vocab"].setdefault(unit["id"], {})
            words = [word for group in unit["groups"] for word in group["words"]]
            prefix = []
            for word_index, word in enumerate(words):
                if str(word_index) in row:
                    break
                prefix.append((word_index, word))
            prev_row = clips["vocab"].get(prev["id"]) or {}
            wav = WAV / f"vocab-{prev['id']}.wav"
            own = [item for item in prev_row.values() if len(item) == 2]
            if not prefix or not own or not wav.exists():
                continue
            last_end = max(item[1] for item in own)
            pieces = [clip for clip in silence(wav) if clip[0] >= last_end - 0.35]
            texts = texts_for(wav, pieces)
            found = align_words([word for _, word in prefix], pieces, texts)
            print(f"\n{unit['id']} <- {prev['id']} 尾部 {len(pieces)} 段，对上 {len(found)}/{len(prefix)}", flush=True)
            for local, (word_index, word) in enumerate(prefix):
                hit = found.get(str(local))
                heard = ""
                if hit:
                    for piece, text in zip(pieces, texts):
                        if piece[0] == hit[0] and piece[1] == hit[1]:
                            heard = text
                            break
                    row[str(word_index)] = [hit[0], hit[1], prev["id"]]
                    added += 1
                    print(f"  {word['jp']} {word['reading']} {hit[0]:.2f}-{hit[1]:.2f} {heard}", flush=True)
                else:
                    print(f"  未对上 {word['jp']} {word['reading']}", flush=True)
    (DATA / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, separators=(",", ":")))
    print(f"\nadded {added}", flush=True)


if __name__ == "__main__":
    main()
