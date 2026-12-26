#!/usr/bin/env python3
"""
Endfield (Arknights: Endfield) gacha / headhunting pull-history exporter.

Pulls your full history from Gryphline's webview record API
(ef-webview.gryphline.com/api/record/...) and saves everything to JSON.

------------------------------------------------------------------
IMPORTANT - read before running
------------------------------------------------------------------
1. The `token` in your link is short-lived. If the script reports auth /
   expired errors, go back in-game, open the pull-history page again,
   and copy a fresh link.

2. Pagination uses a `seq_id` cursor and the real character pool_type
   values (Rerun / Standard / Special / Beginner) - both confirmed from
   actual in-app network traffic, not guesses. The weapon ("Arsenal
   Issue") endpoint has been confirmed too: it does NOT filter by
   pool_type at all (it returns your complete weapon history regardless
   of what's passed), so this script just fetches it once.

4. Endfield's own history viewer states pull records are only kept for
   90 days (and weapon/"Arsenal Issue" records only from July 16, 2026
   onward) - so "complete" here means complete as far back as the game
   itself still exposes, not necessarily your entire lifetime history.

3. Nothing here bypasses any login/paywall - it just automates calls
   to the same URL your browser would call, using the link you got
   from your own account's pull-history page.

USAGE
-----
    pip install requests
    python endfield_gacha_export.py

Then paste your link(s) when prompted (one per line, blank line to
finish). Pasting more than one link is useful if the in-game page
gives you a different link per banner tab (character / weapon / etc.)
- the script will still try to also probe other pool_types on top of
whatever you give it.

OUTPUT
------
  endfield_export/raw_<pool_type>.json   - raw merged pages per pool
  endfield_export/full_history.json      - everything merged together
  endfield_export/summary.json           - quick counts per pool/rarity
"""

import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("This script needs the 'requests' package: pip install requests")

OUT_DIR = Path("endfield_export")
BASE_HOST = "https://ef-webview.gryphline.com"
CHAR_PATH = "/api/record/char"
WEAPON_PATH = "/api/record/weapon"

# Confirmed real pool_type values for the character endpoint (verified from
# actual in-app network traffic, not a guess).
CHAR_POOL_TYPES = [
    "E_CharacterGachaPoolType_Rerun",
    "E_CharacterGachaPoolType_Standard",
    "E_CharacterGachaPoolType_Special",
    "E_CharacterGachaPoolType_Beginner",
]

# The weapon ("Arsenal Issue") endpoint has been confirmed to ignore
# pool_type entirely - it just returns the full weapon history regardless
# of what's passed, so we only need to call it once with no pool_type.

REQUEST_DELAY = 0.4  # seconds between requests, be polite to the API


def parse_link(link: str):
    """Pull query params + path out of whatever URL the user pasted."""
    parsed = urllib.parse.urlparse(link.strip())
    params = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
    path = parsed.path or CHAR_PATH
    return path, params


def fetch_page(session, path, params):
    url = f"{BASE_HOST}{path}"
    try:
        resp = session.get(url, params=params, timeout=20)
    except requests.RequestException as e:
        return None, f"network error: {e}"
    try:
        data = resp.json()
    except ValueError:
        return None, f"non-JSON response (status {resp.status_code}): {resp.text[:200]}"
    return data, None


def find_list_and_more(data):
    """
    Best-effort: locate the list of pull records inside an unknown
    response shape, and figure out if there's likely more data.
    Returns (list_of_records_or_None, container_dict_holding_the_list).
    """
    if not isinstance(data, dict):
        return None, None
    candidates = []

    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                # A list is a candidate record-container if it holds
                # dicts, OR if it's empty - an empty list (e.g. a pool
                # type you simply have zero pulls in) is a valid,
                # recognizable result and shouldn't be treated as "no
                # record list found in this response shape".
                if isinstance(v, list) and (not v or isinstance(v[0], dict)):
                    candidates.append((obj, k, v))
                elif isinstance(v, dict):
                    walk(v)

    walk(data)
    if not candidates:
        return None, None
    # Prefer the longest list found - usually the actual record list.
    container, key, lst = max(candidates, key=lambda c: len(c[2]))
    return lst, (container, key)


