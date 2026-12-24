"use client";

import { useState, type ReactNode } from "react";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { Cell as Td, Row, Table } from "@/components/ui";
import { ASSET_CLASSES } from "@/lib/domain";
import { compactMoney, day, decimal, money } from "@/lib/format";
import type { Dashboard, Fund } from "@/lib/types";

const tick = { fill: "var(--muted)", fontSize: 12 };

function Tip({ title, rows }: { title: string; rows: { label: string; value: string; color?: string }[] }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2 text-sm shadow-lg">
      <p className="mb-1 text-muted">{title}</p>
      {rows.map((r) => (
        <p key={r.label} className="flex items-center gap-2">
          {r.color && <span className="size-2.5 rounded-sm" style={{ background: r.color }} />}
          <span className="num font-semibold">{r.value}</span> <span className="text-muted">{r.label}</span>
        </p>
      ))}
    </div>
  );
}

function ChartOrTable({ chart, table }: { chart: ReactNode; table: ReactNode }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <div>
      {asTable ? table : chart}
      <button onClick={() => setAsTable(!asTable)} className="cursor-pointer px-5 pb-4 text-sm text-muted underline hover:text-ink">
        {asTable ? "Show as chart" : "Show as table"}
      </button>
    </div>
  );
}

const SERIES = [
  { key: "submitted", label: "Submitted", color: "var(--series-2)" },
  { key: "settled", label: "Settled", color: "var(--series-1)" },
] as const;

export function WeeklyChart({ data }: { data: Dashboard["weekly"] }) {
  const rows = data.map((w) => ({ week: w.week, submitted: Number(w.submitted), settled: Number(w.settled) }));
  return (
    <ChartOrTable
      chart={
        <div>
          <ul className="flex gap-4 px-5 pb-2 text-sm text-muted">
            {SERIES.map((s) => (
              <li key={s.key} className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: s.color }} />{s.label}</li>
            ))}
          </ul>
          <div className="h-64 px-2 pb-2" role="img" aria-label="Commitments submitted and settled in each of the last twelve weeks">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rows} barGap={2} margin={{ left: 4, right: 12, top: 8 }}>
                <CartesianGrid vertical={false} stroke="var(--grid)" />
                <XAxis dataKey="week" tick={tick} tickLine={false} axisLine={{ stroke: "var(--line-strong)" }} minTickGap={24}
                  tickFormatter={(w: string) => new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(w))} />
                <YAxis tick={tick} tickLine={false} axisLine={false} width={54} tickFormatter={(v: number) => compactMoney(v)} />
                <Tooltip
                  cursor={{ fill: "var(--raised)" }}
                  content={({ active, payload, label }) =>
                    active && payload?.length ? (
                      <Tip title={`Week of ${day(String(label))}`} rows={SERIES.map((s) => ({ label: s.label, color: s.color, value: money(payload[0]!.payload[s.key]) }))} />
                    ) : null}
                />
                {SERIES.map((s) => (
                  <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color} maxBarSize={16} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      }
      table={
        <Table label="Weekly commitments" head={["Week of", { label: "Submitted", right: true }, { label: "Settled", right: true }]}>
          {rows.map((r) => <Row key={r.week}><Td>{day(r.week)}</Td><Td right>{money(r.submitted)}</Td><Td right>{money(r.settled)}</Td></Row>)}
        </Table>
      }
    />
  );
}

/** One measure across four classes, so length carries the value and one colour is enough. */
export function AssetClassBars({ data }: { data: { asset_class: string; value: string }[] }) {
  const top = Math.max(1, ...data.map((d) => Number(d.value)));
  const total = data.reduce((n, d) => n + Number(d.value), 0) || 1;
  return (
    <ul className="space-y-4 px-5 pb-5">
      {data.map((d) => (
        <li key={d.asset_class} title={money(d.value)}>
          <div className="flex justify-between gap-4 text-sm">
            <span>{ASSET_CLASSES[d.asset_class]?.label ?? d.asset_class}</span>
            <span className="num"><span className="font-semibold">{compactMoney(d.value)}</span> <span className="text-muted">{Math.round((Number(d.value) / total) * 100)}%</span></span>
          </div>
          <div className="mt-1.5 h-2.5"><div className="h-full rounded-r-[4px] bg-series-1" style={{ width: `${(Number(d.value) / top) * 100}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}

export function NavLine({ fund }: { fund: Fund }) {
  const rows = fund.nav_history.map((n) => ({ date: n.date, nav: Number(n.nav) }));
  return (
    <div className="h-16" role="img" aria-label={`Net asset value from ${rows[0]?.nav} to ${rows.at(-1)?.nav}`}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={rows} margin={{ top: 6, right: 6, bottom: 6, left: 6 }}>
          <YAxis hide domain={["dataMin", "dataMax"]} />
          <Tooltip
            cursor={{ stroke: "var(--line-strong)" }}
            content={({ active, payload }) => active && payload?.length ? (
              <Tip title={day(payload[0]!.payload.date)} rows={[{ label: "per unit", value: `$${decimal(payload[0]!.payload.nav)}` }]} />
            ) : null}
          />
          <Line dataKey="nav" stroke="var(--series-1)" strokeWidth={2} strokeLinecap="round" isAnimationActive={false}
            dot={false} activeDot={{ r: 4, fill: "var(--series-1)", stroke: "var(--surface)", strokeWidth: 2 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
