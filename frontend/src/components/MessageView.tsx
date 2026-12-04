import { BriefPayload, Message, StepsPayload } from "../api";
import { GlyphBadge } from "./GlyphBadge";
import { ThinkPanel } from "./ThinkPanel";

function isBrief(message: Message): message is Message & { payload: BriefPayload } {
  return message.kind === "brief" && !!message.payload && "audience" in message.payload;
}

function isSteps(message: Message): message is Message & { payload: StepsPayload } {
  return message.kind === "steps" && !!message.payload && "steps" in message.payload;
}

export function MessageView({ message }: { message: Message }) {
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
          steps={message.payload.steps.map((step) => ({
            name: step.name,
            detail: step.detail,
            ok: step.ok,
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
          { name: "改页面", detail: "我先按你的修改意见改这一版页面。" },
          { name: "检查能否点击", detail: "改完后核对页面还能点、能输入。" },
          { name: "检查会不会保存", detail: "再确认刷新之后数据还在。" },
        ]
      : [
          { name: "写页面", detail: "我先按需求写出一个能单独打开的页面。" },
          { name: "检查能否点击", detail: "接着核对页面里有没有可点、可输入的控件。" },
          { name: "检查会不会保存", detail: "再确认数据会写进 localStorage。" },
          { name: "打分", detail: "最后用同一套规则给这一版打分。" },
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
