import html
import json
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import asyncio
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

import db
import llm
import mocks
from score import meets_minimum, score_html

logger = logging.getLogger("yiye")
COOKIE = "yiye_session"
DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src data:; font-src data:; connect-src 'none'; form-action 'none'; "
    "base-uri 'none'; frame-ancestors 'self'"
)
JOB_COOLDOWN_SEC = float(os.environ.get("JOB_COOLDOWN_SEC", "2"))
_migrated_workspaces: set = set()
_last_job_at: dict = {}


def load_dotenv() -> None:
    path = Path(__file__).resolve().parent.parent / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("export "):
            stripped = stripped[7:].strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="一页", lifespan=lifespan)
db.init_db()


class PromptBody(BaseModel):
    prompt: str


class InstructionBody(BaseModel):
    instruction: str


class SelectBody(BaseModel):
    version_id: str


class TitleBody(BaseModel):
    title: str


def _cookie_kwargs() -> dict:
    return {
        "httponly": True,
        "samesite": "lax",
        "max_age": 60 * 60 * 24 * 30,
        "path": "/",
        "secure": os.environ.get("COOKIE_SECURE") == "1",
    }


def _workspace(request: Request):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "请先打开页面")
    row = db.workspace_by_hash(db.hash_token(token))
    if row is None:
        raise HTTPException(401, "工作区已失效，请刷新")
    return row


def _title(prompt: str) -> str:
    text = " ".join(prompt.split())
    if len(text) > 28:
        return text[:28] + "…"
    return text


def _clean(text: str, limit: int, empty: str) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        raise HTTPException(400, empty)
    if len(cleaned) > limit:
        raise HTTPException(400, "请控制在 %s 字以内" % limit)
    return cleaned


def _project_or_404(workspace_id: str, project_id: str):
    row = db.get_project(workspace_id, project_id)
    if row is None:
        raise HTTPException(404, "项目不存在")
    _recover_stale(row)
    fresh = db.get_project(workspace_id, project_id)
    return fresh


def _recover_stale(row) -> None:
    if row["status"] != "generating" or not row["updated_at"]:
        return
    updated = datetime.fromisoformat(row["updated_at"])
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - updated > timedelta(minutes=8):
        db.mark_project(row["id"], "failed", "生成超时或中断了，可以再跑一次。")


def _version_out(row, shares: dict) -> dict:
    score = json.loads(row["score_json"]) if row["score_json"] else None
    return {
        "id": row["id"],
        "label": row["label"],
        "source": row["source"],
        "lane": row["lane"],
        "batch_id": row["batch_id"],
        "provider": row["provider"],
        "score": score,
        "share_token": shares.get(row["id"]),
        "created_at": row["created_at"],
    }


def _message_out(row) -> dict:
    payload = json.loads(row["payload"]) if row["payload"] else None
    author = row["author"] or ("user" if row["role"] == "user" else "alex")
    return {
        "id": row["id"],
        "role": row["role"],
        "author": author,
        "kind": row["kind"] or "text",
        "content": row["content"],
        "payload": payload,
        "created_at": row["created_at"],
    }


def _detail(workspace_id: str, project_id: str) -> dict:
    row = _project_or_404(workspace_id, project_id)
    shares = db.share_map(project_id)
    return {
        "id": row["id"],
        "title": row["title"],
        "prompt": row["prompt"],
        "status": row["status"],
        "active_version_id": row["active_version_id"],
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "messages": [_message_out(item) for item in db.list_messages(project_id)],
        "versions": [_version_out(item, shares) for item in db.list_versions(project_id)],
    }


def _storage_key(project_id: str) -> str:
    return "yiye_%s_app" % project_id


def _score(html: str, prompt: str, fallback: Optional[str]) -> dict:
    scored = score_html(html, prompt)
    if fallback:
        scored["fallback"] = fallback
    return scored


def _say(
    project_id: str,
    role: str,
    content: str,
    author: Optional[str] = None,
    kind: str = "text",
    payload: Optional[dict] = None,
) -> None:
    encoded = json.dumps(payload, ensure_ascii=False) if payload is not None else None
    db.add_message(project_id, role, content, author=author, kind=kind, payload=encoded)