# Candidate query-param names for "give me records older than this
# cursor value". `seq_id` is confirmed correct (seen in real in-app
# requests) and listed first; the rest are fallback guesses in case a
# different endpoint (e.g. weapons) uses something else.
CURSOR_PARAM_CANDIDATES = [
    "seq_id", "seqId", "id", "cursor",
    "min_seq_id", "last_seq_id", "next_id", "before_id", "end_id",
]


def _record_key(rec):
    """Best-effort unique key for a pull record."""
    return rec.get("seqId") or rec.get("id") or rec.get("gacha_id") or json.dumps(rec, sort_keys=True)


def _seq_ids(records):
    out = []
    for r in records:
        v = r.get("seqId")
        if v is not None and str(v).lstrip("-").isdigit():
            out.append(int(v))
    return out


def fetch_all_for_pool(session, path, base_params, pool_type, label):
    """Fetch every page for one pool_type using seqId-based cursor pagination
    (falling back to plain page/size paging if the response has no seqId).

    Returns (records, exhausted) where exhausted=True means pagination ended
    because the server legitimately had no more data to give (could be the
    real start of your history, or the API's own retention window - e.g.
    Endfield's own UI states pull records are only kept for 90 days), and
    exhausted=False means it got stuck on page 1 because no cursor
    parameter name we tried worked.
    """
    params = dict(base_params)
    if pool_type is not None:
        params["pool_type"] = pool_type

    all_records = []
    seen_ids = set()

    # --- first page: exactly the params the user's link had ---
    data, err = fetch_page(session, path, params)
    if err:
        print(f"  [{label}] request failed: {err}")
        return [], True
    code = data.get("code") if isinstance(data, dict) else None
    if code not in (0, None, 200):
        print(f"  [{label}] server returned code={code}, msg={data.get('msg') or data.get('message')}")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        safe_label = label.replace("/", "_")
        (OUT_DIR / f"raw_error_{safe_label}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2)
        )
        return [], True

    records, _ = find_list_and_more(data)
    if records is None:
        print(f"  [{label}] no record list found in response; dumping raw response for inspection.")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / f"raw_unrecognized_{pool_type}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2)
        )
        return [], True
    if not records:
        return [], True

    first_batch_size = len(records)
    for rec in records:
        k = _record_key(rec)
        if k not in seen_ids:
            seen_ids.add(k)
            all_records.append(rec)
    print(f"  [{label}] page 1: {len(all_records)} records")

    has_seq = bool(_seq_ids(records))
    exhausted = True

    if has_seq:
        # --- cursor-based pagination using seqId ---
        working_cand = None
        while True:
            seq_ids = _seq_ids(all_records)
            if not seq_ids:
                break
            min_seq = min(seq_ids)
            if min_seq <= 0:
                break  # reached the very first pull ever made

            candidates = [working_cand] + [c for c in CURSOR_PARAM_CANDIDATES if c != working_cand] \
                if working_cand else CURSOR_PARAM_CANDIDATES
            progressed = False

            for cand in candidates:
                if cand is None:
                    continue
                trial_params = dict(params)
                trial_params[cand] = min_seq
                data, err = fetch_page(session, path, trial_params)
                if err:
                    continue
                code = data.get("code") if isinstance(data, dict) else None
                if code not in (0, None, 200):
                    continue
                recs, _ = find_list_and_more(data)
                if not recs:
                    continue
                new_seqs = _seq_ids(recs)
                if new_seqs and max(new_seqs) < min_seq:
                    new_count = 0
                    for r in recs:
                        k = _record_key(r)
                        if k in seen_ids:
                            continue
                        seen_ids.add(k)
                        all_records.append(r)
                        new_count += 1
                    if new_count:
                        print(f"  [{label}] cursor '{cand}'={min_seq}: +{new_count} older records "
                              f"(total {len(all_records)})")
                        working_cand = cand
                        progressed = True
                        break

            if not progressed:
                if working_cand is None:
                    print(f"  [{label}] couldn't find a working cursor parameter — "
                          f"stopping here with {len(all_records)} record(s) from page 1 only. "
                          f"See the note at the end of the run for how to fix this.")
                    exhausted = False
                else:
                    print(f"  [{label}] no more older records — history looks complete "
                          f"({len(all_records)} total, subject to the API's own retention window).")
                break

            time.sleep(REQUEST_DELAY)
            if len(all_records) > 20000:
                print(f"  [{label}] stopping after 20000 records as a safety limit.")
                break
    else:
        # --- fallback: plain page/size paging, size fixed from page 1 ---
        page = 2
        size = first_batch_size
        while True:
            page_params = dict(params)
            page_params["page"] = page
            page_params["size"] = size
            data, err = fetch_page(session, path, page_params)
            if err:
                break
            code = data.get("code") if isinstance(data, dict) else None
            if code not in (0, None, 200):
                break
            recs, _ = find_list_and_more(data)
            if not recs:
                break
            new_count = 0
            for r in recs:
                k = _record_key(r)
                if k in seen_ids:
                    continue
                seen_ids.add(k)
                all_records.append(r)
                new_count += 1
            print(f"  [{label}] page {page}: +{new_count} records (total {len(all_records)})")
            if new_count == 0 or len(recs) < size:
                break
            page += 1
            time.sleep(REQUEST_DELAY)
            if page > 500:
                break

    return all_records, exhausted


