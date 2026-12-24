import { describe, expect, it } from "vitest";
import { ALL_STATES, homeFor, progress, SCREENS, STATIONS, stationOf, toneOf } from "@/lib/domain";
import { ago, compactMoney, day, exactMoney, money, words } from "@/lib/format";

describe("formatting", () => {
  it("shows cents only when there are some", () => {
    expect(money("25000.0000")).toBe("$25,000");
    expect(money("25000.5000")).toBe("$25,000.50");
    expect(money(null)).toBe("–");
    expect(exactMoney("-250")).toBe("-$250.00");
    expect(compactMoney("19637500")).toBe("$19.6M");
  });
  it("does not shift calendar dates across time zones", () => {
    expect(day("2026-01-01")).toBe("Jan 1, 2026");
  });
  it("reads states as words", () => {
    expect(words("ELIGIBILITY_PENDING")).toBe("Eligibility pending");
  });
  it("describes elapsed time", () => {
    const now = Date.parse("2026-12-24T12:00:00Z");
    expect(ago("2026-12-24T09:00:00Z", now)).toBe("3 hours ago");
  });
});

describe("the line", () => {
  it("places every state that is not an ending or a detour", () => {
    const off = ["ELIGIBILITY_REJECTED", "REJECTED", "CANCELLED", "FAILED", "EXCEPTION"];
    for (const state of ALL_STATES) expect(stationOf(state) >= 0).toBe(!off.includes(state));
  });
  it("shows an exception where it happened", () => {
    expect(STATIONS[progress("EXCEPTION", "FUNDING_PENDING")]?.key).toBe("funding");
    expect(STATIONS[progress("REJECTED", null, ["DRAFT", "SUBMITTED", "APPROVAL_PENDING"])]?.key).toBe("approval");
  });
  it("never shows a problem as good", () => {
    for (const state of ["EXCEPTION", "FAILED", "REJECTED", "ELIGIBILITY_REJECTED"]) expect(toneOf(state)).toBe("bad");
  });
});

describe("screens", () => {
  it("keeps staff screens away from investors", () => {
    const seen = SCREENS.filter((s) => s.roles.includes("investor")).map((s) => s.href);
    expect(seen).not.toContain("/ledger");
    expect(seen).not.toContain("/assistant");
    expect(homeFor(["investor"])).toBe("/portfolio");
  });
});
