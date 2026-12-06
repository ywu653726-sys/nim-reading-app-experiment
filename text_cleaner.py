import os
import re
import unicodedata

MIN_TEXT_LENGTH = int(os.getenv("MIN_TEXT_LENGTH", "10"))
MAX_TEXT_LENGTH = int(os.getenv("MAX_TEXT_LENGTH", "15000"))

# Zero-width, BOM, soft-hyphen, directional formatting characters
_INVISIBLE_CHARS_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]"
)
# Horizontal whitespace (spaces, tabs, NBSP, full-width spaces, etc.)
_HORIZONTAL_WS_RE = re.compile(r"[ \t\u00a0\u3000\u2000-\u200a\u202f\u205f]+")
# Excessive blank lines (3 or more consecutive newlines)
_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")
# At least some meaningful readable characters (Latin, digits, CJK, Kana, Hangul)
_READABLE_CHAR_RE = re.compile(
    r"[A-Za-z0-9\u4e00-\u9fff\u3400-\u4dbf\u3040-\u30ff\uac00-\ud7af]"
)


def _strip_garbled_chars(text: str) -> str:
    """Remove invisible formatting characters, replacement glyphs, PUA, and control chars."""
    text = _INVISIBLE_CHARS_RE.sub("", text)
    cleaned_chars: list[str] = []
    for ch in text:
        if ch == "\ufffd":
            continue
        if ch in ("\n", "\r", "\t"):
            cleaned_chars.append(ch)
            continue
        cat = unicodedata.category(ch)
        # Skip control chars (Cc), format chars (Cf), surrogates (Cs), private-use (Co)
        if cat in ("Cc", "Cf", "Cs", "Co"):
            continue
        cleaned_chars.append(ch)
    return "".join(cleaned_chars)


def clean_text(raw_text: str) -> str:
    """Normalize Unicode, strip garbled/control chars, and collapse redundant whitespace."""
    normalized = unicodedata.normalize("NFC", raw_text)
    stripped = _strip_garbled_chars(normalized)

    # Normalize line endings
    stripped = stripped.replace("\r\n", "\n").replace("\r", "\n")

    # Clean horizontal whitespace per line
    lines = [_HORIZONTAL_WS_RE.sub(" ", line).strip() for line in stripped.split("\n")]
    joined = "\n".join(lines)

    # Collapse excessive blank lines and trim outer whitespace
    joined = _EXCESS_NEWLINES_RE.sub("\n\n", joined)
    return joined.strip()


def validate_and_clean_text(
    raw_text: str,
    min_len: int = MIN_TEXT_LENGTH,
    max_len: int = MAX_TEXT_LENGTH,
) -> tuple[str | None, str | None]:
    """Validate and clean raw text before passing to AI inference.

    Returns:
        (cleaned_text, None) on success, or (None, error_message) on failure.
    """
    if not raw_text or not raw_text.strip():
        return None, "輸入內容為空，請提供有效文字。"

    non_ws_count = sum(1 for ch in raw_text if not ch.isspace())
    replacement_count = raw_text.count("\ufffd")
    if non_ws_count > 0 and replacement_count >= 3 and (replacement_count / non_ws_count) > 0.15:
        return None, "輸入內容包含過多亂碼，請確認文字編碼後再試。"

    cleaned = clean_text(raw_text)
    if not cleaned:
        return None, "輸入內容僅包含空白或無效字元，請提供有效文字。"

    if not _READABLE_CHAR_RE.search(cleaned):
        return None, "輸入內容無有效可讀文字，請確認內容後再試。"

    text_len = len(cleaned)
    if text_len < min_len:
        return None, f"文字內容過短（目前 {text_len} 字元，至少需 {min_len} 字元），請提供更完整的內容。"

    if text_len > max_len:
        return None, f"文字內容過長（目前 {text_len} 字元，上限 {max_len} 字元），請精簡後再試。"

    return cleaned, None
