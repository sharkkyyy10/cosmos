// Seismograph and Visa on the Constellation sample: findings, Visas and the emitted contract tests.
import { table } from "./charts";

// biome-ignore lint/suspicious/noExplicitAny: result files are plain JSON documents
type Json = any;

export async function mountConstellation(root: HTMLElement): Promise<void> {
  const res = await fetch("/data/constellation.json");
  if (!res.ok) return;
  const d: Json = await res.json();
  root.append(
    table(
      `Hidden assumptions Seismograph found (planted: ${d.seismo.planted.length}; found: ${d.seismo.findings.length}). Source: /data/constellation.json`,
      ["provider -> consumer", "perturbation", "planted"],
      d.seismo.findings.map((f: string) => {
        const [edge, pert] = f.split(":");
        return [edge ?? f, pert ?? "", d.seismo.planted.includes(f) ? "yes" : "no"];
      }),
      "findings",
    ),
    table(
      "Visas: each edge run remotely under latency, timeout, 503, connection reset, duplicate delivery and reordering",
      ["caller -> callee", "verdict", "faults that broke a scenario"],
      d.visa.edges.map((e: Json) => [
        `${e.caller} -> ${e.callee}`,
        e.verdict,
        e.failed_faults.join(", ") || "none",
      ]),
      "visas",
    ),
  );
  for (const [name, text] of Object.entries(d.contracts as Record<string, string>)) {
    const det = document.createElement("details");
    const sum = document.createElement("summary");
    sum.textContent = `Emitted contract test: ${name}`;
    const pre = document.createElement("pre");
    const code = document.createElement("code");
    code.textContent = text;
    pre.append(code);
    det.append(sum, pre);
    root.append(det);
  }
}
