//! Browser bindings. Inputs are flat arrays so no serialisation library is needed in the module.

use cosmos_core::code_length::energy;
use cosmos_core::persistence::h1_persistence;
use cosmos_core::ratio_cut::ratio_cut_bound;
use wasm_bindgen::prelude::wasm_bindgen;

/// `E` in bits. `modules[i]` is file `i`'s module id; footprint `j` is the files
/// `files[offsets[j]..offsets[j + 1]]` with weight `weights[j]`. Returns NaN on invalid input.
#[wasm_bindgen]
pub fn energy_bits(modules: &[u32], files: &[u32], offsets: &[u32], weights: &[f64]) -> f64 {
    let names: Vec<String> = modules.iter().map(|m| m.to_string()).collect();
    let mut fps = Vec::with_capacity(weights.len());
    for (j, w) in weights.iter().enumerate() {
        let (Some(&a), Some(&b)) = (offsets.get(j), offsets.get(j + 1)) else {
            return f64::NAN;
        };
        let Some(slice) = files.get(a as usize..b as usize) else {
            return f64::NAN;
        };
        fps.push((slice.iter().map(|&f| f as usize).collect(), *w));
    }
    energy(&names, &fps).unwrap_or(f64::NAN)
}

/// The spectral floor `B_k` for a dense row-major `n x n` weight matrix (NaN on invalid input).
#[wasm_bindgen]
pub fn spectral_floor(weights: &[f64], n: usize, k: usize) -> f64 {
    ratio_cut_bound(weights, n, k).unwrap_or(f64::NAN)
}

/// Number of H1 classes with persistence at least `min_persistence` (deaths past the filtration count
/// to 1.0). Simplex `j` is `vertices[offsets[j]..offsets[j + 1]]` entering at `values[j]`; -1 on invalid input.
#[wasm_bindgen]
pub fn holes(vertices: &[u32], offsets: &[u32], values: &[f64], min_persistence: f64) -> i32 {
    let mut simplices = Vec::with_capacity(values.len());
    for (j, v) in values.iter().enumerate() {
        let (Some(&a), Some(&b)) = (offsets.get(j), offsets.get(j + 1)) else {
            return -1;
        };
        let Some(slice) = vertices.get(a as usize..b as usize) else {
            return -1;
        };
        simplices.push((slice.iter().map(|&x| x as usize).collect(), *v));
    }
    match h1_persistence(&simplices) {
        Some(bars) => bars
            .iter()
            .filter(|b| b.dim == 1 && b.death.unwrap_or(1.0) - b.birth >= min_persistence)
            .count() as i32,
        None => -1,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn energy_of_a_tiny_map() {
        // two modules of sizes 2 and 1: L(A) = gamma(2) + 3 = 6; one commit inside module 0 touching 2 of 2 files:
        // gamma(1) + log2 C(2,1) + gamma(2) + log2 C(2,2) = 1 + 1 + 3 + 0 = 5
        let e = energy_bits(&[0, 0, 1], &[0, 1], &[0, 2], &[1.0]);
        assert!((e - 11.0).abs() < 1e-12);
        assert!(energy_bits(&[0], &[5], &[0, 1], &[1.0]).is_nan());
    }

    #[test]
    fn a_square_without_triangles_is_one_hole() {
        let verts = [0, 1, 2, 3, 0, 1, 1, 2, 2, 3, 0, 3];
        let offsets = [0, 1, 2, 3, 4, 6, 8, 10, 12];
        let values = [0.0, 0.0, 0.0, 0.0, 0.1, 0.2, 0.3, 0.4];
        assert_eq!(holes(&verts, &offsets, &values, 0.25), 1);
        assert!((spectral_floor(&[0.0, 1.0, 1.0, 0.0], 2, 2) - 2.0).abs() < 1e-12);
    }
}
