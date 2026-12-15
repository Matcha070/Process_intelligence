import { useState } from "react";
import { formatNumber } from "../lib/format";
import type { KpiTrendPoint } from "../types";

interface Props {
  points: KpiTrendPoint[];
  unit: string;
  target?: number | null;
  height?: number;
  compact?: boolean;
}

/** One-series weekly trend: 2px line, 8px markers, hover tooltip, dashed target. */
export function TrendChart({ points, unit, target, height = 180, compact = false }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const data = points.filter((p) => p.value != null) as (KpiTrendPoint & { value: number })[];
  if (data.length < 2) return <p className="muted small">ข้อมูลไม่พอสำหรับแนวโน้ม</p>;

  const width = compact ? 260 : 640;
  const pad = compact ? { l: 4, r: 4, t: 8, b: 8 } : { l: 48, r: 12, t: 12, b: 28 };
  const values = data.map((p) => p.value);
  const lo = Math.min(0, ...values, target ?? Infinity);
  const hi = Math.max(...values, target ?? -Infinity) * 1.08 || 1;
  const x = (i: number) => pad.l + (i * (width - pad.l - pad.r)) / (data.length - 1);
  const y = (v: number) => pad.t + (1 - (v - lo) / (hi - lo)) * (height - pad.t - pad.b);
  const path = data.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join(" ");
  const ticks = compact ? [] : [lo, (lo + hi) / 2, hi];
  const h = hover != null ? data[hover] : null;

  return (
    <div className="trend" style={{ width: compact ? "100%" : undefined }}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width="100%"
        height={height}
        preserveAspectRatio="xMinYMid meet"
        role="img"
        aria-label={`แนวโน้มรายสัปดาห์ ${data.length} จุด`}
        onMouseLeave={() => setHover(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={width - pad.r} y1={y(t)} y2={y(t)} className="trend-grid" />
            <text x={pad.l - 6} y={y(t) + 4} className="trend-axis" textAnchor="end">
              {formatNumber(t)}
            </text>
          </g>
        ))}
        {target != null && (
          <line x1={pad.l} x2={width - pad.r} y1={y(target)} y2={y(target)} className="trend-target" />
        )}
        <path d={path} className="trend-line" />
        {hover != null && (
          <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={height - pad.b} className="trend-grid" />
        )}
        {data.map((p, i) => (
          <g key={p.period_start}>
            <circle cx={x(i)} cy={y(p.value)} r={hover === i ? 5 : compact ? 2.5 : 4} className="trend-dot" />
            <rect
              x={x(i) - (width - pad.l - pad.r) / (2 * (data.length - 1))}
              y={0}
              width={(width - pad.l - pad.r) / (data.length - 1)}
              height={height}
              fill="transparent"
              onMouseEnter={() => setHover(i)}
            />
          </g>
        ))}
        {!compact &&
          data.map((p, i) =>
            i % Math.ceil(data.length / 6) === 0 ? (
              <text key={p.period_start} x={x(i)} y={height - 8} className="trend-axis" textAnchor="middle">
                {p.period_start.slice(5)}
              </text>
            ) : null,
          )}
      </svg>
      {h && (
        <div className="trend-tip">
          สัปดาห์ {h.period_start}: <strong>{formatNumber(h.value)}</strong> {unit} · {h.n_cases} เคส
        </div>
      )}
    </div>
  );
}
