/* ==========================================================================
   瓜瓜带货大师 · Studio Modals: WYSIWYG Font Picker, 9:16 Live Style Studio,
   Product Detail Multi-Angle Drawer, AI Title Fission, Slot Shot Player,
   Models Pool, 5s Voice Clone, MCP & Paid Recovery (studio-modals.js)
   ========================================================================== */
(function () {
  "use strict";

  const _loadedFontFaces = new Set();

  function _teardownModalMedia(rootEl) {
    if (!rootEl || !rootEl.querySelectorAll) return;
    rootEl.querySelectorAll("video, audio").forEach((m) => {
      try {
        m.pause();
        m.removeAttribute("src");
        m.load();
      } catch (_e) {
        /* ignore */
      }
    });
  }

  function openModal({ title, size = "", width = "", bodyHtml = "", footerHtml = "", onMount = null }) {
    const backdrop = document.getElementById("modalBackdrop");
    const dialog = document.getElementById("modalDialog");
    const titleEl = document.getElementById("modalTitle");
    const bodyEl = document.getElementById("modalBody");
    const footEl = document.getElementById("modalFooter");
    if (!backdrop || !dialog) return;

    _teardownModalMedia(backdrop);
    dialog.className = "modal-dialog" + (size ? " " + size : "");
    dialog.style.width = width ? `min(${width}, 94vw)` : "";
    dialog.style.maxWidth = width ? `min(${width}, 94vw)` : "";
    titleEl.textContent = title || "设置";
    bodyEl.innerHTML = bodyHtml;
    footEl.innerHTML = footerHtml || `<button type="button" class="btn" data-close-modal="1">关闭</button>`;
    footEl.hidden = footerHtml === false;
    backdrop.style.display = "";
    backdrop.hidden = false;

    if (typeof onMount === "function") {
      onMount(bodyEl, footEl);
    }
  }

  function closeModal() {
    const backdrop = document.getElementById("modalBackdrop");
    if (backdrop) {
      _teardownModalMedia(backdrop);
      backdrop.hidden = true;
    }
  }

  async function copyText(txt, okMsg) {
    try {
      await navigator.clipboard.writeText(txt);
      window.GuaShop.toast(okMsg || "已复制到剪贴板");
    } catch (_e) {
      window.prompt("请复制以下内容：", txt);
    }
  }

  function hexToRgba(hex, alpha) {
    const a = Number(alpha || 0);
    if (a <= 0.01) return "transparent";
    let h = String(hex || "#000000").trim().replace(/^#/, "");
    if (h.length === 3) h = h.split("").map((c) => c + c).join("");
    if (h.length !== 6) return `rgba(0,0,0,${a.toFixed(2)})`;
    const r = parseInt(h.slice(0, 2), 16) || 0;
    const g = parseInt(h.slice(2, 4), 16) || 0;
    const b = parseInt(h.slice(4, 6), 16) || 0;
    return `rgba(${r},${g},${b},${Math.min(1, Math.max(0, a)).toFixed(2)})`;
  }

  function crispStrokeShadow(outlineHex, widthPx) {
    const w = Math.max(0, Number(widthPx || 0));
    if (w <= 0.2) return "0 1px 3px rgba(0,0,0,0.55)";
    return "0 1.5px 3px rgba(0,0,0,0.52)";
  }

  function vectorStrokeStyle(outlineHex, widthPx, bgOp = 0) {
    const w = Math.max(0, Number(widthPx || 0));
    if (w <= 0.25) {
      return bgOp > 0.05 ? "text-shadow:none; -webkit-text-stroke:0px transparent;" : "text-shadow:0 1.5px 3px rgba(0,0,0,0.55); -webkit-text-stroke:0px transparent;";
    }
    const c = outlineHex || "#111111";
    const stk = Math.max(1.1, Math.min(4.6, w * 0.68)).toFixed(2);
    const drop = bgOp > 0.05 ? "none" : "0 2px 3.5px rgba(0,0,0,0.46)";
    return `paint-order:stroke fill; -webkit-text-stroke:${stk}px ${c}; stroke-linejoin:round; text-shadow:${drop};`;
  }

  /* ==================== 0. Real Font Loader (`FontFace` API) ==================== */
  async function ensureFontsLoaded() {
    const G = window.GuaShop;
    if (!G || !window.FontFace || !document.fonts) return;
    let items = (G.state.fonts_state && G.state.fonts_state.items) || [];
    if (!items.length) {
      try {
        const res = await G.rpc("fonts_list", {}, { silent: true });
        if (res && Array.isArray(res.items)) {
          G.state.fonts_state = res;
          items = res.items;
        }
      } catch (_e) {
        /* ignore */
      }
    }
    const tasks = [];
    for (const f of items) {
      if (f.source === "system") continue;
      const key = `${f.family}::${f.path}`;
      if (_loadedFontFaces.has(key)) continue;
      const srcUrl = f.rel_asset || G.fileToUrl(f.path);
      if (!srcUrl) continue;
      _loadedFontFaces.add(key);
      tasks.push(
        (async () => {
          try {
            const face = new FontFace(f.family, `url("${srcUrl.replace(/"/g, "%22")}")`);
            const loaded = await face.load();
            document.fonts.add(loaded);
            if (f.css_family && f.css_family !== f.family) {
              const aliasFace = new FontFace(f.css_family, `url("${srcUrl.replace(/"/g, "%22")}")`);
              document.fonts.add(await aliasFace.load());
            }
          } catch (_err) {
            _loadedFontFaces.delete(key);
          }
        })()
      );
    }
    if (tasks.length) await Promise.allSettled(tasks);
  }

  function resolveFontLabel(familyOrId) {
    const G = window.GuaShop;
    const items = (G.state.fonts_state && G.state.fonts_state.items) || [];
    const q = String(familyOrId || "").trim().toLowerCase();
    for (const f of items) {
      if (
        q === String(f.id || "").toLowerCase() ||
        q === String(f.family || "").toLowerCase() ||
        q === String(f.css_family || "").toLowerCase() ||
        q === String(f.label || "").toLowerCase()
      ) {
        return f.label;
      }
    }
    return familyOrId || "微软雅黑粗体";
  }

  function balancedWrapLines(text, maxChars = 13) {
    const clean = String(text || "").trim();
    if (!clean || clean.length <= maxChars) return [clean];
    const mid = Math.floor(clean.length / 2);
    for (let off = 0; off <= Math.min(5, mid - 2); off++) {
      for (const cand of [mid + off, mid - off]) {
        if (cand >= 3 && cand <= clean.length - 3 && "·，,。！？!?；;、 ".includes(clean[cand])) {
          const l1 = clean.slice(0, cand).replace(/[·，,、\s]+$/, "");
          const l2 = clean.slice(cand + 1).replace(/^[·，,、\s]+/, "");
          if (l1 && l2) return [l1, l2];
        }
      }
    }
    return [clean.slice(0, maxChars), clean.slice(maxChars)];
  }

  function renderSubtitlePreviewHtml(preset, settingsOverrides = {}) {
    const G = window.GuaShop;
    const p = Object.assign({}, preset || {}, settingsOverrides || {});
    const fontFam = p.font || "Microsoft YaHei";
    const color = p.color || "#FFE63B";
    const outline = p.outline || "#111111";
    const outW = Number(p.outline_width ?? 3.8);
    const bgOp = Number(p.bg_opacity ?? 0);
    const bgCol = p.bg_color || "#000000";
    const hiOn = p.highlight_enabled !== false;
    const hiCol = p.highlight_color || "#FF3B30";
    const fsPx = Number(p._render_px || 16.5);
    const noWrap = p._single_line !== false;
    const maxChars = Number(p._max_chars || 14);
    const bgStyle = bgOp > 0.02 ? `background:${hexToRgba(bgCol, bgOp)}; padding:3px 10px; border-radius:6px;` : "";
    const strokeCss = vectorStrokeStyle(outline, outW, bgOp);
    const rawSample = p.sample || "三档速热 · 领券立减30元";

    const lines = noWrap ? [rawSample] : balancedWrapLines(rawSample, maxChars);
    const hiRe = /(立减\d+元|零下\d+度|拍1发2|5秒速热|\d+毫安|\d+℃|3周|第\d+[代档])/g;
    const renderedLines = lines.map((ln) => {
      const escaped = G.escapeHtml(ln);
      if (!hiOn) return escaped;
      return escaped.replace(
        hiRe,
        `<em style="font-style:normal; color:${G.escapeHtml(hiCol)}; font-size:1.18em; font-weight:900; margin:0 1.5px; ${strokeCss}">$1</em>`
      );
    });
    const bodyHtml = renderedLines.join("<br/>");
    const wsStyle = noWrap ? "white-space:nowrap;" : "white-space:normal; word-break:keep-all;";
    return `<span style="font-family:'${G.escapeHtml(fontFam)}','Microsoft YaHei',sans-serif; font-size:${fsPx}px; font-weight:800; color:${G.escapeHtml(color)}; ${strokeCss} ${bgStyle} ${wsStyle} display:inline-block; line-height:1.28; max-width:100%;">${bodyHtml}</span>`;
  }

  function renderTitleSwatchHtml(tPreset, fontOverride = "") {
    const G = window.GuaShop;
    const fam = fontOverride || tPreset.font || "ZCOOL QingKe HuangYou";
    return [1, 2, 3]
      .map((i) => {
        const l = tPreset[`line${i}`];
        if (!l) return "";
        const txt = l.sample || (i === 1 ? "冬天骑车手冻僵？" : i === 2 ? "三档速热防风手套" : "左下角趁活动入手");
        const fs = Math.max(12, Math.round((l.size || 58) * 0.255));
        const bgOp = Number(l.bg_opacity || 0);
        const bgCss = bgOp > 0.02 ? `background:${hexToRgba(l.bg || "#DC2626", bgOp)}; padding:1.5px 8px; border-radius:4px;` : "";
        const stkCss = vectorStrokeStyle(l.outline || "#111111", Number(l.outline_width ?? 4) * 0.62, bgOp);
        return `<div style="font-family:'${G.escapeHtml(fam)}','Microsoft YaHei',sans-serif; font-size:${fs}px; font-weight:800; color:${G.escapeHtml(l.color || "#FFF")}; ${stkCss} ${bgCss} line-height:1.22; white-space:nowrap;">${G.escapeHtml(txt)}</div>`;
      })
      .join("");
  }

  function renderCartGuideBadgeHtml(styleName) {
    const st = String(styleName || "red_3d_arrow");
    if (st === "gold_finger") {
      return `<span style="display:inline-flex; align-items:center; gap:4px; padding:3px 8px; border-radius:6px; background:linear-gradient(135deg,#FACC15,#F59E0B); color:#111827; border:1.5px solid #FEF08A; font-size:11px; font-weight:900; box-shadow:0 3px 8px rgba(0,0,0,0.38); white-space:nowrap;">点小黄车抢</span>`;
    }
    if (st === "pill_soft") {
      return `<span style="display:inline-flex; align-items:center; gap:4px; padding:3px 9px; border-radius:999px; background:rgba(185,28,28,0.92); color:#FFFFFF; border:1px solid rgba(254,202,202,0.75); font-size:10.5px; font-weight:800; box-shadow:0 3px 8px rgba(0,0,0,0.35); white-space:nowrap;">点击左下角同款</span>`;
    }
    if (st === "double_arrow") {
      return `<span style="display:inline-flex; align-items:center; gap:4px; padding:3px 8px; border-radius:6px; background:rgba(15,23,42,0.90); color:#FDE047; border:1.5px solid #38BDF8; font-size:11px; font-weight:900; box-shadow:0 3px 8px rgba(0,0,0,0.38); white-space:nowrap;">去抢购</span>`;
    }
    return `<span style="display:inline-flex; align-items:center; gap:4px; padding:3px 8px; border-radius:6px; background:linear-gradient(135deg,#EF4444,#DC2626); color:#FFFFFF; border:1.5px solid #FFFFFF; font-size:11px; font-weight:900; box-shadow:0 3px 9px rgba(220,38,38,0.45); white-space:nowrap;">同款在左下角</span>`;
  }

  /* ==================== 1. Visual Font Picker Modal (True Typeface Rendering) ==================== */
  async function openVisualFontPickerModal(initialTarget = "subtitle") {
    const G = window.GuaShop;
    await ensureFontsLoaded();
    const fonts = (G.state.fonts_state && G.state.fonts_state.items) || [];
    const curSubFont = G.state.settings.subtitle_font || "Microsoft YaHei";
    const curTitleFont = G.state.settings.title_font || "ZCOOL QingKe HuangYou";

    function buildFontCards(list, activeFam) {
      return list
        .map((f) => {
          const isSel =
            String(f.family).toLowerCase() === String(activeFam).toLowerCase() ||
            String(f.css_family).toLowerCase() === String(activeFam).toLowerCase();
          const badgeCls = f.source === "bundled" ? "tag-green" : f.source === "custom" ? "tag-amber" : "tag-blue";
          return `
            <div class="font-visual-card ${isSel ? "is-selected" : ""}" data-pick-font="${G.escapeHtml(f.family)}">
              <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
                <strong style="font-size:12px;">${G.escapeHtml(f.label)}</strong>
                <span class="card-tag ${badgeCls}">${G.escapeHtml(f.badge || "字库")}</span>
              </div>
              <div class="font-card-sample" style="font-family:'${G.escapeHtml(f.family)}','${G.escapeHtml(f.css_family || f.family)}','Microsoft YaHei',sans-serif;">
                三档速热 · 立减30元
              </div>
              <div style="font-size:11px; color:var(--ink-muted); font-family:'${G.escapeHtml(f.family)}','Microsoft YaHei',sans-serif;">
                亲测好物闭眼冲 1234567890
              </div>
            </div>`;
        })
        .join("");
    }

    openModal({
      title: "中文字库真迹选择（所见即所得 · 点击即刻生效）",
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:8px 10px; border:1px solid var(--border-hairline); border-radius:8px; background:var(--bg-subtle);">
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            <span class="bar-label">应用位置</span>
            <select class="ctrl-select" id="selFontApplyTarget">
              <option value="subtitle" ${initialTarget === "subtitle" ? "selected" : ""}>底部字幕字体</option>
              <option value="title" ${initialTarget === "title" ? "selected" : ""}>顶部标题花字字体</option>
              <option value="all" ${initialTarget === "all" ? "selected" : ""}>全片统一（顶部标题 + 底部字幕）</option>
            </select>
            <span class="bar-label">共 ${fonts.length} 款可用字体（含 8 款 SIL 开源商用字库 + 本机系统字库）</span>
          </div>
          <button type="button" class="btn btn-xs btn-soft-blue" id="btnImportCustomFont">+ 导入本地字体 (.ttf/.otf)</button>
        </div>
        <div class="font-visual-grid" id="fontCardsMount">
          ${buildFontCards(fonts, initialTarget === "title" ? curTitleFont : curSubFont)}
        </div>
      `,
      footerHtml: `<button type="button" class="btn" data-close-modal="1">关闭</button>`,
      onMount(bodyEl) {
        const selTarget = bodyEl.querySelector("#selFontApplyTarget");
        const mount = bodyEl.querySelector("#fontCardsMount");

        selTarget.addEventListener("change", () => {
          const active = selTarget.value === "title" ? G.state.settings.title_font : G.state.settings.subtitle_font;
          mount.innerHTML = buildFontCards((G.state.fonts_state && G.state.fonts_state.items) || [], active);
        });

        bodyEl.querySelector("#btnImportCustomFont").addEventListener("click", async () => {
          const files = await G.pickFiles({ title: "导入本地中文字体 (.ttf / .otf / .ttc)", kind: "font", multiple: true });
          if (!files.length) return;
          const res = await G.rpc("fonts_import", { paths: files });
          if (res && res.fonts_state) {
            G.state.fonts_state = res.fonts_state;
            await ensureFontsLoaded();
            const active = selTarget.value === "title" ? G.state.settings.title_font : G.state.settings.subtitle_font;
            mount.innerHTML = buildFontCards(res.fonts_state.items || [], active);
            G.toast(`已导入 ${res.fonts_state.imported_count || files.length} 款自定义字体`);
          }
        });

        mount.addEventListener("click", (e) => {
          const card = e.target.closest("[data-pick-font]");
          if (!card) return;
          const fam = card.dataset.pickFont;
          const tgt = selTarget.value;
          const patch = {};
          if (tgt === "subtitle" || tgt === "all") patch.subtitle_font = fam;
          if (tgt === "title" || tgt === "all") patch.title_font = fam;
          G.scheduleSaveSettings(patch);
          G.applySettingsToInputs();
          closeModal();
          G.toast(`已应用字体「${resolveFontLabel(fam)}」`);
        });
      },
    });
  }

  /* ==================== 2. 9:16 Live Canvas Style & Font Studio Modal ==================== */
  async function openPresetsModal() {
    const G = window.GuaShop;
    await ensureFontsLoaded();
    const subPresets = Object.values((G.state.presets && G.state.presets.subtitles) || {});
    const titlePresets = Object.values((G.state.presets && G.state.presets.titles) || {});
    const st = G.state.settings;
    const initSubY = Number(st.subtitle_y_pct || 70);
    const tl = Object.assign(
      { letter_spacing: 1.0, line_gap: 0.055, side_margin: 0.08, center_x: 0.5, top_y: 0.095, subtitle_y: initSubY / 100 },
      st.text_layout || {}
    );
    const activeProd = G.getActiveProduct();
    const heroImg =
      activeProd && activeProd.ref_images && activeProd.ref_images[0]
        ? G.fileToUrl(activeProd.ref_images[0].path || activeProd.ref_images[0].clean_path)
        : "";
    const curSubPresetObj =
      (G.state.presets && G.state.presets.subtitles && G.state.presets.subtitles[st.subtitle_preset || "ecom_yellow"]) ||
      subPresets[0] ||
      {};
    const initCart = Object.assign({ enabled: true, style: "red_3d_arrow", x: 0.06, y: 0.775 }, st.cart_arrow || {});
    const initTitles = Array.isArray(st.titles) ? st.titles : ["", "", ""];

    const categories = ["全部", "高转化种草", "大促促销签", "极简高净值", "数码测评"];

    openModal({
      title: "字库与 9:16 电商花字排版总控（画布直接拖拽 · 抖音/快手防遮挡透视 · 所见即成片）",
      size: "modal-xl",
      bodyHtml: `
        <div class="style-studio-grid">
          <div style="display:flex; flex-direction:column; gap:10px; min-width:0;">
            <!-- Row 1: Category Filter + Section Filter + 1-Click Golden Safe Placement -->
            <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
              <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                <div class="seg-group" id="studioCatBar">
                  ${categories.map((c, idx) => `<button type="button" class="seg-btn ${idx === 0 ? "is-active" : ""}" data-cat="${c === "全部" ? "" : G.escapeHtml(c)}">${G.escapeHtml(c)}</button>`).join("")}
                </div>
                <div class="seg-group" id="studioSecBar">
                  <button type="button" class="seg-btn is-active" data-sec="all">全部花字</button>
                  <button type="button" class="seg-btn" data-sec="sub">字幕 (${subPresets.length})</button>
                  <button type="button" class="seg-btn" data-sec="title">标题 (${titlePresets.length})</button>
                </div>
              </div>
              <button type="button" class="btn btn-xs btn-soft-blue" id="btnStudioGoldenSafe" title="一键将标题与字幕归位到抖音/快手/视频号不遮挡黄金安全区（标题 10% · 字幕 70%）">
                 一键防遮挡归位
              </button>
            </div>

            <!-- Row 2: Live Inline Customizer (Colors, Font Size, 3-Line Title Text, Cart Guide) -->
            <div class="studio-custom-card">
              <div class="studio-custom-row">
                <label class="chk-label" style="font-weight:700; color:#0F172A;">
                  <input type="checkbox" id="chkStudioSubOn" ${st.subtitle_enabled !== false ? "checked" : ""} />
                  <span>底部字幕</span>
                </label>
                <button type="button" class="btn btn-xs btn-soft-blue" id="btnStudioPickSubFont">Aa 字幕字库：${G.escapeHtml(resolveFontLabel(st.subtitle_font || curSubPresetObj.font))}</button>
                <span class="bar-label">字号</span>
                <input type="number" class="ctrl-input num-xs" id="inpStudioSubSize" min="32" max="86" value="${Number(st.subtitle_size || curSubPresetObj.size || 54)}" />
                <label class="color-chip-label" title="字幕主字颜色">
                  <span>字色</span>
                  <input type="color" id="inpStudioSubCol" value="${G.escapeHtml(st.subtitle_color || curSubPresetObj.color || "#FFE63B")}" />
                </label>
                <label class="color-chip-label" title="字幕外描边颜色">
                  <span>描边</span>
                  <input type="color" id="inpStudioOutCol" value="${G.escapeHtml(st.subtitle_outline_color || curSubPresetObj.outline || "#111111")}" />
                </label>
                <label class="color-chip-label" title="数字与促销卖点词放大高亮颜色">
                  <span>重点词</span>
                  <input type="color" id="inpStudioHiCol" value="${G.escapeHtml(st.subtitle_highlight_color || curSubPresetObj.highlight_color || "#FF3B30")}" />
                </label>
                <label class="chk-label" title="自动将数字、价格、秒数、度数等卖点词放大 125% 并变色">
                  <input type="checkbox" id="chkStudioAutoHi" ${st.auto_highlight_keywords !== false ? "checked" : ""} />
                  <span>AI划重点</span>
                </label>
                <input type="text" class="ctrl-input" id="inpStudioSampleSub" style="flex:1; min-width:145px; height:25px; font-size:11.5px;" placeholder="输入试看字幕（如：三档速热 · 领券立减30元）" value="" />
              </div>

              <div class="studio-custom-row" style="padding-top:6px; border-top:1px dashed #E2E8F0;">
                <label class="chk-label" style="font-weight:700; color:#0F172A;">
                  <input type="checkbox" id="chkStudioTitleOn" ${st.titles_enabled !== false ? "checked" : ""} />
                  <span>顶部标题</span>
                </label>
                <button type="button" class="btn btn-xs btn-soft-blue" id="btnStudioPickTitleFont">Aa 标题字库：${G.escapeHtml(resolveFontLabel(st.title_font))}</button>
                <input type="text" class="ctrl-input" id="inpStudioT1" style="width:128px; height:25px; font-size:11.5px;" placeholder="第1行标题(留空用模板)" value="${G.escapeHtml(initTitles[0] || "")}" />
                <input type="text" class="ctrl-input" id="inpStudioT2" style="width:128px; height:25px; font-size:11.5px;" placeholder="第2行主卖点" value="${G.escapeHtml(initTitles[1] || "")}" />
                <input type="text" class="ctrl-input" id="inpStudioT3" style="width:118px; height:25px; font-size:11.5px;" placeholder="第3行副标(选填)" value="${G.escapeHtml(initTitles[2] || "")}" />
                <button type="button" class="btn btn-xs" id="btnStudioTitleFission" title="按当前商品卖点 AI 裂变 8 组防查重标题">AI裂变标题</button>
              </div>

              <div class="studio-custom-row" style="padding-top:6px; border-top:1px dashed #E2E8F0; justify-content:space-between;">
                <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
                  <label class="chk-label" style="font-weight:700; color:#0F172A;">
                    <input type="checkbox" id="chkStudioCartOn" ${initCart.enabled !== false ? "checked" : ""} />
                    <span>口播促单词自动弹左下角挂车引导</span>
                  </label>
                  <select class="ctrl-select" id="selStudioCartStyle" style="height:25px; font-size:11.5px;">
                    <option value="red_3d_arrow" ${(initCart.style || "red_3d_arrow") === "red_3d_arrow" ? "selected" : ""}>立体红白促单标（同款在左下角）</option>
                    <option value="gold_finger" ${initCart.style === "gold_finger" ? "selected" : ""}>暖金高转化标（点小黄车抢）</option>
                    <option value="pill_soft" ${initCart.style === "pill_soft" ? "selected" : ""}>柔和红底胶囊（点击左下角同款）</option>
                    <option value="double_arrow" ${initCart.style === "double_arrow" ? "selected" : ""}>双箭头脉冲标（去抢购）</option>
                  </select>
                </div>
                <span class="bar-label" id="studioSubZoneWarn" style="color:#059669; font-weight:600;">当前字幕位于无遮挡黄金视野区</span>
              </div>

              <!-- 6 Precision Sliders (Bi-directionally synced with direct mouse dragging on 9:16 canvas) -->
              <div style="padding-top:6px; border-top:1px dashed #E2E8F0; display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:6px 12px;">
                <label style="font-size:11.5px; display:flex; flex-direction:column; gap:2px;">
                  <span style="display:flex; justify-content:space-between;"><span>标题高度 Y</span><strong id="outTopY">${Math.round(tl.top_y * 100)}%</strong></span>
                  <input type="range" id="rngStudioTopY" min="6" max="38" step="0.5" value="${(tl.top_y * 100).toFixed(1)}" />
                </label>
                <label style="font-size:11.5px; display:flex; flex-direction:column; gap:2px;">
                  <span style="display:flex; justify-content:space-between;"><span>标题行距</span><strong id="outLineGap">${(tl.line_gap * 100).toFixed(1)}%</strong></span>
                  <input type="range" id="rngStudioLineGap" min="4.0" max="10.5" step="0.2" value="${(tl.line_gap * 100).toFixed(1)}" />
                </label>
                <label style="font-size:11.5px; display:flex; flex-direction:column; gap:2px;">
                  <span style="display:flex; justify-content:space-between;"><span>字幕高度 Y</span><strong id="outSubY">${Math.round(initSubY)}%</strong></span>
                  <input type="range" id="rngStudioSubY" min="45" max="88" step="0.5" value="${initSubY}" />
                </label>
                <label style="font-size:11.5px; display:flex; flex-direction:column; gap:2px;">
                  <span style="display:flex; justify-content:space-between;"><span>水平中心 X</span><strong id="outCenterX">${Math.round(tl.center_x * 100)}%</strong></span>
                  <input type="range" id="rngStudioCenterX" min="25" max="75" step="1" value="${Math.round(tl.center_x * 100)}" />
                </label>
                <label style="font-size:11.5px; display:flex; flex-direction:column; gap:2px;">
                  <span style="display:flex; justify-content:space-between;"><span>字间距</span><strong id="outLetterSp">${tl.letter_spacing}px</strong></span>
                  <input type="range" id="rngStudioLetterSp" min="-1" max="8" step="0.5" value="${tl.letter_spacing}" />
                </label>
                <label style="font-size:11.5px; display:flex; flex-direction:column; gap:2px;">
                  <span style="display:flex; justify-content:space-between;"><span>左右安全边距</span><strong id="outSideMargin">${Math.round(tl.side_margin * 100)}%</strong></span>
                  <input type="range" id="rngStudioMargin" min="5" max="18" step="1" value="${Math.round(tl.side_margin * 100)}" />
                </label>
              </div>
            </div>

            <!-- Subtitle Visual Preset Cards -->
            <div id="studioSubSecWrap">
              <div style="font-size:12.5px; font-weight:700; margin-bottom:6px; color:var(--ink-primary);">一、底部字幕高转化样式库（点击卡片即时套用 · 矢量圆润外描边）</div>
              <div class="preset-visual-grid" id="studioSubPresetsGrid"></div>
            </div>

            <!-- Title Visual Preset Cards -->
            <div id="studioTitleSecWrap">
              <div style="font-size:12.5px; font-weight:700; margin-bottom:6px; color:var(--ink-primary);">二、顶部 1–3 行吸睛标题花字库（点击卡片即时套用预览）</div>
              <div class="preset-visual-grid" id="studioTitlePresetsGrid"></div>
            </div>
          </div>

          <!-- Right Interactive 9:16 Stage with Direct Drag & Douyin/Kuaishou App UI Safe-Zone Overlay -->
          <div style="display:flex; flex-direction:column; align-items:center; gap:7px; position:sticky; top:0;">
            <div style="width:284px; display:flex; align-items:center; justify-content:space-between; gap:4px;">
              <label class="chk-label" style="font-size:11px; font-weight:700; color:#1E293B;" title="仿真显示抖音/快手/视频号右侧点赞图标列、底部账号文案遮挡区与左下角小黄车锚点">
                <input type="checkbox" id="chkStudioShowAppUi" checked />
                <span>抖音/快手遮挡区透视</span>
              </label>
              <div class="seg-group" id="studioBgModeBar">
                <button type="button" class="seg-btn is-active" data-bg="prod" style="height:20px; padding:0 6px; font-size:10.5px;">商品底</button>
                <button type="button" class="seg-btn" data-bg="dark" style="height:20px; padding:0 6px; font-size:10.5px;">暗调</button>
                <button type="button" class="seg-btn" data-bg="light" style="height:20px; padding:0 6px; font-size:10.5px;">亮调</button>
              </div>
            </div>

            <div class="style-studio-stage" id="studioLiveStage">
              <div class="studio-center-snap-line" id="studioCenterSnapLine" hidden></div>
              <div class="style-studio-safe-guide" id="studioSafeGuide"></div>

              <!-- Simulated Douyin / Kuaishou / Channels UI Occlusion Safe Zone -->
              <div class="studio-app-ui-overlay" id="studioAppUiOverlay">
                <div class="studio-app-top-bar">
                  <span>9:41</span>
                  <span>同城 · 关注 · <strong>推荐</strong></span>
                  <span>搜索</span>
                </div>
                <div class="studio-app-right-rail">
                  <div class="studio-app-ico">主页</div>
                  <div><div class="studio-app-ico">赞</div><div style="text-align:center;">2.8w</div></div>
                  <div><div class="studio-app-ico">评</div><div style="text-align:center;">1360</div></div>
                  <div><div class="studio-app-ico">藏</div><div style="text-align:center;">4920</div></div>
                </div>
                <div class="studio-app-bottom-zone">
                  <span class="studio-app-zone-tag">App文案遮挡禁区</span>
                  <div class="studio-app-cart-anchor">
                    <span class="studio-app-cart-badge">购</span>
                    <span>同款热销好物 · 领券立抢</span>
                  </div>
                  <div class="studio-app-acct">@严选好物测评官</div>
                  <div class="studio-app-desc">#冬季好物 #亲测好用 趁活动赶紧冲...</div>
                </div>
              </div>

              <!-- Draggable Layers -->
              <div class="style-studio-layer" id="studioLayerT1" data-drag-role="title" title="按住鼠标直接拖拽调整标题位置"></div>
              <div class="style-studio-layer" id="studioLayerT2" data-drag-role="title" title="按住鼠标直接拖拽调整标题位置"></div>
              <div class="style-studio-layer" id="studioLayerT3" data-drag-role="title" title="按住鼠标直接拖拽调整标题位置"></div>
              <div class="style-studio-layer" id="studioLayerSub" data-drag-role="sub" title="按住鼠标直接拖拽调整字幕位置"></div>
              <div class="style-studio-cart-layer" id="studioLayerCart" data-drag-role="cart" title="按住鼠标拖拽微调左下角挂车引导标位置"></div>
            </div>

            <span class="bar-label" style="text-align:center;">可直接在 9:16 画面上按住拖动标题 / 字幕 / 挂车标</span>
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" id="btnResetSubCustomColors">恢复模板原始配色</button>
        <button type="button" class="btn btn-primary" data-close-modal="1">完成并应用到当前任务</button>
      `,
      onMount(bodyEl, footEl) {
        let activeCat = "";
        let activeSec = "all";
        let bgMode = heroImg ? "prod" : "dark";

        function applyStageBackground() {
          const stageEl = bodyEl.querySelector("#studioLiveStage");
          if (bgMode === "prod" && heroImg) {
            stageEl.style.backgroundImage = `linear-gradient(180deg,rgba(10,15,26,0.44) 0%,rgba(10,15,26,0.16) 45%,rgba(10,15,26,0.62) 100%),url('${heroImg.replace(/'/g, "%27")}')`;
            stageEl.style.backgroundSize = "cover";
            stageEl.style.backgroundPosition = "center";
          } else if (bgMode === "light") {
            stageEl.style.backgroundImage = "linear-gradient(180deg, #E2E8F0 0%, #F8FAFC 48%, #CBD5E1 100%)";
            stageEl.style.backgroundSize = "100% 100%";
          } else {
            stageEl.style.backgroundImage = "radial-gradient(circle at 50% 38%, #334155 0%, #0F172A 70%, #090D16 100%)";
            stageEl.style.backgroundSize = "100% 100%";
          }
        }

        function renderCards() {
          const curSubId = G.state.settings.subtitle_preset || "ecom_yellow";
          const curTitleId = G.state.settings.title_preset || "bold_pain_gold";

          bodyEl.querySelector("#studioSubSecWrap").hidden = activeSec === "title";
          bodyEl.querySelector("#studioTitleSecWrap").hidden = activeSec === "sub";

          const subFiltered = subPresets.filter((p) => !activeCat || p.category === activeCat);
          bodyEl.querySelector("#studioSubPresetsGrid").innerHTML = subFiltered
            .map((p) => {
              const isSel = p.id === curSubId;
              return `
                <div class="preset-visual-card ${isSel ? "is-selected" : ""}" data-pick-sub-preset="${G.escapeHtml(p.id)}">
                  <div class="preset-swatch-box">${renderSubtitlePreviewHtml(p, { _render_px: 16.5, _single_line: true })}</div>
                  <div class="preset-card-meta">
                    <div class="preset-card-meta-info">
                      <strong title="${G.escapeHtml(p.name)}">${G.escapeHtml(p.name)}</strong>
                      <span class="bar-label" title="${G.escapeHtml(resolveFontLabel(p.font))} · 字号${p.size}">${G.escapeHtml(resolveFontLabel(p.font))} · 字号${p.size}</span>
                    </div>
                    <span class="card-tag ${isSel ? "tag-blue" : ""}">${isSel ? "当前使用" : "套用"}</span>
                  </div>
                </div>`;
            })
            .join("");

          const titleFiltered = titlePresets.filter((p) => !activeCat || p.category === activeCat);
          bodyEl.querySelector("#studioTitlePresetsGrid").innerHTML = titleFiltered
            .map((p) => {
              const isSel = p.id === curTitleId;
              return `
                <div class="preset-visual-card ${isSel ? "is-selected" : ""}" data-pick-title-preset="${G.escapeHtml(p.id)}">
                  <div class="preset-swatch-box">${renderTitleSwatchHtml(p)}</div>
                  <div class="preset-card-meta">
                    <div class="preset-card-meta-info">
                      <strong title="${G.escapeHtml(p.name)}">${G.escapeHtml(p.name)}</strong>
                      <span class="bar-label" title="${G.escapeHtml(resolveFontLabel(p.font))}">${G.escapeHtml(resolveFontLabel(p.font))}</span>
                    </div>
                    <span class="card-tag ${isSel ? "tag-blue" : ""}">${isSel ? "当前使用" : "套用"}</span>
                  </div>
                </div>`;
            })
            .join("");
        }

        function refreshLiveStage() {
          const s = G.state.settings;
          const stageScale = 284 / 1080; // exact 1080x1920 -> 284x505 scale ratio
          const topY = Number(bodyEl.querySelector("#rngStudioTopY").value) / 100;
          const lineGap = Number(bodyEl.querySelector("#rngStudioLineGap").value) / 100;
          const subYPct = Number(bodyEl.querySelector("#rngStudioSubY").value);
          const subY = subYPct / 100;
          const cx = Number(bodyEl.querySelector("#rngStudioCenterX").value) / 100;
          const lsp = Number(bodyEl.querySelector("#rngStudioLetterSp").value);
          const marginPct = Number(bodyEl.querySelector("#rngStudioMargin").value);

          bodyEl.querySelector("#outTopY").textContent = Math.round(topY * 100) + "%";
          bodyEl.querySelector("#outLineGap").textContent = (lineGap * 100).toFixed(1) + "%";
          bodyEl.querySelector("#outSubY").textContent = Math.round(subYPct) + "%";
          bodyEl.querySelector("#outCenterX").textContent = Math.round(cx * 100) + "%";
          bodyEl.querySelector("#outLetterSp").textContent = lsp + "px";
          bodyEl.querySelector("#outSideMargin").textContent = marginPct + "%";

          const warnEl = bodyEl.querySelector("#studioSubZoneWarn");
          if (subYPct >= 78) {
            warnEl.textContent = "字幕 Y≥78% 易与抖音底部文案/小黄车重叠，建议点右上「黄金防遮挡归位」调至 72%";
            warnEl.style.color = "#D97706";
          } else {
            warnEl.textContent = "当前字幕位于无遮挡黄金视野区";
            warnEl.style.color = "#059669";
          }

          const guide = bodyEl.querySelector("#studioSafeGuide");
          guide.style.left = marginPct + "%";
          guide.style.right = marginPct + "%";

          const maxSafePct = Math.max(58, 100 - marginPct * 2);
          const maxSafePx = (284 * maxSafePct) / 100;

          // 1. Render 1–3 Top Titles
          const titlesOn = bodyEl.querySelector("#chkStudioTitleOn").checked;
          const tPreset = (G.state.presets.titles && G.state.presets.titles[s.title_preset]) || titlePresets[0] || {};
          const tFont = s.title_font || tPreset.font || "ZCOOL QingKe HuangYou";
          const userTitles = [
            bodyEl.querySelector("#inpStudioT1").value.trim(),
            bodyEl.querySelector("#inpStudioT2").value.trim(),
            bodyEl.querySelector("#inpStudioT3").value.trim(),
          ];
          [1, 2, 3].forEach((idx) => {
            const el = bodyEl.querySelector(`#studioLayerT${idx}`);
            if (!titlesOn) {
              el.hidden = true;
              return;
            }
            const lcfg = tPreset[`line${idx}`] || {};
            const txt = userTitles[idx - 1] || lcfg.sample || "";
            if (!txt) {
              el.hidden = true;
              return;
            }
            el.hidden = false;
            const rawFs = Math.max(11, Math.round((lcfg.size || 58) * stageScale));
            const estW = txt.length * rawFs * 1.04;
            const fitFs = estW > maxSafePx ? Math.max(10, Math.floor((rawFs * maxSafePx) / estW)) : rawFs;
            const bgOp = Number(lcfg.bg_opacity || 0);
            const stkCss = vectorStrokeStyle(lcfg.outline || "#111111", Number(lcfg.outline_width ?? 4.2) * 0.58, bgOp);
            el.style.left = cx * 100 + "%";
            el.style.top = (topY + (idx - 1) * lineGap) * 100 + "%";
            el.style.maxWidth = maxSafePct + "%";
            el.innerHTML = `<span style="font-family:'${G.escapeHtml(tFont)}','Microsoft YaHei',sans-serif; font-size:${fitFs}px; font-weight:800; letter-spacing:${(lsp * stageScale).toFixed(1)}px; color:${G.escapeHtml(lcfg.color || "#FFFFFF")}; ${stkCss} ${bgOp > 0.02 ? `background:${hexToRgba(lcfg.bg || "#DC2626", bgOp)}; padding:2px 8px; border-radius:4px;` : ""} white-space:nowrap; display:inline-block;">${G.escapeHtml(txt)}</span>`;
          });

          // 2. Render Bottom Subtitle (strictly within safe margin, balanced wrap matching overlays.py)
          const subEl = bodyEl.querySelector("#studioLayerSub");
          const subOn = bodyEl.querySelector("#chkStudioSubOn").checked;
          if (!subOn) {
            subEl.hidden = true;
          } else {
            subEl.hidden = false;
            const subPreset = Object.assign(
              {},
              (G.state.presets.subtitles && G.state.presets.subtitles[s.subtitle_preset]) || subPresets[0] || {}
            );
            subPreset.font = s.subtitle_font || subPreset.font || "Microsoft YaHei";
            subPreset.color = s.subtitle_color || subPreset.color || "#FFE63B";
            subPreset.outline = s.subtitle_outline_color || subPreset.outline || "#111111";
            subPreset.highlight_color = s.subtitle_highlight_color || subPreset.highlight_color || "#FF3B30";
            subPreset.highlight_enabled = bodyEl.querySelector("#chkStudioAutoHi").checked;
            const customSample = bodyEl.querySelector("#inpStudioSampleSub").value.trim();
            if (customSample) subPreset.sample = customSample;

            const userSubSize = Number(bodyEl.querySelector("#inpStudioSubSize").value) || subPreset.size || 54;
            let stageSubPx = Math.max(11, Math.round(userSubSize * stageScale));
            const sampleTxt = subPreset.sample || "三档速热 · 领券立减30元";
            const maxChars = Math.max(11, Number(s.subtitle_max_chars || 16));
            const needWrap = sampleTxt.length > maxChars;
            const longestLineLen = needWrap
              ? Math.max(...balancedWrapLines(sampleTxt, maxChars).map((x) => x.length))
              : sampleTxt.length;
            if (longestLineLen * stageSubPx * 1.10 > maxSafePx) {
              stageSubPx = Math.max(10.5, Number(((maxSafePx) / (longestLineLen * 1.10)).toFixed(1)));
            }

            subEl.style.left = cx * 100 + "%";
            subEl.style.top = subY * 100 + "%";
            subEl.style.maxWidth = maxSafePct + "%";
            subEl.style.letterSpacing = (lsp * stageScale).toFixed(1) + "px";
            subEl.innerHTML = renderSubtitlePreviewHtml(subPreset, {
              _render_px: stageSubPx,
              _single_line: !needWrap,
              _max_chars: maxChars,
            });
          }

          // 3. Render Bottom-Left Shopping Cart CTA Guide (pointing cleanly to bottom-left cart anchor!)
          const cartEl = bodyEl.querySelector("#studioLayerCart");
          const cartOn = bodyEl.querySelector("#chkStudioCartOn").checked;
          if (!cartOn) {
            cartEl.hidden = true;
          } else {
            cartEl.hidden = false;
            const ca = Object.assign({ x: 0.05, y: 0.775 }, s.cart_arrow || {});
            const cxCart = Math.max(0.03, Math.min(0.62, Number(ca.x ?? 0.05)));
            // Default old 0.90 in ASS is `\an1` bottom-left anchor; place visual pill right above the yellow cart bar (~77.5%)
            const rawCy = Number(ca.y ?? 0.775);
            const visualTopPct = rawCy > 0.84 ? 77.5 : Math.max(25, Math.min(83, rawCy * 100));
            cartEl.style.left = (cxCart * 100).toFixed(1) + "%";
            cartEl.style.top = visualTopPct.toFixed(1) + "%";
            cartEl.innerHTML = renderCartGuideBadgeHtml(bodyEl.querySelector("#selStudioCartStyle").value);
          }
        }

        function persistSliders() {
          const topY = Number(bodyEl.querySelector("#rngStudioTopY").value) / 100;
          const lineGap = Number(bodyEl.querySelector("#rngStudioLineGap").value) / 100;
          const subYPct = Number(Number(bodyEl.querySelector("#rngStudioSubY").value).toFixed(1));
          const cx = Number(bodyEl.querySelector("#rngStudioCenterX").value) / 100;
          const lsp = Number(bodyEl.querySelector("#rngStudioLetterSp").value);
          const sm = Number(bodyEl.querySelector("#rngStudioMargin").value) / 100;
          G.scheduleSaveSettings({
            subtitle_y_pct: Math.round(subYPct),
            title_y_pct: Math.round(topY * 100),
            text_layout: {
              letter_spacing: lsp,
              line_gap: lineGap,
              side_margin: sm,
              center_x: cx,
              top_y: topY,
              subtitle_y: subYPct / 100,
            },
          });
          G.applySettingsToInputs();
          refreshLiveStage();
        }

        // Direct Mouse Dragging on 9:16 Stage with 50% Magnetic Center Snap Line
        function bindStageDirectDrag() {
          const stageEl = bodyEl.querySelector("#studioLiveStage");
          const snapLine = bodyEl.querySelector("#studioCenterSnapLine");

          stageEl.addEventListener("mousedown", (e) => {
            if (e.button !== 0) return;
            const target = e.target.closest("[data-drag-role]");
            if (!target || target.hidden) return;
            e.preventDefault();

            const role = target.dataset.dragRole;
            const rect = stageEl.getBoundingClientRect();
            const startX = e.clientX;
            const startY = e.clientY;
            const initCx = Number(bodyEl.querySelector("#rngStudioCenterX").value);
            const initTopY = Number(bodyEl.querySelector("#rngStudioTopY").value);
            const initSubY = Number(bodyEl.querySelector("#rngStudioSubY").value);
            const curCa = Object.assign({ enabled: true, style: "red_3d_arrow", x: 0.05, y: 0.765 }, G.state.settings.cart_arrow || {});
            const initCartX = Number(curCa.x ?? 0.05) * 100;
            const initCartY = Number(curCa.y > 0.84 ? 76.5 : (curCa.y ?? 0.765) * 100);

            target.classList.add("is-dragging");

            function onMove(ev) {
              const dxPct = ((ev.clientX - startX) / rect.width) * 100;
              const dyPct = ((ev.clientY - startY) / rect.height) * 100;

              if (role === "title" || role === "sub") {
                let nextCx = Math.max(25, Math.min(75, Math.round(initCx + dxPct)));
                if (Math.abs(nextCx - 50) <= 2.2) {
                  nextCx = 50;
                  snapLine.hidden = false;
                } else {
                  snapLine.hidden = true;
                }
                bodyEl.querySelector("#rngStudioCenterX").value = String(nextCx);

                if (role === "title") {
                  const nextTop = Math.max(6, Math.min(38, Number((initTopY + dyPct).toFixed(1))));
                  bodyEl.querySelector("#rngStudioTopY").value = String(nextTop);
                } else {
                  const nextSub = Math.max(45, Math.min(88, Number((initSubY + dyPct).toFixed(1))));
                  bodyEl.querySelector("#rngStudioSubY").value = String(nextSub);
                }
                persistSliders();
              } else if (role === "cart") {
                const nx = Math.max(3, Math.min(62, initCartX + dxPct)) / 100;
                const ny = Math.max(25, Math.min(83, initCartY + dyPct)) / 100;
                const nextCa = Object.assign({}, G.state.settings.cart_arrow || {}, {
                  enabled: true,
                  style: bodyEl.querySelector("#selStudioCartStyle").value,
                  x: Number(nx.toFixed(3)),
                  y: Number(ny.toFixed(3)),
                });
                G.scheduleSaveSettings({ cart_arrow: nextCa });
                refreshLiveStage();
              }
            }

            function onUp() {
              target.classList.remove("is-dragging");
              snapLine.hidden = true;
              window.removeEventListener("mousemove", onMove);
              window.removeEventListener("mouseup", onUp);
            }

            window.addEventListener("mousemove", onMove);
            window.addEventListener("mouseup", onUp);
          });
        }

        ["#rngStudioTopY", "#rngStudioLineGap", "#rngStudioSubY", "#rngStudioCenterX", "#rngStudioLetterSp", "#rngStudioMargin"].forEach((sel) => {
          bodyEl.querySelector(sel).addEventListener("input", persistSliders);
        });

        bodyEl.querySelector("#btnStudioGoldenSafe").addEventListener("click", () => {
          bodyEl.querySelector("#rngStudioTopY").value = "9.5";
          bodyEl.querySelector("#rngStudioLineGap").value = "5.5";
          bodyEl.querySelector("#rngStudioSubY").value = "70";
          bodyEl.querySelector("#rngStudioCenterX").value = "50";
          bodyEl.querySelector("#rngStudioMargin").value = "8";
          persistSliders();
          G.toast("已归位至抖音/快手黄金无遮挡安全区（标题 10% · 字幕 70%）");
        });

        // Bind customizer controls
        bodyEl.querySelector("#chkStudioSubOn").addEventListener("change", (e) => {
          G.scheduleSaveSettings({ subtitle_enabled: e.target.checked });
          G.applySettingsToInputs();
          refreshLiveStage();
        });
        bodyEl.querySelector("#inpStudioSubSize").addEventListener("input", (e) => {
          const sz = Math.max(32, Math.min(86, Number(e.target.value) || 54));
          G.scheduleSaveSettings({ subtitle_size: sz });
          G.applySettingsToInputs();
          refreshLiveStage();
        });
        bodyEl.querySelector("#inpStudioSubCol").addEventListener("input", (e) => {
          G.scheduleSaveSettings({ subtitle_color: e.target.value });
          G.applySettingsToInputs();
          refreshLiveStage();
        });
        bodyEl.querySelector("#inpStudioOutCol").addEventListener("input", (e) => {
          G.scheduleSaveSettings({ subtitle_outline_color: e.target.value });
          G.applySettingsToInputs();
          refreshLiveStage();
        });
        bodyEl.querySelector("#inpStudioHiCol").addEventListener("input", (e) => {
          G.scheduleSaveSettings({ subtitle_highlight_color: e.target.value });
          G.applySettingsToInputs();
          refreshLiveStage();
        });
        bodyEl.querySelector("#chkStudioAutoHi").addEventListener("change", (e) => {
          G.scheduleSaveSettings({ auto_highlight_keywords: e.target.checked });
          G.applySettingsToInputs();
          refreshLiveStage();
        });
        bodyEl.querySelector("#inpStudioSampleSub").addEventListener("input", refreshLiveStage);

        bodyEl.querySelector("#chkStudioTitleOn").addEventListener("change", (e) => {
          G.scheduleSaveSettings({ titles_enabled: e.target.checked });
          G.applySettingsToInputs();
          refreshLiveStage();
        });
        ["#inpStudioT1", "#inpStudioT2", "#inpStudioT3"].forEach((sel) => {
          bodyEl.querySelector(sel).addEventListener("input", () => {
            const nextT = [
              bodyEl.querySelector("#inpStudioT1").value,
              bodyEl.querySelector("#inpStudioT2").value,
              bodyEl.querySelector("#inpStudioT3").value,
            ];
            G.scheduleSaveSettings({ titles: nextT });
            G.applySettingsToInputs();
            refreshLiveStage();
          });
        });
        bodyEl.querySelector("#btnStudioTitleFission").addEventListener("click", () => openTitleVariantsModal());

        function syncCartSetting() {
          const ca = Object.assign({}, G.state.settings.cart_arrow || {}, {
            enabled: bodyEl.querySelector("#chkStudioCartOn").checked,
            style: bodyEl.querySelector("#selStudioCartStyle").value,
          });
          G.scheduleSaveSettings({ cart_arrow: ca });
          G.applySettingsToInputs();
          refreshLiveStage();
        }
        bodyEl.querySelector("#chkStudioCartOn").addEventListener("change", syncCartSetting);
        bodyEl.querySelector("#selStudioCartStyle").addEventListener("change", syncCartSetting);

        bodyEl.querySelector("#chkStudioShowAppUi").addEventListener("change", (e) => {
          bodyEl.querySelector("#studioAppUiOverlay").hidden = !e.target.checked;
        });

        bodyEl.querySelector("#studioBgModeBar").addEventListener("click", (e) => {
          const b = e.target.closest("[data-bg]");
          if (!b) return;
          bgMode = b.dataset.bg;
          bodyEl.querySelectorAll("#studioBgModeBar .seg-btn").forEach((x) => x.classList.toggle("is-active", x === b));
          applyStageBackground();
        });

        bodyEl.querySelector("#studioCatBar").addEventListener("click", (e) => {
          const btn = e.target.closest("[data-cat]");
          if (!btn) return;
          activeCat = btn.dataset.cat || "";
          bodyEl.querySelectorAll("#studioCatBar .seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
          renderCards();
        });

        bodyEl.querySelector("#studioSecBar").addEventListener("click", (e) => {
          const btn = e.target.closest("[data-sec]");
          if (!btn) return;
          activeSec = btn.dataset.sec || "all";
          bodyEl.querySelectorAll("#studioSecBar .seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
          renderCards();
        });

        bodyEl.querySelector("#studioSubPresetsGrid").addEventListener("click", (e) => {
          const card = e.target.closest("[data-pick-sub-preset]");
          if (!card) return;
          const pid = card.dataset.pickSubPreset;
          const p = G.state.presets.subtitles[pid];
          if (!p) return;
          const nextY = Math.round((Number(p.y) || 0.72) * 100);
          G.scheduleSaveSettings({
            subtitle_enabled: true,
            subtitle_preset: pid,
            subtitle_font: p.font || "Microsoft YaHei",
            subtitle_size: p.size || 54,
            subtitle_y_pct: nextY,
            subtitle_color: "",
            subtitle_outline_color: "",
            subtitle_highlight_color: "",
          });
          bodyEl.querySelector("#chkStudioSubOn").checked = true;
          bodyEl.querySelector("#inpStudioSubSize").value = String(p.size || 54);
          bodyEl.querySelector("#rngStudioSubY").value = String(nextY);
          bodyEl.querySelector("#inpStudioSubCol").value = p.color || "#FFE63B";
          bodyEl.querySelector("#inpStudioOutCol").value = p.outline || "#111111";
          bodyEl.querySelector("#inpStudioHiCol").value = p.highlight_color || "#FF3B30";
          bodyEl.querySelector("#btnStudioPickSubFont").textContent = "Aa 字幕字库：" + resolveFontLabel(p.font);
          G.applySettingsToInputs();
          renderCards();
          refreshLiveStage();
        });

        bodyEl.querySelector("#studioTitlePresetsGrid").addEventListener("click", (e) => {
          const card = e.target.closest("[data-pick-title-preset]");
          if (!card) return;
          const pid = card.dataset.pickTitlePreset;
          const p = G.state.presets.titles[pid];
          if (!p) return;
          G.scheduleSaveSettings({
            title_preset: pid,
            title_font: p.font || "ZCOOL QingKe HuangYou",
            titles_enabled: true,
          });
          bodyEl.querySelector("#chkStudioTitleOn").checked = true;
          bodyEl.querySelector("#btnStudioPickTitleFont").textContent = "Aa 标题字库：" + resolveFontLabel(p.font);
          G.applySettingsToInputs();
          renderCards();
          refreshLiveStage();
        });

        bodyEl.querySelector("#btnStudioPickSubFont").addEventListener("click", () => openVisualFontPickerModal("subtitle"));
        bodyEl.querySelector("#btnStudioPickTitleFont").addEventListener("click", () => openVisualFontPickerModal("title"));

        footEl.querySelector("#btnResetSubCustomColors").addEventListener("click", () => {
          const p =
            (G.state.presets.subtitles && G.state.presets.subtitles[G.state.settings.subtitle_preset]) ||
            subPresets[0] ||
            {};
          G.scheduleSaveSettings({ subtitle_color: "", subtitle_outline_color: "", subtitle_highlight_color: "" });
          bodyEl.querySelector("#inpStudioSubCol").value = p.color || "#FFE63B";
          bodyEl.querySelector("#inpStudioOutCol").value = p.outline || "#111111";
          bodyEl.querySelector("#inpStudioHiCol").value = p.highlight_color || "#FF3B30";
          G.applySettingsToInputs();
          refreshLiveStage();
          G.toast("已恢复当前花字模板原始配色");
        });

        applyStageBackground();
        bindStageDirectDrag();
        renderCards();
        refreshLiveStage();
      },
    });
  }

  /* ==================== 3. Dedicated Product Detail Multi-Angle Images & Selling Points Drawer ==================== */
  async function openProductDetailModal(productId = "") {
    const G = window.GuaShop;
    let prod = G.getActiveProduct();
    if (productId && prod && prod.id !== productId) {
      const selRes = await G.rpc("product_select", { product_id: productId });
      G.applyProductsState(selRes);
      prod = G.getActiveProduct();
    }
    if (!prod) return;

    const angleOptions = ["正面主图", "特点图", "细节图", "规格/背面图", "包装配件图", "背面/内里图", "功能开启态", "材质微距图", "上手比例图", "详情页长图"];

    function renderDetailGrid(p) {
      const refs = p.ref_images || [];
      if (!refs.length) {
        return `<div style="grid-column:1/-1; padding:22px; text-align:center; border:1px dashed #94A3B8; border-radius:8px; color:var(--ink-muted);">暂未上传商品图片，请点击上方「 导入产品图文件夹」或「+ 批量上传细节图」导入本品图片（右键图片可设特点图/细节图）</div>`;
      }
      return refs
        .map(
          (img, idx) => `
          <div class="detail-img-card ${idx === 0 ? "is-hero" : ""}"
               data-img-id="${G.escapeHtml(img.id)}"
               data-prod-img-id="${G.escapeHtml(img.id)}"
               data-prod-id="${G.escapeHtml(p.id || "")}"
               data-img-path="${G.escapeHtml(img.path || img.clean_path || "")}"
               data-img-role="${G.escapeHtml(img.img_role || (idx === 0 ? "hero" : "detail"))}"
               data-img-label="${G.escapeHtml(img.label || "商品图")}"
               title="点击鼠标右键可快速设为：主图 / 特点图 / 细节图 / 规格图">
            <div style="position:relative;">
              <img class="detail-img-thumb" src="${G.escapeHtml(G.fileToUrl(img.path || img.clean_path))}" alt="${G.escapeHtml(img.label || "商品图")}" />
              ${
                idx === 0
                  ? `<span class="card-tag tag-blue" style="position:absolute; left:5px; top:5px;">当前主图</span>`
                  : `<button type="button" class="btn btn-xs" data-set-hero="${G.escapeHtml(img.id)}" style="position:absolute; left:5px; top:5px; height:20px; padding:0 6px; font-size:10px;">设为主图</button>`
              }
              <button type="button" class="icon-btn" data-del-img="${G.escapeHtml(img.id)}" title="删除此图片" style="position:absolute; right:4px; top:4px; background:rgba(15,23,42,0.68); color:#FFF;">×</button>
            </div>
            <div class="detail-img-foot">
              <select class="ctrl-select" data-img-label="${G.escapeHtml(img.id)}" style="height:23px; font-size:11px; padding:0 4px;">
                ${angleOptions.map((opt) => `<option value="${G.escapeHtml(opt)}" ${img.label === opt ? "selected" : ""}>${G.escapeHtml(opt)}</option>`).join("")}
                ${!angleOptions.includes(img.label || "") && img.label ? `<option value="${G.escapeHtml(img.label)}" selected>${G.escapeHtml(img.label)}</option>` : ""}
              </select>
            </div>
          </div>`
        )
        .join("");
    }

    openModal({
      title: `商品多角度细节图与卖点档案 · ${prod.name}`,
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:8px 10px; border:1px solid #DBEAFE; border-radius:8px; background:#EFF6FF;">
          <span style="font-size:12px; color:#1E40AF;"><strong>素材隔离说明：</strong>本商品的图片与 6 槽位视频镜头严格独立存放，同一商品下复制的所有任务自动共用本套细节图与镜头库。</span>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-xs btn-primary" id="btnDetailImportFolder">导入产品图文件夹</button>
            <button type="button" class="btn btn-xs btn-soft-blue" id="btnDetailAddImgs">+ 批量选多张图</button>
            <button type="button" class="btn btn-xs" id="btnDetailOcrImg">传详情长图自动提炼卖点</button>
          </div>
        </div>

        <div>
          <div style="font-size:12px; font-weight:700; margin-bottom:6px;">一、商品主图与多角度细节图（第 1 张为货架封面主图，生 15 宫格与图文自动按角度调用）</div>
          <div class="detail-img-grid" id="detailImgsMount">${renderDetailGrid(prod)}</div>
        </div>

        <div style="border-top:1px solid var(--border-hairline); padding-top:10px; display:flex; flex-direction:column; gap:8px;">
          <div style="font-size:12px; font-weight:700;">二、核心卖点、痛点与促单话术（修改后同商品全部任务实时共享）</div>
          <div class="form-row">
            <span class="form-row-label">商品名称</span>
            <input type="text" class="ctrl-input" id="detProdName" style="flex:1;" value="${G.escapeHtml(prod.name || "")}" />
          </div>
          <div>
            <div class="bar-label" style="margin-bottom:4px;">核心卖点（每行一条，用于排片语义匹配与字幕重点高亮）</div>
            <textarea class="ctrl-textarea" id="detProdPoints" rows="3">${G.escapeHtml((prod.selling_points || []).join("\n"))}</textarea>
          </div>
          <div style="display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:8px;">
            <div class="form-row">
              <span class="form-row-label">目标人群</span>
              <input type="text" class="ctrl-input" id="detProdAud" style="flex:1;" value="${G.escapeHtml(prod.target_audience || "")}" />
            </div>
            <div class="form-row">
              <span class="form-row-label">促单引导</span>
              <input type="text" class="ctrl-input" id="detProdCta" style="flex:1;" value="${G.escapeHtml(prod.cta_offer || "")}" />
            </div>
          </div>
          <div class="form-row">
            <span class="form-row-label">核心痛点</span>
            <input type="text" class="ctrl-input" id="detProdPain" style="flex:1;" value="${G.escapeHtml(prod.pain_points || "")}" />
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnSaveDetailProd">保存商品细节与卖点档案</button>
      `,
      onMount(bodyEl, footEl) {
        const gridEl = bodyEl.querySelector("#detailImgsMount");

        const onImgsChanged = () => {
          if (!gridEl.isConnected) {
            window.removeEventListener("guashop:product-images-changed", onImgsChanged);
            return;
          }
          prod = G.getActiveProduct();
          if (prod) gridEl.innerHTML = renderDetailGrid(prod);
        };
        window.addEventListener("guashop:product-images-changed", onImgsChanged);

        const btnImportFolder = bodyEl.querySelector("#btnDetailImportFolder");
        if (btnImportFolder) {
          btnImportFolder.addEventListener("click", async () => {
            if (window.GuaWizard && typeof window.GuaWizard.importProductFolder === "function") {
              await window.GuaWizard.importProductFolder(false);
            } else {
              const dir = await G.pickFolder({ title: "选择产品图文件夹（自动导入全部主图/特点图/细节图）" });
              if (!dir) return;
              const res = await G.rpc("product_import_folder", { folder_path: dir, product_id: prod.id, create_new: false });
              G.applyProductsState(res);
              onImgsChanged();
            }
          });
        }

        bodyEl.querySelector("#btnDetailAddImgs").addEventListener("click", async () => {
          const files = await G.pickFiles({ title: "批量上传商品多角度细节图（背面/开启态/微距/上手比例）", kind: "image", multiple: true });
          if (!files.length) return;
          const res = await G.rpc("product_add_images", { product_id: prod.id, paths: files, role: "product" });
          G.applyProductsState(res);
          prod = G.getActiveProduct();
          gridEl.innerHTML = renderDetailGrid(prod);
          G.toast(`已补充 ${files.length} 张商品细节图`);
        });

        bodyEl.querySelector("#btnDetailOcrImg").addEventListener("click", async () => {
          const files = await G.pickFiles({ title: "选择商品详情页截图自动提取卖点", kind: "image" });
          if (!files[0]) return;
          const parsed = await G.rpc("product_parse_detail_image", { image_path: files[0], attach_to_product_id: prod.id });
          if (parsed) {
            if (parsed.product) {
              G.applyProductsState(parsed);
              prod = G.getActiveProduct();
              gridEl.innerHTML = renderDetailGrid(prod);
            }
            if (parsed.name && !bodyEl.querySelector("#detProdName").value.trim()) {
              bodyEl.querySelector("#detProdName").value = parsed.name;
            }
            if (Array.isArray(parsed.selling_points) && parsed.selling_points.length) {
              const prev = bodyEl.querySelector("#detProdPoints").value.trim();
              bodyEl.querySelector("#detProdPoints").value = prev ? prev + "\n" + parsed.selling_points.join("\n") : parsed.selling_points.join("\n");
            }
            G.toast("已从详情图提取卖点并加入细节图库");
          }
        });

        gridEl.addEventListener("click", async (e) => {
          const heroBtn = e.target.closest("[data-set-hero]");
          if (heroBtn) {
            const res = await G.rpc("product_set_hero_image", { product_id: prod.id, image_id: heroBtn.dataset.setHero });
            G.applyProductsState(res);
            prod = G.getActiveProduct();
            gridEl.innerHTML = renderDetailGrid(prod);
            G.toast("已切换为商品货架主图");
            return;
          }
          const delBtn = e.target.closest("[data-del-img]");
          if (delBtn) {
            const res = await G.rpc("product_remove_image", { product_id: prod.id, image_id: delBtn.dataset.delImg, role: "product" });
            G.applyProductsState(res);
            prod = G.getActiveProduct();
            gridEl.innerHTML = renderDetailGrid(prod);
            G.toast("已移除该张图片");
          }
        });

        gridEl.addEventListener("change", async (e) => {
          const sel = e.target.closest("[data-img-label]");
          if (!sel) return;
          const res = await G.rpc("product_update_image_label", {
            product_id: prod.id,
            image_id: sel.dataset.imgLabel,
            label: sel.value,
            role: "product",
          });
          G.applyProductsState(res);
          prod = G.getActiveProduct();
        });

        footEl.querySelector("#btnSaveDetailProd").addEventListener("click", async () => {
          const ptsArr = bodyEl.querySelector("#detProdPoints").value.split(/[\n;；]+/).map((s) => s.trim()).filter(Boolean);
          const patch = {
            name: bodyEl.querySelector("#detProdName").value.trim(),
            selling_points: ptsArr,
            target_audience: bodyEl.querySelector("#detProdAud").value.trim(),
            pain_points: bodyEl.querySelector("#detProdPain").value.trim(),
            cta_offer: bodyEl.querySelector("#detProdCta").value.trim(),
          };
          if (!ptsArr.length) patch.detail_summary = "";
          const res = await G.rpc("product_update", { product_id: prod.id, patch });
          G.applyProductsState(res);
          closeModal();
          G.toast("商品细节图与卖点档案已保存");
        });
      },
    });
  }

  /* ==================== 4. AI Multi-Line Title Variants Editor Modal ==================== */
  async function openTitleVariantsModal() {
    const G = window.GuaShop;
    const prod = G.getActiveProduct();
    let variants = Array.isArray(G.state.settings.title_variants) ? G.state.settings.title_variants.slice() : [];
    if (!variants.length) {
      const res = await G.rpc("ai_title_variants", { product_id: prod ? prod.id : "", count: 8 });
      if (res && Array.isArray(res.variants)) variants = res.variants;
    }

    function renderVariantRows(list) {
      return list
        .map((row, idx) => {
          const arr = Array.isArray(row) ? row : [String(row || ""), "", ""];
          return `
            <div style="display:grid; grid-template-columns:34px 1fr 1fr 1fr auto; gap:5px; align-items:center;" data-tv-row="${idx}">
              <span class="bar-label tabular">#${idx + 1}</span>
              <input type="text" class="ctrl-input" data-tv-l="0" value="${G.escapeHtml(arr[0] || "")}" placeholder="第1行痛点标题" />
              <input type="text" class="ctrl-input" data-tv-l="1" value="${G.escapeHtml(arr[1] || "")}" placeholder="第2行高光卖点" />
              <input type="text" class="ctrl-input" data-tv-l="2" value="${G.escapeHtml(arr[2] || "")}" placeholder="第3行副标" />
              <div style="display:flex; gap:4px;">
                <button type="button" class="btn btn-xs btn-soft-blue" data-tv-use="${idx}">设为当前</button>
                <button type="button" class="btn btn-xs btn-danger-ghost" data-tv-del="${idx}">×</button>
              </div>
            </div>`;
        })
        .join("");
    }

    openModal({
      title: `AI 防查重顶部标题轮询池 · ${prod ? prod.name : "当前商品"}`,
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:8px 10px; border:1px solid var(--border-hairline); border-radius:7px; background:var(--bg-subtle);">
          <span style="font-size:12px; color:var(--ink-secondary);">批量导出多条视频时，系统自动按顺序轮询抽用下方不同标题组合，彻底避免同标题查重。</span>
          <div style="display:flex; gap:6px;">
            <button type="button" class="btn btn-xs" id="btnAddBlankTitleVar">+ 新增一组</button>
            <button type="button" class="btn btn-xs btn-soft-blue" id="btnRegenTitleVars">重新 AI 裂变 8 组</button>
          </div>
        </div>
        <div id="titleVariantsMount" style="display:flex; flex-direction:column; gap:6px; max-height:380px; overflow-y:auto;">
          ${renderVariantRows(variants)}
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnSaveTitleVariants">保存轮询标题池</button>
      `,
      onMount(bodyEl, footEl) {
        const mount = bodyEl.querySelector("#titleVariantsMount");

        function collectRows() {
          const out = [];
          mount.querySelectorAll("[data-tv-row]").forEach((r) => {
            const l0 = r.querySelector('[data-tv-l="0"]').value.trim();
            const l1 = r.querySelector('[data-tv-l="1"]').value.trim();
            const l2 = r.querySelector('[data-tv-l="2"]').value.trim();
            if (l0 || l1 || l2) out.push([l0, l1, l2]);
          });
          return out;
        }

        bodyEl.querySelector("#btnAddBlankTitleVar").addEventListener("click", () => {
          variants = collectRows();
          variants.push(["", "", ""]);
          mount.innerHTML = renderVariantRows(variants);
        });

        bodyEl.querySelector("#btnRegenTitleVars").addEventListener("click", async () => {
          const res = await G.rpc("ai_title_variants", { product_id: prod ? prod.id : "", count: 8 });
          if (res && Array.isArray(res.variants)) {
            variants = res.variants;
            mount.innerHTML = renderVariantRows(variants);
            G.toast(`已根据本品卖点重新生成 ${variants.length} 组防重标题`);
          }
        });

        mount.addEventListener("click", (e) => {
          const useBtn = e.target.closest("[data-tv-use]");
          if (useBtn) {
            variants = collectRows();
            const picked = variants[Number(useBtn.dataset.tvUse)] || ["", "", ""];
            G.scheduleSaveSettings({ titles_enabled: true, titles: picked, title_variants: variants });
            G.applySettingsToInputs();
            G.toast("已设为当前画布预览标题");
            return;
          }
          const delBtn = e.target.closest("[data-tv-del]");
          if (delBtn) {
            variants = collectRows();
            variants.splice(Number(delBtn.dataset.tvDel), 1);
            mount.innerHTML = renderVariantRows(variants);
          }
        });

        footEl.querySelector("#btnSaveTitleVariants").addEventListener("click", () => {
          const clean = collectRows();
          const patch = { title_variants: clean, titles_enabled: true };
          if (clean[0]) patch.titles = clean[0];
          G.scheduleSaveSettings(patch);
          G.applySettingsToInputs();
          closeModal();
          G.toast(`已保存 ${clean.length} 组轮询标题`);
        });
      },
    });
  }

  /* ==================== 5. Slot Video Shot Preview & Management Modal ==================== */
  function openSlotShotsModal(slotId = "all") {
    const G = window.GuaShop;
    let prod = G.getActiveProduct();
    if (!prod) return;
    const slotDefs = (G.state.presets && G.state.presets.slots) || [];

    function renderShots(p, filterSlot) {
      const all = p.shots || [];
      const list = filterSlot === "all" ? all : all.filter((s) => s.slot === filterSlot);
      if (!list.length) {
        return `<div style="grid-column:1/-1; padding:26px; text-align:center; color:var(--ink-muted); border:1px dashed var(--border-hairline); border-radius:8px;">该槽位暂无特写视频镜头，点击右上角「+ 导入实拍视频自动拆镜」即可补齐。</div>`;
      }
      return list
        .map(
          (s) => `
          <div style="border:1px solid var(--border-hairline); border-radius:8px; overflow:hidden; background:#FFF; display:flex; flex-direction:column;">
            <video src="${G.escapeHtml(G.fileToUrl(s.path))}" controls preload="metadata" style="width:100%; aspect-ratio:9/16; max-height:210px; background:#0F172A; object-fit:cover;"></video>
            <div style="padding:6px 8px; display:flex; flex-direction:column; gap:5px; font-size:11.5px;">
              <div style="display:flex; justify-content:space-between; align-items:center;">
                <select class="ctrl-select" data-shot-slot="${G.escapeHtml(s.id)}" style="height:23px; font-size:11px;">
                  ${slotDefs.map((sd) => `<option value="${sd.id}" ${s.slot === sd.id ? "selected" : ""}>${G.escapeHtml(sd.label)}</option>`).join("")}
                </select>
                <span class="bar-label tabular">${Number(s.duration || 0).toFixed(1)}s</span>
              </div>
              <div style="display:flex; justify-content:space-between; align-items:center; gap:4px;">
                <span style="color:var(--ink-secondary); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${G.escapeHtml(s.description || "")}</span>
                <button type="button" class="btn btn-xs btn-danger-ghost" data-del-shot-mdl="${G.escapeHtml(s.id)}">删除</button>
              </div>
            </div>
          </div>`
        )
        .join("");
    }

    openModal({
      title: `本品 6 槽位视频镜头预览与管理 · ${prod.name}`,
      size: "modal-lg",
      bodyHtml: `
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px;">
          <div class="seg-group" id="mdlSlotFilter">
            <button type="button" class="seg-btn ${slotId === "all" ? "is-active" : ""}" data-s="all">全部 (${(prod.shots || []).length})</button>
            ${slotDefs.map((sd) => `<button type="button" class="seg-btn ${slotId === sd.id ? "is-active" : ""}" data-s="${sd.id}">${G.escapeHtml(sd.label.split(" ")[1] || sd.label)}</button>`).join("")}
          </div>
          <button type="button" class="btn btn-xs btn-primary" id="btnMdlIngestShots">+ 导入实拍视频自动拆镜</button>
        </div>
        <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(165px, 1fr)); gap:10px; max-height:440px; overflow-y:auto;" id="mdlShotsGrid">
          ${renderShots(prod, slotId)}
        </div>
      `,
      onMount(bodyEl) {
        let curFilter = slotId;
        const grid = bodyEl.querySelector("#mdlShotsGrid");

        bodyEl.querySelector("#mdlSlotFilter").addEventListener("click", (e) => {
          const b = e.target.closest("[data-s]");
          if (!b) return;
          curFilter = b.dataset.s;
          bodyEl.querySelectorAll("#mdlSlotFilter .seg-btn").forEach((x) => x.classList.toggle("is-active", x === b));
          grid.innerHTML = renderShots(G.getActiveProduct(), curFilter);
        });

        bodyEl.querySelector("#btnMdlIngestShots").addEventListener("click", async () => {
          await G.importShotsIntoActiveProduct();
          prod = G.getActiveProduct();
          grid.innerHTML = renderShots(prod, curFilter);
        });

        grid.addEventListener("change", async (e) => {
          const sel = e.target.closest("[data-shot-slot]");
          if (!sel) return;
          const res = await G.rpc("product_update_shot", { product_id: prod.id, shot_id: sel.dataset.shotSlot, slot: sel.value });
          G.applyProductsState(res);
          prod = G.getActiveProduct();
          G.toast("已调整镜头所属营销槽位");
        });

        grid.addEventListener("click", async (e) => {
          const del = e.target.closest("[data-del-shot-mdl]");
          if (!del) return;
          const res = await G.rpc("product_delete_shot", { product_id: prod.id, shot_id: del.dataset.delShotMdl });
          G.applyProductsState(res);
          prod = G.getActiveProduct();
          grid.innerHTML = renderShots(prod, curFilter);
          G.toast("已删除该镜头");
        });
      },
    });
  }

  /* ==================== 6. Model Pool, Voice Clone, MCP, Recovery, Create Product & Compliance ==================== */
  /* ==================== 5b. Unified Model Center & Doubao Account Pool ==================== */
  function renderModelCenterTabsHtml(activeTab) {
    const G = window.GuaShop;
    const dp = (G && G.state && G.state.doubao_pool_state) || {};
    const bal = (G && G.state && G.state.balance_state) || {};
    const dpBadge =
      dp.configured && dp.enabled && dp.total_accounts > 0
        ? ` (${dp.available_accounts || 0}/${dp.total_accounts})`
        : "";
    const balBadge = bal.balance_text ? ` (${G.escapeHtml(bal.balance_text)})` : "";
    const tabs = [
      { id: "doubao", label: `豆包账号池${dpBadge}` },
      { id: "models", label: `模型密钥与余额${balBadge}` },
      { id: "recover", label: "云端视频恢复" },
      { id: "mcp", label: "MCP 接入" },
    ];
    return `
      <div class="mc-tab-strip" role="tablist">
        ${tabs
          .map(
            (t) =>
              `<button type="button" class="mc-tab-btn ${activeTab === t.id ? "is-active" : ""}" data-mc-tab="${t.id}">${t.label}</button>`
          )
          .join("")}
      </div>
    `;
  }

  function bindModelCenterTabs(bodyEl) {
    if (!bodyEl) return;
    bodyEl.querySelectorAll("[data-mc-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const t = btn.getAttribute("data-mc-tab");
        if (t === "doubao") openDoubaoPoolModal();
        else if (t === "models") openModelsModal();
        else if (t === "recover") openRecoverModal();
        else if (t === "mcp") openMcpModal();
      });
    });
  }

  function openModelCenterModal(tab = "doubao") {
    if (tab === "models") return openModelsModal();
    if (tab === "recover") return openRecoverModal();
    if (tab === "mcp") return openMcpModal();
    return openDoubaoPoolModal();
  }

  async function openDoubaoPoolModal() {
    const G = window.GuaShop;
    let dpState = Object.assign(
      {
        configured: false,
        online: false,
        enabled: false,
        takeover_all: true,
        gateway: "https://web.008.chat",
        masked_key: "",
        available_accounts: 0,
        idle_available_accounts: 0,
        total_accounts: 0,
        busy_accounts: 0,
        today_video_count: 0,
        today_image_count: 0,
        accounts: { total: 0, available: 0, idle_available: 0, busy: 0, quota_limited: 0, abnormal: 0, items: [] },
      },
      G.state.doubao_pool_state || {}
    );

    const dpMeta = (G.state.models_state && G.state.models_state.doubao_pool) || {};

    function renderKpiAndTable(st) {
      const accs = st.accounts || {};
      const items = Array.isArray(accs.items) ? accs.items : [];
      const avail = Number(st.available_accounts || 0);
      const idle = Number(st.idle_available_accounts ?? avail);
      const total = Number(st.total_accounts || 0);
      const busy = Number(st.busy_accounts || 0);
      const quota = Number(accs.quota_limited || 0);
      const abn = Number(accs.abnormal || 0);
      const vidCnt = Number(st.today_video_count || 0);
      const imgCnt = Number(st.today_image_count || 0);

      let statusBanner = "";
      if (!st.configured) {
        statusBanner = `
          <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; padding:9px 12px; border-radius:7px; border:1px solid #BFDBFE; background:#EFF6FF; color:#1E3A8A; font-size:12px;">
            <div style="flex:1; min-width:260px; line-height:1.5;">
              填入 1 个豆包账号池密钥（<code>sk-u...</code>），即可一键接通<strong>对话识图 + Seedream 2K无水印生图 + Seedance 2.0无水印视频</strong>（支持多线程多号并发与实时余量查看；开通咨询微信：<strong>Jack775555</strong>）。
            </div>
            <button type="button" class="btn btn-xs btn-primary" data-open-dp-web="1">前往豆包账号池获取密钥 (web.008.chat)</button>
          </div>`;
      } else if (st.error || !st.online) {
        statusBanner = `
          <div style="padding:8px 11px; border-radius:7px; border:1px solid #FECACA; background:#FEF2F2; color:#991B1B; font-size:12px;">
            已保存密钥（${G.escapeHtml(st.masked_key || "****")}），但刷新网关状态异常：${G.escapeHtml(st.error || "连接超时")}
          </div>`;
      } else {
        const scopeLbl = st.scope === "global_pool" ? "全站总池密钥" : "个人账号池密钥";
        const keyLbl = st.key_name ? `（${G.escapeHtml(st.key_name)}）` : "";
        statusBanner = `
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; padding:8px 11px; border-radius:7px; border:1px solid #BBF7D0; background:#F0FDF4; color:#166534; font-size:12px;">
            <span>已连通 <strong>${G.escapeHtml(st.gateway || "https://web.008.chat")}</strong> · ${scopeLbl}${keyLbl} · ${st.enabled ? "三通道优先接管中" : "当前已暂停接管"}</span>
            <span class="tabular">密钥：${G.escapeHtml(st.masked_key || "****")}</span>
          </div>`;
      }

      const rowsHtml = !items.length
        ? `<tr><td colspan="6" style="text-align:center; padding:18px; color:var(--ink-muted);">${st.configured ? "当前密钥作用域下暂无单号明细（或点击右上「刷新实时余量」获取）" : "填入密钥并点击「保存并一键接入」后即可查看全部可用账号明细"}</td></tr>`
        : items
            .map((it) => {
              let tagCls = "tag-amber";
              if (it.available && !it.busy) tagCls = "tag-green";
              else if (it.available && it.busy) tagCls = "tag-blue";
              const siteTxt = it.site === "dola" ? "Dola" : "豆包";
              return `
                <tr>
                  <td><strong>${G.escapeHtml(it.name || "-")}</strong></td>
                  <td><span class="card-tag">${G.escapeHtml(siteTxt)}</span></td>
                  <td><span class="card-tag ${tagCls}">${G.escapeHtml(it.status_label || (it.available ? "可用" : "不可用"))}</span></td>
                  <td>${it.has_proxy ? `<span style="color:var(--accent-green-ink);font-weight:600;">已绑代理</span>` : `<span style="color:var(--ink-muted);">未绑代理</span>`}</td>
                  <td class="tabular">${Number(it.used_today || 0)} 次</td>
                  <td>${it.no_watermark !== false ? `<span class="card-tag tag-green">无水印</span>` : `<span class="card-tag">常规</span>`}</td>
                </tr>`;
            })
            .join("");

      return `
        ${statusBanner}
        <div class="dp-kpi-grid">
          <div class="dp-kpi-card ${avail > 0 ? "is-highlight" : ""}">
            <span class="dp-kpi-label">剩余可用账号</span>
            <span class="dp-kpi-val">${avail} <small style="font-size:13px;font-weight:600;color:var(--ink-muted);">/ ${total} 个</small></span>
            <span class="dp-kpi-sub">当前空闲可秒派：${idle} 个</span>
          </div>
          <div class="dp-kpi-card">
            <span class="dp-kpi-label">生成中 / 限额状态</span>
            <span class="dp-kpi-val">${busy} <small style="font-size:13px;font-weight:600;color:var(--ink-muted);">忙碌</small></span>
            <span class="dp-kpi-sub">今日限额 ${quota} · 需恢复 ${abn}</span>
          </div>
          <div class="dp-kpi-card">
            <span class="dp-kpi-label">今日已生成视频</span>
            <span class="dp-kpi-val">${vidCnt} <small style="font-size:13px;font-weight:600;color:var(--ink-muted);">条</small></span>
            <span class="dp-kpi-sub">Seedance 2.0 无水印直连</span>
          </div>
          <div class="dp-kpi-card">
            <span class="dp-kpi-label">今日已生成图片</span>
            <span class="dp-kpi-val">${imgCnt} <small style="font-size:13px;font-weight:600;color:var(--ink-muted);">张</small></span>
            <span class="dp-kpi-sub">Seedream 2K 无水印原图</span>
          </div>
        </div>

        <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-top:2px;">
          <strong style="font-size:12.5px; color:var(--ink-primary);">当前密钥下账号池实时状态明细（共 ${items.length} 个号 · 已脱敏）</strong>
          <button type="button" class="btn btn-xs btn-soft-blue" id="btnDpRefreshStats">刷新可用账号数</button>
        </div>
        <div class="dp-acc-scroll">
          <table class="slot-table" style="margin:0;">
            <thead>
              <tr><th>账号名称</th><th>站点</th><th>当前状态</th><th>代理保护</th><th>今日已用</th><th>画质</th></tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>`;
    }

    openModal({
      title: "模型配置中心 · 豆包账号池与多通道密钥管理",
      size: "modal-lg",
      bodyHtml: `
        ${renderModelCenterTabsHtml("doubao")}
        <div style="display:flex; flex-direction:column; gap:9px; padding:10px 12px; border-radius:8px; border:1px solid var(--border-hairline); background:#FFFFFF;">
          <div class="form-row" style="margin:0;">
            <span class="form-row-label" style="font-weight:700; color:var(--ink-primary);">账号池密钥</span>
            <div class="form-row-right" style="gap:6px;">
              <input
                type="password"
                class="ctrl-input"
                id="inpDpApiKey"
                style="flex:1;"
                placeholder="${dpState.configured ? "已加密保存（" + G.escapeHtml(dpState.masked_key || "****") + "），留空可保持原密钥更新设置，或粘贴新密钥替换" : "粘贴 sk-u... 个人池密钥 或 sk-adm-... 总后台全局密钥"}"
              />
              <button type="button" class="btn btn-xs" id="btnDpPasteKey">粘贴密钥</button>
              <button type="button" class="btn btn-xs btn-soft-blue" id="btnDpOpenPoolWeb" data-open-dp-web="1" title="在系统浏览器打开豆包账号池 https://web.008.chat 获取或管理密钥">打开豆包账号池官网</button>
              <button type="button" class="btn btn-primary" id="btnDpSaveConnect">保存并一键接入三通道</button>
            </div>
          </div>

          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px;">
            <label class="chk-label" style="white-space:normal; align-items:flex-start; line-height:1.45;">
              <input type="checkbox" id="chkDpTakeoverAll" style="margin-top:2px;" ${dpState.takeover_all !== false ? "checked" : ""} />
              <span><strong>一键默认接管三通道</strong>（对话识图、Seedream 2K生图、Seedance 2.0无水印视频均默认优先走豆包账号池；仍可在下拉框随时切回 Codex / WeNew）</span>
            </label>
          </div>

          <details class="dp-adv-details">
            <summary>高级设置：网关地址与三通道默认模型（默认已锁定线上 https://web.008.chat）</summary>
            <div style="display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:8px; padding-top:8px;">
              <div class="form-row" style="grid-column:1/-1; margin:0;">
                <span class="form-row-label">网关地址</span>
                <div class="form-row-right" style="gap:5px;">
                  <input type="text" class="ctrl-input" id="inpDpGateway" style="flex:1;" value="${G.escapeHtml(dpState.gateway || dpMeta.gateway || "https://web.008.chat")}" />
                  <button type="button" class="btn btn-xs" data-dp-gw="https://web.008.chat">线上 https://web.008.chat</button>
                  <button type="button" class="btn btn-xs" data-dp-gw="http://127.0.0.1:8000">本机 127.0.0.1:8000</button>
                </div>
              </div>
              <div class="form-row" style="margin:0;">
                <span class="form-row-label">对话/识图</span>
                <input type="text" class="ctrl-input" id="inpDpChatModel" style="flex:1;" value="${G.escapeHtml(dpMeta.chat_model || "doubao-seed-2-1-lite-260915")}" />
              </div>
              <div class="form-row" style="margin:0;">
                <span class="form-row-label">2K 生图</span>
                <input type="text" class="ctrl-input" id="inpDpImageModel" style="flex:1;" value="${G.escapeHtml(dpMeta.image_model || "doubao-seedream-5-0-flash-260915")}" />
              </div>
              <div class="form-row" style="grid-column:1/-1; margin:0;">
                <span class="form-row-label">无水印视频</span>
                <select class="ctrl-select" id="selDpVideoModel" style="flex:1;">
                  <option value="doubao-seedance-2.0-fast" ${(dpMeta.video_model || "doubao-seedance-2.0-fast") === "doubao-seedance-2.0-fast" ? "selected" : ""}>doubao-seedance-2.0-fast（推荐 · 普通豆包号免会员 4~15s 无水印）</option>
                  <option value="doubao-seedance-2.0-mini" ${dpMeta.video_model === "doubao-seedance-2.0-mini" ? "selected" : ""}>doubao-seedance-2.0-mini（极速轻量 · 普通号免会员 4~15s）</option>
                  <option value="doubao-seedance-2.0" ${dpMeta.video_model === "doubao-seedance-2.0" ? "selected" : ""}>doubao-seedance-2.0（标准会员版 4~15s）</option>
                  <option value="doubao-seedance-2.5" ${dpMeta.video_model === "doubao-seedance-2.5" ? "selected" : ""}>doubao-seedance-2.5（长时长会员版 4~30s）</option>
                </select>
              </div>
            </div>
          </details>
        </div>

        <div id="dpLiveMonitorHost" style="display:flex; flex-direction:column; gap:9px;">
          ${renderKpiAndTable(dpState)}
        </div>
      `,
      footerHtml: `
        <div style="display:flex; justify-content:space-between; width:100%; align-items:center; gap:8px;">
          <div style="display:flex; gap:6px;">
            <button type="button" class="btn btn-xs btn-danger-ghost" id="btnDpClearKey" ${dpState.configured ? "" : "hidden"}>清除密钥并解除绑定</button>
          </div>
          <button type="button" class="btn" data-close-modal="1">关闭窗口</button>
        </div>
      `,
      onMount(bodyEl, footEl) {
        bindModelCenterTabs(bodyEl);
        function syncModalUi(nextSt) {
          dpState = Object.assign(dpState, nextSt || {});
          G.state.doubao_pool_state = dpState;
          if (nextSt && nextSt.models_state) {
            G.state.models_state = nextSt.models_state;
            G.populatePresetsAndVoices();
          }
          bodyEl.querySelector("#dpLiveMonitorHost").innerHTML = renderKpiAndTable(dpState);
          const clrBtn = footEl.querySelector("#btnDpClearKey");
          if (clrBtn) clrBtn.hidden = !dpState.configured;
          bindRefreshBtn();
          G.renderTopStatusPills();
          if (window.GuaWizard && typeof window.GuaWizard.syncAllFromAppState === "function") {
            window.GuaWizard.syncAllFromAppState();
          }
          if (window.GuaCloneV2 && typeof window.GuaCloneV2.syncFromAppState === "function") {
            window.GuaCloneV2.syncFromAppState();
          }
        }

        async function doRefresh(silent = false) {
          if (!dpState.configured && !bodyEl.querySelector("#inpDpApiKey").value.trim()) return;
          try {
            const st = await G.rpc("doubao_pool_status", { refresh: true, include_accounts: true }, { silent });
            if (st && typeof st === "object") {
              syncModalUi(st);
              if (!silent) {
                G.toast(`已刷新：当前剩余可用账号 ${st.available_accounts || 0}/${st.total_accounts || 0} 个`);
              }
            }
          } catch (err) {
            if (!silent) G.toast(String((err && err.message) || err), true);
          }
        }

        function bindOpenPoolWebBtns() {
          bodyEl.querySelectorAll("[data-open-dp-web]").forEach((btn) => {
            if (btn.__dpWebBound) return;
            btn.__dpWebBound = true;
            btn.addEventListener("click", async () => {
              const rawGw = (bodyEl.querySelector("#inpDpGateway")?.value || "https://web.008.chat").trim();
              const targetUrl = /^https?:\/\//i.test(rawGw) ? rawGw.replace(/\/v1\/?$/i, "") : "https://web.008.chat";
              try {
                await G.rpc("open_external_url", { url: targetUrl }, { silent: true });
              } catch (_e) {
                window.open(targetUrl, "_blank", "noopener,noreferrer");
              }
            });
          });
        }

        function bindRefreshBtn() {
          const rBtn = bodyEl.querySelector("#btnDpRefreshStats");
          if (rBtn) rBtn.addEventListener("click", () => doRefresh(false));
          bindOpenPoolWebBtns();
        }
        bindRefreshBtn();

        bodyEl.querySelectorAll("[data-dp-gw]").forEach((b) => {
          b.addEventListener("click", () => {
            bodyEl.querySelector("#inpDpGateway").value = b.getAttribute("data-dp-gw") || "https://web.008.chat";
          });
        });

        bodyEl.querySelector("#btnDpPasteKey").addEventListener("click", async () => {
          try {
            const txt = await navigator.clipboard.readText();
            if (txt && txt.trim()) {
              bodyEl.querySelector("#inpDpApiKey").value = txt.trim();
              G.toast("已粘贴密钥，点击右侧「保存并一键接入三通道」即可生效");
            }
          } catch (_e) {
            G.toast("请直接在输入框按 Ctrl+V 粘贴密钥");
          }
        });

        bodyEl.querySelector("#btnDpSaveConnect").addEventListener("click", async () => {
          const keyVal = bodyEl.querySelector("#inpDpApiKey").value.trim();
          const gwVal = bodyEl.querySelector("#inpDpGateway").value.trim() || "https://web.008.chat";
          const takeover = Boolean(bodyEl.querySelector("#chkDpTakeoverAll").checked);
          const chatMod = bodyEl.querySelector("#inpDpChatModel").value.trim();
          const imgMod = bodyEl.querySelector("#inpDpImageModel").value.trim();
          const vidMod = bodyEl.querySelector("#selDpVideoModel").value;

          const saveBtn = bodyEl.querySelector("#btnDpSaveConnect");
          saveBtn.disabled = true;
          saveBtn.textContent = "正在校验密钥与账号池...";
          try {
            const res = await G.rpc("doubao_pool_save", {
              api_key: keyVal,
              gateway: gwVal,
              takeover_all: takeover,
              chat_model: chatMod,
              image_model: imgMod,
              video_model: vidMod,
              verify_online: true,
            });
            bodyEl.querySelector("#inpDpApiKey").value = "";
            bodyEl.querySelector("#inpDpApiKey").placeholder = `已加密保存（${res.masked_key || "****"}），留空可保持原密钥`;
            syncModalUi(res);
            G.toast(`豆包账号池三通道接入成功！当前可用账号 ${res.available_accounts || 0}/${res.total_accounts || 0} 个`);
          } finally {
            saveBtn.disabled = false;
            saveBtn.textContent = "保存并一键接入三通道";
          }
        });

        footEl.querySelector("#btnDpClearKey").addEventListener("click", async () => {
          const res = await G.rpc("doubao_pool_disconnect", { clear_key: true });
          bodyEl.querySelector("#inpDpApiKey").value = "";
          bodyEl.querySelector("#inpDpApiKey").placeholder = "粘贴 sk-u... 个人池密钥 或 sk-adm-... 总后台全局密钥";
          syncModalUi(res);
          G.toast("已清除豆包账号池密钥并恢复原有默认通道");
        });

        // Auto-refresh live pool numbers immediately on modal open when configured
        if (dpState.configured) {
          doRefresh(true);
        }
      },
    });
  }

  async function openModelsModal(opts) {
    const G = window.GuaShop;
    const initKind = opts && typeof opts === "object" && typeof opts.defaultKind === "string" ? opts.defaultKind : "";
    let profiles = (G.state.models_state && G.state.models_state.profiles) || [];
    let presets = (G.state.models_state && G.state.models_state.presets) || [];
    try {
      const res = await G.rpc("models_list", {}, { silent: true });
      if (res && Array.isArray(res.profiles)) {
        profiles = res.profiles;
        presets = res.presets || presets;
        G.state.models_state = res;
      } else if (Array.isArray(res)) {
        profiles = res;
        G.state.models_state = { profiles, presets };
      }
    } catch (_e) {
      /* cached */
    }

    function renderRows(list) {
      if (!list.length) {
        return `<tr><td colspan="6" style="text-align:center; padding:16px; color:var(--ink-muted);">暂未配置云端模型密钥，可点击右上「一键同步本机已有模型密钥」或选择下方预设快速添加</td></tr>`;
      }
      return list
        .map((p) => {
          let kindBadge = `<span class="card-tag">${G.escapeHtml(p.kind || "video")}</span>`;
          if (p.kind === "upscale") {
            kindBadge = `<span class="card-tag tag-blue">视频超分 API</span>`;
          } else if (p.kind === "motion") {
            kindBadge = `<span class="card-tag tag-blue">动作驱动 API</span>`;
          } else if (p.kind === "text" && p.vision_capable) {
            kindBadge = `<span class="card-tag tag-green">多模态视觉+文字</span>`;
          } else if (p.kind === "text") {
            kindBadge = `<span class="card-tag">文字文案改写</span>`;
          } else if (p.kind === "video") {
            kindBadge = `<span class="card-tag">视频生成</span>`;
          } else if (p.kind === "image") {
            kindBadge = `<span class="card-tag">云端生图</span>`;
          }
          return `
        <tr>
          <td>${kindBadge}</td>
          <td><strong>${G.escapeHtml(p.name || p.id)}</strong></td>
          <td>${G.escapeHtml(p.protocol || p.provider || "chat")}</td>
          <td class="tabular">${G.escapeHtml(p.model || "-")}</td>
          <td><span class="card-tag ${p.has_key ? "tag-green" : "tag-amber"}">${p.has_key ? "已配密钥" : "待填密钥"}</span></td>
          <td style="text-align:right; white-space:nowrap;">
            <button type="button" class="btn btn-xs" data-test-model="${G.escapeHtml(p.id)}">测试</button>
            <button type="button" class="btn btn-xs" data-edit-model="${G.escapeHtml(p.id)}">编辑</button>
            <button type="button" class="btn btn-xs btn-danger-ghost" data-del-model="${G.escapeHtml(p.id)}">删除</button>
          </td>
        </tr>`;
        })
        .join("");
    }

    openModal({
      title: "模型配置中心 · 视频 / 生图 / 语言模型密钥与余额",
      size: "modal-lg",
      bodyHtml: `
        ${renderModelCenterTabsHtml("models")}
        <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:8px 10px; border:1px solid var(--border-hairline); border-radius:7px; background:var(--bg-subtle);">
          <span style="font-size:12px; color:var(--ink-secondary);">支持接入通义千问 VL / DeepSeek 多模态与改写、WeNew / Seedance 视频、1080p 视频超分及跳舞动作驱动 API</span>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-xs" id="btnCheckBalanceNow">查询 WeNew 余额</button>
            <button type="button" class="btn btn-xs" id="btnSyncPeerModels">一键同步本机已有模型密钥</button>
          </div>
        </div>
        <table class="slot-table">
          <thead><tr><th>用途</th><th>账号名称</th><th>协议</th><th>模型标识</th><th>密钥状态</th><th style="text-align:right;">操作</th></tr></thead>
          <tbody id="modelsTableBody">${renderRows(profiles)}</tbody>
        </table>
        <div style="border-top:1px solid var(--border-hairline); padding-top:10px; display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:8px;">
          <div class="form-row" style="grid-column:1/-1;">
            <span class="form-row-label">快捷预设</span>
            <select class="ctrl-select" id="mdlPresetQuick" style="flex:1;">
              <option value="">-- 选择常用官方通道自动填入地址与模型名 --</option>
              ${presets.map((pr, idx) => `<option value="${idx}">[${G.escapeHtml(pr.kind)}] ${G.escapeHtml(pr.name)} (${G.escapeHtml(pr.model)})</option>`).join("")}
            </select>
          </div>
          <div class="form-row">
            <span class="form-row-label">模型类型</span>
            <select class="ctrl-select" id="mdlKind" style="flex:1;">
              <option value="video">视频生成 (H3 / Seedance)</option>
              <option value="text">文字改写 / 多模态视觉 (千问VL / DeepSeek)</option>
              <option value="image">云端生图模型</option>
              <option value="motion">动作驱动 API (Wan2.2跳舞 / 可灵动作控制)</option>
              <option value="upscale">外接视频超分 API (768p / 1080p)</option>
            </select>
          </div>
          <div class="form-row">
            <span class="form-row-label">配置名称</span>
            <input type="text" class="ctrl-input" id="mdlName" style="flex:1;" placeholder="如：WeNew 主力 H3 账号" />
          </div>
          <div class="form-row">
            <span class="form-row-label">接口地址</span>
            <input type="text" class="ctrl-input" id="mdlBaseUrl" style="flex:1;" placeholder="如 https://sraiapi.com/v1 或 https://api.openai.com/v1" />
          </div>
          <div class="form-row">
            <span class="form-row-label">模型名称</span>
            <input type="text" class="ctrl-input" id="mdlModelId" style="flex:1;" placeholder="如 gemini-2.5-flash-image / gpt-image-1 / deepseek-chat" />
          </div>
          <input type="hidden" id="mdlProtocol" value="" />
          <input type="hidden" id="mdlPresetId" value="" />
          <input type="hidden" id="mdlVisionFlag" value="" />
          <div class="form-row" style="grid-column:1/-1;">
            <span class="form-row-label">API 密钥</span>
            <input type="password" class="ctrl-input" id="mdlApiKey" style="flex:1;" placeholder="sk-... (Windows DPAPI 加密保存，绝不明文落盘)" />
          </div>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">关闭</button>
        <button type="button" class="btn btn-primary" id="btnSaveModelProfile">保存模型账号</button>
      `,
      onMount(bodyEl, footEl) {
        bindModelCenterTabs(bodyEl);
        if (initKind && bodyEl.querySelector("#mdlKind")) {
          bodyEl.querySelector("#mdlKind").value = initKind;
        }
        let editingExistingId = "";
        bodyEl.querySelector("#mdlPresetQuick").addEventListener("change", (e) => {
          const idx = e.target.value;
          if (idx === "" || !presets[Number(idx)]) return;
          const pr = presets[Number(idx)];
          editingExistingId = "";
          bodyEl.querySelector("#mdlKind").value = pr.kind || "video";
          bodyEl.querySelector("#mdlName").value = pr.name || "";
          bodyEl.querySelector("#mdlBaseUrl").value = pr.base || "";
          bodyEl.querySelector("#mdlModelId").value = pr.model || "";
          bodyEl.querySelector("#mdlProtocol").value = pr.protocol || "";
          bodyEl.querySelector("#mdlPresetId").value = pr.id || "";
          bodyEl.querySelector("#mdlVisionFlag").value = pr.vision === true ? "1" : pr.vision === false ? "0" : "";
        });

        bodyEl.querySelector("#mdlKind").addEventListener("change", () => {
          bodyEl.querySelector("#mdlProtocol").value = "";
          if (!editingExistingId) {
            bodyEl.querySelector("#mdlPresetId").value = "";
          }
          bodyEl.querySelector("#mdlVisionFlag").value = "";
        });

        const clearPresetOverrideOnCustomEdit = () => {
          bodyEl.querySelector("#mdlProtocol").value = "";
          if (!editingExistingId) {
            bodyEl.querySelector("#mdlPresetId").value = "";
          }
        };
        bodyEl.querySelector("#mdlBaseUrl").addEventListener("input", clearPresetOverrideOnCustomEdit);
        bodyEl.querySelector("#mdlModelId").addEventListener("input", clearPresetOverrideOnCustomEdit);

        const jumpDpBtn = bodyEl.querySelector("#btnJumpDoubaoPool");
        if (jumpDpBtn) jumpDpBtn.addEventListener("click", () => openDoubaoPoolModal());

        bodyEl.querySelector("#btnCheckBalanceNow").addEventListener("click", async () => {
          const bal = await G.rpc("check_balance", {});
          if (bal && typeof bal === "object") {
            G.state.balance_state = bal;
            G.renderTopStatusPills();
            G.toast(bal.balance_text ? `当前余额：${bal.balance_text}` : bal.message || "已完成账号连通性检测");
          }
        });

        bodyEl.querySelector("#btnSyncPeerModels").addEventListener("click", async () => {
          const res = await G.rpc("models_sync_peer", {});
          const next = (res && res.profiles) || profiles;
          profiles = next;
          G.state.models_state = Object.assign({}, G.state.models_state, res);
          if (res && res.balance_state) G.state.balance_state = res.balance_state;
          bodyEl.querySelector("#modelsTableBody").innerHTML = renderRows(next);
          G.populatePresetsAndVoices();
          G.renderTopStatusPills();
          if (window.GuaCloneV2 && typeof window.GuaCloneV2.syncFromAppState === "function") {
            window.GuaCloneV2.syncFromAppState();
          }
          G.toast(`本机密钥核查同步完成（当前共 ${next.length} 个账号配置）`);
        });

        bodyEl.querySelector("#modelsTableBody").addEventListener("click", async (e) => {
          const testBtn = e.target.closest("[data-test-model]");
          if (testBtn) {
            const pidTest = testBtn.dataset.testModel;
            const origTxt = testBtn.textContent;
            testBtn.disabled = true;
            testBtn.textContent = "测试中...";
            try {
              const tRes = await G.rpc("models_test", { profile_id: pidTest });
              G.toast((tRes && tRes.message) || "模型接口测试通过");
            } catch (_err) {
              /* rpc surfaces toast */
            } finally {
              testBtn.disabled = false;
              testBtn.textContent = origTxt;
            }
            return;
          }
          const editBtn = e.target.closest("[data-edit-model]");
          if (editBtn) {
            const hit = profiles.find((p) => p && p.id === editBtn.dataset.editModel);
            if (hit) {
              editingExistingId = String(hit.id || "");
              bodyEl.querySelector("#mdlKind").value = hit.kind || "image";
              bodyEl.querySelector("#mdlName").value = hit.name || "";
              bodyEl.querySelector("#mdlBaseUrl").value = hit.base || "";
              bodyEl.querySelector("#mdlModelId").value = hit.model || "";
              bodyEl.querySelector("#mdlProtocol").value = hit.protocol || "";
              bodyEl.querySelector("#mdlPresetId").value = editingExistingId;
              bodyEl.querySelector("#mdlVisionFlag").value = hit.vision === true ? "1" : hit.vision === false ? "0" : "";
              bodyEl.querySelector("#mdlApiKey").value = "";
              bodyEl.querySelector("#mdlApiKey").placeholder = hit.has_key
                ? "留空保留原密钥；若更换接口地址请重新粘贴 API Key"
                : "sk-... (Windows DPAPI 加密保存，绝不明文落盘)";
              bodyEl.querySelector("#mdlBaseUrl").focus();
              G.toast(`已载入「${hit.name || hit.id}」，可直接修改地址或模型名后点击保存`);
            }
            return;
          }
          const del = e.target.closest("[data-del-model]");
          if (!del) return;
          const res = await G.rpc("models_delete", { profile_id: del.dataset.delModel });
          const next = (res && res.profiles) || profiles.filter((p) => p.id !== del.dataset.delModel);
          profiles = next;
          G.state.models_state = Object.assign({}, G.state.models_state, res);
          bodyEl.querySelector("#modelsTableBody").innerHTML = renderRows(next);
          G.populatePresetsAndVoices();
          if (window.GuaCloneV2 && typeof window.GuaCloneV2.syncFromAppState === "function") {
            window.GuaCloneV2.syncFromAppState();
          }
          G.toast("已删除该模型配置");
        });

        footEl.querySelector("#btnSaveModelProfile").addEventListener("click", async () => {
          const apiKey = bodyEl.querySelector("#mdlApiKey").value.trim();
          const presetId = bodyEl.querySelector("#mdlPresetId").value.trim();
          const visRaw = bodyEl.querySelector("#mdlVisionFlag").value;
          const profile = {
            kind: bodyEl.querySelector("#mdlKind").value,
            protocol: bodyEl.querySelector("#mdlProtocol").value.trim(),
            name: bodyEl.querySelector("#mdlName").value.trim() || "自定义模型",
            base: bodyEl.querySelector("#mdlBaseUrl").value.trim(),
            model: bodyEl.querySelector("#mdlModelId").value.trim(),
          };
          if (presetId) profile.id = presetId;
          if (visRaw === "1") profile.vision = true;
          else if (visRaw === "0") profile.vision = false;
          const res = await G.rpc("models_save", { profile, api_key: apiKey });
          const next = (res && res.profiles) || profiles;
          const savedProf = (res && res.profile) || null;
          profiles = next;
          editingExistingId = "";
          G.state.models_state = Object.assign({}, G.state.models_state, res);
          bodyEl.querySelector("#modelsTableBody").innerHTML = renderRows(next);
          bodyEl.querySelector("#mdlApiKey").value = "";
          bodyEl.querySelector("#mdlPresetId").value = "";
          G.populatePresetsAndVoices();
          if (savedProf && savedProf.id && window.GuaCloneV2) {
            if (savedProf.kind === "image" && typeof window.GuaCloneV2.selectImageProfile === "function") {
              window.GuaCloneV2.selectImageProfile(savedProf.id);
            } else if (savedProf.kind === "video" && typeof window.GuaCloneV2.selectVideoProfile === "function") {
              window.GuaCloneV2.selectVideoProfile(savedProf.id);
            } else if (typeof window.GuaCloneV2.syncFromAppState === "function") {
              window.GuaCloneV2.syncFromAppState();
            }
          } else if (window.GuaCloneV2 && typeof window.GuaCloneV2.syncFromAppState === "function") {
            window.GuaCloneV2.syncFromAppState();
          }
          G.toast(
            savedProf && savedProf.kind === "image"
              ? `已保存并将当前生图引擎切换为：${savedProf.name || savedProf.id}`
              : "模型账号已加密保存"
          );
        });
      },
    });
  }

  function openVoiceCloneModal() {
    const G = window.GuaShop;
    let pickedAudio = "";
    openModal({
      title: "5 秒零样本带货音色克隆 (本地 Qwen3-TTS)",
      size: "modal-sm",
      bodyHtml: `
        <div style="font-size:12px; color:var(--ink-secondary); line-height:1.5;">
          上传一段 5–15 秒清晰无背景音乐的人声干音（MP3 / WAV / M4A），即可零样本复刻专属带货音色。
        </div>
        <div class="form-row">
          <span class="form-row-label">音色名称</span>
          <input type="text" class="ctrl-input" id="vcName" style="flex:1;" placeholder="如：老板娘亲切种草声" />
        </div>
        <div class="source-pick-bar">
          <span class="source-file-name" id="vcAudioLabel">未选择参考干音文件</span>
          <button type="button" class="btn btn-xs" id="btnPickVcAudio">选择音频</button>
        </div>
        <div>
          <div class="bar-label" style="margin-bottom:4px;">参考音频原话文本（选填，提升咬字还原度）</div>
          <textarea class="ctrl-textarea" id="vcPromptText" rows="3" placeholder="输入这 5–15 秒音频里说的原话..."></textarea>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnConfirmVoiceClone">立即克隆并设为当前音色</button>
      `,
      onMount(bodyEl, footEl) {
        bodyEl.querySelector("#btnPickVcAudio").addEventListener("click", async () => {
          const files = await G.pickFiles({ title: "选择 5–15 秒清晰人声样本", kind: "audio" });
          if (files[0]) {
            pickedAudio = files[0];
            bodyEl.querySelector("#vcAudioLabel").textContent = G.basename(files[0]);
          }
        });

        footEl.querySelector("#btnConfirmVoiceClone").addEventListener("click", async () => {
          const name = bodyEl.querySelector("#vcName").value.trim() || "克隆带货音色";
          if (!pickedAudio) {
            G.toast("请先选择 5–15 秒参考音频文件", true);
            return;
          }
          const res = await G.rpc("voice_clone_create", {
            name,
            sample_audio_path: pickedAudio,
            prompt_text: bodyEl.querySelector("#vcPromptText").value.trim(),
          });
          if (res) {
            if (res.voices_state) {
              G.state.voices_state = res.voices_state;
            } else if (res.voice) {
              G.state.voices_state.voices = [res.voice, ...(G.state.voices_state.voices || [])];
            }
            const newId = (res.voice && res.voice.id) || res.voice_id || G.state.settings.voice_id;
            G.state.settings.voice_id = newId;
            G.populatePresetsAndVoices();
            G.scheduleSaveSettings({ voice_id: newId });
            closeModal();
            G.toast(`新音色「${name}」克隆完成并已启用`);
          }
        });
      },
    });
  }

  async function openMcpModal() {
    const G = window.GuaShop;
    let info = { http_url: "http://127.0.0.1:18790/mcp", codex_register_cmd: "" };
    try {
      const res = await G.rpc("mcp_info", {}, { silent: true });
      if (res && typeof res === "object") info = Object.assign(info, res);
    } catch (_e) {
      /* fallback */
    }
    const agyJson = JSON.stringify({ mcpServers: { guashop_master: { url: info.http_url } } }, null, 2);
    const codexToml = `[mcp_servers.guashop_master]\nurl = "${info.http_url}"`;
    const claudeCmd = `claude mcp add --transport http guashop_master ${info.http_url}`;

    openModal({
      title: `模型配置中心 · MCP ${info.port || 18790} 外部接入`,
      size: "modal-lg",
      bodyHtml: `
        ${renderModelCenterTabsHtml("mcp")}
        <div style="display:flex; align-items:center; justify-content:space-between; padding:8px 10px; border-radius:7px; border:1px solid #BBF7D0; background:#F0FDF4; color:#166534; font-size:12px;">
          <span>Streamable HTTP &amp; stdio 双协议已就绪：<strong>${G.escapeHtml(info.http_url)}</strong>（多商品多任务 · 全工具开放）</span>
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
            <strong>1. Antigravity / Cursor (mcp_config.json)</strong>
            <button type="button" class="btn btn-xs btn-soft-blue" data-copy-code="agy">一键复制配置</button>
          </div>
          <div class="code-block">${G.escapeHtml(agyJson)}</div>
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
            <strong>2. Codex CLI (~/.codex/config.toml)</strong>
            <button type="button" class="btn btn-xs btn-soft-blue" data-copy-code="codex">一键复制配置</button>
          </div>
          <div class="code-block">${G.escapeHtml(codexToml)}</div>
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
            <strong>3. Claude Code 终端一键挂载指令</strong>
            <button type="button" class="btn btn-xs btn-soft-blue" data-copy-code="claude">一键复制命令</button>
          </div>
          <div class="code-block">${G.escapeHtml(claudeCmd)}</div>
        </div>
      `,
      onMount(bodyEl) {
        bindModelCenterTabs(bodyEl);
        const map = { agy: agyJson, codex: codexToml, claude: claudeCmd };
        bodyEl.addEventListener("click", (e) => {
          const btn = e.target.closest("[data-copy-code]");
          if (btn) copyText(map[btn.dataset.copyCode], "已复制 MCP 接入配置");
        });
      },
    });
  }

  async function openRecoverModal() {
    const G = window.GuaShop;
    let jobs = [];
    try {
      const res = await G.rpc("recover_paid_jobs", { action: "list" }, { silent: true });
      jobs = (res && (res.recovered || res.jobs || res.items)) || (Array.isArray(res) ? res : []);
    } catch (_e) {
      jobs = [];
    }
    const rowsHtml = jobs.length
      ? jobs
          .map(
            (j) => `
          <tr>
            <td class="tabular">${G.escapeHtml(j.id || j.task_id || "-")}</td>
            <td>${G.escapeHtml(j.product_name || j.title || "H3 视频复刻任务")}</td>
            <td><span class="card-tag tag-amber">${G.escapeHtml(j.status || "可恢复")}</span></td>
            <td style="text-align:right;">
              <button type="button" class="btn btn-xs btn-primary" data-recover-id="${G.escapeHtml(j.id || j.task_id)}">找回并继续合成</button>
            </td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="4" style="text-align:center; padding:22px; color:var(--ink-muted);">当前没有中断的已扣费云端视频任务（所有上游 task_id 均实时落盘防丢单）</td></tr>`;

    openModal({
      title: "模型配置中心 · 云端视频防丢单恢复箱",
      size: "modal-lg",
      bodyHtml: `
        ${renderModelCenterTabsHtml("recover")}
        <div style="font-size:12px; color:var(--ink-secondary);">
          生视频提交瞬间已将上游任务号原子写入本地恢复账本。若遇断网或意外关机，可在此免二次扣费拉回已生成的视频继续合成。
        </div>
        <table class="slot-table">
          <thead><tr><th>任务标识</th><th>关联商品/任务</th><th>状态</th><th style="text-align:right;">操作</th></tr></thead>
          <tbody id="recoverTableBody">${rowsHtml}</tbody>
        </table>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">关闭</button>
        <button type="button" class="btn btn-soft-blue" id="btnScanRecoverAll">全盘扫描恢复未完成任务</button>
      `,
      onMount(bodyEl, footEl) {
        bindModelCenterTabs(bodyEl);
        bodyEl.addEventListener("click", async (e) => {
          const btn = e.target.closest("[data-recover-id]");
          if (!btn) return;
          const res = await G.rpc("recover_paid_jobs", { action: "recover", job_id: btn.dataset.recoverId });
          G.toast((res && res.message) || "已启动上游视频拉回与断点续合");
          closeModal();
        });
        footEl.querySelector("#btnScanRecoverAll").addEventListener("click", async () => {
          const res = await G.rpc("recover_paid_jobs", { action: "recover_all" });
          G.toast((res && res.message) || "已完成全量付费任务核查");
          closeModal();
        });
      },
    });
  }

  function openProductModal(existingProd = null, ocrPrefill = null) {
    const G = window.GuaShop;
    if (existingProd && existingProd.id) {
      openProductDetailModal(existingProd.id);
      return;
    }
    const preName = (ocrPrefill && ocrPrefill.name) || "";
    const prePts = (ocrPrefill && Array.isArray(ocrPrefill.selling_points) && ocrPrefill.selling_points.join("\n")) || "";
    let stagedRefs = (ocrPrefill && ocrPrefill.image_path) ? [ocrPrefill.image_path] : [];

    openModal({
      title: "新建带货商品档案（支持详情页截图 OCR 自动填单）",
      bodyHtml: `
        <div style="display:flex; align-items:center; justify-content:space-between; padding:8px 10px; border:1px solid var(--border-hairline); border-radius:7px; background:var(--bg-subtle);">
          <span style="font-size:12px; color:var(--ink-secondary);">也可直接在主界面左侧点击「+ 传主图建品」先传 1 张图秒建商品，稍后再补卖点</span>
          <button type="button" class="btn btn-xs btn-soft-blue" id="btnModalOcrPick">选详情页截图自动提取</button>
        </div>
        <div class="form-row">
          <span class="form-row-label">商品名称</span>
          <input type="text" class="ctrl-input" id="mdlProdName" style="flex:1;" value="${G.escapeHtml(preName)}" placeholder="如：输入商品名称（选填）" />
        </div>
        <div>
          <div class="bar-label" style="margin-bottom:4px;">核心卖点（每行一条）</div>
          <textarea class="ctrl-textarea" id="mdlProdPoints" rows="3" placeholder="三档智能控温\n五指整片速热\n掌心防滑点胶">${G.escapeHtml(prePts)}</textarea>
        </div>
        <div class="form-row">
          <span class="form-row-label">目标人群</span>
          <input type="text" class="ctrl-input" id="mdlProdAudience" style="flex:1;" placeholder="宝妈、通勤骑行族、户外工作者" />
        </div>
        <div class="form-row">
          <span class="form-row-label">痛点描述</span>
          <input type="text" class="ctrl-input" id="mdlProdPain" style="flex:1;" placeholder="天冷骑车冻手打滑、普通手套不防水" />
        </div>
        <div class="form-row">
          <span class="form-row-label">促单话术</span>
          <input type="text" class="ctrl-input" id="mdlProdCta" style="flex:1;" value="趁活动点左下角小黄车带回家" />
        </div>
        <div class="source-pick-bar">
          <span class="source-file-name" id="mdlStagedRefsLabel">${stagedRefs.length ? `已选 ${stagedRefs.length} 张主图` : "先选 1 张主图（创建后可随时点开补充多角度细节图）"}</span>
          <button type="button" class="btn btn-xs btn-primary" id="btnModalPickRefs">+ 选择主图</button>
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnConfirmSaveProd">创建商品并新建默认任务</button>
      `,
      onMount(bodyEl, footEl) {
        bodyEl.querySelector("#btnModalOcrPick").addEventListener("click", async () => {
          const files = await G.pickFiles({ title: "选择商品详情页截图", kind: "image" });
          if (!files[0]) return;
          const parsed = await G.rpc("product_parse_detail_image", { image_path: files[0] });
          if (parsed) {
            if (parsed.name) bodyEl.querySelector("#mdlProdName").value = parsed.name;
            if (Array.isArray(parsed.selling_points)) {
              bodyEl.querySelector("#mdlProdPoints").value = parsed.selling_points.join("\n");
            }
            if (!stagedRefs.length) {
              stagedRefs = [files[0]];
              bodyEl.querySelector("#mdlStagedRefsLabel").textContent = `已附带截图作为初始主图`;
            }
            G.toast("OCR 识品提取成功");
          }
        });

        bodyEl.querySelector("#btnModalPickRefs").addEventListener("click", async () => {
          const files = await G.pickFiles({ title: "选择商品主图（可单选或多选）", kind: "image", multiple: true });
          if (files.length) {
            stagedRefs = files;
            bodyEl.querySelector("#mdlStagedRefsLabel").textContent = `已选 ${files.length} 张商品图（第 1 张为主图）`;
          }
        });

        footEl.querySelector("#btnConfirmSaveProd").addEventListener("click", async () => {
          const payload = {
            name: bodyEl.querySelector("#mdlProdName").value.trim() || "新款带货商品",
            selling_points: bodyEl.querySelector("#mdlProdPoints").value.split(/[\n;；]+/).map((x) => x.trim()).filter(Boolean),
            target_audience: bodyEl.querySelector("#mdlProdAudience").value.trim(),
            pain_points: bodyEl.querySelector("#mdlProdPain").value.trim(),
            cta_offer: bodyEl.querySelector("#mdlProdCta").value.trim(),
            ref_images: stagedRefs,
          };
          const saved = await G.rpc("product_create", payload);
          G.applyProductsState(saved);
          closeModal();
          G.toast("新商品已上架并切换至专属独立任务");
        });
      },
    });
  }

  function openCtaKeywordsModal() {
    const G = window.GuaShop;
    const ca = G.state.settings.cart_arrow || {};
    openModal({
      title: "挂车箭头自动弹出触发词配置",
      size: "modal-sm",
      bodyHtml: `
        <div style="font-size:12px; color:var(--ink-secondary);">
          当口播语音或字幕出现以下任意促单词汇时，成片左下角自动弹出动态挂车指引箭头（冷却防刷屏已开启）。
        </div>
        <textarea class="ctrl-textarea" id="txtModalCtaKeywords" rows="5">${G.escapeHtml(ca.keywords || "")}</textarea>
      `,
      footerHtml: `
        <button type="button" class="btn" data-close-modal="1">取消</button>
        <button type="button" class="btn btn-primary" id="btnSaveCtaKw">保存触发词</button>
      `,
      onMount(bodyEl, footEl) {
        footEl.querySelector("#btnSaveCtaKw").addEventListener("click", () => {
          const nextKw = bodyEl.querySelector("#txtModalCtaKeywords").value.trim();
          const nextCa = Object.assign({}, G.state.settings.cart_arrow || {}, { keywords: nextKw });
          G.scheduleSaveSettings({ cart_arrow: nextCa });
          G.applySettingsToInputs();
          closeModal();
          G.toast("已更新挂车箭头触发词");
        });
      },
    });
  }

  const _vcState = {
    tab: "video", // "video" | "text"
    videos: [],
    scope: "both", // "both" | "speech" | "screen"
    homophones: true,
    scanning: false,
    exporting: false,
    report: null,
    activeVidIdx: 0,
    previewMode: "orig", // "orig" | "repaired"
    lexicon: { builtin_count: 39, homophone_count: 13, custom_count: 0, custom_words: [] },
    sampleText: "",
    textScanRes: null,
  };

  function openComplianceModal() {
    const G = window.GuaShop;
    const esc = (s) => G.escapeHtml(String(s ?? ""));

    openModal({
      title: "违规词检测与一键修复工作台（视频语音 + 画面文字双检 · 局部消音/哔声/打码导出 · 广告法词库）",
      size: "modal-lg",
      width: "1060px",
      bodyHtml: `<div id="vcModalMountRoot" style="min-height:540px; display:flex; flex-direction:column; gap:10px;"></div>`,
      footerHtml: `
        <div style="display:flex; align-items:center; justify-content:space-between; width:100%; gap:10px; flex-wrap:wrap;">
          <span style="font-size:11.5px; color:#64748B;">所有语音识别与画面 OCR 均在本机离线完成，原视频保留不改动，修复成片自动另存至 outputs\\违规词修复成片</span>
          <div style="display:flex; gap:8px;">
            <button type="button" class="btn" id="btnVcOpenOutFolder">打开修复输出目录</button>
            <button type="button" class="btn" data-close-modal="1">关闭窗口</button>
          </div>
        </div>
      `,
      async onMount(bodyEl, footEl) {
        const root = bodyEl.querySelector("#vcModalMountRoot");
        footEl.querySelector("#btnVcOpenOutFolder").onclick = () => {
          G.rpc("open_folder", { path: "outputs\\违规词修复成片" }, { silent: true }).catch(() => {});
        };

        try {
          const lex = await G.rpc("video_compliance_lexicon", { homophones: true }, { silent: true });
          if (lex && lex.ok) _vcState.lexicon = lex;
        } catch (_e) {}

        const resolvePlayableInfo = async (localPath) => {
          if (!localPath) return { url: "", poster: "" };
          const toUrl = (p) => (p ? (typeof G.fileUrl === "function" ? G.fileUrl(p) : G.fileToUrl(p)) : "");
          try {
            const prev = await G.rpc("ensure_web_preview", { video_path: localPath, path: localPath }, { silent: true });
            const target = (prev && (prev.preview_video_path || prev.preview_url || prev.webm_path)) || localPath;
            const poster = (prev && prev.cover_path) || "";
            return { url: toUrl(target), poster: toUrl(poster) };
          } catch (_e) {
            return { url: toUrl(localPath), poster: "" };
          }
        };

        const loadActiveVideoPlayer = async (seekSec = -1) => {
          const player = root.querySelector("#vcPreviewPlayer");
          if (!player) return;
          const items = (_vcState.report && _vcState.report.items) || [];
          const curItem = items[_vcState.activeVidIdx] || null;
          const rawPath = curItem
            ? (_vcState.previewMode === "repaired" && curItem.repaired_path ? curItem.repaired_path : curItem.video_path)
            : (_vcState.videos[_vcState.activeVidIdx] || _vcState.videos[0] || "");
          if (!rawPath) return;
          if (player.dataset.loadedPath !== rawPath) {
            player.dataset.loadedPath = rawPath;
            const info = await resolvePlayableInfo(rawPath);
            if (!player.isConnected || player.dataset.loadedPath !== rawPath) return;
            if (info.poster) player.setAttribute("poster", info.poster);
            player.src = info.url;
          }
          if (seekSec >= 0) {
            const applySeek = () => {
              try {
                player.currentTime = Math.max(0, seekSec);
                player.play().catch(() => {});
              } catch (_e) {}
            };
            if (player.readyState >= 1) applySeek();
            else player.addEventListener("loadedmetadata", applySeek, { once: true });
          }
        };

        const syncRepairSummaryDom = () => {
          const items = (_vcState.report && _vcState.report.items) || [];
          const curItem = items[_vcState.activeVidIdx] || null;
          const curHits = (curItem && Array.isArray(curItem.hits)) ? curItem.hits : [];
          const activeFixHits = curHits.filter((h) => h.action && h.action !== "ignore");
          const batchFixVideos = items.filter(
            (it) => Array.isArray(it.hits) && it.hits.some((h) => h.action && h.action !== "ignore")
          );
          const countEl = root.querySelector("#vcActiveFixCountText");
          if (countEl && !(curItem && curItem.repaired_path)) {
            countEl.innerHTML = `待修复命中项：<strong>${activeFixHits.length}</strong> 处`;
          }
          const btnExp = root.querySelector("#vcBtnExportFixed");
          if (btnExp && !_vcState.exporting) {
            btnExp.disabled = !curItem || !activeFixHits.length;
            btnExp.textContent = `生成合规修复视频 (${activeFixHits.length} 处处理)`;
          }
          const btnBatch = root.querySelector("#vcBtnExportBatch");
          if (btnBatch && !_vcState.exporting) {
            btnBatch.disabled = !batchFixVideos.length;
            btnBatch.textContent = `批量修复全部命中 (${batchFixVideos.length} 条)`;
          }
        };

        const paint = (seekAfter = -1) => {
          const items = (_vcState.report && _vcState.report.items) || [];
          const activeIdx = Math.max(0, Math.min(Math.max(0, (_vcState.videos.length || items.length) - 1), _vcState.activeVidIdx));
          _vcState.activeVidIdx = activeIdx;
          const curItem = items[activeIdx] || null;
          const curHits = (curItem && Array.isArray(curItem.hits)) ? curItem.hits : [];
          const activeFixHits = curHits.filter((h) => h.action && h.action !== "ignore");
          const batchFixVideos = items.filter(
            (it) => Array.isArray(it.hits) && it.hits.some((h) => h.action && h.action !== "ignore")
          );
          const repairedVideos = items.filter((it) => it && it.repaired_path);
          const lex = _vcState.lexicon || {};
          const customWords = Array.isArray(lex.custom_words) ? lex.custom_words : [];

          const tabsHtml = `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; border-bottom:1px solid #E2E8F0; padding-bottom:8px;">
              <div style="display:inline-flex; gap:6px; background:#F1F5F9; padding:3px; border-radius:8px;">
                <button type="button" class="btn btn-sm ${_vcState.tab === "video" ? "btn-primary" : ""}" data-vc-tab="video">
                   成片视频违规词双检与消音/打码导出
                </button>
                <button type="button" class="btn btn-sm ${_vcState.tab === "text" ? "btn-primary" : ""}" data-vc-tab="text">
                   文案脚本秒检 & 字幕重点高亮词
                </button>
              </div>
              <span style="font-size:11.5px; color:#475569;">
                词库：内置 <strong>${lex.builtin_count || 39}</strong> 个 + 谐音 <strong>${lex.homophone_count || 13}</strong> 个 + 自定义 <strong>${customWords.length}</strong> 个
              </span>
            </div>
          `;

          if (_vcState.tab === "text") {
            const tr = _vcState.textScanRes;
            root.innerHTML = `
              ${tabsHtml}
              <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; flex:1;">
                <div style="border:1px solid #E2E8F0; border-radius:9px; padding:11px; display:flex; flex-direction:column; gap:8px; background:#FFFFFF;">
                  <strong style="font-size:12.5px; color:#0F172A;">带货文案广告法实时测试与一键合规改写</strong>
                  <textarea class="ctrl-textarea" id="vcTxtSampleInp" rows="6" placeholder="粘贴口播脚本或商品文案进行测试（例如：这款全网第一最保暖的石墨烯手套，100%防水，根治冻手，加微信领券！）">${esc(_vcState.sampleText)}</textarea>
                  <div style="display:flex; gap:8px;">
                    <button type="button" class="btn btn-sm btn-primary" id="vcBtnScanText">立即扫描违禁词</button>
                    ${tr && tr.safe_text && !tr.ok ? `<button type="button" class="btn btn-sm btn-soft-blue" id="vcBtnApplySafeText">一键替换为高转化合规词并复制</button>` : ""}
                  </div>
                  ${
                    tr
                      ? tr.ok
                        ? `<div style="padding:9px 11px; border-radius:8px; background:#ECFDF5; border:1px solid #6EE7B7; color:#065F46; font-size:12px; font-weight:700;">合规通过：未检出广告法极限词、医疗红线词或站外导流词</div>`
                        : `<div style="padding:9px 11px; border-radius:8px; background:#FEF2F2; border:1px solid #FECACA; color:#991B1B; font-size:11.5px; display:flex; flex-direction:column; gap:5px;">
                             <strong>检出 ${tr.hit_count} 处风险词：</strong>
                             <div>${(tr.hits || []).map((h) => `<span class="card-tag tag-amber" style="margin-right:5px;">${esc(h.term)} / ${esc(h.replacement)} (${esc(h.category)})</span>`).join("")}</div>
                             <div style="color:#065F46; background:#ECFDF5; padding:6px 8px; border-radius:6px; margin-top:3px;"><strong>建议合规文案：</strong>${esc(tr.safe_text)}</div>
                           </div>`
                      : ""
                  }
                </div>
                <div style="border:1px solid #E2E8F0; border-radius:9px; padding:11px; display:flex; flex-direction:column; gap:9px; background:#F8FAFC;">
                  <strong style="font-size:12.5px; color:#0F172A;">自定义字幕 125% 放大变色重点词</strong>
                  <div style="font-size:11.5px; color:#64748B;">逗号分隔，在 1:1 复刻成片生成字幕时自动放大高亮卖点词：</div>
                  <textarea class="ctrl-textarea" id="txtCustomHighlightWords" rows="4" placeholder="如：石墨烯, 三档温控, 顺丰包邮">${esc(G.state.settings.custom_highlight_words || "")}</textarea>
                  <button type="button" class="btn btn-sm btn-primary" id="btnSaveCustomWords" style="align-self:flex-start;">保存重点高亮词设置</button>
                </div>
              </div>
            `;
            bindEvents();
            return;
          }

          root.innerHTML = `
            ${tabsHtml}
            <div style="display:grid; grid-template-columns:415px minmax(0,1fr); gap:12px; flex:1; min-height:470px;">
              <!-- Left Column: Video List + Lexicon Quick Add + Start Scan -->
              <div style="display:flex; flex-direction:column; gap:8px; min-height:0;">
                <div style="border:1px solid #E2E8F0; border-radius:9px; background:#FFFFFF; padding:10px; display:flex; flex-direction:column; gap:8px; flex:1; min-height:0;">
                  <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap;">
                    <strong style="font-size:12.5px; color:#0F172A;">待检视频 <span class="card-tag tag-blue">${_vcState.videos.length}</span></strong>
                    <div style="display:flex; gap:5px; flex-wrap:wrap;">
                      <button type="button" class="btn btn-xs btn-primary" id="vcBtnPickVideos">+ 导入视频</button>
                      <button type="button" class="btn btn-xs" id="vcBtnLoadUncut" title="载入一刀不剪已导入的视频">从裂变池载入</button>
                      <button type="button" class="btn btn-xs" id="vcBtnClearVideos" ${!_vcState.videos.length ? "disabled" : ""}>清空</button>
                    </div>
                  </div>

                  <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap; font-size:11.5px; background:#F8FAFC; padding:6px 8px; border-radius:7px; border:1px solid #E2E8F0;">
                    <div style="display:inline-flex; gap:4px;">
                      <button type="button" class="btn btn-xs ${_vcState.scope === "both" ? "btn-soft-blue" : ""}" data-vc-scope="both">语音+画面双检</button>
                      <button type="button" class="btn btn-xs ${_vcState.scope === "speech" ? "btn-soft-blue" : ""}" data-vc-scope="speech">只查语音</button>
                      <button type="button" class="btn btn-xs ${_vcState.scope === "screen" ? "btn-soft-blue" : ""}" data-vc-scope="screen">只查画面字</button>
                    </div>
                    <label class="chk-label" style="font-weight:600; color:#334155;">
                      <input type="checkbox" id="vcChkHomophones" ${_vcState.homophones ? "checked" : ""} />
                      <span>查同音词</span>
                    </label>
                  </div>

                  <div style="flex:1; min-height:140px; max-height:225px; overflow-y:auto; display:flex; flex-direction:column; gap:5px;">
                    ${
                      !_vcState.videos.length
                        ? `<div style="padding:30px 12px; text-align:center; color:#64748B; font-size:11.5px; line-height:1.6; border:1.5px dashed #CBD5E1; border-radius:8px;">
                             支持批量导入 1~50 条 MP4/MOV 成片，自动用本地 Whisper + RapidOCR 同时排查<strong>口播人声违规词</strong>与<strong>画面字幕违规词</strong>
                           </div>`
                        : _vcState.videos
                            .map((vp, idx) => {
                              const it = items[idx] || items.find((x) => x.video_path === vp) || null;
                              const isAct = idx === activeIdx;
                              const bName = String(vp).split(/[\\/]/).pop() || "视频.mp4";
                              return `
                                <div data-vc-vid-idx="${idx}" style="padding:7px 9px; border-radius:7px; cursor:pointer; border:1.5px solid ${isAct ? "#2563EB" : "#E2E8F0"}; background:${isAct ? "#EFF6FF" : "#FFFFFF"}; display:flex; align-items:center; justify-content:space-between; gap:8px;">
                                  <div style="min-width:0; flex:1;">
                                    <div style="font-size:12px; font-weight:700; color:#0F172A; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(vp)}">${esc(bName)}</div>
                                    <div style="font-size:10.5px; color:#64748B;">
                                      ${it ? `${it.duration}s · 语音${it.speech_hit_count}处 · 画面${it.screen_hit_count}处${it.repaired_path ? " · 已修复" : ""}` : "待检测"}
                                    </div>
                                  </div>
                                  ${
                                    it
                                      ? `<span class="card-tag ${it.hit_count === 0 ? "tag-green" : "tag-amber"}" style="flex-shrink:0;">${it.hit_count === 0 ? "无命中" : `${it.hit_count}处疑似`}</span>`
                                      : ""
                                  }
                                </div>
                              `;
                            })
                            .join("")
                    }
                  </div>

                  <button type="button" class="btn btn-primary" id="vcBtnRunScan" ${_vcState.scanning || !_vcState.videos.length ? "disabled" : ""}>
                    ${_vcState.scanning ? "正在离线识别语音与画面文字..." : `开始检测违规词 (${_vcState.videos.length} 条视频)`}
                  </button>
                </div>

                <!-- Custom Forbidden Words Quick Manager -->
                <div style="border:1px solid #E2E8F0; border-radius:9px; background:#F8FAFC; padding:9px 10px; display:flex; flex-direction:column; gap:6px;">
                  <div style="font-size:11.5px; font-weight:700; color:#0F172A;">自定义补充违规词库（自动持久化保存）</div>
                  <div style="display:flex; gap:6px;">
                    <input type="text" class="ctrl-input" id="vcInpAddWords" placeholder="输入违规词，多个用逗号分隔 (如: 包治百病, 最低价)" style="flex:1; height:28px; font-size:11.5px;" />
                    <button type="button" class="btn btn-xs btn-primary" id="vcBtnAddWords">添加</button>
                  </div>
                  ${
                    customWords.length
                      ? `<div style="display:flex; flex-wrap:wrap; gap:4px; max-height:54px; overflow-y:auto;">
                           ${customWords.map((w) => `
                             <span style="display:inline-flex; align-items:center; gap:4px; padding:1px 7px; border-radius:999px; background:#FFFFFF; border:1px solid #CBD5E1; font-size:11px; color:#334155;">
                               <span>${esc(w.term)}</span>
                               <button type="button" data-vc-del-word="${esc(w.term)}" style="border:0; background:none; color:#DC2626; cursor:pointer; padding:0; font-weight:700;">×</button>
                             </span>
                           `).join("")}
                         </div>`
                      : ""
                  }
                </div>
              </div>

              <!-- Right Column: Video Player (Original vs Repaired) + Timestamp Hit Locator & One-Click Repair -->
              <div style="border:1px solid #E2E8F0; border-radius:9px; background:#FFFFFF; padding:10px 12px; display:flex; flex-direction:column; gap:8px; min-height:0;">
                <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                  <strong style="font-size:12.5px; color:#0F172A;">视频预览与时间戳复核 ${curItem ? `· ${esc(curItem.video_name)}` : ""}</strong>
                  <div style="display:inline-flex; gap:4px; background:#F1F5F9; padding:2px; border-radius:6px;">
                    <button type="button" class="btn btn-xs ${_vcState.previewMode !== "repaired" ? "btn-primary" : ""}" data-vc-pmode="orig">原视频</button>
                    <button type="button" class="btn btn-xs ${_vcState.previewMode === "repaired" ? "btn-primary" : ""}" data-vc-pmode="repaired" ${!(curItem && curItem.repaired_path) ? "disabled" : ""}>处理后合规片</button>
                  </div>
                </div>

                <div style="background:#0F172A; border-radius:8px; height:215px; display:flex; align-items:center; justify-content:center; overflow:hidden; position:relative;">
                  ${
                    _vcState.videos.length
                      ? `<video id="vcPreviewPlayer" controls playsinline style="max-width:100%; max-height:100%; background:#000;"></video>`
                      : `<span style="color:#94A3B8; font-size:12px;">导入并选择左侧视频后在此预览试听</span>`
                  }
                </div>

                ${
                  curHits.length > 0
                    ? `<div style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap; font-size:11px; color:#475569; background:#F8FAFC; padding:5px 8px; border-radius:6px; border:1px solid #E2E8F0;">
                         <span>快捷批量预设：</span>
                         <div style="display:flex; gap:5px; flex-wrap:wrap;">
                           <button type="button" class="btn btn-xs" data-vc-bulk-act="speech:mute">语音全设静音</button>
                           <button type="button" class="btn btn-xs" data-vc-bulk-act="speech:beep">语音全设哔声</button>
                           <button type="button" class="btn btn-xs" data-vc-bulk-act="screen:blur">画面全设模糊</button>
                           <button type="button" class="btn btn-xs" data-vc-bulk-act="screen:cover">画面全设黑条</button>
                         </div>
                       </div>`
                    : ""
                }

                <div style="flex:1; min-height:135px; max-height:185px; overflow-y:auto; display:flex; flex-direction:column; gap:6px;">
                  ${
                    !curItem
                      ? `<div style="padding:20px; text-align:center; color:#64748B; font-size:12px;">点击左侧「 开始检测违规词」后，在此查看命中时间戳并逐处选择消音/打码方式</div>`
                      : curHits.length === 0
                      ? `<div style="padding:18px; border-radius:8px; background:#ECFDF5; border:1px solid #6EE7B7; color:#065F46; font-size:12px; font-weight:700; text-align:center;">
                            该视频语音与画面均未检出违规词！${curItem.transcript ? `<div style="font-weight:400; font-size:11px; color:#047857; margin-top:4px;">识别文本：${esc(curItem.transcript.slice(0, 140))}</div>` : ""}
                         </div>`
                      : curHits
                          .map((h, hIdx) => {
                            const isSpeech = h.track === "speech";
                            return `
                              <div style="padding:7px 9px; border:1px solid #FDE68A; background:#FFFBEB; border-radius:7px; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:11.5px;">
                                <div style="display:flex; align-items:center; gap:6px; min-width:0; flex:1;">
                                  <span class="card-tag ${isSpeech ? "tag-blue" : "tag-amber"}" style="flex-shrink:0;">${isSpeech ? "语音" : "画面"}</span>
                                  <code style="font-weight:700; color:#1E3A8A; flex-shrink:0;">${esc(h.time_label)}</code>
                                  <strong style="color:#DC2626; flex-shrink:0;">「${esc(h.term)}」</strong>
                                  <span style="color:#64748B; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(h.sentence)}">${esc(h.sentence)}</span>
                                </div>
                                <div style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
                                  <button type="button" class="btn btn-xs" data-vc-seek-ms="${h.start_ms}">定位试听</button>
                                  <select class="ctrl-select" data-vc-hit-act="${hIdx}" style="height:25px; font-size:11px;">
                                    ${
                                      isSpeech
                                        ? `<option value="mute" ${h.action === "mute" ? "selected" : ""}>局部静音 (推荐)</option>
                                           <option value="beep" ${h.action === "beep" ? "selected" : ""}>1000Hz 哔声消音</option>
                                           <option value="cut" ${h.action === "cut" ? "selected" : ""}>剪除该词片段</option>
                                           <option value="ignore" ${h.action === "ignore" ? "selected" : ""}>忽略不处理</option>`
                                        : `<option value="blur" ${h.action === "blur" ? "selected" : ""}>局部高斯模糊遮盖</option>
                                           <option value="cover" ${h.action === "cover" ? "selected" : ""}>黑底贴条遮盖</option>
                                           <option value="ignore" ${h.action === "ignore" ? "selected" : ""}>忽略不处理</option>`
                                    }
                                  </select>
                                </div>
                              </div>
                            `;
                          })
                          .join("")
                  }
                </div>

                <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; border-top:1px solid #E2E8F0; padding-top:8px;">
                  <div id="vcActiveFixCountText" style="font-size:11.5px; color:#475569;">
                    ${
                      curItem && curItem.repaired_path
                        ? `<span style="color:#059669; font-weight:700;">已导出合规片：${esc(String(curItem.repaired_path).split(/[\\/]/).pop())}</span>`
                        : `待修复命中项：<strong>${activeFixHits.length}</strong> 处`
                    }
                  </div>
                  <div style="display:flex; gap:6px; flex-wrap:wrap;">
                    ${
                      curItem && curItem.repaired_path
                        ? `<button type="button" class="btn btn-xs" id="vcBtnRevealRepaired">定位修复成片</button>
                           <button type="button" class="btn btn-xs btn-soft-blue" id="vcBtnSendRepairedToUncut">送入一刀不剪裂变</button>`
                        : ""
                    }
                    ${
                      repairedVideos.length >= 2
                        ? `<button type="button" class="btn btn-xs btn-soft-blue" id="vcBtnSendBatchToUncut">全部送一刀不剪 (${repairedVideos.length} 条)</button>`
                        : ""
                    }
                    ${
                      items.length >= 2 && batchFixVideos.length >= 1
                        ? `<button type="button" class="btn btn-sm btn-soft-blue" id="vcBtnExportBatch" ${_vcState.exporting ? "disabled" : ""}>批量修复全部命中 (${batchFixVideos.length} 条)</button>`
                        : ""
                    }
                    <button type="button" class="btn btn-sm btn-primary" id="vcBtnExportFixed" ${_vcState.exporting || !curItem || !activeFixHits.length ? "disabled" : ""}>
                      ${_vcState.exporting ? "正在生成合规视频..." : `生成合规修复视频 (${activeFixHits.length} 处处理)`}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          `;
          bindEvents();
          loadActiveVideoPlayer(seekAfter);
        };

        const bindEvents = () => {
          root.querySelectorAll("[data-vc-tab]").forEach((b) => {
            b.onclick = () => { _vcState.tab = b.dataset.vcTab; paint(); };
          });

          // Text tab handlers
          const btnScanTxt = root.querySelector("#vcBtnScanText");
          if (btnScanTxt) {
            btnScanTxt.onclick = async () => {
              _vcState.sampleText = root.querySelector("#vcTxtSampleInp").value.trim();
              _vcState.textScanRes = await G.rpc("compliance_scan", { text: _vcState.sampleText });
              paint();
            };
          }
          const btnApplySafe = root.querySelector("#vcBtnApplySafeText");
          if (btnApplySafe) {
            btnApplySafe.onclick = async () => {
              if (_vcState.textScanRes && _vcState.textScanRes.safe_text) {
                _vcState.sampleText = _vcState.textScanRes.safe_text;
                await copyText(_vcState.sampleText, "已替换为合规高转化文案并复制到剪贴板");
                _vcState.textScanRes = await G.rpc("compliance_scan", { text: _vcState.sampleText });
                paint();
              }
            };
          }
          const btnSaveHl = root.querySelector("#btnSaveCustomWords");
          if (btnSaveHl) {
            btnSaveHl.onclick = () => {
              G.scheduleSaveSettings({
                custom_highlight_words: root.querySelector("#txtCustomHighlightWords").value.trim(),
              });
              G.toast("已保存自定义重点高亮词设置");
            };
          }

          // Video tab handlers
          const btnPick = root.querySelector("#vcBtnPickVideos");
          if (btnPick) {
            btnPick.onclick = async () => {
              const files = await G.pickFiles({ title: "批量选择待检视频 (MP4 / MOV，最多 50 条)", kind: "video", multiple: true });
              if (files && files.length) {
                const merged = [..._vcState.videos];
                files.forEach((f) => { if (f && !merged.includes(f)) merged.push(f); });
                _vcState.videos = merged.slice(0, 50);
                _vcState.previewMode = "orig";
                paint();
              }
            };
          }
          const btnFromUncut = root.querySelector("#vcBtnLoadUncut");
          if (btnFromUncut) {
            btnFromUncut.onclick = async () => {
              const st = await G.rpc("uncut_get_state", {}, { silent: true });
              const paths = ((st && st.materials) || []).map((m) => m && m.path).filter(Boolean);
              if (!paths.length) {
                G.toast("一刀不剪素材池暂无视频，请点击「+ 导入视频」", "warn");
                return;
              }
              _vcState.videos = paths.slice(0, 50);
              _vcState.activeVidIdx = 0;
              _vcState.previewMode = "orig";
              paint();
            };
          }
          const btnClr = root.querySelector("#vcBtnClearVideos");
          if (btnClr) {
            btnClr.onclick = () => {
              _vcState.videos = [];
              _vcState.report = null;
              _vcState.activeVidIdx = 0;
              _vcState.previewMode = "orig";
              paint();
            };
          }
          root.querySelectorAll("[data-vc-scope]").forEach((b) => {
            b.onclick = () => { _vcState.scope = b.dataset.vcScope; paint(); };
          });
          const chkHomo = root.querySelector("#vcChkHomophones");
          if (chkHomo) chkHomo.onchange = () => { _vcState.homophones = Boolean(chkHomo.checked); };

          root.querySelectorAll("[data-vc-vid-idx]").forEach((el) => {
            el.onclick = () => {
              _vcState.activeVidIdx = Number(el.dataset.vcVidIdx) || 0;
              _vcState.previewMode = "orig";
              paint();
            };
          });
          root.querySelectorAll("[data-vc-pmode]").forEach((b) => {
            b.onclick = () => { _vcState.previewMode = b.dataset.vcPmode; paint(); };
          });

          const inpAddW = root.querySelector("#vcInpAddWords");
          const btnAddW = root.querySelector("#vcBtnAddWords");
          if (inpAddW && btnAddW) {
            inpAddW.onkeydown = (ev) => {
              if (ev.key === "Enter") {
                ev.preventDefault();
                btnAddW.click();
              }
            };
          }
          if (btnAddW) {
            btnAddW.onclick = async () => {
              const raw = (root.querySelector("#vcInpAddWords").value || "").trim();
              if (!raw) return;
              const lex = await G.rpc("video_compliance_save_words", { text: raw, mode: "append" });
              if (lex && lex.ok) _vcState.lexicon = lex;
              G.toast("已添加自定义违规词，重新检测即可生效");
              paint();
            };
          }
          root.querySelectorAll("[data-vc-del-word]").forEach((b) => {
            b.onclick = async () => {
              const term = b.dataset.vcDelWord;
              const lex = await G.rpc("video_compliance_save_words", { words: [term], mode: "remove" });
              if (lex && lex.ok) _vcState.lexicon = lex;
              paint();
            };
          });

          const btnRun = root.querySelector("#vcBtnRunScan");
          if (btnRun) {
            btnRun.onclick = async () => {
              if (!_vcState.videos.length || _vcState.scanning) return;
              _vcState.scanning = true;
              paint();
              try {
                const rep = await G.rpc("video_compliance_scan", {
                  video_paths: _vcState.videos,
                  scope: _vcState.scope,
                  homophones: _vcState.homophones,
                });
                _vcState.report = rep;
                _vcState.previewMode = "orig";
                const firstHitIdx = ((rep && rep.items) || []).findIndex((x) => x.hit_count > 0);
                if (firstHitIdx >= 0) _vcState.activeVidIdx = firstHitIdx;
                G.toast(`检测完成：${rep.total_videos} 条视频共检出 ${rep.total_hits} 处疑似违规词`);
              } catch (err) {
                G.toast("检测失败：" + (err.message || err), "error");
              } finally {
                _vcState.scanning = false;
                paint();
              }
            };
          }

          root.querySelectorAll("[data-vc-seek-ms]").forEach((b) => {
            b.onclick = () => {
              const sec = Math.max(0, (Number(b.dataset.vcSeekMs) || 0) / 1000 - 0.15);
              loadActiveVideoPlayer(sec);
            };
          });
          root.querySelectorAll("[data-vc-hit-act]").forEach((sel) => {
            sel.onchange = () => {
              const items = (_vcState.report && _vcState.report.items) || [];
              const cur = items[_vcState.activeVidIdx];
              const h = cur && cur.hits && cur.hits[Number(sel.dataset.vcHitAct)];
              if (h) {
                h.action = sel.value;
                syncRepairSummaryDom();
              }
            };
          });
          root.querySelectorAll("[data-vc-bulk-act]").forEach((btn) => {
            btn.onclick = () => {
              const [trk, actVal] = String(btn.dataset.vcBulkAct || "").split(":");
              const items = (_vcState.report && _vcState.report.items) || [];
              let updated = 0;
              items.forEach((it) => {
                (it.hits || []).forEach((h) => {
                  if (h.track === trk) {
                    h.action = actVal;
                    updated += 1;
                  }
                });
              });
              root.querySelectorAll("[data-vc-hit-act]").forEach((sel) => {
                const cur = items[_vcState.activeVidIdx];
                const h = cur && cur.hits && cur.hits[Number(sel.dataset.vcHitAct)];
                if (h && h.track === trk) sel.value = actVal;
              });
              syncRepairSummaryDom();
              if (updated > 0) G.toast(`已将全部视频共 ${updated} 处${trk === "speech" ? "语音" : "画面"}违规项统一设为「${btn.textContent.replace(/^语音全设|^画面全设/, "")}」`);
            };
          });

          const btnExportBatch = root.querySelector("#vcBtnExportBatch");
          if (btnExportBatch) {
            btnExportBatch.onclick = async () => {
              const items = (_vcState.report && _vcState.report.items) || [];
              if (!items.length || _vcState.exporting) return;
              _vcState.exporting = true;
              paint();
              try {
                const r = await G.rpc("video_compliance_export_batch", { items });
                if (r && r.ok && Array.isArray(r.outputs)) {
                  const mapBySrc = new Map(r.outputs.map((o) => [o.video_path, o.output_path]));
                  items.forEach((it) => {
                    if (mapBySrc.has(it.video_path)) it.repaired_path = mapBySrc.get(it.video_path);
                  });
                  _vcState.previewMode = "repaired";
                  G.toast(`批量修复完成：已成功导出 ${r.succeeded}/${r.total} 条合规视频`);
                }
              } catch (err) {
                G.toast("批量生成修复视频失败：" + (err.message || err), "error");
              } finally {
                _vcState.exporting = false;
                paint();
              }
            };
          }

          const btnSendBatch = root.querySelector("#vcBtnSendBatchToUncut");
          if (btnSendBatch) {
            btnSendBatch.onclick = async () => {
              const items = (_vcState.report && _vcState.report.items) || [];
              const repPaths = items.map((it) => it && it.repaired_path).filter(Boolean);
              if (repPaths.length && window.GuaShenjiTools && window.GuaShenjiTools.sendLocalVideosToFissionTab) {
                closeModal();
                await window.GuaShenjiTools.sendLocalVideosToFissionTab(repPaths);
              }
            };
          }

          const btnExport = root.querySelector("#vcBtnExportFixed");
          if (btnExport) {
            btnExport.onclick = async () => {
              const items = (_vcState.report && _vcState.report.items) || [];
              const cur = items[_vcState.activeVidIdx];
              if (!cur || _vcState.exporting) return;
              _vcState.exporting = true;
              paint();
              try {
                const r = await G.rpc("video_compliance_export", {
                  video_path: cur.video_path,
                  hits: cur.hits || [],
                });
                if (r && r.ok && r.output_path) {
                  cur.repaired_path = r.output_path;
                  _vcState.previewMode = "repaired";
                  G.toast(`已导出合规修复视频：${r.filename}`);
                }
              } catch (err) {
                G.toast("生成修复视频失败：" + (err.message || err), "error");
              } finally {
                _vcState.exporting = false;
                paint();
              }
            };
          }

          const btnRev = root.querySelector("#vcBtnRevealRepaired");
          if (btnRev) {
            btnRev.onclick = () => {
              const cur = ((_vcState.report && _vcState.report.items) || [])[_vcState.activeVidIdx];
              if (cur && cur.repaired_path) {
                G.rpc("reveal_file", { path: cur.repaired_path }, { silent: true }).catch(() => {});
              }
            };
          }
          const btnToUncut = root.querySelector("#vcBtnSendRepairedToUncut");
          if (btnToUncut) {
            btnToUncut.onclick = async () => {
              const cur = ((_vcState.report && _vcState.report.items) || [])[_vcState.activeVidIdx];
              if (cur && cur.repaired_path && window.GuaShenjiTools && window.GuaShenjiTools.sendLocalVideosToFissionTab) {
                closeModal();
                await window.GuaShenjiTools.sendLocalVideosToFissionTab([cur.repaired_path]);
              }
            };
          }
        };

        _vcState._activePaint = paint;
        if (!_vcState._dropBound && typeof G.onEvent === "function") {
          _vcState._dropBound = true;
          G.onEvent((typeOrEvt, maybeData) => {
            const t = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
            if (t !== "native_files_dropped") return;
            const mb = document.getElementById("modalBackdrop");
            const activeRoot = document.getElementById("vcModalMountRoot");
            if (!mb || mb.hidden || !activeRoot || _vcState.tab !== "video") return;
            const d = typeof typeOrEvt === "string" ? maybeData : (typeOrEvt && (typeOrEvt.data || typeOrEvt)) || {};
            const dropped = (Array.isArray(d.paths) ? d.paths : []).filter((p) =>
              /\.(mp4|mov|mkv|avi|webm|m4v)$/i.test(String(p || ""))
            );
            if (!dropped.length) return;
            const merged = [..._vcState.videos];
            dropped.forEach((f) => {
              if (f && !merged.includes(f)) merged.push(f);
            });
            _vcState.videos = merged.slice(0, 50);
            _vcState.previewMode = "orig";
            if (typeof _vcState._activePaint === "function") _vcState._activePaint();
            G.toast(`已拖入 ${dropped.length} 条待检视频（共 ${_vcState.videos.length} 条）`);
          });
        }
        paint();
      },
    });
  }

  let _modalsInited = false;

  /* ==================== Init Modal Triggers ==================== */
  function init() {
    if (_modalsInited) return;
    const backdrop = document.getElementById("modalBackdrop");
    if (!backdrop) return;
    _modalsInited = true;
    const closeBtn = document.getElementById("btnCloseModal");
    if (closeBtn) closeBtn.addEventListener("click", closeModal);
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop || e.target.closest("[data-close-modal]")) {
        closeModal();
      }
    });
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !backdrop.hidden) closeModal();
    });

    const bindClick = (id, fn) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("click", fn);
    };

    bindClick("btnOpenModelCenter", () => openModelCenterModal("doubao"));
    bindClick("btnOpenDoubaoPool", openDoubaoPoolModal);
    bindClick("btnOpenModels", openModelsModal);
    bindClick("balanceStatusPill", openModelsModal);
    bindClick("btnOpenVoiceClone", openVoiceCloneModal);
    bindClick("mcpStatusPill", openMcpModal);
    bindClick("btnOpenRecover", openRecoverModal);
    bindClick("btnOpenCtaKeywords", openCtaKeywordsModal);
    bindClick("btnOpenPresets", openPresetsModal);
    bindClick("btnNavPresets", openPresetsModal);
    bindClick("btnFooterPresets", openPresetsModal);
    bindClick("btnNavCompliance", openComplianceModal);
    bindClick("btnFooterCompliance", openComplianceModal);

    const btnSubStudio = document.getElementById("btnOpenStyleStudioSub");
    if (btnSubStudio) btnSubStudio.addEventListener("click", openPresetsModal);
    const inlineSwatch = document.getElementById("inlineSubSwatch");
    if (inlineSwatch) inlineSwatch.addEventListener("click", openPresetsModal);
    const btnSubFont = document.getElementById("btnPickSubtitleFont");
    if (btnSubFont) btnSubFont.addEventListener("click", () => openVisualFontPickerModal("subtitle"));
    const btnTitleFont = document.getElementById("btnPickTitleFont");
    if (btnTitleFont) btnTitleFont.addEventListener("click", () => openVisualFontPickerModal("title"));

    ensureFontsLoaded();
  }

  window.GuaModals = {
    init,
    openModal,
    closeModal,
    ensureFontsLoaded,
    resolveFontLabel,
    vectorStrokeStyle,
    renderSubtitlePreviewHtml,
    renderCartGuideBadgeHtml,
    openVisualFontPickerModal,
    openPresetsModal,
    openProductDetailModal,
    openTitleVariantsModal,
    openSlotShotsModal,
    openModelCenterModal,
    openDoubaoPoolModal,
    openModelsModal,
    openVoiceCloneModal,
    openMcpModal,
    openRecoverModal,
    openProductModal,
    openCtaKeywordsModal,
    openComplianceModal,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
