"""A tiny OpenAI-compatible mock provider for local tests (never calls a real model)."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class MockState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self.force_plain_text = False
        self.return_malformed = False
        self.fail_next = False
        self.empty_content_in_json_mode = False
        self.empty_content_always = False
        self.valid_key = "test-key"
        self.summary_text = "### 检查点摘要\n\n- 已保留用户目标、约束与关键结论。\n- 未解决问题：继续追问。"
        self.reasoning_text = "Mock 思考：先整理问题，再给出回答。"
        self.web_search_no_use = False
        self.asr_text = "这是 Mock 语音识别结果：上海今天天气怎么样？"
        self.asr_requests: list[dict[str, Any]] = []
        self.custom_answer: str | None = None
        self.custom_follow_ups: list[str] | None = None

    def reset(self) -> None:
        with self.lock:
            self.requests.clear()
        self.force_plain_text = False
        self.return_malformed = False
        self.fail_next = False
        self.empty_content_in_json_mode = False
        self.empty_content_always = False
        self.valid_key = "test-key"
        self.summary_text = "### 检查点摘要\n\n- 已保留用户目标、约束与关键结论。\n- 未解决问题：继续追问。"
        self.reasoning_text = "Mock 思考：先整理问题，再给出回答。"
        self.web_search_no_use = False
        self.asr_text = "这是 Mock 语音识别结果：上海今天天气怎么样？"
        self.asr_requests = []
        self.custom_answer = None
        self.custom_follow_ups = None


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # keep test output clean
        return

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _authorized(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {self.server.mock_state.valid_key}"

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") == "/models":
            if not self._authorized():
                self._json(401, {"error": {"message": "invalid api key"}})
                return
            self._json(200, {"object": "list", "data": [{"id": "mock-flash"}, {"id": "mock-pro"}]})
            return
        self._json(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:  # noqa: N802
        state: MockState = self.server.mock_state
        path = self.path.rstrip("/")
        if path.endswith("/v1/tools/asr"):
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
            except (ValueError, OSError):
                self._json(400, {"error": {"message": "bad audio request"}})
                return
            has_file = b'name="file"' in raw
            has_wav = b"RIFF" in raw and b"WAVE" in raw
            has_ogg = b"OggS" in raw
            with state.lock:
                state.asr_requests.append(
                    {
                        "size": len(raw),
                        "has_file": has_file,
                        "has_wav": has_wav,
                        "has_ogg": has_ogg,
                        "content_type": self.headers.get("Content-Type", ""),
                    }
                )
            if not self._authorized():
                self._json(401, {"error": {"message": "invalid api key"}})
                return
            if not has_file or not (has_wav or has_ogg):
                self._json(400, {"error": {"message": "audio must be 16-bit PCM WAV or Ogg Opus"}})
                return
            self._json(
                200,
                {"request_id": "mock-asr-request", "text": state.asr_text, "duration_ms": 1200},
            )
            return
        if not path.endswith("/chat/completions"):
            self._json(404, {"error": {"message": "not found"}})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"error": {"message": "bad json request"}})
            return
        with state.lock:
            state.requests.append(json.loads(json.dumps(payload, ensure_ascii=False)))
        if not self._authorized():
            self._json(401, {"error": {"message": "Authentication Fails, invalid api key"}})
            return
        if state.fail_next:
            state.fail_next = False
            self._json(500, {"error": {"message": "mock upstream exploded"}})
            return

        messages = payload.get("messages") or []
        user_questions = [m.get("content", "") for m in messages if m.get("role") == "user"]
        last_question = user_questions[-1] if user_questions else ""
        depth = len(user_questions)
        is_summary_request = any(
            message.get("role") == "system" and "对话压缩助手" in str(message.get("content", ""))
            for message in messages
        )
        web_search_requested = any(
            isinstance(tool, dict) and tool.get("type") == "deepseek_web_search"
            for tool in (payload.get("tools") or [])
        )
        thinking_enabled = isinstance(payload.get("thinking"), dict) and payload["thinking"].get("type") == "enabled"

        simulate_empty = state.empty_content_always or (
            state.empty_content_in_json_mode and bool(payload.get("response_format"))
        )
        if simulate_empty:
            content = "   \n  "
        elif is_summary_request:
            content = json.dumps({"answer": state.summary_text, "follow_ups": []}, ensure_ascii=False)
        elif state.custom_answer is not None:
            content = json.dumps(
                {"answer": state.custom_answer, "follow_ups": state.custom_follow_ups or []},
                ensure_ascii=False,
            )
        elif web_search_requested:
            content = (
                f"### 关于「{last_question}」的联网回答\n\n"
                "这是 Mock 联网搜索返回的 Markdown 回答。\n\n"
                "- 搜索结果由 DeepSeek 服务端工具提供。\n"
                "- 这里是纯文本正文，不是 JSON 信封。"
            )
        elif state.force_plain_text:
            content = "这是没有 JSON 的纯文本回答，用来测试退化路径。"
        elif state.return_malformed:
            content = '{"answer": "被截断的回答'
        else:
            lines = [
                f"### 关于「{last_question}」的回答",
                "",
                f"这是 Mock 模型对第 {depth} 个问题的回答。**本次可见的提问路径如下：**",
                "",
            ]
            for index, question in enumerate(user_questions, start=1):
                lines.append(f"{index}. {question}")
            lines += [
                "",
                "- 每一层回答只看到自己的祖先路径，看不到兄弟分支。",
                "- 这里不调用任何工具，只是一次普通的聊天响应。",
                "",
                "```text",
                "mock answer · pure chat · no tools",
                "```",
            ]
            answer = "\n".join(lines)
            if "不需要" in last_question or last_question.startswith("收起"):
                follow_ups: list[str] = []
            elif last_question.startswith("深挖一") or last_question.startswith("深入方向一"):
                follow_ups = ["再往下：复杂度分析"]
            elif last_question.startswith("再往下"):
                follow_ups = []
            else:
                follow_ups = ["深挖一：机制细节", "换个角度：应用场景", "对照看看：常见误区"]
            content = json.dumps({"answer": answer, "follow_ups": follow_ups}, ensure_ascii=False)

        prompt_tokens = sum(len(str(m.get("content", ""))) for m in messages) + 20
        completion_tokens = len(content) + 10
        response_message: dict[str, Any] = {"role": "assistant", "content": content}
        if thinking_enabled:
            response_message["reasoning_content"] = state.reasoning_text
        if web_search_requested and not state.web_search_no_use:
            response_message["annotations"] = [
                {
                    "type": "url_citation",
                    "url_citation": {
                        "url": "https://example.com/news",
                        "title": "示例新闻",
                        "start_index": 0,
                        "end_index": 10,
                    },
                }
            ]
            response_message["server_tool_calls"] = [
                {
                    "index": 0,
                    "reasoning_content": "",
                    "calls": [
                        {
                            "index": 0,
                            "id": "srvtoolu_test",
                            "type": "deepseek_web_search",
                            "kind": "search",
                            "action": {"type": "search", "queries": ["DeepSeek 联网搜索测试"]},
                            "status": "completed",
                            "sources": [
                                {
                                    "type": "url",
                                    "url": "https://example.com/news",
                                    "title": "示例新闻",
                                    "snippet": "这是 Mock 搜索结果的摘要。",
                                    "site_name": "Example News",
                                    "published_at": "2026-01-02T03:04:05+00:00",
                                },
                                {
                                    "type": "url",
                                    "url": "https://example.org/guide",
                                    "title": "示例指南",
                                    "snippet": "另一个来源",
                                    "site_name": "Example Org",
                                    "published_at": None,
                                },
                            ],
                        }
                    ],
                }
            ]
        self._json(
            200,
            {
                "id": "mock-completion",
                "object": "chat.completion",
                "model": payload.get("model", "mock-flash"),
                "choices": [
                    {
                        "index": 0,
                        "message": response_message,
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                },
            },
        )


class MockServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int]):
        self.mock_state = MockState()
        super().__init__(address, MockHandler)

    @property
    def base_url(self) -> str:
        return f"http://{self.server_address[0]}:{self.server_address[1]}"


def start_mock() -> tuple[MockServer, threading.Thread, MockState, str]:
    server = MockServer(("127.0.0.1", 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, server.mock_state, server.base_url


def stop_mock(server: MockServer, thread: threading.Thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)
