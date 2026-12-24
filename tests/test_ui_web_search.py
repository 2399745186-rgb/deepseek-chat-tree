"""Playwright coverage for DeepSeek web search, thinking settings, and feature switches."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

import requests
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import app as chat_app  # noqa: E402
import mock_llm  # noqa: E402


from test_ui_support import CHROME  # noqa: E402
SHOTS = ROOT / "screenshots"


def wait_idle(page: Page, total: int, timeout: int = 15000) -> None:
    page.wait_for_function(
        "(n) => document.querySelector('#tree-map')?.dataset.totalQuestions === String(n) && "
        "!document.querySelector('#composer').classList.contains('is-busy')",
        arg=total,
        timeout=timeout,
    )


def send(page: Page, text: str) -> None:
    page.fill("#composer-input", text)
    page.press("#composer-input", "Enter")


def open_settings(page: Page) -> None:
    page.click("#model-chip")
    page.wait_for_selector("#settings-modal:not([hidden])")


def save_settings(page: Page) -> None:
    page.click("#settings-save-btn")
    page.wait_for_selector("#settings-modal", state="hidden")


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_web_search.db")
    app_thread = threading.Thread(target=app_server.serve_forever, daemon=True)
    app_thread.start()
    base_url = app_server.base_url
    console_errors: list[str] = []
    page_errors: list[str] = []
    pw = None
    browser = None
    try:
        r = requests.put(
            base_url + "/api/settings",
            json={"base_url": mock_url, "model": "deepseek-flash", "api_key": "test-key"},
            timeout=10,
        )
        assert r.status_code == 200, r.text

        pw = sync_playwright().start()
        browser = pw.chromium.launch(
            executable_path=CHROME,
            headless=True,
            args=["--no-sandbox", "--disable-gpu", "--hide-scrollbars"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 960}, locale="zh-CN")
        page = context.new_page()
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(base_url + "/", wait_until="networkidle")
        page.wait_for_selector("#welcome:not([hidden])")

        # ---------------------------------------------------------------
        # Input controls: web search off by default, voice button visible.
        # ---------------------------------------------------------------
        assert page.locator("#web-search-btn").is_visible()
        assert page.get_attribute("#web-search-btn", "aria-pressed") == "false"
        assert page.locator("#voice-btn").is_visible()
        assert page.locator("#thinking-btn").is_visible()
        assert page.get_attribute("#thinking-btn", "aria-pressed") == "true"
        assert page.inner_text("#thinking-btn-text") == "思考"
        assert page.input_value("#thinking-effort-select") == "high"
        assert page.inner_text("#readonly-badge-text") == "只聊天，不碰工具"
        assert "不调用任何工具" in page.inner_text("#sidebar-foot-note")
        print("PASS W1: web search toggle is off by default, voice button visible, status text says no tools")

        # ---------------------------------------------------------------
        # Turn on DeepSeek web search and send a question.
        # ---------------------------------------------------------------
        page.click("#web-search-btn")
        assert page.get_attribute("#web-search-btn", "aria-pressed") == "true"
        assert page.inner_text("#readonly-badge-text") == "联网搜索已开启"
        assert "联网搜索已开启" in page.inner_text("#composer-tip")
        send(page, "联网搜索测试 Q1")
        wait_idle(page, 1)
        payload = mock.requests[-1]
        assert payload["model"] == "deepseek-flash"
        assert payload["tools"] == [{"type": "deepseek_web_search"}]
        assert "response_format" not in payload
        assert "tool_choice" not in payload and "functions" not in payload
        assert payload["thinking"] == {"type": "enabled"} and payload["reasoning_effort"] == "high"

        search_box = page.locator(".msg.assistant .web-search-result").first
        assert search_box.is_visible()
        assert "已联网搜索 · 2 个来源" in search_box.inner_text()
        links = search_box.locator(".web-source-link")
        assert links.count() == 2
        assert links.nth(0).get_attribute("href") == "https://example.com/news"
        assert "示例新闻" in links.nth(0).inner_text()
        assert "Example News" in links.nth(0).inner_text()
        assert links.nth(0).get_attribute("target") == "_blank"
        assert "noopener" in (links.nth(0).get_attribute("rel") or "")
        assert links.nth(1).get_attribute("href") == "https://example.org/guide"
        assert "Mock 联网搜索" in page.locator(".msg.assistant .md").first.inner_text()
        page.evaluate("() => document.querySelectorAll('.toast').forEach((el) => el.click())")
        page.wait_for_timeout(350)
        page.screenshot(path=str(SHOTS / "22-web-search-answer.png"))
        page.click("#context-monitor-btn")
        page.wait_for_selector("#context-monitor-modal:not([hidden])")
        monitor_text = page.inner_text(".monitor-section")
        assert "开启了联网搜索" in monitor_text and "上下波动" in monitor_text
        page.click("#context-monitor-close-btn")
        page.wait_for_selector("#context-monitor-modal", state="hidden")
        print("PASS W2: web search sends DeepSeek server tool without JSON response_format and renders source links")

        # ---------------------------------------------------------------
        # Follow-up with search on passes reasoning_content + server_tool_calls back.
        # ---------------------------------------------------------------
        send(page, "联网搜索测试 Q2")
        wait_idle(page, 2)
        payload = mock.requests[-1]
        assert payload["tools"] == [{"type": "deepseek_web_search"}]
        assistant_messages = [m for m in payload["messages"] if m["role"] == "assistant"]
        assert len(assistant_messages) == 1
        assert assistant_messages[0]["reasoning_content"] == mock.reasoning_text
        assert assistant_messages[0]["server_tool_calls"][0]["calls"][0]["type"] == "deepseek_web_search"
        assert page.locator(".msg.assistant .web-search-result").count() == 2

        # Turn search off: ordinary chat request again, no tools and no reasoning replay.
        page.click("#web-search-btn")
        assert page.get_attribute("#web-search-btn", "aria-pressed") == "false"
        send(page, "联网搜索测试 Q3")
        wait_idle(page, 3)
        payload = mock.requests[-1]
        assert "tools" not in payload
        assert "response_format" in payload
        assistant_messages = [m for m in payload["messages"] if m["role"] == "assistant"]
        assert len(assistant_messages) == 2
        assert all("reasoning_content" not in m for m in assistant_messages)
        assert page.inner_text("#readonly-badge-text") == "只聊天，不碰工具"
        print("PASS W3: multi-turn search replays reasoning/tool metadata; switching search off returns to plain JSON chat")

        # ---------------------------------------------------------------
        # Thinking controls live next to the composer; feature switches live in settings.
        # ---------------------------------------------------------------
        with page.expect_response(
            lambda response: "/api/settings" in response.url and response.request.method == "PUT"
        ) as response_info:
            page.click("#thinking-btn")
        assert response_info.value.ok
        page.wait_for_function("() => document.querySelector('#thinking-btn').getAttribute('aria-pressed') === 'false'")
        assert page.inner_text("#thinking-btn-text") == "思考关"
        assert page.locator("#thinking-effort-select").is_disabled()
        saved = requests.get(base_url + "/api/settings", timeout=10).json()
        assert saved["thinking_enabled"] is False

        open_settings(page)
        assert page.locator("#settings-thinking-enabled").count() == 0
        assert page.is_checked("#settings-web-search-enabled")
        assert page.is_checked("#settings-voice-input-enabled")
        page.uncheck("#settings-web-search-enabled")
        page.uncheck("#settings-voice-input-enabled")
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS / "23-feature-switches.png"))
        save_settings(page)
        assert page.locator("#web-search-btn").is_hidden()
        assert page.locator("#voice-btn").is_hidden()
        saved = requests.get(base_url + "/api/settings", timeout=10).json()
        assert saved["thinking_enabled"] is False
        assert saved["web_search_enabled"] is False and saved["voice_input_enabled"] is False

        send(page, "联网搜索测试 Q4")
        wait_idle(page, 4)
        payload = mock.requests[-1]
        assert payload["thinking"] == {"type": "disabled"}
        assert "reasoning_effort" not in payload
        assert "tools" not in payload

        # Re-enable features, switch thinking on and strength to max from the composer, and send.
        open_settings(page)
        page.check("#settings-web-search-enabled")
        page.check("#settings-voice-input-enabled")
        save_settings(page)
        assert page.locator("#web-search-btn").is_visible()
        assert page.locator("#voice-btn").is_visible()
        assert page.locator("#thinking-btn").is_visible()
        with page.expect_response(
            lambda response: "/api/settings" in response.url and response.request.method == "PUT"
        ) as response_info:
            page.click("#thinking-btn")
        assert response_info.value.ok
        page.wait_for_function("() => document.querySelector('#thinking-btn').getAttribute('aria-pressed') === 'true'")
        assert page.locator("#thinking-effort-select").is_enabled()
        with page.expect_response(
            lambda response: "/api/settings" in response.url and response.request.method == "PUT"
        ) as response_info:
            page.select_option("#thinking-effort-select", "max")
        assert response_info.value.ok
        page.wait_for_timeout(150)
        assert page.input_value("#thinking-effort-select") == "max"
        saved = requests.get(base_url + "/api/settings", timeout=10).json()
        assert saved["thinking_enabled"] is True and saved["reasoning_effort"] == "max"
        send(page, "联网搜索测试 Q5")
        wait_idle(page, 5)
        payload = mock.requests[-1]
        assert payload["thinking"] == {"type": "enabled"} and payload["reasoning_effort"] == "max"
        assert "tools" not in payload

        # Non-deepseek-flash model disables the web search toggle.
        open_settings(page)
        page.fill("#settings-model", "mock-flash")
        save_settings(page)
        assert page.locator("#web-search-btn").is_disabled()
        assert "deepseek-flash" in (page.get_attribute("#web-search-btn", "title") or "")
        print("PASS W4: thinking toggle/strength live beside voice/web, persist immediately, and feature master switches work")

        for payload in mock.requests:
            assert "functions" not in payload
        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS W5: no browser errors")
        context.close()
    finally:
        if browser is not None:
            browser.close()
        if pw is not None:
            pw.stop()
        app_server.shutdown()
        app_server.server_close()
        app_thread.join(timeout=3)
        mock_llm.stop_mock(mock_server, mock_thread)
        chat_app._windows_user_env = saved_user_env  # type: ignore[assignment]
        os.environ.update(saved_env)
        temp_dir.cleanup()


if __name__ == "__main__":
    run()
