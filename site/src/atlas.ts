// The Atlas: one page per repository, built from the JSON files the Python reference wrote.
import { el, escapeHtml, fmt, lineChart, table } from "./charts";

// biome-ignore lint/suspicious/noExplicitAny: result files are plain JSON documents
type Json = any;

export interface AtlasIndex {
  repos: { name: string; title?: string; synthetic?: boolean; commits?: number; files: string[] }[];
}

async function get(path: string): Promise<Json> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}

function panel(title: string, testid: string, ...children: Node[]): HTMLElement {
  const s = document.createElement("section");
  s.className = "panel";
  s.dataset.testid = testid;
  const h = document.createElement("h4");
  h.textContent = title;
  s.append(h, ...children);
  return s;
}

function note(text: string): HTMLParagraphElement {
  const p = document.createElement("p");
  p.className = "note";
  p.textContent = text;
  return p;
}

const ym = (t: number): string => new Date(t * 1000).toISOString().slice(0, 7);

export function temperature(d: Json, src: string): HTMLElement {
  const pts: [number, number][] = d.temperature.t.map((t: number, i: number) => [t, d.temperature.bits[i]]);
  return panel(
    "Temperature",
    "atlas-temperature",
    lineChart({
      title: "Surprise per commit (30-commit moving average)",
      xLabel: "commit date",
      yLabel: "bits per commit",
      source: src,
      series: [{ name: "temperature", points: pts }],
      xFormat: ym,
      testid: "temperature-chart",
    }),
    note(
      `Weather kind: ${d.weather.kind}; Hawkes beta ${fmt(d.weather.hawkes.beta)} per day; mean ${fmt(d.temperature.mean_bits)} bits per commit.`,
    ),
  );
}

export function hubble(d: Json, src: string): HTMLElement {
  const pts: [number, number][] = d.taus.map((t: number, i: number) => [t, d.modules[i]]);
  const shade = d.plateaus.map((p: Json) => ({
    from: p.from_tau,
    to: p.to_tau,
    label: `${p.modules} modules`,
  }));
  const rows = d.boundaries
    .slice(0, 10)
    .map((b: Json) => [`${b.a} | ${b.b}`, b.persistence, b.cosmetic ? "cosmetic" : "real"]);
  return panel(
    "Hubble diagram",
    "atlas-hubble",
    lineChart({
      title: "Modules against diffusion scale",
      xLabel: "diffusion time tau (log scale)",
      yLabel: "number of modules",
      source: src,
      series: [{ name: "modules", points: pts, step: true }],
      xLog: true,
      yMin: 0,
      shade,
      testid: "hubble-chart",
    }),
    note(
      `${d.plateaus.length} plateau(s) of at least 6 consecutive scales; ${d.files} files (${d.restriction}).`,
    ),
    table(
      "Least persistent as-built boundaries (persistence below 0.2 is cosmetic)",
      ["boundary", "persistence", "verdict"],
      rows,
    ),
  );
}

export function holes(d: Json, src: string): HTMLElement {
  if (!d.holes.length) {
    return panel(
      "Holes",
      "atlas-holes",
      note(`No hole with persistence of at least 0.25 (${d.h1_bars} H1 bars). Source: ${src}.`),
    );
  }
  const figs = d.holes.slice(0, 3).map((h: Json, k: number) => ring(h, k, src));
  return panel("Holes", "atlas-holes", ...figs);
}

function ring(h: Json, k: number, src: string): HTMLElement {
  const fig = document.createElement("figure");
  fig.className = "ring";
  const files: string[] = h.files;
  const n = files.length;
  const big = n > 6;
  const svg = el("svg", {
    viewBox: "0 0 360 240",
    role: "img",
    "aria-label": `Hole ${k + 1}: a ring of ${n} files`,
  });
  const pos = files.map((_, i) => {
    const a = (2 * Math.PI * i) / n - Math.PI / 2;
    return [180 + 85 * Math.cos(a), 120 + 85 * Math.sin(a)] as const;
  });
  pos.forEach((p, i) => {
    const q = pos[(i + 1) % n] ?? p;
    svg.append(el("line", { x1: p[0], y1: p[1], x2: q[0], y2: q[1], class: "ring-edge" }));
  });
  pos.forEach((p, i) => {
    svg.append(el("circle", { cx: p[0], cy: p[1], r: big ? 9 : 6, class: "ring-node" }));
    const base = files[i]?.split("/").pop() ?? "";
    if (big) {
      svg.append(
        el("text", { x: p[0], y: p[1] + 4, "text-anchor": "middle", class: "ring-num" }, String(i + 1)),
      );
    } else {
      const below = Math.sin((2 * Math.PI * i) / n - Math.PI / 2) >= 0;
      svg.append(
        el("text", { x: p[0], y: p[1] + (below ? 20 : -12), "text-anchor": "middle", class: "tick" }, base),
      );
    }
  });
  fig.append(svg);
  const cap = document.createElement("figcaption");
  const list = files.map((f, i) => `${i + 1}. ${escapeHtml(f)}`).join("<br>");
  cap.innerHTML = `<strong>Persistence ${fmt(h.persistence)}</strong>; ${n} files. Proposed filler: <code>${escapeHtml(h.filler)}</code>.<br>${list}<br>${escapeHtml(h.explanation.split(". A concern")[0] ?? "")}.<br><span class="source">Source: ${escapeHtml(src)}</span>`;
  cap.dataset.testid = "hole-caption";
  fig.append(cap);
  return fig;
}

