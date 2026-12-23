"""PySide6 Native Desktop Shell, QWebChannel Async Bridge & Embedded 8766 MCP Server (`desktop.py`)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import ctypes
from ctypes import wintypes
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Callable
import urllib.parse

# Enable full D3D11 hardware GPU rasterization & hardware video decode on real Windows desktops (smooth 60fps, genuine
# GPU WebGL fingerprint instead of headless-bot `Google SwiftShader`, and native `navigator.webdriver = false`);
# fall back to SwiftShader ONLY under headless CI/test `QT_QPA_PLATFORM=offscreen`.
# `--no-proxy-server` connects directly over the physical NIC so domestic CN CDNs & `127.0.0.1` never route into local proxies.
_IS_OFFSCREEN_QT = os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen"
if _IS_OFFSCREEN_QT:
    _BASE_CHROMIUM_FLAGS = (
        "--no-proxy-server "
        "--disable-gpu --disable-gpu-compositing --enable-unsafe-swiftshader "
        "--disable-blink-features=AutomationControlled "
        "--disable-features=RendererCodeIntegrity"
    )
else:
    _BASE_CHROMIUM_FLAGS = (
        "--no-proxy-server "
        "--use-angle=d3d11 "
        "--disable-gpu-rasterization "
        "--disable-blink-features=AutomationControlled "
        "--disable-features=RendererCodeIntegrity"
    )
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", _BASE_CHROMIUM_FLAGS)

from PySide6.QtCore import QEvent, QEventLoop, QLockFile, QObject, QPoint, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFontDatabase, QIcon, QMoveEvent, QResizeEvent, QShowEvent
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtNetwork import QNetworkProxy, QNetworkProxyFactory
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizeGrip,
    QSlider,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
import threading

from .config import APP_NAME, APP_VERSION, ASSETS, DATA, MCP_HOST, MCP_PORT, ROOT, Store
from .mcp_hub import LiveHttpMcpServer
from .service import Service


DEFAULT_RADAR_PLATFORMS: list[dict[str, str]] = [
    {"id": "qianchuan", "name": "巨量千川 · 后台与跑量榜", "short": "巨量千川", "url": "https://qianchuan.jinritemai.com/"},
    {"id": "compass", "name": "抖店 · 电商罗盘带货榜", "short": "电商罗盘", "url": "https://compass.jinritemai.com/shop"},
    {"id": "buyin", "name": "巨量百应 · 达人爆款榜", "short": "巨量百应", "url": "https://buyin.jinritemai.com/dashboard/merch-picking-library"},
    {"id": "kuaishou_jinniu", "name": "快手磁力金牛 · 优秀素材与罗盘", "short": "快手金牛", "url": "https://niu.e.kuaishou.com/"},
    {"id": "wechat_channels", "name": "微信视频号 · 选品与创意风向标", "short": "微信视频号", "url": "https://channels.weixin.qq.com/"},
    {"id": "chanmama", "name": "蝉妈妈 · 带货视频热榜", "short": "蝉妈妈榜", "url": "https://www.chanmama.com/awemeRank"},
    {"id": "douyin", "name": "抖音网页版 · 搜索与同行主页", "short": "抖音同行", "url": "https://www.douyin.com/"},
]


def _force_show_window_win32(win: QWidget) -> None:
    """Ensure top-level Qt windows always appear visibly in foreground even when launched under `pythonw.exe`."""
    if os.name != "nt" or os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
        return
    try:
        import ctypes

        hwnd = int(win.winId())
        ctypes.windll.user32.ShowWindow(hwnd, 1)  # SW_SHOWNORMAL
        ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


class _PopupRedirectPage(QWebEnginePage):
    """Captures target='_blank' / window.open navigations and routes them cleanly into the active RadarBrowserWindow."""

    def __init__(self, profile: QWebEngineProfile, owner_page: QWebEnginePage) -> None:
        super().__init__(profile, owner_page)
        self._owner_page = owner_page
        self._redirected = False
        self.urlChanged.connect(self._on_popup_url)

    def acceptNavigationRequest(
        self,
        url: QUrl,
        nav_type: QWebEnginePage.NavigationType,
        is_main_frame: bool,
    ) -> bool:
        u = url.toString().strip()
        if is_main_frame and u and not u.startswith(("about:", "javascript:")):
            self._route_to_owner(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def _on_popup_url(self, url: QUrl) -> None:
        u = url.toString().strip()
        if u and not u.startswith(("about:", "javascript:")):
            self._route_to_owner(url)

    def _route_to_owner(self, url: QUrl) -> None:
        if self._redirected:
            return
        self._redirected = True
        self._owner_page.setUrl(url)
        QTimer.singleShot(1200, self.deleteLater)


class _RadarWebPage(QWebEnginePage):
    """Custom page supporting target='_blank' links and native automated file upload (`chooseFiles`)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._armed_upload_files: list[str] = []

    def arm_upload_files(self, file_paths: list[str]) -> None:
        self._armed_upload_files = [
            str(Path(p).resolve())
            for p in (file_paths or [])
            if str(p or "").strip() and Path(str(p)).is_file()
        ]

    def chooseFiles(
        self,
        mode: QWebEnginePage.FileSelectionMode,
        old_files: list[str],
        accepted_mime_types: list[str],
    ) -> list[str]:
        if self._armed_upload_files:
            valid = [p for p in self._armed_upload_files if Path(p).is_file()]
            self._armed_upload_files.clear()
            if valid:
                if mode == QWebEnginePage.FileSelectionMode.FileSelectOpen:
                    return [valid[0]]
                return valid
        return super().chooseFiles(mode, old_files, accepted_mime_types)

    def createWindow(self, _type: QWebEnginePage.WebWindowType) -> QWebEnginePage:
        return _PopupRedirectPage(self.profile(), self)


