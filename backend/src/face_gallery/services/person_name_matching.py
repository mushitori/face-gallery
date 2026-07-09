from __future__ import annotations

import numpy as np


def match_display_names(
    old_names: list[str],
    old_centroids: np.ndarray,
    new_centroids: np.ndarray,
    threshold: float,
) -> dict[int, str]:
    """Greedy one-to-one match of new clusters to old named centroids.

    Returns mapping from new cluster index -> display_name.
    If one old cluster splits into multiple new clusters after rescan, only the
  best-matching child receives the preserved name.
    """
    if not old_names or old_centroids.size == 0 or new_centroids.size == 0:
        return {}

    # Cosine similarity for L2-normalized centroid vectors.
    sims = new_centroids @ old_centroids.T
    candidates: list[tuple[int, int, float]] = []
    for new_idx in range(sims.shape[0]):
        old_idx = int(np.argmax(sims[new_idx]))
        score = float(sims[new_idx, old_idx])
        if score >= threshold:
            candidates.append((new_idx, old_idx, score))

    candidates.sort(key=lambda item: item[2], reverse=True)
    used_new: set[int] = set()
    used_old: set[int] = set()
    result: dict[int, str] = {}
    for new_idx, old_idx, _score in candidates:
        if new_idx in used_new or old_idx in used_old:
            continue
        result[new_idx] = old_names[old_idx]
        used_new.add(new_idx)
        used_old.add(old_idx)
    return result
