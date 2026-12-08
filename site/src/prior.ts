// Prior art, credited (BUILD_PLAN section 4). "Not found" means we did not find prior work, not that none exists.
import { table } from "./charts";

const ROWS: [string, string, string][] = [
  [
    "Co-change (logical coupling) mining",
    "Known",
    "Zimmermann et al., ROSE (2004); Oliva & Gerosa; Silva et al., co-change clustering (2015, 2019)",
  ],
  [
    "Explaining why entities co-change",
    "Known",
    "Lozano, Noguera & Jonckers, Explaining Why Methods Change Together (SCAM 2014)",
  ],
  [
    "MDL / information-theoretic modularisation",
    "Known for static structure",
    "Lutz (2002); Andritsos & Tzerpos, LIMBO; Yu, Yassine & Goldberg (2007)",
  ],
  [
    "Simulating software evolution",
    "Known",
    "Baelen & Cai (WICSA/ECSA 2012); Stopford & Counsell; repository-evolution forecasting (SWE-Future, 2026)",
  ],
  ["Fault-injection resilience testing", "Known", "Filibuster (SoCC 2021), Cast (2026), FastFI (2026)"],
  [
    "Wrong-assumption detection by perturbing underdetermined APIs",
    "Known inside one JVM",
    "NonDex (Gyori et al.)",
  ],
  [
    "Self-verifying agent memory with citations",
    "Known",
    "Coding-tool memories that verify cited code before use; Kage",
  ],
  [
    "Multi-scale community detection",
    "Known",
    "Markov stability (Delvenne, Yaliraki & Barahona 2010); Laplacian renormalization group (Villegas et al. 2023)",
  ],
  [
    "Language models as lossless compressors",
    "Known",
    "Delétang et al., Language Modeling Is Compression (ICLR 2024); LLMZip",
  ],
  [
    "Recursive processing of unbounded inputs",
    "Known",
    "Zhang, Kraska & Khattab (2025); Yang, Srebro & Li (ICML 2026)",
  ],
  [
    "Early-warning signals of project tipping",
    "Known at project level",
    "Chalmers MSc thesis (2026); Garcia et al., forecasting architectural decay",
  ],
  [
    "MDL of the future change stream as the architecture objective, with a time-split certificate",
    "Not found",
    "Builds on the MDL and simulation rows",
  ],
  [
    "Spectral lower bound on cross-module change cost, reported as a debt ratio",
    "Not found",
    "Builds on spectral partitioning (Ky Fan; von Luxburg's tutorial)",
  ],
  [
    "Persistent homology of the co-change complex to find missing abstractions",
    "Not found",
    "TDA has been applied to failure time series and repository embeddings, not to change structure",
  ],
  [
    "Boundary perturbation across components that emits pinned contract tests",
    "Not found",
    "Extends the NonDex idea across service boundaries",
  ],
  [
    "Fault-injection certificate as a hard gate for local/remote placement",
    "Not found",
    "Builds on the fault-injection row",
  ],
  [
    "Staleness measured in bits of forecast surprise, with forecast-driven refresh",
    "Not found",
    "Builds on the agent-memory row",
  ],
  [
    "One shared forecaster coupling five engines in one bit ledger",
    "Not found, and the riskiest claim",
    "Must beat separately tuned engines: see the unification test",
  ],
];

export function mountPrior(root: HTMLElement): void {
  root.append(
    table(
      "Novelty status as of December 2026. Where it says not found, we did not find prior work that does it; that is a hypothesis, not a claim of being first.",
      ["piece", "status", "closest prior art"],
      ROWS,
      "prior-art",
    ),
  );
}
