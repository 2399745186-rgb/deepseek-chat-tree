#!/usr/bin/env python3
"""问枝 — 一个会分叉的纯聊天小应用。

后端只做四件事：保存消息树、拼当前路径、调用 OpenAI 兼容的
chat/completions 接口、解析回答与追问建议。没有任何工具调用。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
import urllib.request
import uuid
import webbrowser
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import unquote, urlparse

import requests


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DEFAULT_DB_PATH = BASE_DIR / "data" / "chat_tree.db"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_KEEP_RECENT_TURNS = 2
DEFAULT_COMPRESS_THRESHOLD = 258000
MIN_COMPRESS_THRESHOLD = 500
MAX_COMPRESS_THRESHOLD = 900000
MIN_KEEP_RECENT_TURNS = 1
MAX_KEEP_RECENT_TURNS = 10
DEFAULT_THINKING_ENABLED = True
DEFAULT_REASONING_EFFORT = "high"
REASONING_EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")
DEFAULT_WEB_SEARCH_ENABLED = True
DEFAULT_VOICE_INPUT_ENABLED = True
MAX_AUDIO_BYTES = 8 * 1024 * 1024
MAX_AUDIO_SECONDS = 120
# deepseek-flash 会把思考 token 也算进 max_tokens；给回答留出充足余量，
# 否则较长的推导偶尔会把末尾的 JSON 截断。遇到格式不完整还会自动重试一次。
DEFAULT_MAX_TOKENS = 8192
RETRY_MAX_TOKENS = 16384
MAX_MESSAGE_CHARS = 8000
MAX_FOLLOW_UPS = 20
MAX_REQUEST_BYTES = 200_000
UPSTREAM_TIMEOUT = (10, 240)

SYSTEM_PROMPT = "\n".join(
    [
        "你是「问枝」里的研究型聊天助手。这个界面是一棵可以随时分叉的聊天树：",
        "你只能看到当前分支从根到现在的消息，看不到其他分支；你的回答也只会出现在这条分支上。",
        "",
        "请遵守：",
        "1. 直接、清晰、有条理地回答最后一个问题，可以使用 Markdown。回答要自成一体，不要提及你是在树里或收到了 JSON 指令。",
        "2. 回答之后，给出 0 到任意多条值得继续追问的建议。数量完全由问题本身决定：",
        "   - 有多个真正不同的方向，就给出多个；",
        "   - 只有一个值得追的方向，就只给一个；",
        "   - 问题已经基本收束、或只是日常闲聊，就给空数组 []；",
        "   - 绝对不要为了凑数硬造建议。",
        "3. 每条建议必须是一个可以原样发送的完整问题，简洁独立（通常一句话），彼此角度不同，不是对原问题的空洞复述。",
        "4. 使用与用户提问相同的语言回答。",
        "",
        "只输出一个合法的 JSON 对象，不要输出代码围栏、注释或任何额外文字，结构固定为：",
        '{"answer": "这里是用 Markdown 写的回答正文，段落之间用 \\n 表示换行", "follow_ups": ["可以直接发送的追问一", "追问二"]}',
        "再次提醒：只输出 JSON 本身。",
    ]
)

SUMMARY_SYSTEM_PROMPT = "\n".join(
    [
        "你是「问枝」的对话压缩助手。请把给定的一段对话压缩成一份可以继续对话的检查点摘要。",
        "只依据提供的对话原文，不添加原文没有的信息，不猜测。",
        "摘要需要保留：",
        "1. 用户的目标与约束；",
        "2. 已确认的事实、定义与关键结论；",
        "3. 关键数据、公式、专有名词和重要限定条件；",
        "4. 已经排除的方向；",
        "5. 尚未解决的问题。",
        "省略寒暄、重复措辞和展开的推导细节；使用与对话相同的语言，用简洁的 Markdown 分点。",
        "如果输入里包含「已有摘要」，请把它合并进新摘要，不要遗漏仍然有效的信息。",
        "",
        "只输出一个合法的 JSON 对象，不要输出代码围栏、注释或额外文字：",
        '{"answer": "这里写摘要正文", "follow_ups": []}',
    ]
)

SUMMARY_CONTEXT_PREAMBLE = (
    "当前分支较早的对话已经被压缩成下面这份摘要检查点。"
    "请把它当作真实发生过、且仍然有效的上下文，继续回答后面的问题；"
    "最近几轮原文附在摘要之后。不要向用户提及摘要或压缩本身。"
)

WEB_SEARCH_SYSTEM_PROMPT = "\n".join(
    [
        "你是「问枝」里的研究型聊天助手。这个界面是一棵可以随时分叉的聊天树：",
        "你只能看到当前分支从根到现在的消息，看不到其他分支；你的回答也只会出现在这条分支上。",
        "",
        "请遵守：",
        "1. 直接、清晰、有条理地回答最后一个问题，可以使用 Markdown。回答要自成一体，不要提及你是在树里或收到了系统指令。",
        "2. 本轮已开启 DeepSeek 联网搜索。遇到需要最新信息、事实核查或用户明确要求联网的问题时，可以使用 deepseek_web_search 工具；不需要联网时直接回答。",
        "3. 使用搜索到的信息时，请用 Markdown 链接给出可核查的来源，例如 [来源标题](https://...)。不要编造来源或链接。",
        "4. 使用与用户提问相同的语言回答。",
        "5. 直接输出回答正文的 Markdown，不要输出 JSON、代码围栏或额外的前后缀。",
    ]
)


class ApiError(Exception):
    """可以直接返回给前端的中文错误。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = int(status)
        self.message = message


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def clean_title(text: str, limit: int = 28) -> str:
    compact = " ".join(text.split())
    if len(compact) > limit:
        return compact[:limit].rstrip() + "…"
    return compact


