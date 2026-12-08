import { describe, expect, it } from "vitest";
import { escapeHtml, fmt, linear, log, logTicks, path, ticks } from "./charts";

describe("chart helpers", () => {
  it("maps domains onto ranges", () => {
    const s = linear(0, 10, 0, 100);
    expect(s(0)).toBe(0);
    expect(s(5)).toBe(50);
    const l = log(1, 100, 0, 2);
    expect(l(1)).toBeCloseTo(0);
    expect(l(10)).toBeCloseTo(1);
    expect(l(100)).toBeCloseTo(2);
  });

  it("makes round, increasing ticks", () => {
    const t = ticks(0, 1);
    expect(t[0]).toBe(0);
    expect(t.at(-1)).toBe(1);
    for (let i = 1; i < t.length; i++) expect(t[i] as number).toBeGreaterThan(t[i - 1] as number);
    expect(logTicks(0.5, 2000)).toEqual([1, 10, 100, 1000]);
  });

  it("builds step and line paths, formats numbers and escapes text", () => {
    const id = (v: number) => v;
    expect(
      path(
        [
          [0, 0],
          [1, 2],
        ],
        id,
        id,
        false,
      ),
    ).toBe("M0,0L1,2");
    expect(
      path(
        [
          [0, 0],
          [1, 2],
        ],
        id,
        id,
        true,
      ),
    ).toBe("M0,0H1V2");
    expect(fmt(1234.5678)).toBe("1,230");
    expect(fmt(Number.NaN)).toBe("n/a");
    expect(escapeHtml("<a&b>")).toBe("&lt;a&amp;b&gt;");
  });
});
