"""Playwright coverage for one-click copying of assistant answers."""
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
ANSWER = r"""### 复制测试答案

这是需要复制的**回答**，公式 $e^{i\pi}+1=0$ 会保留原始 Markdown。

```python
print("copy")
```
"""


def wait_idle(page: Page, total: int, timeout: int = 15000) -> None:
    page.wait_for_function(
        "(n) => document.querySelector('#tree-map')?.dataset.totalQuestions === String(n) && "
        "!document.querySelector('#composer').classList.contains('is-busy')",
        arg=total,
        timeout=timeout,
    )


def normalized(text: str) -> str:
    # Windows 剪贴板会把换行规范成 CRLF，并可能去掉末尾换行。
    return text.replace("\r\n", "\n").rstrip("\n")


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_copy.db")
    app_thread = threading.Thread(target=app_server.serve_forever, daemon=True)
    app_thread.start()
    base_url = app_server.base_url
    console_errors: list[str] = []
    page_errors: list[str] = []
    pw = None
    browser = None
    try:
        response = requests.put(
            base_url + "/api/settings",
            json={"base_url": mock_url, "model": "mock-flash", "api_key": "test-key"},
            timeout=10,
        )
        assert response.status_code == 200, response.text
        mock.custom_answer = ANSWER
        mock.custom_follow_ups = ["复制测试追问"]

        pw = sync_playwright().start()
        browser = pw.chromium.launch(
            executable_path=CHROME,
            headless=True,
            args=["--no-sandbox", "--disable-gpu", "--hide-scrollbars"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 960}, locale="zh-CN")
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base_url)
        page = context.new_page()
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(base_url + "/", wait_until="networkidle")
        page.wait_for_selector("#welcome:not([hidden])")

        page.fill("#composer-input", "请给一个带公式的答案。")
        page.press("#composer-input", "Enter")
        wait_idle(page, 1)

        first = page.locator(".msg.assistant").first
        copy_btn = first.locator(".copy-answer-btn")
        assert copy_btn.count() == 1
        assert copy_btn.is_visible()
        assert copy_btn.inner_text().strip() == "复制"
        assert "Markdown" in (copy_btn.get_attribute("title") or "")
        assert first.locator(".branch-here-btn").inner_text().strip() == "从这里自己问"
        assert mock.requests and len(mock.requests) == 1

        copy_btn.click()
        page.wait_for_function(
            "() => (document.querySelector('.msg.assistant .copy-answer-btn .copy-answer-label')?.textContent || '') === '已复制'"
        )
        copied = page.evaluate("() => navigator.clipboard.readText()")
        assert normalized(copied) == normalized(ANSWER), repr(copied)
        assert len(mock.requests) == 1, "copying must not call the model"
        page.screenshot(path=str(SHOTS / "29-copy-answer.png"))
        page.wait_for_function(
            "() => (document.querySelector('.msg.assistant .copy-answer-btn .copy-answer-label')?.textContent || '') === '复制'",
            timeout=5000,
        )
        print("PASS COPY1: copy button copies the exact raw Markdown answer, shows feedback and resets")

        # A follow-up with no suggestions still gets the copy button.
        mock.custom_follow_ups = []
        first.locator(".branch-here-btn").click()
        page.fill("#composer-input", "再给一个没有建议的答案。")
        page.press("#composer-input", "Enter")
        wait_idle(page, 2)
        second = page.locator(".msg.assistant").nth(1)
        assert second.locator(".followup-list").count() == 0
        second_copy = second.locator(".copy-answer-btn")
        assert second_copy.count() == 1
        assert second_copy.is_visible()
        assert page.locator(".msg.assistant .copy-answer-btn").count() == 2

        second_copy.click()
        page.wait_for_function(
            "() => (document.querySelectorAll('.msg.assistant .copy-answer-btn .copy-answer-label')[1]?.textContent || '') === '已复制'"
        )
        copied_again = page.evaluate("() => navigator.clipboard.readText()")
        assert normalized(copied_again) == normalized(ANSWER), repr(copied_again)
        print("PASS COPY2: answers without suggestions also get a copy button")

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(350)
        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, overflow
        print("PASS COPY3: mobile layout has no horizontal page overflow with copy controls")

        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS COPY4: no browser console or page errors")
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
