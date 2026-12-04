import { useEffect, useRef } from "react";

export function ProjectMenu({
  open,
  onToggle,
  onClose,
  onRename,
  onDelete,
}: {
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  onRename: () => void;
  onDelete: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onPointer(event: MouseEvent) {
      if (root.current && !root.current.contains(event.target as Node)) onClose();
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, onClose]);

  return (
    <div className="project-more" ref={root}>
      <button type="button" className="more-btn" aria-label="更多" aria-expanded={open} onClick={onToggle}>
        <span className="more-dots" aria-hidden="true">
          ···
        </span>
      </button>
      {open && (
        <div className="project-menu" role="menu">
          <button type="button" role="menuitem" onClick={onRename}>
            重命名
          </button>
          <button type="button" role="menuitem" className="danger" onClick={onDelete}>
            删除
          </button>
        </div>
      )}
    </div>
  );
}
