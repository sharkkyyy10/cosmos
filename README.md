# Cosmos

> Your codebase has a forecast, a limit and a proof. Cosmos computes all three.

**Live:** https://cosmos.shantpaulchanditala.workers.dev

![The Cosmos site: the Orrery, where dragging a file between modules updates E, D_k and the Holes](docs/screenshot.png)

Cosmos treats a repository's history of change as its law of motion. It fits one forecaster to that history
(a multivariate Hawkes process over modules, **Weather**) and prices architecture, storage, context and staleness in
one currency, bits, while each engine is judged by its own held-out metric. The engines: module
boundaries (**Wind Tunnel**), a proven floor on what any boundaries could achieve (**Chandrasekhar Limit**),
the scales at which the code has structure (**Hubble**), missing abstractions as persistent rings of co-change
(**Holes**), agent memory whose staleness is measured in bits (**Redshift**), lossless history compression
(**Strata**), context packs under a token budget (**Event Horizon**) and deployment units (**Liquid
Topology**), plus a .NET runtime whose remote edges need a fault-injection certificate (**Orbital**, **Visa**,
**Seismograph**). Every claim ships with a certificate that `cosmos cert verify` re-runs bit for bit, and every
engine has a kill criterion. The "proof" is mathematical where it can be (the Limit is Ky Fan's theorem, guarded
by a brute-force property test) and a replayable certificate everywhere else.

## Results

Every number below is read from a committed file in `results/`. The corpus is twelve public repositories
(requests, flask, express, sinatra, junit4, okhttp, ripgrep, axum, cobra, gin, jekyll, click), pinned in
`corpus/corpus.lock.json`, each tested on the held-out year after its training history (2025 for ten of them;
sinatra 2024 and junit4 2021, their last years with at least 30 commits).

| Engine | Kill criterion (held-out year, full corpus) | Measured | Verdict |
|---|---|---|---|
| Weather | Hawkes must beat Poisson, or resample must beat last-year frequencies | Hawkes beats Poisson on 12 of 12 repositories, +2.89 nats per event [1.57, 4.41] | passes |
| Wind Tunnel | must beat co-change clustering on held-out bits per commit | 2.68 fewer bits per commit [1.81, 3.53]; better on 12 of 12 | passes |
| Chandrasekhar Limit | debt ratio must correlate (Spearman ρ ≥ 0.3) with held-out cross-module churn | ρ = 0.17 | **negative**: a correct bound with no practical signal |
| Hubble | boundary persistence must predict merged or removed boundaries (AUC ≥ 0.6) | AUC 0.55 over 768 boundaries | **negative** |
| Holes | fillers must emerge ≥ 2× more often than around matched cycles, p < 0.05 | 1 of 8 holes vs 1 of 1,400 cycles (175×), p = 0.015 | passes, on a small sample |
| Redshift | ≥ 99% of always-reread accuracy at ≤ 50% of its tokens | 99.99% of always-reread's accuracy at 17% of its tokens (11 repositories; junit4 is Java, which the fact extractor does not parse, so its own certificate records a negative) | passes |
| Strata | smaller than `git gc --aggressive`, model bytes included | 32.7 MB vs 73.3 MB for git and 35.2 MB for zstd -19 --long; smaller than both on 12 of 12 | passes |
| Event Horizon | above BM25 at the two smallest budgets with non-overlapping 95% CIs | support recall 0.157 [0.140, 0.174] vs 0.139 [0.123, 0.156] at 1,000 tokens | **negative**: ahead at every budget, intervals overlap from 1,000 to 8,000 tokens; whole-file recall is below BM25 at every budget |
| Liquid Topology | must not be dominated by the directory split on both replay metrics | multi-unit deploys 7.0% vs 23.2%; blast radius 438 vs 140 files | passes, as a trade-off |
| Seismograph / Visa | any miss or false positive on Constellation fails the build | 3 of 3 planted assumptions found, no false positive; only checkout → pricing denied | passes |
| Unification | one shared forecast must beat separate heuristics on ≥ 4 of 5 metrics | wins 1 of 5 by the strict (unpaired) rule; paired differences favour it on 4 of 5 | **negative** |

The MBB result (`results/mbb.json`): Event Horizon support recall on 1,263 held-out commits, pooled over the
corpus.

| Budget (tokens) | 1,000 | 2,000 | 4,000 | 8,000 | 16,000 |
|---|---|---|---|---|---|
| ours | 0.157 | 0.247 | 0.369 | 0.460 | 0.555 |
| BM25 | 0.139 | 0.210 | 0.356 | 0.430 | 0.498 |
| recency | 0.085 | 0.136 | 0.243 | 0.299 | 0.360 |

