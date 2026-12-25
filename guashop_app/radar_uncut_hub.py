"""Viral E-Commerce Video Radar Sniffer, Table/Link Importer, Watermark-Free Downloader & Uncut ("一刀不剪") Engine."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import csv
from datetime import datetime, timezone
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile

import requests

from .config import DATA, OUTPUTS, VIDEO_EXTS, Store, now_iso
from .media_engine import (
    CREATE_NO_WINDOW,
    SAFE_HDR_TONEMAP_PREFIX,
    SDR_COLOR_TAGS,
    extract_thumbnail,
    find_ffmpeg,
    probe_media,
    run_ffmpeg,
    video_encode_args,
)

DEFAULT_DEDICATED_CDP_PORT = 19222
DEFAULT_DEDICATED_CDP_URL = f"http://127.0.0.1:{DEFAULT_DEDICATED_CDP_PORT}"
BROWSER_CDP_PORTS: dict[str, int] = {
    "chrome": 19222,
    "edge": 19223,
    "custom": 19224,
    "buyin_edge": 19225,
    "buyin_chrome": 19226,
}
BROWSER_PROFILE_DIRS: dict[str, str] = {
    "chrome": "chrome_radar_profile",
    "edge": "edge_radar_profile",
    "custom": "custom_radar_profile",
    "buyin_edge": "edge_buyin_profile",
    "buyin_chrome": "chrome_buyin_profile",
}

RADAR_CATEGORIES: list[str] = [
    "全部",
    "服饰内衣",
    "家居日用",
    "食品饮料",
    "美妆",
    "个护家清",
    "3C数码家电",
    "母婴宠物",
    "鞋靴箱包",
    "运动户外",
    "生鲜",
    "滋补保健",
    "珠宝文玩",
    "图书教育",
    "玩具乐器",
    "鲜花园艺",
    "钟表饰品",
    "汽车用品",
]

RADAR_PLATFORMS: list[dict[str, Any]] = [
    {
        "id": "qianchuan",
        "name": "巨量千川 · 素材数据与视频库",
        "short": "巨量千川",
        "url": "https://qianchuan.jinritemai.com/",
        "rank_url": "https://qianchuan.jinritemai.com/",
        "sub_boards": [
            {"id": "material_data", "label": "千川后台 · 视频素材跑量数据", "url": "https://qianchuan.jinritemai.com/"},
            {"id": "material_lib", "label": "千川后台 · 视频库/素材管理(含5项查重标)", "url": "https://qianchuan.jinritemai.com/"},
            {"id": "ad_chanmama", "label": "千川外部投流素材榜 (蝉妈妈创意)", "url": "https://ad.chanmama.com/"},
        ],
    },
    {
        "id": "compass",
        "name": "抖店罗盘 · 商品榜单 TOP200 与短视频榜",
        "short": "电商罗盘",
        "url": "https://compass.jinritemai.com/shop/chance/product-rank?rank_type=5",
        "rank_url": "https://compass.jinritemai.com/shop/chance/product-rank?rank_type=5",
        "sub_boards": [
            {"id": "product_video_top200", "label": "商品榜单 · 抖音商品 TOP200 短视频榜 (默认锁定)", "url": "https://compass.jinritemai.com/shop/chance/product-rank?rank_type=5"},
            {"id": "fxg_short_video", "label": "抖店后台 · 短视频运营 (爆款灵感/同行热卖/商品视频)", "url": "https://fxg.jinritemai.com/ffa/content-tool/short-video"},
            {"id": "content_video", "label": "市场 · 内容榜单 TOP200（视频销量榜）", "url": "https://compass.jinritemai.com/shop/chance/rank-video?rank_type=1"},
            {"id": "merch_video", "label": "商品卡 · 短视频带货榜", "url": "https://compass.jinritemai.com/shop/chance/merchandise-product-rank?rank_type=5"},
            {"id": "hot_content", "label": "市场 · 内容榜单（热门/看后搜视频榜）", "url": "https://compass.jinritemai.com/shop/chance/rank-video?rank_type=4"},
            {"id": "talent_rank", "label": "市场 · 达人榜单（含TOP20短视频）", "url": "https://compass.jinritemai.com/shop/chance/talent-rank"},
            {"id": "video_talent", "label": "行业同行 · 视频达人榜", "url": "https://compass.jinritemai.com/shop/chance/video-talent-rank?rank_type=2"},
        ],
    },
    {
        "id": "buyin",
        "name": "巨量百应 · 选品广场与达人爆款榜",
        "short": "巨量百应",
        "url": "https://buyin.jinritemai.com/mpa/account/login?log_out=1&type=24",
        "rank_url": "https://buyin.jinritemai.com/dashboard/merch-picking-library",
        "sub_boards": [
            {"id": "peer_pick", "label": "选品广场 · 同行跟选榜 (带30天决策透视)", "url": "https://buyin.jinritemai.com/dashboard/merch-picking-library"},
            {"id": "hot_video", "label": "创作 · 创意获取 · 爆款视频榜", "url": "https://buyin.jinritemai.com/dashboard/inspiration-center/hot-video"},
            {"id": "buyin_login", "label": "百应达人登录页 (切换/重登 type=24)", "url": "https://buyin.jinritemai.com/mpa/account/login?log_out=1&type=24"},
        ],
    },
    {
        "id": "kuaishou_jinniu",
        "name": "快手磁力金牛 · 优秀素材与罗盘",
        "short": "快手磁力金牛",
        "url": "https://niu.e.kuaishou.com/",
        "rank_url": "https://niu.e.kuaishou.com/",
        "sub_boards": [
            {"id": "jinniu_creative", "label": "磁力金牛 · 优秀跑量素材", "url": "https://niu.e.kuaishou.com/"},
            {"id": "ks_compass", "label": "快手电商罗盘 · 视频榜", "url": "https://s.kwaixiaodian.com/"},
            {"id": "ks_wanxiang", "label": "磁力万象 · 创意热榜", "url": "https://kc.kuaishou.com/"},
        ],
    },
    {
        "id": "wechat_channels",
        "name": "微信视频号 · 腾讯Creative+创意榜",
        "short": "微信视频号",
        "url": "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION",
        "rank_url": "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION",
        "sub_boards": [
            {"id": "tx_ad_creative", "label": "腾讯广告 · Creative+ 创意榜单 (视频号)", "url": "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION"},
            {"id": "tx_ad_wxinsight", "label": "腾讯广告 · 视频号洞察榜", "url": "https://ad.qq.com/cm/creative-assets?page=CREATIVE_WXINSIGHT"},
            {"id": "tx_ad_product", "label": "腾讯广告 · 机会热推商品榜", "url": "https://ad.qq.com/cm/optimization/recommend"},
            {"id": "wx_finder", "label": "视频号助手 · 带货选品中心", "url": "https://channels.weixin.qq.com/"},
            {"id": "wx_shop", "label": "微信小店 · 带货数据罗盘", "url": "https://store.weixin.qq.com/"},
            {"id": "newrank_xs", "label": "新视 · 视频号带货热榜", "url": "https://xs.newrank.cn/"},
        ],
    },
    {
        "id": "chanmama",
        "name": "蝉妈妈 · 带货视频与千川创意榜",
        "short": "蝉妈妈榜",
        "url": "https://www.chanmama.com/awemeRank",
        "rank_url": "https://www.chanmama.com/awemeRank",
        "sub_boards": [
            {"id": "aweme_rank", "label": "蝉妈妈 · 带货视频榜", "url": "https://www.chanmama.com/awemeRank"},
            {"id": "ad_creative", "label": "蝉妈妈创意 · 千川投流榜", "url": "https://ad.chanmama.com/"},
            {"id": "product_rank", "label": "潜力爆品与同款SPU榜", "url": "https://www.chanmama.com/productRank"},
        ],
    },
    {
        "id": "douyin",
        "name": "抖音网页版 · 搜索与同行主页",
        "short": "抖音同行",
        "url": "https://www.douyin.com/",
        "rank_url": "https://www.douyin.com/",
        "sub_boards": [
            {"id": "peer_home", "label": "同行账号主页与爆款搜索", "url": "https://www.douyin.com/"},
        ],
    },
]

_PLATFORM_DOMAINS: dict[str, tuple[str, ...]] = {
    "qianchuan": ("qianchuan.jinritemai.com", "business.oceanengine.com"),
    "compass": ("compass.jinritemai.com", "fxg.jinritemai.com"),
    "buyin": ("buyin.jinritemai.com", "haohuo.jinritemai.com", "douyinec.com"),
    "kuaishou_jinniu": ("niu.e.kuaishou.com", "kwaixiaodian.com", "e.kuaishou.com", "kuaishou.com"),
    "wechat_channels": ("channels.weixin.qq.com", "store.weixin.qq.com", "ad.qq.com", "admuse.qq.com", "e.qq.com", "xs.newrank.cn", "finder.video.qq.com"),
    "chanmama": ("chanmama.com", "chandashi.com"),
    "douyin": ("douyin.com", "iesdouyin.com", "haohuo.jinritemai.com"),
    "ali_1688": ("1688.com", "taobao.com", "tmall.com", "alibaba.com", "alicdn.com"),
}

_OVERLAY_TARGET_DOMAINS: tuple[str, ...] = (
    "jinritemai.com",
    "douyinec.com",
    "oceanengine.com",
    "chanmama.com",
    "chandashi.com",
    "douyin.com",
    "iesdouyin.com",
    "kuaishou.com",
    "kwaixiaodian.com",
    "weixin.qq.com",
    "ad.qq.com",
    "admuse.qq.com",
    "e.qq.com",
    "newrank.cn",
    "1688.com",
)

_PLATFORM_MAP: dict[str, dict[str, Any]] = {p["id"]: p for p in RADAR_PLATFORMS}

_DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
)

_AWEME_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"douyin\.com/(?:video|note)/(\d{15,22})", re.IGNORECASE),
    re.compile(r"iesdouyin\.com/share/(?:video|slides)/(\d{15,22})", re.IGNORECASE),
    re.compile(r"[?&](?:modal_id|item_ids|aweme_id|vid)=(\d{15,22})", re.IGNORECASE),
)
_URL_RE = re.compile(r"https?://[^\s\"'<>`|]+", re.IGNORECASE)
_CDN_STREAM_HINTS: tuple[str, ...] = (
    "douyinvod.com",
    "bytevcloudcdn.com",
    "zjcdn.com",
    "ecombdvideo",
    "v26-web",
    "v3-web",
    "v9-web",
    "v6-web",
    "v11-web",
    "bdxiguaimg.com",
    "/aweme/v1/play",
    "mime_type=video_mp4",
    "tos-cn-v-",
    "kwimgs.com",
    "kwaicdn.com",
    "finder.video.qq.com",
    "wxsnsdy.tc.qq.com",
    "adsmind.gdtimg.com",
    "svp.tencent-cloud.com",
    "ads_svp_video",
    "xhscdn.com",
)
_SHARE_PAGE_HINTS: tuple[str, ...] = (
    "v.douyin.com/",
    "www.douyin.com/video/",
    "www.douyin.com/note/",
    "www.douyin.com/user/",
    "www.douyin.com/search/",
    "iesdouyin.com/share/video/",
    "v.kuaishou.com/",
    "www.kuaishou.com/short-video/",
    "xhslink.com/",
    "www.xiaohongshu.com/explore/",
)

_API_INTERCEPTOR_HOOK_JS = r"""(() => {
  try {
    window.__GUASHOP_API_BUCKETS__ = window.__GUASHOP_API_BUCKETS__ || [];
    window.__GUASHOP_RANK_BUCKETS__ = window.__GUASHOP_RANK_BUCKETS__ || [];
    if (window.__GUASHOP_API_HOOK_VER__ === "20261215_v7") return "already_hooked";
    const alreadyPatched = Boolean(window.__GUASHOP_API_HOOKED__);
    window.__GUASHOP_API_HOOKED__ = true;
    window.__GUASHOP_API_HOOK_VER__ = "20261215_v7";
    const RANK_URL_RX = /(compass_api|content[-_]?tool|short[-_]?video|follow[-_]?shoot|highlight|byteshop|ffa\/|rank|video|content|competitor|chance|creative|material|inspiration|excellent|case|script|merch|product|talent|daren|aweme|finder|jinniu|newrank|selection|pack_detail|bring_good|alliance|common_rank|after_watch|top_videos|hot_list|recommend|opportunity|feed|square)/i;
    const SEC_OR_NOISE_URL_RX = /(127\.0\.0\.1|localhost|secsdk|mssdk|webmssdk|verifycenter|captcha|rmc\.|frontier|slardar|mcs\.zijieapi|rumt-zh\.com|monitor|log-sdk|collect|heartbeat|event_tracking|data-report|abtest|unread|csrf|btm_config|feature_toggle|permission\/check|passport|sso\.|\/im_api|\/web\/im)/i;
    window.__GUASHOP_PUSH_API_PAYLOAD__ = (url, data) => {
      if (!data || typeof data !== "object") return;
      const u = String(url || "");
      if (SEC_OR_NOISE_URL_RX.test(u)) return;
      const entry = { url: u.slice(0, 320), ts: Date.now(), data };
      if (RANK_URL_RX.test(u)) {
        window.__GUASHOP_RANK_BUCKETS__.push(entry);
        if (window.__GUASHOP_RANK_BUCKETS__.length > 45) {
          window.__GUASHOP_RANK_BUCKETS__.splice(0, window.__GUASHOP_RANK_BUCKETS__.length - 45);
        }
      }
      window.__GUASHOP_API_BUCKETS__.push(entry);
      if (window.__GUASHOP_API_BUCKETS__.length > 75) {
        window.__GUASHOP_API_BUCKETS__.splice(0, window.__GUASHOP_API_BUCKETS__.length - 75);
      }
      try {
        window.dispatchEvent(new CustomEvent("guashop:api-bucket-pushed", { detail: { url: u } }));
      } catch (_) {}
    };
    if (alreadyPatched) return "upgraded_hook_fn";
    const pushPayload = (url, data) => window.__GUASHOP_PUSH_API_PAYLOAD__(url, data);
    const keepNativeToString = (wrapped, orig) => {
      try {
        const nativeStr = Function.prototype.toString.call(orig);
        Object.defineProperty(wrapped, "toString", {
          value: function toString() { return nativeStr; },
          configurable: true,
          writable: true,
        });
      } catch (_) {}
      return wrapped;
    };
    const origFetch = window.fetch;
    if (typeof origFetch === "function") {
      const stealthFetch = function fetch(...args) {
        const p = origFetch.apply(this, args);
        try {
          const reqUrl = typeof args[0] === "string" ? args[0] : (args[0] && args[0].url) || "";
          if (reqUrl && !SEC_OR_NOISE_URL_RX.test(reqUrl) && RANK_URL_RX.test(reqUrl) && p && typeof p.then === "function") {
            p.then((resp) => {
              try {
                if (resp && typeof resp.clone === "function") {
                  resp.clone().json().then((j) => pushPayload(reqUrl, j)).catch(() => {});
                }
              } catch (_) {}
            }, () => {});
          }
        } catch (_) {}
        return p;
      };
      window.fetch = keepNativeToString(stealthFetch, origFetch);
    }
    const XHR = window.XMLHttpRequest;
    if (XHR && XHR.prototype) {
      const origOpen = XHR.prototype.open;
      const origSend = XHR.prototype.send;
      XHR.prototype.open = keepNativeToString(function open(method, url, ...rest) {
        try { this.__gsUrl = String(url || ""); } catch (_) {}
        return origOpen.call(this, method, url, ...rest);
      }, origOpen);
      XHR.prototype.send = keepNativeToString(function send(...args) {
        const reqU = String(this.__gsUrl || "");
        if (!SEC_OR_NOISE_URL_RX.test(reqU) && (!reqU || RANK_URL_RX.test(reqU))) {
          this.addEventListener("load", function() {
            try {
              const u = this.__gsUrl || this.responseURL || "";
              if (!u || SEC_OR_NOISE_URL_RX.test(u) || !RANK_URL_RX.test(u)) return;
              const rType = this.responseType;
              if (rType === "json" && this.response) {
                const jObj = this.response;
                setTimeout(() => pushPayload(u, jObj), 0);
              } else if (rType === "arraybuffer" && this.response && this.response.byteLength > 2 && this.response.byteLength < 6291456) {
                const ct = String((this.getResponseHeader && this.getResponseHeader("content-type")) || "").toLowerCase();
                if (ct.includes("json") || RANK_URL_RX.test(u)) {
                  const ab = this.response;
                  setTimeout(() => {
                    try {
                      const txtAb = new TextDecoder("utf-8").decode(ab).trim();
                      if (txtAb.startsWith("{") || txtAb.startsWith("[")) pushPayload(u, JSON.parse(txtAb));
                    } catch (_) {}
                  }, 0);
                }
              } else if (!rType || rType === "text") {
                const txt = String(this.responseText || "").trim();
                if ((txt.startsWith("{") || txt.startsWith("[")) && txt.length < 6291456) {
                  setTimeout(() => {
                    try { pushPayload(u, JSON.parse(txt)); } catch (_) {}
                  }, 0);
                }
              }
            } catch (_) {}
          });
        }
        return origSend.apply(this, args);
      }, origSend);
    }
    return "hooked";
  } catch (e) {
    return "err:" + String(e);
  }
})()"""

_BROWSER_SNIFFER_JS = r"""(() => {
  try {
    const pageUrl = String(location.href || "");
    const pageTitle = String(document.title || "").trim();
    let host = String(location.hostname || "").toLowerCase();
    if (!host && pageUrl) {
      try { host = new URL(pageUrl).hostname.toLowerCase(); } catch (_) {}
    }
    if (host.includes("aic.oceanengine.com")) {
      return JSON.stringify({ page_url: pageUrl, page_title: pageTitle, platform_guess: "jichuang_blocked", items: [] });
    }
    let platformGuess = "douyin";
    if (host.includes("oceanengine.com") || host.includes("qianchuan.jinritemai.com")) platformGuess = "qianchuan";
    else if (host.includes("buyin.jinritemai.com")) platformGuess = "buyin";
    else if (host.includes("compass.jinritemai.com") || host.includes("jinritemai.com")) platformGuess = "compass";
    else if (host.includes("kuaishou.com") || host.includes("kwaixiaodian.com")) platformGuess = "kuaishou_jinniu";
    else if (host.includes("weixin.qq.com") || host.includes("ad.qq.com") || host.includes("admuse.qq.com") || host.includes("e.qq.com") || host.includes("newrank.cn")) platformGuess = "wechat_channels";
    else if (host.includes("chanmama.com") || host.includes("chandashi.com")) platformGuess = "chanmama";
    else if (host.includes("douyin.com") || host.includes("iesdouyin.com")) platformGuess = "douyin";

    const toAbs = (raw) => {
      const s = String(raw || "").trim();
      if (!s || s.startsWith("data:") || s.startsWith("javascript:") || s.startsWith("about:")) return "";
      if (s.startsWith("blob:")) return "";
      try { return new URL(s, pageUrl).href; } catch (_) { return ""; }
    };

    const cleanText = (s, maxLen = 220) =>
      String(s || "").replace(/\s+/g, " ").trim().slice(0, maxLen);

    const isGarbageTitle = (raw) => {
      const t = cleanText(raw, 140);
      if (!t || t.length < 2) return true;
      if (/^\+\s*\d+\s*$/.test(t)) return true;
      if (/^(TOP\s*\d+|NO\.?\s*\d+|\d+|[+-]?\s*(?:新上榜|持平|上升|下降|\d+(?:\.\d+)?%?)|播放|查看详情|看详情|拍同款|去看看|去跟拍|立即跟拍|一键跟拍|查看脚本|脚本拆解|亮点解析|去发品|发AI视频|发图文|无货源铺货|视频发布|返回首页|收起导航|展开导航|AI助手|AI智能成片|图文运营|推荐卡运营|豆包运营|搜索运营|直播管理|商城运营|优价推手|国家补贴|千川推广|联盟推广|商品创建|商品管理|订单管理|售后工作台|商品诊断|评价管理|库存管理|发视频|发布短视频|发布视频|数据诊断|优化建议|更多|展开|收起|暂无数据|查看商品|(?:[^\w\s]{1,2}\s*)?1688图搜|图搜中\.{0,3}|复制链接|(?:[^\w\s]{1,2}\s*)?加入选品|已复制|已入选品|--|-)$/i.test(t)) return true;
      if (/^(?:查看商品|(?:[^\w\s]{1,2}\s*)?1688图搜|复制链接|(?:[^\w\s]{1,2}\s*)?加入选品)(?:\s+(?:查看商品|(?:[^\w\s]{1,2}\s*)?1688图搜|复制链接|(?:[^\w\s]{1,2}\s*)?加入选品))+$/i.test(t)) return true;
      if (/^[¥￥]?\s*[\d,.]+\s*[万亿wWkK元件单%+]*(\s*[-~～]\s*[¥￥]?\s*[\d,.]+\s*[万亿wWkK元件单%+]*)*$/i.test(t)) return true;
      if (/^(?:\d{4}[\/.-])?\d{1,2}[\/.-]\d{1,2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$/.test(t)) return true;
      if (/^\d{1,2}:\d{2}(?::\d{2})?(?:\s*\/\s*\d{1,2}:\d{2}(?::\d{2})?)?$/.test(t)) return true;
      if (/^(排名|短视频|短视频运营|视频信息|观看次数|用户支付金额|点赞数|评论数|转发数|新增播放量|已选类目结算金额|总播放量|成交金额|播放量|完播率|互动率|操作|趋势|指标)$/i.test(t)) return true;
      if (/^(?:电商罗盘|巨量千川|巨量百应|快手磁力金牛|微信视频号|蝉妈妈|抖音同行)爆款(?:素材)?_[0-9a-f]{4,10}$/i.test(t)) return true;
      if (/(抖音电商官网|抖音小店入驻|兴趣电商直播带货平台|巨量百应官网|巨量千川官网|磁力金牛官网|快手商业化|腾讯广告官网|腾讯妙思灵感|营销创意洞察|妙思\s*Creative\+|客户工作台|商家入驻|立即入驻)/i.test(t)) return true;
      if (/(核心数据|视频概览|达人榜单|视频达人榜|短视频榜单|内容榜单|商品榜单|店铺榜单|搜索榜单|电商罗盘|抖店罗盘)[-_—·|\s]*(抖音电商罗盘|抖店|电商罗盘)?$/i.test(t)) return true;
      if (/^(抖音电商罗盘|抖音电商·百应|巨量百应|巨量千川|磁力金牛|蝉妈妈|微信视频号|嗅探爆款视频|页面媒体流视频|页面捕获带货视频|花费增幅|花费指数)$/i.test(t)) return true;
      return false;
    };

    const isNonVideoActivityLink = (u) => {
      const low = String(u || "");
      return /(?:fxg\.jinritemai\.com\/market\/tyr\/activity-detail|\/(?:activity-detail|notice|announcement|message[-_]?center|help[-_]?center|rule[-_]?center|school|academy|protocol|agreement)(?:\/|\?|$)|[?&](?:mainId|activity_id|notice_id|article_id|doc_id)=)/i.test(low);
    };

    const isUiGuideStream = (u) => {
      const low = String(u || "").toLowerCase();
      return /(fxg\.jinritemai\.com\/ffa\/mshop\/homepage|\/ffa\/official|obj\/eden|ies-fe|ecom-fe|lottie|guide[-_]?video|intro[-_]?video|login[-_]?bg|banner[-_]?bg|static\/media|official[-_]?promo|gdt_ui_proj\/imghub\/dist\/item-top-)/i.test(low);
    };

    const isUiStaticImage = (u) => {
      const low = String(u || "").toLowerCase();
      if (!low) return true;
      return /(lf\d+-fe\.ecombdstatic\.com|ecom-cdn-default|tos-cn-i-8jisjyls3a|tos-cn-i-5bio2hw93e|ecom-qualification|\/static\/image|\/static\/img|gdt_ui_proj\/imghub\/dist\/item-top-|\/play\.png|play[-_]icon|icon[-_]play|video[-_]icon|avatar|icon|logo|placeholder|empty)/i.test(low) || low.endsWith(".svg");
    };

    const isOfficialPromoPage =
      /fxg\.jinritemai\.com\/ffa\/mshop\/homepage|\/ffa\/official|\/(login|passport|sso)(\/|\?|$)/i.test(pageUrl) ||
      /(抖音电商官网|抖音小店入驻|兴趣电商直播带货平台)/i.test(pageTitle);

    let compassHasLiveVideoTable = false;
    if (host.includes("compass.jinritemai.com") && typeof document !== "undefined" && document.body) {
      const bodySample = String(document.body.innerText || "").slice(0, 3200);
      if (/(视频榜单|视频销量榜|引流直播榜|热门视频榜|看后搜视频榜|商品短视频榜|视频达人榜|商品榜单|店铺榜单|行业竞对|自营视频|合作视频|图文直接成交榜|TOP\s*200|TOP\s*20)/i.test(bodySample)) {
        compassHasLiveVideoTable = true;
      } else if (document.querySelector('[class*="auxo-table"] tbody tr, [class*="arco-table"] tbody tr, table tbody tr')) {
        compassHasLiveVideoTable = true;
      }
    }

    const isOwnShopOverviewPage =
      isOfficialPromoPage ||
      (host.includes("compass.jinritemai.com") &&
        !compassHasLiveVideoTable &&
        !/(?:\/chance\/|rank|talent|product|competitor|video[-_]?list|short[-_]?video)/i.test(pageUrl) &&
        /\/shop\/?($|\?)/i.test(pageUrl));

    if (isOfficialPromoPage) {
      return JSON.stringify({
        page_url: pageUrl,
        page_title: pageTitle,
        platform_guess: platformGuess,
        items: [],
      });
    }

    const extractAwemeId = (txt) => {
      const s = String(txt || "");
      if (!s || isNonVideoActivityLink(s)) return "";
      let m = s.match(/douyin\.com\/(?:video|note)\/(\d{15,22})/i)
        || s.match(/iesdouyin\.com\/share\/video\/(\d{15,22})/i)
        || s.match(/[?&](?:modal_id|aweme_id|item_id|video_id)=([0-9]{15,22})/i)
        || s.match(/\b(7\d{18})\b/);
      return m ? m[1] : "";
    };

    const isByteDancePlat = ["douyin", "buyin", "compass", "qianchuan", "chanmama"].includes(platformGuess);

    const decodeTencentSvpUrl = (rawU) => {
      const s = String(rawU || "").trim();
      if (!s) return "";
      if (/svp\.tencent-cloud\.com\/encfile/i.test(s) && s.includes("encurl=")) {
        try {
          const uo = new URL(s, pageUrl);
          const enc = uo.searchParams.get("encurl") || "";
          if (enc) {
            let dec = atob(enc.replace(/-/g, "+").replace(/_/g, "/"));
            dec = dec.replace(/^http:\/\//i, "https://")
              .replace(/([?&])x-object-process=hls\/m3u8(&|$)/i, (_, p1, p2) => (p2 === "&" ? p1 : ""))
              .replace(/[?&]$/, "");
            if (dec.startsWith("http")) return dec;
          }
        } catch (_) {}
      }
      return s;
    };

    const parseDurationSec = (val, isMsField = false) => {
      if (val === null || val === undefined || val === "") return 0;
      if (typeof val === "number") {
        if (!Number.isFinite(val) || val <= 0) return 0;
        if (isMsField) return Math.round((val / 1000) * 10) / 10;
        if (val > 1800 && val < 3600000) return Math.round((val / 1000) * 10) / 10;
        return Math.round(val * 10) / 10;
      }
      const s = String(val).trim();
      if (!s) return 0;
      if (/^\d+(\.\d+)?$/.test(s)) {
        return parseDurationSec(Number(s), isMsField);
      }
      const mColon = s.match(/(?:^|\s)(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\s|$)/);
      if (mColon) {
        if (mColon[3] !== undefined) {
          return Number(mColon[1]) * 3600 + Number(mColon[2]) * 60 + Number(mColon[3]);
        }
        return Number(mColon[1]) * 60 + Number(mColon[2]);
      }
      const mCn = s.match(/(?:(\d+)\s*分(?:钟)?)?\s*(\d+(?:\.\d+)?)\s*秒/);
      if (mCn) {
        const mins = mCn[1] ? Number(mCn[1]) : 0;
        const secs = Number(mCn[2] || 0);
        return Math.round((mins * 60 + secs) * 10) / 10;
      }
      return 0;
    };

    const isMediaStream = (u) => {
      if (!u) return false;
      const low = String(u).toLowerCase();
      const pathOnly = low.split("?")[0];
      if (/\.(?:jpg|jpeg|png|webp|gif|svg|image|bmp|ico)$/i.test(pathOnly)) return false;
      if (low.includes("byteimg.com") || low.includes("~tplv-")) return false;
      if (pathOnly.endsWith(".mp4") || pathOnly.endsWith(".m4v") || pathOnly.endsWith(".mov") || pathOnly.endsWith(".webm")) return true;
      return (
        low.includes("douyinvod") ||
        low.includes("bytevcloudcdn") ||
        low.includes("zjcdn.com/video") ||
        low.includes("tos-cn-v-") ||
        low.includes("ecombdvideo") ||
        low.includes("v26-web") ||
        low.includes("v3-web") ||
        low.includes("v9-web") ||
        low.includes("v6-web") ||
        low.includes("/aweme/v1/play") ||
        low.includes("mime_type=video_mp4") ||
        low.includes("kwimgs.com") ||
        low.includes("kwaicdn.com") ||
        low.includes("finder.video.qq.com") ||
        low.includes("wxsnsdy.tc.qq.com") ||
        low.includes("adsmind.gdtimg.com") ||
        low.includes("svp.tencent-cloud.com/encfile") ||
        low.includes("xhscdn.com")
      );
    };

    const parseCompassNumJs = (raw) => {
      if (typeof raw === "number") return Number.isFinite(raw) ? raw : 0;
      const s = String(raw || "").replace(/,/g, "").trim();
      if (!s || /[%:：]/.test(s) || /^\d{10,}$/.test(s)) return 0;
      const m = s.match(/^([+-]?\d+(?:\.\d+)?)\s*([万亿wWkK])?$/);
      if (!m) return 0;
      let v = Number(m[1]);
      if (!Number.isFinite(v) || v <= 0) return 0;
      const u = (m[2] || "").toLowerCase();
      if (u === "万" || u === "w") v *= 10000;
      else if (u === "亿") v *= 100000000;
      else if (u === "k") v *= 1000;
      return v;
    };

    const convertCompassIndexJs = (rawVal, kind = "gmv", unitPriceRaw = 0, calScale = 0) => {
      const idx = parseCompassNumJs(rawVal);
      if (!(idx > 0) || idx > 50000000) return null;
      const scale = (calScale > 0.2 && calScale < 4.0)
        ? calScale
        : (Number(window.__GUASHOP_COMPASS_CAL_SCALE__) > 0.2 && Number(window.__GUASHOP_COMPASS_CAL_SCALE__) < 4.0
            ? Number(window.__GUASHOP_COMPASS_CAL_SCALE__)
            : 1.0);
      const fmtCnNum = (n, prefix = "", suffix = "") => {
        if (n >= 100000000) return `${prefix}${(n / 100000000).toFixed(2).replace(/\.?0+$/, "")}亿${suffix}`;
        if (n >= 10000) return `${prefix}${(n / 10000).toFixed(2).replace(/\.?0+$/, "")}万${suffix}`;
        if (n >= 100) return `${prefix}${Math.round(n).toLocaleString("en-US")}${suffix}`;
        return `${prefix}${(Math.round(n * 10) / 10)}${suffix}`;
      };
      const k = String(kind || "gmv").toLowerCase();
      if (k === "sales" || k === "order") {
        const cnt = Math.max(1, Math.round(Math.max(idx * 0.18, 0.018 * Math.pow(idx, 1.56)) * scale));
        return { value: cnt, text: `≈${fmtCnNum(cnt, "", "单")}` };
      }
      if (k === "flow" || k === "pv") {
        const pv = Math.max(1, Math.round(Math.max(idx * 1.2, 0.12 * Math.pow(idx, 1.62)) * scale));
        return { value: pv, text: `≈${fmtCnNum(pv, "", "曝光")}` };
      }
      if (k === "popularity" || k === "pop") {
        const pop = Math.max(1, Math.round(Math.max(idx * 0.6, 0.045 * Math.pow(idx, 1.52)) * scale));
        return { value: pop, text: `≈${fmtCnNum(pop, "", "人气")}` };
      }
      if (k === "search") {
        const srch = Math.max(1, Math.round(Math.max(idx * 0.8, 0.065 * Math.pow(idx, 1.55)) * scale));
        return { value: srch, text: `≈${fmtCnNum(srch, "", "搜索")}` };
      }
      const yuan = Math.max(idx * 0.85, 0.036 * Math.pow(idx, 1.68)) * scale;
      let price = 0;
      if (unitPriceRaw) {
        const mp = String(unitPriceRaw).replace(/,/g, "").match(/(\d+(?:\.\d+)?)/);
        if (mp) price = Number(mp[1]);
      }
      const gmvTxt = fmtCnNum(yuan, "¥", "");
      if (price >= 1 && price <= 50000 && yuan >= price) {
        const estOrders = Math.max(1, Math.round(yuan / price));
        return { value: Math.round(yuan * 100) / 100, orders: estOrders, text: `≈${gmvTxt} (约${fmtCnNum(estOrders, "", "单")})` };
      }
      return { value: Math.round(yuan * 100) / 100, text: `≈${gmvTxt}` };
    };

    const stripRangeParams = (u) => {
      const decU = decodeTencentSvpUrl(u);
      try {
        const parsed = new URL(decU);
        ["range", "bytestart", "byteend", "sc", "lr"].forEach((k) => parsed.searchParams.delete(k));
        return parsed.href;
      } catch (_) {
        return decU;
      }
    };

    const extractPropsFromObject = (obj) => {
      if (!obj || typeof obj !== "object" || Array.isArray(obj)) return null;
      const vSub =
        (obj.video_info && typeof obj.video_info === "object" && !Array.isArray(obj.video_info) && obj.video_info) ||
        (obj.video && typeof obj.video === "object" && !Array.isArray(obj.video) && obj.video) ||
        (obj.short_video && typeof obj.short_video === "object" && !Array.isArray(obj.short_video) && obj.short_video) ||
        (obj.inspiration_video && typeof obj.inspiration_video === "object" && !Array.isArray(obj.inspiration_video) && obj.inspiration_video) ||
        (obj.inspiration_info && typeof obj.inspiration_info === "object" && !Array.isArray(obj.inspiration_info) && obj.inspiration_info) ||
        (obj.follow_video && typeof obj.follow_video === "object" && !Array.isArray(obj.follow_video) && obj.follow_video) ||
        (obj.case_video && typeof obj.case_video === "object" && !Array.isArray(obj.case_video) && obj.case_video) ||
        (obj.video_data && typeof obj.video_data === "object" && !Array.isArray(obj.video_data) && obj.video_data) ||
        (obj.media_info && typeof obj.media_info === "object" && !Array.isArray(obj.media_info) && obj.media_info) ||
        (obj.play_info && typeof obj.play_info === "object" && !Array.isArray(obj.play_info) && obj.play_info) ||
        (obj.video_play_info && typeof obj.video_play_info === "object" && !Array.isArray(obj.video_play_info) && obj.video_play_info) ||
        (obj.video_card && typeof obj.video_card === "object" && !Array.isArray(obj.video_card) && obj.video_card) ||
        (obj.video_meta && typeof obj.video_meta === "object" && !Array.isArray(obj.video_meta) && obj.video_meta) ||
        (obj.aweme_info && typeof obj.aweme_info === "object" && !Array.isArray(obj.aweme_info) && obj.aweme_info) ||
        (obj.aweme && typeof obj.aweme === "object" && !Array.isArray(obj.aweme) && obj.aweme) ||
        (obj.content_info && typeof obj.content_info === "object" && !Array.isArray(obj.content_info) && obj.content_info) ||
        (obj.content && typeof obj.content === "object" && !Array.isArray(obj.content) && (obj.content.title || obj.content.id || obj.content.video_id || obj.content.cover_url || obj.content.play_url) && obj.content) ||
        (obj.item_info && typeof obj.item_info === "object" && !Array.isArray(obj.item_info) && obj.item_info) ||
        (obj.base_info && typeof obj.base_info === "object" && !Array.isArray(obj.base_info) && obj.base_info) ||
        (obj.material_info && typeof obj.material_info === "object" && !Array.isArray(obj.material_info) && obj.material_info) ||
        null;
      const mSub =
        (obj.index_map && typeof obj.index_map === "object" && obj.index_map) ||
        (obj.metric_map && typeof obj.metric_map === "object" && obj.metric_map) ||
        (obj.metrics && typeof obj.metrics === "object" && !Array.isArray(obj.metrics) && obj.metrics) ||
        (obj.data_map && typeof obj.data_map === "object" && obj.data_map) ||
        (obj.stat_info && typeof obj.stat_info === "object" && obj.stat_info) ||
        (obj.statistics && typeof obj.statistics === "object" && obj.statistics) ||
        null;
      const aSub =
        (obj.account_info && typeof obj.account_info === "object" && obj.account_info) ||
        (obj.account && typeof obj.account === "object" && obj.account) ||
        (obj.shop_info && typeof obj.shop_info === "object" && obj.shop_info) ||
        (obj.shop && typeof obj.shop === "object" && obj.shop) ||
        (obj.author_info && typeof obj.author_info === "object" && obj.author_info) ||
        (obj.author && typeof obj.author === "object" && obj.author) ||
        (obj.talent_info && typeof obj.talent_info === "object" && obj.talent_info) ||
        (obj.creator_info && typeof obj.creator_info === "object" && obj.creator_info) ||
        (obj.user_info && typeof obj.user_info === "object" && obj.user_info) ||
        null;

      const formatVal = (v) => {
        if (typeof v === "string" && v.trim()) return v.trim();
        if (typeof v === "number" && Number.isFinite(v) && v > 0) return String(v);
        if (v && typeof v === "object" && !Array.isArray(v)) {
          for (const mk of ["format_value", "formatValue", "format", "value_str", "valueStr", "display_value", "displayValue", "num_str", "val_str", "text", "label", "range_text"]) {
            if (typeof v[mk] === "string" && v[mk].trim()) return v[mk].trim();
          }
          for (const rk of ["value_range", "range_value", "range_str", "range"]) {
            if (Array.isArray(v[rk]) && v[rk].length >= 2 && v[rk][0] !== undefined && v[rk][1] !== undefined) {
              const r0 = String(v[rk][0]).trim();
              const r1 = String(v[rk][1]).trim();
              if (r0 && r1) return r0 + "-" + r1;
            }
          }
          if ((v.low_str || v.min_str) && (v.high_str || v.max_str)) {
            return String(v.low_str || v.min_str).trim() + "-" + String(v.high_str || v.max_str).trim();
          }
          if (typeof v.value === "number" && Number.isFinite(v.value) && v.value > 0) {
            return v.value >= 100000 ? (v.value / 10000).toFixed(1).replace(/\.0$/, "") + "万" : String(Math.round(v.value));
          }
          if (typeof v.value === "string" && v.value.trim()) return v.value.trim();
        }
        return "";
      };

      const pickFrom = (sources, ...keys) => {
        for (const src of sources) {
          if (!src || typeof src !== "object") continue;
          for (const k of keys) {
            const hit = formatVal(src[k]);
            if (hit) return hit;
          }
        }
        return "";
      };
      const pickStr = (...keys) => pickFrom([obj, vSub, mSub], ...keys);
      const pickUrlFromVal = (v) => {
        if (!v) return "";
        if (typeof v === "string") return toAbs(v);
        if (Array.isArray(v)) {
          for (const x of v) { const r = pickUrlFromVal(x); if (r) return r; }
        } else if (typeof v === "object") {
          return pickUrlFromVal(v.url_list || v.urlList || v.play_url || v.playUrl || v.main_url || v.url || v.src || v.uri);
        }
        return "";
      };

      let aid = pickFrom([obj, vSub], "aweme_id", "awemeId", "aweme_id_str", "item_id", "itemId", "item_id_str", "ies_item_id", "video_item_id", "video_id", "videoId", "video_id_str", "short_video_id", "ref_video_id", "case_video_id", "inspiration_video_id", "content_id", "contentId", "modal_id", "vid");
      if (!aid && vSub) {
        const subId = formatVal(vSub.id || vSub.id_str || vSub.object_id);
        if (/^\d{15,22}$/.test(subId)) aid = subId;
      }
      if (!aid) {
        const topId = formatVal(obj.id || obj.id_str);
        if (/^\d{15,22}$/.test(topId) && (obj.video_title || obj.video_cover || obj.play_url || obj.watch_cnt || obj.digg_cnt || obj.digg_count)) {
          aid = topId;
        }
      }
      if (aid && !/^\d{15,22}$/.test(aid)) aid = extractAwemeId(aid);

      let vUrl = "";
      let decodeKey = pickStr("decode_key", "decodeKey", "encrypt_key", "encryptKey");
      const od = obj.object_desc || (vSub && vSub.object_desc);
      // WeChat Channels Finder object_desc.media[0] support
      if (od && typeof od === "object" && Array.isArray(od.media) && od.media[0]) {
        const wm0 = od.media[0];
        const rawWu = String(wm0.url || "") + String(wm0.url_token || "");
        if (rawWu.startsWith("http")) vUrl = rawWu;
        if (!decodeKey && (wm0.decode_key || wm0.decodeKey)) decodeKey = String(wm0.decode_key || wm0.decodeKey);
      }
      for (const vk of ["play_url", "playUrl", "video_url", "videoUrl", "video_play_url", "hd_play_url", "ref_video_url", "main_url", "backup_url", "download_url", "play_addr", "playAddr", "url_list", "play_url_list", "video_url_list", "photo_url", "photoUrl", "photoH265Url", "main_mv_urls", "mainMvUrls", "mvUrl", "mv_url", "materialUrl", "material_url", "creativeUrl", "creative_url", "mp4Url", "mp4_url", "wm_video_url", "preview_url", "media_url", "videoSrc"]) {
        if (vUrl) break;
        const cand = pickUrlFromVal(obj[vk] || (vSub && vSub[vk]));
        if (cand && (isMediaStream(cand) || (vk !== "url_list" && cand.startsWith("http") && !/\.(jpg|jpeg|png|webp|image)(\?|$)/i.test(cand)))) {
          vUrl = stripRangeParams(cand);
          break;
        }
      }
      if (!vUrl && vSub) {
        const subDirect = pickUrlFromVal(vSub.url || vSub.src || vSub.uri || (Array.isArray(vSub.bit_rate) && vSub.bit_rate[0] && vSub.bit_rate[0].play_addr));
        if (subDirect && isMediaStream(subDirect)) vUrl = stripRangeParams(subDirect);
      }
      if (!vUrl && obj.video && typeof obj.video === "object") {
        vUrl = pickUrlFromVal(obj.video.play_addr || obj.video.playAddr || obj.video.download_addr || obj.video.play_url || obj.video.url);
        if (vUrl) vUrl = stripRangeParams(vUrl);
      }
      if (!vUrl && vSub && vSub.video && typeof vSub.video === "object") {
        vUrl = pickUrlFromVal(vSub.video.play_addr || vSub.video.playAddr || vSub.video.download_addr || vSub.video.play_url || vSub.video.url);
        if (vUrl) vUrl = stripRangeParams(vUrl);
      }

      let sUrl = toAbs(pickFrom([obj, vSub], "share_url", "shareUrl", "aweme_url", "video_link", "video_page_url", "item_url", "url", "link"));
      if (sUrl && isNonVideoActivityLink(sUrl)) sUrl = "";
      if (sUrl && isMediaStream(sUrl) && !vUrl) {
        vUrl = stripRangeParams(sUrl);
        sUrl = "";
      }
      if (sUrl && !/(douyin\.com|iesdouyin\.com|chanmama\.com|jinritemai\.com|oceanengine\.com|kuaishou\.com|kwaixiaodian\.com|weixin\.qq\.com|qq\.com|newrank\.cn)/i.test(sUrl)) {
        sUrl = "";
      }

      const pickCoverFrom = (src) => src ? pickUrlFromVal(
        src.cover_url || src.coverUrl || src.posterUrl || src.poster_url || src.firstFrameUrl || src.first_frame_url || src.firstFrame || src.coverImg || src.cover_img || src.snapshotUrl || src.snapshot_url || src.video_cover || src.videoCover || src.origin_cover || src.dynamic_cover || src.thumb_url || src.thumbUrl || src.cover_thumbnail_urls || src.headUrls || src.head_img || src.imageUrl || src.image_url || src.img_url || src.picUrl || src.pic_url || src.cover || src.poster || (src.video && (src.video.cover || src.video.poster))
      ) : "";
      let cover = pickCoverFrom(obj) || pickCoverFrom(vSub);
      if (cover && isUiStaticImage(cover)) cover = "";
      if (!cover && od && Array.isArray(od.media) && od.media[0]) {
        const wm0 = od.media[0];
        cover = String(wm0.thumb_url || wm0.cover_url || "") + String(wm0.thumb_url_token || "");
      }
      const extractHighlightStr = (...srcs) => {
        for (const sObj of srcs) {
          if (!sObj || typeof sObj !== "object") continue;
          for (const hk of ["highlight_analysis", "highlight_desc", "highlight_text", "highlight", "highlights", "analysis_text", "analysis_desc", "selling_point_desc", "selling_point", "selling_points", "recommend_reason", "reason", "creative_highlight", "script_highlight"]) {
            const hv = sObj[hk];
            if (typeof hv === "string" && hv.trim().length >= 3) return cleanText(hv, 110);
            if (Array.isArray(hv) && hv.length) {
              const joined = hv.map((x) => (typeof x === "string" ? x : (x && (x.text || x.desc || x.content || x.title || "")))).filter(Boolean).join("；");
              if (joined.trim().length >= 3) return cleanText(joined, 110);
            } else if (hv && typeof hv === "object") {
              const subH = hv.text || hv.desc || hv.content || hv.analysis || "";
              if (typeof subH === "string" && subH.trim().length >= 3) return cleanText(subH, 110);
            }
          }
        }
        return "";
      };
      const highlightTxt = extractHighlightStr(obj, vSub);
      const extractTagBadge = (...srcs) => {
        for (const sObj of srcs) {
          if (!sObj || typeof sObj !== "object") continue;
          for (const tk of ["gmv_tag", "sale_tag", "deal_tag", "tag_text", "tag_name", "badge_text", "label_text", "tags", "tag_list"]) {
            const tv = sObj[tk];
            if (typeof tv === "string" && tv.trim().length >= 2) return cleanText(tv, 40);
            if (Array.isArray(tv) && tv.length) {
              const tJoin = tv.map((x) => (typeof x === "string" ? x : (x && (x.text || x.name || x.label || "")))).filter(Boolean).join(" ");
              if (tJoin.trim().length >= 2) return cleanText(tJoin, 48);
            }
          }
        }
        return "";
      };
      const tagBadge = extractTagBadge(obj, vSub, mSub);
      let rawTitle = cleanText(
        pickFrom([obj, vSub], "video_title", "videoTitle", "short_video_title", "script_title", "case_title", "inspiration_title", "content_title", "contentTitle", "item_title", "itemTitle", "aweme_title", "video_name", "videoName", "material_title", "materialName", "material_name", "creative_title", "creativeName", "creative_name", "photoCaption", "photo_caption", "caption", "title", "desc", "description", "adName", "ad_name")
        || (vSub && typeof vSub.name === "string" ? vSub.name : "")
        || (od && od.description) || "",
        120
      );
      let title = isGarbageTitle(rawTitle) ? "" : rawTitle;
      if (!title && highlightTxt && !isGarbageTitle(highlightTxt)) {
        title = highlightTxt.startsWith("亮点解析") ? highlightTxt : ("亮点解析：" + highlightTxt);
      }
      const author = cleanText(
        pickFrom([obj, aSub, vSub], "author_name", "authorName", "talent_name", "talentName", "daren_name", "darren_name", "nickname", "nick_name", "nickName", "account_name", "accountName", "shop_name", "shopName", "creator_name", "corpName", "advertiserName")
        || (aSub && typeof aSub.name === "string" ? aSub.name : "")
        || (obj.contact && obj.contact.nickname) || "",
        48
      );
      let gmvVal = pickFrom([obj, mSub, vSub], "format_sales_amount", "gmv_range", "pay_amt_range", "order_amt_range", "deal_amt_range", "hang_cart_gmv", "cart_gmv", "car_gmv", "gmv_str", "pay_gmv_str", "settle_amount", "pay_amt", "payAmt", "pay_amount", "user_pay_amt", "video_pay_amt", "order_amt", "gmv_amt", "pay_gmv", "deal_amt", "trade_amt", "pay_order_amt", "direct_gmv", "gmv", "gmvText", "sales_amount", "stat_cost", "totalCost", "total_cost", "unitCost", "unit_cost", "costText", "cost_text", "spend", "fee", "charge", "cost", "sales", "salesText", "volume", "order_cnt", "pay_combo_cnt", "amount_text", "volume_text");
      const rawGmvIdx = pickFrom([obj, mSub, vSub], "pay_amt_index", "payAmtIndex", "trade_index", "tradeIndex", "gmv_index", "gmvIndex", "settle_amt_index", "deal_index", "order_amt_index", "sales_index");
      const rawOrderIdx = pickFrom([obj, mSub, vSub], "pay_cnt_index", "pay_ucnt_index", "sale_cnt_index", "order_index", "volume_index", "pay_combo_cnt_index");
      const likeVal = pickFrom([obj, mSub, vSub], "format_like_count", "digg_count", "diggCount", "digg_cnt", "like_cnt", "likeCount", "like_num", "praise_cnt", "interact_cnt", "likes");
      let playVal = pickFrom([obj, mSub, vSub], "format_play_count", "watch_cnt", "watchCnt", "video_watch_cnt", "vv", "play_vv", "vv_cnt", "video_vv", "play_num", "view_cnt", "expose_cnt", "play_count", "playCount", "play_cnt", "view_count", "views", "impression", "impressionCount", "showCnt", "show_cnt", "exposure");
      const rawFlowIdx = pickFrom([obj, mSub, vSub], "flow_index", "flowIndex", "pv_index", "watch_index", "expose_index", "popularity_index", "search_index");

      const pSub =
        obj.product_info || obj.productInfo || obj.commodity_info || obj.commodityInfo ||
        obj.goods_info || obj.goodsInfo || obj.promotion_info || obj.promotionInfo ||
        obj.product || obj.commodity || obj.goods || obj.merchandise || obj.pack_info ||
        (Array.isArray(obj.products) && obj.products[0]) ||
        (Array.isArray(obj.promotions) && obj.promotions[0]) ||
        (Array.isArray(obj.product_list) && obj.product_list[0]) ||
        (Array.isArray(obj.related_products) && obj.related_products[0]) ||
        null;
      const pickProdStr = (...keys) => {
        const topHit = pickStr(...keys);
        if (topHit) return topHit;
        if (pSub && typeof pSub === "object") {
          for (const k of keys) {
            const v = pSub[k];
            if (typeof v === "string" && v.trim()) return v.trim();
            if (typeof v === "number" && v > 0) return String(v);
            if (v && typeof v === "object" && !Array.isArray(v)) {
              for (const mk of ["format_value", "formatValue", "format", "value_str", "text", "display_value"]) {
                if (typeof v[mk] === "string" && v[mk].trim()) return v[mk].trim();
              }
            }
          }
        }
        return "";
      };

      let prodId = pickProdStr("product_id", "productId", "promotion_id", "promotionId", "commodity_id", "commodityId", "goods_id", "goodsId", "spu_id", "merchandise_id");
      if (prodId && !/^\d{10,22}$/.test(prodId)) {
        const mPid = prodId.match(/(\d{12,22})/);
        prodId = mPid ? mPid[1] : "";
      }
      let prodName = cleanText(
        pickProdStr("product_title", "productTitle", "product_name", "productName", "commodity_name", "commodityName", "commodity_title", "goods_title", "goods_name", "promotion_name", "spu_name", "merchandise_name") ||
        (pSub && typeof pSub === "object" ? String(pSub.title || pSub.name || "") : ""),
        96
      );
      const isPureProductRecord = Boolean(!aid && !vUrl && prodId && (prodName || title));
      if (isPureProductRecord && !prodName && title) {
        prodName = title;
      }
      let rawPrice = pickProdStr("format_price", "price_str", "priceStr", "product_price", "productPrice", "discount_price_str", "real_price_str", "min_price_str");
      if (!rawPrice) {
        const numP = pickProdStr("discount_price", "real_price", "min_price", "price");
        if (numP) {
          if (/^\d{3,7}$/.test(numP) && (obj.cos_ratio !== undefined || (pSub && pSub.cos_ratio !== undefined))) {
            rawPrice = (Number(numP) / 100).toFixed(2).replace(/\.00$/, "");
          } else {
            rawPrice = numP;
          }
        }
      }
      const prodPrice = cleanText(rawPrice, 24);
      if (!gmvVal && rawGmvIdx) {
        const conv = convertCompassIndexJs(rawGmvIdx, "gmv", prodPrice);
        gmvVal = conv ? `${conv.text} [成交指数${rawGmvIdx}]` : `成交指数 ${rawGmvIdx}`;
      } else if (!gmvVal && rawOrderIdx) {
        const convOrd = convertCompassIndexJs(rawOrderIdx, "sales", prodPrice);
        gmvVal = convOrd ? `${convOrd.text} [销量指数${rawOrderIdx}]` : `销量指数 ${rawOrderIdx}`;
      }
      if (!playVal && rawFlowIdx) {
        const convFlw = convertCompassIndexJs(rawFlowIdx, "flow", prodPrice);
        playVal = convFlw ? `${convFlw.text} [流量指数${rawFlowIdx}]` : `流量指数 ${rawFlowIdx}`;
      }
      let commRate = pickProdStr("format_cos_ratio", "cos_ratio_str", "commission_rate_str", "commission_rate", "commissionRate", "cos_ratio", "cosRatio", "kol_cos_ratio");
      if (commRate && /^\d+(\.\d+)?$/.test(commRate)) {
        const crNum = Number(commRate);
        commRate = (crNum > 100 ? (crNum / 100).toFixed(1).replace(/\.0$/, "") : String(crNum)) + "%";
      }
      const prodCover = pickUrlFromVal(
        obj.product_img || obj.productImg || obj.product_cover || obj.goods_img || obj.commodity_img ||
        (pSub && (pSub.cover || pSub.cover_url || pSub.product_img || pSub.img || pSub.pic || pSub.image))
      );
      let prodUrl = toAbs(pickProdStr("detail_url", "detailUrl", "product_url", "productUrl", "haohuo_url", "promotion_url", "goods_url", "landing_page_url", "page_url", "jump_url"));
      if (!prodUrl && prodId && /^\d{10,22}$/.test(prodId)) {
        if (host.includes("kuaishou") || host.includes("kwaixiaodian")) {
          prodUrl = "https://app.kwaixiaodian.com/merchant/shop/detail?id=" + prodId;
        } else if (isByteDancePlat && /^\d{12,22}$/.test(prodId)) {
          prodUrl = "https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=" + prodId;
        }
      }
      let durSec = 0;
      for (const msKey of ["duration_ms", "durationMs", "video_duration_ms", "photoDuration", "photo_duration", "media_duration_ms"]) {
        if (!durSec && (obj[msKey] || (vSub && vSub[msKey]))) durSec = parseDurationSec(obj[msKey] || (vSub && vSub[msKey]), true);
      }
      for (const sKey of ["video_duration", "videoDuration", "play_duration", "duration", "media_duration", "time_length"]) {
        if (!durSec && (obj[sKey] || (vSub && vSub[sKey]))) durSec = parseDurationSec(obj[sKey] || (vSub && vSub[sKey]), false);
      }
      if (!durSec && obj.video && typeof obj.video === "object" && obj.video.duration) {
        durSec = parseDurationSec(obj.video.duration, Number(obj.video.duration) > 1800);
      }
      if (!durSec && od && Array.isArray(od.media) && od.media[0]) {
        const wm0 = od.media[0];
        durSec = parseDurationSec(wm0.videoPlayLen || wm0.duration, false);
      }
      const catVal = cleanText(pickProdStr("industry_name", "category_name", "first_cid_name", "first_product_category_name", "category"), 28);

      // Qianchuan 5 official dedup risk flags
      const qcRisks = [];
      if (obj.poorQuality || obj.poor_quality) qcRisks.push("低质素材");
      if (obj.ownerCopy || obj.owner_copy) qcRisks.push("同主体搬运");
      if (obj.isDarkWatermark || obj.is_dark_watermark) qcRisks.push("含千川暗水印");
      if (obj.isExtremelySimilar || obj.is_extremely_similar) qcRisks.push("极端相似限流");
      if (obj.similarRisk || obj.similar_risk) qcRisks.push("相似挤压风险");

      const ksPhotoId = pickStr("photo_id", "photoId");
      if (!aid && ksPhotoId && !sUrl) {
        sUrl = "https://www.kuaishou.com/short-video/" + ksPhotoId;
      }
      if (!aid && sUrl) aid = extractAwemeId(sUrl);
      if (!aid && cover) aid = extractAwemeId(cover);
      const effCover = cover || prodCover;
      let effTitle = title || prodName;
      if (!effTitle && (vUrl || aid || (effCover && (gmvVal || tagBadge)))) {
        const tagSummary = [tagBadge, gmvVal].filter(Boolean).join(" ").trim();
        effTitle = tagSummary ? `${tagSummary} · 带货灵感视频` : (author ? `${author} · 爆款带货视频` : "抖店短视频运营 · 爆款灵感视频");
      }
      const hasRichRankRow = Boolean(effTitle && effTitle.length >= 4 && (gmvVal || playVal || likeVal || tagBadge) && (author || effCover));
      if (!aid && !vUrl && !sUrl && !(effTitle && ((effCover && (gmvVal || playVal || likeVal || tagBadge || highlightTxt)) || prodId)) && !hasRichRankRow) return null;
      if (vUrl && isUiGuideStream(vUrl)) return null;

      const finishRate = pickFrom([obj, mSub, vSub], "finish_rate", "finishRate", "complete_rate", "completeRate", "play_over_rate");
      const ctrRate = pickFrom([obj, mSub, vSub], "ctr", "click_rate", "clickRate", "product_click_rate");
      const mParts = [];
      const rawGmvPiece = gmvVal || (obj.order_amount ? ("订单量 " + obj.order_amount) : "");
      const gmvFallback = (tagBadge && rawGmvPiece && !rawGmvPiece.includes(tagBadge)) ? `${tagBadge} ${rawGmvPiece}` : (rawGmvPiece || tagBadge);
      if (gmvFallback) mParts.push(/^\d+$/.test(gmvFallback) ? ("销售额/消耗 " + gmvFallback) : gmvFallback);
      if (obj.order_roi) mParts.push("ROI " + obj.order_roi);
      if (commRate) mParts.push("佣金 " + commRate);
      if (playVal) mParts.push("播放 " + playVal);
      if (likeVal) mParts.push("点赞 " + likeVal);
      if (finishRate) mParts.push("完播 " + (String(finishRate).includes("%") ? finishRate : finishRate + "%"));
      if (ctrRate) mParts.push("点击率 " + (String(ctrRate).includes("%") ? ctrRate : ctrRate + "%"));

      return {
        title: effTitle,
        video_url: vUrl,
        share_url: sUrl || (aid ? "https://www.douyin.com/video/" + aid : prodUrl),
        cover_url: effCover,
        decode_key: decodeKey,
        duration: durSec,
        play_text: playVal,
        product_id: prodId,
        product_name: prodName,
        product_price: prodPrice,
        commission_rate: commRate,
        product_url: prodUrl,
        product_cover: prodCover || effCover,
        category: catVal,
        qc_risk_tags: qcRisks,
        metrics_text: mParts.join(" · "),
        likes: likeVal,
        sales_or_cost: gmvFallback,
        author_or_shop: author,
        aweme_id: aid,
      };
    };

    const extractBgImageUrl = (node, allowComputed = true) => {
      if (!node || typeof node !== "object") return "";
      const extractFromCss = (cssVal) => {
        if (!cssVal || cssVal === "none" || !cssVal.includes("url(")) return "";
        const m = String(cssVal).match(/url\(\s*["']?([^"')]+)["']?\s*\)/i);
        if (!m || !m[1]) return "";
        const u = toAbs(m[1]);
        if (!u || isUiStaticImage(u)) return "";
        return u;
      };
      try {
        if (node.style && node.style.backgroundImage) {
          const hitInline = extractFromCss(node.style.backgroundImage);
          if (hitInline) return hitInline;
        }
        if (allowComputed && typeof window !== "undefined" && window.getComputedStyle && node instanceof Element) {
          const cs = window.getComputedStyle(node);
          if (cs && cs.backgroundImage) {
            const hitComp = extractFromCss(cs.backgroundImage);
            if (hitComp) return hitComp;
          }
        }
      } catch (_) {}
      return "";
    };

    const extractManyFromRecord = (rec) => {
      if (!rec || typeof rec !== "object") return [];
      const outList = [];
      const parentAuthor = cleanText(
        rec.author_name || rec.authorName || rec.talent_name || rec.talentName || rec.daren_name || rec.nickname || rec.nick_name || rec.account_name || rec.shop_name ||
        (rec.author_info && (rec.author_info.nickname || rec.author_info.author_name || rec.author_info.name)) ||
        (rec.account_info && (rec.account_info.nickname || rec.account_info.account_name || rec.account_info.name)) || "",
        48
      );
      const rawParentGmv = rec.pay_amt || rec.payAmt || rec.gmv || rec.sales_amount || rec.settle_amount || "";
      const parentGmv = typeof rawParentGmv === "string"
        ? rawParentGmv.trim()
        : (rawParentGmv && typeof rawParentGmv === "object" ? String(rawParentGmv.format_value || rawParentGmv.format || rawParentGmv.text || rawParentGmv.value_str || "") : "");

      const nestedKeys = [
        "video_list", "videoList", "top_video_list", "topVideoList", "top_videos", "topVideos",
        "top20_video_list", "top20_videos", "rep_video_list", "representative_videos",
        "aweme_list", "awemeList", "item_list", "itemList", "videos",
        "content_list", "contentList", "material_list", "materialList", "related_videos", "relatedVideos",
      ];
      for (const nk of nestedKeys) {
        if (Array.isArray(rec[nk]) && rec[nk].length) {
          rec[nk].forEach((child, cIdx) => {
            const sub = extractPropsFromObject(child);
            if (sub) {
              if (!sub.author_or_shop && parentAuthor) sub.author_or_shop = parentAuthor;
              if (!sub.sales_or_cost && parentGmv) {
                sub.sales_or_cost = parentGmv;
                if (!sub.metrics_text) sub.metrics_text = parentGmv;
              }
              if (!sub.title || isGarbageTitle(sub.title)) {
                sub.title = (sub.author_or_shop || "上榜达人") + " · TOP爆款视频 #" + (cIdx + 1);
              }
              outList.push(sub);
            } else if (child && typeof child === "object") {
              const cCov = toAbs(child.cover_url || child.video_cover || child.cover || child.thumb_url || child.poster || "");
              const cAid = extractAwemeId(String(child.video_id || child.item_id || child.aweme_id || child.id || cCov));
              if (cCov || cAid) {
                outList.push({
                  title: cleanText(child.title || child.video_title || ((parentAuthor || "上榜达人") + " · TOP爆款视频 #" + (cIdx + 1)), 110),
                  video_url: stripRangeParams(toAbs(child.play_url || child.video_url || "")),
                  share_url: cAid ? ("https://www.douyin.com/video/" + cAid) : "",
                  cover_url: cCov,
                  decode_key: "",
                  play_text: "",
                  product_id: "",
                  product_name: "",
                  product_price: "",
                  product_cover: "",
                  category: "",
                  qc_risk_tags: [],
                  metrics_text: parentGmv || "",
                  likes: "",
                  sales_or_cost: parentGmv || "",
                  author_or_shop: parentAuthor,
                  aweme_id: cAid,
                });
              }
            }
          });
        }
      }
      if (outList.length) return outList;
      const single = extractPropsFromObject(rec);
      if (single) outList.push(single);
      return outList;
    };

    const readFrameworkRowDataMulti = (startEl) => {
      if (!startEl || typeof startEl !== "object") return [];
      const tryPropsMulti = (p) => {
        if (!p || typeof p !== "object") return [];
        for (const rk of ["record", "rowData", "row", "item", "data", "dataSource", "records", "rows", "list", "rankList", "videoList", "items", "video", "material", "creative", "aweme", "photo", "cardData", "info", "detail", "value"]) {
          const cand = p[rk];
          if (Array.isArray(cand) && cand.length && cand.length <= 300) {
            const batch = [];
            for (const elem of cand) {
              const many = extractManyFromRecord(elem);
              for (const m of many) batch.push(m);
            }
            if (batch.length) return batch;
          } else if (cand && typeof cand === "object" && !Array.isArray(cand)) {
            const many = extractManyFromRecord(cand);
            if (many.length) return many;
          }
        }
        return extractManyFromRecord(p);
      };
      let el = startEl;
      for (let domDepth = 0; domDepth < 7 && el; domDepth++) {
        try {
          const keys = Object.keys(el);
          const fiberKey = keys.find((k) => k.startsWith("__reactFiber$") || k.startsWith("__reactInternalInstance$"));
          const propsKey = keys.find((k) => k.startsWith("__reactProps$"));
          if (propsKey && el[propsKey]) {
            const hit0 = tryPropsMulti(el[propsKey]);
            if (hit0.length) return hit0;
          }
          if (fiberKey && el[fiberKey]) {
            let cur = el[fiberKey];
            for (let d = 0; d < 24 && cur; d++) {
              const hit = tryPropsMulti(cur.memoizedProps || cur.pendingProps);
              if (hit.length) return hit;
              if (cur.memoizedState && typeof cur.memoizedState === "object") {
                let ms = cur.memoizedState;
                for (let sd = 0; sd < 6 && ms; sd++) {
                  const stCand = ms.memoizedState;
                  if (Array.isArray(stCand) && stCand.length >= 2 && stCand.length <= 300 && typeof stCand[0] === "object") {
                    const stBatch = [];
                    for (const elem of stCand) {
                      const many = extractManyFromRecord(elem);
                      for (const m of many) stBatch.push(m);
                    }
                    if (stBatch.length >= 2) return stBatch;
                  }
                  ms = ms.next;
                }
              }
              cur = cur.return;
            }
          }
          if (el._vnode && el._vnode.props) {
            const hitVn = tryPropsMulti(el._vnode.props);
            if (hitVn.length) return hitVn;
          }
          if (el.__vue__ && typeof el.__vue__ === "object") {
            let v2 = el.__vue__;
            for (let d = 0; d < 6 && v2; d++) {
              const hitV2 = tryPropsMulti(v2.$props);
              if (hitV2.length) return hitV2;
              const hitV2d = tryPropsMulti(v2.$data);
              if (hitV2d.length) return hitV2d;
              v2 = v2.$parent;
            }
          }
          if (el.__vueParentComponent && typeof el.__vueParentComponent === "object") {
            let v3 = el.__vueParentComponent;
            for (let d = 0; d < 6 && v3; d++) {
              const hitV3 = tryPropsMulti(v3.props);
              if (hitV3.length) return hitV3;
              const hitV3s = tryPropsMulti(v3.setupState);
              if (hitV3s.length) return hitV3s;
              v3 = v3.parent;
            }
          }
        } catch (_) {}
        el = el.parentElement;
      }
      return [];
    };

    const readFrameworkRowData = (startEl) => {
      const hits = readFrameworkRowDataMulti(startEl);
      return hits.length ? hits[0] : null;
    };

    const findContainer = (el) => {
      if (!el || !el.closest) return el;
      const trHit = el.closest('tr, [class*="auxo-table-tr"], [class*="arco-table-tr"], [class*="semi-table-row"], [class*="table-row"]');
      if (trHit) return trHit;
      // Walk upward bounded (max 7 ancestors) so a <video> card never jumps past an obfuscated CSS-Module card up to <main> / navbar ('返回首页')!
      let cur = el.parentElement;
      let best = el.parentElement || el;
      for (let d = 0; d < 7 && cur && cur.tagName !== "BODY" && cur.tagName !== "MAIN"; d++) {
        const tc = String(cur.textContent || "");
        if (tc.length > 900) break;
        if (cur.querySelectorAll && cur.querySelectorAll("video").length >= 2) break;
        const followMatches = tc.match(/一键跟拍|去跟拍|立即跟拍/g);
        if (followMatches && followMatches.length >= 2) break;
        best = cur;
        const cls = String((cur.className && typeof cur.className === "string") ? cur.className : "");
        if (/(rank-item|material-card|creative-card|video-card|videoCard|VideoCard|videoItem|VideoItem|shortVideo|ShortVideo|short-video|inspirationCard|caseCard|scriptCard|aweme-item)/i.test(cls)) {
          return cur;
        }
        if (/(亮点解析|一键跟拍|去跟拍|高挂车成交|播放量|成交金额|观看次数)/.test(tc)) {
          return cur;
        }
        cur = cur.parentElement;
      }
      return best;
    };

    const stripInjectedBarText = (rawStr) =>
      String(rawStr || "")
        .replace(/查看商品\s*(?:(?:[^\w\s]{1,2}\s*)?1688图搜\s*)?复制链接\s*(?:[^\w\s]{1,2}\s*)?加入选品/g, " ")
        .replace(/(?:[^\w\s]{1,2}\s*)?1688图搜|图搜中\.{0,3}|已复制|已入选品\s*\(\d+\)|\s*已加入选品/g, " ");

    const readTableMetrics = (tr) => {
      if (!tr) return {};
      const clsStr = String((tr.className && typeof tr.className === "string" ? tr.className : "") || "");
      if (/(measure-row|placeholder|summary-row)/i.test(clsStr) || (tr.getAttribute && tr.getAttribute("aria-hidden") === "true")) {
        return {};
      }
      const isTr = tr.tagName === "TR";
      const table = tr.closest ? tr.closest("table") : null;
      const wrap = tr.closest
        ? tr.closest('[class*="auxo-table"], [class*="rc-table"], [class*="arco-table"], [class*="semi-table"], [class*="ant-table"], [class*="el-table"], [class*="byted-table"], [class*="dora-table"], [class*="compass-table"], [class*="table-wrapper"], [class*="table-container"]')
        : null;
      const out = { metrics: [], likes: "", sales: "", play_text: "", author: "", title: "" };
      let thNodes = table ? Array.from(table.querySelectorAll("thead th, tr:first-child th")) : [];
      if (!thNodes.length && wrap) {
        thNodes = Array.from(wrap.querySelectorAll("thead th, [class*='table-thead'] th, [class*='table-header'] th, [class*='table-th'], [class*='column-title']"));
      }
      const ths = thNodes.map((th) => cleanText(th.innerText || th.textContent, 40)).filter(Boolean);
      const tds = isTr ? Array.from(tr.children || []) : Array.from(tr.querySelectorAll('[class*="table-td"], [class*="table-cell"]') || []);
      if (!tds.length || tds.every((c) => c.tagName === "TH")) return out;
      tds.forEach((td, idx) => {
        const h = ths[idx] || "";
        const rawCell = stripInjectedBarText(td.innerText || td.textContent || "").trim();
        const val = cleanText(rawCell, 120);
        if (!val || val === "-" || val === "--" || (h && val === h)) return;
        const bareVal = h && val.startsWith(h) ? val.slice(h.length).replace(/^[:：\s]+/, "") : val;
        if (!bareVal || (h && bareVal === h)) return;
        const isMultiThumbCol = /TOP\s*\d+\s*短视频|代表视频|关联视频/i.test(h);
        if (!isMultiThumbCol && /(短视频|视频|标题|素材名称|作品|创意名称|视频信息|内容|图文)/.test(h) && !out.title) {
          const lines = rawCell
            .split(/\n+/)
            .map((x) => x.replace(/\s+\d{2,4}[\/.-]\d{1,2}(?:[\/.-]\d{1,2})?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?\s*$/, "").trim())
            .filter((x) => x.length >= 2 && !isGarbageTitle(x) && !/^\d{1,2}:\d{2}$/.test(x));
          if (lines[0] && lines[0].length >= 3) {
            out.title = cleanText(lines[0], 105);
            if (!out.author && lines.length >= 2 && !isGarbageTitle(lines[1])) {
              out.author = cleanText(lines[1].replace(/^@/, ""), 45);
            }
          }
        } else if (/(达人|店铺|作者|账号|主播|昵称)/.test(h) && !out.author) {
          const accLines = rawCell.split(/\n+/).map((x) => x.trim()).filter(Boolean);
          const cleanName = cleanText(accLines[0] || bareVal || val, 45);
          if (cleanName && !isGarbageTitle(cleanName)) out.author = cleanName;
          for (const extraLn of accLines.slice(1)) {
            if (/(粉丝|带货|口碑)/.test(extraLn)) out.metrics.push(cleanText(extraLn, 40));
          }
        } else if (/(观看|播放|曝光|展现|流量指数|曝光指数|观看指数)/.test(h)) {
          let dispFlow = bareVal;
          if (/指数/.test(h) && !/≈/.test(bareVal)) {
            const cf = convertCompassIndexJs(bareVal, "flow");
            if (cf) dispFlow = `${bareVal} (${cf.text})`;
          }
          out.metrics.push((h ? h + " " : "") + dispFlow);
          if (!out.play_text) out.play_text = dispFlow;
        } else if (/(消耗|销售额|GMV|销量|成交|交易指数|人气指数|搜索指数|ROI|点击率|CTR|转化|GPM|订单|金额|件数)/i.test(h)) {
          let dispSales = bareVal;
          if (/指数/.test(h) && !/≈/.test(bareVal)) {
            const idxKind = /(销量|订单|件数)/.test(h) ? "sales" : (/人气/.test(h) ? "popularity" : (/搜索/.test(h) ? "search" : "gmv"));
            const cs = convertCompassIndexJs(bareVal, idxKind);
            if (cs) dispSales = `${bareVal} (${cs.text})`;
          }
          out.metrics.push((h ? h + " " : "") + dispSales);
          if (!out.sales && /(消耗|销售额|GMV|销量|成交|交易指数|金额)/i.test(h)) out.sales = (h ? h + " " : "") + dispSales;
        } else if (/(点赞|评论|转发|完播)/.test(h)) {
          out.metrics.push((h ? h + " " : "") + bareVal);
          if (!out.likes && /点赞/.test(h)) out.likes = bareVal;
        }
      });
      return out;
    };

    const parseCardContext = (container) => {
      const ctx = {
        title: "",
        cover_url: "",
        metrics_text: "",
        likes: "",
        sales_or_cost: "",
        author_or_shop: "",
        aweme_id: "",
        share_url: "",
        video_url: "",
      };
      if (!container) return ctx;

      for (const attr of ["data-aweme-id", "data-item-id", "data-video-id", "data-content-id", "data-row-key", "data-key", "data-vid", "data-id"]) {
        const av = container.getAttribute && container.getAttribute(attr);
        if (av && /^\d{15,22}$/.test(av.trim())) { ctx.aweme_id = av.trim(); break; }
      }
      const dv = container.getAttribute && container.getAttribute("data-video-url");
      if (dv) ctx.video_url = toAbs(dv);

      if (!ctx.aweme_id && container.querySelector) {
        const subIdEl = container.querySelector("[data-aweme-id], [data-item-id], [data-video-id], [data-content-id], [data-row-key], [data-video-url]");
        if (subIdEl) {
          const idv = subIdEl.getAttribute("data-aweme-id") || subIdEl.getAttribute("data-item-id") || subIdEl.getAttribute("data-video-id") || subIdEl.getAttribute("data-content-id") || subIdEl.getAttribute("data-row-key") || "";
          if (/^\d{15,22}$/.test(idv.trim())) ctx.aweme_id = idv.trim();
          const dvu = subIdEl.getAttribute("data-video-url");
          if (!ctx.video_url && dvu) ctx.video_url = toAbs(dvu);
        }
      }

      if (container.querySelectorAll) {
        const vidNode = container.tagName === "VIDEO" ? container : (container.querySelector ? container.querySelector("video") : null);
        if (vidNode) {
          const vPoster = toAbs(vidNode.getAttribute("poster") || vidNode.poster || "");
          if (vPoster && !vPoster.endsWith(".svg")) ctx.cover_url = vPoster;
          let vDirect = toAbs(vidNode.currentSrc || vidNode.src || "");
          if (!vDirect && vidNode.querySelector) {
            const srcNode = vidNode.querySelector("source[src]");
            if (srcNode) vDirect = toAbs(srcNode.getAttribute("src") || srcNode.src || "");
          }
          if (vDirect && !ctx.video_url) ctx.video_url = stripRangeParams(vDirect);
        }
        if (!ctx.cover_url) {
          const imgs = container.querySelectorAll("img");
          for (const img of imgs) {
            const rawSrcset = String(img.getAttribute("srcset") || "").trim().split(/\s+/)[0] || "";
            const candidate = toAbs(
              img.currentSrc ||
              img.src ||
              img.getAttribute("data-src") ||
              img.getAttribute("data-original") ||
              img.getAttribute("data-lazy-src") ||
              rawSrcset ||
              ""
            );
            const w = Number(img.naturalWidth || img.width || 0);
            if (w > 0 && w < 28) continue;
            if (candidate && !isUiStaticImage(candidate)) {
              ctx.cover_url = candidate;
              if (!ctx.title && img.alt && img.alt.trim().length >= 4 && !isGarbageTitle(img.alt)) ctx.title = cleanText(img.alt, 90);
              break;
            }
          }
        }
        if (!ctx.cover_url) {
          ctx.cover_url = extractBgImageUrl(container, false);
        }
        if (!ctx.cover_url) {
          const bgCands = Array.from(
            container.querySelectorAll('[style*="background"], [class*="cover"], [class*="poster"], [class*="thumb"]')
          ).slice(0, 6);
          for (const bn of bgCands) {
            const bUrl = extractBgImageUrl(bn, true);
            if (bUrl) {
              ctx.cover_url = bUrl;
              break;
            }
          }
        }
        const links = container.querySelectorAll("a[href]");
        for (const a of links) {
          const href = toAbs(a.getAttribute("href") || a.href || "");
          if (!href) continue;
          const mProdLink = href.match(/haohuo\.jinritemai\.com\/[^\s"'<>]*?[?&]id=(\d{12,22})/i)
            || href.match(/[?&](?:product_id|promotion_id|commodity_id|goods_id)=(\d{12,22})/i)
            || href.match(/\/(?:product|goods|merchandise|detail)\/(?:detail\/)?(\d{12,22})/i);
          if (mProdLink) {
            if (!ctx.product_id) ctx.product_id = mProdLink[1];
            if (!ctx.product_url) ctx.product_url = href;
            const pTxt = cleanText(a.innerText || a.getAttribute("title") || "", 92);
            if (!ctx.product_name && pTxt.length >= 4 && !isGarbageTitle(pTxt)) ctx.product_name = pTxt;
          }
          if (/(?:douyin\.com\/(?:video|note)\/\d+|v\.douyin\.com\/[A-Za-z0-9_-]+|iesdouyin\.com\/share\/video\/\d+)/i.test(href)) {
            ctx.share_url = href;
            if (!ctx.aweme_id) ctx.aweme_id = extractAwemeId(href);
            const at = cleanText(a.innerText || a.getAttribute("title") || "", 90);
            if (!ctx.title && at.length >= 4) ctx.title = at;
          }
          if (!ctx.video_url && isMediaStream(href)) ctx.video_url = stripRangeParams(href);
        }
        const prodIdEl = container.querySelector("[data-product-id], [data-promotion-id], [data-commodity-id], [data-goods-id]");
        if (prodIdEl && !ctx.product_id) {
          const pidAttr = (prodIdEl.getAttribute("data-product-id") || prodIdEl.getAttribute("data-promotion-id") || prodIdEl.getAttribute("data-commodity-id") || prodIdEl.getAttribute("data-goods-id") || "").trim();
          if (/^\d{10,22}$/.test(pidAttr)) ctx.product_id = pidAttr;
        }
        const prodSubEl = container.querySelector('[class*="product-card"], [class*="product-info"], [class*="product-title"], [class*="product-name"], [class*="goods-title"], [class*="goods-info"], [class*="commodity-name"], [class*="merch-title"]');
        if (prodSubEl && !ctx.product_name) {
          const pst = cleanText(prodSubEl.innerText || prodSubEl.textContent, 92);
          if (pst.length >= 4 && !isGarbageTitle(pst)) ctx.product_name = pst.replace(/[¥￥]\s*[\d,.]+.*$/, "").trim();
        }
        const titleEl = container.querySelector('[class*="title"], [class*="desc"], h1, h2, h3, h4');
        if (titleEl) {
          const tt = cleanText(titleEl.innerText || titleEl.textContent, 100);
          if (tt.length >= 3 && !isGarbageTitle(tt)) ctx.title = tt;
        }
        const authorEl = container.querySelector('[class*="author"], [class*="shop"], [class*="nick"], [class*="account"]');
        if (authorEl) {
          const au = cleanText(authorEl.innerText || authorEl.textContent, 45);
          if (au && au.length <= 40) ctx.author_or_shop = au;
        }
      }

      const tbl = readTableMetrics(container.tagName === "TR" ? container : (container.closest ? container.closest("tr") : null));
      if (tbl.title && !ctx.title) ctx.title = tbl.title;
      if (tbl.author && !ctx.author_or_shop) ctx.author_or_shop = tbl.author;
      if (tbl.likes && !ctx.likes) ctx.likes = tbl.likes;
      if (tbl.sales && !ctx.sales_or_cost) ctx.sales_or_cost = tbl.sales;
      if (tbl.play_text && !ctx.play_text) ctx.play_text = tbl.play_text;

      const rawBlob = cleanText(stripInjectedBarText(container.innerText || container.textContent || ""), 520);
      if (!ctx.aweme_id) ctx.aweme_id = extractAwemeId(rawBlob);

      const metricHits = tbl.metrics ? tbl.metrics.slice() : [];
      const rxList = [
        ["高挂车成交", /(?:高挂车成交|挂车成交)[|｜·:：\s]*([¥￥]?\s*[\d,.]+\s*[万wWkK元+]*)/i],
        ["花费", /花费[:：\s]*([¥￥]?\s*[\d,.]+(?:\s*[-~～]\s*[\d,.]+\s*[万wWkK元+]+|\s*[万wWkK元+]+)?)/i],
        ["消耗", /消耗[:：\s]*([¥￥]?\s*[\d,.]+(?:\s*[-~～]\s*[\d,.]+\s*[万wWkK元+]+|\s*[万wWkK元+]+)?)/i],
        ["ROI", /ROI[:：\s]*([\d,.]+)/i],
        ["点击率", /(?:点击率|CTR)[:：\s]*([\d,.]+\s*%)/i],
        ["转化", /(?:转化率|CVR|转化)[:：\s]*([\d,.]+\s*%?)/i],
        ["销售额", /(?:已选类目结算金额|结算金额|总销售额|销售额|GMV|成交金额|成交额)[:：\s]*([¥￥]?\s*[\d,.]+\s*[万wWkK元+]*(?:\s*[-~～]\s*[\d,.]+\s*[万wWkK元+]*)?)/i],
        ["播放", /(?:总播放量|播放量|播放)[:：\s]*([\d,.]+\s*[万wWkK+]+)/i],
        ["曝光", /(?:曝光次数|曝光量|展现量|曝光)[:：\s]*([\d,.]+\s*[万wWkK+]+)/i],
        ["销量", /(?:销量|成交件数|已售)[:：\s]*([\d,.]+\s*[万wWkK件单+]*(?:\s*[-~～]\s*[\d,.]+\s*[万wWkK件单+]*)?)/i],
        ["GPM", /GPM[:：\s]*([¥￥]?\s*[\d,.]+)/i],
        ["点赞", /(?:总点赞量|点赞量|点赞|获赞)[:：\s]*([\d,.]+\s*[万wWkK+]*)/i],
        ["评论", /评论[:：\s]*([\d,.]+\s*[万wWkK+]*)/i],
      ];
      for (const [label, rx] of rxList) {
        const m = rawBlob.match(rx);
        if (m && m[1]) {
          const piece = label + " " + m[1].trim();
          if (!metricHits.some((x) => x.includes(label))) metricHits.push(piece);
          if (!ctx.sales_or_cost && ["高挂车成交", "花费", "消耗", "销售额", "销量"].includes(label)) ctx.sales_or_cost = piece;
          if (!ctx.likes && label === "点赞") ctx.likes = m[1].trim();
          if (!ctx.play_text && (label === "播放" || label === "曝光")) ctx.play_text = m[1].trim();
        }
      }
      const peerBeat = rawBlob.match(/(超\s*[\d.]+\s*%\s*同行)/);
      if (peerBeat && peerBeat[1]) {
        const pb = peerBeat[1].replace(/\s+/g, "");
        if (!metricHits.some((x) => x.includes("同行"))) metricHits.push(pb);
      }
      ctx.metrics_text = metricHits.join(" · ").slice(0, 190);

      if (!ctx.author_or_shop) {
        const am = rawBlob.match(/@([^\s·|｜]{2,24})/);
        if (am) ctx.author_or_shop = am[1];
      }
      const fwProps = readFrameworkRowData(container);
      if (fwProps) {
        for (const fk of ["aweme_id", "video_url", "share_url", "cover_url", "decode_key", "duration", "play_text", "product_id", "product_name", "product_price", "commission_rate", "product_url", "product_cover", "category", "title", "author_or_shop", "sales_or_cost", "likes"]) {
          if (fwProps[fk] && !ctx[fk]) ctx[fk] = fwProps[fk];
        }
        if (Array.isArray(fwProps.qc_risk_tags) && fwProps.qc_risk_tags.length) ctx.qc_risk_tags = fwProps.qc_risk_tags;
      }
      if (!ctx.duration && container.querySelector) {
        const vNodeDur = container.tagName === "VIDEO" ? container : container.querySelector("video");
        if (vNodeDur && Number.isFinite(vNodeDur.duration) && vNodeDur.duration > 0) {
          ctx.duration = Math.round(vNodeDur.duration * 10) / 10;
        }
      }
      if (!ctx.duration && rawBlob) {
        ctx.duration = parseDurationSec(rawBlob, false);
      }
      if (!ctx.product_price && rawBlob) {
        const mPr = rawBlob.match(/[¥￥]\s*(\d+(?:\.\d{1,2})?)/);
        if (mPr && !/(结算|销售额|GMV|花费|消耗)/.test(rawBlob.slice(Math.max(0, mPr.index - 8), mPr.index))) {
          ctx.product_price = mPr[1];
        }
      }
      if (!ctx.commission_rate && rawBlob) {
        const mCr = rawBlob.match(/(?:佣金|高佣|公开佣金)[:：\s]*([\d.]+\s*%)/);
        if (mCr) ctx.commission_rate = mCr[1].replace(/\s+/g, "");
      }
      if (!ctx.product_url && ctx.product_id && /^\d{12,22}$/.test(ctx.product_id) && isByteDancePlat) {
        ctx.product_url = "https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=" + ctx.product_id;
      }

      if (!ctx.aweme_id && ctx.cover_url) ctx.aweme_id = extractAwemeId(ctx.cover_url);
      if (ctx.cover_url && isUiStaticImage(ctx.cover_url)) ctx.cover_url = "";
      if (ctx.title && isGarbageTitle(ctx.title)) ctx.title = "";
      if (!ctx.title && rawBlob) {
        const hlMatch = rawBlob.match(/亮点解析[|｜·:：\s]*([^>＞\n]{3,90})/);
        if (hlMatch && hlMatch[1]) {
          const cleanHl = cleanText(hlMatch[1].replace(/(?:一键跟拍|去跟拍|立即跟拍).*$/, ""), 96);
          if (cleanHl.length >= 3 && !isGarbageTitle(cleanHl)) ctx.title = "亮点解析：" + cleanHl;
        }
      }
      if (!ctx.duration && rawBlob) {
        ctx.duration = parseDurationSec(rawBlob.replace(/00:00\s*\/\s*/, " "), false);
      }
      if (!ctx.title && rawBlob) {
        const lines = stripInjectedBarText(container.innerText || "")
          .split(/\n+/)
          .map((x) => x.replace(/\s+\d{2,4}[\/.-]\d{1,2}(?:[\/.-]\d{1,2})?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?\s*$/, "").trim())
          .filter((x) => x.length >= 4 && !isGarbageTitle(x));
        const firstSeg = (lines[0] || "").trim();
        if (firstSeg.length >= 4 && !isGarbageTitle(firstSeg)) ctx.title = firstSeg.slice(0, 90);
        if (!ctx.author_or_shop && lines.length >= 2 && lines[1].length <= 28 && !isGarbageTitle(lines[1])) {
          ctx.author_or_shop = lines[1].replace(/^@/, "");
        }
      }
      return ctx;
    };

    const bucket = [];
    const safePageFallbackTitle = isGarbageTitle(pageTitle) ? "" : pageTitle;
    const pushCandidate = (item, allowVisualRow = false) => {
      if (!item) return;
      if (item.video_url && isUiGuideStream(item.video_url)) return;
      if (item.video_url && !isMediaStream(item.video_url)) {
        const maybeAid = extractAwemeId(item.video_url);
        if (maybeAid && !item.aweme_id) item.aweme_id = maybeAid;
        item.video_url = "";
      }
      if (item.share_url && isNonVideoActivityLink(item.share_url)) item.share_url = "";
      if (!item.share_url && item.aweme_id) {
        item.share_url = "https://www.douyin.com/video/" + item.aweme_id;
      }
      let cleanT = isGarbageTitle(item.title) ? "" : cleanText(item.title, 110);
      if (!cleanT && item.author_or_shop && !isGarbageTitle(item.author_or_shop)) {
        cleanT = cleanText(item.author_or_shop + " · 爆款带货视频", 110);
      }
      const hasDirectIdOrLink = Boolean(item.video_url || item.share_url || item.aweme_id || item.product_id || item.product_url);
      const hasRealMetricOrContext = Boolean(item.sales_or_cost || item.play_text || item.likes || item.metrics_text || Number(item.duration || 0) > 0 || item.author_or_shop);
      const safeCover = (item.cover_url && !isUiStaticImage(item.cover_url)) ? String(item.cover_url) : "";
      const safeProdCover = (item.product_cover && !isUiStaticImage(item.product_cover)) ? String(item.product_cover) : "";
      const hasVisualRankRow = Boolean(
        allowVisualRow &&
        cleanT &&
        cleanT.length >= 3 &&
        hasRealMetricOrContext &&
        (safeCover || item.author_or_shop)
      );
      if (!hasDirectIdOrLink && !hasVisualRankRow) return;
      const pidClean = String(item.product_id || "");
      let pUrlClean = String(item.product_url || "");
      if (!pUrlClean && /^\d{12,22}$/.test(pidClean) && isByteDancePlat) {
        pUrlClean = "https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=" + pidClean;
      }
      const fallbackTagTitle = item.sales_or_cost ? `${cleanText(item.sales_or_cost, 42)} · 带货灵感视频` : "";
      bucket.push({
        title: cleanT || cleanText(item.product_name || "", 110) || fallbackTagTitle || safePageFallbackTitle || "嗅探爆款视频",
        video_url: stripRangeParams(String(item.video_url || "")),
        share_url: String(item.share_url || ""),
        cover_url: safeCover || safeProdCover,
        decode_key: String(item.decode_key || ""),
        duration: Number(item.duration || 0),
        play_text: cleanText(item.play_text || "", 32),
        product_id: pidClean,
        product_name: cleanText(item.product_name || "", 96),
        product_price: cleanText(item.product_price || "", 24),
        commission_rate: cleanText(item.commission_rate || "", 20),
        product_url: pUrlClean,
        product_cover: String(item.product_cover || ""),
        category: cleanText(item.category || "", 28),
        qc_risk_tags: Array.isArray(item.qc_risk_tags) ? item.qc_risk_tags : [],
        metrics_text: cleanText(item.metrics_text || "", 190),
        likes: cleanText(item.likes || "", 32),
        sales_or_cost: cleanText(item.sales_or_cost || "", 56),
        author_or_shop: cleanText(item.author_or_shop || "", 48),
        aweme_id: String(item.aweme_id || ""),
      });
    };

    const allApiBuckets = [];
    const seenBucketObjs = new Set();
    for (const srcArr of [window.__GUASHOP_RANK_BUCKETS__, window.__GUASHOP_API_BUCKETS__]) {
      if (Array.isArray(srcArr)) {
        for (const entry of srcArr) {
          if (entry && entry.data && !seenBucketObjs.has(entry.data)) {
            seenBucketObjs.add(entry.data);
            allApiBuckets.push(entry);
          }
        }
      }
    }
    if (allApiBuckets.length) {
      const walkJson = (node, depth) => {
        if (!node || depth > 15) return;
        if (Array.isArray(node)) {
          for (const sub of node) walkJson(sub, depth + 1);
          return;
        }
        if (typeof node === "object") {
          const manyHits = extractManyFromRecord(node);
          if (manyHits.length > 1) {
            for (const mh of manyHits) {
              if (mh && (mh.video_url || mh.aweme_id || mh.share_url || mh.product_id)) {
                pushCandidate(mh, false);
              }
            }
            return;
          }
          if (manyHits.length === 1) {
            const hit = manyHits[0];
            if (hit && (hit.video_url || hit.aweme_id || (hit.title && (hit.cover_url || hit.sales_or_cost || hit.play_text)))) {
              pushCandidate(hit, true);
            }
          }
          for (const k of Object.keys(node)) {
            if (k === "headers" || k === "extra") continue;
            const v = node[k];
            if (v && typeof v === "object") walkJson(v, depth + 1);
          }
        }
      };
      for (const entry of allApiBuckets) {
        walkJson(entry.data, 0);
      }
    }

    // (a0) React Fiber / Vue Table `dataSource` & `data` memory harvester (works even on tabs opened before XHR hook!)
    if (!isOwnShopOverviewPage) {
      const tableHosts = Array.from(
        document.querySelectorAll('[class*="auxo-table"], [class*="rc-table"], [class*="arco-table"], [class*="semi-table"], [class*="ant-table"], [class*="byted-table"], [class*="dora-table"], [class*="compass-table"], table, tbody')
      );
      for (const thost of tableHosts) {
        const dsHits = readFrameworkRowDataMulti(thost);
        for (const dh of dsHits) {
          pushCandidate(dh, true);
        }
      }
    }

    // (a) All <video> elements
    const videoEls = Array.from(document.querySelectorAll("video"));
    const blobCardIndexes = [];
    for (const v of videoEls) {
      if (v.closest && (v.closest(".js-idea-creative-item") || v.closest(".tad-video-preview"))) continue;
      const card = findContainer(v);
      const ctx = parseCardContext(card);
      let vSrc = toAbs(v.currentSrc || v.src || "");
      if (!vSrc) {
        const sEl = v.querySelector("source[src]");
        if (sEl) vSrc = toAbs(sEl.getAttribute("src") || sEl.src || "");
      }
      if (vSrc) ctx.video_url = stripRangeParams(vSrc);
      const poster = toAbs(v.getAttribute("poster") || v.poster || "");
      if (poster && !ctx.cover_url) ctx.cover_url = poster;
      if (!ctx.aweme_id) ctx.aweme_id = extractAwemeId(pageUrl);
      if (!ctx.video_url && !ctx.share_url && !ctx.aweme_id) {
        blobCardIndexes.push(ctx);
      } else {
        pushCandidate(ctx);
      }
    }

    // (b) All Douyin links & data-* attributes
    const linkAndDataEls = Array.from(
      document.querySelectorAll('a[href], [data-aweme-id], [data-video-url], [data-item-id]')
    );
    for (const el of linkAndDataEls) {
      const href = el.tagName === "A" ? toAbs(el.getAttribute("href") || el.href || "") : "";
      if (href && isNonVideoActivityLink(href)) continue;
      const dAweme = (el.getAttribute("data-aweme-id") || el.getAttribute("data-item-id") || "").trim();
      const dVideo = toAbs(el.getAttribute("data-video-url") || "");
      const matchedShare = /(?:douyin\.com\/(?:video|note)\/\d+|v\.douyin\.com\/[A-Za-z0-9_-]+|iesdouyin\.com\/share\/video\/\d+)/i.test(href);
      const matchedStream = isMediaStream(href) || isMediaStream(dVideo);
      const matchedId = /^\d{15,22}$/.test(dAweme) ? dAweme : extractAwemeId(href);
      if (!matchedShare && !matchedStream && !matchedId) continue;

      const card = findContainer(el);
      const ctx = parseCardContext(card);
      if (matchedId && !ctx.aweme_id) ctx.aweme_id = matchedId;
      if (matchedShare && !ctx.share_url) ctx.share_url = href;
      if (dVideo && !ctx.video_url) ctx.video_url = stripRangeParams(dVideo);
      else if (isMediaStream(href) && !ctx.video_url) ctx.video_url = stripRangeParams(href);
      pushCandidate(ctx);
    }

    // (c) Table rows & creative/rank/video cards (including Fxg Short-Video Ops / Compass Content TOP200 / Talent TOP20 / Qianchuan / Buyin / Kuaishou / WeChat / Chanmama)
    if (!isOwnShopOverviewPage) {
      const rowSelectors = 'tbody tr, [class*="auxo-table-tr"], [class*="arco-table-tr"], [class*="semi-table-row"], [class*="ant-table-row"], [class*="rank-item"], [class*="material-card"], [class*="creative-card"], [class*="video-card"], [class*="videoCard"], [class*="VideoCard"], [class*="video-item"], [class*="videoItem"], [class*="VideoItem"], [class*="shortVideoCard"], [class*="shortVideoItem"], [class*="short-video-card"], [class*="short-video-item"], [class*="inspirationCard"], [class*="InspirationCard"], [class*="caseCard"], [class*="CaseCard"], [class*="scriptCard"], [class*="creative-item"], [class*="list-item"]';
      for (const row of Array.from(document.querySelectorAll(rowSelectors))) {
        if (row.closest && row.closest("thead")) continue;
        if (
          (row.classList && (row.classList.contains("js-idea-creative-item") || row.classList.contains("tad-video-preview"))) ||
          (row.closest && (row.closest(".js-idea-creative-item") || row.closest(".tad-video-preview")))
        ) continue;
        // Skip nested mini-elements inside a table row when we process the parent `<tr>` directly
        if (row.tagName !== "TR" && row.closest && row.closest("tbody tr")) continue;

        const fwMany = readFrameworkRowDataMulti(row);
        const rowTbl = readTableMetrics(row.tagName === "TR" ? row : (row.closest ? row.closest("tr") : null));
        if (fwMany.length > 1) {
          fwMany.forEach((fItem, fIdx) => {
            if (!fItem.video_url && !fItem.aweme_id && !fItem.share_url && !fItem.product_id) return;
            if (!fItem.author_or_shop && rowTbl.author) fItem.author_or_shop = rowTbl.author;
            if (!fItem.sales_or_cost && rowTbl.sales) fItem.sales_or_cost = rowTbl.sales;
            if (!fItem.metrics_text && rowTbl.metrics && rowTbl.metrics.length) fItem.metrics_text = rowTbl.metrics.join(" · ");
            if (!fItem.title || isGarbageTitle(fItem.title)) {
              fItem.title = (fItem.author_or_shop || "榜单达人") + " · TOP爆款短视频 #" + (fIdx + 1);
            }
            pushCandidate(fItem, false);
          });
          continue;
        }

        // Multi-thumbnail creator row: ONLY ingest thumbnails that expose a real resolvable aweme_id (never video-less static preview images!)
        if (row.tagName === "TR" && row.children && row.children.length >= 3) {
          const tds = Array.from(row.children);
          const thumbUrls = [];
          for (let ci = Math.min(2, tds.length - 1); ci < tds.length; ci++) {
            const cell = tds[ci];
            for (const img of Array.from(cell.querySelectorAll("img"))) {
              const u = toAbs(img.currentSrc || img.src || img.getAttribute("data-src") || "");
              const w = Number(img.naturalWidth || img.width || 0);
              if (u && !isUiStaticImage(u) && (w === 0 || w >= 24) && !thumbUrls.includes(u)) {
                thumbUrls.push(u);
              }
            }
            for (const bgEl of Array.from(cell.querySelectorAll('[style*="background"], [class*="cover"], [class*="thumb"], [class*="video"]'))) {
              const bu = extractBgImageUrl(bgEl);
              if (bu && !isUiStaticImage(bu) && !thumbUrls.includes(bu)) thumbUrls.push(bu);
            }
          }
          const resolvableThumbs = thumbUrls.map((cu) => ({ cu, aid: extractAwemeId(cu) })).filter((x) => Boolean(x.aid));
          if (resolvableThumbs.length >= 1 && !rowTbl.title) {
            const creatorLbl = rowTbl.author || "上榜带货达人";
            resolvableThumbs.forEach((entry, tIdx) => {
              pushCandidate({
                title: `${creatorLbl} · TOP爆款短视频 #${tIdx + 1}`,
                video_url: "",
                share_url: `https://www.douyin.com/video/${entry.aid}`,
                cover_url: entry.cu,
                decode_key: "",
                play_text: "",
                product_id: "",
                product_name: creatorLbl,
                product_price: "",
                product_cover: "",
                category: "",
                qc_risk_tags: [],
                metrics_text: (rowTbl.metrics || []).join(" · "),
                likes: rowTbl.likes || "",
                sales_or_cost: rowTbl.sales || "",
                author_or_shop: creatorLbl,
                aweme_id: entry.aid,
              }, false);
            });
            continue;
          }
          if (thumbUrls.length >= 2 && !rowTbl.title) {
            // Pure multi-image shop summary row without any video stream or aweme_id — skip instead of polluting radar with empty preview cards
            continue;
          }
        }

        const ctx = parseCardContext(row);
        if (ctx.aweme_id || ctx.video_url || ctx.share_url) {
          pushCandidate(ctx, false);
        } else if (
          ctx.title &&
          ctx.title.length >= 3 &&
          !isGarbageTitle(ctx.title) &&
          (ctx.sales_or_cost || ctx.play_text || ctx.likes || ctx.metrics_text || Number(ctx.duration || 0) > 0 || ctx.author_or_shop) &&
          (ctx.cover_url || ctx.author_or_shop)
        ) {
          pushCandidate(ctx, true);
        }
      }

      // (c2) Zero-Reflow Semantic Flex-Card Scanner for Buyin (`爆款视频`) & Fxg 抖店后台 (`短视频运营 / 高挂车成交 / 亮点解析 / 一键跟拍` CSS-Module div cards!)
      const isFxgShortVideoOps = host.includes("fxg.jinritemai.com") && /content-tool|short-video/i.test(pageUrl);
      const flexSignalRx = isFxgShortVideoOps
        ? /(一键跟拍|去跟拍|立即跟拍|亮点解析|高挂车成交|挂车成交|总播放量|播放量|观看次数|观看量|已选类目结算金额|新增结算金额|用户支付金额|成交金额|订单金额|完播率|互动率|查看脚本|脚本拆解)/
        : /(总播放量|已选类目结算金额|新增结算金额|用户支付金额)/;
      const flexSignalGlobalRx = isFxgShortVideoOps
        ? /一键跟拍|去跟拍|立即跟拍|亮点解析|高挂车成交|总播放量|播放量|观看次数|已选类目结算金额|用户支付金额|成交金额|完播率|查看脚本/g
        : /总播放量|已选类目结算金额|用户支付金额/g;
      if (host.includes("fxg.jinritemai.com") || host.includes("buyin.jinritemai.com")) {
        const divCards = Array.from(document.querySelectorAll("div"));
        for (const dc of divCards) {
          const chCnt = dc.children ? dc.children.length : 0;
          if (chCnt < 2 || chCnt > 14) continue;
          // Use zero-reflow `textContent` first so we NEVER trigger layout thrashing on 5,000+ unrelated divs!
          const fastTc = String(dc.textContent || "");
          if (fastTc.length < 10 || fastTc.length > 820) continue;
          if (!flexSignalRx.test(fastTc)) continue;
          const labelHits = fastTc.match(flexSignalGlobalRx);
          if (labelHits && labelHits.length) {
            const freq = {};
            let maxSame = 0;
            for (const lh of labelHits) {
              freq[lh] = (freq[lh] || 0) + 1;
              if (freq[lh] > maxSame) maxSame = freq[lh];
            }
            if (maxSame >= 2) continue; // skip outer wrapper holding 2+ sibling video cards
          }
          if (dc.querySelectorAll && dc.querySelectorAll("video").length >= 2) continue;

          const fwHits = readFrameworkRowDataMulti(dc);
          if (fwHits.length > 0) {
            fwHits.forEach((fh) => pushCandidate(fh, true));
            continue;
          }

          const vidNode = dc.querySelector("video");
          let cardVideoUrl = "";
          let cardDur = 0;
          let vidPoster = "";
          if (vidNode) {
            cardVideoUrl = toAbs(vidNode.currentSrc || vidNode.src || "");
            if (!cardVideoUrl) {
              const sNode = vidNode.querySelector("source[src]");
              if (sNode) cardVideoUrl = toAbs(sNode.getAttribute("src") || sNode.src || "");
            }
            if (cardVideoUrl) cardVideoUrl = stripRangeParams(cardVideoUrl);
            vidPoster = toAbs(vidNode.getAttribute("poster") || vidNode.poster || "");
            if (vidPoster && isUiStaticImage(vidPoster)) vidPoster = "";
            if (Number.isFinite(vidNode.duration) && vidNode.duration > 0) {
              cardDur = Math.round(vidNode.duration * 10) / 10;
            }
          }

          const imgs = Array.from(dc.querySelectorAll("img"))
            .map((im) => ({
              el: im,
              url: toAbs(im.currentSrc || im.src || im.getAttribute("data-src") || ""),
              w: Number(im.naturalWidth || im.width || im.clientWidth || 0),
              h: Number(im.naturalHeight || im.height || im.clientHeight || 0),
            }))
            .filter((x) => x.url && !isUiStaticImage(x.url));
          imgs.sort((a, b) => (b.h * 2 + b.w) - (a.h * 2 + a.w));
          let coverUrl = (imgs.length ? imgs[0].url : "") || vidPoster;
          if (!coverUrl) {
            coverUrl = extractBgImageUrl(dc, false);
            if (!coverUrl) {
              for (const bn of Array.from(dc.querySelectorAll('[style*="background"], [class*="cover"], [class*="Cover"], [class*="poster"], [class*="Poster"], [class*="thumb"], [class*="Thumb"]')).slice(0, 5)) {
                const bu = extractBgImageUrl(bn, true);
                if (bu) { coverUrl = bu; break; }
              }
            }
          }
          // Reject inner text-only child wrapper inside a card so we only match the complete card holding the visual media!
          if (!coverUrl && !cardVideoUrl) continue;

          const txt = stripInjectedBarText(dc.innerText || fastTc);
          const prodImgObj = imgs.length >= 2 ? imgs.find((im, idx) => idx > 0 && !/(avatar|author|user)/i.test(im.url)) : null;
          const prodImgUrl = prodImgObj ? prodImgObj.url : "";

          let subProdName = "";
          let subProdId = "";
          let subProdUrl = "";
          let subProdPrice = "";
          for (const aEl of Array.from(dc.querySelectorAll("a[href]"))) {
            const ah = toAbs(aEl.getAttribute("href") || aEl.href || "");
            const mp = ah.match(/(?:haohuo\.jinritemai\.com\/[^\s"'<>]*?[?&]id=|[?&](?:product_id|promotion_id|commodity_id)=)(\d{12,22})/i);
            if (mp) {
              subProdId = mp[1];
              subProdUrl = ah;
              const at = cleanText(aEl.innerText || aEl.getAttribute("title") || "", 92);
              if (at.length >= 4 && !isGarbageTitle(at)) subProdName = at;
              break;
            }
          }
          if (prodImgObj && prodImgObj.el) {
            let pBox = prodImgObj.el.parentElement;
            for (let up = 0; up < 3 && pBox && pBox !== dc; up++) {
              const pTxt = cleanText(pBox.textContent || "", 120);
              if (pTxt && pTxt.length >= 4 && pTxt.length <= 105 && !/(总播放量|已选类目结算金额|高挂车成交|亮点解析)/.test(pTxt)) {
                const pm = pTxt.match(/[¥￥]\s*(\d+(?:\.\d{1,2})?)/);
                if (pm && !subProdPrice) subProdPrice = pm[1];
                const cleanedPn = pTxt.replace(/[¥￥]\s*\d+(?:\.\d{1,2})?.*$/, "").replace(/^(?:同款商品|关联商品|带货商品)[:：\s]*/, "").trim();
                if (cleanedPn.length >= 4 && !isGarbageTitle(cleanedPn)) {
                  subProdName = cleanedPn;
                  const subFw = readFrameworkRowData(pBox);
                  if (subFw) {
                    if (subFw.product_id && !subProdId) subProdId = subFw.product_id;
                    if (subFw.product_url && !subProdUrl) subProdUrl = subFw.product_url;
                    if (subFw.product_name) subProdName = subFw.product_name;
                  }
                  break;
                }
              }
              pBox = pBox.parentElement;
            }
          }

          const lines = txt
            .split(/\n+/)
            .map((s) => s.trim())
            .filter((s) => s.length >= 2 && !isGarbageTitle(s));
          if (!lines.length && !cardVideoUrl) continue;

          const blob = lines.join(" · ");
          const mCartGmv = blob.match(/(?:高挂车成交|挂车成交)[|｜·:：\s]*([¥￥]?\s*[\d,.]+\s*[万wWkK元+]*(?:\s*[-~～]\s*[¥￥]?\s*[\d,.]+\s*[万wWkK元+]*)?)/i);
          const mGmv = blob.match(/(?:已选类目结算金额|新增结算金额|结算金额|用户支付金额|成交金额|订单金额|GMV)[·:：\s]*([¥￥]?\s*[\d,.]+\s*[万wWkK元+]*(?:\s*[-~～]\s*[¥￥]?\s*[\d,.]+\s*[万wWkK元+]*)?)/i);
          const mPlay = blob.match(/(?:总播放量|新增播放量|播放量|观看次数|观看量)[·:：\s]*([\d,.]+\s*[万wWkK+]*(?:\s*[-~～]\s*[\d,.]+\s*[万wWkK+]*)?)/);
          const mLike = blob.match(/(?:总点赞量|点赞量|点赞数|获赞)[·:：\s]*([\d,.]+\s*[万wWkK+]*)/);
          const mFinish = blob.match(/(?:完播率|互动率)[·:：\s]*([\d,.]+\s*%)/);
          const mHighlight = blob.match(/亮点解析[|｜·:：\s]*([^·>＞\n]{3,95})/);

          let titleLine = "";
          if (mHighlight && mHighlight[1]) {
            const cleanHl = cleanText(mHighlight[1].replace(/(?:一键跟拍|去跟拍|立即跟拍).*$/, ""), 96);
            if (cleanHl.length >= 3 && !isGarbageTitle(cleanHl)) {
              titleLine = "亮点解析：" + cleanHl;
            }
          }
          if (!titleLine) {
            titleLine = lines.find((l) => l.length >= 4 && !/^(高挂车成交|挂车成交|亮点解析|总播放量|播放量|观看次数|已选类目|成交金额|完播率|互动率|总点赞量|\d{2}:\d{2}|\d{4}[\/-]\d{2}[\/-]\d{2}|LV\d)/i.test(l)) || "";
          }
          const salesPiece = mCartGmv
            ? `高挂车成交 ${mCartGmv[1].trim()}`
            : (mGmv ? `成交/结算 ${mGmv[1].trim()}` : "");
          if (!titleLine && salesPiece) {
            titleLine = `${salesPiece} · 抖店短视频灵感`;
          }
          const authorLine = (!titleLine.startsWith("亮点解析："))
            ? lines.find((l) => l !== titleLine && l.length >= 2 && l.length <= 26 && !/^(高挂车成交|挂车成交|亮点解析|总播放量|已选类目|总点赞量|\d|¥|￥|\|)/.test(l))
            : "";
          if (!subProdName) {
            const tsIdx = lines.findIndex((l) => /\d{4}[\/-]\d{2}[\/-]\d{2}/.test(l));
            if (tsIdx >= 0) {
              for (let li = tsIdx + 1; li < lines.length; li++) {
                const candLn = lines[li];
                if (/^(总播放量|已选类目|新增结算|总点赞|用户支付|\d+(\.\d+)?[万wW+%]|\d+分\d+秒)/.test(candLn)) break;
                if (candLn.length >= 5 && candLn !== titleLine && candLn !== authorLine) {
                  subProdName = candLn.replace(/[¥￥]\s*\d+(?:\.\d{1,2})?.*$/, "").trim();
                  break;
                }
              }
            }
          }
          if (!subProdUrl && /^\d{12,22}$/.test(subProdId)) {
            subProdUrl = "https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=" + subProdId;
          }
          const durParsed = cardDur || parseDurationSec(blob.replace(/00:00\s*\/\s*/, " "), false);
          if ((titleLine && !isGarbageTitle(titleLine)) || cardVideoUrl) {
            pushCandidate(
              {
                title: (titleLine || "抖店短视频运营 · 爆款灵感视频").slice(0, 110),
                video_url: cardVideoUrl,
                share_url: "",
                cover_url: coverUrl,
                decode_key: "",
                duration: durParsed,
                play_text: mPlay ? mPlay[1].trim() : "",
                product_id: subProdId,
                product_name: subProdName.slice(0, 96),
                product_price: subProdPrice,
                product_url: subProdUrl,
                product_cover: prodImgUrl,
                category: "",
                qc_risk_tags: [],
                metrics_text: [
                  salesPiece,
                  mPlay ? `播放 ${mPlay[1].trim()}` : "",
                  mLike ? `赞 ${mLike[1].trim()}` : "",
                  mFinish ? `完播 ${mFinish[1].trim()}` : "",
                ].filter(Boolean).join(" · "),
                likes: mLike ? mLike[1].trim() : "",
                sales_or_cost: salesPiece,
                author_or_shop: (authorLine || "").replace(/\s*LV\d+.*$/i, "").trim(),
                aweme_id: extractAwemeId(coverUrl) || extractAwemeId(cardVideoUrl),
              },
              true
            );
          }
        }
      }

      // (c3) Buyin Picking Square (`选品广场`) & Compass Product Ranking (`商品榜单`) pure merchandise card scanner
      if (host.includes("buyin.jinritemai.com") || host.includes("compass.jinritemai.com") || host.includes("chanmama.com")) {
        const prodCards = Array.from(document.querySelectorAll('[class*="merch-card"], [class*="goods-card"], [class*="product-card"], [class*="commodity-card"], [class*="goods-item"], [class*="product-item"]'));
        for (const pc of prodCards) {
          const fwP = readFrameworkRowData(pc);
          if (fwP && (fwP.product_id || fwP.product_name || fwP.title)) {
            pushCandidate(fwP, true);
            continue;
          }
          const pTxt = String(pc.innerText || "").trim();
          if (pTxt.length < 10 || pTxt.length > 500 || !/[¥￥]\s*\d/.test(pTxt)) continue;
          const pImg = pc.querySelector("img");
          const pImgUrl = pImg ? toAbs(pImg.currentSrc || pImg.src || pImg.getAttribute("data-src") || "") : "";
          if (!pImgUrl) continue;
          const pLines = pTxt.split(/\n+/).map((s) => s.trim()).filter((s) => s.length >= 2 && !isGarbageTitle(s));
          const pNameLine = pLines.find((l) => l.length >= 6 && !/^[¥￥\d%+.\-\s]+$/.test(l) && !/^(佣金|公开佣金|月销|销量|带货达人|加入选品)/.test(l));
          if (!pNameLine) continue;
          const mP = pTxt.match(/[¥￥]\s*(\d+(?:\.\d{1,2})?)/);
          const mC = pTxt.match(/(?:佣金|高佣)[:：\s]*([\d.]+\s*%)/);
          const mS = pTxt.match(/(?:销量|已售|月销|销售额|结算金额)[:：\s]*([\d,.]+\s*[万wWkK+件单]*)/);
          let pidFound = "";
          let purlFound = "";
          const aHit = pc.querySelector("a[href]");
          if (aHit) {
            const ah = toAbs(aHit.getAttribute("href") || aHit.href || "");
            const mp = ah.match(/(?:[?&](?:id|product_id|promotion_id)=|\/detail\/)(\d{12,22})/i);
            if (mp) { pidFound = mp[1]; purlFound = ah; }
          }
          pushCandidate({
            title: pNameLine.slice(0, 100),
            cover_url: pImgUrl,
            product_cover: pImgUrl,
            product_id: pidFound,
            product_name: pNameLine.slice(0, 96),
            product_price: mP ? mP[1] : "",
            commission_rate: mC ? mC[1].replace(/\s+/g, "") : "",
            product_url: purlFound || (pidFound ? ("https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=" + pidFound) : ""),
            sales_or_cost: mS ? ("销量 " + mS[1].trim()) : "",
            metrics_text: [mP ? ("¥" + mP[1]) : "", mC ? ("佣金 " + mC[1].trim()) : "", mS ? ("销量 " + mS[1].trim()) : ""].filter(Boolean).join(" · "),
          }, true);
        }
      }

      // (c4) Tencent Ads Creative+ (`admuse.qq.com` inside `ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION`) `.js-idea-creative-item` & `.tad-video-preview` scanner
      if (host.includes("admuse.qq.com") || host.includes("ad.qq.com")) {
        const admuseCards = Array.from(document.querySelectorAll(".js-idea-creative-item, .tad-video-preview"));
        const seenCards = new Set();
        for (const rawCard of admuseCards) {
          const card = (rawCard.closest && (rawCard.closest(".js-idea-creative-item") || rawCard.closest(".tad-video-preview"))) || rawCard;
          if (!card || seenCards.has(card)) continue;
          seenCards.add(card);
          const vidEl = card.querySelector("video");
          let rawVSrc = vidEl ? (vidEl.currentSrc || vidEl.src || "") : "";
          if (!rawVSrc && vidEl) {
            const sEl = vidEl.querySelector("source[src]");
            if (sEl) rawVSrc = sEl.getAttribute("src") || sEl.src || "";
          }
          const directMp4 = decodeTencentSvpUrl(rawVSrc);
          let durVal = vidEl && Number.isFinite(vidEl.duration) && vidEl.duration > 0 ? Math.round(vidEl.duration * 10) / 10 : 0;
          if (!durVal) {
            const totalTimeEl = card.querySelector(".control-bar__time--total");
            if (totalTimeEl) durVal = parseDurationSec(totalTimeEl.innerText || totalTimeEl.textContent);
          }
          if (!durVal) {
            const topBadges = Array.from(card.querySelectorAll("div, span")).map((n) => String(n.innerText || "").trim());
            const mmss = topBadges.find((t) => /^\d{2}:\d{2}$/.test(t) && t !== "00:00" && !/^1[0-9]:\d{2}$/.test(t));
            if (mmss) durVal = parseDurationSec(mmss);
          }
          const captionEl = card.querySelector(".tad-video-preview-text-elli-inner-text, .tad-video-preview-text-elli");
          const promoTitleEl = card.querySelector(".tad-video-preview-promotion-contract-title");
          const promoDescEl = card.querySelector(".tad-video-preview-promotion-desc-text");
          const shopEl = card.querySelector(".tad-video-preview-creative-info-name-text, .tad-video-preview-creative-info-name");
          const promoImgEl = card.querySelector("img.tad-video-preview-promotion-contract-pic-inner");

          const rawCap = cleanText(captionEl ? (captionEl.innerText || captionEl.textContent) : "", 115);
          const captionTxt = isGarbageTitle(rawCap) ? "" : rawCap;
          const promoTitle = cleanText(promoTitleEl ? promoTitleEl.innerText : "", 70);
          const promoDesc = cleanText(promoDescEl ? promoDescEl.innerText : "", 80);
          const shopName = cleanText(shopEl ? shopEl.innerText : "", 45);
          const prodFull = cleanText(promoDesc || promoTitle, 90);

          const rawProdCover = promoImgEl ? toAbs(promoImgEl.currentSrc || promoImgEl.src || "") : "";
          const prodCover = (rawProdCover.includes("8uRFjYyt") || rawProdCover.includes("wxsnsencsvp.wxs.qq.com")) ? "" : rawProdCover;
          const vPoster = vidEl ? toAbs((typeof vidEl.getAttribute === "function" ? vidEl.getAttribute("poster") : "") || vidEl.poster || "") : "";
          const mainCover = (vPoster && !vPoster.includes("8uRFjYyt") && !vPoster.includes("wxsnsencsvp.wxs.qq.com")) ? vPoster : "";
          const rawTxt = String(card.innerText || "");
          const mScore = rawTxt.match(/综合得分\s*([\d.]+)/);
          const scoreTxt = mScore ? `综合得分 ${mScore[1]}` : "视频号优选创意";

          if (directMp4 || (prodFull && (mainCover || prodCover))) {
            pushCandidate({
              title: captionTxt || prodFull || (shopName ? `${shopName} · 视频号跑量创意` : "腾讯Creative+视频号素材"),
              video_url: directMp4,
              share_url: "",
              cover_url: mainCover,
              duration: durVal,
              product_name: prodFull,
              product_cover: prodCover,
              product_url: "",
              sales_or_cost: scoreTxt,
              metrics_text: scoreTxt,
              author_or_shop: shopName || "腾讯视频号广告主",
            }, Boolean(directMp4));
          }
        }
      }
    }

    // (d) Performance resource stream entries (.mp4 / douyinvod / bytevcloudcdn / v26-web / v3-web)
    const perfStreams = [];
    const seenPerfPaths = new Set();
    if (typeof performance !== "undefined" && performance.getEntriesByType) {
      for (const entry of performance.getEntriesByType("resource")) {
        const name = String((entry && entry.name) || "");
        if (!isMediaStream(name) || isUiGuideStream(name)) continue;
        const cleaned = stripRangeParams(name);
        let dedupKey = cleaned;
        try {
          const uo = new URL(cleaned);
          dedupKey = uo.origin + uo.pathname;
        } catch (_) {}
        if (seenPerfPaths.has(dedupKey)) continue;
        seenPerfPaths.add(dedupKey);
        perfStreams.push(cleaned);
      }
    }

    // Pair MSE blob <video> cards with captured performance streams when possible
    let perfCursor = 0;
    for (const orphanCtx of blobCardIndexes) {
      if (perfCursor < perfStreams.length) {
        orphanCtx.video_url = perfStreams[perfCursor++];
        pushCandidate(orphanCtx);
      }
    }
    const pageAweme = extractAwemeId(pageUrl);
    if (!isOwnShopOverviewPage && !isOfficialPromoPage && pageAweme) {
      for (; perfCursor < perfStreams.length; perfCursor++) {
        const streamUrl = perfStreams[perfCursor];
        if (isUiGuideStream(streamUrl)) continue;
        pushCandidate({
          title: safePageFallbackTitle || "抖音单页带货视频",
          video_url: streamUrl,
          share_url: "https://www.douyin.com/video/" + pageAweme,
          cover_url: "",
          metrics_text: "",
          likes: "",
          sales_or_cost: "",
          author_or_shop: "",
          aweme_id: extractAwemeId(streamUrl) || pageAweme,
        });
      }
    }

    // Deduplicate items across API buckets + DOM cards while merging richer fields
    const mergedItems = [];
    const indexMap = new Map();
    const normUrlKey = (u) => {
      if (!u) return "";
      try {
        const p = new URL(u);
        return p.origin + p.pathname;
      } catch (_) {
        return String(u).split("?")[0];
      }
    };
    const keysForItem = (it) => {
      const ks = [];
      if (it.aweme_id) ks.push("aweme:" + it.aweme_id);
      if (it.share_url) ks.push("share:" + it.share_url.split("?")[0]);
      if (it.video_url) ks.push("vid:" + normUrlKey(it.video_url));
      if (it.cover_url) ks.push("cov:" + normUrlKey(it.cover_url));
      if (it.title && it.title.length >= 6 && it.title !== pageTitle && it.title !== "页面媒体流视频" && it.title !== "嗅探爆款视频") {
        ks.push("ttl:" + it.title);
      }
      return ks.length ? ks : ["fallback:" + (it.title || String(mergedItems.length))];
    };

    for (const it of bucket) {
      const ks = keysForItem(it);
      let prev = null;
      const itVidKey = normUrlKey(it.video_url);
      for (const k of ks) {
        if (indexMap.has(k)) {
          const candPrev = indexMap.get(k);
          const prevVidKey = normUrlKey(candPrev && candPrev.video_url);
          // Never merge two distinct video streams just because they share a title, cover, or generic URL
          if (itVidKey && prevVidKey && itVidKey !== prevVidKey && !k.startsWith("aweme:")) {
            continue;
          }
          prev = candPrev;
          break;
        }
      }
      if (!prev) {
        mergedItems.push(it);
        for (const k of ks) indexMap.set(k, it);
      } else {
        for (const f of ["video_url", "share_url", "cover_url", "decode_key", "play_text", "product_id", "product_name", "product_price", "commission_rate", "product_url", "product_cover", "category", "metrics_text", "likes", "sales_or_cost", "author_or_shop", "aweme_id"]) {
          if (!prev[f] && it[f]) prev[f] = it[f];
        }
        if ((!prev.duration || prev.duration <= 0) && it.duration > 0) {
          prev.duration = it.duration;
        }
        if (Array.isArray(it.qc_risk_tags) && it.qc_risk_tags.length && (!prev.qc_risk_tags || !prev.qc_risk_tags.length)) {
          prev.qc_risk_tags = it.qc_risk_tags;
        }
        if ((!prev.title || prev.title === pageTitle || prev.title === "页面媒体流视频" || prev.title === "嗅探爆款视频") && it.title && it.title !== pageTitle) {
          prev.title = it.title;
        }
        for (const k of keysForItem(prev)) indexMap.set(k, prev);
      }
    }

    return JSON.stringify({
      page_url: pageUrl,
      page_title: pageTitle,
      platform_guess: platformGuess,
      items: mergedItems,
    });
  } catch (err) {
    return JSON.stringify({
      page_url: String((typeof location !== "undefined" && location.href) || ""),
      page_title: String((typeof document !== "undefined" && document.title) || ""),
      platform_guess: "douyin",
      items: [],
      error: String((err && err.message) || err || "sniffer_error"),
    });
  }
})()"""


def get_api_interceptor_js() -> str:
    """Return DocumentCreation XHR/Fetch interceptor hook script."""
    return _API_INTERCEPTOR_HOOK_JS


def get_browser_sniffer_js() -> str:
    """Return self-contained JavaScript IIFE for passive DOM & performance video sniffing."""
    return _BROWSER_SNIFFER_JS


EXTERNAL_OVERLAY_VERSION = "20261218_v13"

_EXTERNAL_OVERLAY_TEMPLATE_JS = r"""(() => {
  try {
    try { __API_HOOK_EXPR__; } catch (_) {}
    const KNOWN_PORT = Number(__LIVE_PORT__ || 0);
    if (KNOWN_PORT > 0) window.__GUASHOP_LIVE_PORT__ = KNOWN_PORT;
    const OVERLAY_VER = "__OVERLAY_VER__";
    const DEFAULT_AUTO_HARVEST = Boolean(__AUTO_HARVEST_DEFAULT__);
    const hostLower = String(location.hostname || "").toLowerCase();
    const isTopWindow = (window === window.top);
    const isAdmuseSubframe = (!isTopWindow && hostLower.includes("admuse.qq.com"));
    if ((!isTopWindow && !isAdmuseSubframe) || window.__GUASHOP_EXT_OVERLAY_VER__ === OVERLAY_VER) return "already_mounted";
    const u0 = String(location.href || "");
    if (/^(about:|chrome:|edge:|devtools:)/i.test(u0)) return "skip_internal";
    // Skip injecting the harvesting capsule onto 1688 wholesale sourcing pages or JiChuang (`aic.oceanengine.com`)
    if (/(?:^|\.)(?:1688|taobao|tmall|alipay)\.com$/i.test(hostLower) || hostLower.includes("aic.oceanengine.com")) return "skip_non_target";

    const wasMountedBefore = Boolean(window.__GUASHOP_EXT_OVERLAY_MOUNTED__);
    const myInstanceId = "ov_" + OVERLAY_VER + "_" + Date.now();
    window.__GUASHOP_EXT_OVERLAY_ACTIVE_INSTANCE__ = myInstanceId;
    window.__GUASHOP_EXT_OVERLAY_MOUNTED__ = true;
    window.__GUASHOP_EXT_OVERLAY_VER__ = OVERLAY_VER;
    if (wasMountedBefore && typeof document !== "undefined") {
      for (const oldId of ["guashop-ext-floating-dock", "guashop-shadow-hud-host"]) {
        const oldNode = document.getElementById(oldId);
        if (oldNode && oldNode.parentNode) oldNode.parentNode.removeChild(oldNode);
      }
    }
    window.__GUASHOP_BUILTIN_SYNC_QUEUE__ = window.__GUASHOP_BUILTIN_SYNC_QUEUE__ || [];
    window.__GUASHOP_EXT_SELFPICK_QUEUE__ = window.__GUASHOP_EXT_SELFPICK_QUEUE__ || [];
    window.__GUASHOP_EXT_ACTION_QUEUE__ = window.__GUASHOP_EXT_ACTION_QUEUE__ || [];

    let autoSync = DEFAULT_AUTO_HARVEST;
    if (typeof window.__GUASHOP_AUTO_HARVEST_OVERRIDE__ === "boolean") {
      autoSync = window.__GUASHOP_AUTO_HARVEST_OVERRIDE__;
    } else {
      try {
        const savedAuto = localStorage.getItem("gs_ext_autosync_on");
        if (savedAuto === "0" || savedAuto === "1") autoSync = savedAuto === "1";
      } catch (_) {}
    }
    let lastFp = "";
    const syncedFpSet = new Set();
    let debounceTimer = null;
    let resolvedPort = Number(window.__GUASHOP_LIVE_PORT__ || 0);
    let latestHarvestedItems = [];
    let latestPlatformGuess = "";

    function applyAutoSyncUi(nextVal, persistRemote = false) {
      const bVal = Boolean(nextVal);
      const changed = (autoSync !== bVal);
      autoSync = bVal;
      window.__GUASHOP_AUTO_HARVEST_OVERRIDE__ = bVal;
      try { localStorage.setItem("gs_ext_autosync_on", bVal ? "1" : "0"); } catch (_) {}
      if (!bVal && debounceTimer) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
      }
      const autoBtn = typeof document !== "undefined" ? document.getElementById("gsAutoHarvestToggleBtn") : null;
      if (autoBtn) {
        autoBtn.textContent = bVal ? "自动抓取:开" : "自动抓取:关";
        autoBtn.style.background = bVal ? "rgba(16,185,129,0.24)" : "rgba(71,85,105,0.45)";
        autoBtn.style.borderColor = bVal ? "#34D399" : "#94A3B8";
        autoBtn.style.color = bVal ? "#D1FAE5" : "#E2E8F0";
      }
      const dot = typeof document !== "undefined" ? document.getElementById("gsBuiltinExtDot") : null;
      if (dot) dot.style.background = bVal ? "#10B981" : "#94A3B8";
      const st = typeof document !== "undefined" ? document.getElementById("gsBuiltinExtStatus") : null;
      if (st && changed) {
        st.textContent = bVal
          ? "瓜瓜外挂采集 · 自动抓取已开启"
          : "自动抓取已关闭（仅点「立即抓取」或视频旁「复刻/裂变」时采集）";
      }
      if (persistRemote) {
        postToApp("/api/ext/prefs", { auto_harvest_enabled: bVal }, 2000).then((r) => {
          if (!r || !r.ok) {
            window.__GUASHOP_EXT_ACTION_QUEUE__.push({ action: "set_auto_harvest", payload: { auto_harvest_enabled: bVal } });
          }
        }).catch(() => {
          window.__GUASHOP_EXT_ACTION_QUEUE__.push({ action: "set_auto_harvest", payload: { auto_harvest_enabled: bVal } });
        });
      }
    }
    window.__GUASHOP_SET_AUTO_SYNC__ = (val) => applyAutoSyncUi(Boolean(val), false);

    const runSniffer = () => {
      try {
        const raw = __SNIFFER_EXPR__;
        const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
        if (parsed && Array.isArray(parsed.items) && parsed.items.length) {
          latestHarvestedItems = parsed.items;
          latestPlatformGuess = String(parsed.platform_guess || parsed.platform || "");
        }
        return parsed || { items: [] };
      } catch (_) {
        return { items: [] };
      }
    };
    window.__GUASHOP_EXT_HARVEST__ = runSniffer;

    const isBlockedNow = () => {
      const hu = String(location.href || "");
      const ht = String((document && document.title) || "");
      if (/aic\.oceanengine\.com|fxg\.jinritemai\.com\/ffa\/mshop\/homepage|\/ffa\/official|\/(login|passport|sso)(\/|\?|$)/i.test(hu)) return true;
      if (/(抖音电商官网|抖音小店入驻|兴趣电商直播带货平台|即创\s*-\s*一站式智能创意)/.test(ht)) return true;
      return false;
    };

    const isNodeTestEnv = typeof process !== "undefined" && Boolean(process && process.versions && process.versions.node);

    async function discoverLivePort() {
      if (isNodeTestEnv && !KNOWN_PORT) return 0;
      const cur = Number(window.__GUASHOP_LIVE_PORT__ || resolvedPort || 0);
      const candidates = cur > 0 ? [cur, 18790, 18791, 8766, 8767] : [18790, 18791, 8766, 8767, 8768];
      for (const p of candidates) {
        if (!p) continue;
        try {
          const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
          const tid = ctrl ? setTimeout(() => ctrl.abort(), 650) : null;
          const r = await fetch(`http://127.0.0.1:${p}/api/ext/ping?browser=ext_overlay`, {
            method: "GET",
            mode: "cors",
            signal: ctrl ? ctrl.signal : undefined,
          });
          if (tid) clearTimeout(tid);
          if (r && r.ok) {
            const j = await r.json();
            if (j && j.ok) {
              resolvedPort = Number(j.port || p);
              window.__GUASHOP_LIVE_PORT__ = resolvedPort;
              if (typeof j.auto_harvest_enabled === "boolean") {
                applyAutoSyncUi(j.auto_harvest_enabled, false);
              }
              return resolvedPort;
            }
          }
        } catch (_) {}
      }
      return 0;
    }

    async function getFromApp(path) {
      let p = Number(window.__GUASHOP_LIVE_PORT__ || resolvedPort || 0);
      if (!p) p = await discoverLivePort();
      if (!p) return null;
      try {
        const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
        const tid = ctrl ? setTimeout(() => ctrl.abort(), 2000) : null;
        const r = await fetch(`http://127.0.0.1:${p}${path}`, {
          method: "GET",
          mode: "cors",
          signal: ctrl ? ctrl.signal : undefined,
        });
        if (tid) clearTimeout(tid);
        if (r && r.ok) return await r.json();
      } catch (_) {}
      return null;
    }

    function escOvHtml(str) {
      return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    async function postToApp(path, payload, timeoutMs = 1800) {
      let p = Number(window.__GUASHOP_LIVE_PORT__ || resolvedPort || 0);
      if (!p) p = await discoverLivePort();
      if (!p) return null;
      try {
        const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
        const tid = ctrl ? setTimeout(() => ctrl.abort(), Math.max(800, Number(timeoutMs) || 1800)) : null;
        const r = await fetch(`http://127.0.0.1:${p}${path}`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          signal: ctrl ? ctrl.signal : undefined,
        });
        if (tid) clearTimeout(tid);
        if (r && r.ok) {
          const j = await r.json();
          if (j && typeof j === "object") return j;
        }
      } catch (_) {}
      return null;
    }

    async function copyTextOnPage(txt) {
      const s = String(txt || "");
      if (!s) return false;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(s);
          return true;
        }
      } catch (_) {}
      try {
        const ta = document.createElement("textarea");
        ta.value = s;
        ta.style.cssText = "position:fixed;left:-9999px;top:-9999px;";
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand("copy");
        document.body.removeChild(ta);
        return Boolean(ok);
      } catch (_) {
        return false;
      }
    }

    function flashStatus(msg) {
      const st = document.getElementById("gsBuiltinExtStatus");
      if (st) st.textContent = msg;
    }

    function resolveItemProductLink(it) {
      if (!it) return "";
      if (it.product_url && /^https?:\/\//i.test(it.product_url)) return it.product_url;
      const isWx = /(qq\.com|weixin\.qq\.com|newrank\.cn)/.test(hostLower) || it.platform === "wechat_channels";
      const isKs = /(kuaishou\.com|kwaixiaodian\.com)/.test(hostLower) || it.platform === "kuaishou_jinniu";
      if (it.product_id && /^\d{7,22}$/.test(String(it.product_id))) {
        if (isKs) return "https://app.kwaixiaodian.com/merchant/shop/detail?id=" + it.product_id;
        if (!isWx && /^\d{12,22}$/.test(String(it.product_id))) {
          return "https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=" + it.product_id;
        }
      }
      if (isWx) return "https://ad.qq.com/cm/optimization/recommend";
      if (it.share_url && /^https?:\/\//i.test(it.share_url)) return it.share_url;
      if (it.aweme_id && !isWx && !isKs) return "https://www.douyin.com/video/" + it.aweme_id;
      return String(location.href || "");
    }

    async function pushSelfPicksToApp(prodItems, triggerBtn) {
      if (!Array.isArray(prodItems) || !prodItems.length) return;
      const payload = {
        source: "external_overlay",
        products: prodItems.map((it) => ({
          product_id: it.product_id || "",
          product_name: it.product_name || it.title || "",
          title: it.title || "",
          author_or_shop: it.author_or_shop || "",
          platform: it.platform || "",
          product_price: it.product_price || "",
          commission_rate: it.commission_rate || "",
          sales_or_cost: it.sales_or_cost || "",
          product_cover: it.product_cover || it.cover_url || "",
          product_url: resolveItemProductLink(it),
          share_url: it.share_url || "",
          aweme_id: it.aweme_id || "",
        })),
      };
      const direct = await postToApp("/api/ext/self_pick", payload);
      if (direct && direct.ok) {
        if (triggerBtn) triggerBtn.textContent = `已入选品 (${direct.total || prodItems.length})`;
        flashStatus(`已实时加入软件「商品自选库」(共 ${direct.total || prodItems.length} 款)`);
        return;
      }
      window.__GUASHOP_EXT_SELFPICK_QUEUE__.push(payload);
      if (triggerBtn) triggerBtn.textContent = "已加入选品";
      flashStatus(`已加入选品队列 (${prodItems.length} 款)，正在回传软件...`);
    }

    async function trigger1688ImageSearchOnPage(info, triggerBtn) {
      const imgUrl = String((info && (info.image_url || info.product_cover || info.cover_url)) || "").trim();
      const kw = String((info && (info.product_name || info.title)) || "").trim();
      if (!imgUrl && !kw) {
        flashStatus("当前卡片未检测到可用商品图片");
        return;
      }
      const origTxt = triggerBtn ? triggerBtn.textContent : "";
      if (triggerBtn) triggerBtn.textContent = "图搜中...";
      flashStatus("正在提取商品原图并跳转 1688 识图搜源头同款货源...");
      const reqPayload = {
        source: "builtin_injected_overlay",
        image_url: imgUrl,
        fallback_keyword: kw,
        product_id: String((info && info.product_id) || ""),
        share_url: String((info && info.share_url) || ""),
      };
      const direct = await postToApp("/api/ext/search_1688_image", reqPayload, 12000);
      if (direct && direct.ok) {
        flashStatus(direct.message || "已自动切换 1688 货源标签并上传商品图搜同款");
      } else if (direct && direct.ok === false && direct.error) {
        flashStatus(`1688图搜失败：${direct.error}`);
      } else {
        window.__GUASHOP_EXT_ACTION_QUEUE__.push({ action: "search_1688_image", payload: reqPayload });
        flashStatus("已送入 1688 识图队列，正在打开同款货源页...");
      }
      if (triggerBtn) {
        setTimeout(() => { triggerBtn.textContent = origTxt || "1688图搜"; }, 1800);
      }
    }

    /* ==================== Isolated Shadow-DOM HUD (Zero React #root Mutation!) ==================== */
    const isCompassHost = hostLower.includes("compass.jinritemai.com") || hostLower.includes("fxg.jinritemai.com");
    const isQianchuanHost = hostLower.includes("qianchuan.jinritemai.com");
    let compassIdxEnabled = true;
    let inlineCloneEnabled = true;
    try { compassIdxEnabled = localStorage.getItem("gs_compass_idx_on") !== "0"; } catch (_) {}
    try { inlineCloneEnabled = localStorage.getItem("gs_inline_clone_on") !== "0"; } catch (_) {}
    let hudHost = null;
    let hudRoot = null;
    let compassOverlayLayer = null;
    let videoActionLayer = null;
    let hoverCamBtn = null;
    let hoverCamTarget = null;
    let compassDrawerEl = null;
    let qcUploaderDrawerEl = null;
    let qcCleanerDrawerEl = null;

    function parseOverlayNum(raw) {
      if (typeof raw === "number") return Number.isFinite(raw) ? raw : 0;
      const s = String(raw || "").replace(/,/g, "").trim();
      if (!s || /[%:：¥￥]/.test(s) || /^\d{10,}$/.test(s) || /^\d{4}[-/.]\d{1,2}/.test(s)) return 0;
      const m = s.match(/^([+-]?\d+(?:\.\d+)?)\s*([万亿wWkK])?$/);
      if (!m) return 0;
      let v = Number(m[1]);
      if (!Number.isFinite(v) || v <= 0) return 0;
      const u = (m[2] || "").toLowerCase();
      if (u === "万" || u === "w") v *= 10000;
      else if (u === "亿") v *= 100000000;
      else if (u === "k") v *= 1000;
      return v;
    }

    function calibrateCompassScaleFromBuckets() {
      const ratios = [];
      const walk = (n, d) => {
        if (!n || d > 10) return;
        if (Array.isArray(n)) { for (const x of n.slice(0, 60)) walk(x, d + 1); return; }
        if (typeof n === "object") {
          const idx = parseOverlayNum(n.pay_amt_index || n.trade_index || n.gmv_index);
          const realAmt = parseOverlayNum(n.pay_amt || n.gmv || n.settle_amount || n.sales_amount);
          if (idx >= 30 && realAmt >= 50) {
            const base = 0.036 * Math.pow(idx, 1.68);
            if (base > 1) {
              const r = realAmt / base;
              if (r >= 0.35 && r <= 2.8) ratios.push(r);
            }
          }
          for (const k of Object.keys(n)) {
            if (n[k] && typeof n[k] === "object") walk(n[k], d + 1);
          }
        }
      };
      for (const bArr of [window.__GUASHOP_RANK_BUCKETS__, window.__GUASHOP_API_BUCKETS__]) {
        if (Array.isArray(bArr)) {
          for (const e of bArr.slice(-12)) walk(e && e.data, 0);
        }
      }
      if (ratios.length >= 2) {
        ratios.sort((a, b) => a - b);
        window.__GUASHOP_COMPASS_CAL_SCALE__ = Math.round(ratios[Math.floor(ratios.length / 2)] * 1000) / 1000;
      }
      return Number(window.__GUASHOP_COMPASS_CAL_SCALE__) || 1.0;
    }

    function convertCompassIndexOverlay(rawVal, kind = "gmv", unitPriceRaw = 0) {
      const idx = parseOverlayNum(rawVal);
      if (!(idx > 0) || idx > 50000000) return null;
      const scale = calibrateCompassScaleFromBuckets();
      const fmt = (n, pre = "", suf = "") => {
        if (n >= 100000000) return `${pre}${(n / 100000000).toFixed(2).replace(/\.?0+$/, "")}亿${suf}`;
        if (n >= 10000) return `${pre}${(n / 10000).toFixed(2).replace(/\.?0+$/, "")}万${suf}`;
        if (n >= 100) return `${pre}${Math.round(n).toLocaleString("en-US")}${suf}`;
        return `${pre}${Math.round(n * 10) / 10}${suf}`;
      };
      const k = String(kind || "gmv").toLowerCase();
      if (k === "sales" || k === "order") {
        const cnt = Math.max(1, Math.round(Math.max(idx * 0.18, 0.018 * Math.pow(idx, 1.56)) * scale));
        return { value: cnt, text: `≈${fmt(cnt, "", "单")}`, kindLabel: "预估销量" };
      }
      if (k === "flow" || k === "pv") {
        const pv = Math.max(1, Math.round(Math.max(idx * 1.2, 0.12 * Math.pow(idx, 1.62)) * scale));
        return { value: pv, text: `≈${fmt(pv, "", "曝光")}`, kindLabel: "预估流量" };
      }
      if (k === "popularity" || k === "pop") {
        const pop = Math.max(1, Math.round(Math.max(idx * 0.6, 0.045 * Math.pow(idx, 1.52)) * scale));
        return { value: pop, text: `≈${fmt(pop, "", "人气")}`, kindLabel: "预估人气" };
      }
      if (k === "search") {
        const srch = Math.max(1, Math.round(Math.max(idx * 0.8, 0.065 * Math.pow(idx, 1.55)) * scale));
        return { value: srch, text: `≈${fmt(srch, "", "搜索")}`, kindLabel: "预估搜索" };
      }
      const yuan = Math.max(idx * 0.85, 0.036 * Math.pow(idx, 1.68)) * scale;
      let price = 0;
      if (unitPriceRaw) {
        const mp = String(unitPriceRaw).replace(/,/g, "").match(/(\d+(?:\.\d+)?)/);
        if (mp) price = Number(mp[1]);
      }
      const gmvTxt = fmt(yuan, "¥", "");
      if (price >= 1 && price <= 50000 && yuan >= price) {
        const estOrd = Math.max(1, Math.round(yuan / price));
        return { value: Math.round(yuan * 100) / 100, orders: estOrd, text: `≈${gmvTxt}·${fmt(estOrd, "", "单")}`, kindLabel: "预估成交" };
      }
      return { value: Math.round(yuan * 100) / 100, text: `≈${gmvTxt}`, kindLabel: "预估成交" };
    }
    window.__GUASHOP_CONVERT_COMPASS_INDEX__ = convertCompassIndexOverlay;

    function ensureShadowHud() {
      if ((!isTopWindow && !isAdmuseSubframe) || !document.body || isBlockedNow()) return null;
      if (hudHost && document.body.contains(hudHost)) return hudRoot;
      hudHost = document.createElement("div");
      hudHost.id = "guashop-shadow-hud-host";
      hudHost.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483635;overflow:visible;";
      hudRoot = hudHost.attachShadow ? hudHost.attachShadow({ mode: "open" }) : hudHost;
      const st = document.createElement("style");
      st.textContent = `
        * { box-sizing: border-box; font-family: 'Microsoft YaHei', system-ui, sans-serif; }
        .gs-idx-layer { position: fixed; inset: 0; pointer-events: none; overflow: hidden; }
        .gs-idx-pill {
          position: fixed; pointer-events: auto; display: inline-flex; align-items: center; gap: 3px;
          padding: 1px 6px; border-radius: 4px; background: rgba(236, 253, 245, 0.96);
          border: 1px solid #10B981; color: #065F46; font-size: 10.5px; font-weight: 700;
          line-height: 1.35; white-space: nowrap; box-shadow: 0 2px 6px rgba(15, 23, 42, 0.10);
        }
        .gs-hover-cam {
          position: fixed; pointer-events: auto; display: none; align-items: center; gap: 4px;
          padding: 3px 8px; border-radius: 999px; background: rgba(15, 23, 42, 0.92);
          border: 1px solid #38BDF8; color: #F0F9FF; font-size: 11px; font-weight: 700;
          cursor: pointer; white-space: nowrap; box-shadow: 0 4px 12px rgba(15, 23, 42, 0.28);
        }
        .gs-hover-cam:hover { background: #0284C7; color: #FFFFFF; }
        .gs-drawer {
          position: fixed; right: 18px; bottom: 58px; width: 450px; max-width: calc(100vw - 36px);
          max-height: 74vh; pointer-events: auto; display: none; flex-direction: column;
          background: #FFFFFF; border: 1.5px solid #3B82F6; border-radius: 12px;
          box-shadow: 0 16px 38px rgba(15, 23, 42, 0.26); color: #0F172A; overflow: hidden;
        }
        .gs-drawer-hd {
          padding: 10px 13px; background: #0F172A; color: #F8FAFC;
          display: flex; align-items: center; justify-content: space-between; gap: 8px;
          font-size: 12.5px; font-weight: 700;
        }
        .gs-drawer-bd { padding: 11px 13px; overflow-y: auto; display: flex; flex-direction: column; gap: 9px; font-size: 12px; }
        .gs-btn {
          height: 28px; padding: 0 11px; border-radius: 6px; border: 1px solid #CBD5E1;
          background: #F8FAFC; color: #0F172A; font-size: 11.5px; font-weight: 700; cursor: pointer;
        }
        .gs-btn:hover { background: #EFF6FF; border-color: #60A5FA; color: #1D4ED8; }
        .gs-btn-pri { background: #2563EB; border-color: #1D4ED8; color: #FFFFFF; }
        .gs-btn-pri:hover { background: #1D4ED8; color: #FFFFFF; }
        .gs-btn-danger { background: #FEF2F2; border-color: #FCA5A5; color: #DC2626; }
        .gs-btn-danger:hover { background: #DC2626; border-color: #B91C1C; color: #FFFFFF; }
        .gs-row {
          display: flex; align-items: center; justify-content: space-between; gap: 8px;
          padding: 6px 8px; border: 1px solid #E2E8F0; border-radius: 7px; background: #F8FAFC;
        }
        .gs-row-act-bar {
          position: fixed; pointer-events: auto; display: inline-flex; align-items: center; gap: 4px;
          padding: 2px; border-radius: 6px; background: rgba(255, 255, 255, 0.95);
          border: 1px solid rgba(226, 232, 240, 0.95); box-shadow: 0 3px 10px rgba(15, 23, 42, 0.14);
          z-index: 12;
        }
        .gs-row-act-btn {
          height: 22px; padding: 0 8px; border-radius: 4px; font-size: 11px; font-weight: 800;
          cursor: pointer; white-space: nowrap; line-height: 20px; border: 1px solid transparent;
          transition: transform 0.08s ease, background 0.12s ease;
        }
        .gs-row-act-btn:active { transform: scale(0.96); }
        .gs-row-act-clone {
          background: linear-gradient(90deg, #E11D48, #F43F5E); border-color: #BE123C; color: #FFFFFF;
          box-shadow: 0 1px 4px rgba(225, 29, 72, 0.26);
        }
        .gs-row-act-clone:hover { background: #BE123C; }
        .gs-row-act-fission {
          background: #EFF6FF; border-color: #93C5FD; color: #1D4ED8; font-weight: 700; padding: 0 6px;
        }
        .gs-row-act-fission:hover { background: #2563EB; border-color: #1D4ED8; color: #FFFFFF; }
      `;
      hudRoot.appendChild(st);
      compassOverlayLayer = document.createElement("div");
      compassOverlayLayer.className = "gs-idx-layer";
      hudRoot.appendChild(compassOverlayLayer);

      videoActionLayer = document.createElement("div");
      videoActionLayer.className = "gs-idx-layer";
      hudRoot.appendChild(videoActionLayer);

      hoverCamBtn = document.createElement("button");
      hoverCamBtn.type = "button";
      hoverCamBtn.className = "gs-hover-cam";
      hoverCamBtn.textContent = "1688以图搜同款";
      hoverCamBtn.onclick = (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (hoverCamTarget) trigger1688ImageSearchOnPage(hoverCamTarget, hoverCamBtn);
      };
      hudRoot.appendChild(hoverCamBtn);

      document.body.appendChild(hudHost);
      return hudRoot;
    }

    function scanCompassVisibleIndexCells() {
      const hits = [];
      if (!document.body) return hits;
      const classifyHeader = (hText) => {
        const h = String(hText || "").replace(/\s+/g, "");
        if (!/指数/.test(h)) return "";
        if (/(成交|交易|结算|销售额|GMV|金额)/i.test(h)) return "gmv";
        if (/(销量|订单|件数)/.test(h)) return "sales";
        if (/(流量|曝光|观看|播放)/.test(h)) return "flow";
        if (/(人气|互动|热度)/.test(h)) return "popularity";
        if (/(搜索|看后搜)/.test(h)) return "search";
        return "gmv";
      };

      const wrapperCandidates = Array.from(
        document.querySelectorAll('[class*="auxo-table"], [class*="arco-table"], [class*="byted-table"], [class*="rc-table"], [class*="ant-table"], [class*="semi-table"], [class*="compass-table"]')
      ).filter((el) => {
        const cls = String((el && el.className) || "");
        return !/-(header|body|thead|tbody|tr|td|th|cell|fixed|content|pagination|placeholder|scroll)/i.test(cls);
      });
      const rawTables = Array.from(document.querySelectorAll("table")).filter(
        (t) => !wrapperCandidates.some((w) => w.contains && w.contains(t))
      );
      const tables = [...wrapperCandidates, ...rawTables].slice(0, 10);
      const seenTds = new Set();

      for (const tbl of tables) {
        const ths = Array.from(tbl.querySelectorAll("thead th, [class*='table-thead'] th, [class*='table-th']")).filter(
          (th) => !(th.closest && th.closest('[class*="fixed-left"], [class*="fixed-right"]'))
        );
        if (!ths.length) continue;
        const colKinds = {};
        let priceCol = -1;
        let nameCol = -1;
        ths.forEach((th, idx) => {
          const ht = String(th.innerText || th.textContent || "").trim();
          const k = classifyHeader(ht);
          if (k) colKinds[idx] = { kind: k, header: ht };
          if (priceCol < 0 && /(价格|售价|单价|客单价)/.test(ht)) priceCol = idx;
          if (nameCol < 0 && /(商品|视频|内容|标题|达人|店铺)/.test(ht)) nameCol = idx;
        });
        const activeCols = Object.keys(colKinds).map(Number);
        if (!activeCols.length) continue;

        const trs = Array.from(tbl.querySelectorAll("tbody tr, [class*='table-tbody'] tr")).filter((tr) => {
          if (tr.closest && tr.closest('[class*="fixed-left"], [class*="fixed-right"]')) return false;
          const rCls = String(tr.className || "");
          if (/(measure-row|placeholder|summary-row)/i.test(rCls) || (tr.getAttribute && tr.getAttribute("aria-hidden") === "true")) return false;
          return true;
        }).slice(0, 45);
        for (const tr of trs) {
          const tds = Array.from(tr.children || []);
          if (!tds.length) continue;
          const rowPrice = priceCol >= 0 && tds[priceCol] ? String(tds[priceCol].innerText || "").trim() : "";
          const rowName = nameCol >= 0 && tds[nameCol] ? String(tds[nameCol].innerText || "").split(/\n+/)[0].trim() : "";
          const rowImg = tr.querySelector && tr.querySelector("img") ? (tr.querySelector("img").currentSrc || tr.querySelector("img").src || "") : "";
          for (const ci of activeCols) {
            const td = tds[ci];
            if (!td || seenTds.has(td)) continue;
            seenTds.add(td);
            const rawLine = String(td.innerText || td.textContent || "").trim().split(/\n+/)[0].trim();
            const conv = convertCompassIndexOverlay(rawLine, colKinds[ci].kind, rowPrice);
            if (!conv) continue;
            hits.push({
              el: td,
              raw: rawLine,
              header: colKinds[ci].header,
              rowName: rowName || "罗盘榜单条目",
              rowPrice,
              rowImg,
              conv,
            });
          }
        }
      }

      // Also scan standalone KPI summary cards (e.g. `成交指数` / `流量指数` / `人气指数` / `搜索指数`)
      if (hits.length < 36) {
        const labels = Array.from(document.querySelectorAll("span, div, dt, p")).filter((n) => {
          if (n.children && n.children.length > 2) return false;
          const t = String(n.textContent || "").trim();
          return t.length >= 4 && t.length <= 10 && /^(成交|交易|结算|销量|订单|流量|曝光|人气|互动|搜索|看后搜)指数$/.test(t);
        }).slice(0, 18);
        for (const lblEl of labels) {
          const card = lblEl.parentElement;
          if (!card) continue;
          const kind = classifyHeader(lblEl.textContent);
          for (const sib of Array.from(card.children)) {
            if (sib === lblEl || seenTds.has(sib)) continue;
            const valTxt = String(sib.innerText || sib.textContent || "").trim().split(/\n+/)[0].trim();
            const conv = convertCompassIndexOverlay(valTxt, kind);
            if (conv) {
              seenTds.add(sib);
              hits.push({ el: sib, raw: valTxt, header: String(lblEl.textContent || "").trim(), rowName: "核心大盘指标卡", rowPrice: "", rowImg: "", conv });
              break;
            }
          }
        }
      }
      return hits;
    }

    function refreshCompassOverlayBadges() {
      if (!isCompassHost || !isTopWindow || isBlockedNow()) return;
      ensureShadowHud();
      if (!compassOverlayLayer) return;
      compassOverlayLayer.innerHTML = "";
      if (!compassIdxEnabled) return;
      const hits = scanCompassVisibleIndexCells();
      const vw = window.innerWidth || 1366;
      const vh = window.innerHeight || 820;
      for (const h of hits.slice(0, 42)) {
        const r = h.el.getBoundingClientRect();
        if (r.width < 12 || r.height < 10 || r.bottom < 44 || r.top > vh - 36 || r.right < 10 || r.left > vw - 10) continue;
        const pill = document.createElement("div");
        pill.className = "gs-idx-pill";
        pill.title = `【${h.header} ${h.raw}】瓜瓜拟合还原：${h.conv.text}`;
        pill.textContent = h.conv.text;
        const topPx = Math.min(vh - 24, Math.max(4, Math.round(r.bottom - 17)));
        const leftPx = Math.min(vw - 140, Math.max(6, Math.round(r.left + 4)));
        pill.style.top = topPx + "px";
        pill.style.left = leftPx + "px";
        compassOverlayLayer.appendChild(pill);
      }
    }

    function openCompassConverterDrawer() {
      ensureShadowHud();
      if (!hudRoot) return;
      if (!compassDrawerEl) {
        compassDrawerEl = document.createElement("div");
        compassDrawerEl.className = "gs-drawer";
        hudRoot.appendChild(compassDrawerEl);
      }
      const hits = scanCompassVisibleIndexCells();
      const rowsHtml = hits.length
        ? hits.slice(0, 35).map((h, i) => `
            <div class="gs-row">
              <div style="min-width:0;flex:1;">
                <div style="font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escOvHtml(h.rowName)}</div>
                <div style="font-size:11px;color:#64748B;">${escOvHtml(h.header)}：<b>${escOvHtml(h.raw)}</b> ${h.rowPrice ? `· 单价 ${escOvHtml(h.rowPrice)}` : ""}</div>
              </div>
              <span style="padding:2px 7px;border-radius:5px;background:#ECFDF5;border:1px solid #6EE7B7;color:#065F46;font-weight:800;white-space:nowrap;">${escOvHtml(h.conv.text)}</span>
              ${h.rowImg ? `<button type="button" class="gs-btn gs-idx-cam-btn" data-idx="${i}" style="height:24px;padding:0 7px;">图搜</button>` : ""}
            </div>
          `).join("")
        : `<div style="padding:14px;text-align:center;color:#64748B;background:#F8FAFC;border-radius:8px;">当前视口未检测到带「指数」列的罗盘表格（打开罗盘商品榜/视频榜/看后搜榜即可自动原地换算，也可在上方输入任意指数手动秒算）</div>`;

      compassDrawerEl.innerHTML = `
        <div class="gs-drawer-hd">
          <span>抖音电商罗盘 · 指数一键还原面板 (共识别 ${hits.length} 项)</span>
          <span id="gsCloseCompassDrawer" style="cursor:pointer;font-size:16px;padding:0 4px;">×</span>
        </div>
        <div class="gs-drawer-bd">
          <div style="display:flex;gap:6px;align-items:center;background:#EFF6FF;padding:8px;border-radius:8px;border:1px solid #BFDBFE;">
            <select id="gsManualIdxKind" style="height:28px;border-radius:6px;border:1px solid #93C5FD;font-size:11.5px;padding:0 4px;">
              <option value="gmv">成交/交易指数</option>
              <option value="sales">销量/订单指数</option>
              <option value="flow">流量/曝光指数</option>
              <option value="popularity">人气/互动指数</option>
              <option value="search">搜索/看后搜指数</option>
            </select>
            <input id="gsManualIdxVal" type="text" placeholder="输入指数 如 4280" style="width:105px;height:28px;border:1px solid #93C5FD;border-radius:6px;padding:0 7px;font-size:11.5px;" />
            <input id="gsManualIdxPrice" type="text" placeholder="单价(选填)" style="width:74px;height:28px;border:1px solid #93C5FD;border-radius:6px;padding:0 6px;font-size:11.5px;" />
            <span id="gsManualIdxOut" style="font-weight:800;color:#047857;font-size:12px;white-space:nowrap;">≈ --</span>
          </div>
          <div style="display:flex;flex-direction:column;gap:6px;max-height:46vh;overflow-y:auto;">
            ${rowsHtml}
          </div>
        </div>
      `;
      compassDrawerEl.style.display = "flex";
      const clsBtn = compassDrawerEl.querySelector("#gsCloseCompassDrawer");
      if (clsBtn) clsBtn.onclick = () => { compassDrawerEl.style.display = "none"; };
      const recalc = () => {
        const k = compassDrawerEl.querySelector("#gsManualIdxKind").value;
        const v = compassDrawerEl.querySelector("#gsManualIdxVal").value;
        const p = compassDrawerEl.querySelector("#gsManualIdxPrice").value;
        const r = convertCompassIndexOverlay(v, k, p);
        compassDrawerEl.querySelector("#gsManualIdxOut").textContent = r ? r.text : "≈ --";
      };
      ["#gsManualIdxKind", "#gsManualIdxVal", "#gsManualIdxPrice"].forEach((sel) => {
        const el = compassDrawerEl.querySelector(sel);
        if (el) { el.oninput = recalc; el.onchange = recalc; }
      });
      compassDrawerEl.querySelectorAll(".gs-idx-cam-btn").forEach((b) => {
        b.onclick = () => {
          const item = hits[Number(b.getAttribute("data-idx"))];
          if (item) trigger1688ImageSearchOnPage({ image_url: item.rowImg, product_name: item.rowName }, b);
        };
      });
    }
    window.__GUASHOP_OPEN_COMPASS_CONVERTER__ = openCompassConverterDrawer;

    /* ==================== Qianchuan Material Library Uploader & Waste Cleaner ==================== */
    let qcQueuedVideos = [];

    function collectDeepElements(selector, rootDoc) {
      const found = [];
      const visited = new Set();
      const walkRoot = (rootNode, depth) => {
        if (!rootNode || depth > 7 || visited.has(rootNode)) return;
        visited.add(rootNode);
        try {
          if (typeof rootNode.querySelectorAll === "function") {
            for (const el of Array.from(rootNode.querySelectorAll(selector))) {
              if (!found.includes(el)) found.push(el);
            }
            for (const node of Array.from(rootNode.querySelectorAll("*"))) {
              if (node && node.shadowRoot) walkRoot(node.shadowRoot, depth + 1);
            }
            for (const ifr of Array.from(rootNode.querySelectorAll("iframe"))) {
              try {
                if (ifr && ifr.contentDocument) walkRoot(ifr.contentDocument, depth + 1);
              } catch (_) {}
            }
          }
        } catch (_) {}
      };
      walkRoot(rootDoc || document, 0);
      return found;
    }

    function pickBestVideoFileInput(inputs) {
      if (!Array.isArray(inputs) || !inputs.length) return null;
      return (
        inputs.find((inp) => inp.getAttribute && inp.getAttribute("data-gs-qc-target") === "1") ||
        inputs.find((inp) => /video|mp4|mov|avi|mpeg|quicktime|\*/i.test(String(inp.getAttribute("accept") || ""))) ||
        inputs.find((inp) => !String(inp.getAttribute("accept") || "").trim()) ||
        inputs[0] ||
        null
      );
    }

    async function prepareQianchuanFileInputInDom(suppressNativeDialog) {
      let vidInput = pickBestVideoFileInput(collectDeepElements('input[type="file"]'));
      if (!vidInput) {
        // Locate real clickable upload triggers inside Qianchuan's upload drawer (`点击上传` / `.arco-upload` / `.byted-upload`)
        // Strictly skip non-trigger modal header titles (`上传视频` large text headers)
        const cands = collectDeepElements('span, a, button, label, [class*="upload-trigger"], [class*="upload-drag"], [class*="arco-upload"], [class*="byted-upload"], [class*="auxo-upload"]');
        const trigger =
          cands.find((el) => /^(点击上传|点击或拖拽上传|选择视频|选择本地视频|选择文件)$/.test(String(el.textContent || "").trim())) ||
          cands.find((el) => {
            const cls = String((el && el.className) || "");
            const txt = String((el && el.textContent) || "");
            return /(upload-drag|arco-upload-trigger|byted-upload-trigger|auxo-upload)/i.test(cls) && /(拖拽|点击上传|支持|mp4|视频)/i.test(txt);
          }) ||
          cands.find((el) => {
            const tag = String((el && el.tagName) || "").toUpperCase();
            const txt = String((el && el.textContent) || "").trim();
            return (tag === "BUTTON" || tag === "A") && /^(上传视频|本地上传|批量上传|添加视频|\+\s*上传视频)$/.test(txt);
          }) ||
          null;

        if (trigger) {
          const patchedWins = [];
          let capturedDetached = null;
          if (suppressNativeDialog) {
            const patchWin = (w) => {
              if (!w || !w.HTMLInputElement || !w.HTMLInputElement.prototype) return;
              const proto = w.HTMLInputElement.prototype;
              const orig = proto.click;
              patchedWins.push([proto, orig]);
              proto.click = function () {
                if (this && String(this.type || "").toLowerCase() === "file") {
                  capturedDetached = this;
                  try {
                    this.setAttribute("multiple", "multiple");
                    this.setAttribute("data-gs-qc-target", "1");
                    if (!this.isConnected && w.document && w.document.body) {
                      this.style.cssText = "position:fixed;left:-9999px;top:-9999px;width:1px;height:1px;opacity:0;pointer-events:none;";
                      w.document.body.appendChild(this);
                    }
                  } catch (_) {}
                  return;
                }
                return orig.apply(this, arguments);
              };
            };
            patchWin(window);
            for (const ifr of collectDeepElements("iframe")) {
              try { if (ifr && ifr.contentWindow) patchWin(ifr.contentWindow); } catch (_) {}
            }
          }
          try {
            trigger.click();
            await new Promise((r) => setTimeout(r, 260));
          } finally {
            for (const [proto, orig] of patchedWins) {
              try { proto.click = orig; } catch (_) {}
            }
          }
          vidInput = capturedDetached || pickBestVideoFileInput(collectDeepElements('input[type="file"]'));
        }
      }
      if (vidInput) {
        try {
          vidInput.multiple = true;
          vidInput.setAttribute("multiple", "multiple");
          vidInput.setAttribute("data-gs-qc-target", "1");
        } catch (_) {}
      }
      return vidInput;
    }
    window.__GUASHOP_PREPARE_QC_INPUT__ = () => Boolean(prepareQianchuanFileInputInDom(true));

    async function feedQueuedVideosIntoQianchuanDom(statusNode) {
      if (!qcQueuedVideos.length) {
        const remote = await getFromApp("/api/ext/qianchuan_queue");
        if (remote && Array.isArray(remote.videos)) qcQueuedVideos = remote.videos;
      }
      const isBuiltinWebEngine = Boolean(window.__GUASHOP_IS_BUILTIN_WEBENGINE__);

      // Path A: Built-in QWebEngineView -> Native C++ `QWebEnginePage.chooseFiles` zero-dialog multi-file injection!
      if (isBuiltinWebEngine) {
        await postToApp("/api/ext/direct_video_action", { target_action: "rearm_builtin_qc_upload" }).catch(() => {});
        window.__GUASHOP_EXT_ACTION_QUEUE__.push({ action: "rearm_builtin_qc_upload", payload: {} });
        const existingInp = pickBestVideoFileInput(collectDeepElements('input[type="file"]'));
        if (existingInp) {
          try {
            existingInp.multiple = true;
            existingInp.setAttribute("multiple", "multiple");
            existingInp.click();
            if (statusNode) statusNode.textContent = `已通过内置浏览器内核直传通道填入 ${qcQueuedVideos.length} 条裂变成片！`;
            flashStatus(`已一键填入 ${qcQueuedVideos.length} 条千川成片`);
            return true;
          } catch (_) {}
        }
        const clickedInp = await prepareQianchuanFileInputInDom(false);
        if (clickedInp) {
          if (statusNode) statusNode.textContent = `已触发内置千川直传通道填入 ${qcQueuedVideos.length} 条裂变成片！`;
          return true;
        }
      }

      // Path B: External Edge / Chrome -> Mount/locate <input type="file"> without OS popup, then run C++ CDP `DOM.setFileInputFiles`!
      if (statusNode) statusNode.textContent = `正在定位千川上传框并通过浏览器内核直填 ${qcQueuedVideos.length} 条本地成片...`;
      const vidInput = await prepareQianchuanFileInputInDom(!isBuiltinWebEngine);

      // B1. Ask Python backend to run native C++ CDP `DOM.getDocument(pierce=True)` + `DOM.setFileInputFiles` (0 MB network, 0 CSP!)
      if (!isBuiltinWebEngine) {
        const cdpRes = await postToApp("/api/ext/qianchuan_cdp_fill", { page_url: String(location.href || "") }, 12000);
        if (cdpRes && cdpRes.ok && Number(cdpRes.filled || 0) > 0) {
          if (statusNode) statusNode.textContent = `已成功将 ${cdpRes.filled} 条裂变成片一键填入千川上传列表！请在下方核对后点击完成/确定。`;
          flashStatus(`已一键填入 ${cdpRes.filled} 条千川成片`);
          return true;
        }
        // Guaranteed CSP-immune fallback: push into `__GUASHOP_EXT_ACTION_QUEUE__` (drained in <0.9s by Edge CDP daemon!)
        if (!cdpRes) {
          window.__GUASHOP_EXT_ACTION_QUEUE__.push({
            action: "qianchuan_cdp_fill",
            payload: { page_url: String(location.href || "") },
          });
          if (statusNode) statusNode.textContent = `已通过 Edge 内核通道下发 ${qcQueuedVideos.length} 条本地成片（约 1 秒自动填入上传列表）...`;
          return true;
        }
      }

      if (!vidInput) {
        if (statusNode) statusNode.textContent = "当前页尚未打开「上传视频」抽屉：请先进入千川「素材管理/视频库」打开「上传视频」界面后再点一键填入";
        return false;
      }

      // Path C: Loopback staged Blob -> DataTransfer + Dropzone `DragEvent('drop')` fallback
      if (qcQueuedVideos.length > 0 && typeof DataTransfer !== "undefined" && typeof File !== "undefined") {
        let port = Number(window.__GUASHOP_LIVE_PORT__ || resolvedPort || 0);
        if (!port) port = await discoverLivePort();
        if (port > 0) {
          try {
            const dt = new DataTransfer();
            let loadedCnt = 0;
            for (const v of qcQueuedVideos) {
              if (!v.token) continue;
              if (statusNode) statusNode.textContent = `正在高速注入成片 (${loadedCnt + 1}/${qcQueuedVideos.length})：${v.name} ...`;
              const resp = await fetch(`http://127.0.0.1:${port}/api/ext/staged_file?token=${encodeURIComponent(v.token)}`, { mode: "cors" });
              if (resp && resp.ok) {
                const blob = await resp.blob();
                const mime = /\.mov$/i.test(v.name) ? "video/quicktime" : "video/mp4";
                dt.items.add(new File([blob], v.name || `fission_${loadedCnt + 1}.mp4`, { type: mime, lastModified: Date.now() }));
                loadedCnt += 1;
              }
            }
            if (loadedCnt > 0) {
              vidInput.files = dt.files;
              vidInput.dispatchEvent(new Event("input", { bubbles: true }));
              vidInput.dispatchEvent(new Event("change", { bubbles: true }));
              const dropZones = collectDeepElements('[class*="upload-drag"], [class*="arco-upload"], [class*="byted-upload"]');
              if (dropZones[0] && typeof DragEvent !== "undefined") {
                try {
                  dropZones[0].dispatchEvent(new DragEvent("dragenter", { bubbles: true, cancelable: true, dataTransfer: dt }));
                  dropZones[0].dispatchEvent(new DragEvent("dragover", { bubbles: true, cancelable: true, dataTransfer: dt }));
                  dropZones[0].dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt }));
                } catch (_) {}
              }
              if (statusNode) statusNode.textContent = `已成功将 ${loadedCnt} 条裂变成片自动注入千川上传队列！`;
              flashStatus(`已将 ${loadedCnt} 条成片注入千川上传框`);
              return true;
            }
          } catch (_) {}
        }
      }

      if (statusNode) statusNode.textContent = "请确认千川「上传视频（将文件拖拽至此，或点击上传）」抽屉已展开后再点击一键填入";
      return false;
    }

    async function openQianchuanUploaderDrawer(pushedQueue) {
      ensureShadowHud();
      if (!hudRoot) return;
      if (qcCleanerDrawerEl) qcCleanerDrawerEl.style.display = "none";
      if (!qcUploaderDrawerEl) {
        qcUploaderDrawerEl = document.createElement("div");
        qcUploaderDrawerEl.className = "gs-drawer";
        hudRoot.appendChild(qcUploaderDrawerEl);
      }
      if (pushedQueue && Array.isArray(pushedQueue.videos)) {
        qcQueuedVideos = pushedQueue.videos;
      } else {
        const remote = await getFromApp("/api/ext/qianchuan_queue");
        if (remote && Array.isArray(remote.videos)) qcQueuedVideos = remote.videos;
      }
      const listHtml = qcQueuedVideos.length
        ? qcQueuedVideos.map((v, idx) => `
            <div class="gs-row">
              <span style="font-weight:700;color:#1E40AF;">#${idx + 1}</span>
              <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escOvHtml(v.name)}">${escOvHtml(v.name)}</span>
              <span style="font-size:11px;color:#059669;font-weight:700;white-space:nowrap;">${escOvHtml(v.size_mb || "--")} MB</span>
            </div>
          `).join("")
        : `<div style="padding:12px;text-align:center;color:#64748B;background:#F8FAFC;border-radius:8px;">当前待推送队列为空 · 请先在主程序「一刀不剪 · 爆款裂变」导出成片后点「 推送千川」，或点击下方刷新最新成片</div>`;

      qcUploaderDrawerEl.innerHTML = `
        <div class="gs-drawer-hd">
          <span>瓜瓜千川素材库 · 裂变成片一键推送助手 (${qcQueuedVideos.length} 条就绪)</span>
          <span id="gsCloseQcUp" style="cursor:pointer;font-size:16px;padding:0 4px;">×</span>
        </div>
        <div class="gs-drawer-bd">
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button type="button" class="gs-btn" id="gsQcOpenLibBtn">1. 打开视频库上传弹窗</button>
            <button type="button" class="gs-btn gs-btn-pri" id="gsQcFeedFilesBtn" ${!qcQueuedVideos.length ? "disabled" : ""}>2. 一键填入全部成片 (${qcQueuedVideos.length})</button>
            <button type="button" class="gs-btn" id="gsQcRefreshQueueBtn">刷新成片</button>
          </div>
          <div id="gsQcUpStatus" style="padding:7px 9px;border-radius:7px;background:#EFF6FF;border:1px solid #BFDBFE;color:#1E3A8A;font-size:11.5px;line-height:1.45;">
            已将主程序产出的 ${qcQueuedVideos.length} 条去重成片挂载到内置直传通道：打开千川「视频库/创编添加视频」上传框后点「一键填入全部成片」即可免选文件批量直传！
          </div>
          <div style="display:flex;flex-direction:column;gap:5px;max-height:38vh;overflow-y:auto;">
            ${listHtml}
          </div>
        </div>
      `;
      qcUploaderDrawerEl.style.display = "flex";
      qcUploaderDrawerEl.querySelector("#gsCloseQcUp").onclick = () => { qcUploaderDrawerEl.style.display = "none"; };
      qcUploaderDrawerEl.querySelector("#gsQcRefreshQueueBtn").onclick = () => openQianchuanUploaderDrawer(null);
      qcUploaderDrawerEl.querySelector("#gsQcOpenLibBtn").onclick = () => {
        const stEl = qcUploaderDrawerEl.querySelector("#gsQcUpStatus");
        const navCands = collectDeepElements("a, span, li, button");
        const upBtn = navCands.find((el) => {
          const tag = String((el && el.tagName) || "").toUpperCase();
          const t = String((el && el.textContent) || "").trim();
          return (tag === "BUTTON" || tag === "A" || tag === "SPAN") && /^(上传视频|本地上传|批量上传|\+\s*上传视频)$/.test(t) && !(el.getBoundingClientRect && el.getBoundingClientRect().width > 260);
        });
        if (upBtn) {
          upBtn.click();
          stEl.textContent = "已打开上传抽屉，正在自动注入裂变成片...";
          setTimeout(() => feedQueuedVideosIntoQianchuanDom(stEl), 520);
          return;
        }
        const libMenu = navCands.find((el) => /^(视频库|素材管理|素材中心|素材库)$/.test(String(el.textContent || "").trim()));
        if (libMenu) {
          libMenu.click();
          stEl.textContent = "已切入千川素材管理/视频库，打开「上传视频」抽屉后点「2. 一键填入全部成片」即可直传";
          return;
        }
        stEl.textContent = "请在千川左侧/顶部菜单进入「资产 -> 素材管理（或创意 -> 视频库）」点开「上传视频」后再点一键填入";
      };
      const feedBtn = qcUploaderDrawerEl.querySelector("#gsQcFeedFilesBtn");
      if (feedBtn) {
        feedBtn.onclick = () => feedQueuedVideosIntoQianchuanDom(qcUploaderDrawerEl.querySelector("#gsQcUpStatus"));
      }
    }
    window.__GUASHOP_QC_OPEN_UPLOADER__ = openQianchuanUploaderDrawer;

    function scanQianchuanMaterialCandidates(opts) {
      const wantIneff = opts ? Boolean(opts.inefficient) : true;
      const wantDup = opts ? Boolean(opts.duplicate) : true;
      const wantZero = opts ? Boolean(opts.zeroSpend) : false;

      // Build API-level lookup keyed by title / material_id from intercepted Qianchuan JSON buckets
      const apiMetaByTitle = {};
      const walkQcApi = (n, d) => {
        if (!n || d > 10) return;
        if (Array.isArray(n)) { for (const sub of n.slice(0, 120)) walkQcApi(sub, d + 1); return; }
        if (typeof n === "object") {
          const mTitle = String(n.title || n.material_title || n.video_name || n.filename || "").trim();
          const hasQcFields = (n.stat_cost !== undefined || n.total_cost !== undefined || n.poor_quality !== undefined || n.is_inefficient !== undefined || n.inefficient_material !== undefined || n.owner_copy !== undefined);
          if (mTitle && hasQcFields) {
            const rawCost = n.stat_cost !== undefined ? n.stat_cost : n.total_cost;
            let numCost = -1;
            if (typeof rawCost === "number" && Number.isFinite(rawCost)) numCost = rawCost;
            else if (typeof rawCost === "string" && rawCost.trim()) {
              const mc = rawCost.replace(/,/g, "").match(/(\d+(?:\.\d+)?)/);
              if (mc) numCost = Number(mc[1]);
            }
            apiMetaByTitle[mTitle.slice(0, 24)] = {
              spend: numCost,
              ineff: Boolean(n.is_inefficient || n.inefficient_material || n.poor_quality || n.poorQuality),
              dup: Boolean(n.owner_copy || n.ownerCopy || n.is_extremely_similar || n.isExtremelySimilar || n.audit_status === "REJECT"),
            };
          }
          for (const k of Object.keys(n)) {
            if (n[k] && typeof n[k] === "object") walkQcApi(n[k], d + 1);
          }
        }
      };
      for (const bArr of [window.__GUASHOP_RANK_BUCKETS__, window.__GUASHOP_API_BUCKETS__]) {
        if (Array.isArray(bArr)) {
          for (const entry of bArr.slice(-15)) walkQcApi(entry && entry.data, 0);
        }
      }

      const resolveTableSpendCol = (trEl) => {
        if (!trEl || trEl.tagName !== "TR") return -1;
        const wrap = trEl.closest
          ? (trEl.closest('[class*="arco-table"], [class*="auxo-table"], [class*="byted-table"], [class*="ant-table"], [class*="rc-table"]') || trEl.closest("table"))
          : null;
        if (!wrap) return -1;
        const ths = Array.from(wrap.querySelectorAll("thead th, [class*='table-thead'] th, [class*='table-th']")).filter(
          (th) => !(th.closest && th.closest('[class*="fixed-left"], [class*="fixed-right"]'))
        );
        for (let i = 0; i < ths.length; i++) {
          const ht = String(ths[i].innerText || ths[i].textContent || "").replace(/\s+/g, "");
          if (/(整体消耗|总消耗|消耗|花费)/.test(ht) && !/(率|成本|ROI|占比)/.test(ht)) return i;
        }
        return -1;
      };

      const rows = Array.from(
        document.querySelectorAll('tbody tr, [class*="arco-table-tr"], [class*="auxo-table-tr"], [class*="byted-table-tr"], [class*="video-card"], [class*="material-card"], [class*="creative-card"]')
      ).filter((el) => {
        if (!el || (el.closest && el.closest("thead"))) return false;
        if (el.closest && el.closest('[class*="fixed-left"], [class*="fixed-right"]')) return false;
        if (/(measure-row|placeholder|summary-row)/i.test(String(el.className || "")) || (el.getAttribute && el.getAttribute("aria-hidden") === "true")) return false;
        if (el.tagName !== "TR" && el.closest && el.closest("tbody tr")) return false;
        const txt = String(el.innerText || "").trim();
        return txt.length >= 6;
      }).slice(0, 120);

      const results = [];
      for (const el of rows) {
        const txt = String(el.innerText || "").replace(/\s+/g, " ").trim();
        const chk = el.querySelector('input[type="checkbox"], [class*="checkbox-input"], [role="checkbox"]');
        let isIneff = /(低效素材|低效视频|低质素材|跑量极低|不建议投放|衰退期|探索失败)/.test(txt);
        let isDupOrReject = /(搬运|同质化|极端相似|审核不通过|审核拒绝|违规|侵权|限流|挤压风险)/.test(txt);

        let spendVal = -1;
        const mSpend = txt.match(/(?:消耗|花费)[:：\s]*[¥￥]?\s*(\d[\d,]*\.?\d*)/);
        if (mSpend) {
          spendVal = Number(mSpend[1].replace(/,/g, ""));
        } else if (el.tagName === "TR" && el.children) {
          const sCol = resolveTableSpendCol(el);
          if (sCol >= 0 && el.children[sCol]) {
            const cellStr = String(el.children[sCol].innerText || el.children[sCol].textContent || "").replace(/,/g, "").trim();
            if (/^(--|-|0|0\.0+|¥0(?:\.0+)?|￥0(?:\.0+)?)$/.test(cellStr)) {
              spendVal = 0;
            } else {
              const mc = cellStr.match(/^[¥￥]?\s*(\d+(?:\.\d+)?)\s*(万|w|W)?$/);
              if (mc) spendVal = Number(mc[1]) * (mc[2] ? 10000 : 1);
            }
          }
        } else if (/(?:^|\s)[¥￥]\s*0(?:\.00)?(?:\s|$)/.test(txt)) {
          spendVal = 0;
        }

        const titleLine = txt.split(/\s{2,}|\n/)[0].slice(0, 38);
        const apiHit = apiMetaByTitle[titleLine.slice(0, 24)];
        if (apiHit) {
          if (spendVal < 0 && apiHit.spend >= 0) spendVal = apiHit.spend;
          if (apiHit.ineff) isIneff = true;
          if (apiHit.dup) isDupOrReject = true;
        }

        const isUploadingOrNew = /(上传中|转码中|审核中|刚刚)/.test(txt);
        const isZeroSpend = (spendVal === 0) && !isUploadingOrNew;
        const isProtectedActive = (spendVal > 50) && !isDupOrReject;

        const reasons = [];
        if (isIneff && wantIneff) reasons.push("低效/低质标");
        if (isDupOrReject && wantDup) reasons.push("搬运/拒审告警");
        if (isZeroSpend && wantZero) reasons.push("0消耗死素材");

        const hit = reasons.length > 0 && !isProtectedActive;
        results.push({
          el,
          chk,
          title: titleLine || "千川视频素材",
          isIneff,
          isDupOrReject,
          isZeroSpend,
          isProtectedActive,
          spendVal,
          reasons,
          hit,
        });
      }
      return results;
    }

    function openQianchuanCleanerDrawer() {
      ensureShadowHud();
      if (!hudRoot) return;
      if (qcUploaderDrawerEl) qcUploaderDrawerEl.style.display = "none";
      if (!qcCleanerDrawerEl) {
        qcCleanerDrawerEl = document.createElement("div");
        qcCleanerDrawerEl.className = "gs-drawer";
        hudRoot.appendChild(qcCleanerDrawerEl);
      }
      const state = window.__GUASHOP_QC_CLEAN_FILTER__ || { inefficient: true, duplicate: true, zeroSpend: false };
      window.__GUASHOP_QC_CLEAN_FILTER__ = state;

      const rerender = () => {
        const scanned = scanQianchuanMaterialCandidates(state);
        const ineffCnt = scanned.filter((x) => x.isIneff).length;
        const dupCnt = scanned.filter((x) => x.isDupOrReject).length;
        const zeroCnt = scanned.filter((x) => x.isZeroSpend).length;
        const protCnt = scanned.filter((x) => x.isProtectedActive).length;
        const hitList = scanned.filter((x) => x.hit);

        const hitHtml = hitList.length
          ? hitList.slice(0, 30).map((h) => `
              <div class="gs-row">
                <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escOvHtml(h.title)}">${escOvHtml(h.title)}</span>
                <span style="padding:1px 6px;border-radius:4px;background:#FEF2F2;border:1px solid #FCA5A5;color:#DC2626;font-size:10.5px;font-weight:700;white-space:nowrap;">${escOvHtml(h.reasons.join(" · "))}</span>
              </div>
            `).join("")
          : `<div style="padding:12px;text-align:center;color:#64748B;background:#F8FAFC;border-radius:8px;">当前页暂未扫描到符合勾选条件的低效/搬运废片（请先切到千川「工具 -> 视频库 / 素材中心」列表页）</div>`;

        qcCleanerDrawerEl.innerHTML = `
          <div class="gs-drawer-hd">
            <span>瓜瓜千川废片管家 · 低效/搬运/0消耗批量清理</span>
            <span id="gsCloseQcClean" style="cursor:pointer;font-size:16px;padding:0 4px;">×</span>
          </div>
          <div class="gs-drawer-bd">
            <div style="display:flex;gap:10px;flex-wrap:wrap;padding:7px 9px;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;font-size:11.5px;font-weight:700;">
              <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer;">
                <input type="checkbox" id="gsQcChkIneff" ${state.inefficient ? "checked" : ""} /><span>低效/低质标 (${ineffCnt})</span>
              </label>
              <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer;">
                <input type="checkbox" id="gsQcChkDup" ${state.duplicate ? "checked" : ""} /><span>搬运/拒审 (${dupCnt})</span>
              </label>
              <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer;">
                <input type="checkbox" id="gsQcChkZero" ${state.zeroSpend ? "checked" : ""} /><span>0消耗死素材 (${zeroCnt})</span>
              </label>
            </div>
            <div id="gsQcCleanStatus" style="font-size:11.5px;color:#334155;padding:6px 9px;border-radius:7px;background:#ECFDF5;border:1px solid #A7F3D0;">
              本页共识别 <b>${scanned.length}</b> 条素材 · 命中待清理 <b style="color:#DC2626;">${hitList.length}</b> 条 · 自动保护在投跑量(>¥50) <b>${protCnt}</b> 条
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button type="button" class="gs-btn" id="gsQcRescanBtn">重新扫描本页</button>
              <button type="button" class="gs-btn gs-btn-pri" id="gsQcCheckMatchedBtn" ${!hitList.length ? "disabled" : ""}>一键勾选命中废片 (${hitList.length})</button>
              <button type="button" class="gs-btn gs-btn-danger" id="gsQcBatchDelBtn" ${!hitList.length ? "disabled" : ""}>批量清理已勾选</button>
            </div>
            <div style="display:flex;flex-direction:column;gap:5px;max-height:36vh;overflow-y:auto;">
              ${hitHtml}
            </div>
          </div>
        `;
        qcCleanerDrawerEl.style.display = "flex";
        qcCleanerDrawerEl.querySelector("#gsCloseQcClean").onclick = () => { qcCleanerDrawerEl.style.display = "none"; };
        qcCleanerDrawerEl.querySelector("#gsQcChkIneff").onchange = (e) => { state.inefficient = e.target.checked; rerender(); };
        qcCleanerDrawerEl.querySelector("#gsQcChkDup").onchange = (e) => { state.duplicate = e.target.checked; rerender(); };
        qcCleanerDrawerEl.querySelector("#gsQcChkZero").onchange = (e) => { state.zeroSpend = e.target.checked; rerender(); };
        qcCleanerDrawerEl.querySelector("#gsQcRescanBtn").onclick = rerender;

        const chkBtn = qcCleanerDrawerEl.querySelector("#gsQcCheckMatchedBtn");
        if (chkBtn) {
          chkBtn.onclick = () => {
            let ticked = 0;
            for (const h of hitList) {
              h.el.style.outline = "2px dashed #EF4444";
              if (h.chk) {
                const isChecked = Boolean(h.chk.checked || h.chk.getAttribute("aria-checked") === "true");
                if (!isChecked) h.chk.click();
                ticked += 1;
              }
            }
            const st = qcCleanerDrawerEl.querySelector("#gsQcCleanStatus");
            if (st) st.innerHTML = `已在当前千川页面自动勾选并红框标出 <b style="color:#DC2626;">${ticked}</b> 条命中废片（已排除 ${protCnt} 条跑量保护素材），核对无误后可点右侧「批量清理已勾选」`;
          };
        }

        const delBtn = qcCleanerDrawerEl.querySelector("#gsQcBatchDelBtn");
        if (delBtn) {
          delBtn.onclick = () => {
            const st = qcCleanerDrawerEl.querySelector("#gsQcCleanStatus");
            // Safety Gate 1: Automatically uncheck any protected high-spend (`>¥50`) active rows if accidentally checked
            let uncheckedProt = 0;
            for (const item of scanned) {
              if (item.isProtectedActive && item.chk) {
                const isOn = Boolean(item.chk.checked || item.chk.getAttribute("aria-checked") === "true");
                if (isOn) {
                  item.chk.click();
                  uncheckedProt += 1;
                }
              }
            }
            // Safety Gate 2: Require at least 1 matched waste row to actually be checked on the page
            const checkedHits = hitList.filter((h) => h.chk && (h.chk.checked || h.chk.getAttribute("aria-checked") === "true"));
            if (!checkedHits.length) {
              if (st) st.textContent = "尚未在页面勾选任何待删废片：请先点击上方「 一键勾选命中废片」核对红框条目后再点批量清理！";
              return;
            }
            const ok = window.confirm(
              `【二次安全确认】\n即将触发千川页面批量删除当前已勾选的 ${checkedHits.length} 条废片（已自动排除消耗>¥50的跑量素材 ${protCnt} 条${uncheckedProt ? `，并自动取消误勾跑量素材 ${uncheckedProt} 条` : ""}）。\n\n确认继续打开千川批量删除确认框吗？`
            );
            if (!ok) return;
            // Safety Gate 3: Strictly exclude per-row "删除" buttons inside `tbody` / cards so we NEVER click Row #1's single-item delete!
            const isInsideItemRow = (node) => Boolean(
              node && node.closest && node.closest('tbody, [class*="table-tbody"], [class*="table-tr"], [class*="arco-table-tr"], [class*="auxo-table-tr"], [class*="byted-table-tr"], [class*="video-card"], [class*="material-card"], [class*="creative-card"]')
            );
            const toolbarCands = Array.from(document.querySelectorAll("button, span")).filter((el) => !isInsideItemRow(el));
            const batchExplicitBtn = toolbarCands.find((el) => /^(批量删除|删除所选|批量清理|删除已选)/.test(String(el.textContent || "").trim()));
            const batchToolbarDelBtn = batchExplicitBtn || toolbarCands.find((el) => /^删除(\s*\(\d+\))?$/.test(String(el.textContent || "").trim()));
            if (batchToolbarDelBtn) {
              batchToolbarDelBtn.click();
              if (st) st.textContent = "已触发千川顶部批量删除确认弹窗，请在网页弹窗中最终确认提交。";
            } else {
              if (st) st.textContent = "未定位到千川顶部「批量删除」工具栏按钮，请确认当前页面批量操作栏已展开后在网页顶部点批量删除。";
            }
          };
        }
      };
      rerender();
    }
    window.__GUASHOP_QC_OPEN_CLEANER__ = openQianchuanCleanerDrawer;

    function decorateCardsWithActions(items) {
      if (!Array.isArray(items) || !items.length || !document.body) return;
      const host = String(location.hostname || "").toLowerCase();
      if (!/(jinritemai\.com|oceanengine\.com|chanmama\.com|kuaishou\.com|kwaixiaodian\.com)/.test(host)) return;

      if (!document.getElementById("gsExtCardActionCss") && document.head && document.head.appendChild) {
        const st = document.createElement("style");
        st.id = "gsExtCardActionCss";
        st.textContent = `
          .gs-ext-card-bar { display:inline-flex; align-items:center; gap:4px; margin-top:4px; padding:2px 6px; border-radius:999px; background:rgba(15,23,42,0.86); border:1px solid rgba(59,130,246,0.65); z-index:30; font-family:'Microsoft YaHei',sans-serif; }
          .gs-ext-card-pill { border:none; background:transparent; color:#E2E8F0; font-size:10.5px; font-weight:700; padding:1px 5px; border-radius:999px; cursor:pointer; line-height:1.35; white-space:nowrap; }
          .gs-ext-card-pill:hover { background:#2563EB; color:#FFFFFF; }
          .gs-ext-card-pill.is-star { color:#FDE047; }
          .gs-ext-card-pill.is-cam { color:#38BDF8; }
        `;
        document.head.appendChild(st);
      }

      const candidates = Array.from(
        document.querySelectorAll('tbody tr, [class*="auxo-table-tr"], [class*="arco-table-tr"], [class*="merch-card"], [class*="goods-card"], [class*="product-card"], [class*="video-card"], [class*="videoCard"], [class*="VideoCard"], [class*="shortVideo"], [class*="short-video-card"], [class*="inspirationCard"], [class*="caseCard"], [class*="creative-card"]')
      ).slice(0, 65);

      // Also include Buyin爆款视频 & Fxg短视频运营 flex div cards
      if (host.includes("buyin.jinritemai.com") || host.includes("fxg.jinritemai.com")) {
        for (const dc of Array.from(document.querySelectorAll("div"))) {
          if (candidates.length >= 85) break;
          const chCnt = dc.children ? dc.children.length : 0;
          if (chCnt < 2 || chCnt > 14) continue;
          const t = String(dc.innerText || "");
          if (t.length >= 16 && t.length <= 700 && /(总播放量|已选类目结算金额|播放量|成交金额|去跟拍|查看脚本)/.test(t)) {
            const hits = t.match(/总播放量|已选类目结算金额|播放量|成交金额|去跟拍/g);
            if (!hits || hits.length <= 4) candidates.push(dc);
          }
        }
      }

      for (const el of candidates) {
        if (!el || typeof el.getAttribute !== "function" || typeof el.setAttribute !== "function" || el.getAttribute("data-gs-bar-mounted") === "1") continue;
        const txt = String(el.innerText || "");
        if (!txt || txt.length < 8) continue;
        const matched = items.find((it) => {
          const pn = String(it.product_name || "").slice(0, 14);
          const tt = String(it.title || "").slice(0, 14);
          return (pn.length >= 4 && txt.includes(pn)) || (tt.length >= 4 && txt.includes(tt));
        });
        if (!matched) continue;
        el.setAttribute("data-gs-bar-mounted", "1");

        const bar = document.createElement("div");
        bar.className = "gs-ext-card-bar";
        bar.innerHTML = `
          <button type="button" class="gs-ext-card-pill" data-act="view">查看商品</button>
          <button type="button" class="gs-ext-card-pill is-cam" data-act="img1688">1688图搜</button>
          <button type="button" class="gs-ext-card-pill" data-act="copy">复制链接</button>
          <button type="button" class="gs-ext-card-pill is-star" data-act="pick">加入选品</button>
        `;
        bar.onclick = async (ev) => {
          ev.stopPropagation();
          const b = ev.target && ev.target.closest ? ev.target.closest("[data-act]") : null;
          if (!b) return;
          const act = b.getAttribute("data-act");
          const link = resolveItemProductLink(matched);
          if (act === "view") {
            if (link) window.open(link, "_blank", "noopener");
          } else if (act === "img1688") {
            const liveImg = el.querySelector && el.querySelector("img") ? (el.querySelector("img").currentSrc || el.querySelector("img").src || "") : "";
            await trigger1688ImageSearchOnPage({ ...matched, image_url: matched.product_cover || matched.cover_url || liveImg }, b);
          } else if (act === "copy") {
            const ok = await copyTextOnPage(link || matched.product_name || matched.title);
            b.textContent = ok ? "已复制" : "复制失败";
            setTimeout(() => { b.textContent = "复制链接"; }, 1600);
          } else if (act === "pick") {
            await pushSelfPicksToApp([matched], b);
          }
        };
        const targetCell = el.tagName === "TR" ? ((el.children && (el.children[1] || el.children[0])) || el) : el;
        if (targetCell && typeof targetCell.appendChild === "function") targetCell.appendChild(bar);
      }
    }

    function broadcastToChildFrames(msgObj) {
      if (!isTopWindow || !document.querySelectorAll) return 0;
      let sent = 0;
      for (const fr of Array.from(document.querySelectorAll("iframe"))) {
        try {
          if (fr && fr.contentWindow) {
            fr.contentWindow.postMessage(msgObj, "*");
            sent += 1;
          }
        } catch (_) {}
      }
      return sent;
    }

    function buildQuickNavHtml() {
      const host = hostLower;
      let links = [];
      if (host.includes("compass.jinritemai.com") || host.includes("fxg.jinritemai.com")) {
        links = [
          ["短视频运营", "https://fxg.jinritemai.com/ffa/content-tool/short-video"],
          ["视频销量TOP200", "https://compass.jinritemai.com/shop/chance/rank-video?rank_type=1"],
          ["商品短视频榜", "https://compass.jinritemai.com/shop/chance/merchandise-product-rank?rank_type=5"],
          ["视频达人榜", "https://compass.jinritemai.com/shop/chance/video-talent-rank?rank_type=2"]
        ];
      } else if (host.includes("buyin.jinritemai.com")) {
        links = [
          ["爆款视频榜", "https://buyin.jinritemai.com/dashboard/inspiration-center/hot-video"],
          ["百应选品广场", "https://buyin.jinritemai.com/dashboard/merch-picking-library"],
          ["达人广场", "https://buyin.jinritemai.com/dashboard/servicehall/daren-square"]
        ];
      } else if (host.includes("ad.qq.com") || host.includes("e.qq.com") || host.includes("admuse.qq.com") || host.includes("weixin.qq.com") || host.includes("newrank.cn")) {
        links = [
          ["Creative+创意榜单", "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION"],
          ["视频号洞察", "https://ad.qq.com/cm/creative-assets?page=CREATIVE_WXINSIGHT"],
          ["热推商品榜", "https://ad.qq.com/cm/optimization/recommend"],
          ["脚本榜单", "https://ad.qq.com/cm/creative-assets?page=CREATIVE_SCRIPT_OPP"]
        ];
      } else if (host.includes("chanmama.com")) {
        links = [
          ["带货视频榜", "https://www.chanmama.com/awemeRank"],
          ["千川投流榜", "https://ad.chanmama.com/"],
          ["潜力爆品榜", "https://www.chanmama.com/productRank"]
        ];
      } else if (host.includes("qianchuan.jinritemai.com")) {
        links = [
          ["千川后台主页", "https://qianchuan.jinritemai.com/"],
          ["千川外部投流榜", "https://ad.chanmama.com/"]
        ];
      } else if (host.includes("kuaishou.com") || host.includes("kwaixiaodian.com")) {
        links = [
          ["金牛跑量素材榜", "https://niu.e.kuaishou.com/"],
          ["快手电商罗盘", "https://s.kwaixiaodian.com/"]
        ];
      }
      if (!links.length) return "";
      return `<span style="color:#475569;">|</span>` + links.map(([lbl, href]) =>
        `<a href="${href}" target="_top" style="color:#93C5FD;text-decoration:none;font-size:11px;font-weight:700;white-space:nowrap;">${lbl}</a>`
      ).join(`<span style="color:#475569;">·</span>`);
    }

    function ensureOverlayDock() {
      if (!isTopWindow) return;
      if (document.getElementById("guashop-ext-floating-dock") || !document.body || isBlockedNow()) return;
      const box = document.createElement("div");
      box.id = "guashop-ext-floating-dock";
      box.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:2147483640;display:flex;align-items:center;gap:8px;padding:7px 13px;border-radius:999px;background:rgba(15,23,42,0.94);border:1.5px solid #3B82F6;box-shadow:0 8px 24px rgba(15,23,42,0.34);color:#F8FAFC;font-family:'Microsoft YaHei',system-ui,sans-serif;font-size:12px;line-height:1;user-select:none;";
      const compassToolsHtml = isCompassHost ? `
        <button type="button" id="gsCompassIdxToggleBtn" style="height:25px;padding:0 10px;border:1px solid #10B981;border-radius:999px;background:${compassIdxEnabled ? "rgba(16,185,129,0.22)" : "rgba(71,85,105,0.28)"};color:#A7F3D0;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;">指数还原:${compassIdxEnabled ? "开" : "关"}</button>
        <button type="button" id="gsCompassDrawerBtn" style="height:25px;padding:0 10px;border:1px solid #34D399;border-radius:999px;background:rgba(16,185,129,0.14);color:#D1FAE5;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;">指数换算表</button>
      ` : "";
      const qianchuanToolsHtml = isQianchuanHost ? `
        <button type="button" id="gsQcPushPanelBtn" style="height:25px;padding:0 10px;border:1px solid #38BDF8;border-radius:999px;background:rgba(14,165,233,0.22);color:#E0F2FE;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;">推送裂变成片</button>
        <button type="button" id="gsQcCleanerBtn" style="height:25px;padding:0 10px;border:1px solid #F87171;border-radius:999px;background:rgba(239,68,68,0.20);color:#FECACA;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;">废片扫描清理</button>
      ` : "";
      box.innerHTML = `
        <span id="gsBuiltinExtDot" style="width:8px;height:8px;border-radius:50%;background:${autoSync ? "#10B981" : "#94A3B8"};display:inline-block;flex-shrink:0;"></span>
        <span id="gsBuiltinExtStatus" style="font-weight:700;color:#E2E8F0;white-space:nowrap;">${autoSync ? "瓜瓜外挂采集 · 自动抓取已开启" : "自动抓取已关闭（点「立即抓取」才采集）"}</span>
        ${buildQuickNavHtml()}
        <button type="button" id="gsInlineCloneToggleBtn" title="在页面每条视频行/卡片直接悬浮「复刻 / 裂变」一键送入主程序按钮" style="height:25px;padding:0 9px;border:1px solid #FB7185;border-radius:999px;background:${inlineCloneEnabled ? "rgba(225,29,72,0.25)" : "rgba(71,85,105,0.28)"};color:#FFE4E6;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;">行内复刻:${inlineCloneEnabled ? "开" : "关"}</button>
        ${compassToolsHtml}
        ${qianchuanToolsHtml}
        <button type="button" id="gsAutoHarvestToggleBtn" title="开启或关闭页面自动抓取（关闭后滚动或切换页面不会自动重复抓取）" style="height:25px;padding:0 10px;border:1px solid ${autoSync ? "#34D399" : "#94A3B8"};border-radius:999px;background:${autoSync ? "rgba(16,185,129,0.24)" : "rgba(71,85,105,0.45)"};color:${autoSync ? "#D1FAE5" : "#E2E8F0"};font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;">${autoSync ? "自动抓取:开" : "自动抓取:关"}</button>
        <button type="button" id="gsBuiltinExtBtn" style="height:25px;padding:0 11px;border:none;border-radius:999px;background:linear-gradient(90deg,#2563EB,#3B82F6);color:#FFF;font-size:11.5px;font-weight:700;cursor:pointer;white-space:nowrap;">立即抓取本页</button>
        <button type="button" id="gsBuiltinExtPickAllBtn" style="height:25px;padding:0 10px;border:1px solid #F59E0B;border-radius:999px;background:rgba(245,158,11,0.18);color:#FDE68A;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;">本页加选品</button>
        <span id="gsBuiltinExtHide" title="收起外挂悬浮条" style="cursor:pointer;color:#94A3B8;font-size:14px;padding:0 2px;">×</span>
      `;
      document.body.appendChild(box);
      const inlineCloneBtn = document.getElementById("gsInlineCloneToggleBtn");
      if (inlineCloneBtn) {
        inlineCloneBtn.onclick = () => {
          inlineCloneEnabled = !inlineCloneEnabled;
          try { localStorage.setItem("gs_inline_clone_on", inlineCloneEnabled ? "1" : "0"); } catch (_) {}
          inlineCloneBtn.textContent = `行内复刻:${inlineCloneEnabled ? "开" : "关"}`;
          inlineCloneBtn.style.background = inlineCloneEnabled ? "rgba(225,29,72,0.25)" : "rgba(71,85,105,0.28)";
          refreshVideoRowActionPills();
        };
      }
      const idxToggleBtn = document.getElementById("gsCompassIdxToggleBtn");
      const idxDrawerBtn = document.getElementById("gsCompassDrawerBtn");
      const qcPushBtn = document.getElementById("gsQcPushPanelBtn");
      const qcCleanBtn = document.getElementById("gsQcCleanerBtn");
      if (idxToggleBtn) {
        idxToggleBtn.onclick = () => {
          compassIdxEnabled = !compassIdxEnabled;
          try { localStorage.setItem("gs_compass_idx_on", compassIdxEnabled ? "1" : "0"); } catch (_) {}
          idxToggleBtn.textContent = `指数还原:${compassIdxEnabled ? "开" : "关"}`;
          idxToggleBtn.style.background = compassIdxEnabled ? "rgba(16,185,129,0.22)" : "rgba(71,85,105,0.28)";
          refreshCompassOverlayBadges();
        };
      }
      if (idxDrawerBtn) idxDrawerBtn.onclick = () => openCompassConverterDrawer();
      if (qcPushBtn) qcPushBtn.onclick = () => openQianchuanUploaderDrawer(null);
      if (qcCleanBtn) qcCleanBtn.onclick = () => openQianchuanCleanerDrawer();
      const btn = document.getElementById("gsBuiltinExtBtn");
      const pickAllBtn = document.getElementById("gsBuiltinExtPickAllBtn");
      const autoBtn = document.getElementById("gsAutoHarvestToggleBtn");
      const hide = document.getElementById("gsBuiltinExtHide");
      if (autoBtn) autoBtn.onclick = () => applyAutoSyncUi(!autoSync, true);
      if (hide) hide.onclick = () => { box.style.display = "none"; };
      if (btn) btn.onclick = () => {
        lastFp = "";
        syncedFpSet.clear();
        btn.textContent = "正在实时抓取...";
        broadcastToChildFrames({ type: "GUASHOP_TRIGGER_HARVEST" });
        Promise.resolve(harvestAndQueue(false)).catch(() => {});
      };
      if (pickAllBtn) pickAllBtn.onclick = async () => {
        const sentChild = broadcastToChildFrames({ type: "GUASHOP_TRIGGER_PICK_ALL" });
        const snap = (typeof window.__GUASHOP_EXT_HARVEST__ === "function" ? window.__GUASHOP_EXT_HARVEST__() : runSniffer());
        const items = (snap && Array.isArray(snap.items)) ? snap.items : [];
        if (!items.length) {
          if (sentChild > 0) {
            flashStatus("正在从内嵌创意榜单同步全部商品到自选库...");
          } else {
            flashStatus("当前页未检出可加选品的商品/视频卡片");
          }
          return;
        }
        await pushSelfPicksToApp(items, pickAllBtn);
      };
    }

    async function harvestAndQueue(isAuto) {
      if (isBlockedNow()) return;
      if (isAuto && !autoSync) return;
      ensureOverlayDock();
      const st = document.getElementById("gsBuiltinExtStatus");
      const btn = document.getElementById("gsBuiltinExtBtn");
      const snap = (typeof window.__GUASHOP_EXT_HARVEST__ === "function" ? window.__GUASHOP_EXT_HARVEST__() : runSniffer());
      const rawItems = (snap && Array.isArray(snap.items)) ? snap.items : [];
      // Strictly keep only real playable/resolvable video items (or explicit product-ID rank items on manual harvest), never empty preview thumbnails!
      const items = rawItems.filter((x) => {
        if (!x || typeof x !== "object") return false;
        const hasRealVideo = Boolean(x.video_url || x.aweme_id || (x.share_url && /(?:video\/|short-video\/|v\.douyin|v\.kuaishou|aweme_id=|modal_id=)/i.test(String(x.share_url))));
        if (hasRealVideo) return true;
        if (!isAuto && x.product_id) return true;
        return false;
      });
      if (!items.length) {
        try { if (isTopWindow || isAdmuseSubframe) refreshVideoRowActionPills(); } catch (_) {}
        if (!isAuto && isTopWindow) {
          const childCnt = broadcastToChildFrames({ type: "GUASHOP_TRIGGER_HARVEST" });
          if (childCnt > 0) {
            if (st) st.textContent = "正在提取内嵌 Creative+ 创意榜单视频...";
            if (btn) btn.textContent = "已触发抓取";
          } else {
            if (st) st.textContent = rawItems.length
              ? `本页仅含无视频流的商品缩略图 (${rawItems.length} 项)，已自动过滤纯图片`
              : "当前画面未检出可播放视频卡片（请切换到带视频的榜单或点播放）";
            if (btn) btn.textContent = "立即抓取本页";
          }
        }
        return;
      }
      const filteredSnap = { ...snap, items };
      // Never mutate React-managed DOM nodes on ByteDance SPAs (Shadow-DOM `refreshVideoRowActionPills` handles ALL sites safely!)
      const isByteDanceSpa = /(jinritemai\.com|oceanengine\.com|douyin\.com|douyinec\.com)/.test(hostLower);
      try { if (isTopWindow && !isByteDanceSpa) decorateCardsWithActions(items); } catch (_) {}
      try { if (isTopWindow || isAdmuseSubframe) refreshVideoRowActionPills(); } catch (_) {}
      const fp = items.map((x) => x.aweme_id || x.video_url || x.share_url || x.product_id || x.title).join("|");
      if (isAuto && (fp === lastFp || syncedFpSet.has(fp))) return;
      lastFp = fp;
      syncedFpSet.add(fp);

      // Primary fast path (<30ms): Direct localhost HTTP push -> instant UI broadcast in main app!
      const directRes = await postToApp("/api/ext/ingest", {
        ...filteredSnap,
        source: isAdmuseSubframe ? "admuse_subframe_http" : "external_overlay_http",
      });
      if (directRes && directRes.ok) {
        if (typeof directRes.auto_harvest_enabled === "boolean" && directRes.auto_harvest_enabled !== autoSync) {
          applyAutoSyncUi(directRes.auto_harvest_enabled, false);
        }
        if (isAdmuseSubframe && window.top) {
          try { window.top.postMessage({ type: "GUASHOP_CHILD_SYNCED", count: items.length, total: directRes.total || items.length }, "*"); } catch (_) {}
        }
        if (st) st.textContent = `已同步本页 ${items.length} 条真实视频回软件 (库共 ${directRes.total || items.length} 条)`;
        if (btn) btn.textContent = `已抓取 (${items.length})`;
        return;
      }

      // Guaranteed fallback path (when page CSP restricts localhost fetch): CDP / Qt WebEngine queue drainer
      window.__GUASHOP_BUILTIN_SYNC_QUEUE__.push(filteredSnap);
      if (st) st.textContent = `外挂已捕获 ${items.length} 条真实视频，正在回传软件...`;
      if (btn) btn.textContent = `再次抓取 (${items.length})`;
    }

    window.addEventListener("message", (ev) => {
      if (window.__GUASHOP_EXT_OVERLAY_ACTIVE_INSTANCE__ !== myInstanceId) return;
      const d = ev && ev.data;
      if (!d || typeof d !== "object") return;
      if (isAdmuseSubframe && d.type === "GUASHOP_TRIGGER_HARVEST") {
        lastFp = "";
        Promise.resolve(harvestAndQueue(false)).catch(() => {});
      } else if (isAdmuseSubframe && d.type === "GUASHOP_TRIGGER_PICK_ALL") {
        const snap = (typeof window.__GUASHOP_EXT_HARVEST__ === "function" ? window.__GUASHOP_EXT_HARVEST__() : runSniffer());
        const items = (snap && Array.isArray(snap.items)) ? snap.items : [];
        if (items.length) Promise.resolve(pushSelfPicksToApp(items, null)).catch(() => {});
      } else if (isTopWindow && d.type === "GUASHOP_CHILD_SYNCED") {
        const st = document.getElementById("gsBuiltinExtStatus");
        const btn = document.getElementById("gsBuiltinExtBtn");
        if (st) st.textContent = `已实时同步创意榜单 ${d.count} 条视频回软件 (库共 ${d.total} 条)`;
        if (btn) btn.textContent = `已同步 (${d.count})`;
      }
    });

    const scheduleAutoHarvest = (ms = 650) => {
      if (window.__GUASHOP_EXT_OVERLAY_ACTIVE_INSTANCE__ !== myInstanceId) return;
      if (!autoSync) return;
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        if (window.__GUASHOP_EXT_OVERLAY_ACTIVE_INSTANCE__ !== myInstanceId) return;
        Promise.resolve(harvestAndQueue(true)).catch(() => {});
      }, ms);
      if (debounceTimer && typeof debounceTimer.unref === "function") debounceTimer.unref();
    };

    async function triggerDirectVideoActionOnPage(itemInfo, targetAction, triggerBtn) {
      const act = targetAction === "fission" ? "fission" : "clone";
      const origTxt = triggerBtn ? triggerBtn.textContent : "";
      if (triggerBtn) {
        triggerBtn.disabled = true;
        triggerBtn.textContent = act === "clone" ? "送复刻..." : "送裂变...";
      }
      flashStatus(act === "clone" ? "正在提取无水印原片并直达软件「1:1 爆款复刻」..." : "正在提取无水印原片并送入软件「一刀不剪」...");
      const reqPayload = {
        target_action: act,
        platform: latestPlatformGuess || "auto",
        page_url: String(location.href || ""),
        item: itemInfo || {},
      };
      try {
        const direct = await postToApp("/api/ext/direct_video_action", reqPayload, 10000);
        if (direct && direct.ok) {
          if (triggerBtn) triggerBtn.textContent = act === "clone" ? "已进复刻" : "已进裂变";
          flashStatus(direct.message || (act === "clone" ? "已切入软件「1:1 爆款复刻」并开始自动拉片拆镜！" : "已送入软件「一刀不剪 · 爆款裂变」！"));
        } else {
          // Guaranteed CSP-immune fallback: drained within <1s by Edge CDP daemon / Built-in WebEngine!
          window.__GUASHOP_EXT_ACTION_QUEUE__.push({ action: "direct_video_action", payload: reqPayload });
          if (triggerBtn) triggerBtn.textContent = act === "clone" ? "已送复刻" : "已送裂变";
          flashStatus(act === "clone" ? "已通过浏览器内核通道直达软件「1:1 爆款复刻」！" : "已通过浏览器内核通道送入「一刀不剪」！");
        }
      } finally {
        setTimeout(() => {
          if (triggerBtn) {
            triggerBtn.disabled = false;
            triggerBtn.textContent = origTxt || (act === "clone" ? "复刻" : "裂变");
          }
        }, 2200);
      }
    }

    function extractCleanRowTitle(containerEl) {
      const raw = String((containerEl && containerEl.innerText) || "");
      const lines = raw.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      for (const ln of lines) {
        if (ln.length < 4 || ln.length > 140) continue;
        if (/^(\d+|新上榜|[+-]?\d+(\.\d+)?%?|[¥￥]\s*[\d,.万-]+|\d+\s*万\s*-\s*\d+\s*万|\d{2}\/\d{2}\s+\d{2}:\d{2})$/.test(ln)) continue;
        if (/^(查看详情|播放视频|数据分析|收藏|去跟拍|复刻|裂变)$/.test(ln)) continue;
        return ln;
      }
      return lines[0] || "榜单爆款视频";
    }

    function matchHarvestedVideoForNode(nodeEl, awemeIdHint, coverSrc, titleHint) {
      const pool = Array.isArray(latestHarvestedItems) ? latestHarvestedItems : [];
      let matched = null;
      if (awemeIdHint && pool.length) {
        matched = pool.find((x) => String(x.aweme_id || "") === awemeIdHint || String(x.share_url || "").includes(awemeIdHint) || String(x.cover_url || "").includes(awemeIdHint));
      }
      if (!matched && coverSrc && pool.length) {
        const covTokenM = coverSrc.match(/\/([A-Za-z0-9_-]{14,64})(?:~|\?|\.(?:jpg|jpeg|png|webp|image))/i);
        const covTok = covTokenM ? covTokenM[1] : "";
        if (covTok && covTok.length >= 12) {
          matched = pool.find((x) => String(x.cover_url || "").includes(covTok));
        }
      }
      if (!matched && titleHint && titleHint.length >= 5 && pool.length) {
        const cleanPrefix = titleHint.replace(/[.…\s]+$/g, "").slice(0, 10);
        if (cleanPrefix.length >= 4) {
          matched = pool.find((x) => {
            const xt = String(x.title || x.product_name || "");
            return xt && (xt.includes(cleanPrefix) || cleanPrefix.includes(xt.slice(0, 8)));
          });
        }
      }
      const effAweme = awemeIdHint || String((matched && matched.aweme_id) || "");
      const effVideoUrl = String((matched && matched.video_url) || "");
      let effShareUrl = String((matched && matched.share_url) || "");
      if (!effShareUrl && effAweme && /^\d{18,21}$/.test(effAweme) && /(jinritemai|oceanengine|douyin|chanmama)/i.test(hostLower)) {
        effShareUrl = `https://www.douyin.com/video/${effAweme}`;
      }
      if (!effAweme && !effVideoUrl && !effShareUrl) return null;
      return {
        title: (matched && matched.title && !/爆款带货视频$/.test(matched.title)) ? matched.title : (titleHint || (matched && matched.title) || "榜单爆款视频"),
        aweme_id: effAweme,
        video_url: effVideoUrl,
        share_url: effShareUrl,
        cover_url: String((matched && matched.cover_url) || coverSrc || ""),
        decode_key: String((matched && matched.decode_key) || ""),
        product_name: String((matched && matched.product_name) || ""),
        product_id: String((matched && matched.product_id) || ""),
      };
    }

    function isNodeVisibleAtPoint(containerEl, probeX, probeY) {
      if (!containerEl || typeof document.elementFromPoint !== "function") return true;
      try {
        for (const dr of [qcUploaderDrawerEl, qcCleanerDrawerEl, compassDrawerEl]) {
          if (dr && dr.style && dr.style.display && dr.style.display !== "none" && dr.getBoundingClientRect) {
            const drRect = dr.getBoundingClientRect();
            if (drRect.width > 20 && probeX + 54 >= drRect.left && probeX - 54 <= drRect.right && probeY + 14 >= drRect.top && probeY - 14 <= drRect.bottom) {
              return false;
            }
          }
        }
        const hit = document.elementFromPoint(probeX, probeY);
        if (!hit) return true;
        if (hit === containerEl || (containerEl.contains && containerEl.contains(hit))) return true;
        if (hudHost && (hit === hudHost || (hudHost.contains && hudHost.contains(hit)))) return true;
        const dock = document.getElementById("guashop-ext-floating-dock");
        if (dock && (hit === dock || (dock.contains && dock.contains(hit)))) return false;
        if (hit.contains && hit.contains(containerEl)) return true;
        // Arco/Auxo fixed-left/right column overlays render a separate row copy above the real scroll row:
        // accept the hit when it lands on a sibling table row aligned with the same vertical band.
        const hitRow = hit.closest ? hit.closest('tr, [class*="table-tr"], [class*="table-row"]') : null;
        if (hitRow && containerEl.getBoundingClientRect) {
          const a = hitRow.getBoundingClientRect();
          const b = containerEl.getBoundingClientRect();
          if (Math.abs(a.top - b.top) <= 6 && Math.abs(a.bottom - b.bottom) <= 6) return true;
        }
        return false;
      } catch (_) {
        return true;
      }
    }

    function refreshVideoRowActionPills() {
      if ((!isTopWindow && !isAdmuseSubframe) || !document.body || isBlockedNow()) return;
      ensureShadowHud();
      if (!videoActionLayer) return;
      videoActionLayer.innerHTML = "";
      if (!inlineCloneEnabled) return;
      if (!latestHarvestedItems || !latestHarvestedItems.length) {
        try { runSniffer(); } catch (_) {}
      }
      // Avoid cluttering when a full-height drawer/modal is open on top of Qianchuan upload
      const vh = window.innerHeight || 900;
      const vw = window.innerWidth || 1440;
      const targets = [];
      const seenEls = new Set();

      // 1) Table rows (Douyin Compass `compass.jinritemai.com`, Qianchuan material table, Chanmama rank table, Kuaishou Compass)
      const rowNodes = Array.from(
        document.querySelectorAll('tbody tr, [class*="auxo-table-tr"], [class*="arco-table-tr"], [class*="byted-table-tr"], [class*="ant-table-row"], [class*="el-table__row"]')
      );
      for (const tr of rowNodes) {
        if (targets.length >= 28) break;
        if (!tr || seenEls.has(tr)) continue;
        if (tr.closest && tr.closest('[class*="fixed-left"], [class*="fixed-right"]')) continue;
        const rCls = String(tr.className || "");
        if (/(measure-row|placeholder|summary-row)/i.test(rCls)) continue;
        const rr = tr.getBoundingClientRect();
        if (rr.height < 36 || rr.width < 260 || rr.bottom < 58 || rr.top > vh - 52) continue;

        const imgs = Array.from(tr.querySelectorAll("img"));
        const covImg = imgs.find((im) => {
          const ir = im.getBoundingClientRect();
          const s = String(im.currentSrc || im.src || "");
          return ir.width >= 24 && ir.height >= 24 && /^https?:\/\//i.test(s) && !/(avatar|icon|logo|empty)/i.test(s);
        });
        if (!covImg) continue;
        const covSrc = String(covImg.currentSrc || covImg.src || "");
        let aid = "";
        const mImg = covSrc.match(/(?:webcast-cover\/|\/)(\d{18,21})(?:~|\/|\?|$)/);
        if (mImg) aid = mImg[1];
        if (!aid) {
          for (const a of Array.from(tr.querySelectorAll("a[href]"))) {
            const mh = String(a.getAttribute("href") || "").match(/(?:video\/|aweme_id=|item_id=|material_id=)(\d{18,21})/);
            if (mh) { aid = mh[1]; break; }
          }
        }
        const titleCell = (covImg.closest && covImg.closest('td, [class*="table-td"], [class*="table-cell"]')) || (tr.children && (tr.children[1] || tr.children[0])) || tr;
        const titleTxt = extractCleanRowTitle(titleCell);
        const itemData = matchHarvestedVideoForNode(tr, aid, covSrc, titleTxt);
        if (!itemData) continue;

        const cr = titleCell.getBoundingClientRect();
        const anchorRight = (cr.width >= 150 && cr.right <= vw - 12) ? cr.right : Math.min(vw - 20, rr.left + Math.min(460, rr.width * 0.42));
        const leftPx = Math.max(Math.round(cr.left + 52), Math.round(anchorRight - 102));
        const topPx = Math.round(rr.top + (rr.height - 26) / 2);
        if (!isNodeVisibleAtPoint(tr, Math.min(vw - 8, leftPx + 45), Math.min(vh - 8, Math.max(8, topPx + 13)))) continue;
        seenEls.add(tr);
        targets.push({ left: leftPx, top: topPx, item: itemData });
      }

      // 2) Grid video cards (Buyin, Fxg Short-Video Ops, Kuaishou Jinniu, Tencent Creative+, Chanmama Creative, Douyin)
      if (targets.length < 24) {
        const cardNodes = Array.from(
          document.querySelectorAll('[class*="video-card"], [class*="videoCard"], [class*="VideoCard"], [class*="creative-card"], [class*="short-video-card"], [class*="shortVideo"], [class*="inspirationCard"], [class*="caseCard"]')
        );
        for (const card of cardNodes) {
          if (targets.length >= 28) break;
          if (!card || seenEls.has(card)) continue;
          const cr = card.getBoundingClientRect();
          if (cr.width < 120 || cr.width > 560 || cr.height < 120 || cr.bottom < 64 || cr.top > vh - 54) continue;
          const covImg = card.querySelector("img");
          const vidEl = card.querySelector("video");
          const covSrc = covImg ? String(covImg.currentSrc || covImg.src || "") : (vidEl ? String(vidEl.poster || "") : "");
          let aid = "";
          const mImg = covSrc.match(/(\d{18,21})/);
          if (mImg) aid = mImg[1];
          const titleTxt = extractCleanRowTitle(card);
          const itemData = matchHarvestedVideoForNode(card, aid, covSrc, titleTxt);
          if (!itemData && !(vidEl && /^https?:\/\//i.test(String(vidEl.currentSrc || vidEl.src || "")))) continue;
          const effItem = itemData || {
            title: titleTxt,
            aweme_id: aid,
            video_url: String(vidEl.currentSrc || vidEl.src || ""),
            share_url: String(location.href || ""),
            cover_url: covSrc,
          };
          const mediaBox = (covImg && covImg.getBoundingClientRect().height >= 60 ? covImg.getBoundingClientRect() : cr);
          const leftPx = Math.max(8, Math.round(mediaBox.right - 102));
          const topPx = Math.max(8, Math.round(mediaBox.top + 6));
          if (!isNodeVisibleAtPoint(card, Math.min(vw - 8, leftPx + 45), Math.min(vh - 8, Math.max(8, topPx + 13)))) continue;
          seenEls.add(card);
          targets.push({ left: leftPx, top: topPx, item: effItem });
        }
      }

      for (const tg of targets) {
        const bar = document.createElement("div");
        bar.className = "gs-row-act-bar";
        bar.style.left = `${tg.left}px`;
        bar.style.top = `${tg.top}px`;

        const btnClone = document.createElement("button");
        btnClone.type = "button";
        btnClone.className = "gs-row-act-btn gs-row-act-clone";
        btnClone.textContent = "复刻";
        btnClone.title = `一键无水印拉取并直达软件「1:1 爆款复刻」：${tg.item.title || ""}`;
        btnClone.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          triggerDirectVideoActionOnPage(tg.item, "clone", btnClone);
        };

        const btnFis = document.createElement("button");
        btnFis.type = "button";
        btnFis.className = "gs-row-act-btn gs-row-act-fission";
        btnFis.textContent = "裂变";
        btnFis.title = `一键送入软件「一刀不剪 · 1改N裂变」：${tg.item.title || ""}`;
        btnFis.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          triggerDirectVideoActionOnPage(tg.item, "fission", btnFis);
        };

        bar.appendChild(btnClone);
        bar.appendChild(btnFis);
        videoActionLayer.appendChild(bar);
      }
    }

    let badgeRaf = 0;
    const scheduleCompassBadgeRefresh = () => {
      if (!isTopWindow && !isAdmuseSubframe) return;
      if (badgeRaf) return;
      const run = () => {
        badgeRaf = 0;
        if (isTopWindow && isCompassHost) {
          try { refreshCompassOverlayBadges(); } catch (_) {}
        }
        try { refreshVideoRowActionPills(); } catch (_) {}
      };
      if (typeof requestAnimationFrame === "function") badgeRaf = requestAnimationFrame(run);
      else badgeRaf = setTimeout(run, 80);
    };

    // Hover quick `1688以图搜同款` capsule on any product/video thumbnail (Zero #root DOM mutation + auto-hide!)
    let hoverHideTimer = null;
    if (isTopWindow && typeof document !== "undefined") {
      document.addEventListener("mouseover", (e) => {
        if (window.__GUASHOP_EXT_OVERLAY_ACTIVE_INSTANCE__ !== myInstanceId || isBlockedNow()) return;
        const t = e && e.target;
        if (t && hudHost && (t === hudHost || hudHost.contains(t))) {
          if (hoverHideTimer) { clearTimeout(hoverHideTimer); hoverHideTimer = null; }
          return;
        }
        if (!t || t.tagName !== "IMG") {
          if (hoverCamBtn && hoverCamBtn.style.display !== "none" && !hoverHideTimer) {
            hoverHideTimer = setTimeout(() => {
              if (hoverCamBtn) hoverCamBtn.style.display = "none";
              hoverHideTimer = null;
            }, 1600);
          }
          return;
        }
        const src = String(t.currentSrc || t.src || "").trim();
        if (!/^https?:\/\//i.test(src) || /\.svg(\?|$)/i.test(src) || /(avatar|logo|icon|empty|placeholder)/i.test(src)) return;
        const r = t.getBoundingClientRect();
        if (r.width < 38 || r.height < 38 || r.width > 560) return;
        if (hoverHideTimer) { clearTimeout(hoverHideTimer); hoverHideTimer = null; }
        ensureShadowHud();
        if (!hoverCamBtn) return;
        const rowEl = t.closest ? (t.closest("tr") || t.closest('[class*="card"]') || t.parentElement) : t.parentElement;
        const rowTxt = rowEl ? String(rowEl.innerText || "").split(/\n+/)[0].trim().slice(0, 64) : "";
        hoverCamTarget = { image_url: src, product_name: rowTxt };
        hoverCamBtn.style.display = "inline-flex";
        hoverCamBtn.style.top = Math.max(4, Math.round(r.top + 4)) + "px";
        hoverCamBtn.style.left = Math.max(4, Math.round(r.left + 4)) + "px";
      }, { passive: true });
    }

    // Built-in QtWebEngine lacks proprietary H.264/HEVC decoders (shows xgplayer "不支持的音频/视频格式"):
    // automatically intercept video playback / codec errors and hand off to GuaShop's Windows GPU Media Foundation player!
    function installBuiltinWebEngineVideoBridge() {
      if (isNodeTestEnv || typeof document === "undefined") return;
      let lacksH264 = Boolean(window.__GUASHOP_IS_BUILTIN_WEBENGINE__);
      try {
        const probeVid = document.createElement("video");
        if (probeVid && typeof probeVid.canPlayType === "function") {
          const sup = probeVid.canPlayType('video/mp4; codecs="avc1.42E01E"');
          if (!sup) lacksH264 = true;
        }
      } catch (_) {}
      if (!lacksH264) return;

      let lastClickCtx = { ts: 0, title: "", cover_url: "", aweme_id: "", perfIdx: 0 };
      let lastAutoLaunchKey = "";
      let lastAutoLaunchTs = 0;

      const isDirectPlayableUrl = (u) => {
        const s = String(u || "").trim();
        if (!/^https?:\/\//i.test(s)) return false;
        const low = s.toLowerCase();
        if (/(obj\/eden|ies-fe|ecom-fe|lottie|byteimg\.com|~tplv-|\.(?:jpg|jpeg|png|webp|gif|svg|image|js|css)(\?|$))/i.test(low)) return false;
        return /(\.(?:mp4|m4v|mov)(\?|$)|douyinvod|bytevcloudcdn|zjcdn\.com\/video|ecombdvideo|\/aweme\/v1\/play|mime_type=video_mp4|kwaicdn|kwimgs|finder\.video\.qq|wxsnsdy\.tc\.qq|adsmind\.gdtimg|svp\.tencent-cloud\.com\/encfile|xhscdn)/i.test(low);
      };

      const dispatchNativeGpuPlay = (info, manualClick = false) => {
        if (!info || (!info.video_url && !info.aweme_id && !info.share_url)) return;
        const key = String(info.video_url || info.aweme_id || info.share_url);
        const now = Date.now();
        if (!manualClick && key === lastAutoLaunchKey && now - lastAutoLaunchTs < 3800) return;
        lastAutoLaunchKey = key;
        lastAutoLaunchTs = now;
        const reqPayload = {
          target_action: "preview",
          platform: latestPlatformGuess || "auto",
          page_url: String(location.href || ""),
          item: {
            title: info.title || "网页高清带货视频",
            video_url: info.video_url || "",
            share_url: info.share_url || (info.aweme_id ? `https://www.douyin.com/video/${info.aweme_id}` : ""),
            aweme_id: info.aweme_id || "",
            cover_url: info.cover_url || "",
          },
        };
        flashStatus(`正在唤起瓜瓜 GPU 原画硬解播放器秒播：${String(reqPayload.item.title).slice(0, 22)}...`);
        postToApp("/api/ext/direct_video_action", reqPayload, 4000).then((res) => {
          if (!res || !res.ok) {
            window.__GUASHOP_EXT_ACTION_QUEUE__.push({ action: "direct_video_action", payload: reqPayload });
          }
        }).catch(() => {
          window.__GUASHOP_EXT_ACTION_QUEUE__.push({ action: "direct_video_action", payload: reqPayload });
        });
      };

      const resolveActiveDrawerOrVideoInfo = (vidEl, containerEl) => {
        let vUrl = "";
        let aid = "";
        let cov = "";
        let ttl = "";
        if (vidEl) {
          const candSrc = String(vidEl.currentSrc || vidEl.src || (vidEl.getAttribute && vidEl.getAttribute("src")) || "");
          if (isDirectPlayableUrl(candSrc)) vUrl = candSrc;
          if (!vUrl && vidEl.querySelectorAll) {
            for (const sEl of Array.from(vidEl.querySelectorAll("source"))) {
              const su = String(sEl.src || (sEl.getAttribute && sEl.getAttribute("src")) || "");
              if (isDirectPlayableUrl(su)) { vUrl = su; break; }
            }
          }
          if (vidEl.poster && /^https?:/i.test(vidEl.poster)) cov = vidEl.poster;
        }
        const box = containerEl || (vidEl && vidEl.closest && vidEl.closest('[class*="drawer"], [class*="modal"], [class*="dialog"], [class*="player"], [class*="xgplayer"]')) || null;
        if (box) {
          const lines = String(box.innerText || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
          for (const ln of lines) {
            if (ln.length >= 4 && ln.length <= 120 && !/(不支持的音频|视频格式|请试试|刷新|观看店铺|已为您唤起|弹出高清播放|00:00)/.test(ln)) {
              ttl = ln;
              break;
            }
          }
        }
        if (!ttl && Date.now() - lastClickCtx.ts < 12000) ttl = lastClickCtx.title;
        if (!cov && Date.now() - lastClickCtx.ts < 12000) cov = lastClickCtx.cover_url;
        if (!aid && Date.now() - lastClickCtx.ts < 12000) aid = lastClickCtx.aweme_id;

        if (!vUrl && typeof performance !== "undefined" && typeof performance.getEntriesByType === "function") {
          const entries = performance.getEntriesByType("resource") || [];
          const startIdx = (Date.now() - lastClickCtx.ts < 10000) ? Math.max(0, lastClickCtx.perfIdx - 2) : Math.max(0, entries.length - 25);
          for (let i = entries.length - 1; i >= startIdx; i--) {
            const en = String((entries[i] && entries[i].name) || "");
            if (isDirectPlayableUrl(en)) { vUrl = en; break; }
          }
        }
        try { runSniffer(); } catch (_) {}
        if ((!vUrl || !aid) && Array.isArray(latestHarvestedItems) && latestHarvestedItems.length) {
          const hit = matchHarvestedVideoForNode(box, aid, cov, ttl) || latestHarvestedItems.find((x) => x.video_url) || null;
          if (hit) {
            if (!vUrl && hit.video_url) vUrl = hit.video_url;
            if (!aid && hit.aweme_id) aid = hit.aweme_id;
            if (!cov && hit.cover_url) cov = hit.cover_url;
            if (!ttl && hit.title) ttl = hit.title;
          }
        }
        if (!aid && vUrl) {
          const m = vUrl.match(/\b(7\d{18})\b/);
          if (m) aid = m[1];
        }
        return { video_url: vUrl, aweme_id: aid, cover_url: cov, title: ttl || "网页高清带货视频" };
      };

      const mountGpuFallbackOverlay = (hostBox, info) => {
        if (!hostBox || !hostBox.appendChild) return;
        let card = hostBox.querySelector(".gs-builtin-gpu-card");
        if (!card) {
          const cs = typeof getComputedStyle === "function" ? getComputedStyle(hostBox) : null;
          if (cs && cs.position === "static") hostBox.style.position = "relative";
          card = document.createElement("div");
          card.className = "gs-builtin-gpu-card";
          card.style.cssText = "position:absolute;inset:0;z-index:9999;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;padding:18px;background:rgba(15,23,42,0.92);color:#F8FAFC;text-align:center;font-family:'Microsoft YaHei',sans-serif;";
          hostBox.appendChild(card);
        }
        const prevKey = card.getAttribute("data-gs-vkey") || "";
        const curKey = String(info.video_url || info.aweme_id || info.title || "pending");
        if (prevKey === curKey) return;
        card.setAttribute("data-gs-vkey", curKey);
        const hasSource = Boolean(info.video_url || info.aweme_id);
        card.innerHTML = `
          <div style="font-size:13px;font-weight:800;color:#34D399;">${hasSource ? "已自动唤起瓜瓜 GPU 高清硬解播放器" : "内置精简浏览器不含 H.264 网页解码器"}</div>
          <div style="font-size:11.5px;color:#CBD5E1;line-height:1.45;max-width:260px;">${escOvHtml(String(info.title || "当前带货视频").slice(0, 48))}</div>
          <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:7px;margin-top:4px;">
            <button type="button" data-gs-gpu="play" style="padding:7px 13px;border:none;border-radius:7px;background:#10B981;color:#FFF;font-size:12px;font-weight:800;cursor:pointer;">弹出 GPU 高清播放</button>
            <button type="button" data-gs-gpu="fission" style="padding:7px 11px;border:1px solid #60A5FA;border-radius:7px;background:rgba(37,99,235,0.28);color:#DBEAFE;font-size:11.5px;font-weight:700;cursor:pointer;">送一刀不剪</button>
            <button type="button" data-gs-gpu="clone" style="padding:7px 11px;border:1px solid #FB7185;border-radius:7px;background:rgba(225,29,72,0.28);color:#FFE4E6;font-size:11.5px;font-weight:700;cursor:pointer;">1:1 复刻</button>
          </div>
        `;
        card.onclick = (ev) => {
          const b = ev.target && ev.target.closest ? ev.target.closest("[data-gs-gpu]") : null;
          if (!b) return;
          ev.preventDefault();
          ev.stopPropagation();
          const fresh = resolveActiveDrawerOrVideoInfo(hostBox.querySelector("video"), hostBox);
          const merged = {
            title: fresh.title || info.title,
            video_url: fresh.video_url || info.video_url,
            aweme_id: fresh.aweme_id || info.aweme_id,
            cover_url: fresh.cover_url || info.cover_url,
          };
          const act = b.getAttribute("data-gs-gpu");
          if (act === "play") dispatchNativeGpuPlay(merged, true);
          else triggerDirectVideoActionOnPage(merged, act, b);
        };
      };

      document.addEventListener("pointerdown", (e) => {
        const t = e && e.target;
        if (!t || !t.closest) return;
        if (t.closest("#guashop-ext-floating-dock, #guashop-shadow-hud-host, .gs-builtin-gpu-card")) return;
        const rowOrCard = t.closest('tbody tr, [class*="table-tr"], [class*="video-card"], [class*="videoCard"], [class*="VideoCard"], [class*="short-video"], [class*="creative-card"]');
        const img = (t.tagName === "IMG" ? t : (rowOrCard && rowOrCard.querySelector && rowOrCard.querySelector("img"))) || null;
        const covSrc = img ? String(img.currentSrc || img.src || "") : "";
        const mAid = covSrc.match(/\b(7\d{18})\b/);
        lastClickCtx = {
          ts: Date.now(),
          title: rowOrCard ? extractCleanRowTitle(rowOrCard) : "",
          cover_url: covSrc,
          aweme_id: mAid ? mAid[1] : "",
          perfIdx: (typeof performance !== "undefined" && performance.getEntriesByType) ? performance.getEntriesByType("resource").length : 0,
        };
      }, true);

      const handleMediaElement = (vEl) => {
        if (!vEl || vEl.tagName !== "VIDEO") return;
        try { vEl.pause(); } catch (_) {}
        const hostBox = (vEl.closest && vEl.closest('.xgplayer, [class*="xgplayer"], [class*="video-player"], [class*="player-container"]')) || vEl.parentElement;
        const info = resolveActiveDrawerOrVideoInfo(vEl, hostBox);
        if (hostBox) mountGpuFallbackOverlay(hostBox, info);
        if (info.video_url || info.aweme_id) dispatchNativeGpuPlay(info, false);
      };

      document.addEventListener("play", (e) => { if (e && e.target && e.target.tagName === "VIDEO") handleMediaElement(e.target); }, true);
      document.addEventListener("error", (e) => {
        const t = e && e.target;
        if (!t) return;
        if (t.tagName === "VIDEO") handleMediaElement(t);
        else if (t.tagName === "SOURCE" && t.parentElement && t.parentElement.tagName === "VIDEO") handleMediaElement(t.parentElement);
      }, true);

      setInterval(() => {
        if (window.__GUASHOP_EXT_OVERLAY_ACTIVE_INSTANCE__ !== myInstanceId || isBlockedNow()) return;
        for (const v of Array.from(document.querySelectorAll("video"))) {
          const r = v.getBoundingClientRect ? v.getBoundingClientRect() : { width: 0, height: 0 };
          if (r.width >= 100 && r.height >= 100 && (v.error || v.currentSrc || v.src || v.querySelector("source"))) {
            handleMediaElement(v);
          }
        }
        for (const errNode of Array.from(document.querySelectorAll('.xgplayer-error, [class*="xgplayer-error"], [class*="player-error"]'))) {
          const r = errNode.getBoundingClientRect ? errNode.getBoundingClientRect() : { width: 0, height: 0 };
          if (r.width >= 80 && r.height >= 40) {
            const hostBox = (errNode.closest && errNode.closest('.xgplayer, [class*="xgplayer"], [class*="player"]')) || errNode.parentElement;
            const info = resolveActiveDrawerOrVideoInfo(hostBox ? hostBox.querySelector("video") : null, hostBox);
            if (hostBox) mountGpuFallbackOverlay(hostBox, info);
            if (info.video_url || info.aweme_id) dispatchNativeGpuPlay(info, false);
          }
        }
      }, 650);
    }
    installBuiltinWebEngineVideoBridge();

    window.addEventListener("guashop:api-bucket-pushed", () => { scheduleAutoHarvest(900); scheduleCompassBadgeRefresh(); });
    window.addEventListener("scroll", () => {
      scheduleAutoHarvest(3200);
      scheduleCompassBadgeRefresh();
      if (hoverCamBtn) hoverCamBtn.style.display = "none";
    }, { passive: true, capture: true });
    window.addEventListener("resize", () => scheduleCompassBadgeRefresh(), { passive: true });
    document.addEventListener("click", (e) => {
      if (e.target && e.target.closest && (e.target.closest("#guashop-ext-floating-dock") || e.target.closest("#guashop-shadow-hud-host") || e.target.closest(".gs-ext-card-bar"))) return;
      setTimeout(scheduleCompassBadgeRefresh, 450);
    }, true);

    if (document.body) {
      ensureOverlayDock();
      scheduleCompassBadgeRefresh();
      scheduleAutoHarvest(650);
    } else {
      window.addEventListener("DOMContentLoaded", () => {
        if (window.__GUASHOP_EXT_OVERLAY_ACTIVE_INSTANCE__ !== myInstanceId) return;
        ensureOverlayDock();
        scheduleCompassBadgeRefresh();
        scheduleAutoHarvest(800);
      });
    }
    return wasMountedBefore ? "hot_upgraded" : "mounted";
  } catch (e) {
    return "err:" + String(e);
  }
})()"""


def get_external_overlay_js(live_port: int = 0, auto_harvest_enabled: bool = True) -> str:
    """Return zero-install external floating harvester capsule JS ('外挂拓展') auto-injected into Edge/Chrome (via CDP) and Built-in Browser."""
    return (
        _EXTERNAL_OVERLAY_TEMPLATE_JS
        .replace("__OVERLAY_VER__", EXTERNAL_OVERLAY_VERSION)
        .replace("__API_HOOK_EXPR__", _API_INTERCEPTOR_HOOK_JS)
        .replace("__SNIFFER_EXPR__", _BROWSER_SNIFFER_JS)
        .replace("__LIVE_PORT__", str(max(0, int(live_port or 0))))
        .replace("__AUTO_HARVEST_DEFAULT__", "true" if auto_harvest_enabled else "false")
    )


def _is_login_or_sso_tab_url(u: str) -> bool:
    low = str(u or "").lower()
    return any(
        k in low
        for k in (
            "/login",
            "/account/login",
            "/passport",
            "douyinec.com",
            "sso.oceanengine",
            "sso.e.qq.com",
            "rc-verifycenter",
            "id.kuaishou.com",
            "login.1688.com",
            "login.taobao.com",
            "chanmama.com/login",
            "channels.weixin.qq.com/login",
        )
    )


def _pick_best_platform_tab(tabs: list[dict[str, Any]], doms: tuple[str, ...]) -> dict[str, Any] | None:
    matched = [t for t in (tabs or []) if any(d in str(t.get("url") or "").lower() for d in doms)]
    if not matched:
        return None
    non_login = [t for t in matched if not _is_login_or_sso_tab_url(str(t.get("url") or ""))]
    return non_login[0] if non_login else matched[0]


def _is_local_host(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


_DOMESTIC_CN_DOMAINS: tuple[str, ...] = (
    ".cn",
    "kuaishou.com",
    "kwimgs.com",
    "kwaicdn.com",
    "yximgs.com",
    "kwaixiaodian.com",
    "gifshow.com",
    "chenzhongtech.com",
    "douyin.com",
    "douyinvod.com",
    "iesdouyin.com",
    "jinritemai.com",
    "oceanengine.com",
    "zjcdn.com",
    "bytevcloudcdn.com",
    "bytedance.com",
    "bytednsdoc.com",
    "snssdk.com",
    "pstatp.com",
    "bdxiguaimg.com",
    "chanmama.com",
    "chandashi.com",
    "qq.com",
    "gdtimg.com",
    "tencent-cloud.com",
    "mmecimage.cn",
    "qpic.cn",
    "gtimg.cn",
    "myqcloud.com",
    "newrank.cn",
    "xiaohongshu.com",
    "xhscdn.com",
    "xhslink.com",
    "1688.com",
    "taobao.com",
    "tmall.com",
    "alicdn.com",
    "alibaba.com",
    "mmstat.com",
)

_CHROMIUM_DOMESTIC_PROXY_BYPASS = (
    "<-loopback>;localhost;127.0.0.1;*.cn;"
    "*.kuaishou.com;*.kwimgs.com;*.kwaicdn.com;*.yximgs.com;*.kwaixiaodian.com;*.gifshow.com;"
    "*.douyin.com;*.douyinvod.com;*.iesdouyin.com;*.jinritemai.com;*.oceanengine.com;*.zjcdn.com;"
    "*.bytevcloudcdn.com;*.bytedance.com;*.bytednsdoc.com;*.snssdk.com;*.pstatp.com;"
    "*.chanmama.com;*.chandashi.com;*.qq.com;*.gdtimg.com;*.tencent-cloud.com;*.mmecimage.cn;*.qpic.cn;*.gtimg.cn;*.myqcloud.com;*.newrank.cn;"
    "*.xiaohongshu.com;*.xhscdn.com;*.xhslink.com;"
    "*.1688.com;*.taobao.com;*.tmall.com;*.alicdn.com;*.alibaba.com;*.mmstat.com"
)


def decode_tencent_svp_url(url: str) -> str:
    """Decode Tencent Creative+ `svp.tencent-cloud.com/encfile?encurl=<base64>` HLS wrapper into direct unencrypted `adsmind.gdtimg.com/*.mp4`."""
    s = str(url or "").strip()
    if "svp.tencent-cloud.com/encfile" not in s or "encurl=" not in s:
        return s
    try:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(s).query)
        b64 = (qs.get("encurl") or [""])[0].strip()
        if not b64:
            return s
        padded = b64 + ("=" * ((4 - len(b64) % 4) % 4))
        dec = base64.b64decode(padded).decode("utf-8", errors="ignore").strip()
        if dec.startswith(("http://", "https://")):
            dec = re.sub(r"^http://", "https://", dec, flags=re.IGNORECASE)
            dec = re.sub(r"&x-object-process=hls/m3u8", "", dec, flags=re.IGNORECASE)
            dec = re.sub(r"\?x-object-process=hls/m3u8&?", "?", dec, flags=re.IGNORECASE).rstrip("?")
            return dec
    except Exception:
        pass
    return s


_PRODUCT_ID_URL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"haohuo\.jinritemai\.com/[^\s\"'<>]*?[?&]id=(\d{12,22})", re.IGNORECASE),
    re.compile(r"[?&](?:product_id|promotion_id|commodity_id|goods_id|item_id|spu_id)=(\d{12,22})", re.IGNORECASE),
    re.compile(r"/(?:product|goods|commodity|merchandise|detail)/(?:detail/)?(\d{12,22})", re.IGNORECASE),
    re.compile(r"offer/(\d{10,16})\.html", re.IGNORECASE),
)

_SPOKEN_FLUFF_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:请所有[^，,。！!\s#]{0,8}|姐妹们|家人们|宝子们|兄弟们|老铁们|叔叔阿姨们)"),
    re.compile(r"(?:逐帧学习|再次强调一下|强调一下|大降温|降温了|给(?:老妈|妈妈|老爸|爸爸|婆婆|对象|老公|老婆|孩子)安排(?:这件|这款|这个|一套)?|遛弯买菜超舒服|超舒服|真的绝了|闭眼入|太好穿了|谁穿谁好看|巨显瘦|穿搭分享|每日穿搭|今天穿什么)"),
)


def extract_product_id_from_any(*values: str) -> str:
    """Extract a genuine numeric e-commerce product/promotion ID (never internal `rad_`/`sp_` UUIDs)."""
    for raw in values:
        s = str(raw or "").strip()
        if not s or s.startswith(("rad_", "sp_")):
            continue
        if re.fullmatch(r"\d{7,22}", s):
            return s
        for pat in _PRODUCT_ID_URL_PATTERNS:
            m = pat.search(s)
            if m:
                return m.group(1)
    return ""


def resolve_canonical_product_url(
    *,
    product_url: str = "",
    product_id: str = "",
    platform: str = "compass",
    share_url: str = "",
    aweme_id: str = "",
) -> str:
    """Resolve direct product detail URL per platform (never routing WeChat Channels or Kuaishou items to Douyin)."""
    pu = str(product_url or "").strip()
    plat = str(platform or "").lower()
    is_wx = any(k in plat for k in ("wechat", "weixin", "qq", "视频号", "腾讯"))
    is_ks = any(k in plat for k in ("kuaishou", "jinniu", "快手", "金牛"))
    is_wrong_bytedance_url = any(d in pu.lower() for d in ("haohuo.jinritemai.com", "douyin.com", "iesdouyin.com"))

    if pu.startswith(("http://", "https://")) and not _is_direct_media_url(pu):
        if not ((is_wx or is_ks) and is_wrong_bytedance_url):
            return pu

    pid = extract_product_id_from_any(product_id, "" if ((is_wx or is_ks) and is_wrong_bytedance_url) else pu)
    su = str(share_url or "").strip()
    su_is_bytedance = any(d in su.lower() for d in ("haohuo.jinritemai.com", "douyin.com", "iesdouyin.com"))

    if is_wx:
        if pid:
            return "https://ad.qq.com/cm/optimization/recommend"
        if su.startswith(("http://", "https://")) and not _is_direct_media_url(su) and not su_is_bytedance:
            return su
        return "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION"

    if is_ks:
        if pid:
            return f"https://app.kwaixiaodian.com/merchant/shop/detail?id={pid}"
        if su.startswith(("http://", "https://")) and not _is_direct_media_url(su) and not su_is_bytedance:
            return su
        return ""

    if pid:
        if "1688" in plat:
            return f"https://detail.1688.com/offer/{pid}.html"
        if len(pid) >= 12:
            return f"https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id={pid}"
    if su.startswith(("http://", "https://")) and not _is_direct_media_url(su):
        return su
    aid = _extract_aweme_id(aweme_id or su)
    if aid:
        return f"https://www.douyin.com/video/{aid}"
    return ""


def clean_1688_keyword(raw_text: str) -> str:
    """Convert any product title OR spoken/hashtag video caption into a non-empty, high-precision 1688 wholesale search keyword."""
    s = str(raw_text or "").strip()
    if not s:
        return ""
    # Strip URLs, @mentions, brackets, metric-only tokens, and duplicate punctuation
    s = _URL_RE.sub(" ", s)
    s = re.sub(r"【[^】]*】|\[[^\]]*\]", " ", s)
    s = re.sub(r"@[^\s#@，,。！!|｜]+", " ", s)
    if re.match(r"^(?:花费|消耗|曝光|销量|销售额|GMV|播放|点赞|结算金额)[:：\s]*[¥￥]?\s*[\d,.]+\s*[万wWkK元+件单-]*$", s, re.I):
        return ""

    # Collect hashtag words separately instead of wiping everything after `#`!
    hashtags = [m.group(1).strip() for m in re.finditer(r"#([^\s#，,。！!？?；;：:]{2,20})", s)]
    body = re.sub(r"#[^\s#]+", " ", s)
    body = re.sub(r"#", " ", body)

    # Clean spoken marketing fluff from body clauses
    clauses = [c.strip() for c in re.split(r"[，,。！!？?；;～~·|｜/\n\r\t]+", body) if c.strip()]
    kept_clauses: list[str] = []
    for cl in clauses:
        cleaned_cl = cl
        for fp in _SPOKEN_FLUFF_PATTERNS:
            cleaned_cl = fp.sub(" ", cleaned_cl)
        cleaned_cl = re.sub(r"\s+", " ", cleaned_cl).strip(" -_~～:：")
        if len(cleaned_cl) >= 2 and cleaned_cl not in ("女装", "男装", "穿搭", "分享", "好物", "推荐", "同款", "爆款"):
            kept_clauses.append(cleaned_cl)

    # Clean hashtags (keep merchandise nouns, drop pure generic tags like `好物推荐`, `热门`)
    generic_tags = {"好物推荐", "热门", "上热门", "抖音好物", "种草", "好物分享", "每日分享", "必入", "宝藏好物"}
    kept_tags: list[str] = []
    for ht in hashtags:
        if ht in generic_tags:
            continue
        ht_clean = re.sub(r"(?:穿搭分享|穿搭|分享|推荐)$", "", ht).strip()
        cand_tag = ht_clean if len(ht_clean) >= 2 else ht
        if cand_tag and cand_tag not in kept_tags and all(cand_tag not in kc for kc in kept_clauses):
            kept_tags.append(cand_tag)

    # Prioritize merchandise hashtags if body was purely spoken fluff (e.g. "请所有女装 逐帧学习 #羽绒服穿搭 #男款羽绒服")
    combined_parts: list[str] = []
    if kept_clauses:
        combined_parts.extend(kept_clauses[:2])
        if kept_tags:
            # Put specific product hashtag (usually last tag like `男款羽绒服` or `棉服外套`) alongside
            combined_parts.append(kept_tags[-1])
    elif kept_tags:
        # Reverse or prioritize longer/more-specific tags such as `男款羽绒服` over `羽绒服` / `冬季`
        sorted_tags = sorted(
            kept_tags,
            key=lambda x: (1 if re.search(r"(服|衣|裤|裙|鞋|包|帽|袜|袄|衫|锅|杯|机|器|垫|被|床|灯|膏|霜|油|茶|架|盒|袋|套)", x) else 0, len(x)),
            reverse=True,
        )
        dedup_tags: list[str] = []
        for tg in sorted_tags:
            if any(tg in existing_tg or existing_tg in tg for existing_tg in dedup_tags):
                continue
            dedup_tags.append(tg)
        combined_parts.extend(dedup_tags[:2])
    else:
        fallback = re.sub(r"[#@|｜·，,。！!？?；;：:~～]+", " ", s)
        fallback = re.sub(r"\s+", " ", fallback).strip()
        if fallback:
            combined_parts.append(fallback)

    result = re.sub(r"\s+", " ", " ".join(combined_parts)).strip()
    return result[:32].strip()


def extract_clean_product_title(product_name: str, video_title: str = "") -> str:
    """Return real product sub-card name if available; otherwise derive a clean merchandise title from video caption."""
    pn = re.sub(r"\s+", " ", str(product_name or "")).strip()
    vt = re.sub(r"\s+", " ", str(video_title or "")).strip()
    if pn and pn != vt and not pn.startswith("#") and "#" not in pn:
        return pn[:100]
    source = pn or vt
    if not source:
        return ""
    if "#" in source or any(fp.search(source) for fp in _SPOKEN_FLUFF_PATTERNS):
        derived = clean_1688_keyword(source)
        if len(derived) >= 2:
            return derived[:90]
    return re.sub(r"#", "", source).strip()[:100]


def _is_domestic_cn_url(url: str) -> bool:
    """Return True when `url` belongs to a domestic Chinese CDN or e-commerce platform (must bypass system proxy first)."""
    if _is_local_host(url):
        return True
    try:
        host = (urllib.parse.urlparse(str(url or "")).hostname or "").lower()
    except Exception:
        return False
    if not host:
        return False
    return any(host == d.lstrip(".") or host.endswith(d if d.startswith(".") else f".{d}") for d in _DOMESTIC_CN_DOMAINS)


def _referer_for_stream_url(url: str) -> str:
    low = str(url or "").lower()
    if any(d in low for d in ("kwimgs.com", "kwaicdn.com", "yximgs.com", "kuaishou.com", "kwaixiaodian.com", "gifshow.com")):
        return "https://www.kuaishou.com/"
    if any(d in low for d in ("xhscdn.com", "xiaohongshu.com", "xhslink.com")):
        return "https://www.xiaohongshu.com/"
    if any(d in low for d in ("gdtimg.com", "tencent-cloud.com", "admuse.qq.com", "ad.qq.com")):
        return "https://admuse.qq.com/"
    if any(d in low for d in ("qq.com", "qpic.cn", "mmecimage.cn")):
        return "https://channels.weixin.qq.com/"
    return "https://www.douyin.com/"


def detect_system_proxy_info() -> dict[str, Any]:
    """Detect active OS HTTP/HTTPS proxy so UI can alert when domestic ByteDance CDNs are routed via proxy."""
    try:
        proxies = urllib.request.getproxies() or {}
    except Exception:
        proxies = {}
    p_url = str(proxies.get("https") or proxies.get("http") or proxies.get("all") or "").strip()
    return {
        "has_proxy": bool(p_url),
        "proxy_url": p_url,
        "hint": (
            f"检测到本机已开启系统代理 ({p_url})：若千川/罗盘/百应国内页面加载偏慢，建议将代理软件设为「绕过大陆/直连模式」"
            if p_url
            else ""
        ),
    }


_BROWSER_SCAN_CACHE: tuple[str, str] | None = None
_CDP_CLOSED_MEMO: dict[str, float] = {}


def list_local_browsers(custom_exe: str = "") -> list[dict[str, Any]]:
    """List installed Windows Chromium browsers (`edge`, `chrome`, optional `custom`, plus `builtin`)."""
    global _BROWSER_SCAN_CACHE

    def _first_existing(cands: list[Path]) -> str:
        for cp in cands:
            if cp and cp.is_file():
                return str(cp.resolve())
        return ""

    if _BROWSER_SCAN_CACHE is not None:
        edge_exe, chrome_exe = _BROWSER_SCAN_CACHE
    else:
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pfx86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")

        edge_cands = [
            Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pfx86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            *([Path(local_app) / "Microsoft" / "Edge" / "Application" / "msedge.exe"] if local_app else []),
        ]
        edge_exe = _first_existing(edge_cands)
        if not edge_exe:
            w_edge = shutil.which("msedge")
            if w_edge and Path(w_edge).is_file():
                edge_exe = str(Path(w_edge).resolve())

        chrome_cands = [
            Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(pfx86) / "Google" / "Chrome" / "Application" / "chrome.exe",
            *([Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe"] if local_app else []),
        ]
        chrome_exe = _first_existing(chrome_cands)
        if not chrome_exe:
            w_chrome = shutil.which("chrome") or shutil.which("google-chrome")
            if w_chrome and Path(w_chrome).is_file():
                chrome_exe = str(Path(w_chrome).resolve())
        _BROWSER_SCAN_CACHE = (edge_exe, chrome_exe)

    custom_clean = str(custom_exe or "").strip().strip('"')
    custom_valid = bool(custom_clean and Path(custom_clean).is_file())

    out: list[dict[str, Any]] = [
        {
            "id": "builtin",
            "kind": "builtin",
            "name": "内置多标签常驻浏览器 (默认·免驱动留存Cookie)",
            "found": True,
            "exe": "",
            "cdp_port": 0,
            "cdp_url": "",
        },
        {
            "id": "edge",
            "kind": "edge",
            "name": "Microsoft Edge",
            "found": bool(edge_exe),
            "exe": edge_exe,
            "cdp_port": BROWSER_CDP_PORTS["edge"],
            "cdp_url": f"http://127.0.0.1:{BROWSER_CDP_PORTS['edge']}",
        },
        {
            "id": "chrome",
            "kind": "chrome",
            "name": "Google Chrome",
            "found": bool(chrome_exe),
            "exe": chrome_exe,
            "cdp_port": BROWSER_CDP_PORTS["chrome"],
            "cdp_url": f"http://127.0.0.1:{BROWSER_CDP_PORTS['chrome']}",
        },
    ]
    if custom_valid:
        out.append({
            "id": "custom",
            "kind": "custom",
            "name": f"自选浏览器 ({Path(custom_clean).stem})",
            "found": True,
            "exe": str(Path(custom_clean).resolve()),
            "cdp_port": BROWSER_CDP_PORTS["custom"],
            "cdp_url": f"http://127.0.0.1:{BROWSER_CDP_PORTS['custom']}",
        })
    return out


def find_local_chromium_browser(preferred: str = "auto", custom_exe: str = "") -> dict[str, Any]:
    """Locate installed Edge, Chrome, or user-chosen custom Chromium `.exe`."""
    pref = str(preferred or "auto").strip().lower()
    browsers = list_local_browsers(custom_exe=custom_exe)
    by_id = {b["id"]: b for b in browsers if b["id"] != "builtin"}

    if pref in ("edg", "edge", "msedge") and by_id.get("edge", {}).get("found"):
        return by_id["edge"]
    if pref == "chrome" and by_id.get("chrome", {}).get("found"):
        return by_id["chrome"]
    if pref == "custom" and by_id.get("custom", {}).get("found"):
        return by_id["custom"]

    for cand_id in ("chrome", "edge", "custom"):
        b = by_id.get(cand_id)
        if b and b.get("found"):
            return b
    return {"found": False, "id": "", "kind": "", "name": "", "exe": "", "cdp_port": DEFAULT_DEDICATED_CDP_PORT}


def _make_http_session(*, bypass_proxy: bool = False) -> requests.Session:
    sess = requests.Session()
    if bypass_proxy:
        sess.trust_env = False
        sess.proxies = {"http": None, "https": None}  # type: ignore[assignment]
    return sess


def _extract_aweme_id(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    if re.fullmatch(r"\d{15,22}", s):
        return s
    for pat in _AWEME_ID_PATTERNS:
        m = pat.search(s)
        if m:
            return m.group(1)
    return ""


def _infer_platform_id(hint: str, fallback: str = "douyin") -> str:
    low = str(hint or "").strip().lower()
    if low in _PLATFORM_MAP:
        return low
    if any(k in low for k in ("admuse.qq", "ad.qq", "e.qq", "weixin.qq", "gdtimg", "tencent-cloud", "mmecimage", "newrank", "视频号", "腾讯")):
        return "wechat_channels"
    if any(k in low for k in ("kuaishou", "kwaixiaodian", "kwimgs", "kwaicdn", "yximgs", "快手", "金牛")):
        return "kuaishou_jinniu"
    if "oceanengine" in low or "qianchuan" in low or "千川" in low or "巨量创意" in low:
        return "qianchuan"
    if "buyin" in low or "百应" in low:
        return "buyin"
    if "compass" in low or "jinritemai" in low or "罗盘" in low or "抖店" in low:
        return "compass"
    if "chanmama" in low or "蝉妈妈" in low:
        return "chanmama"
    if "douyin" in low or "iesdouyin" in low or "抖音" in low:
        return "douyin"
    return fallback if fallback in _PLATFORM_MAP else "douyin"


def _platform_label(platform_id: str) -> str:
    rec = _PLATFORM_MAP.get(platform_id) or _PLATFORM_MAP["douyin"]
    return rec["short"]


def _is_direct_media_url(url: str) -> bool:
    u = str(url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return False
    low = u.lower()
    if any(h in low for h in _SHARE_PAGE_HINTS):
        return False
    path_only = urllib.parse.urlparse(low).path
    if any(path_only.endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".image", ".bmp", ".ico")):
        return False
    if "byteimg.com" in low or "~tplv-" in low:
        return False
    if any(path_only.endswith(ext) for ext in VIDEO_EXTS):
        return True
    return any(tok in low for tok in _CDN_STREAM_HINTS)


def _normalize_url_for_dedup(url: str) -> str:
    u = str(url or "").strip()
    if not u:
        return ""
    aid = _extract_aweme_id(u)
    if aid:
        return f"aweme:{aid}"
    try:
        parsed = urllib.parse.urlparse(u)
        if parsed.scheme in ("http", "https"):
            base = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path.rstrip('/')}"
            if parsed.query:
                qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
                id_parts: list[str] = []
                for ik in ("id", "product_id", "promotion_id", "commodity_id", "goods_id", "video_id", "item_id", "aweme_id", "modal_id", "vid", "photo_id", "path", "encurl"):
                    vals = qs.get(ik)
                    if vals and vals[0]:
                        id_parts.append(f"{ik}={vals[0]}")
                if id_parts:
                    return f"{base}?{'&'.join(id_parts)}"
            return base
    except Exception:
        pass
    return u.lower()


def _safe_filename_stem(text: str, default: str = "radar_video", max_len: int = 46) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(text or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._ ")
    return (cleaned[:max_len].rstrip("._ ") or default)


def _compute_file_md5(path: str | Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _emit_progress(
    cb: Callable[..., Any] | None,
    pct: int,
    phase: str,
    done: int,
    total: int,
) -> None:
    if cb is None:
        return
    payload = {
        "progress": max(0, min(100, int(pct))),
        "phase": phase,
        "done": int(done),
        "total": int(total),
    }
    try:
        cb(payload)
    except TypeError:
        try:
            cb(done, total, phase)
        except TypeError:
            try:
                cb(done, total)
            except Exception as exc:
                if "手动取消" in str(exc):
                    raise
    except Exception as exc:
        if "手动取消" in str(exc):
            raise


# ==================== Minimal Stdlib RFC-6455 CDP WebSocket Client ====================
def _ws_recv_exact(sock: socket.socket, buf: bytearray, n: int) -> bytes:
    while len(buf) < n:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("CDP WebSocket 连接意外中断")
        buf.extend(chunk)
    out = bytes(buf[:n])
    del buf[:n]
    return out


def _ws_send_masked_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    first_byte = 0x80 | (opcode & 0x0F)
    length = len(payload)
    if length < 126:
        header = struct.pack("!BB", first_byte, 0x80 | length)
    elif length < 65536:
        header = struct.pack("!BBH", first_byte, 0x80 | 126, length)
    else:
        header = struct.pack("!BBQ", first_byte, 0x80 | 127, length)
    mask_key = os.urandom(4)
    masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    sock.sendall(header + mask_key + masked)


def _ws_read_message(sock: socket.socket, buf: bytearray) -> str:
    fragments: list[bytes] = []
    while True:
        b0, b1 = _ws_recv_exact(sock, buf, 2)
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            (length,) = struct.unpack("!H", _ws_recv_exact(sock, buf, 2))
        elif length == 127:
            (length,) = struct.unpack("!Q", _ws_recv_exact(sock, buf, 8))
        mask_key = _ws_recv_exact(sock, buf, 4) if masked else b""
        data = _ws_recv_exact(sock, buf, length) if length > 0 else b""
        if masked and mask_key:
            data = bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))

        if opcode == 0x8:  # Close
            raise ConnectionError("CDP WebSocket 已由浏览器关闭")
        if opcode == 0x9:  # Ping -> Pong
            _ws_send_masked_frame(sock, 0xA, data)
            continue
        if opcode == 0xA:  # Pong
            continue
        if opcode in (0x0, 0x1, 0x2):
            fragments.append(data)
            if fin:
                return b"".join(fragments).decode("utf-8", errors="replace")


def _cdp_command(ws_url: str, method: str, params: dict[str, Any] | None = None, timeout: float = 10.0) -> dict[str, Any]:
    """Send an arbitrary CDP command (`Page.navigate`, `Network.getAllCookies`, `Runtime.evaluate`, etc.) over RFC-6455 WebSocket."""
    parsed = urllib.parse.urlparse(ws_url)
    if parsed.scheme not in ("ws", "wss"):
        raise ValueError(f"无效的 CDP WebSocket 地址: {ws_url}")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "wss" else 9222)
    resource = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")

    raw_sock = socket.create_connection((host, port), timeout=timeout)
    sock: socket.socket = raw_sock
    if parsed.scheme == "wss":
        ctx = ssl.create_default_context()
        sock = ctx.wrap_socket(raw_sock, server_hostname=host)
    sock.settimeout(timeout)
    try:
        sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {resource} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        sock.sendall(handshake)

        rx_buf = bytearray()
        while b"\r\n\r\n" not in rx_buf:
            chunk = sock.recv(8192)
            if not chunk:
                raise ConnectionError("CDP WebSocket 握手未收到响应")
            rx_buf.extend(chunk)
            if len(rx_buf) > 65536:
                raise ConnectionError("CDP WebSocket 握手响应头异常超长")
        sep_idx = rx_buf.index(b"\r\n\r\n")
        header_text = bytes(rx_buf[:sep_idx]).decode("latin-1", errors="replace")
        del rx_buf[: sep_idx + 4]
        status_line = header_text.splitlines()[0] if header_text else ""
        if " 101 " not in status_line and not status_line.endswith(" 101"):
            raise ConnectionError(f"CDP WebSocket 握手被拒绝 ({status_line})")

        req_payload = json.dumps(
            {"id": 1, "method": method, "params": params or {}},
            ensure_ascii=False,
        ).encode("utf-8")
        _ws_send_masked_frame(sock, 0x1, req_payload)

        for _ in range(96):
            msg = json.loads(_ws_read_message(sock, rx_buf))
            if msg.get("id") != 1:
                continue
            if "error" in msg and msg["error"]:
                raise RuntimeError(f"CDP 执行错误: {msg['error']}")
            return msg.get("result") or {}
        raise TimeoutError(f"等待 CDP {method} 响应超时")
    finally:
        try:
            _ws_send_masked_frame(sock, 0x8, b"")
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass


_ORIG_CDP_COMMAND = _cdp_command


def _cdp_set_multiple_and_files_single_session(
    ws_url: str,
    backend_node_id: int,
    file_paths: list[str],
    timeout: float = 10.0,
) -> None:
    """Mutate `input.multiple = true` and call `DOM.setFileInputFiles` on ONE persistent CDP WebSocket session.
    Running `DOM.enable -> DOM.resolveNode -> Runtime.callFunctionOn -> DOM.setFileInputFiles` on the same
    WebSocket session is mandatory for child-iframe + Shadow-DOM `<input type='file'>` elements in Chromium/Edge
    so Blink does not reset or truncate `files` to `files[0]`."""
    if _cdp_command is not _ORIG_CDP_COMMAND:
        try:
            _cdp_command(ws_url, "DOM.enable", {}, timeout=2.0)
            resolved = _cdp_command(ws_url, "DOM.resolveNode", {"backendNodeId": backend_node_id}, timeout=3.0)
            obj_id = str(((resolved or {}).get("object") or {}).get("objectId") or "")
            if obj_id:
                _cdp_command(
                    ws_url,
                    "Runtime.callFunctionOn",
                    {
                        "objectId": obj_id,
                        "functionDeclaration": "function() { try { this.multiple = true; this.setAttribute('multiple', 'multiple'); } catch(_) {} }",
                    },
                    timeout=2.5,
                )
        except Exception:
            pass
        _cdp_command(ws_url, "DOM.setFileInputFiles", {"files": file_paths, "backendNodeId": backend_node_id}, timeout=timeout)
        return

    parsed = urllib.parse.urlparse(ws_url)
    if parsed.scheme not in ("ws", "wss"):
        raise ValueError(f"无效的 CDP WebSocket 地址: {ws_url}")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "wss" else 9222)
    resource = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")

    raw_sock = socket.create_connection((host, port), timeout=timeout)
    sock: socket.socket = raw_sock
    if parsed.scheme == "wss":
        ctx = ssl.create_default_context()
        sock = ctx.wrap_socket(raw_sock, server_hostname=host)
    sock.settimeout(timeout)
    try:
        sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {resource} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        sock.sendall(handshake)

        rx_buf = bytearray()
        while b"\r\n\r\n" not in rx_buf:
            chunk = sock.recv(8192)
            if not chunk:
                raise ConnectionError("CDP WebSocket 握手未收到响应")
            rx_buf.extend(chunk)
            if len(rx_buf) > 65536:
                raise ConnectionError("CDP WebSocket 握手响应头异常超长")
        sep_idx = rx_buf.index(b"\r\n\r\n")
        header_text = bytes(rx_buf[:sep_idx]).decode("latin-1", errors="replace")
        del rx_buf[: sep_idx + 4]
        status_line = header_text.splitlines()[0] if header_text else ""
        if " 101 " not in status_line and not status_line.endswith(" 101"):
            raise ConnectionError(f"CDP WebSocket 握手被拒绝 ({status_line})")

        def _call_ws(req_id: int, method: str, params: dict[str, Any] | None = None, *, ignore_err: bool = False) -> dict[str, Any]:
            req_bytes = json.dumps({"id": req_id, "method": method, "params": params or {}}, ensure_ascii=False).encode("utf-8")
            _ws_send_masked_frame(sock, 0x1, req_bytes)
            for _ in range(160):
                msg = json.loads(_ws_read_message(sock, rx_buf))
                if msg.get("id") != req_id:
                    continue
                if "error" in msg and msg["error"]:
                    if ignore_err:
                        return {}
                    raise RuntimeError(f"CDP 执行错误 ({method}): {msg['error']}")
                return msg.get("result") or {}
            if ignore_err:
                return {}
            raise TimeoutError(f"等待 CDP {method} 响应超时")

        _call_ws(1, "DOM.enable", {}, ignore_err=True)
        _call_ws(2, "Runtime.enable", {}, ignore_err=True)
        resolved = _call_ws(3, "DOM.resolveNode", {"backendNodeId": backend_node_id}, ignore_err=True)
        obj_id = str(((resolved or {}).get("object") or {}).get("objectId") or "")
        if obj_id:
            _call_ws(
                4,
                "Runtime.callFunctionOn",
                {
                    "objectId": obj_id,
                    "functionDeclaration": "function() { try { this.multiple = true; this.setAttribute('multiple', 'multiple'); } catch(_) {} }",
                },
                ignore_err=True,
            )
        _call_ws(5, "DOM.setFileInputFiles", {"files": file_paths, "backendNodeId": backend_node_id}, ignore_err=False)
    finally:
        try:
            _ws_send_masked_frame(sock, 0x8, b"")
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass


def _cdp_runtime_evaluate(ws_url: str, expression: str, timeout: float = 12.0, *, await_promise: bool = False) -> Any:
    """Connect to Chrome/Edge `webSocketDebuggerUrl` via stdlib RFC-6455 and run `Runtime.evaluate`."""
    res_obj = _cdp_command(
        ws_url,
        "Runtime.evaluate",
        {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": bool(await_promise),
        },
        timeout=timeout,
    )
    if res_obj.get("exceptionDetails"):
        raise RuntimeError(f"CDP 脚本异常: {res_obj['exceptionDetails']}")
    inner = res_obj.get("result") or {}
    return inner.get("value")


def _cdp_evaluate_child_frames(
    ws_url: str,
    expression: str,
    *,
    domain_hints: tuple[str, ...] = ("admuse.qq.com",),
    timeout: float = 8.0,
) -> list[Any]:
    """Evaluate `expression` inside same-process child `<iframe>` MainWorld contexts (e.g. `admuse.qq.com` inside `ad.qq.com`)."""
    parsed = urllib.parse.urlparse(ws_url)
    if parsed.scheme not in ("ws", "wss"):
        return []
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "wss" else 9222)
    resource = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")

    raw_sock = socket.create_connection((host, port), timeout=timeout)
    sock: socket.socket = raw_sock
    if parsed.scheme == "wss":
        ctx = ssl.create_default_context()
        sock = ctx.wrap_socket(raw_sock, server_hostname=host)
    sock.settimeout(timeout)
    results: list[Any] = []
    try:
        sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {resource} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        sock.sendall(handshake)

        rx_buf = bytearray()
        while b"\r\n\r\n" not in rx_buf:
            chunk = sock.recv(8192)
            if not chunk:
                return []
            rx_buf.extend(chunk)
            if len(rx_buf) > 65536:
                return []
        sep_idx = rx_buf.index(b"\r\n\r\n")
        del rx_buf[: sep_idx + 4]

        deadline = time.monotonic() + timeout
        _ws_send_masked_frame(sock, 0x1, json.dumps({"id": 1, "method": "Page.getFrameTree", "params": {}}).encode("utf-8"))
        top_frame_id = ""
        while time.monotonic() < deadline:
            msg_ft = json.loads(_ws_read_message(sock, rx_buf))
            if msg_ft.get("id") == 1:
                ft_root = ((msg_ft.get("result") or {}).get("frameTree") or {}).get("frame") or {}
                top_frame_id = str(ft_root.get("id") or "")
                break

        _ws_send_masked_frame(sock, 0x1, json.dumps({"id": 2, "method": "Runtime.enable", "params": {}}).encode("utf-8"))
        child_ctx_ids: list[int] = []
        while time.monotonic() < deadline:
            msg = json.loads(_ws_read_message(sock, rx_buf))
            if msg.get("method") == "Runtime.executionContextCreated":
                ctx_info = (msg.get("params") or {}).get("context") or {}
                aux = ctx_info.get("auxData") or {}
                origin = str(ctx_info.get("origin") or "").lower()
                fid = str(aux.get("frameId") or "")
                if aux.get("isDefault") and (not top_frame_id or fid != top_frame_id) and any(h.lower() in origin for h in domain_hints):
                    cid = int(ctx_info.get("id") or 0)
                    if cid > 0 and cid not in child_ctx_ids:
                        child_ctx_ids.append(cid)
            elif msg.get("id") == 2:
                break

        next_id = 10
        for cid in child_ctx_ids[:6]:
            req_id = next_id
            next_id += 1
            _ws_send_masked_frame(
                sock,
                0x1,
                json.dumps(
                    {
                        "id": req_id,
                        "method": "Runtime.evaluate",
                        "params": {
                            "expression": expression,
                            "contextId": cid,
                            "returnByValue": True,
                            "awaitPromise": False,
                        },
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
            while time.monotonic() < deadline:
                msg2 = json.loads(_ws_read_message(sock, rx_buf))
                if msg2.get("id") == req_id:
                    inner2 = (msg2.get("result") or {}).get("result") or {}
                    if "value" in inner2:
                        results.append(inner2["value"])
                    break
        return results
    except Exception:
        return results
    finally:
        try:
            _ws_send_masked_frame(sock, 0x8, b"")
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass


# ==================== Pure-Stdlib .xlsx / .csv / Text Table Parsers ====================
def _excel_col_to_index(cell_ref: str, fallback_idx: int) -> int:
    m = re.match(r"^([A-Za-z]+)", str(cell_ref or ""))
    if not m:
        return fallback_idx
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _si_to_text(si_el: ET.Element) -> str:
    parts: list[str] = []
    for child in si_el:
        cname = _xml_local_name(child.tag)
        if cname == "t":
            parts.append(child.text or "")
        elif cname == "r":
            for sub in child:
                if _xml_local_name(sub.tag) == "t":
                    parts.append(sub.text or "")
    return "".join(parts)


def _parse_xlsx_rows(xlsx_path: Path) -> list[list[str]]:
    """Read worksheet rows from an `.xlsx` workbook using only Python stdlib `zipfile` + `xml.etree.ElementTree`."""
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        names = set(zf.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for el in ss_root:
                if _xml_local_name(el.tag) == "si":
                    shared_strings.append(_si_to_text(el))

        sheet_xml_name = ""
        if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
            try:
                rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                rid_map: dict[str, str] = {}
                for rel in rels_root:
                    if _xml_local_name(rel.tag) == "Relationship":
                        rid = rel.attrib.get("Id", "")
                        tgt = rel.attrib.get("Target", "").lstrip("/")
                        if rid and tgt:
                            full_tgt = tgt if tgt.startswith("xl/") else f"xl/{tgt}"
                            rid_map[rid] = full_tgt
                wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                for elem in wb_root.iter():
                    if _xml_local_name(elem.tag) == "sheet":
                        for k, v in elem.attrib.items():
                            if _xml_local_name(k) == "id" and v in rid_map and rid_map[v] in names:
                                sheet_xml_name = rid_map[v]
                                break
                        if sheet_xml_name:
                            break
            except Exception:
                sheet_xml_name = ""

        if not sheet_xml_name:
            if "xl/worksheets/sheet1.xml" in names:
                sheet_xml_name = "xl/worksheets/sheet1.xml"
            else:
                candidates = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
                if not candidates:
                    raise ValueError(f"Excel 文件中未找到工作表: {xlsx_path.name}")
                sheet_xml_name = candidates[0]

        # Optional cell hyperlinks from xl/worksheets/_rels/<sheet>.rels
        sheet_rels_name = f"xl/worksheets/_rels/{Path(sheet_xml_name).name}.rels"
        rel_targets: dict[str, str] = {}
        if sheet_rels_name in names:
            try:
                srel_root = ET.fromstring(zf.read(sheet_rels_name))
                for rel in srel_root:
                    if _xml_local_name(rel.tag) == "Relationship":
                        rid = rel.attrib.get("Id", "")
                        tgt = rel.attrib.get("Target", "")
                        if rid and tgt.startswith(("http://", "https://")):
                            rel_targets[rid] = tgt
            except Exception:
                pass

        sheet_root = ET.fromstring(zf.read(sheet_xml_name))
        cell_hyperlinks: dict[str, str] = {}
        for elem in sheet_root.iter():
            if _xml_local_name(elem.tag) == "hyperlink":
                cref = elem.attrib.get("ref", "")
                loc = elem.attrib.get("location", "")
                if cref and loc.startswith(("http://", "https://")):
                    cell_hyperlinks[cref] = loc
                for k, v in elem.attrib.items():
                    if _xml_local_name(k) == "id" and cref and v in rel_targets:
                        cell_hyperlinks[cref] = rel_targets[v]

        rows_out: list[list[str]] = []
        for elem in sheet_root.iter():
            if _xml_local_name(elem.tag) != "row":
                continue
            row_cells: dict[int, str] = {}
            next_col = 0
            for c_el in elem:
                if _xml_local_name(c_el.tag) != "c":
                    continue
                cref = c_el.attrib.get("r", "")
                col_idx = _excel_col_to_index(cref, next_col)
                next_col = col_idx + 1
                ctype = c_el.attrib.get("t", "")
                val_str = ""
                f_str = ""
                is_el: ET.Element | None = None
                for sub in c_el:
                    sname = _xml_local_name(sub.tag)
                    if sname == "v" and sub.text is not None:
                        val_str = sub.text
                    elif sname == "f" and sub.text:
                        f_str = sub.text
                    elif sname == "is":
                        is_el = sub

                text = ""
                if ctype == "s":
                    try:
                        s_idx = int(val_str)
                        if 0 <= s_idx < len(shared_strings):
                            text = shared_strings[s_idx]
                    except ValueError:
                        text = val_str
                elif ctype == "inlineStr" and is_el is not None:
                    text = _si_to_text(is_el)
                elif ctype == "b":
                    text = "TRUE" if val_str == "1" else "FALSE"
                else:
                    text = val_str

                if f_str and "HYPERLINK" in f_str.upper() and "http" not in text.lower():
                    m_hl = _URL_RE.search(f_str)
                    if m_hl:
                        text = f"{text} {m_hl.group(0)}".strip()
                if cref in cell_hyperlinks and "http" not in text.lower():
                    text = f"{text} {cell_hyperlinks[cref]}".strip()

                row_cells[col_idx] = text.strip()

            if row_cells:
                max_c = max(row_cells)
                row_list = [row_cells.get(i, "") for i in range(max_c + 1)]
                if any(cell for cell in row_list):
                    rows_out.append(row_list)
        return rows_out


def _read_text_auto_encoding(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


_HEADER_TITLE_KEYS = ("视频标题", "素材名称", "作品标题", "素材标题", "创意名称", "视频名称", "短视频标题", "标题", "文案", "作品描述", "title", "name")
_HEADER_URL_KEYS = ("视频链接", "分享链接", "素材链接", "作品链接", "播放链接", "下载链接", "原片链接", "抖音链接", "链接", "网址", "video_url", "share_url", "play_url", "url", "link")
_HEADER_ID_KEYS = ("视频id", "作品id", "素材id", "创意id", "aweme_id", "item_id", "video_id")
_HEADER_AUTHOR_KEYS = ("达人昵称", "达人名称", "达人", "店铺名称", "店铺", "作者", "账号名称", "账号", "昵称", "主播", "author", "shop")
_HEADER_COVER_KEYS = ("封面链接", "封面图", "视频封面", "封面", "cover_url", "cover", "poster")
_HEADER_SALES_KEYS = ("消耗", "销售额", "gmv", "销量", "成交金额", "成交件数", "成交额", "订单数", "订单量", "跑量")
_HEADER_METRIC_KEYS = (*_HEADER_SALES_KEYS, "点赞量", "点赞数", "点赞", "点击率", "ctr", "转化率", "cvr", "转化", "roi", "gpm", "评论数", "评论", "播放量", "完播率", "likes")


def _match_header_role(col_name: str) -> str:
    low = re.sub(r"\s+", "", str(col_name or "").lower())
    if not low:
        return ""
    if any(k in low for k in _HEADER_URL_KEYS):
        return "url"
    if any(k in low for k in _HEADER_COVER_KEYS):
        return "cover"
    if any(k in low for k in _HEADER_TITLE_KEYS):
        return "title"
    if any(k in low for k in _HEADER_ID_KEYS):
        return "aweme_id"
    if any(k in low for k in _HEADER_AUTHOR_KEYS):
        return "author"
    if any(k in low for k in _HEADER_METRIC_KEYS):
        return "metric"
    return ""


def _rows_to_raw_items(rows: list[list[str]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    header_idx = -1
    best_score = 0
    for idx, row in enumerate(rows[:10]):
        score = sum(1 for cell in row if _match_header_role(cell))
        if score > best_score:
            best_score = score
            header_idx = idx

    if header_idx < 0 or best_score == 0:
        return []

    headers = [str(c or "").strip() for c in rows[header_idx]]
    roles = [_match_header_role(h) for h in headers]
    items: list[dict[str, Any]] = []

    for r in rows[header_idx + 1 :]:
        if not any(str(x or "").strip() for x in r):
            continue
        title = ""
        url_val = ""
        cover_url = ""
        aweme_id = ""
        author = ""
        likes = ""
        sales_or_cost = ""
        metrics_parts: list[str] = []

        for c_idx, raw_val in enumerate(r):
            val = str(raw_val or "").strip()
            if not val or val in ("-", "--", "N/A", "null", "None"):
                continue
            hdr = headers[c_idx] if c_idx < len(headers) else f"列{c_idx + 1}"
            role = roles[c_idx] if c_idx < len(roles) else ""

            if role == "title" and not title:
                title = val
            elif role == "url" and not url_val:
                m_u = _URL_RE.search(val)
                url_val = m_u.group(0) if m_u else val
            elif role == "cover" and not cover_url:
                m_c = _URL_RE.search(val)
                cover_url = m_c.group(0) if m_c else val
            elif role == "aweme_id" and not aweme_id:
                clean_num = re.sub(r"\.0+$", "", val)
                aweme_id = _extract_aweme_id(clean_num) or (clean_num if re.fullmatch(r"\d{15,22}", clean_num) else "")
            elif role == "author" and not author:
                author = val
            elif role == "metric":
                metrics_parts.append(f"{hdr}: {val}")
                low_h = hdr.lower()
                if not sales_or_cost and any(sk in low_h for sk in _HEADER_SALES_KEYS):
                    sales_or_cost = f"{hdr} {val}"
                if not likes and ("点赞" in low_h or "like" in low_h):
                    likes = val
            else:
                if not url_val:
                    m_any = _URL_RE.search(val)
                    if m_any:
                        url_val = m_any.group(0)

        if not aweme_id and url_val:
            aweme_id = _extract_aweme_id(url_val)

        video_url = ""
        share_url = ""
        local_video_path = ""
        if url_val:
            cand_path = Path(url_val.strip('"'))
            if not url_val.lower().startswith(("http://", "https://")) and (
                cand_path.suffix.lower() in VIDEO_EXTS or cand_path.is_file()
            ):
                local_video_path = str(cand_path.resolve()) if cand_path.exists() else str(cand_path)
            elif _is_direct_media_url(url_val):
                video_url = url_val
            else:
                share_url = url_val

        if not share_url and aweme_id:
            share_url = f"https://www.douyin.com/video/{aweme_id}"

        if not any((title, share_url, video_url, local_video_path, aweme_id)):
            continue

        items.append(
            {
                "title": title,
                "share_url": share_url,
                "video_url": video_url,
                "local_video_path": local_video_path,
                "cover_url": cover_url,
                "metrics_text": " · ".join(metrics_parts)[:220],
                "likes": likes,
                "sales_or_cost": sales_or_cost,
                "author_or_shop": author,
                "aweme_id": aweme_id,
            }
        )
    return items


def _parse_freeform_lines_to_items(raw_text: str) -> list[dict[str, Any]]:
    """Parse multi-line text containing Douyin share copy, direct `.mp4` URLs, local video paths, or TSV/CSV lines."""
    text = str(raw_text or "").strip()
    if not text:
        return []

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) >= 2 and ("\t" in lines[0] or "," in lines[0]):
        delim = "\t" if "\t" in lines[0] else ","
        try:
            parsed_rows = [row for row in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in row)]
            table_items = _rows_to_raw_items(parsed_rows)
            if table_items:
                return table_items
        except Exception:
            pass

    items: list[dict[str, Any]] = []
    for line in lines:
        unquoted = line.strip().strip('"').strip("'")
        if not unquoted:
            continue

        # Local .mp4 / video file path
        if not unquoted.lower().startswith(("http://", "https://", "file://")):
            p = Path(unquoted)
            if p.suffix.lower() in VIDEO_EXTS and (p.is_file() or re.match(r"^[A-Za-z]:[\\/]|^/", unquoted)):
                items.append(
                    {
                        "title": p.stem,
                        "local_video_path": str(p.resolve()) if p.exists() else str(p),
                        "downloaded": p.is_file(),
                    }
                )
                continue

        if unquoted.lower().startswith("file://"):
            parsed_f = urllib.parse.urlparse(unquoted)
            local_p = Path(urllib.request.url2pathname(parsed_f.path))
            items.append(
                {
                    "title": local_p.stem,
                    "local_video_path": str(local_p.resolve()) if local_p.exists() else str(local_p),
                    "downloaded": local_p.is_file(),
                }
            )
            continue

        urls = [u.rstrip("，,。！!？?；;)）】]\"'") for u in _URL_RE.findall(line)]
        if urls:
            author = ""
            m_au = re.search(r"【([^】]{1,30}?)(?:的作品)?】", line)
            if m_au:
                author = m_au.group(1).strip()
            caption = line
            for u in urls:
                caption = caption.replace(u, " ")
            caption = re.sub(r"^\d+\.\d+\s*", "", caption)
            caption = re.sub(r"复制打开抖音[，,\s]*看看(?:【[^】]*】)?", "", caption)
            caption = re.sub(r"\b\d{2}/\d{2}\b.*$", "", caption)
            caption = re.sub(r"[A-Za-z0-9@._/-]{5,}\s*$", "", caption).strip(" ，,。-—|｜\t")

            for idx_u, u in enumerate(urls):
                aid = _extract_aweme_id(u)
                is_stream = _is_direct_media_url(u)
                items.append(
                    {
                        "title": caption if (caption and idx_u == 0) else "",
                        "video_url": u if is_stream else "",
                        "share_url": "" if is_stream else u,
                        "author_or_shop": author,
                        "aweme_id": aid,
                    }
                )
            continue

        aid_only = _extract_aweme_id(unquoted)
        if aid_only:
            items.append(
                {
                    "title": f"抖音作品_{aid_only[-6:]}",
                    "share_url": f"https://www.douyin.com/video/{aid_only}",
                    "aweme_id": aid_only,
                }
            )
    return items


# ==================== Watermark PNG Helper for Light Anti-Dup ====================
def _load_watermark_font(size: int) -> Any:
    from PIL import ImageFont

    for fp in (
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
    ):
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=max(14, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


def _render_watermark_png(text: str, out_png: Path, video_width: int) -> Path:
    """Render a subtle semi-transparent RGBA watermark badge via Pillow (zero `libfreetype` dependency)."""
    from PIL import Image, ImageDraw

    clean = str(text or "").strip()[:32]
    font_sz = max(20, int(round(max(540, video_width) * 0.028)))
    font = _load_watermark_font(font_sz)

    dummy = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    ddraw = ImageDraw.Draw(dummy)
    stroke_w = max(1, int(round(font_sz * 0.06)))
    bbox = ddraw.textbbox((0, 0), clean, font=font, stroke_width=stroke_w)
    pad = max(8, stroke_w * 3)
    tw = max(16, (bbox[2] - bbox[0]) + pad * 2)
    th = max(16, (bbox[3] - bbox[1]) + pad * 2)
    tw = (tw // 2) * 2
    th = (th // 2) * 2

    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    tx = pad - bbox[0]
    ty = pad - bbox[1]
    draw.text(
        (tx, ty),
        clean,
        font=font,
        fill=(255, 255, 255, 88),
        stroke_width=stroke_w,
        stroke_fill=(0, 0, 0, 64),
    )
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png


# ==================== RadarUncutHub ====================
class RadarUncutHub:
    """Passive viral e-commerce video radar sniffer, batch downloader, and '一刀不剪' zero-cut scrubber."""

    RADAR_PLATFORMS: list[dict[str, str]] = RADAR_PLATFORMS
    STORE_KEY = "radar-items"

    def __init__(
        self,
        store: Store | None = None,
        link_resolver: Callable[..., dict[str, Any]] | None = None,
        emit_event: Callable[[dict[str, Any]], None] | None = None,
        builtin_controller_getter: Callable[[], Any] | None = None,
    ) -> None:
        self.store = store if store is not None else Store(DATA)
        self.link_resolver = link_resolver
        self.emit_event = emit_event
        self._builtin_controller_getter = builtin_controller_getter
        self._lock = threading.RLock()
        self._autopilot_generation = 0
        self._overlay_daemon_started = False
        self._overlay_last_sync_at = ""
        self._overlay_synced_batches = 0
        self._overlay_last_count = 0
        self._live_probe_lock = threading.Lock()
        from .browser_workspace_hub import BrowserWorkspaceHub

        self._last_live_probe_ts = 0.0
        self._sync_revision = 0
        self._staged_injection_files: dict[str, tuple[Path, float]] = {}
        self._qianchuan_upload_queue: list[dict[str, Any]] = []
        self.workspace_hub = BrowserWorkspaceHub(self)
        if os.environ.get("GUASHOP_DISABLE_OVERLAY_DAEMON") != "1":
            self.workspace_hub.ensure_daemon()

    def _read_live_http_port(self) -> int:
        try:
            pfile = self.store.root / "mcp-active-port.json"
            if pfile.is_file():
                info = json.loads(pfile.read_text(encoding="utf-8"))
                return int(info.get("port") or 0)
        except Exception:
            pass
        return 0

    @staticmethod
    def get_api_interceptor_js() -> str:
        return get_api_interceptor_js()

    def get_harvest_prefs(self) -> dict[str, Any]:
        raw = self.store.read("radar-harvest-prefs", default={})
        auto_on = False
        if isinstance(raw, dict) and raw.get("v46_manual_mode") and "auto_harvest_enabled" in raw:
            auto_on = bool(raw.get("auto_harvest_enabled"))
        return {"ok": True, "auto_harvest_enabled": auto_on}

    def set_harvest_prefs(self, auto_harvest_enabled: bool) -> dict[str, Any]:
        val = bool(auto_harvest_enabled)
        self.store.write("radar-harvest-prefs", {"auto_harvest_enabled": val, "v46_manual_mode": True, "updated_at": now_iso()})
        if callable(self.emit_event):
            try:
                self.emit_event({"type": "radar_harvest_prefs_changed", "data": {"auto_harvest_enabled": val}})
            except Exception:
                pass
        return {"ok": True, "auto_harvest_enabled": val}

    def get_external_overlay_js(self, live_port: int = 0) -> str:
        eff_port = int(live_port or 0) or self._read_live_http_port()
        auto_on = bool(self.get_harvest_prefs().get("auto_harvest_enabled", True))
        return get_external_overlay_js(live_port=eff_port, auto_harvest_enabled=auto_on)

    def get_external_overlay_status(self) -> dict[str, Any]:
        return {
            "daemon_active": self._overlay_daemon_started,
            "last_sync_at": self._overlay_last_sync_at,
            "synced_batches": self._overlay_synced_batches,
            "last_batch_count": self._overlay_last_count,
            "sync_revision": self._sync_revision,
            "auto_harvest_enabled": bool(self.get_harvest_prefs().get("auto_harvest_enabled", True)),
        }

    @staticmethod
    def _is_local_tcp_port_open(port: int) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=0.04):
                return True
        except OSError:
            return False

    def _ensure_external_overlay_daemon(self) -> None:
        if self._overlay_daemon_started:
            return
        self._overlay_daemon_started = True

        def _loop() -> None:
            drain_expr = f"""(() => {{
              const q = window.__GUASHOP_BUILTIN_SYNC_QUEUE__;
              const spq = window.__GUASHOP_EXT_SELFPICK_QUEUE__;
              const actq = window.__GUASHOP_EXT_ACTION_QUEUE__;
              const hasQ = Array.isArray(q) && q.length > 0;
              const hasSp = Array.isArray(spq) && spq.length > 0;
              const hasAct = Array.isArray(actq) && actq.length > 0;
              const verOk = (window.__GUASHOP_EXT_OVERLAY_MOUNTED__ && window.__GUASHOP_EXT_OVERLAY_VER__ === "{EXTERNAL_OVERLAY_VERSION}");
              if (!verOk) return "UNMOUNTED";
              if (!hasQ && !hasSp && !hasAct) return "IDLE";
              return JSON.stringify({{
                snaps: hasQ ? q.splice(0, q.length) : [],
                picks: hasSp ? spq.splice(0, spq.length) : [],
                acts: hasAct ? actq.splice(0, actq.length) : [],
              }});
            }})()"""
            while True:
                time.sleep(1.1)
                try:
                    open_ports = [
                        p for p in (BROWSER_CDP_PORTS["edge"], BROWSER_CDP_PORTS["chrome"], BROWSER_CDP_PORTS["custom"])
                        if self._is_local_tcp_port_open(p)
                    ]
                    if not open_ports:
                        continue
                    live_port = self._read_live_http_port()
                    for cdp_port in open_ports:
                        cdp_u = f"http://127.0.0.1:{cdp_port}"
                        probe = self.probe_local_cdp(cdp_url=cdp_u)
                        if not probe.get("connected"):
                            continue
                        for t_obj in (probe.get("tabs") or [])[:12]:
                            tu = str(t_obj.get("url") or "").lower()
                            ws_u = str(t_obj.get("ws_url") or "")
                            if not ws_u or tu.startswith(("about:", "chrome:", "edge:", "devtools:")):
                                continue
                            if "aic.oceanengine.com" in tu:
                                continue
                            if not any(
                                d in tu
                                for d in (
                                    "jinritemai.com",
                                    "oceanengine.com",
                                    "kuaishou.com",
                                    "kwaixiaodian.com",
                                    "weixin.qq.com",
                                    "ad.qq.com",
                                    "newrank.cn",
                                    "chanmama.com",
                                    "douyin.com",
                                    "douyinec.com",
                                )
                            ):
                                continue
                            if any(k in tu for k in ("/login", "/passport", "fxg.jinritemai.com/ffa/mshop/homepage")):
                                continue
                            try:
                                res_candidates: list[Any] = [_cdp_runtime_evaluate(ws_u, drain_expr, timeout=2.5)]
                            except Exception:
                                # One busy/hung tab (e.g. native alert dialog) must not starve every other tab's sync
                                continue
                            if "ad.qq.com" in tu or "e.qq.com" in tu:
                                res_candidates.extend(
                                    _cdp_evaluate_child_frames(ws_u, drain_expr, domain_hints=("admuse.qq.com",), timeout=3.0)
                                )
                            if any(r == "UNMOUNTED" for r in res_candidates):
                                self._install_api_hook_on_tab(ws_u)
                            for res_str in res_candidates:
                                if res_str == "IDLE":
                                    # Keep live HTTP port & global auto-harvest toggle synced inside already-mounted tabs
                                    auto_js = "true" if self.get_harvest_prefs().get("auto_harvest_enabled", True) else "false"
                                    sync_expr = (
                                        f"(() => {{ if ({live_port} > 0) window.__GUASHOP_LIVE_PORT__ = {live_port}; "
                                        f"if (typeof window.__GUASHOP_SET_AUTO_SYNC__ === 'function') window.__GUASHOP_SET_AUTO_SYNC__({auto_js}); "
                                        f"return 'ok'; }})()"
                                    )
                                    try:
                                        _cdp_runtime_evaluate(ws_u, sync_expr, timeout=1.2)
                                        if "ad.qq.com" in tu or "e.qq.com" in tu:
                                            _cdp_evaluate_child_frames(
                                                ws_u,
                                                sync_expr,
                                                domain_hints=("admuse.qq.com",),
                                                timeout=1.5,
                                            )
                                    except Exception:
                                        pass
                                elif isinstance(res_str, str) and (res_str.startswith("{") or res_str.startswith("[")):
                                    decoded = json.loads(res_str)
                                    batches = decoded if isinstance(decoded, list) else (decoded.get("snaps") or [])
                                    pick_batches = [] if isinstance(decoded, list) else (decoded.get("picks") or [])
                                    act_batches = [] if isinstance(decoded, list) else (decoded.get("acts") or [])
                                    added_sum = 0
                                    tot_now = 0
                                    batch_cnt = 0
                                    for snap in batches:
                                        if not isinstance(snap, dict):
                                            continue
                                        batch_cnt += len(snap.get("items") or [])
                                        ing = self.ingest_sniffed_items(snap, platform="auto")
                                        added_sum += int(ing.get("added") or 0)
                                        tot_now = int(ing.get("total") or tot_now)
                                    if batch_cnt > 0:
                                        self._overlay_last_sync_at = now_iso()
                                        self._overlay_synced_batches += 1
                                        self._overlay_last_count = batch_cnt
                                        try:
                                            _cdp_runtime_evaluate(
                                                ws_u,
                                                f"""(() => {{
                                                  const st = document.getElementById("gsBuiltinExtStatus");
                                                  if (st) st.textContent = "已实时同步本页 {batch_cnt} 条回软件 (库共 {tot_now} 条)";
                                                }})()""",
                                                timeout=2.0,
                                            )
                                        except Exception:
                                            pass
                                        if callable(self.emit_event):
                                            self.emit_event(
                                                {
                                                    "type": "radar_sniffed",
                                                    "data": {
                                                        "added": added_sum,
                                                        "total": tot_now,
                                                        "source": "external_overlay",
                                                        "page_url": t_obj.get("url") or "",
                                                    },
                                                }
                                            )
                                    for sp_req in pick_batches:
                                        if isinstance(sp_req, dict):
                                            prods = sp_req.get("products") if isinstance(sp_req.get("products"), list) else [sp_req]
                                            self.self_pick_add(prods)
                                    for act_req in act_batches:
                                        if not isinstance(act_req, dict):
                                            continue
                                        act_name = str(act_req.get("action") or "")
                                        act_pl = act_req.get("payload") if isinstance(act_req.get("payload"), dict) else {}
                                        if act_name == "direct_video_action":
                                            threading.Thread(
                                                target=self.trigger_browser_video_action,
                                                args=(dict(act_pl),),
                                                daemon=True,
                                            ).start()
                                        elif act_name == "qianchuan_cdp_fill":
                                            threading.Thread(
                                                target=self.fill_qianchuan_upload_via_cdp,
                                                kwargs={"payload": dict(act_pl), "ws_url": ws_u, "page_url": str(t_obj.get("url") or "")},
                                                daemon=True,
                                            ).start()
                                        elif act_name == "set_auto_harvest":
                                            self.set_harvest_prefs(bool(act_pl.get("auto_harvest_enabled", True)))
                                        elif act_name == "search_1688_image":
                                            threading.Thread(
                                                target=lambda _p=dict(act_pl): self.search_1688_by_image(
                                                    image_url=str(_p.get("image_url") or ""),
                                                    fallback_keyword=str(_p.get("fallback_keyword") or ""),
                                                    open_browser=True,
                                                ),
                                                daemon=True,
                                            ).start()
                except Exception:
                    pass

        threading.Thread(target=_loop, daemon=True, name="guashop-ext-overlay-cdp").start()

    @staticmethod
    def get_browser_sniffer_js() -> str:
        """Return self-contained JS IIFE executable via `QWebEnginePage.runJavaScript` or CDP `Runtime.evaluate`."""
        return get_browser_sniffer_js()

    # -------------------- Store Helpers --------------------
    def _radar_store_sig(self) -> tuple[int, int]:
        try:
            fp = self.store.root / f"{self.STORE_KEY}.json"
            if fp.is_file():
                st = fp.stat()
                return (int(st.st_size), int(st.st_mtime_ns))
        except OSError:
            pass
        return (-1, -1)

    @staticmethod
    def _is_polluted_jichuang_or_promo_item(it: dict[str, Any]) -> bool:
        for k in ("page_url", "share_url", "video_url", "cover_url"):
            u = str(it.get(k) or "").lower()
            if "aic.oceanengine.com" in u:
                return True
        t = str(it.get("title") or "").strip()
        if re.match(r"^视频\s*[A-Z]{1,3}\s*\d+(?:\.\d+)?$", t, re.I):
            return True
        if t.startswith("开启全店托管，海量商品简单投"):
            return True
        # Purge synthetic multi-thumbnail preview-only rows that have ZERO playable video, ZERO aweme_id, ZERO local file, and ZERO product_id
        vid_u = str(it.get("video_url") or "").strip()
        if vid_u and not _is_direct_media_url(vid_u):
            vid_u = ""
        aid_s = str(it.get("aweme_id") or "").strip()
        lp_s = str(it.get("local_video_path") or "").strip()
        pid_s = str(it.get("product_id") or "").strip()
        shr_s = str(it.get("share_url") or "").strip()
        cov_s = str(it.get("cover_url") or "").lower()
        if not any((vid_u, aid_s, lp_s, pid_s)):
            has_video_share = bool(shr_s and re.search(r"(?:video/|short-video/|v\.douyin|v\.kuaishou|aweme_id=|modal_id=)", shr_s, re.I))
            if not has_video_share:
                if re.search(r"(?:·\s*TOP爆款短视频\s*#\d+|·\s*爆款带货视频\s*#[0-9a-fA-F]+|爆款素材_[0-9a-fA-F]{4,10}$)", t):
                    return True
                if "/play.png" in cov_s:
                    return True
        return False

    def _load_items(self) -> list[dict[str, Any]]:
        sig = self._radar_store_sig()
        cached_list = getattr(self, "_items_mem_cache", None)
        if cached_list is not None and sig != (-1, -1) and getattr(self, "_items_mem_sig", None) == sig:
            return [dict(it) for it in cached_list]
        raw = self.store.read(self.STORE_KEY, default=[])
        if not isinstance(raw, list):
            clean_list: list[dict[str, Any]] = []
            purged = False
        else:
            raw_dicts = [it for it in raw if isinstance(it, dict)]
            clean_list = [it for it in raw_dicts if not self._is_polluted_jichuang_or_promo_item(it)]
            purged = len(clean_list) < len(raw_dicts)
        if purged:
            try:
                self.store.write(self.STORE_KEY, clean_list)
            except Exception:
                pass
        self._items_mem_cache = [dict(it) for it in clean_list]
        self._items_by_id = {str(it.get("id") or ""): dict(it) for it in clean_list if it.get("id")}
        self._items_mem_sig = self._radar_store_sig()
        return clean_list

    def find_item_fast(self, item_id: str) -> dict[str, Any] | None:
        """O(1) memory-cached item lookup (avoids repeated JSON file parses during 150-card cover streaming)."""
        iid = str(item_id or "").strip()
        if not iid:
            return None
        sig = self._radar_store_sig()
        by_id = getattr(self, "_items_by_id", None)
        if by_id is None or (sig != (-1, -1) and getattr(self, "_items_mem_sig", None) != sig):
            self._load_items()
            by_id = getattr(self, "_items_by_id", {})
        hit = by_id.get(iid)
        return dict(hit) if hit is not None else None

    def _save_items(self, items: list[dict[str, Any]]) -> None:
        self.store.write(self.STORE_KEY, items)
        self._items_mem_cache = [dict(it) for it in items if isinstance(it, dict)]
        self._items_by_id = {str(it.get("id") or ""): dict(it) for it in self._items_mem_cache if it.get("id")}
        self._items_mem_sig = self._radar_store_sig()

    # -------------------- Browser Preference & Auto-Pilot Helpers --------------------
    def get_browser_preferences(self) -> dict[str, Any]:
        ws = self.store.read("workspace-settings", {})
        if not isinstance(ws, dict):
            ws = {}
        pref = str(ws.get("radar_preferred_browser_v2") or "").strip().lower()
        custom_exe = str(ws.get("radar_custom_browser_exe") or "").strip()
        browsers = list_local_browsers(custom_exe=custom_exe)
        if not pref:
            pref = "builtin"
        chosen = next((b for b in browsers if b["id"] == pref and b["found"]), None)
        if chosen is None:
            chosen = next((b for b in browsers if b["id"] == "builtin"), browsers[0])
            pref = chosen["id"]
        return {
            "preferred_browser": pref,
            "custom_browser_exe": custom_exe,
            "browsers": browsers,
            "available_browsers": browsers,
            "active_browser": chosen,
        }

    def save_browser_preferences(self, preferred_browser: str = "", custom_browser_exe: str | None = None) -> dict[str, Any]:
        ws = self.store.read("workspace-settings", {})
        if not isinstance(ws, dict):
            ws = {}
        if preferred_browser:
            norm_p = str(preferred_browser).strip().lower()
            if norm_p in ("edg", "msedge"):
                norm_p = "edge"
            ws["radar_preferred_browser_v2"] = norm_p
            ws["radar_preferred_browser"] = norm_p
        if custom_browser_exe is not None:
            ws["radar_custom_browser_exe"] = str(custom_browser_exe).strip().strip('"')
        self.store.write("workspace-settings", ws)
        return {"ok": True} | self.get_browser_preferences()

    def _install_api_hook_on_tab(self, ws_url: str) -> None:
        """Zero-Risk-Control Passive Hook: Never touches MainWorld `window.fetch`/`XHR` or `Runtime.enable`.
        Delegates to `self.workspace_hub` which uses passive `Network.enable` + Isolated World `gs_iso`."""
        if not ws_url:
            return
        self.workspace_hub.ensure_daemon()
        try:
            self.workspace_hub.attach_now()
        except Exception:
            pass

    def autopilot_jump_and_sniff(
        self,
        cdp_url: str = "",
        platform_id: str = "compass",
        tab_id: str = "",
    ) -> dict[str, Any]:
        """Inside the logged-in browser session (keeping genuine cookies + bdms `a_bogus`/`msToken` intact):
        automatically jump past homepage/login straight into the video ranking menu, click through tabs, and sniff!"""
        b_pref = self.get_browser_preferences()
        eff_cdp = str(cdp_url or (b_pref["active_browser"].get("cdp_url")) or DEFAULT_DEDICATED_CDP_URL).strip()
        probe = self.probe_local_cdp(cdp_url=eff_cdp)
        tabs = probe.get("tabs") or []
        if not probe.get("connected") or not tabs:
            raise RuntimeError("尚未检测到已打开的专用浏览器窗口，请先点击上方平台按钮打开浏览器并登录")

        pid = str(platform_id or "compass").strip().lower() or "compass"
        chosen = None
        if tab_id:
            chosen = next((t for t in tabs if t["id"] == tab_id), None)
        if chosen is None:
            doms = _PLATFORM_DOMAINS.get(pid) or ("jinritemai", "oceanengine", "chanmama", "douyin")
            chosen = next((t for t in tabs if any(d in t["url"].lower() for d in doms)), tabs[-1])

        ws_url = chosen["ws_url"]
        self._install_api_hook_on_tab(ws_url)

        cur_url = str(_cdp_runtime_evaluate(ws_url, "String(location.href || '')", timeout=4.0) or chosen.get("url") or "")
        low_url = cur_url.lower()

        cookies_res = {}
        try:
            cookies_res = _cdp_command(ws_url, "Network.getAllCookies", {}, timeout=4.0)
        except Exception:
            pass
        cookie_list = cookies_res.get("cookies") if isinstance(cookies_res, dict) else []
        auth_cookie_names = {"sessionid", "sessionid_ss", "sid_tt", "uid_tt", "passport_csrf_token", "compass_token", "Luopan-Token"}
        has_auth_cookie = any(
            isinstance(c, dict) and (c.get("name") in auth_cookie_names) and any(d in str(c.get("domain") or "") for d in ("jinritemai", "oceanengine", "chanmama", "douyin"))
            for c in (cookie_list or [])
        )

        if "/login" in low_url and not has_auth_cookie:
            raise RuntimeError("当前浏览器标签页尚未完成登录，请先在浏览器扫码登录后，系统将自动跳进视频榜单")

        if pid == "compass":
            is_on_fxg_video_ops = "fxg.jinritemai.com/ffa/content-tool" in low_url
            if "compass.jinritemai.com" not in low_url and not is_on_fxg_video_ops:
                _cdp_command(ws_url, "Page.navigate", {"url": "https://compass.jinritemai.com/shop/chance/rank-video?rank_type=1"}, timeout=6.0)
                time.sleep(3.2)
                self._install_api_hook_on_tab(ws_url)
        elif pid == "qianchuan":
            if (
                "/login" in low_url
                or "business.oceanengine.com" in low_url
                or "aic.oceanengine.com" in low_url
                or "cc.oceanengine.com" in low_url
            ):
                _cdp_command(
                    ws_url,
                    "Page.navigate",
                    {"url": "https://qianchuan.jinritemai.com/"},
                    timeout=6.0,
                )
                time.sleep(3.2)
                self._install_api_hook_on_tab(ws_url)
        elif pid == "buyin":
            if "/login" in low_url:
                _cdp_command(ws_url, "Page.navigate", {"url": "https://buyin.jinritemai.com/dashboard"}, timeout=6.0)
                time.sleep(3.2)
                self._install_api_hook_on_tab(ws_url)

        sn_res = self.sniff_local_cdp(cdp_url=eff_cdp, tab_id=chosen["id"], platform=pid)
        if callable(self.emit_event) and sn_res.get("ok"):
            try:
                self.emit_event({"type": "radar_sniffed", "data": sn_res})
            except Exception:
                pass
        return sn_res

    def _start_post_login_autopilot_watcher(self, cdp_url: str, platform_id: str) -> None:
        """Background watcher: waits for user to scan QR login, then automatically navigates into Video Ranking & sniffs!"""
        if platform_id not in ("compass", "qianchuan", "buyin"):
            return
        self._autopilot_generation += 1
        my_gen = self._autopilot_generation

        def _watch() -> None:
            jumped = False
            for _ in range(55):
                time.sleep(2.0)
                if my_gen != self._autopilot_generation:
                    return
                probe = self.probe_local_cdp(cdp_url=cdp_url)
                if not probe.get("connected") or not probe.get("tabs"):
                    return
                tabs = probe["tabs"]
                doms = _PLATFORM_DOMAINS.get(platform_id) or ()
                tab = next((t for t in tabs if any(d in t["url"].lower() for d in doms)), tabs[-1])
                ws_u = tab.get("ws_url") or ""
                if not ws_u:
                    continue
                self._install_api_hook_on_tab(ws_u)
                u_low = str(tab.get("url") or "").lower()
                is_logged_in_home = (
                    (
                        platform_id == "compass"
                        and "content-tool" not in u_low
                        and ("fxg.jinritemai.com/ffa/mshop" in u_low or ("compass.jinritemai.com/shop" in u_low and "/login" not in u_low and "/chance/" not in u_low and "video" not in u_low))
                    )
                    or (platform_id == "qianchuan" and "/login" not in u_low and ("oceanengine.com" in u_low or "qianchuan.jinritemai.com" in u_low))
                    or (platform_id == "buyin" and "buyin.jinritemai.com" in u_low and "/login" not in u_low)
                )
                if is_logged_in_home and not jumped:
                    jumped = True
                    try:
                        res = self.autopilot_jump_and_sniff(cdp_url=cdp_url, platform_id=platform_id, tab_id=tab["id"])
                        if int(res.get("added") or 0) > 0:
                            return
                    except Exception:
                        pass
                elif jumped:
                    try:
                        sn = self.sniff_local_cdp(cdp_url=cdp_url, tab_id=tab["id"], platform=platform_id, auto_click_streams=False)
                        if int(sn.get("added") or 0) > 0:
                            if callable(self.emit_event):
                                self.emit_event({"type": "radar_sniffed", "data": sn})
                            return
                    except Exception:
                        pass

        threading.Thread(target=_watch, name=f"guashop-radar-autopilot-{platform_id}", daemon=True).start()

    # -------------------- Channel 1: Local Chrome/Edge Dedicated & CDP --------------------
    def launch_system_browser(
        self,
        platform_id: str = "qianchuan",
        url: str = "",
        cdp_port: int = 0,
        preferred_browser: str = "",
        custom_browser_exe: str = "",
        enable_autopilot: bool = False,
    ) -> dict[str, Any]:
        """Launch or reuse a dedicated persistent local Edge / Chrome / Custom window with CDP & auto-pilot attached."""
        pid = str(platform_id or "qianchuan").strip() or "qianchuan"
        plat_rec = _PLATFORM_MAP.get(pid) or RADAR_PLATFORMS[0]
        target_url = str(url or "").strip() or plat_rec["url"]

        if preferred_browser or custom_browser_exe:
            self.save_browser_preferences(
                preferred_browser=preferred_browser,
                custom_browser_exe=custom_browser_exe if custom_browser_exe else None,
            )
        prefs = self.get_browser_preferences()
        eff_pref = str(preferred_browser or prefs["preferred_browser"] or "auto").strip().lower()
        eff_custom = str(custom_browser_exe or prefs["custom_browser_exe"] or "").strip()

        browser_info = find_local_chromium_browser(eff_pref, custom_exe=eff_custom)
        b_kind = str(browser_info.get("kind") or "chrome")
        port = int(cdp_port) if int(cdp_port or 0) > 0 else BROWSER_CDP_PORTS.get(b_kind, DEFAULT_DEDICATED_CDP_PORT)
        cdp_url = f"http://127.0.0.1:{port}"
        prof_folder = BROWSER_PROFILE_DIRS.get(b_kind, "chrome_radar_profile")
        profile_dir = (self.store.root / prof_folder).resolve()
        profile_dir.mkdir(parents=True, exist_ok=True)
        proxy_info = detect_system_proxy_info()

        probe = self.probe_local_cdp(cdp_url=cdp_url)
        if probe.get("connected"):
            sess = _make_http_session(bypass_proxy=True)
            opened_tab: dict[str, Any] | None = None
            doms = _PLATFORM_DOMAINS.get(pid) or ()
            explicit_deep = bool(url and str(url).strip() and str(url).strip() != plat_rec["url"])
            existing_plat_tab = _pick_best_platform_tab(probe.get("tabs") or [], doms)
            if existing_plat_tab is None and pid == "qianchuan":
                # Reclaim any tab that got stuck on JiChuang (`aic.oceanengine.com` / `cc.oceanengine.com`) and redirect to real Qianchuan!
                existing_plat_tab = _pick_best_platform_tab(probe.get("tabs") or [], ("aic.oceanengine.com", "cc.oceanengine.com"))
            try:
                if existing_plat_tab and existing_plat_tab.get("id"):
                    # Reuse existing logged-in tab instead of opening a fresh /login tab!
                    sess.get(f"{cdp_url}/json/activate/{existing_plat_tab['id']}", timeout=2.5)
                    ex_url = str(existing_plat_tab.get("url") or "")
                    # Never navigate away from an already-open logged-in page unless stuck on official promo homepage, JiChuang, or Compass own-shop `/shop` root
                    is_stuck_promo = (
                        "fxg.jinritemai.com/ffa/mshop/homepage" in ex_url.lower()
                        or (pid == "qianchuan" and ("aic.oceanengine.com" in ex_url.lower() or "cc.oceanengine.com" in ex_url.lower()))
                    )
                    is_compass_own_root = (
                        pid == "compass"
                        and not any(k in ex_url.lower() for k in ("/chance/", "content-tool", "short-video", "video", "rank", "talent", "competitor"))
                        and ("/chance/" in target_url.lower() or "content-tool" in target_url.lower())
                        and not any(k in ex_url.lower() for k in ("/login", "/passport"))
                    )
                    is_tx_root = (
                        pid == "wechat_channels"
                        and ex_url.lower().rstrip("/") in ("https://ad.qq.com", "https://e.qq.com", "https://ad.qq.com/cm")
                        and "creative-assets" in target_url.lower()
                    )
                    if (is_stuck_promo or is_compass_own_root or is_tx_root or (explicit_deep and ex_url != target_url)) and existing_plat_tab.get("ws_url") and ex_url != target_url:
                        self._install_api_hook_on_tab(existing_plat_tab["ws_url"])
                        _cdp_command(existing_plat_tab["ws_url"], "Page.navigate", {"url": target_url}, timeout=5.0)
                    elif existing_plat_tab.get("ws_url"):
                        self._install_api_hook_on_tab(existing_plat_tab["ws_url"])
                    opened_tab = existing_plat_tab
                else:
                    enc_url = urllib.parse.quote(target_url, safe=":/?&=%#+")
                    for method in ("PUT", "GET"):
                        resp = sess.request(method, f"{cdp_url}/json/new?{enc_url}", timeout=3.0)
                        if resp.status_code == 200:
                            opened_tab = resp.json() if resp.text.strip().startswith("{") else None
                            break
                    if opened_tab and opened_tab.get("id"):
                        sess.get(f"{cdp_url}/json/activate/{opened_tab['id']}", timeout=2.0)
                    elif probe.get("tabs"):
                        first_tab = probe["tabs"][0]
                        if first_tab.get("ws_url"):
                            _cdp_runtime_evaluate(
                                first_tab["ws_url"],
                                f"window.open({json.dumps(target_url)}, '_blank'); 'ok'",
                                timeout=4.0,
                            )
            except Exception:
                pass
            finally:
                sess.close()
            time.sleep(0.25)
            refreshed = self.probe_local_cdp(cdp_url=cdp_url)
            for t_obj in (refreshed.get("tabs") or []):
                if t_obj.get("ws_url"):
                    self._install_api_hook_on_tab(t_obj["ws_url"])
            if enable_autopilot and int(cdp_port or 0) in (0, 19222, 19223, 19224):
                self._start_post_login_autopilot_watcher(cdp_url, pid)
            return {
                "ok": True,
                "launched": True,
                "reused": True,
                "browser_id": b_kind,
                "browser_name": browser_info.get("name") or "本机 Chromium 浏览器",
                "browser_exe": browser_info.get("exe") or "",
                "platform_id": pid,
                "target_url": target_url,
                "cdp_port": port,
                "cdp_url": cdp_url,
                "connected": bool(refreshed.get("connected", True)),
                "tabs": refreshed.get("tabs") or probe.get("tabs") or [],
                "profile_dir": str(profile_dir),
                "proxy_info": proxy_info,
                "browser_prefs": self.get_browser_preferences(),
            }

        if not browser_info.get("found"):
            raise RuntimeError("未检测到所选浏览器可执行文件，请在下拉框切换 Edge / Chrome 或自选浏览器 .exe")

        cmd = [
            browser_info["exe"],
            f"--remote-debugging-port={port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={profile_dir}",
            f"--proxy-bypass-list={_CHROMIUM_DOMESTIC_PROXY_BYPASS}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-popup-blocking",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--window-size=1380,880",
            target_url,
        ]
        popen_kwargs: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "stdin": subprocess.DEVNULL,
        }
        if os.name == "nt":
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 1
            popen_kwargs["startupinfo"] = si

        subprocess.Popen(cmd, **popen_kwargs)

        final_probe = probe
        for _ in range(18):
            time.sleep(0.25)
            final_probe = self.probe_local_cdp(cdp_url=cdp_url)
            if final_probe.get("connected") and final_probe.get("tabs"):
                break

        for t_obj in (final_probe.get("tabs") or []):
            if t_obj.get("ws_url"):
                self._install_api_hook_on_tab(t_obj["ws_url"])
        if enable_autopilot and int(cdp_port or 0) in (0, 19222, 19223, 19224):
            self._start_post_login_autopilot_watcher(cdp_url, pid)

        return {
            "ok": True,
            "launched": True,
            "reused": False,
            "browser_id": b_kind,
            "browser_name": browser_info["name"],
            "browser_exe": browser_info["exe"],
            "platform_id": pid,
            "target_url": target_url,
            "cdp_port": port,
            "cdp_url": cdp_url,
            "connected": bool(final_probe.get("connected")),
            "tabs": final_probe.get("tabs") or [],
            "profile_dir": str(profile_dir),
            "proxy_info": proxy_info,
            "browser_prefs": self.get_browser_preferences(),
        }

    def probe_local_cdp(
        self,
        cdp_url: str = "http://127.0.0.1:9222",
        timeout: float = 1.2,
        bypass_closed_memo: bool = False,
    ) -> dict[str, Any]:
        """Read-only probe of local Chrome/Edge `--remote-debugging-port` `/json/list` bypassing system proxies."""
        base = str(cdp_url or "http://127.0.0.1:9222").strip().rstrip("/")
        if not base.startswith(("http://", "https://")):
            base = f"http://{base}"
        hint = (
            "未检测到本机 9222 调试端口；可直接点击右侧「切换内置登录浏览器」免配置扫码登录，"
            "或用 --remote-debugging-port=9222 启动浏览器"
        )
        # Fast 60ms localhost TCP pre-check (eliminates Windows 2.05s SYN retransmit freeze when Edge/Chrome is closed!)
        if _is_local_host(base):
            now_mono = time.monotonic()
            closed_ts = _CDP_CLOSED_MEMO.get(base, 0.0)
            if not bypass_closed_memo and (now_mono - closed_ts) < 1.2:
                return {"ok": True, "connected": False, "cdp_url": base, "tabs": [], "launch_hint": hint}
            try:
                parsed_cdp = urllib.parse.urlparse(base)
                c_host = parsed_cdp.hostname or "127.0.0.1"
                c_port = int(parsed_cdp.port or 9222)
                with socket.create_connection((c_host, c_port), timeout=0.06):
                    pass
                _CDP_CLOSED_MEMO.pop(base, None)
            except OSError:
                _CDP_CLOSED_MEMO[base] = now_mono
                return {"ok": True, "connected": False, "cdp_url": base, "tabs": [], "launch_hint": hint}

        sess = _make_http_session(bypass_proxy=_is_local_host(base))
        try:
            resp = sess.get(f"{base}/json/list", timeout=max(0.25, float(timeout or 1.2)))
            resp.raise_for_status()
            payload = resp.json()
            if not isinstance(payload, list):
                raise ValueError("CDP /json/list 返回格式非列表")
        except Exception:
            return {
                "ok": True,
                "connected": False,
                "cdp_url": base,
                "tabs": [],
                "launch_hint": hint,
            }
        finally:
            sess.close()

        page_tabs: list[dict[str, str]] = []
        fallback_tabs: list[dict[str, str]] = []
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            ws_url = str(entry.get("webSocketDebuggerUrl") or "").strip()
            url = str(entry.get("url") or "").strip()
            ttype = str(entry.get("type") or "page").strip().lower()
            tab_obj = {
                "id": str(entry.get("id") or ""),
                "title": str(entry.get("title") or "").strip(),
                "url": url,
                "ws_url": ws_url,
            }
            if not ws_url:
                continue
            if ttype in ("page", "webview") and not url.startswith(("devtools://", "chrome-extension://", "extension://")):
                page_tabs.append(tab_obj)
            else:
                fallback_tabs.append(tab_obj)

        return {
            "ok": True,
            "connected": True,
            "cdp_url": base,
            "tabs": page_tabs if page_tabs else fallback_tabs,
        }

    def sniff_local_cdp(
        self,
        cdp_url: str = "http://127.0.0.1:9222",
        tab_id: str = "",
        platform: str = "auto",
        auto_click_streams: bool = False,
    ) -> dict[str, Any]:
        """Execute passive DOM/React-Fiber/API sniffer JS (zero synthetic clicks by default to prevent platform anti-bot triggers)."""
        probe = self.probe_local_cdp(cdp_url=cdp_url)
        tabs: list[dict[str, str]] = probe.get("tabs") or []
        if not probe.get("connected") or not tabs:
            existing = self._load_items()
            return {
                "ok": False,
                "connected": False,
                "cdp_url": probe.get("cdp_url", cdp_url),
                "added": 0,
                "total": len(existing),
                "items": existing,
                "launch_hint": probe.get("launch_hint", ""),
                "error": probe.get("launch_hint") or "未找到可嗅探的本机浏览器标签页",
            }

        chosen: dict[str, str] | None = None
        clean_tid = str(tab_id or "").strip()
        if clean_tid:
            chosen = next((t for t in tabs if t["id"] == clean_tid), None)
            if chosen is None:
                chosen = next((t for t in tabs if clean_tid in t["url"] or clean_tid in t["title"]), None)

        domain_priority = (
            "compass.jinritemai",
            "oceanengine",
            "jinritemai",
            "kuaishou",
            "kwaixiaodian",
            "weixin.qq",
            "ad.qq",
            "newrank",
            "chanmama",
            "chandashi",
            "douyin",
            "iesdouyin",
        )
        if chosen is None and platform and platform != "auto" and platform in _PLATFORM_MAP:
            dom_candidates = _PLATFORM_DOMAINS.get(platform) or ()
            if not dom_candidates:
                plat_host = urllib.parse.urlparse(_PLATFORM_MAP[platform]["url"]).hostname or ""
                dom_candidates = (plat_host,) if plat_host else ()
            if dom_candidates:
                chosen = _pick_best_platform_tab(tabs, tuple(dom_candidates))

        if chosen is None:
            chosen = _pick_best_platform_tab(tabs, domain_priority)
        if chosen is None:
            chosen = next(
                (t for t in tabs if not t["url"].lower().startswith(("chrome://", "edge://", "about:"))),
                tabs[0],
            )

        self._install_api_hook_on_tab(chosen["ws_url"])
        raw_json = _cdp_runtime_evaluate(chosen["ws_url"], self.get_browser_sniffer_js(), timeout=12.0)

        # Also harvest same-process child iframes (e.g. `https://admuse.qq.com` inside `https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION`)
        try:
            top_parsed = json.loads(raw_json) if (isinstance(raw_json, str) and raw_json.strip().startswith("{")) else {"items": []}
            if any(d in chosen["url"].lower() for d in ("ad.qq.com", "e.qq.com", "weixin.qq.com")) or not (top_parsed.get("items") or []):
                child_snaps = _cdp_evaluate_child_frames(
                    chosen["ws_url"],
                    self.get_browser_sniffer_js(),
                    domain_hints=("admuse.qq.com", "jinritemai.com", "oceanengine.com"),
                    timeout=10.0,
                )
                merged_child_items = list(top_parsed.get("items") or [])
                for cs in child_snaps:
                    c_obj = json.loads(cs) if (isinstance(cs, str) and cs.strip().startswith("{")) else (cs if isinstance(cs, dict) else {})
                    c_items = c_obj.get("items") or []
                    if c_items:
                        merged_child_items.extend(c_items)
                        if not top_parsed.get("platform_guess") or top_parsed.get("platform_guess") == "douyin":
                            top_parsed["platform_guess"] = c_obj.get("platform_guess") or top_parsed.get("platform_guess")
                if len(merged_child_items) > len(top_parsed.get("items") or []):
                    top_parsed["items"] = merged_child_items
                    raw_json = json.dumps(top_parsed, ensure_ascii=False)
        except Exception:
            pass

        if auto_click_streams and isinstance(raw_json, str) and raw_json.strip().startswith("{"):
            try:
                parsed_first = json.loads(raw_json)
                first_items = parsed_first.get("items") or []
                has_stream_cnt = sum(
                    1 for x in first_items if isinstance(x, dict) and (x.get("video_url") or x.get("aweme_id"))
                )
                if len(first_items) > 0 and has_stream_cnt == 0 and any(d in chosen["url"].lower() for d in ("compass.jinritemai", "oceanengine", "buyin.jinritemai", "chanmama")):
                    auto_click_js = r"""(async () => {
                      const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
                      const rows = Array.from(document.querySelectorAll('tbody tr, [class*="auxo-table-tr"], [class*="arco-table-tr"], [class*="semi-table-row"], [class*="rank-item"]'))
                        .filter((r) => !r.closest("thead") && r.offsetParent !== null)
                        .slice(0, 6);
                      const streams = [];
                      for (const row of rows) {
                        const plusBadge = Array.from(row.querySelectorAll('span, div, a')).find((n) => /^\+\s*\d+$/.test(String(n.innerText || "").trim()));
                        const tds = row.children ? Array.from(row.children) : [];
                        const lastMediaCell = tds.length >= 3 ? tds[tds.length - 2] || tds[tds.length - 1] : row;
                        const img = (lastMediaCell && lastMediaCell.querySelector && lastMediaCell.querySelector("img")) || row.querySelector("img");
                        const clickTarget = plusBadge || row.querySelector('[class*="play"], [class*="video-card"], [class*="cover"], [class*="thumb"]') || img;
                        if (!clickTarget) continue;
                        const beforeCnt = performance.getEntriesByType("resource").length;
                        clickTarget.click();
                        await sleep(580);
                        let foundUrl = "";
                        const vids = Array.from(document.querySelectorAll("video"));
                        for (const v of vids) {
                          const s = String(v.currentSrc || v.src || "");
                          if (s.startsWith("http") && !/(obj\/eden|ies-fe|ecom-fe|lottie)/i.test(s)) { foundUrl = s; break; }
                        }
                        if (!foundUrl) {
                          const entries = performance.getEntriesByType("resource").slice(beforeCnt);
                          for (const e of entries) {
                            const n = String(e.name || "");
                            if (/\.(mp4|m4v)(\?|$)|douyinvod|bytevcloudcdn|ecombdvideo|mime_type=video_mp4/i.test(n) && !/(obj\/eden|ies-fe|ecom-fe|lottie)/i.test(n)) {
                              foundUrl = n;
                              break;
                            }
                          }
                        }
                        if (foundUrl) streams.push(foundUrl);
                        const closeBtn = document.querySelector('[class*="modal-close"], [class*="drawer-close"], [class*="auxo-drawer-close"], [aria-label="Close"], [aria-label="关闭"]');
                        if (closeBtn) closeBtn.click();
                        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", keyCode: 27, bubbles: true }));
                        await sleep(160);
                      }
                      return JSON.stringify(streams);
                    })()"""
                    raw_streams_str = _cdp_runtime_evaluate(chosen["ws_url"], auto_click_js, timeout=14.0, await_promise=True)
                    harvested_streams = json.loads(raw_streams_str) if isinstance(raw_streams_str, str) and raw_streams_str.startswith("[") else []
                    raw_json_2 = _cdp_runtime_evaluate(chosen["ws_url"], self.get_browser_sniffer_js(), timeout=10.0)
                    if isinstance(raw_json_2, str) and raw_json_2.startswith("{"):
                        parsed_2 = json.loads(raw_json_2)
                        items_2 = parsed_2.get("items") or first_items
                        s_idx = 0
                        for it2 in items_2:
                            if isinstance(it2, dict) and not it2.get("video_url") and s_idx < len(harvested_streams):
                                it2["video_url"] = harvested_streams[s_idx]
                                s_idx += 1
                        raw_json = json.dumps(parsed_2, ensure_ascii=False)
            except Exception:
                pass

        ingested = self.ingest_sniffed_items(raw_json or {"items": []}, platform=platform)
        ingested["connected"] = True
        ingested["cdp_url"] = probe["cdp_url"]
        ingested["tab"] = chosen
        return ingested

    # -------------------- Channel 2 & Table/Link/API Ingestion --------------------
    def ingest_sniffed_items(
        self,
        raw_payload: dict[str, Any] | list[dict[str, Any]] | str,
        platform: str = "auto",
    ) -> dict[str, Any]:
        """Normalize, deduplicate, and persist sniffed or imported items under `radar-items`."""
        page_url = ""
        page_title = ""
        platform_guess = ""
        raw_list: list[dict[str, Any]] = []

        if isinstance(raw_payload, str):
            txt = raw_payload.strip()
            if not txt:
                raw_list = []
            else:
                try:
                    decoded = json.loads(txt)
                    return self.ingest_sniffed_items(decoded, platform=platform)
                except Exception:
                    raw_list = _parse_freeform_lines_to_items(txt)
        elif isinstance(raw_payload, dict):
            page_url = str(raw_payload.get("page_url") or "")
            page_title = str(raw_payload.get("page_title") or "")
            platform_guess = str(raw_payload.get("platform_guess") or raw_payload.get("platform") or "")
            if isinstance(raw_payload.get("items"), list):
                raw_list = [x for x in raw_payload["items"] if isinstance(x, dict)]
            elif any(raw_payload.get(k) for k in ("video_url", "share_url", "local_video_path", "aweme_id", "title")):
                raw_list = [raw_payload]
        elif isinstance(raw_payload, list):
            raw_list = [x for x in raw_payload if isinstance(x, dict)]

        if isinstance(raw_payload, dict) and not raw_payload.get("manual_pick"):
            src_hint = str(raw_payload.get("source") or raw_payload.get("trigger") or "").lower()
            if (raw_payload.get("auto") or "auto" in src_hint) and not self.get_harvest_prefs().get("auto_harvest_enabled", False):
                with self._lock:
                    existing_now = self._load_items()
                return {"ok": True, "added": 0, "updated": 0, "total": len(existing_now), "items": existing_now[:80]}

        if "aic.oceanengine.com" in page_url.lower():
            with self._lock:
                existing_now = self._load_items()
            return {"ok": True, "added": 0, "updated": 0, "total": len(existing_now), "items": existing_now[:80]}

        explicit_plat = platform if (platform and platform != "auto" and platform in _PLATFORM_MAP) else ""

        with self._lock:
            existing = self._load_items()
            added = 0

            def _is_official_promo_text(t_str: str) -> bool:
                s = str(t_str or "").strip()
                return bool(
                    re.search(
                        r"(抖音电商官网|抖音小店入驻|兴趣电商直播带货平台|巨量百应官网|巨量千川官网|磁力金牛官网|快手商业化|腾讯广告官网|商家入驻|立即入驻|开启全店托管，海量商品简单投)",
                        s,
                        re.I,
                    )
                )

            def _is_bad_radar_title(t_str: str) -> bool:
                s = str(t_str or "").strip()
                if not s:
                    return True
                if re.match(r"^\+\s*\d+\s*$", s):
                    return True
                if re.match(r"^视频\s*[A-Z]{1,3}\s*\d+(?:\.\d+)?$", s, re.I):
                    return True
                if re.match(r"^(?:电商罗盘|巨量千川|巨量百应|快手磁力金牛|微信视频号|蝉妈妈|抖音同行)爆款(?:素材)?_[0-9a-fA-F]{4,10}$", s):
                    return True
                if _is_official_promo_text(s):
                    return True
                if re.search(r"(腾讯妙思灵感|营销创意洞察|妙思\s*Creative\+|客户工作台)", s, re.I):
                    return True
                if re.search(r"(核心数据|视频概览|达人榜单|视频达人榜|短视频榜单|内容榜单|商品榜单|店铺榜单)[-_—·|\s]*(抖音电商罗盘|抖店|电商罗盘)?$", s, re.I):
                    return True
                return s in (
                    "嗅探爆款视频", "页面媒体流视频", "页面捕获带货视频", "抖音电商罗盘", "抖音电商·百应", "花费增幅", "花费指数",
                    "去发品", "发AI视频", "发图文", "无货源铺货", "视频发布", "返回首页", "一键跟拍", "去跟拍", "立即跟拍", "亮点解析", "短视频运营", "收起导航", "AI助手",
                )

            def _find_duplicate(cand: dict[str, Any]) -> dict[str, Any] | None:
                c_aid = cand["aweme_id"]
                c_share = _normalize_url_for_dedup(cand["share_url"])
                c_vid = _normalize_url_for_dedup(cand["video_url"])
                c_cov = _normalize_url_for_dedup(cand["cover_url"])
                c_local = os.path.normcase(cand["local_video_path"]) if cand["local_video_path"] else ""
                c_title = cand["title"].strip().lower()
                generic_titles = {"", "嗅探爆款视频", "页面媒体流视频", "页面捕获带货视频", page_title.strip().lower()}

                for cur in existing:
                    cur_vid = _normalize_url_for_dedup(cur.get("video_url", ""))
                    different_videos = bool(c_vid and cur_vid and c_vid != cur_vid)
                    if c_aid and cur.get("aweme_id") == c_aid:
                        return cur
                    if c_vid and cur_vid == c_vid:
                        return cur
                    if c_local and cur.get("local_video_path") and os.path.normcase(cur["local_video_path"]) == c_local:
                        return cur
                    if different_videos:
                        continue
                    if c_share and _normalize_url_for_dedup(cur.get("share_url", "")) == c_share:
                        return cur
                    cur_cov = _normalize_url_for_dedup(cur.get("cover_url", ""))
                    if c_cov and cur_cov and c_cov == cur_cov and not (c_aid and cur.get("aweme_id") and c_aid != cur.get("aweme_id")):
                        return cur
                    if c_title not in generic_titles and not _is_bad_radar_title(c_title) and len(c_title) >= 4:
                        if c_cov and cur_cov and c_cov != cur_cov:
                            continue
                        if str(cur.get("title") or "").strip().lower() == c_title:
                            return cur
                return None

            for raw_it in raw_list:
                share_url = str(raw_it.get("share_url") or "").strip()
                if re.search(r"fxg\.jinritemai\.com/market/tyr/activity-detail|[?&](?:mainId|activity_id|notice_id)=", share_url, re.I):
                    continue
                video_url = decode_tencent_svp_url(str(raw_it.get("video_url") or "").strip())
                if video_url.lower().startswith("blob:"):
                    video_url = ""
                if video_url and not _is_direct_media_url(video_url):
                    maybe_v_aid = _extract_aweme_id(video_url)
                    if maybe_v_aid and not share_url:
                        share_url = f"https://www.douyin.com/video/{maybe_v_aid}"
                    video_url = ""
                if share_url and _is_direct_media_url(share_url) and not video_url:
                    video_url, share_url = decode_tencent_svp_url(share_url), ""

                local_vp = str(raw_it.get("local_video_path") or "").strip()
                if local_vp and Path(local_vp).exists():
                    local_vp = str(Path(local_vp).resolve())

                aweme_id = (
                    _extract_aweme_id(str(raw_it.get("aweme_id") or ""))
                    or _extract_aweme_id(share_url)
                    or _extract_aweme_id(video_url)
                )
                if not share_url and aweme_id:
                    share_url = f"https://www.douyin.com/video/{aweme_id}"

                plat_id = (
                    explicit_plat
                    or (
                        str(raw_it.get("platform"))
                        if str(raw_it.get("platform") or "") in _PLATFORM_MAP
                        else _infer_platform_id(
                            str(raw_it.get("platform") or "") or platform_guess or page_url or share_url or video_url,
                            fallback="douyin",
                        )
                    )
                )
                plat_lbl = _platform_label(plat_id)

                title = re.sub(r"\s+", " ", str(raw_it.get("title") or "")).strip()
                author_hint = re.sub(r"\s+", " ", str(raw_it.get("author_or_shop") or "")).strip()
                if (
                    _is_official_promo_text(title)
                    or _is_official_promo_text(page_title)
                    or "fxg.jinritemai.com/ffa/mshop/homepage" in page_url.lower()
                    or re.search(r"(obj/eden|ies-fe|ecom-fe|lottie)", video_url, re.I)
                ):
                    continue
                if _is_bad_radar_title(title):
                    if re.search(r"(核心数据|视频概览)[-_—·|\s]*抖音电商罗盘", title) and not aweme_id:
                        continue
                    title = ""
                if not title:
                    if local_vp:
                        title = Path(local_vp).stem
                    elif author_hint and not _is_bad_radar_title(author_hint):
                        suffix = aweme_id[-6:] if aweme_id else uuid.uuid4().hex[:4]
                        title = f"{author_hint} · 爆款带货视频 #{suffix}"
                    elif aweme_id:
                        title = f"{plat_lbl}爆款_{aweme_id[-6:]}"
                    elif page_title and not _is_bad_radar_title(page_title):
                        title = page_title[:80]
                    elif video_url or share_url or raw_it.get("cover_url"):
                        title = f"{plat_lbl}爆款素材_{uuid.uuid4().hex[:6]}"

                if not any((aweme_id, share_url, video_url, local_vp, title)):
                    continue

                likes = str(raw_it.get("likes") or "").strip()
                raw_price_hint = str(raw_it.get("product_price") or "").strip()
                sales_or_cost = enrich_compass_index_text(str(raw_it.get("sales_or_cost") or "").strip(), unit_price=raw_price_hint)
                metrics_text = enrich_compass_index_text(str(raw_it.get("metrics_text") or "").strip(), unit_price=raw_price_hint)
                if not metrics_text:
                    auto_m = [x for x in (sales_or_cost, f"点赞 {likes}" if likes else "") if x]
                    metrics_text = " · ".join(auto_m)

                cover_url = str(raw_it.get("cover_url") or "").strip()
                if cover_url and re.search(r"/(?:play\.png|play[-_]icon|icon[-_]play)", cover_url, re.I):
                    cover_url = ""
                if not any((video_url, aweme_id, local_vp, extract_product_id_from_any(str(raw_it.get("product_id") or ""), str(raw_it.get("product_url") or ""), share_url))):
                    has_vid_share = bool(share_url and re.search(r"(?:video/|short-video/|v\.douyin|v\.kuaishou|aweme_id=|modal_id=)", share_url, re.I))
                    if not has_vid_share and re.search(r"(?:·\s*TOP爆款短视频\s*#\d+|·\s*爆款带货视频\s*#[0-9a-fA-F]+|爆款素材_[0-9a-fA-F]{4,10}$)", title):
                        continue
                cover_path = str(raw_it.get("cover_path") or "").strip()
                author_or_shop = str(raw_it.get("author_or_shop") or "").strip()
                is_dl = bool(local_vp and Path(local_vp).is_file())

                raw_pid = extract_product_id_from_any(
                    str(raw_it.get("product_id") or ""),
                    str(raw_it.get("product_url") or ""),
                    share_url,
                )
                raw_pname = str(raw_it.get("product_name") or "").strip()
                clean_pname = extract_clean_product_title(raw_pname, title) if (raw_pname or raw_pid) else ""
                resolved_prod_url = resolve_canonical_product_url(
                    product_url=str(raw_it.get("product_url") or ""),
                    product_id=raw_pid,
                    platform=plat_id,
                    share_url=share_url,
                    aweme_id=aweme_id,
                )

                dur_val = float(raw_it.get("duration") or 0.0)
                if dur_val > 7200.0:
                    dur_val = round(dur_val / 1000.0, 1)
                if is_dl and dur_val <= 0.0:
                    try:
                        dur_val = round(float(probe_media(Path(local_vp)).get("duration") or 0.0), 1)
                    except Exception:
                        dur_val = 0.0

                normalized: dict[str, Any] = {
                    "id": str(raw_it.get("id") or f"rad_{uuid.uuid4().hex[:10]}"),
                    "platform": plat_id,
                    "platform_label": plat_lbl,
                    "title": title[:140],
                    "share_url": share_url,
                    "video_url": video_url,
                    "cover_url": cover_url,
                    "decode_key": str(raw_it.get("decode_key") or "").strip(),
                    "play_text": str(raw_it.get("play_text") or "").strip(),
                    "product_id": raw_pid,
                    "product_name": (raw_pname or clean_pname)[:100],
                    "product_price": str(raw_it.get("product_price") or "").strip()[:28],
                    "commission_rate": str(raw_it.get("commission_rate") or "").strip()[:20],
                    "product_url": resolved_prod_url,
                    "product_cover": str(raw_it.get("product_cover") or "").strip(),
                    "category": str(raw_it.get("category") or "").strip()[:28],
                    "qc_risk_tags": list(raw_it.get("qc_risk_tags") or []),
                    "metrics_text": metrics_text[:220],
                    "likes": likes,
                    "sales_or_cost": sales_or_cost,
                    "author_or_shop": author_or_shop[:60],
                    "aweme_id": aweme_id,
                    "local_video_path": local_vp,
                    "cover_path": cover_path if (cover_path and Path(cover_path).is_file()) else "",
                    "downloaded": is_dl,
                    "duration": dur_val,
                    "uncut_output_path": str(raw_it.get("uncut_output_path") or ""),
                    "created_at": str(raw_it.get("created_at") or now_iso()),
                }

                dup = _find_duplicate(normalized)
                if dup is not None:
                    for field in (
                        "share_url",
                        "video_url",
                        "cover_url",
                        "decode_key",
                        "play_text",
                        "product_id",
                        "product_name",
                        "product_price",
                        "commission_rate",
                        "product_url",
                        "product_cover",
                        "category",
                        "metrics_text",
                        "likes",
                        "sales_or_cost",
                        "author_or_shop",
                        "aweme_id",
                        "local_video_path",
                        "cover_path",
                    ):
                        if not dup.get(field) and normalized.get(field):
                            dup[field] = normalized[field]
                    if "svp.tencent-cloud.com/encfile" in str(dup.get("video_url") or "") and normalized.get("video_url"):
                        dup["video_url"] = normalized["video_url"]
                    if normalized.get("author_or_shop") and dup.get("author_or_shop") in ("", "精选带货店铺", "腾讯视频号广告主"):
                        dup["author_or_shop"] = normalized["author_or_shop"]
                    if normalized.get("title") and not _is_bad_radar_title(str(normalized["title"])):
                        if _is_bad_radar_title(str(dup.get("title") or "")) or len(str(normalized["title"])) > len(str(dup.get("title") or "")) + 3:
                            dup["title"] = normalized["title"]
                    if normalized.get("sales_or_cost") and str(normalized["sales_or_cost"]).startswith("综合得分"):
                        dup["sales_or_cost"] = normalized["sales_or_cost"]
                        dup["metrics_text"] = normalized["metrics_text"] or normalized["sales_or_cost"]
                    if float(dup.get("duration") or 0.0) <= 0.0 and float(normalized.get("duration") or 0.0) > 0.0:
                        dup["duration"] = normalized["duration"]
                    if normalized.get("qc_risk_tags") and not dup.get("qc_risk_tags"):
                        dup["qc_risk_tags"] = normalized["qc_risk_tags"]
                    if dup.get("local_video_path") and Path(dup["local_video_path"]).is_file():
                        dup["downloaded"] = True
                else:
                    existing.append(normalized)
                    added += 1

            self._save_items(existing)
            self._sync_revision += 1
            return {
                "ok": True,
                "added": added,
                "total": len(existing),
                "sync_revision": self._sync_revision,
                "items": copy.deepcopy(existing),
            }

    def ingest_external_overlay_items(
        self,
        raw_payload: dict[str, Any] | list[dict[str, Any]] | str,
        platform: str = "auto",
    ) -> dict[str, Any]:
        """Ingest items pushed from the external browser overlay or live API fetcher and broadcast `radar_sniffed`."""
        res = self.ingest_sniffed_items(raw_payload, platform=platform)
        self._overlay_last_sync_at = now_iso()
        self._overlay_synced_batches += 1
        if isinstance(raw_payload, dict) and isinstance(raw_payload.get("items"), list):
            self._overlay_last_count = len(raw_payload["items"])
        if callable(self.emit_event):
            try:
                self.emit_event(
                    {
                        "type": "radar_sniffed",
                        "data": {
                            "added": int(res.get("added") or 0),
                            "total": int(res.get("total") or 0),
                            "sync_revision": self._sync_revision,
                            "source": str(raw_payload.get("source") if isinstance(raw_payload, dict) else "external_overlay"),
                        },
                    }
                )
            except Exception:
                pass
        return res

    def import_table_or_links(
        self,
        file_path: str = "",
        raw_text: str = "",
        platform: str = "compass",
    ) -> dict[str, Any]:
        """Import viral items from multi-line links/TSV text, `.csv`/`.tsv`/`.txt`/`.json`, or stdlib-parsed `.xlsx`."""
        extracted: list[dict[str, Any]] = []
        clean_fp = str(file_path or "").strip().strip('"')

        if clean_fp:
            p = Path(clean_fp)
            if not p.is_file():
                raise FileNotFoundError(f"导入文件不存在: {clean_fp}")
            ext = p.suffix.lower()
            if ext == ".xlsx":
                rows = _parse_xlsx_rows(p)
                extracted.extend(_rows_to_raw_items(rows))
            elif ext == ".json":
                loaded = json.loads(_read_text_auto_encoding(p))
                if isinstance(loaded, dict):
                    arr = loaded.get("items") or loaded.get("data") or loaded.get("list") or [loaded]
                    if isinstance(arr, list):
                        extracted.extend(x for x in arr if isinstance(x, dict))
                elif isinstance(loaded, list):
                    extracted.extend(x for x in loaded if isinstance(x, dict))
            elif ext in (".csv", ".tsv"):
                content = _read_text_auto_encoding(p)
                first_line = next((ln for ln in content.splitlines() if ln.strip()), "")
                delim = "\t" if (ext == ".tsv" or "\t" in first_line) else (";" if ";" in first_line and "," not in first_line else ",")
                rows = [r for r in csv.reader(io.StringIO(content), delimiter=delim) if any(c.strip() for c in r)]
                tbl_items = _rows_to_raw_items(rows)
                if tbl_items:
                    extracted.extend(tbl_items)
                else:
                    extracted.extend(_parse_freeform_lines_to_items(content))
            elif ext in VIDEO_EXTS:
                extracted.append(
                    {
                        "title": p.stem,
                        "local_video_path": str(p.resolve()),
                        "downloaded": True,
                    }
                )
            else:
                content = _read_text_auto_encoding(p)
                extracted.extend(_parse_freeform_lines_to_items(content))

        if str(raw_text or "").strip():
            extracted.extend(_parse_freeform_lines_to_items(raw_text))

        target_plat = _infer_platform_id(platform, fallback="compass") if platform != "auto" else "auto"
        return self.ingest_sniffed_items(extracted, platform=target_plat)

    # -------------------- Query & Delete --------------------
    def list_items(
        self,
        platform: str = "all",
        keyword: str = "",
        category: str = "",
        sub_board: str = "",
        sort_by: str = "",
    ) -> dict[str, Any]:
        """List stored radar items filtered by platform, 18-category, sub-board, sort order, and keyword."""
        with self._lock:
            items = self._load_items()
            dirty = False
            cleaned_items: list[dict[str, Any]] = []
            by_norm_vurl: dict[str, dict[str, Any]] = {}
            seq_by_author: dict[str, int] = {}
            for it in items:
                t_cur = str(it.get("title") or "").strip()
                v_cur = str(it.get("video_url") or "").strip()
                s_cur = str(it.get("share_url") or "").strip()
                aid_cur = str(it.get("aweme_id") or "").strip()
                cov_cur = str(it.get("cover_url") or "").strip()
                lp = str(it.get("local_video_path") or "")
                actual_dl = bool(lp and Path(lp).is_file())
                is_ui_static_cov = bool(
                    re.search(
                        r"(lf\d+-fe\.ecombdstatic\.com|ecom-cdn-default|tos-cn-i-8jisjyls3a|tos-cn-i-5bio2hw93e|ecom-qualification|/static/image|/static/img|gdt_ui_proj/imghub/dist/item-top-)",
                        cov_cur,
                        re.I,
                    )
                )
                is_fxg_nav_button_title = t_cur in (
                    "去发品", "发AI视频", "发图文", "无货源铺货", "视频发布", "返回首页", "一键跟拍", "去跟拍", "立即跟拍",
                    "亮点解析", "短视频运营", "收起导航", "AI助手", "AI智能成片", "图文运营", "推荐卡运营", "豆包运营", "搜索运营",
                )
                # Drop official Douyin/Buyin/Compass promo videos, non-video activity banners, Fxg nav buttons (`去发品`/`发AI视频`/`发图文`), & streamless Creative+ sub-element fragments
                if not actual_dl and (
                    re.search(r"(抖音电商官网|抖音小店入驻|兴趣电商直播带货平台|巨量百应官网|巨量千川官网|磁力金牛官网)", t_cur, re.I)
                    or "fxg.jinritemai.com/market/tyr/activity-detail" in s_cur.lower()
                    or "gdt_ui_proj/imghub/dist/item-top-" in cov_cur
                    or (
                        not v_cur
                        and not s_cur
                        and not aid_cur
                        and (
                            "wxsnsencsvp.wxs.qq.com" in cov_cur
                            or is_fxg_nav_button_title
                            or is_ui_static_cov
                            or "运营指南" in str(it.get("product_name") or "")
                            or (
                                not str(it.get("product_name") or "").strip()
                                and not str(it.get("product_id") or "").strip()
                                and not str(it.get("sales_or_cost") or "").strip()
                                and not str(it.get("play_text") or "").strip()
                                and not str(it.get("likes") or "").strip()
                                and not str(it.get("metrics_text") or "").strip()
                                and float(it.get("duration") or 0.0) <= 0.0
                            )
                        )
                    )
                    or (
                        not aid_cur
                        and (
                            re.search(r"(核心数据|视频概览)[-_—·|\s]*(抖音电商罗盘|抖店|电商罗盘)", t_cur)
                            or re.search(r"(obj/eden|ies-fe|ecom-fe|lottie|fxg\.jinritemai\.com/ffa/mshop/homepage)", v_cur, re.I)
                        )
                    )
                ):
                    dirty = True
                    continue
                # Auto-strip static UI icons / shop qualification avatars on items that DO have a real video stream so `/api/cover.jpg` extracts the true 1st video frame
                if is_ui_static_cov:
                    it["cover_url"] = ""
                    cov_cur = ""
                    cp_old_static = str(it.get("cover_path") or "")
                    if cp_old_static and Path(cp_old_static).is_file():
                        try:
                            Path(cp_old_static).unlink(missing_ok=True)
                        except OSError:
                            pass
                    it["cover_path"] = ""
                    dirty = True
                if is_fxg_nav_button_title and (v_cur or s_cur or aid_cur):
                    it["title"] = "抖店短视频运营 · 带货灵感视频"
                    t_cur = it["title"]
                    dirty = True
                # Auto-decode Tencent SVP encrypted HLS wrapper URLs into direct unencrypted MP4 streams BEFORE dedup check
                if "svp.tencent-cloud.com/encfile" in v_cur:
                    dec_v = decode_tencent_svp_url(v_cur)
                    if dec_v != v_cur:
                        it["video_url"] = dec_v
                        v_cur = dec_v
                        dirty = True
                # Auto-strip Tencent Creative+ transparent watermark PNG (`8uRFjYyt`) or encrypted thumb (`wxsnsencsvp`)
                if "8uRFjYyt" in str(it.get("cover_url") or "") or "wxsnsencsvp.wxs.qq.com" in str(it.get("cover_url") or ""):
                    it["cover_url"] = ""
                    cp_old = str(it.get("cover_path") or "")
                    if cp_old and Path(cp_old).is_file() and "8uRFjYyt" in cov_cur:
                        try:
                            Path(cp_old).unlink(missing_ok=True)
                        except OSError:
                            pass
                        it["cover_path"] = ""
                    dirty = True
                if "8uRFjYyt" in str(it.get("product_cover") or "") or "wxsnsencsvp.wxs.qq.com" in str(it.get("product_cover") or ""):
                    it["product_cover"] = ""
                    dirty = True
                # Merge duplicate records sharing the exact same normalized video_url (e.g. `腾讯妙思灵感-营销创意洞察` stub + real caption card)
                norm_v = _normalize_url_for_dedup(v_cur) if v_cur else ""
                if norm_v and norm_v in by_norm_vurl:
                    keeper = by_norm_vurl[norm_v]
                    k_bad = bool(re.search(r"(腾讯妙思灵感|营销创意洞察)", str(keeper.get("title") or "")))
                    c_bad = bool(re.search(r"(腾讯妙思灵感|营销创意洞察)", t_cur))
                    if t_cur and not c_bad and (k_bad or len(t_cur) > len(str(keeper.get("title") or ""))):
                        keeper["title"] = t_cur
                    for mf in ("product_name", "product_id", "product_price", "product_url", "product_cover", "local_video_path", "cover_path", "cover_url", "sales_or_cost", "metrics_text"):
                        if not keeper.get(mf) and it.get(mf):
                            keeper[mf] = it[mf]
                    if it.get("author_or_shop") and keeper.get("author_or_shop") in ("", "精选带货店铺", "腾讯视频号广告主"):
                        keeper["author_or_shop"] = it["author_or_shop"]
                    if float(keeper.get("duration") or 0.0) <= 0.0 and float(it.get("duration") or 0.0) > 0.0:
                        keeper["duration"] = it["duration"]
                    if keeper.get("local_video_path") and Path(str(keeper["local_video_path"])).is_file():
                        keeper["downloaded"] = True
                    dirty = True
                    continue
                if norm_v:
                    by_norm_vurl[norm_v] = it
                # Auto-heal existing `+17` / `达人榜单-抖音电商罗盘` / `腾讯妙思灵感-营销创意洞察` stub titles
                if (
                    re.match(r"^\+\s*\d+\s*$", t_cur)
                    or re.search(r"(达人榜单|视频达人榜|短视频榜单|内容榜单)[-_—·|\s]*(抖音电商罗盘|抖店|电商罗盘)", t_cur)
                    or re.search(r"(腾讯妙思灵感|营销创意洞察)", t_cur)
                ):
                    pn_hint = str(it.get("product_name") or "").strip()
                    au_clean = str(it.get("author_or_shop") or "").strip()
                    if pn_hint and not re.search(r"(腾讯妙思灵感|营销创意洞察)", pn_hint):
                        it["title"] = pn_hint
                    else:
                        if not au_clean or au_clean in ("精选带货店铺", "腾讯视频号广告主"):
                            au_clean = "视频号优选" if str(it.get("platform") or "") == "wechat_channels" else str(it.get("platform_label") or "电商罗盘")
                        seq_by_author[au_clean] = seq_by_author.get(au_clean, 0) + 1
                        it["title"] = f"{au_clean} · 跑量创意视频 #{seq_by_author[au_clean]}"
                    dirty = True
                pn_cur = str(it.get("product_name") or "").strip()
                if re.match(r"^\+\s*\d+\s*$", pn_cur) or re.search(r"(核心数据|达人榜单|视频达人榜)[-_—·|\s]*抖音电商罗盘", pn_cur) or re.search(r"(腾讯妙思灵感|营销创意洞察)", pn_cur):
                    it["product_name"] = ""
                    dirty = True
                m_txt_cur = str(it.get("metrics_text") or "")
                if "观看次数 观看次数" in m_txt_cur or "用户支付金额 用户支付金额" in m_txt_cur:
                    it["metrics_text"] = ""
                    if str(it.get("sales_or_cost") or "") == "用户支付金额 用户支付金额":
                        it["sales_or_cost"] = ""
                    dirty = True
                file_missing = bool(lp and not actual_dl)
                if bool(it.get("downloaded")) != actual_dl:
                    it["downloaded"] = actual_dl
                    dirty = True
                if bool(it.get("local_file_missing")) != file_missing:
                    it["local_file_missing"] = file_missing
                    dirty = True
                if str(it.get("share_url") or "") == "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION":
                    it["share_url"] = ""
                    dirty = True
                # Auto-heal legacy WeChat Channels / Kuaishou product URLs (and route WeChat `mmecimage.cn` pure merchandise cards to `热推商品榜`)
                cur_plat = str(it.get("platform") or "").lower()
                cur_pu = str(it.get("product_url") or "")
                if cur_plat == "wechat_channels" and not v_cur and "mmecimage.cn" in str(it.get("cover_url") or "") and cur_pu != "https://ad.qq.com/cm/optimization/recommend":
                    it["product_url"] = "https://ad.qq.com/cm/optimization/recommend"
                    dirty = True
                elif cur_plat in ("wechat_channels", "kuaishou_jinniu") and any(
                    d in cur_pu.lower() for d in ("haohuo.jinritemai.com", "douyin.com", "iesdouyin.com")
                ):
                    it["product_url"] = resolve_canonical_product_url(
                        product_url="",
                        product_id=str(it.get("product_id") or ""),
                        platform=cur_plat,
                        share_url=str(it.get("share_url") or ""),
                        aweme_id=aid_cur,
                    )
                    dirty = True
                # Auto-heal accidental millisecond durations or backfill missing duration from local downloaded MP4
                cur_dur = float(it.get("duration") or 0.0)
                if cur_dur > 7200.0:
                    it["duration"] = round(cur_dur / 1000.0, 1)
                    dirty = True
                elif actual_dl and cur_dur <= 0.0:
                    try:
                        p_dur = round(float(probe_media(Path(lp)).get("duration") or 0.0), 1)
                        if p_dur > 0:
                            it["duration"] = p_dur
                            dirty = True
                    except Exception:
                        pass
                # Auto-backfill cost metric on Kuaishou Jinniu / Qianchuan cards where title starts with 花费/消耗
                if not str(it.get("sales_or_cost") or "").strip():
                    t_raw = str(it.get("title") or "").strip()
                    m_cost = re.match(r"^(花费|消耗)[:：\s]*([¥￥]?\s*[\d,.]+\s*[万wWkK元+]*)", t_raw)
                    if m_cost:
                        cost_piece = f"{m_cost.group(1)} {m_cost.group(2).strip()}"
                        it["sales_or_cost"] = cost_piece
                        if not str(it.get("metrics_text") or "").strip():
                            au_raw = str(it.get("author_or_shop") or "").strip()
                            it["metrics_text"] = f"{cost_piece} · {au_raw}" if "同行" in au_raw else cost_piece
                        dirty = True
                cleaned_items.append(it)
            if dirty:
                items = cleaned_items
                self._save_items(items)
            snapshot = copy.deepcopy(cleaned_items)

        plat_filter = str(platform or "all").strip().lower()
        if plat_filter not in ("", "all", "auto"):
            snapshot = [it for it in snapshot if str(it.get("platform") or "").lower() == plat_filter]

        cat_filter = str(category or "").strip()
        if cat_filter and cat_filter.lower() not in ("全部", "all", "auto"):
            c_low = cat_filter.lower()
            snapshot = [
                it
                for it in snapshot
                if c_low in str(it.get("category") or "").lower()
                or (
                    not str(it.get("category") or "").strip()
                    and c_low in (str(it.get("product_name") or "") + " " + str(it.get("title") or "")).lower()
                )
            ]

        kw = str(keyword or "").strip().lower()
        kw_fallback_all = False
        if kw:
            kw_matched = [
                it
                for it in snapshot
                if kw in str(it.get("title") or "").lower()
                or kw in str(it.get("product_name") or "").lower()
                or kw in str(it.get("author_or_shop") or "").lower()
                or kw in str(it.get("metrics_text") or "").lower()
                or kw in str(it.get("platform_label") or "").lower()
                or kw in str(it.get("aweme_id") or "").lower()
                or kw in str(it.get("share_url") or "").lower()
                or kw in str(it.get("search_keyword") or "").lower()
            ]
            if kw_matched:
                snapshot = kw_matched
            elif snapshot and all(
                bool(re.match(r"^(花费|消耗|GMV|销售额|超\d)", str(x.get("title") or "").strip(), re.I))
                for x in snapshot
            ):
                kw_fallback_all = True
            else:
                snapshot = kw_matched

        def _parse_cn_num(txt: str) -> float:
            s = str(txt or "").replace(",", "")
            nums: list[float] = []
            for m_n in re.finditer(r"(\d+(?:\.\d+)?)\s*([万wWkK亿]?)", s):
                val = float(m_n.group(1))
                unit = m_n.group(2)
                if unit in ("万", "w", "W"):
                    val *= 10000.0
                elif unit in ("k", "K"):
                    val *= 1000.0
                elif unit == "亿":
                    val *= 100000000.0
                nums.append(val)
            return sum(nums) / len(nums) if nums else 0.0

        sort_key = str(sort_by or "").strip().lower()
        if sort_key in ("sales", "gmv", "cost", "sales_desc"):
            snapshot.sort(key=lambda x: _parse_cn_num(str(x.get("sales_or_cost") or x.get("metrics_text") or "")), reverse=True)
        elif sort_key in ("plays", "play", "views"):
            snapshot.sort(key=lambda x: _parse_cn_num(str(x.get("play_text") or x.get("metrics_text") or "")), reverse=True)
        elif sort_key in ("likes", "like"):
            snapshot.sort(key=lambda x: _parse_cn_num(str(x.get("likes") or "")), reverse=True)

        b_prefs = self.get_browser_preferences()
        return {
            "ok": True,
            "total": len(snapshot),
            "platforms": copy.deepcopy(self.RADAR_PLATFORMS),
            "categories": list(RADAR_CATEGORIES),
            "items": snapshot,
            "local_browser": b_prefs["active_browser"],
            "browser_prefs": b_prefs,
            "dedicated_cdp_url": b_prefs["active_browser"].get("cdp_url") or DEFAULT_DEDICATED_CDP_URL,
            "proxy_info": detect_system_proxy_info(),
        }

    def update_item_duration(self, item_id: str, duration: float, *, allow_shrink: bool = False) -> dict[str, Any]:
        """Persist backfilled exact video duration (in seconds) onto a stored radar item."""
        tid = str(item_id or "").strip()
        dur = round(float(duration or 0.0), 1)
        if dur > 7200.0:
            dur = round(dur / 1000.0, 1)
        if not tid or dur <= 0.0:
            return {"ok": False, "updated": False}
        with self._lock:
            items = self._load_items()
            for it in items:
                if str(it.get("id") or "") == tid:
                    prev_dur = float(it.get("duration") or 0.0)
                    if prev_dur > dur + 1.0 and not allow_shrink:
                        return {"ok": True, "updated": False, "item_id": tid, "duration": prev_dur}
                    if abs(prev_dur - dur) >= 0.2:
                        it["duration"] = dur
                        self._save_items(items)
                    return {"ok": True, "updated": True, "item_id": tid, "duration": dur}
        return {"ok": False, "updated": False}

    def delete_items(
        self,
        item_ids: list[str] | None = None,
        clear_all: bool = False,
    ) -> dict[str, Any]:
        """Delete specified radar items or clear all radar records."""
        with self._lock:
            current = self._load_items()
            if clear_all:
                deleted = len(current)
                remaining: list[dict[str, Any]] = []
            else:
                target_set = {str(x).strip() for x in (item_ids or []) if str(x).strip()}
                remaining = [it for it in current if str(it.get("id") or "") not in target_set]
                deleted = len(current) - len(remaining)
            self._save_items(remaining)
            return {
                "ok": True,
                "deleted": deleted,
                "total": len(remaining),
                "items": copy.deepcopy(remaining),
            }

    # -------------------- Watermark-Free Batch Downloader --------------------
    def _download_stream_to_file(
        self,
        url: str,
        dest_path: Path,
        on_bytes: Callable[[int, int], None] | None = None,
    ) -> Path:
        raw_url = decode_tencent_svp_url(str(url or "").strip())
        candidates = [raw_url]
        if "/playwm/" in raw_url:
            candidates.insert(0, raw_url.replace("/playwm/", "/play/"))

        last_err: Exception | None = None
        for cand_url in candidates:
            if _is_local_host(cand_url):
                bypass_choices: tuple[bool, ...] = (True,)
            elif _is_domestic_cn_url(cand_url) or any(
                d in cand_url.lower() for d in ("gdtimg.com", "tencent-cloud.com", "qq.com", "kwimgs.com", "kwaicdn.com", "douyinvod.com")
            ):
                bypass_choices = (True, False)
            else:
                bypass_choices = (False, True)
            ref_hdr = _referer_for_stream_url(cand_url)
            for bypass_p in bypass_choices:
                for ua in (_DESKTOP_UA, _MOBILE_UA):
                    sess = _make_http_session(bypass_proxy=bypass_p)
                    tmp_part = dest_path.with_name(f".{dest_path.name}.{uuid.uuid4().hex[:8]}.part")
                    try:
                        headers = {
                            "User-Agent": ua,
                            "Referer": ref_hdr,
                            "Accept": "*/*",
                        }
                        conn_to = 4.5 if bypass_p else 8.0
                        with sess.get(cand_url, headers=headers, stream=True, timeout=(conn_to, 90.0), allow_redirects=True) as resp:
                            resp.raise_for_status()
                            ctype = str(resp.headers.get("Content-Type") or "").lower()
                            if "text/html" in ctype:
                                raise ValueError(f"直链已过期或返回网页内容 ({ctype})")
                            expected_total = 0
                            try:
                                expected_total = max(0, int(resp.headers.get("Content-Length") or 0))
                            except (TypeError, ValueError):
                                expected_total = 0
                            dest_path.parent.mkdir(parents=True, exist_ok=True)
                            total_bytes = 0
                            last_report_ts = 0.0
                            if on_bytes is not None:
                                on_bytes(0, expected_total)
                            with open(tmp_part, "wb") as fh:
                                for chunk in resp.iter_content(chunk_size=128 * 1024):
                                    if chunk:
                                        fh.write(chunk)
                                        total_bytes += len(chunk)
                                        if on_bytes is not None:
                                            now_t = time.monotonic()
                                            if now_t - last_report_ts >= 0.22:
                                                last_report_ts = now_t
                                                on_bytes(total_bytes, expected_total)
                            if total_bytes < 1024:
                                raise ValueError(f"下载文件体积异常过小 ({total_bytes} bytes)")
                            if on_bytes is not None:
                                on_bytes(total_bytes, max(expected_total, total_bytes))
                            os.replace(str(tmp_part), str(dest_path))
                            return dest_path
                    except Exception as exc:
                        tmp_part.unlink(missing_ok=True)
                        if "手动取消" in str(exc):
                            raise
                        last_err = exc
                    finally:
                        sess.close()
        raise RuntimeError(f"视频流下载失败: {last_err}")

    def _call_link_resolver(self, url: str, dest_dir: Path) -> dict[str, Any]:
        if self.link_resolver is None:
            raise RuntimeError("未配置链接解析器（请在内置登录浏览器播放嗅探直链，或传入 link_resolver）")
        try:
            sig = inspect.signature(self.link_resolver)
            params = sig.parameters
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            kwargs: dict[str, Any] = {}
            if "download" in params or has_var_kw:
                kwargs["download"] = True
            if "save_dir" in params or has_var_kw:
                kwargs["save_dir"] = dest_dir
            elif "out_dir" in params:
                kwargs["out_dir"] = dest_dir
            res = self.link_resolver(url, **kwargs)
        except TypeError:
            res = self.link_resolver(url, download=True, save_dir=dest_dir)
        if not isinstance(res, dict):
            raise RuntimeError("link_resolver 返回格式无效")
        if res.get("ok") is False and res.get("error"):
            raise RuntimeError(str(res["error"]))
        return res

    @staticmethod
    def build_row_stream_probe_js(title: str, cover_url: str = "", mode: str = "start") -> str:
        """Build JS to kick off (`start`) or poll (`poll`) on-demand play-stream extraction for an encrypted-ID Compass/Buyin row."""
        if mode == "poll":
            return "JSON.stringify(window.__GUASHOP_LIVE_STREAM_RESULT__ || { done: false, url: '' })"
        clean_probe_title = re.sub(r"^亮点解析[:：\s]*", "", str(title or "").strip()).strip()
        t_needle = json.dumps(clean_probe_title[:16], ensure_ascii=False)
        cov_path = ""
        if cover_url:
            try:
                cov_path = urllib.parse.urlparse(cover_url).path.rsplit("/", 1)[-1][:28]
            except Exception:
                cov_path = ""
        c_needle = json.dumps(cov_path, ensure_ascii=False)
        return f"""(() => {{
          window.__GUASHOP_LIVE_STREAM_RESULT__ = {{ done: false, url: "" }};
          (async () => {{
            const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
            const tNeedle = {t_needle};
            const cNeedle = {c_needle};
            const isStream = (u) => {{
              const low = String(u || "").toLowerCase();
              if (!low.startsWith("http")) return false;
              if (/(obj\\/eden|ies-fe|ecom-fe|lottie|homepage|official)/.test(low)) return false;
              const p0 = low.split("?")[0];
              return p0.endsWith(".mp4") || p0.endsWith(".m4v") || /(douyinvod|bytevcloudcdn|zjcdn\\.com\\/video|tos-cn-v-|ecombdvideo|v26-web|v3-web|v9-web|v11-|\\/aweme\\/v1\\/play|mime_type=video_mp4|kwimgs\\.com|kwaicdn\\.com)/.test(low);
            }};
            const scanBucketsForTitle = () => {{
              const pools = [...(window.__GUASHOP_RANK_BUCKETS__ || []), ...(window.__GUASHOP_API_BUCKETS__ || [])];
              let latestAny = "";
              for (let i = pools.length - 1; i >= 0; i--) {{
                const s = JSON.stringify((pools[i] && pools[i].data) || "");
                const urls = s.match(/https?:\\\\?\\/\\\\?\\/[^"'\\s<>]+/g) || [];
                for (const rawU of urls) {{
                  const cleanU = rawU.replace(/\\\\u002F/gi, "/").replace(/\\\\\\//g, "/");
                  if (isStream(cleanU)) {{
                    if (!latestAny) latestAny = cleanU;
                    if (tNeedle && s.includes(tNeedle.slice(0, 8))) return cleanU;
                  }}
                }}
              }}
              return "";
            }};
            const cachedHit = scanBucketsForTitle();
            if (cachedHit) {{
              window.__GUASHOP_LIVE_STREAM_RESULT__ = {{ done: true, url: cachedHit }};
              return;
            }}
            const rows = Array.from(document.querySelectorAll('tbody tr, [class*="auxo-table-tr"], [class*="arco-table-tr"], [class*="semi-table-row"], [class*="video-card"], [class*="videoCard"], [class*="VideoCard"], [class*="shortVideo"], [class*="short-video"], [class*="inspirationCard"], [class*="caseCard"], [class*="creative-card"], [class*="rank-item"], div'));
            let targetRow = null;
            for (const r of rows) {{
              if (r.tagName === "DIV" && (r.children ? r.children.length : 0) > 16) continue;
              const txt = String(r.textContent || "");
              if (txt.length > 900) continue;
              if (tNeedle && tNeedle.length >= 4 && txt.includes(tNeedle.slice(0, 10))) {{ targetRow = r; break; }}
              if (cNeedle && cNeedle.length >= 8 && String(r.innerHTML || "").includes(cNeedle)) {{ targetRow = r; break; }}
            }}
            if (!targetRow) {{
              window.__GUASHOP_LIVE_STREAM_RESULT__ = {{ done: true, url: "" }};
              return;
            }}
            const preVideos = new Set(Array.from(document.querySelectorAll("video")).map((v) => String(v.currentSrc || v.src || "")).filter(Boolean));
            const beforePerf = (typeof performance !== "undefined" && performance.getEntriesByType) ? performance.getEntriesByType("resource").length : 0;
            const beforeApi = (window.__GUASHOP_API_BUCKETS__ || []).length;
            const clickEl = targetRow.querySelector('[class*="play"], [class*="video"], [class*="cover"], [class*="thumb"], img') || targetRow.children[1] || targetRow;
            if (clickEl && typeof clickEl.click === "function") clickEl.click();
            let found = "";
            for (let step = 0; step < 9 && !found; step++) {{
              await sleep(165);
              const rowV = targetRow.querySelector ? targetRow.querySelector("video") : null;
              if (rowV && isStream(rowV.currentSrc || rowV.src || "")) {{
                found = String(rowV.currentSrc || rowV.src || "");
                break;
              }}
              for (const v of Array.from(document.querySelectorAll("video"))) {{
                const vs = String(v.currentSrc || v.src || "");
                if (isStream(vs) && !preVideos.has(vs)) {{ found = vs; break; }}
              }}
              if (!found && Array.isArray(window.__GUASHOP_API_BUCKETS__) && window.__GUASHOP_API_BUCKETS__.length > beforeApi) {{
                for (let bi = window.__GUASHOP_API_BUCKETS__.length - 1; bi >= beforeApi; bi--) {{
                  const bs = JSON.stringify((window.__GUASHOP_API_BUCKETS__[bi] && window.__GUASHOP_API_BUCKETS__[bi].data) || "");
                  const bUrls = bs.match(/https?:\\\\?\\/\\\\?\\/[^"'\\s<>]+/g) || [];
                  for (const bu of bUrls) {{
                    const cu = bu.replace(/\\\\u002F/gi, "/").replace(/\\\\\\//g, "/");
                    if (isStream(cu)) {{ found = cu; break; }}
                  }}
                  if (found) break;
                }}
              }}
              if (!found && typeof performance !== "undefined" && performance.getEntriesByType) {{
                const entries = performance.getEntriesByType("resource").slice(beforePerf);
                for (const e of entries) {{
                  if (e && isStream(e.name)) {{ found = String(e.name); break; }}
                }}
              }}
            }}
            const closeBtn = document.querySelector('[class*="modal-close"], [class*="drawer-close"], [class*="auxo-modal-close"], [class*="auxo-drawer-close"], [aria-label="Close"], [aria-label="关闭"]');
            if (closeBtn && typeof closeBtn.click === "function") closeBtn.click();
            document.dispatchEvent(new KeyboardEvent("keydown", {{ key: "Escape", keyCode: 27, bubbles: true }}));
            window.__GUASHOP_LIVE_STREAM_RESULT__ = {{ done: true, url: found }};
          }})().catch(() => {{ window.__GUASHOP_LIVE_STREAM_RESULT__ = {{ done: true, url: "" }}; }});
          return "started";
        }})()"""

    def resolve_item_stream_live(self, item: dict[str, Any], builtin_controller: Any = None) -> str:
        """Resolve direct MP4 stream for a streamless Compass/Buyin/Chanmama ranking row via open Built-in or CDP tab (serialized & human-paced)."""
        if not isinstance(item, dict):
            return ""
        title = str(item.get("title") or "").strip()
        cover_u = str(item.get("cover_url") or "").strip()
        plat_id = str(item.get("platform") or "compass").strip() or "compass"
        item_id = str(item.get("id") or "").strip()
        if not title and not cover_u:
            return ""

        with self._live_probe_lock:
            gap = time.time() - self._last_live_probe_ts
            if gap < 0.70:
                time.sleep(0.70 - gap)
            self._last_live_probe_ts = time.time()
            return self._resolve_item_stream_live_locked(item_id=item_id, plat_id=plat_id, title=title, cover_u=cover_u, builtin_controller=builtin_controller)

    def _resolve_item_stream_live_locked(
        self,
        *,
        item_id: str,
        plat_id: str,
        title: str,
        cover_u: str,
        builtin_controller: Any = None,
    ) -> str:
        found_url = ""
        ctrl = builtin_controller or (self._builtin_controller_getter() if callable(self._builtin_controller_getter) else None)
        if ctrl is not None and threading.current_thread() is not threading.main_thread():
            try:
                st = ctrl("radar_browser_status", {})
                tabs = st.get("tabs") if isinstance(st, dict) else []
                has_tab = any(isinstance(t, dict) and t.get("platform_id") == plat_id and t.get("loaded") for t in (tabs or []))
                if has_tab:
                    ctrl(
                        "radar_browser_eval",
                        {"platform_id": plat_id, "js_code": self.build_row_stream_probe_js(title, cover_u, mode="start")},
                    )
                    poll_js = self.build_row_stream_probe_js(title, cover_u, mode="poll")
                    for _ in range(9):
                        time.sleep(0.20)
                        ev_res = ctrl("radar_browser_eval", {"platform_id": plat_id, "js_code": poll_js})
                        raw_r = ev_res.get("result") if isinstance(ev_res, dict) else ""
                        if isinstance(raw_r, str) and raw_r.startswith("{"):
                            parsed_r = json.loads(raw_r)
                            if parsed_r.get("url"):
                                found_url = str(parsed_r["url"]).strip()
                                break
                            if parsed_r.get("done"):
                                break
            except Exception:
                found_url = ""

        if not found_url:
            doms = _PLATFORM_DOMAINS.get(plat_id) or ("compass.jinritemai.com", "jinritemai.com")
            for port in (19223, 19225, 19222, 19226, 9222):
                probe = self.probe_local_cdp(f"http://127.0.0.1:{port}")
                if not probe.get("connected") or not probe.get("tabs"):
                    continue
                tab = _pick_best_platform_tab(probe["tabs"], tuple(doms))
                if not tab or not tab.get("ws_url"):
                    continue
                try:
                    _cdp_runtime_evaluate(tab["ws_url"], self.build_row_stream_probe_js(title, cover_u, mode="start"), timeout=4.0)
                    poll_js = self.build_row_stream_probe_js(title, cover_u, mode="poll")
                    for _ in range(9):
                        time.sleep(0.20)
                        raw_p = _cdp_runtime_evaluate(tab["ws_url"], poll_js, timeout=3.0)
                        if isinstance(raw_p, str) and raw_p.startswith("{"):
                            pr = json.loads(raw_p)
                            if pr.get("url"):
                                found_url = str(pr["url"]).strip()
                                break
                            if pr.get("done"):
                                break
                    if found_url:
                        break
                except Exception:
                    continue

        if found_url.startswith(("http://", "https://")) and item_id:
            with self._lock:
                items = self._load_items()
                for rec in items:
                    if str(rec.get("id") or "") == item_id:
                        rec["video_url"] = found_url
                        rec["updated_at"] = now_iso()
                        self._save_items(items)
                        break
        return found_url

    _HD_PROBE_PORT = 19226
    _HD_PROBE_LOCK = threading.Lock()

    def resolve_douyin_hd_stream(self, aweme_id: str, timeout: float = 16.0) -> dict[str, Any]:
        """Open the public `www.douyin.com/video/<id>` page in a throw-away app-owned headless Edge/Chrome (fresh temp
        profile, dedicated port, never the user's own browser) and read the MAIN player's own stream URL (the page's own
        playback, no signing/forging). If a verification challenge is visible we stop immediately (never bypass)."""
        aid = str(aweme_id or "").strip()
        if not re.fullmatch(r"\d{15,22}", aid):
            return {"ok": False, "error": "无效作品 ID"}
        memo: dict[str, tuple[float, dict[str, Any]]] = getattr(self, "_hd_stream_memo", None) or {}
        self._hd_stream_memo = memo
        cached_pair = memo.get(aid)
        if cached_pair and (time.monotonic() - cached_pair[0]) < 180.0:
            return dict(cached_pair[1])
        # Headless Chrome is served a blank Douyin page; headless Edge renders normally. Use Edge only — we do NOT spoof
        # the user-agent to dodge the site's headless detection.
        b_info = find_local_chromium_browser("edge", "")
        if not b_info.get("found") or str(b_info.get("kind") or b_info.get("id") or "") != "edge":
            return {"ok": False, "error": "1080P 高清解析需要本机安装 Microsoft Edge（无界面 Chrome 会被抖音返回空白页）"}
        with self._HD_PROBE_LOCK:
            tmp_root = (self.store.root / "browser_profiles").resolve()
            tmp_root.mkdir(parents=True, exist_ok=True)
            prof = Path(tempfile.mkdtemp(prefix="hd_probe_", dir=str(tmp_root)))
            cdp_url = f"http://127.0.0.1:{self._HD_PROBE_PORT}"
            popen_kw: dict[str, Any] = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "stdin": subprocess.DEVNULL,
            }
            if os.name == "nt":
                popen_kw["creationflags"] = CREATE_NO_WINDOW
            proc = subprocess.Popen(
                [
                    b_info["exe"],
                    f"--remote-debugging-port={self._HD_PROBE_PORT}",
                    f"--user-data-dir={prof}",
                    "--headless=new",
                    "--mute-audio",
                    "--no-first-run",
                    "--disable-gpu",
                    "--window-size=1280,900",
                    f"https://www.douyin.com/video/{aid}",
                ],
                **popen_kw,
            )
            try:
                ws_u = ""
                for _ in range(40):
                    time.sleep(0.3)
                    tabs = self.probe_local_cdp(cdp_url=cdp_url).get("tabs") or []
                    hit = [t for t in tabs if "douyin.com" in str(t.get("url") or "") and t.get("ws_url")]
                    if hit:
                        ws_u = str(hit[0]["ws_url"])
                        break
                if not ws_u:
                    return {"ok": False, "error": "高清解析浏览器未能打开作品页"}
                probe_js = r"""JSON.stringify((() => {
                  const vis = (el) => el && el.offsetWidth > 40 && el.offsetHeight > 40;
                  const cap = Array.from(document.querySelectorAll('[id*="captcha"], [class*="captcha"], iframe[src*="verify"], iframe[src*="captcha"]')).some(vis);
                  const vids = Array.from(document.querySelectorAll("video")).filter((v) => /^https?:/.test(String(v.currentSrc || v.src || "")) && v.videoHeight > 0);
                  vids.sort((a, b) => (b.offsetWidth * b.offsetHeight) - (a.offsetWidth * a.offsetHeight));
                  const v = vids[0];
                  return { href: location.href, captcha: cap, src: v ? String(v.currentSrc || v.src) : "",
                           w: v ? v.videoWidth : 0, h: v ? v.videoHeight : 0, dur: v && isFinite(v.duration) ? v.duration : 0 };
                })())"""
                deadline = time.monotonic() + max(6.0, float(timeout))
                last: dict[str, Any] = {}
                # Do NOT attach a CDP debugger WebSocket while Douyin's SSR + xgplayer hydrates (~6.5s).
                time.sleep(6.8)
                while time.monotonic() < deadline + 6.8:
                    time.sleep(1.1)
                    try:
                        last = json.loads(_cdp_runtime_evaluate(ws_u, probe_js, timeout=4.0) or "{}")
                    except Exception:
                        continue
                    if last.get("captcha"):
                        return {"ok": False, "error": "抖音弹出人机验证，已停止（不做绕过）", "captcha": True}
                    cur_href = str(last.get("href") or "")
                    if cur_href.startswith("http") and aid not in cur_href:
                        return {"ok": False, "error": f"作品页被跳转：{cur_href[:80]}"}
                    if last.get("src") and float(last.get("dur") or 0) > 0:
                        hit_res = {
                            "ok": True,
                            "url": str(last["src"]),
                            "width": int(last.get("w") or 0),
                            "height": int(last.get("h") or 0),
                            "duration": float(last.get("dur") or 0),
                        }
                        memo[aid] = (time.monotonic(), dict(hit_res))
                        return hit_res
                return {"ok": False, "error": "作品页播放器未在时限内给出视频流", "last": last}
            finally:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                for _ in range(6):
                    shutil.rmtree(prof, ignore_errors=True)
                    if not prof.exists():
                        break
                    time.sleep(0.5)

    def _download_single_item(
        self,
        item: dict[str, Any],
        dest_dir: Path,
        thumb_dir: Path,
        explicit_out_dir: bool,
        on_byte_progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, Any]:
        item_id = str(item.get("id") or "")
        stem = _safe_filename_stem(f"{item.get('title') or 'video'}_{item.get('aweme_id') or item_id[-6:]}")
        target_mp4 = dest_dir / f"{stem}.mp4"
        final_mp4: Path | None = None

        existing_lp = str(item.get("local_video_path") or "").strip()
        if existing_lp and Path(existing_lp).is_file():
            src_p = Path(existing_lp).resolve()
            if src_p.parent != dest_dir:
                dest_copy = dest_dir / (src_p.name if src_p.suffix.lower() in VIDEO_EXTS else f"{stem}.mp4")
                if dest_copy.resolve() != src_p:
                    shutil.copy2(src_p, dest_copy)
                final_mp4 = dest_copy.resolve()
            else:
                final_mp4 = src_p
            if on_byte_progress is not None:
                sz = final_mp4.stat().st_size
                on_byte_progress(sz, sz)

        video_url = str(item.get("video_url") or "").strip()
        share_url = str(item.get("share_url") or "").strip()

        # Check if video_url is actually a local path or file:// URI
        if final_mp4 is None and video_url:
            if video_url.lower().startswith("file://"):
                fp = Path(urllib.request.url2pathname(urllib.parse.urlparse(video_url).path))
                if fp.is_file():
                    if explicit_out_dir and fp.resolve().parent != dest_dir:
                        shutil.copy2(fp, target_mp4)
                        final_mp4 = target_mp4.resolve()
                    else:
                        final_mp4 = fp.resolve()
            elif not video_url.lower().startswith(("http://", "https://")) and Path(video_url).is_file():
                fp = Path(video_url).resolve()
                if explicit_out_dir and fp.parent != dest_dir:
                    shutil.copy2(fp, target_mp4)
                    final_mp4 = target_mp4.resolve()
                else:
                    final_mp4 = fp

        # Direct CDN / .mp4 download (with automatic WeChat Channels ISAAC-64 header decryption when decode_key present)
        # Douyin-ecosystem rows (Compass / Qianchuan / Buyin / Fxg / Chanmama) usually only expose the web player's adaptive
        # 720p stream. Prefer the public work page's main-player stream (1080P when the work has it) before anything else.
        direct_err: Exception | None = None
        dec_key = str(item.get("decode_key") or "").strip()
        hd_aid = str(item.get("aweme_id") or "").strip()
        hd_platform = str(item.get("platform") or "").lower()
        if (
            final_mp4 is None
            and not dec_key
            and re.fullmatch(r"\d{15,22}", hd_aid)
            and (hd_platform in ("compass", "qianchuan", "buyin", "douyin", "chanmama", "fxg", "") or "douyin.com" in share_url)
            and not getattr(self, "_disable_hd_probe", False)
            and os.environ.get("GUASHOP_DISABLE_HD_PROBE") != "1"
        ):
            try:
                hd = self.resolve_douyin_hd_stream(hd_aid)
                if hd.get("ok") and min(int(hd.get("width") or 0), int(hd.get("height") or 0)) >= 720:
                    dl_path = self._download_stream_to_file(str(hd["url"]), target_mp4, on_bytes=on_byte_progress)
                    hd_info = probe_media(dl_path)
                    if min(int(hd_info.get("width") or 0), int(hd_info.get("height") or 0)) > 0:
                        final_mp4 = dl_path.resolve()
                        item["video_url"] = str(hd["url"])
                        video_url = str(hd["url"])
                elif not hd.get("ok"):
                    item["hd_probe_note"] = f"高清档未取到：{hd.get('error') or ''}"[:160]
            except Exception as hd_exc:
                item["hd_probe_note"] = f"高清档解析失败，回退原链接：{hd_exc}"[:160]
                target_mp4.unlink(missing_ok=True)

        if final_mp4 is None and video_url and _is_direct_media_url(video_url):
            try:
                dl_path = self._download_stream_to_file(video_url, target_mp4, on_bytes=on_byte_progress)
                if dec_key:
                    from .uncut_fission_engine import decrypt_wechat_channels_file

                    decrypt_wechat_channels_file(dl_path, dl_path, decode_key=dec_key)
                probe_media(dl_path)
                final_mp4 = dl_path.resolve()
            except Exception as exc:
                direct_err = exc
                target_mp4.unlink(missing_ok=True)
                if not share_url and self.link_resolver is None:
                    raise

        # Delegate to link_resolver (or live browser tab row-stream extractor for encrypted-ID / ad-only Compass & Qianchuan rows) if needed
        if final_mp4 is None:
            resolve_target = share_url or video_url
            tried_live_stream = False
            if not resolve_target:
                tried_live_stream = True
                live_stream = self.resolve_item_stream_live(item)
                if live_stream:
                    item["video_url"] = live_stream
                    video_url = live_stream
                    if _is_direct_media_url(live_stream):
                        dl_path = self._download_stream_to_file(live_stream, target_mp4, on_bytes=on_byte_progress)
                        probe_media(dl_path)
                        final_mp4 = dl_path.resolve()
                    else:
                        resolve_target = live_stream
            if final_mp4 is None:
                if not resolve_target:
                    raise ValueError("该条目缺少可下载的视频直链（请保持电商罗盘/百应榜单页面在线后再点下载或播放）")
                if self.link_resolver is None and direct_err is not None:
                    raise direct_err
                resolved: dict[str, Any] = {}
                resolver_err: Exception | None = None
                try:
                    resolved = self._call_link_resolver(resolve_target, dest_dir) or {}
                except Exception as r_exc:
                    resolver_err = r_exc
                for pk in ("local_video_path", "local_path", "video_path", "saved_path", "file_path", "path"):
                    cand_p = str(resolved.get(pk) or "").strip()
                    if cand_p and Path(cand_p).is_file():
                        rp = Path(cand_p).resolve()
                        if explicit_out_dir and rp.parent != dest_dir:
                            shutil.copy2(rp, target_mp4)
                            final_mp4 = target_mp4.resolve()
                        else:
                            final_mp4 = rp
                        break
                if final_mp4 is None:
                    stream_u = str(
                        resolved.get("video_url")
                        or resolved.get("play_url")
                        or resolved.get("download_url")
                        or resolved.get("nwm_video_url")
                        or ""
                    ).strip()
                    if not stream_u and not tried_live_stream:
                        tried_live_stream = True
                        live_stream = self.resolve_item_stream_live(item)
                        if live_stream and _is_direct_media_url(live_stream):
                            item["video_url"] = live_stream
                            stream_u = live_stream
                    if not stream_u:
                        if resolver_err is not None:
                            raise resolver_err
                        raise RuntimeError("链接解析器未返回本地视频文件或有效无水印直链")
                    dl_path = self._download_stream_to_file(stream_u, target_mp4, on_bytes=on_byte_progress)
                    final_mp4 = dl_path.resolve()

                for meta_src, meta_dst in (
                    ("title", "title"),
                    ("cover_url", "cover_url"),
                    ("author_or_shop", "author_or_shop"),
                    ("author", "author_or_shop"),
                    ("aweme_id", "aweme_id"),
                ):
                    if resolved.get(meta_src) and not item.get(meta_dst):
                        item[meta_dst] = str(resolved[meta_src]).strip()

        info = probe_media(final_mp4)
        dur = float(info.get("duration") or 0.0)
        thumb_path = thumb_dir / f"{item_id}.jpg"
        cover_str = ""
        try:
            cover_str = extract_thumbnail(final_mp4, thumb_path, at_sec=min(0.5, max(0.0, dur * 0.15)))
        except Exception:
            cover_str = str(item.get("cover_path") or "")

        dl_w = int(info.get("width") or 0)
        dl_h = int(info.get("height") or 0)
        short_side = min(dl_w, dl_h) if dl_w and dl_h else 0
        quality_label = ""
        if 0 < short_side < 1080:
            # Honest flag: this is a platform-transcoded low-gear PLAY stream, not the 1080p master (never the creator's raw upload)
            quality_label = f"低清播放流 {dl_w}×{dl_h}·非1080P"
        return {
            "id": item_id,
            "local_video_path": str(final_mp4),
            "cover_path": cover_str,
            "downloaded": True,
            "local_file_missing": False,
            "duration": dur,
            "width": dl_w,
            "height": dl_h,
            "quality_label": quality_label,
            "title": item.get("title", ""),
            "cover_url": item.get("cover_url", ""),
            "author_or_shop": item.get("author_or_shop", ""),
            "aweme_id": item.get("aweme_id", ""),
        }

    def download_items(
        self,
        item_ids: list[str],
        out_dir: str | Path | None = None,
        max_workers: int = 3,
        on_progress: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Concurrently download watermark-free videos, emit live byte progress, and save into `成品导出/选品榜无水印原片`."""
        explicit_out = out_dir is not None and str(out_dir).strip() != ""
        dest_dir = Path(out_dir).resolve() if explicit_out else (OUTPUTS / "选品榜无水印原片").resolve()
        dest_dir.mkdir(parents=True, exist_ok=True)
        thumb_dir = (self.store.root / "downloads" / "radar_covers").resolve()
        thumb_dir.mkdir(parents=True, exist_ok=True)

        req_ids = [str(x).strip() for x in (item_ids or []) if str(x).strip()]
        if not req_ids:
            return {"ok": True, "downloaded_count": 0, "succeeded": 0, "failed": [], "items": [], "outputs": [], "out_dir": str(dest_dir)}

        with self._lock:
            stored = self._load_items()
            by_id = {str(it.get("id") or ""): copy.deepcopy(it) for it in stored}

        targets: list[dict[str, Any]] = []
        failed: list[dict[str, str]] = []
        for iid in req_ids:
            if iid in by_id:
                targets.append(by_id[iid])
            else:
                failed.append({"id": iid, "error": f"未找到条目: {iid}"})

        updates: dict[str, dict[str, Any]] = {}
        total = len(targets)
        workers = max(1, min(8, int(max_workers or 3)))
        _emit_progress(on_progress, 8, f"正在直连高速下载 {total} 条无水印原片…", 0, total)

        if total > 0:
            done_cnt = 0
            prog_lock = threading.Lock()
            item_ratios: dict[str, float] = {str(t.get("id") or ""): 0.0 for t in targets}

            def _make_byte_cb(tid_cb: str, title_cb: str) -> Callable[[int, int], None]:
                short_t = (title_cb or "无水印视频")[:18]

                def _cb(got_b: int, exp_b: int) -> None:
                    if exp_b > 0:
                        ratio = min(0.98, max(0.0, float(got_b) / float(exp_b)))
                        mb_txt = f"{got_b / 1048576.0:.1f} / {exp_b / 1048576.0:.1f} MB"
                    else:
                        # Unknown Content-Length (chunked stream): smooth asymptotic progress up to 90%
                        ratio = min(0.90, float(got_b) / float(got_b + 8 * 1048576))
                        mb_txt = f"已接收 {got_b / 1048576.0:.1f} MB"
                    with prog_lock:
                        item_ratios[tid_cb] = max(item_ratios.get(tid_cb, 0.0), ratio)
                        avg_ratio = sum(item_ratios.values()) / max(1, total)
                        cur_done = done_cnt
                    live_pct = 8 + int(round(86.0 * avg_ratio))
                    _emit_progress(
                        on_progress,
                        live_pct,
                        f"正在高速下载《{short_t}》 {mb_txt} ({cur_done}/{total})",
                        cur_done,
                        total,
                    )

                return _cb

            with ThreadPoolExecutor(max_workers=min(workers, total), thread_name_prefix="radar-dl") as pool:
                fut_map = {
                    pool.submit(
                        self._download_single_item,
                        copy.deepcopy(t),
                        dest_dir,
                        thumb_dir,
                        explicit_out,
                        _make_byte_cb(str(t.get("id") or ""), str(t.get("title") or "")),
                    ): t
                    for t in targets
                }
                for fut in as_completed(fut_map):
                    t_item = fut_map[fut]
                    tid = str(t_item.get("id") or "")
                    try:
                        updates[tid] = fut.result()
                    except Exception as exc:
                        if "手动取消" in str(exc):
                            raise
                        failed.append({"id": tid, "title": str(t_item.get("title") or ""), "error": str(exc)})
                    with prog_lock:
                        done_cnt += 1
                        item_ratios[tid] = 1.0
                        avg_ratio = sum(item_ratios.values()) / max(1, total)
                        cur_done = done_cnt
                    pct = max(12, 8 + int(round(88.0 * avg_ratio)))
                    _emit_progress(on_progress, pct, f"已完成下载 ({cur_done}/{total})…", cur_done, total)

        if len(updates) == 0 and failed:
            first_err = str(failed[0].get("error") or "该条目缺少有效视频流")
            raise RuntimeError(f"无水印下载失败：{first_err}")

        result_items: list[dict[str, Any]] = []
        with self._lock:
            current = self._load_items()
            cur_map = {str(it.get("id") or ""): it for it in current}
            for tid, patch in updates.items():
                if tid in cur_map:
                    cur_map[tid].update(patch)
                    cur_map[tid]["updated_at"] = now_iso()
            self._save_items(current)
            if updates:
                self._sync_revision += 1
            for iid in req_ids:
                if iid in cur_map:
                    result_items.append(copy.deepcopy(cur_map[iid]))

        if updates and callable(self.emit_event):
            try:
                self.emit_event({"type": "radar_items_updated", "data": {"total": len(current), "sync_revision": self._sync_revision}})
            except Exception:
                pass

        out_paths = [str(u.get("local_video_path") or "") for u in updates.values() if u.get("local_video_path")]
        _emit_progress(on_progress, 100, f"下载完成（成功 {len(updates)} 条，已存入「成品目录/选品榜无水印原片」）", len(updates), total)
        return {
            "ok": True,
            "downloaded_count": len(updates),
            "succeeded": len(updates),
            "failed": failed,
            "items": result_items,
            "outputs": out_paths,
            "out_dir": str(dest_dir),
            "output_dir": str(dest_dir),
        }

    def verify_or_mark_local_file(self, item_id: str = "", fallback_path: str = "") -> dict[str, Any]:
        """Check if a downloaded item's local video file still exists; if deleted/moved, mark `local_file_missing=True` immediately."""
        clean_id = str(item_id or "").strip()
        target_p = ""
        found_in_store = False
        changed = False
        total_cnt = 0

        with self._lock:
            items = self._load_items()
            total_cnt = len(items)
            for rec in items:
                if clean_id and str(rec.get("id") or "") == clean_id:
                    found_in_store = True
                    cand_u = str(rec.get("uncut_output_path") or "").strip()
                    cand_l = str(rec.get("local_video_path") or "").strip()
                    if cand_l and Path(cand_l).is_file():
                        target_p = str(Path(cand_l).resolve())
                        if not rec.get("downloaded") or rec.get("local_file_missing"):
                            rec["downloaded"] = True
                            rec["local_file_missing"] = False
                            changed = True
                    elif cand_u and Path(cand_u).is_file():
                        target_p = str(Path(cand_u).resolve())
                    else:
                        expected = cand_l or cand_u or str(fallback_path or "").strip()
                        if rec.get("downloaded") or not rec.get("local_file_missing"):
                            rec["downloaded"] = False
                            rec["local_file_missing"] = True
                            if expected and not rec.get("local_video_path"):
                                rec["local_video_path"] = expected
                            changed = True
                        if changed:
                            self._save_items(items)
                            self._sync_revision += 1
                        break
            if changed and target_p:
                self._save_items(items)
                self._sync_revision += 1

        if not found_in_store and fallback_path:
            fp_obj = Path(str(fallback_path).strip())
            if fp_obj.is_file():
                target_p = str(fp_obj.resolve())

        if changed and callable(self.emit_event):
            try:
                self.emit_event({"type": "radar_items_updated", "data": {"total": total_cnt, "sync_revision": self._sync_revision}})
            except Exception:
                pass

        if target_p and Path(target_p).is_file():
            return {"ok": True, "exists": True, "missing": False, "path": target_p, "item_id": clean_id}
        return {
            "ok": True,
            "exists": False,
            "missing": True,
            "path": "",
            "item_id": clean_id,
            "message": "本地源文件不存在或已被移走，请点击重新下载",
        }

    # -------------------- One-Click & Batch 「一刀不剪」 Engine --------------------
    def _process_single_uncut(
        self,
        *,
        idx: int,
        src_path: Path,
        out_path: Path,
        item_id: str,
        title: str,
        mode: str,
        floating_watermark: str,
        ffmpeg_exe: str,
    ) -> dict[str, Any]:
        src_resolved = src_path.resolve(strict=True)
        source_md5 = _compute_file_md5(src_resolved)
        info = probe_media(src_resolved)
        has_audio = bool(info.get("has_audio"))
        src_w = max(2, int(info.get("width") or 1080))
        is_hdr = bool(info.get("is_hdr"))

        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out_path.with_name(f".{out_path.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")
        nonce = uuid.uuid4().hex[:16]
        fresh_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        wm_png: Path | None = None

        try:
            if mode == "lossless_scrub":
                cmd = [
                    ffmpeg_exe,
                    "-hide_banner",
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(src_resolved),
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a?",
                    "-c",
                    "copy",
                    "-map_metadata",
                    "-1",
                    "-map_metadata:s:v",
                    "-1",
                    "-map_metadata:s:a",
                    "-1",
                    "-map_chapters",
                    "-1",
                    "-fflags",
                    "+bitexact",
                    "-movflags",
                    "+faststart",
                    "-metadata",
                    f"comment={nonce}",
                    "-metadata",
                    f"creation_time={fresh_ts}",
                    str(tmp_out),
                ]
                proc = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=180.0,
                    creationflags=CREATE_NO_WINDOW,
                )
                if proc.returncode != 0:
                    err_txt = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
                    raise RuntimeError(f"无损洗码失败 (exit={proc.returncode}): {err_txt[:300]}")
            elif mode == "anti_dup_light":
                v_chain_parts: list[str] = []
                if is_hdr:
                    v_chain_parts.append(f"{SAFE_HDR_TONEMAP_PREFIX}format=yuv420p")
                v_chain_parts.extend(
                    [
                        "setpts=PTS/1.02",
                        "scale=trunc(iw*1.018/2)*2:trunc(ih*1.018/2)*2:flags=bicubic",
                        "crop=trunc(iw/1.018/2)*2:trunc(ih/1.018/2)*2",
                        "eq=contrast=1.015:saturation=1.018:brightness=0.004",
                    ]
                )
                base_vf = ",".join(v_chain_parts)
                wm_text = str(floating_watermark or "").strip()

                if wm_text:
                    fd, wm_raw = tempfile.mkstemp(prefix=".radar-wm-", suffix=".png", dir=str(out_path.parent))
                    os.close(fd)
                    wm_png = Path(wm_raw)
                    _render_watermark_png(wm_text, wm_png, src_w)
                    fc = (
                        f"[0:v]{base_vf}[vb];"
                        "[vb][1:v]overlay=x='W-w-32-10*sin(t*0.42)':y='H*0.13+8*cos(t*0.33)':format=auto,"
                        "format=yuv420p[vout]"
                    )
                else:
                    fc = ""

                enc_attempts = [
                    video_encode_args(prefer_gpu=True, quality_enhance=True),
                    video_encode_args(prefer_gpu=False, quality_enhance=True),
                ]
                encoded_ok = False
                last_enc_err: Exception | None = None
                for enc_flags in enc_attempts:
                    args: list[str | Path] = ["-y", "-i", str(src_resolved)]
                    if wm_png is not None:
                        args.extend(["-i", str(wm_png), "-filter_complex", fc, "-map", "[vout]"])
                    else:
                        args.extend(["-vf", f"{base_vf},format=yuv420p", "-map", "0:v:0"])

                    if has_audio:
                        args.extend(["-map", "0:a:0", "-af", "atempo=1.02", "-c:a", "aac", "-b:a", "160k", "-ar", "44100"])
                    else:
                        args.append("-an")

                    args.extend(
                        [
                            *enc_flags,
                            *SDR_COLOR_TAGS,
                            "-map_metadata",
                            "-1",
                            "-map_metadata:s:v",
                            "-1",
                            "-map_metadata:s:a",
                            "-1",
                            "-map_chapters",
                            "-1",
                            "-fflags",
                            "+bitexact",
                            "-movflags",
                            "+faststart",
                            "-metadata",
                            f"comment={nonce}",
                            str(tmp_out),
                        ]
                    )
                    try:
                        run_ffmpeg(args, timeout=600.0, check=True, executable=ffmpeg_exe)
                        encoded_ok = True
                        break
                    except Exception as exc:
                        last_enc_err = exc
                        tmp_out.unlink(missing_ok=True)
                if not encoded_ok:
                    raise RuntimeError(f"轻度抗查重转码失败: {last_enc_err}")
            else:
                raise ValueError(f"不支持的一刀不剪模式: {mode}")

            if not tmp_out.is_file() or tmp_out.stat().st_size < 256:
                raise RuntimeError("导出成片为空或写入不完整")

            os.replace(str(tmp_out), str(out_path))
            output_md5 = _compute_file_md5(out_path)
            out_info = probe_media(out_path)
            return {
                "index": idx,
                "item_id": item_id,
                "title": title,
                "mode": mode,
                "source_path": str(src_resolved),
                "output_path": str(out_path.resolve()),
                "path": str(out_path.resolve()),
                "source_md5": source_md5,
                "output_md5": output_md5,
                "hash_changed": source_md5 != output_md5,
                "duration": float(out_info.get("duration") or 0.0),
                "size_bytes": int(out_path.stat().st_size),
            }
        finally:
            tmp_out.unlink(missing_ok=True)
            if wm_png is not None:
                wm_png.unlink(missing_ok=True)

    def run_uncut_batch(
        self,
        item_ids: list[str] | None = None,
        video_paths: list[str] | None = None,
        mode: str = "lossless_scrub",
        floating_watermark: str = "",
        out_dir: str | Path | None = None,
        prefix: str = "一刀不剪",
        max_workers: int = 3,
        on_progress: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Run zero-cut ('一刀不剪') batch scrubbing (`lossless_scrub` or `anti_dup_light`) with MD5 verification."""
        clean_mode = str(mode or "lossless_scrub").strip()
        if clean_mode not in ("lossless_scrub", "anti_dup_light"):
            raise ValueError(f"不支持的一刀不剪处理模式: {clean_mode}（仅支持 lossless_scrub / anti_dup_light）")

        dest_dir = Path(out_dir).resolve() if (out_dir and str(out_dir).strip()) else (OUTPUTS / "成片导出").resolve()
        dest_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg_exe = find_ffmpeg()

        req_ids = [str(x).strip() for x in (item_ids or []) if str(x).strip()]
        req_paths = [str(x).strip() for x in (video_paths or []) if str(x).strip()]
        failed: list[dict[str, str]] = []

        # Auto-download any requested radar items that haven't been downloaded yet
        if req_ids:
            with self._lock:
                stored_map = {str(it.get("id") or ""): it for it in self._load_items()}
            need_dl = [
                iid
                for iid in req_ids
                if iid in stored_map
                and (not stored_map[iid].get("local_video_path") or not Path(str(stored_map[iid]["local_video_path"])).is_file())
            ]
            if need_dl:
                dl_res = self.download_items(need_dl, max_workers=max_workers, on_progress=on_progress)
                for f_entry in dl_res.get("failed") or []:
                    failed.append(dict(f_entry))

        with self._lock:
            current_items = self._load_items()
            by_id = {str(it.get("id") or ""): it for it in current_items}
            by_norm_path = {
                os.path.normcase(str(Path(it["local_video_path"]).resolve())): str(it.get("id") or "")
                for it in current_items
                if it.get("local_video_path") and Path(str(it["local_video_path"])).exists()
            }

        failed_ids = {f.get("id", "") for f in failed}
        jobs: list[dict[str, Any]] = []
        seen_sources: set[str] = set()

        for iid in req_ids:
            if iid in failed_ids:
                continue
            rec = by_id.get(iid)
            if not rec:
                failed.append({"id": iid, "error": f"未找到条目: {iid}"})
                continue
            lp = str(rec.get("local_video_path") or "").strip()
            if not lp or not Path(lp).is_file():
                failed.append({"id": iid, "title": str(rec.get("title") or ""), "error": "本地原片不存在或下载未完成"})
                continue
            rp = Path(lp).resolve()
            key = f"id:{iid}"
            if key not in seen_sources:
                seen_sources.add(key)
                jobs.append({"item_id": iid, "src": rp, "title": str(rec.get("title") or rp.stem)})

        for raw_vp in req_paths:
            vp = Path(raw_vp.strip('"'))
            if not vp.is_file():
                failed.append({"path": raw_vp, "error": f"视频文件不存在: {raw_vp}"})
                continue
            rp = vp.resolve()
            matched_id = by_norm_path.get(os.path.normcase(str(rp)), "")
            key = f"id:{matched_id}" if matched_id else f"path:{os.path.normcase(str(rp))}"
            if key not in seen_sources:
                seen_sources.add(key)
                jobs.append({"item_id": matched_id, "src": rp, "title": rp.stem})

        total_requested = len(jobs) + len(failed)
        if not jobs:
            return {
                "ok": len(failed) == 0,
                "mode": clean_mode,
                "total": total_requested,
                "succeeded": 0,
                "failed": failed,
                "outputs": [],
                "out_dir": str(dest_dir),
            }

        safe_pref = _safe_filename_stem(prefix or "一刀不剪", default="一刀不剪", max_len=24)
        used_names: set[str] = set()
        for seq_idx, jb in enumerate(jobs, start=1):
            stem_part = _safe_filename_stem(jb["title"], default=f"video_{seq_idx:02d}", max_len=36)
            cand_name = f"{safe_pref}_{seq_idx:02d}_{stem_part}.mp4"
            if cand_name.lower() in used_names:
                cand_name = f"{safe_pref}_{seq_idx:02d}_{stem_part}_{uuid.uuid4().hex[:4]}.mp4"
            used_names.add(cand_name.lower())
            jb["idx"] = seq_idx
            jb["out_path"] = dest_dir / cand_name

        workers = max(1, min(8, int(max_workers or 3)))
        outputs: list[dict[str, Any]] = []
        done_cnt = 0
        _emit_progress(on_progress, 8, f"开始一刀不剪批量处理（共 {len(jobs)} 条，模式：{clean_mode}）…", 0, len(jobs))

        with ThreadPoolExecutor(max_workers=min(workers, len(jobs)), thread_name_prefix="radar-uncut") as pool:
            fut_map = {
                pool.submit(
                    self._process_single_uncut,
                    idx=jb["idx"],
                    src_path=jb["src"],
                    out_path=jb["out_path"],
                    item_id=jb["item_id"],
                    title=jb["title"],
                    mode=clean_mode,
                    floating_watermark=floating_watermark,
                    ffmpeg_exe=ffmpeg_exe,
                ): jb
                for jb in jobs
            }
            for fut in as_completed(fut_map):
                jb = fut_map[fut]
                done_cnt += 1
                try:
                    outputs.append(fut.result())
                except Exception as exc:
                    failed.append(
                        {
                            "id": jb["item_id"],
                            "path": str(jb["src"]),
                            "title": jb["title"],
                            "error": str(exc),
                        }
                    )
                pct = 10 + int(round(88 * done_cnt / max(1, len(jobs))))
                _emit_progress(on_progress, pct, f"一刀不剪处理中 ({done_cnt}/{len(jobs)})…", done_cnt, len(jobs))

        outputs.sort(key=lambda x: int(x.get("index") or 0))

        # Persist uncut_output_path & MD5 hashes onto matching radar-items
        out_by_item = {o["item_id"]: o for o in outputs if o.get("item_id")}
        if out_by_item:
            with self._lock:
                stored_list = self._load_items()
                for rec in stored_list:
                    rid = str(rec.get("id") or "")
                    if rid in out_by_item:
                        res_o = out_by_item[rid]
                        rec["uncut_output_path"] = res_o["output_path"]
                        rec["source_md5"] = res_o["source_md5"]
                        rec["output_md5"] = res_o["output_md5"]
                        rec["updated_at"] = now_iso()
                self._save_items(stored_list)

        _emit_progress(on_progress, 100, f"一刀不剪导出完成（成功 {len(outputs)} 条）", len(outputs), len(jobs))
        return {
            "ok": True,
            "mode": clean_mode,
            "total": total_requested,
            "succeeded": len(outputs),
            "failed": failed,
            "outputs": outputs,
            "output_paths": [o["output_path"] for o in outputs],
            "out_dir": str(dest_dir),
        }

    # -------------------- Shunbao-Style Product Grouping, Account Sessions & Category Query --------------------
    RADAR_CATEGORIES = RADAR_CATEGORIES

    def build_product_groups(self, items: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """Group ranking videos into Shunbao-style Left-Product / Right-Videos master-detail rows."""
        src_items = items if items is not None else self._load_items()
        groups: dict[str, dict[str, Any]] = {}
        for it in src_items:
            p_id = str(it.get("product_id") or "").strip()
            p_name = str(it.get("product_name") or "").strip()
            shop = str(it.get("author_or_shop") or "").strip()
            title = str(it.get("title") or "").strip()
            if not p_name:
                # Derive clean product/topic group from shop or title prefix when platform is video-centric
                clean_t = re.sub(r"#[^\s#]+", "", title).strip()
                p_name = clean_t[:28] if clean_t else (shop or "精选爆款单品")
            g_key = f"pid:{p_id}" if p_id else f"pname:{p_name[:22]}|{it.get('platform', '')}"
            if g_key not in groups:
                groups[g_key] = {
                    "key": g_key,
                    "product_id": p_id,
                    "name": p_name,
                    "price": str(it.get("product_price") or "").strip(),
                    "cover": str(it.get("product_cover") or it.get("cover_path") or it.get("cover_url") or ""),
                    "shop_name": shop or str(it.get("platform_label") or ""),
                    "platform": str(it.get("platform") or "compass"),
                    "platform_label": str(it.get("platform_label") or ""),
                    "category": str(it.get("category") or ""),
                    "sales_text": str(it.get("sales_or_cost") or it.get("metrics_text") or "--"),
                    "video_count": 0,
                    "video_ids": [],
                }
            grp = groups[g_key]
            grp["video_count"] += 1
            grp["video_ids"].append(str(it.get("id") or ""))
            if not grp["cover"] and (it.get("cover_path") or it.get("cover_url")):
                grp["cover"] = str(it.get("cover_path") or it.get("cover_url") or "")
            if (not grp["sales_text"] or grp["sales_text"] == "--") and it.get("sales_or_cost"):
                grp["sales_text"] = str(it["sales_or_cost"])
        ranked = sorted(groups.values(), key=lambda g: (-int(g["video_count"]), g["name"]))
        for idx, g in enumerate(ranked, start=1):
            g["rank"] = idx
        return ranked

    def _detect_persistent_cookie_online_map(
        self,
        preferred_browser: str,
        cdp_tabs: list[dict[str, Any]] | None = None,
    ) -> dict[str, bool]:
        """Check live CDP cookies or persistent Chromium SQLite `Cookies` DB (read-only lock-free) for valid platform auth cookies."""
        now_ts = time.time()
        cache_box = getattr(self, "_cookie_online_cache", None)
        pref_key = str(preferred_browser or "builtin").lower()
        if isinstance(cache_box, dict) and cache_box.get("pref") == pref_key and (now_ts - float(cache_box.get("ts") or 0.0)) < 5.0:
            return dict(cache_box.get("map") or {})

        host_cookies: dict[str, set[str]] = {}

        def _record_cookie(host: str, name: str, expires_unix: float) -> None:
            if not host or not name:
                return
            if expires_unix > 1000 and expires_unix < now_ts:
                return
            h_low = host.lower().strip()
            host_cookies.setdefault(h_low, set()).add(name)

        # 1. If CDP is live on Edge/Chrome, query live in-memory + persistent cookies via CDP
        if pref_key != "builtin" and cdp_tabs:
            ws_tab = next((t for t in cdp_tabs if t.get("ws_url")), None)
            if ws_tab:
                try:
                    c_res = _cdp_command(ws_tab["ws_url"], "Storage.getCookies", {}, timeout=1.6)
                    for ck in (c_res or {}).get("cookies") or []:
                        exp = float(ck.get("expires") or 0.0)
                        _record_cookie(str(ck.get("domain") or ""), str(ck.get("name") or ""), exp if exp > 0 else 0.0)
                except Exception:
                    pass

        # 2. Also read persistent SQLite Cookies file (`immutable=1` avoids Windows file-lock conflicts)
        data_root = self.store.root
        profile_candidates: list[Path] = []
        if pref_key == "builtin":
            profile_candidates = [
                data_root / "radar_browser_profile" / "Cookies",
                data_root / "radar_browser_profile" / "Default" / "Network" / "Cookies",
            ]
        elif pref_key == "chrome":
            profile_candidates = [
                data_root / "chrome_radar_profile" / "Default" / "Network" / "Cookies",
                data_root / "chrome_radar_profile" / "Cookies",
            ]
        else:
            profile_candidates = [
                data_root / "edge_radar_profile" / "Default" / "Network" / "Cookies",
                data_root / "edge_radar_profile" / "Cookies",
            ]

        for db_p in profile_candidates:
            if not db_p.is_file():
                continue
            try:
                import sqlite3

                uri = f"file:{db_p.resolve().as_posix()}?mode=ro&immutable=1"
                con = sqlite3.connect(uri, uri=True, timeout=0.8)
                try:
                    rows = con.execute(
                        "SELECT host_key, name, expires_utc FROM cookies WHERE (value != '' OR length(encrypted_value) > 0)"
                    ).fetchall()
                finally:
                    con.close()
                for h_k, c_name, exp_utc in rows:
                    exp_u = 0.0
                    if exp_utc and int(exp_utc) > 0:
                        # Chromium epoch: microseconds since 1601-01-01 UTC
                        exp_u = (float(exp_utc) / 1_000_000.0) - 11644473600.0
                    _record_cookie(str(h_k or ""), str(c_name or ""), exp_u)
                break
            except Exception:
                continue

        def _names_for(substrs: tuple[str, ...]) -> set[str]:
            merged: set[str] = set()
            for h_k, n_set in host_cookies.items():
                if any(s in h_k for s in substrs):
                    merged |= n_set
            return merged

        def _has_host(substr: str) -> bool:
            return any(substr in h_k for h_k in host_cookies)

        jrt_sso = bool(_names_for(("jinritemai.com",)) & {"sessionid", "sessionid_ss", "sid_guard", "sid_tt", "passport_auth_status", "sid_ucp_v1"})
        online_map: dict[str, bool] = {
            "qianchuan": bool(
                (_names_for(("qianchuan.jinritemai.com", "oceanengine.com")) & {"sessionid", "sessionid_ss", "sid_guard", "cc_sid", "qianchuan_token", "passport_auth_status"})
                or (jrt_sso and _has_host("qianchuan.jinritemai.com"))
            ),
            "compass": bool(
                (_names_for(("compass.jinritemai.com",)) & {"LUOPAN_DT", "COMPASS_LUOPAN_DT", "ucas_c0_compass", "ecom_us_lt_compass", "sessionid", "sid_guard"})
                or (_names_for(("jinritemai.com",)) & {"COMPASS_LUOPAN_DT"})
                or (jrt_sso and (_has_host("compass.jinritemai.com") or _has_host("fxg.jinritemai.com") or _has_host("doudian-sso.jinritemai.com")))
            ),
            "buyin": bool(
                (_names_for(("buyin.jinritemai.com", "buyin-daren-sso.jinritemai.com")) & {"BUYIN_SASID", "SASID", "ucas_c0_buyin", "ecom_us_lt_buyin", "passport_auth_status_daren", "sessionid", "sid_guard"})
                or (_names_for(("jinritemai.com",)) & {"BUYIN_SASID"})
                or (jrt_sso and _has_host("buyin.jinritemai.com"))
            ),
            "kuaishou_jinniu": bool(
                _names_for(("kuaishou.com",)) & {"kuaishou.ad.esp_st", "passToken", "bUserId", "userId", "kGateway-identity", "kuaishou.server.web_st", "kuaishou.live.bfb1s", "kuaishou.shop.b_st"}
            ),
            "wechat_channels": bool(
                (_names_for(("admuse.qq.com", "ad.qq.com", "e.qq.com", "qq.com")) & {"admuse_token", "creative_center_token", "media_ticket", "qm_check", "ad_session", "gdt_token", "p_skey", "skey"})
                or (_names_for(("store.weixin.qq.com", "channels.weixin.qq.com", "weixin.qq.com")) & {"biz_token", "user_token", "wxuin", "sessionid"})
            ),
            "chanmama": bool(
                _names_for(("chanmama.com",)) & {"CMM_A_C_ID", "LOGIN-TOKEN-FORSNS", "Authorization", "cmm_token", "cmm-token"}
            ),
            "douyin": bool(
                _names_for(("douyin.com",)) & {"sessionid", "sessionid_ss", "sid_guard", "sid_tt", "uid_tt", "LOGIN_STATUS"}
            ),
            "ali_1688": bool(
                _names_for(("1688.com", "taobao.com")) & {"_nk_", "tracknick", "lgc", "unb", "cookie17", "munb"}
            ),
        }
        self._cookie_online_cache = {"pref": pref_key, "ts": now_ts, "map": online_map}
        return dict(online_map)

    def get_account_sessions(self, builtin_status: dict[str, Any] | None = None) -> dict[str, Any]:
        """Inspect live persistent login sessions across Built-in Multi-Tab Browser, Persistent Auth Cookies, and System Edge/Chrome CDP."""
        prefs = self.get_browser_preferences()
        pref_b = str(prefs.get("preferred_browser") or "builtin").lower()
        active_b = prefs.get("active_browser") or {}
        cdp_url = str(active_b.get("cdp_url") or f"http://127.0.0.1:{BROWSER_CDP_PORTS['edge']}")
        # Always include open embedded/dedicated Edge & Chrome CDP ports (19223 Compass / 19225 Buyin / 19222 Chrome)
        cdp_tabs: list[dict[str, Any]] = []
        seen_ws: set[str] = set()
        any_cdp_connected = False
        scan_ports = list(dict.fromkeys([*BROWSER_CDP_PORTS.values()]))
        for sp in scan_ports:
            pr = self.probe_local_cdp(cdp_url=f"http://127.0.0.1:{sp}")
            if pr.get("connected"):
                any_cdp_connected = True
            for t_it in (pr.get("tabs") or []):
                w_u = str(t_it.get("ws_url") or "")
                if w_u and w_u not in seen_ws:
                    seen_ws.add(w_u)
                    cdp_tabs.append(t_it)
        builtin_tabs = (builtin_status or {}).get("tabs") or []
        cookie_online = self._detect_persistent_cookie_online_map(pref_b, cdp_tabs)
        live_bi_cookies = (builtin_status or {}).get("cookie_online_map")
        if isinstance(live_bi_cookies, dict):
            for k_ck, v_ck in live_bi_cookies.items():
                if v_ck:
                    cookie_online[str(k_ck)] = True

        sessions: list[dict[str, Any]] = []
        for plat in RADAR_PLATFORMS:
            pid = plat["id"]
            doms = _PLATFORM_DOMAINS.get(pid) or ()
            sys_hit = _pick_best_platform_tab(cdp_tabs, doms)
            bi_hit = next((t for t in builtin_tabs if t.get("platform_id") == pid and t.get("loaded")), None)

            logged_in = False
            need_relogin = False
            active_url = ""
            via = ""
            if sys_hit and not _is_login_or_sso_tab_url(sys_hit.get("url", "")):
                logged_in = True
                active_url = str(sys_hit.get("url") or "")
                via = str(active_b.get("name") or "本机专窗")
            elif bi_hit and bi_hit.get("logged_in"):
                logged_in = True
                active_url = str(bi_hit.get("url") or "")
                via = "内置常驻标签"
            elif sys_hit and _is_login_or_sso_tab_url(sys_hit.get("url", "")):
                need_relogin = True
                active_url = str(sys_hit.get("url") or "")
                via = f"{active_b.get('name') or '本机专窗'} (需重新登录)"
            elif bi_hit and not bi_hit.get("logged_in"):
                need_relogin = True
                active_url = str(bi_hit.get("url") or "")
                via = "内置标签 (需重新登录)"
            elif cookie_online.get(pid):
                logged_in = True
                via = "持久化Cookie在线"

            sessions.append(
                {
                    "platform_id": pid,
                    "name": plat["name"],
                    "short": plat["short"],
                    "url": plat["url"],
                    "rank_url": plat.get("rank_url") or plat["url"],
                    "sub_boards": plat.get("sub_boards") or [],
                    "online": logged_in,
                    "need_relogin": need_relogin,
                    "tab_open": bool(sys_hit or bi_hit),
                    "active_url": active_url,
                    "via": via or "未登录",
                }
            )
        return {
            "ok": True,
            "preferred_browser": prefs.get("preferred_browser", "builtin"),
            "active_browser": active_b,
            "available_browsers": prefs.get("browsers", []),
            "cdp_connected": bool(any_cdp_connected),
            "cdp_url": cdp_url,
            "sessions": sessions,
            "cookie_online_map": cookie_online,
            "categories": RADAR_CATEGORIES,
        }

    def query_platform_ranking(
        self,
        platform: str = "buyin",
        sub_board: str = "",
        category: str = "全部",
        sort_by: str = "",
        keyword: str = "",
        explicit_subboard: bool = False,
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Select category / sub-board / keyword inside the active persistent tab (without hitting /login) and pull full video list."""
        pid = str(platform or "buyin").strip()
        if pid not in _PLATFORM_MAP:
            pid = "buyin"
        plat_rec = _PLATFORM_MAP[pid]
        sub_list = plat_rec.get("sub_boards") or []
        sub_rec = next((s for s in sub_list if s["id"] == sub_board), sub_list[0] if sub_list else None)
        target_rank_url = str((sub_rec or {}).get("url") or plat_rec.get("rank_url") or plat_rec["url"])
        cat_clean = str(category or "").strip()
        if cat_clean == "全部":
            cat_clean = ""
        kw_clean = str(keyword or "").strip()
        sort_clean = str(sort_by or "").strip()

        filter_driver_js = f"""(async () => {{
          const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
          const cat = {json.dumps(cat_clean, ensure_ascii=False)};
          const kw = {json.dumps(kw_clean, ensure_ascii=False)};
          const sortTxt = {json.dumps(sort_clean, ensure_ascii=False)};
          const subLabel = {json.dumps(str((sub_rec or {}).get("label") or ""), ensure_ascii=False)};

          const clickVisibleText = (candidates) => {{
            const els = Array.from(document.querySelectorAll('button, a, span, li, div[role="tab"], div[class*="tag"], div[class*="item"], label'));
            for (const want of candidates) {{
              if (!want) continue;
              const hit = els.find((el) => {{
                if (!el || el.offsetParent === null) return false;
                const t = String(el.innerText || el.textContent || "").trim();
                return t === want || (want.length >= 2 && t.length <= want.length + 3 && t.includes(want));
              }});
              if (hit) {{ hit.click(); return want; }}
            }}
            return "";
          }};

          // CRITICAL: Never click top/left navigation menus on an already-open page (prevents jumping/refreshing user's current view!)
          if (cat) {{
            const clickedCat = clickVisibleText([cat]);
            if (clickedCat) await sleep(680);
          }}
          if (sortTxt && sortTxt !== "新增结算金额") {{
            const clickedSort = clickVisibleText([sortTxt]);
            if (clickedSort) await sleep(520);
          }}
          if (kw) {{
            const inp = document.querySelector('input[placeholder*="视频名"], input[placeholder*="商品标题"], input[placeholder*="输入商品"], input[type="search"], input[placeholder*="搜索"], input[placeholder*="商品"], input[placeholder*="标题"], input[placeholder*="关键"], input[placeholder*="素材"]');
            if (inp) {{
              inp.focus();
              try {{
                const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                if (nativeSetter) nativeSetter.call(inp, kw);
                else inp.value = kw;
              }} catch (_) {{
                inp.value = kw;
              }}
              inp.dispatchEvent(new Event("input", {{ bubbles: true }}));
              inp.dispatchEvent(new Event("change", {{ bubbles: true }}));
              for (const evName of ["keydown", "keypress", "keyup"]) {{
                inp.dispatchEvent(new KeyboardEvent(evName, {{ key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }}));
              }}
              const searchBtn = Array.from(document.querySelectorAll('button, [class*="search-btn"], [class*="input-suffix"]')).find((b) => /^(搜索|查询)$/.test(String(b.innerText || "").trim()));
              if (searchBtn) searchBtn.click();
              await sleep(850);
            }}
          }}
          // Scroll both window and inner virtualized table bodies (Arco/Auxo/Semi) so all 20-50 rows mount
          const scrollBoxes = Array.from(
            document.querySelectorAll('[class*="auxo-table-body"], [class*="arco-table-body"], [class*="semi-table-body"], [class*="ant-table-body"], [class*="table-body"], main')
          );
          for (let step = 1; step <= 3; step++) {{
            window.scrollTo(0, step * 900);
            for (const sb of scrollBoxes) {{
              try {{ sb.scrollTop = step * 900; }} catch (_) {{}}
            }}
            await sleep(140);
          }}
          window.scrollTo(0, 0);
          for (const sb of scrollBoxes) {{
            try {{ sb.scrollTop = 0; }} catch (_) {{}}
          }}
          await sleep(90);
          return "ready";
        }})()"""

        def _needs_subboard_navigation(cur_url: str, want_url: str) -> bool:
            """NEVER jump or refresh an already-open logged-in page (including Fxg 短视频运营 & Compass 经营版榜单)!
            Only navigate if:
              1) Tab is empty (`about:blank`) or redirected to official promo homepage (`fxg.jinritemai.com/ffa/mshop/homepage`);
              2) Platform is `compass` AND either user explicitly selected a different sub-board (`explicit_subboard=True`)
                 or tab is stuck on bare `/shop` / `/ffa/mshop` merchant overview with no video list.
            """
            if not cur_url or not want_url:
                return False
            low_c = cur_url.lower()
            if low_c.startswith("about:blank") or "fxg.jinritemai.com/ffa/mshop/homepage" in low_c:
                return True
            if pid != "compass":
                return False
            try:
                cp = urllib.parse.urlparse(cur_url)
                wp = urllib.parse.urlparse(want_url)
                c_path = (cp.path or "").rstrip("/").lower()
                w_path = (wp.path or "").rstrip("/").lower()
                # If user is already on Fxg 短视频运营 or any Compass video/talent/product ranking page and didn't explicitly switch sub-board, stay put!
                on_live_video_page = (
                    "content-tool" in c_path
                    or any(k in c_path for k in ("/chance/", "video", "rank", "talent", "competitor", "short-video"))
                )
                if on_live_video_page and not explicit_subboard:
                    return False
                if not w_path or w_path in ("", "/shop"):
                    return False
                if (cp.hostname or "").lower() != (wp.hostname or "").lower() or w_path not in c_path:
                    return True
                wq = urllib.parse.parse_qs(wp.query)
                cq = urllib.parse.parse_qs(cp.query)
                if "rank_type" in wq and cq.get("rank_type") != wq.get("rank_type"):
                    return True
            except Exception:
                return False
            return False

        prefs = self.get_browser_preferences()
        pref_b = str(prefs.get("preferred_browser") or "builtin").lower()
        ingested: dict[str, Any] = {"ok": False, "added": 0}

        if pref_b == "builtin" and callable(builtin_controller):
            st = builtin_controller("radar_browser_status", {})
            tabs = st.get("tabs") or []
            bi_tab = next((t for t in tabs if t.get("platform_id") == pid and t.get("loaded")), None)
            if not bi_tab or _needs_subboard_navigation(str(bi_tab.get("url") or ""), target_rank_url):
                st = builtin_controller("radar_browser_open", {"platform_id": pid, "url": target_rank_url, "show_window": True})
                time.sleep(2.4)
                st = builtin_controller("radar_browser_status", {})
                tabs = st.get("tabs") or []
                bi_tab = next((t for t in tabs if t.get("platform_id") == pid and t.get("loaded")), None)
            bi_url = str((bi_tab or {}).get("url") or "")
            bi_title = str((bi_tab or {}).get("title") or "")
            if (bi_tab and not bi_tab.get("logged_in")) or _is_login_or_sso_tab_url(bi_url) or ("登录" in bi_title and "榜" not in bi_title):
                builtin_controller("radar_browser_open", {"platform_id": pid, "show_window": True})
                raise RuntimeError(f"[NEED_LOGIN:{pid}] 当前【{plat_rec['short']}】未登录或登录态已过期，请在已弹出的常驻窗口完成重新登录")
            try:
                builtin_controller("radar_browser_eval", {"platform_id": pid, "js_code": filter_driver_js})
            except Exception:
                pass
            ingested = builtin_controller("radar_browser_sniff", {"platform_id": pid})
            st_after = builtin_controller("radar_browser_status", {})
            bi_after = next((t for t in (st_after.get("tabs") or []) if t.get("platform_id") == pid), None)
            if bi_after and (not bi_after.get("logged_in") or _is_login_or_sso_tab_url(str(bi_after.get("url") or ""))):
                builtin_controller("radar_browser_open", {"platform_id": pid, "show_window": True})
                raise RuntimeError(f"[NEED_LOGIN:{pid}] 当前【{plat_rec['short']}】登录已失效并跳回登录页，请重新扫码登录")
        else:
            active_b = prefs.get("active_browser") or {}
            cdp_url = str(active_b.get("cdp_url") or f"http://127.0.0.1:{BROWSER_CDP_PORTS['edge']}")
            probe = self.probe_local_cdp(cdp_url=cdp_url)
            if not probe.get("connected"):
                self.launch_system_browser(platform_id=pid, url=target_rank_url, enable_autopilot=True)
                time.sleep(2.5)
                probe = self.probe_local_cdp(cdp_url=cdp_url)
            doms = _PLATFORM_DOMAINS.get(pid) or ()
            tabs = probe.get("tabs") or []
            tab = _pick_best_platform_tab(tabs, doms)
            if tab is None and probe.get("connected"):
                self.launch_system_browser(platform_id=pid, url=target_rank_url, enable_autopilot=True)
                time.sleep(2.2)
                probe = self.probe_local_cdp(cdp_url=cdp_url)
                tabs = probe.get("tabs") or []
                tab = _pick_best_platform_tab(tabs, doms) or (tabs[0] if tabs else None)
            if tab and tab.get("ws_url"):
                u_low = str(tab.get("url") or "").lower()
                if _is_login_or_sso_tab_url(u_low):
                    raise RuntimeError(f"[NEED_LOGIN:{pid}] 当前【{plat_rec['short']}】未登录或登录态已过期，请先在已打开的专窗完成重新登录")
                self._install_api_hook_on_tab(tab["ws_url"])
                if _needs_subboard_navigation(str(tab.get("url") or ""), target_rank_url):
                    try:
                        _cdp_command(tab["ws_url"], "Page.navigate", {"url": target_rank_url}, timeout=8.0)
                        time.sleep(2.4)
                    except Exception:
                        pass
                try:
                    if not ("ad.qq.com" in u_low and not cat_clean and not kw_clean):
                        _cdp_runtime_evaluate(tab["ws_url"], filter_driver_js, timeout=14.0, await_promise=True)
                except Exception:
                    pass
                ingested = self.sniff_local_cdp(cdp_url=cdp_url, tab_id=tab["id"], platform=pid, auto_click_streams=False)
            elif callable(builtin_controller):
                # Fallback to built-in tab if open
                st = builtin_controller("radar_browser_status", {})
                if st.get("opened"):
                    ingested = builtin_controller("radar_browser_sniff", {"platform_id": pid})

        # Stamp category and/or active search keyword onto newly sniffed items if platform card DOM omitted them
        if cat_clean or kw_clean:
            with self._lock:
                all_stored = self._load_items()
                changed = False
                for rec in all_stored:
                    if rec.get("platform") != pid:
                        continue
                    if cat_clean and not rec.get("category"):
                        rec["category"] = cat_clean
                        changed = True
                    if kw_clean and not rec.get("search_keyword"):
                        t_val = str(rec.get("title") or "").strip()
                        is_metric_card = bool(re.match(r"^(?:花费|消耗|曝光)[:：\s]*[¥￥]?\s*[\d,.]+\s*[万wWkK元+]*$", t_val))
                        if is_metric_card or kw_clean.lower() in t_val.lower():
                            rec["search_keyword"] = kw_clean
                            if is_metric_card and not rec.get("product_name"):
                                rec["product_name"] = f"{kw_clean} · {t_val}"
                            changed = True
                if changed:
                    self._save_items(all_stored)

        filtered = self.list_items(platform=pid, keyword=kw_clean)["items"]
        if not filtered and kw_clean:
            # Never return 0 items right after sniffing a metric-only platform like Kuaishou Jinniu
            filtered = self.list_items(platform=pid, keyword="")["items"]
        if cat_clean:
            cat_matches = [it for it in filtered if cat_clean in str(it.get("category") or "") or cat_clean in str(it.get("title") or "")]
            if cat_matches:
                filtered = cat_matches
        return {
            "ok": True,
            "platform": pid,
            "category": category,
            "added": int(ingested.get("added") or 0),
            "total": len(filtered),
            "items": filtered,
            "products": self.build_product_groups(filtered),
        }

    def sniff_ad_plans(self, builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None) -> dict[str, Any]:
        """Extract live ad campaign metrics (cost, ROI, order_cost, CTR) from Built-in Browser or CDP Qianchuan / Kuaishou Jinniu tabs."""
        plan_js = r"""(() => {
          const href = String(location.href || "").toLowerCase();
          const isLogin = /(\/login|\/passport|sso\.oceanengine|id\.kuaishou\.com)/i.test(href);
          const plans = [];
          const rows = Array.from(document.querySelectorAll('tbody tr, [class*="arco-table-tr"], [class*="ant-table-row"]'));
          for (let i = 0; i < rows.length; i++) {
            const r = rows[i];
            const txt = String(r.innerText || r.textContent || "").replace(/\s+/g, " ").trim();
            if (!txt || txt.length < 6) continue;
            const cells = Array.from(r.querySelectorAll('td, [class*="td"]')).map((c) => String(c.innerText || "").trim());
            const nums = (txt.match(/\d+(?:,\d{3})*(?:\.\d+)?/g) || []).map((x) => parseFloat(x.replace(/,/g, "")));
            if (nums.length < 2) continue;
            if (!/(投放中|推广中|消耗|ROI|计划|全域|乘方|金牛)/i.test(txt)) continue;
            const costMatch = txt.match(/(?:消耗|花费)[^\d]{0,6}([\d,]+(?:\.\d+)?)/i);
            const roiMatch = txt.match(/ROI[^\d]{0,6}([\d]+(?:\.\d+)?)/i);
            plans.push({
              plan_id: (txt.match(/\b(\d{8,19})\b/) || ["", "PLAN_" + (i + 1)])[1],
              plan_name: (cells.find((c) => c.length >= 4 && !/^[\d,¥.%+-]+$/.test(c)) || txt.slice(0, 28)),
              status: txt.includes("暂停") ? "paused" : "active",
              cost: costMatch ? parseFloat(costMatch[1].replace(/,/g, "")) : (nums[0] || 0),
              roi: roiMatch ? parseFloat(roiMatch[1]) : (nums[1] || 0),
              order_cost: nums[2] || 0,
              ctr: nums[3] || 0,
            });
          }
          return JSON.stringify({ is_login: isLogin, plans });
        })()"""
        prefs = self.get_browser_preferences()
        pref_b = str(prefs.get("preferred_browser") or "builtin").lower()
        if callable(builtin_controller):
            st = builtin_controller("radar_browser_status", {})
            bi_tabs = {str(t.get("platform_id") or ""): t for t in (st.get("tabs") or []) if isinstance(t, dict)}
            bi_cookies = st.get("cookie_online_map") if isinstance(st.get("cookie_online_map"), dict) else {}
            for pid in ("qianchuan", "kuaishou_jinniu"):
                t_info = bi_tabs.get(pid)
                if t_info and t_info.get("loaded") and t_info.get("logged_in"):
                    try:
                        ev = builtin_controller("radar_browser_eval", {"platform_id": pid, "js_code": plan_js})
                        raw2 = ev.get("result")
                        if isinstance(raw2, str) and raw2.startswith("{"):
                            parsed2 = json.loads(raw2)
                            if parsed2.get("plans"):
                                return {"ok": True, "plans": parsed2["plans"], "need_login": False}
                    except Exception:
                        pass
            if pref_b == "builtin":
                if not bi_cookies.get("qianchuan") and not (bi_tabs.get("qianchuan") or {}).get("logged_in"):
                    try:
                        builtin_controller(
                            "radar_browser_open",
                            {
                                "platform_id": "qianchuan",
                                "url": "https://qianchuan.jinritemai.com/",
                                "show_window": True,
                                "login_prompt": "检测到尚未登录【巨量千川】：请在此内置浏览器扫码登录一次，Cookie 将永久保留以便自动盯盘调用！",
                            },
                        )
                    except Exception:
                        pass
                    return {
                        "ok": True,
                        "plans": [],
                        "need_login": True,
                        "opened_builtin_login": True,
                        "platform": "qianchuan",
                        "platform_label": "巨量千川",
                    }
        if pref_b != "builtin":
            active_b = prefs.get("active_browser") or {}
            cdp_url = str(active_b.get("cdp_url") or f"http://127.0.0.1:{BROWSER_CDP_PORTS['edge']}")
            probe = self.probe_local_cdp(cdp_url=cdp_url)
            for t in (probe.get("tabs") or []):
                u = str(t.get("url") or "").lower()
                if any(d in u for d in ("qianchuan.jinritemai.com", "oceanengine.com", "niu.e.kuaishou.com")) and t.get("ws_url"):
                    try:
                        raw = _cdp_runtime_evaluate(t["ws_url"], plan_js, timeout=5.0)
                        if isinstance(raw, str) and raw.startswith("{"):
                            parsed = json.loads(raw)
                            if parsed.get("plans"):
                                return {"ok": True, "plans": parsed["plans"], "need_login": False}
                    except Exception:
                        pass
        return {"ok": True, "plans": [], "need_login": False}

    # ==================== 神机同款 · 商品自选库 (分组/铺货状态/1688找货源/导出) ====================
    def _load_self_picks(self) -> tuple[list[dict[str, Any]], list[str]]:
        items = self.store.read("radar-self-selected-products", [])
        groups = self.store.read("radar-self-selected-groups", ["默认分组", "高佣爆品", "待测新品", "同行跟款"])
        if not isinstance(items, list):
            items = []
        if not isinstance(groups, list) or not groups:
            groups = ["默认分组", "高佣爆品", "待测新品", "同行跟款"]
        return items, [str(g).strip() for g in groups if str(g).strip()]

    def _save_self_picks(self, items: list[dict[str, Any]], groups: list[str] | None = None) -> None:
        self.store.write("radar-self-selected-products", items)
        if groups is not None:
            self.store.write("radar-self-selected-groups", groups)

    def _emit_self_picks_event(self, items: list[dict[str, Any]], *, added: int = 0, updated: int = 0) -> None:
        if callable(self.emit_event):
            try:
                self.emit_event(
                    {
                        "type": "self_picks_updated",
                        "data": {
                            "added": int(added),
                            "updated": int(updated),
                            "total": len(items),
                        },
                    }
                )
            except Exception:
                pass

    def _enrich_self_pick_record(self, it: dict[str, Any]) -> dict[str, Any]:
        out = dict(it)
        raw_pn = str(out.get("product_name") or "").strip()
        raw_vt = str(out.get("video_title") or raw_pn).strip()
        pid = extract_product_id_from_any(
            str(out.get("product_id") or ""),
            str(out.get("product_url") or ""),
        )
        out["product_id"] = pid
        out["clean_keyword"] = clean_1688_keyword(raw_pn or raw_vt)
        if ("#" in raw_pn or any(fp.search(raw_pn) for fp in _SPOKEN_FLUFF_PATTERNS)) and out["clean_keyword"]:
            out["display_product_name"] = out["clean_keyword"]
            out["video_title"] = raw_vt
        else:
            out["display_product_name"] = raw_pn
        out["product_url"] = resolve_canonical_product_url(
            product_url=str(out.get("product_url") or ""),
            product_id=pid,
            platform=str(out.get("source") or "compass"),
            share_url=str(out.get("share_url") or ""),
            aweme_id=str(out.get("aweme_id") or ""),
        )
        out["has_direct_product_link"] = bool(
            pid or any(d in out["product_url"].lower() for d in ("haohuo.jinritemai.com", "kwaixiaodian.com", "1688.com", "taobao.com", "tmall.com", "merch-picking"))
        )
        return out

    def self_pick_list(
        self,
        *,
        source: str = "",
        group: str = "",
        status: str = "",
        keyword: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            raw_items, groups = self._load_self_picks()
        items = [self._enrich_self_pick_record(x) for x in raw_items if isinstance(x, dict)]
        src_f = str(source or "").strip().lower()
        grp_f = str(group or "").strip()
        st_f = str(status or "").strip().lower()
        kw_f = str(keyword or "").strip().lower()

        filtered: list[dict[str, Any]] = []
        for it in items:
            if src_f and src_f not in ("all", "全部") and str(it.get("source") or "").lower() != src_f:
                continue
            if grp_f and grp_f not in ("all", "全部分组") and str(it.get("group") or "默认分组") != grp_f:
                continue
            if st_f and st_f not in ("all", "全部") and str(it.get("listing_status") or "unpublished") != st_f:
                continue
            if kw_f:
                blob = f"{it.get('product_name', '')} {it.get('display_product_name', '')} {it.get('shop_name', '')} {it.get('remark', '')} {it.get('product_id', '')}".lower()
                if kw_f not in blob:
                    continue
            filtered.append(it)

        return {
            "ok": True,
            "total": len(filtered),
            "all_count": len(items),
            "groups": groups,
            "items": filtered,
        }

    def self_pick_add(self, products: list[dict[str, Any]], *, default_group: str = "默认分组") -> dict[str, Any]:
        if not isinstance(products, list):
            products = [products] if isinstance(products, dict) else []
        added = 0
        updated = 0
        with self._lock:
            items, groups = self._load_self_picks()
            grp = str(default_group or "默认分组").strip() or "默认分组"
            if grp not in groups:
                groups.append(grp)

            by_key: dict[str, dict[str, Any]] = {}
            for rec in items:
                clean_existing_pid = extract_product_id_from_any(str(rec.get("product_id") or ""), str(rec.get("product_url") or ""))
                k = clean_existing_pid or str(rec.get("product_name") or "").strip().lower()
                if k:
                    by_key[k] = rec

            for raw in products:
                if not isinstance(raw, dict):
                    continue
                raw_share = str(raw.get("share_url") or raw.get("video_url") or "").strip()
                raw_purl = str(raw.get("product_url") or "").strip()
                pid = extract_product_id_from_any(
                    str(raw.get("product_id") or ""),
                    raw_purl,
                    raw_share,
                )
                raw_pname = str(raw.get("product_name") or "").strip()
                raw_vtitle = str(raw.get("title") or raw.get("video_title") or "").strip()
                pname = extract_clean_product_title(raw_pname, raw_vtitle)
                if not pname and not pid:
                    continue
                src = str(raw.get("platform") or raw.get("source") or "compass").strip().lower()
                src_label = _PLATFORM_MAP.get(src, {}).get("short") or str(raw.get("source_label") or ("1688货源" if "1688" in src else "电商罗盘"))
                price_str = str(raw.get("product_price") or raw.get("price") or "").strip()
                comm_str = str(raw.get("commission_rate") or "").strip()
                sales_str = str(raw.get("sales_or_cost") or raw.get("gmv_text") or raw.get("sales_text") or "").strip()
                shop_str = str(raw.get("author_or_shop") or raw.get("shop_name") or "").strip()
                cover_str = str(raw.get("product_cover") or raw.get("cover_url") or raw.get("cover") or "").strip()
                vid_cnt = int(raw.get("video_count") or len(raw.get("video_ids") or []) or 1)
                aweme_id = _extract_aweme_id(str(raw.get("aweme_id") or "") or raw_share)
                prod_url = resolve_canonical_product_url(
                    product_url=raw_purl,
                    product_id=pid,
                    platform=src,
                    share_url=raw_share,
                    aweme_id=aweme_id,
                )
                key = pid or pname.lower()

                if key in by_key:
                    ex = by_key[key]
                    if pid and not ex.get("product_id"):
                        ex["product_id"] = pid
                    if raw_pname and ("#" in str(ex.get("product_name") or "") or not ex.get("product_name")):
                        ex["product_name"] = pname
                    for fk, fv in (
                        ("product_name", pname),
                        ("video_title", raw_vtitle),
                        ("price", price_str),
                        ("commission_rate", comm_str),
                        ("sales_text", sales_str),
                        ("shop_name", shop_str),
                        ("cover_url", cover_str),
                        ("product_url", prod_url),
                        ("share_url", raw_share),
                        ("aweme_id", aweme_id),
                    ):
                        if fv and not ex.get(fk):
                            ex[fk] = fv
                    ex["video_count"] = max(int(ex.get("video_count") or 1), vid_cnt)
                    ex["updated_at"] = now_iso()
                    updated += 1
                else:
                    rec = {
                        "pick_id": f"sp_{uuid.uuid4().hex[:10]}",
                        "product_id": pid,
                        "product_name": pname or f"自选商品_{pid[-6:]}",
                        "video_title": raw_vtitle,
                        "shop_name": shop_str,
                        "category": str(raw.get("category") or "").strip(),
                        "source": src,
                        "source_label": src_label,
                        "price": price_str,
                        "commission_rate": comm_str,
                        "sales_text": sales_str,
                        "video_count": vid_cnt,
                        "cover_url": cover_str,
                        "product_url": prod_url,
                        "share_url": raw_share,
                        "aweme_id": aweme_id,
                        "group": str(raw.get("group") or grp).strip() or "默认分组",
                        "listing_status": str(raw.get("listing_status") or "unpublished"),
                        "remark": str(raw.get("remark") or "").strip(),
                        "created_at": now_iso(),
                        "updated_at": now_iso(),
                    }
                    items.insert(0, rec)
                    by_key[key] = rec
                    added += 1

            self._save_self_picks(items, groups)
        self._emit_self_picks_event(items, added=added, updated=updated)
        return {"ok": True, "added": added, "updated": updated, "total": len(items), "groups": groups}

    def self_pick_add_by_link(self, raw_text: str, *, group: str = "默认分组") -> dict[str, Any]:
        """Parse pasted Douyin Haohuo / Buyin / Compass / Kuaishou / 1688 product links or share text into `商品自选库`."""
        txt = str(raw_text or "").strip()
        if not txt:
            raise ValueError("请粘贴商品链接、抖店好货链接或包含商品名称的分享口令")
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        to_add: list[dict[str, Any]] = []
        for ln in (lines or [txt]):
            urls = [u.rstrip("，,。！!？?；;)）】]\"'") for u in _URL_RE.findall(ln)]
            first_url = urls[0] if urls else ""
            pid = extract_product_id_from_any(first_url, ln)
            aid = _extract_aweme_id(first_url or ln)
            title_part = ln
            for u in urls:
                title_part = title_part.replace(u, " ")
            title_part = re.sub(r"【[^】]*】", " ", title_part)
            title_part = re.sub(r"\s+", " ", title_part).strip(" ，,。-—|｜:/")
            plat = "buyin"
            low_u = first_url.lower()
            if "1688.com" in low_u:
                plat = "ali_1688"
            elif any(d in low_u for d in ("ad.qq.com", "e.qq.com", "admuse.qq.com", "weixin.qq.com", "newrank.cn")):
                plat = "wechat_channels"
            elif "kuaishou" in low_u or "kwaixiaodian" in low_u:
                plat = "kuaishou_jinniu"
            elif "compass.jinritemai" in low_u:
                plat = "compass"
            elif "douyin.com" in low_u and not pid:
                plat = "douyin"
            pname = extract_clean_product_title(title_part, "")
            if not pname:
                pname = f"抖音好货商品_{pid[-6:]}" if pid else (f"带货视频同款_{aid[-6:]}" if aid else "自选导入商品")
            to_add.append({
                "product_id": pid,
                "product_name": pname,
                "platform": plat,
                "product_url": first_url if not aid else "",
                "share_url": first_url if aid else "",
                "aweme_id": aid,
                "group": group,
            })
        return self.self_pick_add(to_add, default_group=group)

    def self_pick_update(self, pick_ids: list[str], updates: dict[str, Any]) -> dict[str, Any]:
        id_set = {str(x).strip() for x in (pick_ids or []) if str(x).strip()}
        changed = 0
        with self._lock:
            items, groups = self._load_self_picks()
            new_grp = str(updates.get("group") or "").strip()
            if new_grp and new_grp not in groups:
                groups.append(new_grp)
            for rec in items:
                if rec.get("pick_id") in id_set:
                    for k in ("product_name", "product_url", "group", "listing_status", "remark", "price", "commission_rate"):
                        if k in updates and updates[k] is not None:
                            rec[k] = str(updates[k]).strip()
                    if "product_url" in updates and updates["product_url"]:
                        ext_pid = extract_product_id_from_any(str(updates["product_url"]))
                        if ext_pid and not rec.get("product_id"):
                            rec["product_id"] = ext_pid
                    rec["updated_at"] = now_iso()
                    changed += 1
            self._save_self_picks(items, groups)
        self._emit_self_picks_event(items, updated=changed)
        return {"ok": True, "updated": changed, "groups": groups}

    def self_pick_delete(self, pick_ids: list[str]) -> dict[str, Any]:
        id_set = {str(x).strip() for x in (pick_ids or []) if str(x).strip()}
        with self._lock:
            items, groups = self._load_self_picks()
            kept = [x for x in items if x.get("pick_id") not in id_set]
            removed = len(items) - len(kept)
            self._save_self_picks(kept, groups)
        self._emit_self_picks_event(kept)
        return {"ok": True, "removed": removed, "total": len(kept)}

    def self_pick_manage_group(self, action: str, name: str, new_name: str = "") -> dict[str, Any]:
        act = str(action or "").strip().lower()
        nm = str(name or "").strip()
        nnm = str(new_name or "").strip()
        with self._lock:
            items, groups = self._load_self_picks()
            if act == "create" and nm and nm not in groups:
                groups.append(nm)
            elif act == "rename" and nm and nnm and nm in groups:
                groups = [nnm if g == nm else g for g in groups]
                for rec in items:
                    if rec.get("group") == nm:
                        rec["group"] = nnm
            elif act == "delete" and nm and nm != "默认分组" and nm in groups:
                groups = [g for g in groups if g != nm]
                for rec in items:
                    if rec.get("group") == nm:
                        rec["group"] = "默认分组"
            self._save_self_picks(items, groups)
        return {"ok": True, "groups": groups}

    def self_pick_export_csv(self, pick_ids: list[str] | None = None, output_path: str = "") -> dict[str, Any]:
        with self._lock:
            raw_items, _ = self._load_self_picks()
        items = [self._enrich_self_pick_record(x) for x in raw_items if isinstance(x, dict)]
        if pick_ids:
            id_set = {str(x) for x in pick_ids}
            rows = [x for x in items if x.get("pick_id") in id_set]
        else:
            rows = items
        out_dir = OUTPUTS / "选品导出表"
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = Path(output_path).expanduser().resolve() if output_path else (out_dir / f"瓜瓜商品自选库_{ts}.csv").resolve()
        dst.parent.mkdir(parents=True, exist_ok=True)

        headers = ["商品ID", "商品名称", "店铺/达人", "自选来源", "分组", "铺货状态", "价格", "佣金比例", "成交/跑量指标", "关联带货视频数", "备注", "商品链接", "更新时间"]
        with open(dst, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(headers)
            for r in rows:
                writer.writerow([
                    r.get("product_id", ""),
                    r.get("display_product_name") or r.get("product_name", ""),
                    r.get("shop_name", ""),
                    r.get("source_label", ""),
                    r.get("group", "默认分组"),
                    "已铺货" if r.get("listing_status") == "published" else "未铺货",
                    r.get("price", ""),
                    r.get("commission_rate", ""),
                    r.get("sales_text", ""),
                    r.get("video_count", 1),
                    r.get("remark", ""),
                    r.get("product_url", ""),
                    r.get("updated_at", ""),
                ])
        return {"ok": True, "path": str(dst), "count": len(rows)}

    def radar_export_csv(
        self,
        *,
        item_ids: list[str] | None = None,
        platform: str = "",
        category: str = "",
        keyword: str = "",
        output_path: str = "",
    ) -> dict[str, Any]:
        """Export filtered or checked Radar viral product/video ranking rows to UTF-8-BOM Excel CSV."""
        listed = self.list_items(platform=platform, category=category, keyword=keyword)
        pool = list(listed.get("items") or [])
        if item_ids:
            id_set = {str(x).strip() for x in item_ids if str(x).strip()}
            rows = [x for x in pool if str(x.get("id") or "") in id_set]
        else:
            rows = pool
        if not rows:
            raise ValueError("当前筛选条件下暂无可导出的选品榜单数据")

        out_dir = (OUTPUTS / "选品导出表").resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = Path(output_path).expanduser().resolve() if str(output_path or "").strip() else (out_dir / f"瓜瓜爆款选品视频榜_{ts}.csv").resolve()
        dst.parent.mkdir(parents=True, exist_ok=True)

        headers = [
            "序号",
            "来源榜单",
            "视频/榜单标题",
            "关联商品名称",
            "商品ID",
            "店铺/达人",
            "商品价格",
            "佣金比例",
            "核心跑量/成交指标",
            "播放量",
            "点赞量",
            "视频时长(秒)",
            "本地下载状态",
            "商品详情链接",
            "作品原片/无水印直链",
            "本地无水印文件路径",
            "抓取入库时间",
        ]
        with dst.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(headers)
            for idx, r in enumerate(rows, start=1):
                local_p = str(r.get("local_video_path") or r.get("uncut_output_path") or "").strip()
                has_local = bool(local_p and Path(local_p).is_file())
                prod_link = resolve_canonical_product_url(
                    product_url=str(r.get("product_url") or ""),
                    product_id=str(r.get("product_id") or ""),
                    platform=str(r.get("platform") or ""),
                    share_url=str(r.get("share_url") or ""),
                    aweme_id=str(r.get("aweme_id") or ""),
                )
                writer.writerow([
                    idx,
                    r.get("platform_label") or r.get("platform") or "",
                    r.get("title") or "",
                    r.get("product_name") or "",
                    r.get("product_id") or "",
                    r.get("author_or_shop") or "",
                    r.get("product_price") or "",
                    r.get("commission_rate") or "",
                    r.get("sales_or_cost") or "",
                    r.get("play_text") or r.get("views") or "",
                    r.get("likes") or "",
                    round(float(r.get("duration") or 0.0), 1),
                    "已下载到本地" if has_local else "在线直连可下",
                    prod_link,
                    r.get("video_url") or r.get("share_url") or "",
                    local_p if has_local else "",
                    r.get("sniffed_at") or r.get("created_at") or "",
                ])
        return {"ok": True, "path": str(dst), "count": len(rows)}

    def patrol_url_via_cdp(
        self,
        *,
        url: str,
        platform: str = "douyin",
        cdp_url: str = "",
    ) -> dict[str, Any]:
        """Patrol a peer creator/shop URL using the logged-in persistent Chromium browser.

        Reuses an already-open matching tab if present; otherwise silently opens a temporary background tab
        (inheriting real Douyin/Buyin/Kuaishou/WeChat login Cookies to avoid WAF challenges), harvests latest
        videos, and closes the temporary tab without stealing foreground focus.
        """
        u = str(url or "").strip()
        if not u.startswith(("http://", "https://")):
            return {"items": []}
        prefs = self.get_browser_preferences()
        active_b = prefs.get("active_browser") or {}
        eff_cdp = str(cdp_url or active_b.get("cdp_url") or f"http://127.0.0.1:{BROWSER_CDP_PORTS['edge']}")
        probe = self.probe_local_cdp(cdp_url=eff_cdp)
        if not probe.get("connected"):
            return {"items": []}

        def _harvest_page_only_via_ws(ws_url: str, cur_tab_url: str = "") -> dict[str, Any]:
            """Harvest ONLY live page-local items (NEVER return global `radar-items.json`!)."""
            if not ws_url:
                return {"items": [], "need_login": False}
            if _is_login_or_sso_tab_url(cur_tab_url):
                return {"items": [], "need_login": True, "url": cur_tab_url}
            self._install_api_hook_on_tab(ws_url)
            auth_check_js = r"""(() => {
              const href = String(location.href || "");
              const title = String(document.title || "");
              const low = href.toLowerCase();
              const isLoginUrl = /(\/login|\/passport|sso\.oceanengine|id\.kuaishou\.com|chanmama\.com\/login|login\.1688\.com|verifycenter)/i.test(low);
              const loginModal = document.querySelector('#douyin-login, [id*="login-full-panel"], [class*="login-guide-container"], [class*="login-mask"]');
              const modalVisible = Boolean(loginModal && loginModal.offsetParent !== null);
              const isVerifyPage = /验证码中间页|安全验证/.test(title);
              return JSON.stringify({ href, title, need_login: Boolean(isLoginUrl || modalVisible || isVerifyPage) });
            })()"""
            need_login = False
            live_href = cur_tab_url
            try:
                a_raw = _cdp_runtime_evaluate(ws_url, auth_check_js, timeout=3.5)
                if isinstance(a_raw, str) and a_raw.startswith("{"):
                    a_obj = json.loads(a_raw)
                    need_login = bool(a_obj.get("need_login"))
                    live_href = str(a_obj.get("href") or cur_tab_url)
            except Exception:
                pass
            raw_json = _cdp_runtime_evaluate(ws_url, self.get_browser_sniffer_js(), timeout=8.0)
            items_local: list[dict[str, Any]] = []
            if isinstance(raw_json, str) and raw_json.strip().startswith("{"):
                try:
                    snap_obj = json.loads(raw_json)
                    items_local = [x for x in (snap_obj.get("items") or []) if isinstance(x, dict)]
                except Exception:
                    items_local = []
            return {"items": items_local, "need_login": bool(need_login and not items_local), "url": live_href}

        base_u = u.split("?")[0].rstrip("/").lower()
        tabs = probe.get("tabs") or []
        for t in tabs:
            tu = str(t.get("url") or "").split("?")[0].rstrip("/").lower()
            if base_u and tu and (base_u in tu or tu in base_u) and t.get("ws_url"):
                return _harvest_page_only_via_ws(str(t["ws_url"]), str(t.get("url") or ""))

        # Open a temporary background tab using logged-in persistent browser session
        created_tab_id = ""
        sess = _make_http_session(bypass_proxy=True)
        try:
            anchor_ws = next((str(t.get("ws_url") or "") for t in tabs if t.get("ws_url")), "")
            if anchor_ws:
                try:
                    ct_res = _cdp_command(anchor_ws, "Target.createTarget", {"url": u, "background": True}, timeout=3.5)
                    if isinstance(ct_res, dict) and ct_res.get("targetId"):
                        created_tab_id = str(ct_res["targetId"])
                except Exception:
                    created_tab_id = ""

            if not created_tab_id:
                enc_u = urllib.parse.quote(u, safe="")
                for m_http in ("PUT", "GET"):
                    resp = sess.request(m_http, f"{eff_cdp}/json/new?{enc_u}", timeout=3.5)
                    if resp.status_code == 200 and resp.text.strip().startswith("{"):
                        created_tab_id = str(resp.json().get("id") or "")
                        break

            if not created_tab_id:
                return {"items": []}

            time.sleep(2.4)
            p_after = self.probe_local_cdp(cdp_url=eff_cdp)
            hit_t = next((t for t in (p_after.get("tabs") or []) if str(t.get("id") or "") == created_tab_id), None)
            if hit_t and hit_t.get("ws_url"):
                return _harvest_page_only_via_ws(str(hit_t["ws_url"]), str(hit_t.get("url") or u))
            return {"items": []}
        except Exception:
            return {"items": []}
        finally:
            if created_tab_id:
                try:
                    sess.get(f"{eff_cdp}/json/close/{created_tab_id}", timeout=2.0)
                except Exception:
                    pass
            sess.close()

    def build_1688_source_urls(self, queries: list[str]) -> dict[str, Any]:
        """Build 1688 wholesale sourcing search URLs (`s.1688.com`) encoded strictly in GBK bytes so 1688 never renders mojibake (`娲楃溂娑`)."""
        urls: list[dict[str, str]] = []
        seen_kw: set[str] = set()
        for raw in (queries or [])[:20]:
            clean_q = clean_1688_keyword(str(raw or ""))
            if not clean_q or clean_q.lower() in seen_kw:
                continue
            seen_kw.add(clean_q.lower())
            gbk_bytes = clean_q.encode("gbk", errors="ignore")
            enc_gbk = urllib.parse.quote_from_bytes(gbk_bytes) if gbk_bytes else urllib.parse.quote(clean_q)
            urls.append({
                "keyword": clean_q,
                "url": f"https://s.1688.com/selloffer/offer_search.htm?keywords={enc_gbk}",
            })
        return {"ok": True, "items": urls}

    def _open_urls_in_persistent_browser(
        self,
        urls: list[str],
        *,
        platform_id: str = "ali_1688",
        check_1688_auth: bool = False,
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Open 1..5 URLs inside the user's persistent Cookie-retaining browser (defaulting to `内置多标签常驻浏览器`),
        pop the window visibly to foreground, and check 1688 Cookie login status when requested."""
        clean_urls = [str(u).strip() for u in (urls or []) if str(u or "").strip().startswith(("http://", "https://"))][:5]
        if not clean_urls:
            return {"ok": False, "opened_count": 0, "error": "无效的目标网址"}

        prefs = self.get_browser_preferences()
        pref_id = str(prefs.get("preferred_browser") or "builtin").strip().lower()

        if pref_id == "builtin" and callable(builtin_controller):
            last_res: dict[str, Any] = {}
            for idx, target_u in enumerate(clean_urls):
                tab_pid = platform_id if idx == 0 else f"{platform_id}_{idx + 1}"
                last_res = builtin_controller(
                    "radar_browser_open",
                    {
                        "platform_id": tab_pid,
                        "url": target_u,
                        "show_window": True,
                        "force_navigate": True,
                        "login_prompt": (
                            "1688 同款货源搜索：若页面提示登录，请在此内置浏览器扫码登录一次（Cookie 永久保存，后续自动免登查找货源）"
                            if check_1688_auth
                            else ""
                        ),
                    },
                )
            cur_u = str(last_res.get("current_url") or clean_urls[0]).lower()
            bi_cookies = last_res.get("cookie_online_map") if isinstance(last_res.get("cookie_online_map"), dict) else {}
            disk_cookies = self._detect_persistent_cookie_online_map("builtin")
            has_1688_cookie = bool(bi_cookies.get("ali_1688") or disk_cookies.get("ali_1688"))
            redirected_login = any(k in cur_u for k in ("login.1688.com", "login.taobao.com", "/member/signin", "sec.1688.com"))
            logged_in_bi = bool(has_1688_cookie and not redirected_login)
            return {
                "ok": True,
                "browser_mode": "builtin",
                "browser_name": "内置多标签常驻浏览器",
                "opened_count": len(clean_urls),
                "logged_in": logged_in_bi,
                "needs_login_prompt": bool(redirected_login or (check_1688_auth and not logged_in_bi)),
                "profile_dir": str((self.store.root / "radar_browser_profile").resolve()),
                "cookie_persisted": True,
            }

        active_b = prefs.get("active_browser") or {}
        if not active_b.get("found"):
            b_fallback = find_local_chromium_browser("auto")
            if not b_fallback.get("found"):
                if callable(builtin_controller):
                    builtin_controller(
                        "radar_browser_open",
                        {"platform_id": platform_id, "url": clean_urls[0], "show_window": True, "force_navigate": True},
                    )
                    return {
                        "ok": True,
                        "browser_mode": "builtin",
                        "browser_name": "内置持久化浏览器",
                        "opened_count": 1,
                        "logged_in": False,
                        "needs_login_prompt": check_1688_auth,
                        "profile_dir": str((self.store.root / "radar_browser_profile").resolve()),
                        "cookie_persisted": True,
                    }
                raise RuntimeError("未找到可用的持久化浏览器")
            active_b = b_fallback

        b_kind = str(active_b.get("kind") or "edge")
        port = int(active_b.get("cdp_port") or BROWSER_CDP_PORTS.get(b_kind, DEFAULT_DEDICATED_CDP_PORT))
        cdp_url = f"http://127.0.0.1:{port}"
        prof_folder = BROWSER_PROFILE_DIRS.get(b_kind, "edge_radar_profile")
        profile_dir = (self.store.root / prof_folder).resolve()
        profile_dir.mkdir(parents=True, exist_ok=True)

        probe = self.probe_local_cdp(cdp_url=cdp_url)
        opened_ws_urls: list[str] = []

        if not probe.get("connected"):
            launch_res = self.launch_system_browser(
                platform_id=platform_id,
                url=clean_urls[0],
                cdp_port=port,
                preferred_browser=b_kind,
                enable_autopilot=False,
            )
            tabs_after = launch_res.get("tabs") or []
            if tabs_after and tabs_after[0].get("ws_url"):
                opened_ws_urls.append(str(tabs_after[0]["ws_url"]))
            extra_urls = clean_urls[1:]
        else:
            extra_urls = clean_urls

        if extra_urls:
            sess = _make_http_session(bypass_proxy=True)
            try:
                cur_probe0 = self.probe_local_cdp(cdp_url=cdp_url)
                anchor_ws0 = next((str(t.get("ws_url") or "") for t in (cur_probe0.get("tabs") or []) if t.get("ws_url")), "")
                for u_target in extra_urls:
                    created_tid = ""
                    if anchor_ws0:
                        try:
                            ct0 = _cdp_command(anchor_ws0, "Target.createTarget", {"url": u_target}, timeout=3.0)
                            if isinstance(ct0, dict) and ct0.get("targetId"):
                                created_tid = str(ct0["targetId"])
                        except Exception:
                            created_tid = ""
                    if created_tid:
                        try:
                            sess.get(f"{cdp_url}/json/activate/{created_tid}", timeout=2.0)
                        except Exception:
                            pass
                        p_act = self.probe_local_cdp(cdp_url=cdp_url)
                        hit_act = next((t for t in (p_act.get("tabs") or []) if str(t.get("id") or "") == created_tid), None)
                        if hit_act and hit_act.get("ws_url"):
                            opened_ws_urls.append(str(hit_act["ws_url"]))
                        continue
                    enc_u = urllib.parse.quote(u_target, safe="")
                    tab_created = None
                    for m_http in ("PUT", "GET"):
                        resp = sess.request(m_http, f"{cdp_url}/json/new?{enc_u}", timeout=3.0)
                        if resp.status_code == 200 and resp.text.strip().startswith("{"):
                            tab_created = resp.json()
                            break
                    if tab_created and tab_created.get("id"):
                        sess.get(f"{cdp_url}/json/activate/{tab_created['id']}", timeout=2.0)
                        if tab_created.get("ws_url"):
                            opened_ws_urls.append(str(tab_created["ws_url"]))
                    else:
                        cur_probe = self.probe_local_cdp(cdp_url=cdp_url)
                        cur_tabs = cur_probe.get("tabs") or []
                        if cur_tabs and cur_tabs[0].get("ws_url"):
                            _cdp_runtime_evaluate(
                                cur_tabs[0]["ws_url"],
                                f"window.open({json.dumps(u_target)}, '_blank'); 'ok'",
                                timeout=3.0,
                            )
                            opened_ws_urls.append(str(cur_tabs[0]["ws_url"]))
            except Exception:
                pass
            finally:
                sess.close()

        # Bring browser window visibly to foreground & inspect 1688 auth cookies if requested
        logged_in_1688 = False
        redirected_login = False
        check_ws = opened_ws_urls[-1] if opened_ws_urls else ""
        if not check_ws:
            p2 = self.probe_local_cdp(cdp_url=cdp_url)
            t2 = p2.get("tabs") or []
            if t2:
                check_ws = str(t2[0].get("ws_url") or "")

        if check_ws:
            try:
                _cdp_command(check_ws, "Page.bringToFront", {}, timeout=2.0)
            except Exception:
                pass
            if check_1688_auth:
                try:
                    ck_res = _cdp_command(check_ws, "Network.getAllCookies", {}, timeout=3.0)
                    cookies = ck_res.get("cookies") if isinstance(ck_res, dict) else []
                    ali_auth_names = {"_nk_", "tracknick", "lgc", "unb", "sgcookie", "uc1", "_tb_token_"}
                    has_strong_id = any(
                        isinstance(c, dict)
                        and c.get("name") in {"_nk_", "tracknick", "lgc", "unb"}
                        and bool(str(c.get("value") or "").strip())
                        and any(d in str(c.get("domain") or "").lower() for d in ("1688.com", "taobao.com"))
                        for c in (cookies or [])
                    )
                    has_session = any(
                        isinstance(c, dict)
                        and c.get("name") in ali_auth_names
                        and any(d in str(c.get("domain") or "").lower() for d in ("1688.com", "taobao.com"))
                        for c in (cookies or [])
                    )
                    time.sleep(0.35)
                    p_now = self.probe_local_cdp(cdp_url=cdp_url)
                    for t_now in (p_now.get("tabs") or []):
                        tu_now = str(t_now.get("url") or "").lower()
                        if any(k in tu_now for k in ("login.1688.com", "login.taobao.com", "member/signin", "sec.1688.com")):
                            redirected_login = True
                            break
                    logged_in_1688 = bool(has_strong_id and has_session and not redirected_login)
                except Exception:
                    logged_in_1688 = False

        return {
            "ok": True,
            "browser_mode": b_kind,
            "browser_name": str(active_b.get("name") or "持久化专窗浏览器"),
            "cdp_port": port,
            "opened_count": len(clean_urls),
            "logged_in": logged_in_1688,
            "redirected_to_login": redirected_login,
            "needs_login_prompt": bool(check_1688_auth and not logged_in_1688),
            "profile_dir": str(profile_dir),
            "cookie_persisted": True,
        }

    def open_1688_sourcing_tabs(
        self,
        queries: list[str],
        *,
        open_browser: bool = True,
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Build clean 1688 sourcing URLs and open them in our persistent Cookie-retaining browser window."""
        built = self.build_1688_source_urls(queries)
        items = built.get("items") or []
        if not open_browser or not items:
            return built
        target_urls = [x["url"] for x in items[:5]]
        b_res = self._open_urls_in_persistent_browser(
            target_urls,
            platform_id="ali_1688",
            check_1688_auth=True,
            builtin_controller=builtin_controller,
        )
        login_msg = (
            f"已在【{b_res.get('browser_name')}（已保留 1688 登录 Cookie）】打开 {len(target_urls)} 个同款货源页"
            if b_res.get("logged_in")
            else (
                f"已弹出【{b_res.get('browser_name')}】1688 专窗：1688 查货源需登录账号，请在弹出窗口扫码登录一次，"
                "Cookie 将永久保存在本地专窗，后续永久免重复登录！"
            )
        )
        return {
            **built,
            **b_res,
            "message": login_msg,
        }

    def open_1688_login_window(
        self,
        *,
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Pop up the persistent 1688 window so the user can log in once and permanently retain 1688/Taobao Cookies."""
        b_res = self._open_urls_in_persistent_browser(
            ["https://www.1688.com/"],
            platform_id="ali_1688",
            check_1688_auth=True,
            builtin_controller=builtin_controller,
        )
        return {
            **b_res,
            "message": (
                f"检测到【{b_res.get('browser_name')}】已存在 1688 登录 Cookie，可直接免登搜索同款货源"
                if b_res.get("logged_in")
                else f"已弹出【{b_res.get('browser_name')}】1688 登录专窗：请扫码登录一次，Cookie 将永久保留在本地专窗目录"
            ),
        }

    def open_product_detail_url(
        self,
        *,
        product_url: str = "",
        product_id: str = "",
        product_name: str = "",
        platform: str = "buyin",
        share_url: str = "",
        aweme_id: str = "",
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Open a product detail page (or Buyin picking square search fallback) in the persistent Cookie browser."""
        resolved_url = resolve_canonical_product_url(
            product_url=product_url,
            product_id=product_id,
            platform=platform,
            share_url=share_url,
            aweme_id=aweme_id,
        )
        if not resolved_url and product_name:
            clean_kw = clean_1688_keyword(product_name) or product_name[:20]
            plat_low = str(platform or "").lower()
            if any(k in plat_low for k in ("wechat", "weixin", "qq", "视频号")):
                resolved_url = "https://ad.qq.com/cm/optimization/recommend"
            elif any(k in plat_low for k in ("kuaishou", "jinniu", "快手")):
                resolved_url = f"https://www.kuaishou.com/search/video?searchKey={urllib.parse.quote(clean_kw)}"
            else:
                resolved_url = f"https://www.douyin.com/search/{urllib.parse.quote(clean_kw)}?type=general"
        if not resolved_url:
            raise ValueError("当前条目暂无可打开的商品或原片链接")
        b_res = self._open_urls_in_persistent_browser(
            [resolved_url],
            platform_id=platform if platform in _PLATFORM_MAP else "buyin",
            check_1688_auth=("1688.com" in resolved_url.lower()),
            builtin_controller=builtin_controller,
        )
        return {
            **b_res,
            "url": resolved_url,
        }

    # ==================== 神机同款 · 商品透视 (单品 198+ 全量带货视频深挖) ====================
    def product_insight_videos(
        self,
        *,
        product_id: str = "",
        product_name: str = "",
        platform: str = "compass",
        period: str = "7d",  # realtime | 1d | 7d | 30d
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Fetch all associated sales videos for a single product via active Compass/Buyin browser session + local radar pool."""
        pid_num = re.sub(r"\D+", "", str(product_id or ""))
        pname_clean = str(product_name or "").strip()
        live_fetched: list[dict[str, Any]] = []

        # Attempt live official session fetch if user has Compass or Buyin logged in
        if len(pid_num) >= 8:
            days_map = {"realtime": 0, "1d": 1, "7d": 7, "30d": 30}
            date_type = {"realtime": 1, "1d": 2, "7d": 21, "30d": 23}.get(period, 21)
            fetch_js = f"""(async () => {{
              const pid = {json.dumps(pid_num)};
              const host = String(location.hostname || "").toLowerCase();
              const out = [];
              try {{
                if (host.includes("buyin.jinritemai.com")) {{
                  for (let pageNo = 1; pageNo <= 3; pageNo++) {{
                    const r = await fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {{
                      method: "POST",
                      credentials: "include",
                      headers: {{ "content-type": "application/json" }},
                      body: JSON.stringify({{
                        data_module: "dynamic",
                        biz_id: pid,
                        dynamic_params: {{
                          param_type: 12,
                          sale_content_data_params: {{ content_type: "video", page_no: pageNo, page_size: 20, days: {days_map.get(period, 7)} }}
                        }}
                      }})
                    }});
                    const j = await r.json();
                    const list = (j && j.data && (j.data.video_list || j.data.list || (j.data.sale_content_data && j.data.sale_content_data.list))) || [];
                    if (!Array.isArray(list) || !list.length) break;
                    for (const v of list) {{
                      const vid = String(v.video_id || v.aweme_id || v.item_id || "");
                      if (!vid) continue;
                      out.push({{
                        aweme_id: vid,
                        title: String(v.title || v.video_title || v.desc || "{pname_clean or '带货视频'}").slice(0, 120),
                        share_url: "https://www.douyin.com/video/" + vid,
                        cover_url: String(v.cover || v.cover_url || v.video_cover || ""),
                        author_or_shop: String(v.author_name || v.nickname || ""),
                        sales_or_cost: String(v.pay_amt || v.sales_amount || v.gmv || ""),
                        play_text: String(v.play_cnt || v.vv || v.views || ""),
                        ctr_text: String(v.ctr || v.click_rate || ""),
                        orders_text: String(v.pay_cnt || v.order_cnt || ""),
                        product_id: pid,
                        product_name: {json.dumps(pname_clean)},
                        platform: "buyin"
                      }});
                    }}
                    if (list.length < 20) break;
                  }}
                }} else if (host.includes("compass.jinritemai.com")) {{
                  const url = `/compass_api/shop/product/product_rank/video_bring_good?product_id=${{encodeURIComponent(pid)}}&date_type={date_type}&page_no=1&page_size=50`;
                  const r = await fetch(url, {{ credentials: "include" }});
                  const j = await r.json();
                  const list = (j && j.data && (j.data.data_result || j.data.list || j.data.video_list)) || [];
                  if (Array.isArray(list)) {{
                    for (const v of list) {{
                      const vi = v.video_info || v;
                      const vid = String(vi.video_id || vi.aweme_id || vi.item_id || "");
                      if (!vid) continue;
                      out.push({{
                        aweme_id: vid,
                        title: String(vi.video_title || vi.title || "{pname_clean or '罗盘带货视频'}").slice(0, 120),
                        share_url: "https://www.douyin.com/video/" + vid,
                        cover_url: String(vi.cover_url || vi.video_cover || ""),
                        author_or_shop: String((v.author_info && v.author_info.nickname) || v.author_name || ""),
                        sales_or_cost: String((v.pay_amt && (v.pay_amt.format_value || v.pay_amt.value_str)) || v.pay_amt || ""),
                        play_text: String((v.watch_cnt && (v.watch_cnt.format_value || v.watch_cnt.value_str)) || v.play_cnt || ""),
                        ctr_text: String((v.click_rate && (v.click_rate.format_value || v.click_rate.value_str)) || ""),
                        orders_text: String((v.pay_combo_cnt && (v.pay_combo_cnt.format_value || v.pay_combo_cnt.value_str)) || ""),
                        product_id: pid,
                        product_name: {json.dumps(pname_clean)},
                        platform: "compass"
                      }});
                    }}
                  }}
                }}
              }} catch (_) {{}}
              return JSON.stringify(out);
            }})()"""

            prefs = self.get_browser_preferences()
            pref_b = str(prefs.get("preferred_browser") or "builtin").lower()
            if pref_b == "builtin" and callable(builtin_controller):
                st_bi = builtin_controller("radar_browser_status", {})
                bi_tabs = {str(t.get("platform_id") or ""): t for t in (st_bi.get("tabs") or []) if isinstance(t, dict)}
                for b_pid in ("compass", "buyin"):
                    if (bi_tabs.get(b_pid) or {}).get("loaded") and (bi_tabs.get(b_pid) or {}).get("logged_in"):
                        try:
                            ev = builtin_controller("radar_browser_eval", {"platform_id": b_pid, "js_code": fetch_js})
                            r2 = ev.get("result")
                            if isinstance(r2, str) and r2.startswith("["):
                                arr2 = json.loads(r2)
                                if arr2:
                                    live_fetched.extend(arr2)
                                    break
                        except Exception:
                            pass

            if not live_fetched and pref_b != "builtin":
                active_b = prefs.get("active_browser") or {}
                cdp_url = str(active_b.get("cdp_url") or f"http://127.0.0.1:{BROWSER_CDP_PORTS['edge']}")
                probe = self.probe_local_cdp(cdp_url=cdp_url)
                for t in (probe.get("tabs") or []):
                    tu = str(t.get("url") or "").lower()
                    if ("compass.jinritemai.com" in tu or "buyin.jinritemai.com" in tu) and t.get("ws_url"):
                        try:
                            raw_res = _cdp_runtime_evaluate(t["ws_url"], fetch_js, timeout=10.0, await_promise=True)
                            if isinstance(raw_res, str) and raw_res.startswith("["):
                                arr = json.loads(raw_res)
                                if arr:
                                    live_fetched.extend(arr)
                                    break
                        except Exception:
                            pass

            if not live_fetched and pref_b != "builtin" and callable(builtin_controller):
                for b_pid in ("compass", "buyin"):
                    try:
                        ev = builtin_controller("radar_browser_eval", {"platform_id": b_pid, "js_code": fetch_js})
                        r2 = ev.get("result")
                        if isinstance(r2, str) and r2.startswith("["):
                            arr2 = json.loads(r2)
                            if arr2:
                                live_fetched.extend(arr2)
                                break
                    except Exception:
                        pass

        if live_fetched:
            self.ingest_external_overlay_items({
                "source": "product_insight_api",
                "platform_guess": platform or "compass",
                "items": live_fetched,
            })

        all_items = self.list_items(platform="")["items"]
        matched: list[dict[str, Any]] = []
        kw_tokens = [tok for tok in re.split(r"[\s·|/_-]+", pname_clean) if len(tok) >= 2][:3]
        for it in all_items:
            it_pid = re.sub(r"\D+", "", str(it.get("product_id") or ""))
            it_pname = str(it.get("product_name") or "")
            it_title = str(it.get("title") or "")
            if pid_num and it_pid == pid_num:
                matched.append(it)
            elif pname_clean and (pname_clean.lower() in it_pname.lower() or pname_clean.lower() in it_title.lower()):
                matched.append(it)
            elif kw_tokens and all(tok.lower() in (it_pname + " " + it_title).lower() for tok in kw_tokens[:2]):
                matched.append(it)

        return {
            "ok": True,
            "product_id": pid_num,
            "product_name": pname_clean,
            "period": period,
            "live_api_count": len(live_fetched),
            "total": len(matched),
            "items": matched[:200],
        }

    # -------------------- Built-In Plugin Trio: Compass Index / 1688 Image Search / Qianchuan Steward --------------------
    def stage_file_for_injection(self, file_path: str | Path, ttl_sec: int = 1800) -> str:
        """Stage a local verified file under a short-lived unguessable token for browser DataTransfer injection."""
        p = Path(file_path).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"待注入本地文件不存在：{p}")
        now_m = time.monotonic()
        token = uuid.uuid4().hex + uuid.uuid4().hex[:16]
        with self._lock:
            expired = [k for k, (_, exp) in self._staged_injection_files.items() if exp < now_m]
            for k in expired:
                self._staged_injection_files.pop(k, None)
            self._staged_injection_files[token] = (p, now_m + max(60, int(ttl_sec)))
        return token

    def resolve_staged_file(self, token: str) -> Path | None:
        tok = str(token or "").strip()
        if not tok:
            return None
        now_m = time.monotonic()
        with self._lock:
            rec = self._staged_injection_files.get(tok)
            if not rec:
                return None
            p, exp = rec
            if exp < now_m or not p.is_file():
                self._staged_injection_files.pop(tok, None)
                return None
            return p

    def prepare_1688_search_image(
        self,
        *,
        image_path: str = "",
        image_url: str = "",
        video_path: str = "",
        item_id: str = "",
        pick_id: str = "",
    ) -> Path:
        """Resolve product image / cover / video keyframe into a clean RGB JPEG (<1.5MB) on D: cache for 1688 image search."""
        img_p = str(image_path or "").strip()
        img_u = str(image_url or "").strip()
        vid_p = str(video_path or "").strip()

        if pick_id and not (img_p or img_u or vid_p):
            with self._lock:
                picks, _ = self._load_self_picks()
            hit_sp = next((x for x in picks if str(x.get("pick_id") or "") == str(pick_id)), None)
            if hit_sp:
                img_u = str(hit_sp.get("cover_url") or hit_sp.get("product_cover") or "").strip()

        if item_id and not (img_p or img_u or vid_p):
            with self._lock:
                items = self._load_items()
            hit_it = next((x for x in items if str(x.get("id") or "") == str(item_id)), None)
            if hit_it:
                if hit_it.get("cover_path") and Path(str(hit_it["cover_path"])).is_file():
                    img_p = str(hit_it["cover_path"])
                img_u = img_u or str(hit_it.get("product_cover") or hit_it.get("cover_url") or "").strip()
                vid_p = vid_p or str(hit_it.get("local_video_path") or hit_it.get("uncut_output_path") or "").strip()

        cache_dir = (self.store.root / "cache" / "sourcing_1688").resolve()
        cache_dir.mkdir(parents=True, exist_ok=True)
        seed_str = f"{img_p}|{img_u}|{vid_p}|{item_id}|{pick_id}"
        digest = hashlib.sha1(seed_str.encode("utf-8", errors="ignore")).hexdigest()[:16]
        out_jpg = cache_dir / f"s1688_{digest}.jpg"
        if out_jpg.is_file() and out_jpg.stat().st_size > 256:
            return out_jpg

        raw_bytes: bytes = b""
        if img_p and Path(img_p).is_file():
            raw_bytes = Path(img_p).read_bytes()
        elif img_u.startswith("data:image/"):
            b64_part = img_u.split(",", 1)[1] if "," in img_u else ""
            if b64_part:
                raw_bytes = base64.b64decode(b64_part)
        elif img_u.startswith(("http://", "https://")):
            sess = _make_http_session(bypass_proxy=_should_bypass_proxy_for_url(img_u))
            try:
                referer = "https://www.douyin.com/"
                if "kwaicdn" in img_u or "kwimgs" in img_u or "yximgs" in img_u:
                    referer = "https://www.kuaishou.com/"
                elif "qq.com" in img_u or "qpic.cn" in img_u or "mmecimage" in img_u:
                    referer = "https://channels.weixin.qq.com/"
                resp = sess.get(
                    img_u,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0", "Referer": referer},
                    timeout=10.0,
                )
                resp.raise_for_status()
                raw_bytes = resp.content
            finally:
                sess.close()

        if not raw_bytes and vid_p and Path(vid_p).is_file():
            extract_thumbnail(Path(vid_p), out_jpg, timestamp=1.0)
            if out_jpg.is_file() and out_jpg.stat().st_size > 256:
                return out_jpg

        if not raw_bytes:
            raise ValueError("未能获取到可用于 1688 识图的商品主图或视频封面（请先确保商品有封面图或已下载视频）")

        try:
            from PIL import Image

            with Image.open(io.BytesIO(raw_bytes)) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((1080, 1080))
                rgb.save(out_jpg, format="JPEG", quality=88, optimize=True)
        except Exception:
            tmp_in = cache_dir / f"raw_{digest}.bin"
            tmp_in.write_bytes(raw_bytes)
            try:
                run_ffmpeg(["-y", "-i", str(tmp_in), "-frames:v", "1", "-q:v", "3", str(out_jpg)])
            finally:
                tmp_in.unlink(missing_ok=True)

        if not out_jpg.is_file() or out_jpg.stat().st_size < 200:
            raise ValueError("商品图片转码 JPEG 失败，无法提交 1688 识图")
        return out_jpg

    def search_1688_by_image(
        self,
        *,
        image_path: str = "",
        image_url: str = "",
        video_path: str = "",
        item_id: str = "",
        pick_id: str = "",
        fallback_keyword: str = "",
        open_browser: bool = True,
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Prepare clean product JPEG and inject directly into 1688's persistent Cookie-retaining image search (`拍立淘/同款货源`)."""
        ctrl = builtin_controller or (self._builtin_controller_getter() if callable(self._builtin_controller_getter) else None)
        jpg_path = self.prepare_1688_search_image(
            image_path=image_path,
            image_url=image_url,
            video_path=video_path,
            item_id=item_id,
            pick_id=pick_id,
        )
        jpg_b64 = base64.b64encode(jpg_path.read_bytes()).decode("ascii")
        clean_kw = clean_1688_keyword(fallback_keyword) if fallback_keyword else ""
        upload_js = build_1688_image_upload_js(jpg_b64, filename=jpg_path.name, fallback_keyword=clean_kw)

        if not open_browser:
            return {
                "ok": True,
                "image_path": str(jpg_path),
                "size_bytes": jpg_path.stat().st_size,
                "fallback_keyword": clean_kw,
                "opened": False,
            }

        prefs = self.get_browser_preferences()
        pref_id = str(prefs.get("preferred_browser") or "builtin").strip().lower()

        if pref_id == "builtin" and callable(ctrl):
            res_bi = ctrl(
                "radar_browser_1688_image_search",
                {
                    "image_path": str(jpg_path),
                    "js_code": upload_js,
                    "fallback_keyword": clean_kw,
                    "show_window": True,
                },
            )
            need_login = bool(res_bi.get("need_1688_login"))
            msg = (
                "已打开内置 1688 常驻标签并挂载商品图：首次使用请先扫码登录 1688（Cookie 永久保存），登录成功后将自动上传该图搜源头同款！"
                if need_login
                else "已在内置 1688 常驻标签自动上传商品图匹配源头工厂同款货源！"
            )
            return {
                "ok": True,
                "opened": True,
                "browser": "builtin",
                "need_1688_login": need_login,
                "image_path": str(jpg_path),
                "message": msg,
            }

        # External Chromium (Edge / Chrome) CDP fallback
        launched = self.launch_system_browser(platform_id="ali_1688", url="https://www.1688.com/", enable_autopilot=False)
        cdp_url = str(launched.get("cdp_url") or "")
        injected = False
        if cdp_url:
            time.sleep(0.9)
            probe = self.probe_local_cdp(cdp_url=cdp_url)
            tab = _pick_best_platform_tab(probe.get("tabs") or [], ("1688.com",))
            if tab and tab.get("ws_url"):
                try:
                    _cdp_runtime_evaluate(tab["ws_url"], upload_js, timeout=8.0, await_promise=True)
                    injected = True
                except Exception:
                    injected = False
        return {
            "ok": True,
            "opened": True,
            "browser": pref_id,
            "injected": injected,
            "image_path": str(jpg_path),
            "message": "已在持久化专窗打开 1688 并自动注入商品图片搜索同款货源！",
        }

    def get_qianchuan_upload_queue(self) -> dict[str, Any]:
        with self._lock:
            valid: list[dict[str, Any]] = []
            for entry in self._qianchuan_upload_queue:
                p = Path(str(entry.get("path") or ""))
                if p.is_file():
                    tok = self.stage_file_for_injection(p, ttl_sec=2400)
                    valid.append({
                        "name": p.name,
                        "path": str(p),
                        "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                        "token": tok,
                    })
            self._qianchuan_upload_queue = valid
        return {"ok": True, "count": len(valid), "videos": valid}

    def _ensure_qianchuan_valid_geometry(self, video_path: Path) -> tuple[Path, bool]:
        """Auto-repair non-standard dimensions/aspect ratios via 1.01x scale+crop (`TraceRepair` parity) so Qianchuan never rejects."""
        try:
            import math
            from .media_engine import probe_media, run_ffmpeg

            info = probe_media(video_path)
            w = int(info.get("width") or 0)
            h = int(info.get("height") or 0)
            if w <= 0 or h <= 0:
                return video_path, False
            ar = w / float(h)
            valid_9_16 = abs(ar - (9.0 / 16.0)) <= 0.035 and w >= 720 and h >= 1280 and (w % 2 == 0) and (h % 2 == 0)
            valid_16_9 = abs(ar - (16.0 / 9.0)) <= 0.035 and w >= 1280 and h >= 720 and (w % 2 == 0) and (h % 2 == 0)
            valid_1_1 = abs(ar - 1.0) <= 0.025 and w >= 800 and h >= 800 and (w % 2 == 0) and (h % 2 == 0)
            if valid_9_16 or valid_16_9 or valid_1_1:
                return video_path, False

            portrait = h >= w
            tw, th = (1080, 1920) if portrait else (1920, 1080)
            zw, zh = ((int(math.ceil(tw * 1.01)) // 2) * 2), ((int(math.ceil(th * 1.01)) // 2) * 2)
            rep_dir = (self.store.root / "qc_geometry_repair_cache").resolve()
            rep_dir.mkdir(parents=True, exist_ok=True)
            sig = hashlib.sha1(f"{video_path}:{video_path.stat().st_size}:{int(video_path.stat().st_mtime)}".encode("utf-8")).hexdigest()[:8]
            out_rep = rep_dir / f"{video_path.stem}_千川修复_{tw}x{th}_{sig}.mp4"
            if out_rep.is_file() and out_rep.stat().st_size > 1024:
                return out_rep, True
            vf_expr = f"scale={zw}:{zh}:force_original_aspect_ratio=increase:flags=lanczos,crop={tw}:{th},setsar=1,format=yuv420p"
            run_ffmpeg(
                [
                    "-y",
                    "-i", str(video_path),
                    "-vf", vf_expr,
                    "-map", "0:V:0",
                    "-map", "0:a?",
                    "-c:v", "libx264",
                    "-preset", "veryfast",
                    "-crf", "19",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac",
                    "-b:a", "160k",
                    "-movflags", "+faststart",
                    str(out_rep),
                ],
                timeout=300.0,
            )
            if out_rep.is_file() and out_rep.stat().st_size > 1024:
                return out_rep, True
        except Exception:
            pass
        return video_path, False

    def push_videos_to_qianchuan(
        self,
        video_paths: list[str] | None = None,
        *,
        open_browser: bool = True,
        auto_repair_geometry: bool = True,
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Stage local fission/clone MP4/MOV outputs (auto-repairing non-compliant dimensions at 1.01x) and open Qianchuan uploader."""
        ctrl = builtin_controller or (self._builtin_controller_getter() if callable(self._builtin_controller_getter) else None)
        cand_paths: list[Path] = []
        for raw_p in (video_paths or []):
            s = str(raw_p or "").strip()
            if s and Path(s).is_file() and Path(s).suffix.lower() in (".mp4", ".mov", ".m4v"):
                rp = Path(s).resolve()
                if rp not in cand_paths:
                    cand_paths.append(rp)

        if not cand_paths:
            # Auto-discover latest exported fission / clone videos under OUTPUTS
            for sub in ("一刀不剪裂变", "成片导出", "多商品极速混剪"):
                d = (OUTPUTS / sub).resolve()
                if d.is_dir():
                    recent = sorted(
                        (f for f in d.rglob("*") if f.is_file() and f.suffix.lower() in (".mp4", ".mov")),
                        key=lambda x: x.stat().st_mtime,
                        reverse=True,
                    )
                    for f in recent[:12]:
                        if f not in cand_paths:
                            cand_paths.append(f)
                        if len(cand_paths) >= 12:
                            break
                if len(cand_paths) >= 12:
                    break

        if not cand_paths:
            raise ValueError("未找到可推送的本地 MP4/MOV 成片（请先在一刀不剪导出裂变成片后再推送千川）")

        cand_paths = cand_paths[:50]
        queued: list[dict[str, Any]] = []
        repaired_cnt = 0
        for p in cand_paths:
            eff_p, was_repaired = self._ensure_qianchuan_valid_geometry(p) if auto_repair_geometry else (p, False)
            if was_repaired:
                repaired_cnt += 1
            tok = self.stage_file_for_injection(eff_p, ttl_sec=2400)
            queued.append({
                "name": eff_p.name,
                "path": str(eff_p),
                "orig_path": str(p),
                "repaired": was_repaired,
                "size_mb": round(eff_p.stat().st_size / (1024 * 1024), 2),
                "token": tok,
            })
        with self._lock:
            self._qianchuan_upload_queue = queued

        if not open_browser:
            return {"ok": True, "opened": False, "count": len(queued), "repaired_count": repaired_cnt, "videos": queued}

        prefs = self.get_browser_preferences()
        pref_id = str(prefs.get("preferred_browser") or "builtin").strip().lower()
        open_js = f"window.__GUASHOP_QC_OPEN_UPLOADER__ && window.__GUASHOP_QC_OPEN_UPLOADER__({json.dumps({'videos': queued}, ensure_ascii=False)});"

        if pref_id == "builtin" and callable(ctrl):
            res_bi = ctrl(
                "radar_browser_qianchuan_push",
                {
                    "video_paths": [x["path"] for x in queued],
                    "js_code": open_js,
                    "show_window": True,
                },
            )
            return {
                "ok": True,
                "opened": True,
                "browser": "builtin",
                "count": len(queued),
                "videos": queued,
                "need_login": bool(res_bi.get("need_login")),
                "message": f"已将 {len(queued)} 条裂变成片挂载至内置千川直传通道，并在千川页面弹出「一键填入全部成片」面板！",
            }

        launched = self.launch_system_browser(platform_id="qianchuan", url="https://qianchuan.jinritemai.com/", enable_autopilot=False)
        cdp_url = str(launched.get("cdp_url") or "")
        auto_filled = 0
        if cdp_url:
            time.sleep(0.8)
            probe = self.probe_local_cdp(cdp_url=cdp_url)
            tab = _pick_best_platform_tab(probe.get("tabs") or [], ("qianchuan.jinritemai.com",))
            if tab and tab.get("ws_url"):
                try:
                    self._install_api_hook_on_tab(tab["ws_url"])
                    _cdp_runtime_evaluate(tab["ws_url"], open_js, timeout=6.0)
                    # If user already has the '上传视频' drawer open on this tab, fill immediately via C++ CDP!
                    fill_r = self.fill_qianchuan_upload_via_cdp(ws_url=tab["ws_url"])
                    auto_filled = int(fill_r.get("filled") or 0)
                except Exception:
                    pass
        return {
            "ok": True,
            "opened": True,
            "browser": pref_id,
            "count": len(queued),
            "filled": auto_filled,
            "videos": queued,
            "message": (
                f"已通过浏览器内核通道直接将 {auto_filled} 条裂变成片填入千川「上传视频」列表！"
                if auto_filled > 0
                else f"已将 {len(queued)} 条成片同步至千川页面外挂推送助手（打开「上传视频」抽屉点「一键填入全部成片」即可秒填）！"
            ),
        }

    def fill_qianchuan_upload_via_cdp(
        self,
        payload: dict[str, Any] | None = None,
        *,
        ws_url: str = "",
        page_url: str = "",
    ) -> dict[str, Any]:
        """Inject queued local fission MP4/MOV paths into Qianchuan's `<input type='file'>` via C++ CDP `DOM.setFileInputFiles` (piercing all iframes & Shadow DOMs, 0 CSP, 0 file dialog)."""
        q_info = self.get_qianchuan_upload_queue()
        file_paths = [str(Path(v["path"]).resolve()) for v in (q_info.get("videos") or []) if v.get("path") and Path(str(v["path"])).is_file()]
        if not file_paths:
            return {"ok": False, "filled": 0, "error": "当前千川待推送成片队列为空"}

        target_ws = str(ws_url or "").strip()
        if not target_ws:
            for cdp_port in (BROWSER_CDP_PORTS["edge"], BROWSER_CDP_PORTS["chrome"], BROWSER_CDP_PORTS["custom"]):
                if not self._is_local_tcp_port_open(cdp_port):
                    continue
                probe = self.probe_local_cdp(cdp_url=f"http://127.0.0.1:{cdp_port}")
                if not probe.get("connected"):
                    continue
                tab = _pick_best_platform_tab(probe.get("tabs") or [], ("qianchuan.jinritemai.com",))
                if tab and tab.get("ws_url"):
                    target_ws = str(tab["ws_url"])
                    break
        if not target_ws:
            return {"ok": False, "filled": 0, "error": "未检测到已连接的巨量千川浏览器标签页"}

        def _find_file_input_backend_nodes() -> list[tuple[int, int]]:
            """Return sorted `(priority, backendNodeId)` across full C++-pierced DOM (`depth=-1, pierce=True`)."""
            doc_res = _cdp_command(target_ws, "DOM.getDocument", {"depth": -1, "pierce": True}, timeout=5.0)
            root_node = (doc_res or {}).get("root") or {}
            hits: list[tuple[int, int]] = []

            def _walk(node: Any) -> None:
                if not isinstance(node, dict):
                    return
                n_name = str(node.get("nodeName") or "").upper()
                b_id = int(node.get("backendNodeId") or 0)
                if n_name == "INPUT" and b_id > 0:
                    raw_attrs = node.get("attributes") or []
                    attr_map = {str(raw_attrs[i]).lower(): str(raw_attrs[i + 1]) for i in range(0, len(raw_attrs) - 1, 2)}
                    if attr_map.get("type", "").lower() == "file":
                        acc = attr_map.get("accept", "").lower()
                        is_marked = attr_map.get("data-gs-qc-target") == "1"
                        if is_marked:
                            prio = 0
                        elif any(k in acc for k in ("video", "mp4", "mov", "avi", "mpeg", "quicktime")):
                            prio = 1
                        elif not acc or "*" in acc:
                            prio = 2
                        else:
                            prio = 3
                        if prio <= 2:
                            hits.append((prio, b_id))
                for key in ("children", "shadowRoots"):
                    for ch in (node.get(key) or []):
                        _walk(ch)
                if isinstance(node.get("contentDocument"), dict):
                    _walk(node["contentDocument"])

            _walk(root_node)
            hits.sort(key=lambda x: x[0])
            return hits

        prep_js = r"""(async () => {
          if (typeof window.__GUASHOP_PREPARE_QC_INPUT__ === "function") {
            return await window.__GUASHOP_PREPARE_QC_INPUT__();
          }
          return false;
        })()"""

        candidates = _find_file_input_backend_nodes()
        if not candidates:
            # Ask top frame and any Qianchuan sub-iframes to mount the lazy upload input (suppressing OS dialog!)
            try:
                _cdp_runtime_evaluate(target_ws, prep_js, timeout=3.0, await_promise=True)
            except Exception:
                pass
            try:
                _cdp_evaluate_child_frames(
                    target_ws,
                    r"""(() => {
                      const cands = Array.from(document.querySelectorAll('span, a, button, label, [class*="upload-trigger"], [class*="upload-drag"], [class*="arco-upload"], [class*="byted-upload"]'));
                      const tr = cands.find((el) => /^(点击上传|点击或拖拽上传|选择视频|选择本地视频)$/.test(String(el.textContent || '').trim()))
                        || cands.find((el) => /(upload-drag|arco-upload-trigger|byted-upload-trigger)/i.test(String(el.className || '')));
                      if (!tr) return false;
                      const orig = HTMLInputElement.prototype.click;
                      HTMLInputElement.prototype.click = function () {
                        if (this && String(this.type || '').toLowerCase() === 'file') {
                          this.setAttribute('multiple', 'multiple');
                          this.setAttribute('data-gs-qc-target', '1');
                          if (!this.isConnected && document.body) {
                            this.style.cssText = 'position:fixed;left:-9999px;top:-9999px;width:1px;height:1px;opacity:0;';
                            document.body.appendChild(this);
                          }
                          return;
                        }
                        return orig.apply(this, arguments);
                      };
                      try { tr.click(); } finally { setTimeout(() => { HTMLInputElement.prototype.click = orig; }, 220); }
                      return true;
                    })()""",
                    domain_hints=("jinritemai.com", "oceanengine.com"),
                    timeout=3.5,
                )
                time.sleep(0.25)
            except Exception:
                pass
            candidates = _find_file_input_backend_nodes()

        if not candidates:
            return {"ok": False, "filled": 0, "error": "当前页面尚未打开千川「上传视频」抽屉"}

        chosen_backend_id = candidates[0][1]
        _cdp_set_multiple_and_files_single_session(
            target_ws,
            chosen_backend_id,
            file_paths,
            timeout=9.0,
        )
        # Update Shadow-DOM status text inside Edge/Chrome immediately
        try:
            _cdp_runtime_evaluate(
                target_ws,
                f"""(() => {{
                  const host = document.getElementById("guashop-shadow-hud-host");
                  const root = host && host.shadowRoot ? host.shadowRoot : host;
                  const st = root && root.querySelector ? root.querySelector("#gsQcUpStatus") : null;
                  if (st) st.textContent = "已通过浏览器内核通道一键填入 {len(file_paths)} 条裂变成片！请在页面上传列表确认提交。";
                }})()""",
                timeout=2.0,
            )
        except Exception:
            pass
        return {"ok": True, "filled": len(file_paths), "files": file_paths}

    def trigger_browser_video_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Handle inline `[复刻]` / `[裂变]` clicks inside Edge/Chrome/Built-in Browser:
        ingest the exact video item, activate the desktop app window, and jump straight into 1:1 Clone or Uncut Fission!"""
        raw_act = str((payload or {}).get("target_action") or (payload or {}).get("action") or "clone").strip().lower()
        if raw_act == "rearm_builtin_qc_upload":
            ctrl = self._builtin_controller_getter() if callable(self._builtin_controller_getter) else None
            q_info = self.get_qianchuan_upload_queue()
            v_paths = [str(v["path"]) for v in (q_info.get("videos") or []) if v.get("path")]
            if callable(ctrl) and v_paths:
                try:
                    ctrl("radar_browser_qianchuan_push", {"video_paths": v_paths, "js_code": "", "show_window": False})
                except Exception:
                    pass
            return {"ok": True, "rearmed": len(v_paths)}

        if raw_act in ("preview", "play", "builtin_play_video"):
            act = "preview"
        elif raw_act in ("fission", "uncut"):
            act = "fission"
        else:
            act = "clone"
        raw_item = payload.get("item") if isinstance((payload or {}).get("item"), dict) else dict(payload or {})
        page_u = str((payload or {}).get("page_url") or "")
        plat_g = str((payload or {}).get("platform") or "auto")

        ing = self.ingest_sniffed_items(
            {"page_url": page_u, "platform_guess": plat_g, "items": [raw_item]},
            platform=plat_g if plat_g in _PLATFORM_MAP else "auto",
        )
        aid = str(raw_item.get("aweme_id") or "").strip()
        vid_u = str(raw_item.get("video_url") or "").strip()
        shr_u = str(raw_item.get("share_url") or "").strip()
        cov_u = str(raw_item.get("cover_url") or "").strip()
        tit_s = str(raw_item.get("title") or "榜单爆款视频").strip()

        matched_rec: dict[str, Any] | None = None
        for cand in self._load_items():
            if aid and str(cand.get("aweme_id") or "") == aid:
                matched_rec = cand
                break
            if vid_u and str(cand.get("video_url") or "") == vid_u:
                matched_rec = cand
                break
            if shr_u and str(cand.get("share_url") or "") == shr_u:
                matched_rec = cand
                break
            if tit_s and len(tit_s) >= 5 and str(cand.get("title") or "") == tit_s:
                matched_rec = cand
                break

        item_id = str((matched_rec or {}).get("id") or "")
        local_p = str((matched_rec or {}).get("local_video_path") or "")
        eff_vid_u = str((matched_rec or {}).get("video_url") or vid_u or (matched_rec or {}).get("share_url") or shr_u)
        eff_shr_u = str((matched_rec or {}).get("share_url") or shr_u)
        eff_cov_u = str((matched_rec or {}).get("cover_path") or (matched_rec or {}).get("cover_url") or cov_u)
        eff_dec_k = str((matched_rec or {}).get("decode_key") or raw_item.get("decode_key") or "")
        eff_title = str((matched_rec or {}).get("title") or tit_s)

        if callable(self.emit_event):
            try:
                if act == "preview":
                    self.emit_event(
                        {
                            "type": "builtin_native_video_preview",
                            "data": {
                                "item_id": item_id,
                                "platform": str((matched_rec or {}).get("platform") or (plat_g if plat_g in _PLATFORM_MAP else "")),
                                "platform_label": str((matched_rec or {}).get("platform_label") or "内置浏览器高清播放"),
                                "source_module": "radar",
                                "title": eff_title,
                                "video_path": local_p if (local_p and Path(local_p).is_file()) else "",
                                "video_url": eff_vid_u,
                                "share_url": eff_shr_u,
                                "cover_url": eff_cov_u,
                                "decode_key": eff_dec_k,
                            },
                        }
                    )
                    return {
                        "ok": True,
                        "action": act,
                        "item_id": item_id,
                        "title": eff_title,
                        "message": f"已唤起 GPU 原画播放器秒播：{eff_title[:24]}",
                    }
                self.emit_event({"type": "activate_main_window", "data": {"mode": "clone" if act == "clone" else "uncut_fission"}})
                self.emit_event({"type": "radar_sniffed", "data": {"added": int(ing.get("added") or 0), "total": int(ing.get("total") or 0), "source": "browser_inline_btn"}})
                self.emit_event(
                    {
                        "type": "native_preview_action",
                        "data": {
                            "action": act,
                            "source_module": "browser_inline_btn",
                            "item_id": item_id,
                            "title": eff_title,
                            "local_path": local_p if (local_p and Path(local_p).is_file()) else "",
                            "video_url": eff_vid_u,
                            "share_url": eff_shr_u,
                            "cover_url": eff_cov_u,
                            "decode_key": eff_dec_k,
                        },
                    }
                )
            except Exception:
                pass
        return {
            "ok": True,
            "action": act,
            "item_id": item_id,
            "title": eff_title,
            "message": f"已送入主程序「{'1:1 爆款复刻' if act == 'clone' else '一刀不剪 · 1改N裂变'}」：《{eff_title[:22]}》",
        }

    def open_qianchuan_waste_cleaner(
        self,
        *,
        open_browser: bool = True,
        builtin_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Open Qianchuan persistent tab and launch the injected Waste-Material Scanner & Batch Cleaner drawer."""
        ctrl = builtin_controller or (self._builtin_controller_getter() if callable(self._builtin_controller_getter) else None)
        cleaner_js = "window.__GUASHOP_QC_OPEN_CLEANER__ && window.__GUASHOP_QC_OPEN_CLEANER__();"
        if not open_browser:
            return {"ok": True, "opened": False}
        prefs = self.get_browser_preferences()
        pref_id = str(prefs.get("preferred_browser") or "builtin").strip().lower()
        if pref_id == "builtin" and callable(ctrl):
            ctrl(
                "radar_browser_qianchuan_cleaner",
                {"js_code": cleaner_js, "show_window": True},
            )
            return {
                "ok": True,
                "opened": True,
                "browser": "builtin",
                "message": "已打开内置千川常驻页并唤起「瓜瓜千川废片管家」（支持低效/搬运/0消耗一键勾选与二次确认清理）！",
            }
        launched = self.launch_system_browser(platform_id="qianchuan", url="https://qianchuan.jinritemai.com/", enable_autopilot=False)
        cdp_url = str(launched.get("cdp_url") or "")
        if cdp_url:
            time.sleep(0.8)
            probe = self.probe_local_cdp(cdp_url=cdp_url)
            tab = _pick_best_platform_tab(probe.get("tabs") or [], ("qianchuan.jinritemai.com",))
            if tab and tab.get("ws_url"):
                try:
                    self._install_api_hook_on_tab(tab["ws_url"])
                    _cdp_runtime_evaluate(tab["ws_url"], cleaner_js, timeout=6.0)
                except Exception:
                    pass
        return {
            "ok": True,
            "opened": True,
            "browser": pref_id,
            "message": "已在千川专窗唤起「瓜瓜千川废片管家」！",
        }


def _parse_compass_number(raw: Any) -> float:
    if isinstance(raw, (int, float)):
        return float(raw) if raw > 0 else 0.0
    s = str(raw or "").replace(",", "").strip()
    if not s or any(ch in s for ch in ("%", ":", "：")) or re.match(r"^\d{10,}$", s):
        return 0.0
    m = re.match(r"^([+-]?\d+(?:\.\d+)?)\s*([万亿wWkK])?$", s)
    if not m:
        return 0.0
    val = float(m.group(1))
    if val <= 0:
        return 0.0
    unit = (m.group(2) or "").lower()
    if unit in ("万", "w"):
        val *= 10000.0
    elif unit == "亿":
        val *= 100000000.0
    elif unit == "k":
        val *= 1000.0
    return val


def _format_cn_compact(val: float, prefix: str = "", suffix: str = "") -> str:
    if val >= 100000000.0:
        s = f"{val / 100000000.0:.2f}".rstrip("0").rstrip(".")
        return f"{prefix}{s}亿{suffix}"
    if val >= 10000.0:
        s = f"{val / 10000.0:.2f}".rstrip("0").rstrip(".")
        return f"{prefix}{s}万{suffix}"
    if val >= 100.0:
        return f"{prefix}{int(round(val)):,}{suffix}"
    return f"{prefix}{round(val, 1)}{suffix}"


def convert_compass_index(
    index_value: Any,
    kind: str = "gmv",
    unit_price: Any = 0.0,
    scale_factor: float = 1.0,
) -> dict[str, Any]:
    """Deterministic Douyin E-Commerce Compass (`抖音电商罗盘`) encrypted index converter."""
    idx = _parse_compass_number(index_value)
    if idx <= 0 or idx > 50_000_000:
        return {"ok": False, "index": 0.0, "kind": kind, "value": 0.0, "text": ""}
    scale = float(scale_factor) if 0.2 < float(scale_factor or 1.0) < 4.0 else 1.0
    k = str(kind or "gmv").strip().lower()
    if k in ("sales", "order", "销量", "订单"):
        cnt = max(1, int(round(max(idx * 0.18, 0.018 * (idx ** 1.56)) * scale)))
        return {"ok": True, "index": idx, "kind": "sales", "value": cnt, "text": f"≈{_format_cn_compact(cnt, '', '单')}"}
    if k in ("flow", "pv", "流量", "曝光"):
        pv = max(1, int(round(max(idx * 1.2, 0.12 * (idx ** 1.62)) * scale)))
        return {"ok": True, "index": idx, "kind": "flow", "value": pv, "text": f"≈{_format_cn_compact(pv, '', '曝光')}"}
    if k in ("popularity", "pop", "人气", "互动"):
        pop = max(1, int(round(max(idx * 0.6, 0.045 * (idx ** 1.52)) * scale)))
        return {"ok": True, "index": idx, "kind": "popularity", "value": pop, "text": f"≈{_format_cn_compact(pop, '', '人气')}"}
    if k in ("search", "搜索", "看后搜"):
        srch = max(1, int(round(max(idx * 0.8, 0.065 * (idx ** 1.55)) * scale)))
        return {"ok": True, "index": idx, "kind": "search", "value": srch, "text": f"≈{_format_cn_compact(srch, '', '搜索')}"}

    yuan = max(idx * 0.85, 0.036 * (idx ** 1.68)) * scale
    price = 0.0
    if unit_price:
        mp = re.search(r"(\d+(?:\.\d+)?)", str(unit_price).replace(",", ""))
        if mp:
            price = float(mp.group(1))
    gmv_txt = _format_cn_compact(yuan, "¥", "")
    if 1.0 <= price <= 50000.0 and yuan >= price:
        orders = max(1, int(round(yuan / price)))
        return {
            "ok": True,
            "index": idx,
            "kind": "gmv",
            "value": round(yuan, 2),
            "orders": orders,
            "text": f"≈{gmv_txt} (约{_format_cn_compact(orders, '', '单')})",
        }
    return {"ok": True, "index": idx, "kind": "gmv", "value": round(yuan, 2), "text": f"≈{gmv_txt}"}


def enrich_compass_index_text(text: str, unit_price: Any = "") -> str:
    """Automatically append converted GMV/Order/Flow estimate to raw Compass index strings like `成交指数 4,280`."""
    raw = str(text or "").strip()
    if not raw or "指数" not in raw or "≈" in raw:
        return raw

    def _repl(m: re.Match[str]) -> str:
        lbl = m.group(1)
        num_s = m.group(2)
        if any(w in lbl for w in ("销量", "订单", "件数")):
            kind = "sales"
        elif any(w in lbl for w in ("流量", "曝光", "观看", "播放")):
            kind = "flow"
        elif any(w in lbl for w in ("人气", "互动", "热度")):
            kind = "popularity"
        elif any(w in lbl for w in ("搜索", "看后搜")):
            kind = "search"
        else:
            kind = "gmv"
        conv = convert_compass_index(num_s, kind=kind, unit_price=unit_price)
        if conv.get("ok") and conv.get("text"):
            return f"{m.group(0)} ({conv['text']})"
        return m.group(0)

    return re.sub(
        r"((?:成交|交易|结算|销售额|GMV|销量|订单|件数|流量|曝光|观看|播放|人气|互动|热度|搜索|看后搜)指数)\s*[:：]?\s*([\d,]+(?:\.\d+)?\s*[万亿wWkK]?)",
        _repl,
        raw,
        flags=re.I,
    )


def build_1688_image_upload_js(
    jpg_b64: str,
    filename: str = "guashop_1688_search.jpg",
    fallback_keyword: str = "",
) -> str:
    """Build self-contained JavaScript injected into `1688.com` to upload a product JPEG into 1688's native image search (`拍立淘 / 以图搜款`)."""
    payload_json = json.dumps(
        {"b64": jpg_b64, "name": filename or "guashop_1688_search.jpg", "kw": fallback_keyword or ""},
        ensure_ascii=False,
    )
    return f"""(async () => {{
      const CFG = {payload_json};
      try {{
        let banner = document.getElementById("guashop-1688-img-banner");
        if (!banner && document.body) {{
          banner = document.createElement("div");
          banner.id = "guashop-1688-img-banner";
          banner.style.cssText = "position:fixed;top:14px;left:50%;transform:translateX(-50%);z-index:2147483645;display:flex;align-items:center;gap:10px;padding:9px 16px;border-radius:999px;background:rgba(15,23,42,0.95);border:1.5px solid #38BDF8;color:#F0F9FF;font-family:'Microsoft YaHei',sans-serif;font-size:12.5px;font-weight:700;box-shadow:0 8px 24px rgba(15,23,42,0.32);";
          document.body.appendChild(banner);
        }}
        const setMsg = (txt, showManualBtn, fileInp) => {{
          if (!banner) return;
          banner.textContent = "";
          const sp = document.createElement("span");
          sp.textContent = String(txt || "");
          banner.appendChild(sp);
          if (showManualBtn && fileInp) {{
            const btn = document.createElement("button");
            btn.type = "button";
            btn.textContent = "点击此处一键填入商品图";
            btn.style.cssText = "height:26px;padding:0 11px;border:none;border-radius:999px;background:#0284C7;color:#FFF;font-weight:700;font-size:11.5px;cursor:pointer;";
            btn.onclick = () => {{ try {{ fileInp.click(); }} catch (_) {{}} }};
            banner.appendChild(btn);
          }}
        }};
        setMsg("瓜瓜 1688 识图引擎：正在等待 1688 搜索栏就绪并自动上传商品原图...", false, null);

        const bin = atob(CFG.b64);
        const u8 = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
        const fileObj = new File([u8], CFG.name, {{ type: "image/jpeg", lastModified: Date.now() }});

        const findImageInput = () => {{
          const direct = document.querySelector(
            'input[aria-label="以图搜款"], input.beacon-upload-input, input[class*="overlay--"], input.image-file-reader-wrapper, .cgf-image-search-panel input[type="file"]'
          );
          if (direct) return direct;
          const all = Array.from(document.querySelectorAll('input[type="file"]'));
          return all.find((el) => /image|jpg|jpeg|png|webp/i.test(String(el.getAttribute("accept") || ""))) || all[0] || null;
        }};

        const openImagePanelIfPresent = () => {{
          const openBtn = document.querySelector(
            '[class*="imageSearchBtn"], button.cgf-search-input__image-btn, [data-tracker="imgPanelOpen.search"], [class*="camera"], [class*="img-search"], [class*="image-search"], [class*="pic-search"], [data-spm*="camera"]'
          );
          const popover = document.querySelector(".cgf-image-search-popover");
          if (openBtn && (!popover || popover.style.display === "none")) {{
            try {{ openBtn.click(); return true; }} catch (_) {{}}
          }}
          return false;
        }};

        // Wait up to ~11.5s for 1688 pc-home2025/2026a/2026b React 18 CSR hydration + lazy-loaded upload chunk (0ms when already loaded!)
        let inp = findImageInput();
        for (let attempt = 0; attempt < 46 && !inp; attempt++) {{
          if (attempt % 3 === 1) openImagePanelIfPresent();
          await new Promise((r) => setTimeout(r, 250));
          inp = findImageInput();
        }}

        // If 1688 2026 image panel exists and is still collapsed, ensure it is expanded and give lazy chunk up to 1.4s to mount input[type=file]
        if (!inp) {{
          openImagePanelIfPresent();
          for (let k = 0; k < 6 && !inp; k++) {{
            await new Promise((r) => setTimeout(r, 240));
            inp = findImageInput();
          }}
        }}

        if (inp && typeof DataTransfer !== "undefined") {{
          const dt = new DataTransfer();
          dt.items.add(fileObj);
          try {{ if (inp._valueTracker) inp._valueTracker.setValue(""); }} catch (_) {{}}
          inp.files = dt.files;
          inp.dispatchEvent(new Event("input", {{ bubbles: true }}));
          inp.dispatchEvent(new Event("change", {{ bubbles: true }}));
          setMsg("商品图已填入 1688 识图框，正在自动提交搜索源头同款...", false, null);

          // Wait for 1688 2026 upload preview (`beacon-upload-item--done` or explicit image confirm button) then auto-click `搜索图片`!
          // Strictly NEVER click `#alisearch-form` text search (`textSearch.search` / `searchBtn--`) to prevent hotword pollution!
          let submitted = false;
          for (let w = 0; w < 22; w++) {{
            await new Promise((r) => setTimeout(r, 220));
            if (location.href !== "https://www.1688.com/" && !/www\\.1688\\.com\\/?(\\?|$)/.test(location.href)) {{
              submitted = true;
              break;
            }}
            const imgConfirmBtn = document.querySelector(
              'button.cgf-image-search-panel__confirm-btn, button[data-tracker="imageSearch.search"]'
            ) || Array.from(document.querySelectorAll("button, [role='button']")).find((b) => {{
              const t = String(b.textContent || "").trim();
              return t === "搜索图片" || t === "搜同款" || t === "立即识图";
            }});
            const uploadDone = document.querySelector(".beacon-upload-item--done");
            if (imgConfirmBtn && (uploadDone || w >= 6) && !imgConfirmBtn.disabled) {{
              imgConfirmBtn.click();
              submitted = true;
              break;
            }}
          }}

          const hasDataThumb = Array.from(document.querySelectorAll('.cgf-home-search-input__search-container img')).some((i) => String(i.src || "").startsWith("data:image"));
          setMsg("已自动上传商品图至 1688 识图框（首次使用如未登录请点右上角扫码登录一次，登录后自动跳转同款货源）！", !(submitted || hasDataThumb), inp);
          return JSON.stringify({{ ok: true, mode: "datatransfer", submitted, previewMounted: hasDataThumb }});
        }}

        const dropZone = document.querySelector('.cgf-image-search-panel, [class*="upload"], [class*="camera"]');
        if (dropZone && typeof DataTransfer !== "undefined" && typeof DragEvent !== "undefined") {{
          const dt = new DataTransfer();
          dt.items.add(fileObj);
          dropZone.dispatchEvent(new DragEvent("dragenter", {{ bubbles: true, cancelable: true, dataTransfer: dt }}));
          dropZone.dispatchEvent(new DragEvent("dragover", {{ bubbles: true, cancelable: true, dataTransfer: dt }}));
          dropZone.dispatchEvent(new DragEvent("drop", {{ bubbles: true, cancelable: true, dataTransfer: dt }}));
          setMsg("已通过拖拽通道提交商品图，正在加载 1688 同款货源...", false, null);
          return JSON.stringify({{ ok: true, mode: "drop" }});
        }}

        setMsg("当前 1688 页面需先点搜索框右侧「以图搜款」（内置浏览器已自动挂载商品图，点一下即自动上传）", false, null);
        return JSON.stringify({{ ok: false, reason: "no_file_input_yet" }});
      }} catch (err) {{
        return JSON.stringify({{ ok: false, error: String(err) }});
      }}
    }})()"""