class RadarBrowserWindow(QMainWindow):
    """Multi-tab persistent-session browser for 千川 / 罗盘 / 百应 / 快手磁力金牛 / 微信视频号 / 蝉妈妈 / 抖音.

    Uses a QStackedWidget of dedicated QWebEngineViews (one per platform) sharing a persistent profile
    so switching platforms keeps every logged-in tab, category filter, and XHR bucket alive in memory (0ms switch, zero relogin).
    """

    def __init__(self, main_win: "MainWindow") -> None:
        super().__init__(None)
        self._main_win = main_win
        self._service = main_win.service
        self._allow_destroy = False
        self.current_platform = "qianchuan"
        self._pages: dict[str, _RadarWebPage] = {}
        self._views: dict[str, QWebEngineView] = {}

        self.setWindowTitle(f"{APP_NAME} · 多平台内置浏览器")
        self.resize(1380, 870)
        self.setMinimumSize(960, 600)
        ico = ASSETS / "brand" / "guashop.ico"
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))

        profile_dir = (self._main_win.store.root / "radar_browser_profile").resolve()
        profile_dir.mkdir(parents=True, exist_ok=True)
        self.profile = QWebEngineProfile("guashop_radar_login", self)
        self.profile.setPersistentStoragePath(str(profile_dir))
        self.profile.setCachePath(str(profile_dir / "cache"))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.profile.setHttpAcceptLanguage("zh-CN,zh;q=0.9,en;q=0.8")
        raw_ua = self.profile.httpUserAgent() or ""
        clean_ua = re.sub(r"\s+", " ", re.sub(r"\s*QtWebEngine/[^\s]+", "", raw_ua)).strip()
        if clean_ua:
            self.profile.setHttpUserAgent(clean_ua)

        # Track persistent authentication cookies across all platforms in real time
        self._cookie_map: dict[tuple[str, str], str] = {}
        self._last_cookie_online: dict[str, bool] = {}
        self._pending_login_patrol: dict[str, str] = {}
        self._pending_1688_image_task: dict[str, str] | None = None
        self._pending_tab_load_handlers: dict[str, Callable[[bool], None]] = {}
        self._pinned_status_until: float = 0.0
        self._cookie_refresh_timer = QTimer(self)
        self._cookie_refresh_timer.setSingleShot(True)
        self._cookie_refresh_timer.setInterval(450)
        self._cookie_refresh_timer.timeout.connect(self._on_auth_cookies_settled)
        try:
            c_store = self.profile.cookieStore()
            c_store.cookieAdded.connect(self._on_cookie_added)
            c_store.cookieRemoved.connect(self._on_cookie_removed)
            c_store.loadAllCookies()
        except Exception:
            pass

        # Inject stealth XHR/Fetch API & Auto-Mounted Extension Floating Sync Bar on all tabs
        self._install_api_interceptor_script()
        self._ext_sync_timer = QTimer(self)
        self._ext_sync_timer.setInterval(950)
        self._ext_sync_timer.timeout.connect(self._poll_builtin_extension_queue)
        self._ext_sync_timer.start()

        root_widget = QWidget(self)
        root_layout = QVBoxLayout(root_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self._root_widget = root_widget

        # Ensure crisp Chinese font rendering on native Qt toolbar (including offscreen platform)
        for cand_font in (
            Path("C:/Windows/Fonts/msyh.ttc"),
            Path("C:/Windows/Fonts/simhei.ttf"),
            *sorted((ASSETS / "fonts").glob("*.ttf")),
            *sorted((ASSETS / "fonts").glob("*.otf")),
        ):
            if cand_font.is_file():
                try:
                    QFontDatabase.addApplicationFont(str(cand_font))
                    break
                except Exception:
                    pass

        # Toolbar container
        bar_box = QWidget(root_widget)
        bar_box.setStyleSheet(
            "QWidget { background: #F8FAFC; border-bottom: 1px solid #E2E8F0; font-family: 'Microsoft YaHei', 'Noto Sans SC', 'SimHei', sans-serif; font-size: 12px; color: #0F172A; }"
            "QPushButton { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 5px; padding: 4px 10px; font-weight: 600; color: #1E293B; }"
            "QPushButton:hover { background: #EFF6FF; border-color: #93C5FD; color: #1D4ED8; }"
            "QLineEdit { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 5px; padding: 4px 8px; color: #0F172A; }"
        )
        bar_v = QVBoxLayout(bar_box)
        bar_v.setContentsMargins(10, 7, 10, 7)
        bar_v.setSpacing(6)

        # Row 1: Persistent Multi-Tab Platform Switcher (Never reloads or hits /login when switching back!)
        row1 = QHBoxLayout()
        row1.setSpacing(5)
        lbl_bm = QLabel("多平台常驻标签：", bar_box)
        lbl_bm.setStyleSheet("border: none; font-weight: 700; color: #334155;")
        row1.addWidget(lbl_bm)

        platforms = self._get_platforms()
        self._plat_buttons: dict[str, QPushButton] = {}
        self._plat_short_names: dict[str, str] = {}
        for p in platforms:
            pid = p["id"]
            short_lbl = p.get("short") or p["name"]
            self._plat_short_names[pid] = short_lbl
            btn = QPushButton(short_lbl, bar_box)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"切换至【{short_lbl}】独立常驻标签（保留已登录页面与筛选条件，不重新登录）")
            btn.clicked.connect(lambda _chk=False, _pid=pid: self.open_platform(_pid, "", force_navigate=False))
            row1.addWidget(btn)
            self._plat_buttons[pid] = btn

        # Extra post-login direct ranking & 1688 sourcing shortcuts (navigate inside that platform's dedicated tab)
        btn_fxg_sv = QPushButton("抖店短视频运营", bar_box)
        btn_fxg_sv.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fxg_sv.setToolTip("在抖店/罗盘常驻标签内直达「抖店后台 · 短视频运营 (爆款灵感/同行热卖视频/脚本跟拍)」")
        btn_fxg_sv.clicked.connect(
            lambda: self.open_platform("compass", "https://fxg.jinritemai.com/ffa/content-tool/short-video", force_navigate=True)
        )
        row1.addWidget(btn_fxg_sv)

        btn_buyin_pick = QPushButton("百应选品广场", bar_box)
        btn_buyin_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_buyin_pick.setToolTip("在巨量百应标签内直达「选品广场 · 同行爆款跟选」")
        btn_buyin_pick.clicked.connect(
            lambda: self.open_platform("buyin", "https://buyin.jinritemai.com/dashboard/merch-picking-library", force_navigate=True)
        )
        row1.addWidget(btn_buyin_pick)

        btn_1688 = QPushButton("1688货源", bar_box)
        btn_1688.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_1688.setToolTip("打开 1688 货源持久化标签（扫码登录一次，Cookie 永久保留在本地）")
        self._plat_short_names["ali_1688"] = "1688货源"
        self._plat_buttons["ali_1688"] = btn_1688
        btn_1688.clicked.connect(
            lambda: self.open_platform("ali_1688", "https://www.1688.com/", force_navigate=False)
        )
        row1.addWidget(btn_1688)
        self._row1_toolbar_layout = row1
        self._bar_box_widget = bar_box

        btn_cc_rank = QPushButton("巨量千川后台", bar_box)
        btn_cc_rank.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cc_rank.setToolTip("直达巨量千川官方后台（数据->素材数据 / 资产->视频库）")
        btn_cc_rank.clicked.connect(
            lambda: self.open_platform("qianchuan", "https://qianchuan.jinritemai.com/", force_navigate=True)
        )
        row1.addWidget(btn_cc_rank)

        btn_tx_ad = QPushButton("腾讯Creative+榜单", bar_box)
        btn_tx_ad.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_tx_ad.setToolTip("在微信视频号标签内直达腾讯广告 Creative+ 创意灵感跑量榜单")
        btn_tx_ad.clicked.connect(
            lambda: self.open_platform("wechat_channels", "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION", force_navigate=True)
        )
        row1.addWidget(btn_tx_ad)

        row1.addStretch(1)
        self.status_lbl = QLabel("多标签挂起保活已开启：切换平台保留登录态；点击网页任意视频自动弹出 GPU 高清硬解播放器秒播", bar_box)
        self.status_lbl.setStyleSheet("border: none; color: #475569; font-size: 11.5px;")
        row1.addWidget(self.status_lbl)
        bar_v.addLayout(row1)

        # Row 2: Back / Forward / Reload / URL Input / System Edge-Chrome Fallback / Sniff CTA
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        btn_back = QPushButton("后退", bar_box)
        btn_fwd = QPushButton("前进", bar_box)
        btn_reload = QPushButton("刷新当前标签", bar_box)
        btn_back.clicked.connect(lambda: self.view.back())
        btn_fwd.clicked.connect(lambda: self.view.forward())
        btn_reload.clicked.connect(lambda: self.view.reload())
        row2.addWidget(btn_back)
        row2.addWidget(btn_fwd)
        row2.addWidget(btn_reload)

        self.url_edit = QLineEdit(bar_box)
        self.url_edit.setPlaceholderText("输入千川 / 罗盘 / 百应 / 快手磁力金牛 / 微信视频号 / 蝉妈妈网址，回车在当前标签访问...")
        self.url_edit.returnPressed.connect(self._on_enter_url)
        row2.addWidget(self.url_edit, 1)

        self.sys_chrome_btn = QPushButton("用本机 Edge/Chrome 专窗打开", bar_box)
        self.sys_chrome_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sys_chrome_btn.setStyleSheet(
            "QPushButton { background: #EFF6FF; border: 1px solid #93C5FD; color: #1E40AF; font-weight: 700; padding: 5px 11px; border-radius: 6px; }"
            "QPushButton:hover { background: #DBEAFE; color: #1E3A8A; }"
        )
        self.sys_chrome_btn.clicked.connect(self._on_open_in_system_browser)
        row2.addWidget(self.sys_chrome_btn)

        init_auto_on = True
        if hasattr(self._service, "radar_hub") and hasattr(self._service.radar_hub, "get_harvest_prefs"):
            try:
                init_auto_on = bool(self._service.radar_hub.get_harvest_prefs().get("auto_harvest_enabled", True))
            except Exception:
                init_auto_on = True
        self.auto_harvest_btn = QPushButton("自动抓取:开" if init_auto_on else "自动抓取:关", bar_box)
        self.auto_harvest_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_harvest_btn.setToolTip("开启或关闭网页滚动/加载时的自动抓取（关闭后不再重复抓取，仅点右侧「一键抓取」或视频旁「复刻/裂变」时才采集）")
        self.auto_harvest_btn.clicked.connect(self._on_toggle_auto_harvest)
        row2.addWidget(self.auto_harvest_btn)
        self._apply_auto_harvest_btn_style(init_auto_on)

        self.sniff_btn = QPushButton("一键抓取当前页爆款视频回主界面", bar_box)
        self.sniff_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sniff_btn.setStyleSheet(
            "QPushButton { background: #1D4ED8; border: 1px solid #1E40AF; color: #FFFFFF; font-weight: 700; padding: 5px 14px; border-radius: 6px; }"
            "QPushButton:hover { background: #1E40AF; color: #FFFFFF; }"
        )
        self.sniff_btn.clicked.connect(lambda: self.sniff_current_page_async(None))
        row2.addWidget(self.sniff_btn)
        bar_v.addLayout(row2)

        root_layout.addWidget(bar_box)

        self.load_bar = QProgressBar(root_widget)
        self.load_bar.setRange(0, 100)
        self.load_bar.setValue(0)
        self.load_bar.setTextVisible(False)
        self.load_bar.setFixedHeight(3)
        self.load_bar.setStyleSheet(
            "QProgressBar { border: none; background: #E2E8F0; }"
            "QProgressBar::chunk { background: #2563EB; }"
        )
        self.load_bar.hide()
        root_layout.addWidget(self.load_bar)

        self.stack = QStackedWidget(root_widget)
        root_layout.addWidget(self.stack, 1)
        self.setCentralWidget(root_widget)

        # Ensure initial platform tab exists without navigating until requested
        self._ensure_tab("qianchuan")
        self._refresh_tab_button_styles()

    def _apply_auto_harvest_btn_style(self, auto_on: bool) -> None:
        if not hasattr(self, "auto_harvest_btn") or self.auto_harvest_btn is None:
            return
        self.auto_harvest_btn.setText("自动抓取:开" if auto_on else "自动抓取:关")
        if auto_on:
            self.auto_harvest_btn.setStyleSheet(
                "QPushButton { background: #ECFDF5; border: 1px solid #10B981; color: #065F46; font-weight: 700; padding: 5px 11px; border-radius: 6px; }"
                "QPushButton:hover { background: #D1FAE5; }"
            )
        else:
            self.auto_harvest_btn.setStyleSheet(
                "QPushButton { background: #F1F5F9; border: 1px solid #94A3B8; color: #475569; font-weight: 700; padding: 5px 11px; border-radius: 6px; }"
                "QPushButton:hover { background: #E2E8F0; }"
            )

    def sync_auto_harvest_ui(self, auto_on: bool) -> None:
        self._apply_auto_harvest_btn_style(bool(auto_on))
        js_bool = "true" if auto_on else "false"
        for pg in self._pages.values():
            try:
                pg.runJavaScript(
                    f"(() => {{ window.__GUASHOP_AUTO_HARVEST_OVERRIDE__ = {js_bool}; "
                    f"if (typeof window.__GUASHOP_SET_AUTO_SYNC__ === 'function') window.__GUASHOP_SET_AUTO_SYNC__({js_bool}); }})()"
                )
            except Exception:
                pass
        self._install_api_interceptor_script()

    def _on_toggle_auto_harvest(self) -> None:
        cur = True
        if hasattr(self._service, "radar_hub") and hasattr(self._service.radar_hub, "get_harvest_prefs"):
            cur = bool(self._service.radar_hub.get_harvest_prefs().get("auto_harvest_enabled", True))
        nxt = not cur
        if hasattr(self._service, "radar_hub") and hasattr(self._service.radar_hub, "set_harvest_prefs"):
            self._service.radar_hub.set_harvest_prefs(nxt)
        self.sync_auto_harvest_ui(nxt)
        if hasattr(self._main_win, "bridge"):
            self._main_win.bridge.push_event({"type": "radar_harvest_prefs_changed", "data": {"auto_harvest_enabled": nxt}})

    def _install_api_interceptor_script(self) -> None:
        """Zero-MainWorld-Tampering: never monkey-patches `window.fetch` or `XMLHttpRequest` in MainWorld."""
        try:
            for old_name in ("guashop_radar_api_hook", "guashop_builtin_ext_dock"):
                for existing_s in list(self.profile.scripts().find(old_name)):
                    self.profile.scripts().remove(existing_s)
            from .browser_workspace_hub import ISOLATED_PLUGIN_JS

            dock_script = QWebEngineScript()
            dock_script.setName("guashop_builtin_ext_dock")
            dock_script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
            dock_script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
            dock_script.setRunsOnSubFrames(False)
            dock_script.setSourceCode(ISOLATED_PLUGIN_JS)
            self.profile.scripts().insert(dock_script)
        except Exception:
            pass

    def _poll_builtin_extension_queue(self) -> None:
        if not self._pages:
            return
        drain_js = r"""(() => {
          const q = window.__GUASHOP_BUILTIN_SYNC_QUEUE__;
          const spq = window.__GUASHOP_EXT_SELFPICK_QUEUE__;
          const actq = window.__GUASHOP_EXT_ACTION_QUEUE__;
          const hasQ = Array.isArray(q) && q.length > 0;
          const hasSp = Array.isArray(spq) && spq.length > 0;
          const hasAct = Array.isArray(actq) && actq.length > 0;
          if (!hasQ && !hasSp && !hasAct) return "";
          return JSON.stringify({
            snaps: hasQ ? q.splice(0, q.length) : [],
            picks: hasSp ? spq.splice(0, spq.length) : [],
            acts: hasAct ? actq.splice(0, actq.length) : [],
          });
        })()"""

        # Only drain fallback queue from the active visible tab (direct localhost HTTP push already handles <20ms live sync)
        active_pid = self.current_platform
        active_pg = self._pages.get(active_pid)
        target_pairs = [(active_pid, active_pg)] if active_pg is not None else []
        for pid, pg in target_pairs:
            cur_u = pg.url().toString()
            if not cur_u or cur_u == "about:blank" or self._is_login_url(cur_u):
                continue

            def _make_cb(_pg: Any, _pid: str, _u: str) -> Callable[[Any], None]:
                def _on_drained(raw_str: Any) -> None:
                    if not isinstance(raw_str, str) or not (raw_str.startswith("{") or raw_str.startswith("[")):
                        return
                    try:
                        decoded = json.loads(raw_str)
                    except Exception:
                        return
                    batches = decoded if isinstance(decoded, list) else (decoded.get("snaps") or [])
                    picks = [] if isinstance(decoded, list) else (decoded.get("picks") or [])
                    total_added = 0
                    total_items = 0
                    last_batch_len = 0
                    for snap in batches:
                        if not isinstance(snap, dict):
                            continue
                        last_batch_len += len(snap.get("items") or [])
                        res = self._service.radar_hub.ingest_sniffed_items(snap, platform=_pid or "auto")
                        total_added += int(res.get("added") or 0)
                        total_items = int(res.get("total") or total_items)
                    if last_batch_len > 0:
                        if hasattr(self._service, "touch_browser_extension_heartbeat"):
                            self._service.touch_browser_extension_heartbeat(
                                source="builtin_auto_mount",
                                page_url=_u,
                                added=total_added,
                                batch_size=last_batch_len,
                            )
                        self._main_win.bridge.push_event(
                            {
                                "type": "radar_sniffed",
                                "data": {"added": total_added, "total": total_items, "source": "builtin_auto_mount"},
                            }
                        )
                        _pg.runJavaScript(
                            f"""(() => {{
                              const st = document.getElementById("gsBuiltinExtStatus");
                              if (st) st.textContent = "已实时同步本页 {last_batch_len} 条到主程序 (总库 {total_items} 条)";
                            }})()"""
                        )
                    for sp_req in picks:
                        if isinstance(sp_req, dict):
                            prods = sp_req.get("products") if isinstance(sp_req.get("products"), list) else [sp_req]
                            sp_res = self._service.radar_hub.self_pick_add(prods)
                            self._main_win.bridge.push_event(
                                {
                                    "type": "self_picks_updated",
                                    "data": sp_res,
                                }
                            )
                    acts = [] if isinstance(decoded, list) else (decoded.get("acts") or [])
                    for act_req in acts:
                        if not isinstance(act_req, dict):
                            continue
                        act_name = str(act_req.get("action") or "")
                        pl = act_req.get("payload") if isinstance(act_req.get("payload"), dict) else {}
                        if act_name == "search_1688_image":

                            def _bg_img1688(_pl: dict[str, Any] = dict(pl)) -> None:
                                try:
                                    self._service.radar_hub.search_1688_by_image(
                                        image_url=str(_pl.get("image_url") or ""),
                                        fallback_keyword=str(_pl.get("fallback_keyword") or ""),
                                        open_browser=True,
                                    )
                                except Exception:
                                    pass

                            threading.Thread(target=_bg_img1688, daemon=True).start()
                        elif act_name == "direct_video_action":
                            threading.Thread(
                                target=self._service.radar_hub.trigger_browser_video_action,
                                args=(dict(pl),),
                                daemon=True,
                            ).start()
                        elif act_name == "set_auto_harvest":
                            nxt_auto = bool(pl.get("auto_harvest_enabled", True))
                            self._service.radar_hub.set_harvest_prefs(nxt_auto)
                            self._apply_auto_harvest_btn_style(nxt_auto)
                            if hasattr(self._main_win, "bridge"):
                                self._main_win.bridge.push_event({"type": "radar_harvest_prefs_changed", "data": {"auto_harvest_enabled": nxt_auto}})
                        elif act_name == "rearm_builtin_qc_upload":
                            q_info = self._service.radar_hub.get_qianchuan_upload_queue()
                            v_paths = [str(v["path"]) for v in (q_info.get("videos") or []) if v.get("path")]
                            if v_paths:
                                _pg.arm_upload_files(v_paths)

                return _on_drained

            try:
                pg.runJavaScript(drain_js, 0, _make_cb(pg, pid, cur_u))
            except Exception:
                pass

    def _ensure_tab(self, platform_id: str) -> tuple[_RadarWebPage, QWebEngineView]:
        pid = str(platform_id or "qianchuan").strip() or "qianchuan"
        if pid in self._views and pid in self._pages:
            return self._pages[pid], self._views[pid]

        page = _RadarWebPage(self.profile, self)
        st = page.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.DnsPrefetchEnabled, True)

        view = QWebEngineView(self._root_widget)
        view.setPage(page)
        page.urlChanged.connect(lambda qurl, _p=pid: self._on_tab_url_changed(_p, qurl))
        page.loadStarted.connect(lambda _p=pid: self._on_load_started(_p))
        page.loadProgress.connect(lambda pct, _p=pid: self._on_load_progress(_p, pct))
        page.loadFinished.connect(lambda ok, _p=pid: self._on_load_finished(_p, ok))

        self._pages[pid] = page
        self._views[pid] = view
        self.stack.addWidget(view)

        # Dynamically add toolbar tab button for batch 1688 sourcing tabs (`ali_1688_2` .. `ali_1688_5`)
        if pid.startswith("ali_1688_") and pid not in self._plat_buttons and hasattr(self, "_row1_toolbar_layout"):
            idx_s = pid.split("_")[-1]
            short_lbl = f"1688货源({idx_s})"
            self._plat_short_names[pid] = short_lbl
            btn_extra = QPushButton(short_lbl, self._bar_box_widget)
            btn_extra.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_extra.clicked.connect(lambda _chk=False, _p=pid: self.open_platform(_p, "", force_navigate=False))
            # Insert right before the stretch/status label
            ins_pos = max(1, self._row1_toolbar_layout.count() - 2)
            self._row1_toolbar_layout.insertWidget(ins_pos, btn_extra)
            self._plat_buttons[pid] = btn_extra

        return page, view

    @property
    def page(self) -> _RadarWebPage:
        pg, _ = self._ensure_tab(self.current_platform)
        return pg

    @property
    def view(self) -> QWebEngineView:
        _, vw = self._ensure_tab(self.current_platform)
        return vw

    @staticmethod
    def _to_safe_web_qurl(url_str: str) -> QUrl:
        """Build a QUrl preserving raw GBK percent-encoded `s.1688.com` keywords byte-for-byte without UTF-8 corruption."""
        raw = str(url_str or "").strip()
        if not raw:
            return QUrl()
        if "s.1688.com/" in raw.lower() and "keywords=" in raw:
            m_kw = re.search(r"([?&]keywords=)([^&#]*)", raw)
            if m_kw:
                val = m_kw.group(2)
                if any(ord(ch) > 127 for ch in val):
                    gbk_enc = urllib.parse.quote_from_bytes(val.encode("gbk", errors="ignore"))
                    raw = raw[: m_kw.start(2)] + gbk_enc + raw[m_kw.end(2) :]
            try:
                return QUrl.fromEncoded(raw.encode("ascii"))
            except UnicodeEncodeError:
                pass
        return QUrl(raw)

    @staticmethod
    def _format_qurl_display(qurl: QUrl) -> str:
        """Render URLs cleanly in the address bar (decoding GBK `s.1688.com` `keywords=%CF%B4...` to readable Chinese)."""
        try:
            enc_ascii = bytes(qurl.toEncoded()).decode("ascii", errors="ignore")
        except Exception:
            enc_ascii = ""
        if "s.1688.com/" in enc_ascii.lower() and "keywords=" in enc_ascii:
            m_kw = re.search(r"([?&]keywords=)([^&#]*)", enc_ascii)
            if m_kw and "%" in m_kw.group(2):
                raw_bytes = urllib.parse.unquote_to_bytes(m_kw.group(2))
                try:
                    dec_kw = raw_bytes.decode("gbk")
                except UnicodeDecodeError:
                    dec_kw = raw_bytes.decode("utf-8", errors="ignore")
                if dec_kw:
                    return enc_ascii[: m_kw.start(2)] + dec_kw + enc_ascii[m_kw.end(2) :]
            return enc_ascii
        return qurl.toString()

    def _on_cookie_added(self, cookie: Any) -> None:
        try:
            dom = bytes(cookie.domain().encode("utf-8") if isinstance(cookie.domain(), str) else cookie.domain()).decode("utf-8", errors="ignore").lower().strip()
            name = bytes(cookie.name()).decode("utf-8", errors="ignore").strip()
            val = bytes(cookie.value()).decode("utf-8", errors="ignore").strip()
            if dom and name:
                if val:
                    self._cookie_map[(dom, name)] = val
                else:
                    self._cookie_map.pop((dom, name), None)
                if hasattr(self, "_cookie_refresh_timer"):
                    self._cookie_refresh_timer.start()
        except Exception:
            pass

    def _on_cookie_removed(self, cookie: Any) -> None:
        try:
            dom = bytes(cookie.domain().encode("utf-8") if isinstance(cookie.domain(), str) else cookie.domain()).decode("utf-8", errors="ignore").lower().strip()
            name = bytes(cookie.name()).decode("utf-8", errors="ignore").strip()
            self._cookie_map.pop((dom, name), None)
            if hasattr(self, "_cookie_refresh_timer"):
                self._cookie_refresh_timer.start()
        except Exception:
            pass

    def _on_auth_cookies_settled(self) -> None:
        """React to live in-page QR login (even when modal closes via XHR without changing page URL)."""
        now_map = self.get_cookie_online_map()
        newly_logged: list[str] = [
            pid for pid, is_on in now_map.items() if is_on and not self._last_cookie_online.get(pid, False)
        ]
        self._last_cookie_online = dict(now_map)
        self._refresh_tab_button_styles()

        for pid in newly_logged:
            if pid in self._pending_login_patrol:
                peer_label = self._pending_login_patrol.pop(pid, "")
                short_lbl = self._plat_short_names.get(pid, pid)
                self._pinned_status_until = time.monotonic() + 8.0
                self.status_lbl.setText(
                    f"【{short_lbl}】登录成功！Cookie 已永久保存，正在自动刷新并同步「{peer_label or '同行监控'}」最新视频回主界面..."
                )
                self.status_lbl.setStyleSheet(
                    "border: 1px solid #10B981; background: #ECFDF5; color: #065F46; font-weight: 700; font-size: 11.5px; border-radius: 5px; padding: 3px 8px;"
                )
                if pid in self._views:
                    try:
                        self._views[pid].reload()
                    except Exception:
                        pass

                def _auto_resume_patrol() -> None:
                    def _bg_patrol() -> None:
                        try:
                            if hasattr(self._service, "shop_monitor"):
                                st = self._service.shop_monitor.check_peer_targets(auto_pop_login=False)
                                fmt_st = self._service._format_monitor_state(st)
                                if hasattr(self._main_win, "bridge"):
                                    self._main_win.bridge.push_event({"type": "shop_monitor_updated", "data": fmt_st})
                        except Exception:
                            pass

                    threading.Thread(target=_bg_patrol, daemon=True).start()

                QTimer.singleShot(1800, _auto_resume_patrol)
            elif pid == "ali_1688" and self._pending_1688_image_task is not None:
                task = self._pending_1688_image_task
                self._pending_1688_image_task = None
                self._pinned_status_until = time.monotonic() + 8.0
                self.status_lbl.setText("【1688货源】登录成功！Cookie 已永久保存，正在自动上传商品原图搜源头工厂同款...")
                self.status_lbl.setStyleSheet(
                    "border: 1px solid #10B981; background: #ECFDF5; color: #065F46; font-weight: 700; font-size: 11.5px; border-radius: 5px; padding: 3px 8px;"
                )
                QTimer.singleShot(
                    900,
                    lambda _t=task: self.run_1688_image_search(
                        image_path=_t.get("image_path", ""),
                        js_code=_t.get("js_code", ""),
                        show_window=True,
                    ),
                )
            elif pid == self.current_platform or (self.current_platform.startswith("ali_1688") and pid == "ali_1688"):
                short_lbl = self._plat_short_names.get(self.current_platform, pid)
                self._pinned_status_until = time.monotonic() + 6.0
                self.status_lbl.setText(f"【{short_lbl}】登录成功，持久化 Cookie 已自动保存，后续永久免重复扫码！")
                self.status_lbl.setStyleSheet(
                    "border: 1px solid #10B981; background: #ECFDF5; color: #065F46; font-weight: 700; font-size: 11.5px; border-radius: 5px; padding: 3px 8px;"
                )

    def get_cookie_online_map(self) -> dict[str, bool]:
        def _cookies_for(domains: tuple[str, ...]) -> dict[str, str]:
            out: dict[str, str] = {}
            for (d_k, c_n), c_v in self._cookie_map.items():
                if c_v and any(sub in d_k for sub in domains):
                    out[c_n] = c_v
            return out

        def _has_domain(substr: str) -> bool:
            return any(substr in d_k and bool(c_v) for (d_k, _), c_v in self._cookie_map.items())

        dy = _cookies_for(("douyin.com",))
        jrt = _cookies_for(("jinritemai.com",))
        compass_ck = _cookies_for(("compass.jinritemai.com",))
        buyin_ck = _cookies_for(("buyin.jinritemai.com", "buyin-daren-sso.jinritemai.com"))
        qc_ck = _cookies_for(("qianchuan.jinritemai.com", "oceanengine.com"))
        ks = _cookies_for(("kuaishou.com",))
        wx = _cookies_for(("qq.com", "weixin.qq.com"))
        cmm = _cookies_for(("chanmama.com",))
        ali = _cookies_for(("1688.com", "taobao.com"))

        jrt_sso = bool(set(jrt) & {"sessionid", "sessionid_ss", "sid_guard", "sid_tt", "passport_auth_status", "sid_ucp_v1"})
        qc_auth_tokens = {"sessionid", "sessionid_ss", "sid_guard", "cc_sid", "qianchuan_token", "passport_auth_status", "luopan_token"}
        return {
            "douyin": bool(
                (set(dy) & {"sessionid", "sessionid_ss", "sid_guard", "sid_tt", "uid_tt", "passport_auth_status"})
                or dy.get("LOGIN_STATUS") == "1"
            ),
            "qianchuan": bool(
                (set(qc_ck) & qc_auth_tokens)
                or (jrt_sso and _has_domain("qianchuan.jinritemai.com"))
            ),
            "compass": bool(
                (set(compass_ck) & {"LUOPAN_DT", "ucas_c0_compass", "ecom_us_lt_compass", "sessionid", "sid_guard"})
                or (set(jrt) & {"COMPASS_LUOPAN_DT"})
                or (jrt_sso and (_has_domain("compass.jinritemai.com") or _has_domain("fxg.jinritemai.com") or _has_domain("doudian-sso.jinritemai.com")))
            ),
            "buyin": bool(
                (set(buyin_ck) & {"SASID", "ucas_c0_buyin", "ecom_us_lt_buyin", "passport_auth_status_daren", "sessionid"})
                or (set(jrt) & {"BUYIN_SASID"})
                or (jrt_sso and _has_domain("buyin.jinritemai.com"))
            ),
            "kuaishou_jinniu": bool(
                set(ks) & {"kuaishou.ad.esp_st", "passToken", "bUserId", "userId", "kuaishou.server.web_st", "kuaishou.live.bfb1s", "kuaishou.shop.b_st"}
            ),
            "wechat_channels": bool(
                set(wx) & {"admuse_token", "creative_center_token", "media_ticket", "ad_session", "gdt_token", "p_skey", "skey", "biz_token", "user_token", "wxuin", "sessionid"}
            ),
            "chanmama": bool(set(cmm) & {"CMM_A_C_ID", "LOGIN-TOKEN-FORSNS", "Authorization", "cmm_token", "cmm-token"}),
            "ali_1688": bool(set(ali) & {"_nk_", "tracknick", "lgc", "unb", "cookie17", "munb"}),
        }

    def has_platform_auth_cookie(self, platform_id: str) -> bool:
        pid = str(platform_id or "").strip().lower()
        alias = {
            "douyin_shop": "douyin",
            "kuaishou": "kuaishou_jinniu",
            "kuaishou_shop": "kuaishou_jinniu",
            "wx_channels": "wechat_channels",
            "chanmama_shop": "chanmama",
        }
        norm_pid = alias.get(pid, pid)
        if self.get_cookie_online_map().get(norm_pid):
            return True
        if hasattr(self._service, "radar_hub") and hasattr(self._service.radar_hub, "_detect_persistent_cookie_online_map"):
            try:
                return bool(self._service.radar_hub._detect_persistent_cookie_online_map("builtin").get(norm_pid))
            except Exception:
                return False
        return False

    @staticmethod
    def _is_login_url(url_str: str) -> bool:
        low = str(url_str or "").lower()
        return any(
            k in low
            for k in (
                "/login",
                "/account/login",
                "/passport",
                "ffa/mshop/homepage",
                "sso.oceanengine",
                "id.kuaishou.com",
                "login.1688.com",
                "login.taobao.com",
                "sec.1688.com",
                "chanmama.com/login",
                "verifycenter",
            )
        )

    def _is_tab_authenticated(self, pid: str, tab_url: str, ck_map: dict[str, bool]) -> bool:
        base_pid = "ali_1688" if pid.startswith("ali_1688") else pid
        has_live = bool(tab_url and tab_url != "about:blank")
        if has_live and self._is_login_url(tab_url):
            return False
        if ck_map.get(base_pid, False):
            return True
        if not has_live:
            return False
        # Public landing pages (`douyin.com`, `1688.com`, `chanmama.com`, `ad.qq.com`, `kuaishou.com`) stay on non-/login URLs even when logged out!
        if base_pid in ("douyin", "ali_1688", "chanmama", "wechat_channels", "kuaishou_jinniu"):
            return False
        return True

    def _refresh_tab_button_styles(self) -> None:
        ck_map = self.get_cookie_online_map()
        for pid, btn in self._plat_buttons.items():
            short_lbl = self._plat_short_names.get(pid, btn.text())
            t_url = self._pages[pid].url().toString() if pid in self._pages else ""
            has_live = bool(t_url and t_url != "about:blank")
            logged_in = self._is_tab_authenticated(pid, t_url, ck_map)
            badge = " · 在线" if logged_in else (" · 待登录" if has_live else "")
            btn.setText(f"{short_lbl}{badge}")
            if pid == self.current_platform:
                if logged_in:
                    btn.setStyleSheet(
                        "QPushButton { background: #059669; border: 1px solid #047857; color: #FFFFFF; font-weight: 700; border-radius: 5px; padding: 4px 10px; }"
                    )
                else:
                    btn.setStyleSheet(
                        "QPushButton { background: #1D4ED8; border: 1px solid #1E40AF; color: #FFFFFF; font-weight: 700; border-radius: 5px; padding: 4px 10px; }"
                    )
            elif logged_in:
                btn.setStyleSheet(
                    "QPushButton { background: #ECFDF5; border: 1px solid #6EE7B7; color: #065F46; font-weight: 700; border-radius: 5px; padding: 4px 10px; }"
                )
            elif has_live:
                btn.setStyleSheet(
                    "QPushButton { background: #FFFBEB; border: 1px solid #FCD34D; color: #B45309; font-weight: 700; border-radius: 5px; padding: 4px 10px; }"
                )
            else:
                btn.setStyleSheet("")
        try:
            if hasattr(self._main_win, "bridge"):
                self._main_win.bridge.push_event({"type": "radar_session_changed", "data": self.get_status()})
        except Exception:
            pass

    def _on_tab_url_changed(self, pid: str, qurl: QUrl) -> None:
        if pid == self.current_platform:
            self.url_edit.setText(self._format_qurl_display(qurl))
        self._refresh_tab_button_styles()

    def _get_platforms(self) -> list[dict[str, str]]:
        if hasattr(self._service, "radar_hub") and hasattr(self._service.radar_hub, "RADAR_PLATFORMS"):
            return list(self._service.radar_hub.RADAR_PLATFORMS)
        return list(DEFAULT_RADAR_PLATFORMS)

    def _on_enter_url(self) -> None:
        raw = self.url_edit.text().strip()
        if not raw:
            return
        if not raw.startswith(("http://", "https://", "file://", "about:")):
            raw = "https://" + raw
        self.view.setUrl(self._to_safe_web_qurl(raw))

    def _on_load_started(self, pid: str = "") -> None:
        if pid and pid != self.current_platform:
            return
        self.load_bar.setValue(12)
        self.load_bar.show()
        if time.monotonic() < self._pinned_status_until:
            return
        cur = self.url_edit.text().strip() or self.page.url().toString()
        self.status_lbl.setText(f"正在加载标签 [{self._plat_short_names.get(self.current_platform, self.current_platform)}]：{cur[:46]} ...")

    def _on_load_progress(self, pid_or_pct: Any, maybe_pct: int | None = None) -> None:
        if maybe_pct is None:
            pid, pct = self.current_platform, int(pid_or_pct)
        else:
            pid, pct = str(pid_or_pct), int(maybe_pct)
        if pid != self.current_platform:
            return
        self.load_bar.setValue(max(10, min(100, int(pct))))
        if time.monotonic() < self._pinned_status_until:
            return
        if pct < 100:
            cur = self.page.url().toString() or self.url_edit.text().strip()
            self.status_lbl.setText(f"正在加载 ({pct}%)：{cur[:44]} · 切换其他平台标签不会中断当前登录态")

    def _on_load_finished(self, pid_or_ok: Any, maybe_ok: bool | None = None) -> None:
        if maybe_ok is None:
            pid, ok = self.current_platform, bool(pid_or_ok)
        else:
            pid, ok = str(pid_or_ok), bool(maybe_ok)
        self._refresh_tab_button_styles()
        if pid != self.current_platform:
            return
        self.load_bar.hide()
        if time.monotonic() < self._pinned_status_until:
            return
        cur = self.page.url().toString()
        title = self.page.title() or cur
        if ok:
            self.status_lbl.setText(f"已就绪：{title[:36]} · 点右上「一键抓取当前页全部爆款视频」回主界面即可高清预览")
        else:
            self.status_lbl.setText(f"加载受阻：{cur[:36]} · 建议点「用本机 Edge/Chrome 专窗打开」")

    def _on_open_in_system_browser(self) -> None:
        cur = self.url_edit.text().strip() or self.page.url().toString()
        if cur in ("", "about:blank"):
            cur = ""
        try:
            if hasattr(self._service, "radar_hub") and hasattr(self._service.radar_hub, "launch_system_browser"):
                res = self._service.radar_hub.launch_system_browser(
                    platform_id=self.current_platform or "qianchuan",
                    url=cur,
                )
                b_name = res.get("browser_name") or "本机浏览器"
                self.status_lbl.setText(f"已在 {b_name} 持久化专窗打开（端口 {res.get('cdp_port', 19223)} 已自动连接）！")
                self._main_win.bridge.push_event({"type": "radar_system_browser_launched", "data": res})
                return
        except Exception as exc:
            self.status_lbl.setText(f"启动本机 Chrome/Edge 失败：{exc}")
            return
        if cur.startswith(("http://", "https://")):
            QDesktopServices.openUrl(QUrl(cur))

    def open_platform(
        self,
        platform_id: str = "qianchuan",
        url: str = "",
        *,
        show_window: bool = True,
        force_navigate: bool = False,
        login_prompt: str = "",
    ) -> dict[str, Any]:
        platforms = self._get_platforms()
        explicit_url = str(url or "").strip()
        pid = str(platform_id or "qianchuan").strip() or "qianchuan"

        default_url = ""
        rank_url = ""
        for p in platforms:
            if p["id"] == pid:
                rank_url = str(p.get("rank_url") or p.get("url") or "").strip()
                default_url = rank_url or str(p.get("url") or "").strip()
                break
        if not default_url and pid.startswith("ali_1688"):
            default_url = "https://www.1688.com/"
        if not default_url and platforms:
            default_url = str(platforms[0].get("rank_url") or platforms[0].get("url") or "")

        page, view = self._ensure_tab(pid)
        self.current_platform = pid
        self.stack.setCurrentWidget(view)

        cur_enc = bytes(page.url().toEncoded()).decode("ascii", errors="ignore").strip()
        cur_url = self._format_qurl_display(page.url()).strip()
        tab_already_loaded = bool(cur_enc and cur_enc != "about:blank")
        tab_already_logged_in = tab_already_loaded and not self._is_login_url(cur_enc)

        # CRITICAL FIX: Never wipe out an already-loaded/logged-in tab unless force_navigate=True
        # or an explicit deep link different from generic login/home entry was explicitly requested!
        should_navigate = False
        target_url = explicit_url or default_url
        target_qurl = self._to_safe_web_qurl(target_url) if target_url else QUrl()
        target_enc = bytes(target_qurl.toEncoded()).decode("ascii", errors="ignore").strip() if target_url else ""
        if not tab_already_loaded:
            should_navigate = bool(target_url)
            if self._is_login_url(target_url) and rank_url and not self._is_login_url(rank_url):
                target_url = rank_url
                target_qurl = self._to_safe_web_qurl(target_url)
                target_enc = bytes(target_qurl.toEncoded()).decode("ascii", errors="ignore").strip()
        elif force_navigate and explicit_url and target_enc != cur_enc:
            should_navigate = True
        elif explicit_url and not self._is_login_url(explicit_url) and target_enc not in (default_url, cur_enc) and not tab_already_logged_in:
            should_navigate = True

        if should_navigate and target_url:
            self.url_edit.setText(self._format_qurl_display(target_qurl))
            view.setUrl(target_qurl)
        else:
            self.url_edit.setText(cur_url)
            lbl = self._plat_short_names.get(pid, pid)
            self.status_lbl.setText(f"已切回常驻标签 [{lbl}]（保留原登录态与筛选页面，无需重新登录）")

        if login_prompt:
            self._pinned_status_until = time.monotonic() + 9.0
            self.status_lbl.setText(str(login_prompt))
            self.status_lbl.setStyleSheet(
                "border: 1px solid #F59E0B; background: #FFFBEB; color: #B45309; font-weight: 700; font-size: 11.5px; border-radius: 5px; padding: 3px 8px;"
            )
        elif time.monotonic() >= self._pinned_status_until:
            self.status_lbl.setStyleSheet("border: none; color: #475569; font-size: 11.5px;")

        self._refresh_tab_button_styles()
        if show_window:
            if self.isMinimized():
                self.showNormal()
            else:
                self.show()
            _force_show_window_win32(self)
            self.raise_()
            self.activateWindow()
        return self.get_status()

    def _bind_single_shot_tab_js(self, tab_id: str, page: _RadarWebPage, js_code: str, delay_ms: int = 380) -> None:
        """Execute `js_code` exactly once as soon as `page` commits a non-blank, non-login document.

        Avoids two real QtWebEngine traps:
        1) `loadFinished(False)` firing prematurely when `about:blank` is canceled by `view.setUrl(...)`;
        2) `loadFinished(True)` hanging >15s on heavy sites (`1688.com`) when a background STUN/beacon probe times out
           even though `location.href` and `document.body` are already interactive.
        """
        prev = self._pending_tab_load_handlers.pop(tab_id, None)
        if isinstance(prev, dict):
            old_cb = prev.get("cb")
            old_tm = prev.get("timer")
            if old_tm is not None:
                try:
                    old_tm.stop()
                    old_tm.deleteLater()
                except Exception:
                    pass
            if old_cb is not None:
                try:
                    page.loadFinished.disconnect(old_cb)
                except Exception:
                    pass
        elif prev is not None:
            try:
                page.loadFinished.disconnect(prev)
            except Exception:
                pass

        state: dict[str, Any] = {"fired": False, "ticks": 0, "probing": False}
        poll_timer = QTimer(self)
        poll_timer.setInterval(450)

        def _cleanup() -> None:
            cur = self._pending_tab_load_handlers.get(tab_id)
            if isinstance(cur, dict) and cur.get("timer") is poll_timer:
                self._pending_tab_load_handlers.pop(tab_id, None)
            try:
                poll_timer.stop()
                poll_timer.deleteLater()
            except Exception:
                pass
            try:
                page.loadFinished.disconnect(_after_load)
            except Exception:
                pass

        def _fire_once() -> None:
            if state["fired"]:
                return
            state["fired"] = True
            _cleanup()
            if not self._is_login_url(page.url().toString()):
                QTimer.singleShot(max(80, int(delay_ms)), lambda: page.runJavaScript(js_code))

        def _probe_dom_ready() -> None:
            if state["fired"] or state["probing"]:
                return
            state["ticks"] += 1
            if state["ticks"] > 45:
                _cleanup()
                return
            cur_u = page.url().toString().strip()
            if not cur_u or cur_u == "about:blank":
                return
            if self._is_login_url(cur_u):
                _cleanup()
                return
            state["probing"] = True

            def _on_probe(res: Any) -> None:
                state["probing"] = False
                if bool(res) and not state["fired"]:
                    _fire_once()

            try:
                page.runJavaScript(
                    "Boolean(location && location.href && location.href !== 'about:blank' && document && document.body && document.readyState !== 'loading')",
                    _on_probe,
                )
            except Exception:
                state["probing"] = False

        def _after_load(ok: bool) -> None:
            if state["fired"]:
                return
            cur_u = page.url().toString().strip()
            if not cur_u or cur_u == "about:blank":
                return
            if self._is_login_url(cur_u):
                _cleanup()
                return
            if ok:
                _fire_once()
            else:
                _probe_dom_ready()

        poll_timer.timeout.connect(_probe_dom_ready)
        self._pending_tab_load_handlers[tab_id] = {"cb": _after_load, "timer": poll_timer}
        page.loadFinished.connect(_after_load)
        poll_timer.start()

    def run_1688_image_search(
        self,
        *,
        image_path: str,
        js_code: str,
        show_window: bool = True,
    ) -> dict[str, Any]:
        """Switch to persistent `ali_1688` tab, arm native `chooseFiles`, and auto-inject product JPEG into 1688 image search."""
        has_auth = self.has_platform_auth_cookie("ali_1688")
        page, view = self._ensure_tab("ali_1688")
        if image_path and Path(image_path).is_file():
            page.arm_upload_files([image_path])

        cur_u = page.url().toString().strip()
        on_1688_home = bool(
            cur_u
            and cur_u != "about:blank"
            and not self._is_login_url(cur_u)
            and re.match(r"^https?://(?:www\.)?1688\.com(?:/|\?|$)", cur_u, flags=re.I)
        )
        prompt = ""
        if not has_auth:
            self._pending_1688_image_task = {"image_path": image_path, "js_code": js_code}
            prompt = "首次以图搜 1688 货源请先扫码登录一次（Cookie 永久保存），登录成功后将自动上传该商品图搜同款！"

        st = self.open_platform(
            platform_id="ali_1688",
            url="https://www.1688.com/",
            show_window=show_window,
            force_navigate=not on_1688_home,
            login_prompt=prompt,
        )
        if js_code:
            if on_1688_home:
                QTimer.singleShot(220, lambda: page.runJavaScript(js_code))
            else:
                self._bind_single_shot_tab_js("ali_1688", page, js_code, delay_ms=350)
        return {**st, "need_1688_login": not has_auth}

    def run_qianchuan_push(
        self,
        *,
        video_paths: list[str],
        js_code: str,
        show_window: bool = True,
    ) -> dict[str, Any]:
        """Switch to persistent `qianchuan` tab, arm native multi-file `chooseFiles`, and pop the Qianchuan batch uploader drawer."""
        has_auth = self.has_platform_auth_cookie("qianchuan")
        page, _ = self._ensure_tab("qianchuan")
        if video_paths:
            page.arm_upload_files(video_paths)
        if not show_window and not js_code:
            return {"ok": True, "rearmed": len(video_paths)}
        cur_u = page.url().toString().strip()
        already_on_qc = bool(
            cur_u
            and cur_u != "about:blank"
            and not self._is_login_url(cur_u)
            and "qianchuan.jinritemai.com" in cur_u.lower()
        )
        prompt = "" if has_auth else "请先在内置千川标签扫码登录（Cookie 永久保留），登录后点右下角「 推送裂变成片」一键直传！"
        st = self.open_platform(
            platform_id="qianchuan",
            url="https://qianchuan.jinritemai.com/",
            show_window=show_window,
            force_navigate=not already_on_qc,
            login_prompt=prompt,
        )
        if js_code:
            if already_on_qc:
                QTimer.singleShot(250, lambda: page.runJavaScript(js_code))
            else:
                self._bind_single_shot_tab_js("qianchuan", page, js_code, delay_ms=600)
        return {**st, "need_login": not has_auth}

    def run_qianchuan_cleaner(
        self,
        *,
        js_code: str,
        show_window: bool = True,
    ) -> dict[str, Any]:
        has_auth = self.has_platform_auth_cookie("qianchuan")
        page, _ = self._ensure_tab("qianchuan")
        cur_u = page.url().toString().strip()
        already_on_qc = bool(
            cur_u
            and cur_u != "about:blank"
            and not self._is_login_url(cur_u)
            and "qianchuan.jinritemai.com" in cur_u.lower()
        )
        st = self.open_platform(
            platform_id="qianchuan",
            url="https://qianchuan.jinritemai.com/",
            show_window=show_window,
            force_navigate=not already_on_qc,
            login_prompt="" if has_auth else "请先登录巨量千川，随后进入「工具 -> 视频库」点击右下角「 废片扫描清理」！",
        )
        if js_code:
            if already_on_qc:
                QTimer.singleShot(250, lambda: page.runJavaScript(js_code))
            else:
                self._bind_single_shot_tab_js("qianchuan", page, js_code, delay_ms=600)
        return {**st, "need_login": not has_auth}

    def get_status(self) -> dict[str, Any]:
        cur_url = self._format_qurl_display(self.page.url())
        ck_map = self.get_cookie_online_map()
        tabs_info: list[dict[str, Any]] = []
        for pid, pg in self._pages.items():
            u = self._format_qurl_display(pg.url())
            loaded = bool(u and u != "about:blank")
            base_pid = "ali_1688" if pid.startswith("ali_1688") else pid
            is_logged = bool(loaded and self._is_tab_authenticated(pid, u, ck_map))
            tabs_info.append(
                {
                    "platform_id": pid,
                    "short": self._plat_short_names.get(pid, pid),
                    "url": u,
                    "title": pg.title(),
                    "loaded": loaded,
                    "logged_in": is_logged,
                    "has_auth_cookie": bool(ck_map.get(base_pid, False)),
                    "active": pid == self.current_platform,
                }
            )
        any_loaded = any(t["loaded"] for t in tabs_info)
        return {
            "ok": True,
            "opened": bool(self.isVisible() or any_loaded),
            "visible": bool(self.isVisible()),
            "current_platform": self.current_platform,
            "current_url": cur_url,
            "page_title": self.page.title(),
            "tabs": tabs_info,
            "cookie_online_map": ck_map,
            "persistent_profile": str((self._main_win.store.root / "radar_browser_profile").resolve()),
        }

    def eval_js_async(self, platform_id: str, js_code: str, on_done: Any = None) -> None:
        """Evaluate synchronous OR async Promise-returning JS IIFEs on a Built-in Browser tab."""
        pid = str(platform_id or self.current_platform or "qianchuan").strip()
        pg, _ = self._ensure_tab(pid)
        settled = {"done": False, "polls": 0}
        req_id = f"ev_{time.monotonic_ns()}_{id(settled) & 0xFFFF}"

        def _finish(payload: dict[str, Any]) -> None:
            if settled["done"]:
                return
            settled["done"] = True
            if callable(on_done):
                on_done(payload)

        wrapped_js = f"""(() => {{
          try {{
            window.__GUASHOP_ASYNC_EVAL__ = window.__GUASHOP_ASYNC_EVAL__ || {{}};
            const out = eval({json.dumps(js_code, ensure_ascii=False)});
            if (out && typeof out.then === "function") {{
              window.__GUASHOP_ASYNC_EVAL__[{json.dumps(req_id)}] = {{ pending: true }};
              out.then(
                (val) => {{ window.__GUASHOP_ASYNC_EVAL__[{json.dumps(req_id)}] = {{ pending: false, ok: true, value: val }}; }},
                (err) => {{ window.__GUASHOP_ASYNC_EVAL__[{json.dumps(req_id)}] = {{ pending: false, ok: false, error: String(err) }}; }}
              );
              return "__GS_PROMISE_PENDING__";
            }}
            return out;
          }} catch (e) {{
            return {{ __gs_sync_err__: String(e) }};
          }}
        }})()"""

        poll_js = f"""(() => {{
          const box = window.__GUASHOP_ASYNC_EVAL__ && window.__GUASHOP_ASYNC_EVAL__[{json.dumps(req_id)}];
          if (!box) return JSON.stringify({{ pending: false, ok: false, error: "missing_eval_slot" }});
          if (box.pending) return "__GS_PROMISE_PENDING__";
          delete window.__GUASHOP_ASYNC_EVAL__[{json.dumps(req_id)}];
          return JSON.stringify(box);
        }})()"""

        def _poll_promise() -> None:
            if settled["done"]:
                return
            settled["polls"] += 1
            if settled["polls"] > 75:
                _finish({"ok": False, "error": "内置标签异步脚本等待超时"})
                return

            def _on_poll(p_res: Any) -> None:
                if settled["done"]:
                    return
                if p_res == "__GS_PROMISE_PENDING__":
                    QTimer.singleShot(110, _poll_promise)
                    return
                if isinstance(p_res, str) and p_res.startswith("{"):
                    try:
                        obj = json.loads(p_res)
                        if obj.get("ok"):
                            _finish({"ok": True, "platform_id": pid, "url": pg.url().toString(), "result": obj.get("value")})
                        else:
                            _finish({"ok": False, "platform_id": pid, "error": str(obj.get("error") or "脚本执行异常")})
                        return
                    except Exception:
                        pass
                _finish({"ok": True, "platform_id": pid, "url": pg.url().toString(), "result": p_res})

            try:
                pg.runJavaScript(poll_js, 0, _on_poll)
            except TypeError:
                pg.runJavaScript(poll_js, _on_poll)

        def _cb(res: Any) -> None:
            if settled["done"]:
                return
            if res == "__GS_PROMISE_PENDING__":
                QTimer.singleShot(110, _poll_promise)
                return
            if isinstance(res, dict) and "__gs_sync_err__" in res:
                _finish({"ok": False, "platform_id": pid, "error": str(res["__gs_sync_err__"])})
                return
            _finish({"ok": True, "platform_id": pid, "url": pg.url().toString(), "result": res})

        QTimer.singleShot(9500, lambda: _finish({"ok": False, "error": "内置标签脚本执行超时"}))
        try:
            pg.runJavaScript(wrapped_js, 0, _cb)
        except TypeError:
            pg.runJavaScript(wrapped_js, _cb)

    def probe_row_stream_async(self, platform_id: str, title: str, cover_url: str, on_done: Callable[[str], None]) -> None:
        """Non-blocking Qt main-thread stream extractor for an encrypted-ID Compass/Buyin row."""
        pid = str(platform_id or self.current_platform or "compass").strip() or "compass"
        if pid not in self._pages or not hasattr(self._service, "radar_hub"):
            on_done("")
            return
        pg = self._pages[pid]
        cur_u = pg.url().toString()
        if not cur_u or cur_u == "about:blank" or self._is_login_url(cur_u):
            on_done("")
            return
        hub = self._service.radar_hub
        start_js = hub.build_row_stream_probe_js(title, cover_url, mode="start")
        poll_js = hub.build_row_stream_probe_js(title, cover_url, mode="poll")
        state = {"step": 0, "done": False}

        def _finish(url_str: str) -> None:
            if state["done"]:
                return
            state["done"] = True
            on_done(url_str)

        def _poll_once() -> None:
            if state["done"]:
                return
            state["step"] += 1
            if state["step"] > 10:
                _finish("")
                return

            def _on_poll(raw_str: Any) -> None:
                if state["done"]:
                    return
                if isinstance(raw_str, str) and raw_str.startswith("{"):
                    try:
                        obj = json.loads(raw_str)
                        u_found = str(obj.get("url") or "").strip()
                        if u_found.startswith(("http://", "https://")):
                            _finish(u_found)
                            return
                        if obj.get("done"):
                            _finish("")
                            return
                    except Exception:
                        pass
                QTimer.singleShot(190, _poll_once)

            try:
                pg.runJavaScript(poll_js, 0, _on_poll)
            except TypeError:
                pg.runJavaScript(poll_js, _on_poll)

        try:
            pg.runJavaScript(start_js, 0, lambda _r: QTimer.singleShot(200, _poll_once))
        except TypeError:
            pg.runJavaScript(start_js, lambda _r: QTimer.singleShot(200, _poll_once))

    def patrol_page_async(
        self,
        *,
        platform_id: str,
        url: str,
        peer_name: str = "",
        on_done: Any = None,
    ) -> None:
        """Patrol a peer creator/shop page inside Built-in Browser:
        - Automatically checks persistent Cookie & live DOM login gates;
        - If NOT logged in, pops Built-in Browser visibly to foreground so user logs in once and permanently retains Cookies;
        - If logged in, extracts ONLY live page-local video items (never polluting with global `radar-items.json`).
        """
        if not hasattr(self._service, "radar_hub"):
            if callable(on_done):
                on_done({"ok": False, "error": "榜单嗅探模块尚未初始化", "items": []})
            return

        pid = str(platform_id or "douyin").strip() or "douyin"
        short_lbl = self._plat_short_names.get(pid, pid)
        pg, vw = self._ensure_tab(pid)
        target_qurl = self._to_safe_web_qurl(url)
        target_enc = bytes(target_qurl.toEncoded()).decode("ascii", errors="ignore").strip()
        cur_enc = bytes(pg.url().toEncoded()).decode("ascii", errors="ignore").strip()

        settled = {"done": False, "step": 0}

        def _finish(payload: dict[str, Any]) -> None:
            if settled["done"]:
                return
            settled["done"] = True
            if callable(on_done):
                on_done(payload)

        def _pop_builtin_for_login(live_href: str) -> None:
            self._pending_login_patrol[pid] = str(peer_name or short_lbl)
            self.current_platform = pid
            self.stack.setCurrentWidget(vw)
            self.url_edit.setText(live_href or self._format_qurl_display(target_qurl))
            prompt_txt = (
                f"检测到【{short_lbl}】尚未登录：请在此内置浏览器扫码登录一次，Cookie 将永久保留，后续巡检与采集自动免登调用！"
            )
            self._pinned_status_until = time.monotonic() + 12.0
            self.status_lbl.setText(prompt_txt)
            self.status_lbl.setStyleSheet(
                "border: 1px solid #F59E0B; background: #FFFBEB; color: #B45309; font-weight: 700; font-size: 11.5px; border-radius: 5px; padding: 3px 8px;"
            )
            self._refresh_tab_button_styles()
            if self.isMinimized():
                self.showNormal()
            else:
                self.show()
            _force_show_window_win32(self)
            self.raise_()
            self.activateWindow()
            _finish(
                {
                    "ok": True,
                    "need_login": True,
                    "opened_builtin_login": True,
                    "platform": pid,
                    "platform_label": short_lbl,
                    "url": live_href or url,
                    "items": [],
                }
            )

        sniffer_js = self._service.radar_hub.get_browser_sniffer_js()
        peer_json = json.dumps(str(peer_name or "").strip(), ensure_ascii=False)
        probe_js = f"""(() => {{
          try {{
            const href = String(location.href || "");
            const title = String(document.title || "");
            const ready = String(document.readyState || "");
            const low = href.toLowerCase();
            const isLoginUrl = /(\\/login|\\/account\\/login|\\/passport|sso\\.oceanengine|id\\.kuaishou\\.com|chanmama\\.com\\/login|login\\.1688\\.com|sec\\.1688\\.com|verifycenter)/i.test(low);
            const modalEl = document.querySelector('#douyin-login, [id*="login-full-panel"], [class*="login-guide-container"], [class*="login-mask"], [class*="passport-login"], input[type="password"]');
            const modalVisible = Boolean(modalEl && (modalEl.offsetParent !== null || getComputedStyle(modalEl).display !== "none"));
            const bodyTxt = String((document.body && document.body.innerText) || "").slice(0, 1600);
            const hasVerifyGate = /验证码中间页|安全验证|请完成验证|扫码登录|登录后免费畅享/.test(title + " " + bodyTxt);
            const wantName = {peer_json};
            let discoveredHome = "";
            if (wantName) {{
              const links = Array.from(document.querySelectorAll('a[href*="/user/"], a[href*="/profile/"], a[href*="/bloggerDetail/"], a[href*="/authorDetail/"]'));
              for (const a of links) {{
                const at = String(a.innerText || a.textContent || "").trim();
                const ah = String(a.href || "").trim();
                if (ah && (!at || at.includes(wantName) || wantName.includes(at))) {{
                  discoveredHome = ah;
                  break;
                }}
              }}
            }}
            const rawSnap = {sniffer_js};
            const snapObj = typeof rawSnap === "string" ? JSON.parse(rawSnap) : (rawSnap || {{ items: [] }});
            const snapItems = Array.isArray(snapObj.items) ? snapObj.items : [];
            if (snapItems.length > 0) {{
              const allLinks = Array.from(document.querySelectorAll('a[href]'));
              const allVideos = Array.from(document.querySelectorAll('video'));
              for (const it of snapItems) {{
                const sh = String(it.share_url || "");
                const vu = String(it.video_url || "");
                let cardEl = null;
                if (sh) {{
                  const hitA = allLinks.find((a) => a.href === sh || (it.aweme_id && String(a.href || "").includes(it.aweme_id)));
                  if (hitA) cardEl = hitA.closest('li, [class*="card"], [class*="item"], tr') || hitA.parentElement;
                }}
                if (!cardEl && vu) {{
                  const hitV = allVideos.find((v) => v.currentSrc === vu || v.src === vu);
                  if (hitV) cardEl = hitV.closest('li, [class*="card"], [class*="item"], tr') || hitV.parentElement;
                }}
                if (cardEl) {{
                  it.card_text = String(cardEl.textContent || cardEl.innerText || "").replace(/\\s+/g, " ").trim().slice(0, 320);
                }}
              }}
            }}
            return JSON.stringify({{
              href,
              title,
              ready,
              isLoginUrl,
              modalVisible,
              hasVerifyGate,
              discoveredHome,
              items: snapItems,
            }});
          }} catch (e) {{
            return JSON.stringify({{ err: String(e), items: [] }});
          }}
        }})()"""

        def _poll_step() -> None:
            if settled["done"]:
                return
            settled["step"] += 1
            step_n = settled["step"]

            def _on_probe(res_raw: Any) -> None:
                if settled["done"]:
                    return
                parsed: dict[str, Any] = {}
                if isinstance(res_raw, str) and res_raw.startswith("{"):
                    try:
                        parsed = json.loads(res_raw)
                    except Exception:
                        parsed = {}
                live_href = str(parsed.get("href") or self._format_qurl_display(pg.url()) or url)
                ready_st = str(parsed.get("ready") or "")
                is_login_u = bool(parsed.get("isLoginUrl") or self._is_login_url(live_href))
                modal_vis = bool(parsed.get("modalVisible"))
                verify_gate = bool(parsed.get("hasVerifyGate"))
                items_list = [x for x in (parsed.get("items") or []) if isinstance(x, dict)]
                disc_home = str(parsed.get("discoveredHome") or "").strip()
                has_ck = self.has_platform_auth_cookie(pid)

                if is_login_u:
                    _pop_builtin_for_login(live_href)
                    return

                if not has_ck and (modal_vis or verify_gate) and len(items_list) == 0 and step_n >= 2:
                    _pop_builtin_for_login(live_href)
                    return

                if len(items_list) > 0:
                    if not has_ck and pid == "douyin" and (modal_vis or verify_gate):
                        # Douyin unauthenticated page popped login gate; still prompt user to log in so Cookie is retained
                        _pop_builtin_for_login(live_href)
                        return
                    _finish(
                        {
                            "ok": True,
                            "need_login": False,
                            "opened_builtin_login": False,
                            "platform": pid,
                            "platform_label": short_lbl,
                            "url": live_href,
                            "discovered_home_url": disc_home,
                            "items": items_list,
                        }
                    )
                    return

                if step_n >= 8 and ready_st in ("interactive", "complete", ""):
                    if not has_ck:
                        _pop_builtin_for_login(live_href)
                        return
                    _finish(
                        {
                            "ok": True,
                            "need_login": False,
                            "opened_builtin_login": False,
                            "platform": pid,
                            "platform_label": short_lbl,
                            "url": live_href,
                            "discovered_home_url": disc_home,
                            "items": [],
                        }
                    )
                    return

                QTimer.singleShot(420, _poll_step)

            try:
                pg.runJavaScript(probe_js, 0, _on_probe)
            except TypeError:
                pg.runJavaScript(probe_js, _on_probe)

        QTimer.singleShot(11500, lambda: _pop_builtin_for_login(url) if not self.has_platform_auth_cookie(pid) else _finish({"ok": True, "need_login": False, "items": []}))

        if target_enc and target_enc != cur_enc:
            vw.setUrl(target_qurl)
            QTimer.singleShot(750, _poll_step)
        else:
            QTimer.singleShot(180, _poll_step)

    def sniff_current_page_async(self, on_done: Any = None, platform_id: str = "") -> None:
        if not hasattr(self._service, "radar_hub"):
            err = {"ok": False, "error": "榜单嗅探模块尚未初始化"}
            if callable(on_done):
                on_done(err)
            return

        target_pid = str(platform_id or self.current_platform or "qianchuan").strip()
        target_page, _ = self._ensure_tab(target_pid)
        js_code = self._service.radar_hub.get_browser_sniffer_js()
        settled = {"done": False}

        def _finish(payload: dict[str, Any]) -> None:
            if settled["done"]:
                return
            settled["done"] = True
            if callable(on_done):
                on_done(payload)

        def _on_js_result(raw_res: Any) -> None:
            if settled["done"]:
                return
            try:
                ingested = self._service.radar_hub.ingest_sniffed_items(
                    raw_res if raw_res is not None else {"items": []},
                    platform=target_pid or "auto",
                )
                added = int(ingested.get("added") or 0)
                total = int(ingested.get("total") or len(ingested.get("items") or []))
                self.status_lbl.setText(f"抓取完成：本次新增 {added} 条（选品池共 {total} 条），已同步回主窗口，可直接在主窗口播放预览！")
                self._main_win.bridge.push_event({"type": "radar_sniffed", "data": ingested})
                _finish(ingested)
            except Exception as exc:
                self.status_lbl.setText(f"嗅探解析失败：{exc}")
                _finish({"ok": False, "error": str(exc)})

        QTimer.singleShot(8500, lambda: _finish({"ok": False, "error": "内置浏览器页面脚本响应超时，请确认页面已加载完成"}))
        trigger_iframes_js = (
            "try { Array.from(document.querySelectorAll('iframe')).forEach(f => "
            "f && f.contentWindow && f.contentWindow.postMessage({type:'GUASHOP_TRIGGER_HARVEST'}, '*')); } catch(_) {}; "
            + js_code
        )
        try:
            target_page.runJavaScript(trigger_iframes_js, 0, _on_js_result)
        except TypeError:
            target_page.runJavaScript(trigger_iframes_js, _on_js_result)

    def force_destroy(self) -> None:
        self._allow_destroy = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._allow_destroy:
            # Hide instead of destroying so login session & open ranking tab remain instant!
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)


