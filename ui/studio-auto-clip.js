/* ==========================================================================
   瓜瓜带货大师 · 智能切片 · 切片库与打乱裂变独立工作台 (studio-auto-clip.js)
   融合 AutoClip (语音语义断句 / 横屏人脸C位转竖屏 / 高光评分) + 电商同行切片矩阵
   (视觉转场切镜 + 0.08s残帧削边 + 6大营销槽位×4大画面景别自动归类 + 1+3+5+2+4打乱与双音频去重)
   ========================================================================== */
(function () {
  "use strict";

  const STORAGE_KEY = "guashop_auto_clip_prefs_v1";

  const ENGINE_MODES = [
    {
      id: "hybrid",
      label: "双引擎融合 (视觉切镜 + Whisper语音断句)",
      badge: "推荐",
      desc: "镜头切换与说话气口双重对齐，长单镜自动按气口拆段，首尾削残帧不卡半个字",
    },
    {
      id: "visual_fast",
      label: "极速视觉镜头切分",
      badge: "极速",
      desc: "按画面直方图突变秒级切镜 + 人脸与OCR景别打标，适合快节奏多镜头实拍素材",
    },
    {
      id: "asr_semantic",
      label: "AutoClip 语音语义断句",
      badge: "口播专精",
      desc: "严格按台词语义句群切分并提取字幕标签，适合一镜到底真人口播讲解视频",
    },
  ];

  const SLOT_PILLS = [
    { id: "all", label: "全部槽位", color: "#334155", bg: "#F1F5F9" },
    { id: "hook", label: "01 开头钩子", color: "#B45309", bg: "#FEF3C7" },
    { id: "pain", label: "02 痛点放大", color: "#BE123C", bg: "#FFE4E6" },
    { id: "doubt", label: "03 反面质疑", color: "#6D28D9", bg: "#EDE9FE" },
    { id: "solution", label: "04 方案演示", color: "#1D4ED8", bg: "#DBEAFE" },
    { id: "proof", label: "05 信任背书", color: "#047857", bg: "#D1FAE5" },
    { id: "cta", label: "06 结尾CTA", color: "#C2410C", bg: "#FFEDD5" },
  ];

  const SHOT_TYPE_PILLS = [
    { id: "all", label: "全部景别" },
    { id: "talking_head", label: "真人口播" },
    { id: "product_closeup", label: "产品特写" },
    { id: "demo_action", label: "实测演示" },
    { id: "scene_broll", label: "场景空镜" },
  ];

  const SHUFFLE_RULES = [
    {
      id: "odd_even",
      title: "奇偶交错跳序 (1+3+5+2+4)",
      desc: "原片段 1+2+3+4+5 自动重组为 1+3+5+2+4；多条裂变自动步进错位不重复",
    },
    {
      id: "random_unique",
      title: "随机矩阵不重复打乱 (1改N)",
      desc: "多片段无碰撞全排列随机洗牌，确保每条成片分镜顺序唯一",
    },
    {
      id: "reverse_mid",
      title: "中段翻转重组 (1+4+3+2+5)",
      desc: "配合锁头锁尾将中段卖点镜头倒序排列，保留首尾衔接结构",
    },
  ];

  const acState = {
    initialized: false,
    scope: "product", // "product" | "global"
    bucketLabel: "当前商品切片库",
    engineMode: "hybrid",
    minClipSec: 1.2,
    maxClipSec: 7.5,
    dropPlatformOutro: true,
    smartPortraitCrop: false,

    // Filters & library data
    slotFilter: "all",
    shotTypeFilter: "all",
    sourceFilter: "all",
    keyword: "",
    items: [],
    allItems: [],
    slotCounts: {},
    shotTypeCounts: {},
    sources: [],
    selectedIds: [], // Ordered array so selection sequence is preserved for 1+2+3+4+5 -> 1+3+5+2+4!

    // Shuffle & Audio Config
    shuffleRule: "odd_even",
    shuffleSeed: Math.floor(100000 + Math.random() * 900000),
    previewVariants: [],
    variantCount: 1,
    lockFirstClip: false,
    lockLastClip: false,
    audioMode: "reuse_original", // "reuse_original" | "regenerate_tts"
    reuseSubmode: "av_sync", // "av_sync" | "keep_master_audio"
    narrationText: "",
    sellingFocus: "",
    voiceProvider: "auto_qwen_or_edge",
    voiceId: "zh-CN-XiaoxiaoNeural",
    ratePct: 15,
    burnSubtitles: true,
    subtitlePreset: "ecom_yellow",

    // Qianchuan Anti-Dup Switches
    aspect: "9:16",
    fitMode: "blur",
    qianchuanAutoFit: true,
    dedupEnhanced: true,
    realCameraGpsEnabled: true,
    dynamicBreathEnabled: false,
    waveFeatherFrameEnabled: false,
    abGhostEnabled: false,
    abBgmEnabled: false,
    dedupCustomOpen: false,
    outputDir: "",
    prefix: "切片重组",

    // Runtime & Outputs
    running: false,
    jobMode: "", // "slice" | "shuffle"
    progressPct: 0,
    progressText: "双引擎智能切片与切片打乱管线就绪",
    activeJobId: "",
    pollTimer: null,
    recentOutputs: [],
    activePreviewClipId: "",
    importedSources: [],
    activeSourceIdx: 0,
    playingSourceInline: false,
    sourceStripCollapsed: false,
    lastBucketKey: "",
    dragOverActive: false,
    webPreviewCache: {},
  };

  async function prepareWebmForInlineVideo(rawPath) {
    const clean = String(rawPath || "").trim();
    if (!clean) return;
    const hit = acState.webPreviewCache[clean];
    if (hit && (hit.playablePath || hit.loading)) return;
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    acState.webPreviewCache[clean] = { loading: true, playablePath: "", posterPath: "" };
    try {
      const res = await G.rpc("ensure_web_preview", { path: clean, video_path: clean }, { silent: true });
      const webm = String((res && (res.preview_video_path || res.playable_path || res.webm_path)) || "").trim();
      const poster = String((res && (res.cover_path || res.poster_path)) || "").trim();
      acState.webPreviewCache[clean] = { loading: false, playablePath: webm || clean, posterPath: poster };
      if (webm) {
        document.querySelectorAll("video[data-ac-raw-path]").forEach((vEl) => {
          if (vEl.getAttribute("data-ac-raw-path") === clean) {
            const targetSrc = mediaUrl(webm);
            if (poster && !vEl.getAttribute("poster")) vEl.setAttribute("poster", mediaUrl(poster));
            if (vEl.getAttribute("src") !== targetSrc) {
              vEl.setAttribute("src", targetSrc);
              vEl.load();
              vEl.play().catch(() => {});
            }
          }
        });
      }
    } catch (_err) {
      acState.webPreviewCache[clean] = { loading: false, playablePath: clean, posterPath: "" };
    }
  }

  function resolveInlineVideoSrc(rawPath, fallbackThumb) {
    const clean = String(rawPath || "").trim();
    const hit = acState.webPreviewCache[clean];
    const playPath = (hit && hit.playablePath) || clean;
    const posterPath = (hit && hit.posterPath) || fallbackThumb || "";
    if (!hit || (!hit.playablePath && !hit.loading)) {
      setTimeout(() => prepareWebmForInlineVideo(clean), 0);
    }
    return {
      src: mediaUrl(playPath),
      poster: posterPath ? mediaUrl(posterPath) : "",
    };
  }

  const SLICE_PIPELINE_STEPS = [
    { idx: 1, short: "1/5 解析原片流" },
    { idx: 2, short: "2/5 视觉切镜扫描" },
    { idx: 3, short: "3/5 语音气口对齐" },
    { idx: 4, short: "4/5 人脸/OCR归类" },
    { idx: 5, short: "5/5 导出切片入库" },
  ];

  function inferSliceStageIndex(pct, phaseText) {
    const txt = String(phaseText || "");
    if (txt.includes("1/5") || txt.includes("解析原片")) return 1;
    if (txt.includes("2/5") || txt.includes("视觉切镜") || txt.includes("镜头转场")) return 2;
    if (txt.includes("3/5") || txt.includes("语音") || txt.includes("气口")) return 3;
    if (txt.includes("4/5") || txt.includes("人脸") || txt.includes("OCR") || txt.includes("归类")) return 4;
    if (txt.includes("5/5") || txt.includes("导出切片") || txt.includes("入库完成")) return 5;
    const p = Number(pct || 0);
    if (p <= 10) return 1;
    if (p <= 34) return 2;
    if (p <= 49) return 3;
    if (p <= 68) return 4;
    return 5;
  }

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

  function toast(msg, isErr) {
    const G = getG();
    if (G && typeof G.toast === "function") G.toast(msg, Boolean(isErr));
  }

  function mediaUrl(p) {
    const raw = String(p || "").trim();
    if (!raw) return "";
    const G = getG();
    return G && typeof G.fileUrl === "function" ? G.fileUrl(raw) : "file:///" + raw.replace(/\\/g, "/");
  }

  function loadPrefs() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const obj = JSON.parse(raw);
      if (!obj || typeof obj !== "object") return;
      const keys = [
        "scope", "engineMode", "minClipSec", "maxClipSec", "dropPlatformOutro",
        "smartPortraitCrop", "shuffleRule", "variantCount", "lockFirstClip",
        "lockLastClip", "audioMode", "reuseSubmode", "voiceProvider", "voiceId",
        "ratePct", "burnSubtitles", "qianchuanAutoFit", "dedupEnhanced",
        "realCameraGpsEnabled", "dynamicBreathEnabled", "abGhostEnabled",
        "abBgmEnabled", "outputDir", "prefix",
      ];
      keys.forEach((k) => {
        if (obj[k] !== undefined) acState[k] = obj[k];
      });
    } catch (_e) {
      /* ignore */
    }
  }

  function savePrefs() {
    try {
      const snap = {};
      [
        "scope", "engineMode", "minClipSec", "maxClipSec", "dropPlatformOutro",
        "smartPortraitCrop", "shuffleRule", "variantCount", "lockFirstClip",
        "lockLastClip", "audioMode", "reuseSubmode", "voiceProvider", "voiceId",
        "ratePct", "burnSubtitles", "qianchuanAutoFit", "dedupEnhanced",
        "realCameraGpsEnabled", "dynamicBreathEnabled", "abGhostEnabled",
        "abBgmEnabled", "outputDir", "prefix",
      ].forEach((k) => {
        snap[k] = acState[k];
      });
      localStorage.setItem(STORAGE_KEY, JSON.stringify(snap));
    } catch (_e) {
      /* ignore */
    }
  }

  function computeOddEvenIndices(n) {
    const evens = [];
    const odds = [];
    for (let i = 0; i < n; i++) {
      if (i % 2 === 0) evens.push(i);
      else odds.push(i);
    }
    return evens.concat(odds);
  }

  function computePreviewSequence(n) {
    if (n <= 0) return [];
    if (n === 1) return [0];
    const id = Array.from({ length: n }, (_, i) => i);
    const lockFirst = Boolean(acState.lockFirstClip);
    const lockLast = Boolean(acState.lockLastClip) && n >= 3;

    if (acState.shuffleRule === "odd_even") {
      if (lockLast) {
        return computeOddEvenIndices(n - 1).concat([n - 1]);
      }
      return computeOddEvenIndices(n);
    }
    const prefix = lockFirst ? [0] : [];
    const suffix = lockLast ? [n - 1] : [];
    const core = id.slice(prefix.length, n - suffix.length);
    if (acState.shuffleRule === "reverse_mid") {
      return prefix.concat(core.slice().reverse(), suffix);
    }
    // Deterministic illustrative permutation for random_unique preview
    if (core.length >= 2) {
      const shifted = [];
      for (let i = 1; i < core.length; i += 2) shifted.push(core[i]);
      for (let i = 0; i < core.length; i += 2) shifted.push(core[i]);
      return prefix.concat(shifted, suffix);
    }
    return id;
  }

  function getParticipatingClips() {
    const byId = new Map(acState.allItems.map((it) => [it.id, it]));
    if (acState.selectedIds.length > 0) {
      return acState.selectedIds.map((id) => byId.get(id)).filter(Boolean);
    }
    return acState.items.slice();
  }

  function slotBadgeStyle(slotId) {
    const hit = SLOT_PILLS.find((x) => x.id === slotId) || SLOT_PILLS[4];
    return `color:${hit.color};background:${hit.bg};border:1px solid ${hit.color}33;`;
  }

  function ensureStyles() {
    if (document.getElementById("acStudioScopedStyles")) return;
    const st = document.createElement("style");
    st.id = "acStudioScopedStyles";
    st.textContent = `
      .ac-shell {
        display: flex;
        flex-direction: column;
        gap: 10px;
        width: 100%;
        min-width: 0;
        padding-bottom: 10px;
      }
      .ac-topbar {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 10px 14px;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
      }
      .ac-topbar-left, .ac-topbar-right {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
      }
      .ac-btn {
        height: 30px;
        padding: 0 11px;
        border-radius: 7px;
        border: 1px solid #CBD5E1;
        background: #FFFFFF;
        color: #1E293B;
        font-size: 12px;
        font-weight: 600;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 5px;
        white-space: nowrap;
        line-height: 1;
        cursor: pointer;
        transition: all 0.14s ease;
      }
      .ac-btn:hover:not(:disabled) {
        border-color: #94A3B8;
        background: #F8FAFC;
      }
      .ac-btn:disabled {
        opacity: 0.52;
        cursor: not-allowed;
      }
      .ac-btn-primary {
        background: #2563EB;
        border-color: #2563EB;
        color: #FFFFFF;
      }
      .ac-btn-primary:hover:not(:disabled) {
        background: #1D4ED8;
        border-color: #1D4ED8;
      }
      .ac-btn-emerald {
        background: #ECFDF5;
        border-color: #6EE7B7;
        color: #047857;
      }
      .ac-btn-emerald:hover:not(:disabled) {
        background: #D1FAE5;
      }
      .ac-btn-danger {
        background: #FEF2F2;
        border-color: #FECACA;
        color: #DC2626;
      }
      .ac-btn-lg {
        height: 38px;
        padding: 0 16px;
        font-size: 13px;
        font-weight: 700;
        border-radius: 8px;
      }
      .ac-scope-seg {
        display: inline-flex;
        background: #F1F5F9;
        padding: 2px;
        border-radius: 8px;
        border: 1px solid #E2E8F0;
      }
      .ac-scope-btn {
        height: 26px;
        padding: 0 10px;
        border: none;
        border-radius: 6px;
        background: transparent;
        color: #475569;
        font-size: 12px;
        font-weight: 600;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        white-space: nowrap;
        line-height: 1;
        cursor: pointer;
      }
      .ac-scope-btn.is-active {
        background: #FFFFFF;
        color: #1D4ED8;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
      }
      .ac-grid-main {
        display: grid;
        grid-template-columns: minmax(420px, 56fr) minmax(380px, 44fr);
        gap: 12px;
        align-items: start;
      }
      @media (max-width: 1120px) {
        .ac-grid-main { grid-template-columns: 1fr; }
      }
      .ac-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        display: flex;
        flex-direction: column;
        min-width: 0;
        overflow: hidden;
      }
      .ac-card-hd {
        padding: 10px 14px;
        border-bottom: 1px solid #E2E8F0;
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
      }
      .ac-card-title {
        font-size: 13.5px;
        font-weight: 700;
        color: #0F172A;
        display: inline-flex;
        align-items: center;
        gap: 7px;
      }
      .ac-pill-bar {
        padding: 8px 14px;
        border-bottom: 1px solid #F1F5F9;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 6px;
        background: #FAFBFC;
      }
      .ac-filter-pill {
        height: 25px;
        padding: 0 9px;
        border-radius: 999px;
        border: 1px solid #E2E8F0;
        background: #FFFFFF;
        color: #475569;
        font-size: 11.5px;
        font-weight: 600;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 4px;
        white-space: nowrap;
        line-height: 1;
        cursor: pointer;
      }
      .ac-filter-pill.is-active {
        background: #1E293B;
        border-color: #1E293B;
        color: #FFFFFF;
      }
      .ac-clip-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(162px, 1fr));
        gap: 10px;
        padding: 12px 14px;
        max-height: calc(100vh - 305px);
        min-height: 360px;
        overflow-y: auto;
        transition: background-color 0.14s ease, outline-color 0.14s ease;
      }
      .ac-clip-grid.is-dragover {
        background: #EFF6FF;
        outline: 2px dashed #2563EB;
        outline-offset: -6px;
      }
      .ac-clip-card {
        border: 1.5px solid #E2E8F0;
        border-radius: 9px;
        overflow: hidden;
        background: #FFFFFF;
        display: flex;
        flex-direction: column;
        transition: border-color 0.14s ease, box-shadow 0.14s ease;
        position: relative;
      }
      .ac-clip-card.is-selected {
        border-color: #2563EB;
        box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.14);
      }
      .ac-clip-thumb-wrap {
        position: relative;
        width: 100%;
        aspect-ratio: 9 / 13;
        background: #0F172A;
        overflow: hidden;
        cursor: pointer;
      }
      .ac-clip-thumb-wrap img, .ac-clip-thumb-wrap video {
        width: 100%;
        height: 100%;
        object-fit: cover;
        display: block;
      }
      .ac-clip-seq-badge {
        position: absolute;
        top: 6px;
        left: 6px;
        height: 21px;
        min-width: 24px;
        padding: 0 6px;
        border-radius: 6px;
        background: rgba(15, 23, 42, 0.84);
        color: #FFFFFF;
        font-size: 11px;
        font-weight: 700;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        z-index: 2;
      }
      .ac-clip-card.is-selected .ac-clip-seq-badge {
        background: #2563EB;
      }
      .ac-clip-dur-badge {
        position: absolute;
        bottom: 6px;
        right: 6px;
        height: 19px;
        padding: 0 6px;
        border-radius: 5px;
        background: rgba(15, 23, 42, 0.78);
        color: #F8FAFC;
        font-size: 10.5px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        display: inline-flex;
        align-items: center;
      }
      .ac-clip-score-badge {
        position: absolute;
        top: 6px;
        right: 6px;
        height: 19px;
        padding: 0 6px;
        border-radius: 5px;
        background: rgba(245, 158, 11, 0.92);
        color: #FFFFFF;
        font-size: 10.5px;
        font-weight: 700;
        display: inline-flex;
        align-items: center;
      }
      .ac-clip-body {
        padding: 8px;
        display: flex;
        flex-direction: column;
        gap: 5px;
        font-size: 11.5px;
      }
      .ac-clip-selects {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 4px;
      }
      .ac-mini-sel {
        height: 23px;
        font-size: 11px;
        border-radius: 5px;
        border: 1px solid #CBD5E1;
        padding: 0 3px;
        background: #F8FAFC;
        color: #1E293B;
        width: 100%;
      }
      .ac-clip-txt {
        color: #475569;
        font-size: 11px;
        line-height: 1.35;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
        min-height: 29px;
      }
      .ac-seq-sandbox {
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        padding: 10px;
        display: flex;
        flex-direction: column;
        gap: 7px;
      }
      .ac-seq-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 5px;
        font-size: 11.5px;
      }
      .ac-seq-node {
        height: 23px;
        padding: 0 8px;
        border-radius: 6px;
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        color: #1E293B;
        font-weight: 700;
        font-size: 11.5px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
      }
      .ac-seq-node.is-shuffled {
        background: #EFF6FF;
        border-color: #93C5FD;
        color: #1D4ED8;
      }
      .ac-rule-list {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .ac-rule-item {
        border: 1.5px solid #E2E8F0;
        border-radius: 8px;
        padding: 8px 10px;
        cursor: pointer;
        transition: all 0.14s ease;
      }
      .ac-rule-item.is-active {
        border-color: #2563EB;
        background: #EFF6FF;
      }
      .ac-sec-box {
        padding: 11px 14px;
        border-bottom: 1px solid #F1F5F9;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .ac-sec-lbl {
        font-size: 12px;
        font-weight: 700;
        color: #0F172A;
        display: flex;
        align-items: center;
        justify-content: space-between;
      }
      .ac-progress-bar {
        height: 6px;
        border-radius: 999px;
        background: #E2E8F0;
        overflow: hidden;
      }
      .ac-progress-fill {
        height: 100%;
        background: linear-gradient(90deg, #2563EB, #10B981);
        transition: width 0.2s ease;
      }
      @keyframes acCompletionPop {
        0% { opacity: 0; transform: translateY(10px) scale(0.985); }
        100% { opacity: 1; transform: translateY(0) scale(1); }
      }
      .ac-completion-showcase {
        margin: 8px 12px 12px;
        padding: 10px 12px;
        border-radius: 10px;
        border: 2px solid #10B981;
        background: linear-gradient(180deg, #ECFDF5 0%, #F0FDF4 45%, #FFFFFF 100%);
        box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.15), 0 10px 24px rgba(5, 150, 105, 0.18);
        display: flex;
        flex-direction: column;
        gap: 8px;
        animation: acCompletionPop 0.3s cubic-bezier(0.2, 0.9, 0.25, 1.06) both;
      }
      .ac-out-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding: 7px 10px;
        border-radius: 8px;
        background: #FFFFFF;
        border: 1px solid #A7F3D0;
        font-size: 11.5px;
      }
      .ac-src-stage-dock {
        margin: 10px 14px 4px;
        padding: 10px 12px;
        border-radius: 9px;
        border: 1.5px solid #BFDBFE;
        background: linear-gradient(135deg, #EFF6FF 0%, #F8FAFC 100%);
        display: flex;
        align-items: stretch;
        gap: 12px;
      }
      .ac-src-stage-dock.is-done {
        border-color: #A7F3D0;
        background: linear-gradient(135deg, #ECFDF5 0%, #F8FAFC 100%);
      }
      .ac-src-player-card {
        width: 92px;
        min-height: 146px;
        aspect-ratio: 9 / 15;
        border-radius: 7px;
        background: #0F172A;
        border: 1px solid #94A3B8;
        overflow: hidden;
        position: relative;
        flex-shrink: 0;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: center;
      }
      .ac-src-player-card img, .ac-src-player-card video {
        width: 100%;
        height: 100%;
        object-fit: cover;
        display: block;
      }
      .ac-src-play-pill {
        position: absolute;
        inset: auto 5px 6px 5px;
        height: 21px;
        border-radius: 5px;
        background: rgba(15, 23, 42, 0.82);
        color: #FFFFFF;
        font-size: 10.5px;
        font-weight: 700;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 3px;
      }
      .ac-src-stage-info {
        flex: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        gap: 7px;
      }
      .ac-step-track {
        display: grid;
        grid-template-columns: repeat(5, minmax(0, 1fr));
        gap: 5px;
      }
      .ac-step-pill {
        height: 24px;
        padding: 0 5px;
        border-radius: 6px;
        border: 1px solid #CBD5E1;
        background: #FFFFFF;
        color: #64748B;
        font-size: 10.5px;
        font-weight: 700;
        display: flex;
        align-items: center;
        justify-content: center;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .ac-step-pill.is-active {
        border-color: #2563EB;
        background: #2563EB;
        color: #FFFFFF;
        box-shadow: 0 1px 4px rgba(37, 99, 235, 0.28);
      }
      .ac-step-pill.is-done {
        border-color: #6EE7B7;
        background: #ECFDF5;
        color: #047857;
      }
    `;
    document.head.appendChild(st);
  }

  async function refreshState(opts = {}) {
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    try {
      const res = await G.rpc(
        "auto_clip_state",
        {
          scope: acState.scope,
          product_id: (activeProd && activeProd.id) || "",
          slot_filter: acState.slotFilter,
          shot_type_filter: acState.shotTypeFilter,
          source_filter: acState.sourceFilter,
          keyword: acState.keyword,
        },
        { silent: true }
      );
      if (res && res.ok) {
        const curBucketKey = `${acState.scope}:${(activeProd && activeProd.id) || "_global"}`;
        if (acState.lastBucketKey && acState.lastBucketKey !== curBucketKey && !acState.running) {
          acState.importedSources = [];
          acState.activeSourceIdx = 0;
          acState.playingSourceInline = false;
          acState.activePreviewClipId = "";
        }
        acState.lastBucketKey = curBucketKey;

        acState.bucketLabel = res.bucket_label || "当前商品切片库";
        acState.items = Array.isArray(res.items) ? res.items : [];
        acState.allItems = Array.isArray(res.all_items) ? res.all_items : acState.items;
        acState.slotCounts = res.slot_counts || {};
        acState.shotTypeCounts = res.shot_type_counts || {};
        acState.sources = Array.isArray(res.sources) ? res.sources : [];
        if (!acState.importedSources.length && acState.sources.length) {
          const firstWithPath = acState.sources.filter((s) => s && s.source_path);
          if (firstWithPath.length) {
            acState.importedSources = firstWithPath.slice(0, 8).map((s) => ({
              source_id: s.source_id,
              name: s.source_name || "已导入原片",
              path: s.source_path,
              duration: 0,
              resolution: `${s.clip_count || 0} 段切片`,
              has_audio: true,
              thumb_path: (acState.allItems.find((it) => it.source_id === s.source_id) || {}).thumb_path || "",
            }));
          }
        }
        acState.recentOutputs = Array.isArray(res.recent_outputs) ? res.recent_outputs : [];
        if (!acState.outputDir && res.default_output_dir) {
          acState.outputDir = res.default_output_dir;
        }
        const validSet = new Set(acState.allItems.map((x) => x.id));
        acState.selectedIds = acState.selectedIds.filter((id) => validSet.has(id));
        if (!opts.skipRender) render();
      }
    } catch (err) {
      if (!opts.silent) toast("读取切片库失败：" + (err.message || err), true);
    }
  }

  function pollAsyncJob(jobId, onDone) {
    const G = getG();
    if (!G || !jobId) return;
    clearInterval(acState.pollTimer);
    acState.activeJobId = jobId;
    acState.running = true;
    render();

    acState.pollTimer = setInterval(async () => {
      try {
        const j = await G.rpc("job_status", { job_id: jobId }, { silent: true });
        if (!j) return;
        acState.progressPct = Number(j.progress ?? j.percent ?? acState.progressPct);
        acState.progressText = String(j.phase || acState.progressText);
        updateProgressDomOnly();

        if (j.status === "completed") {
          clearInterval(acState.pollTimer);
          acState.running = false;
          acState.activeJobId = "";
          acState.progressPct = 100;
          if (typeof onDone === "function") await onDone(j.result || {});
          await refreshState();
        } else if (j.status === "failed" || j.status === "cancelled") {
          clearInterval(acState.pollTimer);
          acState.running = false;
          acState.activeJobId = "";
          acState.progressText = "未完成：" + String(j.error || j.phase || "已停止");
          toast(acState.progressText, true);
          render();
        }
      } catch (_e) {
        /* transient poll ignore */
      }
    }, 650);
  }

  function updateProgressDomOnly() {
    const pctClamped = Math.max(2, Math.min(100, Number(acState.progressPct || 0)));
    const pctRound = Math.round(Number(acState.progressPct || 0));
    const fill = document.getElementById("acProgFill");
    const txt = document.getElementById("acProgText");
    const pct = document.getElementById("acProgPct");
    if (fill) fill.style.width = `${pctClamped}%`;
    if (txt) txt.textContent = acState.progressText;
    if (pct) pct.textContent = `${pctRound}%`;

    const leftFill = document.getElementById("acLeftBreakdownFill");
    const leftTxt = document.getElementById("acLeftBreakdownPhase");
    const leftPct = document.getElementById("acLeftBreakdownPct");
    if (leftFill) leftFill.style.width = `${pctClamped}%`;
    if (leftTxt) leftTxt.textContent = acState.progressText;
    if (leftPct) leftPct.textContent = `${pctRound}%`;

    const curStage = acState.running
      ? inferSliceStageIndex(acState.progressPct, acState.progressText)
      : acState.progressPct >= 100
      ? 6
      : 0;
    document.querySelectorAll("[data-ac-step]").forEach((el) => {
      const idx = Number(el.getAttribute("data-ac-step") || 0);
      el.classList.toggle("is-done", curStage > idx);
      el.classList.toggle("is-active", curStage === idx);
    });
  }

  function renderSandboxRowsHtml(nPart, previewPerm) {
    const origFormula = nPart
      ? Array.from({ length: Math.min(10, nPart) }, (_, i) => `<span class="ac-seq-node">#${i + 1}</span>`).join("<span>+</span>") +
        (nPart > 10 ? `<span>...共${nPart}段</span>` : "")
      : `<span style="color:#94A3B8;">导入或勾选切片后实时预览原顺序</span>`;

    if (!nPart) {
      return `
        <div class="ac-seq-row">
          <strong style="color:#475569; min-width:58px;">原片顺序:</strong>
          ${origFormula}
        </div>
        <div class="ac-seq-row">
          <strong style="color:#1D4ED8; min-width:58px;">打乱重组:</strong>
          <span style="color:#94A3B8;">自动预演 1+3+5+2+4 打乱重组顺序</span>
        </div>
      `;
    }

    const vars =
      Array.isArray(acState.previewVariants) &&
      acState.previewVariants.length &&
      acState.previewVariants[0].indices_1based &&
      acState.previewVariants[0].indices_1based.length === nPart
        ? acState.previewVariants
        : [{ variant_no: 1, indices_1based: previewPerm.map((idx) => idx + 1) }];

    const maxShow = Math.min(3, vars.length);
    const varRows = vars
      .slice(0, maxShow)
      .map((v) => {
        const nodes = (v.indices_1based || [])
          .slice(0, 10)
          .map((num) => `<span class="ac-seq-node is-shuffled">#${num}</span>`)
          .join("<span>+</span>");
        const tail = nPart > 10 ? `<span>...共${nPart}段</span>` : "";
        const lbl = vars.length > 1 ? `重组 V${v.variant_no}:` : "打乱重组:";
        return `
          <div class="ac-seq-row">
            <strong style="color:#1D4ED8; min-width:58px;">${lbl}</strong>
            ${nodes}${tail}
          </div>`;
      })
      .join("");
    const moreHint =
      vars.length > maxShow
        ? `<div style="font-size:11px; color:#64748B;">… 其余 ${vars.length - maxShow} 条变体均按无碰撞不重复序列自动排布</div>`
        : "";

    return `
      <div class="ac-seq-row">
        <strong style="color:#475569; min-width:58px;">原片顺序:</strong>
        ${origFormula}
      </div>
      ${varRows}
      ${moreHint}
    `;
  }

  let previewReqSeq = 0;
  async function syncShufflePreviewInPlace() {
    const G = getG();
    const clips = getParticipatingClips();
    const nPart = clips.length;
    const sb = document.getElementById("acSandboxBody");
    if (!G || nPart < 2) {
      acState.previewVariants = [];
      if (sb) sb.innerHTML = renderSandboxRowsHtml(nPart, computePreviewSequence(nPart));
      return;
    }
    const seq = ++previewReqSeq;
    const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    try {
      const res = await G.rpc(
        "auto_clip_preview_shuffle",
        {
          clip_ids: clips.map((c) => c.id),
          scope: acState.scope,
          product_id: (activeProd && activeProd.id) || "",
          shuffle_rule: acState.shuffleRule,
          variant_count: Math.max(1, Math.min(50, Number(acState.variantCount) || 1)),
          lock_first_clip: Boolean(acState.lockFirstClip),
          lock_last_clip: Boolean(acState.lockLastClip),
          seed: Number(acState.shuffleSeed) || 123456,
        },
        { silent: true }
      );
      if (seq !== previewReqSeq) return;
      if (res && Array.isArray(res.variants)) {
        acState.previewVariants = res.variants;
        const sbNow = document.getElementById("acSandboxBody");
        if (sbNow) sbNow.innerHTML = renderSandboxRowsHtml(nPart, computePreviewSequence(nPart));
      }
    } catch (_e) {
      /* keep local preview fallback */
    }
  }

  async function importAndSlicePaths(rawPaths, opts = {}) {
    const G = getG();
    const valid = (Array.isArray(rawPaths) ? rawPaths : []).map((p) => String(p || "").trim()).filter(Boolean);
    if (!G || !valid.length) return;
    if (opts.switchTab && typeof G.switchMode === "function") {
      G.switchMode("auto_clip");
    }
    if (acState.running) {
      toast("当前正在执行切片或导出任务，请稍候再试", true);
      return;
    }
    const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;

    // 1) Immediately mount imported source video card(s) on the left BEFORE slicing completes!
    acState.importedSources = valid.slice(0, 12).map((p, i) => {
      const base = p.split(/[\\/]/).pop() || `导入素材_${i + 1}.mp4`;
      return {
        source_id: `pending_${i}`,
        name: base,
        path: p,
        duration: 0,
        resolution: "解析画幅中...",
        has_audio: true,
        thumb_path: "",
      };
    });
    acState.activeSourceIdx = 0;
    acState.playingSourceInline = false;
    acState.sourceStripCollapsed = false;
    acState.running = true;
    acState.jobMode = "slice";
    acState.progressPct = 6;
    acState.progressText = `[1/5 解析原片流] 已载入 ${valid.length} 项原片，正在读取画幅音轨并启动拆解...`;
    render();

    // 2) Fast <30ms probe to populate exact resolution, duration & cover thumbnail on the left source card
    G.rpc("auto_clip_probe_sources", { video_paths: valid }, { silent: true })
      .then((pr) => {
        if (pr && Array.isArray(pr.sources) && pr.sources.length) {
          acState.importedSources = pr.sources;
          if (acState.activeSourceIdx >= pr.sources.length) acState.activeSourceIdx = 0;
          if (!acState.playingSourceInline) {
            render();
          }
        }
      })
      .catch(() => {});

    try {
      const job = await G.rpc("auto_clip_slice", {
        async_job: true,
        video_paths: valid,
        scope: acState.scope,
        product_id: (activeProd && activeProd.id) || "",
        engine_mode: acState.engineMode,
        min_clip_sec: Number(acState.minClipSec) || 1.2,
        max_clip_sec: Number(acState.maxClipSec) || 7.5,
        drop_platform_outro: Boolean(acState.dropPlatformOutro),
        smart_portrait_crop: Boolean(acState.smartPortraitCrop),
      });
      if (job && job.job_id) {
        pollAsyncJob(job.job_id, async (res) => {
          acState.jobMode = "";
          const added = Array.isArray(res.added_clips) ? res.added_clips : [];
          if (added.length) acState.selectedIds = added.map((x) => x.id);
          acState.progressText = `拆解完成：共从 ${acState.importedSources.length || valid.length} 条原片拆出 ${res.added_count || added.length} 段分类切片入库`;
          toast(`自动切片完成：新增 ${res.added_count || added.length} 条分类切片入库！`);
        });
      } else {
        acState.running = false;
        acState.jobMode = "";
        acState.progressPct = 100;
        if (job && Array.isArray(job.added_clips) && job.added_clips.length) {
          acState.selectedIds = job.added_clips.map((x) => x.id);
        }
        await refreshState();
        toast(`自动切片完成：新增 ${(job && job.added_count) || 0} 条分类切片`);
      }
    } catch (err) {
      acState.running = false;
      acState.jobMode = "";
      toast("自动切片失败：" + (err.message || err), true);
      render();
    }
  }

  async function pickAndSliceVideos(isFolder) {
    const G = getG();
    if (!G || acState.running) return;
    let videoPaths = [];
    if (isFolder) {
      const folderPath = (await G.pickFolder({ title: "选择包含待切片原视频的文件夹" })) || "";
      if (!folderPath) return;
      videoPaths = [folderPath];
    } else {
      videoPaths = (await G.pickFiles({ title: "选择 1 条或多条原视频自动切片并归类入库", kind: "video", multiple: true })) || [];
      if (!videoPaths.length) return;
    }
    await importAndSlicePaths(videoPaths, { switchTab: false });
  }

  async function sendShuffledClipsToRemix(targetMode) {
    const G = getG();
    if (!G) return;
    const clips = getParticipatingClips();
    if (!clips.length) {
      toast("切片库暂无可用片段，请先导入视频自动切片", true);
      return;
    }
    const perm = computePreviewSequence(clips.length);
    const shuffledClips = perm.map((idx) => clips[idx]).filter(Boolean);
    const paths = shuffledClips.map((c) => c.path).filter(Boolean);

    if (targetMode === "formula_6") {
      const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
      try {
        const res = await G.rpc("auto_clip_sync_shots", {
          clip_ids: shuffledClips.map((c) => c.id),
          scope: acState.scope,
          product_id: (activeProd && activeProd.id) || "",
        });
        if (typeof G.refreshProductList === "function") await G.refreshProductList();
        if (window.GuaShenjiTools && window.GuaShenjiTools.state) {
          window.GuaShenjiTools.state.remixTopTab = "classic_formula";
          if (typeof window.GuaShenjiTools.renderShenjiRemixView === "function") {
            window.GuaShenjiTools.renderShenjiRemixView();
          }
        }
        G.switchMode("remix");
        toast(`已将 ${res.synced_count || paths.length} 条分类切片按 6 大槽位送入「智能带货混剪」`);
      } catch (err) {
        toast("同步至商品镜头库失败：" + (err.message || err), true);
      }
      return;
    }

    // Default: send shuffled clips directly into Multi-Product Smart Remix (`shenji_multi`)
    if (window.GuaShenjiTools && typeof window.GuaShenjiTools.receiveShuffledClipsFromLibrary === "function") {
      window.GuaShenjiTools.receiveShuffledClipsFromLibrary(paths, acState.bucketLabel);
    } else if (window.GuaShenjiTools && window.GuaShenjiTools.state) {
      const st = window.GuaShenjiTools.state;
      st.remixTopTab = "shenji_multi";
      if (st.mixTasks && st.mixTasks[0]) {
        st.mixTasks[0].video_paths = paths;
        st.mixTasks[0].order = "shuffle";
      }
      G.switchMode("remix");
      if (typeof window.GuaShenjiTools.renderShenjiRemixView === "function") {
        window.GuaShenjiTools.renderShenjiRemixView();
      }
      toast(`已打乱送入 ${paths.length} 条切片至「智能带货混剪」`);
    }
  }

  async function runShuffleExport() {
    const G = getG();
    if (!G || acState.running) return;
    const clips = getParticipatingClips();
    if (clips.length < 2) {
      toast("切片打乱重组至少需要 2 段切片（请先导入视频切片或在左侧勾选至少 2 段）", true);
      return;
    }
    const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    acState.running = true;
    acState.jobMode = "shuffle";
    acState.progressPct = 6;
    acState.progressText = "正在初始化切片打乱序列与音频合成管线...";
    render();

    try {
      const job = await G.rpc("auto_clip_run_shuffle", {
        async_job: true,
        clip_ids: clips.map((c) => c.id),
        scope: acState.scope,
        product_id: (activeProd && activeProd.id) || "",
        shuffle_rule: acState.shuffleRule,
        variant_count: Math.max(1, Math.min(50, Number(acState.variantCount) || 1)),
        lock_first_clip: Boolean(acState.lockFirstClip),
        lock_last_clip: Boolean(acState.lockLastClip),
        audio_mode: acState.audioMode,
        reuse_submode: acState.reuseSubmode,
        narration_text: acState.narrationText,
        voice_provider: acState.voiceProvider,
        voice_id: acState.voiceId,
        rate_pct: Number(acState.ratePct) || 15,
        burn_subtitles: Boolean(acState.burnSubtitles),
        aspect: acState.aspect,
        fit_mode: acState.fitMode,
        qianchuan_auto_fit: Boolean(acState.qianchuanAutoFit),
        dedup_enhanced: Boolean(acState.dedupEnhanced),
        real_camera_gps_enabled: Boolean(acState.realCameraGpsEnabled),
        dynamic_breath_enabled: Boolean(acState.dynamicBreathEnabled),
        wave_feather_frame_enabled: Boolean(acState.waveFeatherFrameEnabled),
        ab_ghost_enabled: Boolean(acState.abGhostEnabled),
        ab_bgm_enabled: Boolean(acState.abBgmEnabled),
        output_dir: acState.outputDir,
        prefix: acState.prefix || "切片重组",
        seed: Number(acState.shuffleSeed) || 123456,
      });
      if (job && job.job_id) {
        pollAsyncJob(job.job_id, async (res) => {
          if (res.script_text && acState.audioMode === "regenerate_tts" && !acState.narrationText.trim()) {
            acState.narrationText = res.script_text;
          }
          toast(`切片打乱导出完成：成功产出 ${(res.outputs && res.outputs.length) || res.count || 1} 条成片！`);
        });
      } else {
        acState.running = false;
        await refreshState();
        toast("切片打乱导出完成");
      }
    } catch (err) {
      acState.running = false;
      toast("切片打乱导出失败：" + (err.message || err), true);
      render();
    }
  }

  function renderVoiceOptionsHtml() {
    const G = getG();
    const voices = (G && G.state && G.state.voices_state && G.state.voices_state.voices) || [
      { id: "zh-CN-XiaoxiaoNeural", name: "晓晓 · 亲切自然带货女声（默认）", provider: "edge" },
      { id: "zh-CN-YunxiNeural", name: "云希 · 阳光干练种草男声", provider: "edge" },
      { id: "zh-CN-XiaoyiNeural", name: "晓伊 · 活力甜美导购女声", provider: "edge" },
      { id: "zh-CN-YunjianNeural", name: "云健 · 沉稳硬核测评男声", provider: "edge" },
    ];
    return voices
      .map((v) => {
        const sel = v.id === acState.voiceId ? "selected" : "";
        return `<option value="${esc(v.id)}" data-prov="${esc(v.provider || "auto_qwen_or_edge")}" ${sel}>${esc(v.name || v.id)}</option>`;
      })
      .join("");
  }

  function render() {
    ensureStyles();
    const host = document.getElementById("autoClipMountHost");
    if (!host) return;

    const participating = getParticipatingClips();
    const nPart = participating.length;
    const previewPerm = computePreviewSequence(nPart);
    const sandboxInnerHtml = renderSandboxRowsHtml(nPart, previewPerm);

    const selIndexMap = new Map();
    participating.forEach((it, idx) => selIndexMap.set(it.id, idx + 1));

    const isSlicingNow = acState.running && acState.jobMode === "slice";
    const curStage = isSlicingNow
      ? inferSliceStageIndex(acState.progressPct, acState.progressText)
      : acState.progressPct >= 100 || acState.allItems.length > 0
      ? 6
      : 0;
    const activeSrc =
      acState.importedSources[Math.min(acState.activeSourceIdx, Math.max(0, acState.importedSources.length - 1))] || null;

    const sourceBreakdownHtml = !activeSrc
      ? ""
      : acState.sourceStripCollapsed && !isSlicingNow
      ? `
        <div style="margin:8px 14px 2px; padding:6px 10px; border-radius:7px; background:#F8FAFC; border:1px solid #E2E8F0; display:flex; align-items:center; justify-content:space-between; font-size:11.5px; color:#334155;">
          <span>已导入原片：<strong>${esc(activeSrc.name)}</strong>${acState.importedSources.length > 1 ? ` 等 ${acState.importedSources.length} 条` : ""} · 已拆出 <strong>${acState.allItems.length}</strong> 段分类切片</span>
          <button type="button" class="ac-btn" id="btnAcToggleSourceStrip" style="height:23px; font-size:11px; padding:0 8px;">展开原片预览</button>
        </div>
      `
      : `
        <div class="ac-src-stage-dock ${!isSlicingNow && acState.allItems.length ? "is-done" : ""}" id="acSourceStageDock">
          <div class="ac-src-player-card" id="acSourcePlayerCard" title="点击原地播放/暂停预览完整导入原片">
            ${(() => {
              if (acState.playingSourceInline && /\.(mp4|mov|mkv|webm|avi|m4v)$/i.test(activeSrc.path || "")) {
                const vInfo = resolveInlineVideoSrc(activeSrc.path, activeSrc.thumb_path);
                return `<video data-ac-raw-path="${esc(activeSrc.path)}" src="${esc(vInfo.src)}" ${vInfo.poster ? `poster="${esc(vInfo.poster)}"` : ""} autoplay controls playsinline></video>`;
              }
              if (activeSrc.thumb_path) {
                return `<img src="${esc(mediaUrl(activeSrc.thumb_path))}" alt="" />`;
              }
              return `<div style="color:#93C5FD; font-size:11px; font-weight:700; text-align:center; padding:6px;">9:16<br>导入原片</div>`;
            })()}
            ${
              acState.playingSourceInline
                ? ""
                : `<span class="ac-src-play-pill">预览原片</span>`
            }
          </div>
          <div class="ac-src-stage-info">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
              <div style="display:flex; align-items:center; gap:6px; min-width:0; flex-wrap:wrap;">
                <span style="font-size:11px; font-weight:800; padding:2px 7px; border-radius:5px; background:${isSlicingNow ? "#2563EB" : "#059669"}; color:#FFFFFF;">
                  ${isSlicingNow ? "正在拆解原片" : "原片已就绪"}
                </span>
                <strong style="font-size:12.5px; color:#0F172A; max-width:260px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(activeSrc.path)}">${esc(activeSrc.name)}</strong>
                ${activeSrc.resolution ? `<span style="font-size:11px; padding:1px 6px; border-radius:4px; background:#FFFFFF; border:1px solid #CBD5E1; color:#334155; font-weight:600;">${esc(activeSrc.resolution)}</span>` : ""}
                ${activeSrc.duration > 0 ? `<span style="font-size:11px; padding:1px 6px; border-radius:4px; background:#FFFFFF; border:1px solid #CBD5E1; color:#1D4ED8; font-weight:700;">${Number(activeSrc.duration).toFixed(1)}s</span>` : ""}
                ${activeSrc.size_mb > 0 ? `<span style="font-size:10.5px; color:#64748B;">${Number(activeSrc.size_mb).toFixed(1)} MB</span>` : ""}
              </div>
              <div style="display:flex; align-items:center; gap:5px; flex-shrink:0;">
                <button type="button" class="ac-btn" id="btnAcNativePreviewSrc" style="height:23px; padding:0 8px; font-size:11px;" title="调用原生 GPU 播放器秒开查看原片">大屏看原片</button>
                <button type="button" class="ac-btn" id="btnAcOpenSideLog" style="height:23px; padding:0 8px; font-size:11px;" title="打开右侧外挂实时运行日志长窗口">运行日志</button>
                ${!isSlicingNow ? `<button type="button" class="ac-btn" id="btnAcToggleSourceStrip" style="height:23px; padding:0 7px; font-size:11px;">收起</button>` : ""}
              </div>
            </div>

            ${
              acState.importedSources.length > 1
                ? `<div style="display:flex; align-items:center; gap:5px; flex-wrap:wrap;">
                     ${acState.importedSources
                       .map(
                         (s, idx) =>
                           `<button type="button" class="ac-filter-pill ${idx === acState.activeSourceIdx ? "is-active" : ""}" data-src-tab="${idx}" style="height:21px; font-size:10.5px;">原片${idx + 1}: ${esc((s.name || "").slice(0, 12))}</button>`
                       )
                       .join("")}
                   </div>`
                : ""
            }

            <div class="ac-step-track">
              ${SLICE_PIPELINE_STEPS.map((st) => {
                const cls = curStage > st.idx ? "is-done" : curStage === st.idx ? "is-active" : "";
                return `<div class="ac-step-pill ${cls}" data-ac-step="${st.idx}">${curStage > st.idx ? "" : ""}${esc(st.short)}</div>`;
              }).join("")}
            </div>

            <div style="display:flex; flex-direction:column; gap:4px;">
              <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; font-size:11.5px;">
                <span id="acLeftBreakdownPhase" style="color:#1E3A8A; font-weight:700; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(
                  isSlicingNow
                    ? acState.progressText
                    : `双引擎拆解分析完成：当前库内共 ${acState.allItems.length} 段分类切片（可点击左侧原片随时对照预览）`
                )}</span>
                <strong id="acLeftBreakdownPct" style="color:#1D4ED8; font-variant-numeric:tabular-nums;">${isSlicingNow ? Math.round(acState.progressPct) : 100}%</strong>
              </div>
              <div class="ac-progress-bar" style="height:7px;">
                <div class="ac-progress-fill" id="acLeftBreakdownFill" style="width:${isSlicingNow ? Math.max(4, Math.min(100, acState.progressPct)) : 100}%;"></div>
              </div>
            </div>
          </div>
        </div>
      `;

    const cardsHtml = !acState.items.length
      ? isSlicingNow
        ? `
          <div style="grid-column:1/-1; padding:34px 20px; text-align:center; color:#1E40AF; border:1.5px dashed #93C5FD; border-radius:10px; background:#EFF6FF;">
            <div style="font-size:13.5px; font-weight:800; color:#1E3A8A; margin-bottom:6px;">正在对上方导入原片执行视觉切镜 + 语音断句 + 6槽4景别归类...</div>
            <div style="font-size:12px; color:#3B82F6;">切分完成后全部片段卡片将自动在此处展开并默认勾选就绪</div>
          </div>
        `
        : `
        <div style="grid-column:1/-1; padding:48px 20px; text-align:center; color:#64748B; border:1.5px dashed #CBD5E1; border-radius:10px; background:#FAFBFC;">
          <div style="font-size:14px; font-weight:700; color:#1E293B; margin-bottom:6px;">当前切片库暂无切片（支持直接拖入本地 MP4 / 文件夹）</div>
          <div style="font-size:12px;">拖入视频或点击顶部「+ 导入视频自动切片」/「+ 文件夹批量切片」，左侧将立即展示原片预览并实时反馈 5 步拆解进度</div>
        </div>
      `
      : acState.items
          .map((it) => {
            const isChecked = acState.selectedIds.includes(it.id);
            const orderNo = selIndexMap.get(it.id) || it.seq_index || 1;
            const isPlaying = acState.activePreviewClipId === it.id;
            const summaryTxt = it.transcript || it.ocr_text || `${it.slot_label || ""} · ${it.shot_type_label || ""}`;
            return `
              <div class="ac-clip-card ${isChecked ? "is-selected" : ""}" data-clip-id="${esc(it.id)}">
                <div class="ac-clip-thumb-wrap" data-act="toggle-play" data-id="${esc(it.id)}" title="点击原地播放/暂停预览该切片">
                  <span class="ac-clip-seq-badge" data-act="toggle-check" data-id="${esc(it.id)}" title="点击勾选/取消参与打乱">#${orderNo}</span>
                  <span class="ac-clip-score-badge">${Number(it.highlight_score || 85)}</span>
                  ${(() => {
                    if (isPlaying) {
                      const cInfo = resolveInlineVideoSrc(it.path, it.thumb_path);
                      return `<video data-ac-raw-path="${esc(it.path)}" src="${esc(cInfo.src)}" ${cInfo.poster ? `poster="${esc(cInfo.poster)}"` : ""} autoplay controls playsinline style="width:100%;height:100%;object-fit:cover;"></video>`;
                    }
                    if (it.thumb_path) {
                      return `<img src="${esc(mediaUrl(it.thumb_path))}" alt="" loading="lazy" />`;
                    }
                    return `<div style="width:100%;height:100%;display:flex;align-items:center;justify-content:center;color:#94A3B8;font-size:12px;">点击预览</div>`;
                  })()}
                  <span class="ac-clip-dur-badge">${Number(it.duration || 0).toFixed(1)}s</span>
                </div>
                <div class="ac-clip-body">
                  <div style="display:flex; align-items:center; justify-content:space-between; gap:4px;">
                    <label style="display:inline-flex; align-items:center; gap:4px; font-weight:700; color:#1E293B; cursor:pointer;">
                      <input type="checkbox" data-act="chk-clip" data-id="${esc(it.id)}" ${isChecked ? "checked" : ""} />
                      <span>片段 #${orderNo}</span>
                    </label>
                    <span style="padding:1px 6px; border-radius:4px; font-size:10.5px; font-weight:700; ${slotBadgeStyle(it.slot)}">${esc((it.slot_label || "").replace(/^\d+\s*/, ""))}</span>
                  </div>
                  <div class="ac-clip-selects">
                    <select class="ac-mini-sel" data-act="change-slot" data-id="${esc(it.id)}" title="修改营销槽位分类">
                      ${SLOT_PILLS.filter((s) => s.id !== "all")
                        .map((s) => `<option value="${esc(s.id)}" ${it.slot === s.id ? "selected" : ""}>${esc(s.label)}</option>`)
                        .join("")}
                    </select>
                    <select class="ac-mini-sel" data-act="change-shottype" data-id="${esc(it.id)}" title="修改画面景别类型">
                      ${SHOT_TYPE_PILLS.filter((s) => s.id !== "all")
                        .map((s) => `<option value="${esc(s.id)}" ${it.shot_type === s.id ? "selected" : ""}>${esc(s.label)}</option>`)
                        .join("")}
                    </select>
                  </div>
                  <div class="ac-clip-txt" title="${esc(summaryTxt)}">${esc(summaryTxt)}</div>
                </div>
              </div>
            `;
          })
          .join("");

    const outputsHtml = !acState.recentOutputs.length
      ? ""
      : `
        <div class="ac-completion-showcase" id="acCompletionShowcaseBox">
          <div class="ac-sec-lbl" style="flex-wrap:wrap; gap:6px;">
            <div style="display:flex; align-items:center; gap:6px;">
              <span style="height:21px; padding:0 8px; border-radius:999px; background:#059669; color:#FFFFFF; font-size:11px; font-weight:800; display:inline-flex; align-items:center;">导出完成</span>
              <span style="color:#064E3B; font-weight:800;">已产出 ${acState.recentOutputs.length} 条打乱成片</span>
            </div>
            <div style="display:flex; gap:5px; flex-wrap:wrap;">
              <button type="button" class="ac-btn ac-btn-emerald" id="btnAcOpenOutDir" style="height:26px; padding:0 10px; font-size:11.5px; font-weight:800;">打开文件夹</button>
              <button type="button" class="ac-btn" id="btnAcClearOutputs" style="height:26px; font-size:11px;">清空记录</button>
            </div>
          </div>
          <div style="display:flex; flex-direction:column; gap:6px; max-height:195px; overflow-y:auto;">
            ${acState.recentOutputs
              .slice(0, 8)
              .map((o) => {
                const fileExists = o.exists !== false;
                const rowStyle = fileExists ? "" : "background:#FFFBEB;border-color:#FDE68A;";
                const titleColor = fileExists ? "#065F46" : "#B45309";
                const subColor = fileExists ? "#047857" : "#92400E";
                return `
              <div class="ac-out-row" data-out-path="${esc(o.output_path)}" data-out-exists="${fileExists ? "1" : "0"}" style="${rowStyle}">
                <div style="min-width:0; flex:1;">
                  <div style="font-weight:700; color:${titleColor}; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="${esc(o.output_path)}">
                    ${fileExists ? "已导出" : "源文件不存在"} · ${esc(o.file_name || "成片.mp4")}
                  </div>
                  <div style="color:${subColor}; font-size:10.5px;">
                    序列 [${esc(o.formula_text || "")}] · ${Number(o.duration || 0).toFixed(1)}s · ${o.audio_mode === "regenerate_tts" ? "新带货配音" : o.reuse_submode === "keep_master_audio" ? "原完整音轨+画面打乱" : "音画同步打乱"}
                  </div>
                </div>
                <div style="display:flex; gap:4px; flex-shrink:0;">
                  ${
                    fileExists
                      ? `
                        <button type="button" class="ac-btn ac-btn-emerald" style="height:24px; padding:0 8px; font-size:11px;" data-act="preview-out" data-path="${esc(o.output_path)}">查看</button>
                        <button type="button" class="ac-btn" style="height:24px; padding:0 8px; font-size:11px; font-weight:700;" data-act="reveal-out" data-path="${esc(o.output_path)}">文件夹</button>
                        <button type="button" class="ac-btn" style="height:24px; padding:0 8px; font-size:11px; color:#1D4ED8; border-color:#BFDBFE; background:#EFF6FF;" data-act="push-qc-out" data-path="${esc(o.output_path)}" title="一键直传至巨量千川视频素材库">推千川</button>
                      `
                      : `
                        <button type="button" class="ac-btn" style="height:24px; padding:0 8px; font-size:11px; color:#B45309; border-color:#FCD34D; background:#FEF3C7;" data-act="missing-out">文件不存在·需重导</button>
                      `
                  }
                </div>
              </div>`;
              })
              .join("")}
          </div>
        </div>
      `;

    const prevGridEl = host.querySelector("#acClipGrid");
    const prevGridScroll = prevGridEl ? prevGridEl.scrollTop : 0;
    host.innerHTML = `
      <div class="ac-shell">
        <!-- Top Slicing Action & Scope Bar -->
        <div class="ac-topbar">
          <div class="ac-topbar-left">
            <div class="ac-scope-seg" id="acScopeSeg">
              <button type="button" class="ac-scope-btn ${acState.scope === "product" ? "is-active" : ""}" data-scope="product">当前商品切片库</button>
              <button type="button" class="ac-scope-btn ${acState.scope === "global" ? "is-active" : ""}" data-scope="global">全局公共切片池</button>
            </div>
            <select class="ctrl-select" id="selAcEngineMode" style="height:30px; font-size:12px; font-weight:600;">
              ${ENGINE_MODES.map((m) => `<option value="${esc(m.id)}" ${acState.engineMode === m.id ? "selected" : ""}>${esc(m.badge)} · ${esc(m.label)}</option>`).join("")}
            </select>
            <label class="chk-label" style="font-size:12px;" title="自动识别并过滤视频末尾抖音/快手/剪映Logo片尾贴，防混剪穿帮">
              <input type="checkbox" id="chkAcDropOutro" ${acState.dropPlatformOutro ? "checked" : ""} />
              <span>自动剔除片尾平台贴</span>
            </label>
            <label class="chk-label" style="font-size:12px;" title="AutoClip 16:9横屏视频用 YuNet 追踪主讲人脸C位无黑边裁成 9:16 竖屏切片">
              <input type="checkbox" id="chkAcPortraitCrop" ${acState.smartPortraitCrop ? "checked" : ""} />
              <span>横屏人脸C位裁9:16</span>
            </label>
          </div>
          <div class="ac-topbar-right">
            <button type="button" class="ac-btn ac-btn-primary" id="btnAcPickVideos" ${acState.running ? "disabled" : ""}>+ 导入视频自动切片</button>
            <button type="button" class="ac-btn" id="btnAcPickFolder" ${acState.running ? "disabled" : ""}>+ 文件夹批量切片</button>
            <button type="button" class="ac-btn" id="btnAcTopSideLog" title="打开/关闭右侧外挂实时运行日志长窗口">运行日志</button>
          </div>
        </div>

        <!-- 2-Column Main Workbench -->
        <div class="ac-grid-main">
          <!-- Left: Dual-Taxonomy Clip Library -->
          <div class="ac-card">
            <div class="ac-card-hd">
              <div class="ac-card-title">
                <span>智能分类切片库 · ${esc(acState.bucketLabel)}</span>
                <span class="uf-count-pill">${acState.items.length} / ${acState.allItems.length} 段</span>
              </div>
              <div style="display:flex; align-items:center; flex-wrap:wrap; gap:5px;">
                <button type="button" class="ac-btn" id="btnAcSelectAll" style="height:26px; font-size:11.5px;">全选当前</button>
                <button type="button" class="ac-btn" id="btnAcClearSel" style="height:26px; font-size:11.5px;">清空勾选 (${acState.selectedIds.length})</button>
                <button type="button" class="ac-btn ac-btn-danger" id="btnAcDeleteSel" style="height:26px; font-size:11.5px;" ${!acState.selectedIds.length ? "disabled" : ""}>删除勾选 (${acState.selectedIds.length})</button>
                <button type="button" class="ac-btn ac-btn-emerald" id="btnAcSendMultiMix" style="height:26px; font-size:11.5px;" title="将当前勾选或筛选的切片打乱后一键送入多商品极速混剪">打乱送入混剪</button>
                <button type="button" class="ac-btn" id="btnAcSync6Slot" style="height:26px; font-size:11.5px;" title="按自动区分的 6 大营销槽位一键同步进当前商品 6 槽镜头库">同步6槽镜头库</button>
              </div>
            </div>

            <!-- Row 1: 6 Marketing Slots Filter -->
            <div class="ac-pill-bar" id="acSlotFilterBar">
              ${SLOT_PILLS.map((p) => {
                const cnt = p.id === "all" ? acState.allItems.length : Number(acState.slotCounts[p.id] || 0);
                return `<button type="button" class="ac-filter-pill ${acState.slotFilter === p.id ? "is-active" : ""}" data-slot="${esc(p.id)}">${esc(p.label)} (${cnt})</button>`;
              }).join("")}
            </div>

            <!-- Row 2: 4 Visual Shot Types + Source Video Filter -->
            <div class="ac-pill-bar" style="background:#FFFFFF; justify-content:space-between;">
              <div style="display:flex; flex-wrap:wrap; gap:5px;" id="acShotTypeFilterBar">
                ${SHOT_TYPE_PILLS.map((p) => {
                  const cnt = p.id === "all" ? acState.allItems.length : Number(acState.shotTypeCounts[p.id] || 0);
                  return `<button type="button" class="ac-filter-pill ${acState.shotTypeFilter === p.id ? "is-active" : ""}" data-stype="${esc(p.id)}">${esc(p.label)} (${cnt})</button>`;
                }).join("")}
              </div>
              <div style="display:flex; align-items:center; gap:6px;">
                <select class="ctrl-select" id="selAcSourceFilter" style="height:26px; font-size:11.5px; max-width:170px;">
                  <option value="all">全部来源原片 (${acState.sources.length})</option>
                  ${acState.sources
                    .map(
                      (s) =>
                        `<option value="${esc(s.source_id)}" ${acState.sourceFilter === s.source_id ? "selected" : ""}>${esc(s.source_name)} (${s.clip_count}段)</option>`
                    )
                    .join("")}
                </select>
              </div>
            </div>

            <!-- Imported Source Video Preview & 5-Step Live Breakdown Workbench -->
            ${sourceBreakdownHtml}

            <!-- Clip Cards Grid -->
            <div class="ac-clip-grid ${acState.dragOverActive ? "is-dragover" : ""}" id="acClipGrid">
              ${cardsHtml}
            </div>
          </div>

          <!-- Right: 1+3+5+2+4 Shuffle Recomposer & Dual-Audio Export Studio -->
          <div class="ac-card">
            <div class="ac-card-hd">
              <div class="ac-card-title">
                <span>切片打乱重组 · 双音频与千川去重导出</span>
              </div>
              <span style="font-size:11.5px; color:#2563EB; font-weight:700;">参与片段：${nPart} 段</span>
            </div>

            <!-- 1. Permutation Formula & Live Sequence Sandbox -->
            <div class="ac-sec-box">
              <div class="ac-sec-lbl">
                <span>1. 切片打乱算法与实时序列沙盘</span>
                <div style="display:flex; align-items:center; gap:6px; font-weight:500;">
                  <span>产出条数</span>
                  <input type="number" class="ctrl-input num-xs" id="inpAcVariantCount" value="${Number(acState.variantCount) || 1}" min="1" max="50" style="width:54px; height:25px;" />
                  <span>条</span>
                </div>
              </div>

              <div class="ac-rule-list" id="acRuleList">
                ${SHUFFLE_RULES.map(
                  (r) => `
                  <div class="ac-rule-item ${acState.shuffleRule === r.id ? "is-active" : ""}" data-rule="${esc(r.id)}">
                    <div style="font-size:12.5px; font-weight:700; color:#0F172A;">${esc(r.title)}</div>
                    <div style="font-size:11px; color:#64748B; margin-top:2px;">${esc(r.desc)}</div>
                  </div>`
                ).join("")}
              </div>

              <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding-top:2px;">
                <div style="display:flex; flex-wrap:wrap; gap:14px;">
                  <label class="chk-label" style="font-size:12px;">
                    <input type="checkbox" id="chkAcLockFirst" ${acState.lockFirstClip ? "checked" : ""} />
                    <span>锁定第 1 段黄金开头不动</span>
                  </label>
                  <label class="chk-label" style="font-size:12px;">
                    <input type="checkbox" id="chkAcLockLast" ${acState.lockLastClip ? "checked" : ""} />
                    <span>锁定最后 1 段引导(CTA)不动</span>
                  </label>
                </div>
                <button type="button" class="ac-btn" id="btnAcRerollSeed" style="height:24px; padding:0 8px; font-size:11px;" title="重新随机生成不重复洗牌种子">换一组排列</button>
              </div>

              <div class="ac-seq-sandbox" id="acSandboxBody">
                ${sandboxInnerHtml}
              </div>
            </div>

            <!-- 2. Dual Audio Mode Selector -->
            <div class="ac-sec-box">
              <div class="ac-sec-lbl">
                <span>2. 音频配置（原片音频复用 / 重新生成带货配音）</span>
              </div>

              <div class="ac-scope-seg" id="acAudioModeSeg" style="width:100%; display:grid; grid-template-columns:1fr 1fr;">
                <button type="button" class="ac-scope-btn ${acState.audioMode === "reuse_original" ? "is-active" : ""}" data-amode="reuse_original">复用原片音频</button>
                <button type="button" class="ac-scope-btn ${acState.audioMode === "regenerate_tts" ? "is-active" : ""}" data-amode="regenerate_tts">重新生成带货音频</button>
              </div>

              ${
                acState.audioMode === "reuse_original"
                  ? `
                  <div style="display:flex; flex-direction:column; gap:6px; background:#F8FAFC; padding:9px 10px; border-radius:8px; border:1px solid #E2E8F0; font-size:12px;">
                    <label style="display:flex; align-items:flex-start; gap:6px; cursor:pointer;">
                      <input type="radio" name="acReuseSub" value="av_sync" ${acState.reuseSubmode !== "keep_master_audio" ? "checked" : ""} style="margin-top:2px;" />
                      <div>
                        <div style="font-weight:700; color:#0F172A;">音画绑定同步打乱（默认 · 声音跟着 1+3+5+2+4 走）</div>
                        <div style="font-size:11px; color:#64748B;">每段切片自带原同期声同步重排，切口内置 15ms 零爆音平滑过渡</div>
                      </div>
                    </label>
                    <label style="display:flex; align-items:flex-start; gap:6px; cursor:pointer;">
                      <input type="radio" name="acReuseSub" value="keep_master_audio" ${acState.reuseSubmode === "keep_master_audio" ? "checked" : ""} style="margin-top:2px;" />
                      <div>
                        <div style="font-weight:700; color:#0F172A;">原完整音轨不动 · 仅画面切片打乱重排</div>
                        <div style="font-size:11px; color:#64748B;">保留 1 / 2 / 3 / 4 / 5 连续完整口播话术不断句，仅把画面打乱为 1+3+5+2+4 防查重</div>
                      </div>
                    </label>
                  </div>
                `
                  : `
                  <div style="display:flex; flex-direction:column; gap:7px; background:#F8FAFC; padding:10px; border-radius:8px; border:1px solid #E2E8F0;">
                    <div style="display:flex; align-items:center; gap:6px;">
                      <input type="text" class="ctrl-input" id="inpAcSellingFocus" value="${esc(acState.sellingFocus)}" placeholder="选填核心卖点侧重（留空则自动提取商品档案与原片卖点）" style="flex:1; height:28px; font-size:11.5px;" />
                      <button type="button" class="ac-btn ac-btn-primary" id="btnAcGenScript" style="height:28px; font-size:11.5px;">AI 生成带货文案</button>
                    </div>
                    <textarea class="ctrl-textarea" id="txtAcNarration" rows="3" placeholder="输入或点击上方按钮一键生成合规带货口播文案（留空导出时也会自动生成）..." style="font-size:12px;">${esc(acState.narrationText)}</textarea>
                    <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px;">
                      <select class="ctrl-select" id="selAcVoiceId" style="flex:1; min-width:170px; height:28px; font-size:11.5px;">
                        ${renderVoiceOptionsHtml()}
                      </select>
                      <span style="font-size:11.5px; color:#475569;">语速+</span>
                      <input type="number" class="ctrl-input num-xs" id="inpAcRatePct" value="${Number(acState.ratePct) || 15}" min="-20" max="45" style="width:48px; height:28px;" />
                      <span style="font-size:11.5px; color:#475569;">%</span>
                      <label class="chk-label" style="font-size:11.5px;">
                        <input type="checkbox" id="chkAcBurnSub" ${acState.burnSubtitles ? "checked" : ""} />
                        <span>自动对齐烧录字幕</span>
                      </label>
                    </div>
                  </div>
                `
              }
            </div>

            <!-- 3. Qianchuan Anti-Duplication Preset Selector -->
            <div class="ac-sec-box">
              <div class="ac-sec-lbl">
                <span>3. 千川投流画幅与防查重套餐（一键点选即可）</span>
                <button type="button" class="link-btn" id="btnAcToggleDedupCustom" style="font-size:11px;">
                  ${acState.dedupCustomOpen ? "收起单项" : "自定义单项"}
                </button>
              </div>
              ${(() => {
                const isHeavy = Boolean(acState.qianchuanAutoFit && acState.dedupEnhanced && acState.realCameraGpsEnabled && acState.dynamicBreathEnabled && acState.abGhostEnabled && acState.abBgmEnabled);
                const isStd = Boolean(acState.qianchuanAutoFit && acState.dedupEnhanced && acState.realCameraGpsEnabled && !acState.dynamicBreathEnabled && !acState.abGhostEnabled && !acState.abBgmEnabled);
                return `
                  <div style="display:grid; grid-template-columns:1fr 1fr; gap:6px;">
                    <div class="ac-rule-item ${isStd ? "is-active" : ""}" data-ac-dedup-preset="std">
                      <div style="font-size:12px; font-weight:700; color:#0F172A;">推荐标准防重</div>
                      <div style="font-size:10.5px; color:#64748B; margin-top:2px;">千川1080×1920 + 暗水印粉碎 + 真机GPS（保原画）</div>
                    </div>
                    <div class="ac-rule-item ${isHeavy ? "is-active" : ""}" data-ac-dedup-preset="heavy">
                      <div style="font-size:12px; font-weight:700; color:#0F172A;">千川满配破重</div>
                      <div style="font-size:10.5px; color:#64748B; margin-top:2px;">再加微呼吸变焦 + 轻音乐铺底 + AB安全光斑</div>
                    </div>
                  </div>
                `;
              })()}
              ${
                acState.dedupCustomOpen
                  ? `<div style="display:grid; grid-template-columns:1fr 1fr; gap:6px; font-size:11.5px; padding-top:4px; border-top:1px dashed #E2E8F0;">
                      <label class="chk-label"><input type="checkbox" id="chkAcQcFit" ${acState.qianchuanAutoFit ? "checked" : ""} /><span>千川 1080×1920 标准画幅自适应</span></label>
                      <label class="chk-label"><input type="checkbox" id="chkAcDedup" ${acState.dedupEnhanced ? "checked" : ""} /><span>DCT频域暗水印与编码指纹粉碎</span></label>
                      <label class="chk-label"><input type="checkbox" id="chkAcGps" ${acState.realCameraGpsEnabled ? "checked" : ""} /><span>真机GPS定位+苹果/佳能机型原子</span></label>
                      <label class="chk-label"><input type="checkbox" id="chkAcBreath" ${acState.dynamicBreathEnabled ? "checked" : ""} /><span>1px 平滑微呼吸推拉变焦</span></label>
                      <label class="chk-label"><input type="checkbox" id="chkAcAbBgm" ${acState.abBgmEnabled ? "checked" : ""} /><span>内置20首轻音乐全曲随机铺底</span></label>
                      <label class="chk-label"><input type="checkbox" id="chkAcAbGhost" ${acState.abGhostEnabled ? "checked" : ""} /><span>AB 安全光斑微影暗纹层</span></label>
                    </div>`
                  : ""
              }
            </div>

            <!-- 4. Sticky Action Bar & Live Progress -->
            <div class="ac-sec-box" style="border-bottom:none;">
              <div style="display:flex; align-items:center; justify-content:space-between; font-size:11.5px; color:#475569;">
                <span id="acProgText" style="white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:84%;">${esc(acState.progressText)}</span>
                <strong id="acProgPct" class="tabular">${Math.round(acState.progressPct)}%</strong>
              </div>
              <div class="ac-progress-bar">
                <div class="ac-progress-fill" id="acProgFill" style="width:${Math.max(2, Math.min(100, acState.progressPct))}%;"></div>
              </div>
              <div style="display:flex; align-items:center; gap:8px; padding-top:4px;">
                <input type="text" class="ctrl-input" id="inpAcPrefix" value="${esc(acState.prefix)}" placeholder="文件前缀" style="width:105px; height:38px; font-size:12px;" title="导出成片命名前缀" />
                <button type="button" class="ac-btn ac-btn-primary ac-btn-lg" id="btnAcRunShuffle" style="flex:1;" ${acState.running ? "disabled" : ""}>
                  ${acState.running ? "正在执行切片重组与防重编码..." : `立即打乱重组导出 (${Math.max(1, Number(acState.variantCount) || 1)} 条)`}
                </button>
                ${
                  acState.running && acState.activeJobId
                    ? `<button type="button" class="ac-btn ac-btn-danger ac-btn-lg" id="btnAcCancelJob">停止</button>`
                    : ""
                }
              </div>
            </div>

            ${outputsHtml}
          </div>
        </div>
      </div>
    `;

    const nextGridEl = host.querySelector("#acClipGrid");
    if (nextGridEl && prevGridScroll > 0) nextGridEl.scrollTop = prevGridScroll;
    bindEvents(host);
    syncShufflePreviewInPlace();
  }

  function bindEvents(host) {
    const G = getG();

    host.querySelectorAll("#acScopeSeg .ac-scope-btn").forEach((btn) => {
      btn.onclick = () => {
        acState.scope = btn.dataset.scope || "product";
        acState.selectedIds = [];
        savePrefs();
        refreshState();
      };
    });

    const engSel = host.querySelector("#selAcEngineMode");
    if (engSel) {
      engSel.onchange = () => {
        acState.engineMode = engSel.value;
        savePrefs();
      };
    }

    const chkOutro = host.querySelector("#chkAcDropOutro");
    if (chkOutro) {
      chkOutro.onchange = () => {
        acState.dropPlatformOutro = chkOutro.checked;
        savePrefs();
      };
    }
    const chkCrop = host.querySelector("#chkAcPortraitCrop");
    if (chkCrop) {
      chkCrop.onchange = () => {
        acState.smartPortraitCrop = chkCrop.checked;
        savePrefs();
      };
    }

    const btnPickV = host.querySelector("#btnAcPickVideos");
    if (btnPickV) btnPickV.onclick = () => pickAndSliceVideos(false);
    const btnPickF = host.querySelector("#btnAcPickFolder");
    if (btnPickF) btnPickF.onclick = () => pickAndSliceVideos(true);
    const openSideLog = () => {
      if (G && typeof G.toggleLogWindow === "function") G.toggleLogWindow("toggle");
    };
    const btnTopLog = host.querySelector("#btnAcTopSideLog");
    if (btnTopLog) btnTopLog.onclick = openSideLog;
    const btnDockLog = host.querySelector("#btnAcOpenSideLog");
    if (btnDockLog) btnDockLog.onclick = openSideLog;

    const btnToggleSrcStrip = host.querySelector("#btnAcToggleSourceStrip");
    if (btnToggleSrcStrip) {
      btnToggleSrcStrip.onclick = () => {
        acState.sourceStripCollapsed = !acState.sourceStripCollapsed;
        acState.playingSourceInline = false;
        render();
      };
    }
    const srcCard = host.querySelector("#acSourcePlayerCard");
    if (srcCard) {
      srcCard.onclick = (e) => {
        if (e.target && e.target.tagName === "VIDEO") return;
        acState.playingSourceInline = !acState.playingSourceInline;
        render();
      };
    }
    const btnNativeSrc = host.querySelector("#btnAcNativePreviewSrc");
    if (btnNativeSrc) {
      btnNativeSrc.onclick = () => {
        const cur = acState.importedSources[acState.activeSourceIdx] || acState.importedSources[0];
        if (!cur || !cur.path || !G) return;
        G.rpc("native_video_preview", { local_path: cur.path, title: cur.name || "导入原片预览" }, { silent: true }).catch(() => {});
      };
    }
    host.querySelectorAll("[data-src-tab]").forEach((tb) => {
      tb.onclick = () => {
        acState.activeSourceIdx = Number(tb.getAttribute("data-src-tab") || 0);
        acState.playingSourceInline = false;
        render();
      };
    });

    // Filter pills
    host.querySelectorAll("#acSlotFilterBar .ac-filter-pill").forEach((b) => {
      b.onclick = () => {
        acState.slotFilter = b.dataset.slot || "all";
        refreshState();
      };
    });
    host.querySelectorAll("#acShotTypeFilterBar .ac-filter-pill").forEach((b) => {
      b.onclick = () => {
        acState.shotTypeFilter = b.dataset.stype || "all";
        refreshState();
      };
    });
    const srcSel = host.querySelector("#selAcSourceFilter");
    if (srcSel) {
      srcSel.onchange = () => {
        acState.sourceFilter = srcSel.value || "all";
        if (acState.sourceFilter !== "all") {
          const hitIdx = acState.importedSources.findIndex((s) => s && s.source_id === acState.sourceFilter);
          if (hitIdx >= 0) {
            acState.activeSourceIdx = hitIdx;
            acState.playingSourceInline = false;
          }
        }
        refreshState();
      };
    }

    const clipGridEl = host.querySelector("#acClipGrid");
    if (clipGridEl) {
      clipGridEl.ondragover = (e) => {
        e.preventDefault();
        if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
        clipGridEl.classList.add("is-dragover");
      };
      clipGridEl.ondragleave = (e) => {
        const rel = e.relatedTarget;
        if (!rel || !clipGridEl.contains(rel)) clipGridEl.classList.remove("is-dragover");
      };
      clipGridEl.ondrop = (e) => {
        e.preventDefault();
        clipGridEl.classList.remove("is-dragover");
        const dt = e.dataTransfer;
        if (!dt || !dt.files || !dt.files.length) return;
        const droppedPaths = [];
        for (let i = 0; i < dt.files.length; i++) {
          const fp = String(dt.files[i].path || "").trim();
          if (fp) droppedPaths.push(fp);
        }
        if (droppedPaths.length) importAndSlicePaths(droppedPaths, { switchTab: false });
      };
    }

    // Batch actions (with Ctrl+Z undo support)
    const setSelectedIdsWithUndo = (nextIds, label) => {
      const prev = acState.selectedIds.slice();
      const next = nextIds.slice();
      if (G && typeof G.pushUndo === "function" && JSON.stringify(prev) !== JSON.stringify(next)) {
        G.pushUndo({
          scope: "auto_clip",
          label: label || "切片勾选变更",
          undo: () => { acState.selectedIds = prev.slice(); render(); },
          redo: () => { acState.selectedIds = next.slice(); render(); },
        });
      }
      acState.selectedIds = next;
      render();
    };

    const btnSelAll = host.querySelector("#btnAcSelectAll");
    if (btnSelAll) {
      btnSelAll.onclick = () => {
        setSelectedIdsWithUndo(acState.items.map((x) => x.id), "全选当前切片");
      };
    }
    const btnClearSel = host.querySelector("#btnAcClearSel");
    if (btnClearSel) {
      btnClearSel.onclick = () => {
        setSelectedIdsWithUndo([], "清空切片勾选");
      };
    }
    const btnDel = host.querySelector("#btnAcDeleteSel");
    if (btnDel) {
      btnDel.onclick = async () => {
        if (!G) return;
        const ids = acState.selectedIds.length ? acState.selectedIds : [];
        if (!ids.length) {
          toast("请先勾选要删除的切片", true);
          return;
        }
        const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
        await G.rpc("auto_clip_delete", {
          clip_ids: ids,
          scope: acState.scope,
          product_id: (activeProd && activeProd.id) || "",
        });
        acState.selectedIds = [];
        await refreshState();
        toast(`已删除 ${ids.length} 条切片`);
      };
    }

    const btnSendMix = host.querySelector("#btnAcSendMultiMix");
    if (btnSendMix) btnSendMix.onclick = () => sendShuffledClipsToRemix("shenji_multi");
    const btnSync6 = host.querySelector("#btnAcSync6Slot");
    if (btnSync6) btnSync6.onclick = () => sendShuffledClipsToRemix("formula_6");

    // Clip card interactions
    host.querySelectorAll("[data-act='chk-clip']").forEach((chk) => {
      chk.onchange = (e) => {
        e.stopPropagation();
        const cid = chk.dataset.id;
        const next = chk.checked
          ? (acState.selectedIds.includes(cid) ? acState.selectedIds.slice() : [...acState.selectedIds, cid])
          : acState.selectedIds.filter((x) => x !== cid);
        setSelectedIdsWithUndo(next, chk.checked ? "勾选切片" : "取消勾选切片");
      };
    });

    host.querySelectorAll("[data-act='toggle-play']").forEach((el) => {
      el.onclick = (e) => {
        if (e.target && (e.target.dataset.act === "toggle-check" || e.target.tagName === "VIDEO")) return;
        const cid = el.dataset.id;
        acState.activePreviewClipId = acState.activePreviewClipId === cid ? "" : cid;
        render();
      };
    });

    host.querySelectorAll("[data-act='toggle-check']").forEach((el) => {
      el.onclick = (e) => {
        e.stopPropagation();
        const cid = el.dataset.id;
        const removing = acState.selectedIds.includes(cid);
        const next = removing
          ? acState.selectedIds.filter((x) => x !== cid)
          : [...acState.selectedIds, cid];
        setSelectedIdsWithUndo(next, removing ? "取消勾选切片" : "勾选切片");
      };
    });

    host.querySelectorAll("[data-act='change-slot']").forEach((sel) => {
      sel.onchange = async () => {
        if (!G) return;
        const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
        await G.rpc("auto_clip_update", {
          clip_id: sel.dataset.id,
          slot: sel.value,
          scope: acState.scope,
          product_id: (activeProd && activeProd.id) || "",
        });
        await refreshState();
      };
    });

    host.querySelectorAll("[data-act='change-shottype']").forEach((sel) => {
      sel.onchange = async () => {
        if (!G) return;
        const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
        await G.rpc("auto_clip_update", {
          clip_id: sel.dataset.id,
          shot_type: sel.value,
          scope: acState.scope,
          product_id: (activeProd && activeProd.id) || "",
        });
        await refreshState();
      };
    });

    // Right column: Shuffle rules & locks
    host.querySelectorAll("#acRuleList .ac-rule-item").forEach((item) => {
      item.onclick = () => {
        acState.shuffleRule = item.dataset.rule || "odd_even";
        savePrefs();
        render();
      };
    });

    const inpVar = host.querySelector("#inpAcVariantCount");
    if (inpVar) {
      inpVar.oninput = () => {
        acState.variantCount = Math.max(1, Math.min(50, Number(inpVar.value) || 1));
        savePrefs();
        const runBtn = host.querySelector("#btnAcRunShuffle");
        if (runBtn && !acState.running) {
          runBtn.textContent = `立即打乱重组导出 (${acState.variantCount} 条)`;
        }
        syncShufflePreviewInPlace();
      };
    }

    const btnReroll = host.querySelector("#btnAcRerollSeed");
    if (btnReroll) {
      btnReroll.onclick = () => {
        acState.shuffleSeed = Math.floor(100000 + Math.random() * 900000);
        if (acState.shuffleRule === "odd_even" && Number(acState.variantCount || 1) === 1) {
          acState.shuffleRule = "random_unique";
          savePrefs();
          render();
          return;
        }
        syncShufflePreviewInPlace();
      };
    }

    const chkFirst = host.querySelector("#chkAcLockFirst");
    if (chkFirst) {
      chkFirst.onchange = () => {
        acState.lockFirstClip = chkFirst.checked;
        savePrefs();
        render();
      };
    }
    const chkLast = host.querySelector("#chkAcLockLast");
    if (chkLast) {
      chkLast.onchange = () => {
        acState.lockLastClip = chkLast.checked;
        savePrefs();
        render();
      };
    }

    // Audio mode switches
    host.querySelectorAll("#acAudioModeSeg .ac-scope-btn").forEach((b) => {
      b.onclick = () => {
        acState.audioMode = b.dataset.amode || "reuse_original";
        savePrefs();
        render();
      };
    });
    host.querySelectorAll("input[name='acReuseSub']").forEach((rad) => {
      rad.onchange = () => {
        if (rad.checked) {
          acState.reuseSubmode = rad.value;
          savePrefs();
        }
      };
    });

    const inpFocus = host.querySelector("#inpAcSellingFocus");
    if (inpFocus) {
      inpFocus.oninput = () => {
        acState.sellingFocus = inpFocus.value;
      };
    }
    const txtNar = host.querySelector("#txtAcNarration");
    if (txtNar) {
      txtNar.oninput = () => {
        acState.narrationText = txtNar.value;
      };
    }
    const btnGenS = host.querySelector("#btnAcGenScript");
    if (btnGenS) {
      btnGenS.onclick = async () => {
        if (!G) return;
        btnGenS.disabled = true;
        btnGenS.textContent = "生成中...";
        try {
          const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
          const clips = getParticipatingClips();
          const res = await G.rpc("auto_clip_generate_script", {
            scope: acState.scope,
            product_id: (activeProd && activeProd.id) || "",
            clip_ids: clips.map((c) => c.id),
            selling_focus: acState.sellingFocus,
          });
          if (res && res.script) {
            acState.narrationText = res.script;
            render();
            toast(`已生成 ${res.char_count || res.script.length} 字合规带货文案`);
          }
        } catch (err) {
          toast("生成带货文案失败：" + (err.message || err), true);
          render();
        }
      };
    }

    const selV = host.querySelector("#selAcVoiceId");
    if (selV) {
      selV.onchange = () => {
        acState.voiceId = selV.value;
        const opt = selV.options[selV.selectedIndex];
        if (opt && opt.dataset.prov) acState.voiceProvider = opt.dataset.prov;
        savePrefs();
      };
    }
    const inpRate = host.querySelector("#inpAcRatePct");
    if (inpRate) {
      inpRate.oninput = () => {
        const parsed = Number(inpRate.value);
        acState.ratePct = Number.isFinite(parsed) ? parsed : 15;
        savePrefs();
      };
    }
    const chkSub = host.querySelector("#chkAcBurnSub");
    if (chkSub) {
      chkSub.onchange = () => {
        acState.burnSubtitles = chkSub.checked;
        savePrefs();
      };
    }

    // Qianchuan presets & custom switches
    const btnAcDedupToggle = host.querySelector("#btnAcToggleDedupCustom");
    if (btnAcDedupToggle) {
      btnAcDedupToggle.onclick = () => {
        acState.dedupCustomOpen = !acState.dedupCustomOpen;
        render();
      };
    }
    host.querySelectorAll("[data-ac-dedup-preset]").forEach((card) => {
      card.onclick = () => {
        const mode = card.dataset.acDedupPreset;
        if (mode === "heavy") {
          acState.qianchuanAutoFit = true;
          acState.dedupEnhanced = true;
          acState.realCameraGpsEnabled = true;
          acState.dynamicBreathEnabled = true;
          acState.abGhostEnabled = true;
          acState.abBgmEnabled = true;
          toast("已切换【千川满配破重】：9:16画幅 + 暗水印粉碎 + 真机GPS + 微呼吸 + 轻音乐 + 光斑暗纹");
        } else {
          acState.qianchuanAutoFit = true;
          acState.dedupEnhanced = true;
          acState.realCameraGpsEnabled = true;
          acState.dynamicBreathEnabled = false;
          acState.abGhostEnabled = false;
          acState.abBgmEnabled = false;
          toast("已切换【推荐标准防重】：千川1080×1920 + 暗水印粉碎 + 真机GPS");
        }
        savePrefs();
        render();
      };
    });
    const bindChk = (id, key) => {
      const el = host.querySelector(id);
      if (el) {
        el.onchange = () => {
          acState[key] = el.checked;
          savePrefs();
          render();
        };
      }
    };
    bindChk("#chkAcQcFit", "qianchuanAutoFit");
    bindChk("#chkAcDedup", "dedupEnhanced");
    bindChk("#chkAcGps", "realCameraGpsEnabled");
    bindChk("#chkAcBreath", "dynamicBreathEnabled");
    bindChk("#chkAcAbBgm", "abBgmEnabled");
    bindChk("#chkAcAbGhost", "abGhostEnabled");

    const inpPfx = host.querySelector("#inpAcPrefix");
    if (inpPfx) {
      inpPfx.oninput = () => {
        acState.prefix = inpPfx.value;
        savePrefs();
      };
    }

    const btnRun = host.querySelector("#btnAcRunShuffle");
    if (btnRun) btnRun.onclick = () => runShuffleExport();

    const btnCancel = host.querySelector("#btnAcCancelJob");
    if (btnCancel) {
      btnCancel.onclick = async () => {
        if (G && acState.activeJobId) {
          await G.rpc("job_cancel", { job_id: acState.activeJobId }, { silent: true }).catch(() => {});
          clearInterval(acState.pollTimer);
          acState.running = false;
          acState.activeJobId = "";
          acState.progressText = "已手动停止当前任务";
          render();
        }
      };
    }

    const btnClearOuts = host.querySelector("#btnAcClearOutputs");
    if (btnClearOuts) {
      btnClearOuts.onclick = async () => {
        if (!G) return;
        const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
        await G.rpc("auto_clip_clear_outputs", {
          scope: acState.scope,
          product_id: (activeProd && activeProd.id) || "",
        });
        await refreshState();
        toast("已清空最近导出记录（本地已导出成片文件均保留）");
      };
    }

    const btnOutDir = host.querySelector("#btnAcOpenOutDir");
    if (btnOutDir) {
      btnOutDir.onclick = () => {
        if (!G) return;
        let dir = String(acState.outputDir || "").trim();
        if (!dir && acState.recentOutputs.length && acState.recentOutputs[0].output_path) {
          const fp = String(acState.recentOutputs[0].output_path).replace(/\//g, "\\");
          const idx = fp.lastIndexOf("\\");
          if (idx > 0) dir = fp.slice(0, idx);
        }
        G.rpc("open_folder", { path: dir }, { silent: true }).catch(() => {
          if (acState.recentOutputs[0] && acState.recentOutputs[0].output_path) {
            G.rpc("reveal_file", { path: acState.recentOutputs[0].output_path }, { silent: true }).catch(() => {});
          }
        });
      };
    }

    host.querySelectorAll("[data-act='missing-out']").forEach((btn) => {
      btn.onclick = () => {
        toast("源文件不存在或已被移动，请重新点击上方「立即打乱重组导出」", true);
      };
    });

    host.querySelectorAll("[data-act='push-qc-out']").forEach((btn) => {
      btn.onclick = () => {
        const p = btn.dataset.path || "";
        if (!p) return;
        if (window.GuaShenjiTools && typeof window.GuaShenjiTools.pushVideosToQianchuan === "function") {
          window.GuaShenjiTools.pushVideosToQianchuan([p]);
        } else if (G) {
          G.rpc("qianchuan_push_videos", { video_paths: [p], open_browser: true }).catch((e) =>
            toast("推送千川失败：" + (e.message || e), true)
          );
        }
      };
    });

    host.querySelectorAll("[data-act='preview-out']").forEach((btn) => {
      btn.onclick = async () => {
        const p = btn.dataset.path || "";
        if (!p || !G) return;
        if (window.GuaShenjiTools && typeof window.GuaShenjiTools.previewLocalVideoNative === "function") {
          window.GuaShenjiTools.previewLocalVideoNative(p);
        } else {
          G.rpc("open_path", { path: p }, { silent: true }).catch(() => {});
        }
      };
    });

    host.querySelectorAll("[data-act='reveal-out']").forEach((btn) => {
      btn.onclick = async () => {
        const p = btn.dataset.path || "";
        if (!p || !G) return;
        try {
          const r = await G.rpc("reveal_file", { path: p, file_path: p }, { silent: true });
          if (r && r.ok === false) {
            toast(r.error || "源文件不存在或已被移动，请重新导出", true);
          }
        } catch (_err) {
          toast("源文件不存在或已被移动，请重新导出", true);
        }
      };
    });
  }

  function init() {
    if (acState.initialized) return;
    acState.initialized = true;
    loadPrefs();
    render();

    const tryBindEvents = () => {
      const G = getG();
      if (!G || typeof G.onEvent !== "function") {
        setTimeout(tryBindEvents, 200);
        return;
      }
      G.onEvent((typeOrEvt, maybeData) => {
        const type = typeof typeOrEvt === "string" ? typeOrEvt : String((typeOrEvt && typeOrEvt.type) || "");
        const data = typeof typeOrEvt === "string" ? maybeData : (typeOrEvt && typeOrEvt.data) || typeOrEvt;
        if (type === "native_files_dropped") {
          const mb = document.getElementById("modalBackdrop");
          if (mb && !mb.hidden) return;
          const panel = document.getElementById("panel-auto_clip");
          const isActive = Boolean(panel && panel.classList.contains("is-active"));
          const dropped = Array.isArray(data && data.paths) ? data.paths : [];
          if (isActive && dropped.length) {
            importAndSlicePaths(dropped, { switchTab: false });
          }
        } else if (
          acState.running &&
          (type === "job_updated" || type === "progress" || type === "job_progress") &&
          data &&
          (!acState.activeJobId || !data.id || data.id === acState.activeJobId)
        ) {
          const nextPct = Number(data.progress ?? data.percent ?? acState.progressPct);
          if (!Number.isNaN(nextPct) && nextPct >= 0) acState.progressPct = nextPct;
          if (data.phase) acState.progressText = String(data.phase);
          updateProgressDomOnly();
        }
      });
    };
    tryBindEvents();
  }

  window.GuaAutoClip = {
    state: acState,
    init,
    render,
    refreshState,
    importAndSlicePaths,
    sendShuffledClipsToRemix,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    setTimeout(init, 80);
  }
})();
