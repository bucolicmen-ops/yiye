import os
import tempfile
import unittest
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="yiye-test-")
os.environ["LLM_API_KEY"] = ""
os.environ["JOB_COOLDOWN_SEC"] = "0"

from fastapi.testclient import TestClient

import app as app_module
from score import score_html

app_module.JOB_COOLDOWN_SEC = 0.0


def good_page(prompt_bits: str) -> str:
    body = (
        "<!doctype html><html><head>"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "</head><body><p>%s</p><input><button>加</button>"
        "<div draggable=\"true\"></div><script>localStorage.setItem('yiye_demo','1')</script></body></html>"
    ) % prompt_bits
    return body.replace("</body>", "<!--" + ("x" * 900) + "--></body>")


class ScoreTests(unittest.TestCase):
    def test_rewards_a_real_page(self):
        scored = score_html(good_page("项目看板优先级"), "项目看板优先级")
        self.assertGreaterEqual(scored["total"], 90)
        self.assertTrue(all(item["ok"] for item in scored["checks"]))

    def test_penalizes_external_script(self):
        html = good_page("看板").replace("<script>", '<script src="https://cdn.example/app.js"></script><script>')
        scored = score_html(html, "看板")
        external = [item for item in scored["checks"] if item["name"] == "不依赖外网"][0]
        self.assertFalse(external["ok"])
        self.assertEqual(external["points"], 0)

    def test_non_kanban_does_not_require_drag(self):
        page = (
            "<!doctype html><html><body><style>:root{--accent:#111}</style>"
            "<p>房贷</p><input><button>算</button>"
            "<script>localStorage.setItem('yiye_demo','1')</script></body></html>"
        ).replace("</body>", "<!--" + ("x" * 900) + "--></body>")
        scored = score_html(page, "一个能算房贷月供的计算器")
        names = {item["name"]: item for item in scored["checks"]}
        self.assertNotIn("支持拖拽排序", names)
        self.assertIn("有主色变量", names)
        self.assertTrue(names["有主色变量"]["ok"])

    def test_static_page_does_not_pass_the_minimum(self):
        from score import meets_minimum

        page = "<!doctype html><html><body><p>只有一段说明</p></body></html>" + ("x" * 900)
        self.assertFalse(meets_minimum(score_html(page, "项目看板")))

    def test_extract_html_prefers_the_document_fence(self):
        from llm import extract_html

        text = "```\n先解释一下\n```\n```html\n<!DOCTYPE html><html><body>页面</body></html>\n```"
        extracted = extract_html(text)
        self.assertIn("<body>页面</body>", extracted)
        self.assertNotIn("先解释", extracted)

    def test_truncated_output_retries_with_higher_budget(self):
        from unittest.mock import patch

        import llm

        calls = []

        def fake_chat(system, user, temperature, max_tokens):
            calls.append(max_tokens)
            if len(calls) == 1:
                raise llm.TruncatedOutput("模型输出被截断")
            return "<!DOCTYPE html><html><body><p>ok</p></body></html>"

        with patch.object(llm, "_chat", side_effect=fake_chat):
            page = llm.generate_html("看板", "yiye_demo", "交互优先", 0.7)
        self.assertIn("<body>", page)
        self.assertEqual(calls, [12288, 16384])

    def test_revise_truncation_retries_with_smaller_context(self):
        from unittest.mock import patch

        import llm

        calls = []

        def fake_chat(system, user, temperature, max_tokens):
            calls.append((max_tokens, "已压缩" in system, len(user)))
            if len(calls) < 3:
                raise llm.TruncatedOutput("模型输出被截断")
            return "<!DOCTYPE html><html><body><input><button>ok</button></body></html>"

        with patch.object(llm, "_chat", side_effect=fake_chat):
            page = llm.revise_html("看板", "x" * 50000, "把主色换成蓝色", "yiye_demo")
        self.assertIn("<button>", page)
        self.assertEqual(len(calls), 3)
        self.assertTrue(calls[1][1])
        self.assertLess(calls[2][2], calls[0][2])


