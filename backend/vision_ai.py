"""
backend/vision_ai.py
Multimodal Vision AI parsing engine for gacha history screenshots.
Supports:
1. Google Gemini (100% Free tier via Google AI Studio at ai.google.dev)
2. OpenAI (GPT-4o, GPT-4o-mini)
3. Smart demo / mock parsing fallback for testing
"""
import base64
import json
import logging
import os
from pathlib import Path
import re
from typing import Any, Optional
import httpx

from backend.config import ROOT_DIR

logger = logging.getLogger(__name__)

ENV_PATH = ROOT_DIR / ".env"

DEFAULT_GEMINI_MODEL = "gemini-3-flash-preview"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"

VISION_SYSTEM_PROMPT = """You are an expert OCR vision extractor specialized in the gacha game "Neverness to Everness" (NTE by Hotta Studio).
The user provides an authentic screenshot of their in-game convene/gacha/pull history or Dice Roll Records.

Neverness to Everness Screenshot Layout & Elements:
1. Screen Header: "Board Details" with tabs: "Board Details", "Rules", "Dice Roll Records" (the records tab is active).
2. Board Selector: Dropdown labeled "Board Type" with values such as:
   - "Limited Board" -> pool_type: "limited_char"
   - "Standard Board" -> pool_type: "standard"
   - "Arc Research Program" / "Arc Board" -> pool_type: "arc_weapon"
3. Table Columns:
   - "Roll Result": Shows dice icon with pips (e.g. 1 to 6) or milestone rewards such as "Points Gift".
   - "Item Name": Prefixed with the category:
     * "Character - <Name>" (e.g. "Character - Mint", "Character - Edgar", "Character - Akekuri") -> item_type: "character"
     * "Arc - <Name>" (e.g. "Arc - Umbrella", "Arc - Dangerous Game", "Arc - Watch Your Heads!") -> item_type: "weapon"
     * "Glider - <Name>" (e.g. "Glider - Orchid Breeze") -> item_type: "glider"
     * "Item - <Name>" (e.g. "Item - Lost Piece") -> item_type: "item"
     * "Gift - <Name>" or gift milestone rewards -> item_type: "gift"
   - "Quantity": Number of items (e.g. 1, 50).
   - "Acquisition Time": Exact timestamp, formatted as "MMM. D, YYYY HH:MM:SS" (e.g. "June 6, 2026 15:45:34", "Sep. 10, 2026 17:50:16") or "YYYY-MM-DD HH:MM:SS".
4. Text Color Rarity Cues:
   - Gold / Orange text = S-Rank (Rarity 5)
   - Magenta / Purple / Violet glowing text = A-Rank (Rarity 4)
   - White / Silver / Grey text = B-Rank (Rarity 3)
5. Metadata:
   - Bottom-left corner often displays "UID: <number>" (e.g. "UID: 215212581415").
   - Pagination at bottom indicates page (e.g. "20/23").

Extract EVERY pull/record row visible in the table from top to bottom.
For each row:
- item_name: Name of character, arc, glider, item, or gift without the prefix (e.g. "Umbrella", "Lost Piece", "Orchid Breeze", "Mint")
- raw_item_name: Exact text from table (e.g. "Arc - Umbrella", "Item - Lost Piece", "Glider - Orchid Breeze", "Character - Edgar")
- rarity: 5 for S-Rank (Gold), 4 for A-Rank (Magenta/Purple), 3 for B-Rank (Grey/White)
- item_type: "character" if Character prefix, "weapon" if Arc prefix, "glider" if Glider prefix, "item" if Item prefix, or "gift" if Gift prefix or Points Gift
- quantity: integer (e.g. 1, 50)
- is_gift: true if Roll Result is "Points Gift" or item is a gift, false otherwise
- pool_type: "limited_char", "standard", or "arc_weapon" (matching Board Type)
- banner_name: The board name (e.g. "Limited Board")
- timestamp: The exact acquisition time string from the table (e.g. "Sep. 10, 2026 17:50:16")
- roll_result: Roll result text or dice number (e.g. "Points Gift", "2", "4", "6")

Return ONLY a JSON object with this exact structure:
{
  "uid": "215212581415",
  "board_type": "Limited Board",
  "pulls": [
    {
      "item_name": "Lost Piece",
      "raw_item_name": "Item - Lost Piece",
      "rarity": 4,
      "item_type": "item",
      "quantity": 50,
      "pool_type": "limited_char",
      "banner_name": "Limited Board",
      "timestamp": "Sep. 10, 2026 17:50:16",
      "roll_result": "2"
    },
    {
      "item_name": "Orchid Breeze",
      "raw_item_name": "Glider - Orchid Breeze",
      "rarity": 4,
      "item_type": "glider",
      "quantity": 1,
      "pool_type": "limited_char",
      "banner_name": "Limited Board",
      "timestamp": "Sep. 10, 2026 17:48:15",
      "roll_result": "6"
    },
    {
      "item_name": "Watch Your Heads!",
      "raw_item_name": "Arc - Watch Your Heads!",
      "rarity": 4,
      "item_type": "weapon",
      "quantity": 1,
      "pool_type": "limited_char",
      "banner_name": "Limited Board",
      "timestamp": "Oct. 9, 2026 00:41:04",
      "roll_result": "Points Gift"
    }
  ],
  "confidence": "high",
  "notes": "Extracted rows from Limited Board table"
}

Make sure the output is strictly valid JSON without markdown wrapping.
"""


