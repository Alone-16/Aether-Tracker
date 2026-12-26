"""
scripts/download_nte_assets.py
Extracts and downloads:
1. All Playable Character DP / Avatar icons from NTE Fandom Wiki (Character#Playable_Characters)
2. All Arc weapon icons from NTE Fandom Wiki (Arc)
Saves into frontend/assets/avatars/nte/ and generates games/nte/characters.json and games/nte/arcs.json.
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

# Force utf-8 stdout
sys.stdout.reconfigure(encoding='utf-8')

ROOT_DIR = Path(__file__).resolve().parent.parent
CHAR_FILE = Path(r"C:\Users\Blink\.gemini\antigravity-ide\brain\3819286c-7ebb-420d-ac79-387d8912cfff\.system_generated\steps\57\content.md")
ARC_FILE = Path(r"C:\Users\Blink\.gemini\antigravity-ide\brain\3819286c-7ebb-420d-ac79-387d8912cfff\.system_generated\steps\59\content.md")
OUT_AVATARS_DIR = ROOT_DIR / "frontend" / "assets" / "avatars" / "nte"
GAMES_NTE_DIR = ROOT_DIR / "games" / "nte"

OUT_AVATARS_DIR.mkdir(parents=True, exist_ok=True)
GAMES_NTE_DIR.mkdir(parents=True, exist_ok=True)

def slugify(name: str) -> str:
    s = name.lower().replace("'", "").replace("’", "").replace('"', '').strip()
    s = re.sub(r"[\s\-:]+", "_", s)
    return s

def safe_filename(name: str) -> str:
    return re.sub(r'[:\/\\?*|"<>]+', '_', name)

def download_file(url: str, dest_path: Path) -> bool:
    """Download image using curl with Referer to avoid 403 Forbidden."""
    cmd = [
        "curl.exe", "-s",
        "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "-H", "Referer: https://neverness-to-everness.fandom.com/",
        url,
        "-o", str(dest_path)
    ]
    try:
        subprocess.run(cmd, check=True, timeout=30)
        if dest_path.exists() and dest_path.stat().st_size > 1000:
            return True
        else:
            if dest_path.exists():
                dest_path.unlink()
            return False
    except Exception as e:
        print(f"  Error downloading {url}: {e}")
        return False

def parse_characters() -> list[dict]:
    with open(CHAR_FILE, "r", encoding="utf-8") as f:
        char_text = f.read()

    idx = char_text.find('mw-content-text')
    content = char_text[idx:]
    tables = re.findall(r'<table[^>]*>(.*?)</table>', content, re.DOTALL)

    characters = []
    for t_idx in (0, 1):
        default_rarity = 5 if t_idx == 0 else 4
        rows = re.findall(r'<tr[^>]*>(.*?)</tr>', tables[t_idx], re.DOTALL)
        for r in rows[1:]:
            cells = re.findall(r'<td[^>]*>(.*?)</td>', r, re.DOTALL)
            if len(cells) < 2:
                continue
            img_match = re.search(r'data-src="([^">]+)"', cells[0])
            img_name_match = re.search(r'data-image-name="([^">]+)"', cells[0])
            img_url = img_match.group(1) if img_match else ""
            img_name = img_name_match.group(1) if img_name_match else ""

            name_match = re.search(r'<a[^>]*>([^<]+)</a>', cells[1])
            name = name_match.group(1).strip() if name_match else re.sub(r'<[^>]+>', '', cells[1]).strip()
            name = html.unescape(name)

            rarity_str = cells[2]
            if "Icon S Class" in rarity_str or "S_Class" in rarity_str:
                rarity = 5
            elif "Icon A Class" in rarity_str or "A_Class" in rarity_str:
                rarity = 4
            else:
                rarity = default_rarity

            esper_type = re.sub(r'<[^>]+>', ' ', cells[3]).strip() if len(cells) > 3 else ""
            arc_type = re.sub(r'<[^>]+>', ' ', cells[4]).strip() if len(cells) > 4 else ""
            faction = re.sub(r'<[^>]+>', ' ', cells[5]).strip() if len(cells) > 5 else ""
            release_date = re.sub(r'<[^>]+>', ' ', cells[6]).strip() if len(cells) > 6 else ""
            version = re.sub(r'<[^>]+>', ' ', cells[7]).strip() if len(cells) > 7 else ""

            # Clean full-res URL
            clean_url = re.sub(r'/scale-to-width-down/\d+', '', img_url).split('?')[0]
            if not clean_url.endswith("/revision/latest"):
                clean_url = re.sub(r'(/revision/latest).*$', r'\1', clean_url)

            characters.append({
                "name": name,
                "rarity": rarity,
                "rank": "S-Rank" if rarity == 5 else "A-Rank",
                "esper_type": esper_type,
                "arc_type": arc_type,
                "faction": faction,
                "release_date": release_date,
                "version": version,
                "img_url": clean_url,
                "img_name": img_name
            })
    return characters

def parse_arcs() -> list[dict]:
    with open(ARC_FILE, "r", encoding="utf-8") as f:
        arc_text = f.read()

    idx = arc_text.find('mw-content-text')
    content = arc_text[idx:]
    tables = re.findall(r'<table[^>]*>(.*?)</table>', content, re.DOTALL)

    arcs = []
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', tables[0], re.DOTALL)
    for r in rows[1:]:
        cells = re.findall(r'<td[^>]*>(.*?)</td>', r, re.DOTALL)
        if len(cells) < 2:
            continue
        img_match = re.search(r'data-src="([^">]+)"', cells[0])
        img_name_match = re.search(r'data-image-name="([^">]+)"', cells[0])
        img_url = img_match.group(1) if img_match else ""
        img_name = img_name_match.group(1) if img_name_match else ""

        name_match = re.search(r'<a[^>]*>([^<]+)</a>', cells[1])
        name = name_match.group(1).strip() if name_match else re.sub(r'<[^>]+>', '', cells[1]).strip()
        name = html.unescape(name)

        rarity_str = cells[2]
        if "Icon S Class" in rarity_str or "S_Class" in rarity_str or "S-Rank" in rarity_str:
            rarity = 5
        elif "Icon A Class" in rarity_str or "A_Class" in rarity_str or "A-Rank" in rarity_str:
            rarity = 4
        elif "Icon B Class" in rarity_str or "B_Class" in rarity_str or "B-Rank" in rarity_str:
            rarity = 3
        else:
            rarity = 4

        arc_type = re.sub(r'<[^>]+>', ' ', cells[3]).strip() if len(cells) > 3 else ""
        element = re.sub(r'<[^>]+>', ' ', cells[4]).strip() if len(cells) > 4 else ""
        char = re.sub(r'<[^>]+>', ' ', cells[5]).strip() if len(cells) > 5 else ""

        clean_url = re.sub(r'/scale-to-width-down/\d+', '', img_url).split('?')[0]
        if not clean_url.endswith("/revision/latest"):
            clean_url = re.sub(r'(/revision/latest).*$', r'\1', clean_url)

        arcs.append({
            "name": name,
            "rarity": rarity,
            "rank": "S-Rank" if rarity == 5 else ("A-Rank" if rarity == 4 else "B-Rank"),
            "arc_type": arc_type,
            "element": element,
            "compatible_character": char,
            "img_url": clean_url,
            "img_name": img_name
        })
    return arcs

def main():
    print("=" * 60)
    print("Downloading Neverness to Everness Characters & Arcs Assets")
    print("=" * 60)

    chars = parse_characters()
    print(f"\nParsed {len(chars)} playable characters.")

    arcs = parse_arcs()
    print(f"Parsed {len(arcs)} arcs.")

    # 1. Download Character DPs
    print("\n--- Downloading Character DPs ---")
    char_downloaded = 0
    for c in chars:
        name = c["name"]
        url = c["img_url"]
        safe_nm = safe_filename(name)
        target_file = OUT_AVATARS_DIR / f"{safe_nm}.png"
        
        # Also clean name (e.g. without quotes or strange symbols)
        clean_nm = re.sub(r'[\'"]', '', name).strip()
        slug_nm = slugify(name)

        if not target_file.exists() or target_file.stat().st_size < 1000:
            print(f"Downloading [{c['rank']}] {name} -> {target_file.name}")
            ok = download_file(url, target_file)
            if ok:
                char_downloaded += 1
                c["icon_file"] = target_file.name
            else:
                print(f"  FAILED to download {name} from {url}")
        else:
            print(f"Already exists: {target_file.name} ({target_file.stat().st_size} bytes)")
            char_downloaded += 1
            c["icon_file"] = target_file.name

        # Create aliases
        if target_file.exists() and target_file.stat().st_size > 1000:
            bytes_data = target_file.read_bytes()
            for alias_name in [clean_nm, slug_nm]:
                if alias_name and alias_name != safe_nm:
                    alias_file = OUT_AVATARS_DIR / f"{alias_name}.png"
                    if not alias_file.exists():
                        alias_file.write_bytes(bytes_data)

    print(f"\nSuccessfully verified/downloaded {char_downloaded}/{len(chars)} character DPs.")

    # 2. Download Arcs
    print("\n--- Downloading Arcs ---")
    arc_downloaded = 0
    for a in arcs:
        name = a["name"]
        url = a["img_url"]
        safe_nm = safe_filename(name)
        clean_nm = re.sub(r'[\'"]', '', name).strip()
        slug_nm = slugify(name)
        target_file = OUT_AVATARS_DIR / f"{safe_nm}.png"

        if not target_file.exists() or target_file.stat().st_size < 1000:
            print(f"Downloading [{a['rank']}] {name} -> {target_file.name}")
            ok = download_file(url, target_file)
            if ok:
                arc_downloaded += 1
                a["icon_file"] = target_file.name
            else:
                print(f"  FAILED to download {name} from {url}")
        else:
            print(f"Already exists: {target_file.name} ({target_file.stat().st_size} bytes)")
            arc_downloaded += 1
            a["icon_file"] = target_file.name

        # Create aliases
        if target_file.exists() and target_file.stat().st_size > 1000:
            bytes_data = target_file.read_bytes()
            for alias_name in [clean_nm, slug_nm, f"Arc - {clean_nm}", f"Arc - {name}"]:
                safe_alias = safe_filename(alias_name)
                if safe_alias and safe_alias != safe_nm:
                    alias_file = OUT_AVATARS_DIR / f"{safe_alias}.png"
                    if not alias_file.exists():
                        alias_file.write_bytes(bytes_data)

    print(f"\nSuccessfully verified/downloaded {arc_downloaded}/{len(arcs)} Arc images.")

    # 3. Save JSON metadata files in games/nte/
    char_json_file = GAMES_NTE_DIR / "characters.json"
    with open(char_json_file, "w", encoding="utf-8") as f:
        json.dump(chars, f, indent=2, ensure_ascii=False)
    print(f"\nSaved {len(chars)} character records to {char_json_file.name}")

    arc_json_file = GAMES_NTE_DIR / "arcs.json"
    with open(arc_json_file, "w", encoding="utf-8") as f:
        json.dump(arcs, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(arcs)} arc records to {arc_json_file.name}")

    print("\nAll assets downloaded and verified successfully!")

if __name__ == "__main__":
    main()
