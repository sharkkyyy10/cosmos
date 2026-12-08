//! Z/2 persistent homology in dimensions 0 and 1 with clearing (Python reference:
//! `cosmos.holes.persistence.compute`).

use std::collections::{BTreeSet, HashMap};

/// A persistence bar; `death` is `None` for a class that never dies.
#[derive(Debug, Clone, PartialEq)]
pub struct Bar {
    pub dim: usize,
    pub birth: f64,
    pub death: Option<f64>,
}

fn low(col: &BTreeSet<usize>) -> Option<usize> {
    col.iter().next_back().copied()
}

fn xor(a: &mut BTreeSet<usize>, b: &BTreeSet<usize>) {
    for x in b {
        if !a.remove(x) {
            a.insert(*x);
        }
    }
}

/// Barcode of a filtered simplicial complex given as `(sorted vertices, value)` with 1 to 3 vertices.
/// Returns `None` if a face of some simplex is missing.
pub fn h1_persistence(simplices: &[(Vec<usize>, f64)]) -> Option<Vec<Bar>> {
    let mut order: Vec<&(Vec<usize>, f64)> = simplices.iter().collect();
    order.sort_by(|a, b| {
        a.1.total_cmp(&b.1)
            .then(a.0.len().cmp(&b.0.len()))
            .then(a.0.cmp(&b.0))
    });
    let pos: HashMap<&[usize], usize> = order
        .iter()
        .enumerate()
        .map(|(i, s)| (s.0.as_slice(), i))
        .collect();
    let value: Vec<f64> = order.iter().map(|s| s.1).collect();
    let face = |s: &[usize]| pos.get(s).copied();
    let mut bars = Vec::new();

    let mut pivot_of: HashMap<usize, usize> = HashMap::new();
    let mut reduced: HashMap<usize, BTreeSet<usize>> = HashMap::new();
    let mut paired_edges = BTreeSet::new();
    for (j, s) in order.iter().enumerate().filter(|(_, s)| s.0.len() == 3) {
        let (a, b, c) = (s.0[0], s.0[1], s.0[2]);
        let mut col: BTreeSet<usize> = [face(&[a, b])?, face(&[a, c])?, face(&[b, c])?]
            .into_iter()
            .collect();
        while let Some(l) = low(&col) {
            match pivot_of.get(&l) {
                Some(k) => {
                    let other = reduced.get(k)?.clone();
                    xor(&mut col, &other);
                }
                None => break,
            }
        }
        if let Some(l) = low(&col) {
            pivot_of.insert(l, j);
            reduced.insert(j, col);
            paired_edges.insert(l);
            if value[j] > value[l] {
                bars.push(Bar {
                    dim: 1,
                    birth: value[l],
                    death: Some(value[j]),
                });
            }
        }
    }

    let mut pivot_v: HashMap<usize, usize> = HashMap::new();
    let mut reduced_e: HashMap<usize, BTreeSet<usize>> = HashMap::new();
    let mut paired_verts = BTreeSet::new();
    for (j, s) in order.iter().enumerate().filter(|(_, s)| s.0.len() == 2) {
        if paired_edges.contains(&j) {
            continue;
        }
        let mut col: BTreeSet<usize> = [face(&[s.0[0]])?, face(&[s.0[1]])?].into_iter().collect();
        while let Some(l) = low(&col) {
            match pivot_v.get(&l) {
                Some(k) => {
                    let other = reduced_e.get(k)?.clone();
                    xor(&mut col, &other);
                }
                None => break,
            }
        }
        match low(&col) {
            Some(l) => {
                pivot_v.insert(l, j);
                reduced_e.insert(j, col);
                paired_verts.insert(l);
                if value[j] > value[l] {
                    bars.push(Bar {
                        dim: 0,
                        birth: value[l],
                        death: Some(value[j]),
                    });
                }
            }
            None => bars.push(Bar {
                dim: 1,
                birth: value[j],
                death: None,
            }),
        }
    }
    for (i, s) in order.iter().enumerate() {
        if s.0.len() == 1 && !paired_verts.contains(&i) {
            bars.push(Bar {
                dim: 0,
                birth: value[i],
                death: None,
            });
        }
    }
    bars.sort_by(|a, b| {
        a.dim.cmp(&b.dim).then(a.birth.total_cmp(&b.birth)).then(
            a.death
                .unwrap_or(f64::INFINITY)
                .total_cmp(&b.death.unwrap_or(f64::INFINITY)),
        )
    });
    Some(bars)
}
