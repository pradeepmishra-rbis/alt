"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import { AgentMark } from "@/components/assistant";
import { Card, CardHead, Cell, Loading, PageHead, Problem, Row, Table, TabList, TabPanel, Tabs } from "@/components/ui";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { AGENTS, ROLE_NAMES } from "@/lib/domain";
import { words } from "@/lib/format";
import type { Architecture, Role } from "@/lib/types";

interface Part { id: string; name: string; does: string; choice: string; next?: string }

const CONTEXTS: Part[] = [
  { id: "investor", name: "Investor", does: "Profiles, accounts, simulated identity checks and accreditation facts.", choice: "Personal data is masked at the edge and row-level security limits an investor to their own rows." },
  { id: "product", name: "Product", does: "Funds, terms, subscription windows and net asset values.", choice: "Values are versioned by valuation date, so an old position can be explained later." },
  { id: "eligibility", name: "Eligibility", does: "Ten deterministic rules. Each records the facts it saw and a plain reason.", choice: "The assistant can explain a decision but has no way to make one." },
  { id: "transaction", name: "Transaction", does: "Owns the lifecycle. A saga moves each subscription and undoes completed steps when needed.", choice: "Orchestration is separate from recordkeeping: it asks the ledger to post and never writes a journal.", next: "First to split out for scale, because it already talks to others by message." },
  { id: "funding", name: "Funding", does: "Checks and reserves simulated cash.", choice: "The ledger is the only judge of available cash, so two orders cannot spend the same dollar." },
  { id: "approval", name: "Approval", does: "Approval tiers, separation of duties and delegation.", choice: "Whoever prepared an order can never approve it, whatever roles they hold." },
  { id: "settlement", name: "Settlement", does: "Sends simulated instructions and records the sponsor's answers.", choice: "A repeated confirmation is counted, published and then recognised downstream." },
  { id: "ledger", name: "Ledger", does: "Double-entry journals, balances, trial balance and reversals.", choice: "It has its own database role. The rest of the platform cannot write to it, and nobody can edit a posted line.", next: "Second to split out, once an independent audit boundary is worth the cost." },
  { id: "position", name: "Position", does: "Commitments, funded amounts, units, capital calls and distributions.", choice: "Positions change only after the ledger has posted." },
  { id: "reconciliation", name: "Reconciliation", does: "Matches five sources and manages breaks.", choice: "Outside records are marked, never rewritten, so the original error stays visible." },
  { id: "document", name: "Document", does: "Agreements, confirmations and K-1 records with versions and hashes.", choice: "Text in a file is data. Instructions hidden in it have no effect." },
];

const PARTS: Record<string, Part> = Object.fromEntries([
  ...CONTEXTS,
  { id: "web", name: "Web app", does: "Next.js screens for investors and staff.", choice: "The access token stays in an httpOnly cookie on the server side; browser code never sees it." },
  { id: "idp", name: "Identity provider", does: "Issues signed tokens and one-time codes. A demonstration stand-in.", choice: "It speaks standard OpenID Connect, so a real provider replaces it through configuration." },
  { id: "api", name: "API", does: "Versioned REST with validation, rate limits, idempotency keys and one error shape.", choice: "It verifies every token itself instead of trusting the web app." },
  { id: "mcp", name: "MCP server", does: "Fourteen read-only tools for assistants.", choice: "Each call carries the person's own token, so an assistant can never see more than they can." },
  { id: "stream", name: "Event backbone", does: "Kafka topics for commands, events and failed messages.", choice: "Messages leave through an outbox and arrive through an inbox. Delivery can repeat; effects cannot." },
  { id: "postgres", name: "PostgreSQL", does: "One database with a schema per context, plus vectors for retrieval.", choice: "Triggers enforce balanced, append-only journals and legal state changes, even if application code is wrong." },
  { id: "redis", name: "Redis", does: "Rate-limit counters only.", choice: "Losing it never loses business data." },
  { id: "partners", name: "Simulated partners", does: "A fund sponsor, a bank statement and an SFTP drop folder.", choice: "All partner formats are mapped to one canonical model at the border. None is a real institution." },
  { id: "assistant", name: "Assistant", does: "A supervisor and five specialists built with LangGraph, with cited retrieval.", choice: "Plain code checks every figure against tool results. A recommendation stops at a person." },
  { id: "security", name: "Security", does: "Roles, separation of duties, one-time codes for approvals, masking and a hash-chained audit trail.", choice: "Authorization is always ordinary code. A model's output is never a permission." },
  { id: "observability", name: "Observability", does: "Structured logs, traces across messages, metrics and health checks.", choice: "One correlation ID follows a transaction for its whole life." },
].map((p) => [p.id, p]));

const Picked = createContext<[string, (id: string) => void]>(["", () => undefined]);

function Box({ id, className }: { id: string; className?: string }) {
  const [picked, pick] = useContext(Picked);
  return (
    <button
      onClick={() => pick(id)} aria-pressed={picked === id}
      className={cn("min-h-11 cursor-pointer rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm font-medium transition-colors hover:border-accent aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:text-accent-ink", className)}
    >
      {PARTS[id]!.name}
    </button>
  );
}

