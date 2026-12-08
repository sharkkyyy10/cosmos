"""The ``cosmos`` command line."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Annotated, Any

import typer

from cosmos import __version__

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Cosmos: a physics of software.")
schema_app = typer.Typer(no_args_is_help=True, help="Validate files against the shared JSON Schemas.")
cert_app = typer.Typer(no_args_is_help=True, help="Certificates: replay every claim bit for bit.")
app.add_typer(schema_app, name="schema")
app.add_typer(cert_app, name="cert")
strata_app = typer.Typer(no_args_is_help=True, help="Strata: lossless, verified history compression.")
app.add_typer(strata_app, name="strata")
redshift_app = typer.Typer(no_args_is_help=True, help="Redshift: memory with measured staleness.")
app.add_typer(redshift_app, name="redshift")

ROOT = Path.cwd()


def write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=False, ensure_ascii=False) + "\n")


def fail(msg: str) -> None:
    typer.echo(msg, err=True)
    raise typer.Exit(1)


@app.command()
def version() -> None:
    """Print the Cosmos version."""
    typer.echo(__version__)


@app.command()
def mine(
    repo: Annotated[str, typer.Argument(help="Repository path or synth:SEED")],
    out: Annotated[Path, typer.Option(help="Output JSONL stream")] = Path("stream.jsonl"),
) -> None:
    """Mine a git history into a commit stream (rename-aware)."""
    from cosmos.mining import mine as do_mine
    from cosmos.mining import write_stream
    from cosmos.synth import resolve_repo

    commits, stats = do_mine(resolve_repo(repo))
    write_stream(commits, out)
    typer.echo(json.dumps({"commits": len(commits), **stats.to_json()}))


@app.command()
def synth(
    seed: Annotated[int, typer.Option(help="Universe seed")] = 7,
    out: Annotated[Path, typer.Option(help="Directory for the new git repository")] = Path("synth-repo"),
    size: Annotated[str, typer.Option(help="quick (~300 commits), full (~2,000) or tiny")] = "quick",
) -> None:
    """Build a deterministic synthetic repository with planted truth."""
    from cosmos.synth import build

    truth = build(seed, out, size)
    typer.echo(json.dumps({"repo": str(out), "commits": truth.n_commits, "ring": truth.ring}))


@app.command()
def bench(
    quick: Annotated[bool, typer.Option("--quick", help="CI bench on synthetic universe 7")] = False,
    full: Annotated[bool, typer.Option("--full", help="Full research protocol on the corpus")] = False,
    out: Annotated[Path, typer.Option(help="MBB output file")] = Path("results/mbb.json"),
    seed: Annotated[int, typer.Option(help="Bootstrap seed")] = 7,
) -> None:
    """Run the Meaning Budget Benchmark."""
    if quick == full:
        fail("choose exactly one of --quick or --full")
    if quick:
        from cosmos.bench import quick as q

        write_json(out, q.run(seed))
        typer.echo(f"wrote {out}")
    else:
        fail("--full lands in phase P8")


@schema_app.command("check")
def schema_check(
    kind: Annotated[str, typer.Argument(help="certificate|visa|seismo|placement|atlas|ledger|mbb")],
    files: Annotated[list[Path], typer.Argument(help="JSON files to validate")],
) -> None:
    """Validate JSON files against a schema; exit non-zero on the first invalid file."""
    from cosmos.schemas import check_file

    bad = 0
    for f in files:
        errs = check_file(kind, f)
        if errs:
            bad += 1
            typer.echo(f"✖ {f}", err=True)
            for e in errs[:10]:
                typer.echo(f"    {e}", err=True)
        else:
            typer.echo(f"✔ {f} ({kind})")
    if bad:
        raise typer.Exit(1)


@cert_app.command("verify")
def cert_verify(
    directory: Annotated[Path, typer.Argument(help="Directory of certificates")],
    quick: Annotated[
        bool, typer.Option("--quick", help="Only certificates marked quick (synthetic)")
    ] = False,
) -> None:
    """Re-run every certificate's command and require a byte-identical result."""
    from cosmos.cert import verify_dir

    if not directory.is_dir():
        fail(f"{directory} is not a directory")
    outcomes = verify_dir(directory, quick)
    for o in outcomes:
        typer.echo(f"{'✔' if o.ok else '✖'} {o.path.name}: {o.message}")
    typer.echo(f"{len(outcomes)} certificates, {sum(not o.ok for o in outcomes)} failed")
    if any(not o.ok for o in outcomes):
        raise typer.Exit(1)


