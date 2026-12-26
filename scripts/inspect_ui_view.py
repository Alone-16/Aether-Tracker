import re

with open(r"C:\Users\Blink\.gemini\antigravity-ide\brain\ffd55fd6-dc87-4e6b-a742-4a3abdc67fed\scratch\ui-view.js", encoding="utf-8") as f:
    js = f.read()

urls = re.findall(r"https?://[^\s\"\'<>]+", js)
print("URLs in ui-view.js:", set(urls))

keywords = ["query", "record", "gacha", "cardPool"]
for kw in keywords:
    matches = list(re.finditer(kw, js, re.IGNORECASE))
    print(f"Keyword {kw}: {len(matches)} matches")
    if matches and kw == "record":
        for m in matches[:5]:
            pos = m.start()
            print("  snippet:", js[max(0, pos-100):min(len(js), pos+150)])
