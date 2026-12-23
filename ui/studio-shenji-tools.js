/* ==========================================================================
   瓜瓜带货大师 · 神机同款增强全套工作台 (studio-shenji-tools.js)
   涵盖：
     1. 商品自选库 (多来源收藏 · 自定义分组 · 已铺货/未铺货 · 批量1688找同款货源 · CSV导出)
     2. 商品透视 · 单品全量带货短视频深挖弹窗 (实时/1天/7天/30天 · 罗盘/百应接口直抓)
     3. 双口径保本 ROI 计算器 (普通可拦截/已发货退货 + 保守可二次销售/成本全损)
     4. 多商品极速混剪工坊 (1-20商品并行队列 · 工程保存/打开 · 黄金开头 · 实拍图片尾慢推 ·
        智能去黑帧 · 氛围贴纸智能避脸避字 · 人脸自动检测卡通头像贴纸挡脸 · 响度精修与成片体检)
     5. 可视化多框涂抹去水印 & 千川规格本地素材体检
   ========================================================================== */
(function () {
  "use strict";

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

  function baseName(p) {
    const s = String(p || "").replace(/\\/g, "/");
    const idx = s.lastIndexOf("/");
    return idx >= 0 ? s.slice(idx + 1) : s;
  }

  function createDefaultMixTask(index) {
    return {
      id: "sjt_" + Date.now() + "_" + index,
      product_name: `商品${index}`,
      video_paths: [],
      product_images: [],
      product_image_mode: "tail", // tail | overlay | mixed
      count: 3,
      aspect: "9:16",
      fit_mode: "blur", // blur | cover
      order: "shuffle", // shuffle | sequential
      duration_mode: "custom", // custom | fixed_clip | full
      target_duration_sec: 25,
      fixed_clip_sec: 3.5,
      intensity: "balanced", // stable | balanced | enhanced
      local_smart_selection: true,
      golden_intro_path: "",
      golden_intro_sec: 4.0,
      bgm_path: "",
      bgm_volume: 0.25,
      bgm_skip_intro_sec: 0.0,
      bgm_ducking: true,
      ambient_sticker_enabled: true,
      ambient_frequency: "advanced", // basic | advanced | super
      ambient_count: 3,
      ambient_pick_mode: "smart",
      ambient_place_mode: "smart",
      ambient_selected_ids: [],
      face_shield_enabled: false,
      face_shield_style: "avatar", // big_head | crying | anime | avatar | soft | pixel
      face_avatar_id: "av_shorthair_cat",
      face_shield_coverage: "full",
      watermark_text: "",
      watermark_opacity: 0.30,
      write_cover: true,
      loudnorm_enabled: true,
    };
  }

  const sjState = {
    // Sticker catalog cache
    stickersLoaded: false,
    ambientStickers: [],
    avatarStickers: [],
    faceStyles: [],

    // Selection Workbench sub-mode: "embedded_browser" | "self_picks" | "roi_calc"
    radarSubTab: "embedded_browser",
    selfPicks: [],
    selfPickGroups: ["默认分组", "高佣爆品", "待测新品", "同行跟款"],
    selfPickFilterSource: "all",
    selfPickFilterGroup: "全部分组",
    selfPickFilterStatus: "all",
    selfPickKeyword: "",
    selfPickChecked: new Set(),

    // ROI Calculator state
    roi: {
      caliber: "normal", // normal | conservative
      refund_cost_mode: "intercepted", // intercepted | returned
      return_product_cost_mode: "resellable", // resellable | full_loss
      selling_price: "59.9",
      product_cost: "18.0",
      shipping_cost: "3.2",
      shipping_insurance: "0.8",
      platform_rate: "5",
      return_rate: "15",
      commission_rate: "10",
      other_cost: "0",
      return_product_loss_rate: "100",
      return_shipping_cost: "0",
      result: null,
    },

    // Remix top mode: "shenji_multi" | "classic_formula"
    remixTopTab: "classic_formula",
    mixTasks: [createDefaultMixTask(1)],
    activeMixTaskIdx: 0,
    mixOutputDir: "",
    mixRunning: false,
    mixResults: [],

    // Uncut sub-tools: "fission" | "watermark_box" | "material_qc"
    uncutSubTab: "fission",
    uncutStickerPrefs: {
      ambient_sticker_enabled: false,
      ambient_frequency: "advanced",
      ambient_count: 3,
      ambient_selected_ids: [],
      face_shield_enabled: false,
      face_shield_style: "avatar",
      face_avatar_id: "av_shorthair_cat",
      face_shield_coverage: "full",
    },

    // Box Watermark Remover state
    wmVideos: [],
    wmPreviewUrl: "",
    wmPreviewTime: 1.0,
    wmDuration: 10.0,
    wmBoxes: [], // [{x, y, w, h}] normalized 0..1
    wmOutputDir: "",
    wmRunning: false,
    wmResults: [],

    // Material Health Inspector state
    qcVideos: [],
    qcRunning: false,
    qcFixing: false,
    qcFitMode: "blur",
    qcReport: null,
    qcFixedOutputs: [],

    // Smart Video Keyframe Extractor (`爆款视频抽图`) state
    vfVideos: [],
    vfFramesPerVideo: 9,
    vfRemoveWatermark: true,
    vfRemoveSubtitles: false,
    vfOutputDir: "",
    vfRunning: false,
    vfReport: null,
    vfActiveVideoIdx: 0,
    vfSelectedIds: new Set(),
  };

  function ensureShenjiStyles() {
    if (document.getElementById("gsShenjiToolsStyle")) return;
    const st = document.createElement("style");
    st.id = "gsShenjiToolsStyle";
    st.textContent = `
      .mode-panel#panel-remix.is-active {
        display: flex; flex-direction: column; gap: 8px;
      }
      .sj-subbar {
        display: flex; align-items: center; justify-content: space-between; gap: 10px;
        padding: 7px 12px; background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px;
        margin-bottom: 8px; flex-wrap: wrap;
      }
      .sj-subtabs { display: inline-flex; gap: 5px; background: #F1F5F9; padding: 3px; border-radius: 8px; flex-wrap: wrap; }
      .sj-subtab {
        height: 28px; padding: 0 12px; border: none; border-radius: 6px; background: transparent;
        color: #475569; font-size: 12px; font-weight: 700; cursor: pointer; display: inline-flex; align-items: center; gap: 5px;
      }
      .sj-subtab:hover { color: #0F172A; }
      .sj-subtab.is-active { background: #FFFFFF; color: #2563EB; box-shadow: 0 1px 3px rgba(15,23,42,0.1); }
      .sj-grid-2 { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px; }
      .sj-card {
        background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px; padding: 12px;
        display: flex; flex-direction: column; gap: 9px;
      }
      .sj-card-hd { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
      .sj-step-badge {
        display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px;
        border-radius: 6px; background: #EFF6FF; color: #2563EB; font-size: 11px; font-weight: 800;
      }
      .sj-card-title { font-size: 13px; font-weight: 700; color: #0F172A; }
      .sj-sticker-grid {
        display: grid; grid-template-columns: repeat(auto-fill, minmax(74px, 1fr)); gap: 6px;
        max-height: 176px; overflow-y: auto; padding: 6px; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 8px;
      }
      .sj-sticker-item {
        display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 5px 4px;
        border-radius: 7px; border: 1.5px solid #E2E8F0; background: #FFFFFF; cursor: pointer; position: relative;
      }
      .sj-sticker-item.is-selected { border-color: #2563EB; background: #EFF6FF; }
      .sj-sticker-item img { width: 52px; height: 42px; object-fit: contain; pointer-events: none; }
      .sj-sticker-item span { font-size: 10.5px; color: #334155; font-weight: 600; text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; width: 100%; }
      .sj-task-pills { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
      .sj-task-pill {
        height: 28px; padding: 0 11px; border-radius: 7px; border: 1px solid #CBD5E1; background: #F8FAFC;
        font-size: 12px; font-weight: 700; color: #334155; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
      }
      .sj-task-pill.is-active { background: #2563EB; border-color: #2563EB; color: #FFFFFF; }
      .sj-roi-hero {
        padding: 14px 16px; border-radius: 10px; background: linear-gradient(135deg, #EFF6FF, #DBEAFE);
        border: 1px solid #BFDBFE; display: flex; align-items: center; justify-content: space-between;
      }
      .sj-roi-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
      .sj-roi-metric { padding: 9px 10px; border-radius: 8px; background: #F8FAFC; border: 1px solid #E2E8F0; }
      .sj-roi-metric span { font-size: 11px; color: #64748B; display: block; margin-bottom: 3px; }
      .sj-roi-metric strong { font-size: 14px; color: #0F172A; font-weight: 800; }
      .sj-wm-stage {
        position: relative; display: inline-block; max-width: 100%; max-height: 430px;
        border: 1.5px solid #94A3B8; border-radius: 8px; overflow: hidden; user-select: none; cursor: crosshair; background: #0F172A;
      }
      .sj-wm-stage img { display: block; max-height: 426px; max-width: 100%; pointer-events: none; }
      .sj-wm-rect {
        position: absolute; border: 2px solid #EF4444; background: rgba(239, 68, 68, 0.24);
        box-sizing: border-box; pointer-events: auto;
      }
      .sj-wm-rect-del {
        position: absolute; right: -8px; top: -8px; width: 17px; height: 17px; border-radius: 50%;
        background: #EF4444; color: #FFF; font-size: 11px; line-height: 17px; text-align: center; cursor: pointer; font-weight: 800;
      }
    `;
    document.head.appendChild(st);
  }

  async function ensureStickerCatalogLoaded(force) {
    const G = getG();
    if (!G || (sjState.stickersLoaded && !force)) return;
    try {
      const res = await G.rpc("sticker_catalog", {}, { silent: true });
      if (res && res.ok) {
        sjState.ambientStickers = Array.isArray(res.ambient) ? res.ambient : [];
        sjState.avatarStickers = Array.isArray(res.avatars) ? res.avatars : [];
        sjState.faceStyles = Array.isArray(res.face_styles) ? res.face_styles : [];
        sjState.stickersLoaded = true;
      }
    } catch (_) {}
  }

  function resolveProductUrlClient(item) {
    if (!item) return "";
    const plat = String(item.platform || item.source || "").toLowerCase();
    const isWx = /(wechat|weixin|qq|视频号|腾讯)/.test(plat);
    const isKs = /(kuaishou|jinniu|快手|金牛)/.test(plat);
    const pu = String(item.product_url || "").trim();
    const puIsWrongByteDance = /(haohuo\.jinritemai\.com|douyin\.com|iesdouyin\.com)/i.test(pu);
    if (/^https?:\/\//i.test(pu) && !((isWx || isKs) && puIsWrongByteDance)) return pu;

    const pid = String(item.product_id || "").trim();
    const su = String(item.share_url || "").trim();
    const suIsByteDance = /(haohuo\.jinritemai\.com|douyin\.com|iesdouyin\.com)/i.test(su);

    if (isWx) {
      if (/^\d{6,22}$/.test(pid)) return "https://ad.qq.com/cm/optimization/recommend";
      if (/^https?:\/\//i.test(su) && !suIsByteDance) return su;
      return "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION";
    }
    if (isKs) {
      if (/^\d{8,22}$/.test(pid)) return `https://app.kwaixiaodian.com/merchant/shop/detail?id=${pid}`;
      if (/^https?:\/\//i.test(su) && !suIsByteDance) return su;
      return "";
    }
    if (/^\d{12,22}$/.test(pid)) {
      return `https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=${pid}`;
    }
    if (/^https?:\/\//i.test(su)) return su;
    const aid = String(item.aweme_id || "").trim();
    if (/^\d{15,22}$/.test(aid)) return `https://www.douyin.com/video/${aid}`;
    return "";
  }

  async function viewProductDetail(item) {
    const G = getG();
    if (!G || !item) return;
    try {
      const res = await G.rpc("radar_open_product_url", {
        product_url: item.product_url || "",
        product_id: item.product_id || "",
        product_name: item.display_product_name || item.product_name || item.name || item.title || "",
        platform: item.platform || item.source || "buyin",
        share_url: item.share_url || "",
        aweme_id: item.aweme_id || "",
      });
      toast(`已在【${(res && res.browser_name) || "持久化浏览器"}】打开商品详情页`);
    } catch (err) {
      toast(`打开商品页失败：${err.message || err}`, true);
    }
  }

  async function copyProductLink(item) {
    const G = getG();
    if (!G || !item) return;
    const link = resolveProductUrlClient(item);
    if (!link) {
      const fallbackTxt = String(item.display_product_name || item.product_name || item.title || "").trim();
      if (!fallbackTxt) return toast("该条目暂无可复制的商品链接", true);
      await G.copyToClipboard(fallbackTxt);
      toast(`该条暂未抓到商品ID，已复制商品名称：${fallbackTxt.slice(0, 24)}`);
      return;
    }
    const ok = await G.copyToClipboard(link);
    const isDirectProd = Boolean(item.product_id || /(haohuo\.jinritemai\.com|kwaixiaodian\.com|1688\.com|taobao\.com)/i.test(link));
    toast(
      ok
        ? `已复制${isDirectProd ? "商品链接" : "带货原片链接"}：${link.slice(0, 44)}${link.length > 44 ? "..." : ""}`
        : "复制链接失败",
      !ok
    );
  }

  async function open1688LoginWindow() {
    const G = getG();
    if (!G) return;
    try {
      const res = await G.rpc("radar_open_1688_login", {});
      toast((res && res.message) || "已弹出 1688 登录专窗（扫码后永久保留 Cookie）");
    } catch (err) {
      toast(`打开 1688 专窗失败：${err.message || err}`, true);
    }
  }

  function openPasteProductLinkModal(onDone) {
    const G = getG();
    if (!G) return;
    G.openModal({
      title: "+ 粘贴商品链接 / 抖店好货链接加入选品库",
      width: "520px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px; font-size:12.5px;">
          <div style="color:#475569; line-height:1.55;">
            支持粘贴 <strong>抖店好货链接</strong>（<code>haohuo.jinritemai.com/...?id=...</code>）、<strong>巨量百应/罗盘商品链接</strong>、<strong>1688链接</strong> 或 <strong>带商品标题的分享口令</strong>（支持多行批量粘贴）：
          </div>
          <textarea class="ctrl-input" id="sjPasteProdLinkTa" rows="5" placeholder="示例：\n妈妈装秋冬新款加绒棉服外套 https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=3689123456789012345" style="width:100%; height:115px; padding:8px 10px; resize:vertical; font-size:12px;"></textarea>
          <div style="display:flex; align-items:center; gap:8px;">
            <span>归入分组：</span>
            <select class="ctrl-select" id="sjPasteProdGrpSel">
              ${sjState.selfPickGroups.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("")}
            </select>
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="sjPasteProdConfirm">解析并加入选品库</button>
      `,
      onMount(bEl, fEl) {
        const ta = bEl.querySelector("#sjPasteProdLinkTa");
        if (ta) setTimeout(() => ta.focus(), 40);
        fEl.querySelector("#sjPasteProdConfirm").onclick = async () => {
          const txt = String((ta && ta.value) || "").trim();
          const grp = (bEl.querySelector("#sjPasteProdGrpSel") || {}).value || "默认分组";
          if (!txt) return toast("请先粘贴商品链接或分享文本", true);
          try {
            const res = await G.rpc("self_pick_add_by_link", { text: txt, group: grp });
            G.closeModal();
            await refreshSelfPicks();
            if (typeof onDone === "function") onDone();
            toast(`已成功解析并加入商品自选库（当前共 ${(res && res.total) || 1} 款）`);
          } catch (err) {
            toast(`解析失败：${err.message || err}`, true);
          }
        };
      },
    });
  }

  /* ==================== 1. 商品透视 · 单品全量带货视频深挖弹窗 ==================== */
  async function openProductInsightModal(seedItem) {
    const G = getG();
    if (!G || !seedItem) return;
    const prodId = String(seedItem.product_id || "").trim();
    const prodName = String(seedItem.product_name || seedItem.name || seedItem.title || "当前商品").trim();
    const plat = String(seedItem.platform || "compass");
    let activePeriod = "7d";
    let insightItems = [];
    const checkedSet = new Set();

    G.openModal({
      title: `商品透视 · 全量带货短视频深挖 — ${prodName.slice(0, 32)}`,
      width: "840px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:10px; font-size:12px;">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; padding:8px 10px; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px;">
            <div style="display:flex; align-items:center; gap:6px;">
              <span style="font-weight:700; color:#0F172A;">统计周期：</span>
              <div class="seg-group" id="sjInsightPeriodSeg">
                <button type="button" class="seg-btn" data-p="realtime">实时</button>
                <button type="button" class="seg-btn" data-p="1d">近1天</button>
                <button type="button" class="seg-btn is-active" data-p="7d">近7天</button>
                <button type="button" class="seg-btn" data-p="30d">近30天</button>
              </div>
              <span id="sjInsightStatBadge" class="bar-label" style="margin-left:6px;">正在拉取官方关联带货视频...</span>
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-xs" id="sjInsightViewProd">查看商品</button>
              <button type="button" class="btn btn-xs" id="sjInsightCopyProdLink">复制商品链接</button>
              <button type="button" class="btn btn-xs" id="sjInsightAddSelfPick">加入自选品库</button>
              <button type="button" class="btn btn-xs btn-soft-blue" id="sjInsightImg1688" title="提取商品原图上传 1688 拍立淘识图找同款工厂货源">1688图搜货源</button>
              <button type="button" class="btn btn-xs" id="sjInsightSearch1688">货 1688词搜</button>
              <button type="button" class="btn btn-xs btn-soft-blue" id="sjInsightCalcRoi">测算保本ROI</button>
            </div>
          </div>
          <div id="sjInsightListBox" style="max-height:400px; overflow-y:auto; display:flex; flex-direction:column; gap:6px; padding-right:2px;"></div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn btn-xs" id="sjInsightSelAll">全选 / 反选</button>
        <button type="button" class="btn btn-xs" id="sjInsightDeletePicked" style="color:#DC2626; border-color:#FCA5A5; background:#FEF2F2; font-weight:700;">删除所选</button>
        <button type="button" class="btn" id="sjInsightCopyLinks">批量复制链接</button>
        <button type="button" class="btn btn-soft-blue" id="sjInsightSendFission">送一刀不剪裂变</button>
        <button type="button" class="btn btn-primary" id="sjInsightDownload">无水印下载所选</button>
      `,
      onMount(bodyEl, footEl) {
        const listBox = bodyEl.querySelector("#sjInsightListBox");
        const statBadge = bodyEl.querySelector("#sjInsightStatBadge");

        const renderList = () => {
          if (!insightItems.length) {
            listBox.innerHTML = `<div style="padding:28px; text-align:center; color:#64748B;">暂无该周期关联带货短视频（若需拉取罗盘/百应单品198+全量视频，请保持对应平台窗口处于已登录状态）</div>`;
            return;
          }
          listBox.innerHTML = insightItems.map((it, idx) => {
            const id = it.id || it.aweme_id || String(idx);
            const isChk = checkedSet.has(id);
            const hasPlayable = Boolean(it.local_video_path || it.video_url || it.share_url || it.aweme_id);
            return `
              <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:8px 10px; border:1px solid #E2E8F0; border-radius:8px; background:#FFFFFF;">
                <label style="display:flex; align-items:center; gap:9px; min-width:0; flex:1; cursor:pointer;">
                  <input type="checkbox" class="sj-ins-chk" data-id="${esc(id)}" ${isChk ? "checked" : ""} />
                  <div style="min-width:0; flex:1;">
                    <div style="font-weight:700; color:#0F172A; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(it.title || prodName)}</div>
                    <div style="font-size:11px; color:#64748B; display:flex; gap:10px; flex-wrap:wrap; margin-top:2px;">
                      <span>达人/店铺：<strong>${esc(it.author_or_shop || "带货达人")}</strong></span>
                      ${it.sales_or_cost ? `<span>支付/结算：<strong style="color:#DC2626;">${esc(it.sales_or_cost)}</strong></span>` : ""}
                      ${it.play_text ? `<span>播放：${esc(it.play_text)}</span>` : ""}
                      ${it.ctr_text ? `<span>点击率：${esc(it.ctr_text)}</span>` : ""}
                      ${it.orders_text ? `<span>成交单数：${esc(it.orders_text)}</span>` : ""}
                    </div>
                  </div>
                </label>
                <div style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
                  ${hasPlayable ? `<button type="button" class="btn btn-xs" data-ins-prev-idx="${idx}">秒播</button>` : ""}
                  <span class="card-tag tag-blue">#${idx + 1}</span>
                </div>
              </div>
            `;
          }).join("");

          listBox.querySelectorAll(".sj-ins-chk").forEach((c) => {
            c.onchange = () => {
              if (c.checked) checkedSet.add(c.dataset.id);
              else checkedSet.delete(c.dataset.id);
            };
          });
          listBox.querySelectorAll("[data-ins-prev-idx]").forEach((btn) => {
            btn.onclick = (ev) => {
              ev.stopPropagation();
              const targetIt = insightItems[Number(btn.dataset.insPrevIdx)];
              if (!targetIt) return;
              if (window.GuaRadarUncut && typeof window.GuaRadarUncut.openVideoPreviewModal === "function") {
                window.GuaRadarUncut.openVideoPreviewModal(targetIt);
              } else {
                const u = targetIt.video_url || targetIt.share_url || (targetIt.aweme_id ? `https://www.douyin.com/video/${targetIt.aweme_id}` : "");
                G.rpc("native_video_preview", {
                  item_id: targetIt.id || "",
                  platform: targetIt.platform || plat,
                  title: targetIt.title || prodName,
                  platform_label: targetIt.platform_label || "商品透视视频",
                  video_path: targetIt.local_video_path || "",
                  video_url: u,
                  decode_key: targetIt.decode_key || "",
                }, { silent: true }).catch(() => {});
              }
            };
          });
        };

        const loadPeriod = async (p) => {
          activePeriod = p;
          bodyEl.querySelectorAll("#sjInsightPeriodSeg .seg-btn").forEach((b) => {
            b.classList.toggle("is-active", b.dataset.p === p);
          });
          if (statBadge) statBadge.textContent = "正在读取视频列表与成交指标...";
          try {
            const res = await G.rpc("radar_product_insight", {
              product_id: prodId,
              product_name: prodName,
              platform: plat,
              period: p,
            }, { silent: true });
            insightItems = Array.isArray(res && res.items) ? res.items : [];
            checkedSet.clear();
            insightItems.forEach((it, i) => checkedSet.add(it.id || it.aweme_id || String(i)));
            if (statBadge) {
              statBadge.textContent = `共加载 ${insightItems.length} 条关联带货视频${res && res.live_api_count ? `（官方接口实时深挖新增 ${res.live_api_count} 条）` : ""}`;
            }
            if (res && res.live_api_count && window.GuaRadarUncut && typeof window.GuaRadarUncut.refreshList === "function") {
              window.GuaRadarUncut.refreshList({ preserveScroll: true }).catch(() => {});
            }
            renderList();
          } catch (err) {
            if (statBadge) statBadge.textContent = `加载失败：${err.message || err}`;
          }
        };

        bodyEl.querySelectorAll("#sjInsightPeriodSeg .seg-btn").forEach((b) => {
          b.onclick = () => loadPeriod(b.dataset.p);
        });

        const vpBtn = bodyEl.querySelector("#sjInsightViewProd");
        if (vpBtn) vpBtn.onclick = () => viewProductDetail(seedItem);
        const cpBtn = bodyEl.querySelector("#sjInsightCopyProdLink");
        if (cpBtn) cpBtn.onclick = () => copyProductLink(seedItem);
        bodyEl.querySelector("#sjInsightAddSelfPick").onclick = async () => {
          await addProductToSelfPicks(seedItem);
        };
        const img1688Btn = bodyEl.querySelector("#sjInsightImg1688");
        if (img1688Btn) {
          img1688Btn.onclick = async () => {
            await search1688ByImage(seedItem);
          };
        }
        bodyEl.querySelector("#sjInsightSearch1688").onclick = async () => {
          await search1688ForQueries([prodName]);
        };
        bodyEl.querySelector("#sjInsightCalcRoi").onclick = () => {
          G.closeModal();
          prefillAndSwitchToRoi(seedItem);
        };

        footEl.querySelector("#sjInsightSelAll").onclick = () => {
          const allOn = insightItems.length > 0 && checkedSet.size === insightItems.length;
          checkedSet.clear();
          if (!allOn) insightItems.forEach((it, i) => checkedSet.add(it.id || it.aweme_id || String(i)));
          renderList();
        };

        const getPicked = () => insightItems.filter((it, i) => checkedSet.has(it.id || it.aweme_id || String(i)));

        const delInsBtn = footEl.querySelector("#sjInsightDeletePicked");
        if (delInsBtn) {
          delInsBtn.onclick = async () => {
            const picked = getPicked();
            if (!picked.length) return toast("请至少勾选 1 条要删除的视频", true);
            const dbIds = picked.map((x) => x.id).filter(Boolean);
            if (dbIds.length) {
              await G.rpc("radar_delete_items", { item_ids: dbIds, clear_all: false });
            }
            const pickedKeySet = new Set(picked.map((it) => it.id || it.aweme_id || it.title));
            insightItems = insightItems.filter((it) => !pickedKeySet.has(it.id || it.aweme_id || it.title));
            checkedSet.clear();
            renderList();
            if (window.GuaRadarUncut && window.GuaRadarUncut.refreshList) {
              window.GuaRadarUncut.refreshList({ preserveScroll: true });
            }
            toast(`已删除所选 ${picked.length} 条关联视频`);
          };
        }

        footEl.querySelector("#sjInsightCopyLinks").onclick = async () => {
          const picked = getPicked();
          const links = picked.map((x) => x.share_url || x.video_url || (x.aweme_id ? `https://www.douyin.com/video/${x.aweme_id}` : "")).filter(Boolean);
          if (!links.length) return toast("所选条目暂无可复制视频链接", true);
          await G.copyToClipboard(links.join("\n"));
          toast(`已复制 ${links.length} 条带货视频链接到剪贴板`);
        };

        footEl.querySelector("#sjInsightSendFission").onclick = async () => {
          const picked = getPicked();
          if (!picked.length) return toast("请至少勾选 1 条带货视频", true);
          const ids = picked.map((x) => x.id).filter(Boolean);
          G.closeModal();
          if (ids.length && window.GuaRadarUncut && window.GuaRadarUncut.sendItemsToFission) {
            await window.GuaRadarUncut.sendItemsToFission(ids);
          } else if (window.GuaUncutFission && window.GuaUncutFission.importFromRadar) {
            await window.GuaUncutFission.importFromRadar(picked);
          }
        };

        footEl.querySelector("#sjInsightDownload").onclick = async () => {
          const ids = getPicked().map((x) => x.id).filter(Boolean);
          if (!ids.length) return toast("请至少勾选 1 条带货视频", true);
          G.closeModal();
          if (window.GuaRadarUncut && window.GuaRadarUncut.downloadByIds) {
            await window.GuaRadarUncut.downloadByIds(ids);
          }
        };

        loadPeriod("7d");
      },
    });
  }

  /* ==================== 2. 商品自选库 & 1688 找同款货源 ==================== */
  async function addProductToSelfPicks(item) {
    const G = getG();
    if (!G || !item) return;
    try {
      const res = await G.rpc("self_pick_add", {
        products: [{
          product_id: item.product_id || "",
          product_name: item.product_name || item.name || "",
          title: item.title || item.name || "",
          author_or_shop: item.shop_name || item.author_or_shop || "",
          platform: item.platform || "compass",
          source_label: item.platform_label || "",
          product_price: item.product_price || item.price || "",
          commission_rate: item.commission_rate || "",
          sales_or_cost: item.sales_text || item.sales_or_cost || "",
          cover_url: item.product_cover || item.cover || "",
          product_url: item.product_url || "",
          share_url: item.share_url || item.video_url || "",
          aweme_id: item.aweme_id || "",
          category: item.category || "",
          video_count: (item.videos && item.videos.length) || 1,
        }],
      });
      toast(`已加入商品自选库（当前自选共 ${(res && res.total) || 1} 款）`);
      await refreshSelfPicks();
      if (window.GuaRadarUncut && typeof window.GuaRadarUncut.renderInPlace === "function") {
        window.GuaRadarUncut.renderInPlace();
      }
    } catch (err) {
      toast(`加入自选失败：${err.message || err}`, true);
    }
  }

  async function search1688ForQueries(queries) {
    const G = getG();
    const validQueries = (Array.isArray(queries) ? queries : [queries])
      .map((x) => String(x || "").trim())
      .filter(Boolean);
    if (!G || !validQueries.length) {
      toast("请先选择有效的商品标题后再找 1688 货源", true);
      return;
    }
    try {
      const res = await G.rpc("self_pick_search_1688", { queries: validQueries, open_browser: true });
      const items = (res && res.items) || [];
      if (items.length) {
        toast((res && res.message) || `已在持久化专窗打开 ${Math.min(5, items.length)} 个 1688 同款货源搜索页`);
      } else {
        toast("未能从标题中提取出有效商品词，请先点击「」修改商品名称后再找 1688 货源", true);
      }
    } catch (err) {
      toast(`1688 找货源失败：${err.message || err}`, true);
    }
  }

  async function search1688ByImage(target) {
    const G = getG();
    if (!G || !target) return;
    try {
      toast("正在提取高清商品原图并打开 1688 拍立淘匹配源头同款货源...");
      const res = await G.rpc("self_pick_search_1688_image", {
        pick_id: target.pick_id || "",
        item_id: target.id || "",
        image_url: target.product_cover || target.cover_url || target.cover || "",
        video_path: target.local_video_path || target.uncut_output_path || "",
        fallback_keyword: target.display_product_name || target.product_name || target.title || target.name || "",
        open_browser: true,
      });
      toast((res && res.message) || "已在 1688 持久化标签自动上传商品原图搜同款货源！");
    } catch (err) {
      toast(`1688 以图搜货源失败：${err.message || err}`, true);
    }
  }

  async function pushVideosToQianchuan(videoPaths) {
    const G = getG();
    if (!G) return;
    const paths = (Array.isArray(videoPaths) ? videoPaths : [videoPaths]).map((p) => String(p || "").trim()).filter(Boolean);
    try {
      const res = await G.rpc("qianchuan_push_videos", { video_paths: paths, open_browser: true });
      toast((res && res.message) || `已将 ${(res && res.count) || paths.length} 条成片挂载至内置千川直传通道！`);
    } catch (err) {
      toast(`推送千川素材库失败：${err.message || err}`, true);
    }
  }

  async function openQianchuanWasteCleaner() {
    const G = getG();
    if (!G) return;
    try {
      const res = await G.rpc("qianchuan_open_cleaner", { open_browser: true });
      toast((res && res.message) || "已打开内置巨量千川并唤起「废片扫描清理管家」！");
    } catch (err) {
      toast(`打开千川废片管家失败：${err.message || err}`, true);
    }
  }

  async function refreshSelfPicks() {
    const G = getG();
    if (!G) return;
    try {
      const res = await G.rpc("self_pick_list", {
        source: sjState.selfPickFilterSource,
        group: sjState.selfPickFilterGroup,
        status: sjState.selfPickFilterStatus,
        keyword: sjState.selfPickKeyword,
      }, { silent: true });
      if (res && res.ok) {
        sjState.selfPicks = Array.isArray(res.items) ? res.items : [];
        if (Array.isArray(res.groups) && res.groups.length) sjState.selfPickGroups = res.groups;
      }
    } catch (_) {}
  }

  function prefillAndSwitchToRoi(item) {
    if (item) {
      const rawP = String(item.product_price || item.price || "").replace(/[^\d.]/g, "");
      if (rawP && Number(rawP) > 0) sjState.roi.selling_price = rawP;
      const rawC = String(item.commission_rate || "").replace(/[^\d.]/g, "");
      if (rawC && Number(rawC) >= 0) sjState.roi.commission_rate = rawC;
    }
    sjState.radarSubTab = "roi_calc";
    computeRoiLive();
    if (window.GuaRadarUncut && window.GuaRadarUncut.refreshList) {
      window.GuaRadarUncut.refreshList();
    }
  }

  function renderSelfPickPanelHtml() {
    const list = sjState.selfPicks;
    const chkCnt = list.filter((x) => sjState.selfPickChecked.has(x.pick_id)).length;
    const allChecked = list.length > 0 && chkCnt === list.length;
    return `
      <div class="sj-card" style="flex:1; min-height:0; overflow:hidden;">
        <div class="sj-card-hd">
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            <label style="display:inline-flex; align-items:center; gap:5px; padding:3px 9px; border-radius:6px; background:#F8FAFC; border:1px solid #CBD5E1; font-size:12px; font-weight:700; color:#0F172A; cursor:pointer; user-select:none;">
              <input type="checkbox" id="sjSpSelectAllChk" ${allChecked ? "checked" : ""} ${!list.length ? "disabled" : ""} />
              <span>全选全部 (${chkCnt}/${list.length})</span>
            </label>
            <strong style="font-size:13.5px; color:#0F172A;">商品自选库（共 ${list.length} 款收藏爆品）</strong>
            <select class="ctrl-select" id="sjSpSourceSel">
              <option value="all" ${sjState.selfPickFilterSource === "all" ? "selected" : ""}>全部来源</option>
              <option value="compass" ${sjState.selfPickFilterSource === "compass" ? "selected" : ""}>电商罗盘自选</option>
              <option value="buyin" ${sjState.selfPickFilterSource === "buyin" ? "selected" : ""}>巨量百应/精选联盟</option>
              <option value="qianchuan" ${sjState.selfPickFilterSource === "qianchuan" ? "selected" : ""}>巨量千川自选</option>
              <option value="kuaishou_jinniu" ${sjState.selfPickFilterSource === "kuaishou_jinniu" ? "selected" : ""}>快手磁力金牛</option>
              <option value="wechat_channels" ${sjState.selfPickFilterSource === "wechat_channels" ? "selected" : ""}>微信视频号/Creative+</option>
            </select>
            <select class="ctrl-select" id="sjSpGroupSel">
              <option value="全部分组">全部分组</option>
              ${sjState.selfPickGroups.map((g) => `<option value="${esc(g)}" ${sjState.selfPickFilterGroup === g ? "selected" : ""}>${esc(g)}</option>`).join("")}
            </select>
            <select class="ctrl-select" id="sjSpStatusSel">
              <option value="all" ${sjState.selfPickFilterStatus === "all" ? "selected" : ""}>全部铺货状态</option>
              <option value="unpublished" ${sjState.selfPickFilterStatus === "unpublished" ? "selected" : ""}>未铺货</option>
              <option value="published" ${sjState.selfPickFilterStatus === "published" ? "selected" : ""}>已铺货</option>
            </select>
            <input type="search" class="ctrl-input" id="sjSpKwInp" value="${esc(sjState.selfPickKeyword)}" placeholder="搜商品名 / 店铺 / 备注..." style="width:155px;" />
            <button type="button" class="btn btn-xs" id="sjSpNewGroupBtn">+ 新建分组</button>
            <button type="button" class="btn btn-xs btn-soft-blue" id="sjSpAddLinkBtn">+ 粘贴商品链接加选品</button>
          </div>
          <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-xs" id="sjSpSelectAllBtn" ${!list.length ? "disabled" : ""}>${allChecked ? "取消全选" : "一键全选"}</button>
            <button type="button" class="btn btn-xs" id="sjSp1688LoginBtn" title="弹出 1688 持久化专窗登录账号，登录一次永久保留 Cookie">1688账号(留Cookie)</button>
            <button type="button" class="btn btn-sm" id="sjSpBatch1688">货 批量找 1688 货源 (${chkCnt || list.length})</button>
            <button type="button" class="btn btn-sm btn-soft-blue" id="sjSpExportCsv">导出选品 CSV 表格</button>
            <button type="button" class="btn btn-sm" id="sjSpDeleteSelected" ${!chkCnt ? "disabled" : ""} style="${chkCnt ? "color:#DC2626; border-color:#FCA5A5; background:#FEF2F2; font-weight:700;" : ""}">删除所选 (${chkCnt})</button>
          </div>
        </div>

        <div style="flex:1; min-height:0; overflow-y:auto; display:flex; flex-direction:column; gap:6px; padding-right:2px;">
          ${!list.length ? `
            <div style="padding:36px; text-align:center; color:#64748B; font-size:12.5px;">
              当前自选品库为空 · 在网页外挂条或「爆款选品与视频榜」任意商品/视频旁点击 <strong>加入选品</strong>（或上方 <strong>+ 粘贴商品链接加选品</strong>）即可一键沉淀分组跟品、查看商品、复制链接并批量找 1688 同款货源
            </div>
          ` : list.map((it) => {
            const isPub = it.listing_status === "published";
            const isChk = sjState.selfPickChecked.has(it.pick_id);
            const cleanDispName = it.display_product_name || it.product_name || "未命名自选商品";
            const showRawCaption = it.video_title && it.video_title !== cleanDispName;
            const _gs = window.GuaShop;
            const mcpP = Number((_gs && _gs.state && _gs.state.mcp_state && _gs.state.mcp_state.port) || 0);
            const covSrc = it.cover_url && /^https?:\/\//i.test(it.cover_url)
              ? (mcpP > 0 ? `http://127.0.0.1:${mcpP}/api/cover.jpg?cover_url=${encodeURIComponent(it.cover_url)}` : it.cover_url)
              : "";
            return `
              <div class="sj-sp-row" data-sp-row-id="${esc(it.pick_id)}" style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px 12px; padding:9px 11px; border:1px solid #E2E8F0; border-radius:8px; background:#FFFFFF;">
                <div style="display:flex; align-items:center; gap:9px; min-width:240px; flex:1 1 300px;">
                  <input type="checkbox" class="sj-sp-chk" data-id="${esc(it.pick_id)}" ${isChk ? "checked" : ""} />
                  ${covSrc ? `<img src="${esc(covSrc)}" alt="" loading="lazy" onerror="this.style.display='none'" style="width:40px; height:40px; border-radius:6px; object-fit:cover; border:1px solid #E2E8F0; flex-shrink:0;" />` : ""}
                  <div style="min-width:0; flex:1;">
                    <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                      <span class="card-tag tag-blue">${esc(it.source_label || "罗盘自选")}</span>
                      <span class="card-tag">${esc(it.group || "默认分组")}</span>
                      <strong style="font-size:12.5px; color:#0F172A; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(cleanDispName)}">${esc(cleanDispName)}</strong>
                      <button type="button" class="btn btn-xs" data-sp-rename-id="${esc(it.pick_id)}" title="修改商品名称（精准匹配 1688 搜索词）" style="height:20px; padding:0 5px; font-size:10.5px;">改名</button>
                    </div>
                    <div style="font-size:11.5px; color:#64748B; display:flex; gap:12px; flex-wrap:wrap; margin-top:3px;">
                      <span>店铺/达人：${esc(it.shop_name || "--")}</span>
                      ${it.product_id ? `<span>商品ID：<code>${esc(it.product_id)}</code></span>` : ""}
                      ${it.price ? `<span>售价：<strong>¥${esc(String(it.price).replace(/^[¥￥]/, ""))}</strong></span>` : ""}
                      ${it.commission_rate ? `<span>佣金：<strong>${esc(it.commission_rate)}</strong></span>` : ""}
                      ${it.sales_text ? `<span>成交/跑量：<strong style="color:#DC2626;">${esc(it.sales_text)}</strong></span>` : ""}
                      <span>关联视频：<strong>${esc(it.video_count || 1)}</strong> 条</span>
                      ${showRawCaption ? `<span style="color:#94A3B8;" title="${esc(it.video_title)}">原视频文案：${esc(it.video_title.slice(0, 34))}${it.video_title.length > 34 ? "..." : ""}</span>` : ""}
                    </div>
                  </div>
                </div>
                <div style="display:flex; align-items:center; gap:5px; flex-shrink:0; flex-wrap:wrap; justify-content:flex-end;">
                  <select class="ctrl-select sj-sp-move-grp" data-id="${esc(it.pick_id)}" style="height:25px; font-size:11.5px;">
                    ${sjState.selfPickGroups.map((g) => `<option value="${esc(g)}" ${g === (it.group || "默认分组") ? "selected" : ""}>${esc(g)}</option>`).join("")}
                  </select>
                  <button type="button" class="btn btn-xs ${isPub ? "btn-soft-blue" : ""}" data-sp-toggle-pub="${esc(it.pick_id)}" data-cur="${esc(it.listing_status)}">
                    ${isPub ? "已铺货" : "未铺货"}
                  </button>
                  <button type="button" class="btn btn-xs" data-sp-view-id="${esc(it.pick_id)}" title="在已登录持久化浏览器中查看商品详情页">查看商品</button>
                  <button type="button" class="btn btn-xs" data-sp-copylink-id="${esc(it.pick_id)}" title="复制商品链接到剪贴板">复制链接</button>
                  <button type="button" class="btn btn-xs" data-sp-insight="${esc(it.pick_id)}">带货视频</button>
                  <button type="button" class="btn btn-xs btn-soft-blue" data-sp-imgsourcing-id="${esc(it.pick_id)}" title="提取商品原图自动上传 1688 拍立淘识图找源头工厂同款">图搜货源</button>
                  <button type="button" class="btn btn-xs" data-sp-sourcing-id="${esc(it.pick_id)}" title="按商品关键词去 1688 搜货源">1688词搜</button>
                  <button type="button" class="btn btn-xs" data-sp-roi="${esc(it.pick_id)}">算ROI</button>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  /* ==================== 3. 双口径保本 ROI 计算器 ==================== */
  async function computeRoiLive() {
    const G = getG();
    if (!G) return;
    const r = sjState.roi;
    if (!String(r.selling_price).trim() || Number(r.selling_price) <= 0) {
      r.result = null;
      return;
    }
    try {
      const res = await G.rpc("roi_calculate", {
        caliber: r.caliber,
        refund_cost_mode: r.refund_cost_mode,
        return_product_cost_mode: r.return_product_cost_mode,
        selling_price: Number(r.selling_price || 0),
        product_cost: Number(r.product_cost || 0),
        shipping_cost: Number(r.shipping_cost || 0),
        shipping_insurance: Number(r.shipping_insurance || 0),
        platform_rate: Number(r.platform_rate || 0),
        return_rate: Number(r.return_rate || 0),
        commission_rate: Number(r.commission_rate || 0),
        other_cost: Number(r.other_cost || 0),
        return_product_loss_rate: Number(r.return_product_loss_rate || 100),
        return_shipping_cost: Number(r.return_shipping_cost || 0),
      }, { silent: true });
      r.result = res;
    } catch (_) {
      r.result = null;
    }
  }

  function renderRoiResultBodyHtml(res) {
    return `
      <div class="sj-card-hd">
        <span class="sj-card-title">保本测算结果（ROI 口径：支付 GMV ÷ 广告消耗）</span>
      </div>
      ${res ? (res.profitable ? `
        <div class="sj-roi-hero">
          <div>
            <div style="font-size:12px; color:#1E40AF; font-weight:700;">千川 / 金牛投流保本 ROI 底线</div>
            <div style="font-size:28px; font-weight:900; color:#1D4ED8; margin:3px 0;">≥ ${Number(res.break_even_roi).toFixed(2)}</div>
            <div style="font-size:11.5px; color:#334155;">实际支付 ROI 低于该数值时预计亏损；高于该数值即为净赚利润区间</div>
          </div>
          <span class="card-tag tag-green" style="font-size:12px; padding:4px 10px;">可盈利空间充足</span>
        </div>
      ` : `
        <div style="padding:14px; border-radius:10px; background:#FEF2F2; border:1px solid #FECACA; color:#991B1B;">
          <strong style="font-size:14px;">当前商品没有可用推广空间（负毛利）</strong>
          <div style="font-size:12px; margin-top:4px;">预估有效成交收入不高于推广前总成本，即使 0 广告费也亏损。请提高商品售价，或降低拿货成本与退款率。</div>
        </div>
      `) : `<div style="padding:24px; text-align:center; color:#64748B;">输入商品售价与产品成本后实时自动计算</div>`}
      ${res ? `
        <div class="sj-roi-metrics">
          <div class="sj-roi-metric">
            <span>每单最高允许广告消耗</span>
            <strong style="color:${res.max_promotion_spend > 0 ? "#059669" : "#DC2626"};">¥${Number(res.max_promotion_spend).toFixed(2)}</strong>
          </div>
          <div class="sj-roi-metric">
            <span>推广前可用净毛利率</span>
            <strong>${Number(res.contribution_margin_rate).toFixed(2)}%</strong>
          </div>
          <div class="sj-roi-metric">
            <span>预估推广前单均总成本</span>
            <strong>¥${Number(res.total_cost_before_promotion).toFixed(2)}</strong>
          </div>
          <div class="sj-roi-metric">
            <span>预估有效成交净收入</span>
            <strong>¥${Number(res.expected_revenue).toFixed(2)}</strong>
          </div>
          <div class="sj-roi-metric">
            <span>预估平台技术服务扣点</span>
            <strong>¥${Number(res.platform_fee).toFixed(2)}</strong>
          </div>
          <div class="sj-roi-metric">
            <span>预估达人佣金 / 退货损耗</span>
            <strong>¥${Number(res.commission_fee).toFixed(2)} / ¥${Number(res.expected_return_loss).toFixed(2)}</strong>
          </div>
        </div>
        <div style="padding:10px 12px; border-radius:8px; background:#F8FAFC; border:1px solid #E2E8F0; font-size:11.5px; color:#475569; line-height:1.6;">
          <strong>当前计算公式：</strong>${esc(res.formula)}
        </div>
      ` : ""}
    `;
  }

  function renderRoiPanelHtml() {
    const r = sjState.roi;
    const res = r.result;
    const isCons = r.caliber === "conservative";
    const isReturned = r.refund_cost_mode === "returned";

    return `
      <div class="sj-grid-2" style="flex:1; min-height:0; overflow-y:auto;">
        <div class="sj-card">
          <div class="sj-card-hd">
            <span class="sj-card-title">商品成本与退货口径配置（千川/金牛投流保本精算）</span>
            <button type="button" class="btn btn-xs" id="sjRoiResetBtn">重置默认</button>
          </div>

          <div class="seg-group is-full" id="sjRoiCaliberSeg">
            <button type="button" class="seg-btn ${!isCons ? "is-active" : ""}" data-cal="normal">普通口径（可拦截发货 / 已发货退货）</button>
            <button type="button" class="seg-btn ${isCons ? "is-active" : ""}" data-cal="conservative">保守口径（支付即发货 · 全单计运费）</button>
          </div>

          ${!isCons ? `
            <div class="form-row">
              <span class="form-row-label">退款成本口径</span>
              <div class="form-row-right">
                <select class="ctrl-select" id="sjRoiRefundMode" style="width:100%;">
                  <option value="intercepted" ${r.refund_cost_mode === "intercepted" ? "selected" : ""}>可拦截发货：退款单不发货（运费只计未退款单）</option>
                  <option value="returned" ${r.refund_cost_mode === "returned" ? "selected" : ""}>已发货退货：退款单承担发货运费与商品折损</option>
                </select>
              </div>
            </div>
          ` : `
            <div class="form-row">
              <span class="form-row-label">退货商品口径</span>
              <div class="form-row-right">
                <select class="ctrl-select" id="sjRoiRetProdMode" style="width:100%;">
                  <option value="resellable" ${r.return_product_cost_mode === "resellable" ? "selected" : ""}>退货可再次销售（推荐 · 产品成本按成交率折算）</option>
                  <option value="full_loss" ${r.return_product_cost_mode === "full_loss" ? "selected" : ""}>退货成本全部损失（生鲜/定制/拆封即损品）</option>
                </select>
              </div>
            </div>
          `}

          <div class="sj-grid-2">
            <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
              <span>商品售价 (元) <b style="color:#EF4444;">*</b></span>
              <input type="number" step="0.01" min="0.01" class="ctrl-input sj-roi-inp" data-k="selling_price" value="${esc(r.selling_price)}" />
            </label>
            <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
              <span>产品拿货/生产成本 (元) <b style="color:#EF4444;">*</b></span>
              <input type="number" step="0.01" min="0" class="ctrl-input sj-roi-inp" data-k="product_cost" value="${esc(r.product_cost)}" />
            </label>
            <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
              <span>单件快递运费 (元)</span>
              <input type="number" step="0.1" min="0" class="ctrl-input sj-roi-inp" data-k="shipping_cost" value="${esc(r.shipping_cost)}" />
            </label>
            <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
              <span>每单运费险成本 (元)</span>
              <input type="number" step="0.1" min="0" class="ctrl-input sj-roi-inp" data-k="shipping_insurance" value="${esc(r.shipping_insurance)}" />
            </label>
            <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
              <span>平台技术扣点 (%)</span>
              <input type="number" step="0.5" min="0" max="100" class="ctrl-input sj-roi-inp" data-k="platform_rate" value="${esc(r.platform_rate)}" />
            </label>
            <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
              <span>预估${isCons ? "退货" : "退款"}率 (%)</span>
              <input type="number" step="1" min="0" max="99" class="ctrl-input sj-roi-inp" data-k="return_rate" value="${esc(r.return_rate)}" />
            </label>
            ${!isCons ? `
              <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
                <span>达人带货佣金率 (%)</span>
                <input type="number" step="1" min="0" max="100" class="ctrl-input sj-roi-inp" data-k="commission_rate" value="${esc(r.commission_rate)}" />
              </label>
              <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
                <span>其他固定成本/单 (元)</span>
                <input type="number" step="0.1" min="0" class="ctrl-input sj-roi-inp" data-k="other_cost" value="${esc(r.other_cost)}" />
              </label>
              ${isReturned ? `
                <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
                  <span>退货商品成本损失比例 (%)</span>
                  <input type="number" step="5" min="0" max="100" class="ctrl-input sj-roi-inp" data-k="return_product_loss_rate" value="${esc(r.return_product_loss_rate)}" />
                </label>
                <label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px;">
                  <span>退货单额外处理/退回运费 (元)</span>
                  <input type="number" step="0.5" min="0" class="ctrl-input sj-roi-inp" data-k="return_shipping_cost" value="${esc(r.return_shipping_cost)}" />
                </label>
              ` : ""}
            ` : ""}
          </div>
        </div>

        <div class="sj-card" id="sjRoiResultCard">
          ${renderRoiResultBodyHtml(res)}
        </div>
      </div>
    `;
  }

  function bindRadarSubPanelEvents(host, rerenderRadar) {
    if (sjState.radarSubTab === "self_picks") {
      const sSel = host.querySelector("#sjSpSourceSel");
      if (sSel) sSel.onchange = async () => { sjState.selfPickFilterSource = sSel.value; await refreshSelfPicks(); rerenderRadar(); };
      const gSel = host.querySelector("#sjSpGroupSel");
      if (gSel) gSel.onchange = async () => { sjState.selfPickFilterGroup = gSel.value; await refreshSelfPicks(); rerenderRadar(); };
      const stSel = host.querySelector("#sjSpStatusSel");
      if (stSel) stSel.onchange = async () => { sjState.selfPickFilterStatus = stSel.value; await refreshSelfPicks(); rerenderRadar(); };
      const kwInp = host.querySelector("#sjSpKwInp");
      if (kwInp) {
        kwInp.onchange = async () => { sjState.selfPickKeyword = kwInp.value; await refreshSelfPicks(); rerenderRadar(); };
      }
      const newGrpBtn = host.querySelector("#sjSpNewGroupBtn");
      if (newGrpBtn) {
        newGrpBtn.onclick = () => {
          const G = getG();
          if (!G) return;
          G.openModal({
            title: "新建商品自选分组",
            width: "380px",
            bodyHtml: `<input type="text" class="ctrl-input" id="sjNewGrpNameInp" placeholder="输入分组名称（如：冬季主推款 / 50%高佣池）" style="width:100%; height:34px;" />`,
            footerHtml: `<button type="button" class="btn" data-close-modal="1">取消</button><button type="button" class="btn btn-primary" id="sjNewGrpConfirm">创建分组</button>`,
            onMount(bEl, fEl) {
              fEl.querySelector("#sjNewGrpConfirm").onclick = async () => {
                const nm = (bEl.querySelector("#sjNewGrpNameInp").value || "").trim();
                if (!nm) return toast("请输入分组名称", true);
                await G.rpc("self_pick_manage_group", { action: "create", name: nm });
                G.closeModal();
                await refreshSelfPicks();
                rerenderRadar();
                toast(`已创建自选分组「${nm}」`);
              };
            },
          });
        };
      }
      const toggleAllSelfPicks = () => {
        const list = sjState.selfPicks;
        const allOn = list.length > 0 && list.every((x) => sjState.selfPickChecked.has(x.pick_id));
        list.forEach((x) => {
          if (allOn) sjState.selfPickChecked.delete(x.pick_id);
          else sjState.selfPickChecked.add(x.pick_id);
        });
        rerenderRadar();
      };
      const spAllChk = host.querySelector("#sjSpSelectAllChk");
      if (spAllChk) spAllChk.onchange = toggleAllSelfPicks;
      const spAllBtn = host.querySelector("#sjSpSelectAllBtn");
      if (spAllBtn) spAllBtn.onclick = toggleAllSelfPicks;

      host.querySelectorAll(".sj-sp-chk").forEach((c) => {
        c.onchange = () => {
          if (c.checked) sjState.selfPickChecked.add(c.dataset.id);
          else sjState.selfPickChecked.delete(c.dataset.id);
          rerenderRadar();
        };
      });
      host.querySelectorAll(".sj-sp-move-grp").forEach((sel) => {
        sel.onchange = async () => {
          const G = getG();
          await G.rpc("self_pick_update", { pick_ids: [sel.dataset.id], group: sel.value });
          await refreshSelfPicks();
          rerenderRadar();
          toast(`已移入分组「${sel.value}」`);
        };
      });
      host.querySelectorAll("[data-sp-toggle-pub]").forEach((btn) => {
        btn.onclick = async () => {
          const G = getG();
          const next = btn.dataset.cur === "published" ? "unpublished" : "published";
          await G.rpc("self_pick_update", { pick_ids: [btn.dataset.spTogglePub], listing_status: next });
          await refreshSelfPicks();
          rerenderRadar();
        };
      });
      const addLinkBtn = host.querySelector("#sjSpAddLinkBtn");
      if (addLinkBtn) addLinkBtn.onclick = () => openPasteProductLinkModal(rerenderRadar);
      const login1688Btn = host.querySelector("#sjSp1688LoginBtn");
      if (login1688Btn) login1688Btn.onclick = () => open1688LoginWindow();

      host.querySelectorAll("[data-sp-view-id]").forEach((btn) => {
        btn.onclick = () => {
          const rec = sjState.selfPicks.find((x) => x.pick_id === btn.getAttribute("data-sp-view-id"));
          if (rec) viewProductDetail(rec);
        };
      });
      host.querySelectorAll("[data-sp-copylink-id]").forEach((btn) => {
        btn.onclick = () => {
          const rec = sjState.selfPicks.find((x) => x.pick_id === btn.getAttribute("data-sp-copylink-id"));
          if (rec) copyProductLink(rec);
        };
      });
      host.querySelectorAll("[data-sp-rename-id]").forEach((btn) => {
        btn.onclick = () => {
          const G = getG();
          const rec = sjState.selfPicks.find((x) => x.pick_id === btn.getAttribute("data-sp-rename-id"));
          if (!G || !rec) return;
          const curNm = rec.display_product_name || rec.product_name || "";
          const curUrl = rec.product_url || "";
          G.openModal({
            title: "编辑商品名称与商品链接",
            width: "460px",
            bodyHtml: `
              <div style="display:flex; flex-direction:column; gap:10px; font-size:12.5px;">
                <label style="display:flex; flex-direction:column; gap:4px;">
                  <span>商品名称（用于 1688 精准找同款货源）：</span>
                  <input type="text" class="ctrl-input" id="sjEditSpNameInp" value="${esc(curNm)}" style="height:34px;" />
                </label>
                <label style="display:flex; flex-direction:column; gap:4px;">
                  <span>商品链接（选填 · 抖店好货 / 百应 / 1688 链接）：</span>
                  <input type="text" class="ctrl-input" id="sjEditSpUrlInp" value="${esc(curUrl)}" placeholder="https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=..." style="height:34px;" />
                </label>
              </div>
            `,
            footerHtml: `<button type="button" class="btn" data-close-modal="1">取消</button><button type="button" class="btn btn-primary" id="sjEditSpSave">保存</button>`,
            onMount(bEl, fEl) {
              fEl.querySelector("#sjEditSpSave").onclick = async () => {
                const nn = (bEl.querySelector("#sjEditSpNameInp").value || "").trim();
                const nu = (bEl.querySelector("#sjEditSpUrlInp").value || "").trim();
                if (!nn) return toast("商品名称不能为空", true);
                await G.rpc("self_pick_update", { pick_ids: [rec.pick_id], product_name: nn, product_url: nu });
                G.closeModal();
                await refreshSelfPicks();
                rerenderRadar();
                toast("已更新商品名称与链接");
              };
            },
          });
        };
      });
      host.querySelectorAll("[data-sp-insight]").forEach((btn) => {
        btn.onclick = () => {
          const rec = sjState.selfPicks.find((x) => x.pick_id === btn.getAttribute("data-sp-insight"));
          if (rec) openProductInsightModal(rec);
        };
      });
      host.querySelectorAll("[data-sp-imgsourcing-id]").forEach((btn) => {
        btn.onclick = () => {
          const rec = sjState.selfPicks.find((x) => x.pick_id === btn.getAttribute("data-sp-imgsourcing-id"));
          if (rec) search1688ByImage(rec);
        };
      });
      host.querySelectorAll("[data-sp-sourcing-id]").forEach((btn) => {
        btn.onclick = () => {
          const rec = sjState.selfPicks.find((x) => x.pick_id === btn.getAttribute("data-sp-sourcing-id"));
          if (rec) {
            search1688ForQueries([rec.display_product_name || rec.clean_keyword || rec.product_name]);
          }
        };
      });
      host.querySelectorAll("[data-sp-roi]").forEach((btn) => {
        btn.onclick = () => {
          const rec = sjState.selfPicks.find((x) => x.pick_id === btn.getAttribute("data-sp-roi"));
          if (rec) prefillAndSwitchToRoi(rec);
        };
      });
      const b1688 = host.querySelector("#sjSpBatch1688");
      if (b1688) {
        b1688.onclick = () => {
          const targets = sjState.selfPicks.filter((x) => sjState.selfPickChecked.has(x.pick_id));
          const arr = (targets.length ? targets : sjState.selfPicks).map(
            (x) => x.display_product_name || x.clean_keyword || x.product_name
          );
          search1688ForQueries(arr);
        };
      }
      const bCsv = host.querySelector("#sjSpExportCsv");
      if (bCsv) {
        bCsv.onclick = async () => {
          const G = getG();
          const pickedIds = sjState.selfPicks
            .filter((x) => sjState.selfPickChecked.has(x.pick_id))
            .map((x) => x.pick_id);
          const res = await G.rpc("self_pick_export_csv", {
            pick_ids: pickedIds.length ? pickedIds : null,
          });
          if (res && res.path) {
            G.rpc("reveal_file", { path: res.path }, { silent: true }).catch(() => {});
          }
          toast(`已导出 ${res.count} 款自选商品 CSV 表格并在资源管理器定位`);
        };
      }
      const bDel = host.querySelector("#sjSpDeleteSelected");
      if (bDel) {
        bDel.onclick = async () => {
          const G = getG();
          const ids = sjState.selfPicks
            .filter((x) => sjState.selfPickChecked.has(x.pick_id))
            .map((x) => x.pick_id);
          if (!ids.length) return;
          await G.rpc("self_pick_delete", { pick_ids: ids });
          ids.forEach((id) => sjState.selfPickChecked.delete(id));
          await refreshSelfPicks();
          rerenderRadar();
          toast(`已一键删除所选 ${ids.length} 款自选商品`);
        };
      }
    } else if (sjState.radarSubTab === "roi_calc") {
      host.querySelectorAll("#sjRoiCaliberSeg .seg-btn").forEach((b) => {
        b.onclick = async () => {
          sjState.roi.caliber = b.dataset.cal;
          await computeRoiLive();
          rerenderRadar();
        };
      });
      const refSel = host.querySelector("#sjRoiRefundMode");
      if (refSel) refSel.onchange = async () => { sjState.roi.refund_cost_mode = refSel.value; await computeRoiLive(); rerenderRadar(); };
      const rpSel = host.querySelector("#sjRoiRetProdMode");
      if (rpSel) rpSel.onchange = async () => { sjState.roi.return_product_cost_mode = rpSel.value; await computeRoiLive(); rerenderRadar(); };
      const rstBtn = host.querySelector("#sjRoiResetBtn");
      if (rstBtn) {
        rstBtn.onclick = async () => {
          Object.assign(sjState.roi, {
            caliber: "normal", refund_cost_mode: "intercepted", return_product_cost_mode: "resellable",
            selling_price: "59.9", product_cost: "18.0", shipping_cost: "3.2", shipping_insurance: "0.8",
            platform_rate: "5", return_rate: "15", commission_rate: "10", other_cost: "0",
            return_product_loss_rate: "100", return_shipping_cost: "0",
          });
          await computeRoiLive();
          rerenderRadar();
        };
      }
      let roiInputTimer = null;
      const updateRoiCardInPlace = async () => {
        await computeRoiLive();
        const cardEl = host.querySelector("#sjRoiResultCard");
        if (cardEl) {
          cardEl.innerHTML = renderRoiResultBodyHtml(sjState.roi.result);
        }
      };
      host.querySelectorAll(".sj-roi-inp").forEach((inp) => {
        inp.oninput = () => {
          sjState.roi[inp.dataset.k] = inp.value;
          if (roiInputTimer) clearTimeout(roiInputTimer);
          roiInputTimer = setTimeout(updateRoiCardInPlace, 90);
        };
        inp.onchange = () => {
          sjState.roi[inp.dataset.k] = inp.value;
          if (roiInputTimer) clearTimeout(roiInputTimer);
          updateRoiCardInPlace();
        };
      });
    }
  }

  /* ==================== 4. 多商品极速混剪工坊 (挂载于 #panel-remix 顶部切换) ==================== */
  function mountShenjiRemixWorkbench() {
    ensureShenjiStyles();
    const panel = document.getElementById("panel-remix");
    if (!panel || document.getElementById("sjRemixTopSwitcher")) return;

    // Wrap existing 3 columns inside a dedicated classic container so nothing in app.js breaks!
    const classicWrap = document.createElement("div");
    classicWrap.id = "sjClassicFormulaWrap";
    classicWrap.style.cssText = "display:grid; grid-template-columns:minmax(310px, 1.05fr) minmax(290px, 0.92fr) minmax(310px, 1.05fr); gap:10px; min-height:0; flex:1; height:100%;";
    while (panel.firstChild) {
      classicWrap.appendChild(panel.firstChild);
    }

    const switcher = document.createElement("div");
    switcher.id = "sjRemixTopSwitcher";
    switcher.className = "sj-subbar";
    switcher.style.marginBottom = "0";

    const multiHost = document.createElement("div");
    multiHost.id = "sjMultiProductMixHost";
    multiHost.style.cssText = "display:none; flex:1; min-height:0; overflow-y:auto;";

    panel.appendChild(switcher);
    panel.appendChild(classicWrap);
    panel.appendChild(multiHost);

    renderShenjiRemixView();
  }

  async function renderShenjiRemixView() {
    const switcher = document.getElementById("sjRemixTopSwitcher");
    const classicWrap = document.getElementById("sjClassicFormulaWrap");
    const multiHost = document.getElementById("sjMultiProductMixHost");
    if (!switcher || !classicWrap || !multiHost) return;

    const isMulti = sjState.remixTopTab === "shenji_multi";
    switcher.innerHTML = `
      <div class="sj-subtabs">
        <button type="button" class="sj-subtab ${!isMulti ? "is-active" : ""}" data-rmx-tab="classic_formula">
           6步带货公式口播混剪（拆镜库 · 克隆配音 · 花字字幕画布）
        </button>
        <button type="button" class="sj-subtab ${isMulti ? "is-active" : ""}" data-rmx-tab="shenji_multi">
           多商品极速混剪工坊（1-20品队列 · 黄金开头 · 实拍图片尾 · 贴纸避脸 · 卡通头像挡脸）
        </button>
      </div>
      <span class="bar-label">${isMulti ? "神机同款：无需写文案配音，直接拖入视频+商品实拍图极速批量合成过审成片" : "经典口播模式：AI配音对齐字级花字字幕与6大营销槽位"}</span>
    `;

    switcher.querySelectorAll("[data-rmx-tab]").forEach((btn) => {
      btn.onclick = async () => {
        sjState.remixTopTab = btn.dataset.rmxTab;
        if (sjState.remixTopTab === "shenji_multi") await ensureStickerCatalogLoaded(false);
        renderShenjiRemixView();
      };
    });

    classicWrap.style.display = isMulti ? "none" : "grid";
    multiHost.style.display = isMulti ? "block" : "none";
    const tlDock = document.getElementById("multiTrackDock");
    if (tlDock && isMulti) tlDock.hidden = true;
    if (!isMulti) return;

    await ensureStickerCatalogLoaded(false);
    const tk = sjState.mixTasks[sjState.activeMixTaskIdx] || sjState.mixTasks[0];
    const totalPlanned = sjState.mixTasks.reduce((acc, x) => acc + Number(x.count || 1), 0);

    multiHost.innerHTML = `
      <div style="display:flex; flex-direction:column; gap:10px; padding-bottom:10px;">
        <!-- 商品任务并行队列顶栏 -->
        <div class="sj-card" style="padding:10px 12px;">
          <div class="sj-card-hd">
            <div class="sj-task-pills">
              <span style="font-size:12px; font-weight:800; color:#0F172A;">商品任务 (${sjState.mixTasks.length}/20)：</span>
              ${sjState.mixTasks.map((t, idx) => `
                <button type="button" class="sj-task-pill ${idx === sjState.activeMixTaskIdx ? "is-active" : ""}" data-mix-tidx="${idx}">
                  <span>${esc(t.product_name)} (${t.video_paths.length}视/${t.product_images.length}图 / ${t.count}条)</span>
                </button>
              `).join("")}
              <button type="button" class="btn btn-xs btn-soft-blue" id="sjMixAddTaskBtn">+ 新增商品任务</button>
              ${sjState.mixTasks.length > 1 ? `<button type="button" class="btn btn-xs" id="sjMixDelTaskBtn">删除当前商品</button>` : ""}
            </div>
            <div style="display:flex; align-items:center; gap:6px;">
              <button type="button" class="btn btn-xs" id="sjMixLoadProjBtn">打开工程 (.json)</button>
              <button type="button" class="btn btn-xs" id="sjMixSaveProjBtn">保存工程</button>
              <button type="button" class="btn btn-primary" id="sjMixRunAllBtn" ${sjState.mixRunning ? "disabled" : ""}>
                ${sjState.mixRunning ? "正在极速渲染多商品混剪..." : `开始全部商品混剪 (共出 ${totalPlanned} 条)`}
              </button>
            </div>
          </div>
          <div style="display:flex; align-items:center; gap:8px; font-size:12px;">
            <span>当前商品任务名称：</span>
            <input type="text" class="ctrl-input" id="sjMixProdNameInp" value="${esc(tk.product_name)}" style="width:200px;" />
            <span class="bar-label">输出目录：</span>
            <input type="text" class="ctrl-input" id="sjMixOutDirInp" value="${esc(sjState.mixOutputDir)}" placeholder="默认 outputs\\多商品混剪成片" style="flex:1;" />
            <button type="button" class="btn btn-xs" id="sjMixPickOutDirBtn">选择目录</button>
          </div>
        </div>

        <div class="sj-grid-2">
          <!-- 01 添加视频与商品实拍图 -->
          <div class="sj-card">
            <div class="sj-card-hd">
              <div style="display:flex; align-items:center; gap:7px;">
                <span class="sj-step-badge">01</span>
                <span class="sj-card-title">添加视频素材与商品实拍图</span>
              </div>
              <span class="bar-label">2–20条视频（单视频配2–5张实拍图亦可成片）</span>
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" id="sjMixPickVideosBtn">+ 添加视频文件 (${tk.video_paths.length}/20)</button>
              <button type="button" class="btn btn-sm" id="sjMixPickFolderBtn">+ 选择视频文件夹</button>
              <button type="button" class="btn btn-sm" id="sjMixClearVideosBtn" ${!tk.video_paths.length ? "disabled" : ""}>清空视频</button>
            </div>
            <div style="max-height:115px; overflow-y:auto; padding:6px 8px; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:7px; font-size:11.5px; color:#334155;">
              ${!tk.video_paths.length ? `<div style="color:#94A3B8; text-align:center; padding:12px 0;">尚未添加视频，点击上方选择 2–20 个源视频或文件夹</div>`
                : tk.video_paths.map((vp, vi) => `<div style="display:flex; justify-content:space-between; padding:2px 0;"><span>${vi + 1}. ${esc(baseName(vp))}</span><span style="cursor:pointer; color:#EF4444;" data-rm-mix-vid="${vi}">移除</span></div>`).join("")}
            </div>

            <div style="border-top:1px dashed #E2E8F0; padding-top:8px; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
              <div>
                <strong style="font-size:12px; color:#0F172A;">商品实拍图片（可选 1–5 张 · 已选 ${tk.product_images.length} 张）</strong>
                <div class="bar-label">自动施加平滑 Ken Burns 慢推运镜展示在片尾或角落卡片</div>
              </div>
              <div style="display:flex; gap:5px; align-items:center;">
                <select class="ctrl-select" id="sjMixImgModeSel" style="height:26px;">
                  <option value="tail" ${tk.product_image_mode === "tail" ? "selected" : ""}>全屏片尾慢推拼接</option>
                  <option value="overlay" ${tk.product_image_mode === "overlay" ? "selected" : ""}>画面角落卡片穿插</option>
                  <option value="mixed" ${tk.product_image_mode === "mixed" ? "selected" : ""}>智能混合（穿插+片尾）</option>
                </select>
                <button type="button" class="btn btn-xs btn-soft-blue" id="sjMixPickImgsBtn">选择商品图</button>
                ${tk.product_images.length ? `<button type="button" class="btn btn-xs" id="sjMixClearImgsBtn">清空</button>` : ""}
              </div>
            </div>
          </div>

          <!-- 02 成片设置 & 03 开头与音乐 -->
          <div class="sj-card">
            <div class="sj-card-hd">
              <div style="display:flex; align-items:center; gap:7px;">
                <span class="sj-step-badge">02</span>
                <span class="sj-card-title">成片数量、比例模糊背景、转场强度与开头配乐</span>
              </div>
            </div>

            <div class="sj-grid-2">
              <label style="font-size:11.5px; display:flex; flex-direction:column; gap:3px;">
                <span>本品生成成片数量 (条)</span>
                <input type="number" min="1" max="50" class="ctrl-input" id="sjMixCountInp" value="${esc(tk.count)}" />
              </label>
              <label style="font-size:11.5px; display:flex; flex-direction:column; gap:3px;">
                <span>画幅比例与比例适配方式</span>
                <div style="display:flex; gap:4px;">
                  <select class="ctrl-select" id="sjMixAspectSel" style="flex:1;">
                    <option value="9:16" ${tk.aspect === "9:16" ? "selected" : ""}>9:16 竖屏</option>
                    <option value="auto" ${tk.aspect === "auto" ? "selected" : ""}>自动跟随素材</option>
                    <option value="3:4" ${tk.aspect === "3:4" ? "selected" : ""}>3:4 主图</option>
                    <option value="1:1" ${tk.aspect === "1:1" ? "selected" : ""}>1:1 方形</option>
                    <option value="16:9" ${tk.aspect === "16:9" ? "selected" : ""}>16:9 横屏</option>
                  </select>
                  <select class="ctrl-select" id="sjMixFitSel" style="flex:1.2;">
                    <option value="blur" ${tk.fit_mode === "blur" ? "selected" : ""}>完整画面+模糊背景</option>
                    <option value="cover" ${tk.fit_mode === "cover" ? "selected" : ""}>居中铺满裁切</option>
                  </select>
                </div>
              </label>
              <label style="font-size:11.5px; display:flex; flex-direction:column; gap:3px;">
                <span>时长模式与目标秒数</span>
                <div style="display:flex; gap:4px;">
                  <select class="ctrl-select" id="sjMixDurModeSel" style="flex:1.2;">
                    <option value="custom" ${tk.duration_mode === "custom" ? "selected" : ""}>自定义总时长</option>
                    <option value="fixed_clip" ${tk.duration_mode === "fixed_clip" ? "selected" : ""}>每段固定截取</option>
                    <option value="full" ${tk.duration_mode === "full" ? "selected" : ""}>整段保留全长</option>
                  </select>
                  <input type="number" min="2" max="300" step="0.5" class="ctrl-input" id="sjMixDurValInp" style="width:70px;" value="${esc(tk.duration_mode === "fixed_clip" ? tk.fixed_clip_sec : tk.target_duration_sec)}" />
                </div>
              </label>
              <label style="font-size:11.5px; display:flex; flex-direction:column; gap:3px;">
                <span>素材排序与混剪转场强度</span>
                <div style="display:flex; gap:4px;">
                  <select class="ctrl-select" id="sjMixOrderSel" style="flex:1;">
                    <option value="shuffle" ${tk.order === "shuffle" ? "selected" : ""}>每片随机洗牌</option>
                    <option value="sequential" ${tk.order === "sequential" ? "selected" : ""}>按列表顺序</option>
                  </select>
                  <select class="ctrl-select" id="sjMixIntensitySel" style="flex:1;">
                    <option value="stable" ${tk.intensity === "stable" ? "selected" : ""}>稳定 (3种转场)</option>
                    <option value="balanced" ${tk.intensity === "balanced" ? "selected" : ""}>均衡 (13种转场)</option>
                    <option value="enhanced" ${tk.intensity === "enhanced" ? "selected" : ""}>增强 (19种+调色)</option>
                  </select>
                </div>
              </label>
            </div>

            <label class="chk-label" style="padding:4px 8px; background:#EFF6FF; border-radius:6px;">
              <input type="checkbox" id="sjMixSmartTrimChk" ${tk.local_smart_selection ? "checked" : ""} />
              <span><strong>本地镜头智能选材：</strong>自动检测并跳过片头片尾黑屏、转场与模糊帧（SHA256 缓存复用不重复耗时）</span>
            </label>

            <div style="border-top:1px dashed #E2E8F0; padding-top:7px; display:flex; gap:8px; flex-wrap:wrap; align-items:center; font-size:11.5px;">
              <span><strong>黄金开头置顶：</strong>${tk.golden_intro_path ? esc(baseName(tk.golden_intro_path)) : "未选(可选)"}</span>
              <button type="button" class="btn btn-xs" id="sjMixPickIntroBtn">选开头视频</button>
              ${tk.golden_intro_path ? `<input type="number" min="0.5" max="30" step="0.5" class="ctrl-input num-xs" id="sjMixIntroSecInp" value="${esc(tk.golden_intro_sec)}" /><span>秒</span><button type="button" class="link-btn" id="sjMixClearIntroBtn">清除</button>` : ""}
              <span style="margin-left:auto;"><strong>BGM：</strong>${tk.bgm_path ? esc(baseName(tk.bgm_path)) : "保持素材原声"}</span>
              <button type="button" class="btn btn-xs" id="sjMixPickBgmBtn">选配乐</button>
              <label class="chk-label"><input type="checkbox" id="sjMixDuckChk" ${tk.bgm_ducking ? "checked" : ""} /><span>原声自动闪避</span></label>
            </div>
          </div>
        </div>

        <!-- 04 画面效果：氛围贴纸智能避脸避字 + 人脸自动检测卡通头像贴纸挡脸 -->
        <div class="sj-grid-2">
          <div class="sj-card">
            <div class="sj-card-hd">
              <label class="chk-label" style="font-size:13px; font-weight:800; color:#0F172A;">
                <input type="checkbox" id="sjMixAmbientOnChk" ${tk.ambient_sticker_enabled ? "checked" : ""} />
                <span>氛围促单贴纸（智能避开人脸、字幕与动作，放最空角落）</span>
              </label>
              <button type="button" class="btn btn-xs btn-soft-blue" id="sjMixUploadAmbientBtn">+ 上传透明 PNG/WebP</button>
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap; font-size:11.5px; align-items:center;">
              <span>频率：</span>
              <select class="ctrl-select" id="sjMixAmbFreqSel" style="height:25px;">
                <option value="basic" ${tk.ambient_frequency === "basic" ? "selected" : ""}>基础 (每5秒闪现)</option>
                <option value="advanced" ${tk.ambient_frequency === "advanced" ? "selected" : ""}>高级 (每3秒展示)</option>
                <option value="super" ${tk.ambient_frequency === "super" ? "selected" : ""}>超级 (每2.5秒交替)</option>
              </select>
              <span>每片张数：</span>
              <input type="number" min="1" max="8" class="ctrl-input num-xs" id="sjMixAmbCntInp" value="${esc(tk.ambient_count)}" />
              <span>位置：</span>
              <select class="ctrl-select" id="sjMixAmbPlaceSel" style="height:25px;">
                <option value="smart" ${tk.ambient_place_mode === "smart" ? "selected" : ""}>智能避脸避字空角</option>
                <option value="corners" ${tk.ambient_place_mode === "corners" ? "selected" : ""}>四角均匀轮换</option>
              </select>
              <span class="bar-label">（不单独勾选则从全部 ${sjState.ambientStickers.length} 张高对比贴纸自动挑选）</span>
            </div>
            <div class="sj-sticker-grid">
              ${sjState.ambientStickers.map((st) => {
                const sel = tk.ambient_selected_ids.includes(st.id);
                return `
                  <div class="sj-sticker-item ${sel ? "is-selected" : ""}" data-amb-id="${esc(st.id)}" title="点击勾选/取消「${esc(st.name)}」">
                    ${st.thumb ? `<img src="${esc(st.thumb)}" alt="" />` : ""}
                    <span>${esc(st.name)}</span>
                  </div>
                `;
              }).join("")}
            </div>
          </div>

          <div class="sj-card">
            <div class="sj-card-hd">
              <label class="chk-label" style="font-size:13px; font-weight:800; color:#0F172A;">
                <input type="checkbox" id="sjMixFaceOnChk" ${tk.face_shield_enabled ? "checked" : ""} />
                <span>人脸自动检测遮挡（卡通头像贴纸追踪挡脸 · 防肖像侵权）</span>
              </label>
              <button type="button" class="btn btn-xs btn-soft-blue" id="sjMixUploadAvatarBtn">+ 上传透明头像</button>
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; font-size:11.5px; align-items:center;">
              <span>特效/遮挡样式：</span>
              <select class="ctrl-select" id="sjMixFaceStyleSel" style="height:26px; flex:1;">
                <option value="anime" ${tk.face_shield_style === "anime" ? "selected" : ""}>【全挡脸】二次元动漫人物脸（动态眨眼+说话对口型）</option>
                <option value="avatar" ${tk.face_shield_style === "avatar" ? "selected" : ""}>【全挡脸】卡通萌宠/二次元头套（歪头自动跟随）</option>
                <option value="soft" ${tk.face_shield_style === "soft" ? "selected" : ""}>【全挡脸】强效柔焦磨砂挡脸（彻底防识脸）</option>
                <option value="pixel" ${tk.face_shield_style === "pixel" ? "selected" : ""}>【全挡脸】重度像素马赛克挡脸（粗格打码）</option>
                <option value="big_head" ${tk.face_shield_style === "big_head" ? "selected" : ""}>【趣味变形·露脸】剪映夸张2倍大头哈哈镜</option>
                <option value="crying" ${tk.face_shield_style === "crying" ? "selected" : ""}>【趣味变形·露脸】剪映委屈哭脸动态流泪</option>
              </select>
              <span>生效时段：</span>
              <select class="ctrl-select" id="sjMixFaceCovSel" style="height:26px; width:132px;">
                <option value="full" ${(!tk.face_shield_coverage || tk.face_shield_coverage === "full") ? "selected" : ""}>全程 (100%)</option>
                <option value="first_3s" ${tk.face_shield_coverage === "first_3s" ? "selected" : ""}>仅前 3 秒</option>
                <option value="first_quarter" ${tk.face_shield_coverage === "first_quarter" ? "selected" : ""}>仅前 1/4</option>
                <option value="first_third" ${tk.face_shield_coverage === "first_third" ? "selected" : ""}>仅前 1/3</option>
                <option value="first_half" ${tk.face_shield_coverage === "first_half" ? "selected" : ""}>仅前半程 1/2</option>
              </select>
              <span>移动水印：</span>
              <input type="text" class="ctrl-input" id="sjMixWmTxtInp" value="${esc(tk.watermark_text)}" placeholder="选填防盗水印(≤16字)" style="width:128px; height:26px;" />
            </div>
            <div class="sj-sticker-grid">
              ${sjState.avatarStickers.map((av) => {
                const sel = tk.face_avatar_id === av.id;
                return `
                  <div class="sj-sticker-item ${sel ? "is-selected" : ""}" data-av-id="${esc(av.id)}" title="选择「${esc(av.name)}」作为自动挡脸头套">
                    ${av.thumb ? `<img src="${esc(av.thumb)}" alt="" />` : ""}
                    <span>${esc(av.name)}</span>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </div>

        <!-- 05 成片输出与自动质检报告 -->
        ${sjState.mixResults.length ? `
          <div class="sj-card" style="border:2px solid #10B981; background:linear-gradient(180deg, #ECFDF5 0%, #FFFFFF 100%); box-shadow:0 0 0 3px rgba(16,185,129,0.15), 0 12px 26px rgba(5,150,105,0.18);">
            <div class="sj-card-hd" style="flex-wrap:wrap; gap:8px;">
              <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
                <span style="height:22px; padding:0 8px; border-radius:999px; background:#059669; color:#FFFFFF; font-size:11px; font-weight:800; display:inline-flex; align-items:center;">混剪完成</span>
                <span class="sj-card-title" style="color:#064E3B;">已导出 ${sjState.mixResults.length} 条混剪成片（响度精修与封面写入通过）</span>
              </div>
              <button type="button" class="btn btn-sm" id="sjMixOpenDoneDirBtn" style="background:#059669; border-color:#047857; color:#FFFFFF; font-weight:800;">打开文件夹</button>
            </div>
            <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(265px, 1fr)); gap:8px;">
              ${sjState.mixResults.map((r, rIdx) => `
                <div style="padding:9px 11px; border:1px solid #A7F3D0; border-radius:8px; background:#FFFFFF; font-size:11.5px; display:flex; flex-direction:column; gap:6px;">
                  <strong style="color:#0F172A; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(r.output_path || r.name)}">${esc(r.name)}</strong>
                  <div style="color:#475569; display:flex; gap:8px; flex-wrap:wrap;">
                    <span>${r.width}×${r.height} · ${r.duration}s</span>
                    <span>贴纸 ${r.stickers_applied} 张</span>
                    ${r.face_frames_shielded ? `<span>挡脸 ${r.face_frames_shielded} 帧</span>` : ""}
                    <span class="card-tag ${r.qc_passed ? "tag-green" : "tag-amber"}">${r.qc_passed ? "千川质检通过" : "建议复核"}</span>
                  </div>
                  ${r.output_path ? `
                    <div style="display:flex; gap:6px; padding-top:2px;">
                      <button type="button" class="btn btn-xs" style="border-color:#6EE7B7; background:#ECFDF5; color:#047857; font-weight:700;" data-mix-out-prev="${rIdx}">查看</button>
                      <button type="button" class="btn btn-xs" style="font-weight:700;" data-mix-out-rev="${rIdx}">文件夹</button>
                    </div>
                  ` : ""}
                </div>
              `).join("")}
            </div>
          </div>
        ` : ""}
      </div>
    `;

    bindShenjiMixEvents(multiHost, tk);
  }

  function bindShenjiMixEvents(host, tk) {
    const G = getG();
    if (!G) return;

    host.querySelectorAll("[data-mix-tidx]").forEach((b) => {
      b.onclick = () => {
        sjState.activeMixTaskIdx = Number(b.dataset.mixTidx) || 0;
        renderShenjiRemixView();
      };
    });

    const addTaskBtn = host.querySelector("#sjMixAddTaskBtn");
    if (addTaskBtn) {
      addTaskBtn.onclick = () => {
        if (sjState.mixTasks.length >= 20) return toast("单工程最多支持 20 个并行商品任务", true);
        sjState.mixTasks.push(createDefaultMixTask(sjState.mixTasks.length + 1));
        sjState.activeMixTaskIdx = sjState.mixTasks.length - 1;
        renderShenjiRemixView();
      };
    }

    const delTaskBtn = host.querySelector("#sjMixDelTaskBtn");
    if (delTaskBtn) {
      delTaskBtn.onclick = () => {
        if (sjState.mixTasks.length <= 1) return;
        sjState.mixTasks.splice(sjState.activeMixTaskIdx, 1);
        sjState.activeMixTaskIdx = Math.max(0, sjState.activeMixTaskIdx - 1);
        renderShenjiRemixView();
      };
    }

    const pNameInp = host.querySelector("#sjMixProdNameInp");
    if (pNameInp) pNameInp.onchange = () => { tk.product_name = pNameInp.value.trim() || "商品任务"; renderShenjiRemixView(); };

    const outInp = host.querySelector("#sjMixOutDirInp");
    if (outInp) outInp.onchange = () => { sjState.mixOutputDir = outInp.value.trim(); };

    const pickOutBtn = host.querySelector("#sjMixPickOutDirBtn");
    if (pickOutBtn) {
      pickOutBtn.onclick = async () => {
        const dir = await G.pickDirectory({ title: "选择多商品混剪成片保存目录" });
        if (dir) { sjState.mixOutputDir = dir; renderShenjiRemixView(); }
      };
    }

    host.querySelector("#sjMixPickVideosBtn").onclick = async () => {
      const files = await G.pickFiles({ title: "选择 2–20 个混剪视频素材", kind: "video", multiple: true });
      if (files && files.length) {
        const merged = [...new Set([...tk.video_paths, ...files])].slice(0, 20);
        tk.video_paths = merged;
        renderShenjiRemixView();
      }
    };

    host.querySelector("#sjMixPickFolderBtn").onclick = async () => {
      const dir = await G.pickDirectory({ title: "选择包含视频素材的文件夹" });
      if (dir) {
        tk.video_paths = [...new Set([...tk.video_paths, dir])].slice(0, 20);
        renderShenjiRemixView();
      }
    };

    const clrVidBtn = host.querySelector("#sjMixClearVideosBtn");
    if (clrVidBtn) clrVidBtn.onclick = () => { tk.video_paths = []; renderShenjiRemixView(); };

    host.querySelectorAll("[data-rm-mix-vid]").forEach((el) => {
      el.onclick = () => {
        tk.video_paths.splice(Number(el.dataset.rmMixVid), 1);
        renderShenjiRemixView();
      };
    });

    host.querySelector("#sjMixImgModeSel").onchange = (e) => { tk.product_image_mode = e.target.value; };
    host.querySelector("#sjMixPickImgsBtn").onclick = async () => {
      const imgs = await G.pickFiles({ title: "选择 1–5 张商品实拍图 (PNG/JPG/WebP)", kind: "image", multiple: true });
      if (imgs && imgs.length) {
        tk.product_images = [...new Set([...tk.product_images, ...imgs])].slice(0, 5);
        renderShenjiRemixView();
      }
    };
    const clrImgBtn = host.querySelector("#sjMixClearImgsBtn");
    if (clrImgBtn) clrImgBtn.onclick = () => { tk.product_images = []; renderShenjiRemixView(); };

    host.querySelector("#sjMixCountInp").onchange = (e) => { tk.count = Math.max(1, Math.min(50, Number(e.target.value) || 3)); renderShenjiRemixView(); };
    host.querySelector("#sjMixAspectSel").onchange = (e) => { tk.aspect = e.target.value; };
    host.querySelector("#sjMixFitSel").onchange = (e) => { tk.fit_mode = e.target.value; };
    host.querySelector("#sjMixDurModeSel").onchange = (e) => { tk.duration_mode = e.target.value; renderShenjiRemixView(); };
    host.querySelector("#sjMixDurValInp").onchange = (e) => {
      const v = Math.max(1.5, Number(e.target.value) || 20);
      if (tk.duration_mode === "fixed_clip") tk.fixed_clip_sec = v;
      else tk.target_duration_sec = v;
    };
    host.querySelector("#sjMixOrderSel").onchange = (e) => { tk.order = e.target.value; };
    host.querySelector("#sjMixIntensitySel").onchange = (e) => { tk.intensity = e.target.value; };
    host.querySelector("#sjMixSmartTrimChk").onchange = (e) => { tk.local_smart_selection = e.target.checked; };

    host.querySelector("#sjMixPickIntroBtn").onclick = async () => {
      const f = await G.pickFiles({ title: "选择黄金开头置顶视频", kind: "video" });
      if (f && f[0]) { tk.golden_intro_path = f[0]; renderShenjiRemixView(); }
    };
    const introSecInp = host.querySelector("#sjMixIntroSecInp");
    if (introSecInp) introSecInp.onchange = () => { tk.golden_intro_sec = Math.max(0.5, Number(introSecInp.value) || 4); };
    const clrIntroBtn = host.querySelector("#sjMixClearIntroBtn");
    if (clrIntroBtn) clrIntroBtn.onclick = () => { tk.golden_intro_path = ""; renderShenjiRemixView(); };

    host.querySelector("#sjMixPickBgmBtn").onclick = async () => {
      const f = await G.pickFiles({ title: "选择背景音乐 (MP3/WAV/M4A)", kind: "audio" });
      if (f && f[0]) { tk.bgm_path = f[0]; renderShenjiRemixView(); }
    };
    host.querySelector("#sjMixDuckChk").onchange = (e) => { tk.bgm_ducking = e.target.checked; };

    host.querySelector("#sjMixAmbientOnChk").onchange = (e) => { tk.ambient_sticker_enabled = e.target.checked; };
    host.querySelector("#sjMixAmbFreqSel").onchange = (e) => { tk.ambient_frequency = e.target.value; };
    host.querySelector("#sjMixAmbCntInp").onchange = (e) => { tk.ambient_count = Math.max(1, Math.min(8, Number(e.target.value) || 3)); };
    host.querySelector("#sjMixAmbPlaceSel").onchange = (e) => { tk.ambient_place_mode = e.target.value; };

    host.querySelectorAll("[data-amb-id]").forEach((card) => {
      card.onclick = () => {
        const id = card.dataset.ambId;
        const pos = tk.ambient_selected_ids.indexOf(id);
        if (pos >= 0) tk.ambient_selected_ids.splice(pos, 1);
        else tk.ambient_selected_ids.push(id);
        renderShenjiRemixView();
      };
    });

    host.querySelector("#sjMixUploadAmbientBtn").onclick = async () => {
      const files = await G.pickFiles({ title: "上传本地透明背景贴纸 (PNG/WebP/GIF)", kind: "image", multiple: true });
      if (!files || !files.length) return;
      const res = await G.rpc("sticker_import", { paths: files, category: "ambient" });
      await ensureStickerCatalogLoaded(true);
      renderShenjiRemixView();
      if (res.rejected_count > 0 && res.rejected && res.rejected[0]) {
        toast(`导入 ${res.imported_count} 张，拒绝 ${res.rejected_count} 张：${res.rejected[0].reason}`, res.imported_count === 0);
      } else {
        toast(`成功导入 ${res.imported_count} 张透明氛围贴纸`);
      }
    };

    host.querySelector("#sjMixFaceOnChk").onchange = (e) => { tk.face_shield_enabled = e.target.checked; };
    host.querySelector("#sjMixFaceStyleSel").onchange = (e) => { tk.face_shield_style = e.target.value; };
    const mixCovSel = host.querySelector("#sjMixFaceCovSel");
    if (mixCovSel) mixCovSel.onchange = (e) => { tk.face_shield_coverage = e.target.value || "full"; };
    host.querySelector("#sjMixWmTxtInp").onchange = (e) => { tk.watermark_text = e.target.value.trim(); };

    host.querySelectorAll("[data-av-id]").forEach((card) => {
      card.onclick = () => {
        const pickedId = card.dataset.avId;
        tk.face_avatar_id = pickedId;
        tk.face_shield_enabled = true;
        if (pickedId === "av_anime_girl" || pickedId === "av_anime_boy") {
          tk.face_shield_style = "anime";
        } else if (tk.face_shield_style !== "avatar") {
          tk.face_shield_style = "avatar";
        }
        renderShenjiRemixView();
      };
    });

    host.querySelector("#sjMixUploadAvatarBtn").onclick = async () => {
      const files = await G.pickFiles({ title: "上传本地透明背景卡通头像贴纸 (PNG/WebP)", kind: "image", multiple: true });
      if (!files || !files.length) return;
      const res = await G.rpc("sticker_import", { paths: files, category: "avatar" });
      await ensureStickerCatalogLoaded(true);
      renderShenjiRemixView();
      toast(`成功导入 ${res.imported_count} 张透明挡脸头像贴纸`);
    };

    host.querySelector("#sjMixSaveProjBtn").onclick = async () => {
      const res = await G.rpc("shenji_mix_save_project", {
        project_name: tk.product_name || "多商品混剪工程",
        tasks: sjState.mixTasks,
        global_options: { output_dir: sjState.mixOutputDir },
      });
      toast(`工程已保存至：${res.path}`);
    };

    host.querySelector("#sjMixLoadProjBtn").onclick = async () => {
      const f = await G.pickFiles({ title: "打开神机多商品混剪工程 (.json)", filters: "JSON (*.json)" });
      if (!f || !f[0]) return;
      try {
        const res = await G.rpc("shenji_mix_load_project", { path: f[0] });
        if (res && res.project && Array.isArray(res.project.tasks) && res.project.tasks.length) {
          sjState.mixTasks = res.project.tasks;
          sjState.activeMixTaskIdx = 0;
          sjState.mixOutputDir = (res.project.global_options && res.project.global_options.output_dir) || sjState.mixOutputDir;
          renderShenjiRemixView();
          if (res.missing_files && res.missing_files.length) {
            toast(`工程已载入，但有 ${res.missing_files.length} 个素材文件缺失，请重新添加`, true);
          } else {
            toast(`已载入多商品混剪工程（共 ${sjState.mixTasks.length} 个商品任务）`);
          }
        }
      } catch (err) {
        toast(`载入工程失败：${err.message || err}`, true);
      }
    };

    host.querySelector("#sjMixRunAllBtn").onclick = async () => {
      sjState.mixRunning = true;
      renderShenjiRemixView();
      if (typeof G.updateJobFooter === "function") {
        G.updateJobFooter({ status: "running", percent: 8, title: "多商品极速混剪", phase: "正在启动智能去黑帧、贴纸避脸与人脸遮挡渲染..." });
      }
      try {
        const jobRes = await G.rpc("shenji_mix_run", {
          tasks: sjState.mixTasks,
          output_dir: sjState.mixOutputDir,
          async_job: true,
        });
        const jid = jobRes && jobRes.job_id;
        if (jid) {
          const poll = async () => {
            try {
              const st = await G.rpc("job_status", { job_id: jid }, { silent: true });
              if (st && st.status === "running") {
                if (typeof G.updateJobFooter === "function") {
                  G.updateJobFooter({ status: "running", percent: st.progress || 20, title: "多商品极速混剪", phase: st.phase || "正在渲染..." });
                }
                setTimeout(poll, 900);
                return;
              }
              sjState.mixRunning = false;
              if (st && st.status === "completed" && st.result) {
                sjState.mixResults = st.result.outputs || [];
                toast(`多商品混剪完成！共生成 ${st.result.count} 条成片`);
                if (typeof G.updateJobFooter === "function") {
                  G.updateJobFooter({ status: "completed", percent: 100, title: "多商品极速混剪", phase: `已完成 ${st.result.count} 条成片导出` });
                }
              } else {
                toast(`混剪失败：${(st && st.error) || "未知错误"}`, true);
                if (typeof G.updateJobFooter === "function") {
                  G.updateJobFooter({ status: "failed", percent: 0, title: "多商品极速混剪", phase: (st && st.error) || "失败" });
                }
              }
              renderShenjiRemixView();
            } catch (_) {
              sjState.mixRunning = false;
              renderShenjiRemixView();
            }
          };
          setTimeout(poll, 800);
        }
      } catch (err) {
        sjState.mixRunning = false;
        renderShenjiRemixView();
        toast(`启动混剪失败：${err.message || err}`, true);
      }
    };

    const mixOpenDoneDirBtn = host.querySelector("#sjMixOpenDoneDirBtn");
    if (mixOpenDoneDirBtn) {
      mixOpenDoneDirBtn.onclick = () => {
        let dir = String(sjState.mixOutputDir || "").trim();
        if (!dir && sjState.mixResults[0] && sjState.mixResults[0].output_path) {
          const fp = String(sjState.mixResults[0].output_path).replace(/\//g, "\\");
          const idx = fp.lastIndexOf("\\");
          if (idx > 0) dir = fp.slice(0, idx);
        }
        if (!dir) dir = "outputs\\成片导出";
        G.rpc("open_folder", { path: dir }, { silent: true }).catch(() => {});
      };
    }
    host.querySelectorAll("[data-mix-out-prev]").forEach((btn) => {
      btn.onclick = () => {
        const item = sjState.mixResults[Number(btn.dataset.mixOutPrev)];
        if (item && item.output_path) previewLocalVideoNative(item.output_path, item.name || "混剪成片");
      };
    });
    host.querySelectorAll("[data-mix-out-rev]").forEach((btn) => {
      btn.onclick = () => {
        const item = sjState.mixResults[Number(btn.dataset.mixOutRev)];
        if (item && item.output_path) G.rpc("reveal_file", { path: item.output_path }, { silent: true }).catch(() => {});
      };
    });
  }

  /* ==================== 5. 一刀不剪子工具：框选去水印 & 千川素材体检 & 贴纸挡脸配置弹窗 ==================== */
  async function openUncutStickerShieldConfigModal(onSaved) {
    const G = getG();
    if (!G) return;
    await ensureStickerCatalogLoaded(false);
    const p = sjState.uncutStickerPrefs;

    G.openModal({
      title: "一刀不剪 · 氛围贴纸角落避脸 & 剪映级人脸自动追踪特效配置",
      width: "760px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; gap:12px; font-size:12px;">
          <div class="sj-card">
            <label class="chk-label" style="font-size:13px; font-weight:800; color:#0F172A;">
              <input type="checkbox" id="sjUfAmbChk" ${p.ambient_sticker_enabled ? "checked" : ""} />
              <span>启用「氛围促单贴纸」（自动采样画面亮度与肤色，避开人脸与字幕放入最空角落）</span>
            </label>
            <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
              <span>展示频率：</span>
              <select class="ctrl-select" id="sjUfAmbFreq">
                <option value="basic" ${p.ambient_frequency === "basic" ? "selected" : ""}>基础 (每5秒)</option>
                <option value="advanced" ${p.ambient_frequency === "advanced" ? "selected" : ""}>高级 (每3秒)</option>
                <option value="super" ${p.ambient_frequency === "super" ? "selected" : ""}>超级 (每2.5秒)</option>
              </select>
              <span>每条成片贴纸数：</span>
              <input type="number" min="1" max="8" class="ctrl-input num-xs" id="sjUfAmbCnt" value="${esc(p.ambient_count)}" />
            </div>
          </div>

          <div class="sj-card">
            <label class="chk-label" style="font-size:13px; font-weight:800; color:#0F172A;">
              <input type="checkbox" id="sjUfFaceChk" ${p.face_shield_enabled ? "checked" : ""} />
              <span>启用「YuNet 五官关键点自动追踪人脸特效 / 挡脸」（大头 / 哭脸 / 动漫脸 / 歪头跟随萌宠头套）</span>
            </label>
            <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
              <span>人脸特效：</span>
              <select class="ctrl-select" id="sjUfFaceStyle" style="width:280px;">
                <option value="anime" ${p.face_shield_style === "anime" ? "selected" : ""}>【全挡脸】二次元动漫人物脸 (眨眼+说话对口型)</option>
                <option value="avatar" ${p.face_shield_style === "avatar" ? "selected" : ""}>【全挡脸】卡通萌宠/二次元头套 (歪头自动跟随)</option>
                <option value="soft" ${p.face_shield_style === "soft" ? "selected" : ""}>【全挡脸】强效柔焦磨砂挡脸 (彻底防识脸)</option>
                <option value="pixel" ${p.face_shield_style === "pixel" ? "selected" : ""}>【全挡脸】重度像素马赛克挡脸 (粗格打码)</option>
                <option value="big_head" ${p.face_shield_style === "big_head" ? "selected" : ""}>【趣味变形·露脸】剪映夸张2倍大头哈哈镜</option>
                <option value="crying" ${p.face_shield_style === "crying" ? "selected" : ""}>【趣味变形·露脸】剪映委屈哭脸动态流泪</option>
              </select>
              <span>生效时段：</span>
              <select class="ctrl-select" id="sjUfFaceCoverage" style="width:196px;">
                <option value="full" ${(p.face_shield_coverage || "full") === "full" ? "selected" : ""}>全程生效 (100%)</option>
                <option value="first_3s" ${p.face_shield_coverage === "first_3s" ? "selected" : ""}>仅前 3 秒 (黄金机审期)</option>
                <option value="first_quarter" ${p.face_shield_coverage === "first_quarter" ? "selected" : ""}>仅前 1/4 时段 (后段露真脸)</option>
                <option value="first_third" ${p.face_shield_coverage === "first_third" ? "selected" : ""}>仅前 1/3 时段 (后段露真脸)</option>
                <option value="first_half" ${p.face_shield_coverage === "first_half" ? "selected" : ""}>仅前半程 1/2 时段</option>
              </select>
            </div>
            <div id="sjUfAvatarHint" style="font-size:11px; color:#64748B;">
              ${
                p.face_shield_style === "avatar"
                  ? "点选下方萌宠/二次元头套（追踪双眼倾角自动歪头贴合，100%全遮脸）："
                  : p.face_shield_style === "anime"
                  ? "当前为【二次元动漫人物脸（动态眨眼+说话对口型）】全挡脸模式；可点选下方「二次元萌妹头套」或「二次元型男头套」切换角色形象，或点其他萌宠切为静态头套："
                  : "提示：当前模式无需选择头套图片；点击下方任一卡通头像可一键切换为对应头套挡脸模式："
              }
            </div>
            <div class="sj-sticker-grid" id="sjUfAvatarGrid" style="${p.face_shield_style === "avatar" || p.face_shield_style === "anime" ? "" : "opacity:0.72;"}">
              ${sjState.avatarStickers.map((av) => `
                <div class="sj-sticker-item ${p.face_avatar_id === av.id ? "is-selected" : ""}" data-uf-av="${esc(av.id)}">
                  ${av.thumb ? `<img src="${esc(av.thumb)}" alt="" />` : ""}
                  <span>${esc(av.name)}</span>
                </div>
              `).join("")}
            </div>
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="sjUfSaveStickerPrefs">保存并应用到一刀不剪裂变</button>
      `,
      onMount(bodyEl, footEl) {
        const styleSel = bodyEl.querySelector("#sjUfFaceStyle");
        const avGrid = bodyEl.querySelector("#sjUfAvatarGrid");
        const avHint = bodyEl.querySelector("#sjUfAvatarHint");
        const syncStyleUi = () => {
          const curSt = styleSel.value;
          const isAvOrAnime = curSt === "avatar" || curSt === "anime";
          if (avGrid) avGrid.style.opacity = isAvOrAnime ? "1" : "0.72";
          if (avHint) {
            avHint.textContent =
              curSt === "avatar"
                ? "点选下方萌宠/二次元头套（追踪双眼倾角自动歪头贴合，100%全遮脸）："
                : curSt === "anime"
                ? "当前为【二次元动漫人物脸（动态眨眼+说话对口型）】全挡脸模式；点选「二次元萌妹/型男头套」可切换角色形象："
                : "提示：当前模式无需选择头套图片；点击下方任一卡通头像可一键切换为对应头套挡脸模式：";
          }
        };
        if (styleSel) styleSel.onchange = syncStyleUi;
        bodyEl.querySelectorAll("[data-uf-av]").forEach((el) => {
          el.onclick = () => {
            const pickedId = el.dataset.ufAv;
            p.face_avatar_id = pickedId;
            bodyEl.querySelector("#sjUfFaceChk").checked = true;
            if (styleSel) {
              const isAnimeRole = pickedId === "av_anime_girl" || pickedId === "av_anime_boy";
              if (!(styleSel.value === "anime" && isAnimeRole)) {
                styleSel.value = isAnimeRole ? "anime" : "avatar";
              }
              syncStyleUi();
            }
            bodyEl.querySelectorAll("[data-uf-av]").forEach((x) => x.classList.toggle("is-selected", x === el));
          };
        });
        footEl.querySelector("#sjUfSaveStickerPrefs").onclick = () => {
          p.ambient_sticker_enabled = bodyEl.querySelector("#sjUfAmbChk").checked;
          p.ambient_frequency = bodyEl.querySelector("#sjUfAmbFreq").value;
          p.ambient_count = Math.max(1, Math.min(8, Number(bodyEl.querySelector("#sjUfAmbCnt").value) || 3));
          p.face_shield_enabled = bodyEl.querySelector("#sjUfFaceChk").checked;
          p.face_shield_style = bodyEl.querySelector("#sjUfFaceStyle").value;
          p.face_shield_coverage = bodyEl.querySelector("#sjUfFaceCoverage").value || "full";
          G.closeModal();
          if (typeof onSaved === "function") onSaved(p);
          toast("已更新一刀不剪贴纸与人脸追踪特效设置");
        };
      },
    });
  }

  function renderBoxWatermarkToolHtml() {
    ensureShenjiStyles();
    return `
      <div class="sj-grid-2" style="height:100%; min-height:0; padding:4px 0;">
        <div class="sj-card" style="overflow-y:auto;">
          <div class="sj-card-hd">
            <span class="sj-card-title">可视化多区域框选去水印（台标 / 角标 / 固定字幕擦除）</span>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm btn-primary" id="sjWmPickVideosBtn">+ 选择需要去水印的视频 (${sjState.wmVideos.length}/20)</button>
            <button type="button" class="btn btn-sm" id="sjWmClearBoxesBtn" ${!sjState.wmBoxes.length ? "disabled" : ""}>清除框选 (${sjState.wmBoxes.length})</button>
            <button type="button" class="btn btn-sm" id="sjWmClearVidsBtn" ${!sjState.wmVideos.length ? "disabled" : ""}>清空视频</button>
          </div>
          <div style="font-size:11.5px; color:#475569; background:#EFF6FF; padding:8px 10px; border-radius:7px; line-height:1.55;">
            操作说明：1. 选择 1–20 条同位置水印视频；2. 在右侧预览画面上 <strong>按住鼠标左键拖动框住水印或台标</strong>（最多可框 6 处）；3. 点击下方「开始批量去水印」（原声音轨 100% 无损保留）。
          </div>
          ${sjState.wmVideos.length ? `
            <div style="display:flex; align-items:center; gap:8px; font-size:11.5px;">
              <span>取帧时间点：</span>
              <input type="range" min="0" max="${Math.max(1, sjState.wmDuration)}" step="0.2" value="${sjState.wmPreviewTime}" id="sjWmTimeRng" style="flex:1;" />
              <span>${Number(sjState.wmPreviewTime).toFixed(1)}s</span>
            </div>
          ` : ""}
          <div style="display:flex; gap:6px; align-items:center;">
            <input type="text" class="ctrl-input" id="sjWmOutDirInp" value="${esc(sjState.wmOutputDir)}" placeholder="输出目录：默认 outputs\\去水印成片" style="flex:1;" />
            <button type="button" class="btn btn-xs" id="sjWmPickOutBtn">选择目录</button>
          </div>
          <button type="button" class="btn btn-primary btn-lg" id="sjWmRunBtn" ${sjState.wmRunning || !sjState.wmVideos.length || !sjState.wmBoxes.length ? "disabled" : ""}>
            ${sjState.wmRunning ? "正在批量修复擦除水印区域..." : `开始批量去水印 (${sjState.wmVideos.length} 条视频 · 已框 ${sjState.wmBoxes.length} 处)`}
          </button>
          ${sjState.wmResults.length ? `
            <div style="display:flex; flex-direction:column; gap:8px; font-size:11.5px; color:#064E3B; background:linear-gradient(180deg, #ECFDF5 0%, #FFFFFF 100%); border:2px solid #10B981; box-shadow:0 0 0 3px rgba(16,185,129,0.15), 0 10px 24px rgba(5,150,105,0.18); border-radius:10px; padding:10px 12px;">
              <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                <div style="font-weight:800; font-size:12px;">已完成 ${sjState.wmResults.length} 条视频去水印导出！首条：${esc(baseName(sjState.wmResults[0].output_path))}</div>
                <button type="button" class="btn btn-xs" id="sjWmOpenFolderBtn" style="background:#059669; border-color:#047857; color:#FFFFFF; font-weight:800; height:26px; padding:0 10px;">打开文件夹</button>
              </div>
              <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                <button type="button" class="btn btn-xs" style="border-color:#6EE7B7; background:#ECFDF5; color:#047857; font-weight:700;" id="sjWmPreviewOutBtn">查看成片</button>
                <button type="button" class="btn btn-xs btn-primary" id="sjWmSendToFissionBtn">送入一刀不剪 · 1改N裂变 (${sjState.wmResults.length})</button>
                <button type="button" class="btn btn-xs btn-soft-blue" id="sjWmSendToCloneBtn">送入 1:1 复刻</button>
                <button type="button" class="btn btn-xs" id="sjWmSendToQcBtn">送千川体检</button>
                <button type="button" class="btn btn-xs" id="sjWmRevealOutBtn">所在文件</button>
              </div>
            </div>
          ` : ""}
        </div>

        <div class="sj-card" style="align-items:center; justify-content:center; overflow:auto;">
          ${sjState.wmPreviewUrl ? `
            <div class="sj-wm-stage" id="sjWmStage">
              <img src="${esc(sjState.wmPreviewUrl)}" alt="视频预览帧" id="sjWmImg" draggable="false" />
              ${sjState.wmBoxes.map((b, idx) => `
                <div class="sj-wm-rect" style="left:${(b.x * 100).toFixed(2)}%; top:${(b.y * 100).toFixed(2)}%; width:${(b.w * 100).toFixed(2)}%; height:${(b.h * 100).toFixed(2)}%;">
                  <span class="sj-wm-rect-del" data-del-wmbox="${idx}" title="删除此框">×</span>
                </div>
              `).join("")}
            </div>
          ` : `<div style="color:#64748B; font-size:12.5px;">选择视频后在此处显示高清预览画面并鼠标拖动框选水印位置</div>`}
        </div>
      </div>
    `;
  }

  function localFileImgUrl(fp) {
    const G = getG();
    if (G && typeof G.mediaUrl === "function") return G.mediaUrl(fp);
    const norm = String(fp || "").replace(/\\/g, "/");
    return norm.startsWith("/") ? `file://${encodeURI(norm)}` : `file:///${encodeURI(norm)}`;
  }

  function renderVideoFramesToolHtml() {
    ensureShenjiStyles();
    const rep = sjState.vfReport;
    const vidReports = (rep && Array.isArray(rep.videos)) ? rep.videos : [];
    const activeIdx = Math.max(0, Math.min(Math.max(0, vidReports.length - 1), Number(sjState.vfActiveVideoIdx) || 0));
    const curVidRep = vidReports[activeIdx] || null;
    const curFrames = curVidRep && Array.isArray(curVidRep.frames) ? curVidRep.frames : [];
    const selectedTotal = sjState.vfSelectedIds instanceof Set ? sjState.vfSelectedIds.size : 0;
    const curAllSelected = curFrames.length > 0 && curFrames.every((f) => sjState.vfSelectedIds.has(f.id));
    const G = getG();
    const activeProd = G && typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
    const prodName = (activeProd && activeProd.name) || "当前商品库";

    return `
      <div class="sj-card" style="height:100%; min-height:0; display:flex; flex-direction:column; gap:8px; overflow:hidden;">
        <div style="flex:1; min-height:0; display:grid; grid-template-columns:280px minmax(0,1fr); gap:10px;">
          <!-- Left Source Videos Column -->
          <div style="border:1px solid #E2E8F0; border-radius:9px; background:#F8FAFC; display:flex; flex-direction:column; min-height:0; overflow:hidden;">
            <div style="padding:9px 11px; border-bottom:1px solid #E2E8F0; background:#FFFFFF; display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap;">
              <strong style="font-size:12.5px; color:#0F172A;">源视频 <span class="card-tag tag-blue">${sjState.vfVideos.length}</span></strong>
              <div style="display:flex; gap:4px; flex-wrap:wrap;">
                <button type="button" class="btn btn-xs btn-primary" id="sjVfAddVidsBtn">+ 添加视频</button>
                <button type="button" class="btn btn-xs" id="sjVfFromUncutBtn" title="直接载入一刀不剪左侧已导入的视频">从裂变池载入</button>
                <button type="button" class="btn btn-xs" id="sjVfClearVidsBtn" ${!sjState.vfVideos.length ? "disabled" : ""}>清空</button>
              </div>
            </div>
            <div style="flex:1; min-height:0; overflow-y:auto; padding:8px; display:flex; flex-direction:column; gap:6px;">
              ${
                !sjState.vfVideos.length
                  ? `<div style="padding:28px 12px; text-align:center; color:#64748B; font-size:11.5px; line-height:1.6;">
                       点击「+ 添加视频」或「从裂变池载入」，自动用感知哈希去重 + 拉普拉斯锐度选出最清晰不重样的商品关键帧
                     </div>`
                  : sjState.vfVideos
                      .map((vp, idx) => {
                        const matchedRep = vidReports.find((r) => r.video_path === vp) || vidReports[idx] || null;
                        const isAct = idx === activeIdx;
                        return `
                          <div data-vf-vid-idx="${idx}" style="padding:8px 10px; border-radius:8px; cursor:pointer; border:1.5px solid ${isAct ? "#2563EB" : "#E2E8F0"}; background:${isAct ? "#EFF6FF" : "#FFFFFF"}; display:flex; flex-direction:column; gap:3px;">
                            <div style="font-size:12px; font-weight:700; color:#0F172A; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(vp)}">${esc(baseName(vp))}</div>
                            <div style="font-size:11px; color:${matchedRep ? "#059669" : "#64748B"}; display:flex; align-items:center; justify-content:space-between;">
                              <span>${matchedRep ? `${matchedRep.duration}s` : "待抽图"}</span>
                              <span style="font-weight:700;">${matchedRep ? `已出 ${matchedRep.frame_count} 张` : ""}</span>
                            </div>
                          </div>
                        `;
                      })
                      .join("")
              }
            </div>
          </div>

          <!-- Right Extracted Keyframes Gallery -->
          <div style="border:1px solid #E2E8F0; border-radius:9px; background:#FFFFFF; display:flex; flex-direction:column; min-height:0; overflow:hidden;">
            <div style="padding:9px 12px; border-bottom:1px solid #E2E8F0; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
              <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                <strong style="font-size:12.5px; color:#0F172A;">抽图结果 ${curVidRep ? `· ${esc(curVidRep.video_name)} (${curFrames.length} 张)` : ""}</strong>
                ${
                  curFrames.length
                    ? `<label class="chk-label" style="font-size:11.5px; font-weight:700; color:#1E293B;">
                         <input type="checkbox" id="sjVfSelectCurVidAll" ${curAllSelected ? "checked" : ""} />
                         <span>全选本视频 (全批已选 ${selectedTotal} 张)</span>
                       </label>`
                    : ""
                }
              </div>
              <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                ${selectedTotal ? `<button type="button" class="btn btn-xs" id="sjVfDeleteSelectedBtn" style="color:#DC2626; border-color:#FCA5A5;">删除所选 (${selectedTotal})</button>` : ""}
                <button type="button" class="btn btn-xs" id="sjVfOpenOutDirBtn">打开输出文件夹</button>
              </div>
            </div>

            <div style="flex:1; min-height:0; overflow-y:auto; padding:10px;">
              ${
                !curFrames.length
                  ? `<div style="height:100%; display:flex; align-items:center; justify-content:center; color:#64748B; font-size:12.5px; text-align:center; padding:24px;">
                       ${sjState.vfRunning ? "正在逐条扫描画面切换点、计算清晰锐度并做 OCR 无痕擦字..." : "添加视频后点击下方「 开始批量智能抽图」，即可在此挑选高清不重样商品图"}
                     </div>`
                  : `<div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(156px, 1fr)); gap:10px;">
                       ${curFrames
                         .map((f) => {
                           const sel = sjState.vfSelectedIds.has(f.id);
                           return `
                             <div style="border:2px solid ${sel ? "#2563EB" : "#E2E8F0"}; border-radius:9px; overflow:hidden; background:#F8FAFC; display:flex; flex-direction:column; position:relative;">
                               <label style="position:absolute; top:6px; left:6px; z-index:2; background:rgba(15,23,42,0.68); color:#FFF; padding:2px 6px; border-radius:5px; font-size:10.5px; cursor:pointer; display:inline-flex; align-items:center; gap:4px;">
                                 <input type="checkbox" data-vf-chk-id="${esc(f.id)}" ${sel ? "checked" : ""} />
                                 <span>${esc(f.timestamp_label)}</span>
                               </label>
                               <div data-vf-open-img="${esc(f.image_path)}" title="点击查看原图 (${f.width}×${f.height})" style="height:178px; background:#0F172A; cursor:zoom-in; display:flex; align-items:center; justify-content:center; overflow:hidden;">
                                 <img src="${esc(localFileImgUrl(f.image_path))}" alt="${esc(f.filename)}" style="width:100%; height:100%; object-fit:contain;" loading="lazy" />
                               </div>
                               <div style="padding:5px 8px; font-size:10.5px; color:#475569; display:flex; align-items:center; justify-content:space-between; background:#FFFFFF;">
                                 <span>${f.width}×${f.height} · 锐度 ${f.sharpness}</span>
                                 ${f.repaired_regions > 0 ? `<span style="color:#059669; font-weight:700;">已擦字×${f.repaired_regions}</span>` : `<span>${f.size_kb}KB</span>`}
                               </div>
                             </div>
                           `;
                         })
                         .join("")}
                     </div>`
              }
            </div>
          </div>
        </div>

        <!-- Bottom Action & Inpaint Options Bar -->
        <div style="padding:8px 11px; border:1px solid #E2E8F0; border-radius:9px; background:#F8FAFC; display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; font-size:12px;">
          <div style="display:flex; align-items:center; gap:12px; flex-wrap:wrap;">
            <label class="chk-label" style="font-weight:700; color:#0F172A;" title="自动通过本地 RapidOCR 识别四角平台水印/@账号并做无痕背景修复">
              <input type="checkbox" id="sjVfRmWmChk" ${sjState.vfRemoveWatermark ? "checked" : ""} />
              <span>自动去四角水印</span>
            </label>
            <label class="chk-label" style="font-weight:700; color:#0F172A;" title="自动识别画面下半区口播字幕并做无痕修复，方便直接做干净商品卡/图文">
              <input type="checkbox" id="sjVfRmSubChk" ${sjState.vfRemoveSubtitles ? "checked" : ""} />
              <span>自动去底部字幕</span>
            </label>
            <label style="display:inline-flex; align-items:center; gap:5px; font-weight:600; color:#334155;">
              <span>每条抽图：</span>
              <select class="ctrl-select" id="sjVfCountSel" style="height:27px; font-size:11.5px;">
                <option value="0" ${Number(sjState.vfFramesPerVideo) === 0 ? "selected" : ""}>智能按镜头数 (6~18张)</option>
                <option value="6" ${Number(sjState.vfFramesPerVideo) === 6 ? "selected" : ""}>6 张 (精选商品卡)</option>
                <option value="9" ${Number(sjState.vfFramesPerVideo) === 9 ? "selected" : ""}>9 张 (抖音9图标准)</option>
                <option value="15" ${Number(sjState.vfFramesPerVideo) === 15 ? "selected" : ""}>15 张 (深度多角度)</option>
              </select>
            </label>
            <div style="display:inline-flex; align-items:center; gap:5px;">
              <input type="text" class="ctrl-input" id="sjVfOutDirInp" value="${esc(sjState.vfOutputDir)}" placeholder="默认 outputs\\视频智能抽图" style="height:27px; width:185px; font-size:11.5px;" />
              <button type="button" class="btn btn-xs" id="sjVfPickOutBtn">目录</button>
            </div>
          </div>

          <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
            ${
              selectedTotal > 0
                ? `<button type="button" class="btn btn-sm btn-soft-blue" id="sjVfSaveToProductBtn" title="将当前勾选的 ${selectedTotal} 张高清抽图一键存入【${esc(prodName)}】作为商品特点/细节参考图，可直接用于 1:1 爆款复刻">
                      存入【${esc(prodName.slice(0, 10))}】商品图库 (${selectedTotal}张)
                   </button>`
                : ""
            }
            <button type="button" class="btn btn-sm btn-primary" id="sjVfRunBtn" ${sjState.vfRunning || !sjState.vfVideos.length ? "disabled" : ""}>
              ${sjState.vfRunning ? "正在智能抽图..." : `开始批量智能抽图 (${sjState.vfVideos.length} 条视频)`}
            </button>
          </div>
        </div>
      </div>
    `;
  }

  function renderMaterialQcToolHtml() {
    ensureShenjiStyles();
    const rep = sjState.qcReport;
    const warnItems = rep && Array.isArray(rep.items) ? rep.items.filter((x) => !x.qianchuan_ok && x.fixable !== false) : [];
    return `
      <div class="sj-card" style="height:100%; min-height:0; overflow:hidden;">
        <div class="sj-card-hd">
          <div>
            <span class="sj-card-title">千川投流素材体检与一键合规修复（黑边 · 黑帧定格 · 静音无音轨 · 1080×1920 标准化）</span>
            <div class="bar-label">只读本地快速解码扫描（最多 20 条），检出不达标素材可一键自动切黑边、补合规底噪并标准化为千川 1080×1920 30fps</div>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" id="sjQcPickFilesBtn">+ 选择待检视频 (${sjState.qcVideos.length}/20)</button>
            <button type="button" class="btn btn-sm" id="sjQcPickDirBtn">+ 选文件夹</button>
            <button type="button" class="btn btn-sm btn-primary" id="sjQcRunBtn" ${sjState.qcRunning || sjState.qcFixing || !sjState.qcVideos.length ? "disabled" : ""}>
              ${sjState.qcRunning ? "正在逐条解码体检..." : "开始素材体检"}
            </button>
          </div>
        </div>
        ${rep ? `
          <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; font-size:12px; padding:8px 11px; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px;">
            <div style="display:flex; align-items:center; gap:12px; flex-wrap:wrap;">
              <span>已检查：<strong>${rep.total}</strong> 条</span>
              <span style="color:#059669;">千川规格通过：<strong>${rep.passed}</strong> 条</span>
              <span style="color:${rep.warnings > 0 ? "#DC2626" : "#64748B"};">需修复处理：<strong>${rep.warnings}</strong> 条</span>
            </div>
            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              ${warnItems.length ? `
                <select class="ctrl-select" id="sjQcFitModeSel" style="height:27px; font-size:11.5px;">
                  <option value="blur" ${sjState.qcFitMode !== "cover" ? "selected" : ""}>横/方屏：高斯模糊质感托底</option>
                  <option value="cover" ${sjState.qcFitMode === "cover" ? "selected" : ""}>横/方屏：智能居中满屏裁切</option>
                </select>
                <button type="button" class="btn btn-sm btn-primary" id="sjQcFixAllBtn" ${sjState.qcFixing ? "disabled" : ""} style="background:#059669; border-color:#047857;">
                  ${sjState.qcFixing ? "正在修复为千川 1080×1920..." : `一键自动修复为千川过审规格 (${warnItems.length} 条)`}
                </button>
              ` : ""}
              ${(rep.items && rep.items.length) ? `
                <button type="button" class="btn btn-xs btn-soft-blue" id="sjQcSendToFissionBtn">送入一刀不剪裂变 (${rep.items.length})</button>
              ` : ""}
              ${sjState.qcFixedOutputs.length ? `
                <button type="button" class="btn btn-xs" id="sjQcRevealFixedBtn">定位修复成片</button>
              ` : ""}
            </div>
          </div>
        ` : ""}
        <div style="flex:1; min-height:0; overflow-y:auto; display:flex; flex-direction:column; gap:6px;">
          ${!rep ? `<div style="padding:36px; text-align:center; color:#64748B;">选择本地视频后点击「开始素材体检」，自动排查四周黑边、首尾黑帧、画面定格、静音无音轨与千川 1080×1920 合规性</div>`
            : (rep.items || []).map((it, idx) => `
              <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:8px 11px; border:1px solid ${it.qianchuan_ok ? "#E2E8F0" : "#FDE68A"}; border-radius:8px; background:${it.qianchuan_ok ? "#FFFFFF" : "#FFFBEB"}; font-size:12px; flex-wrap:wrap;">
                <div style="min-width:220px; flex:1;">
                  <div style="font-weight:700; color:#0F172A;">${esc(it.name)}</div>
                  <div style="font-size:11.5px; color:#64748B; display:flex; gap:10px; flex-wrap:wrap; margin-top:2px;">
                    <span>画幅：<strong>${it.width || 0}×${it.height || 0}</strong></span>
                    <span>时长：${it.duration || 0}s</span>
                    <span>大小：${it.size_mb || 0} MB</span>
                    <span>音轨：${it.has_audio ? "有音轨" : "无音轨"}</span>
                    <span>清晰锐度：${it.sharpness || 0}</span>
                  </div>
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-shrink:0; flex-wrap:wrap;">
                  <span class="card-tag ${it.qianchuan_ok ? "tag-green" : "tag-amber"}" style="flex-shrink:0;">${esc(it.status_text)}</span>
                  ${it.path ? `<button type="button" class="btn btn-xs" data-qc-preview-idx="${idx}">预览</button>` : ""}
                  ${(!it.qianchuan_ok && it.fixable !== false && it.path) ? `<button type="button" class="btn btn-xs btn-soft-blue" data-qc-fix-idx="${idx}" ${sjState.qcFixing ? "disabled" : ""}>单条修复</button>` : ""}
                  ${it.path ? `<button type="button" class="btn btn-xs" data-qc-reveal-idx="${idx}">定位</button>` : ""}
                </div>
              </div>
            `).join("")}
        </div>
      </div>
    `;
  }

  function bindUncutSubToolsEvents(host, rerenderUncut) {
    const G = getG();
    if (!G) return;

    if (sjState.uncutSubTab === "watermark_box") {
      const loadPreview = async (vidPath, tSec) => {
        try {
          const res = await G.rpc("watermark_preview_frame", { video_path: vidPath, time_sec: tSec }, { silent: true });
          if (res && res.ok) {
            sjState.wmPreviewUrl = res.preview_data_url;
            sjState.wmDuration = res.duration || 10;
            sjState.wmPreviewTime = res.time_sec || 0;
            rerenderUncut();
          }
        } catch (err) {
          toast(`读取视频画面失败：${err.message || err}`, true);
        }
      };

      const pickBtn = host.querySelector("#sjWmPickVideosBtn");
      if (pickBtn) {
        pickBtn.onclick = async () => {
          const files = await G.pickFiles({ title: "选择 1–20 条需要去水印的视频", kind: "video", multiple: true });
          if (files && files.length) {
            sjState.wmVideos = files.slice(0, 20);
            sjState.wmResults = [];
            await loadPreview(sjState.wmVideos[0], 1.0);
          }
        };
      }
      const setWmBoxesWithUndo = (nextBoxes, label) => {
        const prev = sjState.wmBoxes.map((b) => ({ ...b }));
        const next = nextBoxes.map((b) => ({ ...b }));
        if (G && typeof G.pushUndo === "function" && JSON.stringify(prev) !== JSON.stringify(next)) {
          G.pushUndo({
            scope: "uncut_fission",
            label: label || "去水印框选操作",
            undo: () => { sjState.wmBoxes = prev.map((b) => ({ ...b })); rerenderUncut(); },
            redo: () => { sjState.wmBoxes = next.map((b) => ({ ...b })); rerenderUncut(); },
          });
        }
        sjState.wmBoxes = next;
        rerenderUncut();
      };
      const clrBoxBtn = host.querySelector("#sjWmClearBoxesBtn");
      if (clrBoxBtn) clrBoxBtn.onclick = () => { if (sjState.wmBoxes.length) setWmBoxesWithUndo([], "清空去水印框选"); };
      const clrVidBtn = host.querySelector("#sjWmClearVidsBtn");
      if (clrVidBtn) clrVidBtn.onclick = () => { sjState.wmVideos = []; sjState.wmPreviewUrl = ""; sjState.wmBoxes = []; rerenderUncut(); };

      const rng = host.querySelector("#sjWmTimeRng");
      if (rng) {
        rng.onchange = () => {
          if (sjState.wmVideos[0]) loadPreview(sjState.wmVideos[0], Number(rng.value) || 0);
        };
      }
      const outInp = host.querySelector("#sjWmOutDirInp");
      if (outInp) outInp.onchange = () => { sjState.wmOutputDir = outInp.value.trim(); };
      const pickOut = host.querySelector("#sjWmPickOutBtn");
      if (pickOut) {
        pickOut.onclick = async () => {
          const d = await G.pickDirectory({ title: "选择去水印视频输出目录" });
          if (d) { sjState.wmOutputDir = d; rerenderUncut(); }
        };
      }

      host.querySelectorAll("[data-del-wmbox]").forEach((b) => {
        b.onclick = (e) => {
          e.stopPropagation();
          const idx = Number(b.dataset.delWmbox);
          const next = sjState.wmBoxes.filter((_, i) => i !== idx);
          setWmBoxesWithUndo(next, `取消第 ${idx + 1} 个水印框`);
        };
      });

      const stage = host.querySelector("#sjWmStage");
      if (stage) {
        let startX = 0, startY = 0, drawingEl = null;
        stage.onmousedown = (ev) => {
          if (ev.button !== 0) return;
          if (ev.target.dataset && ev.target.dataset.delWmbox !== undefined) return;
          ev.preventDefault();
          if (sjState.wmBoxes.length >= 6) return toast("最多支持框选 6 个水印区域", true);
          const rect = stage.getBoundingClientRect();
          startX = (ev.clientX - rect.left) / rect.width;
          startY = (ev.clientY - rect.top) / rect.height;
          drawingEl = document.createElement("div");
          drawingEl.className = "sj-wm-rect";
          stage.appendChild(drawingEl);

          const onMove = (mv) => {
            const curX = Math.max(0, Math.min(1, (mv.clientX - rect.left) / rect.width));
            const curY = Math.max(0, Math.min(1, (mv.clientY - rect.top) / rect.height));
            const x = Math.min(startX, curX), y = Math.min(startY, curY);
            const w = Math.abs(curX - startX), h = Math.abs(curY - startY);
            drawingEl.style.left = (x * 100) + "%";
            drawingEl.style.top = (y * 100) + "%";
            drawingEl.style.width = (w * 100) + "%";
            drawingEl.style.height = (h * 100) + "%";
          };
          const onUp = (up) => {
            window.removeEventListener("mousemove", onMove);
            window.removeEventListener("mouseup", onUp);
            if (drawingEl) drawingEl.remove();
            const curX = Math.max(0, Math.min(1, (up.clientX - rect.left) / rect.width));
            const curY = Math.max(0, Math.min(1, (up.clientY - rect.top) / rect.height));
            const x = Math.min(startX, curX), y = Math.min(startY, curY);
            const w = Math.abs(curX - startX), h = Math.abs(curY - startY);
            if (w >= 0.02 && h >= 0.015) {
              setWmBoxesWithUndo([...sjState.wmBoxes, { x, y, w, h }], "新增水印擦除框");
            }
          };
          window.addEventListener("mousemove", onMove);
          window.addEventListener("mouseup", onUp);
        };
      }

      const runBtn = host.querySelector("#sjWmRunBtn");
      if (runBtn) {
        runBtn.onclick = async () => {
          sjState.wmRunning = true;
          rerenderUncut();
          try {
            const res = await G.rpc("watermark_remove_batch", {
              video_paths: sjState.wmVideos,
              boxes: sjState.wmBoxes,
              output_dir: sjState.wmOutputDir,
            });
            sjState.wmResults = (res && res.outputs) || [];
            toast(`去水印完成！共导出 ${sjState.wmResults.length} 条干净视频（可下方一键送入一刀不剪裂变）`);
          } catch (err) {
            toast(`去水印失败：${err.message || err}`, true);
          } finally {
            sjState.wmRunning = false;
            rerenderUncut();
          }
        };
      }

      const wmPrevBtn = host.querySelector("#sjWmPreviewOutBtn");
      if (wmPrevBtn) {
        wmPrevBtn.onclick = async () => {
          const firstOut = sjState.wmResults[0];
          if (firstOut && firstOut.output_path) {
            await previewLocalVideoNative(firstOut.output_path, firstOut.name || "去水印成片");
          }
        };
      }
      const wmToFisBtn = host.querySelector("#sjWmSendToFissionBtn");
      if (wmToFisBtn) {
        wmToFisBtn.onclick = async () => {
          const outPaths = sjState.wmResults.map((x) => x.output_path).filter(Boolean);
          await sendLocalVideosToFissionTab(outPaths, rerenderUncut);
        };
      }
      const wmToCloneBtn = host.querySelector("#sjWmSendToCloneBtn");
      if (wmToCloneBtn) {
        wmToCloneBtn.onclick = async () => {
          const outPaths = sjState.wmResults.map((x) => x.output_path).filter(Boolean);
          if (!outPaths.length) return;
          await G.rpc("clone_v2_batch_enqueue", { video_paths: outPaths });
          if (typeof G.switchMode === "function") G.switchMode("clone");
          if (window.GuaCloneV2 && window.GuaCloneV2.refreshQueue) window.GuaCloneV2.refreshQueue();
          toast(`已将 ${outPaths.length} 条去水印视频送入 1:1 爆款复刻`);
        };
      }
      const wmToQcBtn = host.querySelector("#sjWmSendToQcBtn");
      if (wmToQcBtn) {
        wmToQcBtn.onclick = async () => {
          const outPaths = sjState.wmResults.map((x) => x.output_path).filter(Boolean);
          await openVideosInMaterialQc(outPaths, true);
        };
      }
      const wmRevBtn = host.querySelector("#sjWmRevealOutBtn");
      if (wmRevBtn) {
        wmRevBtn.onclick = () => {
          const firstOut = sjState.wmResults[0];
          if (firstOut && firstOut.output_path) {
            G.rpc("reveal_file", { path: firstOut.output_path }, { silent: true }).catch(() => {});
          }
        };
      }
      const wmFolderBtn = host.querySelector("#sjWmOpenFolderBtn");
      if (wmFolderBtn) {
        wmFolderBtn.onclick = () => {
          const firstOut = sjState.wmResults[0];
          let dir = String(sjState.wmOutputDir || "").trim();
          if (!dir && firstOut && firstOut.output_path) {
            const fp = String(firstOut.output_path).replace(/\//g, "\\");
            const idx = fp.lastIndexOf("\\");
            if (idx > 0) dir = fp.slice(0, idx);
          }
          if (!dir) dir = "outputs\\去水印成片";
          G.rpc("open_folder", { path: dir }, { silent: true }).catch(() => {
            if (firstOut && firstOut.output_path) {
              G.rpc("reveal_file", { path: firstOut.output_path }, { silent: true }).catch(() => {});
            }
          });
        };
      }
    } else if (sjState.uncutSubTab === "material_qc") {
      const pFiles = host.querySelector("#sjQcPickFilesBtn");
      if (pFiles) {
        pFiles.onclick = async () => {
          const f = await G.pickFiles({ title: "选择最多 20 条待体检视频", kind: "video", multiple: true });
          if (f && f.length) { sjState.qcVideos = f.slice(0, 20); sjState.qcFixedOutputs = []; rerenderUncut(); }
        };
      }
      const pDir = host.querySelector("#sjQcPickDirBtn");
      if (pDir) {
        pDir.onclick = async () => {
          const d = await G.pickDirectory({ title: "选择待体检视频文件夹" });
          if (d) { sjState.qcVideos = [d]; sjState.qcFixedOutputs = []; rerenderUncut(); }
        };
      }
      const rBtn = host.querySelector("#sjQcRunBtn");
      if (rBtn) {
        rBtn.onclick = async () => {
          sjState.qcRunning = true;
          rerenderUncut();
          try {
            const res = await G.rpc("material_health_inspect", { paths: sjState.qcVideos });
            sjState.qcReport = res;
            toast(`素材体检完成：${res.passed}/${res.total} 条符合千川规格`);
          } catch (err) {
            toast(`体检失败：${err.message || err}`, true);
          } finally {
            sjState.qcRunning = false;
            rerenderUncut();
          }
        };
      }
      const fitSel = host.querySelector("#sjQcFitModeSel");
      if (fitSel) {
        fitSel.onchange = () => {
          sjState.qcFitMode = fitSel.value === "cover" ? "cover" : "blur";
        };
      }

      const runAutoFix = async (pathsToFix) => {
        if (!pathsToFix || !pathsToFix.length || sjState.qcFixing) return;
        sjState.qcFixing = true;
        rerenderUncut();
        if (typeof G.updateJobFooter === "function") {
          G.updateJobFooter({ status: "running", percent: 15, title: "千川投流素材一键修复", phase: `正在将 ${pathsToFix.length} 条视频标准化为 1080×1920 30fps 千川规格...` });
        }
        try {
          const res = await G.rpc("material_health_fix", {
            paths: pathsToFix,
            fit_mode: sjState.qcFitMode || "blur",
          });
          sjState.qcFixedOutputs = (res && res.outputs) || [];
          if (res && res.post_qc_report) {
            sjState.qcReport = res.post_qc_report;
            sjState.qcVideos = res.output_paths || pathsToFix;
          }
          if (typeof G.updateJobFooter === "function") {
            G.updateJobFooter({ status: "completed", percent: 100, title: "千川投流素材一键修复", phase: `已修复 ${sjState.qcFixedOutputs.length} 条 1080×1920 千川过审素材` });
          }
          toast(`一键修复完成！已导出 ${sjState.qcFixedOutputs.length} 条 1080×1920 千川标准素材并通过复检`);
        } catch (err) {
          if (typeof G.updateJobFooter === "function") {
            G.updateJobFooter({ status: "failed", percent: 0, title: "千川投流素材一键修复", phase: String(err.message || err) });
          }
          toast(`自动修复失败：${err.message || err}`, true);
        } finally {
          sjState.qcFixing = false;
          rerenderUncut();
        }
      };

      const fixAllBtn = host.querySelector("#sjQcFixAllBtn");
      if (fixAllBtn) {
        fixAllBtn.onclick = async () => {
          const rep = sjState.qcReport;
          const badPaths = ((rep && rep.items) || []).filter((x) => !x.qianchuan_ok && x.path).map((x) => x.path);
          await runAutoFix(badPaths);
        };
      }

      const qcToFisBtn = host.querySelector("#sjQcSendToFissionBtn");
      if (qcToFisBtn) {
        qcToFisBtn.onclick = async () => {
          const rep = sjState.qcReport;
          const paths = ((rep && rep.items) || []).map((x) => x.path).filter(Boolean);
          await sendLocalVideosToFissionTab(paths, rerenderUncut);
        };
      }

      const qcRevFixedBtn = host.querySelector("#sjQcRevealFixedBtn");
      if (qcRevFixedBtn) {
        qcRevFixedBtn.onclick = () => {
          const first = sjState.qcFixedOutputs[0];
          if (first && first.output_path) {
            G.rpc("reveal_file", { path: first.output_path }, { silent: true }).catch(() => {});
          }
        };
      }

      host.querySelectorAll("[data-qc-preview-idx]").forEach((btn) => {
        btn.onclick = async () => {
          const it = sjState.qcReport && sjState.qcReport.items && sjState.qcReport.items[Number(btn.dataset.qcPreviewIdx)];
          if (it && it.path) await previewLocalVideoNative(it.path, it.name);
        };
      });
      host.querySelectorAll("[data-qc-fix-idx]").forEach((btn) => {
        btn.onclick = async () => {
          const it = sjState.qcReport && sjState.qcReport.items && sjState.qcReport.items[Number(btn.dataset.qcFixIdx)];
          if (it && it.path) await runAutoFix([it.path]);
        };
      });
      host.querySelectorAll("[data-qc-reveal-idx]").forEach((btn) => {
        btn.onclick = () => {
          const it = sjState.qcReport && sjState.qcReport.items && sjState.qcReport.items[Number(btn.dataset.qcRevealIdx)];
          if (it && it.path) G.rpc("reveal_file", { path: it.path }, { silent: true }).catch(() => {});
        };
      });
    } else if (sjState.uncutSubTab === "video_frames") {
      const addBtn = host.querySelector("#sjVfAddVidsBtn");
      if (addBtn) {
        addBtn.onclick = async () => {
          const files = await G.pickFiles({ title: "批量选择需要提取商品图的本地视频 (最多 32 条)", kind: "video", multiple: true });
          if (files && files.length) {
            const merged = [...sjState.vfVideos];
            files.forEach((f) => { if (f && !merged.includes(f)) merged.push(f); });
            sjState.vfVideos = merged.slice(0, 32);
            rerenderUncut();
          }
        };
      }
      const fromUncutBtn = host.querySelector("#sjVfFromUncutBtn");
      if (fromUncutBtn) {
        fromUncutBtn.onclick = async () => {
          try {
            const st = await G.rpc("uncut_get_state", {}, { silent: true });
            const paths = ((st && st.materials) || []).map((m) => m && m.path).filter(Boolean);
            if (!paths.length) {
              toast("一刀不剪素材池暂无本地视频，请直接点「+ 添加视频」", true);
              return;
            }
            sjState.vfVideos = paths.slice(0, 32);
            rerenderUncut();
            toast(`已载入 ${sjState.vfVideos.length} 条素材池视频`);
          } catch (err) {
            toast(String(err.message || err), true);
          }
        };
      }
      const clrBtn = host.querySelector("#sjVfClearVidsBtn");
      if (clrBtn) {
        clrBtn.onclick = () => {
          sjState.vfVideos = [];
          sjState.vfReport = null;
          sjState.vfSelectedIds = new Set();
          sjState.vfActiveVideoIdx = 0;
          rerenderUncut();
        };
      }
      host.querySelectorAll("[data-vf-vid-idx]").forEach((el) => {
        el.onclick = () => {
          sjState.vfActiveVideoIdx = Number(el.dataset.vfVidIdx) || 0;
          rerenderUncut();
        };
      });
      const wmChk = host.querySelector("#sjVfRmWmChk");
      if (wmChk) wmChk.onchange = () => { sjState.vfRemoveWatermark = Boolean(wmChk.checked); };
      const subChk = host.querySelector("#sjVfRmSubChk");
      if (subChk) subChk.onchange = () => { sjState.vfRemoveSubtitles = Boolean(subChk.checked); };
      const cntSel = host.querySelector("#sjVfCountSel");
      if (cntSel) cntSel.onchange = () => { sjState.vfFramesPerVideo = Number(cntSel.value) || 0; };
      const outInp = host.querySelector("#sjVfOutDirInp");
      if (outInp) outInp.onchange = () => { sjState.vfOutputDir = outInp.value.trim(); };
      const pickOut = host.querySelector("#sjVfPickOutBtn");
      if (pickOut) {
        pickOut.onclick = async () => {
          const pickFn = typeof G.pickFolder === "function" ? () => G.pickFolder("选择视频抽图保存目录") : (typeof G.pickDirectory === "function" ? () => G.pickDirectory({ title: "选择视频抽图保存目录" }) : null);
          if (!pickFn) return;
          const d = await pickFn();
          if (d) {
            sjState.vfOutputDir = String(d).trim();
            rerenderUncut();
          }
        };
      }
      const openOutBtn = host.querySelector("#sjVfOpenOutDirBtn");
      if (openOutBtn) {
        openOutBtn.onclick = () => {
          const rep = sjState.vfReport;
          const vidReps = (rep && rep.videos) || [];
          const curV = vidReps[sjState.vfActiveVideoIdx] || vidReps[0];
          const targetDir = (curV && curV.folder) || (rep && rep.out_dir) || sjState.vfOutputDir || "outputs\\视频智能抽图";
          G.rpc("open_folder", { path: targetDir }, { silent: true }).catch(() => {});
        };
      }
      const selAllCur = host.querySelector("#sjVfSelectCurVidAll");
      if (selAllCur) {
        selAllCur.onchange = () => {
          const vidReps = (sjState.vfReport && sjState.vfReport.videos) || [];
          const curV = vidReps[sjState.vfActiveVideoIdx];
          if (!curV || !Array.isArray(curV.frames)) return;
          curV.frames.forEach((f) => {
            if (selAllCur.checked) sjState.vfSelectedIds.add(f.id);
            else sjState.vfSelectedIds.delete(f.id);
          });
          rerenderUncut();
        };
      }
      host.querySelectorAll("[data-vf-chk-id]").forEach((chk) => {
        chk.onchange = () => {
          const fid = chk.dataset.vfChkId;
          if (chk.checked) sjState.vfSelectedIds.add(fid);
          else sjState.vfSelectedIds.delete(fid);
          rerenderUncut();
        };
      });
      host.querySelectorAll("[data-vf-open-img]").forEach((box) => {
        box.onclick = () => {
          const fp = box.dataset.vfOpenImg;
          if (fp) G.rpc("open_local_file", { path: fp, reveal: false }, { silent: true }).catch(() => {});
        };
      });
      const delSelBtn = host.querySelector("#sjVfDeleteSelectedBtn");
      if (delSelBtn) {
        delSelBtn.onclick = async () => {
          const rep = sjState.vfReport;
          if (!rep || !Array.isArray(rep.frames)) return;
          const delPaths = rep.frames.filter((f) => sjState.vfSelectedIds.has(f.id)).map((f) => f.image_path);
          if (!delPaths.length) return;
          await G.rpc("video_frames_delete", { image_paths: delPaths }, { silent: true }).catch(() => {});
          rep.frames = rep.frames.filter((f) => !sjState.vfSelectedIds.has(f.id));
          (rep.videos || []).forEach((v) => {
            v.frames = (v.frames || []).filter((f) => !sjState.vfSelectedIds.has(f.id));
            v.frame_count = v.frames.length;
          });
          sjState.vfSelectedIds.clear();
          toast(`已删除 ${delPaths.length} 张抽图文件`);
          rerenderUncut();
        };
      }
      const saveProdBtn = host.querySelector("#sjVfSaveToProductBtn");
      if (saveProdBtn) {
        saveProdBtn.onclick = async () => {
          const rep = sjState.vfReport;
          if (!rep || !Array.isArray(rep.frames)) return;
          const pickedPaths = rep.frames.filter((f) => sjState.vfSelectedIds.has(f.id)).map((f) => f.image_path);
          if (!pickedPaths.length) return;
          const activeProd = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
          try {
            const r = await G.rpc("video_frames_save_to_product", {
              product_id: (activeProd && activeProd.id) || "",
              image_paths: pickedPaths,
              img_role: "feature",
            });
            if (typeof G.refreshProductList === "function") await G.refreshProductList().catch(() => {});
            window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
            toast(`已将 ${pickedPaths.length} 张高清抽图存入商品【${(r && r.product_name) || "当前商品"}】（可用于 1:1 复刻与详情分析）`);
          } catch (err) {
            toast("存入商品库失败：" + (err.message || err), true);
          }
        };
      }
      const runVfBtn = host.querySelector("#sjVfRunBtn");
      if (runVfBtn) {
        runVfBtn.onclick = async () => {
          if (!sjState.vfVideos.length || sjState.vfRunning) return;
          sjState.vfRunning = true;
          rerenderUncut();
          try {
            const res = await G.rpc("video_frames_extract", {
              video_paths: sjState.vfVideos,
              frames_per_video: Number(sjState.vfFramesPerVideo) || 0,
              remove_watermark: Boolean(sjState.vfRemoveWatermark),
              remove_subtitles: Boolean(sjState.vfRemoveSubtitles),
              out_dir: sjState.vfOutputDir || "",
            });
            sjState.vfReport = res;
            sjState.vfActiveVideoIdx = 0;
            sjState.vfSelectedIds = new Set(((res && res.frames) || []).map((f) => f.id));
            toast(`抽图完成：${res.video_count} 条视频共提取 ${res.total_frames} 张高清不重样关键帧（耗时 ${res.elapsed_sec}s）`);
          } catch (err) {
            toast("智能抽图失败：" + (err.message || err), true);
          } finally {
            sjState.vfRunning = false;
            rerenderUncut();
          }
        };
      }
    }
  }

  async function previewLocalVideoNative(filePath, titleStr) {
    const G = getG();
    if (!G || !filePath) return;
    try {
      const r = await G.rpc(
        "native_video_preview",
        {
          source_module: "local_tool",
          title: titleStr || baseName(filePath),
          platform_label: "本地视频高清硬解",
          meta_text: filePath,
          video_path: filePath,
        },
        { silent: true }
      );
      if (r && r.ok && r.native) return;
    } catch (_) {}
    G.rpc("reveal_file", { path: filePath }, { silent: true }).catch(() => {});
  }

  async function sendLocalVideosToFissionTab(videoPaths, rerenderUncut) {
    const G = getG();
    const valid = (Array.isArray(videoPaths) ? videoPaths : []).filter(Boolean);
    if (!G || !valid.length) return;
    sjState.uncutSubTab = "fission";
    if (typeof G.switchMode === "function") G.switchMode("uncut_fission");
    if (window.GuaUncutFission && typeof window.GuaUncutFission.beginImportTransition === "function") {
      window.GuaUncutFission.beginImportTransition({
        count: valid.length,
        sourceLabel: "去水印 / 素材体检工坊",
        items: valid.slice(0, 5).map((p) => ({ title: String(p).split(/[\\/]/).pop() || "处理后视频.mp4" })),
      });
    }
    try {
      const addRes = await G.rpc("uncut_add_materials", { paths: valid, replace_existing: false });
      if (window.GuaUncutFission) {
        if (typeof window.GuaUncutFission.applyImportedResult === "function") {
          window.GuaUncutFission.applyImportedResult(addRes);
        } else if (typeof window.GuaUncutFission.refreshState === "function") {
          await window.GuaUncutFission.refreshState();
        }
        if (typeof window.GuaUncutFission.finishImportTransition === "function") {
          window.GuaUncutFission.finishImportTransition({ addedCount: (addRes && addRes.added_count) || valid.length });
        } else if (typeof window.GuaUncutFission.render === "function") {
          window.GuaUncutFission.render();
        }
      } else if (typeof rerenderUncut === "function") {
        rerenderUncut();
      }
      toast(`已将 ${valid.length} 条干净视频送入「一刀不剪 · 1改N批量裂变」`);
    } catch (err) {
      if (window.GuaUncutFission && typeof window.GuaUncutFission.finishImportTransition === "function") {
        window.GuaUncutFission.finishImportTransition({ errorText: String(err.message || err) });
      }
      toast("送入一刀不剪失败：" + (err.message || err), true);
    }
  }

  async function openVideosInWatermarkBox(videoPaths) {
    const G = getG();
    const valid = (Array.isArray(videoPaths) ? videoPaths : []).filter(Boolean).slice(0, 20);
    if (!G || !valid.length) return;
    sjState.uncutSubTab = "watermark_box";
    sjState.wmVideos = valid;
    sjState.wmResults = [];
    if (typeof G.switchMode === "function") G.switchMode("uncut_fission");
    try {
      const res = await G.rpc("watermark_preview_frame", { video_path: valid[0], time_sec: 1.0 }, { silent: true });
      if (res && res.ok) {
        sjState.wmPreviewUrl = res.preview_data_url;
        sjState.wmDuration = res.duration || 10;
        sjState.wmPreviewTime = res.time_sec || 1.0;
      }
    } catch (_) {}
    if (window.GuaUncutFission && typeof window.GuaUncutFission.render === "function") {
      window.GuaUncutFission.render();
    }
    toast(`已载入 ${valid.length} 条视频到「可视化多框去水印」，在右侧按住鼠标拖动框住台标即可擦除`);
  }

  async function openVideosInMaterialQc(videoPaths, autoRun = true) {
    const G = getG();
    const valid = (Array.isArray(videoPaths) ? videoPaths : []).filter(Boolean).slice(0, 20);
    if (!G || !valid.length) return;
    sjState.uncutSubTab = "material_qc";
    sjState.qcVideos = valid;
    sjState.qcFixedOutputs = [];
    if (typeof G.switchMode === "function") G.switchMode("uncut_fission");
    if (window.GuaUncutFission && typeof window.GuaUncutFission.render === "function") {
      window.GuaUncutFission.render();
    }
    if (autoRun) {
      sjState.qcRunning = true;
      if (window.GuaUncutFission && window.GuaUncutFission.render) window.GuaUncutFission.render();
      try {
        const res = await G.rpc("material_health_inspect", { paths: valid });
        sjState.qcReport = res;
        toast(`千川体检完成：${res.passed}/${res.total} 条达标${res.warnings > 0 ? `（${res.warnings} 条可点右上角一键修复）` : ""}`);
      } catch (err) {
        toast(`体检失败：${err.message || err}`, true);
      } finally {
        sjState.qcRunning = false;
        if (window.GuaUncutFission && window.GuaUncutFission.render) window.GuaUncutFission.render();
      }
    }
  }

  function openVideosInVideoFrames(videoPaths) {
    const G = getG();
    const valid = (Array.isArray(videoPaths) ? videoPaths : []).filter(Boolean);
    if (!G || !valid.length) return;
    sjState.uncutSubTab = "video_frames";
    const merged = Array.isArray(sjState.vfVideos) ? [...sjState.vfVideos] : [];
    valid.forEach((f) => {
      if (f && !merged.includes(f)) merged.push(f);
    });
    sjState.vfVideos = merged.slice(0, 32);
    if (typeof G.switchMode === "function") G.switchMode("uncut_fission");
    if (window.GuaUncutFission && typeof window.GuaUncutFission.render === "function") {
      window.GuaUncutFission.render();
    }
    toast(`已添加 ${valid.length} 条视频到「爆款视频抽图」（当前共 ${sjState.vfVideos.length} 条），点击左下角即可一键抽帧`);
  }

  function receiveShuffledClipsFromLibrary(clipPaths, labelName = "") {
    const G = getG();
    const valid = (Array.isArray(clipPaths) ? clipPaths : []).filter(Boolean);
    if (!G || !valid.length) return;
    sjState.remixTopTab = "shenji_multi";
    if (!Array.isArray(sjState.mixTasks) || !sjState.mixTasks.length) {
      sjState.mixTasks = [createDefaultMixTask(1)];
      sjState.activeMixTaskIdx = 0;
    }
    const activeIdx = Math.max(0, Math.min(sjState.mixTasks.length - 1, Number(sjState.activeMixTaskIdx) || 0));
    const t = sjState.mixTasks[activeIdx];
    t.video_paths = valid.slice();
    t.order = "shuffle";
    if (labelName && (!t.product_name || /^商品\d+$/.test(t.product_name))) {
      t.product_name = String(labelName).replace(/切片库|公共切片池/g, "").trim() || t.product_name;
    }
    if (typeof G.switchMode === "function") G.switchMode("remix");
    mountShenjiRemixWorkbench();
    renderShenjiRemixView();
    toast(`已将 ${valid.length} 条打乱切片送入「智能带货混剪 · 多商品极速混剪」`);
  }

  window.GuaShenjiTools = {
    state: sjState,
    receiveShuffledClipsFromLibrary,
    ensureShenjiStyles,
    ensureStickerCatalogLoaded,
    openProductInsightModal,
    addProductToSelfPicks,
    viewProductDetail,
    copyProductLink,
    resolveProductUrlClient,
    open1688LoginWindow,
    openPasteProductLinkModal,
    search1688ForQueries,
    search1688ByImage,
    pushVideosToQianchuan,
    openQianchuanWasteCleaner,
    refreshSelfPicks,
    prefillAndSwitchToRoi,
    computeRoiLive,
    renderSelfPickPanelHtml,
    renderRoiPanelHtml,
    bindRadarSubPanelEvents,
    mountShenjiRemixWorkbench,
    renderShenjiRemixView,
    openUncutStickerShieldConfigModal,
    renderBoxWatermarkToolHtml,
    renderMaterialQcToolHtml,
    renderVideoFramesToolHtml,
    bindUncutSubToolsEvents,
    openVideosInWatermarkBox,
    openVideosInMaterialQc,
    openVideosInVideoFrames,
    sendLocalVideosToFissionTab,
    previewLocalVideoNative,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => setTimeout(mountShenjiRemixWorkbench, 150));
  } else {
    setTimeout(mountShenjiRemixWorkbench, 150);
  }
})();
