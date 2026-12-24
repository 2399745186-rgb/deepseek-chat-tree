"""Playwright coverage for path navigation, full-map view, rename, delete and chain folding.

Uses a local mock model and a temporary database; never touches the real profile DB.
"""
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


def wait_idle_nodes(page: Page, count: int, timeout: int = 15000) -> None:
    page.wait_for_function(
        "(n) => document.querySelector('#tree-map')?.dataset.totalQuestions === String(n) && "
        "!document.querySelector('#composer').classList.contains('is-busy')",
        arg=count,
        timeout=timeout,
    )


def send(page: Page, text: str) -> None:
    page.fill("#composer-input", text)
    page.press("#composer-input", "Enter")


def path_labels(page: Page) -> list[str]:
    return page.locator(".path-node .path-label").all_inner_texts()


def row_for(page: Page, label: str):
    return page.locator(".path-row").filter(has_text=label).first


def open_menu(page: Page, label: str) -> None:
    row_for(page, label).locator(".tree-more-btn").click()
    page.wait_for_selector("#node-menu:not([hidden])", timeout=3000)


def close_menu(page: Page) -> None:
    page.keyboard.press("Escape")
    page.wait_for_selector("#node-menu", state="hidden", timeout=3000)


def open_full_map(page: Page) -> None:
    page.click("#open-full-map-btn")
    page.wait_for_selector("#full-map:not([hidden])")
    page.wait_for_timeout(280)


def close_full_map(page: Page) -> None:
    page.keyboard.press("Escape")
    page.wait_for_selector("#full-map", state="hidden")


