import html
import re
from pathlib import Path
from typing import Dict, Tuple

import llm


TEMPLATES = Path(__file__).resolve().parent / "templates"

KINDS = (
    ("kanban", ("看板", "待办", "任务", "todo", "kanban")),
    ("homepage", ("主页", "简历", "个人介绍", "作品集", "个人主页")),
    ("mortgage", ("房贷", "月供", "提前还款", "还款")),
)

DRAG_CARD = """
        el.draggable = true;
        el.addEventListener("dragstart", function (event) {
          event.dataTransfer.setData("text/plain", card.id);
        });
"""

DRAG_COLUMN = """
      section.addEventListener("dragover", function (event) { event.preventDefault(); });
      section.addEventListener("drop", function (event) {
        event.preventDefault();
        var id = event.dataTransfer.getData("text/plain");
        var found = null;
        state.cards.forEach(function (card) { if (card.id === id) found = card; });
        if (!found) return;
        found.col = col;
        save();
        render();
      });
"""

VARIANTS = {
    "A": {
        "accent": "#0f6e56",
        "density": "comfortable",
        "extra": "0",
        "empty_hint": "用右移放进来",
        "drag_card": "",
        "drag_column": "",
    },
    "B": {
        "accent": "#9a3412",
        "density": "compact",
        "extra": "1",
        "empty_hint": "拖到这里",
        "drag_card": DRAG_CARD,
        "drag_column": DRAG_COLUMN,
    },
}

COLORS = (
    ("蓝", "#1d4ed8"),
    ("绿", "#15803d"),
    ("红", "#b91c1c"),
    ("橙", "#c2410c"),
)


def choose_kind(prompt: str) -> str:
    lowered = prompt.lower()
    for kind, words in KINDS:
        for word in words:
            if word in prompt or word in lowered:
                return kind
    return "generic"


def render_mock(prompt: str, storage_key: str, lane: str) -> str:
    kind = choose_kind(prompt)
    variant = VARIANTS[lane]
    raw = (TEMPLATES / ("%s.html" % kind)).read_text(encoding="utf-8")
    title = _title(prompt, kind)
    return (
        raw.replace("@@ACCENT@@", variant["accent"])
        .replace("@@DENSITY@@", variant["density"])
        .replace("@@EXTRA@@", variant["extra"])
        .replace("@@EMPTY_HINT@@", variant["empty_hint"])
        .replace("@@DRAG_CARD@@", variant["drag_card"])
        .replace("@@DRAG_COLUMN@@", variant["drag_column"])
        .replace("@@STORAGE_KEY@@", storage_key)
        .replace("@@TITLE@@", html.escape(title))
        .replace("@@PROMPT@@", html.escape(page_blurb(prompt)))
    )


def page_blurb(prompt: str) -> str:
    return llm.summarize_title(prompt, "project")


def style_tweak(page: str, instruction: str, offline: bool = True) -> Tuple[str, str]:
    for word, color in COLORS:
        if word not in instruction:
            continue
        updated, count = re.subn(
            r"(--accent\s*:\s*)#[0-9a-fA-F]{3,8}",
            r"\g<1>" + color,
            page,
            count=1,
        )
        if count == 0:
            raise ValueError("这版页面没有 --accent，示例模式改不了主色")
        return updated, "没有调用模型，已把主色改成%s。" % word
    if offline:
        raise ValueError("没有配置模型。示例模式可以改主色，在修改意见里写蓝、绿、红或橙。")
    raise ValueError("模型没有改成，示例模式只能改主色：蓝、绿、红或橙。")


def _title(prompt: str, kind: str) -> str:
    names: Dict[str, str] = {
        "kanban": "项目看板",
        "homepage": "个人主页",
        "mortgage": "房贷月供",
        "generic": "一页小工具",
    }
    if kind != "generic":
        return names[kind]
    text = " ".join(prompt.split())
    if len(text) > 32:
        return text[:32] + "…"
    return text or names["generic"]