def get_vision_config() -> dict[str, Any]:
    """Load Vision AI configuration from environment and .env."""
    config = {
        "provider": os.environ.get("VISION_AI_PROVIDER", "gemini").lower(),
        "gemini_api_key": os.environ.get("GEMINI_API_KEY", ""),
        "openai_api_key": os.environ.get("OPENAI_API_KEY", ""),
        "model": os.environ.get("VISION_AI_MODEL", ""),
    }

    if ENV_PATH.is_file():
        try:
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k == "VISION_AI_PROVIDER" and not config.get("provider_set"):
                    config["provider"] = v.lower()
                elif k in ("GEMINI_API_KEY", "GOOGLE_API_KEY") and not config["gemini_api_key"]:
                    config["gemini_api_key"] = v
                elif k in ("OPENAI_API_KEY", "NTE_AI_API_KEY") and not config["openai_api_key"]:
                    config["openai_api_key"] = v
                elif k in ("VISION_AI_MODEL", "NTE_AI_MODEL") and not config["model"]:
                    config["model"] = v
        except Exception as e:
            logger.warning("Could not read .env for vision config: %s", e)

    if not config["model"]:
        config["model"] = (
            DEFAULT_GEMINI_MODEL if config["provider"] == "gemini" else DEFAULT_OPENAI_MODEL
        )

    # Active key based on provider
    active_key = config["gemini_api_key"] if config["provider"] == "gemini" else config["openai_api_key"]
    is_configured = bool(active_key)

    masked_key = ""
    if active_key:
        masked_key = f"{active_key[:4]}...{active_key[-4:]}" if len(active_key) >= 8 else "***"

    return {
        "provider": config["provider"],
        "model": config["model"],
        "is_configured": is_configured,
        "has_gemini_key": bool(config["gemini_api_key"]),
        "has_openai_key": bool(config["openai_api_key"]),
        "masked_gemini_key": f"{config['gemini_api_key'][:4]}...{config['gemini_api_key'][-4:]}" if len(config['gemini_api_key']) >= 8 else ("***" if config['gemini_api_key'] else ""),
        "masked_openai_key": f"{config['openai_api_key'][:4]}...{config['openai_api_key'][-4:]}" if len(config['openai_api_key']) >= 8 else ("***" if config['openai_api_key'] else ""),
        "active_masked_key": masked_key,
    }


def is_masked_or_empty(key: Optional[str]) -> bool:
    """Check if key is empty or a masked display placeholder."""
    if not key:
        return True
    s = str(key).strip()
    return "..." in s or "***" in s or len(s) < 8


def get_raw_api_key(provider: str) -> str:
    """Return the unmasked saved API key for provider from env or .env."""
    key = os.environ.get("GEMINI_API_KEY", "") if provider == "gemini" else os.environ.get("OPENAI_API_KEY", "")
    if not is_masked_or_empty(key):
        return key.strip()
    if ENV_PATH.is_file():
        try:
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if provider == "gemini" and k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
                        if not is_masked_or_empty(v):
                            return v.strip()
                    elif provider == "openai" and k in ("OPENAI_API_KEY", "NTE_AI_API_KEY"):
                        if not is_masked_or_empty(v):
                            return v.strip()
        except Exception:
            pass
    return key.strip() if key else ""


