from __future__ import annotations

import numpy as np

OldPerson = tuple[int, str | None, np.ndarray]


def _has_display_name(name: str | None) -> bool:
    return bool(name and name.strip())


def match_clusters_to_persons(
    old_persons: list[OldPerson],
    new_centroids: np.ndarray,
    threshold: float,
) -> dict[int, int]:
    """Greedy one-to-one match of new clusters to existing person rows.

    Returns mapping from new cluster index -> existing person_id.
    On merge ties (similar scores), prefers a person row with a custom display_name.
    If one old cluster splits into multiple new clusters, only the best match reuses
    the existing person id.
    """
    if not old_persons or new_centroids.size == 0:
        return {}

    old_ids = [p[0] for p in old_persons]
    old_names = [p[1] for p in old_persons]
    old_centroids = np.stack([p[2] for p in old_persons])

    sims = new_centroids @ old_centroids.T
    candidates: list[tuple[int, int, float]] = []
    for new_idx in range(sims.shape[0]):
        row = sims[new_idx]
        ranked: list[tuple[int, float]] = []
        for old_idx, score in enumerate(row):
            score_f = float(score)
            if score_f >= threshold:
                ranked.append((old_idx, score_f))
        if not ranked:
            continue
        ranked.sort(
            key=lambda item: (
                -item[1],
                -int(_has_display_name(old_names[item[0]])),
            )
        )
        old_idx, score = ranked[0]
        candidates.append((new_idx, old_idx, score))

    candidates.sort(
        key=lambda item: (
            -item[2],
            -int(_has_display_name(old_names[item[1]])),
        )
    )
    used_new: set[int] = set()
    used_old: set[int] = set()
    result: dict[int, int] = {}
    for new_idx, old_idx, _score in candidates:
        if new_idx in used_new or old_idx in used_old:
            continue
        result[new_idx] = old_ids[old_idx]
        used_new.add(new_idx)
        used_old.add(old_idx)
    return result
