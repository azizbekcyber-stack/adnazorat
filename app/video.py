"""Minimal video analysis (docs/11): frames -> OCR -> merged text -> rules.

  * Frames are read with OpenCV (installed with RapidOCR; its bundled FFmpeg DLL is LGPL-2.1, used unmodified:
    THIRD_PARTY.md). The video is probed every 0.5 s; a frame is kept every ~2 s or when the scene changes,
    at most 60 frames; videos longer than 3 minutes are refused.
  * Every kept frame goes through OCR; a line seen in several frames is merged (fuzzy match of the folded text),
    so the rules see each on-screen text once.
  * Every finding gets the frames where its text was seen (time in seconds + boxes on that frame): evidence.
  * A missing mandatory warning is SARIQ, not QIZIL: the warning may have been on screen between the sampled
    frames (the same reasoning as for camera photos, leader).
  * No speech-to-text yet: it needs a new model and a licence check, the leader decides.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_SECONDS = 180.0
MAX_FRAMES = 60
EVERY_S = 2.0
PROBE_S = 0.5
SCENE_DIFF = 0.05  # mean absolute difference of 64x36 grey thumbnails (0..1) -> scene change
SCENE_MIN_GAP_S = 1.0  # a scene-triggered frame at most every second (camera motion is not a new scene)
MERGE_RATIO = 88.0  # rapidfuzz ratio of folded lines -> the same on-screen text
VIDEO_NOTE = ("Video: ogohlantirish olingan kadrlar orasida (har ~2 soniyada bitta kadr) ko'ringan yoki mayda bo'lgani "
              "uchun o'qilmagan bo'lishi mumkin, shuning uchun QIZIL emas.")


class VideoError(ValueError):
    pass


@dataclass
class VideoFrame:
    index: int
    t: float  # seconds from the start
    image: Any  # numpy BGR
    scene: bool  # kept because the scene changed (not only by the 2 s step)


@dataclass
class ScreenLine:
    text: str
    key: str
    score: float
    occurrences: list[tuple[int, float, list]] = field(default_factory=list)  # (frame index, t, box)


@dataclass
class VideoAnalysis:
    info: dict
    frames: list[VideoFrame]
    lines: list[ScreenLine]
    result: Any  # app.rules.AnalysisResult
    finding_frames: dict[int, list[dict]]
    frame_line_counts: list[int]
    ocr_ms: float
    llm: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = self.result.to_dict()
        for i, f in enumerate(d["topilmalar"]):
            f["kadrlar"] = self.finding_frames.get(i, [])
        d["video"] = {
            **self.info,
            "olingan_kadrlar": len(self.frames),
            "kadrlar": [{"indeks": fr.index, "vaqt_s": round(fr.t, 2), "sahna_almashdi": fr.scene,
                         "satrlar": self.frame_line_counts[fr.index]} for fr in self.frames],
            "satrlar": [{"matn": ln.text, "birinchi_vaqt_s": round(ln.occurrences[0][1], 2),
                         "kadrlar": sorted({o[0] for o in ln.occurrences})} for ln in self.lines],
            "ocr_vaqt_ms": round(self.ocr_ms, 1),
            "nutq": None,  # speech-to-text: not yet (needs the leader's decision)
        }
        return d


def read_frames(path: str | Path, every_s: float = EVERY_S, probe_s: float = PROBE_S,
                scene_diff: float = SCENE_DIFF, max_frames: int = MAX_FRAMES,
                max_seconds: float = MAX_SECONDS) -> tuple[list[VideoFrame], dict]:
    import cv2
    import numpy as np

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoError("Video ochilmadi: format qo'llanmaydi yoki fayl buzilgan (mp4, mov, webm)")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if fps <= 0 or fps > 240:
            fps = 25.0  # unknown frame rate: assume a common one
        duration = total / fps if total > 0 else None
        if duration is not None and duration > max_seconds + 0.5:
            raise VideoError(f"Video {duration:.0f} s: 3 daqiqadan uzun videolar qabul qilinmaydi")
        step = max(1, round(fps * probe_s))
        frames: list[VideoFrame] = []
        last_t, last_thumb, i = -1e9, None, 0
        while True:
            if not cap.grab():
                break
            if i % step == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    break
                t = i / fps
                if t > max_seconds + 0.5:
                    raise VideoError("3 daqiqadan uzun videolar qabul qilinmaydi")
                thumb = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 36)).astype(np.float32) / 255.0
                diff = float(np.mean(np.abs(thumb - last_thumb))) if last_thumb is not None else 1.0
                changed = last_thumb is not None and diff >= scene_diff
                if t - last_t >= every_s - 1e-6 or (changed and t - last_t >= SCENE_MIN_GAP_S - 1e-6):
                    frames.append(VideoFrame(len(frames), t, frame, changed))
                    last_t, last_thumb = t, thumb
            i += 1
    finally:
        cap.release()
    if not frames:
        raise VideoError("Videodan kadr olinmadi")
    if len(frames) > max_frames:  # keep scene changes first, then evenly spaced frames
        scene = [f for f in frames if f.scene][: max_frames // 2]
        rest = [f for f in frames if not f.scene]
        need = max_frames - len(scene)
        picked = [rest[round(k * (len(rest) - 1) / max(1, need - 1))] for k in range(need)] if need > 0 else []
        chosen = sorted({id(f): f for f in scene + picked}.values(), key=lambda f: f.t)
        frames = [VideoFrame(k, f.t, f.image, f.scene) for k, f in enumerate(chosen)]
    info = {"davomiylik_s": round(duration if duration is not None else i / fps, 2), "fps": round(fps, 2),
            "olcham": [width, height], "jami_kadrlar": total or i}
    return frames, info


def analyze_video(path: str | Path, *, source_type: str | None = None, channel: str | None = None,
                  channel_type: str | None = None, caption: str = "", reference_date: Any = None,
                  reference_source: str | None = None, model: Any = None, force: bool = False, ocr: Any = None,
                  engine: Any = None, resolver: Any = None, frames: list[VideoFrame] | None = None,
                  info: dict | None = None) -> VideoAnalysis:
    from rapidfuzz import fuzz

    from .normalize import fold_key
    from .ocr import get_ocr
    from .rules import get_engine

    engine = engine or get_engine()
    ocr = ocr or get_ocr()
    if frames is None:
        frames, info = read_frames(path)
    t0 = time.perf_counter()
    lines: list[ScreenLine] = []
    counts: list[int] = []
    for fr in frames:
        o = ocr(fr.image)
        counts.append(len(o.lines))
        for line in o.lines:
            key = fold_key(line.text)
            if len(key.replace(" ", "")) < 2:
                continue
            same = next((ln for ln in lines if fuzz.ratio(key, ln.key) >= MERGE_RATIO), None)
            if same is None:
                same = ScreenLine(line.text, key, line.score)
                lines.append(same)
            elif line.score > same.score and len(line.text) >= len(same.text):
                same.text, same.score = line.text, line.score  # keep the best reading
            same.occurrences.append((fr.index, fr.t, line.box))
    ocr_ms = (time.perf_counter() - t0) * 1000

    prefix = caption.strip() + "\n" if caption and caption.strip() else ""
    offsets: list[tuple[int, int]] = []
    pos = len(prefix)
    for ln in lines:
        offsets.append((pos, pos + len(ln.text)))
        pos += len(ln.text) + 1
    text = prefix + "\n".join(ln.text for ln in lines)
    extra = model.predict_proba_dict(text) if model is not None else None
    res = engine.analyze(text, source_type=source_type, channel=channel, channel_type=channel_type,
                         extra_categories=extra, input_type="image", force=force, reference_date=reference_date,
                         reference_source=reference_source, small_print=True, small_print_note=VIDEO_NOTE)
    llm_stats: dict = {}
    if resolver is not None:
        res, llm_stats = resolver(text, res, {"source_type": source_type, "channel": res.channel})

    finding_frames: dict[int, list[dict]] = {}
    for idx, f in enumerate(res.findings):
        per_frame: dict[int, dict] = {}
        for s in f.spans + f.evidence:
            for li, (a, b) in enumerate(offsets):
                if a < s.end and s.start < b:
                    for fi, t, box in lines[li].occurrences:
                        item = per_frame.setdefault(fi, {"indeks": fi, "vaqt_s": round(t, 2), "joylar": []})
                        if box not in item["joylar"]:
                            item["joylar"].append(box)
        finding_frames[idx] = [per_frame[k] for k in sorted(per_frame)]
    return VideoAnalysis(info or {}, frames, lines, res, finding_frames, counts, ocr_ms, llm_stats)
