// Port of src/cosmos/code_length.py (BUILD_PLAN section 7.1). Tested against Python fixtures.

export function gamma(x: number): number {
  if (!Number.isInteger(x) || x < 1) throw new Error("gamma is defined for integers >= 1");
  return 2 * Math.floor(Math.log2(x)) + 1;
}

export function log2Comb(n: number, r: number): number {
  if (r < 0 || r > n) throw new Error(`C(${n}, ${r}) undefined`);
  const k = Math.min(r, n - r);
  let s = 0;
  for (let i = 1; i <= k; i++) s += Math.log2(n - k + i) - Math.log2(i);
  return s;
}

/** L(A) = gamma(k) + N log2 k */
export function mapLength(modules: readonly string[]): number {
  const k = new Set(modules).size;
  return k === 0 ? 0 : gamma(k) + modules.length * Math.log2(k);
}

/** L(F | A) for files given by index into `modules`. */
export function commitLength(
  files: readonly number[],
  modules: readonly string[],
  sizes: Map<string, number>,
): number {
  const per = new Map<string, number>();
  for (const f of files) {
    const m = modules[f];
    if (m === undefined) throw new Error(`file ${f} has no module`);
    per.set(m, (per.get(m) ?? 0) + 1);
  }
  if (per.size === 0) throw new Error("a commit touches at least one file");
  let bits = gamma(per.size) + log2Comb(sizes.size, per.size);
  for (const [m, f] of per) bits += gamma(f) + log2Comb(sizes.get(m) ?? 0, f);
  return bits;
}

export function sizesOf(modules: readonly string[]): Map<string, number> {
  const s = new Map<string, number>();
  for (const m of modules) s.set(m, (s.get(m) ?? 0) + 1);
  return s;
}

export interface Footprint {
  files: number[];
  weight: number;
}

/** E = L(A) + sum of weight * L(F | A) over the footprints. */
export function energy(modules: readonly string[], footprints: readonly Footprint[]): number {
  const sizes = sizesOf(modules);
  let e = mapLength(modules);
  for (const fp of footprints) e += fp.weight * commitLength(fp.files, modules, sizes);
  return e;
}
