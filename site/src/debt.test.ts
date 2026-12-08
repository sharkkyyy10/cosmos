import { describe, expect, it } from "vitest";
import { denseWeights, largestComponent, ratioCut, ringOwned } from "./debt";

describe("debt ratio pieces", () => {
  const edges: [number, number, number][] = [
    [0, 1, 2],
    [1, 2, 1],
    [3, 4, 5],
  ];
  it("finds the largest component", () => {
    expect(largestComponent(6, edges)).toEqual([0, 1, 2]);
  });
  it("computes RatioCut like the Python reference", () => {
    // modules a={0,1}, b={2}: cut = 1, RatioCut = 1/2 + 1/1
    expect(ratioCut([0, 1, 2], ["a", "a", "b"], edges)).toBeCloseTo(1.5);
    const w = denseWeights([0, 1, 2], edges);
    expect(Array.from(w)).toEqual([0, 2, 0, 2, 0, 1, 0, 1, 0]);
  });
  it("knows when one module owns a ring", () => {
    expect(ringOwned([0, 1], ["a", "a"])).toBe(true);
    expect(ringOwned([0, 1], ["a", "b"])).toBe(false);
  });
});
