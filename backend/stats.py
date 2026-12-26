"""
backend/stats.py
Builds per-game stats (all groups + per banner) using the pity engine.
Called at read time from API routes.
"""
import json
import logging
import sqlite3
from typing import Any, Optional

from backend.pity_engine import AnnotatedPull, annotate_group, compute_group_stats
from backend.plugin_loader import get_plugin

logger = logging.getLogger(__name__)


def _row_to_annotated(row: sqlite3.Row) -> AnnotatedPull:
    return AnnotatedPull(
        id=row["id"],
        game=row["game"],
        account_key=row["account_key"],
        source=row["source"],
        endpoint=row["endpoint"],
        pool_type=row["pool_type"],
        banner_id=row["banner_id"],
        banner_name=row["banner_name"],
        dedup_key=row["dedup_key"],
        ts_ms=row["ts_ms"],
        item_id=row["item_id"],
        item_name=row["item_name"],
        item_type=row["item_type"],
        rarity=row["rarity"],
        is_free=bool(row["is_free"]),
        kind=row["kind"],
        raw_json=row["raw_json"],
    )


def get_game_stats(conn: sqlite3.Connection, game_id: str) -> dict:
    """Compute full stats for a game across all pity groups."""
    plugin = get_plugin(game_id)
    if plugin is None:
        return {}

    meta = plugin.meta
    top_rarity: int = meta.get("top_rarity", 6)
    pity_groups: list[dict] = meta.get("pity_groups", [])

    # Load banners registry if it exists
    banners_path = plugin.game_dir / "banners.json"
    banners: list[dict] = []
    if banners_path.is_file():
        try:
            banners = json.loads(banners_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            logger.warning("Invalid banners.json for %s", game_id)

    # Load all pulls for this game, ascending by (ts_ms, dedup_key)
    rows = conn.execute(
        """SELECT * FROM pulls
           WHERE game=?
           ORDER BY ts_ms ASC, dedup_key ASC""",
        (game_id,),
    ).fetchall()

    pulls = [_row_to_annotated(r) for r in rows]

    # Annotate each group
    for group_cfg in pity_groups:
        annotate_group(pulls, group_cfg, banners, top_rarity)

    # Build stats per group
    group_stats = [
        compute_group_stats(pulls, g, top_rarity)
        for g in pity_groups
    ]

    # Arsenal ticket economy for Endfield
    arsenal_tickets = None
    if game_id == "endfield":
        char_draws = [p for p in pulls if p.endpoint == "char" and p.kind == "draw"]
        c6 = sum(1 for p in char_draws if p.rarity == 6)
        c5 = sum(1 for p in char_draws if p.rarity == 5)
        c4 = sum(1 for p in char_draws if p.rarity == 4)
        total_generated = c6 * 2000 + c5 * 200 + c4 * 20
        wpn_draws = [p for p in pulls if p.endpoint == "weapon" and p.kind == "draw"]
        issues_done = len(wpn_draws) // 10
        total_spent = issues_done * 1980
        arsenal_tickets = {
            "total_generated": total_generated,
            "total_spent": total_spent,
            "net_available": total_generated - total_spent,
            "issues_done": issues_done,
            "char_breakdown": {"6": c6, "5": c5, "4": c4},
            "tickets_from_6": c6 * 2000,
            "tickets_from_5": c5 * 200,
            "tickets_from_4": c4 * 20,
        }

    # Extract Recent 6★ and 5★ Drops with exact pity for avatar gallery (including gifts)
    qualified_pulls = [p for p in pulls if p.kind in ("draw", "points_gift", "gift")]
    for idx, p in enumerate(qualified_pulls, 1):
        setattr(p, "_pull_no", idx)

    recent_drops = []
    for p in reversed(qualified_pulls):
        if p.rarity in (top_rarity, top_rarity - 1):
            if game_id == "nte":
                # In NTE recent drops gallery, only characters and arcs (weapons) are shown
                if p.item_type not in ("character", "weapon") and p.endpoint not in ("char", "weapon"):
                    continue
                if p.item_name and any(ign in p.item_name.lower() for ign in ("solid dice", "fabricated dice")):
                    continue
            is_gift_drop = bool(p.is_free or p.kind in ("points_gift", "gift") or p.item_type == "gift")
            pity_val = (p.pity_before or 0) + 1 if (p.pity_before is not None and not is_gift_drop) else "Gift"
            recent_drops.append({
                "id": p.id,
                "dedup_key": p.dedup_key,
                "pull_no": getattr(p, "_pull_no", 0),
                "item_name": p.item_name,
                "item_id": p.item_id,
                "item_type": p.item_type,
                "rarity": p.rarity,
                "pity": pity_val,
                "is_top": p.rarity == top_rarity,
                "outcome": "points_gift" if is_gift_drop else p.outcome,
                "is_featured": p.outcome in ("won_5050", "guaranteed"),
                "is_gift": is_gift_drop,
                "banner_id": p.banner_id,
                "banner_name": p.banner_name,
                "pity_group_id": p.pity_group_id,
                "ts_ms": p.ts_ms,
            })

    # Overall luck analytics
    draw_pulls = [p for p in pulls if p.kind == "draw"]
    total_draws = len(draw_pulls)
    total_top = sum(1 for p in draw_pulls if p.rarity == top_rarity)
    top_pities = [(p.pity_before or 0) + 1 for p in draw_pulls if p.rarity == top_rarity and p.pity_before is not None]
    avg_top_pity = round(sum(top_pities) / len(top_pities), 2) if top_pities else 0.0

    won_5050 = sum(1 for p in draw_pulls if p.outcome == "won_5050")
    lost_5050 = sum(1 for p in draw_pulls if p.outcome == "lost_5050")
    fifty_fifty_pct = round((won_5050 / (won_5050 + lost_5050)) * 100, 1) if (won_5050 + lost_5050) > 0 else None
    pull_ratio = round((total_top / total_draws) * 100, 2) if total_draws > 0 else 0.0

    if game_id == "endfield":
        char_count = sum(1 for p in draw_pulls if p.endpoint == "char")
        currency_equiv = char_count * 160
        currency_name = "Oroberyl"
    else:
        currency_equiv = total_draws * meta.get("currency_per_pull", 160)
        currency_name = meta.get("currency_name", "Astrite")

    # Item category breakdown: Characters, Arcs/Weapons, Gliders, Items, Gifts
    total_chars = sum(1 for p in pulls if (p.item_type == "character" or p.endpoint == "char") and not p.is_free and p.kind == "draw")
    total_arcs = sum(1 for p in pulls if (p.item_type in ("weapon", "arc") or p.endpoint == "weapon") and not p.is_free and p.kind == "draw")
    total_gliders = sum(1 for p in pulls if (p.item_type == "glider" or p.endpoint == "glider") and not p.is_free and p.kind == "draw")
    total_items = sum(1 for p in pulls if (p.item_type == "item" or p.endpoint == "item") and not p.is_free and p.kind == "draw")
    total_gifts = sum(
        1 for p in pulls
        if p.item_type == "gift"
        or p.kind in ("points_gift", "gift")
        or "gift" in (p.kind or "").lower()
        or p.is_free
    )

    item_breakdown = {
        "characters": total_chars,
        "arcs": total_arcs,
        "gliders": total_gliders,
        "items": total_items,
        "gifts": total_gifts,
    }

    luck_rating = {
        "avg_featured_pity": avg_top_pity,
        "pull_ratio": pull_ratio,
        "fifty_fifty_won_pct": fifty_fifty_pct,
        "total_pulls": total_draws,
        "total_currency_equiv": currency_equiv,
        "currency_name": currency_name,
        "top_pulls_count": total_top,
        "second_pulls_count": sum(1 for p in draw_pulls if p.rarity == top_rarity - 1),
    }

    return {
        "game_id": game_id,
        "top_rarity": top_rarity,
        "groups": group_stats,
        "arsenal_tickets": arsenal_tickets,
        "recent_drops": recent_drops,
        "luck_rating": luck_rating,
        "item_breakdown": item_breakdown,
    }


def get_game_history(
    conn: sqlite3.Connection,
    game_id: str,
    group_id: Optional[str] = None,
    banner_id: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    """
    Return paginated, annotated pull history for a game.
    Filters by group and/or banner if specified.
    """
    plugin = get_plugin(game_id)
    if plugin is None:
        return {"pulls": [], "total": 0}

    meta = plugin.meta
    top_rarity: int = meta.get("top_rarity", 6)
    pity_groups: list[dict] = meta.get("pity_groups", [])

    banners_path = plugin.game_dir / "banners.json"
    banners: list[dict] = []
    if banners_path.is_file():
        try:
            banners = json.loads(banners_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass

    rows = conn.execute(
        """SELECT * FROM pulls
           WHERE game=?
           ORDER BY ts_ms ASC, dedup_key ASC""",
        (game_id,),
    ).fetchall()

    pulls = [_row_to_annotated(r) for r in rows]

    for group_cfg in pity_groups:
        annotate_group(pulls, group_cfg, banners, top_rarity)

    # Filter
    filtered = pulls
    if group_id:
        filtered = [p for p in filtered if p.pity_group_id == group_id]
    if banner_id:
        filtered = [p for p in filtered if p.banner_id == banner_id]

    # Assign sequential pull_no within filtered scope
    draws_in_filter = [p for p in filtered if p.kind == "draw"]
    for idx, p in enumerate(draws_in_filter, 1):
        setattr(p, "_pull_no", idx)

    # Return newest-first
    filtered_desc = list(reversed(filtered))
    total = len(filtered_desc)
    page = filtered_desc[offset: offset + limit]

    pulls_out = []
    for p in page:
        d = p.to_dict()
        pull_no = getattr(p, "_pull_no", None)
        d["pull_no"] = pull_no
        d["pull_number"] = pull_no
        if p.pity_before is not None:
            d["pity"] = p.pity_before + 1
        elif p.pity_after is not None:
            d["pity"] = p.pity_after
        else:
            d["pity"] = None
        pulls_out.append(d)

    return {
        "pulls": pulls_out,
        "total": total,
        "offset": offset,
        "limit": limit,
    }
