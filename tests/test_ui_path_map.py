"""Playwright coverage for the path-only sidebar and the full-tree panel at scale.

Seeds temporary databases directly with 41-question and 401-question trees so the
real profile database is never touched.
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import threading
import uuid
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


def seed_sibling_tree(db_path: Path, root_text: str, children: list[str]) -> str:
    """Insert one root question plus assistant/user pairs for each child branch."""
    tree_id = uuid.uuid4().hex
    stamp = chat_app.now_iso()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO trees(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (tree_id, chat_app.clean_title(root_text), stamp, stamp),
        )
        root_user = uuid.uuid4().hex
        root_assistant = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (root_user, tree_id, None, "user", root_text, "[]", stamp),
        )
        conn.execute(
            "INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (root_assistant, tree_id, root_user, "assistant", f"关于「{root_text}」的回答", "[]", stamp),
        )
        for child in children:
            child_user = uuid.uuid4().hex
            child_assistant = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (child_user, tree_id, root_assistant, "user", child, "[]", stamp),
            )
            conn.execute(
                "INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (child_assistant, tree_id, child_user, "assistant", f"关于「{child}」的回答", "[]", stamp),
            )
        conn.commit()
    finally:
        conn.close()
    return tree_id


def branch_label(i: int) -> str:
    return f"这是一个用来测试全图长标题显示的兄弟分支问题，方便区分同级，编号 {i:02d}"


def path_labels(page: Page) -> list[str]:
    return page.locator(".path-node .path-label").all_inner_texts()


def path_list_height(page: Page) -> int:
    return page.evaluate(
        "() => Math.round(document.querySelector('#tree-map .path-list')?.getBoundingClientRect().height || 0)"
    )


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    db_path = Path(temp_dir.name) / "ui_path_map.db"
    mock_server, mock_thread, _mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, db_path)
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

        root_text = "四十一问根问题"
        labels = [branch_label(i) for i in range(1, 41)]
        seed_sibling_tree(db_path, root_text, labels)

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
        page.wait_for_selector(".path-node")
        page.wait_for_timeout(250)

        # ---------------------------------------------------------------
        # 41 questions, 2 path levels: sidebar renders only 2 rows.
        # ---------------------------------------------------------------
        assert page.locator("#tree-map").get_attribute("data-total-questions") == "41"
        assert page.locator("#tree-map").get_attribute("data-path-depth") == "2"
        assert page.locator(".path-row").count() == 2
        assert path_labels(page) == [root_text, labels[-1]], path_labels(page)
        assert "编号 01" not in page.inner_text("#tree-map")
        assert "编号 02" not in page.inner_text("#tree-map")
        assert page.locator(".path-single").count() == 1
        row2 = page.locator(".path-row").nth(1)
        assert row2.locator(".path-branch-btn").inner_text().strip() == "40 / 40"
        assert path_list_height(page) < 140, path_list_height(page)
        assert "41 个问题 · 2 层" in page.inner_text("#tree-meta")
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "16-path-view-41-nodes.png"))
        print("PASS P1: 41-question tree shows only the 2-level current path; sidebar height stays small")

        # ---------------------------------------------------------------
        # Branch index opens sibling switcher on demand; 40 siblings are not always in the sidebar.
        # ---------------------------------------------------------------
        row2.locator(".path-branch-btn").click()
        page.wait_for_selector(".sibling-panel")
        siblings = page.locator(".sibling-item")
        assert siblings.count() == 40
        assert "编号 01" in siblings.nth(0).inner_text()
        assert "编号 40" in siblings.nth(39).inner_text()
        assert siblings.nth(0).locator(".sibling-label-tail").inner_text().strip().endswith("01")
        assert siblings.nth(39).locator(".sibling-label-tail").inner_text().strip().endswith("40")
        assert "active" in (siblings.nth(39).get_attribute("class") or "")
        assert row2.locator(".path-branch-btn").get_attribute("aria-expanded") == "true"
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS / "17-sibling-switcher-40.png"))

        # Switching to sibling 05 changes the whole current path; the switcher closes.
        siblings.nth(4).click()
        page.wait_for_function(
            "(expected) => document.querySelector('.path-node.active .path-label')?.textContent === expected",
            arg=labels[4],
        )
        assert path_labels(page) == [root_text, labels[4]]
        assert page.locator(".sibling-panel").count() == 0
        assert page.locator(".path-row").nth(1).locator(".path-branch-btn").inner_text().strip() == "5 / 40"
        assert page.locator(".msg.user").count() == 2
        assert page.locator(".msg.user").nth(1).inner_text() == labels[4]
        assert "编号 05" in page.inner_text("#conversation")
        assert "编号 40" not in page.inner_text("#conversation")
        assert path_list_height(page) < 140
        print("PASS P2: 2 / 5-style index opens the sibling switcher on demand and switches the path")

        # ---------------------------------------------------------------
        # Full map shows all 41 questions horizontally; root left, children right.
        # ---------------------------------------------------------------
        page.click("#open-full-map-btn")
        page.wait_for_selector("#full-map:not([hidden])")
        page.wait_for_timeout(350)
        nodes = page.locator(".full-map-node[data-node-id]")
        assert nodes.count() == 41
        assert page.locator("#full-map-links path").count() == 40
        geometry = page.evaluate(
            """() => Array.from(document.querySelectorAll('.full-map-node[data-node-id]')).map((el) => ({
                label: el.querySelector('.full-node-label').textContent,
                left: parseFloat(el.style.left), top: parseFloat(el.style.top), width: parseFloat(el.style.width)
            }))"""
        )
        root_box = next(item for item in geometry if item["label"] == root_text)
        child_boxes = [item for item in geometry if item["label"] != root_text]
        assert len(child_boxes) == 40
        assert all(item["left"] > root_box["left"] for item in child_boxes)
        assert len({round(item["left"]) for item in child_boxes}) == 1
        assert min(item["top"] for item in child_boxes) < root_box["top"] < max(item["top"] for item in child_boxes)
        assert all(item["width"] == 264 for item in geometry)
        active_label = page.locator(".full-map-node.active .full-node-label").inner_text()
        assert active_label == labels[4]
        assert page.locator(".full-map-node[data-node-id] .full-node-label").filter(has_text="编号 05").count() == 1
        zoom_text = page.inner_text("#full-map-zoom-label")
        assert zoom_text.endswith("%") and int(zoom_text[:-1]) < 100, zoom_text
        assert int(zoom_text[:-1]) >= 50, "large trees should open at a readable scale around the active branch"
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS / "18-full-map-41-nodes.png"))
        print("PASS P3: full map lays out all 41 questions left-to-right, root at left, long titles in 264px cards")

        # Click a node in the full map: panel closes and path navigates there.
        page.locator(".full-map-node[data-node-id]").filter(has_text="编号 17").click()
        page.wait_for_selector("#full-map", state="hidden")
        page.wait_for_function(
            "(expected) => document.querySelector('.path-node.active .path-label')?.textContent === expected",
            arg=labels[16],
        )
        assert path_labels(page) == [root_text, labels[16]]
        assert page.locator(".path-row").nth(1).locator(".path-branch-btn").inner_text().strip() == "17 / 40"
        assert page.locator(".msg.user").nth(1).inner_text() == labels[16]

        page.click("#open-full-map-btn")
        page.wait_for_selector("#full-map:not([hidden])")
        page.wait_for_timeout(250)
        page.locator(".full-map-node[data-node-id]").filter(has_text=root_text).first.click()
        page.wait_for_selector("#full-map", state="hidden")
        page.wait_for_function("() => document.querySelectorAll('.msg.user').length === 1")
        assert path_labels(page) == [root_text]
        assert page.locator(".path-row").count() == 1
        print("PASS P4: clicking a node in the full map closes it and navigates the chat to that branch")

        # ---------------------------------------------------------------
        # 401-question tree (root + 400 siblings): sidebar still 2 rows; full map handles all.
        # ---------------------------------------------------------------
        root_400 = "四百个兄弟分支的根问题"
        labels_400 = [f"兄弟分支 {i:03d}：用于验证大量节点时侧栏仍然只显示当前路径" for i in range(1, 401)]
        seed_sibling_tree(db_path, root_400, labels_400)
        page.reload(wait_until="networkidle")
        page.wait_for_function("() => document.querySelector('#tree-map')?.dataset.totalQuestions === '401'")
        page.wait_for_selector(".path-node")
        assert page.locator(".path-row").count() == 2
        assert path_labels(page) == [root_400, labels_400[-1]]
        assert page.locator(".path-row").nth(1).locator(".path-branch-btn").inner_text().strip() == "400 / 400"
        assert path_list_height(page) < 140, path_list_height(page)
        assert "401 个问题 · 2 层" in page.inner_text("#tree-meta")

        page.click("#open-full-map-btn")
        page.wait_for_selector("#full-map:not([hidden])")
        page.wait_for_timeout(500)
        assert page.locator(".full-map-node[data-node-id]").count() == 401
        assert page.locator("#full-map-links path").count() == 400
        stage_height = page.evaluate("() => parseFloat(document.querySelector('#full-map-stage').style.height)")
        assert stage_height > 50000, stage_height
        assert page.locator(".full-map-node.summary-node").count() == 0
        page.keyboard.press("Escape")
        page.wait_for_selector("#full-map", state="hidden")
        print("PASS P5: 401-question tree still shows 2 sidebar rows; full map renders all 401 nodes and 400 links")

        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS P6: no browser errors for large trees")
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
