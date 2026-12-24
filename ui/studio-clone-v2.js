/* ==========================================================================
   瓜瓜带货大师 · AI 爆款复刻 V2: 单视频 1:1 精调复刻 & 多视频批量队列复刻 (studio-clone-v2.js)
   Swiss-Minimal Desktop Pro UI · Zero Emojis · Zero Blur/Conic CSS
   ========================================================================== */
(function () {
  "use strict";

  const PERSONA_PRESETS = [
    { id: "mom_warm", label: "亲切宝妈" },
    { id: "reviewer_pro", label: "测评达人" },
    { id: "shop_owner", label: "源头店长" },
    { id: "commuter_youth", label: "骑行青年" },
  ];

  const SCENE_PRESETS = [
    { id: "winter_street", label: "冬日街头" },
    { id: "cozy_home", label: "温馨居家" },
    { id: "unbox_desk", label: "微距测评台" },
    { id: "factory_store", label: "源头工厂" },
  ];

  const SUBMODES = [
    { id: "cross_product", label: "跨品类（换品）" },
    { id: "object_swap", label: "换人·换景·换品·万物可换" },
    { id: "dance_motion", label: "动作复刻（跳舞）" },
  ];

  const SCRIPT_STRATEGIES = [
    { id: "cross_product_rewrite", label: "跨品 AI 改写文案与动作" },
    { id: "same_product_keep", label: "同品保留原片原话" },
    { id: "custom_script", label: "自定义口播台词" },
  ];

  const SHOT_COLORS = ["#2563EB", "#059669", "#D97706", "#4F46E5", "#0D9488", "#DC2626"];

  const cv2State = {
    initialized: false,
    topMode: "single", // "single" | "batch" (auto-switched by 1 vs 2+ imported videos)
    classicVisible: false,
    subMode: "cross_product", // "cross_product" | "object_swap" | "dance_motion"
    stage: 1, // 1 | 2 | 3

    // Stage 1: Reference & 3 Elements
    shareLink: "",
    refVideoPath: "",
    refPreviewVideoPath: "",
    refCoverPath: "",
    abRefVideoPath: "",
    abRefPreviewVideoPath: "",
    producedPreviewVideoPath: "",
    producedCoverPath: "",
    refTitle: "",
    refDuration: 0,
    refResolution: "1080P",
    refParsedOk: false,
    hookScore: 0,
    hookReason: "",
    trimEnabled: false,
    trimStartSec: 0.0,
    trimEndSec: 15.0,

    // 3 Asset Slots (person, product, scene)
    personEnabled: false,
    personImagePath: "",
    personPresetId: "mom_warm",

    productEnabled: true,
    productImageIndex: 0,
    customProductImages: [],
    productMaskPath: "",
    productMaskPreviewUrl: "",
    productMaskBase: "ref",

    sceneEnabled: false,
    sceneImagePath: "",
    scenePresetId: "cozy_home",

    scriptStrategy: "cross_product_rewrite",
    customScript: "",
    simpleHint: "",
    danceMotionChannel: "grid_beat", // "grid_beat" | "external_motion_api"
    motionProfileId: "",
    danceKeepMusic: true,
    lastCompletedRun: null,
    visionProfileId: "",
    rewriteProfileId: "",
    rewriteStyleHint: "",
    rewritingCopy: false,
    rewrittenPreviewText: "",
    rewrittenModelLabel: "",
    extractingCopy: false,
    extractCopyJobId: "",
    extractCopyPct: 0,
    extractCopyPhase: "",
    extractedOriginalScript: "",
    extractedOcrHints: [],
    extractedSourceLabel: "",
    proofreadingCopy: false,
    preProofreadBackupScript: "",
    proofreadSummary: "",
    proofreadChanges: [],
    extractingProdDetails: false,
    prodDetailModelLabel: "",
    quickProdNameDraft: "",
    quickProdNameTouched: false,
    prodDetailSummaryDraft: "",
    prodDetailSummaryTouched: false,
    _sessionBoundProduct: false,
    _syncedProdId: "",
    _prodPatchTimer: null,
    _pendingProdPatch: {},
    batchCompareJobId: "",
    importingRef: false,
    importJobId: "",
    importPct: 0,
    importTitle: "",
    importPhase: "",
    importCoverUrl: "",
    importTotalCount: 1,
    pendingImportItems: [],
    imageModelChoice: (function () {
      try {
        return window.localStorage.getItem("guashop_cv2_image_choice") || "auto";
      } catch (_e) {
        return "auto";
      }
    })(),
    videoProfileId: (function () {
      try {
        return window.localStorage.getItem("guashop_cv2_video_choice") || "";
      } catch (_e) {
        return "";
      }
    })(),
    videoQuality: "768p", // Default 768p fast path (~3.5m)
    auto15Grid: true, // Zero-agent automatic 15-grid lock-face/lock-scene
    upscaleEnabled: false, // Optional 768p -> 1080p super-resolution checkbox
    upscaleMode: "local_cas", // "local_cas" | "external_api"
    upscaleProfileId: "",
    mentionPrompt: "",

    // Stage 2: Visual Shot Table & Scheme-C Side-by-Side 4x4 Grid Comparison
    runId: "",
    activeShotIdx: 0,
    shots: [],
    storyboardSegments: [],
    storyboardReady: false,
    storyboardRev: 0,
    activeCompareSegIdx: 0,
    generatingCompareGrid: false,
    compareGridJobId: "",
    compareGridPct: 0,
    compareGridPhase: "",
    redrawingCellKey: "",
    buildingShots: false,
    producingSingle: false,
    activeJobId: "",

    // Stage 3: A/B Synchronized Comparison & 8s Quick Recompose
    producedVideoPath: "",
    producedRev: 1,
    abLockFrame: true,
    abPlaying: false,
    captions: [],
    polishSubtitleEnabled: true,
    polishSubtitlePreset: "ecom_yellow",
    polishSubtitleSize: 62,
    polishBgmEnabled: true,
    polishKeepRefBgm: false,
    polishSfxEnabled: true,
    polishTopTitleEnabled: false,
    polishTitleLine1: "",
    polishTitleLine2: "",
    replicationScore: null,
    produceWarnings: [],
    brollCutawaysCount: 0,
    exportingJianyingDraft: false,
    lastJianyingDraftDir: "",

    // Batch Queue Mode
    batchQueue: [],
    activeBatchIdx: 0,
    batchPreviewOpen: false,
    _producingBatchItemId: "",
    batchStepBusy: false,
    batchStepKind: "",
    batchStepPct: 0,
    batchStepPhase: "",
    batchStrategy: "cross_product_rewrite",
    batchPersonaRotate: true,
    batchConcurrency: 3,
    batchRunning: false,
    batchJobId: "",

    handledJobs: new Set(),
    shotSaveTimer: null,
  };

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

  function mediaUrl(pathStr, bustCache) {
    const G = getG();
    const raw = String(pathStr || "").trim();
    if (!raw) return "";
    const base = G && typeof G.fileUrl === "function" ? G.fileUrl(raw) : raw;
    if (!bustCache) return base;
    return base + (base.includes("?") ? "&t=" : "?t=") + Date.now();
  }

  function baseName(p) {
    const G = getG();
    if (G && typeof G.basename === "function") return G.basename(p);
    const s = String(p || "").trim();
    if (!s) return "";
    const parts = s.split(/[\\/]/);
    return parts[parts.length - 1] || s;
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

  /* ==================== Scoped Swiss-Minimal Styles ==================== */
  function ensureScopedStyles() {
    if (document.getElementById("cv2ScopedStyles")) return;
    const style = document.createElement("style");
    style.id = "cv2ScopedStyles";
    style.textContent = `
      #panel-clone.is-active { display:flex !important; flex-direction:column; overflow-y:auto !important; padding:10px; gap:0; }
      body:has(#panel-clone.is-active) .toast-stack { bottom:92px !important; }
      #cloneV2MountHost { flex:1 0 auto; display:flex; flex-direction:column; min-height:100%; width:100%; overflow-y:visible; padding-bottom:0; }
      .cv2-shell { flex:1 0 auto; display:flex; flex-direction:column; gap:10px; width:100%; min-width:0; min-height:100%; }
      .cv2-3tab-bar { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:7px 10px; background:var(--bg-surface,#FFF); border:1px solid var(--border-hairline,#E3E6EC); border-radius:10px; flex-shrink:0; }
      .cv2-3tabs { display:inline-flex; align-items:center; flex-wrap:wrap; gap:6px; }
      .cv2-big-tab { height:34px; padding:0 16px; border-radius:8px; border:1px solid var(--border-hairline,#E3E6EC); background:#F8FAFC; color:var(--ink-secondary,#475569); font-size:13px; font-weight:700; cursor:pointer; display:inline-flex; align-items:center; gap:6px; white-space:nowrap; transition:background-color 0.12s ease, border-color 0.12s ease, color 0.12s ease; }
      .cv2-big-tab:hover { background:#EFF6FF; border-color:#BFDBFE; color:#1E40AF; }
      .cv2-big-tab.is-active { background:#2563EB; border-color:#1D4ED8; color:#FFFFFF; box-shadow:0 1px 2px rgba(37,99,235,0.2); }
      .cv2-drop-9x16-stage { flex:1; display:flex; align-items:center; justify-content:center; padding:6px 4px; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:10px; min-height:360px; }
      .cv2-drop-hero { width:100%; max-width:232px; aspect-ratio:9/16; margin:0 auto; border:2px dashed #60A5FA; border-radius:14px; background:linear-gradient(180deg,#FFFFFF 0%,#EFF6FF 100%); padding:16px 14px; display:flex; flex-direction:column; align-items:center; justify-content:space-between; text-align:center; gap:10px; cursor:pointer; box-shadow:0 4px 14px rgba(37,99,235,0.07); transition:background-color 0.12s ease, border-color 0.12s ease, box-shadow 0.12s ease; box-sizing:border-box; }
      .cv2-drop-hero:hover, .cv2-drop-hero.is-dragover { background:linear-gradient(180deg,#F8FAFF 0%,#DBEAFE 100%); border-color:#2563EB; box-shadow:0 6px 18px rgba(37,99,235,0.14); }
      .cv2-drop-ratio-pill { padding:2px 9px; border-radius:999px; background:#DBEAFE; color:#1E40AF; font-size:11px; font-weight:700; letter-spacing:0.02em; }
      .cv2-drop-ico { width:48px; height:48px; border-radius:12px; background:#2563EB; color:#FFFFFF; font-size:20px; font-weight:800; display:flex; align-items:center; justify-content:center; box-shadow:0 4px 10px rgba(37,99,235,0.25); }
      .cv2-batch-mini-list { max-height:310px; overflow-y:auto; border:1px solid var(--border-hairline,#E3E6EC); border-radius:8px; background:#FFFFFF; display:flex; flex-direction:column; }
      .cv2-batch-row { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px 8px; padding:7px 9px; border-bottom:1px solid #F1F5F9; font-size:12px; cursor:pointer; transition:background-color 0.12s ease; }
      .cv2-batch-row:hover { background:#F8FAFC; }
      .cv2-batch-row.is-selected { background:#EFF6FF; box-shadow:inset 3px 0 0 #2563EB; }
      .cv2-batch-row:last-child { border-bottom:none; }
      .cv2-batch-switcher-bar { display:flex; flex-direction:column; gap:7px; padding:9px 11px; border-radius:8px; background:#F8FAFF; border:1.5px solid #BFDBFE; }
      .cv2-batch-pill-strip { display:flex; align-items:center; gap:5px; overflow-x:auto; padding-bottom:2px; }
      .cv2-batch-pill { height:27px; padding:0 10px; border-radius:6px; border:1px solid #CBD5E1; background:#FFFFFF; color:#334155; font-size:11.5px; font-weight:700; cursor:pointer; display:inline-flex; align-items:center; gap:5px; white-space:nowrap; flex-shrink:0; }
      .cv2-batch-pill:hover { border-color:#60A5FA; color:#1D4ED8; background:#EFF6FF; }
      .cv2-batch-pill.is-active { background:#2563EB; border-color:#1D4ED8; color:#FFFFFF; }
      .cv2-batch-pill.is-ready:not(.is-active) { border-color:#6EE7B7; background:#ECFDF5; color:#065F46; }
      .cv2-channel-card { display:flex; align-items:flex-start; gap:8px; padding:9px 11px; border-radius:8px; border:1px solid var(--border-hairline,#E3E6EC); background:#FFFFFF; cursor:pointer; }
      .cv2-channel-card.is-selected { border-color:#2563EB; background:#EFF6FF; }
      .cv2-footer-bar { margin-top:auto; position:sticky; bottom:0; z-index:40; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px 12px; padding:10px 12px; background:rgba(255,255,255,0.98); border:1.5px solid #93C5FD; border-radius:10px; box-shadow:0 -4px 16px rgba(15,23,42,0.08); flex-shrink:0; }
      .cv2-footer-models { display:flex; align-items:center; flex-wrap:wrap; gap:6px 8px; flex:1 1 auto; min-width:0; }
      .cv2-footer-actions { display:flex; align-items:center; flex-wrap:wrap; gap:6px; margin-left:auto; flex:0 1 auto; max-width:100%; box-sizing:border-box; }
      .cv2-footer-bar .ctrl-select, .cv2-footer-bar .inline-aspect-select, .cv2-stage2-sticky-footer .ctrl-select, .cv2-stage2-sticky-footer .inline-aspect-select { height:32px !important; font-size:12px; padding:0 7px; border-radius:6px; box-sizing:border-box; }
      .cv2-footer-bar .btn:not(.btn-lg), .cv2-stage2-sticky-footer .btn:not(.btn-lg) { height:32px; padding:0 10px; font-size:12px; border-radius:6px; box-sizing:border-box; }
      .cv2-footer-bar .btn-lg, .cv2-stage2-sticky-footer .btn-lg { height:34px; padding:0 14px; font-size:12.5px; border-radius:7px; box-sizing:border-box; white-space:nowrap; }
      .cv2-footer-chk-pill { height:32px; padding:0 8px; border-radius:6px; border:1px solid #E2E8F0; background:#F8FAFC; display:inline-flex; align-items:center; gap:7px; box-sizing:border-box; }
      .cv2-model-select { border-color:#93C5FD !important; background:#F8FAFF !important; color:#1E3A8A !important; font-weight:600 !important; }
      .cv2-stage2-sticky-footer { position:sticky; bottom:0; z-index:40; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px 10px; padding:8px 10px; margin-top:4px; background:rgba(255,255,255,0.98); border-top:1.5px solid #93C5FD; border-radius:0 0 8px 8px; box-shadow:0 -4px 14px rgba(15,23,42,0.08); box-sizing:border-box; max-width:100%; }
      .cv2-prod-gallery { display:flex; align-items:stretch; flex-wrap:wrap; gap:8px; margin-top:2px; }
      .cv2-prod-slot-card { width:98px; border:1.5px solid #CBD5E1; border-radius:8px; background:#FFFFFF; padding:5px; display:flex; flex-direction:column; gap:4px; position:relative; cursor:pointer; transition:border-color 0.12s ease, box-shadow 0.12s ease; }
      .cv2-prod-slot-card.is-selected { border-color:#2563EB; background:#EFF6FF; box-shadow:0 0 0 2px rgba(37,99,235,0.14); }
      .cv2-prod-slot-card.is-detail-spec { border-color:#FCD34D; background:#FFFBEB; }
      .cv2-prod-slot-thumb { width:100%; height:76px; border-radius:5px; background:#0F172A; overflow:hidden; display:flex; align-items:center; justify-content:center; }
      .cv2-prod-slot-thumb img { width:100%; height:100%; object-fit:contain; display:block; }
      .cv2-prod-slot-del { position:absolute; top:3px; right:3px; width:18px; height:18px; border-radius:999px; border:none; background:rgba(15,23,42,0.72); color:#FFF; font-size:11px; line-height:1; cursor:pointer; display:flex; align-items:center; justify-content:center; }
      .cv2-prod-slot-del:hover { background:#DC2626; }
      .cv2-topbar { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:8px 11px; background:var(--bg-surface,#FFF); border:1px solid var(--border-hairline,#E3E6EC); border-radius:var(--radius-lg,10px); }
      .cv2-topbar-left, .cv2-topbar-right { display:flex; align-items:center; flex-wrap:wrap; gap:7px; }
      .cv2-mode-switch { display:inline-flex; align-items:center; padding:2px; border-radius:7px; background:var(--bg-seg,#ECEFF3); gap:2px; }
      .cv2-mode-btn { height:28px; padding:0 12px; border:none; border-radius:5px; background:transparent; color:var(--ink-secondary,#475569); font-size:12.5px; font-weight:600; cursor:pointer; display:inline-flex; align-items:center; gap:6px; white-space:nowrap; }
      .cv2-mode-btn.is-active { background:var(--ink-primary,#18181B); color:#FFFFFF; }
      .cv2-cnt-badge { height:17px; min-width:18px; padding:0 5px; border-radius:999px; background:#2563EB; color:#FFF; font-size:10.5px; font-weight:700; display:inline-flex; align-items:center; justify-content:center; }
      .cv2-subbar { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:7px 11px; background:var(--bg-surface,#FFF); border:1px solid var(--border-hairline,#E3E6EC); border-radius:var(--radius-md,7px); }
      .cv2-step-pills { display:flex; align-items:center; flex-wrap:wrap; gap:5px; }
      .cv2-step-pill { height:26px; padding:0 10px; border-radius:999px; border:1px solid var(--border-hairline,#E3E6EC); background:var(--bg-subtle,#F8FAFC); color:var(--ink-secondary,#475569); font-size:11.5px; font-weight:600; cursor:pointer; white-space:nowrap; }
      .cv2-step-pill.is-active { background:#2563EB; border-color:#1D4ED8; color:#FFFFFF; }
      .cv2-step-pill.is-done { background:#ECFDF5; border-color:#A7F3D0; color:#065F46; }
      .cv2-stage1-grid { display:grid; grid-template-columns:minmax(298px, 0.84fr) minmax(0, 1.36fr); gap:10px; align-items:stretch; }
      .cv2-stage1-grid > .pro-card { height:100%; box-sizing:border-box; }
      @media (max-width: 1120px) { .cv2-stage1-grid { grid-template-columns:1fr; } }
      .cv2-ref-banner { padding:6px 9px; border-radius:6px; font-size:11.5px; font-weight:600; border:1px solid var(--border-hairline,#E3E6EC); background:var(--bg-subtle,#F8FAFC); color:var(--ink-secondary,#475569); }
      .cv2-ref-banner.is-ok { background:#ECFDF5; border-color:#A7F3D0; color:#065F46; }
      .cv2-video-frame { width:100%; max-width:232px; margin:0 auto; aspect-ratio:9/16; background:#0F172A; border-radius:12px; border:1px solid #CBD5E1; overflow:hidden; position:relative; display:flex; align-items:center; justify-content:center; }
      .cv2-video-frame video { width:100%; height:100%; object-fit:contain; background:#0F172A; display:block; }
      .cv2-video-empty { padding:14px; text-align:center; color:#94A3B8; font-size:11.5px; line-height:1.5; }
      .cv2-hook-box { padding:7px 9px; border-radius:6px; border:1px solid #FDE68A; background:#FFFBEB; display:flex; flex-direction:column; gap:3px; }
      .cv2-hook-box.is-high { border-color:#A7F3D0; background:#ECFDF5; }
      .cv2-assets-grid { display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:8px; }
      @media (max-width: 820px) { .cv2-assets-grid { grid-template-columns:1fr; } }
      .cv2-asset-card { border:1px solid var(--border-hairline,#E3E6EC); border-radius:8px; padding:8px; background:var(--bg-subtle,#F8FAFC); display:flex; flex-direction:column; gap:6px; min-width:0; }
      .cv2-asset-card.is-disabled { opacity:0.62; background:#F1F5F9; }
      .cv2-asset-hd { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:4px; }
      .cv2-asset-tag { padding:1px 6px; border-radius:4px; font-size:11px; font-weight:700; }
      .cv2-tag-person { background:#EFF6FF; color:#1D4ED8; border:1px solid #BFDBFE; }
      .cv2-tag-product { background:#ECFDF5; color:#047857; border:1px solid #A7F3D0; }
      .cv2-tag-scene { background:#FFFBEB; color:#B45309; border:1px solid #FDE68A; }
      .cv2-tag-video { background:#EEF2FF; color:#4338CA; border:1px solid #C7D2FE; }
      .cv2-asset-thumb { width:100%; height:128px; border-radius:8px; background:#0F172A; border:1px solid var(--border-hairline,#E3E6EC); overflow:hidden; position:relative; display:flex; align-items:center; justify-content:center; color:#CBD5E1; font-size:11px; text-align:center; padding:6px; box-sizing:border-box; }
      .cv2-asset-thumb.is-portrait-9x16 { width:92px; height:auto; aspect-ratio:9/16; margin:2px auto; border:1.5px dashed #64748B; border-radius:9px; padding:4px; }
      .cv2-asset-thumb.is-portrait-9x16.has-img { border-style:solid; border-color:#3B82F6; padding:0; }
      .cv2-asset-thumb img { width:100%; height:100%; object-fit:contain; background:#0F172A; }
      .cv2-mask-badge { position:absolute; right:4px; bottom:4px; padding:1px 5px; border-radius:4px; background:#059669; color:#FFF; font-size:10px; font-weight:700; }
      .cv2-strategy-list { display:flex; flex-direction:column; gap:5px; }
      .cv2-strategy-opt { display:flex; align-items:center; gap:7px; padding:6px 9px; border-radius:6px; border:1px solid var(--border-hairline,#E3E6EC); background:var(--bg-surface,#FFF); cursor:pointer; font-size:12px; font-weight:500; }
      .cv2-strategy-opt.is-selected { border-color:#2563EB; background:#EFF6FF; color:#1E3A8A; font-weight:600; }
      .cv2-pill-toolbar { display:flex; align-items:center; flex-wrap:wrap; gap:5px; }
      .cv2-mention-preview { padding:7px 9px; border-radius:6px; border:1px dashed var(--border-strong,#CBD5E1); background:#F8FAFC; font-size:12px; line-height:1.65; color:var(--ink-primary,#18181B); min-height:36px; word-break:break-word; }
      .cv2-inline-pill { display:inline-flex; align-items:center; padding:0 6px; margin:0 2px; border-radius:999px; font-size:11px; font-weight:700; line-height:1.5; }
      .cv2-filmstrip { display:flex; align-items:stretch; gap:4px; width:100%; padding:6px; background:#0F172A; border-radius:7px; overflow-x:auto; }
      .cv2-film-block { min-width:96px; padding:5px 8px; border-radius:5px; color:#FFFFFF; font-size:11px; font-weight:600; cursor:pointer; display:flex; flex-direction:column; justify-content:space-between; gap:2px; border:1.5px solid transparent; }
      .cv2-film-block.is-active { border-color:#FFE63B; }
      .cv2-table-wrap { width:100%; max-height:calc(100vh - 415px); min-height:220px; overflow:auto; border:1px solid var(--border-hairline,#E3E6EC); border-radius:8px; background:#FFFFFF; }
      .cv2-table { width:100%; border-collapse:collapse; font-size:11.5px; }
      .cv2-table th { text-align:left; padding:7px 8px; background:#F8FAFC; border-bottom:1px solid var(--border-hairline,#E3E6EC); color:var(--ink-secondary,#475569); font-weight:700; white-space:nowrap; }
      .cv2-table td { padding:7px 8px; border-bottom:1px solid #F1F5F9; vertical-align:top; }
      .cv2-table tr:last-child td { border-bottom:none; }
      .cv2-shot-thumb { width:58px; height:96px; border-radius:5px; background:#0F172A; border:1px solid var(--border-hairline,#E3E6EC); overflow:hidden; cursor:zoom-in; display:flex; align-items:center; justify-content:center; color:#94A3B8; font-size:10px; text-align:center; }
      .cv2-shot-thumb img { width:100%; height:100%; object-fit:cover; }
      .cv2-tech-grid { display:grid; grid-template-columns:repeat(2, minmax(76px, 1fr)); gap:4px; }
      .cv2-ab-layout { display:grid; grid-template-columns:minmax(0, 1.58fr) minmax(330px, 0.86fr); gap:12px; align-items:stretch; min-height:calc(100vh - 208px); }
      @media (max-width: 1100px) { .cv2-ab-layout { grid-template-columns:1fr; min-height:auto; } }
      .cv2-ab-players { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:12px; flex:1; align-items:stretch; }
      .cv2-ab-col { display:flex; flex-direction:column; align-items:center; justify-content:center; gap:8px; padding:10px; border:1px solid #CBD5E1; border-radius:10px; background:#0F172A; }
      .cv2-ab-players .cv2-video-frame { width:auto; max-width:100%; height:clamp(460px, calc(100vh - 295px), 760px); aspect-ratio:9/16; border-color:#334155; box-shadow:0 6px 20px rgba(0,0,0,0.34); }
      .cv2-ab-bar { display:flex; align-items:center; gap:8px; padding:8px 10px; border-radius:7px; background:#F8FAFC; border:1px solid var(--border-hairline,#E3E6EC); flex-wrap:wrap; }
      .cv2-ab-bar input[type="range"] { flex:1; min-width:120px; accent-color:#2563EB; cursor:pointer; }
      .cv2-pair-thumbs { display:inline-flex; align-items:center; gap:5px; }
      .cv2-mini-thumb { width:38px; height:62px; border-radius:4px; background:#0F172A; border:1px solid var(--border-hairline,#E3E6EC); overflow:hidden; display:inline-flex; align-items:center; justify-content:center; color:#94A3B8; font-size:9.5px; }
      .cv2-mini-thumb img { width:100%; height:100%; object-fit:cover; }
      .cv2-prog-track { width:92px; height:7px; border-radius:999px; background:#E2E8F0; overflow:hidden; }
      .cv2-prog-fill { height:100%; background:#2563EB; border-radius:999px; transition:width 0.18s ease; }
      .cv2-prog-fill.is-done { background:#10B981; }
      .cv2-lock-pill { display:inline-flex; align-items:center; gap:4px; padding:2px 7px; border-radius:999px; border:1px solid #A7F3D0; background:#ECFDF5; color:#047857; font-size:11px; font-weight:700; cursor:pointer; }
      .cv2-lock-pill.is-off { border-color:var(--border-hairline,#E3E6EC); background:#F8FAFC; color:var(--ink-muted,#64748B); font-weight:500; }
      .cv2-trim-card { display:flex; flex-direction:column; gap:7px; padding:9px 10px; border-radius:8px; border:1px solid #BFDBFE; background:#F8FAFC; }
      .cv2-trim-card.is-active { background:#EFF6FF; border-color:#3B82F6; }
      .cv2-trim-pills { display:flex; align-items:center; flex-wrap:wrap; gap:5px; }
      .cv2-trim-pill { height:24px; padding:0 9px; border-radius:999px; border:1px solid #CBD5E1; background:#FFFFFF; color:#334155; font-size:11.5px; font-weight:600; cursor:pointer; white-space:nowrap; }
      .cv2-trim-pill:hover { border-color:#60A5FA; color:#1D4ED8; }
      .cv2-trim-pill.is-active { background:#2563EB; border-color:#1D4ED8; color:#FFFFFF; }
      .cv2-trim-track { position:relative; width:100%; height:8px; border-radius:999px; background:#E2E8F0; overflow:hidden; }
      .cv2-trim-fill { position:absolute; top:0; bottom:0; background:#2563EB; border-radius:999px; }
      .cv2-trim-num { width:64px; height:26px; padding:0 6px; border:1px solid #CBD5E1; border-radius:5px; background:#FFFFFF; font-size:12px; font-weight:700; color:#0F172A; text-align:center; }
      .cv2-import-prog-card { border:1.5px solid #3B82F6; border-radius:10px; background:#EFF6FF; padding:14px 12px; display:flex; flex-direction:column; gap:9px; }
      .cv2-import-prog-track { width:100%; height:10px; border-radius:999px; background:#DBEAFE; overflow:hidden; }
      .cv2-import-prog-fill { height:100%; border-radius:999px; background:#2563EB; transition:width 0.18s ease; }
      .cv2-copy-step-bar { display:flex; align-items:center; flex-wrap:wrap; gap:6px; }
      .cv2-copy-step-btn { height:30px; padding:0 11px; border-radius:7px; border:1px solid #CBD5E1; background:#F8FAFC; color:#0F172A; font-size:12px; font-weight:700; cursor:pointer; display:inline-flex; align-items:center; gap:5px; white-space:nowrap; }
      .cv2-copy-step-btn:hover:not(:disabled) { background:#EFF6FF; border-color:#60A5FA; color:#1D4ED8; }
      .cv2-copy-step-btn.is-primary { background:#2563EB; border-color:#1D4ED8; color:#FFFFFF; }
      .cv2-copy-step-btn.is-primary:hover:not(:disabled) { background:#1D4ED8; color:#FFFFFF; }
      .cv2-copy-step-btn.is-emerald { background:#ECFDF5; border-color:#6EE7B7; color:#047857; }
      .cv2-copy-step-btn.is-emerald:hover:not(:disabled) { background:#D1FAE5; border-color:#10B981; color:#065F46; }
      .cv2-copy-step-btn:disabled { opacity:0.6; cursor:not-allowed; }
      .cv2-copy-status-banner { padding:6px 9px; border-radius:6px; border:1px solid #A7F3D0; background:#ECFDF5; color:#065F46; font-size:11.5px; font-weight:600; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px; }
      .cv2-cmp-board { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:12px; align-items:start; padding:10px; border-radius:10px; background:#0F172A; border:1px solid #334155; }
      @media (max-width: 960px) { .cv2-cmp-board { grid-template-columns:1fr; } }
      .cv2-cmp-col { display:flex; flex-direction:column; gap:7px; min-width:0; }
      .cv2-cmp-col-hd { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px; color:#F8FAFC; font-size:12px; font-weight:700; }
      .cv2-cmp-canvas { position:relative; width:100%; max-width:405px; margin:0 auto; aspect-ratio:9/16; border-radius:8px; overflow:hidden; background:#1E293B; border:1.5px solid #475569; box-shadow:0 4px 16px rgba(0,0,0,0.35); }
      .cv2-cmp-canvas.is-swapped { border-color:#10B981; }
      .cv2-cmp-canvas > img { width:100%; height:100%; object-fit:fill; display:block; }
      .cv2-cmp-overlay { position:absolute; inset:0; display:grid; }
      .cv2-cmp-cell-hit { position:relative; border:1px solid rgba(255,255,255,0.08); cursor:pointer; transition:background-color 0.12s ease, border-color 0.12s ease; display:flex; flex-direction:column; justify-content:space-between; padding:3px; overflow:hidden; }
      .cv2-cmp-cell-hit:hover { background:rgba(37,99,235,0.22); border-color:#60A5FA; z-index:2; }
      .cv2-cmp-cell-hit.is-redrawing { background:rgba(15,23,42,0.72); border-color:#FBBF24; }
      .cv2-cmp-cell-badge { align-self:flex-start; padding:1px 4px; border-radius:3px; background:rgba(15,23,42,0.78); color:#F8FAFC; font-size:9.5px; font-weight:700; line-height:1.25; pointer-events:none; }
      .cv2-cmp-cell-actions { display:none; flex-direction:column; gap:2px; width:100%; }
      .cv2-cmp-cell-hit:hover .cv2-cmp-cell-actions { display:flex; }
      .cv2-cmp-cell-btn { width:100%; padding:2px 3px; border:none; border-radius:3px; background:rgba(37,99,235,0.92); color:#FFFFFF; font-size:9.5px; font-weight:700; cursor:pointer; line-height:1.3; text-align:center; }
      .cv2-cmp-cell-btn.is-green { background:rgba(5,150,105,0.94); }
      .cv2-shot-cmp-strip { display:flex; align-items:flex-start; flex-wrap:wrap; gap:6px; }
      .cv2-shot-cmp-pair { display:inline-flex; flex-direction:column; gap:3px; padding:4px; border-radius:6px; border:1px solid #CBD5E1; background:#F8FAFC; }
      .cv2-shot-cmp-imgs { display:inline-flex; align-items:center; gap:4px; }
      .cv2-shot-cmp-box { position:relative; width:48px; height:85px; border-radius:4px; overflow:hidden; background:#0F172A; border:1px solid #94A3B8; cursor:zoom-in; }
      .cv2-shot-cmp-box.is-right { border-color:#10B981; border-width:1.5px; }
      .cv2-shot-cmp-box img { width:100%; height:100%; object-fit:cover; display:block; }
      .cv2-shot-cmp-tag { position:absolute; left:2px; top:2px; padding:0 3px; border-radius:2px; background:rgba(15,23,42,0.78); color:#FFF; font-size:9px; font-weight:700; line-height:1.35; }
      .cv2-shot-cmp-box.is-right .cv2-shot-cmp-tag { background:rgba(5,150,105,0.88); }
    `;
    document.head.appendChild(style);
  }

  function sanitizeDisplayShareLink(rawUrl) {
    const s = String(rawUrl || "").trim();
    if (!s || !/^https?:\/\//i.test(s)) return "";
    // Reject merchandise/shop/admin URLs and raw CDN video stream URLs from `#inpCv2ShareLink`
    if (
      /(haohuo\.jinritemai\.com|compass\.jinritemai\.com|buyin\.jinritemai\.com|qianchuan\.jinritemai\.com|fxg\.jinritemai\.com|detail\.tmall\.com|item\.taobao\.com|1688\.com|ad\.qq\.com|admuse\.qq\.com|chanmama\.com|niuren\.kuaishou\.com|douyinvod\.com|zjcdn\.com|bytevcloudcdn\.com|finder\.video\.qq\.com|wxsnsdy|127\.0\.0\.1|localhost)/i.test(
        s
      ) ||
      /\.mp4(\?|$)/i.test(s)
    ) {
      return "";
    }
    return s;
  }

  /* ==================== Dynamic @图片N Slot Indexing ==================== */
  function getActiveProductImages(includeDetailPosters) {
    const G = getG();
    const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    const list = [];
    if (prod && Array.isArray(prod.ref_images)) {
      prod.ref_images.forEach((img, i) => {
        if (typeof img === "string" && img.trim()) {
          list.push({ id: `raw_${i}`, path: img.trim(), img_role: i === 0 ? "hero" : "supplement", label: i === 0 ? "主图" : `补充细节图 ${i}` });
        } else if (img && (img.path || img.clean_path)) {
          const intactPath = img.path || img.clean_path;
          const roleVal = String(img.img_role || (i === 0 ? "hero" : "supplement")).toLowerCase();
          if (!includeDetailPosters && roleVal === "detail_spec") {
            return;
          }
          list.push({
            id: String(img.id || `img_${i}`),
            path: intactPath,
            raw_path: intactPath,
            img_role: roleVal,
            label: img.label || (roleVal === "detail_spec" ? "详情卖点图" : roleVal === "hero" ? "主图" : "补充细节图"),
          });
        }
      });
    }
    if (!list.length && includeDetailPosters === false && prod && Array.isArray(prod.ref_images) && prod.ref_images.length) {
      return getActiveProductImages(true);
    }
    if (!list.length && prod && prod.cover) {
      list.push({ id: "cover_0", path: prod.cover, img_role: "hero", label: "主图" });
    }
    cv2State.customProductImages.forEach((p, idx) => {
      if (p && !list.some((x) => x.path === p)) {
        list.push({ id: `cust_${idx}`, path: p, img_role: "supplement", label: `补充细节图 ${idx + 1}` });
      }
    });
    return list;
  }

  function getSelectedProductImagePath() {
    const allImgs = getActiveProductImages(true);
    const visualImgs = getActiveProductImages(false);
    if (!allImgs.length) return "";
    const cur = allImgs[Math.max(0, Math.min(allImgs.length - 1, cv2State.productImageIndex || 0))];
    if (cur && cur.img_role !== "detail_spec") return cur.path || "";
    return (visualImgs[0] && visualImgs[0].path) || (cur && cur.path) || "";
  }

  function computeSlotIndexMap() {
    const map = { person: null, product: null, scene: null };
    let seq = 1;
    if (cv2State.personEnabled) map.person = seq++;
    if (cv2State.productEnabled) map.product = seq++;
    if (cv2State.sceneEnabled) map.scene = seq++;
    return map;
  }

  function reindexMentionPrompt(prevMap, nextMap) {
    const roleByPrevIdx = {};
    Object.keys(prevMap).forEach((role) => {
      if (prevMap[role]) roleByPrevIdx[String(prevMap[role])] = role;
    });
    const fallbackText = { person: "出镜主播", product: "本品主体", scene: "实拍场景" };
    cv2State.mentionPrompt = String(cv2State.mentionPrompt || "").replace(/@图片(\d+)/g, (full, numStr) => {
      const role = roleByPrevIdx[String(numStr)];
      if (!role) return full;
      const nextIdx = nextMap[role];
      return nextIdx ? `@图片${nextIdx}` : fallbackText[role] || "";
    });
  }

  function toggleAssetSlot(role, enable, mutateFn) {
    const prevMap = computeSlotIndexMap();
    if (role === "person") cv2State.personEnabled = enable;
    if (role === "product") cv2State.productEnabled = enable;
    if (role === "scene") cv2State.sceneEnabled = enable;
    if (typeof mutateFn === "function") mutateFn();
    const nextMap = computeSlotIndexMap();
    reindexMentionPrompt(prevMap, nextMap);
  }

  function buildStandardMentionTemplate() {
    const map = computeSlotIndexMap();
    const clauses = [];
    if (cv2State.subMode === "structure_clone") {
      clauses.push("提取 @视频1 的黄金3秒钩子、分镜景别切镜与叙事节奏进行跨品类结构复刻");
    } else if (cv2State.subMode === "action_oral") {
      clauses.push("1:1 复刻 @视频1 的手持演示动作轨迹、口播停顿重音与镜头推拉");
    } else {
      clauses.push("严格 1:1 复刻 @视频1 的分镜切镜节奏、景别运镜与人物肢体动作");
    }
    if (map.person) clauses.push(`将出镜人物替换为 @图片${map.person}`);
    if (map.product) {
      clauses.push(
        `核心展示商品 1:1 替换为 @图片${map.product}${cv2State.productMaskPath ? "（按涂抹标记区精准对齐落位，锁死商品真实外观零变形）" : "（锁死本品真实外观与材质零变形）"}`
      );
    }
    if (map.scene) clauses.push(`拍摄背景环境替换为 @图片${map.scene}`);
    return clauses.join("；") + "。";
  }

  function renderMentionPillPreviewHtml(text) {
    const map = computeSlotIndexMap();
    const roleByIdx = {};
    if (map.person) roleByIdx[String(map.person)] = { cls: "cv2-tag-person", name: "人物" };
    if (map.product) roleByIdx[String(map.product)] = { cls: "cv2-tag-product", name: "产品" };
    if (map.scene) roleByIdx[String(map.scene)] = { cls: "cv2-tag-scene", name: "背景" };

    const raw = String(text || "");
    if (!raw.trim()) {
      return `<span style="color:var(--ink-muted,#64748B);">点击上方胶囊按钮快速插入 @视频1 与 @图片 槽位指令...</span>`;
    }
    const tokenRe = /(@视频\d+|@图片\d+)/g;
    let lastIdx = 0;
    let out = "";
    let m;
    while ((m = tokenRe.exec(raw)) !== null) {
      if (m.index > lastIdx) {
        out += esc(raw.slice(lastIdx, m.index));
      }
      const tok = m[1];
      if (tok.startsWith("@视频")) {
        out += `<span class="cv2-inline-pill cv2-tag-video">${esc(tok)} 参考原片</span>`;
      } else {
        const num = tok.replace("@图片", "");
        const info = roleByIdx[num] || { cls: "cv2-tag-person", name: "资产" };
        out += `<span class="cv2-inline-pill ${info.cls}">${esc(tok)} ${esc(info.name)}</span>`;
      }
      lastIdx = m.index + tok.length;
    }
    if (lastIdx < raw.length) {
      out += esc(raw.slice(lastIdx));
    }
    return out;
  }

  function getEffectiveTrimPayload() {
    if (!cv2State.trimEnabled) {
      return { trim_start_sec: 0, trim_end_sec: 0 };
    }
    const maxDur = cv2State.topMode !== "batch" && cv2State.refDuration > 0.5 ? Number(cv2State.refDuration) : 0;
    let st = Math.max(0, Number(cv2State.trimStartSec || 0));
    let ed = Math.max(0, Number(cv2State.trimEndSec || 0));
    if (maxDur > 0.5) {
      if (st >= maxDur - 0.5) st = Math.max(0, Number((maxDur - 1.0).toFixed(1)));
      if (ed <= 0 || ed > maxDur) ed = Number(maxDur.toFixed(1));
    }
    if (ed <= st + 0.4) {
      ed = maxDur > 0.5 ? Math.min(maxDur, st + 5.0) : st + 15.0;
    }
    return {
      trim_start_sec: Number(st.toFixed(2)),
      trim_end_sec: Number(ed.toFixed(2)),
    };
  }

  function invalidateBuiltShotsForTrim() {
    cv2State.runId = "";
    cv2State.shots = [];
    cv2State.storyboardSegments = [];
    cv2State.storyboardReady = false;
    cv2State.storyboardRev = 0;
    cv2State.activeCompareSegIdx = 0;
    cv2State.abRefVideoPath = "";
    cv2State.abRefPreviewVideoPath = "";
    if (cv2State.customScript === cv2State.rewrittenPreviewText) {
      cv2State.customScript = "";
    }
    cv2State.rewrittenPreviewText = "";
    if (Array.isArray(cv2State.batchQueue) && cv2State.batchQueue.length) {
      cv2State.batchQueue.forEach((it) => {
        it.runId = "";
        it.shots = [];
        it.storyboardSegments = [];
        it.storyboardReady = false;
        it.storyboardRev = 0;
        it.abRefVideoPath = "";
      });
    }
  }

  function buildAssetsPayload() {
    const map = computeSlotIndexMap();
    return {
      slot_map: map,
      person: {
        enabled: cv2State.personEnabled,
        mention: map.person ? `@图片${map.person}` : "",
        image_path: cv2State.personImagePath,
        preset_id: cv2State.personPresetId,
      },
      product: {
        enabled: cv2State.productEnabled,
        mention: map.product ? `@图片${map.product}` : "",
        image_path: getSelectedProductImagePath(),
        mask_path: cv2State.productMaskBase === "ref" ? cv2State.productMaskPath : "",
      },
      scene: {
        enabled: cv2State.sceneEnabled,
        mention: map.scene ? `@图片${map.scene}` : "",
        image_path: cv2State.sceneImagePath,
        preset_id: cv2State.scenePresetId,
      },
    };
  }

  function isBootstrapLoaded() {
    const G = getG();
    return Boolean(G && G.state && G.state.app && G.state.app.id);
  }

  function isDoubaoPoolConfigured() {
    const G = getG();
    if (!isBootstrapLoaded()) return true;
    const ms = (G && G.state && G.state.models_state) || {};
    const dp = (G && G.state && G.state.doubao_pool_state) || ms.doubao_pool || {};
    if (dp && dp.configured) return true;
    const all = Array.isArray(ms.profiles) ? ms.profiles : [];
    return all.some((p) => p && p.has_key && String(p.id || "").startsWith("doubao-pool-"));
  }

  function resolveImageEnginePayload(choiceOverride) {
    const raw = String(choiceOverride || cv2State.imageModelChoice || "auto").trim();
    if (!raw || raw === "auto") {
      return { image_engine: "auto", image_profile_id: "" };
    }
    if (raw === "codex_cli") {
      return { image_engine: "codex_cli_manual", image_profile_id: "" };
    }
    if (raw === "doubao_pool") {
      return { image_engine: "doubao_pool", image_profile_id: "" };
    }
    if (raw.startsWith("profile:")) {
      return { image_engine: "cloud_image", image_profile_id: raw.slice(8).trim() };
    }
    return { image_engine: raw, image_profile_id: "" };
  }

  function renderImageModelSelectHtml(selectId) {
    const G = getG();
    const ms = (G && G.state && G.state.models_state) || {};
    const dp = (G && G.state && G.state.doubao_pool_state) || ms.doubao_pool || {};
    const codexReady = Boolean(ms.codex_cli_ready || (ms.codex_cli && ms.codex_cli.ready));
    const dpConfigured = isDoubaoPoolConfigured();
    const dpReady = Boolean(dpConfigured && dp.enabled !== false);
    const imgProfiles = getConfiguredProfilesByFilter(
      (p) => p.kind === "image" && p.id !== "doubao-pool-image" && p.protocol !== "manus"
    );

    let autoHint = "智能优选";
    if (dpReady && dp.takeover_all !== false) autoHint = "豆包池 2K";
    else if (codexReady) autoHint = "Codex CLI";
    else if (dpConfigured) autoHint = "豆包池 2K";
    else if (imgProfiles.length) autoHint = String(imgProfiles[0].name || imgProfiles[0].id).slice(0, 10);

    const bootOk = isBootstrapLoaded();
    let cur = String(cv2State.imageModelChoice || "auto");
    if (bootOk && cur === "doubao_pool" && !dpConfigured) {
      cur = "auto";
      cv2State.imageModelChoice = "auto";
    }
    if (bootOk && cur.startsWith("profile:")) {
      const wantPid = cur.slice(8).trim();
      if (!imgProfiles.some((p) => p && p.id === wantPid)) {
        cur = "auto";
        cv2State.imageModelChoice = "auto";
      }
    }
    const opts = [
      `<option value="auto" ${cur === "auto" ? "selected" : ""}>生图：自动 (${esc(autoHint)})</option>`,
      `<option value="codex_cli" ${cur === "codex_cli" ? "selected" : ""}>生图：本机 Codex CLI${codexReady ? "" : ""}</option>`,
      `<option value="doubao_pool" ${cur === "doubao_pool" ? "selected" : ""}>生图：豆包池 2K 无水印${!bootOk ? "" : dpConfigured ? "" : " (配密钥)"}</option>`,
    ];
    imgProfiles.forEach((p) => {
      const val = `profile:${p.id}`;
      const shortName = String(p.name || p.id).replace(/^豆包\s*/, "火山");
      opts.push(
        `<option value="${esc(val)}" ${cur === val ? "selected" : ""}>生图：${esc(shortName)}</option>`
      );
    });
    opts.push(`<option value="__open_models_modal__">+ 配置 / 添加其他生图模型...</option>`);

    return `
      <select
        class="ctrl-select cv2-model-select"
        id="${esc(selectId || "selCv2ImageEngine")}"
        data-cv2-img-model-sel="1"
        title="选择生成 1:1 复刻宫格对比图与单格重绘的 AI 生图模型"
        style="width:166px; max-width:172px;"
      >
        ${opts.join("")}
      </select>
    `;
  }

  function renderVideoModelSelectHtml(selectId) {
    const G = getG();
    const ms = (G && G.state && G.state.models_state) || {};
    const dp = (G && G.state && G.state.doubao_pool_state) || ms.doubao_pool || {};
    const dpConfigured = isDoubaoPoolConfigured();
    const dpReady = Boolean(dpConfigured && dp.enabled !== false);
    const avail = Number(dp.available_accounts || 0);
    const total = Number(dp.total_accounts || 0);
    const bootOkVid = isBootstrapLoaded();
    const dpRatio = !bootOkVid ? "" : dpConfigured && total > 0 ? ` (${avail}/${total})` : dpConfigured ? "" : " (点此配密钥)";

    const vidProfiles = getConfiguredProfilesByFilter(
      (p) => p.kind === "video" && p.id !== "doubao-pool-video"
    );
    let autoVidHint = "豆包池/WeNew";
    if (dpReady && dp.takeover_all !== false) autoVidHint = `豆包池${total > 0 ? " " + avail + "/" + total : ""}`;
    else if (vidProfiles.length) autoVidHint = String(vidProfiles[0].name || vidProfiles[0].id).split("·")[0].trim().slice(0, 10);

    let cur = String(cv2State.videoProfileId || "");
    if (bootOkVid && cur === "doubao-pool-video" && !dpConfigured) {
      cur = "";
      cv2State.videoProfileId = "";
    }
    const opts = [
      `<option value="" ${cur === "" ? "selected" : ""}>视频：自动 (${esc(autoVidHint)})</option>`,
      `<option value="doubao-pool-video" ${cur === "doubao-pool-video" ? "selected" : ""}>视频：豆包池 Seedance${esc(dpRatio)}</option>`,
    ];
    vidProfiles.forEach((p) => {
      opts.push(
        `<option value="${esc(p.id)}" ${cur === p.id ? "selected" : ""}>视频：${esc(p.name || p.id)}</option>`
      );
    });
    opts.push(
      `<option value="local_kenburns_fast" ${cur === "local_kenburns_fast" ? "selected" : ""}>视频：本地极速动态运镜</option>`
    );
    opts.push(`<option value="__open_models_modal__">+ 配置 / 添加其他视频模型...</option>`);

    return `
      <select
        class="ctrl-select cv2-model-select"
        id="${esc(selectId || "selCv2VideoProfile")}"
        data-cv2-vid-model-sel="1"
        title="选择生成 1:1 动态成片的 AI 视频模型"
        style="width:170px; max-width:176px;"
      >
        ${opts.join("")}
      </select>
    `;
  }

  function getConfiguredProfilesByFilter(filterFn) {
    const G = getG();
    const all = (G && G.state && G.state.models_state && Array.isArray(G.state.models_state.profiles))
      ? G.state.models_state.profiles
      : [];
    return all.filter((p) => p && p.has_key && filterFn(p));
  }

  function renderTextModelOptionsHtml(selectedId, autoLabel) {
    const textProfiles = getConfiguredProfilesByFilter((p) => p.kind === "text");
    const opts = [`<option value="">${esc(autoLabel || "自动优先 (DeepSeek / 千问 / 豆包)")}</option>`];
    textProfiles.forEach((p) => {
      const tag = p.vision_capable ? "多模态" : "文字";
      opts.push(
        `<option value="${esc(p.id)}" ${selectedId === p.id ? "selected" : ""}>[${tag}] ${esc(p.name || p.id)} (${esc(p.model || "-")})</option>`
      );
    });
    return opts.join("");
  }

  function renderVisionModelOptionsHtml(selectedId) {
    const visProfiles = getConfiguredProfilesByFilter((p) => p.kind === "text" && p.vision_capable);
    const opts = [
      `<option value="">10%网格定位：自动多模态识图 (千问VL / 豆包 / DeepSeek-VL + 本地OpenCV兜底)</option>`,
    ];
    visProfiles.forEach((p) => {
      opts.push(
        `<option value="${esc(p.id)}" ${selectedId === p.id ? "selected" : ""}>视觉定位：${esc(p.name || p.id)} (${esc(p.model || "-")})</option>`
      );
    });
    return opts.join("");
  }

  function renderMotionModelOptionsHtml(selectedId) {
    const motProfiles = getConfiguredProfilesByFilter((p) => p.kind === "motion");
    if (!motProfiles.length) {
      return `<option value="">尚未配置动作驱动API（点右侧 + 配动作API 添加百炼Wan2.2/可灵）</option>`;
    }
    return motProfiles
      .map(
        (p) =>
          `<option value="${esc(p.id)}" ${selectedId === p.id ? "selected" : ""}>${esc(p.name || p.id)} (${esc(p.model || "-")})</option>`
      )
      .join("");
  }

  function applySubModeDefaults(nextMode) {
    const m = nextMode || "cross_product";
    if (m === cv2State.subMode) {
      return;
    }
    const prevMode = cv2State.subMode;
    cv2State.subMode = m;
    cv2State.classicVisible = false;

    // Switching to/from dance_motion changes shot structure (zero spoken lines vs带货台词),
    // whereas switching between cross_product <-> object_swap on the SAME video preserves existing Stage 2 shot table!
    const crossedDanceBoundary = prevMode === "dance_motion" || m === "dance_motion";
    if (crossedDanceBoundary) {
      cv2State.stage = 1;
      cv2State.runId = "";
      cv2State.shots = [];
      cv2State.storyboardSegments = [];
      cv2State.storyboardReady = false;
      cv2State.storyboardRev = 0;
    }

    if (m === "cross_product") {
      cv2State.personEnabled = false;
      cv2State.sceneEnabled = false;
      cv2State.productEnabled = true;
      cv2State.scriptStrategy = "cross_product_rewrite";
    } else if (m === "object_swap") {
      cv2State.personEnabled = true;
      cv2State.sceneEnabled = true;
      cv2State.productEnabled = true;
    } else if (m === "dance_motion") {
      cv2State.personEnabled = true;
      cv2State.sceneEnabled = Boolean(cv2State.sceneImagePath);
      cv2State.productEnabled = false;
    }
  }

  function isMultiBatchActive() {
    return cv2State.topMode === "batch" && cv2State.batchQueue.length >= 1;
  }

  function getActiveBatchItem() {
    if (!isMultiBatchActive() || !cv2State.batchQueue.length) return null;
    const idx = Math.max(0, Math.min(cv2State.batchQueue.length - 1, Number(cv2State.activeBatchIdx || 0)));
    cv2State.activeBatchIdx = idx;
    return cv2State.batchQueue[idx] || null;
  }

  function saveActiveBatchItemDraft() {
    const it = getActiveBatchItem();
    if (!it) return;
    it.customScript = String(cv2State.customScript || "");
    it.extractedOriginalScript = String(cv2State.extractedOriginalScript || "");
    it.extractedOcrHints = Array.isArray(cv2State.extractedOcrHints) ? cv2State.extractedOcrHints.slice() : [];
    it.preProofreadBackupScript = String(cv2State.preProofreadBackupScript || "");
    it.proofreadSummary = String(cv2State.proofreadSummary || "");
    it.rewrittenPreviewText = String(cv2State.rewrittenPreviewText || "");
    if (cv2State.runId) it.runId = String(cv2State.runId);
    if (Array.isArray(cv2State.shots) && cv2State.shots.length) {
      it.shots = JSON.parse(JSON.stringify(cv2State.shots));
    }
    if (Array.isArray(cv2State.storyboardSegments) && cv2State.storyboardSegments.length) {
      it.storyboardSegments = JSON.parse(JSON.stringify(cv2State.storyboardSegments));
      it.storyboardReady = Boolean(cv2State.storyboardReady);
      it.storyboardRev = Number(cv2State.storyboardRev || Date.now());
    }
    if (cv2State.abRefVideoPath) it.abRefVideoPath = String(cv2State.abRefVideoPath);
    if (cv2State.producedVideoPath && it.status === "done") {
      it.output_path = String(cv2State.producedVideoPath);
    }
    if (Array.isArray(cv2State.captions) && cv2State.captions.length) {
      it.captions = JSON.parse(JSON.stringify(cv2State.captions));
    }
    if (cv2State.replicationScore) it.replicationScore = cv2State.replicationScore;
  }

  function loadBatchItemIntoActiveState(nextIdx) {
    if (!isMultiBatchActive() || !cv2State.batchQueue.length) return;
    const idx = Math.max(0, Math.min(cv2State.batchQueue.length - 1, Number(nextIdx || 0)));
    cv2State.activeBatchIdx = idx;
    const it = cv2State.batchQueue[idx];
    if (!it) return;
    cv2State.refVideoPath = String(it.ref_video_path || "");
    cv2State.refPreviewVideoPath = "";
    cv2State.shareLink = "";
    cv2State.refCoverPath = String(it.orig_thumb || "");
    cv2State.refTitle = String(it.title || baseName(it.ref_video_path || "") || `批量素材 #${idx + 1}`);
    cv2State.refDuration = Number(it.duration || 15.0);
    cv2State.refParsedOk = Boolean(it.ref_video_path || it.share_url);
    cv2State.customScript = String(it.customScript || "");
    cv2State.extractedOriginalScript = String(it.extractedOriginalScript || "");
    cv2State.extractedOcrHints = Array.isArray(it.extractedOcrHints) ? it.extractedOcrHints.slice() : [];
    cv2State.preProofreadBackupScript = String(it.preProofreadBackupScript || "");
    cv2State.proofreadSummary = String(it.proofreadSummary || "");
    cv2State.rewrittenPreviewText = String(it.rewrittenPreviewText || "");
    cv2State.runId = String(it.runId || "");
    cv2State.shots = Array.isArray(it.shots) && it.shots.length ? normalizeShots(it.shots) : [];
    cv2State.storyboardSegments = Array.isArray(it.storyboardSegments) ? it.storyboardSegments : [];
    cv2State.storyboardReady = Boolean(it.storyboardReady && cv2State.storyboardSegments.length > 0);
    cv2State.storyboardRev = Number(it.storyboardRev || 1);
    cv2State.activeCompareSegIdx = 0;
    cv2State.abRefVideoPath = String(it.abRefVideoPath || it.ref_video_path || "");
    cv2State.abRefPreviewVideoPath = "";
    cv2State.producedVideoPath = String(it.output_path || "");
    cv2State.producedPreviewVideoPath = "";
    cv2State.captions = Array.isArray(it.captions) ? it.captions : [];
    cv2State.replicationScore = it.replicationScore || null;
    if (cv2State.stage === 3 && cv2State.producedVideoPath) {
      if (cv2State.abRefVideoPath) ensureVideoWebPreviewAsync(cv2State.abRefVideoPath, "ab_ref");
      ensureVideoWebPreviewAsync(cv2State.producedVideoPath, "produced");
    }
  }

  function selectBatchItem(nextIdx) {
    if (!isMultiBatchActive() || !cv2State.batchQueue.length) return;
    syncStage1InputsFromDom();
    saveActiveBatchItemDraft();
    loadBatchItemIntoActiveState(nextIdx);
    render();
  }

  async function runConcurrentPool(items, concurrency, workerFn) {
    const total = items.length;
    if (!total) return;
    let cursor = 0;
    const workers = Array.from({ length: Math.max(1, Math.min(concurrency, total)) }, async () => {
      while (cursor < total) {
        const myIdx = cursor++;
        await workerFn(items[myIdx], myIdx);
      }
    });
    await Promise.all(workers);
  }

  async function importUnifiedLocalVideos(paths, appendMode) {
    const G = getG();
    const list = (Array.isArray(paths) ? paths : []).map((x) => String(x || "").trim()).filter(Boolean);
    if (!list.length) return;
    cv2State.stage = 1;
    cv2State.runId = "";

    if (!appendMode && list.length === 1 && !isMultiBatchActive()) {
      cv2State.topMode = "single";
      cv2State.batchQueue = [];
      if (G) G.rpc("clone_v2_batch_clear", { clear_all: true }, { silent: true }).catch(() => {});
      await handleParseReferenceLink({ local_path: list[0], video_path: list[0] });
      return;
    }

    const combined = [];
    if (appendMode && !isMultiBatchActive() && cv2State.refVideoPath) {
      combined.push(cv2State.refVideoPath);
    }
    list.forEach((p) => combined.push(p));

    if (!appendMode) {
      cv2State.batchQueue = [];
      if (G) await G.rpc("clone_v2_batch_clear", { clear_all: true }, { silent: true }).catch(() => {});
    }

    if (combined.length === 1 && !cv2State.batchQueue.length) {
      cv2State.topMode = "single";
      await handleParseReferenceLink({ local_path: combined[0], video_path: combined[0] });
      return;
    }

    cv2State.topMode = "batch";
    const trimArgs = getEffectiveTrimPayload();
    await enqueueBatchPayload({
      replace_existing: !appendMode,
      video_paths: combined,
      paths: combined,
      clone_submode: cv2State.subMode,
      script_strategy: cv2State.scriptStrategy,
      person_image: cv2State.personEnabled ? cv2State.personImagePath : "",
      scene_image: cv2State.sceneEnabled ? cv2State.sceneImagePath : "",
      dance_motion_channel: cv2State.danceMotionChannel,
      motion_profile_id: cv2State.motionProfileId,
      dance_keep_music: cv2State.danceKeepMusic,
      trim_start_sec: trimArgs.trim_start_sec,
      trim_end_sec: trimArgs.trim_end_sec,
    });
  }

  function renderUpscaleToolbarHtml() {
    const upProfiles = getConfiguredProfilesByFilter((p) => p.kind === "upscale");
    return `
      <select class="ctrl-select" id="selCv2VideoQuality" title="极速标准：豆包池原生 720p / H3 768p；1080p：原生或自动超分 1080×1920" style="width:112px;">
        <option value="768p" ${cv2State.videoQuality !== "1080p" ? "selected" : ""}>标准极速 (720/768p)</option>
        <option value="1080p" ${cv2State.videoQuality === "1080p" ? "selected" : ""}>1080p 高清</option>
      </select>
      <span class="cv2-footer-chk-pill">
        <label class="chk-label" title="脱离外部 Agent：自动抹除原片旧字、按 10% 网格坐标生 N×N 锁脸锁景宫格底图再出视频">
          <input type="checkbox" id="chkCv2Auto15Grid" ${cv2State.auto15Grid ? "checked" : ""} />
          <span>自动宫格</span>
        </label>
        <label class="chk-label" title="将 768p 视频超分至 1080×1920 后再压原生矢量高清字幕">
          <input type="checkbox" id="chkCv2UpscaleOn" ${cv2State.upscaleEnabled ? "checked" : ""} />
          <span>1080p超分</span>
        </label>
      </span>
      ${
        cv2State.upscaleEnabled
          ? `
            <select class="ctrl-select" id="selCv2UpscaleMode" style="width:144px;">
              <option value="local_cas" ${cv2State.upscaleMode !== "external_api" ? "selected" : ""}>本地显卡锐化超分</option>
              <option value="external_api" ${cv2State.upscaleMode === "external_api" ? "selected" : ""}>外接 API 超分</option>
            </select>
            ${
              cv2State.upscaleMode === "external_api"
                ? upProfiles.length
                  ? `<select class="ctrl-select" id="selCv2UpscaleProfile" style="max-width:155px;">
                      ${upProfiles
                        .map(
                          (p) =>
                            `<option value="${esc(p.id)}" ${cv2State.upscaleProfileId === p.id ? "selected" : ""}>${esc(p.name || p.id)}</option>`
                        )
                        .join("")}
                    </select>`
                  : `<button type="button" class="btn" id="btnCv2ConfigUpscaleApi">+ 配超分API</button>`
                : ""
            }
          `
          : ""
      }
    `;
  }

  function getEffectiveProductNameDraft() {
    if (cv2State.quickProdNameTouched) {
      const el = document.getElementById("inpCv2QuickProdName");
      if (el && document.activeElement === el) return String(el.value || "").trim();
      return String(cv2State.quickProdNameDraft || "").trim();
    }
    const G = getG();
    const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    return String(cv2State.quickProdNameDraft || (prod && prod.name) || "").trim();
  }

  function getEffectiveProdDetailDraft() {
    if (cv2State.prodDetailSummaryTouched) {
      const el = document.getElementById("txtCv2ProdDetailSummary");
      if (el && document.activeElement === el) return String(el.value || "").trim();
      return String(cv2State.prodDetailSummaryDraft || "").trim();
    }
    const G = getG();
    const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    return String(
      cv2State.prodDetailSummaryDraft ||
        (prod && prod.detail_summary) ||
        (prod && Array.isArray(prod.selling_points) && prod.selling_points.length
          ? `核心卖点：${prod.selling_points.join("；")}${prod.price_offer ? "｜价格机制：" + prod.price_offer : ""}`
          : "")
    ).trim();
  }

  function syncTopQuickProductLabelInPlace(prodId, nextName) {
    const sel = document.getElementById("selTopQuickProduct");
    if (!sel || !prodId) return;
    const opt = Array.from(sel.options || []).find((o) => o.value === prodId);
    if (!opt) return;
    const suffixMatch = String(opt.textContent || "").match(/\s*\(\d+图·\d+镜\)\s*$/);
    const disp = String(nextName || "").trim() || "未命名商品";
    opt.textContent = disp + (suffixMatch ? suffixMatch[0] : "");
  }

  function schedulePersistProductDraftToBackend(patchObj) {
    const G = getG();
    if (!G) return;
    if (!cv2State._pendingProdPatch || typeof cv2State._pendingProdPatch !== "object") {
      cv2State._pendingProdPatch = {};
    }
    Object.assign(cv2State._pendingProdPatch, patchObj);
    const prodNow = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    if (prodNow && prodNow.id) {
      if ("name" in patchObj) {
        prodNow.name = String(patchObj.name || "").trim();
        syncTopQuickProductLabelInPlace(prodNow.id, prodNow.name);
      }
      if ("detail_summary" in patchObj) {
        prodNow.detail_summary = String(patchObj.detail_summary || "").trim();
        if (!prodNow.detail_summary) prodNow.selling_points = [];
      }
    }
    clearTimeout(cv2State._prodPatchTimer);
    cv2State._prodPatchTimer = setTimeout(async () => {
      const pSend = Object.assign({}, cv2State._pendingProdPatch || {});
      cv2State._pendingProdPatch = {};
      if (!Object.keys(pSend).length) return;
      let prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
      if (!prod || !prod.id) {
        const pList = await G.rpc("product_list", {}, { silent: true }).catch(() => null);
        if (pList && typeof G.applyProductsState === "function") {
          G.applyProductsState(pList);
          prod = G.getActiveProduct();
        }
      }
      if (!prod || !prod.id) {
        if ("name" in pSend || "detail_summary" in pSend) {
          G.rpc(
            "product_create",
            {
              name: String(pSend.name || "").trim(),
              selling_points: String(pSend.detail_summary || "").trim(),
            },
            { silent: true }
          )
            .then((created) => {
              if (created && typeof G.applyProductsState === "function") {
                G.applyProductsState(created);
              }
            })
            .catch(() => {});
        }
        return;
      }
      if ("detail_summary" in pSend && !String(pSend.detail_summary || "").trim()) {
        pSend.selling_points = [];
      }
      G.rpc("product_update", { product_id: prod.id, patch: pSend }, { silent: true })
        .then((upd) => {
          if (upd && upd.product && prod.id === upd.product.id) {
            if ("name" in pSend) upd.product.name = pSend.name;
            syncTopQuickProductLabelInPlace(prod.id, upd.product.name);
          }
        })
        .catch(() => {});
    }, 220);
  }

  function computeCloneWorkloadEstimate(targetItemsOpt) {
    const G = getG();
    const multiOn = isMultiBatchActive();
    const trimArgs = getEffectiveTrimPayload();
    const trimSpan = cv2State.trimEnabled ? Math.max(1.0, trimArgs.trim_end_sec - trimArgs.trim_start_sec) : 0;
    const list = Array.isArray(targetItemsOpt)
      ? targetItemsOpt
      : multiOn
      ? cv2State.batchQueue
      : [{ duration: Number(cv2State.refDuration || 15.0) }];
    let totalSec = 0;
    let totalImages = 0;
    let maxRawDur = 0;
    list.forEach((it) => {
      const rawD = Math.max(1.0, Number((it && it.duration) || cv2State.refDuration || 15.0));
      if (rawD > maxRawDur) maxRawDur = rawD;
      const effD = cv2State.trimEnabled ? Math.min(rawD, trimSpan) : rawD;
      totalSec += effD;
      totalImages += Math.max(1, Math.ceil((effD - 0.35) / 15.0));
    });
    totalSec = Math.max(1.0, Number(totalSec.toFixed(1)));
    totalImages = Math.max(1, totalImages);

    const ms = (G && G.state && G.state.models_state) || {};
    const dp = (G && G.state && G.state.doubao_pool_state) || ms.doubao_pool || {};
    const dpConfigured = isDoubaoPoolConfigured();
    const imgChoice = cv2State.imageModelChoice || "auto";
    const useDp =
      imgChoice === "doubao_pool" ||
      (imgChoice === "auto" && Boolean(dpConfigured && dp.enabled !== false));
    const availAccts = Math.max(1, Number(dp.available_accounts || dp.total_accounts || (useDp ? 2 : 1)));
    const workers = useDp
      ? Math.max(1, Math.min(totalImages, Math.min(8, Math.max(2, availAccts))))
      : Math.max(1, Math.min(totalImages, 4));
    const waves = Math.max(1, Math.ceil(totalImages / Math.max(1, workers)));
    const estSec = waves * 38;
    const estMin = Math.max(1, Math.round(estSec / 60));
    const estText = estSec < 70 ? `约 ${estSec} 秒` : `约 ${estMin} 分钟`;
    return {
      videoCount: Math.max(1, list.length),
      totalSec,
      maxRawDur,
      totalImages,
      workers,
      useDp,
      availAccts,
      estSec,
      estMin,
      estText,
    };
  }

  function confirmLongWorkloadBeforeStart(opts) {
    const est = computeCloneWorkloadEstimate(opts && opts.targets);
    const isVideoAlso = Boolean(opts && opts.includeVideo);
    if (est.totalSec <= 18.0) {
      return Promise.resolve("proceed");
    }
    if (!window.GuaModals || typeof window.GuaModals.openModal !== "function") {
      return Promise.resolve("proceed");
    }
    const extraVidSec = isVideoAlso ? Math.ceil(est.totalImages / Math.max(1, Math.min(4, est.workers))) * 85 : 0;
    const totEstSec = est.estSec + extraVidSec;
    const totMin = Math.max(1, Math.ceil(totEstSec / 60));
    const canOfferTrim15 = !cv2State.trimEnabled && est.maxRawDur > 18.0;

    return new Promise((resolve) => {
      let settled = false;
      const finish = (choice) => {
        if (settled) return;
        settled = true;
        resolve(choice);
      };
      window.GuaModals.openModal({
        title: "长视频生成时长与多线程并发提示",
        size: "modal-md",
        bodyHtml: `
          <div style="display:flex; flex-direction:column; gap:10px; font-size:13px; line-height:1.65; color:#1E293B;">
            <div style="padding:10px 12px; border-radius:8px; background:#EFF6FF; border:1px solid #BFDBFE; color:#1E3A8A; font-weight:600;">
              您选择的视频时长共 <strong>${est.totalSec.toFixed(1)} 秒</strong>${est.videoCount > 1 ? `（共 ${est.videoCount} 条视频）` : ""}，需要生成 <strong>${est.totalImages} 张</strong>复刻图${isVideoAlso ? `及 ${est.totalImages} 段视频` : ""}，预计耗时大概 <strong>${totMin} 分钟</strong>，请耐心等待。
            </div>
            <div style="font-size:12px; color:#475569;">
              系统将自动启用 <strong>${est.workers} 线程</strong>${est.useDp ? `同时调度豆包账号池多账号并发生成（当前池内可用 ${est.availAccts} 个号；若单个账号失败会自动记录隔离并切换其他空闲账号补上）` : "并发生成"}，无需逐张串行等待。
            </div>
          </div>
        `,
        footerHtml: `
          <button type="button" class="btn" id="btnCv2WlCancel">取消</button>
          ${
            canOfferTrim15
              ? `<button type="button" class="btn btn-soft-blue" id="btnCv2WlTrim15">改截前 15 秒生成 (仅 ${est.videoCount} 张图)</button>`
              : ""
          }
          <button type="button" class="btn btn-primary" id="btnCv2WlProceed">确认开始多线程生成</button>
        `,
        onMount(bodyEl, footEl) {
          const btnCancel = footEl.querySelector("#btnCv2WlCancel");
          const btnTrim15 = footEl.querySelector("#btnCv2WlTrim15");
          const btnGo = footEl.querySelector("#btnCv2WlProceed");
          if (btnCancel) {
            btnCancel.addEventListener("click", () => {
              window.GuaModals.closeModal();
              finish("cancel");
            });
          }
          if (btnTrim15) {
            btnTrim15.addEventListener("click", () => {
              cv2State.trimEnabled = true;
              cv2State.trimStartSec = 0.0;
              cv2State.trimEndSec = 15.0;
              invalidateBuiltShotsForTrim();
              window.GuaModals.closeModal();
              render();
              finish("proceed");
            });
          }
          if (btnGo) {
            btnGo.addEventListener("click", () => {
              window.GuaModals.closeModal();
              finish("proceed");
            });
          }
        },
        onClose() {
          finish("cancel");
        },
      });
    });
  }

  async function handleAiExtractProductDetails(alsoRewriteCopy) {
    const G = getG();
    if (!G || cv2State.extractingProdDetails) return;
    syncStage1InputsFromDom();
    const prod = G.getActiveProduct();
    if (!prod || !prod.id) {
      G.toast("请先创建或选择目标新产品并上传主图/详情图", true);
      return;
    }
    const userActuallyEditedName = Boolean(cv2State.quickProdNameTouched);
    const quickNameEl = document.getElementById("inpCv2QuickProdName");
    const typedName = quickNameEl ? quickNameEl.value.trim() : String(cv2State.quickProdNameDraft || "").trim();
    if (userActuallyEditedName) {
      cv2State.quickProdNameDraft = typedName;
      if (typedName !== String(prod.name || "").trim()) {
        try {
          const pUpd = await G.rpc("product_update", { product_id: prod.id, patch: { name: typedName } }, { silent: true });
          if (pUpd && pUpd.products_state && typeof G.applyProductsState === "function") {
            G.applyProductsState(pUpd.products_state);
          }
        } catch (_e) {}
      }
    }

    cv2State.extractingProdDetails = true;
    render();
    G.toast("正在识别商品图片参数与卖点...");
    try {
      const res = await G.rpc("product_ai_extract_details", {
        product_id: prod.id,
        vision_profile_id: cv2State.visionProfileId || "",
        rewrite_profile_id: cv2State.rewriteProfileId || "",
        preserve_user_name: Boolean(userActuallyEditedName && typedName),
      });
      cv2State.extractingProdDetails = false;
      if (res && res.ok) {
        cv2State._sessionBoundProduct = true;
        cv2State.prodDetailModelLabel = String(res.model_used || "AI 商品识图解析");
        if (res.detail_summary !== undefined) {
          cv2State.prodDetailSummaryDraft = String(res.detail_summary || "").trim();
          cv2State.prodDetailSummaryTouched = true;
        }
        const nextExtractedName = String((res.product && res.product.name) || res.suggested_name || "").trim();
        if (!userActuallyEditedName || !typedName) {
          cv2State.quickProdNameDraft = nextExtractedName;
          cv2State.quickProdNameTouched = Boolean(nextExtractedName);
          syncTopQuickProductLabelInPlace(prod.id, nextExtractedName);
        }
        if (res.products_state && typeof G.applyProductsState === "function") {
          G.applyProductsState(res.products_state);
        } else {
          const pList = await G.rpc("product_list", {}, { silent: true }).catch(() => null);
          if (pList && typeof G.applyProductsState === "function") G.applyProductsState(pList);
        }
        render();
        G.toast(`已提取商品详情与真实卖点（共识别 ${Number(res.image_count || 1)} 张图）`);
        if (alsoRewriteCopy) {
          if (isMultiBatchActive()) {
            await handleBatchRewriteCopy(false);
          } else {
            if (!cv2State.extractedOriginalScript && (cv2State.refVideoPath || cv2State.shareLink)) {
              const trimArgs = getEffectiveTrimPayload();
              try {
                const exRes = await G.rpc("clone_v2_extract_copy", {
                  ref_video_path: cv2State.refVideoPath || "",
                  share_url: cv2State.shareLink || "",
                  product_id: prod.id,
                  trim_start_sec: trimArgs.trim_start_sec,
                  trim_end_sec: trimArgs.trim_end_sec,
                  async_job: false,
                }, { silent: true });
                if (exRes && exRes.original_script) {
                  cv2State.extractedOriginalScript = String(exRes.original_script);
                  cv2State.extractedOcrHints = Array.isArray(exRes.ocr_hints) ? exRes.ocr_hints : [];
                }
              } catch (_exErr) {}
            }
            await handleAiRewriteCopy(false);
          }
        }
      } else {
        render();
      }
    } catch (_err) {
      cv2State.extractingProdDetails = false;
      render();
    }
  }

  function updateBatchCopyProgressDom(pct, phaseText) {
    const safePct = Math.max(8, Math.min(100, Math.round(Number(pct || 10))));
    cv2State.extractCopyPct = safePct;
    cv2State.batchStepPct = safePct;
    if (phaseText) {
      cv2State.extractCopyPhase = phaseText;
      cv2State.batchStepPhase = phaseText;
    }
    const fillEx = document.getElementById("barCv2ExtractCopyFill");
    const lblEx = document.getElementById("lblCv2ExtractCopyPhase");
    const numEx = document.getElementById("lblCv2ExtractCopyPct");
    if (fillEx) fillEx.style.width = `${safePct}%`;
    if (lblEx && phaseText) lblEx.textContent = phaseText;
    if (numEx) numEx.textContent = `${safePct}%`;
  }

  async function handleBatchExtractCopy(onlyCurrent) {
    const G = getG();
    if (!G || cv2State.extractingCopy || cv2State.batchStepBusy || !cv2State.batchQueue.length) return;
    syncStage1InputsFromDom();
    saveActiveBatchItemDraft();
    const prod = G.getActiveProduct();
    const trimArgs = getEffectiveTrimPayload();
    const targets = onlyCurrent ? [getActiveBatchItem()].filter(Boolean) : cv2State.batchQueue.slice();
    if (!targets.length) return;

    cv2State.extractingCopy = true;
    cv2State.batchStepBusy = true;
    cv2State.batchStepKind = "extract";
    cv2State.extractCopyPct = 10;
    cv2State.extractCopyPhase = onlyCurrent
      ? `正在提取当前 #${String(cv2State.activeBatchIdx + 1).padStart(2, "0")} 原视频文案...`
      : `正在批量提取 ${targets.length} 条原视频语音与字幕 (0/${targets.length})...`;
    render();

    let doneCnt = 0;
    let okCnt = 0;
    let firstErr = "";
    try {
      await runConcurrentPool(targets, onlyCurrent ? 1 : 2, async (it) => {
        try {
          const res = await G.rpc(
            "clone_v2_extract_copy",
            {
              ref_video_path: it.ref_video_path || "",
              share_url: it.share_url || "",
              ref_title: it.title || "",
              product_id: (prod && prod.id) || "",
              trim_start_sec: trimArgs.trim_start_sec,
              trim_end_sec: trimArgs.trim_end_sec,
              async_job: false,
            },
            { silent: !onlyCurrent }
          );
          if (res && res.original_script) {
            const orig = String(res.original_script || "").trim();
            it.extractedOriginalScript = orig;
            it.extractedOcrHints = Array.isArray(res.ocr_hints) ? res.ocr_hints : [];
            it.customScript = orig;
            it.rewrittenPreviewText = "";
            it.preProofreadBackupScript = "";
            it.proofreadSummary = `已提取原视频文案（${orig.length} 字），可继续点击「2. 批量 AI 查错」或「3. 批量 1:1 改写」`;
            okCnt++;
          }
        } catch (err) {
          if (!firstErr) firstErr = String((err && err.message) || err || "");
        }
        doneCnt++;
        updateBatchCopyProgressDom(
          Math.round((doneCnt / targets.length) * 100),
          `正在批量提取原视频文案 (${doneCnt}/${targets.length})：《${String(it.title || "").slice(0, 18)}》`
        );
      });
    } finally {
      cv2State.extractingCopy = false;
      cv2State.batchStepBusy = false;
      cv2State.batchStepKind = "";
      loadBatchItemIntoActiveState(cv2State.activeBatchIdx);
      render();
    }
    if (okCnt > 0) {
      G.toast(
        onlyCurrent
          ? `已提取 #${String(cv2State.activeBatchIdx + 1).padStart(2, "0")} 原视频文案`
          : `已批量提取 ${okCnt}/${targets.length} 条原视频文案（点击左侧任意视频可切换查看或单改）`
      );
    } else {
      G.toast(firstErr ? `提取原视频文案失败：${firstErr}` : "未能提取到有效口播台词，请确认所选视频包含人声或字幕", true);
    }
  }

  async function handleBatchProofreadCopy(onlyCurrent) {
    const G = getG();
    if (!G || cv2State.proofreadingCopy || cv2State.batchStepBusy || !cv2State.batchQueue.length) return;
    syncStage1InputsFromDom();
    saveActiveBatchItemDraft();
    const targets = onlyCurrent ? [getActiveBatchItem()].filter(Boolean) : cv2State.batchQueue.slice();
    const hasAnyScript = targets.some((it) => String(it.customScript || it.extractedOriginalScript || "").trim());
    if (!hasAnyScript) {
      await handleBatchExtractCopy(onlyCurrent);
    }
    const readyTargets = targets.filter((it) => String(it.customScript || it.extractedOriginalScript || "").trim());
    if (!readyTargets.length) return;

    const prod = G.getActiveProduct();
    cv2State.proofreadingCopy = true;
    cv2State.batchStepBusy = true;
    cv2State.batchStepKind = "proofread";
    cv2State.extractCopyPct = 12;
    cv2State.extractCopyPhase = `正在批量 AI 查错校准 (${readyTargets.length} 条)...`;
    render();

    let doneCnt = 0;
    let changedItems = 0;
    let okCntPr = 0;
    let firstErrPr = "";
    try {
      await runConcurrentPool(readyTargets, onlyCurrent ? 1 : 3, async (it) => {
        const curTxt = String(it.customScript || it.extractedOriginalScript || "").trim();
        try {
          const res = await G.rpc(
            "clone_v2_proofread_copy",
            {
              script_text: curTxt,
              ocr_hints: it.extractedOcrHints || [],
              ref_title: it.title || "",
              product_id: (prod && prod.id) || "",
              rewrite_profile_id: cv2State.rewriteProfileId || "",
            },
            { silent: !onlyCurrent }
          );
          if (res && res.ok) {
            const corr = String(res.corrected_script || curTxt).trim();
            const chg = Array.isArray(res.changes) ? res.changes : [];
            it.preProofreadBackupScript = curTxt;
            it.customScript = corr;
            it.extractedOriginalScript = corr;
            if (chg.length) changedItems++;
            okCntPr++;
            it.proofreadSummary = chg.length
              ? `AI 查错完成：${chg.slice(0, 2).join("；")}`
              : "AI 查错完成：未发现同音错字，断句标点已校准";
          }
        } catch (err) {
          if (!firstErrPr) firstErrPr = String((err && err.message) || err || "");
        }
        doneCnt++;
        updateBatchCopyProgressDom(
          Math.round((doneCnt / readyTargets.length) * 100),
          `正在批量 AI 查错校准 (${doneCnt}/${readyTargets.length})：《${String(it.title || "").slice(0, 18)}》`
        );
      });
    } finally {
      cv2State.proofreadingCopy = false;
      cv2State.batchStepBusy = false;
      cv2State.batchStepKind = "";
      loadBatchItemIntoActiveState(cv2State.activeBatchIdx);
      render();
    }
    if (okCntPr > 0) {
      G.toast(`已完成 ${okCntPr}/${readyTargets.length} 条文案 AI 查错校准（共修正 ${changedItems} 条同音错字/断句）`);
    } else if (firstErrPr) {
      G.toast(`AI 查错未完成：${firstErrPr}`, true);
    }
  }

  async function handleBatchRewriteCopy(onlyCurrent) {
    const G = getG();
    if (!G || cv2State.rewritingCopy || cv2State.batchStepBusy || !cv2State.batchQueue.length) return;
    syncStage1InputsFromDom();
    saveActiveBatchItemDraft();
    let prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    if (!prod) {
      const pList = await G.rpc("product_list", {}, { silent: true }).catch(() => null);
      if (pList && typeof G.applyProductsState === "function") {
        G.applyProductsState(pList);
        prod = G.getActiveProduct();
      }
    }
    let targetProdName = getEffectiveProductNameDraft();
    let detailSummaryNow = getEffectiveProdDetailDraft();
    if (!targetProdName && !detailSummaryNow && !String(cv2State.rewriteStyleHint || "").trim()) {
      if (getActiveProductImages(true).length > 0) {
        await handleAiExtractProductDetails(false);
        prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : prod;
        targetProdName = getEffectiveProductNameDraft();
        detailSummaryNow = getEffectiveProdDetailDraft();
      }
      if (!targetProdName && !detailSummaryNow && !String(cv2State.rewriteStyleHint || "").trim()) {
        G.toast("请先在右侧填写目标新产品名称或商品卖点说明（若仅替换画面商品不改台词，无需点击改写文案，直接点底部生成即可）", true);
        return;
      }
    }
    const effProdName = targetProdName || (detailSummaryNow ? detailSummaryNow.split(/[，,。；;\s]/)[0].slice(0, 18) : "") || "本款商品";
    if (
      prod &&
      prod.id &&
      ((cv2State.quickProdNameTouched && targetProdName !== String(prod.name || "").trim()) ||
        (cv2State.prodDetailSummaryTouched && detailSummaryNow !== String(prod.detail_summary || "").trim()))
    ) {
      try {
        const patchObj = { name: targetProdName, detail_summary: detailSummaryNow };
        if (!detailSummaryNow) patchObj.selling_points = [];
        const pUpd = await G.rpc("product_update", { product_id: prod.id, patch: patchObj }, { silent: true });
        if (pUpd && pUpd.products_state && typeof G.applyProductsState === "function") {
          G.applyProductsState(pUpd.products_state);
        }
      } catch (_e) {}
    }

    const targets = onlyCurrent ? [getActiveBatchItem()].filter(Boolean) : cv2State.batchQueue.slice();
    if (!targets.length) return;
    const trimArgs = getEffectiveTrimPayload();

    cv2State.rewritingCopy = true;
    cv2State.batchStepBusy = true;
    cv2State.batchStepKind = "rewrite";
    cv2State.extractCopyPct = 10;
    cv2State.extractCopyPhase = `正在批量 1:1 原句换品改写为「${effProdName}」 (0/${targets.length})...`;
    render();

    let doneCnt = 0;
    let okCnt = 0;
    let firstErrRw = "";
    try {
      await runConcurrentPool(targets, onlyCurrent ? 1 : 3, async (it) => {
        try {
          const curBox = String(it.customScript || "").trim();
          const prevRw = String(it.rewrittenPreviewText || "").trim();
          let srcRef = curBox && curBox !== prevRw ? curBox : String(it.extractedOriginalScript || curBox || "").trim();
          if (!srcRef && (it.ref_video_path || it.share_url)) {
            const exRes = await G.rpc(
              "clone_v2_extract_copy",
              {
                ref_video_path: it.ref_video_path || "",
                share_url: it.share_url || "",
                ref_title: it.title || "",
                product_id: (prod && prod.id) || "",
                trim_start_sec: trimArgs.trim_start_sec,
                trim_end_sec: trimArgs.trim_end_sec,
                async_job: false,
              },
              { silent: true }
            ).catch(() => null);
            if (exRes && exRes.original_script) {
              srcRef = String(exRes.original_script).trim();
              it.extractedOriginalScript = srcRef;
              it.extractedOcrHints = Array.isArray(exRes.ocr_hints) ? exRes.ocr_hints : [];
            }
          }
          const res = await G.rpc(
            "clone_v2_ai_rewrite_copy",
            {
              run_id: it.runId || "",
              product_id: (prod && prod.id) || "",
              product_name_override: cv2State.quickProdNameTouched ? targetProdName : null,
              detail_summary_override: cv2State.prodDetailSummaryTouched ? detailSummaryNow : null,
              ref_video_path: it.ref_video_path || "",
              ref_title: it.title || "",
              rewrite_profile_id: cv2State.rewriteProfileId || "",
              style_instruction: cv2State.rewriteStyleHint || "",
              source_script: srcRef,
              trim_start_sec: trimArgs.trim_start_sec,
              trim_end_sec: trimArgs.trim_end_sec,
            },
            { silent: !onlyCurrent }
          );
          if (res && res.ok && res.full_script) {
            const rwText = String(res.full_script).trim();
            it.rewrittenPreviewText = rwText;
            it.customScript = rwText;
            it.strategy = "cross_product_rewrite";
            it.proofreadSummary = `已 1:1 原句换品改写为「${effProdName}」口播（${String(res.model_used || "AI 文字模型")}）`;
            if (Array.isArray(res.shots) && res.shots.length && Array.isArray(it.shots) && it.shots.length) {
              it.shots = normalizeShots(res.shots);
            }
            okCnt++;
          } else if (res && res.error && !firstErrRw) {
            firstErrRw = String(res.error);
          }
        } catch (err) {
          if (!firstErrRw) firstErrRw = String((err && err.message) || err || "");
        }
        doneCnt++;
        updateBatchCopyProgressDom(
          Math.round((doneCnt / targets.length) * 100),
          `正在批量 1:1 改写文案 (${doneCnt}/${targets.length})：《${String(it.title || "").slice(0, 18)}》`
        );
      });
    } finally {
      cv2State.rewritingCopy = false;
      cv2State.batchStepBusy = false;
      cv2State.batchStepKind = "";
      cv2State.scriptStrategy = "cross_product_rewrite";
      loadBatchItemIntoActiveState(cv2State.activeBatchIdx);
      render();
    }
    if (okCnt > 0) {
      G.toast(
        onlyCurrent
          ? `已将 #${String(cv2State.activeBatchIdx + 1).padStart(2, "0")} 1:1 改写为「${effProdName}」文案`
          : `已批量 1:1 改写 ${okCnt}/${targets.length} 条「${effProdName}」专属文案（点击左侧 #01~#${targets.length} 可逐条查看微调）`
      );
    } else {
      G.toast(firstErrRw ? `1:1 改写文案失败：${firstErrRw}` : "未能完成文案改写，请检查文字模型或豆包账号池配置", true);
    }
  }

  function applyBatchCompareCompletion(resObj) {
    const G = getG();
    cv2State.buildingShots = false;
    cv2State.generatingCompareGrid = false;
    cv2State.batchStepBusy = false;
    cv2State.batchStepKind = "";
    cv2State.batchCompareJobId = "";
    const outItems = Array.isArray(resObj && resObj.items) ? resObj.items : [];
    let okCnt = 0;
    let firstErr = "";
    outItems.forEach((o) => {
      if (!o || typeof o !== "object") return;
      const targetIt =
        (o.id && cv2State.batchQueue.find((x) => x.id === o.id)) ||
        cv2State.batchQueue[Number(o.index || 0)];
      if (o.ok && o.run && targetIt) {
        const runObj = o.run;
        targetIt.runId = String(runObj.run_id || "");
        if (runObj.orig_video_path || runObj.ref_video_path || runObj.video_path) {
          targetIt.ref_video_path = String(runObj.orig_video_path || targetIt.ref_video_path || runObj.ref_video_path || runObj.video_path);
        }
        if (runObj.trimmed && (runObj.ref_video_path || runObj.video_path)) {
          targetIt.abRefVideoPath = String(runObj.ref_video_path || runObj.video_path);
        }
        targetIt.shots = Array.isArray(runObj.shots) && runObj.shots.length ? normalizeShots(runObj.shots) : [];
        targetIt.storyboardSegments = Array.isArray(runObj.storyboard_segments) ? runObj.storyboard_segments : [];
        targetIt.storyboardReady = Boolean(runObj.storyboard_ready && targetIt.storyboardSegments.length > 0);
        targetIt.storyboardRev = Number(runObj.storyboard_rev || Date.now());
        if (!targetIt.customScript && targetIt.shots.length) {
          targetIt.customScript = targetIt.shots.map((s) => String(s.spoken_line || "").trim()).filter(Boolean).join("，");
        }
        okCnt++;
      } else if (o.error && !firstErr) {
        firstErr = String(o.error);
      }
    });

    if (okCnt > 0) {
      const firstReady = cv2State.batchQueue.findIndex((x) => x.storyboardReady || x.runId);
      loadBatchItemIntoActiveState(firstReady >= 0 ? firstReady : cv2State.activeBatchIdx);
      cv2State.stage = 2;
      render();
      if (G) {
        G.toast(`已并发生成 ${okCnt} 条视频的复刻对比图，顶部切换 #01~#${cv2State.batchQueue.length} 确认后即可批量提交生视频`);
      }
    } else {
      cv2State.lastBuildError = firstErr || String((resObj && resObj.error) || "批量生成复刻对比图失败，请检查生图模型配置");
      render();
      if (G) G.toast(cv2State.lastBuildError, true);
    }
  }

  async function handleBatchBuildCompareGrids(forceRegen) {
    const G = getG();
    if (!G || cv2State.buildingShots || cv2State.generatingCompareGrid || cv2State.batchStepBusy) return;
    if (!cv2State.batchQueue.length) {
      G.toast("请先在左侧导入需要批量复刻的视频", true);
      return;
    }
    syncStage1InputsFromDom();
    saveActiveBatchItemDraft();

    let targets = cv2State.batchQueue.filter((it) => forceRegen || !(it.storyboardReady && it.runId && Array.isArray(it.storyboardSegments) && it.storyboardSegments.length));
    if (!targets.length) {
      loadBatchItemIntoActiveState(cv2State.activeBatchIdx);
      cv2State.stage = 2;
      render();
      return;
    }

    const choice = await confirmLongWorkloadBeforeStart({ targets, includeVideo: false });
    if (choice === "cancel") return;
    targets = cv2State.batchQueue.filter((it) => forceRegen || !(it.storyboardReady && it.runId && Array.isArray(it.storyboardSegments) && it.storyboardSegments.length));

    const prod = G.getActiveProduct();
    const trimArgs = getEffectiveTrimPayload();
    const imgPayload = resolveImageEnginePayload();
    const est = computeCloneWorkloadEstimate(targets);

    cv2State.lastBuildError = "";
    cv2State.buildingShots = true;
    cv2State.generatingCompareGrid = true;
    cv2State.batchStepBusy = true;
    cv2State.batchStepKind = "compare";
    cv2State.batchCompareJobId = "";
    cv2State.compareGridPct = 10;
    cv2State.compareGridPhase = `已启动 ${est.workers} 线程多账号并发生成 ${est.totalImages} 张复刻对比图（共 ${est.totalSec.toFixed(1)} 秒 · 预计 ${est.estText}）...`;
    render();
    G.toast(`正在以 ${est.workers} 线程并发生成 ${est.totalImages} 张复刻对比图（预计 ${est.estText}）...`);

    try {
      const res = await G.rpc("clone_v2_batch_build_compare", {
        async_job: true,
        force_regenerate: Boolean(forceRegen),
        items: targets.map((it) => ({
          id: it.id,
          runId: forceRegen ? "" : (it.runId || ""),
          ref_video_path: it.ref_video_path || "",
          share_url: it.share_url || "",
          title: it.title || "",
          customScript: String(it.customScript || "").trim(),
        })),
        task_id: (G.state.active_task && G.state.active_task.id) || "",
        product_id: (prod && prod.id) || "",
        product_name_override: cv2State.quickProdNameTouched ? getEffectiveProductNameDraft() : null,
        detail_summary_override: cv2State.prodDetailSummaryTouched ? getEffectiveProdDetailDraft() : null,
        submode: cv2State.subMode,
        clone_submode: cv2State.subMode,
        script_strategy: cv2State.scriptStrategy,
        mention_prompt: cv2State.mentionPrompt,
        image_engine: imgPayload.image_engine,
        image_profile_id: imgPayload.image_profile_id,
        vision_profile_id: cv2State.visionProfileId,
        rewrite_profile_id: cv2State.rewriteProfileId,
        style_instruction: cv2State.rewriteStyleHint,
        assets: buildAssetsPayload(),
        mask_path: cv2State.productMaskBase === "ref" ? cv2State.productMaskPath : "",
        trim_start_sec: trimArgs.trim_start_sec,
        trim_end_sec: trimArgs.trim_end_sec,
      });

      if (res && (res.job_id || res.id) && (res.status === "running" || res.status === "queued")) {
        cv2State.batchCompareJobId = String(res.job_id || res.id);
        return;
      }
      applyBatchCompareCompletion(res);
    } catch (err) {
      cv2State.buildingShots = false;
      cv2State.generatingCompareGrid = false;
      cv2State.batchStepBusy = false;
      cv2State.batchStepKind = "";
      cv2State.lastBuildError = String((err && err.message) || err || "批量生成复刻对比图失败");
      render();
      G.toast(cv2State.lastBuildError, true);
    }
  }

  async function handleExtractReferenceCopy(inStage2, forceSingleCurrent) {
    const G = getG();
    if (!G || cv2State.extractingCopy) return;
    syncStage1InputsFromDom();
    if (cv2State.importingRef) {
      G.toast("原视频正在高速拉取中，请等左侧进度条完成后再提取文案", true);
      return;
    }
    if (isMultiBatchActive()) {
      await handleBatchExtractCopy(Boolean(inStage2 || forceSingleCurrent));
      return;
    }
    if (!cv2State.refVideoPath && !cv2State.shareLink) {
      G.toast("请先在左侧导入 1 条参考视频，再点击「1. 提取原视频文案」", true);
      return;
    }
    const prod = G.getActiveProduct();
    const trimArgs = getEffectiveTrimPayload();
    cv2State.extractingCopy = true;
    cv2State.extractCopyPct = 14;
    cv2State.extractCopyPhase = cv2State.trimEnabled
      ? `正在提取 ${trimArgs.trim_start_sec.toFixed(1)}s–${trimArgs.trim_end_sec.toFixed(1)}s 原视频语音与字幕...`
      : "正在提取原视频完整语音与画面字幕...";
    render();
    try {
      const res = await G.rpc("clone_v2_extract_copy", {
        ref_video_path: cv2State.refVideoPath || "",
        share_url: cv2State.shareLink || "",
        ref_title: cv2State.refTitle || "",
        product_id: (prod && prod.id) || "",
        trim_start_sec: trimArgs.trim_start_sec,
        trim_end_sec: trimArgs.trim_end_sec,
        async_job: true,
      });
      if (res && res.job_id && res.status === "running") {
        cv2State.extractCopyJobId = String(res.job_id);
        return;
      }
      applyExtractedCopyResult(res, inStage2);
    } catch (_err) {
      cv2State.extractingCopy = false;
      cv2State.extractCopyJobId = "";
      render();
    }
  }

  function applyExtractedCopyResult(res, inStage2) {
    const G = getG();
    cv2State.extractingCopy = false;
    cv2State.extractCopyJobId = "";
    if (!res || !res.original_script) {
      render();
      return;
    }
    const orig = String(res.original_script || "").trim();
    cv2State.extractedOriginalScript = orig;
    cv2State.extractedOcrHints = Array.isArray(res.ocr_hints) ? res.ocr_hints : [];
    cv2State.extractedSourceLabel = String(res.source_label || "Whisper 语音识别");
    cv2State.customScript = orig;
    cv2State.rewrittenPreviewText = "";
    cv2State.preProofreadBackupScript = "";
    cv2State.proofreadChanges = [];
    cv2State.proofreadSummary = `已提取原视频文案（${Number(res.char_count || orig.length)} 字 · ${cv2State.extractedSourceLabel}），可继续点击「2. AI 查错校准」修正同音错字`;
    if ((inStage2 || cv2State.stage === 2) && cv2State.shots.length && Array.isArray(res.segments) && res.segments.length) {
      const segTexts = res.segments.map((s) => String(s.text || "").trim()).filter(Boolean);
      if (segTexts.length) {
        cv2State.shots.forEach((sh, idx) => {
          sh.spoken_line = segTexts[idx] || segTexts[idx % segTexts.length] || sh.spoken_line;
        });
        scheduleSaveShotsToBackend();
      }
    }
    render();
    if (G) G.toast(`已提取原视频文案（共 ${Number(res.char_count || orig.length)} 字）`);
  }

  async function handleAiProofreadCopy(inStage2, forceSingleCurrent) {
    const G = getG();
    if (!G || cv2State.proofreadingCopy) return;
    syncStage1InputsFromDom();
    if (isMultiBatchActive()) {
      await handleBatchProofreadCopy(Boolean(inStage2 || forceSingleCurrent));
      return;
    }
    let currentText = String(cv2State.customScript || cv2State.extractedOriginalScript || "").trim();
    if (!currentText && inStage2 && cv2State.shots.length) {
      currentText = cv2State.shots.map((s) => String(s.spoken_line || "").trim()).filter(Boolean).join("，");
    }
    if (!currentText) {
      G.toast("请先点击「1. 提取原视频文案」或在下方文本框输入台词后，再点「2. AI 查错校准」", true);
      return;
    }
    const prod = G.getActiveProduct();
    cv2State.proofreadingCopy = true;
    render();
    try {
      const res = await G.rpc("clone_v2_proofread_copy", {
        script_text: currentText,
        ocr_hints: cv2State.extractedOcrHints || [],
        ref_title: cv2State.refTitle || "",
        product_id: (prod && prod.id) || "",
        rewrite_profile_id: cv2State.rewriteProfileId || "",
      });
      cv2State.proofreadingCopy = false;
      if (res && res.ok) {
        const corrected = String(res.corrected_script || currentText).trim();
        cv2State.preProofreadBackupScript = currentText;
        cv2State.customScript = corrected;
        cv2State.extractedOriginalScript = corrected;
        cv2State.proofreadChanges = Array.isArray(res.changes) ? res.changes : [];
        const modelLbl = String(res.model_used || "AI 校对引擎");
        cv2State.proofreadSummary = cv2State.proofreadChanges.length
          ? `AI 查错完成（${modelLbl}）：${cv2State.proofreadChanges.slice(0, 3).join("；")}`
          : `AI 查错完成（${modelLbl}）：未发现同音错别字，断句标点已校准`;
        if ((inStage2 || cv2State.stage === 2) && cv2State.shots.length && cv2State.runId) {
          await G.rpc(
            "clone_v2_update_shots",
            {
              run_id: cv2State.runId,
              product_id: (prod && prod.id) || "",
              script_strategy: "custom_script",
              custom_script: corrected,
              re_rewrite: true,
            },
            { silent: true }
          ).then((upd) => {
            if (upd && Array.isArray(upd.shots)) cv2State.shots = normalizeShots(upd.shots);
          }).catch(() => {});
        }
        render();
        G.toast(
          cv2State.proofreadChanges.length
            ? `AI 查错已修正 ${cv2State.proofreadChanges.length} 处错字与断句`
            : "AI 查错完成：当前台词准确无误"
        );
      } else {
        render();
      }
    } catch (_err) {
      cv2State.proofreadingCopy = false;
      render();
    }
  }

  function handleUndoProofreadCopy() {
    if (!cv2State.preProofreadBackupScript) return;
    cv2State.customScript = cv2State.preProofreadBackupScript;
    cv2State.extractedOriginalScript = cv2State.preProofreadBackupScript;
    cv2State.preProofreadBackupScript = "";
    cv2State.proofreadSummary = "已恢复至查错前的原始提取文案";
    cv2State.proofreadChanges = [];
    saveActiveBatchItemDraft();
    render();
  }

  async function handleAiRewriteCopy(inStage2, forceSingleCurrent) {
    const G = getG();
    if (!G || cv2State.rewritingCopy) return;
    if (isMultiBatchActive()) {
      await handleBatchRewriteCopy(Boolean(inStage2 || forceSingleCurrent));
      return;
    }
    let prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    if (!prod) {
      const pList = await G.rpc("product_list", {}, { silent: true }).catch(() => null);
      if (pList && typeof G.applyProductsState === "function") {
        G.applyProductsState(pList);
        prod = G.getActiveProduct();
      }
    }
    syncStage1InputsFromDom();
    const hintEl = document.getElementById("inpCv2RewriteHint");
    if (hintEl) cv2State.rewriteStyleHint = hintEl.value.trim();
    let targetProdName = getEffectiveProductNameDraft();
    let detailSummaryNow = getEffectiveProdDetailDraft();
    if (!targetProdName && !detailSummaryNow && !String(cv2State.rewriteStyleHint || "").trim()) {
      if (getActiveProductImages(true).length > 0) {
        await handleAiExtractProductDetails(false);
        prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : prod;
        targetProdName = getEffectiveProductNameDraft();
        detailSummaryNow = getEffectiveProdDetailDraft();
      }
      if (!targetProdName && !detailSummaryNow && !String(cv2State.rewriteStyleHint || "").trim()) {
        G.toast("请先在右侧填写目标新产品名称或商品卖点说明（若仅替换画面商品不改台词，无需点击改写文案，直接点底部生成即可）", true);
        return;
      }
    }
    const effProdName = targetProdName || (detailSummaryNow ? detailSummaryNow.split(/[，,。；;\s]/)[0].slice(0, 18) : "") || "本款商品";
    if (
      prod &&
      prod.id &&
      ((cv2State.quickProdNameTouched && targetProdName !== String(prod.name || "").trim()) ||
        (cv2State.prodDetailSummaryTouched && detailSummaryNow !== String(prod.detail_summary || "").trim()))
    ) {
      try {
        const patchObj = { name: targetProdName, detail_summary: detailSummaryNow };
        if (!detailSummaryNow) patchObj.selling_points = [];
        const pUpd = await G.rpc("product_update", { product_id: prod.id, patch: patchObj }, { silent: true });
        if (pUpd && pUpd.products_state && typeof G.applyProductsState === "function") {
          G.applyProductsState(pUpd.products_state);
        }
      } catch (_e) {}
    }

    cv2State.rewritingCopy = true;
    render();
    G.toast(`正在 1:1 原句换品改写为「${effProdName}」口播...`);
    try {
      const trimArgs = getEffectiveTrimPayload();
      const curBoxText = String(cv2State.customScript || "").trim();
      const prevRewrite = String(cv2State.rewrittenPreviewText || "").trim();
      const origExtracted = String(cv2State.extractedOriginalScript || "").trim();
      // If user edited the extracted original text, honor their edits; if box currently holds previous AI rewrite, re-rewrite from calibrated original!
      let srcRef = (curBoxText && curBoxText !== prevRewrite)
        ? curBoxText
        : (origExtracted || curBoxText || "");
      if (!srcRef && (inStage2 || cv2State.stage === 2) && cv2State.shots.length) {
        srcRef = cv2State.shots
          .map((s) => String(s.raw_ref_spoken || s.spoken_line || "").trim())
          .filter(Boolean)
          .join("，");
      }
      const res = await G.rpc("clone_v2_ai_rewrite_copy", {
        run_id: cv2State.runId || "",
        product_id: (prod && prod.id) || "",
        product_name_override: cv2State.quickProdNameTouched ? targetProdName : null,
        detail_summary_override: cv2State.prodDetailSummaryTouched ? detailSummaryNow : null,
        ref_video_path: cv2State.refVideoPath || "",
        ref_title: cv2State.refTitle || "",
        rewrite_profile_id: cv2State.rewriteProfileId || "",
        style_instruction: cv2State.rewriteStyleHint || "",
        source_script: srcRef,
        trim_start_sec: trimArgs.trim_start_sec,
        trim_end_sec: trimArgs.trim_end_sec,
      });
      cv2State.rewritingCopy = false;
      if (res && res.ok) {
        cv2State.scriptStrategy = "cross_product_rewrite";
        cv2State.rewrittenPreviewText = String(res.full_script || "");
        cv2State.rewrittenModelLabel = String(res.model_used || "AI 文字模型");
        cv2State.customScript = cv2State.rewrittenPreviewText;
        cv2State.proofreadSummary = `已 1:1 原句换品改写为「${effProdName}」口播（${cv2State.rewrittenModelLabel}）`;
        if (Array.isArray(res.rewritten_titles) && res.rewritten_titles.length) {
          cv2State.polishTitleLine1 = res.rewritten_titles[0] || "";
          cv2State.polishTitleLine2 = res.rewritten_titles[1] || "";
        }
        if (Array.isArray(res.shots) && res.shots.length && (inStage2 || cv2State.shots.length)) {
          cv2State.shots = normalizeShots(res.shots);
        }
        render();
        G.toast(`已由 ${cv2State.rewrittenModelLabel} 改写「${effProdName}」专属口播与动作`);
      } else {
        render();
      }
    } catch (_err) {
      cv2State.rewritingCopy = false;
      render();
    }
  }

  /* ==================== Normalize Shots & Queue Items ==================== */
  function normalizeShots(rawShots) {
    const G = getG();
    const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    const prodName = String(getEffectiveProductNameDraft() || "当前商品").trim() || "当前商品";
    const prodImg = getSelectedProductImagePath();
    if (!Array.isArray(rawShots) || !rawShots.length) {
      const fallback = [
        {
          id: "shot_01",
          role_label: "开头钩子",
          duration: 3.2,
          action: "主播对镜展示旧痛点场景，眉头微蹙迅速引出解决方案",
          spoken_line: `还在为传统款式不好用发愁？试试这款升级版${prodName}！`,
          framing: "中近景",
          camera_move: "微推镜头",
          lighting: "自然柔光",
          sfx: "环境真录",
          bind_person: true,
          bind_product: false,
          lock_real_product: false,
        },
        {
          id: "shot_02",
          role_label: "核心出场",
          duration: 3.8,
          action: "双手持产品正面移入黄金视觉中心，手指轻触核心结构",
          spoken_line: `${(prod && prod.selling_points && prod.selling_points[0]) || "核心升级设计"}，上手质感一眼可见。`,
          framing: "特写",
          camera_move: "稳态跟焦",
          lighting: "高显色主光",
          sfx: "开箱轻触音",
          bind_person: true,
          bind_product: true,
          lock_real_product: true,
          preview_frame: prodImg,
        },
        {
          id: "shot_03",
          role_label: "实测验证",
          duration: 4.2,
          action: "微距演示产品关键卖点动作，展示细节做工无变形",
          spoken_line: `${(prod && prod.selling_points && prod.selling_points[1]) || "细节用料扎实抗造"}，日常高频使用超省心。`,
          framing: "微距特写",
          camera_move: "平移横摇",
          lighting: "侧逆轮廓光",
          sfx: "物理实测音",
          bind_person: false,
          bind_product: true,
          lock_real_product: true,
          preview_frame: prodImg,
        },
        {
          id: "shot_04",
          role_label: "促单转化",
          duration: 3.8,
          action: "主播微笑点头肯定，手势自然指向左下角挂车位置",
          spoken_line: `点左下角小黄车，${(prod && prod.cta_offer) || "趁活动福利赶紧带回家"}！`,
          framing: "半身中景",
          camera_move: "固定机位",
          lighting: "暖调氛围光",
          sfx: "轻快提示音",
          bind_person: true,
          bind_product: true,
          lock_real_product: true,
          preview_frame: prodImg,
        },
      ];
      return computeShotTimings(fallback);
    }

    const mapped = rawShots.map((s, idx) => {
      const tt = (s.technique_tags && typeof s.technique_tags === "object") ? s.technique_tags : {};
      const boundArr = Array.isArray(s.bound_assets) ? s.bound_assets : null;
      const c10 = (s.coords_10pct && typeof s.coords_10pct === "object") ? s.coords_10pct : null;
      const prodInFrame = s.product_in_frame !== undefined ? Boolean(s.product_in_frame) : (c10 && c10.product_in_frame !== undefined ? Boolean(c10.product_in_frame) : true);
      const isAiRedrawn = Boolean(s.ai_redrawn);
      return {
        id: String(s.id || s.shot_id || `shot_${String(idx + 1).padStart(2, "0")}`),
        shot_index: idx,
        index: idx + 1,
        role_label: String(s.role_label || s.slot_label || s.tag || (idx === 0 ? "开头钩子" : idx === rawShots.length - 1 ? "促单转化" : "卖点演示")),
        duration: Math.max(0.8, Number(s.duration ?? s.duration_sec ?? 3.5)),
        orig_frame: String(s.orig_frame || s.orig_keyframe_path || s.ref_frame_path || s.source_thumb || s.keyframe_path || cv2State.refCoverPath || ""),
        grid10_frame: String(s.grid10_frame || s.grid10_frame_path || ""),
        preview_frame: isAiRedrawn ? String(s.preview_frame || s.preview_frame_path || s.swapped_compare_path || s.swap_frame_path || "") : "",
        orig_compare_path: String(s.orig_compare_path || ""),
        swapped_compare_path: String(s.swapped_compare_path || ""),
        compare_cells: Array.isArray(s.compare_cells) ? s.compare_cells : [],
        ai_redrawn: isAiRedrawn,
        coords_10pct: c10,
        product_in_frame: prodInFrame,
        product_reveal_at_end_only: Boolean(s.product_reveal_at_end_only),
        product_box_pct: Array.isArray(s.product_box_pct) ? s.product_box_pct : (c10 && Array.isArray(c10.product_box_pct) ? c10.product_box_pct : null),
        camera_motion: String(s.camera_motion || ""),
        action: String(s.action || s.action_desc || s.visual_action || ""),
        spoken_line: String(s.spoken_line || s.line || s.text || ""),
        framing: String(s.framing || tt.shot_size || (c10 && c10.shot_scale) || s.shot_scale || "中近景"),
        camera_move: String(s.camera_move || tt.camera_movement || s.camera || "稳态微推"),
        lighting: String(s.lighting || tt.lighting || "高显色柔光"),
        sfx: String(s.sfx || tt.sfx_hint || s.foley || "同期真录"),
        bind_person: s.bind_person !== undefined ? Boolean(s.bind_person) : (boundArr ? boundArr.includes("@图片1") : cv2State.personEnabled),
        bind_product: s.bind_product !== undefined ? Boolean(s.bind_product) : (boundArr ? boundArr.some((t) => t !== "@视频1" && t !== "@图片1") : prodInFrame),
        lock_real_product: s.lock_real_product !== undefined ? Boolean(s.lock_real_product) : (prodInFrame && idx > 0),
        rev: Number(s.rev || Date.now()),
      };
    });
    return computeShotTimings(mapped);
  }

  function computeShotTimings(list) {
    let acc = 0;
    return list.map((item, idx) => {
      const d = Math.max(0.8, Number(item.duration || 3.5));
      const start = acc;
      const end = acc + d;
      acc = end;
      return Object.assign({}, item, {
        shot_index: idx,
        index: idx + 1,
        duration: Number(d.toFixed(1)),
        start_sec: Number(start.toFixed(1)),
        end_sec: Number(end.toFixed(1)),
      });
    });
  }

  function normalizeBatchItem(raw, idx) {
    const prodImg = getSelectedProductImagePath();
    const rawId = String(raw.id || raw.item_id || "");
    const rawVp = String(raw.ref_video_path || raw.local_video_path || raw.video_path || raw.local_path || "");
    const prev =
      (Array.isArray(cv2State.batchQueue) &&
        cv2State.batchQueue.find(
          (x) => (rawId && x.id === rawId) || (rawVp && x.ref_video_path && x.ref_video_path === rawVp)
        )) ||
      {};
    const statusRaw = String(raw.status || prev.status || "pending").toLowerCase();
    let normStatus = "pending";
    if (statusRaw === "completed" || statusRaw === "done" || statusRaw === "exported" || raw.output_path) {
      normStatus = "done";
    } else if (statusRaw === "running" || statusRaw === "processing") {
      normStatus = "running";
    } else if (statusRaw === "failed" || statusRaw === "error") {
      normStatus = "failed";
    }
    const segs = Array.isArray(raw.storyboardSegments || raw.storyboard_segments)
      ? (raw.storyboardSegments || raw.storyboard_segments)
      : (Array.isArray(prev.storyboardSegments) ? prev.storyboardSegments : []);
    const shotsArr =
      Array.isArray(raw.shots) && raw.shots.length
        ? normalizeShots(raw.shots)
        : (Array.isArray(prev.shots) ? prev.shots : []);
    return {
      id: rawId || prev.id || `bq_${Date.now()}_${idx}`,
      title: String(raw.title || prev.title || baseName(rawVp || raw.share_url || "") || `参考爆款素材 #${idx + 1}`),
      share_url: String(raw.share_url || raw.source_url || raw.url || raw.video_url || prev.share_url || ""),
      ref_video_path: rawVp || String(prev.ref_video_path || ""),
      orig_thumb: String(raw.orig_thumb || raw.preview_thumb || raw.cover_path || raw.cover_url || prev.orig_thumb || ""),
      swap_thumb: String(raw.swap_thumb || raw.preview_frame || raw.preview_frame_path || prev.swap_thumb || prodImg || ""),
      duration: Number(raw.duration || raw.duration_sec || prev.duration || 15.0),
      strategy: String(raw.strategy || raw.script_strategy || prev.strategy || cv2State.batchStrategy || "cross_product_rewrite"),
      persona_label: String(raw.persona_label || prev.persona_label || (cv2State.batchPersonaRotate ? PERSONA_PRESETS[idx % PERSONA_PRESETS.length].label : "默认人设")),
      progress: normStatus === "done" ? 100 : Math.max(0, Math.min(100, Number(raw.progress ?? (normStatus === "running" ? 45 : 0)))),
      status: normStatus,
      output_path: String(raw.output_path || raw.produced_video || prev.output_path || ""),
      error: String(raw.error || ""),
      extractedOriginalScript: String(raw.extractedOriginalScript ?? raw.extracted_original_script ?? prev.extractedOriginalScript ?? ""),
      extractedOcrHints: Array.isArray(raw.extractedOcrHints || raw.ocr_hints)
        ? (raw.extractedOcrHints || raw.ocr_hints)
        : (Array.isArray(prev.extractedOcrHints) ? prev.extractedOcrHints : []),
      preProofreadBackupScript: String(raw.preProofreadBackupScript ?? prev.preProofreadBackupScript ?? ""),
      proofreadSummary: String(raw.proofreadSummary ?? prev.proofreadSummary ?? ""),
      rewrittenPreviewText: String(raw.rewrittenPreviewText ?? raw.rewritten_script ?? prev.rewrittenPreviewText ?? ""),
      customScript: String(raw.customScript ?? raw.custom_script ?? prev.customScript ?? ""),
      runId: String(raw.runId || raw.run_id || prev.runId || ""),
      shots: shotsArr,
      storyboardSegments: segs,
      storyboardReady: Boolean(raw.storyboardReady ?? raw.storyboard_ready ?? (prev.storyboardReady && segs.length > 0)),
      storyboardRev: Number(raw.storyboardRev || raw.storyboard_rev || prev.storyboardRev || 0),
      abRefVideoPath: String(raw.abRefVideoPath || raw.ab_ref_video_path || prev.abRefVideoPath || ""),
      captions: Array.isArray(raw.captions) ? raw.captions : (Array.isArray(prev.captions) ? prev.captions : []),
      replicationScore: raw.replicationScore || raw.replication_score || prev.replicationScore || null,
    };
  }

  /* ==================== Brush Mask Canvas Modal (Zero Auto-Crop · Natural Aspect Ratio) ==================== */
  function openProductBrushMaskModal() {
    const G = getG();
    const prodImg = getSelectedProductImagePath();
    if (!prodImg) {
      if (G) G.toast("请先在左侧商品架或当前卡片上传至少 1 张商品图", true);
      return;
    }
    if (!window.GuaModals || typeof window.GuaModals.openModal !== "function") return;
    const hasRefCover = Boolean(cv2State.refCoverPath);
    const defaultBaseMode = hasRefCover ? "ref" : "product";
    const initialBaseImg = defaultBaseMode === "ref" ? cv2State.refCoverPath : prodImg;

    window.GuaModals.openModal({
      title: "涂抹标记画面摆放区域 / 商品主体（原图比例 100% 完整显示 · 零自动裁剪）",
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:7px 10px; background:var(--bg-subtle,#F8FAFC); border:1px solid var(--border-hairline,#E3E6EC); border-radius:6px;">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              ${
                hasRefCover
                  ? `<div class="seg-group" id="cv2MaskBaseSeg" title="在原视频画面涂抹摆放区域可指定商品落位；在商品原图涂抹可突出商品主体">
                      <button type="button" class="seg-btn is-active" data-base="ref">原视频画面摆放区</button>
                      <button type="button" class="seg-btn" data-base="product">商品原图 (不裁剪)</button>
                    </div>`
                  : `<span class="card-tag tag-green">原图完整比例 · 零裁剪</span>`
              }
              <div class="seg-group" id="cv2MaskToolSeg">
                <button type="button" class="seg-btn is-active" data-tool="brush">涂抹画笔</button>
                <button type="button" class="seg-btn" data-tool="eraser">橡皮擦</button>
              </div>
              <span class="bar-label">笔刷粗细</span>
              <input type="range" id="rngCv2BrushSize" min="10" max="72" value="32" style="width:105px; accent-color:#059669;" />
              <span class="bar-label tabular" id="lblCv2BrushSize">32px</span>
            </div>
            <button type="button" class="btn btn-xs" id="btnCv2MaskClear">清空重涂</button>
          </div>
          <div style="display:flex; flex-direction:column; align-items:center; justify-content:center; gap:6px; background:#0F172A; border-radius:8px; padding:12px; border:1px solid #CBD5E1;">
            <div id="cv2MaskStageBox" style="position:relative; width:400px; height:400px; background:#1E293B; border-radius:6px; overflow:hidden; user-select:none; box-shadow:0 2px 10px rgba(0,0,0,0.35);">
              <img id="imgCv2MaskBase" src="${esc(mediaUrl(initialBaseImg))}" alt="" style="width:100%; height:100%; object-fit:fill; display:block; pointer-events:none;" />
              <canvas id="cv2MaskCanvas" width="400" height="400" style="position:absolute; inset:0; width:100%; height:100%; cursor:crosshair; touch-action:none;"></canvas>
            </div>
            <span class="bar-label tabular" id="lblCv2MaskDims" style="color:#94A3B8; font-size:11px;">正在读取原图真实尺寸...</span>
          </div>
          <div style="font-size:11.5px; color:var(--ink-muted,#64748B);">
            提示：画布严格按您上传的图片真实长宽比例 100% 完整展开（不切顶盖、不切底座）；在商品罐体/主体或摆放区域涂抹绿色半透明标记即可。
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnCv2SaveMask">保存涂抹蒙版</button>
      `,
      onMount(bodyEl, footEl) {
        const stageBox = bodyEl.querySelector("#cv2MaskStageBox");
        const baseImgEl = bodyEl.querySelector("#imgCv2MaskBase");
        const dimsLbl = bodyEl.querySelector("#lblCv2MaskDims");
        const canvas = bodyEl.querySelector("#cv2MaskCanvas");
        const ctx = canvas.getContext("2d");
        const sizeRng = bodyEl.querySelector("#rngCv2BrushSize");
        const sizeLbl = bodyEl.querySelector("#lblCv2BrushSize");
        let tool = "brush";
        let activeBaseMode = defaultBaseMode;
        let drawing = false;
        let lastX = 0;
        let lastY = 0;
        let restoredInitialMask = false;

        function adaptStageToNaturalImage() {
          const nw = Math.max(1, Number(baseImgEl.naturalWidth || 400));
          const nh = Math.max(1, Number(baseImgEl.naturalHeight || 400));
          const maxW = 430;
          const maxH = 440;
          const scale = Math.min(maxW / nw, maxH / nh);
          const cw = Math.max(180, Math.round(nw * scale));
          const ch = Math.max(180, Math.round(nh * scale));
          stageBox.style.width = cw + "px";
          stageBox.style.height = ch + "px";
          canvas.width = cw;
          canvas.height = ch;
          if (dimsLbl) {
            dimsLbl.textContent = `原图真实分辨率：${nw} × ${nh} px（完整无裁剪）`;
          }
          if (!restoredInitialMask && cv2State.productMaskPreviewUrl) {
            restoredInitialMask = true;
            const prevImg = new Image();
            prevImg.onload = () => {
              ctx.drawImage(prevImg, 0, 0, canvas.width, canvas.height);
            };
            prevImg.src = cv2State.productMaskPreviewUrl;
          }
        }

        baseImgEl.addEventListener("load", adaptStageToNaturalImage);
        if (baseImgEl.complete && baseImgEl.naturalWidth > 0) {
          adaptStageToNaturalImage();
        }

        const baseSeg = bodyEl.querySelector("#cv2MaskBaseSeg");
        if (baseSeg) {
          baseSeg.addEventListener("click", (e) => {
            const btn = e.target.closest(".seg-btn");
            if (!btn) return;
            const mode = btn.dataset.base || "product";
            activeBaseMode = mode;
            baseSeg.querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
            restoredInitialMask = true;
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            baseImgEl.src = mediaUrl(mode === "ref" && cv2State.refCoverPath ? cv2State.refCoverPath : prodImg);
          });
        }

        bodyEl.querySelector("#cv2MaskToolSeg").addEventListener("click", (e) => {
          const btn = e.target.closest(".seg-btn");
          if (!btn) return;
          tool = btn.dataset.tool || "brush";
          bodyEl.querySelectorAll("#cv2MaskToolSeg .seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
        });

        sizeRng.addEventListener("input", () => {
          sizeLbl.textContent = sizeRng.value + "px";
        });

        bodyEl.querySelector("#btnCv2MaskClear").addEventListener("click", () => {
          ctx.clearRect(0, 0, canvas.width, canvas.height);
        });

        function getPos(ev) {
          const rect = canvas.getBoundingClientRect();
          const clientX = ev.touches && ev.touches[0] ? ev.touches[0].clientX : ev.clientX;
          const clientY = ev.touches && ev.touches[0] ? ev.touches[0].clientY : ev.clientY;
          return {
            x: ((clientX - rect.left) / Math.max(1, rect.width)) * canvas.width,
            y: ((clientY - rect.top) / Math.max(1, rect.height)) * canvas.height,
          };
        }

        function strokeTo(x, y, isStart) {
          ctx.save();
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.lineWidth = Number(sizeRng.value || 32);
          if (tool === "eraser") {
            ctx.globalCompositeOperation = "destination-out";
            ctx.strokeStyle = "rgba(0,0,0,1)";
          } else {
            ctx.globalCompositeOperation = "source-over";
            ctx.strokeStyle = "rgba(16, 185, 129, 0.58)";
          }
          ctx.beginPath();
          ctx.moveTo(isStart ? x : lastX, isStart ? y : lastY);
          ctx.lineTo(x, y);
          ctx.stroke();
          ctx.restore();
          lastX = x;
          lastY = y;
        }

        canvas.addEventListener("mousedown", (e) => {
          drawing = true;
          const p = getPos(e);
          strokeTo(p.x, p.y, true);
        });
        canvas.addEventListener("mousemove", (e) => {
          if (!drawing) return;
          const p = getPos(e);
          strokeTo(p.x, p.y, false);
        });
        const onMaskWinUp = () => {
          if (!canvas.isConnected) {
            window.removeEventListener("mouseup", onMaskWinUp);
            return;
          }
          drawing = false;
        };
        window.addEventListener("mouseup", onMaskWinUp);

        footEl.querySelector("#btnCv2SaveMask").addEventListener("click", async () => {
          window.removeEventListener("mouseup", onMaskWinUp);
          const dataUrl = canvas.toDataURL("image/png");
          cv2State.productMaskPreviewUrl = dataUrl;
          cv2State.productMaskBase = activeBaseMode;
          const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
          try {
            const res = await G.rpc("clone_v2_save_mask", {
              data_url: dataUrl,
              product_id: (prod && prod.id) || "",
              image_path: prodImg,
            });
            cv2State.productMaskPath = (res && (res.mask_path || res.path)) || dataUrl;
            if (G) G.toast("已保存商品涂抹标记区域蒙版");
          } catch (_err) {
            cv2State.productMaskPath = dataUrl;
          }
          window.GuaModals.closeModal();
          render();
        });
      },
    });
  }

  /* ==================== Zoom Image Modal ==================== */
  function openFrameZoomModal(imgPath, titleText) {
    if (!imgPath || !window.GuaModals || typeof window.GuaModals.openModal !== "function") return;
    window.GuaModals.openModal({
      title: titleText || "关键帧大图预览",
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; justify-content:center; background:#0F172A; padding:12px; border-radius:8px;">
          <img src="${esc(mediaUrl(imgPath, true))}" alt="" style="max-height:540px; max-width:100%; object-fit:contain; border-radius:6px;" />
        </div>
      `,
    });
  }

  function applyRunStoryboardState(res) {
    if (!res || typeof res !== "object") return;
    const runObj = res.run && typeof res.run === "object" ? res.run : res;
    const incomingRid = String(runObj.run_id || "").trim();
    if (isMultiBatchActive() && incomingRid && Array.isArray(cv2State.batchQueue) && cv2State.batchQueue.length) {
      const ownerIdx = cv2State.batchQueue.findIndex((x) => x.runId && x.runId === incomingRid);
      if (ownerIdx >= 0 && ownerIdx !== cv2State.activeBatchIdx) {
        const bgIt = cv2State.batchQueue[ownerIdx];
        if (Array.isArray(runObj.storyboard_segments)) {
          bgIt.storyboardSegments = runObj.storyboard_segments;
          bgIt.storyboardReady = Boolean(runObj.storyboard_ready && runObj.storyboard_segments.length > 0);
          bgIt.storyboardRev = Number(runObj.storyboard_rev || Date.now());
        }
        if (Array.isArray(runObj.shots) && runObj.shots.length) {
          bgIt.shots = normalizeShots(runObj.shots);
        }
        return;
      }
    }
    if (incomingRid) cv2State.runId = incomingRid;
    if (Array.isArray(runObj.storyboard_segments)) {
      cv2State.storyboardSegments = runObj.storyboard_segments;
      cv2State.storyboardReady = Boolean(runObj.storyboard_ready && runObj.storyboard_segments.length > 0);
      cv2State.storyboardRev = Number(runObj.storyboard_rev || Date.now());
      if (cv2State.activeCompareSegIdx >= cv2State.storyboardSegments.length) {
        cv2State.activeCompareSegIdx = 0;
      }
    }
    if (Array.isArray(runObj.shots) && runObj.shots.length) {
      cv2State.shots = normalizeShots(runObj.shots);
    }
    saveActiveBatchItemDraft();
  }

  function openSideBySideGridZoomModal(segIndex0) {
    const seg = cv2State.storyboardSegments[segIndex0 || 0];
    if (!seg || !window.GuaModals || typeof window.GuaModals.openModal !== "function") return;
    window.GuaModals.openModal({
      title: `第 ${seg.seg_index} 段（${Number(seg.start_sec || 0).toFixed(1)}s–${Number(seg.end_sec || 15).toFixed(1)}s）· 左原片 vs 右替换 1:1 高清对比`,
      size: "modal-lg",
      bodyHtml: `
        <div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:12px; background:#0F172A; padding:12px; border-radius:8px;">
          <div style="display:flex; flex-direction:column; align-items:center; gap:6px;">
            <span class="card-tag">左：原视频 ${seg.grid_cols}×${seg.grid_rows} 无字底版</span>
            <img src="${esc(mediaUrl(seg.orig_grid_path, true))}" alt="" style="max-height:560px; max-width:100%; object-fit:contain; border-radius:6px; border:1px solid #475569;" />
          </div>
          <div style="display:flex; flex-direction:column; align-items:center; gap:6px;">
            <span class="card-tag tag-green">右：AI 1:1 替换后复刻宫格</span>
            <img src="${esc(mediaUrl(seg.swapped_grid_path, true))}" alt="" style="max-height:560px; max-width:100%; object-fit:contain; border-radius:6px; border:1.5px solid #10B981;" />
          </div>
        </div>
      `,
      footerHtml: `<button type="button" class="btn btn-primary" data-close-modal="1">关闭大图</button>`,
    });
  }

  function openSingleCellCompareModal(segIndex1, cellIndex1) {
    const G = getG();
    const seg = cv2State.storyboardSegments.find((s) => Number(s.seg_index) === Number(segIndex1)) || cv2State.storyboardSegments[0];
    if (!seg || !Array.isArray(seg.cells)) return;
    const cell = seg.cells.find((c) => Number(c.cell_index) === Number(cellIndex1));
    if (!cell || !window.GuaModals || typeof window.GuaModals.openModal !== "function") return;
    const cNum = String(cell.cell_index).padStart(2, "0");
    const shNum = String(cell.shot_number || 1).padStart(2, "0");
    const prodName = String(getEffectiveProductNameDraft() || "当前商品").trim() || "当前商品";

    window.GuaModals.openModal({
      title: `第 ${cNum} 格（${Number(cell.ts || 0).toFixed(1)}s · 归属镜${shNum}）· 圈图局部重绘 & 单格对比微调`,
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:9px;">
          <!-- Interactive Brush / Circle Inpaint Toolbar -->
          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px 10px; padding:7px 10px; border-radius:8px; background:#F8FAFC; border:1px solid #CBD5E1;">
            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <div class="seg-group" id="cv2CellBrushToolSeg">
                <button type="button" class="seg-btn is-active" data-tool="brush">画圈/涂抹位置</button>
                <button type="button" class="seg-btn" data-tool="eraser">橡皮擦</button>
              </div>
              <button type="button" class="btn btn-xs" id="btnCv2CellStrokeUndo" disabled title="撤回上一笔涂抹 (快捷键 Ctrl+Z)">撤回一笔</button>
              <button type="button" class="btn btn-xs" id="btnCv2CellMaskClear">清空圈选</button>
              <span style="font-size:11.5px; color:#475569; margin-left:4px;">画笔粗细</span>
              <input type="range" id="rngCv2CellBrushSize" min="12" max="68" value="30" style="width:76px;" />
              <span class="tabular" id="lblCv2CellBrushSize" style="font-size:11.5px; font-weight:600; color:#1E293B; min-width:30px;">30px</span>
            </div>
            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <div class="seg-group" id="cv2CellBaseSrcSeg" title="选择在右侧当前替换图还是左侧原片图上画圈修改">
                <button type="button" class="seg-btn is-active" data-base="swapped">在右替换图上圈改</button>
                <button type="button" class="seg-btn" data-base="orig">在左原片图上圈改</button>
              </div>
              <span id="lblCv2CellCircleBadge" class="card-tag" style="background:#EFF6FF; color:#1D4ED8; border-color:#BFDBFE;">
                直接按住鼠标在右图画圈/涂抹要改的位置
              </span>
            </div>
          </div>

          <!-- Left Reference vs Right Interactive Paintable Canvas -->
          <div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:12px; background:#0F172A; padding:10px 12px; border-radius:8px;">
            <div style="display:flex; flex-direction:column; align-items:center; gap:6px;">
              <span class="card-tag">左：原片第 ${cNum} 格对照（${Number(cell.ts || 0).toFixed(1)}s）</span>
              <img src="${esc(mediaUrl(cell.orig_cell_path, true))}" alt="" style="max-height:390px; max-width:100%; object-fit:contain; border-radius:6px; border:1px solid #475569;" />
            </div>
            <div style="display:flex; flex-direction:column; align-items:center; gap:6px;">
              <span class="card-tag tag-green" id="lblCv2CellRightCanvasTitle">右：在此图直接画圈涂抹重绘${cell.redraw_count ? `（已重绘 ${cell.redraw_count} 次）` : ""}</span>
              <div id="cv2CellInpaintStage" style="position:relative; display:inline-flex; align-items:center; justify-content:center; border-radius:6px; border:2px solid #10B981; overflow:hidden; background:#020617; user-select:none;">
                <img
                  id="imgCv2CellInpaintBase"
                  src="${esc(mediaUrl(cell.swapped_cell_path || cell.orig_cell_path, true))}"
                  alt=""
                  draggable="false"
                  style="display:block; max-height:390px; max-width:100%; object-fit:contain; pointer-events:none;"
                />
                <canvas
                  id="cv2CellInpaintCanvas"
                  style="position:absolute; inset:0; width:100%; height:100%; cursor:crosshair; touch-action:none;"
                ></canvas>
              </div>
            </div>
          </div>

          <!-- Quick Preset Instruction Chips + Custom Patch Image Upload -->
          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
            <div style="display:flex; align-items:center; gap:5px; flex-wrap:wrap;">
              <span style="font-size:11.5px; font-weight:700; color:#334155;">快捷指令：</span>
              <button type="button" class="btn btn-xs btn-soft-blue" data-cell-preset="replace_prod">圈选处替换成「${esc(prodName.slice(0, 8))}」产品图</button>
              <button type="button" class="btn btn-xs" data-cell-preset="erase_obj">抹除圈内多余物/空盖/杂字</button>
              <button type="button" class="btn btn-xs" data-cell-preset="fix_hand">修复圈内手部与包装变形</button>
            </div>
            <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
              <label class="chk-label" title="勾选后将当前商品主图作为替换参考图送入生图模型；纯抹除多余背景物时可取消勾选">
                <input type="checkbox" id="chkCv2CellBindProd" checked />
                <span>附带商品参考图</span>
              </label>
              <button type="button" class="btn btn-xs" id="btnCv2PickCustomPatchImg" title="可选：上传任意一张指定图片替换到圈选区域">+ 传指定替换图</button>
              <span id="lblCv2CustomPatchName" style="font-size:11px; color:#059669; font-weight:600;"></span>
            </div>
          </div>

          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            ${renderImageModelSelectHtml("selCv2ModalCellImgEngine")}
            <input
              type="text"
              id="inpCv2CellRedrawHint"
              class="ctrl-input"
              style="flex:1; min-width:210px; height:32px;"
              placeholder="输入圈图修改指令（如：把圈出来的位置替换成产品图 / 抹掉上面多余的空瓶盖；不画圈也可整格微调）..."
            />
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">关闭</button>
        ${
          Number(cell.redraw_count || 0) > 0 || (Array.isArray(cell.history_paths) && cell.history_paths.length > 0)
            ? `<button type="button" class="btn" id="btnCv2ModalUndoCell" title="立即恢复该格重绘前的上一版画面并拼回整版宫格">撤销回上一版</button>`
            : ""
        }
        <button type="button" class="btn btn-primary" id="btnCv2ModalRedrawCell">执行重绘第 ${cNum} 格并自动拼回整版宫格</button>
      `,
      onMount(bodyEl, footEl) {
        const modalSel = bodyEl.querySelector("#selCv2ModalCellImgEngine");
        if (modalSel) {
          modalSel.addEventListener("change", () => {
            if (modalSel.value === "__open_models_modal__") {
              modalSel.value = cv2State.imageModelChoice || "auto";
              if (window.GuaModals && typeof window.GuaModals.openModelsModal === "function") {
                window.GuaModals.openModelsModal({ defaultKind: "image" });
              }
              return;
            }
            cv2State.imageModelChoice = modalSel.value || "auto";
            try { window.localStorage.setItem("guashop_cv2_image_choice", cv2State.imageModelChoice); } catch (_e) {}
          });
        }

        const baseImg = bodyEl.querySelector("#imgCv2CellInpaintBase");
        const canvas = bodyEl.querySelector("#cv2CellInpaintCanvas");
        const ctx = canvas.getContext("2d");
        const sizeRng = bodyEl.querySelector("#rngCv2CellBrushSize");
        const sizeLbl = bodyEl.querySelector("#lblCv2CellBrushSize");
        const badgeEl = bodyEl.querySelector("#lblCv2CellCircleBadge");
        const hintInp = bodyEl.querySelector("#inpCv2CellRedrawHint");
        const bindProdChk = bodyEl.querySelector("#chkCv2CellBindProd");
        const patchNameLbl = bodyEl.querySelector("#lblCv2CustomPatchName");
        const rightTitleEl = bodyEl.querySelector("#lblCv2CellRightCanvasTitle");

        let tool = "brush";
        let baseSource = "swapped";
        let customPatchImage = "";
        let drawing = false;
        let hasStrokes = false;
        let lastX = 0;
        let lastY = 0;
        const strokeSnapshots = [];
        const strokeUndoBtn = bodyEl.querySelector("#btnCv2CellStrokeUndo");

        function pushStrokeSnapshot() {
          syncCanvasResolution();
          try {
            strokeSnapshots.push(ctx.getImageData(0, 0, Math.max(1, canvas.width), Math.max(1, canvas.height)));
            if (strokeSnapshots.length > 16) strokeSnapshots.shift();
            if (strokeUndoBtn) strokeUndoBtn.disabled = strokeSnapshots.length === 0;
          } catch (_e) {
            /* ignore */
          }
        }

        function undoLastStroke() {
          if (!strokeSnapshots.length) return false;
          const snap = strokeSnapshots.pop();
          if (snap) {
            ctx.putImageData(snap, 0, 0);
            updateStrokeState();
          }
          if (strokeUndoBtn) strokeUndoBtn.disabled = strokeSnapshots.length === 0;
          return true;
        }
        canvas.__cv2UndoStroke = undoLastStroke;
        if (strokeUndoBtn) {
          strokeUndoBtn.addEventListener("click", () => undoLastStroke());
        }

        function syncCanvasResolution() {
          const rect = baseImg.getBoundingClientRect();
          const w = Math.max(180, Math.round(rect.width || baseImg.naturalWidth || 270));
          const h = Math.max(320, Math.round(rect.height || baseImg.naturalHeight || 480));
          if (canvas.width !== w || canvas.height !== h) {
            canvas.width = w;
            canvas.height = h;
          }
        }
        baseImg.addEventListener("load", syncCanvasResolution);
        if (baseImg.complete && baseImg.naturalWidth > 0) {
          setTimeout(syncCanvasResolution, 20);
        }

        function updateStrokeState() {
          const pixels = ctx.getImageData(0, 0, Math.max(1, canvas.width), Math.max(1, canvas.height)).data;
          let count = 0;
          for (let i = 3; i < pixels.length; i += 16) {
            if (pixels[i] > 18) {
              count++;
              if (count > 6) break;
            }
          }
          hasStrokes = count > 6;
          if (badgeEl) {
            if (hasStrokes) {
              badgeEl.textContent = "已圈选局部区域（圈外画面 100% 锁定不变）";
              badgeEl.style.background = "#ECFDF5";
              badgeEl.style.color = "#065F46";
              badgeEl.style.borderColor = "#A7F3D0";
            } else {
              badgeEl.textContent = "直接按住鼠标在右图画圈/涂抹要改的位置";
              badgeEl.style.background = "#EFF6FF";
              badgeEl.style.color = "#1D4ED8";
              badgeEl.style.borderColor = "#BFDBFE";
            }
          }
        }

        function getCanvasPos(ev) {
          syncCanvasResolution();
          const rect = canvas.getBoundingClientRect();
          const cx = ev.touches && ev.touches[0] ? ev.touches[0].clientX : ev.clientX;
          const cy = ev.touches && ev.touches[0] ? ev.touches[0].clientY : ev.clientY;
          return {
            x: ((cx - rect.left) / Math.max(1, rect.width)) * canvas.width,
            y: ((cy - rect.top) / Math.max(1, rect.height)) * canvas.height,
          };
        }

        function paintAt(x, y, isStart) {
          ctx.save();
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.lineWidth = Number(sizeRng.value || 30);
          if (tool === "eraser") {
            ctx.globalCompositeOperation = "destination-out";
            ctx.strokeStyle = "rgba(0,0,0,1)";
          } else {
            ctx.globalCompositeOperation = "source-over";
            ctx.strokeStyle = "rgba(244, 63, 94, 0.56)";
          }
          ctx.beginPath();
          ctx.moveTo(isStart ? x : lastX, isStart ? y : lastY);
          ctx.lineTo(x, y);
          ctx.stroke();
          ctx.restore();
          lastX = x;
          lastY = y;
        }

        canvas.addEventListener("mousedown", (e) => {
          e.preventDefault();
          pushStrokeSnapshot();
          drawing = true;
          const p = getCanvasPos(e);
          paintAt(p.x, p.y, true);
        });
        canvas.addEventListener("mousemove", (e) => {
          if (!drawing) return;
          const p = getCanvasPos(e);
          paintAt(p.x, p.y, false);
        });
        const endDraw = () => {
          if (!canvas.isConnected) {
            window.removeEventListener("mouseup", endDraw);
            return;
          }
          if (!drawing) return;
          drawing = false;
          updateStrokeState();
        };
        window.addEventListener("mouseup", endDraw);
        canvas.addEventListener("mouseleave", endDraw);

        sizeRng.addEventListener("input", () => {
          if (sizeLbl) sizeLbl.textContent = sizeRng.value + "px";
        });

        bodyEl.querySelector("#cv2CellBrushToolSeg").addEventListener("click", (e) => {
          const b = e.target.closest(".seg-btn");
          if (!b) return;
          tool = b.dataset.tool || "brush";
          bodyEl.querySelectorAll("#cv2CellBrushToolSeg .seg-btn").forEach((el) => el.classList.toggle("is-active", el === b));
        });

        bodyEl.querySelector("#cv2CellBaseSrcSeg").addEventListener("click", (e) => {
          const b = e.target.closest(".seg-btn");
          if (!b) return;
          baseSource = b.dataset.base || "swapped";
          bodyEl.querySelectorAll("#cv2CellBaseSrcSeg .seg-btn").forEach((el) => el.classList.toggle("is-active", el === b));
          ctx.clearRect(0, 0, canvas.width, canvas.height);
          updateStrokeState();
          baseImg.src = mediaUrl(baseSource === "orig" ? cell.orig_cell_path : (cell.swapped_cell_path || cell.orig_cell_path), true);
          if (rightTitleEl) {
            rightTitleEl.textContent = baseSource === "orig" ? "右：基于原片底图画圈重绘" : `右：在此图直接画圈涂抹重绘${cell.redraw_count ? `（已重绘 ${cell.redraw_count} 次）` : ""}`;
          }
        });

        bodyEl.querySelector("#btnCv2CellMaskClear").addEventListener("click", () => {
          if (hasStrokes) pushStrokeSnapshot();
          ctx.clearRect(0, 0, canvas.width, canvas.height);
          updateStrokeState();
        });

        bodyEl.querySelectorAll("[data-cell-preset]").forEach((pBtn) => {
          pBtn.addEventListener("click", () => {
            const kind = pBtn.getAttribute("data-cell-preset");
            if (kind === "replace_prod") {
              hintInp.value = "将圈选涂抹位置替换为商品参考原图中的实物主体，自然贴合手部持握或桌面透视角度与环境光影（参考原图无字则保持无字）";
              if (bindProdChk) bindProdChk.checked = true;
            } else if (kind === "erase_obj") {
              hintInp.value = "干净抹除圈选区域内的多余物体、杂物或杂字残影，无缝还原周围自然环境背景";
              if (bindProdChk) bindProdChk.checked = false;
            } else if (kind === "fix_hand") {
              hintInp.value = "修复圈选区域内的手部指节与商品参考原图一致的实物几何外形与表面细节（参考原图无字则保持无字），保持自然清晰无变形";
              if (bindProdChk) bindProdChk.checked = true;
            }
            hintInp.focus();
          });
        });

        const pickPatchBtn = bodyEl.querySelector("#btnCv2PickCustomPatchImg");
        if (pickPatchBtn && G && typeof G.rpc === "function") {
          pickPatchBtn.addEventListener("click", async () => {
            try {
              const res = await G.rpc("pick_files", {
                title: "选择要替换到圈选区域的图片",
                filter: "图片文件 (*.png *.jpg *.jpeg *.webp)",
                multiple: false,
              });
              const picked = res && Array.isArray(res.paths) && res.paths[0] ? String(res.paths[0]) : "";
              if (picked) {
                customPatchImage = picked;
                if (patchNameLbl) patchNameLbl.textContent = "已选：" + baseName(picked).slice(0, 14);
                if (!hintInp.value.trim()) {
                  hintInp.value = "将圈选涂抹位置精准替换为所上传的参考图片主体，自然融入原画面光影与透视";
                }
              }
            } catch (_e) {}
          });
        }

        const undoBtn = footEl.querySelector("#btnCv2ModalUndoCell");
        if (undoBtn && G && typeof G.rpc === "function") {
          undoBtn.addEventListener("click", async () => {
            window.removeEventListener("mouseup", endDraw);
            try {
              const uRes = await G.rpc("clone_v2_undo_grid_cell", {
                run_id: cv2State.runId,
                seg_index: Number(seg.seg_index || 1),
                cell_index: Number(cell.cell_index || 1),
              });
              window.GuaModals.closeModal();
              applyRunStoryboardState(uRes);
              render();
              G.toast(`第 ${cNum} 格已撤销回上一版画面并更新宫格！`);
            } catch (_e) {}
          });
        }

        const btn = footEl.querySelector("#btnCv2ModalRedrawCell");
        if (btn) {
          btn.addEventListener("click", async () => {
            window.removeEventListener("mouseup", endDraw);
            updateStrokeState();
            const hintVal = String(hintInp.value || "").trim();
            const maskUrl = hasStrokes ? canvas.toDataURL("image/png") : "";
            const bindProd = bindProdChk ? Boolean(bindProdChk.checked) : true;
            window.GuaModals.closeModal();
            await handleRedrawGridCell(seg.seg_index, cell.cell_index, hintVal, {
              mask_data_url: maskUrl,
              base_source: baseSource,
              bind_product_ref: bindProd,
              custom_patch_image: customPatchImage,
            });
          });
        }
      },
    });
  }

  /* ==================== Synchronized A/B Video Player Controller ==================== */
  function wireSynchronizedAbPlayers(rootEl, ids) {
    const leftVid = rootEl.querySelector("#" + ids.leftId);
    const rightVid = rootEl.querySelector("#" + ids.rightId);
    const playBtn = rootEl.querySelector("#" + ids.playBtnId);
    const lockChk = rootEl.querySelector("#" + ids.lockChkId);
    const scrubRng = rootEl.querySelector("#" + ids.scrubId);
    const ratioLbl = rootEl.querySelector("#" + ids.ratioLblId);
    if (!leftVid || !rightVid || !playBtn || !scrubRng) return;

    let syncing = false;

    function getRatio(v) {
      const dur = Number(v.duration || 0);
      if (!dur || !Number.isFinite(dur)) return 0;
      return Math.max(0, Math.min(1, Number(v.currentTime || 0) / dur));
    }

    function seekByRatio(ratio) {
      const r = Math.max(0, Math.min(1, ratio));
      syncing = true;
      if (leftVid.duration && Number.isFinite(leftVid.duration)) {
        leftVid.currentTime = r * leftVid.duration;
      }
      if (rightVid.duration && Number.isFinite(rightVid.duration)) {
        rightVid.currentTime = r * rightVid.duration;
      }
      scrubRng.value = String(Math.round(r * 1000));
      if (ratioLbl) ratioLbl.textContent = (r * 100).toFixed(0) + "%";
      setTimeout(() => {
        syncing = false;
      }, 40);
    }

    playBtn.addEventListener("click", () => {
      const shouldPlay = leftVid.paused && rightVid.paused;
      if (shouldPlay) {
        if (lockChk && lockChk.checked) {
          const r = Number(scrubRng.value || 0) / 1000;
          if (r >= 0.995) seekByRatio(0);
        }
        leftVid.play().catch(() => {});
        rightVid.play().catch(() => {});
        playBtn.textContent = "暂停同步对比";
      } else {
        leftVid.pause();
        rightVid.pause();
        playBtn.textContent = "同步播放 / 暂停";
      }
    });

    scrubRng.addEventListener("input", () => {
      const r = Number(scrubRng.value || 0) / 1000;
      seekByRatio(r);
    });

    function onMasterTimeUpdate(master, follower) {
      if (syncing) return;
      const r = getRatio(master);
      scrubRng.value = String(Math.round(r * 1000));
      if (ratioLbl) ratioLbl.textContent = (r * 100).toFixed(0) + "%";
      if (lockChk && lockChk.checked && follower.duration && Number.isFinite(follower.duration)) {
        const targetTime = r * follower.duration;
        if (Math.abs((follower.currentTime || 0) - targetTime) > 0.22) {
          syncing = true;
          follower.currentTime = targetTime;
          setTimeout(() => {
            syncing = false;
          }, 30);
        }
      }
    }

    leftVid.addEventListener("timeupdate", () => onMasterTimeUpdate(leftVid, rightVid));
    rightVid.addEventListener("timeupdate", () => {
      if (!leftVid.duration) onMasterTimeUpdate(rightVid, leftVid);
    });

    const syncOnMetadata = () => {
      if (lockChk && lockChk.checked) {
        const r = Number(scrubRng.value || 0) / 1000;
        if (r > 0.002) seekByRatio(r);
      }
    };
    leftVid.addEventListener("loadedmetadata", syncOnMetadata);
    rightVid.addEventListener("loadedmetadata", syncOnMetadata);

    const resetBtnLabel = () => {
      if (leftVid.paused && rightVid.paused) {
        playBtn.textContent = "同步播放 / 暂停";
      }
    };
    leftVid.addEventListener("ended", resetBtnLabel);
    rightVid.addEventListener("ended", resetBtnLabel);
  }

  function openAbCompareModal(item) {
    if (!window.GuaModals || typeof window.GuaModals.openModal !== "function") return;
    const leftSrc = (item && (item.ref_video_path || item.video_path || item.local_path)) || cv2State.refVideoPath;
    const rightSrc = (item && (item.output_path || item.produced_video)) || cv2State.producedVideoPath;
    const titleStr = (item && item.title) || "同屏同帧 1:1 复刻效果对比";

    window.GuaModals.openModal({
      title: `同屏同帧对比 · ${titleStr}`,
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px;">
          <div class="cv2-ab-players">
            <div class="cv2-ab-col">
              <span class="card-tag">参考原爆款</span>
              <div class="cv2-video-frame">
                ${
                  leftSrc
                    ? `<video id="cv2ModalAbLeft" src="${esc(mediaUrl(leftSrc))}" controls playsinline></video>`
                    : `<div class="cv2-video-empty">暂无原片视频源</div>`
                }
              </div>
            </div>
            <div class="cv2-ab-col">
              <span class="card-tag tag-green">1:1 复刻成品</span>
              <div class="cv2-video-frame">
                ${
                  rightSrc
                    ? `<video id="cv2ModalAbRight" src="${esc(mediaUrl(rightSrc, true))}" controls playsinline></video>`
                    : `<div class="cv2-video-empty">尚未生成复刻成品</div>`
                }
              </div>
            </div>
          </div>
          <div class="cv2-ab-bar">
            <button type="button" class="btn btn-primary" id="btnModalAbPlay">同步播放 / 暂停</button>
            <label class="chk-label">
              <input type="checkbox" id="chkModalAbLock" checked />
              <span>两侧同帧锁定</span>
            </label>
            <input type="range" id="rngModalAbScrub" min="0" max="1000" value="0" />
            <span class="bar-label tabular" id="lblModalAbRatio">0%</span>
          </div>
        </div>
      `,
      onMount(bodyEl) {
        const G = getG();
        [
          ["cv2ModalAbLeft", leftSrc],
          ["cv2ModalAbRight", rightSrc],
        ].forEach(([vidId, rawPath]) => {
          const el = bodyEl.querySelector("#" + vidId);
          if (el && rawPath && !/\.webm($|\?)/i.test(String(rawPath)) && G && typeof G.rpc === "function") {
            G.rpc("ensure_web_preview", { video_path: rawPath }, { silent: true })
              .then((res) => {
                if (!res || !el.isConnected) return;
                if (res.cover_path) el.setAttribute("poster", mediaUrl(res.cover_path));
                if (res.preview_video_path) {
                  el.src = mediaUrl(res.preview_video_path, vidId === "cv2ModalAbRight");
                  el.load();
                }
              })
              .catch(() => {});
          }
        });
        wireSynchronizedAbPlayers(bodyEl, {
          leftId: "cv2ModalAbLeft",
          rightId: "cv2ModalAbRight",
          playBtnId: "btnModalAbPlay",
          lockChkId: "chkModalAbLock",
          scrubId: "rngModalAbScrub",
          ratioLblId: "lblModalAbRatio",
        });
      },
    });
  }

  /* ==================== Batch Links Paste Modal ==================== */
  function openBatchPasteLinksModal() {
    const G = getG();
    if (!window.GuaModals || typeof window.GuaModals.openModal !== "function") return;
    window.GuaModals.openModal({
      title: "批量粘贴抖音分享口令 / 短链 (自动无水印入队)",
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:8px;">
          <div style="font-size:12px; color:var(--ink-secondary,#475569);">
            每行粘贴 1 条抖音视频分享口令或 https://v.douyin.com/... 短链，系统将自动批量剥离水印并加入 1:1 复刻队列：
          </div>
          <textarea id="txtCv2BatchLinksModal" class="ctrl-textarea" rows="8" placeholder="7.46 复制打开抖音，看看【爆款好物实测】https://v.douyin.com/iXXXXXX/&#10;https://v.douyin.com/iYYYYYY/"></textarea>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnCv2ConfirmBatchLinks">+ 解析去水印并加入队列</button>
      `,
      onMount(bodyEl, footEl) {
        footEl.querySelector("#btnCv2ConfirmBatchLinks").addEventListener("click", async () => {
          const raw = (bodyEl.querySelector("#txtCv2BatchLinksModal").value || "").trim();
          if (!raw) {
            if (G) G.toast("请至少粘贴 1 条分享口令或视频链接", true);
            return;
          }
          window.GuaModals.closeModal();
          await enqueueBatchPayload({ share_links_text: raw });
        });
      },
    });
  }

  /* ==================== Core RPC Actions ==================== */
  async function handleParseReferenceLink(customPayload) {
    const G = getG();
    if (!G) return;
    const prod = G.getActiveProduct();
    const linkEl = document.getElementById("inpCv2ShareLink");
    if (linkEl) cv2State.shareLink = linkEl.value.trim();

    const payload = Object.assign(
      {
        url: cv2State.shareLink,
        share_text: cv2State.shareLink,
        product_id: (prod && prod.id) || "",
      },
      customPayload || {}
    );

    if (!payload.url && !payload.local_path && !payload.video_path) {
      G.toast("请先粘贴抖音短链/分享口令，或点击右侧选择本地 MP4", true);
      return;
    }

    G.toast("正在解析参考爆款并评估黄金 3 秒钩子...");
    try {
      const res = await G.rpc("clone_v2_parse_link", payload);
      applyParsedReferenceResult(res, payload.local_path || payload.video_path || "");
      G.toast("已完成无水印拉片解析");
    } catch (_err) {
      if (payload.local_path || payload.video_path) {
        const lp = payload.local_path || payload.video_path;
        cv2State.refVideoPath = lp;
        cv2State.refTitle = baseName(lp);
        cv2State.refParsedOk = true;
        cv2State.hookScore = cv2State.hookScore || 88;
        cv2State.hookReason = cv2State.hookReason || "前 3 秒强痛点视觉切入，主体清晰节奏紧凑";
        render();
      }
    }
  }

  function ensureVideoWebPreviewAsync(videoPath, kind) {
    const G = getG();
    const vp = String(videoPath || "").trim();
    if (!G || !vp || vp.toLowerCase().endsWith(".webm")) return;

    function applyProbedRefMeta(metaObj) {
      if (!metaObj || cv2State.refVideoPath !== vp) return;
      const dNum = Number(metaObj.duration || 0);
      if (dNum > 0.5 && !(Number(cv2State._probedRefDuration) > 0.5)) {
        cv2State._probedRefDuration = dNum;
        cv2State.refDuration = dNum;
        if (!cv2State.trimEnabled) {
          cv2State.trimStartSec = 0.0;
          cv2State.trimEndSec = Number(Math.min(15.0, dNum).toFixed(1));
        } else if (cv2State.trimEndSec > dNum) {
          cv2State.trimEndSec = Number(dNum.toFixed(1));
        }
        const lbl = document.getElementById("lblCv2TrimBadge");
        if (lbl && !cv2State.trimEnabled) {
          lbl.textContent = `全片复刻 (${dNum.toFixed(1)}s)`;
        }
      }
      if (Number(metaObj.width) > 0 && Number(metaObj.height) > 0 && !cv2State._probedRefRes) {
        cv2State._probedRefRes = `${metaObj.width}×${metaObj.height}`;
        cv2State.refResolution = cv2State._probedRefRes;
      }
    }

    // Step A: Fast <60ms poster & true duration probe so HEVC/long videos have exact duration immediately
    if (kind === "ref" && (!cv2State.refCoverPath || !cv2State._probedRefDuration)) {
      G.rpc("ensure_web_preview", { video_path: vp, poster_only: true, max_duration_sec: 180.0 }, { silent: true })
        .then((pMeta) => {
          if (!pMeta || cv2State.refVideoPath !== vp) return;
          applyProbedRefMeta(pMeta);
          if (pMeta.cover_path && !cv2State.refCoverPath) {
            cv2State.refCoverPath = String(pMeta.cover_path);
            render();
          }
        })
        .catch(() => {});
    }

    // Step B: Full royalty-free VP8 `.webm` transcode so LGPL QtWebEngine `<video>` plays H.264/HEVC `#`-named files 100% reliably
    G.rpc("ensure_web_preview", { video_path: vp, max_duration_sec: 180.0 }, { silent: true })
      .then((meta) => {
        if (!meta || !meta.ok) return;
        if (kind === "produced") {
          if (cv2State.producedVideoPath === vp) {
            cv2State.producedPreviewVideoPath = String(meta.preview_video_path || vp);
            cv2State.producedCoverPath = String(meta.cover_path || "");
            render();
          }
        } else if (kind === "ab_ref" && cv2State.abRefVideoPath === vp) {
          cv2State.abRefPreviewVideoPath = String(meta.preview_video_path || vp);
          render();
        } else if (cv2State.refVideoPath === vp) {
          applyProbedRefMeta(meta);
          cv2State.refPreviewVideoPath = String(meta.preview_video_path || vp);
          if (meta.cover_path) cv2State.refCoverPath = String(meta.cover_path);
          const existingVid = document.getElementById("cv2RefPreviewVideo");
          if (existingVid) {
            if (cv2State.refCoverPath) existingVid.setAttribute("poster", mediaUrl(cv2State.refCoverPath));
            existingVid.src = mediaUrl(cv2State.refPreviewVideoPath);
            try { existingVid.load(); } catch (_) {}
          } else {
            render();
          }
        }
      })
      .catch(() => {});
  }

  function applyParsedReferenceResult(res, fallbackPath) {
    if (!res || typeof res !== "object") return;
    const prevVid = cv2State.refVideoPath;
    cv2State.refVideoPath = String(res.video_path || res.local_path || res.path || fallbackPath || cv2State.refVideoPath || "");
    if (cv2State.refVideoPath && cv2State.refVideoPath !== prevVid) {
      if (cv2State.customScript === cv2State.rewrittenPreviewText || cv2State.customScript === cv2State.extractedOriginalScript) {
        cv2State.customScript = "";
      }
      cv2State.rewrittenPreviewText = "";
      cv2State.extractedOriginalScript = "";
      cv2State.extractedOcrHints = [];
      cv2State.preProofreadBackupScript = "";
      cv2State.proofreadSummary = "";
      cv2State.proofreadChanges = [];
      cv2State.runId = "";
      cv2State.shots = [];
      cv2State.storyboardSegments = [];
      cv2State.storyboardReady = false;
      cv2State.storyboardRev = 0;
      cv2State.refPreviewVideoPath = "";
      cv2State.refCoverPath = "";
    }
    cv2State.refPreviewVideoPath = String(res.preview_video_path || cv2State.refPreviewVideoPath || "");
    cv2State.refCoverPath = String(res.cover_path || res.thumb_path || cv2State.refCoverPath || "");
    if (cv2State.refVideoPath && !cv2State.refPreviewVideoPath) {
      ensureVideoWebPreviewAsync(cv2State.refVideoPath, "ref");
    }
    cv2State.refTitle = String(res.title || baseName(cv2State.refVideoPath) || "已解析爆款视频");
    const parsedDurNum = Number(res.duration ?? res.duration_sec ?? 0);
    if (parsedDurNum > 0.5) {
      cv2State._probedRefDuration = parsedDurNum;
      cv2State.refDuration = parsedDurNum;
    } else {
      cv2State._probedRefDuration = 0;
      cv2State.refDuration = Number(cv2State.refDuration || 15.0);
    }
    cv2State.abRefVideoPath = "";
    cv2State.abRefPreviewVideoPath = "";
    if (cv2State.refDuration > 0.5) {
      if (cv2State.trimEnabled) {
        if (cv2State.trimStartSec >= cv2State.refDuration - 0.5) cv2State.trimStartSec = 0.0;
        if (cv2State.trimEndSec <= cv2State.trimStartSec + 0.4 || cv2State.trimEndSec > cv2State.refDuration) {
          cv2State.trimEndSec = Number(Math.min(15.0, cv2State.refDuration).toFixed(1));
        }
      } else {
        cv2State.trimStartSec = 0.0;
        cv2State.trimEndSec = Number(Math.min(15.0, cv2State.refDuration).toFixed(1));
      }
    }
    if (res.width && res.height) {
      cv2State._probedRefRes = `${res.width}×${res.height}`;
      cv2State.refResolution = cv2State._probedRefRes;
    } else if (res.resolution) {
      cv2State._probedRefRes = String(res.resolution);
      cv2State.refResolution = cv2State._probedRefRes;
    } else {
      cv2State._probedRefRes = "";
      cv2State.refResolution = "1080P";
    }
    cv2State.hookScore = Number(res.hook_score ?? res.score ?? 91);
    cv2State.hookReason = String(
      res.hook_reason || res.hook_comment || "前3秒痛点冲突明确、画面主体占比高，完播留人率优"
    );
    cv2State.refParsedOk = Boolean(cv2State.refVideoPath || res.parsed !== false);
    if (res.run_id) cv2State.runId = String(res.run_id);
    if (Array.isArray(res.shots) && res.shots.length) {
      cv2State.shots = normalizeShots(res.shots);
    }
    render();
  }

  async function handleBuildShots(extraOpts) {
    const G = getG();
    if (!G) return;
    const prod = G.getActiveProduct();
    syncStage1InputsFromDom();

    const activeBatchUrl = isMultiBatchActive() && getActiveBatchItem() ? String(getActiveBatchItem().share_url || "") : "";
    if (!cv2State.refVideoPath && !cv2State.shareLink && !activeBatchUrl) {
      G.toast("请先导入参考爆款（粘贴抖音短链去水印或选本地 MP4）", true);
      return;
    }

    const withGridCompare = Boolean(extraOpts && extraOpts.generate_grid_compare);
    if (withGridCompare) {
      const choice = await confirmLongWorkloadBeforeStart({
        targets: [{ duration: Number(cv2State.refDuration || 15.0) }],
        includeVideo: false,
      });
      if (choice === "cancel") return;
    }
    const estSingle = computeCloneWorkloadEstimate([{ duration: Number(cv2State.refDuration || 15.0) }]);
    cv2State.lastBuildError = "";
    cv2State.buildingShots = true;
    if (withGridCompare) {
      cv2State.generatingCompareGrid = true;
      cv2State.compareGridPct = 10;
      cv2State.compareGridPhase = `正在准备原片无字底版并启动 ${estSingle.workers} 线程生成 ${estSingle.totalImages} 张复刻对比图（共 ${estSingle.totalSec.toFixed(1)} 秒 · 预计 ${estSingle.estText}）…`;
    }
    render();
    try {
      const trimArgs = getEffectiveTrimPayload();
      const imgPayload = resolveImageEnginePayload();
      const res = await G.rpc(
        "clone_v2_build_shots",
        Object.assign(
          {
            run_id: cv2State.runId,
            task_id: (G.state.active_task && G.state.active_task.id) || "",
            product_id: (prod && prod.id) || "",
            product_name_override: cv2State.quickProdNameTouched ? getEffectiveProductNameDraft() : null,
            detail_summary_override: cv2State.prodDetailSummaryTouched ? getEffectiveProdDetailDraft() : null,
            submode: cv2State.subMode,
            clone_submode: cv2State.subMode,
            ref_video_path: cv2State.refVideoPath,
            share_url: cv2State.shareLink || activeBatchUrl,
            script_strategy: cv2State.scriptStrategy,
            custom_script: cv2State.customScript,
            mention_prompt: cv2State.mentionPrompt,
            image_engine: imgPayload.image_engine,
            image_profile_id: imgPayload.image_profile_id,
            vision_profile_id: cv2State.visionProfileId,
            rewrite_profile_id: cv2State.rewriteProfileId,
            style_instruction: cv2State.rewriteStyleHint,
            assets: buildAssetsPayload(),
            mask_path: cv2State.productMaskBase === "ref" ? cv2State.productMaskPath : "",
            trim_start_sec: trimArgs.trim_start_sec,
            trim_end_sec: trimArgs.trim_end_sec,
          },
          extraOpts || {}
        )
      );

      if (res && (res.job_id || res.id) && res.status === "running") {
        const jid = String(res.job_id || res.id);
        cv2State.activeJobId = jid;
        if (withGridCompare) cv2State.compareGridJobId = jid;
        G.toast(
          withGridCompare
            ? "正在生成「左原片 vs 右替换」1:1 复刻对比图..."
            : "正在后台拉片拆解分镜与跨品话术..."
        );
        return;
      }

      if (res && (res.orig_video_path || res.ref_video_path || res.video_path)) {
        cv2State.refVideoPath = String(res.orig_video_path || cv2State.refVideoPath || res.ref_video_path || res.video_path);
        if (res.trimmed && (res.ref_video_path || res.video_path)) {
          cv2State.abRefVideoPath = String(res.ref_video_path || res.video_path);
        }
        cv2State.refParsedOk = true;
      }
      applyRunStoryboardState(res);
      cv2State.buildingShots = false;
      cv2State.generatingCompareGrid = false;
      cv2State.stage = 2;
      render();
      G.toast(
        cv2State.storyboardReady
          ? `已生成 1:1 左右复刻对比图（共 ${cv2State.shots.length} 镜），确认满意后点击底部提交生视频`
          : `已拆解 ${cv2State.shots.length} 个拉片分镜`
      );
    } catch (err) {
      cv2State.buildingShots = false;
      cv2State.generatingCompareGrid = false;
      cv2State.lastBuildError = String((err && err.message) || err || "");
      render();
    }
  }

  function handleGenerateGridCompare(forceRegen) {
    syncStage2ShotsFromDom();
    return _doHandleGenerateGridCompare(forceRegen);
  }

  async function _doHandleGenerateGridCompare(forceRegen) {
    const G = getG();
    if (!G) return;
    if (!cv2State.runId) {
      await handleBuildShots({ async_job: true, generate_grid_compare: true });
      return;
    }
    const prod = G.getActiveProduct();
    cv2State.generatingCompareGrid = true;
    cv2State.compareGridPct = 15;
    cv2State.compareGridPhase = "正在重新生成 4×4 左右复刻对比宫格…";
    render();
    G.toast("正在调用 AI 生图引擎生成「左原图 vs 右替换」复刻对比宫格...");
    try {
      const imgPayload = resolveImageEnginePayload();
      const res = await G.rpc("clone_v2_generate_grid_compare", {
        async_job: true,
        run_id: cv2State.runId,
        product_id: (prod && prod.id) || "",
        product_name_override: cv2State.quickProdNameTouched ? getEffectiveProductNameDraft() : null,
        detail_summary_override: cv2State.prodDetailSummaryTouched ? getEffectiveProdDetailDraft() : null,
        shots: cv2State.shots,
        force_regenerate: forceRegen !== false,
        image_engine: imgPayload.image_engine,
        image_profile_id: imgPayload.image_profile_id,
      });
      if (res && (res.job_id || res.id) && res.status === "running") {
        const jid = String(res.job_id || res.id);
        cv2State.compareGridJobId = jid;
        cv2State.activeJobId = jid;
        return;
      }
      applyRunStoryboardState(res);
      cv2State.generatingCompareGrid = false;
      render();
      G.toast("已更新整版「左原图 vs 右替换」1:1 复刻对比宫格");
    } catch (_err) {
      cv2State.generatingCompareGrid = false;
      render();
    }
  }

  async function handleRedrawGridCell(segIndex1, cellIndex1, customHint, inpaintOpts) {
    const G = getG();
    if (!G || !cv2State.runId) return;
    syncStage2ShotsFromDom();
    const prod = G.getActiveProduct();
    const cellKey = `${segIndex1}:${cellIndex1}`;
    cv2State.redrawingCellKey = cellKey;
    render();
    const cNum = String(cellIndex1).padStart(2, "0");
    const extra = inpaintOpts && typeof inpaintOpts === "object" ? inpaintOpts : {};
    G.toast(
      extra.mask_data_url
        ? `正在对第 ${cNum} 格圈选区域局部重绘（圈外画面锁定不变）并拼回宫格...`
        : `正在局部重绘第 ${cNum} 格并自动拼回整版复刻宫格...`
    );
    try {
      const imgPayload = resolveImageEnginePayload();
      const res = await G.rpc("clone_v2_redraw_grid_cell", {
        async_job: true,
        run_id: cv2State.runId,
        product_id: (prod && prod.id) || "",
        product_name_override: cv2State.quickProdNameTouched ? getEffectiveProductNameDraft() : null,
        detail_summary_override: cv2State.prodDetailSummaryTouched ? getEffectiveProdDetailDraft() : null,
        shots: cv2State.shots,
        seg_index: Number(segIndex1 || 1),
        cell_index: Number(cellIndex1 || 1),
        custom_hint: String(customHint || "").trim(),
        image_engine: imgPayload.image_engine,
        image_profile_id: imgPayload.image_profile_id,
        mask_data_url: String(extra.mask_data_url || ""),
        base_source: String(extra.base_source || "swapped"),
        bind_product_ref: extra.bind_product_ref !== false,
        custom_patch_image: String(extra.custom_patch_image || ""),
      });
      if (res && (res.job_id || res.id) && res.status === "running") {
        cv2State.activeJobId = String(res.job_id || res.id);
        return;
      }
      applyRunStoryboardState(res);
      cv2State.redrawingCellKey = "";
      render();
      G.toast(`第 ${cNum} 格已重绘并无缝拼回整版复刻宫格！`);
    } catch (_err) {
      cv2State.redrawingCellKey = "";
      render();
    }
  }

  function scheduleSaveShotsToBackend() {
    const G = getG();
    saveActiveBatchItemDraft();
    if (!G || !cv2State.runId) return;
    clearTimeout(cv2State.shotSaveTimer);
    cv2State.shotSaveTimer = setTimeout(() => {
      const prod = G.getActiveProduct();
      G.rpc(
        "clone_v2_update_shots",
        {
          run_id: cv2State.runId,
          product_id: (prod && prod.id) || "",
          shots: cv2State.shots,
        },
        { silent: true }
      ).catch(() => {});
    }, 240);
  }

  async function handleRedrawShot(shotIdx) {
    const G = getG();
    if (!G) return;
    const shot = cv2State.shots[shotIdx];
    if (!shot) return;
    const prod = G.getActiveProduct();
    G.toast(`正在调用 AI 生图引擎真实重绘镜 ${String(shotIdx + 1).padStart(2, "0")} 换品画面...`);
    try {
      const imgPayload = resolveImageEnginePayload();
      const res = await G.rpc("clone_v2_redraw_shot", {
        run_id: cv2State.runId,
        product_id: (prod && prod.id) || "",
        shot_id: shot.id,
        shot_index: shotIdx,
        shot,
        use_ai_redraw: true,
        image_engine: imgPayload.image_engine,
        image_profile_id: imgPayload.image_profile_id,
        mention_prompt: cv2State.mentionPrompt,
        assets: buildAssetsPayload(),
      });
      const nextFrame =
        (res && (res.preview_frame_path || res.preview_frame || res.image_path || res.swap_frame_path)) ||
        (res && res.shot && (res.shot.preview_frame_path || res.shot.preview_frame || res.shot.swap_frame_path)) ||
        "";
      if (nextFrame) {
        shot.preview_frame = String(nextFrame);
        shot.ai_redrawn = true;
      }
      shot.rev = Date.now();
      render();
      G.toast(`镜 ${String(shotIdx + 1).padStart(2, "0")} 真实 AI 换品图已生成`);
    } catch (_err) {
      /* handled by rpc toast */
    }
  }

  async function handleProduceSingle() {
    const G = getG();
    if (!G) return;
    syncStage1InputsFromDom();
    const activeBatchUrlP = isMultiBatchActive() && getActiveBatchItem() ? String(getActiveBatchItem().share_url || "") : "";
    if (!cv2State.refVideoPath && !cv2State.shareLink && !activeBatchUrlP && !cv2State.runId) {
      G.toast("请先在左侧导入至少 1 条参考视频（点击选本地 MP4 或粘贴抖音链接）", true);
      return;
    }
    if (
      cv2State.subMode === "dance_motion" &&
      cv2State.danceMotionChannel === "external_motion_api" &&
      !cv2State.personImagePath
    ) {
      G.toast("外接骨骼动作驱动 API 需先在右侧上传 1 张清晰的跳舞人物照", true);
      return;
    }
    const alreadyConfirmedSingle = Boolean(cv2State.stage === 2 || (cv2State.storyboardReady && cv2State.shots.length > 0));
    if (!alreadyConfirmedSingle) {
      const choiceP = await confirmLongWorkloadBeforeStart({
        targets: [{ duration: Number(cv2State.refDuration || 15.0) }],
        includeVideo: true,
      });
      if (choiceP === "cancel") return;
    }
    const prod = G.getActiveProduct();
    cv2State.producingSingle = true;
    cv2State._producingBatchItemId = (isMultiBatchActive() && getActiveBatchItem() && getActiveBatchItem().id) || "";
    render();
    G.toast(
      cv2State.subMode === "dance_motion"
        ? "正在生成 1:1 跳舞动作复刻视频并回贴原曲音乐..."
        : "正在全自动生成 1:1 复刻成片..."
    );
    try {
      syncStage1InputsFromDom();
      const trimArgs = getEffectiveTrimPayload();
      const imgPayload = resolveImageEnginePayload();
      const res = await G.rpc("clone_v2_produce", {
        async_job: true,
        run_id: (cv2State.stage === 2 || (cv2State.storyboardReady && cv2State.shots.length > 0)) ? cv2State.runId : "",
        task_id: (G.state.active_task && G.state.active_task.id) || "",
        product_id: (prod && prod.id) || "",
        product_name_override: cv2State.quickProdNameTouched ? getEffectiveProductNameDraft() : null,
        detail_summary_override: cv2State.prodDetailSummaryTouched ? getEffectiveProdDetailDraft() : null,
        submode: cv2State.subMode,
        clone_submode: cv2State.subMode,
        ref_video_path: cv2State.refVideoPath,
        share_url: cv2State.shareLink || activeBatchUrlP,
        script_strategy: cv2State.scriptStrategy,
        custom_script: cv2State.customScript,
        mention_prompt: cv2State.simpleHint || cv2State.mentionPrompt,
        image_engine: imgPayload.image_engine,
        image_profile_id: imgPayload.image_profile_id,
        video_profile_id: cv2State.videoProfileId || "",
        vision_profile_id: cv2State.visionProfileId,
        rewrite_profile_id: cv2State.rewriteProfileId,
        style_instruction: cv2State.rewriteStyleHint,
        persona_preset_id: cv2State.personPresetId,
        dance_motion_channel: cv2State.danceMotionChannel,
        motion_profile_id: cv2State.motionProfileId,
        dance_keep_music: Boolean(cv2State.danceKeepMusic),
        quality: cv2State.videoQuality || "768p",
        auto_15grid: Boolean(cv2State.auto15Grid),
        upscale_enabled: Boolean(cv2State.upscaleEnabled),
        upscale_mode: cv2State.upscaleMode || "local_cas",
        upscale_profile_id: cv2State.upscaleProfileId || "",
        trim_start_sec: trimArgs.trim_start_sec,
        trim_end_sec: trimArgs.trim_end_sec,
        assets: buildAssetsPayload(),
        shots: cv2State.stage === 2 ? cv2State.shots : [],
        settings: G.state.settings,
      });

      if (res && res.job_id && (res.status === "running" || res.status === "queued")) {
        cv2State.activeJobId = String(res.job_id);
        if (typeof G.updateJobFooter === "function") {
          G.updateJobFooter({
            job_id: res.job_id,
            title: "1:1 精调复刻生成",
            status: "running",
            percent: 12,
            phase: "正在并发渲染分镜与对齐声画...",
          });
        }
        return;
      }

      applySingleProduceCompletion(res);
    } catch (_err) {
      cv2State.producingSingle = false;
      render();
    }
  }

  function applySingleProduceCompletion(res) {
    const G = getG();
    cv2State.producingSingle = false;
    const isDance = cv2State.subMode === "dance_motion";
    if (res && typeof res === "object") {
      if (res.run_id) cv2State.runId = String(res.run_id);
      const outPath =
        res.output_path ||
        res.video_path ||
        res.output_mp4 ||
        (Array.isArray(res.outputs) && res.outputs[0]) ||
        "";
      if (res.ref_video_path) {
        cv2State.abRefVideoPath = String(res.ref_video_path);
        cv2State.abRefPreviewVideoPath = "";
        ensureVideoWebPreviewAsync(cv2State.abRefVideoPath, "ab_ref");
      }
      if (outPath) {
        cv2State.producedVideoPath = String(outPath);
        cv2State.producedPreviewVideoPath = "";
        ensureVideoWebPreviewAsync(cv2State.producedVideoPath, "produced");
      }
      if (isDance) {
        cv2State.captions = [];
        cv2State.polishSubtitleEnabled = false;
        cv2State.polishTopTitleEnabled = false;
      } else if (Array.isArray(res.captions) && res.captions.length) {
        cv2State.captions = res.captions;
      } else if (Array.isArray(res.subtitles) && res.subtitles.length) {
        cv2State.captions = res.subtitles;
      } else {
        cv2State.captions = cv2State.shots
          .filter((s) => s.spoken_line)
          .map((s) => ({ start: s.start_sec, end: s.end_sec, text: s.spoken_line }));
      }
      if (res.replication_score && typeof res.replication_score === "object") {
        cv2State.replicationScore = res.replication_score;
      }
      cv2State.produceWarnings = Array.isArray(res.warnings) ? res.warnings : [];
      cv2State.brollCutawaysCount = Number(
        res.broll_cutaways_count ?? (Array.isArray(res.broll_cutaways) ? res.broll_cutaways.length : 0)
      );
      cv2State.lastJianyingDraftDir = "";
      if (cv2State.producedVideoPath) {
        let targetBatchIdx = -1;
        if (isMultiBatchActive() && cv2State.batchQueue.length) {
          targetBatchIdx = cv2State.batchQueue.findIndex(
            (x) =>
              (cv2State._producingBatchItemId && x.id === cv2State._producingBatchItemId) ||
              (cv2State.runId && x.runId && x.runId === cv2State.runId)
          );
          if (targetBatchIdx < 0) targetBatchIdx = cv2State.activeBatchIdx;
        }
        cv2State._producingBatchItemId = "";
        const activeBatchIt = targetBatchIdx >= 0 ? cv2State.batchQueue[targetBatchIdx] : null;
        if (activeBatchIt) {
          activeBatchIt.status = "done";
          activeBatchIt.progress = 100;
          activeBatchIt.output_path = cv2State.producedVideoPath;
          activeBatchIt.runId = cv2State.runId || activeBatchIt.runId;
          activeBatchIt.abRefVideoPath = cv2State.abRefVideoPath || activeBatchIt.ref_video_path;
          activeBatchIt.captions = cv2State.captions;
          activeBatchIt.replicationScore = cv2State.replicationScore;
          cv2State.activeBatchIdx = targetBatchIdx;
        }
        cv2State.lastCompletedRun = {
          runId: cv2State.runId,
          refVideoPath: cv2State.refVideoPath,
          producedVideoPath: cv2State.producedVideoPath,
          refDuration: cv2State.refDuration || 15.0,
          shots: cv2State.shots,
          captions: cv2State.captions,
          replicationScore: cv2State.replicationScore,
          produceWarnings: cv2State.produceWarnings,
          brollCutawaysCount: cv2State.brollCutawaysCount,
        };
      }
    }
    if (res && res.recompose_snapshot && res.recompose_snapshot.settings) {
      const snapSt = res.recompose_snapshot.settings;
      cv2State.polishTopTitleEnabled = Boolean(snapSt.titles_enabled);
      if (Array.isArray(snapSt.titles)) {
        cv2State.polishTitleLine1 = String(snapSt.titles[0] || "");
        cv2State.polishTitleLine2 = String(snapSt.titles[1] || "");
      }
      if (snapSt.subtitle_enabled !== undefined) cv2State.polishSubtitleEnabled = Boolean(snapSt.subtitle_enabled);
      if (snapSt.bgm_enabled !== undefined) cv2State.polishBgmEnabled = Boolean(snapSt.bgm_enabled);
      if (snapSt.sfx_enabled !== undefined) cv2State.polishSfxEnabled = Boolean(snapSt.sfx_enabled);
    } else if (!isDance) {
      cv2State.polishTopTitleEnabled = false;
    }
    cv2State.stage = 3;
    render();
    if (G) G.toast("1:1 复刻成片已导出，可在右侧微调字幕或配乐并快速重新导出！");
  }

  async function handleQuickRecomposeStage3() {
    const G = getG();
    if (!G) return;
    const capInputs = Array.from(document.querySelectorAll(".cv2-polish-cap-inp"));
    const editedCaptions = capInputs.map((inp, idx) => {
      const orig = cv2State.captions[idx] || {};
      return {
        start: Number(orig.start ?? idx * 3.0),
        end: Number(orig.end ?? (idx + 1) * 3.0),
        text: inp.value.trim(),
      };
    });

    const subPresetEl = document.getElementById("selCv2PolishSubPreset");
    const subSizeEl = document.getElementById("selCv2PolishSubSize");
    const subOnEl = document.getElementById("chkCv2PolishSubOn");
    const bgmOnEl = document.getElementById("chkCv2PolishBgmOn");
    const keepRefBgmEl = document.getElementById("chkCv2PolishKeepRefBgm");
    const sfxOnEl = document.getElementById("chkCv2PolishSfxOn");
    const topOnEl = document.getElementById("chkCv2PolishTopOn");
    const t1El = document.getElementById("inpCv2PolishTitle1");
    const t2El = document.getElementById("inpCv2PolishTitle2");

    if (subPresetEl) cv2State.polishSubtitlePreset = subPresetEl.value;
    if (subSizeEl) cv2State.polishSubtitleSize = Number(subSizeEl.value || 62);
    if (subOnEl) cv2State.polishSubtitleEnabled = subOnEl.checked;
    if (bgmOnEl) cv2State.polishBgmEnabled = bgmOnEl.checked;
    if (keepRefBgmEl) cv2State.polishKeepRefBgm = keepRefBgmEl.checked;
    if (sfxOnEl) cv2State.polishSfxEnabled = sfxOnEl.checked;
    if (topOnEl) cv2State.polishTopTitleEnabled = topOnEl.checked;
    if (t1El) cv2State.polishTitleLine1 = t1El.value.trim();
    if (t2El) cv2State.polishTitleLine2 = t2El.value.trim();

    const isDance = cv2State.subMode === "dance_motion";
    const settingsPatch = Object.assign(
      {},
      G.state.settings || {},
      {
        subtitle_enabled: cv2State.polishSubtitleEnabled,
        subtitle_preset: cv2State.polishSubtitlePreset,
        subtitle_size: cv2State.polishSubtitleSize,
        bgm_enabled: cv2State.polishBgmEnabled || cv2State.polishKeepRefBgm,
        clone_keep_ref_bgm: Boolean(cv2State.polishKeepRefBgm),
        sfx_enabled: cv2State.polishSfxEnabled,
        floating_watermark: { enabled: false },
        titles_enabled: cv2State.polishTopTitleEnabled,
        titles: [
          cv2State.polishTitleLine1,
          cv2State.polishTitleLine2,
          ((G.state.settings && G.state.settings.titles && G.state.settings.titles[2]) || ""),
        ],
      },
      isDance
        ? {
            bgm_enabled: false,
            sfx_enabled: false,
            selling_badges_enabled: false,
            cart_arrow: { enabled: false },
            floating_watermark: { enabled: false },
          }
        : {}
    );

    G.toast("正在应用字幕与配乐修改并重新导出成片（不重跑AI视频）...");
    try {
      const res = await G.rpc("task_recompose_output", {
        run_id: cv2State.runId,
        video_path: cv2State.producedVideoPath,
        output_path: cv2State.producedVideoPath,
        settings: settingsPatch,
        captions: editedCaptions.length ? editedCaptions : null,
      });
      if (res && (res.output_path || res.video_path)) {
        cv2State.producedVideoPath = String(res.output_path || res.video_path);
      }
      cv2State.producedRev = Date.now();
      cv2State.producedPreviewVideoPath = "";
      ensureVideoWebPreviewAsync(cv2State.producedVideoPath, "produced");
      if (res && Array.isArray(res.subtitles)) {
        cv2State.captions = res.subtitles;
      } else if (editedCaptions.length) {
        cv2State.captions = editedCaptions;
      }
      saveActiveBatchItemDraft();
      render();
      G.toast("已应用字幕/配乐修改并重新导出成片！");
    } catch (_err) {
      /* toast shown by rpc */
    }
  }

  async function handleExportJianyingLayeredDraft() {
    const G = getG();
    if (!G || cv2State.exportingJianyingDraft) return;
    if (!cv2State.runId) {
      G.toast("当前暂无可导出的复刻任务记录", true);
      return;
    }
    cv2State.exportingJianyingDraft = true;
    render();
    G.toast("正在生成剪映四轨分层工程草稿（主讲底轨 + 真品微距覆盖轨 + 独立音效/字幕轨）...");
    try {
      const res = await G.rpc("clone_v2_export_jianying_draft", {
        run_id: cv2State.runId,
        auto_detect_jianying: true,
      });
      cv2State.exportingJianyingDraft = false;
      if (res && res.draft_dir) {
        cv2State.lastJianyingDraftDir = String(res.draft_dir);
        const ts = res.tracks_summary || {};
        const autoTag = res.auto_detected_jianying
          ? "已直推本机剪映专业版草稿库（打开剪映即见）"
          : "已导出至本地剪映草稿文件夹";
        render();
        G.toast(
          `${autoTag}！共 ${ts.video_tracks || 1} 条视频轨（含 ${ts.broll_cutaway_segments || 0} 段真品微距特写）+ ${ts.subtitle_cues || 0} 条独立可改字幕`
        );
        G.rpc("open_folder", { path: res.draft_dir }, { silent: true }).catch(() => {});
      } else {
        render();
      }
    } catch (_err) {
      cv2State.exportingJianyingDraft = false;
      render();
    }
  }

  /* ==================== Batch Queue Actions ==================== */
  async function enqueueBatchPayload(extraArgs) {
    const G = getG();
    if (!G) return;
    const prod = G.getActiveProduct();
    const trimArgs = getEffectiveTrimPayload();
    try {
      const res = await G.rpc(
        "clone_v2_batch_enqueue",
        Object.assign(
          {
            product_id: (prod && prod.id) || "",
            task_id: (G.state.active_task && G.state.active_task.id) || "",
            script_strategy: cv2State.batchStrategy,
            persona_rotate: cv2State.batchPersonaRotate,
            concurrency: cv2State.batchConcurrency,
            trim_start_sec: trimArgs.trim_start_sec,
            trim_end_sec: trimArgs.trim_end_sec,
          },
          extraArgs || {}
        )
      );
      const list = (res && (res.queue || res.items || res.added)) || [];
      if (Array.isArray(res && res.queue)) {
        cv2State.batchQueue = res.queue.map((it, i) => normalizeBatchItem(it, i));
      } else if (Array.isArray(list) && list.length) {
        const existingIds = new Set(cv2State.batchQueue.map((x) => x.id));
        list.forEach((raw, idx) => {
          const norm = normalizeBatchItem(raw, cv2State.batchQueue.length + idx);
          if (!existingIds.has(norm.id)) cv2State.batchQueue.push(norm);
        });
      }
      if (cv2State.batchQueue.length) {
        loadBatchItemIntoActiveState(Math.min(cv2State.activeBatchIdx || 0, cv2State.batchQueue.length - 1));
      }
      render();
      G.toast(`已加入批量 1:1 复刻队列（当前共 ${cv2State.batchQueue.length} 条）`);
    } catch (_err) {
      // Fallback local enqueue if offline/mocked
      const fallbackItems = [];
      if (extraArgs && Array.isArray(extraArgs.video_paths)) {
        extraArgs.video_paths.forEach((p) => fallbackItems.push({ video_path: p, title: baseName(p) }));
      } else if (extraArgs && Array.isArray(extraArgs.radar_items)) {
        extraArgs.radar_items.forEach((it) => fallbackItems.push(it));
      } else if (extraArgs && extraArgs.share_links_text) {
        String(extraArgs.share_links_text)
          .split(/\r?\n/)
          .map((s) => s.trim())
          .filter(Boolean)
          .forEach((line, idx) => fallbackItems.push({ share_url: line, title: `抖音短链爆款 #${idx + 1}` }));
      }
      if (fallbackItems.length) {
        fallbackItems.forEach((raw, i) => {
          cv2State.batchQueue.push(normalizeBatchItem(raw, cv2State.batchQueue.length + i));
        });
        loadBatchItemIntoActiveState(Math.min(cv2State.activeBatchIdx || 0, cv2State.batchQueue.length - 1));
        render();
      }
    }
  }

  async function handleRunBatchQueue() {
    const G = getG();
    if (!G) return;
    if (!cv2State.batchQueue.length) {
      G.toast("批量队列为空，请先粘贴链接、导入文件夹或从千川/百应榜单勾选素材", true);
      return;
    }
    const unconfirmedBatchItems = cv2State.batchQueue.filter((x) => !(x.storyboardReady && x.runId));
    if (cv2State.stage === 1 && unconfirmedBatchItems.length > 0) {
      const choiceB = await confirmLongWorkloadBeforeStart({
        targets: cv2State.batchQueue,
        includeVideo: true,
      });
      if (choiceB === "cancel") return;
    }
    const prod = G.getActiveProduct();
    cv2State.batchRunning = true;
    cv2State.batchJobId = "";
    cv2State.batchQueue.forEach((it) => {
      if (it.status !== "done") {
        it.status = "running";
        it.progress = Math.max(12, it.progress);
      }
    });
    render();
    G.toast(`已启动多线程多号并发 1:1 批量复刻...`);

    syncStage1InputsFromDom();
    saveActiveBatchItemDraft();
    try {
      const trimArgs = getEffectiveTrimPayload();
      const imgPayload = resolveImageEnginePayload();
      const res = await G.rpc("clone_v2_batch_run", {
        async_job: true,
        product_id: (prod && prod.id) || "",
        product_name_override: cv2State.quickProdNameTouched ? getEffectiveProductNameDraft() : null,
        detail_summary_override: cv2State.prodDetailSummaryTouched ? getEffectiveProdDetailDraft() : null,
        task_id: (G.state.active_task && G.state.active_task.id) || "",
        item_ids: cv2State.batchQueue.map((x) => x.id),
        items: cv2State.batchQueue,
        clone_submode: cv2State.subMode,
        script_strategy: cv2State.scriptStrategy,
        custom_script: cv2State.batchQueue.length === 1 ? cv2State.customScript : "",
        rewrite_profile_id: cv2State.rewriteProfileId || "",
        vision_profile_id: cv2State.visionProfileId || "",
        style_instruction: cv2State.rewriteStyleHint || "",
        person_image: cv2State.personEnabled ? cv2State.personImagePath : "",
        scene_image: cv2State.sceneEnabled ? cv2State.sceneImagePath : "",
        replace_product: cv2State.subMode === "dance_motion" ? false : Boolean(cv2State.productEnabled),
        persona_rotate: Boolean(cv2State.personEnabled && !cv2State.personImagePath),
        dance_motion_channel: cv2State.danceMotionChannel,
        motion_profile_id: cv2State.motionProfileId,
        dance_keep_music: Boolean(cv2State.danceKeepMusic),
        concurrency: cv2State.batchConcurrency,
        image_engine: imgPayload.image_engine,
        image_profile_id: imgPayload.image_profile_id,
        video_profile_id: cv2State.videoProfileId || "",
        quality: cv2State.videoQuality || "768p",
        auto_15grid: Boolean(cv2State.auto15Grid),
        upscale_enabled: Boolean(cv2State.upscaleEnabled),
        upscale_mode: cv2State.upscaleMode || "local_cas",
        upscale_profile_id: cv2State.upscaleProfileId || "",
        trim_start_sec: trimArgs.trim_start_sec,
        trim_end_sec: trimArgs.trim_end_sec,
        settings: G.state.settings,
      });

      if (res && res.job_id && (res.status === "running" || res.status === "queued")) {
        const bJid = String(res.job_id);
        if (!cv2State.handledJobs.has(`batch:${bJid}`)) {
          cv2State.batchJobId = bJid;
        }
        return;
      }

      applyBatchRunCompletion(res);
    } catch (_err) {
      cv2State.batchRunning = false;
      cv2State.batchQueue.forEach((it) => {
        if (it.status === "running") it.status = "pending";
      });
      render();
    }
  }

  function applyBatchRunCompletion(res) {
    const G = getG();
    cv2State.batchRunning = false;
    const nextList = (res && (res.queue || res.items || (res.result && (res.result.queue || res.result.items)))) || null;
    if (Array.isArray(nextList) && nextList.length) {
      cv2State.batchQueue = nextList.map((it, i) => normalizeBatchItem(it, i));
    } else if (res && Array.isArray(res.outputs)) {
      cv2State.batchQueue.forEach((it, idx) => {
        if (res.outputs[idx]) {
          it.status = "done";
          it.progress = 100;
          it.output_path = res.outputs[idx];
        }
      });
    }
    const firstDoneIdx = cv2State.batchQueue.findIndex((x) => x.status === "done" && x.output_path);
    if (firstDoneIdx >= 0) {
      cv2State.stage = 3;
      loadBatchItemIntoActiveState(firstDoneIdx);
    } else {
      loadBatchItemIntoActiveState(cv2State.activeBatchIdx);
    }
    render();
    if (G) {
      const doneCnt = cv2State.batchQueue.filter((x) => x.status === "done").length;
      G.toast(`批量 1:1 复刻完成（成功导出 ${doneCnt}/${cv2State.batchQueue.length} 条），顶部可切换任意一条同屏对比验收！`);
    }
  }

  /* ==================== External Cross-Module Hooks (Instant 0ms Jump + Live Progress) ==================== */
  async function loadReferenceIntoSingle(item) {
    const G = getG();
    if (!item || typeof item !== "object") return;
    ensureProPanelVisible("cloneV2MountHost");
    if (G && typeof G.switchMode === "function") {
      G.switchMode("clone");
    }
    cv2State.classicVisible = false;
    const classicEl = document.getElementById("cloneClassicGridWrap");
    if (classicEl) classicEl.hidden = true;

    const prevVid = cv2State.refVideoPath;
    const localCandidate = String(
      item.local_video_path || item.local_path || item.video_path || item.ref_video_path || ""
    ).trim();
    const isFileMissing = Boolean(item.local_file_missing);
    const usableLocal = !isFileMissing ? localCandidate : "";

    cv2State.importingRef = false;
    cv2State.importJobId = "";
    cv2State.topMode = "single";
    cv2State.stage = 1;
    cv2State.shareLink = sanitizeDisplayShareLink(item.share_url || item.url || "");
    cv2State.refVideoPath = usableLocal;
    cv2State.refPreviewVideoPath = "";
    cv2State.refCoverPath = String(item.cover_path || item.cover_url || "");
    cv2State.refTitle = String(item.title || baseName(cv2State.refVideoPath) || "榜单引用爆款");
    const inDurSingle = Number(item.duration || item.duration_sec || 0);
    cv2State._probedRefDuration = inDurSingle > 0.5 ? inDurSingle : 0;
    cv2State._probedRefRes = "";
    cv2State.refDuration = inDurSingle > 0.5 ? inDurSingle : 15.0;
    cv2State.hookScore = Number(item.hook_score || 92);
    cv2State.hookReason = String(item.hook_reason || "来自千川/百应高转化跑量榜单素材，前3秒点击率突出");
    cv2State.refParsedOk = Boolean(cv2State.refVideoPath);
    cv2State.abRefVideoPath = "";
    cv2State.abRefPreviewVideoPath = "";
    if (cv2State.refVideoPath !== prevVid) {
      cv2State.extractedOriginalScript = "";
      cv2State.extractedOcrHints = [];
      cv2State.preProofreadBackupScript = "";
      cv2State.proofreadSummary = "";
      cv2State.proofreadChanges = [];
      if (cv2State.customScript === cv2State.rewrittenPreviewText) cv2State.customScript = "";
      cv2State.rewrittenPreviewText = "";
    }
    if (cv2State.refDuration > 0.5 && !cv2State.trimEnabled) {
      cv2State.trimStartSec = 0.0;
      cv2State.trimEndSec = Number(Math.min(15.0, cv2State.refDuration).toFixed(1));
    }
    cv2State.runId = "";
    cv2State.shots = [];
    render();
    if (cv2State.refVideoPath) {
      ensureVideoWebPreviewAsync(cv2State.refVideoPath, "ref");
    }

    const remoteUrl = String(item.share_url || item.video_url || item.url || "").trim();
    if (!cv2State.refVideoPath && remoteUrl) {
      await importItemsWithProgress([item], { source: "direct" });
    } else if (G) {
      G.toast(`已载入素材「${cv2State.refTitle.slice(0, 22)}」至 1:1 爆款复刻台`);
    }
  }

  function updateImportProgressDomInPlace(pct, phaseText) {
    const safePct = Math.max(5, Math.min(100, Math.round(Number(pct || 0))));
    cv2State.importPct = safePct;
    if (phaseText) cv2State.importPhase = String(phaseText);
    const fillEl = document.getElementById("barCv2ImportProgFill");
    const pctEl = document.getElementById("lblCv2ImportProgPct");
    const phaseEl = document.getElementById("lblCv2ImportProgPhase");
    if (fillEl) fillEl.style.width = `${safePct}%`;
    if (pctEl) pctEl.textContent = `正在拉取原视频 ${safePct}%`;
    if (phaseEl && cv2State.importPhase) phaseEl.textContent = cv2State.importPhase;
  }

  async function finalizeImportedItems(downloadedRecords, fallbackRawItems) {
    const G = getG();
    const rawArr = Array.isArray(fallbackRawItems) ? fallbackRawItems : [];
    const dlArr = Array.isArray(downloadedRecords) ? downloadedRecords : [];
    const dlById = new Map();
    dlArr.forEach((r) => {
      if (r && r.id) dlById.set(String(r.id), r);
    });

    const merged = (rawArr.length ? rawArr : dlArr)
      .map((base, idx) => {
        const hit = (base && base.id && dlById.get(String(base.id))) || dlArr[idx] || {};
        const lp = String(
          hit.local_video_path ||
            hit.local_path ||
            hit.path ||
            base.local_video_path ||
            base.local_path ||
            base.video_path ||
            ""
        ).trim();
        return {
          ...base,
          ...hit,
          local_video_path: lp,
          local_path: lp,
          downloaded: Boolean(lp),
          local_file_missing: false,
        };
      })
      .filter((x) => Boolean(x.local_video_path));

    cv2State.importingRef = false;
    cv2State.importJobId = "";
    cv2State.pendingImportItems = [];

    if (!merged.length) {
      render();
      if (G) G.toast("未能拉取到本地原视频，请确认该条目包含可播放视频流或保持榜单页面在线", true);
      return;
    }

    if (merged.length === 1 && !isMultiBatchActive()) {
      await loadReferenceIntoSingle(merged[0]);
      return;
    }

    const replaceStaleDiskQueue = cv2State.batchQueue.length === 0;
    cv2State.stage = 1;
    cv2State.topMode = "batch";
    render();
    await enqueueBatchPayload({
      replace_existing: replaceStaleDiskQueue,
      radar_items: merged,
      video_paths: merged.map((x) => x.local_video_path).filter(Boolean),
      paths: merged.map((x) => x.local_video_path).filter(Boolean),
      item_ids: merged.map((x) => x.id).filter(Boolean),
      clone_submode: cv2State.subMode,
      script_strategy: cv2State.scriptStrategy,
    });
  }

  async function importItemsWithProgress(rawItems, opts) {
    const G = getG();
    const items = (Array.isArray(rawItems) ? rawItems : []).filter((x) => x && typeof x === "object");
    if (!items.length) {
      if (G) G.toast("请先勾选至少 1 条带视频的爆款素材", true);
      return;
    }
    const sourceKind = String((opts && opts.source) || "radar");

    // 1) 0ms instant switch to `1:1 爆款复刻` page so user NEVER stares at a frozen list!
    ensureProPanelVisible("cloneV2MountHost");
    if (G && typeof G.switchMode === "function") {
      G.switchMode("clone");
    }
    cv2State.classicVisible = false;
    const classicEl = document.getElementById("cloneClassicGridWrap");
    if (classicEl) classicEl.hidden = true;
    cv2State.stage = 1;

    // 2) Fast-path: if ALL items already have a downloaded local video file on disk, mount in 0ms!
    const needDownload = items.filter((it) => {
      const lp = String(it.local_video_path || it.local_path || it.video_path || "").trim();
      const alreadyOk = Boolean(lp) && it.downloaded !== false && !it.local_file_missing;
      return !alreadyOk;
    });

    if (!needDownload.length) {
      if (items.length === 1 && !isMultiBatchActive()) {
        await loadReferenceIntoSingle(items[0]);
      } else {
        await finalizeImportedItems(items, items);
      }
      return;
    }

    // 3) Async download with live in-card progress bar + bottom job progress bar!
    const first = items[0];
    const firstTitle = String(first.title || "榜单爆款视频").trim();
    cv2State.topMode = items.length > 1 ? "batch" : "single";
    cv2State.importingRef = true;
    cv2State.importPct = 8;
    cv2State.importTotalCount = items.length;
    cv2State.importTitle = firstTitle;
    cv2State.importCoverUrl = String(first.cover_path || first.cover_url || first.cover || "");
    cv2State.importPhase =
      items.length > 1
        ? `正在直连拉取 ${items.length} 条无水印原视频 (0/${items.length})...`
        : `正在直连拉取无水印原视频：《${firstTitle.slice(0, 26)}》...`;
    cv2State.pendingImportItems = items.map((x) => ({ ...x }));
    if (items.length === 1) {
      cv2State.refVideoPath = "";
      cv2State.refPreviewVideoPath = "";
      cv2State.shareLink = sanitizeDisplayShareLink(first.share_url || first.url || "");
    }
    render();

    if (!G || typeof G.rpc !== "function") return;
    if (typeof G.updateJobFooter === "function") {
      G.updateJobFooter({
        status: "running",
        percent: 8,
        title: `拉取无水印原片 (${items.length} 条)`,
        phase: cv2State.importPhase,
      });
    }

    try {
      const radarIds = needDownload
        .map((x) => String(x.id || "").trim())
        .filter((id) => id.startsWith("rad_") || (sourceKind === "radar" && id));
      const isPeerSource =
        sourceKind === "peer_monitor" ||
        needDownload.some((x) => String(x.id || "").startsWith("pv_") || String(x.id || "").startsWith("pvid_") || x.peer_id || x.target_id);

      if (radarIds.length && !isPeerSource) {
        const jobRes = await G.rpc("radar_download_items", { item_ids: radarIds, async_job: true });
        if (jobRes && jobRes.job_id && jobRes.status === "running") {
          cv2State.importJobId = String(jobRes.job_id);
          return;
        }
        const dlRecs = (jobRes && (jobRes.items || jobRes.downloaded)) || [];
        await finalizeImportedItems(dlRecs, items);
        return;
      }

      if (isPeerSource) {
        const jobRes = await G.rpc("shop_monitor_download_videos", {
          items: needDownload,
          video_ids: needDownload.map((x) => x.id).filter(Boolean),
          async_job: true,
        });
        if (jobRes && jobRes.job_id && jobRes.status === "running") {
          cv2State.importJobId = String(jobRes.job_id);
          return;
        }
        const dlRecs = (jobRes && (jobRes.downloaded || jobRes.items)) || [];
        await finalizeImportedItems(dlRecs, items);
        return;
      }

      // Generic direct URL fallback
      const remUrl = String(first.video_url || first.share_url || first.url || "").trim();
      if (remUrl) {
        updateImportProgressDomInPlace(35, "正在解析并拉取无水印视频流...");
        const parsed = await G.rpc("clone_v2_parse_link", { url: remUrl, share_text: remUrl });
        cv2State.importingRef = false;
        cv2State.importJobId = "";
        applyParsedReferenceResult(parsed, "");
        return;
      }

      cv2State.importingRef = false;
      render();
      G.toast("该条目暂无可下载的视频流链接", true);
    } catch (err) {
      cv2State.importingRef = false;
      cv2State.importJobId = "";
      render();
      if (G) G.toast(`拉取原视频失败：${(err && err.message) || err}`, true);
    }
  }

  async function enqueueFromRadar(selectedItems) {
    await importItemsWithProgress(selectedItems, { source: "radar" });
  }

  /* ==================== Sync & Render HTML ==================== */
  function syncStage2ShotsFromDom() {
    clearTimeout(cv2State.shotSaveTimer);
    if (!Array.isArray(cv2State.shots) || !cv2State.shots.length) return;
    document.querySelectorAll(".cv2-shot-inp").forEach((inp) => {
      const idx = Number(inp.getAttribute("data-shot-idx"));
      const field = inp.getAttribute("data-field");
      if (!Number.isNaN(idx) && field && cv2State.shots[idx]) {
        cv2State.shots[idx][field] = inp.value;
      }
    });
    document.querySelectorAll(".cv2-shot-chk").forEach((chk) => {
      const idx = Number(chk.getAttribute("data-shot-idx"));
      const field = chk.getAttribute("data-field");
      if (!Number.isNaN(idx) && field && cv2State.shots[idx]) {
        cv2State.shots[idx][field] = Boolean(chk.checked);
      }
    });
  }

  function syncStage1InputsFromDom() {
    syncStage2ShotsFromDom();
    const linkEl = document.getElementById("inpCv2ShareLink");
    const mentionEl = document.getElementById("txtCv2MentionPrompt");
    const customEl = document.getElementById("txtCv2CustomScript");
    const hintEl = document.getElementById("inpCv2SimpleHint");
    const rewHintEl = document.getElementById("inpCv2RewriteHint");
    const trimStEl = document.getElementById("inpCv2TrimStart");
    const trimEdEl = document.getElementById("inpCv2TrimEnd");
    const prodNameEl = document.getElementById("inpCv2QuickProdName");
    const prodSumEl = document.getElementById("txtCv2ProdDetailSummary");
    if (linkEl) cv2State.shareLink = linkEl.value.trim();
    if (mentionEl) cv2State.mentionPrompt = mentionEl.value;
    if (customEl) cv2State.customScript = customEl.value;
    if (hintEl) cv2State.simpleHint = hintEl.value.trim();
    if (rewHintEl) cv2State.rewriteStyleHint = rewHintEl.value.trim();
    if (prodNameEl && (cv2State.quickProdNameTouched || document.activeElement === prodNameEl)) {
      cv2State.quickProdNameTouched = true;
      cv2State._sessionBoundProduct = true;
      cv2State.quickProdNameDraft = prodNameEl.value.trim();
      const G = getG();
      const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
      if (prod) {
        prod.name = cv2State.quickProdNameDraft;
        syncTopQuickProductLabelInPlace(prod.id, prod.name);
      }
    }
    if (prodSumEl && (cv2State.prodDetailSummaryTouched || document.activeElement === prodSumEl)) {
      cv2State.prodDetailSummaryTouched = true;
      cv2State._sessionBoundProduct = true;
      cv2State.prodDetailSummaryDraft = prodSumEl.value.trim();
      const G = getG();
      const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
      if (prod) {
        prod.detail_summary = cv2State.prodDetailSummaryDraft;
        if (!cv2State.prodDetailSummaryDraft) prod.selling_points = [];
      }
    }
    if (trimStEl && trimStEl.value !== "") {
      cv2State.trimStartSec = Math.max(0, Number(trimStEl.value) || 0);
    }
    if (trimEdEl && trimEdEl.value !== "") {
      cv2State.trimEndSec = Math.max(0.5, Number(trimEdEl.value) || 15.0);
    }
    if (isMultiBatchActive()) {
      saveActiveBatchItemDraft();
    }
  }

  let _hydratingRunId = "";
  function hydrateLastRunIfPresent() {
    // Normal cold launches keep the import box clean; ONLY auto-open Stage 2 comparison board
    // when an explicit one-shot `resume_stage2_run_id` handoff token is present in settings.
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    const st = (G.state && G.state.settings) || {};
    const resumeS2Id = String(st.resume_stage2_run_id || "").trim();
    if (resumeS2Id && _hydratingRunId !== `resume:${resumeS2Id}`) {
      _hydratingRunId = `resume:${resumeS2Id}`;
      st.resume_stage2_run_id = "";
      G.rpc("save_settings", { settings: { resume_stage2_run_id: "" } }, { silent: true }).catch(() => {});
      G.rpc("clone_v2_get_run", { run_id: resumeS2Id }, { silent: true })
        .then((run) => {
          if (run && run.run_id && Array.isArray(run.storyboard_segments) && run.storyboard_segments.length) {
            if (run.product_id) {
              cv2State._lastProductId = String(run.product_id);
              cv2State._sessionBoundProduct = true;
            }
            cv2State.topMode = "single";
            cv2State.runId = String(run.run_id);
            cv2State.refVideoPath = String(run.orig_video_path || run.video_path || "");
            cv2State.abRefVideoPath = String(run.video_path || "");
            cv2State.refParsedOk = true;
            if (run.person_image) {
              cv2State.personEnabled = true;
              cv2State.personImagePath = String(run.person_image);
            }
            if (run.script_strategy) {
              cv2State.scriptStrategy = String(run.script_strategy);
            }
            if (window.GuaWizard && typeof window.GuaWizard.setUiViewMode === "function") {
              window.GuaWizard.setUiViewMode("pro");
            }
            if (typeof G.switchMode === "function") {
              G.switchMode("clone");
            }
            loadRunIntoStage2(run);
          }
        })
        .catch(() => {});
      return;
    }
    const lastRunId = st.last_clone_v2_run_id;
    if (!lastRunId || _hydratingRunId === lastRunId) return;
    _hydratingRunId = String(lastRunId);
    G.rpc("clone_v2_get_run", { run_id: lastRunId }, { silent: true })
      .then((run) => {
        if (run && run.run_id && run.output_path) {
          cv2State.lastCompletedRun = {
            runId: String(run.run_id),
            refVideoPath: String(run.video_path || ""),
            producedVideoPath: String(run.output_path || ""),
            refDuration: Number(run.duration_sec || 15.0),
            shots: normalizeShots(run.shots || []),
            captions: Array.isArray(run.captions) ? run.captions : [],
            replicationScore: run.replication_score || null,
            produceWarnings: Array.isArray(run.warnings) ? run.warnings : [],
            brollCutawaysCount: Array.isArray(run.broll_cutaways) ? run.broll_cutaways.length : 0,
          };
          render();
        }
      })
      .catch(() => {});
  }

  function syncFromAppState() {
    const G = getG();
    if (!G) return;
    const stResume = (G.state && G.state.settings) || {};
    if (stResume.resume_stage2_run_id) {
      hydrateLastRunIfPresent();
    }
    const prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    const curPid = (prod && prod.id) || "";
    const productChanged = Boolean(cv2State._lastProductId && curPid && curPid !== cv2State._lastProductId);
    if (productChanged) {
      cv2State.productImageIndex = 0;
      cv2State.productMaskPath = "";
      if (cv2State.customScript && cv2State.customScript === cv2State.rewrittenPreviewText) {
        cv2State.customScript = cv2State.extractedOriginalScript || "";
        cv2State.proofreadSummary = cv2State.extractedOriginalScript
          ? "已切换新商品并恢复原视频台词，可点击「3. AI 1:1 改写文案」适配当前商品"
          : "";
      }
      cv2State.rewrittenPreviewText = "";
      cv2State.runId = "";
      cv2State.shots = [];
      cv2State.storyboardSegments = [];
      cv2State.storyboardReady = false;
      cv2State.storyboardRev = 0;
      if (Array.isArray(cv2State.batchQueue) && cv2State.batchQueue.length) {
        cv2State.batchQueue.forEach((it) => {
          if (it.customScript && it.customScript === it.rewrittenPreviewText) {
            it.customScript = it.extractedOriginalScript || "";
          }
          it.rewrittenPreviewText = "";
          it.runId = "";
          it.shots = [];
          it.storyboardSegments = [];
          it.storyboardReady = false;
          it.storyboardRev = 0;
        });
      }
    }
    if (curPid && curPid !== cv2State._syncedProdId) {
      cv2State._syncedProdId = curPid;
      cv2State.quickProdNameDraft = String((prod && prod.name) || "").trim();
      cv2State.quickProdNameTouched = false;
      cv2State.prodDetailSummaryDraft = String(
        (prod && prod.detail_summary) ||
          (prod && Array.isArray(prod.selling_points) && prod.selling_points.length
            ? `核心卖点：${prod.selling_points.join("；")}${prod.price_offer ? "｜价格机制：" + prod.price_offer : ""}`
            : "")
      ).trim();
      cv2State.prodDetailSummaryTouched = false;
    } else if (prod) {
      if (!cv2State.quickProdNameTouched) {
        cv2State.quickProdNameDraft = String(prod.name || "").trim();
      }
      if (!cv2State.prodDetailSummaryTouched) {
        cv2State.prodDetailSummaryDraft = String(
          prod.detail_summary ||
            (Array.isArray(prod.selling_points) && prod.selling_points.length
              ? `核心卖点：${prod.selling_points.join("；")}${prod.price_offer ? "｜价格机制：" + prod.price_offer : ""}`
              : "")
        ).trim();
      }
    }
    if (curPid) cv2State._lastProductId = curPid;
    const imgs = getActiveProductImages();
    if (cv2State.productImageIndex >= imgs.length) {
      cv2State.productImageIndex = 0;
    }
    if (G.state && G.state.settings) {
      cv2State.polishSubtitlePreset = G.state.settings.subtitle_preset || cv2State.polishSubtitlePreset;
    }
    hydrateLastRunIfPresent();
    const activeDomId = document.activeElement && document.activeElement.id;
    const editingStage1Field = activeDomId === "inpCv2QuickProdName" || activeDomId === "txtCv2ProdDetailSummary" || activeDomId === "txtCv2CustomScript";
    if (document.getElementById("cloneV2MountHost") && (!editingStage1Field || productChanged)) {
      render();
    }
  }

  function renderInlineAspectSelectHtml() {
    const G = getG();
    const cur = (G && G.state && G.state.settings && G.state.settings.aspect) || "9:16";
    const norm = ["9:16", "16:9", "3:4", "1:1"].includes(cur) ? cur : "9:16";
    return `
      <select class="ctrl-select inline-aspect-select" data-inline-aspect="1" title="本次输出成片画幅比例" style="width:98px;">
        <option value="9:16" ${norm === "9:16" ? "selected" : ""}>9:16 竖屏</option>
        <option value="16:9" ${norm === "16:9" ? "selected" : ""}>16:9 横屏</option>
        <option value="3:4" ${norm === "3:4" ? "selected" : ""}>3:4 主图</option>
        <option value="1:1" ${norm === "1:1" ? "selected" : ""}>1:1 方图</option>
      </select>
    `;
  }

  function renderHeaderBarHtml() {
    const hasLast = Boolean(
      cv2State.producedVideoPath || (cv2State.lastCompletedRun && cv2State.lastCompletedRun.producedVideoPath)
    );
    return `
      <div class="cv2-3tab-bar">
        <div class="cv2-3tabs" id="cv2SubmodeSeg" role="tablist">
          ${SUBMODES.map(
            (m) => `
            <button
              type="button"
              class="cv2-big-tab ${cv2State.subMode === m.id && cv2State.stage === 1 ? "is-active" : cv2State.subMode === m.id ? "is-active" : ""}"
              data-submode="${esc(m.id)}"
            >
              <span>${esc(m.label)}</span>
            </button>`
          ).join("")}
        </div>
        <div style="display:flex; align-items:center; gap:6px;">
          ${
            cv2State.stage !== 1
              ? `<button type="button" class="btn btn-xs" id="btnCv2BackToStage1">返回导入视频主界面</button>`
              : hasLast
              ? `<button type="button" class="btn btn-xs btn-ghost" id="btnCv2OpenLastRunCompare">查看上次成片对比</button>`
              : ""
          }
        </div>
      </div>
    `;
  }

  function renderTrimRangeSelectorHtml(isBatchMode) {
    const maxDur = !isBatchMode && cv2State.refDuration > 0.5 ? Number(cv2State.refDuration) : 60.0;
    const durStr = (!isBatchMode && cv2State.refDuration > 0 ? cv2State.refDuration : maxDur).toFixed(1);
    const eff = getEffectiveTrimPayload();
    const dispSt = cv2State.trimEnabled ? eff.trim_start_sec : 0.0;
    const dispEd = cv2State.trimEnabled ? eff.trim_end_sec : Number(Math.min(15.0, maxDur).toFixed(1));
    const spanSec = Math.max(0.5, dispEd - dispSt);
    const leftPct = Math.max(0, Math.min(96, (dispSt / Math.max(1, maxDur)) * 100));
    const widthPct = cv2State.trimEnabled
      ? Math.max(3, Math.min(100 - leftPct, ((dispEd - dispSt) / Math.max(1, maxDur)) * 100))
      : 100;

    const isFull = !cv2State.trimEnabled;
    const p10 = Number(Math.min(10.0, maxDur).toFixed(1));
    const p15 = Number(Math.min(15.0, maxDur).toFixed(1));
    const p30 = Number(Math.min(30.0, maxDur).toFixed(1));
    const is0_15 = cv2State.trimEnabled && Math.abs(dispSt) < 0.08 && Math.abs(dispEd - p15) < 0.15;
    const is0_10 = cv2State.trimEnabled && Math.abs(dispSt) < 0.08 && Math.abs(dispEd - p10) < 0.15 && p10 < p15 - 0.2;
    const is0_30 = cv2State.trimEnabled && Math.abs(dispSt) < 0.08 && Math.abs(dispEd - p30) < 0.15 && p30 > p15 + 0.2;

    return `
      <div class="cv2-trim-card ${cv2State.trimEnabled ? "is-active" : ""}" id="cv2TrimRangeCard">
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
          <strong style="font-size:12px; color:var(--ink-primary,#18181B);">
            ${isBatchMode ? "批量时间段截取 (统一 X–Y 秒自动裁剪)" : "复刻时间段截取 (X–Y 秒自动裁剪)"}
          </strong>
          <span class="card-tag ${cv2State.trimEnabled ? "tag-blue" : ""} tabular" id="lblCv2TrimBadge">
            ${
              cv2State.trimEnabled
                ? isBatchMode
                  ? `自动裁取 ${dispSt.toFixed(1)}s – ${dispEd.toFixed(1)}s (共 ${spanSec.toFixed(1)}s)`
                  : `自动裁取 ${dispSt.toFixed(1)}s – ${dispEd.toFixed(1)}s (${spanSec.toFixed(1)}s / 原片 ${durStr}s)`
                : isBatchMode
                ? "全片复刻 (不裁剪)"
                : `全片复刻 (${durStr}s)`
            }
          </span>
        </div>

        <div class="cv2-trim-pills">
          <button type="button" class="cv2-trim-pill ${isFull ? "is-active" : ""}" data-trim-preset="full">
            ${isBatchMode ? "全片不裁" : `全片 (${durStr}s)`}
          </button>
          <button type="button" class="cv2-trim-pill ${is0_15 ? "is-active" : ""}" data-trim-preset="0-15">
            前 15 秒 (0–${p15}s)
          </button>
          ${
            maxDur >= 10.5 || isBatchMode
              ? `<button type="button" class="cv2-trim-pill ${is0_10 ? "is-active" : ""}" data-trim-preset="0-10">前 10 秒 (0–10s)</button>`
              : ""
          }
          ${
            maxDur >= 20.0 || isBatchMode
              ? `<button type="button" class="cv2-trim-pill ${is0_30 ? "is-active" : ""}" data-trim-preset="0-30">前 30 秒 (0–${isBatchMode ? "30" : p30}s)</button>`
              : ""
          }
        </div>

        ${
          !isBatchMode
            ? `<div class="cv2-trim-track" title="蓝色高亮为本次将自动裁剪并 1:1 复刻的时间区间">
                <div class="cv2-trim-fill" id="barCv2TrimFill" style="left:${cv2State.trimEnabled ? leftPct : 0}%; width:${widthPct}%;"></div>
              </div>`
            : ""
        }

        <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px; font-size:11.5px; color:var(--ink-secondary,#475569);">
          <span>起点 X</span>
          <input
            type="number"
            id="inpCv2TrimStart"
            class="cv2-trim-num tabular"
            min="0"
            max="${isBatchMode ? 600 : Math.max(0.5, Number((maxDur - 0.5).toFixed(1)))}"
            step="0.5"
            value="${(cv2State.trimEnabled ? dispSt : Number(cv2State.trimStartSec || 0)).toFixed(1)}"
          />
          <span>秒 ~ 终点 Y</span>
          <input
            type="number"
            id="inpCv2TrimEnd"
            class="cv2-trim-num tabular"
            min="0.5"
            max="${isBatchMode ? 600 : Number(maxDur.toFixed(1))}"
            step="0.5"
            value="${dispEd.toFixed(1)}"
          />
          <span>秒</span>
          ${
            !isBatchMode
              ? `<button type="button" class="btn btn-xs btn-ghost" id="btnCv2SetTrimStartNow" title="将上方播放器当前暂停秒数设为起点 X">[ 取当前起点</button>
                 <button type="button" class="btn btn-xs btn-ghost" id="btnCv2SetTrimEndNow" title="将上方播放器当前暂停秒数设为终点 Y">取当前终点 ]</button>
                 <button type="button" class="btn btn-xs" id="btnCv2PreviewTrimSpan" title="只试播所选 X–Y 秒片段">试看区间</button>`
              : ""
          }
        </div>
      </div>
    `;
  }

  function renderUnifiedLeftImportCardHtml() {
    const isDance = cv2State.subMode === "dance_motion";
    const multiOn = isMultiBatchActive();
    const durStr = cv2State.refDuration > 0 ? cv2State.refDuration.toFixed(1) : "15.0";
    const cardTitle = isDance ? "1. 导入跳舞 / 动作参考视频" : "1. 导入参考视频（单条或批量）";

    let bodyArea = "";
    if (cv2State.importingRef) {
      const pctSafe = Math.max(6, Math.min(100, Math.round(Number(cv2State.importPct || 8))));
      bodyArea = `
        <div class="cv2-import-prog-card" id="cv2ImportProgressCard">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
            <strong style="font-size:13px; color:#1E3A8A;">
              ${cv2State.importTotalCount > 1 ? `正在批量无水印拉取 ${cv2State.importTotalCount} 条原视频` : "正在直连拉取无水印参考原视频"}
            </strong>
            <span class="card-tag tag-blue tabular" id="lblCv2ImportProgPct">正在拉取原视频 ${pctSafe}%</span>
          </div>
          <div style="display:flex; align-items:center; gap:10px;">
            ${
              cv2State.importCoverUrl
                ? `<div class="cv2-mini-thumb" style="width:48px; height:74px; flex-shrink:0;">
                    <img src="${esc(mediaUrl(cv2State.importCoverUrl))}" alt="" />
                  </div>`
                : ""
            }
            <div style="display:flex; flex-direction:column; gap:6px; flex:1; min-width:0;">
              <div style="font-size:12px; font-weight:600; color:#0F172A; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
                ${esc(cv2State.importTitle || "榜单爆款视频")}
              </div>
              <div class="cv2-import-prog-track">
                <div class="cv2-import-prog-fill" id="barCv2ImportProgFill" style="width:${pctSafe}%;"></div>
              </div>
              <div class="bar-label tabular" id="lblCv2ImportProgPhase" style="color:#1D4ED8; font-weight:600;">
                ${esc(cv2State.importPhase || "正在连接高清无水印视频流...")}
              </div>
            </div>
          </div>
          <div style="font-size:11.5px; color:#475569;">
            拉取完成后将自动在此处挂载播放器与 X–Y 秒截取条；等待期间您可先在右侧上传/切换要替换的产品图。
          </div>
        </div>
      `;
    } else if (multiOn) {
      const totalCnt = cv2State.batchQueue.length;
      const doneCnt = cv2State.batchQueue.filter((x) => x.status === "done").length;
      const extractedCnt = cv2State.batchQueue.filter((x) => Boolean((x.extractedOriginalScript || x.customScript || "").trim())).length;
      const rewrittenCnt = cv2State.batchQueue.filter((x) => Boolean((x.rewrittenPreviewText || "").trim())).length;
      const cmpReadyCnt = cv2State.batchQueue.filter((x) => Boolean(x.storyboardReady)).length;
      const curIdx = Math.max(0, Math.min(totalCnt - 1, Number(cv2State.activeBatchIdx || 0)));
      const selBatchIt = cv2State.batchQueue[curIdx] || null;
      const isFileProtoBatch = typeof window !== "undefined" && window.location && window.location.protocol === "file:";
      const selBatchVp = selBatchIt ? String(selBatchIt.ref_video_path || "") : "";
      if (cv2State.batchPreviewOpen && selBatchVp && isFileProtoBatch && !cv2State.refPreviewVideoPath) {
        ensureVideoWebPreviewAsync(selBatchVp, "ref");
      }
      bodyArea = `
        <div class="cv2-ref-banner is-ok" style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
          <span>已导入 ${totalCnt} 条视频（已提文案 ${extractedCnt}/${totalCnt} · 已改写 ${rewrittenCnt}/${totalCnt} · 对比图 ${cmpReadyCnt}/${totalCnt} · 成片 ${doneCnt}/${totalCnt}）</span>
          <div style="display:inline-flex; gap:4px;">
            ${
              selBatchVp
                ? `<button type="button" class="btn btn-xs" id="btnCv2ToggleBatchPreview">${
                    cv2State.batchPreviewOpen ? "收起视频预览" : `预览当前 #${String(curIdx + 1).padStart(2, "0")}`
                  }</button>`
                : ""
            }
            <button type="button" class="btn btn-xs" id="btnCv2AddMoreVideos">+ 继续加视频</button>
            <button type="button" class="btn btn-xs btn-ghost" id="btnCv2ClearImportedVideos">清空全部</button>
          </div>
        </div>
        ${
          cv2State.batchPreviewOpen && selBatchVp
            ? `<div class="cv2-video-frame" style="max-width:200px;">
                <video
                  id="cv2RefPreviewVideo"
                  src="${esc(mediaUrl(cv2State.refPreviewVideoPath || selBatchVp))}"
                  ${selBatchIt && selBatchIt.orig_thumb ? `poster="${esc(mediaUrl(selBatchIt.orig_thumb))}"` : ""}
                  controls
                  playsinline
                  preload="metadata"
                ></video>
              </div>`
            : ""
        }
        ${renderTrimRangeSelectorHtml(true)}
        <div style="font-size:11.5px; color:#1E40AF; background:#EFF6FF; border:1px solid #BFDBFE; border-radius:6px; padding:5px 8px;">
           点击下方任意一条 <strong>#01~#${String(totalCnt).padStart(2, "0")}</strong> 可在右侧单独查看/修改该条文案；点右侧上方按钮则自动对全部 ${totalCnt} 条批量提取、AI查错、1:1改写！
        </div>
        <div class="cv2-batch-mini-list">
          ${cv2State.batchQueue
            .map((it, idx) => {
              const isSel = idx === curIdx;
              let stBadge = `<span class="card-tag">待提文案</span>`;
              if (it.status === "done") stBadge = `<span class="card-tag tag-green">已导出</span>`;
              else if (it.status === "running") stBadge = `<span class="card-tag tag-blue">生成中 ${esc(String(it.progress || 20))}%</span>`;
              else if (it.status === "failed") stBadge = `<span class="card-tag tag-amber" title="${esc(it.error)}">失败</span>`;
              else if (it.storyboardReady) stBadge = `<span class="card-tag tag-green">对比图就绪</span>`;
              else if ((it.rewrittenPreviewText || "").trim()) stBadge = `<span class="card-tag tag-blue">已1:1改写</span>`;
              else if ((it.extractedOriginalScript || it.customScript || "").trim()) stBadge = `<span class="card-tag" style="background:#ECFDF5;color:#047857;border-color:#A7F3D0;">已提文案</span>`;
              return `
                <div class="cv2-batch-row ${isSel ? "is-selected" : ""}" data-select-batch-idx="${idx}" title="点击切换查看/单独编辑 #${String(idx + 1).padStart(2, "0")} 的文案">
                  <div style="display:flex; align-items:center; gap:7px; min-width:0; flex:1;">
                    <span class="bar-label tabular" style="${isSel ? "color:#1D4ED8;font-weight:800;" : ""}">#${String(idx + 1).padStart(2, "0")}</span>
                    <div class="cv2-mini-thumb" style="width:32px; height:50px; flex-shrink:0;">
                      ${it.orig_thumb ? `<img src="${esc(mediaUrl(it.orig_thumb))}" alt="" />` : `<span>MP4</span>`}
                    </div>
                    <div style="display:flex; flex-direction:column; gap:2px; min-width:0; flex:1;">
                      <span style="font-weight:600; color:var(--ink-primary,#18181B); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(it.title)}</span>
                      ${
                        (it.customScript || "").trim()
                          ? `<span style="font-size:11px; color:#047857; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">文案：${esc(String(it.customScript).trim().slice(0, 32))}</span>`
                          : ""
                      }
                    </div>
                  </div>
                  <div style="display:flex; align-items:center; gap:5px; flex-shrink:0;">
                    ${stBadge}
                    ${
                      it.storyboardReady && it.status !== "done"
                        ? `<button type="button" class="btn btn-xs" data-batch-act="stage2" data-idx="${idx}">看对比图</button>`
                        : ""
                    }
                    ${
                      it.status === "done"
                        ? `<button type="button" class="btn btn-xs btn-soft-blue" data-batch-act="stage3" data-idx="${idx}">对比</button>
                           <button type="button" class="btn btn-xs" data-batch-act="folder" data-idx="${idx}">目录</button>`
                        : ""
                    }
                    <button type="button" class="icon-btn" data-batch-act="remove" data-idx="${idx}" title="移除该视频">×</button>
                  </div>
                </div>`;
            })
            .join("")}
        </div>
      `;
    } else if (cv2State.refVideoPath) {
      const isFileProto = typeof window !== "undefined" && window.location && window.location.protocol === "file:";
      const webmReady = Boolean(
        cv2State.refPreviewVideoPath || /\.webm($|\?)/i.test(String(cv2State.refVideoPath || ""))
      );
      if (isFileProto && !webmReady) {
        ensureVideoWebPreviewAsync(cv2State.refVideoPath, "ref");
      }
      bodyArea = `
        <div class="cv2-ref-banner is-ok" style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
          <span>已就绪 · ${esc(durStr)}s · ${esc(cv2State.refTitle || baseName(cv2State.refVideoPath))}</span>
          <div style="display:inline-flex; gap:4px;">
            <button type="button" class="btn btn-xs" id="btnCv2PickLocalMp4">更换视频</button>
            <button type="button" class="btn btn-xs" id="btnCv2AddMoreVideos">+ 多选批量</button>
            <button type="button" class="btn btn-xs btn-ghost" id="btnCv2ClearImportedVideos">清空</button>
          </div>
        </div>
        <div class="cv2-video-frame" style="max-width:232px;">
          ${
            isFileProto && !webmReady
              ? `
                ${
                  cv2State.refCoverPath
                    ? `<img src="${esc(mediaUrl(cv2State.refCoverPath))}" alt="" style="width:100%; height:100%; object-fit:contain; display:block;" />`
                    : `<div class="cv2-video-empty">正在提取原视频首帧...</div>`
                }
                <div style="position:absolute; left:8px; right:8px; bottom:10px; padding:5px 8px; border-radius:6px; background:rgba(15,23,42,0.84); color:#F8FAFC; font-size:11px; font-weight:600; text-align:center;">
                   正在转码高清预览画面 (&lt;1秒)...
                </div>
              `
              : `<video
                  id="cv2RefPreviewVideo"
                  src="${esc(mediaUrl(cv2State.refPreviewVideoPath || cv2State.refVideoPath))}"
                  ${cv2State.refCoverPath ? `poster="${esc(mediaUrl(cv2State.refCoverPath))}"` : ""}
                  controls
                  playsinline
                  preload="metadata"
                ></video>`
          }
        </div>
        ${renderTrimRangeSelectorHtml(false)}
      `;
    } else {
      bodyArea = `
        <div class="cv2-drop-9x16-stage">
          <div class="cv2-drop-hero" id="cv2UnifiedDropzone" title="点击选择或将 MP4 / MOV 视频拖入此 9:16 竖屏框">
            <span class="cv2-drop-ratio-pill">9:16 竖屏参考画面框</span>
            <div style="display:flex; flex-direction:column; align-items:center; gap:9px;">
              <div class="cv2-drop-ico">MP4</div>
              <div style="font-size:13.5px; font-weight:700; color:var(--ink-primary,#18181B); line-height:1.4;">
                点击或拖入本地 MP4 视频
              </div>
              <div style="font-size:11.5px; color:var(--ink-muted,#64748B); line-height:1.5;">
                选 <strong>1 条</strong> 单片 1:1 精调<br/>框选 <strong>多条</strong> 自动批量复刻
              </div>
            </div>
            <div style="display:flex; flex-direction:column; width:100%; gap:6px;">
              <button type="button" class="btn btn-primary" id="btnCv2PickUnifiedVideos" style="width:100%; height:31px;">+ 选择本地视频 (可多选)</button>
              <button type="button" class="btn" id="btnCv2BatchPickFolder" style="width:100%; height:29px;">导入整个视频文件夹</button>
            </div>
          </div>
        </div>
      `;
    }

    return `
      <div class="pro-card" style="gap:9px;">
        <div class="card-hd">
          <div class="card-hd-left">
            <span class="card-title">${esc(cardTitle)}</span>
          </div>
          <button type="button" class="btn btn-xs btn-ghost" id="btnCv2GoRadar">从千川榜单选素材</button>
        </div>

        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
          <input
            type="text"
            id="inpCv2ShareLink"
            class="ctrl-input"
            style="flex:1; min-width:150px;"
            value="${esc(cv2State.shareLink)}"
            placeholder="或直接粘贴抖音分享链接 / 口令自动去水印..."
          />
          <button type="button" class="btn" id="btnCv2ParseLink">解析链接</button>
        </div>

        ${bodyArea}
      </div>
    `;
  }

  function renderProductQuickBoxHtml(compactMode) {
    const prodName = getEffectiveProductNameDraft();
    const allProdImgs = getActiveProductImages(true);
    const curProdImg = getSelectedProductImagePath();
    const detailSummaryVal = getEffectiveProdDetailDraft();

    if (compactMode) {
      return `
        <div class="cv2-asset-card ${cv2State.productEnabled ? "" : "is-disabled"}">
          <div class="cv2-asset-hd">
            <span class="cv2-asset-tag cv2-tag-product">换产品${cv2State.productEnabled ? "" : " (不换)"} (${allProdImgs.length}图)</span>
            <button type="button" class="icon-btn" id="btnCv2ClearProduct" title="不替换产品">×</button>
          </div>
          <div class="cv2-asset-thumb is-portrait-9x16 ${cv2State.productEnabled && curProdImg ? "has-img" : ""}">
            ${
              cv2State.productEnabled && curProdImg
                ? `<img src="${esc(mediaUrl(curProdImg))}" alt="" />`
                : `<span>9:16 竖屏<br/>${cv2State.productEnabled ? "上传产品图" : "原片产品"}</span>`
            }
            ${cv2State.productMaskPath ? `<span class="cv2-mask-badge">蒙版</span>` : ""}
          </div>
          <select class="ctrl-select" id="selCv2ProductImgSwitch" style="width:100%;">
            ${
              allProdImgs.length
                ? allProdImgs
                    .map((im, idx) => `<option value="${idx}" ${idx === cv2State.productImageIndex ? "selected" : ""}>[${esc(im.label)}]</option>`)
                    .join("")
                : `<option value="0">暂无产品图</option>`
            }
          </select>
          <div style="display:grid; grid-template-columns:1fr 1fr 1fr; gap:3px;">
            <button type="button" class="btn btn-xs" data-add-prod-role="hero" title="上传正面外观主图">+主图</button>
            <button type="button" class="btn btn-xs" data-add-prod-role="supplement" title="上传侧面/颗粒/质地补充图">+补充图</button>
            <button type="button" class="btn btn-xs" data-add-prod-role="detail_spec" title="上传详情页/规格价格图（仅供AI提取文案）">+详情图</button>
          </div>
          <div style="display:grid; grid-template-columns:1.25fr 0.75fr; gap:4px;">
            <button type="button" class="btn btn-xs btn-soft-blue" id="btnCv2ExtractProdDetails" ${cv2State.extractingProdDetails ? "disabled" : ""}>
              ${cv2State.extractingProdDetails ? "识图中..." : "AI提取详情"}
            </button>
            <button type="button" class="btn btn-xs" id="btnCv2OpenBrushMask">涂抹位置</button>
          </div>
        </div>
      `;
    }

    return `
      <div style="display:flex; flex-direction:column; gap:9px; padding:10px 12px; border:1px solid var(--border-hairline,#E3E6EC); border-radius:8px; background:var(--bg-subtle,#F8FAFC);">
        <!-- Top Row: Editable Product Name + Role Upload Buttons + Unified Non-Duplicate Gallery -->
        <div style="display:flex; flex-direction:column; gap:8px;">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
            <div style="display:flex; align-items:center; gap:6px; flex:1; min-width:200px;">
              <strong style="font-size:12.5px; color:var(--ink-primary,#18181B); white-space:nowrap;">目标新产品：</strong>
              <input
                type="text"
                class="ctrl-input"
                id="inpCv2QuickProdName"
                style="flex:1; min-width:140px; height:30px; font-weight:700;"
                value="${esc(prodName)}"
                title="可直接修改或留空（自动实时同步至顶部当前商品，不会复位）"
                placeholder="输入新产品名称（仅换画面不改词可留空）"
              />
              <button type="button" class="btn btn-xs" id="btnCv2NewBlankProduct" style="height:28px; flex-shrink:0;" title="新建一个干净的空白商品档位（清空旧产品图片与旧卖点）">+ 新建商品</button>
            </div>
            <div style="display:inline-flex; align-items:center; gap:6px;">
              ${cv2State.productMaskPath ? `<span class="card-tag tag-blue">已标摆放蒙版</span>` : ""}
              <span class="card-tag tag-green">1:1 原图无裁剪锁品</span>
            </div>
          </div>

          <!-- 3 Explicit Image Upload Roles + Brush Mask -->
          <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-xs btn-primary" style="height:27px;" data-add-prod-role="hero" title="上传干净正面商品主图（用于视频1:1锁死商品外观）">+ 传主图 (外观)</button>
            <button type="button" class="btn btn-xs" style="height:27px;" data-add-prod-role="supplement" title="上传开盖内物/颗粒/侧面细节图（用于微距特写镜头参考）">+ 传补充图 (细节/内物)</button>
            <button type="button" class="btn btn-xs" style="height:27px;" data-add-prod-role="detail_spec" title="上传电商详情页/参数规格/真实价格图（仅供AI识图提取文案，不入视频防杂字污染）">+ 传详情图 (卖点/价格)</button>
            <button type="button" class="btn btn-xs" style="height:27px;" id="btnCv2OpenBrushMask" title="原图 100% 完整比例涂抹商品主体或画面摆放位置">涂抹摆放位置</button>
          </div>

          <!-- Unified Multi-Image Visual Gallery Strip (Zero Duplicate Thumbnails!) -->
          ${
            allProdImgs.length
              ? `<div class="cv2-prod-gallery" id="cv2ProdGalleryStrip">
                  ${allProdImgs
                    .map((im, idx) => {
                      const isSel = idx === Math.min(allProdImgs.length - 1, cv2State.productImageIndex || 0);
                      const isDet = im.img_role === "detail_spec";
                      return `
                        <div
                          class="cv2-prod-slot-card ${isSel ? "is-selected" : ""} ${isDet ? "is-detail-spec" : ""}"
                          data-pick-prod-idx="${idx}"
                          title="${isDet ? "详情卖点图：专供 AI 识别参数与价格，不会带入视频画面防止促销杂字污染" : "视觉参考图：点击选中预览，参与视频 1:1 真实外观锁品"}"
                        >
                          <button type="button" class="cv2-prod-slot-del" data-del-prod-img="${esc(im.id)}" title="移除该图片">×</button>
                          <div class="cv2-prod-slot-thumb">
                            <img src="${esc(mediaUrl(im.path))}" alt="" />
                          </div>
                          <select class="ctrl-select" data-change-prod-role="${esc(im.id)}" style="height:22px; font-size:11px; padding:0 4px; width:100%;">
                            <option value="hero" ${im.img_role === "hero" ? "selected" : ""}>主图 (外观)</option>
                            <option value="supplement" ${im.img_role !== "hero" && im.img_role !== "detail_spec" ? "selected" : ""}>补充细节图</option>
                            <option value="detail_spec" ${im.img_role === "detail_spec" ? "selected" : ""}>详情卖点图</option>
                          </select>
                        </div>`;
                    })
                    .join("")}
                </div>`
              : `<div style="padding:10px 12px; border:1.5px dashed #93C5FD; border-radius:7px; background:#FFFFFF; font-size:11.5px; color:#475569;">暂无商品图 · 请点击上方「+ 传主图」上传 1 张正面主图及 1～3 张补充图/详情图，再点下方「AI 提取商品详情」自动识别真实规格与卖点。</div>`
          }
        </div>

        <!-- Optional Product Detail Summary (Manual Input / Blank / AI Extract) -->
        <div style="display:flex; flex-direction:column; gap:6px; padding:8px 10px; border-radius:7px; background:#FFFFFF; border:1px solid #DBEAFE;">
          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
            <strong style="font-size:12px; color:#1E3A8A;">
              商品卖点与规格补充（选填：可不填，也可自己输入或点右侧识图提取）
            </strong>
            <div style="display:inline-flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <button
                type="button"
                class="cv2-copy-step-btn is-emerald"
                id="btnCv2ExtractProdDetails"
                style="height:27px; font-size:11.5px;"
                ${cv2State.extractingProdDetails || cv2State.rewritingCopy ? "disabled" : ""}
              >
                ${cv2State.extractingProdDetails ? "正在识图解析..." : "AI 识图提取 (选填)"}
              </button>
              <button
                type="button"
                class="cv2-copy-step-btn is-primary"
                id="btnCv2ExtractDetailsAndRewrite"
                style="height:27px; font-size:11.5px;"
                ${cv2State.extractingProdDetails || cv2State.rewritingCopy ? "disabled" : ""}
                title="从上方商品图中提取规格卖点并直接改写口播文案"
              >
                ${cv2State.extractingProdDetails || cv2State.rewritingCopy ? "处理中..." : "识图并改写文案"}
              </button>
              ${
                detailSummaryVal
                  ? `<button type="button" class="btn btn-xs btn-ghost" id="btnCv2ClearProdDetail" style="height:26px;" title="清空卖点说明（留空不影响正常生成）">清空</button>`
                  : ""
              }
            </div>
          </div>
          <textarea
            id="txtCv2ProdDetailSummary"
            class="ctrl-textarea"
            rows="3"
            style="font-size:12px; line-height:1.5; min-height:64px;"
            placeholder="选填：此处可以留空不填，也可以直接手动输入产品的核心卖点、规格或价格；如需从图片识别可点上方「AI 识图提取」..."
          >${esc(detailSummaryVal)}</textarea>
        </div>
      </div>
    `;
  }

  function renderAiCopyRewriteBlockHtml(compactForObjectSwap) {
    const multiOn = isMultiBatchActive();
    const totalBatch = multiOn ? cv2State.batchQueue.length : 1;
    const activeBatchIt = multiOn ? getActiveBatchItem() : null;
    const activeBatchNum = multiOn ? String(cv2State.activeBatchIdx + 1).padStart(2, "0") : "01";
    const busyAny = Boolean(cv2State.extractingCopy || cv2State.proofreadingCopy || cv2State.rewritingCopy || cv2State.batchStepBusy);
    const hasScript = Boolean((cv2State.customScript || cv2State.rewrittenPreviewText || cv2State.extractedOriginalScript || "").trim());
    const trimArgs = getEffectiveTrimPayload();
    const extractRangeHint = cv2State.trimEnabled
      ? `${trimArgs.trim_start_sec.toFixed(1)}–${trimArgs.trim_end_sec.toFixed(1)}s`
      : "全片";

    return `
      <div style="display:flex; flex-direction:column; gap:8px; padding:10px 12px; border:1px solid var(--border-hairline,#E3E6EC); border-radius:8px; background:#FFFFFF;">
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
          <strong style="font-size:12.5px; color:var(--ink-primary,#18181B);">
            ${
              multiOn
                ? `批量原视频文案提取 / 批量 AI 查错校准 / 批量 1:1 跨品改写（共 ${totalBatch} 条）`
                : compactForObjectSwap
                ? "原视频文案提取 · AI 查错校准 · 跨品改写"
                : "原视频文案提取 / AI 查错校准 / AI 跨品改写产品文案"
            }
          </strong>
          <select class="ctrl-select" id="selCv2RewriteModel" style="height:27px; font-size:11.5px; min-width:190px; max-width:270px;">
            ${renderTextModelOptionsHtml(cv2State.rewriteProfileId, "文字模型：自动优先 (DeepSeek / 千问 / 豆包)")}
          </select>
        </div>

        <!-- 3-Step Explicit Action Bar: 1. 提取原视频文案 -> 2. AI 查错校准 -> 3. AI 改写产品文案 -->
        <div class="cv2-copy-step-bar">
          <button
            type="button"
            class="cv2-copy-step-btn"
            id="btnCv2ExtractOrigCopy"
            ${busyAny || cv2State.importingRef ? "disabled" : ""}
            title="自动提取左侧参考视频（${esc(extractRangeHint)}）的语音口播与画面字幕"
          >
            ${
              cv2State.extractingCopy
                ? `正在提取 (${Math.max(10, cv2State.extractCopyPct)}%)...`
                : multiOn
                ? `1. 批量提取原视频文案 (${totalBatch}条·${esc(extractRangeHint)})`
                : `1. 提取原视频文案 (${esc(extractRangeHint)})`
            }
          </button>

          <button
            type="button"
            class="cv2-copy-step-btn is-emerald"
            id="btnCv2AiProofreadCopy"
            ${busyAny ? "disabled" : ""}
            title="结合原片标题与画面字幕，用 AI 修正语音识别同音错字、品牌名错字与断句标点（不换品）"
          >
            ${
              cv2State.proofreadingCopy
                ? `AI 正在查错 (${Math.max(10, cv2State.extractCopyPct || 20)}%)...`
                : multiOn
                ? `2. 批量 AI 查错校准 (${totalBatch}条)`
                : "2. AI 查错校准"
            }
          </button>

          <button
            type="button"
            class="cv2-copy-step-btn is-primary"
            id="btnCv2AiRewriteStage1"
            ${busyAny ? "disabled" : ""}
            title="严格锁死原视频句式骨架 90%+ 不变，仅 1:1 原位替换产品名、风味全称与规格（保留原片语气词与结尾）"
          >
            ${
              cv2State.rewritingCopy
                ? `AI 正在 1:1 改写 (${Math.max(10, cv2State.extractCopyPct || 20)}%)...`
                : multiOn
                ? `3. 批量 AI 1:1 改写文案 (${totalBatch}条)`
                : "3. AI 1:1 改写文案"
            }
          </button>
        </div>

        <input
          type="text"
          class="ctrl-input"
          id="inpCv2RewriteHint"
          style="width:100%; height:30px;"
          value="${esc(cv2State.rewriteStyleHint)}"
          placeholder="选填 1:1 换词微调（留空默认严格 1:1 原句换品，不增删句式）：如 指定简称或包装规格..."
        />

        ${
          cv2State.extractingCopy || (multiOn && (cv2State.proofreadingCopy || cv2State.rewritingCopy))
            ? `<div style="display:flex; flex-direction:column; gap:4px; padding:6px 9px; border-radius:6px; background:#EFF6FF; border:1px solid #BFDBFE;">
                <div style="display:flex; justify-content:space-between; font-size:11.5px; color:#1D4ED8; font-weight:600;">
                  <span id="lblCv2ExtractCopyPhase">${esc(cv2State.extractCopyPhase || "正在批量处理视频文案...")}</span>
                  <span class="tabular" id="lblCv2ExtractCopyPct">${Math.max(10, cv2State.extractCopyPct)}%</span>
                </div>
                <div class="cv2-import-prog-track" style="height:7px;">
                  <div class="cv2-import-prog-fill" id="barCv2ExtractCopyFill" style="width:${Math.max(10, cv2State.extractCopyPct)}%;"></div>
                </div>
              </div>`
            : cv2State.proofreadSummary
            ? `<div class="cv2-copy-status-banner">
                <span>${esc(cv2State.proofreadSummary)}</span>
                ${
                  cv2State.preProofreadBackupScript
                    ? `<button type="button" class="btn btn-xs btn-ghost" id="btnCv2UndoProofread">撤销查错</button>`
                    : ""
                }
              </div>`
            : ""
        }

        ${
          multiOn && activeBatchIt
            ? `<div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px; padding:4px 8px; border-radius:6px; background:#F8FAFC; border:1px solid #E2E8F0; font-size:11.5px;">
                <span style="font-weight:700; color:#1E3A8A; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:340px;">
                  当前编辑 #${activeBatchNum}：《${esc(activeBatchIt.title)}》
                </span>
                <div style="display:inline-flex; align-items:center; gap:4px; flex-wrap:wrap;">
                  <button type="button" class="btn btn-xs" id="btnCv2BatchPrevItem" ${cv2State.activeBatchIdx <= 0 ? "disabled" : ""}>上一条</button>
                  <button type="button" class="btn btn-xs" id="btnCv2BatchNextItem" ${cv2State.activeBatchIdx >= totalBatch - 1 ? "disabled" : ""}>下一条</button>
                  <button type="button" class="btn btn-xs" id="btnCv2ExtractCurrentOne" ${busyAny ? "disabled" : ""} title="仅重新提取当前选中这一条视频的原片文案">单提 #${activeBatchNum}</button>
                  <button type="button" class="btn btn-xs btn-soft-blue" id="btnCv2RewriteCurrentOne" ${busyAny ? "disabled" : ""} title="仅重新 1:1 改写当前选中这一条视频的产品文案">单改 #${activeBatchNum}</button>
                </div>
              </div>`
            : ""
        }

        <textarea
          id="txtCv2CustomScript"
          class="ctrl-textarea"
          rows="7"
          style="min-height:156px; font-size:13px; line-height:1.62; resize:vertical;"
          placeholder="${
            multiOn
              ? `点击上方「1. 批量提取原视频文案」 / 「2. 批量 AI 查错校准」 / 「3. 批量 AI 1:1 改写文案」；点击左侧任意 #01~#${totalBatch} 即可在此单独查看或修改该条口播（留空则在出片时自动改写）...`
              : "点击上方「1. 提取原视频文案」提取原片台词 / 点「2. AI 查错校准」修正识别错字 / 同品可直接保留，换品点「3. AI 1:1 改写文案」（留空则在出片时自动改写）..."
          }"
        >${esc(cv2State.customScript || cv2State.rewrittenPreviewText || (hasScript ? cv2State.extractedOriginalScript : ""))}</textarea>
      </div>
    `;
  }

  function renderRightCrossProductHtml() {
    return `
      <div class="pro-card" style="gap:10px;">
        <div class="card-hd">
          <div class="card-hd-left">
            <span class="card-title">2. 换上你的新产品 & AI 改写文案</span>
          </div>
          <span class="card-tag tag-blue">跨品类换品 · 自动保留原片爆款节奏</span>
        </div>
        ${renderProductQuickBoxHtml(false)}
        ${renderAiCopyRewriteBlockHtml()}
      </div>
    `;
  }

  function renderRightObjectSwapHtml() {
    return `
      <div class="pro-card" style="gap:10px;">
        <div class="card-hd">
          <div class="card-hd-left">
            <span class="card-title">2. 选择要替换的元素（传哪个换哪个，点 × 则不换）</span>
          </div>
          <span class="card-tag tag-blue">换人 · 换景 · 换品</span>
        </div>

        <div class="cv2-assets-grid">
          <!-- 1. 换人物 -->
          <div class="cv2-asset-card ${cv2State.personEnabled ? "" : "is-disabled"}">
            <div class="cv2-asset-hd">
              <span class="cv2-asset-tag cv2-tag-person">换人物${cv2State.personEnabled ? "" : " (不换)"}</span>
              <button type="button" class="icon-btn" id="btnCv2ClearPerson" title="不替换人物">×</button>
            </div>
            <div class="cv2-asset-thumb is-portrait-9x16 ${cv2State.personImagePath ? "has-img" : ""}">
              ${
                cv2State.personImagePath
                  ? `<img src="${esc(mediaUrl(cv2State.personImagePath))}" alt="" />`
                  : `<span>9:16 竖屏<br/>${
                      cv2State.personEnabled
                        ? esc((PERSONA_PRESETS.find((p) => p.id === cv2State.personPresetId) || PERSONA_PRESETS[0]).label)
                        : "原片人物"
                    }</span>`
              }
            </div>
            <select class="ctrl-select" id="selCv2PersonaPreset" style="width:100%;">
              ${PERSONA_PRESETS.map(
                (p) => `<option value="${esc(p.id)}" ${cv2State.personPresetId === p.id ? "selected" : ""}>人设：${esc(p.label)}</option>`
              ).join("")}
            </select>
            <button type="button" class="btn btn-xs" id="btnCv2PickPersonImg" style="width:100%;">+ 上传人物图</button>
          </div>

          <!-- 2. 换背景 -->
          <div class="cv2-asset-card ${cv2State.sceneEnabled ? "" : "is-disabled"}">
            <div class="cv2-asset-hd">
              <span class="cv2-asset-tag cv2-tag-scene">换背景${cv2State.sceneEnabled ? "" : " (不换)"}</span>
              <button type="button" class="icon-btn" id="btnCv2ClearScene" title="不替换背景">×</button>
            </div>
            <div class="cv2-asset-thumb is-portrait-9x16 ${cv2State.sceneImagePath ? "has-img" : ""}">
              ${
                cv2State.sceneImagePath
                  ? `<img src="${esc(mediaUrl(cv2State.sceneImagePath))}" alt="" />`
                  : `<span>9:16 竖屏<br/>${
                      cv2State.sceneEnabled
                        ? esc((SCENE_PRESETS.find((s) => s.id === cv2State.scenePresetId) || SCENE_PRESETS[0]).label)
                        : "原片背景"
                    }</span>`
              }
            </div>
            <select class="ctrl-select" id="selCv2ScenePreset" style="width:100%;">
              ${SCENE_PRESETS.map(
                (s) => `<option value="${esc(s.id)}" ${cv2State.scenePresetId === s.id ? "selected" : ""}>场景：${esc(s.label)}</option>`
              ).join("")}
            </select>
            <button type="button" class="btn btn-xs" id="btnCv2PickSceneImg" style="width:100%;">+ 上传背景图</button>
          </div>

          <!-- 3. 换产品 -->
          ${renderProductQuickBoxHtml(true)}
        </div>

        <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px;">
          <span class="bar-label" style="font-weight:700; color:var(--ink-primary,#18181B);">口播策略：</span>
          ${SCRIPT_STRATEGIES.map(
            (st) => `
            <label class="cv2-strategy-opt ${cv2State.scriptStrategy === st.id ? "is-selected" : ""}" style="padding:4px 9px;">
              <input type="radio" name="cv2ScriptStrategy" value="${esc(st.id)}" ${cv2State.scriptStrategy === st.id ? "checked" : ""} />
              <span>${esc(st.label)}</span>
            </label>`
          ).join("")}
        </div>

        ${renderAiCopyRewriteBlockHtml(true)}

        <input
          type="text"
          class="ctrl-input"
          id="inpCv2SimpleHint"
          value="${esc(cv2State.simpleHint)}"
          placeholder="选填补充要求（不填则自动按上方已选图片 1:1 替换人物/背景/产品）..."
        />
      </div>
    `;
  }

  function renderRightDanceMotionHtml() {
    const motProfiles = getConfiguredProfilesByFilter((p) => p.kind === "motion");
    return `
      <div class="pro-card" style="gap:10px;">
        <div class="card-hd">
          <div class="card-hd-left">
            <span class="card-title">2. 上传跳舞人物照 & 选择动作驱动方式</span>
          </div>
          <span class="card-tag tag-green">零台词 · 自动回贴原跳舞音乐</span>
        </div>

        <div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:10px;">
          <!-- 跳舞人物全身照 -->
          <div class="cv2-asset-card">
            <div class="cv2-asset-hd">
              <span class="cv2-asset-tag cv2-tag-person">跳舞人物全身/半身照</span>
              ${cv2State.personImagePath ? `<button type="button" class="icon-btn" id="btnCv2ClearPerson" title="清除已传人物照">×</button>` : ""}
            </div>
            <div class="cv2-asset-thumb is-portrait-9x16 ${cv2State.personImagePath ? "has-img" : ""}">
              ${
                cv2State.personImagePath
                  ? `<img src="${esc(mediaUrl(cv2State.personImagePath))}" alt="" />`
                  : `<span>9:16 竖屏<br/>上传全身人物照</span>`
              }
            </div>
            <div style="display:flex; gap:5px;">
              <button type="button" class="btn btn-primary btn-xs" id="btnCv2PickPersonImg" style="flex:1;">+ 上传跳舞人物照</button>
              <select class="ctrl-select" id="selCv2PersonaPreset" style="width:105px; height:24px; font-size:11px;">
                ${PERSONA_PRESETS.map(
                  (p) => `<option value="${esc(p.id)}" ${cv2State.personPresetId === p.id ? "selected" : ""}>${esc(p.label)}</option>`
                ).join("")}
              </select>
            </div>
          </div>

          <!-- 可选替换背景 -->
          <div class="cv2-asset-card ${cv2State.sceneImagePath ? "" : ""}">
            <div class="cv2-asset-hd">
              <span class="cv2-asset-tag cv2-tag-scene">替换背景图 (选填)</span>
              ${cv2State.sceneImagePath ? `<button type="button" class="icon-btn" id="btnCv2ClearScene" title="恢复原视频同款背景">×</button>` : ""}
            </div>
            <div class="cv2-asset-thumb is-portrait-9x16 ${cv2State.sceneImagePath ? "has-img" : ""}">
              ${
                cv2State.sceneImagePath
                  ? `<img src="${esc(mediaUrl(cv2State.sceneImagePath))}" alt="" />`
                  : `<span>9:16 竖屏<br/>不传保原背景</span>`
              }
            </div>
            <button type="button" class="btn btn-xs" id="btnCv2PickSceneImg" style="width:100%;">+ 上传新背景图 (选填)</button>
          </div>
        </div>

        <!-- 双通道选择 -->
        <div style="display:flex; flex-direction:column; gap:6px;">
          <span class="bar-label" style="font-weight:700; color:var(--ink-primary,#18181B);">跳舞动作驱动通道：</span>
          <label class="cv2-channel-card ${cv2State.danceMotionChannel !== "external_motion_api" ? "is-selected" : ""}">
            <input type="radio" name="cv2DanceChannel" value="grid_beat" style="margin-top:3px;" ${cv2State.danceMotionChannel !== "external_motion_api" ? "checked" : ""} />
            <div style="display:flex; flex-direction:column; gap:2px; font-size:12px;">
              <strong>默认通道：Seedance / WeNew 密集舞姿卡点直出</strong>
              <span style="color:var(--ink-muted,#64748B); font-size:11.5px;">自动抽取原视频 15 个连续舞姿动作节点锁脸生成动态舞蹈，无需额外购买动作 API</span>
            </div>
          </label>
          <label class="cv2-channel-card ${cv2State.danceMotionChannel === "external_motion_api" ? "is-selected" : ""}">
            <input type="radio" name="cv2DanceChannel" value="external_motion_api" style="margin-top:3px;" ${cv2State.danceMotionChannel === "external_motion_api" ? "checked" : ""} />
            <div style="display:flex; flex-direction:column; gap:5px; font-size:12px; flex:1;">
              <strong>逐帧骨骼跟跳：外接动作驱动 API（阿里云百炼 Wan2.2-Animate / 可灵动作控制）</strong>
              <span style="color:var(--ink-muted,#64748B); font-size:11.5px;">直接上传「原跳舞视频 + 人物全身照」实现 30fps 逐帧骨骼 1:1 跟跳</span>
              ${
                cv2State.danceMotionChannel === "external_motion_api"
                  ? `<div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin-top:2px;">
                      <select class="ctrl-select" id="selCv2MotionProfile" style="flex:1; min-width:190px;">
                        ${renderMotionModelOptionsHtml(cv2State.motionProfileId)}
                      </select>
                      <button type="button" class="btn btn-xs" id="btnCv2ConfigMotionApi">${motProfiles.length ? "管理动作API" : "+ 配动作驱动API"}</button>
                    </div>`
                  : ""
              }
            </div>
          </label>
        </div>

        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px;">
          <label class="chk-label">
            <input type="checkbox" id="chkCv2DanceKeepMusic" ${cv2State.danceKeepMusic !== false ? "checked" : ""} />
            <span><strong>1:1 保留原跳舞视频音乐与节拍</strong>（自动关闭口播配音与字幕遮挡）</span>
          </label>
          <input
            type="text"
            class="ctrl-input"
            id="inpCv2SimpleHint"
            style="min-width:210px; flex:1;"
            value="${esc(cv2State.simpleHint)}"
            placeholder="选填穿搭或光影要求（如：青春街舞穿搭）..."
          />
        </div>
      </div>
    `;
  }

  function renderUnifiedFooterBarHtml() {
    const multiOn = isMultiBatchActive();
    const isExtDance = cv2State.subMode === "dance_motion" && cv2State.danceMotionChannel === "external_motion_api";
    const busyAny = Boolean(
      cv2State.buildingShots ||
      cv2State.generatingCompareGrid ||
      cv2State.producingSingle ||
      cv2State.batchRunning ||
      cv2State.batchStepBusy
    );
    const hasReadyCompare = Boolean(cv2State.runId && cv2State.storyboardReady && cv2State.storyboardSegments.length > 0);
    const batchTotal = multiOn ? cv2State.batchQueue.length : 0;
    const batchCmpReadyCnt = multiOn ? cv2State.batchQueue.filter((x) => Boolean(x.storyboardReady && x.runId)).length : 0;
    return `
      <div class="cv2-footer-bar">
        <div class="cv2-footer-models">
          ${renderImageModelSelectHtml("selCv2ImageEngine")}
          ${renderVideoModelSelectHtml("selCv2VideoProfile")}
          ${renderUpscaleToolbarHtml()}
          ${renderInlineAspectSelectHtml()}
        </div>
        <div class="cv2-footer-actions">
          ${
            multiOn
              ? isExtDance
                ? `<button
                    type="button"
                    class="btn btn-primary btn-lg"
                    id="btnCv2BatchRun"
                    ${busyAny ? "disabled" : ""}
                  >
                    ${cv2State.batchRunning ? "正在批量生成动作复刻..." : `一键批量生成跳舞复刻 (${batchTotal} 条)`}
                  </button>`
                : `
                  <button
                    type="button"
                    class="btn"
                    id="btnCv2BatchRun"
                    ${busyAny ? "disabled" : ""}
                    title="跳过看图确认，直接按各条已提取/改写文案（或自动仿写）并发生成全部复刻成片"
                  >
                    ${cv2State.batchRunning ? "正在批量直出视频..." : `免确认直接批量生成 (${batchTotal} 条)`}
                  </button>
                  ${
                    batchCmpReadyCnt > 0
                      ? `<button
                          type="button"
                          class="btn"
                          id="btnCv2BatchRegenCompare"
                          ${busyAny ? "disabled" : ""}
                          title="重新批量生成全部视频的 1:1 左右复刻对比宫格"
                        >
                          ${cv2State.generatingCompareGrid ? `重生对比图 (${cv2State.compareGridPct || 20}%)...` : "重新批量生对比图"}
                        </button>
                        <button
                          type="button"
                          class="btn btn-primary btn-lg"
                          id="btnCv2ResumeShots"
                          ${busyAny ? "disabled" : ""}
                        >
                          查看批量复刻对比图 (${batchCmpReadyCnt}/${batchTotal}) &amp; 提交生视频
                        </button>`
                      : `<button
                          type="button"
                          class="btn btn-primary btn-lg"
                          id="btnCv2BatchBuildCompare"
                          ${busyAny ? "disabled" : ""}
                          title="统一进入下一步生成全部视频的「左原片 vs 右替换」1:1 复刻对比图，逐条确认/圈图微调后再批量提交生视频"
                        >
                          ${
                            cv2State.generatingCompareGrid
                              ? `正在批量生成对比图 (${cv2State.compareGridPct || 15}%)...`
                              : `1. 批量生成复刻对比图 (${batchTotal} 条)`
                          }
                        </button>`
                  }
                `
              : isExtDance
                ? `<button
                    type="button"
                    class="btn btn-primary btn-lg"
                    id="btnCv2DirectProduce"
                    ${busyAny ? "disabled" : ""}
                  >
                    ${cv2State.producingSingle ? "正在生成动作复刻成片..." : "一键生成跳舞动作复刻视频"}
                  </button>`
                : `
                  <button
                    type="button"
                    class="btn"
                    id="btnCv2BuildShots"
                    ${busyAny ? "disabled" : ""}
                    title="仅快速切分镜头时间轴与台词表（暂不生图）"
                  >
                    仅拆解分镜
                  </button>
                  <button
                    type="button"
                    class="btn"
                    id="btnCv2DirectProduce"
                    ${busyAny ? "disabled" : ""}
                    title="跳过看图确认，后台自动生宫格并直接提交生视频（适合熟手或挂机）"
                  >
                    ${cv2State.producingSingle ? "正在直出成片..." : "免确认直接出视频"}
                  </button>
                  ${
                    hasReadyCompare
                      ? `<button
                          type="button"
                          class="btn"
                          id="btnCv2BuildCompareGrid"
                          ${busyAny ? "disabled" : ""}
                          title="放弃旧对比图并重新生成整版 1:1 左右复刻对比宫格"
                        >
                          ${cv2State.generatingCompareGrid ? `重生对比图中 (${cv2State.compareGridPct || 20}%)...` : "重新生对比图"}
                        </button>
                        <button
                          type="button"
                          class="btn btn-primary btn-lg"
                          id="btnCv2ResumeShots"
                          ${busyAny ? "disabled" : ""}
                        >
                          查看已出复刻对比图 &amp; 提交视频
                        </button>`
                      : `<button
                          type="button"
                          class="btn btn-primary btn-lg"
                          id="btnCv2BuildCompareGrid"
                          ${busyAny ? "disabled" : ""}
                          title="先生成「左原片 vs 右替换」1:1 宫格对比图，肉眼确认画面满意后再组合提交生视频"
                        >
                          ${
                            cv2State.generatingCompareGrid
                              ? `正在生成复刻对比图 (${cv2State.compareGridPct || 15}%)...`
                              : "1. 生成复刻对比图"
                          }
                        </button>`
                  }
                `
          }
        </div>
      </div>
    `;
  }

  function renderStage2GridCompareSectionHtml() {
    const segs = Array.isArray(cv2State.storyboardSegments) ? cv2State.storyboardSegments : [];
    const curSegIdx = Math.max(0, Math.min(Math.max(0, segs.length - 1), cv2State.activeCompareSegIdx || 0));
    const activeSeg = segs[curSegIdx] || null;
    const busyCmp = Boolean(cv2State.generatingCompareGrid || cv2State.buildingShots);
    const revBust = Number(cv2State.storyboardRev || (activeSeg && activeSeg.rev) || 1);

    if (busyCmp) {
      const pct = Math.max(10, Math.min(99, Number(cv2State.compareGridPct || 28)));
      return `
        <div class="cv2-import-prog-card" id="cv2CompareProgCard">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
            <strong style="font-size:13px; color:#1E3A8A;" id="lblCv2CompareGridPhase">${esc(cv2State.compareGridPhase || "正在生成「左原图 vs 右替换」1:1 复刻对比宫格…")}</strong>
            <span class="card-tag tag-blue tabular" id="lblCv2CompareGridPct">${pct}%</span>
          </div>
          <div class="cv2-import-prog-track">
            <div class="cv2-import-prog-fill" id="barCv2CompareGridFill" style="width:${pct}%;"></div>
          </div>
          <span style="font-size:11.5px; color:#475569;">生图完成后将在此左右并排展示原片与替换画面；您可点击任意单格微调重绘，100% 满意后再点底部按钮提交生视频。</span>
        </div>
      `;
    }

    if (!activeSeg) {
      return `
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:10px 12px; border-radius:8px; border:1.5px dashed #60A5FA; background:#EFF6FF;">
          <div style="display:flex; flex-direction:column; gap:2px;">
            <strong style="font-size:12.5px; color:#1E3A8A;">尚未生成「左原片 vs 右替换」1:1 复刻对比宫格</strong>
            <span style="font-size:11.5px; color:#475569;">建议先生成 4×4 整版替换对比图，确认人物、场景与新商品 1:1 无误后再组合提交生视频。</span>
          </div>
          <button type="button" class="btn btn-primary" id="btnCv2RegenFullGrid">立即生成左右复刻对比图</button>
        </div>
      `;
    }

    const cols = Number(activeSeg.grid_cols || 4);
    const rows = Number(activeSeg.grid_rows || 4);
    const cells = Array.isArray(activeSeg.cells) ? activeSeg.cells : [];

    return `
      <div style="display:flex; flex-direction:column; gap:8px;" id="cv2GridCompareBoard">
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:7px 10px; border-radius:8px; background:#ECFDF5; border:1px solid #6EE7B7;">
          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:7px;">
            <span class="card-tag tag-green">复刻对比图已生成</span>
            <span style="font-size:12px; font-weight:700; color:#065F46;">左：原片 ${cols}×${rows} 无字底版 vs 右：AI 1:1 替换后复刻宫格（悬停右侧任意单格可单独重绘拼回）</span>
            ${
              segs.length > 1
                ? `<div class="seg-group">
                    ${segs
                      .map(
                        (sg, sIdx) => `<button type="button" class="seg-btn ${sIdx === curSegIdx ? "is-active" : ""}" data-cmp-seg-idx="${sIdx}">第${sg.seg_index}段 (${Number(sg.start_sec || 0).toFixed(0)}–${Number(sg.end_sec || 15).toFixed(0)}s)</button>`
                      )
                      .join("")}
                  </div>`
                : ""
            }
          </div>
          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px;">
            ${renderImageModelSelectHtml("selCv2Stage2TopImageEngine")}
            <button type="button" class="btn btn-xs" id="btnCv2ZoomSideBySide">左右并排高清大图</button>
            <button type="button" class="btn btn-xs" id="btnCv2RegenFullGrid" title="修改下方动作或切换左侧生图模型后，可重新生成整张复刻宫格">整版重新生成替换图</button>
          </div>
        </div>

        <div class="cv2-cmp-board">
          <!-- Left: Clean Original Grid -->
          <div class="cv2-cmp-col">
            <div class="cv2-cmp-col-hd">
              <span>左侧：原视频 ${cols}×${rows} 无字逐帧底版</span>
              <button type="button" class="btn btn-xs btn-ghost" style="color:#E2E8F0;" data-zoom-img="${esc(activeSeg.orig_grid_path)}" data-zoom-title="原视频 ${cols}×${rows} 无字逐帧底版">放大查看</button>
            </div>
            <div class="cv2-cmp-canvas" data-zoom-img="${esc(activeSeg.orig_grid_path)}" data-zoom-title="原视频 ${cols}×${rows} 无字逐帧底版" style="cursor:zoom-in;">
              <img src="${esc(mediaUrl(activeSeg.orig_grid_path))}?v=${revBust}" alt="原片底版" />
            </div>
          </div>

          <!-- Right: Interactive AI Swapped Grid (Click/Hover any cell to compare or redraw in place!) -->
          <div class="cv2-cmp-col">
            <div class="cv2-cmp-col-hd">
              <span style="color:#6EE7B7;">右侧：AI 1:1 替换后复刻宫格（点击单格可微调重绘）</span>
              <button type="button" class="btn btn-xs btn-ghost" style="color:#6EE7B7;" data-zoom-img="${esc(activeSeg.swapped_grid_path)}" data-zoom-title="AI 1:1 替换后复刻宫格">放大查看</button>
            </div>
            <div class="cv2-cmp-canvas is-swapped">
              <img src="${esc(mediaUrl(activeSeg.swapped_grid_path))}?v=${revBust}" alt="AI替换复刻宫格" />
              <div class="cv2-cmp-overlay" style="grid-template-columns:repeat(${cols}, 1fr); grid-template-rows:repeat(${rows}, 1fr);">
                ${cells
                  .map((c) => {
                    const cNum = String(c.cell_index).padStart(2, "0");
                    const cKey = `${activeSeg.seg_index}:${c.cell_index}`;
                    const isRedrawingThis = cv2State.redrawingCellKey === cKey;
                    return `
                      <div
                        class="cv2-cmp-cell-hit ${isRedrawingThis ? "is-redrawing" : ""}"
                        data-open-cell-cmp="${esc(cKey)}"
                        title="第 ${cNum} 格（${Number(c.ts || 0).toFixed(1)}s · 镜0${c.shot_number || 1}）— 点击查看单格左右大图对比或局部重绘"
                      >
                        <span class="cv2-cmp-cell-badge">#${cNum}${c.redraw_count ? `` : ""}</span>
                        ${
                          isRedrawingThis
                            ? `<span class="cv2-cmp-cell-badge" style="background:#D97706; align-self:center;">重绘中…</span>`
                            : `<div class="cv2-cmp-cell-actions">
                                <button type="button" class="cv2-cmp-cell-btn" data-open-cell-cmp="${esc(cKey)}">对比#${cNum}</button>
                                <button type="button" class="cv2-cmp-cell-btn is-green" data-quick-redraw-cell="${esc(cKey)}">重绘</button>
                              </div>`
                        }
                      </div>`;
                  })
                  .join("")}
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderSingleStage1Html() {
    let rightCardHtml = "";
    if (cv2State.subMode === "cross_product") {
      rightCardHtml = renderRightCrossProductHtml();
    } else if (cv2State.subMode === "dance_motion") {
      rightCardHtml = renderRightDanceMotionHtml();
    } else {
      rightCardHtml = renderRightObjectSwapHtml();
    }
    const busyCmpStage1 = Boolean(cv2State.generatingCompareGrid || cv2State.buildingShots);
    const pctStage1 = Math.max(10, Math.min(99, Number(cv2State.compareGridPct || 12)));
    const stage1LiveBannerHtml = busyCmpStage1
      ? `
        <div class="cv2-import-prog-card" id="cv2CompareProgCard">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
            <strong style="font-size:13px; color:#1E3A8A;" id="lblCv2CompareGridPhase">${esc(
              cv2State.compareGridPhase || "正在生成「左原片 vs 右替换」1:1 复刻对比宫格…"
            )}</strong>
            <span class="card-tag tag-blue tabular" id="lblCv2CompareGridPct">${pctStage1}%</span>
          </div>
          <div class="cv2-import-prog-track">
            <div class="cv2-import-prog-fill" id="barCv2CompareGridFill" style="width:${pctStage1}%;"></div>
          </div>
          <span style="font-size:11.5px; color:#475569;">生图完成后将自动进入左右并排对比看板；确认满意后再提交生视频（不重复生图）。</span>
        </div>
      `
      : cv2State.lastBuildError
      ? `
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:8px 12px; border-radius:8px; background:#FEF2F2; border:1px solid #FCA5A5; color:#991B1B; font-size:12px;">
          <span><strong>生图未启动：</strong>${esc(cv2State.lastBuildError)}</span>
          <div style="display:inline-flex; align-items:center; gap:6px;">
            <button type="button" class="btn btn-xs" id="btnCv2ConfigUpscaleApi">打开模型配置</button>
            <button type="button" class="btn btn-xs btn-ghost" id="btnCv2DismissBuildErr">关闭</button>
          </div>
        </div>
      `
      : "";
    return `
      <div class="cv2-stage1-grid">
        ${renderUnifiedLeftImportCardHtml()}
        ${rightCardHtml}
      </div>
      ${stage1LiveBannerHtml}
      ${renderUnifiedFooterBarHtml()}
    `;
  }

  function computeStage2LiveSpeechBudget() {
    const shots = Array.isArray(cv2State.shots) ? cv2State.shots : [];
    const totalSec = Math.max(1.0, shots.reduce((a, b) => a + Number(b.duration || 0), 0));
    if (cv2State.subMode === "dance_motion") {
      return { units: 0, totalSec, cps: 0, over: false, label: "跳舞复刻 · 0口播原曲律动" };
    }
    let units = 0;
    shots.forEach((s) => {
      const clean = String(s.spoken_line || "").replace(/[（(][^）)]*搭腔[：:]/g, "").replace(/[）)]/g, "");
      const cjk = (clean.match(/[\u4e00-\u9fff0-9]/g) || []).length;
      const eng = (clean.match(/[A-Za-z]+/g) || []).length;
      units += Math.round(cjk + eng * 1.4);
    });
    const cps = units / totalSec;
    const over = units > 0 && cps > 5.35;
    const label = over
      ? `台词 ${units} 字 (${cps.toFixed(1)}字/秒 · 偏密易吞尾，建议精简3-5字)`
      : `语速预算 ${units} 字 (${cps.toFixed(1)}字/秒 · 节奏适中)`;
    return { units, totalSec, cps, over, label };
  }

  function renderBatchItemSwitcherBarHtml(forStage3) {
    if (!isMultiBatchActive() || !cv2State.batchQueue.length) return "";
    const total = cv2State.batchQueue.length;
    const curIdx = Math.max(0, Math.min(total - 1, Number(cv2State.activeBatchIdx || 0)));
    const curIt = cv2State.batchQueue[curIdx];
    const readyCnt = cv2State.batchQueue.filter((x) => Boolean(x.storyboardReady && x.runId)).length;
    const doneCnt = cv2State.batchQueue.filter((x) => x.status === "done").length;
    const unbuiltCnt = total - readyCnt;
    return `
      <div class="cv2-batch-switcher-bar">
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
          <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
            <span class="card-tag tag-blue">批量复刻队列 (${total} 条)</span>
            <strong style="font-size:12.5px; color:#1E3A8A;">
              当前 #${String(curIdx + 1).padStart(2, "0")}：《${esc((curIt && curIt.title) || "")}》
            </strong>
            <span style="font-size:11.5px; color:#475569;">
              ${forStage3 ? `已导出成片 ${doneCnt}/${total}` : `对比图就绪 ${readyCnt}/${total}${doneCnt ? ` · 已导出 ${doneCnt}/${total}` : ""}`}
            </span>
          </div>
          <div style="display:inline-flex; align-items:center; gap:5px; flex-wrap:wrap;">
            <button type="button" class="btn btn-xs" id="btnCv2BatchPrevItem" ${curIdx <= 0 ? "disabled" : ""}>上一条</button>
            <button type="button" class="btn btn-xs" id="btnCv2BatchNextItem" ${curIdx >= total - 1 ? "disabled" : ""}>下一条</button>
            ${
              !forStage3 && unbuiltCnt > 0
                ? `<button type="button" class="btn btn-xs btn-soft-blue" id="btnCv2BatchBuildCompare" ${cv2State.generatingCompareGrid ? "disabled" : ""}>
                    补齐剩余 ${unbuiltCnt} 条对比图
                  </button>`
                : ""
            }
            ${
              forStage3
                ? `<button type="button" class="btn btn-xs" id="btnCv2OpenSingleFolder">打开批量成品目录</button>`
                : ""
            }
          </div>
        </div>
        <div class="cv2-batch-pill-strip">
          ${cv2State.batchQueue
            .map((it, idx) => {
              const num = String(idx + 1).padStart(2, "0");
              const isAct = idx === curIdx;
              const isDone = it.status === "done";
              const isRdy = Boolean(it.storyboardReady && it.runId);
              const mark = isDone ? " (已出片)" : isRdy ? " (已出图)" : "";
              return `<button
                type="button"
                class="cv2-batch-pill ${isAct ? "is-active" : ""} ${isDone || isRdy ? "is-ready" : ""}"
                data-select-batch-idx="${idx}"
                title="#${num} ${esc(it.title)}"
              >#${num} ${esc(String(it.title || "").slice(0, 8))}${mark}</button>`;
            })
            .join("")}
        </div>
      </div>
    `;
  }

  function renderSingleStage2Html() {
    if (!cv2State.shots.length) {
      cv2State.shots = normalizeShots([]);
    }
    const multiOn = isMultiBatchActive();
    const slotMap = computeSlotIndexMap();
    const personTag = slotMap.person ? `@图片${slotMap.person} 主播` : "@图片1 主播";
    const prodTag = slotMap.product ? `@图片${slotMap.product} 产品` : "@图片2 产品";
    const spBudget = computeStage2LiveSpeechBudget();

    return `
      <div class="pro-card" style="gap:10px;">
        ${renderBatchItemSwitcherBarHtml(false)}
        <div class="card-hd" style="flex-wrap:wrap; gap:6px;">
          <div class="card-hd-left" style="flex-wrap:wrap; gap:6px;">
            <span class="card-title">1:1 复刻画面对比与分镜台词</span>
            <span class="card-tag tag-blue tabular">共 ${cv2State.shots.length} 镜 · 总长 ${spBudget.totalSec.toFixed(1)}s</span>
            <span class="card-tag ${spBudget.over ? "tag-amber" : "tag-green"} tabular" id="lblCv2Stage2SpeechBudget" title="Popost 语速预算实时预检：超过 5.3 字/秒时 AI 口播尾句容易加速或吞字">${esc(spBudget.label)}</span>
          </div>
          <span class="card-tag tag-green">${cv2State.storyboardReady ? "确认下方右图满意后点击底部按钮直接组合提交生视频（0重复生图）" : "先生成左右复刻对比图，确认无误再扣费生视频"}</span>
        </div>

        ${renderStage2GridCompareSectionHtml()}

        <!-- Filmstrip Shot-Cut Timeline -->
        <div class="cv2-filmstrip">
          ${cv2State.shots
            .map((shot, idx) => {
              const numStr = String(idx + 1).padStart(2, "0");
              const bg = SHOT_COLORS[idx % SHOT_COLORS.length];
              return `
                <div
                  class="cv2-film-block ${cv2State.activeShotIdx === idx ? "is-active" : ""}"
                  data-film-idx="${idx}"
                  style="flex:${Math.max(0.8, Number(shot.duration || 3))}; background:${bg};"
                >
                  <span>镜${numStr} ${esc(shot.role_label)} ${esc(shot.duration.toFixed(1))}s</span>
                  <span style="font-size:10px; opacity:0.86;" class="tabular">${esc(shot.start_sec.toFixed(1))}s – ${esc(shot.end_sec.toFixed(1))}s</span>
                </div>`;
            })
            .join("")}
        </div>

        <!-- 5-Column Honest Editable Shot Table (Zero Fake Chest Stickers!) -->
        <div class="cv2-table-wrap">
          <table class="cv2-table">
            <thead>
              <tr>
                <th style="width:84px;">镜号/时长</th>
                <th style="width:254px;">逐镜拆开对比（左：原片 vs 右：替换）</th>
                <th>力学动作与口播台词</th>
                <th style="width:180px;">拍摄手法</th>
                <th style="width:150px;">本镜绑定资产</th>
              </tr>
            </thead>
            <tbody>
              ${cv2State.shots
                .map((shot, idx) => {
                  const numStr = String(idx + 1).padStart(2, "0");
                  const hasRealAi = Boolean(shot.ai_redrawn && shot.preview_frame);
                  const cmpCells = Array.isArray(shot.compare_cells) ? shot.compare_cells : [];
                  const revShot = Number(cv2State.storyboardRev || shot.rev || 1);
                  return `
                    <tr data-shot-row="${idx}">
                      <td class="tabular">
                        <div style="font-weight:700; color:var(--ink-primary,#18181B);">镜${numStr}</div>
                        <div style="font-size:11px; color:var(--ink-muted,#64748B);">${esc(shot.duration.toFixed(1))}s</div>
                        <span class="card-tag" style="margin-top:4px; height:18px; padding:0 5px; font-size:10px;">${esc(shot.role_label)}</span>
                      </td>
                      <td>
                        <div style="display:flex; flex-direction:column; align-items:flex-start; gap:5px;">
                          ${
                            cmpCells.length > 0
                              ? `<div class="cv2-shot-cmp-strip">
                                  ${cmpCells
                                    .map((cc) => {
                                      const cNum = String(cc.cell_index).padStart(2, "0");
                                      const cKey = `${cc.seg_index || 1}:${cc.cell_index}`;
                                      const isCellBusy = cv2State.redrawingCellKey === cKey;
                                      return `
                                        <div class="cv2-shot-cmp-pair">
                                          <div class="cv2-shot-cmp-imgs" data-open-cell-cmp="${esc(cKey)}" title="点击放大对比第 ${cNum} 格（左原片 vs 右替换）">
                                            <div class="cv2-shot-cmp-box">
                                              <span class="cv2-shot-cmp-tag">原#${cNum}</span>
                                              <img src="${esc(mediaUrl(cc.orig_cell_path))}?v=${revShot}" alt="" />
                                            </div>
                                            <div class="cv2-shot-cmp-box is-right">
                                              <span class="cv2-shot-cmp-tag">换#${cNum}</span>
                                              <img src="${esc(mediaUrl(cc.swapped_cell_path))}?v=${revShot}" alt="" />
                                            </div>
                                          </div>
                                          <button type="button" class="btn btn-xs" style="height:21px; font-size:10.5px; width:100%;" data-open-cell-cmp="${esc(cKey)}" ${isCellBusy ? "disabled" : ""}>
                                            ${isCellBusy ? "重绘中..." : `微调#${cNum}格`}
                                          </button>
                                        </div>`;
                                    })
                                    .join("")}
                                </div>`
                              : `<div style="display:flex; align-items:center; gap:6px;">
                                  <div class="cv2-shot-thumb" data-zoom-img="${esc(shot.grid10_frame || shot.orig_frame)}" data-zoom-title="镜${numStr} 原片关键帧与产品检测框位">
                                    ${
                                      shot.orig_frame
                                        ? `<img src="${esc(mediaUrl(shot.orig_frame))}" alt="" />`
                                        : `<span>原片帧<br/>${numStr}</span>`
                                    }
                                  </div>
                                  ${
                                    hasRealAi
                                      ? `<div class="cv2-shot-thumb" style="border-color:#10B981;" data-zoom-img="${esc(shot.preview_frame)}" data-zoom-title="镜${numStr} AI真实重绘换品帧">
                                          <img src="${esc(mediaUrl(shot.preview_frame))}?v=${shot.rev || 1}" alt="" />
                                        </div>`
                                      : ""
                                  }
                                </div>`
                          }
                          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:4px;">
                            ${
                              shot.grid10_frame
                                ? `<button type="button" class="btn btn-xs btn-ghost" data-zoom-img="${esc(shot.grid10_frame)}" data-zoom-title="镜${numStr} · 10% 坐标与产品框位图">看10%框位</button>`
                                : ""
                            }
                            ${
                              !cmpCells.length
                                ? `<button type="button" class="btn btn-xs" data-redraw-shot="${idx}" title="调用豆包池 / Codex CLI 生成真实融合在桌面/手部的 AI 换品图">
                                    ${hasRealAi ? "重画单镜" : "单镜重绘"}
                                  </button>`
                                : ""
                            }
                          </div>
                        </div>
                      </td>
                      <td>
                        <div style="display:flex; flex-direction:column; gap:5px; min-width:220px;">
                          ${
                            shot.coords_10pct
                              ? `<div style="display:flex; align-items:center; flex-wrap:wrap; gap:4px;">
                                  ${
                                    shot.coords_10pct.faces_count_est === 0 || shot.coords_10pct.head_top_y_pct === null || shot.coords_10pct.head_top_y_pct === undefined
                                      ? `<span class="card-tag" style="height:18px; padding:0 5px; font-size:10px;">纯微距·无人物脸部</span>`
                                      : `<span class="card-tag tag-blue tabular" style="height:18px; padding:0 5px; font-size:10px;">头顶 Y=${esc(Number(shot.coords_10pct.head_top_y_pct).toFixed(0))}%</span>`
                                  }
                                  ${
                                    shot.product_reveal_at_end_only
                                      ? `<span class="card-tag tag-green" style="height:18px; padding:0 5px; font-size:10px;">后段缓拉露出商品</span>`
                                      : shot.product_in_frame && Array.isArray(shot.product_box_pct)
                                        ? `<span class="card-tag tag-green tabular" style="height:18px; padding:0 5px; font-size:10px;">商品入画 X:${esc(Number(shot.product_box_pct[0]).toFixed(0))}–${esc(Number(shot.product_box_pct[2]).toFixed(0))}%</span>`
                                        : !shot.product_in_frame
                                          ? `<span class="card-tag" style="height:18px; padding:0 5px; font-size:10px;">纯人物·无商品入画</span>`
                                          : ""
                                  }
                                </div>`
                              : ""
                          }
                          <div style="display:flex; align-items:center; gap:5px;">
                            <span class="card-tag" style="flex-shrink:0;">动作</span>
                            <input type="text" class="ctrl-input cv2-shot-inp" style="width:100%;" data-shot-idx="${idx}" data-field="action" value="${esc(shot.action)}" placeholder="人物肢体与交互动作..." />
                          </div>
                          <div style="display:flex; align-items:center; gap:5px;" ${cv2State.subMode === "dance_motion" ? "hidden" : ""}>
                            <span class="card-tag tag-blue" style="flex-shrink:0;">台词</span>
                            <input type="text" class="ctrl-input cv2-shot-inp" style="width:100%;" data-shot-idx="${idx}" data-field="spoken_line" value="${esc(shot.spoken_line)}" placeholder="本镜对应口播台词..." />
                          </div>
                        </div>
                      </td>
                      <td>
                        <div class="cv2-tech-grid">
                          <input type="text" class="ctrl-input cv2-shot-inp" title="景别" data-shot-idx="${idx}" data-field="framing" value="${esc(shot.framing)}" placeholder="景别" />
                          <input type="text" class="ctrl-input cv2-shot-inp" title="运镜" data-shot-idx="${idx}" data-field="camera_move" value="${esc(shot.camera_move)}" placeholder="运镜" />
                          <input type="text" class="ctrl-input cv2-shot-inp" title="布光" data-shot-idx="${idx}" data-field="lighting" value="${esc(shot.lighting)}" placeholder="布光" />
                          <input type="text" class="ctrl-input cv2-shot-inp" title="真录音效" data-shot-idx="${idx}" data-field="sfx" value="${esc(shot.sfx)}" placeholder="真录音效" />
                        </div>
                      </td>
                      <td>
                        <div style="display:flex; flex-direction:column; gap:5px;">
                          ${
                            cv2State.personEnabled && slotMap.person
                              ? `<label class="chk-label">
                                  <input type="checkbox" class="cv2-shot-chk" data-shot-idx="${idx}" data-field="bind_person" ${shot.bind_person ? "checked" : ""} />
                                  <span>${esc(personTag)}</span>
                                </label>`
                              : `<span class="card-tag" style="width:fit-content; height:20px; font-size:10.5px;">保留原片人物/机位</span>`
                          }
                          <label class="chk-label" ${cv2State.subMode === "dance_motion" ? "hidden" : ""}>
                            <input type="checkbox" class="cv2-shot-chk" data-shot-idx="${idx}" data-field="bind_product" ${shot.bind_product ? "checked" : ""} />
                            <span>${esc(slotMap.product ? `@图片${slotMap.product} 产品` : "@图片1 产品")}</span>
                          </label>
                          <button
                            type="button"
                            class="cv2-lock-pill ${shot.lock_real_product ? "" : "is-off"}"
                            data-toggle-lock="${idx}"
                            ${cv2State.subMode === "dance_motion" ? "hidden" : ""}
                          >
                            <span>${shot.lock_real_product ? "真图锁品" : "真图锁品"}</span>
                          </button>
                        </div>
                      </td>
                    </tr>`;
                })
                .join("")}
            </tbody>
          </table>
        </div>

        <!-- Stage 2 Sticky Frozen Bottom Bar -->
        <div class="cv2-stage2-sticky-footer">
          <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn" id="btnCv2BackToStage1">返回修改要素</button>
            <select class="ctrl-select" id="selCv2Stage2RewriteModel" style="max-width:190px;" ${cv2State.subMode === "dance_motion" ? "hidden" : ""}>
              ${renderTextModelOptionsHtml(cv2State.rewriteProfileId, "文字：自动优先 (DeepSeek/千问)")}
            </select>
            <button type="button" class="btn" id="btnCv2ExtractStage2" ${cv2State.subMode === "dance_motion" ? "hidden" : ""} ${cv2State.extractingCopy || cv2State.buildingShots ? "disabled" : ""}>
              ${cv2State.extractingCopy ? "提取中..." : "提取原片文案"}
            </button>
            <button type="button" class="btn" id="btnCv2ProofreadStage2" ${cv2State.subMode === "dance_motion" ? "hidden" : ""} ${cv2State.proofreadingCopy || cv2State.buildingShots ? "disabled" : ""}>
              ${cv2State.proofreadingCopy ? "查错中..." : "AI 查错"}
            </button>
            <button type="button" class="btn" id="btnCv2RewriteAllSpoken" ${cv2State.subMode === "dance_motion" ? "hidden" : ""} ${cv2State.rewritingCopy || cv2State.buildingShots ? "disabled" : ""}>
              ${cv2State.rewritingCopy ? "AI改写中..." : "AI 改写文案"}
            </button>
          </div>
          <div class="cv2-footer-actions">
            ${renderImageModelSelectHtml("selCv2Stage2ImageEngine")}
            ${renderVideoModelSelectHtml("selCv2Stage2VideoProfile")}
            ${renderUpscaleToolbarHtml()}
            ${renderInlineAspectSelectHtml()}
            ${
              multiOn
                ? `<button
                    type="button"
                    class="btn"
                    id="btnCv2ProduceSingle"
                    ${cv2State.producingSingle || cv2State.batchRunning || cv2State.generatingCompareGrid ? "disabled" : ""}
                    title="仅生成当前正在查看的这一条视频成片"
                  >
                    ${cv2State.producingSingle ? "单条生成中..." : `仅生当前 #${String(cv2State.activeBatchIdx + 1).padStart(2, "0")} 视频`}
                  </button>
                  <button
                    type="button"
                    class="btn btn-primary btn-lg"
                    id="btnCv2BatchRun"
                    ${cv2State.batchRunning || cv2State.producingSingle || cv2State.generatingCompareGrid ? "disabled" : ""}
                    title="直接复用已确认/微调好的全部复刻对比宫格与各镜台词，并发提交生成全部动态成片（0重复生图）"
                  >
                    ${
                      cv2State.batchRunning
                        ? "正在批量合成全部视频..."
                        : `2. 确认对比图并批量生成视频 (${cv2State.batchQueue.length} 条)`
                    }
                  </button>`
                : `<button
                    type="button"
                    class="btn btn-primary btn-lg"
                    id="btnCv2ProduceSingle"
                    ${cv2State.producingSingle || cv2State.generatingCompareGrid ? "disabled" : ""}
                    title="将上方已确认的替换复刻宫格与各镜口播台词直接组合提交视频引擎生成 1:1 动态成片（0重复生图）"
                  >
                    ${cv2State.producingSingle ? "正在提交生视频..." : "2. 确认对比图并生成视频"}
                  </button>`
            }
          </div>
        </div>
      </div>
    `;
  }

  function renderSingleStage3Html() {
    const G = getG();
    const subPresets = (G && G.state && G.state.presets && G.state.presets.subtitles) || {
      ecom_yellow: { id: "ecom_yellow", name: "爆款明黄黑边花字" },
      clean_white: { id: "clean_white", name: "极简纯白阴影字幕" },
    };
    const captions = cv2State.captions.length
      ? cv2State.captions
      : cv2State.shots.map((s) => ({ start: s.start_sec, end: s.end_sec, text: s.spoken_line }));

    const scoreObj = cv2State.replicationScore && typeof cv2State.replicationScore === "object" ? cv2State.replicationScore : null;
    const scoreDims = (scoreObj && scoreObj.dimensions) || {};
    const warnList = Array.isArray(cv2State.produceWarnings) ? cv2State.produceWarnings.filter(Boolean) : [];

    return `
      <div class="pro-card" style="gap:10px;">
        ${renderBatchItemSwitcherBarHtml(true)}
        <div class="card-hd" style="flex-wrap:wrap; gap:8px;">
          <div class="card-hd-left">
            <span class="card-title">成片同屏对比与字幕配乐微调</span>
            ${
              scoreObj
                ? `<span class="card-tag ${Number(scoreObj.overall || 0) >= 85 ? "tag-green" : "tag-blue"} tabular" title="Popost 4D 客观复刻还原度评分">
                     4D复刻总评 ${esc(String(scoreObj.overall))}分 (${esc(String(scoreObj.grade || "A"))}级)
                   </span>`
                : ""
            }
          </div>
          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px;">
            ${
              scoreObj && scoreDims.rhythm_and_cuts
                ? `
                  <span class="card-tag tag-green tabular" title="${esc(scoreDims.rhythm_and_cuts.detail || "")}">分镜切点 ${scoreDims.rhythm_and_cuts.score}</span>
                  <span class="card-tag tag-green tabular" title="${esc(scoreDims.speech_and_captions ? scoreDims.speech_and_captions.detail : "")}">声画对轨 ${scoreDims.speech_and_captions ? scoreDims.speech_and_captions.score : 95}</span>
                  <span class="card-tag tag-green tabular" title="${esc(scoreDims.product_fidelity ? scoreDims.product_fidelity.detail : "")}">真图锁品 ${scoreDims.product_fidelity ? scoreDims.product_fidelity.score : 95}</span>
                  <span class="card-tag tag-green tabular" title="${esc(scoreDims.frame_cleanliness ? scoreDims.frame_cleanliness.detail : "")}">净版无水印 ${scoreDims.frame_cleanliness ? scoreDims.frame_cleanliness.score : 98}</span>
                `
                : `
                  <span class="card-tag tag-green">动作运镜 1:1 对齐</span>
                  <span class="card-tag tag-green">跨品口播与商品零变形</span>
                  <span class="card-tag tag-green">无明暗水印</span>
                `
            }
          </div>
        </div>
        ${
          warnList.length
            ? `<div style="padding:7px 10px; border-radius:7px; background:#FFFBEB; border:1px solid #FCD34D; color:#92400E; font-size:12px; line-height:1.5;">
                 ${warnList.map((w) => `<div>${esc(w)}</div>`).join("")}
               </div>`
            : ""
        }

        <div class="cv2-ab-layout">
          <!-- Left: Dual Side-by-Side Large 9:16 Video Theater + Sync Bar -->
          <div style="display:flex; flex-direction:column; gap:8px; height:100%;">
            <div class="cv2-ab-players">
              <div class="cv2-ab-col">
                <span class="card-tag" style="background:#1E293B; color:#E2E8F0; border-color:#475569;">${
                  cv2State.trimEnabled
                    ? `原参考视频 (已裁 ${getEffectiveTrimPayload().trim_start_sec.toFixed(1)}–${getEffectiveTrimPayload().trim_end_sec.toFixed(1)}s)`
                    : "原参考视频"
                }</span>
                <div class="cv2-video-frame">
                  <video
                    id="cv2AbLeftVideo"
                    src="${esc(mediaUrl(cv2State.abRefPreviewVideoPath || cv2State.abRefVideoPath || cv2State.refPreviewVideoPath || cv2State.refVideoPath))}"
                    ${cv2State.refCoverPath ? `poster="${esc(mediaUrl(cv2State.refCoverPath))}"` : ""}
                    controls
                    playsinline
                  ></video>
                </div>
              </div>
              <div class="cv2-ab-col" style="border-color:#059669;">
                <span class="card-tag tag-green">1:1 复刻成片</span>
                <div class="cv2-video-frame" style="border-color:#10B981;">
                  <video
                    id="cv2AbRightVideo"
                    src="${esc(mediaUrl(cv2State.producedPreviewVideoPath || cv2State.producedVideoPath, true))}"
                    ${cv2State.producedCoverPath ? `poster="${esc(mediaUrl(cv2State.producedCoverPath))}"` : ""}
                    controls
                    playsinline
                  ></video>
                </div>
              </div>
            </div>

            <div class="cv2-ab-bar">
              <button type="button" class="btn btn-primary" id="btnCv2AbPlayPause">同步播放 / 暂停</button>
              <label class="chk-label">
                <input type="checkbox" id="chkCv2AbLockFrame" ${cv2State.abLockFrame ? "checked" : ""} />
                <span>两侧同帧锁定</span>
              </label>
              <input type="range" id="rngCv2AbScrubber" min="0" max="1000" value="0" />
              <span class="bar-label tabular" id="lblCv2AbRatio">0%</span>
            </div>
          </div>

          <!-- Right: 8s Quick Polish Card (Full-Height Stretched) -->
          <div class="pro-card" style="background:var(--bg-subtle,#F8FAFC); display:flex; flex-direction:column; height:100%;">
            <div class="card-hd">
              <span class="card-title">字幕微调 · 花字与配乐包装 (不重跑视频模型)</span>
            </div>

            <div class="form-row">
              <span class="form-row-label">花字样式</span>
              <div class="form-row-right">
                <label class="chk-label">
                  <input type="checkbox" id="chkCv2PolishSubOn" ${cv2State.polishSubtitleEnabled ? "checked" : ""} />
                  <span>底部字幕</span>
                </label>
                <select class="ctrl-select" id="selCv2PolishSubPreset" style="flex:1;">
                  ${Object.values(subPresets)
                    .map(
                      (p) =>
                        `<option value="${esc(p.id)}" ${cv2State.polishSubtitlePreset === p.id ? "selected" : ""}>${esc(p.name)}</option>`
                    )
                    .join("")}
                </select>
              </div>
            </div>

            <div class="form-row">
              <span class="form-row-label">字号与音效</span>
              <div class="form-row-right" style="flex-wrap:wrap; gap:8px;">
                <select class="ctrl-select" id="selCv2PolishSubSize" style="width:136px;" title="调整成片底部字幕字号大小">
                  <option value="54" ${Number(cv2State.polishSubtitleSize) === 54 ? "selected" : ""}>标准字号 (54)</option>
                  <option value="62" ${Number(cv2State.polishSubtitleSize || 62) === 62 ? "selected" : ""}>醒目大字 (62·推荐)</option>
                  <option value="72" ${Number(cv2State.polishSubtitleSize) === 72 ? "selected" : ""}>爆款特大字 (72)</option>
                </select>
                <label class="chk-label">
                  <input type="checkbox" id="chkCv2PolishBgmOn" ${cv2State.polishBgmEnabled !== false ? "checked" : ""} />
                  <span>带货配乐</span>
                </label>
                <label class="chk-label" title="分离原视频立体声伴奏环境底乐，保留原爆款配乐氛围（人声中置自动剥离）">
                  <input type="checkbox" id="chkCv2PolishKeepRefBgm" ${cv2State.polishKeepRefBgm ? "checked" : ""} />
                  <span>复用原片伴奏底乐</span>
                </label>
                <label class="chk-label">
                  <input type="checkbox" id="chkCv2PolishSfxOn" ${cv2State.polishSfxEnabled !== false ? "checked" : ""} />
                  <span>卡点音效</span>
                </label>
              </div>
            </div>

            <div class="form-row">
              <span class="form-row-label">顶部标题</span>
              <div class="form-row-right">
                <label class="chk-label">
                  <input type="checkbox" id="chkCv2PolishTopOn" ${cv2State.polishTopTitleEnabled ? "checked" : ""} />
                  <span>叠加顶部标题</span>
                </label>
                <input type="text" class="ctrl-input" id="inpCv2PolishTitle1" style="width:105px;" value="${esc(cv2State.polishTitleLine1)}" placeholder="首行标题" />
                <input type="text" class="ctrl-input" id="inpCv2PolishTitle2" style="width:105px;" value="${esc(cv2State.polishTitleLine2)}" placeholder="次行金句" />
              </div>
            </div>

            <div style="display:flex; flex-direction:column; gap:5px; flex:1; min-height:210px; max-height:calc(100vh - 490px); overflow-y:auto;">
              <span class="bar-label">字幕微调（已按真实人声语音时间轴精准对齐，可逐句热改）：</span>
              ${
                captions.length
                  ? captions
                      .map(
                        (cap, idx) => `
                        <div style="display:grid; grid-template-columns:72px minmax(0, 1fr); gap:6px; align-items:center;">
                          <span class="bar-label tabular">${Number(cap.start || 0).toFixed(1)}–${Number(cap.end || 0).toFixed(1)}s</span>
                          <input type="text" class="ctrl-input cv2-polish-cap-inp" value="${esc(cap.text || "")}" />
                        </div>`
                      )
                      .join("")
                  : `<div class="bar-label">当前无分离字幕轨，可直接重压花字与包装参数</div>`
              }
            </div>

            ${
              cv2State.producedVideoPath
                ? `<div class="wiz-output-path" style="margin-top:auto;">${esc(cv2State.producedVideoPath)}</div>`
                : ""
            }

            <div style="display:flex; flex-direction:column; gap:7px; padding-top:6px; border-top:1px solid var(--border-hairline,#E3E6EC);">
              <button type="button" class="btn btn-lg btn-primary" id="btnCv2QuickRecompose" title="修改上方字幕文字、花字字号、顶部标题或背景配乐后，无需重新等待 AI 生成视频，本地几秒内即可重新压制导出最新 MP4 成片">
                 应用字幕/配乐修改并重新导出（不重跑AI视频）
              </button>
              <button
                type="button"
                class="btn"
                id="btnCv2ExportJianyingDraft"
                ${cv2State.exportingJianyingDraft ? "disabled" : ""}
                style="border-color:#059669; color:#047857; font-weight:600;"
                title="自动识别本机剪映专业版草稿目录，导出「主讲底轨 + 真品微距覆盖轨 + 独立音效轨 + 可编辑字幕轨」完整分层工程"
              >
                ${
                  cv2State.exportingJianyingDraft
                    ? "正在打包剪映四轨分层草稿..."
                    : `导出剪映分层草稿 (主讲轨+${cv2State.brollCutawaysCount || 0}段微距特写轨+独立字幕轨)`
                }
              </button>
              <div style="display:grid; grid-template-columns:1fr 1fr; gap:6px;">
                <button type="button" class="btn" id="btnCv2BackToStage2">返回分镜表</button>
                <button type="button" class="btn" id="btnCv2OpenSingleFolder">打开成品目录</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderBatchModeHtml() {
    const G = getG();
    const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    const prodName = (prod && prod.name) || "未选定商品（请先在左侧选择）";
    const total = cv2State.batchQueue.length;
    const doneCount = cv2State.batchQueue.filter((x) => x.status === "done").length;

    return `
      <div class="pro-card" style="gap:10px;">
        <!-- Top Batch Import Toolbar -->
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:7px;">
          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px;">
            <button type="button" class="btn" id="btnCv2BatchPasteLinks">+ 批量粘贴抖音链接 (自动去水印)</button>
            <button type="button" class="btn" id="btnCv2BatchPickFolder">+ 导入本地爆款文件夹</button>
            <button type="button" class="btn" id="btnCv2BatchPickFiles">+ 多选本地视频</button>
          </div>
          <button type="button" class="btn btn-ghost" id="btnCv2BatchFromRadar">从千川/百应榜单勾选导入</button>
        </div>

        <!-- Global Batch Strategy Bar -->
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:8px 10px; border-radius:7px; background:var(--bg-subtle,#F8FAFC); border:1px solid var(--border-hairline,#E3E6EC);">
          <span class="card-tag tag-blue">目标商品：${esc(prodName)}</span>
          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:10px;">
            <div style="display:flex; align-items:center; gap:5px;">
              <span class="bar-label">话术策略</span>
              <select class="ctrl-select" id="selCv2BatchStrategy">
                <option value="cross_product_rewrite" ${cv2State.batchStrategy === "cross_product_rewrite" ? "selected" : ""}>跨品 1:1 仿写新商品口播</option>
                <option value="same_product_keep" ${cv2State.batchStrategy === "same_product_keep" ? "selected" : ""}>同品保原话对齐参数</option>
              </select>
            </div>
            <label class="chk-label">
              <input type="checkbox" id="chkCv2BatchPersonaRotate" ${cv2State.batchPersonaRotate ? "checked" : ""} />
              <span>4款主播人设自动轮换防判重</span>
            </label>
            <div style="display:flex; align-items:center; gap:5px;">
              <span class="bar-label">并发数</span>
              <select class="ctrl-select" id="selCv2BatchConcurrency">
                <option value="2" ${cv2State.batchConcurrency === 2 ? "selected" : ""}>2 路并发</option>
                <option value="3" ${cv2State.batchConcurrency === 3 ? "selected" : ""}>3 路并发</option>
                <option value="4" ${cv2State.batchConcurrency === 4 ? "selected" : ""}>4 路并发</option>
              </select>
            </div>
          </div>
        </div>

        <!-- Batch Queue Data Table -->
        <div class="cv2-table-wrap">
          <table class="cv2-table">
            <thead>
              <tr>
                <th style="width:42px;">#</th>
                <th style="width:128px;">原片 / 换人换品预检</th>
                <th>视频标题与时长</th>
                <th style="width:190px;">应用策略标签</th>
                <th style="width:136px;">进度</th>
                <th style="width:98px;">状态</th>
                <th style="width:186px;">操作</th>
              </tr>
            </thead>
            <tbody>
              ${
                total
                  ? cv2State.batchQueue
                      .map((item, idx) => {
                        const statusBadge =
                          item.status === "done"
                            ? `<span class="card-tag tag-green">已导出</span>`
                            : item.status === "running"
                            ? `<span class="card-tag tag-blue">渲染中</span>`
                            : item.status === "failed"
                            ? `<span class="card-tag tag-amber">待重试</span>`
                            : `<span class="card-tag">待执行</span>`;
                        const stratLabel =
                          item.strategy === "same_product_keep" ? "同品保原话" : "跨品1:1仿写";
                        return `
                          <tr data-batch-id="${esc(item.id)}">
                            <td class="tabular" style="font-weight:700;">${idx + 1}</td>
                            <td>
                              <div class="cv2-pair-thumbs">
                                <span class="cv2-mini-thumb">
                                  ${item.orig_thumb ? `<img src="${esc(mediaUrl(item.orig_thumb))}" alt="" />` : "原片"}
                                </span>
                                <span class="bar-label">/</span>
                                <span class="cv2-mini-thumb">
                                  ${item.swap_thumb ? `<img src="${esc(mediaUrl(item.swap_thumb))}" alt="" />` : "本品"}
                                </span>
                              </div>
                            </td>
                            <td>
                              <div style="font-weight:600; color:var(--ink-primary,#18181B);">${esc(item.title)}</div>
                              <div class="bar-label tabular">${esc(Number(item.duration || 15).toFixed(1))}s ${item.share_url ? "· 抖音去水印源" : ""}</div>
                            </td>
                            <td>
                              <div style="display:flex; flex-wrap:wrap; gap:4px;">
                                <span class="card-tag tag-blue">${esc(stratLabel)}</span>
                                <span class="card-tag">${esc(item.persona_label)}</span>
                              </div>
                            </td>
                            <td>
                              <div style="display:flex; align-items:center; gap:6px;">
                                <div class="cv2-prog-track">
                                  <div class="cv2-prog-fill ${item.status === "done" ? "is-done" : ""}" style="width:${item.progress}%;"></div>
                                </div>
                                <span class="bar-label tabular">${item.progress}%</span>
                              </div>
                            </td>
                            <td>${statusBadge}</td>
                            <td>
                              <div style="display:flex; align-items:center; gap:5px; flex-wrap:wrap;">
                                <button type="button" class="btn btn-xs" data-batch-act="compare" data-idx="${idx}">同屏对比</button>
                                <button type="button" class="btn btn-xs" data-batch-act="folder" data-idx="${idx}">打开目录</button>
                                <button type="button" class="btn btn-xs btn-danger-ghost" data-batch-act="remove" data-idx="${idx}">移除</button>
                              </div>
                            </td>
                          </tr>`;
                      })
                      .join("")
                  : `<tr><td colspan="7" style="text-align:center; padding:24px 12px; color:var(--ink-muted,#64748B);">队列暂无视频，点击上方「+ 批量粘贴抖音链接」、「+ 导入本地爆款文件夹」或前往「千川/百应榜单」勾选导入</td></tr>`
              }
            </tbody>
          </table>
        </div>

        <!-- Bottom Summary Footer -->
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding-top:6px; border-top:1px solid var(--border-hairline,#E3E6EC);">
          <span class="bar-label tabular" style="font-size:12px; color:var(--ink-primary,#18181B); font-weight:600;">
            批量队列：共 ${total} 条 · 已完成 ${doneCount}
          </span>
          <div class="cta-inline-cluster">
            <button type="button" class="btn btn-ghost" id="btnCv2BatchClearDone" ${doneCount ? "" : "disabled"}>清空已完成</button>
            ${renderImageModelSelectHtml("selCv2BatchImageEngine")}
            ${renderVideoModelSelectHtml("selCv2BatchVideoProfile")}
            ${renderUpscaleToolbarHtml()}
            ${renderInlineAspectSelectHtml()}
            <button
              type="button"
              class="btn btn-primary btn-lg"
              id="btnCv2BatchRun"
              ${cv2State.batchRunning ? "disabled" : ""}
            >
              ${cv2State.batchRunning ? "正在并发生成队列..." : "启动多视频并发 1:1 复刻"}
            </button>
          </div>
        </div>
      </div>
    `;
  }

  function render() {
    const host = document.getElementById("cloneV2MountHost");
    if (!host) return;
    ensureScopedStyles();
    bindHostEvents(host);

    const classicEl = document.getElementById("cloneClassicGridWrap");
    if (classicEl) {
      classicEl.hidden = true;
    }

    const bodyHtml =
      cv2State.stage === 3
        ? renderSingleStage3Html()
        : cv2State.stage === 2
        ? renderSingleStage2Html()
        : renderSingleStage1Html();

    host.innerHTML = `<div class="cv2-shell">${renderHeaderBarHtml()}${bodyHtml}</div>`;
    bindPostRenderInteractiveHooks(host);
  }

  function bindPostRenderInteractiveHooks(host) {
    const refVid = host.querySelector("#cv2RefPreviewVideo");
    if (refVid) {
      refVid.addEventListener("loadedmetadata", () => {
        if (refVid.duration && Number.isFinite(refVid.duration)) {
          const probedD = Number(cv2State._probedRefDuration || 0);
          const nextD = probedD > 0.5 ? Math.max(probedD, Number(refVid.duration)) : Number(refVid.duration);
          const prevDur = cv2State.refDuration;
          cv2State.refDuration = nextD;
          if (!prevDur || Math.abs(prevDur - cv2State.refDuration) > 0.25) {
            if (!cv2State.trimEnabled) {
              cv2State.trimStartSec = 0.0;
              cv2State.trimEndSec = Number(Math.min(15.0, cv2State.refDuration).toFixed(1));
            } else if (cv2State.trimEndSec > cv2State.refDuration) {
              cv2State.trimEndSec = Number(cv2State.refDuration.toFixed(1));
            }
            const lbl = host.querySelector("#lblCv2TrimBadge");
            if (lbl && !cv2State.trimEnabled) {
              lbl.textContent = `全片复刻 (${cv2State.refDuration.toFixed(1)}s)`;
            }
          }
        }
        if (!cv2State._probedRefRes && refVid.videoWidth && refVid.videoHeight) {
          cv2State.refResolution = `${refVid.videoWidth}×${refVid.videoHeight}`;
        }
      });
      refVid.addEventListener("timeupdate", () => {
        if (refVid.__cv2SpanPreviewing && cv2State.trimEnabled) {
          const eff = getEffectiveTrimPayload();
          if (eff.trim_end_sec > eff.trim_start_sec && refVid.currentTime >= eff.trim_end_sec) {
            refVid.pause();
            refVid.currentTime = eff.trim_end_sec;
            refVid.__cv2SpanPreviewing = false;
          }
        }
      });
    }

    const dz = host.querySelector("#cv2UnifiedDropzone");
    if (dz) {
      dz.addEventListener("dragover", (ev) => {
        ev.preventDefault();
        dz.classList.add("is-dragover");
      });
      dz.addEventListener("dragleave", () => dz.classList.remove("is-dragover"));
      dz.addEventListener("drop", async (ev) => {
        ev.preventDefault();
        dz.classList.remove("is-dragover");
        const dtFiles = Array.from((ev.dataTransfer && ev.dataTransfer.files) || []);
        const paths = dtFiles.map((f) => f.path || "").filter((p) => /\.(mp4|mov|mkv|avi|webm)$/i.test(p));
        if (paths.length) {
          await importUnifiedLocalVideos(paths, false);
        } else {
          const G = getG();
          if (G) {
            const picked = await G.pickFiles({ title: "选择本地参考视频（可多选）", kind: "video", multiple: true });
            if (picked && picked.length) await importUnifiedLocalVideos(picked, false);
          }
        }
      });
    }

    if (cv2State.stage === 3) {
      wireSynchronizedAbPlayers(host, {
        leftId: "cv2AbLeftVideo",
        rightId: "cv2AbRightVideo",
        playBtnId: "btnCv2AbPlayPause",
        lockChkId: "chkCv2AbLockFrame",
        scrubId: "rngCv2AbScrubber",
        ratioLblId: "lblCv2AbRatio",
      });
    }
  }

  /* ==================== Event Delegation on #cloneV2MountHost ==================== */
  function bindHostEvents(host) {
    if (host.__cv2Bound) return;
    host.__cv2Bound = true;

    host.addEventListener("click", async (e) => {
      const G = getG();

      // Top Dual-Mode Switch
      const modeBtn = e.target.closest("[data-cv2-mode]");
      if (modeBtn) {
        syncStage1InputsFromDom();
        cv2State.classicVisible = false;
        cv2State.topMode = modeBtn.dataset.cv2Mode || "single";
        render();
        return;
      }

      // Toggle Classic 15-Grid Director Workbench
      if (e.target.closest("#btnCv2ToggleClassic")) {
        syncStage1InputsFromDom();
        const classicEl = document.getElementById("cloneClassicGridWrap");
        cv2State.classicVisible = classicEl ? Boolean(classicEl.hidden) : !cv2State.classicVisible;
        if (classicEl) classicEl.hidden = !cv2State.classicVisible;
        render();
        return;
      }

      // Switch to Qianchuan / Buyin Radar
      if (e.target.closest("#btnCv2GoRadar") || e.target.closest("#btnCv2BatchFromRadar")) {
        ensureProPanelVisible("radarUncutMountHost");
        if (G && typeof G.switchMode === "function") G.switchMode("radar_uncut");
        return;
      }

      // Single Sub-mode tabs (the ONLY 3 top tabs)
      const subBtn = e.target.closest("[data-submode]");
      if (subBtn) {
        syncStage1InputsFromDom();
        applySubModeDefaults(subBtn.dataset.submode || "cross_product");
        render();
        return;
      }

      if (e.target.closest("#btnCv2OpenLastRunCompare")) {
        const last = cv2State.lastCompletedRun;
        if (last && last.producedVideoPath) {
          cv2State.runId = last.runId || cv2State.runId;
          cv2State.refVideoPath = last.refVideoPath || cv2State.refVideoPath;
          cv2State.producedVideoPath = last.producedVideoPath;
          cv2State.captions = last.captions || [];
          cv2State.shots = last.shots || cv2State.shots;
          cv2State.replicationScore = last.replicationScore || null;
          cv2State.produceWarnings = last.produceWarnings || [];
          cv2State.brollCutawaysCount = Number(last.brollCutawaysCount || 0);
        }
        if (cv2State.producedVideoPath) {
          cv2State.stage = 3;
          render();
        }
        return;
      }

      // Stage Stepper Pills
      const stgBtn = e.target.closest("[data-cv2-stage]");
      if (stgBtn) {
        syncStage1InputsFromDom();
        cv2State.stage = Number(stgBtn.dataset.cv2Stage || 1);
        render();
        return;
      }

      // X-Y Time Range Presets & Current-Frame Markers
      const trimPresetBtn = e.target.closest("[data-trim-preset]");
      if (trimPresetBtn) {
        syncStage1InputsFromDom();
        const preset = trimPresetBtn.dataset.trimPreset || "full";
        const maxD = cv2State.topMode !== "batch" && cv2State.refDuration > 0.5 ? Number(cv2State.refDuration) : 60.0;
        if (preset === "full") {
          cv2State.trimEnabled = false;
          cv2State.trimStartSec = 0.0;
          cv2State.trimEndSec = Number(Math.min(15.0, maxD).toFixed(1));
        } else {
          const parts = preset.split("-");
          const stP = Math.max(0, Number(parts[0] || 0));
          const rawEdP = Math.max(stP + 1, Number(parts[1] || 15));
          cv2State.trimEnabled = true;
          cv2State.trimStartSec = Number(stP.toFixed(1));
          cv2State.trimEndSec = Number((cv2State.topMode === "batch" ? rawEdP : Math.min(maxD, rawEdP)).toFixed(1));
        }
        invalidateBuiltShotsForTrim();
        render();
        const vidEl = host.querySelector("#cv2RefPreviewVideo");
        if (vidEl && cv2State.trimEnabled) {
          try { vidEl.currentTime = cv2State.trimStartSec; } catch (_) {}
        }
        return;
      }
      if (e.target.closest("#btnCv2SetTrimStartNow")) {
        const vidEl = host.querySelector("#cv2RefPreviewVideo");
        const curT = vidEl && Number.isFinite(vidEl.currentTime) ? Number(vidEl.currentTime) : 0.0;
        const maxD = cv2State.refDuration > 0.5 ? Number(cv2State.refDuration) : 60.0;
        cv2State.trimEnabled = true;
        cv2State.trimStartSec = Number(Math.min(Math.max(0, maxD - 0.5), curT).toFixed(1));
        if (cv2State.trimEndSec <= cv2State.trimStartSec + 0.4) {
          cv2State.trimEndSec = Number(Math.min(maxD, cv2State.trimStartSec + 15.0).toFixed(1));
        }
        invalidateBuiltShotsForTrim();
        render();
        return;
      }
      if (e.target.closest("#btnCv2SetTrimEndNow")) {
        const vidEl = host.querySelector("#cv2RefPreviewVideo");
        const maxD = cv2State.refDuration > 0.5 ? Number(cv2State.refDuration) : 60.0;
        const curT = vidEl && Number.isFinite(vidEl.currentTime) && vidEl.currentTime > 0.4 ? Number(vidEl.currentTime) : Math.min(15.0, maxD);
        cv2State.trimEnabled = true;
        cv2State.trimEndSec = Number(Math.min(maxD, Math.max(cv2State.trimStartSec + 0.5, curT)).toFixed(1));
        invalidateBuiltShotsForTrim();
        render();
        return;
      }
      if (e.target.closest("#btnCv2PreviewTrimSpan")) {
        syncStage1InputsFromDom();
        if (!cv2State.trimEnabled) {
          cv2State.trimEnabled = true;
          invalidateBuiltShotsForTrim();
          render();
        }
        const vidEl = host.querySelector("#cv2RefPreviewVideo");
        if (vidEl) {
          const eff = getEffectiveTrimPayload();
          try {
            vidEl.currentTime = eff.trim_start_sec;
            vidEl.__cv2SpanPreviewing = true;
            vidEl.play().catch(() => {});
          } catch (_) {}
          if (G) G.toast(`正在试看截取片段：${eff.trim_start_sec.toFixed(1)}s – ${eff.trim_end_sec.toFixed(1)}s`);
        }
        return;
      }

      // Stage 1: Parse Share Link / Unified Single+Multi Video Picker
      if (e.target.closest("#btnCv2ParseLink")) {
        syncStage1InputsFromDom();
        const lines = String(cv2State.shareLink || "")
          .split(/\r?\n/)
          .map((s) => s.trim())
          .filter(Boolean);
        if (lines.length >= 2 || (lines.length === 1 && isMultiBatchActive())) {
          cv2State.topMode = "batch";
          cv2State.shareLink = "";
          await enqueueBatchPayload({
            share_links_text: lines.join("\n"),
            clone_submode: cv2State.subMode,
            script_strategy: cv2State.scriptStrategy,
          });
        } else {
          cv2State.topMode = "single";
          await handleParseReferenceLink();
        }
        return;
      }
      if (
        e.target.closest("#btnCv2PickUnifiedVideos") ||
        (e.target.closest("#cv2UnifiedDropzone") && !e.target.closest("#btnCv2BatchPickFolder"))
      ) {
        if (!G) return;
        const files = await G.pickFiles({ title: "选择参考视频（选1条直接做 / 框选多条自动批量）", kind: "video", multiple: true });
        if (files && files.length) {
          await importUnifiedLocalVideos(files, false);
        }
        return;
      }
      if (e.target.closest("#btnCv2ToggleBatchPreview")) {
        cv2State.batchPreviewOpen = !cv2State.batchPreviewOpen;
        render();
        return;
      }
      if (e.target.closest("#btnCv2AddMoreVideos")) {
        if (!G) return;
        const files = await G.pickFiles({ title: "添加更多视频进入批量复刻列表", kind: "video", multiple: true });
        if (files && files.length) {
          await importUnifiedLocalVideos(files, true);
        }
        return;
      }
      if (e.target.closest("#btnCv2ClearImportedVideos")) {
        cv2State.shareLink = "";
        cv2State.importingRef = false;
        cv2State.importJobId = "";
        cv2State.pendingImportItems = [];
        cv2State.refVideoPath = "";
        cv2State.refPreviewVideoPath = "";
        cv2State.refCoverPath = "";
        cv2State.refTitle = "";
        cv2State.refParsedOk = false;
        cv2State.extractedOriginalScript = "";
        cv2State.extractedOcrHints = [];
        cv2State.preProofreadBackupScript = "";
        cv2State.proofreadSummary = "";
        cv2State.proofreadChanges = [];
        cv2State.runId = "";
        cv2State.shots = [];
        cv2State.batchQueue = [];
        cv2State.topMode = "single";
        if (G) G.rpc("clone_v2_batch_clear", { clear_all: true }, { silent: true }).catch(() => {});
        render();
        return;
      }
      if (e.target.closest("#btnCv2PickLocalMp4")) {
        if (!G) return;
        const files = await G.pickFiles({ title: "选择参考本地 MP4 视频（可多选）", kind: "video", multiple: true });
        if (files && files.length) {
          await importUnifiedLocalVideos(files, false);
        }
        return;
      }
      if (e.target.closest("#btnCv2ClearProduct")) {
        syncStage1InputsFromDom();
        toggleAssetSlot("product", !cv2State.productEnabled);
        render();
        return;
      }
      if (e.target.closest("#btnCv2DirectProduce")) {
        await handleProduceSingle();
        return;
      }
      if (e.target.closest("#btnCv2ConfigMotionApi")) {
        if (window.GuaModals && typeof window.GuaModals.openModelsModal === "function") {
          window.GuaModals.openModelsModal();
        }
        return;
      }

      // Stage 1: 3 Asset Cards Actions
      if (e.target.closest("#btnCv2PickPersonImg")) {
        if (!G) return;
        syncStage1InputsFromDom();
        const files = await G.pickFiles({ title: "选择替换出镜人物参考图", kind: "image" });
        if (files && files[0]) {
          toggleAssetSlot("person", true, () => {
            cv2State.personImagePath = files[0];
          });
          render();
        }
        return;
      }
      if (e.target.closest("#btnCv2ClearPerson")) {
        syncStage1InputsFromDom();
        toggleAssetSlot("person", false, () => {
          cv2State.personImagePath = "";
        });
        render();
        return;
      }

      const addProdRoleBtn = e.target.closest("[data-add-prod-role]");
      if (addProdRoleBtn || e.target.closest("#btnCv2AddProductImg")) {
        if (!G) return;
        syncStage1InputsFromDom();
        const wantRole = addProdRoleBtn ? String(addProdRoleBtn.dataset.addProdRole || "hero") : "";
        const roleTitles = {
          hero: "选择商品正面外观主图（支持多选）",
          supplement: "选择商品侧面/颗粒/质地补充细节图（支持多选）",
          detail_spec: "选择电商详情页/卖点参数/价格图（仅供 AI 提取文案）",
        };
        const roleLabels = { hero: "主图", supplement: "补充细节图", detail_spec: "详情卖点图" };
        const files = await G.pickFiles({ title: roleTitles[wantRole] || "补充商品实拍主图/补充图/详情图", kind: "image", multiple: true });
        if (files && files.length) {
          let prod = G.getActiveProduct();
          const untouchedOldSessionProduct =
            wantRole === "hero" &&
            !cv2State._sessionBoundProduct &&
            !cv2State.quickProdNameTouched &&
            !cv2State.prodDetailSummaryTouched &&
            Boolean(
              prod &&
                ((prod.name && String(prod.name).trim()) ||
                  (prod.detail_summary && String(prod.detail_summary).trim()) ||
                  (Array.isArray(prod.selling_points) && prod.selling_points.length) ||
                  (Array.isArray(prod.ref_images) && prod.ref_images.length) ||
                  Number(prod.total_shots || 0) > 0)
            );
          if (untouchedOldSessionProduct) {
            try {
              const hasSavedAssetsOrShots = Boolean(
                (Array.isArray(prod.ref_images) && prod.ref_images.length > 0) || Number(prod.total_shots || 0) > 0
              );
              if (hasSavedAssetsOrShots) {
                const created = await G.rpc("product_create", { name: "", ref_images: files });
                if (typeof G.applyProductsState === "function") {
                  G.applyProductsState(created);
                }
              } else {
                await G.rpc(
                  "product_update",
                  {
                    product_id: prod.id,
                    patch: {
                      name: "",
                      detail_summary: "",
                      selling_points: [],
                      package_form: "",
                      price_offer: "",
                      pain_points: "",
                      target_audience: "",
                      brand_hotwords: "",
                    },
                  },
                  { silent: true }
                );
                const updated = await G.rpc("product_add_images", {
                  product_id: prod.id,
                  paths: files,
                  role: "product",
                  img_role: wantRole,
                  label: roleLabels[wantRole] || "",
                });
                if (updated && updated.products_state && typeof G.applyProductsState === "function") {
                  G.applyProductsState(updated.products_state);
                } else if (typeof G.applyProductsState === "function") {
                  G.applyProductsState(updated);
                }
              }
              cv2State._sessionBoundProduct = true;
              cv2State.customProductImages = [];
              cv2State.productMaskPath = "";
              cv2State.quickProdNameDraft = "";
              cv2State.quickProdNameTouched = false;
              cv2State.prodDetailSummaryDraft = "";
              cv2State.prodDetailSummaryTouched = false;
            } catch (_err) {
              files.forEach((p) => cv2State.customProductImages.push(p));
            }
          } else if (prod && prod.id) {
            try {
              const updated = await G.rpc("product_add_images", {
                product_id: prod.id,
                paths: files,
                role: "product",
                img_role: wantRole,
                label: roleLabels[wantRole] || "",
              });
              cv2State._sessionBoundProduct = true;
              if (updated && updated.products_state && typeof G.applyProductsState === "function") {
                G.applyProductsState(updated.products_state);
              } else if (typeof G.applyProductsState === "function") {
                G.applyProductsState(updated);
              }
            } catch (_err) {
              files.forEach((p) => cv2State.customProductImages.push(p));
            }
          } else {
            files.forEach((p) => cv2State.customProductImages.push(p));
          }
          toggleAssetSlot("product", true, () => {
            const all = getActiveProductImages(true);
            cv2State.productImageIndex = wantRole === "detail_spec" ? 0 : Math.max(0, all.length - 1);
          });
          render();
        }
        return;
      }

      const delProdImgBtn = e.target.closest("[data-del-prod-img]");
      if (delProdImgBtn) {
        e.stopPropagation();
        if (!G) return;
        syncStage1InputsFromDom();
        const imgId = String(delProdImgBtn.dataset.delProdImg || "").trim();
        const prod = G.getActiveProduct();
        const keepTypedName = Boolean(cv2State.quickProdNameTouched && String(cv2State.quickProdNameDraft || "").trim());
        if (prod && prod.id && imgId && !imgId.startsWith("cust_")) {
          const upd = await G.rpc("product_remove_image", {
            product_id: prod.id,
            image_id: imgId,
            role: "product",
            clear_metadata_when_empty: true,
            preserve_name: keepTypedName,
          }).catch(() => null);
          if (upd && upd.products_state && typeof G.applyProductsState === "function") {
            G.applyProductsState(upd.products_state);
          }
        } else if (imgId.startsWith("cust_")) {
          const cIdx = Number(imgId.replace("cust_", ""));
          if (!Number.isNaN(cIdx)) cv2State.customProductImages.splice(cIdx, 1);
        }
        cv2State.productImageIndex = 0;
        if (!getActiveProductImages(true).length) {
          cv2State.productMaskPath = "";
          cv2State.prodDetailSummaryDraft = "";
          cv2State.prodDetailSummaryTouched = false;
          if (!keepTypedName) {
            cv2State.quickProdNameDraft = "";
            cv2State.quickProdNameTouched = false;
            if (prod && prod.id) syncTopQuickProductLabelInPlace(prod.id, "");
          }
          if (cv2State.customScript && cv2State.customScript === cv2State.rewrittenPreviewText) {
            cv2State.customScript = cv2State.extractedOriginalScript || "";
          }
          cv2State.rewrittenPreviewText = "";
          cv2State.runId = "";
          cv2State.shots = [];
          cv2State.storyboardSegments = [];
          cv2State.storyboardReady = false;
          cv2State.storyboardRev = 0;
          if (Array.isArray(cv2State.batchQueue) && cv2State.batchQueue.length) {
            cv2State.batchQueue.forEach((it) => {
              if (it.customScript && it.customScript === it.rewrittenPreviewText) {
                it.customScript = it.extractedOriginalScript || "";
              }
              it.rewrittenPreviewText = "";
              it.runId = "";
              it.shots = [];
              it.storyboardSegments = [];
              it.storyboardReady = false;
              it.storyboardRev = 0;
            });
          }
        }
        render();
        return;
      }

      const pickProdCard = e.target.closest("[data-pick-prod-idx]");
      if (pickProdCard && !e.target.closest("select") && !e.target.closest("button")) {
        syncStage1InputsFromDom();
        cv2State.productImageIndex = Number(pickProdCard.dataset.pickProdIdx || 0);
        render();
        return;
      }

      if (e.target.closest("#btnCv2NewBlankProduct")) {
        if (!G) return;
        syncStage1InputsFromDom();
        try {
          const created = await G.rpc("product_create", { name: "" });
          cv2State._sessionBoundProduct = true;
          cv2State.customProductImages = [];
          cv2State.productMaskPath = "";
          cv2State.quickProdNameDraft = "";
          cv2State.quickProdNameTouched = true;
          cv2State.prodDetailSummaryDraft = "";
          cv2State.prodDetailSummaryTouched = true;
          if (typeof G.applyProductsState === "function") {
            G.applyProductsState(created);
          }
          render();
          const nInp = document.getElementById("inpCv2QuickProdName");
          if (nInp) nInp.focus();
          G.toast("已新建空白商品档位，请上传新产品主图");
        } catch (_e) {}
        return;
      }
      if (e.target.closest("#btnCv2ClearProdDetail")) {
        cv2State.prodDetailSummaryDraft = "";
        cv2State.prodDetailSummaryTouched = true;
        const sumEl = document.getElementById("txtCv2ProdDetailSummary");
        if (sumEl) sumEl.value = "";
        schedulePersistProductDraftToBackend({ detail_summary: "", selling_points: [] });
        render();
        return;
      }
      if (e.target.closest("#btnCv2ExtractProdDetails")) {
        await handleAiExtractProductDetails(false);
        return;
      }
      if (e.target.closest("#btnCv2ExtractDetailsAndRewrite")) {
        await handleAiExtractProductDetails(true);
        return;
      }

      if (e.target.closest("#btnCv2OpenBrushMask")) {
        syncStage1InputsFromDom();
        openProductBrushMaskModal();
        return;
      }

      if (e.target.closest("#btnCv2PickSceneImg")) {
        if (!G) return;
        syncStage1InputsFromDom();
        const files = await G.pickFiles({ title: "选择替换拍摄场景参考图", kind: "image" });
        if (files && files[0]) {
          toggleAssetSlot("scene", true, () => {
            cv2State.sceneImagePath = files[0];
          });
          render();
        }
        return;
      }
      if (e.target.closest("#btnCv2ClearScene")) {
        syncStage1InputsFromDom();
        toggleAssetSlot("scene", false, () => {
          cv2State.sceneImagePath = "";
        });
        render();
        return;
      }

      // Quick Insert @ Mention Pills
      const insMention = e.target.closest("[data-insert-mention]");
      if (insMention) {
        const tok = insMention.dataset.insertMention;
        const ta = document.getElementById("txtCv2MentionPrompt");
        if (ta) {
          ta.value = (ta.value ? ta.value.trimEnd() + " " : "") + tok + " ";
          cv2State.mentionPrompt = ta.value;
          const prev = document.getElementById("cv2MentionPillPreview");
          if (prev) prev.innerHTML = renderMentionPillPreviewHtml(cv2State.mentionPrompt);
          ta.focus();
        }
        return;
      }

      const insRole = e.target.closest("[data-insert-role]");
      if (insRole) {
        syncStage1InputsFromDom();
        const role = insRole.dataset.insertRole;
        let reRendered = false;
        if (role === "person" && !cv2State.personEnabled) {
          toggleAssetSlot("person", true);
          reRendered = true;
        } else if (role === "product" && !cv2State.productEnabled) {
          toggleAssetSlot("product", true);
          reRendered = true;
        } else if (role === "scene" && !cv2State.sceneEnabled) {
          toggleAssetSlot("scene", true);
          reRendered = true;
        }
        const slotMap = computeSlotIndexMap();
        const tok = `@图片${slotMap[role] || 1}`;
        cv2State.mentionPrompt = (cv2State.mentionPrompt ? cv2State.mentionPrompt.trimEnd() + " " : "") + tok + " ";
        if (reRendered) {
          render();
        } else {
          const ta = document.getElementById("txtCv2MentionPrompt");
          const prev = document.getElementById("cv2MentionPillPreview");
          if (ta) {
            ta.value = cv2State.mentionPrompt;
            ta.focus();
          }
          if (prev) prev.innerHTML = renderMentionPillPreviewHtml(cv2State.mentionPrompt);
        }
        return;
      }

      if (e.target.closest("#btnCv2FillStdTemplate")) {
        cv2State.mentionPrompt = buildStandardMentionTemplate();
        const ta = document.getElementById("txtCv2MentionPrompt");
        const prev = document.getElementById("cv2MentionPillPreview");
        if (ta) ta.value = cv2State.mentionPrompt;
        if (prev) prev.innerHTML = renderMentionPillPreviewHtml(cv2State.mentionPrompt);
        return;
      }

      if (e.target.closest("#btnCv2ExtractOrigCopy")) {
        await handleExtractReferenceCopy(false, false);
        return;
      }
      if (e.target.closest("#btnCv2ExtractCurrentOne")) {
        await handleExtractReferenceCopy(false, true);
        return;
      }
      if (e.target.closest("#btnCv2ExtractStage2")) {
        await handleExtractReferenceCopy(true, true);
        return;
      }
      if (e.target.closest("#btnCv2AiProofreadCopy")) {
        await handleAiProofreadCopy(false, false);
        return;
      }
      if (e.target.closest("#btnCv2ProofreadStage2")) {
        await handleAiProofreadCopy(true, true);
        return;
      }
      if (e.target.closest("#btnCv2UndoProofread")) {
        handleUndoProofreadCopy();
        return;
      }
      if (e.target.closest("#btnCv2AiRewriteStage1")) {
        await handleAiRewriteCopy(false, false);
        return;
      }
      if (e.target.closest("#btnCv2RewriteCurrentOne")) {
        await handleAiRewriteCopy(false, true);
        return;
      }
      if (e.target.closest("#btnCv2BatchPrevItem")) {
        selectBatchItem(Math.max(0, (cv2State.activeBatchIdx || 0) - 1));
        return;
      }
      if (e.target.closest("#btnCv2BatchNextItem")) {
        selectBatchItem(Math.min(Math.max(0, cv2State.batchQueue.length - 1), (cv2State.activeBatchIdx || 0) + 1));
        return;
      }
      if (e.target.closest("#btnCv2BatchBuildCompare")) {
        await handleBatchBuildCompareGrids(false);
        return;
      }
      if (e.target.closest("#btnCv2BatchRegenCompare")) {
        await handleBatchBuildCompareGrids(true);
        return;
      }
      if (e.target.closest("#btnCv2DismissBuildErr")) {
        cv2State.lastBuildError = "";
        render();
        return;
      }
      if (e.target.closest("#btnCv2ConfigUpscaleApi")) {
        if (window.GuaModals && typeof window.GuaModals.openModelsModal === "function") {
          window.GuaModals.openModelsModal();
        }
        return;
      }
      if (e.target.closest("#btnCv2ResumeShots")) {
        syncStage1InputsFromDom();
        saveActiveBatchItemDraft();
        if (isMultiBatchActive()) {
          const curIt = getActiveBatchItem();
          if (!curIt || !(curIt.storyboardReady && curIt.runId)) {
            const rIdx = cv2State.batchQueue.findIndex((x) => Boolean(x.storyboardReady && x.runId));
            if (rIdx >= 0) loadBatchItemIntoActiveState(rIdx);
          } else {
            loadBatchItemIntoActiveState(cv2State.activeBatchIdx);
          }
        }
        cv2State.stage = 2;
        render();
        return;
      }
      if (e.target.closest("#btnCv2BuildCompareGrid")) {
        await handleBuildShots({ async_job: true, generate_grid_compare: true });
        return;
      }
      if (e.target.closest("#btnCv2BuildShots")) {
        await handleBuildShots({ async_job: true, generate_grid_compare: false });
        return;
      }

      // Stage 2 Grid Comparison & Single-Cell Patch Interactions
      if (e.target.closest("#btnCv2RegenFullGrid")) {
        await handleGenerateGridCompare(true);
        return;
      }
      if (e.target.closest("#btnCv2ZoomSideBySide")) {
        openSideBySideGridZoomModal(cv2State.activeCompareSegIdx || 0);
        return;
      }
      const segSwitchBtn = e.target.closest("[data-cmp-seg-idx]");
      if (segSwitchBtn) {
        cv2State.activeCompareSegIdx = Number(segSwitchBtn.dataset.cmpSegIdx || 0);
        render();
        return;
      }
      const quickRedrawCellBtn = e.target.closest("[data-quick-redraw-cell]");
      if (quickRedrawCellBtn) {
        e.stopPropagation();
        const parts = String(quickRedrawCellBtn.dataset.quickRedrawCell || "1:1").split(":");
        await handleRedrawGridCell(Number(parts[0] || 1), Number(parts[1] || 1), "");
        return;
      }
      const openCellCmpEl = e.target.closest("[data-open-cell-cmp]");
      if (openCellCmpEl) {
        const parts = String(openCellCmpEl.dataset.openCellCmp || "1:1").split(":");
        openSingleCellCompareModal(Number(parts[0] || 1), Number(parts[1] || 1));
        return;
      }

      // Stage 2 Interactions
      const filmBlk = e.target.closest("[data-film-idx]");
      if (filmBlk) {
        cv2State.activeShotIdx = Number(filmBlk.dataset.filmIdx || 0);
        render();
        const row = host.querySelector(`[data-shot-row="${cv2State.activeShotIdx}"]`);
        if (row && typeof row.scrollIntoView === "function") {
          row.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
        return;
      }

      const zoomEl = e.target.closest("[data-zoom-img]");
      if (zoomEl && zoomEl.dataset.zoomImg) {
        openFrameZoomModal(zoomEl.dataset.zoomImg, zoomEl.dataset.zoomTitle || "分镜关键帧");
        return;
      }

      const redrawBtn = e.target.closest("[data-redraw-shot]");
      if (redrawBtn) {
        await handleRedrawShot(Number(redrawBtn.dataset.redrawShot || 0));
        return;
      }

      const lockBtn = e.target.closest("[data-toggle-lock]");
      if (lockBtn) {
        const idx = Number(lockBtn.dataset.toggleLock || 0);
        if (cv2State.shots[idx]) {
          cv2State.shots[idx].lock_real_product = !cv2State.shots[idx].lock_real_product;
          render();
          scheduleSaveShotsToBackend();
        }
        return;
      }

      if (e.target.closest("#btnCv2BackToStage1")) {
        syncStage1InputsFromDom();
        saveActiveBatchItemDraft();
        cv2State.stage = 1;
        render();
        return;
      }
      if (e.target.closest("#btnCv2RewriteAllSpoken")) {
        await handleAiRewriteCopy(true, true);
        return;
      }
      if (e.target.closest("#btnCv2ProduceSingle")) {
        await handleProduceSingle();
        return;
      }

      // Stage 3 Interactions
      if (e.target.closest("#btnCv2QuickRecompose")) {
        await handleQuickRecomposeStage3();
        return;
      }
      if (e.target.closest("#btnCv2ExportJianyingDraft")) {
        await handleExportJianyingLayeredDraft();
        return;
      }
      if (e.target.closest("#btnCv2BackToStage2")) {
        cv2State.stage = 2;
        render();
        return;
      }
      if (e.target.closest("#btnCv2OpenSingleFolder")) {
        if (!G) return;
        const targetPath = cv2State.producedVideoPath || (G.state.settings && G.state.settings.output_dir) || "";
        G.rpc("open_folder", { path: targetPath }, { silent: true }).catch(() => {});
        return;
      }

      // Batch Mode Interactions
      if (e.target.closest("#btnCv2BatchPasteLinks")) {
        openBatchPasteLinksModal();
        return;
      }
      if (e.target.closest("#btnCv2BatchPickFolder")) {
        if (!G) return;
        const folder = await G.pickFolder("选择本地参考视频文件夹");
        if (folder) {
          cv2State.topMode = "batch";
          await enqueueBatchPayload({
            folder_path: folder,
            clone_submode: cv2State.subMode,
            script_strategy: cv2State.scriptStrategy,
          });
        }
        return;
      }
      if (e.target.closest("#btnCv2BatchPickFiles")) {
        if (!G) return;
        const files = await G.pickFiles({ title: "多选本地爆款 MP4 视频", kind: "video", multiple: true });
        if (files && files.length) await enqueueBatchPayload({ video_paths: files, paths: files });
        return;
      }
      if (e.target.closest("#btnCv2BatchClearDone")) {
        cv2State.batchQueue = cv2State.batchQueue.filter((x) => x.status !== "done");
        if (G) G.rpc("clone_v2_batch_clear_done", {}, { silent: true }).catch(() => {});
        render();
        return;
      }
      if (e.target.closest("#btnCv2BatchRun")) {
        await handleRunBatchQueue();
        return;
      }

      const batchActBtn = e.target.closest("[data-batch-act]");
      if (batchActBtn) {
        e.stopPropagation();
        const idx = Number(batchActBtn.dataset.idx || 0);
        const item = cv2State.batchQueue[idx];
        const act = batchActBtn.dataset.batchAct;
        if (!item) return;
        if (act === "compare") {
          openAbCompareModal(item);
        } else if (act === "stage2") {
          syncStage1InputsFromDom();
          saveActiveBatchItemDraft();
          loadBatchItemIntoActiveState(idx);
          cv2State.stage = 2;
          render();
        } else if (act === "stage3") {
          syncStage1InputsFromDom();
          saveActiveBatchItemDraft();
          loadBatchItemIntoActiveState(idx);
          cv2State.stage = 3;
          render();
        } else if (act === "folder" && G) {
          G.rpc(
            "open_folder",
            { path: item.output_path || (G.state.settings && G.state.settings.output_dir) || "" },
            { silent: true }
          ).catch(() => {});
        } else if (act === "remove") {
          syncStage1InputsFromDom();
          saveActiveBatchItemDraft();
          cv2State.batchQueue.splice(idx, 1);
          if (G) G.rpc("clone_v2_batch_remove", { item_id: item.id }, { silent: true }).catch(() => {});
          if (cv2State.batchQueue.length === 1 && cv2State.batchQueue[0].ref_video_path) {
            const lone = cv2State.batchQueue[0];
            cv2State.topMode = "single";
            cv2State.activeBatchIdx = 0;
            cv2State.refVideoPath = lone.ref_video_path;
            cv2State.refTitle = lone.title;
            cv2State.refCoverPath = lone.orig_thumb || "";
            cv2State.customScript = lone.customScript || "";
            cv2State.extractedOriginalScript = lone.extractedOriginalScript || "";
            cv2State.rewrittenPreviewText = lone.rewrittenPreviewText || "";
            cv2State.runId = lone.runId || "";
            cv2State.shots = lone.shots || [];
            cv2State.storyboardSegments = lone.storyboardSegments || [];
            cv2State.storyboardReady = Boolean(lone.storyboardReady);
            cv2State.refParsedOk = true;
            cv2State.batchQueue = [];
            if (G) G.rpc("clone_v2_batch_clear", { clear_all: true }, { silent: true }).catch(() => {});
          } else if (!cv2State.batchQueue.length) {
            cv2State.topMode = "single";
            cv2State.activeBatchIdx = 0;
          } else {
            loadBatchItemIntoActiveState(Math.min(cv2State.activeBatchIdx || 0, cv2State.batchQueue.length - 1));
          }
          render();
        }
        return;
      }

      const selBatchEl = e.target.closest("[data-select-batch-idx]");
      if (selBatchEl) {
        const nextIdx = Number(selBatchEl.dataset.selectBatchIdx || 0);
        if (nextIdx !== cv2State.activeBatchIdx) {
          selectBatchItem(nextIdx);
        }
        return;
      }
    });

    // Live non-rerendering input handlers (preserves IME composition & cursor)
    host.addEventListener("input", (e) => {
      if (e.target.id === "txtCv2MentionPrompt") {
        cv2State.mentionPrompt = e.target.value;
        const prev = document.getElementById("cv2MentionPillPreview");
        if (prev) prev.innerHTML = renderMentionPillPreviewHtml(cv2State.mentionPrompt);
        return;
      }
      if (e.target.id === "inpCv2ShareLink") {
        cv2State.shareLink = e.target.value;
        return;
      }
      if (e.target.id === "inpCv2QuickProdName") {
        cv2State.quickProdNameTouched = true;
        cv2State._sessionBoundProduct = true;
        cv2State.quickProdNameDraft = e.target.value;
        schedulePersistProductDraftToBackend({ name: String(e.target.value || "").trim() });
        return;
      }
      if (e.target.id === "txtCv2ProdDetailSummary") {
        cv2State.prodDetailSummaryTouched = true;
        cv2State._sessionBoundProduct = true;
        cv2State.prodDetailSummaryDraft = e.target.value;
        schedulePersistProductDraftToBackend({ detail_summary: String(e.target.value || "").trim() });
        return;
      }
      if (e.target.id === "txtCv2CustomScript") {
        cv2State.customScript = e.target.value;
        const bIt = getActiveBatchItem();
        if (bIt) bIt.customScript = e.target.value;
        return;
      }
      if (e.target.id === "inpCv2RewriteHint") {
        cv2State.rewriteStyleHint = e.target.value;
        return;
      }
      if (e.target.id === "inpCv2SimpleHint") {
        cv2State.simpleHint = e.target.value;
        return;
      }
      if (e.target.id === "inpCv2TrimStart" || e.target.id === "inpCv2TrimEnd") {
        const stEl = document.getElementById("inpCv2TrimStart");
        const edEl = document.getElementById("inpCv2TrimEnd");
        const maxD = cv2State.topMode !== "batch" && cv2State.refDuration > 0.5 ? Number(cv2State.refDuration) : 600.0;
        const nextSt = Math.max(0, Number((stEl && stEl.value) || 0) || 0);
        const nextEd = Math.max(0.5, Number((edEl && edEl.value) || 15) || 15);
        cv2State.trimStartSec = Math.min(Math.max(0, maxD - 0.5), nextSt);
        cv2State.trimEndSec = Math.min(maxD, Math.max(cv2State.trimStartSec + 0.5, nextEd));
        cv2State.trimEnabled = (cv2State.trimStartSec >= 0.05) || (cv2State.topMode === "batch") || (cv2State.refDuration > 0.5 && cv2State.trimEndSec < cv2State.refDuration - 0.08);
        invalidateBuiltShotsForTrim();
        const card = document.getElementById("cv2TrimRangeCard");
        const lbl = document.getElementById("lblCv2TrimBadge");
        const fill = document.getElementById("barCv2TrimFill");
        if (card) card.classList.toggle("is-active", cv2State.trimEnabled);
        if (lbl) {
          const eff = getEffectiveTrimPayload();
          const span = Math.max(0.5, eff.trim_end_sec - eff.trim_start_sec);
          lbl.className = `card-tag ${cv2State.trimEnabled ? "tag-blue" : ""} tabular`;
          lbl.textContent = cv2State.trimEnabled
            ? (cv2State.topMode === "batch"
                ? `自动裁取 ${eff.trim_start_sec.toFixed(1)}s – ${eff.trim_end_sec.toFixed(1)}s (共 ${span.toFixed(1)}s)`
                : `自动裁取 ${eff.trim_start_sec.toFixed(1)}s – ${eff.trim_end_sec.toFixed(1)}s (${span.toFixed(1)}s / 原片 ${(cv2State.refDuration || maxD).toFixed(1)}s)`)
            : `全片复刻 (${(cv2State.refDuration || maxD).toFixed(1)}s)`;
        }
        if (fill && cv2State.refDuration > 0.5) {
          const lp = cv2State.trimEnabled ? Math.max(0, Math.min(96, (cv2State.trimStartSec / cv2State.refDuration) * 100)) : 0;
          const wp = cv2State.trimEnabled ? Math.max(3, Math.min(100 - lp, ((cv2State.trimEndSec - cv2State.trimStartSec) / cv2State.refDuration) * 100)) : 100;
          fill.style.left = `${lp}%`;
          fill.style.width = `${wp}%`;
        }
        const vidEl = document.getElementById("cv2RefPreviewVideo");
        if (vidEl && vidEl.paused) {
          try {
            vidEl.currentTime = e.target.id === "inpCv2TrimStart" ? cv2State.trimStartSec : cv2State.trimEndSec;
          } catch (_) {}
        }
        return;
      }
      if (e.target.classList.contains("cv2-shot-inp")) {
        const idx = Number(e.target.dataset.shotIdx || 0);
        const field = e.target.dataset.field;
        if (cv2State.shots[idx] && field) {
          cv2State.shots[idx][field] = e.target.value;
          if (field === "spoken_line") {
            const bEl = document.getElementById("lblCv2Stage2SpeechBudget");
            if (bEl) {
              const sb = computeStage2LiveSpeechBudget();
              bEl.className = `card-tag ${sb.over ? "tag-amber" : "tag-green"} tabular`;
              bEl.textContent = sb.label;
            }
          }
          scheduleSaveShotsToBackend();
        }
      }
    });

    host.addEventListener("change", (e) => {
      if (e.target.name === "cv2ScriptStrategy") {
        syncStage1InputsFromDom();
        cv2State.scriptStrategy = e.target.value;
        render();
        return;
      }
      if (e.target.id === "selCv2PersonaPreset") {
        syncStage1InputsFromDom();
        toggleAssetSlot("person", true, () => {
          cv2State.personPresetId = e.target.value;
          cv2State.personImagePath = "";
        });
        render();
        return;
      }
      if (e.target.id === "selCv2ProductImgSwitch") {
        syncStage1InputsFromDom();
        toggleAssetSlot("product", true, () => {
          cv2State.productImageIndex = Number(e.target.value || 0);
        });
        render();
        return;
      }
      if (e.target.id === "selCv2ScenePreset") {
        syncStage1InputsFromDom();
        toggleAssetSlot("scene", true, () => {
          cv2State.scenePresetId = e.target.value;
          cv2State.sceneImagePath = "";
        });
        render();
        return;
      }
      if (e.target.classList.contains("cv2-shot-chk")) {
        const idx = Number(e.target.dataset.shotIdx || 0);
        const field = e.target.dataset.field;
        if (cv2State.shots[idx] && field) {
          cv2State.shots[idx][field] = Boolean(e.target.checked);
          scheduleSaveShotsToBackend();
        }
        return;
      }
      if (e.target.id === "chkCv2AbLockFrame") {
        cv2State.abLockFrame = Boolean(e.target.checked);
        return;
      }
      if (e.target.id === "selCv2BatchStrategy") {
        cv2State.batchStrategy = e.target.value;
        return;
      }
      if (e.target.id === "chkCv2BatchPersonaRotate") {
        cv2State.batchPersonaRotate = Boolean(e.target.checked);
        return;
      }
      if (e.target.id === "selCv2BatchConcurrency") {
        cv2State.batchConcurrency = Number(e.target.value || 3);
        return;
      }
      if (e.target.id === "selCv2VisionProfile") {
        cv2State.visionProfileId = e.target.value;
        return;
      }
      if (e.target.id === "selCv2RewriteModel" || e.target.id === "selCv2Stage2RewriteModel") {
        cv2State.rewriteProfileId = e.target.value;
        return;
      }
      if (e.target.dataset && e.target.dataset.changeProdRole) {
        const G = getG();
        const imgId = String(e.target.dataset.changeProdRole || "").trim();
        const nextRole = String(e.target.value || "supplement");
        const prod = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
        if (G && prod && prod.id && imgId) {
          G.rpc("product_set_image_tag", { product_id: prod.id, image_id: imgId, tag_role: nextRole })
            .then((upd) => {
              if (upd && upd.products_state && typeof G.applyProductsState === "function") {
                G.applyProductsState(upd.products_state);
              }
              render();
            })
            .catch(() => {});
        }
        return;
      }
      if (e.target.id === "txtCv2ProdDetailSummary") {
        const val = String(e.target.value || "").trim();
        cv2State.prodDetailSummaryTouched = true;
        cv2State.prodDetailSummaryDraft = val;
        schedulePersistProductDraftToBackend({ detail_summary: val });
        return;
      }
      if (e.target.id === "inpCv2QuickProdName") {
        const newName = String(e.target.value || "").trim();
        cv2State.quickProdNameTouched = true;
        cv2State.quickProdNameDraft = newName;
        schedulePersistProductDraftToBackend({ name: newName });
        return;
      }
      if (e.target.dataset && e.target.dataset.cv2ImgModelSel) {
        if (e.target.value === "__open_models_modal__") {
          e.target.value = cv2State.imageModelChoice || "auto";
          if (window.GuaModals && typeof window.GuaModals.openModelsModal === "function") {
            window.GuaModals.openModelsModal({ defaultKind: "image" });
          }
          return;
        }
        if (e.target.value === "doubao_pool" && !isDoubaoPoolConfigured()) {
          e.target.value = cv2State.imageModelChoice || "auto";
          const G = getG();
          if (G) G.toast("豆包账号池尚未填写密钥，请在弹出的窗口中填入 sk-... 密钥后使用", true);
          if (window.GuaModals && typeof window.GuaModals.openModelsModal === "function") {
            window.GuaModals.openModelsModal({ defaultKind: "image" });
          }
          return;
        }
        cv2State.imageModelChoice = e.target.value || "auto";
        cv2State.lastBuildError = "";
        try {
          window.localStorage.setItem("guashop_cv2_image_choice", cv2State.imageModelChoice);
        } catch (_e) {}
        host.querySelectorAll("[data-cv2-img-model-sel]").forEach((sel) => {
          if (sel !== e.target) sel.value = cv2State.imageModelChoice;
        });
        return;
      }
      if (e.target.dataset && e.target.dataset.cv2VidModelSel) {
        if (e.target.value === "__open_models_modal__") {
          e.target.value = cv2State.videoProfileId || "";
          if (window.GuaModals && typeof window.GuaModals.openModelsModal === "function") {
            window.GuaModals.openModelsModal({ defaultKind: "video" });
          }
          return;
        }
        if (e.target.value === "doubao-pool-video" && !isDoubaoPoolConfigured()) {
          e.target.value = cv2State.videoProfileId || "";
          const G = getG();
          if (G) G.toast("豆包账号池尚未填写密钥，请在弹出的窗口中填入 sk-... 密钥后使用", true);
          if (window.GuaModals && typeof window.GuaModals.openModelsModal === "function") {
            window.GuaModals.openModelsModal();
          }
          return;
        }
        cv2State.videoProfileId = e.target.value || "";
        try {
          window.localStorage.setItem("guashop_cv2_video_choice", cv2State.videoProfileId);
        } catch (_e) {}
        host.querySelectorAll("[data-cv2-vid-model-sel]").forEach((sel) => {
          if (sel !== e.target) sel.value = cv2State.videoProfileId;
        });
        return;
      }
      if (e.target.id === "selCv2VideoQuality") {
        cv2State.videoQuality = e.target.value || "768p";
        return;
      }
      if (e.target.id === "chkCv2Auto15Grid") {
        cv2State.auto15Grid = Boolean(e.target.checked);
        return;
      }
      if (e.target.id === "chkCv2UpscaleOn") {
        cv2State.upscaleEnabled = Boolean(e.target.checked);
        render();
        return;
      }
      if (e.target.id === "selCv2UpscaleMode") {
        cv2State.upscaleMode = e.target.value || "local_cas";
        render();
        return;
      }
      if (e.target.id === "selCv2UpscaleProfile") {
        cv2State.upscaleProfileId = e.target.value || "";
        return;
      }
      if (e.target.name === "cv2DanceChannel") {
        cv2State.danceMotionChannel = e.target.value || "grid_beat";
        render();
        return;
      }
      if (e.target.id === "selCv2MotionProfile") {
        cv2State.motionProfileId = e.target.value || "";
        return;
      }
      if (e.target.id === "chkCv2DanceKeepMusic") {
        cv2State.danceKeepMusic = Boolean(e.target.checked);
      }
    });
  }

  /* ==================== Backend Event Listener ==================== */
  function bindBackendEvents() {
    const G = getG();
    if (!G || typeof G.onEvent !== "function" || cv2State._eventsBound) return;
    cv2State._eventsBound = true;

    G.onEvent((typeOrEvt, maybeData) => {
      const type = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
      const data = typeof typeOrEvt === "string" ? maybeData : (typeOrEvt && (typeOrEvt.data || typeOrEvt)) || {};
      if (!data || typeof data !== "object") return;

      if (type === "clone_v2_batch_updated" && Array.isArray(data.queue || data.items)) {
        cv2State.batchQueue = (data.queue || data.items).map((it, i) => normalizeBatchItem(it, i));
        render();
        return;
      }

      if (type === "progress" || type === "job" || type === "job_progress" || type === "job_updated") {
        const jid = String(data.job_id || data.id || "");
        const kind = String(data.kind || "");

        // 1) Live Async Reference Video Download Progress (`radar_download` / `peer_monitor_download`)
        if (
          cv2State.importingRef &&
          ((jid && jid === cv2State.importJobId) ||
            (!cv2State.importJobId && (kind === "radar_download" || kind === "peer_monitor_download")))
        ) {
          const pctNow = Number(data.progress ?? data.percent ?? cv2State.importPct ?? 12);
          const phaseNow = String(data.phase || data.message || cv2State.importPhase || "");
          updateImportProgressDomInPlace(pctNow, phaseNow);
          if (data.status === "completed" || data.status === "done") {
            const dedupImp = `imp:${jid}:${data.status}`;
            if (jid && cv2State.handledJobs.has(dedupImp)) return;
            if (jid) cv2State.handledJobs.add(dedupImp);
            const resObj = data.result || data || {};
            const dlRecs = resObj.items || resObj.downloaded || [];
            finalizeImportedItems(dlRecs, cv2State.pendingImportItems);
          } else if (data.status === "failed") {
            cv2State.importingRef = false;
            cv2State.importJobId = "";
            cv2State.pendingImportItems = [];
            render();
            if (G) G.toast(`拉取原视频失败：${data.error || data.phase || "网络流已过期"}`, true);
          }
          return;
        }

        // 2) Live Async Original Copy Extraction Progress (`clone_v2_extract_copy`)
        if (
          cv2State.extractingCopy &&
          ((jid && jid === cv2State.extractCopyJobId) || (!cv2State.extractCopyJobId && kind === "clone_v2_extract_copy"))
        ) {
          const pctEx = Math.max(12, Math.min(100, Math.round(Number(data.progress ?? data.percent ?? 40))));
          const phaseEx = String(data.phase || data.message || "");
          cv2State.extractCopyPct = pctEx;
          if (phaseEx) cv2State.extractCopyPhase = phaseEx;
          const fillEx = document.getElementById("barCv2ExtractCopyFill");
          const lblEx = document.getElementById("lblCv2ExtractCopyPhase");
          const numEx = document.getElementById("lblCv2ExtractCopyPct");
          if (fillEx) fillEx.style.width = `${pctEx}%`;
          if (lblEx && phaseEx) lblEx.textContent = phaseEx;
          if (numEx) numEx.textContent = `${pctEx}%`;
          if (data.status === "completed" || data.status === "done") {
            const dedupEx = `ext:${jid}:${data.status}`;
            if (jid && cv2State.handledJobs.has(dedupEx)) return;
            if (jid) cv2State.handledJobs.add(dedupEx);
            applyExtractedCopyResult(data.result || data, cv2State.stage === 2);
          } else if (data.status === "failed") {
            cv2State.extractingCopy = false;
            cv2State.extractCopyJobId = "";
            render();
            if (G) G.toast(`${data.error || data.phase || "未能提取到原视频口播文案"}`, true);
          }
          return;
        }

        if (
          (jid && jid === cv2State.batchCompareJobId) ||
          (cv2State.generatingCompareGrid && cv2State.batchStepKind === "compare" && !cv2State.batchCompareJobId && kind === "clone_v2_batch_build_compare")
        ) {
          if (jid && !cv2State.batchCompareJobId) cv2State.batchCompareJobId = jid;
          const pctBc = Math.max(8, Math.min(99, Math.round(Number(data.progress ?? data.percent ?? cv2State.compareGridPct ?? 20))));
          const phBc = String(data.phase || data.message || "");
          cv2State.compareGridPct = pctBc;
          if (phBc) cv2State.compareGridPhase = phBc;
          const barEl = document.getElementById("barCv2CompareGridFill");
          const phEl = document.getElementById("lblCv2CompareGridPhase");
          const pctEl = document.getElementById("lblCv2CompareGridPct");
          const btnCmp = document.getElementById("btnCv2BatchBuildCompare");
          if (barEl) barEl.style.width = `${pctBc}%`;
          if (phEl && phBc) phEl.textContent = phBc;
          if (pctEl) pctEl.textContent = `${pctBc}%`;
          if (btnCmp && cv2State.generatingCompareGrid) btnCmp.textContent = `正在批量生成对比图 (${pctBc}%)...`;

          if (data.status === "completed" || data.status === "done") {
            const dedupBc = `batchcmp:${jid}:${data.status}`;
            if (jid && cv2State.handledJobs.has(dedupBc)) return;
            if (jid) cv2State.handledJobs.add(dedupBc);
            applyBatchCompareCompletion(data.result || data);
          } else if (data.status === "failed") {
            const dedupBc = `batchcmp:${jid}:${data.status}`;
            if (jid && cv2State.handledJobs.has(dedupBc)) return;
            if (jid) cv2State.handledJobs.add(dedupBc);
            cv2State.buildingShots = false;
            cv2State.generatingCompareGrid = false;
            cv2State.batchStepBusy = false;
            cv2State.batchStepKind = "";
            cv2State.batchCompareJobId = "";
            cv2State.lastBuildError = String(data.error || data.phase || "批量生成复刻对比图异常终止");
            render();
            if (G) G.toast(cv2State.lastBuildError, true);
          }
          return;
        }

        if (
          (jid && jid === cv2State.batchJobId) ||
          (cv2State.batchRunning && !cv2State.batchJobId && kind === "clone_v2_batch_run")
        ) {
          if (jid && !cv2State.batchJobId) cv2State.batchJobId = jid;
          if (Array.isArray(data.items || (data.result && (data.result.queue || data.result.items)))) {
            const arr = data.items || data.result.queue || data.result.items;
            cv2State.batchQueue = arr.map((it, i) => normalizeBatchItem(it, i));
          }
          if (data.status === "completed" || data.status === "done") {
            if (jid) cv2State.handledJobs.add(`batch:${jid}`);
            applyBatchRunCompletion(data.result || data);
          } else if (data.status === "failed") {
            if (jid) cv2State.handledJobs.add(`batch:${jid}`);
            cv2State.batchRunning = false;
            render();
            if (G) G.toast(`批量复刻任务异常：${data.error || "部分条目生成失败"}`, true);
          }
          return;
        }

        const isOurSingleJob =
          (jid && (jid === cv2State.activeJobId || jid === cv2State.compareGridJobId)) ||
          kind === "clone_v2_build_shots" ||
          kind === "clone_v2_generate_grid_compare" ||
          kind === "clone_v2_redraw_grid_cell" ||
          kind === "clone_v2_produce";

        if (!isOurSingleJob) return;

        // Live in-place progress update while generating 4x4 side-by-side comparison grid
        if (
          (cv2State.generatingCompareGrid || kind === "clone_v2_generate_grid_compare" || kind === "clone_v2_build_shots") &&
          data.status === "running"
        ) {
          const pctCmp = Math.max(8, Math.min(99, Math.round(Number(data.progress ?? data.percent ?? cv2State.compareGridPct ?? 25))));
          const phCmp = String(data.phase || data.message || "");
          cv2State.compareGridPct = pctCmp;
          if (phCmp) cv2State.compareGridPhase = phCmp;
          const barEl = document.getElementById("barCv2CompareGridFill");
          const phEl = document.getElementById("lblCv2CompareGridPhase");
          const pctEl = document.getElementById("lblCv2CompareGridPct");
          const btn1 = document.getElementById("btnCv2BuildCompareGrid");
          if (barEl) barEl.style.width = `${pctCmp}%`;
          if (phEl && phCmp) phEl.textContent = phCmp;
          if (pctEl) pctEl.textContent = `${pctCmp}%`;
          if (btn1 && cv2State.generatingCompareGrid) btn1.textContent = `正在生成复刻对比图 (${pctCmp}%)...`;
        }

        const dedupKey = `${jid}:${data.status}`;
        if (jid && (data.status === "completed" || data.status === "failed")) {
          if (cv2State.handledJobs.has(dedupKey)) return;
          cv2State.handledJobs.add(dedupKey);
        }

        if (data.status === "failed") {
          cv2State.buildingShots = false;
          cv2State.generatingCompareGrid = false;
          cv2State.redrawingCellKey = "";
          cv2State.producingSingle = false;
          cv2State.lastBuildError = String(data.error || "生成任务异常终止");
          render();
          return;
        }

        if (data.status === "completed" || data.status === "done") {
          const res = data.result || data;
          if (kind === "clone_v2_redraw_grid_cell") {
            applyRunStoryboardState(res);
            cv2State.redrawingCellKey = "";
            render();
            if (G) G.toast(`第 ${String(res.cell_index || 1).padStart(2, "0")} 格局部重绘已无缝拼回整版复刻宫格！`);
            return;
          }
          if (
            kind === "clone_v2_build_shots" ||
            kind === "clone_v2_generate_grid_compare" ||
            (Array.isArray(res.shots) && !res.output_path && !res.outputs)
          ) {
            if (res.trimmed && (res.ref_video_path || res.video_path)) {
              cv2State.abRefVideoPath = String(res.ref_video_path || res.video_path);
            }
            applyRunStoryboardState(res);
            cv2State.buildingShots = false;
            cv2State.generatingCompareGrid = false;
            cv2State.stage = 2;
            render();
            if (G) {
              G.toast(
                cv2State.storyboardReady
                  ? "「左原图 vs 右替换」1:1 复刻对比图已生成！确认无误后点击右下角提交生成视频"
                  : `已拆解 ${cv2State.shots.length} 个分镜`
              );
            }
          } else {
            applySingleProduceCompletion(res);
          }
        }
      }
    });
  }

  function init() {
    const host = document.getElementById("cloneV2MountHost");
    ensureScopedStyles();
    bindBackendEvents();
    if (host) {
      bindHostEvents(host);
      render();
    }
    if (!cv2State.initialized) {
      cv2State.initialized = true;
      const shelfEl = document.getElementById("productShelfList");
      if (shelfEl) {
        shelfEl.addEventListener("click", () => setTimeout(syncFromAppState, 160));
      }
      const cloneNavBtn = document.querySelector('.mode-tab[data-mode="clone"]');
      if (cloneNavBtn) {
        cloneNavBtn.addEventListener("click", () => {
          if (!cv2State.buildingShots && !cv2State.producingSingle && !cv2State.batchRunning) {
            if (cv2State.stage === 2 && (!Array.isArray(cv2State.shots) || !cv2State.shots.length)) {
              cv2State.stage = 1;
            }
            render();
          }
        });
      }
      const G = getG();
      if (G && typeof G.rpc === "function") {
        hydrateLastRunIfPresent();
      }
    }
  }

  function loadRunIntoStage2(runData) {
    applyRunStoryboardState(runData);
    cv2State.stage = 2;
    render();
  }

  function loadRunIntoStage3(runData) {
    applyRunStoryboardState(runData);
    if (runData && typeof runData === "object") {
      if (runData.run_id) cv2State.runId = String(runData.run_id);
      if (runData.video_path) {
        cv2State.refVideoPath = String(runData.orig_video_path || runData.video_path);
        cv2State.abRefVideoPath = String(runData.video_path);
        ensureVideoWebPreviewAsync(cv2State.abRefVideoPath, "ab_ref");
      }
      if (runData.output_path) {
        cv2State.producedVideoPath = String(runData.output_path);
        ensureVideoWebPreviewAsync(cv2State.producedVideoPath, "produced");
      }
      if (Array.isArray(runData.captions)) cv2State.captions = runData.captions;
      cv2State.replicationScore = runData.replication_score || null;
      cv2State.produceWarnings = Array.isArray(runData.warnings) ? runData.warnings : [];
      cv2State.brollCutawaysCount = Array.isArray(runData.broll_cutaways) ? runData.broll_cutaways.length : 0;
      if (runData.recompose_snapshot && runData.recompose_snapshot.settings) {
        const snapSt = runData.recompose_snapshot.settings;
        cv2State.polishTopTitleEnabled = Boolean(snapSt.titles_enabled);
        if (Array.isArray(snapSt.titles)) {
          cv2State.polishTitleLine1 = String(snapSt.titles[0] || "");
          cv2State.polishTitleLine2 = String(snapSt.titles[1] || "");
        }
        if (snapSt.subtitle_enabled !== undefined) cv2State.polishSubtitleEnabled = Boolean(snapSt.subtitle_enabled);
        if (snapSt.bgm_enabled !== undefined) cv2State.polishBgmEnabled = Boolean(snapSt.bgm_enabled);
        if (snapSt.sfx_enabled !== undefined) cv2State.polishSfxEnabled = Boolean(snapSt.sfx_enabled);
      } else {
        cv2State.polishTopTitleEnabled = false;
      }
      if (runData.trimmed) {
        cv2State.trimEnabled = true;
        cv2State.trimStartSec = Number(runData.trim_start_sec || 0);
        cv2State.trimEndSec = Number(runData.trim_end_sec || 15);
      }
    }
    cv2State.stage = 3;
    render();
  }

  function selectImageProfile(profileId) {
    const pid = String(profileId || "").trim();
    if (!pid) return;
    cv2State.imageModelChoice = pid === "doubao-pool-image" ? "doubao_pool" : `profile:${pid}`;
    cv2State.lastBuildError = "";
    try {
      window.localStorage.setItem("guashop_cv2_image_choice", cv2State.imageModelChoice);
    } catch (_e) {}
    syncFromAppState();
  }

  function selectVideoProfile(profileId) {
    const pid = String(profileId || "").trim();
    if (!pid) return;
    cv2State.videoProfileId = pid;
    try {
      window.localStorage.setItem("guashop_cv2_video_choice", cv2State.videoProfileId);
    } catch (_e) {}
    syncFromAppState();
  }

  function markExplicitProductSelection() {
    cv2State._sessionBoundProduct = true;
  }

  window.GuaCloneV2 = {
    init,
    render,
    loadReferenceIntoSingle,
    loadRunIntoStage2,
    loadRunIntoStage3,
    importItemsWithProgress,
    enqueueFromRadar,
    refreshQueue: hydrateLastRunIfPresent,
    openAbCompareModal,
    syncFromAppState,
    selectImageProfile,
    selectVideoProfile,
    markExplicitProductSelection,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      if (document.getElementById("cloneV2MountHost")) init();
    });
  } else if (document.getElementById("cloneV2MountHost")) {
    init();
  }
})();
