/* ==========================================================================
   瓜瓜带货大师 · 一刀不剪去重与前3秒裂变独立工作台 (studio-uncut-fission.js)
   Crow Video v2.6.1 Clean 2-Column Workspace · Swiss-Minimal Light Surface
   ========================================================================== */
(function () {
  "use strict";

  const STORAGE_KEY = "guashop_uncut_fission_prefs_v1";

  const FISSION_MODES = [
    {
      id: "enhanced",
      title: "日常跑量 · 智能均衡去重",
      desc: "自然流量 / 快手金牛 / 视频号首选 · 保原画转化率 + 清暗水印",
      badge: "均衡",
    },
    {
      id: "deep_v3",
      title: "强力投流 · 破千川极端相似",
      desc: "巨量千川投流 / 同行热门老素材必选 · 含轻度/标准/重度三档",
      badge: "强过审",
    },
    {
      id: "hook_3s_fission",
      title: "前3秒换头 · 爆款赛马裂变",
      desc: "多素材交叉互换前 3 秒黄金开头 + 高点击痛点大字标题",
      badge: "换钩子",
    },
    {
      id: "lossless_scrub",
      title: "0损秒洗 · 仅改MD5 (<1秒/条)",
      desc: "自有原创实拍多号分发 · 不重编码、0 画质损耗秒改哈希",
      badge: "0损极速",
    },
  ];

  const V3_STRENGTHS = [
    { id: "light", label: "轻度 (原画优先)" },
    { id: "standard", label: "标准 (千川推荐)" },
    { id: "heavy", label: "重度 (老素材强洗)" },
  ];

  const COUNT_PRESETS = [1, 3, 5, 10];

  const NAMING_RULES = [
    { id: "spec_number", label: "规范编号 (素材01_01.mp4)" },
    { id: "global_seq", label: "全局流水号 (0001.mp4)" },
    { id: "clean_orig", label: "净化原名" },
    { id: "keep_orig", label: "保留原名" },
  ];

  const TARGET_PLATFORMS = [
    {
      id: "douyin",
      label: "抖音 · 巨量千川 推荐",
      recMode: "deep_v3",
      recV3Strength: "standard",
      recFxPreset: "heavy_antidup",
      recBadge: "实测过首发推荐",
      recTitle: "强力投流 · 破千川极端相似 (标准档) + 4项过首发套餐",
      hint: "实测过千川首发黄金档：正向微加速 (>1.016x 零重复帧) + 深层首帧替换 (0.52s~1.28s) + SEI 剥离 + 真机GPS + 微呼吸变焦 + 4%柔焦暗纹 + 6%轻音乐",
      recMatrix: { freq_dark_wm: true, cmos_sensor: true, first_frame: true, acoustic_reshape: true },
    },
    {
      id: "all_three",
      label: "三端全通投 (抖音+快手+视频号)",
      recMode: "enhanced",
      recV3Strength: "standard",
      recBadge: "三端通投推荐",
      recTitle: "日常跑量 · 智能均衡去重",
      hint: "同时启用 H.264 裸流 SEI 剥离 + 非均匀 I 帧关键帧簇 + 千川 DCT 暗水印粉碎 + L/R 亚毫秒微底噪声学重塑 + 视频号 BT.709 抗二压",
      recMatrix: { freq_dark_wm: true, cmos_sensor: true, first_frame: true, acoustic_reshape: true },
    },
    {
      id: "kuaishou",
      label: "快手 · 磁力金牛",
      recMode: "enhanced",
      recV3Strength: "standard",
      recBadge: "磁力金牛推荐",
      recTitle: "日常跑量 · 智能均衡去重",
      hint: "专攻快手金牛跑量查重：H.264 质数 GOP (keyint=47~61) 关键帧重排 + 响度包络微移，保高画质不伤转化",
      recMatrix: { freq_dark_wm: true, cmos_sensor: true, first_frame: true, acoustic_reshape: true },
    },
    {
      id: "wechat_channels",
      label: "微信视频号 · 腾讯广告",
      recMode: "enhanced",
      recV3Strength: "standard",
      recBadge: "视频号过审推荐",
      recTitle: "日常跑量 · 智能均衡去重",
      hint: "专抗视频号后台二次压缩判重：≥1.8% 亚像素几何呼吸变焦 + BT.709 色域锁定 + ISO-BMFF 原子簇重排",
      recMatrix: { freq_dark_wm: true, cmos_sensor: true, first_frame: true, acoustic_reshape: true },
    },
  ];

  const MATRIX_ITEMS = [
    {
      key: "freq_dark_wm",
      label: "DCT 深度频域暗水印粉碎 (YUV420P Cb/Cr 色度时域高斯微扰 + 双采样拉普拉斯高频锐化)",
    },
    {
      key: "cmos_sensor",
      label: "CMOS 传感器 PRNU 光感指纹擦除 & 亚像素仿射微旋呼吸变焦",
    },
    {
      key: "first_frame",
      label: "0.033s 首帧感知哈希微替换 · H.264 裸流 SEI 指纹剥离 & 非均匀 I 帧关键帧簇重排",
    },
    {
      key: "acoustic_reshape",
      label: "声学超声隐写切除 (>16.2kHz) · L/R 亚毫秒立体声去相关 & -34dB 空气底噪重塑",
    },
  ];

  const EFFECT_PRESETS = [
    {
      id: "heavy_antidup",
      title: "千川过首发套餐 · 4项黄金满配",
      desc: "实测过首发组合：真机GPS指纹 + 微呼吸变焦 + 4%柔焦暗纹 + 6%轻音乐（不挡商品主体）",
      badge: "推荐 · 实测过首发",
      isRec: true,
    },
    {
      id: "clean_gps",
      title: "纯净保原画 · 仅真机指纹",
      desc: "不加贴纸与画面遮挡，仅写入真机GPS定位+苹果/佳能机型原子，100%保原片画质",
      badge: "日常纯净",
      isRec: false,
    },
    {
      id: "face_shield",
      title: "无人出镜挡脸 · 防真人违规",
      desc: "自动追踪人脸贴萌宠/二次元动漫脸/磨砂打码 + 真机GPS + 微呼吸变焦",
      badge: "自动挡脸",
      isRec: false,
    },
    {
      id: "none",
      title: "极速零特效 · 仅底层去重",
      desc: "关闭全部附加画面特效与配乐，仅跑底层暗水印粉碎与声学重塑，导出最快",
      badge: "极速原片",
      isRec: false,
    },
  ];

  function buildBatchCode() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `B${y}${m}${day}`;
  }

  function randomSeedHex() {
    return Math.floor(100000 + Math.random() * 900000).toString(10);
  }

  const ufState = {
    initialized: false,
    materials: [],
    selectedIds: new Set(),
    dragActive: false,
    loadingMaterials: false,

    // Fission parameters (Default: Live-verified Qianchuan First-Release Golden Tier)
    targetPlatform: "douyin",
    mode: "deep_v3",
    v3Strength: "standard",
    hookTextsRaw: "",
    countMode: "preset", // "preset" | "custom"
    fissionCount: 3,
    customCount: 15,
    outputFormat: "mp4", // "mp4" | "mov"
    prefix: "素材",
    namingRule: "spec_number",
    matrix: {
      freq_dark_wm: true,
      cmos_sensor: true,
      first_frame: true,
      acoustic_reshape: true,
    },
    batchCode: buildBatchCode(),
    fingerprintSeed: randomSeedHex(),
    outputDir: "",
    lastActualOutDir: "",
    manifestCsvPath: "",
    qianchuanAutoFit: true,
    qianchuanFitMode: "blur", // "blur" | "cover"
    batchSubfolder: true,
    autoPushQianchuan: false,
    autoRetries: 2,
    previewing6s: false,
    linkQueue: [],
    realCameraGpsEnabled: true,
    customCoverEnabled: false,
    customCoverPath: "",
    customCoverFit: "blur", // "blur" | "cover"
    customCoverInfo: null,
    dynamicBreathEnabled: true,
    waveFeatherFrameEnabled: false,
    abGhostEnabled: true,
    abGhostSource: "builtin", // "builtin" | "folder"
    abVideoFolder: "",
    abGhostAlpha: 0.04,
    abBgmEnabled: true,
    abBgmFolder: "",
    abBgmVolume: 0.06,
    effectsCustomOpen: false,
    advancedOpen: false,

    // Run, telemetry logs & cache stats
    inlineLogOpen: true,
    running: false,
    activeJobId: "",
    pollTimer: null,
    handledJobKeys: new Set(),
    consoleText: "硬件加速反查重管线就绪 · 支持抖音 / 快手 / 视频号链接与本地 MP4 批量裂变",
    consolePercent: 0,
    drawerOpen: false,
    drawerTab: "outputs",
    lastCompletedAt: 0,
    scrollOutputsTopPending: false,
    outputs: [],
    // Multi-batch FIFO queue & non-displacing history (新任务自动排队累加，绝不顶掉进行中或已完成任务)
    taskSeq: 1,
    activeBatch: null,
    queuedBatches: [],
    completedBatches: [],
    submittedMatIds: new Set(),
    logs: [],
    logFilePath: "",
    cacheMb: 0,
    cacheFiles: 0,
    importTransition: {
      active: false,
      count: 0,
      sourceLabel: "",
      pct: 0,
      step: 1,
      phaseText: "",
      items: [],
      doneFlashText: "",
      timer: null,
      flashTimer: null,
    },
  };

  function beginImportTransition(opts = {}) {
    const tr = ufState.importTransition;
    if (tr.timer) clearInterval(tr.timer);
    if (tr.flashTimer) clearTimeout(tr.flashTimer);
    const cnt = Math.max(1, Number(opts.count || (Array.isArray(opts.items) && opts.items.length) || 1));
    const srcLbl = String(opts.sourceLabel || "选品榜 / 外部视频");
    tr.active = true;
    tr.count = cnt;
    tr.sourceLabel = srcLbl;
    tr.pct = 24;
    tr.step = 1;
    tr.doneFlashText = "";
    tr.items = Array.isArray(opts.items) ? opts.items.slice(0, 6) : [];
    tr.phaseText = `1/3 正在拉取 ${cnt} 条无水印原片流并校验编码容器...`;
    render();

    tr.timer = setInterval(() => {
      if (!tr.active) {
        clearInterval(tr.timer);
        tr.timer = null;
        return;
      }
      if (tr.pct < 54) {
        tr.pct = 54;
        tr.step = 2;
        tr.phaseText = `2/3 正在探测 ${cnt} 条原片分辨率、帧率与音轨流信息...`;
      } else if (tr.pct < 82) {
        tr.pct = 82;
        tr.step = 3;
        tr.phaseText = `3/3 正在提取 9:16 首帧缩略图并挂载至待处理列表...`;
      } else if (tr.pct < 92) {
        tr.pct += 2;
      }
      const fillEl = document.getElementById("ufImpTransFill");
      const pctEl = document.getElementById("ufImpTransPct");
      const txtEl = document.getElementById("ufImpTransPhase");
      if (fillEl) fillEl.style.width = `${tr.pct}%`;
      if (pctEl) pctEl.textContent = `${tr.pct}%`;
      if (txtEl) txtEl.textContent = tr.phaseText;
      document.querySelectorAll("[data-uf-imp-step]").forEach((el) => {
        const sIdx = Number(el.getAttribute("data-uf-imp-step") || 1);
        el.classList.toggle("is-done", tr.step > sIdx);
        el.classList.toggle("is-active", tr.step === sIdx);
      });
    }, 620);
  }

  function finishImportTransition(opts = {}) {
    const tr = ufState.importTransition;
    if (tr.timer) {
      clearInterval(tr.timer);
      tr.timer = null;
    }
    tr.active = false;
    tr.pct = 100;
    tr.step = 4;
    const addedN = Number(opts.addedCount ?? ufState.materials.length ?? 0);
    if (opts.errorText) {
      tr.doneFlashText = "";
    } else if (addedN > 0) {
      tr.doneFlashText = `已进入一刀不剪工作台：成功载入 ${addedN} 条无水印原片（已默认勾选，点右下角按钮即可一键裂变）`;
      if (tr.flashTimer) clearTimeout(tr.flashTimer);
      tr.flashTimer = setTimeout(() => {
        tr.doneFlashText = "";
        const flashEl = document.getElementById("ufImpDoneFlash");
        if (flashEl) flashEl.remove();
      }, 4800);
    }
    render();
  }

  /* ==================== Utilities & Host Bridge ==================== */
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

  function baseName(p) {
    const G = getG();
    if (G && typeof G.basename === "function") return G.basename(p);
    const s = String(p || "").replace(/\\/g, "/");
    const idx = s.lastIndexOf("/");
    return idx >= 0 ? s.slice(idx + 1) : s;
  }

  function dirName(p) {
    const raw = String(p || "").trim();
    if (!raw) return "";
    const norm = raw.replace(/\//g, "\\");
    const idx = norm.lastIndexOf("\\");
    return idx > 0 ? norm.slice(0, idx) : "";
  }

  function detectActiveEffectsPreset(sp) {
    const st = sp || {};
    const amb = Boolean(st.ambient_sticker_enabled);
    const face = Boolean(st.face_shield_enabled);
    const gps = Boolean(ufState.realCameraGpsEnabled);
    const breath = Boolean(ufState.dynamicBreathEnabled);
    const wave = Boolean(ufState.waveFeatherFrameEnabled);
    const ghost = Boolean(ufState.abGhostEnabled);
    const bgm = Boolean(ufState.abBgmEnabled);
    if (!amb && !face && !gps && !breath && !wave && !ghost && !bgm) return "none";
    if (!amb && !face && gps && !breath && !wave && !ghost && !bgm) return "clean_gps";
    if (!amb && !face && gps && breath && !wave && ghost && bgm) return "heavy_antidup";
    if (!amb && face && gps && breath && !wave && !ghost && !bgm) return "face_shield";
    return "custom";
  }

  function applyEffectsPreset(presetId, silent = false) {
    const sp =
      (window.GuaShenjiTools && window.GuaShenjiTools.state && window.GuaShenjiTools.state.uncutStickerPrefs) || {};
    if (presetId === "clean_gps") {
      sp.ambient_sticker_enabled = false;
      sp.face_shield_enabled = false;
      ufState.realCameraGpsEnabled = true;
      ufState.dynamicBreathEnabled = false;
      ufState.waveFeatherFrameEnabled = false;
      ufState.abGhostEnabled = false;
      ufState.abBgmEnabled = false;
      saveLocalPrefs();
      if (!silent) showToast("已切换【日常纯净 · 纯净保原画】：仅注入真机GPS与苹果/佳能机型指纹，100%保原画");
    } else if (presetId === "heavy_antidup") {
      sp.ambient_sticker_enabled = false;
      sp.face_shield_enabled = false;
      ufState.realCameraGpsEnabled = true;
      ufState.dynamicBreathEnabled = true;
      ufState.waveFeatherFrameEnabled = false;
      ufState.abGhostEnabled = true;
      ufState.abGhostAlpha = 0.04;
      ufState.abBgmEnabled = true;
      ufState.abBgmVolume = 0.06;
      saveLocalPrefs();
      if (!silent) showToast("已切换【推荐 · 千川过首发套餐】：真机GPS + 微呼吸变焦 + 4%柔焦暗纹 + 6%轻音乐");
    } else if (presetId === "face_shield") {
      sp.ambient_sticker_enabled = false;
      sp.face_shield_enabled = true;
      ufState.realCameraGpsEnabled = true;
      ufState.dynamicBreathEnabled = true;
      ufState.waveFeatherFrameEnabled = false;
      ufState.abGhostEnabled = false;
      ufState.abBgmEnabled = false;
      saveLocalPrefs();
      if (!silent) showToast("已切换【无人出镜挡脸套餐】：自动追踪人脸挡脸 + 真机GPS + 微呼吸变焦");
    } else if (presetId === "none") {
      sp.ambient_sticker_enabled = false;
      sp.face_shield_enabled = false;
      ufState.realCameraGpsEnabled = false;
      ufState.dynamicBreathEnabled = false;
      ufState.waveFeatherFrameEnabled = false;
      ufState.abGhostEnabled = false;
      ufState.abBgmEnabled = false;
      ufState.customCoverEnabled = false;
      saveLocalPrefs();
      if (!silent) showToast("已切换【极速零特效】：仅执行底层频域暗水印粉碎与声学重塑");
    }
  }

  function describeActiveEffectsSummary(sp, isLossless) {
    if (isLossless) return "0损秒洗模式：仅改容器哈希，不叠加画面重编码特效";
    const st = sp || {};
    const names = [];
    if (ufState.realCameraGpsEnabled) names.push("真机GPS指纹");
    if (st.face_shield_enabled) names.push("自动追踪挡脸");
    if (st.ambient_sticker_enabled) names.push("氛围贴纸");
    if (ufState.dynamicBreathEnabled) names.push("微呼吸变焦");
    if (ufState.waveFeatherFrameEnabled) names.push("波浪悬浮框");
    if (ufState.customCoverEnabled) names.push("首图压第0帧");
    if (ufState.abGhostEnabled) names.push(`AB暗纹(${Math.round(ufState.abGhostAlpha * 100)}%)`);
    if (ufState.abBgmEnabled) names.push(`轻音乐(${Math.round(ufState.abBgmVolume * 100)}%)`);
    return names.length ? `已启用 ${names.length} 项：${names.join(" · ")}` : "当前未启用附加画面特效（仅跑底层去重矩阵）";
  }

  function cleanDisplayFileName(rawName, fallbackPath) {
    const src = String(rawName || baseName(fallbackPath) || "未命名视频.mp4").trim();
    return src || "未命名视频.mp4";
  }

  function mediaUrl(pathOrUrl, bustCache) {
    const raw = String(pathOrUrl || "").trim();
    if (!raw) return "";
    if (/^(https?:|file:|blob:|data:|\/)/i.test(raw)) {
      if (bustCache && (/^file:/i.test(raw) || /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?\//i.test(raw) || raw.startsWith("/"))) {
        return raw + (raw.includes("?") ? "&t=" : "?t=") + Date.now();
      }
      return raw;
    }
    const G = getG();
    const url = G && typeof G.fileUrl === "function" ? G.fileUrl(raw) : "file:///" + raw.replace(/\\/g, "/");
    if (bustCache) {
      return url + (url.includes("?") ? "&t=" : "?t=") + Date.now();
    }
    return url;
  }

  function getLiveHttpPort() {
    const G = getG();
    const p = Number((G && G.state && G.state.mcp_state && G.state.mcp_state.port) || 0);
    return p > 0 ? p : 0;
  }

  function resolveCoverSrc(item) {
    if (!item) return "";
    if (item.cover) return mediaUrl(item.cover);
    const port = getLiveHttpPort();
    const localP = item.path || item.output_path || "";
    const remoteU = item.video_url || "";
    if (port > 0 && (localP || remoteU)) {
      const qs = new URLSearchParams();
      if (localP) qs.set("video_path", localP);
      else if (remoteU) qs.set("video_url", remoteU);
      if (item.decode_key) qs.set("decode_key", item.decode_key);
      return `http://127.0.0.1:${port}/api/cover.jpg?${qs.toString()}`;
    }
    return "";
  }

  function applyPlatformRecommendation(platId, silent) {
    const pObj = TARGET_PLATFORMS.find((x) => x.id === platId) || TARGET_PLATFORMS[0];
    ufState.targetPlatform = pObj.id;
    ufState.mode = pObj.recMode || "enhanced";
    if (pObj.recV3Strength) ufState.v3Strength = pObj.recV3Strength;
    if (pObj.recMatrix) {
      Object.assign(ufState.matrix, pObj.recMatrix);
    }
    if (pObj.recFxPreset) {
      applyEffectsPreset(pObj.recFxPreset, true);
    }
    saveLocalPrefs();
    if (!silent) {
      showToast(`已切换【${pObj.label}】并自动配齐过首发推荐方案：${pObj.recTitle}`);
    }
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
    let lastUnknownErr = null;
    for (const m of list) {
      try {
        const data = await G.rpc(m, args || {}, { silent: true });
        return { ok: true, method: m, data };
      } catch (err) {
        if (isUnknownRpcError(err)) {
          lastUnknownErr = err;
          continue;
        }
        if (!options.silent) {
          showToast(err.message || "操作执行失败", true);
        }
        throw err;
      }
    }
    if (!options.allowFallback && !options.silent && lastUnknownErr) {
      showToast(lastUnknownErr.message || "接口暂未就绪", true);
    }
    return { ok: false, unimplemented: true, data: null };
  }

  function loadLocalPrefs() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const p = JSON.parse(raw);
      if (!p || typeof p !== "object") return;
      if (p.targetPlatform && TARGET_PLATFORMS.some((x) => x.id === p.targetPlatform)) {
        ufState.targetPlatform = p.targetPlatform;
      }
      if (p.mode === "gentle") {
        ufState.mode = "deep_v3";
        ufState.v3Strength = "light";
      } else if (p.mode && FISSION_MODES.some((x) => x.id === p.mode)) {
        ufState.mode = p.mode;
      }
      if (p.v3Strength && V3_STRENGTHS.some((x) => x.id === p.v3Strength)) ufState.v3Strength = p.v3Strength;
      if (typeof p.hookTextsRaw === "string") ufState.hookTextsRaw = p.hookTextsRaw;
      if (p.countMode === "custom" || p.countMode === "preset") ufState.countMode = p.countMode;
      if (typeof p.fissionCount === "number" && p.fissionCount >= 1) ufState.fissionCount = Math.min(300, Math.round(p.fissionCount));
      if (typeof p.customCount === "number" && p.customCount >= 1) ufState.customCount = Math.min(300, Math.round(p.customCount));
      if (p.outputFormat === "mp4" || p.outputFormat === "mov") ufState.outputFormat = p.outputFormat;
      if (typeof p.prefix === "string" && p.prefix.trim()) ufState.prefix = p.prefix.trim();
      if (p.namingRule && NAMING_RULES.some((x) => x.id === p.namingRule)) ufState.namingRule = p.namingRule;
      if (p.matrix && typeof p.matrix === "object") {
        MATRIX_ITEMS.forEach((it) => {
          if (typeof p.matrix[it.key] === "boolean") ufState.matrix[it.key] = p.matrix[it.key];
        });
      }
      if (typeof p.outputDir === "string" && p.outputDir.trim()) ufState.outputDir = p.outputDir.trim();
      if (typeof p.qianchuanAutoFit === "boolean") ufState.qianchuanAutoFit = p.qianchuanAutoFit;
      if (p.qianchuanFitMode === "blur" || p.qianchuanFitMode === "cover") ufState.qianchuanFitMode = p.qianchuanFitMode;
      if (typeof p.batchSubfolder === "boolean") ufState.batchSubfolder = p.batchSubfolder;
      if (typeof p.autoPushQianchuan === "boolean") ufState.autoPushQianchuan = p.autoPushQianchuan;
      if (typeof p.autoRetries === "number" && p.autoRetries >= 0 && p.autoRetries <= 3) ufState.autoRetries = Math.round(p.autoRetries);
      if (typeof p.realCameraGpsEnabled === "boolean") ufState.realCameraGpsEnabled = p.realCameraGpsEnabled;
      if (typeof p.customCoverEnabled === "boolean") ufState.customCoverEnabled = p.customCoverEnabled;
      if (typeof p.customCoverPath === "string") ufState.customCoverPath = p.customCoverPath.trim();
      if (p.customCoverFit === "blur" || p.customCoverFit === "cover") ufState.customCoverFit = p.customCoverFit;
      if (typeof p.dynamicBreathEnabled === "boolean") ufState.dynamicBreathEnabled = p.dynamicBreathEnabled;
      if (typeof p.waveFeatherFrameEnabled === "boolean") ufState.waveFeatherFrameEnabled = p.waveFeatherFrameEnabled;
      if (typeof p.abGhostEnabled === "boolean") ufState.abGhostEnabled = p.abGhostEnabled;
      if (p.abGhostSource === "builtin" || p.abGhostSource === "folder") ufState.abGhostSource = p.abGhostSource;
      if (typeof p.abVideoFolder === "string") ufState.abVideoFolder = p.abVideoFolder.trim();
      if (typeof p.abGhostAlpha === "number" && p.abGhostAlpha >= 0.015 && p.abGhostAlpha <= 0.12) {
        ufState.abGhostAlpha = p.abGhostAlpha;
      }
      if (typeof p.abBgmEnabled === "boolean") ufState.abBgmEnabled = p.abBgmEnabled;
      if (typeof p.abBgmFolder === "string") ufState.abBgmFolder = p.abBgmFolder.trim();
      if (typeof p.abBgmVolume === "number" && p.abBgmVolume >= 0.02 && p.abBgmVolume <= 0.45) {
        ufState.abBgmVolume = p.abBgmVolume;
      }
      if (p.stickerPrefs && typeof p.stickerPrefs === "object" && window.GuaShenjiTools && window.GuaShenjiTools.state) {
        Object.assign(window.GuaShenjiTools.state.uncutStickerPrefs, p.stickerPrefs);
      }
      // One-time migration to activate the live-verified Qianchuan First-Release Golden Tier by default
      if (!p.firstReleasePresetV45) {
        ufState.targetPlatform = "douyin";
        ufState.mode = "deep_v3";
        ufState.v3Strength = "standard";
        MATRIX_ITEMS.forEach((it) => { ufState.matrix[it.key] = true; });
        applyEffectsPreset("heavy_antidup", true);
      }
    } catch (_e) {
      /* ignore storage corruption */
    }
  }

  function saveLocalPrefs() {
    try {
      const stPrefs = (window.GuaShenjiTools && window.GuaShenjiTools.state && window.GuaShenjiTools.state.uncutStickerPrefs) || null;
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          targetPlatform: ufState.targetPlatform,
          mode: ufState.mode,
          v3Strength: ufState.v3Strength,
          hookTextsRaw: ufState.hookTextsRaw,
          countMode: ufState.countMode,
          fissionCount: ufState.fissionCount,
          customCount: ufState.customCount,
          outputFormat: ufState.outputFormat,
          prefix: ufState.prefix,
          namingRule: ufState.namingRule,
          matrix: ufState.matrix,
          outputDir: ufState.outputDir,
          qianchuanAutoFit: ufState.qianchuanAutoFit,
          qianchuanFitMode: ufState.qianchuanFitMode,
          batchSubfolder: ufState.batchSubfolder,
          autoPushQianchuan: ufState.autoPushQianchuan,
          autoRetries: ufState.autoRetries,
          realCameraGpsEnabled: ufState.realCameraGpsEnabled,
          customCoverEnabled: ufState.customCoverEnabled,
          customCoverPath: ufState.customCoverPath,
          customCoverFit: ufState.customCoverFit,
          dynamicBreathEnabled: ufState.dynamicBreathEnabled,
          waveFeatherFrameEnabled: ufState.waveFeatherFrameEnabled,
          abGhostEnabled: ufState.abGhostEnabled,
          abGhostSource: ufState.abGhostSource,
          abVideoFolder: ufState.abVideoFolder,
          abGhostAlpha: ufState.abGhostAlpha,
          abBgmEnabled: ufState.abBgmEnabled,
          abBgmFolder: ufState.abBgmFolder,
          abBgmVolume: ufState.abBgmVolume,
          stickerPrefs: stPrefs,
          firstReleasePresetV45: true,
        })
      );
    } catch (_e) {
      /* ignore quota */
    }
  }

  function getEffectiveOutputDir() {
    if (ufState.outputDir && ufState.outputDir.trim()) return ufState.outputDir.trim();
    const G = getG();
    const appDir = G && G.state && G.state.settings && G.state.settings.output_dir;
    return String(appDir || "outputs\\成片导出");
  }

  function getEffectiveFissionCount() {
    const n = ufState.countMode === "custom" ? Number(ufState.customCount || 1) : Number(ufState.fissionCount || 1);
    return Math.max(1, Math.min(300, Math.round(n || 1)));
  }

  /* ==================== Data Normalizers ==================== */
  function normalizeMaterial(raw, idx = 0) {
    if (typeof raw === "string") {
      const p = raw.trim();
      return {
        id: "mat_" + Math.abs(hashCode(p)) + "_" + idx,
        path: p,
        video_url: "",
        decode_key: "",
        name: cleanDisplayFileName("", p),
        cover: "",
        resolution: "1080×1920",
        duration_sec: 0,
        duration_text: "待探测",
        has_audio: true,
      };
    }
    const obj = raw && typeof raw === "object" ? raw : {};
    const pathStr = String(
      obj.video_path || obj.local_video_path || obj.local_path || obj.path || obj.file_path || ""
    ).trim();
    const urlStr = String(obj.video_url || obj.download_url || obj.share_url || obj.url || "").trim();
    const id = String(
      obj.id || obj.material_id || obj.item_id || "mat_" + Math.abs(hashCode(pathStr || urlStr || String(idx)))
    );
    const width = Number(obj.width || 0);
    const height = Number(obj.height || 0);
    let resText = String(obj.resolution || "").trim();
    if (!resText && width > 0 && height > 0) {
      resText = `${width}×${height}`;
    }
    if (!resText) resText = "1080×1920";

    const durNum = Number(obj.duration_sec ?? obj.duration ?? 0);
    let durText = String(obj.duration_text || "").trim();
    if (!durText) {
      durText = durNum > 0 ? `${durNum.toFixed(1)}s` : "15.0s";
    }
    const hasAudio = obj.has_audio !== undefined ? Boolean(obj.has_audio) : obj.audio !== false;
    const coverStr = String(obj.cover_path || obj.thumb_path || obj.cover_url || obj.cover || "").trim();
    const titleStr = cleanDisplayFileName(obj.clean_name || obj.filename || obj.name || obj.title, pathStr);

    const platRaw = String(obj.platform || obj.source || "local").toLowerCase();
    let platLabel = "本地MP4";
    let platChipStyle = "";
    if (platRaw.includes("douyin") || platRaw.includes("qianchuan")) {
      platLabel = "抖音";
      platChipStyle = "background:#EFF6FF;color:#1D4ED8;border-color:#BFDBFE;";
    } else if (platRaw.includes("kuaishou") || platRaw.includes("jinniu")) {
      platLabel = "快手";
      platChipStyle = "background:#FFF7ED;color:#C2410C;border-color:#FED7AA;";
    } else if (platRaw.includes("wechat") || platRaw.includes("wx")) {
      platLabel = "视频号";
      platChipStyle = "background:#ECFDF5;color:#047857;border-color:#A7F3D0;";
    } else if (String(obj.source || "") === "folder") {
      platLabel = "批量文件夹";
    }

    return {
      id,
      path: pathStr,
      video_url: urlStr,
      decode_key: String(obj.decode_key || obj.channels_decode_key || ""),
      name: titleStr,
      cover: coverStr,
      resolution: resText,
      duration_sec: durNum,
      duration_text: durText,
      has_audio: hasAudio,
      platform_label: platLabel,
      platform_style: platChipStyle,
      quality_label: String(obj.quality_label || "").trim(),
    };
  }

  function normalizeOutput(raw, idx = 0) {
    if (typeof raw === "string") {
      const p = raw.trim();
      return {
        id: "out_" + idx + "_" + Math.abs(hashCode(p)),
        output_path: p,
        name: baseName(p) || `裂变成片_${idx + 1}.mp4`,
        source_name: "",
        md5_changed: true,
        new_md5: "",
        diff_pct: ufState.mode === "lossless_scrub" ? 0.2 : 24.6,
        diff_label: ufState.mode === "lossless_scrub" ? "容器洗码去重" : "极高原创度",
        duration_text: "",
        cover: "",
      };
    }
    const o = raw && typeof raw === "object" ? raw : {};
    const outPath = String(o.output_path || o.video_path || o.path || o.file_path || "").trim();
    const rawDiff =
      o.dhash_diff_pct ?? o.visual_diff_pct ?? o.frame_diff_pct ?? o.diff_pct ?? o.similarity_diff_pct;
    let diffPct = typeof rawDiff === "number" ? Number(rawDiff) : Number.parseFloat(String(rawDiff ?? ""));
    if (!Number.isFinite(diffPct)) {
      diffPct =
        ufState.mode === "lossless_scrub"
          ? 0.2
          : ufState.mode === "gentle"
          ? 14.8
          : ufState.mode === "deep_v3"
          ? 32.4
          : 23.8;
    }
    let diffLabel = String(o.diff_label || o.originality_label || "").trim();
    if (!diffLabel) {
      if (ufState.mode === "lossless_scrub" && diffPct < 1.5) diffLabel = "0损洗码改MD5";
      else if (diffPct >= 15) diffLabel = "极高原创度";
      else if (diffPct >= 6) diffLabel = "高原创度";
      else diffLabel = "指纹已重构";
    }
    const rawWidth = Number(o.width || (ufState.qianchuanAutoFit && ufState.mode !== "lossless_scrub" ? 1080 : 0));
    const rawHeight = Number(o.height || (ufState.qianchuanAutoFit && ufState.mode !== "lossless_scrub" ? 1920 : 0));
    return {
      id: String(o.id || "out_" + idx + "_" + Math.abs(hashCode(outPath || String(idx)))),
      output_path: outPath,
      name: cleanDisplayFileName(o.filename || o.name, outPath) || `裂变成片_${idx + 1}.mp4`,
      source_name: String(o.source_name || baseName(o.source_path || "") || ""),
      md5_changed: o.md5_changed !== false,
      new_md5: String(o.new_md5 || o.output_md5 || o.md5 || "").slice(0, 12),
      diff_pct: Math.max(0, Math.min(99.9, diffPct)),
      diff_label: diffLabel,
      width: rawWidth,
      height: rawHeight,
      resolution_text: rawWidth > 0 && rawHeight > 0 ? `${rawWidth}×${rawHeight}` : "1080×1920",
      has_audio: o.has_audio !== false,
      duration_text: o.duration ? `${Number(o.duration).toFixed(1)}s` : String(o.duration_text || ""),
      cover: String(o.cover_path || o.thumb_path || o.cover || ""),
    };
  }

  function hashCode(str) {
    let h = 0;
    const s = String(str || "");
    for (let i = 0; i < s.length; i++) {
      h = (Math.imul(31, h) + s.charCodeAt(i)) | 0;
    }
    return h;
  }

  function mergeMaterials(list, autoSelectNew = true, replaceAll = false) {
    const incoming = (Array.isArray(list) ? list : []).map((it, i) => normalizeMaterial(it, i));
    if (replaceAll) {
      ufState.materials = incoming;
      const validIds = new Set(incoming.map((x) => x.id));
      Array.from(ufState.selectedIds).forEach((id) => {
        if (!validIds.has(id)) ufState.selectedIds.delete(id);
      });
      if (autoSelectNew && ufState.selectedIds.size === 0) {
        incoming.forEach((x) => ufState.selectedIds.add(x.id));
      }
      return incoming.length;
    }

    const byKey = new Map();
    ufState.materials.forEach((m) => {
      const k = m.path || m.video_url || m.id;
      byKey.set(k, m);
    });
    let added = 0;
    incoming.forEach((m) => {
      const k = m.path || m.video_url || m.id;
      if (byKey.has(k)) {
        const existing = byKey.get(k);
        Object.assign(existing, m, { id: existing.id });
        if (autoSelectNew) ufState.selectedIds.add(existing.id);
      } else {
        ufState.materials.push(m);
        byKey.set(k, m);
        if (autoSelectNew) ufState.selectedIds.add(m.id);
        added++;
      }
    });
    return added;
  }

  function applyImportedResult(res, options = {}) {
    if (!res || typeof res !== "object") return;
    const list = Array.isArray(res.materials) ? res.materials : (Array.isArray(res.items) ? res.items : []);
    if (!list.length) return;
    const replaceSelection = Boolean(options && options.replaceSelection);
    const prevSelected = new Set(ufState.selectedIds);
    const incoming = list.map((it, i) => normalizeMaterial(it, i));
    ufState.materials = incoming;
    ufState.selectedIds.clear();
    const targetIds = Array.isArray(res.target_material_ids) && res.target_material_ids.length
      ? new Set(res.target_material_ids.map(String))
      : null;
    incoming.forEach((m) => {
      const isNewlyTargeted = targetIds && targetIds.has(m.id);
      if (ufState.running || ufState.queuedBatches.length > 0) {
        // When a task is already running/queued, auto-tick newly arrived videos without re-ticking materials already submitted to active batches
        if (isNewlyTargeted || (!ufState.submittedMatIds.has(m.id) && prevSelected.has(m.id))) {
          ufState.selectedIds.add(m.id);
        }
      } else if ((!replaceSelection && prevSelected.has(m.id)) || !targetIds || isNewlyTargeted) {
        ufState.selectedIds.add(m.id);
      }
    });
    if (ufState.selectedIds.size === 0) {
      incoming.forEach((m) => ufState.selectedIds.add(m.id));
    }
    // Auto-match platform recommendation when all imported materials come from the same platform!
    const plats = new Set(
      incoming
        .map((m) => {
          const lb = String(m.platform_label || "");
          if (lb.includes("快手")) return "kuaishou";
          if (lb.includes("视频号")) return "wechat_channels";
          if (lb.includes("抖音")) return "douyin";
          return "";
        })
        .filter(Boolean)
    );
    if (plats.size === 1) {
      const onlyPlat = Array.from(plats)[0];
      applyPlatformRecommendation(onlyPlat, true);
    }
    render();
  }
  /* ==================== HD 9:16 Video Preview Modal ==================== */
  async function openVideoPreviewModal(target) {
    const G = getG();
    const title = cleanDisplayFileName(target && (target.name || target.title), target && (target.output_path || target.path));
    const rawPath = String((target && (target.output_path || target.path || target.video_path || target.local_path)) || "").trim();
    const rawUrl = String((target && (target.video_url || target.share_url || target.url)) || "").trim();
    const decodeKey = String((target && target.decode_key) || "").trim();
    const posterUrl = resolveCoverSrc(target);

    if (!rawPath && !rawUrl) {
      showToast("当前条目暂无可预览的视频路径或链接", true);
      return;
    }

    // Prefer Native GPU Direct H.264/HEVC Player (`QMediaPlayer` + `QVideoWidget`, 0.2s load & zero WebM transcode wait!)
    if (G && typeof G.rpc === "function") {
      try {
        const nativeRes = await G.rpc(
          "native_video_preview",
          {
            item_id: String((target && target.id) || ""),
            source_module: "uncut",
            title,
            platform_label: String((target && target.platform_label) || (target && target.output_path ? "一刀不剪裂变成片" : "待裂变原片")),
            meta_text: rawPath || rawUrl,
            duration: Number((target && (target.duration_sec || target.duration)) || 0),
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
        /* fallback to web modal only in headless browser mode */
      }
    }

    let activeVideoEl = null;
    openAppModal({
      title: `高清竖屏预览 · ${title}`,
      size: "modal-md",
      bodyHtml: `
        <div class="uf-preview-stage">
          <div class="uf-preview-player-box">
            <video
              id="ufModalVideoPlayer"
              controls
              autoplay
              playsinline
              ${posterUrl ? `poster="${esc(posterUrl)}"` : ""}
            ></video>
            <div class="uf-preview-loading" id="ufModalVideoStatus">正在转封装高清 WebM 预览流...</div>
          </div>
          <div class="uf-preview-meta">
            <span class="uf-meta-name" title="${esc(rawPath || rawUrl)}">${esc(rawPath || rawUrl)}</span>
          </div>
        </div>
      `,
      footerHtml: `
        ${rawPath ? `<button type="button" class="btn" id="btnUfPreviewReveal">定位文件</button>` : ""}
        <button type="button" class="btn btn-primary" id="btnUfPreviewClose" data-close-modal="1">关闭预览</button>
      `,
      onMount(bodyEl, footEl) {
        activeVideoEl = bodyEl.querySelector("#ufModalVideoPlayer");
        const statusEl = bodyEl.querySelector("#ufModalVideoStatus");
        const closeBtn = footEl.querySelector("#btnUfPreviewClose");
        const revealBtn = footEl.querySelector("#btnUfPreviewReveal");

        const stopPlayback = () => {
          if (activeVideoEl) {
            try {
              activeVideoEl.pause();
              activeVideoEl.removeAttribute("src");
              activeVideoEl.load();
            } catch (_e) {
              /* ignore */
            }
          }
        };

        if (closeBtn) {
          closeBtn.addEventListener("click", () => {
            stopPlayback();
            closeAppModal();
          });
        }
        if (revealBtn && rawPath) {
          revealBtn.addEventListener("click", () => revealLocalFile(rawPath));
        }

        (async () => {
          let playTarget = "";
          let resolvedCover = "";

          if (G && typeof G.rpc === "function") {
            try {
              const prev = await G.rpc(
                "radar_preview_video",
                {
                  item_id: (target && target.id) || "",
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
                resolvedCover = String(prev.cover_path || prev.cover_url || "").trim();
              }
            } catch (_err1) {
              /* fallback to ensure_web_preview */
            }

            if ((!playTarget || (!/\.webm($|\?)/i.test(playTarget) && !/^https?:/i.test(playTarget))) && (playTarget || rawPath)) {
              const localCandidate = playTarget || rawPath;
              if (!/^https?:/i.test(localCandidate)) {
                try {
                  const webPrev = await G.rpc(
                    "ensure_web_preview",
                    { path: localCandidate, video_path: localCandidate },
                    { silent: true }
                  );
                  if (webPrev && (webPrev.preview_video_path || webPrev.preview_url || webPrev.webm_path)) {
                    playTarget = String(webPrev.preview_video_path || webPrev.preview_url || webPrev.webm_path).trim();
                  }
                  if (!resolvedCover && webPrev && webPrev.cover_path) {
                    resolvedCover = String(webPrev.cover_path).trim();
                  }
                } catch (_err2) {
                  /* fallback to raw path */
                }
              }
            }
          }

          const finalTarget = playTarget || rawPath || rawUrl;
          if (!activeVideoEl || !document.body.contains(activeVideoEl)) return;
          if (resolvedCover) {
            activeVideoEl.setAttribute("poster", mediaUrl(resolvedCover, true));
          }
          if (!finalTarget) {
            if (statusEl) statusEl.textContent = "无法加载视频预览流";
            return;
          }
          activeVideoEl.onloadeddata = () => {
            if (statusEl) statusEl.hidden = true;
          };
          activeVideoEl.onerror = () => {
            if (statusEl) {
              statusEl.hidden = false;
              statusEl.textContent = "视频流加载失败，请点击下方「定位文件」使用系统播放器查看";
            }
          };
          activeVideoEl.src = mediaUrl(finalTarget, true);
          activeVideoEl.load();
          activeVideoEl.play().catch(() => {
            if (statusEl) statusEl.hidden = true;
          });
        })();
      },
    });
  }

  async function revealLocalFile(filePath) {
    const G = getG();
    if (!G || !filePath) return;
    try {
      await G.rpc("reveal_file", { path: filePath, file_path: filePath }, { silent: true });
    } catch (_e) {
      const dir = String(filePath).replace(/[\\/][^\\/]+$/, "") || getEffectiveOutputDir();
      G.rpc("open_folder", { path: dir }, { silent: true }).catch(() => {});
    }
  }

  /* ==================== Scoped Swiss-Minimal Styles ==================== */
  function ensureScopedStyles() {
    if (document.getElementById("ufScopedStyles")) return;
    const style = document.createElement("style");
    style.id = "ufScopedStyles";
    style.textContent = `
      .uf-workspace {
        display: grid;
        grid-template-columns: minmax(320px, 41fr) minmax(430px, 59fr);
        grid-template-rows: minmax(0, 1fr);
        gap: 12px;
        width: 100%;
        min-width: 0;
        align-items: stretch;
        height: 100%;
        max-height: calc(100vh - 172px);
        min-height: 440px;
      }
      @media (max-width: 1040px) {
        .uf-workspace { grid-template-columns: 1fr; height: auto; }
      }
      .uf-box {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        display: flex;
        flex-direction: column;
        min-width: 0;
        min-height: 0;
        max-height: 100%;
        overflow: hidden;
      }
      .uf-box-hd {
        padding: 10px 13px;
        border-bottom: 1px solid #E2E8F0;
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
        background: #FFFFFF;
      }
      .uf-box-title-wrap {
        display: flex;
        align-items: center;
        gap: 7px;
      }
      .uf-box-title {
        font-size: 13.5px;
        font-weight: 700;
        color: #18181B;
        letter-spacing: -0.01em;
      }
      .uf-count-pill {
        height: 20px;
        padding: 0 7px;
        border-radius: 999px;
        background: #F1F5F9;
        border: 1px solid #E2E8F0;
        color: #475569;
        font-size: 11px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
        display: inline-flex;
        align-items: center;
      }
      .uf-top-actions {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 5px;
        padding: 8px 13px;
        border-bottom: 1px solid #F1F5F9;
        background: #FAFBFC;
      }
      .uf-subbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 6px 13px;
        border-bottom: 1px solid #F1F5F9;
        font-size: 11.5px;
        color: #64748B;
        background: #FFFFFF;
      }
      .uf-mat-list {
        flex: 1 1 auto;
        min-height: 220px;
        display: flex;
        flex-direction: column;
        gap: 7px;
        padding: 10px 12px;
        overflow-y: auto;
        background: #FFFFFF;
        transition: background-color 0.14s ease, outline-color 0.14s ease;
      }
      .uf-mat-list.is-dragover {
        background: #EFF6FF;
        outline: 2px dashed #2563EB;
        outline-offset: -6px;
      }
      .uf-empty-drop {
        flex: 1;
        min-height: 270px;
        border: 1px dashed #CBD5E1;
        border-radius: 8px;
        background: #F8FAFC;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 7px;
        padding: 24px 16px;
        text-align: center;
        color: #64748B;
      }
      .uf-empty-title {
        font-size: 13px;
        font-weight: 700;
        color: #1E293B;
      }
      .uf-empty-sub {
        font-size: 11.5px;
        color: #64748B;
      }
      .uf-mat-card {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 7px 9px;
        padding: 7px 9px;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: #FFFFFF;
        transition: border-color 0.12s ease, background-color 0.12s ease;
      }
      .uf-mat-card:hover {
        border-color: #CBD5E1;
        background: #FAFBFC;
      }
      .uf-mat-card.is-selected {
        border-color: #93C5FD;
        background: #F8FAFF;
      }
      .uf-thumb {
        width: 42px;
        height: 72px;
        border-radius: 5px;
        background: #0F172A;
        border: 1px solid #E2E8F0;
        overflow: hidden;
        position: relative;
        flex-shrink: 0;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: center;
        color: #E2E8F0;
        font-size: 11px;
      }
      .uf-thumb img {
        width: 100%;
        height: 100%;
        object-fit: cover;
      }
      .uf-thumb-play {
        position: absolute;
        inset: 0;
        display: flex;
        align-items: center;
        justify-content: center;
        background: rgba(15, 23, 42, 0.28);
        color: #FFFFFF;
        font-size: 11px;
        font-weight: 700;
        opacity: 0.88;
      }
      .uf-thumb:hover .uf-thumb-play {
        background: rgba(37, 99, 235, 0.52);
        opacity: 1;
      }
      .uf-mat-info {
        flex: 1 1 150px;
        min-width: 140px;
        display: flex;
        flex-direction: column;
        gap: 5px;
      }
      .uf-mat-name {
        font-size: 12px;
        font-weight: 600;
        color: #18181B;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .uf-mat-badges {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 4px;
      }
      .uf-chip {
        height: 19px;
        padding: 0 6px;
        border-radius: 4px;
        border: 1px solid #E2E8F0;
        background: #F8FAFC;
        color: #475569;
        font-size: 10.5px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        display: inline-flex;
        align-items: center;
      }
      .uf-chip-audio {
        border-color: #BBF7D0;
        background: #F0FDF4;
        color: #15803D;
      }
      .uf-mat-acts {
        display: flex;
        align-items: center;
        gap: 4px;
        flex-shrink: 0;
      }
      .uf-left-footer {
        padding: 9px 13px;
        border-top: 1px solid #E2E8F0;
        background: #F8FAFC;
        font-size: 12px;
        color: #334155;
        font-variant-numeric: tabular-nums;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      .uf-left-footer strong {
        color: #1D4ED8;
        font-weight: 700;
      }

      /* Right Column Sections */
      .uf-right-body {
        flex: 1 1 auto;
        min-height: 0;
        overflow-y: auto;
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 11px 14px 12px;
      }
      .uf-sticky-dock {
        flex-shrink: 0;
        border-top: 1px solid #CBD5E1;
        background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
        padding: 9px 14px 11px;
        display: flex;
        flex-direction: column;
        gap: 7px;
        box-shadow: 0 -4px 14px rgba(15, 23, 42, 0.05);
        z-index: 4;
      }
      .uf-imp-banner {
        border: 1.5px solid #60A5FA;
        border-radius: 9px;
        background: linear-gradient(135deg, #EFF6FF 0%, #F8FAFC 100%);
        padding: 12px;
        display: flex;
        flex-direction: column;
        gap: 8px;
        box-shadow: 0 2px 8px rgba(37, 99, 235, 0.08);
      }
      .uf-imp-steps {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 5px;
      }
      .uf-imp-step {
        height: 23px;
        padding: 0 6px;
        border-radius: 5px;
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
      .uf-imp-step.is-active {
        border-color: #2563EB;
        background: #2563EB;
        color: #FFFFFF;
      }
      .uf-imp-step.is-done {
        border-color: #6EE7B7;
        background: #ECFDF5;
        color: #047857;
      }
      .uf-opt-group {
        display: flex;
        flex-direction: column;
        gap: 6px;
        padding: 8px 10px;
        border-radius: 8px;
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
      }
      .uf-opt-sub {
        display: flex;
        align-items: center;
        gap: 7px;
        flex-wrap: wrap;
        padding: 6px 8px;
        border-radius: 6px;
        background: #FFFFFF;
        border: 1px dashed #BFDBFE;
        font-size: 11.5px;
      }
      .uf-sec {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .uf-sec-hd {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
      }
      .uf-sec-label {
        font-size: 12px;
        font-weight: 700;
        color: #18181B;
      }
      .uf-mode-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 7px;
      }
      .uf-mode-card {
        padding: 8px 10px;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: #FFFFFF;
        cursor: pointer;
        text-align: left;
        display: flex;
        flex-direction: column;
        gap: 3px;
        transition: border-color 0.12s ease, background-color 0.12s ease;
      }
      .uf-mode-card.is-wide {
        grid-column: 1 / -1;
      }
      .uf-mode-card:hover {
        border-color: #94A3B8;
        background: #FAFBFC;
      }
      .uf-mode-card.is-active {
        border-color: #2563EB;
        background: #EFF6FF;
      }
      .uf-mode-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
      }
      .uf-mode-name {
        font-size: 12.5px;
        font-weight: 700;
        color: #18181B;
      }
      .uf-mode-card.is-active .uf-mode-name {
        color: #1E3A8A;
      }
      .uf-mode-badge {
        height: 18px;
        padding: 0 6px;
        border-radius: 4px;
        background: #F1F5F9;
        color: #475569;
        font-size: 10px;
        font-weight: 700;
        display: inline-flex;
        align-items: center;
      }
      .uf-mode-card.is-active .uf-mode-badge {
        background: #2563EB;
        color: #FFFFFF;
      }
      .uf-mode-card.is-recommended {
        border-color: #93C5FD;
      }
      .uf-mode-badge.is-rec {
        background: #FEF3C7;
        color: #B45309;
        border: 1px solid #FCD34D;
      }
      .uf-mode-card.is-active .uf-mode-badge.is-rec {
        background: #F59E0B;
        color: #FFFFFF;
        border-color: #F59E0B;
      }
      .uf-rec-banner {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
        font-size: 11.5px;
        color: #1E3A8A;
        background: linear-gradient(90deg, #EFF6FF 0%, #F8FAFC 100%);
        border: 1px solid #BFDBFE;
        border-radius: 7px;
        padding: 6px 10px;
      }
      .uf-adv-toggle {
        width: 100%;
        height: 34px;
        padding: 0 11px;
        border-radius: 7px;
        border: 1px dashed #CBD5E1;
        background: #F8FAFC;
        color: #334155;
        font-size: 11.5px;
        font-weight: 600;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        white-space: nowrap;
        overflow: hidden;
      }
      .uf-adv-toggle > span:first-child {
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .uf-adv-toggle > span:last-child {
        flex-shrink: 0;
      }
      .uf-adv-toggle:hover {
        border-color: #93C5FD;
        background: #EFF6FF;
        color: #1D4ED8;
      }
      .uf-mode-desc {
        font-size: 11px;
        color: #64748B;
        line-height: 1.35;
      }
      .uf-sub-config {
        padding: 8px 10px;
        border-radius: 7px;
        border: 1px solid #DBEAFE;
        background: #F8FAFF;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .uf-pills-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }
      .uf-pill {
        height: 27px;
        padding: 0 10px;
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
        transition: border-color 0.12s ease, background-color 0.12s ease, color 0.12s ease;
      }
      .uf-pill:hover {
        border-color: #94A3B8;
        background: #F8FAFC;
      }
      .uf-pill.is-active {
        border-color: #2563EB;
        background: #EFF6FF;
        color: #1D4ED8;
        font-weight: 700;
      }
      .uf-matrix-card {
        padding: 9px 11px;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: #FAFBFC;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .uf-matrix-grid {
        display: grid;
        grid-template-columns: 1fr;
        gap: 6px;
      }
      .uf-seed-bar {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }
      .uf-seed-badge {
        height: 23px;
        padding: 0 8px;
        border-radius: 5px;
        border: 1px solid #E2E8F0;
        background: #FFFFFF;
        color: #334155;
        font-family: var(--font-mono, monospace);
        font-size: 11px;
        font-weight: 600;
        display: inline-flex;
        align-items: center;
      }
      .uf-dir-row {
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .uf-dir-row .ctrl-input {
        flex: 1;
        min-width: 0;
        background: #F8FAFC;
        font-family: var(--font-mono, monospace);
        font-size: 11.5px;
      }
      .uf-giant-btn {
        width: 100%;
        height: 40px;
        border-radius: 8px;
        border: 1px solid #1D4ED8;
        background: #2563EB;
        color: #FFFFFF;
        font-size: 13.5px;
        font-weight: 700;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 8px;
        box-shadow: 0 1px 2px rgba(37, 99, 235, 0.2);
        transition: background-color 0.12s ease;
      }
      .uf-giant-btn:hover:not(:disabled) {
        background: #1D4ED8;
      }
      .uf-giant-btn:disabled {
        opacity: 0.58;
        cursor: not-allowed;
      }
      @keyframes ufCompletionPop {
        0% {
          opacity: 0;
          transform: translateY(12px) scale(0.982);
        }
        100% {
          opacity: 1;
          transform: translateY(0) scale(1);
        }
      }
      @keyframes ufCompletionGlow {
        0% {
          box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.48), 0 14px 32px rgba(5, 150, 105, 0.28);
        }
        65% {
          box-shadow: 0 0 0 7px rgba(16, 185, 129, 0), 0 14px 32px rgba(5, 150, 105, 0.24);
        }
        100% {
          box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.16), 0 12px 26px rgba(5, 150, 105, 0.2);
        }
      }
      .uf-console-drawer {
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: #F8FAFC;
        overflow: hidden;
      }
      .uf-completion-showcase {
        border: 2px solid #10B981;
        border-radius: 11px;
        background: linear-gradient(180deg, #ECFDF5 0%, #F0FDF4 45%, #FFFFFF 100%);
        box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.16), 0 12px 26px rgba(5, 150, 105, 0.2);
        overflow: hidden;
        margin-bottom: 6px;
        animation: ufCompletionPop 0.32s cubic-bezier(0.2, 0.9, 0.25, 1.06) both;
      }
      .uf-completion-showcase.is-fresh-pop {
        animation: ufCompletionPop 0.32s cubic-bezier(0.2, 0.9, 0.25, 1.06) both, ufCompletionGlow 1.5s ease-out 0.12s 2;
      }
      .uf-completion-hd {
        padding: 9px 12px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
        background: linear-gradient(90deg, #D1FAE5 0%, #ECFDF5 65%, #F0FDF4 100%);
        border-bottom: 1.5px solid #6EE7B7;
      }
      .uf-completion-badge {
        height: 22px;
        padding: 0 8px;
        border-radius: 999px;
        background: #059669;
        color: #FFFFFF;
        font-size: 11px;
        font-weight: 800;
        display: inline-flex;
        align-items: center;
        gap: 4px;
        box-shadow: 0 2px 5px rgba(5, 150, 105, 0.25);
      }
      .uf-completion-dir-chip {
        height: 22px;
        padding: 0 8px;
        border-radius: 6px;
        border: 1px solid #6EE7B7;
        background: rgba(255, 255, 255, 0.85);
        color: #065F46;
        font-size: 11px;
        font-weight: 600;
        cursor: pointer;
        max-width: 220px;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        display: inline-flex;
        align-items: center;
        gap: 4px;
      }
      .uf-completion-dir-chip:hover {
        background: #FFFFFF;
        border-color: #059669;
      }
      .uf-btn-open-folder {
        height: 28px;
        padding: 0 11px;
        border-radius: 7px;
        border: 1px solid #047857;
        background: linear-gradient(180deg, #10B981 0%, #059669 100%);
        color: #FFFFFF;
        font-size: 12px;
        font-weight: 800;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        gap: 5px;
        box-shadow: 0 2px 7px rgba(5, 150, 105, 0.28);
        transition: transform 0.08s ease, filter 0.12s ease;
      }
      .uf-btn-open-folder:hover {
        filter: brightness(1.05);
      }
      .uf-btn-open-folder:active {
        transform: scale(0.97);
      }
      .uf-btn-view-out {
        height: 28px;
        padding: 0 10px;
        border-radius: 7px;
        border: 1.5px solid #10B981;
        background: #FFFFFF;
        color: #047857;
        font-size: 11.5px;
        font-weight: 800;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        gap: 4px;
      }
      .uf-btn-view-out:hover {
        background: #ECFDF5;
      }
      .uf-console-bar {
        padding: 7px 10px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        font-size: 11.5px;
        color: #334155;
        border-bottom: 1px solid #E2E8F0;
        background: #FFFFFF;
      }
      .uf-console-status {
        display: flex;
        align-items: center;
        gap: 6px;
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .uf-out-list {
        max-height: 214px;
        overflow-y: auto;
        display: flex;
        flex-direction: column;
        gap: 6px;
        padding: 9px 11px;
      }
      .uf-out-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px 8px;
        padding: 7px 10px;
        border-radius: 8px;
        border: 1px solid #A7F3D0;
        background: #FFFFFF;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
      }
      .uf-out-row:hover {
        border-color: #10B981;
        background: #F8FFFC;
      }
      .uf-out-left {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        min-width: 0;
      }
      .uf-out-name {
        font-size: 11.5px;
        font-weight: 700;
        color: #18181B;
        max-width: 195px;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .uf-tag-ok {
        height: 19px;
        padding: 0 6px;
        border-radius: 4px;
        background: #ECFDF5;
        border: 1px solid #A7F3D0;
        color: #059669;
        font-size: 10.5px;
        font-weight: 700;
        display: inline-flex;
        align-items: center;
      }
      .uf-tag-diff {
        height: 19px;
        padding: 0 6px;
        border-radius: 4px;
        background: #EEF2FF;
        border: 1px solid #C7D2FE;
        color: #4338CA;
        font-size: 10.5px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
        display: inline-flex;
        align-items: center;
      }

      /* 9:16 Preview Modal */
      .uf-preview-stage {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 8px;
      }
      .uf-preview-player-box {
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
      .uf-preview-player-box video {
        width: 100%;
        height: 100%;
        object-fit: contain;
        background: #000000;
      }
      .uf-preview-loading {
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
      .uf-preview-meta {
        width: 100%;
        text-align: center;
        font-size: 11px;
        color: #64748B;
      }
      .uf-meta-name {
        display: inline-block;
        max-width: 100%;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        font-family: var(--font-mono, monospace);
      }
    `;
    document.head.appendChild(style);
  }

  /* ==================== Backend Actions ==================== */
  async function refreshState() {
    const res = await rpcTry(
      ["uncut_get_state", "uncut_state", "uncut_list_materials"],
      {},
      { silent: true, allowFallback: true }
    );
    if (res.ok && res.data && typeof res.data === "object") {
      const d = res.data;
      if (Array.isArray(d.materials || d.items)) {
        mergeMaterials(d.materials || d.items, ufState.materials.length === 0, true);
      }
      if (Array.isArray(d.outputs || d.recent_outputs) && !ufState.outputs.length) {
        ufState.outputs = (d.outputs || d.recent_outputs).map((o, i) => normalizeOutput(o, i));
      }
      if (d.default_output_dir && !ufState.outputDir) {
        ufState.outputDir = String(d.default_output_dir);
      } else if (d.output_dir && !ufState.outputDir) {
        ufState.outputDir = String(d.output_dir);
      }
      if (d.batch_code) ufState.batchCode = String(d.batch_code);
      if (d.fingerprint_seed) ufState.fingerprintSeed = String(d.fingerprint_seed);
      if (Array.isArray(d.logs)) ufState.logs = d.logs;
      if (Array.isArray(d.link_queue)) ufState.linkQueue = d.link_queue;
      if (d.log_file_path) ufState.logFilePath = String(d.log_file_path);
      if (d.cache_stats && typeof d.cache_stats === "object") {
        ufState.cacheMb = Number(d.cache_stats.total_mb || 0);
        ufState.cacheFiles = Number(d.cache_stats.file_count || 0);
      }
    }
    render();
    return ufState;
  }

  async function addMaterialsByPaths(paths, folderPath = "", decodeKey = "") {
    const cleanPaths = (Array.isArray(paths) ? paths : []).map((p) => String(p || "").trim()).filter(Boolean);
    if (!cleanPaths.length && !folderPath) return;

    ufState.loadingMaterials = true;
    beginImportTransition({
      count: cleanPaths.length || 1,
      sourceLabel: folderPath ? "本地文件夹" : "本地视频",
      items: cleanPaths.slice(0, 5).map((p) => ({ title: baseName(p) })),
    });
    try {
      const res = await rpcTry(
        ["uncut_add_materials"],
        {
          paths: cleanPaths,
          video_paths: cleanPaths,
          files: cleanPaths,
          folder_path: folderPath || "",
          folder: folderPath || "",
          decode_key: decodeKey || "",
        },
        { allowFallback: true, silent: false }
      );
      ufState.loadingMaterials = false;
      let addedCnt = 0;
      if (res.ok && res.data) {
        const list = res.data.added_items || res.data.materials || res.data.items;
        if (Array.isArray(res.data.materials || res.data.items) && !res.data.added_items) {
          mergeMaterials(res.data.materials || res.data.items, true, true);
        } else if (Array.isArray(list)) {
          mergeMaterials(list, true, false);
        } else if (cleanPaths.length) {
          mergeMaterials(cleanPaths, true, false);
        }
        const failedArr = Array.isArray(res.data.failed) ? res.data.failed : [];
        addedCnt = Number(res.data.added_count ?? (Array.isArray(res.data.added) ? res.data.added.length : 0));
        refreshLogsAndCacheSilently();
        if (failedArr.length && addedCnt === 0) {
          showToast(String(failedArr[0].error || "导入失败"), true);
        } else if (failedArr.length) {
          showToast(`已批量导入 ${addedCnt} 条（跳过 ${failedArr.length} 条异常：${failedArr[0].error || ""}）`);
        } else {
          showToast(`已批量导入原片（新增 ${addedCnt} 条，当前共 ${ufState.materials.length} 条）`);
        }
      } else if (res.unimplemented && cleanPaths.length) {
        addedCnt = mergeMaterials(cleanPaths, true, false);
        showToast(`已载入 ${addedCnt} 条本地视频`);
      }
      finishImportTransition({ addedCount: addedCnt || ufState.materials.length });
    } catch (_err) {
      ufState.loadingMaterials = false;
      finishImportTransition({ errorText: "导入中断" });
    }
  }

  async function refreshLogsAndCacheSilently() {
    try {
      const [lRes, cRes] = await Promise.all([
        rpcTry(["uncut_get_logs"], { limit: 120 }, { silent: true, allowFallback: true }),
        rpcTry(["uncut_cache_stats", "cache_stats"], {}, { silent: true, allowFallback: true }),
      ]);
      if (lRes.ok && lRes.data && Array.isArray(lRes.data.logs)) {
        ufState.logs = lRes.data.logs;
        if (lRes.data.log_file_path) ufState.logFilePath = String(lRes.data.log_file_path);
      }
      if (cRes.ok && cRes.data) {
        ufState.cacheMb = Number(cRes.data.total_mb || 0);
        ufState.cacheFiles = Number(cRes.data.file_count || 0);
      }
      render();
    } catch (_e) {
      /* ignore */
    }
  }

  async function handleClearLogs() {
    const res = await rpcTry(["uncut_clear_logs"], {}, { silent: false, allowFallback: true });
    ufState.logs = [];
    if (res.ok && res.data) {
      showToast(`已清空运行遥测日志（释放 ${Number(res.data.released_kb || 0).toFixed(1)} KB）`);
    } else {
      showToast("已清空运行日志");
    }
    render();
  }

  async function handleCleanCache() {
    const res = await rpcTry(["uncut_clear_cache", "clean_temp_cache"], {}, { silent: false, allowFallback: true });
    if (res.ok && res.data) {
      const mb = Number(res.data.released_mb || 0).toFixed(2);
      const files = Number(res.data.cleaned_files || 0);
      if (res.data.cache_stats) {
        ufState.cacheMb = Number(res.data.cache_stats.total_mb || 0);
        ufState.cacheFiles = Number(res.data.cache_stats.file_count || 0);
      } else {
        ufState.cacheMb = 0;
        ufState.cacheFiles = 0;
      }
      await refreshLogsAndCacheSilently();
      showToast(`缓存清理完成：已释放 ${mb} MB（清除 ${files} 个临时缓存文件，成品与商品库零影响）`);
    }
  }

  async function removeSelectedMaterials() {
    const ids = Array.from(ufState.selectedIds);
    if (!ids.length) {
      showToast("请先勾选需要移除的素材", true);
      return;
    }
    ufState.materials = ufState.materials.filter((m) => !ufState.selectedIds.has(m.id));
    ufState.selectedIds.clear();
    render();
    await rpcTry(
      ["uncut_remove_materials", "uncut_delete_materials"],
      { material_ids: ids, item_ids: ids },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast(`已批量移除 ${ids.length} 条原片`);
  }

  async function handlePickVideos() {
    const G = getG();
    if (!G || typeof G.pickFiles !== "function") return;
    const paths = await G.pickFiles({
      title: "选择待去重裂变的本地视频素材",
      kind: "video",
      multiple: true,
    });
    if (paths && paths.length) {
      await addMaterialsByPaths(paths, "");
    }
  }

  async function handlePickFolder() {
    const G = getG();
    if (!G || typeof G.pickFolder !== "function") return;
    const dir = await G.pickFolder("选择包含原片视频的文件夹");
    if (dir) {
      await addMaterialsByPaths([], dir);
    }
  }

  async function pickAndReadLinksTxt() {
    const G = getG();
    if (!G || typeof G.pickFiles !== "function") return null;
    const files = await G.pickFiles({
      title: "选择批量链接或抖音 19 位作品编号 TXT 文件（最多 500 条）",
      kind: "text",
      multiple: false,
    });
    if (!files || !files[0]) return null;
    const res = await rpcTry(["uncut_read_links_txt"], { path: files[0] }, { silent: false });
    if (res.ok && res.data && res.data.ok) {
      return res.data;
    }
    return null;
  }

  function countRecognizedLinkLines(raw) {
    return String(raw || "")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter((s) => s && !s.startsWith("#") && (/https?:\/\//i.test(s) || /(?:\d{1,4}[\s,;\t.|]+)?\d{18,21}$/.test(s)))
      .slice(0, 500).length;
  }

  function openLinkDownloadModal(prefillText = "") {
    const failedQueueItems = (ufState.linkQueue || []).filter((q) => q && q.status === "failed");
    const doneQueueItems = (ufState.linkQueue || []).filter((q) => q && q.status === "completed");
    openAppModal({
      title: "原画母流溯源直采 · TXT 500条批量队列 & 视频号解密导入",
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px; padding:8px 10px; border-radius:7px; background:#EFF6FF; border:1px solid #BFDBFE; font-size:11.5px; color:#1E3A8A;">
            <span>支持 <strong>抖音(自动优选1080P最高码率原画母流) / 快手 / 视频号</strong> 分享链接或 <strong>19位抖音纯数字作品ID</strong>（单批最高 500 条）</span>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-xs btn-primary" id="btnUfModalImportTxt">导入 TXT 文件</button>
              <button type="button" class="btn btn-xs" id="btnUfModalClearTxt">清空输入</button>
              <button type="button" class="btn btn-xs" id="btnUfScanWxPcCache">扫描本机微信PC缓存</button>
              <button type="button" class="btn btn-xs btn-soft-blue" id="btnUfOpenWxBuiltinSniff">内置视频号免Key嗅探</button>
            </div>
          </div>
          <textarea
            id="txtUfPasteLinks"
            class="ctrl-textarea"
            rows="7"
            placeholder="每行粘贴 1 条作品链接、分享口令或 19 位抖音作品编号（或点上方「导入 TXT 文件」批量载入 500 条）：&#10;https://www.douyin.com/video/7685685261207915791&#10;7642262098571021619&#10;https://v.kuaishou.com/YYYYYY 复制此消息打开【快手】&#10;https://finder.video.qq.com/251/20302/stodownload?... | 14628910394857123456"
          >${esc(prefillText)}</textarea>
          <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; font-size:11.5px; color:#334155;">
            <span id="ufModalRecognizedCount" style="font-weight:700; color:#1D4ED8;">已识别 ${countRecognizedLinkLines(prefillText)} / 500 条有效链接或作品编号</span>
            <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
              <label style="display:inline-flex; align-items:center; gap:5px; font-weight:600;">
                <span>失败自动重试：</span>
                <select id="selUfLinkAutoRetries" class="ctrl-select" style="height:25px; font-size:11.5px;">
                  <option value="0" ${ufState.autoRetries === 0 ? "selected" : ""}>不重试</option>
                  <option value="1" ${ufState.autoRetries === 1 ? "selected" : ""}>1 次</option>
                  <option value="2" ${ufState.autoRetries === 2 ? "selected" : ""}>2 次 (推荐)</option>
                  <option value="3" ${ufState.autoRetries === 3 ? "selected" : ""}>3 次</option>
                </select>
              </label>
              <label class="chk-label" style="font-weight:700; color:#0F172A;" title="勾选后下载下来的最高码率原画母流不做二次压缩重编码，直接推送巨量千川视频库（非标尺寸自动1.01×修复）">
                <input type="checkbox" id="chkUfLinkAutoPushQc" />
                <span>下载后原画直传千川库 (0重编码保首发画质)</span>
              </label>
            </div>
          </div>
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            <span style="font-size:12px; font-weight:600; color:#334155; white-space:nowrap;">视频号 ISAAC-64 解密 Key（选填）：</span>
            <input
              type="text"
              id="inpUfDecodeKey"
              class="ctrl-input"
              style="flex:1; min-width:200px; font-family:var(--font-mono,monospace);"
              placeholder="加密微信视频号直链或本地加密 MP4 可填 decode_key，抖音/快手留空即可"
            />
            <button type="button" class="btn btn-xs" id="btnUfPickEncryptedWxMp4">导入本地加密视频号MP4</button>
          </div>
          ${
            (ufState.linkQueue && ufState.linkQueue.length)
              ? `<div style="padding:8px 10px; border-radius:8px; background:#F8FAFC; border:1px solid #E2E8F0; display:flex; flex-direction:column; gap:6px; font-size:11.5px;">
                   <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
                     <span><strong>最近溯源下载队列：</strong>共 ${(ufState.linkQueue || []).length} 条 · <span style="color:#059669; font-weight:700;">已完成 ${doneQueueItems.length}</span> · <span style="color:${failedQueueItems.length ? "#DC2626" : "#64748B"}; font-weight:700;">失败 ${failedQueueItems.length}</span></span>
                     <div style="display:flex; gap:6px;">
                       ${failedQueueItems.length ? `<button type="button" class="btn btn-xs btn-soft-blue" id="btnUfFillFailedLinks">载入失败项一键重试 (${failedQueueItems.length})</button>` : ""}
                       <button type="button" class="btn btn-xs" id="btnUfClearLinkQueue">清空队列记录</button>
                     </div>
                   </div>
                 </div>`
              : ""
          }
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnUfConfirmDownloadLinks">开始原画母流批量下载入库</button>
      `,
      onMount(bodyEl, footEl) {
        const btn = footEl.querySelector("#btnUfConfirmDownloadLinks");
        const txtEl = bodyEl.querySelector("#txtUfPasteLinks");
        const cntEl = bodyEl.querySelector("#ufModalRecognizedCount");
        const btnImpTxt = bodyEl.querySelector("#btnUfModalImportTxt");
        const btnClrTxt = bodyEl.querySelector("#btnUfModalClearTxt");
        const btnFillFailed = bodyEl.querySelector("#btnUfFillFailedLinks");
        const btnClrQueue = bodyEl.querySelector("#btnUfClearLinkQueue");
        const btnScanWx = bodyEl.querySelector("#btnUfScanWxPcCache");
        const btnWxBrowser = bodyEl.querySelector("#btnUfOpenWxBuiltinSniff");
        const btnPickWxMp4 = bodyEl.querySelector("#btnUfPickEncryptedWxMp4");

        const syncRecCount = () => {
          if (cntEl && txtEl) {
            cntEl.textContent = `已识别 ${countRecognizedLinkLines(txtEl.value)} / 500 条有效链接或作品编号`;
          }
        };
        if (txtEl) txtEl.addEventListener("input", syncRecCount);
        if (btnClrTxt && txtEl) {
          btnClrTxt.addEventListener("click", () => {
            txtEl.value = "";
            syncRecCount();
          });
        }
        if (btnImpTxt && txtEl) {
          btnImpTxt.addEventListener("click", async () => {
            const txtData = await pickAndReadLinksTxt();
            if (txtData && txtData.raw_text) {
              const cur = txtEl.value.trim();
              txtEl.value = cur ? `${cur}\n${txtData.raw_text}` : txtData.raw_text;
              syncRecCount();
              showToast(`已从 ${txtData.filename} 导入 ${txtData.recognized_count} 条链接/作品编号`);
            }
          });
        }
        if (btnFillFailed && txtEl) {
          btnFillFailed.addEventListener("click", () => {
            txtEl.value = failedQueueItems
              .map((q) => (q.decode_key ? `${q.url} | ${q.decode_key}` : q.url))
              .join("\n");
            syncRecCount();
            showToast(`已载入 ${failedQueueItems.length} 条失败记录，点击右下角即可重新下载`);
          });
        }
        if (btnClrQueue) {
          btnClrQueue.addEventListener("click", async () => {
            await rpcTry(["uncut_clear_link_queue"], { status: "all" }, { silent: true });
            ufState.linkQueue = [];
            closeAppModal();
            openLinkDownloadModal(txtEl ? txtEl.value : "");
          });
        }

        if (btnScanWx) {
          btnScanWx.addEventListener("click", async () => {
            closeAppModal();
            const res = await rpcTry(["uncut_scan_wechat_cache"], { max_files: 30, auto_import: true }, { silent: false });
            if (res.ok && res.data) {
              if (Array.isArray(res.data.materials)) mergeMaterials(res.data.materials, true, true);
              await refreshLogsAndCacheSilently();
              const addN = Number(res.data.added_count || 0);
              const encN = Number(res.data.encrypted_count || 0);
              if (addN > 0) {
                showToast(`已从本机微信PC缓存批量导入 ${addN} 条可直接播放的 MP4 视频`);
              } else if (encN > 0) {
                showToast(`扫描到 ${encN} 条加密视频号缓存文件，请使用内置视频号常驻页一键嗅探自动解密`, true);
              } else {
                showToast("未在本机默认微信目录扫描到近期缓存视频，可直接拖入本地 MP4 或用内置常驻页嗅探", true);
              }
              render();
            }
          });
        }

        if (btnWxBrowser) {
          btnWxBrowser.addEventListener("click", async () => {
            closeAppModal();
            const G = getG();
            if (G && typeof G.rpc === "function") {
              await G.rpc("radar_browser_open", { platform_id: "wechat_channels" }, { silent: false }).catch(() => {});
              showToast("已打开内置视频号常驻浏览器：播放任意视频后点右上「一键抓取」即可免Key自动解密！");
            }
          });
        }

        if (btnPickWxMp4) {
          btnPickWxMp4.addEventListener("click", async () => {
            const G = getG();
            if (!G || typeof G.pickFiles !== "function") return;
            const decodeKey = (bodyEl.querySelector("#inpUfDecodeKey").value || "").trim();
            const paths = await G.pickFiles({ title: "批量选择本地微信视频号 MP4 文件", kind: "video", multiple: true });
            if (paths && paths.length) {
              closeAppModal();
              await addMaterialsByPaths(paths, "", decodeKey);
            }
          });
        }

        btn.addEventListener("click", async () => {
          const rawText = (bodyEl.querySelector("#txtUfPasteLinks").value || "").trim();
          const decodeKey = (bodyEl.querySelector("#inpUfDecodeKey").value || "").trim();
          const retriesSel = bodyEl.querySelector("#selUfLinkAutoRetries");
          const autoPushAfterDl = Boolean(bodyEl.querySelector("#chkUfLinkAutoPushQc")?.checked);
          if (retriesSel) {
            ufState.autoRetries = Math.max(0, Math.min(3, Number(retriesSel.value) || 2));
            saveLocalPrefs();
          }
          if (!rawText) {
            showToast("请粘贴至少 1 条作品链接、口令或 19 位抖音作品编号", true);
            return;
          }
          const links = rawText
            .split(/\r?\n/)
            .map((s) => s.trim())
            .filter(Boolean)
            .slice(0, 500);
          closeAppModal();
          ufState.consolePercent = 12;
          ufState.consoleText = `[原画母流溯源管线] 正在解析 ${links.length} 条链接/ID（最高码率优选 · 自动重试 ${ufState.autoRetries} 次）...`;
          beginImportTransition({
            count: links.length,
            sourceLabel: "原画母流批量直采",
            items: links.slice(0, 4).map((u, idx) => ({ title: `作品 #${idx + 1}: ${u.slice(0, 38)}...` })),
          });
          const G = getG();
          if (G && typeof G.updateJobFooter === "function") {
            G.updateJobFooter({ status: "running", percent: 15, title: "原画母流批量直采", phase: ufState.consoleText });
          }
          try {
            const res = await rpcTry(
              ["uncut_parse_and_download_links"],
              {
                raw_text: rawText,
                text: rawText,
                links,
                urls: links,
                decode_key: decodeKey,
                auto_retries: ufState.autoRetries,
              },
              { silent: false }
            );
            if (res.ok && res.data) {
              const dlArr = Array.isArray(res.data.downloaded) ? res.data.downloaded : [];
              const dlCnt = Number(res.data.downloaded_count ?? dlArr.length);
              const failArr = Array.isArray(res.data.failed) ? res.data.failed : [];
              if (Array.isArray(res.data.queue)) ufState.linkQueue = res.data.queue;
              if (Array.isArray(res.data.materials)) {
                mergeMaterials(res.data.materials, true, true);
              }
              await refreshLogsAndCacheSilently();
              if (dlCnt > 0 && failArr.length === 0) {
                ufState.consolePercent = 100;
                ufState.consoleText = `原画母流批量直采完成：成功入库 ${dlCnt} 条原片（当前素材池共 ${ufState.materials.length} 条）`;
                showToast(`成功原画溯源下载 ${dlCnt} 条无水印视频`);
              } else if (dlCnt > 0 && failArr.length > 0) {
                ufState.consolePercent = 100;
                ufState.consoleText = `部分完成：成功 ${dlCnt} 条，失败 ${failArr.length} 条（可打开链接窗口一键重试失败项）`;
                showToast(`成功 ${dlCnt} 条，失败 ${failArr.length} 条：${failArr[0].error || ""}`, true);
              } else {
                ufState.consolePercent = 0;
                const reason = (failArr[0] && failArr[0].error) || res.data.error || "未能提取到有效无水印视频流";
                ufState.consoleText = `链接解析失败：${reason}`;
                showToast(reason, true);
              }
              if (G && typeof G.updateJobFooter === "function") {
                G.updateJobFooter({ status: dlCnt > 0 ? "completed" : "failed", percent: dlCnt > 0 ? 100 : 0, title: "原画母流批量直采", phase: ufState.consoleText });
              }
              if (autoPushAfterDl && dlArr.length && window.GuaShenjiTools && window.GuaShenjiTools.pushVideosToQianchuan) {
                const dlPaths = dlArr.map((x) => x && x.path).filter(Boolean);
                if (dlPaths.length) {
                  await window.GuaShenjiTools.pushVideosToQianchuan(dlPaths);
                }
              }
            }
          } catch (err) {
            ufState.consoleText = "链接解析失败：" + String((err && err.message) || "请检查链接或网络");
          }
          finishImportTransition({ addedCount: ufState.materials.length });
        });
      },
    });
  }

  async function openPickFromRadarModal() {
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    let radarItems = [];
    try {
      const res = await G.rpc("radar_list", { platform: "all" });
      radarItems = Array.isArray(res && res.items) ? res.items : [];
    } catch (_err) {
      return;
    }

    if (!radarItems.length) {
      showToast("选品榜暂无已抓取素材，请先前往「爆款选品榜」抓取或导入", true);
      return;
    }

    const rowsHtml = radarItems
      .map((it, idx) => {
        const localP = String(it.local_video_path || it.local_path || it.video_path || "").trim();
        const preCheck = Boolean(localP) || idx < 5;
        const title = cleanDisplayFileName(it.title, localP) || `榜单视频 #${idx + 1}`;
        const plat = String(it.platform_label || it.platform || "榜单");
        const statusTxt = localP ? "已下载本地" : "在线无水印拉取";
        return `
          <label style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:7px 10px; border:1px solid #E2E8F0; border-radius:7px; background:#FFFFFF; cursor:pointer;">
            <span style="display:flex; align-items:center; gap:8px; min-width:0;">
              <input type="checkbox" class="uf-radar-pick-chk" data-idx="${idx}" ${preCheck ? "checked" : ""} />
              <span class="uf-chip">${esc(plat)}</span>
              <span style="font-size:12px; font-weight:600; color:#18181B; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(title)}</span>
            </span>
            <span class="uf-chip ${localP ? "uf-chip-audio" : ""}" style="flex-shrink:0;">${esc(statusTxt)}</span>
          </label>
        `;
      })
      .join("");

    openAppModal({
      title: `从爆款选品榜选入原片 (${radarItems.length} 条可用)`,
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:8px;">
          <div style="display:flex; align-items:center; justify-content:space-between; font-size:12px; color:#64748B;">
            <span>勾选需要送入一刀不剪裂变库的素材（未落盘条目将自动下载无水印原片）：</span>
            <button type="button" class="btn btn-xs" id="btnUfRadarSelectAll">全选 / 反选</button>
          </div>
          <div id="ufRadarPickList" style="max-height:360px; overflow-y:auto; display:flex; flex-direction:column; gap:6px;">
            ${rowsHtml}
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnUfConfirmRadarPick">选入待裂变素材库</button>
      `,
      onMount(bodyEl, footEl) {
        bodyEl.querySelector("#btnUfRadarSelectAll").addEventListener("click", () => {
          const chks = Array.from(bodyEl.querySelectorAll(".uf-radar-pick-chk"));
          const allOn = chks.every((c) => c.checked);
          chks.forEach((c) => {
            c.checked = !allOn;
          });
        });

        footEl.querySelector("#btnUfConfirmRadarPick").addEventListener("click", async () => {
          const chosen = Array.from(bodyEl.querySelectorAll(".uf-radar-pick-chk"))
            .filter((c) => c.checked)
            .map((c) => radarItems[Number(c.dataset.idx)])
            .filter(Boolean);
          if (!chosen.length) {
            showToast("请至少勾选 1 条选品榜素材", true);
            return;
          }
          closeAppModal();
          await importFromRadar(chosen, { stayOnCurrentMode: true });
        });
      },
    });
  }

  async function importFromRadar(itemsInput, options = {}) {
    const G = getG();
    const arr = Array.isArray(itemsInput) ? itemsInput : itemsInput ? [itemsInput] : [];
    if (!arr.length) {
      showToast("未选择要导入的素材", true);
      return;
    }

    if (window.GuaShenjiTools && window.GuaShenjiTools.state) {
      window.GuaShenjiTools.state.uncutSubTab = "fission";
    }
    if (!options.stayOnCurrentMode && G && typeof G.switchMode === "function") {
      ensureProPanelVisible("uncutFissionMountHost");
      G.switchMode("uncut_fission");
    }
    beginImportTransition({
      count: arr.length,
      sourceLabel: "选品榜 / 同行爆款",
      items: arr.slice(0, 5).map((it, idx) => ({
        title: typeof it === "object" && it ? cleanDisplayFileName(it.title, it.local_video_path || it.path) : `爆款视频 #${idx + 1}`,
      })),
    });

    const needDownloadIds = [];
    const localPaths = [];
    const remoteLinks = [];
    let decodeKey = "";

    arr.forEach((it) => {
      if (typeof it === "string") {
        if (/^https?:/i.test(it)) remoteLinks.push(it);
        else localPaths.push(it);
        return;
      }
      if (!it || typeof it !== "object") return;
      const lp = String(it.local_video_path || it.local_path || it.video_path || it.path || "").trim();
      const url = String(it.video_url || it.download_url || it.share_url || it.url || "").trim();
      if (it.decode_key && !decodeKey) decodeKey = String(it.decode_key);
      if (lp) {
        localPaths.push(lp);
      } else if (it.id && !it.peer_id) {
        needDownloadIds.push(String(it.id));
        if (url) remoteLinks.push(url);
      } else if (url) {
        remoteLinks.push(url);
      }
    });

    const shouldReplace = Boolean(options.replaceExisting);
    const directImport = await rpcTry(
      ["uncut_import_from_radar"],
      { items: arr, item_ids: needDownloadIds, paths: localPaths, replace_existing: shouldReplace },
      { silent: true, allowFallback: true }
    );
    const directCount = directImport.ok && directImport.data
      ? Number(
          directImport.data.added_count ||
          (Array.isArray(directImport.data.target_material_ids) ? directImport.data.target_material_ids.length : 0) ||
          (Array.isArray(directImport.data.materials) ? directImport.data.materials.length : 0)
        )
      : 0;
    if (directImport.ok && directImport.data && directCount > 0) {
      if (Array.isArray(directImport.data.materials)) {
        applyImportedResult(directImport.data, { replaceSelection: shouldReplace });
      } else {
        const list = directImport.data.items || arr;
        mergeMaterials(list, true, shouldReplace);
      }
      finishImportTransition({ addedCount: Number(directImport.data.added_count || arr.length) });
      showToast(`已加入待裂变素材库（当前共 ${ufState.materials.length} 条）`);
      return;
    }

    if (needDownloadIds.length && G && typeof G.rpc === "function") {
      try {
        showToast(`正在拉取 ${needDownloadIds.length} 条选品榜原片...`);
        const dl = await G.rpc("radar_download_items", { item_ids: needDownloadIds }, { silent: true });
        if (dl && Array.isArray(dl.items)) {
          dl.items.forEach((dIt) => {
            const p = String(dIt.local_path || dIt.video_path || "").trim();
            if (p && needDownloadIds.includes(String(dIt.id))) localPaths.push(p);
          });
        } else if (dl && dl.paths && typeof dl.paths === "object") {
          Object.values(dl.paths).forEach((p) => {
            if (p) localPaths.push(String(p));
          });
        }
      } catch (_e) {
        /* fallback to link parser if needed */
      }
    }

    if (localPaths.length) {
      await addMaterialsByPaths(localPaths, "");
    } else if (remoteLinks.length) {
      try {
        const res = await rpcTry(
          ["uncut_parse_and_download_links"],
          { raw_text: remoteLinks.join("\n"), links: remoteLinks, urls: remoteLinks, decode_key: decodeKey },
          { silent: true, allowFallback: true }
        );
        if (res.ok && res.data) {
          mergeMaterials(res.data.materials || res.data.items || arr, true, Array.isArray(res.data.materials));
        } else {
          mergeMaterials(arr, true, false);
        }
      } catch (_e) {
        mergeMaterials(arr, true, false);
      }
      finishImportTransition({ addedCount: arr.length });
      showToast(`已导入 ${arr.length} 条待裂变素材`);
    } else {
      mergeMaterials(arr, true, false);
      finishImportTransition({ addedCount: arr.length });
      showToast(`已选入 ${arr.length} 条素材`);
    }
  }

  async function removeMaterialById(id) {
    const target = ufState.materials.find((m) => m.id === id);
    ufState.materials = ufState.materials.filter((m) => m.id !== id);
    ufState.selectedIds.delete(id);
    render();
    await rpcTry(
      ["uncut_remove_material", "uncut_delete_materials"],
      { id, material_id: id, item_ids: [id], path: (target && target.path) || "" },
      { silent: true, allowFallback: true }
    ).catch(() => {});
  }

  async function clearAllMaterials() {
    if (!ufState.materials.length) return;
    ufState.materials = [];
    ufState.selectedIds.clear();
    render();
    await rpcTry(
      ["uncut_clear_materials", "uncut_remove_material"],
      { clear_all: true },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast("已清空待裂变原片列表");
  }

  function regenerateFingerprint() {
    ufState.batchCode = buildBatchCode();
    ufState.fingerprintSeed = randomSeedHex();
    render();
    rpcTry(
      ["uncut_regen_fingerprint"],
      { batch_code: ufState.batchCode, fingerprint_seed: ufState.fingerprintSeed },
      { silent: true, allowFallback: true }
    ).catch(() => {});
    showToast(`已切换全新去重指纹种子：${ufState.batchCode} · ${ufState.fingerprintSeed}`);
  }

  async function handleChangeOutputDir() {
    const G = getG();
    if (!G || typeof G.pickFolder !== "function") return;
    const picked = await G.pickFolder("选择一刀不剪裂变成片导出目录");
    if (!picked) return;
    ufState.outputDir = picked;
    saveLocalPrefs();
    render();
  }

  function getCompletedActualOutputDir() {
    if (ufState.lastActualOutDir && ufState.lastActualOutDir.trim()) {
      return ufState.lastActualOutDir.trim();
    }
    const firstOut = ufState.outputs && ufState.outputs[0];
    if (firstOut && firstOut.output_path) {
      const parent = dirName(firstOut.output_path);
      if (parent) return parent;
    }
    return getEffectiveOutputDir();
  }

  async function handleOpenOutputDir(preferCompletedBatch) {
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    const dir = preferCompletedBatch ? getCompletedActualOutputDir() : ((ufState.lastActualOutDir && ufState.lastActualOutDir.trim()) || getEffectiveOutputDir());
    try {
      await G.rpc("open_folder", { path: dir }, { silent: true });
    } catch (_err) {
      const firstOut = ufState.outputs && ufState.outputs[0];
      if (preferCompletedBatch && firstOut && firstOut.output_path) {
        await revealLocalFile(firstOut.output_path);
      } else {
        showToast("导出目录：" + dir);
      }
    }
  }

  async function inspectCustomCoverImage(imgPath, isRestore) {
    const cleanP = String(imgPath || "").trim();
    if (!cleanP) {
      ufState.customCoverInfo = null;
      return;
    }
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    try {
      const info = await G.rpc("uncut_inspect_cover_image", { path: cleanP }, { silent: true });
      if (info && info.ok) {
        ufState.customCoverInfo = info;
        if (!isRestore) {
          ufState.customCoverFit = info.is_9_16 ? "cover" : "blur";
          saveLocalPrefs();
          showToast(
            info.is_9_16
              ? `首图检测：${info.aspect_label} (${info.width}×${info.height})，标准 9:16 满屏压入第 0 帧`
              : `首图检测：${info.aspect_label} (${info.width}×${info.height})，非 9:16 竖屏，已自动设为「模糊托底居中」防拉伸变形`
          );
        }
        render();
      } else if (!isRestore) {
        ufState.customCoverInfo = null;
        showToast((info && info.error) || "无法读取首图海报尺寸", true);
        render();
      }
    } catch (err) {
      if (!isRestore) {
        showToast((err && err.message) || "检测首图尺寸失败", true);
      }
    }
  }

  async function handlePickCustomCover() {
    const G = getG();
    if (!G || typeof G.pickFiles !== "function") return;
    const files = await G.pickFiles({
      title: "选择压入第 0 帧的外部自定义首图海报 (JPG / PNG / WebP)",
      kind: "image",
      multiple: false,
    });
    if (!files || !files[0]) {
      if (!ufState.customCoverPath) {
        ufState.customCoverEnabled = false;
        saveLocalPrefs();
      }
      render();
      return;
    }
    ufState.customCoverPath = String(files[0]).trim();
    ufState.customCoverEnabled = true;
    saveLocalPrefs();
    await inspectCustomCoverImage(ufState.customCoverPath, false);
  }

  async function handlePickAbVideoFolder() {
    const G = getG();
    if (!G) return;
    const pickFn = typeof G.pickFolder === "function" ? () => G.pickFolder("选择 AB 安全暗纹层本地 B 视频素材目录") : null;
    if (!pickFn) return;
    const dir = await pickFn();
    if (!dir) {
      if (!ufState.abVideoFolder) {
        ufState.abGhostSource = "builtin";
        saveLocalPrefs();
      }
      render();
      return;
    }
    ufState.abVideoFolder = String(dir).trim();
    ufState.abGhostSource = "folder";
    ufState.abGhostEnabled = true;
    saveLocalPrefs();
    render();
    showToast(`已绑定 AB 暗纹 B 视频目录：${baseName(ufState.abVideoFolder)}`);
  }

  async function handlePickAbBgmFolder() {
    const G = getG();
    if (!G || typeof G.pickFolder !== "function") return;
    const dir = await G.pickFolder("选择 AB 轻音乐混音目录（点取消或清空则默认使用内置 20 首轻音乐池）");
    if (!dir) return;
    ufState.abBgmFolder = String(dir).trim();
    ufState.abBgmEnabled = true;
    saveLocalPrefs();
    render();
    showToast(`已切换自定义轻音乐目录：${baseName(ufState.abBgmFolder)}`);
  }

  /* ==================== Run Fission & Async Job Completion ==================== */
  function stopJobWatcher() {
    if (ufState.pollTimer) {
      clearInterval(ufState.pollTimer);
      ufState.pollTimer = null;
    }
  }

  function formatInlineLogItemsHtml() {
    const recent = (Array.isArray(ufState.logs) ? ufState.logs : []).slice(-60);
    if (!recent.length) {
      return `<div style="color:#64748B;">正在建立硬件管线与实时日志流...</div>`;
    }
    return recent
      .map((entry) => {
        const ts = esc(String(entry.ts || ""));
        const stg = esc(String(entry.stage || entry.level || "INFO"));
        const msg = esc(String(entry.message || ""));
        const lvl = String(entry.level || "INFO").toUpperCase();
        const c =
          lvl === "ERROR"
            ? "#F87171"
            : lvl === "WARN"
            ? "#FBBF24"
            : lvl === "OK" || stg.includes("DONE") || stg.includes("VERIFY")
            ? "#34D399"
            : "#38BDF8";
        return `<div style="line-height:1.45; padding:1px 0;"><span style="color:#64748B;">[${ts}]</span> <strong style="color:${c};">[${stg}]</strong> <span style="color:#E2E8F0;">${msg}</span></div>`;
      })
      .join("");
  }

  function updateInlineLogDomInPlace() {
    const box = document.getElementById("ufInlineLiveLogStream");
    const cntEl = document.getElementById("ufInlineLogCount");
    if (cntEl) cntEl.textContent = `${(ufState.logs && ufState.logs.length) || 0} 条`;
    if (box) {
      box.innerHTML = formatInlineLogItemsHtml();
      box.scrollTop = box.scrollHeight;
    }
  }

  function startJobWatcher(jobId) {
    stopJobWatcher();
    if (!jobId) return;
    const G = getG();
    if (!G || typeof G.rpc !== "function") return;
    let tick = 0;
    ufState.pollTimer = setInterval(async () => {
      if (!ufState.running || ufState.activeJobId !== jobId) {
        stopJobWatcher();
        return;
      }
      tick++;
      try {
        const [job, logRes] = await Promise.all([
          G.rpc("job_status", { job_id: jobId }, { silent: true }),
          tick % 2 === 1
            ? rpcTry(["uncut_get_logs"], { limit: 120 }, { silent: true, allowFallback: true })
            : Promise.resolve(null),
        ]);
        if (logRes && logRes.ok && logRes.data && Array.isArray(logRes.data.logs)) {
          ufState.logs = logRes.data.logs;
          updateInlineLogDomInPlace();
        }
        if (!job || typeof job !== "object") return;
        if (typeof G.updateJobFooter === "function") {
          G.updateJobFooter(job);
        }
        if (job.phase || job.message || job.percent !== undefined || job.progress !== undefined) {
          if (job.phase || job.message) ufState.consoleText = String(job.phase || job.message);
          ufState.consolePercent = Number(job.percent ?? job.progress ?? ufState.consolePercent);
          updateConsoleDomInPlace();
        }
        if (job.status === "completed" || job.status === "done" || job.status === "failed" || job.status === "cancelled") {
          stopJobWatcher();
          handleJobCompleted(job);
        }
      } catch (_e) {
        stopJobWatcher();
      }
    }, 950);
  }

  function rebuildFlattenedOutputs() {
    ufState.outputs = ufState.completedBatches.reduce((acc, b) => {
      if (b && Array.isArray(b.outputs)) acc.push(...b.outputs);
      return acc;
    }, []);
  }

  async function executeBatchTask(batchTask) {
    const G = getG();
    if (!G || !batchTask) return;
    ufState.running = true;
    ufState.activeBatch = batchTask;
    ufState.consolePercent = 5;
    ufState.consoleText = `正在执行【批次 #${batchTask.seq}】（共 ${batchTask.materialCount} 个原片 × 1改${batchTask.count} = ${batchTask.expectedTotal} 条）${ufState.queuedBatches.length ? ` · 队列待接力 ${ufState.queuedBatches.length} 批` : ""}...`;
    render();

    if (typeof G.updateJobFooter === "function") {
      G.updateJobFooter({
        status: "running",
        percent: 5,
        title: `一刀不剪 · 批次 #${batchTask.seq}`,
        phase: ufState.consoleText,
      });
    }

    const payload = batchTask.payload;
    try {
      let res = null;
      try {
        res = await G.rpc("uncut_run_fission", payload, { silent: true });
      } catch (err) {
        if (isUnknownRpcError(err)) {
          res = await G.rpc(
            "radar_run_uncut",
            {
              video_paths: payload.video_paths,
              item_ids: payload.material_ids,
              mode: payload.mode === "lossless_scrub" ? "lossless_scrub" : "anti_dup_light",
              out_dir: payload.out_dir,
              prefix: payload.prefix || "素材",
            },
            { silent: true }
          );
        } else {
          throw err;
        }
      }

      const jobId = String((res && (res.job_id || res.id)) || "");
      const status = String((res && res.status) || "");
      if (jobId && (status === "running" || status === "queued" || status === "pending")) {
        ufState.activeJobId = jobId;
        batchTask.jobId = jobId;
        if (typeof G.updateJobFooter === "function") {
          G.updateJobFooter({
            job_id: jobId,
            status: "running",
            percent: Number(res.progress ?? res.percent ?? 8),
            title: `一刀不剪 · 批次 #${batchTask.seq}`,
            phase: res.phase || "正在批量重构视频频域与容器指纹...",
          });
        }
        startJobWatcher(jobId);
        return;
      }

      handleJobCompleted({
        job_id: jobId || "sync_" + Date.now(),
        status: "completed",
        result: res,
      });
    } catch (err) {
      ufState.running = false;
      ufState.activeBatch = null;
      ufState.consoleText = `【批次 #${batchTask.seq}】中止：` + String((err && err.message) || "执行异常");
      if (typeof G.updateJobFooter === "function") {
        G.updateJobFooter({
          status: "failed",
          percent: 0,
          title: `一刀不剪 · 批次 #${batchTask.seq}`,
          phase: ufState.consoleText,
        });
      }
      showToast((err && err.message) || "批量裂变执行失败", true);
      if (ufState.queuedBatches.length > 0) {
        const nextB = ufState.queuedBatches.shift();
        setTimeout(() => executeBatchTask(nextB), 120);
      } else {
        render();
      }
    }
  }

  async function handleStartBatchFission() {
    const G = getG();
    if (!G) return;

    const selectedMats = ufState.materials.filter((m) => ufState.selectedIds.has(m.id));
    if (!selectedMats.length) {
      showToast("请先在左侧素材库勾选至少 1 个待裂变原片", true);
      return;
    }
    if (ufState.mode !== "lossless_scrub" && ufState.customCoverEnabled && !ufState.customCoverPath) {
      showToast("您已勾选「自定义首图压入第0帧」，请先点击「选择首图海报」选一张海报（或取消勾选该项）", true);
      return;
    }

    const count = getEffectiveFissionCount();
    const expectedTotal = selectedMats.length * count;
    const outDir = getEffectiveOutputDir();
    const hookLines = String(ufState.hookTextsRaw || "")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);

    saveLocalPrefs();

    const seq = ufState.taskSeq++;
    const batchSeed = randomSeedHex();
    const stPrefs = (window.GuaShenjiTools && window.GuaShenjiTools.state && window.GuaShenjiTools.state.uncutStickerPrefs) || {};
    const payload = {
      material_ids: selectedMats.map((m) => m.id),
      item_ids: selectedMats.map((m) => m.id),
      video_paths: selectedMats.map((m) => m.path).filter(Boolean),
      paths: selectedMats.map((m) => m.path).filter(Boolean),
      materials: selectedMats.map((m) => Object.assign({}, m)),
      target_platform: ufState.targetPlatform || "all_three",
      mode: ufState.mode,
      v3_strength: ufState.v3Strength,
      strength: ufState.v3Strength,
      hook_3s_texts: hookLines,
      custom_hooks: hookLines,
      fission_count: count,
      count_per_video: count,
      variants_per_video: count,
      output_format: ufState.outputFormat,
      format: ufState.outputFormat,
      prefix: ufState.prefix || "素材",
      naming_rule: ufState.namingRule,
      ambient_sticker_enabled: Boolean(stPrefs.ambient_sticker_enabled),
      ambient_frequency: stPrefs.ambient_frequency || "advanced",
      ambient_count: Number(stPrefs.ambient_count || 3),
      ambient_selected_ids: (stPrefs.ambient_selected_ids || []).slice(),
      face_shield_enabled: Boolean(stPrefs.face_shield_enabled),
      face_shield_style: stPrefs.face_shield_style || "avatar",
      face_avatar_id: stPrefs.face_avatar_id || "av_shorthair_cat",
      face_shield_coverage: stPrefs.face_shield_coverage || "full",
      real_camera_gps_enabled: Boolean(ufState.realCameraGpsEnabled),
      custom_cover_enabled: Boolean(ufState.customCoverEnabled && ufState.customCoverPath),
      custom_cover_path: ufState.customCoverPath || "",
      custom_cover_fit: ufState.customCoverFit || "blur",
      dynamic_breath_enabled: Boolean(ufState.dynamicBreathEnabled),
      wave_feather_frame_enabled: Boolean(ufState.waveFeatherFrameEnabled),
      ab_ghost_enabled: Boolean(ufState.abGhostEnabled),
      ab_ghost_source: ufState.abGhostSource || "builtin",
      ab_video_folder: ufState.abVideoFolder || "",
      ab_ghost_alpha: Number(ufState.abGhostAlpha || 0.04),
      ab_bgm_enabled: Boolean(ufState.abBgmEnabled),
      ab_bgm_folder: ufState.abBgmFolder || "",
      ab_bgm_volume: Number(ufState.abBgmVolume || 0.10),
      qianchuan_auto_fit: Boolean(ufState.qianchuanAutoFit),
      qianchuan_fit_mode: ufState.qianchuanFitMode || "blur",
      batch_subfolder: Boolean(ufState.batchSubfolder),
      embed_cover: true,
      write_manifest_csv: Boolean(ufState.batchSubfolder),
      matrix: Object.assign({}, ufState.matrix),
      freq_dark_wm: Boolean(ufState.matrix.freq_dark_wm),
      cmos_sensor: Boolean(ufState.matrix.cmos_sensor),
      first_frame: Boolean(ufState.matrix.first_frame),
      acoustic_reshape: Boolean(ufState.matrix.acoustic_reshape),
      batch_code: `${ufState.batchCode}_P${seq}`,
      fingerprint_seed: batchSeed,
      seed: batchSeed,
      output_dir: outDir,
      out_dir: outDir,
      async_job: true,
      auto_push_qianchuan: Boolean(ufState.autoPushQianchuan),
    };

    selectedMats.forEach((m) => ufState.submittedMatIds.add(m.id));
    const batchTask = {
      batchId: `ufb_${Date.now()}_${seq}`,
      seq,
      createdAt: Date.now(),
      materialCount: selectedMats.length,
      materialNames: selectedMats.map((m) => m.name),
      count,
      expectedTotal,
      payload,
    };

    if (ufState.running) {
      ufState.queuedBatches.push(batchTask);
      showToast(`已加入排队队列【批次 #${seq}】（${selectedMats.length} 原片 / ${expectedTotal} 条成片），当前批次跑完后自动接力，绝不顶掉旧任务！`);
      render();
      return;
    }

    await executeBatchTask(batchTask);
  }

  function handleJobCompleted(jobOrResult) {
    if (!jobOrResult || typeof jobOrResult !== "object") return;
    const G = getG();
    const jobId = String(jobOrResult.job_id || jobOrResult.id || "");
    const status = String(jobOrResult.status || "completed");
    if (jobId && (status === "completed" || status === "done" || status === "failed" || status === "cancelled")) {
      const dedupKey = `${jobId}:${status === "done" ? "completed" : status}`;
      if (ufState.handledJobKeys.has(dedupKey)) return;
      ufState.handledJobKeys.add(dedupKey);
    }

    stopJobWatcher();
    const finishedBatch = ufState.activeBatch;
    const finishedSeq = (finishedBatch && finishedBatch.seq) || ufState.completedBatches.length + 1;
    const autoPushThisBatch = finishedBatch ? Boolean(finishedBatch.payload && finishedBatch.payload.auto_push_qianchuan) : Boolean(ufState.autoPushQianchuan);
    ufState.running = false;
    ufState.activeBatch = null;
    ufState.activeJobId = "";

    if (status === "failed" || status === "cancelled") {
      ufState.consoleText = `【批次 #${finishedSeq}】` + String(jobOrResult.error || jobOrResult.phase || "任务已取消或失败");
      if (ufState.queuedBatches.length > 0) {
        const nextQueued = ufState.queuedBatches.shift();
        setTimeout(() => executeBatchTask(nextQueued), 100);
      } else {
        render();
      }
      return;
    }

    const res = jobOrResult.result && typeof jobOrResult.result === "object" ? jobOrResult.result : jobOrResult;
    const rawOutputs =
      (Array.isArray(res.items) && res.items.some((x) => x && (x.output_path || x.dhash_diff_pct !== undefined))
        ? res.items
        : null) ||
      (Array.isArray(res.results) ? res.results : null) ||
      (Array.isArray(res.outputs) ? res.outputs : null) ||
      (Array.isArray(res.output_paths) ? res.output_paths : []);

    const batchId = (finishedBatch && finishedBatch.batchId) || `ufb_${Date.now()}_${finishedSeq}`;
    const batchOutDir = String(res.out_dir || res.output_dir || getEffectiveOutputDir() || "");
    const nowD = new Date();
    const pad2 = (n) => String(n).padStart(2, "0");
    const timeLabel = `${pad2(nowD.getHours())}:${pad2(nowD.getMinutes())}:${pad2(nowD.getSeconds())}`;

    const normalized = rawOutputs.map((o, idx) => {
      const norm = normalizeOutput(o, idx);
      norm.id = `${batchId}_${norm.id}`;
      norm.batch_seq = finishedSeq;
      norm.batch_id = batchId;
      return norm;
    });

    if (normalized.length) {
      // Prepend new completed batch WITHOUT overwriting any previous completed batch!
      ufState.completedBatches.unshift({
        batchId,
        seq: finishedSeq,
        finishedAt: Date.now(),
        timeLabel,
        outDir: batchOutDir,
        manifestCsvPath: String(res.manifest_csv_path || ""),
        outputs: normalized,
      });
      rebuildFlattenedOutputs();
      ufState.drawerOpen = true;
      ufState.drawerTab = "outputs";
      ufState.lastCompletedAt = Date.now();
      ufState.scrollOutputsTopPending = true;
    }
    if (batchOutDir) {
      ufState.lastActualOutDir = batchOutDir;
    }
    if (res.base_out_dir) {
      ufState.outputDir = String(res.base_out_dir);
    } else if (!ufState.batchSubfolder && (res.output_dir || res.out_dir)) {
      ufState.outputDir = String(res.output_dir || res.out_dir);
    }
    if (res.manifest_csv_path) ufState.manifestCsvPath = String(res.manifest_csv_path);
    if (Array.isArray(res.logs)) {
      ufState.logs = res.logs;
    } else {
      refreshLogsAndCacheSilently();
    }
    if (res.log_file_path) ufState.logFilePath = String(res.log_file_path);
    if (res.cache_stats && typeof res.cache_stats === "object") {
      ufState.cacheMb = Number(res.cache_stats.total_mb || 0);
      ufState.cacheFiles = Number(res.cache_stats.file_count || 0);
    }

    ufState.consolePercent = 100;
    ufState.consoleText = `【批次 #${finishedSeq}】导出 ${normalized.length} 条成片（累计保留 ${ufState.completedBatches.length} 批 · 共 ${ufState.outputs.length} 条成片）`;

    if (G && typeof G.updateJobFooter === "function") {
      G.updateJobFooter({
        job_id: jobId,
        status: "completed",
        percent: 100,
        title: `一刀不剪 · 批次 #${finishedSeq} 完成`,
        phase: `本批导出 ${normalized.length} 条 · 累计 ${ufState.outputs.length} 条`,
      });
    }
    showToast(`【批次 #${finishedSeq}】裂变完成（导出 ${normalized.length} 条 · 历史成片已完整保留）`);
    if (autoPushThisBatch && normalized.length && window.GuaShenjiTools && window.GuaShenjiTools.pushVideosToQianchuan) {
      const autoPaths = normalized.map((o) => o && o.output_path).filter(Boolean);
      if (autoPaths.length) {
        window.GuaShenjiTools.pushVideosToQianchuan(autoPaths).catch(() => {});
      }
    }

    // Automatically relay next queued batch in FIFO order!
    if (ufState.queuedBatches.length > 0) {
      const nextQueued = ufState.queuedBatches.shift();
      setTimeout(() => executeBatchTask(nextQueued), 120);
      return;
    }
    render();
  }

  async function handlePreviewFission6s() {
    const G = getG();
    if (!G || ufState.running || ufState.previewing6s) return;
    const selectedMats = ufState.materials.filter((m) => ufState.selectedIds.has(m.id));
    const targetMat = selectedMats[0] || ufState.materials[0];
    if (!targetMat) {
      showToast("请先导入并勾选至少 1 条原片素材后再点「生成 6 秒试看」", true);
      return;
    }
    const stPrefs = (window.GuaShenjiTools && window.GuaShenjiTools.state && window.GuaShenjiTools.state.uncutStickerPrefs) || {};
    const hookLinesPrev = String(ufState.hookTextsRaw || "")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
    ufState.previewing6s = true;
    ufState.consoleText = `正在极速生成「${targetMat.name}」6 秒真实特效试看样片...`;
    render();
    try {
      const res = await G.rpc(
        "uncut_preview_6s",
        {
          material_id: targetMat.id,
          video_path: targetMat.path || "",
          target_platform: ufState.targetPlatform || "all_three",
          mode: ufState.mode,
          strength: ufState.v3Strength,
          hook_texts: hookLinesPrev,
          hook_3s_texts: hookLinesPrev,
          qianchuan_auto_fit: Boolean(ufState.qianchuanAutoFit),
          qianchuan_fit_mode: ufState.qianchuanFitMode || "blur",
          ambient_sticker_enabled: Boolean(stPrefs.ambient_sticker_enabled),
          ambient_frequency: stPrefs.ambient_frequency || "advanced",
          ambient_count: Number(stPrefs.ambient_count || 3),
          ambient_selected_ids: stPrefs.ambient_selected_ids || [],
          face_shield_enabled: Boolean(stPrefs.face_shield_enabled),
          face_shield_style: stPrefs.face_shield_style || "avatar",
          face_avatar_id: stPrefs.face_avatar_id || "av_shorthair_cat",
          face_shield_coverage: stPrefs.face_shield_coverage || "full",
          real_camera_gps_enabled: Boolean(ufState.realCameraGpsEnabled),
          custom_cover_enabled: Boolean(ufState.customCoverEnabled && ufState.customCoverPath),
          custom_cover_path: ufState.customCoverPath || "",
          custom_cover_fit: ufState.customCoverFit || "blur",
          dynamic_breath_enabled: Boolean(ufState.dynamicBreathEnabled),
          wave_feather_frame_enabled: Boolean(ufState.waveFeatherFrameEnabled),
          ab_ghost_enabled: Boolean(ufState.abGhostEnabled),
          ab_ghost_source: ufState.abGhostSource || "builtin",
          ab_video_folder: ufState.abVideoFolder || "",
          ab_ghost_alpha: Number(ufState.abGhostAlpha || 0.04),
          ab_bgm_enabled: Boolean(ufState.abBgmEnabled),
          ab_bgm_folder: ufState.abBgmFolder || "",
          ab_bgm_volume: Number(ufState.abBgmVolume || 0.10),
          matrix: Object.assign({}, ufState.matrix),
        },
        { silent: false }
      );
      ufState.previewing6s = false;
      if (res && res.ok && res.output_path) {
        ufState.consoleText = `6 秒试看样片已就绪（耗时 ${Number(res.elapsed_sec || 0).toFixed(2)}s · ${res.telemetry || "全特效生效"}）`;
        render();
        await openVideoPreviewModal({
          id: "prev6s_" + Date.now(),
          name: res.title || `【6秒试看】${targetMat.name}`,
          output_path: res.output_path,
          path: res.output_path,
          resolution_text: `${res.width || 1080}×${res.height || 1920}`,
          duration_text: `${res.duration || 5.8}s`,
          diff_pct: Number(res.visual_diff_pct || 0),
        });
      } else {
        ufState.consoleText = "6 秒试看生成失败";
        render();
      }
    } catch (err) {
      ufState.previewing6s = false;
      ufState.consoleText = "6 秒试看异常：" + String((err && err.message) || "渲染失败");
      showToast((err && err.message) || "生成 6 秒试看失败", true);
      render();
    }
  }

  async function sendOutputToClone(outItem) {
    const G = getG();
    if (!outItem || !outItem.output_path) return;
    const refObj = {
      id: outItem.id,
      title: outItem.name,
      local_video_path: outItem.output_path,
      local_path: outItem.output_path,
      video_path: outItem.output_path,
      cover_path: outItem.cover || "",
    };
    if (window.GuaCloneV2 && typeof window.GuaCloneV2.loadReferenceIntoSingle === "function") {
      await window.GuaCloneV2.loadReferenceIntoSingle(refObj);
      return;
    }
    if (G && typeof G.rpc === "function") {
      const prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
      await G.rpc(
        "clone_v2_batch_enqueue",
        {
          product_id: (prod && prod.id) || "",
          video_paths: [outItem.output_path],
          radar_items: [refObj],
        },
        { silent: true }
      ).catch(() => {});
    }
    if (G && typeof G.switchMode === "function") {
      ensureProPanelVisible("cloneV2MountHost");
      G.switchMode("clone");
      showToast(`已送入 1:1 复刻工作台：${outItem.name}`);
    }
  }

  /* ==================== Render HTML ==================== */
  function updateSummaryDomInPlace() {
    const totalCount = ufState.materials.length;
    const m = ufState.materials.filter((x) => ufState.selectedIds.has(x.id)).length;
    const n = getEffectiveFissionCount();
    const total = m * n;
    const sumEl = document.getElementById("ufSummaryText");
    if (sumEl) {
      sumEl.innerHTML = `已勾选 <strong>${m}</strong> 个原片 · 单片裂变 <strong>${n}</strong> 条 · 预计产出 <strong>${total}</strong> 条成片`;
    }
    const allChk = document.getElementById("chkUfSelectAll");
    if (allChk) {
      allChk.checked = totalCount > 0 && m === totalCount;
      const lblSpan = allChk.parentElement && allChk.parentElement.querySelector("span");
      if (lblSpan) lblSpan.textContent = `全选原片 (${m}/${totalCount})`;
    }
    const rmSelBtn = document.getElementById("btnUfRemoveSelected");
    if (rmSelBtn) {
      rmSelBtn.disabled = m === 0;
      rmSelBtn.textContent = `删除所选 (${m})`;
      rmSelBtn.style.cssText = m ? "color:#DC2626; border-color:#FCA5A5; background:#FEF2F2; font-weight:700;" : "";
    }
    const btnEl = document.getElementById("btnUfRunFission");
    if (btnEl) {
      if (ufState.running) {
        const pctNum = Math.round(Number(ufState.consolePercent || 0));
        const actSeq = (ufState.activeBatch && ufState.activeBatch.seq) || 1;
        const qPart = ufState.queuedBatches.length ? ` · 已排 ${ufState.queuedBatches.length} 批` : "";
        btnEl.textContent = `加入裂变排队队列 (批次 #${actSeq} 运行中 ${pctNum}%${qPart} · 新增 ${total} 条)`;
      } else {
        btnEl.textContent = `开始批量去重裂变 (预计产出 ${total} 条)`;
      }
    }
    const dockSum = document.getElementById("ufDockSummaryLine");
    if (dockSum && !ufState.running && !ufState.outputs.length) {
      dockSum.textContent = `已选 ${m} 条原片 × 1改${n} · 实时日志已收纳至右侧外挂长窗口`;
    }
  }

  function updateConsoleDomInPlace() {
    const pctNum = Math.round(Number(ufState.consolePercent || 0));
    const txtEl = document.getElementById("ufConsoleLiveText");
    if (txtEl) txtEl.textContent = ufState.consoleText;
    const barFill = document.getElementById("ufTelemetryFill");
    if (barFill) barFill.style.width = `${Math.max(4, Math.min(100, Number(ufState.consolePercent || 0)))}%`;
    const pctEl = document.getElementById("ufTelemetryPct");
    if (pctEl) pctEl.textContent = `${pctNum}%`;
    const btnEl = document.getElementById("btnUfRunFission");
    if (btnEl && ufState.running) {
      const m = ufState.materials.filter((x) => ufState.selectedIds.has(x.id)).length;
      const total = m * getEffectiveFissionCount();
      const actSeq = (ufState.activeBatch && ufState.activeBatch.seq) || 1;
      const qPart = ufState.queuedBatches.length ? ` · 已排 ${ufState.queuedBatches.length} 批` : "";
      btnEl.textContent = `加入裂变排队队列 (批次 #${actSeq} 运行中 ${pctNum}%${qPart} · 新增 ${total} 条)`;
    }
  }

  function renderLeftColumnHtml() {
    const totalCount = ufState.materials.length;
    const checkedCount = ufState.materials.filter((x) => ufState.selectedIds.has(x.id)).length;
    const allChecked = totalCount > 0 && checkedCount === totalCount;
    const perVideo = getEffectiveFissionCount();
    const expectedTotal = checkedCount * perVideo;

    const tr = ufState.importTransition;
    const importBannerHtml = tr.active
      ? `
        <div class="uf-imp-banner" id="ufImportProgressCard">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
            <div style="display:flex; align-items:center; gap:7px;">
              <span style="background:#2563EB; color:#FFFFFF; font-size:11px; font-weight:800; padding:2px 8px; border-radius:5px;">已进入一刀不剪</span>
              <strong style="font-size:12.5px; color:#0F172A;">正在从【${esc(tr.sourceLabel)}】导入 ${tr.count} 条无水印原片</strong>
            </div>
            <strong id="ufImpTransPct" style="font-size:12.5px; color:#1D4ED8; font-variant-numeric:tabular-nums;">${tr.pct}%</strong>
          </div>
          <div class="uf-imp-steps">
            <div class="uf-imp-step ${tr.step > 1 ? "is-done" : tr.step === 1 ? "is-active" : ""}" data-uf-imp-step="1">1. 拉取无水印原片</div>
            <div class="uf-imp-step ${tr.step > 2 ? "is-done" : tr.step === 2 ? "is-active" : ""}" data-uf-imp-step="2">2. 探测画幅与音轨</div>
            <div class="uf-imp-step ${tr.step > 3 ? "is-done" : tr.step === 3 ? "is-active" : ""}" data-uf-imp-step="3">3. 生成封面入库</div>
          </div>
          <div style="height:7px; border-radius:999px; background:#DBEAFE; overflow:hidden;">
            <div id="ufImpTransFill" style="height:100%; width:${tr.pct}%; background:linear-gradient(90deg, #2563EB, #10B981); transition:width 0.25s ease;"></div>
          </div>
          <div id="ufImpTransPhase" style="font-size:11.5px; font-weight:600; color:#1E40AF;">${esc(tr.phaseText)}</div>
          ${
            tr.items && tr.items.length
              ? `<div style="display:flex; flex-direction:column; gap:4px; border-top:1px dashed #BFDBFE; padding-top:6px;">
                   ${tr.items
                     .map(
                       (it) =>
                         `<div style="font-size:11px; color:#334155; display:flex; align-items:center; gap:6px; overflow:hidden; white-space:nowrap; text-overflow:ellipsis;">
                            <span style="color:#2563EB; font-weight:700;">待入库</span>
                            <span style="overflow:hidden; text-overflow:ellipsis;">${esc((it && it.title) || "无水印带货原片")}</span>
                          </div>`
                     )
                     .join("")}
                 </div>`
              : ""
          }
        </div>
      `
      : tr.doneFlashText
      ? `
        <div id="ufImpDoneFlash" style="padding:8px 11px; border-radius:8px; background:#ECFDF5; border:1px solid #6EE7B7; color:#065F46; font-size:11.5px; font-weight:700; display:flex; align-items:center; justify-content:space-between; gap:8px;">
          <span>${esc(tr.doneFlashText)}</span>
        </div>
      `
      : "";

    const listBodyHtml = !totalCount
      ? tr.active
        ? importBannerHtml
        : `
        ${importBannerHtml}
        <div class="uf-empty-drop">
          <div class="uf-empty-title">拖入本地 MP4 / MOV 视频，或从顶部添加原片</div>
          <div class="uf-empty-sub">支持抖音 / 快手 / 小红书 / 微信视频号无水印解析与选品榜一键导入</div>
        </div>
      `
      : importBannerHtml + ufState.materials
          .map((m) => {
            const checked = ufState.selectedIds.has(m.id);
            const coverSrc = resolveCoverSrc(m);
            const inActiveSeq = ufState.activeBatch && Array.isArray(ufState.activeBatch.payload && ufState.activeBatch.payload.material_ids) && ufState.activeBatch.payload.material_ids.includes(m.id)
              ? ufState.activeBatch.seq
              : 0;
            const queuedHit = !inActiveSeq
              ? ufState.queuedBatches.find((qb) => qb && qb.payload && Array.isArray(qb.payload.material_ids) && qb.payload.material_ids.includes(m.id))
              : null;
            const batchBadgeHtml = inActiveSeq
              ? `<span class="uf-chip" style="background:#DBEAFE;color:#1D4ED8;border-color:#93C5FD;font-weight:700;">批次#${inActiveSeq}处理中</span>`
              : queuedHit
              ? `<span class="uf-chip" style="background:#FEF3C7;color:#B45309;border-color:#FCD34D;font-weight:700;">批次#${queuedHit.seq}排队中</span>`
              : ufState.submittedMatIds.has(m.id)
              ? `<span class="uf-chip" style="background:#ECFDF5;color:#047857;border-color:#A7F3D0;font-weight:700;">已裂变</span>`
              : "";
            return `
              <div class="uf-mat-card ${checked ? "is-selected" : ""}" data-mat-id="${esc(m.id)}">
                <input
                  type="checkbox"
                  class="uf-mat-chk"
                  data-id="${esc(m.id)}"
                  ${checked ? "checked" : ""}
                />
                <div class="uf-thumb" data-uf-act="preview-mat" data-id="${esc(m.id)}" title="点击高清秒播预览 9:16 原片">
                  ${coverSrc ? `<img src="${esc(coverSrc)}" alt="" loading="lazy" />` : `<span>9:16</span>`}
                  <span class="uf-thumb-play">播放</span>
                </div>
                <div class="uf-mat-info">
                  <div class="uf-mat-name" title="${esc(m.path || m.name)}">${esc(m.name)}</div>
                  <div class="uf-mat-badges">
                    ${batchBadgeHtml}
                    <span class="uf-chip" style="${esc(m.platform_style || "")}">${esc(m.platform_label || "本地MP4")}</span>
                    ${m.quality_label ? `<span class="uf-chip uf-chip-audio">${esc(m.quality_label)}</span>` : ""}
                    <span class="uf-chip">${esc(m.resolution)}</span>
                    <span class="uf-chip">${esc(m.duration_text)}</span>
                    <span class="uf-chip ${m.has_audio ? "uf-chip-audio" : ""}">${m.has_audio ? "音频" : "静音"}</span>
                  </div>
                </div>
                <div class="uf-mat-acts">
                  <button type="button" class="btn btn-xs" data-uf-act="preview-mat" data-id="${esc(m.id)}">预览</button>
                  ${m.path ? `<button type="button" class="btn btn-xs" data-uf-act="mat-to-wm" data-id="${esc(m.id)}" title="先送入可视化多框去水印擦除台标/旧字幕">去水印</button>` : ""}
                  <button type="button" class="btn btn-xs btn-ghost" data-uf-act="remove-mat" data-id="${esc(m.id)}" title="移除">×</button>
                </div>
              </div>
            `;
          })
          .join("");

    return `
      <section class="uf-box" id="ufLeftMaterialBox">
        <div class="uf-box-hd">
          <div class="uf-box-title-wrap">
            <span class="uf-box-title">待裂变原片素材库</span>
            <span class="uf-count-pill">${totalCount} 条</span>
          </div>
          <div style="display:flex; align-items:center; gap:5px;">
            <button type="button" class="btn btn-xs" id="btnUfCleanCache" title="清理 WebM 预览、缩略图与临时转码缓存（绝不删除成品与商品库）">清理缓存 (${ufState.cacheMb.toFixed(1)} MB)</button>
            <button type="button" class="btn btn-xs btn-danger-ghost" id="btnUfClearMaterials" ${!totalCount ? "disabled" : ""}>清空列表</button>
          </div>
        </div>

        <div class="uf-top-actions">
          <button type="button" class="btn btn-xs btn-primary" id="btnUfAddVideos">+ 批量导入 MP4</button>
          <button type="button" class="btn btn-xs" id="btnUfAddFolder">+ 批量文件夹</button>
          <button type="button" class="btn btn-xs btn-soft-blue" id="btnUfOpenLinkModal">原画溯源链接 / TXT队列</button>
          <button type="button" class="btn btn-xs" id="btnUfImportTxtQuick" title="直接导入 TXT 文件（单批最多 500 条抖音/快手/视频号链接或 19 位作品编号）">导入 TXT</button>
          <button type="button" class="btn btn-xs" id="btnUfImportRadar">从选品榜选入</button>
        </div>

        <div class="uf-subbar">
          <div style="display:flex; align-items:center; gap:8px;">
            <label class="chk-label" style="font-weight:700; color:#0F172A;">
              <input type="checkbox" id="chkUfSelectAll" ${allChecked ? "checked" : ""} ${!totalCount ? "disabled" : ""} />
              <span>全选原片 (${checkedCount}/${totalCount})</span>
            </label>
            <button type="button" class="btn btn-xs" id="btnUfRemoveSelected" ${!checkedCount ? "disabled" : ""} style="${checkedCount ? "color:#DC2626; border-color:#FCA5A5; background:#FEF2F2; font-weight:700;" : ""}">
              删除所选 (${checkedCount})
            </button>
          </div>
          <span>支持直接拖入多个 MP4 或整个文件夹</span>
        </div>

        <div class="uf-mat-list ${ufState.dragActive ? "is-dragover" : ""}" id="ufMaterialDropZone">
          ${listBodyHtml}
        </div>

        <div class="uf-left-footer">
          <span id="ufSummaryText">
            已勾选 <strong>${checkedCount}</strong> 个原片 · 单片裂变 <strong>${perVideo}</strong> 条 · 预计产出 <strong>${expectedTotal}</strong> 条成片
          </span>
        </div>
      </section>
    `;
  }

  function renderRightColumnHtml() {
    const checkedCount = ufState.materials.filter((x) => ufState.selectedIds.has(x.id)).length;
    const perVideo = getEffectiveFissionCount();
    const expectedTotal = checkedCount * perVideo;
    const outDir = getEffectiveOutputDir();
    const activePlatObj = TARGET_PLATFORMS.find((p) => p.id === ufState.targetPlatform) || TARGET_PLATFORMS[0];
    const spForRec = (window.GuaShenjiTools && window.GuaShenjiTools.state && window.GuaShenjiTools.state.uncutStickerPrefs) || {};
    const isUsingRecommended =
      ufState.mode === activePlatObj.recMode &&
      (activePlatObj.recMode !== "deep_v3" || ufState.v3Strength === (activePlatObj.recV3Strength || "standard")) &&
      (!activePlatObj.recFxPreset || detectActiveEffectsPreset(spForRec) === activePlatObj.recFxPreset);

    const modesHtml = FISSION_MODES.map((m) => {
      const active = ufState.mode === m.id;
      const isRec = activePlatObj.recMode === m.id;
      const badgeTxt = isRec ? activePlatObj.recBadge : m.badge;
      return `
        <button type="button" class="uf-mode-card ${isRec ? "is-recommended" : ""} ${active ? "is-active" : ""}" data-uf-mode="${esc(m.id)}">
          <div class="uf-mode-top">
            <span class="uf-mode-name">${esc(m.title)}</span>
            <span class="uf-mode-badge ${isRec ? "is-rec" : ""}">${esc(badgeTxt)}</span>
          </div>
          <div class="uf-mode-desc">${esc(m.desc)}</div>
        </button>
      `;
    }).join("");

    let modeSubConfigHtml = "";
    if (ufState.mode === "deep_v3") {
      modeSubConfigHtml = `
        <div class="uf-sub-config">
          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
            <span style="font-size:11.5px; font-weight:700; color:#1E3A8A;">V3 深度原创强度档位：</span>
            <div class="uf-pills-row">
              ${V3_STRENGTHS.map(
                (st) => `
                  <button
                    type="button"
                    class="uf-pill ${ufState.v3Strength === st.id ? "is-active" : ""}"
                    data-uf-v3="${esc(st.id)}"
                  >${esc(st.label)}</button>
                `
              ).join("")}
            </div>
          </div>
        </div>
      `;
    } else if (ufState.mode === "hook_3s_fission") {
      modeSubConfigHtml = `
        <div class="uf-sub-config">
          <span style="font-size:11.5px; font-weight:700; color:#1E3A8A;">
            自定义前3秒裂变大字钩子（一行一条，留空自动按多素材交叉换头/智能生成）
          </span>
          <textarea
            id="txtUfHook3sLines"
            class="ctrl-textarea"
            rows="3"
            placeholder="例如：&#10;千万别再买普通款交智商税了！&#10;内行人都在悄悄换的源头升级款&#10;实测对比3秒见真章！"
          >${esc(ufState.hookTextsRaw)}</textarea>
        </div>
      `;
    }

    const countPillsHtml = COUNT_PRESETS.map((n) => {
      const active = ufState.countMode === "preset" && ufState.fissionCount === n;
      return `<button type="button" class="uf-pill ${active ? "is-active" : ""}" data-uf-count="${n}">1 改 ${n}</button>`;
    }).join("");

    const namingPillsHtml = NAMING_RULES.map((r) => {
      const active = ufState.namingRule === r.id;
      return `<button type="button" class="uf-pill ${active ? "is-active" : ""}" data-uf-naming="${esc(r.id)}">${esc(r.label)}</button>`;
    }).join("");

    const matrixChecksHtml = MATRIX_ITEMS.map((item) => {
      const checked = Boolean(ufState.matrix[item.key]);
      return `
        <label class="chk-label" style="color:#1E293B; font-weight:500; white-space:normal;">
          <input type="checkbox" class="uf-matrix-chk" data-key="${esc(item.key)}" ${checked ? "checked" : ""} />
          <span>${esc(item.label)}</span>
        </label>
      `;
    }).join("");

    const targetPlatPillsHtml = TARGET_PLATFORMS.map((p) => {
      const active = ufState.targetPlatform === p.id;
      return `<button type="button" class="uf-pill ${active ? "is-active" : ""}" data-uf-target-plat="${esc(p.id)}">${esc(p.label)}</button>`;
    }).join("");

    const actualCompletedDir = getCompletedActualOutputDir();
    const isFreshPop = ufState.lastCompletedAt > 0 && Date.now() - ufState.lastCompletedAt < 9000;
    const displayBatches = ufState.completedBatches.length
      ? ufState.completedBatches
      : (ufState.outputs.length ? [{ batchId: "legacy_batch", seq: 1, timeLabel: "已完成", outDir: actualCompletedDir, outputs: ufState.outputs }] : []);

    const renderOutputRowHtml = (o, idx) => `
      <div class="uf-out-row" data-out-id="${esc(o.id)}">
        <div class="uf-out-left">
          <span style="font-size:11px; font-weight:800; color:#047857; background:#D1FAE5; border-radius:4px; padding:1px 5px;">#${idx + 1}</span>
          <span class="uf-out-name" title="${esc(o.output_path)}">${esc(o.name)}</span>
          <span class="uf-tag-ok">${esc(o.resolution_text || "1080×1920")} · ${o.md5_changed ? "MD5 已异化" : "已导出"}</span>
          <span class="uf-tag-diff">128-bit dHash: ${o.diff_pct.toFixed(1)}% (${esc(o.diff_label)})</span>
        </div>
        <div class="uf-mat-acts">
          <button type="button" class="btn btn-xs" style="border-color:#6EE7B7; background:#ECFDF5; color:#047857; font-weight:700;" data-uf-act="preview-out" data-id="${esc(o.id)}">查看</button>
          <button type="button" class="btn btn-xs" style="font-weight:700;" data-uf-act="reveal-out" data-id="${esc(o.id)}" title="打开文件夹并选中该视频文件">文件夹</button>
          <button type="button" class="btn btn-xs btn-soft-blue" data-uf-act="out-push-qianchuan" data-id="${esc(o.id)}" title="一键挂载至内置巨量千川视频库直传队列">推千川</button>
          <button type="button" class="btn btn-xs" data-uf-act="out-to-qc" data-id="${esc(o.id)}" title="送入千川投流素材体检复核">体检</button>
          <button type="button" class="btn btn-xs" data-uf-act="out-to-clone" data-id="${esc(o.id)}">1:1 复刻</button>
        </div>
      </div>
    `;

    const outputsDrawerHtml =
      ufState.drawerOpen && ufState.outputs.length
        ? `
          <div class="uf-completion-showcase ${isFreshPop ? "is-fresh-pop" : ""}" id="ufCompletionShowcaseBox">
            <div class="uf-completion-hd">
              <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap; min-width:0;">
                <span class="uf-completion-badge">历史批次保留 (${displayBatches.length} 批)</span>
                <strong style="color:#064E3B; font-size:12.5px;">累计导出 ${ufState.outputs.length} 条去重成片（新任务自动累加，绝不顶掉旧成片）</strong>
                <button type="button" class="uf-completion-dir-chip" id="btnUfDrawerPathChip" title="最新导出文件夹：${esc(actualCompletedDir)}（点击直接打开）">
                   ${esc(baseName(actualCompletedDir) || actualCompletedDir)}
                </button>
              </div>
              <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                <button type="button" class="uf-btn-open-folder" id="btnUfDrawerOpenFolder" title="在资源管理器直接打开最新成片所在文件夹：${esc(actualCompletedDir)}">打开文件夹</button>
                <button type="button" class="uf-btn-view-out" id="btnUfDrawerViewFirst" title="立即弹窗播放查看最新第 1 条导出成片">查看成片</button>
                <button type="button" class="btn btn-xs" id="btnUfClearCompletedBatches" title="清空已完成成片展示记录（不删除磁盘文件）" style="height:28px; padding:0 8px;">清空记录</button>
                <button type="button" class="btn btn-xs" id="btnUfToggleDrawer" style="height:28px; padding:0 9px; font-weight:700;">收起</button>
              </div>
            </div>
            <div class="uf-out-list" id="ufOutListScroll">
              ${displayBatches.map((b) => `
                <div style="border:1px solid #D1FAE5; border-radius:8px; background:#F0FDF4; padding:6px 8px; display:flex; flex-direction:column; gap:5px;">
                  <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:11.5px;">
                    <div style="display:flex; align-items:center; gap:6px; font-weight:700; color:#065F46;">
                      <span>批次 #${esc(b.seq)}</span>
                      <span style="font-weight:500; color:#047857;">(${esc(b.timeLabel || "已完成")} · ${b.outputs.length} 条成片)</span>
                      ${b.outDir ? `<span style="font-weight:500; color:#64748B;">${esc(baseName(b.outDir) || b.outDir)}</span>` : ""}
                    </div>
                    <div style="display:flex; align-items:center; gap:5px;">
                      ${b.outDir ? `<button type="button" class="btn btn-xs" data-uf-open-batch-dir="${esc(b.batchId)}">本批目录</button>` : ""}
                      <button type="button" class="btn btn-xs btn-soft-blue" data-uf-push-batch-qc="${esc(b.batchId)}">推本批 (${b.outputs.length})</button>
                      ${displayBatches.length > 1 ? `<button type="button" class="btn btn-xs" data-uf-del-batch="${esc(b.batchId)}" title="从列表移除该批展示记录">×</button>` : ""}
                    </div>
                  </div>
                  ${b.outputs.map((o, idx) => renderOutputRowHtml(o, idx)).join("")}
                </div>
              `).join("")}
            </div>
          </div>
        `
        : "";

    const sp = (window.GuaShenjiTools && window.GuaShenjiTools.state && window.GuaShenjiTools.state.uncutStickerPrefs) || {};
    const isLossless = ufState.mode === "lossless_scrub";
    const covInfo = ufState.customCoverInfo;
    const faceShieldOn = Boolean(sp.face_shield_enabled) && !isLossless;
    const customCoverOn = Boolean(ufState.customCoverEnabled) && !isLossless;
    const abGhostOn = Boolean(ufState.abGhostEnabled) && !isLossless;
    const abBgmOn = Boolean(ufState.abBgmEnabled) && !isLossless;
    const activeFxPreset = detectActiveEffectsPreset(sp);
    const fxSummaryText = describeActiveEffectsSummary(sp, isLossless);
    const fxPresetsHtml = EFFECT_PRESETS.map((pr) => {
      const isAct = !isLossless && activeFxPreset === pr.id;
      return `
        <button
          type="button"
          class="uf-mode-card ${isAct ? "is-active" : ""} ${pr.isRec ? "is-recommended" : ""}"
          data-uf-fx-preset="${esc(pr.id)}"
          ${isLossless ? "disabled style=\"opacity:0.55;cursor:not-allowed;\"" : ""}
        >
          <div class="uf-mode-top">
            <span class="uf-mode-name">${esc(pr.title)}</span>
            <span class="uf-mode-badge ${pr.isRec ? "is-rec" : ""}">${esc(pr.badge)}</span>
          </div>
          <div class="uf-mode-desc">${esc(pr.desc)}</div>
        </button>
      `;
    }).join("");

    return `
      <section class="uf-box" id="ufRightConfigBox">
        <div class="uf-box-hd">
          <div class="uf-box-title-wrap">
            <span class="uf-box-title">过审平台策略 · 模式选择与裂变参数</span>
          </div>
          <div style="display:flex; align-items:center; gap:6px;">
            <span class="uf-count-pill">抖音 · 快手 · 视频号三端引擎</span>
            <button type="button" class="btn btn-xs" id="btnUfOpenExternalLog" title="打开/关闭右侧外挂实时运行日志长窗口">外挂运行日志</button>
          </div>
        </div>

        <div class="uf-right-body">
          <!-- Step 1: Target Platform -->
          <div class="uf-sec">
            <span class="uf-sec-label">1. 选择发布与投流平台（点击自动配齐最优防重方案）</span>
            <div class="uf-pills-row">
              ${targetPlatPillsHtml}
            </div>
            <div class="uf-rec-banner">
              <div>
                <strong>${isUsingRecommended ? "已配优：" : `【${esc(activePlatObj.label)}】推荐：`}</strong>
                <span>${esc(activePlatObj.recTitle)} — ${esc(activePlatObj.hint)}</span>
              </div>
              ${
                !isUsingRecommended
                  ? `<button type="button" class="btn btn-xs btn-soft-blue" id="btnUfApplyRec">一键应用推荐</button>`
                  : `<span class="uf-chip uf-chip-audio">当前最优</span>`
              }
            </div>
          </div>

          <!-- Step 2: 4 Clear Scene Modes (2x2 Grid) -->
          <div class="uf-sec">
            <span class="uf-sec-label">2. 去重与裂变场景（为当前平台首选）</span>
            <div class="uf-mode-grid">
              ${modesHtml}
            </div>
            ${modeSubConfigHtml}
          </div>

          <!-- Step 3: Fission Count, Export Directory & Qianchuan Standard Spec -->
          <div class="uf-sec">
            <span class="uf-sec-label">3. 单片裂变条数与导出规格</span>
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
              <div class="uf-pills-row">
                ${countPillsHtml}
                <span class="uf-pill ${ufState.countMode === "custom" ? "is-active" : ""}" id="pillUfCustomCount">
                  <span>自定义</span>
                  <input
                    type="number"
                    min="1"
                    max="300"
                    id="inpUfCustomCount"
                    class="ctrl-input num-xs"
                    style="height:21px; width:50px;"
                    value="${esc(ufState.customCount)}"
                  />
                  <span>条</span>
                </span>
              </div>
              <label class="chk-label" style="font-size:11.5px; font-weight:600; color:#334155;" title="按批次自动新建子文件夹并导出千川投流核验清单 CSV 与首帧封面">
                <input type="checkbox" id="chkUfBatchSubfolder" ${ufState.batchSubfolder ? "checked" : ""} />
                <span>独立批次目录 + 投流核验清单</span>
              </label>
            </div>
            <div class="uf-dir-row" style="margin-top:2px;">
              <input
                type="text"
                id="inpUfOutputDir"
                class="ctrl-input"
                value="${esc(outDir)}"
                placeholder="outputs\\成片导出"
              />
              <button type="button" class="btn btn-xs" id="btnUfPickDir" style="height:28px;">更改目录</button>
              <button type="button" class="btn btn-xs" id="btnUfOpenDir" style="height:28px;">打开目录</button>
            </div>

            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:7px 10px; border-radius:8px; background:${ufState.qianchuanAutoFit ? "#EFF6FF" : "#F8FAFC"}; border:1px solid ${ufState.qianchuanAutoFit ? "#BFDBFE" : "#E2E8F0"}; flex-wrap:wrap; margin-top:2px;">
              <label class="chk-label" style="font-weight:700; color:#0F172A; font-size:12px;">
                <input type="checkbox" id="chkUfQianchuanAutoFit" ${ufState.qianchuanAutoFit ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                <span>自动适应千川 9:16 标准画幅 (1080×1920 · 30fps · 切黑边 · 补底噪)</span>
              </label>
              ${
                ufState.qianchuanAutoFit && !isLossless
                  ? `<select id="selUfQcFitMode" class="ctrl-select" style="height:25px; font-size:11px;">
                       <option value="blur" ${ufState.qianchuanFitMode !== "cover" ? "selected" : ""}>横/方屏：高斯模糊托底</option>
                       <option value="cover" ${ufState.qianchuanFitMode === "cover" ? "selected" : ""}>横/方屏：居中满屏裁切</option>
                     </select>`
                  : ""
              }
              <label class="chk-label" style="font-size:11.5px; font-weight:700; color:#1D4ED8;" title="裂变完成后自动将全批成片挂载至内置巨量千川上传队列（非标尺寸自动按 1.01× 修复为 1080×1920）">
                <input type="checkbox" id="chkUfAutoPushQc" ${ufState.autoPushQianchuan ? "checked" : ""} />
                <span>完成后自动直推千川素材库</span>
              </label>
            </div>
          </div>

          <!-- Step 4: Beginner-First 4 Scene Effect Presets + Optional Custom Toggle -->
          <div class="uf-sec">
            <div class="uf-sec-hd">
              <span class="uf-sec-label">4. 画面增强与防重套餐（小白直接点选一套即可，无需纠结多项开关）</span>
              ${
                isLossless
                  ? `<span style="font-size:11px; color:#B45309; font-weight:600;">0损秒洗仅改容器哈希，切前3种模式可开启画面套餐</span>`
                  : `<span style="font-size:11px; color:#047857; font-weight:700;">${esc(fxSummaryText)}</span>`
              }
            </div>

            <div class="uf-mode-grid">
              ${fxPresetsHtml}
            </div>

            ${
              faceShieldOn
                ? `<div class="uf-opt-sub">
                     <span style="color:#1E3A8A; font-weight:700;">挡脸样式：</span>
                     <select id="selUfInlineFaceStyle" class="ctrl-select" style="height:25px; font-size:11px; min-width:210px;">
                       <option value="anime" ${sp.face_shield_style === "anime" ? "selected" : ""}>【全挡脸】二次元动漫人物脸 (眨眼+对口型)</option>
                       <option value="avatar" ${(!sp.face_shield_style || sp.face_shield_style === "avatar") ? "selected" : ""}>【全挡脸】卡通萌宠/二次元头套 (歪头跟随)</option>
                       <option value="soft" ${sp.face_shield_style === "soft" ? "selected" : ""}>【全挡脸】强效柔焦磨砂打码 (彻底防识脸)</option>
                       <option value="pixel" ${sp.face_shield_style === "pixel" ? "selected" : ""}>【全挡脸】重度像素马赛克打码 (粗格挡脸)</option>
                       <option value="big_head" ${sp.face_shield_style === "big_head" ? "selected" : ""}>【趣味变形·露脸】夸张2倍大头哈哈镜</option>
                       <option value="crying" ${sp.face_shield_style === "crying" ? "selected" : ""}>【趣味变形·露脸】委屈哭脸动态流泪</option>
                     </select>
                     ${
                       sp.face_shield_style === "anime"
                         ? `<select id="selUfInlineAnimeRole" class="ctrl-select" style="height:25px; font-size:11px; width:132px;" title="选择二次元动态眨眼+说话对口型角色形象">
                              <option value="av_anime_girl" ${sp.face_avatar_id !== "av_anime_boy" ? "selected" : ""}>形象：二次元萌妹脸</option>
                              <option value="av_anime_boy" ${sp.face_avatar_id === "av_anime_boy" ? "selected" : ""}>形象：二次元型男脸</option>
                            </select>`
                         : ""
                     }
                     <span style="color:#475569;">时段：</span>
                     <select id="selUfInlineFaceCoverage" class="ctrl-select" style="height:25px; font-size:11px; min-width:126px;">
                       <option value="full" ${(!sp.face_shield_coverage || sp.face_shield_coverage === "full") ? "selected" : ""}>全程生效 (100%)</option>
                       <option value="first_3s" ${sp.face_shield_coverage === "first_3s" ? "selected" : ""}>仅前 3 秒机审期</option>
                       <option value="first_quarter" ${sp.face_shield_coverage === "first_quarter" ? "selected" : ""}>仅前 1/4 时段</option>
                       <option value="first_third" ${sp.face_shield_coverage === "first_third" ? "selected" : ""}>仅前 1/3 时段</option>
                       <option value="first_half" ${sp.face_shield_coverage === "first_half" ? "selected" : ""}>仅前半程 1/2</option>
                     </select>
                     <button type="button" class="btn btn-xs btn-soft-blue" id="btnUfOpenStickerModal" ${isLossless ? "disabled" : ""}>挑头套 / 贴纸</button>
                   </div>`
                : ""
            }

            ${
              customCoverOn
                ? `<div class="uf-opt-sub">
                     <span style="color:#1E3A8A; font-weight:700;">首图海报：</span>
                     <button type="button" class="btn btn-xs btn-soft-blue" id="btnUfPickCustomCover">${ufState.customCoverPath ? "更换首图海报" : "选择首图海报"}</button>
                     ${ufState.customCoverPath ? `<button type="button" class="btn btn-xs" id="btnUfClearCustomCover">关闭首图</button>` : ""}
                     <select id="selUfCustomCoverFit" class="ctrl-select" style="height:24px; font-size:11px;">
                       <option value="blur" ${ufState.customCoverFit !== "cover" ? "selected" : ""}>非9:16：模糊托底居中 (保完整文字)</option>
                       <option value="cover" ${ufState.customCoverFit === "cover" ? "selected" : ""}>非9:16：满屏居中裁剪 (铺满画面)</option>
                     </select>
                     <span style="font-size:11px; color:${covInfo && !covInfo.is_9_16 ? "#B45309" : "#047857"}; font-weight:600;">
                       ${
                         ufState.customCoverPath
                           ? `已选：${esc(baseName(ufState.customCoverPath))}${covInfo ? ` (${esc(covInfo.notice)})` : ""}`
                           : "请选择一张 JPG/PNG 海报压入第 0 帧（非 9:16 自动防拉伸）"
                       }
                     </span>
                   </div>`
                : ""
            }

            <div style="display:flex; align-items:center; gap:6px;">
              <button
                type="button"
                class="uf-pill ${customCoverOn ? "is-active" : ""}"
                id="btnUfQuickCoverToggle"
                style="height:32px; flex-shrink:0;"
                ${isLossless ? "disabled" : ""}
                title="可选：上传一张自定义高点击封面海报压入视频第 0 帧"
              >
                 ${customCoverOn ? "已开首图压第0帧" : "+ 首图压入第0帧 (选填)"}
              </button>
              <button type="button" class="uf-adv-toggle" id="btnUfToggleEffectsCustom" style="height:32px; flex:1;">
                <span>老手自由增减单项开关（贴纸 / 边框 / 暗纹浓度 / 轻音乐等 8 项）${activeFxPreset === "custom" ? " · 【当前自定义组合】" : ""}</span>
                <span>${ufState.effectsCustomOpen ? "收起单项" : "自定义单项"}</span>
              </button>
              ${
                sp.ambient_sticker_enabled && !faceShieldOn && !ufState.effectsCustomOpen && !isLossless
                  ? `<button type="button" class="btn btn-xs btn-soft-blue" id="btnUfOpenStickerModal" style="height:32px; flex-shrink:0;">挑贴纸</button>`
                  : ""
              }
            </div>

            ${
              ufState.effectsCustomOpen
                ? `<div class="uf-opt-group">
                    <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:11.5px;">
                      <div style="display:flex; align-items:center; gap:14px; flex-wrap:wrap;">
                        <label class="chk-label" style="font-weight:700; color:#0F172A;">
                          <input type="checkbox" id="chkUfRealCameraGps" ${ufState.realCameraGpsEnabled ? "checked" : ""} />
                          <span>真机实拍 GPS + 苹果/佳能机型原子</span>
                        </label>
                        <label class="chk-label" style="font-weight:700; color:#0F172A;">
                          <input type="checkbox" id="chkUfAmbientSticker" ${sp.ambient_sticker_enabled ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                          <span>氛围贴纸智能避脸避字</span>
                        </label>
                        <label class="chk-label" style="font-weight:700; color:#0F172A;">
                          <input type="checkbox" id="chkUfFaceShield" ${sp.face_shield_enabled ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                          <span>剪映级人脸追踪特效 / 挡脸</span>
                        </label>
                      </div>
                      ${
                        sp.ambient_sticker_enabled && !faceShieldOn
                          ? `<button type="button" class="btn btn-xs btn-soft-blue" id="btnUfOpenStickerModal" ${isLossless ? "disabled" : ""}>挑贴纸 / 选头套</button>`
                          : ""
                      }
                    </div>

                    <div style="display:flex; align-items:center; gap:14px; flex-wrap:wrap; font-size:11.5px; border-top:1px dashed #E2E8F0; padding-top:6px;">
                      <label class="chk-label" style="font-weight:600; color:#0F172A;">
                        <input type="checkbox" id="chkUfDynamicBreath" ${ufState.dynamicBreathEnabled ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                        <span>动态微呼吸变焦</span>
                      </label>
                      <label class="chk-label" style="font-weight:600; color:#0F172A;">
                        <input type="checkbox" id="chkUfWaveFeather" ${ufState.waveFeatherFrameEnabled ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                        <span>波浪柔边悬浮框</span>
                      </label>
                      <label class="chk-label" style="font-weight:600; color:#0F172A;">
                        <input type="checkbox" id="chkUfCustomCover" ${customCoverOn ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                        <span>自定义首图压入第0帧</span>
                      </label>
                      <label class="chk-label" style="font-weight:600; color:#0F172A;">
                        <input type="checkbox" id="chkUfAbGhost" ${abGhostOn ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                        <span>AB 安全暗纹层</span>
                      </label>
                      <label class="chk-label" style="font-weight:600; color:#0F172A;">
                        <input type="checkbox" id="chkUfAbBgm" ${abBgmOn ? "checked" : ""} ${isLossless ? "disabled" : ""} />
                        <span>AB 轻音乐混音池</span>
                      </label>
                    </div>

                    ${
                      abGhostOn
                        ? `<div class="uf-opt-sub">
                             <span style="color:#1E3A8A; font-weight:700;">AB 暗纹源：</span>
                             <select id="selUfAbGhostSource" class="ctrl-select" style="height:24px; font-size:11px;">
                               <option value="builtin" ${ufState.abGhostSource !== "folder" ? "selected" : ""}>内置柔焦光斑</option>
                               <option value="folder" ${ufState.abGhostSource === "folder" ? "selected" : ""}>自选B视频目录${ufState.abVideoFolder ? ` (${esc(baseName(ufState.abVideoFolder).slice(0, 10))})` : ""}</option>
                             </select>
                             ${ufState.abGhostSource === "folder" ? `<button type="button" class="btn btn-xs" id="btnUfPickAbVideoDir">选B目录</button>` : ""}
                             <select id="selUfAbGhostAlpha" class="ctrl-select" style="height:24px; font-size:11px;">
                               <option value="0.02" ${Math.abs(ufState.abGhostAlpha - 0.02) < 0.006 ? "selected" : ""}>浓度 2%</option>
                               <option value="0.04" ${Math.abs(ufState.abGhostAlpha - 0.04) < 0.006 ? "selected" : ""}>浓度 4% (推荐)</option>
                               <option value="0.06" ${Math.abs(ufState.abGhostAlpha - 0.06) < 0.006 ? "selected" : ""}>浓度 6%</option>
                               <option value="0.08" ${Math.abs(ufState.abGhostAlpha - 0.08) < 0.006 ? "selected" : ""}>浓度 8%</option>
                             </select>
                           </div>`
                        : ""
                    }

                    ${
                      abBgmOn
                        ? `<div class="uf-opt-sub">
                             <span style="color:#1E3A8A; font-weight:700;">AB 轻音乐：</span>
                             <button type="button" class="btn btn-xs" id="btnUfPickAbBgmDir" title="${esc(ufState.abBgmFolder || "当前使用内置 20 首轻音乐池，点击可切换自定义音乐文件夹")}">
                               ${ufState.abBgmFolder ? `目录:${esc(baseName(ufState.abBgmFolder).slice(0, 10))}` : "内置20首曲库 (点击可换目录)"}
                             </button>
                             ${ufState.abBgmFolder ? `<button type="button" class="btn btn-xs" id="btnUfResetAbBgmDir">恢复内置</button>` : ""}
                             <select id="selUfAbBgmVol" class="ctrl-select" style="height:24px; font-size:11px;">
                               <option value="0.06" ${Math.abs(ufState.abBgmVolume - 0.06) < 0.015 ? "selected" : ""}>音量 6% (过首发推荐)</option>
                               <option value="0.10" ${Math.abs(ufState.abBgmVolume - 0.10) < 0.015 ? "selected" : ""}>音量 10%</option>
                               <option value="0.16" ${Math.abs(ufState.abBgmVolume - 0.16) < 0.015 ? "selected" : ""}>音量 16%</option>
                               <option value="0.24" ${Math.abs(ufState.abBgmVolume - 0.24) < 0.015 ? "selected" : ""}>音量 24%</option>
                             </select>
                           </div>`
                        : ""
                    }
                  </div>`
                : ""
            }
          </div>

          <!-- Step 5: Collapsible Low-Level Matrix / Naming / MOV Master -->
          <div class="uf-sec">
            <button type="button" class="uf-adv-toggle" id="btnUfToggleAdvanced">
              <span>高级参数微调（底层四重暗水印矩阵 · 文件命名规则 · MOV母版 — 默认已按平台配优）</span>
              <span>${ufState.advancedOpen ? "收起" : "展开微调"}</span>
            </button>
            ${
              ufState.advancedOpen
                ? `
                  <div class="uf-matrix-card" style="margin-top:4px; display:flex; flex-direction:column; gap:9px;">
                    <div class="uf-pills-row">
                      <span style="font-size:11.5px; font-weight:700; color:#334155;">封装与命名：</span>
                      <button type="button" class="uf-pill ${ufState.outputFormat === "mp4" ? "is-active" : ""}" data-uf-fmt="mp4">MP4 (全平台通用)</button>
                      <button type="button" class="uf-pill ${ufState.outputFormat === "mov" ? "is-active" : ""}" data-uf-fmt="mov">MOV (剪辑母版)</button>
                      <span style="font-size:11.5px; color:#64748B; margin-left:4px;">前缀</span>
                      <input
                        type="text"
                        id="inpUfPrefix"
                        class="ctrl-input"
                        style="width:96px; height:27px;"
                        value="${esc(ufState.prefix)}"
                        placeholder="素材"
                      />
                    </div>
                    <div class="uf-pills-row">
                      ${namingPillsHtml}
                    </div>
                    <div style="border-top:1px solid #E2E8F0; padding-top:7px;">
                      <div class="uf-sec-hd" style="margin-bottom:5px;">
                        <span class="uf-sec-label">底层 DCT 频域暗水印 / CMOS-PRNU / GOP 四重矩阵</span>
                        <div class="uf-seed-bar">
                          <span class="uf-seed-badge">熵源批次: ${esc(ufState.batchCode)} · 种子 ${esc(ufState.fingerprintSeed)}</span>
                          <button type="button" class="btn btn-xs" id="btnUfRegenSeed">重新生成熵源</button>
                        </div>
                      </div>
                      <div class="uf-matrix-grid">
                        ${matrixChecksHtml}
                      </div>
                    </div>
                  </div>
                `
                : ""
            }
          </div>
        </div>

        <!-- Frozen Sticky Execution Dock (Always visible without scrolling; zero cramped bottom log box) -->
        <div class="uf-sticky-dock" id="ufStickyActionDock">
          ${outputsDrawerHtml}

          ${
            ufState.queuedBatches.length > 0
              ? `
                <div style="padding:6px 10px; border-radius:7px; background:#FFFBEB; border:1px solid #FCD34D; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:11.5px; color:#92400E;">
                  <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                    <strong>排队等待接力 (${ufState.queuedBatches.length} 批)：</strong>
                    ${ufState.queuedBatches.map((qb) => `
                      <span style="display:inline-flex; align-items:center; gap:4px; padding:1px 7px; border-radius:5px; background:#FEF3C7; border:1px solid #F59E0B; font-weight:700;">
                        批次 #${qb.seq} (${qb.materialCount}原片 / ${qb.expectedTotal}条)
                        <button type="button" data-uf-cancel-qbatch="${esc(qb.batchId)}" title="取消该排队批次" style="border:none; background:transparent; color:#B45309; font-weight:800; cursor:pointer; padding:0 2px;">×</button>
                      </span>
                    `).join("")}
                  </div>
                  <span style="color:#B45309;">当前批次完成后自动顺序接力，绝不覆盖旧任务</span>
                </div>
              `
              : ""
          }

          ${
            ufState.running || (ufState.inlineLogOpen && ufState.logs && ufState.logs.length > 0)
              ? `
                <div style="padding:7px 10px; border-radius:7px; background:#EFF6FF; border:1px solid #93C5FD; display:flex; flex-direction:column; gap:6px;">
                  ${
                    ufState.running
                      ? `
                        <div style="display:flex; align-items:center; justify-content:space-between; font-size:11.5px; color:#1E3A8A; font-weight:700;">
                          <span id="ufConsoleLiveText" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(ufState.consoleText)}</span>
                          <span id="ufTelemetryPct" style="font-variant-numeric:tabular-nums;">${Math.round(Number(ufState.consolePercent || 0))}%</span>
                        </div>
                        <div style="height:6px; width:100%; border-radius:999px; background:#DBEAFE; overflow:hidden;">
                          <div id="ufTelemetryFill" style="height:100%; width:${Math.max(4, Math.min(100, Number(ufState.consolePercent || 0)))}%; background:linear-gradient(90deg, #2563EB, #10B981); transition:width 0.22s ease;"></div>
                        </div>
                      `
                      : ""
                  }
                  <div style="display:flex; align-items:center; justify-content:space-between; font-size:11px; color:#334155;">
                    <span><strong>实时执行日志</strong> (<span id="ufInlineLogCount">${(ufState.logs && ufState.logs.length) || 0} 条</span>)</span>
                    <div style="display:inline-flex; align-items:center; gap:6px;">
                      <button type="button" class="btn btn-xs btn-ghost" id="btnUfToggleInlineLog" style="height:20px; font-size:11px; padding:0 6px;">${ufState.inlineLogOpen ? "收起日志" : "展开日志"}</button>
                      <button type="button" class="btn btn-xs btn-ghost" id="btnUfClearInlineLog" style="height:20px; font-size:11px; padding:0 6px;">清空</button>
                    </div>
                  </div>
                  ${
                    ufState.inlineLogOpen
                      ? `<div id="ufInlineLiveLogStream" style="max-height:112px; min-height:66px; overflow-y:auto; padding:6px 8px; border-radius:6px; background:#0B1120; color:#E2E8F0; font-family:Consolas,'Cascadia Mono','Microsoft YaHei',monospace; font-size:11px;">${formatInlineLogItemsHtml()}</div>`
                      : ""
                  }
                </div>
              `
              : ""
          }

          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:11.5px; color:#334155;">
            <div style="display:flex; align-items:center; gap:6px; min-width:0; flex:1;">
              <span class="dot ${ufState.running ? "dot-blue" : ufState.outputs.length ? "dot-green" : ""}"></span>
              <span id="ufDockSummaryLine" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
                ${
                  ufState.outputs.length && !ufState.running
                    ? esc(ufState.consoleText)
                    : `已选 ${checkedCount} 条原片 × 1改${perVideo} · 启动后自动同步展示实时执行日志`
                }
              </span>
            </div>
            <div style="display:flex; align-items:center; gap:5px; flex-shrink:0; flex-wrap:wrap;">
              ${
                ufState.outputs.length
                  ? `<button type="button" class="btn btn-xs" style="border-color:#059669; background:#059669; color:#FFFFFF; font-weight:800;" id="btnUfDockOpenFolder" title="直接打开本批裂变成片导出文件夹">打开文件夹</button>
                     <button type="button" class="btn btn-xs ${ufState.drawerOpen ? "btn-soft-blue" : ""}" id="btnUfToggleOutputs">成片核验 (${ufState.outputs.length}) ${ufState.drawerOpen ? "" : ""}</button>
                     <button type="button" class="btn btn-xs btn-soft-blue" id="btnUfPushOutputsToQianchuan" title="将本批全部去重裂变成片一键挂载推送到内置巨量千川视频库">批量推千川</button>
                     <button type="button" class="btn btn-xs" id="btnUfSendOutputsToQc" title="将本批全部裂变成片一键送入千川素材体检工作台">批量体检</button>
                     <button type="button" class="btn btn-xs" id="btnUfExportManifestCsv" title="导出本批次千川投流核验清单 CSV">核验表</button>`
                  : ""
              }
              <button type="button" class="btn btn-xs" id="btnUfDockSideLog" title="打开/关闭右侧外挂实时运行日志长窗口">运行日志</button>
            </div>
          </div>

          <div style="display:flex; align-items:center; gap:8px;">
            <button
              type="button"
              class="btn btn-soft-blue"
              id="btnUfPreview6s"
              style="height:40px; padding:0 13px; font-weight:700; flex-shrink:0;"
              title="极速截取首条已勾选视频前 6 秒，真实渲染当前挡脸/贴纸/千川9:16/去重参数并弹窗试看，无需等全片跑完"
              ${ufState.running || ufState.previewing6s ? "disabled" : ""}
            >
              ${ufState.previewing6s ? "正在出6秒样片..." : "生成 6 秒试看"}
            </button>
            <button
              type="button"
              class="uf-giant-btn"
              id="btnUfRunFission"
              style="flex:1;"
              ${ufState.previewing6s ? "disabled" : ""}
              title="${ufState.running ? "当前批次正在后台运行，点击可将新勾选的素材加入排队队列自动接力，绝不打断或顶掉当前任务！" : "启动一刀不剪批量去重裂变"}"
            >
              ${
                ufState.running
                  ? `加入裂变排队队列 (批次 #${(ufState.activeBatch && ufState.activeBatch.seq) || 1} 运行中 ${Math.round(Number(ufState.consolePercent || 0))}%${ufState.queuedBatches.length ? ` · 已排 ${ufState.queuedBatches.length} 批` : ""} · 新增 ${expectedTotal} 条)`
                  : `开始批量去重裂变 (预计产出 ${expectedTotal} 条)`
              }
            </button>
            ${
              ufState.running && ufState.activeJobId
                ? `<button type="button" class="btn btn-danger-ghost" id="btnUfStopFission" style="height:40px; padding:0 14px; font-weight:700; flex-shrink:0;">停止</button>`
                : ""
            }
          </div>
        </div>
      </section>
    `;
  }

  function render() {
    const host = document.getElementById("uncutFissionMountHost");
    if (!host) return;
    ensureScopedStyles();
    bindHostEvents(host);
    const SJ = window.GuaShenjiTools || null;
    if (SJ && SJ.ensureShenjiStyles) SJ.ensureShenjiStyles();
    const subTab = (SJ && SJ.state && SJ.state.uncutSubTab) || "fission";

    const topToolsBarHtml = `
      <div class="sj-subbar" style="margin-bottom:8px;">
        <div class="sj-subtabs">
          <button type="button" class="sj-subtab ${subTab === "fission" ? "is-active" : ""}" data-uf-subtab="fission">
             一刀不剪 · 1改N批量去重裂变
          </button>
          <button type="button" class="sj-subtab ${subTab === "watermark_box" ? "is-active" : ""}" data-uf-subtab="watermark_box">
             可视化多框去水印 (擦台标/角标/字幕)
          </button>
          <button type="button" class="sj-subtab ${subTab === "material_qc" ? "is-active" : ""}" data-uf-subtab="material_qc">
             千川投流素材体检 (黑帧/定格/静音/清晰度)
          </button>
          <button type="button" class="sj-subtab ${subTab === "video_frames" ? "is-active" : ""}" data-uf-subtab="video_frames">
             爆款视频抽图 (去水印字幕 · 转图文/商品卡)
          </button>
        </div>
        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
          <button type="button" class="btn btn-xs btn-soft-blue" id="btnUfTopPushQianchuan" title="将最新产出的去重裂变成片一键推送到内置巨量千川视频库">推送成片到千川库</button>
          <button type="button" class="btn btn-xs" id="btnUfTopCleanQianchuan" title="打开内置巨量千川「废片扫描清理管家」（一键勾选低效/搬运/0消耗素材）">千川库废片清理</button>
        </div>
      </div>
    `;

    if (subTab !== "fission" && SJ) {
      host.innerHTML = `
        <div style="display:flex; flex-direction:column; height:100%; min-height:0;">
          ${topToolsBarHtml}
          <div style="flex:1; min-height:0;">
            ${
              subTab === "watermark_box"
                ? SJ.renderBoxWatermarkToolHtml()
                : subTab === "video_frames" && typeof SJ.renderVideoFramesToolHtml === "function"
                ? SJ.renderVideoFramesToolHtml()
                : SJ.renderMaterialQcToolHtml()
            }
          </div>
        </div>
      `;
      SJ.bindUncutSubToolsEvents(host, render);
      return;
    }

    const prevRightBody = host.querySelector("#ufRightConfigBox .uf-right-body");
    const prevRightScroll = prevRightBody ? prevRightBody.scrollTop : 0;
    const prevLeftList = host.querySelector("#ufMaterialDropZone");
    const prevLeftScroll = prevLeftList ? prevLeftList.scrollTop : 0;

    host.innerHTML = `
      <div style="display:flex; flex-direction:column; height:100%; min-height:0;">
        ${topToolsBarHtml}
        <div class="uf-workspace" style="flex:1; min-height:0;">
          ${renderLeftColumnHtml()}
          ${renderRightColumnHtml()}
        </div>
      </div>
    `;
    const nextRightBody = host.querySelector("#ufRightConfigBox .uf-right-body");
    if (nextRightBody && prevRightScroll > 0) nextRightBody.scrollTop = prevRightScroll;
    const nextLeftList = host.querySelector("#ufMaterialDropZone");
    if (nextLeftList && prevLeftScroll > 0) nextLeftList.scrollTop = prevLeftScroll;
    if (ufState.scrollOutputsTopPending) {
      ufState.scrollOutputsTopPending = false;
      const outScroll = document.getElementById("ufOutListScroll");
      if (outScroll) outScroll.scrollTop = 0;
    }
  }

  /* ==================== Event Delegation & Drag-Drop ==================== */
  function extractDroppedPathsAndUrls(dt) {
    const localPaths = [];
    const urls = [];
    if (!dt) return { localPaths, urls };

    if (dt.files && dt.files.length) {
      for (let i = 0; i < dt.files.length; i++) {
        const f = dt.files[i];
        const fp = String(f.path || "").trim();
        if (fp) localPaths.push(fp);
      }
    }
    const uriList = String(dt.getData("text/uri-list") || dt.getData("text/plain") || "").trim();
    if (uriList && !localPaths.length) {
      uriList
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter((s) => s && !s.startsWith("#"))
        .forEach((line) => {
          if (/^file:\/\//i.test(line)) {
            let p = decodeURIComponent(line.replace(/^file:\/\/\/?/i, ""));
            if (/^[A-Za-z]:/.test(p)) p = p.replace(/\//g, "\\");
            else p = "/" + p;
            localPaths.push(p);
          } else if (/^https?:\/\//i.test(line)) {
            urls.push(line);
          } else if (/^[A-Za-z]:[\\/]/.test(line)) {
            localPaths.push(line);
          }
        });
    }
    return { localPaths, urls };
  }

  function bindHostEvents(host) {
    if (host.__ufBound) return;
    host.__ufBound = true;

    host.addEventListener("click", async (e) => {
      if (e.target.closest("#btnUfAddVideos")) {
        await handlePickVideos();
        return;
      }
      if (e.target.closest("#btnUfAddFolder")) {
        await handlePickFolder();
        return;
      }
      if (e.target.closest("#btnUfOpenLinkModal")) {
        openLinkDownloadModal();
        return;
      }
      if (e.target.closest("#btnUfImportTxtQuick")) {
        const txtData = await pickAndReadLinksTxt();
        if (txtData && txtData.raw_text) {
          openLinkDownloadModal(txtData.raw_text);
          showToast(`已读取 ${txtData.filename}（共识别 ${txtData.recognized_count} 条链接/作品编号）`);
        }
        return;
      }
      if (e.target.closest("#btnUfPreview6s")) {
        await handlePreviewFission6s();
        return;
      }
      if (e.target.closest("#btnUfImportRadar")) {
        await openPickFromRadarModal();
        return;
      }
      if (e.target.closest("#btnUfClearMaterials")) {
        await clearAllMaterials();
        return;
      }
      if (e.target.closest("#btnUfRemoveSelected")) {
        await removeSelectedMaterials();
        return;
      }
      if (e.target.closest("#btnUfCleanCache")) {
        await handleCleanCache();
        return;
      }
      if (e.target.closest("#btnUfClearLogs")) {
        await handleClearLogs();
        return;
      }
      if (e.target.closest("#btnUfOpenLogFile")) {
        if (ufState.logFilePath) await revealLocalFile(ufState.logFilePath);
        return;
      }
      if (e.target.closest("#btnUfSendOutputsToQc")) {
        await sendOutputsToMaterialQc();
        return;
      }
      if (e.target.closest("#btnUfPushOutputsToQianchuan") || e.target.closest("#btnUfTopPushQianchuan")) {
        const outPaths = ufState.outputs.map((o) => o && o.output_path).filter(Boolean);
        if (window.GuaShenjiTools && window.GuaShenjiTools.pushVideosToQianchuan) {
          await window.GuaShenjiTools.pushVideosToQianchuan(outPaths);
        }
        return;
      }
      if (e.target.closest("#btnUfTopCleanQianchuan")) {
        if (window.GuaShenjiTools && window.GuaShenjiTools.openQianchuanWasteCleaner) {
          await window.GuaShenjiTools.openQianchuanWasteCleaner();
        }
        return;
      }
      if (e.target.closest("#btnUfExportManifestCsv")) {
        await exportCurrentManifestCsv();
        return;
      }
      if (e.target.closest("#btnUfOpenExternalLog") || e.target.closest("#btnUfDockSideLog")) {
        const G = getG();
        if (G && typeof G.toggleLogWindow === "function") G.toggleLogWindow("toggle");
        return;
      }
      if (e.target.closest("#btnUfToggleOutputs")) {
        ufState.drawerOpen = !ufState.drawerOpen;
        if (ufState.drawerOpen) ufState.scrollOutputsTopPending = true;
        render();
        return;
      }
      if (
        e.target.closest("#btnUfDrawerOpenFolder") ||
        e.target.closest("#btnUfDrawerPathChip") ||
        e.target.closest("#btnUfDockOpenFolder")
      ) {
        await handleOpenOutputDir(true);
        return;
      }
      if (e.target.closest("#btnUfDrawerViewFirst")) {
        const firstOut = ufState.outputs && ufState.outputs[0];
        if (firstOut) await openVideoPreviewModal(firstOut);
        return;
      }
      const fxPresetBtn = e.target.closest("[data-uf-fx-preset]");
      if (fxPresetBtn) {
        if (ufState.mode === "lossless_scrub") return;
        applyEffectsPreset(fxPresetBtn.dataset.ufFxPreset || "clean_gps");
        render();
        return;
      }
      if (e.target.closest("#btnUfToggleInlineLog")) {
        ufState.inlineLogOpen = !ufState.inlineLogOpen;
        render();
        updateInlineLogDomInPlace();
        return;
      }
      if (e.target.closest("#btnUfClearInlineLog")) {
        await handleClearLogs();
        return;
      }
      if (e.target.closest("#btnUfToggleEffectsCustom")) {
        ufState.effectsCustomOpen = !ufState.effectsCustomOpen;
        render();
        return;
      }
      if (e.target.closest("#btnUfQuickCoverToggle")) {
        if (ufState.mode === "lossless_scrub") return;
        if (!ufState.customCoverEnabled) {
          ufState.customCoverEnabled = true;
          saveLocalPrefs();
          render();
          if (!ufState.customCoverPath) {
            await handlePickCustomCover();
          }
        } else {
          ufState.customCoverEnabled = false;
          saveLocalPrefs();
          render();
        }
        return;
      }
      const dtabBtn = e.target.closest("[data-uf-dtab]");
      if (dtabBtn) {
        ufState.drawerTab = dtabBtn.dataset.ufDtab === "outputs" ? "outputs" : "logs";
        ufState.drawerOpen = true;
        render();
        return;
      }
      const tplatBtn = e.target.closest("[data-uf-target-plat]");
      if (tplatBtn) {
        applyPlatformRecommendation(tplatBtn.dataset.ufTargetPlat || "all_three", false);
        render();
        return;
      }
      if (e.target.closest("#btnUfApplyRec")) {
        applyPlatformRecommendation(ufState.targetPlatform || "all_three", false);
        render();
        return;
      }
      if (e.target.closest("#btnUfToggleAdvanced")) {
        ufState.advancedOpen = !ufState.advancedOpen;
        render();
        return;
      }

      // Mode selection
      const modeBtn = e.target.closest("[data-uf-mode]");
      if (modeBtn) {
        ufState.mode = modeBtn.dataset.ufMode || "enhanced";
        saveLocalPrefs();
        render();
        return;
      }

      // V3 Strength sub-pill
      const v3Btn = e.target.closest("[data-uf-v3]");
      if (v3Btn) {
        ufState.v3Strength = v3Btn.dataset.ufV3 || "standard";
        saveLocalPrefs();
        render();
        return;
      }

      // Fission count presets
      const cntBtn = e.target.closest("[data-uf-count]");
      if (cntBtn) {
        ufState.countMode = "preset";
        ufState.fissionCount = Math.max(1, Number(cntBtn.dataset.ufCount || 1));
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.closest("#pillUfCustomCount")) {
        if (ufState.countMode !== "custom") {
          ufState.countMode = "custom";
          saveLocalPrefs();
          render();
          const inp = document.getElementById("inpUfCustomCount");
          if (inp) inp.focus();
        }
        return;
      }

      // Format pills
      const fmtBtn = e.target.closest("[data-uf-fmt]");
      if (fmtBtn) {
        ufState.outputFormat = fmtBtn.dataset.ufFmt === "mov" ? "mov" : "mp4";
        saveLocalPrefs();
        render();
        return;
      }

      // Naming rule pills
      const nameBtn = e.target.closest("[data-uf-naming]");
      if (nameBtn) {
        ufState.namingRule = nameBtn.dataset.ufNaming || "spec_number";
        saveLocalPrefs();
        render();
        return;
      }

      // Regenerate fingerprint seed
      if (e.target.closest("#btnUfRegenSeed")) {
        regenerateFingerprint();
        return;
      }

      // Output directory controls
      if (e.target.closest("#btnUfPickDir")) {
        await handleChangeOutputDir();
        return;
      }
      if (e.target.closest("#btnUfOpenDir")) {
        await handleOpenOutputDir();
        return;
      }

      // Primary Run Fission button & Stop button
      if (e.target.closest("#btnUfRunFission")) {
        await handleStartBatchFission();
        return;
      }
      if (e.target.closest("#btnUfStopFission")) {
        const G = getG();
        const curJobId = ufState.activeJobId;
        const droppedQueued = ufState.queuedBatches.length;
        ufState.queuedBatches = [];
        ufState.activeBatch = null;
        ufState.activeJobId = "";
        ufState.submittedMatIds.clear();
        stopJobWatcher();
        ufState.running = false;
        if (G && curJobId) {
          await G.rpc("job_cancel", { job_id: curJobId }, { silent: true }).catch(() => {});
        }
        ufState.consoleText = droppedQueued
          ? `已手动停止当前任务并清空 ${droppedQueued} 个排队批次（已完成历史成片保留）`
          : "已手动停止当前批量去重裂变任务";
        showToast(ufState.consoleText);
        render();
        return;
      }

      if (e.target.closest("#btnUfClearCompletedBatches")) {
        ufState.completedBatches = [];
        ufState.outputs = [];
        ufState.drawerOpen = false;
        render();
        showToast("已清空已完成成片展示记录（本地磁盘成片文件保留）");
        return;
      }
      const cancelQBtn = e.target.closest("[data-uf-cancel-qbatch]");
      if (cancelQBtn) {
        const qid = cancelQBtn.dataset.ufCancelQbatch;
        ufState.queuedBatches = ufState.queuedBatches.filter((x) => x.batchId !== qid);
        render();
        showToast("已取消该排队批次");
        return;
      }
      const openBatchDirBtn = e.target.closest("[data-uf-open-batch-dir]");
      if (openBatchDirBtn) {
        const bid = openBatchDirBtn.dataset.ufOpenBatchDir;
        const hitB = ufState.completedBatches.find((x) => x.batchId === bid);
        if (hitB && hitB.outDir) {
          const G = getG();
          if (G) await G.rpc("open_folder", { path: hitB.outDir }, { silent: true }).catch(() => {});
        }
        return;
      }
      const pushBatchQcBtn = e.target.closest("[data-uf-push-batch-qc]");
      if (pushBatchQcBtn) {
        const bid = pushBatchQcBtn.dataset.ufPushBatchQc;
        const hitB = ufState.completedBatches.find((x) => x.batchId === bid);
        const paths = ((hitB && hitB.outputs) || []).map((o) => o && o.output_path).filter(Boolean);
        if (paths.length && window.GuaShenjiTools && window.GuaShenjiTools.pushVideosToQianchuan) {
          await window.GuaShenjiTools.pushVideosToQianchuan(paths);
        }
        return;
      }
      const delBatchBtn = e.target.closest("[data-uf-del-batch]");
      if (delBatchBtn) {
        const bid = delBatchBtn.dataset.ufDelBatch;
        ufState.completedBatches = ufState.completedBatches.filter((x) => x.batchId !== bid);
        rebuildFlattenedOutputs();
        render();
        return;
      }

      // Toggle output drawer
      if (e.target.closest("#btnUfToggleDrawer")) {
        ufState.drawerOpen = !ufState.drawerOpen;
        render();
        return;
      }

      const subTabBtn = e.target.closest("[data-uf-subtab]");
      if (subTabBtn && window.GuaShenjiTools) {
        window.GuaShenjiTools.state.uncutSubTab = subTabBtn.dataset.ufSubtab;
        render();
        return;
      }

      if (e.target.closest("#btnUfOpenStickerModal") && window.GuaShenjiTools) {
        await window.GuaShenjiTools.openUncutStickerShieldConfigModal(() => {
          saveLocalPrefs();
          render();
        });
        return;
      }
      if (e.target.closest("#btnUfPickCustomCover")) {
        await handlePickCustomCover();
        return;
      }
      if (e.target.closest("#btnUfClearCustomCover")) {
        ufState.customCoverPath = "";
        ufState.customCoverInfo = null;
        ufState.customCoverEnabled = false;
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.closest("#btnUfPickAbVideoDir")) {
        await handlePickAbVideoFolder();
        return;
      }
      if (e.target.closest("#btnUfPickAbBgmDir")) {
        await handlePickAbBgmFolder();
        return;
      }
      if (e.target.closest("#btnUfResetAbBgmDir")) {
        ufState.abBgmFolder = "";
        saveLocalPrefs();
        render();
        showToast("已恢复使用内置 20 首轻音乐池");
        return;
      }

      // Material & output item actions
      const actEl = e.target.closest("[data-uf-act]");
      if (actEl) {
        const act = actEl.dataset.ufAct;
        const id = actEl.dataset.id;
        if (act === "preview-mat") {
          const mat = ufState.materials.find((x) => x.id === id);
          if (mat) await openVideoPreviewModal(mat);
        } else if (act === "mat-to-wm") {
          await sendMaterialToWatermarkById(id);
        } else if (act === "remove-mat") {
          await removeMaterialById(id);
        } else if (act === "preview-out") {
          const out = ufState.outputs.find((x) => x.id === id);
          if (out) await openVideoPreviewModal(out);
        } else if (act === "out-push-qianchuan") {
          const out = ufState.outputs.find((x) => x.id === id);
          if (out && out.output_path && window.GuaShenjiTools && window.GuaShenjiTools.pushVideosToQianchuan) {
            await window.GuaShenjiTools.pushVideosToQianchuan([out.output_path]);
          }
        } else if (act === "out-to-qc") {
          const out = ufState.outputs.find((x) => x.id === id);
          if (out && out.output_path && window.GuaShenjiTools && window.GuaShenjiTools.openVideosInMaterialQc) {
            await window.GuaShenjiTools.openVideosInMaterialQc([out.output_path], true);
          }
        } else if (act === "out-to-clone") {
          const out = ufState.outputs.find((x) => x.id === id);
          if (out) await sendOutputToClone(out);
        } else if (act === "reveal-out") {
          const out = ufState.outputs.find((x) => x.id === id);
          if (out && out.output_path) await revealLocalFile(out.output_path);
        }
      }
    });

    host.addEventListener("input", (e) => {
      if (e.target.id === "txtUfHook3sLines") {
        ufState.hookTextsRaw = e.target.value;
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "inpUfCustomCount") {
        ufState.countMode = "custom";
        const val = Math.max(1, Math.min(300, Math.round(Number(e.target.value || 1))));
        ufState.customCount = val;
        saveLocalPrefs();
        updateSummaryDomInPlace();
        return;
      }
      if (e.target.id === "inpUfPrefix") {
        ufState.prefix = e.target.value;
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "inpUfOutputDir") {
        ufState.outputDir = e.target.value;
        saveLocalPrefs();
      }
    });

    host.addEventListener("change", (e) => {
      if (e.target.id === "chkUfAmbientSticker" && window.GuaShenjiTools) {
        window.GuaShenjiTools.state.uncutStickerPrefs.ambient_sticker_enabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "chkUfFaceShield" && window.GuaShenjiTools) {
        window.GuaShenjiTools.state.uncutStickerPrefs.face_shield_enabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "selUfInlineFaceStyle" && window.GuaShenjiTools) {
        window.GuaShenjiTools.state.uncutStickerPrefs.face_shield_style = e.target.value || "avatar";
        window.GuaShenjiTools.state.uncutStickerPrefs.face_shield_enabled = true;
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "selUfInlineAnimeRole" && window.GuaShenjiTools) {
        window.GuaShenjiTools.state.uncutStickerPrefs.face_avatar_id = e.target.value === "av_anime_boy" ? "av_anime_boy" : "av_anime_girl";
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "selUfInlineFaceCoverage" && window.GuaShenjiTools) {
        window.GuaShenjiTools.state.uncutStickerPrefs.face_shield_coverage = e.target.value || "full";
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "chkUfRealCameraGps") {
        ufState.realCameraGpsEnabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "chkUfDynamicBreath") {
        ufState.dynamicBreathEnabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "chkUfWaveFeather") {
        ufState.waveFeatherFrameEnabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "chkUfCustomCover") {
        ufState.customCoverEnabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "selUfCustomCoverFit") {
        ufState.customCoverFit = e.target.value === "cover" ? "cover" : "blur";
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "chkUfAbGhost") {
        ufState.abGhostEnabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "selUfAbGhostSource") {
        ufState.abGhostSource = e.target.value === "folder" ? "folder" : "builtin";
        saveLocalPrefs();
        if (ufState.abGhostSource === "folder" && !ufState.abVideoFolder) {
          handlePickAbVideoFolder();
          return;
        }
        render();
        return;
      }
      if (e.target.id === "selUfAbGhostAlpha") {
        ufState.abGhostAlpha = Math.max(0.015, Math.min(0.12, Number(e.target.value) || 0.04));
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "chkUfAbBgm") {
        ufState.abBgmEnabled = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        return;
      }
      if (e.target.id === "selUfAbBgmVol") {
        ufState.abBgmVolume = Math.max(0.02, Math.min(0.45, Number(e.target.value) || 0.10));
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "chkUfQianchuanAutoFit") {
        ufState.qianchuanAutoFit = Boolean(e.target.checked);
        saveLocalPrefs();
        render();
        showToast(ufState.qianchuanAutoFit ? "已开启千川 9:16 标准画幅自适应 (1080×1920 · 30fps)" : "已关闭千川画幅自适应（将按源片原始尺寸输出）");
        return;
      }
      if (e.target.id === "selUfQcFitMode") {
        ufState.qianchuanFitMode = e.target.value === "cover" ? "cover" : "blur";
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "chkUfBatchSubfolder") {
        ufState.batchSubfolder = Boolean(e.target.checked);
        saveLocalPrefs();
        return;
      }
      if (e.target.id === "chkUfAutoPushQc") {
        ufState.autoPushQianchuan = Boolean(e.target.checked);
        saveLocalPrefs();
        showToast(ufState.autoPushQianchuan ? "已开启：裂变完成后自动推送成片至巨量千川素材库" : "已关闭裂变完成后自动推送千川");
        return;
      }
      if (e.target.id === "chkUfSelectAll") {
        const on = Boolean(e.target.checked);
        ufState.materials.forEach((m) => {
          if (on) ufState.selectedIds.add(m.id);
          else ufState.selectedIds.delete(m.id);
        });
        render();
        return;
      }
      if (e.target.classList.contains("uf-mat-chk")) {
        const id = e.target.dataset.id;
        if (id) {
          if (e.target.checked) ufState.selectedIds.add(id);
          else ufState.selectedIds.delete(id);
          const card = e.target.closest(".uf-mat-card");
          if (card) card.classList.toggle("is-selected", Boolean(e.target.checked));
          const allChk = document.getElementById("chkUfSelectAll");
          if (allChk) {
            allChk.checked =
              ufState.materials.length > 0 &&
              ufState.materials.every((m) => ufState.selectedIds.has(m.id));
          }
          updateSummaryDomInPlace();
        }
        return;
      }
      if (e.target.classList.contains("uf-matrix-chk")) {
        const key = e.target.dataset.key;
        if (key && Object.prototype.hasOwnProperty.call(ufState.matrix, key)) {
          ufState.matrix[key] = Boolean(e.target.checked);
          saveLocalPrefs();
        }
      }
    });

    // Drag & drop local video files onto Left Column
    host.addEventListener("dragover", (e) => {
      if (!e.target.closest("#ufLeftMaterialBox")) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
      const zone = document.getElementById("ufMaterialDropZone");
      if (zone && !zone.classList.contains("is-dragover")) {
        zone.classList.add("is-dragover");
      }
    });

    host.addEventListener("dragleave", (e) => {
      const zone = document.getElementById("ufMaterialDropZone");
      if (!zone) return;
      const rel = e.relatedTarget;
      if (!rel || !zone.contains(rel)) {
        zone.classList.remove("is-dragover");
      }
    });

    host.addEventListener("drop", async (e) => {
      if (!e.target.closest("#ufLeftMaterialBox")) return;
      e.preventDefault();
      ufState.dragActive = false;
      const zone = document.getElementById("ufMaterialDropZone");
      if (zone) zone.classList.remove("is-dragover");

      const { localPaths, urls } = extractDroppedPathsAndUrls(e.dataTransfer);
      if (localPaths.length) {
        await addMaterialsByPaths(localPaths, "");
      } else if (urls.length) {
        const res = await rpcTry(
          ["uncut_parse_and_download_links"],
          { raw_text: urls.join("\n"), links: urls, urls },
          { silent: false }
        );
        if (res.ok && res.data) {
          mergeMaterials(res.data.added_items || res.data.materials || res.data.items || [], true, false);
          render();
        }
      } else {
        showToast("当前宿主未传入文件绝对路径，请点击「+ 添加视频」选择文件", true);
      }
    });
  }

  /* ==================== Backend Live Events ==================== */
  function bindBackendEvents() {
    const G = getG();
    if (!G || typeof G.onEvent !== "function" || ufState._eventsBound) return;
    ufState._eventsBound = true;

    G.onEvent((typeOrEvt, maybeData) => {
      const type = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
      const data = typeof typeOrEvt === "string" ? maybeData : (typeOrEvt && (typeOrEvt.data || typeOrEvt)) || {};
      if (!data || typeof data !== "object") return;

      if (type === "native_files_dropped") {
        const mb = document.getElementById("modalBackdrop");
        if (mb && !mb.hidden) return;
        const panel = document.getElementById("panel-uncut_fission");
        const isActivePanel = Boolean(panel && panel.classList.contains("is-active"));
        const dropped = (Array.isArray(data.paths) ? data.paths : []).map((p) => String(p || "").trim()).filter(Boolean);
        if (isActivePanel && dropped.length) {
          const txtFiles = dropped.filter((p) => /\.txt$/i.test(p));
          const nonTxt = dropped.filter((p) => !/\.txt$/i.test(p));
          if (txtFiles.length) {
            (async () => {
              const chunks = [];
              let totalCnt = 0;
              for (const tf of txtFiles) {
                const r = await rpcTry(["uncut_read_links_txt"], { path: tf }, { silent: false });
                const rTxt = r.ok && r.data && (r.data.raw_text || r.data.text);
                if (rTxt) {
                  chunks.push(rTxt);
                  totalCnt += Number(r.data.recognized_count ?? r.data.count ?? 0);
                }
              }
              if (chunks.length) {
                openLinkDownloadModal(chunks.join("\n"));
                showToast(`已拖入 TXT 列表并识别 ${Math.min(500, totalCnt)} 条有效链接/编号`);
              }
            })();
          }
          if (nonTxt.length) {
            const subTab =
              (window.GuaShenjiTools && window.GuaShenjiTools.state && window.GuaShenjiTools.state.uncutSubTab) ||
              "fission";
            const vidOnly = nonTxt.filter((p) => /\.(mp4|mov|mkv|avi|webm|m4v)$/i.test(p));
            if (subTab === "video_frames" && vidOnly.length && window.GuaShenjiTools && window.GuaShenjiTools.openVideosInVideoFrames) {
              window.GuaShenjiTools.openVideosInVideoFrames(vidOnly);
            } else if (subTab === "watermark_box" && vidOnly.length && window.GuaShenjiTools && window.GuaShenjiTools.openVideosInWatermarkBox) {
              window.GuaShenjiTools.openVideosInWatermarkBox(vidOnly);
            } else if (subTab === "material_qc" && vidOnly.length && window.GuaShenjiTools && window.GuaShenjiTools.openVideosInMaterialQc) {
              window.GuaShenjiTools.openVideosInMaterialQc(vidOnly, true);
            } else {
              addMaterialsByPaths(nonTxt, "");
            }
          }
        }
        return;
      }

      if (type === "uncut_materials_updated" && Array.isArray(data.materials || data.items)) {
        mergeMaterials(data.materials || data.items, true, true);
        render();
        return;
      }

      if (type === "uncut_completed" || type === "uncut_fission_completed") {
        handleJobCompleted(data);
        return;
      }

      if (type === "telemetry_log" && data && data.message) {
        if (!Array.isArray(ufState.logs)) ufState.logs = [];
        ufState.logs.push(data);
        if (ufState.logs.length > 200) {
          ufState.logs = ufState.logs.slice(-200);
        }
        if (document.getElementById("ufInlineLiveLogStream")) {
          updateInlineLogDomInPlace();
        } else if (ufState.inlineLogOpen && document.querySelector("#panel-uncut_fission.is-active")) {
          render();
          updateInlineLogDomInPlace();
        }
        return;
      }
      if (type === "telemetry_logs_cleared") {
        ufState.logs = [];
        updateInlineLogDomInPlace();
        return;
      }

      if (type === "progress" || type === "job" || type === "job_progress" || type === "job_updated") {
        const jid = String(data.job_id || data.id || "");
        const kind = String(data.kind || "");
        const isOurJob =
          (jid && jid === ufState.activeJobId) ||
          kind === "uncut_fission" ||
          kind === "uncut_run_fission";
        if (!isOurJob) return;

        if (data.phase || data.message || data.percent !== undefined || data.progress !== undefined) {
          if (data.phase || data.message) ufState.consoleText = String(data.phase || data.message);
          ufState.consolePercent = Number(data.percent ?? data.progress ?? ufState.consolePercent);
          updateConsoleDomInPlace();
        }
        if (
          data.status === "completed" ||
          data.status === "done" ||
          data.status === "failed" ||
          data.status === "cancelled"
        ) {
          handleJobCompleted(data);
        }
      }
    });
  }

  /* ==================== Lifecycle & Public Export ==================== */
  function init() {
    loadLocalPrefs();
    ensureScopedStyles();
    bindBackendEvents();
    const host = document.getElementById("uncutFissionMountHost");
    if (host) {
      bindHostEvents(host);
      render();
    }
    if (!ufState.initialized) {
      ufState.initialized = true;
      refreshState().catch(() => {});
      if (ufState.customCoverPath) {
        inspectCustomCoverImage(ufState.customCoverPath, true).catch(() => {});
      }
    }
  }

  function getMaterialById(id) {
    return ufState.materials.find((x) => x.id === id) || null;
  }

  function getOutputById(id) {
    return ufState.outputs.find((x) => x.id === id) || null;
  }

  function selectOnlyMaterialById(id) {
    if (!id) return;
    ufState.selectedIds.clear();
    ufState.selectedIds.add(id);
    render();
    showToast("已切换为仅勾选当前 1 条视频");
  }

  async function sendMaterialToCloneById(id) {
    const mat = getMaterialById(id);
    if (!mat || !mat.path) return;
    await sendOutputToClone({ id: mat.id, name: mat.name, output_path: mat.path, cover: mat.cover });
  }

  async function sendMaterialToWatermarkById(id) {
    const mat = getMaterialById(id);
    if (!mat || !mat.path) {
      showToast("请先确保该素材已下载到本地后再框选去水印", true);
      return;
    }
    if (window.GuaShenjiTools && typeof window.GuaShenjiTools.openVideosInWatermarkBox === "function") {
      await window.GuaShenjiTools.openVideosInWatermarkBox([mat.path]);
    }
  }

  async function sendOutputsToMaterialQc() {
    const paths = ufState.outputs.map((o) => o.output_path).filter(Boolean);
    if (!paths.length) {
      showToast("当前暂无可体检的裂变成片", true);
      return;
    }
    if (window.GuaShenjiTools && typeof window.GuaShenjiTools.openVideosInMaterialQc === "function") {
      await window.GuaShenjiTools.openVideosInMaterialQc(paths, true);
    }
  }

  async function exportCurrentManifestCsv() {
    const G = getG();
    if (!G || !ufState.outputs.length) {
      showToast("当前暂无可导出的裂变成片核验记录", true);
      return;
    }
    try {
      const res = await G.rpc("uncut_export_manifest_csv", {
        outputs: ufState.outputs,
        out_dir: ufState.lastActualOutDir || getEffectiveOutputDir(),
        batch_code: ufState.batchCode,
      });
      if (res && res.path) {
        ufState.manifestCsvPath = res.path;
        await revealLocalFile(res.path);
        showToast(`已导出千川投流核验清单 (${res.count} 条) 并定位文件`);
      }
    } catch (err) {
      showToast(`导出核验清单失败：${err.message || err}`, true);
    }
  }

  window.GuaUncutFission = {
    init,
    render,
    refreshState,
    importFromRadar,
    applyImportedResult,
    beginImportTransition,
    finishImportTransition,
    handleJobCompleted,
    getMaterialById,
    getOutputById,
    openVideoPreviewModal,
    selectOnlyMaterialById,
    sendMaterialToCloneById,
    sendMaterialToWatermarkById,
    sendOutputsToMaterialQc,
    exportCurrentManifestCsv,
    sendOutputToClone,
    revealLocalFile,
    removeMaterialById,
    handleCleanCache,
    handleOpenOutputDir,
    getQueueSnapshot: () => ({
      running: ufState.running,
      activeBatchSeq: (ufState.activeBatch && ufState.activeBatch.seq) || 0,
      queuedCount: ufState.queuedBatches.length,
      completedBatchCount: ufState.completedBatches.length,
      totalOutputs: ufState.outputs.length,
    }),
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      if (document.getElementById("uncutFissionMountHost")) init();
    });
  } else if (document.getElementById("uncutFissionMountHost")) {
    init();
  }
})();
