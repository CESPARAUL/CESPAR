"use client";

import { useMemo, useState } from "react";
import type { WeatherPoint } from "@/types";
import { timeTicks } from "@/lib/time-ticks";

type Key = Exclude<keyof WeatherPoint, "timestamp">;
export type Series = { key: Key; label: string; color: string; kind?: "line" | "bars" | "dots" };

const WIDTH = 800;
const HEIGHT = 220;
const PAD = { top: 16, right: 16, bottom: 28, left: 48 };
const MAX_TICKS = 12;
const COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];

export function compass(deg: number | null) {
  return deg == null ? "—" : COMPASS[Math.round(deg / 22.5) % 16];
}

/** One weather chart: lines, rain bars or wind-direction dots, with an
 * optional shaded band (temperature high/low). Points are spaced evenly by
 * index like the magnetometer charts; gaps in the data break the line. */
export function WeatherChart({
  points, series, band, label, unit, theme = "dark", fixedRange, note,
}: {
  points: WeatherPoint[];
  series: Series[];
  band?: { lo: Key; hi: Key; color: string };
  label: string;
  unit: string;
  theme?: "dark" | "light";
  fixedRange?: [number, number];
  note?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const grid = theme === "dark" ? "rgba(255,255,255,0.08)" : "rgba(15,23,42,0.1)";
  const axis = theme === "dark" ? "rgba(255,255,255,0.4)" : "rgba(15,23,42,0.45)";
  const cross = theme === "dark" ? "rgba(255,255,255,0.25)" : "rgba(15,23,42,0.25)";
  const innerW = WIDTH - PAD.left - PAD.right;
  const innerH = HEIGHT - PAD.top - PAD.bottom;

  const view = useMemo(() => {
    const keys: Key[] = [...series.map((s) => s.key), ...(band ? [band.lo, band.hi] : [])];
    const values = points.flatMap((p) => keys.map((k) => p[k])).filter((v): v is number => v != null);
    const bars = series.some((s) => s.kind === "bars");
    let [min, max] = fixedRange ?? [values.length ? Math.min(...values) : 0, values.length ? Math.max(...values) : 1];
    if (bars) min = 0;
    if (max - min < 1e-9) max = min + 1;
    const pad = fixedRange || bars ? 0 : (max - min) * 0.08;
    min -= pad;
    max += pad;
    const xAt = (i: number) => PAD.left + (points.length > 1 ? (i / (points.length - 1)) * innerW : innerW / 2);
    const yAt = (v: number) => PAD.top + innerH - ((v - min) / (max - min)) * innerH;
    const line = (k: Key) => {
      let d = "";
      let open = false;
      points.forEach((p, i) => {
        const v = p[k];
        if (v == null) { open = false; return; }
        d += `${open ? "L" : "M"}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`;
        open = true;
      });
      return d;
    };
    let bandPath = "";
    if (band) {
      const idx = points.map((p, i) => i).filter((i) => points[i][band.lo] != null && points[i][band.hi] != null);
      if (idx.length > 1) {
        bandPath = idx.map((i, n) => `${n ? "L" : "M"}${xAt(i).toFixed(1)},${yAt(points[i][band.hi] as number).toFixed(1)}`).join("")
          + [...idx].reverse().map((i) => `L${xAt(i).toFixed(1)},${yAt(points[i][band.lo] as number).toFixed(1)}`).join("") + "Z";
      }
    }
    const ticks = timeTicks(points.map((p) => p.timestamp), MAX_TICKS);
    return { min, max, xAt, yAt, line, bandPath, ticks };
  }, [points, series, band, fixedRange, innerW, innerH]);

  if (points.length === 0) {
    return (
      <div className="flex h-[220px] items-center justify-center rounded-xl border border-[var(--mag-card-border)] bg-[var(--mag-card-bg)] text-sm text-[var(--mag-text-faint)]">
        No data in this window
      </div>
    );
  }
  const barW = Math.max(1, (innerW / Math.max(points.length, 1)) * 0.7);
  const h = hover != null ? points[hover] : null;
  const fmt = (s: Series, p: WeatherPoint) => {
    const v = p[s.key];
    if (v == null) return "—";
    return s.kind === "dots" ? `${compass(v)} (${Math.round(v)}°)` : `${v.toFixed(1)}${unit ? ` ${unit}` : ""}`;
  };

  return (
    <div className="rounded-xl border border-[var(--mag-card-border)] bg-[var(--mag-card-bg)] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="label-mono text-[11px] text-[var(--mag-text-secondary)]">{label}</span>
        <span className="label-mono text-[11px] text-[var(--mag-text-faint)]">
          {h
            ? `${new Date(h.timestamp).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC · ${series.map((s) => `${series.length > 1 ? `${s.label} ` : ""}${fmt(s, h)}`).join(" · ")}${band && h[band.hi] != null ? ` · hi ${(h[band.hi] as number).toFixed(1)} lo ${(h[band.lo] as number).toFixed(1)}` : ""}`
            : note ?? `${view.min.toFixed(0)}–${view.max.toFixed(0)} ${unit}`}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="mt-2 h-auto w-full"
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const relX = ((e.clientX - rect.left) / rect.width) * WIDTH;
          const i = Math.round(((relX - PAD.left) / innerW) * (points.length - 1));
          setHover(Math.max(0, Math.min(points.length - 1, i)));
        }}
      >
        {[0, 0.5, 1].map((t) => {
          const y = PAD.top + t * innerH;
          const v = view.max - t * (view.max - view.min);
          return (
            <g key={t}>
              <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y} y2={y} stroke={grid} strokeDasharray="4 6" />
              <text x={PAD.left - 6} y={y + 3} fontSize="10" fill={axis} textAnchor="end">
                {series[0]?.kind === "dots" ? compass(v) : v.toFixed(Math.abs(view.max - view.min) < 10 ? 1 : 0)}
              </text>
            </g>
          );
        })}
        {band && view.bandPath && <path d={view.bandPath} fill={band.color} opacity={0.18} />}
        {series.map((s) =>
          s.kind === "bars" ? (
            <g key={s.key}>
              {points.map((p, i) => {
                const v = p[s.key];
                if (!v) return null;
                const y = view.yAt(v);
                return <rect key={i} x={view.xAt(i) - barW / 2} y={y} width={barW} height={PAD.top + innerH - y} fill={s.color} rx={1} />;
              })}
            </g>
          ) : s.kind === "dots" ? (
            <g key={s.key}>
              {points.map((p, i) => (p[s.key] == null ? null : <circle key={i} cx={view.xAt(i)} cy={view.yAt(p[s.key] as number)} r={2} fill={s.color} opacity={0.75} />))}
            </g>
          ) : (
            <path key={s.key} d={view.line(s.key)} fill="none" stroke={s.color} strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" />
          ),
        )}
        {hover != null && <line x1={view.xAt(hover)} x2={view.xAt(hover)} y1={PAD.top} y2={HEIGHT - PAD.bottom} stroke={cross} />}
        {view.ticks.map((t) => (
          <g key={t.index}>
            <line x1={view.xAt(t.index)} x2={view.xAt(t.index)} y1={PAD.top} y2={HEIGHT - PAD.bottom} stroke={grid} />
            <text x={view.xAt(t.index)} y={HEIGHT - 8} fontSize="10" fontWeight={t.major ? 600 : 400} fill={axis} textAnchor="middle">
              {t.label}
            </text>
          </g>
        ))}
      </svg>
      {series.length > 1 && (
        <div className="mt-1 flex gap-4 text-[11px] text-[var(--mag-text-faint)]">
          {series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5">
              <span className="h-2 w-3 rounded-sm" style={{ background: s.color }} />
              {s.label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