def _brief(prompt: str) -> dict:
    kind = mocks.choose_kind(prompt)
    audience = {
        "kanban": "用看板跟任务的人",
        "homepage": "要展示作品的人",
        "mortgage": "在算月供的人",
        "generic": "提出这句话的人",
    }[kind]
    rules = (
        ("拖", "卡片能拖拽排序"),
        ("优先级", "能标优先级"),
        ("截止", "能填截止日"),
        ("提前还款", "能对比提前还款"),
        ("月供", "能算出月供"),
        ("React", "页面上能看到技能"),
        ("主页", "有一段能改的自我介绍"),
        ("简历", "有一段能改的自我介绍"),
    )
    prefs = []
    for needle, line in rules:
        if needle in prompt and line not in prefs:
            prefs.append(line)
    if not prefs:
        prefs.append("能点击操作，刷新后数据还在")
    return {"audience": audience, "goal": prompt, "preferences": prefs[:4]}


def _brief_text(brief: dict) -> str:
    return "给谁用：%s\n要做成：%s\n偏好：%s" % (
        brief["audience"],
        brief["goal"],
        "；".join(brief["preferences"]),
    )


def _ensure_brief(project_id: str, prompt: str) -> None:
    for row in db.list_messages(project_id):
        if row["author"] == "mike" or row["kind"] == "brief":
            return
    brief = _brief(prompt)
    _say(project_id, "assistant", _brief_text(brief), author="mike", kind="brief", payload=brief)


def _subject(prompt: str) -> str:
    kind = mocks.choose_kind(prompt)
    return {"kanban": "看板", "homepage": "个人主页", "mortgage": "月供计算", "generic": "小工具"}[kind]


LEGACY_VERSIONS = {
    "看板",
    "个人主页",
    "月供计算",
    "小工具",
    "视觉优先的看板",
    "交互优先的看板",
    "视觉优先的个人主页",
    "交互优先的个人主页",
    "视觉优先的月供计算",
    "交互优先的月供计算",
    "视觉优先的小工具",
    "交互优先的小工具",
}


def _version_label(project_id: str, source_text: str, role: str = "version") -> str:
    index = db.count_versions(project_id) + 1
    return "版本 %s：%s" % (index, llm.summarize_title(source_text, role))


def _project_needs_summary(title: str, prompt: str) -> bool:
    legacy = _title(prompt)
    return title in (legacy, prompt) or (title or "").endswith("…")


def _version_needs_summary(label: str) -> bool:
    if not label or "…" in label:
        return True
    matched = re.match(r"^版本\s*\d+：(.*)$", label)
    if not matched:
        return True
    suffix = matched.group(1).strip()
    if suffix in LEGACY_VERSIONS or len(suffix) > 12:
        return True
    return any(word in suffix for word in ("视觉优先", "交互优先", "把", "换成", "我要"))


def _version_source_text(label: str, prompt: str) -> str:
    matched = re.match(r"^版本\s*\d+：(.*)$", label or "")
    suffix = matched.group(1).strip() if matched else ""
    if not suffix or suffix in LEGACY_VERSIONS or "视觉优先" in suffix or "交互优先" in suffix:
        return prompt
    return suffix


def _rewrite_prompt_blurbs(project_id: str, prompt: str) -> None:
    prompt_text = " ".join((prompt or "").split())
    if len(prompt_text) < 8:
        return
    blurb = mocks.page_blurb(prompt_text)
    targets = {
        prompt_text,
        html.escape(prompt_text),
        html.escape(prompt or ""),
        (prompt or "").strip(),
    }
    targets = {item for item in targets if item and item != blurb}
    if not targets:
        return
    for version in db.list_versions(project_id):
        row = db.get_version(project_id, version["id"])
        if row is None:
            continue
        page = row["html"]
        updated = page
        for target in targets:
            updated = updated.replace(
                '<p class="brief">%s</p>' % target,
                '<p class="brief">%s</p>' % html.escape(blurb),
            )
        if updated != page:
            db.update_version_html(version["id"], updated)


def _refresh_workspace(workspace_id: str, force: bool = False) -> None:
    """Merge duplicates always; migrate titles/blurbs once per process (or when forced)."""
    db.merge_duplicate_projects(workspace_id)
    if not force and workspace_id in _migrated_workspaces:
        return
    for row in db.list_projects(workspace_id):
        if _project_needs_summary(row["title"], row["prompt"]):
            db.rename_project(row["id"], llm.summarize_title(row["prompt"], "project"))
        _rewrite_prompt_blurbs(row["id"], row["prompt"])
        versions = db.list_versions(row["id"])
        for index, version in enumerate(versions, 1):
            if not _version_needs_summary(version["label"]):
                continue
            source = _version_source_text(version["label"], row["prompt"])
            db.rename_version(
                version["id"],
                "版本 %s：%s" % (
                    index,
                    llm.summarize_title(source, "project" if source == row["prompt"] else "version"),
                ),
            )
    _migrated_workspaces.add(workspace_id)


