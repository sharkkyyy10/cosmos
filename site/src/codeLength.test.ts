import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { energy, gamma, log2Comb, mapLength } from "./codeLength";

interface Orrery {
  modules: string[];
  footprints: { files: number[]; weight: number }[];
  energy_bits: number;
}

describe("code length port", () => {
  it("matches the hand-computed values", () => {
    expect([1, 2, 3, 4, 7, 8].map(gamma)).toEqual([1, 3, 3, 5, 5, 7]);
    expect(log2Comb(4, 2)).toBeCloseTo(Math.log2(6), 12);
    expect(log2Comb(10, 0)).toBe(0);
    expect(mapLength(["a", "a", "b"])).toBeCloseTo(3 + 3, 12);
  });

  it("reproduces the energy the Python reference wrote", () => {
    const doc = JSON.parse(readFileSync("public/data/atlas/synth-7/orrery.json", "utf8")) as Orrery;
    const e = energy(doc.modules, doc.footprints);
    expect(Math.abs(e - doc.energy_bits)).toBeLessThan(1e-3);
  });
});
