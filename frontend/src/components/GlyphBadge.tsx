export function GlyphBadge({
  className,
  size,
  fontSize,
  dy = 0,
  children,
}: {
  className: string;
  size: number;
  fontSize: number;
  dy?: number;
  children: string;
}) {
  const mid = size / 2;
  return (
    <span className={className} aria-hidden="true">
      <svg viewBox={`0 0 ${size} ${size}`} focusable="false">
        <text
          x={mid}
          y={mid}
          dy={dy}
          textAnchor="middle"
          dominantBaseline="central"
          fontSize={fontSize}
        >
          {children}
        </text>
      </svg>
    </span>
  );
}
