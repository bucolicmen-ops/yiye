import { FormEvent } from "react";

export function Composer({
  value,
  busy,
  onChange,
  onSubmit,
}: {
  value: string;
  busy: boolean;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
}) {
  return (
    <form className="composer" onSubmit={onSubmit}>
      <div className={value.trim() ? "composer-box filled" : "composer-box"}>
        <textarea
          id="instruction"
          className="composer-input"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              if (!busy && value.trim()) {
                event.currentTarget.form?.requestSubmit();
              }
            }
          }}
          aria-label="修改说明"
          placeholder="继续描述你想改的地方（Enter 发送，Shift+Enter 换行）"
          maxLength={1000}
          rows={2}
        />
        <div className="composer-bar">
          <button
            className="composer-send"
            type="submit"
            disabled={busy || !value.trim()}
            aria-label={busy ? "正在改" : "发送"}
          >
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false">
              <path
                d="M8 12.5V3.5M4.8 6.6 8 3.4l3.2 3.2"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.7"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>
        </div>
      </div>
    </form>
  );
}
