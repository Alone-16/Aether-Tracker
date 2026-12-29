/**
 * frontend/app.js
 * Aether Tracker — Local-only personal gacha tracker SPA.
 * No external dependencies, same-origin API only.
 * Supports: Arknights: Endfield, Wuthering Waves (matching WuWa Tracker)
 */

// ─── API Helpers ──────────────────────────────────────────────────
const API = {
  async get(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  async post(path, body = null) {
    const res = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : null,
    });
    if (!res.ok) {
      let errPayload = null;
      try {
        errPayload = await res.json();
      } catch (_) {
        const raw = await res.text();
        errPayload = { detail: raw };
      }
      const detail = errPayload?.detail;
      let errMsg = 'Request failed';
      if (typeof detail === 'string') {
        errMsg = detail;
      } else if (detail && typeof detail === 'object' && detail.message) {
        errMsg = detail.message;
      } else if (res.status === 409) {
        errMsg = 'already_running';
      }
      const err = new Error(errMsg);
      err.status = res.status;
      err.payload = errPayload;
      err.detail = detail;
      throw err;
    }
    return res.json();
  },
};

// ─── Toast Notifications ──────────────────────────────────────────
function toast(msg, type = 'info', duration = 3500, action = null) {
  const container = document.getElementById('toast-container');
  if (!container) return;
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const textSpan = document.createElement('span');
  textSpan.textContent = msg;
  el.appendChild(textSpan);

  if (action && action.label && action.onClick) {
    const btn = document.createElement('button');
    btn.textContent = action.label;
    btn.className = 'toast-action-btn';
    btn.onmouseover = () => { btn.style.background = 'rgba(255, 255, 255, 0.35)'; };
    btn.onmouseout = () => { btn.style.background = 'rgba(255, 255, 255, 0.2)'; };
    btn.onclick = (e) => {
      e.stopPropagation();
      el.remove();
      action.onClick();
    };
    el.appendChild(btn);
  }

  container.appendChild(el);
  setTimeout(() => el.remove(), duration);
}

// ─── Formatting Helpers ───────────────────────────────────────────
function fmtTs(tsMs) {
  if (!tsMs) return '—';
  const d = new Date(tsMs);
  const pad = n => String(n).padStart(2, '0');
  const year = d.getFullYear();
  const month = pad(d.getMonth() + 1);
  const day = pad(d.getDate());
  const hours = pad(d.getHours());
  const mins = pad(d.getMinutes());
  const secs = pad(d.getSeconds());
  return `${year}-${month}-${day} ${hours}:${mins}:${secs}`;
}

function fmtRelative(tsMs) {
  if (!tsMs) return 'Never';
  const diff = Date.now() - tsMs;
  if (diff < 60_000) return 'Just now';
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)}m ago`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)}h ago`;
  return `${Math.floor(diff / 86_400_000)}d ago`;
}

function rarityClass(rarity) {
  if (rarity === 6) return 'rarity-6';
  if (rarity === 5) return 'rarity-5';
  if (rarity === 4) return 'rarity-4';
  return '';
}

function rarityDotClass(rarity) {
  if (rarity === 6) return 'rarity-6-dot';
  if (rarity === 5) return 'rarity-5-dot';
  return 'rarity-4-dot';
}

function escHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function outcomeHtml(outcome) {
  const map = {
    won_5050:    '<span class="badge badge-won">Won 50/50</span>',
    lost_5050:   '<span class="badge badge-lost">Lost 50/50</span>',
    guaranteed:  '<span class="badge badge-guaranteed">Guaranteed</span>',
    unknown:     '<span class="badge badge-unknown">?</span>',
    'n/a':       '',
  };
  return map[outcome] || '';
}

// ─── Visual Glyphs & Color Profiles for Drops ─────────────────────
const ITEM_VISUALS = {
  // Arknights: Endfield
  'Lifeng': { bg: 'linear-gradient(135deg, #0284c7, #1e1b4b)', color: '#38bdf8', glyph: 'LF' },
  'Liino': { bg: 'linear-gradient(135deg, #d97706, #451a03)', color: '#fbbf24', glyph: 'LN' },
  'Ember': { bg: 'linear-gradient(135deg, #ea580c, #450a0a)', color: '#fb923c', glyph: 'EM' },
  'Typhoeus': { bg: 'linear-gradient(135deg, #7c3aed, #2e1065)', color: '#c084fc', glyph: 'TY' },
  'Ardelia': { bg: 'linear-gradient(135deg, #059669, #064e3b)', color: '#34d399', glyph: 'AR' },
  'Last Rite': { bg: 'linear-gradient(135deg, #e11d48, #4c0519)', color: '#fb7185', glyph: 'LR' },
  'Yvonne': { bg: 'linear-gradient(135deg, #8b5cf6, #312e81)', color: '#a78bfa', glyph: 'YV' },
  'Umbra of Frigid Eventide': { bg: 'linear-gradient(135deg, #0284c7, #0f172a)', color: '#38bdf8', glyph: 'UF' },
  'Bedazzling Night Debut': { bg: 'linear-gradient(135deg, #c026d3, #3b0764)', color: '#f472b6', glyph: 'BD' },
  'Valiant': { bg: 'linear-gradient(135deg, #d97706, #1c1917)', color: '#fbbf24', glyph: 'VA' },
  'Clannibal': { bg: 'linear-gradient(135deg, #dc2626, #18181b)', color: '#f87171', glyph: 'CL' },
  'Oblivion': { bg: 'linear-gradient(135deg, #4f46e5, #09090b)', color: '#818cf8', glyph: 'OB' },
  'Exemplar': { bg: 'linear-gradient(135deg, #b45309, #1c1917)', color: '#fcd34d', glyph: 'EX' },
  'Cosmic Voice': { bg: 'linear-gradient(135deg, #2563eb, #020617)', color: '#60a5fa', glyph: 'CV' },

  // Wuthering Waves Resonators
  'Chisa': { bg: 'linear-gradient(135deg, #0284c7, #0f172a)', color: '#38bdf8', glyph: 'CH' },
  'Jiyan': { bg: 'linear-gradient(135deg, #059669, #064e3b)', color: '#34d399', glyph: 'JY' },
  'Yinlin': { bg: 'linear-gradient(135deg, #7c3aed, #2e1065)', color: '#c084fc', glyph: 'YL' },
  'Jinhsi': { bg: 'linear-gradient(135deg, #d97706, #451a03)', color: '#fbbf24', glyph: 'JH' },
  'Changli': { bg: 'linear-gradient(135deg, #ea580c, #450a0a)', color: '#fb923c', glyph: 'CL' },
  'Xiangli Yao': { bg: 'linear-gradient(135deg, #4f46e5, #18181b)', color: '#818cf8', glyph: 'XY' },
  'Shorekeeper': { bg: 'linear-gradient(135deg, #0284c7, #1e1b4b)', color: '#38bdf8', glyph: 'SK' },
  'Camellya': { bg: 'linear-gradient(135deg, #db2777, #500724)', color: '#f472b6', glyph: 'CM' },
  'Carlotta': { bg: 'linear-gradient(135deg, #0891b2, #164e63)', color: '#22d3ee', glyph: 'CA' },
  'Brant': { bg: 'linear-gradient(135deg, #ca8a04, #1c1917)', color: '#facc15', glyph: 'BR' },
  'Phoebe': { bg: 'linear-gradient(135deg, #e11d48, #3b0764)', color: '#fb7185', glyph: 'PH' },
  'Zani': { bg: 'linear-gradient(135deg, #059669, #064e3b)', color: '#34d399', glyph: 'ZN' },
  'Roccia': { bg: 'linear-gradient(135deg, #7c3aed, #1e1b4b)', color: '#c084fc', glyph: 'RC' },
  'Cantarella': { bg: 'linear-gradient(135deg, #9333ea, #3b0764)', color: '#e879f9', glyph: 'CT' },
  'Calcharo': { bg: 'linear-gradient(135deg, #475569, #0f172a)', color: '#94a3b8', glyph: 'CC' },
  'Verina': { bg: 'linear-gradient(135deg, #65a30d, #14532d)', color: '#a3e635', glyph: 'VR' },
  'Encore': { bg: 'linear-gradient(135deg, #db2777, #500724)', color: '#f472b6', glyph: 'EN' },
  'Jianxin': { bg: 'linear-gradient(135deg, #0d9488, #134e4a)', color: '#2dd4bf', glyph: 'JX' },
  'Lingyang': { bg: 'linear-gradient(135deg, #d97706, #451a03)', color: '#fbbf24', glyph: 'LY' },
  'Lucy': { bg: 'linear-gradient(135deg, #e11d48, #3b0764)', color: '#fb7185', glyph: 'LU' },
  'Rebecca': { bg: 'linear-gradient(135deg, #059669, #064e3b)', color: '#34d399', glyph: 'RB' },

  // Wuthering Waves Weapons
  'Verdant Summit': { bg: 'linear-gradient(135deg, #0f766e, #042f2e)', color: '#2dd4bf', glyph: 'VS' },
  'Stringmaster': { bg: 'linear-gradient(135deg, #7e22ce, #2e1065)', color: '#c084fc', glyph: 'SM' },
  'Ages of Harvest': { bg: 'linear-gradient(135deg, #ca8a04, #422006)', color: '#facc15', glyph: 'AH' },
  'Blazing Brilliance': { bg: 'linear-gradient(135deg, #c2410c, #450a0a)', color: '#fb923c', glyph: 'BB' },
  'Emerald of Genesis': { bg: 'linear-gradient(135deg, #047857, #064e3b)', color: '#34d399', glyph: 'EG' },
  'Lustrous Razor': { bg: 'linear-gradient(135deg, #b45309, #1c1917)', color: '#fcd34d', glyph: 'LR' },
  'Static Mist': { bg: 'linear-gradient(135deg, #0284c7, #0f172a)', color: '#38bdf8', glyph: 'SM' },
  'Abyss Surges': { bg: 'linear-gradient(135deg, #4f46e5, #09090b)', color: '#818cf8', glyph: 'AS' },
  'Cosmic Ripples': { bg: 'linear-gradient(135deg, #2563eb, #020617)', color: '#60a5fa', glyph: 'CR' },
  'Blooming Jadehaven': { bg: 'linear-gradient(135deg, #059669, #064e3b)', color: '#34d399', glyph: 'BJ' },
  'Stellar Symphony': { bg: 'linear-gradient(135deg, #7c3aed, #1e1b4b)', color: '#c084fc', glyph: 'SS' },
  'Spectral Trigger': { bg: 'linear-gradient(135deg, #0284c7, #0f172a)', color: '#38bdf8', glyph: 'ST' },
  'Skull Thresher': { bg: 'linear-gradient(135deg, #7c3aed, #1e1b4b)', color: '#c084fc', glyph: 'ST' },

  // Neverness to Everness
  'Akekuri': { bg: 'linear-gradient(135deg, #e11d48, #4c0519)', color: '#fb7185', glyph: 'AK' },
  'Nanally': { bg: 'linear-gradient(135deg, #7c3aed, #2e1065)', color: '#c084fc', glyph: 'NN' },
  'Sakishima': { bg: 'linear-gradient(135deg, #0284c7, #0f172a)', color: '#38bdf8', glyph: 'SK' },
  'Mint': { bg: 'linear-gradient(135deg, #059669, #064e3b)', color: '#34d399', glyph: 'MN' },
  'Lacrimosa': { bg: 'linear-gradient(135deg, #d97706, #451a03)', color: '#fbbf24', glyph: 'LC' },
  'Tri-Phase Arc': { bg: 'linear-gradient(135deg, #4f46e5, #18181b)', color: '#818cf8', glyph: 'TP' },
  'Urban Energy Core': { bg: 'linear-gradient(135deg, #0891b2, #164e63)', color: '#22d3ee', glyph: 'UE' },
  'Esper Induction Coil': { bg: 'linear-gradient(135deg, #ca8a04, #1c1917)', color: '#facc15', glyph: 'EI' },
  'Watch Your Heads!': { bg: 'linear-gradient(135deg, #7c3aed, #1e1b4b)', color: '#c084fc', glyph: 'WH' },
  'First Step to Success': { bg: 'linear-gradient(135deg, #0284c7, #0f172a)', color: '#38bdf8', glyph: 'FS' },
  'Umbrella': { bg: 'linear-gradient(135deg, #7c3aed, #1e1b4b)', color: '#c084fc', glyph: '☂️' },
  'Dangerous Game': { bg: 'linear-gradient(135deg, #0284c7, #0f172a)', color: '#38bdf8', glyph: 'DG' },
  'Lost Piece': { bg: 'linear-gradient(135deg, #9333ea, #3b0764)', color: '#e879f9', glyph: '📦' },
  'Orchid Breeze': { bg: 'linear-gradient(135deg, #0284c7, #1e3a8a)', color: '#38bdf8', glyph: '🪂' },
  'Edgar': { bg: 'linear-gradient(135deg, #7c3aed, #1e1b4b)', color: '#c084fc', glyph: 'ED' },
  'Dimensional Supply Pack': { bg: 'linear-gradient(135deg, #ca8a04, #422006)', color: '#facc15', glyph: '🎁' },
};

function getItemVisual(name) {
  if (ITEM_VISUALS[name]) return ITEM_VISUALS[name];
  const words = (name || '??').split(' ');
  const initials = words.length > 1
    ? (words[0][0] + words[1][0]).toUpperCase()
    : (name || '??').slice(0, 2).toUpperCase();
  return {
    bg: 'linear-gradient(135deg, #374151, #111827)',
    color: '#94a3b8',
    glyph: initials || '◈'
  };
}