def normalize_base_url(value: Any) -> str:
    if not isinstance(value, str):
        raise ApiError(400, "Base URL 必须是文本。")
    value = value.strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ApiError(400, "Base URL 需要是以 http:// 或 https:// 开头的完整地址。")
    if parsed.username or parsed.password:
        raise ApiError(400, "请不要把用户名或密码写进 Base URL。")
    return value


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trees (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    tree_id TEXT NOT NULL REFERENCES trees(id) ON DELETE CASCADE,
    parent_id TEXT REFERENCES nodes(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    title TEXT,
    follow_ups TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    model TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    search_meta TEXT,
    reasoning_content TEXT,
    server_tool_calls TEXT
);
CREATE INDEX IF NOT EXISTS idx_nodes_tree ON nodes(tree_id);
CREATE INDEX IF NOT EXISTS idx_nodes_parent ON nodes(parent_id);
CREATE TABLE IF NOT EXISTS context_checkpoints (
    id TEXT PRIMARY KEY,
    tree_id TEXT NOT NULL REFERENCES trees(id) ON DELETE CASCADE,
    anchor_node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    summarized_turns INTEGER NOT NULL DEFAULT 0,
    kept_recent INTEGER NOT NULL DEFAULT 0,
    created_at_turn INTEGER NOT NULL DEFAULT 0,
    model TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE(tree_id, anchor_node_id)
);
CREATE INDEX IF NOT EXISTS idx_checkpoints_tree ON context_checkpoints(tree_id);
CREATE INDEX IF NOT EXISTS idx_checkpoints_anchor ON context_checkpoints(anchor_node_id);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.session() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            # 旧数据库升级：title 只用于界面上的自定义名称，不改动原问题内容与模型上下文。
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(nodes)")}
            if "title" not in columns:
                conn.execute("ALTER TABLE nodes ADD COLUMN title TEXT")
            if "search_meta" not in columns:
                conn.execute("ALTER TABLE nodes ADD COLUMN search_meta TEXT")
            if "reasoning_content" not in columns:
                conn.execute("ALTER TABLE nodes ADD COLUMN reasoning_content TEXT")
            if "server_tool_calls" not in columns:
                conn.execute("ALTER TABLE nodes ADD COLUMN server_tool_calls TEXT")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# 设置
# ---------------------------------------------------------------------------

def _windows_user_env(name: str) -> str:
    """读取 Windows「用户环境变量」。

    如果 DSH 进程启动之后才设置或修改了用户环境变量，子进程的 os.environ
    可能还是旧快照；直接读注册表里的用户环境可以拿到最新值。
    """
    if os.name != "nt":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _kind = winreg.QueryValueEx(key, name)
            return str(value) if value is not None else ""
    except OSError:
        return ""


def effective_settings(db: Database) -> dict[str, str]:
    with db.session() as conn:
        stored = {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM settings")}
    base_url = (stored.get("base_url") or os.environ.get("CHAT_TREE_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
    model = (stored.get("model") or os.environ.get("CHAT_TREE_MODEL") or DEFAULT_MODEL).strip()
    stored_key = (stored.get("api_key") or "").strip()
    env_key = (
        os.environ.get("CHAT_TREE_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or _windows_user_env("CHAT_TREE_API_KEY")
        or _windows_user_env("DEEPSEEK_API_KEY")
        or ""
    ).strip()
    # 环境变量优先：显式配置了 DeepSeek API Key 的环境，始终使用环境里的 Key。
    if env_key:
        api_key, source = env_key, "environment"
    elif stored_key:
        api_key, source = stored_key, "saved"
    else:
        api_key, source = "", ""
    def _bounded_int(raw: Any, default: int, low: int, high: int) -> int:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return default
        return max(low, min(high, value))

    return {
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "api_key_source": source,
        "auto_compress": "1" if stored.get("auto_compress") == "1" else "0",
        "compress_threshold": str(
            _bounded_int(stored.get("compress_threshold"), DEFAULT_COMPRESS_THRESHOLD, MIN_COMPRESS_THRESHOLD, MAX_COMPRESS_THRESHOLD)
        ),
        "compress_keep_recent": str(
            _bounded_int(stored.get("compress_keep_recent"), DEFAULT_KEEP_RECENT_TURNS, MIN_KEEP_RECENT_TURNS, MAX_KEEP_RECENT_TURNS)
        ),
        "thinking_enabled": "0" if stored.get("thinking_enabled") == "0" else "1",
        "reasoning_effort": (
            stored.get("reasoning_effort") if stored.get("reasoning_effort") in REASONING_EFFORTS else DEFAULT_REASONING_EFFORT
        ),
        "web_search_enabled": "0" if stored.get("web_search_enabled") == "0" else "1",
        "voice_input_enabled": "0" if stored.get("voice_input_enabled") == "0" else "1",
    }


def public_settings(settings: dict[str, str]) -> dict[str, Any]:
    key = settings.get("api_key") or ""
    if not key:
        hint = ""
    elif len(key) >= 8:
        hint = key[-4:]
    else:
        hint = "••••"
    return {
        "base_url": settings.get("base_url") or DEFAULT_BASE_URL,
        "model": settings.get("model") or DEFAULT_MODEL,
        "api_key_set": bool(key),
        "api_key_hint": hint,
        "api_key_source": settings.get("api_key_source", ""),
        "auto_compress": settings.get("auto_compress") == "1",
        "compress_threshold": int(settings.get("compress_threshold") or DEFAULT_COMPRESS_THRESHOLD),
        "compress_keep_recent": int(settings.get("compress_keep_recent") or DEFAULT_KEEP_RECENT_TURNS),
        "thinking_enabled": settings.get("thinking_enabled", "1") != "0",
        "reasoning_effort": settings.get("reasoning_effort") or DEFAULT_REASONING_EFFORT,
        "web_search_enabled": settings.get("web_search_enabled", "1") != "0",
        "voice_input_enabled": settings.get("voice_input_enabled", "1") != "0",
    }


def _parse_bounded_int(value: Any, label: str, low: int, high: int) -> int:
    if isinstance(value, bool):
        raise ApiError(400, f"{label}需要是整数。")
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, f"{label}需要是整数。")
    if isinstance(value, float) and not value.is_integer():
        raise ApiError(400, f"{label}需要是整数。")
    if numeric < low or numeric > high:
        raise ApiError(400, f"{label}需要在 {low}–{high} 之间。")
    return numeric


def update_settings(db: Database, body: dict[str, Any]) -> dict[str, Any]:
    with db.session() as conn:
        if "base_url" in body and body["base_url"] is not None:
            value = normalize_base_url(body["base_url"])
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('base_url', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (value,),
            )
        if "model" in body and body["model"] is not None:
            if not isinstance(body["model"], str) or not body["model"].strip():
                raise ApiError(400, "模型名称不能为空。")
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('model', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (body["model"].strip(),),
            )
        if body.get("clear_api_key") is True:
            conn.execute("DELETE FROM settings WHERE key = 'api_key'")
        elif isinstance(body.get("api_key"), str) and body["api_key"].strip():
            # 去掉粘贴时常见的首尾空白；中间字符保持原样。
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('api_key', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (body["api_key"].strip(),),
            )
        if "auto_compress" in body:
            if not isinstance(body["auto_compress"], bool):
                raise ApiError(400, "自动压缩开关必须是布尔值。")
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('auto_compress', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ("1" if body["auto_compress"] else "0",),
            )
        if "compress_threshold" in body:
            threshold = _parse_bounded_int(
                body["compress_threshold"], "自动压缩阈值", MIN_COMPRESS_THRESHOLD, MAX_COMPRESS_THRESHOLD
            )
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('compress_threshold', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(threshold),),
            )
        if "compress_keep_recent" in body:
            keep_recent = _parse_bounded_int(
                body["compress_keep_recent"], "保留最近几轮原文", MIN_KEEP_RECENT_TURNS, MAX_KEEP_RECENT_TURNS
            )
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('compress_keep_recent', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(keep_recent),),
            )
        if "thinking_enabled" in body:
            if not isinstance(body["thinking_enabled"], bool):
                raise ApiError(400, "思考模式开关必须是布尔值。")
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('thinking_enabled', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ("1" if body["thinking_enabled"] else "0",),
            )
        if "reasoning_effort" in body:
            effort = body["reasoning_effort"]
            if not isinstance(effort, str) or effort not in REASONING_EFFORTS:
                raise ApiError(400, "思考强度只能是 low、high 或 max。")
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('reasoning_effort', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (effort,),
            )
        for key, label in (("web_search_enabled", "联网搜索开关"), ("voice_input_enabled", "语音输入开关")):
            if key in body:
                if not isinstance(body[key], bool):
                    raise ApiError(400, f"{label}必须是布尔值。")
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, "1" if body[key] else "0"),
                )
    return public_settings(effective_settings(db))


# ---------------------------------------------------------------------------
# 模型服务（OpenAI 兼容接口，纯聊天）
# ---------------------------------------------------------------------------