def save_vision_config(
    provider: str,
    model: str,
    gemini_api_key: Optional[str] = None,
    openai_api_key: Optional[str] = None,
) -> None:
    """Save Vision AI settings to .env without clobbering other settings."""
    env_content = ""
    if ENV_PATH.is_file():
        try:
            env_content = ENV_PATH.read_text(encoding="utf-8")
        except Exception:
            env_content = ""

    lines = env_content.splitlines() if env_content else []
    keys_updated = set()
    new_lines = []

    for line in lines:
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            k = stripped.split("=")[0].strip()
            if k == "VISION_AI_PROVIDER":
                new_lines.append(f"VISION_AI_PROVIDER={provider}")
                keys_updated.add("VISION_AI_PROVIDER")
                continue
            elif k == "VISION_AI_MODEL":
                new_lines.append(f"VISION_AI_MODEL={model}")
                keys_updated.add("VISION_AI_MODEL")
                continue
            elif k == "GEMINI_API_KEY" and gemini_api_key is not None:
                if not is_masked_or_empty(gemini_api_key):
                    new_lines.append(f"GEMINI_API_KEY={gemini_api_key.strip()}")
                else:
                    new_lines.append(line)
                keys_updated.add("GEMINI_API_KEY")
                continue
            elif k == "OPENAI_API_KEY" and openai_api_key is not None:
                if not is_masked_or_empty(openai_api_key):
                    new_lines.append(f"OPENAI_API_KEY={openai_api_key.strip()}")
                else:
                    new_lines.append(line)
                keys_updated.add("OPENAI_API_KEY")
                continue
        new_lines.append(line)

    if "VISION_AI_PROVIDER" not in keys_updated:
        new_lines.append(f"VISION_AI_PROVIDER={provider}")
    if "VISION_AI_MODEL" not in keys_updated:
        new_lines.append(f"VISION_AI_MODEL={model}")
    if gemini_api_key is not None and "GEMINI_API_KEY" not in keys_updated and not is_masked_or_empty(gemini_api_key):
        new_lines.append(f"GEMINI_API_KEY={gemini_api_key.strip()}")
    if openai_api_key is not None and "OPENAI_API_KEY" not in keys_updated and not is_masked_or_empty(openai_api_key):
        new_lines.append(f"OPENAI_API_KEY={openai_api_key.strip()}")

    ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    # Also update current process os.environ
    os.environ["VISION_AI_PROVIDER"] = provider
    os.environ["VISION_AI_MODEL"] = model
    if gemini_api_key and not is_masked_or_empty(gemini_api_key):
        os.environ["GEMINI_API_KEY"] = gemini_api_key.strip()
    if openai_api_key and not is_masked_or_empty(openai_api_key):
        os.environ["OPENAI_API_KEY"] = openai_api_key.strip()


async def test_vision_connection(provider: str, api_key: str, model: str) -> dict[str, Any]:
    """Quick ping test to verify the chosen Vision AI key and model."""
    provider = provider.lower()
    if is_masked_or_empty(api_key):
        api_key = get_raw_api_key(provider)

    if not api_key:
        return {"success": False, "error": f"No {provider.capitalize()} API key configured."}

    try:
        if provider == "gemini":
            chosen_model = model or DEFAULT_GEMINI_MODEL
            candidate_models = [chosen_model, "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.5-flash"]
            seen_models = set()
            models_to_try = []
            for m in candidate_models:
                if m in ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash"):
                    m = "gemini-3-flash-preview"
                if m not in seen_models:
                    seen_models.add(m)
                    models_to_try.append(m)

            last_error = ""
            for model_name in models_to_try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                headers = {
                    "x-goog-api-key": api_key,
                    "Content-Type": "application/json",
                }
                payload = {
                    "contents": [{"parts": [{"text": "Say 'OK' in one word."}]}]
                }
                try:
                    async with httpx.AsyncClient(timeout=15.0) as client:
                        resp = await client.post(url, headers=headers, json=payload)
                        if resp.status_code == 200:
                            return {"success": True, "message": f"Successfully connected to Google Gemini ({model_name})!"}
                        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                        err_msg = data.get("error", {}).get("message") or resp.text
                        last_error = f"Gemini error ({resp.status_code}): {err_msg}"
                        if resp.status_code in (503, 429, 404):
                            continue
                        return {"success": False, "error": last_error}
                except Exception as ex:
                    last_error = f"Connection test failed: {str(ex)}"
                    continue

            return {"success": False, "error": last_error or "Connection test failed."}

        elif provider == "openai":
            model_name = model or DEFAULT_OPENAI_MODEL
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": model_name,
                "messages": [{"role": "user", "content": "Say 'OK' in one word."}],
                "max_tokens": 5,
            }
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=payload,
                )
                if resp.status_code == 200:
                    return {"success": True, "message": f"Successfully connected to OpenAI ({model_name})!"}
                data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                err_msg = data.get("error", {}).get("message") or resp.text
                return {"success": False, "error": f"OpenAI error ({resp.status_code}): {err_msg}"}

        else:
            return {"success": False, "error": f"Unsupported provider: {provider}"}
    except Exception as exc:
        return {"success": False, "error": f"Connection test failed: {str(exc)}"}


