"use client";

import { BookOpen, Check, ShieldCheck, UserCheck, Wrench, X } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { useAct } from "@/components/act";
import { Button, Card, Tag } from "@/components/ui";
import { cn } from "@/lib/cn";
import { AGENTS } from "@/lib/domain";
import { words } from "@/lib/format";
import type { Answer } from "@/lib/types";

/** Each agent has its own shape as well as its own colour, so they can be told apart without colour. */
const SHAPES: Record<string, ReactNode> = {
  supervisor: <><circle cx="16" cy="16" r="4" /><path d="M16 4v6M16 22v6M4 16h6M22 16h6" /></>,
  transaction: <path d="M5 21h7l4-10h11M23 7l4 4-4 4" />,
  eligibility: <><path d="M16 5l9 4v7c0 6-4 9-9 11-5-2-9-5-9-11V9z" /><path d="M12 16l3 3 5-6" /></>,
  document: <><path d="M9 5h10l5 5v17H9z" /><path d="M13 15h7M13 20h7" /></>,
  reconciliation: <><circle cx="12" cy="16" r="7" /><circle cx="20" cy="16" r="7" /></>,
  compliance: <path d="M16 5v22M8 9h16M8 9l-4 9h8zM24 9l-4 9h8zM10 27h12" />,
};

export function AgentMark({ agent, size = 36, live }: { agent: string; size?: number; live?: boolean }) {
  const a = AGENTS[agent];
  return (
    <span
      className={cn("grid shrink-0 place-items-center rounded-full border", live && "station-live")}
      style={{ width: size, height: size, color: a?.color, borderColor: "currentColor", background: "color-mix(in srgb, currentColor 9%, transparent)" }}
    >
      <svg viewBox="0 0 32 32" width={size * 0.62} height={size * 0.62} fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{SHAPES[agent]}</svg>
    </span>
  );
}

export function Working() {
  return (
    <Card className="flex flex-wrap items-center gap-4 p-5" role="status">
      <span className="flex -space-x-2">{Object.keys(AGENTS).map((a) => <span key={a} className="rounded-full bg-surface"><AgentMark agent={a} live={a === "supervisor"} /></span>)}</span>
      <span><span className="font-medium">The supervisor is choosing specialists</span><span className="block text-sm text-muted">They read records through the tool server with your permissions.</span></span>
    </Card>
  );
}

const CONFIDENCE = { high: "good", medium: "warn", low: "warn", none: "bad" } as const;

export function AnswerView({ answer: a, onChange }: { answer: Answer; onChange?: (a: Answer) => void }) {
  const act = useAct();
  const r = a.result;
  async function review(accept: boolean) {
    const done = await act<Answer>(`/assistant/questions/${a.id}/review`, { body: { accept }, done: accept ? "Marked as useful advice" : "Advice dismissed" });
    if (done) onChange?.(done);
  }
  return (
    <Card>
      <div className="px-5 pt-5">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Tag tone={CONFIDENCE[r.confidence]}>{r.confidence === "none" ? "Not covered" : `${words(r.confidence)} confidence`}</Tag>
          <span className="text-sm text-muted">Advice, not a system decision</span>
        </div>
        <p className="max-w-[72ch] whitespace-pre-line">{r.answer}</p>
        {r.missing.map((m) => <p key={m} className="mt-3 text-sm text-warn">{m}</p>)}
        {r.removed_as_unsupported > 0 && <p className="mt-3 text-sm text-warn">{r.removed_as_unsupported} sentence{r.removed_as_unsupported > 1 && "s"} had figures that no record supports and were removed.</p>}
      </div>

      {r.recommendations.length > 0 && (
        <div className="mx-5 mt-5 rounded-lg border border-line-strong">
          <p className="flex items-center gap-2 border-b border-line px-4 py-2.5 text-sm font-semibold"><UserCheck className="size-4 text-accent" aria-hidden />
            {a.status === "AWAITING_REVIEW" ? "A person needs to decide" : a.status === "ACCEPTED" ? "You accepted this advice" : "You dismissed this advice"}</p>
          <ul className="divide-y divide-line">
            {r.recommendations.map((x) => (
              <li key={x.label} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
                <span className="min-w-0 flex-1 basis-60"><span className="font-medium">{x.label}</span><span className="block text-muted">{x.reason}</span></span>
                <Button asChild size="sm" look="quiet"><Link href={x.link}>Open the record</Link></Button>
              </li>
            ))}
          </ul>
          {a.status === "AWAITING_REVIEW" && onChange && (
            <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3">
              <Button size="sm" onClick={() => review(true)}><Check className="size-4" /> Accept advice</Button>
              <Button size="sm" look="quiet" onClick={() => review(false)}><X className="size-4" /> Dismiss</Button>
              <span className="text-sm text-muted">Accepting only records your view. It changes no transaction.</span>
            </div>
          )}
        </div>
      )}

      {r.citations.length > 0 && (
        <div className="px-5 pt-5">
          <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold"><BookOpen className="size-4 text-muted" aria-hidden /> Sources</h3>
          <ul className="space-y-1.5">
            {r.citations.map((c) => (
              <li key={c.code + c.section}>
                <details className="rounded-lg bg-raised px-4 py-2.5 text-sm">
                  <summary className="cursor-pointer"><span className="font-medium">{c.title}</span>, {c.section} <span className="num text-muted">{c.code} v{c.version}</span></summary>
                  <p className="mt-2 max-w-[72ch] whitespace-pre-line text-muted">{c.excerpt}</p>
                </details>
              </li>
            ))}
          </ul>
        </div>
      )}

      <details className="mt-5 border-t border-line px-5 py-3 text-sm">
        <summary className="flex cursor-pointer flex-wrap items-center gap-3">
          <span className="flex -space-x-1.5">{r.agents.map((g) => <span key={g} className="rounded-full bg-surface" title={AGENTS[g]?.name}><AgentMark agent={g} size={28} /></span>)}</span>
          <span className="text-muted">{r.agents.length} agents, {a.tool_calls.length} read-only tool {a.tool_calls.length === 1 ? "call" : "calls"}. Show the work</span>
        </summary>
        <ol className="mt-4 space-y-4 border-l-2 border-line pl-4">
          {r.findings.map((f) => (
            <li key={f.agent} className="flex gap-3">
              <AgentMark agent={f.agent} size={30} />
              <div><p className="font-medium">{AGENTS[f.agent]?.name}</p><p className="text-muted">{f.headline}</p></div>
            </li>
          ))}
        </ol>
        <ul className="mt-4 space-y-1">
          {a.tool_calls.map((t, i) => (
            <li key={i} className="flex gap-2 text-muted"><Wrench className="mt-1 size-3.5 shrink-0" aria-hidden />
              <span className="min-w-0 break-words"><span className="font-medium text-ink">{t.tool}</span> {Object.entries(t.arguments).filter(([, v]) => v !== "None").map(([k, v]) => `${words(k).toLowerCase()} ${v}`).join(", ")}</span></li>
          ))}
        </ul>
        <p className="mt-4 flex items-center gap-2 text-muted"><ShieldCheck className="size-4" aria-hidden /> Model: {a.model}. Every amount, date and reference was checked against tool results.</p>
      </details>
    </Card>
  );
}
