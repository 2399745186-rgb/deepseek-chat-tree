"""Playwright coverage for KaTeX math rendering in answers and suggestions."""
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
ANSWER = r"""欧拉恒等式：

$$e^{i\pi} + 1 = 0$$

它把 $e$、$i$、$\pi$、$1$、$0$ 这五个最基本的常数用一次加法和一次乘法联系起来。

行内公式 $a_1 * b_2 + c_d$ 与 \(x^2\)；显示公式：

\[
\sum_{i=1}^{n} i = \frac{n(n+1)}{2}
\]

行内代码 `$x^2$` 和代码块保持原样：

```tex
$$x^2$$
```

价格是 $5 和 $10。
"""
FOLLOW_UP = r"请给出欧拉公式 $e^{i\theta}=\cos\theta+i\sin\theta$ 的一个简短证明。"


def wait_idle(page: Page, total: int, timeout: int = 15000) -> None:
    page.wait_for_function(
        "(n) => document.querySelector('#tree-map')?.dataset.totalQuestions === String(n) && "
        "!document.querySelector('#composer').classList.contains('is-busy')",
        arg=total,
        timeout=timeout,
    )


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_math.db")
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
        mock.custom_follow_ups = [FOLLOW_UP, "普通追问"]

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

        page.fill("#composer-input", "输出一个数学公式。")
        page.press("#composer-input", "Enter")
        wait_idle(page, 1)

        body = page.locator(".msg.assistant .md").first
        body.wait_for()
        # Two display formulas and seven inline formulas (5 constants + 2 inline styles).
        assert body.locator(".katex").count() == 9, body.locator(".katex").count()
        assert body.locator(".katex-display").count() == 2, body.locator(".katex-display").count()
        assert body.locator(".katex-error").count() == 0
        font = body.locator(".katex").first.evaluate("(el) => getComputedStyle(el).fontFamily")
        assert "KaTeX_Main" in font, font

        visible = page.evaluate("() => document.querySelector('.msg.assistant .md').innerText")
        assert "$e$" not in visible and "$$e^{i\\pi}" not in visible, visible
        assert "价格是 $5 和 $10" in visible, visible
        code_texts = body.locator("code").all_inner_texts()
        assert "$x^2$" in code_texts, code_texts
        assert any(text.strip() == "$$x^2$$" for text in code_texts), code_texts

        chip = page.locator(".suggestion-chip").first
        assert "证明" in chip.inner_text()
        assert chip.locator(".katex").count() == 1, chip.inner_html()
        assert chip.locator(".katex-display").count() == 0
        page.screenshot(path=str(SHOTS / "27-math-rendering.png"))
        print("PASS MATH1: display/inline TeX renders with local KaTeX; code and prices stay literal")

        chip.click()
        wait_idle(page, 2)
        assert mock.requests[-1]["messages"][-1]["content"] == FOLLOW_UP
        latest_user = page.locator(".msg.user").last
        assert latest_user.locator(".katex").count() == 1, latest_user.inner_html()
        assert "$e^{i\\theta}" not in latest_user.inner_text(), latest_user.inner_text()
        print("PASS MATH2: suggestion TeX is rendered in the chip and sent as original TeX; user bubble renders it too")

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(350)
        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, overflow
        assert page.evaluate("() => document.querySelectorAll('.msg.assistant .md .katex').length") >= 9
        page.screenshot(path=str(SHOTS / "28-math-mobile.png"))
        print("PASS MATH3: mobile layout has no horizontal page overflow with display formulas")

        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS MATH4: no browser console or page errors")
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
