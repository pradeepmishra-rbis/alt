import { AGENTS } from "./domain";
import { words } from "./format";
import type { Progress, TrackedCause } from "./types";

const DOING: Record<string, string> = {
  transaction: "Checking where the order stands",
  eligibility: "Reading the recorded rules",
  document: "Reading the document",
  reconciliation: "Comparing the five records",
  compliance: "Searching the policies",
};

export interface Live {
  now: string;
  agents: Record<string, "waiting" | "working" | "done">;
  causes: TrackedCause[];
  found: { key: string; agent: string; id: string | null; text: string }[];
  fallback: string | null;
}

/** What a person watching should see, worked out from the steps so far. */
export function live(steps: Progress[]): Live {
  const view: Live = {
    now: "Starting", agents: Object.fromEntries(Object.keys(AGENTS).map((a) => [a, "waiting"])),
    causes: [], found: [], fallback: null,
  };
  view.agents.supervisor = "working";
  steps.forEach((s, i) => {
    if (s.kind === "thinking") view.now = s.turn === 1 ? "Planning the first checks" : "Weighing the evidence";
    if (s.kind === "report") view.now = "Checking each figure against its source";
    if (s.kind === "causes") view.causes = s.causes;
    if (s.kind === "fallback") {
      // The fixed rules start again, so what the model had found is no longer part of the answer.
      Object.assign(view, { fallback: s.text, causes: [], found: [], now: "Asking the specialists" });
      for (const a of Object.keys(DOING)) view.agents[a] = "waiting";
    }
    if (s.kind === "check") {
      view.now = DOING[s.agent] ?? `Looking up: ${words((s.tool ?? "records").replace(/^(get|list|search)_/, "")).toLowerCase()}`;
      if (s.agent !== "supervisor") view.agents[s.agent] = "working";
    }
    if (s.kind === "no_result" && s.agent !== "supervisor") view.agents[s.agent] = "done";
    if (s.kind === "evidence") {
      if (s.agent !== "supervisor") view.agents[s.agent] = "done";
      view.found.push({ key: s.id ?? `${s.agent}-${i}`, agent: s.agent, id: s.id, text: s.text });
    }
  });
  return view;
}
