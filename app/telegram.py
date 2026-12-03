"""Public Telegram channels through the web preview t.me/s/<channel> (no account, no API key).

Used by scripts/collect_telegram.py (training data) and by the API (one post link, channel scan).
Downloaded HTML and images are untrusted data: the processes that call this module run in isolated mode
(`python -I`), and only public channels are read, with pauses between pages.
"""
from __future__ import annotations

import random
import re
import sys
import time

BASE = "https://t.me/s/"
# generic browser-like UA; no personal or project details are sent
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0 Safari/537.36",
    "Accept-Language": "uz,ru;q=0.8,en;q=0.6",
}
CHANNEL_RE = re.compile(r"^[A-Za-z0-9_]{4,64}$")
POST_LINK_RE = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/(?:s/)?([A-Za-z0-9_]{4,64})/(\d+)")
_URL_IN_STYLE = re.compile(r"url\(['\"]?([^'\")]+)['\"]?\)")
MAX_IMAGE_BYTES = 15 * 1024 * 1024


def _text_with_breaks(node) -> str:
    """Inner text of a message node; <br> become newlines, emoji images keep their alt text."""
    if node is None:
        return ""
    html = node.html or ""
    html = re.sub(r"<br\s*/?>", "\n", html)
    from selectolax.lexbor import LexborHTMLParser as HTMLParser

    return HTMLParser(html).text(separator="", strip=False).strip()


def _video_src(msg) -> str | None:
    """Direct video file of a post (the web preview has it for short videos), else None."""
    v = msg.css_first("video.tgme_widget_message_video, video")
    src = (v.attributes.get("src") or "") if v is not None else ""
    return src if src.startswith("https://") else None


def _duration(node) -> float | None:
    """'1:23' or '1:02:03' -> seconds."""
    parts = (node.text(strip=True) if node is not None else "").split(":")
    if not parts or not all(x.isdigit() for x in parts):
        return None
    s = 0
    for x in parts:
        s = s * 60 + int(x)
    return float(s)


def parse_page(html: str, channel_hint: str | None = None) -> list[dict]:
    """Parse one t.me/s page into post dicts (newest last, as on the page)."""
    from selectolax.lexbor import LexborHTMLParser as HTMLParser

    tree = HTMLParser(html)
    posts = []
    for msg in tree.css("div.tgme_widget_message[data-post]"):
        data_post = msg.attributes.get("data-post") or ""
        if "/" not in data_post:
            continue
        chan, _, pid = data_post.rpartition("/")
        if not pid.isdigit():
            continue
        text = _text_with_breaks(msg.css_first("div.tgme_widget_message_text"))
        t = msg.css_first("a.tgme_widget_message_date time")
        date = (t.attributes.get("datetime") or "") if t else ""
        album = []  # (message id, image url) of each photo of an album: one t.me/s post, id of its first photo
        for a in msg.css("a.tgme_widget_message_photo_wrap[href]"):
            m_id = re.search(r"/(\d+)(?:\?|$)", a.attributes.get("href") or "")
            m_url = _URL_IN_STYLE.search(a.attributes.get("style") or "")
            if m_id and m_url:
                album.append((int(m_id.group(1)), m_url.group(1)))
        photos = []
        for a in msg.css("a.tgme_widget_message_photo_wrap, i.tgme_widget_message_video_thumb, "
                         "a.tgme_widget_message_link_preview i.link_preview_image"):
            m = _URL_IN_STYLE.search(a.attributes.get("style") or "")
            if m:
                photos.append(m.group(1))
        views = msg.css_first("span.tgme_widget_message_views")
        fwd = msg.css_first("a.tgme_widget_message_forwarded_from_name, span.tgme_widget_message_forwarded_from_name")
        prev = msg.css_first("a.tgme_widget_message_link_preview")
        preview = None
        if prev is not None:
            title = prev.css_first(".link_preview_title")
            desc = prev.css_first(".link_preview_description")
            preview = {
                "url": prev.attributes.get("href"),
                "sarlavha": title.text(strip=True) if title else "",
                "tavsif": desc.text(strip=True) if desc else "",
            }
        posts.append({
            "kanal": channel_hint or chan,
            "id": int(pid),
            "havola": f"https://t.me/{chan}/{pid}",
            "sana": date,
            "matn": text,
            "rasm_urllar": photos,
            "video": msg.css_first(".tgme_widget_message_video_player, video") is not None,
            "video_url": _video_src(msg),
            "video_s": _duration(msg.css_first(".message_video_duration")),
            "media_korinmaydi": msg.css_first(".message_media_not_supported") is not None,
            "korishlar": views.text(strip=True) if views else "",
            "forward": fwd.text(strip=True) if fwd else "",
            "havola_preview": preview,
            "albom": album if len(album) > 1 else [],
        })
    return posts


def fetch(client, url: str, max_tries: int = 4) -> str | None:
    """GET with back-off on 429/5xx. Returns the HTML or None."""
    delay = 30.0
    for _ in range(max_tries):
        try:
            r = client.get(url)
        except Exception as e:  # noqa: BLE001 - network errors: wait and retry
            print(f"  ! {url}: {e}", file=sys.stderr)
            time.sleep(min(delay, 60))
            delay *= 2
            continue
        if r.status_code == 200:
            return r.text
        if r.status_code in (429, 500, 502, 503):
            wait = float(r.headers.get("Retry-After") or delay)
            print(f"  ! {url}: HTTP {r.status_code}, {wait:.0f} s kutiladi", file=sys.stderr)
            time.sleep(min(wait, 120))
            delay *= 2
            continue
        print(f"  ! {url}: HTTP {r.status_code}", file=sys.stderr)
        return None
    return None


