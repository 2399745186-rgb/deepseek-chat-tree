"""Playwright coverage for manual/automatic context compression and summary checkpoints."""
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


def user_contents(payload: dict) -> list[str]:
    return [message["content"] for message in payload["messages"] if message["role"] == "user"]


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_compress.db")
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
            json={"base_url": mock_url, "model": "mock-flash", "api_key": "test-key"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        assert r.json()["auto_compress"] is False
        assert r.json()["compress_keep_recent"] == 2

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

        q1, q2, q3 = "压缩测试 Q1：目标是什么", "压缩测试 Q2：已确认什么", "压缩测试 Q3：还剩什么问题"
        send(page, q1)
        wait_idle(page, 1)
        send(page, q2)
        wait_idle(page, 2)

        # 只有 2 轮、默认保留最近 2 轮原文：按钮存在但不可用，侧栏路径仍是 2 行。
        page.wait_for_selector("#context-bar:not([hidden])")
        assert "完整原文 · 2 轮问答" in page.inner_text("#context-text")
        assert "最近一次输入约" in page.inner_text("#context-text")
        assert page.locator("#context-compress-btn").is_disabled()
        assert "至少需要 3 轮" in page.get_attribute("#context-compress-btn", "title")
        assert page.locator(".path-row").count() == 2
        print("PASS C1: context bar shows full original context and manual compression waits for enough turns")

        send(page, q3)
        wait_idle(page, 3)
        assert page.locator("#context-compress-btn").is_enabled()
        assert page.locator(".path-row").count() == 3
        assert page.locator(".msg.user").count() == 3

        # ---------------------------------------------------------------
        # Manual compression: one extra model call, originals stay intact.
        # ---------------------------------------------------------------
        mock.summary_text = "### 检查点摘要\n\n- 用户目标：验证上下文压缩\n- 未解决问题：继续追问"
        requests_before = len(mock.requests)
        page.click("#context-compress-btn")
        page.wait_for_selector("#context-bar.is-compressed")
        page.wait_for_timeout(300)
        assert len(mock.requests) == requests_before + 1, "手动压缩应只多调用一次模型"
        summary_request = mock.requests[-1]
        assert any("对话压缩助手" in str(m.get("content", "")) for m in summary_request["messages"] if m.get("role") == "system")
        for forbidden in ("tools", "functions", "tool_choice"):
            assert forbidden not in summary_request
        assert "前 1 轮存为摘要，后面 2 轮保留原文" in page.inner_text("#context-text")
        assert page.inner_text("#context-compress-btn") == "重新压缩"
        assert page.locator("#context-view-btn").is_visible()
        assert page.locator("#context-restore-btn").is_visible()
        assert page.locator(".path-row").count() == 3, "侧栏树不变"
        assert page.locator(".msg.user").count() == 3
        assert page.locator(".msg.assistant:not(.pending-msg)").count() == 3
        body_text = "\n".join(page.locator(".msg.user, .msg.assistant .md").all_inner_texts())
        for original in (q1, q2, q3):
            assert original in body_text, "原始问答必须完整保留"
        page.evaluate("() => document.querySelectorAll('.toast').forEach((el) => el.click())")
        page.wait_for_timeout(350)
        page.screenshot(path=str(SHOTS / "19-context-compressed.png"))
        print("PASS C2: manual compression makes one extra call and changes only the model context, not the tree or messages")

        # ---------------------------------------------------------------
        # Summary modal: rendered safely, metadata and restore action visible.
        # ---------------------------------------------------------------
        page.click("#context-view-btn")
        page.wait_for_selector("#summary-modal:not([hidden])")
        assert "上下文摘要 · 前 1 轮" in page.inner_text("#summary-title")
        content = page.inner_text("#summary-content")
        assert "检查点摘要" in content and "验证上下文压缩" in content
        meta = page.inner_text("#summary-meta")
        assert "覆盖较早的 1 轮问答" in meta
        assert "检查点之后保留 2 轮原文" in meta
        assert "摘要模型：mock-flash" in meta
        assert page.locator("#summary-restore-btn").is_visible()
        page.wait_for_timeout(350)
        page.screenshot(path=str(SHOTS / "20-summary-modal.png"))
        page.click("#summary-close-btn")
        page.wait_for_selector("#summary-modal", state="hidden")
        assert page.evaluate("() => document.activeElement && document.activeElement.id") == "context-view-btn"
        print("PASS C3: summary modal shows the checkpoint summary and metadata, and closes with focus restored")

        # ---------------------------------------------------------------
        # Next send uses summary + recent originals + new question.
        # ---------------------------------------------------------------
        q4 = "压缩测试 Q4：沿摘要继续"
        send(page, q4)
        wait_idle(page, 4)
        payload = mock.requests[-1]
        assert "检查点摘要" in payload["messages"][0]["content"]
        assert "验证上下文压缩" in payload["messages"][0]["content"]
        assert user_contents(payload) == [q2, q3, q4], user_contents(payload)
        assert [m["role"] for m in payload["messages"]] == ["system", "user", "assistant", "user", "assistant", "user"]
        assert page.locator(".msg.user").count() == 4
        assert q1 in page.inner_text("#conversation")
        assert "前 1 轮存为摘要，后面 3 轮保留原文" in page.inner_text("#context-text")
        print("PASS C4: next request is system prompt + summary + recent original turns + new question")

        # ---------------------------------------------------------------
        # Restore original: cancel keeps summary; accept removes it; next send uses full originals.
        # ---------------------------------------------------------------
        dialogs: list[str] = []
        page.once("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        page.click("#context-restore-btn")
        page.wait_for_timeout(250)
        assert len(dialogs) == 1 and "恢复完整原文" in dialogs[0]
        assert "context-bar" in (page.get_attribute("#context-bar", "class") or "")
        assert "is-compressed" in (page.get_attribute("#context-bar", "class") or "")

        dialogs.clear()
        page.once("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.accept()))
        page.click("#context-restore-btn")
        page.wait_for_function("() => !document.querySelector('#context-bar').classList.contains('is-compressed')")
        page.wait_for_timeout(250)
        assert len(dialogs) == 1
        assert "完整原文 · 4 轮问答" in page.inner_text("#context-text")
        assert page.locator("#context-view-btn").is_hidden()
        assert page.locator("#context-restore-btn").is_hidden()
        assert page.locator(".msg.user").count() == 4, "恢复原文不删除消息"
        assert page.locator(".path-row").count() == 4

        q5 = "压缩测试 Q5：恢复后继续"
        send(page, q5)
        wait_idle(page, 5)
        payload = mock.requests[-1]
        assert "检查点摘要" not in payload["messages"][0]["content"]
        assert user_contents(payload) == [q1, q2, q3, q4, q5]
        print("PASS C5: restoring original removes the checkpoint; cancel is harmless; next request carries full originals again")

        # ---------------------------------------------------------------
        # Settings UI: enable automatic compression with a low threshold.
        # ---------------------------------------------------------------
        page.click("#model-chip")
        page.wait_for_selector("#settings-modal:not([hidden])")
        assert page.locator("#settings-auto-compress").is_visible()
        assert not page.is_checked("#settings-auto-compress")
        assert page.input_value("#settings-compress-threshold") == "258000"
        assert page.input_value("#settings-compress-keep-recent") == "2"
        assert page.get_attribute("#settings-compress-threshold", "min") == "500"
        assert page.get_attribute("#settings-compress-threshold", "max") == "900000"
        page.check("#settings-auto-compress")
        page.fill("#settings-compress-threshold", "500")
        page.fill("#settings-compress-keep-recent", "2")
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS / "21-compression-settings.png"))
        page.click("#settings-save-btn")
        page.wait_for_selector("#settings-modal", state="hidden")
        saved = requests.get(base_url + "/api/settings", timeout=10).json()
        assert saved["auto_compress"] is True and saved["compress_threshold"] == 500 and saved["compress_keep_recent"] == 2

        mock.summary_text = "### 自动压缩摘要\n\n- 自动触发的摘要"
        requests_before = len(mock.requests)
        q6 = "压缩测试 Q6：自动触发"
        send(page, q6)
        wait_idle(page, 6)
        page.wait_for_timeout(400)
        assert len(mock.requests) == requests_before + 2, "自动压缩应多一次摘要调用，再加一次回答调用"
        assert any("对话压缩助手" in str(m.get("content", "")) for m in mock.requests[-2]["messages"] if m.get("role") == "system")
        payload = mock.requests[-1]
        assert "自动压缩摘要" in payload["messages"][0]["content"]
        assert user_contents(payload) == [q4, q5, q6], user_contents(payload)
        page.wait_for_selector("#context-bar.is-compressed")
        assert "前 3 轮存为摘要，后面 3 轮保留原文" in page.inner_text("#context-text")
        assert any("已自动压缩较早的上下文" in text for text in page.locator(".toast").all_inner_texts())
        page.click("#context-view-btn")
        page.wait_for_selector("#summary-modal:not([hidden])")
        assert "自动压缩摘要" in page.inner_text("#summary-content")
        assert "覆盖较早的 3 轮问答" in page.inner_text("#summary-meta")
        page.click("#summary-close-btn")
        page.wait_for_selector("#summary-modal", state="hidden")
        print("PASS C6: settings enable auto compression; threshold triggers one extra summary call and the bar/modal update")

        for payload in mock.requests:
            for forbidden in ("tools", "functions", "tool_choice"):
                assert forbidden not in payload
        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS C7: no browser errors and all model requests (including summaries) remain tool-free")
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
