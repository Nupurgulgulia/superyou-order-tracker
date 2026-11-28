import { describe, expect, it } from "vitest";
import { causeBalances, highlight, pctCount, progressLabel, reviewPayload, shortcut } from "./logic";

const group = (key: string, value_paise: number) => ({ key, value_paise, count: 1, share: 0, cumulative_share: 0 });

describe("cause totals check", () => {
  it("balances when causes equal the Week screen's lost value", () => {
    const cause = { total_lost_paise: 1500, by_owner: [group("transporter", 1000), group("unknown", 500)], by_reason: [group("damage", 1500)] };
    expect(causeBalances(cause, 1500)).toEqual({ ok: true, difference: 0 });
  });

  it("fails on a one-paisa difference", () => {
    const cause = { total_lost_paise: 1501, by_owner: [group("transporter", 1501)], by_reason: [group("damage", 1501)] };
    expect(causeBalances(cause, 1500)).toEqual({ ok: false, difference: 1 });
  });

  it("fails when the owner breakdown does not add up even if the total does", () => {
    const cause = { total_lost_paise: 1500, by_owner: [group("transporter", 1000)], by_reason: [group("damage", 1500)] };
    expect(causeBalances(cause, 1500).ok).toBe(false);
  });
});

describe("review actions", () => {
  const owners = ["transporter", "unknown"];
  const reasons = ["damage", "unknown"];

  it("confirm and mark_unknown carry only the action and an optional note", () => {
    expect(reviewPayload("confirm")).toEqual({ action: "confirm", note: undefined });
    expect(reviewPayload("mark_unknown", { note: "  no info  " })).toEqual({ action: "mark_unknown", note: "no info" });
  });

  it("change needs an owner and a reason from the taxonomy", () => {
    expect(reviewPayload("change", { owner: "transporter", reason: "damage", owners, reasons }))
      .toEqual({ action: "change", owner: "transporter", reason: "damage", note: undefined });
    expect(() => reviewPayload("change", { owner: "transporter", owners, reasons })).toThrow(/owner and a reason/);
    expect(() => reviewPayload("change", { owner: "alien", reason: "damage", owners, reasons })).toThrow(/Unknown owner/);
  });

  it("keyboard shortcuts map to actions", () => {
    expect(shortcut("c")).toBe("confirm");
    expect(shortcut("U")).toBe("mark_unknown");
    expect(shortcut("e")).toBe("change");
    expect(shortcut("j")).toBe("next");
    expect(shortcut("ArrowUp")).toBe("prev");
    expect(shortcut("x")).toBeNull();
  });

  it("progress and percentages show counts", () => {
    expect(progressLabel(12, 40)).toBe("12 of 40 reviewed");
    expect(pctCount(49, 78)).toBe("62.8% (49 of 78)");
    expect(pctCount(0, 0)).toBe("n/a (0 of 0)");
  });
});

describe("evidence highlight", () => {
  it("marks the verbatim evidence inside the remark", () => {
    expect(highlight("SKU-1: 3 cs damaged in transit", "damaged in transit")).toEqual([
      { text: "SKU-1: 3 cs ", hit: false }, { text: "damaged in transit", hit: true },
    ]);
  });
  it("returns the text unmarked when evidence is missing or absent", () => {
    expect(highlight("ok", "")).toEqual([{ text: "ok", hit: false }]);
    expect(highlight("ok", "not here")).toEqual([{ text: "ok", hit: false }]);
  });
});