def _rate_limit_job(workspace_id: str) -> None:
    now = time.monotonic()
    last = _last_job_at.get(workspace_id, 0.0)
    if now - last < JOB_COOLDOWN_SEC:
        raise HTTPException(429, "操作太频繁，稍后再试")
    _last_job_at[workspace_id] = now


def _one_check(scored: dict, name: str):
    for item in scored["checks"]:
        if item["name"] == name:
            return bool(item["ok"]), "通过。" if item["ok"] else "没通过。"
    return False, "没有这项检查。"


def _iterate_steps(attempts: int, provider: str, fallback: Optional[str], scored: dict) -> list:
    if provider == "llm" and not fallback:
        detail = "已按修改意见重写。"
        if attempts > 1:
            detail = "第一次没留下，重试一次后按修改意见重写。"
        ok = True
    else:
        detail = fallback or "已按修改意见生成新版本。"
        ok = not (fallback and "失败" in fallback)
    click_ok, click_detail = _one_check(scored, "能输入或点击")
    save_ok, save_detail = _one_check(scored, "数据写入 localStorage")
    return [
        {"name": "改页面", "detail": detail, "ok": ok},
        {"name": "检查能否点击", "detail": click_detail, "ok": click_ok},
        {"name": "检查会不会保存", "detail": save_detail, "ok": save_ok},
    ]


def _one_page_steps(page: dict, scored: dict) -> list:
    attempts = page.get("attempts") or 1
    if page.get("fallback"):
        retry = "重试一次后" if attempts > 1 else ""
        write = ("%s改用示例页。" % retry) + page["fallback"]
        write_ok = False
    elif page.get("provider") == "mock":
        write = "用示例页写完。"
        write_ok = True
    else:
        extra = "，中间重试了一次" if attempts > 1 else ""
        write = "由模型写完%s。" % extra
        write_ok = True
    click_ok, click_detail = _one_check(scored, "能输入或点击")
    save_ok, save_detail = _one_check(scored, "数据写入 localStorage")
    return [
        {"name": "写页面", "detail": write, "ok": write_ok},
        {"name": "检查能否点击", "detail": click_detail, "ok": click_ok},
        {"name": "检查会不会保存", "detail": save_detail, "ok": save_ok},
        {"name": "打分", "detail": "%s 分。" % scored["total"], "ok": True},
    ]


def _page_message(page: dict) -> str:
    if page.get("fallback"):
        return page["fallback"]
    if not llm.configured():
        return "没有配置模型，这一版用的是内置示例页。"
    return "这一版写好了。"


async def _build_page(prompt: str, storage_key: str) -> dict:
    focus = "交互优先：控件完整，空态、编辑、删除都能操作，状态一眼能看懂。"
    if not llm.configured():
        return {
            "html": mocks.render_mock(prompt, storage_key, "B"),
            "provider": "mock",
            "fallback": None,
            "attempts": 1,
        }
    reason = "模型没有写成"
    attempts = 0
    for attempt in range(2):
        attempts += 1
        try:
            html = await asyncio.to_thread(
                llm.generate_html, prompt, storage_key, focus, 0.7
            )
            if not meets_minimum(score_html(html, prompt)):
                raise RuntimeError("页面不能操作或不能保存")
            return {"html": html, "provider": "llm", "fallback": None, "attempts": attempts}
        except Exception as exc:
            reason = llm.failure_reason(exc)
            logger.warning("generate attempt %s failed: %s", attempt + 1, reason)
            if attempt == 0 and llm.retryable(exc):
                continue
            break
    return {
        "html": mocks.render_mock(prompt, storage_key, "B"),
        "provider": "mock",
        "fallback": "这一版的模型失败了（%s），已改用示例页" % reason,
        "attempts": attempts,
    }


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/system/config")
def system_config() -> dict:
    ready = llm.configured()
    return {
        "llm_configured": ready,
        "model": llm.model_name() if ready else None,
        "provider": "openai-compatible" if ready else "mock",
    }