function getAvatarSrc(gameId, itemName) {
  if (!itemName) return '';
  if (gameId === 'wuwa') {
    const slug = itemName.toLowerCase().replace(/['"’]/g, '').trim().replace(/[\s\-:]+/g, '_');
    return `assets/avatars/wuwa/${encodeURIComponent(slug)}.png`;
  }
  const cleanName = itemName.replace(/^(?:Character|Arc|Weapon|Glider|Item|Gift|Motive)\s*[-:]\s*/i, '').trim();
  const safeName = cleanName.replace(/[:\/\\?*|"<>]/g, '_');
  const ext = gameId === 'silver_palace' ? 'webp' : 'png';
  return `assets/avatars/${gameId}/${encodeURIComponent(safeName)}.${ext}`;
}

// ─── State Management ─────────────────────────────────────────────
let _activeView = 'dashboard';
let _pollTimer = null;
let _selectedJsonFile = null;

// Dashboard Command Center State
let _dashboardDataCache = null;
let _dashFeedFilter = 'all';
let _dashLookupGameFilter = 'all';
let _dashSearchDebounceTimer = null;
let _dashCachedPullsForSearch = [];

// Endfield State
let _currentTab = null;
let _currentBanner = null;
let _currentPage = { offset: 0, limit: 25 };
let _groupsCache = null;
let _statsCache = null;
let _rawHistoryCache = [];
let _historySearchQuery = '';
let _dropFilterRarity = 6;
let _dropGalleryPage = 0;
const DROP_GALLERY_PAGE_SIZE = 40;
let _currentHardPity = 80;

// Wuthering Waves State
let _wuwaCurrentTab = null;
let _wuwaCurrentBanner = null;
let _wuwaCurrentPage = { offset: 0, limit: 25 };
let _wuwaGroupsCache = null;
let _wuwaStatsCache = null;
let _wuwaRawHistoryCache = [];
let _wuwaHistorySearchQuery = '';
let _wuwaDropFilterRarity = 5;
let _wuwaDropGalleryPage = 0;
const WUWA_DROP_PAGE_SIZE = 40;
let _wuwaCurrentHardPity = 80;

// Neverness to Everness State
let _nteCurrentTab = null;
let _nteCurrentBanner = null;
let _nteCurrentPage = { offset: 0, limit: 25 };
let _nteGroupsCache = null;
let _nteStatsCache = null;
let _nteRawHistoryCache = [];
let _nteHistorySearchQuery = '';
let _nteItemTypeFilter = 'all';
let _nteDropFilterRarity = 5;
let _nteDropGalleryPage = 0;
const NTE_DROP_PAGE_SIZE = 40;
let _nteCurrentHardPity = 90;

// Silver Palace State
let _spCurrentTab = null;
let _spCurrentBanner = null;
let _spCurrentPage = { offset: 0, limit: 25 };
let _spGroupsCache = null;
let _spStatsCache = null;
let _spRawHistoryCache = [];
let _spHistorySearchQuery = '';
let _spItemTypeFilter = 'all';
let _spDropFilterRarity = 5;
let _spDropGalleryPage = 0;
const SP_DROP_PAGE_SIZE = 40;
let _spCurrentHardPity = 80;
let _spCatalogCache = null;
let _spCharMap = {};
let _spMotiveMap = {};

// Vision AI & Screenshot Review State
let _selectedScreenshotFile = null;
let _selectedScreenshotBase64 = null;
let _extractedPullsCache = [];
let _activeAiProvider = 'gemini';
let _activeAiModel = 'gemini-3-flash-preview';
let _aiConfigCache = null;

// ─── Dynamic Tab Favicon & Title ─────────────────────────────────
function updateDynamicFavicon(viewId) {
  let faviconHref = 'favicon.svg';
  let faviconType = 'image/svg+xml';
  let title = 'Aether Tracker';

  if (viewId === 'wuwa') {
    faviconHref = 'assets/icons/wuwa.webp';
    faviconType = 'image/webp';
    title = 'Wuthering Waves — Aether Tracker';
  } else if (viewId === 'endfield') {
    faviconHref = 'assets/icons/endfield.webp';
    faviconType = 'image/webp';
    title = 'Arknights: Endfield — Aether Tracker';
  } else if (viewId === 'nte') {
    faviconHref = 'assets/icons/nte.webp';
    faviconType = 'image/webp';
    title = 'Neverness to Everness — Aether Tracker';
  } else if (viewId === 'silver_palace') {
    faviconHref = 'assets/icons/silver_palace.webp?v=fandom';
    faviconType = 'image/webp';
    title = 'Silver Palace — Aether Tracker';
  } else {
    faviconHref = 'favicon.svg';
    faviconType = 'image/svg+xml';
    title = 'Aether Tracker';
  }

  document.title = title;
  const existing = document.getElementById('dynamic-favicon') || document.querySelector("link[rel~='icon']");
  if (existing && existing.getAttribute('href') === faviconHref && existing.getAttribute('type') === faviconType) {
    return;
  }
  const link = document.createElement('link');
  link.id = 'dynamic-favicon';
  link.rel = 'icon';
  link.type = faviconType;
  link.href = faviconHref;
  if (existing) {
    existing.replaceWith(link);
  } else {
    document.head.appendChild(link);
  }
}

// ─── Logo Click Handler (Expand if collapsed, navigate if expanded) ──
function handleBrandLogoClick() {
  const sidebar = document.getElementById('sidebar');
  if (window.innerWidth > 640 && sidebar && sidebar.classList.contains('collapsed')) {
    toggleSidebarCollapse();
  } else {
    navigateTo('dashboard');
    if (window.innerWidth <= 640) closeMobileDrawer(false);
  }
}
window.handleBrandLogoClick = handleBrandLogoClick;

// ─── Navigation ───────────────────────────────────────────────────
function navigateTo(viewId) {
  _activeView = viewId;
  updateDynamicFavicon(viewId);

  if (window.innerWidth <= 640) {
    closeMobileDrawer(false);
  }

  // Update sidebar active button
  const views = ['dashboard', 'wuwa', 'endfield', 'nte', 'silver_palace'];
  views.forEach(v => {
    const navBtn = document.getElementById(`nav-item-${v}`);
    if (navBtn) {
      const isActive = v === viewId;
      navBtn.classList.toggle('active', isActive);
      if (isActive) {
        navBtn.setAttribute('aria-current', 'page');
      } else {
        navBtn.removeAttribute('aria-current');
      }
    }

    const panel = document.getElementById(`view-${v}`);
    if (panel) {
      if (v === viewId) {
        panel.style.display = 'block';
        panel.classList.add('active');
      } else {
        panel.style.display = 'none';
        panel.classList.remove('active');
      }
    }
  });

  // Update Breadcrumbs
  const breadcrumbCurrent = document.getElementById('breadcrumb-current');
  const breadcrumbItem = document.querySelector('.breadcrumb-item');

  if (viewId === 'dashboard') {
    if (breadcrumbItem) breadcrumbItem.textContent = 'Overview';
    if (breadcrumbCurrent) breadcrumbCurrent.textContent = 'Dashboard';
    loadDashboardFullView();
  } else if (viewId === 'wuwa') {
    if (breadcrumbItem) breadcrumbItem.textContent = 'Games';
    if (breadcrumbCurrent) breadcrumbCurrent.textContent = 'Wuthering Waves';
    loadWuwaFullView();
  } else if (viewId === 'endfield') {
    if (breadcrumbItem) breadcrumbItem.textContent = 'Games';
    if (breadcrumbCurrent) breadcrumbCurrent.textContent = 'Arknights: Endfield';
    loadEndfieldFullView();
  } else if (viewId === 'nte') {
    if (breadcrumbItem) breadcrumbItem.textContent = 'Games';
    if (breadcrumbCurrent) breadcrumbCurrent.textContent = 'Neverness to Everness';
    loadNteFullView();
  } else if (viewId === 'silver_palace') {
    if (breadcrumbItem) breadcrumbItem.textContent = 'Games';
    if (breadcrumbCurrent) breadcrumbCurrent.textContent = 'Silver Palace';
    loadSilverPalaceFullView();
  }
}


// ═══════════════════════════════════════════════════════════════════
// ─── Command Center Dashboard ─────────────────────────────────────
// ═══════════════════════════════════════════════════════════════════

async function loadDashboardFullView(forceRefresh = false) {
  updateTopBarStats();

  if (_dashboardDataCache && !forceRefresh) {
    renderDashboardUI(_dashboardDataCache);
  }

  try {
    let data = null;
    try {
      data = await API.get('/api/dashboard');
    } catch (e) {
      // Fallback: calculate client-side if server not restarted
      data = await computeDashboardDataClientSide();
    }

    if (data) {
      _dashboardDataCache = data;
      renderDashboardUI(data);
    }
  } catch (err) {
    console.error('Failed to load dashboard:', err);
    toast('Error loading dashboard: ' + err.message, 'error');
  }
}

async function computeDashboardDataClientSide() {
  const games = await API.get('/api/games');
  const plugins = games || [];

  let totalPulls = 0;
  let totalTop = 0;
  let totalSecond = 0;
  const allTopPities = [];
  let allWon5050 = 0;
  let allLost5050 = 0;
  const gamesData = [];
  const allRecentDrops = [];
  const closestGroups = [];
  const currencies = [];

  for (const g of plugins) {
    if (!g.enabled) continue;
    let stats = null;
    try {
      stats = await API.get(`/api/games/${g.id}/stats`);
    } catch (_) {
      stats = {};
    }
    const luck = stats?.luck_rating || {};
    const tPulls = luck.total_pulls || g.total_pulls || 0;
    const tTop = luck.top_pulls_count || g.top_rarity_count || 0;
    const tSecond = luck.second_pulls_count || 0;
    const curName = luck.currency_name || (g.id === 'wuwa' ? 'Astrite' : (g.id === 'endfield' ? 'Oroberyl' : (g.id === 'silver_palace' ? 'Reactor Crystal' : 'Anulith')));
    const curAmount = luck.total_currency_equiv || (tPulls * 160);

    totalPulls += tPulls;
    totalTop += tTop;
    totalSecond += tSecond;
    currencies.push({
      game_id: g.id,
      game_name: g.name,
      currency_name: curName,
      amount: curAmount,
    });

    const gameGroups = [];
    (stats?.groups || []).forEach(grp => {
      const hp = grp.hard_pity || 80;
      const cp = grp.current_pity || 0;
      const tp = grp.total_pulls || 0;
      const pct = hp > 0 ? Math.round((cp / hp) * 1000) / 10 : 0;
      const w50 = grp.fifty_fifty_won || 0;
      const l50 = grp.fifty_fifty_lost || 0;
      allWon5050 += w50;
      allLost5050 += l50;

      const groupInfo = {
        id: grp.group_id || grp.id,
        label: grp.group_label || grp.label,
        current_pity: cp,
        hard_pity: hp,
        soft_pity_start: grp.soft_pity_start,
        total_pulls: tp,
        top_rarity_count: grp.top_rarity_count || 0,
        guaranteed_next: grp.guaranteed_next || false,
        pity_percentage: pct,
        pulls_left: Math.max(0, hp - cp),
      };
      gameGroups.push(groupInfo);

      if (tp > 0 || cp > 0) {
        closestGroups.push({
          game_id: g.id,
          game_name: g.name,
          group_id: groupInfo.id,
          group_label: groupInfo.label,
          current_pity: cp,
          hard_pity: hp,
          soft_pity_start: grp.soft_pity_start,
          pity_percentage: pct,
          pulls_left: Math.max(0, hp - cp),
          guaranteed_next: groupInfo.guaranteed_next,
          total_pulls: tp,
        });
      }
    });

    const gameTopDrops = [];
    (stats?.recent_drops || []).forEach(d => {
      if (d.is_top) {
        gameTopDrops.push(d);
        allRecentDrops.push({ ...d, game_id: g.id, game_name: g.name });
        if (typeof d.pity === 'number') {
          allTopPities.push(d.pity);
        }
      }
    });

    gamesData.push({
      id: g.id,
      name: g.name,
      enabled: g.enabled,
      top_rarity: stats?.top_rarity || (g.id === 'endfield' ? 6 : 5),
      currency_name: curName,
      currency_equiv: curAmount,
      total_pulls: tPulls,
      top_rarity_count: tTop,
      second_rarity_count: tSecond,
      avg_pity: luck.avg_featured_pity || 0,
      fifty_fifty_won_pct: luck.fifty_fifty_won_pct,
      groups: gameGroups,
      recent_top_drops: gameTopDrops.slice(0, 6),
      item_breakdown: stats?.item_breakdown || {},
      arsenal_tickets: stats?.arsenal_tickets,
      last_refreshed: g.last_refreshed,
      last_refresh_status: g.last_refresh_status,
      is_running: g.is_running,
      game_running: g.game_running,
      running_processes: g.running_processes || [],
    });
  }

  allRecentDrops.sort((a, b) => (b.ts_ms || 0) - (a.ts_ms || 0));
  closestGroups.sort((a, b) => b.pity_percentage - a.pity_percentage);

  const decided5050 = allWon5050 + allLost5050;
  const overall5050Pct = decided5050 > 0 ? Math.round((allWon5050 / decided5050) * 1000) / 10 : null;
  const overallAvgPity = allTopPities.length > 0 ? Math.round((allTopPities.reduce((a, b) => a + b, 0) / allTopPities.length) * 10) / 10 : 0;

  return {
    summary: {
      total_pulls: totalPulls,
      total_top_pulls: totalTop,
      total_second_pulls: totalSecond,
      overall_top_rate_pct: totalPulls > 0 ? Math.round((totalTop / totalPulls) * 10000) / 100 : 0,
      overall_avg_pity: overallAvgPity,
      overall_fifty_fifty_pct: overall5050Pct,
      fifty_fifty_won: allWon5050,
      fifty_fifty_lost: allLost5050,
      currencies,
      tracked_games_count: gamesData.length,
    },
    games: gamesData,
    closest_pity_groups: closestGroups.slice(0, 8),
    recent_drops_feed: allRecentDrops.slice(0, 15),
  };
}

function renderDashboardUI(data) {
  if (!data) return;

  // 1. Master Metrics
  renderDashboardMasterMetrics(data);

  // 2. Pity Radar
  renderDashboardRadar(data);

  // 3. Ecosystem Game Cards
  renderDashboardGameCards(data);

  // 4. Recent Drops Feed
  renderDashboardRecentFeed(data);

  // 5. Global Quick Lookup
  initDashboardQuickLookup(data);
}

function renderDashboardMasterMetrics(data) {
  const sum = data.summary || {};
  const games = data.games || [];

  // Total Pulls
  const totalPullsEl = document.getElementById('dash-ov-total-pulls');
  if (totalPullsEl) totalPullsEl.textContent = (sum.total_pulls || 0).toLocaleString();

  const pullsBreakdownEl = document.getElementById('dash-ov-pulls-breakdown');
  if (pullsBreakdownEl) {
    const wuwaG = games.find(g => g.id === 'wuwa');
    const endfieldG = games.find(g => g.id === 'endfield');
    const nteG = games.find(g => g.id === 'nte');
    const spG = games.find(g => g.id === 'silver_palace');

    pullsBreakdownEl.innerHTML = `
      <span class="dash-pill-chip" title="Wuthering Waves">WW ${(wuwaG?.total_pulls || 0).toLocaleString()}</span>
      <span class="dash-pill-chip" title="Arknights: Endfield">AE ${(endfieldG?.total_pulls || 0).toLocaleString()}</span>
      <span class="dash-pill-chip" title="Neverness to Everness">NTE ${(nteG?.total_pulls || 0).toLocaleString()}</span>
      <span class="dash-pill-chip" title="Silver Palace">SP ${(spG?.total_pulls || 0).toLocaleString()}</span>
    `;
  }

  // Currency Breakdown
  const curValEl = document.getElementById('dash-ov-total-currency');
  const curBreakdownEl = document.getElementById('dash-ov-currency-breakdown');
  if (curValEl) {
    const totalCurrencySum = (sum.currencies || []).reduce((acc, c) => acc + (c.amount || 0), 0);
    curValEl.textContent = totalCurrencySum.toLocaleString();
  }
  if (curBreakdownEl) {
    const names = (sum.currencies || []).map(c => escHtml(c.currency_name)).join(' · ');
    curBreakdownEl.innerHTML = `<span class="dash-pill-chip">${names || 'Astrite · Oroberyl · Anulith · Crystal'}</span>`;
  }

  // Top-Tier Drops
  const topPullsEl = document.getElementById('dash-ov-top-pulls');
  const topRateEl = document.getElementById('dash-ov-top-rate');
  const topBreakdownEl = document.getElementById('dash-ov-top-breakdown');
  if (topPullsEl) topPullsEl.textContent = (sum.total_top_pulls || 0).toLocaleString();
  if (topRateEl) topRateEl.textContent = `${sum.overall_top_rate_pct || 0}%`;
  if (topBreakdownEl) {
    const wuwaG = games.find(g => g.id === 'wuwa');
    const endfieldG = games.find(g => g.id === 'endfield');
    const nteG = games.find(g => g.id === 'nte');
    const spG = games.find(g => g.id === 'silver_palace');
    topBreakdownEl.innerHTML = `
      <span class="dash-pill-chip chip-gold">5★: ${(wuwaG?.top_rarity_count || 0) + (spG?.top_rarity_count || 0)}</span>
      <span class="dash-pill-chip chip-gold">6★: ${endfieldG?.top_rarity_count || 0}</span>
      <span class="dash-pill-chip chip-gold">S-Rank: ${nteG?.top_rarity_count || 0}</span>
    `;
  }

  // Cross-Game Fortune (Avg Pity & 50/50)
  const avgPityEl = document.getElementById('dash-ov-avg-pity');
  const win5050El = document.getElementById('dash-ov-5050-rate');
  const luckTextEl = document.getElementById('dash-ov-luck-text');
  if (avgPityEl) avgPityEl.textContent = `${sum.overall_avg_pity || '—'}`;
  if (win5050El) win5050El.textContent = sum.overall_fifty_fifty_pct !== null && sum.overall_fifty_fifty_pct !== undefined ? `${sum.overall_fifty_fifty_pct}%` : '—';
  if (luckTextEl) {
    const avg = sum.overall_avg_pity || 0;
    if (avg > 0 && avg <= 48) {
      luckTextEl.className = 'badge badge-luck-good';
      luckTextEl.textContent = 'Fortune: Favorable';
    } else if (avg > 0 && avg <= 60) {
      luckTextEl.className = 'badge badge-luck-good';
      luckTextEl.textContent = 'Fortune: Balanced';
    } else {
      luckTextEl.className = 'badge badge-luck-good';
      luckTextEl.textContent = 'Active Tracking';
    }
  }

  // Process Running Check
  const runningBadge = document.getElementById('dashboard-running-badge');
  if (runningBadge) {
    const anyRunning = !isCloudReadOnly() ? games.find(g => g.game_running) : null;
    if (anyRunning) {
      runningBadge.style.display = 'inline-flex';
      runningBadge.textContent = `${anyRunning.name} Running`;
      runningBadge.onclick = () => openGameRunningModal(anyRunning.id);
    } else {
      runningBadge.style.display = 'none';
      runningBadge.onclick = null;
    }
  }
}

function renderDashboardRadar(data) {
  const container = document.getElementById('dash-radar-grid');
  if (!container) return;

  const groups = (data.closest_pity_groups || []).slice(0, 5);
  if (groups.length === 0) {
    container.innerHTML = `<div class="dash-radar-loading">No banner convene history recorded yet.</div>`;
    return;
  }

  container.innerHTML = groups.map(g => {
    const shortGame = g.game_id === 'wuwa' ? 'WuWa' : (g.game_id === 'endfield' ? 'Endfield' : (g.game_id === 'silver_palace' ? 'Silver Palace' : 'NTE'));
    const pct = g.pity_percentage || 0;
    const fillWidth = Math.min(100, Math.max(4, pct));
    let note = `${g.pulls_left} to guarantee`;
    if (g.guaranteed_next) note = 'Guaranteed Featured';
    else if (g.game_id === 'nte' && g.group_id === 'limited_char') note = '100% Featured';
    else if (g.soft_pity_start && g.current_pity < g.soft_pity_start) note = `${g.soft_pity_start - g.current_pity} to soft pity`;

    return `
      <button type="button" class="dash-radar-card" onclick="navigateTo('${g.game_id}')" title="Open ${escHtml(g.game_name)}">
        <div class="dash-radar-top">
          <span class="dash-radar-game">${shortGame}</span>
          <span class="dash-radar-ratio">${g.current_pity}/${g.hard_pity}</span>
        </div>
        <div class="dash-radar-banner-name">${escHtml(g.group_label)}</div>
        <div class="dash-radar-bar-track">
          <div class="dash-radar-bar-fill" style="width:${fillWidth}%;"></div>
        </div>
        <div class="dash-radar-note">${escHtml(note)}</div>
      </button>
    `;
  }).join('');
}

function renderDashboardGameCards(data) {
  const container = document.getElementById('dash-games-cards-grid');
  if (!container) return;

  const games = data.games || [];
  if (games.length === 0) {
    container.innerHTML = `<div class="dash-empty-feed">No games discovered.</div>`;
    return;
  }

  container.innerHTML = games.map(g => {
    const shortCode = g.id === 'wuwa' ? 'WW' : (g.id === 'endfield' ? 'AE' : (g.id === 'silver_palace' ? 'SP' : 'NTE'));
    const runningPill = (!isCloudReadOnly() && g.game_running)
      ? `<span class="badge badge-running" onclick="event.stopPropagation();openGameRunningModal('${g.id}')">Running</span>`
      : '';
    const win5050 = g.fifty_fifty_won_pct !== null && g.fifty_fifty_won_pct !== undefined
      ? `${g.fifty_fifty_won_pct}%`
      : (g.id === 'nte' ? '100%' : '—');
    const topRate = g.total_pulls > 0 ? `${((g.top_rarity_count / g.total_pulls) * 100).toFixed(2)}%` : '0%';

    return `
      <div class="dash-game-card" onclick="navigateTo('${g.id}')">
        <div class="dash-game-card-head">
          <div class="dash-game-card-brand">
            <span class="dash-game-card-icon"><span class="game-monogram-badge" style="font-size:11px;">${shortCode}</span></span>
            <div>
              <div class="dash-game-card-title">${escHtml(g.name)}</div>
              <div class="dash-game-card-sub">${escHtml(g.currency_name || '')}</div>
            </div>
          </div>
          ${runningPill}
        </div>
        <div class="dash-game-stats-grid">
          <div class="dash-game-stat-box">
            <span class="box-lbl">Pulls</span>
            <span class="box-val">${(g.total_pulls || 0).toLocaleString()}</span>
          </div>
          <div class="dash-game-stat-box">
            <span class="box-lbl">Top Rate</span>
            <span class="box-val" style="color:var(--gold);">${topRate}</span>
          </div>
          <div class="dash-game-stat-box">
            <span class="box-lbl">50/50</span>
            <span class="box-val">${win5050}</span>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

function renderDashboardRecentFeed(data) {
  const container = document.getElementById('dash-feed-list');
  if (!container) return;

  const drops = data.recent_drops_feed || [];
  const filtered = _dashFeedFilter === 'all'
    ? drops
    : drops.filter(d => d.game_id === _dashFeedFilter);

  // Update tabs active state
  ['all', 'wuwa', 'endfield', 'nte', 'silver_palace'].forEach(tab => {
    const btn = document.getElementById(`dash-feed-tab-${tab}`);
    if (btn) btn.classList.toggle('active', tab === _dashFeedFilter);
  });

  if (filtered.length === 0) {
    container.innerHTML = `<div class="dash-empty-feed">No recent drops for this filter.</div>`;
    return;
  }

  container.innerHTML = filtered.slice(0, 10).map(d => {
    const pity = d.pity || 1;
    const gameName = d.game_name || d.game_id.toUpperCase();
    let outcomeLabel = '';
    if (d.outcome === 'won_5050') outcomeLabel = '<span class="min-outcome-ok">Won 50/50</span>';
    else if (d.outcome === 'guaranteed') outcomeLabel = '<span class="min-outcome-ok">Guaranteed</span>';
    else if (d.outcome === 'lost_5050') outcomeLabel = '<span style="color:var(--danger)">Lost 50/50</span>';
    else if (d.is_featured) outcomeLabel = '<span class="min-outcome-ok">Featured</span>';

    return `
      <div class="dash-feed-item" onclick="navigateTo('${d.game_id}')" style="cursor:pointer;">
        <div class="dash-feed-item-left" style="min-width:0;">
          <span class="min-rarity-pill">${d.rarity || 5}★</span>
          <div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
            <span class="dash-feed-name">${escHtml(d.item_name)}</span>
            <span style="color:var(--muted);"> · ${escHtml(gameName)}</span>
          </div>
        </div>
        <div class="dash-feed-item-right">
          ${outcomeLabel}
          <span class="dash-feed-pity-badge">Pity ${pity}</span>
        </div>
      </div>
    `;
  }).join('');
}

function filterDashFeed(gameId) {
  _dashFeedFilter = gameId;
  if (_dashboardDataCache) {
    renderDashboardRecentFeed(_dashboardDataCache);
  }
}

// ─── Global Quick Item & Banner Lookup ────────────────────────────
function initDashboardQuickLookup(data) {
  const input = document.getElementById('dash-search-input');
  if (input && input.value.trim()) {
    onDashSearchInput(input.value);
  } else {
    renderDashSearchSampleResults(data);
  }
}

function renderDashSearchSampleResults(data) {
  const container = document.getElementById('dash-lookup-results');
  if (!container) return;

  const drops = (data?.recent_drops_feed || []).slice(0, 5);
  if (drops.length === 0) {
    container.innerHTML = `<div class="dash-lookup-hint">Start typing above to quickly locate any pulled item across all games.</div>`;
    return;
  }

  container.innerHTML = drops.map(d => renderSingleLookupRow(d)).join('');
}

function renderSingleLookupRow(item) {
  const gid = item.game_id || item.game || 'wuwa';
  const r = item.rarity || 0;
  const rColor = r >= 5 ? 'var(--gold)' : 'var(--purple)';
  const metaRight = `${r ? r + '★' : ''}${r && item.pity ? ' · ' : ''}${item.pity ? 'Pity ' + item.pity : ''}`;

  return `
    <div class="dash-lookup-item" onclick="navigateTo('${gid}')" style="cursor:pointer;">
      <div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
        <span class="dash-lookup-name">${escHtml(item.item_name || 'Unknown')}</span>
        <span style="color:var(--muted);"> · ${escHtml(item.banner_name || '')}</span>
      </div>
      <span style="font-family:ui-monospace,monospace;font-variant-numeric:tabular-nums;color:${rColor};flex-shrink:0;">${metaRight}</span>
    </div>
  `;
}

function setDashLookupGameFilter(gameId) {
  _dashLookupGameFilter = gameId;
  ['all', 'wuwa', 'endfield', 'nte', 'silver_palace'].forEach(g => {
    const chip = document.getElementById(`dash-filter-game-${g}`);
    if (chip) chip.classList.toggle('active', g === gameId);
  });
  const input = document.getElementById('dash-search-input');
  onDashSearchInput(input ? input.value : '');
}

function onDashSearchInput(query) {
  const clearBtn = document.getElementById('dash-search-clear-btn');
  if (clearBtn) {
    clearBtn.style.display = query.trim() ? 'block' : 'none';
  }

  clearTimeout(_dashSearchDebounceTimer);
  _dashSearchDebounceTimer = setTimeout(() => {
    executeDashSearch(query.trim(), _dashLookupGameFilter);
  }, 180);
}

async function executeDashSearch(query, gameFilter) {
  const container = document.getElementById('dash-lookup-results');
  if (!container) return;

  if (!query) {
    renderDashSearchSampleResults(_dashboardDataCache);
    return;
  }

  container.innerHTML = `<div style="text-align:center;padding:20px;color:var(--text-muted);font-size:0.82rem;">Searching across pull records...</div>`;

  try {
    let results = [];
    try {
      const url = `/api/search?q=${encodeURIComponent(query)}${gameFilter !== 'all' ? '&game=' + gameFilter : ''}`;
      results = await API.get(url);
    } catch (_) {
      // Fallback: search client side using cached data
      results = searchClientSideCachedPulls(query, gameFilter);
    }

    if (!results || results.length === 0) {
      container.innerHTML = `<div class="dash-lookup-hint">No items found matching "${escHtml(query)}" in ${gameFilter === 'all' ? 'any game' : gameFilter}.</div>`;
      return;
    }

    container.innerHTML = `
      <div style="font-size:0.74rem;color:var(--text-muted);margin-bottom:6px;padding:0 4px;">Found ${results.length} record(s):</div>
      ${results.map(r => renderSingleLookupRow({
        game_id: r.game,
        item_name: r.item_name,
        rarity: r.rarity,
        banner_name: r.banner_name,
        ts_ms: r.ts_ms,
      })).join('')}
    `;
  } catch (err) {
    container.innerHTML = `<div class="dash-lookup-hint" style="color:#f43f5e;">Search error: ${escHtml(err.message)}</div>`;
  }
}

function searchClientSideCachedPulls(query, gameFilter) {
  const q = query.toLowerCase();
  const allDrops = _dashboardDataCache?.recent_drops_feed || [];
  return allDrops.filter(d => {
    if (gameFilter !== 'all' && d.game_id !== gameFilter) return false;
    const nameMatch = (d.item_name || '').toLowerCase().includes(q);
    const bannerMatch = (d.banner_name || '').toLowerCase().includes(q);
    return nameMatch || bannerMatch;
  }).map(d => ({
    game: d.game_id,
    item_name: d.item_name,
    rarity: d.rarity,
    banner_name: d.banner_name,
    ts_ms: d.ts_ms,
  }));
}

function clearDashSearch() {
  const input = document.getElementById('dash-search-input');
  if (input) input.value = '';
  const clearBtn = document.getElementById('dash-search-clear-btn');
  if (clearBtn) clearBtn.style.display = 'none';
  renderDashSearchSampleResults(_dashboardDataCache);
}

// ═══════════════════════════════════════════════════════════════════
// ─── Wuthering Waves Full View (Matching WuWa Tracker) ────────────
// ═══════════════════════════════════════════════════════════════════
async function loadWuwaFullView() {
  const gameId = 'wuwa';
  const refreshBtn = document.getElementById('wuwa-refresh-btn');
  if (refreshBtn) {
    refreshBtn.onclick = () => triggerRefresh(gameId);
  }

  // Check if refresh is currently running (local collector only)
  if (!isCloudReadOnly()) {
    try {
      const status = await API.get(`/api/games/${gameId}/refresh/status`);
      if (status && status.state === 'running') {
        setRefreshRunning(true, gameId);
        updateRefreshUI(status, gameId);
        startPolling(gameId);
      } else {
        setRefreshRunning(false, gameId);
      }
    } catch (e) {
      // Non-fatal
    }
    checkAndDisplayRunningStatus(gameId);
  } else {
    updateGameRunningBadge(gameId, false);
  }
  await refreshWuwaData();
}

async function refreshWuwaData() {
  const gameId = 'wuwa';
  const tabContent = document.getElementById('wuwa-tab-content');

  try {
    const [groupsData, statsData] = await Promise.all([
      API.get(`/api/games/${gameId}/groups`),
      API.get(`/api/games/${gameId}/stats`),
    ]);

    _wuwaGroupsCache = groupsData;
    _wuwaStatsCache = statsData;

    renderWuwaAnalyticsCards(statsData);
    renderWuwaRecentDropsGallery();
    renderWuwaGroups();
    updateTopBarStats();
  } catch (e) {
    if (tabContent) {
      tabContent.innerHTML = `<div class="error-banner">Failed to load Wuthering Waves data: ${escHtml(e.message)}</div>`;
    }
  }
}

function renderWuwaAnalyticsCards(stats) {
  const luck = stats?.luck_rating;
  if (!luck) return;

  // Overview Card
  const totalPullsEl = document.getElementById('wuwa-ov-total-pulls');
  const currencyEl = document.getElementById('wuwa-ov-total-currency');
  const topPullsEl = document.getElementById('wuwa-ov-top-pulls');
  const secondPullsEl = document.getElementById('wuwa-ov-second-pulls');

  if (totalPullsEl) totalPullsEl.textContent = (luck.total_pulls || 0).toLocaleString();
  if (currencyEl) currencyEl.textContent = `${(luck.total_currency_equiv || 0).toLocaleString()} Astrite`;
  if (topPullsEl) topPullsEl.textContent = luck.top_pulls_count || 0;
  if (secondPullsEl) secondPullsEl.textContent = luck.second_pulls_count || 0;

  // Luck Rating Card
  const avgPityEl = document.getElementById('wuwa-luck-avg-pity');
  const barPityEl = document.getElementById('wuwa-luck-bar-pity');

  const ratioEl = document.getElementById('wuwa-luck-ratio');
  const barRatioEl = document.getElementById('wuwa-luck-bar-ratio');

  const fFiftyEl = document.getElementById('wuwa-luck-5050');
  const barFiftyEl = document.getElementById('wuwa-luck-bar-5050');
  const overallBadgeEl = document.getElementById('wuwa-luck-overall-badge');

  // Avg Pity (WuWa hard is 80)
  if (avgPityEl) avgPityEl.textContent = luck.avg_featured_pity || '—';
  if (barPityEl) {
    const pityPct = Math.max(10, Math.min(100, 100 - ((luck.avg_featured_pity || 60) / 80) * 100));
    barPityEl.style.width = `${pityPct}%`;
  }

  // Pull Ratio
  if (ratioEl) ratioEl.textContent = `${luck.pull_ratio || 0}%`;
  if (barRatioEl) {
    const rPct = Math.min(100, Math.max(10, ((luck.pull_ratio || 1.0) / 3.0) * 100));
    barRatioEl.style.width = `${rPct}%`;
  }

  // 50/50 Wins
  if (fFiftyEl) fFiftyEl.textContent = luck.fifty_fifty_won_pct != null ? `${luck.fifty_fifty_won_pct}%` : 'N/A';
  if (barFiftyEl) {
    barFiftyEl.style.width = `${luck.fifty_fifty_won_pct || 50}%`;
  }

  // Overall Luck Badge
  if (overallBadgeEl) {
    const winPct = luck.fifty_fifty_won_pct ?? 50;
    const avgP = luck.avg_featured_pity ?? 60;
    if (winPct >= 60 || avgP <= 45) {
      overallBadgeEl.textContent = 'Blessed ✨';
      overallBadgeEl.style.background = 'rgba(52, 211, 153, 0.2)';
      overallBadgeEl.style.color = '#34d399';
    } else if (winPct >= 50 || avgP <= 55) {
      overallBadgeEl.textContent = 'Lucky 🔥';
      overallBadgeEl.style.background = 'rgba(245, 158, 11, 0.2)';
      overallBadgeEl.style.color = '#fbbf24';
    } else {
      overallBadgeEl.textContent = 'Balanced ⚖';
      overallBadgeEl.style.background = 'rgba(148, 163, 184, 0.2)';
      overallBadgeEl.style.color = '#94a3b8';
    }
  }
}

// ─── WuWa Recent Drops Gallery ────────────────────────────────────
function setWuwaDropRarityFilter(rarity) {
  _wuwaDropFilterRarity = rarity;
  _wuwaDropGalleryPage = 0;

  const btn5 = document.getElementById('wuwa-btn-filter-5');
  const btn4 = document.getElementById('wuwa-btn-filter-4');
  if (btn5) btn5.classList.toggle('active', rarity === 5);
  if (btn4) btn4.classList.toggle('active', rarity === 4);

  renderWuwaRecentDropsGallery();
}

function prevWuwaDropPage() {
  if (_wuwaDropGalleryPage > 0) {
    _wuwaDropGalleryPage--;
    renderWuwaRecentDropsGallery();
  }
}

function nextWuwaDropPage() {
  const drops = (_wuwaStatsCache?.recent_drops || []).filter(d => d.rarity === _wuwaDropFilterRarity);
  const maxPage = Math.ceil(drops.length / WUWA_DROP_PAGE_SIZE) - 1;
  if (_wuwaDropGalleryPage < maxPage) {
    _wuwaDropGalleryPage++;
    renderWuwaRecentDropsGallery();
  }
}

function isCharacterDrop(d) {
  const t = String(d.item_type || d.type || '').toLowerCase();
  if (t === 'character' || t === 'resonator' || t === 'operator') return true;
  if (t === 'weapon' || t === 'motive' || t === 'arc') return false;
  return d.endpoint === 'char';
}

function renderMinDropCard(gameId, d, topRank, elemText = '') {
  const name = d.item_name || 'Unknown';
  const initials = name.slice(0, 2);
  const pity = d.pity || 1;
  const isTop = d.rarity >= topRank;
  const avatarSrc = getAvatarSrc(gameId, name);
  const pityTier = pity <= 25 ? 'early' : (pity >= 65 ? 'high' : 'mid');
  const rawType = String(d.item_type || d.type || (d.kind && d.kind !== 'draw' ? d.kind : '')).toLowerCase();
  const typeLabel = rawType === 'character'
    ? (gameId === 'endfield' ? 'Operator' : (gameId === 'wuwa' ? 'Resonator' : 'Character'))
    : rawType === 'weapon'
    ? (gameId === 'nte' ? 'Arc' : 'Weapon')
    : rawType === 'motive'
    ? 'Motive'
    : (rawType ? rawType.charAt(0).toUpperCase() + rawType.slice(1) : (isCharacterDrop(d) ? 'Character' : 'Weapon'));
  const bannerLabel = d.banner_name ? ` · ${d.banner_name}` : '';
  const summary = `${name} (${d.rarity}★ ${typeLabel}) — Pity ${pity}${bannerLabel}`;
  const escSummary = escHtml(summary);
  return `
    <div class="min-drop-card" title="${escSummary}" aria-label="${escSummary}">
      <div class="min-drop-avatar${isTop ? ' is-top' : ''}">
        <span>${escHtml(initials)}</span>
        <img src="${avatarSrc}" alt="" onload="this.parentElement.classList.add('has-img')" onerror="this.remove()" loading="lazy" />
      </div>
      <span class="min-drop-pity ${pityTier}" aria-hidden="true">${pity}</span>
    </div>
  `;
}

function renderMinDropsSplit(gameId, drops, topRank, getElemFn = null) {
  const charLabel = gameId === 'wuwa' ? 'Resonators' : (gameId === 'endfield' ? 'Operators' : 'Characters');
  const wepLabel = gameId === 'nte' ? 'Arcs' : (gameId === 'silver_palace' ? 'Motives' : 'Weapons');
  const chars = drops.filter(isCharacterDrop);
  const weps = drops.filter(d => !isCharacterDrop(d));

  const renderGrid = (list, emptyText) => list.length
    ? `<div class="drops-split-grid">${list.map(d => renderMinDropCard(gameId, d, topRank, getElemFn ? getElemFn(d) : '')).join('')}</div>`
    : `<div class="drops-split-empty">${escHtml(emptyText)}</div>`;

  return `
    <div class="drops-split-layout">
      <div class="drops-split-col">
        <div class="drops-split-head">
          <span class="drops-split-title">${charLabel}</span>
          <span class="drops-split-count">${chars.length}</span>
        </div>
        ${renderGrid(chars, `No ${charLabel.toLowerCase()} on this page.`)}
      </div>
      <div class="drops-split-col">
        <div class="drops-split-head">
          <span class="drops-split-title">${wepLabel}</span>
          <span class="drops-split-count">${weps.length}</span>
        </div>
        ${renderGrid(weps, `No ${wepLabel.toLowerCase()} on this page.`)}
      </div>
    </div>
  `;
}

function renderMinGroupHeaderHtml(group, gStats, hardPity, ruleSummary) {
  const curPity = gStats.current_pity ?? 0;
  const pct = Math.min(100, Math.max(curPity > 0 ? 3 : 0, Math.round((curPity / hardPity) * 100)));
  let guarantee = gStats.guaranteed_next ? 'Guaranteed Featured' : (ruleSummary || 'Standard Pool');
  if (gStats.fifty_fifty_won > 0 || gStats.fifty_fifty_lost > 0) {
    guarantee += ` · 50/50 ${gStats.fifty_fifty_won}W/${gStats.fifty_fifty_lost}L`;
  }
  return `
    <div class="min-group-head">
      <div>
        <div class="min-group-title">${escHtml(group.label || group.id)}</div>
        <div class="min-group-sub">${escHtml(guarantee)}</div>
      </div>
      <div class="min-group-pity">
        <div class="min-group-pity-row">
          <span style="color:var(--muted);">Current Pity</span>
          <span style="font-weight:600;color:var(--text);">${curPity} / ${hardPity}</span>
        </div>
        <div class="min-group-pity-bar">
          <div class="min-group-pity-fill" style="width:${pct}%;"></div>
        </div>
      </div>
    </div>
  `;
}

function renderWuwaRecentDropsGallery() {
  const container = document.getElementById('wuwa-drops-gallery');
  const countLabel = document.getElementById('wuwa-drops-count-label');
  const prevBtn = document.getElementById('wuwa-drops-prev-btn');
  const nextBtn = document.getElementById('wuwa-drops-next-btn');
  if (!container || !_wuwaStatsCache) return;

  const allFiltered = (_wuwaStatsCache.recent_drops || []).filter(d => d.rarity === _wuwaDropFilterRarity);
  const total = allFiltered.length;

  if (total === 0) {
    container.innerHTML = `<div style="color:var(--muted);font-size:12px;padding:8px 0;">No ${_wuwaDropFilterRarity}★ drops recorded yet.</div>`;
    if (countLabel) countLabel.textContent = '0 of 0';
    return;
  }

  const startIdx = _wuwaDropGalleryPage * WUWA_DROP_PAGE_SIZE;
  const endIdx = Math.min(startIdx + WUWA_DROP_PAGE_SIZE, total);
  const pageDrops = allFiltered.slice(startIdx, endIdx);

  if (countLabel) countLabel.textContent = `Showing ${startIdx + 1}–${endIdx} of ${total} item(s)`;
  if (prevBtn) prevBtn.disabled = _wuwaDropGalleryPage === 0;
  if (nextBtn) nextBtn.disabled = endIdx >= total;

  container.classList.add('drops-split-wrap');
  container.innerHTML = renderMinDropsSplit('wuwa', pageDrops, 5);
}

// ─── WuWa Pity Groups Tabs ────────────────────────────────────────
function renderWuwaGroups() {
  const tabsContainer = document.getElementById('wuwa-group-tabs');
  if (!tabsContainer || !_wuwaGroupsCache) return;

  const groupList = _wuwaGroupsCache.groups || [];
  const statsMap = {};
  (_wuwaStatsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });

  if (!_wuwaCurrentTab && groupList.length > 0) {
    _wuwaCurrentTab = groupList[0].id;
  }

  tabsContainer.innerHTML = groupList.map(g => {
    const isActive = g.id === _wuwaCurrentTab;
    return `
      <button class="tab-btn${isActive ? ' active' : ''}"
              id="wuwa-tab-btn-${g.id}"
              role="tab"
              aria-selected="${isActive}"
              onclick="switchWuwaTab('${g.id}')">
        ${escHtml(g.label)}
      </button>
    `;
  }).join('');

  const activeGroup = groupList.find(g => g.id === _wuwaCurrentTab) || groupList[0];
  if (activeGroup) {
    renderWuwaGroupTabContent(activeGroup, statsMap[activeGroup.id] || {});
  } else {
    const tabContent = document.getElementById('wuwa-tab-content');
    if (tabContent) {
      tabContent.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🌊</div>
          <h2>No Convene Data</h2>
          <p>${isCloudReadOnly() ? 'No synced pull records yet.' : 'Click "Auto-Detect &amp; Refresh" or "Import URL / JSON" to load your pulls.'}</p>
        </div>`;
    }
  }
}

async function switchWuwaTab(groupId) {
  _wuwaCurrentTab = groupId;
  _wuwaCurrentBanner = null;
  _wuwaCurrentPage = { offset: 0, limit: _wuwaCurrentPage.limit || 25 };
  _wuwaHistorySearchQuery = '';

  document.querySelectorAll('#wuwa-group-tabs .tab-btn').forEach(btn => {
    const isActive = btn.id === `wuwa-tab-btn-${groupId}`;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-selected', isActive);
  });

  const groupList = _wuwaGroupsCache?.groups || [];
  const statsMap = {};
  (_wuwaStatsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });

  const group = groupList.find(g => g.id === groupId);
  if (group) {
    renderWuwaGroupTabContent(group, statsMap[groupId] || {});
  }
}

function renderWuwaGroupTabContent(group, gStats) {
  const el = document.getElementById('wuwa-tab-content');
  if (!el) return;

  const hardPity = gStats.hard_pity || group.hard_pity || 80;

  // Banner-specific rule chips based on official Kuro Games rules
  let ruleChipsHtml = '';
  if (group.id === 'char_event') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⚡ Soft Pity: ~65</span>
          <span class="rule-chip">🔄 50/50 System (Guaranteed featured if 50/50 lost)</span>
          <span class="rule-chip purple">👥 Standard 5★: Calcharo, Encore, Jianxin, Lingyang, Verina</span>
          <span class="rule-chip">🔗 Shared Pity across all Featured Resonator banners</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'weapon_event') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⭐ 100% Featured Guarantee (NO 50/50!)</span>
          <span class="rule-chip">🔗 Shared Pity across all Featured Weapon banners</span>
          <span class="rule-chip">📊 Base Rate: 0.8% (5★), 6.0% (4★)</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'new_voyage') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⚡ Soft Pity: ~65</span>
          <span class="rule-chip">🔄 50/50 System (Guaranteed featured if 50/50 lost)</span>
          <span class="rule-chip purple">👥 Special Voyage Pool: Shorekeeper, Verina</span>
          <span class="rule-chip">⚔ Separate Counter from Character Event</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'collab_char') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⚡ Soft Pity: ~65</span>
          <span class="rule-chip">🔄 50/50 System (Guaranteed featured if 50/50 lost)</span>
          <span class="rule-chip purple">👥 Featured Collab Resonators: Lucy &amp; Rebecca</span>
          <span class="rule-chip">⚔ Dedicated Collab Event Counter</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'collab_weapon') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⭐ 100% Featured Guarantee (NO 50/50!)</span>
          <span class="rule-chip">👥 Collab Weapons: Spectral Trigger &amp; Skull Thresher</span>
          <span class="rule-chip">⚔ Dedicated Collab Weapon Counter</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'weapon_standard') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">🎯 100% Selected Weapon Guarantee</span>
          <span class="rule-chip">🔄 Target selection can be changed anytime with zero pity loss</span>
          <span class="rule-chip">📊 Permanent standard weapon pool</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'char_standard') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">👥 Equal probability among standard 5★ Resonators</span>
          <span class="rule-chip">🚫 No 50/50 Mechanic</span>
          <span class="rule-chip">📊 Uses Lustrous Tides</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'beginner') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 Guaranteed 5★ Resonator within 50 Convenes</span>
          <span class="rule-chip highlight">🎟 20% Astrite Discount (8 Tides for 10 Convenes)</span>
          <span class="rule-chip">🚫 Closes permanently upon receiving 5★ or reaching 50 pulls</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'beginner_choice') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 Targeted 5★ Resonator within 80 Convenes</span>
          <span class="rule-chip highlight">🎯 100% Selected Resonator Guarantee</span>
          <span class="rule-chip">🚫 One-time convene pool unlocked after Starter Convene</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  }

  const fiftyFiftyHtml = (gStats.fifty_fifty_won != null && (gStats.fifty_fifty_won > 0 || gStats.fifty_fifty_lost > 0 || gStats.guaranteed_next)) ? `
    <div class="stats-card">
      <div class="label">50/50 Won</div>
      <div class="value green">${gStats.fifty_fifty_won}</div>
    </div>
    <div class="stats-card">
      <div class="label">50/50 Lost</div>
      <div class="value red">${gStats.fifty_fifty_lost}</div>
    </div>
    <div class="stats-card">
      <div class="label">Guaranteed Next?</div>
      <div class="value accent">${gStats.guaranteed_next ? 'Yes' : 'No'}</div>
    </div>
  ` : '';

  const statsHtml = `
    <div class="stats-row">
      <div class="stats-card">
        <div class="label">Total Convenes</div>
        <div class="value accent">${gStats.total_pulls ?? 0}</div>
      </div>
      <div class="stats-card highlight-pity">
        <div class="label">Current Pity</div>
        <div class="value purple">${gStats.current_pity ?? 0} <span style="font-size:0.95rem;color:var(--text-muted);font-weight:500">/ ${hardPity}</span></div>
      </div>
      <div class="stats-card">
        <div class="label">Pulls Since 5★</div>
        <div class="value">${gStats.pulls_since_last_top ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">5★ Count</div>
        <div class="value gold">${gStats.top_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">4★ Count</div>
        <div class="value purple">${gStats.second_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">Avg / 5★</div>
        <div class="value">${gStats.avg_pulls_per_top ?? '—'}</div>
      </div>
      ${fiftyFiftyHtml}
    </div>
  `;

  // Sub-tabs for banners if applicable
  const banners = group.banners || [];
  let bannerTabsHtml = '';
  if (group.scope === 'per_banner' && banners.length > 1) {
    bannerTabsHtml = `
      <div class="sub-tabs">
        <button class="sub-tab-btn${!_wuwaCurrentBanner ? ' active' : ''}"
                onclick="loadWuwaHistoryTable('${group.id}',null,0,${hardPity})">
          All Banners
        </button>
        ${banners.map(b => `
          <button class="sub-tab-btn${_wuwaCurrentBanner === b.id ? ' active' : ''}"
                  onclick="loadWuwaHistoryTable('${group.id}','${escHtml(b.id)}',0,${hardPity})">
            ${escHtml(b.name || b.id)}
          </button>
        `).join('')}
      </div>
    `;
  }

  el.innerHTML = `${bannerTabsHtml}<div class="min-group-card">${renderMinGroupHeaderHtml(group, gStats, hardPity, `Soft pity at ~65 · Hard guarantee at ${hardPity} · ${(group.guarantee?.type === 'fifty_fifty') ? '50/50 Active' : '100% / Standard Pool'}`)}
    <div id="wuwa-pull-table-container">
      <div class="loading-state">
        <div class="loading-spinner"></div>
        <p>Loading convene records…</p>
      </div>
    </div>
  </div>`;

  loadWuwaHistoryTable(group.id, _wuwaCurrentBanner, 0, hardPity);
}

