import { Version } from "../api";

export function VersionCard({
  version,
  viewing,
  disabled,
  downloadHref,
  copied,
  onView,
  onCopyShare,
}: {
  version: Version;
  viewing: boolean;
  disabled: boolean;
  downloadHref: string;
  copied: boolean;
  onView: () => void;
  onCopyShare: () => void;
}) {
  const matched = version.label.match(/^版本\s*(\d+)[:：]\s*(.*)$/);
  const index = matched?.[1] || "";
  const summary = matched?.[2] || version.label;
  return (
    <article className={viewing ? "version-card on" : "version-card"} aria-current={viewing ? "true" : undefined}>
      <button
        type="button"
        className="version-card-main"
        aria-label={version.label + "，查看预览"}
        disabled={disabled}
        onClick={onView}
      >
        <span className="version-card-body">
          <strong>版本 {index || "·"}</strong>
          <span className="version-card-sub">{summary}</span>
        </span>
        <span className="version-card-action">
          <svg className="version-card-action-icon" viewBox="0 0 1024 1024" aria-hidden="true" focusable="false">
            <path
              fill="currentColor"
              d="M91.84 798.848a32 32 0 0 0 64 0 346.816 346.816 0 0 1 328.96-346.24l17.856-0.512h315.008l-137.408 137.408a32 32 0 1 0 45.248 45.248l192-192a32 32 0 0 0 0-45.248l-192-192a32 32 0 1 0-45.248 45.248l137.408 137.344H502.656l-21.184 0.64a410.752 410.752 0 0 0-389.632 410.112z"
            />
          </svg>
          <span className="version-card-action-text">查看预览</span>
        </span>
      </button>
      <div className="version-card-tools">
        {version.share_token ? (
          <button type="button" className="version-card-tool" disabled={disabled} onClick={onCopyShare}>
            {copied ? "已复制" : "复制分享链接"}
          </button>
        ) : null}
        <a className="version-card-tool" href={downloadHref}>
          下载这一版
        </a>
      </div>
    </article>
  );
}