export function limit(d: Json, src: string): HTMLElement {
  const rows = Object.entries(d.maps).map(([name, m]: [string, Json]) => [
    name,
    m.k,
    m.bound,
    m.ratio_cut,
    m.debt_ratio === null ? "n/a" : `${fmt(m.debt_ratio)}x the floor`,
  ]);
  return panel(
    "Chandrasekhar Limit",
    "atlas-limit",
    table(
      `Spectral floor B_k and debt ratio D_k (${d.restriction}). Source: ${src}`,
      ["map", "k", "floor B_k", "RatioCut", "debt ratio"],
      rows,
      "limit-table",
    ),
  );
}

export function windtunnel(d: Json, src: string): HTMLElement {
  const rows = d.candidates.map((c: Json) => [
    c.candidate,
    c.modules,
    `${fmt(c.bits_per_commit.mean)} [${fmt(c.bits_per_commit.ci_low)}, ${fmt(c.bits_per_commit.ci_high)}]`,
    c.locality.mean,
    c.modules_per_commit.mean,
  ]);
  const ari = d.ari_vs_planted
    ? note(
        `ARI against the planted map: ${Object.entries(d.ari_vs_planted)
          .map(([k, v]) => `${k} ${fmt(v as number)}`)
          .join(", ")}.`,
      )
    : note("");
  return panel(
    "Wind Tunnel certificate",
    "atlas-windtunnel",
    table(
      `Held-out year (${d.candidates[0].test_commits} real commits no candidate saw). Source: ${src}`,
      ["candidate", "modules", "bits per commit [95% CI]", "single-module share", "modules per commit"],
      rows,
    ),
    ari,
  );
}

export function liquid(d: Json, src: string): HTMLElement {
  const rows = Object.entries(d.strategies).map(([k, v]: [string, Json]) => [
    k,
    v.units,
    v.multi_unit_deploys,
    v.blast_radius,
  ]);
  return panel(
    "Liquid Topology",
    "atlas-liquid",
    table(
      `Replay of the test year: no single number, the trade-off is the result. Source: ${src}`,
      ["strategy", "units", "multi-unit deploys (share of commits)", "blast radius (files per commit)"],
      rows,
    ),
  );
}

export function strata(d: Json, src: string): HTMLElement {
  const rows = d.methods.map((m: Json) => [m.method, m.bytes, m.bits_per_commit]);
  return panel(
    "Strata",
    "atlas-strata",
    table(
      `Whole history, ${d.blobs_verified_by_sha1} blob versions verified by SHA-1. Source: ${src}`,
      ["method", "bytes", "bits per commit"],
      rows,
    ),
    note(d.notes),
  );
}

export function redshift(d: Json, src: string): HTMLElement {
  const rows = d.methods.map((m: Json) => [m.method, m.accuracy, m.tokens, m.questions]);
  return panel(
    "Redshift",
    "atlas-redshift",
    table(
      `Memory consulted at every commit (4 questions each). Source: ${src}`,
      ["method", "accuracy", "tokens re-read", "questions"],
      rows,
    ),
  );
}

export function horizon(d: Json, src: string): HTMLElement {
  const series = d.runs.map((r: Json) => ({
    name: r.method,
    points: r.points.map((p: Json) => [p.budget, p.quality]),
    band: r.points.map((p: Json) => [p.ci_low, p.ci_high]),
  }));
  return panel(
    "Event Horizon",
    "atlas-horizon",
    lineChart({
      title: "Support recall against token budget",
      xLabel: "budget (tokens, log scale)",
      yLabel: "support recall",
      source: src,
      series,
      xLog: true,
      yMin: 0,
      yMax: 1,
    }),
    note(`${d.tasks} held-out commits. ${d.metric}.`),
  );
}

const RENDER: [string, (d: Json, src: string) => HTMLElement][] = [
  ["weather.json", temperature],
  ["windtunnel.json", windtunnel],
  ["limit.json", limit],
  ["hubble.json", hubble],
  ["holes.json", holes],
  ["liquid.json", liquid],
  ["strata.json", strata],
  ["redshift.json", redshift],
  ["horizon.json", horizon],
];

export async function renderRepo(root: HTMLElement, entry: AtlasIndex["repos"][number]): Promise<void> {
  root.replaceChildren();
  root.dataset.repo = entry.name;
  for (const [file, fn] of RENDER) {
    if (!entry.files.includes(file)) continue;
    const src = `/data/atlas/${entry.name}/${file}`;
    try {
      root.append(fn(await get(src), src));
    } catch (err) {
      root.append(note(`Could not render ${src}: ${String(err)}`));
    }
  }
}

export async function mountAtlas(select: HTMLSelectElement, root: HTMLElement): Promise<void> {
  const index = (await get("/data/atlas/index.json")) as AtlasIndex;
  const repos = [...index.repos].sort(
    (a, b) => Number(a.synthetic ?? false) - Number(b.synthetic ?? false) || a.name.localeCompare(b.name),
  );
  for (const r of repos) {
    const o = document.createElement("option");
    o.value = r.name;
    o.textContent = `${r.title ?? r.name}${r.synthetic ? " (synthetic)" : ""}`;
    select.append(o);
  }
  const show = async (): Promise<void> => {
    const entry = repos.find((r) => r.name === select.value);
    if (entry) await renderRepo(root, entry);
  };
  select.addEventListener("change", () => void show());
  const first = repos[0];
  if (first) {
    select.value = first.name;
    await show();
  }
}
