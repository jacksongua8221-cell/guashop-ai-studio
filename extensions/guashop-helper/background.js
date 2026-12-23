// GuaShop MV3 Service Worker (Runs in chrome-extension:// origin — zero webpage CSP / PNA risk!)
const CANDIDATE_PORTS = [18790, 18791, 18792, 18793, 18794, 18795, 8766];
let activePort = 18790;

function fetchWithTimeout(url, opts = {}, timeoutMs = 1800) {
  const ctrl = new AbortController();
  const tid = setTimeout(() => ctrl.abort(), timeoutMs);
  return fetch(url, { ...opts, signal: ctrl.signal }).finally(() => clearTimeout(tid));
}

async function discoverOpenPort() {
  try {
    const fast = await fetchWithTimeout(`http://127.0.0.1:${activePort}/api/ext/ping?browser=chromium_mv3`, { method: "GET" }, 650);
    if (fast.ok) {
      const j = await fast.json();
      if (j && j.ok) return { port: activePort, info: j };
    }
  } catch (_) {}
  const others = CANDIDATE_PORTS.filter((p) => p !== activePort);
  if (!others.length) return null;
  try {
    const hit = await Promise.any(
      others.map(async (p) => {
        const r = await fetchWithTimeout(`http://127.0.0.1:${p}/api/ext/ping?browser=chromium_mv3`, { method: "GET" }, 1100);
        if (!r.ok) throw new Error("bad_status");
        const j = await r.json();
        if (!j || !j.ok) throw new Error("not_guashop");
        return { port: p, info: j };
      })
    );
    if (hit && hit.port) {
      activePort = hit.port;
      return hit;
    }
  } catch (_) {}
  return null;
}

async function pingApp() {
  const found = await discoverOpenPort();
  return found ? { ok: true, port: found.port, ...(found.info || {}) } : { ok: false };
}

async function callAppRpc(method, args) {
  try {
    const resp = await fetchWithTimeout(`http://127.0.0.1:${activePort}/api/rpc`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ method, args }),
    }, 8000);
    if (resp.ok) {
      const j = await resp.json();
      return j && j.ok ? (j.result || { ok: true }) : (j || { ok: false });
    }
  } catch (_) {}
  const found = await discoverOpenPort();
  if (found && found.port) {
    try {
      const resp2 = await fetchWithTimeout(`http://127.0.0.1:${found.port}/api/rpc`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ method, args }),
      }, 8000);
      if (resp2.ok) {
        const j2 = await resp2.json();
        return j2 && j2.ok ? (j2.result || { ok: true }) : (j2 || { ok: false });
      }
    } catch (_) {}
  }
  return { ok: false, error: "未连接到瓜瓜带货大师桌面端，请先打开主程序" };
}

async function findLoggedInBuyinTabs() {
  try {
    const tabs = await chrome.tabs.query({ url: "*://buyin.jinritemai.com/*" });
    return (tabs || []).filter((t) => {
      const u = String((t && t.url) || "").toLowerCase();
      return t && t.id && u.includes("buyin.jinritemai.com") && !u.includes("/login") && !u.includes("/passport") && !u.includes("verifycenter");
    });
  } catch (_) {
    return [];
  }
}

try {
  chrome.tabs.onUpdated.addListener((_tabId, changeInfo, tab) => {
    const u = String((changeInfo && changeInfo.url) || (tab && tab.url) || "").toLowerCase();
    if (changeInfo.status === "complete" && u.includes("buyin.jinritemai.com") && !u.includes("/login") && !u.includes("/passport")) {
      chrome.tabs.query({ url: ["*://compass.jinritemai.com/*", "*://*.chanmama.com/*"] }, (otherTabs) => {
        for (const ot of otherTabs || []) {
          if (ot && ot.id) {
            try { chrome.tabs.sendMessage(ot.id, { type: "gs_ext_refresh_cards" }, () => void chrome.runtime.lastError); } catch (_) {}
          }
        }
      });
    }
  });
} catch (_) {}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg) return false;
  if (msg.type === "gs_ext_ping") {
    pingApp().then((res) => sendResponse(res)).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type !== "gs_ext_rpc") return false;
  (async () => {
    const action = String(msg.action || "");
    const payload = Object.assign({}, msg.payload || {});
    if (action === "open_buyin_for_perspective") {
      const existing = await chrome.tabs.query({ url: "*://buyin.jinritemai.com/*" }).catch(() => []);
      if (existing && existing.length && existing[0].id) {
        await chrome.tabs.update(existing[0].id, { active: true }).catch(() => {});
      } else {
        await chrome.tabs.create({ url: "https://buyin.jinritemai.com/mpa/account/login?type=24", active: true }).catch(() => {});
      }
      sendResponse({ ok: true });
      return;
    }
    if (action === "check_buyin_auth_status") {
      const bTabs = await findLoggedInBuyinTabs();
      if (bTabs.length > 0) {
        sendResponse({ ok: true, buyin_authed: true });
        return;
      }
    }
    if (action === "build_product_decision_card" && payload.product_id && (!Array.isArray(payload.live_fragments) || !payload.live_fragments.length)) {
      const bTabs = await findLoggedInBuyinTabs();
      if (bTabs.length > 0) {
        payload.ext_buyin_authed = true;
        const frags = await new Promise((resolve) => {
          try {
            chrome.tabs.sendMessage(bTabs[0].id, { type: "gs_ext_fetch_buyin_pack", product_id: payload.product_id }, (r) => {
              void chrome.runtime.lastError;
              resolve((r && Array.isArray(r.fragments)) ? r.fragments : []);
            });
          } catch (_) {
            resolve([]);
          }
        });
        if (frags.length) payload.live_fragments = frags;
      }
    }
    const res = await callAppRpc("radar_plugin_action", {
      plugin_action: action,
      payload,
      source: "mv3_extension",
    });
    sendResponse(res);
  })().catch((err) => sendResponse({ ok: false, error: String(err) }));
  return true;
});
