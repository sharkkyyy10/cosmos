"""The Chandrasekhar Limit: a proven spectral floor on cross-module change cost.

Let ``W`` be the expected co-change matrix over the forecast horizon and ``L = D - W`` its Laplacian
with eigenvalues ``0 = l_1 <= l_2 <= ... <= l_N``. For any partition into ``k`` non-empty modules,
``RatioCut(A) = sum_j cut(A_j, complement) / |A_j| >= l_1 + ... + l_k`` (Ky Fan: with
``H_uj = 1/sqrt(|A_j|)`` on ``A_j``, ``H^T H = I`` and ``RatioCut(A) = Tr(H^T L H)``).

The **architectural debt ratio** ``D_k = RatioCut(A) / B_k`` says how far a module map is from the
floor for its ``k``. The bound is a relaxation: the true optimum lies between ``B_k`` and the map.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from scipy.sparse.csgraph import connected_components

MAX_FILES = 3000
DENSE_MAX = 3000  # dense eigvalsh is fast here; eigsh(which="SA") converges slowly near zero


def laplacian(w: np.ndarray) -> np.ndarray:
    lap: np.ndarray = np.diag(w.sum(axis=1)) - w
    return lap


def ratio_cut(w: np.ndarray, labels: Sequence[int]) -> float:
    lab = np.asarray(labels)
    total = 0.0
    for m in np.unique(lab):
        inside = lab == m
        total += float(w[np.ix_(inside, ~inside)].sum()) / float(inside.sum())
    return total


def indicator(labels: Sequence[int]) -> np.ndarray:
    lab = np.asarray(labels)
    mods = np.unique(lab)
    h = np.zeros((lab.shape[0], mods.shape[0]))
    for j, m in enumerate(mods):
        inside = lab == m
        h[inside, j] = 1.0 / np.sqrt(inside.sum())
    return h


def smallest_eigenvalues(w: np.ndarray, k: int) -> np.ndarray:
    n = w.shape[0]
    if n <= DENSE_MAX:
        vals: np.ndarray = np.sort(np.linalg.eigvalsh(laplacian(w)))
        return vals[:k]
    lap = sp.csr_matrix(laplacian(w))
    vals = spla.eigsh(lap, k=min(k, n - 1), which="SA", return_eigenvectors=False, tol=1e-10)
    return np.sort(np.maximum(vals, 0.0))


def bound(w: np.ndarray, k: int) -> float:
    """``B_k``: the sum of the ``k`` smallest Laplacian eigenvalues."""
    return float(np.maximum(smallest_eigenvalues(w, k), 0.0).sum())


def restrict(
    w: np.ndarray, files: Sequence[str], activity: Mapping[str, float]
) -> tuple[np.ndarray, list[str], str]:
    """Top ``MAX_FILES`` most active files, then the largest connected component of their co-change graph."""
    note = []
    idx = list(range(len(files)))
    if len(files) > MAX_FILES:
        idx = sorted(idx, key=lambda i: (-activity.get(files[i], 0.0), files[i]))[:MAX_FILES]
        idx.sort()
        note.append(f"top {MAX_FILES} most active files of {len(files)}")
    sub = w[np.ix_(idx, idx)]
    n_comp, lab = connected_components(sp.csr_matrix((sub > 0).astype(np.int8)), directed=False)
    if n_comp > 1:
        big = Counter(lab.tolist()).most_common(1)[0][0]
        keep = [i for i, x in enumerate(lab) if x == big]
        note.append(f"largest connected component ({len(keep)} of {len(idx)} files; {n_comp} components)")
        idx = [idx[i] for i in keep]
        sub = w[np.ix_(idx, idx)]
    return sub, [files[i] for i in idx], "; ".join(note) or "all files"


def report(
    w: np.ndarray, files: Sequence[str], maps: Mapping[str, Mapping[str, str]], activity: Mapping[str, float]
) -> dict[str, Any]:
    sub, kept, note = restrict(w, files, activity)
    out: dict[str, Any] = {"files": len(kept), "restriction": note, "maps": {}}
    for name, assign in maps.items():
        names = sorted({assign[f] for f in kept})
        labels = [names.index(assign[f]) for f in kept]
        k = len(names)
        b_k = bound(sub, k)
        rc = ratio_cut(sub, labels)
        out["maps"][name] = {
            "k": k,
            "bound": b_k,
            "ratio_cut": rc,
            "debt_ratio": (rc / b_k) if b_k > 1e-12 else None,
            "holds": rc >= b_k - 1e-9 * max(1.0, abs(b_k)),
        }
    return out