@app.command()
def place(
    synthetic: Annotated[
        bool, typer.Option("--synthetic", help="Synthetic change streams and telemetry")
    ] = False,
    seed: Annotated[int, typer.Option()] = 7,
    visas: Annotated[Path | None, typer.Option(help="Directory of Visa JSON files")] = None,
    out: Annotated[Path, typer.Option()] = Path("placement.json"),
) -> None:
    """Compute placement.json (Liquid Topology)."""
    from cosmos import place as pl
    from cosmos.schemas import errors

    if not synthetic:
        fail("only --synthetic is available before phase P8")
    doc = pl.synthetic(seed, pl.load_visas(visas))
    errs = errors("placement", doc)
    if errs:
        fail("placement does not match its schema: " + "; ".join(errs))
    write_json(out, doc)
    typer.echo(f"wrote {out}: {len(doc['units'])} units, {len(doc['edges'])} edges")


@app.command()
def atlas(
    repo: Annotated[str, typer.Argument(help="Repository path or synth:SEED")] = "synth:7",
    name: Annotated[str | None, typer.Option(help="Atlas page name")] = None,
    out: Annotated[Path, typer.Option(help="Atlas root directory")] = Path("results/atlas"),
) -> None:
    """Write the Atlas files for one repository and refresh the index."""
    from cosmos.atlas import history_footprints, orrery
    from cosmos.mining import as_built_map, mine
    from cosmos.synth import resolve_repo

    commits, _ = mine(resolve_repo(repo))
    page = name or repo.replace(":", "-").rstrip("/").rsplit("/", 1)[-1]
    assign = as_built_map(f for c in commits for f in c.files)
    doc = orrery(assign, history_footprints(commits), "observed history (every commit, weight 1)")
    write_json(out / page / "orrery.json", doc)
    refresh_index(out)
    typer.echo(f"wrote {out / page}")


def refresh_index(root: Path) -> None:
    repos = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        files = sorted(f.name for f in d.glob("*.json"))
        meta_path = d / "meta.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        entry: dict[str, Any] = {"name": d.name, "files": files}
        entry.update({k: v for k, v in meta.items() if k in ("title", "synthetic", "commits")})
        repos.append(entry)
    write_json(
        root / "index.json", {"atlas_version": 1, "generated_by": "cosmos export-site", "repos": repos}
    )


def page_name(repo: str, name: str | None) -> str:
    return name or repo.replace(":", "-").rstrip("/").rsplit("/", 1)[-1]