// ─── WuWa Pull History Table ──────────────────────────────────────
async function loadWuwaHistoryTable(groupId, bannerId, offset = 0, hardPity = 80) {
  _wuwaCurrentBanner = bannerId;
  _wuwaCurrentPage.offset = offset;
  _wuwaCurrentHardPity = hardPity;

  const container = document.getElementById('wuwa-pull-table-container');
  if (!container) return;

  const limit = _wuwaCurrentPage.limit || 25;
  let url = `/api/games/wuwa/history?group=${encodeURIComponent(groupId)}&limit=500&offset=0`;
  if (bannerId) {
    url += `&banner=${encodeURIComponent(bannerId)}`;
  }

  try {
    const data = await API.get(url);
    _wuwaRawHistoryCache = data.pulls || [];
    renderWuwaPullTableFromCache(container, groupId, bannerId, offset, limit, hardPity);
  } catch (e) {
    container.innerHTML = `<div class="error-banner">Failed to load history: ${escHtml(e.message)}</div>`;
  }
}

function handleWuwaHistorySearch(val) {
  _wuwaHistorySearchQuery = (val || '').trim().toLowerCase();
  _wuwaCurrentPage.offset = 0;
  const container = document.getElementById('wuwa-pull-table-container');
  if (container) {
    renderWuwaPullTableFromCache(container, _wuwaCurrentTab, _wuwaCurrentBanner, 0, _wuwaCurrentPage.limit || 25, _wuwaCurrentHardPity);
  }
}

function handleWuwaPageSizeChange(val) {
  _wuwaCurrentPage.limit = parseInt(val, 10) || 25;
  _wuwaCurrentPage.offset = 0;
  const container = document.getElementById('wuwa-pull-table-container');
  if (container) {
    renderWuwaPullTableFromCache(container, _wuwaCurrentTab, _wuwaCurrentBanner, 0, _wuwaCurrentPage.limit, _wuwaCurrentHardPity);
  }
}

function renderWuwaPullTableFromCache(container, groupId, bannerId, offset, limit, hardPity) {
  let filtered = _wuwaRawHistoryCache;

  if (_wuwaHistorySearchQuery) {
    filtered = filtered.filter(p => {
      const name = (p.item_name || '').toLowerCase();
      const banner = (p.banner_name || '').toLowerCase();
      const pullNo = String(p.pull_no || '');
      return name.includes(_wuwaHistorySearchQuery) || banner.includes(_wuwaHistorySearchQuery) || pullNo.includes(_wuwaHistorySearchQuery);
    });
  }

  const total = filtered.length;
  const pagedPulls = filtered.slice(offset, offset + limit);

  renderWuwaPullTable(container, { pulls: pagedPulls, total: total }, groupId, bannerId, offset, limit, hardPity);
}

function renderWuwaPullTable(container, data, groupId, bannerId, offset, limit, hardPity = 80) {
  const pulls = data.pulls || [];
  const total = data.total || 0;

  const rows = pulls.map(p => {
    const rc = rarityClass(p.rarity);
    const visual = getItemVisual(p.item_name);
    const outcomeBadge = outcomeHtml(p.outcome);

    const pityVal = p.pity_before != null ? p.pity_before + 1 : '—';
    const hard = hardPity || 80;
    const pityClass = (typeof pityVal === 'number' && pityVal >= hard)
      ? 'at-hard'
      : (typeof pityVal === 'number' && pityVal >= hard * 0.75)
      ? 'high' : '';

    const avatarSrc = getAvatarSrc('wuwa', p.item_name);
    return `
      <tr class="${rc}${p.rarity === 5 ? ' is-max-rarity' : ''}">
        <td class="pull-no-cell">#${p.pull_no || '—'}</td>
        <td>
          <div class="item-name-cell">
            <div class="table-mini-avatar rarity-${p.rarity}" style="background:${visual.bg}">
              <span class="mini-avatar-glyph" style="color:${visual.color}">${visual.glyph}</span>
              <img class="mini-avatar-img" src="${avatarSrc}" alt="" onload="this.parentElement.classList.add('has-img')" onerror="this.remove()" loading="lazy" />
            </div>
            <span style="font-weight:600">${escHtml(p.item_name || '—')}</span>
          </div>
        </td>
        <td><span class="rarity-badge-num">${p.rarity ? p.rarity + '★' : '—'}</span></td>
        <td><span class="pity-number ${pityClass}">${pityVal} <span style="font-size:0.7rem;color:var(--text-muted)">/${hard}</span></span></td>
        <td>${outcomeBadge}</td>
        <td class="ts-cell" style="color:var(--text-muted);font-size:0.76rem">${escHtml(p.banner_name || p.banner_id || '—')}</td>
        <td class="ts-cell">${fmtTs(p.ts_ms)}</td>
      </tr>
    `;
  }).join('');

  const pageCount = Math.ceil(total / limit) || 1;
  const curPage = Math.floor(offset / limit);

  const paginationHtml = `
    <div class="pagination">
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="loadWuwaHistoryTable('${groupId}',${JSON.stringify(bannerId)},0,${hardPity})">
        |‹
      </button>
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="loadWuwaHistoryTable('${groupId}',${JSON.stringify(bannerId)},${Math.max(0, offset - limit)},${hardPity})">
        ‹ Prev
      </button>
      <span style="font-size:0.82rem;color:var(--text-secondary);font-family:'JetBrains Mono',monospace">
        Page ${curPage + 1} of ${pageCount} · ${total} convenes
      </span>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="loadWuwaHistoryTable('${groupId}',${JSON.stringify(bannerId)},${offset + limit},${hardPity})">
        Next ›
      </button>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="loadWuwaHistoryTable('${groupId}',${JSON.stringify(bannerId)},${(pageCount - 1) * limit},${hardPity})">
        ›|
      </button>
    </div>
  `;

  container.innerHTML = `
    <div class="pull-table-wrap">
      <div class="table-toolbar">
        <div class="table-search-wrap">
          <span class="search-icon">🔍</span>
          <input type="text"
                 class="search-input"
                 placeholder="Search resonator, weapon, or banner..."
                 value="${escHtml(_wuwaHistorySearchQuery)}"
                 oninput="handleWuwaHistorySearch(this.value)"
                 aria-label="Search convenes">
        </div>
        <div class="table-page-size-wrap">
          <span>Rows per page:</span>
          <select class="select-page-size" onchange="handleWuwaPageSizeChange(this.value)" aria-label="Rows per page">
            <option value="10" ${limit === 10 ? 'selected' : ''}>10</option>
            <option value="25" ${limit === 25 ? 'selected' : ''}>25</option>
            <option value="50" ${limit === 50 ? 'selected' : ''}>50</option>
            <option value="100" ${limit === 100 ? 'selected' : ''}>100</option>
          </select>
        </div>
      </div>

      <div style="overflow-x:auto">
        <table>
          <thead>
            <tr>
              <th style="width:70px">Pull No.</th>
              <th>Item Name</th>
              <th style="width:80px">Rarity</th>
              <th style="width:90px">Pity</th>
              <th style="width:110px">Outcome</th>
              <th>Banner</th>
              <th>Date Received</th>
            </tr>
          </thead>
          <tbody>
            ${pulls.length > 0 ? rows : `<tr><td colspan="7" style="text-align:center;padding:32px;color:var(--text-muted)">No convenes matching search.</td></tr>`}
          </tbody>
        </table>
      </div>
      ${paginationHtml}
    </div>
  `;
}

// ═══════════════════════════════════════════════════════════════════
// ─── Neverness to Everness Full View (Screenshot AI OCR) ──────────
// ═══════════════════════════════════════════════════════════════════
async function loadNteFullView() {
  const gameId = 'nte';
  if (!isCloudReadOnly()) {
    checkAndDisplayRunningStatus(gameId);
  } else {
    updateGameRunningBadge(gameId, false);
  }
  await refreshNteData();
}

async function refreshNteData() {
  const gameId = 'nte';
  const tabContent = document.getElementById('nte-tab-content');

  try {
    const [groupsData, statsData] = await Promise.all([
      API.get(`/api/games/${gameId}/groups`),
      API.get(`/api/games/${gameId}/stats`),
    ]);

    _nteGroupsCache = groupsData;
    _nteStatsCache = statsData;

    renderNteAnalyticsCards(statsData);
    renderNteRecentDropsGallery();
    renderNteGroups();
    updateTopBarStats();
  } catch (e) {
    if (tabContent) {
      tabContent.innerHTML = `<div class="error-banner">Failed to load Neverness to Everness data: ${escHtml(e.message)}</div>`;
    }
  }
}

function renderNteAnalyticsCards(stats) {
  const luck = stats?.luck_rating;
  if (!luck) return;

  // Overview Card
  const totalPullsEl = document.getElementById('nte-ov-total-pulls');
  const currencyEl = document.getElementById('nte-ov-total-currency');
  const topPullsEl = document.getElementById('nte-ov-top-pulls');
  const secondPullsEl = document.getElementById('nte-ov-second-pulls');

  const totalPulls = luck.total_pulls || 0;
  if (totalPullsEl) totalPullsEl.textContent = totalPulls.toLocaleString();
  if (currencyEl) currencyEl.textContent = `${(totalPulls * 160).toLocaleString()} Anulith`;
  if (topPullsEl) topPullsEl.textContent = luck.top_pulls_count || 0;
  if (secondPullsEl) secondPullsEl.textContent = luck.second_pulls_count || 0;

  // Overview Category Breakdown
  const charsEl = document.getElementById('nte-ov-chars');
  const arcsEl = document.getElementById('nte-ov-arcs');
  const glidersEl = document.getElementById('nte-ov-gliders');
  const itemsEl = document.getElementById('nte-ov-items');
  const giftsEl = document.getElementById('nte-ov-gifts');
  if (charsEl) charsEl.textContent = stats?.item_breakdown?.characters ?? 0;
  if (arcsEl) arcsEl.textContent = stats?.item_breakdown?.arcs ?? 0;
  if (glidersEl) glidersEl.textContent = stats?.item_breakdown?.gliders ?? 0;
  if (itemsEl) itemsEl.textContent = stats?.item_breakdown?.items ?? 0;
  if (giftsEl) giftsEl.textContent = stats?.item_breakdown?.gifts ?? 0;

  // Luck Rating Card
  const avgPityEl = document.getElementById('nte-luck-avg-pity');
  const barPityEl = document.getElementById('nte-luck-bar-pity');
  const ratioEl = document.getElementById('nte-luck-ratio');
  const barRatioEl = document.getElementById('nte-luck-bar-ratio');
  const fFiftyEl = document.getElementById('nte-luck-5050');
  const barFiftyEl = document.getElementById('nte-luck-bar-5050');
  const overallBadgeEl = document.getElementById('nte-luck-overall-badge');

  if (avgPityEl) avgPityEl.textContent = luck.avg_featured_pity || '—';
  if (barPityEl) {
    const pityPct = Math.max(10, Math.min(100, 100 - ((luck.avg_featured_pity || 65) / 90) * 100));
    barPityEl.style.width = `${pityPct}%`;
  }

  if (ratioEl) ratioEl.textContent = `${luck.pull_ratio || 0}%`;
  if (barRatioEl) {
    const rPct = Math.min(100, Math.max(10, ((luck.pull_ratio || 1.88) / 3.0) * 100));
    barRatioEl.style.width = `${rPct}%`;
  }

  if (fFiftyEl) fFiftyEl.textContent = '100% (No 50/50)';
  if (barFiftyEl) barFiftyEl.style.width = '100%';

  if (overallBadgeEl) {
    const avgP = luck.avg_featured_pity ?? 65;
    if (avgP <= 50) {
      overallBadgeEl.textContent = 'Blessed ✨';
      overallBadgeEl.style.background = 'rgba(52, 211, 153, 0.2)';
      overallBadgeEl.style.color = '#34d399';
    } else if (avgP <= 70) {
      overallBadgeEl.textContent = 'Lucky 🔥';
      overallBadgeEl.style.background = 'rgba(245, 158, 11, 0.2)';
      overallBadgeEl.style.color = '#fbbf24';
    } else {
      overallBadgeEl.textContent = 'Standard 🎲';
      overallBadgeEl.style.background = 'rgba(168, 85, 247, 0.2)';
      overallBadgeEl.style.color = '#c084fc';
    }
  }
}

// ─── NTE Recent Drops Gallery ─────────────────────────────────────
function setNteDropRarityFilter(rarity) {
  _nteDropFilterRarity = rarity;
  _nteDropGalleryPage = 0;

  const btn5 = document.getElementById('nte-btn-filter-5');
  const btn4 = document.getElementById('nte-btn-filter-4');
  if (btn5) btn5.classList.toggle('active', rarity === 5);
  if (btn4) btn4.classList.toggle('active', rarity === 4);

  renderNteRecentDropsGallery();
}

function prevNteDropPage() {
  if (_nteDropGalleryPage > 0) {
    _nteDropGalleryPage--;
    renderNteRecentDropsGallery();
  }
}

function getNteFilteredDrops() {
  return (_nteStatsCache?.recent_drops || []).filter(d => {
    if (d.rarity !== _nteDropFilterRarity) return false;
    const nameLower = (d.item_name || '').toLowerCase();
    if (nameLower.includes('solid dice') || nameLower.includes('fabricated dice')) return false;
    const isChar = d.item_type === 'character' || d.endpoint === 'char';
    const isArc = d.item_type === 'weapon' || d.endpoint === 'weapon';
    if (!isChar && !isArc) return false;
    return true;
  });
}

function nextNteDropPage() {
  const drops = getNteFilteredDrops();
  const maxPage = Math.ceil(drops.length / NTE_DROP_PAGE_SIZE) - 1;
  if (_nteDropGalleryPage < maxPage) {
    _nteDropGalleryPage++;
    renderNteRecentDropsGallery();
  }
}

function renderNteRecentDropsGallery() {
  const container = document.getElementById('nte-drops-gallery');
  const countLabel = document.getElementById('nte-drops-count-label');
  const prevBtn = document.getElementById('nte-drops-prev-btn');
  const nextBtn = document.getElementById('nte-drops-next-btn');
  if (!container || !_nteStatsCache) return;

  const allFiltered = getNteFilteredDrops();
  const total = allFiltered.length;

  if (total === 0) {
    const label = _nteDropFilterRarity === 5 ? 'S-Rank (5★)' : 'A-Rank (4★)';
    container.innerHTML = `<div style="color:var(--text-muted);font-size:0.84rem;padding:12px">${isCloudReadOnly() ? `No ${label} drops synced yet.` : `No ${label} drops recorded yet. Upload a screenshot to extract pulls!`}</div>`;
    if (countLabel) countLabel.textContent = '0 of 0';
    return;
  }

  const startIdx = _nteDropGalleryPage * NTE_DROP_PAGE_SIZE;
  const endIdx = Math.min(startIdx + NTE_DROP_PAGE_SIZE, total);
  const pageDrops = allFiltered.slice(startIdx, endIdx);

  if (countLabel) countLabel.textContent = `${startIdx + 1}–${endIdx} of ${total}`;
  if (prevBtn) prevBtn.disabled = _nteDropGalleryPage === 0;
  if (nextBtn) nextBtn.disabled = endIdx >= total;

  container.classList.add('drops-split-wrap');
  container.innerHTML = renderMinDropsSplit('nte', pageDrops, 5);
}

// ─── NTE Pity Groups Tabs ─────────────────────────────────────────
function renderNteGroups() {
  const tabsContainer = document.getElementById('nte-group-tabs');
  if (!tabsContainer || !_nteGroupsCache) return;

  const groupList = _nteGroupsCache.groups || [];
  const statsMap = {};
  (_nteStatsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });

  if (!_nteCurrentTab && groupList.length > 0) {
    _nteCurrentTab = groupList[0].id;
  }

  tabsContainer.innerHTML = groupList.map(g => {
    const isActive = g.id === _nteCurrentTab;
    return `
      <button class="tab-btn${isActive ? ' active' : ''}"
              id="nte-tab-btn-${g.id}"
              role="tab"
              aria-selected="${isActive}"
              onclick="switchNteTab('${g.id}')">
        ${escHtml(g.label)}
      </button>
    `;
  }).join('');

  const activeGroup = groupList.find(g => g.id === _nteCurrentTab) || groupList[0];
  if (activeGroup) {
    renderNteGroupTabContent(activeGroup, statsMap[activeGroup.id] || {});
  } else {
    const tabContent = document.getElementById('nte-tab-content');
    if (tabContent) {
      tabContent.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🎲</div>
          <h2>No Convene Data Yet</h2>
          <p>${isCloudReadOnly() ? 'No synced pull records yet.' : 'Click "Upload Screenshot (AI Scan)" to parse in-game history with AI Vision.'}</p>
        </div>`;
    }
  }
}

async function switchNteTab(groupId) {
  _nteCurrentTab = groupId;
  _nteCurrentBanner = null;
  _nteCurrentPage = { offset: 0, limit: _nteCurrentPage.limit || 25 };
  _nteHistorySearchQuery = '';

  document.querySelectorAll('#nte-group-tabs .tab-btn').forEach(btn => {
    const isActive = btn.id === `nte-tab-btn-${groupId}`;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-selected', isActive);
  });

  const groupList = _nteGroupsCache?.groups || [];
  const statsMap = {};
  (_nteStatsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });
  const group = groupList.find(g => g.id === groupId);
  if (group) {
    renderNteGroupTabContent(group, statsMap[groupId] || {});
  }
}

function renderNteGroupTabContent(group, gStats) {
  const container = document.getElementById('nte-tab-content');
  if (!container) return;

  const hardPity = gStats.hard_pity || group.hard_pity || 90;
  _nteCurrentHardPity = hardPity;
  const currentPity = gStats.current_pity ?? 0;

  // Banner-specific rule chips based on official Neverness to Everness rules
  let ruleChipsHtml = '';
  if (group.id === 'limited_char') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 S-Rank Hard Pity: 90</span>
          <span class="rule-chip highlight">⭐ 100% Featured Guarantee (NO 50/50!)</span>
          <span class="rule-chip">⚡ Soft Pity: ~70 Rolls</span>
          <span class="rule-chip">🎲 Solid Dice (Scarborough Fair)</span>
          <span class="rule-chip">🔗 Shared Pity across Limited Character Boards</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'standard') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 S-Rank Hard Pity: 90</span>
          <span class="rule-chip highlight">🎲 Fabricated Dice Standard Board</span>
          <span class="rule-chip">👥 Permanent S-Rank Resonators Pool</span>
          <span class="rule-chip">🚫 No 50/50 Mechanic</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'arc_weapon') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 S-Rank Hard Pity: 80</span>
          <span class="rule-chip highlight">⭐ 100% Targeted Arc Guarantee (NO 50/50!)</span>
          <span class="rule-chip">🔑 Tri-Key Arc Research Program</span>
          <span class="rule-chip">📊 Base Rates: 0.8% (S-Rank), 6.0% (A-Rank)</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  }

  const statsHtml = `
    <div class="stats-row">
      <div class="stats-card">
        <div class="label">Total Rolls</div>
        <div class="value accent">${gStats.total_pulls ?? 0}</div>
      </div>
      <div class="stats-card highlight-pity">
        <div class="label">Current Pity</div>
        <div class="value purple">${currentPity} <span style="font-size:0.95rem;color:var(--text-muted);font-weight:500">/ ${hardPity}</span></div>
      </div>
      <div class="stats-card">
        <div class="label">Rolls Since S-Rank</div>
        <div class="value">${gStats.pulls_since_last_top ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">S-Rank (5★) Count</div>
        <div class="value gold">${gStats.top_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">A-Rank (4★) Count</div>
        <div class="value purple">${gStats.second_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">👤 Characters</div>
        <div class="value cyan">${gStats.char_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">🔮 Arcs</div>
        <div class="value purple">${gStats.arc_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">🪂 Gliders</div>
        <div class="value cyan">${gStats.glider_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">📦 Items</div>
        <div class="value purple">${gStats.item_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">🎁 Point Gifts</div>
        <div class="value gold">${gStats.gift_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">Avg / S-Rank</div>
        <div class="value">${gStats.avg_pulls_per_top ?? '—'}</div>
      </div>
      <div class="stats-card">
        <div class="label">Guarantee State</div>
        <div class="value green">100% (No 50/50)</div>
      </div>
    </div>
  `;

  container.innerHTML = `<div class="min-group-card">${renderMinGroupHeaderHtml(group, gStats, hardPity, `Soft pity at ~70 · Hard guarantee at ${hardPity} · 100% Featured (No 50/50)`)}
    <div id="nte-history-table-container">
      <div class="loading-state">
        <div class="loading-spinner"></div>
        <p>Loading history records…</p>
      </div>
    </div>
  </div>`;

  loadNteHistory(group.id, _nteCurrentBanner, _nteCurrentPage.offset);
}

async function loadNteHistory(groupId, bannerId, offset = 0) {
  const limit = _nteCurrentPage.limit || 25;
  const container = document.getElementById('nte-history-table-container');
  if (!container) return;

  try {
    let url = `/api/games/nte/history?group=${encodeURIComponent(groupId)}&limit=500&offset=0`;
    if (bannerId) url += `&banner=${encodeURIComponent(bannerId)}`;
    const data = await API.get(url);
    _nteRawHistoryCache = data.pulls || [];
    renderNteHistoryTable();
  } catch (e) {
    container.innerHTML = `<div class="error-banner">Failed to load history: ${escHtml(e.message)}</div>`;
  }
}

function setNteItemTypeFilter(type) {
  _nteItemTypeFilter = type;
  _nteCurrentPage.offset = 0;
  renderNteHistoryTable();
}

function renderNteHistoryTable() {
  const container = document.getElementById('nte-history-table-container');
  if (!container) return;

  const q = (_nteHistorySearchQuery || '').trim().toLowerCase();
  const filtered = _nteRawHistoryCache.filter(p => {
    // Category filter
    if (_nteItemTypeFilter === 'character') {
      const isGift = p.item_type === 'gift' || p.kind === 'points_gift' || p.is_free || (p.raw_json && p.raw_json.includes('Points Gift'));
      if (isGift || !(p.item_type === 'character' || p.endpoint === 'char')) return false;
    } else if (_nteItemTypeFilter === 'weapon') {
      const isGift = p.item_type === 'gift' || p.kind === 'points_gift' || p.is_free || (p.raw_json && p.raw_json.includes('Points Gift'));
      if (isGift || !(p.item_type === 'weapon' || p.item_type === 'arc' || p.endpoint === 'weapon')) return false;
    } else if (_nteItemTypeFilter === 'glider') {
      const isGift = p.item_type === 'gift' || p.kind === 'points_gift' || p.is_free;
      if (isGift || !(p.item_type === 'glider' || p.endpoint === 'glider')) return false;
    } else if (_nteItemTypeFilter === 'item') {
      const isGift = p.item_type === 'gift' || p.kind === 'points_gift' || p.is_free;
      if (isGift || !(p.item_type === 'item' || p.endpoint === 'item')) return false;
    } else if (_nteItemTypeFilter === 'gift') {
      const isGift = p.item_type === 'gift' || p.kind === 'points_gift' || p.is_free || (p.raw_json && p.raw_json.includes('Points Gift'));
      if (!isGift) return false;
    }

    if (!q) return true;
    return (p.item_name || '').toLowerCase().includes(q) ||
           (p.banner_name || '').toLowerCase().includes(q) ||
           String(p.rarity).includes(q);
  });

  const total = filtered.length;
  const limit = _nteCurrentPage.limit || 25;
  const offset = Math.min(_nteCurrentPage.offset, Math.max(0, Math.floor((total - 1) / limit) * limit));
  _nteCurrentPage.offset = offset;
  const pagePulls = filtered.slice(offset, offset + limit);

  // Compute category totals in current cache for filter chips
  const totalInCache = _nteRawHistoryCache.length;
  const charsInCache = _nteRawHistoryCache.filter(p => !p.is_free && p.kind !== 'points_gift' && (p.item_type === 'character' || p.endpoint === 'char')).length;
  const arcsInCache = _nteRawHistoryCache.filter(p => !p.is_free && p.kind !== 'points_gift' && (p.item_type === 'weapon' || p.item_type === 'arc' || p.endpoint === 'weapon')).length;
  const glidersInCache = _nteRawHistoryCache.filter(p => !p.is_free && p.kind !== 'points_gift' && (p.item_type === 'glider' || p.endpoint === 'glider')).length;
  const itemsInCache = _nteRawHistoryCache.filter(p => !p.is_free && p.kind !== 'points_gift' && (p.item_type === 'item' || p.endpoint === 'item')).length;
  const giftsInCache = _nteRawHistoryCache.filter(p => p.item_type === 'gift' || p.kind === 'points_gift' || p.is_free || (p.raw_json && p.raw_json.includes('Points Gift'))).length;

  const rows = pagePulls.map(p => {
    const visual = getItemVisual(p.item_name);
    const avatarSrc = getAvatarSrc('nte', p.item_name);
    const rarityLabel = p.rarity === 5 ? 'S-Rank (5★)' : (p.rarity === 4 ? 'A-Rank (4★)' : 'B-Rank (3★)');
    const rarityBadgeClass = p.rarity === 5 ? 'rarity-5' : (p.rarity === 4 ? 'rarity-4' : '');
    const pityVal = p.pity != null ? p.pity : (p.pity_before != null ? p.pity_before + 1 : (p.pity_after != null ? p.pity_after : '—'));
    const pityClass = (typeof pityVal === 'number' && pityVal <= 35) ? 'pity-early' : ((typeof pityVal === 'number' && pityVal <= 70) ? 'pity-mid' : 'pity-late');

    const isGiftRow = p.item_type === 'gift' || p.kind === 'points_gift' || p.is_free || (p.raw_json && p.raw_json.includes('Points Gift'));
    const isChar = (p.item_type === 'character' || p.endpoint === 'char') && !isGiftRow;
    const isGlider = (p.item_type === 'glider' || p.endpoint === 'glider') && !isGiftRow;
    const isItem = (p.item_type === 'item' || p.endpoint === 'item') && !isGiftRow;

    let typeBadge = '';
    if (isGiftRow) {
      typeBadge = '<span class="badge" style="background:rgba(234,179,8,0.15);color:#facc15;border:1px solid rgba(234,179,8,0.3);margin-left:6px;font-size:0.68rem">🎁 Point Gift</span>';
    } else if (isGlider) {
      typeBadge = '<span class="badge" style="background:rgba(14,165,233,0.15);color:#38bdf8;border:1px solid rgba(14,165,233,0.3);margin-left:6px;font-size:0.68rem">🪂 Glider</span>';
    } else if (isItem) {
      typeBadge = '<span class="badge" style="background:rgba(168,85,247,0.15);color:#c084fc;border:1px solid rgba(168,85,247,0.3);margin-left:6px;font-size:0.68rem">📦 Item</span>';
    } else if (isChar) {
      typeBadge = '<span class="badge" style="background:rgba(56,189,248,0.12);color:#38bdf8;border:1px solid rgba(56,189,248,0.25);margin-left:6px;font-size:0.68rem">👤 Character</span>';
    } else {
      typeBadge = '<span class="badge" style="background:rgba(168,85,247,0.12);color:#c084fc;border:1px solid rgba(168,85,247,0.25);margin-left:6px;font-size:0.68rem">🔮 Arc</span>';
    }

    const qtyVal = p.quantity || (p.raw_json && (() => { try { return JSON.parse(p.raw_json).quantity; } catch(e){ return 1; } })()) || 1;
    const qtyBadge = qtyVal > 1 ? `<span class="badge" style="background:rgba(168,85,247,0.18);color:#d8b4fe;border:1px solid rgba(168,85,247,0.35);margin-left:6px;font-size:0.68rem">×${qtyVal}</span>` : '';

    let pityCellHtml = '';
    if (isGiftRow) {
      pityCellHtml = '<span style="color:var(--text-muted);font-size:0.85rem">—</span>';
    } else {
      pityCellHtml = `<span class="pity-number ${pityClass}">${pityVal} <span style="font-size:0.7rem;color:var(--text-muted)">/${_nteCurrentHardPity}</span></span>`;
    }

    const rollNoDisplay = (p.pull_no != null && p.pull_no > 0) ? `#${p.pull_no}` : ((p.pull_number != null && p.pull_number > 0) ? `#${p.pull_number}` : '—');

    return `
      <tr class="${p.rarity === 5 ? 'is-max-rarity' : ''}">
        <td class="pull-num-cell">${rollNoDisplay}</td>
        <td>
          <div class="item-name-cell">
            <div class="mini-avatar" style="background:${visual.bg}">
              <span class="mini-glyph" style="color:${visual.color}">${visual.glyph}</span>
              <img class="avatar-img" src="${avatarSrc}" alt="${escHtml(p.item_name)}" onload="this.parentElement.classList.add('has-img')" onerror="this.remove()" loading="lazy" />
            </div>
            <span class="item-name-text ${p.rarity === 5 ? 'gold' : (p.rarity === 4 ? 'purple' : '')}">${escHtml(p.item_name)}</span>
            ${qtyBadge}
            ${typeBadge}
          </div>
        </td>
        <td><span class="badge ${rarityBadgeClass}">${rarityLabel}</span></td>
        <td>${pityCellHtml}</td>
        <td class="ts-cell" style="color:var(--text-muted);font-size:0.76rem">${escHtml(p.banner_name || p.pool_type || '—')}</td>
        <td class="ts-cell">${fmtTs(p.ts_ms)}</td>
      </tr>
    `;
  }).join('');

  const pageCount = Math.ceil(total / limit) || 1;
  const curPage = Math.floor(offset / limit);

  const paginationHtml = `
    <div class="pagination">
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="paginateNteHistory(0)">
        |‹
      </button>
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="paginateNteHistory(${Math.max(0, offset - limit)})">
        ‹ Prev
      </button>
      <span style="font-size:0.82rem;color:var(--text-secondary);font-family:'JetBrains Mono',monospace">
        Page ${curPage + 1} of ${pageCount} · ${total} records
      </span>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="paginateNteHistory(${offset + limit})">
        Next ›
      </button>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="paginateNteHistory(${(pageCount - 1) * limit})">
        ›|
      </button>
    </div>
  `;

  container.innerHTML = `
    <div class="pull-table-wrap">
      <div class="table-toolbar" style="flex-wrap:wrap;gap:12px;justify-content:space-between">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <div class="table-search-wrap">
            <span class="search-icon">🔍</span>
            <input type="text"
                   placeholder="Search by character, arc, glider, or item…"
                   value="${escHtml(_nteHistorySearchQuery)}"
                   oninput="onNteHistorySearch(this.value)" />
          </div>
          <!-- NTE Category Filter Pills -->
          <div class="nte-type-pills">
            <button class="btn btn-sm ${_nteItemTypeFilter === 'all' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setNteItemTypeFilter('all')">
              All (${totalInCache})
            </button>
            <button class="btn btn-sm ${_nteItemTypeFilter === 'character' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setNteItemTypeFilter('character')">
              👤 Characters (${charsInCache})
            </button>
            <button class="btn btn-sm ${_nteItemTypeFilter === 'weapon' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setNteItemTypeFilter('weapon')">
              🔮 Arcs (${arcsInCache})
            </button>
            <button class="btn btn-sm ${_nteItemTypeFilter === 'glider' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setNteItemTypeFilter('glider')">
              🪂 Gliders (${glidersInCache})
            </button>
            <button class="btn btn-sm ${_nteItemTypeFilter === 'item' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setNteItemTypeFilter('item')">
              📦 Items (${itemsInCache})
            </button>
            <button class="btn btn-sm ${_nteItemTypeFilter === 'gift' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setNteItemTypeFilter('gift')">
              🎁 Point Gifts (${giftsInCache})
            </button>
          </div>
        </div>

        <div class="table-limit-select">
          <label>Rows:</label>
          <select onchange="onNteHistoryLimitChange(this.value)">
            <option value="10" ${limit === 10 ? 'selected' : ''}>10</option>
            <option value="25" ${limit === 25 ? 'selected' : ''}>25</option>
            <option value="50" ${limit === 50 ? 'selected' : ''}>50</option>
            <option value="100" ${limit === 100 ? 'selected' : ''}>100</option>
          </select>
        </div>
      </div>

      <div style="overflow-x:auto">
        <table>
          <thead>
            <tr>
              <th style="width:70px">Roll No.</th>
              <th>Item Name</th>
              <th style="width:110px">Rarity</th>
              <th style="width:105px">Pity</th>
              <th>Board / Pool</th>
              <th>Date Received</th>
            </tr>
          </thead>
          <tbody>
            ${total > 0 ? rows : `<tr><td colspan="6" style="text-align:center;padding:32px;color:var(--text-muted)">${isCloudReadOnly() ? 'No synced pull records yet.' : 'No pulls recorded yet. Click "Upload Screenshot (AI Scan)" above to import.'}</td></tr>`}
          </tbody>
        </table>
      </div>
      ${paginationHtml}
    </div>
  `;
}

function onNteHistorySearch(val) {
  _nteHistorySearchQuery = val;
  _nteCurrentPage.offset = 0;
  renderNteHistoryTable();
}

function onNteHistoryLimitChange(val) {
  _nteCurrentPage.limit = parseInt(val, 10);
  _nteCurrentPage.offset = 0;
  renderNteHistoryTable();
}

function paginateNteHistory(newOffset) {
  _nteCurrentPage.offset = newOffset;
  renderNteHistoryTable();
}

// ═══════════════════════════════════════════════════════════════════
// ─── Neverness to Everness Screenshot Upload & AI Scanner ─────────
// ═══════════════════════════════════════════════════════════════════
function openScreenshotModal(gameId = 'nte') {
  if (isCloudReadOnly()) return;
  const modal = document.getElementById('screenshot-modal');
  if (!modal) return;

  resetScreenshotModal();
  modal.style.display = 'flex';
  updateScannerProviderBadge();
  setupScreenshotPasteListener();
  setupScreenshotDropZone();
}

function closeScreenshotModal() {
  const modal = document.getElementById('screenshot-modal');
  if (modal) modal.style.display = 'none';
  removeScreenshotPasteListener();
}

function resetScreenshotModal() {
  _selectedScreenshotFile = null;
  _selectedScreenshotBase64 = null;
  _extractedPullsCache = [];

  const dropZone = document.getElementById('screenshot-drop-zone');
  const dropWrapper = document.getElementById('screenshot-upload-zone-wrapper');
  const prevWrapper = document.getElementById('screenshot-preview-wrapper');
  const revWrapper = document.getElementById('screenshot-review-wrapper');
  const fileInput = document.getElementById('input-screenshot-file');

  if (dropZone) dropZone.classList.remove('dragover');
  if (dropWrapper) dropWrapper.style.display = 'block';
  if (prevWrapper) prevWrapper.style.display = 'none';
  if (revWrapper) revWrapper.style.display = 'none';
  if (fileInput) fileInput.value = '';
}

// ─── Screenshot Drag & Drop Handlers ──────────────────────────────
function setupScreenshotDropZone() {
  const dropZone = document.getElementById('screenshot-drop-zone');
  const uploadWrapper = document.getElementById('screenshot-upload-zone-wrapper');
  if (!dropZone) return;

  if (dropZone.dataset.dropInitialized === 'true') return;
  dropZone.dataset.dropInitialized = 'true';

  let dragCounter = 0;

  dropZone.addEventListener('dragenter', (e) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter++;
    if (e.dataTransfer) {
      e.dataTransfer.dropEffect = 'copy';
    }
    dropZone.classList.add('dragover');
  }, false);

  dropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer) {
      e.dataTransfer.dropEffect = 'copy';
    }
    dropZone.classList.add('dragover');
  }, false);

  dropZone.addEventListener('dragleave', (e) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter--;
    if (dragCounter <= 0) {
      dragCounter = 0;
      dropZone.classList.remove('dragover');
    }
  }, false);

  dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter = 0;
    dropZone.classList.remove('dragover');

    const files = e.dataTransfer?.files;
    if (!files || files.length === 0) return;
    processSelectedScreenshotFile(files[0]);
  }, false);

  // Fallback: allow dropping anywhere on the upload wrapper when modal is open
  if (uploadWrapper) {
    uploadWrapper.addEventListener('dragover', (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
    }, false);

    uploadWrapper.addEventListener('drop', (e) => {
      e.preventDefault();
      e.stopPropagation();
      dragCounter = 0;
      dropZone.classList.remove('dragover');
      const files = e.dataTransfer?.files;
      if (files && files.length > 0) {
        processSelectedScreenshotFile(files[0]);
      }
    }, false);
  }
}

