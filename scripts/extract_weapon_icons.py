"""
scripts/extract_weapon_icons.py
Parse weapon icons from endfield.wiki.gg/wiki/Weapon and save them to frontend/assets/avatars/endfield/
"""
import re
import html
import subprocess
from pathlib import Path

CONTENT_PATH = Path(r"C:\Users\Blink\.gemini\antigravity-ide\brain\ffd55fd6-dc87-4e6b-a742-4a3abdc67fed\.system_generated\steps\1041\content.md")
OUT_DIR = Path(r"c:\Users\Blink\Documents\Aether Tracker\frontend\assets\avatars\endfield")

OUT_DIR.mkdir(parents=True, exist_ok=True)

with open(CONTENT_PATH, "r", encoding="utf-8") as f:
    text = f.read()

# Match weapons from the Weapons navbox or tables
pattern = r'<a href="/wiki/[^"]*" title="([^"]+)"><img alt="[^"]*icon\.png" src="([^"]+)"'
matches = re.findall(pattern, text)

weapons = {}
for name, src in matches:
    name = html.unescape(name.strip())
    if name not in weapons:
        weapons[name] = src

print(f"Total unique weapons found: {len(weapons)}")

def sanitize_filename(name: str) -> str:
    # Replace Windows-invalid characters with '_'
    return re.sub(r'[:\/\\?*|"<>]+', '_', name)

downloaded = 0
for name, src in sorted(weapons.items()):
    clean_src = src.split('?')[0]
    img_url_120 = re.sub(r'/\d+px-', '/120px-', clean_src)
    full_url_120 = f"https://endfield.wiki.gg{img_url_120}"
    
    safe_name = sanitize_filename(name)
    out_file = OUT_DIR / f"{safe_name}.png"
    print(f"Downloading {name} -> {out_file.name}")
    
    cmd = [
        "curl.exe", "-s",
        "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "-H", "Referer: https://endfield.wiki.gg/wiki/Weapon",
        full_url_120,
        "-o", str(out_file)
    ]
    subprocess.run(cmd, capture_output=True)
    
    valid = False
    if out_file.exists() and out_file.stat().st_size > 1000:
        with open(out_file, "rb") as bf:
            if bf.read(8) == b"\x89PNG\r\n\x1a\n":
                valid = True

    if not valid:
        orig_url = f"https://endfield.wiki.gg{clean_src}"
        cmd[7] = orig_url
        subprocess.run(cmd, capture_output=True)
        if out_file.exists() and out_file.stat().st_size > 500:
            with open(out_file, "rb") as bf:
                if bf.read(8) == b"\x89PNG\r\n\x1a\n":
                    valid = True

    if valid:
        downloaded += 1
        print(f"  OK ({out_file.stat().st_size} bytes)")
    else:
        print(f"  FAILED for {name}")

print(f"\nFinished: {downloaded}/{len(weapons)} weapon icons saved to {OUT_DIR}")