class WebBridge(QObject):
    """Asynchronous JSON RPC bridge exposed to frontend `window.channel.objects.bridge`."""

    event = Signal(str)
    reply = Signal(str)

    def __init__(self, window: "MainWindow", service: Service) -> None:
        super().__init__(window)
        self._window = window
        self._service = service
        self._rpc_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="guashop-rpc")

    def push_event(self, payload: dict[str, Any]) -> None:
        try:
            self.event.emit(json.dumps(payload, ensure_ascii=False))
            if isinstance(payload, dict):
                ev_type = str(payload.get("type") or "")
                if (
                    ev_type in (
                        "telemetry_log",
                        "telemetry_logs_cleared",
                        "job_updated",
                        "progress",
                        "job_progress",
                        "job",
                        "activate_main_window",
                        "builtin_native_video_preview",
                        "radar_harvest_prefs_changed",
                        "browser_batch_video_action",
                        "switch_embedded_browser_tab",
                    )
                    and hasattr(self._window, "_telemetry_signal")
                ):
                    self._window._telemetry_signal.emit(dict(payload))
                if (
                    ev_type == "promo_monitor_hit"
                    and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
                    and hasattr(self._window, "_promo_alert_signal")
                ):
                    self._window._promo_alert_signal.emit(dict(payload.get("data") or {}))
        except Exception:
            pass

    @Slot(str)
    def invoke(self, raw_json: str) -> None:
        try:
            req = json.loads(raw_json)
        except Exception:
            return
        req_id = req.get("id")
        method = str(req.get("method") or "")
        args = req.get("args") or {}

        # Native Qt UI-thread dialogs, OS Clipboard, Native GPU Video Player & Built-in Radar Login Browser controls
        if method in (
            "pick_files",
            "pick_folder",
            "open_folder",
            "reveal_file",
            "open_local_file",
            "native_video_preview",
            "open_external_url",
            "open_url",
            "clipboard_set",
            "clipboard_get",
            "log_window_toggle",
            "log_window_open",
            "log_window_close",
            "log_window_status",
            "log_window_clear",
        ):
            try:
                res = self._window.handle_ui_dialog(method, args)
                self.reply.emit(json.dumps({"id": req_id, "ok": True, "result": res}, ensure_ascii=False))
            except Exception as exc:
                self.reply.emit(json.dumps({"id": req_id, "ok": False, "error": str(exc)}, ensure_ascii=False))
            return

        if method == "radar_embed_open":
            try:
                emb = self._window.ensure_embedded_edge()

                def _on_emb_open(payload: dict[str, Any]) -> None:
                    if payload.get("ok") is False:
                        self.reply.emit(
                            json.dumps(
                                {"id": req_id, "ok": False, "error": str(payload.get("error") or "启动内嵌浏览器失败")},
                                ensure_ascii=False,
                            )
                        )
                    else:
                        self.reply.emit(json.dumps({"id": req_id, "ok": True, "result": payload}, ensure_ascii=False))

                emb.open_tab_async(
                    platform_id=str(args.get("platform_id") or args.get("platform") or "compass"),
                    url=str(args.get("url") or ""),
                    force_navigate=bool(args.get("force_navigate", False)),
                    on_done=_on_emb_open,
                )
            except Exception as exc:
                self.reply.emit(json.dumps({"id": req_id, "ok": False, "error": str(exc)}, ensure_ascii=False))
            return

        if method in (
            "radar_browser_open",
            "radar_browser_status",
            "radar_browser_close",
            "radar_embed_status",
            "radar_embed_sync_rect",
            "radar_embed_set_visible",
            "radar_embed_popout",
            "radar_embed_reembed",
            "radar_embed_reposition",
            "radar_embed_close_tab",
            "radar_embed_nav",
        ):
            try:
                res = self._window.handle_radar_browser_sync(method, args)
                self.reply.emit(json.dumps({"id": req_id, "ok": True, "result": res}, ensure_ascii=False))
            except Exception as exc:
                self.reply.emit(json.dumps({"id": req_id, "ok": False, "error": str(exc)}, ensure_ascii=False))
            return

        if method == "radar_browser_sniff":
            try:
                rb = self._window.ensure_radar_browser()

                def _on_sniff(payload: dict[str, Any]) -> None:
                    if payload.get("ok") is False:
                        self.reply.emit(json.dumps({"id": req_id, "ok": False, "error": str(payload.get("error") or "嗅探失败")}, ensure_ascii=False))
                    else:
                        self.reply.emit(json.dumps({"id": req_id, "ok": True, "result": payload}, ensure_ascii=False))

                rb.sniff_current_page_async(_on_sniff)
            except Exception as exc:
                self.reply.emit(json.dumps({"id": req_id, "ok": False, "error": str(exc)}, ensure_ascii=False))
            return

        def _bg() -> None:
            try:
                res = self._service.dispatch_rpc(method, args)
                out = json.dumps({"id": req_id, "ok": True, "result": res}, ensure_ascii=False)
            except Exception as exc:
                code = getattr(exc, "code", "")
                lic_state = getattr(exc, "state", None)
                err_payload: dict[str, Any] = {"id": req_id, "ok": False, "error": str(exc), "code": code}
                if isinstance(lic_state, dict) and lic_state:
                    err_payload["license_state"] = lic_state
                out = json.dumps(err_payload, ensure_ascii=False)
            self.reply.emit(out)

        if getattr(self, "_shutting_down", False):
            return
        try:
            self._rpc_pool.submit(_bg)
        except RuntimeError:
            pass

    def shutdown(self) -> None:
        self._shutting_down = True
        self._rpc_pool.shutdown(wait=False, cancel_futures=True)


