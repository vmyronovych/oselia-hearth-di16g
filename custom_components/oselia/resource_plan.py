"""Pure reconciliation logic for the OSELIA dashboard Lovelace resource.

HA-free (stdlib only) so it is unit-testable without a Home Assistant runtime, matching
`dashboard.py`. `frontend.py` does the thin HA glue: read the resource collection, call
`plan_resource_ops`, then apply the returned create/update/delete.
"""
from __future__ import annotations


def _base(url: str) -> str:
    """The path part of a resource URL, ignoring the `?query` and any stray whitespace.

    Hand-added entries (the README manual-fallback) sometimes carry a leading space or an
    old `?v=`; normalising here lets us reconcile them in place instead of creating a
    duplicate that points at the same module.
    """
    return url.split("?", 1)[0].strip()


def plan_resource_ops(items, url):
    """Decide how to make exactly one resource item point at `url`.

    `items` is the current resource collection (an iterable of dicts with at least `id` and
    `url`); `url` is the desired module URL, already carrying the current `?v=<version>`.
    Returns `{"create": url|None, "update": (id, url)|None, "delete": [id, ...]}`.

    Matching is on the normalised base path, so a stray-space or stale-`?v=` entry is
    updated in place (fixing its URL), and any extra duplicates pointing at our module are
    pruned so only one canonical entry remains.
    """
    target = _base(url)
    matches = [it for it in items if _base(it.get("url", "")) == target]
    if not matches:
        return {"create": url, "update": None, "delete": []}
    keep, *dupes = matches
    update = (keep["id"], url) if keep.get("url") != url else None
    return {"create": None, "update": update, "delete": [d["id"] for d in dupes]}