function Layer({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="grid gap-x-4 gap-y-1.5 py-3 sm:grid-cols-[7.5rem_1fr] sm:items-center">
      <p className="text-sm text-muted">{name}</p>
      {children}
    </div>
  );
}

export default function ArchitecturePage() {
  const { data, error } = useApi<Architecture>("/architecture");
  const [picked, setPicked] = useState("transaction");
  if (error) return <Problem error={error} />;
  if (!data) return <Loading rows={8} />;
  const part = PARTS[picked]!;
  const consumer = data.consumers.find((c) => c.name === picked);

  return (
    <Picked.Provider value={[picked, setPicked]}>
      <PageHead title="Architecture" note="One deployable core with firm internal borders. Choose a part to see what it does and why it is built that way." />
      <div className="mb-5 grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card className="divide-y divide-line px-5 py-2">
          <Layer name="People"><div className="grid grid-cols-2 gap-2"><Box id="web" /><Box id="idp" /></div></Layer>
          <Layer name="Gateway"><div className="grid grid-cols-[2fr_1fr] gap-2"><Box id="api" /><Box id="mcp" /></div></Layer>
          <Layer name="Bounded contexts">
            <div className="grid grid-cols-2 gap-2 rounded-xl border-2 border-dashed border-accent/50 p-3 sm:grid-cols-4">
              {CONTEXTS.map((c) => <Box key={c.id} id={c.id} className={c.id === "ledger" ? "outline-2 outline-offset-2 outline-accent/60" : undefined} />)}
              <Box id="assistant" />
            </div>
          </Layer>
          <Layer name="Messages"><Box id="stream" className="w-full" /></Layer>
          <Layer name="Data"><div className="grid grid-cols-[3fr_1fr] gap-2"><Box id="postgres" /><Box id="redis" /></div></Layer>
          <Layer name="Outside"><Box id="partners" className="w-full" /></Layer>
          <Layer name="Everywhere"><div className="grid grid-cols-2 gap-2"><Box id="security" /><Box id="observability" /></div></Layer>
        </Card>
        <Card className="p-6 xl:sticky xl:top-20" aria-live="polite">
          <h2 className="font-display text-2xl font-medium">{part.name}</h2>
          <p className="mt-2">{part.does}</p>
          <h3 className="mt-5 text-sm font-semibold">Why it is built this way</h3>
          <p className="text-muted">{part.choice}</p>
          {part.next && <><h3 className="mt-5 text-sm font-semibold">If it becomes its own service</h3><p className="text-muted">{part.next}</p></>}
          {consumer && (
            <>
              <h3 className="mt-5 text-sm font-semibold">Messages it handles</h3>
              <p className="text-sm text-muted">{consumer.handles.join(", ")}</p>
              <p className="mt-3 text-sm text-muted">Writes with the <span className="font-medium text-ink">{consumer.database_role}</span> database role.</p>
            </>
          )}
          {picked === "eligibility" && <ul className="mt-5 grid grid-cols-2 gap-1 text-sm text-muted">{data.rules.map((r) => <li key={r.code}>{r.title}</li>)}</ul>}
          {picked === "assistant" && <ul className="mt-5 space-y-2.5">{Object.entries(AGENTS).map(([k, a]) => <li key={k} className="flex items-center gap-2.5 text-sm"><AgentMark agent={k} size={28} />{a.name}</li>)}<li className="text-sm text-muted">Model in use: {data.assistant_model}</li></ul>}
        </Card>
      </div>
      <Tabs defaultValue="states">
        <Card>
          <CardHead title="Read from the running code" note="These lists come from the API, so they cannot drift from what the platform does." />
          <TabList tabs={[{ value: "states", label: "State changes", count: data.transitions.length }, { value: "tools", label: "Assistant tools", count: data.tools.length }]} />
          <TabPanel value="states">
            <Table label="State changes" head={["From", "To", "Trigger", "Who may ask"]}>
              {data.transitions.map((t, i) => <Row key={i}><Cell>{words(t.from)}</Cell><Cell className="font-medium">{words(t.to)}</Cell><Cell className="text-muted">{words(t.trigger)}</Cell><Cell className="text-muted">{t.roles.map((r) => ROLE_NAMES[r as Role]).join(", ") || "Workflow engine only"}</Cell></Row>)}
            </Table>
          </TabPanel>
          <TabPanel value="tools">
            <Table label="Assistant tools" head={["Tool", "Returns", "Roles"]}>
              {data.tools.map((t) => <Row key={t.name}><Cell className="font-medium">{t.name}</Cell><Cell>{t.description}</Cell><Cell className="max-w-sm text-muted">{t.roles.map((r) => ROLE_NAMES[r as Role]).join(", ")}</Cell></Row>)}
            </Table>
          </TabPanel>
        </Card>
      </Tabs>
    </Picked.Provider>
  );
}
