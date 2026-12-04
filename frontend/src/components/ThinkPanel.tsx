import { useEffect, useRef, useState } from "react";

export function ThinkPanel({
  steps,
  live = false,
}: {
  steps: Array<{ name: string; detail: string; ok?: boolean }>;
  live?: boolean;
}) {
  const [open, setOpen] = useState(live);
  const [visible, setVisible] = useState(live ? 1 : steps.length);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!live) {
      setVisible(steps.length);
      setOpen(false);
      return;
    }
    setOpen(true);
    setVisible(1);
  }, [live, steps.length]);

  useEffect(() => {
    if (!live || visible >= steps.length) return;
    const timer = window.setTimeout(() => {
      setVisible((count) => Math.min(count + 1, steps.length));
    }, 900);
    return () => window.clearTimeout(timer);
  }, [live, visible, steps.length]);

  useEffect(() => {
    if (!live) return;
    panelRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [live, visible]);

  const shown = steps.slice(0, visible).map((step, index) => {
    if (!live) {
      return { ...step, status: step.ok === false ? "bad" : "done" };
    }
    if (index < visible - 1) return { ...step, status: "done" };
    return { ...step, status: "run" };
  });

  const label = live
    ? visible >= steps.length
      ? `正在处理第 ${steps.length} 步`
      : `正在处理 · ${visible}/${steps.length}`
    : `已处理${steps.length}步`;

  return (
    <div className={live ? "think live" : "think"} ref={panelRef}>
      <button
        type="button"
        className="think-header"
        aria-expanded={live || open}
        disabled={live}
        onClick={() => {
          if (!live) setOpen((value) => !value);
        }}
      >
        <span className={live ? "think-mark run" : "think-mark"} aria-hidden="true">
          {!live && (
            <svg viewBox="0 0 1024 1024" width="16" height="16" focusable="false">
              <path
                fill="currentColor"
                d="M649.472 392.704a32 32 0 0 1 45.248 45.376l-224.448 223.872a32.128 32.128 0 0 1-45.248-0.064l-95.104-95.36-4.032-5.056a32 32 0 0 1 44.352-44.224l5.12 4.096 72.32 72.64 201.792-201.28z"
              />
              <path
                fill="currentColor"
                d="M512 96c114.88 0 218.88 46.592 294.144 121.792A414.912 414.912 0 0 1 928 512a414.72 414.72 0 0 1-121.856 294.144A414.72 414.72 0 0 1 512 928a414.912 414.912 0 0 1-294.208-121.856A414.784 414.784 0 0 1 96 512c0-114.88 46.592-218.944 121.792-294.208A414.848 414.848 0 0 1 512 96zm0 64a350.72 350.72 0 0 0-248.896 103.104A350.72 350.72 0 0 0 160 512a350.72 350.72 0 0 0 103.104 248.896A350.72 350.72 0 0 0 512 864a350.784 350.784 0 0 0 248.896-103.104A350.784 350.784 0 0 0 864 512a350.72 350.72 0 0 0-103.104-248.896A350.72 350.72 0 0 0 512 160z"
              />
            </svg>
          )}
        </span>
        <span className="think-label">{label}</span>
        {!live && <span className={open ? "think-caret open" : "think-caret"} aria-hidden="true">▾</span>}
      </button>
      {(live || open) && (
        <div className="think-body">
          {shown.map((step, index) => (
            <div key={step.name + "-" + index} className={"think-step " + step.status}>
              <div className="think-rail" aria-hidden="true">
                <span className={"think-dot " + step.status} />
                {index < shown.length - 1 && <span className="think-line" />}
              </div>
              <div className="think-copy">
                <p className="think-note">{step.detail}</p>
                <div className="think-action">
                  <strong>{step.name}</strong>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