@app.post("/api/workspace")
def open_workspace(request: Request, response: Response) -> dict:
    token = request.cookies.get(COOKIE)
    if token:
        row = db.workspace_by_hash(db.hash_token(token))
        if row is not None:
            _refresh_workspace(row["id"])
            return {"workspace_id": row["id"]}
    token = secrets.token_urlsafe(32)
    workspace_id = db.create_workspace(db.hash_token(token))
    response.set_cookie(COOKIE, token, **_cookie_kwargs())
    _refresh_workspace(workspace_id)
    return {"workspace_id": workspace_id}


@app.get("/api/projects")
def projects(request: Request) -> dict:
    workspace = _workspace(request)
    rows = []
    for row in db.list_projects(workspace["id"]):
        _recover_stale(row)
        fresh = db.get_project(workspace["id"], row["id"])
        rows.append(
            {
                "id": fresh["id"],
                "title": fresh["title"],
                "prompt": fresh["prompt"],
                "status": fresh["status"],
                "active_version_id": fresh["active_version_id"],
                "error": fresh["error"],
                "updated_at": fresh["updated_at"],
            }
        )
    return {"projects": rows}


@app.post("/api/projects")
def create_project(body: PromptBody, request: Request) -> dict:
    workspace = _workspace(request)
    prompt = _clean(body.prompt, 2000, "先写一句话需求")
    db.merge_duplicate_projects(workspace["id"])
    existing = db.find_project_id_by_prompt(workspace["id"], prompt)
    if existing:
        return _detail(workspace["id"], existing)
    project_id = db.create_project(
        workspace["id"],
        llm.summarize_title(prompt, "project"),
        prompt,
    )
    _say(project_id, "user", prompt, author="user")
    _ensure_brief(project_id, prompt)
    return _detail(workspace["id"], project_id)


@app.get("/api/projects/{project_id}")
def project_detail(project_id: str, request: Request) -> dict:
    workspace = _workspace(request)
    if db.get_project(workspace["id"], project_id) is None:
        raise HTTPException(404, "项目不存在")
    return _detail(workspace["id"], project_id)


@app.patch("/api/projects/{project_id}")
def rename_project(project_id: str, body: TitleBody, request: Request) -> dict:
    workspace = _workspace(request)
    project = _project_or_404(workspace["id"], project_id)
    title = _clean(body.title, 40, "先写一个标题")
    db.rename_project(project["id"], title)
    return _detail(workspace["id"], project_id)


@app.delete("/api/projects/{project_id}")
def remove_project(project_id: str, request: Request) -> dict:
    workspace = _workspace(request)
    if not db.delete_project(workspace["id"], project_id):
        raise HTTPException(404, "项目不存在")
    return {"ok": True}


