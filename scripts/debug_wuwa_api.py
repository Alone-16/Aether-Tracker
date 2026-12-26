import urllib.request
import urllib.parse
import json
import re

path = r"J:\Wuthering Waves\Client\Saved\Logs\Client.log"
with open(path, "rb") as f:
    data = f.read()

def decode_xor(b_data):
    return bytes(b ^ (0xA5 if (b & 1) else 0xEF) for b in b_data)

decoded = decode_xor(data).decode("utf-8", errors="ignore")
urls = re.findall(r"https://aki-gm-resources[^\s\"']+/aki/gacha/index\.html#/record[^\s\"']+", decoded)
print(f"Found {len(urls)} urls")
if urls:
    for idx, u in enumerate(urls[-3:]):
        print(f"URL {idx}: {u[:150]}...")
    latest = urls[-1]
    if "#/record?" in latest:
        q = latest.split("#/record?")[1]
    elif "?" in latest:
        q = latest.split("?")[1]
    else:
        q = ""
    params = urllib.parse.parse_qs(q)
    print("Parsed params:", {k: v[0] for k, v in params.items()})
    
    # Query all pools
    api_url = "https://gmserver-api.aki-game2.net/gacha/record/query"
    for pool in [1, 2, 4, 5, 8, 10, 11, 12]:
        payload = {
            "playerId": params.get("player_id", [""])[0],
            "recordId": params.get("record_id", [""])[0],
            "serverId": params.get("svr_id", [""])[0],
            "cardPoolType": pool,
            "languageCode": params.get("lang", ["en"])[0]
        }
        req = urllib.request.Request(
            api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                records = data.get("data", [])
                if records:
                    pool_name = records[0]["cardPoolType"]
                    five_stars = [r for r in records if r.get("qualityLevel") == 5]
                    print(f"=== Pool {pool} [{pool_name}]: {len(records)} records ===")
                    print(f"   Date range: {records[-1]['time']} to {records[0]['time']}")
                    print(f"   5-star count: {len(five_stars)}")
                    for fs in five_stars:
                        print(f"      5-star: {fs['name']} ({fs['resourceType']}) @ {fs['time']}")
        except Exception as e:
            print(f"Pool {pool} error: {e}")