function setupScreenshotPasteListener() {
  window.addEventListener('paste', handleScreenshotPaste);
}

function removeScreenshotPasteListener() {
  window.removeEventListener('paste', handleScreenshotPaste);
}

function handleScreenshotPaste(e) {
  const modal = document.getElementById('screenshot-modal');
  if (!modal || modal.style.display === 'none') return;

  const items = e.clipboardData?.items;
  if (!items) return;

  for (let i = 0; i < items.length; i++) {
    if (items[i].type.indexOf('image') !== -1) {
      const file = items[i].getAsFile();
      if (file) {
        processSelectedScreenshotFile(file);
        break;
      }
    }
  }
}

function handleScreenshotFileSelected(event) {
  const files = event.target?.files || event.dataTransfer?.files;
  if (!files || files.length === 0) return;
  processSelectedScreenshotFile(files[0]);
}

function processSelectedScreenshotFile(file) {
  if (!file) return;

  const isImage = (file.type && file.type.startsWith('image/')) ||
                  /\.(png|jpe?g|webp|bmp|gif|avif)$/i.test(file.name || '');
  if (!isImage) {
    toast('Please upload an image file (PNG, JPG, WebP)', 'warning');
    return;
  }

  _selectedScreenshotFile = file;
  const reader = new FileReader();

  const nameEl = document.getElementById('screenshot-file-name');
  const sizeEl = document.getElementById('screenshot-file-size');
  const thumbEl = document.getElementById('screenshot-preview-thumb');
  const dropWrapper = document.getElementById('screenshot-upload-zone-wrapper');
  const prevWrapper = document.getElementById('screenshot-preview-wrapper');
  const scanState = document.getElementById('screenshot-scanning-state');
  const actionsBar = document.getElementById('screenshot-actions-bar');

  if (nameEl) nameEl.textContent = file.name || 'Screenshot';
  if (sizeEl) sizeEl.textContent = `${(file.size / 1024).toFixed(1)} KB`;

  reader.onload = (e) => {
    _selectedScreenshotBase64 = e.target.result;
    if (thumbEl) thumbEl.src = _selectedScreenshotBase64;
    if (dropWrapper) dropWrapper.style.display = 'none';
    if (prevWrapper) prevWrapper.style.display = 'block';
    if (scanState) scanState.style.display = 'flex';
    if (actionsBar) actionsBar.style.display = 'none';

    // Auto trigger AI extraction
    analyzeScreenshotWithAi();
  };
  reader.onerror = () => {
    toast('Could not read image file', 'error');
  };
  reader.readAsDataURL(file);
}

async function triggerNteDemoScan() {
  const dropWrapper = document.getElementById('screenshot-upload-zone-wrapper');
  const prevWrapper = document.getElementById('screenshot-preview-wrapper');
  const thumbEl = document.getElementById('screenshot-preview-thumb');
  const nameEl = document.getElementById('screenshot-file-name');
  const sizeEl = document.getElementById('screenshot-file-size');
  const scanState = document.getElementById('screenshot-scanning-state');

  if (dropWrapper) dropWrapper.style.display = 'none';
  if (prevWrapper) prevWrapper.style.display = 'block';
  if (thumbEl) thumbEl.src = 'assets/sample_nte_screenshot.png';
  if (nameEl) nameEl.textContent = 'nte_dice_roll_records.png (Sample)';
  if (sizeEl) sizeEl.textContent = '388 KB';
  if (scanState) scanState.style.display = 'flex';

  try {
    const res = await API.post('/api/games/nte/parse_screenshot', { demo: true });
    if (res && res.success) {
      setTimeout(() => {
        renderExtractedPullsReview(res.pulls || []);
      }, 700);
    }
  } catch (err) {
    toast(`Demo failed: ${err.message}`, 'error');
    resetScreenshotModal();
  }
}

async function analyzeScreenshotWithAi() {
  const scanState = document.getElementById('screenshot-scanning-state');
  const actionsBar = document.getElementById('screenshot-actions-bar');
  const statusText = document.getElementById('screenshot-scan-status-text');

  if (scanState) scanState.style.display = 'flex';
  if (actionsBar) actionsBar.style.display = 'none';
  if (statusText) statusText.textContent = 'Analyzing screenshot with AI Vision… extracting pulls, rarities, dates, and banners.';

  try {
    const payload = { image: _selectedScreenshotBase64 };
    const res = await API.post('/api/games/nte/parse_screenshot', payload);

    if (res.needs_api_key) {
      toast('Please set up your Vision AI key (Google Gemini Free tier available)', 'warning', 5000);
      if (statusText) statusText.textContent = 'API key required. Click "AI Settings" to add your free Gemini key.';
      if (actionsBar) actionsBar.style.display = 'flex';
      openAiSettingsModal();
      return;
    }

    if (!res.success) {
      toast(`AI Extraction failed: ${res.error}`, 'error');
      if (statusText) statusText.textContent = `Error: ${res.error}`;
      if (actionsBar) actionsBar.style.display = 'flex';
      return;
    }

    renderExtractedPullsReview(res.pulls || []);
  } catch (err) {
    toast(`Extraction error: ${err.message}`, 'error');
    if (statusText) statusText.textContent = `Error: ${err.message}`;
    if (actionsBar) actionsBar.style.display = 'flex';
  }
}

function renderExtractedPullsReview(pulls) {
  _extractedPullsCache = JSON.parse(JSON.stringify(pulls));

  const prevWrapper = document.getElementById('screenshot-preview-wrapper');
  const revWrapper = document.getElementById('screenshot-review-wrapper');
  const tbody = document.getElementById('screenshot-review-tbody');

  if (prevWrapper) prevWrapper.style.display = 'none';
  if (revWrapper) revWrapper.style.display = 'block';

  renderReviewTableRows();
  updateReviewSummaryChips();
}

function renderReviewTableRows() {
  const tbody = document.getElementById('screenshot-review-tbody');
  if (!tbody) return;

  if (_extractedPullsCache.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:24px;color:var(--text-muted)">No pulls in review queue. Click "+ Add Pull Row" below to add one.</td></tr>`;
    return;
  }

  tbody.innerHTML = _extractedPullsCache.map((p, idx) => {
    const tsStr = p.ts_ms ? fmtTs(p.ts_ms) : (p.timestamp || p.time || '');
    const isGift = Boolean(
      p.is_gift ||
      p.is_free ||
      p.kind === 'points_gift' ||
      p.kind === 'gift' ||
      p.item_type === 'gift' ||
      (p.roll_result && String(p.roll_result).toLowerCase().includes('point')) ||
      (p.roll_result && String(p.roll_result).toLowerCase().includes('gift')) ||
      (p.raw_item_name && String(p.raw_item_name).toLowerCase().startsWith('gift'))
    );

    let typeVal = 'weapon';
    if (isGift) {
      typeVal = 'points_gift';
    } else if (p.item_type === 'character' || p.endpoint === 'char') {
      typeVal = 'character';
    } else if (p.item_type === 'glider' || p.endpoint === 'glider') {
      typeVal = 'glider';
    } else if (p.item_type === 'item' || p.endpoint === 'item') {
      typeVal = 'item';
    } else {
      typeVal = 'weapon';
    }

    const qtyVal = p.quantity || (p.raw_json && (() => { try { return JSON.parse(p.raw_json).quantity; } catch(e){ return 1; } })()) || 1;

    return `
      <tr style="${isGift ? 'background: rgba(234, 179, 8, 0.05);' : ''}">
        <td style="color:var(--text-muted);font-weight:600;">#${idx + 1}</td>
        <td>
          <input type="text" class="review-input" value="${escHtml(tsStr)}"
                 onchange="updateReviewRow(${idx}, 'time', this.value)" />
        </td>
        <td>
          <select class="review-select" onchange="updateReviewRow(${idx}, 'pool_type', this.value)">
            <option value="limited_char" ${p.pool_type === 'limited_char' ? 'selected' : ''}>Limited Character</option>
            <option value="standard" ${p.pool_type === 'standard' ? 'selected' : ''}>Standard Board</option>
            <option value="arc_weapon" ${p.pool_type === 'arc_weapon' ? 'selected' : ''}>Arc Research Program</option>
          </select>
        </td>
        <td>
          <div style="display:flex;align-items:center;gap:6px;">
            <input type="text" class="review-input" value="${escHtml(p.item_name || '')}"
                   onchange="updateReviewRow(${idx}, 'item_name', this.value)"
                   style="flex:1;font-weight:600;color:${p.rarity === 5 ? '#fbbf24' : (p.rarity === 4 ? '#c084fc' : '#f8fafc')}" />
            ${qtyVal > 1 ? `<span class="badge" style="background:rgba(168,85,247,0.18);color:#d8b4fe;border:1px solid rgba(168,85,247,0.35);font-size:0.72rem;white-space:nowrap;flex-shrink:0;">×${qtyVal}</span>` : ''}
            ${isGift ? '<span class="badge" style="background:rgba(234,179,8,0.18);color:#facc15;border:1px solid rgba(234,179,8,0.35);font-size:0.7rem;white-space:nowrap;flex-shrink:0;">🎁 Gift</span>' : ''}
          </div>
        </td>
        <td>
          <select class="review-select" onchange="updateReviewRow(${idx}, 'rarity', this.value)">
            <option value="5" ${p.rarity === 5 ? 'selected' : ''}>S-Rank (5★)</option>
            <option value="4" ${p.rarity === 4 ? 'selected' : ''}>A-Rank (4★)</option>
            <option value="3" ${p.rarity === 3 ? 'selected' : ''}>B-Rank (3★)</option>
          </select>
        </td>
        <td>
          <select class="review-select" onchange="updateReviewRow(${idx}, 'type_choice', this.value)" style="${isGift ? 'border-color:rgba(234,179,8,0.5);color:#facc15;font-weight:600;' : ''}">
            <option value="character" ${typeVal === 'character' ? 'selected' : ''}>👤 Character</option>
            <option value="weapon" ${typeVal === 'weapon' ? 'selected' : ''}>🔮 Arc / Weapon</option>
            <option value="glider" ${typeVal === 'glider' ? 'selected' : ''}>🪂 Glider</option>
            <option value="item" ${typeVal === 'item' ? 'selected' : ''}>📦 Item</option>
            <option value="points_gift" ${typeVal === 'points_gift' ? 'selected' : ''}>🎁 Points Gift</option>
          </select>
        </td>
        <td>
          <select class="review-select" onchange="updateReviewRow(${idx}, 'roll_source', this.value)" style="${isGift ? 'border-color:rgba(234,179,8,0.55);background:rgba(234,179,8,0.12);color:#facc15;font-weight:600;' : 'color:var(--text-secondary);'}">
            <option value="draw" ${!isGift ? 'selected' : ''}>🎲 Dice Roll</option>
            <option value="points_gift" ${isGift ? 'selected' : ''}>🎁 Points Gift</option>
          </select>
        </td>
        <td style="text-align:center;">
          <button class="btn-icon-delete" onclick="deleteReviewRow(${idx})" title="Remove pull">✕</button>
        </td>
      </tr>
    `;
  }).join('');
}

function updateReviewRow(idx, field, val) {
  if (!_extractedPullsCache[idx]) return;
  const p = _extractedPullsCache[idx];

  if (field === 'rarity') {
    p.rarity = parseInt(val, 10);
  } else if (field === 'time') {
    p.time = val;
  } else if (field === 'type_choice') {
    if (val === 'character') {
      p.item_type = 'character';
      p.endpoint = 'char';
      p.is_gift = false;
      p.is_free = 0;
      p.kind = 'draw';
      p.roll_result = 'Dice Roll';
    } else if (val === 'weapon') {
      p.item_type = 'weapon';
      p.endpoint = 'weapon';
      p.is_gift = false;
      p.is_free = 0;
      p.kind = 'draw';
      p.roll_result = 'Dice Roll';
    } else if (val === 'glider') {
      p.item_type = 'glider';
      p.endpoint = 'glider';
      p.is_gift = false;
      p.is_free = 0;
      p.kind = 'draw';
      p.roll_result = 'Dice Roll';
    } else if (val === 'item') {
      p.item_type = 'item';
      p.endpoint = 'item';
      p.is_gift = false;
      p.is_free = 0;
      p.kind = 'draw';
      p.roll_result = 'Dice Roll';
    } else if (val === 'points_gift') {
      p.item_type = 'gift';
      p.endpoint = 'gift';
      p.is_gift = true;
      p.is_free = 1;
      p.kind = 'points_gift';
      p.roll_result = 'Points Gift';
    }
    renderReviewTableRows();
  } else if (field === 'roll_source') {
    if (val === 'points_gift') {
      p.is_gift = true;
      p.is_free = 1;
      p.kind = 'points_gift';
      p.roll_result = 'Points Gift';
    } else {
      p.is_gift = false;
      p.is_free = 0;
      p.kind = 'draw';
      p.roll_result = 'Dice Roll';
      if (p.item_type === 'gift') {
        p.item_type = 'weapon';
      }
    }
    renderReviewTableRows();
  } else {
    p[field] = val;
  }
  updateReviewSummaryChips();
}

function deleteReviewRow(idx) {
  _extractedPullsCache.splice(idx, 1);
  renderReviewTableRows();
  updateReviewSummaryChips();
}

function addReviewRow() {
  const now = new Date();
  const pad = n => String(n).padStart(2, '0');
  const nowStr = `${now.getFullYear()}-${pad(now.getMonth()+1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:00`;

  _extractedPullsCache.push({
    item_name: 'Watch Your Heads!',
    rarity: 4,
    item_type: 'weapon',
    is_gift: true,
    is_free: 1,
    kind: 'points_gift',
    roll_result: 'Points Gift',
    pool_type: 'limited_char',
    banner_name: 'Limited Board',
    time: nowStr,
  });

  renderReviewTableRows();
  updateReviewSummaryChips();
}

function updateReviewSummaryChips() {
  const chipsEl = document.getElementById('review-summary-chips');
  const badgeEl = document.getElementById('review-batch-badge');
  if (!chipsEl) return;

  const total = _extractedPullsCache.length;
  const sCount = _extractedPullsCache.filter(p => p.rarity === 5).length;
  const aCount = _extractedPullsCache.filter(p => p.rarity === 4).length;
  const bCount = _extractedPullsCache.filter(p => p.rarity === 3).length;
  const giftCount = _extractedPullsCache.filter(p => p.is_gift || p.is_free || p.kind === 'points_gift').length;

  if (badgeEl) badgeEl.textContent = `${total} Pulls Extracted`;

  chipsEl.innerHTML = `
    <span>Total: <strong style="color:var(--text)">${total}</strong></span>
    <span>·</span>
    <span style="color:var(--gold)">S-Rank: <strong>${sCount}</strong></span>
    <span>·</span>
    <span style="color:var(--purple)">A-Rank: <strong>${aCount}</strong></span>
    <span>·</span>
    <span style="color:var(--muted)">B-Rank: <strong>${bCount}</strong></span>
    ${giftCount > 0 ? `<span>·</span><span style="color:#facc15">🎁 Points Gift: <strong>${giftCount} (Free)</strong></span>` : ''}
  `;
}

