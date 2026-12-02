"""Image -> text with RapidOCR (PP-OCRv5 ONNX models on CPU), then -> rule engine.

Text detection runs once. Every detected line is recognised by two PP-OCRv5 models, Latin and
Cyrillic, and the reading with the higher confidence is kept (Uzbek ads mix both scripts).
Each line keeps its text, box (4 points, original image coordinates) and confidence, so a finding
can be drawn on the image and small print can be measured (R-YASHIRIN-SHART, 16-m.).

CLI:  python -m app.ocr rasm.png [--json] [--vis belgilangan.png] [--source-type tg_uchinchi_tomon]
Models are downloaded by RapidOCR on first use (SHA256-checked, ~20 MB).
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

SMALL_TEXT_RATIO = 0.35  # line height / tallest line height below this (and < 0.5 median) -> "mayda shrift"
DEFAULT_REC_LANGS = ("latin", "cyrillic")
# Camera photos (B-set: 4080x3072 street and metro banners) have small print far below the main text. Chosen
# before measuring the B-set: detection on images larger than PHOTO_SIDE runs at PHOTO_DET_LIMIT instead of
# 1280, and every line is recognised from a crop of the ORIGINAL image (not the downsized one).
PHOTO_SIDE = 2500
PHOTO_DET_LIMIT = 2048
# 6-m. 4-band: the translation's letters must be smaller than the state-language text. Ratio of median line
# heights (Russian / Uzbek) at or above this -> SARIQ "not smaller" (5% allowance for perspective).
TRANSLATION_HEIGHT_RATIO = 0.95
# A line read with at least this confidence counts as reliably read. Calibrated on DEV data only:
# scripts/calibrate_ocr.py sintetik --n 150 (seed 7): 150 Telegram-like images, 379 small lines of known text
# (thumbnails, 7-18 px, low contrast, blur). Confidence >= 0.90: 95% of lines with CER <= 0.10; 0.85-0.90: 40%.
RELIABLE_SCORE = 0.90
# R-YASHIRIN-SHART small print counts only when the small line carries a condition sign (leader,
# docs/03 "muhim shartni yashirish"): "*", %, muddat, kredit, to'lov, shartlar, batafsil (+ Russian equivalents).
CONDITION_RE = re.compile(r"[*%]|\b(?:muddat|kredit|tolov|shart|batafsil|srok|oplat|platej|platyoj|rassrochk|usloviy|podrobn)\w*")
# Claude reads a camera photo (LLM_MODE=claude, leader) when the OCR is unreliable: unread blocks, or at
# least LOW_CONF_MIN lines and LOW_CONF_SHARE of all lines below RELIABLE_SCORE.
LOW_CONF_MIN = 3
LOW_CONF_SHARE = 0.25
# small-print policies: "yangi" = leader (2nd decision), "eski" = first version, "yoq" = off (diagnostics)
SMALL_PRINT_POLICIES = ("yangi", "eski", "yoq")
# Tilted photos (team's dev photos: a roll-up stand at 4-7 degrees). Row grouping compared axis-aligned
# y-ranges, and a 1600 px line tilted 5.6 degrees spans 290 px in y while the lines are 125 px apart, so four lines
# were merged into one box and read as garbage. With deskew the boxes are compared in a frame turned by the median
# line angle; straight images (|median| < DESKEW_MIN_DEG) are grouped exactly as before.
DESKEW_MIN_DEG = 1.0
DESKEW_MAX_DEG = 20.0  # steeper boxes (vertical text, stickers) do not vote for the page angle
# Script choice (same dev photos). The Latin model reads Cyrillic capitals with a high confidence ("ДЕНЬ ОТКРЫТЫХ"
# -> "AEHb OTKPbITbIX" 0.96 vs 0.95, "ДВЕРЕЙ" -> "ABEPE" 0.99 vs 0.92), and the Cyrillic model reads Uzbek Latin
# without the apostrophe ("Boshlang'ich" -> "Boshlangich" 0.96 vs 0.92). Checked on the 37 Telegram dev images:
# a wider "prefer Latin when almost as confident" rule picked worse readings there ("999.9" -> "399.9"), so only the
# apostrophe case is switched.
LATIN_LOOKALIKE = set("ABCEHKMOPTXYaceopxy")  # Latin letters with a Cyrillic twin
CYRILLIC_LOOKALIKE = set("АВЕКМНОРСТХУаеорсух")
CYR_AS_LATIN = re.compile(r"bI|[A-Z]b\b|JI|[A-Z]{2,}[a-z][A-Z]")  # ы, ь, Л, a case jump inside a word
SCRIPT_PENALTY = 0.15
APOSTROPHES = "'’‘ʻʼ`"


@dataclass
class OcrLine:
    text: str
    box: list[list[float]]  # 4 points [x, y], clockwise from top-left, original image coordinates
    score: float
    model: str  # which recogniser won: latin | cyrillic | ...
    alternatives: dict[str, tuple[str, float]] = field(default_factory=dict)

    @property
    def height(self) -> float:
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = self.box
        left = ((x3 - x0) ** 2 + (y3 - y0) ** 2) ** 0.5
        right = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        return (left + right) / 2

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.box]
        ys = [p[1] for p in self.box]
        return min(xs), min(ys), max(xs), max(ys)

    def to_dict(self) -> dict:
        return {
            "matn": self.text,
            "box": [[round(x, 1), round(y, 1)] for x, y in self.box],
            "ishonch": round(self.score, 4),
            "model": self.model,
            "balandlik": round(self.height, 1),
            "muqobil": {k: {"matn": t, "ishonch": round(s, 4)} for k, (t, s) in self.alternatives.items()},
        }


@dataclass
class OcrResult:
    lines: list[OcrLine]
    width: int
    height: int
    elapsed_ms: float
    line_offsets: list[tuple[int, int]] = field(default_factory=list)  # each line's span in .text
    unread_heights: list[float] = field(default_factory=list)  # detected text lines that were not read
    unread_boxes: list[list[list[float]]] = field(default_factory=list)  # their boxes (same order)
    det_side: int = 0  # longest side of the detector input

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    def small_lines(self) -> list[int]:
        """Indices of lines much smaller than the rest of the text (possible hidden conditions).

        A line counts as small print if it is below half of the median line height AND below
        SMALL_TEXT_RATIO of the tallest line, and has at least 6 characters.
        """
        if len(self.lines) < 2:
            return []
        hs = [line.height for line in self.lines]
        med, tallest = statistics.median(hs), max(hs)
        return [i for i, line in enumerate(self.lines)
                if line.height < 0.5 * med and line.height < SMALL_TEXT_RATIO * tallest
                and len(line.text.strip()) >= 6]

    def small_blocks(self, min_score: float | None = None) -> int:
        """Small text blocks among ALL detected lines, read or not.

        min_score=None: every small block (first version of the leader's rule). With min_score: only blocks the
        OCR could NOT read reliably - not read at all, or read with a confidence below min_score (leader
        2nd decision: on clear digital images a missing warning stays QIZIL when all small blocks
        were read reliably).
        """
        hs = [line.height for line in self.lines] + list(self.unread_heights)
        if len(hs) < 2:
            return 0
        med, tallest = statistics.median(hs), max(hs)

        def small(h: float) -> bool:
            return h < 0.5 * med and h < SMALL_TEXT_RATIO * tallest

        read = [line for line in self.lines if small(line.height) and len(line.text.strip()) >= 6]
        if min_score is not None:
            read = [line for line in read if line.score < min_score]
        return len(read) + sum(1 for h in self.unread_heights if small(h))

    def lines_for_span(self, start: int, end: int) -> list[int]:
        return [i for i, (a, b) in enumerate(self.line_offsets) if a < end and start < b]

    def to_dict(self) -> dict:
        return {
            "matn": self.text,
            "satrlar": [line.to_dict() for line in self.lines],
            "olcham": [self.width, self.height],
            "mayda_satrlar": self.small_lines(),
            "oqilmagan_bloklar": len(self.unread_heights),
            "vaqt_ms": round(self.elapsed_ms, 1),
        }


def _box_geometry(box) -> tuple[float, float, float, float, float, float]:
    """x_min, y_min, x_max, y_max, height, angle(deg) of a 4-point box."""
    import math

    xs = [float(p[0]) for p in box]
    ys = [float(p[1]) for p in box]
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = [(float(p[0]), float(p[1])) for p in box]
    h = (math.dist((x0, y0), (x3, y3)) + math.dist((x1, y1), (x2, y2))) / 2
    angle = math.degrees(math.atan2(y1 - y0, x1 - x0))
    return min(xs), min(ys), max(xs), max(ys), h, angle


def _turn(points, deg: float):
    """Points turned by `deg` degrees around the origin (image coordinates, y down)."""
    import math

    import numpy as np

    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    p = np.asarray(points, dtype=np.float32).reshape(-1, 2)
    return np.stack([p[:, 0] * c - p[:, 1] * s, p[:, 0] * s + p[:, 1] * c], axis=1)


def text_skew(boxes) -> float:
    """Median angle (degrees) of the long text boxes; 0.0 for a straight image (|median| < DESKEW_MIN_DEG)."""
    import math

    angles = []
    for b in boxes:
        x0, y0, x1, y1, h, ang = _box_geometry(b)
        width = math.dist((float(b[0][0]), float(b[0][1])), (float(b[1][0]), float(b[1][1])))
        if abs(ang) <= DESKEW_MAX_DEG and width >= 2 * h:
            angles.append(ang)
    if not angles:
        return 0.0
    m = statistics.median(angles)
    return m if abs(m) >= DESKEW_MIN_DEG else 0.0


def line_box(word_boxes, seg: list[int], skew: float = 0.0):
    """One box around the word boxes of a row segment.

    skew == 0 (straight image, or deskew off): an upright rectangle, as before. On a tilted photo: a rectangle turned
    by the segment's OWN angle (median of its boxes), so a straight headline on a tilted page keeps its height.
    """
    import numpy as np

    boxes = np.asarray(word_boxes, dtype=np.float32)[seg]
    angle = 0.0
    if skew:
        own = [a for a in (_box_geometry(b)[5] for b in boxes) if abs(a) <= DESKEW_MAX_DEG]
        angle = statistics.median(own) if own else skew
    pts = boxes.reshape(-1, 2)
    if angle:
        pts = _turn(pts, -angle)
    x0, y0 = pts.min(axis=0)
    x1, y1 = pts.max(axis=0)
    rect = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float32)
    return _turn(rect, angle) if angle else rect


def group_rows(boxes, max_angle: float = 8.0, gap_factor: float = 1.2, skew: float = 0.0) -> list[list[int]]:
    """Group word boxes into line segments (reading order).

    The PP-OCRv5 detector often returns one box per word (and splits at apostrophes:
    "Ko" + "'ylaklar"). Boxes on the same row are merged; a large horizontal gap starts a new
    segment (columns). Tilted boxes stay alone. `skew` (degrees, text_skew): the boxes are compared in a frame
    turned back by this angle, so the lines of a tilted photo are not merged with their neighbours.
    """
    if skew:
        boxes = [_turn(b, -skew) for b in boxes]
    geo = [_box_geometry(b) for b in boxes]
    order = sorted(range(len(boxes)), key=lambda i: ((geo[i][1] + geo[i][3]) / 2, geo[i][0]))
    rows: list[list[int]] = []
    for i in order:
        x0, y0, x1, y1, h, ang = geo[i]
        if abs(ang) > max_angle:
            rows.append([i])
            continue
        cy = (y0 + y1) / 2
        placed = False
        for row in reversed(rows[-3:]):
            if any(abs(geo[j][5]) > max_angle for j in row):
                continue
            ry0 = min(geo[j][1] for j in row)
            ry1 = max(geo[j][3] for j in row)
            overlap = min(y1, ry1) - max(y0, ry0)
            if overlap > 0.5 * min(y1 - y0, ry1 - ry0) and abs(cy - (ry0 + ry1) / 2) < 0.6 * max(h, ry1 - ry0):
                row.append(i)
                placed = True
                break
        if not placed:
            rows.append([i])
    segments: list[list[int]] = []
    for row in rows:
        row.sort(key=lambda j: geo[j][0])
        seg = [row[0]]
        for j in row[1:]:
            prev = seg[-1]
            row_h = max(geo[k][3] for k in seg) - min(geo[k][1] for k in seg)
            if geo[j][0] - geo[prev][2] > gap_factor * row_h:
                segments.append(seg)
                seg = [j]
            else:
                seg.append(j)
        segments.append(seg)
    segments.sort(key=lambda s: (min(geo[j][1] for j in s), min(geo[j][0] for j in s)))
    return segments


def _penalty(text: str) -> float:
    """Readings like "6ohyc" (Cyrillic "бонус" read by the Latin model) mix digits into words."""
    import re

    return 0.15 if re.search(r"[A-Za-z]\d+[A-Za-z]|\b\d[A-Za-z]{3,}\b", text) and not re.search(r"\d+x\w+", text.lower()) else 0.0


def _cyrillic_read_as_latin(latin: str, cyrillic: str | None) -> bool:
    """The Latin model's reading looks like Cyrillic text in Latin letters, and the Cyrillic model saw a letter
    that has no Latin twin (Д, Й, Л, Ы ...)."""
    from .normalize import is_cyrillic

    if not cyrillic or not any(is_cyrillic(c) and c not in CYRILLIC_LOOKALIKE for c in cyrillic):
        return False
    letters = [c for c in latin if c.isalpha()]
    if not letters or any(is_cyrillic(c) for c in letters):
        return False
    return bool(CYR_AS_LATIN.search(latin)) or all(c in LATIN_LOOKALIKE for c in letters)


def choose_reading(options: dict[str, tuple[str, float]], script_rule: bool = False) -> str:
    """Which recogniser's reading of a line to keep (options: name -> (text, confidence)).

    A recogniser of the wrong script may return a very short string ("%") with a high mean confidence for a whole
    Cyrillic line: readings much shorter than the longest are penalised. script_rule (dev photos):
    Cyrillic text read by the Latin model is penalised, and when the Cyrillic model wins with Latin text that differs
    from the Latin model's reading only by apostrophes, the Latin reading is kept (Uzbek o', g').
    """
    from .normalize import is_cyrillic

    longest = max(len(t) for t, _ in options.values())
    cyr = options.get("cyrillic")

    def quality(k: str) -> float:
        t, s = options[k]
        q = s - _penalty(t) - 0.3 * max(0.0, 1.0 - len(t) / longest)
        if script_rule and k == "latin" and _cyrillic_read_as_latin(t, cyr[0] if cyr else None):
            q -= SCRIPT_PENALTY
        return q

    best = max(options, key=quality)
    if script_rule and best == "cyrillic" and "latin" in options:
        lat, cy = options["latin"][0], options["cyrillic"][0]

        def bare(t: str) -> str:
            return "".join(c for c in t if c not in APOSTROPHES)

        if (any(c in APOSTROPHES for c in lat) and not any(is_cyrillic(c) for c in cy)
                and bare(lat) == bare(cy) and lat != cy):
            best = "latin"
    return best


def ocr_unreliable(o: "OcrResult") -> tuple[bool, str]:
    """Is this OCR result too weak to trust on its own? -> (yes/no, reason in Uzbek)."""
    if not o.lines:
        return True, "OCR matn topmadi"
    if o.unread_heights:
        return True, f"{len(o.unread_heights)} ta blok o'qilmadi"
    low = [line for line in o.lines if line.score < RELIABLE_SCORE]
    if len(low) >= LOW_CONF_MIN and len(low) >= LOW_CONF_SHARE * len(o.lines):
        return True, f"{len(low)} ta satrning ishonchi {RELIABLE_SCORE} dan past"
    return False, ""


def open_upright(image: Any):
    """PIL image turned the way it is meant to be seen (EXIF Orientation applied).

    Phones store a portrait photo as landscape pixels plus an EXIF "rotate 90" tag. OCR boxes, the drawn boxes
    and the UI must all use the upright image, otherwise the boxes shift (docs/11).
    """
    import io

    from PIL import Image, ImageOps

    def upright(img):
        try:
            out = ImageOps.exif_transpose(img)  # a new image (copy), also when nothing to turn
            return out if out is not None else img.copy()
        except Exception:  # noqa: BLE001 - broken EXIF: keep the pixels as they are
            return img.copy()

    if isinstance(image, (bytes, bytearray)):
        with Image.open(io.BytesIO(image)) as img:
            img.load()
            return upright(img)
    if isinstance(image, (str, Path)):
        with Image.open(image) as img:  # the file is closed, the returned image lives in memory
            img.load()
            return upright(img)
    return upright(image)


def exif_orientation(image: Any) -> int:
    """EXIF Orientation tag (1 = upright, 3/6/8 = rotated, 2/4/5/7 = mirrored); 1 if absent."""
    try:
        from PIL import Image

        if isinstance(image, (str, Path)):
            with Image.open(image) as img:
                return int(img.getexif().get(0x0112, 1) or 1)
        return int(image.getexif().get(0x0112, 1) or 1)
    except Exception:  # noqa: BLE001
        return 1


class OcrEngine:
    """RapidOCR wrapper: one detector, several recognisers (best score wins).

    Default (production): PP-OCRv5 mobile detector; Latin and Cyrillic PP-OCRv5 mobile recognisers.
    For the OCR upgrade test (docs/11; scripts/ocr_tajriba.py, dev photos only):
      det    = (version, model type): ("PP-OCRv5", "mobile" | "server"), ("PP-OCRv6", "tiny" | "small" | "medium");
      rec    = {name: (version, model type, language)}, e.g. {"latin": ("PP-OCRv6", "medium", "en"),
               "cyrillic": ("PP-OCRv5", "mobile", "cyrillic")} (PP-OCRv6 has no Cyrillic model);
      tiling = detection also on overlapping full-resolution tiles of large photos, so that small print is not
               shrunk away; boxes of all passes are merged;
      deskew = rows of a tilted photo are grouped in a frame turned by the median line angle (text_skew);
      script_rule = Latin/Cyrillic reading choice with the script checks of choose_reading.
    """

    def __init__(self, rec_langs: tuple[str, ...] = DEFAULT_REC_LANGS, ocr_version: str = "PP-OCRv5",
                 text_score: float = 0.5, use_cls: bool = True, det_limit_type: str = "max",
                 det_limit_side_len: int = 1280, det: tuple[str, str] | None = None,
                 rec: dict[str, tuple[str, str, str]] | None = None, tiling: bool = False,
                 tile_size: int = 1280, tile_overlap: float = 0.2, deskew: bool = False,
                 script_rule: bool = False):
        from rapidocr import LangDet, LangRec, ModelType, OCRVersion, RapidOCR

        self.text_score = text_score
        self.use_cls = use_cls
        self.deskew = deskew
        self.script_rule = script_rule
        self.tiling = tiling
        self.tile_size = tile_size
        self.tile_overlap = tile_overlap
        self.engines: dict[str, Any] = {}
        if det is None:
            det = ("PP-OCRv6", "small") if ocr_version == "PP-OCRv6" else (ocr_version, "mobile")
        if rec is None:
            if ocr_version == "PP-OCRv6":  # v6: one multilingual Latin model (incl. "uz"), no Cyrillic
                rec = {"multi": ("PP-OCRv6", "small", "en")}
            else:
                rec = {lang: (ocr_version, "mobile", lang) for lang in rec_langs}
        self.det_config, self.rec_config = det, rec
        # RapidOCR default (limit_type=min, 736) *upscales* banners so that the short side is 736 px,
        # which made detection much slower on 1080x400 images. "max" only downsizes large images.
        # onnxruntime with all cores (-1) and no memory arena was ~4x slower on a 20-thread laptop
        # than 4 threads + arena (644 ms -> 175 ms per banner), see KOD_HOLATI.md.
        threads = int(os.environ.get("AI17_OCR_THREADS", "4"))
        det_ver = OCRVersion(det[0])
        base = {"Global.log_level": "warning", "Global.text_score": text_score, "Global.use_cls": use_cls,
                "Det.limit_type": det_limit_type, "Det.limit_side_len": det_limit_side_len,
                "EngineConfig.onnxruntime.intra_op_num_threads": threads,
                "EngineConfig.onnxruntime.enable_cpu_mem_arena": True,
                "Det.ocr_version": det_ver, "Det.model_type": ModelType(det[1]),
                # v5 detectors are routed by "multi", the v6 multilingual detector by one of its languages
                "Det.lang_type": LangDet.MULTI if det_ver == OCRVersion.PPOCRV5 else LangDet.CH,
                "Cls.ocr_version": OCRVersion.PPOCRV5, "Cls.model_type": ModelType.MOBILE}
        for name, (ver, mtype, lang) in rec.items():
            params = dict(base)
            params.update({"Rec.ocr_version": OCRVersion(ver), "Rec.model_type": ModelType(mtype),
                           "Rec.lang_type": LangRec(lang)})
            self.engines[name] = RapidOCR(params=params)
        self.rec_langs = tuple(rec)
        self.primary = self.engines[self.rec_langs[0]]

    def _detect(self, ori, img, op_record, h: int, w: int):
        """Word boxes in ORIGINAL image coordinates and the detector input side."""
        import numpy as np
        from rapidocr.utils.process_img import map_boxes_to_original

        det = self.primary._load_det_model()
        default_limit = det.limit_side_len
        photo = max(h, w) > PHOTO_SIDE
        if photo:
            det.limit_side_len = max(default_limit, PHOTO_DET_LIMIT)
        try:
            res = det(img)
            det_side = min(max(img.shape[:2]), det.limit_side_len)
        finally:
            det.limit_side_len = default_limit
        boxes = []
        if res.boxes is not None and len(res.boxes):
            boxes = list(map_boxes_to_original(np.array(res.boxes, dtype=np.float32), op_record, h, w))
        if not (self.tiling and photo):
            return boxes, det_side
        # overlapping full-resolution tiles: small print keeps its pixels
        t = self.tile_size
        step = max(1, int(t * (1 - self.tile_overlap)))
        xs = list(range(0, max(1, w - t), step)) + [max(0, w - t)]
        ys = list(range(0, max(1, h - t), step)) + [max(0, h - t)]
        det.limit_side_len = t
        try:
            for y0 in sorted(set(ys)):
                for x0 in sorted(set(xs)):
                    tile = np.ascontiguousarray(ori[y0:y0 + t, x0:x0 + t])
                    r = det(tile)
                    if r.boxes is None or not len(r.boxes):
                        continue
                    for b in np.array(r.boxes, dtype=np.float32):
                        boxes.append(b + np.array([x0, y0], dtype=np.float32))
        finally:
            det.limit_side_len = default_limit
        return _merge_boxes(boxes), max(det_side, t)

    def __call__(self, image: str | Path | bytes | Any) -> OcrResult:
        import numpy as np
        from rapidocr.utils.process_img import apply_vertical_padding, get_rotate_crop_image

        t0 = time.perf_counter()
        eng = self.primary
        # RapidOCR applies EXIF orientation only to file paths; bytes and PIL images are turned upright here
        src = str(image) if isinstance(image, Path) else image
        if not isinstance(src, (str, np.ndarray)):
            src = open_upright(src)
        ori = eng.load_img(src)
        h, w = ori.shape[:2]
        img, op_record = eng.preprocess_img(ori)
        if eng.cfg.Global.use_vertical_padding:
            img, op_record = apply_vertical_padding(img, op_record, eng.width_height_ratio, eng.min_height)
        else:
            op_record["padding_1"] = {"top": 0, "left": 0}
        word_list, det_side = self._detect(ori, img, op_record, h, w)
        if not word_list:
            return OcrResult([], w, h, (time.perf_counter() - t0) * 1000, det_side=det_side)
        word_boxes = np.array(word_list, dtype=np.float32)

        # merge word boxes of a row into one line box; recognise whole lines from full-resolution crops
        skew = text_skew(word_boxes) if self.deskew else 0.0
        segments = group_rows(word_boxes, skew=skew)
        boxes = [word_boxes[seg[0]].copy() if len(seg) == 1 else line_box(word_boxes, seg, skew)
                 for seg in segments]
        boxes = [np.clip(b, 0, [w - 1, h - 1]) for b in boxes]
        crops = [get_rotate_crop_image(ori, np.array(b, dtype=np.float32).copy()) for b in boxes]
        if self.use_cls:
            crops, _ = eng.cls_and_rotate(crops)
        readings: dict[str, tuple[tuple[str, ...], list[float]]] = {}
        for lang, e in self.engines.items():
            rec = e.recognize_txt(crops)
            readings[lang] = (tuple(rec.txts or ()), list(rec.scores or []))

        lines: list[OcrLine] = []
        unread: list[float] = []
        unread_boxes: list[list[list[float]]] = []
        for i, box in enumerate(boxes):
            options = {}
            for lang, (txts, scores) in readings.items():
                if i < len(txts) and txts[i].strip():
                    options[lang] = (txts[i].strip(), float(scores[i]))
            if not options:
                ub = [[float(x), float(y)] for x, y in box]
                unread.append(OcrLine("", ub, 0.0, "").height)
                unread_boxes.append(ub)
                continue
            best = choose_reading(options, self.script_rule)
            text, score = options[best]
            if score < self.text_score:
                ub = [[float(x), float(y)] for x, y in box]
                unread.append(OcrLine(text, ub, score, best).height)
                unread_boxes.append(ub)
                continue
            lines.append(OcrLine(text, [[float(x), float(y)] for x, y in box], score, best,
                                 {k: v for k, v in options.items() if k != best}))
        res = OcrResult(lines, w, h, (time.perf_counter() - t0) * 1000, unread_heights=unread,
                        unread_boxes=unread_boxes, det_side=det_side)
        pos = 0
        for line in lines:
            res.line_offsets.append((pos, pos + len(line.text)))
            pos += len(line.text) + 1
        return res


def _merge_boxes(boxes, contain: float = 0.7):
    """Deduplicate word boxes from the whole-image pass and the tiles: a box mostly (>= `contain` of its area)
    inside a larger kept box is dropped (same word seen twice, or a word cut by a tile border)."""
    def rect(b):
        xs = [p[0] for p in b]
        ys = [p[1] for p in b]
        return min(xs), min(ys), max(xs), max(ys)

    items = sorted(((rect(b), b) for b in boxes), key=lambda it: -(it[0][2] - it[0][0]) * (it[0][3] - it[0][1]))
    kept: list[tuple[tuple[float, float, float, float], Any]] = []
    for (x0, y0, x1, y1), b in items:
        area = max(1e-6, (x1 - x0) * (y1 - y0))
        dup = False
        for (a0, b0, a1, b1), _ in kept:
            iw = min(x1, a1) - max(x0, a0)
            ih = min(y1, b1) - max(y0, b0)
            if iw > 0 and ih > 0 and iw * ih / area >= contain:
                dup = True
                break
        if not dup:
            kept.append(((x0, y0, x1, y1), b))
    return [b for _, b in kept]


@lru_cache(maxsize=2)
def get_ocr(rec_langs: tuple[str, ...] = DEFAULT_REC_LANGS, ocr_version: str = "PP-OCRv5") -> OcrEngine:
    """Production OCR: tilted-photo row grouping and the Latin/Cyrillic script rule are on (leader decision,
    measured on the dev photos only: CER 0.262 -> 0.188, word recall 0.589 -> 0.685, same speed)."""
    return OcrEngine(rec_langs=rec_langs, ocr_version=ocr_version, deskew=True, script_rule=True)


# --------------------------------------------------------------------------------------------
# image -> text -> rules
# --------------------------------------------------------------------------------------------

@dataclass
class ImageAnalysis:
    ocr: OcrResult
    result: Any  # app.rules.AnalysisResult
    finding_boxes: dict[int, list[list[list[float]]]]  # finding index -> boxes of OCR lines
    llm: dict = field(default_factory=dict)  # LLM step statistics (app/llm.py), empty in "none" mode
    text_source: str = "ocr"  # "ocr" | "claude" (Claude read a hard camera photo, LLM_MODE=claude)
    reader: dict = field(default_factory=dict)  # the reader call: model, tokens, cost, reason

    def to_dict(self) -> dict:
        d = self.result.to_dict()
        for i, f in enumerate(d["topilmalar"]):
            f["rasmdagi_joylar"] = self.finding_boxes.get(i, [])
        d["ocr"] = self.ocr.to_dict()
        d["matn_manbasi"] = self.text_source
        if self.text_source == "claude":
            d["ocr"]["claude_oqidi"] = True
            d["ocr"]["ocr_matni"] = self.ocr.text  # what the OCR read, for comparison
            d["claude_oqish"] = self.reader
        return d


STATE_LANGS = ("uz_latn", "uz_latn_2026", "uz_cyrl")


def translation_sizes(o: OcrResult) -> tuple[list[int], list[int], float] | None:
    """Uzbek and Russian lines of a bilingual image and the ratio of their median heights (ru / uz).

    6-m. 4-band: the letters of a translation must be smaller than the state-language text. Lines shorter
    than 4 letters, English, mixed or unknown lines are ignored (brand names, units, "Est. 2001").
    """
    from .normalize import detect_language

    uz: list[int] = []
    ru: list[int] = []
    for i, line in enumerate(o.lines):
        t = line.text.strip()
        if sum(c.isalpha() for c in t) < 4:
            continue
        lang = detect_language(t)
        if lang == "ru":
            ru.append(i)
        elif lang in STATE_LANGS:
            uz.append(i)
    if not uz or not ru:
        return None

    def letter_size(i: int) -> float:
        # Box height depends on ascenders and descenders (Latin "g'q" lines are taller than Cyrillic ones at
        # the same font size) and Cyrillic letters are ~18% wider than Latin ones. The geometric mean of
        # height and width per character cancels both (synthetic banners: same font -> 1.0-1.05,
        # 30 pt vs 56 pt -> 0.53-0.55).
        line = o.lines[i]
        x0, _, x1, _ = line.bbox
        chars = sum(0.5 if c.isspace() else 1.0 for c in line.text.strip()) or 1.0
        return (line.height * (x1 - x0) / chars) ** 0.5

    s_uz = statistics.median(letter_size(i) for i in uz)
    s_ru = statistics.median(letter_size(i) for i in ru)
    return uz, ru, (s_ru / s_uz if s_uz else 0.0)


def analyze_image(image: str | Path | bytes | Any, *, source_type: str | None = None,
                  channel: str | None = None, channel_type: str | None = None, caption: str = "",
                  reference_date: Any = None, reference_source: str | None = None,
                  extra_categories: dict[str, float] | None = None, model: Any = None, force: bool = False,
                  ocr: OcrEngine | None = None, engine: Any = None, small_print_policy: str = "yangi",
                  small_print_finding: str = "yangi", resolver: Any = None,
                  meta: dict | None = None, reader: Any = None) -> ImageAnalysis:
    """Image (+ optional post caption) -> OCR -> rules -> image-only checks.

    reference_date: post date; if missing, the photo's EXIF date (R-AKSIYA-MUDDAT), else the check date.
    model: trained category classifier (hybrid mode). Image-only checks: small print (R-YASHIRIN-SHART),
    a mandatory warning possibly hidden in small print (missing -> SARIQ), translation letter size on
    outdoor ads (R-TIL, 6-m. 4-band).

    small_print_policy (missing mandatory warning, leader):
      "yangi" - camera photo (outdoor ad or > PHOTO_SIDE px): always SARIQ; clear digital image (Telegram, site):
                SARIQ only if a small block was not read reliably (unread or confidence < RELIABLE_SCORE);
      "eski"  - any small block -> SARIQ (first version);  "yoq" - never (diagnostics).
    small_print_finding (R-YASHIRIN-SHART "mayda shrift"): "yangi" - only small lines with a condition sign
      (CONDITION_RE); "eski" - every small line; "yoq" - off. "eski"/"yoq" exist for the benchmark report only.
    reader (LLM_MODE=claude only, app/llm.make_image_reader): reader(image, ocr_result) -> (text, stats) | None.
      Called for a camera photo whose OCR is unreliable (ocr_unreliable); its text replaces the OCR text and goes
      through the same rules and guard. Boxes are then found by matching finding texts to the OCR lines.
    """
    from .dates import exif_date
    from .rules import Span, get_engine

    ocr = ocr or get_ocr()
    engine = engine or get_engine()
    o = ocr(image)
    if reference_date is None and isinstance(image, (str, Path)):
        d = exif_date(image)
        if d is not None:
            reference_date, reference_source = d, "rasm sanasi (EXIF)"
    elif reference_date is not None and reference_source is None:
        reference_source = "post sanasi"
    prefix = caption.strip() + "\n" if caption and caption.strip() else ""
    off = len(prefix)
    _, ctype, _ = engine.resolve_channel(channel, channel_type, source_type)
    photo = ctype == "tashqi" or max(o.width, o.height) > PHOTO_SIDE
    text_source, reader_stats, body = "ocr", {}, o.text
    if reader is not None and photo:
        unreliable, why = ocr_unreliable(o)
        if unreliable:
            got = reader(image, o)
            if got is not None and (got[0] or "").strip():
                body, reader_stats = got[0].strip(), dict(got[1] or {})
                reader_stats["sabab"] = why
                text_source = "claude"
    text = prefix + body
    extra = model.predict_proba_dict(text) if model is not None else extra_categories
    if small_print_policy not in SMALL_PRINT_POLICIES or small_print_finding not in SMALL_PRINT_POLICIES:
        raise ValueError(f"small print policy: {SMALL_PRINT_POLICIES}")
    note = None
    if small_print_policy == "yangi":
        if photo:
            small_print = True
            note = ("Kamera fotosi: ogohlantirish kadrga tushmagan, yaltirash yoki mayda shrift tufayli o'qilmagan "
                    "bo'lishi mumkin, shuning uchun QIZIL emas.")
        else:
            small_print = o.small_blocks(RELIABLE_SCORE) > 0
    else:
        small_print = small_print_policy == "eski" and o.small_blocks() > 0
    res = engine.analyze(text, source_type=source_type, channel=channel, channel_type=channel_type,
                         extra_categories=extra, input_type="image", force=force,
                         reference_date=reference_date, reference_source=reference_source,
                         small_print=small_print, small_print_note=note)

    def line_span(i: int) -> Span:
        if text_source == "ocr":
            a, b = o.line_offsets[i]
            return Span(a + off, b + off, o.lines[i].text)
        return _locate(text, o.lines[i].text, off)  # the OCR line inside Claude's text

    small = o.small_lines()
    if small_print_finding == "yangi":
        from .normalize import fold_key

        small = [i for i in small if CONDITION_RE.search(fold_key(o.lines[i].text))]
    if small and small_print_finding != "yoq" and res.ad_status != "reklama_emas":
        spans = [line_span(i) for i in small]
        ratio = max(o.lines[i].height for i in small) / max(l.height for l in o.lines)
        f = engine.make_finding(
            "R-YASHIRIN-SHART", spans=spans, signal="mayda_shrift", level="SARIQ",
            explanation=(f"Rasmda {len(small)} ta satr asosiy matndan ancha mayda (balandligi eng katta "
                         f"yozuvning {ratio:.0%} idan kam): «{'», «'.join(s.text for s in spans[:3])}». "
                         "Unda shart bor: muhim shart o'qish qiyin qilib berilmaganini tekshiring (16-m.)."),
        )
        if f is not None:
            engine.add_finding(res, f)

    if res.channel_type == "tashqi" and res.ad_status != "reklama_emas":
        sizes = translation_sizes(o)
        if sizes and sizes[2] >= TRANSLATION_HEIGHT_RATIO:
            uz, ru, ratio = sizes
            spans = [line_span(i) for i in ru]
            f = engine.make_finding(
                "R-TIL", spans=spans, signal="tarjima_olchami", level="SARIQ", confidence=0.6,
                explanation=(f"Ruscha tarjima harfi o'zbekcha matn harfidan kichik emas (satr balandliklari "
                             f"nisbati {ratio:.0%}): «{'», «'.join(s.text for s in spans[:3])}». 6-m.: boshqa "
                             "tildagi tarjima harfi davlat tilidagi matn harfidan kichik bo'lishi kerak."),
                citations=[{"article": 6, "parts": ["harfining o'lchami"]}],
                question="Ruscha tarjima harfi o'zbekcha matn harfidan kichikmi (rasm qiya bo'lsa, joyida o'lchang)?",
            )
            if f is not None:
                engine.add_finding(res, f)

    llm_stats: dict = {}
    if resolver is not None:  # LLM step (app/llm.py) before the boxes, so its findings get boxes too
        res, llm_stats = resolver(text, res, meta or {"source_type": source_type, "channel": channel})

    boxes: dict[int, list[list[list[float]]]] = {}
    for idx, f in enumerate(res.findings):
        hit_lines: list[int] = []
        for s in f.spans + f.evidence:
            if text_source == "ocr":
                if s.end > off:
                    hit_lines += o.lines_for_span(max(0, s.start - off), s.end - off)
            else:
                hit_lines += _lines_like(o, s.text)
        boxes[idx] = [o.lines[i].box for i in sorted(set(hit_lines))]
    return ImageAnalysis(o, res, boxes, llm_stats, text_source, reader_stats)


def _locate(text: str, needle: str, start: int = 0):
    """Span of `needle` (an OCR line) inside `text` (Claude's reading): exact, else the best fuzzy window."""
    from rapidfuzz import fuzz

    from .rules import Span

    i = text.find(needle, start)
    if i >= 0:
        return Span(i, i + len(needle), needle)
    al = fuzz.partial_ratio_alignment(needle, text[start:])
    if al is not None and al.score >= 80:
        a, b = start + al.dest_start, start + al.dest_end
        return Span(a, b, text[a:b])
    return Span(start, start, needle)  # not in the text: no highlight, but the box still maps by text


def _lines_like(o: OcrResult, fragment: str, cutoff: float = 80.0) -> list[int]:
    """OCR lines that contain a text similar to `fragment` (finding texts from Claude's reading -> boxes)."""
    from rapidfuzz import fuzz

    from .normalize import fold_key

    key = fold_key(fragment or "")
    if len(key) < 3:
        return []
    return [i for i, line in enumerate(o.lines) if fuzz.partial_ratio(key, fold_key(line.text)) >= cutoff]


def draw(analysis: ImageAnalysis, image: str | Path, out_path: str | Path) -> Path:
    """Save a copy of the image with finding boxes (red = QIZIL, yellow = SARIQ)."""
    from PIL import Image, ImageDraw

    colors = {"QIZIL": (220, 30, 30), "SARIQ": (240, 180, 0)}
    img = open_upright(image).convert("RGB")  # the OCR boxes are in upright (EXIF-applied) coordinates
    d = ImageDraw.Draw(img)
    for line in analysis.ocr.lines:
        d.polygon([tuple(p) for p in line.box], outline=(160, 160, 160))
    order = sorted(range(len(analysis.result.findings)),
                   key=lambda i: analysis.result.findings[i].level == "QIZIL")  # red on top
    labels: dict[tuple[int, int], int] = {}
    for i in order:
        f = analysis.result.findings[i]
        for box in analysis.finding_boxes.get(i, []):
            color = colors.get(f.level, (0, 120, 255))
            d.polygon([tuple(p) for p in box], outline=color, width=4)
            x, y = box[0]
            k = (round(x), round(y))
            n = labels.get(k, 0)
            labels[k] = n + 1
            d.text((x + 4 + 110 * n, max(0, y - 14)), f.rule_id, fill=color)
    out = Path(out_path)
    img.save(out)
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse

    from .rules import format_result

    ap = argparse.ArgumentParser(description="Rasm -> OCR -> qoidalar -> natija")
    ap.add_argument("image", help="rasm fayli (png, jpg, webp)")
    ap.add_argument("--json", action="store_true", help="JSON chiqarish")
    ap.add_argument("--vis", help="topilmalar belgilangan rasmni shu faylga saqlash")
    ap.add_argument("--source-type", help="tg_uchinchi_tomon | tg_oz_kanali | bloger | banner | sayt | instagram_skrinshot")
    ap.add_argument("--channel", help="kanal nomi yoki havolasi (knowledge/channels.yaml)")
    ap.add_argument("--date", help="post sanasi (YYYY-MM-DD); bo'lmasa rasm EXIF sanasi, keyin bugun")
    ap.add_argument("--force", action="store_true", help="reklamaga o'xshamasa ham tekshirish (inspektor materiali)")
    ap.add_argument("--ocr-version", default="PP-OCRv5", choices=["PP-OCRv5", "PP-OCRv6"])
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    ocr = get_ocr(DEFAULT_REC_LANGS, args.ocr_version)
    a = analyze_image(args.image, source_type=args.source_type, channel=args.channel, reference_date=args.date,
                      force=args.force, ocr=ocr)
    if args.json:
        print(json.dumps(a.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"--- OCR ({len(a.ocr.lines)} satr, {a.ocr.elapsed_ms:.0f} ms) ---")
        for line in a.ocr.lines:
            print(f"  [{line.score:.2f} {line.model[:3]} h={line.height:.0f}] {line.text}")
        print("--- Natija ---")
        print(format_result(a.result))
    if args.vis:
        print(f"Belgilangan rasm: {draw(a, args.image, args.vis)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
