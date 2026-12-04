import re
from typing import Any, Dict, List


def prompt_kind(prompt: str) -> str:
    text = (prompt or "").lower()
    rules = (
        ("kanban", ("看板", "待办", "任务", "todo", "kanban")),
        ("homepage", ("主页", "简历", "个人介绍", "作品集", "个人主页")),
        ("mortgage", ("房贷", "月供", "提前还款", "还款")),
    )
    for kind, needles in rules:
        if any(needle.lower() in text if needle.isascii() else needle in (prompt or "") for needle in needles):
            return kind
    return "generic"


def score_html(html: str, prompt: str) -> Dict[str, Any]:
    text = html or ""
    lower = text.lower()
    checks: List[Dict[str, Any]] = []

    def add(name: str, ok: bool, points: int) -> None:
        checks.append({"name": name, "ok": bool(ok), "points": points if ok else 0})

    add("完整页面", "<html" in lower and "<body" in lower and "</html>" in lower, 20)
    add("能输入或点击", bool(re.search(r"<button|<input|<textarea|<select", lower)), 20)
    add("数据写入 localStorage", "localstorage" in lower, 20)
    add(
        "含移动端 viewport",
        bool(re.search(r'name=["\']viewport["\']', lower)) and "device-width" in lower,
        5,
    )

    external = bool(
        re.search(r"<script[^>]*\ssrc\s*=", lower)
        or re.search(r"<link[^>]*href\s*=\s*['\"]https?:", lower)
        or re.search(r"<img[^>]*src\s*=\s*['\"]https?:", lower)
        or "fetch(" in lower
        or "xmlhttprequest" in lower
        or "websocket" in lower
    )
    add("不依赖外网", not external, 15)

    size = len(text.encode("utf-8"))
    add("体积在 0.8KB 到 80KB", 800 <= size <= 80000, 5)

    kind = prompt_kind(prompt)
    if kind == "kanban":
        add("支持拖拽排序", "draggable" in lower, 10)
    else:
        add("有主色变量", "--accent" in lower or ":root" in lower, 10)

    grams = _grams(prompt)
    if not grams:
        overlap = 10
        covered = True
    else:
        hit = sum(1 for gram in grams if gram in text or gram in lower)
        ratio = hit / float(len(grams))
        overlap = int(round(10 * ratio))
        covered = ratio >= 0.3
    checks.append({"name": "覆盖需求里的用词", "ok": covered, "points": overlap})

    return {
        "total": sum(item["points"] for item in checks),
        "checks": checks,
        "bytes": size,
    }


def meets_minimum(scored: Dict[str, Any]) -> bool:
    required = {"完整页面", "能输入或点击", "数据写入 localStorage"}
    passed = {item["name"] for item in scored.get("checks", []) if item.get("ok")}
    return required <= passed


def _grams(prompt: str) -> List[str]:
    cjk = "".join(re.findall(r"[\u4e00-\u9fff]", prompt or ""))
    grams: List[str] = []
    seen = set()
    for index in range(len(cjk) - 1):
        gram = cjk[index : index + 2]
        if gram not in seen:
            seen.add(gram)
            grams.append(gram)
    for word in re.findall(r"[A-Za-z0-9]{3,}", prompt or ""):
        token = word.lower()
        if token not in seen:
            seen.add(token)
            grams.append(token)
    return grams
