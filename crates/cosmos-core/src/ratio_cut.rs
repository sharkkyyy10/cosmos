//! The Chandrasekhar Limit's spectral floor (Python reference: `cosmos.limit.bound`).

use nalgebra::{DMatrix, SymmetricEigen};

/// `B_k`: the sum of the `k` smallest eigenvalues of `L = D - W` (negative rounding noise clipped to 0).
/// `weights` is a dense row-major `n x n` symmetric matrix.
pub fn ratio_cut_bound(weights: &[f64], n: usize, k: usize) -> Option<f64> {
    if weights.len() != n * n || k > n {
        return None;
    }
    let w = DMatrix::from_row_slice(n, n, weights);
    let mut lap = -w.clone();
    for i in 0..n {
        lap[(i, i)] += w.row(i).sum();
    }
    let mut values: Vec<f64> = SymmetricEigen::new(lap)
        .eigenvalues
        .iter()
        .copied()
        .collect();
    values.sort_by(f64::total_cmp);
    Some(values.iter().take(k).map(|v| v.max(0.0)).sum())
}
