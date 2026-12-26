import os
import re

path = r"J:\Wuthering Waves\Client\Saved\Logs\Client.log"
with open(path, "rb") as f:
    data = f.read()

def decode_xor(b_data):
    return bytes(b ^ (0xA5 if (b & 1) else 0xEF) for b in b_data)

decoded = decode_xor(data)
d_text = decoded.decode("utf-8", errors="ignore")

lines = d_text.splitlines()
for line in lines:
    if "aki/gacha/index.html#/record" in line:
        print("Log line:", line[:120])
