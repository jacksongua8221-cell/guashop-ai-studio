/* ==========================================================================
   瓜瓜带货大师 · AI 爆款复刻 (15-Grid Storyboard Gate) & AI 脚本直生 (studio-clone.js)
   ========================================================================== */
(function () {
  "use strict";

  const cloneState = {
    runId: "",
    taskId: "",
    refVideoPath: "",
    refDuration: 0,
    breakdown: null,
    segments: [],
    boards: [],
    selectedSegIdx: 0,
    selectedCellIdx: 0,
    scriptVariants: [],
    activeVariantIdx: 0,
    lastSafeScript: "",
    estimatedCostYuan: 0,
  };

  function persistTaskCloneState() {
    const G = window.GuaShop;
    if (!G || typeof G.scheduleSaveSettings !== "function") return;
    G.scheduleSaveSettings(null, {
      clone_state: {
        runId: cloneState.runId,
        refVideoPath: cloneState.refVideoPath,
        refDuration: cloneState.refDuration,
        breakdown: cloneState.breakdown,
        segments: cloneState.segments,
        boards: cloneState.boards,
        scriptVariants: cloneState.scriptVariants,
        activeVariantIdx: cloneState.activeVariantIdx,
        estimatedCostYuan: cloneState.estimatedCostYuan,
      },
    });
  }

  function applyRunRecordToState(runRec) {
    if (!runRec || typeof runRec !== "object") return;
    cloneState.runId = runRec.run_id || cloneState.runId;
    cloneState.taskId = cloneState.runId;
    cloneState.estimatedCostYuan = Number(runRec.video_cost_estimate_yuan ?? cloneState.estimatedCostYuan ?? 0);
    const v0 = (Array.isArray(runRec.variants) && runRec.variants[0]) || null;
    if (v0 && Array.isArray(v0.segments) && v0.segments.length) {
      cloneState.segments = v0.segments.map((seg, idx) => ({
        index: idx,
        title: `段 ${idx + 1} · ${seg.duration_sec || 14}s`,
        duration: Number(seg.duration_sec || 14),
        text:
          seg.spoken_text ||
          (Array.isArray(seg.shots) ? seg.shots.map((s) => s.spoken_line || "").filter(Boolean).join("，") : "") ||
          (cloneState.segments[idx] && cloneState.segments[idx].text) ||
          "",
      }));
      cloneState.boards = v0.segments.map((seg, sIdx) => ({
        segment_index: sIdx,
        title: `第 ${sIdx + 1} 段 (${seg.duration_sec || 14}s · 3×5)`,
        image_path: seg.storyboard_path || seg.grid_image_path || "",
        status: seg.storyboard_path || seg.grid_image_path ? "ready" : "pending",
        rev: Date.now(),
        cells: Array.from({ length: 15 }, (_, cIdx) => {
          const pnl = (seg.panels && seg.panels[cIdx]) || {};
          return {
            cell_index: cIdx,
            label: pnl.shot_camera || `宫格 ${cIdx + 1}`,
            prompt: pnl.description || "",
            image_path: "",
          };
        }),
      }));
    }
    const gateTag = document.getElementById("cloneGateStatusTag");
    if (gateTag && cloneState.boards.some((b) => b.image_path)) {
      gateTag.textContent = `已暂停 · 待验货 (预估视频费 ¥${cloneState.estimatedCostYuan.toFixed(2)})`;
      gateTag.className = "card-tag tag-amber";
    }
    renderCloneSegments();
    renderStoryboards();
    persistTaskCloneState();
  }

  function loadTaskCloneState(cs) {
    const G = window.GuaShop;
    const data = cs && typeof cs === "object" ? cs : {};
    cloneState.runId = data.runId || "";
    cloneState.taskId = cloneState.runId;
    cloneState.refVideoPath = data.refVideoPath || "";
    cloneState.refDuration = Number(data.refDuration || 0);
    cloneState.breakdown = data.breakdown || null;
    cloneState.segments = Array.isArray(data.segments) && data.segments.length ? data.segments : buildDefaultSegmentsFromProduct(G.getActiveProduct());
    cloneState.boards = Array.isArray(data.boards) && data.boards.length ? data.boards : buildPlaceholderBoards(cloneState.segments);
    cloneState.scriptVariants = Array.isArray(data.scriptVariants) ? data.scriptVariants : [];
    cloneState.activeVariantIdx = Number(data.activeVariantIdx || 0);
    cloneState.estimatedCostYuan = Number(data.estimatedCostYuan || 0);

    const refNameEl = document.getElementById("cloneRefFileName");
    if (refNameEl) {
      refNameEl.textContent = cloneState.refVideoPath ? G.basename(cloneState.refVideoPath) : "未选择同行参考视频 (点击右侧导入)";
    }
    const cloneVid = document.getElementById("clonePreviewVideo");
    if (cloneVid) {
      cloneVid.src = data.lastProducedVideo
        ? G.fileUrl(data.lastProducedVideo)
        : cloneState.refVideoPath
        ? G.fileUrl(cloneState.refVideoPath)
        : "";
    }
    renderCloneSegments();
    renderStoryboards();
    if (cloneState.scriptVariants.length) {
      renderScriptVariantPills();
      const ed = document.getElementById("txtScriptDirectEditor");
      if (ed) ed.value = cloneState.scriptVariants[cloneState.activeVariantIdx] || "";
    }
  }

  function buildDefaultSegmentsFromProduct(prod) {
    const name = (prod && prod.name) || "当前商品";
    const pts = (prod && Array.isArray(prod.selling_points) && prod.selling_points.length) ? prod.selling_points : [
      "核心结构升级设计",
      "用料扎实耐用",
      "上手体验省心",
    ];
    const cta = (prod && prod.cta_offer) || "趁活动点左下角小黄车入手";
    return [
      {
        index: 0,
        title: `段 1 · 00–14s (痛点钩子 + 场景引入 + 核心展示)`,
        duration: 14,
        text: `日常用普通款式总觉得不顺手？试试这款${name}，${pts[0] || "核心细节一眼可见"}。`,
      },
      {
        index: 1,
        title: `段 2 · 14–27s (核心方案演示 + 细节微距实测)`,
        duration: 13,
        text: `一分钟${pts[1] || "快速升温"}，内里亲肤锁温不灌风；${pts[2] || "防滑耐磨设计"}，${pts[3] || "日常防水抗造"}。`,
      },
      {
        index: 2,
        title: `段 3 · 27–40s (真实背书体验 + 挂车促单 CTA)`,
        duration: 13,
        text: `${pts[4] || "使用顺手超省心"}，接电话买菜扫码都不用摘！真是冬日出行刚需好物，点左下角小黄车，${cta}！`,
      },
    ];
  }

  function buildPlaceholderBoards(segments) {
    const shotLabels = [
      "01 痛点远景切入", "02 面部微表情特写", "03 旧款问题对比",
      "04 商品主体出场", "05 按键/核心开启", "06 功能状态亮起",
      "07 材质微距特写", "08 内里结构展示", "09 上手比例实拍",
      "10 户外使用中景", "11 握持防滑细节", "12 防水耐造实测",
      "13 手机交互演示", "14 满意点头口播", "15 双件组合促单",
    ];
    return (segments || []).map((seg, sIdx) => ({
      segment_index: sIdx,
      title: `第 ${sIdx + 1} 段 (${seg.duration || 14}s · 3×5)`,
      image_path: seg.board_image || "",
      status: seg.board_image ? "ready" : "pending",
      cells: Array.from({ length: 15 }, (_, cIdx) => ({
        cell_index: cIdx,
        label: shotLabels[cIdx] || `镜头 ${cIdx + 1}`,
        prompt: "",
        image_path: "",
      })),
    }));
  }

  /* ==================== Render 5D Segment List ==================== */
  function renderCloneSegments() {
    const G = window.GuaShop;
    const host = document.getElementById("cloneSegmentList");
    const rescueSel = document.getElementById("selRescueSegment");
    if (!host) return;

    if (!cloneState.segments.length) {
      cloneState.segments = buildDefaultSegmentsFromProduct(G.getActiveProduct());
    }

    host.innerHTML = cloneState.segments
      .map((seg, idx) => {
        const cleanLen = String(seg.text || "").replace(/\s+/g, "").length;
        return `
        <div class="seg-script-item" data-seg-idx="${idx}">
          <div class="seg-script-hd">
            <span>${G.escapeHtml(seg.title || `段 ${idx + 1}`)}</span>
            <span class="char-cnt">${cleanLen} 字</span>
          </div>
          <textarea rows="3" class="clone-seg-textarea" data-seg-idx="${idx}">${G.escapeHtml(seg.text || "")}</textarea>
        </div>`;
      })
      .join("");

    if (rescueSel) {
      rescueSel.innerHTML = cloneState.segments
        .map((seg, idx) => `<option value="${idx}">第 ${idx + 1} 段 (${seg.duration || 14}s)</option>`)
        .join("");
    }
    updateCloneComplianceSummary();
  }

  function updateCloneComplianceSummary() {
    const G = window.GuaShop;
    const sumEl = document.getElementById("cloneComplianceSummary");
    if (!sumEl) return;
    const allText = cloneState.segments.map((s) => s.text || "").join(" ");
    const scan = G.localScanText(allText);
    if (scan.hit_count > 0) {
      sumEl.style.color = "var(--accent-red)";
      sumEl.textContent = `检出 ${scan.hit_count} 处极限词（点击右侧重写自动净化）`;
    } else {
      sumEl.style.color = "var(--accent-green-ink)";
      sumEl.textContent = "广告法合规通过 · 严禁烧录角色编号";
    }
  }

  /* ==================== Render 15-Grid Storyboard Inspection Stage ==================== */
  function renderStoryboards() {
    const G = window.GuaShop;
    const host = document.getElementById("cloneBoardsContainer");
    const estEl = document.getElementById("cloneEstimateLabel");
    if (!host) return;

    if (!cloneState.boards.length) {
      cloneState.boards = buildPlaceholderBoards(cloneState.segments);
    }

    host.innerHTML = cloneState.boards
      .map((board, bIdx) => {
        const sheetUrl = board.image_path ? G.fileUrl(board.image_path) : "";
        const bgStyle = sheetUrl
          ? `style="background-image:url('${G.escapeHtml(sheetUrl + (sheetUrl.includes("?") ? "&v=" : "?v=") + (board.rev || 1))}');"`
          : "";
        const cells = Array.isArray(board.cells) && board.cells.length === 15
          ? board.cells
          : buildPlaceholderBoards([{}])[0].cells;

        const cellsHtml = cells
          .map((cell, cIdx) => {
            const numStr = String(cIdx + 1).padStart(2, "0");
            const isSelected = cloneState.selectedSegIdx === bIdx && cloneState.selectedCellIdx === cIdx;
            const cellImg = cell.image_path ? G.fileUrl(cell.image_path) : "";
            return `
            <div
              class="grid-15-cell ${sheetUrl ? "has-sheet" : ""} ${isSelected ? "is-selected" : ""}"
              data-board-idx="${bIdx}"
              data-cell-idx="${cIdx}"
              title="点击精修第 ${bIdx + 1} 段 · 第 ${numStr} 格"
            >
              <span class="cell-badge">${numStr}</span>
              ${
                cellImg
                  ? `<img src="${G.escapeHtml(cellImg)}" alt="" style="width:100%;height:100%;object-fit:cover;" />`
                  : ""
              }
              ${
                !sheetUrl && !cellImg
                  ? `<span class="cell-caption">${G.escapeHtml((cell.label || "").replace(/^\d+\s*/, ""))}</span>`
                  : ""
              }
            </div>`;
          })
          .join("");

        return `
        <div class="board-unit" data-board-idx="${bIdx}">
          <div class="board-unit-hd">
            <span class="board-unit-title">${G.escapeHtml(board.title || `第 ${bIdx + 1} 段 (3×5)`)}</span>
            <div style="display:flex; gap:4px;">
              <button type="button" class="btn btn-xs btn-cell-open" data-board-idx="${bIdx}">单格重绘</button>
              <button type="button" class="btn btn-xs btn-sheet-redraw" data-board-idx="${bIdx}">整张重画</button>
            </div>
          </div>
          <div class="grid-15-matrix" ${bgStyle}>
            ${cellsHtml}
          </div>
        </div>`;
      })
      .join("");

    if (estEl) {
      const imgEngine = (G.state.settings.clone && G.state.settings.clone.image_engine) || "codex_cli";
      const imgCost = imgEngine === "codex_cli" ? "本机 Codex CLI" : "云端生图接口";
      const segCount = cloneState.boards.length;
      const fission = Math.max(1, Number(document.getElementById("inpCloneFission")?.value) || 1);
      estEl.textContent = `生图通道：${imgCost} · 共 ${segCount * fission} 段视频（确认宫格后再提交视频合成）`;
    }
  }

  function openCellInspector(boardIdx, cellIdx) {
    cloneState.selectedSegIdx = boardIdx;
    cloneState.selectedCellIdx = cellIdx;
    const bar = document.getElementById("cloneCellInspectorBar");
    const badge = document.getElementById("cloneSelectedCellBadge");
    const inp = document.getElementById("inpCellRedrawPrompt");
    if (!bar || !badge || !inp) return;

    const numStr = String(cellIdx + 1).padStart(2, "0");
    badge.textContent = `段${boardIdx + 1} · 格${numStr}`;
    const cell =
      cloneState.boards[boardIdx] &&
      cloneState.boards[boardIdx].cells &&
      cloneState.boards[boardIdx].cells[cellIdx];
    inp.value = (cell && (cell.prompt || cell.label)) || "";
    bar.hidden = false;
    renderStoryboards();
    inp.focus();
  }

  /* ==================== Tab 2: AI Script Direct Generator ==================== */
  function syncScriptTabFromProduct() {
    const G = window.GuaShop;
    const prod = G.getActiveProduct();
    if (!prod) return;
    const nameEl = document.getElementById("inpScriptProdName");
    const ptsEl = document.getElementById("txtScriptSellingPoints");
    const audEl = document.getElementById("inpScriptAudience");
    const painEl = document.getElementById("inpScriptPain");
    const ctaEl = document.getElementById("inpScriptCta");

    if (nameEl) nameEl.value = prod.name || "";
    if (ptsEl) ptsEl.value = (prod.selling_points || []).join("\n");
    if (audEl) audEl.value = prod.target_audience || "";
    if (painEl) painEl.value = prod.pain_points || "";
    if (ctaEl) ctaEl.value = prod.cta_offer || "";
  }

  async function updateDirectScriptCompliance(text) {
    const G = window.GuaShop;
    const bar = document.getElementById("scriptComplianceBar");
    const msg = document.getElementById("scriptComplianceMsg");
    const btn = document.getElementById("btnOneClickSanitize");
    const counter = document.getElementById("scriptCharCounter");

    const cleanChars = String(text || "").replace(/\s+/g, "").length;
    if (counter) {
      const estSec = (cleanChars / 4.4).toFixed(1);
      counter.textContent = `${cleanChars} 字 · 预计带货口播 ${estSec} 秒`;
    }

    const res = await G.scanComplianceSmart(text);
    cloneState.lastSafeScript = res.safe_text || text;

    if (res && res.hit_count > 0) {
      bar.classList.add("has-hits");
      const chips = (res.hits || [])
        .slice(0, 6)
        .map((h) => `<span class="hit-chip">${G.escapeHtml(h.term)} / ${G.escapeHtml(h.replacement)}</span>`)
        .join("");
      msg.innerHTML = `<strong>拦截 ${res.hit_count} 处违禁词：</strong>${chips}`;
      btn.hidden = false;
    } else {
      bar.classList.remove("has-hits");
      msg.textContent = "实时合规扫描通过：未检出广告法极限词与医疗违规词";
      btn.hidden = true;
    }
  }

  function renderScriptVariantPills() {
    const host = document.getElementById("scriptVariantPills");
    if (!host) return;
    if (!cloneState.scriptVariants.length) {
      host.innerHTML = `<button type="button" class="seg-btn is-active" data-idx="0">脚本 #1</button>`;
      return;
    }
    host.innerHTML = cloneState.scriptVariants
      .slice(0, 8)
      .map(
        (_, i) =>
          `<button type="button" class="seg-btn ${i === cloneState.activeVariantIdx ? "is-active" : ""}" data-idx="${i}">#${i + 1}</button>`
      )
      .join("");
  }

  /* ==================== Sync Global Clone Settings ==================== */
  function syncFromGlobal() {
    const G = window.GuaShop;
    const cs = (G.state.settings && G.state.settings.clone) || {};

    const chkStripEl = document.getElementById("chkCloneStripQuotes");
    if (chkStripEl) chkStripEl.checked = cs.strip_quotes !== false;
    const vidProfEl = document.getElementById("selCloneVideoProfile");
    if (vidProfEl && cs.video_profile_id !== undefined) vidProfEl.value = cs.video_profile_id || "";
    document.getElementById("selCloneImageEngine").value = cs.image_engine || "codex_cli";
    document.getElementById("chkPauseOnStoryboard").checked = cs.pause_on_storyboard !== false;
    document.getElementById("chkAutoIngestCleanShots").checked = cs.auto_ingest_clean_shots !== false;

    document.querySelectorAll("#segCloneStrength .seg-btn").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.val === (cs.strength || "high"))
    );
    document.querySelectorAll("#segClonePerson .seg-btn").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.val === (cs.person_mode || "keep"))
    );
    document.getElementById("rowClonePersonExtra").hidden = (cs.person_mode || "keep") === "keep";
    document.getElementById("inpClonePersonPrompt").value = cs.person_prompt || "";

    document.querySelectorAll("#segCloneScene .seg-btn").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.val === (cs.scene_mode || "keep"))
    );
    document.getElementById("rowCloneSceneExtra").hidden = (cs.scene_mode || "keep") === "keep";
    document.getElementById("inpCloneScenePrompt").value = cs.scene_prompt || "";

    document.querySelectorAll("#segCloneDuration .seg-btn").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.val === (cs.duration_mode || "follow"))
    );
    document.getElementById("inpCloneCustomSec").hidden = cs.duration_mode !== "custom";
    document.getElementById("inpCloneCustomSec").value = cs.custom_duration_sec || 30;
    document.getElementById("inpCloneFission").value = cs.fission_count || 1;
    document.getElementById("selCloneVoiceMode").value = cs.voice_mode || "h3_native_plus_tts";

    document.querySelectorAll("#segScriptGenre .seg-btn").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.val === (cs.script_genre || "seed_6step"))
    );

    syncScriptTabFromProduct();
    renderCloneSegments();
    renderStoryboards();
  }

  function saveClonePatch(patch) {
    const G = window.GuaShop;
    const nextClone = Object.assign({}, G.state.settings.clone || {}, patch);
    G.scheduleSaveSettings({ clone: nextClone });
    renderStoryboards();
  }

  /* ==================== Event Bindings ==================== */
  function bindCloneEvents() {
    const G = window.GuaShop;

    // Format bar clone controls
    document.getElementById("selCloneVideoProfile").addEventListener("change", (e) =>
      saveClonePatch({ video_profile_id: e.target.value })
    );
    document.getElementById("selCloneImageEngine").addEventListener("change", (e) =>
      saveClonePatch({ image_engine: e.target.value })
    );
    document.getElementById("chkPauseOnStoryboard").addEventListener("change", (e) =>
      saveClonePatch({ pause_on_storyboard: e.target.checked })
    );
    document.getElementById("chkAutoIngestCleanShots").addEventListener("change", (e) =>
      saveClonePatch({ auto_ingest_clean_shots: e.target.checked })
    );

    // Reference Video Picker & Analyze
    async function runAnalyzeVideo(videoPath) {
      if (!videoPath) return;
      cloneState.refVideoPath = videoPath;
      const cloneVid = document.getElementById("clonePreviewVideo");
      if (cloneVid) cloneVid.src = G.fileUrl(videoPath);
      document.getElementById("cloneRefFileName").textContent = G.basename(videoPath);
      document.getElementById("cloneRefMeta").textContent = "正在拆解原片五维结构、景别与口播节奏...";
      G.updateJobFooter({ title: "AI 复刻管线", status: "拆解中", percent: 22, message: "阶段 1：正在执行五维分镜拆解..." });

      const res = await G.rpc("clone_analyze", {
        video_path: videoPath,
        product_id: G.state.products_state.active_product_id,
      });
      if (res) {
        cloneState.breakdown = res;
        cloneState.refDuration = Number(res.duration_sec || res.duration || 15);
        const shots = Array.isArray(res.shots) ? res.shots : [];
        if (shots.length) {
          // Group 5D shots into ~14s H3 segments
          const segCount = Math.max(1, Math.ceil(cloneState.refDuration / 15));
          const perSeg = Math.max(1, Math.ceil(shots.length / segCount));
          cloneState.segments = Array.from({ length: segCount }, (_, sIdx) => {
            const group = shots.slice(sIdx * perSeg, (sIdx + 1) * perSeg);
            const sStart = group[0] ? Number(group[0].start_sec || sIdx * 14) : sIdx * 14;
            const sEnd = group[group.length - 1] ? Number(group[group.length - 1].end_sec || sStart + 14) : sStart + 14;
            const dur = Math.max(4, Math.round(sEnd - sStart));
            const spoken = group.map((g) => g.spoken_line || g.action || "").filter(Boolean).join("，");
            return {
              index: sIdx,
              title: `段 ${sIdx + 1} · ${sStart.toFixed(0)}–${sEnd.toFixed(0)}s (五维拆解段)`,
              duration: dur,
              text: spoken || res.transcript || "",
            };
          });
          cloneState.boards = buildPlaceholderBoards(cloneState.segments);
        }
        document.getElementById("cloneRefMeta").textContent = `${cloneState.refDuration.toFixed(1)}s · 已拆 ${shots.length} 镜 / ${cloneState.segments.length} 段`;
        renderCloneSegments();
        renderStoryboards();
        persistTaskCloneState();
        G.updateJobFooter({ title: "AI 复刻管线", status: "completed", progress: 35, phase: "阶段 1 拆解完成，请核对脚本后生成 15 宫格图" });
        G.toast("参考视频五维分镜拆解完成");
      }
    }

    document.getElementById("btnPickCloneVideo").addEventListener("click", async () => {
      const files = await G.pickFiles({ title: "选择同行爆款参考视频", kind: "video" });
      if (files[0]) await runAnalyzeVideo(files[0]);
    });

    document.getElementById("btnCloneAnalyze").addEventListener("click", async () => {
      if (!cloneState.refVideoPath) {
        const files = await G.pickFiles({ title: "选择同行爆款参考视频", kind: "video" });
        if (files[0]) await runAnalyzeVideo(files[0]);
        return;
      }
      await runAnalyzeVideo(cloneState.refVideoPath);
    });

    document.getElementById("btnCloneFolderBatch").addEventListener("click", async () => {
      const files = await G.pickFiles({ title: "选择多条同行爆款视频（自动为每条视频复制独立复刻任务）", kind: "video", multiple: true });
      if (!files.length) return;
      await runAnalyzeVideo(files[0]);
      for (let i = 1; i < files.length; i++) {
        const cloned = await G.rpc("task_clone", {
          product_id: G.state.products_state.active_product_id,
          active_mode: "clone",
          name: `复刻任务 · ${G.basename(files[i]).slice(0, 14)}`,
          activate: false,
        });
        if (cloned && cloned.task) {
          await G.rpc("task_update", {
            task_id: cloned.task.id,
            clone_state: { refVideoPath: files[i] },
          });
        }
      }
      const latestTasks = await G.rpc("task_list", {});
      if (latestTasks) {
        G.state.tasks_state = latestTasks;
        G.renderTaskList();
      }
      G.toast(`已拆解第 1 条并为其余 ${Math.max(0, files.length - 1)} 条视频自动创建同品复刻任务`);
    });

    // 3-Tier Strength, Person, Scene, Duration
    function bindSeg(id, key, onAfter) {
      document.getElementById(id).addEventListener("click", (e) => {
        const btn = e.target.closest(".seg-btn");
        if (!btn) return;
        document.querySelectorAll(`#${id} .seg-btn`).forEach((b) => b.classList.toggle("is-active", b === btn));
        saveClonePatch({ [key]: btn.dataset.val });
        if (onAfter) onAfter(btn.dataset.val);
      });
    }

    bindSeg("segCloneStrength", "strength");
    bindSeg("segClonePerson", "person_mode", (v) => {
      document.getElementById("rowClonePersonExtra").hidden = v === "keep";
    });
    bindSeg("segCloneScene", "scene_mode", (v) => {
      document.getElementById("rowCloneSceneExtra").hidden = v === "keep";
    });
    bindSeg("segCloneDuration", "duration_mode", (v) => {
      document.getElementById("inpCloneCustomSec").hidden = v !== "custom";
    });

    document.getElementById("inpClonePersonPrompt").addEventListener("change", (e) =>
      saveClonePatch({ person_prompt: e.target.value.trim() })
    );
    document.getElementById("btnPickPersonImg").addEventListener("click", async () => {
      const files = await G.pickFiles({ title: "选择替换模特参考图", kind: "image" });
      if (files[0]) {
        saveClonePatch({ person_image: files[0], person_mode: "upload" });
        const updated = await G.rpc("product_add_images", {
          product_id: G.state.products_state.active_product_id,
          image_paths: [files[0]],
          role: "persona",
        });
        G.applyProductsState(updated);
        G.toast("已绑定模特人物参考图");
      }
    });

    document.getElementById("inpCloneScenePrompt").addEventListener("change", (e) =>
      saveClonePatch({ scene_prompt: e.target.value.trim() })
    );
    document.getElementById("btnPickSceneImg").addEventListener("click", async () => {
      const files = await G.pickFiles({ title: "选择替换场景参考图", kind: "image" });
      if (files[0]) {
        saveClonePatch({ scene_image: files[0], scene_mode: "upload" });
        const updated = await G.rpc("product_add_images", {
          product_id: G.state.products_state.active_product_id,
          image_paths: [files[0]],
          role: "scene",
        });
        G.applyProductsState(updated);
        G.toast("已绑定新场景参考图");
      }
    });

    document.getElementById("inpCloneCustomSec").addEventListener("change", (e) =>
      saveClonePatch({ custom_duration_sec: Math.max(10, Number(e.target.value) || 30) })
    );
    document.getElementById("inpCloneFission").addEventListener("change", (e) =>
      saveClonePatch({ fission_count: Math.max(1, Number(e.target.value) || 1) })
    );
    document.getElementById("selCloneVoiceMode").addEventListener("change", (e) =>
      saveClonePatch({ voice_mode: e.target.value })
    );

    // Editable 5D Segment Textareas
    document.getElementById("cloneSegmentList").addEventListener("input", (e) => {
      const ta = e.target.closest(".clone-seg-textarea");
      if (!ta) return;
      const idx = Number(ta.dataset.segIdx);
      if (cloneState.segments[idx]) {
        cloneState.segments[idx].text = ta.value;
        const cntSpan = ta.parentElement.querySelector(".char-cnt");
        if (cntSpan) cntSpan.textContent = ta.value.replace(/\s+/g, "").length + " 字";
        updateCloneComplianceSummary();
      }
    });

    document.getElementById("btnCloneRewriteScripts").addEventListener("click", async () => {
      G.toast("正在结合当前商品核心卖点重写五维分镜脚本...");
      const joinedUser = cloneState.segments.map((s) => s.text || "").join("。");
      const res = await G.rpc("clone_generate_scripts", {
        product_id: G.state.products_state.active_product_id,
        submode: "video_clone",
        breakdown: cloneState.breakdown,
        user_script: joinedUser,
      });
      const v0 = res && Array.isArray(res.variants) && res.variants[0];
      if (v0 && Array.isArray(v0.segments) && v0.segments.length) {
        cloneState.segments = v0.segments.map((seg, idx) => ({
          index: idx,
          title: `段 ${idx + 1} · ${seg.duration_sec || 14}s (重写合规段)`,
          duration: Number(seg.duration_sec || 14),
          text: seg.spoken_text || (seg.shots || []).map((x) => x.spoken_line || "").filter(Boolean).join("，"),
        }));
      } else {
        cloneState.segments = cloneState.segments.map((seg) => ({
          ...seg,
          text: G.localScanText(seg.text).safe_text,
        }));
      }
      renderCloneSegments();
      persistTaskCloneState();
      G.toast("五维分镜脚本已按当前商品卖点重写并净化");
    });

    // Stage 2: Prepare 15-Grid Storyboards (Async Job + Sync Compatible)
    async function triggerPrepareStoryboards() {
      G.updateJobFooter({
        title: "阶段 2 生宫格图",
        status: "running",
        progress: 18,
        phase: "正在并发绘制 3×5 十五宫格叙事图...",
      });
      const userScript = cloneState.segments.map((s) => s.text || "").join("。");
      const res = await G.rpc("clone_prepare_storyboards", {
        product_id: G.state.products_state.active_product_id,
        ref_video_path: cloneState.refVideoPath,
        breakdown: cloneState.breakdown,
        user_script: userScript,
        settings: G.state.settings,
      });
      if (res && res.run_id) {
        applyRunRecordToState(res);
      } else {
        G.toast("已提交 15 宫格并发生成任务，完成后自动暂停供您验货");
      }
    }
    document.getElementById("btnClonePrepareStoryboards").addEventListener("click", triggerPrepareStoryboards);

    // Click Delegation on 15-Grid Boards (Cell Click + Full Redraw + Single Cell Redraw)
    document.getElementById("cloneBoardsContainer").addEventListener("click", async (e) => {
      const cellEl = e.target.closest(".grid-15-cell");
      if (cellEl) {
        openCellInspector(Number(cellEl.dataset.boardIdx), Number(cellEl.dataset.cellIdx));
        return;
      }
      const openCellBtn = e.target.closest(".btn-cell-open");
      if (openCellBtn) {
        const bIdx = Number(openCellBtn.dataset.boardIdx);
        openCellInspector(bIdx, cloneState.selectedSegIdx === bIdx ? cloneState.selectedCellIdx : 0);
        return;
      }
      const sheetRedrawBtn = e.target.closest(".btn-sheet-redraw");
      if (sheetRedrawBtn) {
        if (!cloneState.runId) {
          await triggerPrepareStoryboards();
          return;
        }
        const bIdx = Number(sheetRedrawBtn.dataset.boardIdx);
        G.toast(`正在整张重画第 ${bIdx + 1} 段 15 宫格图...`);
        const res = await G.rpc("clone_redraw_storyboard", {
          run_id: cloneState.runId,
          variant_idx: 0,
          segment_idx: bIdx,
          cell_index: null,
          custom_instruction: cloneState.segments[bIdx] ? cloneState.segments[bIdx].text : "",
        });
        if (res && res.storyboard_path && cloneState.boards[bIdx]) {
          cloneState.boards[bIdx].image_path = res.storyboard_path;
          cloneState.boards[bIdx].status = "ready";
          cloneState.boards[bIdx].rev = Date.now();
          renderStoryboards();
          persistTaskCloneState();
          G.toast(`第 ${bIdx + 1} 段 15 宫格整张重画完成`);
        }
      }
    });

    document.getElementById("btnCloseCellBar").addEventListener("click", () => {
      document.getElementById("cloneCellInspectorBar").hidden = true;
    });

    document.getElementById("btnSubmitCellRedraw").addEventListener("click", async () => {
      if (!cloneState.runId) {
        G.toast("请先点击「生成 15 宫格分镜图」后再执行单格局部精修", true);
        return;
      }
      const bIdx = cloneState.selectedSegIdx;
      const cIdx = cloneState.selectedCellIdx;
      const prompt = document.getElementById("inpCellRedrawPrompt").value.trim();
      G.toast(`正在重绘第 ${bIdx + 1} 段 · 第 ${String(cIdx + 1).padStart(2, "0")} 格（其余 14 格锁定）...`);
      const res = await G.rpc("clone_redraw_storyboard", {
        run_id: cloneState.runId,
        variant_idx: 0,
        segment_idx: bIdx,
        cell_index: cIdx + 1,
        custom_instruction: prompt,
      });
      if (res && res.storyboard_path && cloneState.boards[bIdx]) {
        cloneState.boards[bIdx].image_path = res.storyboard_path;
        cloneState.boards[bIdx].status = "ready";
        cloneState.boards[bIdx].rev = Date.now();
        renderStoryboards();
        persistTaskCloneState();
        G.toast(`单格 ${String(cIdx + 1).padStart(2, "0")} 局部精修完成`);
      }
    });

    // Confirm All Boards -> Concurrent H3 Video Generation & Compose
    document.getElementById("btnCloneConfirmProduce").addEventListener("click", async () => {
      if (!cloneState.runId) {
        G.toast("请先生成并确认 15 宫格分镜图后再启动视频合成", true);
        return;
      }
      G.updateJobFooter({
        title: "阶段 3 H3 视频并发合成",
        status: "running",
        progress: 25,
        phase: "正在并发提交 H3 视频生成、防分屏质检与成片合成...",
      });
      const res = await G.rpc("clone_confirm_produce", {
        run_id: cloneState.runId,
        settings: G.state.settings,
      });
      if (res && res.outputs) {
        handleJobCompleted({ kind: "clone_produce", result: res });
      } else {
        G.toast("已启动并发 H3 视频合成，完成后将自动把无字底片拆镜归入商品库");
      }
    });

    // Stage 3: Qwen Single-Utterance Audio Rescue
    document.getElementById("btnCloneRescueAudio").addEventListener("click", async () => {
      if (!cloneState.runId) {
        G.toast("请先完成复刻任务生成后再执行单句无损补音", true);
        return;
      }
      const segIdx = Number(document.getElementById("selRescueSegment").value) || 0;
      const startSec = Number(document.getElementById("inpRescueStartSec").value) || 0;
      const endSec = Number(document.getElementById("inpRescueEndSec").value) || startSec + 1.8;
      const text = document.getElementById("inpRescueText").value.trim();
      if (!text) {
        G.toast("请输入需要无损补音修正的单句台词", true);
        return;
      }
      const hint = document.getElementById("cloneRescueResultHint");
      hint.textContent = "正在调用本地 Qwen 合成该句并无损替换音轨...";
      const res = await G.rpc("clone_rescue_audio", {
        run_id: cloneState.runId,
        segment_idx: segIdx,
        start_sec: startSec,
        end_sec: endSec,
        correct_text: text,
      });
      hint.textContent = (res && res.message) || `已完成第 ${segIdx + 1} 段 (${startSec}s–${endSec}s) 单句无损补音救活`;
      G.toast("单句 Qwen 无损补音替换成功，无需重跑视频");
    });

    // Clone Packaging Quick Sync Controls
    document.getElementById("selCloneTtsProvider").addEventListener("change", (e) => {
      document.getElementById("selSpeechProvider").value = e.target.value;
      G.scheduleSaveSettings({ speech_provider: e.target.value });
    });
    document.getElementById("selCloneVoiceId").addEventListener("change", (e) => {
      document.getElementById("selVoiceId").value = e.target.value;
      G.scheduleSaveSettings({ voice_id: e.target.value });
    });
    document.getElementById("selCloneSubPreset").addEventListener("change", (e) => {
      document.getElementById("selSubtitlePreset").value = e.target.value;
      G.scheduleSaveSettings({ subtitle_preset: e.target.value });
    });
    document.getElementById("chkCloneTopTitle").addEventListener("change", (e) => {
      document.getElementById("chkTitlesEnabled").checked = e.target.checked;
      G.scheduleSaveSettings({ titles_enabled: e.target.checked });
    });
    document.getElementById("chkCloneCartArrow").addEventListener("change", (e) => {
      document.getElementById("chkCartArrowEnabled").checked = e.target.checked;
      const ca = G.state.settings.cart_arrow || {};
      ca.enabled = e.target.checked;
      G.scheduleSaveSettings({ cart_arrow: ca });
    });
    document.getElementById("chkCloneWatermark").addEventListener("change", (e) => {
      document.getElementById("chkFloatingWatermark").checked = e.target.checked;
      const fw = G.state.settings.floating_watermark || {};
      fw.enabled = e.target.checked;
      G.scheduleSaveSettings({ floating_watermark: fw });
    });
    document.getElementById("inpCloneWatermarkText").addEventListener("input", (e) => {
      document.getElementById("inpWatermarkText").value = e.target.value;
      const fw = G.state.settings.floating_watermark || {};
      fw.text = e.target.value;
      G.scheduleSaveSettings({ floating_watermark: fw });
    });
    document.getElementById("chkCloneEmbedCover").addEventListener("change", (e) => {
      document.getElementById("chkEmbedFirstCover").checked = e.target.checked;
      G.scheduleSaveSettings({ embed_first_frame_cover: e.target.checked });
    });
    document.getElementById("chkCloneSave3x4").addEventListener("change", (e) => {
      document.getElementById("chkExportCover3x4").checked = e.target.checked;
      G.scheduleSaveSettings({ export_cover_3x4: e.target.checked });
    });

    /* ==================== Tab 2: AI Script Direct Generator Events ==================== */
    bindSeg("segScriptGenre", "script_genre");

    document.getElementById("btnScriptPasteDetail").addEventListener("click", async () => {
      const files = await G.pickFiles({ title: "选择电商详情页长图/截图自动识品", kind: "image" });
      if (!files[0]) return;
      const parsed = await G.rpc("product_parse_detail_image", { image_path: files[0] });
      if (parsed) {
        if (parsed.name) document.getElementById("inpScriptProdName").value = parsed.name;
        if (Array.isArray(parsed.selling_points) && parsed.selling_points.length) {
          document.getElementById("txtScriptSellingPoints").value = parsed.selling_points.join("\n");
        }
        G.toast("已从详情页截图提取商品名称与核心卖点");
      }
    });

    document.getElementById("btnSaveProductProfile").addEventListener("click", async () => {
      const name = document.getElementById("inpScriptProdName").value.trim() || "未命名商品";
      const selling_points = document
        .getElementById("txtScriptSellingPoints")
        .value.split(/[\n;；]+/)
        .map((x) => x.trim())
        .filter(Boolean);
      const patch = {
        name,
        selling_points,
        target_audience: document.getElementById("inpScriptAudience").value.trim(),
        pain_points: document.getElementById("inpScriptPain").value.trim(),
        cta_offer: document.getElementById("inpScriptCta").value.trim(),
      };
      const pid = G.state.products_state.active_product_id;
      const res = pid
        ? await G.rpc("product_update", { product_id: pid, patch })
        : await G.rpc("product_create", patch);
      G.applyProductsState(res);
      G.toast("已保存商品卖点档案");
    });

    document.getElementById("btnGenerateDirectScripts").addEventListener("click", async () => {
      const genre = (G.state.settings.clone && G.state.settings.clone.script_genre) || "seed_6step";
      const fissionCount = Math.max(1, Math.min(50, Number(document.getElementById("inpScriptFissionCount").value) || 5));
      const prodName = document.getElementById("inpScriptProdName").value.trim() || "严选好物";
      const pts = document
        .getElementById("txtScriptSellingPoints")
        .value.split(/[\n;；]+/)
        .map((x) => x.trim())
        .filter(Boolean);
      const pain = document.getElementById("inpScriptPain").value.trim() || "日常使用痛点频发";
      const cta = document.getElementById("inpScriptCta").value.trim() || "趁活动点左下角小黄车入手体验";

      G.toast(`正在按「${genre === "drama_soft" ? "冲突反转短剧" : "6步快切种草稿"}」裂变 ${fissionCount} 套脚本...`);
      let list = [];
      try {
        const res = await G.rpc("clone_generate_scripts", {
          product_id: G.state.products_state.active_product_id,
          submode: "script_direct",
          script_genre: genre,
          fission_count: fissionCount,
          user_script: document.getElementById("txtScriptDirectEditor").value.trim(),
        });
        const vars = (res && res.variants) || [];
        if (vars.length) {
          list = vars.map((v) =>
            (v.segments || [])
              .map((s) => s.spoken_text || (s.shots || []).map((sh) => sh.spoken_line || "").filter(Boolean).join("，"))
              .filter(Boolean)
              .join("\n")
          ).filter(Boolean);
        } else {
          list = ((res && (res.scripts || res.items)) || []).map((x) => (typeof x === "string" ? x : x.text || ""));
        }
      } catch (_e) {
        /* fallback below */
      }

      if (!list.length) {
        const p1 = pts[0] || "核心配置全面升级";
        const p2 = pts[1] || "细节做工扎实耐用";
        const p3 = pts[2] || "实测体验省心顺手";
        list = Array.from({ length: fissionCount }, (_, i) =>
          genre === "drama_soft"
            ? `【开场冲突】还在因为${pain}发愁吗？身边朋友看我还在用老办法直摇头，顺手递给我这款${prodName}。\n【反转体验】本来没抱太大期待，结果一上手真香了：不仅${p1}，而且${p2}，关键时刻${p3}！\n【自然促单】难怪回头客都在囤，点左下角小黄车，${cta}！（裂变版本 #${i + 1}）`
            : `${pain}真的太折磨人了！换上这款${prodName}之后彻底省心了：首先${p1}，其次${p2}，实测下来${p3}。日常高频刚需闭眼入，点左下角小黄车，${cta}！`
        );
      }

      cloneState.scriptVariants = list;
      cloneState.activeVariantIdx = 0;
      renderScriptVariantPills();
      document.getElementById("txtScriptDirectEditor").value = list[0];
      await updateDirectScriptCompliance(list[0]);
      G.toast(`已生成 ${list.length} 套高转化脚本`);
    });

    document.getElementById("scriptVariantPills").addEventListener("click", async (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      const idx = Number(btn.dataset.idx) || 0;
      if (cloneState.scriptVariants[idx] !== undefined) {
        cloneState.activeVariantIdx = idx;
        renderScriptVariantPills();
        document.getElementById("txtScriptDirectEditor").value = cloneState.scriptVariants[idx];
        await updateDirectScriptCompliance(cloneState.scriptVariants[idx]);
      }
    });

    document.getElementById("txtScriptDirectEditor").addEventListener("input", (e) => {
      const val = e.target.value;
      if (cloneState.scriptVariants.length) {
        cloneState.scriptVariants[cloneState.activeVariantIdx] = val;
      }
      updateDirectScriptCompliance(val);
    });

    document.getElementById("btnOneClickSanitize").addEventListener("click", async () => {
      const ed = document.getElementById("txtScriptDirectEditor");
      ed.value = cloneState.lastSafeScript || G.localScanText(ed.value).safe_text;
      if (cloneState.scriptVariants.length) {
        cloneState.scriptVariants[cloneState.activeVariantIdx] = ed.value;
      }
      await updateDirectScriptCompliance(ed.value);
      G.toast("已将全部违禁极限词平替为高转化安全表达");
    });

    document.getElementById("btnSendToRemix").addEventListener("click", () => {
      const txt = document.getElementById("txtScriptDirectEditor").value.trim();
      if (!txt) {
        G.toast("请先生成或输入带货脚本", true);
        return;
      }
      document.getElementById("txtRemixNarration").value = txt;
      G.scheduleSaveSettings({
        narration_text: txt,
        narration_batch_items: cloneState.scriptVariants.length ? cloneState.scriptVariants : [txt],
      });
      G.switchMode("remix");
      G.toast("已将脚本送入智能混剪台");
    });

    document.getElementById("btnScriptTo15Grid").addEventListener("click", async () => {
      const txt = document.getElementById("txtScriptDirectEditor").value.trim();
      if (!txt) {
        G.toast("请先生成或输入带货脚本", true);
        return;
      }
      const sentences = txt
        .split(/(?<=[。！？!?；;\n])/)
        .map((s) => s.trim())
        .filter(Boolean);
      const chunkCount = Math.max(1, Math.min(4, Math.ceil(txt.length / 60)));
      const perChunk = Math.ceil(sentences.length / chunkCount);
      cloneState.segments = Array.from({ length: chunkCount }, (_, i) => {
        const slice = sentences.slice(i * perChunk, (i + 1) * perChunk).join("");
        const s0 = i * 14;
        const s1 = s0 + 14;
        return {
          index: i,
          title: `段 ${i + 1} · ${String(s0).padStart(2, "0")}–${s1}s (直生分镜段)`,
          duration: 14,
          text: slice || txt,
        };
      });
      cloneState.boards = buildPlaceholderBoards(cloneState.segments);
      renderCloneSegments();
      renderStoryboards();
      G.switchMode("clone");
      await triggerPrepareStoryboards();
    });
  }

  function handleJobCompleted(job) {
    const G = window.GuaShop;
    const res = (job && job.result) || {};
    if (job.kind === "clone_storyboards") {
      applyRunRecordToState(res);
      G.toast("15 宫格叙事分镜图绘制完成，请验货后点击确认合成视频");
    } else if (job.kind === "clone_produce") {
      const outs = Array.isArray(res.outputs) ? res.outputs : [];
      const firstOut = outs[0] ? (typeof outs[0] === "string" ? outs[0] : outs[0].output_path || outs[0].video_path || "") : res.video_path || "";
      const gateTag = document.getElementById("cloneGateStatusTag");
      if (gateTag) {
        gateTag.textContent = "成片已交付";
        gateTag.className = "card-tag tag-green";
      }
      const cloneVid = document.getElementById("clonePreviewVideo") || document.getElementById("remixPreviewVideo");
      if (cloneVid && firstOut) {
        cloneVid.src = G.fileUrl(firstOut) + "?t=" + Date.now();
      }
      G.toast(`AI 爆款复刻合成完毕（无字底片已拆镜入库 ${res.ingested_clean_shots || 0} 段）`);
    }
  }

  function init() {
    const chkStrip = document.getElementById("chkCloneStripQuotes");
    if (chkStrip) {
      chkStrip.addEventListener("change", (e) => {
        const cl = Object.assign({}, window.GuaShop.state.settings.clone || {}, { strip_quotes: e.target.checked });
        window.GuaShop.scheduleSaveSettings({ clone: cl });
      });
    }
    bindCloneEvents();
    syncFromGlobal();

    window.GuaShop.onEvent((type, data) => {
      if (type === "storyboard" || type === "clone_update") {
        if (data && data.run_id) {
          applyRunRecordToState(data);
        } else if (data && Array.isArray(data.boards)) {
          cloneState.boards = data.boards;
          renderStoryboards();
        }
      }
    });
  }

  window.GuaClone = {
    state: cloneState,
    getRunId: () => cloneState.runId,
    applyRunRecordToState,
    init,
    syncFromGlobal,
    loadTaskCloneState,
    handleJobCompleted,
    renderCloneSegments,
    renderStoryboards,
  };
})();
