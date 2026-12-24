"""Playwright coverage for the context usage monitor and its compression integration."""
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


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_monitor.db")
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

        send(page, "监测测试 Q1")
        wait_idle(page, 1)
        send(page, "监测测试 Q2")
        wait_idle(page, 2)
        page.wait_for_selector("#context-meter:not([hidden])")

        tree_summary = requests.get(base_url + "/api/trees", timeout=10).json()["trees"][0]
        tree = requests.get(base_url + f"/api/trees/{tree_summary['id']}", timeout=10).json()["tree"]
        assistant_nodes = [node for node in tree["nodes"] if node["role"] == "assistant" and node["prompt_tokens"] > 0]
        assert len(assistant_nodes) == 2
        last_tokens = assistant_nodes[-1]["prompt_tokens"]
        meter_title = page.get_attribute("#context-meter", "title") or ""
        assert f"{last_tokens:,} tokens" in meter_title
        assert "258,000 tokens" in meter_title
        assert "%" in page.inner_text("#context-meter-label")
        print("PASS M1: context bar shows a usage meter based on the last actual prompt_tokens and the compression threshold")

        page.click("#context-monitor-btn")
        page.wait_for_selector("#context-monitor-modal:not([hidden])")
        assert "上次输入" in page.inner_text(".monitor-status")
        assert "距离自动压缩阈值还有" in page.inner_text(".monitor-status")
        stats = page.locator(".monitor-stat")
        assert stats.count() == 6
        stats_text = page.inner_text(".monitor-stats")
        assert "上次输入" in stats_text and "自动压缩阈值" in stats_text
        assert "258,000 tokens" in stats_text
        assert "当前路径" in stats_text and "2 轮问答" in stats_text
        assert "自动压缩" in stats_text and "已关闭" in stats_text
        assert "保留原文" in stats_text and "尚未压缩" in stats_text
        trend_rows = page.locator(".monitor-trend-row")
        assert trend_rows.count() == 2
        assert trend_rows.nth(0).locator(".monitor-trend-label").inner_text() == "第 1 轮"
        assert trend_rows.nth(1).locator(".monitor-trend-label").inner_text() == "第 2 轮"
        expected_values = [f"{node['prompt_tokens']:,}" for node in assistant_nodes]
        assert page.locator(".monitor-trend-value").all_inner_texts() == expected_values
        progress_width = page.locator(".monitor-progress-fill").evaluate("(el) => parseFloat(el.style.width)")
        assert progress_width > 0
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "25-context-monitor.png"))
        page.click("#context-monitor-close-foot-btn")
        page.wait_for_selector("#context-monitor-modal", state="hidden")
        assert page.evaluate("() => document.activeElement && document.activeElement.id") == "context-monitor-btn"
        print("PASS M2: monitor modal shows threshold, usage, path depth, checkpoint status, and per-turn token trend")

        # Lower the threshold below the current usage: the monitor should warn in danger state.
        requests.put(
            base_url + "/api/settings",
            json={"base_url": mock_url, "model": "mock-flash", "api_key": "test-key", "compress_threshold": 500},
            timeout=10,
        ).raise_for_status()
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".path-node")
        page.wait_for_selector("#context-meter:not([hidden])")
        assert "is-danger" in (page.get_attribute("#context-meter", "class") or "")
        page.click("#context-monitor-btn")
        page.wait_for_selector("#context-monitor-modal:not([hidden])")
        danger_text = page.inner_text(".monitor-status")
        assert "已超过自动压缩阈值" in danger_text and "建议手动压缩" in danger_text
        assert "danger" in (page.get_attribute(".monitor-progress-fill", "class") or "")
        assert "超出" in page.inner_text(".monitor-stats")
        page.click("#context-monitor-close-btn")
        page.wait_for_selector("#context-monitor-modal", state="hidden")
        print("PASS M3: crossing the threshold turns the meter and monitor into a clear warning state")

        # Third turn then compress: the monitor reflects checkpoint coverage and can open the summary.
        send(page, "监测测试 Q3")
        wait_idle(page, 3)
        page.click("#context-compress-btn")
        page.wait_for_selector("#context-bar.is-compressed")
        page.wait_for_timeout(350)
        assert page.inner_text("#context-meter-label") == "待更新"
        page.click("#context-monitor-btn")
        page.wait_for_selector("#context-monitor-modal:not([hidden])")
        stats_text = page.inner_text(".monitor-stats")
        assert "3 轮问答" in stats_text
        assert "摘要覆盖前 1 轮" in stats_text
        assert "保留原文" in stats_text and "2 轮" in stats_text
        assert "上次输入（压缩前）" in stats_text
        assert "待更新" in stats_text
        assert "摘要检查点创建于上一轮之后" in page.inner_text(".monitor-status")
        note = page.inner_text(".monitor-checkpoint-note")
        assert "前 1 轮已存为摘要" in note and "2 轮原文" in note
        assert page.locator("#context-monitor-view-btn").is_visible()
        assert page.inner_text("#context-monitor-compress-btn") == "重新压缩"
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "26-context-monitor-compressed.png"))
        page.click("#context-monitor-view-btn")
        page.wait_for_selector("#context-monitor-modal", state="hidden")
        page.wait_for_selector("#summary-modal:not([hidden])")
        assert "上下文摘要" in page.inner_text("#summary-title")
        page.click("#summary-close-btn")
        page.wait_for_selector("#summary-modal", state="hidden")
        print("PASS M4: after compression the monitor shows checkpoint coverage and links to the summary modal")

        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS M5: no browser errors during context monitoring")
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
