import urllib.request
import json

url = "https://api.github.com/repos/ryanbenson/wuthering-waves-assets/contents/images/Camellya.png"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        d = json.loads(resp.read().decode("utf-8"))
        print("Download URL:", d.get("download_url"))
        raw_req = urllib.request.Request(d.get("download_url"), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(raw_req, timeout=10) as raw_resp:
            content = raw_resp.read()
            print("Successfully downloaded Camellya.png bytes:", len(content))
except Exception as e:
    print("Error:", e)