class _DropAwareWebEngineView(QWebEngineView):
    """QWebEngineView that intercepts Windows Explorer file/folder drag-and-drop (including on Chromium child delegates)
    and forwards real local paths (`D:/.../*.mp4` or folders) to the frontend via `bridge.push_event`."""

    def __init__(self, main_win: "MainWindow") -> None:
        super().__init__(main_win)
        self._main_win = main_win
        self.setAcceptDrops(True)
        for ch in self.findChildren(QWidget):
            ch.setAcceptDrops(True)
            ch.installEventFilter(self)

    @staticmethod
    def extract_local_paths(mime: Any) -> list[str]:
        if mime is None or not hasattr(mime, "hasUrls") or not mime.hasUrls():
            return []
        paths: list[str] = []
        seen: set[str] = set()
        for u in mime.urls():
            if u.isLocalFile():
                lp = str(u.toLocalFile() or "").strip()
                if lp and lp not in seen:
                    seen.add(lp)
                    paths.append(lp)
        return paths

    def _dispatch_dropped_paths(self, paths: list[str]) -> bool:
        clean = [str(p).strip() for p in (paths or []) if str(p).strip()]
        if not clean:
            return False
        if hasattr(self._main_win, "bridge") and self._main_win.bridge is not None:
            self._main_win.bridge.push_event({"type": "native_files_dropped", "paths": clean})
        return True

    def childEvent(self, event: Any) -> None:
        super().childEvent(event)
        try:
            child = event.child()
            if isinstance(child, QWidget):
                child.setAcceptDrops(True)
                child.installEventFilter(self)
        except Exception:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        et = event.type()
        if et in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            paths = self.extract_local_paths(getattr(event, "mimeData", lambda: None)())
            if paths:
                event.acceptProposedAction()
                return True
        elif et == QEvent.Type.Drop:
            paths = self.extract_local_paths(getattr(event, "mimeData", lambda: None)())
            if paths:
                event.acceptProposedAction()
                self._dispatch_dropped_paths(paths)
                return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event: Any) -> None:
        if self.extract_local_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: Any) -> None:
        if self.extract_local_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: Any) -> None:
        paths = self.extract_local_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._dispatch_dropped_paths(paths)
            return
        super().dropEvent(event)


def _format_mmss(sec: float) -> str:
    s = max(0, int(round(float(sec or 0.0))))
    if s >= 3600:
        return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"


