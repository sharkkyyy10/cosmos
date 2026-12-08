import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { describe, expect, it } from "vitest";
import { energy } from "./codeLength";
import { moduleIds, packFootprints } from "./wasm";

interface Orrery {
  modules: string[];
  footprints: { files: number[]; weight: number }[];
  energy_bits: number;
}

describe("WebAssembly energy", () => {
  it("matches the Python reference and the TypeScript port", async () => {
    const mod = await import(pathToFileURL(`${process.cwd()}/public/wasm/cosmos_wasm.js`).href);
    mod.initSync({ module: readFileSync("public/wasm/cosmos_wasm_bg.wasm") });
    const doc = JSON.parse(readFileSync("public/data/atlas/synth-7/orrery.json", "utf8")) as Orrery;
    const p = packFootprints(doc.footprints);
    const e = mod.energy_bits(moduleIds(doc.modules), p.files, p.offsets, p.weights) as number;
    expect(Math.abs(e - doc.energy_bits)).toBeLessThan(1e-3);
    expect(Math.abs(e - energy(doc.modules, doc.footprints))).toBeLessThan(1e-6);
  });
});
