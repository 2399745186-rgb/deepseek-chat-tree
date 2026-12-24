"""Playwright coverage for the light/dark theme switch and persistence."""
from __future__ import annotations

import json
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
ANSWER = r"""### 暗色主题示例

这是一段包含 **加粗**、[链接](https://example.com)、`行内代码` 和公式 $e^{i\pi}+1=0$ 的回答。

> 引用块：暗色主题也保留舒适的阅读对比度。

- 列表第一项
- 列表第二项

| 项目 | 数值 |
| --- | --- |
| 阈值 | 258000 |

```python
print("dark theme")
```
"""


def wait_idle(page: Page, total: int, timeout: int = 15000) -> None:
    page.wait_for_function(
        "(n) => document.querySelector('#tree-map')?.dataset.totalQuestions === String(n) && "
        "!document.querySelector('#composer').classList.contains('is-busy')",
        arg=total,
        timeout=timeout,
    )


LIGHT_SURFACES_JS = r"""
(selector) => {
  const container = document.querySelector(selector);
  if (!container) return ["missing:" + selector];
  const bad = [];
  for (const el of [container, ...container.querySelectorAll("*")]) {
    const rect = el.getBoundingClientRect();
    if (rect.width < 4 || rect.height < 4 || rect.bottom < 0 || rect.top > innerHeight) continue;
    const style = getComputedStyle(el);
    if (style.visibility === "hidden" || style.display === "none" || Number(style.opacity) < 0.05) continue;
    if (el.closest("[hidden]")) continue;
    const match = getComputedStyle(el).backgroundColor.match(/rgba?\(([^)]+)\)/);
    if (!match) continue;
    const [r, g, b, a = "1"] = match[1].split(",").map((value) => value.trim());
    if (Number(a) > 0.6 && (0.2126 * Number(r) + 0.7152 * Number(g) + 0.0722 * Number(b)) > 205) {
      bad.push(`${el.tagName}.${String(el.className).slice(0, 60)} -> ${getComputedStyle(el).backgroundColor}`);
    }
  }
  return bad.slice(0, 12);
}
"""


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_theme.db")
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
        mock.custom_follow_ups = ["继续追问"]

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

        # A fresh browser profile has no stored preference: dark is the default.
        assert page.evaluate("() => document.documentElement.dataset.theme") == "dark"
        assert page.evaluate("() => localStorage.getItem('chatTree.ui.v1.theme')") is None
        toggle = page.locator("#theme-toggle")
        assert toggle.is_visible()
        assert toggle.inner_text().strip() == "亮色"
        assert toggle.get_attribute("aria-label") == "切换到亮色主题"
        assert page.locator('meta[name="theme-color"]').get_attribute("content") == "#0f1714"

        page.fill("#composer-input", "展示一下暗色主题。")
        page.press("#composer-input", "Enter")
        wait_idle(page, 1)
        page.wait_for_timeout(350)
        assert page.locator(".md").first.evaluate("(el) => getComputedStyle(el).color") == "rgb(235, 227, 209)"
        assert page.locator(".assistant-card").first.evaluate("(el) => getComputedStyle(el).backgroundColor") == "rgba(23, 35, 29, 0.94)"
        assert page.locator(".composer").evaluate("(el) => getComputedStyle(el).backgroundColor") == "rgb(22, 33, 28)"
        light = page.evaluate(LIGHT_SURFACES_JS, ".main")
        assert not light, f"unexpected light surfaces in dark chat: {light}"
        page.screenshot(path=str(SHOTS / "30-theme-dark-chat.png"))
        print("PASS THEME1: a fresh visit opens in the dark theme without a stored preference")

        # Explicitly switch to light and verify the choice is stored and reloaded.
        toggle.click()
        page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
        page.wait_for_timeout(350)
        assert toggle.inner_text().strip() == "暗色"
        assert toggle.get_attribute("aria-label") == "切换到暗色主题"
        assert page.locator('meta[name="theme-color"]').get_attribute("content") == "#1f3d32"
        assert json.loads(page.evaluate("() => localStorage.getItem('chatTree.ui.v1.theme')")) == "light"
        assert page.locator(".md").first.evaluate("(el) => getComputedStyle(el).color") == "rgb(42, 53, 47)"
        page.screenshot(path=str(SHOTS / "34-theme-light-restored.png"))
        print("PASS THEME2: switching to light applies the light palette and stores the choice")

        page.reload(wait_until="networkidle")
        page.wait_for_selector(".msg.assistant .md")
        assert page.evaluate("() => document.documentElement.dataset.theme") == "light"
        assert toggle.inner_text().strip() == "暗色"
        assert page.locator(".md").first.evaluate("(el) => getComputedStyle(el).color") == "rgb(42, 53, 47)"
        print("PASS THEME3: an explicit light choice survives a page reload")

        # Switch back to dark, reload, and confirm the dark palette persists.
        toggle.click()
        page.wait_for_function("() => document.documentElement.dataset.theme === 'dark'")
        page.wait_for_timeout(350)
        assert toggle.inner_text().strip() == "亮色"
        assert json.loads(page.evaluate("() => localStorage.getItem('chatTree.ui.v1.theme')")) == "dark"
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".msg.assistant .md")
        assert page.evaluate("() => document.documentElement.dataset.theme") == "dark"
        assert toggle.inner_text().strip() == "亮色"
        assert page.locator(".md").first.evaluate("(el) => getComputedStyle(el).color") == "rgb(235, 227, 209)"
        print("PASS THEME4: dark theme survives a page reload")

        page.click("#model-chip")
        page.wait_for_selector("#settings-modal:not([hidden])")
        page.wait_for_timeout(280)
        assert page.locator("#settings-modal .modal-panel").evaluate("(el) => getComputedStyle(el).backgroundColor") == "rgb(23, 35, 29)"
        assert page.locator("#settings-base-url").evaluate("(el) => getComputedStyle(el).backgroundColor") == "rgb(16, 26, 21)"
        light = page.evaluate(LIGHT_SURFACES_JS, "#settings-modal .modal-panel")
        assert not light, f"unexpected light surfaces in dark settings: {light}"
        page.screenshot(path=str(SHOTS / "31-theme-dark-settings.png"))
        page.click("#settings-close-btn")
        page.wait_for_selector("#settings-modal", state="hidden")
        print("PASS THEME5: settings modal uses dark surfaces and readable fields")

        page.click("#context-monitor-btn")
        page.wait_for_selector("#context-monitor-modal:not([hidden])")
        page.wait_for_timeout(280)
        assert page.locator("#context-monitor-modal .modal-panel").evaluate("(el) => getComputedStyle(el).backgroundColor") == "rgb(23, 35, 29)"
        light = page.evaluate(LIGHT_SURFACES_JS, "#context-monitor-modal .modal-panel")
        assert not light, f"unexpected light surfaces in dark monitor: {light}"
        page.screenshot(path=str(SHOTS / "32-theme-dark-monitor.png"))
        page.click("#context-monitor-close-btn")
        page.wait_for_selector("#context-monitor-modal", state="hidden")
        print("PASS THEME6: context monitor uses dark surfaces")

        page.click("#open-full-map-btn")
        page.wait_for_selector("#full-map:not([hidden])")
        page.wait_for_timeout(320)
        assert page.locator(".full-map-panel").evaluate("(el) => getComputedStyle(el).backgroundColor") == "rgb(17, 27, 22)"
        node_backgrounds = page.locator(".full-map-node").evaluate_all(
            "(nodes) => [...new Set(nodes.map((node) => getComputedStyle(node).backgroundColor))]"
        )
        assert set(node_backgrounds) <= {"rgb(23, 37, 30)", "rgb(37, 52, 41)", "rgb(31, 48, 38)"}, node_backgrounds
        light = page.evaluate(LIGHT_SURFACES_JS, "#full-map .full-map-panel")
        assert not light, f"unexpected light surfaces in dark full map: {light}"
        page.screenshot(path=str(SHOTS / "33-theme-dark-full-map.png"))
        page.click("#full-map-close-btn")
        page.wait_for_selector("#full-map", state="hidden")
        print("PASS THEME7: full map uses dark surfaces and nodes")

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(350)
        assert toggle.is_visible()
        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, overflow
        page.screenshot(path=str(SHOTS / "35-theme-dark-mobile.png"))
        print("PASS THEME8: dark mobile layout keeps the toggle visible without horizontal overflow")

        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS THEME9: no browser console or page errors")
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
