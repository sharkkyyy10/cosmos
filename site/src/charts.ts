// Small, dependency-free SVG charts. Every chart gets axis labels with units, a source note and an aria-label.

const NS = "http://www.w3.org/2000/svg";

export type Scale = (v: number) => number;

export function linear(d0: number, d1: number, r0: number, r1: number): Scale {
  const span = d1 - d0 || 1;
  return (v) => r0 + ((v - d0) / span) * (r1 - r0);
}

export function log(d0: number, d1: number, r0: number, r1: number): Scale {
  const a = Math.log10(Math.max(d0, 1e-12));
  const b = Math.log10(Math.max(d1, 1e-12));
  const lin = linear(a, b, r0, r1);
  return (v) => lin(Math.log10(Math.max(v, 1e-12)));
}

/** About `count` round ticks covering [lo, hi]. */
export function ticks(lo: number, hi: number, count = 5): number[] {
  if (!(hi > lo)) return [lo];
  const raw = (hi - lo) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step)
    out.push(Number(v.toPrecision(12)));
  return out;
}

export function logTicks(lo: number, hi: number): number[] {
  const out: number[] = [];
  for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
    const v = 10 ** e;
    if (v >= lo / 1.0001 && v <= hi * 1.0001) out.push(v);
  }
  return out.length ? out : [lo, hi];
}

export function el<K extends keyof SVGElementTagNameMap>(
  name: K,
  attrs: Record<string, string | number> = {},
  text?: string,
): SVGElementTagNameMap[K] {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  if (text !== undefined) e.textContent = text;
  return e;
}

export function fmt(v: number, digits = 3): string {
  if (!Number.isFinite(v)) return "n/a";
  const a = Math.abs(v);
  if (a >= 1e5 || (a > 0 && a < 1e-3)) return v.toExponential(1);
  return Number(v.toPrecision(digits)).toLocaleString("en-US");
}

export interface Series {
  name: string;
  points: [number, number][];
  band?: [number, number][]; // [low, high] per point
  step?: boolean;
  dashed?: boolean;
}

export interface ChartSpec {
  title: string;
  xLabel: string;
  yLabel: string;
  source: string;
  series: Series[];
  xLog?: boolean;
  yMin?: number;
  yMax?: number;
  xFormat?: (v: number) => string;
  shade?: { from: number; to: number; label: string }[];
  testid?: string;
}

const PALETTE = ["#3B2F8F", "#C2571A", "#2F7D5B", "#7A7F85"];
const W = 640;
const H = 300;
const M = { l: 64, r: 16, t: 16, b: 52 };

