from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import io
import wave
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import app as chat_app  # noqa: E402
import mock_llm  # noqa: E402


class ParserTests(unittest.TestCase):
    def test_parses_fenced_json_and_dedupes_suggestions(self) -> None:
        raw = '```json\n{"answer": "正文\\n\\n第二段", "follow_ups": ["追问一", "追问一", " 追问二 "]} \n```'
        answer, follow_ups = chat_app.parse_assistant_output(raw)
        self.assertEqual(answer, "正文\n\n第二段")
        self.assertEqual(follow_ups, ["追问一", "追问二"])

    def test_accepts_zero_suggestions(self) -> None:
        answer, follow_ups = chat_app.parse_assistant_output('{"answer":"讲清楚了。","follow_ups":[]}')
        self.assertEqual(answer, "讲清楚了。")
        self.assertEqual(follow_ups, [])

    def test_plain_text_falls_back_without_suggestions(self) -> None:
        answer, follow_ups = chat_app.parse_assistant_output("直接给出的一段 Markdown **回答**")
        self.assertEqual(answer, "直接给出的一段 Markdown **回答**")
        self.assertEqual(follow_ups, [])

    def test_direct_markdown_starting_with_latex_braces_is_not_mistaken_for_json(self) -> None:
        raw = "     \n\n{\\log 4}{\\log 3} \\approx 1.2619$$\n\n它比直线“粗糙”，但并没有铺满平面。"
        answer, follow_ups = chat_app.parse_assistant_output(raw)
        self.assertEqual(answer, raw.strip())
        self.assertEqual(follow_ups, [])

    def test_json_envelope_after_thinking_text_is_recovered(self) -> None:
        raw = '先想一想：{不是 JSON 的数学式}。\n\n{"answer": "正式回答", "follow_ups": ["继续追问"]}\n结束语'
        answer, follow_ups = chat_app.parse_assistant_output(raw)
        self.assertEqual(answer, "正式回答")
        self.assertEqual(follow_ups, ["继续追问"])

    def test_truncated_json_is_a_clear_error(self) -> None:
        with self.assertRaises(chat_app.ApiError):
            chat_app.parse_assistant_output('{"answer": "没有写完')

    def test_suggestions_are_capped_and_non_strings_dropped(self) -> None:
        raw = json.dumps(
            {
                "answer": "ok",
                "follow_ups": [f"问题{i}" for i in range(30)] + [123, None, "问题0"],
            },
            ensure_ascii=False,
        )
        _answer, follow_ups = chat_app.parse_assistant_output(raw)
        self.assertEqual(len(follow_ups), chat_app.MAX_FOLLOW_UPS)
        self.assertEqual(follow_ups[0], "问题0")


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.mock_server, self.mock_thread, self.mock, self.mock_url = mock_llm.start_mock()
        self._saved_windows_user_env = chat_app._windows_user_env
        chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
        self._saved_env = {
            key: os.environ.pop(key)
            for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY")
            if key in os.environ
        }
        self.app_server = chat_app.create_server("127.0.0.1", 0, Path(self._tmp.name) / "test.db")
        self.app_thread = threading.Thread(target=self.app_server.serve_forever, daemon=True)
        self.app_thread.start()
        self.base = self.app_server.base_url

    def tearDown(self) -> None:
        self.app_server.shutdown()
        self.app_server.server_close()
        self.app_thread.join(timeout=3)
        mock_llm.stop_mock(self.mock_server, self.mock_thread)
        chat_app._windows_user_env = self._saved_windows_user_env  # type: ignore[assignment]
        os.environ.update(self._saved_env)
        self._tmp.cleanup()

    # helpers -----------------------------------------------------------

    def call(self, method: str, path: str, payload: dict | None = None, expected: int = 200) -> dict:
        response = requests.request(method, self.base + path, json=payload, timeout=15)
        self.assertEqual(
            response.status_code,
            expected,
            msg=f"{method} {path} -> {response.status_code}: {response.text[:600]}",
        )
        data = response.json()
        self.assertIsInstance(data, dict)
        return data

    def configure(self, good: bool = True) -> dict:
        return self.call(
            "PUT",
            "/api/settings",
            {"base_url": self.mock_url, "model": "mock-flash", "api_key": "test-key" if good else "bad-key"},
        )

    def ask(self, message: str, parent_id: str | None = None, expected: int = 200) -> dict:
        return self.call("POST", "/api/chat", {"parent_id": parent_id, "message": message}, expected=expected)

    # tests -------------------------------------------------------------

    def test_health_and_static_shell(self) -> None:
        health = self.call("GET", "/api/health")
        self.assertTrue(health["ok"])
        self.assertIn("deepseek_web_search", health["tools"])
        self.assertEqual(health["web_search"], "deepseek")
        self.assertEqual(health["voice_input"], "deepseek_asr")
        page = requests.get(self.base + "/", timeout=10)
        self.assertEqual(page.status_code, 200)
        self.assertIn("问枝", page.text)
        self.assertIn("/static/app.js", page.text)
        traversal = requests.get(self.base + "/static/%2e%2e/app.py", timeout=10)
        self.assertIn(traversal.status_code, (400, 403, 404))

    def test_missing_key_then_save_and_test_connection(self) -> None:
        initial = self.call("GET", "/api/settings")
        self.assertFalse(initial["api_key_set"])
        self.assertEqual(initial["model"], "deepseek-flash")
        self.assertEqual(initial["base_url"], "https://api.deepseek.com")
        self.assertEqual(initial["api_key_source"], "")

        error = self.ask("没有配置 Key 时应该失败", expected=400)
        self.assertIn("API Key", error["error"])
        self.assertEqual(len(self.mock.requests), 0)

        saved = self.configure()
        self.assertTrue(saved["api_key_set"])
        self.assertEqual(saved["api_key_source"], "saved")
        self.assertEqual(saved["base_url"], self.mock_url)
        self.assertEqual(saved["model"], "mock-flash")
        self.assertNotIn("test-key", json.dumps(saved, ensure_ascii=False))

        raw_settings = requests.get(self.base + "/api/settings", timeout=10).text
        self.assertNotIn("test-key", raw_settings)

        tested = self.call("POST", "/api/settings/test", {})
        self.assertTrue(tested["ok"])
        self.assertIn("mock-flash", tested["models"])

        # 表单里临时填写的 Key 用来测试，不会覆盖已保存的 Key。
        wrong = self.call("POST", "/api/settings/test", {"api_key": "wrong-key"}, expected=502)
        self.assertIn("API Key", wrong["error"])
        still_there = self.call("GET", "/api/settings")
        self.assertTrue(still_there["api_key_set"])

        # 留空 api_key 保存其它字段时，不丢失原 Key。
        changed = self.call("PUT", "/api/settings", {"base_url": self.mock_url, "model": "mock-pro"})
        self.assertTrue(changed["api_key_set"])
        self.assertEqual(changed["model"], "mock-pro")

        # 显式清除后回到未配置状态。
        cleared = self.call("PUT", "/api/settings", {"clear_api_key": True})
        self.assertFalse(cleared["api_key_set"])
        self.assertEqual(cleared["api_key_source"], "")

    def test_chat_branching_context_isolation_and_no_tools(self) -> None:
        self.configure()
        root_question = "研究主题：城市热岛效应"
        first = self.ask(root_question)
        self.assertEqual(first["tree"]["question_count"], 1)
        self.assertEqual(len(first["tree"]["nodes"]), 2)
        root_user_id = first["user_id"]
        root_assistant_id = first["assistant_id"]
        root_nodes = {node["id"]: node for node in first["tree"]["nodes"]}
        self.assertEqual(root_nodes[root_user_id]["role"], "user")
        self.assertIsNone(root_nodes[root_user_id]["parent_id"])
        self.assertEqual(root_nodes[root_assistant_id]["role"], "assistant")
        self.assertEqual(root_nodes[root_assistant_id]["parent_id"], root_user_id)
        self.assertEqual(len(root_nodes[root_assistant_id]["follow_ups"]), 3)
        self.assertGreater(root_nodes[root_assistant_id]["total_tokens"], 0)
        tree_id = first["tree"]["id"]

        payload = self.mock.requests[-1]
        self.assertNotIn("tools", payload)
        self.assertNotIn("functions", payload)
        self.assertNotIn("tool_choice", payload)
        self.assertEqual(payload["model"], "mock-flash")
        self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user"])
        self.assertEqual(payload["messages"][-1]["content"], root_question)

        branch_a = self.ask("深挖一：机制细节", root_assistant_id)
        self.assertEqual(len(branch_a["tree"]["nodes"]), 4)
        branch_a_user_id = branch_a["user_id"]
        branch_a_assistant_id = branch_a["assistant_id"]
        branch_a_nodes = {node["id"]: node for node in branch_a["tree"]["nodes"]}
        self.assertEqual(branch_a_nodes[branch_a_user_id]["parent_id"], root_assistant_id)
        self.assertEqual(branch_a_nodes[branch_a_assistant_id]["follow_ups"], ["再往下：复杂度分析"])

        payload_a = self.mock.requests[-1]
        self.assertEqual([m["role"] for m in payload_a["messages"]], ["system", "user", "assistant", "user"])
        self.assertEqual(payload_a["messages"][-1]["content"], "深挖一：机制细节")
        self.assertEqual(payload_a["messages"][1]["content"], root_question)
        for forbidden in ("tools", "functions", "tool_choice"):
            self.assertNotIn(forbidden, payload_a)

        # 从同一个父回答再开一条分支：它只带根路径，不能看到 A 分支。
        branch_b = self.ask("换个角度：应用场景", root_assistant_id)
        self.assertEqual(len(branch_b["tree"]["nodes"]), 6)
        payload_b = self.mock.requests[-1]
        self.assertEqual(len(payload_b["messages"]), 4)
        joined_b = json.dumps(payload_b["messages"], ensure_ascii=False)
        self.assertNotIn("深挖一：机制细节", joined_b)
        self.assertNotIn("这是 Mock 模型对第 2 个问题", joined_b)
        self.assertIn("换个角度：应用场景", joined_b)
        self.assertNotIn("tools", payload_b)

        # 在 B 下面继续线性追问，上下文包含根路径和 B，但绝不包含 A。
        branch_b_answer_id = branch_b["assistant_id"]
        deeper = self.ask("深挖一：再追一问", branch_b_answer_id)
        self.assertEqual(len(deeper["tree"]["nodes"]), 8)
        payload_deep = self.mock.requests[-1]
        self.assertEqual(
            [m["role"] for m in payload_deep["messages"]],
            ["system", "user", "assistant", "user", "assistant", "user"],
        )
        joined_deep = json.dumps(payload_deep["messages"], ensure_ascii=False)
        self.assertIn("换个角度：应用场景", joined_deep)
        self.assertIn("深挖一：再追一问", joined_deep)
        self.assertNotIn("深挖一：机制细节", joined_deep)

        # 一个用户问题只发一次 API 请求。
        self.assertEqual(len(self.mock.requests), 4)

        fetched = self.call("GET", f"/api/trees/{tree_id}")
        self.assertEqual(fetched["tree"]["question_count"], 4)
        self.assertEqual(len(fetched["tree"]["nodes"]), 8)
        listing = self.call("GET", "/api/trees")
        self.assertEqual(len(listing["trees"]), 1)
        self.assertEqual(listing["trees"][0]["question_count"], 4)

        # 建议可以为空。
        quiet = self.ask("这条不需要继续分支", branch_b_answer_id)
        quiet_nodes = {node["id"]: node for node in quiet["tree"]["nodes"]}
        self.assertEqual(quiet_nodes[quiet["assistant_id"]]["follow_ups"], [])

        # 每一枝的上下文中都没有工具定义。
        for recorded in self.mock.requests:
            for forbidden in ("tools", "functions", "tool_choice"):
                self.assertNotIn(forbidden, recorded)

        # 数据保存在磁盘上，并且 API 从不泄露 Key。
        self.assertNotIn("test-key", requests.get(self.base + f"/api/trees/{tree_id}", timeout=10).text)

    def test_new_tree_and_delete_cascade(self) -> None:
        self.configure()
        one = self.ask("第一棵树的问题")
        two = self.ask("第二棵树的问题")
        self.assertNotEqual(one["tree"]["id"], two["tree"]["id"])
        trees = self.call("GET", "/api/trees")["trees"]
        self.assertEqual(len(trees), 2)

        self.call("DELETE", f"/api/trees/{one['tree']['id']}")
        self.assertEqual(self.call("GET", "/api/trees")["trees"][0]["id"], two["tree"]["id"])
        missing = self.call("GET", f"/api/trees/{one['tree']['id']}", expected=404)
        self.assertIn("找不到", missing["error"])
        self.call("DELETE", f"/api/trees/{one['tree']['id']}", expected=404)
        with self.app_server.db.session() as conn:
            remaining = conn.execute("SELECT COUNT(*) FROM nodes WHERE tree_id = ?", (one["tree"]["id"],)).fetchone()[0]
        self.assertEqual(remaining, 0)

    def test_upstream_errors_leave_no_partial_turn(self) -> None:
        self.configure()
        self.mock.fail_next = True
        failure = self.ask("触发上游错误", expected=502)
        self.assertIn("模型服务", failure["error"])
        self.assertEqual(self.call("GET", "/api/trees")["trees"], [])
        with self.app_server.db.session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0], 0)

        self.mock.return_malformed = True
        malformed = self.ask("让模型返回坏 JSON", expected=502)
        self.assertIn("JSON", malformed["error"])
        self.assertEqual(self.call("GET", "/api/trees")["trees"], [])

        # 正常请求只包含本条路径，没有失败请求残留的节点。
        self.mock.return_malformed = False
        good = self.ask("恢复正常")
        self.assertEqual(len(good["tree"]["nodes"]), 2)
        self.assertEqual([m["role"] for m in self.mock.requests[-1]["messages"]], ["system", "user"])
        self.assertEqual(self.mock.requests[-1]["messages"][-1]["content"], "恢复正常")

        # 上游 401 映射为中文提示，不泄露 Key。
        self.configure(good=False)
        rejected = self.ask("会被拒绝的问题", expected=502)
        self.assertIn("API Key", rejected["error"])
        self.assertNotIn("bad-key", rejected["error"])

        # 指向不可达端口时给出连接错误，而不是让前端一直等待。
        self.call("PUT", "/api/settings", {"base_url": "http://127.0.0.1:1", "model": "mock-flash", "api_key": "test-key"})
        unreachable = self.ask("连不上服务", expected=502)
        self.assertIn("连接", unreachable["error"])

    def test_plain_text_model_reply_is_still_shown(self) -> None:
        self.configure()
        self.mock.force_plain_text = True
        result = self.ask("请直接回答，不要 JSON")
        assistant = next(node for node in result["tree"]["nodes"] if node["role"] == "assistant")
        self.assertEqual(assistant["content"], "这是没有 JSON 的纯文本回答，用来测试退化路径。")
        self.assertEqual(assistant["follow_ups"], [])

    def test_whitespace_only_json_mode_reply_falls_back_to_plain_mode(self) -> None:
        """Reproduces DeepSeek Flash returning whitespace content in JSON mode."""
        self.configure()
        self.mock.empty_content_in_json_mode = True
        result = self.ask("普通模式应该能回答的测试问题")
        assistant = next(node for node in result["tree"]["nodes"] if node["role"] == "assistant")
        self.assertIn("普通模式应该能回答的测试问题", assistant["content"])
        self.assertEqual(len(assistant["follow_ups"]), 3)
        self.assertEqual(len(self.mock.requests), 2, "JSON 模式空内容时应自动用普通模式重试一次")
        first, second = self.mock.requests
        self.assertIn("response_format", first)
        self.assertNotIn("response_format", second, "重试时必须去掉 response_format")
        self.assertEqual(first["messages"], second["messages"], "重试应使用同一上下文与原问题")
        for payload in self.mock.requests:
            for forbidden in ("tools", "functions", "tool_choice"):
                self.assertNotIn(forbidden, payload)

    def test_empty_content_in_both_modes_gives_friendly_error_without_partial_nodes(self) -> None:
        self.configure()
        self.mock.empty_content_always = True
        error = self.ask("两种模式都返回空白", expected=502)
        self.assertIn("没有返回可见回答", error["error"])
        self.assertEqual(self.call("GET", "/api/trees")["trees"], [])
        self.assertEqual(len(self.mock.requests), 2)
        self.assertIn("response_format", self.mock.requests[0])
        self.assertNotIn("response_format", self.mock.requests[1])

    def test_validation_errors(self) -> None:
        self.configure()
        self.call("POST", "/api/chat", {"message": "   "}, expected=400)
        self.call("POST", "/api/chat", {"parent_id": "no-such-node", "message": "问题"}, expected=404)
        self.call("PUT", "/api/settings", {"base_url": "ftp://example.com"}, expected=400)
        self.call("PUT", "/api/settings", {"model": "   "}, expected=400)
        too_long = self.call("POST", "/api/chat", {"message": "长" * 9000}, expected=400)
        self.assertIn("太长", too_long["error"])
        # 不能用 user 节点作为父节点，必须先有自己的回答。
        root = self.ask("根问题")
        bad_parent = self.ask("直接从用户问题继续", root["user_id"], expected=400)
        self.assertIn("助手回答", bad_parent["error"])

    def test_rename_is_display_only_and_updates_root_tree_title(self) -> None:
        self.configure()
        root_question = "原始的根问题：请解释城市热岛。"
        root = self.ask(root_question)
        root_user = root["user_id"]
        root_assistant = root["assistant_id"]
        tree_id = root["tree"]["id"]

        renamed = self.call("PATCH", f"/api/nodes/{root_user}", {"title": "  新的根标题\n第二行 "})
        self.assertTrue(renamed["ok"])
        self.assertEqual(renamed["node"]["title"], "新的根标题 第二行")
        self.assertEqual(renamed["node"]["content"], root_question)
        self.assertEqual(renamed["tree"]["title"], "新的根标题 第二行")
        self.assertEqual(self.call("GET", "/api/trees")["trees"][0]["title"], "新的根标题 第二行")
        self.assertEqual(self.call("GET", f"/api/trees/{tree_id}")["tree"]["title"], "新的根标题 第二行")

        child = self.ask("子问题", root_assistant)
        child_user = child["user_id"]
        child_assistant = child["assistant_id"]
        renamed_child = self.call("PATCH", f"/api/nodes/{child_user}", {"title": "阶段一 · 文献综述"})
        self.assertEqual(renamed_child["node"]["title"], "阶段一 · 文献综述")
        self.assertEqual(renamed_child["node"]["content"], "子问题")
        self.assertEqual(renamed_child["tree"]["title"], "新的根标题 第二行")

        # 自定义名称只影响显示：之后请求模型的上下文里仍然是原问题与原始追问。
        self.ask("继续追问", child_assistant)
        payload = self.mock.requests[-1]
        contents = [m["content"] for m in payload["messages"] if m["role"] in ("user", "assistant")]
        self.assertIn(root_question, contents)
        self.assertIn("子问题", contents)
        for display_only in ("新的根标题 第二行", "阶段一 · 文献综述"):
            self.assertNotIn(display_only, contents)

        reset_root = self.call("PATCH", f"/api/nodes/{root_user}", {"title": "   "})
        self.assertIsNone(reset_root["node"]["title"])
        self.assertEqual(reset_root["tree"]["title"], root_question)
        reset_child = self.call("PATCH", f"/api/nodes/{child_user}", {"title": ""})
        self.assertIsNone(reset_child["node"]["title"])

        self.call("PATCH", f"/api/nodes/{root_assistant}", {"title": "不能改回答节点"}, expected=400)
        self.call("PATCH", "/api/nodes/no-such-node", {"title": "找不到"}, expected=404)
        self.call("PATCH", f"/api/nodes/{child_user}", {"title": "长" * 61}, expected=400)
        self.call("PATCH", f"/api/nodes/{child_user}", {}, expected=400)
        self.call("PATCH", f"/api/nodes/{child_user}", {"title": 123}, expected=400)

    def test_delete_subtree_keeps_siblings_and_cascades(self) -> None:
        self.configure()
        root = self.ask("根问题：删除测试")
        root_user = root["user_id"]
        root_assistant = root["assistant_id"]
        tree_id = root["tree"]["id"]

        a = self.ask("分支甲", root_assistant)
        a_user, a_assistant = a["user_id"], a["assistant_id"]
        a1 = self.ask("甲继续", a_assistant)
        a1_user, a1_assistant = a1["user_id"], a1["assistant_id"]
        b = self.ask("分支乙", root_assistant)
        b_user, b_assistant = b["user_id"], b["assistant_id"]
        self.assertEqual(len(b["tree"]["nodes"]), 8)

        self.call("DELETE", f"/api/nodes/{root_assistant}", expected=400)
        self.call("DELETE", f"/api/nodes/{root_user}", expected=400)
        self.call("DELETE", "/api/nodes/no-such-node", expected=404)

        before_calls = len(self.mock.requests)
        deleted = self.call("DELETE", f"/api/nodes/{a_user}")
        self.assertTrue(deleted["ok"])
        self.assertEqual(deleted["deleted_questions"], 2)
        self.assertEqual(deleted["deleted_count"], 4)
        self.assertEqual(len(self.mock.requests), before_calls, "删除分支不应该调用模型")

        tree = deleted["tree"]
        ids = {node["id"] for node in tree["nodes"]}
        for removed in (a_user, a_assistant, a1_user, a1_assistant):
            self.assertNotIn(removed, ids)
        for kept in (root_user, root_assistant, b_user, b_assistant):
            self.assertIn(kept, ids)
        self.assertEqual(tree["question_count"], 2)
        self.assertEqual(len(tree["nodes"]), 4)

        # 在被保留下来的 B 分支继续追问：上下文里只有根路径和 B，没有刚删除的甲。
        self.ask("乙继续", b_assistant)
        payload = self.mock.requests[-1]
        joined = json.dumps(payload["messages"], ensure_ascii=False)
        self.assertIn("根问题：删除测试", joined)
        self.assertIn("分支乙", joined)
        self.assertNotIn("分支甲", joined)
        self.assertNotIn("甲继续", joined)
        self.assertEqual(len(self.call("GET", f"/api/trees/{tree_id}")["tree"]["nodes"]), 6)

        # 删除 B 会连它下面的「乙继续」一起删掉，只剩根问题。
        second = self.call("DELETE", f"/api/nodes/{b_user}")
        self.assertEqual(second["deleted_questions"], 2)
        self.assertEqual(second["deleted_count"], 4)
        self.assertEqual(second["tree"]["question_count"], 1)
        self.assertEqual(len(second["tree"]["nodes"]), 2)
        self.assertEqual([n["id"] for n in second["tree"]["nodes"] if n["role"] == "assistant"], [root_assistant])

    def test_thinking_and_feature_switch_settings(self) -> None:
        initial = self.call("GET", "/api/settings")
        self.assertTrue(initial["thinking_enabled"])
        self.assertEqual(initial["reasoning_effort"], "high")
        self.assertTrue(initial["web_search_enabled"])
        self.assertTrue(initial["voice_input_enabled"])

        saved = self.call(
            "PUT",
            "/api/settings",
            {
                "thinking_enabled": False,
                "reasoning_effort": "max",
                "web_search_enabled": False,
                "voice_input_enabled": False,
            },
        )
        self.assertFalse(saved["thinking_enabled"])
        self.assertEqual(saved["reasoning_effort"], "max")
        self.assertFalse(saved["web_search_enabled"])
        self.assertFalse(saved["voice_input_enabled"])
        self.assertEqual(self.call("GET", "/api/settings")["reasoning_effort"], "max")

        self.call("PUT", "/api/settings", {"thinking_enabled": "yes"}, expected=400)
        self.call("PUT", "/api/settings", {"reasoning_effort": "extreme"}, expected=400)
        self.call("PUT", "/api/settings", {"reasoning_effort": 3}, expected=400)
        self.call("PUT", "/api/settings", {"web_search_enabled": 1}, expected=400)
        self.call("PUT", "/api/settings", {"voice_input_enabled": "off"}, expected=400)
        unchanged = self.call("GET", "/api/settings")
        self.assertFalse(unchanged["thinking_enabled"])
        self.assertFalse(unchanged["web_search_enabled"])
        self.assertFalse(unchanged["voice_input_enabled"])

    def test_thinking_mode_payload_and_reasoning_storage(self) -> None:
        self.configure()
        root = self.ask("思考测试 Q1")
        payload = self.mock.requests[-1]
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertEqual(payload["reasoning_effort"], "high")
        self.assertNotIn("temperature", payload)
        self.assertIn("response_format", payload)
        self.assertNotIn("tools", payload)
        with self.app_server.db.session() as conn:
            path = chat_app._read_path(conn, root["assistant_id"])
        self.assertEqual(path[-1]["reasoning_content"], self.mock.reasoning_text)

        self.call("PUT", "/api/settings", {"thinking_enabled": False})
        child = self.ask("思考关闭 Q2", root["assistant_id"])
        payload = self.mock.requests[-1]
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertNotIn("reasoning_effort", payload)
        self.assertEqual(payload["temperature"], 0.7)

        self.call("PUT", "/api/settings", {"thinking_enabled": True, "reasoning_effort": "max"})
        self.ask("思考 max Q3", child["assistant_id"])
        payload = self.mock.requests[-1]
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertEqual(payload["reasoning_effort"], "max")

    def test_deepseek_web_search_protocol_and_sources(self) -> None:
        self.call(
            "PUT",
            "/api/settings",
            {"base_url": self.mock_url, "model": "deepseek-flash", "api_key": "test-key"},
        )
        root = self.call("POST", "/api/chat", {"message": "查一下最新消息", "web_search": True})
        payload = self.mock.requests[-1]
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertEqual(payload["tools"], [{"type": "deepseek_web_search"}])
        self.assertNotIn("response_format", payload)
        self.assertNotIn("functions", payload)
        self.assertNotIn("tool_choice", payload)
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertEqual(payload["reasoning_effort"], "high")

        assistant_node = next(node for node in root["tree"]["nodes"] if node["id"] == root["assistant_id"])
        meta = assistant_node["search_meta"]
        self.assertTrue(meta["requested"])
        self.assertTrue(meta["used"])
        self.assertEqual(meta["queries"], ["DeepSeek 联网搜索测试"])
        self.assertEqual([source["url"] for source in meta["sources"]], ["https://example.com/news", "https://example.org/guide"])
        self.assertEqual(meta["sources"][0]["title"], "示例新闻")
        self.assertEqual(meta["sources"][0]["snippet"], "这是 Mock 搜索结果的摘要。")
        self.assertEqual(meta["sources"][0]["site_name"], "Example News")
        self.assertEqual(meta["sources"][0]["published_at"], "2026-01-02T03:04:05+00:00")
        self.assertEqual(meta["citations"], [{"url": "https://example.com/news", "title": "示例新闻"}])
        self.assertEqual(root["web_search_meta"], meta)
        self.assertIn("Mock 联网搜索", assistant_node["content"])
        self.assertEqual(assistant_node["follow_ups"], [])

        # 多轮携带 tools 时，必须回传历史 assistant 的 reasoning_content 与 server_tool_calls。
        self.call("POST", "/api/chat", {"parent_id": root["assistant_id"], "message": "继续联网查", "web_search": True})
        payload = self.mock.requests[-1]
        assistant_messages = [message for message in payload["messages"] if message["role"] == "assistant"]
        self.assertEqual(len(assistant_messages), 1)
        self.assertEqual(assistant_messages[0]["reasoning_content"], self.mock.reasoning_text)
        self.assertIsInstance(assistant_messages[0].get("server_tool_calls"), list)
        self.assertEqual(
            assistant_messages[0]["server_tool_calls"][0]["calls"][0]["type"], "deepseek_web_search"
        )

        # 不携带 tools 的后续请求不需要回传 reasoning_content，也不应发送 tools。
        self.call("POST", "/api/chat", {"parent_id": root["assistant_id"], "message": "不联网继续"})
        payload = self.mock.requests[-1]
        self.assertNotIn("tools", payload)
        self.assertIn("response_format", payload)
        assistant_messages = [message for message in payload["messages"] if message["role"] == "assistant"]
        self.assertEqual(len(assistant_messages), 1)
        self.assertNotIn("reasoning_content", assistant_messages[0])

        # 模型判断无需搜索：仍保存 requested / used=false，来源为空。
        self.mock.web_search_no_use = True
        no_use = self.call("POST", "/api/chat", {"message": "这个不用搜", "web_search": True})
        node = next(node for node in no_use["tree"]["nodes"] if node["id"] == no_use["assistant_id"])
        self.assertTrue(node["search_meta"]["requested"])
        self.assertFalse(node["search_meta"]["used"])
        self.assertEqual(node["search_meta"]["sources"], [])
        self.assertEqual(node["search_meta"]["citations"], [])

        # 设置里的总开关关闭后，后端拒绝；不会调用模型。
        self.call("PUT", "/api/settings", {"web_search_enabled": False})
        before = len(self.mock.requests)
        self.call("POST", "/api/chat", {"message": "关闭后", "web_search": True}, expected=400)
        self.assertEqual(len(self.mock.requests), before)
        self.call("PUT", "/api/settings", {"web_search_enabled": True, "model": "mock-flash"})
        self.call("POST", "/api/chat", {"message": "错误模型", "web_search": True}, expected=400)
        self.call("POST", "/api/chat", {"message": "错误类型", "web_search": "yes"}, expected=400)

    def test_voice_transcription_proxy_and_validation(self) -> None:
        self.configure()
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(16000)
            wav_file.writeframes(b"\x00\x00" * 1600)
        wav_bytes = buffer.getvalue()
        self.assertGreater(len(wav_bytes), 44)

        response = requests.post(
            self.base + "/api/voice/transcribe",
            data=wav_bytes,
            headers={"Content-Type": "audio/wav"},
            timeout=15,
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["text"], self.mock.asr_text)
        self.assertEqual(data["duration_ms"], 1200)
        self.assertEqual(data["request_id"], "mock-asr-request")
        asr_request = self.mock.asr_requests[-1]
        self.assertTrue(asr_request["has_file"])
        self.assertTrue(asr_request["has_wav"])
        self.assertGreater(asr_request["size"], 44)

        before = len(self.mock.asr_requests)
        bad = requests.post(
            self.base + "/api/voice/transcribe",
            data=b"not audio",
            headers={"Content-Type": "audio/wav"},
            timeout=15,
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn("16 位 PCM WAV 或 Ogg Opus", bad.json()["error"])
        self.assertEqual(len(self.mock.asr_requests), before)

        self.call("PUT", "/api/settings", {"voice_input_enabled": False})
        disabled = requests.post(
            self.base + "/api/voice/transcribe",
            data=wav_bytes,
            headers={"Content-Type": "audio/wav"},
            timeout=15,
        )
        self.assertEqual(disabled.status_code, 400)
        self.assertIn("语音输入已在设置中关闭", disabled.json()["error"])
        self.assertEqual(len(self.mock.asr_requests), before)

        self.call("PUT", "/api/settings", {"voice_input_enabled": True, "clear_api_key": True})
        no_key = requests.post(
            self.base + "/api/voice/transcribe",
            data=wav_bytes,
            headers={"Content-Type": "audio/wav"},
            timeout=15,
        )
        self.assertEqual(no_key.status_code, 400)
        self.assertIn("API Key", no_key.json()["error"])
        self.assertEqual(len(self.mock.asr_requests), before)

    def test_compression_settings_defaults_and_validation(self) -> None:
        initial = self.call("GET", "/api/settings")
        self.assertFalse(initial["auto_compress"])
        self.assertEqual(initial["compress_threshold"], 258000)
        self.assertEqual(initial["compress_keep_recent"], 2)
        self.assertEqual(initial["compress_threshold"], chat_app.DEFAULT_COMPRESS_THRESHOLD)
        self.assertEqual(initial["compress_keep_recent"], chat_app.DEFAULT_KEEP_RECENT_TURNS)

        saved = self.call(
            "PUT",
            "/api/settings",
            {"auto_compress": True, "compress_threshold": 1234, "compress_keep_recent": 3},
        )
        self.assertTrue(saved["auto_compress"])
        self.assertEqual(saved["compress_threshold"], 1234)
        self.assertEqual(saved["compress_keep_recent"], 3)
        self.assertEqual(self.call("GET", "/api/settings")["compress_keep_recent"], 3)

        self.call("PUT", "/api/settings", {"auto_compress": "yes"}, expected=400)
        self.call("PUT", "/api/settings", {"compress_threshold": 10}, expected=400)
        self.call("PUT", "/api/settings", {"compress_threshold": 999999}, expected=400)
        self.call("PUT", "/api/settings", {"compress_threshold": "abc"}, expected=400)
        self.call("PUT", "/api/settings", {"compress_threshold": True}, expected=400)
        self.call("PUT", "/api/settings", {"compress_keep_recent": 0}, expected=400)
        self.call("PUT", "/api/settings", {"compress_keep_recent": 11}, expected=400)
        self.call("PUT", "/api/settings", {"compress_keep_recent": 1.5}, expected=400)
        unchanged = self.call("GET", "/api/settings")
        self.assertTrue(unchanged["auto_compress"])
        self.assertEqual(unchanged["compress_threshold"], 1234)
        self.assertEqual(unchanged["compress_keep_recent"], 3)

        # 边界：最小 500、最大 900000 可以保存，越界拒绝。
        self.assertEqual(self.call("PUT", "/api/settings", {"compress_threshold": 500})["compress_threshold"], 500)
        self.assertEqual(
            self.call("PUT", "/api/settings", {"compress_threshold": 900000})["compress_threshold"], 900000
        )
        self.call("PUT", "/api/settings", {"compress_threshold": 900001}, expected=400)
        self.assertEqual(self.call("GET", "/api/settings")["compress_threshold"], 900000)

    def test_manual_checkpoint_branch_inheritance_and_restore(self) -> None:
        self.configure()
        q1 = self.ask("Q1 目标：研究城市热岛")
        a1 = q1["assistant_id"]
        q2 = self.ask("Q2 已确认：样本是 2020 年数据", a1)
        a2 = q2["assistant_id"]
        q3 = self.ask("Q3 已排除：单纯相关不等于因果", a2)
        a3 = q3["assistant_id"]
        q4 = self.ask("Q4 未解决：如何识别因果？", a3)
        a4 = q4["assistant_id"]
        tree_id = q1["tree"]["id"]
        original_ids = [node["id"] for node in q4["tree"]["nodes"]]

        # 分支太短：保留 2 轮至少需要 3 轮；保留 1 轮至少需要 2 轮。
        self.call("POST", "/api/context/compress", {"parent_id": a1, "keep_recent": 1}, expected=400)
        self.call("POST", "/api/context/compress", {"parent_id": a1}, expected=400)
        self.call("POST", "/api/context/compress", {"parent_id": q1["user_id"]}, expected=400)
        self.call("POST", "/api/context/compress", {}, expected=400)

        self.mock.summary_text = "### 检查点摘要\n\n- 用户目标：研究城市热岛\n- 已排除：单纯相关不等于因果"
        before_calls = len(self.mock.requests)
        compressed = self.call("POST", "/api/context/compress", {"parent_id": a4})
        checkpoint = compressed["checkpoint"]
        self.assertEqual(len(self.mock.requests), before_calls + 1, "手动压缩应只多调用一次模型")
        self.assertEqual(checkpoint["anchor_node_id"], a2)
        self.assertEqual(checkpoint["summarized_turns"], 2)
        self.assertEqual(checkpoint["kept_recent"], 2)
        self.assertEqual(checkpoint["created_at_turn"], 4)
        self.assertEqual(checkpoint["summary"], self.mock.summary_text)
        self.assertGreater(checkpoint["total_tokens"], 0)
        self.assertEqual(len(compressed["tree"]["checkpoints"]), 1)
        self.assertEqual([node["id"] for node in compressed["tree"]["nodes"]], original_ids, "原始问答不应被改写或删除")

        summary_request = self.mock.requests[-1]
        for forbidden in ("tools", "functions", "tool_choice"):
            self.assertNotIn(forbidden, summary_request)
        summary_system = "\n".join(
            m["content"] for m in summary_request["messages"] if m["role"] == "system"
        )
        for required in ("目标与约束", "关键数据", "已经排除的方向", "尚未解决的问题", "不添加原文没有的信息"):
            self.assertIn(required, summary_system)
        summary_source = "\n".join(m["content"] for m in summary_request["messages"] if m["role"] == "user")
        for text in ("Q1 目标", "Q2 已确认"):
            self.assertIn(text, summary_source)
        for text in ("Q3 已排除", "Q4 未解决"):
            self.assertNotIn(text, summary_source)

        # 从检查点之前（A1）分叉：不受摘要影响，仍是完整原文。
        before_branch = self.ask("检查点之前的分叉", a1)
        payload = self.mock.requests[-1]
        self.assertNotIn(self.mock.summary_text, payload["messages"][0]["content"])
        self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user", "assistant", "user"])
        joined = json.dumps(payload["messages"], ensure_ascii=False)
        self.assertIn("Q1 目标", joined)
        self.assertNotIn("Q2 已确认", joined)
        self.assertEqual(before_branch["auto_compressed"], False)

        # 从检查点锚点 A2 分叉：沿用摘要，且 A2 及之前的原文不再发送。
        at_anchor = self.ask("从检查点锚点分叉", a2)
        payload = self.mock.requests[-1]
        self.assertIn(self.mock.summary_text, payload["messages"][0]["content"])
        self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user"])
        joined = json.dumps(payload["messages"], ensure_ascii=False)
        self.assertNotIn("Q1 目标", joined)
        self.assertNotIn("Q2 已确认", joined)
        self.assertIn("从检查点锚点分叉", joined)
        self.assertEqual(len(at_anchor["tree"]["checkpoints"]), 1)

        # 从检查点之后（A3）分叉：摘要 + A3 原文 + 新问题。
        after_branch = self.ask("检查点之后的分叉", a3)
        payload = self.mock.requests[-1]
        self.assertIn(self.mock.summary_text, payload["messages"][0]["content"])
        self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user", "assistant", "user"])
        user_contents = [m["content"] for m in payload["messages"] if m["role"] == "user"]
        self.assertEqual(user_contents, ["Q3 已排除：单纯相关不等于因果", "检查点之后的分叉"])
        self.assertEqual(len([m for m in payload["messages"] if m["role"] == "assistant"]), 1)
        self.assertEqual(len(after_branch["tree"]["checkpoints"]), 1)

        # 主路径继续：摘要 + 最近 2 轮原文 + 新问题。
        q5 = self.ask("Q5 继续主路径", a4)
        payload = self.mock.requests[-1]
        self.assertIn(self.mock.summary_text, payload["messages"][0]["content"])
        self.assertEqual(
            [m["role"] for m in payload["messages"]],
            ["system", "user", "assistant", "user", "assistant", "user"],
        )
        user_contents = [m["content"] for m in payload["messages"] if m["role"] == "user"]
        self.assertEqual(user_contents, ["Q3 已排除：单纯相关不等于因果", "Q4 未解决：如何识别因果？", "Q5 继续主路径"])
        self.assertEqual(len([m for m in payload["messages"] if m["role"] == "assistant"]), 2)

        # 恢复原文：移除当前路径上的检查点；原始节点一个不少。
        restored = self.call("POST", "/api/context/restore", {"parent_id": q5["assistant_id"]})
        self.assertEqual(restored["removed"], 1)
        self.assertEqual(restored["tree"]["checkpoints"], [])
        self.assertEqual(
            [node["id"] for node in restored["tree"]["nodes"] if node["id"] in original_ids], original_ids
        )
        self.ask("Q6 恢复后继续", q5["assistant_id"])
        payload = self.mock.requests[-1]
        self.assertNotIn(self.mock.summary_text, payload["messages"][0]["content"])
        joined = json.dumps(payload["messages"], ensure_ascii=False)
        for text in ("Q1 目标", "Q2 已确认", "Q3 已排除", "Q4 未解决", "Q5 继续主路径", "Q6 恢复后继续"):
            self.assertIn(text, joined)

    def test_auto_compress_threshold_cooldown_and_fallback(self) -> None:
        self.configure()
        q1 = self.ask("自动 Q1")
        q2 = self.ask("自动 Q2", q1["assistant_id"])
        q3 = self.ask("自动 Q3", q2["assistant_id"])
        a3 = q3["assistant_id"]
        parent_tokens = next(n["prompt_tokens"] for n in q3["tree"]["nodes"] if n["id"] == a3)
        self.assertGreater(parent_tokens, 0)

        # 阈值设得很低，确保上一轮 prompt_tokens 达到阈值。
        self.call(
            "PUT",
            "/api/settings",
            {"auto_compress": True, "compress_threshold": 500, "compress_keep_recent": 2},
        )
        self.mock.summary_text = "### 自动摘要\n\n- 自动压缩保留的摘要"
        before_calls = len(self.mock.requests)
        q4 = self.ask("自动 Q4", a3)
        self.assertTrue(q4["auto_compressed"])
        self.assertIsNone(q4["auto_compress_error"])
        self.assertEqual(len(self.mock.requests), before_calls + 2, "自动压缩应多调用一次摘要模型")
        summary_request, answer_request = self.mock.requests[-2:]
        summary_system = "\n".join(m["content"] for m in summary_request["messages"] if m["role"] == "system")
        self.assertIn("对话压缩助手", summary_system)
        self.assertIn(self.mock.summary_text, answer_request["messages"][0]["content"])
        self.assertEqual(
            [m["role"] for m in answer_request["messages"]],
            ["system", "user", "assistant", "user", "assistant", "user"],
        )
        user_contents = [m["content"] for m in answer_request["messages"] if m["role"] == "user"]
        self.assertEqual(user_contents, ["自动 Q2", "自动 Q3", "自动 Q4"])
        self.assertEqual(len([m for m in answer_request["messages"] if m["role"] == "assistant"]), 2)
        checkpoint = q4["tree"]["checkpoints"][0]
        self.assertEqual(checkpoint["anchor_node_id"], q1["assistant_id"])
        self.assertEqual(checkpoint["summarized_turns"], 1)
        self.assertEqual(checkpoint["kept_recent"], 2)
        self.assertEqual(checkpoint["created_at_turn"], 3)

        # 冷却：创建检查点后的 keep_recent 轮内，即使阈值仍达标也不再自动压缩。
        before_calls = len(self.mock.requests)
        q5 = self.ask("自动 Q5", q4["assistant_id"])
        self.assertFalse(q5["auto_compressed"])
        self.assertIsNone(q5["auto_compress_error"])
        self.assertEqual(len(self.mock.requests), before_calls + 1, "冷却期内不应再次调用摘要模型")
        payload = self.mock.requests[-1]
        self.assertIn(self.mock.summary_text, payload["messages"][0]["content"])

        # 冷却期结束且阈值仍达标：继续压缩到更深的检查点，并把旧摘要合并进去。
        q6 = self.ask("自动 Q6 冷却后", q5["assistant_id"])
        self.assertTrue(q6["auto_compressed"])
        self.assertEqual(len(self.mock.requests), before_calls + 3, "Q5 一次 + Q6 摘要和回答各一次")
        self.assertEqual(len(q6["tree"]["checkpoints"]), 2)
        latest_checkpoint = q6["tree"]["checkpoints"][-1]
        self.assertEqual(latest_checkpoint["anchor_node_id"], q3["assistant_id"])
        self.assertEqual(latest_checkpoint["summarized_turns"], 3)
        self.assertEqual(latest_checkpoint["created_at_turn"], 5)
        second_summary_request = self.mock.requests[-2]
        second_source = "\n".join(m["content"] for m in second_summary_request["messages"] if m["role"] == "user")
        self.assertIn("已有摘要", second_source)
        self.assertIn(self.mock.summary_text, second_source)
        self.assertTrue(second_source.split("此后新增的对话：", 1)[1].lstrip().startswith("【用户】\n自动 Q2"))
        second_answer_payload = self.mock.requests[-1]
        self.assertIn(self.mock.summary_text, second_answer_payload["messages"][0]["content"])
        second_user_contents = [m["content"] for m in second_answer_payload["messages"] if m["role"] == "user"]
        self.assertEqual(second_user_contents, ["自动 Q4", "自动 Q5", "自动 Q6 冷却后"])
        self.assertEqual(len([m for m in second_answer_payload["messages"] if m["role"] == "assistant"]), 2)

        # 自动摘要失败时退回原文继续回答，不保存检查点，也不阻塞本轮问答。
        # 另起一棵树，避免已有检查点与冷却影响回退测试。
        self.call("PUT", "/api/settings", {"auto_compress": False})
        f1 = self.ask("回退 Q1")
        f2 = self.ask("回退 Q2", f1["assistant_id"])
        f3 = self.ask("回退 Q3", f2["assistant_id"])
        self.call(
            "PUT",
            "/api/settings",
            {"auto_compress": True, "compress_threshold": 500, "compress_keep_recent": 2},
        )
        self.mock.fail_next = True
        before_calls = len(self.mock.requests)
        f4 = self.ask("回退 Q4", f3["assistant_id"])
        self.assertFalse(f4["auto_compressed"])
        self.assertTrue(f4["auto_compress_error"])
        self.assertEqual(len(self.mock.requests), before_calls + 2)
        self.assertEqual(f4["tree"]["checkpoints"], [])
        fallback_payload = self.mock.requests[-1]
        joined = json.dumps(fallback_payload["messages"], ensure_ascii=False)
        self.assertIn("回退 Q1", joined)
        self.assertIn("回退 Q2", joined)
        self.assertIn("回退 Q3", joined)
        self.assertIn("回退 Q4", joined)
        self.assertNotIn(self.mock.summary_text, joined)

    def test_checkpoint_is_removed_with_anchor_and_restore_is_path_scoped(self) -> None:
        self.configure()
        root = self.ask("删除锚点 Q1")
        a1 = root["assistant_id"]
        q2 = self.ask("删除锚点 Q2", a1)
        a2 = q2["assistant_id"]
        q3 = self.ask("删除锚点 Q3", a2)
        a3 = q3["assistant_id"]
        tree_id = root["tree"]["id"]
        compressed = self.call("POST", "/api/context/compress", {"parent_id": a3, "keep_recent": 1})
        self.assertEqual(compressed["checkpoint"]["anchor_node_id"], a2)
        self.assertEqual(len(compressed["tree"]["checkpoints"]), 1)

        # 另一条分支上单独建一个检查点；主路径恢复原文不应误删它。
        b1 = self.ask("旁支 Q1", a1)
        b2 = self.ask("旁支 Q2", b1["assistant_id"])
        b3 = self.ask("旁支 Q3", b2["assistant_id"])
        self.call("POST", "/api/context/compress", {"parent_id": b3["assistant_id"], "keep_recent": 1})
        tree = self.call("GET", f"/api/trees/{tree_id}")["tree"]
        self.assertEqual(len(tree["checkpoints"]), 2)
        anchors = {cp["anchor_node_id"] for cp in tree["checkpoints"]}
        self.assertIn(a2, anchors)
        self.assertIn(b2["assistant_id"], anchors)

        restored = self.call("POST", "/api/context/restore", {"parent_id": a3})
        self.assertEqual(restored["removed"], 1)
        self.assertEqual([cp["anchor_node_id"] for cp in restored["tree"]["checkpoints"]], [b2["assistant_id"]])

        # 删除旁支中与检查点无关的末端节点，不会影响旁支的检查点。
        deleted_tip = self.call("DELETE", f"/api/nodes/{b3['user_id']}")
        self.assertEqual(len(deleted_tip["tree"]["checkpoints"]), 1)
        self.assertEqual(deleted_tip["tree"]["checkpoints"][0]["anchor_node_id"], b2["assistant_id"])

        # 重新在主路径建检查点，再删掉锚点所在的用户节点：级联删除回答与检查点。
        again = self.call("POST", "/api/context/compress", {"parent_id": a3, "keep_recent": 1})
        self.assertEqual(again["checkpoint"]["anchor_node_id"], a2)
        deleted = self.call("DELETE", f"/api/nodes/{q2['user_id']}")
        self.assertEqual(deleted["deleted_questions"], 2)
        self.assertEqual([cp["anchor_node_id"] for cp in deleted["tree"]["checkpoints"]], [b2["assistant_id"]])
        self.assertNotIn(a2, [node["id"] for node in deleted["tree"]["nodes"]])
        self.call("POST", "/api/context/restore", {"parent_id": a3}, expected=404)

        # 删除整棵树时，挂在树上的检查点也必须一起级联删除。
        c1 = self.ask("整树删除 Q1")
        c2 = self.ask("整树删除 Q2", c1["assistant_id"])
        self.call("POST", "/api/context/compress", {"parent_id": c2["assistant_id"], "keep_recent": 1})
        c_tree = c1["tree"]["id"]
        self.call("DELETE", f"/api/trees/{c_tree}")
        with self.app_server.db.session() as conn:
            remaining = conn.execute(
                "SELECT COUNT(*) FROM context_checkpoints WHERE tree_id = ?", (c_tree,)
            ).fetchone()[0]
        self.assertEqual(remaining, 0)


class MigrationTests(unittest.TestCase):
    def test_legacy_database_without_title_column_is_upgraded_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.db"
            conn = sqlite3.connect(path)
            conn.executescript(
                """
                CREATE TABLE trees (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE nodes (
                    id TEXT PRIMARY KEY,
                    tree_id TEXT NOT NULL REFERENCES trees(id) ON DELETE CASCADE,
                    parent_id TEXT REFERENCES nodes(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    follow_ups TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, total_tokens INTEGER
                );
                INSERT INTO trees VALUES('t1', '旧树', '2026-01-01T00:00:00.000Z', '2026-01-01T00:00:01.000Z');
                INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at)
                    VALUES('u1', 't1', NULL, 'user', '旧问题：原有内容', '[]', '2026-01-01T00:00:00.000Z');
                INSERT INTO nodes(id, tree_id, parent_id, role, content, follow_ups, created_at)
                    VALUES('a1', 't1', 'u1', 'assistant', '旧回答', '[\"旧建议\"]', '2026-01-01T00:00:01.000Z');
                """
            )
            conn.commit()
            conn.close()

            db = chat_app.Database(path)
            with db.session() as check_conn:
                columns = {row["name"] for row in check_conn.execute("PRAGMA table_info(nodes)")}
                tables = {
                    row["name"]
                    for row in check_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                }
            self.assertIn("title", columns)
            self.assertIn("context_checkpoints", tables)
            old = chat_app.get_tree(db, "t1")
            self.assertIsNotNone(old)
            self.assertEqual(old["title"], "旧树")
            self.assertEqual(len(old["nodes"]), 2)
            self.assertTrue(all(node["title"] is None for node in old["nodes"]))
            self.assertEqual(old["nodes"][1]["content"], "旧回答")
            self.assertEqual(old["nodes"][1]["follow_ups"], ["旧建议"])

            renamed = chat_app.rename_node(db, "u1", "升级后的根名称")
            self.assertEqual(renamed["tree"]["title"], "升级后的根名称")
            self.assertEqual(renamed["node"]["content"], "旧问题：原有内容")
            # 再次打开不应重复迁移或丢数据。
            again = chat_app.get_tree(chat_app.Database(path), "t1")
            self.assertEqual(again["nodes"][0]["title"], "升级后的根名称")
            self.assertEqual(len(again["nodes"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