async function saveReviewedPullsToDb() {
  if (_extractedPullsCache.length === 0) {
    toast('No pulls to save', 'warning');
    return;
  }

  const btn = document.getElementById('btn-save-reviewed-pulls');
  const btnText = document.getElementById('btn-save-reviewed-text');
  if (btn) btn.disabled = true;
  if (btnText) btnText.textContent = 'Saving to Database…';

  try {
    const res = await API.post('/api/games/nte/save_pulls', { pulls: _extractedPullsCache });
    if (res && res.success) {
      toast(`✓ ${res.message || `Saved ${res.saved_count} pulls`}`, 'success');
      closeScreenshotModal();
      await refreshNteData();
      updateTopBarStats();
    } else {
      toast(`Save failed: ${res?.error || 'Unknown error'}`, 'error');
    }
  } catch (err) {
    toast(`Error saving pulls: ${err.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
    if (btnText) btnText.textContent = 'Save Pulls to History';
  }
}

// ═══════════════════════════════════════════════════════════════════
// ─── Silver Palace Full View ──────────────────────────────────────
// ═══════════════════════════════════════════════════════════════════
async function ensureSilverPalaceCatalog() {
  if (_spCatalogCache) return _spCatalogCache;
  try {
    const cat = await API.get('/api/games/silver_palace/catalog');
    _spCatalogCache = cat || {};
    _spCharMap = {};
    _spMotiveMap = {};
    (cat?.characters?.characters || []).forEach(c => {
      if (c.name) _spCharMap[c.name.toLowerCase()] = c;
    });
    (cat?.motives || []).forEach(m => {
      if (m.name) _spMotiveMap[m.name.toLowerCase()] = m;
    });
  } catch (_) {
    _spCatalogCache = {};
  }
  return _spCatalogCache;
}

function getSilverPalaceCharMeta(itemName) {
  if (!itemName) return null;
  return _spCharMap[itemName.trim().toLowerCase()] || null;
}

async function loadSilverPalaceFullView() {
  const gameId = 'silver_palace';
  const refreshBtn = document.getElementById('silver_palace-refresh-btn');
  if (refreshBtn) {
    refreshBtn.onclick = () => triggerRefresh(gameId);
  }

  if (!isCloudReadOnly()) {
    try {
      const status = await API.get(`/api/games/${gameId}/refresh/status`);
      if (status && status.state === 'running') {
        setRefreshRunning(true, gameId);
        updateRefreshUI(status, gameId);
        startPolling(gameId);
      } else {
        setRefreshRunning(false, gameId);
      }
    } catch (_) {}
    checkAndDisplayRunningStatus(gameId);
  } else {
    updateGameRunningBadge(gameId, false);
  }
  await ensureSilverPalaceCatalog();
  await refreshSilverPalaceData();
}

async function refreshSilverPalaceData() {
  const gameId = 'silver_palace';
  const tabContent = document.getElementById('silver_palace-tab-content');

  try {
    await ensureSilverPalaceCatalog();
    const [groupsData, statsData] = await Promise.all([
      API.get(`/api/games/${gameId}/groups`),
      API.get(`/api/games/${gameId}/stats`),
    ]);

    _spGroupsCache = groupsData;
    _spStatsCache = statsData;

    renderSilverPalaceAnalyticsCards(statsData);
    renderSilverPalaceRecentDropsGallery();
    renderSilverPalaceGroups();
    updateTopBarStats();
  } catch (e) {
    if (tabContent) {
      tabContent.innerHTML = `<div class="error-banner">Failed to load Silver Palace data: ${escHtml(e.message)}</div>`;
    }
  }
}

function renderSilverPalaceAnalyticsCards(stats) {
  const luck = stats?.luck_rating;
  if (!luck) return;

  const breakdown = stats?.item_breakdown || {};
  const setText = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };

  setText('silver_palace-ov-total-pulls', (luck.total_pulls || 0).toLocaleString());
  setText('silver_palace-ov-total-currency', `${(luck.total_currency_equiv || 0).toLocaleString()} Reactor Crystal`);
  setText('silver_palace-ov-top-pulls', luck.top_pulls_count || 0);
  setText('silver_palace-ov-second-pulls', luck.second_pulls_count || 0);
  setText('silver_palace-ov-chars', breakdown.characters || 0);
  setText('silver_palace-ov-motives', breakdown.arcs || 0);

  const avgPityEl = document.getElementById('silver_palace-luck-avg-pity');
  const barPityEl = document.getElementById('silver_palace-luck-bar-pity');
  const ratioEl = document.getElementById('silver_palace-luck-ratio');
  const barRatioEl = document.getElementById('silver_palace-luck-bar-ratio');
  const fFiftyEl = document.getElementById('silver_palace-luck-5050');
  const barFiftyEl = document.getElementById('silver_palace-luck-bar-5050');
  const overallBadgeEl = document.getElementById('silver_palace-luck-overall-badge');

  if (avgPityEl) avgPityEl.textContent = luck.avg_featured_pity || '—';
  if (barPityEl) {
    const pityPct = Math.max(10, Math.min(100, 100 - ((luck.avg_featured_pity || 60) / 80) * 100));
    barPityEl.style.width = `${pityPct}%`;
  }

  if (ratioEl) ratioEl.textContent = `${luck.pull_ratio || 0}%`;
  if (barRatioEl) {
    const rPct = Math.min(100, Math.max(10, ((luck.pull_ratio || 1.0) / 3.0) * 100));
    barRatioEl.style.width = `${rPct}%`;
  }

  if (fFiftyEl) fFiftyEl.textContent = luck.fifty_fifty_won_pct != null ? `${luck.fifty_fifty_won_pct}%` : 'N/A';
  if (barFiftyEl) barFiftyEl.style.width = `${luck.fifty_fifty_won_pct || 50}%`;

  if (overallBadgeEl) {
    const winPct = luck.fifty_fifty_won_pct ?? 50;
    const avgP = luck.avg_featured_pity ?? 60;
    if (winPct >= 60 || avgP <= 45) {
      overallBadgeEl.textContent = 'Blessed ✨';
      overallBadgeEl.style.background = 'rgba(52, 211, 153, 0.2)';
      overallBadgeEl.style.color = '#34d399';
    } else if (winPct >= 50 || avgP <= 55) {
      overallBadgeEl.textContent = 'Lucky 🔥';
      overallBadgeEl.style.background = 'rgba(245, 158, 11, 0.2)';
      overallBadgeEl.style.color = '#fbbf24';
    } else {
      overallBadgeEl.textContent = 'Balanced ⚖';
      overallBadgeEl.style.background = 'rgba(148, 163, 184, 0.2)';
      overallBadgeEl.style.color = '#94a3b8';
    }
  }
}

function setSilverPalaceDropRarityFilter(rarity) {
  _spDropFilterRarity = rarity;
  _spDropGalleryPage = 0;
  const btn5 = document.getElementById('silver_palace-btn-filter-5');
  const btn4 = document.getElementById('silver_palace-btn-filter-4');
  if (btn5) btn5.classList.toggle('active', rarity === 5);
  if (btn4) btn4.classList.toggle('active', rarity === 4);
  renderSilverPalaceRecentDropsGallery();
}

function prevSilverPalaceDropPage() {
  if (_spDropGalleryPage > 0) {
    _spDropGalleryPage--;
    renderSilverPalaceRecentDropsGallery();
  }
}

function nextSilverPalaceDropPage() {
  const drops = (_spStatsCache?.recent_drops || []).filter(d => d.rarity === _spDropFilterRarity);
  const maxPage = Math.ceil(drops.length / SP_DROP_PAGE_SIZE) - 1;
  if (_spDropGalleryPage < maxPage) {
    _spDropGalleryPage++;
    renderSilverPalaceRecentDropsGallery();
  }
}

function renderSilverPalaceRecentDropsGallery() {
  const container = document.getElementById('silver_palace-drops-gallery');
  const countLabel = document.getElementById('silver_palace-drops-count-label');
  const prevBtn = document.getElementById('silver_palace-drops-prev-btn');
  const nextBtn = document.getElementById('silver_palace-drops-next-btn');
  if (!container || !_spStatsCache) return;

  const allFiltered = (_spStatsCache.recent_drops || []).filter(d => d.rarity === _spDropFilterRarity);
  const total = allFiltered.length;

  if (total === 0) {
    container.innerHTML = `<div style="color:var(--text-muted);font-size:0.84rem;padding:12px">No ${_spDropFilterRarity}★ drops recorded yet.</div>`;
    if (countLabel) countLabel.textContent = '0 of 0';
    if (prevBtn) prevBtn.disabled = true;
    if (nextBtn) nextBtn.disabled = true;
    return;
  }

  const startIdx = _spDropGalleryPage * SP_DROP_PAGE_SIZE;
  const endIdx = Math.min(startIdx + SP_DROP_PAGE_SIZE, total);
  const pageDrops = allFiltered.slice(startIdx, endIdx);

  if (countLabel) countLabel.textContent = `${startIdx + 1}–${endIdx} of ${total}`;
  if (prevBtn) prevBtn.disabled = _spDropGalleryPage === 0;
  if (nextBtn) nextBtn.disabled = endIdx >= total;

  container.classList.add('drops-split-wrap');
  container.innerHTML = renderMinDropsSplit('silver_palace', pageDrops, 5, (d) => {
    const charMeta = getSilverPalaceCharMeta(d.item_name);
    return charMeta?.element_name || charMeta?.element || '';
  });
}

function renderSilverPalaceGroups() {
  const tabsContainer = document.getElementById('silver_palace-group-tabs');
  if (!tabsContainer || !_spGroupsCache) return;

  const groupList = _spGroupsCache.groups || [];
  const statsMap = {};
  (_spStatsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });

  if (!_spCurrentTab && groupList.length > 0) {
    _spCurrentTab = groupList[0].id;
  }

  tabsContainer.innerHTML = groupList.map(g => {
    const isActive = g.id === _spCurrentTab;
    return `
      <button class="tab-btn${isActive ? ' active' : ''}"
              id="silver_palace-tab-btn-${g.id}"
              role="tab"
              aria-selected="${isActive}"
              onclick="switchSilverPalaceTab('${g.id}')">
        ${escHtml(g.label)}
      </button>
    `;
  }).join('');

  const activeGroup = groupList.find(g => g.id === _spCurrentTab) || groupList[0];
  if (activeGroup) {
    renderSilverPalaceGroupTabContent(activeGroup, statsMap[activeGroup.id] || {});
  } else {
    const tabContent = document.getElementById('silver_palace-tab-content');
    if (tabContent) {
      tabContent.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🕵️</div>
          <h2>No Revelation Data</h2>
          <p>${isCloudReadOnly() ? 'No synced Revelation records yet.' : 'Click "Auto-Detect &amp; Refresh" or "Import History" to load your pulls.'}</p>
        </div>`;
    }
  }
}

async function switchSilverPalaceTab(groupId) {
  _spCurrentTab = groupId;
  _spCurrentBanner = null;
  _spCurrentPage = { offset: 0, limit: _spCurrentPage.limit || 25 };
  _spHistorySearchQuery = '';
  _spItemTypeFilter = 'all';

  document.querySelectorAll('#silver_palace-group-tabs .tab-btn').forEach(btn => {
    const isActive = btn.id === `silver_palace-tab-btn-${groupId}`;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-selected', isActive);
  });

  const groupList = _spGroupsCache?.groups || [];
  const statsMap = {};
  (_spStatsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });

  const group = groupList.find(g => g.id === groupId);
  if (group) {
    renderSilverPalaceGroupTabContent(group, statsMap[groupId] || {});
  }
}

function renderSilverPalaceGroupTabContent(group, gStats) {
  const el = document.getElementById('silver_palace-tab-content');
  if (!el) return;

  const hardPity = gStats.hard_pity || group.hard_pity || 80;
  let ruleChipsHtml = '';
  if (group.id === 'limited_char') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80 (50/50)</span>
          <span class="rule-chip highlight">⭐ 100 Pulls Featured Guarantee</span>
          <span class="rule-chip purple">👥 Standard 5★: Rex, Gratia, Tinsley, Cynthia II, Morgane</span>
          <span class="rule-chip">🔗 Judgement Shots · Carries Over</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'limited_motive') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⭐ 100% Featured Motive at 80</span>
          <span class="rule-chip">🔗 Deduction Shots · Carries Over</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'debut') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 Guaranteed Standard 5★ within 50 Revelations</span>
          <span class="rule-chip highlight">🎟 A New Curtain Rises (Beginner Banner)</span>
          <span class="rule-chip">🚫 Separate one-time pool</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'standard_char') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">👥 Standard 5★ Characters Pool</span>
          <span class="rule-chip">📊 Simulation Shots · No 50/50</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'standard_motive') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 5★ Hard Pity: 80</span>
          <span class="rule-chip highlight">🎴 Standard 5★ Motives Pool</span>
          <span class="rule-chip">📊 Simulation Shots · No 50/50</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  }

  const fiftyFiftyHtml = (gStats.fifty_fifty_won != null && (gStats.fifty_fifty_won > 0 || gStats.fifty_fifty_lost > 0 || gStats.guaranteed_next)) ? `
    <div class="stats-card">
      <div class="label">50/50 Won</div>
      <div class="value green">${gStats.fifty_fifty_won}</div>
    </div>
    <div class="stats-card">
      <div class="label">50/50 Lost</div>
      <div class="value red">${gStats.fifty_fifty_lost}</div>
    </div>
    <div class="stats-card">
      <div class="label">Guaranteed Next?</div>
      <div class="value accent">${gStats.guaranteed_next ? 'Yes' : 'No'}</div>
    </div>
  ` : '';

  const statsHtml = `
    <div class="stats-row">
      <div class="stats-card">
        <div class="label">Total Revelations</div>
        <div class="value accent">${gStats.total_pulls ?? 0}</div>
      </div>
      <div class="stats-card highlight-pity">
        <div class="label">Current Pity</div>
        <div class="value purple">${gStats.current_pity ?? 0} <span style="font-size:0.95rem;color:var(--text-muted);font-weight:500">/ ${hardPity}</span></div>
      </div>
      <div class="stats-card">
        <div class="label">Pulls Since 5★</div>
        <div class="value">${gStats.pulls_since_last_top ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">5★ Count</div>
        <div class="value gold">${gStats.top_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">4★ Count</div>
        <div class="value purple">${gStats.second_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">Avg / 5★</div>
        <div class="value">${gStats.avg_pulls_per_top ?? '—'}</div>
      </div>
      ${fiftyFiftyHtml}
    </div>
  `;

  el.innerHTML = `<div class="min-group-card">${renderMinGroupHeaderHtml(group, gStats, hardPity, `Hard guarantee at ${hardPity} · ${(group.guarantee?.type === 'fifty_fifty') ? '50/50 Active' : 'Standard / Guaranteed'}`)}
    <div id="silver_palace-pull-table-container">
      <div class="loading-state">
        <div class="loading-spinner"></div>
        <p>Loading Revelation records…</p>
      </div>
    </div>
  </div>`;

  loadSilverPalaceHistoryTable(group.id, _spCurrentBanner, 0, hardPity);
}

async function loadSilverPalaceHistoryTable(groupId, bannerId, offset = 0, hardPity = 80) {
  _spCurrentBanner = bannerId;
  _spCurrentPage.offset = offset;
  _spCurrentHardPity = hardPity;

  const container = document.getElementById('silver_palace-pull-table-container');
  if (!container) return;

  const limit = _spCurrentPage.limit || 25;
  let url = `/api/games/silver_palace/history?group=${encodeURIComponent(groupId)}&limit=500&offset=0`;
  if (bannerId) {
    url += `&banner=${encodeURIComponent(bannerId)}`;
  }

  try {
    const data = await API.get(url);
    _spRawHistoryCache = data.pulls || [];
    renderSilverPalacePullTableFromCache(container, groupId, bannerId, offset, limit, hardPity);
  } catch (e) {
    container.innerHTML = `<div class="error-banner">Failed to load history: ${escHtml(e.message)}</div>`;
  }
}

function handleSilverPalaceHistorySearch(val) {
  _spHistorySearchQuery = (val || '').trim().toLowerCase();
  _spCurrentPage.offset = 0;
  const container = document.getElementById('silver_palace-pull-table-container');
  if (container) {
    renderSilverPalacePullTableFromCache(container, _spCurrentTab, _spCurrentBanner, 0, _spCurrentPage.limit || 25, _spCurrentHardPity);
  }
}

function setSilverPalaceItemTypeFilter(type) {
  _spItemTypeFilter = type;
  _spCurrentPage.offset = 0;
  const container = document.getElementById('silver_palace-pull-table-container');
  if (container) {
    renderSilverPalacePullTableFromCache(container, _spCurrentTab, _spCurrentBanner, 0, _spCurrentPage.limit || 25, _spCurrentHardPity);
  }
}

function handleSilverPalacePageSizeChange(val) {
  _spCurrentPage.limit = parseInt(val, 10) || 25;
  _spCurrentPage.offset = 0;
  const container = document.getElementById('silver_palace-pull-table-container');
  if (container) {
    renderSilverPalacePullTableFromCache(container, _spCurrentTab, _spCurrentBanner, 0, _spCurrentPage.limit, _spCurrentHardPity);
  }
}

function renderSilverPalacePullTableFromCache(container, groupId, bannerId, offset, limit, hardPity) {
  let filtered = _spRawHistoryCache;

  if (_spItemTypeFilter === 'character') {
    filtered = filtered.filter(p => p.item_type === 'character' || p.endpoint === 'char');
  } else if (_spItemTypeFilter === 'motive') {
    filtered = filtered.filter(p => p.item_type === 'motive' || p.item_type === 'weapon' || p.endpoint === 'weapon');
  }

  if (_spHistorySearchQuery) {
    filtered = filtered.filter(p => {
      const name = (p.item_name || '').toLowerCase();
      const banner = (p.banner_name || '').toLowerCase();
      const pullNo = String(p.pull_no || '');
      const charMeta = getSilverPalaceCharMeta(p.item_name);
      const elem = (charMeta?.element_name || '').toLowerCase();
      return name.includes(_spHistorySearchQuery) || banner.includes(_spHistorySearchQuery) || pullNo.includes(_spHistorySearchQuery) || elem.includes(_spHistorySearchQuery);
    });
  }

  const total = filtered.length;
  const pagedPulls = filtered.slice(offset, offset + limit);
  renderSilverPalacePullTable(container, { pulls: pagedPulls, total }, groupId, bannerId, offset, limit, hardPity);
}

function renderSilverPalacePullTable(container, data, groupId, bannerId, offset, limit, hardPity = 80) {
  const pulls = data.pulls || [];
  const total = data.total || 0;

  const totalInCache = _spRawHistoryCache.length;
  const charsInCache = _spRawHistoryCache.filter(p => p.item_type === 'character' || p.endpoint === 'char').length;
  const motivesInCache = _spRawHistoryCache.filter(p => p.item_type === 'motive' || p.item_type === 'weapon' || p.endpoint === 'weapon').length;

  const rows = pulls.map(p => {
    const rc = rarityClass(p.rarity);
    const visual = getItemVisual(p.item_name);
    const outcomeBadge = outcomeHtml(p.outcome);

    const pityVal = p.pity_before != null ? p.pity_before + 1 : '—';
    const hard = hardPity || 80;
    const pityClass = (typeof pityVal === 'number' && pityVal >= hard)
      ? 'at-hard'
      : (typeof pityVal === 'number' && pityVal >= hard * 0.75)
      ? 'high' : '';

    const avatarSrc = getAvatarSrc('silver_palace', p.item_name);
    const charMeta = getSilverPalaceCharMeta(p.item_name);
    const elemBadge = charMeta?.element_icon
      ? `<span class="sp-element-badge" title="Element: ${escHtml(charMeta.element_name)}"><img class="sp-element-icon" src="${escHtml(charMeta.element_icon)}" alt="" onerror="this.remove()" />${escHtml(charMeta.element_name)}</span>`
      : '';
    const isChar = p.item_type === 'character' || p.endpoint === 'char';
    const typeBadge = isChar
      ? '<span class="badge" style="background:rgba(56,189,248,0.12);color:#38bdf8;border:1px solid rgba(56,189,248,0.25);margin-left:6px;font-size:0.68rem">👤 Character</span>'
      : '<span class="badge" style="background:rgba(168,85,247,0.12);color:#c084fc;border:1px solid rgba(168,85,247,0.25);margin-left:6px;font-size:0.68rem">🎴 Motive</span>';

    return `
      <tr class="${rc}${p.rarity === 5 ? ' is-max-rarity' : ''}">
        <td class="pull-no-cell">#${p.pull_no || '—'}</td>
        <td>
          <div class="item-name-cell">
            <div class="table-mini-avatar rarity-${p.rarity}" style="background:${visual.bg}">
              <span class="mini-avatar-glyph" style="color:${visual.color}">${visual.glyph}</span>
              <img class="mini-avatar-img" src="${avatarSrc}" alt="" onload="this.parentElement.classList.add('has-img')" onerror="this.remove()" loading="lazy" />
            </div>
            <span style="font-weight:600">${escHtml(p.item_name || '—')}</span>
            ${elemBadge}
            ${typeBadge}
          </div>
        </td>
        <td><span class="rarity-badge-num">${p.rarity ? p.rarity + '★' : '—'}</span></td>
        <td><span class="pity-number ${pityClass}">${pityVal} <span style="font-size:0.7rem;color:var(--text-muted)">/${hard}</span></span></td>
        <td>${outcomeBadge}</td>
        <td class="ts-cell" style="color:var(--text-muted);font-size:0.76rem">${escHtml(p.banner_name || p.banner_id || '—')}</td>
        <td class="ts-cell">${fmtTs(p.ts_ms)}</td>
      </tr>
    `;
  }).join('');

  const pageCount = Math.ceil(total / limit) || 1;
  const curPage = Math.floor(offset / limit);

  const paginationHtml = `
    <div class="pagination">
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="loadSilverPalaceHistoryTable('${groupId}',${JSON.stringify(bannerId)},0,${hardPity})">
        |‹
      </button>
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="loadSilverPalaceHistoryTable('${groupId}',${JSON.stringify(bannerId)},${Math.max(0, offset - limit)},${hardPity})">
        ‹ Prev
      </button>
      <span style="font-size:0.82rem;color:var(--text-secondary);font-family:'JetBrains Mono',monospace">
        Page ${curPage + 1} of ${pageCount} · ${total} revelations
      </span>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="loadSilverPalaceHistoryTable('${groupId}',${JSON.stringify(bannerId)},${offset + limit},${hardPity})">
        Next ›
      </button>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="loadSilverPalaceHistoryTable('${groupId}',${JSON.stringify(bannerId)},${(pageCount - 1) * limit},${hardPity})">
        ›|
      </button>
    </div>
  `;

  container.innerHTML = `
    <div class="pull-table-wrap">
      <div class="table-toolbar" style="flex-wrap:wrap;gap:12px;justify-content:space-between">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <div class="table-search-wrap">
            <span class="search-icon">🔍</span>
            <input type="text"
                   class="search-input"
                   placeholder="Search character, element, motive, or banner..."
                   value="${escHtml(_spHistorySearchQuery)}"
                   oninput="handleSilverPalaceHistorySearch(this.value)"
                   aria-label="Search revelations">
          </div>
          <div class="nte-type-pills">
            <button class="btn btn-sm ${_spItemTypeFilter === 'all' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setSilverPalaceItemTypeFilter('all')">
              All (${totalInCache})
            </button>
            <button class="btn btn-sm ${_spItemTypeFilter === 'character' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setSilverPalaceItemTypeFilter('character')">
              👤 Characters (${charsInCache})
            </button>
            <button class="btn btn-sm ${_spItemTypeFilter === 'motive' ? 'btn-primary' : 'btn-secondary'}" style="font-size:0.75rem;padding:3px 10px;" onclick="setSilverPalaceItemTypeFilter('motive')">
              🎴 Motives (${motivesInCache})
            </button>
          </div>
        </div>
        <div class="table-page-size-wrap">
          <span>Rows per page:</span>
          <select class="select-page-size" onchange="handleSilverPalacePageSizeChange(this.value)" aria-label="Rows per page">
            <option value="10" ${limit === 10 ? 'selected' : ''}>10</option>
            <option value="25" ${limit === 25 ? 'selected' : ''}>25</option>
            <option value="50" ${limit === 50 ? 'selected' : ''}>50</option>
            <option value="100" ${limit === 100 ? 'selected' : ''}>100</option>
          </select>
        </div>
      </div>

      <div style="overflow-x:auto">
        <table>
          <thead>
            <tr>
              <th style="width:70px">Pull No.</th>
              <th>Item Name</th>
              <th style="width:80px">Rarity</th>
              <th style="width:90px">Pity</th>
              <th style="width:120px">Outcome</th>
              <th>Revelation Type</th>
              <th style="width:165px">Time</th>
            </tr>
          </thead>
          <tbody>
            ${total > 0 ? rows : `<tr><td colspan="7" style="text-align:center;padding:32px;color:var(--text-muted)">${isCloudReadOnly() ? 'No synced Revelation records yet.' : 'No Revelations recorded yet. Open Revelation Records in Silver Palace, close the game, and click "Auto-Detect &amp; Refresh".'}</td></tr>`}
          </tbody>
        </table>
      </div>
      ${paginationHtml}
    </div>
  `;
}

// ─── Silver Palace Live Capture Proxy Modal ───────────────────────
let _spCapturePollTimer = null;

async function openSpLiveCaptureModal() {
  if (isCloudReadOnly()) return;
  const modal = document.getElementById('sp-live-capture-modal');
  if (!modal) return;
  modal.style.display = 'flex';
  await refreshSpLiveCaptureStatus();
  if (_spCapturePollTimer) clearInterval(_spCapturePollTimer);
  _spCapturePollTimer = setInterval(refreshSpLiveCaptureStatus, 800);
}

function closeSpLiveCaptureModal() {
  const modal = document.getElementById('sp-live-capture-modal');
  if (modal) modal.style.display = 'none';
  if (_spCapturePollTimer) {
    clearInterval(_spCapturePollTimer);
    _spCapturePollTimer = null;
  }
}

function renderSpLiveCaptureStatus(st) {
  const caStatusEl = document.getElementById('sp-capture-ca-status');
  const proxyStatusEl = document.getElementById('sp-capture-proxy-status');
  const trustBtn = document.getElementById('sp-btn-trust-ca');
  const removeBtn = document.getElementById('sp-btn-remove-ca');
  const startBtn = document.getElementById('sp-btn-start-capture');
  const finishBtn = document.getElementById('sp-btn-finish-capture');
  const eventLabel = document.getElementById('sp-capture-event-label');
  const listEl = document.getElementById('sp-capture-pools-list');

  if (caStatusEl) {
    caStatusEl.innerHTML = st.ca_trusted
      ? '<span style="color:#34d399">✓ Local Capture CA Trusted</span>'
      : '<span style="color:#fbbf24">⚠ One-time Windows CA Trust needed</span>';
  }
  if (trustBtn) trustBtn.style.display = st.ca_trusted ? 'none' : 'inline-flex';
  if (removeBtn) removeBtn.style.display = (st.ca_trusted && !st.active) ? 'inline-flex' : 'none';

  if (proxyStatusEl) {
    proxyStatusEl.textContent = st.active
      ? `Proxy: Active on 127.0.0.1:${st.port} (intercepting *gacha*.silverpalacegame.com)`
      : 'Proxy: Idle (Windows proxy restored)';
  }

  if (startBtn) startBtn.style.display = st.active ? 'none' : 'inline-flex';
  if (finishBtn) {
    finishBtn.style.display = st.active ? 'inline-flex' : 'none';
    finishBtn.disabled = (st.captured_count || 0) === 0;
  }

  if (eventLabel) {
    eventLabel.textContent = st.last_event || (st.active ? 'Listening for Revelation Records traffic…' : 'Waiting to start…');
  }

  if (listEl) {
    const pools = st.pools || [];
    if (pools.length === 0) {
      listEl.innerHTML = '<span style="color:var(--muted);">No banners captured yet.</span>';
    } else {
      listEl.innerHTML = pools.map(p => `
        <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 10px;border-radius:8px;background:var(--success-soft);border:1px solid var(--success);">
          <span style="color:var(--text);font-weight:600;">✓ ${escHtml(p.pool_name || ('Pool ' + p.pool_id))}</span>
          <span style="color:var(--success);font-size:12px;font-family:ui-monospace,monospace;">
            ${p.has_token ? 'Token Ready' : 'Rows Captured'}${p.captured_rows ? ` · ${p.captured_rows} rows seen` : ''}
          </span>
        </div>
      `).join('');
    }
  }
}

async function refreshSpLiveCaptureStatus() {
  try {
    const st = await API.get('/api/games/silver_palace/live_capture/status');
    renderSpLiveCaptureStatus(st);
  } catch (_) {}
}

