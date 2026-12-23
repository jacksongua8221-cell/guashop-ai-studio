/* ==========================================================================
   瓜瓜带货大师 · 4步全玩法傻瓜向导与双模式切换控制器 (studio-wizard.js)
   Covers all 5 production workflows without MCP:
     1) AI 爆款复刻 (clone)        — Stage A/B 15-grid gate -> H3 -> clean shot auto-ingest
     2) AI 脚本直生/短剧 (script_gen) — Persona & Scene cards -> Stage A/B 15-grid -> H3
     3) 6步智能混剪 (remix)        — Empty-pool guard -> 540p sample -> batch fission
     4) 真人口播视频插画 (illustration) — Spoken selling-point cutaway table -> 75% B-Roll
     5) 零视频费九宫格图文 (video_story) — AI 9:16 3x3 lock-face grid -> 9-panel Ken Burns
     + Step 4 Unified 8s Fast Recompose & Finalize Cache Cleanup
   ========================================================================== */
(function () {
  "use strict";

  const wizState = {
    uiView: "wizard", // "wizard" | "pro"
    step: 1,
    workflow: "clone", // "clone" | "script_gen" | "remix" | "illustration" | "video_story"
    fidelity: "keep_1to1_aligned",
    scriptGenre: "seed_6step",
    videoQuality: "1080p",
    remixSubmode: "formula_6",
    illusStyle: "fullscreen",
    refVideoPath: "",
    remixSourcePath: "",
    illusSourcePath: "",
    runRecord: null,
    storyGrid: null,
    remixPreviewData: null,
    illusPlanData: null,
    selectedBoardIdx: 0,
    selectedCellIdx: null, // 1-based cell index (1..15 or 1..9)
    finalVideoPath: "",
    finalCaptions: [],
    cacheRetained: true,
    handledJobIds: new Set(),
  };

  function el(id) {
    return document.getElementById(id);
  }

  /* ==================== Dual-Mode View Switcher ==================== */
  function setUiViewMode(mode, { persist = true, skipAutoSwitch = false } = {}) {
    const G = window.GuaShop;
    const isWiz = mode !== "pro";
    wizState.uiView = isWiz ? "wizard" : "pro";
    if (persist) {
      try {
        window.localStorage.setItem("guashop_ui_view", wizState.uiView);
      } catch (_e) {}
    }

    const btnWiz = el("btnViewWizard");
    const btnPro = el("btnViewPro");
    if (btnWiz) btnWiz.classList.toggle("is-active", isWiz);
    if (btnPro) btnPro.classList.toggle("is-active", !isWiz);

    const wizStage = el("wizardStage");
    const modeStage = el("modeStage");
    const topNav = el("topModeNav");
    const quickHubs = el("topQuickHubBtns");
    const fmtBar = el("globalFormatBar");
    const tlDock = el("multiTrackDock");

    if (wizStage) wizStage.hidden = !isWiz;
    if (modeStage) modeStage.hidden = isWiz;
    if (window.GuaRadarUncut && typeof window.GuaRadarUncut.syncEmbeddedVisibility === "function") {
      window.GuaRadarUncut.syncEmbeddedVisibility(isWiz ? false : undefined);
    }
    if (topNav) topNav.hidden = false;
    if (quickHubs) quickHubs.hidden = true;
    if (fmtBar) fmtBar.hidden = true;
    if (isWiz && tlDock) tlDock.hidden = true;

    if (isWiz) {
      if (G && G.state && G.state.activeJobStatus !== "running" && typeof G.resetJobFooterToIdle === "function") {
        G.resetJobFooterToIdle();
      }
      document.querySelectorAll("#topModeNav .mode-tab").forEach((b) => b.classList.remove("is-active"));
      const hdTitle = el("pageHeaderTitle");
      const hdSub = el("pageHeaderSub");
      if (hdTitle) hdTitle.textContent = "新手 4 步向导";
      if (hdSub) hdSub.textContent = "第1步先导入产品图（右键图片可设为主图/特点图/细节图），再进入 1:1 爆款复刻一键出片";
      syncAllFromAppState();
    } else if (!skipAutoSwitch && G && typeof G.switchMode === "function") {
      G.switchMode(wizState.workflow === "clone" ? "clone" : (G.state.settings.active_mode || "clone"), true);
    }
  }

  /* ==================== Step Navigation ==================== */
  function goToStep(stepNum) {
    const n = Math.max(1, Math.min(4, Number(stepNum) || 1));
    wizState.step = n;
    document.querySelectorAll("#wizStepsNav .wiz-step-pill").forEach((btn) => {
      const s = Number(btn.getAttribute("data-step"));
      btn.classList.toggle("is-active", s === n);
      btn.classList.toggle("is-done", s < n);
    });
    for (let i = 1; i <= 4; i += 1) {
      const pane = el(`wizPane${i}`);
      if (pane) pane.hidden = i !== n;
    }
    if (n === 1) renderStep1ProductAndPool();
    if (n === 2) renderStep2WorkflowForm();
    if (n === 3) renderStep3VerificationStage();
    if (n === 4) renderStep4PostStage();
  }

  /* ==================== Sync From Global App State ==================== */
  function syncAllFromAppState() {
    const G = window.GuaShop;
    if (!G) return;
    populateWizardDropdowns();
    updateContextBadges();
    renderStep1ProductAndPool();
    if (wizState.step === 2) renderStep2WorkflowForm();
    if (wizState.step === 3) renderStep3VerificationStage();
    if (wizState.step === 4) renderStep4PostStage();
  }

  function updateContextBadges() {
    const G = window.GuaShop;
    if (!G) return;
    const prod = G.getActiveProduct();
    const prodBadge = el("wizActiveProdBadge");
    if (prodBadge) {
      prodBadge.textContent = prod
        ? `当前商品：${prod.name || "未命名商品"}（${prod.ref_count || (prod.ref_images || []).length}图 · ${prod.total_shots || 0}镜）`
        : "当前商品：请先建档";
    }
    const engBadge = el("wizEngineReadyBadge");
    if (engBadge) {
      const dp = G.state.doubao_pool_state || {};
      const ms = G.state.models_state || {};
      const codexOk = Boolean(ms.codex_cli_ready || (ms.codex_cli && (ms.codex_cli.ready || ms.codex_cli.available)));
      const cloudImgOk = Array.isArray(ms.image) && ms.image.some((p) => p.has_key);
      if (dp.configured && dp.enabled && dp.takeover_all !== false) {
        const cntTxt = dp.total_accounts > 0 ? ` (${dp.available_accounts || 0}/${dp.total_accounts} 可用)` : "";
        engBadge.textContent = `三通道已接管：豆包账号池${cntTxt}`;
        engBadge.className = "card-tag tag-green";
      } else if (codexOk) {
        engBadge.textContent = "生图引擎：本机 Codex CLI 就绪";
        engBadge.className = "card-tag tag-green";
      } else if (cloudImgOk) {
        engBadge.textContent = "生图引擎：云端生图 API 就绪";
        engBadge.className = "card-tag tag-blue";
      } else {
        engBadge.textContent = "生图未配置（点右上角「模型」一键接入）";
        engBadge.className = "card-tag tag-amber";
        engBadge.style.cursor = "pointer";
        engBadge.onclick = () => {
          if (window.GuaModals && typeof window.GuaModals.openModelCenterModal === "function") {
            window.GuaModals.openModelCenterModal("doubao");
          }
        };
      }
    }
  }

  function populateWizardDropdowns() {
    const G = window.GuaShop;
    if (!G) return;
    const personas = (G.state.presets && G.state.presets.personas) || [
      { id: "mom_warm", label: "亲切通勤宝妈" },
      { id: "reviewer_pro", label: "干练测评达人" },
      { id: "shop_owner", label: "真实源头店长" },
      { id: "commuter_youth", label: "户外骑行青年" },
    ];
    const scenes = (G.state.presets && G.state.presets.scenes) || [
      { id: "winter_street", label: "冬日街头通勤" },
      { id: "cozy_home", label: "暖光温馨居家" },
      { id: "unbox_desk", label: "微距开箱测评台" },
      { id: "factory_store", label: "源头仓库实拍" },
    ];

    ["selWizPersonaPreset", "selWizStoryPersona"].forEach((id) => {
      const s = el(id);
      if (!s) return;
      const prev = s.value;
      s.innerHTML = personas.map((p) => `<option value="${G.escapeHtml(p.id)}">${G.escapeHtml(p.label)}</option>`).join("");
      if (prev && personas.some((p) => p.id === prev)) s.value = prev;
    });

    ["selWizScenePreset", "selWizStoryScene"].forEach((id) => {
      const s = el(id);
      if (!s) return;
      const prev = s.value;
      s.innerHTML = scenes.map((sc) => `<option value="${G.escapeHtml(sc.id)}">${G.escapeHtml(sc.label)}</option>`).join("");
      if (prev && scenes.some((sc) => sc.id === prev)) s.value = prev;
    });

    const voices = (G.state.voices_state && G.state.voices_state.voices) || [];
    ["selWizVoiceId", "selWizStoryVoice"].forEach((id) => {
      const s = el(id);
      if (!s || !voices.length) return;
      s.innerHTML = voices
        .map((v) => `<option value="${G.escapeHtml(v.id)}">${G.escapeHtml(v.name || v.id)}</option>`)
        .join("");
      if (G.state.settings.voice_id) s.value = G.state.settings.voice_id;
    });

    const subPresets = (G.state.presets && G.state.presets.subtitles) || {};
    const selSub = el("selWizSubPreset");
    if (selSub) {
      const entries = Array.isArray(subPresets) ? subPresets : Object.values(subPresets);
      selSub.innerHTML = entries
        .map((p) => `<option value="${G.escapeHtml(p.id)}">${G.escapeHtml(p.name || p.label || p.id)}</option>`)
        .join("");
      selSub.value = G.state.settings.subtitle_preset || "ecom_yellow";
    }

    const fonts = (G.state.fonts_state && G.state.fonts_state.items) || [];
    const selFont = el("selWizSubFont");
    if (selFont && fonts.length) {
      selFont.innerHTML = fonts
        .map((f) => `<option value="${G.escapeHtml(f.family)}">${G.escapeHtml(f.display_name || f.name || f.family)}</option>`)
        .join("");
      selFont.value = G.state.settings.subtitle_font || fonts[0].family;
    }

    const bgms = G.state.bgm_list || [];
    const selBgm = el("selWizBgm");
    if (selBgm) {
      selBgm.innerHTML =
        `<option value="">内置爆款律动配乐（自动卡痛点切入）</option>` +
        bgms.map((b) => `<option value="${G.escapeHtml(b.path)}">${G.escapeHtml(b.name)}</option>`).join("");
      if (G.state.settings.bgm_path) selBgm.value = G.state.settings.bgm_path;
    }
  }

  /* ==================== STEP 1: Product & 6-Slot Pool ==================== */
  function resolveImgRoleMeta(ref, idx) {
    const rawRole = String((ref && ref.img_role) || "").toLowerCase();
    const rawLbl = String((ref && ref.label) || "").trim();
    if (idx === 0 || rawRole === "hero" || rawLbl.includes("主图")) {
      return { role: "hero", cls: "is-hero", text: rawLbl && !rawLbl.includes("细节") && !rawLbl.includes("特点") ? `${rawLbl.replace(/^\s*/, "")}` : "主图" };
    }
    if (rawRole === "feature" || rawLbl.includes("特点") || rawLbl.includes("卖点") || rawLbl.includes("功能")) {
      return { role: "feature", cls: "is-feature", text: `${rawLbl || "特点图"}` };
    }
    if (rawRole === "spec" || rawLbl.includes("规格") || rawLbl.includes("背面") || rawLbl.includes("参数") || rawLbl.includes("内页") || rawLbl.includes("内里")) {
      return { role: "spec", cls: "is-spec", text: `${rawLbl || "规格/背面图"}` };
    }
    if (rawRole === "package" || rawLbl.includes("包装") || rawLbl.includes("配件") || rawLbl.includes("礼盒")) {
      return { role: "package", cls: "is-package", text: `${rawLbl || "包装配件图"}` };
    }
    return { role: "detail", cls: "is-detail", text: `${rawLbl || "细节图"}` };
  }

  function renderStep1ProductAndPool() {
    const G = window.GuaShop;
    if (!G) return;
    const prod = G.getActiveProduct();
    updateContextBadges();

    const strip = el("wizProdImgStrip");
    if (strip) {
      const refs = (prod && prod.ref_images) || [];
      if (!refs.length) {
        strip.innerHTML = `
          <div style="width:100%; padding:14px 12px; text-align:center; color:var(--ink-secondary); font-size:12px; line-height:1.65;">
            <div style="font-weight:700; color:#1E40AF; margin-bottom:2px;">请先上传本产品图片（支持多张图，放进同一个文件夹直接导入即可）</div>
            <div class="bar-label">点击右上角「导入产品图文件夹」或直接把文件夹 / 多张图片拖入此虚线框；上传后<strong>右键点击图片</strong>可设为特点图、细节图、主图</div>
          </div>`;
      } else {
        strip.innerHTML = refs
          .map((r, idx) => {
            const imgPath = r.path || r.clean_path || "";
            const meta = resolveImgRoleMeta(r, idx);
            return `
              <div class="wiz-img-thumb ${idx === 0 ? "is-hero-card" : ""}"
                   data-prod-img-id="${G.escapeHtml(r.id || "")}"
                   data-prod-id="${G.escapeHtml((prod && prod.id) || "")}"
                   data-img-path="${G.escapeHtml(imgPath)}"
                   data-img-role="${G.escapeHtml(meta.role)}"
                   data-img-label="${G.escapeHtml(r.label || meta.text)}"
                   title="当前标签：${G.escapeHtml(meta.text)}（点击鼠标右键可设为：主图 / 特点图 / 细节图 / 规格图，双击放大预览）">
                <img src="${G.escapeHtml(G.fileUrl(imgPath))}" alt="" />
                <span class="wiz-img-rc-hint">右键设标签</span>
                <span class="wiz-img-clean-tag ${meta.cls}">${G.escapeHtml(meta.text)}</span>
              </div>`;
          })
          .join("");
      }
    }

    if (prod) {
      const nEl = el("inpWizProdName");
      const ptsEl = el("txtWizProdPoints");
      const painEl = el("inpWizProdPain");
      const ctaEl = el("inpWizProdCta");
      if (nEl && document.activeElement !== nEl) nEl.value = prod.name || "";
      if (ptsEl && document.activeElement !== ptsEl) ptsEl.value = (prod.selling_points || []).join("\n");
      if (painEl && document.activeElement !== painEl) painEl.value = prod.pain_points || "";
      if (ctaEl && document.activeElement !== ctaEl) ctaEl.value = prod.cta_offer || "";
    }

    const totalShots = Number((prod && prod.total_shots) || 0);
    const slotCounts = (prod && prod.slot_counts) || {};
    const banner = el("wizShotReadinessBanner");
    if (banner) {
      if (totalShots > 0) {
        banner.className = "wiz-readiness-banner is-ok";
        banner.textContent = `本商品已储备 ${totalShots} 条无字净片与实拍视频镜头，可直接进入下一步配置 1:1 爆款复刻。`;
      } else {
        banner.className = "wiz-readiness-banner is-warn";
        banner.textContent = `当前商品镜头库为 0 条视频镜头：可直接点击右下角「下一步」进入 1:1 爆款复刻，也可先导入实拍视频拆镜备用。`;
      }
    }

    const slotGrid = el("wizSlotSummaryGrid");
    if (slotGrid) {
      slotGrid.innerHTML = G.SIX_SLOTS.map((sl) => {
        const cnt = Number(slotCounts[sl.id] || 0);
        return `
          <div class="wiz-slot-box">
            <span>${G.escapeHtml(sl.label)}</span>
            <strong style="color:${cnt > 0 ? "var(--accent-green-ink)" : "var(--ink-muted)"};">${cnt} 条</strong>
          </div>`;
      }).join("");
    }
  }

  /* ==================== STEP 2: 5 Production Workflows ==================== */
  function selectWorkflow(wf) {
    wizState.workflow = wf;
    document.querySelectorAll("#wizWorkflowCards .wiz-wf-card").forEach((c) => {
      c.classList.toggle("is-active", c.getAttribute("data-wf") === wf);
    });
    renderStep2WorkflowForm();
  }

  function renderStep2WorkflowForm() {
    const G = window.GuaShop;
    if (!G) return;
    populateWizardDropdowns();
    const prod = G.getActiveProduct();
    const totalShots = Number((prod && prod.total_shots) || 0);
    const wf = wizState.workflow;

    const cfgAi = el("wizCfgAiVideo");
    const cfgRmx = el("wizCfgRemix");
    const cfgIll = el("wizCfgIllustration");
    const cfgSto = el("wizCfgStory");
    if (cfgAi) cfgAi.hidden = !(wf === "clone" || wf === "script_gen");
    if (cfgRmx) cfgRmx.hidden = wf !== "remix";
    if (cfgIll) cfgIll.hidden = wf !== "illustration";
    if (cfgSto) cfgSto.hidden = wf !== "video_story";

    const runBtn = el("btnWizRunStep2");

    if (wf === "clone" || wf === "script_gen") {
      const isClone = wf === "clone";
      if (el("wizCloneRefRow")) el("wizCloneRefRow").hidden = !isClone;
      if (el("wizCloneFidelityRow")) el("wizCloneFidelityRow").hidden = !isClone;
      if (el("wizScriptGenreRow")) el("wizScriptGenreRow").hidden = isClone;
      if (el("wizDirectScriptBox")) el("wizDirectScriptBox").hidden = isClone;
      const durSel = el("selWizDurationMode");
      if (durSel && !isClone && (durSel.value === "follow" || durSel.value === "plus_5")) {
        durSel.value = "custom_28";
      }
      if (runBtn) runBtn.textContent = "下一步：生成锁脸母卡与 15 宫格分镜图";
    } else if (wf === "remix") {
      const guard = el("wizRemixEmptyGuard");
      if (guard) {
        guard.hidden = totalShots > 0;
        guard.innerHTML =
          `<strong>当前商品镜头库为 0 条视频镜头，无法直接跑实拍混剪！</strong> ` +
          `请点此 <button type="button" class="btn btn-xs btn-primary" id="btnInlineIngestRmx">+ 导入手机实拍视频</button> ，` +
          `或者先切换到上方「AI 爆款复刻 / AI 九宫格视频图文」。`;
        const inBtn = el("btnInlineIngestRmx");
        if (inBtn) inBtn.onclick = () => G.importShotsIntoActiveProduct().then(renderStep2WorkflowForm);
      }
      if (el("wizRemixIntroRow")) el("wizRemixIntroRow").hidden = wizState.remixSubmode !== "keep_intro_xy";
      if (el("txtWizRemixScript") && !el("txtWizRemixScript").value.trim()) {
        el("txtWizRemixScript").value = G.state.settings.narration_text || "";
      }
      if (runBtn) runBtn.textContent = "下一步：合规检查并渲染 540p 样片预检";
    } else if (wf === "illustration") {
      const guard = el("wizIllusEmptyGuard");
      if (guard) {
        guard.hidden = totalShots > 0;
        guard.innerHTML =
          `<strong>当前商品镜头库为 0 条特写镜头！</strong> 真人口播插画需要从本品镜头库抽取卖点特写贴画。` +
          `请先 <button type="button" class="btn btn-xs btn-primary" id="btnInlineIngestIll">+ 导入实拍特写视频</button> 或先跑 1 条 AI 复刻沉淀净片。`;
        const inBtn = el("btnInlineIngestIll");
        if (inBtn) inBtn.onclick = () => G.importShotsIntoActiveProduct().then(renderStep2WorkflowForm);
      }
      if (runBtn) runBtn.textContent = "下一步：分析口播台词与特写切镜预检表";
    } else if (wf === "video_story") {
      if (el("txtWizStoryScript") && !el("txtWizStoryScript").value.trim()) {
        el("txtWizStoryScript").value = G.state.settings.narration_text || "";
      }
      if (runBtn) runBtn.textContent = "下一步：AI 一键生成 9:16 锁脸九宫格故事图";
    }
  }

  /* ==================== Execute Step 2 -> Enter Step 3 ==================== */
  async function executeStep2Precheck() {
    const G = window.GuaShop;
    if (!G) return;
    const prod = G.getActiveProduct();
    if (!prod) {
      G.toast("请先在第 1 步创建或选择商品", true);
      goToStep(1);
      return;
    }
    const wf = wizState.workflow;

    if (wf === "clone" || wf === "script_gen") {
      if (wf === "clone" && !wizState.refVideoPath) {
        G.toast("请先选择一条要模仿的同行参考爆款视频", true);
        return;
      }
      const durVal = (el("selWizDurationMode") && el("selWizDurationMode").value) || "follow";
      let duration_mode = "follow";
      let custom_duration_sec = 28;
      if (durVal === "plus_5") duration_mode = "plus_5";
      else if (durVal.startsWith("custom_")) {
        duration_mode = "custom";
        custom_duration_sec = Number(durVal.split("_")[1] || 28);
      } else if (wf === "script_gen") {
        duration_mode = "custom";
        custom_duration_sec = 28;
      }
      const personaPreset = (el("selWizPersonaPreset") && el("selWizPersonaPreset").value) || "mom_warm";
      const scenePreset = (el("selWizScenePreset") && el("selWizScenePreset").value) || "cozy_home";

      G.toast("正在生成锁脸/锁品母卡与 15 宫格分镜图...");
      try {
        const job = await G.rpc("clone_prepare_storyboards", {
          product_id: prod.id,
          submode: wf === "clone" ? "video_clone" : "script_direct",
          ref_video: wf === "clone" ? wizState.refVideoPath : "",
          script_fidelity: wizState.fidelity,
          script_genre: wizState.scriptGenre,
          user_script: wf === "script_gen" ? (el("txtWizDirectScript").value || "").trim() : "",
          person_mode: "ai_new",
          scene_mode: "ai_new",
          persona_preset: personaPreset,
          scene_preset: scenePreset,
          duration_mode,
          custom_duration_sec,
          video_quality: wizState.videoQuality,
          pause_on_storyboard: true,
          async_job: true,
        });
        if (job && job.run_id) {
          wizState.runRecord = job;
          goToStep(3);
        }
      } catch (err) {
        handleEngineError(err);
      }
      return;
    }

    if (wf === "remix") {
      const check = await G.rpc("check_shot_pool", { product_id: prod.id });
      if (!check.ready) {
        G.toast(check.message, true);
        renderStep2WorkflowForm();
        return;
      }
      if (wizState.remixSubmode === "keep_intro_xy" && !wizState.remixSourcePath) {
        G.toast("保留原视频开头模式请先选择一条源视频", true);
        return;
      }
      const baseCopy = (el("txtWizRemixScript").value || "").trim();
      const cnt = Math.max(1, Number(el("inpWizRemixCount").value || 3));
      const voiceId = (el("selWizVoiceId") && el("selWizVoiceId").value) || G.state.settings.voice_id;
      G.toast("正在生成防重文案并渲染 540p 极速样片预检...");
      const fiss = await G.rpc("fission_copy", { product_id: prod.id, base_copy: baseCopy, count: cnt });
      const patchSt = {
        remix_submode: wizState.remixSubmode,
        keep_source_video: wizState.remixSourcePath,
        keep_start_sec: Number(el("inpWizKeepStart").value || 0),
        keep_end_sec: Number(el("inpWizKeepEnd").value || 4.5),
        voice_id: voiceId,
        narration_text: fiss.scripts[0] || baseCopy,
        narration_batch_items: fiss.scripts,
        batch_count: cnt,
      };
      const prev = await G.rpc("render_preview", {
        product_id: prod.id,
        preview_res: "540p",
        settings: patchSt,
        scripts: [fiss.scripts[0]],
        async_job: false,
      });
      wizState.remixPreviewData = { scripts: fiss.scripts, preview: prev, check };
      goToStep(3);
      return;
    }

    if (wf === "illustration") {
      const check = await G.rpc("check_shot_pool", { product_id: prod.id });
      if (!check.ready) {
        G.toast(check.message, true);
        renderStep2WorkflowForm();
        return;
      }
      if (!wizState.illusSourcePath) {
        G.toast("请先选择一条真人出镜口播原视频", true);
        return;
      }
      G.toast("正在识别真人口播台词并规划特写切镜时间表...");
      const plan = await G.rpc("illustration_preview_cutaways", {
        product_id: prod.id,
        source_video: wizState.illusSourcePath,
        keep_intro_sec: Number(el("inpWizIllusIntroSec").value || 4.5),
        ratio_pct: 75,
      });
      wizState.illusPlanData = plan;
      goToStep(3);
      return;
    }

    if (wf === "video_story") {
      const scriptTxt = (el("txtWizStoryScript").value || "").trim();
      const personaPreset = (el("selWizStoryPersona") && el("selWizStoryPersona").value) || "mom_warm";
      const scenePreset = (el("selWizStoryScene") && el("selWizStoryScene").value) || "cozy_home";
      const voiceId = (el("selWizStoryVoice") && el("selWizStoryVoice").value) || G.state.settings.voice_id;
      await G.rpc("save_settings", { settings: { voice_id: voiceId, narration_text: scriptTxt } }, { silent: true });
      G.toast("正在调用生图通道生成 9:16 锁脸 3×3 九宫格带货故事图...");
      try {
        const res = await G.rpc("story_generate_3x3_grid", {
          product_id: prod.id,
          narration_text: scriptTxt,
          persona_preset: personaPreset,
          scene_preset: scenePreset,
          async_job: true,
        });
        if (res && res.grid_path) {
          wizState.storyGrid = res;
          goToStep(3);
        }
      } catch (err) {
        handleEngineError(err);
      }
    }
  }

  function handleEngineError(err) {
    const G = window.GuaShop;
    const msg = String((err && err.message) || err || "执行失败");
    if (G) G.toast(msg, true);
    if (msg.includes("豆包账号池")) {
      const dpBtn = el("btnOpenDoubaoPool");
      if (dpBtn) dpBtn.click();
      return;
    }
    if (msg.includes("模型池") || msg.includes("API Key") || msg.includes("生图引擎")) {
      const openBtn = el("btnOpenModels");
      if (openBtn) openBtn.click();
    }
  }

  /* ==================== STEP 3: Free Pre-Flight Verification ==================== */
  function renderStep3VerificationStage() {
    const G = window.GuaShop;
    if (!G) return;
    const body = el("wizStep3Body");
    const titleEl = el("wizStep3Title");
    const badgeEl = el("wizStep3CostBadge");
    const btnGo = el("btnWizConfirmProduce");
    const redrawBar = el("wizGridRedrawBar");
    if (redrawBar) redrawBar.hidden = wizState.selectedCellIdx === null;
    if (!body) return;

    const wf = wizState.workflow;

    if (wf === "clone" || wf === "script_gen") {
      const rec = wizState.runRecord;
      if (!rec || !Array.isArray(rec.variants) || !rec.variants.length) {
        body.innerHTML = `<div class="bar-label" style="padding:24px;">尚未生成 15 宫格分镜图，请先返回第 2 步点击生成。</div>`;
        return;
      }
      const v0 = rec.variants[0];
      const dp = G.state.doubao_pool_state || {};
      const useDp = Boolean(dp.configured && dp.enabled && dp.takeover_all !== false);
      const est = Number(rec.video_cost_estimate_yuan || 0).toFixed(2);
      if (titleEl) titleEl.textContent = "验看锁脸母卡与 15 宫格分镜图（点任意格可局部重绘）";
      if (badgeEl) {
        badgeEl.textContent = useDp
          ? `豆包账号池直驱（剩余可用 ${dp.available_accounts || 0}/${dp.total_accounts || 0} 个号 · Seedance 2.0 无水印）`
          : `分镜画面待确认 · 确认后预计消耗视频接口约 ¥${est}`;
      }
      if (btnGo) {
        btnGo.textContent = useDp
          ? `全部宫格满意 · 调用豆包账号池并发生成无水印成片`
          : `全部宫格满意 · 并发生成 H3 视频并合成成片 (约 ¥${est})`;
      }

      let anchorsHtml = "";
      if (rec.persona_anchor_path || rec.product_anchor_path) {
        anchorsHtml = `
          <div class="wiz-anchor-row">
            <strong style="font-size:12px; color:var(--ink-primary);">Stage A 已锁定全片统一锚点：</strong>
            ${
              rec.persona_anchor_path
                ? `<div class="wiz-anchor-card"><img src="${G.escapeHtml(G.fileUrl(rec.persona_anchor_path) + "&t=" + Date.now())}" alt="" /><div><div style="font-size:12px;font-weight:700;">中国主播与场景母卡</div><div class="bar-label">跨段五官穿搭100%一致</div></div></div>`
                : ""
            }
            ${
              rec.product_anchor_path
                ? `<div class="wiz-anchor-card"><img src="${G.escapeHtml(G.fileUrl(rec.product_anchor_path) + "&t=" + Date.now())}" alt="" /><div><div style="font-size:12px;font-weight:700;">商品净底结构母卡</div><div class="bar-label">零外模脸 · 零促销字污染</div></div></div>`
                : ""
            }
          </div>`;
      }

      const boardsHtml = (v0.segments || [])
        .map((seg, sIdx) => {
          const url = seg.storyboard_path ? G.fileUrl(seg.storyboard_path) + (seg.storyboard_path.includes("?") ? "&v=" : "?v=") + (seg.redraw_count || 0) + "_" + Date.now() : "";
          const spoken = (seg.shots || []).map((s) => s.spoken_line || "").filter(Boolean).join("，");
          const cells = Array.from({ length: 15 }, (_, cIdx) => {
            const cellNum = cIdx + 1;
            const isSel = wizState.selectedBoardIdx === sIdx && wizState.selectedCellIdx === cellNum;
            return `<div class="grid-15-cell has-sheet ${isSel ? "is-selected" : ""}" data-wiz-board="${sIdx}" data-wiz-cell="${cellNum}" title="点击重绘第 ${sIdx + 1} 段 · 第 ${cellNum} 格"><span class="cell-badge">${String(cellNum).padStart(2, "0")}</span></div>`;
          }).join("");
          return `
            <div class="board-unit">
              <div class="board-unit-hd">
                <span class="board-unit-title">第 ${sIdx + 1} 段 (${seg.duration_sec}s · 3×5 十五宫格)</span>
                <span class="card-tag tag-green">已就绪</span>
              </div>
              <div class="grid-15-matrix" style="background-image:url('${G.escapeHtml(url)}');">${cells}</div>
              <div class="bar-label" style="line-height:1.45;">口播：${G.escapeHtml(spoken)}</div>
            </div>`;
        })
        .join("");

      body.innerHTML = `${anchorsHtml}<div class="storyboard-boards-row">${boardsHtml}</div>`;
      bindStep3GridCellClicks(false);
      return;
    }

    if (wf === "video_story") {
      const sg = wizState.storyGrid;
      if (!sg || !sg.grid_path) {
        body.innerHTML = `<div class="bar-label" style="padding:24px;">尚未生成九宫格故事图，请返回第 2 步点击生成。</div>`;
        return;
      }
      if (titleEl) titleEl.textContent = "9:16 锁脸 3×3 九宫格故事图预检（点击 01–09 任意格可单格重绘）";
      if (badgeEl) badgeEl.textContent = "本地推拉运镜合成模式";
      if (btnGo) btnGo.textContent = "九宫格满意 · 自动裁 9 镜呼吸推拉合成 MP4";

      const gUrl = G.fileUrl(sg.grid_path) + (sg.grid_path.includes("?") ? "&t=" : "?t=") + Date.now();
      const cells9 = Array.from({ length: 9 }, (_, idx) => {
        const num = idx + 1;
        const isSel = wizState.selectedCellIdx === num;
        return `<div class="grid-15-cell has-sheet ${isSel ? "is-selected" : ""}" data-wiz-board="0" data-wiz-cell="${num}" title="点击重绘第 ${num} 格"><span class="cell-badge">0${num}</span></div>`;
      }).join("");

      body.innerHTML = `
        <div style="display:flex; gap:16px; align-items:flex-start; flex-wrap:wrap;">
          <div class="grid-9-matrix" style="background-image:url('${G.escapeHtml(gUrl)}');">${cells9}</div>
          <div style="flex:1; min-width:260px; display:flex; flex-direction:column; gap:8px;">
            <div style="font-size:13px; font-weight:700; color:var(--ink-primary);">已自动预裁切为 ${sg.panel_count || 9} 张高清 9:16 竖屏单镜（偶数像素无白边）</div>
            <div class="bar-label">同步配音文案（可直接微调文字）：</div>
            <textarea class="ctrl-textarea" id="txtWizStep3StoryCopy" rows="6">${G.escapeHtml(sg.narration_text || "")}</textarea>
            <div class="bar-label">点击左侧九宫格中任意一格（01–09）即可在上方弹出局部精修条，锁定其余 8 格单独重画该格！</div>
          </div>
        </div>`;
      bindStep3GridCellClicks(true);
      return;
    }

    if (wf === "remix") {
      const rmx = wizState.remixPreviewData;
      if (!rmx) {
        body.innerHTML = `<div class="bar-label" style="padding:24px;">尚未生成混剪预检样片，请返回第 2 步。</div>`;
        return;
      }
      if (titleEl) titleEl.textContent = `6 步智能混剪 540p 极速样片预检（共准备裂变 ${rmx.scripts.length} 条）`;
      if (badgeEl) badgeEl.textContent = `复用本品 ${rmx.check.total_shots} 条镜头 · 本地合成`;
      if (btnGo) btnGo.textContent = `样片节奏满意 · 正式批量导出 ${rmx.scripts.length} 条 1080p 超清 MP4`;

      const vUrl = rmx.preview && rmx.preview.video_path ? G.fileUrl(rmx.preview.video_path) + "&t=" + Date.now() : "";
      const scriptsHtml = rmx.scripts
        .map(
          (sc, i) => `
          <div class="seg-script-item">
            <div class="seg-script-hd"><span>防重裂变文案 #${i + 1}</span><span class="char-cnt">${sc.length} 字</span></div>
            <textarea rows="2" class="wiz-rmx-script-ed" data-idx="${i}">${G.escapeHtml(sc)}</textarea>
          </div>`
        )
        .join("");

      body.innerHTML = `
        <div style="display:grid; grid-template-columns:240px minmax(0,1fr); gap:14px; min-height:0;">
          <div class="wiz-video-box" style="min-height:320px;">
            <video src="${G.escapeHtml(vUrl)}" controls playsinline style="width:100%;height:100%;object-fit:contain;"></video>
          </div>
          <div style="display:flex; flex-direction:column; gap:8px; overflow-y:auto;">
            <div style="font-size:12.5px; font-weight:700;">已通过广告法违禁词净化的裂变脚本池（可直接编辑）：</div>
            ${scriptsHtml}
          </div>
        </div>`;
      return;
    }

    if (wf === "illustration") {
      const pl = wizState.illusPlanData;
      if (!pl) {
        body.innerHTML = `<div class="bar-label" style="padding:24px;">尚未分析口播视频，请返回第 2 步。</div>`;
        return;
      }
      if (titleEl) titleEl.textContent = `真人口播智能贴画切镜预检表（覆盖率 ${pl.coverage_pct}% · 单次原片露出 ≤${pl.max_continuous_source_sec}s）`;
      if (badgeEl) badgeEl.textContent = "100% 保留原片真人声音 · 本地合成";
      if (btnGo) btnGo.textContent = "切镜位置满意 · 立即合成带货视频插画 MP4";

      const rows = (pl.cutaways || [])
        .map(
          (c, i) => `
          <tr>
            <td class="tabular">${c.start_sec.toFixed(1)}s – ${c.end_sec.toFixed(1)}s</td>
            <td>${G.escapeHtml(c.spoken_text || "（口播过渡段）")}</td>
            <td><span class="card-tag tag-blue">${G.escapeHtml(c.slot_label)}</span></td>
            <td>${G.escapeHtml(c.shot_desc)}</td>
          </tr>`
        )
        .join("");

      body.innerHTML = `
        <div class="bar-label">前 ${pl.keep_intro_sec} 秒完整保留真人出镜建立信任，后段按卖点词自动切入以下本品特写镜头：</div>
        <table class="slot-table">
          <thead><tr><th>原片时间段</th><th>识别到的口播台词</th><th>匹配营销槽位</th><th>切入本品特写镜头</th></tr></thead>
          <tbody>${rows || `<tr><td colspan="4">未检出切镜区间</td></tr>`}</tbody>
        </table>`;
    }
  }

  function bindStep3GridCellClicks(is9Grid) {
    document.querySelectorAll("#wizStep3Body [data-wiz-cell]").forEach((cellEl) => {
      cellEl.addEventListener("click", () => {
        const bIdx = Number(cellEl.getAttribute("data-wiz-board") || 0);
        const cNum = Number(cellEl.getAttribute("data-wiz-cell") || 1);
        wizState.selectedBoardIdx = bIdx;
        wizState.selectedCellIdx = cNum;
        const bar = el("wizGridRedrawBar");
        const tag = el("wizSelectedCellTag");
        if (bar) bar.hidden = false;
        if (tag) {
          tag.textContent = is9Grid ? `九宫格 · 第 0${cNum} 格` : `第 ${bIdx + 1} 段 · 第 ${String(cNum).padStart(2, "0")} 格`;
        }
        renderStep3VerificationStage();
      });
    });
  }

  async function redrawSelectedGrid(singleCell) {
    const G = window.GuaShop;
    if (!G) return;
    const promptTxt = (el("inpWizCellPrompt").value || "").trim();
    const prod = G.getActiveProduct();
    if (wizState.workflow === "video_story" && wizState.storyGrid) {
      G.toast(singleCell ? `正在单格重绘九宫格第 ${wizState.selectedCellIdx} 格...` : "正在重绘整张九宫格...");
      try {
        const res = await G.rpc("story_redraw_3x3_grid", {
          product_id: prod.id,
          grid_path: wizState.storyGrid.grid_path,
          cell_index: singleCell ? wizState.selectedCellIdx : null,
          custom_instruction: promptTxt,
          async_job: false,
        });
        wizState.storyGrid.grid_path = res.grid_path;
        wizState.storyGrid.panel_paths = res.panel_paths;
        wizState.selectedCellIdx = null;
        renderStep3VerificationStage();
        G.toast("九宫格局部重绘完成！");
      } catch (err) {
        handleEngineError(err);
      }
      return;
    }

    if (wizState.runRecord && wizState.runRecord.run_id) {
      G.toast(singleCell ? `正在重绘第 ${wizState.selectedBoardIdx + 1} 段第 ${wizState.selectedCellIdx} 格...` : "正在重绘整张 15 宫格...");
      try {
        const res = await G.rpc("clone_redraw_storyboard", {
          run_id: wizState.runRecord.run_id,
          variant_idx: 0,
          segment_idx: wizState.selectedBoardIdx,
          cell_index: singleCell ? wizState.selectedCellIdx : null,
          custom_instruction: promptTxt,
        });
        const seg = wizState.runRecord.variants[0].segments[wizState.selectedBoardIdx];
        seg.storyboard_path = res.storyboard_path;
        seg.redraw_count = res.redraw_count;
        wizState.selectedCellIdx = null;
        renderStep3VerificationStage();
        G.toast("15 宫格重绘完成！");
      } catch (err) {
        handleEngineError(err);
      }
    }
  }

  /* ==================== Execute Step 3 -> Produce Final MP4 ==================== */
  async function confirmAndProduceStep3() {
    const G = window.GuaShop;
    if (!G) return;
    const prod = G.getActiveProduct();
    const wf = wizState.workflow;

    if (wf === "clone" || wf === "script_gen") {
      if (!wizState.runRecord || !wizState.runRecord.run_id) return;
      G.toast("已提交并发生成 H3 视频与真实录音棚音效合成，请查看底部实时进度条...");
      await G.rpc("clone_confirm_produce", {
        run_id: wizState.runRecord.run_id,
        async_job: true,
      });
      return;
    }

    if (wf === "video_story") {
      const copyEd = el("txtWizStep3StoryCopy");
      const narTxt = copyEd ? copyEd.value.trim() : (wizState.storyGrid && wizState.storyGrid.narration_text) || "";
      G.toast("正在将九宫格无损裁为 9 镜并合成平滑推拉与带货音效 MP4...");
      await G.rpc("produce_video_story", {
        product_id: prod.id,
        images: wizState.storyGrid ? [wizState.storyGrid.grid_path] : undefined,
        narration_text: narTxt,
        async_job: true,
      });
      return;
    }

    if (wf === "remix") {
      const scripts = Array.from(document.querySelectorAll(".wiz-rmx-script-ed"))
        .map((ta) => ta.value.trim())
        .filter(Boolean);
      G.toast(`正在批量合成 ${scripts.length || 1} 条 1080p 超清混剪成片...`);
      await G.rpc("produce_remix", {
        product_id: prod.id,
        scripts,
        settings: { batch_count: Math.max(1, scripts.length) },
        async_job: true,
      });
      return;
    }

    if (wf === "illustration") {
      const cnt = Math.max(1, Number((el("inpWizIllusCount") && el("inpWizIllusCount").value) || 1));
      G.toast("正在合成真人口播防重视频插画 MP4...");
      await G.rpc("produce_illustration", {
        product_id: prod.id,
        source_video: wizState.illusSourcePath,
        keep_intro_sec: Number((el("inpWizIllusIntroSec") && el("inpWizIllusIntroSec").value) || 4.5),
        ratio_pct: 75,
        style: wizState.illusStyle,
        count: cnt,
        async_job: true,
      });
    }
  }

  /* ==================== STEP 4: Instant 0-Cost Recompose & Finalize ==================== */
  function renderStep4PostStage() {
    const G = window.GuaShop;
    if (!G) return;
    populateWizardDropdowns();

    const vid = el("wizFinalVideo");
    const pathEl = el("wizFinalPathText");
    if (vid && wizState.finalVideoPath) {
      const u = G.fileUrl(wizState.finalVideoPath);
      vid.src = u + (u.includes("?") ? "&t=" : "?t=") + Date.now();
    }
    if (pathEl) {
      pathEl.textContent = wizState.finalVideoPath
        ? `成品路径：${wizState.finalVideoPath}`
        : "尚无已完成成片，请先完成前 3 步或从已有任务载入。";
    }

    const cacheBadge = el("wizFinalCacheBadge");
    if (cacheBadge) {
      cacheBadge.textContent = wizState.cacheRetained
        ? "无字底片已留存 · 支持改字幕/配乐快速重新导出"
        : "已定稿清理中间缓存 · 仅留唯一成品 MP4";
      cacheBadge.className = wizState.cacheRetained ? "card-tag tag-green" : "card-tag tag-blue";
    }

    const rescueBox = el("wizAudioRescueBox");
    if (rescueBox) {
      rescueBox.hidden = !(wizState.workflow === "clone" || wizState.workflow === "script_gen");
    }

    const capHost = el("wizCaptionList");
    if (capHost) {
      if (!wizState.finalCaptions.length) {
        capHost.innerHTML = `<div class="bar-label" style="padding:10px;">当前成片无独立时间轴字幕（或字幕已关闭），仍可在右侧秒调音效、BGM与顶部标题后重压！</div>`;
      } else {
        capHost.innerHTML = wizState.finalCaptions
          .map((c, idx) => {
            const s0 = Number(c.start ?? c.start_sec ?? 0).toFixed(1);
            const s1 = Number(c.end ?? c.end_sec ?? 0).toFixed(1);
            return `
              <div class="wiz-cap-row">
                <span class="wiz-cap-time">${s0}–${s1}s</span>
                <input type="text" class="ctrl-input wiz-cap-input" data-cap-idx="${idx}" value="${G.escapeHtml(c.text || "")}" />
              </div>`;
          })
          .join("");
      }
    }

    const st = G.state.settings || {};
    if (el("chkWizSubEnabled")) el("chkWizSubEnabled").checked = st.subtitle_enabled !== false;
    if (el("chkWizTopTitle")) el("chkWizTopTitle").checked = Boolean(st.titles_enabled);
    if (el("inpWizTitle1")) el("inpWizTitle1").value = (st.titles && st.titles[0]) || "";
    if (el("inpWizTitle2")) el("inpWizTitle2").value = (st.titles && st.titles[1]) || "";
    if (el("chkWizSfx")) el("chkWizSfx").checked = st.sfx_enabled !== false;
    if (el("inpWizSfxVol")) el("inpWizSfxVol").value = Number(st.sfx_volume_pct ?? 90);
    if (el("inpWizBgmVol")) el("inpWizBgmVol").value = Number(st.bgm_volume_pct ?? 22);
    if (el("chkWizCartArrow")) el("chkWizCartArrow").checked = !(st.cart_arrow && st.cart_arrow.enabled === false);
    if (el("chkWizBadges")) el("chkWizBadges").checked = st.selling_badges_enabled !== false;
  }

  async function runZeroCostRecompose() {
    const G = window.GuaShop;
    if (!G) return;
    if (!wizState.cacheRetained) {
      G.toast("该任务已执行定稿清理，净片缓存已删除；如需再出片请返回第 2 步运行。", true);
      return;
    }

    const editedCaps = wizState.finalCaptions.map((c, idx) => {
      const inp = document.querySelector(`.wiz-cap-input[data-cap-idx="${idx}"]`);
      return {
        ...c,
        text: inp ? inp.value.trim() : c.text,
      };
    });

    const settingsPatch = {
      subtitle_enabled: Boolean(el("chkWizSubEnabled") && el("chkWizSubEnabled").checked),
      subtitle_preset: (el("selWizSubPreset") && el("selWizSubPreset").value) || "ecom_yellow",
      subtitle_font: (el("selWizSubFont") && el("selWizSubFont").value) || "Microsoft YaHei",
      titles_enabled: Boolean(el("chkWizTopTitle") && el("chkWizTopTitle").checked),
      titles: [
        (el("inpWizTitle1") && el("inpWizTitle1").value.trim()) || "",
        (el("inpWizTitle2") && el("inpWizTitle2").value.trim()) || "",
        "",
      ],
      sfx_enabled: Boolean(el("chkWizSfx") && el("chkWizSfx").checked),
      sfx_volume_pct: Number((el("inpWizSfxVol") && el("inpWizSfxVol").value) || 90),
      bgm_path: (el("selWizBgm") && el("selWizBgm").value) || "",
      bgm_volume_pct: Number((el("inpWizBgmVol") && el("inpWizBgmVol").value) || 22),
      selling_badges_enabled: Boolean(el("chkWizBadges") && el("chkWizBadges").checked),
      cart_arrow: {
        ...(G.state.settings.cart_arrow || {}),
        enabled: Boolean(el("chkWizCartArrow") && el("chkWizCartArrow").checked),
      },
    };

    const runId =
      (wizState.workflow === "clone" || wizState.workflow === "script_gen") && wizState.runRecord
        ? wizState.runRecord.run_id
        : "";

    G.toast("正在重新压制字幕、花字与录音棚音效（原地覆盖原 MP4，不重跑视频）...");
    const res = await G.rpc("task_recompose_output", {
      run_id: runId,
      settings: settingsPatch,
      captions: editedCaps.length ? editedCaps : null,
    });
    wizState.finalVideoPath = res.output_path || wizState.finalVideoPath;
    if (Array.isArray(res.subtitles)) wizState.finalCaptions = res.subtitles;
    renderStep4PostStage();
    G.toast("成片已原地更新！");
  }

  async function finalizeAndCleanCache() {
    const G = window.GuaShop;
    if (!G) return;
    const runId = wizState.runRecord ? wizState.runRecord.run_id : "";
    const res = await G.rpc("task_finalize_cleanup", { run_id: runId });
    wizState.cacheRetained = false;
    renderStep4PostStage();
    G.toast(`已定稿并清理中间宫格与分段缓存（释放 ${res.released_mb || 0} MB），成品目录仅保留最终 MP4！`);
  }

  async function importProductFolder(createNew = false, explicitDir = "") {
    const G = window.GuaShop;
    if (!G) return;
    const prod = G.getActiveProduct();
    let folderPath = String(explicitDir || "").trim();
    if (!folderPath) {
      folderPath = await G.pickFolder({
        title: createNew
          ? "选择新产品的图片文件夹（自动用文件夹名建档并导入全部图片）"
          : "选择本产品的图片文件夹（自动导入文件夹内所有主图/特点图/细节图）",
      });
    }
    if (!folderPath) return;
    const res = await G.rpc("product_import_folder", {
      folder_path: folderPath,
      product_id: createNew ? "" : (prod && prod.id) || "",
      create_new: Boolean(createNew || !prod),
    });
    G.applyProductsState(res);
    renderStep1ProductAndPool();
    window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
    const cnt = Number(res.imported_count ?? ((res.product && res.product.ref_images && res.product.ref_images.length) || 0));
    G.toast(`已从文件夹导入 ${cnt} 张产品图！右键任意图片可设为「特点图 / 细节图 / 主图」`);
  }

  async function setProductImageTag(imageId, tagRole, customLabel = "", productId = "") {
    const G = window.GuaShop;
    if (!G || !imageId) return;
    const prod = G.getActiveProduct();
    const pid = productId || (prod && prod.id) || "";
    if (!pid) return;
    const res = await G.rpc("product_set_image_tag", {
      product_id: pid,
      image_id: imageId,
      tag_role: tagRole,
      label: customLabel,
    });
    G.applyProductsState(res);
    renderStep1ProductAndPool();
    window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
    const roleNames = {
      hero: "主图（已置顶为第一封面）",
      feature: "特点图（核心卖点特写）",
      detail: "细节图（材质局部特写）",
      spec: "规格 / 背面图",
      package: "包装 / 配件图",
    };
    G.toast(`已设为：${customLabel || roleNames[tagRole] || tagRole}`);
  }

  async function removeProductImage(imageId, productId = "") {
    const G = window.GuaShop;
    if (!G || !imageId) return;
    const prod = G.getActiveProduct();
    const pid = productId || (prod && prod.id) || "";
    if (!pid) return;
    const res = await G.rpc("product_remove_image", {
      product_id: pid,
      image_id: imageId,
      role: "product",
    });
    G.applyProductsState(res);
    renderStep1ProductAndPool();
    window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
    G.toast("已删除该张产品图片");
  }

  function previewProductImage(imgPath, label = "") {
    const G = window.GuaShop;
    if (!G || !imgPath) return;
    G.openModal({
      title: `产品高清图预览 · ${label || G.basename(imgPath)}`,
      width: "680px",
      bodyHtml: `
        <div style="display:flex; flex-direction:column; align-items:center; gap:10px;">
          <div style="max-height:70vh; width:100%; overflow:auto; display:flex; justify-content:center; background:#0F172A; border-radius:8px; padding:10px;">
            <img src="${G.escapeHtml(G.fileUrl(imgPath))}" alt="" style="max-width:100%; max-height:66vh; object-fit:contain; border-radius:4px;" />
          </div>
          <div class="bar-label" style="word-break:break-all;">本地路径：${G.escapeHtml(imgPath)}</div>
        </div>
      `,
      footerHtml: `<button type="button" class="btn btn-primary" data-close-modal="1">关闭预览</button>`,
    });
  }

  async function openProductImageFolder(productId = "") {
    const G = window.GuaShop;
    if (!G) return;
    const prod = G.getActiveProduct();
    const pid = productId || (prod && prod.id) || "";
    await G.rpc("product_open_image_folder", { product_id: pid }, { silent: true });
  }

  /* ==================== Listen to Async Jobs ==================== */
  function bindAsyncJobWatcher() {
    const G = window.GuaShop;
    if (!G || typeof G.onEvent !== "function") return;
    G.onEvent(async (typeOrEvt, maybeData) => {
      const evtType = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
      const job = typeof typeOrEvt === "string" ? maybeData : (typeOrEvt && typeOrEvt.data);
      if (evtType !== "job_updated" || !job) return;
      if (!job.id || wizState.handledJobIds.has(`${job.id}:${job.status}`)) return;

      if (job.status === "failed") {
        wizState.handledJobIds.add(`${job.id}:failed`);
        handleEngineError(job.error || "任务执行失败");
        return;
      }
      if (job.status !== "completed" || !job.result) return;
      wizState.handledJobIds.add(`${job.id}:completed`);
      const res = job.result;

      if (job.kind === "clone_storyboards") {
        wizState.runRecord = res;
        wizState.selectedCellIdx = null;
        if (window.GuaClone && typeof window.GuaClone.applyRunRecordToState === "function") {
          window.GuaClone.applyRunRecordToState(res);
        }
        if (wizState.uiView === "wizard") goToStep(3);
      } else if (job.kind === "story_grid_3x3") {
        wizState.storyGrid = res;
        wizState.selectedCellIdx = null;
        if (wizState.uiView === "wizard") goToStep(3);
      } else if (["clone_produce", "smart_remix", "illustration", "video_story"].includes(job.kind)) {
        const outs = res.outputs || [];
        if (outs.length) {
          wizState.finalVideoPath = outs[0];
          wizState.cacheRetained = res.cache_retained !== false;
          if (job.kind === "clone_produce") {
            wizState.runRecord = res;
            const v0 = (res.variants && res.variants[0]) || {};
            wizState.finalCaptions = v0.cached_subtitles || [];
          } else {
            const item0 = (res.items && res.items[0]) || {};
            wizState.finalCaptions = res.captions || item0.captions || [];
          }
          await G.refreshProductList().catch(() => {});
          updateContextBadges();
          if (wizState.uiView === "wizard") goToStep(4);
        }
      } else if (job.kind === "ingest_videos") {
        await G.refreshProductList().catch(() => {});
        renderStep1ProductAndPool();
      }
    });
  }

  /* ==================== Bind All DOM Events ==================== */
  function bindEvents() {
    const G = window.GuaShop;
    if (!G) return;

    // Topbar Dual-Mode Switch
    if (el("btnViewWizard")) el("btnViewWizard").addEventListener("click", () => setUiViewMode("wizard"));
    if (el("btnViewPro")) el("btnViewPro").addEventListener("click", () => setUiViewMode("pro"));

    // Stepper Pills
    document.querySelectorAll("#wizStepsNav .wiz-step-pill").forEach((btn) => {
      btn.addEventListener("click", () => goToStep(Number(btn.getAttribute("data-step") || 1)));
    });

    // Step 1 Actions: Folder Import, Multi-Image Upload, Drag-and-Drop & Double-Click Preview
    if (el("btnWizImportProdFolder")) {
      el("btnWizImportProdFolder").addEventListener("click", () => importProductFolder(false));
    }
    if (el("btnWizNewProdFolder")) {
      el("btnWizNewProdFolder").addEventListener("click", () => importProductFolder(true));
    }

    if (el("btnWizAddProdImgs")) {
      el("btnWizAddProdImgs").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        const paths = await G.pickFiles({ title: "选择产品主图、特点图、细节图（支持按住 Ctrl/Shift 一次多选）", kind: "image", multiple: true });
        if (!paths.length) return;
        const res = await G.rpc("product_add_images", { product_id: prod.id, paths, role: "product" });
        G.applyProductsState(res);
        renderStep1ProductAndPool();
        window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
        G.toast(`已导入 ${paths.length} 张产品图！右键点击图片可设为「特点图 / 细节图 / 主图」`);
      });
    }

    const wizStripEl = el("wizProdImgStrip");
    if (wizStripEl) {
      wizStripEl.addEventListener("dblclick", (e) => {
        const card = e.target.closest(".wiz-img-thumb[data-img-path]");
        if (card) {
          previewProductImage(card.dataset.imgPath, card.dataset.imgLabel || "");
        }
      });
      wizStripEl.addEventListener("dragover", (e) => {
        e.preventDefault();
        wizStripEl.classList.add("is-dragover");
      });
      wizStripEl.addEventListener("dragleave", () => wizStripEl.classList.remove("is-dragover"));
      wizStripEl.addEventListener("drop", async (e) => {
        e.preventDefault();
        wizStripEl.classList.remove("is-dragover");
        const paths = Array.from((e.dataTransfer && e.dataTransfer.files) || [])
          .map((f) => f.path || "")
          .filter(Boolean);
        if (!paths.length) return;
        const prod = G.getActiveProduct();
        const isSingleFolder = paths.length === 1 && !/\.(png|jpe?g|webp|bmp)$/i.test(paths[0]);
        if (isSingleFolder) {
          await importProductFolder(false, paths[0]);
        } else if (prod) {
          const res = await G.rpc("product_add_images", { product_id: prod.id, paths, role: "product" });
          G.applyProductsState(res);
          renderStep1ProductAndPool();
          window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
          G.toast(`已拖入导入图片！右键点击图片可设为「特点图 / 细节图」`);
        }
      });
    }

    if (typeof G.onEvent === "function") {
      G.onEvent(async (typeOrEvt, maybeData) => {
        const evtType = typeof typeOrEvt === "string" ? typeOrEvt : (typeOrEvt && typeOrEvt.type) || "";
        if (evtType !== "native_files_dropped") return;
        const mb = document.getElementById("modalBackdrop");
        if (mb && !mb.hidden) return;
        const data = typeof typeOrEvt === "string" ? (maybeData || {}) : ((typeOrEvt && (typeOrEvt.data || typeOrEvt)) || {});
        const dropped = Array.isArray(data.paths) ? data.paths : [];
        if (!dropped.length || wizState.uiView !== "wizard" || wizState.step !== 1) return;
        const imgOrDirs = dropped.filter((p) => !/\.(mp4|mov|mkv|avi|webm)$/i.test(String(p || "")));
        if (!imgOrDirs.length) return;
        const prod = G.getActiveProduct();
        if (imgOrDirs.length === 1 && !/\.(png|jpe?g|webp|bmp)$/i.test(imgOrDirs[0])) {
          await importProductFolder(false, imgOrDirs[0]);
        } else if (prod) {
          const res = await G.rpc("product_add_images", { product_id: prod.id, paths: imgOrDirs, role: "product" });
          G.applyProductsState(res);
          renderStep1ProductAndPool();
          window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
          G.toast(`已导入产品图片！右键图片可设为「特点图 / 细节图」`);
        }
      });
    }

    if (el("btnWizPurifyImgs")) {
      el("btnWizPurifyImgs").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        if (!prod) return;
        const res = await G.rpc("product_purify_images", { product_id: prod.id });
        G.applyProductsState(res);
        renderStep1ProductAndPool();
        G.toast(`已完成净底提纯（自动裁除 ${res.cropped_count || 0} 张详情页上下广告条）`);
      });
    }

    if (el("btnWizSaveProd")) {
      el("btnWizSaveProd").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        if (!prod) return;
        const pts = (el("txtWizProdPoints").value || "")
          .split(/[\n；;]+/)
          .map((s) => s.trim())
          .filter(Boolean);
        const res = await G.rpc("product_update", {
          product_id: prod.id,
          patch: {
            name: el("inpWizProdName").value.trim(),
            selling_points: pts,
            pain_points: el("inpWizProdPain").value.trim(),
            cta_offer: el("inpWizProdCta").value.trim(),
          },
        });
        G.applyProductsState(res);
        renderStep1ProductAndPool();
        G.toast("商品档案已保存同步！");
      });
    }

    if (el("btnWizIngestShots")) {
      el("btnWizIngestShots").addEventListener("click", async () => {
        await G.importShotsIntoActiveProduct();
        renderStep1ProductAndPool();
      });
    }

    if (el("btnWizNextTo2")) {
      el("btnWizNextTo2").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        if (prod && el("inpWizProdName")) {
          const pts = (el("txtWizProdPoints").value || "")
            .split(/[\n；;]+/)
            .map((s) => s.trim())
            .filter(Boolean);
          await G.rpc(
            "product_update",
            {
              product_id: prod.id,
              patch: {
                name: el("inpWizProdName").value.trim(),
                selling_points: pts,
                pain_points: el("inpWizProdPain").value.trim(),
                cta_offer: el("inpWizProdCta").value.trim(),
              },
            },
            { silent: true }
          ).then((r) => G.applyProductsState(r)).catch(() => {});
        }
        goToStep(2);
      });
    }

    // Step 2 Workflow Cards & Controls
    document.querySelectorAll("#wizWorkflowCards .wiz-wf-card").forEach((card) => {
      card.addEventListener("click", () => selectWorkflow(card.getAttribute("data-wf") || "clone"));
    });

    function bindSeg(groupId, onPick) {
      const grp = el(groupId);
      if (!grp) return;
      grp.querySelectorAll(".seg-btn").forEach((b) => {
        b.addEventListener("click", () => {
          grp.querySelectorAll(".seg-btn").forEach((x) => x.classList.remove("is-active"));
          b.classList.add("is-active");
          onPick(b.getAttribute("data-val") || "");
        });
      });
    }

    bindSeg("segWizFidelity", (v) => { wizState.fidelity = v; });
    bindSeg("segWizScriptGenre", (v) => { wizState.scriptGenre = v; });
    bindSeg("segWizVideoQuality", (v) => { wizState.videoQuality = v; });
    bindSeg("segWizRemixMode", (v) => {
      wizState.remixSubmode = v;
      if (el("wizRemixIntroRow")) el("wizRemixIntroRow").hidden = v !== "keep_intro_xy";
    });
    bindSeg("segWizIllusStyle", (v) => { wizState.illusStyle = v; });

    if (el("btnWizOpenCloneV2")) {
      el("btnWizOpenCloneV2").addEventListener("click", () => {
        wizState.workflow = "clone";
        setUiViewMode("pro", { skipAutoSwitch: true });
        G.switchMode("clone");
      });
    }
    if (el("btnWizOpenRadar")) {
      el("btnWizOpenRadar").addEventListener("click", () => {
        setUiViewMode("pro", { skipAutoSwitch: true });
        G.switchMode("radar_uncut");
      });
    }
    if (el("btnTopCloneV2")) {
      el("btnTopCloneV2").addEventListener("click", () => {
        wizState.workflow = "clone";
        setUiViewMode("pro", { skipAutoSwitch: true });
        G.switchMode("clone");
      });
    }
    if (el("btnTopRadarUncut")) {
      el("btnTopRadarUncut").addEventListener("click", () => {
        setUiViewMode("pro", { skipAutoSwitch: true });
        G.switchMode("radar_uncut");
      });
    }

    if (el("btnWizPickRefVideo")) {
      el("btnWizPickRefVideo").addEventListener("click", async () => {
        const paths = await G.pickFiles({ title: "选择同行参考爆款视频", kind: "video", multiple: false });
        if (!paths.length) return;
        wizState.refVideoPath = paths[0];
        if (el("wizRefVideoLabel")) el("wizRefVideoLabel").textContent = G.basename(paths[0]);
        const prod = G.getActiveProduct();
        G.toast("正在多模态提取参考视频关键帧与口播台词...");
        try {
          const bd = await G.rpc("clone_analyze", { video_path: paths[0], product_id: prod.id });
          if (el("wizRefVideoMeta")) {
            const notes = (bd.hardware_alignment_notes || []).join("；");
            el("wizRefVideoMeta").textContent = `时长 ${bd.duration_sec}s · 拆出 ${(bd.shots || []).length} 个镜头${notes ? " · 已自动对齐参数：" + notes : ""}`;
          }
        } catch (_e) {}
      });
    }

    if (el("btnWizPickRemixVideo")) {
      el("btnWizPickRemixVideo").addEventListener("click", async () => {
        const paths = await G.pickFiles({ title: "选择保留开头的源视频", kind: "video", multiple: false });
        if (!paths.length) return;
        wizState.remixSourcePath = paths[0];
        if (el("wizRemixSourceLabel")) el("wizRemixSourceLabel").textContent = G.basename(paths[0]);
      });
    }

    if (el("btnWizPickIllusVideo")) {
      el("btnWizPickIllusVideo").addEventListener("click", async () => {
        const paths = await G.pickFiles({ title: "选择真人出镜口播原视频", kind: "video", multiple: false });
        if (!paths.length) return;
        wizState.illusSourcePath = paths[0];
        if (el("wizIllusSourceLabel")) el("wizIllusSourceLabel").textContent = G.basename(paths[0]);
      });
    }

    if (el("btnWizAutoWriteScript")) {
      el("btnWizAutoWriteScript").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        const res = await G.rpc("clone_generate_scripts", {
          product_id: prod.id,
          submode: "script_direct",
          script_genre: wizState.scriptGenre,
          fission_count: 1,
        });
        if (res.variants && res.variants[0] && el("txtWizDirectScript")) {
          el("txtWizDirectScript").value = res.variants[0].full_script || "";
          G.toast("已生成合规带货口播稿！");
        }
      });
    }

    if (el("btnWizFissionCopy")) {
      el("btnWizFissionCopy").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        const res = await G.rpc("fission_copy", { product_id: prod.id, count: 1 });
        if (res.scripts && res.scripts[0] && el("txtWizRemixScript")) {
          el("txtWizRemixScript").value = res.scripts[0];
          G.toast("已按 6 步黄金带货公式生成文案！");
        }
      });
    }

    if (el("btnWizStoryWriteCopy")) {
      el("btnWizStoryWriteCopy").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        const res = await G.rpc("fission_copy", { product_id: prod.id, count: 1 });
        if (res.scripts && res.scripts[0] && el("txtWizStoryScript")) {
          el("txtWizStoryScript").value = res.scripts[0];
          G.toast("已生成九宫格图文带货文案！");
        }
      });
    }

    if (el("btnWizCloneVoice")) {
      el("btnWizCloneVoice").addEventListener("click", () => {
        const openVc = el("btnOpenVoiceClone");
        if (openVc) openVc.click();
      });
    }

    if (el("btnWizBackTo1")) el("btnWizBackTo1").addEventListener("click", () => goToStep(1));
    if (el("btnWizRunStep2")) el("btnWizRunStep2").addEventListener("click", executeStep2Precheck);

    // Step 3 Controls
    if (el("btnWizBackTo2")) el("btnWizBackTo2").addEventListener("click", () => goToStep(2));
    if (el("btnWizRedrawSingleCell")) el("btnWizRedrawSingleCell").addEventListener("click", () => redrawSelectedGrid(true));
    if (el("btnWizRedrawFullGrid")) el("btnWizRedrawFullGrid").addEventListener("click", () => redrawSelectedGrid(false));
    if (el("btnWizCloseRedrawBar")) {
      el("btnWizCloseRedrawBar").addEventListener("click", () => {
        wizState.selectedCellIdx = null;
        if (el("wizGridRedrawBar")) el("wizGridRedrawBar").hidden = true;
      });
    }
    if (el("btnWizConfirmProduce")) el("btnWizConfirmProduce").addEventListener("click", confirmAndProduceStep3);

    // Step 4 Controls
    if (el("btnWizRecompose")) el("btnWizRecompose").addEventListener("click", runZeroCostRecompose);
    if (el("btnWizFinalizeClean")) el("btnWizFinalizeClean").addEventListener("click", finalizeAndCleanCache);
    if (el("btnWizOpenOutDir")) {
      el("btnWizOpenOutDir").addEventListener("click", () => {
        const b = el("btnOpenOutputDir");
        if (b) b.click();
      });
    }
    if (el("btnWizOpenStyleStudio")) {
      el("btnWizOpenStyleStudio").addEventListener("click", () => {
        const b = el("btnOpenPresets");
        if (b) b.click();
      });
    }
    if (el("btnWizExportDraft")) {
      el("btnWizExportDraft").addEventListener("click", () => {
        const b = el("btnExportDraft");
        if (b) b.click();
      });
    }
    if (el("btnWizGenCovers")) {
      el("btnWizGenCovers").addEventListener("click", async () => {
        const b1 = el("btnGenerate4Covers");
        const b2 = el("btnCopyPublishCopy");
        if (b2) b2.click();
        if (b1) b1.click();
      });
    }
    if (el("btnWizLoopToRemix")) {
      el("btnWizLoopToRemix").hidden = true;
      el("btnWizLoopToRemix").addEventListener("click", async () => {
        selectWorkflow("clone");
        goToStep(2);
      });
    }
    if (el("btnWizRescueAudio")) {
      el("btnWizRescueAudio").addEventListener("click", async () => {
        const runId = wizState.runRecord ? wizState.runRecord.run_id : "";
        if (!runId) {
          G.toast("仅 AI 复刻/直生任务支持单句无损补音", true);
          return;
        }
        const txt = (el("inpWizRescueLine").value || "").trim();
        if (!txt) {
          G.toast("请输入需要替换的正确台词", true);
          return;
        }
        const res = await G.rpc("clone_rescue_audio", {
          run_id: runId,
          segment_idx: 0,
          start_sec: Number(el("inpWizRescueStart").value || 4.0),
          end_sec: Number(el("inpWizRescueEnd").value || 6.2),
          correct_text: txt,
        });
        wizState.finalVideoPath = res.video_path || wizState.finalVideoPath;
        renderStep4PostStage();
        G.toast("单句 Qwen 无损补音完成！");
      });
    }

    // Pro Studio Parity Buttons (#btnCloneRecompose, #btnCloneFinalizeClean, #btnStoryAiGen3x3)
    if (el("btnCloneRecompose")) {
      el("btnCloneRecompose").addEventListener("click", async () => {
        const rid = (window.GuaClone && window.GuaClone.getRunId && window.GuaClone.getRunId()) || (wizState.runRecord && wizState.runRecord.run_id) || "";
        if (!rid) {
          G.toast("请先完成一次 AI 复刻生成后再使用极速包装重压", true);
          return;
        }
        G.toast("正在极速重压复刻成片包装...");
        const res = await G.rpc("clone_recompose", { run_id: rid, settings: G.state.settings });
        const cv = el("clonePreviewVideo");
        if (cv && res.output_path) cv.src = G.fileUrl(res.output_path) + "&t=" + Date.now();
        G.toast("复刻成片已原地重压更新！");
      });
    }

    if (el("btnCloneFinalizeClean")) {
      el("btnCloneFinalizeClean").addEventListener("click", async () => {
        const rid = (window.GuaClone && window.GuaClone.getRunId && window.GuaClone.getRunId()) || (wizState.runRecord && wizState.runRecord.run_id) || "";
        const res = await G.rpc("task_finalize_cleanup", { run_id: rid });
        G.toast(`已定稿并清理中间缓存（释放 ${res.released_mb || 0} MB），仅保留成品 MP4！`);
      });
    }

    if (el("btnStoryAiGen3x3")) {
      el("btnStoryAiGen3x3").addEventListener("click", async () => {
        const prod = G.getActiveProduct();
        const nar = (el("txtStoryNarration") && el("txtStoryNarration").value.trim()) || "";
        G.toast("正在调用生图通道生成 9:16 锁脸 3×3 九宫格故事图...");
        try {
          const res = await G.rpc("story_generate_3x3_grid", {
            product_id: prod.id,
            narration_text: nar,
            async_job: false,
          });
          G.state.settings.story_images = [res.grid_path];
          G.applySettingsToInputs();
          G.toast("9:16 九宫格带货故事图已生成并载入列表！");
        } catch (err) {
          handleEngineError(err);
        }
      });
    }

    // Re-sync wizard when switching product or task in Left Sidebar
    const shelfEl = el("productShelfList");
    if (shelfEl) shelfEl.addEventListener("click", () => setTimeout(syncAllFromAppState, 180));
    const taskEl = el("taskShelfList");
    if (taskEl) taskEl.addEventListener("click", () => setTimeout(syncAllFromAppState, 180));
  }

  function init() {
    bindEvents();
    bindAsyncJobWatcher();
    const G = window.GuaShop;
    let savedView = (G && G.state && G.state.settings && G.state.settings.ui_view) || "";
    if (!savedView) {
      try {
        savedView = window.localStorage.getItem("guashop_ui_view") || "wizard";
      } catch (_e) {
        savedView = "wizard";
      }
    }
    setUiViewMode(savedView === "pro" ? "pro" : "wizard", { persist: false, skipAutoSwitch: savedView === "pro" });
    if (savedView === "pro" && G && typeof G.switchMode === "function") {
      G.switchMode((G.state.settings && G.state.settings.active_mode) || "clone", true);
    }
    goToStep(1);
  }

  window.GuaWizard = {
    init,
    setUiViewMode,
    goToStep,
    selectWorkflow,
    syncAllFromAppState,
    importProductFolder,
    setProductImageTag,
    removeProductImage,
    previewProductImage,
    openProductImageFolder,
    state: wizState,
  };
})();
