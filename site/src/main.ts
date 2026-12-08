import "@fontsource/newsreader/400.css";
import "@fontsource/newsreader/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "./style.css";
import { mountAtlas } from "./atlas";
import { fmt } from "./charts";
import { mountConstellation } from "./constellation";
import { denseWeights, type Edge, largestComponent, ratioCut, ringOwned } from "./debt";
import { fmtBits, mountOrrery, type OrreryData } from "./orrery";
import { mountPrior } from "./prior";
import { mountResults } from "./results";
import { loadWasm, moduleIds, packFootprints } from "./wasm";

interface FullOrrery extends OrreryData {
  cochange: Edge[];
  windtunnel: string[];
  holes: string[][];
}

const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
const setMotion = (): void => {
  document.documentElement.dataset.motion = reduce.matches ? "off" : "on";
};
setMotion();
reduce.addEventListener("change", setMotion);

async function json<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return (await res.json()) as T;
}

const byId = <T extends HTMLElement>(id: string): T | null => document.getElementById(id) as T | null;

async function orrery(): Promise<void> {
  const svg = document.getElementById("orrery-svg") as SVGSVGElement | null;
  const energyOut = byId("energy");
  const debtOut = byId("debt");
  const movedOut = byId("moved");
  const holesOut = byId("holes");
  const note = byId("orrery-note");
  if (!svg || !energyOut || !debtOut || !movedOut || !holesOut) return;
  const data = await json<FullOrrery>("/data/atlas/synth-7/orrery.json");
  const wasm = await loadWasm();
  const packed = packFootprints(data.footprints);
  const keep = largestComponent(data.files.length, data.cochange);
  const dense = denseWeights(keep, data.cochange);
  const floors = new Map<number, number>();
  const floor = (k: number): number => {
    if (!floors.has(k)) floors.set(k, wasm.spectral_floor(dense, keep.length, k));
    return floors.get(k) ?? Number.NaN;
  };
  const index = new Map(data.files.map((f, i) => [f, i]));
  const rings = data.holes.map((r) => r.map((f) => index.get(f) ?? -1));
  let current = [...data.modules];
  const energy = (modules: readonly string[]): number => {
    current = [...modules];
    return wasm.energy_bits(moduleIds(modules), packed.files, packed.offsets, packed.weights);
  };
  const update = (e: number, moved: number): void => {
    energyOut.textContent = fmtBits(e);
    energyOut.dataset.bits = e.toFixed(6);
    energyOut.dataset.engine = "wasm";
    movedOut.textContent = String(moved);
    const k = new Set(keep.map((v) => current[v])).size;
    const d = ratioCut(keep, current, data.cochange) / floor(k);
    debtOut.textContent = Number.isFinite(d) ? `${fmt(d)}x the floor (k = ${k})` : "n/a";
    debtOut.dataset.value = d.toFixed(6);
    const owned = rings.filter((r) => ringOwned(r, current)).length;
    holesOut.textContent = rings.length
      ? `${rings.length} ring(s); ${owned} owned by one module, ${rings.length - owned} still open`
      : "none";
    holesOut.dataset.owned = String(owned);
  };
  const controls = mountOrrery(svg, data, energy, update);
  byId("reset")?.addEventListener("click", () => controls.assign(data.modules));
  byId("proposal")?.addEventListener("click", () => controls.assign(data.windtunnel.map((m) => `wt-${m}`)));
  if (note) {
    note.textContent = `Synthetic universe 7 (full size), ${data.files.length} files. Footprints: ${data.footprint_note}. D_k uses the ${keep.length} files of the largest co-change component.`;
  }
}

async function main(): Promise<void> {
  mountPrior(byId("prior-root") as HTMLElement);
  const tasks: Promise<void>[] = [orrery()];
  const select = byId<HTMLSelectElement>("atlas-repo");
  const atlasRoot = byId("atlas-root");
  if (select && atlasRoot) tasks.push(mountAtlas(select, atlasRoot));
  const results = byId("results-root");
  if (results) tasks.push(mountResults(results));
  const con = byId("constellation-root");
  if (con) tasks.push(mountConstellation(con));
  await Promise.all(tasks);
}

main().catch((err: unknown) => {
  const note = byId("orrery-note");
  if (note) note.textContent = `Could not load data: ${String(err)}`;
});
