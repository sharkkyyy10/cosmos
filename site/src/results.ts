// Corpus-level results: the MBB chart, every kill-criterion verdict, the unification test and the ledger.
import { escapeHtml, fmt, lineChart, table } from "./charts";

// biome-ignore lint/suspicious/noExplicitAny: result files are plain JSON documents
type Json = any;

async function get(path: string): Promise<Json | null> {
  const res = await fetch(path);
  return res.ok ? res.json() : null;
}

function h3(text: string): HTMLHeadingElement {
  const h = document.createElement("h3");
  h.textContent = text;
  return h;
}

function p(text: string, cls = ""): HTMLParagraphElement {
  const e = document.createElement("p");
  e.textContent = text;
  if (cls) e.className = cls;
  return e;
}

const ENGINE_TITLES: Record<string, string> = {
  weather: "Weather",
  windtunnel: "Wind Tunnel",
  limit: "Chandrasekhar Limit",
  hubble: "Hubble",
  holes: "Holes",
  redshift: "Redshift",
  strata: "Strata",
  horizon: "Event Horizon",
  liquid: "Liquid Topology",
  unification: "Unification",
};

function iv(x: Json): string {
  return Array.isArray(x) ? `${fmt(x[0])} [${fmt(x[1])}, ${fmt(x[2])}]` : fmt(Number(x));
}

function summaryOf(kind: string, r: Json): string {
  switch (kind) {
    case "weather":
      return `Hawkes minus Poisson log-likelihood per event ${iv(r.hawkes_minus_poisson_per_event)} (Hawkes wins on ${r.repos_hawkes_wins} repos); last-year minus resample Brier ${iv(r.lastyear_minus_resample_brier)}`;
    case "windtunnel":
      return `co-change minus Wind Tunnel ${iv(r.cochange_minus_windtunnel_bits)} bits per held-out commit; Wind Tunnel wins on ${r.repos_won} repos`;
    case "limit":
      return `Spearman rho ${r.spearman_rho === null ? "n/a" : fmt(r.spearman_rho)} over ${r.repos} repos`;
    case "hubble":
      return `AUC ${r.auc === null ? "n/a" : fmt(r.auc)} over ${r.boundaries} boundaries (${r.positives} later merged or removed)`;
    case "holes":
      return `${r.holes} holes, ${r.random_cycles} matched cycles; filler rates ${fmt(r.hole_filler_rate)} vs ${fmt(r.random_filler_rate)}; enrichment ${r.enrichment_infinite ? "infinite" : r.enrichment === null ? "n/a" : fmt(r.enrichment)}; p ${r.permutation_p === null ? "n/a" : fmt(r.permutation_p)}`;
    case "redshift":
      return `accuracy ratio ${iv(r.accuracy_ratio)}, token share ${iv(r.token_share)} over ${r.repos} repos`;
    case "strata":
      return `${fmt(r.strata_bytes)} bytes vs ${fmt(r.git_gc_bytes)} for git gc --aggressive and ${fmt(r.zstd_tar_bytes)} for the zstd tar; smaller than git on ${r.repos_smaller_than_gc} repos, than the tar on ${r.repos_smaller_than_tar}`;
    case "horizon": {
      const o = r.points.ours;
      const b = r.points["baseline:bm25"];
      return `at 1,000 tokens ${fmt(o["1000"].quality)} vs ${fmt(b["1000"].quality)} for BM25; at 2,000 ${fmt(o["2000"].quality)} vs ${fmt(b["2000"].quality)}`;
    }
    case "liquid":
      return `multi-unit deploys ${Object.entries(r.multi_unit_deploys)
        .map(([k, v]) => `${k} ${fmt(v as number)}`)
        .join(", ")}; blast radius ${Object.entries(r.blast_radius)
        .map(([k, v]) => `${k} ${fmt(v as number)}`)
        .join(", ")}`;
    case "unification":
      return `unified wins on ${r.wins} of 5 metrics`;
    default:
      return "";
  }
}