export function lineChart(spec: ChartSpec): HTMLElement {
  const fig = document.createElement("figure");
  fig.className = "chart";
  const svg = el("svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `${spec.title}. ${spec.yLabel} against ${spec.xLabel}.`,
  });
  if (spec.testid) svg.dataset.testid = spec.testid;
  const xs = spec.series.flatMap((s) => s.points.map((p) => p[0]));
  const ys = spec.series.flatMap((s) => [...s.points.map((p) => p[1]), ...(s.band ?? []).flat()]);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const y0 = spec.yMin ?? Math.min(...ys);
  const y1 = spec.yMax ?? Math.max(...ys);
  const sx = (spec.xLog ? log : linear)(x0, x1, M.l, W - M.r);
  const sy = linear(y0, y1 === y0 ? y0 + 1 : y1, H - M.b, M.t);
  for (const s of spec.shade ?? []) {
    const a = sx(s.from);
    const b = sx(s.to);
    svg.append(
      el("rect", { x: a, y: M.t, width: Math.max(b - a, 2), height: H - M.t - M.b, class: "shade" }),
    );
    svg.append(
      el("text", { x: (a + b) / 2, y: M.t + 14, "text-anchor": "middle", class: "shade-label" }, s.label),
    );
  }
  const xt = spec.xLog ? logTicks(x0, x1) : ticks(x0, x1);
  for (const t of xt) {
    svg.append(el("line", { x1: sx(t), x2: sx(t), y1: H - M.b, y2: H - M.b + 5, class: "axis" }));
    svg.append(
      el(
        "text",
        { x: sx(t), y: H - M.b + 18, "text-anchor": "middle", class: "tick" },
        spec.xFormat ? spec.xFormat(t) : fmt(t),
      ),
    );
  }
  for (const t of ticks(y0, y1)) {
    svg.append(el("line", { x1: M.l, x2: W - M.r, y1: sy(t), y2: sy(t), class: "grid" }));
    svg.append(el("text", { x: M.l - 8, y: sy(t) + 4, "text-anchor": "end", class: "tick" }, fmt(t)));
  }
  svg.append(el("line", { x1: M.l, x2: W - M.r, y1: H - M.b, y2: H - M.b, class: "axis" }));
  svg.append(el("line", { x1: M.l, x2: M.l, y1: M.t, y2: H - M.b, class: "axis" }));
  svg.append(
    el("text", { x: (M.l + W - M.r) / 2, y: H - 10, "text-anchor": "middle", class: "label" }, spec.xLabel),
  );
  svg.append(
    el(
      "text",
      {
        x: 14,
        y: (M.t + H - M.b) / 2,
        transform: `rotate(-90 14 ${(M.t + H - M.b) / 2})`,
        "text-anchor": "middle",
        class: "label",
      },
      spec.yLabel,
    ),
  );
  spec.series.forEach((s, i) => {
    const color = PALETTE[i % PALETTE.length] ?? "#000";
    if (s.band) {
      const up = s.points.map((p, j) => `${sx(p[0])},${sy(s.band?.[j]?.[1] ?? p[1])}`);
      const down = s.points.map((p, j) => `${sx(p[0])},${sy(s.band?.[j]?.[0] ?? p[1])}`).reverse();
      svg.append(el("polygon", { points: [...up, ...down].join(" "), fill: color, opacity: 0.15 }));
    }
    svg.append(
      el("path", {
        d: path(s.points, sx, sy, s.step ?? false),
        fill: "none",
        stroke: color,
        "stroke-width": 2,
        "stroke-dasharray": s.dashed ? "5 4" : "none",
        class: "series",
      }),
    );
  });
  fig.append(svg);
  const cap = document.createElement("figcaption");
  const legend = spec.series
    .map(
      (s, i) =>
        `<span class="key"><span class="swatch" style="background:${PALETTE[i % PALETTE.length]}"></span>${escapeHtml(s.name)}</span>`,
    )
    .join(" ");
  cap.innerHTML = `<strong>${escapeHtml(spec.title)}</strong> ${legend}<br><span class="source">Source: ${escapeHtml(spec.source)}</span>`;
  fig.append(cap);
  return fig;
}

export function path(points: [number, number][], sx: Scale, sy: Scale, step: boolean): string {
  let d = "";
  points.forEach(([x, y], i) => {
    if (i === 0) d += `M${sx(x)},${sy(y)}`;
    else if (step) d += `H${sx(x)}V${sy(y)}`;
    else d += `L${sx(x)},${sy(y)}`;
  });
  return d;
}

export function escapeHtml(s: string): string {
  return s.replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] ?? c,
  );
}

/** A table from rows of cells; the first column is a row header. */
export function table(
  caption: string,
  head: string[],
  rows: (string | number)[][],
  testid?: string,
): HTMLElement {
  const wrap = document.createElement("div");
  wrap.className = "table-wrap";
  // The wrapper scrolls on narrow screens, so it is a labelled, keyboard-reachable region.
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", caption.slice(0, 120));
  const t = document.createElement("table");
  if (testid) t.dataset.testid = testid;
  const c = document.createElement("caption");
  c.textContent = caption;
  t.append(c);
  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  for (const h of head) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = h;
    hr.append(th);
  }
  thead.append(hr);
  t.append(thead);
  const tb = document.createElement("tbody");
  for (const r of rows) {
    const tr = document.createElement("tr");
    r.forEach((v, i) => {
      const cell = document.createElement(i === 0 ? "th" : "td");
      if (i === 0) (cell as HTMLTableCellElement).scope = "row";
      cell.textContent = typeof v === "number" ? fmt(v) : v;
      if (typeof v === "number" || /^[-\d.,\s[\]x]+$/.test(String(v))) cell.classList.add("num");
      tr.append(cell);
    });
    tb.append(tr);
  }
  t.append(tb);
  wrap.append(t);
  return wrap;
}
