/* ==========================================================================
   瓜瓜带货大师 · Core Workbench Controller & QWebChannel/HTTP RPC Bridge (app.js)
   ========================================================================== */
(function () {
  "use strict";

  const SIX_SLOTS = [
    { id: "hook", label: "01 开头钩子", defaultWeight: 12, tag: "首帧吸睛优先" },
    { id: "pain", label: "02 痛点放大", defaultWeight: 13, tag: "痛点词优先" },
    { id: "doubt", label: "03 反面质疑", defaultWeight: 12, tag: "对比词优先" },
    { id: "solution", label: "04 方案演示", defaultWeight: 40, tag: "卖点词强绑定" },
    { id: "proof", label: "05 信任背书", defaultWeight: 13, tag: "实测数据优先" },
    { id: "cta", label: "06 结尾CTA", defaultWeight: 10, tag: "促单词触发" },
  ];

  const DEFAULT_SUBTITLE_PRESETS = {
    ecom_yellow: { id: "ecom_yellow", name: "黄字黑边种草体（默认）", category: "高转化种草", font: "Microsoft YaHei", size: 54, color: "#FFE63B", outline: "#111111", outline_width: 4.2, y: 0.72, highlight_color: "#FF3B30", bg_opacity: 0, bg_color: "#000000", sample: "三档速热 · 领券立减30元" },
    huangyou_pop: { id: "huangyou_pop", name: "庆科黄油爆款综艺体", category: "高转化种草", font: "ZCOOL QingKe HuangYou", size: 56, color: "#FFF04D", outline: "#141414", outline_width: 4.5, y: 0.72, highlight_color: "#FF2D55", bg_opacity: 0, bg_color: "#000000", sample: "零下10度骑车也不冻手" },
    neon_green_punch: { id: "neon_green_punch", name: "荧光绿黑边破圈种草体", category: "高转化种草", font: "Source Han Sans SC", size: 54, color: "#4ADE80", outline: "#090D16", outline_width: 4.4, y: 0.72, highlight_color: "#FACC15", bg_opacity: 0, bg_color: "#000000", sample: "实测5秒速热 · 出门不冻手" },
    ecom_white: { id: "ecom_white", name: "清透白字细黑边（原生分享）", category: "极简高净值", font: "Source Han Sans SC", size: 50, color: "#FFFFFF", outline: "#18181B", outline_width: 3.6, y: 0.73, highlight_color: "#FACC15", bg_opacity: 0, bg_color: "#000000", sample: "连续用3周依然稳稳当当" },
    promo_red_tag: { id: "promo_red_tag", name: "红底金字大促签", category: "大促促销签", font: "Microsoft YaHei", size: 52, color: "#FFF3B0", outline: "#7F1D1D", outline_width: 1.8, y: 0.72, highlight_color: "#FFFFFF", bg_opacity: 0.86, bg_color: "#B91C1C", sample: "拍1发2 · 趁活动带回家" },
    yellow_box_black: { id: "yellow_box_black", name: "明黄底框黑字（醒目促销）", category: "大促促销签", font: "ZCOOL QingKe HuangYou", size: 52, color: "#111827", outline: "#FFFFFF", outline_width: 0.0, y: 0.72, highlight_color: "#DC2626", bg_opacity: 0.92, bg_color: "#FACC15", sample: "触屏免摘 · 5秒整片速热" },
    black_gold_vip: { id: "black_gold_vip", name: "黑金奢品高客单背书签", category: "极简高净值", font: "Source Han Sans SC", size: 50, color: "#FDE68A", outline: "#000000", outline_width: 1.2, y: 0.73, highlight_color: "#FB923C", bg_opacity: 0.82, bg_color: "#0F172A", sample: "严选品质 · 领券立减30元" },
    dark_glass: { id: "dark_glass", name: "深色磨砂白字（稳重清晰）", category: "极简高净值", font: "Source Han Sans SC", size: 50, color: "#FFFFFF", outline: "#000000", outline_width: 1.4, y: 0.73, highlight_color: "#38BDF8", bg_opacity: 0.74, bg_color: "#111827", sample: "高密耐磨内胆 · 细节拉满" },
    wenkai_story: { id: "wenkai_story", name: "霞鹜文楷温润种草体", category: "极简高净值", font: "LXGW WenKai", size: 54, color: "#FEFCE8", outline: "#1C1917", outline_width: 3.6, y: 0.73, highlight_color: "#FB923C", bg_opacity: 0, bg_color: "#000000", sample: "每天通勤戴它 · 暖手省心" },
    cyan_tech: { id: "cyan_tech", name: "数码冰蓝极客测评体", category: "数码测评", font: "Source Han Sans SC", size: 50, color: "#ECFEFF", outline: "#0E7490", outline_width: 3.8, y: 0.73, highlight_color: "#FDE047", bg_opacity: 0, bg_color: "#000000", sample: "5000毫安 · 实测60℃恒温" },
  };

  const DEFAULT_TITLE_PRESETS = {
    bold_pain_gold: {
      id: "bold_pain_gold", name: "上白下黄爆款双行（默认）", category: "高转化种草", font: "ZCOOL QingKe HuangYou",
      line1: { size: 64, color: "#FFFFFF", outline: "#111111", outline_width: 5.0, sample: "冬天骑车手冻僵？" },
      line2: { size: 68, color: "#FFE63B", outline: "#111111", outline_width: 5.2, sample: "三档速热防风手套" },
      line3: { size: 50, color: "#FFF1F2", outline: "#9F1239", outline_width: 2.0, bg: "#E11D48", bg_opacity: 0.92, sample: "触屏免摘 · 到手超值" },
    },
    variety_3d_pop: {
      id: "variety_3d_pop", name: "橙黄综艺高点击种草头", category: "高转化种草", font: "ZCOOL QingKe HuangYou",
      line1: { size: 62, color: "#FEF08A", outline: "#18181B", outline_width: 5.0, sample: "怕冷星人通勤救星！" },
      line2: { size: 66, color: "#FFFFFF", outline: "#C2410C", outline_width: 5.2, sample: "五指速热 · 锁温不冻手" },
      line3: { size: 48, color: "#18181B", outline: "#FFFFFF", outline_width: 0.0, bg: "#FACC15", bg_opacity: 0.94, sample: "工厂直供 · 闭眼入" },
    },
    red_banner_shock: {
      id: "red_banner_shock", name: "红底白字痛点暴击", category: "大促促销签", font: "Source Han Sans SC",
      line1: { size: 58, color: "#FFFFFF", outline: "#991B1B", outline_width: 2.0, bg: "#DC2626", bg_opacity: 0.92, sample: "别再盲买普通款交学费" },
      line2: { size: 64, color: "#FACC15", outline: "#111111", outline_width: 4.8, sample: "防泼水+五指整片速热" },
      line3: { size: 50, color: "#FFFFFF", outline: "#111111", outline_width: 3.8, sample: "趁活动拍一发二" },
    },
    black_yellow_alert: {
      id: "black_yellow_alert", name: "黑黄警戒避坑实测头", category: "大促促销签", font: "Source Han Sans SC",
      line1: { size: 58, color: "#FACC15", outline: "#000000", outline_width: 1.5, bg: "#111827", bg_opacity: 0.92, sample: "买前必看 · 真实横评" },
      line2: { size: 64, color: "#FFFFFF", outline: "#111827", outline_width: 4.8, sample: "三档数显 · 握把防滑" },
      line3: { size: 48, color: "#FEF08A", outline: "#111827", outline_width: 3.6, sample: "同价位真的没对手" },
    },
    yellow_tag_kuaile: {
      id: "yellow_tag_kuaile", name: "明黄招牌快乐种草头", category: "大促促销签", font: "ZCOOL KuaiLe",
      line1: { size: 60, color: "#111827", outline: "#FFFFFF", outline_width: 0.0, bg: "#FACC15", bg_opacity: 0.94, sample: "宝妈通勤必入好物" },
      line2: { size: 62, color: "#FFFFFF", outline: "#111827", outline_width: 4.6, sample: "一戴即暖 · 防滑抓把稳" },
      line3: { size: 48, color: "#FDE047", outline: "#111827", outline_width: 3.6, sample: "左下角小黄车立抢" },
    },
    clean_minimal: {
      id: "clean_minimal", name: "极简高净值品质头", category: "极简高净值", font: "LXGW WenKai",
      line1: { size: 58, color: "#FFFFFF", outline: "#1F2937", outline_width: 3.4, sample: "真正耐用的随身细节" },
      line2: { size: 54, color: "#FEF08A", outline: "#1F2937", outline_width: 3.2, sample: "高密锁温 · 柔软亲肤" },
      line3: { size: 46, color: "#E5E7EB", outline: "#1F2937", outline_width: 2.6, sample: "自用实测推荐" },
    },
    brush_guochao: {
      id: "brush_guochao", name: "国潮书法大气背书头", category: "极简高净值", font: "Ma Shan Zheng",
      line1: { size: 66, color: "#FFFBEB", outline: "#451A03", outline_width: 4.6, sample: "匠心严选 · 真材实料" },
      line2: { size: 60, color: "#FBBF24", outline: "#1C1917", outline_width: 4.4, sample: "经得起反复实测考验" },
      line3: { size: 48, color: "#FFFFFF", outline: "#1C1917", outline_width: 3.4, sample: "老客口碑复购款" },
    },
    tech_cyan_header: {
      id: "tech_cyan_header", name: "硬核数码测评双行头", category: "数码测评", font: "Source Han Sans SC",
      line1: { size: 58, color: "#67E8F9", outline: "#083344", outline_width: 4.5, sample: "硬核横评 · 数据说话" },
      line2: { size: 64, color: "#FFFFFF", outline: "#0F172A", outline_width: 4.8, sample: "三档恒温 · 秒速响应" },
      line3: { size: 48, color: "#FDE047", outline: "#0F172A", outline_width: 3.4, sample: "高性价比闭眼入" },
    },
  };

  const LOCAL_COMPLIANCE_LEXICON = {
    "全网第一": "口碑爆款",
    "全国第一": "人气热销款",
    "行业第一": "高配实力款",
    "销量第一": "回头客都在囤",
    "全网最低": "源头实在价",
    "史上最低": "活动诚意价",
    "最便宜": "巨划算",
    "最好用": "巨顺手",
    "最保暖": "暖呼呼锁温",
    "最强": "硬核高能",
    "顶级": "旗舰高配",
    "国家级": "严苛品控",
    "绝对": "实打实",
    "100%防水": "暴雨级防泼水",
    "百分百防水": "雨雪天防泼水",
    "永久不坏": "耐造抗用",
    "零差评": "老客好评不断",
    "根治": "舒缓",
    "治好": "呵护",
    "治疗": "日常养护",
    "加微信": "看下方详情",
    "无效退款": "放心入手体验",
  };

  const ASPECT_MAP = {
    "9:16": [1080, 1920],
    "16:9": [1920, 1080],
    "3:4": [1080, 1440],
    "1:1": [1080, 1080],
  };

  const RETIRED_UI_MODES = new Set(["script_gen", "auto_clip", "remix", "illustration", "video_story"]);

  const DEFAULT_SETTINGS = {
    active_mode: "clone",
    aspect: "9:16",
    width: 1080,
    height: 1920,
    fps: 30,
    fit: "cover",
    auto_crop_black_bars: true,
    quality_enhance: true,
    hdr_to_sdr: true,
    prefix: "带货成片",
    batch_count: 1,
    resume_skip_existing: true,
    remix_submode: "keep_intro_xy",
    keep_source_video: "",
    keep_start_sec: 0.0,
    keep_end_sec: 5.0,
    keep_intro_audio: true,
    horse_race_3s: false,
    folder_batch_dir: "",
    antidup_intro: true,
    antidup_body: true,
    old_title_blur: false,
    old_subtitle_mask: {
      enabled: false,
      x: 0.08,
      y: 0.72,
      w: 0.84,
      h: 0.12,
      feather: 12,
      opacity: 0.92,
      only_on_source: true,
    },
    watermark_remover: { enabled: false, text: "", reuse_cache: true },
    illustration_source_video: "",
    illustration_keep_intro_sec: 5.0,
    illustration_ratio_pct: 75,
    illustration_style: "fullscreen",
    illustration_replace_intro: false,
    illustration_custom_intro: "",
    story_intro_video: "",
    story_images: [],
    story_ken_burns: true,
    speech_provider: "auto_qwen_or_edge",
    voice_id: "zh-CN-XiaoxiaoNeural",
    tts_rate_pct: 15,
    trim_breath_pauses: true,
    intro_volume_pct: 100,
    narration_volume_pct: 105,
    bgm_volume_pct: 22,
    duck_bgm: true,
    bgm_after_pain_hook: true,
    sfx_enabled: true,
    sfx_preset: "full_4layer",
    sfx_volume_pct: 90,
    visual_ecom_grade: true,
    selling_badges_enabled: true,
    ecom_pace_pct: 100,
    asr_model: "large-v3-turbo",
    hotwords: "",
    subtitle_enabled: true,
    intro_subtitle_enabled: true,
    body_subtitle_enabled: true,
    subtitle_preset: "ecom_yellow",
    subtitle_random_preset: false,
    subtitle_font: "Microsoft YaHei",
    subtitle_size: 54,
    subtitle_color: "",
    subtitle_outline_color: "",
    subtitle_highlight_color: "",
    subtitle_y_pct: 72,
    auto_highlight_keywords: true,
    titles_enabled: true,
    title_preset: "bold_pain_gold",
    title_font: "ZCOOL QingKe HuangYou",
    titles: ["", "", ""],
    title_y_pct: 10,
    text_layout: {
      letter_spacing: 1.0,
      line_gap: 0.055,
      side_margin: 0.08,
      center_x: 0.50,
      top_y: 0.095,
      subtitle_y: 0.72,
    },
    no_frame_dup: true,
    auto_split_long: true,
    preview_res: "540p",
    embed_first_frame_cover: true,
    export_cover_3x4: false,
    bgm_enabled: true,
    bgm_path: "",
    bgm_lock_single: true,
    bgm_start_sec: 0.0,
    cart_arrow: {
      enabled: true,
      style: "red_3d_arrow",
      keywords: "左下角,小黄车,购物车,购物袋,下方链接,点链接,去拍,下单,带一套,带两双,带两件,带回去,带回家,趁活动,赶紧冲",
    },
    floating_watermark: {
      enabled: true,
      text: "正品严选",
      mode: "random_drift",
      opacity: 0.42,
    },
    clone: {
      submode: "video_clone",
      script_genre: "seed_6step",
      strength: "high",
      person_mode: "keep",
      person_prompt: "28岁干练亲切的年轻带货博主，自然生活感穿搭",
      person_image: "",
      scene_mode: "keep",
      scene_prompt: "明亮通透的真实居家与日常户外场景",
      scene_image: "",
      duration_mode: "follow",
      custom_duration_sec: 30,
      fission_count: 1,
      pause_on_storyboard: true,
      auto_ingest_clean_shots: true,
      voice_mode: "h3_native_plus_tts",
      image_engine: "codex_cli",
      video_profile_id: "",
    },
    timeline_cuts: [],
    narration_text: "",
  };

  /* ==================== Global State & Event Bus ==================== */
  const eventListeners = new Set();
  const pendingQtReplies = new Map();
  let rpcSeq = 1;
  let qtBridgeObj = null;
  let qtReadyPromise = null;
  let saveTimer = null;
  let activeAudioPlayer = null;

  const handledCompletedJobs = new Set();

  const state = {
    settings: JSON.parse(JSON.stringify(DEFAULT_SETTINGS)),
    active_task: null,
    tasks_state: { active_task_id: "", items: [], all_count: 0 },
    taskScope: "product",
    products_state: { active_product_id: "", items: [], active_product: null },
    fonts_state: { items: [], bundled_count: 0, system_count: 0, custom_count: 0 },
    bgm_list: [],
    voices_state: {
      qwen_available: false,
      voices: [
        { id: "zh-CN-XiaoxiaoNeural", name: "活力宝妈种草女声 (默认)", provider: "edge" },
        { id: "zh-CN-YunxiNeural", name: "干练数码测评男声", provider: "edge" },
        { id: "qwen_clone_default", name: "Qwen3-TTS 零样本国风/种草音", provider: "qwen_local" },
      ],
    },
    models_state: { profiles: [] },
    doubao_pool_state: { configured: false, enabled: false, available_accounts: 0, total_accounts: 0 },
    license_state: { authorized: true, edition: "open_source", status: "authorized", message: "GuaShop AI Studio" },
    mcp_state: { running: true, host: "127.0.0.1", port: 18790 },
    balance_state: { provider: "WeNew", balance_text: "--" },
    presets: { subtitles: DEFAULT_SUBTITLE_PRESETS, titles: DEFAULT_TITLE_PRESETS },
    libraryFilterSlot: "all",
    activeJobId: "",
    timelineTotalSec: 34.0,
    currentCaptionIndex: 0,
  };

  /* ==================== Toast & Safe Escaping ==================== */
  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function basename(p) {
    const s = String(p || "").trim();
    if (!s) return "";
    const parts = s.split(/[\\/]/);
    return parts[parts.length - 1] || s;
  }

  function fileUrl(localPath) {
    const raw = String(localPath || "").trim();
    if (!raw) return "";
    if (/^(https?:|data:|blob:)/i.test(raw)) return raw;
    if (/^file:/i.test(raw)) {
      // Heal raw unencoded '#' inside local filenames like `...#瑞幸咖啡...mp4`
      if (raw.includes("#") && /\.(mp4|webm|mov|mkv|jpg|jpeg|png|webp|wav|mp3)(\?|$)/i.test(raw)) {
        const qIdx = raw.indexOf("?");
        const pathPart = qIdx >= 0 ? raw.slice(0, qIdx) : raw;
        const queryPart = qIdx >= 0 ? raw.slice(qIdx) : "";
        return pathPart.replace(/#/g, "%23") + queryPart;
      }
      return raw;
    }
    if (window.location.protocol === "http:" || window.location.protocol === "https:") {
      return "/api/media?path=" + encodeURIComponent(raw);
    }
    const norm = raw.replace(/\\/g, "/");
    const encoded = norm
      .split("/")
      .map((seg, idx) => {
        if (!seg) return "";
        if (idx === 0 && /^[A-Za-z]:$/.test(seg)) return seg;
        return encodeURIComponent(seg);
      })
      .join("/");
    return encoded.startsWith("/") ? "file://" + encoded : "file:///" + encoded;
  }

  function toast(message, isError = false) {
    const stack = document.getElementById("toastStack");
    if (!stack || !message) return;
    const el = document.createElement("div");
    el.className = "toast-item" + (isError ? " is-error" : "");
    el.textContent = String(message);
    stack.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, isError ? 4200 : 2600);
  }

  /* ==================== QWebChannel + HTTP RPC Bridge ==================== */
  function initQtBridgeIfPresent() {
    if (qtReadyPromise) return qtReadyPromise;
    const hostNativeBackend =
      window.backend && typeof window.backend.__guashopWrapper === "undefined" && typeof window.backend.call === "function"
        ? window.backend
        : null;

    if (hostNativeBackend) {
      qtReadyPromise = Promise.resolve({ kind: "window_backend", target: hostNativeBackend });
      return qtReadyPromise;
    }

    if (!(window.qt && window.qt.webChannelTransport)) {
      qtReadyPromise = Promise.resolve(null);
      return qtReadyPromise;
    }

    qtReadyPromise = new Promise((resolve) => {
      function connectChannel() {
        if (typeof window.QWebChannel !== "function") {
          resolve(null);
          return;
        }
        try {
          new window.QWebChannel(window.qt.webChannelTransport, (channel) => {
            const bridge =
              (channel && channel.objects && (channel.objects.bridge || channel.objects.backend || channel.objects.app)) ||
              null;
            qtBridgeObj = bridge;
            if (bridge && bridge.event && typeof bridge.event.connect === "function") {
              bridge.event.connect((rawEvt) => {
                try {
                  const parsed = typeof rawEvt === "string" ? JSON.parse(rawEvt) : rawEvt;
                  handleBackendEvent(parsed);
                } catch (_e) {
                  /* ignore malformed event */
                }
              });
            }
            if (bridge && bridge.reply && typeof bridge.reply.connect === "function") {
              bridge.reply.connect((rawReply) => {
                try {
                  const parsed = typeof rawReply === "string" ? JSON.parse(rawReply) : rawReply;
                  if (parsed && parsed.id && pendingQtReplies.has(parsed.id)) {
                    const resolver = pendingQtReplies.get(parsed.id);
                    pendingQtReplies.delete(parsed.id);
                    resolver(parsed);
                  }
                } catch (_e) {
                  /* ignore malformed reply */
                }
              });
            }
            resolve(bridge ? { kind: "qwebchannel", target: bridge } : null);
          });
        } catch (_err) {
          resolve(null);
        }
      }

      if (typeof window.QWebChannel === "function") {
        connectChannel();
      } else {
        const script = document.createElement("script");
        script.src = "qrc:///qtwebchannel/qwebchannel.js";
        script.onload = connectChannel;
        script.onerror = () => resolve(null);
        document.head.appendChild(script);
      }
    });
    return qtReadyPromise;
  }

  function invokeQtSlot(fn, argList) {
    return new Promise((resolve, reject) => {
      try {
        let settled = false;
        const maybePromise = fn(...argList, (cbResult) => {
          if (!settled) {
            settled = true;
            resolve(cbResult);
          }
        });
        if (maybePromise !== undefined) {
          Promise.resolve(maybePromise).then(
            (val) => {
              if (!settled && val !== undefined) {
                settled = true;
                resolve(val);
              }
            },
            (err) => {
              if (!settled) {
                settled = true;
                reject(err);
              }
            }
          );
        }
      } catch (err) {
        reject(err);
      }
    });
  }

  async function rawTransportCall(method, args) {
    const reqId = "rpc_" + Date.now() + "_" + rpcSeq++;
    const bridgeInfo = await initQtBridgeIfPresent();

    if (bridgeInfo && bridgeInfo.kind === "window_backend") {
      const raw = await bridgeInfo.target.call(method, JSON.stringify(args || {}));
      return typeof raw === "string" ? JSON.parse(raw) : raw;
    }

    if (bridgeInfo && bridgeInfo.kind === "qwebchannel" && qtBridgeObj) {
      if (typeof qtBridgeObj.invoke === "function" && qtBridgeObj.reply && typeof qtBridgeObj.reply.connect === "function") {
        return await new Promise((resolve, reject) => {
          pendingQtReplies.set(reqId, resolve);
          try {
            qtBridgeObj.invoke(JSON.stringify({ id: reqId, method, args: args || {} }));
          } catch (err) {
            pendingQtReplies.delete(reqId);
            reject(err);
          }
        });
      }
      if (typeof qtBridgeObj.invoke === "function") {
        const raw = await invokeQtSlot(qtBridgeObj.invoke.bind(qtBridgeObj), [
          JSON.stringify({ id: reqId, method, args: args || {} }),
        ]);
        return typeof raw === "string" ? JSON.parse(raw) : raw;
      }
      if (typeof qtBridgeObj.call === "function") {
        const raw = await invokeQtSlot(qtBridgeObj.call.bind(qtBridgeObj), [method, JSON.stringify(args || {})]);
        return typeof raw === "string" ? JSON.parse(raw) : raw;
      }
    }

    const resp = await fetch("/api/rpc", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: reqId, method, args: args || {} }),
    });
    const data = await resp.json();
    return data;
  }

  async function rpc(method, args = {}, options = {}) {
    const res = await rawTransportCall(method, args);
    if (res && res.ok === false) {
      const errCode = String(res.code || res.reason || "");
      const errMsg = String(res.error || res.message || "请求执行失败");
      if (
        errCode === "unauthorized" ||
        errCode === "expired" ||
        errCode === "force_update" ||
        errCode === "LICENSE_REQUIRED"
      ) {
        if (window.GuaLicense && typeof window.GuaLicense.handleGateError === "function") {
          window.GuaLicense.handleGateError(res);
        }
      }
      if (!options.silent) {
        toast(errMsg, true);
      }
      const err = new Error(errMsg);
      err.code = errCode;
      err.payload = res;
      throw err;
    }
    if (res && typeof res === "object") {
      if (res.result !== undefined) return res.result;
      if (res.data !== undefined && Object.keys(res).length <= 3 && res.ok !== undefined) return res.data;
    }
    return res;
  }

  // Expose standard window.backend.call(method, payloadJson) contract
  if (!window.backend || typeof window.backend.call !== "function") {
    window.backend = {
      __guashopWrapper: true,
      call(method, payloadJson) {
        let parsed = {};
        if (typeof payloadJson === "string" && payloadJson.trim()) {
          try {
            parsed = JSON.parse(payloadJson);
          } catch (_e) {
            parsed = {};
          }
        } else if (payloadJson && typeof payloadJson === "object") {
          parsed = payloadJson;
        }
        return rpc(method, parsed);
      },
    };
  }

  function handleBackendEvent(evt) {
    if (!evt || typeof evt !== "object") return;
    const type = String(evt.type || evt.event || "");
    const data = evt.data || evt.payload || evt;

    if (
      type === "license" ||
      type === "license_change" ||
      type === "license_changed" ||
      type === "license_state"
    ) {
      state.license_state = data;
      if (window.GuaLicense && typeof window.GuaLicense.applyState === "function") {
        window.GuaLicense.applyState(data, { source: "event" });
      }
    } else if (type === "license_required") {
      if (window.GuaLicense && typeof window.GuaLicense.handleGateError === "function") {
        window.GuaLicense.handleGateError(data);
      }
    } else if (type === "progress" || type === "job" || type === "job_progress" || type === "job_updated") {
      updateJobFooter(data);
    } else if (type === "balance") {
      state.balance_state = data;
      renderTopStatusPills();
    } else if (type === "toast") {
      toast(data.message || data.text || "", Boolean(data.error));
    } else if (type === "radar_sniffed") {
      if (window.GuaRadarUncut && typeof window.GuaRadarUncut.onBrowserSniffed === "function") {
        window.GuaRadarUncut.onBrowserSniffed(data);
      }
    } else if (type === "log_window_changed") {
      syncTopLogWinButtonState(Boolean(data && data.visible));
    }

    eventListeners.forEach((fn) => {
      try {
        fn(type, data);
      } catch (_e) {
        /* listener error isolated */
      }
    });
  }

  function onEvent(fn) {
    eventListeners.add(fn);
    return () => eventListeners.delete(fn);
  }

  /* ==================== Settings Sync & Merge ==================== */
  function deepMerge(target, source) {
    if (!source || typeof source !== "object") return target;
    Object.keys(source).forEach((key) => {
      const sv = source[key];
      if (sv && typeof sv === "object" && !Array.isArray(sv) && target[key] && typeof target[key] === "object") {
        deepMerge(target[key], sv);
      } else if (sv !== undefined) {
        target[key] = sv;
      }
    });
    return target;
  }

  function scheduleSaveSettings(patch, extraTaskPatch = null) {
    if (patch && typeof patch === "object") {
      deepMerge(state.settings, patch);
    }
    syncStagePreviewFromSettings();
    renderTimelineFromState();
    clearTimeout(saveTimer);
    const targetTaskId = (state.active_task && state.active_task.id) || state.tasks_state.active_task_id || "";
    saveTimer = setTimeout(() => {
      const payload = { task_id: targetTaskId, settings: JSON.parse(JSON.stringify(state.settings)) };
      if (extraTaskPatch && extraTaskPatch.clone_state) {
        payload.clone_state = extraTaskPatch.clone_state;
      }
      rpc("save_settings", payload, { silent: true })
        .then((res) => {
          if (res && res.tasks_state) {
            state.tasks_state = res.tasks_state;
            if (res.active_task) state.active_task = res.active_task;
            renderTaskList();
          }
        })
        .catch(() => {});
    }, 260);
  }

  /* ==================== Native File / Folder Picker Helper ==================== */
  async function pickFiles(options = {}) {
    try {
      const res = await rpc(
        "pick_files",
        {
          title: options.title || "选择文件",
          kind: options.kind || "any",
          multiple: Boolean(options.multiple),
          filters: options.filters || "",
        },
        { silent: true }
      );
      if (Array.isArray(res)) return res;
      if (res && Array.isArray(res.paths)) return res.paths;
      if (res && res.path) return [res.path];
      return [];
    } catch (_err) {
      const manual = window.prompt(options.title || "请输入本地文件完整路径：", "");
      return manual && manual.trim() ? [manual.trim()] : [];
    }
  }

  async function pickFolder(title = "选择文件夹") {
    try {
      const res = await rpc("pick_folder", { title }, { silent: true });
      if (typeof res === "string") return res;
      return (res && (res.path || res.folder)) || "";
    } catch (_err) {
      const manual = window.prompt(title + "（输入本地文件夹路径）：", "");
      return (manual || "").trim();
    }
  }

  /* ==================== Top Status Pills & Format Bar ==================== */
  function renderTopStatusPills() {
    const verEl = document.getElementById("appVersionBadge");
    const dispVer =
      (state.license_state && (state.license_state.display_version || state.license_state.displayVersion)) || "V1.0.0";
    if (verEl) verEl.textContent = dispVer;

    const mcpDot = document.getElementById("mcpDot");
    const mcpTxt = document.getElementById("mcpStatusText");
    if (mcpTxt) {
      const port = (state.mcp_state && state.mcp_state.port) || 18790;
      const running = state.mcp_state ? state.mcp_state.running !== false : true;
      mcpTxt.textContent = running ? `MCP ${port} (全局开放)` : `MCP ${port} (待启动)`;
      if (mcpDot) mcpDot.className = "dot " + (running ? "dot-green" : "dot-amber");
    }

    const balTxt = document.getElementById("balanceStatusText");
    if (balTxt) {
      const b = state.balance_state || {};
      if (b.balance_text) {
        balTxt.innerHTML = `${escapeHtml(b.provider || "WeNew")} 余额 <strong>${escapeHtml(b.balance_text)}</strong>`;
      } else if (typeof b.balance === "number" || typeof b.amount === "number" || typeof b.balance_yuan === "number") {
        const val = Number(b.balance ?? b.amount ?? b.balance_yuan).toFixed(2);
        balTxt.innerHTML = `${escapeHtml(b.provider || "WeNew")} 余额 <strong>¥${val}</strong>`;
      } else {
        balTxt.textContent = "模型账号池就绪";
      }
    }

    const modelBtn = document.getElementById("btnOpenModelCenter") || document.getElementById("btnOpenDoubaoPool");
    const dpDot = document.getElementById("doubaoPoolDot");
    const dpTxt = document.getElementById("doubaoPoolBtnText");
    if (modelBtn && dpTxt) {
      const dp = state.doubao_pool_state || {};
      modelBtn.classList.remove("is-connected", "is-warn");
      if (dp.configured && dp.enabled) {
        const avail = Number(dp.available_accounts || 0);
        const total = Number(dp.total_accounts || 0);
        if (dp.online && total > 0) {
          dpTxt.textContent = `模型 · 豆包 ${avail}/${total}`;
          modelBtn.classList.add(avail > 0 ? "is-connected" : "is-warn");
          if (dpDot) dpDot.className = "dot " + (avail > 0 ? "dot-green" : "dot-amber");
          modelBtn.title = `模型配置中心 · 豆包池可用 ${avail}/${total} (空闲 ${dp.idle_available_accounts ?? avail}) · 今日视频 ${dp.today_video_count || 0} 条 / 图片 ${dp.today_image_count || 0} 张`;
        } else if (dp.online === false && dp.error) {
          dpTxt.textContent = "模型 · 豆包离线";
          modelBtn.classList.add("is-warn");
          if (dpDot) dpDot.className = "dot dot-amber";
        } else {
          dpTxt.textContent = "模型 · 已接入";
          modelBtn.classList.add("is-connected");
          if (dpDot) dpDot.className = "dot dot-green";
        }
      } else {
        dpTxt.textContent = "模型";
        if (dpDot) dpDot.className = "dot dot-amber";
      }
    }
  }

  const MODE_HEADER_META = {
    radar_uncut: ["全网爆款选品榜", "巨量千川 · 抖店罗盘 · 巨量百应 · 快手磁力金牛 · 微信视频号 · 蝉妈妈类目选品与高清流预览"],
    uncut_fission: ["一刀不剪 · 爆款裂变", "全链路频域暗水印/CMOS/首帧微替换/声学四重去重矩阵 · 1改N批量裂变与前3秒换钩子"],
    shop_monitor: ["店铺监控 · 账号中心", "同行店铺/达人上新爆款监控 · 千川/磁力金牛计划自动盯盘 · 多平台常驻免重登账号池"],
    clone: ["1:1 爆款复刻", "单/多视频拉片分镜、人景品靶向替换与跨品口播改写"],
    script_gen: ["AI 脚本直生", "单品卖点建档、离线广告法合规雷达与 15 宫格分镜生成"],
    auto_clip: ["智能切片 · 切片库", "AutoClip 视觉+语音双引擎自动切片 · 6大带货槽位×4大画面景别自动归类 · 1+3+5+2+4 切片打乱与双音频防重导出"],
    remix: ["智能带货混剪", "6 槽位镜头池、零样本克隆配音与实时 9:16 交互画布"],
    illustration: ["真人口播插画", "100% 保留原片真人口播，按卖点自动贴入 B-Roll 商品特写"],
    video_story: ["九宫格视频图文", "动态视频片头 + 9:16 锁脸九宫格呼吸推拉成片"],
    library: ["商品与镜头库", "多商品货架隔离管理与 6 槽位实拍拆镜库"],
  };

  function syncInlineAspectSelects(aspectOverride) {
    const rawAsp = aspectOverride || (state.settings && state.settings.aspect) || "9:16";
    const normAsp = ["9:16", "16:9", "3:4", "1:1"].includes(rawAsp) ? rawAsp : "9:16";
    document.querySelectorAll("[data-inline-aspect]").forEach((sel) => {
      if (sel.value !== normAsp) sel.value = normAsp;
    });
  }

  function setAspectRatio(asp) {
    const valid = ASPECT_MAP[asp] ? asp : "9:16";
    document.querySelectorAll("#segAspect .seg-btn").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.aspect === valid);
    });
    const patch = { aspect: valid };
    if (ASPECT_MAP[valid]) {
      patch.width = ASPECT_MAP[valid][0];
      patch.height = ASPECT_MAP[valid][1];
      const wEl = document.getElementById("inpResW");
      const hEl = document.getElementById("inpResH");
      if (wEl) wEl.value = patch.width;
      if (hEl) hEl.value = patch.height;
    }
    syncInlineAspectSelects(valid);
    scheduleSaveSettings(patch);
  }

  function switchMode(mode, skipSave = false) {
    const activeModes = ["clone", "radar_uncut", "uncut_fission", "shop_monitor", "library"];
    const target = activeModes.includes(mode) && !RETIRED_UI_MODES.has(mode) ? mode : "clone";
    state.settings.active_mode = target;
    if (!skipSave) {
      state._userChosenMode = target;
      if (state.activeJobStatus !== "running") {
        resetJobFooterToIdle();
      }
    }

    if (!skipSave && window.GuaWizard && window.GuaWizard.state && window.GuaWizard.state.uiView === "wizard" && typeof window.GuaWizard.setUiViewMode === "function") {
      window.GuaWizard.setUiViewMode("pro", { skipAutoSwitch: true });
    }

    const inWizardView = Boolean(window.GuaWizard && window.GuaWizard.state && window.GuaWizard.state.uiView === "wizard");
    document.querySelectorAll("#topModeNav .mode-tab").forEach((btn) => {
      btn.classList.toggle("is-active", !inWizardView && btn.dataset.mode === target);
    });
    if (!inWizardView) {
      const btnWiz = document.getElementById("btnViewWizard");
      if (btnWiz) btnWiz.classList.remove("is-active");
      const meta = MODE_HEADER_META[target] || ["工作台", ""];
      const hdTitle = document.getElementById("pageHeaderTitle");
      const hdSub = document.getElementById("pageHeaderSub");
      if (hdTitle) hdTitle.textContent = meta[0];
      if (hdSub) hdSub.textContent = meta[1];
    }
    document.querySelectorAll("#modeStage .mode-panel").forEach((panel) => {
      panel.classList.toggle("is-active", panel.dataset.panel === target);
    });
    if (target !== "radar_uncut" && window.GuaRadarUncut && typeof window.GuaRadarUncut.syncEmbeddedVisibility === "function") {
      window.GuaRadarUncut.syncEmbeddedVisibility(false);
    }

    const isCloneLike = target === "clone" || target === "script_gen";
    const isRadarFamily = target === "radar_uncut" || target === "uncut_fission" || target === "shop_monitor" || target === "auto_clip";
    document.getElementById("fmtLeftClone").hidden = !isCloneLike;
    document.getElementById("fmtRightClone").hidden = !isCloneLike;
    document.getElementById("fmtLeftRemix").hidden = isCloneLike || isRadarFamily;
    document.getElementById("fmtRightRemix").hidden = isCloneLike || isRadarFamily;
    document.getElementById("lblAspectTitle").textContent = isCloneLike ? "成片画幅" : "画幅比例";
    document.getElementById("shelfIsolationNote").hidden = !isCloneLike;

    // Multi-track timeline dock shown ONLY in Pro view for remix / illustration / video_story
    const showDock = !inWizardView && (target === "remix" || target === "illustration" || target === "video_story");
    document.getElementById("multiTrackDock").hidden = !showDock;

    if (target === "illustration") renderIllustrationSlotPreview();
    if (target === "video_story") renderStoryImagesGrid();
    if (target === "library") renderLibraryGrid();
    if (isCloneLike && window.GuaClone && typeof window.GuaClone.syncFromGlobal === "function") {
      window.GuaClone.syncFromGlobal();
    }
    if (target === "clone" && window.GuaCloneV2 && typeof window.GuaCloneV2.syncFromAppState === "function") {
      window.GuaCloneV2.syncFromAppState();
    }
    if (target === "radar_uncut" && window.GuaRadarUncut && typeof window.GuaRadarUncut.refreshList === "function") {
      window.GuaRadarUncut.refreshList();
    }
    if (target === "uncut_fission" && window.GuaUncutFission && typeof window.GuaUncutFission.refreshState === "function") {
      window.GuaUncutFission.refreshState();
    }
    if (target === "shop_monitor" && window.GuaShopMonitor && typeof window.GuaShopMonitor.refreshState === "function") {
      window.GuaShopMonitor.refreshState();
    }
    if (target === "auto_clip" && window.GuaAutoClip && typeof window.GuaAutoClip.refreshState === "function") {
      window.GuaAutoClip.refreshState();
    }

    if (!skipSave) {
      scheduleSaveSettings({ active_mode: target });
    }
  }

  /* ==================== Left Single-SKU Product Shelf ==================== */
  function getActiveProduct() {
    return state.products_state.active_product || null;
  }

  async function refreshProductList() {
    try {
      const ps = await rpc("product_list", {}, { silent: true });
      if (ps) applyProductsState(ps);
    } catch (_e) {
      /* keep current shelf state */
    }
  }

  function applyProductsState(payload) {
    if (!payload || typeof payload !== "object") return;

    const ps = payload.products_state || payload;
    const singleProd = payload.product || (!ps.items && ps.id ? ps : null);

    if (ps && Array.isArray(ps.items)) {
      state.products_state = ps;
      if (singleProd && singleProd.id === state.products_state.active_product_id) {
        state.products_state.active_product = singleProd;
      }
    } else if (singleProd && singleProd.id) {
      state.products_state.active_product = singleProd;
      state.products_state.active_product_id = singleProd.id;
      const idx = (state.products_state.items || []).findIndex((x) => x.id === singleProd.id);
      const summary = {
        id: singleProd.id,
        name: singleProd.name,
        cover: singleProd.ref_images && singleProd.ref_images[0] ? singleProd.ref_images[0].path : "",
        ref_count: (singleProd.ref_images || []).length,
        total_shots: singleProd.total_shots ?? (singleProd.shots || []).length,
        slot_counts: singleProd.slot_counts || {},
      };
      if (idx >= 0) state.products_state.items[idx] = summary;
      else state.products_state.items.unshift(summary);
    }

    if (payload.tasks_state && Array.isArray(payload.tasks_state.items)) {
      state.tasks_state = payload.tasks_state;
    }
    if (payload.active_task && payload.active_task.id) {
      const prevTaskId = state.active_task && state.active_task.id;
      const keepUiMode = state._userChosenMode || (state.settings && state.settings.active_mode) || "";
      if (prevTaskId && prevTaskId !== payload.active_task.id) {
        clearTimeout(saveTimer);
      }
      state.active_task = payload.active_task;
      if (payload.active_task.settings) {
        state.settings = JSON.parse(JSON.stringify(DEFAULT_SETTINGS));
        deepMerge(state.settings, payload.active_task.settings);
      }
      if (prevTaskId !== payload.active_task.id) {
        applySettingsToInputs();
        switchMode(keepUiMode || state.settings.active_mode || "clone", true);
        if (window.GuaClone && typeof window.GuaClone.loadTaskCloneState === "function") {
          window.GuaClone.loadTaskCloneState(payload.active_task.clone_state || {});
        }
      }
    } else if (payload.settings && typeof payload.settings === "object") {
      deepMerge(state.settings, payload.settings);
      applySettingsToInputs();
    }

    renderProductShelf();
    renderTaskList();
    renderRemixSlotTable();
    renderIllustrationSlotPreview();
    renderLibraryGrid();
    if (window.GuaClone && typeof window.GuaClone.syncFromGlobal === "function") {
      window.GuaClone.syncFromGlobal();
    }
    if (window.GuaCloneV2 && typeof window.GuaCloneV2.syncFromAppState === "function") {
      window.GuaCloneV2.syncFromAppState();
    }
    if (window.GuaWizard && typeof window.GuaWizard.syncAllFromAppState === "function") {
      window.GuaWizard.syncAllFromAppState();
    }
    if (window.GuaAutoClip && typeof window.GuaAutoClip.refreshState === "function") {
      window.GuaAutoClip.refreshState({ silent: true });
    }
  }

  function renderProductShelf() {
    const listEl = document.getElementById("productShelfList");
    const countEl = document.getElementById("shelfCountNum");
    const items = state.products_state.items || [];
    const activeId = state.products_state.active_product_id || (items[0] && items[0].id) || "";
    const activeProd = state.products_state.active_product;
    if (countEl) countEl.textContent = String(items.length);
    const quickSel = document.getElementById("selTopQuickProduct");
    if (quickSel) {
      if (!items.length) {
        quickSel.innerHTML = `<option value="">暂无商品（请新建）</option><option value="__create_new_product__">+ 新建空白商品</option>`;
      } else {
        quickSel.innerHTML =
          items
            .map((item) => {
              const isAct = item.id === activeId;
              const pd = isAct && activeProd && activeProd.id === item.id ? activeProd : item;
              const dispName = String(pd.name || item.name || "").trim() || "未命名商品";
              const rc = item.ref_count ?? ((pd.ref_images && pd.ref_images.length) || 0);
              const sc = item.total_shots ?? ((pd.shots && pd.shots.length) || 0);
              return `<option value="${escapeHtml(item.id)}">${escapeHtml(dispName)} (${rc}图·${sc}镜)</option>`;
            })
            .join("") + `<option value="__create_new_product__">+ 新建空白商品</option>`;
        quickSel.value = activeId;
      }
    }

    if (!listEl) return;

    if (!items.length) {
      listEl.innerHTML = `<div style="padding:12px 8px; text-align:center; color:var(--ink-muted); font-size:11.5px;">暂无商品，请点击上方「+ 传主图建品」先传 1 张商品图上架</div>`;
      return;
    }

    listEl.innerHTML = items
      .map((item) => {
        const isActive = item.id === activeId;
        const prodDetail = isActive && activeProd && activeProd.id === item.id ? activeProd : item;
        const refs = (isActive && activeProd ? activeProd.ref_images : null) || [];
        const coverPath = item.cover || (refs[0] && refs[0].path) || "";
        const refCount = item.ref_count ?? refs.length ?? 0;
        const shotCount = item.total_shots ?? (prodDetail.shots ? prodDetail.shots.length : 0);
        const detailExtra = Math.max(0, refCount - 1);

        return `
        <div class="sku-card ${isActive ? "is-active" : ""}" data-prod-id="${escapeHtml(item.id)}">
          <div class="sku-main-row">
            <div class="sku-thumb" data-action="pick-hero" data-prod-id="${escapeHtml(item.id)}" title="点击直接上传或更换商品主图">
              ${
                coverPath
                  ? `<img src="${escapeHtml(fileUrl(coverPath))}" alt="" />`
                  : `<span>传主图</span>`
              }
              <span class="sku-thumb-upload-badge">${coverPath ? "换主图" : "传主图"}</span>
            </div>
            <div class="sku-meta">
              <div class="sku-name" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</div>
              <div class="sku-counts">${refCount ? `主图+细节 ${refCount}张` : "待传主图"} · 6槽 ${shotCount}镜</div>
            </div>
            <div class="sku-actions">
              <button type="button" class="icon-btn" data-action="del-sku" data-prod-id="${escapeHtml(item.id)}" title="删除该商品及独立素材库">×</button>
            </div>
          </div>
          <div class="sku-card-bottom">
            <button type="button" class="sku-detail-btn" data-action="open-details" data-prod-id="${escapeHtml(item.id)}">
              <span>细节图与卖点${detailExtra > 0 ? ` (+${detailExtra}张)` : ""}</span>
              <span>打开</span>
            </button>
          </div>
        </div>`;
      })
      .join("");
  }

  function renderTaskList() {
    const listEl = document.getElementById("taskShelfList");
    const countEl = document.getElementById("taskCountNum");
    if (!listEl) return;
    const allTasks = (state.tasks_state && state.tasks_state.items) || [];
    const activePid = state.products_state.active_product_id || "";
    const activeTid = (state.active_task && state.active_task.id) || (state.tasks_state && state.tasks_state.active_task_id) || "";
    const visible = state.taskScope === "product" && activePid ? allTasks.filter((t) => t.product_id === activePid) : allTasks;

    if (countEl) countEl.textContent = String(visible.length);

    if (!visible.length) {
      listEl.innerHTML = `<div style="padding:10px 8px; text-align:center; font-size:11.5px; color:var(--ink-muted);">当前商品暂无任务，点击右上「+ 新建」创建</div>`;
      return;
    }

    listEl.innerHTML = visible
      .map((t) => {
        const isAct = t.id === activeTid;
        const modeLbl = t.mode_label || "1:1 爆款复刻";
        return `
        <div class="task-card ${isAct ? "is-active" : ""}" data-task-id="${escapeHtml(t.id)}">
          <div class="task-row-top">
            <span class="task-name" title="${escapeHtml(t.name)}">${escapeHtml(t.name)}</span>
            <div class="task-actions">
              <button type="button" class="icon-btn" data-task-act="clone" data-task-id="${escapeHtml(t.id)}" title="复制此任务（共用同商品素材库，右侧模式与参数完全独立）">复制</button>
              <button type="button" class="icon-btn" data-task-act="rename" data-task-id="${escapeHtml(t.id)}" title="重命名任务">改名</button>
              <button type="button" class="icon-btn" data-task-act="delete" data-task-id="${escapeHtml(t.id)}" title="删除任务">×</button>
            </div>
          </div>
          <div class="task-row-sub">
            <span class="task-mode-badge">${escapeHtml(modeLbl)}</span>
            <span class="task-prod-tag" title="绑定共用素材库：${escapeHtml(t.product_name || "")}">${escapeHtml(t.product_name || "")}</span>
          </div>
        </div>`;
      })
      .join("");
  }

  /* ==================== Tab 3: Smart Remix Controls & 9:16 Canvas ==================== */
  function renderRemixSlotTable() {
    const tbody = document.getElementById("remixSlotTableBody");
    if (!tbody) return;
    const prod = getActiveProduct();
    const counts = (prod && prod.slot_counts) || {};
    const weights = (prod && prod.slot_weights) || {};

    tbody.innerHTML = SIX_SLOTS.map((slot) => {
      const cnt = counts[slot.id] ?? 0;
      const w = weights[slot.id] ?? slot.defaultWeight;
      return `
        <tr>
          <td><button type="button" class="link-btn" data-open-slot="${slot.id}" style="padding:0; font-weight:600; color:var(--ink-primary);">${escapeHtml(slot.label)}</button></td>
          <td class="tabular"><button type="button" class="link-btn tabular" data-open-slot="${slot.id}" title="点击预览与管理本槽位视频片段">${cnt} 段</button></td>
          <td>
            <input type="number" class="ctrl-input num-xs slot-weight-inp" data-slot="${slot.id}" value="${w}" min="0" max="100" />
            <span class="bar-label">%</span>
          </td>
          <td><span class="semantic-pill">${escapeHtml(slot.tag)}</span></td>
        </tr>`;
    }).join("");
  }

  function populatePresetsAndVoices() {
    const subPresets = (state.presets && state.presets.subtitles) || DEFAULT_SUBTITLE_PRESETS;
    const subHtml = Object.values(subPresets)
      .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`)
      .join("");
    ["selSubtitlePreset", "selCloneSubPreset"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.innerHTML = subHtml;
        el.value = state.settings.subtitle_preset || "ecom_yellow";
      }
    });

    const titlePresets = (state.presets && state.presets.titles) || {
      bold_pain_gold: { id: "bold_pain_gold", name: "上白下黄爆款双行（默认）" },
    };
    const titleSel = document.getElementById("selTitlePreset");
    if (titleSel) {
      titleSel.innerHTML = Object.values(titlePresets)
        .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`)
        .join("");
      titleSel.value = state.settings.title_preset || "bold_pain_gold";
    }

    // Built-in + Custom BGM Selector
    const bgmSel = document.getElementById("selBgmBuiltin");
    if (bgmSel) {
      const builtins = state.bgm_list || [];
      const curBgm = state.settings.bgm_path || "";
      const opts = [`<option value="">自动轮询内置高转化卡点曲</option>`];
      builtins.forEach((b) => {
        opts.push(`<option value="${escapeHtml(b.path)}">内置 · ${escapeHtml(b.name.replace(/\.mp3$/i, ""))}</option>`);
      });
      if (curBgm && !builtins.some((b) => b.path === curBgm)) {
        opts.push(`<option value="${escapeHtml(curBgm)}">自定义 · ${escapeHtml(basename(curBgm))}</option>`);
      }
      opts.push(`<option value="__off__">静音（不加背景音乐）</option>`);
      bgmSel.innerHTML = opts.join("");
      bgmSel.value = state.settings.bgm_enabled === false ? "__off__" : curBgm;
    }

    const voices = (state.voices_state && state.voices_state.voices) || [];
    const voiceHtml = voices
      .map((v) => `<option value="${escapeHtml(v.id)}">${escapeHtml(v.name || v.id)}</option>`)
      .join("");
    ["selVoiceId", "selCloneVoiceId"].forEach((id) => {
      const el = document.getElementById(id);
      if (el && voiceHtml) {
        el.innerHTML = voiceHtml;
        if (voices.some((v) => v.id === state.settings.voice_id)) {
          el.value = state.settings.voice_id;
        }
      }
    });

    const cloneProv = document.getElementById("selCloneTtsProvider");
    const mainProv = document.getElementById("selSpeechProvider");
    if (cloneProv && mainProv) {
      cloneProv.innerHTML = mainProv.innerHTML;
      cloneProv.value = state.settings.speech_provider || "auto_qwen_or_edge";
    }

    const qwenBadge = document.getElementById("qwenStatusBadge");
    if (qwenBadge && state.voices_state) {
      if (state.voices_state.qwen_available) {
        qwenBadge.textContent = "已复用瓜瓜本地 Qwen";
        qwenBadge.className = "card-tag tag-green";
      } else {
        qwenBadge.textContent = "自动探测 / 云端语音就绪";
        qwenBadge.className = "card-tag tag-blue";
      }
    }

    // Video profiles in Clone format bar
    const profSel = document.getElementById("selCloneVideoProfile");
    const profiles = (state.models_state && state.models_state.profiles) || [];
    const videoProfiles = profiles.filter((p) => !p.kind || p.kind === "video");
    if (profSel) {
      if (videoProfiles.length) {
        profSel.innerHTML = videoProfiles
          .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name || p.model || p.id)}</option>`)
          .join("");
        if (state.settings.clone && state.settings.clone.video_profile_id) {
          profSel.value = state.settings.clone.video_profile_id;
        }
      } else {
        profSel.innerHTML = `<option value="">WeNew · MiniMax H3 (1080p)</option>`;
      }
    }
  }

  function applySettingsToInputs() {
    const s = state.settings;
    // Format bar
    document.querySelectorAll("#segAspect .seg-btn").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.aspect === s.aspect);
    });
    document.getElementById("inpResW").value = s.width || 1080;
    document.getElementById("inpResH").value = s.height || 1920;
    document.querySelectorAll("#segFps .seg-btn").forEach((b) => {
      b.classList.toggle("is-active", Number(b.dataset.fps) === Number(s.fps || 30));
    });
    document.getElementById("selFitMode").value = s.fit || "cover";
    document.getElementById("chkQualityEnhance").checked = s.quality_enhance !== false;
    document.getElementById("chkHdrToSdr").checked = s.hdr_to_sdr !== false;
    document.getElementById("inpExportPrefix").value = s.prefix || "带货成片";
    document.getElementById("inpBatchCount").value = s.batch_count || 1;
    const inlineCnt = document.getElementById("inpRemixInlineCount");
    if (inlineCnt) inlineCnt.value = s.batch_count || 1;
    syncInlineAspectSelects(s.aspect || "9:16");
    document.getElementById("chkResumeSkip").checked = s.resume_skip_existing !== false;

    // Remix Card 01
    document.querySelectorAll("#segRemixSubmode .seg-btn").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.val === (s.remix_submode || "keep_intro_xy"));
    });
    updateRemixSubmodeVisibility();
    document.getElementById("inpKeepStart").value = Number(s.keep_start_sec || 0).toFixed(1);
    document.getElementById("inpKeepEnd").value = Number(s.keep_end_sec || 5).toFixed(1);
    document.getElementById("rngKeepStart").value = s.keep_start_sec || 0;
    document.getElementById("rngKeepEnd").value = s.keep_end_sec || 5;
    document.getElementById("lblRangeStart").textContent = Number(s.keep_start_sec || 0).toFixed(1) + "s";
    document.getElementById("lblRangeEnd").textContent = Number(s.keep_end_sec || 5).toFixed(1) + "s";
    document.getElementById("chkKeepIntroAudio").checked = s.keep_intro_audio !== false;
    document.getElementById("chkHorseRace3s").checked = Boolean(s.horse_race_3s);
    document.getElementById("chkOldTitleBlur").checked = Boolean(s.old_title_blur);
    document.getElementById("chkWatermarkRemover").checked = Boolean(s.watermark_remover && s.watermark_remover.enabled);
    document.getElementById("chkAntidupIntro").checked = s.antidup_intro !== false;
    document.getElementById("chkAntidupBody").checked = s.antidup_body !== false;
    document.getElementById("chkAutoMaskOldSub").checked = Boolean(s.old_subtitle_mask && s.old_subtitle_mask.enabled);

    // Narration
    document.getElementById("txtRemixNarration").value = s.narration_text || "";
    document.getElementById("txtStoryNarration").value = s.narration_text || "";
    runLocalComplianceHint(s.narration_text || "");

    // Voice & Subtitles & Packaging
    document.getElementById("selSpeechProvider").value = s.speech_provider || "auto_qwen_or_edge";
    const rate = Number(s.tts_rate_pct ?? 15);
    document.getElementById("rngTtsRate").value = rate;
    document.getElementById("lblTtsRate").textContent = (rate >= 0 ? "+" : "") + rate + "%";
    document.getElementById("lblCloneRate").textContent = "语速 " + (rate >= 0 ? "+" : "") + rate + "%";
    document.getElementById("chkTrimBreath").checked = s.trim_breath_pauses !== false;
    document.getElementById("inpVolIntro").value = s.intro_volume_pct ?? 100;
    document.getElementById("inpVolNarration").value = s.narration_volume_pct ?? 105;
    document.getElementById("inpVolBgm").value = s.bgm_volume_pct ?? 22;
    document.getElementById("chkDuckBgm").checked = s.duck_bgm !== false;
    document.getElementById("selAsrModel").value = s.asr_model || "large-v3-turbo";
    document.getElementById("inpHotwords").value = s.hotwords || "";

    document.getElementById("chkNoFrameDup").checked = s.no_frame_dup !== false;
    document.getElementById("chkAutoSplitLong").checked = s.auto_split_long !== false;
    const prevResEl = document.getElementById("selPreviewRes");
    if (prevResEl) prevResEl.value = s.preview_res || "540p";

    document.getElementById("chkSubRandomPreset").checked = Boolean(s.subtitle_random_preset);
    document.getElementById("selSubtitlePreset").value = s.subtitle_preset || "ecom_yellow";
    if (document.getElementById("selCloneSubPreset")) {
      document.getElementById("selCloneSubPreset").value = s.subtitle_preset || "ecom_yellow";
    }
    document.getElementById("inpSubtitleSize").value = s.subtitle_size || 54;
    document.getElementById("inpSubtitleY").value = s.subtitle_y_pct || 79;
    document.getElementById("chkAutoHighlight").checked = s.auto_highlight_keywords !== false;
    document.getElementById("chkFullSubtitles").checked = s.intro_subtitle_enabled !== false;

    const activeSubPreset =
      (state.presets && state.presets.subtitles && state.presets.subtitles[s.subtitle_preset]) ||
      DEFAULT_SUBTITLE_PRESETS[s.subtitle_preset] ||
      DEFAULT_SUBTITLE_PRESETS.ecom_yellow;
    const subColEl = document.getElementById("inpSubColor");
    const subOutEl = document.getElementById("inpSubOutlineColor");
    const subHiEl = document.getElementById("inpSubHiColor");
    if (subColEl) subColEl.value = s.subtitle_color || activeSubPreset.color || "#FFE63B";
    if (subOutEl) subOutEl.value = s.subtitle_outline_color || activeSubPreset.outline || "#111111";
    if (subHiEl) subHiEl.value = s.subtitle_highlight_color || activeSubPreset.highlight_color || "#FF3B30";

    const titles = Array.isArray(s.titles) ? s.titles : ["", "", ""];
    document.getElementById("chkTitlesEnabled").checked = Boolean(s.titles_enabled);
    document.getElementById("chkCloneTopTitle").checked = Boolean(s.titles_enabled);
    const titleSel = document.getElementById("selTitlePreset");
    if (titleSel && s.title_preset) titleSel.value = s.title_preset;
    document.getElementById("inpTitleLine1").value = titles[0] || "";
    document.getElementById("inpTitleLine2").value = titles[1] || "";
    document.getElementById("inpTitleLine3").value = titles[2] || "";
    document.getElementById("chkEmbedFirstCover").checked = s.embed_first_frame_cover !== false;
    document.getElementById("chkCloneEmbedCover").checked = s.embed_first_frame_cover !== false;
    document.getElementById("chkExportCover3x4").checked = Boolean(s.export_cover_3x4);
    document.getElementById("chkCloneSave3x4").checked = Boolean(s.export_cover_3x4);
    document.getElementById("inpBgmDisplay").value = basename(s.bgm_path) || "内置轻快种草配乐";
    document.getElementById("inpCloneBgmName").value = basename(s.bgm_path) || "内置轻快种草配乐";
    populatePresetsAndVoices();
    document.getElementById("chkBgmLockSingle").checked = s.bgm_lock_single !== false;
    document.getElementById("inpBgmStartSec").value = Number(s.bgm_start_sec || 0).toFixed(1);
    const chkSfx = document.getElementById("chkSfxEnabled");
    const chkCloneSfx = document.getElementById("chkCloneSfxEnabled");
    const selSfxP = document.getElementById("selSfxPreset");
    const inpSfxV = document.getElementById("inpSfxVolume");
    const chkVisG = document.getElementById("chkVisualEcomGrade");
    const chkCloneVisG = document.getElementById("chkCloneEcomGrade");
    if (chkSfx) chkSfx.checked = s.sfx_enabled !== false;
    if (chkCloneSfx) chkCloneSfx.checked = s.sfx_enabled !== false;
    if (selSfxP) selSfxP.value = s.sfx_preset || "full_4layer";
    if (inpSfxV) inpSfxV.value = Number(s.sfx_volume_pct ?? 80);
    if (chkVisG) chkVisG.checked = s.visual_ecom_grade !== false;
    if (chkCloneVisG) chkCloneVisG.checked = s.visual_ecom_grade !== false;

    const ca = s.cart_arrow || {};
    document.getElementById("chkCartArrowEnabled").checked = ca.enabled !== false;
    document.getElementById("chkCloneCartArrow").checked = ca.enabled !== false;
    document.getElementById("selCartArrowStyle").value = ca.style || "red_3d_arrow";
    const kwCount = String(ca.keywords || "")
      .split(/[,，\n]+/)
      .filter((x) => x.trim()).length;
    document.getElementById("btnOpenCtaKeywords").textContent = `触发词(${kwCount})`;

    const fw = s.floating_watermark || {};
    document.getElementById("chkFloatingWatermark").checked = fw.enabled !== false;
    document.getElementById("chkCloneWatermark").checked = fw.enabled !== false;
    document.getElementById("inpWatermarkText").value = fw.text || "正品严选";
    document.getElementById("inpCloneWatermarkText").value = fw.text || "正品严选";
    document.getElementById("selWatermarkMode").value = fw.mode || "random_drift";
    document.getElementById("inpWatermarkOpacity").value = Math.round(Number(fw.opacity ?? 0.42) * 100);

    // Illustration & Video Story
    document.getElementById("illusSourceName").textContent =
      basename(s.illustration_source_video) || "请选择真人出镜口播源视频";
    document.getElementById("inpIllusKeepSec").value = s.illustration_keep_intro_sec ?? 5.0;
    document.getElementById("rngIllusRatio").value = s.illustration_ratio_pct ?? 75;
    document.getElementById("lblIllusRatio").textContent = (s.illustration_ratio_pct ?? 75) + "%";
    document.querySelectorAll("#segIllusStyle .seg-btn").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.val === (s.illustration_style || "fullscreen"));
    });
    document.getElementById("chkIllusReplaceIntro").checked = Boolean(s.illustration_replace_intro);
    document.getElementById("inpIllusCustomIntro").value = basename(s.illustration_custom_intro);

    document.getElementById("storyIntroName").textContent =
      basename(s.story_intro_video) || "可选：前段动态视频片头 (未选择则纯图推拉成片)";
    document.getElementById("chkStoryKenBurns").checked = s.story_ken_burns !== false;

    syncStagePreviewFromSettings();
    renderTimelineFromState();
  }

  function updateRemixSubmodeVisibility() {
    const sub = state.settings.remix_submode || "keep_intro_xy";
    const srcRow = document.getElementById("remixSourcePickerRow");
    const rngRow = document.getElementById("remixDualRangeRow");
    const lbl = document.getElementById("remixSourceLabel");
    if (sub === "formula_6") {
      srcRow.hidden = true;
      rngRow.hidden = true;
    } else if (sub === "folder_batch") {
      srcRow.hidden = false;
      rngRow.hidden = false;
      lbl.textContent = basename(state.settings.folder_batch_dir) || "点击选择源视频文件夹";
    } else {
      srcRow.hidden = false;
      rngRow.hidden = false;
      lbl.textContent = basename(state.settings.keep_source_video) || "点击右侧选择原视频";
    }
  }

  function syncStagePreviewFromSettings() {
    const s = state.settings;
    const tl = s.text_layout || {};
    const titleBox = document.getElementById("stageOverlayTitle");
    const titles = Array.isArray(s.titles) ? s.titles : ["", "", ""];
    const tPreset =
      (state.presets && state.presets.titles && state.presets.titles[s.title_preset || "bold_pain_gold"]) || {};
    const tFont = s.title_font || tPreset.font || "ZCOOL QingKe HuangYou";

    if (titleBox) {
      titleBox.hidden = !s.titles_enabled;
      const topPct = tl.top_y ? Math.round(tl.top_y * 100) : s.title_y_pct || 10;
      titleBox.style.top = topPct + "%";
      titleBox.style.fontFamily = `'${tFont}','Microsoft YaHei',sans-serif`;
      [1, 2, 3].forEach((idx) => {
        const el = document.getElementById(`stageTitleL${idx}`);
        if (!el) return;
        el.textContent = titles[idx - 1] || "";
        el.style.fontFamily = `'${tFont}','Microsoft YaHei',sans-serif`;
        const lcfg = tPreset[`line${idx}`];
        if (lcfg) {
          el.style.color = lcfg.color || "#FFFFFF";
          const outCol = lcfg.outline || "#111111";
          const outW = Math.max(1.2, Math.min(4.2, Number(lcfg.outline_width ?? 4) * 0.6));
          el.style.paintOrder = "stroke fill";
          el.style.webkitTextStroke = `${outW.toFixed(1)}px ${outCol}`;
          el.style.textShadow = "0 1.5px 3px rgba(0,0,0,0.45)";
        }
      });
    }

    const wm = document.getElementById("stageWatermark");
    if (wm) {
      const fw = s.floating_watermark || {};
      wm.hidden = fw.enabled === false;
      wm.textContent = fw.text || "正品严选";
      wm.style.opacity = String(fw.opacity ?? 0.42);
    }

    const maskEl = document.getElementById("stageBlurMask");
    if (maskEl) {
      const m = s.old_subtitle_mask || {};
      maskEl.hidden = !m.enabled;
      maskEl.style.left = (Number(m.x ?? 0.08) * 100).toFixed(1) + "%";
      maskEl.style.top = (Number(m.y ?? 0.72) * 100).toFixed(1) + "%";
      maskEl.style.width = (Number(m.w ?? 0.84) * 100).toFixed(1) + "%";
      maskEl.style.height = (Number(m.h ?? 0.12) * 100).toFixed(1) + "%";
    }

    const subPresetObj = Object.assign(
      {},
      (state.presets && state.presets.subtitles && state.presets.subtitles[s.subtitle_preset]) ||
        DEFAULT_SUBTITLE_PRESETS[s.subtitle_preset] ||
        DEFAULT_SUBTITLE_PRESETS.ecom_yellow
    );
    const subFont = s.subtitle_font || subPresetObj.font || "Microsoft YaHei";
    const subCol = s.subtitle_color || subPresetObj.color || "#FFE63B";
    const subOut = s.subtitle_outline_color || subPresetObj.outline || "#111111";
    const subHi = s.subtitle_highlight_color || subPresetObj.highlight_color || "#FF3B30";
    const bgOp = Number(subPresetObj.bg_opacity || 0);

    // Update Card 05 True Font Trigger & Live Inline Swatch
    const fontLblEl = document.getElementById("lblSubtitleFontSample");
    if (fontLblEl) {
      const friendly =
        window.GuaModals && typeof window.GuaModals.resolveFontLabel === "function"
          ? window.GuaModals.resolveFontLabel(subFont)
          : subFont;
      fontLblEl.textContent = `${friendly} · 把卖点讲透`;
      fontLblEl.style.fontFamily = `'${subFont}','Microsoft YaHei',sans-serif`;
    }

    const inlineSwatch = document.getElementById("inlineSubSwatch");
    if (inlineSwatch && window.GuaModals && typeof window.GuaModals.renderSubtitlePreviewHtml === "function") {
      inlineSwatch.innerHTML = window.GuaModals.renderSubtitlePreviewHtml(subPresetObj, {
        font: subFont,
        color: subCol,
        outline: subOut,
        highlight_color: subHi,
      });
    }

    const subBox = document.getElementById("stageSubtitleBox");
    const subTxt = document.getElementById("stageSubtitleText");
    if (subBox && subTxt) {
      subBox.hidden = s.subtitle_enabled === false;
      subBox.style.top = (s.subtitle_y_pct || 72) + "%";
      subTxt.style.fontFamily = `'${subFont}','Microsoft YaHei',sans-serif`;
      subTxt.style.color = subCol;
      if (bgOp > 0.02) {
        subTxt.style.background = subPresetObj.bg_color || "#111827";
        subTxt.style.padding = "3px 10px";
        subTxt.style.borderRadius = "6px";
        subTxt.style.webkitTextStroke = "0px transparent";
        subTxt.style.textShadow = "none";
      } else {
        subTxt.style.background = "transparent";
        subTxt.style.padding = "0";
        subTxt.style.paintOrder = "stroke fill";
        subTxt.style.webkitTextStroke = `${Math.max(1.2, Math.min(4.2, Number(subPresetObj.outline_width ?? 4) * 0.62)).toFixed(1)}px ${subOut}`;
        subTxt.style.textShadow = "0 1.5px 3px rgba(0,0,0,0.48)";
      }
      const em = subTxt.querySelector("em");
      if (em) {
        em.style.color = subHi;
        em.style.paintOrder = "stroke fill";
      }
    }

    const arrowEl = document.getElementById("stageCartArrow");
    if (arrowEl) {
      arrowEl.hidden = !(s.cart_arrow && s.cart_arrow.enabled !== false);
      if (window.GuaModals && typeof window.GuaModals.renderCartGuideBadgeHtml === "function") {
        arrowEl.innerHTML = window.GuaModals.renderCartGuideBadgeHtml((s.cart_arrow && s.cart_arrow.style) || "red_3d_arrow");
      }
    }
  }

  /* ==================== Interactive Dragging & Double-Click Hot-Patch on 9:16 Stage ==================== */
  function bindStageInteractions() {
    const viewport = document.getElementById("remixPhoneViewport");
    const titleBox = document.getElementById("stageOverlayTitle");
    const maskBox = document.getElementById("stageBlurMask");
    const subBox = document.getElementById("stageSubtitleBox");
    const subTxt = document.getElementById("stageSubtitleText");
    if (!viewport) return;

    function attachDrag(el, onMovePct) {
      if (!el) return;
      el.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        const rect = viewport.getBoundingClientRect();
        const startX = e.clientX;
        const startY = e.clientY;
        const origLeft = el.offsetLeft;
        const origTop = el.offsetTop;

        function move(ev) {
          const nx = Math.max(0, Math.min(rect.width - el.offsetWidth, origLeft + (ev.clientX - startX)));
          const ny = Math.max(0, Math.min(rect.height - el.offsetHeight, origTop + (ev.clientY - startY)));
          onMovePct(nx / rect.width, ny / rect.height);
        }
        function up() {
          window.removeEventListener("mousemove", move);
          window.removeEventListener("mouseup", up);
        }
        window.addEventListener("mousemove", move);
        window.addEventListener("mouseup", up);
      });
    }

    attachDrag(titleBox, (_xp, yp) => {
      const yPct = Math.round(Math.max(4, Math.min(42, yp * 100)));
      state.settings.title_y_pct = yPct;
      scheduleSaveSettings({ title_y_pct: yPct });
    });

    attachDrag(maskBox, (xp, yp) => {
      const m = state.settings.old_subtitle_mask || {};
      m.x = Number(xp.toFixed(3));
      m.y = Number(yp.toFixed(3));
      scheduleSaveSettings({ old_subtitle_mask: m });
    });

    // Double-click subtitle inline edit -> preview_patch_caption
    if (subBox && subTxt) {
      subBox.addEventListener("dblclick", (e) => {
        e.stopPropagation();
        const currentPlain = subTxt.textContent.trim();
        const inp = document.createElement("input");
        inp.type = "text";
        inp.className = "ctrl-input";
        inp.style.width = "92%";
        inp.style.textAlign = "center";
        inp.style.fontWeight = "700";
        inp.value = currentPlain;
        subTxt.hidden = true;
        subBox.appendChild(inp);
        inp.focus();
        inp.select();

        let committed = false;
        async function commit() {
          if (committed) return;
          committed = true;
          const nextText = inp.value.trim() || currentPlain;
          inp.remove();
          subTxt.hidden = false;
          subTxt.textContent = nextText;
          try {
            const res = await rpc("preview_patch_caption", {
              index: state.currentCaptionIndex || 0,
              old_text: currentPlain,
              text: nextText,
              product_id: state.products_state.active_product_id,
            });
            if (res && res.settings && res.settings.narration_text) {
              state.settings.narration_text = res.settings.narration_text;
              document.getElementById("txtRemixNarration").value = res.settings.narration_text;
            }
            if (res && res.video_path) {
              loadPreviewVideo(res.video_path);
            }
            toast("已热补丁更新画面字幕与预览视频");
          } catch (_err) {
            /* toast handled by rpc */
          }
        }

        inp.addEventListener("keydown", (ke) => {
          if (ke.key === "Enter") commit();
          if (ke.key === "Escape") {
            committed = true;
            inp.remove();
            subTxt.hidden = false;
          }
        });
        inp.addEventListener("blur", commit);
      });
    }
  }

  async function loadPreviewVideo(videoPath) {
    const vid = document.getElementById("remixPreviewVideo");
    if (!vid || !videoPath) return;
    let playPath = videoPath;
    let coverPath = "";
    if (!/\.webm($|\?)/i.test(String(videoPath))) {
      try {
        const prev = await rpc("ensure_web_preview", { video_path: videoPath }, { silent: true });
        if (prev && prev.preview_video_path) playPath = prev.preview_video_path;
        if (prev && prev.cover_path) coverPath = prev.cover_path;
      } catch (_e) {
        /* fallback to raw path */
      }
    }
    if (coverPath) {
      vid.setAttribute("poster", fileUrl(coverPath));
    }
    const base = fileUrl(playPath);
    vid.src = base + (base.includes("?") ? "&t=" : "?t=") + Date.now();
    vid.load();
    vid.play().catch(() => {});
  }

  /* ==================== Local + RPC Compliance Helper ==================== */
  function localScanText(text) {
    const src = String(text || "");
    const hits = [];
    let safe = src;
    Object.keys(LOCAL_COMPLIANCE_LEXICON)
      .sort((a, b) => b.length - a.length)
      .forEach((term) => {
        if (safe.includes(term)) {
          const rep = LOCAL_COMPLIANCE_LEXICON[term];
          hits.push({ term, replacement: rep });
          safe = safe.split(term).join(rep);
        }
      });
    return { ok: hits.length === 0, hit_count: hits.length, hits, safe_text: safe };
  }

  async function scanComplianceSmart(text) {
    try {
      return await rpc("compliance_scan", { text }, { silent: true });
    } catch (_e) {
      return localScanText(text);
    }
  }

  function runLocalComplianceHint(text) {
    const statusEl = document.getElementById("remixComplianceStatus");
    const btnSan = document.getElementById("btnRemixSanitizeNow");
    if (!statusEl || !btnSan) return;
    const res = localScanText(text);
    if (res.hit_count > 0) {
      statusEl.style.color = "var(--accent-red)";
      statusEl.textContent = `检出 ${res.hit_count} 处违禁极限词：${res.hits.map((h) => h.term).join("、")}`;
      btnSan.hidden = false;
      btnSan.onclick = () => {
        document.getElementById("txtRemixNarration").value = res.safe_text;
        scheduleSaveSettings({ narration_text: res.safe_text });
        runLocalComplianceHint(res.safe_text);
        toast("已一键平替违禁极限词");
      };
    } else {
      statusEl.style.color = "var(--accent-green-ink)";
      statusEl.textContent = "广告法扫描通过 · 数字与卖点自动高亮";
      btnSan.hidden = true;
    }
  }

  /* ==================== Tab 4 (Illustration), Tab 5 (Video Story), Tab 6 (Library) ==================== */
  function renderIllustrationSlotPreview() {
    const box = document.getElementById("illusSlotPreviewBox");
    const sum = document.getElementById("illusShotPoolSummary");
    const prod = getActiveProduct();
    if (!box) return;
    const shots = (prod && prod.shots) || [];
    if (sum) sum.textContent = `共 ${shots.length} 段特写镜头就绪`;

    box.innerHTML = SIX_SLOTS.map((slot) => {
      const matched = shots.filter((s) => s.slot === slot.id);
      return `
        <div data-open-slot="${slot.id}" style="padding:8px 10px; border:1px solid var(--border-hairline); border-radius:6px; background:var(--bg-subtle); display:flex; align-items:center; justify-content:space-between; cursor:pointer;" title="点击打开并播放本槽位特写视频">
          <div>
            <strong style="color:var(--ink-primary);">${escapeHtml(slot.label)}</strong>
            <span class="bar-label" style="margin-left:8px;">${escapeHtml(slot.tag)}</span>
          </div>
          <span class="card-tag ${matched.length ? "tag-green" : ""}">${matched.length} 段可用 · 预览</span>
        </div>`;
    }).join("");
  }

  function renderStoryImagesGrid() {
    const grid = document.getElementById("storyImageGrid");
    const cntEl = document.getElementById("storyImgCount");
    const imgs = state.settings.story_images || [];
    if (cntEl) cntEl.textContent = String(imgs.length);
    if (!grid) return;

    if (!imgs.length) {
      grid.innerHTML = `<div style="grid-column:1/-1; padding:28px; text-align:center; color:var(--ink-muted);">点击左侧「直接载入当前商品主图」或「+ 批量上传商品图 / 九宫格」</div>`;
      return;
    }
    grid.innerHTML = imgs
      .map(
        (p, idx) => `
      <div class="shot-card">
        <div class="shot-video-box" style="height:120px;">
          <img src="${escapeHtml(fileUrl(p))}" alt="" style="width:100%; height:100%; object-fit:cover;" />
          <span class="shot-kind-badge">#${idx + 1}</span>
        </div>
        <div class="shot-body" style="flex-direction:row; align-items:center; justify-content:space-between;">
          <span class="bar-label" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(basename(p))}</span>
          <button type="button" class="icon-btn" data-remove-story-idx="${idx}" title="移除">×</button>
        </div>
      </div>`
      )
      .join("");
  }

  function renderLibraryGrid() {
    const grid = document.getElementById("libraryShotGrid");
    if (!grid) return;
    const prod = getActiveProduct();
    const allShots = (prod && prod.shots) || [];
    const filter = state.libraryFilterSlot || "all";
    const visible = filter === "all" ? allShots : allShots.filter((s) => s.slot === filter);

    if (!visible.length) {
      grid.innerHTML = `<div style="grid-column:1/-1; padding:36px; text-align:center; color:var(--ink-muted);">当前筛选槽位暂无镜头，可拖拽实拍视频导入，或通过「AI 爆款复刻」无字底片自动入库</div>`;
      return;
    }

    grid.innerHTML = visible
      .map((shot) => {
        const kwText = (shot.keywords || []).join(", ");
        const opts = SIX_SLOTS.map(
          (sl) => `<option value="${sl.id}" ${shot.slot === sl.id ? "selected" : ""}>${escapeHtml(sl.label)}</option>`
        ).join("");
        return `
        <div class="shot-card" data-shot-id="${escapeHtml(shot.id)}">
          <div class="shot-video-box">
            <video src="${escapeHtml(fileUrl(shot.preview_video_path || shot.path))}" data-raw-video="${escapeHtml(shot.path || "")}" ${shot.thumb_path ? `poster="${escapeHtml(fileUrl(shot.thumb_path))}"` : ""} muted loop preload="metadata"></video>
            <span class="shot-kind-badge">${shot.source_kind === "ai_clean" ? "AI无字底片" : "实拍拆镜"}</span>
            <span class="shot-dur-badge">${Number(shot.duration || 0).toFixed(1)}s</span>
          </div>
          <div class="shot-body">
            <div style="display:flex; gap:5px; align-items:center;">
              <select class="ctrl-select lib-shot-slot" data-shot-id="${escapeHtml(shot.id)}" style="flex:1; height:25px;">${opts}</select>
              <button type="button" class="btn btn-xs btn-danger-ghost lib-shot-del" data-shot-id="${escapeHtml(shot.id)}">删除</button>
            </div>
            <input type="text" class="ctrl-input lib-shot-kw" data-shot-id="${escapeHtml(shot.id)}" value="${escapeHtml(kwText)}" placeholder="绑定卖点触发词 (逗号分隔)" style="height:25px;" />
          </div>
        </div>`;
      })
      .join("");

    // Hover play preview + QtWebEngine WebM fallback
    grid.querySelectorAll(".shot-video-box video").forEach((v) => {
      const rawVid = v.getAttribute("data-raw-video") || "";
      if (rawVid && !/\.webm($|\?)/i.test(rawVid)) {
        rpc("ensure_web_preview", { video_path: rawVid }, { silent: true })
          .then((res) => {
            if (!res || !v.isConnected) return;
            if (res.cover_path && !v.getAttribute("poster")) {
              v.setAttribute("poster", fileUrl(res.cover_path));
            }
            if (res.preview_video_path) {
              v.src = fileUrl(res.preview_video_path);
            }
          })
          .catch(() => {});
      }
      v.parentElement.addEventListener("mouseenter", () => v.play().catch(() => {}));
      v.parentElement.addEventListener("mouseleave", () => {
        v.pause();
        v.currentTime = 0;
      });
    });
  }

  /* ==================== Global Action Undo / Redo Stack (Ctrl+Z / Ctrl+Y) ==================== */
  const MAX_UNDO_HISTORY = 40;
  const undoStack = [];
  const redoStack = [];

  function pushUndo(entry) {
    if (!entry || typeof entry.undo !== "function") return;
    undoStack.push({
      scope: String(entry.scope || state.settings.active_mode || "global"),
      label: String(entry.label || "上一步操作"),
      undo: entry.undo,
      redo: typeof entry.redo === "function" ? entry.redo : null,
    });
    if (undoStack.length > MAX_UNDO_HISTORY) undoStack.shift();
    redoStack.length = 0;
    syncTimelineUndoBtn();
  }

  function canUndo(scopeFilter = "") {
    if (!undoStack.length) return false;
    if (!scopeFilter) return true;
    return undoStack.some((x) => x.scope === scopeFilter);
  }

  function syncTimelineUndoBtn() {
    const undoBtn = document.getElementById("btnUndoTimelineCut");
    if (!undoBtn) return;
    undoBtn.hidden = !canUndo("timeline");
  }

  function undoLast(scopeFilter = "") {
    let idx = undoStack.length - 1;
    if (scopeFilter) {
      while (idx >= 0 && undoStack[idx].scope !== scopeFilter) idx--;
    }
    if (idx < 0) return false;
    const item = undoStack.splice(idx, 1)[0];
    try {
      item.undo();
      if (item.redo) redoStack.push(item);
      toast(`已撤回：${item.label}`);
    } catch (_e) {
      /* isolate undo error */
    }
    syncTimelineUndoBtn();
    return true;
  }

  function redoLast() {
    if (!redoStack.length) return false;
    const item = redoStack.pop();
    if (!item || typeof item.redo !== "function") return false;
    try {
      item.redo();
      undoStack.push(item);
      toast(`已重做：${item.label}`);
    } catch (_e) {
      /* isolate redo error */
    }
    syncTimelineUndoBtn();
    return true;
  }

  function isEditableTextTarget(el) {
    if (!el || !el.tagName) return false;
    if (el.isContentEditable) return true;
    const tag = el.tagName.toUpperCase();
    if (tag === "TEXTAREA") return true;
    if (tag === "INPUT") {
      const tp = String(el.type || "text").toLowerCase();
      return !["checkbox", "radio", "range", "button", "submit", "reset", "file", "color"].includes(tp);
    }
    return false;
  }

  function bindGlobalUndoShortcuts() {
    window.addEventListener("keydown", (e) => {
      const mod = e.ctrlKey || e.metaKey;
      const key = String(e.key || "").toLowerCase();

      // Priority 0: preserve native text editing undo inside inputs & textareas
      if (isEditableTextTarget(e.target)) return;

      // Priority 1: Circle Inpaint canvas modal stroke undo when open
      const inpaintCanvas = document.getElementById("cv2CellInpaintCanvas");
      if (mod && !e.shiftKey && key === "z" && inpaintCanvas && inpaintCanvas.offsetParent !== null && typeof inpaintCanvas.__cv2UndoStroke === "function") {
        if (inpaintCanvas.__cv2UndoStroke()) {
          e.preventDefault();
          return;
        }
      }

      if (mod && !e.shiftKey && key === "z") {
        if (undoLast()) {
          e.preventDefault();
        }
        return;
      }
      if ((mod && key === "y") || (mod && e.shiftKey && key === "z")) {
        if (redoLast()) {
          e.preventDefault();
        }
        return;
      }
      if (e.key === "Escape") {
        const backdrop = document.getElementById("modalBackdrop");
        const dock = document.getElementById("multiTrackDock");
        if ((!backdrop || backdrop.hidden) && dock && !dock.hidden) {
          const curCuts = Array.isArray(state.settings.timeline_cuts) ? state.settings.timeline_cuts : [];
          if (curCuts.length > 0) {
            clearTimelineCuts();
            e.preventDefault();
          }
        }
      }
    });
  }

  /* ==================== Multi-Track Timeline with Range Trim (Zero-Overlap + 1-Click Deselect) ==================== */
  function normalizeTimelineCuts(rawCuts, totalSec) {
    const cap = Math.max(10, Number(totalSec || state.timelineTotalSec || 34));
    if (!Array.isArray(rawCuts) || !rawCuts.length) return [];
    const cleaned = [];
    for (const pair of rawCuts) {
      if (!Array.isArray(pair) || pair.length < 2) continue;
      const a = Math.max(0, Math.min(cap, Number(pair[0]) || 0));
      const b = Math.max(0, Math.min(cap, Number(pair[1]) || 0));
      const lo = Math.min(a, b);
      const hi = Math.max(a, b);
      if (hi - lo >= 0.35) {
        cleaned.push([Number(lo.toFixed(2)), Number(hi.toFixed(2))]);
      }
    }
    if (!cleaned.length) return [];
    cleaned.sort((p1, p2) => p1[0] - p2[0] || p1[1] - p2[1]);
    const merged = [cleaned[0]];
    for (let i = 1; i < cleaned.length; i++) {
      const prev = merged[merged.length - 1];
      const cur = cleaned[i];
      // Merge overlapping or touching intervals (<= 0.08s gap) so boxes NEVER stack multiple layers!
      if (cur[0] <= prev[1] + 0.08) {
        prev[1] = Number(Math.max(prev[1], cur[1]).toFixed(2));
      } else {
        merged.push(cur);
      }
    }
    return merged;
  }

  function applyTimelineCutsDirect(nextCuts) {
    const total = Math.max(10, Number(state.timelineTotalSec || 34));
    const merged = normalizeTimelineCuts(nextCuts, total);
    scheduleSaveSettings({ timeline_cuts: merged });
    syncTimelineUndoBtn();
  }

  function setTimelineCutsWithUndo(nextCuts, actionLabel) {
    const total = Math.max(10, Number(state.timelineTotalSec || 34));
    const prevSnap = normalizeTimelineCuts(state.settings.timeline_cuts || [], total).map((p) => [p[0], p[1]]);
    const nextSnap = normalizeTimelineCuts(nextCuts, total).map((p) => [p[0], p[1]]);
    if (JSON.stringify(prevSnap) === JSON.stringify(nextSnap)) return nextSnap;
    pushUndo({
      scope: "timeline",
      label: actionLabel || "时间线裁切段变更",
      undo: () => applyTimelineCutsDirect(prevSnap.map((p) => [p[0], p[1]])),
      redo: () => applyTimelineCutsDirect(nextSnap.map((p) => [p[0], p[1]])),
    });
    applyTimelineCutsDirect(nextSnap);
    return nextSnap;
  }

  function removeTimelineCutAt(cutIdx) {
    const total = Math.max(10, Number(state.timelineTotalSec || 34));
    const cur = normalizeTimelineCuts(state.settings.timeline_cuts || [], total);
    const idx = Number(cutIdx);
    if (!Number.isInteger(idx) || idx < 0 || idx >= cur.length) return;
    const removed = cur[idx];
    const next = cur.filter((_, i) => i !== idx);
    setTimelineCutsWithUndo(next, `取消裁除段 ${removed[0].toFixed(1)}s–${removed[1].toFixed(1)}s`);
    toast(`已取消选择裁除段 ${removed[0].toFixed(1)}s – ${removed[1].toFixed(1)}s（按 Ctrl+Z 可撤回）`);
  }

  function clearTimelineCuts() {
    const total = Math.max(10, Number(state.timelineTotalSec || 34));
    const cur = normalizeTimelineCuts(state.settings.timeline_cuts || [], total);
    if (!cur.length) return;
    setTimelineCutsWithUndo([], `清除全部 ${cur.length} 段裁切区间`);
    toast("已清除时间轴裁切区间（按 Ctrl+Z 可撤回）");
  }

  function renderTimelineFromState() {
    const s = state.settings;
    const total = Math.max(10, Number(state.timelineTotalSec || 34));
    const rawCuts = Array.isArray(s.timeline_cuts) ? s.timeline_cuts : [];
    const cuts = normalizeTimelineCuts(rawCuts, total);
    // Auto-heal any legacy multi-layer stacked overlapping cuts in memory
    if (rawCuts.length !== cuts.length) {
      s.timeline_cuts = cuts;
    }
    const cutStart = Number(s.keep_start_sec || 0).toFixed(1);
    const cutEnd = Number(s.keep_end_sec || 5).toFixed(1);

    const rulerCut = document.getElementById("rulerCutPoint");
    const rulerTot = document.getElementById("rulerTotalDur");
    if (rulerCut) rulerCut.textContent = `00:0${cutEnd} (切入点)`;
    if (rulerTot) rulerTot.textContent = `00:${total.toFixed(1).padStart(4, "0")}`;

    const firstClip = document.querySelector("#trackLaneVideo .t-clip");
    if (firstClip) {
      firstClip.textContent =
        s.remix_submode === "formula_6" ? "01 开头钩子·首帧吸睛" : `原片黄金头 ${cutStart}–${cutEnd}s`;
    }

    const bgmClip = document.getElementById("trackClipBgm");
    if (bgmClip) {
      bgmClip.textContent = `BGM: ${basename(s.bgm_path) || "内置轻快种草配乐"} (第 ${Number(s.bgm_start_sec || 0).toFixed(1)}s 切入 · 自动闪避)`;
    }

    const overlayHost = document.getElementById("timelineTrimOverlays");
    const badge = document.getElementById("timelineTrimBadge");
    const clearBtn = document.getElementById("btnClearTimelineCuts");
    syncTimelineUndoBtn();
    if (!overlayHost) return;

    if (!cuts.length) {
      overlayHost.innerHTML = "";
      if (badge) badge.hidden = true;
      if (clearBtn) clearBtn.hidden = true;
      return;
    }

    if (badge) {
      badge.hidden = false;
      badge.textContent = `已框选裁除 ${cuts.length} 段`;
    }
    if (clearBtn) clearBtn.hidden = false;

    overlayHost.innerHTML = cuts
      .map(([a, b], idx) => {
        const leftPct = Math.max(0, Math.min(100, (a / total) * 100));
        const widthPct = Math.max(1, Math.min(100 - leftPct, ((b - a) / total) * 100));
        return `<div class="timeline-trim-selection" data-cut-idx="${idx}" data-cut-start="${a.toFixed(1)}" data-cut-end="${b.toFixed(1)}" style="left:calc(82px + (100% - 82px) * ${(leftPct / 100).toFixed(4)}); width:calc((100% - 82px) * ${(widthPct / 100).toFixed(4)});" title="单击即可取消选择此裁切段 (${a.toFixed(1)}s – ${b.toFixed(1)}s)"><span class="timeline-trim-pill">${a.toFixed(1)}–${b.toFixed(1)}s ×</span></div>`;
      })
      .join("");
  }

  function bindTimelineRangeTrim() {
    const area = document.getElementById("timelineTracksArea");
    if (!area) return;
    const labelColPx = 82;

    area.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      const clickedCutEl = e.target && e.target.closest ? e.target.closest(".timeline-trim-selection[data-cut-idx]") : null;
      const clickedPill = e.target && e.target.closest ? e.target.closest(".timeline-trim-pill") : null;
      if (clickedPill && clickedCutEl) {
        e.preventDefault();
        e.stopPropagation();
        removeTimelineCutAt(Number(clickedCutEl.dataset.cutIdx));
        return;
      }

      const rect = area.getBoundingClientRect();
      const laneWidth = rect.width - labelColPx;
      if (laneWidth <= 40 || e.clientX - rect.left < labelColPx) return;

      const startClientX = e.clientX;
      const total = Math.max(10, Number(state.timelineTotalSec || 34));
      const startRatio = Math.max(0, Math.min(1, (e.clientX - rect.left - labelColPx) / laneWidth));
      let endRatio = startRatio;
      let maxMovedPx = 0;
      let tempBox = null;

      function ensureTempBox() {
        if (!tempBox) {
          area.classList.add("is-dragging");
          tempBox = document.createElement("div");
          tempBox.className = "timeline-trim-selection is-temp";
          area.appendChild(tempBox);
        }
      }

      function updateTemp() {
        if (!tempBox) return;
        const r1 = Math.min(startRatio, endRatio);
        const r2 = Math.max(startRatio, endRatio);
        tempBox.style.left = labelColPx + r1 * laneWidth + "px";
        tempBox.style.width = Math.max(2, (r2 - r1) * laneWidth) + "px";
      }

      function onMove(ev) {
        const dx = Math.abs(ev.clientX - startClientX);
        if (dx > maxMovedPx) maxMovedPx = dx;
        if (maxMovedPx >= 6) {
          ensureTempBox();
          endRatio = Math.max(0, Math.min(1, (ev.clientX - rect.left - labelColPx) / laneWidth));
          updateTemp();
        }
      }
      function onUp() {
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
        area.classList.remove("is-dragging");
        if (tempBox) tempBox.remove();

        // Single click (< 6px drag) on an existing red trim box -> immediately deselect/remove it!
        if (maxMovedPx < 6) {
          if (clickedCutEl) {
            removeTimelineCutAt(Number(clickedCutEl.dataset.cutIdx));
          }
          return;
        }

        const r1 = Math.min(startRatio, endRatio);
        const r2 = Math.max(startRatio, endRatio);
        if ((r2 - r1) * total >= 0.4) {
          const cutPair = [Number((r1 * total).toFixed(2)), Number((r2 * total).toFixed(2))];
          const prevCuts = normalizeTimelineCuts(state.settings.timeline_cuts || [], total);
          const merged = setTimelineCutsWithUndo([...prevCuts, cutPair], `框选裁除 ${cutPair[0]}s–${cutPair[1]}s`);
          toast(`已框选裁除区间 ${cutPair[0]}s – ${cutPair[1]}s（重叠段已自动合并为 ${merged.length} 段 · 单击红框可取消）`);
        }
      }
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });

    const clearBtn = document.getElementById("btnClearTimelineCuts");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => clearTimelineCuts());
    }
    const undoBtn = document.getElementById("btnUndoTimelineCut");
    if (undoBtn) {
      undoBtn.addEventListener("click", () => undoLast("timeline"));
    }
  }

  /* ==================== Live Job Progress Footer & Async Completion Router ==================== */
  let footerAutoResetTimer = null;

  function resetJobFooterToIdle() {
    if (footerAutoResetTimer) {
      clearTimeout(footerAutoResetTimer);
      footerAutoResetTimer = null;
    }
    state.activeJobStatus = "idle";
    const titleEl = document.getElementById("jobQueueTitle");
    const cntEl = document.getElementById("jobCountText");
    const barEl = document.getElementById("jobProgressBar");
    const pctEl = document.getElementById("jobPctText");
    const stepEl = document.getElementById("jobStepDetail");
    const btnPause = document.getElementById("btnJobPause");
    const btnStop = document.getElementById("btnJobStop");
    const btnDismiss = document.getElementById("btnJobDismiss");
    if (titleEl) titleEl.textContent = "任务管线状态";
    if (cntEl) cntEl.textContent = "就绪";
    if (barEl) {
      barEl.style.width = "0%";
      barEl.style.background = "";
    }
    if (pctEl) pctEl.textContent = "0%";
    if (stepEl) stepEl.textContent = "等待提交 1:1 爆款复刻或一刀不剪裂变任务";
    if (btnPause) btnPause.disabled = true;
    if (btnStop) btnStop.disabled = true;
    if (btnDismiss) btnDismiss.hidden = true;
  }

  function updateJobFooter(job) {
    if (!job) return;
    const jid = job.job_id || job.id || "";
    if (jid) state.activeJobId = jid;

    const titleEl = document.getElementById("jobQueueTitle");
    const cntEl = document.getElementById("jobCountText");
    const barEl = document.getElementById("jobProgressBar");
    const pctEl = document.getElementById("jobPctText");
    const stepEl = document.getElementById("jobStepDetail");
    const btnPause = document.getElementById("btnJobPause");
    const btnStop = document.getElementById("btnJobStop");
    const btnDismiss = document.getElementById("btnJobDismiss");

    const pct = Math.max(0, Math.min(100, Math.round(Number(job.percent ?? job.progress ?? 0))));
    const statusMap = { running: "运行中", completed: "已完成", done: "已完成", failed: "失败", cancelled: "已取消" };
    const st = String(job.status || "running");
    state.activeJobStatus = st;
    const running = st === "running";

    if (running) {
      if (footerAutoResetTimer) {
        clearTimeout(footerAutoResetTimer);
        footerAutoResetTimer = null;
      }
      if (btnDismiss) btnDismiss.hidden = true;
    } else if (st === "completed" || st === "done" || st === "failed" || st === "cancelled") {
      if (btnDismiss) btnDismiss.hidden = false;
      if (footerAutoResetTimer) clearTimeout(footerAutoResetTimer);
      footerAutoResetTimer = setTimeout(() => {
        if (state.activeJobStatus !== "running") {
          resetJobFooterToIdle();
        }
      }, st === "failed" ? 16000 : 12000);
    }

    if (titleEl && job.title) titleEl.textContent = job.title;
    if (cntEl) {
      if (job.done !== undefined && job.total !== undefined && Number(job.total) > 0) {
        cntEl.textContent = `${running ? "进度" : "已完成"} ${job.done} / ${job.total} 条`;
      } else {
        cntEl.textContent = statusMap[st] || st || "运行中";
      }
    }
    if (barEl) {
      barEl.style.width = pct + "%";
      barEl.style.background = st === "failed" ? "#EF4444" : (st === "completed" || st === "done" ? "#10B981" : "#2563EB");
    }
    if (pctEl) pctEl.textContent = pct + "%";
    const detailTxt = job.phase || job.message || job.step || job.error || "";
    if (stepEl && detailTxt) stepEl.textContent = detailTxt;

    if (btnPause) btnPause.disabled = !running;
    if (btnStop) btnStop.disabled = !running;
    if (job.gpu_text) {
      document.getElementById("gpuStatusText").textContent = job.gpu_text;
    }

    // Route one-time async completion effects
    if (jid && (job.status === "completed" || job.status === "failed") && !handledCompletedJobs.has(jid)) {
      handledCompletedJobs.add(jid);
      if (job.status === "failed") {
        toast(job.error || job.phase || "后台任务执行失败", true);
        return;
      }
      const res = job.result || {};
      const outs = Array.isArray(res.outputs) ? res.outputs : res.output_mp4 ? [res.output_mp4] : res.video_path ? [res.video_path] : [];
      if (job.kind === "smart_remix" || job.kind === "illustration" || job.kind === "video_story") {
        if (outs[0]) {
          loadPreviewVideo(outs[0]);
          toast(`${job.title || "成片合成"}完成（共导出 ${outs.length} 条 MP4）`);
        }
      } else if (job.kind === "ingest_videos") {
        refreshProductList();
        toast(`实拍视频拆镜完成，已入库 ${res.registered_shots || 0} 段特写镜头`);
      } else if (job.kind === "clone_storyboards" || job.kind === "clone_produce") {
        if (window.GuaClone && typeof window.GuaClone.handleJobCompleted === "function") {
          window.GuaClone.handleJobCompleted(job);
        }
        if (job.kind === "clone_produce") {
          refreshProductList();
        }
      } else if (job.kind === "uncut_fission" || job.kind === "radar_uncut" || job.kind === "uncut_download_links") {
        if (window.GuaUncutFission && typeof window.GuaUncutFission.handleJobCompleted === "function") {
          window.GuaUncutFission.handleJobCompleted(job);
        }
        if (window.GuaRadarUncut && typeof window.GuaRadarUncut.refreshList === "function") {
          window.GuaRadarUncut.refreshList();
        }
        const okCnt = Number(res.succeeded ?? outs.length ?? (res.downloaded && res.downloaded.length) ?? 0);
        toast(`${job.title || "一刀不剪裂变"}完成（成功 ${okCnt} 条，已存入成品目录）`);
      } else if (job.kind === "radar_download") {
        if (window.GuaRadarUncut && typeof window.GuaRadarUncut.refreshList === "function") {
          window.GuaRadarUncut.refreshList({ preserveScroll: true });
        }
        const okCnt = Number(res.downloaded_count ?? res.succeeded ?? 0);
        const failCnt = Array.isArray(res.failed) ? res.failed.length : 0;
        toast(
          failCnt
            ? `无水印下载完成：成功 ${okCnt} 条（跳过无流项 ${failCnt} 条），已存入「成品目录/选品榜无水印原片」`
            : `无水印下载完成：成功 ${okCnt} 条，已存入「成品目录/选品榜无水印原片」（点右下角「成品目录」可直达）`
        );
      } else if (job.kind === "monitor_check_peers") {
        if (window.GuaShopMonitor && typeof window.GuaShopMonitor.refreshState === "function") {
          window.GuaShopMonitor.refreshState();
        }
        toast(`同行店铺巡检完成（发现新素材 ${res.new_videos_count || 0} 条）`);
      }
    }
  }

  /* ==================== Global Clipboard Detail Image Paste (Ctrl+V) ==================== */
  function bindClipboardDetailPaste() {
    window.addEventListener("paste", async (e) => {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      let imageFile = null;
      for (let i = 0; i < items.length; i++) {
        if (items[i].type && items[i].type.startsWith("image/")) {
          imageFile = items[i].getAsFile();
          break;
        }
      }
      if (!imageFile) return;
      e.preventDefault();
      toast("正在通过本地 OCR 解析剪贴板商品详情图...");
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const parsed = await rpc("product_parse_detail_image", {
            image_base64: String(reader.result || ""),
            filename: imageFile.name || "clipboard_detail.png",
          });
          if (window.GuaModals && typeof window.GuaModals.openProductModal === "function") {
            window.GuaModals.openProductModal(null, parsed);
          }
        } catch (_err) {
          /* handled */
        }
      };
      reader.readAsDataURL(imageFile);
    });
  }

  /* ==================== Event Bindings ==================== */
  function bindCoreEvents() {
    // Left Grouped Navigation Mode Tabs
    document.getElementById("topModeNav").addEventListener("click", (e) => {
      const btn = e.target.closest(".mode-tab");
      if (!btn || !btn.dataset.mode) return;
      if (window.GuaWizard && window.GuaWizard.state && window.GuaWizard.state.uiView === "wizard") {
        window.GuaWizard.setUiViewMode("pro", { skipAutoSwitch: true });
      }
      switchMode(btn.dataset.mode);
    });

    // Top Header Quick Product Switcher & Manage Link
    const quickSkuSel = document.getElementById("selTopQuickProduct");
    if (quickSkuSel) {
      quickSkuSel.addEventListener("change", async (e) => {
        const pid = e.target.value;
        if (pid === "__create_new_product__") {
          const created = await rpc("product_create", { name: "" });
          if (window.GuaCloneV2 && typeof window.GuaCloneV2.markExplicitProductSelection === "function") {
            window.GuaCloneV2.markExplicitProductSelection();
          }
          applyProductsState(created);
          toast("已新建空白商品，请上传新产品主图并填写或留空产品名称");
          return;
        }
        if (pid && pid !== state.products_state.active_product_id) {
          const selected = await rpc("product_select", { product_id: pid });
          if (window.GuaCloneV2 && typeof window.GuaCloneV2.markExplicitProductSelection === "function") {
            window.GuaCloneV2.markExplicitProductSelection();
          }
          applyProductsState(selected);
          toast(`已切换至「${(selected.product && selected.product.name) || "未命名商品"}」`);
        }
      });
    }
    const btnTopManageProducts = document.getElementById("btnTopManageProducts");
    if (btnTopManageProducts) {
      btnTopManageProducts.addEventListener("click", () => {
        if (window.GuaWizard && window.GuaWizard.state && window.GuaWizard.state.uiView === "wizard") {
          window.GuaWizard.setUiViewMode("pro", { skipAutoSwitch: true });
        }
        switchMode("library");
      });
    }

    const btnCopyAuthorWechat = document.getElementById("btnCopyAuthorWechat");
    if (btnCopyAuthorWechat) {
      btnCopyAuthorWechat.addEventListener("click", async () => {
        await copyToClipboard("Jack775555");
        toast("已复制微信号：Jack775555");
      });
    }

    const btnJobDismiss = document.getElementById("btnJobDismiss");
    if (btnJobDismiss) {
      btnJobDismiss.addEventListener("click", () => resetJobFooterToIdle());
    }

    // Aspect Ratio & Resolution (Global + Delegated Inline Aspect Selects)
    document.getElementById("segAspect").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      setAspectRatio(btn.dataset.aspect);
    });

    document.addEventListener("change", (e) => {
      const sel = e.target.closest("[data-inline-aspect]");
      if (sel && sel.value) {
        setAspectRatio(sel.value);
      }
    });

    ["inpResW", "inpResH"].forEach((id) => {
      document.getElementById(id).addEventListener("change", () => {
        scheduleSaveSettings({
          width: Number(document.getElementById("inpResW").value) || 1080,
          height: Number(document.getElementById("inpResH").value) || 1920,
        });
      });
    });

    document.getElementById("segFps").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      document.querySelectorAll("#segFps .seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
      scheduleSaveSettings({ fps: Number(btn.dataset.fps) || 30 });
    });

    document.getElementById("selFitMode").addEventListener("change", (e) => scheduleSaveSettings({ fit: e.target.value }));
    document.getElementById("chkQualityEnhance").addEventListener("change", (e) => scheduleSaveSettings({ quality_enhance: e.target.checked }));
    document.getElementById("chkHdrToSdr").addEventListener("change", (e) => scheduleSaveSettings({ hdr_to_sdr: e.target.checked }));
    document.getElementById("inpExportPrefix").addEventListener("change", (e) => scheduleSaveSettings({ prefix: e.target.value.trim() }));
    document.getElementById("inpBatchCount").addEventListener("change", (e) => scheduleSaveSettings({ batch_count: Math.max(1, Number(e.target.value) || 1) }));
    document.getElementById("chkResumeSkip").addEventListener("change", (e) => scheduleSaveSettings({ resume_skip_existing: e.target.checked }));

    // Batch Export & Jianying Draft
    document.getElementById("btnExportDraft").addEventListener("click", async () => {
      const res = await rpc("export_jianying_draft", {
        product_id: state.products_state.active_product_id,
        plan: { settings: state.settings },
      });
      if (res && res.draft_dir) {
        toast(`已导出剪映草稿：${res.draft_name || basename(res.draft_dir)}`);
        rpc("open_folder", { path: res.draft_dir }, { silent: true }).catch(() => {});
      } else {
        toast((res && res.message) || "已导出剪映草稿工程");
      }
    });

    document.getElementById("btnBatchExport").addEventListener("click", async () => {
      const mode = state.settings.active_mode;
      const count = Math.max(1, Number(document.getElementById("inpBatchCount").value) || 1);
      const method =
        mode === "illustration"
          ? "produce_illustration"
          : mode === "video_story"
          ? "produce_video_story"
          : "produce_remix";
      updateJobFooter({ title: "批量生产队列", status: "running", progress: 5, phase: "正在提交合成任务..." });
      const res = await rpc(method, {
        task_id: (state.active_task && state.active_task.id) || "",
        product_id: state.products_state.active_product_id,
        count,
        settings: state.settings,
      });
      if (res && res.outputs) {
        updateJobFooter({ title: "批量生产完成", done: res.outputs.length, total: count, percent: 100, status: "done", message: `成功导出 ${res.outputs.length} 条成片` });
      }
      toast("已启动成片导出任务");
    });

    // Sidebar Collapse & Timeline Dock Collapse
    const btnToggleSidebar = document.getElementById("btnToggleSidebar");
    if (btnToggleSidebar) {
      btnToggleSidebar.addEventListener("click", () => {
        document.getElementById("appShell").classList.toggle("is-sidebar-collapsed");
      });
    }
    const btnTopToggleLogWin = document.getElementById("btnTopToggleLogWin");
    if (btnTopToggleLogWin) {
      btnTopToggleLogWin.addEventListener("click", () => {
        toggleLogWindow();
      });
    }
    const btnToggleTimeline = document.getElementById("btnToggleTimeline");
    if (btnToggleTimeline) {
      btnToggleTimeline.addEventListener("click", () => {
        const dock = document.getElementById("multiTrackDock");
        const collapsed = dock.classList.toggle("is-collapsed");
        btnToggleTimeline.textContent = collapsed ? "展开时间线" : "收起时间线";
      });
    }

    // 1-Image Hero Quick Product Upload (Button + Drag/Drop Zone)
    async function quickCreateProductFromHero(paths) {
      const files = Array.isArray(paths) && paths.length ? paths : await pickFiles({ title: "选择 1 张商品正面主图快速上架（后续可随时补细节图）", kind: "image", multiple: true });
      if (!files.length) return;
      const created = await rpc("product_create_from_image", { image_paths: files });
      applyProductsState(created);
      toast(`已上架「${(created.product && created.product.name) || "新商品"}」，可点击卡片打开上传更多细节图`);
    }
    const btnQuickHero = document.getElementById("btnQuickHeroProduct");
    if (btnQuickHero) btnQuickHero.addEventListener("click", () => quickCreateProductFromHero([]));

    const heroDrop = document.getElementById("shelfHeroDrop");
    if (heroDrop) {
      heroDrop.addEventListener("click", () => quickCreateProductFromHero([]));
      heroDrop.addEventListener("dragover", (e) => {
        e.preventDefault();
        heroDrop.classList.add("is-dragover");
      });
      heroDrop.addEventListener("dragleave", () => heroDrop.classList.remove("is-dragover"));
      heroDrop.addEventListener("drop", async (e) => {
        e.preventDefault();
        heroDrop.classList.remove("is-dragover");
        const files = Array.from((e.dataTransfer && e.dataTransfer.files) || []).map((f) => f.path || "").filter(Boolean);
        await quickCreateProductFromHero(files);
      });
    }

    // Left Shelf Click Delegation (Hero Upload + Detail Drawer + Product Switch)
    document.getElementById("productShelfList").addEventListener("click", async (e) => {
      const actEl = e.target.closest("[data-action]");
      const cardEl = e.target.closest(".sku-card");
      if (actEl) {
        e.stopPropagation();
        const action = actEl.dataset.action;
        const pid = actEl.dataset.prodId || state.products_state.active_product_id;
        if (action === "pick-hero") {
          const paths = await pickFiles({ title: "选择或更换该商品封面主图", kind: "image" });
          if (paths[0]) {
            const updated = await rpc("product_set_hero_image", { product_id: pid, image_path: paths[0] });
            applyProductsState(updated);
            toast("已更新商品货架主图");
          }
        } else if (action === "open-details" || action === "edit-sku") {
          if (window.GuaModals && typeof window.GuaModals.openProductDetailModal === "function") {
            window.GuaModals.openProductDetailModal(pid);
          }
        } else if (action === "del-sku") {
          if (window.confirm("确认删除该商品档案及其独立素材库与关联任务吗？")) {
            const nextState = await rpc("product_delete", { product_id: pid });
            applyProductsState(nextState);
            toast("已删除商品档案");
          }
        }
        return;
      }
      if (cardEl && cardEl.dataset.prodId && cardEl.dataset.prodId !== state.products_state.active_product_id) {
        const selected = await rpc("product_select", { product_id: cardEl.dataset.prodId });
        if (window.GuaCloneV2 && typeof window.GuaCloneV2.markExplicitProductSelection === "function") {
          window.GuaCloneV2.markExplicitProductSelection();
        }
        applyProductsState(selected);
        toast(`已切换至「${(selected.product && selected.product.name) || "商品"}」及其专属任务`);
      }
    });

    document.getElementById("btnNewProductModal").addEventListener("click", () => {
      if (window.GuaModals) window.GuaModals.openProductModal(null);
    });

    // Lower Zone: Multi-Task List Delegation (Same-Product Asset Sharing + Independent Mode/Settings + One-Click Clone)
    const segTaskScope = document.getElementById("segTaskScope");
    if (segTaskScope) {
      segTaskScope.addEventListener("click", (e) => {
        const b = e.target.closest("[data-scope]");
        if (!b) return;
        state.taskScope = b.dataset.scope;
        segTaskScope.querySelectorAll(".mini-scope-btn").forEach((x) => x.classList.toggle("is-active", x === b));
        renderTaskList();
      });
    }

    const btnCreateTask = document.getElementById("btnCreateTask");
    if (btnCreateTask) {
      btnCreateTask.addEventListener("click", async () => {
        const res = await rpc("task_create", {
          product_id: state.products_state.active_product_id,
          active_mode: state.settings.active_mode || "remix",
        });
        applyProductsState(res);
        toast(`已在当前商品下新建「${res.task.name}」（共用本品素材库）`);
      });
    }

    const btnCloneCurrentTask = document.getElementById("btnCloneCurrentTask");
    if (btnCloneCurrentTask) {
      btnCloneCurrentTask.addEventListener("click", async () => {
        const curTid = (state.active_task && state.active_task.id) || "";
        const res = await rpc("task_clone", { task_id: curTid });
        applyProductsState(res);
        toast(`已一键复制任务「${res.task.name}」，可自由切换右侧不同功能玩法`);
      });
    }

    const taskListEl = document.getElementById("taskShelfList");
    if (taskListEl) {
      taskListEl.addEventListener("click", async (e) => {
        const actBtn = e.target.closest("[data-task-act]");
        const card = e.target.closest(".task-card");
        if (actBtn) {
          e.stopPropagation();
          const tid = actBtn.dataset.taskId;
          const act = actBtn.dataset.taskAct;
          if (act === "clone") {
            const res = await rpc("task_clone", { task_id: tid });
            applyProductsState(res);
            toast(`已复制任务「${res.task.name}」`);
          } else if (act === "rename") {
            const found = ((state.tasks_state && state.tasks_state.items) || []).find((x) => x.id === tid);
            const nextName = window.prompt("重命名任务：", (found && found.name) || "");
            if (nextName && nextName.trim()) {
              const res = await rpc("task_update", { task_id: tid, name: nextName.trim() });
              applyProductsState(res);
              toast("任务已重命名");
            }
          } else if (act === "delete") {
            const res = await rpc("task_delete", { task_id: tid });
            applyProductsState(res);
            toast("已移除任务");
          }
          return;
        }
        if (card && card.dataset.taskId) {
          const curTid = (state.active_task && state.active_task.id) || "";
          if (card.dataset.taskId !== curTid) {
            const res = await rpc("task_select", { task_id: card.dataset.taskId });
            applyProductsState(res);
            toast(`已切换至「${res.task.name}」`);
          }
        }
      });
    }

    // Remix Card 01
    document.getElementById("segRemixSubmode").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      document.querySelectorAll("#segRemixSubmode .seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
      state.settings.remix_submode = btn.dataset.val;
      updateRemixSubmodeVisibility();
      scheduleSaveSettings({ remix_submode: btn.dataset.val });
    });

    document.getElementById("btnPickRemixSource").addEventListener("click", async () => {
      if (state.settings.remix_submode === "folder_batch") {
        const folder = await pickFolder("选择源视频文件夹");
        if (folder) {
          state.settings.folder_batch_dir = folder;
          updateRemixSubmodeVisibility();
          scheduleSaveSettings({ folder_batch_dir: folder });
        }
      } else {
        const files = await pickFiles({ title: "选择保留开头的源视频", kind: "video" });
        if (files[0]) {
          state.settings.keep_source_video = files[0];
          updateRemixSubmodeVisibility();
          scheduleSaveSettings({ keep_source_video: files[0] });
        }
      }
    });

    function syncKeepRange(startVal, endVal) {
      let a = Math.max(0, Number(startVal) || 0);
      let b = Math.max(a + 0.5, Number(endVal) || 5.0);
      document.getElementById("inpKeepStart").value = a.toFixed(1);
      document.getElementById("inpKeepEnd").value = b.toFixed(1);
      document.getElementById("rngKeepStart").value = a;
      document.getElementById("rngKeepEnd").value = b;
      document.getElementById("lblRangeStart").textContent = a.toFixed(1) + "s";
      document.getElementById("lblRangeEnd").textContent = b.toFixed(1) + "s";
      scheduleSaveSettings({ keep_start_sec: a, keep_end_sec: b });
    }
    document.getElementById("inpKeepStart").addEventListener("change", (e) => syncKeepRange(e.target.value, document.getElementById("inpKeepEnd").value));
    document.getElementById("inpKeepEnd").addEventListener("change", (e) => syncKeepRange(document.getElementById("inpKeepStart").value, e.target.value));
    document.getElementById("rngKeepStart").addEventListener("input", (e) => syncKeepRange(e.target.value, document.getElementById("rngKeepEnd").value));
    document.getElementById("rngKeepEnd").addEventListener("input", (e) => syncKeepRange(document.getElementById("rngKeepStart").value, e.target.value));

    document.getElementById("chkKeepIntroAudio").addEventListener("change", (e) => scheduleSaveSettings({ keep_intro_audio: e.target.checked }));
    document.getElementById("chkHorseRace3s").addEventListener("change", (e) => scheduleSaveSettings({ horse_race_3s: e.target.checked }));
    document.getElementById("chkOldTitleBlur").addEventListener("change", (e) => scheduleSaveSettings({ old_title_blur: e.target.checked }));
    document.getElementById("chkWatermarkRemover").addEventListener("change", (e) => {
      const wr = state.settings.watermark_remover || {};
      wr.enabled = e.target.checked;
      scheduleSaveSettings({ watermark_remover: wr });
    });
    document.getElementById("chkAntidupIntro").addEventListener("change", (e) => scheduleSaveSettings({ antidup_intro: e.target.checked }));
    document.getElementById("chkAntidupBody").addEventListener("change", (e) => scheduleSaveSettings({ antidup_body: e.target.checked }));
    document.getElementById("chkAutoMaskOldSub").addEventListener("change", (e) => {
      const m = state.settings.old_subtitle_mask || {};
      m.enabled = e.target.checked;
      scheduleSaveSettings({ old_subtitle_mask: m });
    });

    // Remix Card 02 Slot Weights, Slot Video Preview & Import
    document.getElementById("remixSlotTableBody").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-open-slot]");
      if (btn && window.GuaModals && typeof window.GuaModals.openSlotShotsModal === "function") {
        window.GuaModals.openSlotShotsModal(btn.dataset.openSlot);
      }
    });
    document.getElementById("illusSlotPreviewBox").addEventListener("click", (e) => {
      const row = e.target.closest("[data-open-slot]");
      if (row && window.GuaModals && typeof window.GuaModals.openSlotShotsModal === "function") {
        window.GuaModals.openSlotShotsModal(row.dataset.openSlot);
      }
    });
    document.getElementById("chkNoFrameDup").addEventListener("change", (e) => scheduleSaveSettings({ no_frame_dup: e.target.checked }));
    document.getElementById("chkAutoSplitLong").addEventListener("change", (e) => scheduleSaveSettings({ auto_split_long: e.target.checked }));
    document.getElementById("selPreviewRes").addEventListener("change", (e) => scheduleSaveSettings({ preview_res: e.target.value }));

    document.getElementById("remixSlotTableBody").addEventListener("change", async (e) => {
      const inp = e.target.closest(".slot-weight-inp");
      if (!inp) return;
      const weights = {};
      document.querySelectorAll("#remixSlotTableBody .slot-weight-inp").forEach((el) => {
        weights[el.dataset.slot] = Math.max(0, Math.min(100, Number(el.value) || 0));
      });
      const updated = await rpc("product_update", {
        product_id: state.products_state.active_product_id,
        patch: { slot_weights: weights },
      });
      applyProductsState(updated);
      toast("已更新当前商品 6 槽位权重");
    });

    async function triggerIngestVideos() {
      const paths = await pickFiles({ title: "选择实拍视频自动按语义拆镜入库", kind: "video", multiple: true });
      if (!paths.length) return;
      toast(`正在拆解并导入 ${paths.length} 个视频镜头...`);
      const updated = await rpc("product_ingest_videos", {
        product_id: state.products_state.active_product_id,
        video_paths: paths,
      });
      applyProductsState(updated);
      toast("实拍视频已拆镜归入 6 大槽位池");
    }
    document.getElementById("btnRemixImportShots").addEventListener("click", triggerIngestVideos);
    document.getElementById("btnLibraryImportVideos").addEventListener("click", triggerIngestVideos);

    // Remix Card 03 Narration & Fission
    document.getElementById("txtRemixNarration").addEventListener("input", (e) => {
      const val = e.target.value;
      runLocalComplianceHint(val);
      scheduleSaveSettings({ narration_text: val });
    });

    document.getElementById("btnImportTxtBatch").addEventListener("click", async () => {
      const paths = await pickFiles({ title: "导入多条旁白 TXT 文案", kind: "text" });
      if (!paths[0]) return;
      const res = await rpc("import_narration_txt", { path: paths[0] }).catch(() => null);
      if (res && Array.isArray(res.items) && res.items.length) {
        document.getElementById("txtRemixNarration").value = res.items[0];
        scheduleSaveSettings({ narration_text: res.items[0], narration_batch_items: res.items });
        toast(`已导入 ${res.items.length} 条批量口播文案`);
      }
    });

    document.getElementById("btnRemixAiFission20").addEventListener("click", async () => {
      toast("正在锁品名与核心参数批量裂变 20 套高转化口播稿...");
      const res = await rpc("fission_copy", {
        product_id: state.products_state.active_product_id,
        count: 20,
        base_copy: document.getElementById("txtRemixNarration").value,
      });
      const scripts = (res && (res.scripts || res.items)) || [];
      if (scripts.length) {
        const firstText = typeof scripts[0] === "string" ? scripts[0] : scripts[0].text || "";
        document.getElementById("txtRemixNarration").value = firstText;
        document.getElementById("inpBatchCount").value = scripts.length;
        scheduleSaveSettings({
          narration_text: firstText,
          narration_batch_items: scripts.map((x) => (typeof x === "string" ? x : x.text || "")),
          batch_count: scripts.length,
        });
        runLocalComplianceHint(firstText);
        toast(`已生成 ${scripts.length} 套裂变文案并同步批量条数`);
      }
    });

    // Preview & Single Export
    async function triggerPreviewRender() {
      updateJobFooter({ title: "实时预览合成", status: "running", progress: 35, phase: "正在生成配音时间轴与预览流..." });
      const res = await rpc("render_preview", {
        product_id: state.products_state.active_product_id,
        preview_res: state.settings.preview_res || "540p",
        settings: state.settings,
      });
      if (res) {
        if (res.duration) state.timelineTotalSec = Number(res.duration);
        const outVid = (res.outputs && res.outputs[0]) || res.video_path || "";
        if (outVid) loadPreviewVideo(outVid);
        renderTimelineFromState();
        updateJobFooter({ title: "预览就绪", status: "completed", progress: 100, phase: "预览视频已刷新，支持双击字幕热补丁" });
      }
    }
    document.getElementById("btnGenerateVoiceTimeline").addEventListener("click", triggerPreviewRender);
    document.getElementById("btnRenderPreview").addEventListener("click", triggerPreviewRender);

    const inpRemixInlineCount = document.getElementById("inpRemixInlineCount");
    if (inpRemixInlineCount) {
      inpRemixInlineCount.addEventListener("change", (e) => {
        const cnt = Math.max(1, Number(e.target.value) || 1);
        e.target.value = cnt;
        document.getElementById("inpBatchCount").value = cnt;
        scheduleSaveSettings({ batch_count: cnt });
      });
    }
    const btnRemixInlineDraft = document.getElementById("btnRemixInlineDraft");
    if (btnRemixInlineDraft) {
      btnRemixInlineDraft.addEventListener("click", () => {
        document.getElementById("btnExportDraft").click();
      });
    }

    document.getElementById("btnProduceSingleRemix").addEventListener("click", async () => {
      const cnt = Math.max(
        1,
        Number((document.getElementById("inpRemixInlineCount") && document.getElementById("inpRemixInlineCount").value) || 1)
      );
      updateJobFooter({
        title: cnt > 1 ? `批量混剪导出 (${cnt}条)` : "混剪成片导出",
        status: "running",
        progress: 12,
        phase: "正在提交硬件编码导出 MP4...",
      });
      const stRun = Object.assign({}, state.settings, { batch_count: cnt });
      const res = await rpc("produce_remix", {
        task_id: (state.active_task && state.active_task.id) || "",
        product_id: state.products_state.active_product_id,
        count: cnt,
        settings: stRun,
      });
      if (res && res.outputs && res.outputs[0]) {
        loadPreviewVideo(res.outputs[0]);
      }
      toast(cnt > 1 ? `已启动 ${cnt} 条混剪批量导出` : "已启动混剪导出，完成后自动载入预览窗");
    });

    document.getElementById("chkSafeZoneGuide").addEventListener("change", (e) => {
      document.getElementById("stageSafeZone").hidden = !e.target.checked;
    });

    // Card 04 Voice & Audition
    document.getElementById("selSpeechProvider").addEventListener("change", (e) => {
      document.getElementById("selCloneTtsProvider").value = e.target.value;
      scheduleSaveSettings({ speech_provider: e.target.value });
    });
    document.getElementById("selVoiceId").addEventListener("change", (e) => {
      document.getElementById("selCloneVoiceId").value = e.target.value;
      scheduleSaveSettings({ voice_id: e.target.value });
    });

    async function runAudition() {
      const sample = (state.settings.narration_text || "").slice(0, 48) || "欢迎试听当前配音音色，自然清晰高转化电商口播效果。";
      const res = await rpc("voice_audition", {
        provider: state.settings.speech_provider,
        voice_id: state.settings.voice_id,
        rate_pct: state.settings.tts_rate_pct,
        text: sample,
      });
      const audioSrc = (res && (res.audio_url || (res.audio_path && fileUrl(res.audio_path)))) || "";
      if (audioSrc) {
        if (activeAudioPlayer) activeAudioPlayer.pause();
        activeAudioPlayer = new Audio(audioSrc + (audioSrc.includes("?") ? "&t=" : "?t=") + Date.now());
        activeAudioPlayer.play().catch(() => {});
        toast("正在播放当前音色试听");
      }
    }
    document.getElementById("btnVoiceAudition").addEventListener("click", runAudition);
    document.getElementById("btnCloneVoiceAudition").addEventListener("click", runAudition);

    document.getElementById("rngTtsRate").addEventListener("input", (e) => {
      const r = Number(e.target.value) || 0;
      document.getElementById("lblTtsRate").textContent = (r >= 0 ? "+" : "") + r + "%";
      document.getElementById("lblCloneRate").textContent = "语速 " + (r >= 0 ? "+" : "") + r + "%";
      scheduleSaveSettings({ tts_rate_pct: r });
    });
    document.getElementById("chkTrimBreath").addEventListener("change", (e) => scheduleSaveSettings({ trim_breath_pauses: e.target.checked }));
    document.getElementById("inpVolIntro").addEventListener("change", (e) => scheduleSaveSettings({ intro_volume_pct: Number(e.target.value) || 100 }));
    document.getElementById("inpVolNarration").addEventListener("change", (e) => scheduleSaveSettings({ narration_volume_pct: Number(e.target.value) || 105 }));
    document.getElementById("inpVolBgm").addEventListener("change", (e) => scheduleSaveSettings({ bgm_volume_pct: Number(e.target.value) || 22 }));
    document.getElementById("chkDuckBgm").addEventListener("change", (e) => scheduleSaveSettings({ duck_bgm: e.target.checked }));
    document.getElementById("selAsrModel").addEventListener("change", (e) => scheduleSaveSettings({ asr_model: e.target.value }));
    document.getElementById("inpHotwords").addEventListener("change", (e) => scheduleSaveSettings({ hotwords: e.target.value.trim() }));

    // Card 05 Subtitles
    document.getElementById("btnToggleSubBlurMask").addEventListener("click", () => {
      const m = state.settings.old_subtitle_mask || {};
      m.enabled = !m.enabled;
      document.getElementById("chkAutoMaskOldSub").checked = m.enabled;
      scheduleSaveSettings({ old_subtitle_mask: m });
      toast(m.enabled ? "已在画布开启可拖拽羽化遮罩框" : "已隐藏旧字幕羽化遮罩框");
    });
    document.getElementById("chkSubRandomPreset").addEventListener("change", (e) => scheduleSaveSettings({ subtitle_random_preset: e.target.checked }));
    document.getElementById("selSubtitlePreset").addEventListener("change", (e) => {
      const pid = e.target.value;
      const p = (state.presets && state.presets.subtitles && state.presets.subtitles[pid]) || {};
      if (document.getElementById("selCloneSubPreset")) {
        document.getElementById("selCloneSubPreset").value = pid;
      }
      scheduleSaveSettings({
        subtitle_preset: pid,
        subtitle_font: p.font || state.settings.subtitle_font || "Microsoft YaHei",
        subtitle_size: p.size || state.settings.subtitle_size || 54,
        subtitle_color: "",
        subtitle_outline_color: "",
        subtitle_highlight_color: "",
      });
      applySettingsToInputs();
    });
    document.getElementById("inpSubColor").addEventListener("input", (e) => scheduleSaveSettings({ subtitle_color: e.target.value }));
    document.getElementById("inpSubOutlineColor").addEventListener("input", (e) => scheduleSaveSettings({ subtitle_outline_color: e.target.value }));
    document.getElementById("inpSubHiColor").addEventListener("input", (e) => scheduleSaveSettings({ subtitle_highlight_color: e.target.value }));
    document.getElementById("inpSubtitleSize").addEventListener("change", (e) => scheduleSaveSettings({ subtitle_size: Number(e.target.value) || 54 }));
    document.getElementById("inpSubtitleY").addEventListener("change", (e) => scheduleSaveSettings({ subtitle_y_pct: Number(e.target.value) || 79 }));
    document.getElementById("chkAutoHighlight").addEventListener("change", (e) => scheduleSaveSettings({ auto_highlight_keywords: e.target.checked }));
    document.getElementById("chkFullSubtitles").addEventListener("change", (e) =>
      scheduleSaveSettings({ intro_subtitle_enabled: e.target.checked, body_subtitle_enabled: true })
    );

    // Card 06 Packaging, Title Preset & Built-in BGM Audition
    document.getElementById("chkTitlesEnabled").addEventListener("change", (e) => {
      document.getElementById("chkCloneTopTitle").checked = e.target.checked;
      scheduleSaveSettings({ titles_enabled: e.target.checked });
    });
    document.getElementById("selTitlePreset").addEventListener("change", (e) => {
      const pid = e.target.value;
      const tp = (state.presets && state.presets.titles && state.presets.titles[pid]) || {};
      scheduleSaveSettings({
        title_preset: pid,
        title_font: tp.font || state.settings.title_font || "ZCOOL QingKe HuangYou",
        titles_enabled: true,
      });
      applySettingsToInputs();
    });
    ["inpTitleLine1", "inpTitleLine2", "inpTitleLine3"].forEach((id) => {
      document.getElementById(id).addEventListener("input", () => {
        scheduleSaveSettings({
          titles: [
            document.getElementById("inpTitleLine1").value,
            document.getElementById("inpTitleLine2").value,
            document.getElementById("inpTitleLine3").value,
          ],
        });
      });
    });

    document.getElementById("btnAiTitleVariants").addEventListener("click", () => {
      if (window.GuaModals && typeof window.GuaModals.openTitleVariantsModal === "function") {
        window.GuaModals.openTitleVariantsModal();
      }
    });

    document.getElementById("chkEmbedFirstCover").addEventListener("change", (e) => scheduleSaveSettings({ embed_first_frame_cover: e.target.checked }));
    document.getElementById("chkExportCover3x4").addEventListener("change", (e) => scheduleSaveSettings({ export_cover_3x4: e.target.checked }));

    const selBgmBuiltin = document.getElementById("selBgmBuiltin");
    if (selBgmBuiltin) {
      selBgmBuiltin.addEventListener("change", (e) => {
        const val = e.target.value;
        if (val === "__off__") {
          scheduleSaveSettings({ bgm_enabled: false });
        } else {
          document.getElementById("inpCloneBgmName").value = val ? basename(val) : "自动轮询内置配乐";
          scheduleSaveSettings({ bgm_enabled: true, bgm_path: val });
        }
      });
    }

    const btnAuditionBgm = document.getElementById("btnAuditionBgm");
    if (btnAuditionBgm) {
      btnAuditionBgm.addEventListener("click", () => {
        if (activeAudioPlayer && !activeAudioPlayer.paused && activeAudioPlayer.__isBgm) {
          activeAudioPlayer.pause();
          btnAuditionBgm.textContent = "试听";
          return;
        }
        let targetPath = state.settings.bgm_path || "";
        if (!targetPath && state.bgm_list && state.bgm_list.length) {
          targetPath = state.bgm_list[0].path;
        }
        if (!targetPath || state.settings.bgm_enabled === false) {
          toast("当前已静音或无可试听背景配乐", true);
          return;
        }
        if (activeAudioPlayer) activeAudioPlayer.pause();
        activeAudioPlayer = new Audio(fileUrl(targetPath));
        activeAudioPlayer.__isBgm = true;
        activeAudioPlayer.currentTime = Number(state.settings.bgm_start_sec || 0);
        activeAudioPlayer.onended = () => {
          btnAuditionBgm.textContent = "试听";
        };
        activeAudioPlayer.play().then(() => {
          btnAuditionBgm.textContent = "停止";
          toast("正在试听背景音乐：" + basename(targetPath));
        }).catch(() => {
          toast("无法播放该音频文件", true);
        });
      });
    }

    async function pickBgm() {
      const files = await pickFiles({ title: "选择背景配乐 (MP3/WAV/M4A)", kind: "audio" });
      if (files[0]) {
        document.getElementById("inpBgmDisplay").value = basename(files[0]);
        document.getElementById("inpCloneBgmName").value = basename(files[0]);
        scheduleSaveSettings({ bgm_path: files[0], bgm_enabled: true });
        populatePresetsAndVoices();
      }
    }
    document.getElementById("btnPickBgmFile").addEventListener("click", pickBgm);
    document.getElementById("btnClonePickBgm").addEventListener("click", pickBgm);
    document.getElementById("chkBgmLockSingle").addEventListener("change", (e) => scheduleSaveSettings({ bgm_lock_single: e.target.checked }));
    document.getElementById("inpBgmStartSec").addEventListener("change", (e) => scheduleSaveSettings({ bgm_start_sec: Number(e.target.value) || 0 }));

    // Auto-SFX & Visual E-Commerce Net-Feel Grade
    const chkSfxEl = document.getElementById("chkSfxEnabled");
    const chkCloneSfxEl = document.getElementById("chkCloneSfxEnabled");
    if (chkSfxEl) {
      chkSfxEl.addEventListener("change", (e) => {
        if (chkCloneSfxEl) chkCloneSfxEl.checked = e.target.checked;
        scheduleSaveSettings({ sfx_enabled: e.target.checked });
      });
    }
    if (chkCloneSfxEl) {
      chkCloneSfxEl.addEventListener("change", (e) => {
        if (chkSfxEl) chkSfxEl.checked = e.target.checked;
        scheduleSaveSettings({ sfx_enabled: e.target.checked });
      });
    }
    const selSfxPresetEl = document.getElementById("selSfxPreset");
    if (selSfxPresetEl) {
      selSfxPresetEl.addEventListener("change", (e) => scheduleSaveSettings({ sfx_preset: e.target.value }));
    }
    const inpSfxVolEl = document.getElementById("inpSfxVolume");
    if (inpSfxVolEl) {
      inpSfxVolEl.addEventListener("change", (e) => scheduleSaveSettings({ sfx_volume_pct: Math.max(10, Math.min(150, Number(e.target.value) || 80)) }));
    }
    const chkVisGradeEl = document.getElementById("chkVisualEcomGrade");
    const chkCloneVisGradeEl = document.getElementById("chkCloneEcomGrade");
    if (chkVisGradeEl) {
      chkVisGradeEl.addEventListener("change", (e) => {
        if (chkCloneVisGradeEl) chkCloneVisGradeEl.checked = e.target.checked;
        scheduleSaveSettings({ visual_ecom_grade: e.target.checked, bgm_after_pain_hook: e.target.checked });
      });
    }
    if (chkCloneVisGradeEl) {
      chkCloneVisGradeEl.addEventListener("change", (e) => {
        if (chkVisGradeEl) chkVisGradeEl.checked = e.target.checked;
        scheduleSaveSettings({ visual_ecom_grade: e.target.checked, bgm_after_pain_hook: e.target.checked });
      });
    }

    document.getElementById("chkCartArrowEnabled").addEventListener("change", (e) => {
      const ca = state.settings.cart_arrow || {};
      ca.enabled = e.target.checked;
      scheduleSaveSettings({ cart_arrow: ca });
    });
    document.getElementById("selCartArrowStyle").addEventListener("change", (e) => {
      const ca = state.settings.cart_arrow || {};
      ca.style = e.target.value;
      scheduleSaveSettings({ cart_arrow: ca });
    });

    document.getElementById("chkFloatingWatermark").addEventListener("change", (e) => {
      const fw = state.settings.floating_watermark || {};
      fw.enabled = e.target.checked;
      scheduleSaveSettings({ floating_watermark: fw });
    });
    document.getElementById("inpWatermarkText").addEventListener("input", (e) => {
      const fw = state.settings.floating_watermark || {};
      fw.text = e.target.value;
      document.getElementById("inpCloneWatermarkText").value = fw.text;
      scheduleSaveSettings({ floating_watermark: fw });
    });
    document.getElementById("selWatermarkMode").addEventListener("change", (e) => {
      const fw = state.settings.floating_watermark || {};
      fw.mode = e.target.value;
      scheduleSaveSettings({ floating_watermark: fw });
    });
    document.getElementById("inpWatermarkOpacity").addEventListener("change", (e) => {
      const fw = state.settings.floating_watermark || {};
      fw.opacity = Math.max(0.1, Math.min(0.95, (Number(e.target.value) || 42) / 100));
      scheduleSaveSettings({ floating_watermark: fw });
    });

    // Tab 4 Illustration Events
    document.getElementById("btnPickIllusSource").addEventListener("click", async () => {
      const files = await pickFiles({ title: "选择口播源视频", kind: "video" });
      if (files[0]) {
        document.getElementById("illusSourceName").textContent = basename(files[0]);
        scheduleSaveSettings({ illustration_source_video: files[0] });
      }
    });
    document.getElementById("inpIllusKeepSec").addEventListener("change", (e) =>
      scheduleSaveSettings({ illustration_keep_intro_sec: Number(e.target.value) || 5 })
    );
    document.getElementById("rngIllusRatio").addEventListener("input", (e) => {
      const v = Number(e.target.value) || 75;
      document.getElementById("lblIllusRatio").textContent = v + "%";
      scheduleSaveSettings({ illustration_ratio_pct: v });
    });
    document.getElementById("segIllusStyle").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      document.querySelectorAll("#segIllusStyle .seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
      scheduleSaveSettings({ illustration_style: btn.dataset.val });
    });
    document.getElementById("chkIllusReplaceIntro").addEventListener("change", (e) =>
      scheduleSaveSettings({ illustration_replace_intro: e.target.checked })
    );
    document.getElementById("btnPickIllusIntro").addEventListener("click", async () => {
      const files = await pickFiles({ title: "选择替换片头视频", kind: "video" });
      if (files[0]) {
        document.getElementById("inpIllusCustomIntro").value = basename(files[0]);
        scheduleSaveSettings({ illustration_custom_intro: files[0], illustration_replace_intro: true });
      }
    });
    document.getElementById("btnProduceIllustration").addEventListener("click", async () => {
      const res = await rpc("produce_illustration", {
        product_id: state.products_state.active_product_id,
        count: state.settings.batch_count || 1,
        settings: state.settings,
      });
      toast((res && res.message) || "已启动带货视频插画合成");
    });

    // Tab 5 Video Story Events
    document.getElementById("btnPickStoryIntro").addEventListener("click", async () => {
      const files = await pickFiles({ title: "选择动态片头视频", kind: "video" });
      if (files[0]) {
        document.getElementById("storyIntroName").textContent = basename(files[0]);
        scheduleSaveSettings({ story_intro_video: files[0] });
      }
    });
    document.getElementById("btnClearStoryIntro").addEventListener("click", () => {
      document.getElementById("storyIntroName").textContent = "可选：前段动态视频片头 (未选择则纯图推拉成片)";
      scheduleSaveSettings({ story_intro_video: "" });
    });
    document.getElementById("btnUseSkuRefsForStory").addEventListener("click", () => {
      const prod = getActiveProduct();
      const refs = ((prod && prod.ref_images) || []).map((r) => r.path);
      state.settings.story_images = refs;
      renderStoryImagesGrid();
      scheduleSaveSettings({ story_images: refs });
      toast(`已载入当前商品 ${refs.length} 张主图`);
    });
    document.getElementById("btnPickStoryImages").addEventListener("click", async () => {
      const files = await pickFiles({ title: "选择高清商品图或竖屏九宫格", kind: "image", multiple: true });
      if (files.length) {
        const next = [...(state.settings.story_images || []), ...files];
        state.settings.story_images = next;
        renderStoryImagesGrid();
        scheduleSaveSettings({ story_images: next });
      }
    });
    document.getElementById("btnClearStoryImages").addEventListener("click", () => {
      state.settings.story_images = [];
      renderStoryImagesGrid();
      scheduleSaveSettings({ story_images: [] });
    });
    document.getElementById("storyImageGrid").addEventListener("click", (e) => {
      const rm = e.target.closest("[data-remove-story-idx]");
      if (!rm) return;
      const idx = Number(rm.dataset.removeStoryIdx);
      const next = (state.settings.story_images || []).filter((_, i) => i !== idx);
      state.settings.story_images = next;
      renderStoryImagesGrid();
      scheduleSaveSettings({ story_images: next });
    });
    document.getElementById("chkStoryKenBurns").addEventListener("change", (e) =>
      scheduleSaveSettings({ story_ken_burns: e.target.checked })
    );
    document.getElementById("txtStoryNarration").addEventListener("input", (e) => {
      document.getElementById("txtRemixNarration").value = e.target.value;
      scheduleSaveSettings({ narration_text: e.target.value });
    });
    document.getElementById("btnProduceVideoStory").addEventListener("click", async () => {
      const res = await rpc("produce_video_story", {
        product_id: state.products_state.active_product_id,
        count: state.settings.batch_count || 1,
        settings: state.settings,
      });
      toast((res && res.message) || "已启动视频图文合成导出");
    });

    // Tab 6 Shot Library Events
    document.getElementById("libraryFilterPills").addEventListener("click", (e) => {
      const pill = e.target.closest(".filter-pill");
      if (!pill) return;
      state.libraryFilterSlot = pill.dataset.slot;
      document.querySelectorAll("#libraryFilterPills .filter-pill").forEach((p) => p.classList.toggle("is-active", p === pill));
      renderLibraryGrid();
    });

    const dz = document.getElementById("libraryDropzone");
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("is-dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("is-dragover"));
    dz.addEventListener("drop", async (e) => {
      e.preventDefault();
      dz.classList.remove("is-dragover");
      const files = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
      const paths = files.map((f) => f.path || "").filter(Boolean);
      if (paths.length) {
        const updated = await rpc("product_ingest_videos", {
          product_id: state.products_state.active_product_id,
          video_paths: paths,
        });
        applyProductsState(updated);
        toast(`已拖入拆解 ${paths.length} 个视频`);
      } else {
        triggerIngestVideos();
      }
    });

    document.getElementById("libraryShotGrid").addEventListener("change", async (e) => {
      const slotSel = e.target.closest(".lib-shot-slot");
      if (slotSel) {
        const updated = await rpc("product_update_shot", {
          product_id: state.products_state.active_product_id,
          shot_id: slotSel.dataset.shotId,
          slot: slotSel.value,
        });
        applyProductsState(updated);
        toast("已更新镜头所属营销槽位");
        return;
      }
      const kwInp = e.target.closest(".lib-shot-kw");
      if (kwInp) {
        const kws = kwInp.value.split(/[,，;；]+/).map((x) => x.trim()).filter(Boolean);
        const updated = await rpc("product_update_shot", {
          product_id: state.products_state.active_product_id,
          shot_id: kwInp.dataset.shotId,
          keywords: kws,
        });
        applyProductsState(updated);
        toast("已更新镜头绑定卖点词");
      }
    });

    document.getElementById("libraryShotGrid").addEventListener("click", async (e) => {
      const delBtn = e.target.closest(".lib-shot-del");
      if (!delBtn) return;
      const updated = await rpc("product_delete_shot", {
        product_id: state.products_state.active_product_id,
        shot_id: delBtn.dataset.shotId,
      });
      applyProductsState(updated);
      toast("已移除该镜头");
    });

    document.getElementById("btnGenerate4Covers").addEventListener("click", async () => {
      const res = await rpc("generate_covers", {
        product_id: state.products_state.active_product_id,
        aspects: ["9:16", "3:4", "4:3", "1:1"],
        settings: state.settings,
      });
      const covers = (res && res.covers) || {};
      const keys = Object.keys(covers);
      if (keys.length && window.GuaModals && typeof window.GuaModals.openModal === "function") {
        window.GuaModals.openModal({
          title: "已生成四尺寸多平台电商主图封面",
          size: "modal-lg",
          bodyHtml: `
            <div style="display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:10px;">
              ${keys
                .map(
                  (asp) => `
                <div style="border:1px solid var(--border-hairline); border-radius:8px; padding:6px; background:#F8FAFC; text-align:center;">
                  <img src="${escapeHtml(fileUrl(covers[asp]))}?t=${Date.now()}" style="width:100%; max-height:200px; object-fit:contain; border-radius:6px; background:#0F172A;" />
                  <div style="margin-top:5px; font-weight:700; font-size:12px;">${escapeHtml(asp)} 封面</div>
                </div>`
                )
                .join("")}
            </div>
          `,
          footerHtml: `
            <button type="button" class="btn" data-close-modal="1">关闭</button>
            <button type="button" class="btn btn-primary" id="btnOpenCoverFolder">打开封面所在目录</button>
          `,
          onMount(_b, fEl) {
            fEl.querySelector("#btnOpenCoverFolder").addEventListener("click", () => {
              rpc("open_folder", { path: res.cover_dir || "" }, { silent: true }).catch(() => {});
            });
          },
        });
      } else {
        toast("请先为当前商品上传至少 1 张主图或视频镜头后再生成封面", true);
      }
    });

    document.getElementById("btnCopyPublishCopy").addEventListener("click", async () => {
      const prod = getActiveProduct();
      const name = (prod && prod.name) || "严选好物";
      const pts = ((prod && prod.selling_points) || []).slice(0, 3).join("，");
      const tags = `#好物推荐 #${name.replace(/\s+/g, "")} #实用好物 #真实测评`;
      const copyText = `${name}真的太懂日常刚需了！${pts ? pts + "，" : ""}入手不踩雷 ${tags}`;
      try {
        await navigator.clipboard.writeText(copyText);
        toast("已复制发布标题与热门#话题到剪贴板");
      } catch (_e) {
        window.prompt("复制发布文案与#话题：", copyText);
      }
    });

    // Job Footer Controls & Open Output Folder
    document.getElementById("btnJobPause").addEventListener("click", () => {
      rpc("job_pause", { job_id: state.activeJobId }, { silent: true }).catch(() => {});
      toast("已发送暂停指令");
    });
    document.getElementById("btnJobStop").addEventListener("click", () => {
      rpc("job_cancel", { job_id: state.activeJobId }, { silent: true }).catch(() => {});
      toast("已请求停止当前任务");
    });

    async function openOutputDir() {
      await rpc("open_folder", { path: state.settings.output_dir || "" }, { silent: true }).catch(() => {
        toast("输出目录：" + (state.settings.output_dir || "outputs/成片导出"));
      });
    }
    document.getElementById("btnOpenOutputDir").addEventListener("click", openOutputDir);
    document.getElementById("btnCloneOpenOutput").addEventListener("click", openOutputDir);

    document.getElementById("btnFooterClearCache").addEventListener("click", async () => {
      const res = await rpc("cache_clear", {}, { silent: true }).catch(() => ({ released_mb: 0 }));
      toast(`临时缓存清理完成（释放 ${(res && (res.released_mb ?? res.freed_mb)) || 0} MB）`);
    });
  }

  /* ==================== Bootstrap Application ==================== */
  async function bootstrapApp() {
    try {
      const boot = await rpc("bootstrap", {}, { silent: true });
      if (boot && typeof boot === "object") {
        if (boot.presets) state.presets = boot.presets;
        if (boot.fonts_state) state.fonts_state = boot.fonts_state;
        if (boot.bgm_list) state.bgm_list = boot.bgm_list;
        if (boot.voices_state) state.voices_state = boot.voices_state;
        if (boot.models_state) state.models_state = boot.models_state;
        if (boot.doubao_pool_state) state.doubao_pool_state = boot.doubao_pool_state;
        if (boot.mcp_state) state.mcp_state = boot.mcp_state;
        if (boot.balance_state) state.balance_state = boot.balance_state;
        if (boot.tasks_state) state.tasks_state = boot.tasks_state;
        if (boot.active_task) state.active_task = boot.active_task;
        if (boot.settings) deepMerge(state.settings, boot.settings);
        if (boot.products_state) state.products_state = boot.products_state;
        else await refreshProductList();
        if (boot.license_state) {
          state.license_state = boot.license_state;
        }
      }
    } catch (_err) {
      state.license_state = {
        authorized: true,
        edition: "open_source",
        status: "authorized",
        message: "GuaShop AI Studio",
      };
    }

    populatePresetsAndVoices();
    applyProductsState({
      products_state: state.products_state,
      tasks_state: state.tasks_state,
      active_task: state.active_task,
    });
    applySettingsToInputs();
    renderTopStatusPills();
    rpc("log_window_status", {}, { silent: true })
      .then((lw) => {
        if (lw && typeof lw === "object") syncTopLogWinButtonState(Boolean(lw.visible));
      })
      .catch(() => {});

    if (window.GuaLicense && typeof window.GuaLicense.applyState === "function") {
      window.GuaLicense.applyState(state.license_state, { isInitialStartup: true });
    }
    if (window.GuaClone && typeof window.GuaClone.init === "function") {
      window.GuaClone.init();
      if (state.active_task && state.active_task.clone_state && typeof window.GuaClone.loadTaskCloneState === "function") {
        window.GuaClone.loadTaskCloneState(state.active_task.clone_state);
      }
    }
    if (window.GuaCloneV2 && typeof window.GuaCloneV2.init === "function") {
      window.GuaCloneV2.init();
    }
    if (window.GuaRadarUncut && typeof window.GuaRadarUncut.init === "function") {
      window.GuaRadarUncut.init();
    }
    if (window.GuaUncutFission && typeof window.GuaUncutFission.init === "function") {
      window.GuaUncutFission.init();
    }
    if (window.GuaShopMonitor && typeof window.GuaShopMonitor.init === "function") {
      window.GuaShopMonitor.init();
    }
    if (window.GuaModals && typeof window.GuaModals.init === "function") {
      window.GuaModals.init();
    }
    if (window.GuaWizard && typeof window.GuaWizard.init === "function") {
      window.GuaWizard.init();
    }
    switchMode(state._userChosenMode || state.settings.active_mode || "clone", true);
    onEvent((typeOrEvt) => {
      const evtType = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
      if (!evtType) return;
      if (evtType === "radar_sniffed" || evtType === "radar_system_browser_launched") {
        if (window.GuaRadarUncut && typeof window.GuaRadarUncut.refreshList === "function") {
          window.GuaRadarUncut.refreshList({ preserveScroll: true });
        }
      }
      if ((evtType === "monitor_updated" || evtType === "shop_monitor_updated") && window.GuaShopMonitor && typeof window.GuaShopMonitor.refreshState === "function") {
        window.GuaShopMonitor.refreshState();
      }
    });

    // Non-blocking background Doubao Account Pool live stats refresh when configured
    if (state.doubao_pool_state && state.doubao_pool_state.configured) {
      rpc("doubao_pool_status", { refresh: true, include_accounts: true }, { silent: true })
        .then((dpSt) => {
          if (dpSt && typeof dpSt === "object") {
            state.doubao_pool_state = dpSt;
            renderTopStatusPills();
            if (window.GuaWizard && typeof window.GuaWizard.syncAllFromAppState === "function") {
              window.GuaWizard.syncAllFromAppState();
            }
            if (window.GuaCloneV2 && typeof window.GuaCloneV2.syncFromAppState === "function") {
              window.GuaCloneV2.syncFromAppState();
            }
          }
        })
        .catch(() => {});
    }

    // Non-blocking background balance check if any WeNew video profile has a saved key
    const vidProfs = (state.models_state && state.models_state.video) || [];
    if (vidProfs.some((p) => p.has_key && String(p.base || "").toLowerCase().includes("wenew"))) {
      rpc("check_balance", {}, { silent: true })
        .then((bal) => {
          if (bal && typeof bal === "object") {
            state.balance_state = bal;
            renderTopStatusPills();
          }
        })
        .catch(() => {});
    }
  }

  async function importShotsIntoActiveProduct() {
    const paths = await pickFiles({ title: "选择实拍视频自动按语义拆镜入库", kind: "video", multiple: true });
    if (!paths.length) return;
    toast(`正在拆解并导入 ${paths.length} 个视频镜头...`);
    const updated = await rpc("product_ingest_videos", {
      product_id: state.products_state.active_product_id,
      paths,
    });
    applyProductsState(updated);
    toast("实拍视频已拆镜归入本商品 6 大槽位池");
  }

  function openModalBridge(opts = {}) {
    if (window.GuaModals && typeof window.GuaModals.openModal === "function") {
      window.GuaModals.openModal(opts);
      const dlg = document.getElementById("modalDialog");
      if (dlg) dlg.style.maxWidth = opts.width || "";
      return;
    }
    const backdrop = document.getElementById("modalBackdrop");
    const dlg = document.getElementById("modalDialog");
    if (!backdrop || !dlg) return;
    document.getElementById("modalTitle").textContent = opts.title || "窗口";
    document.getElementById("modalBody").innerHTML = opts.bodyHtml || "";
    const ft = document.getElementById("modalFooter");
    ft.innerHTML = opts.footerHtml || `<button type="button" class="btn" id="_gsAutoCloseModal">关闭</button>`;
    ft.hidden = opts.footerHtml === false;
    dlg.style.maxWidth = opts.width || "";
    backdrop.hidden = false;
    const cb = document.getElementById("_gsAutoCloseModal");
    if (cb) cb.onclick = () => { backdrop.hidden = true; };
    if (typeof opts.onMount === "function") opts.onMount(document.getElementById("modalBody"), ft);
  }

  async function copyToClipboard(text) {
    const str = String(text ?? "");
    try {
      const r = await rpc("clipboard_set", { text: str }, { silent: true });
      if (r && r.ok) return true;
    } catch (_e) {
      /* fallback below */
    }
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(str);
        return true;
      }
    } catch (_e2) {
      /* fallback below */
    }
    try {
      const ta = document.createElement("textarea");
      ta.value = str;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return Boolean(ok);
    } catch (_e3) {
      return false;
    }
  }

  async function readClipboard() {
    try {
      const r = await rpc("clipboard_get", {}, { silent: true });
      if (r && r.ok) return String(r.text || "");
    } catch (_e) {
      /* fallback below */
    }
    try {
      if (navigator.clipboard && typeof navigator.clipboard.readText === "function") {
        return String((await navigator.clipboard.readText()) || "");
      }
    } catch (_e2) {
      /* ignore */
    }
    return "";
  }

  function syncTopLogWinButtonState(isOpen) {
    const btn = document.getElementById("btnTopToggleLogWin");
    const dot = document.getElementById("topLogWinDot");
    if (btn) btn.classList.toggle("is-connected", Boolean(isOpen));
    if (dot) {
      dot.className = "dot " + (isOpen ? "dot-green" : "");
      dot.style.background = isOpen ? "" : "#94A3B8";
    }
  }

  async function toggleLogWindow(forceAction = "toggle") {
    const method =
      forceAction === "open"
        ? "log_window_open"
        : forceAction === "close"
        ? "log_window_close"
        : "log_window_toggle";
    try {
      const res = await rpc(method, {}, { silent: true });
      if (res && res.supported === false) {
        // Browser-only debug fallback modal if running outside Qt shell
        const lg = await rpc("telemetry_get_logs", { limit: 120 }, { silent: true });
        const rows = ((lg && lg.logs) || [])
          .slice()
          .reverse()
          .map(
            (x) =>
              `<div style="padding:4px 0;border-bottom:1px dashed #334155;font-family:monospace;font-size:11.5px;"><span style="color:#94A3B8;">[${escapeHtml(x.ts || "")}]</span> <strong style="color:#38BDF8;">[${escapeHtml(x.stage || x.level || "INFO")}]</strong> ${escapeHtml(x.message || "")}</div>`
          )
          .join("");
        openModalBridge({
          title: "实时运行遥测日志",
          width: "620px",
          bodyHtml: `<div style="background:#0F172A;color:#E2E8F0;padding:12px;border-radius:8px;max-height:420px;overflow-y:auto;">${rows || "暂无运行日志"}</div>`,
        });
        return res;
      }
      syncTopLogWinButtonState(Boolean(res && res.visible));
      return res;
    } catch (_e) {
      return null;
    }
  }

  function closeModalBridge() {
    if (window.GuaModals && typeof window.GuaModals.closeModal === "function") {
      window.GuaModals.closeModal();
      return;
    }
    const backdrop = document.getElementById("modalBackdrop");
    if (backdrop) backdrop.hidden = true;
  }

  /* ==================== Public Namespace Export ==================== */
  window.GuaShop = {
    SIX_SLOTS,
    state,
    rpc,
    onEvent,
    toast,
    escapeHtml,
    basename,
    fileUrl,
    fileToUrl: fileUrl,
    mediaUrl: fileUrl,
    pickFiles,
    pickFolder,
    pickDirectory: pickFolder,
    openModal: openModalBridge,
    closeModal: closeModalBridge,
    copyToClipboard,
    readClipboard,
    getActiveProduct,
    refreshProductList,
    applyProductsState,
    renderTaskList,
    importShotsIntoActiveProduct,
    populatePresetsAndVoices,
    applySettingsToInputs,
    syncInlineAspectSelects,
    setAspectRatio,
    scheduleSaveSettings,
    switchMode,
    scanComplianceSmart,
    localScanText,
    updateJobFooter,
    resetJobFooterToIdle,
    renderTopStatusPills,
    pushUndo,
    undoLast,
    redoLast,
    canUndo,
    normalizeTimelineCuts,
    removeTimelineCutAt,
    clearTimelineCuts,
    toggleLogWindow,
    syncTopLogWinButtonState,
    bootstrapApp,
    refreshBootstrap: bootstrapApp,
  };

  document.addEventListener("DOMContentLoaded", () => {
    bindCoreEvents();
    bindStageInteractions();
    bindTimelineRangeTrim();
    bindGlobalUndoShortcuts();
    bindClipboardDetailPaste();
    bootstrapApp();
  });
})();
