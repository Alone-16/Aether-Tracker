/**
 * d1/worker.js
 * Cloudflare Worker API for aether_tracker_db (similar to Aether Codex backend).
 *
 * Provides:
 *   - GET  /api/health
 *   - GET  /api/pulls?game=wuwa&limit=100
 *   - POST /api/pulls (batch upsert with conflict ignore)
 *   - GET  /api/stats?game=wuwa
 */

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;

    const corsHeaders = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type, Authorization",
    };

    if (request.method === "OPTIONS") {
      return new Response(null, { headers: corsHeaders });
    }

    // Health check
    if (path === "/api/health") {
      return Response.json({ status: "ok", service: "aether_tracker_d1" }, { headers: corsHeaders });
    }

    // GET /api/pulls?game=wuwa
    if (path === "/api/pulls" && request.method === "GET") {
      const game = url.searchParams.get("game") || "wuwa";
      const limit = Math.min(parseInt(url.searchParams.get("limit") || "100", 10), 1000);
      const offset = parseInt(url.searchParams.get("offset") || "0", 10);

      const { results } = await env.DB.prepare(
        "SELECT * FROM pulls WHERE game = ? ORDER BY ts_ms DESC LIMIT ? OFFSET ?"
      ).bind(game, limit, offset).all();

      const countResult = await env.DB.prepare(
        "SELECT COUNT(*) as total FROM pulls WHERE game = ?"
      ).bind(game).first();

      return Response.json({
        game,
        total: countResult?.total || 0,
        pulls: results || [],
      }, { headers: corsHeaders });
    }

    // POST /api/pulls (Batch ingestion from Aether Tracker)
    if (path === "/api/pulls" && request.method === "POST") {
      try {
        const body = await request.json();
        const records = Array.isArray(body) ? body : (body.pulls || []);

        if (!records.length) {
          return Response.json({ success: true, count: 0 }, { headers: corsHeaders });
        }

        const statements = records.map(p => {
          return env.DB.prepare(`
            INSERT OR IGNORE INTO pulls (
              game, account_key, source, endpoint, pool_type, banner_id, banner_name,
              dedup_key, ts_ms, item_id, item_name, item_type, rarity, is_free, kind, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
          `).bind(
            p.game || "wuwa",
            p.account_key || "default",
            p.source || "api",
            p.endpoint || "char",
            p.pool_type || "",
            p.banner_id || "",
            p.banner_name || "",
            p.dedup_key,
            p.ts_ms || 0,
            p.item_id || "",
            p.item_name || "",
            p.item_type || "character",
            p.rarity || 3,
            p.is_free ? 1 : 0,
            p.kind || "draw",
            p.raw_json || "{}"
          );
        });

        // D1 batch execution
        const batchResults = await env.DB.batch(statements);
        return Response.json({
          success: true,
          processed: statements.length,
        }, { headers: corsHeaders });
      } catch (err) {
        return Response.json({ error: err.message }, { status: 500, headers: corsHeaders });
      }
    }

    // GET /api/stats
    if (path === "/api/stats") {
      const game = url.searchParams.get("game") || "wuwa";
      const totalRow = await env.DB.prepare("SELECT COUNT(*) as total FROM pulls WHERE game = ?").bind(game).first();
      const topRow = await env.DB.prepare("SELECT COUNT(*) as top_count FROM pulls WHERE game = ? AND rarity >= 5").bind(game).first();

      return Response.json({
        game,
        total_pulls: totalRow?.total || 0,
        top_rarity_count: topRow?.top_count || 0,
      }, { headers: corsHeaders });
    }

    // ── Snapshots & Version History ──
    // GET /api/snapshots
    if (path === "/api/snapshots" && request.method === "GET") {
      try {
        const game = url.searchParams.get("game");
        let query = "SELECT id, snapshot_id, game, pull_count, created_at, reason FROM pulls_history_snapshots";
        let params = [];
        if (game && game !== "all") {
          query += " WHERE game = ? OR game = 'all'";
          params.push(game);
        }
        query += " ORDER BY id DESC LIMIT 50";
        const stmt = env.DB.prepare(query);
        const { results } = params.length ? await stmt.bind(...params).all() : await stmt.all();
        return Response.json({ success: true, snapshots: results || [] }, { headers: corsHeaders });
      } catch (err) {
        return Response.json({ success: false, error: err.message, snapshots: [] }, { status: 500, headers: corsHeaders });
      }
    }

    // GET /api/snapshots/detail?id=...
    if (path === "/api/snapshots/detail" && request.method === "GET") {
      try {
        const snapshotId = url.searchParams.get("id");
        if (!snapshotId) {
          return Response.json({ success: false, error: "Missing snapshot id" }, { status: 400, headers: corsHeaders });
        }
        const item = await env.DB.prepare(
          "SELECT * FROM pulls_history_snapshots WHERE snapshot_id = ?"
        ).bind(snapshotId).first();
        if (!item) {
          return Response.json({ success: false, error: "Snapshot not found" }, { status: 404, headers: corsHeaders });
        }
        return Response.json({ success: true, snapshot: item }, { headers: corsHeaders });
      } catch (err) {
        return Response.json({ success: false, error: err.message }, { status: 500, headers: corsHeaders });
      }
    }

    // POST /api/snapshots
    if (path === "/api/snapshots" && request.method === "POST") {
      try {
        const body = await request.json();
        const snapshotId = body.snapshot_id || `snap_${Date.now()}_${body.game || 'all'}`;
        const pullsJsonStr = typeof body.pulls_json === 'string' ? body.pulls_json : JSON.stringify(body.pulls || []);

        await env.DB.prepare(`
          INSERT OR REPLACE INTO pulls_history_snapshots (
            snapshot_id, game, pull_count, created_at, reason, pulls_json
          ) VALUES (?, ?, ?, ?, ?, ?)
        `).bind(
          snapshotId,
          body.game || "all",
          body.pull_count || 0,
          body.created_at || new Date().toISOString(),
          body.reason || "clear_history",
          pullsJsonStr
        ).run();

        return Response.json({ success: true, snapshot_id: snapshotId }, { headers: corsHeaders });
      } catch (err) {
        return Response.json({ success: false, error: err.message }, { status: 500, headers: corsHeaders });
      }
    }

    // DELETE /api/snapshots
    if (path === "/api/snapshots" && request.method === "DELETE") {
      try {
        const snapshotId = url.searchParams.get("id");
        if (snapshotId) {
          await env.DB.prepare("DELETE FROM pulls_history_snapshots WHERE snapshot_id = ?").bind(snapshotId).run();
        }
        return Response.json({ success: true }, { headers: corsHeaders });
      } catch (err) {
        return Response.json({ success: false, error: err.message }, { status: 500, headers: corsHeaders });
      }
    }

    return new Response("Not Found", { status: 404, headers: corsHeaders });
  }
};