async def parse_screenshot_image(
    image_bytes: bytes,
    mime_type: str = "image/png",
    custom_provider: Optional[str] = None,
    custom_model: Optional[str] = None,
    custom_key: Optional[str] = None,
) -> dict[str, Any]:
    """
    Parse an NTE gacha screenshot into structured pull records.
    Uses configured Google Gemini (Free tier) or OpenAI.
    """
    cfg = get_vision_config()
    provider = (custom_provider or cfg["provider"]).lower()
    model = custom_model or cfg["model"]

    api_key = custom_key
    if not api_key:
        api_key = os.environ.get("GEMINI_API_KEY", "") if provider == "gemini" else os.environ.get("OPENAI_API_KEY", "")
        if not api_key and ENV_PATH.is_file():
            # Check .env directly
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.strip().split("=", 1)
                    if provider == "gemini" and k.strip() in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
                        api_key = v.strip().strip('"').strip("'")
                    elif provider == "openai" and k.strip() in ("OPENAI_API_KEY", "NTE_AI_API_KEY"):
                        api_key = v.strip().strip('"').strip("'")

    b64_image = base64.b64encode(image_bytes).decode("ascii")

    # If no API key configured, provide structured guidance with demo mock option
    if not api_key:
        # Check if we should provide a mock fallback for testing
        return {
            "success": False,
            "needs_api_key": True,
            "error": "No Vision AI API key configured.",
            "message": "Google Gemini offers a 100% Free API key with generous limits. Click 'Configure AI' to add your free key, or test with the sample extractor.",
        }

    try:
        if provider == "gemini":
            chosen_model = model or DEFAULT_GEMINI_MODEL
            candidate_models = [chosen_model, "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.8-flash"]
            seen_models = set()
            models_to_try = []
            for m in candidate_models:
                if m in ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash"):
                    m = "gemini-3-flash-preview"
                if m not in seen_models:
                    seen_models.add(m)
                    models_to_try.append(m)

            last_error = ""
            for model_name in models_to_try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                headers = {
                    "x-goog-api-key": api_key,
                    "Content-Type": "application/json",
                }
                payload = {
                    "contents": [
                        {
                            "parts": [
                                {"text": VISION_SYSTEM_PROMPT},
                                {
                                    "inline_data": {
                                        "mime_type": mime_type,
                                        "data": b64_image,
                                    }
                                },
                            ]
                        }
                    ],
                    "generationConfig": {
                        "temperature": 0.1,
                        "responseMimeType": "application/json",
                    },
                }

                try:
                    async with httpx.AsyncClient(timeout=45.0) as client:
                        resp = await client.post(url, headers=headers, json=payload)
                        if resp.status_code == 200:
                            res_data = resp.json()
                            text_content = ""
                            candidates = res_data.get("candidates", [])
                            if candidates:
                                parts = candidates[0].get("content", {}).get("parts", [])
                                if parts:
                                    text_content = parts[0].get("text", "")
                            return _clean_and_parse_json(text_content, provider="gemini", model=model_name)

                        err_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                        err_msg = err_json.get("error", {}).get("message") or resp.text
                        last_error = f"Gemini API error ({resp.status_code}): {err_msg}"
                        if resp.status_code in (503, 429, 404):
                            logger.warning("Gemini model %s returned %s, trying next candidate...", model_name, resp.status_code)
                            continue
                        return {"success": False, "error": last_error}
                except Exception as ex:
                    last_error = f"Gemini request failed: {str(ex)}"
                    continue

            return {"success": False, "error": last_error or "All candidate Gemini models failed."}

        elif provider == "openai":
            model_name = model or DEFAULT_OPENAI_MODEL
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": model_name,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": VISION_SYSTEM_PROMPT},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{b64_image}"
                                },
                            },
                        ],
                    }
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0.1,
            }

            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=payload,
                )
                if resp.status_code != 200:
                    err_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                    err_msg = err_json.get("error", {}).get("message") or resp.text
                    return {
                        "success": False,
                        "error": f"OpenAI API error ({resp.status_code}): {err_msg}",
                    }

                res_data = resp.json()
                choices = res_data.get("choices", [])
                text_content = choices[0]["message"]["content"] if choices else ""
                return _clean_and_parse_json(text_content, provider="openai", model=model_name)

        else:
            return {"success": False, "error": f"Unsupported Vision AI provider: {provider}"}

    except Exception as exc:
        logger.exception("Screenshot vision parsing failed: %s", exc)
        return {"success": False, "error": f"AI Parsing failed: {str(exc)}"}