def main():
    print("Paste your Endfield pull-history link(s). Blank line to finish.\n")
    links = []
    while True:
        try:
            line = input("> ").strip()
        except EOFError:
            break
        if not line:
            break
        links.append(line)

    if not links:
        print("No link provided, exiting.")
        return

    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0"})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_data = {}
    summary = {}

    exhausted_flags = {}  # (kind, pool_type) -> exhausted bool, for the summary note at the end
    weapon_tokens = []  # base_params (without pool_type) collected for the single weapon fetch below

    for link in links:
        path, params = parse_link(link)
        if "token" not in params:
            print(f"Skipping link with no token: {link[:60]}...")
            continue

        # Base params for the weapon fetch should never carry a
        # link-specific pool_type OR pool_id (that pool_id would
        # incorrectly restrict the weapon endpoint to one sub-banner,
        # e.g. just "Cosmic Voice Issue" instead of everything).
        weapon_base_params = {k: v for k, v in params.items()
                               if k not in ("pool_type", "pool_id")}
        weapon_tokens.append(weapon_base_params)

        # NOTE: this used to skip the char-pool probe entirely unless the
        # pasted link's own path was exactly /api/record/char, on the
        # theory that a weapon link "shouldn't" be reused for char. But
        # the weapon fetch below already proves the token isn't tied to
        # a specific path - it happily accepts a token pulled from *any*
        # link. Gating the char probe on path meant: paste only a
        # weapon/Arsenal-Issue link (the common case, since that's often
        # the only link the pull-history page hands you at a time) and
        # the script silently fetches zero character data - no error,
        # no dump file, nothing - which is exactly what was happening.
        # So: always probe the char endpoint with this link's token, and
        # always hit CHAR_PATH explicitly for the request regardless of
        # what path the pasted link itself had.
        if path != CHAR_PATH:
            print(f"\nLink's own path was {path!r}, not the char endpoint - "
                  f"still probing char pool_types with its token against {CHAR_PATH}.")

        # Strip pool_id too, not just pool_type - same reasoning as
        # weapon_base_params above. A weapon link's pool_id (e.g.
        # "weaponbox_constant_2") scopes the query to one specific
        # weapon sub-banner; carried over into a char request it just
        # filters every char pool_type down to zero results, which is
        # exactly what was happening (code=0, list=[], hasMore=false
        # on all four - a valid, empty response, not an unrecognized
        # shape like the "no record list found" message assumed).
        base_params = {k: v for k, v in params.items()
                        if k not in ("pool_type", "pool_id")}

        # A link's own pool_type only means something if that link
        # actually came from the char endpoint (e.g. "normal" from a
        # weapon link is not a valid char pool_type) - only seed it as
        # a candidate in that case; the hardcoded list is tried either way.
        given_pool = params.get("pool_type") if path == CHAR_PATH else None
        pool_types_to_try = list(dict.fromkeys(
            ([given_pool] if given_pool else []) + CHAR_POOL_TYPES
        ))

        for pool_type in pool_types_to_try:
            key = ("char", pool_type)
            if key in all_data:
                continue
            label = f"char/{pool_type}"
            print(f"\nFetching pool: {label}")
            records, exhausted = fetch_all_for_pool(session, CHAR_PATH, base_params, pool_type, label)
            exhausted_flags[key] = exhausted
            if records:
                all_data[key] = records
                rarity_key = None
                for k in records[0].keys():
                    if "rar" in k.lower() or "star" in k.lower() or "grade" in k.lower():
                        rarity_key = k
                        break
                breakdown = {}
                if rarity_key:
                    for r in records:
                        breakdown[str(r.get(rarity_key))] = breakdown.get(str(r.get(rarity_key)), 0) + 1
                summary[f"char/{pool_type}"] = {"count": len(records), "breakdown": breakdown}
                (OUT_DIR / f"raw_char_{pool_type}.json").write_text(
                    json.dumps(records, ensure_ascii=False, indent=2)
                )
            time.sleep(REQUEST_DELAY)

    # --- weapon ("Arsenal Issue") endpoint: confirmed to ignore pool_type,
    # so a single fetch (using the first token we have) gets everything ---
    if weapon_tokens:
        print("\nFetching weapon (Arsenal Issue) history...")
        label = "weapon/all"
        records, exhausted = fetch_all_for_pool(session, WEAPON_PATH, weapon_tokens[0], None, label)
        exhausted_flags[("weapon", "all")] = exhausted
        if records:
            all_data[("weapon", "all")] = records
            rarity_key = None
            for k in records[0].keys():
                if "rar" in k.lower() or "star" in k.lower() or "grade" in k.lower():
                    rarity_key = k
                    break
            breakdown = {}
            if rarity_key:
                for r in records:
                    breakdown[str(r.get(rarity_key))] = breakdown.get(str(r.get(rarity_key)), 0) + 1
            summary["weapon/all"] = {"count": len(records), "breakdown": breakdown}
            (OUT_DIR / "raw_weapon_all.json").write_text(
                json.dumps(records, ensure_ascii=False, indent=2)
            )
        else:
            print("  No weapon data came back. Either you have no weapon pulls yet, or the endpoint/\n"
                  "  params have changed - share a fresh link/history export and I'll adjust.")

    full_history_out = {f"{kind}/{pool_type}": recs for (kind, pool_type), recs in all_data.items()}
    (OUT_DIR / "full_history.json").write_text(
        json.dumps(full_history_out, ensure_ascii=False, indent=2)
    )
    (OUT_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2)
    )

    print("\nDone.")
    print(f"Full merged JSON: {OUT_DIR / 'full_history.json'}")
    print(f"Per-pool raw dumps and summary.json are also in {OUT_DIR}/")
    if not all_data:
        print("\nNothing was fetched successfully - check raw_unrecognized_*.json "
              "files in the output folder (if any) and share one with me so I "
              "can fix the pagination/pool_type logic to match the real API shape.")
    else:
        stuck_any = False
        for (kind, pool_type), recs in all_data.items():
            if not exhausted_flags.get((kind, pool_type), True):
                stuck_any = True
                seqs = _seq_ids(recs)
                floor = min(seqs) if seqs else "?"
                print(f"\nNote: '{kind}/{pool_type}' got stuck at seqId {floor} - none of the guessed "
                      f"cursor parameter names worked past page 1. If you want the rest: open your "
                      f"pull-history page in a desktop browser, open DevTools -> Network, click "
                      f"'load more' / scroll to the next page, and find the exact request URL it "
                      f"sends - the extra query parameter it adds (compared to the first request) is "
                      f"the real cursor name. Share that with me and I'll wire it in directly.")
        if not stuck_any:
            print("\nAll pools reached a genuine end of data (either your very first pull, or the "
                  "edge of what Endfield's own history viewer still exposes - it only keeps pull "
                  "records for 90 days, and weapon/Arsenal Issue records only from July 16, 2026 "
                  "onward). Nothing more is retrievable through this API beyond what's saved here.")

    try:
        input("\nPress Enter to close...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
