/* ==========================================================================
   瓜瓜带货大师 · 本机运行环境检测、依赖自动安装与缓存清理控制器
   ========================================================================== */
(function () {
  "use strict";

  const DEFAULT_VERSION = "V1.0.0";
  let sysCheckOverlay = null;
  let sysCheckPollTimer = null;
  let lastSysCheckData = null;

  function escHtml(val) {
    return String(val ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function toast(msg, isError = false) {
    if (window.GuaShop && typeof window.GuaShop.toast === "function") {
      window.GuaShop.toast(msg, isError);
    }
  }

  async function callRpc(method, args = {}) {
    if (window.GuaShop && typeof window.GuaShop.rpc === "function") {
      return await window.GuaShop.rpc(method, args, { silent: true });
    }
    if (window.backend && typeof window.backend.call === "function") {
      return await window.backend.call(method, JSON.stringify(args));
    }
    throw new Error("本地工作台通信尚未就绪");
  }

  function stopSysCheckPolling() {
    if (sysCheckPollTimer) {
      clearInterval(sysCheckPollTimer);
      sysCheckPollTimer = null;
    }
  }

  async function fetchSysCheck(preferredRoot = "") {
    const data = await callRpc("system_env_check", { install_root: preferredRoot || "" });
    lastSysCheckData = data;
    return data;
  }

  function ensureSysCheckOverlay() {
    if (sysCheckOverlay) return sysCheckOverlay;
    sysCheckOverlay = document.createElement("div");
    sysCheckOverlay.id = "guashopSysCheckOverlay";
    sysCheckOverlay.className = "license-gate-overlay";
    sysCheckOverlay.style.zIndex = "10020";
    sysCheckOverlay.hidden = true;
    sysCheckOverlay.addEventListener("click", (e) => {
      if (e.target === sysCheckOverlay) {
        stopSysCheckPolling();
        sysCheckOverlay.hidden = true;
      }
    });
    document.body.appendChild(sysCheckOverlay);
    return sysCheckOverlay;
  }

  function renderSysCheckModal(data) {
    const host = ensureSysCheckOverlay();
    if (!data) return;
    const items = Array.isArray(data.items) ? data.items : [];
    const roots = Array.isArray(data.candidate_roots) ? data.candidate_roots : [];
    const channels = Array.isArray(data.channels) ? data.channels : [];
    const inst = data.installer || {};
    const isRunning = Boolean(inst.running);
    const hasMissing = Number(data.missing_count || 0) > 0 || (data.installable_targets || []).length > 0;
    const curChannel = document.getElementById("gsSysChannel")?.value || inst.channel || "auto";
    const curRoot = document.getElementById("gsSysInstallRoot")?.value || data.selected_install_root || "";

    const badge = (st) => {
      if (st === "ok") return '<span class="gs-sys-badge ok">已就绪</span>';
      if (st === "warn") return '<span class="gs-sys-badge warn">可选优化</span>';
      return '<span class="gs-sys-badge missing">待安装</span>';
    };

    host.innerHTML = `
      <div class="license-card-shell is-wide">
        <div class="license-card" role="dialog" aria-modal="true" aria-label="本机运行环境检测与自动修复">
          <button type="button" class="license-close-btn" id="btnCloseSysCheck" aria-label="关闭">×</button>
          <div class="license-brand-row">
            <div class="license-brand-left">
              <span class="license-logo-mark">ENV</span>
              <span class="license-brand-title">本机环境适配与语音模型检测</span>
            </div>
            <span class="license-ver-pill">非 C 盘智能适配</span>
          </div>
          <p class="license-subtitle" style="margin-bottom:10px;">自动检测并配置本机硬件加速、FFmpeg、Faster-Whisper、RapidOCR 与 Qwen3-TTS 本地语音环境</p>

          <div class="gs-sys-summary ${data.all_satisfied ? "" : "has-missing"}">
            <strong>${
              data.all_satisfied
                ? "本机核心运行环境已全部就绪，可直接顺畅出片"
                : `检测到 ${Number(data.missing_count || 0)} 项待补齐组件（支持国内镜像源一键安装）`
            }</strong>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button type="button" class="license-paste-btn" id="btnSysRecheck" style="height:30px;" ${isRunning ? "disabled" : ""}>重新检测</button>
              ${
                hasMissing
                  ? `<button type="button" class="license-activate-btn" id="btnSysInstallAll" style="width:auto;height:30px;padding:0 12px;font-size:12px;" ${isRunning ? "disabled" : ""}>一键安装缺失项</button>`
                  : ""
              }
            </div>
          </div>

          <div class="gs-sys-cfg-grid">
            <label>安装与模型缓存路径（优先非 C 盘）
              <select id="gsSysInstallRoot" ${isRunning ? "disabled" : ""}>
                ${roots.map((r) => `<option value="${escHtml(r.path)}" ${r.path === curRoot ? "selected" : ""}>${escHtml(r.label)}</option>`).join("")}
              </select>
            </label>
            <label>多渠道高速下载源
              <select id="gsSysChannel" ${isRunning ? "disabled" : ""}>
                ${channels.map((c) => `<option value="${escHtml(c.id)}" ${c.id === curChannel ? "selected" : ""}>${escHtml(c.label)}</option>`).join("")}
              </select>
            </label>
          </div>

          <div class="gs-sys-progress-box" id="gsSysProgressWrap" ${(!isRunning && !inst.error && !inst.completed) ? "hidden" : ""}>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:12px;font-weight:700;color:#1E3A8A;">
              <span id="gsSysPhaseText">${escHtml(inst.phase || "准备中...")}</span>
              <span id="gsSysPctText">${Number(inst.percent || 0).toFixed(1)}%</span>
            </div>
            <progress id="gsSysProgressBar" value="${Number(inst.percent || 0)}" max="100"></progress>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
              <small id="gsSysSpeedText" style="color:#334155;font-size:11px;">${
                inst.error
                  ? escHtml(inst.error)
                  : inst.speed_mbps
                  ? `实时速度 ${inst.speed_mbps} MB/s · 已下载 ${inst.downloaded_mb}/${inst.total_mb} MB`
                  : "自动安装配置中，支持断点续传"
              }</small>
              ${isRunning ? `<button type="button" class="license-paste-btn" id="btnSysCancelInstall" style="height:26px;padding:0 9px;font-size:11px;">暂停/取消</button>` : ""}
            </div>
            ${
              inst.logs && inst.logs.length
                ? `<div class="gs-sys-log-box" id="gsSysLogBox">${inst.logs.slice(-10).map(escHtml).join("<br>")}</div>`
                : ""
            }
          </div>

          <div class="gs-sys-list">
            ${items
              .map(
                (it) => `
              <div class="gs-sys-item ${it.status === "missing" ? "is-missing" : it.status === "warn" ? "is-warn" : ""}">
                <div style="min-width:0;flex:1;">
                  <div style="font-size:12.5px;font-weight:700;color:#0F172A;">${badge(it.status)}${escHtml(it.title)}</div>
                  <div style="font-size:11.5px;color:#334155;margin-top:3px;">${escHtml(it.summary || "")}</div>
                  ${it.detail ? `<div style="font-size:11px;color:#64748B;margin-top:2px;word-break:break-all;">${escHtml(it.detail)}</div>` : ""}
                </div>
                ${
                  it.can_install && it.install_target
                    ? `<button type="button" class="license-paste-btn" style="height:30px;padding:0 10px;font-size:11.5px;" data-sys-install="${escHtml(it.install_target)}" ${isRunning ? "disabled" : ""}>下载安装</button>`
                    : ""
                }
              </div>`
              )
              .join("")}
          </div>
        </div>
      </div>`;

    document.getElementById("btnCloseSysCheck")?.addEventListener("click", () => {
      stopSysCheckPolling();
      host.hidden = true;
    });
    document.getElementById("gsSysInstallRoot")?.addEventListener("change", async (e) => {
      try {
        const next = await fetchSysCheck(e.target.value);
        renderSysCheckModal(next);
      } catch (err) {
        toast(err.message || "切换目录检测失败", true);
      }
    });
    document.getElementById("btnSysRecheck")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = "检测中...";
      try {
        const selRoot = document.getElementById("gsSysInstallRoot")?.value || "";
        const next = await fetchSysCheck(selRoot);
        renderSysCheckModal(next);
        toast("已完成本机环境重新检测");
      } catch (err) {
        toast(err.message || "环境检测失败", true);
      }
    });

    async function startInstallTarget(targetKey) {
      const selRoot = document.getElementById("gsSysInstallRoot")?.value || "";
      const selCh = document.getElementById("gsSysChannel")?.value || "auto";
      try {
        const st = await callRpc("system_env_install_start", {
          target: targetKey,
          channel: selCh,
          install_root: selRoot,
        });
        if (lastSysCheckData) lastSysCheckData.installer = st;
        renderSysCheckModal(lastSysCheckData);
        startSysCheckPolling();
      } catch (err) {
        toast(err.message || "启动自动安装失败", true);
      }
    }

    document.getElementById("btnSysInstallAll")?.addEventListener("click", () => startInstallTarget("all_missing"));
    host.querySelectorAll("[data-sys-install]").forEach((btn) => {
      btn.addEventListener("click", () => startInstallTarget(btn.dataset.sysInstall));
    });
    document.getElementById("btnSysCancelInstall")?.addEventListener("click", async () => {
      try {
        await callRpc("system_env_install_cancel", {});
      } catch (_e) {}
    });
  }

  function startSysCheckPolling() {
    stopSysCheckPolling();
    sysCheckPollTimer = setInterval(async () => {
      if (!sysCheckOverlay || sysCheckOverlay.hidden) {
        stopSysCheckPolling();
        return;
      }
      try {
        const st = await callRpc("system_env_install_status", {});
        if (!st) return;
        const bar = document.getElementById("gsSysProgressBar");
        const pctEl = document.getElementById("gsSysPctText");
        const phEl = document.getElementById("gsSysPhaseText");
        const spEl = document.getElementById("gsSysSpeedText");
        const logEl = document.getElementById("gsSysLogBox");
        if (bar) bar.value = Number(st.percent || 0);
        if (pctEl) pctEl.textContent = `${Number(st.percent || 0).toFixed(1)}%`;
        if (phEl) phEl.textContent = st.phase || "";
        if (spEl) {
          spEl.textContent = st.error
            ? st.error
            : st.speed_mbps
            ? `实时速度 ${st.speed_mbps} MB/s · 已下载 ${st.downloaded_mb}/${st.total_mb} MB`
            : "正在配置与校验本地环境...";
        }
        if (logEl && Array.isArray(st.logs)) {
          logEl.innerHTML = st.logs.slice(-10).map(escHtml).join("<br>");
          logEl.scrollTop = logEl.scrollHeight;
        }
        if (!st.running) {
          stopSysCheckPolling();
          const selRoot = document.getElementById("gsSysInstallRoot")?.value || "";
          const fresh = await fetchSysCheck(selRoot);
          if (fresh) {
            fresh.installer = st;
            renderSysCheckModal(fresh);
          }
          if (st.completed) {
            toast("环境组件下载与自动适配已完成");
          }
        }
      } catch (_e) {}
    }, 450);
  }

  async function openSystemCheckModal() {
    const host = ensureSysCheckOverlay();
    host.hidden = false;
    host.innerHTML = `
      <div class="license-card-shell is-wide">
        <div class="license-card">
          <p style="margin:10px 0;font-size:13px;font-weight:700;color:#1E293B;">正在检测本机硬件、FFmpeg、Whisper 与 Qwen3-TTS 语音环境适配状态...</p>
        </div>
      </div>`;
    try {
      const data = await fetchSysCheck();
      renderSysCheckModal(data);
      if (data && data.installer && data.installer.running) {
        startSysCheckPolling();
      }
    } catch (err) {
      host.innerHTML = `
        <div class="license-card-shell">
          <div class="license-card">
            <p style="color:#B91C1C;font-weight:700;font-size:13px;">环境检测读取失败：${escHtml(err.message || err)}</p>
            <div style="display:flex;justify-content:flex-end;margin-top:12px;">
              <button type="button" class="license-paste-btn" id="btnErrSysClose">关闭</button>
            </div>
          </div>
        </div>`;
      document.getElementById("btnErrSysClose")?.addEventListener("click", () => {
        host.hidden = true;
      });
    }
  }

  function renderFooterMount(ver = DEFAULT_VERSION) {
    const mount = document.getElementById("licenseTopMount");
    if (!mount) return;
    mount.innerHTML = `
      <div class="gs-auth-card" title="GuaShop AI Studio · AGPL-3.0">
        <div class="gs-auth-top">
          <span class="gs-auth-badge"><span class="gs-dot-ok"></span>工作台就绪</span>
          <span class="gs-util-pill" style="height:22px;padding:0 8px;font-size:11px;">${escHtml(ver)}</span>
        </div>
        <div class="gs-auth-exp">作者微信：Jack775555</div>
      </div>
      <div class="gs-util-grid">
        <button type="button" class="gs-util-pill" id="licEnvCheckBtn" title="检测本机硬件、FFmpeg、Whisper 与 Qwen3-TTS 环境">环境检测</button>
        <button type="button" class="gs-util-pill" id="licClearCacheProxyBtn" title="清理过期的临时预渲染与音频切片缓存">清理缓存</button>
      </div>`;
    mount.querySelector("#licEnvCheckBtn")?.addEventListener("click", () => openSystemCheckModal());
    mount.querySelector("#licClearCacheProxyBtn")?.addEventListener("click", () => {
      const legacyBtn = document.getElementById("btnFooterClearCache");
      if (legacyBtn) {
        legacyBtn.click();
      } else {
        callRpc("clear_temp_cache", {})
          .then(() => toast("已清理过期临时渲染缓存"))
          .catch(() => {});
      }
    });
  }

  function applyState(lic) {
    const ver = (lic && (lic.display_version || lic.displayVersion)) || DEFAULT_VERSION;
    renderFooterMount(ver);
    return { authorized: true, status: "authorized", display_version: ver };
  }

  document.addEventListener("DOMContentLoaded", () => {
    renderFooterMount(DEFAULT_VERSION);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && sysCheckOverlay && !sysCheckOverlay.hidden) {
        stopSysCheckPolling();
        sysCheckOverlay.hidden = true;
      }
    });
  });

  window.GuaLicense = {
    applyState,
    handleGateError: () => {},
    openLoginGate: () => {},
    closeLoginGate: () => {},
    openLicenseDetailModal: () => {},
    openNoticeModal: () => {},
    openUpdateModal: () => {},
    openSystemCheckModal,
  };
})();
