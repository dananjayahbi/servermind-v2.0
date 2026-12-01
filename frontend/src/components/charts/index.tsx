"use client";

import { motion } from "framer-motion";
import type { LucideIcon } from "lucide-react";
import { TrendingDown, TrendingUp } from "lucide-react";
import { cn } from "@/lib/utils";

export function Sparkline({
  data,
  color = "#F26B3A",
  height = 40,
  className,
  filled = true,
}: {
  data: number[];
  color?: string;
  height?: number;
  className?: string;
  filled?: boolean;
}) {
  const width = 220;
  const safe = data.length ? data : [0, 0];
  const max = Math.max(...safe, 1);
  const min = Math.min(...safe, 0);
  const span = Math.max(max - min, 1);
  const points = safe.map((value, index) => {
    const x = safe.length === 1 ? 0 : (index / (safe.length - 1)) * width;
    const y = height - 3 - ((value - min) / span) * (height - 7);
    return [x, y] as const;
  });
  const line = points.map(([x, y]) => `${x},${y}`).join(" ");
  const area = `M ${points[0][0]},${height} L ${line.replace(/,/g, " ")} L ${width},${height} Z`;
  const gradientId = `spark-${color.replace("#", "")}-${height}`;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className={cn("w-full", className)} style={{ height }} aria-hidden>
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.22" />
          <stop offset="100%" stopColor={color} stopOpacity="0.01" />
        </linearGradient>
      </defs>
      {filled ? <path d={area} fill={`url(#${gradientId})`} /> : null}
      <motion.polyline
        points={line}
        fill="none"
        stroke={color}
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        initial={{ pathLength: 0, opacity: 0.4 }}
        animate={{ pathLength: 1, opacity: 1 }}
        transition={{ duration: 1.1, ease: "easeOut" }}
      />
    </svg>
  );
}

export function MiniBars({
  data,
  color = "#0E4B57",
  height = 34,
}: {
  data: number[];
  color?: string;
  height?: number;
}) {
  const max = Math.max(...data, 1);
  return (
    <div className="flex items-end gap-[3px]" style={{ height }}>
      {data.map((value, index) => (
        <motion.span
          key={index}
          className="flex-1 rounded-t-[2px]"
          style={{ backgroundColor: color, opacity: 0.28 + (value / max) * 0.72 }}
          initial={{ height: 0 }}
          animate={{ height: `${Math.max(8, (value / max) * 100)}%` }}
          transition={{ duration: 0.6, delay: index * 0.015, ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

export type KpiTone = "coral" | "teal" | "mint" | "amber" | "violet" | "sky";

const toneMap: Record<KpiTone, { bg: string; text: string; line: string; chip: string; icon: string }> = {
  coral: { bg: "bg-coral-50", text: "text-coral-700", line: "#F26B3A", chip: "bg-coral/10 text-coral-700", icon: "bg-coral-50 text-coral" },
  teal: { bg: "bg-teal-50", text: "text-teal", line: "#0E4B57", chip: "bg-teal/5 text-teal", icon: "bg-teal-50 text-teal" },
  mint: { bg: "bg-mint/10", text: "text-[#177A46]", line: "#2FBF71", chip: "bg-mint/10 text-[#177A46]", icon: "bg-mint/10 text-[#177A46]" },
  amber: { bg: "bg-amber/10", text: "text-[#9A6411]", line: "#F2A93B", chip: "bg-amber/10 text-[#9A6411]", icon: "bg-amber/10 text-[#9A6411]" },
  violet: { bg: "bg-violet/10", text: "text-violet", line: "#7C5CFC", chip: "bg-violet/10 text-violet", icon: "bg-violet/10 text-violet" },
  sky: { bg: "bg-sky/10", text: "text-sky", line: "#3B9AE1", chip: "bg-sky/10 text-sky", icon: "bg-sky/10 text-sky" },
};

export function KpiCard({
  icon: Icon,
  label,
  value,
  suffix,
  sub,
  trend,
  tone = "coral",
  spark,
  delay = 0,
  children,
}: {
  icon: LucideIcon;
  label: string;
  value: string | number;
  suffix?: string;
  sub?: string;
  trend?: { value: number; label?: string };
  tone?: KpiTone;
  spark?: number[];
  delay?: number;
  children?: React.ReactNode;
}) {
  const palette = toneMap[tone];
  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, delay, ease: [0.2, 0.65, 0.3, 1] }}
      className="card card-hover group relative overflow-hidden p-5"
    >
      <div className="flex items-start justify-between">
        <div className={cn("flex h-10 w-10 items-center justify-center rounded-xl", palette.icon)}>
          <Icon size={17} />
        </div>
        {trend ? (
          <span
            className={cn(
              "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold",
              trend.value >= 0 ? "bg-mint/10 text-[#177A46]" : "bg-danger/10 text-danger",
            )}
          >
            {trend.value >= 0 ? <TrendingUp size={11} /> : <TrendingDown size={11} />}
            {Math.abs(trend.value).toFixed(1)}%
          </span>
        ) : null}
      </div>
      <div className="mt-4">
        <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-muted">{label}</p>
        <div className="mt-1 flex items-end gap-1.5">
          <span className="font-display text-[30px] font-bold leading-none tracking-tight text-ink tabular">{value}</span>
          {suffix ? <span className="pb-1 text-[12px] font-semibold text-muted">{suffix}</span> : null}
        </div>
        {sub ? <p className="mt-2 text-[11px] text-muted">{sub}</p> : null}
      </div>
      {children}
      {spark && spark.length > 1 ? (
        <div className="pointer-events-none absolute -bottom-1 right-0 w-[55%] opacity-80">
          <Sparkline data={spark} color={palette.line} height={54} />
        </div>
      ) : null}
      <div className={cn("absolute inset-x-0 bottom-0 h-[2px] origin-left scale-x-0 transition-transform duration-500 group-hover:scale-x-100", palette.bg)}>
        <div className="h-full w-1/3" style={{ backgroundColor: palette.line }} />
      </div>
    </motion.div>
  );
}

export function Donut({
  segments,
  size = 130,
  thickness = 12,
  centerLabel,
  centerValue,
}: {
  segments: { value: number; color: string; label: string }[];
  size?: number;
  thickness?: number;
  centerLabel?: string;
  centerValue?: string | number;
}) {
  const total = segments.reduce((sum, segment) => sum + segment.value, 0) || 1;
  const radius = (size - thickness) / 2;
  const circumference = 2 * Math.PI * radius;
  const prepared = segments.reduce<
    { value: number; color: string; label: string; length: number; offset: number }[]
  >((acc, segment) => {
    const previous = acc[acc.length - 1];
    const offset = previous ? previous.offset + previous.length : 0;
    acc.push({
      ...segment,
      length: (segment.value / total) * circumference,
      offset,
    });
    return acc;
  }, []);
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="#F1EEE7" strokeWidth={thickness} />
        {prepared.map((segment) => (
          <motion.circle
            key={segment.label}
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={segment.color}
            strokeWidth={thickness}
            strokeLinecap="round"
            strokeDasharray={`${segment.length} ${circumference - segment.length}`}
            strokeDashoffset={-segment.offset}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.8 }}
          />
        ))}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-display text-xl font-bold text-ink tabular">{centerValue}</span>
        <span className="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-muted">{centerLabel}</span>
      </div>
    </div>
  );
}
