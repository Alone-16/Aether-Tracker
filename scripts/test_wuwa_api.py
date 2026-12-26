import urllib.request
import urllib.parse
import json
import re

path = r"J:\Wuthering Waves\Client\Saved\Logs\Client.log"
with open(path, "rb") as f:
    data = f.read()

def decode_xor(b_data):
    return bytes(b ^ (0xA5 if (b & 1) else 0xEF) for b in b_data)

decoded = decode_xor(data)
d_text = decoded.decode("utf-8", errors="ignore")

gacha_urls = re.findall(r"https://aki-gm-resources[^\s\"']+", d_text)
latest_url = gacha_urls[-1]

if "#/record?" in latest_url:
    q = latest_url.split("#/record?")[1]
elif "?" in latest_url:
    q = latest_url.split("?")[1]
else:
    q = ""

params = urllib.parse.parse_qs(q)
player_id = params.get("player_id", [""])[0]
record_id = params.get("record_id", [""])[0]
server_id = params.get("svr_id", [""])[0]

api_url = "https://gmserver-api.aki-game2.net/gacha/record/query"
headers = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

total_pulls = 0
for pool_type in [1, 2, 3, 4, 5, 6, 7]:
    payload = {
        "playerId": player_id,
        "recordId": record_id,
        "serverId": server_id,
        "cardPoolType": pool_type
    }
    req_data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(api_url, data=req_data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            res_json = json.loads(resp.read().decode("utf-8"))
            data_list = res_json.get("data", [])
            print(f"PoolType {pool_type}: {len(data_list)} records")
            total_pulls += len(data_list)
            if data_list:
                for item in data_list[:3]:
                    print(f"   [{item.get('qualityLevel')}*] {item.get('name')} ({item.get('resourceType')}) at {item.get('time')}")
    except Exception as e:
        print(f"PoolType {pool_type} error: {e}")

print(f"\nTotal pulls fetched across all pools: {total_pulls}")
