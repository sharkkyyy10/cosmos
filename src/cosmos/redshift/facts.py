"""Facts, not prose: mechanically checkable statements extracted from code, each citing a file span."""

from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Fact:
    kind: str  # "signature" | "imports" | "defines"
    file: str
    symbol: str
    value: str
    start: int  # first cited line (1-based)
    end: int  # last cited line (inclusive)

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.file}:{self.symbol}"

    def to_json(self) -> dict[str, object]:
        return asdict(self)


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = ast.unparse(node.args)
    ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({args}){ret}"


def python_facts(file: str, text: str) -> list[Fact]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return regex_facts(file, text)
    out: list[Fact] = []
    imports: list[str] = []
    import_lines: list[int] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body_start = node.body[0].lineno if node.body else node.lineno
            end = max(node.lineno, body_start - 1)
            out.append(Fact("signature", file, node.name, _signature(node), node.lineno, end))
            out.append(Fact("defines", file, node.name, "function", node.lineno, node.lineno))
        elif isinstance(node, ast.ClassDef):
            out.append(Fact("defines", file, node.name, "class", node.lineno, node.lineno))
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    body_start = item.body[0].lineno if item.body else item.lineno
                    end = max(item.lineno, body_start - 1)
                    out.append(
                        Fact(
                            "signature", file, f"{node.name}.{item.name}", _signature(item), item.lineno, end
                        )
                    )
        elif isinstance(node, ast.Import):
            imports += [a.name for a in node.names]
            import_lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom):
            imports.append("." * node.level + (node.module or ""))
            import_lines.append(node.lineno)
    if imports:
        out.append(
            Fact("imports", file, "*", ",".join(sorted(set(imports))), min(import_lines), max(import_lines))
        )
    return out


_SIG = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:export\s+)?(?:static\s+)?"
    r"(?:fn|fun|func|function|def)\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*(\([^)]*\))?"
)


def regex_facts(file: str, text: str) -> list[Fact]:
    """Function signatures in Rust, Go, JavaScript/TypeScript and Ruby, one line each."""
    out = []
    for i, line in enumerate(text.splitlines(), start=1):
        m = _SIG.match(line)
        if m:
            out.append(Fact("signature", file, m.group(1), line.strip().rstrip("{").strip(), i, i))
    return out


def extract(file: str, text: str) -> list[Fact]:
    if file.endswith(".py"):
        return python_facts(file, text)
    if file.rsplit(".", 1)[-1] in {"rs", "go", "js", "ts", "jsx", "tsx", "mjs", "rb", "kt"}:
        return regex_facts(file, text)
    return []
