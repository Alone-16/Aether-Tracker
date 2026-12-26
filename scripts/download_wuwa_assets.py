"""
scripts/download_wuwa_assets.py
Downloads Wuthering Waves character portraits and weapon icons from open game assets repository
into frontend/assets/avatars/wuwa/.
Normalizes names to lowercase slug format (e.g., 'blooming_jadehaven.png', 'chisa.png').
"""
import concurrent.futures
import os
import re
import urllib.request
from pathlib import Path

DEST_DIR = Path("frontend/assets/avatars/wuwa")
DEST_DIR.mkdir(parents=True, exist_ok=True)

BASE_CHAR_URL = "https://raw.githubusercontent.com/ryanbenson/wuthering-waves-assets/master/images"
BASE_WPN_URL = "https://raw.githubusercontent.com/ryanbenson/wuthering-waves-assets/master/images/weapons"

HEADERS = {"User-Agent": "Mozilla/5.0"}

CHARACTERS = [
    "Aalto", "Baizhi", "Calcharo", "Camellya", "Changli", "Chisa", "Chixia",
    "Danjin", "Denia", "Encore", "Hiyuki", "Hsin", "Jianxin", "Jinhsi", "Jiyan",
    "Lingyang", "Lucilla", "Lucy", "Lumi", "Mornye", "Mortefi", "Phoebe",
    "Qingxiao", "Roccia", "Rover-Havoc", "Rover-Spectro", "Sanhua", "Shorekeeper",
    "Suisui", "Taoqi", "Verina", "XiangliYao", "Yangyang", "YangyangXuanling",
    "Yinlin", "Youhu", "Yuanwu", "Zani", "Zhezhi", "Brant", "Cantarella", "Carlotta"
]

WEAPONS = [
    "AbyssSurges", "AgesOfHarvest", "BlazingBrilliance", "BloomingJadehaven",
    "CosmicRipples", "EmeraldOfGenesis", "FreezeFrame", "Frostburn", "LustrousRazor",
    "RedSpring", "StaticMist", "StellarSymphony", "Stringmaster", "VerdantSummit",
    "SkullThresher", "SpectralTrigger", "LaserShearer",
    "BroadbladeOfNight", "SwordOfNight", "RectifierOfNight", "GauntletsOfNight", "PistolsOfNight",
    "BroadbladeOfVoyager", "SwordOfVoyager", "RectifierOfVoyager", "GauntletsOfVoyager", "PistolsOfVoyager",
    "Marcato", "DauntlessEvernight", "HeliosCleaver", "LunarCutter", "Novaburst",
    "CommandoConway", "Autumntrace", "JinzhouKeeper", "Cadenza", "Discord", "AmityAccord", "Augment"
]


def normalize_slug(name: str) -> str:
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s)
    s = s.replace("-", "_").replace(":", "_").replace(" ", "_")
    return re.sub(r"_+", "_", s).lower().strip("_")


def download_one(name: str, is_weapon: bool) -> tuple[str, bool]:
    slug = normalize_slug(name)
    target_path = DEST_DIR / f"{slug}.png"
    if target_path.is_file() and target_path.stat().st_size > 500:
        return (slug, True)

    url = f"{BASE_WPN_URL}/{name}.png" if is_weapon else f"{BASE_CHAR_URL}/{name}.png"
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            content = resp.read()
            if len(content) > 500:
                with open(target_path, "wb") as f:
                    f.write(content)
                # Also save the original name as an alias
                alias_path = DEST_DIR / f"{name.lower().replace(' ', '_').replace(':', '')}.png"
                if not alias_path.exists():
                    with open(alias_path, "wb") as f:
                        f.write(content)
                return (slug, True)
    except Exception as e:
        pass
    return (slug, False)


def main():
    tasks = [(c, False) for c in CHARACTERS] + [(w, True) for w in WEAPONS]
    success_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(download_one, name, is_wpn): name for name, is_wpn in tasks}
        for fut in concurrent.futures.as_completed(futures):
            slug, ok = fut.result()
            if ok:
                success_count += 1

    print(f"Downloaded {success_count} / {len(tasks)} assets to {DEST_DIR}")


if __name__ == "__main__":
    main()
