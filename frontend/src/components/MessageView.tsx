import { BriefPayload, Message, StepsPayload } from "../api";
import { GlyphBadge } from "./GlyphBadge";
import { ThinkPanel } from "./ThinkPanel";

function isBrief(message: Message): message is Message & { payload: BriefPayload } {
  return message.kind === "brief" && !!message.payload && "audience" in message.payload;
}

function isSteps(message: Message): message is Message & { payload: StepsPayload } {
  return message.kind === "steps" && !!message.payload && "steps" in message.payload;
}

export function MessageView({
  message,
  openThink = false,
}: {
  message: Message;
  openThink?: boolean;
}) {
  if (isBrief(message)) {
    return (
      <article className="agent mike">
        <p className="agent-who">
          <GlyphBadge className="avatar mike" size={22} fontSize={11} dy={-0.6}>
            M
          </GlyphBadge>
          <span>Mike</span>
          <span className="agent-role">组长</span>
        </p>
        <dl className="brief">
          <dt>给谁用</dt>
          <dd>{message.payload.audience}</dd>
          <dt>要做成</dt>
          <dd>{message.payload.goal}</dd>
          <dt>偏好</dt>
          <dd>{message.payload.preferences.join("；")}</dd>
        </dl>
      </article>
    );
  }
  if (isSteps(message)) {
    return (
      <article className="agent">
        <p className="agent-who">
          <GlyphBadge className="avatar alex" size={22} fontSize={11} dy={-0.6}>
            A
          </GlyphBadge>
          <span>Alex</span>
          <span className="agent-role">工程师</span>
        </p>
        <ThinkPanel
          defaultOpen={openThink}
          steps={message.payload.steps.map((step) => ({
            name: step.name,
            detail: step.detail,
            ok: step.ok,
            kind: step.kind,
            extras: step.extras,
          }))}
        />
        <p className="agent-summary">{message.content}</p>
      </article>
    );
  }
  if (message.author === "user" || message.role === "user") {
    return (
      <article className="bubble user">
        <p>{message.content}</p>
      </article>
    );
  }
  return (
    <article className="agent">
      <p className="agent-who">
        <GlyphBadge className="avatar alex" size={22} fontSize={11} dy={-0.6}>
          A
        </GlyphBadge>
        <span>Alex</span>
        <span className="agent-role">工程师</span>
      </p>
      <p className="agent-summary">{message.content}</p>
    </article>
  );
}

export function PendingSteps({ label }: { label: string }) {
  const steps =
    label.indexOf("修改") >= 0
      ? [
          {
            name: "对照修改意见",
            detail: "我先按你的修改意见拆任务，定位要动的区块和样式。",
            kind: "terminal",
          },
          {
            name: "定位相关区块",
            detail: "正在找出标题、控件和写死样式，避免误伤未点名的部分。",
            kind: "terminal",
          },
          {
            name: "更新页面结构",
            detail: "按意见调整结构与文案，并保持原有布局节奏。",
            kind: "file",
            extras: ["校对文案", "校对层级"],
          },
          {
            name: "更新样式细节",
            detail: "同步颜色、间距与状态样式，让整页观感一致。",
            kind: "file",
            extras: ["状态色", "间距", "控件反馈"],
          },
          {
            name: "写出完整页面",
            detail: "把改动收成单文件 HTML，CSS/JS 仍内联。",
            kind: "file",
          },
          {
            name: "检查能否点击",
            detail: "改完后核对页面还能点、能输入。",
            kind: "check",
          },
          {
            name: "检查会不会保存",
            detail: "再确认刷新之后数据还在。",
            kind: "check",
          },
        ]
      : [
          {
            name: "拆成两路方案",
            detail: "我会并行写视觉优先和交互优先两个版本，再用同一套规则打分择优。",
            kind: "terminal",
          },
          {
            name: "写视觉优先版",
            detail: "这一路偏重版式、色彩与层次，先把页面骨架和主视觉搭起来。",
            kind: "file",
            extras: ["样式令牌", "首屏层次", "组件质感"],
          },
          {
            name: "写交互优先版",
            detail: "这一路偏重可点控件与操作路径，保证输入、点击和状态反馈清楚。",
            kind: "file",
            extras: ["表单控件", "状态反馈", "操作路径"],
          },
          {
            name: "收束完整 HTML",
            detail: "两路都收成可单独打开的单文件页面。",
            kind: "file",
          },
          {
            name: "检查能否点击",
            detail: "接着核对页面里有没有可点、可输入的控件。",
            kind: "check",
          },
          {
            name: "检查会不会保存",
            detail: "再确认数据会写进 localStorage。",
            kind: "check",
          },
          {
            name: "打分择优",
            detail: "最后用同一套规则给两版打分并选用更好的一版。",
            kind: "score",
          },
        ];
  return (
    <article className="agent pending">
      <p className="agent-who">
        <GlyphBadge className="avatar alex" size={22} fontSize={11} dy={-0.6}>
          A
        </GlyphBadge>
        <span>Alex</span>
        <span className="agent-role">工程师</span>
      </p>
      <ThinkPanel steps={steps} live />
    </article>
  );
}
