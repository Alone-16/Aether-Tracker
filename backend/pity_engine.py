"""
backend/pity_engine.py
Generic, config-driven pity rules engine.

Rules are defined in game.json under "pity_groups". The engine reads pulls
from the DB (already sorted ascending by seqId/ts_ms), then annotates each
pull with pity_before, is_top, guarantee_state_before, outcome.

Pity values are NEVER stored — they are computed at read time from raw pull
records. This means changing a rule always produces correct results without
DB migration.

Supported guarantee types:
- "fifty_fifty": alternates between "at_risk" and "guaranteed" state.
- "none": no 50/50 mechanic, every pull is just counted toward hard pity.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class AnnotatedPull:
    """A pull record decorated with pity engine output."""
    # Original pull fields
    id: Optional[int]
    game: str
    account_key: str
    source: str
    endpoint: str
    pool_type: Optional[str]
    banner_id: Optional[str]
    banner_name: Optional[str]
    dedup_key: str
    ts_ms: int
    item_id: Optional[str]
    item_name: Optional[str]
    item_type: Optional[str]
    rarity: Optional[int]
    is_free: bool
    kind: str
    raw_json: Optional[str] = None
    is_gift: Optional[bool] = None
    roll_result: Optional[str] = None
    quantity: Optional[int] = 1

    # Engine output (None for non-draw or excluded pulls)
    pity_before: Optional[int] = None         # counter value BEFORE this pull
    pity_after: Optional[int] = None          # counter value AFTER this pull
    is_top_rarity: Optional[bool] = None
    guarantee_state_before: Optional[str] = None   # 'at_risk' | 'guaranteed' | 'n/a'
    outcome: Optional[str] = None             # 'won_5050' | 'lost_5050' | 'guaranteed' | 'n/a' | 'unknown'
    # Which group annotated this pull
    pity_group_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "game": self.game,
            "account_key": self.account_key,
            "source": self.source,
            "endpoint": self.endpoint,
            "pool_type": self.pool_type,
            "banner_id": self.banner_id,
            "banner_name": self.banner_name,
            "dedup_key": self.dedup_key,
            "ts_ms": self.ts_ms,
            "item_id": self.item_id,
            "item_name": self.item_name,
            "item_type": self.item_type,
            "rarity": self.rarity,
            "quantity": self.quantity,
            "is_free": self.is_free,
            "kind": self.kind,
            "is_gift": self.is_gift,
            "roll_result": self.roll_result,
            "pity_before": self.pity_before,
            "pity_after": self.pity_after,
            "is_top_rarity": self.is_top_rarity,
            "guarantee_state_before": self.guarantee_state_before,
            "outcome": self.outcome,
            "pity_group_id": self.pity_group_id,
        }


def _matches_group(pull: AnnotatedPull, match_rule: dict) -> bool:
    """
    Check if a pull falls into a pity group based on the 'match' dict.
    Supports keys: endpoint, pool_type (list or string), banner_id.
    All specified keys must match.
    """
    for key, expected in match_rule.items():
        actual = getattr(pull, key, None)
        if isinstance(expected, list):
            if actual not in expected:
                return False
        else:
            if actual != expected:
                return False
    return True


def _counts_toward_pity(pull: AnnotatedPull, group_cfg: dict) -> bool:
    """
    Returns True if this pull should advance the pity counter.
    - kind must be 'draw'
    - if count_free_pulls is False, is_free pulls don't count
    """
    if pull.kind != "draw":
        return False
    if not group_cfg.get("count_free_pulls", True) and pull.is_free:
        return False
    return True


def _get_featured_items(banner_id: Optional[str], banners: list[dict]) -> Optional[set[str]]:
    """Return the set of featured item IDs/names for the given banner_id."""
    if not banner_id or not banners:
        return None
    for b in banners:
        if b.get("id") == banner_id:
            fi = b.get("featured_items", [])
            return set(fi) if fi else None
    return None


def annotate_group(
    pulls_asc: list[AnnotatedPull],
    group_cfg: dict,
    banners: list[dict],
    top_rarity: int,
) -> list[AnnotatedPull]:
    """
    Annotate all pulls that belong to this group.
    Returns the (mutated) list with engine fields filled in.

    group_cfg keys used:
      id, match, scope, banner_key, hard_pity, soft_pity_start,
      count_free_pulls, counter_carries_across_banners, guarantee
    """
    g_id       = group_cfg["id"]
    scope      = group_cfg.get("scope", "shared")           # 'per_banner' | 'shared'
    hard_pity  = group_cfg.get("hard_pity", 80)
    carries    = group_cfg.get("counter_carries_across_banners", False)
    guar_cfg   = group_cfg.get("guarantee", {})
    guar_type  = guar_cfg.get("type", "none")               # 'fifty_fifty' | 'none'
    guar_cntr  = guar_cfg.get("counter", "per_banner")      # 'per_banner' | 'shared'
    counts_until_first = guar_cfg.get("counts_until_first_top", False)
    guar_carries = guar_cfg.get("carries_over", False)
    match_rule = group_cfg.get("match", {})

    # Per-banner or shared state
    # pity_counters: banner_id -> int (or "shared" key for scope=shared)
    pity_counters: dict[str, int] = {}
    guarantee_states: dict[str, str] = {}  # banner_id -> 'at_risk' | 'guaranteed'
    guarantee_pull_counts: dict[str, int] = {}  # for counts_until_first tracking

    prev_banner: Optional[str] = None

    for pull in pulls_asc:
        if not _matches_group(pull, match_rule):
            continue

        banner_key = "shared" if scope == "shared" else (pull.banner_id or "unknown")

        if banner_key not in guarantee_states:
            if guar_carries and prev_banner is not None:
                guarantee_states[banner_key] = guarantee_states.get(prev_banner, "at_risk")
            else:
                guarantee_states[banner_key] = "at_risk"

        # Initialize state for a new banner
        if banner_key not in pity_counters:
            if prev_banner is not None and scope == "per_banner":
                prev_guar = guarantee_states.get(prev_banner, "at_risk")
                if carries is True or carries == "until_5050":
                    pity_counters[banner_key] = pity_counters.get(prev_banner, 0)
                else:
                    pity_counters[banner_key] = 0
            else:
                pity_counters[banner_key] = 0

        if banner_key not in guarantee_pull_counts:
            guarantee_pull_counts[banner_key] = 0

        pity_before = pity_counters[banner_key]
        guar_state_before = guarantee_states[banner_key] if guar_type != "none" else "n/a"

        # Mark this pull as belonging to this group
        pull.pity_group_id = g_id
        pull.pity_before = pity_before
        pull.guarantee_state_before = guar_state_before

        is_top = pull.rarity == top_rarity and pull.kind == "draw"
        pull.is_top_rarity = is_top

        counts = _counts_toward_pity(pull, group_cfg)

        if counts:
            pity_counters[banner_key] += 1
            if guar_type == "fifty_fifty" and counts_until_first:
                # Only count toward guarantee until the first top-rarity on this banner
                if guarantee_pull_counts.get(banner_key, 0) == 0 or not is_top:
                    guarantee_pull_counts[banner_key] = guarantee_pull_counts.get(banner_key, 0) + 1

        # Determine outcome
        if pull.kind != "draw":
            pull.outcome = "n/a"
            pull.pity_after = pity_counters[banner_key]
            prev_banner = banner_key
            continue

        if not is_top:
            pull.outcome = "n/a"
            pull.pity_after = pity_counters[banner_key]
            prev_banner = banner_key
            continue

        # This is a top-rarity pull → reset pity
        pity_counters[banner_key] = 0

        if guar_type == "none":
            pull.outcome = "n/a"
        elif guar_type == "fifty_fifty":
            # Determine if the item was featured
            featured = _get_featured_items(pull.banner_id, banners)
            standard_pool = group_cfg.get("standard_items")
            item_id = pull.item_id or ""
            item_name = pull.item_name or ""

            if standard_pool is not None:
                is_standard = (item_id in standard_pool) or (item_name in standard_pool)
                is_featured = not is_standard
            elif featured is not None:
                is_featured = (item_id in featured) or (item_name in featured)
            else:
                is_featured = None

            if is_featured is None:
                pull.outcome = "unknown"
            else:
                if guar_state_before == "guaranteed":
                    if is_featured:
                        pull.outcome = "guaranteed"
                        guarantee_states[banner_key] = "at_risk"
                    else:
                        pull.outcome = "lost_5050"
                        guarantee_states[banner_key] = "guaranteed"
                elif is_featured:
                    pull.outcome = "won_5050"
                    guarantee_states[banner_key] = "at_risk"
                else:
                    pull.outcome = "lost_5050"
                    guarantee_states[banner_key] = "guaranteed"

            # Reset guarantee pull count for counts_until_first
            if counts_until_first:
                guarantee_pull_counts[banner_key] = 0
        else:
            pull.outcome = "n/a"

        pull.pity_after = pity_counters[banner_key]
        prev_banner = banner_key

    return pulls_asc


def compute_group_stats(
    pulls_asc: list[AnnotatedPull],
    group_cfg: dict,
    top_rarity: int,
) -> dict:
    """
    Compute aggregate stats for a pity group from annotated pulls.
    Only 'draw' kind rows with pity_group_id matching this group are counted.
    """
    g_id = group_cfg["id"]
    second_rarity = top_rarity - 1

    group_pulls = [
        p for p in pulls_asc
        if p.pity_group_id == g_id and p.kind == "draw"
    ]
    counted_pulls = [
        p for p in group_pulls
        if not p.is_free  # is_free excluded from pity (per Endfield rules)
           and p.rarity is not None
    ]

    total = len(counted_pulls)
    top_count = sum(1 for p in counted_pulls if p.rarity == top_rarity)
    second_count = sum(1 for p in counted_pulls if p.rarity == second_rarity)
    free_count = sum(1 for p in group_pulls if p.is_free)

    # Current pity = pity_after of the last counted pull, or 0
    current_pity = 0
    if counted_pulls:
        last = counted_pulls[-1]
        current_pity = last.pity_after if last.pity_after is not None else 0

    # Last top-rarity pull
    top_pulls = [p for p in counted_pulls if p.rarity == top_rarity]
    last_top = top_pulls[-1].to_dict() if top_pulls else None

    # Average pulls per top-rarity
    avg_per_top = round(total / top_count, 2) if top_count > 0 else None

    # 50/50 record
    won = sum(1 for p in counted_pulls if p.outcome == "won_5050")
    lost = sum(1 for p in counted_pulls if p.outcome == "lost_5050")
    guaranteed_count = sum(1 for p in counted_pulls if p.outcome == "guaranteed")

    # Highest rarity
    rarities = [p.rarity for p in counted_pulls if p.rarity is not None]
    highest_rarity = max(rarities) if rarities else None

    # Pulls since last top
    pulls_since_last_top = 0
    for p in reversed(counted_pulls):
        if p.rarity == top_rarity:
            break
        pulls_since_last_top += 1

    # Category breakdown: Characters, Arcs, Gliders, Items, and Gifts
    all_group_records = [p for p in pulls_asc if p.pity_group_id == g_id]
    char_count = sum(1 for p in all_group_records if (p.item_type == "character" or p.endpoint == "char") and not p.is_free and p.kind == "draw")
    arc_count = sum(1 for p in all_group_records if (p.item_type in ("weapon", "arc") or p.endpoint == "weapon") and not p.is_free and p.kind == "draw")
    glider_count = sum(1 for p in all_group_records if (p.item_type == "glider" or p.endpoint == "glider") and not p.is_free and p.kind == "draw")
    item_count = sum(1 for p in all_group_records if (p.item_type == "item" or p.endpoint == "item") and not p.is_free and p.kind == "draw")
    gift_count = sum(
        1 for p in all_group_records
        if p.item_type == "gift"
        or p.kind in ("points_gift", "gift")
        or "gift" in (p.kind or "").lower()
        or p.is_free
    )

    return {
        "id": g_id,
        "group_id": g_id,
        "group_label": group_cfg.get("label", g_id),
        "total_pulls": total,
        "top_rarity_count": top_count,
        "second_rarity_count": second_count,
        "free_pull_count": free_count,
        "char_count": char_count,
        "arc_count": arc_count,
        "glider_count": glider_count,
        "item_count": item_count,
        "gift_count": gift_count,
        "current_pity": current_pity,
        "hard_pity": group_cfg.get("hard_pity", 80),
        "featured_guarantee": group_cfg.get("featured_guarantee"),
        "arms_offering": group_cfg.get("arms_offering"),
        "featured_chance": group_cfg.get("featured_chance"),
        "pulls_since_last_top": pulls_since_last_top,
        "avg_pulls_per_top": avg_per_top,
        "highest_rarity": highest_rarity,
        "last_top_rarity": last_top,
        "fifty_fifty_won": won,
        "fifty_fifty_lost": lost,
        "fifty_fifty_guaranteed": guaranteed_count,
        "guaranteed_next": (
            counted_pulls[-1].guarantee_state_before == "guaranteed"
            if counted_pulls else False
        ),
        "verified": group_cfg.get("verified", True),
    }
