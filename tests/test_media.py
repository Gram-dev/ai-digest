from pathlib import Path

from digest.media import classify_video, extract_media, fetch_page_media, youtube_id

FIX = Path(__file__).parent / "fixtures"


def test_youtube_ids():
    assert youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10") == "dQw4w9WgXcQ"
    assert youtube_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_id("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0") == "dQw4w9WgXcQ"
    assert youtube_id("https://m.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_id("https://www.youtube.com/@anthropic-ai") is None
    assert youtube_id("https://example.com/watch?v=dQw4w9WgXcQ") is None


def test_classify():
    assert classify_video("https://x.com/user/status/123")["kind"] == "x"
    assert classify_video("https://twitter.com/user/status/123")["url"] == "https://x.com/user/status/123"
    assert classify_video("https://vimeo.com/123456789")["kind"] == "vimeo"
    assert classify_video("https://cdn.site.com/a/demo.mp4")["kind"] == "file"
    assert classify_video("https://site.com/page") is None


def test_official_blog_page():
    html = (FIX / "official_blog.html").read_text()
    m = extract_media(html, "https://www.example.com/news/model-x")
    assert m["image"] == "https://www.example.com/images/model-x-hero.png"  # og:image, относительный путь раскрыт
    assert m["video"] == {"kind": "youtube", "id": "AbCdEfGhIjK", "url": "https://www.youtube.com/watch?v=AbCdEfGhIjK"}


def test_logo_skipped_and_video_file():
    html = (FIX / "video_page.html").read_text()
    m = extract_media(html, "https://example.org/blog/post")
    assert m["image"] == "https://example.org/media/chart-big.jpg"  # логотип из og:image и мелкая иконка пропущены
    assert m["video"]["kind"] == "file"
    assert m["video"]["url"] == "https://example.org/media/demo.webm"
    assert m["video"]["mime"] == "video/webm"
    assert m["video"]["poster"] == "https://example.org/media/poster.jpg"


def test_x_post_not_fetched():
    m = fetch_page_media("https://x.com/someone/status/1234567890")
    assert m == {"image": None, "video": {"kind": "x", "url": "https://x.com/someone/status/1234567890"}}


def test_empty_page():
    assert extract_media("<html><body>nothing</body></html>", "https://a.com") == {"image": None, "video": None}
