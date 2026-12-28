"""
scripts/build_cf_assets.py
Stages frontend/ + read-only game catalog JSON into dist/ for Cloudflare Workers Static Assets.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
GAMES_DIR = ROOT_DIR / "games"
DIST_DIR = ROOT_DIR / "dist"

MAX_FILES = 20_000
MAX_FILE_BYTES = 25 * 1024 * 1024
CATALOG_KEYS = ("characters", "motives", "arcs", "banners")


def build_assets(*, verify_only: bool = False) -> dict:
    if not FRONTEND_DIR.is_dir():
        raise RuntimeError(f"Frontend directory not found: {FRONTEND_DIR}")

    if not verify_only:
        if DIST_DIR.exists():
            shutil.rmtree(DIST_DIR)
        DIST_DIR.mkdir(parents=True, exist_ok=True)

    copied_files = 0
    skipped_files = 0
    total_bytes = 0
    oversized: list[tuple[str, int]] = []

    target_root = FRONTEND_DIR if verify_only else DIST_DIR

    for src in FRONTEND_DIR.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(FRONTEND_DIR)
        size = src.stat().st_size

        if size == 0 or src.name.lower() == "readme.txt":
            skipped_files += 1
            continue

        if size > MAX_FILE_BYTES:
            oversized.append((str(rel), size))

        if not verify_only:
            dest = DIST_DIR / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)

        copied_files += 1
        total_bytes += size

    catalog_count = 0
    if GAMES_DIR.is_dir():
        for game_dir in sorted(GAMES_DIR.iterdir()):
            if not game_dir.is_dir() or not (game_dir / "game.json").is_file():
                continue
            game_id = game_dir.name
            out: dict = {"game_id": game_id}
            for key in CATALOG_KEYS:
                fpath = game_dir / f"{key}.json"
                if fpath.is_file():
                    out[key] = json.loads(fpath.read_text(encoding="utf-8"))
            encoded = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(encoded) > MAX_FILE_BYTES:
                oversized.append((f"catalog/{game_id}.json", len(encoded)))
            if not verify_only:
                cat_dir = DIST_DIR / "catalog"
                cat_dir.mkdir(parents=True, exist_ok=True)
                (cat_dir / f"{game_id}.json").write_bytes(encoded)
            catalog_count += 1
            copied_files += 1
            total_bytes += len(encoded)

    if oversized:
        details = ", ".join(f"{p} ({s/1024/1024:.2f} MiB)" for p, s in oversized)
        raise RuntimeError(f"Asset exceeds Cloudflare 25 MiB limit: {details}")
    if copied_files > MAX_FILES:
        raise RuntimeError(f"Asset count {copied_files} exceeds Cloudflare {MAX_FILES} limit.")

    return {
        "mode": "verify_only" if verify_only else "build",
        "files": copied_files,
        "skipped": skipped_files,
        "catalogs": catalog_count,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "dist_dir": str(target_root),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage Aether Tracker static assets for Cloudflare Workers.")
    parser.add_argument("--verify", action="store_true", help="Verify asset limits without rewriting dist/.")
    args = parser.parse_args()
    try:
        summary = build_assets(verify_only=args.verify)
        print(json.dumps(summary, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
