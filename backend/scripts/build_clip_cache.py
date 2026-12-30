"""Rebuild the CLIP catalogue-embedding cache (backend/storage/clip_cache.npz)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--cache-path")
    ap.add_argument("--real-database", action="store_true")
    args = ap.parse_args(argv)

    from app.config import get_settings
    url = get_settings().DATABASE_URL
    if "search_path" not in url and not args.real_database:
        print("Refusing to run: DATABASE_URL does not select a throw-away schema (search_path). "
              "Use a seeded isolated schema, or pass --real-database if you really mean it.")
        return 2

    import numpy as np
    from app.services.clip_service import ClipService
    from app.services.recommendation_service import RecommendationService, read_cache_summary, validate_embeddings

    service = RecommendationService(ClipService(), cache_path=Path(args.cache_path) if args.cache_path else None)
    service.ensure_catalog_embeddings(force=args.rebuild, allow_replace=args.replace)

    ids, emb = service._product_ids, service._embeddings
    problem = validate_embeddings(ids, emb, service._colours if service._colours is not None else [],
                                  service._lumas if service._lumas is not None else [])
    print(f"products embedded: {len(ids)}  matrix: {tuple(emb.shape)}  valid: {problem is None} {problem or ''}")
    summary = read_cache_summary(service._cache_path)
    print(f"cache file: {service._cache_path}")
    print("cache on disk:", f"{summary['count']} products, built {summary['built_at']}, "
          f"catalogue {str(summary['fingerprint'])[:12]}" if summary else "empty or missing")
    return 0 if problem is None and len(ids) else 1


if __name__ == "__main__":
    raise SystemExit(main())