def clean_shot(page: Page, name: str, keep_menu: bool = False) -> None:
    if not keep_menu:
        page.evaluate("() => document.querySelectorAll('.toast').forEach((el) => el.click())")
        page.keyboard.press("Escape")  # close any stale popover, harmless if none
    page.wait_for_timeout(560)
    page.screenshot(path=str(SHOTS / name))


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_features.db")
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

        # ---------------------------------------------------------------
        # Build a pure 5-node linear chain: root -> 链1 -> 链2 -> 链3 -> 链4
        # ---------------------------------------------------------------
        root_q = "长链根问题"
        send(page, root_q)
        wait_idle_nodes(page, 1)
        for index in range(1, 5):
            send(page, f"链{index}")
            wait_idle_nodes(page, index + 1)
        assert path_labels(page) == [root_q, "链1", "链2", "链3", "链4"], path_labels(page)
        assert page.locator(".path-row").count() == 5
        assert page.locator(".path-branch-btn").count() == 0
        assert page.locator(".path-single").count() == 5
        assert page.locator("#tree-map").get_attribute("data-total-questions") == "5"
        requests_before = len(mock.requests)
        print("PASS F1: 5-node linear chain; sidebar renders one row per path level with 1 / 1 markers")

        # ---------------------------------------------------------------
        # 1) Path view shows only the current path; full map is horizontal and zoomable/pannable.
        # ---------------------------------------------------------------
        open_full_map(page)
        assert page.locator(".full-map-node[data-node-id]").count() == 5
        assert page.locator("#full-map-links path").count() == 4
        layout = page.evaluate(
            """() => {
              const stage = document.querySelector('#full-map-stage').getBoundingClientRect();
              return Array.from(document.querySelectorAll('.full-map-node[data-node-id]')).map((el) => {
                const r = el.getBoundingClientRect();
                return { label: el.querySelector('.full-node-label').textContent, x: r.left - stage.left, y: r.top - stage.top };
              });
            }"""
        )
        xs = [round(item["x"]) for item in layout]
        assert xs == sorted(xs), layout
        assert len(set(xs)) == 5, "a linear chain should place each question in its own column"
        assert layout[0]["label"] == root_q

        zoom_before = page.inner_text("#full-map-zoom-label")
        transform_before = page.evaluate("() => document.querySelector('#full-map-stage').style.transform")
        page.click("#full-map-zoom-in-btn")
        assert page.inner_text("#full-map-zoom-label") != zoom_before
        page.mouse.move(700, 520)
        page.mouse.wheel(0, -240)
        page.wait_for_timeout(100)
        assert page.evaluate("() => document.querySelector('#full-map-stage').style.transform") != transform_before
        viewport = page.locator("#full-map-viewport").bounding_box()
        assert viewport
        drag_x = viewport["x"] + viewport["width"] - 100
        drag_y = viewport["y"] + viewport["height"] - 100
        transform_zoomed = page.evaluate("() => document.querySelector('#full-map-stage').style.transform")
        page.mouse.move(drag_x, drag_y)
        page.mouse.down()
        page.mouse.move(drag_x - 130, drag_y - 60, steps=8)
        page.mouse.up()
        page.wait_for_timeout(100)
        assert page.evaluate("() => document.querySelector('#full-map-stage').style.transform") != transform_zoomed
        page.click("#full-map-fit-btn")
        page.wait_for_timeout(100)
        page.screenshot(path=str(SHOTS / "06-full-map-linear-chain.png"))
        close_full_map(page)
        assert page.locator(".path-row").count() == 5
        assert page.evaluate("() => document.activeElement && document.activeElement.id") == "open-full-map-btn"
        print("PASS F2: sidebar stays path-only; full map lays out left-to-right and supports zoom, wheel, drag, fit, Esc")

        # ---------------------------------------------------------------
        # 2) Full-map long-chain folding: summary + endpoint, expand, persistence, restore
        # ---------------------------------------------------------------
        open_full_map(page)
        assert page.get_attribute("#fold-chains-btn", "aria-pressed") == "false"
        page.click("#fold-chains-btn")
        page.wait_for_function("() => document.querySelectorAll('.full-map-node[data-node-id]').length === 2")
        assert page.get_attribute("#fold-chains-btn", "aria-pressed") == "true"
        visible = page.locator(".full-map-node[data-node-id] .full-node-label").all_inner_texts()
        assert visible == [root_q, "链4"], visible
        summary = page.locator(".full-map-node.summary-node")
        assert summary.count() == 1
        assert "中间 3 个问题" in summary.inner_text()
        summary.click()
        page.wait_for_function("() => document.querySelectorAll('.full-map-node[data-node-id]').length === 5")
        assert page.locator(".full-map-node.summary-node").count() == 0
        assert page.locator(".full-map-node[data-node-id] .full-node-label").all_inner_texts() == [
            root_q, "链1", "链2", "链3", "链4",
        ]
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".path-node")
        assert path_labels(page) == [root_q, "链1", "链2", "链3", "链4"]
        open_full_map(page)
        assert page.get_attribute("#fold-chains-btn", "aria-pressed") == "true"
        assert page.locator(".full-map-node[data-node-id]").count() == 5
        page.click("#fold-chains-btn")
        page.wait_for_function("() => document.querySelectorAll('.full-map-node[data-node-id]').length === 5")
        assert page.get_attribute("#fold-chains-btn", "aria-pressed") == "false"
        page.click("#fold-chains-btn")
        page.wait_for_function("() => document.querySelectorAll('.full-map-node[data-node-id]').length === 2")
        assert page.locator(".full-map-node.summary-node").count() == 1
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "07-full-map-folded-chain.png"))
        close_full_map(page)
        print("PASS F3: full-map fold-long-chains folds a unary chain to a summary, expands, persists, and restores")

        # ---------------------------------------------------------------
        # 3) Rename a middle node: Enter saves; cancel via Escape; original question text untouched
        # ---------------------------------------------------------------
        open_menu(page, "链1")
        assert page.inner_text("#node-menu-rename-text") == "重命名"
        assert page.inner_text("#node-menu-delete-text") == "删除这一支"
        page.click("#node-menu-rename")
        page.wait_for_selector(".tree-rename-input")
        assert page.input_value(".tree-rename-input") == ""
        assert "链1" in page.get_attribute(".tree-rename-input", "placeholder")
        page.fill(".tree-rename-input", "阶段一：文献综述")
        page.press(".tree-rename-input", "Enter")
        page.wait_for_function(
            "() => Array.from(document.querySelectorAll('.path-node .path-label')).some((el) => el.textContent === '阶段一：文献综述')"
        )
        assert page.locator(".tree-rename-input").count() == 0
        assert len(mock.requests) == requests_before, "renaming must not call the model"
        assert path_labels(page) == [root_q, "阶段一：文献综述", "链2", "链3", "链4"]
        assert page.locator(".msg.user").nth(1).inner_text() == "链1"

        open_menu(page, "链2")
        page.click("#node-menu-rename")
        page.wait_for_selector(".tree-rename-input")
        page.fill(".tree-rename-input", "不应保存的名称")
        page.press(".tree-rename-input", "Escape")
        page.wait_for_function("() => !document.querySelector('.tree-rename-input')")
        assert "不应保存的名称" not in page.locator("#tree-map").inner_text()
        assert "链2" in path_labels(page)

        open_menu(page, root_q)
        assert page.inner_text("#node-menu-delete-text") == "删除整棵树"
        page.click("#node-menu-rename")
        page.wait_for_selector(".tree-rename-input")
        page.fill(".tree-rename-input", "研究路线图（改名）")
        page.press(".tree-rename-input", "Enter")
        page.wait_for_function("() => document.querySelector('#tree-title').textContent === '研究路线图（改名）'")
        assert page.locator("#tree-select option:checked").inner_text() == "研究路线图（改名）"
        assert path_labels(page)[0] == "研究路线图（改名）"
        assert page.locator(".msg.user").first.inner_text() == root_q
        print("PASS F4: inline rename saves/cancels, is display-only, and root rename syncs tree title")

        # ---------------------------------------------------------------
        # 4) Sibling switching via 2 / 2, then delete a middle branch (with its child) and a leaf.
        # ---------------------------------------------------------------
        page.click("#new-tree-btn")
        page.wait_for_selector("#welcome:not([hidden])")
        send(page, "删除测试根问题")
        wait_idle_nodes(page, 1)
        send(page, "分支甲")
        wait_idle_nodes(page, 2)
        send(page, "甲继续")
        wait_idle_nodes(page, 3)
        # 回到根回答（它在当前路径上），再开一个兄弟分支「分支乙」
        page.locator(".path-node").filter(has_text="删除测试根问题").first.click()
        page.wait_for_function("() => document.querySelectorAll('.msg.assistant:not(.pending-msg)').length === 1")
        send(page, "分支乙")
        wait_idle_nodes(page, 4)
        assert path_labels(page) == ["删除测试根问题", "分支乙"], path_labels(page)
        assert page.locator(".path-row").count() == 2
        assert page.locator(".path-branch-btn").count() == 1
        branch_btn = row_for(page, "分支乙").locator(".path-branch-btn")
        assert branch_btn.inner_text().strip() == "2 / 2"

        # 点 2 / 2 才展开同级切换，列出 2 个兄弟分支，当前项高亮
        branch_btn.click()
        page.wait_for_selector(".sibling-panel")
        siblings = page.locator(".sibling-item")
        assert siblings.count() == 2
        assert "分支甲" in siblings.nth(0).inner_text() and "分支乙" in siblings.nth(1).inner_text()
        assert "active" in (siblings.nth(1).get_attribute("class") or "")
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS / "08-sibling-switcher.png"))

        # 切到兄弟分支「分支甲」：侧栏路径随之改变，切换面板收起
        siblings.nth(0).click()
        page.wait_for_function(
            "() => Array.from(document.querySelectorAll('.path-node .path-label')).map((el) => el.textContent).join('|') === '删除测试根问题|分支甲'"
        )
        assert page.locator(".sibling-panel").count() == 0
        assert page.locator(".msg.assistant:not(.pending-msg)").count() == 2
        assert "甲继续" not in page.inner_text("#conversation")
        requests_before_delete = len(mock.requests)

        open_menu(page, "分支甲")
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "09-node-menu.png"))
        assert page.locator("#node-menu").is_visible()
        assert page.inner_text("#node-menu-delete-text") == "删除这一支"
        dialogs: list[tuple[str, str]] = []
        page.once("dialog", lambda dialog: (dialogs.append((dialog.type, dialog.message)), dialog.dismiss()))
        page.click("#node-menu-delete")
        page.wait_for_timeout(250)
        assert len(dialogs) == 1 and dialogs[0][0] == "confirm", dialogs
        assert "分支甲" in dialogs[0][1] and "甲继续" not in dialogs[0][1], dialogs[0][1]
        assert "2 个问题和它们的回答" in dialogs[0][1], dialogs[0][1]
        assert page.locator("#tree-map").get_attribute("data-total-questions") == "4"
        assert path_labels(page) == ["删除测试根问题", "分支甲"]

        dialogs.clear()
        open_menu(page, "分支甲")
        page.once("dialog", lambda dialog: (dialogs.append((dialog.type, dialog.message)), dialog.accept()))
        page.click("#node-menu-delete")
        page.wait_for_function("() => document.querySelector('#tree-map')?.dataset.totalQuestions === '2'")
        page.wait_for_function("() => document.querySelectorAll('.path-row').length === 1")
        page.wait_for_timeout(200)
        assert len(dialogs) == 1 and dialogs[0][0] == "confirm"
        assert path_labels(page) == ["删除测试根问题"], path_labels(page)
        assert len(mock.requests) == requests_before_delete, "deleting must not call the model"
        body_after_delete = "\n".join(page.locator(".msg.user, .msg.assistant .md").all_inner_texts())
        assert "分支甲" not in body_after_delete and "甲继续" not in body_after_delete
        success_toasts = page.locator(".toast.success").all_inner_texts()
        assert any("2 个问题" in text and "4 条消息" in text for text in success_toasts), success_toasts

        # 删除后「分支乙」仍在全图里；从全图点它跳回该分支
        open_full_map(page)
        assert page.locator(".full-map-node[data-node-id]").count() == 2
        assert page.locator(".full-map-node[data-node-id] .full-node-label").all_inner_texts() == [
            "删除测试根问题", "分支乙",
        ]
        page.locator(".full-map-node[data-node-id]").filter(has_text="分支乙").click()
        page.wait_for_selector("#full-map", state="hidden")
        page.wait_for_function("() => document.querySelectorAll('.msg.user').length === 2")
        assert path_labels(page) == ["删除测试根问题", "分支乙"]
        body_after_delete = "\n".join(page.locator(".msg.user, .msg.assistant .md").all_inner_texts())
        assert "分支乙" in body_after_delete
        assert "分支甲" not in body_after_delete and "甲继续" not in body_after_delete
        print("PASS F5: sibling switcher lists siblings on demand; deleting a mid-branch keeps its sibling and context")

        open_menu(page, "分支乙")
        page.once("dialog", lambda dialog: dialog.accept())
        page.click("#node-menu-delete")
        page.wait_for_function("() => document.querySelector('#tree-map')?.dataset.totalQuestions === '1'")
        page.wait_for_function("() => document.querySelectorAll('.msg.user').length === 1")
        assert page.locator(".msg.user").first.inner_text() == "删除测试根问题"
        assert page.locator(".msg.assistant .md").count() == 1
        assert path_labels(page) == ["删除测试根问题"]
        print("PASS F6: deleting the currently viewed branch falls back to its parent answer")

        open_menu(page, "删除测试根问题")
        assert page.inner_text("#node-menu-delete-text") == "删除整棵树"
        close_menu(page)

        assert len(mock.requests) == requests_before_delete
        for payload in mock.requests:
            for forbidden in ("tools", "functions", "tool_choice"):
                assert forbidden not in payload
        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS F7: no browser errors, no model calls during rename/delete/collapse, still zero tools")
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