@app.command()
def weather(
    repo: Annotated[str, typer.Argument(help="Repository path or synth:SEED")],
    split: Annotated[str, typer.Option(help="Split date (YYYY-MM-DD) or auto")] = "auto",
    name: Annotated[str | None, typer.Option(help="Atlas page name")] = None,
    out: Annotated[Path | None, typer.Option(help="Output JSON (default: the Atlas page)")] = None,
) -> None:
    """Fit Weather (Hawkes + resample fallback) and write parameters and the temperature series."""
    from cosmos.mining import mine as do_mine
    from cosmos.synth import resolve_repo
    from cosmos.weather.forecast import fit, split_at
    from cosmos.weather.temperature import moving_average, surprises

    commits, stats = do_mine(resolve_repo(repo))
    sp = split_at(split, commits)
    w = fit(commits, sp)
    bits = surprises(commits, w)
    avg = moving_average(bits)
    step = max(1, len(avg) // 400)
    doc = {
        "repo": repo,
        "split_unix": sp,
        "mining": {"commits": len(commits), **stats.to_json()},
        "weather": w.to_json(),
        "temperature": {
            "window": 30,
            "unit": "bits per commit",
            "t": [c.t for c in commits][::step],
            "bits": [round(b, 3) for b in avg][::step],
            "mean_bits": round(float(sum(bits) / max(len(bits), 1)), 4),
        },
    }
    from cosmos.cert import canon_value

    target = out or Path("results/atlas") / page_name(repo, name) / "weather.json"
    write_json(target, canon_value(doc))
    typer.echo(f"wrote {target}: {w.kind}, beta={w.model.beta:.4f}, {len(commits)} commits")


Repo = Annotated[str, typer.Argument(help="Repository path or synth:SEED[:SIZE]")]
Split = Annotated[str, typer.Option(help="Split date (YYYY-MM-DD) or auto")]
Seed = Annotated[int, typer.Option(help="Seed for sampled futures and searches")]
Samples = Annotated[int, typer.Option(help="Sampled futures (one forecast year each)")]
Name = Annotated[str | None, typer.Option(help="Atlas page name")]
Out = Annotated[Path | None, typer.Option(help="Result file (default: the Atlas page)")]
CertDir = Annotated[Path, typer.Option(help="Where to write the certificate")]


def _emit(
    kind: str,
    claim: str,
    repo: str,
    args: str,
    seed: int,
    out: Path,
    cert_dir: Path,
    name: str,
    result: dict[str, Any],
    verdict: str,
    commits: list[Any],
    verb: str | None = None,
) -> None:
    from cosmos.cert import canon_value
    from cosmos.engines import certify

    write_json(out, canon_value(result))
    command = f"cosmos {verb or kind} {repo} {args}"
    path = certify(kind, claim, repo, commits, seed, command, result, verdict, cert_dir, name)
    typer.echo(f"wrote {out} and {path} ({verdict})")


@app.command("windtunnel")
def windtunnel_cmd(
    repo: Repo,
    split: Split = "auto",
    seed: Seed = 7,
    samples: Samples = 200,
    name: Name = None,
    out: Out = None,
    cert_dir: CertDir = Path("results/certificates"),
) -> None:
    """Propose module boundaries from the forecast and certify them on the held-out year."""
    from cosmos import engines

    page = page_name(repo, name)
    result, verdict, commits = engines.windtunnel(repo, split, seed, samples)
    claim = "Wind Tunnel boundaries cost fewer bits per held-out commit than the alternatives"
    _emit(
        "windtunnel",
        claim,
        repo,
        f"--split {split} --seed {seed} --samples {samples}",
        seed,
        out or Path("results/atlas") / page / "windtunnel.json",
        cert_dir,
        page,
        result,
        verdict,
        commits,
    )


@app.command("limit")
def limit_cmd(
    repo: Repo,
    split: Split = "auto",
    seed: Seed = 7,
    samples: Samples = 200,
    name: Name = None,
    out: Out = None,
    cert_dir: CertDir = Path("results/certificates"),
) -> None:
    """Compute the spectral floor B_k and the architectural debt ratio D_k."""
    from cosmos import engines

    page = page_name(repo, name)
    result, verdict, commits = engines.limit(repo, split, seed, samples)
    claim = "RatioCut of every map is at least the sum of the k smallest Laplacian eigenvalues"
    _emit(
        "limit",
        claim,
        repo,
        f"--split {split} --seed {seed} --samples {samples}",
        seed,
        out or Path("results/atlas") / page / "limit.json",
        cert_dir,
        page,
        result,
        verdict,
        commits,
    )


@app.command("hubble")
def hubble_cmd(
    repo: Repo,
    split: Split = "auto",
    seed: Seed = 7,
    samples: Samples = 200,
    name: Name = None,
    out: Out = None,
    cert_dir: CertDir = Path("results/certificates"),
) -> None:
    """Find the scales at which the code has real structure (the Hubble diagram)."""
    from cosmos import engines

    page = page_name(repo, name)
    result, verdict, commits = engines.hubble(repo, split, seed, samples)
    claim = "Diffusion-scale partitions show plateaus at the natural scales of the codebase"
    _emit(
        "hubble",
        claim,
        repo,
        f"--split {split} --seed {seed} --samples {samples}",
        seed,
        out or Path("results/atlas") / page / "hubble.json",
        cert_dir,
        page,
        result,
        verdict,
        commits,
    )


@app.command("holes")
def holes_cmd(
    repo: Repo,
    split: Split = "none",
    seed: Seed = 7,
    name: Name = None,
    out: Out = None,
    cert_dir: CertDir = Path("results/certificates"),
) -> None:
    """Find missing abstractions: persistent rings in the co-change complex, with a filler for each."""
    from cosmos import engines

    page = page_name(repo, name)
    result, verdict, commits = engines.holes(repo, split, seed)
    claim = "Every reported hole is an H1 class of the co-change complex with persistence of at least 0.25"
    _emit(
        "holes",
        claim,
        repo,
        f"--split {split} --seed {seed}",
        seed,
        out or Path("results/atlas") / page / "holes.json",
        cert_dir,
        page,
        result,
        verdict,
        commits,
    )


@redshift_app.command("bench")
def redshift_bench(
    repo: Repo,
    seed: Seed = 7,
    name: Name = None,
    out: Out = None,
    cert_dir: CertDir = Path("results/certificates"),
) -> None:
    """Replay history and score the memory against always/never/age-TTL re-reading."""
    from cosmos import engines

    page = page_name(repo, name)
    result, verdict, commits = engines.redshift(repo, seed)
    claim = "Redshift answers with at least 99% of always-reread accuracy using at most 50% of its tokens"
    _emit(
        "redshift",
        claim,
        repo,
        f"--seed {seed}",
        seed,
        out or Path("results/atlas") / page / "redshift.json",
        cert_dir,
        page,
        result,
        verdict,
        commits,
        verb="redshift bench",
    )


@redshift_app.command("serve")
def redshift_serve(
    repo: Annotated[Path, typer.Option(help="Repository the memory is about")] = Path("."),
    store: Annotated[
        Path | None, typer.Option(help="Fact store (default <repo>/.cosmos/redshift.json)")
    ] = None,
) -> None:
    """Line-delimited JSON-RPC 2.0 on stdio: observe, recall, stats."""
    from cosmos.redshift.serve import Server

    Server(repo, store or repo / ".cosmos" / "redshift.json").serve()


Allow = Annotated[
    bool, typer.Option("--allow-generators", help="Run generators declared in cosmos.strata.toml")
]


@strata_app.command("pack")
def strata_pack(
    repo: Annotated[Path, typer.Argument(help="Repository")],
    out: Annotated[Path, typer.Argument(help="Archive to write")],
    allow_generators: Allow = False,
) -> None:
    """Pack a repository's history into one Strata archive and verify it by round trip."""
    from cosmos.strata import codec

    stats = codec.pack(repo, out, allow_generators)
    checked = codec.verify(repo, out, allow_generators)
    typer.echo(
        f"wrote {out}: {stats.total} bytes, {stats.commits} commits, {checked} blobs verified by SHA-1"
    )


@strata_app.command("unpack")
def strata_unpack(
    archive: Annotated[Path, typer.Argument(help="Strata archive")],
    out: Annotated[Path, typer.Argument(help="Directory for blobs/ and manifest.jsonl")],
    allow_generators: Allow = False,
) -> None:
    """Unpack every blob version (content-addressed) and a per-commit manifest."""
    from cosmos.strata import codec

    info = codec.unpack(archive, out, allow_generators)
    typer.echo(f"unpacked {info['commits']} commits into {out}")


@strata_app.command("bench")
def strata_bench(
    repo: Repo,
    seed: Seed = 7,
    allow_generators: Allow = False,
    name: Name = None,
    out: Out = None,
    cert_dir: CertDir = Path("results/certificates"),
) -> None:
    """Strata against git gc --aggressive and zstd -19 --long, with a round-trip check."""
    from cosmos import engines

    page = page_name(repo, name)
    result, verdict, commits = engines.strata(repo, seed, allow_generators)
    claim = "Strata reproduces every blob by SHA-1 and is no larger than git gc --aggressive, model included"
    flag = " --allow-generators" if allow_generators else ""
    _emit(
        "strata",
        claim,
        repo,
        f"--seed {seed}{flag}",
        seed,
        out or Path("results/atlas") / page / "strata.json",
        cert_dir,
        page,
        result,
        verdict,
        commits,
        verb="strata bench",
    )


@app.command("horizon")
def horizon_cmd(
    repo: Repo,
    seed: Seed = 7,
    name: Name = None,
    out: Out = None,
    cert_dir: CertDir = Path("results/certificates"),
) -> None:
    """Event Horizon context packs against BM25 and recency on held-out commits."""
    from cosmos import engines

    page = page_name(repo, name)
    result, verdict, commits = engines.horizon(repo, seed)
    claim = "Event Horizon is at least BM25 at every budget and strictly better at the two smallest"
    _emit(
        "horizon",
        claim,
        repo,
        f"--seed {seed}",
        seed,
        out or Path("results/atlas") / page / "horizon.json",
        cert_dir,
        page,
        result,
        verdict,
        commits,
    )


@app.command()
def ledger(
    repos: Annotated[list[str], typer.Argument(help="Repository paths or synth:SEED")],
    out: Annotated[Path, typer.Option(help="Ledger output")] = Path("results/ledger.json"),
) -> None:
    """Write the Bits Ledger: every term of E in bits, separately."""
    from cosmos import ledger as lg
    from cosmos.mining import mine
    from cosmos.schemas import errors
    from cosmos.synth import resolve_repo

    entries = [lg.forecast_entry(r, mine(resolve_repo(r))[0]) for r in repos]
    doc = {"ledger_version": 1, "generated_by": "cosmos ledger " + " ".join(repos), "repos": entries}
    errs = errors("ledger", doc)
    if errs:
        fail("; ".join(errs))
    write_json(out, doc)
    typer.echo(f"wrote {out}")


@app.command("export-site")
def export_site(
    results: Annotated[Path, typer.Option(help="Results directory")] = Path("results"),
    site: Annotated[Path, typer.Option(help="Site data directory")] = Path("site/public/data"),
) -> None:
    """Copy committed results into the site's data directory."""
    site.mkdir(parents=True, exist_ok=True)
    for name in ("mbb.json", "ledger.json"):
        src = results / name
        if not src.exists():
            fail(f"{src} missing")
        shutil.copyfile(src, site / name)
    atlas_src = results / "atlas"
    atlas_src.mkdir(parents=True, exist_ok=True)
    refresh_index(atlas_src)
    if (site / "atlas").exists():
        shutil.rmtree(site / "atlas")
    shutil.copytree(atlas_src, site / "atlas")
    certs = results / "certificates"
    if certs.is_dir():
        summary = []
        for p in sorted(certs.glob("*.json")):
            d = json.loads(p.read_text())
            summary.append(
                {
                    "file": p.name,
                    "kind": d["kind"],
                    "claim": d["claim"],
                    "verdict": d["verdict"],
                    "repo": d["inputs"]["repo"],
                    "result": d["result"],
                    "command": d["command"],
                }
            )
        write_json(site / "certificates.json", {"certificates": summary})
    typer.echo(f"exported results to {site}")


def main() -> None:  # pragma: no cover
    app(prog_name="cosmos")


if __name__ == "__main__":  # pragma: no cover
    main()