async function trustSpCaptureCa() {
  const btn = document.getElementById('sp-btn-trust-ca');
  if (btn) btn.disabled = true;
  try {
    const res = await API.post('/api/games/silver_palace/live_capture/trust_ca');
    toast(res.message || 'Capture CA trusted!', 'success');
    await refreshSpLiveCaptureStatus();
  } catch (e) {
    toast(`CA Trust failed: ${e.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function uninstallSpCaptureCa() {
  try {
    const res = await API.post('/api/games/silver_palace/live_capture/uninstall_ca');
    toast(res.message || 'Capture CA removed.', 'info');
    await refreshSpLiveCaptureStatus();
  } catch (e) {
    toast(`Remove CA failed: ${e.message}`, 'error');
  }
}

async function startSpLiveCapture() {
  const btn = document.getElementById('sp-btn-start-capture');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Starting Proxy…';
  }
  try {
    const st = await API.post('/api/games/silver_palace/live_capture/start');
    renderSpLiveCaptureStatus(st);
    toast('Live Capture active! Open Revelation Records in Silver Palace now.', 'success', 5000);
  } catch (e) {
    toast(`Could not start Live Capture: ${e.message}`, 'error', 5000);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '📡 Start Live Capture';
    }
  }
}

async function finishSpLiveCapture() {
  const btn = document.getElementById('sp-btn-finish-capture');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Fetching All Pages & Saving…';
  }
  try {
    const res = await API.post('/api/games/silver_palace/live_capture/finish');
    if (res.success) {
      toast(`✓ ${res.message}`, 'success', 5000);
      const errEl = document.getElementById('silver_palace-error');
      if (errEl) errEl.style.display = 'none';
      closeSpLiveCaptureModal();
      await refreshSilverPalaceData();
      updateTopBarStats();
    } else {
      toast(res.message || 'No pulls captured.', 'warning');
      await refreshSpLiveCaptureStatus();
    }
  } catch (e) {
    toast(`Finish capture failed: ${e.message}`, 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '✓ Finish & Import All Pages';
    }
  }
}

async function cancelSpLiveCapture() {
  try {
    await API.post('/api/games/silver_palace/live_capture/cancel');
    toast('Live Capture stopped and Windows proxy restored.', 'info');
  } catch (_) {}
  closeSpLiveCaptureModal();
}

// ─── Clear Game Data Handler ──────────────────────────────────────
async function confirmClearGameData(gameId) {
  if (isCloudReadOnly()) return;
  const isAll = gameId === 'all';
  const gameNames = {
    all: 'All Games',
    nte: 'Neverness to Everness',
    wuwa: 'Wuthering Waves',
    endfield: 'Arknights: Endfield',
    silver_palace: 'Silver Palace'
  };
  const name = gameNames[gameId] || gameId;
  const ok = confirm(
    isAll
      ? `⚠️ Are you sure you want to clear all pull records across ALL GAMES?\n\nThis will permanently delete all recorded pull data and reset all statistics for Wuthering Waves, Arknights: Endfield, Neverness to Everness, and Silver Palace.`
      : `⚠️ Are you sure you want to clear all pull records for ${name}?\n\nThis will remove temporary/imported data and reset your statistics.`
  );
  if (!ok) return;

  try {
    const url = isAll ? '/api/games/all/pulls' : `/api/games/${gameId}/pulls`;
    const res = await fetch(url, { method: 'DELETE' });
    const data = await res.json();
    if (res.ok && data.success) {
      const snapMsg = data.snapshot ? ' (Saved to Cloudflare D1)' : '';
      toast(
        `✓ Cleared ${data.deleted_count} pulls for ${name}.${snapMsg}`,
        'success',
        7000,
        data.snapshot ? {
          label: '↺ Undo / Rollback',
          onClick: () => confirmRollbackSnapshot(data.snapshot.snapshot_id, name, data.deleted_count)
        } : null
      );
      _dashboardDataCache = null;

      if (isAll) {
        _nteCurrentPage = { offset: 0, limit: 25 };
        _nteRawHistoryCache = [];
        _wuwaCurrentPage = { offset: 0, limit: 25 };
        _wuwaRawHistoryCache = [];
        _currentPage = { offset: 0, limit: 25 };
        _rawHistoryCache = [];
        _spCurrentPage = { offset: 0, limit: 25 };
        _spRawHistoryCache = [];
        await Promise.allSettled([
          refreshNteData(),
          refreshWuwaData(),
          refreshEndfieldData(),
          refreshSilverPalaceData()
        ]);
        if (_activeView === 'dashboard') {
          await loadDashboardFullView(true);
        }
      } else if (gameId === 'nte') {
        _nteCurrentPage = { offset: 0, limit: 25 };
        _nteRawHistoryCache = [];
        await refreshNteData();
      } else if (gameId === 'wuwa') {
        _wuwaCurrentPage = { offset: 0, limit: 25 };
        _wuwaRawHistoryCache = [];
        await refreshWuwaData();
      } else if (gameId === 'endfield') {
        _currentPage = { offset: 0, limit: 25 };
        _rawHistoryCache = [];
        await refreshEndfieldData();
      } else if (gameId === 'silver_palace') {
        _spCurrentPage = { offset: 0, limit: 25 };
        _spRawHistoryCache = [];
        await refreshSilverPalaceData();
      }

      if (_activeView === 'dashboard') {
        await loadDashboardFullView(true);
      }
      updateTopBarStats();
    } else {
      toast(data.detail || data.message || 'Failed to clear data', 'error');
    }
  } catch (err) {
    toast(`Error clearing data: ${err.message}`, 'error');
  }
}

// ─── Vision AI Settings Handlers ──────────────────────────────────
async function updateScannerProviderBadge() {
  const chip = document.getElementById('scanner-provider-chip');
  if (!chip) return;
  try {
    const cfg = await API.get('/api/vision/config');
    _aiConfigCache = cfg;
    _activeAiProvider = cfg.provider || 'gemini';
    const isGemini = _activeAiProvider === 'gemini';
    chip.textContent = isGemini ? 'Gemini (Free)' : 'OpenAI';
  } catch (_) {}
}

async function openAiSettingsModal() {
  if (isCloudReadOnly()) return;
  const modal = document.getElementById('ai-settings-modal');
  if (!modal) return;
  modal.style.display = 'flex';

  try {
    const cfg = await API.get('/api/vision/config');
    _aiConfigCache = cfg;
    _activeAiProvider = cfg.provider || 'gemini';
    _activeAiModel = cfg.model || 'gemini-3-flash-preview';

    selectAiProvider(_activeAiProvider);
    const keyInput = document.getElementById('ai-input-key');
    if (keyInput) {
      keyInput.value = cfg.active_masked_key || '';
    }

    const modelSelect = document.getElementById('ai-select-model');
    if (modelSelect && _activeAiModel) {
      modelSelect.value = _activeAiModel;
    }
  } catch (_) {}
}

function closeAiSettingsModal() {
  const modal = document.getElementById('ai-settings-modal');
  if (modal) modal.style.display = 'none';
  const feedback = document.getElementById('ai-test-feedback');
  if (feedback) feedback.style.display = 'none';
}

function selectAiProvider(provider) {
  _activeAiProvider = provider;
  const isGemini = provider === 'gemini';

  const cardGemini = document.getElementById('ai-card-gemini');
  const cardOpenai = document.getElementById('ai-card-openai');
  if (cardGemini) cardGemini.classList.toggle('active', isGemini);
  if (cardOpenai) cardOpenai.classList.toggle('active', !isGemini);

  const label = document.getElementById('ai-key-label');
  const link = document.getElementById('ai-key-help-link');
  const modelSelect = document.getElementById('ai-select-model');
  const keyInput = document.getElementById('ai-input-key');
  if (keyInput && _aiConfigCache) {
    keyInput.value = isGemini ? (_aiConfigCache.masked_gemini_key || '') : (_aiConfigCache.masked_openai_key || '');
  }

  if (isGemini) {
    if (label) label.textContent = 'Google Gemini API Key:';
    if (link) {
      link.textContent = 'Get Free Key at Google AI Studio (ai.google.dev) ↗';
      link.href = 'https://aistudio.google.com/app/apikey';
      link.style.display = 'inline';
    }
    if (modelSelect) {
      modelSelect.innerHTML = `
        <option value="gemini-3-flash-preview">gemini-3-flash-preview (Recommended — Fast &amp; High Accuracy)</option>
        <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite (Lightweight)</option>
      `;
    }
  } else {
    if (label) label.textContent = 'OpenAI API Key:';
    if (link) {
      link.textContent = 'OpenAI API Keys Dashboard ↗';
      link.href = 'https://platform.openai.com/api-keys';
      link.style.display = 'inline';
    }
    if (modelSelect) {
      modelSelect.innerHTML = `
        <option value="gpt-4o-mini">gpt-4o-mini (Recommended — Fast &amp; Affordable)</option>
        <option value="gpt-4o">gpt-4o</option>
      `;
    }
  }
}

function toggleAiKeyVisibility() {
  const input = document.getElementById('ai-input-key');
  if (!input) return;
  input.type = input.type === 'password' ? 'text' : 'password';
}

async function testAiConnection() {
  const btn = document.getElementById('btn-test-ai');
  const feedback = document.getElementById('ai-test-feedback');
  const keyInput = document.getElementById('ai-input-key');
  const modelSelect = document.getElementById('ai-select-model');

  if (!feedback) return;
  feedback.style.display = 'block';
  feedback.style.background = 'rgba(56, 189, 248, 0.1)';
  feedback.style.color = '#38bdf8';
  feedback.style.border = '1px solid rgba(56, 189, 248, 0.3)';
  feedback.textContent = 'Testing connection…';

  if (btn) btn.disabled = true;

  try {
    const payload = {
      provider: _activeAiProvider,
      api_key: keyInput ? keyInput.value.trim() : '',
      model: modelSelect ? modelSelect.value : '',
    };
    const res = await API.post('/api/vision/test', payload);

    if (res.success) {
      feedback.style.background = 'rgba(16, 185, 129, 0.15)';
      feedback.style.color = '#34d399';
      feedback.style.border = '1px solid rgba(16, 185, 129, 0.3)';
      feedback.textContent = `✓ ${res.message || 'Connection successful!'}`;
    } else {
      feedback.style.background = 'rgba(239, 68, 68, 0.15)';
      feedback.style.color = '#f87171';
      feedback.style.border = '1px solid rgba(239, 68, 68, 0.3)';
      feedback.textContent = `⚠ ${res.error || 'Connection failed'}`;
    }
  } catch (err) {
    feedback.style.background = 'rgba(239, 68, 68, 0.15)';
    feedback.style.color = '#f87171';
    feedback.style.border = '1px solid rgba(239, 68, 68, 0.3)';
    feedback.textContent = `⚠ Error: ${err.message}`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function saveAiSettings() {
  const btn = document.getElementById('btn-save-ai');
  const keyInput = document.getElementById('ai-input-key');
  const modelSelect = document.getElementById('ai-select-model');

  if (btn) btn.disabled = true;

  try {
    const rawKey = keyInput ? keyInput.value.trim() : '';
    const payload = {
      provider: _activeAiProvider,
      model: modelSelect ? modelSelect.value : '',
    };
    if (_activeAiProvider === 'gemini') {
      payload.gemini_api_key = rawKey;
    } else {
      payload.openai_api_key = rawKey;
    }

    const res = await API.post('/api/vision/config', payload);
    if (res.success) {
      toast('Vision AI settings saved successfully', 'success');
      updateScannerProviderBadge();
      closeAiSettingsModal();
    } else {
      toast('Failed to save settings', 'error');
    }
  } catch (err) {
    toast(`Error saving settings: ${err.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

// ═══════════════════════════════════════════════════════════════════
// ─── Arknights: Endfield Full View ────────────────────────────────
// ═══════════════════════════════════════════════════════════════════
async function loadEndfieldFullView() {
  const gameId = 'endfield';
  const refreshBtn = document.getElementById('game-refresh-btn');
  if (refreshBtn) {
    refreshBtn.onclick = () => triggerRefresh(gameId);
  }

  if (!isCloudReadOnly()) {
    try {
      const status = await API.get(`/api/games/${gameId}/refresh/status`);
      if (status && status.state === 'running') {
        setRefreshRunning(true, gameId);
        updateRefreshUI(status, gameId);
        startPolling(gameId);
      } else {
        setRefreshRunning(false, gameId);
      }
    } catch (e) {
      // Non-fatal
    }
    checkAndDisplayRunningStatus(gameId);
  } else {
    updateGameRunningBadge(gameId, false);
  }
  await refreshEndfieldData();
}

async function refreshEndfieldData() {
  const gameId = 'endfield';
  const tabContent = document.getElementById('tab-content');

  try {
    const [groupsData, statsData] = await Promise.all([
      API.get(`/api/games/${gameId}/groups`),
      API.get(`/api/games/${gameId}/stats`),
    ]);

    _groupsCache = groupsData;
    _statsCache = statsData;

    renderAnalyticsCards(statsData);
    renderRecentDropsGallery();
    renderEndfieldGroups();
    updateTopBarStats();
  } catch (e) {
    if (tabContent) {
      tabContent.innerHTML = `<div class="error-banner">Failed to load Endfield data: ${escHtml(e.message)}</div>`;
    }
  }
}

function renderAnalyticsCards(stats) {
  const luck = stats?.luck_rating;
  if (!luck) return;

  const totalPullsEl = document.getElementById('ov-total-pulls');
  const currencyEl = document.getElementById('ov-total-currency');
  const topPullsEl = document.getElementById('ov-top-pulls');
  const secondPullsEl = document.getElementById('ov-second-pulls');

  if (totalPullsEl) totalPullsEl.textContent = (luck.total_pulls || 0).toLocaleString();
  if (currencyEl) currencyEl.textContent = `${(luck.total_currency_equiv || 0).toLocaleString()} Oroberyl`;
  if (topPullsEl) topPullsEl.textContent = luck.top_pulls_count || 0;
  if (secondPullsEl) secondPullsEl.textContent = luck.second_pulls_count || 0;

  const avgPityEl = document.getElementById('luck-avg-pity');
  const barPityEl = document.getElementById('luck-bar-pity');

  const ratioEl = document.getElementById('luck-ratio');
  const barRatioEl = document.getElementById('luck-bar-ratio');

  const fFiftyEl = document.getElementById('luck-5050');
  const barFiftyEl = document.getElementById('luck-bar-5050');

  if (avgPityEl) avgPityEl.textContent = luck.avg_featured_pity || '—';
  if (barPityEl) {
    const pityPct = Math.max(10, Math.min(100, 100 - ((luck.avg_featured_pity || 60) / 80) * 100));
    barPityEl.style.width = `${pityPct}%`;
  }

  if (ratioEl) ratioEl.textContent = `${luck.pull_ratio || 0}%`;
  if (barRatioEl) {
    const rPct = Math.min(100, Math.max(10, ((luck.pull_ratio || 1.0) / 3.0) * 100));
    barRatioEl.style.width = `${rPct}%`;
  }

  if (fFiftyEl) fFiftyEl.textContent = luck.fifty_fifty_won_pct != null ? `${luck.fifty_fifty_won_pct}%` : 'N/A';
  if (barFiftyEl) {
    barFiftyEl.style.width = `${luck.fifty_fifty_won_pct || 50}%`;
  }
}

function setDropRarityFilter(rarity) {
  _dropFilterRarity = rarity;
  _dropGalleryPage = 0;

  const btn6 = document.getElementById('btn-filter-6');
  const btn5 = document.getElementById('btn-filter-5');
  if (btn6) btn6.classList.toggle('active', rarity === 6);
  if (btn5) btn5.classList.toggle('active', rarity === 5);

  renderRecentDropsGallery();
}

function prevDropPage() {
  if (_dropGalleryPage > 0) {
    _dropGalleryPage--;
    renderRecentDropsGallery();
  }
}

function nextDropPage() {
  const drops = (_statsCache?.recent_drops || []).filter(d => d.rarity === _dropFilterRarity);
  const maxPage = Math.ceil(drops.length / DROP_GALLERY_PAGE_SIZE) - 1;
  if (_dropGalleryPage < maxPage) {
    _dropGalleryPage++;
    renderRecentDropsGallery();
  }
}

function renderRecentDropsGallery() {
  const container = document.getElementById('drops-gallery');
  const countLabel = document.getElementById('drops-count-label');
  const prevBtn = document.getElementById('drops-prev-btn');
  const nextBtn = document.getElementById('drops-next-btn');
  if (!container || !_statsCache) return;

  const allFiltered = (_statsCache.recent_drops || []).filter(d => d.rarity === _dropFilterRarity);
  const total = allFiltered.length;

  if (total === 0) {
    container.innerHTML = `<div style="color:var(--text-muted);font-size:0.84rem;padding:12px">No ${_dropFilterRarity}★ drops recorded yet.</div>`;
    if (countLabel) countLabel.textContent = '0 of 0';
    return;
  }

  const startIdx = _dropGalleryPage * DROP_GALLERY_PAGE_SIZE;
  const endIdx = Math.min(startIdx + DROP_GALLERY_PAGE_SIZE, total);
  const pageDrops = allFiltered.slice(startIdx, endIdx);

  if (countLabel) countLabel.textContent = `${startIdx + 1}–${endIdx} of ${total}`;
  if (prevBtn) prevBtn.disabled = _dropGalleryPage === 0;
  if (nextBtn) nextBtn.disabled = endIdx >= total;

  container.classList.add('drops-split-wrap');
  container.innerHTML = renderMinDropsSplit('endfield', pageDrops, 6);
}

function renderEndfieldGroups() {
  const tabsContainer = document.getElementById('group-tabs');
  if (!tabsContainer || !_groupsCache) return;

  const groupList = _groupsCache.groups || [];
  const statsMap = {};
  (_statsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });

  const hasUnverified = groupList.some(g => !g.verified);
  const unverifiedBadge = document.getElementById('unverified-badge');
  if (unverifiedBadge) {
    unverifiedBadge.style.display = hasUnverified ? 'inline-flex' : 'none';
  }

  if (!_currentTab && groupList.length > 0) {
    _currentTab = groupList[0].id;
  }

  tabsContainer.innerHTML = groupList.map(g => {
    const isActive = g.id === _currentTab;
    const unverTag = !g.verified ? '<span style="font-size:11px" title="Unverified pity rules">⚠</span>' : '';
    return `
      <button class="tab-btn${isActive ? ' active' : ''}"
              id="tab-btn-${g.id}"
              role="tab"
              aria-selected="${isActive}"
              onclick="switchEndfieldTab('${g.id}')">
        ${escHtml(g.label)} ${unverTag}
      </button>
    `;
  }).join('');

  const activeGroup = groupList.find(g => g.id === _currentTab) || groupList[0];
  if (activeGroup) {
    renderGroupTabContent(activeGroup, statsMap[activeGroup.id] || {});
  } else {
    const tabContent = document.getElementById('tab-content');
    if (tabContent) {
      tabContent.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">⚔</div>
          <h2>No Headhunting Data</h2>
          <p>Click "Refresh History" to load your pulls from Gryphline.</p>
        </div>`;
    }
  }
}

async function switchEndfieldTab(groupId) {
  _currentTab = groupId;
  _currentBanner = null;
  _currentPage = { offset: 0, limit: _currentPage.limit || 25 };
  _historySearchQuery = '';

  document.querySelectorAll('#group-tabs .tab-btn').forEach(btn => {
    const isActive = btn.id === `tab-btn-${groupId}`;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-selected', isActive);
  });

  const groupList = _groupsCache?.groups || [];
  const statsMap = {};
  (_statsCache?.groups || []).forEach(g => { statsMap[g.group_id] = g; });

  const group = groupList.find(g => g.id === groupId);
  if (group) {
    renderGroupTabContent(group, statsMap[groupId] || {});
  }
}

function renderGroupTabContent(group, gStats) {
  const el = document.getElementById('tab-content');
  if (!el) return;

  const hardPity = gStats.hard_pity || group.hard_pity || 80;

  let ruleChipsHtml = '';
  if (group.id === 'special') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 6★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⚡ Soft Pity: ~65</span>
          <span class="rule-chip">👥 Rate-Up Pool: Current + Previous 2 Banners</span>
          <span class="rule-chip">🔄 50/50 Guarantee carries until 50/50 lost</span>
          <span class="rule-chip">⚔ Separate from Re-Factor</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'rerun') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 6★ Hard Pity: 80</span>
          <span class="rule-chip highlight">⭐ 120 Pulls Featured Operator Guarantee</span>
          <span class="rule-chip">🎁 Free Pulls (30/60/90) excluded from pity</span>
          <span class="rule-chip">⚔ Separate from Special</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'standard') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 6★ Hard Pity: 80 pulls</span>
          <span class="rule-chip highlight">🔍 Focused Selection: Rate-up @ 150 &amp; 300 pulls</span>
          <span class="rule-chip">🚫 No 50/50 Mechanic (Full Pool)</span>
          <span class="rule-chip">📊 Base Rates: 6★ (0.8%), 5★ (8%), 4★ (91.2%)</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'beginner') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 Guarantees 6★ within 40 pulls</span>
          <span class="rule-chip highlight">🎟 Uses New Horizons HH ×10 Permits</span>
          <span class="rule-chip">🚫 1-time early guarantee (does not repeat)</span>
          <span class="rule-chip">👥 Restricted 6★ Beginner Pool</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  } else if (group.id === 'weapon') {
    ruleChipsHtml = `
      <div class="banner-rules-card">
        <div class="rule-chips">
          <span class="rule-chip gold">🎯 6★ Hard Pity: 40 pulls (4 Issues)</span>
          <span class="rule-chip highlight">⭐ 8-Issue (80 pulls) Featured Guarantee</span>
          <span class="rule-chip">🎁 Arms Offering Selector: 100 pulls</span>
          <span class="rule-chip">📊 Rates: 6★ (4%), 5★ (15%), 4★ (81%)</span>
          <span class="rule-chip">🚫 Progress does not carry across banners</span>
        </div>
        <span class="badge badge-verified">✓ Verified Official Rules</span>
      </div>`;
  }

  let arsenalEconomyHtml = '';
  if (group.id === 'weapon' && _statsCache?.arsenal_tickets) {
    const at = _statsCache.arsenal_tickets;
    const issuesAvail = (at.net_available / 1980).toFixed(1);
    arsenalEconomyHtml = `
      <div class="arsenal-economy-card">
        <div class="economy-header">
          <div class="economy-title-wrap">
            <span style="font-size:1.35rem">🎟</span>
            <div>
              <div class="economy-title">Arsenal Ticket Economy</div>
              <div class="economy-desc">Generated from Headhunting characters (6★ = 2,000 | 5★ = 200 | 4★ = 20)</div>
            </div>
          </div>
          <span class="badge badge-verified">1 Issue = 1,980 Tickets (10 Weapons)</span>
        </div>
        <div class="economy-grid">
          <div class="economy-stat">
            <div class="economy-label">Total Generated</div>
            <div class="economy-val cyan">${at.total_generated.toLocaleString()}</div>
            <div class="economy-subtext">From 480 Headhunting draws</div>
          </div>
          <div class="economy-stat">
            <div class="economy-label">Tickets Spent</div>
            <div class="economy-val">${at.total_spent.toLocaleString()}</div>
            <div class="economy-subtext">${at.issues_done} Issues pulled (140 weapons)</div>
          </div>
          <div class="economy-stat">
            <div class="economy-label">Net Available</div>
            <div class="economy-val green">${at.net_available.toLocaleString()}</div>
            <div class="economy-subtext">~${issuesAvail} Issues ready to pull</div>
          </div>
          <div class="economy-stat">
            <div class="economy-label">Weapon 6★ Rate</div>
            <div class="economy-val gold">4.0%</div>
            <div class="economy-subtext">25% featured chance on 6★</div>
          </div>
        </div>
      </div>`;
  }

  const fiftyFiftyHtml = (gStats.fifty_fifty_won != null && (gStats.fifty_fifty_won > 0 || gStats.fifty_fifty_lost > 0 || gStats.guaranteed_next)) ? `
    <div class="stats-card">
      <div class="label">50/50 Won</div>
      <div class="value green">${gStats.fifty_fifty_won}</div>
    </div>
    <div class="stats-card">
      <div class="label">50/50 Lost</div>
      <div class="value red">${gStats.fifty_fifty_lost}</div>
    </div>
    <div class="stats-card">
      <div class="label">Guaranteed Next?</div>
      <div class="value accent">${gStats.guaranteed_next ? 'Yes' : 'No'}</div>
    </div>
  ` : '';

  const statsHtml = `
    <div class="stats-row">
      <div class="stats-card">
        <div class="label">Total Pulls</div>
        <div class="value accent">${gStats.total_pulls ?? 0}</div>
      </div>
      <div class="stats-card highlight-pity">
        <div class="label">Current Pity</div>
        <div class="value purple">${gStats.current_pity ?? 0} <span style="font-size:0.95rem;color:var(--text-muted);font-weight:500">/ ${hardPity}</span></div>
      </div>
      <div class="stats-card">
        <div class="label">Pulls Since 6★</div>
        <div class="value">${gStats.pulls_since_last_top ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">6★ Count</div>
        <div class="value gold">${gStats.top_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">5★ Count</div>
        <div class="value purple">${gStats.second_rarity_count ?? 0}</div>
      </div>
      <div class="stats-card">
        <div class="label">Avg / 6★</div>
        <div class="value">${gStats.avg_pulls_per_top ?? '—'}</div>
      </div>
      <div class="stats-card">
        <div class="label">Free Pulls</div>
        <div class="value">${gStats.free_pull_count ?? 0}</div>
      </div>
      ${fiftyFiftyHtml}
    </div>
  `;

  const banners = group.banners || [];
  let bannerTabsHtml = '';
  if (group.scope === 'per_banner' && banners.length > 1) {
    bannerTabsHtml = `
      <div class="sub-tabs">
        <button class="sub-tab-btn${!_currentBanner ? ' active' : ''}"
                onclick="loadHistoryTable('endfield','${group.id}',null,0,${hardPity})">
          All Banners
        </button>
        ${banners.map(b => `
          <button class="sub-tab-btn${_currentBanner === b.id ? ' active' : ''}"
                  onclick="loadHistoryTable('endfield','${group.id}','${escHtml(b.id)}',0,${hardPity})">
            ${escHtml(b.name || b.id)}
          </button>
        `).join('')}
      </div>
    `;
  }

  el.innerHTML = `${arsenalEconomyHtml}${bannerTabsHtml}<div class="min-group-card">${renderMinGroupHeaderHtml(group, gStats, hardPity, `Soft pity at ~65 · Hard guarantee at ${hardPity} · ${(group.guarantee?.type === 'fifty_fifty') ? '50/50 Active' : 'Standard / Guaranteed'}`)}
    <div id="pull-table-container">
      <div class="loading-state">
        <div class="loading-spinner"></div>
        <p>Loading pull records…</p>
      </div>
    </div>
  </div>`;

  loadHistoryTable('endfield', group.id, _currentBanner, 0, hardPity);
}

// ─── Endfield Pull History Table ──────────────────────────────────
async function loadHistoryTable(gameId, groupId, bannerId, offset = 0, hardPity = 80) {
  _currentBanner = bannerId;
  _currentPage.offset = offset;
  _currentHardPity = hardPity;

  document.querySelectorAll('.sub-tab-btn').forEach(btn => {
    const isAll = !bannerId && btn.textContent.trim().startsWith('All');
    const isThisBanner = bannerId && btn.getAttribute('onclick')?.includes(bannerId);
    btn.classList.toggle('active', !!(isAll || isThisBanner));
  });

  const container = document.getElementById('pull-table-container');
  if (!container) return;

  const limit = _currentPage.limit || 25;
  let url = `/api/games/${gameId}/history?group=${encodeURIComponent(groupId)}&limit=500&offset=0`;
  if (bannerId) {
    url += `&banner=${encodeURIComponent(bannerId)}`;
  }

  try {
    const data = await API.get(url);
    _rawHistoryCache = data.pulls || [];
    renderPullTableFromCache(container, gameId, groupId, bannerId, offset, limit, hardPity);
  } catch (e) {
    container.innerHTML = `<div class="error-banner">Failed to load history: ${escHtml(e.message)}</div>`;
  }
}

function handleHistorySearch(val) {
  _historySearchQuery = (val || '').trim().toLowerCase();
  _currentPage.offset = 0;
  const container = document.getElementById('pull-table-container');
  if (container) {
    renderPullTableFromCache(container, 'endfield', _currentTab, _currentBanner, 0, _currentPage.limit || 25, _currentHardPity);
  }
}

function handlePageSizeChange(val) {
  _currentPage.limit = parseInt(val, 10) || 25;
  _currentPage.offset = 0;
  const container = document.getElementById('pull-table-container');
  if (container) {
    renderPullTableFromCache(container, 'endfield', _currentTab, _currentBanner, 0, _currentPage.limit, _currentHardPity);
  }
}

function renderPullTableFromCache(container, gameId, groupId, bannerId, offset, limit, hardPity) {
  let filtered = _rawHistoryCache;

  if (_historySearchQuery) {
    filtered = filtered.filter(p => {
      const name = (p.item_name || '').toLowerCase();
      const banner = (p.banner_name || '').toLowerCase();
      const pullNo = String(p.pull_no || '');
      return name.includes(_historySearchQuery) || banner.includes(_historySearchQuery) || pullNo.includes(_historySearchQuery);
    });
  }

  const total = filtered.length;
  const pagedPulls = filtered.slice(offset, offset + limit);

  renderPullTable(container, { pulls: pagedPulls, total: total }, gameId, groupId, bannerId, offset, limit, hardPity);
}

function renderPullTable(container, data, gameId, groupId, bannerId, offset, limit, hardPity = 80) {
  const pulls = data.pulls || [];
  const total = data.total || 0;

  const rows = pulls.map(p => {
    const rc = rarityClass(p.rarity);
    const visual = getItemVisual(p.item_name);
    const freeBadge = p.is_free ? `<span class="badge badge-free" style="margin-left:6px">Free</span>` : '';
    const nondrawBadge = (p.kind && p.kind !== 'draw')
      ? `<span class="badge badge-nondraw" style="margin-left:6px">${escHtml(p.kind)}</span>`
      : '';
    const outcomeBadge = outcomeHtml(p.outcome);

    const pityVal = p.pity_before != null ? p.pity_before + 1 : '—';
    const hard = hardPity || 80;
    const pityClass = (typeof pityVal === 'number' && pityVal >= hard)
      ? 'at-hard'
      : (typeof pityVal === 'number' && pityVal >= hard * 0.75)
      ? 'high' : '';

    const avatarSrc = getAvatarSrc('endfield', p.item_name);
    return `
      <tr class="${rc}${p.rarity === 6 ? ' is-max-rarity' : ''}">
        <td class="pull-no-cell">#${p.pull_no || '—'}</td>
        <td>
          <div class="item-name-cell">
            <div class="table-mini-avatar rarity-${p.rarity}" style="background:${visual.bg}">
              <span class="mini-avatar-glyph" style="color:${visual.color}">${visual.glyph}</span>
              <img class="mini-avatar-img" src="${avatarSrc}" alt="" onload="this.parentElement.classList.add('has-img')" onerror="this.remove()" loading="lazy" />
            </div>
            <span style="font-weight:600">${escHtml(p.item_name || '—')}</span>
            ${freeBadge}
            ${nondrawBadge}
          </div>
        </td>
        <td><span class="rarity-badge-num">${p.rarity ? p.rarity + '★' : '—'}</span></td>
        <td><span class="pity-number ${pityClass}">${pityVal} <span style="font-size:0.7rem;color:var(--text-muted)">/${hard}</span></span></td>
        <td>${outcomeBadge}</td>
        <td class="ts-cell" style="color:var(--text-muted);font-size:0.76rem">${escHtml(p.banner_name || p.banner_id || '—')}</td>
        <td class="ts-cell">${fmtTs(p.ts_ms)}</td>
      </tr>
    `;
  }).join('');

  const pageCount = Math.ceil(total / limit) || 1;
  const curPage = Math.floor(offset / limit);

  const paginationHtml = `
    <div class="pagination">
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="loadHistoryTable('${gameId}','${groupId}',${JSON.stringify(bannerId)},0,${hardPity})">
        |‹
      </button>
      <button class="btn btn-secondary btn-sm" ${offset === 0 ? 'disabled' : ''}
              onclick="loadHistoryTable('${gameId}','${groupId}',${JSON.stringify(bannerId)},${Math.max(0, offset - limit)},${hardPity})">
        ‹ Prev
      </button>
      <span style="font-size:0.82rem;color:var(--text-secondary);font-family:'JetBrains Mono',monospace">
        Page ${curPage + 1} of ${pageCount} · ${total} pulls
      </span>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="loadHistoryTable('${gameId}','${groupId}',${JSON.stringify(bannerId)},${offset + limit},${hardPity})">
        Next ›
      </button>
      <button class="btn btn-secondary btn-sm" ${offset + limit >= total ? 'disabled' : ''}
              onclick="loadHistoryTable('${gameId}','${groupId}',${JSON.stringify(bannerId)},${(pageCount - 1) * limit},${hardPity})">
        ›|
      </button>
    </div>
  `;

  container.innerHTML = `
    <div class="pull-table-wrap">
      <div class="table-toolbar">
        <div class="table-search-wrap">
          <span class="search-icon">🔍</span>
          <input type="text"
                 class="search-input"
                 placeholder="Search operator, weapon, or banner..."
                 value="${escHtml(_historySearchQuery)}"
                 oninput="handleHistorySearch(this.value)"
                 aria-label="Search pulls">
        </div>
        <div class="table-page-size-wrap">
          <span>Rows per page:</span>
          <select class="select-page-size" onchange="handlePageSizeChange(this.value)" aria-label="Rows per page">
            <option value="10" ${limit === 10 ? 'selected' : ''}>10</option>
            <option value="25" ${limit === 25 ? 'selected' : ''}>25</option>
            <option value="50" ${limit === 50 ? 'selected' : ''}>50</option>
            <option value="100" ${limit === 100 ? 'selected' : ''}>100</option>
          </select>
        </div>
      </div>

      <div style="overflow-x:auto">
        <table>
          <thead>
            <tr>
              <th style="width:70px">Pull No.</th>
              <th>Item Name</th>
              <th style="width:80px">Rarity</th>
              <th style="width:90px">Pity</th>
              <th style="width:110px">Outcome</th>
              <th>Banner</th>
              <th>Date Received</th>
            </tr>
          </thead>
          <tbody>
            ${pulls.length > 0 ? rows : `<tr><td colspan="7" style="text-align:center;padding:32px;color:var(--text-muted)">No pulls matching search.</td></tr>`}
          </tbody>
        </table>
      </div>
      ${paginationHtml}
    </div>
  `;
}

// ═══════════════════════════════════════════════════════════════════
// ─── Refresh Trigger & Polling (Unified for all games) ────────────
// ═══════════════════════════════════════════════════════════════════
async function triggerRefresh(gameId) {
  if (isCloudReadOnly()) return;
  const errPrefix = getGameDomPrefix(gameId);
  const errBanner = document.getElementById(`${errPrefix}error`);
  const errActions = document.getElementById(`${errPrefix}error-actions`);
  if (errBanner) {
    errBanner.style.display = 'none';
    errBanner.classList.remove('game-running');
  }
  if (errActions) errActions.style.display = 'none';

  // ── HIGHEST PRIORITY CHECK: Process Guard Pre-Check ───────────────
  try {
    const runningCheck = await API.get(`/api/games/${gameId}/check_running`);
    if (runningCheck && runningCheck.is_running) {
      toast('Cannot update: Game or launcher is running', 'error');
      updateGameRunningBadge(gameId, true);
      openGameRunningModal(gameId, runningCheck);
      showGameError(runningCheck.message, runningCheck.hint, gameId, true);
      return;
    } else {
      updateGameRunningBadge(gameId, false);
    }
  } catch (_) {
    // If check endpoint has a transient issue, continue to refresh POST which also enforces this
  }

  try {
    await API.post(`/api/games/${gameId}/refresh`);
    setRefreshRunning(true, gameId);
    updateRefreshUI({ state: 'running', stage: 'starting', message: 'Initiating refresh…' }, gameId);
    startPolling(gameId);
  } catch (e) {
    if (e.detail?.code === 'game_running') {
      toast('Cannot update: Game or launcher is running', 'error');
      updateGameRunningBadge(gameId, true);
      openGameRunningModal(gameId, e.detail);
      showGameError(e.detail.message, e.detail.hint, gameId, true);
    } else if (e.message === 'already_running' || e.message === 'Refresh already in progress') {
      toast('A refresh is already running', 'info');
      startPolling(gameId);
    } else {
      toast(`Refresh failed: ${e.message}`, 'error');
      showGameError(e.message, 'Make sure credentials or log files are available.', gameId, false);
    }
  }
}

function getGameDomPrefix(gameId) {
  if (gameId === 'wuwa') return 'wuwa-';
  if (gameId === 'silver_palace') return 'silver_palace-';
  if (gameId === 'nte') return 'nte-';
  return 'game-';
}

function getGameDisplayName(gameId) {
  if (gameId === 'wuwa') return 'Wuthering Waves';
  if (gameId === 'silver_palace') return 'Silver Palace';
  if (gameId === 'nte') return 'Neverness to Everness';
  return 'Arknights: Endfield';
}

function setRefreshRunning(running, gameId = 'endfield') {
  const btnId = gameId === 'wuwa'
    ? 'wuwa-refresh-btn'
    : (gameId === 'silver_palace' ? 'silver_palace-refresh-btn' : 'game-refresh-btn');
  const btn = document.getElementById(btnId);
  if (btn) btn.disabled = running;
}

function startPolling(gameId) {
  if (_pollTimer) return;
  _pollTimer = setInterval(() => pollStatus(gameId), 800);
}

async function pollStatus(gameId) {
  try {
    const s = await API.get(`/api/games/${gameId}/refresh/status`);
    updateRefreshUI(s, gameId);

    if (s.state === 'done' || s.state === 'failed') {
      clearInterval(_pollTimer);
      _pollTimer = null;
      setRefreshRunning(false, gameId);

      if (s.state === 'done') {
        toast(`Refresh complete: ${s.new_pulls} new pull(s)`, 'success');
        if (gameId === 'wuwa') {
          await refreshWuwaData();
        } else if (gameId === 'silver_palace') {
          await refreshSilverPalaceData();
        } else {
          await refreshEndfieldData();
        }
      } else {
        toast(`Refresh failed: ${s.error || s.message}`, 'error');
        const isGameRunning = s.game_running || s.stage === 'game_running';
        if (isGameRunning) {
          updateGameRunningBadge(gameId, true);
          openGameRunningModal(gameId, s);
        }
        showGameError(s.error || s.message, s.hint, gameId, isGameRunning);
      }
    }
  } catch (e) {
    // Keep polling on transient network error
  }
}

function updateRefreshUI(s, gameId = 'endfield') {
  const elId = `${getGameDomPrefix(gameId)}refresh-status`;
  const el = document.getElementById(elId);
  if (!el) return;

  const isRunning = s.state === 'running';
  el.className = `refresh-status-box ${isRunning ? 'running' : s.state}`;

  if (isRunning) {
    el.innerHTML = `<span class="spinner"></span> <span>${escHtml(s.stage || 'Processing')} — ${escHtml(s.message || '')}</span>`;
  } else if (s.state === 'done') {
    el.innerHTML = `✓ ${s.new_pulls ?? 0} new pull(s) added`;
  } else if (s.state === 'failed') {
    el.innerHTML = `⚠ ${escHtml(s.error || s.message || 'Failed')}`;
  } else {
    el.innerHTML = '';
  }
}

function showGameError(msg, hint, gameId = 'endfield', isGameRunning = false) {
  const prefix = getGameDomPrefix(gameId);
  const el = document.getElementById(`${prefix}error`);
  const msgEl = document.getElementById(`${prefix}error-msg`);
  const hintEl = document.getElementById(`${prefix}error-hint`);
  const actionsEl = document.getElementById(`${prefix}error-actions`);
  if (!el || !msgEl) return;

  msgEl.textContent = msg || 'An unexpected error occurred.';
  if (hintEl) hintEl.textContent = hint || '';
  if (isGameRunning) {
    el.classList.add('game-running');
    if (actionsEl) actionsEl.style.display = 'block';
  } else {
    el.classList.remove('game-running');
    if (actionsEl) actionsEl.style.display = 'none';
  }
  el.style.display = 'block';
}

// ═══════════════════════════════════════════════════════════════════
// ─── Game & Launcher Running Modal (Highest-Priority Process Guard) ─
// ═══════════════════════════════════════════════════════════════════
let _activeRunningModalGameId = 'wuwa';

function openGameRunningModal(gameId, data = null) {
  if (isCloudReadOnly()) return;
  _activeRunningModalGameId = gameId || 'wuwa';
  const modal = document.getElementById('game-running-modal');
  if (!modal) return;

  const gameName = getGameDisplayName(gameId);
  const nameEl = document.getElementById('running-alert-game-name');
  if (nameEl) nameEl.textContent = gameName;

  const descEl = document.getElementById('running-alert-desc');
  if (descEl) {
    descEl.innerHTML = `
      Aether Tracker has a strict safety rule: it cannot read any file inside the game folder or update history while <strong>${escHtml(gameName)}</strong> or its launcher is running.
      <br><br>
      <strong>You must close ${escHtml(gameName)} completely, including the launcher, before updating.</strong>
    `;
  }

  renderRunningProcessesList(data?.running_processes || []);
  modal.style.display = 'flex';
}

function closeGameRunningModal() {
  const modal = document.getElementById('game-running-modal');
  if (modal) modal.style.display = 'none';
}

function renderRunningProcessesList(procs) {
  const container = document.getElementById('running-procs-list');
  if (!container) return;

  if (!procs || procs.length === 0) {
    container.innerHTML = `
      <div style="padding: 12px; color: var(--text-muted); font-size: 0.8rem; text-align: center;">
        Scanning for active game or launcher processes…
      </div>
    `;
    return;
  }

  container.innerHTML = procs.map(p => {
    const pName = typeof p === 'string' ? p : p.name;
    const pType = typeof p === 'string' ? 'process' : (p.type || 'process');
    const pPid = p.pid ? `PID: ${p.pid}` : '';
    const isLauncher = pType === 'launcher' || /launch/i.test(pName);
    const icon = isLauncher ? '🚀' : '🎮';
    const tagClass = isLauncher ? 'launcher' : 'game';
    const tagLabel = isLauncher ? 'Launcher Process' : 'Game Client';

    return `
      <div class="running-proc-chip" id="proc-chip-${escHtml(pName)}">
        <div class="running-proc-name-wrap">
          <span class="running-proc-icon">${icon}</span>
          <span class="running-proc-name">${escHtml(pName)}</span>
        </div>
        <div class="running-proc-meta">
          <span class="running-proc-type-tag ${tagClass}">${tagLabel}</span>
          ${pPid ? `<span class="running-proc-pid">${pPid}</span>` : ''}
        </div>
      </div>
    `;
  }).join('');
}

async function recheckGameRunningAndRetry() {
  const gameId = _activeRunningModalGameId || 'wuwa';
  const btn = document.getElementById('btn-recheck-running');
  const btnText = document.getElementById('btn-recheck-running-text');
  if (btn) btn.disabled = true;
  if (btnText) btnText.textContent = 'Checking processes…';

  try {
    const status = await API.get(`/api/games/${gameId}/check_running`);
    if (status.is_running) {
      renderRunningProcessesList(status.running_processes);
      // Highlight existing chips with shake animation
      const chips = document.querySelectorAll('.running-proc-chip');
      chips.forEach(c => c.classList.add('still-open'));
      setTimeout(() => chips.forEach(c => c.classList.remove('still-open')), 600);
      toast('Still running: Please close all processes completely.', 'error');
    } else {
      toast('All game processes closed! Proceeding with update…', 'success');
      closeGameRunningModal();
      updateGameRunningBadge(gameId, false);
      const prefix = getGameDomPrefix(gameId);
      const errBanner = document.getElementById(`${prefix}error`);
      if (errBanner) errBanner.style.display = 'none';
      await triggerRefresh(gameId);
    }
  } catch (err) {
    toast(`Check failed: ${err.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
    if (btnText) btnText.textContent = 'Check Again & Update';
  }
}

function updateGameRunningBadge(gameId, isRunning) {
  const badgeId = `${gameId}-running-badge`;
  const badge = document.getElementById(badgeId);
  if (badge) {
    badge.style.display = isRunning ? 'inline-flex' : 'none';
  }
}

async function checkAndDisplayRunningStatus(gameId) {
  if (isCloudReadOnly()) {
    updateGameRunningBadge(gameId, false);
    return;
  }
  try {
    const data = await API.get(`/api/games/${gameId}/check_running`);
    updateGameRunningBadge(gameId, data.is_running);
  } catch (_) {}
}

// ═══════════════════════════════════════════════════════════════════
// ─── Export Modal Handlers ─────────────────────────────────────────
// ═══════════════════════════════════════════════════════════════════
let _currentExportGameId = 'wuwa';
let _selectedExportFormat = 'aether_json';
let _exportScope = 'current'; // 'current' | 'all'

async function openExportModal(gameId = null) {
  if (window.innerWidth <= 640) closeMobileDrawer(false);
  _currentExportGameId = gameId || (_activeView === 'endfield' ? 'endfield' : (_activeView === 'nte' ? 'nte' : (_activeView === 'silver_palace' ? 'silver_palace' : 'wuwa')));
  _exportScope = 'current';
  _selectedExportFormat = 'aether_json';

  const modal = document.getElementById('export-modal');
  if (modal) modal.style.display = 'flex';

  updateExportScopeUI();
  updateExportFormatUI();
  await updateExportStatsPreview();
}

function closeExportModal() {
  const modal = document.getElementById('export-modal');
  if (modal) modal.style.display = 'none';
}

function setExportScope(scope) {
  _exportScope = scope;
  updateExportScopeUI();
  updateExportStatsPreview();
}

function updateExportScopeUI() {
  const currentBtn = document.getElementById('export-scope-current');
  const allBtn = document.getElementById('export-scope-all');
  const iconEl = document.getElementById('export-scope-current-icon');
  const nameEl = document.getElementById('export-scope-current-name');

  if (currentBtn) currentBtn.classList.toggle('active', _exportScope === 'current');
  if (allBtn) allBtn.classList.toggle('active', _exportScope === 'all');

  const isWuwa = _currentExportGameId === 'wuwa';
  const isNte = _currentExportGameId === 'nte';
  const isSp = _currentExportGameId === 'silver_palace';
  if (iconEl) iconEl.textContent = isNte ? '🎲' : (isWuwa ? '🌊' : (isSp ? '🕵️' : '⚔'));
  if (nameEl) nameEl.textContent = isNte ? 'Neverness to Everness' : (isWuwa ? 'Wuthering Waves' : (isSp ? 'Silver Palace' : 'Arknights: Endfield'));

  // If "all" or non-wuwa is selected, disable WuWa Tracker format card
  const wuwaCard = document.getElementById('format-card-wuwa');
  if (wuwaCard) {
    if (_exportScope === 'all' || !isWuwa) {
      wuwaCard.style.opacity = '0.4';
      wuwaCard.style.pointerEvents = 'none';
      if (_selectedExportFormat === 'wuwa_tracker') {
        _selectedExportFormat = 'aether_json';
        updateExportFormatUI();
      }
    } else {
      wuwaCard.style.opacity = '1';
      wuwaCard.style.pointerEvents = 'auto';
    }
  }
}

function selectExportFormat(fmt) {
  _selectedExportFormat = fmt;
  updateExportFormatUI();
}

function updateExportFormatUI() {
  ['aether', 'wuwa', 'csv', 'd1'].forEach(f => {
    const card = document.getElementById(`format-card-${f}`);
    const isTarget = (_selectedExportFormat === 'aether_json' && f === 'aether') ||
                     (_selectedExportFormat === 'wuwa_tracker' && f === 'wuwa') ||
                     (_selectedExportFormat === 'csv' && f === 'csv') ||
                     (_selectedExportFormat === 'd1_sql' && f === 'd1');
    if (card) card.classList.toggle('active', isTarget);
  });
}

async function updateExportStatsPreview() {
  const countEl = document.getElementById('export-stat-count');
  const topEl = document.getElementById('export-stat-top');
  const datesEl = document.getElementById('export-stat-dates');

  if (countEl) countEl.textContent = 'Calculating…';
  if (topEl) topEl.textContent = '—';
  if (datesEl) datesEl.textContent = '—';

  try {
    if (_exportScope === 'all') {
      const games = await API.get('/api/games');
      const totalPulls = (games || []).reduce((s, g) => s + (g.total_pulls || 0), 0);
      const topCount = (games || []).reduce((s, g) => s + (g.top_rarity_count || 0), 0);
      if (countEl) countEl.textContent = `${totalPulls.toLocaleString()} pulls (All Games)`;
      if (topEl) topEl.textContent = `${topCount} top-rarity items`;
      if (datesEl) datesEl.textContent = 'All available history';
    } else {
      const stats = await API.get(`/api/games/${_currentExportGameId}/stats`);
      const luck = stats?.luck_rating;
      if (countEl) countEl.textContent = `${(luck?.total_pulls || 0).toLocaleString()} pulls`;
      const topRarity = stats?.top_rarity || 5;
      if (topEl) topEl.textContent = `${luck?.top_pulls_count || 0} (${topRarity}★)`;
      if (datesEl) datesEl.textContent = 'Lifetime recorded';
    }
  } catch {
    if (countEl) countEl.textContent = 'Ready';
  }
}

function executeExportDownload() {
  const downloadBtn = document.getElementById('btn-download-export');
  if (downloadBtn) {
    downloadBtn.disabled = true;
    downloadBtn.innerHTML = '<span class="btn-icon">⏳</span><span class="btn-text">Preparing Download…</span>';
  }

  let downloadUrl = '';
  if (_selectedExportFormat === 'd1_sql') {
    const gameParam = _exportScope === 'all' ? '' : `?game=${_currentExportGameId}`;
    downloadUrl = `/api/d1/export_sql${gameParam}`;
  } else if (_exportScope === 'all') {
    const fmtParam = _selectedExportFormat === 'csv' ? 'csv' : 'json';
    downloadUrl = `/api/export/all?format=${fmtParam}`;
  } else {
    downloadUrl = `/api/games/${_currentExportGameId}/export?format=${_selectedExportFormat}`;
  }

  // Trigger browser download via invisible link
  const a = document.createElement('a');
  a.href = downloadUrl;
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  setTimeout(() => a.remove(), 1000);

  setTimeout(() => {
    if (downloadBtn) {
      downloadBtn.disabled = false;
      downloadBtn.innerHTML = '<span class="btn-icon">💾</span><span class="btn-text">Download Backup File</span>';
    }
    toast('Download started! File saved successfully.', 'success');
    closeExportModal();
  }, 600);
}

// ═══════════════════════════════════════════════════════════════════
// ─── Import Modal Handlers (File & URL) ───────────────────────────
// ═══════════════════════════════════════════════════════════════════
let _currentImportGameId = 'wuwa';
let _selectedImportFile = null;
let _selectedImportText = null;
let _importPreviewData = null;

function openImportModal(gameId = null) {
  if (isCloudReadOnly()) return;
  if (window.innerWidth <= 640) closeMobileDrawer(false);
  _currentImportGameId = gameId || (_activeView === 'endfield' ? 'endfield' : (_activeView === 'nte' ? 'nte' : (_activeView === 'silver_palace' ? 'silver_palace' : 'wuwa')));
  _selectedImportFile = null;
  _selectedImportText = null;
  _importPreviewData = null;

  const modal = document.getElementById('import-modal');
  if (modal) modal.style.display = 'flex';

  const previewBox = document.getElementById('import-preview-box');
  if (previewBox) previewBox.style.display = 'none';

  const submitBtn = document.getElementById('btn-submit-file');
  if (submitBtn) {
    submitBtn.disabled = true;
    const btnText = document.getElementById('btn-submit-file-text');
    if (btnText) btnText.textContent = 'Select a File to Import';
  }

  const dropText = document.getElementById('drop-text');
  if (dropText) dropText.textContent = 'Click to choose a file or drag & drop it here';

  const fileInput = document.getElementById('input-file-any');
  if (fileInput) fileInput.value = '';

  const urlInput = document.getElementById('input-import-url');
  if (urlInput) {
    urlInput.value = '';
    urlInput.placeholder = _currentImportGameId === 'nte'
      ? 'Neverness to Everness uses Screenshot AI OCR rather than webview links.'
      : (_currentImportGameId === 'wuwa'
        ? 'https://aki-gm-resources-oversea.aki-game.net/aki/gacha/index.html#/record?...'
        : (_currentImportGameId === 'silver_palace'
          ? 'https://pd-release-asia-gacha.silverpalacegame.com/gacha/redirect?...'
          : 'https://ef-webview.gryphline.com/api/record/...'));
  }

  const urlHelp = document.getElementById('url-help-text');
  if (urlHelp) {
    urlHelp.textContent = _currentImportGameId === 'nte'
      ? 'Note: Neverness to Everness does not have a webview link. Please use the "Upload Screenshot (AI Scan)" button on the NTE page, or import a JSON/CSV backup file.'
      : (_currentImportGameId === 'wuwa'
        ? 'Paste the Kuro Games Convene Record URL extracted from game logs or helper script.'
        : (_currentImportGameId === 'silver_palace'
          ? 'Paste Silver Palace capture string (uid|worldId|poolId:token|...) or /gacha/redirect URL(s).'
          : 'Paste the Gryphline Headhunting webview link extracted from cache/webview.'));
  }

  switchImportTab('file');
}

function closeImportModal() {
  const modal = document.getElementById('import-modal');
  if (modal) modal.style.display = 'none';
  _selectedImportFile = null;
  _selectedImportText = null;
  _importPreviewData = null;
}

function switchImportTab(tab) {
  const tabBtnFile = document.getElementById('tab-btn-file');
  const tabBtnUrl = document.getElementById('tab-btn-url');
  const panelFile = document.getElementById('panel-import-file');
  const panelUrl = document.getElementById('panel-import-url');

  if (tab === 'file') {
    if (tabBtnFile) tabBtnFile.classList.add('active');
    if (tabBtnUrl) tabBtnUrl.classList.remove('active');
    if (panelFile) panelFile.style.display = 'block';
    if (panelUrl) panelUrl.style.display = 'none';
  } else {
    if (tabBtnFile) tabBtnFile.classList.remove('active');
    if (tabBtnUrl) tabBtnUrl.classList.add('active');
    if (panelFile) panelFile.style.display = 'none';
    if (panelUrl) panelUrl.style.display = 'block';
  }
}

async function handleFileSelected(event) {
  const files = event.target?.files || event.dataTransfer?.files;
  if (!files || files.length === 0) return;

  const file = files[0];
  const nameLower = file.name.toLowerCase();
  if (!nameLower.endsWith('.json') && !nameLower.endsWith('.csv')) {
    toast('Please select a valid .json or .csv backup file', 'warning');
    return;
  }

  _selectedImportFile = file;

  const dropText = document.getElementById('drop-text');
  if (dropText) {
    dropText.textContent = `Analyzing: ${file.name}…`;
  }

  try {
    const text = await file.text();
    _selectedImportText = text;

    // Call pre-import preview API endpoint
    const previewRes = await fetch(`/api/games/${_currentImportGameId}/import_preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: text }),
    });

    const preview = await previewRes.json();
    if (!preview.valid) {
      toast(preview.error || 'Could not recognize pull records in this file', 'error');
      if (dropText) dropText.textContent = 'File not recognized. Please choose another.';
      return;
    }

    _importPreviewData = preview;

    // Populate and show Preview Box
    const previewBox = document.getElementById('import-preview-box');
    const fnEl = document.getElementById('preview-filename');
    const fsEl = document.getElementById('preview-filesize');
    const badgeEl = document.getElementById('preview-game-badge');
    const totalEl = document.getElementById('prev-stat-total');
    const newEl = document.getElementById('prev-stat-new');
    const dupEl = document.getElementById('prev-stat-dup');
    const topEl = document.getElementById('prev-stat-top');
    const datesEl = document.getElementById('prev-meta-dates');
    const samplesEl = document.getElementById('prev-meta-samples');
    const submitBtn = document.getElementById('btn-submit-file');
    const btnText = document.getElementById('btn-submit-file-text');

    if (fnEl) fnEl.textContent = file.name;
    if (fsEl) fsEl.textContent = `${(file.size / 1024).toFixed(1)} KB`;

    if (badgeEl) {
      const g = preview.detected_game || _currentImportGameId;
      badgeEl.textContent = g === 'wuwa' ? '🌊 Wuthering Waves' : (g === 'silver_palace' ? '🕵️ Silver Palace' : (g === 'nte' ? '🎲 Neverness to Everness' : '⚔ Arknights: Endfield'));
    }

    if (totalEl) totalEl.textContent = (preview.total_records || 0).toLocaleString();
    if (newEl) newEl.textContent = (preview.new_records || 0).toLocaleString();
    if (dupEl) dupEl.textContent = (preview.duplicate_records || 0).toLocaleString();

    const topCount = preview.rarity_counts ? (preview.rarity_counts[5] || preview.rarity_counts[6] || 0) : 0;
    if (topEl) topEl.textContent = topCount.toLocaleString();

    if (datesEl) {
      datesEl.textContent = `${preview.earliest_date || '—'} → ${preview.latest_date || '—'}`;
    }

    if (samplesEl) {
      samplesEl.textContent = (preview.sample_top_items && preview.sample_top_items.length > 0)
        ? preview.sample_top_items.join(', ')
        : '—';
    }

    if (previewBox) previewBox.style.display = 'block';

    if (submitBtn) {
      submitBtn.disabled = false;
      if (btnText) {
        btnText.textContent = preview.new_records > 0
          ? `Import ${preview.new_records.toLocaleString()} New Pulls`
          : `All ${preview.total_records.toLocaleString()} Pulls Already in Database`;
      }
    }

    if (dropText) {
      dropText.textContent = `Selected: ${file.name}`;
    }

  } catch (err) {
    toast(`Failed to read file: ${err.message}`, 'error');
    if (dropText) dropText.textContent = 'Click to choose a file or drag & drop it here';
  }
}

async function submitImportFile() {
  if (!_selectedImportText) {
    toast('No file selected', 'warning');
    return;
  }

  const submitBtn = document.getElementById('btn-submit-file');
  const btnText = document.getElementById('btn-submit-file-text');
  if (submitBtn) {
    submitBtn.disabled = true;
    if (btnText) btnText.textContent = 'Saving Pulls to Database…';
  }

  try {
    const targetGame = _importPreviewData?.detected_game || _currentImportGameId;
    const res = await API.post(`/api/games/${targetGame}/import_json`, {
      content: _selectedImportText,
    });

    closeImportModal();

    const imported = res.imported_count ?? res.new_pulls ?? 0;
    const dups = res.duplicate_count ?? 0;
    toast(`Import complete: ${imported} new pulls added (${dups} duplicates skipped)!`, 'success');

    // Refresh active data
    if (targetGame === 'wuwa') {
      await refreshWuwaData();
    } else if (targetGame === 'endfield') {
      await refreshEndfieldData();
    } else if (targetGame === 'silver_palace') {
      await refreshSilverPalaceData();
    } else if (targetGame === 'nte') {
      await refreshNteData();
    }
    updateTopBarStats();
  } catch (e) {
    toast(`Import failed: ${e.message}`, 'error');
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      if (btnText) btnText.textContent = 'Select a File to Import';
    }
  }
}

async function submitImportUrl() {
  const input = document.getElementById('input-import-url');
  const submitBtn = document.getElementById('btn-submit-url');
  const url = (input?.value || '').trim();

  if (!url) {
    toast('Please enter a valid convene URL', 'warning');
    return;
  }

  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.textContent = 'Importing…';
  }

  try {
    const res = await API.post(`/api/games/${_currentImportGameId}/import_url`, { url });
    closeImportModal();
    toast(`Successfully started URL import for ${_currentImportGameId}!`, 'success');
    if (_currentImportGameId === 'wuwa') {
      await refreshWuwaData();
    } else if (_currentImportGameId === 'endfield') {
      await refreshEndfieldData();
    } else if (_currentImportGameId === 'silver_palace') {
      setRefreshRunning(true, 'silver_palace');
      startPolling('silver_palace');
    }
    updateTopBarStats();
  } catch (e) {
    toast(`Import failed: ${e.message}`, 'error');
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Import from URL';
    }
  }
}

// Setup drag and drop for modal
function setupDropZone() {
  const dropZone = document.getElementById('file-drop-zone');
  if (!dropZone) return;

  ['dragenter', 'dragover'].forEach(eventName => {
    dropZone.addEventListener(eventName, e => {
      e.preventDefault();
      e.stopPropagation();
      dropZone.classList.add('drag-over');
    }, false);
  });

  ['dragleave', 'drop'].forEach(eventName => {
    dropZone.addEventListener(eventName, e => {
      e.preventDefault();
      e.stopPropagation();
      dropZone.classList.remove('drag-over');
    }, false);
  });

  dropZone.addEventListener('drop', e => {
    handleFileSelected(e);
  }, false);
}

// ─── Top Bar & Connection Status ──────────────────────────────────
async function updateTopBarStats() {
  const chipVal = document.getElementById('top-total-pulls');
  if (!chipVal) return;
  try {
    const games = await API.get('/api/games');
    const totalPulls = (games || []).reduce((sum, g) => sum + (g.total_pulls || 0), 0);
    chipVal.textContent = totalPulls.toLocaleString();
  } catch {
    // Non-critical
  }
}

let _runtimeCapabilities = {
  mode: 'local',
  read_only: false,
  can_refresh: true,
  can_import: true,
  can_delete: true,
  can_sync_push: true,
  last_synced_at: null,
  deployed_web_url: '',
};

async function initRuntimeCapabilities() {
  try {
    const caps = await API.get('/api/capabilities');
    if (caps && caps.mode) _runtimeCapabilities = caps;
  } catch {
    // Fallback to local defaults if endpoint unavailable
  }
  applyRuntimeCapabilitiesUI();
}

function isCloudReadOnly() {
  return Boolean(
    _runtimeCapabilities.read_only ||
    _runtimeCapabilities.mode === 'cloud' ||
    document.body.classList.contains('cloud-read-only')
  );
}

function applyRuntimeCapabilitiesUI() {
  const isCloud = Boolean(_runtimeCapabilities.read_only || _runtimeCapabilities.mode === 'cloud');
  document.body.classList.toggle('cloud-read-only', isCloud);
  if (isCloud) {
    document.querySelectorAll('.badge-running').forEach((el) => {
      el.style.display = 'none';
    });
  }

  const badge = document.getElementById('runtime-mode-badge');
  const badgeLabel = document.getElementById('runtime-mode-label');
  const privacy = document.getElementById('privacy-note');
  const statusText = document.getElementById('status-text');
  const readonlySync = document.getElementById('cloud-readonly-last-sync');
  const footerAvatar = document.getElementById('sidebar-footer-avatar');
  const brandSubtitle = document.getElementById('sidebar-brand-subtitle');

  if (badge && badgeLabel) {
    badge.className = `mode-badge ${isCloud ? 'cloud' : 'local'} mobile-inline-badge`;
    badgeLabel.textContent = isCloud ? 'Cloud View' : 'Local';
    badge.title = isCloud
      ? 'Read-only Cloudflare Edge Viewer backed by D1'
      : 'Local Windows collector (write authority)';
  }
  if (footerAvatar) footerAvatar.textContent = isCloud ? 'C' : 'L';
  if (brandSubtitle) brandSubtitle.textContent = isCloud ? 'Cloud Viewer' : 'Pull & Pity Tracker';
  if (privacy) privacy.textContent = isCloud ? 'Read-Only Viewer' : 'Local & Private';
  if (statusText && isCloud) statusText.textContent = window.location.host || 'Cloudflare Edge';
  if (readonlySync) {
    const ts = _runtimeCapabilities.last_synced_at;
    readonlySync.textContent = ts ? `Last synced: ${new Date(ts).toLocaleString()}` : 'Last synced: Pending first push';
  }
}

function updateSyncPill(state, label, title = '') {
  const pill = document.getElementById('top-sync-pill');
  const labelEl = document.getElementById('top-sync-pill-label');
  if (!pill || !labelEl) return;
  pill.setAttribute('data-state', state);
  labelEl.textContent = label;
  if (title) pill.title = title;
}

async function pingHealth() {
  const dot = document.getElementById('status-dot');
  const text = document.getElementById('status-text');
  try {
    await API.get('/api/health');
    if (dot) dot.className = 'status-dot online';
    if (text) {
      text.textContent = _runtimeCapabilities.mode === 'cloud'
        ? (window.location.host || 'Cloudflare Edge')
        : (window.location.host || '127.0.0.1:8000');
    }
    if (_runtimeCapabilities.mode !== 'cloud') checkD1AutoSyncStatus();
  } catch {
    if (dot) dot.className = 'status-dot offline';
    if (text) text.textContent = 'Offline';
    updateSyncPill('offline', 'Offline', 'Backend unreachable');
  }
}

// ═══════════════════════════════════════════════════════════════════
// ─── Cloudflare D1 Automated Sync (aether_tracker_db) ─────────────
// ═══════════════════════════════════════════════════════════════════

async function checkD1AutoSyncStatus() {
  const el = document.getElementById('cloud-sync-status');
  try {
    const data = await API.get('/api/d1/status');
    const pending = Number(data?.pending_total || 0);
    const syncState = data?.last_sync_status || 'idle';

    if (el) {
      el.style.display = data && (data.connected || data.configured) ? 'inline-flex' : 'none';
      el.title = data?.connected
        ? `Connected to Cloudflare D1 (${data.database_name || 'aether_tracker_db'}) via ${data.mode || 'worker'}`
        : (data?.error || 'Cloudflare D1 configured (click to inspect)');
    }

    if (!data || (!data.connected && !data.configured)) {
      updateSyncPill('offline', 'Cloud Standby', 'Configure Cloudflare D1 in .env to enable sync');
    } else if (syncState === 'auth_required') {
      updateSyncPill('auth_required', 'Auth Needed', data.last_sync_error || 'Sync token rejected — check CF_SYNC_TOKEN');
    } else if (syncState === 'error' || !data.connected) {
      updateSyncPill('error', 'Sync Error', data.last_sync_error || data.error || 'Could not reach Cloudflare Worker');
    } else if (pending > 0) {
      updateSyncPill('stale', `${pending.toLocaleString()} pending`, 'Local changes ready to push to Cloudflare');
    } else if (data.last_synced_at) {
      updateSyncPill('synced', 'Synced', `Last synced: ${new Date(data.last_synced_at).toLocaleString()}`);
    } else {
      updateSyncPill('stale', 'Ready to Sync', 'Click to preview and push pulls to Cloudflare');
    }
  } catch {
    if (el) el.style.display = 'none';
    updateSyncPill('offline', 'Cloud Standby', 'Status unavailable');
  }
}

// ═══════════════════════════════════════════════════════════════════
// ─── Cloudflare D1 Version History & Rollback Manager ─────────────
// ═══════════════════════════════════════════════════════════════════

let _d1ActiveFilter = 'all';
let _d1SnapshotsCache = [];

function openD1HistoryModal() {
  if (isCloudReadOnly()) return;
  if (window.innerWidth <= 640) closeMobileDrawer(false);
  const modal = document.getElementById('d1-history-modal');
  if (!modal) return;
  modal.style.display = 'flex';
  checkD1StatusInModal();
  loadD1HistorySnapshots(_d1ActiveFilter);
}
window.openD1HistoryModal = openD1HistoryModal;
window.openD1Modal = openD1HistoryModal;

function closeD1HistoryModal() {
  const modal = document.getElementById('d1-history-modal');
  if (modal) modal.style.display = 'none';
}
window.closeD1HistoryModal = closeD1HistoryModal;
window.closeD1Modal = closeD1HistoryModal;

async function checkD1StatusInModal() {
  const dot = document.getElementById('d1-modal-status-dot');
  const title = document.getElementById('d1-modal-status-title');
  const desc = document.getElementById('d1-modal-status-desc');
  const banner = document.getElementById('d1-modal-status-banner');
  const dbTag = document.getElementById('d1-modal-db-tag');

  try {
    const data = await API.get('/api/d1/status');
    if (dbTag) dbTag.textContent = data.database_name || 'aether_tracker_db';
    const lastMeta = document.getElementById('d1-last-synced-meta');
    const openLink = document.getElementById('d1-open-web-link');
    if (lastMeta) {
      const pending = Number(data.pending_total || 0);
      const lastText = data.last_synced_at ? new Date(data.last_synced_at).toLocaleString() : 'Never';
      lastMeta.textContent = pending > 0
        ? `Last synced: ${lastText} • ${pending.toLocaleString()} local change(s) pending`
        : `Last synced: ${lastText}`;
    }
    if (openLink) {
      const targetUrl = data.deployed_web_url || data.worker_url || '';
      if (targetUrl && /^https?:\/\//i.test(targetUrl)) {
        openLink.href = targetUrl;
        openLink.style.display = 'inline-flex';
      } else {
        openLink.style.display = 'none';
      }
    }
    if (data.connected) {
      if (banner) banner.className = 'd1-status-banner connected';
      if (dot) dot.className = 'd1-status-indicator online';
      if (title) title.textContent = 'Cloudflare D1 Live & Connected';
      if (desc) desc.textContent = `Remote: ${data.database_name || 'aether_tracker_db'} (${data.mode === 'worker' ? 'Cloudflare Worker' : 'REST API'})`;
    } else if (data.configured) {
      if (banner) banner.className = 'd1-status-banner unconfigured';
      if (dot) dot.className = 'd1-status-indicator warning';
      if (title) title.textContent = 'Cloudflare D1 Configured (Offline / Checking)';
      if (desc) desc.textContent = data.error || 'Snapshots stored in local database with automatic cloud sync';
    } else {
      if (banner) banner.className = 'd1-status-banner unconfigured';
      if (dot) dot.className = 'd1-status-indicator offline';
      if (title) title.textContent = 'Local Snapshot Storage (D1 Standby)';
      if (desc) desc.textContent = 'Snapshots saved safely to local SQLite. Configure D1 in .env for remote sync.';
    }
  } catch (err) {
    if (title) title.textContent = 'Local Snapshot Storage';
    if (desc) desc.textContent = 'Snapshots preserved locally.';
  }
}

async function previewD1Sync(full = false) {
  const grid = document.getElementById('d1-sync-diff-grid');
  const btn = document.getElementById('d1-preview-btn');
  if (btn) btn.disabled = true;
  try {
    const diff = await API.post('/api/d1/preview', { full });
    if (grid) grid.style.display = 'grid';
    const upEl = document.getElementById('d1-diff-upsert');
    const delEl = document.getElementById('d1-diff-delete');
    const sizeEl = document.getElementById('d1-diff-size');
    if (upEl) upEl.textContent = Number(diff.to_upsert || 0).toLocaleString();
    if (delEl) delEl.textContent = Number(diff.to_delete || 0).toLocaleString();
    if (sizeEl) sizeEl.textContent = `${((diff.bytes_estimate || 0) / 1024).toFixed(1)} KB`;
    toast(`Preview ready: ${diff.to_upsert || 0} upsert(s), ${diff.to_delete || 0} delete(s).`, 'info', 2800);
  } catch (err) {
    toast(`Preview failed: ${err.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}
window.previewD1Sync = previewD1Sync;

async function pushD1SyncNow(full = false) {
  const btn = document.getElementById('d1-push-btn');
  if (btn) btn.disabled = true;
  updateSyncPill('syncing', 'Syncing…', 'Pushing pulls & read models to Cloudflare D1');
  try {
    const res = await API.post('/api/d1/sync', { full });
    toast(res.message || 'Synced to Cloudflare D1!', 'success', 4500);
    await checkD1StatusInModal();
    await checkD1AutoSyncStatus();
  } catch (err) {
    const isAuth = /401|403|token/i.test(err.message || '');
    updateSyncPill(isAuth ? 'auth_required' : 'error', isAuth ? 'Auth Needed' : 'Sync Error', err.message);
    toast(`Sync failed: ${err.message}`, 'error', 5000);
  } finally {
    if (btn) btn.disabled = false;
  }
}
window.pushD1SyncNow = pushD1SyncNow;

function filterD1Snapshots(scope) {
  _d1ActiveFilter = scope;
  ['all', 'wuwa', 'endfield', 'nte'].forEach(s => {
    const btn = document.getElementById(`snap-filter-${s}`);
    if (btn) btn.classList.toggle('active', s === scope);
  });
  loadD1HistorySnapshots(scope === 'all' ? null : scope);
}
window.filterD1Snapshots = filterD1Snapshots;

async function loadD1HistorySnapshots(filterGame = null) {
  const container = document.getElementById('d1-snapshots-container');
  if (!container) return;

  container.innerHTML = `<div style="color:var(--text-muted);font-size:0.84rem;padding:24px;text-align:center;">Loading snapshots from Cloudflare D1…</div>`;

  try {
    const query = filterGame && filterGame !== 'all' ? `?game=${encodeURIComponent(filterGame)}` : '';
    const res = await API.get(`/api/d1/snapshots${query}`);
    _d1SnapshotsCache = res.snapshots || [];
    renderD1Snapshots(_d1SnapshotsCache);
  } catch (err) {
    container.innerHTML = `<div class="error-banner">Failed to load snapshots: ${escHtml(err.message)}</div>`;
  }
}
window.loadD1HistorySnapshots = loadD1HistorySnapshots;

function renderD1Snapshots(snapshots) {
  const container = document.getElementById('d1-snapshots-container');
  if (!container) return;

  if (!snapshots || snapshots.length === 0) {
    container.innerHTML = `
      <div style="text-align:center;padding:36px 20px;background:var(--bg-surface);border:1px dashed var(--border-subtle);border-radius:var(--radius-sm);">
        <div style="font-size:2rem;margin-bottom:8px;">☁️</div>
        <div style="font-size:13px;font-weight:600;color:var(--text);margin-bottom:4px;">No History Snapshots Yet</div>
        <div style="font-size:0.78rem;color:var(--text-muted);max-width:380px;margin:0 auto;">
          Whenever you clear pull history, a safety rollback snapshot is automatically archived to Cloudflare D1 so you never lose your data.
        </div>
      </div>
    `;
    return;
  }

  const gameLabels = {
    all: { name: 'All Games', icon: '🌐', cls: 'all' },
    wuwa: { name: 'Wuthering Waves', icon: '🌊', cls: 'wuwa' },
    endfield: { name: 'Arknights: Endfield', icon: '⚔', cls: 'endfield' },
    nte: { name: 'Neverness to Everness', icon: '🎲', cls: 'nte' }
  };

  container.innerHTML = snapshots.map(s => {
    const gInfo = gameLabels[s.game] || { name: s.game, icon: '🎮', cls: 'all' };
    const dateFormatted = s.created_at ? new Date(s.created_at).toLocaleString() : 'Recent';
    const isManual = s.reason === 'manual_snapshot';
    const reasonLabel = isManual ? '💾 Manual Backup' : '🗑️ Deleted History';
    const storageLabel = s.in_d1 ? '☁️ Cloudflare D1' : '💾 Local Backup';

    return `
      <div class="d1-snapshot-card">
        <div class="d1-snapshot-meta">
          <div class="d1-snapshot-title-row">
            <span class="d1-pill-badge ${gInfo.cls}">${gInfo.icon} ${escHtml(gInfo.name)}</span>
            <span style="color:var(--text);">${(s.pull_count || 0).toLocaleString()} pulls</span>
            <span class="d1-storage-badge">${storageLabel}</span>
          </div>
          <div class="d1-snapshot-sub-row">
            <span>📅 ${dateFormatted}</span>
            <span>•</span>
            <span>${reasonLabel}</span>
            <span>•</span>
            <code style="font-size:11px;color:var(--muted);">${escHtml(s.snapshot_id)}</code>
          </div>
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          <button class="btn btn-sm btn-rollback" onclick="confirmRollbackSnapshot('${s.snapshot_id}', '${escHtml(gInfo.name)}', ${s.pull_count})" title="Rollback this version">
            <span class="btn-icon">↺</span>
            <span class="btn-text">Rollback</span>
          </button>
          <button class="btn btn-secondary btn-sm" onclick="deleteD1Snapshot('${s.snapshot_id}')" title="Delete snapshot" style="color:var(--text-muted);padding:5px 8px;">
            ✕
          </button>
        </div>
      </div>
    `;
  }).join('');
}

async function confirmRollbackSnapshot(snapshotId, gameName, pullCount) {
  const countText = pullCount ? `${pullCount} pulls for ` : '';
  const ok = confirm(`⚠️ Are you sure you want to rollback ${countText}${gameName} from snapshot (${snapshotId})?\n\nThis will restore all recorded pull history back into your active tracker and recalculate all statistics.`);
  if (!ok) return;

  try {
    toast(`↺ Rolling back snapshot ${snapshotId}…`, 'info', 3000);
    const res = await API.post(`/api/d1/snapshots/${snapshotId}/rollback`);
    if (res && res.success) {
      toast(`✓ Successfully rolled back ${res.restored_count} pulls for ${gameName}!`, 'success', 5000);
      closeD1HistoryModal();

      // Reset caches and refresh views
      _dashboardDataCache = null;
      if (res.game === 'wuwa' || res.game === 'all') {
        _wuwaCurrentPage = { offset: 0, limit: 25 };
        _wuwaRawHistoryCache = [];
        await refreshWuwaData();
      }
      if (res.game === 'endfield' || res.game === 'all') {
        _currentPage = { offset: 0, limit: 25 };
        _rawHistoryCache = [];
        await refreshEndfieldData();
      }
      if (res.game === 'nte' || res.game === 'all') {
        _nteCurrentPage = { offset: 0, limit: 25 };
        _nteRawHistoryCache = [];
        await refreshNteData();
      }

      if (_activeView === 'dashboard') {
        await loadDashboardFullView(true);
      }
      updateTopBarStats();
    } else {
      toast(res.detail || res.error || 'Failed to rollback snapshot', 'error');
    }
  } catch (err) {
    toast(`Error during rollback: ${err.message}`, 'error');
  }
}
window.confirmRollbackSnapshot = confirmRollbackSnapshot;

async function createManualD1Snapshot() {
  try {
    toast('Creating Cloudflare D1 snapshot…', 'info', 2000);
    const res = await API.post('/api/d1/snapshots/create', { game: 'all', reason: 'manual_snapshot' });
    if (res && res.success) {
      toast(`✓ Snapshot created (${res.snapshot?.pull_count || 0} pulls saved to Cloudflare D1)!`, 'success');
      loadD1HistorySnapshots(_d1ActiveFilter);
    } else {
      toast(res.error || 'Failed to create snapshot', 'error');
    }
  } catch (err) {
    toast(`Error creating snapshot: ${err.message}`, 'error');
  }
}
window.createManualD1Snapshot = createManualD1Snapshot;

async function deleteD1Snapshot(snapshotId) {
  if (!confirm(`Delete snapshot ${snapshotId}?`)) return;
  try {
    await fetch(`/api/d1/snapshots/${snapshotId}`, { method: 'DELETE' });
    toast('Snapshot deleted.', 'info');
    loadD1HistorySnapshots(_d1ActiveFilter);
  } catch (err) {
    toast(`Error deleting snapshot: ${err.message}`, 'error');
  }
}
window.deleteD1Snapshot = deleteD1Snapshot;

function downloadD1SqlScript() {
  const a = document.createElement('a');
  a.href = '/api/d1/export_sql';
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  setTimeout(() => a.remove(), 1000);
}

// ─── Global Drag & Drop Guards ────────────────────────────────────
function setupGlobalDragDropGuards() {
  window.addEventListener('dragover', (e) => {
    e.preventDefault();
  }, false);
  window.addEventListener('drop', (e) => {
    e.preventDefault();
  }, false);
}

// ─── Sidebar & Mobile Drawer Management ───────────────────────────
function openMobileDrawer() {
  const sidebar = document.getElementById('sidebar');
  const backdrop = document.getElementById('sidebar-backdrop');
  const menuBtn = document.getElementById('mobile-menu-btn');
  if (!sidebar) return;

  sidebar.classList.remove('collapsed');
  sidebar.classList.add('mobile-open');
  if (backdrop) backdrop.classList.add('open');
  document.body.classList.add('drawer-open');
  if (menuBtn) menuBtn.setAttribute('aria-expanded', 'true');

  const focusTarget = document.getElementById('sidebar-toggle-btn') || sidebar.querySelector('.nav-item.active') || sidebar.querySelector('.nav-item');
  if (focusTarget && typeof focusTarget.focus === 'function') {
    focusTarget.focus({ preventScroll: true });
  }
}
window.openMobileDrawer = openMobileDrawer;

function closeMobileDrawer(restoreFocus = false) {
  const sidebar = document.getElementById('sidebar');
  const backdrop = document.getElementById('sidebar-backdrop');
  const menuBtn = document.getElementById('mobile-menu-btn');

  if (sidebar) sidebar.classList.remove('mobile-open');
  if (backdrop) backdrop.classList.remove('open');
  document.body.classList.remove('drawer-open');
  if (menuBtn) menuBtn.setAttribute('aria-expanded', 'false');

  if (restoreFocus && menuBtn && typeof menuBtn.focus === 'function') {
    menuBtn.focus({ preventScroll: true });
  }
}
window.closeMobileDrawer = closeMobileDrawer;

function toggleMobileDrawer() {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;
  if (sidebar.classList.contains('mobile-open')) {
    closeMobileDrawer(true);
  } else {
    openMobileDrawer();
  }
}
window.toggleMobileDrawer = toggleMobileDrawer;

function handleSidebarToggleClick() {
  if (window.innerWidth <= 640) {
    closeMobileDrawer(true);
  } else {
    toggleSidebarCollapse();
  }
}
window.handleSidebarToggleClick = handleSidebarToggleClick;

function toggleSidebarGroup(groupId) {
  const btn = document.getElementById(`nav-group-${groupId}-btn`);
  const list = document.getElementById(`nav-group-${groupId}-list`);
  if (!btn && !list) return;

  const isCurrentlyCollapsed = list
    ? list.classList.contains('is-collapsed')
    : btn.getAttribute('aria-expanded') === 'false';
  const nextCollapsed = !isCurrentlyCollapsed;

  if (btn) btn.setAttribute('aria-expanded', nextCollapsed ? 'false' : 'true');
  if (list) list.classList.toggle('is-collapsed', nextCollapsed);

  try {
    localStorage.setItem(`aether_sidebar_group_${groupId}`, nextCollapsed ? '1' : '0');
  } catch {}
}
window.toggleSidebarGroup = toggleSidebarGroup;

function restoreSidebarGroupStates() {
  document.querySelectorAll('[id^="nav-group-"][id$="-btn"]').forEach((btn) => {
    const match = btn.id.match(/^nav-group-(.+)-btn$/);
    if (!match) return;
    const groupId = match[1];
    const list = document.getElementById(`nav-group-${groupId}-list`);
    let isCollapsed = false;
    try {
      isCollapsed = localStorage.getItem(`aether_sidebar_group_${groupId}`) === '1';
    } catch {}
    btn.setAttribute('aria-expanded', isCollapsed ? 'false' : 'true');
    if (list) list.classList.toggle('is-collapsed', isCollapsed);
  });
}

function toggleSidebarCollapse() {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;
  const isCollapsed = sidebar.classList.toggle('collapsed');
  try {
    localStorage.setItem('aether_sidebar_collapsed', isCollapsed ? '1' : '0');
  } catch {}
  window.dispatchEvent(new Event('resize'));
}
window.toggleSidebarCollapse = toggleSidebarCollapse;

function initSidebarState() {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;
  restoreSidebarGroupStates();
  closeMobileDrawer(false);
  if (window.innerWidth <= 640) {
    sidebar.classList.remove('collapsed');
    return;
  }
  let stored = null;
  try {
    stored = localStorage.getItem('aether_sidebar_collapsed');
  } catch {}
  // For Zen Browser view area or screens <= 1400px, default to collapsed icon rail mode to give max content area
  if (stored === '1' || (stored === null && window.innerWidth <= 1400)) {
    sidebar.classList.add('collapsed');
  } else if (stored === '0') {
    sidebar.classList.remove('collapsed');
  }
}

// ─── Palette Models & /theme-factory Switcher ────────────────────
const PALETTES = [
  // Reference Light (3)
  { id: 'porcelain_cobalt', group: 'light', name: 'Porcelain & Cobalt', tag: 'Crisp White', sw: ['#F4F6F9','#FFFFFF','#18212C','#2E5A88','#9A6B22'] },
  { id: 'slate_mist', group: 'light', name: 'Architectural Slate', tag: 'Cool Mist', sw: ['#EBEEF2','#F7F8FA','#1E242B','#3E6B89','#9E7434'] },
  { id: 'studio_chalk', group: 'light', name: 'Studio Chalk & Pine', tag: 'Matte White', sw: ['#F4F4F1','#FFFFFF','#1B1C1E','#3A6655','#A06E26'] },
  // Reference Mid-Tone (3)
  { id: 'overcast_slate', group: 'mid', name: 'Overcast Slate & Sky', tag: 'Mid Dim', sw: ['#2B3038','#333942','#ECEEF2','#8AB2C9','#DEC07E'] },
  { id: 'warm_concrete', group: 'mid', name: 'Concrete & Olive', tag: 'Mid Stone', sw: ['#383A36','#42443F','#F0EFEA','#A7BC8E','#E0BA74'] },
  { id: 'coastal_fog', group: 'mid', name: 'Coastal Fog & Denim', tag: 'Mid Fog', sw: ['#C8D0D8','#D9E0E7','#17202A','#2F5D80','#8F6323'] },
  // Reference Dark (4)
  { id: 'graphite', group: 'dark', name: 'Graphite & Ash', tag: 'Matte Dark', sw: ['#16181C','#1C1F24','#E2E4E9','#7BA696','#D1A96B'] },
  { id: 'umber', group: 'dark', name: 'Smoked Umber & Linen', tag: 'Warm Dark', sw: ['#171615','#1E1D1B','#EAE5DD','#8FB09C','#D6A969'] },
  { id: 'fjord_dark', group: 'dark', name: 'Midnight Moss & Pewter', tag: 'Cool Dark', sw: ['#12181B','#182024','#DFE6E9','#6DA7B2','#CDAE72'] },
  { id: 'basalt_plum', group: 'dark', name: 'Basalt & Mauve', tag: 'Dusk Dark', sw: ['#18151B','#201C24','#E6E1EB','#A98FC4','#D6AA6E'] },
  // /theme-factory Curated Presets (6)
  { id: 'ocean_depths', group: 'tf', name: 'Ocean Depths', tag: 'Theme Factory', sw: ['#1A2332','#212C3E','#F1FAEE','#2D8B8B','#A8DADC'] },
  { id: 'forest_canopy', group: 'tf', name: 'Forest Canopy', tag: 'Theme Factory', sw: ['#FAF9F6','#FFFFFF','#243522','#2D4A2B','#7D8471'] },
  { id: 'modern_minimalist', group: 'tf', name: 'Modern Minimalist', tag: 'Theme Factory', sw: ['#F2F4F6','#FFFFFF','#263138','#36454F','#708090'] },
  { id: 'arctic_frost', group: 'tf', name: 'Arctic Frost', tag: 'Theme Factory', sw: ['#EDF3FA','#FAFAFA','#1C2B3D','#4A6FA5','#C0C0C0'] },
  { id: 'midnight_galaxy', group: 'tf', name: 'Midnight Galaxy', tag: 'Theme Factory', sw: ['#221933','#2B1E3E','#E6E6FA','#A490C2','#4A4E8F'] },
  { id: 'golden_hour', group: 'tf', name: 'Golden Hour', tag: 'Theme Factory', sw: ['#F6EFE5','#FFFBF5','#3B322C','#B87400','#C1666B'] },
];

let _activePaletteGroup = 'all';

function initPalette() {
  let saved = 'porcelain_cobalt';
  try {
    const s = localStorage.getItem('aether_palette');
    if (s && PALETTES.some(p => p.id === s)) saved = s;
  } catch (e) {}
  setPalette(saved, false);
}

function setPalette(id, closeAfter = false) {
  const found = PALETTES.find(p => p.id === id) || PALETTES[0];
  document.documentElement.setAttribute('data-palette', found.id);
  try { localStorage.setItem('aether_palette', found.id); } catch (e) {}
  const metaTheme = document.getElementById('meta-theme-color');
  if (metaTheme) {
    const cardColor = getComputedStyle(document.documentElement).getPropertyValue('--card').trim();
    if (cardColor) metaTheme.setAttribute('content', cardColor);
  }
  const lbl = document.getElementById('top-palette-label');
  if (lbl) lbl.textContent = found.name;
  renderPaletteMenu();
  if (closeAfter) {
    const pop = document.getElementById('palette-popover');
    const btn = document.getElementById('top-palette-btn');
    if (pop) pop.classList.remove('open');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }
}
window.setPalette = setPalette;

function filterPaletteGroup(grp) {
  _activePaletteGroup = grp;
  renderPaletteMenu();
}
window.filterPaletteGroup = filterPaletteGroup;

function togglePaletteMenu() {
  const pop = document.getElementById('palette-popover');
  const btn = document.getElementById('top-palette-btn');
  if (!pop) return;
  const open = pop.classList.toggle('open');
  if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  if (open) renderPaletteMenu();
}
window.togglePaletteMenu = togglePaletteMenu;

function renderPaletteMenu() {
  const tabsEl = document.getElementById('palette-group-tabs');
  const gridEl = document.getElementById('palette-grid');
  if (!tabsEl || !gridEl) return;

  const activeId = document.documentElement.getAttribute('data-palette') || 'porcelain_cobalt';
  const groups = [
    ['all', `All (${PALETTES.length})`],
    ['light', 'Light (3)'],
    ['mid', 'Mid (3)'],
    ['dark', 'Dark (4)'],
    ['tf', 'Theme Factory (6)'],
  ];

  tabsEl.innerHTML = groups.map(([k, label]) => `
    <button type="button" class="palette-group-btn ${_activePaletteGroup === k ? 'active' : ''}" onclick="filterPaletteGroup('${k}')">${label}</button>
  `).join('');

  const list = _activePaletteGroup === 'all' ? PALETTES : PALETTES.filter(p => p.group === _activePaletteGroup);
  gridEl.innerHTML = list.map(p => `
    <button type="button" class="palette-card ${p.id === activeId ? 'active' : ''}" onclick="setPalette('${p.id}', false)">
      <div class="palette-card-top">
        <span class="palette-card-name">${escHtml(p.name)}</span>
        <span class="palette-card-tag">${escHtml(p.tag)}</span>
      </div>
      <div class="palette-swatches">
        ${p.sw.map(hex => `<span class="palette-swatch" style="background:${hex}" title="${hex}"></span>`).join('')}
      </div>
    </button>
  `).join('');
}

function setupDrawerAndPaletteDismiss() {
  const closers = [
    ['export-modal', () => typeof closeExportModal === 'function' && closeExportModal()],
    ['import-modal', () => typeof closeImportModal === 'function' && closeImportModal()],
    ['game-running-modal', () => typeof closeGameRunningModal === 'function' && closeGameRunningModal()],
    ['screenshot-modal', () => typeof closeScreenshotModal === 'function' && closeScreenshotModal()],
    ['ai-settings-modal', () => typeof closeAiSettingsModal === 'function' && closeAiSettingsModal()],
    ['d1-history-modal', () => typeof closeD1HistoryModal === 'function' && closeD1HistoryModal()],
    ['sp-live-capture-modal', () => typeof closeSpLiveCaptureModal === 'function' && closeSpLiveCaptureModal()],
  ];

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    const pop = document.getElementById('palette-popover');
    if (pop && pop.classList.contains('open')) {
      pop.classList.remove('open');
      const btn = document.getElementById('top-palette-btn');
      if (btn) btn.setAttribute('aria-expanded', 'false');
      return;
    }
    const sidebar = document.getElementById('sidebar');
    if (sidebar && sidebar.classList.contains('mobile-open')) {
      closeMobileDrawer(true);
      return;
    }
    for (let i = closers.length - 1; i >= 0; i--) {
      const [id, fn] = closers[i];
      const modal = document.getElementById(id);
      if (modal && getComputedStyle(modal).display !== 'none') {
        fn();
        break;
      }
    }
  });

  const backdrop = document.getElementById('sidebar-backdrop');
  if (backdrop) {
    backdrop.addEventListener('click', () => closeMobileDrawer(false));
  }

  window.addEventListener('resize', () => {
    const sidebar = document.getElementById('sidebar');
    if (window.innerWidth > 640) {
      if ((sidebar && sidebar.classList.contains('mobile-open')) || document.body.classList.contains('drawer-open')) {
        closeMobileDrawer(false);
      }
    } else if (sidebar && sidebar.classList.contains('collapsed')) {
      sidebar.classList.remove('collapsed');
    }
  });

  document.addEventListener('click', (e) => {
    const pop = document.getElementById('palette-popover');
    const btn = document.getElementById('top-palette-btn');
    if (pop && pop.classList.contains('open') && !pop.contains(e.target) && btn && !btn.contains(e.target)) {
      pop.classList.remove('open');
      btn.setAttribute('aria-expanded', 'false');
    }
  });

  closers.forEach(([id, fn]) => {
    const modal = document.getElementById(id);
    if (!modal || id === 'game-running-modal') return;
    modal.addEventListener('click', (e) => {
      if (e.target === modal) fn();
    });
  });
}

// ─── Dynamic Mobile Viewport Bottom Inset ─────────────────────────
function initMobileViewportInset() {
  const vv = window.visualViewport;
  if (!vv) return;

  let rafId = 0;
  const updateInset = () => {
    rafId = 0;
    if (window.innerWidth > 640) {
      document.documentElement.style.setProperty('--browser-bottom-inset', '0px');
      return;
    }
    if (vv.scale && vv.scale > 1.05) return;
    const rawInset = window.innerHeight - vv.height - vv.offsetTop;
    const bottomInset = Number.isFinite(rawInset)
      ? Math.min(600, Math.max(0, Math.round(rawInset)))
      : 0;
    document.documentElement.style.setProperty('--browser-bottom-inset', `${bottomInset}px`);
  };

  const scheduleUpdate = () => {
    if (rafId) return;
    rafId = window.requestAnimationFrame(updateInset);
  };

  updateInset();
  vv.addEventListener('resize', scheduleUpdate, { passive: true });
  vv.addEventListener('scroll', scheduleUpdate, { passive: true });
  window.addEventListener('resize', scheduleUpdate, { passive: true });
}

// ─── Initialization ───────────────────────────────────────────────
async function initApp() {
  initPalette();
  initSidebarState();
  initMobileViewportInset();
  setupDrawerAndPaletteDismiss();
  await initRuntimeCapabilities();
  pingHealth();
  updateTopBarStats();
  setupDropZone();
  setupScreenshotDropZone();
  setupGlobalDragDropGuards();

  const hashView = (window.location.hash || '').replace('#', '').trim().toLowerCase();
  const validViews = ['dashboard', 'wuwa', 'endfield', 'nte', 'silver_palace'];
  if (validViews.includes(hashView)) {
    navigateTo(hashView);
  } else {
    // Default page to open as Command Center Dashboard
    navigateTo('dashboard');
  }
}

let _appInitialized = false;
document.addEventListener('DOMContentLoaded', () => {
  if (_appInitialized) return;
  _appInitialized = true;
  initApp();
  setInterval(pingHealth, 30_000);
});

if (document.readyState === 'complete' || document.readyState === 'interactive') {
  if (!_appInitialized) {
    _appInitialized = true;
    initApp();
    setInterval(pingHealth, 30_000);
  }
}