def _upstream_detail(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("detail")
            if isinstance(message, str) and message.strip():
                return " ".join(message.split())[:300]
        if isinstance(error, str) and error.strip():
            return " ".join(error.split())[:300]
        for key in ("message", "detail"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return " ".join(value.split())[:300]
    text = re.sub(r"\s+", " ", (response.text or "")).strip()
    return text[:300]


def _friendly_http_error(status_code: int, detail: str) -> str:
    suffix = f"（{detail}）" if detail else ""
    if status_code in (401, 403):
        return "API Key 无效或没有权限，请在设置里检查。" + (f" 服务端说明：{detail}" if detail else "")
    if status_code == 404:
        return (
            "接口地址或模型名称不对（HTTP 404）。请检查 Base URL（有的服务需要带 /v1）以及模型名称。"
            + suffix
        )
    if status_code == 429:
        return "模型服务提示请求过于频繁或额度不足（HTTP 429）。" + suffix
    if status_code == 400:
        return "模型服务拒绝了这次请求（HTTP 400）。" + suffix
    if status_code == 422:
        return "模型服务无法处理这次请求（HTTP 422）。" + suffix
    if status_code >= 500:
        return f"模型服务暂时不可用（HTTP {status_code}）。" + suffix
    return f"模型服务返回了错误（HTTP {status_code}）。" + suffix


def _request_exception_message(exc: requests.RequestException, base_url: str) -> str:
    if isinstance(exc, requests.exceptions.Timeout):
        return "模型服务响应超时了，请稍后重试，或换一个更快的模型。"
    if isinstance(exc, requests.exceptions.ConnectionError):
        host = urlparse(base_url).netloc or base_url
        return f"连接不上模型服务（{host}）。请检查 Base URL 和网络后重试。"
    return f"请求模型服务失败：{exc.__class__.__name__}"


def _chat_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _needs_json_format_retry(response: requests.Response) -> bool:
    if response.status_code not in (400, 422):
        return False
    body = (response.text or "").lower()
    return any(token in body for token in ("response_format", "json_object", "json mode", "response format"))


def _extract_message_content(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return ""


def _clean_follow_ups(suggestions: Any) -> list[str]:
    follow_ups: list[str] = []
    seen: set[str] = set()
    if not isinstance(suggestions, list):
        return follow_ups
    for item in suggestions:
        question: Any = item
        if isinstance(item, dict):
            question = item.get("question") or item.get("text") or item.get("title")
        if not isinstance(question, str):
            continue
        question = question.strip()
        if not question or question in seen:
            continue
        seen.add(question)
        follow_ups.append(question)
        if len(follow_ups) >= MAX_FOLLOW_UPS:
            break
    return follow_ups


# 只有在文本确实像「回答信封」时才把它当作坏 JSON：
#   {"answer": "...", "follow_ups": [...]}
# 有些模型（尤其是思考较长的数学题）会无视 JSON 模式，直接返回 Markdown 正文；
# 有时正文还以 LaTeX 的 {\log 4} 开头，不能因为看到花括号就误判成坏 JSON。
_ENVELOPE_START = re.compile(r'\{\s*"answer"\s*:')


def parse_assistant_output(raw: str) -> tuple[str, list[str]]:
    """解析模型返回的 JSON；如果模型直接返回 Markdown，则原样作为回答显示。"""
    text = (raw or "").strip()
    if not text:
        raise ApiError(502, "模型没有返回任何内容，请重试。")
    candidates = [text]
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S | re.I)
    if fence:
        candidates.insert(0, fence.group(1).strip())

    saw_envelope = False
    decoder = json.JSONDecoder()
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, dict) and isinstance(parsed.get("answer"), str):
            answer = parsed["answer"].strip()
            if not answer:
                raise ApiError(502, "模型返回了空回答，请重试。")
            follow_ups = parsed.get("follow_ups")
            if follow_ups is None:
                follow_ups = parsed.get("suggestions", [])
            return answer, _clean_follow_ups(follow_ups)
        # 兼容模型在 JSON 前后夹带少量文字，或正文里先出现其它花括号的情况：
        # 只从明确的 {"answer": 信封起解析，避免被 LaTeX 的花括号带偏。
        for match in _ENVELOPE_START.finditer(candidate):
            saw_envelope = True
            try:
                parsed, _end = decoder.raw_decode(candidate[match.start():])
            except (ValueError, TypeError):
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("answer"), str):
                answer = parsed["answer"].strip()
                if not answer:
                    continue
                follow_ups = parsed.get("follow_ups")
                if follow_ups is None:
                    follow_ups = parsed.get("suggestions", [])
                return answer, _clean_follow_ups(follow_ups)

    if saw_envelope or text.lstrip().startswith("```json") or text.lstrip().startswith("```JSON"):
        raise ApiError(502, "模型返回的 JSON 格式不完整，请重试一次。")
    # 模型忽略了 JSON 格式要求，直接给了一段 Markdown 正文。
    # 这是完全可展示的回答，只是这次没有候选追问建议。
    return text, []


