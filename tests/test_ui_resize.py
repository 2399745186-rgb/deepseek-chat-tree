"""Playwright coverage for the draggable sidebar divider."""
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


def wait_idle(page: Page, nodes: int) -> None:
    page.wait_for_function(
        "(n) => document.querySelector('#tree-map').dataset.totalQuestions === String(n) && "
        "!document.querySelector('#composer').classList.contains('is-busy')",
        arg=nodes,
        timeout=15000,
    )


def layout(page: Page) -> dict:
    return page.evaluate(
        """() => {
          const side = document.querySelector('#sidebar').getBoundingClientRect();
          const main = document.querySelector('main').getBoundingClientRect();
          const handle = document.querySelector('#sidebar-resizer').getBoundingClientRect();
          const style = getComputedStyle(document.querySelector('#sidebar-resizer'));
          return {
            sidebar: side.width, sidebarLeft: side.left, mainLeft: main.left, mainWidth: main.width,
            handleX: handle.left + handle.width / 2, handleWidth: handle.width, handleHeight: handle.height,
            display: style.display, aria: document.querySelector('#sidebar-resizer').getAttribute('aria-valuenow'),
            cssVar: getComputedStyle(document.documentElement).getPropertyValue('--sidebar-width').trim(),
            saved: localStorage.getItem('chatTree.ui.v1.sidebarWidth'),
            resizingClass: document.body.classList.contains('sidebar-resizing')
          };
        }"""
    )


def drag_handle(page: Page, delta_x: float) -> None:
    info = layout(page)
    x = info["handleX"]
    y = 420
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + delta_x, y, steps=10)
    page.mouse.up()
    page.wait_for_timeout(120)


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_resize.db")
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
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.goto(base_url + "/", wait_until="networkidle")
        page.wait_for_selector("#welcome:not([hidden])")
        # Create a couple of nodes so the sidebar has real content to inspect.
        page.fill("#composer-input", "侧栏宽度测试根问题")
        page.press("#composer-input", "Enter")
        wait_idle(page, 1)
        page.fill("#composer-input", "输出一个较长的子问题名称来检查宽度")
        page.press("#composer-input", "Enter")
        wait_idle(page, 2)
        page.wait_for_timeout(350)

        # 1) default layout
        info = layout(page)
        assert abs(info["sidebar"] - 300) <= 0.5, info
        assert abs(info["mainLeft"] - 300) <= 0.5, info
        assert info["display"] != "none" and info["handleWidth"] == 12 and info["handleHeight"] >= 900, info
        assert abs(info["handleX"] - 300) <= 0.6, info
        assert info["aria"] == "300", info
        page.screenshot(path=str(SHOTS / "08-sidebar-default.png"))
        print("PASS R1: default layout has a visible 12px grab handle on the 300px boundary")

        # 2) drag right by 120px -> 420px, main shifts and shrinks by the same amount
        before = layout(page)
        drag_handle(page, 120)
        after = layout(page)
        assert abs(after["sidebar"] - 420) <= 1.2, after
        assert abs(after["mainLeft"] - after["sidebar"]) <= 0.8, after
        assert abs((before["mainWidth"] - after["mainWidth"]) - (after["sidebar"] - before["sidebar"])) <= 1.5, (before, after)
        assert abs(after["handleX"] - after["sidebar"]) <= 0.6, after
        assert after["aria"] == str(round(after["sidebar"])), after
        assert after["saved"] == str(round(after["sidebar"])), after
        assert after["resizingClass"] is False
        assert "sidebar-resizing" not in page.get_attribute("body", "class")
        page.wait_for_timeout(500)
        page.evaluate("() => document.querySelectorAll('.toast').forEach((el) => el.click())")
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "08-sidebar-resized.png"))
        print("PASS R2: mouse drag resizes sidebar and main area together, width is saved")

        # 3) reload -> persisted width restored
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".path-node")
        restored = layout(page)
        assert abs(restored["sidebar"] - after["sidebar"]) <= 0.8, restored
        assert restored["aria"] == after["aria"]
        print("PASS R3: resized width survives reload (localStorage)")

        # 4) double-click handle -> back to 300
        page.mouse.dblclick(restored["handleX"], 420)
        page.wait_for_timeout(150)
        reset = layout(page)
        assert abs(reset["sidebar"] - 300) <= 0.8, reset
        assert reset["saved"] == "300", reset
        print("PASS R4: double-click handle restores the default 300px")

        # 5) keyboard: focus + ArrowRight x3 -> 348, ArrowLeft -> 332, Home -> 300
        page.locator("#sidebar-resizer").focus()
        assert page.evaluate("() => document.activeElement && document.activeElement.id === 'sidebar-resizer'")
        page.keyboard.press("ArrowRight")
        page.keyboard.press("ArrowRight")
        page.keyboard.press("ArrowRight")
        k1 = layout(page)
        assert abs(k1["sidebar"] - 348) <= 0.8, k1
        page.keyboard.press("ArrowLeft")
        k2 = layout(page)
        assert abs(k2["sidebar"] - 332) <= 0.8, k2
        page.keyboard.press("Home")
        k3 = layout(page)
        assert abs(k3["sidebar"] - 300) <= 0.8, k3
        print("PASS R5: keyboard arrows resize by 16px and Home resets")

        # 6) clamp to min 240 and max 520 (viewport 1440 -> main keeps >=420)
        drag_handle(page, -800)
        min_state = layout(page)
        assert abs(min_state["sidebar"] - 240) <= 0.8, min_state
        drag_handle(page, 1500)
        max_state = layout(page)
        assert abs(max_state["sidebar"] - 520) <= 0.8, max_state
        assert max_state["mainWidth"] >= 420 - 0.8, max_state
        print("PASS R6: drag is clamped to 240px minimum and 520px maximum")

        # 7) smaller desktop window: desired width clamps so main keeps 420px; mobile hides handle
        page.set_viewport_size({"width": 920, "height": 800})
        page.wait_for_timeout(200)
        narrow = layout(page)
        assert abs(narrow["sidebar"] - 500) <= 1.0, narrow
        assert narrow["mainWidth"] >= 420 - 1, narrow
        page.set_viewport_size({"width": 1440, "height": 960})
        page.wait_for_timeout(200)
        wide_again = layout(page)
        assert abs(wide_again["sidebar"] - 520) <= 1.0, wide_again

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)
        mobile = layout(page)
        assert mobile["display"] == "none", mobile
        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, overflow
        page.click("#menu-btn")
        page.wait_for_function("() => document.body.classList.contains('sidebar-open')")
        page.click("#sidebar-close-btn")
        page.wait_for_function("() => !document.body.classList.contains('sidebar-open')")
        print("PASS R7: width respects minimum main area when window shrinks; mobile drawer hides the divider")

        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS R8: no browser errors during resize interactions")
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
