import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field


def _load_env_safely(env_path: Path) -> None:
    try:
        if env_path.is_file():
            load_dotenv(env_path, override=False)
    except OSError:
        # Ignore unreadable external env paths (e.g., restricted permissions in sandbox)
        pass


# Load environment variables before importing ai_analyzer
_BASE_DIR = Path(__file__).resolve().parent
_load_env_safely(_BASE_DIR / ".env")
_load_env_safely(_BASE_DIR / "01.env")
_load_env_safely(Path(r"C:\Users\User\Downloads\01.env"))

from ai_analyzer import analyze_text  # noqa: E402
from text_cleaner import validate_and_clean_text  # noqa: E402
from web_scraper import fetch_article_text, is_url  # noqa: E402


def _get_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "*").strip()
    if not raw or raw == "*":
        return ["*"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


app = FastAPI(
    title="AI Article Analyzer API",
    description="接收前端傳入的純文字或網頁網址，進行抓取與文本清理後呼叫 AI 分析並回傳標準 JSON。",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    content: str | None = Field(default=None, description="待分析的純文字或網頁網址")
    text: str | None = Field(default=None, description="純文字內容（可與 content 二擇一）")
    url: str | None = Field(default=None, description="網頁網址（可與 content 二擇一）")
    input_type: Literal["auto", "text", "url"] | None = Field(
        default="auto",
        description="輸入類型：auto（自動判斷）、text（純文字）、url（網址）",
    )
    type: Literal["auto", "text", "url"] | None = Field(
        default=None,
        description="input_type 的別名欄位",
    )


class ComplexSentenceItem(BaseModel):
    original: str
    structure: str
    plain_explanation: str


class AnalyzeResponse(BaseModel):
    status: Literal["success", "error"]
    summary: str = ""
    keywords: list[str] = Field(default_factory=list)
    complex_sentences: list[ComplexSentenceItem] = Field(default_factory=list)
    error_message: str = ""


def _error_json(message: str) -> AnalyzeResponse:
    return AnalyzeResponse(
        status="error",
        summary="",
        keywords=[],
        complex_sentences=[],
        error_message=message,
    )


def _resolve_input(payload: AnalyzeRequest) -> tuple[Literal["text", "url"], str]:
    mode = payload.type or payload.input_type or "auto"

    has_url_field = bool(payload.url and payload.url.strip())
    has_text_field = bool(payload.text and payload.text.strip())

    if has_url_field and not has_text_field:
        return "url", payload.url.strip()  # type: ignore[union-attr]
    if has_text_field and not has_url_field:
        return "text", payload.text  # type: ignore[return-value]

    raw_value = payload.content
    if raw_value is None:
        raw_value = payload.url if has_url_field else (payload.text or "")

    if mode == "url":
        return "url", raw_value.strip()
    if mode == "text":
        return "text", raw_value

    if is_url(raw_value):
        return "url", raw_value.strip()
    return "text", raw_value


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze(payload: AnalyzeRequest) -> AnalyzeResponse:
    mode, raw_value = _resolve_input(payload)

    if mode == "url":
        raw_text, scrape_error = await fetch_article_text(raw_value)
        if scrape_error or raw_text is None:
            return _error_json(scrape_error or "無法擷取網頁內容，請改貼純文字。")
    else:
        raw_text = raw_value

    cleaned_text, clean_error = validate_and_clean_text(raw_text)
    if clean_error or cleaned_text is None:
        return _error_json(clean_error or "輸入內容無效，請重新確認。")

    result = await run_in_threadpool(analyze_text, cleaned_text)

    return AnalyzeResponse(
        status=result.get("status", "error"),
        summary=result.get("summary", ""),
        keywords=result.get("keywords", []),
        complex_sentences=result.get("complex_sentences", []),
        error_message=result.get("error_message", ""),
    )
