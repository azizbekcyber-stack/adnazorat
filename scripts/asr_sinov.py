"""ASR trial (leader): rubaiSTT v2 medium (transformers + torch, MPS) on ~1 minute of Uzbek audio.
Rule: if it is not installed / not in the cache or takes longer than 60 s, faster-whisper is used instead.

    .venv/bin/python -I scripts/asr_sinov.py <audio_yoki_video> [--matn asl_matn.txt] [--til uz] [--json natija.json]

Prints model load time, transcription time (real-time factor), the text and, with --matn, WER and CER.
Models come from the local HF cache only, unless AI17_ASR_DOWNLOAD=1.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

LIMIT_S = 60.0


def wer_cer(ref: str, hyp: str) -> tuple[float, float]:
    from rapidfuzz.distance import Levenshtein

    from app.normalize import fold_key

    r, h = fold_key(ref), fold_key(hyp)
    rw, hw = r.split(), h.split()
    wer = Levenshtein.distance(rw, hw) / max(1, len(rw))
    cer = Levenshtein.distance(r.replace(" ", ""), h.replace(" ", "")) / max(1, len(r.replace(" ", "")))
    return round(wer, 3), round(cer, 3)


def run(name: str, audio, lang: str) -> dict:
    from app import video_ads as va

    t0 = time.perf_counter()
    if name == "whisper":
        va.get_whisper()
    else:
        va.get_hf_asr(name)
    load = time.perf_counter() - t0
    t1 = time.perf_counter()
    out = va._run_backend(name, audio, lang)
    took = time.perf_counter() - t1
    return {"model": name, "yuklash_s": round(load, 1), "transkripsiya_s": round(took, 1),
            "audio_s": round(len(audio) / 16000, 1), "rtf": round(took / max(0.1, len(audio) / 16000), 3),
            "matn": " ".join(s["matn"] for s in out["segmentlar"]), "segmentlar": out["segmentlar"],
            "manba": out["manba"]}


def main(argv: list[str] | None = None) -> int:
    from app import video_ads as va

    ap = argparse.ArgumentParser(description="ASR sinovi: rubaiSTT (MPS) va faster-whisper")
    ap.add_argument("audio")
    ap.add_argument("--matn", help="asl matn fayli (WER/CER uchun)")
    ap.add_argument("--til", default="uz")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as d:
        wav = va.extract_audio(args.audio, Path(d) / "a.wav")
        audio = va._read_wav(wav)
    cfg = va.asr_config()
    results, chosen = [], None
    for name in dict.fromkeys([cfg["uz"] if args.til == "uz" else cfg["ru"], "whisper"]):
        try:
            r = run(name, audio, args.til)
        except Exception as e:  # noqa: BLE001
            r = {"model": name, "xato": f"{type(e).__name__}: {str(e)[:300]}"}
        if "xato" not in r and args.matn:
            r["wer"], r["cer"] = wer_cer(Path(args.matn).read_text(encoding="utf-8"), r["matn"])
        results.append(r)
        print(json.dumps({k: v for k, v in r.items() if k != "segmentlar"}, ensure_ascii=False, indent=1))
        if "xato" not in r and r["transkripsiya_s"] <= LIMIT_S:
            chosen = name
            break
        print(f"-> {name}: {'ishlamadi' if 'xato' in r else f'{LIMIT_S:.0f} s dan uzoq'}, keyingisi sinaladi")
    print(f"\nTanlangan: {chosen or 'hech biri (ASR ishlamadi)'}")
    if args.json:
        Path(args.json).write_text(json.dumps({"tanlangan": chosen, "natijalar": results}, ensure_ascii=False,
                                              indent=1), encoding="utf-8")
    return 0 if chosen else 1


if __name__ == "__main__":
    raise SystemExit(main())
