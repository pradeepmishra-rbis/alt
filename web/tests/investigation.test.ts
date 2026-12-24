import { describe, expect, it } from "vitest";
import { live } from "@/lib/investigation";
import type { Progress } from "@/lib/types";

const at = "2026-12-24T12:00:00Z";

describe("watching an investigation", () => {
  it("starts with only the supervisor at work", () => {
    const v = live([]);
    expect(v.agents.supervisor).toBe("working");
    expect(v.agents.document).toBe("waiting");
  });
  it("follows each specialist from asked to done", () => {
    const steps: Progress[] = [
      { at, kind: "thinking", turn: 1 },
      { at, kind: "check", agent: "reconciliation", tool: "ask_reconciliation" },
      { at, kind: "check", agent: "compliance", tool: "ask_compliance" },
      { at, kind: "evidence", agent: "reconciliation", id: "E1", text: "BRK-1001 is an amount mismatch." },
    ];
    const v = live(steps);
    expect(v.agents.reconciliation).toBe("done");
    expect(v.agents.compliance).toBe("working");
    expect(v.found.map((f) => f.id)).toEqual(["E1"]);
    expect(live([...steps, { at, kind: "check", agent: "supervisor", tool: "list_documents" }]).now).toBe("Looking up: documents");
  });
  it("drops the model's findings when the fixed rules take over", () => {
    const v = live([
      { at, kind: "causes", causes: [{ cause: "SPONSOR_FEE", text: "Fee", status: "open", why: "" }] },
      { at, kind: "evidence", agent: "transaction", id: "E1", text: "x" },
      { at, kind: "fallback", text: "The model could not be reached." },
    ]);
    expect(v.found).toEqual([]);
    expect(v.causes).toEqual([]);
    expect(v.agents.transaction).toBe("waiting");
    expect(v.fallback).toContain("could not be reached");
  });
});
