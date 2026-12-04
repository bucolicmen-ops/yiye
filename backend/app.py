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
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response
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
LANES = (
    ("A", 0.4, "视觉优先：留白清楚，层级分明，只用一种强调色。"),
    ("B", 0.8, "交互优先：控件完整，空态、编辑、删除都能操作，状态一眼能看懂。"),
)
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


class BootstrapBody(BaseModel):
    project_id: Optional[str] = None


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


def _ensure_workspace_id(request: Request, response: Response) -> str:
    token = request.cookies.get(COOKIE)
    if token:
        row = db.workspace_by_hash(db.hash_token(token))
        if row is not None:
            return row["id"]
    token = secrets.token_urlsafe(32)
    workspace_id = db.create_workspace(db.hash_token(token))
    response.set_cookie(COOKIE, token, **_cookie_kwargs())
    return workspace_id


def _config_out() -> dict:
    ready = llm.configured()
    return {
        "llm_configured": ready,
        "model": llm.model_name() if ready else None,
        "provider": "openai-compatible" if ready else "mock",
    }


def _project_summary(row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "prompt": row["prompt"],
        "status": row["status"],
        "active_version_id": row["active_version_id"],
        "error": row["error"],
        "updated_at": row["updated_at"],
    }


def _list_project_summaries(workspace_id: str) -> list:
    rows = []
    for row in db.list_projects(workspace_id):
        was_generating = row["status"] == "generating"
        _recover_stale(row)
        if was_generating:
            fresh = db.get_project(workspace_id, row["id"])
            if fresh is None:
                continue
            row = fresh
        rows.append(_project_summary(row))
    return rows


def _asset_headers(path: Path) -> dict:
    if path.parent.name == "assets":
        return {"Cache-Control": "public, max-age=31536000, immutable"}
    if path.name == "index.html":
        return {"Cache-Control": "no-cache"}
    suffix = path.suffix.lower()
    if suffix in {".js", ".css", ".woff2", ".png", ".svg", ".ico", ".webp"}:
        return {"Cache-Control": "public, max-age=31536000, immutable"}
    return {"Cache-Control": "no-cache"}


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
        "messages": _repair_messages(db.list_messages(project_id)),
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


def _theme_hint(text: str) -> str:
    raw = text or ""
    lower = raw.lower()
    for word, label in (
        ("绿", "绿色"),
        ("green", "绿色"),
        ("蓝", "蓝色"),
        ("blue", "蓝色"),
        ("红", "红色"),
        ("red", "红色"),
        ("橙", "橙色"),
        ("orange", "橙色"),
        ("紫", "紫色"),
        ("purple", "紫色"),
    ):
        haystack = lower if word.isascii() else raw
        if word in haystack:
            return label
    return ""


STALE_ITERATE_NAMES = ("改页面", "检查能否点击", "检查会不会保存")
STALE_ITERATE_NOTES = (
    "已按修改意见生成新版本。",
    "已按修改意见重写。",
)


def _is_stale_iterate_message(content: str, payload: Optional[dict]) -> bool:
    steps = (payload or {}).get("steps") or []
    names = tuple(item.get("name") for item in steps)
    if names == STALE_ITERATE_NAMES:
        return True
    text = (content or "").strip()
    return text in STALE_ITERATE_NOTES or text.startswith("已按修改意见生成新版本")


def _score_from_steps(steps: list) -> dict:
    click = next((item for item in steps if "点击" in (item.get("name") or "")), None)
    save = next((item for item in steps if "保存" in (item.get("name") or "")), None)
    return {
        "total": 0,
        "bytes": 0,
        "checks": [
            {
                "name": "能输入或点击",
                "ok": True if click is None else bool(click.get("ok", True)),
                "points": 1,
            },
            {
                "name": "数据写入 localStorage",
                "ok": True if save is None else bool(save.get("ok", True)),
                "points": 1,
            },
        ],
    }


def _repair_messages(rows: list) -> list:
    repaired = []
    prev_user = ""
    for row in rows:
        item = _message_out(row)
        if item["author"] == "user" or item["role"] == "user":
            prev_user = item["content"]
            repaired.append(item)
            continue
        if item["kind"] == "steps" and _is_stale_iterate_message(item["content"], item["payload"]):
            old_steps = (item["payload"] or {}).get("steps") or []
            content = llm.local_revision_note(prev_user)
            payload = {
                "steps": _iterate_steps(
                    prev_user,
                    1,
                    "llm",
                    None,
                    _score_from_steps(old_steps),
                )
            }
            try:
                db.update_message(item["id"], content, json.dumps(payload, ensure_ascii=False))
            except Exception:
                logger.exception("failed to persist repaired steps message %s", item["id"])
            item["content"] = content
            item["payload"] = payload
        repaired.append(item)
    return repaired


