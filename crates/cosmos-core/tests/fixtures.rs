//! Equivalence with the Python reference on `tests/fixtures/kernels.json`.

use cosmos_core::code_length::{commit_length, map_length, sizes};
use cosmos_core::persistence::h1_persistence;
use cosmos_core::ratio_cut::ratio_cut_bound;
use serde::Deserialize;

#[derive(Deserialize)]
struct Fixtures {
    code_length: Vec<CodeCase>,
    ratio_cut_bound: Vec<BoundCase>,
    h1_persistence: Vec<PersistenceCase>,
}

#[derive(Deserialize)]
struct CodeCase {
    modules: Vec<String>,
    commits: Vec<Vec<usize>>,
    map_bits: f64,
    commit_bits: Vec<f64>,
}

#[derive(Deserialize)]
struct BoundCase {
    n: usize,
    k: usize,
    weights: Vec<Vec<f64>>,
    bound: f64,
}

#[derive(Deserialize)]
struct PersistenceCase {
    simplices: Vec<(Vec<usize>, f64)>,
    bars: Vec<(usize, f64, Option<f64>)>,
}

#[allow(clippy::unwrap_used, clippy::expect_used)]
fn load() -> Fixtures {
    let path = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../tests/fixtures/kernels.json"
    );
    serde_json::from_str(&std::fs::read_to_string(path).expect("fixtures")).expect("parse")
}

fn close(a: f64, b: f64) -> bool {
    (a - b).abs() <= 1e-9 * a.abs().max(b.abs()).max(1.0)
}

#[test]
#[allow(clippy::unwrap_used)]
fn code_lengths_match_the_reference() {
    for case in load().code_length {
        assert!(close(map_length(&case.modules), case.map_bits));
        let s = sizes(&case.modules);
        for (files, want) in case.commits.iter().zip(&case.commit_bits) {
            assert!(close(
                commit_length(files, &case.modules, &s).unwrap(),
                *want
            ));
        }
    }
}

#[test]
#[allow(clippy::unwrap_used)]
fn spectral_bounds_match_the_reference() {
    for case in load().ratio_cut_bound {
        let flat: Vec<f64> = case.weights.into_iter().flatten().collect();
        let got = ratio_cut_bound(&flat, case.n, case.k).unwrap();
        assert!(
            (got - case.bound).abs() <= 1e-9 * case.bound.abs().max(1.0),
            "{got} vs {}",
            case.bound
        );
    }
}

#[test]
#[allow(clippy::unwrap_used)]
fn barcodes_match_the_reference_exactly() {
    for case in load().h1_persistence {
        let bars = h1_persistence(&case.simplices).unwrap();
        let got: Vec<(usize, f64, Option<f64>)> = bars
            .into_iter()
            .map(|b| (b.dim, b.birth, b.death))
            .collect();
        assert_eq!(got, case.bars);
    }
}
