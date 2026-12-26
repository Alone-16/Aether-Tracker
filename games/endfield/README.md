# Arknights: Endfield Plugin

## Credential flow
Port of `reference/endfield.ps1`. Reads the Gryphline webview cache (`%LOCALAPPDATA%\PlatformProcess\Cache\data_1`) for the history token.

## API endpoints
- `GET https://ef-webview.gryphline.com/api/record/char?token=...&pool_type=...`
- `GET https://ef-webview.gryphline.com/api/record/weapon?token=...`

## Pool types (character)
- `E_CharacterGachaPoolType_Special`
- `E_CharacterGachaPoolType_Rerun`
- `E_CharacterGachaPoolType_Standard`
- `E_CharacterGachaPoolType_Beginner`

## Pagination
Cursor param `seq_id` (smallest seqId seen); stop on empty page or `seq_id <= 0`.

## Pity rules
All groups marked `verified: false` pending Phase 1 live test + user confirmation.
See `game.json` and build spec section 7.1 and 8.1.

## Outstanding questions (Phase 1)
1. Does `token` alone work, or are other query params needed?
2. Does the 6★ pity counter carry across Special banners? (`counter_carries_across_banners`)
3. Exact weapon banner rules (hard_pity, guarantee type)?
4. What is Beginner pool hard pity?
