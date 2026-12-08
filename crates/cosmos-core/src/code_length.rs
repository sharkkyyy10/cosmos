//! The MDL code of BUILD_PLAN section 7.1 (Python reference: `cosmos.code_length`).

use std::collections::BTreeMap;

/// Elias gamma code length of a positive integer (`gamma(0)` is defined as 0 for convenience).
pub fn gamma(x: u64) -> f64 {
    if x == 0 {
        return 0.0;
    }
    f64::from(2 * (63 - x.leading_zeros()) + 1)
}

/// `log2 C(n, r)` as a sum of logarithms.
pub fn log2_comb(n: u64, r: u64) -> f64 {
    if r > n {
        return f64::NAN;
    }
    let k = r.min(n - r);
    (1..=k)
        .map(|i| ((n - k + i) as f64).log2() - (i as f64).log2())
        .sum()
}

/// Number of files per module.
pub fn sizes(modules: &[String]) -> BTreeMap<&str, u64> {
    let mut out = BTreeMap::new();
    for m in modules {
        *out.entry(m.as_str()).or_insert(0) += 1;
    }
    out
}

/// `L(A) = gamma(k) + N log2 k`.
pub fn map_length(modules: &[String]) -> f64 {
    let k = sizes(modules).len() as u64;
    if k == 0 {
        return 0.0;
    }
    gamma(k) + modules.len() as f64 * (k as f64).log2()
}

/// `L(F | A)` for a commit given as file indices into `modules`; `None` for an empty or invalid commit.
pub fn commit_length(
    files: &[usize],
    modules: &[String],
    sizes: &BTreeMap<&str, u64>,
) -> Option<f64> {
    let mut per: BTreeMap<&str, u64> = BTreeMap::new();
    for &f in files {
        *per.entry(modules.get(f)?.as_str()).or_insert(0) += 1;
    }
    if per.is_empty() {
        return None;
    }
    let k = sizes.len() as u64;
    let s = per.len() as u64;
    let mut bits = gamma(s) + log2_comb(k, s);
    for (m, f) in per {
        bits += gamma(f) + log2_comb(*sizes.get(m)?, f);
    }
    Some(bits)
}

/// `E = L(A) + sum of weight * L(F | A)`.
pub fn energy(modules: &[String], footprints: &[(Vec<usize>, f64)]) -> Option<f64> {
    let s = sizes(modules);
    let mut e = map_length(modules);
    for (files, w) in footprints {
        e += w * commit_length(files, modules, &s)?;
    }
    Some(e)
}
