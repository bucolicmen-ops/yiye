import os
import re
from typing import Optional

import httpx


SYSTEM = """你是一个只输出单文件 HTML 的前端工程师。
用户给你一句话需求。你输出一个能单独用浏览器打开的完整页面。不要解释，不要在 HTML 前后写说明。

硬性约束：
- 只输出一份 HTML，从 <!DOCTYPE html> 开始，到 </html> 结束。
- CSS 和 JavaScript 全部写在这份文件里。不要外链脚本、样式、字体或图片。
- 页面必须能点击、能输入。不能只展示代码、截图或一段介绍。
- 用户在页面里产生的数据写入 localStorage。键名必须以给定前缀开头。刷新后数据还在。
- 不要请求网络。不要使用 fetch、XMLHttpRequest、WebSocket。
- 页面使用中文。
- 控制在 400 行以内。
- 样式里定义 --accent 颜色变量，方便之后只改主色。
- 主标题用产品名。副标题只用一句短概括，不要整句照抄用户需求。
- 必须包含 <meta name="viewport" content="width=device-width, initial-scale=1">。
- 布局必须适配手机，这是硬要求：html/body 宽度 100% 且 overflow-x:hidden；用流式宽度、flex/grid + 媒体查询；窄屏（约 640px 以下）改为单列；禁止固定大像素宽（如 width:1200px）、禁止横向滚动。
- 可点控件在触屏上够大（建议高度不少于 40px），表单与按钮可换行，不要挤在一行里放不下。
- 图片、表格、代码块都要能在窄屏内完整显示，不要撑破页面。
"""


def configured() -> bool:
    return bool(os.environ.get("LLM_API_KEY", "").strip())


def model_name() -> str:
    return os.environ.get("LLM_MODEL", "deepseek-chat").strip() or "deepseek-chat"


def generate_html(prompt: str, storage_key: str, focus: str, temperature: float) -> str:
    user = (
        "需求：%s\n"
        "localStorage 键前缀：%s\n"
        "这一路的侧重点：%s\n"
        "请直接输出 HTML。"
    ) % (prompt, storage_key, focus)
    return _complete(SYSTEM, user, temperature)


class TruncatedOutput(RuntimeError):
    """Raised when the model hits max_tokens before finishing the HTML."""


def revise_html(prompt: str, previous_html: str, instruction: str, storage_key: str) -> str:
    system = (
        SYSTEM
        + "\n在上一版 HTML 上按修改意见重做，输出完整的新 HTML。不要只给 diff。\n"
        + "保留原来的 localStorage 键，不要把已经存下的数据换到新键上。\n"
        + "改完后页面仍必须适配手机，不能出现横向滚动。\n"
    )
    last_error: Optional[BaseException] = None
    for index, (clip_len, max_tokens) in enumerate(((45000, 12288), (28000, 12288), (16000, 16384))):
        clipped = previous_html
        if len(clipped) > clip_len:
            clipped = clipped[:clip_len] + "\n<!-- 上一版过长，已截断 -->"
        extra = ""
        if index > 0:
            extra = "\n上一版输入已压缩。请输出完整但尽量精简的 HTML，务必以 </html> 结束。"
        user = (
            "原始需求：%s\n修改意见：%s\nlocalStorage 键前缀：%s\n上一版 HTML：\n%s"
        ) % (prompt, instruction, storage_key, clipped)
        try:
            return extract_html(_chat(system + extra, user, 0.4, max_tokens))
        except TruncatedOutput as exc:
            last_error = exc
            continue
    if last_error is not None:
        raise last_error
    raise RuntimeError("模型输出被截断")


def quick_title(text: str, role: str = "project") -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return "未命名"
    return _local_title(cleaned, role)