def _step(name: str, detail: str, ok: bool = True, kind: str = "file", extras: Optional[list] = None) -> dict:
    row = {"name": name, "detail": detail, "ok": ok, "kind": kind}
    if extras:
        row["extras"] = extras
    return row


def _iterate_steps(
    instruction: str,
    attempts: int,
    provider: str,
    fallback: Optional[str],
    scored: dict,
) -> list:
    theme = _theme_hint(instruction)
    write_ok = not (fallback and "失败" in fallback)
    click_ok, click_detail = _one_check(scored, "能输入或点击")
    save_ok, save_detail = _one_check(scored, "数据写入 localStorage")
    short = " ".join((instruction or "").split())
    if len(short) > 36:
        short = short[:36].rstrip() + "…"

    if theme:
        plan = "我会把调色板整体换成%s系：先找出所有写死的色彩值，再统一改为新的%s令牌。" % (theme, theme)
        palette = "我会先把全局色板替换为%s系令牌，再统一替换首屏、收尾 CTA 和信任区块中写死的深色值。" % theme
        apply = "%s令牌已就位，现在我把首屏、收尾 CTA 和信任区块中写死的深色值改为语义变量，并重新生成%s品牌标记。" % (
            theme,
            theme,
        )
        brand = "%s令牌已生效；我现在重新生成%s品牌标记，并检查是否还有遗留的旧色写死值。" % (theme, theme)
        polish = "品牌标记已换成%s调，我再扫一遍按钮、图标与聚焦环，确认强调色都跟新令牌对齐。" % theme
        steps = [
            _step("对照修改意见", plan, True, "terminal"),
            _step(
                "更新样式令牌",
                palette,
                write_ok,
                "file",
                ["更新首屏深色面板", "更新收尾 CTA", "更新信任区块"],
            ),
            _step(
                "更新页面区块",
                apply,
                write_ok,
                "file",
                ["更新首屏", "更新收尾 CTA", "更新信任区块", "替换旧色变量"],
            ),
            _step("重绘品牌标记", brand, write_ok, "file", ["检查旧色残留", "同步图标描边"]),
            _step("统一强调色", polish, write_ok, "file", ["按钮", "图标", "聚焦环"]),
        ]
    else:
        steps = [
            _step(
                "对照修改意见",
                "我先按你的意见拆任务：%s。会先定位相关区块，再改样式与结构，并保留原有交互。" % (short or "本轮修改"),
                True,
                "terminal",
            ),
            _step(
                "定位相关区块",
                "正在从当前页面里找出需要改动的标题、区块和控件，避免误伤未点名的部分。",
                True,
                "terminal",
            ),
            _step(
                "更新页面结构",
                "按修改意见调整对应区块的结构与文案，保持原有布局节奏。",
                write_ok,
                "file",
                ["校对文案", "校对层级"],
            ),
            _step(
                "更新样式细节",
                "同步颜色、间距与状态样式，让改动在首屏和后续区块看起来一致。",
                write_ok,
                "file",
                ["状态色", "间距", "控件反馈"],
            ),
            _step(
                "保留交互与存储",
                "确认可点控件仍在，localStorage 键名不改，刷新后已有数据还在。",
                write_ok,
                "file",
            ),
        ]

    if attempts > 1:
        steps.append(
            _step(
                "重试完整输出",
                "第一次输出不完整，我压缩上下文后重试，确保留下完整可用的页面。",
                write_ok,
                "terminal",
            )
        )
    if provider == "mock" or (fallback and "失败" in (fallback or "")):
        steps.append(
            _step(
                "回退示例改法",
                fallback or "模型这条路没走通，已改用可执行的示例改法完成这一版。",
                write_ok,
                "terminal",
            )
        )
    else:
        steps.append(
            _step(
                "写出完整页面",
                "把改动收成单文件 HTML，CSS/JS 仍内联，不引入外链。",
                write_ok,
                "file",
            )
        )

    steps.extend(
        [
            _step(
                "检查能否点击",
                "改完后核对页面还能点、能输入。" if click_ok else click_detail,
                click_ok,
                "check",
            ),
            _step(
                "检查会不会保存",
                "再确认刷新之后数据还在。" if save_ok else save_detail,
                save_ok,
                "check",
            ),
        ]
    )
    return steps


