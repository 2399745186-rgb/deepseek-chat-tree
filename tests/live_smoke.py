"""可选的真实 API 验证（会花费极少量 DeepSeek Flash tokens）。

前提：最终版服务已经运行（默认 http://127.0.0.1:8765），且 API Key 能从环境变量读取。
运行：python tests/live_smoke.py
脚本只创建一棵以「用一句话解释什么是分形…」开头的测试树，并在结束时删除自己创建的树。
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))
from test_ui_support import CHROME  # noqa: E402

BASE = os.environ.get("CHAT_TREE_URL", "http://127.0.0.1:8765").rstrip("/")
OUT = ROOT / "screenshots"
ROOT_QUESTION = "用一句话解释什么是分形，并给出一个追问建议。"
MANUAL_QUESTION = "再用一个生活中的比喻说明分形，控制在两句话内。"


def wait_for(page, js: str, timeout: int = 90000) -> None:
    page.wait_for_function(js, timeout=timeout)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    before = {tree["id"] for tree in requests.get(BASE + "/api/trees", timeout=10).json()["trees"]}
    created: set[str] = set()
    errors: list[str] = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=CHROME,
                headless=True,
                args=["--no-sandbox", "--disable-gpu", "--hide-scrollbars"],
            )
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 960}, locale="zh-CN")
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(BASE + "/", wait_until="networkidle")
                page.wait_for_selector("#composer-input")
                if page.locator("#welcome").is_hidden():
                    page.click("#new-tree-btn")
                    page.wait_for_selector("#welcome:not([hidden])")
                page.wait_for_timeout(450)
                assert page.locator("#setup-banner").is_hidden(), "环境变量里的 API Key 应该已被识别"
                assert page.locator("#settings-modal").is_hidden(), "已配置 Key 时不应自动弹设置"
                chip = page.inner_text("#model-chip-text")
                assert "deepseek-flash" in chip and "已就绪" in chip, chip
                page.screenshot(path=str(OUT / "live-welcome.png"))
                print("LIVE 1:", chip, "| env key detected")

                page.fill("#composer-input", ROOT_QUESTION)
                page.press("#composer-input", "Enter")
                wait_for(
                    page,
                    "() => document.querySelector('#tree-map')?.dataset.totalQuestions === '1' && "
                    "!document.querySelector('#composer').classList.contains('is-busy')",
                )
                created = {t["id"] for t in requests.get(BASE + "/api/trees", timeout=10).json()["trees"]} - before
                page.wait_for_timeout(600)
                answer = page.locator(".msg.assistant .md").last.inner_text()
                chips = page.locator(".msg.assistant .suggestion-chip")
                assert len(answer) > 20
                assert chips.count() >= 1, "这个提示词下真实模型应给出至少一条追问建议"
                print("LIVE 2: answer chars:", len(answer), "| suggestions:", chips.count())
                page.screenshot(path=str(OUT / "live-01-real-answer.png"))

                # 真实模型偶尔无视 JSON 外壳、直接返回 Markdown；这种分支已经没有建议，仍应成功显示回答。
                # 如果有建议，就点击第一条；否则手动从根回答分叉，继续验证真实 API 的分支。
                if chips.count() >= 1:
                    suggestion = chips.first.inner_text().strip()
                    started = time.time()
                    chips.first.click()
                    wait_for(
                        page,
                        "() => {"
                        "const n = document.querySelector('#tree-map')?.dataset.totalQuestions;"
                        "const busy = document.querySelector('#composer').classList.contains('is-busy');"
                        "const err = Array.from(document.querySelectorAll('.toast.error')).length > 0;"
                        "return (!busy && n === '2') || err; }",
                    )
                    assert page.locator(".toast.error").count() == 0, page.locator(".toast.error").all_inner_texts()
                    print("LIVE 3: suggestion branch answered in", round(time.time() - started, 1), "s")
                else:
                    page.locator(".msg.assistant").first.locator(".branch-here-btn").click()
                    page.fill("#composer-input", "更直观地解释一下")
                    page.press("#composer-input", "Enter")
                    wait_for(
                        page,
                        "() => document.querySelector('#tree-map')?.dataset.totalQuestions === '2' && "
                        "!document.querySelector('#composer').classList.contains('is-busy')",
                    )
                    print("LIVE 3: model returned plain Markdown (no suggestions); manual branch still works")
                page.wait_for_timeout(600)
                branch_answer = page.locator(".msg.assistant .md").last.inner_text()
                assert len(branch_answer) > 20
                assert page.locator(".path-row").count() == 2
                assert page.locator(".msg.user").count() == 2
                assert page.locator(".msg.assistant:not(.pending-msg)").count() == 2

                # 回到根节点，从根回答手动另起一个兄弟分支。
                page.locator(".path-node").first.click()
                wait_for(page, "() => document.querySelectorAll('.msg.assistant:not(.pending-msg)').length === 1")
                page.locator(".msg.assistant").first.locator(".branch-here-btn").click()
                page.fill("#composer-input", MANUAL_QUESTION)
                page.press("#composer-input", "Enter")
                wait_for(
                        page,
                        "() => {"
                        "const n = document.querySelector('#tree-map')?.dataset.totalQuestions;"
                        "const busy = document.querySelector('#composer').classList.contains('is-busy');"
                        "const err = Array.from(document.querySelectorAll('.toast.error')).length > 0;"
                        "return (!busy && n === '3') || err; }",
                )
                assert page.locator(".toast.error").count() == 0, page.locator(".toast.error").all_inner_texts()
                page.wait_for_timeout(700)
                sibling_answer = page.locator(".msg.assistant .md").last.inner_text()
                assert len(sibling_answer) > 10
                assert page.locator(".msg.user").count() == 2
                assert MANUAL_QUESTION in page.locator(".msg.user").nth(1).inner_text()
                assert page.locator(".msg.assistant:not(.pending-msg)").count() == 2
                assert page.locator(".path-row").nth(1).locator(".path-branch-btn").inner_text().strip() == "2 / 2"
                page.locator(".toast").evaluate_all("els => els.forEach(el => el.click())")
                page.wait_for_timeout(420)
                page.screenshot(path=str(OUT / "live-02-real-branches.png"))
                print("LIVE 4: sibling branch answered | answers chars:", len(branch_answer), len(sibling_answer))

                page.click("#model-chip")
                page.wait_for_selector("#settings-modal:not([hidden])")
                assert page.input_value("#settings-api-key") == ""
                assert "环境变量" in page.inner_text("#api-key-help")
                page.keyboard.press("Escape")
                page.wait_for_selector("#settings-modal", state="hidden")
                print("LIVE 5: settings modal shows env source and does not echo key")
                assert not errors, f"browser errors: {errors}"
            finally:
                browser.close()

        assert len(created) == 1, f"expected exactly one created tree, got {created}"
        tree_id = next(iter(created))
        detail = requests.get(BASE + f"/api/trees/{tree_id}", timeout=10).json()["tree"]
        assert len(detail["nodes"]) == 6 and detail["question_count"] == 3
        print("LIVE 6: stored tree has", len(detail["nodes"]), "nodes /", detail["question_count"], "questions")
        print("LIVE: all real-API checks passed.")
    finally:
        # 只删除本次脚本新建的树，绝不动用户已有的对话。
        for tid in created:
            try:
                if tid not in before:
                    requests.delete(BASE + f"/api/trees/{tid}", timeout=10)
            except requests.RequestException:
                pass


if __name__ == "__main__":
    main()