def _short_text(value: Any, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _extract_search_meta(message: dict[str, Any]) -> dict[str, Any]:
    """整理 DeepSeek 服务端联网搜索返回的搜索词、来源与引用，供界面展示。"""
    queries: list[str] = []
    sources: list[dict[str, str]] = []
    citations: list[dict[str, str]] = []
    seen_queries: set[str] = set()
    seen_sources: set[str] = set()
    seen_citations: set[str] = set()
    used = False

    def add_query(value: Any) -> None:
        if not isinstance(value, str):
            return
        query = value.strip()
        if not query or query in seen_queries or len(queries) >= 12:
            return
        seen_queries.add(query)
        queries.append(query[:1000])

    def safe_url(value: Any) -> str:
        if not isinstance(value, str):
            return ""
        url = value.strip()
        parsed = urlparse(url)
        return url if parsed.scheme in ("http", "https") and parsed.netloc else ""

    def add_source(item: Any, fallback_title: str = "") -> None:
        if not isinstance(item, dict):
            return
        url = safe_url(item.get("url"))
        if not url or url in seen_sources or len(sources) >= 12:
            return
        seen_sources.add(url)
        sources.append(
            {
                "url": url,
                "title": _short_text(item.get("title"), 300) or fallback_title or url,
                "snippet": _short_text(item.get("snippet") or item.get("summary"), 600),
                "site_name": _short_text(item.get("site_name"), 120),
                "published_at": _short_text(item.get("published_at") or item.get("page_age"), 80),
            }
        )

    raw_calls = message.get("server_tool_calls")
    if isinstance(raw_calls, list):
        for step in raw_calls:
            if not isinstance(step, dict):
                continue
            calls = step.get("calls")
            if not isinstance(calls, list):
                continue
            for call in calls:
                if not isinstance(call, dict):
                    continue
                kind = call.get("kind")
                call_type = call.get("type")
                action = call.get("action") if isinstance(call.get("action"), dict) else {}
                if call_type == "deepseek_web_search" or kind in ("search", "deep_search", "image_search", "deep_image_search"):
                    used = True
                if action.get("type") == "search" or kind in ("search", "deep_search", "image_search", "deep_image_search"):
                    action_queries = action.get("queries")
                    if isinstance(action_queries, list):
                        for query in action_queries:
                            add_query(query)
                for collection in (call.get("sources"), action.get("sources")):
                    if isinstance(collection, list):
                        for source in collection:
                            add_source(source)
                if isinstance(call.get("page"), dict):
                    add_source(call["page"])

    annotations = message.get("annotations")
    if isinstance(annotations, list):
        for annotation in annotations:
            if not isinstance(annotation, dict):
                continue
            citation = annotation.get("url_citation") if isinstance(annotation.get("url_citation"), dict) else annotation
            url = safe_url(citation.get("url"))
            if not url:
                continue
            title = _short_text(citation.get("title"), 300) or url
            used = True
            if url not in seen_citations and len(citations) < 20:
                seen_citations.add(url)
                citations.append({"url": url, "title": title})
            add_source({"url": url, "title": title})

    return {
        "requested": True,
        "used": used,
        "queries": queries,
        "sources": sources,
        "citations": citations,
    }


def request_completion(
    settings: dict[str, str], messages: list[dict[str, Any]], web_search: bool = False
) -> tuple[str, list[str], dict[str, int], dict[str, Any]]:
    if not settings.get("api_key"):
        raise ApiError(400, "尚未配置 API Key。请点击「设置」，填入 API Key 并保存后再提问。")
    url = _chat_url(settings["base_url"])
    headers = {
        "Authorization": f"Bearer {settings['api_key']}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "chat-tree/0.1",
    }
    thinking_enabled = settings.get("thinking_enabled", "1") != "0"
    reasoning_effort = (
        settings.get("reasoning_effort") if settings.get("reasoning_effort") in REASONING_EFFORTS else DEFAULT_REASONING_EFFORT
    )
    base_payload: dict[str, Any] = {
        "model": settings["model"],
        "messages": messages,
        "stream": False,
        "thinking": {"type": "enabled" if thinking_enabled else "disabled"},
    }
    if thinking_enabled:
        base_payload["reasoning_effort"] = reasoning_effort
    else:
        base_payload["temperature"] = 0.7
    if web_search:
        base_payload["tools"] = [{"type": "deepseek_web_search"}]
    max_tokens = DEFAULT_MAX_TOKENS
    json_mode = not web_search
    json_retry_done = False
    plain_tried = False
    plain_high_tried = False
    last_parse_error: ApiError | None = None
    last_finish_reason = ""

    def send(payload: dict[str, Any]) -> tuple[requests.Response, dict[str, Any]]:
        """发一次请求，并兼容少数不支持 response_format 或较大 max_tokens 的服务。

        返回实际使用的 payload，让调用方知道 response_format 是否真的带上了。
        """
        used = dict(payload)
        try:
            result = requests.post(url, headers=headers, json=used, timeout=UPSTREAM_TIMEOUT)
            if _needs_json_format_retry(result):
                used.pop("response_format", None)
                result = requests.post(url, headers=headers, json=used, timeout=UPSTREAM_TIMEOUT)
            # 个别 OpenAI 兼容服务只接受 4096 或更小的 max_tokens：缩小后再试一次。
            if (
                result.status_code in (400, 422)
                and used.get("max_tokens", 0) > 4096
                and "max_tokens" in (result.text or "").lower()
            ):
                used["max_tokens"] = 4096
                result = requests.post(url, headers=headers, json=used, timeout=UPSTREAM_TIMEOUT)
            return result, used
        except requests.RequestException as exc:
            raise ApiError(502, _request_exception_message(exc, settings["base_url"])) from exc

    for _attempt in range(5):
        payload = {**base_payload, "max_tokens": max_tokens}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        response, used_payload = send(payload)
        actual_json_mode = "response_format" in used_payload
        if json_mode and not actual_json_mode:
            # 服务不支持 response_format，刚才那次已经是普通模式了。
            json_mode = False
            plain_tried = True
        effective_max = int(used_payload.get("max_tokens", max_tokens))
        if response.status_code >= 400:
            raise ApiError(502, _friendly_http_error(response.status_code, _upstream_detail(response)))
        try:
            data = response.json()
        except ValueError as exc:
            raise ApiError(502, "模型服务返回的不是有效的 JSON，请检查 Base URL 是否指向了正确的聊天接口。") from exc
        if not isinstance(data, dict):
            raise ApiError(502, "模型服务返回了无法识别的内容。")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            detail = _upstream_detail(response)
            raise ApiError(502, "模型服务没有返回候选回答。" + (f" 服务端说明：{detail}" if detail else ""))
        choice = choices[0] if isinstance(choices[0], dict) else {}
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        content = _extract_message_content(message)
        finish_reason = str(choice.get("finish_reason") or "")
        last_finish_reason = finish_reason
        raw_usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        usage: dict[str, int] = {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = raw_usage.get(key)
            usage[key] = int(value) if isinstance(value, (int, float)) else 0

        if not content.strip():
            # 实测 DeepSeek Flash 的 JSON 模式偶尔只返回空白 content（有时配一段
            # reasoning_content，finish_reason 仍是 stop）。这不是 token 不够，
            # 而是 JSON 模式没有给出可见回答；改用普通聊天模式重试通常立刻有结果，
            # 代价只是这一次没有结构化追问建议（正文仍然正常显示）。
            if actual_json_mode and not plain_tried:
                json_mode = False
                plain_tried = True
                max_tokens = max(DEFAULT_MAX_TOKENS, effective_max)
                continue
            if (not json_mode) and finish_reason == "length" and not plain_high_tried and effective_max < RETRY_MAX_TOKENS:
                plain_high_tried = True
                max_tokens = RETRY_MAX_TOKENS
                continue
            raise ApiError(502, "模型这次没有返回可见回答（只返回了空白或思考内容），请再重试一次，或把问题问得更具体一些。")

        try:
            answer, follow_ups = parse_assistant_output(content)
        except ApiError as exc:
            last_parse_error = exc
            # 明显损坏的 JSON 信封：多半是思考较长撞上上限，先给 JSON 模式一次更大的预算。
            if actual_json_mode and not json_retry_done:
                json_retry_done = True
                json_mode = True
                max_tokens = min(max(RETRY_MAX_TOKENS, effective_max * 2), 16384)
                continue
            # JSON 模式重试后仍无法解析：退回普通模式，正文仍然可以展示。
            if actual_json_mode and not plain_tried:
                json_mode = False
                plain_tried = True
                max_tokens = DEFAULT_MAX_TOKENS
                continue
            if finish_reason == "length":
                raise ApiError(
                    502,
                    "模型的回答太长，被长度上限截断了（可能是思考过程较长）。请重试，或把问题问得更聚焦一些。",
                ) from exc
            raise
        search_meta = _extract_search_meta(message) if web_search else None
        meta = {
            "search_meta": search_meta,
            "reasoning_content": message.get("reasoning_content") if isinstance(message.get("reasoning_content"), str) else None,
            "server_tool_calls": message.get("server_tool_calls") if isinstance(message.get("server_tool_calls"), list) else None,
        }
        return answer, follow_ups, usage, meta
    if last_parse_error is not None:
        if last_finish_reason == "length":
            raise ApiError(502, "模型的回答太长，被长度上限截断了（可能是思考过程较长）。请重试，或把问题问得更聚焦一些。")
        raise last_parse_error
    raise ApiError(502, "模型服务没有返回可用回答，请重试。")


def test_connection(settings: dict[str, str]) -> dict[str, Any]:
    if not settings.get("api_key"):
        raise ApiError(400, "请先填写 API Key。")
    url = settings["base_url"].rstrip("/") + "/models"
    headers = {"Authorization": f"Bearer {settings['api_key']}", "Accept": "application/json", "User-Agent": "chat-tree/0.1"}
    try:
        response = requests.get(url, headers=headers, timeout=(8, 20))
    except requests.RequestException as exc:
        raise ApiError(502, _request_exception_message(exc, settings["base_url"])) from exc
    if response.status_code >= 400:
        raise ApiError(502, _friendly_http_error(response.status_code, _upstream_detail(response)))
    names: list[str] = []
    try:
        data = response.json()
        raw = data.get("data") if isinstance(data, dict) else None
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    names.append(item["id"])
    except ValueError:
        pass
    names = sorted(set(names))[:40]
    message = "连接成功。"
    if names:
        message += f" 发现 {len(names)} 个模型，可用于模型名称一栏。"
    else:
        message += " 服务没有返回模型列表，可以直接发送一条消息测试聊天。"
    return {"ok": True, "message": message, "models": names}


def _asr_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    if base.endswith("/v1"):
        return base + "/tools/asr"
    return base + "/v1/tools/asr"


def transcribe_audio(db: Database, audio: bytes, content_type: str = "") -> dict[str, Any]:
    """把浏览器录制的音频转发给 DeepSeek 官方 ASR 接口并返回转写文本。"""
    settings = effective_settings(db)
    if settings.get("voice_input_enabled", "1") != "1":
        raise ApiError(400, "语音输入已在设置中关闭。")
    if not settings.get("api_key"):
        raise ApiError(400, "尚未配置 API Key。请点击「设置」，填入 API Key 并保存后再使用语音输入。")
    if not audio:
        raise ApiError(400, "没有收到语音数据。")
    if len(audio) > MAX_AUDIO_BYTES:
        raise ApiError(413, "语音文件不能超过 8 MiB。")
    is_wav = len(audio) >= 12 and audio[:4] == b"RIFF" and audio[8:12] == b"WAVE"
    is_ogg = audio[:4] == b"OggS"
    if not (is_wav or is_ogg):
        raise ApiError(400, "只支持 16 位 PCM WAV 或 Ogg Opus 音频。")
    filename = "speech.wav" if is_wav else "speech.ogg"
    mime = "audio/wav" if is_wav else "audio/ogg"
    url = _asr_url(settings["base_url"])
    headers = {
        "Authorization": f"Bearer {settings['api_key']}",
        "Accept": "application/json",
        "User-Agent": "chat-tree/0.1",
    }
    try:
        response = requests.post(
            url, headers=headers, files={"file": (filename, audio, mime)}, timeout=UPSTREAM_TIMEOUT
        )
    except requests.RequestException as exc:
        raise ApiError(502, _request_exception_message(exc, settings["base_url"])) from exc
    if response.status_code >= 400:
        detail = _upstream_detail(response)
        if response.status_code == 400:
            message = "语音识别服务无法处理这段音频（HTTP 400）。"
        elif response.status_code in (408, 504):
            message = "语音识别超时了，请缩短录音后重试。"
        elif response.status_code == 413:
            message = "语音文件不能超过 8 MiB。"
        elif response.status_code == 429:
            message = "语音识别请求过于频繁，请稍后重试。"
        elif response.status_code == 503:
            message = "语音识别服务暂时繁忙，请稍后重试。"
        else:
            message = _friendly_http_error(response.status_code, detail)
        raise ApiError(502, message + (f" 服务端说明：{detail}" if detail and response.status_code == 400 else ""))
    try:
        data = response.json()
    except ValueError as exc:
        raise ApiError(502, "语音识别服务返回的不是有效的 JSON。") from exc
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        raise ApiError(502, "语音识别服务没有返回转写文本。")
    duration = data.get("duration_ms")
    return {
        "ok": True,
        "text": data["text"].strip(),
        "duration_ms": int(duration) if isinstance(duration, (int, float)) else 0,
        "request_id": str(data.get("request_id") or ""),
    }


# ---------------------------------------------------------------------------
# 消息树
# ---------------------------------------------------------------------------

def _read_path(conn: sqlite3.Connection, target_id: str) -> list[dict[str, Any]]:
    rows: list[sqlite3.Row] = []
    cursor: str | None = target_id
    seen: set[str] = set()
    while cursor:
        if cursor in seen:
            raise ApiError(500, "对话记录出现了循环，无法读取路径。")
        seen.add(cursor)
        row = conn.execute(
            "SELECT id, tree_id, parent_id, role, content, title, follow_ups, created_at, model, "
            "prompt_tokens, completion_tokens, total_tokens, search_meta, reasoning_content, server_tool_calls "
            "FROM nodes WHERE id = ?",
            (cursor,),
        ).fetchone()
        if row is None:
            raise ApiError(404, "找不到这个对话节点，它可能已经被删除。")
        rows.append(row)
        cursor = row["parent_id"]
    rows.reverse()
    if len({row["tree_id"] for row in rows}) > 1:
        raise ApiError(500, "对话记录跨越了多棵树，无法读取路径。")
    return [_node_from_row(row) for row in rows]


def _node_from_row(row: sqlite3.Row) -> dict[str, Any]:
    node = dict(row)
    try:
        value = json.loads(node.get("follow_ups") or "[]")
    except (ValueError, TypeError):
        value = []
    node["follow_ups"] = [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
    raw_search = node.get("search_meta")
    if isinstance(raw_search, str) and raw_search.strip():
        try:
            parsed_search = json.loads(raw_search)
        except (ValueError, TypeError):
            parsed_search = None
        node["search_meta"] = parsed_search if isinstance(parsed_search, dict) else None
    else:
        node["search_meta"] = None
    return node


def list_trees(db: Database) -> list[dict[str, Any]]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT t.id, t.title, t.created_at, t.updated_at, "
            "(SELECT COUNT(*) FROM nodes n WHERE n.tree_id = t.id AND n.role = 'user') AS question_count "
            "FROM trees t ORDER BY t.updated_at DESC, t.rowid DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_tree(db: Database, tree_id: str) -> dict[str, Any] | None:
    with db.session() as conn:
        tree = conn.execute("SELECT id, title, created_at, updated_at FROM trees WHERE id = ?", (tree_id,)).fetchone()
        if tree is None:
            return None
        rows = conn.execute(
            "SELECT id, tree_id, parent_id, role, content, title, follow_ups, created_at, model, "
            "prompt_tokens, completion_tokens, total_tokens, search_meta FROM nodes WHERE tree_id = ? "
            "ORDER BY created_at ASC, rowid ASC",
            (tree_id,),
        ).fetchall()
        checkpoint_rows = conn.execute(
            "SELECT id, tree_id, anchor_node_id, summary, summarized_turns, kept_recent, "
            "created_at_turn, model, prompt_tokens, completion_tokens, total_tokens, created_at "
            "FROM context_checkpoints WHERE tree_id = ? ORDER BY created_at ASC, rowid ASC",
            (tree_id,),
        ).fetchall()
    nodes = [_node_from_row(row) for row in rows]
    return {
        "id": tree["id"],
        "title": tree["title"],
        "created_at": tree["created_at"],
        "updated_at": tree["updated_at"],
        "question_count": sum(1 for node in nodes if node["role"] == "user"),
        "nodes": nodes,
        "checkpoints": [dict(row) for row in checkpoint_rows],
    }


def delete_tree(db: Database, tree_id: str) -> None:
    with db.session() as conn:
        cursor = conn.execute("DELETE FROM trees WHERE id = ?", (tree_id,))
        if cursor.rowcount == 0:
            raise ApiError(404, "找不到这棵对话树，它可能已经被删除。")


MAX_NODE_TITLE_CHARS = 60


def _user_node_for_edit(conn: sqlite3.Connection, node_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT id, tree_id, parent_id, role, content, title FROM nodes WHERE id = ?", (node_id,)
    ).fetchone()
    if row is None:
        raise ApiError(404, "找不到这个话题节点，它可能已经被删除了。")
    if row["role"] != "user":
        raise ApiError(400, "只能重命名或删除问题节点（分支地图里显示的那些节点）。")
    return row


def rename_node(db: Database, node_id: str, title: Any) -> dict[str, Any]:
    """重命名分支地图里的一个节点；只改显示名称，不改原问题和模型上下文。

    title 为空字符串或纯空白时恢复默认名称（问题正文的摘要）。
    """
    if not isinstance(title, str):
        raise ApiError(400, "名称必须是文本；留空可以恢复默认名称。")
    cleaned = " ".join(title.split())
    if len(cleaned) > MAX_NODE_TITLE_CHARS:
        raise ApiError(400, f"名称太长了，请控制在 {MAX_NODE_TITLE_CHARS} 个字符以内。")
    with db.session() as conn:
        row = _user_node_for_edit(conn, node_id)
        tree_id = row["tree_id"]
        if cleaned:
            conn.execute("UPDATE nodes SET title = ? WHERE id = ?", (cleaned, node_id))
            if row["parent_id"] is None:  # 根问题的名称同时作为这棵对话树的名称
                conn.execute("UPDATE trees SET title = ? WHERE id = ?", (cleaned, tree_id))
        else:
            conn.execute("UPDATE nodes SET title = NULL WHERE id = ?", (node_id,))
            if row["parent_id"] is None:
                conn.execute("UPDATE trees SET title = ? WHERE id = ?", (clean_title(row["content"]), tree_id))
    tree = get_tree(db, tree_id)
    if tree is None:
        raise ApiError(404, "这棵对话树不存在了。")
    node = next((item for item in tree["nodes"] if item["id"] == node_id), None)
    return {"ok": True, "node": node, "tree": tree}


def delete_node_subtree(db: Database, node_id: str) -> dict[str, Any]:
    """删除分支地图里的一个节点，以及它下面的全部子分支；其它分支不受影响。"""
    now = now_iso()
    with db.session() as conn:
        row = _user_node_for_edit(conn, node_id)
        if row["parent_id"] is None:
            raise ApiError(400, "根问题是整棵树的起点，请使用「删除对话树」来删除整棵树。")
        tree_id = row["tree_id"]
        rows = conn.execute(
            "WITH RECURSIVE subtree(id) AS ("
            "  SELECT id FROM nodes WHERE id = ? "
            "  UNION ALL "
            "  SELECT n.id FROM nodes n JOIN subtree s ON n.parent_id = s.id"
            ") SELECT n.id, n.role FROM nodes n JOIN subtree s ON n.id = s.id",
            (node_id,),
        ).fetchall()
        if not rows:
            raise ApiError(404, "找不到要删除的节点。")
        deleted_count = len(rows)
        deleted_questions = sum(1 for item in rows if item["role"] == "user")
        # parent_id 外键带 ON DELETE CASCADE：删掉这个 user 节点会连同它的
        # assistant 回答、以及下面所有层的问答一起删除。
        conn.execute("DELETE FROM nodes WHERE id = ?", (node_id,))
        conn.execute("UPDATE trees SET updated_at = ? WHERE id = ?", (now, tree_id))
    tree = get_tree(db, tree_id)
    if tree is None:
        raise ApiError(404, "这棵对话树不存在了。")
    return {
        "ok": True,
        "deleted_count": deleted_count,
        "deleted_questions": deleted_questions,
        "tree": tree,
    }


def _path_turns(path: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """把一条从根到某条回答的路径切成 (用户问题, 助手回答) 轮次。"""
    turns: list[tuple[dict[str, Any], dict[str, Any]]] = []
    index = 0
    while index + 1 < len(path):
        user = path[index]
        assistant = path[index + 1]
        if user["role"] == "user" and assistant["role"] == "assistant":
            turns.append((user, assistant))
            index += 2
        else:
            index += 1
    return turns


def _assistant_target(conn: sqlite3.Connection, node_id: Any) -> sqlite3.Row:
    if not isinstance(node_id, str) or not node_id.strip():
        raise ApiError(400, "缺少要操作的分支节点。")
    row = conn.execute(
        "SELECT id, tree_id, parent_id, role, prompt_tokens FROM nodes WHERE id = ?", (node_id,)
    ).fetchone()
    if row is None:
        raise ApiError(404, "找不到这条回答，它可能已经被删除。")
    if row["role"] != "assistant":
        raise ApiError(400, "只能针对一条助手回答操作它之前的上下文。")
    return row


def _active_checkpoint_for_path(
    conn: sqlite3.Connection, tree_id: str, path: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """路径上最深的检查点：它覆盖的较早对话最多，之后保留的原文最少。"""
    if not path:
        return None
    positions = {node["id"]: index for index, node in enumerate(path)}
    rows = conn.execute(
        "SELECT id, tree_id, anchor_node_id, summary, summarized_turns, kept_recent, "
        "created_at_turn, model, prompt_tokens, completion_tokens, total_tokens, created_at "
        "FROM context_checkpoints WHERE tree_id = ?",
        (tree_id,),
    ).fetchall()
    best: dict[str, Any] | None = None
    best_position = -1
    for row in rows:
        position = positions.get(row["anchor_node_id"])
        if position is not None and position > best_position:
            best = dict(row)
            best_position = position
    return best


def _format_messages_for_summary(messages: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for node in messages:
        label = "用户" if node["role"] == "user" else "助手"
        blocks.append(f"【{label}】\n{node['content']}")
    return "\n\n".join(blocks)


def _build_context_messages(
    path: list[dict[str, Any]], checkpoint: dict[str, Any] | None, new_message: str, web_search: bool = False
) -> list[dict[str, Any]]:
    """系统提示 + 摘要检查点 + 检查点之后的原文 + 新问题。"""
    system_content = WEB_SEARCH_SYSTEM_PROMPT if web_search else SYSTEM_PROMPT
    recent = path
    if checkpoint:
        anchor_position = next(
            (index for index, node in enumerate(path) if node["id"] == checkpoint["anchor_node_id"]), None
        )
        if anchor_position is not None:
            system_content = (
                system_content
                + "\n\n---\n\n"
                + SUMMARY_CONTEXT_PREAMBLE
                + "\n\n"
                + checkpoint["summary"]
            )
            recent = path[anchor_position + 1 :]
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_content}]
    for node in recent:
        if node["role"] == "assistant":
            message: dict[str, Any] = {"role": "assistant", "content": node["content"]}
            if web_search:
                # 携带 tools 时，DeepSeek 要求历史 assistant 消息回传 reasoning_content；
                # 旧消息没有记录时用空字符串占位，避免请求被 400 拒绝。
                message["reasoning_content"] = (
                    node.get("reasoning_content") if isinstance(node.get("reasoning_content"), str) else ""
                )
                raw_calls = node.get("server_tool_calls")
                if isinstance(raw_calls, str) and raw_calls.strip():
                    try:
                        parsed_calls = json.loads(raw_calls)
                    except (ValueError, TypeError):
                        parsed_calls = None
                    if isinstance(parsed_calls, list) and parsed_calls:
                        message["server_tool_calls"] = parsed_calls
            messages.append(message)
        else:
            messages.append({"role": "user", "content": node["content"]})
    messages.append({"role": "user", "content": new_message})
    return messages


def create_checkpoint(
    db: Database,
    tree_id: str,
    anchor_node_id: str,
    keep_recent: int,
    settings: dict[str, str],
    created_at_turn: int | None = None,
) -> dict[str, Any]:
    """调用一次模型生成摘要，并在 anchor_node_id（一条助手回答）保存检查点。

    不修改任何原始消息。若路径上已有更早的检查点，会把旧摘要与之后新增的
    原文合并成新摘要，避免反复压缩时再次处理整条很长的前缀。
    """
    with db.session() as conn:
        anchor = conn.execute(
            "SELECT id, tree_id, role FROM nodes WHERE id = ?", (anchor_node_id,)
        ).fetchone()
        if anchor is None:
            raise ApiError(404, "找不到检查点所在的回答，它可能已经被删除。")
        if anchor["role"] != "assistant":
            raise ApiError(400, "摘要检查点只能锚定在助手回答上。")
        if anchor["tree_id"] != tree_id:
            raise ApiError(400, "检查点与对话树不匹配。")
        path = _read_path(conn, anchor_node_id)
        turns = _path_turns(path)
        if not turns or path[-1]["id"] != anchor_node_id:
            raise ApiError(400, "这条分支还没有可以压缩的问答。")
        summarized_turns = len(turns)
        prior = _active_checkpoint_for_path(conn, tree_id, path[:-1])

    if prior:
        prior_position = next(
            (index for index, node in enumerate(path) if node["id"] == prior["anchor_node_id"]), None
        )
        if prior_position is None:
            prior = None
    if prior:
        new_messages = path[prior_position + 1 :]
        source = (
            "已有摘要（覆盖更早的对话）：\n"
            + prior["summary"]
            + "\n\n此后新增的对话：\n"
            + _format_messages_for_summary(new_messages)
        )
    else:
        source = _format_messages_for_summary(path)

    summary_messages = [
        {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
        {"role": "user", "content": source},
    ]
    summary, _follow_ups, usage, _meta = request_completion(settings, summary_messages)
    summary = summary.strip()
    if not summary:
        raise ApiError(502, "模型没有返回摘要内容，请重试。")

    now = now_iso()
    total_turns = int(created_at_turn) if created_at_turn is not None else summarized_turns + keep_recent
    checkpoint_id = uuid.uuid4().hex
    with db.session() as conn:
        still_there = conn.execute(
            "SELECT 1 FROM nodes WHERE id = ? AND tree_id = ?", (anchor_node_id, tree_id)
        ).fetchone()
        if still_there is None:
            raise ApiError(409, "对话在压缩期间被修改或删除，请重试。")
        existing = conn.execute(
            "SELECT id FROM context_checkpoints WHERE tree_id = ? AND anchor_node_id = ?",
            (tree_id, anchor_node_id),
        ).fetchone()
        if existing:
            checkpoint_id = existing["id"]
            conn.execute(
                "UPDATE context_checkpoints SET summary = ?, summarized_turns = ?, kept_recent = ?, "
                "created_at_turn = ?, model = ?, prompt_tokens = ?, completion_tokens = ?, total_tokens = ?, "
                "created_at = ? WHERE id = ?",
                (
                    summary,
                    summarized_turns,
                    keep_recent,
                    total_turns,
                    settings["model"],
                    usage.get("prompt_tokens", 0),
                    usage.get("completion_tokens", 0),
                    usage.get("total_tokens", 0),
                    now,
                    checkpoint_id,
                ),
            )
        else:
            conn.execute(
                "INSERT INTO context_checkpoints(id, tree_id, anchor_node_id, summary, summarized_turns, "
                "kept_recent, created_at_turn, model, prompt_tokens, completion_tokens, total_tokens, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    checkpoint_id,
                    tree_id,
                    anchor_node_id,
                    summary,
                    summarized_turns,
                    keep_recent,
                    total_turns,
                    settings["model"],
                    usage.get("prompt_tokens", 0),
                    usage.get("completion_tokens", 0),
                    usage.get("total_tokens", 0),
                    now,
                ),
            )
        conn.execute("UPDATE trees SET updated_at = ? WHERE id = ?", (now, tree_id))
        row = conn.execute(
            "SELECT id, tree_id, anchor_node_id, summary, summarized_turns, kept_recent, "
            "created_at_turn, model, prompt_tokens, completion_tokens, total_tokens, created_at "
            "FROM context_checkpoints WHERE id = ?",
            (checkpoint_id,),
        ).fetchone()
    return dict(row)


def compress_context(db: Database, parent_id: Any, keep_recent: Any = None) -> dict[str, Any]:
    """手动压缩当前分支较早的问答；保留最近 keep_recent 轮原文。"""
    settings = effective_settings(db)
    if keep_recent is None:
        keep = int(settings["compress_keep_recent"])
    else:
        keep = _parse_bounded_int(keep_recent, "保留最近几轮原文", MIN_KEEP_RECENT_TURNS, MAX_KEEP_RECENT_TURNS)
    with db.session() as conn:
        parent = _assistant_target(conn, parent_id)
        tree_id = parent["tree_id"]
        path = _read_path(conn, parent_id)
        turns = _path_turns(path)
    if not turns:
        raise ApiError(400, "这条分支还没有可以压缩的问答。")
    if len(turns) <= keep:
        raise ApiError(
            400,
            f"这条分支目前有 {len(turns)} 轮问答；要保留最近 {keep} 轮原文，"
            f"至少需要 {keep + 1} 轮才能压缩更早的内容。",
        )
    anchor_index = len(turns) - keep - 1
    anchor_id = turns[anchor_index][1]["id"]
    checkpoint = create_checkpoint(
        db, tree_id, anchor_id, keep, settings, created_at_turn=len(turns)
    )
    tree = get_tree(db, tree_id)
    if tree is None:
        raise ApiError(404, "这棵对话树不存在了。")
    return {"ok": True, "tree": tree, "checkpoint": checkpoint}


def restore_context(db: Database, parent_id: Any) -> dict[str, Any]:
    """移除当前分支路径上的所有摘要检查点，让之后发送重新使用完整原文。"""
    with db.session() as conn:
        parent = _assistant_target(conn, parent_id)
        tree_id = parent["tree_id"]
        path = _read_path(conn, parent_id)
        node_ids = [node["id"] for node in path]
        removed = 0
        if node_ids:
            placeholders = ",".join("?" for _ in node_ids)
            cursor = conn.execute(
                f"DELETE FROM context_checkpoints WHERE tree_id = ? AND anchor_node_id IN ({placeholders})",
                (tree_id, *node_ids),
            )
            removed = cursor.rowcount if cursor.rowcount is not None else 0
        if removed:
            conn.execute("UPDATE trees SET updated_at = ? WHERE id = ?", (now_iso(), tree_id))
    tree = get_tree(db, tree_id)
    if tree is None:
        raise ApiError(404, "这棵对话树不存在了。")
    return {"ok": True, "removed": removed, "tree": tree}


def auto_compress_before_turn(
    db: Database, tree_id: str, parent_id: str, settings: dict[str, str]
) -> bool:
    """自动模式：上一轮 prompt_tokens 达到阈值时，在发送前压缩较早的部分。"""
    with db.session() as conn:
        parent = _assistant_target(conn, parent_id)
        if parent["tree_id"] != tree_id:
            return False
        path = _read_path(conn, parent_id)
        turns = _path_turns(path)
        total_turns = len(turns)
        keep = int(settings["compress_keep_recent"])
        threshold = int(settings["compress_threshold"])
        parent_tokens = int(parent["prompt_tokens"] or 0)
        if parent_tokens < threshold or total_turns <= keep:
            return False
        anchor_index = total_turns - keep - 1
        anchor_id = turns[anchor_index][1]["id"]
        active = _active_checkpoint_for_path(conn, tree_id, path)
        if active:
            positions = {node["id"]: index for index, node in enumerate(path)}
            active_position = positions.get(active["anchor_node_id"], -1)
            anchor_position = positions.get(anchor_id, -1)
            if active_position >= anchor_position:
                return False
            created_turn = int(active.get("created_at_turn") or 0)
            # 至少间隔 keep 轮再自动压一次，避免阈值持续超标时每轮都多调用一次模型。
            if total_turns - created_turn < max(1, keep):
                return False
    create_checkpoint(db, tree_id, anchor_id, keep, settings, created_at_turn=total_turns)
    return True


def create_turn(db: Database, parent_id: str | None, message: str, web_search: bool = False) -> dict[str, Any]:
    """调用一次模型，并保存「用户问题 + 助手回答」两个节点。"""
    if not isinstance(web_search, bool):
        raise ApiError(400, "联网搜索开关必须是布尔值。")
    if not isinstance(message, str):
        raise ApiError(400, "问题必须是文本。")
    message = message.strip()
    if not message:
        raise ApiError(400, "先写下一个问题再发送吧。")
    if len(message) > MAX_MESSAGE_CHARS:
        raise ApiError(400, f"这条消息太长了，请控制在 {MAX_MESSAGE_CHARS} 个字符以内。")
    if parent_id is not None and not isinstance(parent_id, str):
        raise ApiError(400, "父节点格式不正确。")
    if parent_id == "":
        parent_id = None

    with db.session() as conn:
        if parent_id:
            parent = conn.execute(
                "SELECT id, tree_id, role FROM nodes WHERE id = ?", (parent_id,)
            ).fetchone()
            if parent is None:
                raise ApiError(404, "你正在回复的那个节点不存在了，请刷新页面后重试。")
            if parent["role"] != "assistant":
                raise ApiError(400, "只能从一条助手回答后面继续提问。")
            tree_id: str | None = parent["tree_id"]
        else:
            tree_id = None

    settings = effective_settings(db)
    if web_search and settings.get("web_search_enabled", "1") != "1":
        raise ApiError(400, "联网搜索已在设置中关闭，请先在设置里开启。")
    if web_search and settings.get("model") != "deepseek-flash":
        raise ApiError(400, "DeepSeek 联网搜索目前只支持 deepseek-flash 模型，请先在设置里切换模型或关闭联网搜索。")
    auto_compressed = False
    auto_compress_error: str | None = None
    if parent_id and tree_id and settings.get("auto_compress") == "1":
        try:
            auto_compressed = auto_compress_before_turn(db, tree_id, parent_id, settings)
        except ApiError as exc:
            # 自动压缩失败时退回原文继续回答；手动压缩则会把错误直接显示给用户。
            auto_compress_error = exc.message
            sys.stderr.write(
                f"[{datetime.now().strftime('%H:%M:%S')}] 自动压缩失败，退回原文：{exc.message[:300]}\n"
            )
    with db.session() as conn:
        path = _read_path(conn, parent_id) if parent_id else []
        active_checkpoint = _active_checkpoint_for_path(conn, tree_id, path) if tree_id else None
    llm_messages = _build_context_messages(path, active_checkpoint, message, web_search=web_search)

    user_time = now_iso()
    answer, follow_ups, usage, meta = request_completion(settings, llm_messages, web_search=web_search)
    search_meta = meta.get("search_meta") if web_search else None
    reasoning_content = meta.get("reasoning_content")
    server_tool_calls = meta.get("server_tool_calls")
    assistant_time = now_iso()
    user_id = uuid.uuid4().hex
    assistant_id = uuid.uuid4().hex

    with db.session() as conn:
        if tree_id is None:
            tree_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO trees(id, title, created_at, updated_at) VALUES(?, ?, ?, ?)",
                (tree_id, clean_title(message), user_time, assistant_time),
            )
        else:
            exists = conn.execute("SELECT 1 FROM trees WHERE id = ?", (tree_id,)).fetchone()
            if exists is None:
                raise ApiError(409, "这棵对话树在生成期间被删除了，请重新提问。")
        parent_for_insert = parent_id
        conn.execute(
            "INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at) "
            "VALUES(?, ?, ?, 'user', ?, '[]', ?)",
            (user_id, tree_id, parent_for_insert, message, user_time),
        )
        conn.execute(
            "INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at, model, "
            "prompt_tokens, completion_tokens, total_tokens, search_meta, reasoning_content, server_tool_calls) "
            "VALUES(?, ?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                assistant_id,
                tree_id,
                user_id,
                answer,
                json.dumps(follow_ups, ensure_ascii=False),
                assistant_time,
                settings["model"],
                usage.get("prompt_tokens", 0),
                usage.get("completion_tokens", 0),
                usage.get("total_tokens", 0),
                json.dumps(search_meta, ensure_ascii=False) if search_meta else None,
                reasoning_content if isinstance(reasoning_content, str) else None,
                json.dumps(server_tool_calls, ensure_ascii=False) if server_tool_calls else None,
            ),
        )
        conn.execute("UPDATE trees SET updated_at = ? WHERE id = ?", (assistant_time, tree_id))

    tree = get_tree(db, tree_id)
    if tree is None:
        raise ApiError(500, "保存对话后无法读回，请刷新页面。")
    return {
        "tree": tree,
        "user_id": user_id,
        "assistant_id": assistant_id,
        "auto_compressed": auto_compressed,
        "auto_compress_error": auto_compress_error,
        "web_search_meta": search_meta,
    }


# ---------------------------------------------------------------------------
# HTTP 服务
# ---------------------------------------------------------------------------

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
}


class ChatTreeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, server_address: tuple[str, int], db_path: Path | str):
        self.db = Database(db_path)
        super().__init__(server_address, Handler)
        self.base_url = f"http://{self.server_address[0]}:{self.server_address[1]}"