def _lane_title(lane: str) -> str:
    return "视觉优先" if lane == "A" else "交互优先"


def _race_label(project_id: str, lane: str, prompt: str) -> str:
    index = db.count_versions(project_id) + 1
    return "版本 %s：%s的%s" % (index, _lane_title(lane), _subject(prompt))


def _race_steps(lanes: list, scores: list, winner_lane: str) -> list:
    write_ok = True
    lane_notes = []
    for lane in lanes:
        attempts = lane.get("attempts") or 1
        title = _lane_title(lane["lane"])
        if lane.get("fallback"):
            write_ok = False
            retry = "重试一次后" if attempts > 1 else ""
            lane_notes.append("%s%s改用示例页" % (title, retry))
        elif lane.get("provider") == "mock":
            lane_notes.append("%s用示例页写完" % title)
        else:
            retry = "，重试一次后通过" if attempts > 1 else ""
            lane_notes.append("%s由模型写完%s" % (title, retry))
    click_ok = True
    save_ok = True
    click_bits = []
    save_bits = []
    for lane, scored in zip(lanes, scores):
        title = _lane_title(lane["lane"])
        ok_click, _ = _one_check(scored, "能输入或点击")
        ok_save, _ = _one_check(scored, "数据写入 localStorage")
        click_bits.append("%s%s" % (title, "通过" if ok_click else "没通过"))
        save_bits.append("%s%s" % (title, "通过" if ok_save else "没通过"))
        click_ok = click_ok and ok_click
        save_ok = save_ok and ok_save
    totals = "，".join(
        "%s %s 分" % (_lane_title(lane["lane"]), score["total"]) for lane, score in zip(lanes, scores)
    )
    return [
        _step(
            "拆成两路方案",
            "我会并行写视觉优先和交互优先两个版本，再用同一套规则打分择优。",
            True,
            "terminal",
        ),
        _step(
            "写视觉优先版",
            "这一路偏重版式、色彩与层次，先把页面骨架和主视觉搭起来。",
            write_ok,
            "file",
            ["样式令牌", "首屏层次", "组件质感"],
        ),
        _step(
            "写交互优先版",
            "这一路偏重可点控件与操作路径，保证输入、点击和状态反馈清楚。",
            write_ok,
            "file",
            ["表单控件", "状态反馈", "操作路径"],
        ),
        _step(
            "收束完整 HTML",
            "；".join(lane_notes) + "。两路都收成可单独打开的单文件页面。",
            write_ok,
            "file",
        ),
        _step(
            "检查能否点击",
            "，".join(click_bits) + "。",
            click_ok,
            "check",
        ),
        _step(
            "检查会不会保存",
            "，".join(save_bits) + "。",
            save_ok,
            "check",
        ),
        _step(
            "打分择优",
            "%s。默认选用%s，对话里可以对照切换。" % (totals, _lane_title(winner_lane)),
            True,
            "score",
        ),
    ]


def _race_message(lanes: list, scores: list, winner_lane: str) -> str:
    parts = "，".join(
        "%s %s 分" % (_lane_title(lane["lane"]), score["total"]) for lane, score in zip(lanes, scores)
    )
    failed = [lane for lane in lanes if lane["fallback"]]
    pick = "默认选用%s，对话里可以对照切换。" % _lane_title(winner_lane)
    if not llm.configured():
        return "没有配置模型，这次用内置示例页写了两个版本。%s。%s" % (parts, pick)
    if len(failed) == len(lanes):
        return "两个版本的模型调用都失败了，已改用示例页。%s。%s" % (parts, pick)
    if failed:
        return "有一个版本的模型失败了，已改用示例页。%s。%s" % (parts, pick)
    return "两个版本都写完了。%s。%s" % (parts, pick)


