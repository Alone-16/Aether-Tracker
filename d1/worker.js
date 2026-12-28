/**
 * d1/worker.js
 * Unified Cloudflare Worker for Aether Tracker (Read-Only Edge Viewer + Authenticated Sync API).
 */

const SECURITY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Frame-Options": "DENY",
};

const READ_CORS_HEADERS = {
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization, Idempotency-Key",
};

function jsonResp(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...SECURITY_HEADERS,
      ...extraHeaders,
    },
  });
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const enc = new TextEncoder();
  const ba = enc.encode(a);
  const bb = enc.encode(b);
  if (ba.length !== bb.length) return false;
  let diff = 0;
  for (let i = 0; i < ba.length; i++) {
    diff |= ba[i] ^ bb[i];
  }
  return diff === 0;
}

function requireSyncAuth(request, env) {
  const configured = env.SYNC_API_TOKEN;
  if (!configured || String(configured).trim().length < 16) {
    return jsonResp(
      { error: "Sync API disabled: SYNC_API_TOKEN secret is not configured on this Worker." },
      503
    );
  }
  const auth = request.headers.get("Authorization") || "";
  if (!auth.startsWith("Bearer ")) {
    return jsonResp({ error: "Unauthorized: Bearer sync token required." }, 401);
  }
  const supplied = auth.slice(7).trim();
  if (!timingSafeEqual(supplied, String(configured).trim())) {
    return jsonResp({ error: "Forbidden: invalid sync token." }, 403);
  }
  return null;
}

function checkViewerAccess(request, env) {
  if (String(env.CF_ACCESS_REQUIRED || "").toLowerCase() !== "true") {
    return null;
  }
  const auth = request.headers.get("Authorization") || "";
  if (auth.startsWith("Bearer ") && env.SYNC_API_TOKEN && timingSafeEqual(auth.slice(7).trim(), String(env.SYNC_API_TOKEN).trim())) {
    return null;
  }
  if (!request.headers.get("Cf-Access-Jwt-Assertion")) {
    return jsonResp({ error: "Authentication required via Cloudflare Access." }, 401);
  }
  return null;
}

async function getSyncStateMap(env) {
  try {
    const { results } = await env.DB.prepare("SELECT key, value FROM sync_state").all();
    const out = {};
    for (const r of results || []) out[r.key] = r.value;
    return out;
  } catch {
    return {};
  }
}

async function getReadModel(env, key) {
  try {
    const row = await env.DB.prepare("SELECT payload_json, updated_at FROM read_models WHERE key = ?").bind(key).first();
    if (!row) return null;
    return { data: JSON.parse(row.payload_json), updated_at: row.updated_at };
  } catch {
    return null;
  }
}