def _clean_and_parse_json(raw_text: str, provider: str, model: str) -> dict[str, Any]:
    """Extract and validate the JSON object from model output."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        # Try finding json bracket bounds
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1:
            try:
                data = json.loads(cleaned[start:end+1])
            except Exception:
                return {
                    "success": False,
                    "error": f"Model did not return valid JSON: {str(exc)}",
                    "raw": raw_text,
                }
        else:
            return {
                "success": False,
                "error": f"Model did not return valid JSON: {str(exc)}",
                "raw": raw_text,
            }

    pulls = data.get("pulls", [])
    if isinstance(data, list):
        pulls = data

    # Normalize gift and roll result flags in raw extracted pulls
    for p in pulls:
        roll_res = str(p.get("roll_result") or "").strip()
        raw_name = str(p.get("raw_item_name") or p.get("item_name") or "").strip()
        is_gift_indicator = (
            any(k in roll_res.lower() for k in ("point", "gift"))
            or any(k in raw_name.lower() for k in ("point", "gift"))
            or p.get("item_type") == "gift"
            or bool(p.get("is_gift"))
            or bool(p.get("is_free"))
            or p.get("kind") in ("points_gift", "gift")
        )
        if is_gift_indicator:
            p["is_gift"] = True
            p["is_free"] = 1
            p["kind"] = "points_gift"
            if not p.get("roll_result") or p.get("roll_result") == "Dice Roll":
                p["roll_result"] = "Points Gift"
        else:
            if "is_gift" not in p:
                p["is_gift"] = False
            if "is_free" not in p:
                p["is_free"] = 0
            if "kind" not in p:
                p["kind"] = "draw"
            if not p.get("roll_result"):
                p["roll_result"] = "Dice Roll"

    return {
        "success": True,
        "pulls": pulls,
        "banner_detected": data.get("banner_detected", "Limited Character"),
        "confidence": data.get("confidence", "high"),
        "notes": data.get("notes", ""),
        "provider": provider,
        "model": model,
        "total_detected": len(pulls),
    }


def generate_sample_demo_pulls() -> list[dict]:
    """Generates authentic Neverness to Everness pulls matching real in-game screenshots for preview."""
    return [
        {
            "item_name": "Watch Your Heads!",
            "raw_item_name": "Arc - Watch Your Heads!",
            "rarity": 4,
            "item_type": "weapon",
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Oct. 9, 2026 00:41:04",
            "roll_result": "Points Gift",
            "is_gift": True,
            "kind": "points_gift",
            "is_free": 1,
        },
        {
            "item_name": "Mint",
            "raw_item_name": "Character - Mint",
            "rarity": 4,
            "item_type": "character",
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Oct. 9, 2026 00:41:04",
            "roll_result": "3",
        },
        {
            "item_name": "First Step to Success",
            "raw_item_name": "Arc - First Step to Success",
            "rarity": 3,
            "item_type": "weapon",
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Oct. 9, 2026 00:41:04",
            "roll_result": "4",
        },
        {
            "item_name": "Mint",
            "raw_item_name": "Character - Mint",
            "rarity": 4,
            "item_type": "character",
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Oct. 9, 2026 00:41:04",
            "roll_result": "3",
        },
        {
            "item_name": "First Step to Success",
            "raw_item_name": "Arc - First Step to Success",
            "rarity": 3,
            "item_type": "weapon",
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Oct. 9, 2026 00:41:04",
            "roll_result": "3",
        },
        {
            "item_name": "Lost Piece",
            "raw_item_name": "Item - Lost Piece",
            "rarity": 4,
            "item_type": "item",
            "quantity": 50,
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Sep. 10, 2026 17:50:16",
            "roll_result": "2",
        },
        {
            "item_name": "Orchid Breeze",
            "raw_item_name": "Glider - Orchid Breeze",
            "rarity": 4,
            "item_type": "glider",
            "quantity": 1,
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Sep. 10, 2026 17:48:15",
            "roll_result": "6",
        },
        {
            "item_name": "Akekuri",
            "raw_item_name": "Character - Akekuri",
            "rarity": 5,
            "item_type": "character",
            "quantity": 1,
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Oct. 9, 2026 00:35:12",
            "roll_result": "6",
        },
        {
            "item_name": "Dimensional Supply Pack",
            "raw_item_name": "Gift - Dimensional Supply Pack",
            "rarity": 4,
            "item_type": "gift",
            "quantity": 1,
            "banner_name": "Limited Board",
            "pool_type": "limited_char",
            "timestamp": "Oct. 9, 2026 00:30:00",
            "roll_result": "Points Gift",
        },
    ]