def summarize_title(text: str, role: str) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return "未命名"
    if configured():
        try:
            raw = _complete_text(
                "你给生成式网页起标题。只输出标题本身，8到14个字，概括原文，不要照抄，不要引号，不要解释。",
                "这是%s。\n原文：%s" % ("项目" if role == "project" else "某一个版本", cleaned[:500]),
                0.2,
            )
            title = _tidy_title(raw)
            if title:
                return title
        except Exception:
            pass
    return _local_title(cleaned, role)


def summarize_revision(instruction: str, prompt: str = "") -> str:
    cleaned = " ".join((instruction or "").split())
    if not cleaned:
        return "本轮修改已完成。在预览里可以直接查看；如果还想再微调，告诉我具体方向即可。"
    if configured():
        try:
            raw = _complete_text(
                (
                    "你是网页工程师 Alex，刚按用户修改意见改完一版页面。"
                    "用中文写一段完成说明，2到4句，像工程师口头汇报："
                    "先点明做完了什么，再写具体动到的视觉、文案或交互；"
                    "可提一句其余版式与交互保持不变；"
                    "结尾提可在预览里查看，以及若还想微调可以说。"
                    "不要标题、不要列表、不要引号包裹全文，不要说「已按修改意见生成新版本」这类空话。"
                    "控制在 80 到 220 字。"
                ),
                "原始需求：%s\n修改意见：%s" % ((prompt or "未提供")[:300], cleaned[:500]),
                0.35,
                360,
            )
            note = _tidy_revision_note(raw)
            if note:
                return note
        except Exception:
            pass
    return _local_revision_note(cleaned)


def _tidy_title(raw: str) -> str:
    line = (raw or "").strip().splitlines()[0] if raw else ""
    line = re.sub(r"^(标题|题目)\s*[:：]\s*", "", line.strip())
    line = line.strip("「」\"'“”《》 。.")
    line = " ".join(line.split())
    if len(line) > 14:
        line = line[:14].rstrip()
    if len(line) < 2:
        return ""
    return line


def _tidy_revision_note(raw: str) -> str:
    text = " ".join((raw or "").replace("\r", "\n").split())
    text = text.strip("「」\"'“”")
    banned = ("已按修改意见生成新版本", "已按修改意见重写")
    if not text or any(item in text for item in banned):
        return ""
    if len(text) > 280:
        cut = text[:280]
        end = max(cut.rfind("。"), cut.rfind("；"), cut.rfind("！"))
        text = cut[: end + 1] if end >= 40 else cut.rstrip() + "…"
    return text if len(text) >= 12 else ""


def local_revision_note(instruction: str) -> str:
    return _local_revision_note(" ".join((instruction or "").split()))


def _local_revision_note(instruction: str) -> str:
    tip = "在预览里可以直接查看；如果还想再微调，告诉我具体方向即可。"
    for word, label in (("蓝", "蓝色"), ("绿", "绿色"), ("红", "红色"), ("橙", "橙色")):
        if word in instruction:
            return (
                "%s主题已切换完成：已按你的意见把主色、强调色与相关控件统一换成%s调，"
                "其余版式、动效与交互保持不变。%s"
            ) % (label, label, tip)
    short = instruction
    for prefix in ("请帮我", "帮我", "请把", "请将", "把", "将", "请", "麻烦"):
        if short.startswith(prefix):
            short = short[len(prefix) :].lstrip()
            break
    short = short.replace("一下", "").strip(" 。.;；")
    if len(short) > 72:
        short = short[:72].rstrip() + "…"
    return "本轮修改已完成：%s。其余未点名的版式与交互保持不变。%s" % (short or "已按你的意见更新页面", tip)