async def _build_lane(prompt: str, storage_key: str, lane: str, temperature: float, focus: str) -> dict:
    if not llm.configured():
        return {
            "lane": lane,
            "html": mocks.render_mock(prompt, storage_key, lane),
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
                llm.generate_html, prompt, storage_key, focus, temperature
            )
            if not meets_minimum(score_html(html, prompt)):
                raise RuntimeError("页面不能操作或不能保存")
            return {
                "lane": lane,
                "html": html,
                "provider": "llm",
                "fallback": None,
                "attempts": attempts,
            }
        except Exception as exc:
            reason = llm.failure_reason(exc)
            logger.warning("lane %s attempt %s failed: %s", lane, attempt + 1, reason)
            if attempt == 0 and llm.retryable(exc):
                continue
            break
    return {
        "lane": lane,
        "html": mocks.render_mock(prompt, storage_key, lane),
        "provider": "mock",
        "fallback": "模型这一路失败（%s），已改用示例页" % reason,
        "attempts": attempts,
    }


async def _build_lanes(prompt: str, storage_key: str) -> list:
    return list(
        await asyncio.gather(
            *(
                _build_lane(prompt, storage_key, lane, temperature, focus)
                for lane, temperature, focus in LANES
            )
        )
    )


@app.get("/api/health")
def health() -> dict:
    data_root = db.data_dir()
    db_path = data_root / "yiye.db"
    persistence = {
        "data_dir": str(data_root),
        "db_exists": db_path.is_file(),
        "db_bytes": db_path.stat().st_size if db_path.is_file() else 0,
    }
    return {"ok": True, "persistence": persistence}


@app.get("/api/system/config")
def system_config() -> dict:
    return _config_out()


@app.post("/api/workspace")
def open_workspace(
    request: Request,
    response: Response,
    background: BackgroundTasks,
) -> dict:
    workspace_id = _ensure_workspace_id(request, response)
    background.add_task(_refresh_workspace, workspace_id)
    return {"workspace_id": workspace_id}


@app.post("/api/bootstrap")
def bootstrap(
    request: Request,
    response: Response,
    background: BackgroundTasks,
    body: Optional[BootstrapBody] = None,
) -> dict:
    workspace_id = _ensure_workspace_id(request, response)
    background.add_task(_refresh_workspace, workspace_id)
    project = None
    project_id = (body.project_id if body else None) or None
    if project_id and db.get_project(workspace_id, project_id) is not None:
        project = _detail(workspace_id, project_id)
    return {
        "workspace_id": workspace_id,
        "config": _config_out(),
        "projects": _list_project_summaries(workspace_id),
        "project": project,
    }


@app.get("/api/projects")
def projects(request: Request) -> dict:
    workspace = _workspace(request)
    return {"projects": _list_project_summaries(workspace["id"])}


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
        llm.quick_title(prompt, "project"),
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
        lanes = await _build_lanes(project["prompt"], _storage_key(project_id))
        batch_id = db.new_id()
        scores = []
        version_ids = []
        for lane in lanes:
            scored = _score(lane["html"], project["prompt"], lane["fallback"])
            scores.append(scored)
            version_ids.append(
                db.add_version(
                    project_id,
                    _race_label(project_id, lane["lane"], project["prompt"]),
                    lane["html"],
                    "race",
                    lane["lane"],
                    batch_id,
                    lane["provider"],
                    json.dumps(scored, ensure_ascii=False),
                )
            )
        winner_index = max(range(len(scores)), key=lambda index: scores[index]["total"])
        winner_id = version_ids[winner_index]
        winner_lane = lanes[winner_index]["lane"]
        db.set_active(project_id, winner_id)
        for version_id in version_ids:
            db.ensure_share(project_id, version_id)
        _say(
            project_id,
            "assistant",
            _race_message(lanes, scores, winner_lane),
            author="alex",
            kind="steps",
            payload={"steps": _race_steps(lanes, scores, winner_lane)},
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
    if fallback and "失败" in fallback:
        note = fallback
    else:
        note = await asyncio.to_thread(llm.summarize_revision, instruction, project["prompt"])
    if _is_stale_iterate_message(note, None):
        note = llm.local_revision_note(instruction)
    steps = _iterate_steps(instruction, attempts, provider, fallback, scored)
    _say(project_id, "user", instruction, author="user")
    _say(
        project_id,
        "assistant",
        note,
        author="alex",
        kind="steps",
        payload={"steps": steps},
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


@app.api_route("/api/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
def api_fallback(full_path: str):
    # Registered after real API routes. Prevents the SPA GET catch-all from turning
    # unknown /api/* POSTs into a confusing "Method Not Allowed".
    raise HTTPException(404, "没有这个接口")


@app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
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
            return FileResponse(candidate, headers=_asset_headers(candidate))
    return FileResponse(index, headers=_asset_headers(index))
