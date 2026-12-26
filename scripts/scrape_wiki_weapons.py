"""
scripts/scrape_wiki_weapons.py
Scrapes weapon icons from Wuthering Waves Fandom Wiki using the MediaWiki API:
- Sword
- Broadblade
- Pistols
- Gauntlets
- Rectifier

Saves images to frontend/assets/avatars/wuwa/ with normalized slugs.
"""
import json
import re
import subprocess
import urllib.request
from pathlib import Path

DEST_DIR = Path(__file__).parent.parent / "frontend" / "assets" / "avatars" / "wuwa"
DEST_DIR.mkdir(parents=True, exist_ok=True)

PAGES = [
    "Sword",
    "Broadblade",
    "Pistols",
    "Gauntlets",
    "Rectifier",
]

def slugify(name: str) -> str:
    s = name.lower().replace("'", "").replace("’", "").strip()
    s = re.sub(r"[\s\-:]+", "_", s)
    return s

def fetch_page_html(page: str) -> str:
    api_url = f"https://wutheringwaves.fandom.com/api.php?action=parse&page={page}&format=json"
    cmd = ["curl.exe", "-s", "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", api_url]
    out = subprocess.check_output(cmd, timeout=30)
    data = json.loads(out)
    return data["parse"]["text"]["*"]

def extract_weapons(html: str) -> list[tuple[str, str]]:
    """Extract (weapon_name, image_url) from the parsed MediaWiki HTML."""
    results = []
    
    # In Fandom wiki tables:
    # <tr>
    #   <td><span class="mw-default-size" ...><a href="/wiki/Emerald_of_Genesis" ...><img alt="Emerald of Genesis" src="..." or data-src="..."></a></span></td>
    #   <td><a href="/wiki/Emerald_of_Genesis" title="Emerald of Genesis">Emerald of Genesis</a></td>
    
    # Let's search for table rows
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.DOTALL)
    for row in rows:
        # Look for image tag
        img_match = re.search(r'<img[^>]+(?:src|data-src)="([^">]+)"[^>]*alt="([^">]+)"', row)
        if not img_match:
            img_match = re.search(r'<img[^>]+alt="([^">]+)"[^>]+(?:src|data-src)="([^">]+)"', row)
            if img_match:
                alt, src = img_match.group(1), img_match.group(2)
            else:
                continue
        else:
            src, alt = img_match.group(1), img_match.group(2)

        # Look for title link in the row
        title_match = re.search(r'<a[^>]+href="/wiki/([^"#?]+)"[^>]*title="([^">]+)"', row)
        name = title_match.group(2) if title_match else alt
        name = name.replace(" Icon", "").replace(" weapon", "").strip()
        
        # Filter out UI icons or site icons
        if any(ign in name.lower() for ign in ["rarity", "star", "metallic", "core", "sword", "broadblade", "pistols", "gauntlets", "rectifier", "item"]):
            if name.lower() in ["sword", "broadblade", "pistols", "gauntlets", "rectifier"]:
                continue
            
        # Clean image URL: strip revision scale if present to get high-res original
        # e.g., https://static.wikia.nocookie.net/.../revision/latest/scale-to-width-down/... -> .../revision/latest
        clean_url = re.sub(r'(/revision/latest).*$', r'\1', src)
        if "static.wikia.nocookie.net" in clean_url:
            results.append((name, clean_url))

    return results

def download_image(url: str, dest_path: Path):
    cmd = ["curl.exe", "-s", "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "-o", str(dest_path), url]
    subprocess.check_call(cmd, timeout=30)

if __name__ == "__main__":
    print(f"Destination directory: {DEST_DIR}")
    all_weapons = {}
    
    for page in PAGES:
        print(f"\nFetching {page}...")
        try:
            html = fetch_page_html(page)
            weapons = extract_weapons(html)
            print(f"Found {len(weapons)} weapon entries in {page}")
            for name, img_url in weapons:
                slug = slugify(name)
                # Keep first or best match
                if slug not in all_weapons:
                    all_weapons[slug] = (name, img_url)
                    print(f"  + {name} -> {slug}.png ({img_url[:65]}...)")
        except Exception as e:
            print(f"Error on {page}: {e}")

    print(f"\nTotal unique weapons found: {len(all_weapons)}")
    
    # Download missing ones
    downloaded = 0
    for slug, (name, img_url) in all_weapons.items():
        target_file = DEST_DIR / f"{slug}.png"
        alt_target = DEST_DIR / f"{slug.replace('_', '')}.png"
        
        # If neither exists or existing file is 0 bytes, download
        if not target_file.exists() or target_file.stat().st_size == 0:
            print(f"Downloading: {name} -> {target_file.name}")
            try:
                download_image(img_url, target_file)
                if target_file.exists() and target_file.stat().st_size > 0:
                    downloaded += 1
                    # Also create alias without underscores if needed
                    if not alt_target.exists():
                        alt_target.write_bytes(target_file.read_bytes())
            except Exception as ex:
                print(f"  Failed to download {name}: {ex}")
        else:
            # Ensure alias exists
            if not alt_target.exists() and target_file.exists():
                alt_target.write_bytes(target_file.read_bytes())

    print(f"\nDone! Downloaded {downloaded} new weapon images.")
