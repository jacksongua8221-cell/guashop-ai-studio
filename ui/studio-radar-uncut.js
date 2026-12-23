/* ==========================================================================
   瓜瓜带货大师 · 全网爆款选品榜 (studio-radar-uncut.js)
   覆盖：巨量千川 · 抖店电商罗盘 · 巨量百应 · 快手磁力金牛 · 微信视频号 · 蝉妈妈
   极简瞬爆式两框架构：顶栏类目直查 + 左商品·右带货视频双栏联动 + 软件内高清流预览
   ========================================================================== */
(function () {
  "use strict";

  const DEFAULT_CATEGORIES = [
    "全部", "服饰内衣", "家居日用", "食品饮料", "美妆", "个护家清",
    "3C数码家电", "母婴宠物", "鞋靴箱包", "运动户外", "生鲜",
    "滋补保健", "珠宝文玩", "图书教育", "玩具乐器", "鲜花园艺",
  ];

  const PLATFORMS = [
    {
      id: "qianchuan",
      short: "巨量千川",
      tagClass: "tag-blue",
      url: "https://qianchuan.jinritemai.com/",
      rankUrl: "https://qianchuan.jinritemai.com/",
      subBoards: [
        { id: "material_data", label: "千川后台 · 视频素材跑量数据", url: "https://qianchuan.jinritemai.com/" },
        { id: "material_lib", label: "千川后台 · 视频库/素材管理(含5项查重标)", url: "https://qianchuan.jinritemai.com/" },
        { id: "ad_chanmama", label: "千川外部投流素材榜 (蝉妈妈创意)", url: "https://ad.chanmama.com/" },
      ],
    },
    {
      id: "compass",
      short: "电商罗盘",
      tagClass: "tag-amber",
      url: "https://compass.jinritemai.com/shop/chance/product-rank?rank_type=5",
      rankUrl: "https://compass.jinritemai.com/shop/chance/product-rank?rank_type=5",
      subBoards: [
        { id: "product_video_top200", label: "商品榜单 · 抖音商品 TOP200 短视频榜 (默认锁定)", url: "https://compass.jinritemai.com/shop/chance/product-rank?rank_type=5" },
        { id: "fxg_short_video", label: "抖店后台 · 短视频运营 (爆款灵感/同行热卖/商品视频)", url: "https://fxg.jinritemai.com/ffa/content-tool/short-video" },
        { id: "content_video", label: "市场 · 内容榜单 TOP200（视频销量榜）", url: "https://compass.jinritemai.com/shop/chance/rank-video?rank_type=1" },
        { id: "merch_video", label: "商品卡 · 短视频带货榜", url: "https://compass.jinritemai.com/shop/chance/merchandise-product-rank?rank_type=5" },
        { id: "hot_content", label: "市场 · 内容榜单（热门/看后搜视频榜）", url: "https://compass.jinritemai.com/shop/chance/rank-video?rank_type=4" },
        { id: "talent_rank", label: "市场 · 达人榜单（含TOP20短视频）", url: "https://compass.jinritemai.com/shop/chance/talent-rank" },
        { id: "video_talent", label: "行业同行 · 视频达人榜", url: "https://compass.jinritemai.com/shop/chance/video-talent-rank?rank_type=2" },
      ],
    },
    {
      id: "buyin",
      short: "巨量百应",
      tagClass: "tag-green",
      url: "https://buyin.jinritemai.com/mpa/account/login?log_out=1&type=24",
      rankUrl: "https://buyin.jinritemai.com/dashboard/merch-picking-library",
      subBoards: [
        { id: "peer_pick", label: "选品广场 · 同行跟选榜 (带30天决策透视)", url: "https://buyin.jinritemai.com/dashboard/merch-picking-library" },
        { id: "hot_video", label: "创作 · 创意获取 · 爆款视频榜", url: "https://buyin.jinritemai.com/dashboard/inspiration-center/hot-video" },
        { id: "buyin_login", label: "百应达人登录页 (切换/重登 type=24)", url: "https://buyin.jinritemai.com/mpa/account/login?log_out=1&type=24" },
      ],
    },
    {
      id: "kuaishou_jinniu",
      short: "快手磁力金牛",
      tagClass: "tag-amber",
      url: "https://niu.e.kuaishou.com/",
      rankUrl: "https://niu.e.kuaishou.com/",
      subBoards: [
        { id: "jinniu_creative", label: "磁力金牛 · 优秀跑量素材", url: "https://niu.e.kuaishou.com/" },
        { id: "ks_compass", label: "快手电商罗盘 · 视频榜", url: "https://s.kwaixiaodian.com/" },
        { id: "ks_wanxiang", label: "磁力万象 · 创意热榜", url: "https://cc.e.kuaishou.com/" },
      ],
    },
    {
      id: "wechat_channels",
      short: "微信视频号",
      tagClass: "tag-green",
      url: "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION",
      rankUrl: "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION",
      subBoards: [
        { id: "tx_ad_creative", label: "腾讯 Creative+ · 灵感创意榜单 (视频号跑量)", url: "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION" },
        { id: "tx_ad_wxinsight", label: "腾讯 Creative+ · 视频号洞察", url: "https://ad.qq.com/cm/creative-assets?page=CREATIVE_WXINSIGHT" },
        { id: "tx_ad_product", label: "腾讯营销 · 热推商品榜", url: "https://ad.qq.com/cm/optimization/recommend" },
        { id: "wx_finder", label: "视频号助手 · 带货选品中心", url: "https://channels.weixin.qq.com/" },
        { id: "wx_shop", label: "微信小店 · 带货数据罗盘", url: "https://store.weixin.qq.com/" },
        { id: "newrank_xs", label: "新视 · 视频号带货热榜", url: "https://xs.newrank.cn/" },
      ],
    },
    {
      id: "chanmama",
      short: "蝉妈妈榜",
      tagClass: "tag-blue",
      url: "https://www.chanmama.com/awemeRank",
      rankUrl: "https://www.chanmama.com/awemeRank",
      subBoards: [
        { id: "aweme_rank", label: "蝉妈妈 · 带货视频榜", url: "https://www.chanmama.com/awemeRank" },
        { id: "ad_creative", label: "蝉妈妈创意 · 千川投流榜", url: "https://ad.chanmama.com/" },
        { id: "product_rank", label: "潜力爆品与同款SPU榜", url: "https://www.chanmama.com/productRank" },
      ],
    },
    {
      id: "douyin",
      short: "抖音同行",
      tagClass: "",
      url: "https://www.douyin.com/",
      rankUrl: "https://www.douyin.com/",
      subBoards: [
        { id: "peer_home", label: "同行账号主页与爆款搜索", url: "https://www.douyin.com/" },
      ],
    },
  ];

  const ruState = {
    initialized: false,
    activePlatform: "all", // "all" | platform.id
    queryPlatform: "compass",
    subBoard: "product_video_top200",
    category: "全部",
    sortBy: "新增结算金额",
    searchKeyword: "",
    layoutMode: "list", // "list" (全部视频列表·默认一眼看全且流畅滚动) | "split" (左商品/达人·右视频)
    selectedProductKey: "",

    preferredBrowser: "builtin",
    availableBrowsers: [
      { id: "builtin", name: "内置多标签常驻浏览器 (默认·免驱动留存Cookie)", found: true },
      { id: "edge", name: "Microsoft Edge 专窗", found: true },
      { id: "chrome", name: "Google Chrome 专窗", found: true },
    ],
    sessions: [],
    categories: DEFAULT_CATEGORIES.slice(),

    items: [],
    selectedIds: new Set(),
    querying: false,
    downloading: false,
    liveHttpPort: 0,
    syncRevision: 0,
    lastAutoSyncLabel: "",
    autoHarvestEnabled: false,

    // 图2 同款真 Edge 内嵌选品浏览器工作区状态（默认锁定图2：抖音罗盘 · 抖音商品 TOP200 短视频榜）
    embedActivePlat: "compass",
    embedMode: "embedded", // "embedded" | "standalone"
    embedOpenTabs: [],
    embedOpening: false,
    embedOpeningPlat: "",
    embedManuallyClosedPlats: new Set(),
    embedFailedPlats: new Set(),
    embedExtensionDir: "",
    embedQuickUrlByPlat: {},
  };

  function getG() {
    return window.GuaShop || null;
  }

  function getLiveHttpPort() {
    if (ruState.liveHttpPort > 0) return ruState.liveHttpPort;
    const G = getG();
    const mcpPort = Number((G && G.state && G.state.mcp_state && G.state.mcp_state.port) || 0);
    return mcpPort > 0 ? mcpPort : 0;
  }

  function buildLiveApiUrl(endpoint, item) {
    const port = getLiveHttpPort();
    if (!port || !item) return "";
    const params = new URLSearchParams();
    if (item.id) params.set("item_id", item.id);
    const localP = item.local_video_path || item.uncut_output_path || "";
    const remoteU = item.video_url || item.share_url || "";
    if (localP) params.set("video_path", localP);
    else if (remoteU) params.set("video_url", remoteU);
    const covU = item.cover || item.product_cover || "";
    if (covU && /^https?:\/\//i.test(covU)) params.set("cover_url", covU);
    if (item.decode_key) params.set("decode_key", item.decode_key);
    return `http://127.0.0.1:${port}${endpoint}?${params.toString()}`;
  }

  function isVideoCardItem(it) {
    if (!it) return false;
    if (it.local_video_path || it.uncut_output_path || it.video_url || it.share_url || it.aweme_id) {
      return true;
    }
    const titleStr = String(it.title || "");
    const metricBlob = `${it.sales_text || ""} ${it.metrics_text || ""}`;
    if (
      Number(it.duration || 0) > 0 ||
      (it.play_text && it.play_text !== "--") ||
      (it.likes_text && it.likes_text !== "--") ||
      /^亮点解析/.test(titleStr) ||
      /高挂车成交|完播|播放|点赞|视频/.test(metricBlob)
    ) {
      return true;
    }
    const isPureMerchCard = Boolean((it.product_id || it.product_url) && !it.video_url && !it.share_url);
    return !isPureMerchCard;
  }

  function resolveItemCoverSrc(item) {
    if (!item) return "";
    if (item.cover && !/^https?:\/\//i.test(item.cover)) {
      return mediaUrl(item.cover);
    }
    const apiCov = buildLiveApiUrl("/api/cover.jpg", item);
    if (apiCov && (item.id || item.local_video_path || item.uncut_output_path || item.video_url || item.share_url || item.cover)) {
      return apiCov;
    }
    if (item.cover) return mediaUrl(item.cover);
    if (item.product_cover) return mediaUrl(item.product_cover);
    return "";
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

  function mediaUrl(pathStr) {
    const G = getG();
    const raw = String(pathStr || "").trim();
    if (!raw) return "";
    if (/^https?:\/\//i.test(raw)) return raw;
    return G && typeof G.fileUrl === "function" ? G.fileUrl(raw) : raw;
  }

  function toast(msg, isErr) {
    const G = getG();
    if (G && typeof G.toast === "function") G.toast(msg, Boolean(isErr));
  }

  function formatDurationMMSS(sec) {
    let n = Number(sec || 0);
    if (!Number.isFinite(n) || n <= 0) return "";
    if (n > 7200) n = n / 1000;
    const totalSec = Math.max(1, Math.round(n));
    const mm = Math.floor(totalSec / 60);
    const ss = totalSec % 60;
    return `${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
  }

  function isMetricOnlyTitle(txt) {
    const s = String(txt || "").trim();
    if (!s) return true;
    return /^(?:花费|消耗|曝光|销量|销售额|GMV|播放|点赞)[:：\s]*[¥￥]?\s*[\d,.]+\s*(?:[-~～]\s*[\d,.]+)?\s*[万wWkK元+件单]*$/i.test(s);
  }

  async function copyTextReliable(txt) {
    const G = getG();
    const val = String(txt ?? "");
    if (G && typeof G.copyToClipboard === "function") {
      return await G.copyToClipboard(val);
    }
    try {
      await navigator.clipboard?.writeText(val);
      return true;
    } catch (_) {
      return false;
    }
  }

  function resolvePlatformMeta(platId) {
    let raw = String(platId || "").toLowerCase();
    if (raw === "jinniu" || raw === "kuaishou_shop") raw = "kuaishou_jinniu";
    if (raw === "wx_channels") raw = "wechat_channels";
    if (raw === "douyin_shop") raw = "douyin";
    if (raw === "chanmama_shop") raw = "chanmama";
    return (
      PLATFORMS.find((p) => p.id === raw || raw.includes(p.id) || raw.includes(p.short)) || {
        id: raw || "douyin",
        short: platId || "抖音榜单",
        tagClass: "",
        subBoards: [],
      }
    );
  }

  function isBadFallbackTitle(txt) {
    const s = String(txt || "").trim();
    if (!s) return true;
    if (/^\+\s*\d+\s*$/.test(s)) return true;
    if (/(抖音电商官网|抖音小店入驻|兴趣电商直播带货平台|巨量百应官网|巨量千川官网|磁力金牛官网|商家入驻)/i.test(s)) return true;
    return /(核心数据|视频概览|达人榜单|视频达人榜|短视频榜单|内容榜单)[-_—·|\s]*(抖音电商罗盘|抖店|电商罗盘)?$/i.test(s);
  }

  function normalizeItem(raw, idx) {
    const plat = resolvePlatformMeta(raw.platform || raw.platform_id || "buyin");
    const localPath = String(raw.local_video_path || raw.local_path || raw.video_path || "");
    const uncutPath = String(raw.uncut_output_path || raw.uncut_path || "");
    const fileMissing = Boolean(raw.local_file_missing) || (Boolean(localPath) && raw.downloaded === false);
    let status = "pending";
    if (uncutPath && !fileMissing) status = "uncut_done";
    else if (fileMissing) status = "file_missing";
    else if (raw.downloaded || localPath) status = "downloaded";

    const shopName = String(raw.author_or_shop || raw.shop_name || "精选带货店铺");
    let rawT = String(raw.title || "");
    if (isBadFallbackTitle(rawT)) {
      rawT = `${shopName !== "精选带货店铺" ? shopName : plat.short} · 爆款短视频 #${idx + 1}`;
    }
    let rawProdName = String(raw.product_name || "");
    if (isBadFallbackTitle(rawProdName)) rawProdName = "";

    return {
      id: String(raw.id || `rad_${Date.now()}_${idx}`),
      platform: plat.id,
      platform_label: String(raw.platform_label || plat.short),
      tag_cls: plat.tagClass || "",
      title: rawT || `爆款带货视频 #${idx + 1}`,
      shop_name: shopName,
      share_url: String(raw.share_url || raw.url || ""),
      video_url: String(raw.video_url || ""),
      decode_key: String(raw.decode_key || ""),
      cover: String(raw.cover_path || raw.cover_url || raw.cover || ""),
      cover_url: String(raw.cover_url || raw.cover || ""),
      cover_path: String(raw.cover_path || ""),
      duration: Number(raw.duration || 0),
      category: String(raw.category || ""),
      product_id: String(raw.product_id || ""),
      product_name: rawProdName,
      product_price: String(raw.product_price || ""),
      commission_rate: String(raw.commission_rate || ""),
      product_url: String(raw.product_url || ""),
      product_cover: String(raw.product_cover || ""),
      aweme_id: String(raw.aweme_id || ""),
      sales_text: String(raw.sales_or_cost || "--"),
      play_text: String(raw.play_text || "--"),
      likes_text: String(raw.likes || "--"),
      metrics_text: String(raw.metrics_text || ""),
      search_keyword: String(raw.search_keyword || ""),
      qc_risk_tags: Array.isArray(raw.qc_risk_tags) ? raw.qc_risk_tags : [],
      local_video_path: localPath,
      uncut_output_path: uncutPath,
      local_file_missing: fileMissing,
      status,
    };
  }

  function ensureStyles() {
    if (document.getElementById("sbRadarStyles")) return;
    const st = document.createElement("style");
    st.id = "sbRadarStyles";
    st.textContent = `
      .sbr-wrap { flex:1; display:flex; flex-direction:column; gap:10px; height:100%; min-height:0; overflow:hidden; }
      .sbr-box { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; padding:11px 14px; flex-shrink:0; }
      .sbr-box-fill { flex:1; min-height:0; display:flex; flex-direction:column; gap:10px; overflow:hidden; }
      .sbr-top-row { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding-bottom:9px; border-bottom:1px solid #F1F5F9; }
      .sbr-plat-tabs { display:flex; align-items:center; flex-wrap:wrap; gap:5px; }
      .sbr-plat-tab { height:29px; padding:0 10px; border-radius:7px; border:1px solid #E2E8F0; background:#F8FAFC; color:#334155; font-size:12px; font-weight:600; cursor:pointer; display:inline-flex; align-items:center; gap:5px; white-space:nowrap; }
      .sbr-plat-tab:hover { border-color:#93C5FD; color:#1D4ED8; background:#EFF6FF; }
      .sbr-plat-tab.is-active { background:#1E40AF; border-color:#1E40AF; color:#FFFFFF; }
      .sbr-dot { width:6px; height:6px; border-radius:50%; background:#94A3B8; display:inline-block; flex-shrink:0; }
      .sbr-dot.is-online { background:#10B981; }
      .sbr-online-tag { height:17px; padding:0 5px; border-radius:4px; font-size:10.5px; font-weight:700; display:inline-flex; align-items:center; gap:3px; line-height:1; white-space:nowrap; flex-shrink:0; }
      .sbr-online-tag.is-online { background:#ECFDF5; color:#059669; border:1px solid #6EE7B7; }
      .sbr-plat-tab.is-active .sbr-online-tag.is-online { background:#10B981; color:#FFFFFF; border-color:#34D399; }
      .sbr-online-tag.is-relogin { background:#FEF2F2; color:#DC2626; border:1px solid #FCA5A5; }
      .sbr-plat-tab.is-active .sbr-online-tag.is-relogin { background:#EF4444; color:#FFFFFF; border-color:#FCA5A5; }
      .sbr-filter-row { display:flex; align-items:center; flex-wrap:wrap; gap:7px; padding-top:9px; }
      .sbr-field { display:inline-flex; align-items:center; gap:5px; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:7px; padding:0 8px; height:31px; font-size:11.5px; color:#475569; }
      .sbr-field select, .sbr-field input { border:none; background:transparent; outline:none; font-size:12px; color:#0F172A; font-weight:600; min-width:84px; }
      .sbr-field input { font-weight:500; min-width:150px; }
      .sbr-action-head { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding-bottom:8px; border-bottom:1px solid #F1F5F9; }
      .sbr-split { flex:1; min-height:0; display:grid; grid-template-columns:minmax(320px, 42%) minmax(0, 58%); gap:12px; overflow:hidden; }
      @media (max-width: 1040px) { .sbr-split { grid-template-columns:1fr; overflow-y:auto; } }
      .sbr-pane { flex:1; border:1px solid #E2E8F0; border-radius:9px; background:#FFFFFF; display:flex; flex-direction:column; min-width:0; min-height:0; overflow:hidden; }
      .sbr-pane-hd { flex-shrink:0; padding:8px 11px; background:#F8FAFC; border-bottom:1px solid #E2E8F0; display:flex; align-items:center; justify-content:space-between; gap:8px; font-size:12px; font-weight:700; color:#1E293B; }
      .sbr-scroll { flex:1; min-height:0; overflow-y:scroll; overflow-x:hidden; overscroll-behavior:contain; }
      .sbr-prod-row { display:grid; grid-template-columns:22px 26px minmax(0,1fr) auto auto; align-items:start; gap:7px; padding:9px 10px; border-bottom:1px solid #F1F5F9; cursor:pointer; font-size:12px; }
      .sbr-prod-row:hover { background:#F8FAFC; }
      .sbr-prod-row.is-active { background:#EFF6FF; border-left:3px solid #2563EB; }
      .sbr-prod-row .sbr-grp-chk { margin-top:4px; }
      .sbr-rank-num { font-weight:800; color:#1E293B; font-size:13px; text-align:center; padding-top:1px; }
      .sbr-prod-main { display:flex; align-items:flex-start; gap:8px; min-width:0; overflow:hidden; }
      .sbr-prod-thumb { width:42px; height:42px; border-radius:6px; background:#F1F5F9; border:1px solid #E2E8F0; object-fit:cover; flex-shrink:0; }
      .sbr-prod-title { font-weight:700; color:#0F172A; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
      .sbr-prod-meta-line { font-size:11px; color:#64748B; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; margin-top:2px; }
      .sbr-prod-links { display:flex; align-items:center; flex-wrap:wrap; gap:2px 8px; margin-top:3px; min-width:0; }
      .sbr-mini-link { border:none; background:none; padding:0; color:#2563EB; font-size:11px; font-weight:600; cursor:pointer; white-space:nowrap; flex-shrink:0; line-height:1.45; }
      .sbr-mini-link:hover { text-decoration:underline; color:#1D4ED8; }
      .sbr-prod-metric-col { font-weight:700; color:#0F172A; font-size:11.5px; text-align:right; white-space:nowrap; padding-top:2px; font-variant-numeric:tabular-nums; }
      .sbr-prod-cnt-col { text-align:right; color:#2563EB; font-weight:700; font-size:11.5px; white-space:nowrap; padding-top:2px; min-width:34px; font-variant-numeric:tabular-nums; }
      .sbr-tiles { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:8px; padding:8px 11px; border-bottom:1px solid #F1F5F9; background:#FAFBFD; }
      .sbr-tile { padding:6px 9px; border-radius:7px; background:#FFFFFF; border:1px solid #E2E8F0; min-width:0; overflow:hidden; }
      .sbr-tile small { display:block; font-size:10.5px; color:#64748B; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
      .sbr-tile strong { display:block; font-size:12.5px; color:#0F172A; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
      .sbr-vid-card { display:flex; align-items:flex-start; gap:10px; padding:10px 11px; border-bottom:1px solid #F1F5F9; transition:background 0.15s ease, border-color 0.15s ease; }
      .sbr-vid-card .sbr-chk { margin-top:6px; flex-shrink:0; }
      .sbr-vid-content { flex:1; min-width:0; display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:7px 12px; }
      .sbr-split .sbr-vid-content { flex-direction:column; align-items:stretch; gap:7px; }
      .sbr-split .sbr-vid-ops { justify-content:flex-start; padding-top:6px; border-top:1px dashed #E2E8F0; }
      .sbr-vid-card:hover { background:#F8FAFC; }
      .sbr-vid-card.is-downloaded { background:linear-gradient(90deg, #ECFDF5 0%, #F7FEE7 22%, #FFFFFF 58%); border-left:4px solid #10B981; border-bottom-color:#D1FAE5; }
      .sbr-vid-card.is-downloaded:hover { background:linear-gradient(90deg, #D1FAE5 0%, #ECFDF5 28%, #F8FAFC 70%); }
      .sbr-vid-card.is-file-missing { background:linear-gradient(90deg, #FEF2F2 0%, #FFF7ED 25%, #FFFFFF 60%); border-left:4px solid #EF4444; border-bottom-color:#FECACA; }
      .sbr-dl-pill { display:inline-flex; align-items:center; gap:3px; padding:1px 7px; border-radius:4px; font-size:11px; font-weight:700; }
      .sbr-dl-pill.is-ok { background:#D1FAE5; color:#047857; border:1px solid #6EE7B7; }
      .sbr-dl-pill.is-missing { background:#FEE2E2; color:#B91C1C; border:1px solid #FCA5A5; }
      .sbr-btn-dl-ok { background:#10B981 !important; border-color:#059669 !important; color:#FFFFFF !important; font-weight:700 !important; box-shadow:0 1px 4px rgba(16,185,129,0.28); }
      .sbr-btn-dl-ok:hover { background:#059669 !important; border-color:#047857 !important; }
      .sbr-btn-dl-folder { background:#ECFDF5 !important; border-color:#6EE7B7 !important; color:#047857 !important; font-weight:700 !important; padding:0 7px !important; }
      .sbr-btn-dl-folder:hover { background:#D1FAE5 !important; }
      .sbr-btn-dl-missing { background:#FEF2F2 !important; border:1.5px solid #EF4444 !important; color:#DC2626 !important; font-weight:700 !important; box-shadow:0 1px 4px rgba(239,68,68,0.18); }
      .sbr-btn-dl-missing:hover { background:#FEE2E2 !important; color:#B91C1C !important; }
      .sbr-cover-btn { width:54px; height:86px; border-radius:6px; background:#0F172A; border:1px solid #CBD5E1; overflow:hidden; position:relative; flex-shrink:0; cursor:pointer; padding:0; }
      .sbr-cover-btn img { width:100%; height:100%; object-fit:cover; display:block; }
      .sbr-play-badge { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; background:rgba(15,23,42,0.28); color:#FFFFFF; font-size:15px; font-weight:700; }
      .sbr-cover-btn:hover .sbr-play-badge { background:rgba(37,99,235,0.52); }
      .sbr-dur-tag { position:absolute; right:2px; bottom:2px; padding:1px 4px; border-radius:3px; background:rgba(15,23,42,0.88); color:#FFFFFF; font-size:10px; font-weight:700; font-variant-numeric:tabular-nums; }
      .sbr-dur-tag.is-known { background:rgba(15,23,42,0.92); border:1px solid rgba(56,189,248,0.6); color:#F8FAFC; }
      .sbr-vid-body { flex:1 1 280px; min-width:220px; }
      .sbr-split .sbr-vid-body { flex:0 0 auto; min-width:0; width:100%; }
      .sbr-vid-title { font-size:12.5px; font-weight:700; color:#0F172A; line-height:1.4; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; word-break:break-word; }
      .sbr-vid-meta { display:flex; align-items:center; flex-wrap:wrap; gap:5px 7px; margin-top:4px; font-size:11px; color:#475569; }
      .sbr-vid-meta .card-tag, .sbr-dl-pill { white-space:nowrap; flex-shrink:0; }
      .sbr-risk-pill { padding:1px 6px; border-radius:4px; background:#FEF2F2; border:1px solid #FECACA; color:#B91C1C; font-size:10.5px; font-weight:600; white-space:nowrap; }
      .sbr-vid-ops { display:flex; align-items:center; flex-wrap:wrap; gap:5px; flex:0 1 auto; justify-content:flex-end; }
      .sbr-empty { padding:38px 20px; text-align:center; color:#64748B; font-size:12.5px; line-height:1.7; }
    `;
    document.head.appendChild(st);
  }

  function getFilteredItems() {
    const kw = ruState.searchKeyword.trim().toLowerCase();
    const cat = ruState.category === "全部" ? "" : ruState.category.trim();
    ruState.kwFallbackAll = false;
    const platFiltered = ruState.items.filter((it) => {
      if (ruState.activePlatform !== "all" && it.platform !== ruState.activePlatform) return false;
      if (cat && it.category && !it.category.includes(cat) && !it.title.includes(cat)) return false;
      return true;
    });
    if (!kw) return platFiltered;
    const exact = platFiltered.filter((it) => {
      const hay = `${it.title} ${it.shop_name} ${it.product_name} ${it.platform_label} ${it.metrics_text} ${it.search_keyword || ""}`.toLowerCase();
      return hay.includes(kw);
    });
    if (exact.length > 0) return exact;
    if (platFiltered.length > 0 && platFiltered.every((it) => isMetricOnlyTitle(it.title))) {
      ruState.kwFallbackAll = true;
      return platFiltered;
    }
    return exact;
  }

  function buildProductGroups(list) {
    const map = new Map();
    const shopCounts = new Map();
    list.forEach((it) => {
      if (it.shop_name && it.shop_name !== "精选带货店铺") {
        const sk = `${it.shop_name}|${it.platform}`;
        shopCounts.set(sk, (shopCounts.get(sk) || 0) + 1);
      }
    });

    list.forEach((it) => {
      const cleanT = it.title.replace(/#[^\s#]+/g, "").trim();
      const hasMultiSameShop = it.shop_name && it.shop_name !== "精选带货店铺" && (shopCounts.get(`${it.shop_name}|${it.platform}`) || 0) >= 2;
      let pName = it.product_name || "";
      let key = "";
      if (it.product_id) {
        pName = pName || cleanT.slice(0, 26) || it.shop_name || "爆款带货商品";
        key = `pid:${it.product_id}`;
      } else if (pName) {
        key = `pn:${pName.slice(0, 22)}|${it.platform}`;
      } else if (hasMultiSameShop) {
        pName = it.shop_name;
        key = `shop:${it.shop_name}|${it.platform}`;
      } else {
        pName = cleanT.slice(0, 26) || it.shop_name || "爆款带货商品";
        key = `vid:${it.id}`;
      }
      if (!map.has(key)) {
        map.set(key, {
          key,
          product_id: it.product_id,
          platform_id: it.platform,
          first_video_id: it.id,
          name: pName,
          price: it.product_price,
          shop_name: it.shop_name,
          platform_label: it.platform_label,
          cover: resolveItemCoverSrc(it) || it.product_cover || it.cover,
          sales_text: it.sales_text !== "--" ? it.sales_text : (it.metrics_text || "--"),
          videos: [],
        });
      }
      const g = map.get(key);
      g.videos.push(it);
      if (!g.cover) g.cover = resolveItemCoverSrc(it) || it.cover;
      if ((g.sales_text === "--" || !g.sales_text) && it.sales_text !== "--") g.sales_text = it.sales_text;
    });
    return Array.from(map.values()).sort((a, b) => b.videos.length - a.videos.length);
  }

  function getActiveQueryPlatformObj() {
    const targetId = ruState.activePlatform === "all" ? ruState.queryPlatform : ruState.activePlatform;
    return PLATFORMS.find((p) => p.id === targetId) || PLATFORMS[2];
  }

  function getPlatformSession(pid) {
    return ruState.sessions.find((x) => x.platform_id === pid) || null;
  }

  function isPlatformOnline(pid) {
    const s = getPlatformSession(pid);
    return Boolean(s && s.online && !s.need_relogin);
  }

  function isPlatformNeedRelogin(pid) {
    const s = getPlatformSession(pid);
    return Boolean(s && s.need_relogin);
  }

  async function openPlatformLoginWindow(platId) {
    const G = getG();
    if (!G) return;
    const pObj = PLATFORMS.find((x) => x.id === platId) || getActiveQueryPlatformObj();
    const sb = (pObj.subBoards || [])[0];
    const targetUrl = (sb && sb.url) || pObj.rankUrl || pObj.url;
    try {
      if (ruState.preferredBrowser === "builtin") {
        await G.rpc("radar_browser_open", { platform_id: pObj.id, url: targetUrl, show_window: true, force_navigate: false });
        toast(`已弹出内置常驻窗口【${pObj.short}】，扫码登录后标签会自动变为绿色「在线」`);
      } else {
        await G.rpc("radar_launch_system_browser", { platform_id: pObj.id, url: targetUrl, preferred_browser: ruState.preferredBrowser });
        toast(`已在专窗打开【${pObj.short}】，完成扫码登录后自动保持常驻「在线」`);
      }
      setTimeout(() => refreshSessions().then(() => renderInPlace()), 1500);
    } catch (err) {
      toast(`打开登录窗口失败：${err.message || err}`, true);
    }
  }

  function promptPlatformRelogin(platId, reasonMsg = "") {
    const G = getG();
    if (!G || typeof G.openModal !== "function") {
      openPlatformLoginWindow(platId);
      return;
    }
    const pObj = PLATFORMS.find((x) => x.id === platId) || getActiveQueryPlatformObj();
    const sess = getPlatformSession(pObj.id);
    if (sess) {
      sess.online = false;
      sess.need_relogin = true;
    }
    renderInPlace();
    const cleanReason = String(reasonMsg || "")
      .replace(/^\[NEED_LOGIN:[^\]]+\]\s*/i, "")
      .trim() || `当前【${pObj.short}】尚未登录或登录态已过期，无法直接拉取最新爆款流。`;
    const browserRec = ruState.availableBrowsers.find((b) => b.id === ruState.preferredBrowser);
    const bName = (browserRec && browserRec.name) || (ruState.preferredBrowser === "builtin" ? "内置多标签常驻浏览器" : "专窗浏览器");

    G.openModal({
      title: `需要重新登录 · ${pObj.short}`,
      width: "480px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:11px; font-size:12.5px; line-height:1.6; color:#1E293B;">
          <div style="padding:10px 12px; border-radius:8px; background:#FEF2F2; border:1px solid #FECACA; color:#991B1B; font-weight:700;">
             ${esc(cleanReason)}
          </div>
          <div style="color:#475569;">
            点击下方按钮将在 <strong>${esc(bName)}</strong> 中打开【${esc(pObj.short)}】登录页。扫码登录一次后，Cookie 永久保存在本机专窗目录，顶部平台标签会自动亮起绿色 <span style="display:inline-block; padding:1px 6px; border-radius:4px; background:#ECFDF5; color:#059669; border:1px solid #6EE7B7; font-weight:700; font-size:11px;">在线</span> 标识。
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">稍后</button>
        <button type="button" class="btn btn-primary" id="sbrModalBtnReloginNow">立即打开【${esc(pObj.short)}】重新登录</button>
      `,
      onMount(_bEl, fEl) {
        const okBtn = fEl.querySelector("#sbrModalBtnReloginNow");
        if (okBtn) {
          okBtn.onclick = async () => {
            G.closeModal();
            await openPlatformLoginWindow(pObj.id);
          };
        }
      },
    });
  }

  function isNeedLoginError(err) {
    const msg = String((err && err.message) || err || "");
    return /NEED_LOGIN|未登录|尚未扫码登录|登录态已过期|登录已失效|重新扫码登录/i.test(msg);
  }

  let _embedWatchersInstalled = false;
  let _embedResizeObs = null;
  let _lastSentVis = null;

  function isRadarEmbeddedModeActive() {
    const panel = document.getElementById("panel-radar_uncut");
    if (!panel || !panel.classList.contains("is-active")) return false;
    const modeStage = document.getElementById("modeStage");
    if (modeStage && (modeStage.hidden || modeStage.style.display === "none")) return false;
    if (window.GuaWizard && window.GuaWizard.state && window.GuaWizard.state.uiView === "wizard") return false;
    const SJ = window.GuaShenjiTools;
    if (SJ && SJ.state && SJ.state.radarSubTab && SJ.state.radarSubTab !== "embedded_browser" && SJ.state.radarSubTab !== "ranking") {
      return false;
    }
    return panel.offsetWidth >= 80 && panel.offsetHeight >= 80;
  }

  function isEmbeddedSlotCurrentlyOnScreen() {
    if (!isRadarEmbeddedModeActive()) return false;
    const modal = document.getElementById("modalBackdrop");
    if (modal && !modal.hidden && modal.style.display !== "none" && modal.offsetWidth > 0) return false;
    const licGate = document.getElementById("licenseGateOverlay");
    if (licGate && !licGate.hidden && licGate.style.display !== "none" && licGate.offsetWidth > 0) return false;
    const slot = document.getElementById("sbrEmbeddedEdgeSlot");
    return Boolean(slot && slot.offsetWidth >= 120 && slot.offsetHeight >= 120);
  }

  function syncEmbeddedVisibilityGuard(forceVis) {
    const G = getG();
    if (!G) return;
    const vis = typeof forceVis === "boolean" ? forceVis : isEmbeddedSlotCurrentlyOnScreen();
    if (!vis) {
      if (_lastSentVis === false) return;
      _lastSentVis = false;
      G.rpc("radar_embed_set_visible", { visible: false }, { silent: true }).catch(() => {});
      return;
    }
    _lastSentVis = true;
    syncEmbeddedSlotRectNow();
  }

  function syncEmbeddedSlotRectNow() {
    const G = getG();
    const slot = document.getElementById("sbrEmbeddedEdgeSlot");
    if (!G || !slot) return;
    const vis = isEmbeddedSlotCurrentlyOnScreen();
    const r = slot.getBoundingClientRect();
    G.rpc(
      "radar_embed_sync_rect",
      {
        left: r.left,
        top: r.top,
        width: r.width,
        height: r.height,
        viewport_width: window.innerWidth,
        viewport_height: window.innerHeight,
        visible: vis,
      },
      { silent: true }
    )
      .then((st) => {
        if (!st || !st.ok) return;
        const nextTabs = Array.isArray(st.open_tabs) ? st.open_tabs : [];
        const prevSig = (ruState.embedOpenTabs || []).map((t) => `${t.platform_id}:${t.mode}`).join("|");
        const nextSig = nextTabs.map((t) => `${t.platform_id}:${t.mode}`).join("|");
        if (prevSig !== nextSig || (st.mode && st.mode !== ruState.embedMode)) {
          ruState.embedOpenTabs = nextTabs;
          if (st.mode) ruState.embedMode = st.mode;
          render();
        }
      })
      .catch(() => {});
  }

  function installEmbeddedGlobalWatchers() {
    if (_embedWatchersInstalled) return;
    _embedWatchersInstalled = true;
    window.addEventListener("resize", () => {
      if (isEmbeddedSlotCurrentlyOnScreen()) syncEmbeddedSlotRectNow();
    });
    const obs = new MutationObserver(() => {
      syncEmbeddedVisibilityGuard();
      if (
        isRadarEmbeddedModeActive() &&
        !ruState.embedOpening &&
        !(ruState.embedOpenTabs || []).some((o) => o.platform_id === ruState.embedActivePlat) &&
        !ruState.embedManuallyClosedPlats.has(ruState.embedActivePlat) &&
        !ruState.embedFailedPlats.has(ruState.embedActivePlat)
      ) {
        render();
      }
    });
    const panel = document.getElementById("panel-radar_uncut");
    if (panel) obs.observe(panel, { attributes: true, attributeFilter: ["class", "hidden", "style"] });
    const modeStage = document.getElementById("modeStage");
    if (modeStage) obs.observe(modeStage, { attributes: true, attributeFilter: ["class", "hidden", "style"] });
    const wizStage = document.getElementById("wizardStage");
    if (wizStage) obs.observe(wizStage, { attributes: true, attributeFilter: ["class", "hidden", "style"] });
    const modal = document.getElementById("modalBackdrop");
    if (modal) obs.observe(modal, { attributes: true, attributeFilter: ["class", "hidden", "style"] });
    const licGate = document.getElementById("licenseGateOverlay");
    if (licGate) obs.observe(licGate, { attributes: true, attributeFilter: ["class", "hidden", "style"] });
    const shell = document.getElementById("appShell");
    if (shell) {
      obs.observe(shell, { attributes: true, attributeFilter: ["class"] });
      shell.addEventListener("transitionend", () => {
        if (isEmbeddedSlotCurrentlyOnScreen()) syncEmbeddedSlotRectNow();
      });
    }
  }

  async function openOrSwitchEmbeddedTab(platId, url, forceNavigate) {
    const G = getG();
    if (!G) return;
    const targetPlat = platId || ruState.embedActivePlat || "compass";
    if (ruState.embedOpening && ruState.embedOpeningPlat === targetPlat && !forceNavigate) return;
    ruState.embedManuallyClosedPlats.delete(targetPlat);
    ruState.embedFailedPlats.delete(targetPlat);
    ruState.embedActivePlat = targetPlat;
    ruState.embedOpening = true;
    ruState.embedOpeningPlat = targetPlat;
    render();
    syncEmbeddedSlotRectNow();
    try {
      const st = await G.rpc(
        "radar_embed_open",
        {
          platform_id: targetPlat,
          url: url || "",
          force_navigate: Boolean(forceNavigate),
        },
        { silent: true }
      );
      if (st && st.ok) {
        ruState.embedMode = st.mode || "embedded";
        ruState.embedOpenTabs = Array.isArray(st.open_tabs) ? st.open_tabs : [];
        ruState.embedExtensionDir = st.extension_dir || ruState.embedExtensionDir;
      }
    } catch (err) {
      ruState.embedFailedPlats.add(targetPlat);
      toast(`启动内嵌浏览器失败：${err.message || err}`, true);
    } finally {
      ruState.embedOpening = false;
      ruState.embedOpeningPlat = "";
      render();
      setTimeout(() => syncEmbeddedVisibilityGuard(), 40);
    }
  }

  async function openMv3ExtensionGuideModal() {
    const G = getG();
    if (!G) return;
    syncEmbeddedVisibilityGuard(false);
    let extDir = ruState.embedExtensionDir || "D:\\视频\\瓜瓜带货大师\\extensions\\guashop-helper";
    try {
      const info = await G.rpc("radar_workspace_command", { command: "get_extension_info" }, { silent: true });
      if (info && info.extension_dir) extDir = info.extension_dir;
    } catch (_) {}
    G.openModal({
      title: "外置浏览器零风控同步插件包（Manifest V3 · 外部浏览器直推一刀不剪 & 1:1 复刻）",
      width: "580px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px; font-size:12.5px; line-height:1.65; color:#1E293B;">
          <div style="padding:10px 12px; border-radius:8px; background:#ECFDF5; border:1px solid #A7F3D0; color:#065F46; font-weight:700;">
             标准 Manifest V3 隔离环境插件已就绪（外部浏览器直连软件 · 一键送入一刀不剪 / 1:1 爆款复刻）
          </div>
          <div><strong>• 内嵌模式无需安装：</strong>在本软件「 内嵌罗盘·百应浏览器」中打开平台，系统已自动挂载同款插件，无需任何中间视频库中转！</div>
          <div><strong>• 外部日常 Edge / Chrome 浏览器安装与直推步骤（仅需 10 秒）：</strong></div>
          <div style="padding:9px 12px; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; font-size:12px;">
            1. 在外部 Edge 地址栏输入 <code>edge://extensions</code>（Chrome 输入 <code>chrome://extensions</code>）回车；<br>
            2. 开启「<strong>开发人员模式</strong>」，点击「<strong>加载解压缩的扩展</strong>」，选择下方目录：<br>
            <code style="display:block; margin:5px 0 6px; padding:5px 8px; background:#EFF6FF; border:1px solid #BFDBFE; border-radius:5px; color:#1D4ED8; font-weight:700; word-break:break-all;">${esc(extDir)}</code>
            3. 在外部浏览器打开抖音 / 罗盘 / 百应 / 千川 / 蝉妈妈 / 快手时，右下角自动悬浮：<br>
            &nbsp;&nbsp;• 点 <strong>「当前视频 / 一刀不剪」</strong> 或 <strong>「当前视频 / 1:1复刻」</strong> 即刻把当前播放视频源传回本软件；<br>
            &nbsp;&nbsp;• 点 <strong>「读取本页列表」</strong> 即可自由勾选多条视频批量直推一刀不剪或 1:1 复刻！
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" id="sbrExtCopyDirBtn">复制插件目录路径</button>
        <button type="button" class="btn btn-soft-blue" id="sbrExtOpenDirBtn">打开插件文件夹</button>
        <button type="button" class="btn btn-primary" data-close-modal="1">完成</button>
      `,
      onMount(_b, fEl) {
        const cBtn = fEl.querySelector("#sbrExtCopyDirBtn");
        const oBtn = fEl.querySelector("#sbrExtOpenDirBtn");
        if (cBtn) {
          cBtn.onclick = async () => {
            await copyTextReliable(extDir);
            toast("已复制插件文件夹路径，可在 edge://extensions 直接粘贴加载");
          };
        }
        if (oBtn) {
          oBtn.onclick = () => {
            G.rpc("open_folder", { path: extDir }, { silent: true }).catch(() => {});
          };
        }
      },
    });
  }

  function renderEmbeddedBrowserWorkspace(host, subTabHeaderHtml, SJ) {
    installEmbeddedGlobalWatchers();
    const G = getG();
    const EMBED_TABS = [
      { id: "compass", label: "抖音罗盘", openBtn: "打开罗盘", subBoards: (PLATFORMS.find((p) => p.id === "compass") || {}).subBoards || [] },
      { id: "buyin", label: "百应罗盘", openBtn: "打开百应", subBoards: (PLATFORMS.find((p) => p.id === "buyin") || {}).subBoards || [] },
      { id: "chanmama", label: "蝉妈妈榜单", openBtn: "打开蝉妈妈", subBoards: (PLATFORMS.find((p) => p.id === "chanmama") || {}).subBoards || [] },
      { id: "qianchuan", label: "巨量千川", openBtn: "打开千川", subBoards: (PLATFORMS.find((p) => p.id === "qianchuan") || {}).subBoards || [] },
      { id: "kuaishou_jinniu", label: "快手金牛", openBtn: "打开金牛", subBoards: (PLATFORMS.find((p) => p.id === "kuaishou_jinniu") || {}).subBoards || [] },
      { id: "wechat_channels", label: "微信视频号", openBtn: "打开视频号", subBoards: (PLATFORMS.find((p) => p.id === "wechat_channels") || {}).subBoards || [] },
    ];
    const curTab = EMBED_TABS.find((t) => t.id === ruState.embedActivePlat) || EMBED_TABS[0];
    const openedRec = (ruState.embedOpenTabs || []).find((t) => t.platform_id === curTab.id) || null;
    const isOpened = Boolean(openedRec);
    const isStandalone = ruState.embedMode === "standalone" || (openedRec && openedRec.mode === "standalone");
    const panelIsActive = isRadarEmbeddedModeActive();
    const savedQuickUrl = ruState.embedQuickUrlByPlat[curTab.id] || ((curTab.subBoards[0] && curTab.subBoards[0].url) || "");
    const shouldAutoBoot =
      panelIsActive &&
      !isOpened &&
      !ruState.embedOpening &&
      !ruState.embedManuallyClosedPlats.has(curTab.id) &&
      !ruState.embedFailedPlats.has(curTab.id);
    const isBootingNow = ruState.embedOpening || shouldAutoBoot;

    host.innerHTML = `
      <div class="sbr-wrap" style="height:100%; display:flex; flex-direction:column; gap:8px;">
        ${subTabHeaderHtml}
        <div class="sbr-box" style="padding:8px 12px; display:flex; flex-direction:column; gap:8px;">
          <!-- Row 1: 图2 同款多平台浏览器标签栏 -->
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; border-bottom:1px solid #F1F5F9; padding-bottom:7px;">
            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              ${EMBED_TABS.map((t) => {
                const isAct = t.id === curTab.id;
                const hasLive = (ruState.embedOpenTabs || []).some((o) => o.platform_id === t.id);
                return `
                  <div style="display:inline-flex; align-items:center; border-radius:7px; border:1px solid ${isAct ? "#3B82F6" : "#CBD5E1"}; background:${isAct ? "#EFF6FF" : "#F8FAFC"}; padding:2px 8px 2px 10px; gap:6px;">
                    <button type="button" data-emb-tab="${esc(t.id)}" style="border:none; background:transparent; padding:2px 0; font-size:12.5px; font-weight:${isAct ? "700" : "600"}; color:${isAct ? "#1D4ED8" : "#334155"}; cursor:pointer; display:inline-flex; align-items:center; gap:5px;">
                      <span style="width:7px; height:7px; border-radius:50%; background:${hasLive ? "#10B981" : "#CBD5E1"};"></span>
                      <span>${esc(t.label)}</span>
                    </button>
                    ${hasLive ? `<button type="button" data-emb-close="${esc(t.id)}" title="关闭该标签" style="border:none; background:transparent; color:#94A3B8; font-size:14px; line-height:1; cursor:pointer; padding:0 2px;">×</button>` : ""}
                  </div>
                `;
              }).join("")}
            </div>
            <div style="display:flex; align-items:center; gap:6px;">
              <span style="font-size:11.5px; color:#64748B;">快捷榜单直达：</span>
              <select id="sbrEmbQuickUrlSel" class="ctrl-select" style="height:28px; font-size:12px; max-width:260px;">
                ${curTab.subBoards.map((sb) => `<option value="${esc(sb.url)}" ${sb.url === savedQuickUrl ? "selected" : ""}>${esc(sb.label)}</option>`).join("")}
              </select>
              <button type="button" class="btn btn-xs" id="sbrEmbBtnGoSub">跳转</button>
            </div>
          </div>

          <!-- Row 2: 图2 同款插件控制栏 -->
          <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
            <div style="display:flex; align-items:baseline; gap:8px; min-width:0;">
              <span style="width:8px; height:8px; border-radius:50%; background:${isOpened ? "#10B981" : "#94A3B8"}; display:inline-block;"></span>
              <strong style="font-size:14px; color:#0F172A;">${esc(curTab.label)}</strong>
              <span style="font-size:12px; color:#64748B;">${esc(curTab.label)}直接嵌在界面里用，真 Edge 原生内核零风控，登录态存在本机；换新版不用重新登录。</span>
            </div>
            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <span style="padding:3px 9px; border-radius:6px; font-size:11.5px; font-weight:700; background:${isOpened ? "#ECFDF5" : isBootingNow ? "#EFF6FF" : "#F1F5F9"}; color:${isOpened ? "#059669" : isBootingNow ? "#1D4ED8" : "#64748B"}; border:1px solid ${isOpened ? "#A7F3D0" : isBootingNow ? "#BFDBFE" : "#E2E8F0"};">
                ${isOpened ? (isStandalone ? "独立窗口 · 插件就绪" : "已嵌入 · 插件就绪") : isBootingNow ? "正在自动启动..." : "已关闭"}
              </span>
              <button type="button" class="btn btn-sm btn-primary" id="sbrEmbBtnOpen" ${ruState.embedOpening ? "disabled" : ""}>
                ${ruState.embedOpening ? "正在启动..." : esc(curTab.openBtn)}
              </button>
              <button type="button" class="btn btn-sm" id="sbrEmbBtnNavBack" title="在内嵌浏览器中后退到上一页" ${!isOpened ? "disabled" : ""}>后退</button>
              <button type="button" class="btn btn-sm" id="sbrEmbBtnNavReload" title="刷新当前内嵌网页" ${!isOpened ? "disabled" : ""}>刷新</button>
              <button type="button" class="btn btn-sm" id="sbrEmbBtnHarvestLinks" title="一键复制当前页全部视频链接并弹出视频复制列表">采集链接</button>
              <button type="button" class="btn btn-sm btn-soft-blue" id="sbrEmbBtnReadPage" title="读取当前页榜单商品与关联短视频，弹出「视频复制列表」自由勾选填入一刀不剪">读取当前页</button>
              <button type="button" class="btn btn-sm" id="sbrEmbBtnReinject" title="重新扫描挂载行内「复制链接 / 复制ID / 复制标题」与「透视查看」">补注插件</button>
              <button type="button" class="btn btn-sm" id="sbrEmbBtnReposition" title="重新对齐内嵌浏览器窗口大小与位置">重新定位</button>
              <button type="button" class="btn btn-sm" id="sbrEmbBtnToggleMode">
                ${isStandalone ? "吸回内嵌" : "独立窗口"}
              </button>
              <button type="button" class="btn btn-sm" id="sbrEmbBtnClose">关闭</button>
            </div>
          </div>
        </div>

        <!-- Viewport Container where Real Win32 Edge HWND is parented -->
        <div id="sbrEmbeddedEdgeSlot" class="sbr-box" style="flex:1; min-height:520px; position:relative; display:flex; align-items:center; justify-content:center; background:#F8FAFC; overflow:hidden;">
          ${!isOpened ? (isBootingNow ? `
            <div style="text-align:center; max-width:520px; padding:28px;">
              <div style="font-size:16px; font-weight:800; color:#1D4ED8; margin-bottom:8px;">正在自动启动并嵌入【${esc(curTab.label)}】...</div>
              <div style="font-size:12.5px; color:#475569; line-height:1.7;">
                正在唤起本机真实 Microsoft Edge 内核并自动挂载零风控数据插件（登录态永久保存在本机，无需手动点击启动）...
              </div>
            </div>
          ` : `
            <div style="text-align:center; max-width:520px; padding:28px;">
              <div style="font-size:16px; font-weight:800; color:#0F172A; margin-bottom:8px;">真 Edge 原生内核内嵌工作台 · ${esc(curTab.label)}</div>
              <div style="font-size:12.5px; color:#475569; line-height:1.7; margin-bottom:16px;">
                • <strong>独立本机浏览器环境：</strong>直接调用本机 Microsoft Edge 独立配置目录，登录状态保存在本地，支持网页视频直接播放；<br>
                • <strong>按需手动读取：</strong>浏览选品零打扰，看中哪页点顶栏 <strong>「读取当前页」</strong> 即弹出商品分组视频复制列表，行内点 <strong>「透视查看」</strong> 秒开近 30 天商品决策页四栏数据！
              </div>
              <button type="button" class="btn btn-primary" id="sbrEmbHeroOpenBtn" style="height:38px; padding:0 24px; font-size:13.5px; font-weight:700;">
                重新嵌入打开【${esc(curTab.label)}】
              </button>
            </div>
          `) : isStandalone ? `
            <div style="text-align:center; max-width:460px; padding:24px;">
              <div style="font-size:15px; font-weight:700; color:#0F172A; margin-bottom:6px;">【${esc(curTab.label)}】当前正在独立窗口中运行</div>
              <div style="font-size:12.5px; color:#64748B; margin-bottom:14px;">独立窗口右下角已自动挂载「瓜瓜数据插件 · 读取当前页」胶囊；点击下方按钮可随时吸回主界面内嵌显示。</div>
              <button type="button" class="btn btn-primary" id="sbrEmbHeroReembedBtn">吸回当前内嵌界面</button>
            </div>
          ` : `
            <div style="font-size:12px; color:#94A3B8;">正在对齐【${esc(curTab.label)}】内嵌浏览器画面（如移动过显示器可点右上角「重新定位」）...</div>
          `}
        </div>
      </div>
    `;

    // Sub-tab switchers
    host.querySelectorAll("[data-sbr-subtab]").forEach((b) => {
      b.onclick = async () => {
        if (!SJ) return;
        const nextTab = b.dataset.sbrSubtab;
        SJ.state.radarSubTab = nextTab;
        if (nextTab !== "embedded_browser") syncEmbeddedVisibilityGuard(false);
        if (nextTab === "self_picks") await SJ.refreshSelfPicks();
        if (nextTab === "roi_calc") await SJ.computeRoiLive();
        render();
      };
    });
    const extTopBtn = host.querySelector("#sbrBtnExtGuideTop");
    if (extTopBtn) extTopBtn.onclick = openMv3ExtensionGuideModal;

    host.querySelectorAll("[data-emb-tab]").forEach((b) => {
      b.onclick = async () => {
        const pid = b.dataset.embTab;
        ruState.embedManuallyClosedPlats.delete(pid);
        ruState.embedFailedPlats.delete(pid);
        await openOrSwitchEmbeddedTab(pid, "", false);
      };
    });
    host.querySelectorAll("[data-emb-close]").forEach((b) => {
      b.onclick = async (e) => {
        e.stopPropagation();
        const pid = b.dataset.embClose;
        ruState.embedManuallyClosedPlats.add(pid);
        if (!G) return;
        const st = await G.rpc("radar_embed_close_tab", { platform_id: pid });
        if (st && st.ok) {
          ruState.embedOpenTabs = st.open_tabs || [];
          ruState.embedActivePlat = st.active_platform || ruState.embedActivePlat;
        }
        render();
      };
    });

    const doOpen = () => openOrSwitchEmbeddedTab(curTab.id, "", false);
    const btnOpen = host.querySelector("#sbrEmbBtnOpen");
    if (btnOpen) btnOpen.onclick = doOpen;
    const btnHeroOpen = host.querySelector("#sbrEmbHeroOpenBtn");
    if (btnHeroOpen) btnHeroOpen.onclick = doOpen;

    const quickSel = host.querySelector("#sbrEmbQuickUrlSel");
    if (quickSel) {
      quickSel.onchange = () => {
        ruState.embedQuickUrlByPlat[curTab.id] = quickSel.value;
      };
    }
    const btnGoSub = host.querySelector("#sbrEmbBtnGoSub");
    if (btnGoSub) {
      btnGoSub.onclick = async () => {
        const sel = host.querySelector("#sbrEmbQuickUrlSel");
        const u = (sel && sel.value) || "";
        if (u) ruState.embedQuickUrlByPlat[curTab.id] = u;
        await openOrSwitchEmbeddedTab(curTab.id, u, true);
      };
    }

    const triggerPluginCmd = async (cmd, emptyMsg) => {
      if (!G) return;
      if (!isOpened) {
        toast("请先点击「" + curTab.openBtn + "」打开页面后再操作", true);
        return;
      }
      const r = await G.rpc("radar_workspace_command", { command: cmd, platform_id: curTab.id });
      if (!r || !r.ok) {
        toast((r && r.error) || emptyMsg || "插件指令发送失败，请稍候重试", true);
      }
    };

    const btnRead = host.querySelector("#sbrEmbBtnReadPage");
    if (btnRead) btnRead.onclick = () => triggerPluginCmd("open_read_current_page", "正在连接当前标签页...");
    const btnHarv = host.querySelector("#sbrEmbBtnHarvestLinks");
    if (btnHarv) btnHarv.onclick = () => triggerPluginCmd("open_harvest_links", "正在采集当前页链接...");
    const btnReinj = host.querySelector("#sbrEmbBtnReinject");
    if (btnReinj) btnReinj.onclick = () => triggerPluginCmd("reinject_scan", "补注插件失败");
    const btnNavBack = host.querySelector("#sbrEmbBtnNavBack");
    if (btnNavBack) {
      btnNavBack.onclick = async () => {
        if (!G || !isOpened) return;
        const r = await G.rpc("radar_embed_nav", { direction: "back", platform_id: curTab.id }, { silent: true });
        if (r && r.ok === false && r.error) toast(r.error, true);
      };
    }
    const btnNavReload = host.querySelector("#sbrEmbBtnNavReload");
    if (btnNavReload) {
      btnNavReload.onclick = async () => {
        if (!G || !isOpened) return;
        await G.rpc("radar_embed_nav", { direction: "reload", platform_id: curTab.id }, { silent: true });
      };
    }

    const btnRepos = host.querySelector("#sbrEmbBtnReposition");
    if (btnRepos) {
      btnRepos.onclick = async () => {
        if (!G) return;
        syncEmbeddedSlotRectNow();
        const st = await G.rpc("radar_embed_reposition", { platform_id: curTab.id });
        if (st && st.ok) {
          ruState.embedMode = st.mode || "embedded";
          ruState.embedOpenTabs = st.open_tabs || [];
        }
        render();
        setTimeout(syncEmbeddedSlotRectNow, 40);
      };
    }

    const doReembed = async () => {
      if (!G) return;
      const st = await G.rpc("radar_embed_reembed", { platform_id: curTab.id });
      if (st && st.ok) {
        ruState.embedMode = "embedded";
        ruState.embedOpenTabs = st.open_tabs || [];
      }
      render();
      setTimeout(syncEmbeddedSlotRectNow, 50);
    };
    const btnHeroReemb = host.querySelector("#sbrEmbHeroReembedBtn");
    if (btnHeroReemb) btnHeroReemb.onclick = doReembed;

    const btnToggleMode = host.querySelector("#sbrEmbBtnToggleMode");
    if (btnToggleMode) {
      btnToggleMode.onclick = async () => {
        if (!G) return;
        if (!isOpened) {
          toast("请先打开平台页面后再切换窗口模式", true);
          return;
        }
        if (isStandalone) {
          await doReembed();
        } else {
          const st = await G.rpc("radar_embed_popout", { platform_id: curTab.id });
          if (st && st.ok) {
            ruState.embedMode = "standalone";
            ruState.embedOpenTabs = st.open_tabs || [];
          }
          render();
        }
      };
    }

    const btnClose = host.querySelector("#sbrEmbBtnClose");
    if (btnClose) {
      btnClose.onclick = async () => {
        if (!G) return;
        ruState.embedManuallyClosedPlats.add(curTab.id);
        const st = await G.rpc("radar_embed_close_tab", { platform_id: curTab.id });
        if (st && st.ok) {
          ruState.embedOpenTabs = st.open_tabs || [];
          ruState.embedActivePlat = st.active_platform || ruState.embedActivePlat;
        }
        render();
      };
    }

    const slot = host.querySelector("#sbrEmbeddedEdgeSlot");
    if (slot) {
      if (_embedResizeObs) _embedResizeObs.disconnect();
      if (typeof ResizeObserver === "function") {
        _embedResizeObs = new ResizeObserver(() => {
          const liveOpened = (ruState.embedOpenTabs || []).some((t) => t.platform_id === ruState.embedActivePlat);
          if (liveOpened && ruState.embedMode !== "standalone") syncEmbeddedSlotRectNow();
        });
        _embedResizeObs.observe(slot);
      }
      if (isOpened && !isStandalone) {
        setTimeout(syncEmbeddedSlotRectNow, 30);
      } else if (shouldAutoBoot) {
        setTimeout(() => {
          if (
            isRadarEmbeddedModeActive() &&
            !ruState.embedOpening &&
            !(ruState.embedOpenTabs || []).some((o) => o.platform_id === curTab.id) &&
            !ruState.embedManuallyClosedPlats.has(curTab.id) &&
            !ruState.embedFailedPlats.has(curTab.id)
          ) {
            openOrSwitchEmbeddedTab(curTab.id, "", false);
          }
        }, 15);
      }
    }
  }

  function render() {
    ensureStyles();
    const host = document.getElementById("radarUncutMountHost");
    if (!host) return;

    const filtered = getFilteredItems();
    const groups = buildProductGroups(filtered);
    if (groups.length && (!ruState.selectedProductKey || !groups.some((g) => g.key === ruState.selectedProductKey))) {
      ruState.selectedProductKey = groups[0].key;
    }
    const activeGroup = groups.find((g) => g.key === ruState.selectedProductKey) || groups[0] || null;
    const rightVideos = ruState.layoutMode === "split" && activeGroup ? activeGroup.videos : filtered;

    const qPlat = getActiveQueryPlatformObj();
    const subBoards = qPlat.subBoards || [];
    if (subBoards.length && !subBoards.some((s) => s.id === ruState.subBoard)) {
      ruState.subBoard = subBoards[0].id;
    }

    const platCounts = {};
    ruState.items.forEach((it) => {
      platCounts[it.platform] = (platCounts[it.platform] || 0) + 1;
    });
    const checkedCount = filtered.filter((it) => ruState.selectedIds.has(it.id)).length;
    const playableTargetCount = (checkedCount ? filtered.filter((it) => ruState.selectedIds.has(it.id) && isVideoCardItem(it)) : rightVideos.filter(isVideoCardItem)).length;

    const SJ = window.GuaShenjiTools || null;
    if (SJ && SJ.ensureShenjiStyles) SJ.ensureShenjiStyles();
    let curSubTab = (SJ && SJ.state && SJ.state.radarSubTab) || "embedded_browser";
    if (curSubTab === "ranking") {
      curSubTab = "embedded_browser";
      if (SJ && SJ.state) SJ.state.radarSubTab = "embedded_browser";
    }

    const subTabHeaderHtml = `
      <div class="sj-subbar" style="margin-bottom:0;">
        <div class="sj-subtabs">
          <button type="button" class="sj-subtab ${curSubTab === "embedded_browser" ? "is-active" : ""}" data-sbr-subtab="embedded_browser">
            内嵌罗盘与百应
          </button>
          <button type="button" class="sj-subtab ${curSubTab === "self_picks" ? "is-active" : ""}" data-sbr-subtab="self_picks">
            商品自选库与 1688 货源 (${(SJ && SJ.state && SJ.state.selfPicks.length) || 0})
          </button>
          <button type="button" class="sj-subtab ${curSubTab === "roi_calc" ? "is-active" : ""}" data-sbr-subtab="roi_calc">
            保本 ROI 计算器
          </button>
        </div>
        <div style="display:flex; align-items:center; gap:8px;">
          <span class="bar-label">支持内嵌直选与外置浏览器同步至一刀不剪和 1:1 爆款复刻</span>
          <button type="button" class="btn btn-xs btn-soft-blue" id="sbrBtnExtGuideTop" title="获取 Manifest V3 浏览器扩展包，在外部 Edge 或 Chrome 中同步视频源到一刀不剪与 1:1 爆款复刻">外置浏览器插件</button>
        </div>
      </div>
    `;

    if (curSubTab === "embedded_browser") {
      renderEmbeddedBrowserWorkspace(host, subTabHeaderHtml, SJ);
      return;
    }

    // Ensure any embedded Win32 Edge child window is hidden whenever viewing non-embedded sub-tabs
    syncEmbeddedVisibilityGuard(false);

    if (curSubTab !== "ranking" && SJ) {
      host.innerHTML = `
        <div class="sbr-wrap">
          ${subTabHeaderHtml}
          ${curSubTab === "self_picks" ? SJ.renderSelfPickPanelHtml() : SJ.renderRoiPanelHtml()}
        </div>
      `;
      host.querySelectorAll("[data-sbr-subtab]").forEach((b) => {
        b.onclick = async () => {
          SJ.state.radarSubTab = b.dataset.sbrSubtab;
          if (SJ.state.radarSubTab === "self_picks") await SJ.refreshSelfPicks();
          if (SJ.state.radarSubTab === "roi_calc") await SJ.computeRoiLive();
          render();
        };
      });
      const extBtn = host.querySelector("#sbrBtnExtGuideTop");
      if (extBtn) extBtn.onclick = openMv3ExtensionGuideModal;
      SJ.bindRadarSubPanelEvents(host, renderInPlace);
      return;
    }

    host.innerHTML = `
      <div class="sbr-wrap">
        ${subTabHeaderHtml}
        <!-- ==================== Box 1: 极简多平台切换 + 单行类目筛选栏 ==================== -->
        <div class="sbr-box">
          <div class="sbr-top-row">
            <div class="sbr-plat-tabs">
              <button type="button" class="sbr-plat-tab ${ruState.activePlatform === "all" ? "is-active" : ""}" data-plat="all">
                全部榜单 (${ruState.items.length})
              </button>
              ${PLATFORMS.map((p) => {
                const cnt = platCounts[p.id] || 0;
                const sess = getPlatformSession(p.id);
                const online = isPlatformOnline(p.id);
                const relog = isPlatformNeedRelogin(p.id);
                const viaTip = sess && sess.via ? `（${sess.via}）` : "";
                return `
                  <button type="button" class="sbr-plat-tab ${ruState.activePlatform === p.id ? "is-active" : ""}" data-plat="${esc(p.id)}" title="${esc(p.short)}${esc(viaTip)}">
                    ${online ? "" : `<span class="sbr-dot"></span>`}
                    <span>${esc(p.short)}${cnt ? ` (${cnt})` : ""}</span>
                    ${online ? `<span class="sbr-online-tag is-online" title="已登录在线 ${esc(viaTip)}">在线</span>` : (relog ? `<span class="sbr-online-tag is-relogin" title="登录已过期，点击重新登录">需重登</span>` : "")}
                  </button>
                `;
              }).join("")}
            </div>

            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <span class="sbr-field" id="sbrOverlayBadge" style="background:${ruState.autoHarvestEnabled ? "#ECFDF5" : "#F1F5F9"}; border-color:${ruState.autoHarvestEnabled ? "#A7F3D0" : "#CBD5E1"}; color:${ruState.autoHarvestEnabled ? "#065F46" : "#475569"}; font-weight:700; cursor:pointer;" title="免装任何浏览器插件！打开 Edge / Chrome 专窗或内置浏览器即自动外挂右下角「瓜瓜外挂采集条」">
                <span class="sbr-dot ${ruState.autoHarvestEnabled ? "is-online" : ""}"></span>
                <span>${esc(ruState.autoHarvestEnabled ? (ruState.lastAutoSyncLabel || "外挂采集：实时自动同步中") : "外挂自动抓取：已关闭（手动抓取）")}</span>
              </span>
              <button type="button" class="btn btn-sm" id="sbrBtnToggleAutoHarvest" style="${ruState.autoHarvestEnabled ? "background:#ECFDF5; border-color:#10B981; color:#065F46; font-weight:700;" : "background:#F1F5F9; border-color:#94A3B8; color:#475569; font-weight:700;"}" title="开启或关闭浏览器滚动/翻页时的自动抓取（关闭后不会重复自动抓取，仅点「立即抓取」或视频旁「复刻/裂变」时才采集）">
                ${ruState.autoHarvestEnabled ? "自动抓取：开" : "自动抓取：关"}
              </button>
              <label class="sbr-field" title="选择登录与采集浏览器内核（自动外挂悬浮采集条，免装插件、免重复扫码）">
                <span>采集源</span>
                <select id="sbrBrowserSelect">
                  ${ruState.availableBrowsers.map((b) => `
                    <option value="${esc(b.id)}" ${b.id === ruState.preferredBrowser ? "selected" : ""}>${esc(b.name)}</option>
                  `).join("")}
                  <option value="__pick_custom__">+ 自选浏览器 (.exe)...</option>
                </select>
              </label>
              <button type="button" class="btn btn-sm btn-soft-blue" id="sbrBtnOpenTab" title="打开或切回【${esc(qPlat.short)}】常驻标签页（电商罗盘已内置指数原地还原，巨量千川已内置成片推送与废片清理）">
                打开${esc(qPlat.short)}页面
              </button>
              <button type="button" class="btn btn-sm" id="sbrBtnQcCleaner" title="一键打开内置巨量千川「废片扫描清理管家」（自动识别低效/搬运/0消耗素材并保护在投跑量素材）">千川废片清理</button>
              <button type="button" class="btn btn-sm" id="sbrBtnImportModal">+ 导入表格/多平台链接</button>
            </div>
          </div>

          <div class="sbr-filter-row">
            ${ruState.activePlatform === "all" ? `
              <label class="sbr-field">
                <span>目标平台</span>
                <select id="sbrQueryPlatSelect">
                  ${PLATFORMS.map((p) => `<option value="${esc(p.id)}" ${p.id === qPlat.id ? "selected" : ""}>${esc(p.short)}</option>`).join("")}
                </select>
              </label>
            ` : ""}

            <label class="sbr-field">
              <span>榜单类型</span>
              <select id="sbrSubBoardSelect">
                ${subBoards.map((sb) => `<option value="${esc(sb.id)}" ${sb.id === ruState.subBoard ? "selected" : ""}>${esc(sb.label)}</option>`).join("")}
              </select>
            </label>

            <label class="sbr-field">
              <span>行业类目</span>
              <select id="sbrCategorySelect">
                ${ruState.categories.map((c) => `<option value="${esc(c)}" ${c === ruState.category ? "selected" : ""}>${esc(c)}</option>`).join("")}
              </select>
            </label>

            <label class="sbr-field">
              <span>排序</span>
              <select id="sbrSortSelect">
                ${["新增结算金额", "成交金额", "总播放量", "消耗跑量", "总点赞量"].map((s) => `<option value="${esc(s)}" ${s === ruState.sortBy ? "selected" : ""}>${esc(s)}</option>`).join("")}
              </select>
            </label>

            <label class="sbr-field" style="flex:1; min-width:170px;">
              <input type="search" id="sbrKeywordInput" value="${esc(ruState.searchKeyword)}" placeholder="关键词：商品名称 / 视频话术 / 店铺达人..." />
            </label>

            <button type="button" class="btn btn-primary" id="sbrBtnQuery" ${ruState.querying ? "disabled" : ""} title="直接提取当前已打开页面的爆款视频（绝不刷新或跳转您正在浏览的页面）">
              ${ruState.querying ? "正在提取当前页..." : "抓取当前页视频"}
            </button>
            <button type="button" class="btn" id="sbrBtnReset">重置</button>

            <div class="seg-group" style="margin-left:auto;">
              <button type="button" class="seg-btn ${ruState.layoutMode === "list" ? "is-active" : ""}" data-layout="list">全部视频列表 (${filtered.length})</button>
              <button type="button" class="seg-btn ${ruState.layoutMode === "split" ? "is-active" : ""}" data-layout="split">按商品/达人分组 (${groups.length})</button>
            </div>
          </div>
        </div>

        <!-- ==================== Box 2: 瞬爆式选品与带货视频结果框 ==================== -->
        <div class="sbr-box sbr-box-fill">
          <div class="sbr-action-head">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap; font-size:12px;">
              <label style="display:inline-flex; align-items:center; gap:5px; padding:3px 9px; border-radius:6px; background:#F8FAFC; border:1px solid #CBD5E1; font-weight:700; color:#0F172A; cursor:pointer; user-select:none;">
                <input type="checkbox" id="sbrMasterSelectAllChk" ${filtered.length > 0 && checkedCount === filtered.length ? "checked" : ""} ${!filtered.length ? "disabled" : ""} />
                <span>全选当前 (${checkedCount}/${filtered.length})</span>
              </label>
              <strong>榜单结果（共 ${filtered.length} 条视频 · ${groups.length} 个商品/达人组）</strong>
              <button type="button" class="btn btn-xs" id="sbrBtnSelectAll">${filtered.length > 0 && checkedCount === filtered.length ? "取消全选" : "一键全选"}</button>
              <button type="button" class="btn btn-xs" id="sbrBtnDeleteSelected" ${!checkedCount ? "disabled" : ""} style="${checkedCount ? "color:#DC2626; border-color:#FCA5A5; background:#FEF2F2; font-weight:700;" : ""}">
                删除所选 (${checkedCount})
              </button>
              <button type="button" class="btn btn-xs" id="sbrBtnClearList">清空全部</button>
            </div>

            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm" id="sbrBtnExportCsv" ${!filtered.length ? "disabled" : ""} title="将当前筛选或勾选的爆款选品/视频清单导出为 Excel 可打开的 CSV 表格并自动定位文件">
                 导出榜单 CSV
              </button>
              <button type="button" class="btn btn-sm" id="sbrBtnBatchDownload" ${ruState.downloading ? "disabled" : ""}>
                批量无水印下载 (${playableTargetCount})
              </button>
              <button type="button" class="btn btn-sm btn-soft-blue" id="sbrBtnSendFission">
                送入一刀不剪 · 1改N裂变 (${playableTargetCount})
              </button>
              <button type="button" class="btn btn-sm btn-primary" id="sbrBtnSendClone">
                送入 1:1 爆款复刻 (${playableTargetCount})
              </button>
            </div>
          </div>

          ${ruState.kwFallbackAll ? `
            <div style="padding:6px 10px; border-radius:7px; background:#FFFBEB; border:1px solid #FDE68A; color:#92400E; font-size:11.5px;">
               当前平台（如快手磁力金牛素材榜）原网页卡片仅展示花费指标无文字标题，已为您完整保留抓取到的全部 <strong>${filtered.length}</strong> 条视频（点上方「重置」可清除搜索词“${esc(ruState.searchKeyword)}”）。
            </div>
          ` : ""}

          ${filtered.length === 0 ? `
            <div class="sbr-empty">
              <div style="font-weight:700; color:#0F172A; font-size:13.5px; margin-bottom:4px;">当前筛选下暂无爆款视频数据</div>
              <div>1. 选择上方平台（巨量千川 / 电商罗盘 / 巨量百应 / 快手磁力金牛 / 微信视频号 / 蝉妈妈）与「行业类目」，点击 <strong>查询并抓取整页</strong>；</div>
              <div>2. 或点击右上角 <strong>+ 导入表格/多平台链接</strong> 直接粘贴抖音、快手、小红书、视频号分享链接或罗盘/蝉妈妈 Excel 榜单。</div>
            </div>
          ` : ruState.layoutMode === "split" ? renderSplitView(groups, activeGroup, rightVideos) : renderFullListView(filtered)}
        </div>
      </div>
    `;

    bindEvents(host, filtered, rightVideos);
  }

  function renderVideoCard(v) {
    const checked = ruState.selectedIds.has(v.id);
    const coverSrc = resolveItemCoverSrc(v);
    const hasVideoStream = isVideoCardItem(v);
    const durMmSs = formatDurationMMSS(v.duration);
    const durTxt = durMmSs || (hasVideoStream ? "预览" : "商品卡");
    const isDlOk = v.status === "downloaded" || v.status === "uncut_done";
    const isDlMissing = v.status === "file_missing";
    const cardStateCls = isDlOk ? "is-downloaded" : isDlMissing ? "is-file-missing" : "";
    const statusBadge =
      v.status === "uncut_done"
        ? `<span class="sbr-dl-pill is-ok">已裂变并存本地</span>`
        : isDlOk
          ? `<span class="sbr-dl-pill is-ok" title="${esc(v.local_video_path)}">已下载到本地</span>`
          : isDlMissing
            ? `<span class="sbr-dl-pill is-missing" title="原路径文件已被移动或删除：${esc(v.local_video_path)}">源文件不存在</span>`
            : "";
    const riskPills = (v.qc_risk_tags || []).map((r) => `<span class="sbr-risk-pill">${esc(r)}</span>`).join("");

    const hasRealProduct = Boolean(v.product_name || v.product_id);
    const prodDisplay = v.product_name || (v.product_id ? `关联商品 #${v.product_id.slice(-6)}` : "");

    let dlActionHtml = "";
    if (hasVideoStream) {
      if (isDlOk) {
        dlActionHtml = `
          <button type="button" class="btn btn-xs sbr-btn-dl-ok" data-open-dl-id="${esc(v.id)}" title="文件已下载：${esc(v.local_video_path)}（点击直接打开播放）">已下载 · 打开文件</button>
          <button type="button" class="btn btn-xs sbr-btn-dl-folder" data-reveal-dl-id="${esc(v.id)}" title="在资源管理器中定位该视频文件">目录</button>
        `;
      } else if (isDlMissing) {
        dlActionHtml = `
          <button type="button" class="btn btn-xs sbr-btn-dl-missing" data-dl-id="${esc(v.id)}" title="原本地文件不存在或已被删除，点击立即重新下载">源文件不存在 · 重新下载</button>
        `;
      } else {
        dlActionHtml = `<button type="button" class="btn btn-xs" data-dl-id="${esc(v.id)}">下载</button>`;
      }
    }

    return `
      <div class="sbr-vid-card ${cardStateCls}" data-vid-id="${esc(v.id)}">
        <input type="checkbox" class="sbr-chk" data-id="${esc(v.id)}" ${checked ? "checked" : ""} />
        <button type="button" class="sbr-cover-btn" ${hasVideoStream ? `data-preview-id="${esc(v.id)}" title="点击调用原生 GPU 硬解播放器秒开预览（不走本地代理，免转码等待）"` : `data-viewprod-id="${esc(v.id)}" title="该条为纯商品榜单卡，点击在持久化浏览器中查看商品"`}>
          ${coverSrc ? `<img src="${esc(coverSrc)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : ""}
          <span class="sbr-play-badge">${hasVideoStream ? "播放" : "商品"}</span>
          <span class="sbr-dur-tag ${durMmSs ? "is-known" : ""}">${esc(durTxt)}</span>
        </button>
        <div class="sbr-vid-content">
          <div class="sbr-vid-body">
            <div class="sbr-vid-title" title="${esc(v.title)}">${esc(v.title)}</div>
            ${hasRealProduct ? `
              <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin-top:4px; font-size:11.5px; color:#1E40AF;">
                <span style="background:#EFF6FF; border:1px solid #BFDBFE; border-radius:4px; padding:0 6px; font-weight:600; max-width:100%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(prodDisplay)}">
                   商品：${esc(prodDisplay)}${v.product_price ? ` · ¥${esc(String(v.product_price).replace(/^[¥￥]/, ""))}` : ""}${v.commission_rate ? ` (佣金${esc(v.commission_rate)})` : ""}
                </span>
                <button type="button" class="sbr-mini-link" data-viewprod-id="${esc(v.id)}">查看商品</button>
                <button type="button" class="sbr-mini-link" data-copylink-id="${esc(v.id)}">复制商品链接</button>
              </div>
            ` : ""}
            <div class="sbr-vid-meta">
              <span class="card-tag ${esc(v.tag_cls)}">${esc(v.platform_label)}</span>
              ${durMmSs ? `<span class="card-tag" style="background:#EFF6FF; color:#1D4ED8; border:1px solid #BFDBFE; font-weight:700; font-variant-numeric:tabular-nums;">${esc(durMmSs)}</span>` : ""}
              ${v.category ? `<span class="card-tag">${esc(v.category)}</span>` : ""}
              <span style="white-space:nowrap;">${esc(v.shop_name)}</span>
              ${v.sales_text && v.sales_text !== "--" ? `<span style="white-space:nowrap;"><strong>${esc(v.sales_text)}</strong></span>` : ""}
              ${v.play_text && v.play_text !== "--" ? `<span style="white-space:nowrap;">播放 ${esc(v.play_text)}</span>` : ""}
              ${v.likes_text && v.likes_text !== "--" ? `<span style="white-space:nowrap;">赞 ${esc(v.likes_text)}</span>` : ""}
              ${!v.sales_text || v.sales_text === "--" ? `<span>${esc(v.metrics_text)}</span>` : ""}
              ${statusBadge}
              ${riskPills}
            </div>
          </div>
          <div class="sbr-vid-ops">
            ${hasVideoStream ? `<button type="button" class="btn btn-xs" data-preview-id="${esc(v.id)}">看视频</button>` : `<span class="card-tag" style="background:#F1F5F9; color:#475569; border:1px solid #CBD5E1;">纯商品榜卡</span>`}
            <button type="button" class="btn btn-xs" data-viewprod-id="${esc(v.id)}" title="在已登录持久化浏览器中查看商品详情页">查看商品</button>
            <button type="button" class="btn btn-xs" data-copylink-id="${esc(v.id)}" title="复制商品链接到剪贴板">复制链接</button>
            <button type="button" class="btn btn-xs" data-selfpick-id="${esc(v.id)}" title="加入商品自选库并支持 1688 找货源">加选品</button>
            <button type="button" class="btn btn-xs" data-monitor-id="${esc(v.id)}" title="将该店铺/达人一键加入同行上新监控">盯同行</button>
            <button type="button" class="btn btn-xs" data-insight-id="${esc(v.id)}" title="查看该商品关联的全部带货短视频明细">透视</button>
            <button type="button" class="btn btn-xs btn-soft-blue" data-img1688-id="${esc(v.id)}" title="提取该商品主图/视频封面自动上传 1688 拍立淘识图找同款源头货源">图搜1688</button>
            ${hasVideoStream ? `
              <button type="button" class="btn btn-xs" data-wmbox-id="${esc(v.id)}" title="先送入可视化多框去水印擦除台标/字幕">去水印</button>
              <button type="button" class="btn btn-xs btn-soft-blue" data-fission-id="${esc(v.id)}">一刀不剪裂变</button>
              <button type="button" class="btn btn-xs" data-clone-id="${esc(v.id)}">1:1 复刻</button>
              ${dlActionHtml}
            ` : ""}
          </div>
        </div>
      </div>
    `;
  }

  function renderSplitView(groups, activeGroup, rightVideos) {
    return `
      <div class="sbr-split">
        <div class="sbr-pane">
          <div class="sbr-pane-hd">
            <span>爆款商品 / 主题排行榜 (${groups.length})</span>
            <span class="bar-label">点选左侧行查看右侧关联带货视频</span>
          </div>
          <div class="sbr-scroll">
            ${groups.map((g, idx) => {
              const isAct = activeGroup && activeGroup.key === g.key;
              const grpAllChecked = g.videos.length > 0 && g.videos.every((v) => ruState.selectedIds.has(v.id));
              const cSrc = g.cover ? mediaUrl(g.cover) : "";
              const metricOnly = isMetricOnlyTitle(g.name);
              return `
                <div class="sbr-prod-row ${isAct ? "is-active" : ""}" data-prod-key="${esc(g.key)}">
                  <input type="checkbox" class="sbr-grp-chk" data-grp-key="${esc(g.key)}" ${grpAllChecked ? "checked" : ""} title="勾选/取消该商品组全部关联视频" />
                  <div class="sbr-rank-num">${idx + 1}</div>
                  <div class="sbr-prod-main">
                    ${cSrc ? `<img class="sbr-prod-thumb" src="${esc(cSrc)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : `<div class="sbr-prod-thumb"></div>`}
                    <div style="min-width:0; flex:1; overflow:hidden;">
                      <div class="sbr-prod-title" title="${esc(g.name)}">${esc(g.name)}</div>
                      <div class="sbr-prod-meta-line" title="${esc(g.platform_label)} · ${esc(g.shop_name)}">${esc(g.platform_label)} · ${esc(g.shop_name)}</div>
                      <div class="sbr-prod-links">
                        <button type="button" class="sbr-mini-link" data-view-prod="${esc(g.key)}" title="在已登录持久化浏览器查看商品详情">查看商品</button>
                        <button type="button" class="sbr-mini-link" data-copylink-prod="${esc(g.key)}" title="复制商品链接到剪贴板">复制链接</button>
                        <button type="button" class="sbr-mini-link" data-selfpick-prod="${esc(g.key)}" title="加入商品自选库">+加选品</button>
                        <button type="button" class="sbr-mini-link" data-monitor-prod="${esc(g.key)}" title="将该店铺/达人一键加入同行监控">+盯同行</button>
                        <button type="button" class="sbr-mini-link" data-insight-prod="${esc(g.key)}" title="深挖该商品全部带货短视频与成交指标">透视</button>
                        <button type="button" class="sbr-mini-link" data-img1688-prod="${esc(g.key)}" title="提取商品原图上传 1688 拍立淘以图搜同款货源" style="color:#0284C7;font-weight:700;">图搜1688</button>
                        <button type="button" class="sbr-mini-link" data-1688-prod="${esc(g.key)}" title="按关键词去 1688 搜索同款货源">1688词搜</button>
                        <button type="button" class="sbr-mini-link" data-same-prod="${esc(g.key)}" title="在对应平台或抖音搜索并抓回同款爆款视频">搜同款</button>
                        <button type="button" class="sbr-mini-link" data-copy-prod="${esc(g.key)}" title="${metricOnly ? "该卡片原页无文案标题，点击复制无水印视频直链" : "复制商品/视频标题到剪贴板"}">复制标题</button>
                      </div>
                    </div>
                  </div>
                  <div class="sbr-prod-metric-col">${esc(g.sales_text)}</div>
                  <div class="sbr-prod-cnt-col">${g.videos.length} 条</div>
                </div>
              `;
            }).join("")}
          </div>
        </div>

        <div class="sbr-pane">
          <div class="sbr-pane-hd">
            <span style="white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">
              关联带货视频：${activeGroup ? esc(activeGroup.name) : "全部"}
            </span>
            <button type="button" class="btn btn-xs" id="sbrBtnSelectGroup">${rightVideos.length > 0 && rightVideos.every((v) => ruState.selectedIds.has(v.id)) ? `取消本品勾选 (${rightVideos.length})` : `勾选本品全部 (${rightVideos.length})`}</button>
          </div>
          ${activeGroup ? `
            <div class="sbr-tiles">
              <div class="sbr-tile"><small>核心成交 / 跑量指标</small><strong>${esc(activeGroup.sales_text)}</strong></div>
              <div class="sbr-tile"><small>来源榜单 / 店铺</small><strong>${esc(activeGroup.platform_label)} · ${esc(activeGroup.shop_name.slice(0, 10))}</strong></div>
              <div class="sbr-tile"><small>关联带货视频</small><strong>${rightVideos.length} 条可预览</strong></div>
            </div>
          ` : ""}
          <div class="sbr-scroll">
            ${rightVideos.map(renderVideoCard).join("")}
          </div>
        </div>
      </div>
    `;
  }

  function renderFullListView(list) {
    return `
      <div class="sbr-pane" style="flex:1;">
        <div class="sbr-scroll">
          ${list.map(renderVideoCard).join("")}
        </div>
      </div>
    `;
  }

  async function openDownloadedFile(itemId, revealInExplorer = false) {
    const G = getG();
    if (!G || !itemId) return;
    const hit = ruState.items.find((x) => x.id === itemId);
    try {
      const res = await G.rpc(
        "open_local_file",
        {
          item_id: itemId,
          path: (hit && (hit.local_video_path || hit.uncut_output_path)) || "",
          reveal: Boolean(revealInExplorer),
        },
        { silent: true }
      );
      if (res && res.exists) {
        toast(revealInExplorer ? `已在资源管理器中定位原片` : `已打开本地无水印原片`);
        return;
      }
      if (hit) {
        hit.status = "file_missing";
        hit.local_file_missing = true;
      }
      await refreshList({ preserveScroll: true });
      toast("本地源文件不存在或已被删除，按钮已切换为「源文件不存在 · 重新下载」，点击即可重下", true);
    } catch (err) {
      toast(`打开文件失败：${err.message || err}`, true);
    }
  }

  async function openVideoPreviewModal(item) {
    const G = getG();
    if (!G || !item) return;
    const hasDirectSource = Boolean(item.local_video_path || item.uncut_output_path || item.video_url || item.share_url);
    if (!hasDirectSource && !isVideoCardItem(item)) {
      toast("该条目为纯商品榜卡（不含视频流），请点「查看商品」打开详情页", true);
      return;
    }

    const metaLine = (item.metrics_text && item.shop_name && item.metrics_text.includes(item.shop_name))
      ? item.metrics_text
      : `${item.shop_name} · ${item.metrics_text || item.sales_text}`;

    // Prefer Native GPU Direct H.264/HEVC Player (`QMediaPlayer` + `QVideoWidget`, zero WebM transcode & zero proxy delay!)
    try {
      const nativeRes = await G.rpc(
        "native_video_preview",
        {
          item_id: item.id,
          platform: item.platform || "",
          title: item.title,
          platform_label: item.platform_label,
          meta_text: metaLine,
          duration: item.duration || 0,
          video_path: item.local_video_path || item.uncut_output_path || "",
          video_url: item.video_url || item.share_url || "",
          decode_key: item.decode_key || "",
        },
        { silent: true }
      );
      if (nativeRes && nativeRes.ok && nativeRes.native) {
        return;
      }
      if (nativeRes && nativeRes.ok === false && nativeRes.error) {
        toast(nativeRes.error, true);
        return;
      }
    } catch (_) {
      if (!hasDirectSource) {
        toast("未能从在线页面实时提取到视频流，请保持抖店/罗盘榜单网页打开后再点看视频", true);
        return;
      }
      // Fallback to HTML5 progressive WebM modal only when running in pure web/headless mode
    }

    const initialPoster = resolveItemCoverSrc(item);
    const fastStreamUrl = buildLiveApiUrl("/api/preview.webm", item);

    G.openModal({
      title: `带货视频高清直连秒播 · ${item.platform_label}`,
      width: "460px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px;">
          <div style="position:relative; background:#0F172A; border-radius:10px; overflow:hidden; display:flex; justify-content:center; align-items:center; min-height:360px;">
            <video id="sbrModalVideoEl" ${initialPoster ? `poster="${esc(initialPoster)}"` : ""} controls autoplay playsinline style="width:100%; max-height:62vh; object-fit:contain; background:#000;"></video>
            <div id="sbrModalStreamBadge" style="position:absolute; left:14px; right:14px; bottom:46px; padding:6px 10px; border-radius:6px; background:rgba(15,23,42,0.82); color:#F8FAFC; font-size:11.5px; text-align:center; pointer-events:none;">
              正在直连缓冲首帧高清音视频流（免全片下载等待）...
            </div>
          </div>
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
            <div style="font-size:12.5px; font-weight:700; color:#0F172A; flex:1; min-width:0;">${esc(item.title)}</div>
            <span id="sbrModalDurPill" class="card-tag" style="background:#EFF6FF; color:#1D4ED8; border:1px solid #BFDBFE; font-weight:700; flex-shrink:0; font-variant-numeric:tabular-nums;">
               时长 ${esc(formatDurationMMSS(item.duration) || "精准解析中...")}
            </span>
          </div>
          <div style="font-size:11.5px; color:#475569;">${esc(metaLine)}</div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" id="sbrModalClose">关闭</button>
        <button type="button" class="btn btn-soft-blue" id="sbrModalToFission">送入一刀不剪 · 1改N裂变</button>
        <button type="button" class="btn btn-primary" id="sbrModalToClone">送入 1:1 爆款复刻</button>
      `,
      onMount(bodyEl, footEl) {
        const vidEl = bodyEl.querySelector("#sbrModalVideoEl");
        const badgeEl = bodyEl.querySelector("#sbrModalStreamBadge");
        const durPill = bodyEl.querySelector("#sbrModalDurPill");
        const stopStream = () => {
          if (vidEl) {
            try {
              vidEl.pause();
              vidEl.removeAttribute("src");
              vidEl.load();
            } catch (_) {}
          }
        };
        const cBtn = footEl.querySelector("#sbrModalClose");
        const fBtn = footEl.querySelector("#sbrModalToFission");
        const kBtn = footEl.querySelector("#sbrModalToClone");
        if (cBtn) cBtn.onclick = () => { stopStream(); G.closeModal(); };
        if (fBtn) fBtn.onclick = () => { stopStream(); G.closeModal(); sendItemsToFission([item.id]); };
        if (kBtn) kBtn.onclick = () => { stopStream(); G.closeModal(); sendItemsToClone([item.id]); };

        if (!vidEl) return;
        const hideBadge = () => { if (badgeEl) badgeEl.hidden = true; };
        vidEl.onloadedmetadata = () => {
          hideBadge();
          const d = Number(vidEl.duration || 0);
          if (Number.isFinite(d) && d > 0.2 && d < 7200) {
            const rounded = Math.round(d * 10) / 10;
            const knownOrig = Number(item.duration || 0);
            const bestDur = knownOrig > 0 && Math.abs(knownOrig - rounded) <= 1.2 ? knownOrig : rounded;
            if (durPill) durPill.textContent = `时长 ${formatDurationMMSS(bestDur)}`;
            if (!knownOrig || knownOrig <= 0 || Math.abs(knownOrig - rounded) >= 0.5) {
              item.duration = rounded;
              G.rpc("radar_update_item_duration", { item_id: item.id, duration: rounded }, { silent: true }).catch(() => {});
              renderInPlace();
            }
          }
        };
        vidEl.onloadeddata = hideBadge;
        vidEl.onplaying = hideBadge;
        vidEl.oncanplay = hideBadge;

        const attachSrc = (srcUrl, posterUrl) => {
          if (!document.body.contains(vidEl)) return;
          if (posterUrl && !vidEl.getAttribute("poster")) vidEl.setAttribute("poster", posterUrl);
          vidEl.onerror = () => {
            if (badgeEl) {
              badgeEl.hidden = false;
              badgeEl.textContent = "在线直链已过期或受防盗链限制，请回到榜单页刷新抓取或点击下载";
            }
          };
          vidEl.src = srcUrl;
          vidEl.load();
          vidEl.play().catch(() => {});
        };

        if (fastStreamUrl) {
          attachSrc(fastStreamUrl, initialPoster);
          return;
        }

        (async () => {
          try {
            const res = await G.rpc("radar_preview_video", {
              item_id: item.id,
              video_path: item.local_video_path || item.uncut_output_path || "",
              video_url: item.video_url || item.share_url || "",
              decode_key: item.decode_key || "",
            }, { silent: true });
            if (res && res.local_video_path) {
              item.local_video_path = res.local_video_path;
              item.status = item.uncut_output_path ? "uncut_done" : "downloaded";
            }
            const streamOrFile = (res && (res.stream_url || res.playable_path || res.preview_url || res.local_video_path)) || item.local_video_path || item.video_url || "";
            if (!streamOrFile) {
              if (badgeEl) badgeEl.textContent = "未能获取到可播放视频流";
              return;
            }
            const pUrl = (res && (res.poster_path || res.cover_url)) ? mediaUrl(res.poster_path || res.cover_url) : initialPoster;
            attachSrc(mediaUrl(streamOrFile), pUrl);
          } catch (err) {
            if (badgeEl) badgeEl.textContent = `预览加载失败：${err.message || err}`;
          }
        })();
      },
    });
  }

  async function copyItemTitleOrLink(item) {
    if (!item) return;
    const rawTitle = String(item.product_name || item.title || "").trim();
    if (rawTitle && !isMetricOnlyTitle(rawTitle)) {
      const ok = await copyTextReliable(rawTitle);
      toast(ok ? `已复制标题：${rawTitle.slice(0, 26)}` : "复制失败，请检查剪贴板权限", !ok);
      return;
    }
    const fallbackLink = String(item.share_url || item.video_url || item.local_video_path || rawTitle || "").trim();
    const ok = await copyTextReliable(fallbackLink);
    if (!ok) {
      toast("复制失败", true);
      return;
    }
    if (fallbackLink.startsWith("http") || /^[A-Za-z]:[\\/]/.test(fallbackLink)) {
      toast("该卡片原网页无文字标题，已将无水印视频链接复制到系统剪贴板");
    } else {
      toast(`已复制到剪贴板：${fallbackLink}`);
    }
  }

  async function runLivePlatformSearch(platformId, keyword) {
    const G = getG();
    const kw = String(keyword || "").trim();
    if (!G || !kw) return;
    const platObj = resolvePlatformMeta(platformId || ruState.queryPlatform);
    ruState.queryPlatform = platObj.id;
    if (ruState.activePlatform !== "all" && ruState.activePlatform !== platObj.id) {
      ruState.activePlatform = platObj.id;
    }
    const sbList = (PLATFORMS.find((p) => p.id === platObj.id) || {}).subBoards || [];
    if (sbList[0]) ruState.subBoard = sbList[0].id;
    ruState.searchKeyword = kw;
    ruState.querying = true;
    render();
    toast(`正在驱动【${platObj.short}】搜索“${kw}”并抓取同款跑量视频...`);
    try {
      const res = await G.rpc("radar_query_ranking", {
        platform: platObj.id,
        sub_board: ruState.subBoard,
        category: ruState.category,
        sort_by: ruState.sortBy,
        keyword: kw,
      });
      await refreshList();
      const hitCnt = getFilteredItems().length;
      toast(`【${platObj.short}】同款搜索完成：新增 ${(res && res.added) || 0} 条，匹配 ${hitCnt} 条视频`);
    } catch (err) {
      if (isNeedLoginError(err)) {
        promptPlatformRelogin(platObj.id, err.message || String(err));
      } else {
        toast(`搜同款失败：${err.message || err}`, true);
      }
    } finally {
      ruState.querying = false;
      render();
    }
  }

  async function searchSameStyle(item) {
    const G = getG();
    if (!G || !item) return;
    const platObj = resolvePlatformMeta(item.platform || ruState.queryPlatform);
    const rawCandidate = String(item.product_name || item.title || "")
      .replace(/#[^\s#]+/g, "")
      .trim();

    if (rawCandidate && !isMetricOnlyTitle(rawCandidate)) {
      const cleanKw = rawCandidate.slice(0, 14).trim();
      await runLivePlatformSearch(platObj.id, cleanKw);
      return;
    }

    // Metric-only card (e.g. Kuaishou Jinniu `花费31000+` poster card with no text caption in DOM):
    // Show thumbnail + focused 1-line product keyword prompt to drive live platform or Douyin search!
    const thumbSrc = resolveItemCoverSrc(item);
    G.openModal({
      title: `搜同款爆款素材 · ${platObj.short}`,
      width: "480px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:11px; font-size:12.5px;">
          <div style="display:flex; gap:11px; align-items:center; padding:8px 10px; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px;">
            ${thumbSrc ? `<img src="${esc(thumbSrc)}" alt="" style="width:48px; height:74px; object-fit:cover; border-radius:6px; border:1px solid #CBD5E1; flex-shrink:0;" />` : ""}
            <div style="line-height:1.5; color:#334155;">
              <div style="font-weight:700; color:#0F172A; margin-bottom:2px;">当前【${esc(platObj.short)}】素材（${esc(item.title)}）原网页无文字标题</div>
              <div style="font-size:11.5px; color:#64748B;">请根据左侧封面输入画面中的商品词（如：<strong>不锈钢汤锅</strong>、<strong>货车篷布</strong>），回车即可自动驱动浏览器搜索并抓回全部同款跑量视频：</div>
            </div>
          </div>
          <input type="text" class="ctrl-input" id="sbrSameKwPromptInput" placeholder="输入同款商品关键词（如：不锈钢汤锅 / 防雨篷布 / 加热手套）..." style="height:34px; font-size:13px;" />
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" id="sbrSameCancel">取消</button>
        <button type="button" class="btn btn-soft-blue" id="sbrSameDouyin">去抖音搜同款</button>
        <button type="button" class="btn btn-primary" id="sbrSameConfirm">在${esc(platObj.short)}搜同款并抓取</button>
      `,
      onMount(bodyEl, footEl) {
        const inp = bodyEl.querySelector("#sbrSameKwPromptInput");
        if (inp) setTimeout(() => inp.focus(), 40);
        const doPlatformSearch = async () => {
          const kw = String((inp && inp.value) || "").trim();
          if (!kw) {
            toast("请先输入要搜同款的商品关键词", true);
            if (inp) inp.focus();
            return;
          }
          G.closeModal();
          await runLivePlatformSearch(platObj.id, kw);
        };
        const doDouyinSearch = async () => {
          const kw = String((inp && inp.value) || "").trim();
          if (!kw) {
            toast("请先输入要搜同款的商品关键词", true);
            if (inp) inp.focus();
            return;
          }
          G.closeModal();
          const dySearchUrl = `https://www.douyin.com/search/${encodeURIComponent(kw)}?type=video`;
          try {
            if (ruState.preferredBrowser === "builtin") {
              await G.rpc("radar_browser_open", { platform_id: "douyin", url: dySearchUrl, show_window: true, force_navigate: true });
            } else {
              await G.rpc("radar_launch_system_browser", { platform_id: "douyin", url: dySearchUrl, preferred_browser: ruState.preferredBrowser });
            }
            ruState.activePlatform = "douyin";
            ruState.queryPlatform = "douyin";
            ruState.searchKeyword = kw;
            render();
            toast(`已在浏览器打开抖音同款搜索“${kw}”，页面加载后点「查询并抓取整页」即可批量入库`);
          } catch (err) {
            toast(`打开抖音搜同款失败：${err.message || err}`, true);
          }
        };
        if (inp) {
          inp.onkeydown = (ev) => {
            if (ev.key === "Enter") {
              ev.preventDefault();
              doPlatformSearch();
            }
          };
        }
        const btnC = footEl.querySelector("#sbrSameCancel");
        const btnD = footEl.querySelector("#sbrSameDouyin");
        const btnOk = footEl.querySelector("#sbrSameConfirm");
        if (btnC) btnC.onclick = () => G.closeModal();
        if (btnD) btnD.onclick = doDouyinSearch;
        if (btnOk) btnOk.onclick = doPlatformSearch;
      },
    });
  }

  async function deleteItemById(id) {
    const G = getG();
    if (!G || !id) return;
    await G.rpc("radar_delete_items", { item_ids: [id], clear_all: false }, { silent: true });
    ruState.selectedIds.delete(id);
    await refreshList();
    toast("已从榜单列表移除该条视频");
  }

  async function sendItemsToFission(ids, directRecords = null) {
    const G = getG();
    if (!G) return;
    if (!ids || !ids.length) {
      toast("当前所选条目为纯商品榜卡（不含视频流），请勾选带  标记的视频卡片后再送入裂变", true);
      return;
    }
    const idSet = new Set(ids.map((x) => String(x || "").trim()).filter(Boolean));
    const directArr = Array.isArray(directRecords) ? directRecords.filter(Boolean) : [];
    const pickedItems = directArr.length
      ? directArr
      : ruState.items.filter((it) => it && idSet.has(String(it.id || "")));

    // Switch IMMEDIATELY into Uncut Fission and display vivid 3-step import card inside the left panel!
    if (window.GuaShenjiTools && window.GuaShenjiTools.state) {
      window.GuaShenjiTools.state.uncutSubTab = "fission";
    }
    if (typeof G.switchMode === "function") G.switchMode("uncut_fission");
    if (window.GuaUncutFission && typeof window.GuaUncutFission.beginImportTransition === "function") {
      window.GuaUncutFission.beginImportTransition({
        count: ids.length,
        sourceLabel: "全网爆款选品榜",
        items: pickedItems.map((it) => ({ title: it.title || "爆款带货视频" })),
      });
    }
    const ufIsRunning = () =>
      Boolean(
        window.GuaUncutFission &&
          typeof window.GuaUncutFission.getQueueSnapshot === "function" &&
          window.GuaUncutFission.getQueueSnapshot().running
      );
    if (!ufIsRunning() && typeof G.updateJobFooter === "function") {
      G.updateJobFooter({ status: "running", percent: 25, title: "导入一刀不剪素材库", phase: `正在直连准备所选 ${ids.length} 条无水印原片...` });
    }
    try {
      const addRes = await G.rpc("uncut_add_materials", { radar_item_ids: ids, replace_existing: false });
      const totalCnt = Array.isArray(addRes && addRes.materials) ? addRes.materials.length : ids.length;
      if (!ufIsRunning() && typeof G.updateJobFooter === "function") {
        G.updateJobFooter({ status: "completed", percent: 100, title: "导入一刀不剪素材库", phase: `已追加 ${ids.length} 条原片（当前素材库共 ${totalCnt} 条）` });
      }
      if (window.GuaUncutFission && typeof window.GuaUncutFission.applyImportedResult === "function") {
        window.GuaUncutFission.applyImportedResult(addRes);
        window.GuaUncutFission.render();
      } else if (window.GuaUncutFission && typeof window.GuaUncutFission.refreshState === "function") {
        await window.GuaUncutFission.refreshState();
      }
      if (window.GuaUncutFission && typeof window.GuaUncutFission.finishImportTransition === "function") {
        window.GuaUncutFission.finishImportTransition({ addedCount: (addRes && addRes.added_count) || ids.length });
      }
      toast(`已加入「一刀不剪 · 爆款裂变」（新增 ${ids.length} 条 · 当前共 ${totalCnt} 条）`);
    } catch (err) {
      if (window.GuaUncutFission && typeof window.GuaUncutFission.finishImportTransition === "function") {
        window.GuaUncutFission.finishImportTransition({ errorText: String(err.message || err) });
      }
      if (!ufIsRunning() && typeof G.updateJobFooter === "function") {
        G.updateJobFooter({ status: "failed", percent: 0, title: "导入一刀不剪素材库", phase: String(err.message || err) });
      }
      toast(`送入裂变库失败：${err.message || err}`, true);
    }
  }

  async function sendItemsToClone(ids, directRecords = null) {
    const G = getG();
    if (!G) return;
    if (!ids || !ids.length) {
      toast("当前所选条目为纯商品榜卡（不含视频流），请勾选带  标记的视频卡片后再复刻", true);
      return;
    }
    const idSet = new Set(ids.map((x) => String(x || "").trim()).filter(Boolean));
    const directArr = Array.isArray(directRecords)
      ? directRecords.filter(Boolean).map((raw, i) => normalizeItem(raw, i))
      : [];
    const selectedItems = directArr.length
      ? directArr
      : ruState.items
          .filter((it) => it && idSet.has(String(it.id || "")))
          .map((it) => ({ ...it }));
    const payloadItems = selectedItems.length
      ? selectedItems
      : Array.from(idSet).map((id) => ({ id, title: "榜单爆款视频" }));

    if (window.GuaCloneV2 && typeof window.GuaCloneV2.importItemsWithProgress === "function") {
      await window.GuaCloneV2.importItemsWithProgress(payloadItems, { source: "radar" });
      return;
    }
    if (window.GuaCloneV2 && typeof window.GuaCloneV2.enqueueFromRadar === "function") {
      await window.GuaCloneV2.enqueueFromRadar(payloadItems);
      return;
    }
    if (typeof G.switchMode === "function") G.switchMode("clone");
  }

  async function downloadByIds(ids) {
    const G = getG();
    if (!G) return;
    if (!ids || !ids.length) {
      toast("当前所选条目为纯商品榜卡（不含视频流），请勾选带  标记的视频卡片后再下载", true);
      return;
    }
    ruState.downloading = true;
    renderInPlace();
    if (typeof G.updateJobFooter === "function") {
      G.updateJobFooter({ status: "running", percent: 6, title: `批量无水印下载 (${ids.length} 条)`, phase: `正在连接无水印原画流（共 ${ids.length} 条）...` });
    }
    try {
      const res = await G.rpc("radar_download_items", { item_ids: ids, async_job: true });
      if (res && res.job_id) {
        toast(`已启动高速无水印下载（共 ${ids.length} 条），完成后存入「成品目录/选品榜无水印原片」`);
      } else {
        await refreshList({ preserveScroll: true });
        const okCnt = (res && (res.downloaded_count ?? res.succeeded)) || 0;
        toast(`无水印下载完成：成功 ${okCnt} 条，已存入「成品目录/选品榜无水印原片」`);
      }
    } catch (err) {
      if (typeof G.updateJobFooter === "function") {
        G.updateJobFooter({ status: "failed", percent: 0, title: "批量无水印下载", phase: String(err.message || err) });
      }
      toast(`下载失败：${err.message || err}`, true);
    } finally {
      ruState.downloading = false;
      renderInPlace();
    }
  }

  async function exportCurrentRadarCsv() {
    const G = getG();
    if (!G) return;
    const filtered = getFilteredItems();
    if (!filtered.length) {
      toast("当前榜单列表为空，暂无可导出的数据", true);
      return;
    }
    const checkedIds = filtered.filter((it) => ruState.selectedIds.has(it.id)).map((it) => it.id);
    const targetIds = checkedIds.length ? checkedIds : filtered.map((it) => it.id);
    try {
      const res = await G.rpc("radar_export_csv", { item_ids: targetIds });
      if (res && res.path) {
        G.rpc("reveal_file", { path: res.path }, { silent: true }).catch(() => {});
      }
      toast(`已导出 ${res.count} 条爆款选品榜 CSV 表格并在资源管理器定位`);
    } catch (err) {
      toast(`导出榜单 CSV 失败：${err.message || err}`, true);
    }
  }

  async function sendItemsToWatermarkBox(ids) {
    const G = getG();
    if (!G || !ids || !ids.length) {
      toast("请先选择带视频流的条目后再去水印", true);
      return;
    }
    try {
      toast(`正在准备无水印原片并载入「可视化多框去水印」...`);
      const dl = await G.rpc("radar_download_items", { item_ids: ids });
      const dlRecords = (dl && (dl.items || dl.downloaded)) || [];
      const localPaths = dlRecords.map((x) => x.local_video_path || x.path).filter(Boolean);
      if (!localPaths.length) {
        toast("未能下载到本地原片，请确认该条目含有有效视频流", true);
        return;
      }
      await refreshList({ preserveScroll: true });
      if (window.GuaShenjiTools && typeof window.GuaShenjiTools.openVideosInWatermarkBox === "function") {
        await window.GuaShenjiTools.openVideosInWatermarkBox(localPaths);
      }
    } catch (err) {
      toast(`载入去水印工具失败：${err.message || err}`, true);
    }
  }

  async function addPeerToShopMonitor(item) {
    const G = getG();
    if (!G || !item) return;
    const rawShop = String(item.shop_name || item.author_or_shop || "").trim();
    const peerName = (!rawShop || rawShop === "--" || rawShop === "精选带货店铺")
      ? String(item.product_name || item.title || "爆款带货同行").slice(0, 20)
      : rawShop;
    const platRaw = String(item.platform || "douyin").toLowerCase();
    let monPlat = "douyin";
    if (platRaw.includes("kuaishou") || platRaw.includes("jinniu")) monPlat = "kuaishou_jinniu";
    else if (platRaw.includes("wechat") || platRaw.includes("wx")) monPlat = "wechat_channels";
    else if (platRaw.includes("chanmama")) monPlat = "chanmama";

    const candHome = String(item.author_url || item.shop_url || "").trim();
    const shareCand = String(item.share_url || "").trim();
    const isProfileShare = /\/(user|profile|bloggerDetail|authorDetail)\//i.test(shareCand);
    const peerUrl = candHome || (isProfileShare ? shareCand : "");

    try {
      const res = await G.rpc("shop_monitor_add_peer", {
        name: peerName,
        platform: monPlat,
        url_or_id: peerUrl,
        category_note: item.category || item.platform_label || "",
      });
      if (window.GuaShopMonitor && typeof window.GuaShopMonitor.refreshState === "function") {
        window.GuaShopMonitor.refreshState().catch(() => {});
      }
      toast(
        res && res.duplicated
          ? `【${peerName}】已在同行监控列表中，已自动激活监控状态`
          : `已将【${peerName}】加入同行店铺/达人上新监控`
      );
    } catch (err) {
      toast(`加入同行监控失败：${err.message || err}`, true);
    }
  }

  function openImportModal() {
    const G = getG();
    if (!G) return;
    G.openModal({
      title: "导入多平台榜单 Excel/CSV 或批量粘贴视频分享链接",
      width: "560px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px; font-size:12px;">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
            <label style="display:flex; align-items:center; gap:6px;">
              <span>归属榜单：</span>
              <select class="ctrl-select" id="sbrImpPlat">
                ${PLATFORMS.map((p) => `<option value="${esc(p.id)}">${esc(p.short)}</option>`).join("")}
              </select>
            </label>
            <button type="button" class="btn btn-sm" id="sbrImpPickFile">选择 Excel / CSV / JSON 榜单文件</button>
          </div>
          <textarea class="ctrl-input" id="sbrImpText" rows="7" style="width:100%; height:auto; padding:8px; font-family:inherit;" placeholder="支持直接粘贴（一行一条，最多 100 条）：&#10;• 抖音分享口令 / https://www.douyin.com/video/...&#10;• 快手短视频链接 https://v.kuaishou.com/...&#10;• 小红书分享链接 / 微信视频号直链"></textarea>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" id="sbrImpCancel">取消</button>
        <button type="button" class="btn btn-primary" id="sbrImpConfirm">识别并导入榜单池</button>
      `,
    });
    setTimeout(() => {
      const cancelBtn = document.getElementById("sbrImpCancel");
      const pickBtn = document.getElementById("sbrImpPickFile");
      const okBtn = document.getElementById("sbrImpConfirm");
      if (cancelBtn) cancelBtn.onclick = () => G.closeModal();
      if (pickBtn) {
        pickBtn.onclick = async () => {
          const files = await G.pickFiles({ title: "选择罗盘/百应/蝉妈妈/金牛榜单表格", kind: "table" });
          if (files && files[0]) {
            const plat = document.getElementById("sbrImpPlat").value;
            const res = await G.rpc("radar_import_data", { file_path: files[0], platform: plat });
            G.closeModal();
            await refreshList();
            toast(`已导入表格素材（新增 ${(res && res.added) || 0} 条）`);
          }
        };
      }
      if (okBtn) {
        okBtn.onclick = async () => {
          const raw = (document.getElementById("sbrImpText").value || "").trim();
          const plat = document.getElementById("sbrImpPlat").value;
          if (!raw) {
            toast("请先粘贴链接或选择表格文件", true);
            return;
          }
          const res = await G.rpc("radar_import_data", { raw_text: raw, platform: plat });
          G.closeModal();
          await refreshList();
          toast(`已识别导入 ${(res && res.added) || 0} 条视频素材`);
        };
      }
    }, 30);
  }

  function bindEvents(host, filtered, rightVideos) {
    const G = getG();
    if (!G) return;

    const SJ = window.GuaShenjiTools || null;
    const extTopBtn = host.querySelector("#sbrBtnExtGuideTop");
    if (extTopBtn) extTopBtn.onclick = openMv3ExtensionGuideModal;
    host.querySelectorAll("[data-sbr-subtab]").forEach((b) => {
      b.onclick = async () => {
        if (!SJ) return;
        SJ.state.radarSubTab = b.dataset.sbrSubtab;
        if (SJ.state.radarSubTab !== "embedded_browser") syncEmbeddedVisibilityGuard(false);
        if (SJ.state.radarSubTab === "self_picks") await SJ.refreshSelfPicks();
        if (SJ.state.radarSubTab === "roi_calc") await SJ.computeRoiLive();
        render();
      };
    });

    host.querySelectorAll("[data-plat]").forEach((btn) => {
      btn.onclick = () => {
        const pid = btn.dataset.plat;
        ruState.activePlatform = pid;
        if (pid !== "all") {
          ruState.queryPlatform = pid;
          const pObj = getActiveQueryPlatformObj();
          if (pObj.subBoards && pObj.subBoards[0]) ruState.subBoard = pObj.subBoards[0].id;
        }
        render();
      };
    });

    const bSel = host.querySelector("#sbrBrowserSelect");
    if (bSel) {
      bSel.onchange = async () => {
        if (bSel.value === "__pick_custom__") {
          const picked = await G.pickFiles({ title: "选择本机 Chromium 内核浏览器 .exe", filters: "浏览器程序 (*.exe)" });
          if (picked && picked[0]) {
            await G.rpc("radar_save_browser_pref", { preferred_browser: "custom", custom_browser_exe: picked[0] });
          }
          await refreshSessions();
          render();
          return;
        }
        ruState.preferredBrowser = bSel.value;
        await G.rpc("radar_save_browser_pref", { preferred_browser: bSel.value });
        if (window.GuaShopMonitor && typeof window.GuaShopMonitor.refreshState === "function") {
          window.GuaShopMonitor.refreshState().catch(() => {});
        }
        await refreshSessions();
        render();
      };
    }

    const qPlatSel = host.querySelector("#sbrQueryPlatSelect");
    if (qPlatSel) {
      qPlatSel.onchange = () => {
        ruState.queryPlatform = qPlatSel.value;
        const pObj = getActiveQueryPlatformObj();
        if (pObj.subBoards && pObj.subBoards[0]) ruState.subBoard = pObj.subBoards[0].id;
        render();
      };
    }

    const sbSel = host.querySelector("#sbrSubBoardSelect");
    if (sbSel) {
      sbSel.onchange = () => {
        ruState.subBoard = sbSel.value;
        ruState.subBoardExplicitlyChanged = true;
      };
    }

    const catSel = host.querySelector("#sbrCategorySelect");
    if (catSel) catSel.onchange = () => { ruState.category = catSel.value; render(); };

    const sortSel = host.querySelector("#sbrSortSelect");
    if (sortSel) sortSel.onchange = () => { ruState.sortBy = sortSel.value; };

    const kwInp = host.querySelector("#sbrKeywordInput");
    if (kwInp) {
      kwInp.oninput = () => { ruState.searchKeyword = kwInp.value; };
      kwInp.onkeydown = (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          const qb = host.querySelector("#sbrBtnQuery");
          if (qb) qb.click();
        }
      };
    }

    const btnQcCleaner = host.querySelector("#sbrBtnQcCleaner");
    if (btnQcCleaner) {
      btnQcCleaner.onclick = () => {
        if (window.GuaShenjiTools && window.GuaShenjiTools.openQianchuanWasteCleaner) {
          window.GuaShenjiTools.openQianchuanWasteCleaner();
        }
      };
    }

    const btnOpenTab = host.querySelector("#sbrBtnOpenTab");
    if (btnOpenTab) {
      btnOpenTab.onclick = async () => {
        const qPlat = getActiveQueryPlatformObj();
        const sb = (qPlat.subBoards || []).find((x) => x.id === ruState.subBoard);
        const targetUrl = (sb && sb.url) || qPlat.rankUrl || qPlat.url;
        const forceJump = Boolean(ruState.subBoardExplicitlyChanged);
        ruState.subBoardExplicitlyChanged = false;
        try {
          if (ruState.preferredBrowser === "builtin") {
            if (SJ && SJ.state) SJ.state.radarSubTab = "embedded_browser";
            ruState.embedManuallyClosedPlats.delete(qPlat.id);
            ruState.embedFailedPlats.delete(qPlat.id);
            await openOrSwitchEmbeddedTab(qPlat.id, targetUrl, forceJump);
            toast(`已在内嵌真 Edge 工作区打开【${(sb && sb.label) || qPlat.short}】（零风控 · 插件就绪）`);
          } else {
            await G.rpc("radar_launch_system_browser", { platform_id: qPlat.id, url: targetUrl, preferred_browser: ruState.preferredBrowser, enable_autopilot: false });
            toast(`已在独立专窗打开【${(sb && sb.label) || qPlat.short}】（点网页右下角「读取当前页」即可选视频）`);
          }
          setTimeout(refreshSessions, 1200);
        } catch (err) {
          toast(`打开页面失败：${err.message || err}`, true);
        }
      };
    }

    const btnImp = host.querySelector("#sbrBtnImportModal");
    if (btnImp) btnImp.onclick = openImportModal;

    const btnToggleAuto = host.querySelector("#sbrBtnToggleAutoHarvest");
    if (btnToggleAuto) {
      btnToggleAuto.onclick = async () => {
        const nextVal = !ruState.autoHarvestEnabled;
        ruState.autoHarvestEnabled = nextVal;
        renderInPlace();
        try {
          await G.rpc("radar_set_auto_harvest", { auto_harvest_enabled: nextVal }, { silent: true });
          toast(nextVal ? "已开启外挂自动抓取（仅采集带真实视频流的条目）" : "已关闭自动抓取（浏览器翻页不再重复抓取，可随时点「立即抓取」手动采集）");
        } catch (err) {
          toast(`切换自动抓取失败：${err.message || err}`, true);
        }
      };
    }

    const overlayBadge = host.querySelector("#sbrOverlayBadge");
    if (overlayBadge) {
      overlayBadge.onclick = () => {
        G.openModal({
          title: "免安装 · 瓜瓜外挂采集引擎（自动挂载 Edge / Chrome / 内置浏览器）",
          width: "520px",
          bodyHtml: `
            <div style="display:flex; flex-direction:column; gap:10px; font-size:12.5px; line-height:1.65; color:#1E293B;">
              <div style="padding:10px 12px; border-radius:8px; background:#ECFDF5; border:1px solid #A7F3D0; color:#065F46; font-weight:700;">
                 零安装外挂模式已启用：无需手动安装任何浏览器扩展（无开发者模式弹窗干扰）！
              </div>
              <div><strong>1. 自动载入 Edge / 谷歌 Chrome 专窗：</strong>在顶部采集源选 <code>Microsoft Edge 专窗</code> 或 <code>Google Chrome 专窗</code> 点「打开页面」，软件通过底层协议自动在网页右下角挂载 <strong>「 瓜瓜外挂采集 ·  抓取本页回软件」</strong> 悬浮胶囊。</div>
              <div><strong>2. 内置浏览器自动挂载：</strong>切换为 <code>内置多标签常驻浏览器</code> 时，所有平台标签页自动挂载同一套外挂悬浮胶囊。</div>
              <div><strong>3. 不刷新、不跳转、边逛边同步：</strong>您在百应 / 罗盘 / 千川 / 磁力金牛 / 视频号 / 蝉妈妈页面里自由点选任何类目或向下滚动，视频会自动实时同步回本软件（也可点网页右下角悬浮按钮或软件里的「抓取当前页视频」立即提取，<strong>绝不刷新或跳转您当前所在的页面</strong>）。</div>
            </div>
          `,
          footerHtml: `<button type="button" class="btn btn-primary" data-close-modal="1">知道了</button>`,
        });
      };
    }

    const btnQuery = host.querySelector("#sbrBtnQuery");
    if (btnQuery) {
      btnQuery.onclick = async () => {
        const qPlat = getActiveQueryPlatformObj();
        ruState.querying = true;
        render();
        try {
          const explicitSb = Boolean(ruState.subBoardExplicitlyChanged);
          ruState.subBoardExplicitlyChanged = false;
          const res = await G.rpc("radar_query_ranking", {
            platform: qPlat.id,
            sub_board: ruState.subBoard,
            category: ruState.category,
            sort_by: ruState.sortBy,
            keyword: ruState.searchKeyword,
            explicit_subboard: explicitSb,
          });
          await refreshList();
          toast(`【${qPlat.short} · ${ruState.category}】抓取完成：新增 ${(res && res.added) || 0} 条，当前共 ${(res && res.total) || ruState.items.length} 条`);
        } catch (err) {
          if (isNeedLoginError(err)) {
            promptPlatformRelogin(qPlat.id, err.message || String(err));
          } else {
            toast(`${err.message || err}`, true);
          }
        } finally {
          ruState.querying = false;
          render();
        }
      };
    }

    const btnReset = host.querySelector("#sbrBtnReset");
    if (btnReset) {
      btnReset.onclick = () => {
        ruState.category = "全部";
        ruState.searchKeyword = "";
        render();
      };
    }

    host.querySelectorAll("[data-layout]").forEach((b) => {
      b.onclick = () => {
        ruState.layoutMode = b.dataset.layout;
        render();
      };
    });

    host.querySelectorAll("[data-prod-key]").forEach((row) => {
      row.onclick = (e) => {
        if (e.target.closest("button, input")) return;
        ruState.selectedProductKey = row.dataset.prodKey;
        renderInPlace();
      };
    });

    const syncRadarSelectionHeaderDom = () => {
      const curFiltered = getFilteredItems();
      const checkedCnt = curFiltered.filter((it) => ruState.selectedIds.has(it.id)).length;
      const targetPool = checkedCnt > 0 ? curFiltered.filter((it) => ruState.selectedIds.has(it.id)) : curFiltered;
      const playableCnt = targetPool.filter(isVideoCardItem).length;
      const allOn = curFiltered.length > 0 && checkedCnt === curFiltered.length;

      const mChk = host.querySelector("#sbrMasterSelectAllChk");
      if (mChk) {
        mChk.checked = allOn;
        const sp = mChk.parentElement && mChk.parentElement.querySelector("span");
        if (sp) sp.textContent = `全选当前 (${checkedCnt}/${curFiltered.length})`;
      }
      const bAll = host.querySelector("#sbrBtnSelectAll");
      if (bAll) bAll.textContent = allOn ? "取消全选" : "一键全选";
      const bDel = host.querySelector("#sbrBtnDeleteSelected");
      if (bDel) {
        bDel.disabled = checkedCnt === 0;
        bDel.textContent = `删除所选 (${checkedCnt})`;
        bDel.style.cssText = checkedCnt ? "color:#DC2626; border-color:#FCA5A5; background:#FEF2F2; font-weight:700;" : "";
      }
      const bDl = host.querySelector("#sbrBtnBatchDownload");
      if (bDl && !ruState.downloading) bDl.textContent = `批量无水印下载 (${playableCnt})`;
      const bFis = host.querySelector("#sbrBtnSendFission");
      if (bFis) bFis.textContent = `送入一刀不剪 · 1改N裂变 (${playableCnt})`;
      const bCln = host.querySelector("#sbrBtnSendClone");
      if (bCln) bCln.textContent = `送入 1:1 爆款复刻 (${playableCnt})`;

      const groupsNow = buildProductGroups(curFiltered);
      host.querySelectorAll(".sbr-grp-chk").forEach((gc) => {
        const gObj = groupsNow.find((x) => x.key === gc.dataset.grpKey);
        if (gObj) {
          gc.checked = gObj.videos.length > 0 && gObj.videos.every((v) => ruState.selectedIds.has(v.id));
        }
      });
    };

    host.querySelectorAll(".sbr-grp-chk").forEach((gChk) => {
      gChk.onchange = (e) => {
        e.stopPropagation();
        const groups = buildProductGroups(filtered);
        const g = groups.find((x) => x.key === gChk.dataset.grpKey);
        if (!g) return;
        const changedIds = new Set(g.videos.map((v) => v.id));
        g.videos.forEach((v) => {
          if (gChk.checked) ruState.selectedIds.add(v.id);
          else ruState.selectedIds.delete(v.id);
        });
        host.querySelectorAll(".sbr-chk").forEach((c) => {
          if (changedIds.has(c.dataset.id)) c.checked = Boolean(gChk.checked);
        });
        syncRadarSelectionHeaderDom();
      };
    });

    const findGroupFirstItem = (prodKey) => {
      const groups = buildProductGroups(getFilteredItems());
      const g = groups.find((x) => x.key === prodKey);
      return (g && g.videos && g.videos[0]) || null;
    };

    host.querySelectorAll("[data-same-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.dataset.sameProd);
        if (hit) searchSameStyle(hit);
      };
    });

    host.querySelectorAll("[data-copy-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.dataset.copyProd);
        if (hit) copyItemTitleOrLink(hit);
      };
    });

    host.querySelectorAll(".sbr-chk").forEach((chk) => {
      chk.onchange = () => {
        const id = chk.dataset.id;
        if (chk.checked) ruState.selectedIds.add(id);
        else ruState.selectedIds.delete(id);
        syncRadarSelectionHeaderDom();
      };
    });

    const toggleAllFiltered = () => {
      const allSelected = filtered.length > 0 && filtered.every((it) => ruState.selectedIds.has(it.id));
      filtered.forEach((it) => {
        if (allSelected) ruState.selectedIds.delete(it.id);
        else ruState.selectedIds.add(it.id);
      });
      host.querySelectorAll(".sbr-chk").forEach((c) => {
        c.checked = !allSelected;
      });
      syncRadarSelectionHeaderDom();
    };

    const masterChk = host.querySelector("#sbrMasterSelectAllChk");
    if (masterChk) masterChk.onchange = toggleAllFiltered;

    const btnSelAll = host.querySelector("#sbrBtnSelectAll");
    if (btnSelAll) btnSelAll.onclick = toggleAllFiltered;

    const btnDelSel = host.querySelector("#sbrBtnDeleteSelected");
    if (btnDelSel) {
      btnDelSel.onclick = async () => {
        const delIds = filtered.filter((it) => ruState.selectedIds.has(it.id)).map((it) => it.id);
        if (!delIds.length) return;
        await G.rpc("radar_delete_items", { item_ids: delIds, clear_all: false });
        delIds.forEach((id) => ruState.selectedIds.delete(id));
        await refreshList({ preserveScroll: true });
        toast(`已一键删除所选 ${delIds.length} 条视频`);
      };
    }

    const btnSelGrp = host.querySelector("#sbrBtnSelectGroup");
    if (btnSelGrp) {
      btnSelGrp.onclick = () => {
        const allGrpOn = rightVideos.length > 0 && rightVideos.every((it) => ruState.selectedIds.has(it.id));
        rightVideos.forEach((it) => {
          if (allGrpOn) ruState.selectedIds.delete(it.id);
          else ruState.selectedIds.add(it.id);
        });
        renderInPlace();
      };
    }

    const btnClear = host.querySelector("#sbrBtnClearList");
    if (btnClear) {
      btnClear.onclick = async () => {
        await G.rpc("radar_clear_items", { clear_all: true });
        ruState.selectedIds.clear();
        await refreshList();
        toast("已清空选品榜单池");
      };
    }

    const pickTargetIds = (requireVideo = true) => {
      const checkedItems = filtered.filter((it) => ruState.selectedIds.has(it.id));
      const pool = checkedItems.length ? checkedItems : rightVideos;
      const valid = requireVideo ? pool.filter(isVideoCardItem) : pool;
      return valid.map((it) => it.id);
    };

    const btnExportCsv = host.querySelector("#sbrBtnExportCsv");
    if (btnExportCsv) btnExportCsv.onclick = () => exportCurrentRadarCsv();

    const btnDl = host.querySelector("#sbrBtnBatchDownload");
    if (btnDl) btnDl.onclick = () => downloadByIds(pickTargetIds());

    const btnFis = host.querySelector("#sbrBtnSendFission");
    if (btnFis) btnFis.onclick = () => sendItemsToFission(pickTargetIds());

    const btnCln = host.querySelector("#sbrBtnSendClone");
    if (btnCln) btnCln.onclick = () => sendItemsToClone(pickTargetIds());

    host.querySelectorAll("[data-preview-id]").forEach((b) => {
      b.onclick = () => {
        const hit = ruState.items.find((x) => x.id === b.dataset.previewId);
        if (hit) openVideoPreviewModal(hit);
      };
    });

    host.querySelectorAll("[data-fission-id]").forEach((b) => {
      b.onclick = () => sendItemsToFission([b.dataset.fissionId]);
    });

    host.querySelectorAll("[data-clone-id]").forEach((b) => {
      b.onclick = () => sendItemsToClone([b.dataset.cloneId]);
    });

    host.querySelectorAll("[data-dl-id]").forEach((b) => {
      b.onclick = () => downloadByIds([b.dataset.dlId]);
    });

    host.querySelectorAll("[data-open-dl-id]").forEach((b) => {
      b.onclick = () => openDownloadedFile(b.dataset.openDlId, false);
    });

    host.querySelectorAll("[data-reveal-dl-id]").forEach((b) => {
      b.onclick = () => openDownloadedFile(b.dataset.revealDlId, true);
    });

    host.querySelectorAll("[data-viewprod-id]").forEach((b) => {
      b.onclick = () => {
        const hit = ruState.items.find((x) => x.id === b.getAttribute("data-viewprod-id"));
        if (hit && window.GuaShenjiTools && window.GuaShenjiTools.viewProductDetail) {
          window.GuaShenjiTools.viewProductDetail(hit);
        }
      };
    });

    host.querySelectorAll("[data-copylink-id]").forEach((b) => {
      b.onclick = () => {
        const hit = ruState.items.find((x) => x.id === b.getAttribute("data-copylink-id"));
        if (hit && window.GuaShenjiTools && window.GuaShenjiTools.copyProductLink) {
          window.GuaShenjiTools.copyProductLink(hit);
        }
      };
    });

    host.querySelectorAll("[data-insight-id]").forEach((b) => {
      b.onclick = () => {
        const hit = ruState.items.find((x) => x.id === b.dataset.insightId);
        if (hit && window.GuaShenjiTools) window.GuaShenjiTools.openProductInsightModal(hit);
      };
    });

    host.querySelectorAll("[data-img1688-id]").forEach((b) => {
      b.onclick = () => {
        const hit = ruState.items.find((x) => x.id === b.dataset.img1688Id);
        if (hit && window.GuaShenjiTools && window.GuaShenjiTools.search1688ByImage) {
          window.GuaShenjiTools.search1688ByImage(hit);
        }
      };
    });

    host.querySelectorAll("[data-selfpick-id]").forEach((b) => {
      b.onclick = () => {
        const hit = ruState.items.find((x) => x.id === b.dataset.selfpickId);
        if (hit && window.GuaShenjiTools) window.GuaShenjiTools.addProductToSelfPicks(hit);
      };
    });

    host.querySelectorAll("[data-monitor-id]").forEach((b) => {
      b.onclick = () => {
        const hit = ruState.items.find((x) => x.id === b.dataset.monitorId);
        if (hit) addPeerToShopMonitor(hit);
      };
    });

    host.querySelectorAll("[data-wmbox-id]").forEach((b) => {
      b.onclick = () => sendItemsToWatermarkBox([b.dataset.wmboxId]);
    });

    host.querySelectorAll("[data-view-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.getAttribute("data-view-prod"));
        if (hit && window.GuaShenjiTools && window.GuaShenjiTools.viewProductDetail) {
          window.GuaShenjiTools.viewProductDetail(hit);
        }
      };
    });

    host.querySelectorAll("[data-copylink-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.getAttribute("data-copylink-prod"));
        if (hit && window.GuaShenjiTools && window.GuaShenjiTools.copyProductLink) {
          window.GuaShenjiTools.copyProductLink(hit);
        }
      };
    });

    host.querySelectorAll("[data-insight-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.dataset.insightProd);
        if (hit && window.GuaShenjiTools) window.GuaShenjiTools.openProductInsightModal(hit);
      };
    });

    host.querySelectorAll("[data-selfpick-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.dataset.selfpickProd);
        if (hit && window.GuaShenjiTools) window.GuaShenjiTools.addProductToSelfPicks(hit);
      };
    });

    host.querySelectorAll("[data-monitor-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.dataset.monitorProd);
        if (hit) addPeerToShopMonitor(hit);
      };
    });

    host.querySelectorAll("[data-img1688-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.getAttribute("data-img1688-prod"));
        if (hit && window.GuaShenjiTools && window.GuaShenjiTools.search1688ByImage) {
          window.GuaShenjiTools.search1688ByImage(hit);
        }
      };
    });

    host.querySelectorAll("[data-1688-prod]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const hit = findGroupFirstItem(b.getAttribute("data-1688-prod"));
        if (hit && window.GuaShenjiTools) {
          window.GuaShenjiTools.search1688ForQueries([hit.product_name || hit.title]);
        }
      };
    });
  }

  function renderInPlace() {
    const host = document.getElementById("panel-radar_uncut");
    if (!host) return;
    const activeEl = document.activeElement;
    if (
      activeEl &&
      host.contains(activeEl) &&
      (activeEl.tagName === "INPUT" || activeEl.tagName === "TEXTAREA" || activeEl.tagName === "SELECT") &&
      activeEl.type !== "checkbox"
    ) {
      return;
    }
    const scrollSel = ".sbr-scroll, [style*='overflow-y:auto']";
    const scrollTops = Array.from(host.querySelectorAll(scrollSel)).map((el) => el.scrollTop);
    render();
    const afterScrolls = Array.from(host.querySelectorAll(scrollSel));
    scrollTops.forEach((st, i) => {
      if (afterScrolls[i]) afterScrolls[i].scrollTop = st;
    });
  }

  async function refreshSessions() {
    const G = getG();
    if (!G) return;
    try {
      const res = await G.rpc("radar_account_sessions", {}, { silent: true });
      if (res && res.ok) {
        ruState.preferredBrowser = res.preferred_browser || ruState.preferredBrowser;
        if (Array.isArray(res.available_browsers) && res.available_browsers.length) {
          ruState.availableBrowsers = res.available_browsers;
        }
        if (Array.isArray(res.sessions)) ruState.sessions = res.sessions;
        if (Array.isArray(res.categories) && res.categories.length) ruState.categories = res.categories;
      }
    } catch (_) {}
  }

  async function refreshList(opts = {}) {
    const G = getG();
    if (!G) return;
    const preserve = Boolean(opts && opts.preserveScroll);
    try {
      // Render ranking items immediately (<15ms), while refreshing online session badges non-blockingly in parallel
      const sessPromise = refreshSessions().then(() => renderInPlace()).catch(() => {});
      const listRes = await G.rpc("radar_list", {}, { silent: true });
      if (listRes && Number(listRes.live_mcp_port || 0) > 0) {
        ruState.liveHttpPort = Number(listRes.live_mcp_port);
      }
      if (listRes && Number(listRes.sync_revision || 0) >= 0) {
        ruState.syncRevision = Number(listRes.sync_revision || 0);
      }
      if (listRes && typeof listRes.auto_harvest_enabled === "boolean") {
        ruState.autoHarvestEnabled = listRes.auto_harvest_enabled;
      }
      if (listRes && Array.isArray(listRes.items)) {
        ruState.items = listRes.items.map((raw, i) => normalizeItem(raw, i));
      }
      if (preserve) renderInPlace();
      else render();
      void sessPromise;
    } catch (_) {
      if (preserve) renderInPlace();
      else render();
    }
  }

  function setActivePlatformFilter(platId) {
    if (window.GuaShenjiTools && window.GuaShenjiTools.state) {
      window.GuaShenjiTools.state.radarSubTab = "embedded_browser";
    }
    const supportedEmbedIds = new Set(["compass", "buyin", "chanmama", "qianchuan", "kuaishou_jinniu", "wechat_channels"]);
    let targetEmbed = "";
    if (platId) {
      let norm = String(platId).toLowerCase();
      if (norm === "jinniu" || norm === "kuaishou_shop") norm = "kuaishou_jinniu";
      if (norm === "wx_channels") norm = "wechat_channels";
      ruState.activePlatform = norm;
      if (norm !== "all") {
        ruState.queryPlatform = norm;
        const pObj = getActiveQueryPlatformObj();
        if (pObj && pObj.subBoards && pObj.subBoards[0]) {
          ruState.subBoard = pObj.subBoards[0].id;
        }
      }
      if (supportedEmbedIds.has(norm)) {
        targetEmbed = norm;
      }
    }
    if (targetEmbed) {
      ruState.embedManuallyClosedPlats.delete(targetEmbed);
      ruState.embedFailedPlats.delete(targetEmbed);
      openOrSwitchEmbeddedTab(targetEmbed, "", false);
      return;
    }
    render();
    refreshList();
  }

  let _liveSyncSubscribed = false;
  let _liveSyncDebounce = null;
  let _liveSyncPollTimer = null;

  function subscribeLiveAutoSync() {
    if (_liveSyncSubscribed) return;
    const G = getG();
    if (!G) {
      setTimeout(subscribeLiveAutoSync, 250);
      return;
    }
    _liveSyncSubscribed = true;

    if (typeof G.onEvent === "function") {
      G.onEvent((typeOrEvt, maybeData) => {
        const evtType = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
        const d = typeof typeOrEvt === "string"
          ? (maybeData && typeof maybeData === "object" ? maybeData : {})
          : ((typeOrEvt && (typeOrEvt.data || typeOrEvt)) || {});
        if (!evtType) return;
        if (evtType === "switch_embedded_browser_tab") {
          const targetPlat = String(d.platform_id || "buyin").trim() || "buyin";
          if (typeof G.switchMode === "function") G.switchMode("radar_uncut");
          if (window.GuaShenjiTools && window.GuaShenjiTools.state) {
            window.GuaShenjiTools.state.radarSubTab = "embedded_browser";
          }
          ruState.embedManuallyClosedPlats.delete(targetPlat);
          ruState.embedFailedPlats.delete(targetPlat);
          openOrSwitchEmbeddedTab(targetPlat, "", false).then(() => {
            toast("已切换至「百应罗盘（达人端）」：扫码登录一次后切回「抖音罗盘」即可跨端透视全部商品受众画像！");
          });
          return;
        }
        if (evtType === "browser_batch_video_action") {
          const target = String(d.target || "fission");
          const ids = Array.isArray(d.item_ids) ? d.item_ids : [];
          const directItems = Array.isArray(d.items) ? d.items : [];
          if (target === "fission" && ids.length) {
            syncEmbeddedVisibilityGuard(false);
            sendItemsToFission(ids, directItems);
          } else if (target === "clone" && ids.length) {
            syncEmbeddedVisibilityGuard(false);
            sendItemsToClone(ids, directItems);
          } else if (target === "download" && ids.length) {
            toast(`已启动所选 ${ids.length} 条无水印原片后台下载`);
          }
          refreshList({ preserveScroll: true }).catch(() => {});
          return;
        }
        if (evtType === "radar_harvest_prefs_changed") {
          if (typeof d.auto_harvest_enabled === "boolean") {
            ruState.autoHarvestEnabled = d.auto_harvest_enabled;
            renderInPlace();
          }
          return;
        }
        if (evtType === "radar_sniffed" || evtType === "radar_items_updated") {
          const tot = Number(d.total || 0);
          ruState.lastAutoSyncLabel = `外挂已实时自动同步 ${tot ? ` (共 ${tot} 条)` : ""}`;
          if (_liveSyncDebounce) clearTimeout(_liveSyncDebounce);
          _liveSyncDebounce = setTimeout(() => {
            refreshList({ preserveScroll: true });
          }, 120);
        } else if (evtType === "radar_item_duration") {
          const hit = ruState.items.find((x) => x.id === d.item_id);
          if (hit && Number(d.duration || 0) > 0) {
            hit.duration = Number(d.duration);
            renderInPlace();
          }
        } else if (evtType === "self_picks_updated") {
          if (window.GuaShenjiTools && typeof window.GuaShenjiTools.refreshSelfPicks === "function") {
            window.GuaShenjiTools.refreshSelfPicks().then(() => renderInPlace());
          }
        } else if (evtType === "radar_session_changed") {
          refreshSessions().then(() => renderInPlace());
        } else if (evtType === "native_preview_action") {
          const actId = String(d.item_id || "").trim();
          const srcMod = String(d.source_module || "").trim();
          const localP = String(d.local_path || "").trim();
          const remoteU = String(d.video_url || d.share_url || "").trim();
          const shareU = String(d.share_url || d.video_url || "").trim();
          const coverU = String(d.cover_url || "").trim();
          const decKey = String(d.decode_key || "").trim();
          const vTitle = String(d.title || "视频素材").trim();
          const SM = window.GuaShopMonitor;
          const peerHit = actId && SM && typeof SM.getPeerVideoById === "function" ? SM.getPeerVideoById(actId) : null;
          const radarHit = actId ? ruState.items.find((x) => x.id === actId) : null;

          if (d.action === "relogin") {
            const rawPid = String(d.platform || (radarHit && radarHit.platform) || (peerHit && peerHit.platform) || getActiveQueryPlatformObj().id);
            const pidNormMap = {
              douyin_shop: "douyin",
              kuaishou: "kuaishou_jinniu",
              kuaishou_shop: "kuaishou_jinniu",
              jinniu: "kuaishou_jinniu",
              wx_channels: "wechat_channels",
              chanmama_shop: "chanmama",
            };
            const pid = pidNormMap[rawPid] || rawPid;
            promptPlatformRelogin(pid, `【${d.platform_label || "当前平台"}】视频签名已过期或登录已失效，请重新登录并刷新最新列表`);
            return;
          }

          if (peerHit || srcMod === "peer_monitor") {
            if (!SM) return;
            const pvObj = peerHit || { id: actId, title: vTitle, local_path: localP, video_url: remoteU, decode_key: decKey };
            if (d.action === "download" && pvObj.id) SM.downloadPeerVideosByIds([pvObj.id]);
            else if (d.action === "fission") SM.sendVideosToUncut([pvObj]);
            else if (d.action === "clone") SM.sendVideoToClone(pvObj);
            return;
          }

          if (radarHit || actId.startsWith("rad_")) {
            const targetRid = (radarHit && radarHit.id) || actId;
            if (d.action === "download") downloadByIds([targetRid]);
            else if (d.action === "fission") sendItemsToFission([targetRid]);
            else if (d.action === "clone") sendItemsToClone([targetRid]);
            return;
          }

          // Local tools / Uncut materials or outputs / Browser inline `[复刻 / 裂变]` button
          if (d.action === "fission") {
            if (localP && window.GuaShenjiTools && typeof window.GuaShenjiTools.sendLocalVideosToFissionTab === "function") {
              window.GuaShenjiTools.sendLocalVideosToFissionTab([localP]);
            } else if ((remoteU || actId) && window.GuaUncutFission && typeof window.GuaUncutFission.importFromRadar === "function") {
              if (typeof G.switchMode === "function") G.switchMode("uncut_fission");
              window.GuaUncutFission.importFromRadar([
                { id: actId, title: vTitle, local_video_path: localP, video_url: remoteU, share_url: shareU, cover_url: coverU, decode_key: decKey },
              ]);
            }
          } else if (d.action === "clone" && (localP || remoteU || actId)) {
            if (window.GuaCloneV2 && typeof window.GuaCloneV2.importItemsWithProgress === "function") {
              window.GuaCloneV2.importItemsWithProgress(
                [
                  {
                    id: actId,
                    title: vTitle,
                    local_video_path: localP,
                    downloaded: Boolean(localP),
                    video_url: remoteU,
                    share_url: shareU,
                    cover_url: coverU,
                    decode_key: decKey,
                  },
                ],
                { source: actId.startsWith("rad_") ? "radar" : "preview" }
              );
            } else if (window.GuaCloneV2 && typeof window.GuaCloneV2.loadReferenceIntoSingle === "function") {
              window.GuaCloneV2.loadReferenceIntoSingle({
                title: vTitle,
                local_video_path: localP,
                video_url: remoteU,
              });
            }
          } else if (d.action === "download" && remoteU) {
            G.rpc("uncut_parse_and_download_links", { raw_text: remoteU, decode_key: decKey })
              .then(() => toast("已无水印下载原片至本地素材池"))
              .catch((err) => toast(`下载失败：${err.message || err}`, true));
          }
        }
      });
    }

    if (!_liveSyncPollTimer) {
      _liveSyncPollTimer = setInterval(async () => {
        const panel = document.getElementById("panel-radar_uncut");
        if (!panel || !panel.classList.contains("is-active") || ruState.querying) return;
        try {
          const ping = await G.rpc("radar_sync_ping", {}, { silent: true });
          if (!ping || !ping.ok) return;
          if (Number(ping.live_mcp_port || 0) > 0) ruState.liveHttpPort = Number(ping.live_mcp_port);
          const revChanged = Number(ping.sync_revision || 0) !== ruState.syncRevision;
          const cntChanged = Number(ping.total_items || 0) !== ruState.items.length;
          if (revChanged || cntChanged) {
            ruState.lastAutoSyncLabel = `外挂已实时自动同步  (共 ${ping.total_items || 0} 条)`;
            await refreshList({ preserveScroll: true });
          }
          const SJ = window.GuaShenjiTools;
          if (SJ && SJ.state && Number(ping.self_picks_count || 0) !== SJ.state.selfPicks.length) {
            await SJ.refreshSelfPicks();
            renderInPlace();
          }
        } catch (_) {}
      }, 2200);
    }
  }

  function init() {
    subscribeLiveAutoSync();
    if (ruState.initialized) {
      refreshList();
      return;
    }
    ruState.initialized = true;
    render();
    if (window.GuaShenjiTools && typeof window.GuaShenjiTools.refreshSelfPicks === "function") {
      window.GuaShenjiTools.refreshSelfPicks().then(() => refreshList());
    } else {
      refreshList();
    }
  }

  function getItemById(id) {
    return ruState.items.find((x) => x.id === id) || null;
  }

  function getFirstItemByGroupKey(prodKey) {
    const groups = buildProductGroups(getFilteredItems());
    const g = groups.find((x) => x.key === prodKey);
    return (g && g.videos && g.videos[0]) || null;
  }

  async function deleteSelectedVisible() {
    const G = getG();
    if (!G) return;
    const delIds = getFilteredItems().filter((it) => ruState.selectedIds.has(it.id)).map((it) => it.id);
    if (!delIds.length) return;
    await G.rpc("radar_delete_items", { item_ids: delIds, clear_all: false });
    delIds.forEach((id) => ruState.selectedIds.delete(id));
    await refreshList({ preserveScroll: true });
    toast(`已一键删除所选 ${delIds.length} 条记录`);
  }

  function getSelectedVisibleCount() {
    return getFilteredItems().filter((it) => ruState.selectedIds.has(it.id)).length;
  }

  window.GuaRadarUncut = {
    init,
    refreshList,
    renderInPlace,
    refreshSessions,
    syncEmbeddedVisibility: syncEmbeddedVisibilityGuard,
    openImportModal,
    openVideoPreviewModal,
    setActivePlatformFilter,
    getItemById,
    getFirstItemByGroupKey,
    sendItemsToFission,
    sendItemsToClone,
    sendItemsToWatermarkBox,
    addPeerToShopMonitor,
    exportCurrentRadarCsv,
    downloadByIds,
    openDownloadedFile,
    deleteItemById,
    deleteSelectedVisible,
    getSelectedVisibleCount,
    copyItemTitleOrLink,
    searchSameStyle,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => setTimeout(init, 80));
  } else {
    setTimeout(init, 80);
  }
})();
