import re
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup, UnicodeDammit

try:
    import trafilatura
except ImportError:  # pragma: no cover - fallback handled via BeautifulSoup
    trafilatura = None

ANTI_SCRAPING_MESSAGE = "該網站不支援自動抓取，請改貼純文字"

ANTI_SCRAPING_STATUS_CODES = {401, 403, 406, 418, 429, 451, 503}

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
}

_STRONG_CHALLENGE_HTML_MARKERS = (
    "cf-browser-verification",
    "cf_chl_opt",
    "/cdn-cgi/challenge-platform",
    "__cf_chl_managed_tk__",
    "attention required! | cloudflare",
    "datadome",
    "incapsula incident id",
    "_incapsula_resource",
    "px-captcha",
    "perimeterx",
)

_CHALLENGE_TITLES = (
    "just a moment",
    "attention required",
    "access denied",
    "pardon our interruption",
    "robot check",
    "are you a robot",
    "verify you are human",
    "security check",
    "ddos-guard",
)

_SOFT_CHALLENGE_MARKERS = (
    "verify you are human",
    "checking your browser",
    "enable javascript and cookies to continue",
    "g-recaptcha",
    "h-captcha",
    "cf-turnstile",
    "captcha",
    "請開啟 javascript",
    "機器人驗證",
    "請完成驗證",
)

_NOISE_TAGS = (
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
    "svg",
    "iframe",
    "button",
)

_CHARSET_META_RE = re.compile(
    rb"""<meta[^>]+charset=["']?\s*([a-zA-Z0-9._-]+)""",
    re.IGNORECASE,
)


def is_url(value: str) -> bool:
    """Return True if value looks like a single-line http(s) URL."""
    trimmed = value.strip()
    if not trimmed or any(ch.isspace() for ch in trimmed):
        return False
    parsed = urlparse(trimmed)
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def normalize_url(value: str) -> str:
    """Normalize a user-supplied URL, prepending https:// if scheme is omitted."""
    trimmed = value.strip()
    if "://" not in trimmed and "." in trimmed and not any(ch.isspace() for ch in trimmed):
        return f"https://{trimmed}"
    return trimmed


def _decode_html(raw_bytes: bytes, content_type: str | None) -> str:
    if content_type:
        match = re.search(r"charset=([a-zA-Z0-9._-]+)", content_type, re.IGNORECASE)
        if match:
            charset = match.group(1).strip("\"' ")
            try:
                return raw_bytes.decode(charset, errors="replace")
            except LookupError:
                pass

    head_match = _CHARSET_META_RE.search(raw_bytes[:4096])
    if head_match:
        charset = head_match.group(1).decode("ascii", errors="ignore").strip()
        try:
            return raw_bytes.decode(charset, errors="replace")
        except LookupError:
            pass

    dammit = UnicodeDammit(raw_bytes, ["utf-8", "cp950", "big5", "gb18030", "latin-1"])
    if dammit.unicode_markup:
        return dammit.unicode_markup

    return raw_bytes.decode("utf-8", errors="replace")


def _has_anti_scraping_headers(headers: httpx.Headers) -> bool:
    if headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    if "x-datadome" in headers or "x-dd-type" in headers:
        return True
    return any(k.lower().startswith("x-px-") for k in headers.keys())


def _is_strong_anti_scraping_html(html_lower: str, soup: BeautifulSoup) -> bool:
    if any(marker in html_lower for marker in _STRONG_CHALLENGE_HTML_MARKERS):
        return True

    title_text = soup.title.get_text(" ", strip=True).lower() if soup.title else ""
    if any(t in title_text for t in _CHALLENGE_TITLES):
        return True

    return False


def _is_soft_anti_scraping_page(html_lower: str, extracted_text: str) -> bool:
    if len(extracted_text.strip()) >= 300:
        return False
    return any(marker in html_lower for marker in _SOFT_CHALLENGE_MARKERS)


def _extract_with_bs4(soup: BeautifulSoup) -> str:
    # Work on a fresh copy of body tags by decomposing noise elements
    for tag in soup.find_all(_NOISE_TAGS):
        tag.decompose()

    # Prefer semantic main containers
    container = (
        soup.find("article")
        or soup.find("main")
        or soup.find(attrs={"role": "main"})
        or soup.find(
            attrs={
                "class": re.compile(
                    r"(article[-_]?content|post[-_]?content|entry[-_]?content|story[-_]?body)",
                    re.IGNORECASE,
                )
            }
        )
    )

    target = container if container and len(container.get_text(strip=True)) >= 80 else (soup.body or soup)

    blocks: list[str] = []
    for elem in target.find_all(["h1", "h2", "h3", "p", "li"]):
        # Skip nested paragraphs inside list items or vice versa duplicates
        if elem.name == "p" and elem.find_parent("li") is not None:
            continue
        text = elem.get_text(" ", strip=True)
        if text:
            blocks.append(text)

    if blocks:
        return "\n\n".join(blocks)

    return target.get_text("\n", strip=True)


def _extract_main_text(html_text: str, url: str) -> str:
    if trafilatura is not None:
        extracted = trafilatura.extract(
            html_text,
            url=url,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )
        if extracted and len(extracted.strip()) >= 50:
            return extracted.strip()

    soup = BeautifulSoup(html_text, "html.parser")
    return _extract_with_bs4(soup).strip()


async def fetch_article_text(
    raw_url: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str | None, str | None]:
    """Fetch a webpage and extract its main article body text.

    Returns:
        (extracted_text, None) on success, or (None, error_message) on failure.
    """
    url = normalize_url(raw_url)
    if not is_url(url):
        return None, "網址格式不正確，請提供有效的 http:// 或 https:// 網址。"

    try:
        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS,
            follow_redirects=True,
            timeout=15.0,
            transport=transport,
        ) as client:
            response = await client.get(url)
    except httpx.TimeoutException:
        return None, "抓取網頁連線逾時，請稍後再試，或改貼純文字。"
    except httpx.RequestError:
        return None, "無法連線至該網站，請檢查網址是否正確，或改貼純文字。"

    if response.status_code in ANTI_SCRAPING_STATUS_CODES or _has_anti_scraping_headers(response.headers):
        return None, ANTI_SCRAPING_MESSAGE

    if response.status_code >= 400:
        return None, f"無法取得網頁內容（HTTP {response.status_code}），請確認網址是否正確。"

    content_type = response.headers.get("content-type", "")
    mime = content_type.split(";")[0].strip().lower()

    if mime == "text/plain":
        return _decode_html(response.content, content_type), None

    if mime and mime not in ("text/html", "application/xhtml+xml"):
        return None, f"該網址並非網頁內容（{mime}），請改貼純文字。"

    html_text = _decode_html(response.content, content_type)
    html_lower = html_text.lower()
    soup_for_check = BeautifulSoup(html_text, "html.parser")

    if _is_strong_anti_scraping_html(html_lower, soup_for_check):
        return None, ANTI_SCRAPING_MESSAGE

    extracted = _extract_main_text(html_text, str(response.url))

    if _is_soft_anti_scraping_page(html_lower, extracted):
        return None, ANTI_SCRAPING_MESSAGE

    if not extracted:
        # Often JS-rendered SPA or bot-gated empty shell
        if "<noscript" in html_lower and ("javascript" in html_lower or "enable js" in html_lower):
            return None, ANTI_SCRAPING_MESSAGE
        return None, ANTI_SCRAPING_MESSAGE

    return extracted, None
