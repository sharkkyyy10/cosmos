"""Deterministic synthetic repositories with planted truth.

A synthetic universe is a real git repository written with ``git fast-import`` (fixed author,
dates from the simulated clock, no hooks). What is planted:

* 6 modules in a two-level hierarchy (2 groups x 3 modules), 8-15 small Python files each;
* commit times from a Hawkes process with known ``mu``, ``alpha``, ``beta``;
* a hidden coupling: two files in different modules that always change together, with no import;
* a hole: five files in five modules forming a ring of pairwise co-changes, no three together;
* a derived file ``gen/tables.py`` produced by ``tools/codegen.py`` from ``tools/tables.csv``;
* two files whose directory disagrees with the module they actually change with.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from cosmos.gitio import git_env
from cosmos.rng import rng
from cosmos.weather.hawkes import Hawkes, simulate

SYNTH_VERSION = 5
GROUPS = (("core", "store", "query"), ("web", "auth", "jobs"))
MODULES = tuple(m for g in GROUPS for m in g)
EPOCH = 1_672_531_200  # 2023-01-01T00:00:00Z
DAY = 86_400
AUTHOR = "synth <synth@example.invalid>"

WORDS = {
    "core": "engine graph clock event config registry signal buffer codec hash pool limits trace retry units",
    "store": "ledger page index snapshot journal shard vacuum btree cursor column batch "
    "commit tablet blob wal",
    "query": "planner parser lexer cost optimizer filter join scan sort window cache plan "
    "rewrite binder stats",
    "web": "router handler session cookie template static upload stream socket render form json headers cors",
    "auth": "token login policy scope role grant secret mfa audit claims issuer signer verifier ticket nonce",
    "jobs": "queue worker cron backoff lease scheduler mailer digest report cleanup export "
    "import notify sweep",
}
VERBS = (
    "load",
    "save",
    "build",
    "check",
    "merge",
    "split",
    "parse",
    "emit",
    "apply",
    "reset",
    "scan",
    "fold",
)
PARAMS = ("key", "value", "ctx", "limit", "items", "flag", "path", "size", "mode", "depth")
RING_MODULES = ("core", "store", "web", "auth", "jobs")

CODEGEN_SRC = '''"""Write gen/tables.py from tools/tables.csv. Deterministic: sorted keys, fixed format."""

import sys


def render(csv_text):
    rows = []
    for line in csv_text.splitlines()[1:]:
        if line.strip():
            key, value = line.split(",")
            rows.append((key.strip(), int(value)))
    rows.sort()
    body = "".join(f"    {key!r}: {value},\\n" for key, value in rows)
    head = '"""Lookup tables. Do not edit by hand: tools/codegen.py writes this file."""\\n\\n'
    return head + "TABLE = {\\n" + body + "}\\n"


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    with open(src) as fh:
        text = fh.read()
    with open(dst, "w") as fh:
        fh.write(render(text))
'''

STRATA_TOML = """# Derived files Strata may store as a command instead of bytes.
[[derived]]
output_glob = "gen/tables.py"
command = ["{python}", "tools/codegen.py", "tools/tables.csv", "gen/tables.py"]
inputs = ["tools/codegen.py", "tools/tables.csv"]
"""


def codegen_render(csv_text: str) -> str:
    scope: dict[str, Any] = {"__name__": "codegen"}
    exec(compile(CODEGEN_SRC, "tools/codegen.py", "exec"), scope)
    out: str = scope["render"](csv_text)
    return out


def planted_hawkes(scale: float = 1.0) -> Hawkes:
    mu = np.array([0.060, 0.050, 0.040, 0.060, 0.045, 0.040]) * scale
    alpha = np.full((6, 6), 0.05)
    for g in ((0, 1, 2), (3, 4, 5)):
        for i in g:
            for j in g:
                alpha[i, j] = 0.22 if i == j else 0.12
    alpha[1, 0] = 0.32  # strongest planted excitation: core events trigger store changes
    return Hawkes(mu=mu, alpha=alpha, beta=1.0 / 7.0)


SIZES = {"quick": (730.0, 0.62), "full": (1460.0, 1.75), "tiny": (240.0, 1.0)}


@dataclass
class Func:
    name: str
    params: list[str]
    rev: int = 0


@dataclass
class SourceFile:
    path: str
    module: str  # planted module
    funcs: list[Func] = field(default_factory=list)

    def render(self) -> str:
        stem = self.path.rsplit("/", 1)[-1][:-3]
        lines = [
            f'"""{self.module}.{stem}: {stem} utilities."""',
            "",
            "from __future__ import annotations",
            "",
        ]
        lines += [f'TOPIC = "{self.module}"', ""]
        for f in self.funcs:
            args = ", ".join(f.params)
            lines += ["", f"def {f.name}({args}):"]
            lines.append(f'    """{f.name.replace("_", " ")} for the {self.module} layer."""')
            lines.append(f"    result = [{args}]  # rev {f.rev}")
            lines.append("    return result")
        return "\n".join(lines) + "\n"


@dataclass
class Truth:
    seed: int
    size: str
    modules: dict[str, str]
    groups: list[list[str]]
    ring: list[str]
    hidden_pair: list[str]
    derived: str
    misplaced: list[str]
    hawkes: dict[str, object]
    n_commits: int

    def to_json(self) -> dict[str, object]:
        return self.__dict__.copy()

    @staticmethod
    def load(repo: Path) -> Truth:
        return Truth(**json.loads((repo / ".git" / "cosmos-truth.json").read_text()))


class _Universe:
    def __init__(self, seed: int) -> None:
        self.seed = seed
        g = rng(seed, "layout")
        self.files: dict[str, SourceFile] = {}
        self.by_module: dict[str, list[str]] = {m: [] for m in MODULES}
        self.ring: list[str] = []
        for m in MODULES:
            words = WORDS[m].split()
            n = int(g.integers(8, 16))
            picked = [words[int(i)] for i in g.permutation(len(words))[:n]]
            for w in picked:
                path = f"{m}/{w}.py"
                sf = SourceFile(path, m)
                for _ in range(int(g.integers(2, 5))):
                    sf.funcs.append(self._new_func(g, w, sf))
                self.files[path] = sf
                self.by_module[m].append(path)
        # Two files live in the wrong directory: their behaviour follows the planted module.
        self.misplaced = []
        for planted, folder in (("web", "core"), ("jobs", "query")):
            src = self.by_module[planted][-1]
            dst = f"{folder}/{src.rsplit('/', 1)[1]}"
            sf = self.files.pop(src)
            sf.path = dst
            self.files[dst] = sf
            self.by_module[planted][-1] = dst
            self.misplaced.append(dst)
        # Ring: the second-to-last file of five modules.
        self.ring = [self.by_module[m][-2] for m in RING_MODULES]
        self.hidden = [self.by_module["store"][1], self.by_module["web"][1]]
        self.csv_rows = {f"k{i:02d}": int(g.integers(0, 1000)) for i in range(12)}
        self.by_module["store"] += ["tools/codegen.py", "tools/tables.csv", "gen/tables.py"]

    @staticmethod
    def _new_func(g: np.random.Generator, word: str, sf: SourceFile) -> Func:
        taken = {f.name for f in sf.funcs}
        for _ in range(50):
            name = f"{VERBS[int(g.integers(len(VERBS)))]}_{word}"
            if name not in taken:
                break
            name = f"{name}_{int(g.integers(100))}"
        params = [PARAMS[int(i)] for i in sorted(g.choice(len(PARAMS), int(g.integers(1, 4)), replace=False))]
        return Func(name, params)

    def csv_text(self) -> str:
        return "name,value\n" + "".join(f"{k},{v}\n" for k, v in sorted(self.csv_rows.items()))

    def content(self, path: str) -> str:
        if path == "tools/codegen.py":
            return CODEGEN_SRC
        if path == "tools/tables.csv":
            return self.csv_text()
        if path == "gen/tables.py":
            return codegen_render(self.csv_text())
        if path == "cosmos.strata.toml":
            return STRATA_TOML
        return self.files[path].render()

    def mutate(self, g: np.random.Generator, path: str) -> None:
        sf = self.files[path]
        r = g.random()
        word = path.rsplit("/", 1)[1][:-3]
        if r < 0.12 and sf.funcs:
            f = sf.funcs[int(g.integers(len(sf.funcs)))]
            if len(f.params) > 1 and g.random() < 0.5:
                f.params.pop(int(g.integers(len(f.params))))
            else:
                extra = [p for p in PARAMS if p not in f.params]
                if extra:
                    f.params.append(extra[int(g.integers(len(extra)))])
            f.rev += 1
        elif r < 0.17 and len(sf.funcs) < 7:
            sf.funcs.append(self._new_func(g, word, sf))
        else:
            sf.funcs[int(g.integers(len(sf.funcs)))].rev += 1

    def module_files(self, m: str) -> list[str]:
        return [p for p in self.by_module[m] if p in self.files and p not in self.ring]


def _footprint(u: _Universe, g: np.random.Generator, m: str) -> tuple[list[str], str]:
    """Pick the files one event on planted module ``m`` touches, and its commit kind."""
    group = next(gr for gr in GROUPS if m in gr)
    pool = u.module_files(m)
    r = g.random()
    owner = {m2: i for i, m2 in enumerate(RING_MODULES)}
    if m in owner and r < 0.13:
        i = owner[m]
        return [u.ring[i], u.ring[(i + 1) % len(u.ring)]], "ring"
    r -= 0.13 if m in owner else 0.0
    weights = 1.0 / (np.arange(len(pool)) + 1.0) ** 0.8
    weights /= weights.sum()
    if m == "store" and r < 0.10:
        files = ["tools/tables.csv", "gen/tables.py", pool[int(g.integers(len(pool)))]]
        kind = "codegen"
    elif r < 0.20:
        other = group[int(g.integers(3))]
        while other == m:
            other = group[int(g.integers(3))]
        opool = u.module_files(other)
        a = [pool[int(i)] for i in g.choice(len(pool), int(g.integers(1, 3)), replace=False, p=weights)]
        b = [opool[int(i)] for i in g.choice(len(opool), int(g.integers(1, 3)), replace=False)]
        files = a + b
        kind = "cross"
    elif r < 0.35:
        files = [pool[int(g.choice(len(pool), p=weights))]]
        kind = "single"
    else:
        size = min(int(g.integers(3, 6)), len(pool))
        files = [pool[int(i)] for i in g.choice(len(pool), size, replace=False, p=weights)]
        kind = "module"
        if m in owner and g.random() < 0.04:
            files.append(u.ring[owner[m]])
    if u.hidden[0] in files or u.hidden[1] in files:
        files = sorted(set(files) | set(u.hidden))
    return sorted(set(files)), kind


def _fast_import_stream(commits: list[tuple[int, str, dict[str, str]]]) -> bytes:
    out = bytearray()
    for n, (ts, msg, changes) in enumerate(commits, start=1):
        mb = msg.encode()
        out += b"commit refs/heads/main\n"
        out += f"mark :{n}\n".encode()
        out += f"author {AUTHOR} {ts} +0000\ncommitter {AUTHOR} {ts} +0000\n".encode()
        out += f"data {len(mb)}\n".encode() + mb + b"\n"
        if n > 1:
            out += f"from :{n - 1}\n".encode()
        for path in sorted(changes):
            data = changes[path].encode()
            out += f"M 100644 inline {path}\ndata {len(data)}\n".encode() + data + b"\n"
        out += b"\n"
    return bytes(out)


def build(seed: int, out: Path, size: str = "quick") -> Truth:
    """Write synthetic universe ``seed`` as a git repository at ``out`` and return its truth."""
    days, scale = SIZES[size]
    u = _Universe(seed)
    model = planted_hawkes(scale)
    ts, cs = simulate(model, 2.0, days, rng(seed, "hawkes", size))
    g = rng(seed, "footprints", size)
    commits: list[tuple[int, str, dict[str, str]]] = []
    t = EPOCH
    for i, m in enumerate(MODULES):
        files = [p for p in u.by_module[m] if p in u.files]
        changes = {p: u.content(p) for p in files}
        if m == "store":
            for p in ("tools/codegen.py", "tools/tables.csv", "gen/tables.py", "cosmos.strata.toml"):
                changes[p] = u.content(p)
        commits.append((t + i * 3600, f"{m}: add {m} module", changes))
    last = commits[-1][0]
    for tday, ci in zip(ts, cs, strict=True):
        m = MODULES[int(ci)]
        files, kind = _footprint(u, g, m)
        changed: dict[str, str] = {}
        for p in files:
            if p == "tools/tables.csv":
                key = f"k{int(g.integers(0, 16)):02d}"
                u.csv_rows[key] = int(g.integers(0, 1000))
            elif p != "gen/tables.py":
                u.mutate(g, p)
        for p in files:
            changed[p] = u.content(p)
        prim = next((p for p in files if p in u.files and u.files[p].module == m), files[0])
        fname = (
            u.files[prim].funcs[int(g.integers(len(u.files[prim].funcs)))].name
            if prim in u.files
            else "tables"
        )
        verb = {"ring": "sync", "codegen": "refresh tables for", "cross": "wire"}.get(
            kind, VERBS[int(g.integers(12))]
        )
        msg = f"{m}: {verb} {fname}"
        stamp = max(EPOCH + int(tday * DAY), last + 1)
        last = stamp
        commits.append((stamp, msg, changed))

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    env = git_env() | {"GIT_AUTHOR_NAME": "synth", "GIT_AUTHOR_EMAIL": "synth@example.invalid"}
    subprocess.run(["git", "init", "-q", "-b", "main", str(out)], check=True, env=env)
    subprocess.run(
        ["git", "-C", str(out), "fast-import", "--quiet", "--done"],
        input=_fast_import_stream(commits) + b"done\n",
        check=True,
        env=env,
    )
    subprocess.run(["git", "-C", str(out), "reset", "-q", "--hard", "main"], check=True, env=env)
    modules = {sf.path: sf.module for sf in u.files.values()}
    for p in ("tools/codegen.py", "tools/tables.csv", "gen/tables.py"):
        modules[p] = "store"
    truth = Truth(
        seed=seed,
        size=size,
        modules=dict(sorted(modules.items())),
        groups=[list(gr) for gr in GROUPS],
        ring=list(u.ring),
        hidden_pair=list(u.hidden),
        derived="gen/tables.py",
        misplaced=list(u.misplaced),
        hawkes=model.to_json(),
        n_commits=len(commits),
    )
    (out / ".git" / "cosmos-truth.json").write_text(json.dumps(truth.to_json(), indent=2, sort_keys=True))
    return truth


def cache_dir() -> Path:
    return Path(os.environ.get("COSMOS_CACHE", Path(tempfile.gettempdir()) / "cosmos-cache"))


def synth_repo(seed: int, size: str = "quick") -> Path:
    """Path to a cached build of synthetic universe ``seed`` (built on first use)."""
    path = cache_dir() / f"synth-{size}-{seed}-v{SYNTH_VERSION}"
    if (path / ".git" / "cosmos-truth.json").exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".synth-{seed}-", dir=path.parent))
    build(seed, tmp / "repo", size)
    try:
        (tmp / "repo").rename(path)
    except OSError:
        if not (path / ".git" / "cosmos-truth.json").exists():
            raise
    shutil.rmtree(tmp, ignore_errors=True)
    return path


def resolve_repo(spec: str) -> Path:
    """Accept a path, ``synth:SEED[:SIZE]`` or ``corpus:NAME`` (cloned and pinned on first use)."""
    if spec.startswith("corpus:"):
        from cosmos.bench.corpus import ensure

        return ensure(spec.split(":", 1)[1])
    if spec.startswith("synth:"):
        parts = spec.split(":")
        return synth_repo(int(parts[1]), parts[2] if len(parts) > 2 else "quick")
    return Path(spec)
