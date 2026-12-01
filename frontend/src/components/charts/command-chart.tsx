"use client";

import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { format } from "date-fns";

function ChartTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-line bg-surface px-3 py-2 shadow-lift">
      <p className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-muted">
        {label ? format(new Date(label), "MMM d, HH:mm") : ""}
      </p>
      {payload.map((item: any) => (
        <p key={item.dataKey} className="flex items-center gap-2 text-[11.5px] text-ink-soft">
          <span className="h-1.5 w-1.5 rounded-full" style={{ background: item.color }} />
          <span className="capitalize">{item.name}</span>
          <span className="ml-auto font-semibold text-ink tabular">{item.value}</span>
        </p>
      ))}
    </div>
  );
}

export function CommandAreaChart({
  data,
  height = 260,
}: {
  data: { bucket: string; total: number; success: number; failed: number }[];
  height?: number;
}) {
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
          <defs>
            <linearGradient id="commandsTotal" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#F26B3A" stopOpacity={0.28} />
              <stop offset="100%" stopColor="#F26B3A" stopOpacity={0.01} />
            </linearGradient>
            <linearGradient id="commandsSuccess" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#0E4B57" stopOpacity={0.2} />
              <stop offset="100%" stopColor="#0E4B57" stopOpacity={0.01} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="#EFEBE3" strokeDasharray="3 6" />
          <XAxis
            dataKey="bucket"
            tickLine={false}
            axisLine={false}
            tick={{ fontSize: 10, fill: "#98A1AA" }}
            tickFormatter={(value) => (value ? format(new Date(value), "HH:mm") : "")}
            minTickGap={28}
          />
          <YAxis
            tickLine={false}
            axisLine={false}
            width={44}
            tick={{ fontSize: 10, fill: "#98A1AA" }}
            allowDecimals={false}
          />
          <Tooltip content={<ChartTooltip />} cursor={{ stroke: "#DED9CE", strokeDasharray: "4 4" }} />
          <Area
            type="monotone"
            dataKey="total"
            name="Total"
            stroke="#F26B3A"
            strokeWidth={2.2}
            fill="url(#commandsTotal)"
            dot={false}
            activeDot={{ r: 4, fill: "#F26B3A", stroke: "#fff", strokeWidth: 2 }}
            animationDuration={900}
          />
          <Area
            type="monotone"
            dataKey="success"
            name="Success"
            stroke="#0E4B57"
            strokeWidth={1.7}
            fill="url(#commandsSuccess)"
            dot={false}
            animationDuration={1100}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function DailyBars({
  data,
  height = 160,
}: {
  data: { bucket: string; total: number }[];
  height?: number;
}) {
  const max = Math.max(...data.map((item) => item.total), 1);
  return (
    <div className="flex items-end gap-2" style={{ height }}>
      {data.map((item, index) => (
        <div key={item.bucket ?? index} className="group flex flex-1 flex-col items-center gap-2">
          <div className="relative flex w-full flex-1 items-end overflow-hidden rounded-t-lg bg-[#F3F0E9]">
            <div
              className="w-full rounded-t-lg bg-gradient-to-t from-coral/70 to-coral transition-all duration-700 group-hover:from-teal group-hover:to-teal-400"
              style={{ height: `${Math.max(6, (item.total / max) * 100)}%` }}
            />
            <span className="absolute -top-6 left-1/2 hidden -translate-x-1/2 rounded bg-ink px-1.5 py-0.5 text-[9px] font-semibold text-white group-hover:block">
              {item.total}
            </span>
          </div>
          <span className="text-[9px] font-medium text-muted">
            {item.bucket ? format(new Date(item.bucket), "EEE") : ""}
          </span>
        </div>
      ))}
    </div>
  );
}
