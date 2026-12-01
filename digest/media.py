"""Этап 2: картинки и видео со страниц первоисточников (og:image, og:video, YouTube, <video>, посты в X)."""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 ai-digest/1.0"
)
VIDEO_EXT = (".mp4", ".webm", ".m4v", ".mov")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
X_HOSTS = {"x.com", "twitter.com", "www.x.com", "www.twitter.com", "mobile.twitter.com"}
# Сайты, где og:image почти всегда — логотип или заглушка, а не иллюстрация к новости
GENERIC_IMAGE_HINTS = ("logo", "favicon", "default-og", "default_og", "placeholder", "apple-touch-icon")

_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


# ---------- распознавание ссылок на видео ----------

def youtube_id(url: str) -> str | None:
    try:
        p = urlparse(url)
    except ValueError:
        return None
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    vid = None
    if host == "youtu.be":
        vid = p.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com", "music.youtube.com"):
        if p.path == "/watch":
            vid = (parse_qs(p.query).get("v") or [None])[0]
        else:
            m = re.match(r"^/(?:embed|shorts|live|v)/([^/?#]+)", p.path)
            vid = m.group(1) if m else None
    return vid if vid and _YT_ID.match(vid) else None


def vimeo_id(url: str) -> str | None:
    p = urlparse(url)
    host = (p.hostname or "").lower()
    if host.endswith("vimeo.com"):
        m = re.search(r"/(?:video/)?(\d{6,})", p.path)
        return m.group(1) if m else None
    return None


def is_x_post(url: str) -> bool:
    p = urlparse(url)
    return (p.hostname or "").lower() in X_HOSTS and "/status/" in p.path


def classify_video(url: str, mime: str = "") -> dict[str, str] | None:
    """Превращает ссылку в описание видео для шаблона или None, если это не видео."""
    if not url:
        return None
    if vid := youtube_id(url):
        return {"kind": "youtube", "id": vid, "url": f"https://www.youtube.com/watch?v={vid}"}
    if vid := vimeo_id(url):
        return {"kind": "vimeo", "id": vid, "url": f"https://vimeo.com/{vid}"}
    if is_x_post(url):
        return {"kind": "x", "url": url.replace("twitter.com", "x.com")}
    path = urlparse(url).path.lower()
    if mime.startswith("video/") or path.endswith(VIDEO_EXT):
        return {"kind": "file", "url": url, "mime": mime or "video/mp4"}
    return None


# ---------- разбор HTML ----------

def _meta(soup: BeautifulSoup, *names: str) -> list[str]:
    out = []
    for name in names:
        for tag in soup.find_all("meta", attrs={"property": name}) + soup.find_all("meta", attrs={"name": name}):
            content = (tag.get("content") or "").strip()
            if content and content not in out:
                out.append(content)
    return out


def _looks_generic(url: str) -> bool:
    low = url.lower()
    return any(h in low for h in GENERIC_IMAGE_HINTS) or low.endswith(".svg") or low.endswith(".ico")


def extract_media(html: str, base_url: str) -> dict[str, Any]:
    """Достаёт со страницы главную картинку и видео. Ничего не скачивает."""
    soup = BeautifulSoup(html, "html.parser")
    result: dict[str, Any] = {"image": None, "video": None}

    # Картинка: og:image → twitter:image → первая крупная картинка статьи
    candidates = _meta(soup, "og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src")
    body = soup.find("article") or soup.find("main") or soup
    for img in body.find_all("img", limit=40):
        src = img.get("src") or img.get("data-src") or ""
        if not src or src.startswith("data:"):
            continue
        try:
            w = int(str(img.get("width") or 0).rstrip("px") or 0)
        except ValueError:
            w = 0
        if w and w < 400:
            continue
        candidates.append(src)
    for c in candidates:
        absolute = urljoin(base_url, c)
        if absolute.startswith("http") and not _looks_generic(absolute):
            result["image"] = absolute
            break

    # Видео: og:video → twitter:player → iframe → <video> → ссылки на YouTube в тексте
    videos: list[dict[str, str]] = []
    og_types = _meta(soup, "og:video:type")
    for v in _meta(soup, "og:video:secure_url", "og:video:url", "og:video"):
        if c := classify_video(urljoin(base_url, v), og_types[0] if og_types else ""):
            videos.append(c)
    for v in _meta(soup, "twitter:player:stream", "twitter:player"):
        if c := classify_video(urljoin(base_url, v)):
            videos.append(c)
    for frame in body.find_all("iframe"):
        if c := classify_video(urljoin(base_url, frame.get("src") or frame.get("data-src") or "")):
            videos.append(c)
    for tag in body.find_all("video"):
        srcs = [tag.get("src")] + [s.get("src") for s in tag.find_all("source")]
        for s in filter(None, srcs):
            mime = ""
            src_tag = tag.find("source", src=s)
            if src_tag is not None:
                mime = src_tag.get("type") or ""
            if c := classify_video(urljoin(base_url, s), mime or "video/mp4"):
                if tag.get("poster"):
                    c["poster"] = urljoin(base_url, tag["poster"])
                videos.append(c)
                break
    for a in body.find_all("a", href=True, limit=400):
        if youtube_id(a["href"]):
            videos.append(classify_video(a["href"]))  # type: ignore[arg-type]

    # Приоритет: YouTube/Vimeo, затем файл, затем пост в X
    order = {"youtube": 0, "vimeo": 1, "file": 2, "x": 3}
    videos.sort(key=lambda v: order.get(v["kind"], 9))
    result["video"] = videos[0] if videos else None
    return result


