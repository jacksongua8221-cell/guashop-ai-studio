(() => {
  if (window.__gsIsoPluginV57Ready) {
    if (typeof window.__gsIsoScanRows === "function") window.__gsIsoScanRows();
    return "already_ready";
  }
  window.__gsIsoPluginV57Ready = true;
  if (window.__gsBuyinWaitTimer) {
    clearInterval(window.__gsBuyinWaitTimer);
    window.__gsBuyinWaitTimer = null;
  }
  // Clean up any older isolated UI style/host if hot-upgraded in-place
  try {
    document.querySelectorAll("[data-gs-iso-ui], #gs-iso-row-style, .gs-insight-trigger-btn").forEach((el) => el.remove());
  } catch (_) {}

  const isExtensionEnv = Boolean(typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.id);
  const outbox = [];
  const pendingCallbacks = new Map();
  let reqSeq = 1;

  window.__gsIsoDrain = function () {
    if (!outbox.length) return "";
    const batch = outbox.splice(0, 24);
    return JSON.stringify(batch);
  };

  window.__gsIsoDeliver = function (resp) {
    if (!resp || typeof resp !== "object") return;
    if (resp.push_command) {
      handleHostPushCommand(resp.push_command, resp.payload || {});
      return;
    }
    const cb = pendingCallbacks.get(resp.reqId);
    if (cb) {
      pendingCallbacks.delete(resp.reqId);
      cb(resp);
    }
  };

  function sendPluginRpc(action, payload) {
    return new Promise((resolve) => {
      const reqId = "req_" + Date.now() + "_" + (reqSeq++);
      if (isExtensionEnv) {
        try {
          chrome.runtime.sendMessage({ type: "gs_ext_rpc", reqId, action, payload: payload || {} }, (res) => {
            resolve(res || { ok: false, error: (chrome.runtime.lastError && chrome.runtime.lastError.message) || "连接主程序失败" });
          });
          return;
        } catch (err) {
          resolve({ ok: false, error: String(err) });
          return;
        }
      }
      const timer = setTimeout(() => {
        if (pendingCallbacks.has(reqId)) {
          pendingCallbacks.delete(reqId);
          resolve({ ok: false, error: "主程序响应超时，请点顶栏「补注插件」重试" });
        }
      }, 15000);
      pendingCallbacks.set(reqId, (res) => {
        clearTimeout(timer);
        resolve(res || { ok: false });
      });
      outbox.push({ reqId, action, payload: Object.assign({ page_url: location.href, page_title: document.title }, payload || {}) });
    });
  }

  function escHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function copyText(txt) {
    const val = String(txt || "").trim();
    if (!val) return false;
    try {
      await navigator.clipboard.writeText(val);
      return true;
    } catch (_) {
      try {
        const ta = document.createElement("textarea");
        ta.value = val;
        ta.style.cssText = "position:fixed;left:-9999px;top:-9999px;opacity:0;";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
        return true;
      } catch (__) {
        const r = await sendPluginRpc("clipboard_set", { text: val });
        return Boolean(r && r.ok);
      }
    }
  }

  // Shadow-DOM Host for Toast, Corner Pill (external browser mode), and 图1 `视频复制列表` Modal
  let uiHost = null;
  let shadow = null;
  let modalWrap = null;
  let toastEl = null;
  let pillWrap = null;

  function ensureShadowUi() {
    if (shadow && uiHost && document.documentElement.contains(uiHost)) return shadow;
    uiHost = document.createElement("div");
    uiHost.setAttribute("data-gs-iso-ui", "v46");
    uiHost.style.cssText = "position:fixed;z-index:2147483640;left:0;top:0;width:0;height:0;pointer-events:none;";
    document.documentElement.appendChild(uiHost);
    shadow = uiHost.attachShadow({ mode: "closed" });
    shadow.innerHTML = `
      <style>
        * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Microsoft YaHei", "PingFang SC", sans-serif; }
        .gs-toast {
          position: fixed; top: 20px; left: 50%; transform: translateX(-50%);
          background: rgba(15, 23, 42, 0.94); color: #FFF; padding: 8px 16px; border-radius: 8px;
          font-size: 12.5px; font-weight: 600; box-shadow: 0 10px 26px rgba(15,23,42,0.25);
          pointer-events: none; opacity: 0; transition: opacity 0.18s ease; z-index: 2147483647;
        }
        .gs-toast.is-show { opacity: 1; }
        .gs-toast.is-err { background: rgba(185, 28, 28, 0.96); }

        .gs-corner-pill {
          position: fixed; right: 18px; bottom: 18px; pointer-events: auto;
          display: inline-flex; align-items: center; gap: 6px;
          background: rgba(15, 23, 42, 0.93); color: #F8FAFC;
          border: 1px solid rgba(148, 163, 184, 0.35); border-radius: 999px;
          padding: 6px 12px; box-shadow: 0 8px 24px rgba(15, 23, 42, 0.25);
          font-size: 12px; z-index: 2147483642;
        }
        .gs-corner-pill.is-embedded-hidden { display: none; }
        .gs-dot { width: 7px; height: 7px; border-radius: 50%; background: #10B981; flex-shrink: 0; }
        .gs-pill-btn {
          border: 1px solid rgba(148,163,184,0.4); background: rgba(255,255,255,0.1);
          color: #FFF; border-radius: 999px; padding: 3px 10px; font-size: 11.5px; font-weight: 600;
          cursor: pointer; transition: background 0.15s;
        }
        .gs-pill-btn:hover { background: rgba(59, 130, 246, 0.85); border-color: #60A5FA; }
        .gs-pill-btn.is-primary { background: #2563EB; border-color: #3B82F6; }
        .gs-pill-btn.is-primary:hover { background: #1D4ED8; }

        /* 图 1: 视频复制列表 Modal */
        .gs-modal-mask {
          position: fixed; inset: 0; background: rgba(15, 23, 42, 0.42);
          display: none; align-items: center; justify-content: center;
          pointer-events: auto; z-index: 2147483645; padding: 20px;
        }
        .gs-modal-mask.is-open { display: flex; }
        .gs-modal {
          width: min(1040px, 95vw); max-height: 86vh; background: #FFFFFF;
          border-radius: 12px; box-shadow: 0 22px 60px rgba(15, 23, 42, 0.26);
          display: flex; flex-direction: column; overflow: hidden; border: 1px solid #E2E8F0;
        }
        .gs-m-hd {
          padding: 14px 20px 10px; border-bottom: 1px solid #F1F5F9;
          display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
        }
        .gs-m-title { font-size: 16px; font-weight: 700; color: #0F172A; margin: 0 0 6px; }
        .gs-m-sub-pill {
          display: inline-flex; align-items: center; gap: 6px;
          background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px;
          padding: 2px 9px; font-size: 12px; color: #334155; font-weight: 600;
        }
        .gs-m-sub-info { font-size: 12px; color: #64748B; margin-top: 5px; }
        .gs-m-close {
          border: none; background: transparent; font-size: 20px; line-height: 1;
          color: #94A3B8; cursor: pointer; padding: 4px 8px; border-radius: 6px;
        }
        .gs-m-close:hover { background: #F1F5F9; color: #0F172A; }

        .gs-m-toolbar {
          padding: 10px 20px; background: #FFFFFF; border-bottom: 1px solid #E2E8F0;
          display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
        }
        .gs-chk-lbl {
          display: inline-flex; align-items: center; gap: 7px; font-size: 13px;
          color: #1E293B; font-weight: 600; cursor: pointer; user-select: none;
        }
        .gs-chk-lbl input { width: 15px; height: 15px; cursor: pointer; accent-color: #2563EB; }
        .gs-m-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .gs-act-btn {
          border-radius: 6px; padding: 6px 14px; font-size: 12.5px; font-weight: 600;
          cursor: pointer; border: 1px solid #CBD5E1; background: #FFFFFF; color: #334155;
          transition: all 0.14s;
        }
        .gs-act-btn:hover { background: #F8FAFC; border-color: #94A3B8; }
        .gs-act-btn.is-amber { background: #FFFBEB; border-color: #FCD34D; color: #B45309; }
        .gs-act-btn.is-amber:hover { background: #FEF3C7; border-color: #F59E0B; }
        .gs-act-btn.is-purple { background: #EFF6FF; border-color: #93C5FD; color: #1D4ED8; }
        .gs-act-btn.is-purple:hover { background: #DBEAFE; }
        .gs-act-btn.is-blue { background: #2563EB; border-color: #1D4ED8; color: #FFFFFF; }
        .gs-act-btn.is-blue:hover { background: #1D4ED8; }

        .gs-m-body {
          flex: 1; overflow-y: auto; padding: 12px 20px; background: #F8FAFC;
          display: flex; flex-direction: column; gap: 10px;
        }
        .gs-grp-card {
          background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px;
          padding: 12px 14px; display: flex; align-items: flex-start; gap: 14px;
        }
        .gs-grp-left {
          width: 265px; flex-shrink: 0; display: flex; align-items: flex-start; gap: 10px;
        }
        .gs-grp-chk { width: 16px; height: 16px; margin-top: 4px; cursor: pointer; accent-color: #2563EB; flex-shrink: 0; }
        .gs-grp-cover {
          width: 58px; height: 58px; border-radius: 6px; object-fit: cover;
          border: 1px solid #E2E8F0; background: #F1F5F9; flex-shrink: 0;
        }
        .gs-grp-meta { min-width: 0; flex: 1; }
        .gs-grp-title {
          font-size: 13px; font-weight: 600; color: #0F172A; line-height: 1.4;
          display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
        }
        .gs-grp-rank { font-size: 12px; color: #64748B; margin-top: 5px; }

        .gs-grp-right {
          flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
        }
        .gs-v-list { display: flex; align-items: flex-start; gap: 9px; flex-wrap: wrap; flex: 1; }
        .gs-v-item {
          width: 82px; cursor: pointer; user-select: none; display: flex; flex-direction: column; align-items: center;
        }
        .gs-v-thumb-box {
          position: relative; width: 76px; height: 76px; border-radius: 8px; overflow: hidden;
          border: 2px solid #E2E8F0; background: #0F172A; transition: border-color 0.14s, transform 0.12s;
        }
        .gs-v-item.is-selected .gs-v-thumb-box {
          border-color: #2563EB; box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.22);
        }
        .gs-v-thumb-box img { width: 100%; height: 100%; object-fit: cover; display: block; }
        .gs-v-idx {
          position: absolute; right: 4px; bottom: 4px; background: rgba(15,23,42,0.75);
          color: #FFF; font-size: 10.5px; font-weight: 700; padding: 1px 5px; border-radius: 4px;
        }
        .gs-v-check {
          position: absolute; left: 4px; top: 4px; width: 18px; height: 18px; border-radius: 4px;
          background: rgba(15,23,42,0.45); border: 1.5px solid #FFF; color: #FFF;
          display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 800;
        }
        .gs-v-item.is-selected .gs-v-check { background: #2563EB; border-color: #2563EB; }
        .gs-v-play {
          position: absolute; right: 4px; top: 4px; width: 19px; height: 19px; border-radius: 50%;
          background: rgba(15,23,42,0.68); color: #FFF; border: 1px solid rgba(255,255,255,0.75);
          display: flex; align-items: center; justify-content: center; font-size: 9.5px; cursor: pointer;
        }
        .gs-v-play:hover { background: #2563EB; border-color: #FFF; }
        .gs-v-time {
          font-size: 10.5px; color: #64748B; text-align: center; line-height: 1.25;
          margin-top: 4px; font-variant-numeric: tabular-nums;
        }
        .gs-more-btn {
          background: #2563EB; color: #FFFFFF; border: none; border-radius: 6px;
          padding: 6px 12px; font-size: 12px; font-weight: 600; cursor: pointer; flex-shrink: 0;
        }
        .gs-more-btn:hover { background: #1D4ED8; }

        .gs-m-ft {
          padding: 10px 20px; background: #FFFFFF; border-top: 1px solid #E2E8F0;
          display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; color: #475569;
        }
        .gs-clear-link { border: none; background: transparent; color: #64748B; cursor: pointer; font-size: 12.5px; }
        .gs-clear-link:hover { color: #DC2626; text-decoration: underline; }
      </style>
      <div class="gs-toast" id="gsToast"></div>
      <div class="gs-corner-pill" id="gsCornerPill">
        <span class="gs-dot" id="gsConnDot" title="已连接瓜瓜带货大师桌面端"></span>
        <span style="font-weight:700;" id="gsConnLabel">瓜瓜插件</span>
        <button type="button" class="gs-pill-btn is-primary" id="gsBtnReadPage" title="读取本页全部带货视频并自由勾选送入一刀不剪或 1:1 复刻">读取本页列表</button>
        <button type="button" class="gs-pill-btn" id="gsBtnCurToFission" style="background:rgba(245,158,11,0.24);border-color:rgba(251,191,36,0.65);color:#FDE68A;" title="一键提取当前正在播放/打开的视频源直接送入「一刀不剪」">当前视频送一刀不剪</button>
        <button type="button" class="gs-pill-btn" id="gsBtnCurToClone" style="background:rgba(59,130,246,0.28);border-color:rgba(147,197,253,0.7);color:#DBEAFE;" title="一键提取当前正在播放/打开的视频源直接送入「1:1 爆款复刻」">当前视频送1:1复刻</button>
        <button type="button" class="gs-pill-btn" id="gsBtnHarvestLinks" title="采集并复制本页全部无水印视频链接">采集链接</button>
      </div>
      <div class="gs-modal-mask" id="gsModalMask">
        <div class="gs-modal" role="dialog" aria-modal="true">
          <div class="gs-m-hd">
            <div>
              <h3 class="gs-m-title">视频复制列表</h3>
              <div class="gs-m-sub-pill" id="gsModalBoardTag">• 当前页带货视频列表</div>
              <div class="gs-m-sub-info" id="gsModalSummaryInfo">共 0 条视频</div>
            </div>
            <button type="button" class="gs-m-close" id="gsModalClose" title="关闭">×</button>
          </div>
          <div class="gs-m-toolbar">
            <label class="gs-chk-lbl">
              <input type="checkbox" id="gsModalSelectAll" />
              <span>全选</span>
            </label>
            <div class="gs-m-actions">
              <button type="button" class="gs-act-btn is-amber" id="gsActSendFission">填入一刀不剪</button>
              <button type="button" class="gs-act-btn is-purple" id="gsActSendClone">送 1:1 复刻</button>
              <button type="button" class="gs-act-btn" id="gsActCopyLinks">复制选中</button>
              <button type="button" class="gs-act-btn is-blue" id="gsActDownload">下载选中</button>
            </div>
          </div>
          <div class="gs-m-body" id="gsModalBody"></div>
          <div class="gs-m-ft">
            <span id="gsModalFootStat">本页 0 条视频，已选 0 条</span>
            <button type="button" class="gs-clear-link" id="gsModalClearSel">清空</button>
          </div>
        </div>
      </div>
    `;
    toastEl = shadow.getElementById("gsToast");
    modalWrap = shadow.getElementById("gsModalMask");
    pillWrap = shadow.getElementById("gsCornerPill");

    if (window.__gsEmbeddedMode) {
      pillWrap.classList.add("is-embedded-hidden");
    }

    shadow.getElementById("gsBtnReadPage").onclick = () => openVideoCopyListModal(false);
    shadow.getElementById("gsBtnHarvestLinks").onclick = () => openVideoCopyListModal(true);
    const btnCurFis = shadow.getElementById("gsBtnCurToFission");
    if (btnCurFis) btnCurFis.onclick = () => sendCurrentPageVideoDirect("fission", "送入一刀不剪队列");
    const btnCurCln = shadow.getElementById("gsBtnCurToClone");
    if (btnCurCln) btnCurCln.onclick = () => sendCurrentPageVideoDirect("clone", "送入 1:1 爆款复刻");
    shadow.getElementById("gsModalClose").onclick = () => modalWrap.classList.remove("is-open");
    modalWrap.onclick = (e) => {
      if (e.target === modalWrap) modalWrap.classList.remove("is-open");
    };
    return shadow;
  }

  function showToast(msg, isErr) {
    ensureShadowUi();
    if (!toastEl) return;
    toastEl.textContent = String(msg || "");
    toastEl.className = "gs-toast is-show" + (isErr ? " is-err" : "");
    clearTimeout(toastEl._timer);
    toastEl._timer = setTimeout(() => {
      toastEl.classList.remove("is-show");
    }, 2600);
  }

  // ==================== Modal State for 图1 `视频复制列表` ====================
  const copyModalState = {
    groups: [],
    expandedGroups: new Set(),
    selectedKeys: new Set(),
    videoByKey: new Map(),
  };

  function guessPagePlatform() {
    const h = location.hostname.toLowerCase();
    if (h.includes("compass.jinritemai.com") || h.includes("fxg.jinritemai.com")) return "compass";
    if (h.includes("buyin.jinritemai.com")) return "buyin";
    if (h.includes("qianchuan.jinritemai.com") || h.includes("oceanengine.com")) return "qianchuan";
    if (h.includes("chanmama.com")) return "chanmama";
    if (h.includes("kuaishou.com") || h.includes("kwaixiaodian.com")) return "kuaishou_jinniu";
    if (h.includes("qq.com")) return "wechat_channels";
    return "douyin";
  }

  function extractDirectVideoSrcFromElement(vEl) {
    if (!vEl) return "";
    const cands = [vEl.currentSrc, vEl.src, vEl.getAttribute && vEl.getAttribute("src")];
    const sources = vEl.querySelectorAll ? Array.from(vEl.querySelectorAll("source[src]")) : [];
    for (const s of sources) {
      cands.push(s.src || s.getAttribute("src") || "");
    }
    for (const raw of cands) {
      const u = String(raw || "").trim();
      if (/^https?:\/\//i.test(u) && !/\.m3u8(\?|$)/i.test(u)) return u;
    }
    return "";
  }

  function findRecentDirectVideoResourceUrl() {
    try {
      const entries = (window.performance && window.performance.getEntriesByType && window.performance.getEntriesByType("resource")) || [];
      const streamRx = /(douyinvod\.com|bytevcloudcdn\.com|zjcdn\.com|ecombdvideo|bdxiguaimg\.com|tos-cn-v-|\/aweme\/v1\/play|mime_type=video_mp4|kwimgs\.com.*\.mp4|kwaicdn\.com.*\.mp4|yximgs\.com.*\.mp4|finder\.video\.qq\.com|wxsnsdy\.tc\.qq\.com|adsmind\.gdtimg\.com|svp\.tencent-cloud\.com|ads_svp_video|xhscdn\.com.*\.mp4)/i;
      for (let i = entries.length - 1; i >= 0; i--) {
        const u = String((entries[i] && entries[i].name) || "");
        if (!u || !/^https?:\/\//i.test(u) || !streamRx.test(u)) continue;
        if (/\.(m4s|ts|mpd)(\?|$)|range=\d+-\d+|bytestart=/i.test(u)) continue;
        return u;
      }
    } catch (_) {}
    return "";
  }

  function extractCurrentActiveVideoOnPage() {
    const plat = guessPagePlatform();
    const href = String(location.href || "");
    const urlAid =
      ((href.match(/douyin\.com\/(?:video|note)\/(\d{15,23})/i) || [])[1]) ||
      ((href.match(/[?&](?:modal_id|aweme_id|item_ids|vid)=(\d{15,23})/i) || [])[1]) ||
      "";
    const ksId = ((href.match(/kuaishou\.com\/short-video\/([A-Za-z0-9_-]{8,32})/i) || [])[1]) || "";

    // Inspect visible <video> elements on page (prioritize playing / largest viewport player)
    const vids = Array.from(document.querySelectorAll("video"));
    let bestV = null;
    let bestScore = -1;
    for (const v of vids) {
      const rc = v.getBoundingClientRect();
      const area = Math.max(0, rc.width) * Math.max(0, rc.height);
      if (area < 3600) continue;
      const inVp = rc.bottom > 40 && rc.top < window.innerHeight - 40 && rc.right > 40 && rc.left < window.innerWidth - 40;
      if (!inVp) continue;
      let score = area + (!v.paused ? 500000 : 0) + (extractDirectVideoSrcFromElement(v) ? 250000 : 0);
      if (score > bestScore) {
        bestScore = score;
        bestV = v;
      }
    }

    let directUrl = extractDirectVideoSrcFromElement(bestV);
    let domAid = urlAid;
    let coverUrl = (bestV && bestV.poster && /^https?:\/\//i.test(bestV.poster) ? bestV.poster : "") || "";
    let dur = bestV && Number.isFinite(bestV.duration) && bestV.duration > 0.5 ? Number(bestV.duration.toFixed(1)) : 0;
    let title = "";

    if (bestV) {
      const card = bestV.closest("[data-e2e='feed-active-video'], [data-aweme-id], [data-video-id], [role='dialog'], [class*='modal'], [class*='player'], [class*='video']") || bestV.parentElement;
      if (card) {
        if (!domAid) {
          domAid =
            card.getAttribute("data-aweme-id") ||
            card.getAttribute("data-video-id") ||
            (((card.querySelector("a[href*='/video/']") || {}).href || "").match(/\/video\/(\d{15,23})/) || [])[1] ||
            "";
        }
        if (!coverUrl) {
          const im = card.querySelector("img[src^='http']");
          if (im && !(im.src || "").includes("/play.png")) coverUrl = im.currentSrc || im.src || "";
        }
        const descEl = card.querySelector("[data-e2e='video-desc'], h1, [class*='title'], [class*='desc']");
        if (descEl && (descEl.innerText || "").trim().length >= 3) {
          title = (descEl.innerText || "").split("\n")[0].trim().slice(0, 90);
        }
      }
      if (!directUrl && !domAid) {
        directUrl = findRecentDirectVideoResourceUrl();
      }
    }

    if (!directUrl && !domAid && !ksId) {
      return null;
    }

    const cleanTitle =
      title ||
      String(document.title || "")
        .replace(/\s*[-|｜_]\s*(抖音|抖音电商罗盘|巨量百应|巨量千川|快手|蝉妈妈).*$/g, "")
        .trim()
        .slice(0, 90) ||
      "外部浏览器同步视频";

    const shareUrl = domAid
      ? ("https://www.douyin.com/video/" + domAid)
      : (ksId ? ("https://www.kuaishou.com/short-video/" + ksId) : (directUrl || href));

    return {
      key: domAid || ksId || directUrl || href,
      aweme_id: domAid,
      video_url: directUrl,
      share_url: shareUrl,
      cover_url: coverUrl,
      title: cleanTitle,
      duration: dur,
      platform: plat,
    };
  }

  async function sendCurrentPageVideoDirect(targetAction, label) {
    ensureShadowUi();
    const curVid = extractCurrentActiveVideoOnPage();
    if (!curVid) {
      showToast("当前页未检测到正在播放的单条视频，正在为您打开本页视频选择列表...");
      await openVideoCopyListModal(false);
      return;
    }
    showToast(`正在将当前视频${label}并同步唤起主程序...`);
    const res = await sendPluginRpc("batch_selected_videos_action", {
      target: targetAction,
      videos: [curVid],
    });
    if (res && res.ok !== false) {
      showToast(`已成功将当前视频${label}（软件已自动切入对应工作台）`);
    } else {
      showToast(`同步失败：${(res && res.error) || "请先打开瓜瓜带货大师桌面端"}`, true);
    }
  }

  function collectDomFallbackGroups() {
    // Used in external browsers & SSR pages when passive CDP cache has not captured an API packet yet
    const groups = [];
    const seenVid = new Set();
    const plat = guessPagePlatform();
    const rows = Array.from(document.querySelectorAll("tr, [class*='table-row'], [class*='TableRow'], [class*='item-row'], [class*='list-item']"));
    let rankCounter = 1;
    for (const r of rows) {
      const links = Array.from(r.querySelectorAll("a[href*='douyin.com/video/'], a[href^='/video/'], a[href*='aweme_id='], a[href*='kuaishou.com/short-video/'], [data-aweme-id], [data-video-id]"));
      const vids = [];
      for (const a of links) {
        const href = a.href || a.getAttribute("href") || "";
        const aid =
          a.getAttribute("data-aweme-id") ||
          a.getAttribute("data-video-id") ||
          ((href.match(/\/video\/(\d{15,23})/) || [])[1]) ||
          ((href.match(/aweme_id=(\d{15,23})/) || [])[1]) ||
          ((href.match(/short-video\/([A-Za-z0-9_-]{8,32})/) || [])[1]) ||
          "";
        if (!aid || seenVid.has(aid)) continue;
        seenVid.add(aid);
        const img = a.querySelector("img") || r.querySelector("img");
        const cov = (img && (img.currentSrc || img.src)) || "";
        if (cov.includes("/play.png")) continue;
        const isDyAid = /^\d{15,23}$/.test(aid);
        vids.push({
          key: aid,
          aweme_id: isDyAid ? aid : "",
          share_url: isDyAid ? ("https://www.douyin.com/video/" + aid) : (href.startsWith("http") ? href : location.href),
          video_url: "",
          cover_url: cov,
          title: (r.innerText || "").split("\n")[0].slice(0, 80) || ("带货视频 #" + aid.slice(-6)),
          publish_time: "",
          platform: plat,
        });
      }
      if (vids.length) {
        const pInfo = extractRowProductInfo(r);
        const pTitle = pInfo.title || (r.innerText || "").split("\n").map((x) => x.trim()).find((x) => x.length >= 6 && !/^\d+$/.test(x)) || vids[0].title;
        groups.push({
          group_id: pInfo.id || ("dom_" + rankCounter),
          rank: rankCounter++,
          product_id: pInfo.id,
          product_title: pTitle,
          product_cover: pInfo.imgSrc || vids[0].cover_url,
          videos: vids,
        });
      } else {
        // Ranked product table row (e.g. Buyin 选品广场 or Compass 商品榜) where associated videos load per-product
        const pInfo = extractRowProductInfo(r);
        if (pInfo.id && pInfo.title) {
          groups.push({
            group_id: pInfo.id,
            rank: rankCounter++,
            product_id: pInfo.id,
            product_title: pInfo.title,
            product_cover: pInfo.imgSrc || "",
            videos: [],
            lazy_load_videos: true,
          });
        }
      }
    }

    // Also support Douyin / Kuaishou grid cards (search results, creator home, short-video center) & active <video> player
    if (!groups.length) {
      const cardAnchors = Array.from(document.querySelectorAll("a[href*='/video/'], a[href*='short-video/']"));
      const gridVids = [];
      for (const a of cardAnchors) {
        const href = a.href || a.getAttribute("href") || "";
        const aid = ((href.match(/\/video\/(\d{15,23})/) || [])[1]) || ((href.match(/short-video\/([A-Za-z0-9_-]{8,32})/) || [])[1]) || "";
        if (!aid || seenVid.has(aid)) continue;
        seenVid.add(aid);
        const card = a.closest("li, [class*='card'], [class*='item']") || a;
        const im = a.querySelector("img") || card.querySelector("img");
        const cov = (im && (im.currentSrc || im.src)) || "";
        const txt = ((card.innerText || a.innerText || "").split("\n").map((s) => s.trim()).find((s) => s.length >= 4 && !/^\d+[:：]\d+$/.test(s)) || ("爆款视频 #" + aid.slice(-6))).slice(0, 80);
        const isDyAid = /^\d{15,23}$/.test(aid);
        gridVids.push({
          key: aid,
          aweme_id: isDyAid ? aid : "",
          share_url: isDyAid ? ("https://www.douyin.com/video/" + aid) : href,
          video_url: "",
          cover_url: cov,
          title: txt,
          publish_time: "",
          platform: plat,
        });
      }
      const activeSingle = extractCurrentActiveVideoOnPage();
      if (activeSingle && !seenVid.has(activeSingle.key)) {
        gridVids.unshift(activeSingle);
      }
      if (gridVids.length) {
        groups.push({
          group_id: "page_videos_1",
          rank: 1,
          product_id: "",
          product_title: (document.title || "当前页面视频列表").slice(0, 48),
          product_cover: gridVids[0].cover_url || "",
          videos: gridVids,
        });
      }
    }
    return groups;
  }

  function getRecentRankResourceUrls() {
    try {
      const entries = (window.performance && window.performance.getEntriesByType && window.performance.getEntriesByType("resource")) || [];
      const rx = /(compass_api\/(?:shop|app|multi_shop)\/(?:product|video|mall)|business_api\/shop\/(?:product|video)|ffa\/content[-_]?tool|\/pc\/selection\/|\/api\/creation\/v1\/aweme\/get-aweme-list|chanmama\.com\/v\d+.*rank)/i;
      const out = [];
      for (let i = entries.length - 1; i >= 0 && out.length < 6; i--) {
        const u = String((entries[i] && entries[i].name) || "");
        if (!u || !rx.test(u) || /slardar|secsdk|verify\.snssdk|verifycenter|pack_detail|config_center|price_bin|entity_by_ref/i.test(u)) continue;
        if (!out.includes(u)) out.push(u);
      }
      return out;
    } catch (_) {
      return [];
    }
  }

  async function tryFetchRecentRankingResourceSameOrigin() {
    const urls = getRecentRankResourceUrls();
    if (!urls.length) return [];
    // 1. Try backend `bdms.js`-signed session replay first (works in both embedded CDP & external browser when desktop session is logged in!)
    try {
      const signedRes = await sendPluginRpc("replay_ranking_resource_signed", { candidate_urls: urls });
      if (signedRes && signedRes.data && Array.isArray(signedRes.data.groups) && signedRes.data.groups.length) {
        return signedRes.data.groups;
      }
    } catch (_) {}
    // 2. External daily Chrome/Edge MV3 same-origin fallback
    if (isExtensionEnv) {
      try {
        for (const u of urls) {
          const r = await window.fetch(u, { credentials: "include" });
          if (!r.ok) continue;
          const j = await r.json();
          if (j && typeof j === "object") {
            const ing = await sendPluginRpc("ingest_passive_api_json", { api_url: u, payload: j });
            if (ing && ing.data && Array.isArray(ing.data.groups) && ing.data.groups.length) {
              return ing.data.groups;
            }
          }
        }
      } catch (_) {}
    }
    return [];
  }

  async function openVideoCopyListModal(autoCopyAllLinks) {
    ensureShadowUi();
    showToast("正在读取当前页榜单商品与关联带货视频...");
    const domGroups = collectDomFallbackGroups();
    const res = await sendPluginRpc("read_current_page_videos", {});
    const data = (res && res.data) || res || {};
    let groups = Array.isArray(data.groups) && data.groups.length ? data.groups : [];
    const hasPassiveVideos = groups.some((g) => Array.isArray(g.videos) && g.videos.length > 0);
    if (!groups.length || !hasPassiveVideos) {
      const replayed = await tryFetchRecentRankingResourceSameOrigin();
      if (replayed.length) groups = replayed;
    }
    if (!groups.length) {
      groups = domGroups;
    }

    if (!groups.length) {
      showToast("当前页暂未检测到带货视频列表（请先进入短视频榜/商品短视频榜或等待列表加载完成）", true);
      return;
    }

    copyModalState.groups = groups;
    copyModalState.expandedGroups.clear();
    copyModalState.selectedKeys.clear();
    copyModalState.videoByKey.clear();
    let totalVideos = 0;
    for (const g of groups) {
      for (const v of (g.videos || [])) {
        const k = String(v.key || v.aweme_id || v.share_url || Math.random());
        v.key = k;
        copyModalState.videoByKey.set(k, Object.assign({}, v, { product_id: g.product_id || "", product_title: g.product_title || "" }));
        totalVideos++;
      }
    }

    if (autoCopyAllLinks && totalVideos > 0) {
      const allVids = Array.from(copyModalState.videoByKey.values());
      let allLinks = allVids.map((v) => v.share_url || v.video_url).filter(Boolean);
      if (allLinks.length < allVids.length) {
        const rslv = await sendPluginRpc("resolve_video_refs_live", { videos: allVids });
        if (rslv && Array.isArray(rslv.links) && rslv.links.length) {
          allLinks = rslv.links;
        }
      }
      if (allLinks.length) {
        await copyText(allLinks.join("\n"));
        showToast(`已一键采集并复制当前页 ${allLinks.length} 条无水印视频链接（也可在列表中勾选直推一刀不剪）`);
      }
    }

    const boardLabel = data.board_label || document.title || location.hostname;
    shadow.getElementById("gsModalBoardTag").textContent = "• " + boardLabel;
    shadow.getElementById("gsModalSummaryInfo").textContent =
      `排名 1–${groups.length} · 本页 ${totalVideos} 条真实带货视频（0 干扰缩略图）`;

    renderVideoCopyListBody();
    modalWrap.classList.add("is-open");
  }

  function renderVideoCopyListBody() {
    const body = shadow.getElementById("gsModalBody");
    const chkAll = shadow.getElementById("gsModalSelectAll");
    const footStat = shadow.getElementById("gsModalFootStat");
    const totalCount = copyModalState.videoByKey.size;
    const selCount = copyModalState.selectedKeys.size;
    chkAll.checked = totalCount > 0 && selCount === totalCount;
    footStat.textContent = `本页 ${totalCount} 条视频，已选 ${selCount} 条`;

    body.innerHTML = copyModalState.groups.map((g, gIdx) => {
      const vids = Array.isArray(g.videos) ? g.videos : [];
      const expanded = copyModalState.expandedGroups.has(g.group_id);
      const visibleVids = expanded ? vids : vids.slice(0, 5);
      const hiddenCount = Math.max(0, vids.length - 5);
      const allGrpChecked = vids.length > 0 && vids.every((v) => copyModalState.selectedKeys.has(v.key));

      return `
        <div class="gs-grp-card" data-gid="${escHtml(g.group_id)}">
          <div class="gs-grp-left">
            <input type="checkbox" class="gs-grp-chk" data-grp-idx="${gIdx}" ${allGrpChecked ? "checked" : ""} ${!vids.length && !g.product_id ? "disabled" : ""} />
            ${g.product_cover ? `<img class="gs-grp-cover" src="${escHtml(g.product_cover)}" alt="" loading="lazy" />` : `<div class="gs-grp-cover"></div>`}
            <div class="gs-grp-meta">
              <div class="gs-grp-title" title="${escHtml(g.product_title)}">${escHtml(g.product_title)}</div>
              <div class="gs-grp-rank">排名: ${escHtml(g.rank || (gIdx + 1))}${g.sales_text ? ` · ${escHtml(g.sales_text)}` : ""}</div>
            </div>
          </div>
          <div class="gs-grp-right">
            <div class="gs-v-list">
              ${visibleVids.length ? visibleVids.map((v, vIdx) => {
                const isSel = copyModalState.selectedKeys.has(v.key);
                const tsParts = String(v.publish_time || "").split(" ");
                return `
                  <div class="gs-v-item ${isSel ? "is-selected" : ""}" data-vkey="${escHtml(v.key)}" title="${escHtml(v.title || "")}">
                    <div class="gs-v-thumb-box">
                      ${v.cover_url ? `<img src="${escHtml(v.cover_url)}" alt="" loading="lazy" />` : ""}
                      <span class="gs-v-check">${isSel ? '<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M3 8.5l3.2 3.2L13 4.8"/></svg>' : ""}</span>
                      <span class="gs-v-play" data-preview-vkey="${escHtml(v.key)}" title="点击预览该条视频"><svg viewBox="0 0 16 16" width="10" height="10" fill="currentColor"><path d="M5 3.5l8 4.5-8 4.5z"/></svg></span>
                      <span class="gs-v-idx">${vIdx + 1}</span>
                    </div>
                    ${v.publish_time ? `<div class="gs-v-time">${escHtml(tsParts[0] || "")}<br>${escHtml(tsParts[1] || "")}</div>` : `<div class="gs-v-time">${escHtml(v.sales_text || "带货视频")}</div>`}
                  </div>
                `;
              }).join("") : `<span style="font-size:12px;color:#64748B;">点击右侧「加载带货视频」获取该商品近7~30天关联短视频</span>`}
            </div>
            ${hiddenCount > 0 && !expanded ? `<button type="button" class="gs-more-btn" data-expand-gid="${escHtml(g.group_id)}">更多(${hiddenCount})</button>` : ""}
            ${(!vids.length || (vids.length <= 5 && g.lazy_load_videos)) && g.product_id ? `<button type="button" class="gs-more-btn" data-fetchmore-idx="${gIdx}">${vids.length ? "深挖更多" : "加载带货视频"}</button>` : ""}
          </div>
        </div>
      `;
    }).join("");

    // Bind events inside modal
    chkAll.onchange = () => {
      if (chkAll.checked) {
        for (const k of copyModalState.videoByKey.keys()) copyModalState.selectedKeys.add(k);
      } else {
        copyModalState.selectedKeys.clear();
      }
      renderVideoCopyListBody();
    };
    shadow.getElementById("gsModalClearSel").onclick = () => {
      copyModalState.selectedKeys.clear();
      renderVideoCopyListBody();
    };
    body.querySelectorAll(".gs-grp-chk").forEach((el) => {
      el.onchange = async () => {
        const g = copyModalState.groups[Number(el.dataset.grpIdx)];
        if (!g) return;
        if (el.checked && (!g.videos || !g.videos.length) && g.product_id) {
          el.disabled = true;
          const fetched = await fetchProductVideosSameOrigin(g.product_id, g.product_title);
          el.disabled = false;
          if (fetched.length) {
            g.videos = fetched;
            g.lazy_load_videos = false;
            copyModalState.expandedGroups.add(g.group_id);
            for (const v of fetched) {
              const k = String(v.key || v.aweme_id || v.share_url);
              v.key = k;
              copyModalState.videoByKey.set(k, v);
              copyModalState.selectedKeys.add(k);
            }
          } else {
            el.checked = false;
            showToast("平台接口未返回该商品的关联公开带货视频", true);
          }
          renderVideoCopyListBody();
          return;
        }
        for (const v of (g.videos || [])) {
          if (el.checked) copyModalState.selectedKeys.add(v.key);
          else copyModalState.selectedKeys.delete(v.key);
        }
        renderVideoCopyListBody();
      };
    });
    body.querySelectorAll(".gs-v-item").forEach((el) => {
      el.onclick = async (e) => {
        const playBtn = e.target.closest("[data-preview-vkey]");
        if (playBtn) {
          e.stopPropagation();
          const vObj = copyModalState.videoByKey.get(playBtn.dataset.previewVkey);
          if (vObj) {
            const pr = await sendPluginRpc("preview_single_video", { video: vObj });
            if (!pr || pr.ok === false) {
              const u = vObj.share_url || vObj.video_url;
              if (u) window.open(u, "_blank", "noopener");
            }
          }
          return;
        }
        const k = el.dataset.vkey;
        if (copyModalState.selectedKeys.has(k)) copyModalState.selectedKeys.delete(k);
        else copyModalState.selectedKeys.add(k);
        renderVideoCopyListBody();
      };
    });
    body.querySelectorAll("[data-expand-gid]").forEach((btn) => {
      btn.onclick = () => {
        copyModalState.expandedGroups.add(btn.dataset.expandGid);
        renderVideoCopyListBody();
      };
    });
    body.querySelectorAll("[data-fetchmore-idx]").forEach((btn) => {
      btn.onclick = async () => {
        const idx = Number(btn.dataset.fetchmoreIdx);
        const g = copyModalState.groups[idx];
        if (!g || !g.product_id) return;
        btn.disabled = true;
        btn.textContent = "读取中...";
        const fetched = await fetchProductVideosSameOrigin(g.product_id, g.product_title);
        if (fetched.length) {
          g.videos = fetched;
          g.lazy_load_videos = false;
          copyModalState.expandedGroups.add(g.group_id);
          for (const v of fetched) {
            const k = String(v.key || v.aweme_id || v.share_url);
            v.key = k;
            copyModalState.videoByKey.set(k, v);
          }
          renderVideoCopyListBody();
          showToast(`已加载该商品 ${fetched.length} 条真实带货视频`);
        } else {
          btn.disabled = false;
          btn.textContent = "暂无公开视频";
          showToast("平台接口未返回该商品的关联公开带货视频", true);
        }
      };
    });

    const getPickedList = () => {
      const arr = [];
      for (const k of copyModalState.selectedKeys) {
        const v = copyModalState.videoByKey.get(k);
        if (v) arr.push(v);
      }
      return arr;
    };

    shadow.getElementById("gsActCopyLinks").onclick = async () => {
      const picked = getPickedList();
      if (!picked.length) return showToast("请先勾选至少 1 条视频", true);
      let links = picked.map((v) => v.share_url || v.video_url).filter(Boolean);
      if (links.length < picked.length) {
        showToast("正在解析罗盘加密视频原画直链...");
        const rslv = await sendPluginRpc("resolve_video_refs_live", { videos: picked });
        if (rslv && Array.isArray(rslv.links) && rslv.links.length) {
          links = rslv.links;
        }
      }
      if (!links.length) return showToast("未能解析出可复制的视频链接", true);
      await copyText(links.join("\n"));
      showToast(`已复制 ${links.length} 条视频链接到剪贴板`);
    };

    const runBatchTarget = async (targetAction, label) => {
      const picked = getPickedList();
      if (!picked.length) return showToast("请先勾选至少 1 条视频", true);
      showToast(`正在将所选 ${picked.length} 条视频${label}（保留已有任务，绝不顶掉）...`);
      const res = await sendPluginRpc("batch_selected_videos_action", {
        target: targetAction,
        videos: picked,
      });
      if (res && res.ok !== false) {
        modalWrap.classList.remove("is-open");
        showToast(`已成功将 ${picked.length} 条视频${label}`);
      } else {
        showToast(`操作失败：${(res && res.error) || "请确认主程序已启动"}`, true);
      }
    };

    shadow.getElementById("gsActSendFission").onclick = () => runBatchTarget("fission", "填入一刀不剪队列");
    shadow.getElementById("gsActSendClone").onclick = () => runBatchTarget("clone", "送入 1:1 爆款复刻");
    shadow.getElementById("gsActDownload").onclick = () => runBatchTarget("download", "加入后台无水印原片下载");
  }

  // On-demand single-product video fetch: uses passive cache + backend `bdms.js`-signed MainWorld session (never sends unsigned `IsolatedWorld` fetch!)
  async function fetchProductVideosSameOrigin(productId, productTitle) {
    const pid = String(productId || "").replace(/\D+/g, "");
    if (pid.length < 8) return [];
    try {
      const liveRes = await sendPluginRpc("fetch_product_videos_live", {
        product_id: pid,
        product_title: productTitle || "",
        recent_rank_urls: getRecentRankResourceUrls(),
      });
      if (liveRes && Array.isArray(liveRes.videos) && liveRes.videos.length) {
        return liveRes.videos;
      }
    } catch (_) {}
    if (!isExtensionEnv) return [];
    const host = location.hostname.toLowerCase();
    const out = [];
    try {
      if (host.includes("buyin.jinritemai.com")) {
        const r = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {
          method: "POST",
          credentials: "include",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            data_module: "dynamic",
            biz_id: pid,
            dynamic_params: {
              param_type: 12,
              sale_content_data_params: { content_type: "video", page_no: 1, page_size: 20, days: 30 }
            }
          })
        });
        const j = await r.json();
        const list = (j && j.data && (j.data.video_list || j.data.list || (j.data.sale_content_data && j.data.sale_content_data.list))) || [];
        for (const v of list) {
          const vid = String(v.video_id || v.aweme_id || v.item_id || "");
          if (!vid) continue;
          const tsRaw = v.publish_time || v.create_time || "";
          let pubStr = typeof tsRaw === "string" && tsRaw.includes("-") ? tsRaw.slice(0, 19) : "";
          if (!pubStr && Number(tsRaw) > 1e9) {
            const n = Number(tsRaw);
            const d = new Date(n > 1e12 ? n : n * 1000);
            const pad = (x) => String(x).padStart(2, "0");
            pubStr = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
          }
          out.push({
            key: vid,
            aweme_id: vid,
            share_url: "https://www.douyin.com/video/" + vid,
            cover_url: String(v.cover || v.cover_url || v.video_cover || ""),
            title: String(v.title || v.video_title || productTitle || "百应带货视频"),
            publish_time: pubStr,
            product_id: pid,
            product_title: productTitle || "",
          });
        }
      }
    } catch (_) {}
    return out;
  }

  // ==================== 图 2: Row-Level `[复制链接] [复制 ID] [复制标题]` + `[透视查看]` 30-Day Data Plugin ====================
  let cachedProductIndex = {};

  function injectRowStyleOnce() {
    if (document.getElementById("gs-iso-row-style")) return;
    const st = document.createElement("style");
    st.id = "gs-iso-row-style";
    st.textContent = `
      .gs-row-copy-bar {
        display: inline-flex; align-items: center; gap: 5px; margin-top: 5px; flex-wrap: wrap;
      }
      .gs-mini-copy-btn {
        border: 1px solid #CBD5E1; background: #F8FAFC; color: #475569;
        border-radius: 4px; padding: 1px 7px; font-size: 11.5px; line-height: 18px;
        cursor: pointer; transition: all 0.14s; font-weight: 500;
      }
      .gs-mini-copy-btn:hover { border-color: #3B82F6; color: #1D4ED8; background: #EFF6FF; }
      .gs-insight-trigger-btn {
        display: inline-flex; align-items: center; justify-content: center;
        margin-top: 5px; border: 1px solid #FDA4AF; background: #FFF1F2; color: #E11D48;
        border-radius: 4px; padding: 2px 10px; font-size: 12px; line-height: 20px;
        font-weight: 600; cursor: pointer; transition: all 0.14s;
      }
      .gs-insight-trigger-btn:hover { background: #FFE4E6; border-color: #F43F5E; }
      .gs-decision-card-tr td, .gs-decision-card-wrap {
        background: #FFFFFF !important;
      }
      .gs-decision-card {
        margin: 6px 10px 12px; padding: 14px 18px; background: #FAFCFF;
        border: 1px solid #E2E8F0; border-radius: 10px;
        box-shadow: 0 6px 20px rgba(15, 23, 42, 0.06); color: #0F172A;
        font-size: 12.5px; position: sticky; left: 12px;
        max-width: min(1160px, calc(100vw - 88px));
        box-sizing: border-box; text-align: left; white-space: normal;
      }
      .gs-dc-hd { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
      .gs-dc-title { font-size: 14px; font-weight: 700; color: #0F172A; }
      .gs-dc-src { font-size: 11.5px; color: #94A3B8; margin-top: 3px; }
      .gs-dc-close { border: none; background: transparent; color: #94A3B8; font-size: 18px; cursor: pointer; padding: 0 6px; }
      .gs-dc-close:hover { color: #0F172A; }
      .gs-dc-grid {
        display: grid; grid-template-columns: repeat(4, minmax(160px, 1fr)); gap: 18px;
        padding: 10px 0; border-top: 1px solid #F1F5F9; border-bottom: 1px solid #F1F5F9;
      }
      .gs-dc-col-hd { font-size: 12px; font-weight: 700; color: #64748B; margin-bottom: 7px; }
      .gs-dc-row { display: flex; align-items: baseline; gap: 10px; margin-bottom: 5px; line-height: 1.45; }
      .gs-dc-lbl { color: #94A3B8; width: 44px; flex-shrink: 0; font-size: 12px; }
      .gs-dc-val { color: #0F172A; font-weight: 700; font-variant-numeric: tabular-nums; font-size: 12.5px; }
      .gs-dc-calc-tag {
        display: inline-block; margin-left: 4px; padding: 0 4px; border-radius: 3px;
        background: #EFF6FF; border: 1px solid #BFDBFE; color: #2563EB; font-size: 10.5px; font-weight: 700;
      }
      .gs-dc-ft {
        margin-top: 10px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
      }
      .gs-dc-note { font-size: 11.5px; color: #94A3B8; }
      .gs-dc-pills { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
      .gs-dc-pill {
        display: inline-flex; align-items: center; gap: 5px;
        padding: 2px 9px; border-radius: 5px; font-size: 11.5px; font-weight: 600;
        background: #F8FAFC; border: 1px solid #E2E8F0; color: #475569;
      }
      .gs-dc-pill.is-pink { background: #FFF1F2; border-color: #FECDD3; color: #E11D48; }
      .gs-dc-pill strong { color: #E11D48; font-weight: 800; }
      .gs-dc-vid-btn {
        border: 1px solid #93C5FD; background: #EFF6FF; color: #1D4ED8;
        border-radius: 5px; padding: 2px 10px; font-size: 11.5px; font-weight: 700; cursor: pointer;
      }
      .gs-dc-vid-btn:hover { background: #DBEAFE; }
      .gs-dc-unlock-bar {
        display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
        margin: 0 0 10px; padding: 7px 11px; border-radius: 7px;
        background: #FFFBEB; border: 1px solid #FDE68A; color: #92400E; font-size: 11.5px; line-height: 1.45;
      }
      .gs-dc-unlock-btn {
        border: 1px solid #F59E0B; background: #F59E0B; color: #FFFFFF;
        border-radius: 5px; padding: 3px 11px; font-size: 11.5px; font-weight: 700;
        cursor: pointer; flex-shrink: 0; transition: background 0.14s;
      }
      .gs-dc-unlock-btn:hover { background: #D97706; border-color: #D97706; }
    `;
    (document.head || document.documentElement).appendChild(st);
  }

  function stripPromoTitlePrefix(s) {
    return String(s || "")
      .replace(/^(?:狂欢季|双11|双12|年货节|618|好物节|官方立减|严选|品牌|旗舰|热卖|爆款)\s*/g, "")
      .replace(/\.\.\.$|…$/g, "")
      .trim();
  }

  function findRowCoverSrc(rowEl) {
    const imgs = Array.from(rowEl.querySelectorAll("img"));
    for (const im of imgs) {
      const s = im.currentSrc || im.src || "";
      if (s.startsWith("http://") || s.startsWith("https://")) return s;
    }
    const bgEls = Array.from(rowEl.querySelectorAll("[style*='background-image']"));
    for (const el of bgEls) {
      const bg = (el.style && el.style.backgroundImage) || "";
      const m = bg.match(/url\(["']?(https?:\/\/[^"')]+)["']?\)/i);
      if (m) return m[1];
    }
    return "";
  }

  function extractRowProductInfo(rowEl) {
    let pid = "";
    let url = "";
    let title = "";
    const imgSrc = findRowCoverSrc(rowEl);
    const imgUriMatch = imgSrc.match(/(tos-[a-z0-9-]+\/[A-Za-z0-9_-]{10,}|ecom-shop-material\/[A-Za-z0-9_-]{10,})/);
    const imgUri = imgUriMatch ? imgUriMatch[1] : "";

    // 1. Check anchor hrefs & data attributes (`data-row-key="3858453717552595100_1"` on Compass TOP200!)
    const anchors = Array.from(rowEl.querySelectorAll("a[href]"));
    for (const a of anchors) {
      const h = a.getAttribute("href") || "";
      const m = h.match(/(?:id|product_id|promotion_id|goods_id)=(\d{10,24})/i) || h.match(/\/detail\/(\d{10,24})/);
      if (m) {
        pid = m[1];
        url = h.startsWith("http") ? h : (location.origin + (h.startsWith("/") ? "" : "/") + h);
        break;
      }
    }
    if (!pid) {
      for (const attrName of ["data-row-key", "data-id", "data-product-id", "data-item-key"]) {
        const v = rowEl.getAttribute(attrName) || "";
        const m = v.match(/(\d{10,24})/);
        if (m) {
          pid = m[1];
          break;
        }
      }
    }
    // 2. Match against passively captured API product index by TOS image URI hash OR cleaned title!
    const titleEl = rowEl.querySelector("[class*='name-'], [class*='title-'] [class*='name'], [class*='product-title'], [class*='goods-title']");
    if (titleEl && (titleEl.innerText || "").trim().length >= 4) {
      title = stripPromoTitlePrefix(titleEl.innerText || "");
    } else {
      const textLines = (rowEl.innerText || "")
        .split(/\r?\n/)
        .map((s) => stripPromoTitlePrefix(s))
        .filter((s) => s.length >= 6 && !/^(复制链接|复制\s*ID|复制标题|加选品车|看数据|查看详情|加入追踪|找货源|透视查看|首次上榜|价格带)/.test(s));
      title = textLines[0] || "";
    }

    if (!pid && Object.keys(cachedProductIndex).length) {
      if (imgUri) {
        for (const [candId, rec] of Object.entries(cachedProductIndex)) {
          if (rec && rec.cover_uri && rec.cover_uri === imgUri) {
            pid = rec.product_id || candId;
            url = rec.product_url || url;
            title = rec.title || title;
            break;
          }
        }
      }
      if (!pid && title) {
        const cleanT = stripPromoTitlePrefix(title).slice(0, 12);
        if (cleanT.length >= 4) {
          for (const [candId, rec] of Object.entries(cachedProductIndex)) {
            if (rec && rec.title && stripPromoTitlePrefix(rec.title).includes(cleanT)) {
              pid = rec.product_id || candId;
              url = rec.product_url || url;
              title = rec.title;
              break;
            }
          }
        }
      }
    }
    if (pid && cachedProductIndex[pid]) {
      title = cachedProductIndex[pid].title || title;
      url = cachedProductIndex[pid].product_url || url;
    }
    if (pid && !url) {
      url = `https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=${pid}`;
    }
    return { id: pid, url, title, imgUri, imgSrc };
  }

  async function ensureResolvedRowInfo(rowEl) {
    const info = extractRowProductInfo(rowEl);
    if (info.id) return info;
    if (!info.title && !info.imgUri) return info;
    const r = await sendPluginRpc("resolve_row_product", { title: info.title, cover_uri: info.imgUri });
    if (r && r.product && r.product.product_id) {
      cachedProductIndex[r.product.product_id] = r.product;
      info.id = r.product.product_id;
      info.title = r.product.title || info.title;
      info.url = r.product.product_url || `https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=${info.id}`;
    }
    return info;
  }

  async function requestBuyinPackDetailModules(pid) {
    if (!location.hostname.toLowerCase().includes("buyin.jinritemai.com") || !pid) return [];
    const payloads = [
      { data_module: "base", biz_id: pid },
      { data_module: "sale_data", biz_id: pid, sale_data_params: { days: 30 } },
      { data_module: "crowd_data", biz_id: pid, crowd_data_params: { days: 30 } },
      { data_module: "dynamic", biz_id: pid, dynamic_params: { param_type: 1, days: 30 } },
      { data_module: "dynamic", biz_id: pid, dynamic_params: { param_type: 2, days: 30 } },
    ];
    const results = [];
    let gotCrowd = false;
    for (const bodyObj of payloads) {
      try {
        const r = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {
          method: "POST",
          credentials: "include",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(bodyObj),
        });
        const j = await r.json();
        if (j && j.data && typeof j.data === "object" && Object.keys(j.data).length > 0) {
          results.push(j.data);
          if (bodyObj.data_module === "crowd_data") gotCrowd = true;
        }
      } catch (_) {}
    }
    if (!gotCrowd) {
      try {
        const rAlt = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {
          method: "POST",
          credentials: "include",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ data_module: "crowd_data", biz_id: pid, biz_id_type: 2, product_id: pid, crowd_data_params: { days: 30 } }),
        });
        const jAlt = await rAlt.json();
        if (jAlt && jAlt.data && typeof jAlt.data === "object" && Object.keys(jAlt.data).length > 0) results.push(jAlt.data);
      } catch (_) {}
    }
    return results;
  }

  let lastBuyinCheckTs = 0;

  async function refreshOpenDecisionCards(onlyNeedsBuyin, showSyncedToast) {
    const hosts = Array.from(document.querySelectorAll(".gs-decision-host"));
    let refreshedCount = 0;
    for (const h of hosts) {
      if (typeof h.__gsRefreshCard !== "function") continue;
      if (onlyNeedsBuyin && h.dataset.gsNeedsBuyin !== "1") continue;
      if (h.dataset.gsRefreshing === "1") continue;
      refreshedCount++;
      h.__gsRefreshCard({ autoRefresh: true, showSyncedToast: Boolean(showSyncedToast && refreshedCount === 1) });
    }
    return refreshedCount;
  }

  async function checkBuyinAndRefreshIfNeeded(forceCheck) {
    const waitingHosts = document.querySelectorAll('.gs-decision-host[data-gs-needs-buyin="1"]');
    if (!waitingHosts.length) {
      if (window.__gsBuyinWaitTimer) {
        clearInterval(window.__gsBuyinWaitTimer);
        window.__gsBuyinWaitTimer = null;
      }
      return false;
    }
    const now = Date.now();
    if (!forceCheck && now - lastBuyinCheckTs < 1400) return false;
    lastBuyinCheckTs = now;
    const st = await sendPluginRpc("check_buyin_auth_status", {});
    if (st && st.buyin_authed) {
      if (window.__gsBuyinWaitTimer) {
        clearInterval(window.__gsBuyinWaitTimer);
        window.__gsBuyinWaitTimer = null;
      }
      await refreshOpenDecisionCards(true, true);
      return true;
    }
    return false;
  }

  function startBuyinAuthWatchLoop() {
    if (window.__gsBuyinWaitTimer) clearInterval(window.__gsBuyinWaitTimer);
    let ticks = 0;
    window.__gsBuyinWaitTimer = setInterval(() => {
      ticks++;
      if (ticks > 120 || !document.querySelector('.gs-decision-host[data-gs-needs-buyin="1"]')) {
        clearInterval(window.__gsBuyinWaitTimer);
        window.__gsBuyinWaitTimer = null;
        return;
      }
      checkBuyinAndRefreshIfNeeded(true);
    }, 2200);
  }

  async function renderDecisionHostCard(rowEl, hostEl, cellEl, info, opts) {
    const options = opts || {};
    if (!hostEl.isConnected || hostEl.dataset.gsRefreshing === "1") return;
    hostEl.dataset.gsRefreshing = "1";
    if (options.autoRefresh) {
      const unlockBar = cellEl.querySelector(".gs-dc-unlock-bar");
      if (unlockBar) {
        unlockBar.innerHTML = `<span style="color:#059669;font-weight:700;">检测到巨量百应已登录，正在自动跨端同步受众画像与近 30 天数据...</span>`;
      }
    } else {
      cellEl.innerHTML = `<div class="gs-decision-card"><div style="color:#64748B;">正在读取该商品「商品决策页」近 30 天带货与受众数据...</div></div>`;
    }

    try {
      // In embedded/CDP mode, backend `BrowserWorkspaceHub` performs `bdms.js`-signed MainWorld fetches across Buyin (19225) & Compass (19223) with zero risk control!
      let liveFragments = [];
      if (isExtensionEnv && info.id && location.hostname.toLowerCase().includes("buyin.jinritemai.com")) {
        liveFragments = await requestBuyinPackDetailModules(info.id);
      }

      // Scrape structured `{columnHeader -> cellText}` from `<table>` (`thead th` -> `td`) for genuine zero-fabrication display on Compass & Buyin
      const rowKv = {};
      if (rowEl && rowEl.isConnected && rowEl.tagName === "TR") {
        const tbl = rowEl.closest("table");
        const ths = tbl ? Array.from(tbl.querySelectorAll("thead th")).map((th) => (th.innerText || "").replace(/\s+/g, "").trim()) : [];
        const tds = Array.from(rowEl.children);
        tds.forEach((td, i) => {
          const hk = ths[i] || `col_${i}`;
          const val = (td.innerText || "").replace(/\s*\n\s*-\s*\n\s*/g, "-").replace(/\s+/g, " ").trim();
          if (hk && val) rowKv[hk] = val;
        });
      }
      const rowText = (rowEl && rowEl.innerText) || "";
      const priceMatch = rowText.match(/价格带\s*([¥￥][0-9.,~\-\s¥￥万]+)/);
      if (priceMatch) rowKv["价格带"] = priceMatch[1].replace(/\s+/g, "");

      const res = await sendPluginRpc("build_product_decision_card", {
        product_id: info.id,
        product_title: info.title,
        page_host: location.hostname,
        live_fragments: liveFragments,
        recent_rank_urls: getRecentRankResourceUrls(),
        row_kv: rowKv,
        row_text: rowText.slice(0, 600),
        force_buyin_refresh: Boolean(options.autoRefresh),
      });
      const card = (res && res.card) || (res && res.data) || null;
      if (!card || !Array.isArray(card.columns)) {
        cellEl.innerHTML = `<div class="gs-decision-card"><div style="color:#DC2626;">未能获取到该商品的近 30 天决策数据（请确认当前商品行已加载商品 ID 或点击「看数据」后再试）</div></div>`;
        hostEl.dataset.gsNeedsBuyin = "0";
        return;
      }

      const needsBuyin = Boolean(card.buyin_unlock_tip);
      hostEl.dataset.gsNeedsBuyin = needsBuyin ? "1" : "0";
      hostEl.dataset.gsProductId = String(info.id || "");

      cellEl.innerHTML = `
        <div class="gs-decision-card">
          <div class="gs-dc-hd">
            <div>
              <div class="gs-dc-title">${escHtml(card.title)}</div>
              <div class="gs-dc-src">${escHtml(card.source_note)}</div>
            </div>
            <button type="button" class="gs-dc-close" title="收起">×</button>
          </div>
          ${card.buyin_unlock_tip ? `
            <div class="gs-dc-unlock-bar">
              <span>${escHtml(card.buyin_unlock_tip)}</span>
              <button type="button" class="gs-dc-unlock-btn" data-open-buyin-bridge="1">登录百应同步受众画像</button>
            </div>
          ` : ""}
          <div class="gs-dc-grid">
            ${card.columns.map((col) => `
              <div>
                <div class="gs-dc-col-hd">${escHtml(col.header)}</div>
                ${(col.rows || []).map((r) => `
                  <div class="gs-dc-row">
                    <span class="gs-dc-lbl">${escHtml(r.label)}</span>
                    <span class="gs-dc-val">${escHtml(r.value)}${r.derived ? `<span class="gs-dc-calc-tag">算</span>` : ""}</span>
                  </div>
                `).join("")}
              </div>
            `).join("")}
          </div>
          <div class="gs-dc-ft">
            <div class="gs-dc-note">${escHtml(card.foot_note)}</div>
            <div class="gs-dc-pills">
              <span class="gs-dc-pill is-pink">核心指标</span>
              ${(card.badges || []).map((b) => `<span class="gs-dc-pill">${escHtml(b.prefix)} <strong>${escHtml(b.highlight)}</strong></span>`).join("")}
              ${info.id ? `<button type="button" class="gs-dc-vid-btn" data-open-prod-vids="1">提取该品带货视频</button>` : ""}
            </div>
          </div>
        </div>
      `;
      cellEl.querySelector(".gs-dc-close").onclick = () => hostEl.remove();
      const unlockBtn = cellEl.querySelector("[data-open-buyin-bridge]");
      if (unlockBtn) {
        startBuyinAuthWatchLoop();
        unlockBtn.onclick = async () => {
          unlockBtn.disabled = true;
          unlockBtn.textContent = "正在打开百应罗盘...";
          startBuyinAuthWatchLoop();
          const rOpen = await sendPluginRpc("open_buyin_for_perspective", { product_id: info.id, product_title: card.title });
          unlockBtn.disabled = false;
          unlockBtn.textContent = "登录百应同步受众画像";
          if (rOpen && rOpen.ok !== false) {
            showToast("已切换至「百应罗盘」：扫码登录后本页会自动检测状态并同步受众画像！");
          } else {
            showToast("请点击顶部标签栏「百应罗盘」扫码登录一次达人号即可自动联动透视", true);
          }
        };
      } else if (options.showSyncedToast) {
        showToast("已自动检测到巨量百应登录状态，受众画像数据已同步刷新！");
      }
      const vidBtn = cellEl.querySelector("[data-open-prod-vids]");
      if (vidBtn) {
        vidBtn.onclick = async () => {
          vidBtn.disabled = true;
          vidBtn.textContent = "读取视频中...";
          const vids = await fetchProductVideosSameOrigin(info.id, card.title);
          vidBtn.disabled = false;
          vidBtn.textContent = "提取该品带货视频";
          if (!vids.length) {
            showToast("该商品暂未查询到公开关联带货短视频", true);
            return;
          }
          ensureShadowUi();
          copyModalState.groups = [{
            group_id: info.id,
            rank: 1,
            product_id: info.id,
            product_title: card.title,
            product_cover: vids[0].cover_url || "",
            videos: vids,
          }];
          copyModalState.expandedGroups.clear();
          copyModalState.expandedGroups.add(info.id);
          copyModalState.selectedKeys.clear();
          copyModalState.videoByKey.clear();
          for (const v of vids) {
            copyModalState.videoByKey.set(v.key, v);
            copyModalState.selectedKeys.add(v.key);
          }
          shadow.getElementById("gsModalBoardTag").textContent = "• 单品带货短视频透视 · " + card.title.slice(0, 24);
          shadow.getElementById("gsModalSummaryInfo").textContent = `共提取到 ${vids.length} 条带货视频（已默认全选，可直接填入一刀不剪）`;
          renderVideoCopyListBody();
          modalWrap.classList.add("is-open");
        };
      }
    } finally {
      hostEl.dataset.gsRefreshing = "0";
    }
  }

  async function toggleRowDecisionCard(rowEl, info) {
    const nextEl = rowEl.nextElementSibling;
    if (nextEl && nextEl.classList.contains("gs-decision-host")) {
      nextEl.remove();
      return;
    }

    // Create inline expansion container right below the row (`<tr>` or `<div>`)
    const isTr = rowEl.tagName === "TR";
    const hostEl = document.createElement(isTr ? "tr" : "div");
    hostEl.className = "gs-decision-host" + (isTr ? " gs-decision-card-tr" : " gs-decision-card-wrap");
    let cellEl = hostEl;
    if (isTr) {
      cellEl = document.createElement("td");
      cellEl.colSpan = Math.max(1, rowEl.children.length || 8);
      hostEl.appendChild(cellEl);
    }
    rowEl.insertAdjacentElement("afterend", hostEl);
    hostEl.__gsRefreshCard = (opts) => renderDecisionHostCard(rowEl, hostEl, cellEl, info, opts);
    await renderDecisionHostCard(rowEl, hostEl, cellEl, info, { autoRefresh: false });
  }

  function ensureCompassDefaultVideoSubTab() {
    if (window.__gsCompassVideoTabLockedOnce) return;
    if (!location.hostname.toLowerCase().includes("compass.jinritemai.com")) return;
    if (!location.pathname.includes("/shop/chance/product-rank")) return;
    if (!location.search.includes("rank_type=5")) return;
    const targetTab = document.querySelector('.aurora-tabs-tab[data-node-key="5"]');
    if (!targetTab) return;
    window.__gsCompassVideoTabLockedOnce = true;
    if (!targetTab.classList.contains("aurora-tabs-tab-active")) {
      const clickEl = targetTab.querySelector(".aurora-tabs-tab-btn") || targetTab;
      clickEl.click();
    }
  }

  function decorateProductRows() {
    const host = location.hostname.toLowerCase();
    if (!host.includes("jinritemai.com") && !host.includes("chanmama.com")) return;
    injectRowStyleOnce();
    ensureCompassDefaultVideoSubTab();

    const rows = Array.from(document.querySelectorAll("tbody tr, tr.aurora-table-row, [class*='merch-item'], [class*='table-row'], [class*='product-item']"));
    for (const row of rows) {
      if (row.classList.contains("gs-decision-host")) continue;
      const hasBar = Boolean(row.querySelector(".gs-row-copy-bar"));
      const hasBtn = Boolean(row.querySelector(".gs-insight-trigger-btn"));
      if (hasBar && hasBtn) continue;
      if ((row.innerText || "").trim().length < 15) continue;
      // Must look like a product/ranking row (has HTTP image or CSS background-image + price/metric or action button)
      const hasCover = Boolean(findRowCoverSrc(row));
      if (!hasCover) continue;
      const txt = row.innerText || "";
      if (!/[¥￥%万]|看数据|加选品车|查看详情|找货源|价格带|排名/.test(txt)) continue;

      row.dataset.gsDecorated = "1";

      // 1. Inject `[复制链接] [复制 ID] [复制标题]` right below product title / `价格带` (matching 图1 & 图2)
      const cells = row.tagName === "TR" ? Array.from(row.children) : [];
      const infoHost =
        row.querySelector("[class*='product-info'], [class*='goods-info'], [class*='merch-info'], [class*='info-'], [class*='title-wrap']") ||
        (cells.length >= 2 ? (cells[1].querySelector("[class*='info']") || cells[1].querySelector("div") || cells[1]) : cells[0]);

      if (infoHost && !row.querySelector(".gs-row-copy-bar")) {
        const bar = document.createElement("div");
        bar.className = "gs-row-copy-bar";
        bar.innerHTML = `
          <button type="button" class="gs-mini-copy-btn" data-gs-copy="url">复制链接</button>
          <button type="button" class="gs-mini-copy-btn" data-gs-copy="id">复制 ID</button>
          <button type="button" class="gs-mini-copy-btn" data-gs-copy="title">复制标题</button>
        `;
        bar.onclick = async (e) => {
          const btn = e.target.closest("[data-gs-copy]");
          if (!btn) return;
          e.stopPropagation();
          e.preventDefault();
          const info = await ensureResolvedRowInfo(row);
          const kind = btn.dataset.gsCopy;
          if (kind === "id") {
            if (!info.id) return showToast("当前行暂未解析到商品 ID，请点「补注插件」同步接口缓存", true);
            await copyText(info.id);
            showToast(`已复制商品 ID：${info.id}`);
          } else if (kind === "url") {
            if (!info.url) return showToast("当前行暂未解析到商品链接", true);
            await copyText(info.url);
            showToast("已复制商品链接");
          } else {
            if (!info.title) return showToast("当前行暂未解析到商品标题", true);
            await copyText(info.title);
            showToast(`已复制标题：${info.title.slice(0, 22)}...`);
          }
        };
        infoHost.appendChild(bar);
      }

      // 2. Inject `[透视查看]` in the right-most operation column (especially on Buyin 选品广场 / Compass 商品榜)
      const opCell =
        (cells.length >= 3 ? cells[cells.length - 1] : null) ||
        row.querySelector("[class*='action'], [class*='operate'], [class*='operation']");
      if (opCell && !row.querySelector(".gs-insight-trigger-btn")) {
        const pBtn = document.createElement("button");
        pBtn.type = "button";
        pBtn.className = "gs-insight-trigger-btn";
        pBtn.textContent = "透视查看";
        pBtn.onclick = async (e) => {
          e.stopPropagation();
          e.preventDefault();
          const info = await ensureResolvedRowInfo(row);
          toggleRowDecisionCard(row, info);
        };
        const btnStack = opCell.querySelector("div") || opCell;
        btnStack.appendChild(pBtn);
      }
    }
  }

  function handleHostPushCommand(cmd, payload) {
    if (cmd === "set_embedded_mode") {
      window.__gsEmbeddedMode = Boolean(payload.embedded);
      ensureShadowUi();
      if (pillWrap) {
        pillWrap.classList.toggle("is-embedded-hidden", Boolean(payload.embedded));
      }
    } else if (cmd === "sync_product_index" && payload && typeof payload.products === "object") {
      cachedProductIndex = Object.assign({}, cachedProductIndex, payload.products);
      decorateProductRows();
    } else if (cmd === "open_read_current_page") {
      openVideoCopyListModal(false);
    } else if (cmd === "open_harvest_links") {
      openVideoCopyListModal(true);
    } else if (cmd === "refresh_open_decision_cards") {
      const onlyWaiting = payload && payload.only_needs_buyin !== undefined ? Boolean(payload.only_needs_buyin) : true;
      refreshOpenDecisionCards(onlyWaiting, true);
    } else if (cmd === "reinject_scan") {
      ensureShadowUi();
      decorateProductRows();
      refreshOpenDecisionCards(true, true);
      showToast("插件就绪：行内快捷复制与「透视查看」已挂载");
    }
  }

  window.__gsIsoScanRows = decorateProductRows;
  window.__gsIsoTriggerCommand = handleHostPushCommand;

  // Boot cleanly on idle without monkey-patching anything in MainWorld
  const boot = () => {
    ensureShadowUi();
    decorateProductRows();
    window.addEventListener("focus", () => { checkBuyinAndRefreshIfNeeded(false); });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") checkBuyinAndRefreshIfNeeded(false);
    });
    // Keep embedded browser clicks (`<a target="_blank">`) strictly inside the embedded viewport instead of spawning external tabbed browser windows!
    document.addEventListener(
      "click",
      (ev) => {
        if (!window.__gsEmbeddedMode || ev.defaultPrevented || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
        const a = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
        if (!a || a.hasAttribute("download")) return;
        const tgt = String(a.getAttribute("target") || "").trim().toLowerCase();
        if (tgt !== "_blank" && tgt !== "blank") return;
        const href = String(a.href || a.getAttribute("href") || "").trim();
        if (!href || !/^https?:\/\//i.test(href)) return;
        a.removeAttribute("target");
      },
      true
    );
    // Clean up any expanded `<tr class="gs-decision-host">` inside `<tbody>` BEFORE React reconciles pagination / tabs / filters
    document.addEventListener(
      "mousedown",
      (ev) => {
        const t = ev.target && ev.target.closest
          ? ev.target.closest(".aurora-tabs-tab, .aurora-pagination-item, .aurora-pagination-prev, .aurora-pagination-next, .aurora-select, [class*='pagination'], [role='tab']")
          : null;
        if (t) {
          document.querySelectorAll("tr.gs-decision-host").forEach((el) => el.remove());
        }
      },
      true
    );
    let debounceTimer = null;
    const obs = new MutationObserver(() => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(decorateProductRows, 420);
    });
    if (document.body) {
      obs.observe(document.body, { childList: true, subtree: true });
    }
    // Sync passive product index & live app connection status when running inside external MV3 browser extension
    if (isExtensionEnv) {
      try {
        chrome.runtime.onMessage.addListener((msg, _sender, sendResp) => {
          if (msg && msg.type === "gs_ext_fetch_buyin_pack" && msg.product_id) {
            requestBuyinPackDetailModules(String(msg.product_id))
              .then((frags) => sendResp({ ok: true, fragments: frags || [] }))
              .catch(() => sendResp({ ok: false, fragments: [] }));
            return true;
          }
          if (msg && msg.type === "gs_ext_refresh_cards") {
            refreshOpenDecisionCards(true, true);
            sendResp({ ok: true });
            return false;
          }
          return false;
        });
      } catch (_) {}
      const checkExtConn = () => {
        try {
          chrome.runtime.sendMessage({ type: "gs_ext_ping" }, (res) => {
            ensureShadowUi();
            const dot = shadow && shadow.getElementById("gsConnDot");
            const lbl = shadow && shadow.getElementById("gsConnLabel");
            const ok = Boolean(res && res.ok);
            if (dot) {
              dot.style.background = ok ? "#10B981" : "#F59E0B";
              dot.title = ok ? "已同步连接瓜瓜带货大师桌面端" : "尚未检测到桌面端开启，请先打开瓜瓜带货大师";
            }
            if (lbl) lbl.textContent = ok ? "瓜瓜已连接" : "瓜瓜未连接";
          });
        } catch (_) {}
      };
      setTimeout(checkExtConn, 450);
      setInterval(checkExtConn, 8000);
      setTimeout(async () => {
        const r = await sendPluginRpc("get_cached_products", { page_url: location.href });
        if (r && r.products) {
          cachedProductIndex = Object.assign({}, cachedProductIndex, r.products);
          decorateProductRows();
        }
      }, 1200);
    }
  };

  if (document.readyState === "loading") {
    window.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
  return "iso_plugin_v54_booted";
})();
