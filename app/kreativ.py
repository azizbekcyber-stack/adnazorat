"""Creative fingerprint: the same ad (creative) seen again, in another post or on another account.

Behind the feature flag KREATIV=1 (default 0: nothing here runs, nothing is stored).

Fingerprint of an analysed post (only PIL, numpy and FFmpeg):
  * frames: a 64-bit dHash of every key frame (1 frame per second, FFmpeg) and of the cover (the first frame);
    a near-uniform frame (black, white, one colour) has no hash (it would match any other blank frame);
  * speech: the transcript normalised (Latin/Cyrillic folded, apostrophes dropped, lower case), word 5-gram
    shingles, MinHash with 128 permutations;
  * screen text: the OCR lines, word 3-gram shingles (lines are short), MinHash 128;
  * image posts: the image's dHash and the OCR text.

Two posts are one creative (thresholds: KREATIV_* in .env, THRESHOLDS below):
  (a) >= 3 frame pairs with Hamming <= 10 at one consistent time offset (a copy, trimmed or not, keeps the
      frames' order; the same room in two different videos of a blogger matches at every offset and is rejected),
      covering >= 40% of the shorter video (a brand's common end card, ~5 s in two different 30 s ads, is not one
      creative; a 15 s ad inside a 60 s blogger video is), OR
  (b) transcript Jaccard >= 0.5 and at least 1 frame pair, OR
  (c) image dHash <= 8 and OCR Jaccard >= 0.5.
Every match keeps its score and reason.

Store (data/.../kreativ): izlar/<report id>.json (fingerprint + placement), kreativlar.json (creative id -> the
report ids). A creative: id, advertiser, first and last seen, placements (source, post, date, reach, ad marker,
state), total reach.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import threading
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

FLAG = "KREATIV"


def enabled() -> bool:
    return os.environ.get(FLAG, "0") == "1"


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def thresholds() -> dict:
    return {"kadr_hamming": int(_f("KREATIV_KADR_HAMMING", 10)), "kadr_juftlar": int(_f("KREATIV_KADR_JUFT", 3)),
            "kadr_ulush": _f("KREATIV_KADR_ULUSH", 0.4),
            "nutq_jaccard": _f("KREATIV_NUTQ_JACCARD", 0.5), "rasm_hamming": int(_f("KREATIV_RASM_HAMMING", 8)),
            "ocr_jaccard": _f("KREATIV_OCR_JACCARD", 0.5), "fps": _f("KREATIV_FPS", 1.0)}


VERSION = "f1"
NUM_PERM = 128
SPEECH_K = 5
OCR_K = 3
LOW_INFO_STD = 6.0  # a 32x32 grey frame flatter than this has no usable hash
MAX_FRAMES = 900  # 15 min at 1 fps
_PRIME = (1 << 61) - 1


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------------------------------------
# dHash
# ---------------------------------------------------------------------------------------------------------------

def dhash_array(gray: np.ndarray) -> int | None:
    """A greyscale image (2-D uint8 array) -> 64-bit difference hash: 9x8 Lanczos thumbnail, each pixel brighter than
    its left neighbour = 1. None for a near-uniform image."""
    from PIL import Image

    img = Image.fromarray(gray)
    small = np.asarray(img.resize((32, 32), Image.Resampling.BOX), dtype=np.float32)
    if float(small.std()) < LOW_INFO_STD:
        return None
    px = np.asarray(img.resize((9, 8), Image.Resampling.LANCZOS), dtype=np.int16)
    bits = (px[:, 1:] > px[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def dhash_image(path: str | Path) -> int | None:
    from PIL import Image

    with Image.open(path) as im:
        return dhash_array(np.asarray(im.convert("L")))


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _ffmpeg() -> str:
    from .video_ads import _bin

    return _bin("ffmpeg")


def video_frame_hashes(path: str | Path, fps: float | None = None, max_frames: int = MAX_FRAMES) -> list[list]:
    """[[t_seconds, hash or None], ...]: one 64x64 grey frame per 1/fps seconds, decoded by FFmpeg."""
    fps = fps or thresholds()["fps"]
    size = 64
    cmd = [_ffmpeg(), "-v", "error", "-i", str(path), "-vf", f"fps={fps},scale={size}:{size}:flags=area,format=gray",
           "-frames:v", str(max_frames), "-f", "rawvideo", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg: {r.stderr.decode(errors='replace')[-200:]}")
    raw = np.frombuffer(r.stdout, dtype=np.uint8)
    n = len(raw) // (size * size)
    out = []
    for i in range(n):
        h = dhash_array(raw[i * size * size:(i + 1) * size * size].reshape(size, size))
        out.append([round(i / fps, 2), None if h is None else f"{h:016x}"])
    return out


# ---------------------------------------------------------------------------------------------------------------
# text: normalisation, shingles, MinHash
# ---------------------------------------------------------------------------------------------------------------

def norm_words(text: str | None) -> list[str]:
    """Latin/Cyrillic folded (app/normalize.fold_key), apostrophes dropped, lower case, words only."""
    from .normalize import fold_key

    t = fold_key(text or "").replace("'", "")
    return re.findall(r"[a-z0-9]+", t)


def shingles(words: list[str], k: int) -> set[str]:
    if not words:
        return set()
    if len(words) < k:
        return {" ".join(words)}
    return {" ".join(words[i:i + k]) for i in range(len(words) - k + 1)}


_rng = np.random.RandomState(20261204)
_A = _rng.randint(1, 1 << 31, size=NUM_PERM, dtype=np.int64).astype(np.uint64) | np.uint64(1)
_B = _rng.randint(0, 1 << 31, size=NUM_PERM, dtype=np.int64).astype(np.uint64)


def _h32(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=4).digest(), "little")


def minhash(sh: set[str]) -> list[int] | None:
    """128-permutation MinHash: (a*x + b) mod 2^61-1 over a 32-bit hash of each shingle (a, b < 2^31: the product
    stays inside uint64). None for no shingles."""
    if not sh:
        return None
    x = np.array([_h32(s) for s in sh], dtype=np.uint64)
    v = (_A[:, None] * x[None, :] + _B[:, None]) % np.uint64(_PRIME)
    return [int(m) for m in v.min(axis=1)]


def jaccard(a: list[int] | None, b: list[int] | None) -> float | None:
    """MinHash estimate of the Jaccard similarity; None when one side has no text."""
    if not a or not b:
        return None
    return float(np.mean(np.array(a, dtype=np.uint64) == np.array(b, dtype=np.uint64)))


# ---------------------------------------------------------------------------------------------------------------
# fingerprint of a report
# ---------------------------------------------------------------------------------------------------------------

def transcript_text(report: dict) -> str:
    return " ".join(s.get("matn") or "" for s in ((report.get("video") or {}).get("nutq") or {}).get("segmentlar") or [])


def ocr_lines(report: dict) -> list[str]:
    if report.get("kirish_turi") == "video":
        return [ln.get("matn") or "" for ln in (report.get("video") or {}).get("satrlar") or []]
    o = report.get("ocr") or {}
    return [ln.get("matn") or "" for ln in o.get("satrlar") or []] or ([o["matn"]] if o.get("matn") else [])


def media_path(data_dir: Path, report: dict) -> Path | None:
    f = (report.get("dalil") or {}).get("fayl")
    p = Path(data_dir) / "uploads" / f if f else None
    return p if p and p.exists() else None


def fingerprint(report: dict, media: Path | None, frames: list[list] | None = None) -> dict:
    """The fingerprint of an analysed post (its report + its stored media file). frames: precomputed frame hashes."""
    video = report.get("kirish_turi") == "video"
    fp: dict[str, Any] = {"versiya": VERSION, "hisobot": report.get("id"), "tur": "video" if video else "rasm",
                          "yaratildi": _now()}
    ocr_words = [w for ln in ocr_lines(report) for w in norm_words(ln)]
    ocr_sh = set().union(*[shingles(norm_words(ln), OCR_K) for ln in ocr_lines(report)]) if ocr_lines(report) else set()
    fp["ocr_minhash"] = minhash(ocr_sh)
    fp["ocr_sozlar"] = len(ocr_words)
    if video:
        if frames is None and media is not None:
            frames = video_frame_hashes(media)
        fp["kadrlar"] = frames or []
        fp["muqova"] = next((h for _t, h in (frames or [])[:1]), None)
        words = norm_words(transcript_text(report))
        fp["nutq_minhash"] = minhash(shingles(words, SPEECH_K))
        fp["nutq_sozlar"] = len(words)
    else:
        h = dhash_image(media) if media is not None and media.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") \
            else None
        fp["rasm"] = None if h is None else f"{h:016x}"
    return fp


# ---------------------------------------------------------------------------------------------------------------
# matching
# ---------------------------------------------------------------------------------------------------------------

_POP = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def _hash_array(frames: list[list]) -> tuple[np.ndarray, np.ndarray]:
    keep = [(t, int(h, 16)) for t, h in frames or [] if h]
    if not keep:
        return np.zeros(0), np.zeros(0, dtype=np.uint64)
    return np.array([t for t, _ in keep], dtype=np.float64), np.array([h for _, h in keep], dtype=np.uint64)


def frame_pairs(fa: list[list], fb: list[list], max_h: int) -> dict:
    """Frame pairs with Hamming <= max_h. -> {"juftlar": all pairs (frames of A counted once), "eng_kop": pairs at
    the best consistent offset (+-1 s), "siljish_s": that offset, "boshqa": the most at any offset > 3 s away}."""
    ta, ha = _hash_array(fa)
    tb, hb = _hash_array(fb)
    if not len(ha) or not len(hb):
        return {"juftlar": 0, "eng_kop": 0, "siljish_s": None, "boshqa": 0}
    x = (ha[:, None] ^ hb[None, :])
    d = _POP[x.view(np.uint8).reshape(len(ha), len(hb), 8)].sum(axis=2)
    ok = d <= max_h
    pairs = int(ok.any(axis=1).sum())
    ia, ib = np.nonzero(ok)
    if not len(ia):
        return {"juftlar": 0, "eng_kop": 0, "siljish_s": None, "boshqa": 0}
    off = np.round(tb[ib] - ta[ia]).astype(int)
    per: dict[int, set] = {}
    for a_i, o in zip(ia.tolist(), off.tolist()):
        per.setdefault(o, set()).add(a_i)
    window = {o: len(set().union(*(per.get(o + k, set()) for k in (-1, 0, 1)))) for o in per}
    best_o = max(window, key=lambda o: (window[o], -abs(o)))
    other = max((window[o] for o in window if abs(o - best_o) > 3), default=0)
    return {"juftlar": pairs, "eng_kop": window[best_o], "siljish_s": best_o, "boshqa": other}


def match(a: dict, b: dict, th: dict | None = None) -> dict:
    """Are two fingerprints one creative? -> {"mos", "ball" (0..1), "sabab", details}."""
    th = th or thresholds()
    out: dict[str, Any] = {"mos": False, "ball": 0.0, "sabab": None}
    if a.get("tur") == "video" and b.get("tur") == "video":
        fp = frame_pairs(a.get("kadrlar") or [], b.get("kadrlar") or [], th["kadr_hamming"])
        nj = jaccard(a.get("nutq_minhash"), b.get("nutq_minhash"))
        out.update({"kadr_juftlari": fp["juftlar"], "izchil_juftlar": fp["eng_kop"], "siljish_s": fp["siljish_s"],
                    "boshqa_siljishda": fp["boshqa"], "nutq_jaccard": None if nj is None else round(nj, 3)})
        # (a) the copy's frames line up best at one offset; a scene matching equally at every offset is not a copy
        specific = fp["eng_kop"] > fp["boshqa"]
        n = max(1, min(sum(1 for _t, h in a.get("kadrlar") or [] if h), sum(1 for _t, h in b.get("kadrlar") or [] if h)))
        cover = min(1.0, fp["eng_kop"] / n)
        out["kadr_ulushi"] = round(cover, 3)
        if fp["eng_kop"] >= th["kadr_juftlar"] and specific and cover >= th["kadr_ulush"]:
            out.update({"mos": True, "ball": round(cover * 0.5 + 0.5, 3),
                        "sabab": f"{fp['eng_kop']} ta kadr juftligi mos (Hamming <= {th['kadr_hamming']}, "
                                 f"siljish {fp['siljish_s']} s, qisqa videoning {cover:.0%})"})
        elif nj is not None and nj >= th["nutq_jaccard"] and fp["juftlar"] >= 1:  # (b)
            out.update({"mos": True, "ball": round(0.5 + nj / 2, 3),
                        "sabab": f"nutq Jaccard {nj:.2f} (>= {th['nutq_jaccard']}) va {fp['juftlar']} ta kadr mos"})
        return out
    if a.get("tur") == "rasm" and b.get("tur") == "rasm" and a.get("rasm") and b.get("rasm"):
        h = hamming(int(a["rasm"], 16), int(b["rasm"], 16))
        oj = jaccard(a.get("ocr_minhash"), b.get("ocr_minhash"))
        out.update({"rasm_hamming": h, "ocr_jaccard": None if oj is None else round(oj, 3)})
        if h <= th["rasm_hamming"] and oj is not None and oj >= th["ocr_jaccard"]:  # (c)
            out.update({"mos": True, "ball": round(0.5 * (1 - h / 64) + 0.5 * oj, 3),
                        "sabab": f"rasm dHash farqi {h} (<= {th['rasm_hamming']}), OCR Jaccard {oj:.2f}"})
    return out


# ---------------------------------------------------------------------------------------------------------------
# store
# ---------------------------------------------------------------------------------------------------------------

class KreativStore:
    """data/.../kreativ: izlar/<report id>.json (fingerprint + placement) and kreativlar.json."""

    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "kreativ"
        self.lock = threading.RLock()

    # -- files --
    def _fps_dir(self) -> Path:
        return self.dir / "izlar"

    def fingerprints(self) -> dict[str, dict]:
        d = self._fps_dir()
        out = {}
        for p in sorted(d.glob("*.json")) if d.exists() else []:
            try:
                out[p.stem] = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
        return out

    def creatives(self) -> dict[str, dict]:
        p = self.dir / "kreativlar.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def _write(self, name: str, data: Any) -> None:
        from .atomic import write_text

        self.dir.mkdir(parents=True, exist_ok=True)
        write_text(self.dir / name, json.dumps(data, ensure_ascii=False, indent=1))

    def _write_fp(self, fp: dict) -> None:
        from .atomic import write_text

        self._fps_dir().mkdir(parents=True, exist_ok=True)
        write_text(self._fps_dir() / f"{fp['hisobot']}.json", json.dumps(fp, ensure_ascii=False))

    # -- matching --
    def find(self, fp: dict, exclude: set[str] | None = None) -> list[tuple[str, dict]]:
        """The stored fingerprints this one matches, best first: [(report id, match)]."""
        th = thresholds()
        out = []
        for rid, other in self.fingerprints().items():
            if rid == fp.get("hisobot") or rid in (exclude or set()):
                continue
            m = match(fp, other, th)
            if m["mos"]:
                out.append((rid, m))
        out.sort(key=lambda x: -x[1]["ball"])
        return out

    def creative_of(self, rid: str) -> str | None:
        for cid, c in self.creatives().items():
            if rid in c.get("hisobotlar", []):
                return cid
        return None

    def add(self, fp: dict, placement: dict) -> dict:
        """Stores the fingerprint and puts it into a creative (the one(s) it matches: merged; else a new one).
        -> {"kreativ": id, "moslik": best match or None, "yangi": bool}."""
        with self.lock:
            fp = {**fp, "joylashuv": placement}
            hits = self.find(fp)
            self._write_fp(fp)
            cs = self.creatives()
            rid = fp["hisobot"]
            for c in cs.values():  # a re-analysed post moves with its new fingerprint
                if rid in c["hisobotlar"]:
                    c["hisobotlar"].remove(rid)
            ids = []
            for other, _m in hits:
                cid = next((k for k, c in cs.items() if other in c["hisobotlar"]), None)
                if cid and cid not in ids:
                    ids.append(cid)
            if ids:
                keep = sorted(ids)[0]
                for cid in ids[1:]:  # the new post links two known creatives: they are one
                    cs[keep]["hisobotlar"] += [r for r in cs.pop(cid)["hisobotlar"] if r not in cs[keep]["hisobotlar"]]
                cs[keep]["hisobotlar"].append(rid)
                cs[keep].setdefault("mosliklar", {})[rid] = {"bilan": hits[0][0], **hits[0][1]}
                new = False
            else:
                n = 1 + max((int(k.split("-")[1]) for k in cs), default=0)
                keep = f"K-{n:04d}"
                cs[keep] = {"id": keep, "hisobotlar": [rid], "mosliklar": {}, "yaratildi": _now()}
                new = True
            cs = {k: v for k, v in cs.items() if v["hisobotlar"]}
            self._write("kreativlar.json", cs)
            return {"kreativ": keep, "moslik": ({"bilan": hits[0][0], **hits[0][1]} if hits else None), "yangi": new}

    def rebuild(self, fps: list[dict]) -> dict:
        """Backfill: all fingerprints at once (union of every matching pair). -> kreativlar.json."""
        with self.lock:
            th = thresholds()
            parent = {fp["hisobot"]: fp["hisobot"] for fp in fps}

            def root(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            best: dict[str, dict] = {}
            for i, a in enumerate(fps):
                for b in fps[i + 1:]:
                    m = match(a, b, th)
                    if m["mos"]:
                        parent[root(b["hisobot"])] = root(a["hisobot"])
                        if m["ball"] > best.get(b["hisobot"], {}).get("ball", -1):
                            best[b["hisobot"]] = {"bilan": a["hisobot"], **m}
            groups: dict[str, list[str]] = {}
            for fp in sorted(fps, key=lambda f: ((f.get("joylashuv") or {}).get("sana") or "", f["hisobot"])):
                groups.setdefault(root(fp["hisobot"]), []).append(fp["hisobot"])
                self._write_fp(fp)
            cs = {}
            for k, rids in enumerate(sorted(groups.values(), key=lambda g: g[0]), start=1):
                cid = f"K-{k:04d}"
                cs[cid] = {"id": cid, "hisobotlar": rids, "mosliklar": {r: best[r] for r in rids if r in best},
                           "yaratildi": _now()}
            self._write("kreativlar.json", cs)
            return cs

    # -- read model --
    def view(self, cid: str, state_of=None) -> dict | None:
        """A creative for the UI: placements with the current state (state_of(placement) -> state), advertiser,
        first / last seen, total reach."""
        c = self.creatives().get(cid)
        if c is None:
            return None
        fps = self.fingerprints()
        rows = []
        for rid in c["hisobotlar"]:
            pl = dict((fps.get(rid) or {}).get("joylashuv") or {"hisobot": rid})
            pl["hisobot"] = rid
            if state_of is not None:
                pl["holat"] = state_of(pl)
            m = (c.get("mosliklar") or {}).get(rid)
            if m:
                pl["moslik"] = {k: m.get(k) for k in ("bilan", "ball", "sabab")}
            rows.append(pl)
        rows.sort(key=lambda r: r.get("sana") or "")
        names = Counter(r.get("reklama_beruvchi") for r in rows if r.get("reklama_beruvchi"))
        dates = [r.get("sana") for r in rows if r.get("sana")]
        return {"id": cid, "reklama_beruvchi": names.most_common(1)[0][0] if names else None,
                "birinchi": min(dates) if dates else None, "oxirgi": max(dates) if dates else None,
                "joylashuvlar": rows, "soni": len(rows),
                "manbalar": len({(r.get("platforma"), r.get("kanal")) for r in rows}),
                "jami_qamrov": sum(int(r.get("qamrov") or 0) for r in rows)}

    def all_views(self, state_of=None) -> list[dict]:
        out = [v for v in (self.view(cid, state_of) for cid in self.creatives()) if v]
        out.sort(key=lambda v: (-v["soni"], -v["jami_qamrov"], v["id"]))
        return out


def placement(report: dict, alert: dict | None = None, tasnif: dict | None = None) -> dict:
    """Where a creative appeared: source, post, date, reach, ad marker, the alert (its state is read live)."""
    d = report.get("dalil") or {}
    t = tasnif or (alert or {}).get("tasnif") or d.get("post_tasnifi") or {}
    views = d.get("korishlar")
    if alert and (alert.get("material") or {}).get("korishlar") is not None:
        views = alert["material"]["korishlar"]
    return {"hisobot": report.get("id"), "platforma": d.get("platforma") or (alert or {}).get("platforma"),
            "kanal": report.get("kanal") or (alert or {}).get("kanal"), "post_id": (alert or {}).get("post_id"),
            "havola": d.get("havola"), "sana": d.get("post_sanasi") or report.get("yaratilgan"),
            "qamrov": views, "belgi_bor": t.get("belgi_bor"), "reklama_beruvchi": t.get("reklama_beruvchi"),
            "turi": t.get("turi"), "bildirishnoma": (alert or {}).get("id"), "daraja": report.get("daraja"),
            "qayta_ishlatilgan": bool((report.get("kreativ") or {}).get("qayta_ishlatildi"))}


# ---------------------------------------------------------------------------------------------------------------
# reuse of an analysis (the guard checks again on the new post)
# ---------------------------------------------------------------------------------------------------------------

PER_PLACEMENT = ("R-IDENT",)  # the ad marker depends on the post: decided per post, never copied
LEVEL_RANK = {"QIZIL": 3, "SARIQ": 2, "YASHIL": 1}
OCR_QUOTE_S = 2.0


def _find(quote: str, folded) -> tuple[int, int] | None:
    from .normalize import fold_key

    k = fold_key(quote or "").strip()
    if len(k) < 2:
        return None
    i = folded.key.find(k)
    return None if i < 0 else folded.to_original(i, i + len(k))


def _quote_times(quote: str, report: dict) -> tuple[list[list[float]], list[str]]:
    """Where the quote is in the new post: speech segments and screen-text lines (their times), the caption (none)."""
    from .normalize import fold, fold_key

    k = fold_key(quote or "").strip()
    v = report.get("video") or {}
    spans, kinds = [], []
    for s in (v.get("nutq") or {}).get("segmentlar") or []:
        if k and k in fold(s.get("matn") or "").key:
            spans.append([float(s.get("boshlanish") or 0), float(s.get("tugash") or 0)])
            kinds.append("nutq")
    for ln in v.get("satrlar") or []:
        if k and k in fold(ln.get("matn") or "").key:
            t = float(ln.get("birinchi_vaqt_s") or 0)
            spans.append([t, t + OCR_QUOTE_S])
            kinds.append("kadr")
    if k and k in fold((report.get("dalil") or {}).get("izoh_matn") or "").key:
        kinds.append("izoh")
    return spans, kinds


def reanchor(orig: dict, new: dict) -> tuple[list[dict] | None, str | None]:
    """The original analysis' findings checked on the new post (QO'RIQCHI): every quote must be found in the new
    post's text (transcript, screen text, caption); times come from the new post. A finding without a quote stands
    only if the new post's own rules found the same rule. Per-post rules (the ad marker) are left out.
    -> (findings, None) or (None, why the reuse is refused)."""
    from .normalize import fold
    from .video_ads import merge_intervals

    text = new.get("matn") or ""
    folded = fold(text)
    own = {f["qoida_id"]: f for f in new.get("topilmalar") or []}
    frames = (new.get("video") or {}).get("kadrlar") or []
    out = []
    for f in orig.get("topilmalar") or []:
        if f["qoida_id"] in PER_PLACEMENT:
            continue
        quotes = [p.get("matn") for p in f.get("parchalar") or [] if p.get("matn")]
        if not quotes:
            if f["qoida_id"] in own:  # e.g. a "missing licence" finding: the new post's rules decided it again
                out.append(dict(own[f["qoida_id"]]))
                continue
            return None, f"{f['qoida_id']}: iqtibossiz topilma yangi postda qoidalar bilan tasdiqlanmadi"
        g = json.loads(json.dumps(f))
        parts, spans, kinds = [], [], set()
        for q in quotes:
            pos = _find(q, folded)
            if pos is None:
                return None, f"{f['qoida_id']}: «{q[:60]}» yangi postda topilmadi"
            parts.append({"start": pos[0], "end": pos[1], "matn": text[pos[0]:pos[1]]})
            sp, kd = _quote_times(q, new)
            spans += sp
            kinds.update(kd)
        g["parchalar"] = parts
        g["dalil"] = []
        if new.get("kirish_turi") == "video":
            iv = merge_intervals(spans) if spans else []
            g["oraliqlar_s"] = iv or None
            g["oraliq_s"] = [iv[0][0], iv[-1][1]] if iv else None
            g["vaqt_s"] = iv[0][0] if iv else 0.0
            g["kadrlar"] = []
            for a, _b in iv[:4]:
                near = min(frames, key=lambda k: abs(k["vaqt_s"] - a), default=None)
                if near and all(x["indeks"] != near["indeks"] for x in g["kadrlar"]):
                    g["kadrlar"].append({"indeks": near["indeks"], "vaqt_s": near["vaqt_s"], "joylar": []})
            g["manba"] = sorted(kinds) or ["izoh"]
        out.append(g)
    return out, None


def overall(findings: list[dict]) -> tuple[str, dict | None]:
    """The report's level and sanction from its findings (as app/rules: the heaviest sanction of the top level)."""
    level = max((f.get("daraja") for f in findings), key=lambda d: LEVEL_RANK.get(d, 0), default="YASHIL")
    if level == "YASHIL":
        return level, None
    top = [f for f in findings if f.get("daraja") == level and f.get("sanksiya")]
    if not top:
        return level, None
    best = max(top, key=lambda f: tuple(((f["sanksiya"] or {}).get("bhm") or [0, 0])[::-1]))
    return level, best["sanksiya"]


def saved_cost(orig: dict, orig_tasnif: dict | None) -> dict:
    """What the reuse saved: the original's LLM calls and cost (analysis + classification) and its LLM stages."""
    llm = orig.get("llm") or {}
    tl = (orig_tasnif or {}).get("llm") or {}
    st = (orig.get("video") or {}).get("bosqichlar_ms") or {}
    ms = sum(float(st.get(k) or 0) for k in ("qismlar_ms", "native_ms")) + float(tl.get("llm_ms") or 0)
    return {"llm_chaqiruvlar": int(llm.get("chaqiruvlar") or 0) + (1 if tl.get("model") else 0),
            "narx_usd": round(float(llm.get("narx_usd") or 0) + float(tl.get("narx_usd") or 0), 5),
            "vaqt_ms": round(ms)}
