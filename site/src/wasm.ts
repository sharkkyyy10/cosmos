// Loads the cosmos-core WebAssembly build (crates/cosmos-wasm) and packs Orrery data into flat arrays.
import type { Footprint } from "./codeLength";

export interface CosmosWasm {
  energy_bits(modules: Uint32Array, files: Uint32Array, offsets: Uint32Array, weights: Float64Array): number;
  spectral_floor(weights: Float64Array, n: number, k: number): number;
}

interface WasmModule extends CosmosWasm {
  default(input?: { module_or_path: string | URL | BufferSource }): Promise<unknown>;
  initSync(input: { module: BufferSource }): unknown;
}

export interface Packed {
  files: Uint32Array;
  offsets: Uint32Array;
  weights: Float64Array;
}

export function packFootprints(footprints: readonly Footprint[]): Packed {
  const offsets = new Uint32Array(footprints.length + 1);
  const total = footprints.reduce((n, f) => n + f.files.length, 0);
  const files = new Uint32Array(total);
  const weights = new Float64Array(footprints.length);
  let at = 0;
  footprints.forEach((f, j) => {
    offsets[j] = at;
    files.set(f.files, at);
    at += f.files.length;
    weights[j] = f.weight;
  });
  offsets[footprints.length] = at;
  return { files, offsets, weights };
}

export function moduleIds(modules: readonly string[]): Uint32Array {
  const ids = new Map<string, number>();
  return Uint32Array.from(modules, (m) => {
    if (!ids.has(m)) ids.set(m, ids.size);
    return ids.get(m) ?? 0;
  });
}

export async function loadWasm(base = "/wasm/"): Promise<CosmosWasm> {
  const mod = (await import(/* @vite-ignore */ `${base}cosmos_wasm.js`)) as WasmModule;
  await mod.default({ module_or_path: `${base}cosmos_wasm_bg.wasm` });
  return mod;
}
