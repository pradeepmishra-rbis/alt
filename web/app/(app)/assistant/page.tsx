"use client";

import { ArrowUp } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useAct } from "@/components/act";
import { AgentMark, Investigation } from "@/components/assistant";
import { Button, Card, Loading, PageHead } from "@/components/ui";
import { useApi } from "@/lib/api";
import { AGENTS } from "@/lib/domain";
import { ago } from "@/lib/format";
import type { Answer, Reconciliation, Transaction } from "@/lib/types";

function Assistant() {
  const params = useSearchParams();
  const router = useRouter();
  const act = useAct();
  const { data: past, mutate } = useApi<Answer[]>("/assistant/questions");
  const { data: stuck } = useApi<{ items: Transaction[] }>("/transactions?state=EXCEPTION&limit=1");
  const { data: recon } = useApi<Reconciliation>("/reconciliation");
  const [text, setText] = useState(params.get("ask") ?? "");
  const [pending, setPending] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const started = useRef(false);
  const refresh = useCallback(() => void mutate(), [mutate]);

  async function ask(question: string) {
    if (question.trim().length < 3) return;
    setText("");
    setPending(question);
    const answer = await act<Answer>("/assistant/questions", { body: { question } });
    if (answer) { setPicked(answer.id); await mutate(); } else setText(question);
    setPending(null);
  }

  useEffect(() => {
    const question = params.get("ask");
    if (!question || started.current) return;
    started.current = true;
    router.replace("/assistant");
    void ask(question);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const shown = past?.find((a) => a.id === picked) ?? past?.[0];
  const open = recon?.breaks?.find((b) => b.status === "OPEN");
  const ideas = [
    stuck?.items[0] && `Why is ${stuck.items[0].reference} stuck?`,
    open && `Why did ${open.number} happen and what should we do?`,
    "What is waiting the longest right now?",
    "How many approvals does a $1,000,000 subscription need?",
    "How are amount mismatches with a sponsor resolved?",
  ].filter((x): x is string => !!x);

  return (
    <>
      <PageHead title="Operations assistant" note="Investigates with your permissions, cites what it read, and leaves every decision to you." />
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_17rem]">
        <div className="space-y-5">
          <form
            onSubmit={(e) => { e.preventDefault(); void ask(text); }}
            className="flex items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 shadow-card focus-within:border-accent"
          >
            <label className="flex-1">
              <span className="sr-only">Your question</span>
              <textarea
                rows={2} value={text} onChange={(e) => setText(e.target.value)} maxLength={1000}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(text); } }}
                placeholder="Ask about a transaction, a break or a policy" className="block w-full resize-none bg-transparent px-3 py-2 outline-none placeholder:text-faint"
              />
            </label>
            <Button type="submit" size="icon" aria-label="Ask" disabled={!!pending || text.trim().length < 3}><ArrowUp className="size-5" /></Button>
          </form>
          <div className="flex flex-wrap gap-2">
            {ideas.map((q) => <button key={q} disabled={!!pending} onClick={() => ask(q)} className="cursor-pointer rounded-lg border border-line bg-surface px-3 py-1.5 text-left text-sm hover:border-accent disabled:opacity-50">{q}</button>)}
          </div>
          {pending && <><p className="font-display text-xl">{pending}</p><Loading /></>}
          {!pending && !past && <Loading />}
          {!pending && shown && <section><h2 className="mb-3 font-display text-xl">{shown.question}</h2><Investigation key={shown.id} id={shown.id} onSettled={refresh} /></section>}
        </div>
        <aside className="space-y-5">
          <Card className="p-5">
            <h2 className="mb-3 font-semibold">The team</h2>
            <ul className="space-y-3">{Object.entries(AGENTS).map(([k, a]) => (
              <li key={k} className="flex gap-3 text-sm"><AgentMark agent={k} size={32} /><span className="leading-snug"><span className="font-medium">{a.name}</span><span className="block text-muted">{a.job}</span></span></li>
            ))}</ul>
          </Card>
          {!!past?.length && (
            <Card className="p-2">
              <h2 className="px-3 pt-3 pb-1 font-semibold">Your questions</h2>
              <ul>{past.slice(0, 8).map((a) => (
                <li key={a.id}><button onClick={() => setPicked(a.id)} aria-pressed={a.id === shown?.id} className="w-full cursor-pointer rounded-lg px-3 py-2 text-left text-sm hover:bg-raised aria-pressed:bg-raised"><span className="line-clamp-2">{a.question}</span><span className="text-muted">{ago(a.created_at)}</span></button></li>
              ))}</ul>
            </Card>
          )}
        </aside>
      </div>
    </>
  );
}

export default function Page() {
  return <Suspense><Assistant /></Suspense>;
}
