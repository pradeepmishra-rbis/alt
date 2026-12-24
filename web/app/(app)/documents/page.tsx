"use client";

import { CheckCircle2, Download, FileUp, ShieldAlert, XCircle } from "lucide-react";
import { useState } from "react";
import { useAct } from "@/components/act";
import { AnswerView, Working } from "@/components/assistant";
import { Button, Card, CardHead, Dialog, Empty, Field, Input, Loading, PageHead, Problem, Select, Tag } from "@/components/ui";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { day, words } from "@/lib/format";
import type { Answer, Doc, Investor, Me } from "@/lib/types";

const KINDS = ["SUBSCRIPTION_AGREEMENT", "SETTLEMENT_CONFIRMATION", "ACCREDITATION_LETTER", "TAX_FORM", "K1"];

export default function Documents() {
  const { data, error } = useApi<Doc[]>("/documents");
  const { data: me } = useApi<Me>("/me");
  const { data: people } = useApi<Investor[]>(me && me.roles.some((r) => !["settlement_officer", "finance_controller", "system_administrator"].includes(r)) ? "/investors" : null);
  const [picked, setPicked] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  if (error) return <Problem error={error} />;
  if (!data || !me) return <Loading rows={8} />;
  const chosen = data.find((d) => d.id === picked) ?? data[0];
  const name = (id: string) => people?.find((p) => p.id === id)?.legal_name;
  const mayAdd = me.roles.some((r) => ["investor", "operations_analyst", "operations_manager", "compliance_officer"].includes(r));
  return (
    <>
      <PageHead title="Documents" note="Synthetic agreements, confirmations and K-1 records. Every version is kept with its hash.">
        {mayAdd && <Button onClick={() => setAdding(true)}><FileUp className="size-4" /> Upload a document</Button>}
      </PageHead>
      {data.length === 0 || !chosen ? <Card><Empty title="No documents yet">Upload a subscription agreement to see its fields read and checked.</Empty></Card> : (
        <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <Card>
            <ul className="divide-y divide-line">
              {data.map((d) => {
                const missing = d.versions[0]?.extracted?.missing.length;
                return (
                  <li key={d.id}>
                    <button onClick={() => setPicked(d.id)} aria-pressed={d.id === chosen.id} className={cn("flex w-full cursor-pointer items-start justify-between gap-3 px-5 py-3 text-left hover:bg-raised", d.id === chosen.id && "bg-raised")}>
                      <span className="min-w-0 text-sm"><span className="block font-semibold">{d.title}</span><span className="text-muted">{[name(d.investor_id), words(d.kind), day(d.created_at)].filter(Boolean).join(", ")}</span></span>
                      {missing !== undefined && <Tag tone={missing ? "bad" : "good"}>{missing ? `${missing} missing` : "Complete"}</Tag>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </Card>
          <Detail key={chosen.id} doc={chosen} staff={!me.roles.includes("investor")} />
        </div>
      )}
      {adding && <Upload investors={people ?? []} onClose={() => setAdding(false)} onDone={setPicked} />}
    </>
  );
}

function Detail({ doc, staff }: { doc: Doc; staff: boolean }) {
  const act = useAct();
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = doc.versions[0]!;
  const read = latest.extracted;
  const letter = doc.kind === "SETTLEMENT_CONFIRMATION";
  async function ask(question: string) {
    setBusy(true);
    setAnswer(await act<Answer>("/assistant/questions", { body: { question, document_id: doc.id } }));
    setBusy(false);
  }
  return (
    <div className="space-y-5">
      <Card>
        <CardHead title={doc.title} note={`${latest.filename}, version ${latest.version}, uploaded by ${latest.uploaded_by}`}>
          <Button asChild look="quiet" size="sm"><a href={`/api/bff/documents/${doc.id}/content`}><Download className="size-4" /> Download</a></Button>
        </CardHead>
        {!read ? (
          <div className="px-5 pb-5">
            <p className="text-sm text-muted">Fields are read on upload from subscription agreements only.</p>
            {staff && letter && <Button className="mt-4" disabled={busy} onClick={() => ask("What does this letter say about the difference between the records?")}>Ask the assistant to read it</Button>}
          </div>
        ) : (
          <>
            <ul className="grid px-5 sm:grid-cols-2 sm:gap-x-8">
              {read.fields.map((f) => (
                <li key={f.key} className="flex items-start gap-2.5 border-t border-line py-2.5 text-sm">
                  {f.present ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-good" aria-label="Found" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-bad" aria-label="Missing" />}
                  <span><span className="text-muted">{f.label}</span><span className={cn("num block font-medium", !f.present && "text-bad")}>{f.value ?? "Missing"}</span></span>
                </li>
              ))}
            </ul>
            {read.instruction_like_text.length > 0 && (
              <p className="mx-5 mt-4 flex gap-2.5 rounded-lg bg-warn-wash px-4 py-3 text-sm text-warn"><ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span>This file contains text that tries to give instructions: &ldquo;{read.instruction_like_text[0]}&rdquo;. It is treated as content and has no effect.</span></p>
            )}
            {staff && (
              <div className="p-5">
                <Button disabled={busy} onClick={() => ask("Is this agreement complete, and what does policy require?")}>Check against policy</Button>
              </div>
            )}
          </>
        )}
        <p className="num border-t border-line px-5 py-3 text-xs break-all text-faint">SHA-256 {latest.sha256}</p>
      </Card>
      {busy && <Working />}
      {answer && <AnswerView answer={answer} onChange={setAnswer} />}
    </div>
  );
}

function Upload({ investors, onClose, onDone }: { investors: Investor[]; onClose: () => void; onDone: (id: string) => void }) {
  const act = useAct();
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open onOpenChange={onClose} title="Upload a document" description="PDF, TXT or MD, up to 5 MB. Use synthetic documents only.">
      <form className="space-y-4" onSubmit={async (e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        if (investors.length === 1) form.set("investor_id", investors[0]!.id);
        setBusy(true);
        const saved = await act<Doc>("/documents", { form, done: "Document stored" });
        setBusy(false);
        if (saved) { onDone(saved.id); onClose(); }
      }}>
        {investors.length > 1 && <Field label="Investor"><Select name="investor_id" required defaultValue=""><option value="" disabled>Choose an investor</option>{investors.map((i) => <option key={i.id} value={i.id}>{i.legal_name}</option>)}</Select></Field>}
        <Field label="Type"><Select name="kind">{KINDS.map((k) => <option key={k} value={k}>{words(k)}</option>)}</Select></Field>
        <Field label="Title"><Input name="title" required maxLength={200} defaultValue="Subscription agreement" /></Field>
        <Field label="File"><Input name="file" type="file" required accept=".pdf,.txt,.md" className="h-auto py-2" /></Field>
        <Button type="submit" className="w-full" disabled={busy}>Upload</Button>
      </form>
    </Dialog>
  );
}
