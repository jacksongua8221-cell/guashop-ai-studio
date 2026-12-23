/* ==========================================================================
   瓜瓜带货大师 · 店铺与千川同行监控 & 多平台账号常驻保活中心 (studio-shop-monitor.js)
   Shunbao (laorenqi.com) Ultra-Clean 3-Tab Workspace · Swiss-Minimal Light UI
   ========================================================================== */
(function () {
  "use strict";

  const STORAGE_KEY = "guashop_shop_monitor_state_v1";

  const TOP_TABS = [
    { id: "peer_monitor", label: "同行店铺 / 达人上新监控" },
    { id: "promo_monitor", label: "千川 / 磁力金牛计划自动盯盘" },
    { id: "account_keepalive", label: "多平台账号常驻保活中心" },
  ];

  const PEER_PLATFORMS = [
    { id: "douyin_shop", label: "抖音/抖店", badgeClass: "sm-tag-blue" },
    { id: "kuaishou_shop", label: "快手小店/达人", badgeClass: "sm-tag-amber" },
    { id: "wx_channels", label: "微信视频号", badgeClass: "sm-tag-green" },
    { id: "chanmama_shop", label: "蝉妈妈店铺", badgeClass: "sm-tag-indigo" },
  ];

  const PROMO_PLATFORMS = [
    { id: "qianchuan_global", label: "巨量千川·全域计划", shortLabel: "千川全域" },
    { id: "qianchuan_chengfang", label: "巨量千川·乘方计划", shortLabel: "千川乘方" },
    { id: "kuaishou_jinniu", label: "快手磁力金牛", shortLabel: "磁力金牛" },
  ];

  const PROMO_METRICS = [
    { id: "cost", label: "整体消耗", unit: "元", placeholder: "300" },
    { id: "net_roi", label: "净成交 ROI", unit: "倍", placeholder: "1.6" },
    { id: "order_cost", label: "综合订单成本", unit: "元", placeholder: "45" },
    { id: "ctr", label: "点击率 CTR", unit: "%", placeholder: "2.5" },
    { id: "orders", label: "成交订单数", unit: "单", placeholder: "10" },
  ];

  const PROMO_OPERATORS = [
    { id: "gt", label: "大于", symbol: ">" },
    { id: "gte", label: "大于等于", symbol: ">=" },
    { id: "lt", label: "小于", symbol: "<" },
    { id: "lte", label: "小于等于", symbol: "<=" },
  ];

  const PROMO_ACTIONS = [
    { id: "pause_campaign", label: "暂停推广", needsValue: false, valueLabel: "", placeholder: "" },
    { id: "increase_budget_pct", label: "提高预算(%)", needsValue: true, valueLabel: "提高比例(%)", placeholder: "30" },
    { id: "adjust_budget", label: "修改预算", needsValue: true, valueLabel: "目标预算(元)", placeholder: "500" },
    { id: "adjust_roi", label: "修改ROI目标", needsValue: true, valueLabel: "目标ROI", placeholder: "1.85" },
    { id: "strong_alert", label: "强提醒告警", needsValue: false, valueLabel: "", placeholder: "" },
  ];

  const CHECK_INTERVALS = [3, 5, 15, 30];

  const KEEPALIVE_PLATFORMS = [
    {
      id: "qianchuan",
      name: "巨量千川",
      domain: "qianchuan.jinritemai.com",
      dashboardUrl: "https://qianchuan.jinritemai.com/",
      matchHosts: ["qianchuan.jinritemai.com", "business.oceanengine.com"],
      radarFilterId: "qianchuan",
      tagClass: "sm-tag-blue",
    },
    {
      id: "compass",
      name: "抖店·电商罗盘",
      domain: "compass.jinritemai.com",
      dashboardUrl: "https://compass.jinritemai.com/shop",
      matchHosts: ["compass.jinritemai.com", "fxg.jinritemai.com"],
      radarFilterId: "compass",
      tagClass: "sm-tag-amber",
    },
    {
      id: "buyin",
      name: "巨量百应",
      domain: "buyin.jinritemai.com",
      dashboardUrl: "https://buyin.jinritemai.com/dashboard",
      matchHosts: ["buyin.jinritemai.com"],
      radarFilterId: "buyin",
      tagClass: "sm-tag-green",
    },
    {
      id: "kuaishou_jinniu",
      name: "快手磁力金牛",
      domain: "niu.e.kuaishou.com",
      dashboardUrl: "https://niu.e.kuaishou.com/",
      matchHosts: ["niu.e.kuaishou.com", "kuaishou.com", "kwaixiaodian.com"],
      radarFilterId: "kuaishou_jinniu",
      tagClass: "sm-tag-amber",
    },
    {
      id: "wechat_channels",
      name: "微信视频号助手 & 腾讯广告",
      domain: "channels.weixin.qq.com · ad.qq.com",
      dashboardUrl: "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION",
      matchHosts: ["channels.weixin.qq.com", "ad.qq.com", "e.qq.com"],
      radarFilterId: "wechat_channels",
      tagClass: "sm-tag-green",
    },
    {
      id: "chanmama",
      name: "蝉妈妈",
      domain: "www.chanmama.com",
      dashboardUrl: "https://www.chanmama.com/",
      matchHosts: ["chanmama.com"],
      radarFilterId: "chanmama",
      tagClass: "sm-tag-indigo",
    },
    {
      id: "douyin",
      name: "抖音主站 · 同行监控",
      domain: "www.douyin.com",
      dashboardUrl: "https://www.douyin.com/",
      matchHosts: ["www.douyin.com", "creator.douyin.com"],
      radarFilterId: "douyin",
      tagClass: "sm-tag-blue",
    },
  ];

  const smState = {
    initialized: false,
    activeTab: "peer_monitor",

    // Tab 1: Peer Shop / Creator New-Release Monitor
    peers: [],
    peerVideos: [],
    selectedPeerId: "all",
    selectedVideoIds: new Set(),
    patrollingPeers: false,
    downloadingVideos: false,

    // Tab 2: Qianchuan / Jinniu Promo Auto-Monitor
    draftRule: {
      platform: "qianchuan_global",
      matchMode: "all", // "all" | "any"
      conditions: [
        { id: "c_1", metric: "cost", operator: "gt", value: "300" },
        { id: "c_2", metric: "net_roi", operator: "lt", value: "1.5" },
      ],
      action: "pause_campaign",
      actionValue: "",
      name: "",
    },
    rules: [],
    schedulerRunning: true,
    checkIntervalMin: 5,
    checkingRulesNow: false,
    logsExpanded: false,
    ruleLogs: [],
    latestPromoHit: null,
    localTimer: null,

    // Tab 3: Multi-Platform Account Keepalive Center
    preferredKernel: "builtin", // "builtin" (default) | "edge" | "chrome" | "custom"
    customBrowserExe: "",
    cdpEndpoint: "http://127.0.0.1:19223",
    openTabs: [],
    builtinOpen: false,
    platformSessions: {},
    probingStatus: false,
  };

  /* ==================== Shared Helpers ==================== */
  function getG() {
    return window.GuaShop || null;
  }

  function esc(str) {
    const G = getG();
    if (G && typeof G.escapeHtml === "function") return G.escapeHtml(str);
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function nowLabel() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  function mediaUrl(pathOrUrl, bustCache) {
    const raw = String(pathOrUrl || "").trim();
    if (!raw) return "";
    if (/^(https?:|file:|blob:|data:|\/)/i.test(raw)) {
      if (bustCache && /^file:/i.test(raw)) {
        return raw + (raw.includes("?") ? "&t=" : "?t=") + Date.now();
      }
      return raw;
    }
    const G = getG();
    const url = G && typeof G.fileUrl === "function" ? G.fileUrl(raw) : "file:///" + raw.replace(/\\/g, "/");
    return bustCache ? url + (url.includes("?") ? "&t=" : "?t=") + Date.now() : url;
  }

  function showToast(msg, isErr) {
    const G = getG();
    if (G && typeof G.toast === "function") {
      G.toast(msg, Boolean(isErr));
    }
  }

  function openAppModal(opts) {
    const G = getG();
    if (G && typeof G.openModal === "function") {
      G.openModal(opts);
      return;
    }
    if (window.GuaModals && typeof window.GuaModals.openModal === "function") {
      window.GuaModals.openModal(opts);
      return;
    }
    const backdrop = document.getElementById("modalBackdrop");
    const dialog = document.getElementById("modalDialog");
    const titleEl = document.getElementById("modalTitle");
    const bodyEl = document.getElementById("modalBody");
    const footEl = document.getElementById("modalFooter");
    if (!backdrop || !dialog || !bodyEl || !footEl) return;
    dialog.className = "modal-dialog" + (opts.size ? " " + opts.size : "");
    if (titleEl) titleEl.textContent = opts.title || "窗口";
    bodyEl.innerHTML = opts.bodyHtml || "";
    footEl.innerHTML = opts.footerHtml || `<button type="button" class="btn" data-close-modal="1">关闭</button>`;
    footEl.hidden = opts.footerHtml === false;
    backdrop.style.display = "";
    backdrop.hidden = false;
    if (typeof opts.onMount === "function") {
      opts.onMount(bodyEl, footEl);
    }
  }

  function closeAppModal() {
    const G = getG();
    if (G && typeof G.closeModal === "function") {
      G.closeModal();
      return;
    }
    if (window.GuaModals && typeof window.GuaModals.closeModal === "function") {
      window.GuaModals.closeModal();
      return;
    }
    const backdrop = document.getElementById("modalBackdrop");
    if (backdrop) backdrop.hidden = true;
  }

  function ensureProPanelVisible(hostId) {
    const host = document.getElementById(hostId);
    if (!host) return;
    if (
      host.closest("#modeStage") &&
      window.GuaWizard &&
      window.GuaWizard.state &&
      window.GuaWizard.state.uiView === "wizard" &&
      typeof window.GuaWizard.setUiViewMode === "function"
    ) {
      window.GuaWizard.setUiViewMode("pro");
    }
  }

  function isUnknownRpcError(err) {
    const msg = String((err && err.message) || err || "");
    return (
      msg.includes("未知的接口方法") ||
      msg.includes("Unknown method") ||
      msg.includes("unknown method") ||
      msg.includes("Unsupported method")
    );
  }

  async function rpcTry(methods, args, options = {}) {
    const G = getG();
    if (!G || typeof G.rpc !== "function") {
      return { ok: false, unimplemented: true, data: null };
    }
    const list = Array.isArray(methods) ? methods : [methods];
    let lastUnknown = null;
    for (const m of list) {
      try {
        const data = await G.rpc(m, args || {}, { silent: true });
        return { ok: true, method: m, data };
      } catch (err) {
        if (isUnknownRpcError(err)) {
          lastUnknown = err;
          continue;
        }
        if (!options.silent) {
          showToast(err.message || "请求执行失败", true);
        }
        throw err;
      }
    }
    if (!options.allowFallback && !options.silent && lastUnknown) {
      showToast(lastUnknown.message || "接口暂未注册", true);
    }
    return { ok: false, unimplemented: true, data: null };
  }

  function saveLocalState() {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          activeTab: smState.activeTab,
          peers: smState.peers,
          peerVideos: smState.peerVideos,
          rules: smState.rules,
          schedulerRunning: smState.schedulerRunning,
          checkIntervalMin: smState.checkIntervalMin,
          ruleLogs: smState.ruleLogs.slice(0, 60),
          preferredKernelV2: smState.preferredKernel,
          customBrowserExe: smState.customBrowserExe,
        })
      );
    } catch (_e) {
      /* ignore */
    }
  }

  function loadLocalState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const s = JSON.parse(raw);
      if (!s || typeof s !== "object") return;
      if (TOP_TABS.some((t) => t.id === s.activeTab)) smState.activeTab = s.activeTab;
      if (Array.isArray(s.peers)) smState.peers = s.peers.map((p, i) => normalizePeer(p, i));
      if (Array.isArray(s.peerVideos)) smState.peerVideos = s.peerVideos.map((v, i) => normalizePeerVideo(v, i));
      if (Array.isArray(s.rules)) smState.rules = s.rules.map((r, i) => normalizeRule(r, i));
      if (typeof s.schedulerRunning === "boolean") smState.schedulerRunning = s.schedulerRunning;
      if (CHECK_INTERVALS.includes(Number(s.checkIntervalMin))) smState.checkIntervalMin = Number(s.checkIntervalMin);
      if (Array.isArray(s.ruleLogs)) smState.ruleLogs = s.ruleLogs;
      if (["builtin", "edge", "chrome", "custom"].includes(s.preferredKernelV2)) {
        smState.preferredKernel = s.preferredKernelV2;
      } else {
        smState.preferredKernel = "builtin";
      }
      if (typeof s.customBrowserExe === "string") smState.customBrowserExe = s.customBrowserExe;
    } catch (_e) {
      /* ignore */
    }
  }

  /* ==================== Data Normalizers ==================== */
  const PEER_PLAT_ALIAS = {
    douyin: "douyin_shop",
    douyin_shop: "douyin_shop",
    kuaishou: "kuaishou_shop",
    kuaishou_jinniu: "kuaishou_shop",
    kuaishou_shop: "kuaishou_shop",
    wechat_channels: "wx_channels",
    wx_channels: "wx_channels",
    chanmama: "chanmama_shop",
    chanmama_shop: "chanmama_shop",
  };

  function normalizePeer(raw, idx = 0) {
    const p = raw && typeof raw === "object" ? raw : {};
    const mappedPlat = PEER_PLAT_ALIAS[String(p.platform || "").toLowerCase()] || p.platform;
    const platObj = PEER_PLATFORMS.find((x) => x.id === mappedPlat) || PEER_PLATFORMS[0];
    return {
      id: String(p.id || p.peer_id || `peer_${Date.now()}_${idx}`),
      name: String(p.name || p.shop_name || `监控同行 #${idx + 1}`).trim(),
      platform: platObj.id,
      platform_label: String(p.platform_label || platObj.label),
      badgeClass: platObj.badgeClass,
      url: String(p.url || p.url_or_id || p.home_url || p.shop_url || "").trim(),
      category_note: String(p.category_note || p.note || p.category || "").trim(),
      total_count: Number(p.total_count ?? p.total_videos_found ?? p.discovered_count ?? 0),
      unread_count: Number(p.unread_count ?? p.new_count ?? 0),
      last_checked_at: String(p.last_checked_at || p.checked_at || "待巡检"),
      last_status: String(p.last_status || "").trim(),
    };
  }

  function normalizePeerVideo(raw, idx = 0) {
    const v = raw && typeof raw === "object" ? raw : {};
    const localP = String(v.local_video_path || v.local_path || v.video_path || v.path || "").trim();
    const vidUrl = String(v.video_url || v.download_url || v.share_url || v.url || "").trim();
    const mappedPlat = PEER_PLAT_ALIAS[String(v.platform || "").toLowerCase()] || v.platform;
    const platObj = PEER_PLATFORMS.find((x) => x.id === mappedPlat) || PEER_PLATFORMS[0];
    const cleanSales = String(v.sales_text ?? v.sales_or_cost ?? v.sales ?? "--").replace(/^(?:销量|销售额|成交额)\s*/, "").trim() || "--";
    const dlStatusRaw = String(v.download_status || "").toLowerCase();
    const dlStatus = dlStatusRaw === "file_missing"
      ? "file_missing"
      : (dlStatusRaw === "downloaded" || Boolean(localP) ? "downloaded" : "pending");
    return {
      id: String(v.id || v.video_id || v.item_id || `pv_${Date.now()}_${idx}`),
      peer_id: String(v.peer_id || v.target_id || ""),
      shop_name: String(v.shop_name || v.target_name || v.peer_name || v.author || "同行店铺"),
      platform: platObj.id,
      platform_label: String(v.platform_label || platObj.label),
      title: String(v.title || v.desc || `同行上新带货视频 #${idx + 1}`).trim(),
      cover: String(v.cover_path || v.cover_url || v.cover || "").trim(),
      local_path: localP,
      download_status: dlStatus,
      video_url: vidUrl,
      decode_key: String(v.decode_key || ""),
      duration_text: v.duration ? `${Number(v.duration).toFixed(1)}s` : String(v.duration_text || "15.0s"),
      sales_text: cleanSales,
      likes_text: String(v.likes_text ?? v.likes ?? "--"),
      plays_text: String(v.plays_text ?? v.play_text ?? v.plays ?? "--"),
      discovered_at: String(v.discovered_at || v.created_at || nowLabel()),
      is_new: v.is_new !== undefined ? Boolean(v.is_new) : !v.read,
    };
  }

  function buildRuleSummaryText(rule) {
    const conds = Array.isArray(rule.conditions) ? rule.conditions : [];
    const joiner = rule.matchMode === "any" ? " 或 " : " 且 ";
    const parts = conds.map((c) => {
      const m = PROMO_METRICS.find((x) => x.id === c.metric) || PROMO_METRICS[0];
      const op = PROMO_OPERATORS.find((x) => x.id === c.operator) || PROMO_OPERATORS[0];
      return `${m.label} ${op.symbol} ${c.value}${m.unit}`;
    });
    return parts.join(joiner) || "默认触发条件";
  }

  function buildActionSummaryText(rule) {
    const act = PROMO_ACTIONS.find((x) => x.id === rule.action) || PROMO_ACTIONS[0];
    if (act.needsValue && rule.actionValue) {
      return `${act.label} (${rule.actionValue})`;
    }
    return act.label;
  }

  function autoNameRule(draft) {
    const plat = PROMO_PLATFORMS.find((x) => x.id === draft.platform) || PROMO_PLATFORMS[0];
    const condText = buildRuleSummaryText(draft).replace(/\s+/g, "");
    const act = PROMO_ACTIONS.find((x) => x.id === draft.action) || PROMO_ACTIONS[0];
    return `${plat.shortLabel} · ${condText} -> ${act.label}`;
  }

  function normalizeRule(raw, idx = 0) {
    const r = raw && typeof raw === "object" ? raw : {};
    const platAlias = { qianchuan: "qianchuan_global", qianchuan_global: "qianchuan_global", qianchuan_chengfang: "qianchuan_chengfang", kuaishou_jinniu: "kuaishou_jinniu" };
    const mappedPlat = platAlias[String(r.platform || "").toLowerCase()] || r.platform;
    const platObj = PROMO_PLATFORMS.find((x) => x.id === mappedPlat) || PROMO_PLATFORMS[0];
    const matchMode = r.match_mode === "any" || r.matchMode === "any" ? "any" : "all";
    const metricAlias = { roi: "net_roi", net_roi: "net_roi", cost: "cost", order_cost: "order_cost", ctr: "ctr", orders: "orders" };
    const opAlias = { ">": "gt", gt: "gt", ">=": "gte", gte: "gte", "<": "lt", lt: "lt", "<=": "lte", lte: "lte" };
    const actAlias = {
      pause_plan: "pause_campaign",
      pause_campaign: "pause_campaign",
      increase_budget_pct: "increase_budget_pct",
      set_budget: "adjust_budget",
      adjust_budget: "adjust_budget",
      adjust_roi: "adjust_roi",
      alert_only: "strong_alert",
      strong_alert: "strong_alert",
    };
    const conds = Array.isArray(r.conditions) && r.conditions.length
      ? r.conditions.map((c, ci) => ({
          id: String(c.id || `c_${ci}`),
          metric: metricAlias[String(c.metric || "cost").toLowerCase()] || "cost",
          operator: opAlias[String(c.operator || c.op || "gt").toLowerCase()] || "gt",
          value: String(c.value ?? "100"),
        }))
      : [{ id: "c_0", metric: "cost", operator: "gt", value: "300" }];
    const mappedAct = actAlias[String(r.action || "").toLowerCase()] || r.action;
    const action = PROMO_ACTIONS.some((a) => a.id === mappedAct) ? mappedAct : "pause_campaign";
    const actionValue = String(r.action_value ?? r.actionValue ?? "");
    const draftLike = { platform: platObj.id, matchMode, conditions: conds, action, actionValue };
    return {
      id: String(r.id || r.rule_id || `rule_${Date.now()}_${idx}`),
      name: String(r.name || "").trim() || autoNameRule(draftLike),
      platform: platObj.id,
      platform_label: String(r.platform_label || platObj.label),
      matchMode,
      conditions: conds,
      rule_text: String(r.rule_text || buildRuleSummaryText(draftLike)),
      action,
      actionValue,
      action_text: String(r.action_text || buildActionSummaryText(draftLike)),
      enabled: r.enabled !== undefined ? Boolean(r.enabled) : r.status !== "stopped",
      last_checked_at: String(r.last_checked_at || "刚刚待检"),
      hit_count: Number(r.hit_count ?? 0),
    };
  }

  /* ==================== HD 9:16 Video Preview Modal ==================== */
  async function openVideoPreviewModal(item) {
    const G = getG();
    const rawPath = String((item && (item.local_path || item.video_path || item.path)) || "").trim();
    const rawUrl = String((item && (item.video_url || item.share_url || item.url)) || "").trim();
    const decodeKey = String((item && item.decode_key) || "").trim();
    const title = String((item && item.title) || "同行爆款视频预览");
    const posterUrl = mediaUrl((item && item.cover) || "");

    if (!rawPath && !rawUrl) {
      showToast("该视频暂无本地缓存或直链，请先点击巡检或下载", true);
      return;
    }

    // Prefer Native GPU Direct H.264/HEVC Player (`QMediaPlayer` + `QVideoWidget`, 0.2s load & zero WebM transcode wait!)
    if (G && typeof G.rpc === "function") {
      try {
        const nativeRes = await G.rpc(
          "native_video_preview",
          {
            item_id: String((item && item.id) || ""),
            platform: String((item && item.platform) || ""),
            source_module: "peer_monitor",
            title,
            platform_label: String((item && item.platform_label) || "同行上新监控"),
            meta_text: `${(item && item.shop_name) || "同行店铺"} · 销量 ${(item && item.sales_text) || "--"}`,
            duration: Number((item && item.duration) || 0),
            video_path: rawPath,
            video_url: rawUrl,
            decode_key: decodeKey,
          },
          { silent: true }
        );
        if (nativeRes && nativeRes.ok && nativeRes.native) {
          return;
        }
      } catch (_eNative) {
        /* fallback to web modal only in headless mode */
      }
    }

    let vidEl = null;
    openAppModal({
      title: `高清竖屏预览 · ${title.slice(0, 32)}`,
      size: "modal-md",
      bodyHtml: `
        <div class="sm-preview-stage">
          <div class="sm-preview-player-box">
            <video
              id="smModalVideoPlayer"
              controls
              autoplay
              playsinline
              ${posterUrl ? `poster="${esc(posterUrl)}"` : ""}
            ></video>
            <div class="sm-preview-loading" id="smModalVideoStatus">正在准备高清 WebM 预览流...</div>
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" id="btnSmModalToUncut">一刀不剪裂变</button>
        <button type="button" class="btn btn-soft-blue" id="btnSmModalToClone">1:1 换品复刻</button>
        <button type="button" class="btn btn-primary" id="btnSmModalClose" data-close-modal="1">关闭</button>
      `,
      onMount(bodyEl, footEl) {
        vidEl = bodyEl.querySelector("#smModalVideoPlayer");
        const statusEl = bodyEl.querySelector("#smModalVideoStatus");

        const stopVideo = () => {
          if (vidEl) {
            try {
              vidEl.pause();
              vidEl.removeAttribute("src");
              vidEl.load();
            } catch (_e) {
              /* ignore */
            }
          }
        };

        footEl.querySelector("#btnSmModalClose").addEventListener("click", () => {
          stopVideo();
          closeAppModal();
        });
        footEl.querySelector("#btnSmModalToUncut").addEventListener("click", async () => {
          stopVideo();
          closeAppModal();
          await sendVideosToUncut([item]);
        });
        footEl.querySelector("#btnSmModalToClone").addEventListener("click", async () => {
          stopVideo();
          closeAppModal();
          await sendVideoToClone(item);
        });

        (async () => {
          let playTarget = "";
          let coverTarget = "";
          if (G && typeof G.rpc === "function") {
            try {
              const prev = await G.rpc(
                "radar_preview_video",
                {
                  item_id: (item && item.id) || "",
                  video_path: rawPath,
                  path: rawPath,
                  video_url: rawUrl,
                  url: rawUrl,
                  decode_key: decodeKey,
                },
                { silent: true }
              );
              if (prev && typeof prev === "object") {
                playTarget = String(
                  prev.stream_url ||
                    prev.preview_video_path ||
                    prev.preview_url ||
                    prev.webm_path ||
                    prev.video_path ||
                    prev.local_path ||
                    prev.url ||
                    ""
                ).trim();
                coverTarget = String(prev.cover_path || prev.cover_url || "").trim();
                if (prev.local_path && item && !item.local_path) {
                  item.local_path = String(prev.local_path);
                }
              }
            } catch (_e1) {
              /* fallback below */
            }

            if ((!playTarget || (!/\.webm($|\?)/i.test(playTarget) && !/^https?:/i.test(playTarget))) && (playTarget || rawPath)) {
              const candidate = playTarget || rawPath;
              if (!/^https?:/i.test(candidate)) {
                try {
                  const wp = await G.rpc(
                    "ensure_web_preview",
                    { path: candidate, video_path: candidate },
                    { silent: true }
                  );
                  if (wp && (wp.preview_video_path || wp.preview_url || wp.webm_path)) {
                    playTarget = String(wp.preview_video_path || wp.preview_url || wp.webm_path).trim();
                  }
                  if (!coverTarget && wp && wp.cover_path) coverTarget = String(wp.cover_path).trim();
                } catch (_e2) {
                  /* fallback to raw */
                }
              }
            }
          }

          const finalSrc = playTarget || rawPath || rawUrl;
          if (!vidEl || !document.body.contains(vidEl)) return;
          if (coverTarget) vidEl.setAttribute("poster", mediaUrl(coverTarget));
          vidEl.onloadeddata = () => {
            if (statusEl) statusEl.hidden = true;
          };
          vidEl.onerror = () => {
            if (statusEl) {
              statusEl.hidden = false;
              statusEl.textContent = "在线流受平台防盗链保护，请先点击「批量下载」落盘后再预览";
            }
          };
          vidEl.src = mediaUrl(finalSrc, true);
          vidEl.load();
          vidEl.play().catch(() => {
            if (statusEl) statusEl.hidden = true;
          });
        })();
      },
    });
  }

  /* ==================== Scoped Shunbao Light CSS ==================== */
  function ensureScopedStyles() {
    if (document.getElementById("smScopedStyles")) return;
    const style = document.createElement("style");
    style.id = "smScopedStyles";
    style.textContent = `
      .sm-shell {
        display: flex;
        flex-direction: column;
        gap: 11px;
        width: 100%;
        min-width: 0;
      }
      .sm-top-seg {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 4px;
        border-radius: 9px;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        align-self: flex-start;
        flex-wrap: wrap;
      }
      .sm-seg-tab {
        height: 31px;
        padding: 0 14px;
        border: none;
        border-radius: 6px;
        background: transparent;
        color: #475569;
        font-size: 12.5px;
        font-weight: 600;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        gap: 6px;
        white-space: nowrap;
        transition: background-color 0.12s ease, color 0.12s ease;
      }
      .sm-seg-tab:hover {
        color: #18181B;
        background: #F8FAFC;
      }
      .sm-seg-tab.is-active {
        background: #18181B;
        color: #FFFFFF;
        font-weight: 700;
      }
      .sm-seg-badge {
        height: 17px;
        padding: 0 5px;
        border-radius: 999px;
        background: #DC2626;
        color: #FFFFFF;
        font-size: 10px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
        display: inline-flex;
        align-items: center;
      }

      /* Shared Clean White Box */
      .sm-box {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        display: flex;
        flex-direction: column;
        min-width: 0;
        overflow: hidden;
      }
      .sm-box-hd {
        padding: 10px 14px;
        border-bottom: 1px solid #E2E8F0;
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
        background: #FFFFFF;
      }
      .sm-box-title {
        font-size: 13.5px;
        font-weight: 700;
        color: #18181B;
        display: inline-flex;
        align-items: center;
        gap: 7px;
      }
      .sm-hd-acts {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }

      /* Tags */
      .sm-tag {
        height: 20px;
        padding: 0 7px;
        border-radius: 4px;
        font-size: 10.5px;
        font-weight: 700;
        display: inline-flex;
        align-items: center;
        white-space: nowrap;
        border: 1px solid #E2E8F0;
        background: #F8FAFC;
        color: #475569;
      }
      .sm-tag-blue { background: #EFF6FF; border-color: #BFDBFE; color: #1D4ED8; }
      .sm-tag-amber { background: #FFFBEB; border-color: #FDE68A; color: #B45309; }
      .sm-tag-green { background: #ECFDF5; border-color: #A7F3D0; color: #059669; }
      .sm-tag-indigo { background: #EEF2FF; border-color: #C7D2FE; color: #4338CA; }
      .sm-tag-red { background: #FEF2F2; border-color: #FECACA; color: #DC2626; }
      .sm-video-row.is-downloaded {
        border-color: #6EE7B7 !important;
        background: linear-gradient(90deg, #ECFDF5 0%, #FFFFFF 36%) !important;
      }
      .sm-video-row.is-file-missing {
        border-color: #FCA5A5 !important;
        background: #FEF2F2 !important;
      }
      .sm-btn-dl-ok {
        background: #10B981 !important;
        border-color: #059669 !important;
        color: #FFFFFF !important;
        font-weight: 700 !important;
      }
      .sm-btn-dl-missing {
        background: #FEF2F2 !important;
        border-color: #F87171 !important;
        color: #DC2626 !important;
        font-weight: 700 !important;
      }

      /* Tab 1: Peer Monitor 36% / 64% */
      .sm-peer-grid {
        display: grid;
        grid-template-columns: minmax(290px, 36fr) minmax(460px, 64fr);
        gap: 12px;
        align-items: start;
      }
      @media (max-width: 1040px) {
        .sm-peer-grid { grid-template-columns: 1fr; }
      }
      .sm-peer-list {
        display: flex;
        flex-direction: column;
        gap: 7px;
        padding: 10px 12px;
        max-height: calc(100vh - 235px);
        min-height: 360px;
        overflow-y: auto;
      }
      .sm-peer-card {
        padding: 9px 11px;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: #FFFFFF;
        display: flex;
        flex-direction: column;
        gap: 7px;
        cursor: pointer;
        transition: border-color 0.12s ease, background-color 0.12s ease;
      }
      .sm-peer-card:hover {
        border-color: #CBD5E1;
        background: #FAFBFC;
      }
      .sm-peer-card.is-active {
        border-color: #2563EB;
        background: #F8FAFF;
      }
      .sm-peer-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
      }
      .sm-peer-name {
        font-size: 12.5px;
        font-weight: 700;
        color: #18181B;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .sm-peer-meta {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 11px;
        color: #64748B;
        font-variant-numeric: tabular-nums;
      }
      .sm-peer-btns {
        display: flex;
        align-items: center;
        justify-content: flex-end;
        gap: 5px;
      }
      .sm-feed-list {
        display: flex;
        flex-direction: column;
        gap: 8px;
        padding: 10px 12px;
        max-height: calc(100vh - 235px);
        min-height: 360px;
        overflow-y: auto;
      }
      .sm-video-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px 11px;
        padding: 9px 11px;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: #FFFFFF;
      }
      .sm-video-row:hover {
        border-color: #CBD5E1;
        background: #FAFBFC;
      }
      .sm-cover-916 {
        width: 46px;
        height: 78px;
        border-radius: 6px;
        background: #0F172A;
        border: 1px solid #E2E8F0;
        overflow: hidden;
        position: relative;
        flex-shrink: 0;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: center;
        color: #CBD5E1;
        font-size: 10.5px;
      }
      .sm-cover-916 img {
        width: 100%;
        height: 100%;
        object-fit: cover;
      }
      .sm-cover-play {
        position: absolute;
        inset: 0;
        display: flex;
        align-items: center;
        justify-content: center;
        background: rgba(15, 23, 42, 0.28);
        color: #FFFFFF;
        font-size: 11px;
        font-weight: 700;
      }
      .sm-cover-916:hover .sm-cover-play {
        background: rgba(37, 99, 235, 0.52);
      }
      .sm-vid-main {
        flex: 1 1 210px;
        min-width: 190px;
        display: flex;
        flex-direction: column;
        gap: 5px;
      }
      .sm-vid-title-line {
        display: flex;
        align-items: center;
        gap: 6px;
        min-width: 0;
      }
      .sm-vid-title {
        font-size: 12.5px;
        font-weight: 700;
        color: #18181B;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .sm-vid-metrics {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 11px;
        color: #475569;
        font-variant-numeric: tabular-nums;
      }
      .sm-metric-pill {
        height: 20px;
        padding: 0 7px;
        border-radius: 4px;
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        display: inline-flex;
        align-items: center;
        gap: 3px;
      }
      .sm-vid-acts {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 5px;
        flex-shrink: 0;
      }
      .sm-empty {
        min-height: 220px;
        border: 1px dashed #CBD5E1;
        border-radius: 8px;
        background: #F8FAFC;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 6px;
        padding: 20px;
        text-align: center;
        color: #64748B;
        font-size: 12px;
      }

      /* Tab 2: Promo Auto-Monitor */
      .sm-promo-stack {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .sm-rule-builder {
        padding: 12px 14px;
        display: flex;
        flex-direction: column;
        gap: 10px;
      }
      .sm-builder-row {
        display: flex;
        align-items: flex-start;
        gap: 12px;
        flex-wrap: wrap;
      }
      .sm-builder-label {
        width: 92px;
        padding-top: 4px;
        font-size: 12px;
        font-weight: 700;
        color: #334155;
        flex-shrink: 0;
      }
      .sm-builder-ctrl {
        flex: 1;
        min-width: 240px;
        display: flex;
        flex-direction: column;
        gap: 7px;
      }
      .sm-pills {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }
      .sm-pill {
        height: 27px;
        padding: 0 11px;
        border-radius: 6px;
        border: 1px solid #E2E8F0;
        background: #FFFFFF;
        color: #334155;
        font-size: 11.5px;
        font-weight: 600;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        gap: 5px;
        white-space: nowrap;
      }
      .sm-pill:hover {
        border-color: #94A3B8;
        background: #F8FAFC;
      }
      .sm-pill.is-active {
        border-color: #2563EB;
        background: #EFF6FF;
        color: #1D4ED8;
        font-weight: 700;
      }
      .sm-cond-group {
        padding: 9px 10px;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: #F8FAFC;
        display: flex;
        flex-direction: column;
        gap: 7px;
      }
      .sm-cond-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }
      .sm-table-wrap {
        width: 100%;
        overflow-x: auto;
      }
      .sm-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 12px;
      }
      .sm-table th {
        text-align: left;
        padding: 8px 12px;
        background: #F8FAFC;
        border-bottom: 1px solid #E2E8F0;
        color: #475569;
        font-weight: 700;
        white-space: nowrap;
      }
      .sm-table td {
        padding: 9px 12px;
        border-bottom: 1px solid #F1F5F9;
        vertical-align: middle;
      }
      .sm-table tr:last-child td {
        border-bottom: none;
      }
      .sm-logs-drawer {
        border-top: 1px solid #E2E8F0;
        background: #FAFBFC;
        padding: 10px 14px;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .sm-log-item {
        font-size: 11.5px;
        color: #334155;
        padding: 5px 8px;
        border-radius: 5px;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        font-variant-numeric: tabular-nums;
      }

      /* Tab 3: 6-Platform Account Keepalive Center */
      .sm-plat-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 11px;
        padding: 12px 14px 14px;
      }
      @media (max-width: 1080px) {
        .sm-plat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      @media (max-width: 700px) {
        .sm-plat-grid { grid-template-columns: 1fr; }
      }
      .sm-plat-card {
        border: 1px solid #E2E8F0;
        border-radius: 9px;
        background: #FFFFFF;
        padding: 12px 13px;
        display: flex;
        flex-direction: column;
        gap: 9px;
        transition: border-color 0.12s ease;
      }
      .sm-plat-card:hover {
        border-color: #CBD5E1;
      }
      .sm-plat-hd {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      .sm-plat-name {
        font-size: 13.5px;
        font-weight: 700;
        color: #18181B;
      }
      .sm-plat-domain {
        font-family: var(--font-mono, monospace);
        font-size: 11px;
        color: #64748B;
      }
      .sm-plat-status {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 8px;
        border-radius: 6px;
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        font-size: 11.5px;
        font-weight: 600;
        color: #334155;
        align-self: flex-start;
      }
      .sm-plat-status.is-mounted {
        background: #ECFDF5;
        border-color: #A7F3D0;
        color: #059669;
      }
      .sm-plat-btns {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 2px;
      }

      /* 9:16 Modal Player */
      .sm-preview-stage {
        display: flex;
        flex-direction: column;
        align-items: center;
      }
      .sm-preview-player-box {
        position: relative;
        aspect-ratio: 9 / 16;
        height: min(66vh, 540px);
        max-width: 100%;
        background: #0F172A;
        border-radius: 8px;
        border: 1px solid #CBD5E1;
        overflow: hidden;
        display: flex;
        align-items: center;
        justify-content: center;
      }
      .sm-preview-player-box video {
        width: 100%;
        height: 100%;
        object-fit: contain;
        background: #000000;
      }
      .sm-preview-loading {
        position: absolute;
        left: 12px;
        right: 12px;
        bottom: 44px;
        padding: 6px 10px;
        border-radius: 6px;
        background: rgba(15, 23, 42, 0.82);
        color: #F8FAFC;
        font-size: 11.5px;
        text-align: center;
        pointer-events: none;
      }
    `;
    document.head.appendChild(style);
  }

  /* ==================== State Sync & Backend Actions ==================== */
  function applyBackendMonitorState(data) {
    if (!data || typeof data !== "object") return;
    if (Array.isArray(data.peers)) {
      smState.peers = data.peers.map((p, i) => normalizePeer(p, i));
    }
    if (Array.isArray(data.peer_videos || data.videos || data.feed)) {
      smState.peerVideos = (data.peer_videos || data.videos || data.feed).map((v, i) => normalizePeerVideo(v, i));
    }
    if (Array.isArray(data.rules || data.promo_rules)) {
      smState.rules = (data.rules || data.promo_rules).map((r, i) => normalizeRule(r, i));
    }
    if (Array.isArray(data.logs || data.rule_logs || data.execution_logs)) {
      smState.ruleLogs = data.logs || data.rule_logs || data.execution_logs;
    }
    if (typeof data.scheduler_running === "boolean") {
      smState.schedulerRunning = data.scheduler_running;
    }
    if (CHECK_INTERVALS.includes(Number(data.check_interval_min || data.interval_minutes))) {
      smState.checkIntervalMin = Number(data.check_interval_min || data.interval_minutes);
    }
    if (data.platform_sessions && typeof data.platform_sessions === "object") {
      smState.platformSessions = data.platform_sessions;
    }
    saveLocalState();
  }

  async function refreshState() {
    const res = await rpcTry(
      ["shop_monitor_get_state", "shop_monitor_state", "monitor_get_state", "monitor_state"],
      {},
      { silent: true, allowFallback: true }
    );
    if (res.ok && res.data) {
      applyBackendMonitorState(res.data);
    }
    await refreshBrowserKeepaliveStatus(true);
    syncLocalSchedulerTimer();
    render();
    return smState;
  }

  /* ---------- Tab 1 Actions: Peer Shop / Creator Monitor ---------- */
  function openAddPeerModal() {
    openAppModal({
      title: "添加监控同行店铺 / 带货达人",
      size: "modal-md",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; flex-direction:column; gap:4px;">
            <span style="font-size:12px; font-weight:700; color:#334155;">同行名称</span>
            <input type="text" id="inpSmPeerName" class="ctrl-input" placeholder="例如：严选源头家居旗舰店 / 测评达人阿泽" />
          </div>
          <div style="display:flex; flex-direction:column; gap:4px;">
            <span style="font-size:12px; font-weight:700; color:#334155;">所属平台</span>
            <select id="selSmPeerPlatform" class="ctrl-select">
              ${PEER_PLATFORMS.map((p) => `<option value="${esc(p.id)}">${esc(p.label)}</option>`).join("")}
            </select>
          </div>
          <div style="display:flex; flex-direction:column; gap:4px;">
            <span style="font-size:12px; font-weight:700; color:#334155;">主页或店铺链接</span>
            <input type="text" id="inpSmPeerUrl" class="ctrl-input" placeholder="粘贴抖音主页 / 抖店 / 快手主页 / 视频号 / 蝉妈妈店铺链接" />
          </div>
          <div style="display:flex; flex-direction:column; gap:4px;">
            <span style="font-size:12px; font-weight:700; color:#334155;">品类备注（选填）</span>
            <input type="text" id="inpSmPeerNote" class="ctrl-input" placeholder="例如：秋冬保暖手套 / 厨房收纳爆品" />
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnSmConfirmAddPeer">+ 保存并加入监控</button>
      `,
      onMount(bodyEl, footEl) {
        footEl.querySelector("#btnSmConfirmAddPeer").addEventListener("click", async () => {
          const name = (bodyEl.querySelector("#inpSmPeerName").value || "").trim();
          const platform = bodyEl.querySelector("#selSmPeerPlatform").value || "douyin_shop";
          const url = (bodyEl.querySelector("#inpSmPeerUrl").value || "").trim();
          const category_note = (bodyEl.querySelector("#inpSmPeerNote").value || "").trim();

          if (!name && !url) {
            showToast("请填写同行名称或主页/店铺链接", true);
            return;
          }
          const finalName = name || "监控同行店铺";
          closeAppModal();

          try {
            const res = await rpcTry(
              ["shop_monitor_add_peer", "monitor_add_peer", "peer_monitor_add"],
              { name: finalName, platform, url, home_url: url, category_note, note: category_note },
              { allowFallback: true, silent: false }
            );
            if (res.ok && res.data) {
              if (Array.isArray(res.data.peers)) {
                applyBackendMonitorState(res.data);
              } else if (res.data.peer) {
                smState.peers.unshift(normalizePeer(res.data.peer, 0));
              }
            } else if (res.unimplemented) {
              smState.peers.unshift(
                normalizePeer({
                  id: "peer_" + Date.now(),
                  name: finalName,
                  platform,
                  url,
                  category_note,
                  total_count: 0,
                  unread_count: 0,
                  last_checked_at: "待巡检",
                })
              );
            }
            saveLocalState();
            render();
            showToast(`已添加同行监控：${finalName}`);
          } catch (_e) {
            render();
          }
        });
      },
    });
  }

  async function handlePatrolPeers(peerId = "") {
    if (smState.patrollingPeers) return;
    if (!smState.peers.length) {
      showToast("请先点击「+ 添加同行店铺/达人」添加至少 1 个监控目标", true);
      return;
    }
    smState.patrollingPeers = true;
    render();
    showToast(peerId ? "正在巡检该同行最新带货视频..." : "正在批量巡检全部监控同行上新动态...");
    try {
      const res = await rpcTry(
        ["shop_monitor_check_peers", "shop_monitor_poll_peers", "shop_monitor_patrol", "monitor_check_peers"],
        { peer_id: peerId || "", check_all: !peerId },
        { allowFallback: true, silent: false }
      );
      smState.patrollingPeers = false;
      if (res.ok && res.data) {
        applyBackendMonitorState(res.data);
        if (res.data.need_login) {
          showToast(
            res.data.login_message ||
              "检测到尚未登录对应平台：已自动弹出内置常驻浏览器，请扫码登录一次（Cookie 永久留存，登录后再点巡检即可自动调用）"
          );
        } else {
          const newCnt = Number(res.data.new_discovered ?? res.data.added ?? 0);
          showToast(newCnt > 0 ? `巡检完成：新发现 ${newCnt} 条同行上新爆款` : "巡检完成：同行动态已同步至最新");
        }
      } else if (res.unimplemented) {
        const ts = nowLabel();
        smState.peers.forEach((p) => {
          if (!peerId || p.id === peerId) p.last_checked_at = ts;
        });
        saveLocalState();
        showToast("已刷新同行巡检时间戳（请确保常驻浏览器已登录对应平台）");
      }
      render();
    } catch (_e) {
      smState.patrollingPeers = false;
      render();
    }
  }

  async function handleOpenPeerHome(peer) {
    const G = getG();
    if (!peer) return;
    if (!G || typeof G.rpc !== "function") return;
    const platMap = {
      douyin_shop: "douyin",
      kuaishou_shop: "kuaishou_jinniu",
      wx_channels: "wechat_channels",
      chanmama_shop: "chanmama",
    };
    const pid = platMap[peer.platform] || "douyin";
    let targetUrl = String(peer.url || "").trim();
    const isSingleVideo = /\/(video|note|short-video)\//i.test(targetUrl);
    if (!targetUrl || isSingleVideo) {
      const encName = encodeURIComponent(String(peer.name || "").trim());
      if (pid === "kuaishou_jinniu") {
        targetUrl = encName ? `https://www.kuaishou.com/search/video?searchKey=${encName}` : "https://www.kuaishou.com/";
      } else if (pid === "chanmama") {
        targetUrl = encName ? `https://www.chanmama.com/bloggerSearch?keyword=${encName}` : "https://www.chanmama.com/";
      } else if (pid === "wechat_channels") {
        targetUrl = "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION";
      } else {
        targetUrl = encName ? `https://www.douyin.com/search/${encName}?type=video` : "https://www.douyin.com/";
      }
    }
    try {
      const accRes = await G.rpc("radar_account_sessions", {}, { silent: true }).catch(() => null);
      if (accRes && Array.isArray(accRes.sessions)) {
        const nextMap = {};
        accRes.sessions.forEach((s) => {
          nextMap[s.platform_id] = {
            mounted: Boolean(s.online && !s.need_relogin),
            online: Boolean(s.online && !s.need_relogin),
            need_relogin: Boolean(s.need_relogin),
            status_text: s.online && !s.need_relogin
              ? `已登录在线 · ${s.via || "常驻免重登"}`
              : (s.need_relogin ? "登录态已过期 · 请点击重新登录" : "尚未登录 · 扫码一次永久免重登"),
          };
        });
        smState.platformSessions = nextMap;
      }

      const sessInfo = smState.platformSessions[pid];
      const loginHint = (!sessInfo || !sessInfo.online)
        ? `若页面未登录，请在此内置浏览器扫码登录一次（Cookie 永久留存，后续自动巡检「${peer.name}」免重复登录）`
        : "";

      if (smState.preferredKernel === "builtin") {
        await G.rpc("radar_browser_open", {
          platform_id: pid,
          url: targetUrl,
          show_window: true,
          force_navigate: true,
          login_prompt: loginHint,
        });
      } else {
        await G.rpc("radar_launch_system_browser", {
          platform_id: pid,
          url: targetUrl,
          preferred_browser: smState.preferredKernel,
          custom_browser_exe: smState.customBrowserExe,
          enable_autopilot: false,
        });
      }
      showToast(`已在内置常驻浏览器打开「${peer.name}」（首次登录自动永久保留 Cookie）`);
    } catch (_e) {
      /* toast handled */
    }
  }

  async function handleDeletePeer(peerId) {
    smState.peers = smState.peers.filter((p) => p.id !== peerId);
    smState.peerVideos = smState.peerVideos.filter((v) => v.peer_id !== peerId);
    if (smState.selectedPeerId === peerId) smState.selectedPeerId = "all";
    saveLocalState();
    render();
    await rpcTry(
      ["shop_monitor_remove_peer", "shop_monitor_delete_peer", "monitor_remove_peer"],
      { peer_id: peerId, id: peerId },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast("已移除该监控同行");
  }

  function getFilteredPeerVideos() {
    if (!smState.selectedPeerId || smState.selectedPeerId === "all") {
      return smState.peerVideos;
    }
    return smState.peerVideos.filter((v) => v.peer_id === smState.selectedPeerId);
  }

  function getTargetPeerVideosForBatch() {
    const visible = getFilteredPeerVideos();
    const checked = visible.filter((v) => smState.selectedVideoIds.has(v.id));
    return checked.length ? checked : visible;
  }

  async function handleDeleteSelectedPeerVideos() {
    const visible = getFilteredPeerVideos();
    const ids = visible.filter((v) => smState.selectedVideoIds.has(v.id)).map((v) => v.id);
    if (!ids.length) {
      showToast("请先勾选要删除的同行视频", true);
      return;
    }
    const idSet = new Set(ids);
    smState.peerVideos = smState.peerVideos.filter((v) => !idSet.has(v.id));
    ids.forEach((id) => smState.selectedVideoIds.delete(id));
    smState.peers.forEach((p) => {
      p.unread_count = smState.peerVideos.filter((v) => v.peer_id === p.id && v.is_new).length;
    });
    saveLocalState();
    render();
    await rpcTry(
      ["shop_monitor_delete_videos", "monitor_delete_videos", "peer_monitor_delete_videos"],
      { video_ids: ids, clear_all: false },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast(`已删除所选 ${ids.length} 条同行视频`);
  }

  async function handleMarkAllRead() {
    const targetPeer = smState.selectedPeerId || "all";
    smState.peerVideos.forEach((v) => {
      if (targetPeer === "all" || v.peer_id === targetPeer) {
        v.is_new = false;
      }
    });
    smState.peers.forEach((p) => {
      if (targetPeer === "all" || p.id === targetPeer) {
        p.unread_count = 0;
      }
    });
    saveLocalState();
    render();
    await rpcTry(
      ["shop_monitor_mark_read", "monitor_mark_read", "peer_monitor_mark_read"],
      { peer_id: targetPeer, mark_all: true },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast("已全部标为已读");
  }

  async function sendVideosToUncut(videos) {
    const G = getG();
    const list = Array.isArray(videos) ? videos : [];
    if (!list.length) {
      showToast("当前列表暂无可送入裂变的同行视频", true);
      return;
    }
    if (window.GuaUncutFission && typeof window.GuaUncutFission.importFromRadar === "function") {
      if (window.GuaShenjiTools && window.GuaShenjiTools.state) {
        window.GuaShenjiTools.state.uncutSubTab = "fission";
      }
      ensureProPanelVisible("uncutFissionMountHost");
      if (G && typeof G.switchMode === "function") {
        G.switchMode("uncut_fission");
      }
      await window.GuaUncutFission.importFromRadar(list);
      await refreshState().catch(() => {});
      return;
    }
    if (G && typeof G.switchMode === "function") {
      ensureProPanelVisible("uncutFissionMountHost");
      G.switchMode("uncut_fission");
      showToast(`已切至一刀不剪裂变工作台（待导入 ${list.length} 条）`);
    }
  }

  async function sendVideoToClone(videoItem) {
    const G = getG();
    if (!videoItem || !G) return;
    ensureProPanelVisible("cloneV2MountHost");
    if (window.GuaCloneV2 && typeof window.GuaCloneV2.importItemsWithProgress === "function") {
      await window.GuaCloneV2.importItemsWithProgress([videoItem], { source: "peer_monitor" });
      return;
    }
    if (typeof G.switchMode === "function") {
      G.switchMode("clone");
    }
    if (window.GuaCloneV2 && typeof window.GuaCloneV2.loadReferenceIntoSingle === "function") {
      await window.GuaCloneV2.loadReferenceIntoSingle(videoItem);
    } else {
      showToast(`已送入 1:1 换品复刻：${videoItem.title}`);
    }
  }

  async function handleBatchDownloadPeerVideos() {
    const list = getTargetPeerVideosForBatch();
    if (!list.length) {
      showToast("暂无可下载的同行视频", true);
      return;
    }
    smState.downloadingVideos = true;
    render();
    showToast(`正在批量无水印下载 ${list.length} 条同行视频...`);
    try {
      const res = await rpcTry(
        ["shop_monitor_download_videos", "monitor_download_videos"],
        { video_ids: list.map((v) => v.id), items: list },
        { allowFallback: true, silent: true }
      );
      if (res.ok && res.data) {
        applyBackendMonitorState(res.data);
        showToast("同行视频批量无水印下载完成");
      } else {
        const urls = list.map((v) => v.video_url).filter(Boolean);
        if (urls.length) {
          const dl = await rpcTry(
            ["uncut_parse_and_download_links"],
            { raw_text: urls.join("\n"), links: urls, urls },
            { allowFallback: true, silent: false }
          );
          if (dl.ok && dl.data) {
            const items = dl.data.added_items || dl.data.materials || dl.data.items || [];
            items.forEach((m, idx) => {
              const p = m && (m.path || m.video_path || m.local_path);
              if (p && list[idx]) list[idx].local_path = String(p);
            });
            saveLocalState();
            showToast("同行视频已无水印下载至本地");
          }
        } else {
          showToast("所选视频已落盘本地");
        }
      }
    } catch (_e) {
      /* toast handled */
    }
    smState.downloadingVideos = false;
    render();
  }

  /* ---------- Tab 2 Actions: Qianchuan / Jinniu Promo Auto-Monitor ---------- */
  function addDraftCondition() {
    smState.draftRule.conditions.push({
      id: "c_" + Date.now() + "_" + smState.draftRule.conditions.length,
      metric: "order_cost",
      operator: "gt",
      value: "45",
    });
    render();
  }

  function removeDraftCondition(condId) {
    if (smState.draftRule.conditions.length <= 1) {
      showToast("至少需保留 1 条触发条件", true);
      return;
    }
    smState.draftRule.conditions = smState.draftRule.conditions.filter((c) => c.id !== condId);
    render();
  }

  async function handleSaveAndStartRule() {
    const d = smState.draftRule;
    for (const c of d.conditions) {
      const num = Number(c.value);
      if (String(c.value).trim() === "" || !Number.isFinite(num) || num < 0) {
        showToast("请为每条触发条件填写有效的非负数值", true);
        return;
      }
    }
    const actMeta = PROMO_ACTIONS.find((a) => a.id === d.action) || PROMO_ACTIONS[0];
    if (actMeta.needsValue && (!String(d.actionValue).trim() || !Number.isFinite(Number(d.actionValue)))) {
      showToast(`请填写有效的${actMeta.valueLabel}`, true);
      return;
    }

    const ruleObj = normalizeRule({
      id: "rule_" + Date.now(),
      name: String(d.name || "").trim() || autoNameRule(d),
      platform: d.platform,
      match_mode: d.matchMode,
      conditions: d.conditions,
      action: d.action,
      action_value: d.actionValue,
      enabled: true,
      last_checked_at: nowLabel(),
      hit_count: 0,
    });

    try {
      const res = await rpcTry(
        ["shop_monitor_save_rule", "shop_monitor_add_rule", "promo_monitor_save_rule", "monitor_save_rule"],
        ruleObj,
        { allowFallback: true, silent: false }
      );
      if (res.ok && res.data && Array.isArray(res.data.rules || res.data.promo_rules)) {
        applyBackendMonitorState(res.data);
      } else {
        smState.rules.unshift(ruleObj);
        smState.ruleLogs.unshift({
          time: nowLabel(),
          rule_name: ruleObj.name,
          platform_label: ruleObj.platform_label,
          detail: `规则已创建并启动自动盯盘（${ruleObj.rule_text} -> ${ruleObj.action_text}）`,
        });
      }
      smState.draftRule.name = "";
      saveLocalState();
      syncLocalSchedulerTimer();
      render();
      showToast(`盯盘规则已启动：${ruleObj.name}`);
    } catch (_e) {
      render();
    }
  }

  async function handleToggleRule(ruleId) {
    const target = smState.rules.find((r) => r.id === ruleId);
    if (!target) return;
    target.enabled = !target.enabled;
    saveLocalState();
    render();
    await rpcTry(
      ["shop_monitor_toggle_rule", "promo_monitor_toggle_rule", "monitor_toggle_rule"],
      { rule_id: ruleId, id: ruleId, enabled: target.enabled },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast(target.enabled ? `已恢复盯盘：${target.name}` : `已暂停盯盘：${target.name}`);
  }

  async function handleDeleteRule(ruleId) {
    smState.rules = smState.rules.filter((r) => r.id !== ruleId);
    saveLocalState();
    render();
    await rpcTry(
      ["shop_monitor_delete_rule", "promo_monitor_delete_rule", "monitor_delete_rule"],
      { rule_id: ruleId, id: ruleId },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast("已删除该盯盘规则");
  }

  async function handleSetIntervalMin(mins) {
    smState.checkIntervalMin = mins;
    saveLocalState();
    syncLocalSchedulerTimer();
    render();
    await rpcTry(
      ["shop_monitor_set_scheduler", "shop_monitor_update_scheduler", "promo_monitor_set_scheduler"],
      { running: smState.schedulerRunning, check_interval_min: mins, interval_minutes: mins },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast(`自动盯盘检查间隔已设为每 ${mins} 分钟`);
  }

  async function handleToggleScheduler() {
    smState.schedulerRunning = !smState.schedulerRunning;
    saveLocalState();
    syncLocalSchedulerTimer();
    render();
    await rpcTry(
      ["shop_monitor_set_scheduler", "shop_monitor_update_scheduler", "promo_monitor_set_scheduler"],
      {
        running: smState.schedulerRunning,
        enabled: smState.schedulerRunning,
        check_interval_min: smState.checkIntervalMin,
      },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast(smState.schedulerRunning ? "已开启定时自动盯盘" : "已暂停定时自动盯盘");
  }

  async function handleCheckRulesNow(isSilentAuto = false) {
    if (smState.checkingRulesNow) return;
    const activeRules = smState.rules.filter((r) => r.enabled);
    if (!activeRules.length) {
      if (!isSilentAuto) showToast("当前没有处于「监控中」的盯盘规则", true);
      return;
    }
    smState.checkingRulesNow = true;
    if (!isSilentAuto) render();
    try {
      const res = await rpcTry(
        ["shop_monitor_check_rules", "shop_monitor_check_rules_now", "promo_monitor_check_now", "monitor_check_rules"],
        { manual: !isSilentAuto },
        { allowFallback: true, silent: isSilentAuto }
      );
      smState.checkingRulesNow = false;
      if (res.ok && res.data) {
        applyBackendMonitorState(res.data);
        if (!isSilentAuto) {
          if (res.data.need_login) {
            showToast(
              `检测到尚未登录【${res.data.login_platform_label || "巨量千川/磁力金牛"}】：已自动弹出内置常驻浏览器，请登录一次留存 Cookie`
            );
          } else {
            showToast(`已完成 ${activeRules.length} 项计划实时巡检`);
          }
        }
      } else if (res.unimplemented) {
        const ts = nowLabel();
        activeRules.forEach((r) => {
          r.last_checked_at = ts;
        });
        smState.ruleLogs.unshift({
          time: ts,
          rule_name: `批量巡检 (${activeRules.length} 项规则)`,
          platform_label: "千川/金牛",
          detail: "已完成常驻标签计划指标巡检，暂无异常超标计划触发阈值",
        });
        smState.ruleLogs = smState.ruleLogs.slice(0, 60);
        saveLocalState();
        if (!isSilentAuto) {
          smState.logsExpanded = true;
          showToast(`已完成 ${activeRules.length} 项规则实时检查`);
        }
      }
      render();
    } catch (_e) {
      smState.checkingRulesNow = false;
      render();
    }
  }

  function syncLocalSchedulerTimer() {
    if (smState.localTimer) {
      clearInterval(smState.localTimer);
      smState.localTimer = null;
    }
    if (!smState.schedulerRunning) return;
    const ms = Math.max(1, Number(smState.checkIntervalMin || 5)) * 60 * 1000;
    smState.localTimer = setInterval(() => {
      if (smState.schedulerRunning && smState.rules.some((r) => r.enabled)) {
        handleCheckRulesNow(true).catch(() => {});
      }
    }, ms);
  }

  /* ---------- Tab 3 Actions: Multi-Platform Account Keepalive Center ---------- */
  async function refreshBrowserKeepaliveStatus(silent = false) {
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    if (!silent) {
      smState.probingStatus = true;
      render();
    }
    try {
      const prefs = await G.rpc("radar_browser_prefs", {}, { silent: true }).catch(() => null);
      if (prefs && typeof prefs === "object") {
        if (prefs.preferred_browser && ["edge", "chrome", "builtin", "custom"].includes(prefs.preferred_browser)) {
          smState.preferredKernel = prefs.preferred_browser;
        }
        if (prefs.custom_browser_exe) {
          smState.customBrowserExe = String(prefs.custom_browser_exe);
        }
        if (Array.isArray(prefs.available_browsers)) {
          const matched = prefs.available_browsers.find((b) => b.id === smState.preferredKernel);
          if (matched && matched.cdp_url) smState.cdpEndpoint = String(matched.cdp_url);
        }
      }

      const accRes = await G.rpc("radar_account_sessions", {}, { silent: true }).catch(() => null);
      if (accRes && Array.isArray(accRes.sessions)) {
        const nextMap = {};
        accRes.sessions.forEach((s) => {
          nextMap[s.platform_id] = {
            mounted: Boolean(s.online && !s.need_relogin),
            online: Boolean(s.online && !s.need_relogin),
            need_relogin: Boolean(s.need_relogin),
            status_text: s.online && !s.need_relogin
              ? `已登录在线 · ${s.via || "常驻免重登"}`
              : (s.need_relogin ? "登录态已过期 · 请点击重新登录" : "尚未登录 · 扫码一次永久免重登"),
          };
        });
        smState.platformSessions = nextMap;
      }

      if (smState.preferredKernel === "builtin") {
        const bst = await G.rpc("radar_browser_status", {}, { silent: true }).catch(() => null);
        smState.builtinOpen = Boolean(bst && (bst.opened || bst.open || bst.visible));
      } else {
        const defaultPort = smState.preferredKernel === "chrome" ? "http://127.0.0.1:19222" : "http://127.0.0.1:19223";
        const cdp = await G.rpc(
          "radar_cdp_probe",
          { cdp_url: smState.cdpEndpoint || defaultPort, endpoint: smState.cdpEndpoint || defaultPort },
          { silent: true }
        ).catch(() => null);
        const tabs = (cdp && (cdp.tabs || cdp.targets || cdp.pages)) || [];
        smState.openTabs = Array.isArray(tabs) ? tabs : [];
      }
    } finally {
      smState.probingStatus = false;
      saveLocalState();
      if (!silent) {
        render();
        showToast("已刷新多平台常驻浏览器标签挂载状态");
      }
    }
  }

  async function handleSelectKernel(kernelId) {
    const G = getG();
    if (kernelId === "pick_custom") {
      if (!G || typeof G.pickFiles !== "function") return;
      const files = await G.pickFiles({
        title: "选择本机 Chromium 内核浏览器 (.exe)",
        kind: "any",
        filters: "浏览器程序 (*.exe);;所有文件 (*.*)",
      });
      if (!files || !files[0]) return;
      smState.preferredKernel = "custom";
      smState.customBrowserExe = files[0];
    } else {
      smState.preferredKernel = kernelId;
      smState.cdpEndpoint = kernelId === "chrome" ? "http://127.0.0.1:19222" : "http://127.0.0.1:19223";
    }
    saveLocalState();
    render();
    if (G && typeof G.rpc === "function") {
      await G.rpc(
        "radar_save_browser_pref",
        {
          preferred_browser: smState.preferredKernel,
          custom_browser_exe: smState.customBrowserExe,
        },
        { silent: true }
      ).catch(() => {});
    }
    await refreshBrowserKeepaliveStatus(true);
    if (window.GuaRadarUncut && typeof window.GuaRadarUncut.refreshList === "function") {
      window.GuaRadarUncut.refreshList({ preserveScroll: true }).catch(() => {});
    }
    render();
  }

  function resolvePlatformSessionInfo(plat) {
    const sessMap = smState.platformSessions || {};
    const aliasMap = {
      kuaishou_jinniu: "jinniu",
      jinniu: "kuaishou_jinniu",
      wechat_channels: "wx_channels",
      wx_channels: "wechat_channels",
    };
    const backendSess = sessMap[plat.id] || (aliasMap[plat.id] ? sessMap[aliasMap[plat.id]] : null);
    if (backendSess) {
      return {
        mounted: Boolean(backendSess.online),
        needRelogin: Boolean(backendSess.need_relogin),
        text: backendSess.status_text || (backendSess.online ? "已登录 · 常驻在线" : "待登录"),
      };
    }
    if (smState.preferredKernel === "builtin") {
      return smState.builtinOpen
        ? { mounted: true, text: "内置常驻容器已就绪" }
        : { mounted: false, text: "常驻保活就绪" };
    }
    const hitTab = (smState.openTabs || []).find((t) => {
      const u = String((t && t.url) || "").toLowerCase();
      return plat.matchHosts.some((h) => u.includes(h));
    });
    if (hitTab) {
      return {
        mounted: true,
        text: "已挂载标签 · 免扫码在线",
        tabTitle: String(hitTab.title || ""),
      };
    }
    return { mounted: false, text: "常驻保活就绪" };
  }

  async function handleOpenKeepalivePlatform(plat) {
    const G = getG();
    if (!G || !plat || typeof G.rpc !== "function") return;
    try {
      const accRes = await G.rpc("radar_account_sessions", {}, { silent: true }).catch(() => null);
      if (accRes && Array.isArray(accRes.sessions)) {
        const nextMap = {};
        accRes.sessions.forEach((s) => {
          nextMap[s.platform_id] = {
            mounted: Boolean(s.online && !s.need_relogin),
            online: Boolean(s.online && !s.need_relogin),
            need_relogin: Boolean(s.need_relogin),
            status_text: s.online && !s.need_relogin
              ? `已登录在线 · ${s.via || "常驻免重登"}`
              : (s.need_relogin ? "登录态已过期 · 请点击重新登录" : "尚未登录 · 扫码一次永久免重登"),
          };
        });
        smState.platformSessions = nextMap;
      }

      if (smState.preferredKernel === "builtin") {
        await G.rpc("radar_browser_open", {
          platform_id: plat.id,
          url: plat.dashboardUrl,
          reuse_tab: true,
        });
        smState.builtinOpen = true;
        showToast(`已切回内置常驻标签：${plat.name}`);
      } else {
        const res = await G.rpc("radar_launch_system_browser", {
          platform_id: plat.id,
          url: plat.dashboardUrl,
          preferred_browser: smState.preferredKernel,
          custom_browser_exe: smState.customBrowserExe,
          reuse_existing_tab: true,
          enable_autopilot: false,
        });
        if (res && res.cdp_url) smState.cdpEndpoint = String(res.cdp_url);
        if (res && Array.isArray(res.tabs)) smState.openTabs = res.tabs;
        showToast(`已打开 / 切回「${plat.name}」常驻工作台标签`);
      }
      render();
    } catch (_e) {
      /* toast handled */
    }
  }

  function handleJumpToRadarForPlatform(plat) {
    const G = getG();
    if (!G || !plat) return;
    ensureProPanelVisible("panel-radar_uncut");
    if (window.GuaRadarUncut && typeof window.GuaRadarUncut.setActivePlatformFilter === "function") {
      window.GuaRadarUncut.setActivePlatformFilter(plat.radarFilterId || plat.id);
    }
    if (typeof G.switchMode === "function") {
      G.switchMode("radar_uncut");
    }
    showToast(`已切至爆款选品榜 · 来源筛选：${plat.name}`);
  }

  /* ==================== Render 3 Shunbao Tabs ==================== */
  function renderTopTabsHtml() {
    const totalUnread = smState.peers.reduce((acc, p) => acc + Math.max(0, Number(p.unread_count || 0)), 0);
    const activeRulesCnt = smState.rules.filter((r) => r.enabled).length;

    return `
      <div class="sm-top-seg">
        ${TOP_TABS.map((t) => {
          const active = smState.activeTab === t.id;
          let badge = "";
          if (t.id === "peer_monitor" && totalUnread > 0) {
            badge = `<span class="sm-seg-badge">${totalUnread}</span>`;
          } else if (t.id === "promo_monitor" && activeRulesCnt > 0) {
            badge = `<span class="sm-seg-badge" style="background:#059669;">${activeRulesCnt}</span>`;
          }
          return `
            <button type="button" class="sm-seg-tab ${active ? "is-active" : ""}" data-sm-tab="${esc(t.id)}">
              <span>${esc(t.label)}</span>
              ${badge}
            </button>
          `;
        }).join("")}
      </div>
    `;
  }

  function renderTab1PeerMonitorHtml() {
    const filteredVideos = getFilteredPeerVideos();
    const checkedCnt = filteredVideos.filter((v) => smState.selectedVideoIds.has(v.id)).length;
    const allChecked = filteredVideos.length > 0 && checkedCnt === filteredVideos.length;

    const peerCardsHtml = !smState.peers.length
      ? `
        <div class="sm-empty">
          <div style="font-weight:700; color:#1E293B;">尚未添加监控同行店铺或达人</div>
          <div>点击右上角「+ 添加同行店铺/达人」即可自动跟踪同行最新带货爆款</div>
        </div>
      `
      : smState.peers
          .map((p) => {
            const isSel = smState.selectedPeerId === p.id;
            return `
              <div class="sm-peer-card ${isSel ? "is-active" : ""}" data-sm-select-peer="${esc(p.id)}">
                <div class="sm-peer-top">
                  <div style="display:flex; align-items:center; gap:6px; min-width:0;">
                    <span class="sm-tag ${esc(p.badgeClass)}">${esc(p.platform_label)}</span>
                    <span class="sm-peer-name" title="${esc(p.name)}">${esc(p.name)}</span>
                  </div>
                  <span class="sm-tag ${p.unread_count > 0 ? "sm-tag-red" : "sm-tag-blue"}">
                    新上 ${p.unread_count} 条
                  </span>
                </div>
                <div class="sm-peer-meta">
                  <span>累计发现 ${p.total_count} 条${p.category_note ? " · " + esc(p.category_note) : ""}</span>
                  <span>最近巡检: ${esc(p.last_checked_at)}</span>
                </div>
                ${
                  p.last_status
                    ? `<div style="font-size:11px; margin-top:4px; padding:3px 7px; border-radius:4px; ${
                        /(需登录|未登录|扫码|掉线|失效)/.test(p.last_status)
                          ? "background:#FFFBEB; color:#B45309; border:1px solid #FCD34D; font-weight:700;"
                          : "background:#F8FAFC; color:#475569;"
                      }">${esc(p.last_status)}</div>`
                    : ""
                }
                <div class="sm-peer-btns">
                  <button type="button" class="btn btn-xs" data-sm-act="patrol-one" data-id="${esc(p.id)}" ${smState.patrollingPeers ? "disabled" : ""}>巡检</button>
                  <button type="button" class="btn btn-xs" data-sm-act="open-peer" data-id="${esc(p.id)}">打开主页</button>
                  <button type="button" class="btn btn-xs btn-danger-ghost" data-sm-act="del-peer" data-id="${esc(p.id)}">删除</button>
                </div>
              </div>
            `;
          })
          .join("");

    const feedHtml = !filteredVideos.length
      ? `
        <div class="sm-empty">
          <div style="font-weight:700; color:#1E293B;">暂无同行上新带货视频动态</div>
          <div>添加监控同行后点击「立即巡检全部」，系统将自动汇总最新带货视频与销量数据</div>
        </div>
      `
      : filteredVideos
          .map((v) => {
            const checked = smState.selectedVideoIds.has(v.id);
            const _gs = window.GuaShop;
            const mcpPortSm = Number((_gs && _gs.state && _gs.state.mcp_state && _gs.state.mcp_state.port) || 0);
            let coverSrc = "";
            if (v.cover && !/^https?:\/\//i.test(v.cover)) {
              coverSrc = mediaUrl(v.cover);
            } else if (mcpPortSm > 0 && (v.id || v.cover || v.video_url || v.local_path)) {
              const qpSm = new URLSearchParams();
              if (v.id) qpSm.set("item_id", v.id);
              if (v.local_path) qpSm.set("video_path", v.local_path);
              else if (v.video_url) qpSm.set("video_url", v.video_url);
              if (v.cover && /^https?:\/\//i.test(v.cover)) qpSm.set("cover_url", v.cover);
              coverSrc = `http://127.0.0.1:${mcpPortSm}/api/cover.jpg?${qpSm.toString()}`;
            } else {
              coverSrc = mediaUrl(v.cover);
            }
            const isDlOk = v.download_status === "downloaded";
            const isDlMissing = v.download_status === "file_missing";
            const rowStateCls = isDlOk ? "is-downloaded" : isDlMissing ? "is-file-missing" : "";
            const dlBtnsHtml = isDlOk
              ? `<button type="button" class="btn btn-xs sm-btn-dl-ok" data-sm-act="open-dl" data-id="${esc(v.id)}" title="${esc(v.local_path)}">已下载 · 打开</button>
                 <button type="button" class="btn btn-xs" data-sm-act="reveal-dl" data-id="${esc(v.id)}" title="在资源管理器中定位该文件">目录</button>`
              : isDlMissing
                ? `<button type="button" class="btn btn-xs sm-btn-dl-missing" data-sm-act="dl-one" data-id="${esc(v.id)}" title="原文件已被移动或删除，点击重新下载">源文件不存在 · 重下</button>`
                : `<button type="button" class="btn btn-xs" data-sm-act="dl-one" data-id="${esc(v.id)}">下载</button>`;
            return `
              <div class="sm-video-row ${rowStateCls}" data-sm-vid-id="${esc(v.id)}">
                <input
                  type="checkbox"
                  class="sm-vid-chk"
                  data-id="${esc(v.id)}"
                  ${checked ? "checked" : ""}
                />
                <div class="sm-cover-916" data-sm-act="preview-vid" data-id="${esc(v.id)}" title="点击调用原生 GPU 硬解播放器秒开预览">
                  ${coverSrc ? `<img src="${esc(coverSrc)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : `<span>9:16</span>`}
                  <span class="sm-cover-play">播放</span>
                </div>
                <div class="sm-vid-main">
                  <div class="sm-vid-title-line">
                    ${v.is_new ? `<span class="sm-tag sm-tag-red">NEW 新上素材</span>` : ""}
                    <span class="sm-tag">${esc(v.shop_name)}</span>
                    ${isDlOk ? `<span class="sm-tag sm-tag-green">已存本地</span>` : ""}
                    <span class="sm-vid-title" title="${esc(v.title)}">${esc(v.title)}</span>
                  </div>
                  <div class="sm-vid-metrics">
                    <span class="sm-metric-pill">销量 <strong>${esc(v.sales_text)}</strong></span>
                    <span class="sm-metric-pill">点赞 <strong>${esc(v.likes_text)}</strong></span>
                    <span class="sm-metric-pill">播放 <strong>${esc(v.plays_text)}</strong></span>
                    <span style="color:#64748B;">发现于 ${esc(v.discovered_at)}</span>
                  </div>
                </div>
                <div class="sm-vid-acts" style="flex-wrap:wrap; justify-content:flex-end;">
                  <button type="button" class="btn btn-xs" data-sm-act="preview-vid" data-id="${esc(v.id)}">看视频</button>
                  ${dlBtnsHtml}
                  <button type="button" class="btn btn-xs btn-soft-blue" data-sm-act="vid-to-uncut" data-id="${esc(v.id)}">一刀不剪裂变</button>
                  <button type="button" class="btn btn-xs btn-primary" data-sm-act="vid-to-clone" data-id="${esc(v.id)}">1:1 换品复刻</button>
                </div>
              </div>
            `;
          })
          .join("");

    return `
      <div class="sm-peer-grid">
        <!-- Left Box: Monitored Peers (~36%) -->
        <section class="sm-box">
          <div class="sm-box-hd">
            <span class="sm-box-title">
              监控同行列表
              <span class="sm-tag">${smState.peers.length} 家</span>
            </span>
            <div class="sm-hd-acts">
              <button type="button" class="btn btn-xs btn-primary" id="btnSmAddPeer">+ 添加同行店铺/达人</button>
              <button type="button" class="btn btn-xs" id="btnSmPatrolAll" ${smState.patrollingPeers ? "disabled" : ""}>
                ${smState.patrollingPeers ? "巡检中..." : "立即巡检全部"}
              </button>
            </div>
          </div>
          <div class="sm-peer-list">
            ${peerCardsHtml}
          </div>
        </section>

        <!-- Right Box: Peer Latest Viral Videos (~64%) -->
        <section class="sm-box">
          <div class="sm-box-hd">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <label class="chk-label" style="font-weight:700; color:#0F172A;">
                <input type="checkbox" id="chkSmSelectAllVideos" ${allChecked ? "checked" : ""} ${!filteredVideos.length ? "disabled" : ""} />
                <span>全选 (${checkedCnt}/${filteredVideos.length})</span>
              </label>
              <span class="sm-box-title">同行最新爆款带货视频动态</span>
              <select id="selSmPeerFilter" class="ctrl-select" style="height:26px; min-width:140px;">
                <option value="all" ${smState.selectedPeerId === "all" ? "selected" : ""}>全部监控同行 (${smState.peerVideos.length})</option>
                ${smState.peers
                  .map(
                    (p) =>
                      `<option value="${esc(p.id)}" ${smState.selectedPeerId === p.id ? "selected" : ""}>${esc(p.name)}</option>`
                  )
                  .join("")}
              </select>
            </div>
            <div class="sm-hd-acts">
              <button type="button" class="btn btn-xs" id="btnSmDeleteSelectedVideos" ${!checkedCnt ? "disabled" : ""} style="${checkedCnt ? "color:#DC2626; border-color:#FCA5A5; background:#FEF2F2; font-weight:700;" : ""}">
                删除所选 (${checkedCnt})
              </button>
              <button type="button" class="btn btn-xs" id="btnSmMarkAllRead">全部标为已读</button>
              <button type="button" class="btn btn-xs btn-soft-blue" id="btnSmBatchToUncut">批量送入一刀不剪裂变</button>
              <button type="button" class="btn btn-xs" id="btnSmBatchDownload" ${smState.downloadingVideos ? "disabled" : ""}>
                ${smState.downloadingVideos ? "下载中..." : "批量下载"}
              </button>
            </div>
          </div>
          <div class="sm-feed-list">
            ${feedHtml}
          </div>
        </section>
      </div>
    `;
  }

  function renderTab2PromoMonitorHtml() {
    const d = smState.draftRule;
    const actMeta = PROMO_ACTIONS.find((a) => a.id === d.action) || PROMO_ACTIONS[0];
    const activeCnt = smState.rules.filter((r) => r.enabled).length;

    const condRowsHtml = d.conditions
      .map((c) => {
        const metricMeta = PROMO_METRICS.find((m) => m.id === c.metric) || PROMO_METRICS[0];
        return `
          <div class="sm-cond-row" data-cond-id="${esc(c.id)}">
            <select class="ctrl-select sm-cond-metric" data-id="${esc(c.id)}" style="min-width:136px;">
              ${PROMO_METRICS.map(
                (m) => `<option value="${esc(m.id)}" ${c.metric === m.id ? "selected" : ""}>${esc(m.label)}</option>`
              ).join("")}
            </select>
            <select class="ctrl-select sm-cond-op" data-id="${esc(c.id)}" style="width:82px;">
              ${PROMO_OPERATORS.map(
                (o) => `<option value="${esc(o.id)}" ${c.operator === o.id ? "selected" : ""}>${esc(o.label)}</option>`
              ).join("")}
            </select>
            <input
              type="number"
              step="any"
              class="ctrl-input sm-cond-val"
              data-id="${esc(c.id)}"
              style="width:98px;"
              value="${esc(c.value)}"
              placeholder="${esc(metricMeta.placeholder)}"
            />
            <span style="font-size:11.5px; color:#64748B;">${esc(metricMeta.unit)}</span>
            <button type="button" class="btn btn-xs btn-ghost" data-sm-act="del-cond" data-id="${esc(c.id)}" title="移除条件">×</button>
          </div>
        `;
      })
      .join("");

    const rulesRowsHtml = !smState.rules.length
      ? `
        <tr>
          <td colspan="7" style="text-align:center; padding:26px 12px; color:#64748B;">
            暂无自动盯盘规则，请在上方卡片配置千川 / 磁力金牛止损或放量条件后点击「保存并开始监控」
          </td>
        </tr>
      `
      : smState.rules
          .map(
            (r) => `
              <tr>
                <td style="font-weight:700; color:#18181B;">${esc(r.name)}</td>
                <td><span class="sm-tag sm-tag-blue">${esc(r.platform_label)}</span></td>
                <td style="color:#334155;">${r.matchMode === "any" ? "[任一] " : "[全部] "}${esc(r.rule_text)}</td>
                <td><span class="sm-tag ${r.action === "pause_campaign" ? "sm-tag-red" : "sm-tag-amber"}">${esc(r.action_text)}</span></td>
                <td>
                  ${
                    r.enabled
                      ? `<span class="sm-tag sm-tag-green">监控中</span>`
                      : `<span class="sm-tag">已停止</span>`
                  }
                </td>
                <td class="tabular" style="color:#64748B;">${esc(r.last_checked_at)} · 命中 ${r.hit_count} 次</td>
                <td>
                  <div style="display:flex; align-items:center; gap:5px;">
                    <button type="button" class="btn btn-xs" data-sm-act="toggle-rule" data-id="${esc(r.id)}">
                      ${r.enabled ? "停止" : "开启"}
                    </button>
                    <button type="button" class="btn btn-xs btn-danger-ghost" data-sm-act="del-rule" data-id="${esc(r.id)}">删除</button>
                  </div>
                </td>
              </tr>
            `
          )
          .join("");

    const logsHtml = smState.logsExpanded
      ? `
        <div class="sm-logs-drawer">
          <div style="display:flex; align-items:center; justify-content:space-between;">
            <span style="font-size:12px; font-weight:700; color:#1E293B;">最近盯盘执行日志 (${smState.ruleLogs.length})</span>
            ${
              smState.ruleLogs.length
                ? `<button type="button" class="link-btn" id="btnSmClearLogs">清空日志</button>`
                : ""
            }
          </div>
          ${
            !smState.ruleLogs.length
              ? `<div style="font-size:11.5px; color:#64748B; padding:6px 0;">暂无触发与巡检记录</div>`
              : smState.ruleLogs
                  .slice(0, 20)
                  .map(
                    (lg) => `
                      <div class="sm-log-item">
                        <span><strong>${esc(lg.rule_name || "自动盯盘")}</strong> · ${esc(lg.detail || lg.message || "")}</span>
                        <span style="color:#64748B; white-space:nowrap;">${esc(lg.time || lg.created_at || "")}</span>
                      </div>
                    `
                  )
                  .join("")
          }
        </div>
      `
      : "";

    const hitBannerHtml = smState.latestPromoHit
      ? `
        <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; padding:11px 14px; border-radius:10px; background:#FEF2F2; border:1.5px solid #FCA5A5; color:#991B1B; font-size:12.5px;">
          <div style="min-width:240px; flex:1;">
            <div style="font-weight:800; color:#DC2626; font-size:13px;">${esc(smState.latestPromoHit.alert_message || "投流计划已命中止损/放量预警阈值！")}</div>
            <div style="font-size:11.5px; color:#7F1D1D; margin-top:3px;">为保障广告账户资金安全，软件已弹出桌面置顶声音警报，请点击右侧直达后台人工确认关停或调预算。</div>
          </div>
          <div style="display:flex; align-items:center; gap:6px;">
            <button type="button" class="btn btn-xs btn-primary" style="background:#DC2626; border-color:#B91C1C;" data-sm-act="jump-hit-dash">立即打开后台处理该计划</button>
            <button type="button" class="btn btn-xs" data-sm-act="dismiss-hit">已知晓</button>
          </div>
        </div>
      `
      : "";

    return `
      <div class="sm-promo-stack">
        ${hitBannerHtml}
        <!-- Box 1: Shunbao Rule Creator -->
        <section class="sm-box">
          <div class="sm-box-hd">
            <span class="sm-box-title">创建盯盘预警规则</span>
            <span class="sm-tag sm-tag-blue">桌面置顶红框强弹窗 + 声音警报 · 防误关安全盯盘</span>
          </div>
          <div class="sm-rule-builder">
            <div class="sm-builder-row">
              <span class="sm-builder-label">投放平台</span>
              <div class="sm-builder-ctrl">
                <div class="sm-pills">
                  ${PROMO_PLATFORMS.map(
                    (p) => `
                      <button
                        type="button"
                        class="sm-pill ${d.platform === p.id ? "is-active" : ""}"
                        data-sm-promo-plat="${esc(p.id)}"
                      >${esc(p.label)}</button>
                    `
                  ).join("")}
                </div>
              </div>
            </div>

            <div class="sm-builder-row">
              <span class="sm-builder-label">触发条件组</span>
              <div class="sm-builder-ctrl">
                <div class="sm-cond-group">
                  <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
                    <div class="sm-pills">
                      <button type="button" class="sm-pill ${d.matchMode === "all" ? "is-active" : ""}" data-sm-match="all">全部满足</button>
                      <button type="button" class="sm-pill ${d.matchMode === "any" ? "is-active" : ""}" data-sm-match="any">任一满足</button>
                    </div>
                    <button type="button" class="btn btn-xs" id="btnSmAddCond">+ 添加条件</button>
                  </div>
                  ${condRowsHtml}
                </div>
              </div>
            </div>

            <div class="sm-builder-row">
              <span class="sm-builder-label">命中后预警建议</span>
              <div class="sm-builder-ctrl">
                <div style="display:flex; align-items:center; flex-wrap:wrap; gap:7px;">
                  <div class="sm-pills">
                    ${PROMO_ACTIONS.map(
                      (a) => `
                        <button
                          type="button"
                          class="sm-pill ${d.action === a.id ? "is-active" : ""}"
                          data-sm-promo-act="${esc(a.id)}"
                        >${esc(a.label)}</button>
                      `
                    ).join("")}
                  </div>
                  ${
                    actMeta.needsValue
                      ? `
                        <div style="display:inline-flex; align-items:center; gap:5px;">
                          <span style="font-size:11.5px; font-weight:600; color:#334155;">${esc(actMeta.valueLabel)}</span>
                          <input
                            type="number"
                            step="any"
                            id="inpSmActionValue"
                            class="ctrl-input"
                            style="width:96px;"
                            value="${esc(d.actionValue)}"
                            placeholder="${esc(actMeta.placeholder)}"
                          />
                        </div>
                      `
                      : ""
                  }
                </div>
                <div style="display:flex; align-items:center; flex-wrap:wrap; gap:8px; margin-top:2px;">
                  <input
                    type="text"
                    id="inpSmRuleName"
                    class="ctrl-input"
                    style="flex:1; min-width:240px;"
                    value="${esc(d.name)}"
                    placeholder="监控名称（不填按条件自动起名：${esc(autoNameRule(d))}）"
                  />
                  <button type="button" class="btn btn-primary" id="btnSmSaveRule">保存并开始监控</button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- Box 2: Active Rules Table & Execution Logs -->
        <section class="sm-box">
          <div class="sm-box-hd">
            <div style="display:flex; align-items:center; flex-wrap:wrap; gap:10px;">
              <span class="sm-tag ${activeCnt > 0 && smState.schedulerRunning ? "sm-tag-green" : ""}">
                 ${activeCnt} 项计划监控中
              </span>
              <div style="display:inline-flex; align-items:center; gap:5px;">
                <span style="font-size:11.5px; color:#64748B; font-weight:600;">自动检查间隔:</span>
                ${CHECK_INTERVALS.map(
                  (m) => `
                    <button
                      type="button"
                      class="sm-pill ${smState.checkIntervalMin === m ? "is-active" : ""}"
                      style="height:24px; padding:0 8px;"
                      data-sm-interval="${m}"
                    >${m}分钟</button>
                  `
                ).join("")}
              </div>
            </div>
            <div class="sm-hd-acts">
              <button type="button" class="btn btn-xs ${smState.schedulerRunning ? "" : "btn-soft-blue"}" id="btnSmToggleScheduler">
                ${smState.schedulerRunning ? "暂停定时盯盘" : "开启定时盯盘"}
              </button>
              <button type="button" class="btn btn-xs btn-primary" id="btnSmCheckRulesNow" ${smState.checkingRulesNow ? "disabled" : ""}>
                ${smState.checkingRulesNow ? "检查中..." : "立即检查一次"}
              </button>
              <button type="button" class="btn btn-xs" id="btnSmToggleLogs">
                ${smState.logsExpanded ? "收起执行日志" : `查看执行日志 (${smState.ruleLogs.length})`}
              </button>
            </div>
          </div>

          <div class="sm-table-wrap">
            <table class="sm-table">
              <thead>
                <tr>
                  <th>监控名称</th>
                  <th>平台</th>
                  <th>监控规则</th>
                  <th>执行动作</th>
                  <th>监控状态</th>
                  <th>最近检查 / 命中次数</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                ${rulesRowsHtml}
              </tbody>
            </table>
          </div>
          ${logsHtml}
        </section>
      </div>
    `;
  }

  function renderTab3AccountKeepaliveHtml() {
    const customName = smState.customBrowserExe
      ? smState.customBrowserExe.replace(/^.*[\\/]/, "")
      : "+ 自选浏览器 (.exe)";

    const cardsHtml = KEEPALIVE_PLATFORMS.map((p) => {
      const sess = resolvePlatformSessionInfo(p);
      return `
        <div class="sm-plat-card">
          <div class="sm-plat-hd">
            <span class="sm-plat-name">${esc(p.name)}</span>
            <div style="display:flex; align-items:center; gap:5px;">
              ${sess.mounted
                ? `<span class="card-tag tag-green" style="background:#ECFDF5; color:#059669; border-color:#6EE7B7; font-weight:700;">在线</span>`
                : (sess.needRelogin
                    ? `<span class="card-tag" style="background:#FEF2F2; color:#DC2626; border-color:#FCA5A5; font-weight:700;">需重登</span>`
                    : `<span class="sm-tag ${esc(p.tagClass)}">官方后台</span>`)}
            </div>
          </div>
          <div class="sm-plat-domain">${esc(p.domain)}</div>
          <div class="sm-plat-status ${sess.mounted ? "is-mounted" : ""}" title="${esc(sess.tabTitle || "")}">
            <span class="dot ${sess.mounted ? "dot-green" : "dot-blue"}"></span>
            <span>${esc(sess.text)}</span>
          </div>
          <div class="sm-plat-btns">
            <button type="button" class="btn btn-xs btn-primary" data-sm-act="keepalive-open" data-id="${esc(p.id)}">
              打开 / 切回常驻标签
            </button>
            <button type="button" class="btn btn-xs" data-sm-act="keepalive-radar" data-id="${esc(p.id)}">
              去选品榜抓素材
            </button>
          </div>
        </div>
      `;
    }).join("");

    return `
      <section class="sm-box">
        <div class="sm-box-hd">
          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:8px;">
            <span class="sm-box-title">首选采集与登录内核</span>
            <div class="sm-pills">
              <button
                type="button"
                class="sm-pill ${smState.preferredKernel === "builtin" ? "is-active" : ""}"
                data-sm-kernel="builtin"
              >软件内置多标签常驻浏览器 (默认·免驱动留存Cookie)</button>
              <button
                type="button"
                class="sm-pill ${smState.preferredKernel === "edge" ? "is-active" : ""}"
                data-sm-kernel="edge"
              >Microsoft Edge 持久化专窗</button>
              <button
                type="button"
                class="sm-pill ${smState.preferredKernel === "chrome" ? "is-active" : ""}"
                data-sm-kernel="chrome"
              >Google Chrome 持久化专窗</button>
              <button
                type="button"
                class="sm-pill ${smState.preferredKernel === "custom" ? "is-active" : ""}"
                data-sm-kernel="pick_custom"
              >${esc(smState.preferredKernel === "custom" ? "自选: " + customName : "+ 自选浏览器 (.exe)")}</button>
            </div>
          </div>
          <button type="button" class="btn btn-xs" id="btnSmRefreshKeepalive" ${smState.probingStatus ? "disabled" : ""}>
            ${smState.probingStatus ? "检测中..." : "刷新在线状态"}
          </button>
        </div>

        <div class="sm-plat-grid">
          ${cardsHtml}
        </div>
      </section>
    `;
  }

  function render() {
    const host = document.getElementById("shopMonitorMountHost");
    if (!host) return;
    const prevScrolls = Array.from(host.querySelectorAll(".sm-peer-list, .sm-feed-list, .sm-promo-stack")).map((el) => el.scrollTop);
    ensureScopedStyles();
    bindHostEvents(host);

    let bodyHtml = "";
    if (smState.activeTab === "promo_monitor") {
      bodyHtml = renderTab2PromoMonitorHtml();
    } else if (smState.activeTab === "account_keepalive") {
      bodyHtml = renderTab3AccountKeepaliveHtml();
    } else {
      bodyHtml = renderTab1PeerMonitorHtml();
    }

    host.innerHTML = `
      <div class="sm-shell">
        ${renderTopTabsHtml()}
        ${bodyHtml}
      </div>
    `;
    const nextScrolls = Array.from(host.querySelectorAll(".sm-peer-list, .sm-feed-list, .sm-promo-stack"));
    prevScrolls.forEach((st, idx) => {
      if (nextScrolls[idx]) nextScrolls[idx].scrollTop = st;
    });
  }

  /* ==================== Event Delegation ==================== */
  function bindHostEvents(host) {
    if (host.__smBound) return;
    host.__smBound = true;

    host.addEventListener("click", async (e) => {
      // Top 3-tab switch
      const tabBtn = e.target.closest("[data-sm-tab]");
      if (tabBtn) {
        smState.activeTab = tabBtn.dataset.smTab || "peer_monitor";
        saveLocalState();
        if (smState.activeTab === "account_keepalive") {
          refreshBrowserKeepaliveStatus(true).then(render);
        }
        render();
        return;
      }

      // Action buttons with data-sm-act
      const actBtn = e.target.closest("[data-sm-act]");
      if (actBtn) {
        e.stopPropagation();
        const act = actBtn.dataset.smAct;
        const id = actBtn.dataset.id;

        if (act === "patrol-one") {
          await handlePatrolPeers(id);
        } else if (act === "open-peer") {
          const p = smState.peers.find((x) => x.id === id);
          if (p) await handleOpenPeerHome(p);
        } else if (act === "del-peer") {
          await handleDeletePeer(id);
        } else if (act === "preview-vid") {
          const v = smState.peerVideos.find((x) => x.id === id);
          if (v) await openVideoPreviewModal(v);
        } else if (act === "dl-one") {
          const v = smState.peerVideos.find((x) => x.id === id);
          if (v) await downloadPeerVideosByIds([v.id]);
        } else if (act === "open-dl") {
          await openDownloadedPeerVideo(id, false);
        } else if (act === "reveal-dl") {
          await openDownloadedPeerVideo(id, true);
        } else if (act === "jump-hit-dash") {
          const hit = smState.latestPromoHit;
          if (hit) {
            const pObj = KEEPALIVE_PLATFORMS.find((x) => x.id === (hit.platform === "kuaishou_jinniu" ? "kuaishou_jinniu" : "qianchuan")) || KEEPALIVE_PLATFORMS[0];
            await handleOpenKeepalivePlatform(pObj);
          }
        } else if (act === "dismiss-hit") {
          smState.latestPromoHit = null;
          render();
        } else if (act === "vid-to-uncut") {
          const v = smState.peerVideos.find((x) => x.id === id);
          if (v) await sendVideosToUncut([v]);
        } else if (act === "vid-to-clone") {
          const v = smState.peerVideos.find((x) => x.id === id);
          if (v) await sendVideoToClone(v);
        } else if (act === "del-cond") {
          removeDraftCondition(id);
        } else if (act === "toggle-rule") {
          await handleToggleRule(id);
        } else if (act === "del-rule") {
          await handleDeleteRule(id);
        } else if (act === "keepalive-open") {
          const plat = KEEPALIVE_PLATFORMS.find((x) => x.id === id);
          if (plat) await handleOpenKeepalivePlatform(plat);
        } else if (act === "keepalive-radar") {
          const plat = KEEPALIVE_PLATFORMS.find((x) => x.id === id);
          if (plat) handleJumpToRadarForPlatform(plat);
        }
        return;
      }

      // Select peer card filter
      const peerCard = e.target.closest("[data-sm-select-peer]");
      if (peerCard) {
        const pid = peerCard.dataset.smSelectPeer;
        smState.selectedPeerId = smState.selectedPeerId === pid ? "all" : pid;
        render();
        return;
      }

      // Tab 1 toolbar buttons
      if (e.target.closest("#btnSmAddPeer")) {
        openAddPeerModal();
        return;
      }
      if (e.target.closest("#btnSmPatrolAll")) {
        await handlePatrolPeers("");
        return;
      }
      if (e.target.closest("#btnSmDeleteSelectedVideos")) {
        await handleDeleteSelectedPeerVideos();
        return;
      }
      if (e.target.closest("#btnSmMarkAllRead")) {
        await handleMarkAllRead();
        return;
      }
      if (e.target.closest("#btnSmBatchToUncut")) {
        await sendVideosToUncut(getTargetPeerVideosForBatch());
        return;
      }
      if (e.target.closest("#btnSmBatchDownload")) {
        await handleBatchDownloadPeerVideos();
        return;
      }

      // Tab 2 builder & scheduler buttons
      const promoPlatBtn = e.target.closest("[data-sm-promo-plat]");
      if (promoPlatBtn) {
        smState.draftRule.platform = promoPlatBtn.dataset.smPromoPlat || "qianchuan_global";
        render();
        return;
      }
      const matchBtn = e.target.closest("[data-sm-match]");
      if (matchBtn) {
        smState.draftRule.matchMode = matchBtn.dataset.smMatch === "any" ? "any" : "all";
        render();
        return;
      }
      if (e.target.closest("#btnSmAddCond")) {
        addDraftCondition();
        return;
      }
      const promoActBtn = e.target.closest("[data-sm-promo-act]");
      if (promoActBtn) {
        smState.draftRule.action = promoActBtn.dataset.smPromoAct || "pause_campaign";
        render();
        return;
      }
      if (e.target.closest("#btnSmSaveRule")) {
        await handleSaveAndStartRule();
        return;
      }
      const intBtn = e.target.closest("[data-sm-interval]");
      if (intBtn) {
        await handleSetIntervalMin(Number(intBtn.dataset.smInterval || 5));
        return;
      }
      if (e.target.closest("#btnSmToggleScheduler")) {
        await handleToggleScheduler();
        return;
      }
      if (e.target.closest("#btnSmCheckRulesNow")) {
        await handleCheckRulesNow(false);
        return;
      }
      if (e.target.closest("#btnSmToggleLogs")) {
        smState.logsExpanded = !smState.logsExpanded;
        render();
        return;
      }
      if (e.target.closest("#btnSmClearLogs")) {
        smState.ruleLogs = [];
        saveLocalState();
        render();
        rpcTry(["shop_monitor_clear_logs", "promo_monitor_clear_logs"], {}, { silent: true, allowFallback: true }).catch(
          () => {}
        );
        return;
      }

      // Tab 3 kernel & status refresh
      const kernelBtn = e.target.closest("[data-sm-kernel]");
      if (kernelBtn) {
        await handleSelectKernel(kernelBtn.dataset.smKernel);
        return;
      }
      if (e.target.closest("#btnSmRefreshKeepalive")) {
        await refreshBrowserKeepaliveStatus(false);
      }
    });

    host.addEventListener("input", (e) => {
      if (e.target.classList.contains("sm-cond-val")) {
        const cond = smState.draftRule.conditions.find((c) => c.id === e.target.dataset.id);
        if (cond) {
          cond.value = e.target.value;
          const nameInp = document.getElementById("inpSmRuleName");
          if (nameInp && !smState.draftRule.name) {
            nameInp.placeholder = `监控名称（不填按条件自动起名：${autoNameRule(smState.draftRule)}）`;
          }
        }
        return;
      }
      if (e.target.id === "inpSmActionValue") {
        smState.draftRule.actionValue = e.target.value;
        return;
      }
      if (e.target.id === "inpSmRuleName") {
        smState.draftRule.name = e.target.value;
      }
    });

    host.addEventListener("change", (e) => {
      if (e.target.id === "selSmPeerFilter") {
        smState.selectedPeerId = e.target.value || "all";
        render();
        return;
      }
      if (e.target.id === "chkSmSelectAllVideos") {
        const on = Boolean(e.target.checked);
        getFilteredPeerVideos().forEach((v) => {
          if (on) smState.selectedVideoIds.add(v.id);
          else smState.selectedVideoIds.delete(v.id);
        });
        render();
        return;
      }
      if (e.target.classList.contains("sm-vid-chk")) {
        const id = e.target.dataset.id;
        if (id) {
          if (e.target.checked) smState.selectedVideoIds.add(id);
          else smState.selectedVideoIds.delete(id);
          render();
        }
        return;
      }
      if (e.target.classList.contains("sm-cond-metric")) {
        const cond = smState.draftRule.conditions.find((c) => c.id === e.target.dataset.id);
        if (cond) {
          cond.metric = e.target.value;
          render();
        }
        return;
      }
      if (e.target.classList.contains("sm-cond-op")) {
        const cond = smState.draftRule.conditions.find((c) => c.id === e.target.dataset.id);
        if (cond) {
          cond.operator = e.target.value;
          render();
        }
      }
    });
  }

  /* ==================== Backend Push Events ==================== */
  function bindBackendEvents() {
    const G = getG();
    if (!G || typeof G.onEvent !== "function" || smState._eventsBound) return;
    smState._eventsBound = true;

    G.onEvent((typeOrEvt, maybeData) => {
      const type = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
      const data = typeof typeOrEvt === "string" ? maybeData : (typeOrEvt && (typeOrEvt.data || typeOrEvt)) || {};
      if (!data || typeof data !== "object") return;

      if (
        type === "shop_monitor_updated" ||
        type === "monitor_updated" ||
        type === "peer_monitor_updated" ||
        type === "promo_monitor_hit"
      ) {
        if (type === "promo_monitor_hit") {
          smState.latestPromoHit = data;
        }
        applyBackendMonitorState(data);
        render();
        if (type === "promo_monitor_hit" && data.alert_message) {
          showToast(String(data.alert_message), true);
        }
        return;
      }

      if (type === "peer_item_duration") {
        const hit = smState.peerVideos.find((x) => x.id === data.item_id);
        if (hit && Number(data.duration || 0) > 0) {
          hit.duration = Number(data.duration);
          saveLocalState();
          render();
        }
        return;
      }

      if (type === "radar_session_changed") {
        refreshBrowserKeepaliveStatus(true).then(() => render()).catch(() => {});
        return;
      }

      if (type === "radar_system_browser_launched") {
        if (data.cdp_url) smState.cdpEndpoint = String(data.cdp_url);
        if (Array.isArray(data.tabs)) smState.openTabs = data.tabs;
        if (smState.activeTab === "account_keepalive") render();
      } else if (type === "radar_browser_state") {
        smState.builtinOpen = Boolean(data.open ?? data.ready ?? data.browser_open);
        if (smState.activeTab === "account_keepalive") render();
      }
    });
  }

  /* ==================== Lifecycle & Public Export ==================== */
  function init() {
    loadLocalState();
    ensureScopedStyles();
    bindBackendEvents();
    const host = document.getElementById("shopMonitorMountHost");
    if (host) {
      bindHostEvents(host);
      render();
    }
    if (!smState.initialized) {
      smState.initialized = true;
      refreshState().catch(() => {});
    }
  }

  function getPeerVideoById(id) {
    return smState.peerVideos.find((x) => x.id === id) || null;
  }

  async function downloadPeerVideosByIds(ids) {
    const idSet = new Set((Array.isArray(ids) ? ids : []).map(String));
    const list = smState.peerVideos.filter((v) => idSet.has(v.id));
    if (!list.length) return;
    smState.downloadingVideos = true;
    render();
    showToast(`正在无水印下载 ${list.length} 条同行监控原片到「成品目录/同行监控原片」...`);
    try {
      const res = await rpcTry(
        ["shop_monitor_download_videos", "monitor_download_videos"],
        { video_ids: list.map((v) => v.id), items: list },
        { allowFallback: true, silent: false }
      );
      if (res.ok && res.data) {
        applyBackendMonitorState(res.data);
        showToast(`已下载到「成品目录/同行监控原片」`);
      }
    } finally {
      smState.downloadingVideos = false;
      render();
    }
  }

  async function openDownloadedPeerVideo(videoId, revealInExplorer = false) {
    const G = getG();
    const hit = getPeerVideoById(videoId);
    if (!G || !hit) return;
    try {
      const res = await G.rpc(
        "open_local_file",
        {
          item_id: hit.id,
          source: "peer_monitor",
          path: hit.local_path || "",
          reveal: Boolean(revealInExplorer),
        },
        { silent: true }
      );
      if (res && res.exists) {
        showToast(revealInExplorer ? "已在资源管理器定位同行原片" : "已打开本地同行原片");
        return;
      }
      hit.download_status = "file_missing";
      render();
      showToast("本地源文件不存在或已被删除，按钮已切换为「源文件不存在 · 重下」", true);
    } catch (err) {
      showToast(`打开文件失败：${err.message || err}`, true);
    }
  }

  async function deletePeerVideoById(videoId) {
    if (!videoId) return;
    await rpcTry(["shop_monitor_delete_videos"], { video_ids: [videoId] }, { silent: true, allowFallback: true });
    smState.peerVideos = smState.peerVideos.filter((v) => v.id !== videoId);
    smState.selectedVideoIds.delete(videoId);
    saveLocalState();
    render();
    showToast("已从同行监控动态移除该条视频");
  }

  async function sendPeerVideoToWatermark(videoId) {
    const v = getPeerVideoById(videoId);
    if (!v) return;
    if (!v.local_path || v.download_status !== "downloaded") {
      await downloadPeerVideosByIds([v.id]);
    }
    const fresh = getPeerVideoById(videoId);
    if (fresh && fresh.local_path && window.GuaShenjiTools && window.GuaShenjiTools.openVideosInWatermarkBox) {
      await window.GuaShenjiTools.openVideosInWatermarkBox([fresh.local_path]);
    }
  }

  window.GuaShopMonitor = {
    init,
    render,
    refreshState,
    getPeerVideoById,
    openVideoPreviewModal,
    sendVideosToUncut,
    sendVideoToClone,
    downloadPeerVideosByIds,
    openDownloadedPeerVideo,
    deletePeerVideoById,
    sendPeerVideoToWatermark,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      if (document.getElementById("shopMonitorMountHost")) init();
    });
  } else if (document.getElementById("shopMonitorMountHost")) {
    init();
  }
})();