def _local_title(text: str, role: str) -> str:
    if role == "version":
        for word, title in (("蓝", "蓝色主题"), ("绿", "绿色主题"), ("红", "红色主题"), ("橙", "橙色主题")):
            if word in text:
                return title
        if "拖" in text:
            return "拖拽排序"
        if "空" in text and "状态" in text:
            return "空状态提示"
        short = text
        for prefix in ("请把", "请将", "帮我", "把", "将", "请"):
            if short.startswith(prefix):
                short = short[len(prefix):]
                break
        short = short.replace("一下", "").strip()
        if len(short) > 12:
            short = short[:12].rstrip()
        return short or "新的一版"
    if any(word in text for word in ("看板", "待办", "任务")):
        if "拖" in text:
            return "可拖拽项目看板"
        if "优先级" in text:
            return "优先级项目看板"
        if "截止" in text:
            return "带截止日的看板"
        return "项目看板"
    if any(word in text for word in ("主页", "简历", "作品集", "个人介绍")):
        if "工程师" in text:
            return "工程师个人主页"
        return "个人主页"
    if any(word in text for word in ("房贷", "月供", "还款")):
        return "房贷月供计算"
    short = text
    for prefix in ("请帮我", "帮我做", "帮我", "我要一个", "我要", "做一个", "做一", "一个能", "一个"):
        if short.startswith(prefix):
            short = short[len(prefix):]
            break
    short = short.strip("的 ")
    if len(short) > 12:
        short = short[:12].rstrip()
    return short or "一页小工具"


def _complete_text(system: str, user: str, temperature: float, max_tokens: int = 64) -> str:
    return _chat(system, user, temperature, max_tokens)


def _complete(system: str, user: str, temperature: float) -> str:
    last_error: Optional[BaseException] = None
    for max_tokens in (12288, 16384):
        try:
            return extract_html(_chat(system, user, temperature, max_tokens))
        except TruncatedOutput as exc:
            last_error = exc
            continue
    if last_error is not None:
        raise last_error
    raise RuntimeError("模型输出被截断")


def _chat(system: str, user: str, temperature: float, max_tokens: int) -> str:
    base = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com").strip().rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    timeout = float(os.environ.get("LLM_TIMEOUT", "90"))
    response = httpx.post(
        base + "/chat/completions",
        headers={"Authorization": "Bearer %s" % os.environ.get("LLM_API_KEY", "").strip()},
        json={
            "model": model_name(),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
        timeout=timeout,
    )
    if response.status_code in (401, 403):
        raise RuntimeError("API Key 被拒绝")
    if response.status_code >= 400:
        raise RuntimeError("模型接口返回 %s" % response.status_code)
    choice = response.json()["choices"][0]
    if choice.get("finish_reason") == "length":
        raise TruncatedOutput("模型输出被截断")
    return choice["message"]["content"]


def retryable(exc: BaseException) -> bool:
    message = str(exc)
    if "API Key" in message:
        return False
    if message.startswith("模型接口返回 4") and "429" not in message:
        return False
    if isinstance(exc, TruncatedOutput):
        return True
    if isinstance(exc, (httpx.HTTPError, RuntimeError, TimeoutError)):
        return True
    return False


def extract_html(text: str) -> str:
    raw = (text or "").strip()
    fences = [
        piece.strip()
        for piece in re.findall(r"```(?:html)?\s*(.*?)```", raw, re.IGNORECASE | re.DOTALL)
    ]
    chosen = None
    for piece in fences:
        if "<html" in piece.lower():
            chosen = piece
            break
    if chosen is None and fences:
        chosen = fences[0]
    if chosen is not None:
        raw = chosen
    lower = raw.lower()
    start = lower.find("<!doctype")
    if start < 0:
        start = lower.find("<html")
    if start > 0:
        raw = raw[start:]
    end = raw.lower().rfind("</html>")
    if end >= 0:
        raw = raw[: end + len("</html>")]
    if "<html" not in raw.lower() or "</html>" not in raw.lower():
        raise RuntimeError("模型没有返回完整 HTML")
    if len(raw.encode("utf-8")) > 200000:
        raise RuntimeError("模型返回的页面过大")
    return raw


def failure_reason(exc: BaseException) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "模型超时"
    if isinstance(exc, httpx.HTTPError):
        return "模型接口连不上"
    message = str(exc).strip() or exc.__class__.__name__
    return message[:80]
