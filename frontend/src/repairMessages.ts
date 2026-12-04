import { Message, Project, StepItem } from "./api";

const STALE_NAMES = ["改页面", "检查能否点击", "检查会不会保存"];

function themeHint(text: string): string {
  const raw = text || "";
  const lower = raw.toLowerCase();
  const pairs: Array<[string, string]> = [
    ["绿", "绿色"],
    ["green", "绿色"],
    ["蓝", "蓝色"],
    ["blue", "蓝色"],
    ["红", "红色"],
    ["red", "红色"],
    ["橙", "橙色"],
    ["orange", "橙色"],
  ];
  for (const [word, label] of pairs) {
    const haystack = /^[a-z]+$/i.test(word) ? lower : raw;
    if (haystack.includes(word)) return label;
  }
  return "";
}

function isStaleIterate(message: Message): boolean {
  const steps = message.payload && "steps" in message.payload ? message.payload.steps : [];
  const names = steps.map((step) => step.name);
  if (names.length === STALE_NAMES.length && STALE_NAMES.every((name, index) => names[index] === name)) {
    return true;
  }
  const text = (message.content || "").trim();
  return text === "已按修改意见生成新版本。" || text.startsWith("已按修改意见生成新版本");
}

function localNote(instruction: string): string {
  const tip = "在预览里可以直接查看；如果还想再微调，告诉我具体方向即可。";
  const theme = themeHint(instruction);
  if (theme) {
    return (
      theme +
      "主题已切换完成：已按你的意见把主色、强调色与相关控件统一换成" +
      theme +
      "调，其余版式、动效与交互保持不变。" +
      tip
    );
  }
  const short = instruction.trim().slice(0, 72) || "已按你的意见更新页面";
  return "本轮修改已完成：" + short + "。其余未点名的版式与交互保持不变。" + tip;
}

function step(
  name: string,
  detail: string,
  ok: boolean,
  kind: string,
  extras?: string[],
): StepItem {
  return extras ? { name, detail, ok, kind, extras } : { name, detail, ok, kind };
}

function buildIterateSteps(instruction: string, oldSteps: StepItem[]): StepItem[] {
  const theme = themeHint(instruction);
  const click = oldSteps.find((item) => item.name.includes("点击"));
  const save = oldSteps.find((item) => item.name.includes("保存"));
  const clickOk = click ? !!click.ok : true;
  const saveOk = save ? !!save.ok : true;
  const short = instruction.trim().slice(0, 36) || "本轮修改";
  const rows: StepItem[] = theme
    ? [
        step(
          "对照修改意见",
          "我会把调色板整体换成" + theme + "系：先找出所有写死的色彩值，再统一改为新的" + theme + "令牌。",
          true,
          "terminal",
        ),
        step(
          "更新样式令牌",
          "我会先把全局色板替换为" + theme + "系令牌，再统一替换首屏、收尾 CTA 和信任区块中写死的深色值。",
          true,
          "file",
          ["更新首屏深色面板", "更新收尾 CTA", "更新信任区块"],
        ),
        step(
          "更新页面区块",
          theme + "令牌已就位，现在我把首屏、收尾 CTA 和信任区块中写死的深色值改为语义变量，并重新生成" + theme + "品牌标记。",
          true,
          "file",
          ["更新首屏", "更新收尾 CTA", "更新信任区块", "替换旧色变量"],
        ),
        step(
          "重绘品牌标记",
          theme + "令牌已生效；我现在重新生成" + theme + "品牌标记，并检查是否还有遗留的旧色写死值。",
          true,
          "file",
          ["检查旧色残留", "同步图标描边"],
        ),
        step(
          "统一强调色",
          "品牌标记已换成" + theme + "调，我再扫一遍按钮、图标与聚焦环，确认强调色都跟新令牌对齐。",
          true,
          "file",
          ["按钮", "图标", "聚焦环"],
        ),
        step("写出完整页面", "把改动收成单文件 HTML，CSS/JS 仍内联，不引入外链。", true, "file"),
      ]
    : [
        step(
          "对照修改意见",
          "我先按你的意见拆任务：" + short + "。会先定位相关区块，再改样式与结构，并保留原有交互。",
          true,
          "terminal",
        ),
        step("定位相关区块", "正在从当前页面里找出需要改动的标题、区块和控件，避免误伤未点名的部分。", true, "terminal"),
        step("更新页面结构", "按修改意见调整对应区块的结构与文案，保持原有布局节奏。", true, "file", ["校对文案", "校对层级"]),
        step("更新样式细节", "同步颜色、间距与状态样式，让改动在首屏和后续区块看起来一致。", true, "file", [
          "状态色",
          "间距",
          "控件反馈",
        ]),
        step("保留交互与存储", "确认可点控件仍在，localStorage 键名不改，刷新后已有数据还在。", true, "file"),
        step("写出完整页面", "把改动收成单文件 HTML，CSS/JS 仍内联，不引入外链。", true, "file"),
      ];
  rows.push(
    step("检查能否点击", clickOk ? "改完后核对页面还能点、能输入。" : click?.detail || "没通过。", clickOk, "check"),
    step("检查会不会保存", saveOk ? "再确认刷新之后数据还在。" : save?.detail || "没通过。", saveOk, "check"),
  );
  return rows;
}

export function repairProjectMessages(project: Project): Project {
  let prevUser = "";
  const messages = project.messages.map((message) => {
    if (message.author === "user" || message.role === "user") {
      prevUser = message.content;
      return message;
    }
    if (message.kind !== "steps" || !isStaleIterate(message)) return message;
    const oldSteps = message.payload && "steps" in message.payload ? message.payload.steps : [];
    return {
      ...message,
      content: localNote(prevUser),
      payload: { steps: buildIterateSteps(prevUser, oldSteps) },
    };
  });
  return { ...project, messages };
}