@app.post("/api/projects/{project_id}/generate")
async def generate(project_id: str, request: Request) -> dict:
    workspace = _workspace(request)
    _rate_limit_job(workspace["id"])
    project = _project_or_404(workspace["id"], project_id)
    if not db.try_begin_generating(project_id):
        raise HTTPException(409, "这一页正在生成")
    _ensure_brief(project_id, project["prompt"])
    try:
        page = await _build_page(project["prompt"], _storage_key(project_id))
        scored = _score(page["html"], project["prompt"], page["fallback"])
        version_id = db.add_version(
            project_id,
            _version_label(project_id, project["prompt"], "project"),
            page["html"],
            "generate",
            None,
            None,
            page["provider"],
            json.dumps(scored, ensure_ascii=False),
        )
        db.set_active(project_id, version_id)
        db.ensure_share(project_id, version_id)
        _say(
            project_id,
            "assistant",
            _page_message(page),
            author="alex",
            kind="steps",
            payload={"steps": _one_page_steps(page, scored)},
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("generate failed")
        db.mark_project(project_id, "failed", "生成中断了，可以再跑一次。")
        _say(project_id, "assistant", "生成中断了，可以再跑一次。", author="alex")
        raise HTTPException(500, "生成中断了，可以再跑一次。")
    return _detail(workspace["id"], project_id)


@app.post("/api/projects/{project_id}/select")
def select_version(project_id: str, body: SelectBody, request: Request) -> dict:
    workspace = _workspace(request)
    project = _project_or_404(workspace["id"], project_id)
    version = db.get_version(project_id, body.version_id)
    if version is None:
        raise HTTPException(404, "这一版不存在")
    db.set_active(project_id, version["id"])
    db.ensure_share(project_id, version["id"])
    return _detail(workspace["id"], project["id"])


@app.post("/api/projects/{project_id}/iterate")
async def iterate(project_id: str, body: InstructionBody, request: Request) -> dict:
    workspace = _workspace(request)
    _rate_limit_job(workspace["id"])
    project = _project_or_404(workspace["id"], project_id)
    if not project["active_version_id"]:
        raise HTTPException(400, "先选用一版，再修改")
    instruction = _clean(body.instruction, 1000, "写一句要改的地方")
    current = db.get_version(project_id, project["active_version_id"])
    if current is None:
        raise HTTPException(404, "当前版本不存在")
    if not db.try_begin_generating(project_id):
        raise HTTPException(409, "这一页正在生成")
    storage_key = _storage_key(project_id)
    provider = "llm"
    fallback = None
    html = None
    attempts = 0
    try:
        if llm.configured():
            reason = "模型修改失败"
            for attempt in range(2):
                attempts += 1
                try:
                    candidate = await asyncio.to_thread(
                        llm.revise_html, project["prompt"], current["html"], instruction, storage_key
                    )
                    if not meets_minimum(score_html(candidate, project["prompt"])):
                        raise RuntimeError("页面不能操作或不能保存")
                    html = candidate
                    break
                except Exception as exc:
                    reason = llm.failure_reason(exc)
                    logger.warning("iterate attempt %s failed: %s", attempt + 1, reason)
                    if attempt == 0 and llm.retryable(exc):
                        continue
                    break
            if html is None:
                html, note = mocks.style_tweak(current["html"], instruction, offline=False)
                provider = "mock"
                fallback = "模型修改失败（%s）。%s" % (reason, note)
        else:
            attempts = 1
            html, fallback = mocks.style_tweak(current["html"], instruction, offline=True)
            provider = "mock"
    except ValueError as exc:
        db.mark_project(project_id, "ready", None)
        raise HTTPException(400, str(exc))
    except Exception:
        db.mark_project(project_id, "ready", None)
        raise
    scored = _score(html, project["prompt"], fallback)
    version_id = db.add_version(
        project_id,
        _version_label(project_id, instruction),
        html,
        "iterate",
        None,
        None,
        provider,
        json.dumps(scored, ensure_ascii=False),
    )
    db.set_active(project_id, version_id)
    db.ensure_share(project_id, version_id)
    note = fallback or "已按修改意见生成新版本。"
    _say(project_id, "user", instruction, author="user")
    _say(
        project_id,
        "assistant",
        note,
        author="alex",
        kind="steps",
        payload={"steps": _iterate_steps(attempts, provider, fallback, scored)},
    )
    return _detail(workspace["id"], project_id)


def _html_of(workspace_id: str, project_id: str, version_id: str) -> str:
    if db.get_project(workspace_id, project_id) is None:
        raise HTTPException(404, "项目不存在")
    version = db.get_version(project_id, version_id)
    if version is None:
        raise HTTPException(404, "这一版不存在")
    return version["html"]


@app.get("/api/projects/{project_id}/versions/{version_id}/raw")
def raw_version(project_id: str, version_id: str, request: Request) -> HTMLResponse:
    workspace = _workspace(request)
    html = _html_of(workspace["id"], project_id, version_id)
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Content-Security-Policy": CSP})


@app.get("/s/{token}")
def shared_page(token: str) -> HTMLResponse:
    row = db.share_by_token(token)
    if row is None:
        raise HTTPException(404, "分享链接不存在")
    version = db.get_version(row["project_id"], row["version_id"])
    if version is None:
        raise HTTPException(404, "这一版不存在")
    return HTMLResponse(
        version["html"],
        headers={"Cache-Control": "no-store", "Content-Security-Policy": CSP},
    )


@app.get("/api/projects/{project_id}/versions/{version_id}/download")
def download_version(project_id: str, version_id: str, request: Request) -> Response:
    workspace = _workspace(request)
    html = _html_of(workspace["id"], project_id, version_id)
    filename = "yiye-%s-%s.html" % (project_id, version_id)
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="%s"' % filename},
    )


@app.get("/{full_path:path}")
def spa(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(404, "没有这个接口")
    index = DIST / "index.html"
    if not index.is_file():
        return HTMLResponse("前端还没有构建。在 frontend 目录执行 npm install 和 npm run build。", status_code=503)
    root = DIST.resolve()
    if full_path:
        candidate = (DIST / full_path).resolve()
        inside = candidate == root or root in candidate.parents
        if inside and candidate.is_file():
            return FileResponse(candidate)
    return FileResponse(index)
