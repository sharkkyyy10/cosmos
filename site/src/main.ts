import "@fontsource/newsreader/400.css";
import "@fontsource/newsreader/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "./style.css";
import { fmtBits, mountOrrery, type OrreryData } from "./orrery";
import { loadWasm, moduleIds, packFootprints } from "./wasm";

interface MbbPoint {
  budget: number;
  quality: number;
}
interface Mbb {
  runs: { method: string; points: MbbPoint[] }[];
  generated_by: string;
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

async function main(): Promise<void> {
  const svg = document.getElementById("orrery-svg") as SVGSVGElement | null;
  const energyOut = document.getElementById("energy");
  const movedOut = document.getElementById("moved");
  const note = document.getElementById("orrery-note");
  const data = await json<OrreryData>("/data/atlas/synth-7/orrery.json");
  const wasm = await loadWasm();
  const packed = packFootprints(data.footprints);
  const energyWasm = (modules: readonly string[]): number =>
    wasm.energy_bits(moduleIds(modules), packed.files, packed.offsets, packed.weights);
  if (svg && energyOut && movedOut) {
    mountOrrery(svg, data, energyWasm, (e, moved) => {
      energyOut.dataset.engine = "wasm";
      energyOut.textContent = fmtBits(e);
      energyOut.dataset.bits = e.toFixed(6);
      movedOut.textContent = String(moved);
    });
  }
  if (note) note.textContent = `Synthetic universe 7. Footprints: ${data.footprint_note}.`;
  const mbb = await json<Mbb>("/data/mbb.json");
  const results = document.getElementById("results");
  if (results) {
    const table = document.createElement("table");
    const budgets = mbb.runs[0]?.points.map((p) => p.budget) ?? [];
    table.innerHTML = `<caption>Event Horizon support recall by token budget (source: /data/mbb.json)</caption><thead><tr><th scope="col">method</th>${budgets
      .map((b) => `<th scope="col">${b.toLocaleString("en-US")} tokens</th>`)
      .join("")}</tr></thead>`;
    const body = document.createElement("tbody");
    for (const run of mbb.runs) {
      const tr = document.createElement("tr");
      const th = document.createElement("th");
      th.scope = "row";
      th.textContent = run.method;
      tr.append(th);
      for (const p of run.points) {
        const td = document.createElement("td");
        td.textContent = p.quality.toFixed(3);
        tr.append(td);
      }
      body.append(tr);
    }
    table.append(body);
    results.append(table);
  }
}

main().catch((err: unknown) => {
  const note = document.getElementById("orrery-note");
  if (note) note.textContent = `Could not load data: ${String(err)}`;
});