class NativeVideoPreviewDialog(QDialog):
    """Zero-proxy, zero-transcode Native GPU H.264/HEVC Video Player Dialog (`QMediaPlayer` + `QVideoWidget`)."""

    def __init__(self, main_win: "MainWindow") -> None:
        super().__init__(main_win)
        self._main_win = main_win
        self._item_id = ""
        self._platform_id = ""
        self._platform_label = "目标平台"
        self._local_path = ""
        self._fallback_relay_url: QUrl | None = None
        self._tried_fallback = False
        self._slider_dragging = False
        self._reported_dur = False

        self.setWindowTitle("带货视频原画直连硬解播放器（零代理转码）")
        self.resize(585, 790)
        self.setMinimumSize(575, 620)
        self.setStyleSheet(
            "QDialog { background: #FFFFFF; }"
            "QLabel { color: #0F172A; font-size: 12px; }"
            "QPushButton { background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 6px; padding: 6px 12px; color: #0F172A; font-weight: 600; font-size: 12px; }"
            "QPushButton:hover { background: #F1F5F9; border-color: #94A3B8; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        top_row = QHBoxLayout()
        self.mode_badge = QLabel("原画直连播放", self)
        self.mode_badge.setStyleSheet(
            "background: #ECFDF5; color: #059669; border: 1px solid #A7F3D0; border-radius: 5px; padding: 2px 8px; font-weight: 700; font-size: 11.5px;"
        )
        self.dur_pill = QLabel("时长 --:--", self)
        self.dur_pill.setStyleSheet(
            "background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; border-radius: 5px; padding: 2px 8px; font-weight: 700; font-size: 11.5px;"
        )
        top_row.addWidget(self.mode_badge)
        top_row.addStretch(1)
        top_row.addWidget(self.dur_pill)
        root.addLayout(top_row)

        self.video_widget = QVideoWidget(self)
        self.video_widget.setStyleSheet("background: #0B1120; border-radius: 8px;")
        root.addWidget(self.video_widget, 1)

        self.status_bar_lbl = QLabel("正在直连加载高清原画音视频流...", self)
        self.status_bar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_bar_lbl.setWordWrap(True)
        self.status_bar_lbl.setStyleSheet(
            "background: #F1F5F9; color: #334155; border-radius: 5px; padding: 4px 8px; font-size: 11.5px;"
        )
        root.addWidget(self.status_bar_lbl)

        self.relogin_box = QWidget(self)
        self.relogin_box.setStyleSheet(
            "QWidget { background: #FEF2F2; border: 1px solid #FECACA; border-radius: 7px; }"
        )
        relogin_lay = QHBoxLayout(self.relogin_box)
        relogin_lay.setContentsMargins(10, 7, 10, 7)
        relogin_lay.setSpacing(8)
        self.relogin_msg_lbl = QLabel("视频签名已过期或平台登录已掉线，请重新登录该平台后再抓取最新视频", self.relogin_box)
        self.relogin_msg_lbl.setWordWrap(True)
        self.relogin_msg_lbl.setStyleSheet("border: none; background: transparent; color: #B91C1C; font-weight: 700; font-size: 11.5px;")
        self.btn_relogin_now = QPushButton("立即重新登录", self.relogin_box)
        self.btn_relogin_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_relogin_now.setStyleSheet(
            "QPushButton { background: #DC2626; border: 1px solid #B91C1C; color: #FFFFFF; font-weight: 700; border-radius: 5px; padding: 5px 12px; font-size: 11.5px; }"
            "QPushButton:hover { background: #B91C1C; }"
        )
        self.btn_relogin_now.clicked.connect(lambda: self._trigger_frontend_action("relogin"))
        relogin_lay.addWidget(self.relogin_msg_lbl, 1)
        relogin_lay.addWidget(self.btn_relogin_now)
        self.relogin_box.hide()
        root.addWidget(self.relogin_box)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        self.btn_play = QPushButton("暂停", self)
        self.btn_play.setMinimumWidth(78)
        self.btn_play.clicked.connect(self._toggle_play)

        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(0, 1000)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_slider_dragging", True))
        self.slider.sliderReleased.connect(self._on_slider_released)

        self.time_lbl = QLabel("00:00 / 00:00", self)
        self.time_lbl.setStyleSheet("font-family: Consolas, monospace; font-weight: 700; color: #1E293B; min-width: 96px;")

        self.rate_combo = QComboBox(self)
        self.rate_combo.addItems(["1.0x", "1.25x", "1.5x", "2.0x"])
        self.rate_combo.setStyleSheet("padding: 3px 6px; border: 1px solid #CBD5E1; border-radius: 5px; font-size: 11.5px;")
        self.rate_combo.currentTextChanged.connect(self._on_rate_changed)

        self.btn_mute = QPushButton("静音", self)
        self.btn_mute.setMinimumWidth(56)
        self.btn_mute.clicked.connect(self._toggle_mute)

        ctrl_row.addWidget(self.btn_play)
        ctrl_row.addWidget(self.slider, 1)
        ctrl_row.addWidget(self.time_lbl)
        ctrl_row.addWidget(self.rate_combo)
        ctrl_row.addWidget(self.btn_mute)
        root.addLayout(ctrl_row)

        self.title_lbl = QLabel("", self)
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setStyleSheet("font-weight: 700; font-size: 13px; color: #0F172A;")
        root.addWidget(self.title_lbl)

        self.meta_lbl = QLabel("", self)
        self.meta_lbl.setStyleSheet("color: #64748B; font-size: 11.5px;")
        root.addWidget(self.meta_lbl)

        foot = QHBoxLayout()
        foot.setSpacing(7)
        self.btn_dl_or_open = QPushButton("下载原片", self)
        self.btn_dl_or_open.clicked.connect(self._on_dl_or_open)

        self.btn_fission = QPushButton("送入一刀不剪 · 1改N", self)
        self.btn_fission.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fission.setMinimumWidth(148)
        self.btn_fission.setStyleSheet(
            "QPushButton { background: #EFF6FF; border: 1px solid #93C5FD; color: #1D4ED8; font-weight: 700; border-radius: 6px; padding: 6px 14px; }"
            "QPushButton:hover { background: #DBEAFE; }"
        )
        self.btn_fission.clicked.connect(lambda: self._trigger_frontend_action("fission"))

        self.btn_clone = QPushButton("送入 1:1 爆款复刻", self)
        self.btn_clone.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clone.setMinimumWidth(138)
        self.btn_clone.setStyleSheet(
            "QPushButton { background: #2563EB; border: 1px solid #1D4ED8; color: #FFFFFF; font-weight: 700; border-radius: 6px; padding: 6px 14px; }"
            "QPushButton:hover { background: #1D4ED8; }"
        )
        self.btn_clone.clicked.connect(lambda: self._trigger_frontend_action("clone"))

        btn_close = QPushButton("关闭", self)
        btn_close.clicked.connect(self.close)

        foot.addWidget(self.btn_dl_or_open)
        foot.addStretch(1)
        foot.addWidget(self.btn_fission)
        foot.addWidget(self.btn_clone)
        foot.addWidget(btn_close)
        root.addLayout(foot)

        self.audio_out = QAudioOutput(self)
        self.audio_out.setVolume(0.85)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_out)
        self.player.setVideoOutput(self.video_widget)

        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self.player.errorOccurred.connect(self._on_error)

    def load_and_play(
        self,
        *,
        item_id: str,
        platform_id: str = "",
        source_module: str = "",
        title: str,
        platform_label: str,
        meta_text: str,
        play_url: QUrl,
        fallback_relay_url: QUrl | None = None,
        is_local: bool,
        local_path: str = "",
        raw_video_url: str = "",
        share_url: str = "",
        cover_url: str = "",
        decode_key: str = "",
        known_duration: float = 0.0,
    ) -> None:
        self.player.stop()
        self._item_id = item_id
        self._platform_id = platform_id
        self._source_module = source_module
        self._title = title or "带货爆款视频"
        self._platform_label = platform_label or "当前平台"
        self._local_path = local_path if is_local else ""
        self._raw_video_url = raw_video_url
        self._share_url = share_url
        self._cover_url = cover_url
        self._decode_key = decode_key
        self._fallback_relay_url = fallback_relay_url
        self._tried_fallback = False
        self._reported_dur = False
        self.relogin_box.hide()
        self.status_bar_lbl.setStyleSheet(
            "background: #F1F5F9; color: #334155; border-radius: 5px; padding: 4px 8px; font-size: 11.5px;"
        )
        self.setWindowTitle(f"带货视频高清直连秒播 · {platform_label}")
        self.title_lbl.setText(title or "带货爆款视频")
        self.meta_lbl.setText(meta_text or platform_label)
        if is_local:
            self.mode_badge.setText("本地原片播放")
            self.mode_badge.setStyleSheet(
                "background: #ECFDF5; color: #047857; border: 1px solid #6EE7B7; border-radius: 5px; padding: 2px 8px; font-weight: 700; font-size: 11.5px;"
            )
            self.btn_dl_or_open.setText("打开本地文件")
            self.btn_dl_or_open.setStyleSheet(
                "QPushButton { background: #10B981; border: 1px solid #059669; color: #FFFFFF; font-weight: 700; border-radius: 6px; padding: 6px 11px; }"
                "QPushButton:hover { background: #059669; }"
            )
        else:
            self.mode_badge.setText("原画直连播放")
            self.mode_badge.setStyleSheet(
                "background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; border-radius: 5px; padding: 2px 8px; font-weight: 700; font-size: 11.5px;"
            )
            self.btn_dl_or_open.setText("下载无水印原片")
            self.btn_dl_or_open.setStyleSheet("")

        if known_duration > 0:
            self.dur_pill.setText(f"时长 {_format_mmss(known_duration)}")
            self.time_lbl.setText(f"00:00 / {_format_mmss(known_duration)}")
        else:
            self.dur_pill.setText("时长 解析中...")
            self.time_lbl.setText("00:00 / --:--")

        self.status_bar_lbl.setText("正在物理网卡直连加载原画流（零转码等待）...")
        self.status_bar_lbl.show()
        self.rate_combo.setCurrentText("1.0x")
        self.player.setPlaybackRate(1.0)
        self.player.setSource(play_url)
        self.show()
        self.raise_()
        self.activateWindow()
        self.player.play()

    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _toggle_mute(self) -> None:
        muted = not self.audio_out.isMuted()
        self.audio_out.setMuted(muted)
        self.btn_mute.setText("取消静音" if muted else "静音")

    def _on_rate_changed(self, txt: str) -> None:
        try:
            self.player.setPlaybackRate(float(txt.replace("x", "").strip()))
        except ValueError:
            pass

    def _on_slider_released(self) -> None:
        self._slider_dragging = False
        dur_ms = self.player.duration()
        if dur_ms > 0:
            self.player.setPosition(int(self.slider.value() / 1000.0 * dur_ms))

    def _on_position(self, pos_ms: int) -> None:
        if pos_ms > 0:
            if self.status_bar_lbl.isVisible():
                self.status_bar_lbl.hide()
            if self.relogin_box.isVisible():
                self.relogin_box.hide()
        dur_ms = self.player.duration()
        if dur_ms > 0:
            if not self._slider_dragging:
                self.slider.setValue(max(0, min(1000, int(pos_ms * 1000 / dur_ms))))
            self.time_lbl.setText(f"{_format_mmss(pos_ms / 1000.0)} / {_format_mmss(dur_ms / 1000.0)}")

    def _on_duration(self, dur_ms: int) -> None:
        if dur_ms > 200:
            sec = round(dur_ms / 1000.0, 1)
            self.dur_pill.setText(f"时长 {_format_mmss(sec)}")
            self.time_lbl.setText(f"{_format_mmss(self.player.position() / 1000.0)} / {_format_mmss(sec)}")
            if self._item_id and not self._reported_dur:
                self._reported_dur = True
                try:
                    upd = self._main_win.service.radar_hub.update_item_duration(self._item_id, sec)
                    if upd.get("updated") and hasattr(self._main_win, "bridge"):
                        self._main_win.bridge.push_event({"type": "radar_item_duration", "data": {"item_id": self._item_id, "duration": sec}})
                    elif hasattr(self._main_win.service, "shop_monitor"):
                        p_upd = self._main_win.service.shop_monitor.update_peer_video_duration(self._item_id, sec)
                        if p_upd.get("updated") and hasattr(self._main_win, "bridge"):
                            self._main_win.bridge.push_event(
                                {"type": "peer_item_duration", "data": {"item_id": self._item_id, "duration": sec}}
                            )
                except Exception:
                    pass

    def _on_state(self, st: QMediaPlayer.PlaybackState) -> None:
        self.btn_play.setText("暂停" if st == QMediaPlayer.PlaybackState.PlayingState else "播放")

    def _on_media_status(self, st: QMediaPlayer.MediaStatus) -> None:
        if st in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            self.status_bar_lbl.hide()
            self.relogin_box.hide()
        elif st == QMediaPlayer.MediaStatus.EndOfMedia:
            self.player.setPosition(0)
            self.player.play()

    def _on_error(self, err: QMediaPlayer.Error, msg: str) -> None:
        if err == QMediaPlayer.Error.NoError:
            return
        if not self._tried_fallback and self._fallback_relay_url is not None and self._fallback_relay_url.isValid():
            self._tried_fallback = True
            self.status_bar_lbl.setText("正在自动补齐防盗链凭证重连原画流...")
            self.status_bar_lbl.show()
            self.player.setSource(self._fallback_relay_url)
            self.player.play()
            return
        self.status_bar_lbl.hide()
        plat_name = self._platform_label or "目标平台"
        self.relogin_msg_lbl.setText(
            f"【{plat_name}】登录态已失效或该条临时签名直链已过期（{msg or err}），请点击右侧重新登录并同步最新视频"
        )
        self.btn_relogin_now.setText(f"重新登录{plat_name}")
        self.relogin_box.show()

    def _on_dl_or_open(self) -> None:
        if self._local_path and Path(self._local_path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._local_path).resolve())))
            return
        self._trigger_frontend_action("download")

    def _trigger_frontend_action(self, action: str) -> None:
        self.player.stop()
        self.hide()
        if action in ("fission", "clone"):
            try:
                if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                    if self._main_win.isMinimized():
                        self._main_win.showNormal()
                    self._main_win.show()
                    self._main_win.raise_()
                    self._main_win.activateWindow()
            except Exception:
                pass
        if hasattr(self._main_win, "bridge"):
            self._main_win.bridge.push_event(
                {
                    "type": "native_preview_action",
                    "data": {
                        "action": action,
                        "item_id": self._item_id,
                        "platform": self._platform_id,
                        "platform_label": self._platform_label,
                        "source_module": getattr(self, "_source_module", ""),
                        "title": getattr(self, "_title", ""),
                        "local_path": getattr(self, "_local_path", ""),
                        "video_url": getattr(self, "_raw_video_url", ""),
                        "share_url": getattr(self, "_share_url", ""),
                        "cover_url": getattr(self, "_cover_url", ""),
                        "decode_key": getattr(self, "_decode_key", ""),
                    },
                }
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        self.player.stop()
        super().closeEvent(event)


class TelemetryLogSideWindow(QWidget):
    """Magnetic external tall companion telemetry & execution log window docked outside MainWindow's right edge."""

    MAX_RENDER_ENTRIES = 220

    def __init__(self, main_win: "MainWindow") -> None:
        super().__init__(
            main_win,
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint,
        )
        self._main_win = main_win
        prefs = main_win.store.read("telemetry-win-prefs", default={})
        prefs_d = prefs if isinstance(prefs, dict) else {}
        self._magnetic: bool = bool(prefs_d.get("magnetic", True))
        self._auto_open: bool = bool(prefs_d.get("auto_open", True))
        self._user_closed_session: bool = False
        self._was_open_before_min: bool = False
        self._drag_origin: QPoint | None = None
        self._win_origin: QPoint | None = None
        self._entries: list[dict[str, Any]] = []
        self._last_job_sig: str = ""

        self.setObjectName("telemetrySideWin")
        self.setWindowTitle(f"{APP_NAME} · 实时运行遥测日志")
        self.resize(352, max(540, main_win.height()))
        self.setMinimumSize(310, 420)
        self.setStyleSheet(
            "QWidget#telemetrySideWin { background: #0B1120; border: 1px solid #334155; border-radius: 10px; }"
            "QLabel { color: #E2E8F0; font-family: 'Microsoft YaHei', sans-serif; }"
            "QCheckBox { color: #CBD5E1; font-size: 11px; font-weight: 600; spacing: 4px; }"
            "QPushButton { background: #1E293B; border: 1px solid #334155; border-radius: 5px; color: #E2E8F0; "
            "font-size: 11px; font-weight: 700; padding: 3px 8px; }"
            "QPushButton:hover { background: #334155; border-color: #60A5FA; color: #FFFFFF; }"
            "QPushButton#btnCloseSideLog { background: #1E293B; color: #F87171; border-color: #475569; padding: 2px 8px; font-size: 12px; }"
            "QPushButton#btnCloseSideLog:hover { background: #DC2626; border-color: #DC2626; color: #FFFFFF; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        # 1. Draggable Magnetic Header Bar
        self.header_bar = QWidget(self)
        self.header_bar.setStyleSheet(
            "background: #111827; border-bottom: 1px solid #1E293B; border-top-left-radius: 9px; border-top-right-radius: 9px;"
        )
        self.header_bar.installEventFilter(self)
        hd_lay = QVBoxLayout(self.header_bar)
        hd_lay.setContentsMargins(10, 8, 10, 7)
        hd_lay.setSpacing(6)

        row_top = QHBoxLayout()
        row_top.setSpacing(6)
        self.dot_lbl = QLabel("", self.header_bar); self.dot_lbl.setFixedSize(7, 7)
        self.dot_lbl.setStyleSheet("background: #10B981; border-radius: 3px; border: none;")
        self.title_lbl = QLabel("实时运行遥测日志", self.header_bar)
        self.title_lbl.setStyleSheet("color: #F8FAFC; font-size: 12.5px; font-weight: 800; border: none; background: transparent;")
        self.count_pill = QLabel("0 条", self.header_bar)
        self.count_pill.setStyleSheet(
            "background: #1E293B; color: #93C5FD; border: 1px solid #334155; border-radius: 9px; padding: 1px 7px; font-size: 10.5px; font-weight: 700;"
        )
        self.btn_close = QPushButton("×", self.header_bar)
        self.btn_close.setObjectName("btnCloseSideLog")
        self.btn_close.setToolTip("关闭外挂运行日志窗（随时可从主界面右上角「 运行日志」重新呼出）")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.close_by_user)

        row_top.addWidget(self.dot_lbl)
        row_top.addWidget(self.title_lbl)
        row_top.addWidget(self.count_pill)
        row_top.addStretch(1)
        row_top.addWidget(self.btn_close)
        hd_lay.addLayout(row_top)

        row_tools = QHBoxLayout()
        row_tools.setSpacing(6)
        self.chk_magnetic = QCheckBox("磁吸跟随", self.header_bar)
        self.chk_magnetic.setChecked(self._magnetic)
        self.chk_magnetic.setToolTip("勾选后自动吸附在主程序右侧外沿跟随移动；取消勾选可自由拖拽到副屏")
        self.chk_magnetic.toggled.connect(self._on_magnetic_toggled)

        self.chk_auto_open = QCheckBox("任务自弹", self.header_bar)
        self.chk_auto_open.setChecked(self._auto_open)
        self.chk_auto_open.setToolTip("启动切片或去重裂变任务时自动弹出本日志窗")
        self.chk_auto_open.toggled.connect(self._on_auto_open_toggled)

        self.btn_open_dir = QPushButton("日志目录", self.header_bar)
        self.btn_open_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_dir.clicked.connect(self._open_log_folder)

        self.btn_clear = QPushButton("清空", self.header_bar)
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self.clear_all_logs)

        row_tools.addWidget(self.chk_magnetic)
        row_tools.addWidget(self.chk_auto_open)
        row_tools.addStretch(1)
        row_tools.addWidget(self.btn_open_dir)
        row_tools.addWidget(self.btn_clear)
        hd_lay.addLayout(row_tools)
        root.addWidget(self.header_bar)

        # 2. Live Pipeline Progress Card
        self.prog_box = QWidget(self)
        self.prog_box.setStyleSheet("background: #0F172A; border-bottom: 1px solid #1E293B;")
        pb_lay = QVBoxLayout(self.prog_box)
        pb_lay.setContentsMargins(10, 7, 10, 8)
        pb_lay.setSpacing(4)

        pb_top = QHBoxLayout()
        self.job_title_lbl = QLabel("管线待命 · 硬件加速就绪", self.prog_box)
        self.job_title_lbl.setStyleSheet("color: #93C5FD; font-size: 11.5px; font-weight: 700; border: none;")
        self.job_pct_lbl = QLabel("0%", self.prog_box)
        self.job_pct_lbl.setStyleSheet("color: #38BDF8; font-family: Consolas, monospace; font-size: 11.5px; font-weight: 800; border: none;")
        pb_top.addWidget(self.job_title_lbl, 1)
        pb_top.addWidget(self.job_pct_lbl)
        pb_lay.addLayout(pb_top)

        self.prog_bar = QProgressBar(self.prog_box)
        self.prog_bar.setRange(0, 100)
        self.prog_bar.setValue(0)
        self.prog_bar.setTextVisible(False)
        self.prog_bar.setFixedHeight(5)
        self.prog_bar.setStyleSheet(
            "QProgressBar { background: #1E293B; border: none; border-radius: 2px; }"
            "QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #10B981); border-radius: 2px; }"
        )
        pb_lay.addWidget(self.prog_bar)

        self.job_phase_lbl = QLabel("执行导入、智能切片、去重裂变或合成时将实时输出遥测流", self.prog_box)
        self.job_phase_lbl.setWordWrap(True)
        self.job_phase_lbl.setStyleSheet("color: #94A3B8; font-size: 11px; border: none;")
        pb_lay.addWidget(self.job_phase_lbl)
        root.addWidget(self.prog_box)

        # 3. High-Contrast Scrollable Log Stream
        self.log_view = QTextBrowser(self)
        self.log_view.setOpenExternalLinks(False)
        self.log_view.setStyleSheet(
            "QTextBrowser { background: #0B1120; color: #E2E8F0; border: none; padding: 8px 10px; "
            "font-family: Consolas, 'Cascadia Mono', 'Microsoft YaHei', monospace; font-size: 11.5px; }"
        )
        root.addWidget(self.log_view, 1)

        # 4. Subtle Bottom Resize Grip Bar
        foot_bar = QWidget(self)
        foot_bar.setFixedHeight(16)
        foot_bar.setStyleSheet(
            "background: #0F172A; border-top: 1px solid #1E293B; border-bottom-left-radius: 9px; border-bottom-right-radius: 9px;"
        )
        fb_lay = QHBoxLayout(foot_bar)
        fb_lay.setContentsMargins(10, 0, 2, 0)
        fb_lay.setSpacing(4)
        hint_lbl = QLabel("外挂日志可独立关闭 · 右下角可拖拽调宽", foot_bar)
        hint_lbl.setStyleSheet("color: #475569; font-size: 10px; border: none; background: transparent;")
        self.size_grip = QSizeGrip(foot_bar)
        self.size_grip.setStyleSheet("background: transparent; width: 14px; height: 14px;")
        fb_lay.addWidget(hint_lbl)
        fb_lay.addStretch(1)
        fb_lay.addWidget(self.size_grip, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        root.addWidget(foot_bar)

        self.load_initial_logs()

    def _save_prefs(self, visible: bool | None = None) -> None:
        vis = bool(self.isVisible()) if visible is None else bool(visible)
        try:
            self._main_win.store.write(
                "telemetry-win-prefs",
                {"visible": vis, "magnetic": self._magnetic, "auto_open": self._auto_open},
            )
        except Exception:
            pass

    def _notify_frontend(self) -> None:
        if hasattr(self._main_win, "bridge") and self._main_win.bridge is not None:
            self._main_win.bridge.push_event(
                {
                    "type": "log_window_changed",
                    "data": {
                        "visible": bool(self.isVisible()),
                        "magnetic": self._magnetic,
                        "auto_open": self._auto_open,
                        "count": len(self._entries),
                    },
                }
            )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.header_bar:
            et = event.type()
            if et == QEvent.Type.MouseButtonPress and getattr(event, "button", lambda: None)() == Qt.MouseButton.LeftButton:
                local_pt = event.position().toPoint() if hasattr(event, "position") else QPoint(0, 0)
                hit_child = self.header_bar.childAt(local_pt)
                if isinstance(hit_child, (QPushButton, QCheckBox)):
                    self._drag_origin = None
                    self._win_origin = None
                    return False
                self._drag_origin = event.globalPosition().toPoint()
                self._win_origin = self.frameGeometry().topLeft()
            elif et == QEvent.Type.MouseMove and self._drag_origin is not None and self._win_origin is not None:
                delta = event.globalPosition().toPoint() - self._drag_origin
                if delta.manhattanLength() > 10:
                    if self._magnetic:
                        self._magnetic = False
                        self.chk_magnetic.blockSignals(True)
                        self.chk_magnetic.setChecked(False)
                        self.chk_magnetic.blockSignals(False)
                        self._save_prefs()
                    self.move(self._win_origin + delta)
                    return True
            elif et == QEvent.Type.MouseButtonRelease:
                self._drag_origin = None
                self._win_origin = None
        return super().eventFilter(watched, event)

    def _on_magnetic_toggled(self, checked: bool) -> None:
        self._magnetic = bool(checked)
        if self._magnetic:
            self.sync_geometry_to_main()
        self._save_prefs()

    def _on_auto_open_toggled(self, checked: bool) -> None:
        self._auto_open = bool(checked)
        if self._auto_open:
            self._user_closed_session = False
        self._save_prefs()

    def _open_log_folder(self) -> None:
        log_dir = (self._main_win.store.root / "logs").resolve()
        log_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir)))

    def sync_geometry_to_main(self) -> None:
        if not self._magnetic:
            return
        fg = self._main_win.frameGeometry()
        side_w = max(310, self.width() or 352)
        side_h = max(420, fg.height())
        target_x = fg.right() + 6
        target_y = fg.top()
        screen = self._main_win.screen() or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            if avail.width() >= 900 and (target_x + side_w > avail.right() + 4):
                target_x = max(avail.left(), avail.right() - side_w)
            if avail.height() >= 500:
                target_y = max(avail.top(), min(target_y, avail.bottom() - 160))
                side_h = min(side_h, avail.height())
        self.setGeometry(target_x, target_y, side_w, side_h)

    def open_side_window(self, *, manual: bool = True) -> dict[str, Any]:
        if manual:
            self._user_closed_session = False
        self.sync_geometry_to_main()
        self.show()
        self.raise_()
        self._save_prefs(visible=True)
        self._notify_frontend()
        return self.get_status()

    def close_by_user(self) -> dict[str, Any]:
        self._user_closed_session = True
        self.hide()
        self._save_prefs(visible=False)
        self._notify_frontend()
        return self.get_status()

    def maybe_auto_popup(self) -> None:
        if self.isVisible() or not self._auto_open or self._user_closed_session:
            return
        if self._main_win.isMinimized() or not self._main_win.isVisible():
            return
        self.open_side_window(manual=False)

    def get_status(self) -> dict[str, Any]:
        geo = self.geometry()
        return {
            "ok": True,
            "supported": True,
            "visible": bool(self.isVisible()),
            "magnetic": self._magnetic,
            "auto_open": self._auto_open,
            "count": len(self._entries),
            "x": geo.x(),
            "y": geo.y(),
            "width": geo.width(),
            "height": geo.height(),
        }

    def _format_entry_html(self, entry: dict[str, Any]) -> str:
        ts = html.escape(str(entry.get("ts") or time.strftime("%H:%M:%S")))
        lvl = str(entry.get("level") or "INFO").upper()
        stage = html.escape(str(entry.get("stage") or lvl))
        msg = html.escape(str(entry.get("message") or ""))
        if lvl == "ERROR":
            c_badge = "#F87171"
        elif lvl == "WARN":
            c_badge = "#FBBF24"
        elif lvl in ("OK", "DONE") or "DONE" in stage or "完成" in msg:
            c_badge = "#34D399"
        else:
            c_badge = "#38BDF8"
        return (
            f"<div style='margin-bottom:5px; line-height:1.45; border-bottom:1px dashed #1E293B; padding-bottom:4px;'>"
            f"<span style='color:#64748B;'>[{ts}]</span> "
            f"<span style='color:{c_badge}; font-weight:700;'>[{stage}]</span> "
            f"<span style='color:#E2E8F0;'>{msg}</span>"
            f"</div>"
        )

    def _rerender_entries(self) -> None:
        self.count_pill.setText(f"{len(self._entries)} 条")
        if not self._entries:
            self.log_view.setHtml(
                "<div style='color:#64748B; padding:18px 8px; text-align:center; line-height:1.6;'>"
                "暂无运行日志<br>执行批量导入、智能切片、去重裂变或合成任务时，这里将实时滚动输出频域暗水印 / PRNU / GOP / 切镜与分类遥测日志。"
                "</div>"
            )
            return
        body = "".join(self._format_entry_html(e) for e in self._entries[-self.MAX_RENDER_ENTRIES :])
        self.log_view.setHtml(body)
        sb = self.log_view.verticalScrollBar()
        if sb is not None:
            sb.setValue(sb.maximum())

    def load_initial_logs(self) -> None:
        try:
            res = self._main_win.service.get_unified_telemetry_logs(limit=140)
            self._entries = list(res.get("logs") or [])
        except Exception:
            self._entries = []
        self._rerender_entries()

    def append_log_entry(self, entry: dict[str, Any], *, auto_pop: bool = False) -> None:
        if not isinstance(entry, dict) or not str(entry.get("message") or "").strip():
            return
        was_empty = len(self._entries) == 0
        self._entries.append(dict(entry))
        if len(self._entries) > self.MAX_RENDER_ENTRIES:
            self._entries = self._entries[-self.MAX_RENDER_ENTRIES :]
            self._rerender_entries()
        elif was_empty:
            self._rerender_entries()
        else:
            self.count_pill.setText(f"{len(self._entries)} 条")
            self.log_view.append(self._format_entry_html(entry))
            sb = self.log_view.verticalScrollBar()
            if sb is not None:
                sb.setValue(sb.maximum())
        if auto_pop:
            self.maybe_auto_popup()

    def update_job_progress(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        status = str(data.get("status") or "running").lower()
        pct = int(round(float(data.get("progress") if data.get("progress") is not None else (data.get("percent") or 0))))
        pct = max(0, min(100, pct))
        title = str(data.get("title") or data.get("kind") or "后台任务").strip()
        phase = str(data.get("phase") or data.get("message") or "").strip()
        err = str(data.get("error") or "").strip()

        self.job_title_lbl.setText(title)
        self.job_pct_lbl.setText(f"{pct}%")
        self.prog_bar.setValue(pct)
        self.job_phase_lbl.setText(err if (status == "failed" and err) else (phase or status))

        if status == "running":
            self.dot_lbl.setStyleSheet("color: #38BDF8; font-size: 11px; border: none; background: transparent;")
            self.maybe_auto_popup()
        elif status == "completed":
            self.dot_lbl.setStyleSheet("background: #10B981; border-radius: 3px; border: none;")
        elif status == "failed":
            self.dot_lbl.setStyleSheet("color: #EF4444; font-size: 11px; border: none; background: transparent;")

        sig = f"{status}|{title}|{phase or err}"
        if (phase or err) and sig != self._last_job_sig:
            self._last_job_sig = sig
            lvl = "ERROR" if status == "failed" else ("OK" if status == "completed" else "INFO")
            stg = "JOB_ERR" if status == "failed" else ("JOB_DONE" if status == "completed" else "PIPELINE")
            self.append_log_entry(
                {
                    "ts": time.strftime("%H:%M:%S"),
                    "level": lvl,
                    "stage": stg,
                    "message": f"{title} ({pct}%) · {err if (status == 'failed' and err) else phase}",
                },
                auto_pop=False,
            )

    def clear_all_logs(self) -> dict[str, Any]:
        try:
            res = self._main_win.service.clear_unified_telemetry_logs()
        except Exception:
            res = {"ok": True, "cleared_count": len(self._entries)}
        self._entries.clear()
        self._last_job_sig = ""
        self._rerender_entries()
        self._notify_frontend()
        return res


_WIN32_APIS_CACHE: tuple[Any, Any, Any] | None = None


def _get_win32_apis() -> tuple[Any, Any, Any]:
    """Return 64-bit type-safe Win32 (user32, kernel32, WNDENUMPROC) with explicit HWND & LONG_PTR prototypes."""
    global _WIN32_APIS_CACHE
    if _WIN32_APIS_CACHE is not None:
        return _WIN32_APIS_CACHE
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    u32.IsWindow.argtypes = [wintypes.HWND]
    u32.IsWindow.restype = wintypes.BOOL
    u32.IsWindowVisible.argtypes = [wintypes.HWND]
    u32.IsWindowVisible.restype = wintypes.BOOL
    u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.GetClassNameW.restype = ctypes.c_int
    u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.GetWindowTextW.restype = ctypes.c_int
    u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u32.GetWindowRect.restype = wintypes.BOOL
    u32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u32.GetClientRect.restype = wintypes.BOOL
    u32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    u32.FindWindowExW.restype = wintypes.HWND
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    u32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    u32.EnumWindows.restype = wintypes.BOOL
    u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u32.AttachThreadInput.restype = wintypes.BOOL
    u32.GetParent.argtypes = [wintypes.HWND]
    u32.GetParent.restype = wintypes.HWND
    u32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    u32.SetParent.restype = wintypes.HWND
    u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.GetWindowLongW.restype = ctypes.c_long
    u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    u32.SetWindowLongW.restype = ctypes.c_long
    u32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    u32.SetWindowPos.restype = wintypes.BOOL
    u32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
    u32.MoveWindow.restype = wintypes.BOOL
    u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.ShowWindow.restype = wintypes.BOOL
    u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    u32.SetForegroundWindow.restype = wintypes.BOOL
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostMessageW.restype = wintypes.BOOL

    k32.GetCurrentThreadId.argtypes = []
    k32.GetCurrentThreadId.restype = wintypes.DWORD
    _WIN32_APIS_CACHE = (u32, k32, WNDENUMPROC)
    return _WIN32_APIS_CACHE


class EmbeddedRealBrowserController:
    """Win32 Native `SetParent` + Native Host Container Embedded Real Edge/Chrome Workspace Controller.
    Matches 图2 (`已嵌入·插件就绪 | 打开平台 | 采集链接 | 读取当前页 | 补注插件 | 重新定位 | 独立窗口 | 关闭`):
    - Genuine desktop Edge/Chrome fingerprint, TLS, Client-Hints & native H.264/HEVC video playback (zero risk control!)
    - Persistent on-disk login profile (`edge_radar_profile`, never re-login across updates)
    - Multi-platform borderless `--app` windows switched instantaneously via `SW_SHOW` / `SW_HIDE`
    - 1-click pop-out (`独立窗口`) and 1-click re-embed (`重新定位` / `吸回内嵌`)
    """

    BUYIN_LOGIN_URL = "https://buyin.jinritemai.com/mpa/account/login?log_out=1&type=24"
    BUYIN_LOGIN_CLEAN_URL = "https://buyin.jinritemai.com/mpa/account/login?type=24"
    BUYIN_DASH_URL = "https://buyin.jinritemai.com/dashboard/merch-picking-library"
    COMPASS_DEFAULT_URL = "https://compass.jinritemai.com/shop/chance/product-rank?rank_type=5"

    DEFAULT_URLS: dict[str, str] = {
        "compass": COMPASS_DEFAULT_URL,
        "buyin": BUYIN_LOGIN_URL,
        "chanmama": "https://www.chanmama.com/awemeRank",
        "qianchuan": "https://qianchuan.jinritemai.com/",
        "kuaishou_jinniu": "https://niu.e.kuaishou.com/",
        "wechat_channels": "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION",
        "douyin": "https://www.douyin.com/",
    }

    GWL_STYLE = -16
    WS_CHILD = 0x40000000
    WS_POPUP = 0x80000000
    WS_CAPTION = 0x00C00000
    WS_THICKFRAME = 0x00040000
    WS_VISIBLE = 0x10000000
    WS_CLIPSIBLINGS = 0x04000000
    WS_CLIPCHILDREN = 0x02000000
    WS_OVERLAPPEDWINDOW = 0x00CF0000
    SW_HIDE = 0
    SW_SHOW = 5
    SWP_NOACTIVATE = 0x0010
    SWP_FRAMECHANGED = 0x0020
    SWP_SHOWWINDOW = 0x0040
    SWP_HIDEWINDOW = 0x0080
    WM_CLOSE = 0x0010

    def __init__(self, main_win: "MainWindow") -> None:
        self._main_win = main_win
        self._service = main_win.service
        self._tabs: dict[str, dict[str, Any]] = {}
        self.active_platform: str = "compass"
        self.mode: str = "embedded"  # "embedded" | "standalone"
        self._slot_visible: bool = False
        self._want_slot_visible: bool = True
        self._last_logical_rect: tuple[int, int, int, int] = (230, 140, 1180, 680)
        self._last_css_meta: dict[str, float] = {}
        self._opening_in_progress: bool = False
        self._opening_platform: str = ""
        self._pending_open_queue: list[tuple[str, str, bool, Callable[[dict[str, Any]], None]]] = []
        self._poll_timer: QTimer | None = None
        self.cdp_port_override: int = 0

        # Dedicated native child container above QWebEngineView strictly inside `#sbrEmbeddedEdgeSlot`
        self._host_container = QWidget(self._main_win)
        self._host_container.setObjectName("EmbeddedEdgeNativeHost")
        if not _IS_OFFSCREEN_QT:
            self._host_container.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
            self._host_container.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors, True)
        self._host_container.setStyleSheet("background: #F8FAFC;")
        self._host_container.hide()

    def _host_hwnd(self) -> int:
        return int(self._host_container.winId())

    @staticmethod
    def _style_i32(val: int) -> int:
        return int(ctypes.c_int32(int(val) & 0xFFFFFFFF).value)

    @staticmethod
    def _is_valid_hwnd(hwnd: int) -> bool:
        if os.name != "nt" or not hwnd:
            return False
        try:
            u32, _, _ = _get_win32_apis()
            return bool(u32.IsWindow(int(hwnd)))
        except Exception:
            return False

    def _prune_dead_tabs(self) -> None:
        if _IS_OFFSCREEN_QT:
            return
        dead = [pid for pid, rec in self._tabs.items() if not self._is_valid_hwnd(int(rec.get("hwnd") or 0))]
        for pid in dead:
            self._tabs.pop(pid, None)
        if self._opening_in_progress and self._opening_platform and self.active_platform == self._opening_platform:
            return
        if self.active_platform not in self._tabs and self._tabs:
            self.active_platform = next(iter(self._tabs))

    @staticmethod
    def _enum_visible_chrome_hwnds(min_w: int = 0, min_h: int = 0) -> dict[int, tuple[int, str]]:
        if os.name != "nt":
            return {}
        u32, _, WNDENUMPROC = _get_win32_apis()
        found: dict[int, tuple[int, str]] = {}

        def _cb(hwnd: int, _lparam: int) -> bool:
            if not hwnd:
                return True
            if u32.IsWindowVisible(hwnd):
                cbuf = ctypes.create_unicode_buffer(128)
                u32.GetClassNameW(hwnd, cbuf, 128)
                if cbuf.value == "Chrome_WidgetWin_1":
                    if min_w > 0 or min_h > 0:
                        rc = wintypes.RECT()
                        u32.GetWindowRect(hwnd, ctypes.byref(rc))
                        if (rc.right - rc.left) < min_w or (rc.bottom - rc.top) < min_h:
                            return True
                    tbuf = ctypes.create_unicode_buffer(512)
                    u32.GetWindowTextW(hwnd, tbuf, 512)
                    pid = wintypes.DWORD()
                    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    found[int(hwnd)] = (int(pid.value), tbuf.value)
            return True

        u32.EnumWindows(WNDENUMPROC(_cb), 0)
        return found

    def _container_client_size(self) -> tuple[int, int]:
        lx, ly, lw, lh = self._last_logical_rect
        if os.name == "nt" and not _IS_OFFSCREEN_QT:
            u32, _, _ = _get_win32_apis()
            rc = wintypes.RECT()
            if u32.GetClientRect(self._host_hwnd(), ctypes.byref(rc)):
                cw = int(rc.right - rc.left)
                ch = int(rc.bottom - rc.top)
                if cw >= 120 and ch >= 120:
                    return cw, ch
            dpr = max(1.0, float(self._main_win.devicePixelRatioF()))
            return max(320, int(round(lw * dpr))), max(220, int(round(lh * dpr)))
        return max(320, int(lw)), max(220, int(lh))

    def _sync_thread_input(self, hwnd: int, attach: bool) -> None:
        if os.name != "nt" or _IS_OFFSCREEN_QT or not self._is_valid_hwnd(hwnd):
            return
        try:
            u32, k32, _ = _get_win32_apis()
            pid = wintypes.DWORD()
            edge_tid = int(u32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid)))
            host_tid = int(k32.GetCurrentThreadId())
            if edge_tid and host_tid and edge_tid != host_tid:
                u32.AttachThreadInput(edge_tid, host_tid, bool(attach))
        except Exception:
            pass

    def _compute_chromium_frame_insets(self, hwnd: int) -> tuple[int, int, int, int]:
        """Measure exact non-client DWM border (left/right/bottom ~7px) & `--app` caption bar (~30px) via `Chrome_RenderWidgetHostHWND`."""
        dpr = max(1.0, float(self._main_win.devicePixelRatioF()))
        def_side = int(round(7.0 * dpr))
        def_top = int(round(30.0 * dpr))
        if os.name != "nt" or _IS_OFFSCREEN_QT or not self._is_valid_hwnd(hwnd):
            return (def_side, def_top, def_side, def_side)
        try:
            u32, _, _ = _get_win32_apis()
            render_hwnd = int(u32.FindWindowExW(int(hwnd), 0, "Chrome_RenderWidgetHostHWND", None) or 0)
            if render_hwnd:
                rc_outer = wintypes.RECT()
                rc_inner = wintypes.RECT()
                if u32.GetWindowRect(int(hwnd), ctypes.byref(rc_outer)) and u32.GetWindowRect(render_hwnd, ctypes.byref(rc_inner)):
                    li = max(0, min(int(round(24 * dpr)), int(rc_inner.left - rc_outer.left)))
                    ti = max(0, min(int(round(72 * dpr)), int(rc_inner.top - rc_outer.top)))
                    ri = max(0, min(int(round(24 * dpr)), int(rc_outer.right - rc_inner.right)))
                    bi = max(0, min(int(round(24 * dpr)), int(rc_outer.bottom - rc_inner.bottom)))
                    if ti >= int(round(18 * dpr)):
                        return (li, ti, ri, bi)
        except Exception:
            pass
        return (def_side, def_top, def_side, def_side)

    def _position_child_in_container(self, hwnd: int, flags: int) -> None:
        u32, _, _ = _get_win32_apis()
        cw, ch = self._container_client_size()
        li, ti, ri, bi = self._compute_chromium_frame_insets(int(hwnd))
        u32.SetWindowPos(
            int(hwnd),
            0,
            -li,
            -ti,
            max(320, cw + li + ri),
            max(220, ch + ti + bi),
            int(flags),
        )

    def _embed_hwnd(self, hwnd: int, orig_style: int) -> None:
        if os.name != "nt" or _IS_OFFSCREEN_QT or not self._is_valid_hwnd(hwnd):
            return
        u32, _, _ = _get_win32_apis()
        lx, ly, lw, lh = self._last_logical_rect
        self._host_container.setGeometry(int(lx), int(ly), max(320, int(lw)), max(220, int(lh)))
        if self._slot_visible and not self._main_win.isMinimized():
            self._host_container.show()
            self._host_container.raise_()
        host = self._host_hwnd()
        child_style = (
            (int(orig_style) & ~(self.WS_POPUP | self.WS_CAPTION | self.WS_THICKFRAME))
            | self.WS_CHILD
            | self.WS_CLIPSIBLINGS
            | self.WS_CLIPCHILDREN
            | (self.WS_VISIBLE if self._slot_visible else 0)
        )
        u32.SetWindowLongW(int(hwnd), self.GWL_STYLE, self._style_i32(child_style))
        u32.SetParent(int(hwnd), host)
        self._sync_thread_input(int(hwnd), True)
        flags = self.SWP_FRAMECHANGED | (self.SWP_SHOWWINDOW if self._slot_visible else self.SWP_HIDEWINDOW)
        self._position_child_in_container(int(hwnd), flags)
        # Re-refine once `Chrome_RenderWidgetHostHWND` finishes layout inside `--app` window
        QTimer.singleShot(280, lambda h=int(hwnd): self._refine_child_crop(h))

    def _refine_child_crop(self, hwnd: int) -> None:
        if os.name != "nt" or _IS_OFFSCREEN_QT or not self._is_valid_hwnd(hwnd):
            return
        if not self._slot_visible or self.mode != "embedded":
            return
        rec = self._tabs.get(self.active_platform)
        if not rec or int(rec.get("hwnd") or 0) != int(hwnd):
            return
        self._position_child_in_container(int(hwnd), self.SWP_NOACTIVATE | self.SWP_SHOWWINDOW)

    def _popout_hwnd(self, hwnd: int, orig_style: int) -> None:
        if os.name != "nt" or _IS_OFFSCREEN_QT or not self._is_valid_hwnd(hwnd):
            return
        u32, _, _ = _get_win32_apis()
        self._sync_thread_input(int(hwnd), False)
        u32.SetParent(int(hwnd), 0)
        top_style = (int(orig_style) & ~self.WS_CHILD) | self.WS_OVERLAPPEDWINDOW | self.WS_VISIBLE
        u32.SetWindowLongW(int(hwnd), self.GWL_STYLE, self._style_i32(top_style))
        u32.SetWindowPos(int(hwnd), 0, 110, 70, 1340, 850, self.SWP_FRAMECHANGED | self.SWP_SHOWWINDOW)
        u32.ShowWindow(int(hwnd), self.SW_SHOW)
        try:
            u32.SetForegroundWindow(int(hwnd))
        except Exception:
            pass
        self._apply_visibility_and_bounds()

    def _apply_visibility_and_bounds(self) -> None:
        if os.name != "nt" or _IS_OFFSCREEN_QT:
            return
        self._prune_dead_tabs()
        u32, _, _ = _get_win32_apis()
        lx, ly, lw, lh = self._last_logical_rect
        self._host_container.setGeometry(int(lx), int(ly), max(320, int(lw)), max(220, int(lh)))
        is_min = self._main_win.isMinimized()
        any_embedded_visible = False
        host = self._host_hwnd()
        cw, ch = self._container_client_size()
        for pid, rec in self._tabs.items():
            hwnd = int(rec.get("hwnd") or 0)
            if not self._is_valid_hwnd(hwnd):
                continue
            if rec.get("mode") == "standalone":
                continue
            is_active_tab = (pid == self.active_platform) and self._slot_visible and (self.mode == "embedded") and (not is_min)
            if is_active_tab:
                any_embedded_visible = True
                if not self._host_container.isVisible():
                    self._host_container.show()
                self._host_container.raise_()
                cw, ch = self._container_client_size()
                cur_parent = int(u32.GetParent(hwnd) or 0)
                if cur_parent != host:
                    self._embed_hwnd(hwnd, int(rec.get("orig_style") or self.WS_OVERLAPPEDWINDOW))
                else:
                    self._position_child_in_container(hwnd, self.SWP_NOACTIVATE | self.SWP_SHOWWINDOW)
            else:
                u32.ShowWindow(hwnd, self.SW_HIDE)
        if not any_embedded_visible and self._host_container.isVisible():
            self._host_container.hide()

    def _schedule_bg_cdp_attach(self) -> None:
        def _worker() -> None:
            for delay in (0.06, 0.14, 0.25, 0.42, 0.70, 1.15, 1.80):
                time.sleep(delay)
                try:
                    if self._service.radar_hub.workspace_hub.attach_now(bypass_closed_memo=True) > 0:
                        return
                except Exception:
                    pass

        threading.Thread(target=_worker, daemon=True).start()

    @staticmethod
    def _find_profile_pids_win32(prof_dir: Path) -> set[int]:
        """Fallback PID matcher for Edge/Chrome processes owning `prof_dir` if an orphan `--app` window already existed."""
        if os.name != "nt":
            return set()
        try:
            needle = str(prof_dir).lower()
            out = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' OR Name='chrome.exe'\" | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress",
                ],
                timeout=3.0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            ).decode("utf-8", errors="ignore").strip()
            if not out:
                return set()
            rows = json.loads(out)
            if isinstance(rows, dict):
                rows = [rows]
            return {
                int(r["ProcessId"])
                for r in (rows or [])
                if isinstance(r, dict) and r.get("ProcessId") and needle in str(r.get("CommandLine") or "").lower()
            }
        except Exception:
            return set()

    def open_tab_async(
        self,
        platform_id: str = "buyin",
        url: str = "",
        force_navigate: bool = False,
        on_done: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        cb = on_done or (lambda _res: None)
        if self._opening_in_progress:
            self._pending_open_queue.append((platform_id, url, force_navigate, cb))
            return
        self._start_open_tab_async(platform_id, url, force_navigate, cb)

    def _finish_open_step(self, cb: Callable[[dict[str, Any]], None], payload: dict[str, Any]) -> None:
        self._opening_in_progress = False
        self._opening_platform = ""
        try:
            cb(payload)
        finally:
            if self._pending_open_queue:
                nxt_pid, nxt_url, nxt_force, nxt_cb = self._pending_open_queue.pop(0)
                QTimer.singleShot(0, lambda: self.open_tab_async(nxt_pid, nxt_url, nxt_force, nxt_cb))

    def _start_open_tab_async(
        self,
        platform_id: str,
        url: str,
        force_navigate: bool,
        cb: Callable[[dict[str, Any]], None],
    ) -> None:
        from .radar_uncut_hub import (
            BROWSER_CDP_PORTS,
            BROWSER_PROFILE_DIRS,
            _CHROMIUM_DOMESTIC_PROXY_BYPASS,
            find_local_chromium_browser,
        )

        self._opening_in_progress = True
        try:
            pid = str(platform_id or "compass").strip() or "compass"
            self._opening_platform = pid
            explicit_url = str(url or "").strip()
            if explicit_url:
                target_url = explicit_url
            elif pid == "buyin":
                custom_buyin = self.DEFAULT_URLS.get("buyin") or self.BUYIN_LOGIN_URL
                if custom_buyin != self.BUYIN_LOGIN_URL:
                    target_url = custom_buyin
                else:
                    auth_st = self._main_win.store.read("embed-auth-state", default={})
                    is_buyin_authed = bool(isinstance(auth_st, dict) and auth_st.get("buyin_authed"))
                    target_url = self.BUYIN_DASH_URL if is_buyin_authed else self.BUYIN_LOGIN_URL
            else:
                target_url = self.DEFAULT_URLS.get(pid, self.COMPASS_DEFAULT_URL)
            self._prune_dead_tabs()
            self.active_platform = pid

            self._service.radar_hub.workspace_hub.set_embedded_mode(self.mode == "embedded")
            self._service.radar_hub.workspace_hub.ensure_daemon()

            if pid in self._tabs:
                rec = self._tabs[pid]
                whub = self._service.radar_hub.workspace_hub
                sess = whub.find_active_session(platform_id=pid)
                cur_sess_u = (sess.current_url.lower() if (sess and sess.alive) else "")
                if force_navigate and explicit_url:
                    if sess and sess.alive:
                        sess.call("Page.navigate", {"url": explicit_url}, timeout=4.0)
                    rec["url"] = explicit_url
                elif pid == "buyin" and not explicit_url and sess and sess.alive:
                    # If user already scanned QR (Buyin auth cookies live) while tab sat on `/account/login` or `douyinec.com`, jump straight to `选品广场`!
                    # NEVER re-send `?log_out=1` onto an open Buyin tab unless the user explicitly selected the switch-account URL!
                    if ("/account/login" in cur_sess_u or "douyinec.com" in cur_sess_u) and whub.has_live_buyin_auth_cookies(sess):
                        whub._mark_buyin_authed(True)
                        sess.call("Page.navigate", {"url": self.BUYIN_DASH_URL}, timeout=4.0)
                        rec["url"] = self.BUYIN_DASH_URL
                    elif "douyinec.com" in cur_sess_u:
                        sess.call("Page.navigate", {"url": self.BUYIN_LOGIN_CLEAN_URL}, timeout=4.0)
                        rec["url"] = self.BUYIN_LOGIN_CLEAN_URL
                elif pid != "buyin" and sess and sess.alive:
                    # Switching back to `抖音罗盘` / `蝉妈妈` after logging into `百应罗盘`: automatically sync any open `透视查看` card waiting on Buyin!
                    def _auto_sync_tab_cards(_s: Any = sess, _wh: Any = whub) -> None:
                        try:
                            if _wh.is_buyin_authenticated():
                                _s.push_command_to_plugin("refresh_open_decision_cards", {"buyin_authed": True, "only_needs_buyin": True})
                        except Exception:
                            pass

                    threading.Thread(target=_auto_sync_tab_cards, daemon=True).start()
                if self.mode == "embedded":
                    rec["mode"] = "embedded"
                    self._slot_visible = bool(self._want_slot_visible)
                    self._embed_hwnd(int(rec["hwnd"]), int(rec.get("orig_style") or self.WS_OVERLAPPEDWINDOW))
                    self._apply_visibility_and_bounds()
                else:
                    rec["mode"] = "standalone"
                    self._popout_hwnd(int(rec["hwnd"]), int(rec.get("orig_style") or self.WS_OVERLAPPEDWINDOW))
                self._finish_open_step(cb, self.get_status())
                return

            if _IS_OFFSCREEN_QT:
                self._tabs[pid] = {"platform_id": pid, "hwnd": 0, "orig_style": 0, "url": target_url, "mode": self.mode}
                self._finish_open_step(cb, self.get_status())
                return

            b_info = find_local_chromium_browser("edge")
            if not b_info.get("found"):
                b_info = find_local_chromium_browser("chrome")
            if not b_info.get("found"):
                self._finish_open_step(cb, {"ok": False, "error": "未检测到本机 Microsoft Edge 或 Chrome 浏览器"})
                return

            b_kind = str(b_info.get("kind") or "edge")
            # Isolate Buyin (creator type=24) into its own dedicated profile & CDP port so `.jinritemai.com` cookies NEVER clash with Compass (merchant shop)!
            prof_key = f"buyin_{b_kind}" if pid == "buyin" and f"buyin_{b_kind}" in BROWSER_PROFILE_DIRS else b_kind
            if self.cdp_port_override:
                cdp_port = int(self.cdp_port_override + (1 if pid == "buyin" else 0))
            else:
                cdp_port = int(BROWSER_CDP_PORTS.get(prof_key, BROWSER_CDP_PORTS.get(b_kind, 19223)))
            prof_dir = (self._main_win.store.root / BROWSER_PROFILE_DIRS.get(prof_key, "edge_radar_profile")).resolve()
            prof_dir.mkdir(parents=True, exist_ok=True)

            before_map = self._enum_visible_chrome_hwnds(min_w=0, min_h=0)
            claimed_hwnds = {int(r.get("hwnd") or 0) for r in self._tabs.values()}

            lx, ly, lw, lh = self._last_logical_rect
            win_pos = self._main_win.mapToGlobal(QPoint(int(lx), int(ly)))
            init_w = max(800, int(lw))
            init_h = max(560, int(lh))

            cmd = [
                b_info["exe"],
                f"--remote-debugging-port={cdp_port}",
                "--remote-allow-origins=*",
                f"--user-data-dir={prof_dir}",
                f"--proxy-bypass-list={_CHROMIUM_DOMESTIC_PROXY_BYPASS}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-popup-blocking",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
                f"--app={target_url}",
                f"--window-position={win_pos.x()},{win_pos.y()}",
                f"--window-size={init_w},{init_h}",
            ]
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            self._schedule_bg_cdp_attach()

            state = {"ticks": 0, "checked_orphan": False, "profile_pids": set()}
            timer = QTimer(self._main_win)
            timer.setInterval(45)
            self._poll_timer = timer

            def _on_tick() -> None:
                state["ticks"] += 1
                now_map = self._enum_visible_chrome_hwnds(min_w=260, min_h=180)
                diff = [h for h in now_map if h not in before_map and h not in claimed_hwnds]
                new_hwnd = diff[-1] if diff else 0

                if not new_hwnd and state["ticks"] >= 55 and not state["checked_orphan"]:
                    state["checked_orphan"] = True
                    state["profile_pids"] = self._find_profile_pids_win32(prof_dir)
                if not new_hwnd and state["profile_pids"]:
                    orphan_hits = [
                        h
                        for h, (h_pid, _title) in now_map.items()
                        if h not in claimed_hwnds and h_pid in state["profile_pids"]
                    ]
                    if orphan_hits:
                        new_hwnd = orphan_hits[-1]

                if new_hwnd:
                    timer.stop()
                    timer.deleteLater()
                    self._poll_timer = None
                    u32, _, _ = _get_win32_apis()
                    orig_style = int(u32.GetWindowLongW(int(new_hwnd), self.GWL_STYLE))
                    self.active_platform = pid
                    self._tabs[pid] = {
                        "platform_id": pid,
                        "hwnd": int(new_hwnd),
                        "orig_style": orig_style,
                        "url": target_url,
                        "mode": self.mode,
                    }
                    if self.mode == "embedded":
                        self._slot_visible = bool(self._want_slot_visible)
                        self._embed_hwnd(int(new_hwnd), orig_style)
                        self._apply_visibility_and_bounds()
                    else:
                        self._popout_hwnd(int(new_hwnd), orig_style)
                    self._schedule_bg_cdp_attach()
                    self._finish_open_step(cb, self.get_status())
                    return

                if state["ticks"] >= 180:
                    timer.stop()
                    timer.deleteLater()
                    self._poll_timer = None
                    self._finish_open_step(
                        cb,
                        {"ok": False, "error": "等待本机 Microsoft Edge 窗口响应超时，请确认 Edge 未被安全软件拦截后重试"},
                    )

            timer.timeout.connect(_on_tick)
            timer.start()
        except Exception as exc:
            self._finish_open_step(cb, {"ok": False, "error": str(exc)})

    def open_tab(self, platform_id: str = "buyin", url: str = "", force_navigate: bool = False) -> dict[str, Any]:
        if _IS_OFFSCREEN_QT or (str(platform_id or "buyin").strip() or "buyin") in self._tabs:
            box: dict[str, Any] = {}
            self.open_tab_async(platform_id=platform_id, url=url, force_navigate=force_navigate, on_done=lambda r: box.update(r))
            if box.get("ok") is False:
                raise RuntimeError(str(box.get("error") or "启动内嵌浏览器失败"))
            return box or self.get_status()

        loop = QEventLoop()
        out: dict[str, Any] = {}

        def _done(res: dict[str, Any]) -> None:
            out.update(res)
            loop.quit()

        self.open_tab_async(platform_id=platform_id, url=url, force_navigate=force_navigate, on_done=_done)
        if not out:
            loop.exec()
        if out.get("ok") is False:
            raise RuntimeError(str(out.get("error") or "启动内嵌浏览器失败"))
        return out

    def sync_rect(self, args: dict[str, Any]) -> dict[str, Any]:
        css_l = float(args.get("left") or 0.0)
        css_t = float(args.get("top") or 0.0)
        css_w = float(args.get("width") or 0.0)
        css_h = float(args.get("height") or 0.0)
        vp_w = max(1.0, float(args.get("viewport_width") or css_w or 1280.0))
        vp_h = max(1.0, float(args.get("viewport_height") or css_h or 760.0))
        vis = bool(args.get("visible", True)) and css_w >= 120 and css_h >= 120
        self._want_slot_visible = vis
        self._slot_visible = vis
        self._last_css_meta = {"left": css_l, "top": css_t, "width": css_w, "height": css_h, "vp_w": vp_w, "vp_h": vp_h}

        if css_w >= 80 and css_h >= 80:
            view_w = max(1.0, float(self._main_win.view.width() or vp_w))
            view_h = max(1.0, float(self._main_win.view.height() or vp_h))
            view_off = self._main_win.view.mapTo(self._main_win, QPoint(0, 0))
            sx = view_w / vp_w
            sy = view_h / vp_h
            self._last_logical_rect = (
                int(round(view_off.x() + css_l * sx)),
                int(round(view_off.y() + css_t * sy)),
                max(120, int(round(css_w * sx))),
                max(120, int(round(css_h * sy))),
            )
        self._apply_visibility_and_bounds()
        return self.get_status()

    def set_visible(self, visible: bool) -> dict[str, Any]:
        self._want_slot_visible = bool(visible)
        self._slot_visible = bool(visible)
        self._apply_visibility_and_bounds()
        return self.get_status()

    def popout_standalone(self, platform_id: str = "") -> dict[str, Any]:
        self._prune_dead_tabs()
        pid = str(platform_id or self.active_platform or "").strip()
        self.mode = "standalone"
        self._service.radar_hub.workspace_hub.set_embedded_mode(False)
        rec = self._tabs.get(pid)
        if rec and self._is_valid_hwnd(int(rec.get("hwnd") or 0)):
            rec["mode"] = "standalone"
            self._popout_hwnd(int(rec["hwnd"]), int(rec.get("orig_style") or self.WS_OVERLAPPEDWINDOW))
        return self.get_status()

    def reembed(self, platform_id: str = "") -> dict[str, Any]:
        self._prune_dead_tabs()
        pid = str(platform_id or self.active_platform or "").strip()
        if pid:
            self.active_platform = pid
        self.mode = "embedded"
        self._want_slot_visible = True
        self._slot_visible = True
        self._service.radar_hub.workspace_hub.set_embedded_mode(True)
        rec = self._tabs.get(self.active_platform)
        if rec and self._is_valid_hwnd(int(rec.get("hwnd") or 0)):
            rec["mode"] = "embedded"
            self._embed_hwnd(int(rec["hwnd"]), int(rec.get("orig_style") or self.WS_OVERLAPPEDWINDOW))
        self._apply_visibility_and_bounds()
        return self.get_status()

    def close_tab(self, platform_id: str = "") -> dict[str, Any]:
        self._prune_dead_tabs()
        pid = str(platform_id or self.active_platform or "").strip()
        rec = self._tabs.pop(pid, None)
        if rec and os.name == "nt" and not _IS_OFFSCREEN_QT:
            hwnd = int(rec.get("hwnd") or 0)
            if self._is_valid_hwnd(hwnd):
                u32, _, _ = _get_win32_apis()
                self._sync_thread_input(hwnd, False)
                u32.SetParent(hwnd, 0)
                u32.PostMessageW(hwnd, self.WM_CLOSE, 0, 0)
        if self._tabs:
            self.active_platform = next(iter(self._tabs))
        self._apply_visibility_and_bounds()
        return self.get_status()

    def shutdown(self) -> None:
        if self._poll_timer is not None:
            try:
                self._poll_timer.stop()
                self._poll_timer.deleteLater()
            except Exception:
                pass
            self._poll_timer = None
        if os.name == "nt" and not _IS_OFFSCREEN_QT:
            u32, _, _ = _get_win32_apis()
            for rec in list(self._tabs.values()):
                hwnd = int(rec.get("hwnd") or 0)
                if self._is_valid_hwnd(hwnd):
                    try:
                        self._sync_thread_input(hwnd, False)
                        u32.SetParent(hwnd, 0)
                        u32.PostMessageW(hwnd, self.WM_CLOSE, 0, 0)
                    except Exception:
                        pass
        self._tabs.clear()
        try:
            self._host_container.hide()
        except Exception:
            pass

    def get_status(self) -> dict[str, Any]:
        self._prune_dead_tabs()
        return {
            "ok": True,
            "mode": self.mode,
            "active_platform": self.active_platform,
            "slot_visible": self._slot_visible,
            "has_active_window": self.active_platform in self._tabs,
            "open_tabs": [
                {
                    "platform_id": pid,
                    "url": r.get("url") or "",
                    "mode": r.get("mode") or self.mode,
                    "embedded": (r.get("mode") or self.mode) == "embedded",
                }
                for pid, r in self._tabs.items()
            ],
            "extension_dir": str(self._service.radar_hub.workspace_hub.extension_dir),
        }


class MainWindow(QMainWindow):
    _radar_cmd_signal = Signal(str, object, object)
    _promo_alert_signal = Signal(object)
    _live_stream_ready_signal = Signal(object, str)
    _telemetry_signal = Signal(object)

    def __init__(self, store: Store | None = None, *, mcp_port: int = MCP_PORT, enforce_license: bool = False) -> None:
        super().__init__()
        QNetworkProxyFactory.setUseSystemConfiguration(False)
        QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.store = store or Store(DATA)
        self._radar_browser: RadarBrowserWindow | None = None
        self._embedded_edge: EmbeddedRealBrowserController | None = None
        self._native_player_dlg: NativeVideoPreviewDialog | None = None
        self._telemetry_log_win: TelemetryLogSideWindow | None = None
        self._restored_side_log_once: bool = False
        self.setWindowTitle(f"{APP_NAME} V{APP_VERSION} · by微信：Jack775555")
        self.resize(1480, 880)
        self.setMinimumSize(1000, 640)

        ico = ASSETS / "brand" / "guashop.ico"
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))

        self.service = Service(
            self.store,
            emit_event=lambda evt: self.bridge.push_event(evt) if hasattr(self, "bridge") else None,
            enforce_license=enforce_license,
        )
        self.service._radar_browser_controller = self.call_radar_browser_threadsafe
        self._radar_cmd_signal.connect(self._on_radar_cmd_signal)
        self._promo_alert_signal.connect(self._show_topmost_promo_alert)
        self._live_stream_ready_signal.connect(lambda cb, u: cb(u) if callable(cb) else None)
        self._telemetry_signal.connect(self._on_telemetry_event_ui)
        self._active_promo_dlg: QDialog | None = None
        self.bridge = WebBridge(self, self.service)

        # Start embedded 8766 Global MCP HTTP server
        self.mcp_server = LiveHttpMcpServer(self.service, host=MCP_HOST, port=mcp_port)
        try:
            self.mcp_server.start()
        except OSError:
            # Fallback to ephemeral port if 8766 already bound in test
            self.mcp_server = LiveHttpMcpServer(self.service, host=MCP_HOST, port=0)
            self.mcp_server.start()

        # Start license background lease/notice polling cleanly
        if hasattr(self.service.license, "start_background_sync"):
            try:
                self.service.license.start_background_sync()
            except Exception:
                pass

        self.profile = QWebEngineProfile("guashop_profile", self)
        self.page = QWebEnginePage(self.profile, self)
        settings = self.page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

        self.channel = QWebChannel(self.page)
        self.channel.registerObject("bridge", self.bridge)
        self.page.setWebChannel(self.channel)

        self.view = _DropAwareWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.view.setPage(self.page)
        self.setAcceptDrops(True)
        self.setCentralWidget(self.view)

        ui_index = ROOT / "ui" / "index.html"
        self.view.setUrl(QUrl.fromLocalFile(str(ui_index.resolve())))

    def handle_ui_dialog(self, method: str, args: dict[str, Any]) -> Any:
        if method == "pick_files":
            title = str(args.get("title") or "选择文件")
            kind = str(args.get("kind") or "any").strip().lower()
            kind_filters = {
                "image": "图片文件 (*.jpg *.jpeg *.png *.webp *.bmp);;所有文件 (*.*)",
                "video": "视频文件 (*.mp4 *.mov *.mkv *.avi *.webm *.m4v);;所有文件 (*.*)",
                "audio": "音频文件 (*.mp3 *.wav *.m4a *.aac *.flac *.ogg);;所有文件 (*.*)",
                "font": "中文字体 (*.ttf *.otf *.ttc);;所有文件 (*.*)",
                "text": "文本文件 (*.txt *.srt *.csv *.md);;所有文件 (*.*)",
                "table": "榜单表格与链接 (*.xlsx *.csv *.tsv *.json *.txt);;所有文件 (*.*)",
            }
            flt = str(args.get("filters") or args.get("filter") or kind_filters.get(kind) or "媒体与字体文件 (*.mp4 *.mov *.mkv *.jpg *.jpeg *.png *.webp *.mp3 *.wav *.ttf *.otf *.txt);;所有文件 (*.*)")
            multi = bool(args.get("multiple", False))
            if multi:
                files, _ = QFileDialog.getOpenFileNames(self, title, "", flt)
                return {"paths": files}
            f, _ = QFileDialog.getOpenFileName(self, title, "", flt)
            return {"paths": [f] if f else [], "path": f}
        if method == "pick_folder":
            d = QFileDialog.getExistingDirectory(self, str(args.get("title") or "选择文件夹"), str(args.get("initial") or ""))
            return {"path": d}
        if method == "open_folder":
            target = Path(str(args.get("path") or ROOT / "outputs" / "成片导出"))
            if not target.is_absolute():
                target = ROOT / target
            target.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))
            return {"ok": True, "path": str(target)}
        if method == "reveal_file":
            fp = Path(str(args.get("path") or args.get("file_path") or ""))
            if str(fp) not in ("", ".") and not fp.is_absolute():
                fp = ROOT / fp
            if fp.is_file() and os.name == "nt":
                import subprocess
                subprocess.Popen(["explorer.exe", f"/select,{fp.resolve()}"])
                return {"ok": True, "exists": True, "path": str(fp.resolve())}
            target = fp.parent if fp.suffix else (fp if str(fp) else (ROOT / "outputs" / "成片导出"))
            target.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))
            return {"ok": True, "exists": False, "path": str(target.resolve())}
        if method == "open_local_file":
            item_id = str(args.get("item_id") or "").strip()
            src_kind = str(args.get("source") or "radar").strip().lower()
            reveal_in_explorer = bool(args.get("reveal", False))
            raw_fallback = str(args.get("path") or "").strip()
            if src_kind == "peer_monitor":
                check_res = self.service.shop_monitor.verify_peer_video_file(item_id, fallback_path=raw_fallback)
            elif item_id:
                check_res = self.service.radar_hub.verify_or_mark_local_file(item_id, fallback_path=raw_fallback)
            else:
                exists = bool(raw_fallback and Path(raw_fallback).is_file())
                check_res = {"ok": True, "exists": exists, "path": str(Path(raw_fallback).resolve()) if exists else raw_fallback}
            if not check_res.get("exists"):
                return check_res
            real_fp = Path(str(check_res["path"])).resolve()
            if reveal_in_explorer and os.name == "nt":
                import subprocess
                subprocess.Popen(["explorer.exe", f"/select,{real_fp}"])
            else:
                if os.name == "nt":
                    os.startfile(str(real_fp))
                else:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(real_fp)))
            return check_res
        if method == "native_video_preview":
            from .mcp_hub import _referer_for_media_url, _resolve_stream_target
            from urllib.parse import urlencode

            item_id = str(args.get("item_id") or args.get("id") or "").strip()
            plat_id = str(args.get("platform") or "").strip()
            src_mod = str(args.get("source_module") or "").strip()
            title = str(args.get("title") or "").strip()
            plat_lbl = str(args.get("platform_label") or "带货视频").strip()
            meta_txt = str(args.get("meta_text") or "").strip()
            known_dur = float(args.get("duration") or 0.0)
            raw_v_url = str(args.get("video_url") or "").strip()
            raw_share_url = str(args.get("share_url") or "").strip()
            raw_cover_url = str(args.get("cover_url") or "").strip()
            raw_dec_k = str(args.get("decode_key") or "").strip()
            if item_id and hasattr(self.service, "radar_hub"):
                try:
                    hit_rec = next((x for x in self.service.radar_hub._load_items() if x.get("id") == item_id), None)
                    if hit_rec:
                        if not plat_id:
                            plat_id = str(hit_rec.get("platform") or "")
                        if not src_mod:
                            src_mod = "radar"
                        if not plat_lbl or plat_lbl == "带货视频":
                            plat_lbl = str(hit_rec.get("platform_label") or plat_lbl)
                        if not raw_share_url:
                            raw_share_url = str(hit_rec.get("share_url") or "")
                        if not raw_cover_url:
                            raw_cover_url = str(hit_rec.get("cover_path") or hit_rec.get("cover_url") or "")
                    elif not plat_id and hasattr(self.service, "shop_monitor"):
                        hit_pv = self.service.shop_monitor.find_peer_video(item_id)
                        if hit_pv:
                            plat_id = str(hit_pv.get("platform") or "")
                            if not src_mod:
                                src_mod = "peer_monitor"
                            if not plat_lbl or plat_lbl == "带货视频":
                                plat_lbl = str(hit_pv.get("platform_label") or plat_lbl)
                except Exception:
                    pass

            local_p, direct_u, _cov, dec_k = _resolve_stream_target(
                self.service,
                item_id=item_id,
                video_path=str(args.get("video_path") or ""),
                video_url=raw_v_url,
                decode_key=raw_dec_k,
            )

            is_local = False
            play_qurl: QUrl | None = None
            fallback_qurl: QUrl | None = None
            resolved_local_str = ""

            if local_p and Path(local_p).is_file():
                lp_obj = Path(local_p).resolve()
                if dec_k:
                    from .uncut_fission_engine import decrypt_wechat_channels_file
                    import hashlib

                    c_dir = (self.store.root / "web_preview_cache").resolve()
                    c_dir.mkdir(parents=True, exist_ok=True)
                    fp_h = hashlib.sha1(f"loc|{lp_obj}|{lp_obj.stat().st_size}|{dec_k}".encode("utf-8", errors="ignore")).hexdigest()[:16]
                    dec_p = c_dir / f"wxdec_{fp_h}.mp4"
                    if not dec_p.is_file() or dec_p.stat().st_size < 1024:
                        decrypt_wechat_channels_file(lp_obj, dec_p, decode_key=dec_k)
                    if dec_p.is_file():
                        lp_obj = dec_p
                is_local = True
                resolved_local_str = str(lp_obj)
                play_qurl = QUrl.fromLocalFile(resolved_local_str)
            elif direct_u.startswith(("http://", "https://")):
                q_params = {"item_id": item_id, "video_url": direct_u}
                if dec_k:
                    q_params["decode_key"] = dec_k
                relay_str = (
                    f"http://127.0.0.1:{self.mcp_server.port}/api/raw_mp4/{item_id or 'stream'}.mp4?{urlencode(q_params)}"
                    if self.mcp_server.port > 0
                    else ""
                )
                if dec_k and relay_str:
                    # WeChat ISAAC-64 encrypted stream requires on-the-fly 128KB header XOR
                    play_qurl = QUrl(relay_str)
                else:
                    # Physical NIC direct GPU hardware decode (0.2s load for Buyin/Douyin/Kuaishou/WeChat unencrypted MP4)
                    play_qurl = QUrl(direct_u)
                    if relay_str:
                        fallback_qurl = QUrl(relay_str)

            if play_qurl is None or not play_qurl.isValid():
                has_builtin_tab = bool(self._radar_browser is not None and plat_id in self._radar_browser._pages)
                has_cdp_port = bool(
                    hasattr(self.service, "radar_hub")
                    and any(self.service.radar_hub._is_local_tcp_port_open(p) for p in (19223, 19225, 19222, 19226, 9222))
                )
                if has_builtin_tab or has_cdp_port:
                    if self._native_player_dlg is None:
                        self._native_player_dlg = NativeVideoPreviewDialog(self)
                    dlg_ref = self._native_player_dlg
                    dlg_ref.setWindowTitle(f"带货视频高清直连秒播 · {plat_lbl}")
                    dlg_ref.title_lbl.setText(title or "带货爆款视频")
                    dlg_ref.meta_lbl.setText(meta_txt or plat_lbl)
                    dlg_ref.status_bar_lbl.setText(f"正在从在线【{plat_lbl}】页面提取该条原画无水印直链...")
                    dlg_ref.relogin_box.hide()
                    dlg_ref.show()
                    dlg_ref.raise_()

                    def _apply_found_stream(found_u: str) -> None:
                        if not found_u.startswith(("http://", "https://")):
                            dlg_ref.status_bar_lbl.setText("未能从当前页面提取到视频流，请确认榜单页仍停留在该列表")
                            return
                        if item_id:
                            from .mcp_hub import _persist_item_patch
                            _persist_item_patch(self.service, item_id, {"video_url": found_u})
                        qp2 = {"item_id": item_id, "video_url": found_u}
                        fb_u = (
                            QUrl(f"http://127.0.0.1:{self.mcp_server.port}/api/raw_mp4/{item_id or 'stream'}.mp4?{urlencode(qp2)}")
                            if self.mcp_server.port > 0
                            else None
                        )
                        dlg_ref.load_and_play(
                            item_id=item_id,
                            platform_id=plat_id,
                            source_module=src_mod,
                            title=title,
                            platform_label=plat_lbl,
                            meta_text=meta_txt,
                            play_url=QUrl(found_u),
                            fallback_relay_url=fb_u,
                            is_local=False,
                            local_path="",
                            raw_video_url=found_u,
                            share_url=raw_share_url,
                            cover_url=_cov or raw_cover_url,
                            decode_key=dec_k or raw_dec_k,
                            known_duration=known_dur,
                        )

                    def _probe_cdp_bg() -> None:
                        try:
                            cdp_u = self.service.radar_hub.resolve_item_stream_live(
                                {"id": item_id, "platform": plat_id, "title": title, "cover_url": _cov},
                                builtin_controller=None,
                            )
                        except Exception:
                            cdp_u = ""
                        self._live_stream_ready_signal.emit(_apply_found_stream, str(cdp_u or ""))

                    if has_builtin_tab and self._radar_browser is not None:
                        def _on_builtin_done(bi_u: str) -> None:
                            if bi_u.startswith(("http://", "https://")):
                                _apply_found_stream(bi_u)
                            elif has_cdp_port:
                                threading.Thread(target=_probe_cdp_bg, daemon=True).start()
                            else:
                                _apply_found_stream("")

                        self._radar_browser.probe_row_stream_async(plat_id, title, _cov, _on_builtin_done)
                    else:
                        threading.Thread(target=_probe_cdp_bg, daemon=True).start()
                    return {"ok": True, "native": True, "is_local": False, "resolving_live": True}
                return {"ok": False, "error": "该条目尚未捕获到有效的可播放视频直链（请先保持对应榜单网页在线后再点看视频）"}

            if self._native_player_dlg is None:
                self._native_player_dlg = NativeVideoPreviewDialog(self)
            self._native_player_dlg.load_and_play(
                item_id=item_id,
                platform_id=plat_id,
                source_module=src_mod,
                title=title,
                platform_label=plat_lbl,
                meta_text=meta_txt,
                play_url=play_qurl,
                fallback_relay_url=fallback_qurl,
                is_local=is_local,
                local_path=resolved_local_str,
                raw_video_url=direct_u or raw_v_url,
                share_url=raw_share_url,
                cover_url=_cov or raw_cover_url,
                decode_key=dec_k or raw_dec_k,
                known_duration=known_dur,
            )
            return {"ok": True, "native": True, "is_local": is_local, "url": play_qurl.toString()}
        if method in ("open_external_url", "open_url"):
            url = str(args.get("url") or "").strip()
            if url.startswith(("https://", "http://")):
                QDesktopServices.openUrl(QUrl(url))
            return {"ok": True}
        if method == "clipboard_set":
            txt = str(args.get("text") or "")
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(txt)
            return {"ok": True, "length": len(txt)}
        if method == "clipboard_get":
            cb = QApplication.clipboard()
            txt = str(cb.text() or "") if cb is not None else ""
            return {"ok": True, "text": txt}
        if method in ("log_window_toggle", "log_window_open", "log_window_close", "log_window_status", "log_window_clear"):
            lw = self.ensure_telemetry_log_window()
            if method == "log_window_status":
                return lw.get_status()
            if method == "log_window_clear":
                clr = lw.clear_all_logs()
                return {**lw.get_status(), **clr}
            if method == "log_window_open":
                return lw.open_side_window(manual=True)
            if method == "log_window_close":
                return lw.close_by_user()
            if lw.isVisible():
                return lw.close_by_user()
            return lw.open_side_window(manual=True)
        return {"ok": False}

    def ensure_telemetry_log_window(self) -> TelemetryLogSideWindow:
        if self._telemetry_log_win is None:
            self._telemetry_log_win = TelemetryLogSideWindow(self)
        return self._telemetry_log_win

    def _on_telemetry_event_ui(self, payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            return
        ev_type = str(payload.get("type") or "")
        if ev_type == "builtin_native_video_preview":
            data_prev = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            try:
                self.handle_ui_dialog("native_video_preview", dict(data_prev))
            except Exception:
                pass
            return
        if ev_type == "radar_harvest_prefs_changed":
            data_hp = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            if self._radar_browser is not None:
                try:
                    self._radar_browser.sync_auto_harvest_ui(bool(data_hp.get("auto_harvest_enabled", True)))
                except Exception:
                    pass
            return
        if ev_type == "browser_batch_video_action":
            data_b = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            if str(data_b.get("target") or "") in ("fission", "clone"):
                try:
                    if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                        if self.isMinimized():
                            self.showNormal()
                        self.show()
                        _force_show_window_win32(self)
                        self.raise_()
                        self.activateWindow()
                except Exception:
                    pass
            return
        if ev_type == "switch_embedded_browser_tab":
            try:
                if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                    if self.isMinimized():
                        self.showNormal()
                    self.show()
                    self.raise_()
            except Exception:
                pass
            return
        if ev_type == "activate_main_window":
            try:
                if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                    if self.isMinimized():
                        self.showNormal()
                    self.show()
                    self.raise_()
                    self.activateWindow()
            except Exception:
                pass
            return
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        lw = self.ensure_telemetry_log_window()
        if ev_type == "telemetry_log":
            stage_s = str(data.get("stage") or "").upper()
            should_pop = stage_s.startswith((
                "BATCH_",
                "SLICE",
                "SHUFFLE",
                "FISSION",
                "UNCUT",
                "PIPELINE",
                "YUNET",
                "VERIFY",
                "TRANSCODE",
                "DOUBAO_POOL",
            ))
            lw.append_log_entry(data, auto_pop=should_pop)
        elif ev_type == "telemetry_logs_cleared":
            lw._entries.clear()
            lw._rerender_entries()
        elif ev_type in ("job_updated", "progress", "job_progress", "job"):
            if str(data.get("status") or "").lower() == "running" and str(data.get("kind") or "") in (
                "uncut_fission",
                "uncut_run_fission",
                "clone_v2_batch_build_compare",
                "clone_v2_batch_run",
            ):
                lw._user_closed_session = False
            lw.update_job_progress(data)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._restored_side_log_once:
            self._restored_side_log_once = True
            if not _IS_OFFSCREEN_QT:
                prefs = self.store.read("telemetry-win-prefs", default={})
                if isinstance(prefs, dict) and prefs.get("visible"):
                    QTimer.singleShot(220, lambda: self.ensure_telemetry_log_window().open_side_window(manual=False))

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        if self._telemetry_log_win is not None and self._telemetry_log_win.isVisible():
            self._telemetry_log_win.sync_geometry_to_main()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._telemetry_log_win is not None and self._telemetry_log_win.isVisible():
            self._telemetry_log_win.sync_geometry_to_main()
        if self._embedded_edge is not None:
            self._embedded_edge._apply_visibility_and_bounds()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            if self._embedded_edge is not None:
                self._embedded_edge._apply_visibility_and_bounds()
            if self._telemetry_log_win is not None:
                if self.isMinimized():
                    self._telemetry_log_win._was_open_before_min = self._telemetry_log_win.isVisible()
                    if self._telemetry_log_win.isVisible():
                        self._telemetry_log_win.hide()
                elif getattr(self._telemetry_log_win, "_was_open_before_min", False):
                    self._telemetry_log_win._was_open_before_min = False
                    self._telemetry_log_win.open_side_window(manual=False)

    def ensure_embedded_edge(self) -> EmbeddedRealBrowserController:
        if self._embedded_edge is None:
            self._embedded_edge = EmbeddedRealBrowserController(self)
        return self._embedded_edge

    def ensure_radar_browser(self) -> RadarBrowserWindow:
        if self._radar_browser is None:
            self._radar_browser = RadarBrowserWindow(self)
        return self._radar_browser

    def handle_radar_browser_sync(self, method: str, args: dict[str, Any]) -> dict[str, Any]:
        if method.startswith("radar_embed_"):
            emb = self.ensure_embedded_edge()
            if method == "radar_embed_status":
                return emb.get_status()
            if method == "radar_embed_open":
                return emb.open_tab(
                    platform_id=str(args.get("platform_id") or args.get("platform") or "buyin"),
                    url=str(args.get("url") or ""),
                    force_navigate=bool(args.get("force_navigate", False)),
                )
            if method == "radar_embed_sync_rect":
                return emb.sync_rect(args)
            if method == "radar_embed_set_visible":
                return emb.set_visible(bool(args.get("visible", False)))
            if method == "radar_embed_popout":
                return emb.popout_standalone(str(args.get("platform_id") or ""))
            if method in ("radar_embed_reembed", "radar_embed_reposition"):
                return emb.reembed(str(args.get("platform_id") or ""))
            if method == "radar_embed_close_tab":
                return emb.close_tab(str(args.get("platform_id") or ""))
            if method == "radar_embed_nav":
                return self.service.radar_hub.workspace_hub.navigate_embedded_history(
                    str(args.get("direction") or args.get("action") or "reload"),
                    platform_id=str(args.get("platform_id") or emb.active_platform or ""),
                )
            return emb.get_status()
        if method == "radar_browser_status":
            if self._radar_browser is None:
                return {
                    "ok": True,
                    "opened": False,
                    "visible": False,
                    "current_platform": "qianchuan",
                    "current_url": "",
                    "page_title": "",
                    "persistent_profile": str((self.store.root / "radar_browser_profile").resolve()),
                }
            return self._radar_browser.get_status()
        if method == "radar_browser_close":
            if self._radar_browser is not None:
                self._radar_browser.hide()
                return self._radar_browser.get_status()
            return {"ok": True, "opened": False, "visible": False}
        rb = self.ensure_radar_browser()
        if method == "radar_browser_1688_image_search":
            return rb.run_1688_image_search(
                image_path=str(args.get("image_path") or ""),
                js_code=str(args.get("js_code") or ""),
                show_window=bool(args.get("show_window", True)),
            )
        if method == "radar_browser_qianchuan_push":
            return rb.run_qianchuan_push(
                video_paths=list(args.get("video_paths") or []),
                js_code=str(args.get("js_code") or ""),
                show_window=bool(args.get("show_window", True)),
            )
        if method == "radar_browser_qianchuan_cleaner":
            return rb.run_qianchuan_cleaner(
                js_code=str(args.get("js_code") or ""),
                show_window=bool(args.get("show_window", True)),
            )
        return rb.open_platform(
            platform_id=str(args.get("platform_id") or args.get("platform") or "qianchuan"),
            url=str(args.get("url") or ""),
            show_window=bool(args.get("show_window", True)),
            force_navigate=bool(args.get("force_navigate", False)),
            login_prompt=str(args.get("login_prompt") or ""),
        )

    def _on_radar_cmd_signal(self, method: str, args: dict[str, Any], box: dict[str, Any]) -> None:
        evt: threading.Event = box["event"]
        if method == "radar_browser_patrol":
            try:
                rb = self.ensure_radar_browser()

                def _done_patrol(payload: dict[str, Any]) -> None:
                    box["result"] = payload
                    evt.set()

                rb.patrol_page_async(
                    platform_id=str(args.get("platform_id") or args.get("platform") or "douyin"),
                    url=str(args.get("url") or ""),
                    peer_name=str(args.get("peer_name") or args.get("name") or ""),
                    on_done=_done_patrol,
                )
            except Exception as exc:
                box["error"] = exc
                evt.set()
            return
        if method == "radar_browser_sniff":
            try:
                rb = self.ensure_radar_browser()

                def _done(payload: dict[str, Any]) -> None:
                    box["result"] = payload
                    evt.set()

                rb.sniff_current_page_async(_done, platform_id=str(args.get("platform_id") or args.get("platform") or ""))
            except Exception as exc:
                box["error"] = exc
                evt.set()
            return
        if method == "radar_browser_eval":
            try:
                rb = self.ensure_radar_browser()

                def _done_eval(payload: dict[str, Any]) -> None:
                    box["result"] = payload
                    evt.set()

                rb.eval_js_async(
                    platform_id=str(args.get("platform_id") or args.get("platform") or ""),
                    js_code=str(args.get("js_code") or "null"),
                    on_done=_done_eval,
                )
            except Exception as exc:
                box["error"] = exc
                evt.set()
            return
        try:
            box["result"] = self.handle_radar_browser_sync(method, args)
        except Exception as exc:
            box["error"] = exc
        evt.set()

    def call_radar_browser_threadsafe(self, method: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        if threading.current_thread() is threading.main_thread():
            if method in ("radar_browser_sniff", "radar_browser_patrol"):
                raise RuntimeError(f"请通过异步桥或子线程调用 {method}")
            return self.handle_radar_browser_sync(method, args or {})
        evt = threading.Event()
        box: dict[str, Any] = {"event": evt, "result": None, "error": None}
        self._radar_cmd_signal.emit(method, dict(args or {}), box)
        wait_sec = 15.0 if method == "radar_browser_patrol" else 10.0
        if not evt.wait(timeout=wait_sec):
            raise TimeoutError("内置浏览器命令等待超时")
        if box["error"] is not None:
            raise box["error"]
        res = box["result"] or {"ok": False, "error": "空响应"}
        if isinstance(res, dict) and res.get("ok") is False:
            raise ValueError(str(res.get("error") or "内置浏览器嗅探失败"))
        return res

    def _show_topmost_promo_alert(self, data: dict[str, Any]) -> None:
        """Pop a non-blocking Windows TopMost red-header ad-spend alarm dialog with 1-click jump to Qianchuan/Jinniu."""
        try:
            QApplication.beep()
        except Exception:
            pass
        if self._active_promo_dlg is not None:
            try:
                self._active_promo_dlg.close()
            except Exception:
                pass

        plat_lbl = str(data.get("platform_label") or "巨量千川")
        plat_id = str(data.get("platform") or "qianchuan")
        dash_url = str(data.get("dashboard_url") or "https://qianchuan.jinritemai.com/")
        plan_name = str(data.get("plan_name") or "命中投流计划")
        rule_name = str(data.get("rule_name") or "自动盯盘预警规则")
        metrics_txt = str(data.get("metrics_summary") or "--")
        act_label = str(data.get("action_label") or "人工核查关停/调价")

        dlg = QDialog(None)
        dlg.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        dlg.setWindowTitle(f"{plat_lbl}计划盯盘强预警 · 需人工确认")
        dlg.setMinimumWidth(470)
        dlg.setStyleSheet(
            "QDialog { background: #FFFFFF; font-family: 'Microsoft YaHei', sans-serif; }"
            "QLabel { color: #0F172A; font-size: 12.5px; }"
            "QPushButton { border-radius: 6px; padding: 7px 14px; font-weight: 700; font-size: 12.5px; }"
        )
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        banner = QLabel(f"【{plat_lbl}】投流计划触发止损 / 放量预警！", dlg)
        banner.setStyleSheet(
            "background: #FEF2F2; color: #DC2626; border: 1.5px solid #FCA5A5; border-radius: 7px; padding: 8px 12px; font-size: 13.5px; font-weight: 800;"
        )
        lay.addWidget(banner)

        detail = QLabel(
            f"<b>命中规则：</b>{rule_name}<br>"
            f"<b>命中计划：</b>{plan_name}<br>"
            f"<b>实时指标：</b><span style='color:#DC2626;font-weight:700;'>{metrics_txt}</span><br>"
            f"<b>建议操作：</b><span style='color:#1D4ED8;font-weight:700;'>{act_label}</span><br><br>"
            f"<span style='color:#64748B;font-size:11.5px;'>为保障广告账户资金安全，软件不做静默假关停，请点击下方按钮直达后台人工确认处理。</span>",
            dlg,
        )
        detail.setWordWrap(True)
        lay.addWidget(detail)

        row = QHBoxLayout()
        row.addStretch(1)
        btn_dismiss = QPushButton("已知晓关闭", dlg)
        btn_dismiss.setStyleSheet("background: #F1F5F9; border: 1px solid #CBD5E1; color: #334155;")
        btn_dismiss.clicked.connect(dlg.close)

        btn_jump = QPushButton(f"立即打开【{plat_lbl}】后台处理", dlg)
        btn_jump.setStyleSheet("background: #DC2626; border: 1px solid #B91C1C; color: #FFFFFF;")

        def _on_jump() -> None:
            dlg.close()
            try:
                prefs = self.service.radar_hub.get_browser_preferences()
                if str(prefs.get("preferred_browser") or "").lower() == "builtin":
                    self.handle_radar_browser_sync("radar_browser_open", {"platform_id": plat_id, "url": dash_url, "show_window": True})
                else:
                    self.service.radar_hub.launch_system_browser(platform_id=plat_id, url=dash_url)
            except Exception:
                QDesktopServices.openUrl(QUrl(dash_url))

        btn_jump.clicked.connect(_on_jump)
        row.addWidget(btn_dismiss)
        row.addWidget(btn_jump)
        lay.addLayout(row)

        self._active_promo_dlg = dlg
        dlg.show()
        _force_show_window_win32(dlg)
        dlg.raise_()
        dlg.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:
        try:
            if self._telemetry_log_win is not None:
                self._telemetry_log_win.close()
            if self._native_player_dlg is not None:
                self._native_player_dlg.close()
            if self._embedded_edge is not None:
                self._embedded_edge.shutdown()
            if self._radar_browser is not None:
                self._radar_browser.force_destroy()
            self.mcp_server.stop()
            self.bridge.shutdown()
            if hasattr(self.service, "_job_pool"):
                self.service._job_pool.shutdown(wait=False, cancel_futures=True)
            if hasattr(self.service.license, "stop_background_sync"):
                self.service.license.stop_background_sync()
        except Exception:
            pass
        if hasattr(self.service, "shop_monitor") and hasattr(self.service.shop_monitor, "shutdown"):
            try:
                self.service.shop_monitor.shutdown()
            except Exception:
                pass
        try:
            if hasattr(self, "page") and self.page is not None:
                self.page.setWebChannel(None)
                self.page.deleteLater()
            if hasattr(self, "profile") and self.profile is not None:
                self.profile.deleteLater()
        except Exception:
            pass
        super().closeEvent(event)


def main() -> int:
    QNetworkProxyFactory.setUseSystemConfiguration(False)
    QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    DATA.mkdir(parents=True, exist_ok=True)
    lock_file = QLockFile(str(DATA / "guashop-desktop.lock"))
    lock_file.setStaleLockTime(0)
    if not lock_file.tryLock(100):
        QMessageBox.information(None, APP_NAME, f"{APP_NAME} 已在运行中，请勿重复打开多个窗口。")
        return 0

    win = MainWindow()
    win.showNormal()
    _force_show_window_win32(win)
    win.raise_()
    win.activateWindow()
    return app.exec()
