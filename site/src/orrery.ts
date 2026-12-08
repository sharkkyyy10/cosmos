import type { Footprint } from "./codeLength";

export interface OrreryData {
  files: string[];
  modules: string[];
  footprints: Footprint[];
  footprint_note: string;
  energy_bits: number;
}

export type EnergyFn = (modules: readonly string[]) => number;

export interface OrreryControls {
  assign(modules: readonly string[]): void;
}

const NS = "http://www.w3.org/2000/svg";
const W = 720;
const H = 440;

function el<K extends keyof SVGElementTagNameMap>(
  name: K,
  attrs: Record<string, string | number>,
): SVGElementTagNameMap[K] {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  return e;
}

export function fmtBits(x: number): string {
  return Math.round(x).toLocaleString("en-US");
}

/** Modules on an ellipse, files around their module; dragging (or [ and ]) moves a file to another module. */
export function mountOrrery(
  svg: SVGSVGElement,
  data: OrreryData,
  energy: EnergyFn,
  onChange: (e: number, moved: number) => void,
): OrreryControls {
  const original = [...data.modules];
  let modules = [...data.modules];
  let names: string[] = [];
  const centres = new Map<string, { x: number; y: number }>();
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const bodies = el("g", { class: "bodies" });
  const sats = el("g", { class: "satellites" });
  svg.append(bodies, sats);

  const layout = (): void => {
    const next = [...new Set(modules)].sort();
    if (next.join("\u0000") === names.join("\u0000")) return;
    names = next;
    centres.clear();
    bodies.replaceChildren();
    names.forEach((m, i) => {
      const a = (2 * Math.PI * i) / names.length - Math.PI / 2;
      const c = { x: W / 2 + 0.36 * W * Math.cos(a), y: H / 2 + 0.36 * H * Math.sin(a) };
      centres.set(m, c);
      const g = el("g", { "data-module": m });
      g.append(el("circle", { cx: c.x, cy: c.y, r: 30, class: "body" }));
      const t = el("text", { x: c.x, y: c.y + 4, "text-anchor": "middle", class: "body-label" });
      t.textContent = m;
      g.append(t);
      bodies.append(g);
    });
  };

  const place = (): void => {
    const count = new Map<string, number>();
    const total = new Map<string, number>();
    for (const m of modules) total.set(m, (total.get(m) ?? 0) + 1);
    sats.querySelectorAll<SVGCircleElement>("circle").forEach((node) => {
      const i = Number(node.dataset.file);
      const m = modules[i] ?? "";
      const c = centres.get(m) ?? { x: 0, y: 0 };
      const j = count.get(m) ?? 0;
      count.set(m, j + 1);
      const a = (2 * Math.PI * j) / (total.get(m) ?? 1);
      const r = 40 + 8 * (j % 3);
      node.setAttribute("cx", String(c.x + r * Math.cos(a)));
      node.setAttribute("cy", String(c.y + r * Math.sin(a)));
      node.classList.toggle("moved", modules[i] !== original[i]);
      node.setAttribute("aria-label", `${data.files[i]}, in module ${m}`);
    });
  };

  const update = (): void => {
    layout();
    const moved = modules.filter((m, i) => m !== original[i]).length;
    onChange(energy(modules), moved);
    place();
  };

  data.files.forEach((name, i) => {
    const s = el("circle", {
      r: 5,
      class: "sat",
      tabindex: 0,
      role: "button",
      "data-file": i,
      "data-testid": `file-${i}`,
    });
    const title = el("title", {});
    title.textContent = name;
    s.append(title);
    s.addEventListener("pointerdown", (ev) => {
      s.setPointerCapture(ev.pointerId);
      s.classList.add("dragging");
    });
    s.addEventListener("pointermove", (ev) => {
      if (!s.classList.contains("dragging")) return;
      const p = toSvg(svg, ev.clientX, ev.clientY);
      s.setAttribute("cx", String(p.x));
      s.setAttribute("cy", String(p.y));
    });
    s.addEventListener("pointerup", (ev) => {
      s.classList.remove("dragging");
      const p = toSvg(svg, ev.clientX, ev.clientY);
      let best = modules[i] ?? "";
      let bestD = Number.POSITIVE_INFINITY;
      for (const [m, c] of centres) {
        const d = (c.x - p.x) ** 2 + (c.y - p.y) ** 2;
        if (d < bestD) {
          bestD = d;
          best = m;
        }
      }
      modules[i] = best;
      update();
    });
    s.addEventListener("keydown", (ev) => {
      if (ev.key !== "]" && ev.key !== "[") return;
      const at = names.indexOf(modules[i] ?? "");
      modules[i] = names[(at + (ev.key === "]" ? 1 : names.length - 1)) % names.length] ?? "";
      update();
    });
    sats.append(s);
  });
  update();
  return {
    assign(next: readonly string[]): void {
      modules = [...next];
      update();
    },
  };
}

function toSvg(svg: SVGSVGElement, x: number, y: number): { x: number; y: number } {
  const r = svg.getBoundingClientRect();
  return { x: ((x - r.left) / r.width) * W, y: ((y - r.top) / r.height) * H };
}
