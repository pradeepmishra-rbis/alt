"use client";

import { BookOpen, Check, CircleCheck, CircleDashed, CircleX, Quote, ShieldCheck, TriangleAlert, UserCheck, Wrench, X } from "lucide-react";
import Link from "next/link";
import { Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import { useAct } from "@/components/act";
import { Button, Card, Loading, Problem, Tag } from "@/components/ui";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { AGENTS } from "@/lib/domain";
import { words } from "@/lib/format";
import { live } from "@/lib/investigation";
import type { Answer, TrackedCause } from "@/lib/types";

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

const CAUSE_STATE = {
  supported: { label: "Supported", icon: CircleCheck, tone: "text-good" },
  open: { label: "Still open", icon: CircleDashed, tone: "text-warn" },
  ruled_out: { label: "Ruled out", icon: CircleX, tone: "text-faint" },
} as const;

/** The causes under consideration. The state is written out, so colour is never the only sign. */
function Causes({ causes }: { causes: TrackedCause[] }) {
  if (!causes.length) return null;
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold">Possible causes</h3>
      <ul className="grid gap-2 sm:grid-cols-2">
        {causes.map((c) => {
          const { label, icon: Icon, tone } = CAUSE_STATE[c.status];
          return (
            <li key={c.cause} className={cn("arrive flex gap-2.5 rounded-lg border px-3.5 py-2.5 text-sm", c.status === "supported" ? "border-good bg-good-wash" : "border-line")}>
              <Icon className={cn("mt-0.5 size-4 shrink-0", tone)} aria-hidden />
              <span className="min-w-0"><span className={cn("block font-medium", c.status === "ruled_out" && "text-muted")}>{c.text}</span>
                <span className="text-muted"><span className={cn("font-medium", tone)}>{label}</span>{c.why && `. ${c.why}`}</span></span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function SourceMark({ id }: { id: string }) {
  return <span className="num rounded bg-accent-wash px-1.5 py-0.5 text-xs font-semibold text-accent">{id}</span>;
}

function Watching({ answer }: { answer: Answer }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const tick = () => setSeconds(Math.max(0, Math.round((Date.now() - Date.parse(answer.created_at)) / 1000)));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [answer.created_at]);
  const v = live(answer.progress ?? []);
  return (
    <Card className="space-y-5 p-5">
      <div className="flex items-center gap-3.5">
        <AgentMark agent="supervisor" size={44} live />
        <div className="min-w-0 flex-1"><p className="font-medium" role="status">{v.now}</p><p className="text-sm text-muted">With your permissions, and reading only</p></div>
        <span className="num text-sm text-muted" aria-label={`${seconds} seconds so far`}>{seconds} s</span>
      </div>
      <ul className="flex flex-wrap justify-center gap-x-1 gap-y-4 sm:grid sm:grid-cols-5 sm:gap-3">
        {Object.entries(AGENTS).filter(([a]) => a !== "supervisor").map(([a, { name }]) => (
          <li key={a} className={cn("flex w-24 flex-col items-center gap-1.5 text-center text-xs transition-opacity sm:w-auto duration-500", v.agents[a] === "waiting" && "opacity-45")}>
            <AgentMark agent={a} live={v.agents[a] === "working"} />
            <span className="leading-tight"><span className="block font-medium">{name.split(" ")[0]}</span><span className="text-muted">{v.agents[a] === "working" ? "Working" : v.agents[a] === "done" ? "Done" : "Not asked"}</span></span>
          </li>
        ))}
      </ul>
      {v.fallback && <Notice>{v.fallback}</Notice>}
      <Causes causes={v.causes} />
      {v.found.length > 0 && (
        <section>
          <h3 className="mb-2 text-sm font-semibold">Evidence so far</h3>
          <ul className="space-y-2">{v.found.map((e) => (
            <li key={e.key} className="arrive flex items-start gap-2.5 text-sm"><AgentMark agent={e.agent} size={24} /><span className="min-w-0 pt-0.5">{e.id && <><SourceMark id={e.id} />{" "}</>}{e.text}</span></li>
          ))}</ul>
        </section>
      )}
    </Card>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return <p className="flex gap-2.5 rounded-lg bg-warn-wash px-4 py-3 text-sm text-warn"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /><span>{children}</span></p>;
}

/** One question, from its first step to its reviewed answer. */
export function Investigation({ id, onSettled }: { id: string; onSettled?: () => void }) {
  const { data, error, mutate } = useApi<Answer>(`/assistant/questions/${id}`, {
    refreshInterval: (latest) => (!latest || latest.status === "RUNNING" ? 700 : 0), keepPreviousData: false,
  });
  const running = data?.status === "RUNNING";
  const watched = useRef(false);
  useEffect(() => {
    if (running) watched.current = true;
    else if (data && watched.current) { watched.current = false; onSettled?.(); }
  }, [running, data, onSettled]);
  if (error && !data) return <Problem error={error} />;
  if (!data) return <Loading />;
  if (running) return <Watching answer={data} />;
  if (!data.result) return <Notice>The investigation stopped before it had an answer. Nothing was changed. You can ask again.</Notice>;
  return <AnswerView answer={data} onChange={(a) => { void mutate(a, { revalidate: false }); onSettled?.(); }} />;
}

const cost = (usd: string) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 3 }).format(Number(usd));

const CONFIDENCE = { high: "good", medium: "warn", low: "warn", none: "bad" } as const;

function AnswerView({ answer: a, onChange }: { answer: Answer; onChange?: (a: Answer) => void }) {
  const act = useAct();
  const r = a.result;
  if (!r) return null;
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
        {r.incomplete && <div className="mb-3"><Notice>Incomplete. {r.incomplete} This is what was found until then.</Notice></div>}
        {r.fallback && <div className="mb-3"><Notice>{r.fallback}</Notice></div>}
        {r.claims.length > 0 ? (
          <div className="max-w-[72ch] space-y-2">
            {r.note && <p>{r.note}</p>}
            {r.claims.map((c) => <p key={c.text}>{c.text} {c.sources.map((s) => <Fragment key={s}><SourceMark id={s} />{" "}</Fragment>)}</p>)}
          </div>
        ) : <p className="max-w-[72ch] whitespace-pre-line">{r.answer}</p>}
        {r.missing.map((m) => <p key={m} className="mt-3 text-sm text-warn">{m}</p>)}
        {r.removed_as_unsupported > 0 && <p className="mt-3 text-sm text-warn">{r.removed_as_unsupported === 1 ? "One statement was removed, because its source does" : `${r.removed_as_unsupported} statements were removed, because their sources do`} not support it.</p>}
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

      {(r.causes.length > 0 || r.evidence.length > 0) && (
        <div className="space-y-5 px-5 pt-5">
          <Causes causes={r.causes} />
          {r.evidence.length > 0 && (
            <section>
              <h3 className="mb-2 text-sm font-semibold">Evidence</h3>
              <ul className="space-y-2">{r.evidence.map((e) => <li key={e.id} className="flex items-start gap-2.5 text-sm"><AgentMark agent={e.agent} size={24} /><span className="min-w-0 pt-0.5"><SourceMark id={e.id} /> {e.headline}</span></li>)}</ul>
            </section>
          )}
        </div>
      )}

      {r.document && r.document.fields.some((f) => f.quote) && (
        <div className="px-5 pt-5">
          <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold"><Quote className="size-4 text-muted" aria-hidden /> What the document says</h3>
          <dl className="grid gap-x-8 sm:grid-cols-2">{r.document.fields.filter((f) => f.quote).map((f) => (
            <div key={f.key} className="border-t border-line py-2.5 text-sm"><dt className="text-muted">{f.label}</dt><dd className="num font-medium break-words">{f.value}</dd><dd className="mt-0.5 text-muted">&ldquo;{f.quote}&rdquo;</dd></div>
          ))}</dl>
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
          {r.findings.map((f, i) => (
            <li key={i} className="flex gap-3">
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
        <p className="mt-4 flex items-start gap-2 text-muted"><ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>{r.route === "model" ? `Led by ${a.model}.` : "Answered by fixed rules, without a language model."} {a.model_calls.length > 0 && `${a.model_calls.length} model ${a.model_calls.length === 1 ? "call" : "calls"}, about ${cost(a.cost_usd)}. `}
            {r.refused.length > 0 && `${r.refused.length} attempt${r.refused.length === 1 ? "" : "s"} to open a record outside this case refused. `}Every amount, date and reference was checked against tool results.</span></p>
      </details>
    </Card>
  );
}