function rowToHistoryItem(r) {
  return {
    id: r.id,
    game: r.game,
    account_key: r.account_key,
    source: r.source,
    endpoint: r.endpoint,
    pool_type: r.pool_type,
    banner_id: r.banner_id,
    banner_name: r.banner_name,
    dedup_key: r.dedup_key,
    ts_ms: r.ts_ms,
    item_id: r.item_id,
    item_name: r.item_name,
    item_type: r.item_type,
    rarity: r.rarity,
    quantity: r.quantity ?? 1,
    is_free: Boolean(r.is_free),
    kind: r.kind,
    is_gift: Boolean(r.is_gift),
    roll_result: r.roll_result,
    pity_group_id: r.pity_group_id,
    pity_before: r.pity_before,
    pity_after: r.pity_after,
    pity: r.pity,
    pull_no: r.pull_no,
    pull_number: r.pull_no,
    is_top_rarity: r.is_top_rarity === null || r.is_top_rarity === undefined ? null : Boolean(r.is_top_rarity),
    guarantee_state_before: r.guarantee_state_before,
    outcome: r.outcome,
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method.toUpperCase();

    if (method === "OPTIONS" && path.startsWith("/api/")) {
      return new Response(null, { status: 204, headers: { ...SECURITY_HEADERS, ...READ_CORS_HEADERS } });
    }

    if (!path.startsWith("/api/")) {
      return env.ASSETS.fetch(request);
    }

    if (path === "/api/health" && method === "GET") {
      return jsonResp({ status: "ok", service: "aether_tracker_d1", mode: "cloud" });
    }

    if (path === "/api/sync/pulls" && method === "POST") {
      const authErr = requireSyncAuth(request, env);
      if (authErr) return authErr;

      try {
        const body = await request.json();
        const records = Array.isArray(body) ? body : (body.pulls || []);
        if (!records.length) return jsonResp({ success: true, processed: 0 });
        if (records.length > 500) return jsonResp({ error: "Batch too large (max 500 records per request)." }, 400);

        const nowMs = Date.now();
        const stmts = records.map((p) => {
          const isDeleted = p.is_deleted ? 1 : 0;
          const syncVersion = Number(p.sync_version || 1);
          const updatedAt = Number(p.updated_at || nowMs);

          return env.DB.prepare(`
            INSERT INTO pulls (
              game, account_key, source, endpoint, pool_type, banner_id, banner_name,
              dedup_key, ts_ms, item_id, item_name, item_type, rarity, is_free, kind, raw_json,
              updated_at, is_deleted, sync_version, quantity, is_gift, roll_result,
              pity_group_id, pity_before, pity_after, pity, pull_no, is_top_rarity,
              guarantee_state_before, outcome
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (game, account_key, endpoint, dedup_key) DO UPDATE SET
              source                 = CASE WHEN excluded.is_deleted = 1 THEN pulls.source ELSE excluded.source END,
              pool_type              = CASE WHEN excluded.is_deleted = 1 THEN pulls.pool_type ELSE excluded.pool_type END,
              banner_id              = CASE WHEN excluded.is_deleted = 1 THEN pulls.banner_id ELSE excluded.banner_id END,
              banner_name            = CASE WHEN excluded.is_deleted = 1 THEN pulls.banner_name ELSE excluded.banner_name END,
              ts_ms                  = CASE WHEN excluded.is_deleted = 1 THEN pulls.ts_ms ELSE excluded.ts_ms END,
              item_id                = CASE WHEN excluded.is_deleted = 1 THEN pulls.item_id ELSE excluded.item_id END,
              item_name              = CASE WHEN excluded.is_deleted = 1 THEN pulls.item_name ELSE excluded.item_name END,
              item_type              = CASE WHEN excluded.is_deleted = 1 THEN pulls.item_type ELSE excluded.item_type END,
              rarity                 = CASE WHEN excluded.is_deleted = 1 THEN pulls.rarity ELSE excluded.rarity END,
              is_free                = CASE WHEN excluded.is_deleted = 1 THEN pulls.is_free ELSE excluded.is_free END,
              kind                   = CASE WHEN excluded.is_deleted = 1 THEN pulls.kind ELSE excluded.kind END,
              raw_json               = CASE WHEN excluded.is_deleted = 1 THEN pulls.raw_json ELSE excluded.raw_json END,
              updated_at             = excluded.updated_at,
              is_deleted             = excluded.is_deleted,
              sync_version           = excluded.sync_version,
              quantity               = excluded.quantity,
              is_gift                = excluded.is_gift,
              roll_result            = excluded.roll_result,
              pity_group_id          = excluded.pity_group_id,
              pity_before            = excluded.pity_before,
              pity_after             = excluded.pity_after,
              pity                   = excluded.pity,
              pull_no                = excluded.pull_no,
              is_top_rarity          = excluded.is_top_rarity,
              guarantee_state_before = excluded.guarantee_state_before,
              outcome                = excluded.outcome
            WHERE excluded.sync_version >= pulls.sync_version
          `).bind(
            p.game || "wuwa",
            p.account_key || "default",
            p.source || "api",
            p.endpoint || "char",
            p.pool_type ?? "",
            p.banner_id ?? "",
            p.banner_name ?? "",
            p.dedup_key,
            Number(p.ts_ms || 0),
            p.item_id ?? "",
            p.item_name ?? "",
            p.item_type || "other",
            p.rarity !== null && p.rarity !== undefined ? Number(p.rarity) : 3,
            p.is_free ? 1 : 0,
            p.kind || "draw",
            p.raw_json ?? null,
            updatedAt,
            isDeleted,
            syncVersion,
            Number(p.quantity || 1),
            p.is_gift ? 1 : 0,
            p.roll_result ?? null,
            p.pity_group_id ?? null,
            p.pity_before !== null && p.pity_before !== undefined ? Number(p.pity_before) : null,
            p.pity_after !== null && p.pity_after !== undefined ? Number(p.pity_after) : null,
            p.pity !== null && p.pity !== undefined ? Number(p.pity) : null,
            p.pull_no !== null && p.pull_no !== undefined ? Number(p.pull_no) : null,
            p.is_top_rarity === null || p.is_top_rarity === undefined ? null : (p.is_top_rarity ? 1 : 0),
            p.guarantee_state_before ?? null,
            p.outcome ?? null
          );
        });

        await env.DB.batch(stmts);
        return jsonResp({ success: true, processed: stmts.length });
      } catch (err) {
        return jsonResp({ success: false, error: err.message }, 500);
      }
    }

    if (path === "/api/pulls" && method === "POST") {
      const authErr = requireSyncAuth(request, env);
      if (authErr) return authErr;
      return jsonResp({ error: "Use POST /api/sync/pulls (Sync Protocol v2)." }, 410);
    }

    if (path === "/api/sync/read_models" && method === "POST") {
      const authErr = requireSyncAuth(request, env);
      if (authErr) return authErr;

      try {
        const body = await request.json();
        const models = Array.isArray(body.models) ? body.models : [];
        const stateEntries = body.sync_state && typeof body.sync_state === "object"
          ? Object.entries(body.sync_state)
          : [];
        const nowIso = new Date().toISOString();

        const stmts = [];
        for (const m of models) {
          if (!m.key || typeof m.payload_json !== "string") continue;
          stmts.push(
            env.DB.prepare(`
              INSERT INTO read_models (key, game, payload_json, source_hash, updated_at)
              VALUES (?, ?, ?, ?, ?)
              ON CONFLICT (key) DO UPDATE SET
                game = excluded.game,
                payload_json = excluded.payload_json,
                source_hash = excluded.source_hash,
                updated_at = excluded.updated_at
            `).bind(m.key, m.game ?? null, m.payload_json, m.source_hash ?? null, m.updated_at || nowIso)
          );
        }
        for (const [k, v] of stateEntries) {
          stmts.push(
            env.DB.prepare(`
              INSERT INTO sync_state (key, value, updated_at)
              VALUES (?, ?, ?)
              ON CONFLICT (key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at
            `).bind(String(k), String(v), nowIso)
          );
        }

        if (stmts.length) await env.DB.batch(stmts);
        return jsonResp({ success: true, updated_models: models.length, updated_state: stateEntries.length });
      } catch (err) {
        return jsonResp({ success: false, error: err.message }, 500);
      }
    }

    if (path === "/api/snapshots" && method === "POST") {
      const authErr = requireSyncAuth(request, env);
      if (authErr) return authErr;

      try {
        const body = await request.json();
        const snapshotId = body.snapshot_id || `snap_${Date.now()}_${body.game || "all"}`;
        const pullsJsonStr = typeof body.pulls_json === "string"
          ? body.pulls_json
          : JSON.stringify(body.pulls || []);

        await env.DB.prepare(`
          INSERT OR REPLACE INTO pulls_history_snapshots (
            snapshot_id, game, pull_count, created_at, reason, pulls_json
          ) VALUES (?, ?, ?, ?, ?, ?)
        `).bind(
          snapshotId,
          body.game || "all",
          Number(body.pull_count || 0),
          body.created_at || new Date().toISOString(),
          body.reason || "clear_history",
          pullsJsonStr
        ).run();

        return jsonResp({ success: true, snapshot_id: snapshotId });
      } catch (err) {
        return jsonResp({ success: false, error: err.message }, 500);
      }
    }

    if (path === "/api/snapshots" && method === "DELETE") {
      const authErr = requireSyncAuth(request, env);
      if (authErr) return authErr;

      try {
        const snapshotId = url.searchParams.get("id");
        if (snapshotId) {
          await env.DB.prepare("DELETE FROM pulls_history_snapshots WHERE snapshot_id = ?").bind(snapshotId).run();
        }
        return jsonResp({ success: true });
      } catch (err) {
        return jsonResp({ success: false, error: err.message }, 500);
      }
    }

    const accessErr = checkViewerAccess(request, env);
    if (accessErr) return accessErr;

    if (path === "/api/capabilities" && method === "GET") {
      const st = await getSyncStateMap(env);
      return jsonResp({
        mode: "cloud",
        read_only: true,
        can_refresh: false,
        can_import: false,
        can_delete: false,
        can_live_capture: false,
        can_vision_ai: false,
        can_sync_push: false,
        can_view_snapshots: true,
        last_synced_at: st.last_synced_at || null,
        total_synced_pulls: st.total_pulls ? Number(st.total_pulls) : null,
        schema_version: Number(st.schema_version || 2),
      });
    }

    if (path === "/api/d1/status" && method === "GET") {
      const st = await getSyncStateMap(env);
      return jsonResp({
        connected: true,
        configured: true,
        database_name: "aether_tracker_db",
        mode: "cloud_viewer",
        last_synced_at: st.last_synced_at || null,
        total_synced_pulls: st.total_pulls ? Number(st.total_pulls) : null,
      });
    }

    if (path === "/api/games" && method === "GET") {
      const model = await getReadModel(env, "games");
      return jsonResp(model ? model.data : []);
    }

    if (path === "/api/dashboard" && method === "GET") {
      const model = await getReadModel(env, "dashboard");
      if (!model) {
        return jsonResp({
          summary: {
            total_pulls: 0,
            total_top_pulls: 0,
            total_second_pulls: 0,
            overall_top_rate_pct: 0,
            overall_avg_pity: 0,
            overall_fifty_fifty_pct: null,
            fifty_fifty_won: 0,
            fifty_fifty_lost: 0,
            currencies: [],
            tracked_games_count: 0,
          },
          games: [],
          closest_pity_groups: [],
          recent_drops_feed: [],
        });
      }
      return jsonResp(model.data);
    }

    const gameMatch = path.match(/^\/api\/games\/([a-zA-Z0-9_-]+)\/(stats|groups|history|catalog)$/);
    if (gameMatch && method === "GET") {
      const gameId = gameMatch[1];
      const resource = gameMatch[2];

      if (resource === "stats") {
        const model = await getReadModel(env, `stats:${gameId}`);
        return model ? jsonResp(model.data) : jsonResp({ game_id: gameId, groups: [], recent_drops: [], luck_rating: {}, item_breakdown: {} });
      }

      if (resource === "groups") {
        const model = await getReadModel(env, `groups:${gameId}`);
        return model ? jsonResp(model.data) : jsonResp({ game_id: gameId, groups: [] });
      }

      if (resource === "catalog") {
        const assetUrl = new URL(`/catalog/${encodeURIComponent(gameId)}.json`, request.url);
        const resp = await env.ASSETS.fetch(new Request(assetUrl.toString(), { method: "GET" }));
        if (resp.status === 404) return jsonResp({ game_id: gameId });
        return new Response(resp.body, {
          status: resp.status,
          headers: {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "public, max-age=300",
            ...SECURITY_HEADERS,
          },
        });
      }

      if (resource === "history") {
        const groupId = url.searchParams.get("group");
        const bannerId = url.searchParams.get("banner");
        const limit = Math.max(1, Math.min(parseInt(url.searchParams.get("limit") || "100", 10), 500));
        const offset = Math.max(0, parseInt(url.searchParams.get("offset") || "0", 10));

        const conds = ["game = ?", "is_deleted = 0"];
        const params = [gameId];
        if (groupId) { conds.push("pity_group_id = ?"); params.push(groupId); }
        if (bannerId) { conds.push("banner_id = ?"); params.push(bannerId); }
        const where = conds.join(" AND ");

        const countRow = await env.DB.prepare(`SELECT COUNT(*) as total FROM pulls WHERE ${where}`).bind(...params).first();
        const { results } = await env.DB.prepare(
          `SELECT * FROM pulls WHERE ${where} ORDER BY ts_ms DESC, dedup_key DESC LIMIT ? OFFSET ?`
        ).bind(...params, limit, offset).all();

        return jsonResp({
          pulls: (results || []).map(rowToHistoryItem),
          total: Number(countRow?.total || 0),
          offset,
          limit,
        });
      }
    }

    if (path === "/api/search" && method === "GET") {
      const q = (url.searchParams.get("q") || "").trim();
      if (!q) return jsonResp([]);
      const game = url.searchParams.get("game");
      const limit = Math.max(1, Math.min(parseInt(url.searchParams.get("limit") || "50", 10), 200));
      const pattern = `%${q}%`;

      let sql = `
        SELECT id, game, pool_type, banner_id, banner_name, ts_ms, item_id, item_name, item_type, rarity, is_free, kind
        FROM pulls
        WHERE is_deleted = 0 AND (item_name LIKE ? OR banner_name LIKE ?)
      `;
      const params = [pattern, pattern];
      if (game) { sql += " AND game = ?"; params.push(game); }
      sql += " ORDER BY ts_ms DESC LIMIT ?";
      params.push(limit);

      const { results } = await env.DB.prepare(sql).bind(...params).all();
      return jsonResp(results || []);
    }

    if (path === "/api/pulls" && method === "GET") {
      const game = url.searchParams.get("game");
      const limit = Math.max(1, Math.min(parseInt(url.searchParams.get("limit") || "100", 10), 1000));
      const offset = Math.max(0, parseInt(url.searchParams.get("offset") || "0", 10));

      const conds = ["is_deleted = 0"];
      const params = [];
      if (game) { conds.push("game = ?"); params.push(game); }
      const where = conds.join(" AND ");

      const { results } = await env.DB.prepare(
        `SELECT * FROM pulls WHERE ${where} ORDER BY ts_ms DESC, dedup_key DESC LIMIT ? OFFSET ?`
      ).bind(...params, limit, offset).all();
      const countRow = await env.DB.prepare(
        `SELECT COUNT(*) as total FROM pulls WHERE ${where}`
      ).bind(...params).first();

      return jsonResp({
        game: game || "all",
        total: Number(countRow?.total || 0),
        pulls: results || [],
      });
    }

    if (path === "/api/stats" && method === "GET") {
      const game = url.searchParams.get("game") || "wuwa";
      const totalRow = await env.DB.prepare("SELECT COUNT(*) as total FROM pulls WHERE game = ? AND is_deleted = 0").bind(game).first();
      const topRow = await env.DB.prepare("SELECT COUNT(*) as top_count FROM pulls WHERE game = ? AND is_deleted = 0 AND rarity >= 5").bind(game).first();
      return jsonResp({
        game,
        total_pulls: totalRow?.total || 0,
        top_rarity_count: topRow?.top_count || 0,
      });
    }

    if ((path === "/api/snapshots" || path === "/api/d1/snapshots") && method === "GET") {
      try {
        const game = url.searchParams.get("game");
        let query = "SELECT id, snapshot_id, game, pull_count, created_at, reason FROM pulls_history_snapshots";
        const params = [];
        if (game && game !== "all") {
          query += " WHERE game = ? OR game = 'all'";
          params.push(game);
        }
        query += " ORDER BY id DESC LIMIT 50";
        const stmt = env.DB.prepare(query);
        const { results } = params.length ? await stmt.bind(...params).all() : await stmt.all();
        return jsonResp({ success: true, count: (results || []).length, snapshots: results || [] });
      } catch (err) {
        return jsonResp({ success: false, error: err.message, snapshots: [] }, 500);
      }
    }

    if (path === "/api/snapshots/detail" && method === "GET") {
      const authErr = requireSyncAuth(request, env);
      if (authErr) return authErr;
      try {
        const snapshotId = url.searchParams.get("id");
        if (!snapshotId) return jsonResp({ success: false, error: "Missing snapshot id" }, 400);
        const item = await env.DB.prepare("SELECT * FROM pulls_history_snapshots WHERE snapshot_id = ?").bind(snapshotId).first();
        if (!item) return jsonResp({ success: false, error: "Snapshot not found" }, 404);
        return jsonResp({ success: true, snapshot: item });
      } catch (err) {
        return jsonResp({ success: false, error: err.message }, 500);
      }
    }

    if (
      method !== "GET" ||
      path.includes("/live_capture") ||
      path.startsWith("/api/vision") ||
      path.endsWith("/refresh") ||
      path.endsWith("/refresh/status")
    ) {
      return jsonResp(
        { error: "Read-only cloud viewer: this action is only available on the local Aether Tracker collector." },
        403
      );
    }

    return jsonResp({ error: "Not Found" }, 404);
  },
};