# ---------- сеть ----------

def _client() -> httpx.Client:
    return httpx.Client(
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        },
        follow_redirects=True,
        timeout=httpx.Timeout(30.0, connect=10.0),  # госсайты бывают медленными
    )


def fetch_page_media(url: str, client: httpx.Client | None = None) -> dict[str, Any]:
    """Скачивает страницу (только HTML, до 3 МБ) и извлекает медиа. Ошибки не пробрасывает."""
    empty = {"image": None, "video": None}
    if is_x_post(url):
        return {"image": None, "video": {"kind": "x", "url": url}}
    own = client is None
    client = client or _client()
    try:
        with client.stream("GET", url) as r:
            if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
                return empty
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size > 3_000_000:
                    break
            html = b"".join(chunks).decode(r.encoding or "utf-8", errors="replace")
        return extract_media(html, str(r.url))
    except (httpx.HTTPError, ValueError) as err:
        log.info("Не удалось открыть %s: %s", url, err)
        return empty
    finally:
        if own:
            client.close()


def image_ok(url: str, client: httpx.Client) -> bool:
    """Проверяет, что картинка отдаётся (без скачивания целиком)."""
    if not url:
        return False
    try:
        with client.stream("GET", url, headers={"Accept": "image/*"}) as r:
            ctype = r.headers.get("content-type", "")
            return r.status_code < 400 and (ctype.startswith("image/") or urlparse(url).path.lower().endswith(IMAGE_EXT))
    except httpx.HTTPError:
        return False


def _enrich_item(item: dict[str, Any], check_images: bool) -> dict[str, Any]:
    """Картинка и видео берутся только из первоисточника или из ссылок, найденных редактором.

    Страницы СМИ не используются: их обложки — чаще всего фото людей или стоковые снимки.
    """
    media: dict[str, Any] = {"image": None, "image_page": None, "video": None}
    allow_image = not item.get("about_person")

    # Видео, которые редактор нашёл сам, важнее всего
    for v in item.get("video_urls", []):
        if c := classify_video(v):
            media["video"] = c
            break

    with _client() as client:
        given = item.get("image_url")
        if allow_image and given and (not check_images or image_ok(given, client)):
            media["image"], media["image_page"] = given, item["primary_url"]

        need_image = allow_image and not media["image"]
        if need_image or not media["video"]:
            found = fetch_page_media(item["primary_url"], client)
            if need_image and found["image"]:
                if not check_images or image_ok(found["image"], client):
                    media["image"], media["image_page"] = found["image"], item["primary_url"]
            if not media["video"] and found["video"]:
                media["video"] = found["video"]

    if media["video"] and media["video"]["kind"] == "file" and not media["video"].get("poster") and media["image"]:
        media["video"]["poster"] = media["image"]
    item["media"] = media
    return item


def enrich(
    digest: dict[str, Any], check_images: bool = True, workers: int = 8, keys: tuple[str, ...] = ("news", "guides")
) -> dict[str, Any]:
    """Добавляет к каждому материалу (новости, гайды, инциденты…) поле media. Параллельно, с таймаутами."""
    items = [it for key in keys for it in digest.get(key) or []]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lambda it: _enrich_item(it, check_images), items))
    found = sum(1 for it in items if it["media"]["image"] or it["media"]["video"])
    log.info("Медиа найдены для %d из %d материалов", found, len(items))
    return digest