export async function mountResults(root: HTMLElement): Promise<void> {
  const [mbb, corpus, ledger, certs] = await Promise.all([
    get("/data/mbb.json"),
    get("/data/corpus.json"),
    get("/data/ledger.json"),
    get("/data/certificates.json"),
  ]);
  if (mbb) {
    root.append(h3("Event Horizon: support recall against budget (the MBB result)"));
    root.append(
      lineChart({
        title: "Support recall against token budget, pooled over the corpus",
        xLabel: "budget (tokens, log scale)",
        yLabel: "support recall",
        source: "/data/mbb.json",
        series: mbb.runs.map((r: Json) => ({
          name: r.method,
          points: r.points.map((q: Json) => [q.budget, q.quality]),
          band: r.points.map((q: Json) => [q.ci_low, q.ci_high]),
        })),
        xLog: true,
        yMin: 0,
        yMax: 1,
        testid: "mbb-chart",
      }),
    );
    const budgets = mbb.runs[0].points.map((q: Json) => q.budget);
    root.append(
      table(
        `Support recall with 95% bootstrap intervals (n = ${mbb.runs[0].points[0].n} held-out commits; ${escapeHtml(mbb.generated_by)})`,
        ["method", ...budgets.map((b: number) => `${b.toLocaleString("en-US")} tokens`)],
        mbb.runs.map((r: Json) => [
          r.method,
          ...r.points.map((q: Json) => `${fmt(q.quality)} [${fmt(q.ci_low)}, ${fmt(q.ci_high)}]`),
        ]),
        "mbb-table",
      ),
    );
  }
  if (corpus) {
    root.append(h3("Every kill criterion, including the negatives"));
    root.append(
      table(
        `Verdicts on the held-out years of ${corpus.repos.length} public repositories (source: /data/corpus.json)`,
        ["engine", "verdict", "measured"],
        Object.entries(corpus.verdicts).map(([k, v]) => [
          ENGINE_TITLES[k] ?? k,
          v === "pass" ? "passes" : "negative",
          summaryOf(k, corpus.results[k]),
        ]),
        "verdicts",
      ),
    );
    const u = corpus.results.unification;
    root.append(h3("Unification: one forecast against separately tuned engines"));
    root.append(
      table(
        "Means across repositories with 95% bootstrap intervals; a win needs non-overlapping intervals (source: /data/corpus.json)",
        ["metric", "better", "unified", "separate", "paired difference", "unified wins"],
        Object.entries(u.metrics).map(([k, m]: [string, Json]) => [
          k.replaceAll("_", " "),
          m.better,
          iv(m.unified),
          iv(m.separate),
          iv(m.paired_difference),
          m.unified_wins ? "yes" : "no",
        ]),
        "unification",
      ),
    );
    root.append(
      table(
        "Repositories and their test years (source: /data/corpus.json)",
        ["repository", "pinned commit", "test year", "commits", "test-year commits"],
        corpus.repos.map((r: Json) => [r.repo, r.sha.slice(0, 10), r.test_year, r.commits, r.test]),
      ),
    );
  }
  if (ledger) {
    root.append(h3("The Bits Ledger"));
    root.append(
      p("E is never one number: every term is reported separately, in bits, with its own interval.", "note"),
    );
    const names: string[] = ledger.repos[0]?.terms.map((t: Json) => t.name) ?? [];
    root.append(
      table(
        "Ledger terms per repository, mean bits (source: /data/ledger.json)",
        ["repository", ...names],
        ledger.repos.map((r: Json) => [
          r.repo.replace("corpus:", ""),
          ...r.terms.map((t: Json) => (t.mean === null ? "not measured" : fmt(t.mean))),
        ]),
        "ledger",
      ),
    );
  }
  if (certs) {
    root.append(h3("Certificates"));
    const counts = new Map<string, number>();
    for (const c of certs.certificates) counts.set(c.verdict, (counts.get(c.verdict) ?? 0) + 1);
    root.append(
      p(
        `${certs.certificates.length} certificates: ${[...counts].map(([v, n]) => `${n} ${v}`).join(", ")}. Each one re-runs with cosmos cert verify.`,
      ),
    );
    const det = document.createElement("details");
    const sum = document.createElement("summary");
    sum.textContent = "Every certificate";
    det.append(sum);
    root.append(det);
    det.append(
      table(
        `${certs.certificates.length} certificates; replay any of them with cosmos cert verify (source: /data/certificates.json)`,
        ["certificate", "verdict", "claim", "command"],
        certs.certificates.map((c: Json) => [c.file.replace(".json", ""), c.verdict, c.claim, c.command]),
        "certificates",
      ),
    );
  }
}
