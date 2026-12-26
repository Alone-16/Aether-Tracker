"""
scripts/extract_wiki_icons.py
Extract operator icons from endfield.wiki.gg and save to frontend/assets/avatars/endfield/
"""
import re
import os
import subprocess
from pathlib import Path

CONTENT_PATH = Path(r"C:\Users\Blink\.gemini\antigravity-ide\brain\ffd55fd6-dc87-4e6b-a742-4a3abdc67fed\.system_generated\steps\954\content.md")
OUT_DIR = Path(r"c:\Users\Blink\Documents\Aether Tracker\frontend\assets\avatars\endfield")

OUT_DIR.mkdir(parents=True, exist_ok=True)

with open(CONTENT_PATH, "r", encoding="utf-8") as f:
    text = f.read()

# Pattern for table rows
pattern = r'<td><a href="/wiki/[^"]*"[^>]*><img alt="([^"]*)" src="([^"]*)"[^>]*></a></td>\s*<td><a href="/wiki/[^"]*"[^>]*>([^<]+)</a></td>'
matches = re.findall(pattern, text)

print(f"Total matched operators: {len(matches)}")

downloaded = 0
for alt, src, name in matches:
    name = name.strip()
    # In src: /images/thumb/Akekuri_icon.png/45px-Akekuri_icon.png?51f850
    # Let's get the higher res 120px version:
    # replace /45px- with /120px-
    img_url_rel = re.sub(r'/\d+px-', '/120px-', src.split('?')[0])
    full_url = f"https://endfield.wiki.gg{img_url_rel}"
    
    out_file = OUT_DIR / f"{name}.png"
    print(f"Downloading {name} -> {out_file.name} from {full_url}")
    
    cmd = [
        "curl.exe", "-s",
        "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "-H", "Referer: https://endfield.wiki.gg/wiki/Operator/List",
        full_url,
        "-o", str(out_file)
    ]
    res = subprocess.run(cmd, capture_output=True)
    if out_file.exists() and out_file.stat().st_size > 1000:
        downloaded += 1
    else:
        # Fallback to the raw src URL if 120px is not found
        fallback_url = f"https://endfield.wiki.gg{src.split('?')[0]}"
        cmd[7] = fallback_url
        subprocess.run(cmd, capture_output=True)
        if out_file.exists() and out_file.stat().st_size > 1000:
            downloaded += 1
        else:
            print(f"  Warning: failed to download {name}")

print(f"\nSuccessfully downloaded {downloaded}/{len(matches)} operator icons to {OUT_DIR}")