class Handler(BaseHTTPRequestHandler):
    server_version = "ChatTree/0.1"
    protocol_version = "HTTP/1.1"
    server: ChatTreeServer

    # -- 基础响应 ----------------------------------------------------------

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'",
        )
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt: str, *args: Any) -> None:
        # 默认访问日志太吵，而且我们不希望把任何敏感信息写进日志。
        if self.path.startswith("/api/") and not self.path.startswith("/api/health"):
            message = fmt % args
            sys.stderr.write(f"[{datetime.now().strftime('%H:%M:%S')}] {self.command} {urlparse(self.path).path} — {message}\n")

    def _send_bytes(self, status: int, data: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, data, "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "请求体长度不正确。")
        if length <= 0:
            raise ApiError(400, "请求体为空。")
        if length > MAX_REQUEST_BYTES:
            raise ApiError(413, "请求体过大。")
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "请求体不是有效的 JSON。")
        if not isinstance(value, dict):
            raise ApiError(400, "请求体必须是一个 JSON 对象。")
        return value

    def _static_file(self, relative: str) -> None:
        safe_root = STATIC_DIR.resolve()
        try:
            target = (safe_root / relative).resolve()
        except (OSError, ValueError):
            self._error(400, "文件路径不正确。")
            return
        if target != safe_root and safe_root not in target.parents:
            self._error(403, "不能访问静态目录以外的文件。")
            return
        if not target.is_file():
            self._error(404, "找不到这个文件。")
            return
        content_type = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        try:
            data = target.read_bytes()
        except OSError:
            self._error(500, "读取文件失败。")
            return
        self._send_bytes(200, data, content_type)

    # -- 路由 --------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        try:
            route = urlparse(self.path).path
            if route == "/api/health":
                self._json(
                    200,
                    {
                        "ok": True,
                        "name": "chat-tree",
                        "tools": "deepseek_web_search (optional)",
                        "web_search": "deepseek",
                        "voice_input": "deepseek_asr",
                    },
                )
                return
            if route == "/api/settings":
                self._json(200, public_settings(effective_settings(self.server.db)))
                return
            if route == "/api/trees":
                self._json(200, {"trees": list_trees(self.server.db)})
                return
            match = re.fullmatch(r"/api/trees/([^/]+)", route)
            if match:
                tree = get_tree(self.server.db, unquote(match.group(1)))
                if tree is None:
                    self._error(404, "找不到这棵对话树，它可能已经被删除。")
                else:
                    self._json(200, {"tree": tree})
                return
            if route.startswith("/api/"):
                self._error(404, "没有这个接口。")
                return
            if route == "/":
                self._static_file("index.html")
                return
            if route.startswith("/static/"):
                self._static_file(unquote(route[len("/static/"):]))
                return
            if route == "/favicon.ico":
                self._static_file("favicon.svg")
                return
            self._error(404, "找不到这个页面。")
        except ApiError as exc:
            self._error(exc.status, exc.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._error(500, "服务器内部出错了，请查看终端日志。")

    def do_POST(self) -> None:  # noqa: N802
        try:
            route = urlparse(self.path).path
            if route == "/api/chat":
                body = self._read_json()
                result = create_turn(
                    self.server.db, body.get("parent_id"), body.get("message"), body.get("web_search", False)
                )
                self._json(200, result)
                return
            if route == "/api/voice/transcribe":
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    raise ApiError(400, "请求体长度不正确。")
                if length <= 0:
                    raise ApiError(400, "没有收到语音数据。")
                if length > MAX_AUDIO_BYTES:
                    raise ApiError(413, "语音文件不能超过 8 MiB。")
                audio = self.rfile.read(length)
                self._json(200, transcribe_audio(self.server.db, audio, self.headers.get("Content-Type", "")))
                return
            if route == "/api/context/compress":
                body = self._read_json()
                result = compress_context(self.server.db, body.get("parent_id"), body.get("keep_recent"))
                self._json(200, result)
                return
            if route == "/api/context/restore":
                body = self._read_json()
                result = restore_context(self.server.db, body.get("parent_id"))
                self._json(200, result)
                return
            if route == "/api/settings/test":
                body = self._read_json()
                current = effective_settings(self.server.db)
                candidate = dict(current)
                if isinstance(body.get("base_url"), str) and body["base_url"].strip():
                    candidate["base_url"] = normalize_base_url(body["base_url"])
                if isinstance(body.get("model"), str) and body["model"].strip():
                    candidate["model"] = body["model"].strip()
                if isinstance(body.get("api_key"), str) and body["api_key"].strip():
                    candidate["api_key"] = body["api_key"].strip()
                self._json(200, test_connection(candidate))
                return
            self._error(404, "没有这个接口。")
        except ApiError as exc:
            if urlparse(self.path).path == "/api/chat":
                sys.stderr.write(
                    f"[{datetime.now().strftime('%H:%M:%S')}] /api/chat 失败 {exc.status}: {exc.message[:400]}\n"
                )
            self._error(exc.status, exc.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._error(500, "服务器内部出错了，请查看终端日志。")

    def do_PUT(self) -> None:  # noqa: N802
        try:
            route = urlparse(self.path).path
            if route == "/api/settings":
                body = self._read_json()
                self._json(200, update_settings(self.server.db, body))
                return
            self._error(404, "没有这个接口。")
        except ApiError as exc:
            self._error(exc.status, exc.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._error(500, "服务器内部出错了，请查看终端日志。")

    def do_PATCH(self) -> None:  # noqa: N802
        try:
            route = urlparse(self.path).path
            match = re.fullmatch(r"/api/nodes/([^/]+)", route)
            if match:
                body = self._read_json()
                if "title" not in body:
                    raise ApiError(400, "缺少 title 字段。")
                result = rename_node(self.server.db, unquote(match.group(1)), body.get("title"))
                self._json(200, result)
                return
            self._error(404, "没有这个接口。")
        except ApiError as exc:
            self._error(exc.status, exc.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._error(500, "服务器内部出错了，请查看终端日志。")

    def do_DELETE(self) -> None:  # noqa: N802
        try:
            route = urlparse(self.path).path
            match = re.fullmatch(r"/api/trees/([^/]+)", route)
            if match:
                delete_tree(self.server.db, unquote(match.group(1)))
                self._json(200, {"ok": True})
                return
            match = re.fullmatch(r"/api/nodes/([^/]+)", route)
            if match:
                result = delete_node_subtree(self.server.db, unquote(match.group(1)))
                self._json(200, result)
                return
            self._error(404, "没有这个接口。")
        except ApiError as exc:
            self._error(exc.status, exc.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._error(500, "服务器内部出错了，请查看终端日志。")


def create_server(host: str, port: int, db_path: Path | str) -> ChatTreeServer:
    return ChatTreeServer((host, port), db_path)


def browser_url_for(host: str, port: int) -> str:
    """Return a loopback URL that can be opened in the local default browser."""
    host = host.strip()
    if host in ("", "0.0.0.0"):
        host = "127.0.0.1"
    elif host == "::":
        host = "::1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}/"


def open_browser_when_ready(url: str, timeout: float = 15.0, open_url: Any = None) -> bool:
    """Wait until the local health endpoint answers, then open the browser once."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    health_url = url.rstrip("/") + "/api/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with opener.open(health_url, timeout=0.5) as response:
                if response.status == 200:
                    break
        except (OSError, ValueError):
            time.sleep(0.1)
    else:
        print(f"未能确认本地服务已就绪，请手动打开浏览器访问：{url}", file=sys.stderr)
        return False
    browser_open = open_url or webbrowser.open
    try:
        opened = bool(browser_open(url))
    except Exception:
        opened = False
    if not opened:
        print(f"未能自动打开浏览器，请手动访问：{url}", file=sys.stderr)
    return opened


def main() -> None:
    parser = argparse.ArgumentParser(description="问枝 — 会分叉的纯聊天树")
    parser.add_argument("--host", default=os.environ.get("CHAT_TREE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("CHAT_TREE_PORT", "8765")))
    parser.add_argument("--db", default=os.environ.get("CHAT_TREE_DB", str(DEFAULT_DB_PATH)))
    parser.add_argument("--open-browser", action="store_true", help="服务就绪后自动用默认浏览器打开页面")
    args = parser.parse_args()
    try:
        server = create_server(args.host, args.port, args.db)
    except OSError as exc:
        print(f"启动失败：无法监听 {args.host}:{args.port}（{exc}）。可以换一个端口：--port 8766", file=sys.stderr)
        raise SystemExit(1)
    browser_url = browser_url_for(args.host, server.server_address[1])
    print("┌──────────────────────────────────────────────")
    print("│  问枝 · 会分叉的纯聊天树")
    print(f"│  打开地址：{browser_url}")
    if args.open_browser:
        print("│  浏览器将自动打开")
    print(f"│  本地数据：{Path(args.db).resolve()}")
    print("│  按 Ctrl+C 停止服务")
    print("└──────────────────────────────────────────────")
    sys.stdout.flush()
    if args.open_browser:
        threading.Thread(target=open_browser_when_ready, args=(browser_url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
