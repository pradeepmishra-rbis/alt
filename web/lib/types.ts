/** Shapes returned by the platform API. Money arrives as decimal text and is turned into numbers only for display. */
export type Money = string;
export type Role =
  | "investor" | "operations_analyst" | "operations_manager" | "compliance_officer" | "settlement_officer"
  | "finance_controller" | "auditor" | "system_administrator" | "partner";

export interface Me { id: string; name: string; roles: Role[]; investor_id: string | null }
export interface Persona { id: string; name: string; title: string; roles: Role[]; investor_id: string | null }

export interface Transaction {
  id: string; reference: string; investor_id: string; investor_name: string; investor_account: string;
  fund_code: string; fund_name: string; asset_class: string; commitment: Money; amount_due: Money;
  settled_amount: Money | null; settled_commitment: Money | null; currency: string; agreement_signed: boolean;
  makers: string[]; state: string; origin_state: string | null; status_reason: string | null; undo_status: string;
  touched_by_hand: boolean; partial_proposed_by: string | null; deadline_at: string | null;
  deadline_action: string | null; created_at: string; submitted_at: string | null; settled_at: string | null;
  updated_at: string; correlation_id: string;
}

export interface Change {
  from_state: string | null; to_state: string; trigger: string; actor: string; actor_name: string;
  reason: string | null; at: string;
}
export interface RuleResult { rule: string; title: string; passed: boolean; explanation: string }
export interface Journal {
  id: string; number: number; reference: string; purpose: string; description: string; currency: string;
  posting_date: string; effective_date: string; posted_at: string; reverses: number | null;
  reversed_by: number | null; total: Money;
  lines: { account: string; account_name: string; side: "D" | "C"; amount: Money }[];
}
export interface SourceLine { id: string; date: string; amount: Money }
export interface Sources {
  transaction?: Money; ledger?: Money; position?: Money; sponsor?: SourceLine[]; bank?: SourceLine[];
}
export interface Break {
  id: string; number: string; transaction_id: string | null; transaction_reference: string | null; type: string;
  expected: Money | null; actual: Money | null; difference: Money | null; detail: string; sources: Sources;
  status: "OPEN" | "PROPOSED" | "RESOLVED"; action: string | null; note: string | null;
  proposed_by: string | null; decided_by: string | null; opened_at: string; decided_at: string | null;
}
export interface Message {
  event_id: string; event_type: string; kind: "event" | "command"; created_at: string; published_at: string | null;
  causation_id: string | null; correlation_id: string;
  handled_by: { consumer: string; processed_at: string; duplicates_ignored: number }[];
}
export interface Extraction {
  fields: { key: string; label: string; value: string | null; present: boolean }[];
  missing: string[]; instruction_like_text: string[];
}
export interface Doc {
  id: string; investor_id: string; transaction_id: string | null; kind: string; title: string;
  current_version: number; created_at: string;
  versions: { version: number; filename: string; size: number; sha256: string; extracted: Extraction | null;
    uploaded_by: string; uploaded_at: string }[];
}
export interface TransactionDetail extends Transaction {
  timeline: Change[];
  eligibility: { rule_set: string; approved: boolean; results: RuleResult[]; decided_at: string } | null;
  funding: { amount: Money; status: string; reason: string | null; attempts: number } | null;
  approval: {
    status: string; required_roles?: Role[]; waiting_for?: Role[];
    decisions?: { role: Role; decided_by_name: string; on_behalf_of: string | null; approved: boolean;
      reason: string | null; at: string }[];
  } | null;
  settlement: {
    id: string; status: string; amount: Money; confirmed_amount: Money | null; sponsor_reference: string | null;
    reason: string | null; instructed_by: string; sent_at: string | null; confirmed_at: string | null;
    confirmations_received: number;
  } | null;
  documents: Doc[]; journals: Journal[]; breaks: Break[]; messages: Message[]; actions: string[];
}
export interface AuditTrail {
  intact: boolean;
  records: { seq: number; at: string; actor: string; role: string; action: string;
    detail: Record<string, unknown>; hash: string }[];
}
export interface Alert {
  id: string; severity: string; category: string; message: string; transaction_id: string | null; raised_at: string;
}
export interface Dashboard {
  as_of: string;
  kpis: {
    submitted_volume: Money; submitted_count: number; awaiting_approval: number; funding_pending: number;
    settlement_pending: number; settled_volume: Money; settled_cash: Money; settled_count: number;
    open_breaks: number; exceptions: number; stp_rate: number | null; average_hours: number | null;
  };
  definitions: Record<string, string>;
  by_state: { state: string; count: number }[];
  weekly: { week: string; submitted: Money; settled: Money }[];
  by_asset_class: { asset_class: string; value: Money }[];
  attention: Transaction[]; alerts: Alert[];
}
export interface Fund {
  code: string; name: string; asset_class: string; sponsor_name: string; minimum_investment: Money;
  initial_call_pct: string; requires_qualified_purchaser: boolean; risk_level: string; status: string;
  window_opens: string; window_closes: string; window_open: boolean; liquidity: string; lockup_months: number;
  summary: string; nav_per_unit: string; nav_date: string; nav_history: { date: string; nav: string }[];
}
export interface Investor {
  id: string; legal_name: string; kind: string; risk_class: string; accredited: boolean;
  qualified_purchaser: boolean; kyc_status: string; accounts: { number: string; name: string; status: string }[];
  cash: { available: Money; reserved: Money } | null; tax_id: string; email: string;
}
export interface Position {
  id: string; investor_id: string; investor_name: string; investor_account: string; fund_code: string;
  fund_name: string; asset_class: string; committed: Money; called: Money; funded: Money; unfunded: Money;
  distributed: Money; units: string; nav_per_unit: string; nav_date: string; current_value: Money;
  activity: { reference: string; kind: string; status: string; amount: Money; trade_date: string }[];
}
export interface Citation { code: string; title: string; version: string; section: string; excerpt: string }
export interface Recommendation {
  action: string; label: string; reason: string; link: string; prefill: Record<string, string>;
}
export interface TrackedCause { cause: string; text: string; status: "open" | "supported" | "ruled_out"; why: string }
export type Progress = { at: string } & (
  | { kind: "thinking"; turn: number }
  | { kind: "check" | "refused" | "no_result"; agent: string; tool: string | null }
  | { kind: "evidence"; agent: string; id: string | null; text: string }
  | { kind: "causes"; causes: TrackedCause[] }
  | { kind: "fallback"; text: string }
  | { kind: "report" }
);
export interface ReadDocument {
  document: { id: string; title: string; version: number; kind: string }; read_by: string;
  fields: { key: string; label: string; value: string | null; present: boolean; quote: string | null }[];
  unconfirmed: string[];
}
export interface Finished {
  route: "model" | "rules"; answer: string; note: string | null; confidence: "high" | "medium" | "low" | "none";
  agents: string[]; citations: Citation[]; recommendations: Recommendation[]; missing: string[];
  removed_as_unsupported: number; notice: string; incomplete: string | null; fallback: string | null;
  claims: { text: string; sources: string[] }[]; causes: TrackedCause[]; document: ReadDocument | null;
  evidence: { id: string; agent: string; tool: string; headline: string }[]; refused: { tool: string }[];
  findings: { agent: string; headline: string; details: string[]; confidence: string }[];
}
export interface Answer {
  id: string; question: string; status: "RUNNING" | "ANSWERED" | "AWAITING_REVIEW" | "ACCEPTED" | "DISMISSED" | "FAILED";
  model: string; created_at: string; cost_usd: string; model_calls: { seconds: number }[];
  tool_calls: { tool: string; arguments: Record<string, string>; via: string }[];
  progress?: Progress[]; result: Finished | null;
}
export interface Reconciliation {
  runs: { id: string; started_by: string; started_at: string; checked: number; matched: number; in_transit: number;
    breaks: number }[];
  open_breaks: Record<string, number>; outcomes: Record<string, number>; resolved: number; breaks: Break[];
  files: { id: string; filename: string; status: string; record_count: number; loaded_count: number;
    control_total: Money; problems: string[]; received_at: string }[];
  matches: { transaction_id: string; reference: string; outcome: string; sources: Sources }[];
  resolutions: Record<string, string>;
}
export interface TrialBalance {
  as_of: string; balanced: boolean; matches_journals: boolean; debits: Money; credits: Money;
  rows: { code: string; name: string; category: string; owner: string | null; debit: Money; credit: Money }[];
}
export interface Adjustment {
  id: string; status: string; reason: string; requested_by: string; requested_at: string; decided_by: string | null;
  [key: string]: unknown;
}
export interface Operations {
  outbox_waiting: number; oldest_waiting_seconds: number; event_p95_seconds: number | null;
  consumers: { name: string; handled: number; duplicates_ignored: number; last: string }[];
  dead_letters: { id: string; consumer: string; event_type: string; error: string; attempts: number;
    failed_at: string; replayed_at: string | null; replayed_by: string | null }[];
  slo: { name: string; target: string }[];
}
export interface ControlReport {
  title: string; notice: string; generated_at: string; transactions_checked: number; problems: string[];
  checks: { control: string; passed: boolean }[];
}
export interface Architecture {
  transitions: { from: string; to: string; trigger: string; roles: string[] }[];
  consumers: { name: string; database_role: string; handles: string[] }[];
  tools: { name: string; description: string; roles: string[] }[];
  rules: { code: string; title: string }[]; assistant_model: string;
}
export interface ScenarioRun {
  id: string; number: number; title: string; summary: string; status: "RUNNING" | "PASSED" | "FAILED";
  transaction_id: string | null; reference: string | null; seconds: number | null; started_at: number;
  steps: { actor: string; title: string; detail: string; passed: boolean | null; at: number }[];
}
export interface Scenarios {
  scenarios: { number: number; title: string; summary: string }[]; runs: ScenarioRun[];
}