def client(timeout: float = 30.0):
    import httpx

    return httpx.Client(headers=HEADERS, timeout=timeout, follow_redirects=True)


def parse_post_link(url: str) -> tuple[str, int] | None:
    m = POST_LINK_RE.search(url or "")
    return (m.group(1), int(m.group(2))) if m else None


def fetch_post(url: str) -> dict | None:
    """One public post by its link (t.me/<kanal>/<id>): the t.me/s page that ends with this post."""
    parsed = parse_post_link(url)
    if parsed is None:
        return None
    channel, pid = parsed
    with client() as c:
        html = fetch(c, f"{BASE}{channel}?before={pid + 1}", max_tries=2)
    if not html:
        return None
    for p in parse_page(html, channel):
        if p["id"] == pid:
            return p
        ids = dict(p.get("albom") or [])
        if pid in ids:  # a link to one photo of an album (Telegram's "copy link" often gives the last one)
            first = ids[pid]
            p["rasm_urllar"] = [first] + [u for u in p["rasm_urllar"] if u != first]  # that photo is analysed
            return p
    return None


def fetch_recent(channel: str, limit: int = 40, delay: tuple[float, float] = (1.5, 3.0),
                 max_pages: int = 10) -> list[dict]:
    """The newest `limit` posts of a public channel (about 20 per page, paced)."""
    if not CHANNEL_RE.match(channel or ""):
        raise ValueError(f"noto'g'ri kanal nomi: {channel!r}")
    posts: dict[int, dict] = {}
    before = None
    with client() as c:
        for page in range(max_pages):
            html = fetch(c, BASE + channel + (f"?before={before}" if before else ""), max_tries=2)
            if not html:
                break
            got = parse_page(html, channel)
            for p in got:
                posts[p["id"]] = p
            if not got or len(posts) >= limit or min(p["id"] for p in got) <= 1:
                break
            before = min(p["id"] for p in got)
            time.sleep(random.uniform(*delay))
    return [posts[k] for k in sorted(posts, reverse=True)[:limit]]


def download_image(url: str, max_bytes: int = MAX_IMAGE_BYTES) -> bytes | None:
    """First image of a post (telesco.pe CDN). Size-limited; None on any error."""
    if not url or not url.startswith("https://"):
        return None
    try:
        with client() as c:
            r = c.get(url)
        if r.status_code != 200 or len(r.content) > max_bytes:
            return None
        return r.content
    except Exception:  # noqa: BLE001 - a missing image only means text-only analysis
        return None


MAX_VIDEO_BYTES = 100 * 1024 * 1024


def download_video(url: str, max_bytes: int = MAX_VIDEO_BYTES) -> bytes | None:
    """A post's video file (size-limited, streamed); None on any error or if it is too big."""
    if not url or not url.startswith("https://"):
        return None
    try:
        with client(timeout=120.0) as c, c.stream("GET", url) as r:
            if r.status_code != 200:
                return None
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > max_bytes:
                    return None
            return bytes(buf)
    except Exception:  # noqa: BLE001 - no video: the post's text and thumbnail are still analysed
        return None


def fetch_channel_info(channel: str) -> dict | None:
    """Title and subscriber count of a public channel from t.me/s/<channel> (confirmation when a source is added).
    None if there is no public channel with this name; RuntimeError if the page could not be loaded."""
    from selectolax.lexbor import LexborHTMLParser as HTMLParser

    if not CHANNEL_RE.match(channel or ""):
        return None
    with client() as c:
        html = fetch(c, BASE + channel, max_tries=2)
    if html is None:
        raise RuntimeError("t.me sahifasi yuklanmadi (internet)")
    tree = HTMLParser(html)
    title = tree.css_first(".tgme_channel_info_header_title")
    if title is None:
        return None
    subs = None
    for n in tree.css(".tgme_channel_info_counter"):
        t = n.text(strip=True)
        if "subscriber" in t or "member" in t:
            num = re.match(r"([\d.,]+)\s*([KM]?)", t)
            if num:
                subs = int(float(num.group(1).replace(",", "")) * {"K": 1e3, "M": 1e6}.get(num.group(2), 1))
    desc = tree.css_first(".tgme_channel_info_description")
    photo = tree.css_first(".tgme_page_photo_image img") or tree.css_first(".tgme_channel_info_header img")
    return {"nomi": title.text(strip=True), "obunachilar": subs,
            "tavsif": desc.text(strip=True) if desc is not None else None,
            "rasm_url": photo.attributes.get("src") if photo is not None else None}


def post_exists(channel: str, pid: int | str) -> bool | None:
    """Is a public post still on the channel? True / False (the page loaded, the post is not there: deleted) /
    None (the page did not load: unknown)."""
    pid = int(pid)
    with client() as c:
        html = fetch(c, f"{BASE}{channel}?before={pid + 1}", max_tries=2)
    if not html:
        return None
    posts = parse_page(html, channel)
    if any(p["id"] == pid or pid in dict(p.get("albom") or []) for p in posts):
        return True
    return False if posts else None  # an empty page (closed channel, layout change) says nothing
