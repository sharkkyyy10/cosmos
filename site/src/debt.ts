// Live architectural debt ratio for the Orrery: RatioCut of the current map over the spectral floor B_k
// (B_k from the WebAssembly build of cosmos-core), on the largest connected co-change component.

export type Edge = [number, number, number];

export function largestComponent(n: number, edges: readonly Edge[]): number[] {
  const adj: number[][] = Array.from({ length: n }, () => []);
  for (const [a, b] of edges) {
    adj[a]?.push(b);
    adj[b]?.push(a);
  }
  const seen = new Array<boolean>(n).fill(false);
  let best: number[] = [];
  for (let s = 0; s < n; s++) {
    if (seen[s] || (adj[s]?.length ?? 0) === 0) continue;
    const comp: number[] = [];
    const stack = [s];
    seen[s] = true;
    while (stack.length) {
      const v = stack.pop() as number;
      comp.push(v);
      for (const u of adj[v] ?? []) {
        if (!seen[u]) {
          seen[u] = true;
          stack.push(u);
        }
      }
    }
    if (comp.length > best.length) best = comp;
  }
  return best.sort((a, b) => a - b);
}

/** RatioCut(A) = sum over modules of cut(A_j, rest) / |A_j|, over the vertices in `keep`. */
export function ratioCut(
  keep: readonly number[],
  modules: readonly string[],
  edges: readonly Edge[],
): number {
  const inKeep = new Set(keep);
  const size = new Map<string, number>();
  for (const v of keep) size.set(modules[v] ?? "", (size.get(modules[v] ?? "") ?? 0) + 1);
  const cut = new Map<string, number>();
  for (const [a, b, w] of edges) {
    if (!inKeep.has(a) || !inKeep.has(b)) continue;
    const ma = modules[a] ?? "";
    const mb = modules[b] ?? "";
    if (ma !== mb) {
      cut.set(ma, (cut.get(ma) ?? 0) + w);
      cut.set(mb, (cut.get(mb) ?? 0) + w);
    }
  }
  let total = 0;
  for (const [m, c] of cut) total += c / (size.get(m) ?? 1);
  return total;
}

export function denseWeights(keep: readonly number[], edges: readonly Edge[]): Float64Array {
  const index = new Map(keep.map((v, i) => [v, i]));
  const n = keep.length;
  const w = new Float64Array(n * n);
  for (const [a, b, x] of edges) {
    const i = index.get(a);
    const j = index.get(b);
    if (i === undefined || j === undefined) continue;
    w[i * n + j] = x;
    w[j * n + i] = x;
  }
  return w;
}

/** A ring is owned when one module holds all of its files (the abstraction that would fill it). */
export function ringOwned(ring: readonly number[], modules: readonly string[]): boolean {
  return new Set(ring.map((i) => modules[i])).size === 1;
}
