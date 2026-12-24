"""Playwright UI smoke test for 问枝.

Runs the real page in headless Chrome against a local mock OpenAI-compatible
provider. No real API key is used or needed.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import app as chat_app  # noqa: E402
import mock_llm  # noqa: E402


from test_ui_support import CHROME  # noqa: E402
SHOTS = ROOT / "screenshots"


def wait_idle_and_nodes(page: Page, count: int, timeout: int = 15000) -> None:
    page.wait_for_function(
        "(n) => document.querySelector('#tree-map')?.dataset.totalQuestions === String(n) && "
        "!document.querySelector('#composer').classList.contains('is-busy')",
        arg=count,
        timeout=timeout,
    )


def assert_no_tools(payload: dict) -> None:
    for forbidden in ("tools", "functions", "tool_choice"):
        assert forbidden not in payload, f"request leaked {forbidden}: {list(payload)}"


def clean_screenshot(page: Page, name: str) -> None:
    """Wait for entry animations and dismiss transient toasts before capturing."""
    page.evaluate("() => document.querySelectorAll('.toast').forEach((el) => el.click())")
    page.wait_for_timeout(560)
    page.screenshot(path=str(SHOTS / name))


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui.db")
    app_thread = threading.Thread(target=app_server.serve_forever, daemon=True)
    app_thread.start()
    base_url = app_server.base_url
    console_errors: list[str] = []
    page_errors: list[str] = []
    pw = None
    browser = None
    try:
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

        # 1. 首次打开：没有本地 Key -> 自动弹出设置；填 mock 地址并测试、保存。
        page.goto(base_url + "/", wait_until="networkidle")
        page.wait_for_selector("#settings-modal:not([hidden])", timeout=6000)
        page.fill("#settings-base-url", mock_url)
        page.fill("#settings-model", "mock-flash")
        page.fill("#settings-api-key", "test-key")
        page.click("#settings-test-btn")
        page.wait_for_function(
            "() => (document.querySelector('#settings-feedback').textContent || '').includes('连接成功')",
            timeout=6000,
        )
        feedback = page.inner_text("#settings-feedback")
        assert "mock-flash" in feedback and "mock-pro" in feedback, feedback
        page.click("#settings-save-btn")
        page.wait_for_selector("#settings-modal", state="hidden", timeout=6000)
        page.wait_for_function(
            "() => (document.querySelector('#model-chip-text').textContent || '').includes('mock-flash · 已就绪')",
            timeout=5000,
        )
        assert page.locator("#setup-banner").is_hidden()
        assert page.locator("#welcome").is_visible()
        clean_screenshot(page, "01-welcome.png")
        print("PASS 1: first-run settings modal, connection test, save")

        # 2. 根问题：一条普通聊天响应 + 3 条候选追问建议。
        root_question = "研究主题：城市热岛效应"
        page.fill("#composer-input", root_question)
        page.press("#composer-input", "Enter")
        wait_idle_and_nodes(page, 1)
        root_answer = page.locator(".msg.assistant").nth(0)
        assert root_answer.locator(".md").inner_text().find(f"关于「{root_question}」的回答") >= 0
        assert root_answer.locator(".suggestion-chip").count() == 3
        assert root_answer.locator(".branch-here-btn").inner_text().strip() == "从这里自己问"
        assert page.locator(".msg.user").count() == 1
        assert page.locator(".path-row").count() == 1
        assert page.locator(".msg.assistant.pending-msg").count() == 0
        root_payload = mock.requests[-1]
        assert_no_tools(root_payload)
        assert [m["role"] for m in root_payload["messages"]] == ["system", "user"]
        assert root_payload["messages"][-1]["content"] == root_question
        clean_screenshot(page, "02-root-answer.png")
        print("PASS 2: root question/answer, suggestions, no tools in payload")

        # 3. 点击第一条建议 -> 只在被点的建议上长出一条子分支。
        root_answer.locator(".suggestion-chip").filter(has_text="深挖一：机制细节").click()
        wait_idle_and_nodes(page, 2)
        assert page.locator(".msg.user").count() == 2
        assert page.locator(".msg.assistant:not(.pending-msg)").count() == 2
        second_answer = page.locator(".msg.assistant:not(.pending-msg)").nth(1)
        assert "关于「深挖一：机制细节」的回答" in second_answer.locator(".md").inner_text()
        assert second_answer.locator(".suggestion-chip").count() == 1
        assert "再往下：复杂度分析" in second_answer.locator(".suggestion-chip").inner_text()
        payload_a = mock.requests[-1]
        assert_no_tools(payload_a)
        assert [m["role"] for m in payload_a["messages"]] == ["system", "user", "assistant", "user"]
        assert payload_a["messages"][-1]["content"] == "深挖一：机制细节"
        print("PASS 3: clicking a suggestion creates one child branch")

        # 4. 回到根回答，手动从它 "另起一问" -> 兄弟分支；不包含第一条分支的上下文。
        root_answer = page.locator(".msg.assistant").nth(0)
        root_answer.locator(".branch-here-btn").click()
        page.wait_for_selector("#reply-target:not([hidden])", timeout=3000)
        assert "将从这条回答分叉" in page.inner_text("#reply-target-text")
        assert "is-branch-source" in (page.locator(".msg.assistant").nth(0).get_attribute("class") or "")
        manual_question = "换个角度：如果增加植被覆盖会怎样？"
        page.fill("#composer-input", manual_question)
        page.press("#composer-input", "Enter")
        wait_idle_and_nodes(page, 3)
        # 注意：根回答下面的候选建议里仍然显示「深挖一：机制细节」这个按钮文字，
        # 所以只检查真正的消息正文（用户气泡 + 助手回答），不检查建议按钮。
        current_body = "\n".join(page.locator(".msg.user, .msg.assistant .md").all_inner_texts())
        assert manual_question in current_body
        assert "深挖一：机制细节" not in current_body
        assert "关于「深挖一：机制细节」的回答" not in current_body
        assert page.locator(".msg.assistant .md").count() == 2
        assert page.locator(".msg.user").count() == 2
        assert "如果增加植被覆盖" in page.locator(".path-node.active .path-label").inner_text()
        payload_manual = mock.requests[-1]
        assert_no_tools(payload_manual)
        assert len(payload_manual["messages"]) == 4
        joined_manual = json.dumps(payload_manual["messages"], ensure_ascii=False)
        assert manual_question in joined_manual
        assert "深挖一：机制细节" not in joined_manual
        assert payload_manual["messages"][-1]["content"] == manual_question
        clean_screenshot(page, "03-branching.png")
        print("PASS 4: branch from an older answer, sibling context isolation")

        # 5. 点击分支地图里的根节点 -> 回到根路径，建议仍然在；点击第二条建议 -> 第三条分支。
        page.locator(".path-node").filter(has_text=root_question).first.click()
        page.wait_for_function("() => document.querySelectorAll('.msg.assistant:not(.pending-msg)').length === 1")
        assert page.locator(".msg.assistant").nth(0).locator(".suggestion-chip").count() == 3
        page.locator(".msg.assistant").nth(0).locator(".suggestion-chip").filter(has_text="换个角度：应用场景").click()
        wait_idle_and_nodes(page, 4)
        assert "应用场景" in page.locator(".path-node.active .path-label").inner_text()
        body_after_b = "\n".join(page.locator(".msg.user, .msg.assistant .md").all_inner_texts())
        assert manual_question not in body_after_b
        assert "深挖一：机制细节" not in body_after_b
        assert "应用场景" in body_after_b
        joined_b = json.dumps(mock.requests[-1]["messages"], ensure_ascii=False)
        assert "应用场景" in joined_b
        assert manual_question not in joined_b
        assert "深挖一：机制细节" not in joined_b
        request_count = len(mock.requests)

        # 5b. 重复点击已经长成的那条建议 -> 直接跳转，不再调用模型、不再新建节点。
        page.locator(".path-node").filter(has_text=root_question).first.click()
        page.wait_for_function("() => document.querySelectorAll('.msg.assistant:not(.pending-msg)').length === 1")
        page.locator(".msg.assistant").nth(0).locator(".suggestion-chip").filter(has_text="换个角度：应用场景").click()
        page.wait_for_function("() => document.querySelector('#tree-map')?.dataset.totalQuestions === '4'")
        assert len(mock.requests) == request_count, "clicking an existing suggestion must not call the model again"
        assert "应用场景" in page.locator(".path-node.active .path-label").inner_text()
        print("PASS 5: tree navigation, branching again, existing suggestion does not duplicate")

        # 6. 不想要建议时可以自己另起一问；模型返回 0 条建议时界面不显示建议。
        page.locator(".path-node").filter(has_text=root_question).first.click()
        page.wait_for_function("() => document.querySelectorAll('.msg.assistant:not(.pending-msg)').length === 1")
        page.locator(".msg.assistant").nth(0).locator(".branch-here-btn").click()
        quiet_question = "这条不需要继续分支，直接说明即可"
        page.fill("#composer-input", quiet_question)
        page.press("#composer-input", "Enter")
        wait_idle_and_nodes(page, 5)
        last_answer = page.locator(".msg.assistant:not(.pending-msg)").last
        assert last_answer.locator(".suggestion-chip").count() == 0
        assert last_answer.locator(".branch-here-btn").inner_text().strip() == "从这里另起一问"
        assert quiet_question in page.inner_text("#conversation")
        print("PASS 6: zero follow-up suggestions render cleanly")

        # 7. 在第一条分支下面继续线性追问：只带自己的祖先链。
        page.click("#open-full-map-btn")
        page.wait_for_selector("#full-map:not([hidden])")
        page.locator(".full-map-node").filter(has_text="深挖一：机制细节").first.click()
        page.wait_for_selector("#full-map", state="hidden")
        page.wait_for_function(
            "() => document.querySelectorAll('.msg.assistant:not(.pending-msg)').length === 2"
        )
        page.locator(".msg.assistant").nth(1).locator(".suggestion-chip").filter(has_text="再往下：复杂度分析").click()
        wait_idle_and_nodes(page, 6)
        assert page.locator(".msg.assistant:not(.pending-msg)").count() == 3
        chain_payload = mock.requests[-1]
        assert_no_tools(chain_payload)
        assert [m["role"] for m in chain_payload["messages"]] == [
            "system", "user", "assistant", "user", "assistant", "user",
        ]
        joined_chain = json.dumps(chain_payload["messages"], ensure_ascii=False)
        assert "深挖一：机制细节" in joined_chain
        assert "再往下：复杂度分析" in joined_chain
        assert manual_question not in joined_chain
        assert quiet_question not in joined_chain
        # 根问题下面现在有 4 个孩子：当前路径第二层显示它在同级中的位置 1 / 4。
        assert "复杂度分析" in page.locator(".path-node.active .path-label").inner_text()
        assert page.locator(".path-row").nth(1).locator(".path-branch-btn").inner_text().strip() == "1 / 4"
        page.click("#open-full-map-btn")
        page.wait_for_selector("#full-map:not([hidden])")
        page.wait_for_timeout(450)
        clean_screenshot(page, "04-deep-tree.png")
        page.keyboard.press("Escape")
        page.wait_for_selector("#full-map", state="hidden")
        print("PASS 7: linear chain under a child, context still isolated, path shows branch index and full map shows 4 branches")

        # 8. 重开设置：Key 不以明文回填，环境变量/已保存状态以提示显示。
        page.click("#model-chip")
        page.wait_for_selector("#settings-modal:not([hidden])")
        assert page.input_value("#settings-api-key") == ""
        assert "已保存" in page.get_attribute("#settings-api-key", "placeholder")
        assert page.locator("#settings-clear-key-btn").is_visible()
        page.keyboard.press("Escape")
        page.wait_for_selector("#settings-modal", state="hidden")
        print("PASS 8: settings never echoes the stored key")

        # 9. 新的对话树：切换到草稿欢迎页，发送后出现第二棵树，互不串内容。
        page.click("#new-tree-btn")
        page.wait_for_selector("#welcome:not([hidden])")
        assert page.locator(".path-row").count() == 0
        page.fill("#composer-input", "第二棵树：为什么会有四季？")
        page.press("#composer-input", "Enter")
        wait_idle_and_nodes(page, 1)
        assert page.locator("#tree-select option").count() == 2
        text_second_tree = page.inner_text("#conversation")
        assert "第二棵树：为什么会有四季？" in text_second_tree
        assert root_question not in text_second_tree
        assert page.locator(".msg.assistant .md").count() == 1
        assert "关于「第二棵树：为什么会有四季？」的回答" in page.locator(".msg.assistant .md").first.inner_text()
        second_payload = mock.requests[-1]
        assert [m["role"] for m in second_payload["messages"]] == ["system", "user"]
        assert second_payload["messages"][-1]["content"] == "第二棵树：为什么会有四季？"
        print("PASS 9: new tree starts independently, no leaked context")

        # 10. 移动端：窄屏没有横向溢出，侧栏可用汉堡按钮打开。
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, f"mobile horizontal overflow: {overflow}px"
        assert page.locator("#menu-btn").is_visible()
        page.click("#menu-btn")
        page.wait_for_function("() => document.body.classList.contains('sidebar-open')")
        assert "第二棵树" in page.locator(".path-node").first.inner_text()
        clean_screenshot(page, "05-mobile.png")
        page.click("#sidebar-close-btn")
        page.wait_for_function("() => !document.body.classList.contains('sidebar-open')")
        print("PASS 10: mobile layout has no horizontal overflow and drawer opens")

        # 11. 所有发给模型的请求都没有工具；数量恰好等于用户提问的次数 + 0 次重复点击。
        for payload in mock.requests:
            assert_no_tools(payload)
        # 根(1) + 建议1(1) + 手动分支(1) + 建议2(1) + 0建议分支(1) + 深挖(1) + 第二棵树(1) = 7 次
        assert len(mock.requests) == 7, f"unexpected request count: {len(mock.requests)}"
        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS 11: 7 user turns -> 7 requests, no tools, no browser errors")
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