class AppTests(unittest.TestCase):
    def setUp(self):
        app_module.JOB_COOLDOWN_SEC = 0.0
        app_module._last_job_at.clear()
        app_module._migrated_workspaces.clear()
        self.client = TestClient(app_module.app)
        opened = self.client.post("/api/workspace")
        self.assertEqual(opened.status_code, 200)
        self.workspace_id = opened.json()["workspace_id"]

    def test_page_blurb_is_a_summary(self):
        prompt = "我要一个带优先级、截止日、拖拽排序的项目看板"
        created = self.client.post("/api/projects", json={"prompt": prompt})
        project_id = created.json()["id"]
        raced = self.client.post("/api/projects/%s/generate" % project_id)
        self.assertEqual(raced.status_code, 200)
        version_id = raced.json()["active_version_id"]
        page = self.client.get("/api/projects/%s/versions/%s/raw" % (project_id, version_id))
        self.assertEqual(page.status_code, 200)
        self.assertIn('class="brief">可拖拽项目看板</p>', page.text)
        self.assertNotIn('class="brief">%s</p>' % prompt, page.text)

    def test_same_prompt_stays_one_project(self):
        prompt = "我要一个带优先级、截止日、拖拽排序的项目看板"
        first = self.client.post("/api/projects", json={"prompt": prompt})
        second = self.client.post("/api/projects", json={"prompt": "  " + prompt + "  "})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.json()["id"], first.json()["id"])
        self.assertEqual(first.json()["title"], "可拖拽项目看板")
        again = self.client.post("/api/projects", json={"prompt": prompt})
        self.client.post("/api/projects/%s/generate" % again.json()["id"])
        listed = self.client.get("/api/projects")
        same = [item for item in listed.json()["projects"] if item["prompt"] == prompt or prompt in item["prompt"]]
        self.assertEqual(len([item for item in listed.json()["projects"] if item["id"] == first.json()["id"]]), 1)
        self.assertEqual(same[0]["title"], "可拖拽项目看板")

    def test_rename_and_delete_project(self):
        created = self.client.post(
            "/api/projects",
            json={"prompt": "一个能算房贷月供的计算器，带提前还款对比"},
        )
        project_id = created.json()["id"]
        renamed = self.client.patch("/api/projects/%s" % project_id, json={"title": "我的月供表"})
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["title"], "我的月供表")
        listed = self.client.get("/api/projects")
        self.assertEqual(
            [item["title"] for item in listed.json()["projects"] if item["id"] == project_id],
            ["我的月供表"],
        )
        deleted = self.client.delete("/api/projects/%s" % project_id)
        self.assertEqual(deleted.status_code, 200)
        after = self.client.get("/api/projects")
        self.assertFalse(any(item["id"] == project_id for item in after.json()["projects"]))

    def test_workspace_is_stable_for_the_same_browser(self):
        again = self.client.post("/api/workspace")
        self.assertEqual(again.json()["workspace_id"], self.workspace_id)

    def test_bootstrap_returns_config_projects_and_optional_project(self):
        created = self.client.post("/api/projects", json={"prompt": "我要一个项目看板启动"})
        self.assertEqual(created.status_code, 200)
        project_id = created.json()["id"]
        generated = self.client.post("/api/projects/%s/generate" % project_id)
        self.assertEqual(generated.status_code, 200)
        version_id = generated.json()["active_version_id"]

        cold = TestClient(app_module.app)
        opened = cold.post("/api/bootstrap", json={"project_id": project_id})
        self.assertEqual(opened.status_code, 200)
        payload = opened.json()
        self.assertIn("workspace_id", payload)
        self.assertIn("config", payload)
        self.assertIn("llm_configured", payload["config"])
        self.assertEqual(payload["projects"], [])
        self.assertIsNone(payload["project"])

        warm = self.client.post("/api/bootstrap", json={"project_id": project_id})
        self.assertEqual(warm.status_code, 200)
        data = warm.json()
        self.assertEqual(data["workspace_id"], self.workspace_id)
        self.assertTrue(any(item["id"] == project_id for item in data["projects"]))
        self.assertIsNotNone(data["project"])
        self.assertEqual(data["project"]["id"], project_id)
        self.assertEqual(data["project"]["active_version_id"], version_id)

        assets_dir = app_module.DIST / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        asset_path = assets_dir / "boot-cache-check.js"
        asset_path.write_text("window.__yiye=1", encoding="utf-8")
        try:
            asset = self.client.get("/assets/boot-cache-check.js")
            self.assertEqual(asset.status_code, 200)
            self.assertEqual(asset.headers.get("cache-control"), "public, max-age=31536000, immutable")
            index = self.client.get("/")
            self.assertEqual(index.status_code, 200)
            self.assertEqual(index.headers.get("cache-control"), "no-cache")
            head = self.client.head("/assets/boot-cache-check.js")
            self.assertEqual(head.status_code, 200)
            missing = self.client.post("/api/does-not-exist", json={})
            self.assertEqual(missing.status_code, 404)
            self.assertEqual(missing.json()["detail"], "没有这个接口")
        finally:
            if asset_path.exists():
                asset_path.unlink()

    def test_generate_persists_and_stays_inside_the_workspace(self):
        created = self.client.post(
            "/api/projects",
            json={"prompt": "我要一个带优先级、截止日、拖拽排序的项目看板 <script>alert(1)</script>"},
        )
        self.assertEqual(created.status_code, 200)
        project_id = created.json()["id"]
        brief = [item for item in created.json()["messages"] if item["author"] == "mike"]
        self.assertEqual(len(brief), 1)
        self.assertEqual(brief[0]["payload"]["audience"], "用看板跟任务的人")
        self.assertIn("卡片能拖拽排序", brief[0]["payload"]["preferences"])
        generated = self.client.post("/api/projects/%s/generate" % project_id)
        self.assertEqual(generated.status_code, 200, generated.text)
        body = generated.json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(len(body["versions"]), 2)
        self.assertTrue(all(item["provider"] == "mock" for item in body["versions"]))
        self.assertTrue(all(item["source"] == "race" for item in body["versions"]))
        self.assertEqual(len({item["batch_id"] for item in body["versions"]}), 1)
        self.assertEqual({item["lane"] for item in body["versions"]}, {"A", "B"})
        made = [item for item in body["versions"] if item["id"] == body["active_version_id"]][0]
        self.assertIn("看板", made["label"])
        self.assertTrue(made["share_token"])
        steps = [item for item in body["messages"] if item["kind"] == "steps"]
        names = [step["name"] for step in steps[-1]["payload"]["steps"]]
        self.assertGreaterEqual(len(names), 6)
        self.assertIn("拆成两路方案", names)
        self.assertIn("打分择优", names)
        self.assertIn("检查能否点击", names)
        self.assertTrue(any("两个版本" in item["content"] for item in body["messages"]))

        chosen = made["id"]
        chosen_row = made
        guest = TestClient(app_module.app)
        shared = guest.get("/s/" + chosen_row["share_token"])
        self.assertEqual(shared.status_code, 200)
        self.assertIn("localStorage", shared.text)
        self.assertIn("Content-Security-Policy", shared.headers)
        self.assertEqual(guest.get("/s/missing-token").status_code, 404)
        self.assertEqual(
            guest.get("/api/projects/%s/versions/%s/raw" % (project_id, chosen)).status_code,
            401,
        )

        raw = self.client.get("/api/projects/%s/versions/%s/raw" % (project_id, chosen))
        self.assertEqual(raw.status_code, 200)
        self.assertIn("localStorage", raw.text)
        self.assertIn("draggable", raw.text)
        self.assertIn('class="brief">可拖拽项目看板</p>', raw.text)
        self.assertNotIn("<script>alert(1)", raw.text)
        self.assertNotIn("alert(1)", raw.text)

        downloaded = self.client.get("/api/projects/%s/versions/%s/download" % (project_id, chosen))
        self.assertIn("attachment;", downloaded.headers["content-disposition"])
        self.assertEqual(downloaded.text, raw.text)

        stranger = TestClient(app_module.app)
        self.assertEqual(stranger.get("/api/projects/%s" % project_id).status_code, 401)

        token = self.client.cookies.get("yiye_session")
        same_browser = TestClient(app_module.app)
        same_browser.cookies.set("yiye_session", token)
        reopened = same_browser.get("/api/projects/%s" % project_id)
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(reopened.json()["active_version_id"], chosen)

    def test_other_prompts_render_their_own_pages(self):
        home = self._generate("给一位全栈工程师做个人主页，技能有 React、TypeScript 和 FastAPI")
        self.assertIn("个人主页", home)
        loan = self._generate("一个能算房贷月供的计算器，带提前还款对比")
        self.assertIn("房贷月供", loan)
        self.assertIn("每月额外还款", loan)
        other = self._generate("帮我做一个番茄钟")
        self.assertIn("番茄钟", other)
        self.assertNotIn("项目看板", other)

    def test_iterate_can_recolor_without_a_model(self):
        project_id, version_id = self._ready("我要一个带优先级和截止日的项目看板")
        denied = self.client.post(
            "/api/projects/%s/iterate" % project_id,
            json={"instruction": "加一个日历视图"},
        )
        self.assertEqual(denied.status_code, 400)

        changed = self.client.post(
            "/api/projects/%s/iterate" % project_id,
            json={"instruction": "把主色换成蓝色"},
        )
        self.assertEqual(changed.status_code, 200, changed.text)
        active = changed.json()["active_version_id"]
        self.assertNotEqual(active, version_id)
        active_row = [item for item in changed.json()["versions"] if item["id"] == active][0]
        self.assertIn("蓝", active_row["label"])
        self.assertTrue(active_row["share_token"])
        edited = [item for item in changed.json()["messages"] if item["kind"] == "steps"]
        names = [step["name"] for step in edited[-1]["payload"]["steps"]]
        self.assertGreaterEqual(len(names), 6)
        self.assertIn("更新样式令牌", names)
        self.assertIn("检查能否点击", names)
        self.assertNotEqual(edited[-1]["content"], "已按修改意见生成新版本。")
        self.assertIn("蓝", edited[-1]["content"])
        self.assertIn("预览", edited[-1]["content"])
        raw = self.client.get("/api/projects/%s/versions/%s/raw" % (project_id, active))
        self.assertIn("--accent: #1d4ed8", raw.text)
        restored = self.client.post(
            "/api/projects/%s/select" % project_id,
            json={"version_id": version_id},
        )
        self.assertEqual(restored.json()["active_version_id"], version_id)

    def test_model_outage_falls_back_to_mock_pages(self):
        os.environ["LLM_API_KEY"] = "sk-test-not-real"
        os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9"
        os.environ["LLM_TIMEOUT"] = "1"
        try:
            created = self.client.post("/api/projects", json={"prompt": "我要一个项目看板"})
            generated = self.client.post("/api/projects/%s/generate" % created.json()["id"])
            self.assertEqual(generated.status_code, 200, generated.text)
            body = generated.json()
            self.assertEqual(body["status"], "ready")
            self.assertEqual(len(body["versions"]), 2)
            self.assertTrue(all(item["provider"] == "mock" for item in body["versions"]))
            self.assertTrue(all(item["source"] == "race" for item in body["versions"]))
            self.assertTrue(any("失败" in item["content"] for item in body["messages"]))
        finally:
            os.environ["LLM_API_KEY"] = ""

    def test_generate_rejects_concurrent_jobs(self):
        created = self.client.post("/api/projects", json={"prompt": "我要一个项目看板并发锁"})
        project_id = created.json()["id"]
        self.assertTrue(app_module.db.try_begin_generating(project_id))
        again = self.client.post("/api/projects/%s/generate" % project_id)
        self.assertEqual(again.status_code, 409)

    def test_job_cooldown_returns_429(self):
        created = self.client.post("/api/projects", json={"prompt": "我要一个项目看板限流"})
        project_id = created.json()["id"]
        first = self.client.post("/api/projects/%s/generate" % project_id)
        self.assertEqual(first.status_code, 200, first.text)
        app_module.JOB_COOLDOWN_SEC = 30.0
        second = self.client.post(
            "/api/projects/%s/iterate" % project_id,
            json={"instruction": "把主色换成蓝色"},
        )
        self.assertEqual(second.status_code, 429)
        app_module.JOB_COOLDOWN_SEC = 0.0
        app_module._last_job_at.clear()

    def test_merge_duplicate_keeps_messages(self):
        import db as db_module

        prompt = "合并重复项目时保留对话"
        first = self.client.post("/api/projects", json={"prompt": prompt})
        first_id = first.json()["id"]
        self.client.post("/api/projects/%s/generate" % first_id)
        # Force a duplicate row then merge
        second_id = db_module.create_project(self.workspace_id, "重复", prompt)
        db_module.add_message(second_id, "assistant", "来自重复项目", author="alex", kind="text")
        before = len(db_module.list_messages(first_id))
        db_module.merge_duplicate_projects(self.workspace_id)
        after = db_module.list_messages(first_id)
        self.assertTrue(any(row["content"] == "来自重复项目" for row in after))
        self.assertGreaterEqual(len(after), before + 1)
        self.assertIsNone(db_module.get_project(self.workspace_id, second_id))

    def test_preview_csp_present_and_sandbox_documented(self):
        project_id, version_id = self._ready("我要一个带优先级的项目看板")
        raw = self.client.get("/api/projects/%s/versions/%s/raw" % (project_id, version_id))
        self.assertIn("Content-Security-Policy", raw.headers)
        self.assertIn("default-src 'none'", raw.headers["Content-Security-Policy"])
        frame = (
            Path(__file__).resolve().parent.parent
            / "frontend"
            / "src"
            / "components"
            / "Frame.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn('sandbox="allow-scripts allow-forms"', frame)
        self.assertNotIn("allow-same-origin", frame)
        self.assertIn("yiye-storage", frame)
        self.assertIn("__INITIAL__", frame)
        self.assertIn("srcDoc", frame)

    def _generate(self, prompt: str) -> str:
        created = self.client.post("/api/projects", json={"prompt": prompt})
        self.assertEqual(created.status_code, 200, created.text)
        project_id = created.json()["id"]
        generated = self.client.post("/api/projects/%s/generate" % project_id)
        self.assertEqual(generated.status_code, 200, generated.text)
        version_id = generated.json()["active_version_id"]
        raw = self.client.get("/api/projects/%s/versions/%s/raw" % (project_id, version_id))
        self.assertEqual(raw.status_code, 200)
        return raw.text

    def _ready(self, prompt: str):
        created = self.client.post("/api/projects", json={"prompt": prompt})
        project_id = created.json()["id"]
        generated = self.client.post("/api/projects/%s/generate" % project_id)
        version_id = generated.json()["active_version_id"]
        selected = self.client.post(
            "/api/projects/%s/select" % project_id,
            json={"version_id": version_id},
        )
        self.assertEqual(selected.status_code, 200)
        return project_id, version_id


if __name__ == "__main__":
    unittest.main()