On the planted-truth synthetic universe (seed 7, full size): Wind Tunnel recovers the planted modules with
ARI 0.85, below the directories (0.89) and co-change clustering (0.87), and ties co-change clustering on held-out bits
(16.52 vs 16.57 per commit, overlapping intervals); Hubble shows exactly two plateaus matching the planted modules (ARI 0.81) and groups (ARI 0.87);
the planted five-file ring is the only hole (persistence 0.34); the as-built map sits at 2.20× its spectral
floor and the Wind Tunnel proposal at 1.95×; Strata stores 1,960 commits in 70,775 bytes against 966,015 for
`git gc --aggressive`; Redshift answers every question with 32% of always-reread's tokens when consulted at every
commit (66% at every third commit, 104% at every tenth).

## Limits, stated plainly

- Cosmos does not beat the Shannon limit. No lossless codec shrinks every input; Strata models code history
  better and counts its own model's bytes.
- Cosmos does not provide infinite context. Event Horizon's token cost follows information; the rest stays behind
  exact `path@blob` handles. Support recall counts a file when one verbatim, cited line of it is in the pack.
  Counting whole files only, Event Horizon is below BM25 on the corpus at every budget (0.096 vs 0.139 at 1,000
  tokens, 0.449 vs 0.498 at 16,000; `full_file_recall` in each repository's `horizon.json`).
- The Chandrasekhar Limit is a lower bound from a relaxation, not the optimum, and on real repositories it is
  loose (debt ratios of 31× to 240×).
- Redshift saves tokens when the memory is consulted more often than the code changes; consulted every tenth
  commit it costs 4% more than re-reading on the synthetic universe, and the age-TTL baseline is cheaper.
- Seven of the eight holes found in real repositories are in axum, mostly release rings (changelogs and manifests
  that change in pairs); the filler-emergence result rests on those 8 holes.
- Several test years are small (37 to 55 commits for six repositories). The public repositories have no runtime,
  so Liquid Topology's replay there uses change independence only; Visas are exercised on the Constellation sample.
- Choices made on synthetic data (Hubble's minimum plateau length, the Holes normalisation and smoothing, Event
  Horizon's summary share) and every other difference from the plan are listed in `docs/DEVIATIONS.md`.

## Quickstart

```bash
bash scripts/setup.sh                         # Python ≥ 3.11, .NET 10, Node 22, Rust
.venv/bin/cosmos synth --seed 7 --out /tmp/u7 # a synthetic universe with planted truth
.venv/bin/cosmos windtunnel /path/to/repo     # boundaries, with a held-out certificate
.venv/bin/cosmos limit /path/to/repo          # the spectral floor and your debt ratio
.venv/bin/cosmos holes /path/to/repo          # missing abstractions
.venv/bin/cosmos strata pack /path/to/repo out.strata
.venv/bin/cosmos redshift serve --repo /path/to/repo   # JSON-RPC memory on stdio
.venv/bin/cosmos cert verify results/certificates --quick
```

`cosmos bench --quick` runs the synthetic MBB bench in seconds; `cosmos bench --full` runs the twelve-repository
protocol (about two hours on a laptop) and `cosmos bench --full --aggregate` recomputes the corpus verdicts from
the per-repository results.

## How it works

1. **Weather** mines `git log` (rename-aware), fits a Hawkes process with an exponential kernel by EM, and samples
   200 forecast years by Ogata thinning; empirical footprints say which files each event touches.
2. **Bits.** One two-part MDL code prices a module map and every commit under it (Elias-gamma counts plus binomial
   choices); it is prefix-free, so it never under-counts.
3. **Engines** read the same futures: local search on forecast bits (Wind Tunnel), Ky Fan's eigenvalue bound on
   RatioCut (Limit), Markov-stability partitions across diffusion scales (Hubble), Z/2 persistence of the
   co-change complex (Holes), z-scored fact staleness (Redshift), range coding under the forecast plus zstd (Strata),
   BM25 + co-change packing along module boundaries (Event Horizon), mutual information of weekly change streams
   (Liquid Topology).
4. **Certificates** record command, seed, input hash and result; `cosmos cert verify` re-runs them.
5. **Ports.** The Rust crates (`crates/`) and the site's TypeScript match the Python reference on committed
   fixtures; the site's Orrery runs the Rust kernels in WebAssembly.

## Privacy

Cosmos runs on your machine or in your CI. The site is static files plus committed results; it sets no cookies
and sends nothing anywhere.

## Development

```bash
bash scripts/setup.sh    # once
bash scripts/check.sh    # the single quality gate, before every commit
```

Python is the reference implementation (`src/cosmos/`); .NET lives in `dotnet/`, Rust in `crates/`, the site in
`site/`. See `CONTRIBUTING.md` and `SECURITY.md`.

## Licence

MIT. To cite, see `CITATION.cff`.
