import type { Role } from "./types";

export type Tone = "good" | "warn" | "bad" | "info" | "neutral";

/** The main route of a subscription. Each station groups the states that belong to one business step. */
export const STATIONS = [
  { key: "submitted", label: "Submitted", states: ["DRAFT", "SUBMITTED"] },
  { key: "eligibility", label: "Eligibility", states: ["ELIGIBILITY_PENDING", "ELIGIBILITY_APPROVED"] },
  { key: "funding", label: "Funding", states: ["FUNDING_PENDING", "FUNDING_RESERVED"] },
  { key: "approval", label: "Approval", states: ["APPROVAL_PENDING"] },
  { key: "approved", label: "Approved", states: ["APPROVED"] },
  { key: "settlement", label: "Settlement", states: ["SETTLEMENT_PENDING"] },
  { key: "settled", label: "Settled", states: ["SETTLED", "RECONCILIATION_PENDING"] },
  { key: "reconciled", label: "Reconciled", states: ["RECONCILED"] },
] as const;

export const ALL_STATES = [
  "DRAFT", "SUBMITTED", "ELIGIBILITY_PENDING", "ELIGIBILITY_APPROVED", "ELIGIBILITY_REJECTED", "FUNDING_PENDING",
  "FUNDING_RESERVED", "APPROVAL_PENDING", "APPROVED", "SETTLEMENT_PENDING", "SETTLED", "RECONCILIATION_PENDING",
  "RECONCILED", "REJECTED", "CANCELLED", "FAILED", "EXCEPTION",
] as const;

export function stationOf(state: string): number {
  return STATIONS.findIndex((s) => (s.states as readonly string[]).includes(state));
}

/** How far a transaction got, also when it stopped on the way. */
export function progress(state: string, origin: string | null, visited: string[] = []): number {
  const here = stationOf(state === "EXCEPTION" && origin ? origin : state);
  if (here >= 0) return here;
  return Math.max(0, ...visited.map(stationOf));
}

export function toneOf(state: string): Tone {
  if (["RECONCILED", "SETTLED", "VERIFIED", "MATCHED", "RESOLVED", "LOADED", "POSTED", "PASSED", "CONFIRMED", "USED"].includes(state)) return "good";
  if (["EXCEPTION", "FAILED", "ELIGIBILITY_REJECTED", "REJECTED", "AMOUNT_MISMATCH"].includes(state)) return "bad";
  if (["APPROVAL_PENDING", "APPROVED", "PROPOSED", "OPEN", "REQUESTED", "PENDING", "PARTIAL", "REVIEW"].includes(state)) return "warn";
  if (["CANCELLED", "CLOSED", "DRAFT", "DUPLICATE"].includes(state)) return "neutral";
  return "info";
}

export const ASSET_CLASSES: Record<string, { label: string; color: string }> = {
  PRIVATE_EQUITY: { label: "Private equity", color: "var(--series-1)" },
  PRIVATE_CREDIT: { label: "Private credit", color: "var(--series-2)" },
  REAL_ESTATE: { label: "Real estate", color: "var(--series-3)" },
  VENTURE_CAPITAL: { label: "Venture capital", color: "var(--series-4)" },
};

export const ROLE_NAMES: Record<Role, string> = {
  investor: "Investor", operations_analyst: "Operations analyst", operations_manager: "Operations manager",
  compliance_officer: "Compliance officer", settlement_officer: "Settlement officer",
  finance_controller: "Finance controller", auditor: "Auditor", system_administrator: "System administrator",
  partner: "Partner",
};

export const AGENTS: Record<string, { name: string; job: string; color: string }> = {
  supervisor: { name: "Operations Supervisor", job: "Leads the investigation and writes the report", color: "var(--accent)" },
  transaction: { name: "Transaction Analysis", job: "Finds where a transaction is and why", color: "var(--series-1)" },
  eligibility: { name: "Eligibility Research", job: "Explains decisions made by the rule engine", color: "var(--series-2)" },
  document: { name: "Document Intelligence", job: "Reads agreements and sponsor letters", color: "var(--series-3)" },
  reconciliation: { name: "Reconciliation Investigation", job: "Compares five sources and finds the likely cause", color: "var(--series-4)" },
  compliance: { name: "Compliance Research", job: "Finds the policy that applies", color: "var(--warn)" },
};

const staff: Role[] = [
  "operations_analyst", "operations_manager", "compliance_officer", "settlement_officer", "finance_controller", "auditor",
];

/** Which screens to offer. The API checks every request again. */
export const SCREENS: { href: string; label: string; roles: Role[]; group: string }[] = [
  { href: "/", label: "Dashboard", roles: staff, group: "Work" },
  { href: "/portfolio", label: "Portfolio", roles: ["investor"], group: "Work" },
  { href: "/transactions", label: "Transactions", roles: [...staff, "investor"], group: "Work" },
  { href: "/products", label: "Products", roles: [...staff, "investor"], group: "Work" },
  { href: "/documents", label: "Documents", roles: [...staff, "investor"], group: "Work" },
  { href: "/ledger", label: "Ledger", roles: ["finance_controller", "auditor", "operations_analyst", "operations_manager"], group: "Records" },
  { href: "/positions", label: "Positions", roles: ["operations_analyst", "operations_manager", "finance_controller", "settlement_officer", "auditor"], group: "Records" },
  { href: "/reconciliation", label: "Reconciliation", roles: ["operations_analyst", "operations_manager", "finance_controller", "settlement_officer", "auditor"], group: "Records" },
  { href: "/assistant", label: "Assistant", roles: staff, group: "Insight" },
  { href: "/scenarios", label: "Scenarios", roles: [...staff, "system_administrator"], group: "Insight" },
  { href: "/operations", label: "Operations", roles: [...staff, "system_administrator"], group: "Platform" },
  { href: "/architecture", label: "Architecture", roles: [...staff, "investor"], group: "Platform" },
];

export function homeFor(roles: Role[]): string {
  if (roles.includes("investor")) return "/portfolio";
  return roles.includes("system_administrator") ? "/operations" : "/";
}
