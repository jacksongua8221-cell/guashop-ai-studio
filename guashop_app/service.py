"""Unified Business Orchestrator, Async Job Queue & RPC Dispatcher (`service.py`)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import copy
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
import uuid
from typing import Any, Callable

from .compliance import auto_sanitize_script, scan_compliance
from .config import (
    APP_CREDIT,
    APP_ID,
    APP_NAME,
    APP_VERSION,
    ASSETS,
    ASPECTS,
    DATA,
    MCP_HOST,
    MCP_PORT,
    OUTPUTS,
    ROOT,
    SIX_SLOTS,
    SUBTITLE_PRESETS,
    TITLE_STYLE_PRESETS,
    Store,
    default_workspace_settings,
    now_iso,
)
from .font_hub import FontHub
from .license_guard import LicenseGateError, LicenseManager
from .product_hub import ProductHub
from .task_hub import TaskHub


class Service:
    """Central coordinator binding ProductHub, VoiceHub, ModelHub, CloneStudio, RemixEngine, and LicenseManager."""

    def __init__(
        self,
        store: Store | None = None,
        *,
        emit_event: Callable[[dict[str, Any]], None] | None = None,
        enforce_license: bool = False,
        license_manager: LicenseManager | None = None,
    ) -> None:
        self.store = store or Store(DATA)
        self.emit_event = emit_event or (lambda evt: None)
        self.enforce_license = enforce_license
        self._lock = threading.RLock()

        self.license = license_manager or LicenseManager(
            self.store,
            on_change=lambda st: self._broadcast("license_changed", st),
        )
        self.products = ProductHub(self.store)
        self.tasks = TaskHub(self.store, self.products)
        self.fonts = FontHub(self.store)

        # Lazy-initialized heavy engines so startup < 0.3s
        self._voice_hub = None
        self._model_hub = None
        self._clone_studio = None
        self._remix_engine = None
        self._clone_v2 = None
        self._radar_hub = None
        self._uncut_fission = None
        self._shop_monitor = None
        self._auto_clip = None
        self._radar_browser_controller: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None

        self._job_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="guashop-job")
        self._jobs: dict[str, dict[str, Any]] = {}
        self._cancel_flags: set[str] = set()
        self._mcp_clients: dict[str, dict[str, Any]] = {}
        self.live_mcp_port: int = MCP_PORT
        self.live_http_started: bool = False
        self._browser_ext_state: dict[str, Any] = {
            "connected": False,
            "source": "",
            "last_ping_at": "",
            "last_sync_at": "",
            "last_page_url": "",
            "last_added": 0,
            "last_batch_size": 0,
            "sync_batches": 0,
        }

    def touch_browser_extension_heartbeat(
        self,
        *,
        source: str = "browser_extension",
        page_url: str = "",
        added: int | None = None,
        batch_size: int | None = None,
    ) -> dict[str, Any]:
        ts = now_iso()
        with self._lock:
            self._browser_ext_state["connected"] = True
            self._browser_ext_state["source"] = str(source or "browser_extension")
            self._browser_ext_state["last_ping_at"] = ts
            if page_url:
                self._browser_ext_state["last_page_url"] = str(page_url)[:260]
            if added is not None:
                self._browser_ext_state["last_sync_at"] = ts
                self._browser_ext_state["last_added"] = int(added)
                self._browser_ext_state["sync_batches"] = int(self._browser_ext_state.get("sync_batches") or 0) + 1
            if batch_size is not None:
                self._browser_ext_state["last_batch_size"] = int(batch_size)
            return dict(self._browser_ext_state)

    @property
    def voice_hub(self):
        if self._voice_hub is None:
            from .voice_hub import VoiceHub
            self._voice_hub = VoiceHub(self.store)
        return self._voice_hub

    @property
    def model_hub(self):
        if self._model_hub is None:
            from .providers import ModelHub
            self._model_hub = ModelHub(self.store)
            self._model_hub.telemetry_cb = lambda msg, lvl="INFO", stg="DOUBAO_POOL": self.uncut_fission.append_log(
                msg, level=lvl, stage=stg
            )
        return self._model_hub

    @property
    def clone_studio(self):
        if self._clone_studio is None:
            from .clone_studio import CloneStudio
            self._clone_studio = CloneStudio(self.store, self.products, self.model_hub, self.voice_hub)
        return self._clone_studio

    @property
    def remix_engine(self):
        if self._remix_engine is None:
            from .remix_engine import RemixEngine
            self._remix_engine = RemixEngine(self.store, self.products, self.model_hub, self.voice_hub)
        return self._remix_engine

    @property
    def clone_v2(self):
        if self._clone_v2 is None:
            from .clone_v2_engine import CloneV2Engine
            self._clone_v2 = CloneV2Engine(self.store, self.products, self.model_hub, self.voice_hub, self.clone_studio)
            self._clone_v2.hd_stream_resolver = lambda aid: self.radar_hub.resolve_douyin_hd_stream(aid)
        return self._clone_v2

    @property
    def radar_hub(self):
        if self._radar_hub is None:
            from .radar_uncut_hub import RadarUncutHub
            self._radar_hub = RadarUncutHub(
                self.store,
                link_resolver=lambda url, **kw: self.clone_v2.parse_share_link(url, **kw),
                emit_event=self.emit_event,
                builtin_controller_getter=lambda: self._radar_browser_controller,
            )
        return self._radar_hub

    @property
    def uncut_fission(self):
        if self._uncut_fission is None:
            from .uncut_fission_engine import UncutFissionEngine
            self._uncut_fission = UncutFissionEngine(
                self.store,
                radar_hub=self.radar_hub,
                emit_event=self.emit_event,
            )
        return self._uncut_fission

    @property
    def auto_clip(self):
        if self._auto_clip is None:
            from .auto_clip_engine import AutoClipEngine
            self._auto_clip = AutoClipEngine(
                self.store,
                self.products,
                voice_hub=self.voice_hub,
                model_hub=self.model_hub,
                remix_engine=self.remix_engine,
                uncut_fission=self.uncut_fission,
                emit_event=self.emit_event,
            )
        return self._auto_clip

    def get_unified_telemetry_logs(self, limit: int = 160) -> dict[str, Any]:
        u_logs = self.uncut_fission.get_logs(limit=limit).get("logs") or []
        a_logs = self.auto_clip.get_logs(limit=limit).get("logs") or []
        merged: list[dict[str, Any]] = []
        for x in u_logs:
            if isinstance(x, dict):
                merged.append({**x, "source": str(x.get("source") or "uncut_fission")})
        for x in a_logs:
            if isinstance(x, dict):
                merged.append({**x, "source": str(x.get("source") or "auto_clip")})
        merged.sort(key=lambda r: str(r.get("iso") or r.get("ts") or ""))
        cap = max(1, min(260, int(limit or 160)))
        log_dir = (self.store.root / "logs").resolve()
        log_dir.mkdir(parents=True, exist_ok=True)
        return {
            "ok": True,
            "logs": merged[-cap:],
            "count": len(merged),
            "log_dir": str(log_dir),
            "uncut_log_file": str(self.uncut_fission._log_file),
            "auto_clip_log_file": str(self.auto_clip._log_file),
        }

    def clear_unified_telemetry_logs(self) -> dict[str, Any]:
        r1 = self.uncut_fission.clear_logs()
        r2 = self.auto_clip.clear_logs()
        return {
            "ok": True,
            "cleared_count": int(r1.get("cleared_count") or 0) + int(r2.get("cleared_count") or 0),
            "released_kb": float(r1.get("released_kb") or 0.0),
            "logs": [],
        }

    @property
    def shop_monitor(self):
        if self._shop_monitor is None:
            from .shop_monitor_engine import ShopMonitorEngine
            self._shop_monitor = ShopMonitorEngine(
                self.store,
                radar_hub=self.radar_hub,
                live_sniffer_cb=self._monitor_live_sniffer_cb,
                ad_action_cb=self._monitor_ad_action_cb,
            )
        return self._shop_monitor

    def _monitor_live_sniffer_cb(self, platform: str, url_or_id: str, meta: dict[str, Any] | None = None) -> Any:
        meta_d = meta if isinstance(meta, dict) else {}
        auto_pop = bool(meta_d.get("auto_pop_login", True))
        if platform == "ad_plans":
            return self.radar_hub.sniff_ad_plans(
                builtin_controller=self._radar_browser_controller if auto_pop or self._radar_browser_controller is not None else None
            )
        from .shop_monitor_engine import resolve_peer_patrol_url

        peer_name = str(meta_d.get("name") or "").strip()
        eff_url = str(meta_d.get("effective_url") or "").strip()
        if not eff_url:
            eff_url, _mode = resolve_peer_patrol_url(platform, peer_name, url_or_id)
        if not eff_url.startswith(("http://", "https://")):
            return {"items": []}

        plat_norm = str(platform or "douyin").strip().lower()
        tab_pid_map = {
            "douyin": "douyin",
            "douyin_shop": "douyin",
            "kuaishou": "kuaishou_jinniu",
            "kuaishou_shop": "kuaishou_jinniu",
            "kuaishou_jinniu": "kuaishou_jinniu",
            "wechat_channels": "wechat_channels",
            "wx_channels": "wechat_channels",
            "chanmama": "chanmama",
            "chanmama_shop": "chanmama",
            "compass": "compass",
            "buyin": "buyin",
            "qianchuan": "qianchuan",
        }
        tab_pid = tab_pid_map.get(plat_norm, "douyin")

        prefs = self.radar_hub.get_browser_preferences()
        pref_b = str(prefs.get("preferred_browser") or "builtin").lower()
        if pref_b == "builtin" and self._radar_browser_controller is not None:
            try:
                if not auto_pop:
                    st_bi = self._radar_browser_controller("radar_browser_status", {})
                    ck_bi = st_bi.get("cookie_online_map") if isinstance(st_bi.get("cookie_online_map"), dict) else {}
                    if not ck_bi.get(tab_pid):
                        return {"items": [], "need_login": True, "opened_builtin_login": False, "platform": tab_pid}
                return self._radar_browser_controller(
                    "radar_browser_patrol",
                    {"platform_id": tab_pid, "url": eff_url, "peer_name": peer_name},
                )
            except Exception:
                return {"items": []}

        active_b = prefs.get("active_browser") or {}
        cdp_url = str(active_b.get("cdp_url") or "http://127.0.0.1:19223")
        cdp_res = self.radar_hub.patrol_url_via_cdp(url=eff_url, platform=tab_pid, cdp_url=cdp_url)
        # If external browser is not connected or not logged in, automatically fall back to Built-in Browser login & Cookie retention!
        if auto_pop and self._radar_browser_controller is not None:
            cdp_items = (cdp_res.get("items") or []) if isinstance(cdp_res, dict) else []
            if not cdp_items and (isinstance(cdp_res, dict) and (cdp_res.get("need_login") or not self.radar_hub.probe_local_cdp(cdp_url=cdp_url).get("connected"))):
                try:
                    return self._radar_browser_controller(
                        "radar_browser_patrol",
                        {"platform_id": tab_pid, "url": eff_url, "peer_name": peer_name},
                    )
                except Exception:
                    pass
        return cdp_res

    def _monitor_ad_action_cb(self, rule: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
        from .shop_monitor_engine import ShopMonitorEngine, _format_action_label, _to_float

        action = str(rule.get("action") or "alert_only")
        act_val = float(_to_float(rule.get("action_value")) or 0.0)
        act_label = str(rule.get("action_label") or _format_action_label(action, act_val))
        plat = str(rule.get("platform") or plan.get("platform") or "qianchuan").lower()
        is_jinniu = "jinniu" in plat or "kuaishou" in plat
        plat_label = "快手磁力金牛" if is_jinniu else "巨量千川"
        dash_url = "https://niu.e.kuaishou.com/" if is_jinniu else "https://qianchuan.jinritemai.com/"
        plan_name = str(plan.get("plan_name") or plan.get("name") or "命中投流计划")
        plan_id = str(plan.get("plan_id") or plan.get("id") or "")
        metrics_txt = ShopMonitorEngine._summarize_plan_metrics(plan)
        rule_name = str(rule.get("name") or "自动盯盘预警")

        honest_status = f"已弹置顶声音强预警（建议：{act_label} · 请人工确认）"
        alert_msg = f"【{plat_label}盯盘命中】计划「{plan_name}」({metrics_txt}) 触发规则「{rule_name}」，建议立即：{act_label}！"

        # Play acoustic warning chime on Windows desktop (skip during headless unit tests)
        if os.name == "nt" and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen" and "unittest" not in sys.modules:
            try:
                import winsound

                winsound.MessageBeep(winsound.MB_ICONHAND)
            except Exception:
                pass

        hit_payload = {
            "rule_id": str(rule.get("id") or ""),
            "rule_name": rule_name,
            "platform": "kuaishou_jinniu" if is_jinniu else "qianchuan",
            "platform_label": plat_label,
            "plan_id": plan_id,
            "plan_name": plan_name,
            "metrics_summary": metrics_txt,
            "action": action,
            "action_label": act_label,
            "dashboard_url": dash_url,
            "exec_status": honest_status,
            "alert_message": alert_msg,
        }
        self._broadcast("promo_monitor_hit", hit_payload)
        self._broadcast("monitor_updated", {"triggered_rule": rule_name, "plan_name": plan_name, "action": action, "exec_status": honest_status})
        return {
            "ok": True,
            "executed": "topmost_alert_only",
            "exec_status": honest_status,
            "message": alert_msg,
        }

    def _format_monitor_state(self, st: dict[str, Any]) -> dict[str, Any]:
        """Return monitor state carrying both canonical engine keys and UI/MCP aliases."""
        out = dict(st)
        out["peers"] = out.get("peer_targets", [])
        out["discovered_items"] = out.get("peer_videos", [])
        out["rules"] = out.get("ad_rules", [])
        out["rule_logs"] = out.get("exec_logs", [])
        if "target" in out and "peer" not in out:
            out["peer"] = out["target"]
        sched = out.get("schedule") or {}
        out["scheduler_running"] = bool(sched.get("auto_running", False))
        out["check_interval_min"] = int(sched.get("interval_minutes", 15))
        if "new_videos_count" in out:
            out.setdefault("new_discovered", out["new_videos_count"])
            out.setdefault("new_count", out["new_videos_count"])
        if isinstance(out.get("triggered"), list):
            out.setdefault("triggered_count", len(out["triggered"]))
            out.setdefault("hit_count", len(out["triggered"]))
        return out

    def _download_peer_monitor_items(
        self,
        items_in: list[Any],
        on_progress: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Download peer monitor videos watermark-free into `outputs/同行监控原片` and persist emerald `downloaded` state."""
        peer_dl_dir = (OUTPUTS / "同行监控原片").resolve()
        peer_dl_dir.mkdir(parents=True, exist_ok=True)
        downloaded_records: list[dict[str, Any]] = []
        dl_map: dict[str, str] = {}
        failed_list: list[dict[str, str]] = []
        valid_items = [x for x in (items_in or []) if isinstance(x, dict)]
        total_cnt = max(1, len(valid_items))

        if callable(on_progress):
            on_progress({"progress": 10, "phase": f"正在直连下载 {len(valid_items)} 条同行无水印原片..."})

        for idx_it, raw_it in enumerate(valid_items, start=1):
            vid_id = str(raw_it.get("id") or raw_it.get("video_id") or "")
            short_t = str(raw_it.get("title") or f"视频{idx_it:02d}")[:20]
            if callable(on_progress):
                pct_cur = min(92, 12 + int(round(78.0 * (idx_it - 1) / total_cnt)))
                on_progress({"progress": pct_cur, "phase": f"正在拉取《{short_t}》 ({idx_it}/{total_cnt})..."})
            existing_lp = str(raw_it.get("local_path") or raw_it.get("local_video_path") or "").strip()
            if existing_lp and Path(existing_lp).is_file():
                final_s = str(Path(existing_lp).resolve())
                if vid_id:
                    dl_map[vid_id] = final_s
                downloaded_records.append(
                    {"id": vid_id, "local_path": final_s, "path": final_s, "url": str(raw_it.get("video_url") or "")}
                )
                continue

            u_str = str(raw_it.get("video_url") or raw_it.get("share_url") or raw_it.get("url") or "").strip()
            dec_k = str(raw_it.get("decode_key") or "").strip()
            if not u_str.startswith(("http://", "https://")):
                continue
            try:
                dl_res = self.uncut_fission.parse_and_download_links(raw_text=u_str, decode_key=dec_k)
                added_arr = dl_res.get("added_items") or dl_res.get("materials") or []
                src_fp = Path(str(added_arr[0].get("path") or "")) if added_arr else None
                if src_fp and src_fp.is_file():
                    shop_s = (
                        re.sub(
                            r'[\\/:*?"<>|\r\n\t]+',
                            "_",
                            str(raw_it.get("shop_name") or raw_it.get("target_name") or "同行"),
                        ).strip(" ._")[:16]
                        or "同行"
                    )
                    tit_s = (
                        re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(raw_it.get("title") or f"视频{idx_it:02d}")).strip(" ._")[:36]
                        or f"视频{idx_it:02d}"
                    )
                    dst_fp = peer_dl_dir / f"{shop_s}_{tit_s}{src_fp.suffix or '.mp4'}"
                    seq_n = 2
                    while dst_fp.exists() and dst_fp.resolve() != src_fp.resolve():
                        dst_fp = peer_dl_dir / f"{shop_s}_{tit_s}_{seq_n}{src_fp.suffix or '.mp4'}"
                        seq_n += 1
                    if dst_fp.resolve() != src_fp.resolve():
                        shutil.copy2(src_fp, dst_fp)
                    final_s = str(dst_fp.resolve())
                    if vid_id:
                        dl_map[vid_id] = final_s
                    downloaded_records.append({"id": vid_id, "local_path": final_s, "path": final_s, "url": u_str})
                else:
                    failed_list.append({"id": vid_id, "url": u_str, "error": "未能解析到无水印视频流"})
            except Exception as exc:
                failed_list.append({"id": vid_id, "url": u_str, "error": str(exc)})

        st_after = self.shop_monitor.record_peer_video_downloads(dl_map)
        if callable(on_progress):
            on_progress({"progress": 100, "phase": f"已完成 {len(downloaded_records)} 条同行视频无水印拉取"})
        return {
            "ok": len(downloaded_records) > 0 or len(failed_list) == 0,
            "output_dir": str(peer_dl_dir),
            "downloaded": downloaded_records,
            "failed": failed_list,
            **self._format_monitor_state(st_after),
        }

    def ensure_web_playable_video(
        self,
        video_path: str,
        *,
        max_duration_sec: float = 180.0,
        poster_only: bool = False,
    ) -> dict[str, Any]:
        """Generate a cached royalty-free VP8 `.webm` + `.jpg` poster thumbnail so LGPL QtWebEngine `<video>` always displays & plays."""
        import hashlib
        from .media_engine import extract_thumbnail, probe_media, run_ffmpeg

        raw = str(video_path or "").strip()
        if not raw or not Path(raw).is_file():
            raise ValueError(f"未找到视频文件：{raw}")
        src = Path(raw).resolve()
        info = probe_media(src)
        dur = max(0.1, float(info.get("duration") or 0.0))
        has_audio = bool(info.get("has_audio"))
        st = src.stat()
        cap_tag = f"|cap{int(max_duration_sec)}" if (max_duration_sec > 0 and dur > max_duration_sec + 5.0) else ""
        fp = hashlib.sha1(f"{src}|{st.st_size}|{st.st_mtime_ns}{cap_tag}".encode("utf-8", errors="ignore")).hexdigest()[:14]
        cache_dir = (self.store.root / "web_preview_cache").resolve()
        cache_dir.mkdir(parents=True, exist_ok=True)
        cover_jpg = cache_dir / f"poster_{fp}.jpg"
        preview_webm = cache_dir / f"preview_{fp}.webm"

        if not cover_jpg.is_file() or cover_jpg.stat().st_size < 256:
            extract_thumbnail(src, cover_jpg, at_sec=min(0.45, max(0.0, dur * 0.12)))

        if (not poster_only) and (not preview_webm.is_file() or preview_webm.stat().st_size < 512):
            tmp_webm = cache_dir / f".tmp_{fp}_{uuid.uuid4().hex[:6]}.webm"
            ff_args = [
                "-y",
                "-i", str(src),
            ]
            if max_duration_sec > 0 and dur > max_duration_sec + 2.0:
                ff_args.extend(["-t", f"{max_duration_sec:.1f}"])
            ff_args.extend([
                "-map", "0:v:0",
                "-vf", "scale='min(432,iw)':-2",
                "-r", "20",
                "-c:v", "libvpx",
                "-threads", "8",
                "-row-mt", "1",
                "-b:v", "720k",
                "-crf", "32",
                "-deadline", "realtime",
                "-cpu-used", "12",
            ])
            if has_audio:
                ff_args.extend(["-map", "0:a:0?", "-c:a", "libvorbis", "-q:a", "2"])
            else:
                ff_args.append("-an")
            ff_args.append(str(tmp_webm))
            try:
                run_ffmpeg(ff_args)
                if tmp_webm.is_file() and tmp_webm.stat().st_size > 0:
                    os.replace(str(tmp_webm), str(preview_webm))
            finally:
                tmp_webm.unlink(missing_ok=True)

        has_webm = preview_webm.is_file() and preview_webm.stat().st_size >= 512
        playable = str(preview_webm) if has_webm else ("" if poster_only else str(src))
        cover_s = str(cover_jpg) if cover_jpg.is_file() else ""
        playable_uri = Path(playable).resolve().as_uri() if (playable and Path(playable).is_file()) else ""
        cover_uri = Path(cover_s).resolve().as_uri() if cover_s and Path(cover_s).is_file() else ""
        return {
            "ok": True,
            "video_path": str(src),
            "local_video_path": str(src),
            "local_path": str(src),
            "duration": round(dur, 2),
            "width": int(info.get("width") or 0),
            "height": int(info.get("height") or 0),
            "playable_path": playable,
            "preview_video_path": playable,
            "preview_url": playable_uri,
            "webm_ready": has_webm,
            "webm_path": str(preview_webm) if has_webm else "",
            "cover_path": cover_s,
            "cover_url": cover_uri,
            "poster_path": cover_s,
            "duration_sec": round(dur, 2),
            "width": int(info.get("width") or 0),
            "height": int(info.get("height") or 0),
        }

    def _save_base64_mask(self, data_url_or_b64: str) -> str:
        import base64 as _b64

        raw = str(data_url_or_b64 or "").strip()
        if not raw:
            raise ValueError("未收到有效的遮罩图像数据")
        if Path(raw).is_file():
            return str(Path(raw).resolve())
        if "," in raw and raw.startswith("data:"):
            raw = raw.split(",", 1)[1]
        data = _b64.b64decode(raw)
        mdir = self.store.root / "clone_v2_masks"
        mdir.mkdir(parents=True, exist_ok=True)
        out_p = mdir / f"mask_{uuid.uuid4().hex[:10]}.png"
        out_p.write_bytes(data)
        return str(out_p.resolve())

    def _broadcast(self, event_type: str, data: Any) -> None:
        try:
            self.emit_event({"type": event_type, "data": data, "ts": now_iso()})
        except Exception:
            pass

    def get_settings(self, task_id: str = "") -> dict[str, Any]:
        t = self.tasks.get_task(task_id) if task_id else None
        active = t or self.tasks.get_active_task()
        return copy.deepcopy(active["settings"])

    def save_settings(self, patch: dict[str, Any], *, task_id: str = "") -> dict[str, Any]:
        updated_task = self.tasks.update_task(task_id, settings_patch=patch or {})
        return copy.deepcopy(updated_task["settings"])

    def generate_ai_title_variants(self, product_id: str = "", count: int = 8) -> dict[str, Any]:
        """Generate 6–12 anti-duplication 2/3-line e-commerce top title variants tailored to the active product."""
        prod = self.products.get_product(product_id) if product_id else self.products.get_active_product()
        if not prod:
            prod = self.products.get_active_product()
        pname = str(prod.get("name") or "高性价比好物").split("·")[-1].strip()[:10]
        pts = list(prod.get("selling_points") or ["核心升级结构", "实测耐用顺手", "高密精选材质"])
        pain = str(prod.get("pain_points") or "日常使用踩坑").split("，")[0][:10]
        cta = str(prod.get("cta_offer") or "左下角趁活动入手")[:10]
        p1 = pts[0][:11] if pts else "细节拉满"
        p2 = pts[1][:11] if len(pts) > 1 else "耐造好打理"
        p3 = pts[2][:11] if len(pts) > 2 else "口碑回购款"

        variants: list[list[str]] = [
            [f"遇到{pain}别硬扛！", f"试试这款{pname}", p1],
            [f"为什么内行都换了它？", f"{pname}实测真香", f"{p1} · {p2}"],
            [f"别再盲买普通款交学费", f"升级款{pname}", cta],
            [f"自用实测不踩雷！", p1, f"{pname}闭眼冲"],
            [f"后悔没早点发现！", f"{pname}太懂痛点了", p2],
            [f"放大看真实做工细节", f"{p1}+{p3}", "高性价比刚需款"],
            [f"天天高频用也不掉链子", f"认准这款{pname}", cta],
            [f"普通款VS升级款实测", p1, f"一用就回不去"],
        ]
        n_req = max(3, min(16, int(count or 8)))
        # Optional LLM enrichment if text model configured
        try:
            if self.model_hub is not None and hasattr(self.model_hub, "chat_complete"):
                sys_p = "你是电商短视频花字标题策划。请输出JSON二维数组，每项含3行短标题（每行<=11字，严禁极限违禁词）。"
                usr_p = f"商品：{pname}；卖点：{pts[:3]}；痛点：{pain}；生成{n_req}组。"
                raw = self.model_hub.chat_complete(usr_p, system=sys_p, temperature=0.7)
                import json as _json
                s = str(raw or "")
                i, j = s.find("["), s.rfind("]")
                if 0 <= i < j:
                    arr = _json.loads(s[i : j + 1])
                    if isinstance(arr, list) and arr:
                        parsed_v = []
                        for row in arr:
                            if isinstance(row, list) and row:
                                lns = [auto_sanitize_script(str(x).strip())[0][:12] for x in row[:3]]
                                while len(lns) < 3:
                                    lns.append("")
                                parsed_v.append(lns)
                        if parsed_v:
                            variants = parsed_v + variants
        except Exception:
            pass

        deduped: list[list[str]] = []
        seen: set[str] = set()
        for v in variants:
            key = "|".join(v)
            if key not in seen:
                seen.add(key)
                deduped.append(v)
            if len(deduped) >= n_req:
                break
        return {"ok": True, "product_id": prod["id"], "variants": deduped, "count": len(deduped)}

    def check_license_gate(self) -> None:
        return None

    def list_builtin_bgm(self) -> list[dict[str, str]]:
        mdir = ASSETS / "music"
        mdir.mkdir(parents=True, exist_ok=True)
        try:
            from .sfx_engine import ensure_groove_bgm_track
            ensure_groove_bgm_track()
        except Exception:
            pass
        out = []
        for f in sorted(mdir.iterdir()):
            if f.is_file() and f.suffix.lower() in (".mp3", ".wav", ".m4a"):
                out.append({"name": f.name, "path": str(f)})
        return out

    # ==================== Async Job Runner ====================
    def start_job(self, kind: str, title: str, fn: Callable[[Callable[[dict[str, Any]], None]], Any]) -> dict[str, Any]:
        jid = f"job_{uuid.uuid4().hex[:10]}"
        job_rec: dict[str, Any] = {
            "id": jid,
            "job_id": jid,
            "kind": kind,
            "title": title,
            "status": "running",
            "progress": 2,
            "phase": "任务初始化中…",
            "result": None,
            "error": "",
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        with self._lock:
            self._jobs[jid] = job_rec
        self._broadcast("job_updated", copy.deepcopy(job_rec))

        def _update(patch: Any, msg: str = "", done: int | None = None, total: int | None = None) -> None:
            if jid in self._cancel_flags:
                raise RuntimeError("任务已由用户手动取消")
            if isinstance(patch, dict):
                norm_patch = dict(patch)
                if "percent" in norm_patch and "progress" not in norm_patch:
                    norm_patch["progress"] = norm_patch["percent"]
                elif "progress" in norm_patch and "percent" not in norm_patch:
                    norm_patch["percent"] = norm_patch["progress"]
            else:
                pct_val = max(0, min(100, int(round(float(patch or 0)))))
                norm_patch = {"progress": pct_val, "percent": pct_val}
                if msg:
                    norm_patch["phase"] = str(msg)
                if done is not None:
                    norm_patch["done"] = int(done)
                if total is not None:
                    norm_patch["total"] = int(total)
            with self._lock:
                rec = self._jobs.get(jid)
                if not rec:
                    return
                rec.update(norm_patch)
                rec["updated_at"] = now_iso()
                snap = copy.deepcopy(rec)
            self._broadcast("job_updated", snap)

        def _worker() -> None:
            try:
                res = fn(_update)
                with self._lock:
                    rec = self._jobs[jid]
                    rec["status"] = "completed"
                    rec["progress"] = 100
                    rec["phase"] = "已完成"
                    rec["result"] = res
                    rec["updated_at"] = now_iso()
                    snap = copy.deepcopy(rec)
                self._broadcast("job_updated", snap)
            except Exception as exc:
                with self._lock:
                    rec = self._jobs[jid]
                    rec["status"] = "cancelled" if jid in self._cancel_flags else "failed"
                    rec["error"] = str(exc)
                    rec["phase"] = f"失败：{exc}"
                    rec["updated_at"] = now_iso()
                    snap = copy.deepcopy(rec)
                self._broadcast("job_updated", snap)

        self._job_pool.submit(_worker)
        return copy.deepcopy(job_rec)

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id not in self._jobs:
                raise ValueError(f"未找到任务：{job_id}")
            return copy.deepcopy(self._jobs[job_id])

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(v) for v in sorted(self._jobs.values(), key=lambda x: x["created_at"], reverse=True)[:30]]

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            self._cancel_flags.add(job_id)
            if job_id in self._jobs and self._jobs[job_id]["status"] == "running":
                self._jobs[job_id]["status"] = "cancelled"
                self._jobs[job_id]["phase"] = "正在取消…"
            return copy.deepcopy(self._jobs.get(job_id) or {"id": job_id, "status": "cancelled"})

    # ==================== MCP Session Tracking (24h Idle Auto-Reap) ====================
    def touch_mcp_session(self, session_id: str, client_name: str = "agent") -> dict[str, Any]:
        now = time.time()
        with self._lock:
            # Reap sessions idle > 24 hours
            expired = [sid for sid, meta in self._mcp_clients.items() if now - float(meta.get("last_seen", 0)) > 24 * 3600]
            for sid in expired:
                self._mcp_clients.pop(sid, None)
            if session_id:
                self._mcp_clients[session_id] = {
                    "session_id": session_id,
                    "client_name": client_name,
                    "last_seen": now,
                    "updated_at": now_iso(),
                }
            return self.mcp_info()

    def mcp_info(self) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            expired = [sid for sid, meta in self._mcp_clients.items() if now - float(meta.get("last_seen", 0)) > 24 * 3600]
            for sid in expired:
                self._mcp_clients.pop(sid, None)
            clients = list(self._mcp_clients.values())
        py_exe = ROOT / ".venv" / "Scripts" / "python.exe"
        if not py_exe.is_file():
            py_exe = Path(sys.executable or "python")
        server_py = ROOT / "mcp_server.py"
        active_port = int(getattr(self, "live_mcp_port", 0) or MCP_PORT)
        http_url = f"http://{MCP_HOST}:{active_port}/mcp"
        return {
            "ok": True,
            "running": True,
            "host": MCP_HOST,
            "http_url": http_url,
            "port": active_port,
            "active_sessions": len(clients),
            "clients": clients,
            "codex_register_cmd": f'codex mcp add guashop -- "{py_exe}" "{server_py}"',
            "onboarding_prompt": (
                f"请连接瓜瓜带货大师全局 MCP（HTTP：{http_url}，或 stdio：\"{py_exe}\" \"{server_py}\"），"
                "先调用 guashop_status 查看当前选定带货商品与 6 槽位素材库状态；全模块权限已 100% 开放。"
            ),
        }

    # ==================== Unified RPC Entry ====================
    _GATED_METHODS = {
        "clone_analyze", "clone_generate_scripts", "clone_prepare_storyboards",
        "clone_redraw_storyboard", "clone_confirm_produce", "clone_rescue_audio", "clone_recompose",
        "clone_v2_parse_link", "clone_v2_build_shots", "clone_v2_redraw_shot", "clone_v2_produce",
        "clone_v2_generate_grid_compare", "clone_v2_redraw_grid_cell", "clone_v2_undo_grid_cell",
        "clone_v2_batch_enqueue", "clone_v2_batch_build_compare", "clone_v2_batch_run",
        "radar_cdp_sniff", "radar_import_data", "radar_download_items", "radar_run_uncut",
        "fission_copy", "prepare_narration", "render_preview", "produce_remix",
        "produce_illustration", "produce_video_story", "story_generate_3x3_grid", "story_redraw_3x3_grid",
        "task_recompose_output", "export_draft",
        "voice_clone_create", "voice_audition", "product_parse_detail_image", "product_purify_images",
        "product_ingest_videos", "generate_covers_and_hashtags",
        "auto_clip_slice", "auto_clip_run_shuffle", "auto_clip_generate_script", "auto_clip_sync_shots",
    }

    def dispatch_rpc(self, method: str, args: dict[str, Any] | None = None) -> Any:
        a = dict(args or {})
        m = str(method or "").strip()

        if m in self._GATED_METHODS:
            self.check_license_gate()

        # 1. Bootstrap, Tasks, Fonts & Settings
        if m == "bootstrap":
            from .clone_studio import PERSONA_PRESETS, SCENE_PRESETS
            prods_state = self.products.list_products()
            tasks_state = self.tasks.list_tasks()
            active_task = tasks_state["active_task"]
            return {
                "app": {"id": APP_ID, "name": APP_NAME, "version": APP_VERSION, "credit": APP_CREDIT, "edition": "open_source"},
                "settings": active_task["settings"],
                "active_task": active_task,
                "tasks_state": tasks_state,
                "products_state": prods_state,
                "fonts_state": self.fonts.list_fonts(),
                "voices_state": self.voice_hub.list_voices_and_providers(),
                "models_state": self.model_hub.list_profiles(),
                "doubao_pool_state": self.model_hub.get_doubao_pool_status(refresh_remote=False),
                "license_state": self.license.get_status(),
                "mcp_state": self.mcp_info(),
                "bgm_list": self.list_builtin_bgm(),
                "presets": {
                    "subtitles": SUBTITLE_PRESETS,
                    "titles": TITLE_STYLE_PRESETS,
                    "aspects": ASPECTS,
                    "slots": [{"id": s[0], "label": s[1], "default_weight": round(s[2] * 100)} for s in SIX_SLOTS],
                    "personas": list(PERSONA_PRESETS.values()),
                    "scenes": list(SCENE_PRESETS.values()),
                },
                "jobs": self.list_jobs(),
            }
        if m == "save_settings":
            patch_data = a.get("settings") if isinstance(a.get("settings"), dict) else {k: v for k, v in a.items() if k != "task_id"}
            updated_task = self.tasks.update_task(
                str(a.get("task_id") or ""),
                settings_patch=patch_data,
                clone_state_patch=a.get("clone_state") if isinstance(a.get("clone_state"), dict) else None,
            )
            return {"ok": True, "settings": updated_task["settings"], "active_task": updated_task, "tasks_state": self.tasks.list_tasks()}

        # 1b. Task Management (Per-Product & Multi-Cloned Tasks)
        if m == "task_list":
            return self.tasks.list_tasks(product_id=str(a.get("product_id") or ""))
        if m == "task_create":
            rec = self.tasks.create_task(
                product_id=str(a.get("product_id") or ""),
                name=str(a.get("name") or ""),
                active_mode=str(a.get("active_mode") or "remix"),
                settings=a.get("settings") if isinstance(a.get("settings"), dict) else None,
                activate=bool(a.get("activate", True)),
            )
            return {
                "ok": True,
                "task": rec,
                "active_task": self.tasks.get_active_task(),
                "tasks_state": self.tasks.list_tasks(),
                "products_state": self.products.list_products(),
            }
        if m == "task_clone":
            rec = self.tasks.clone_task(
                str(a.get("task_id") or ""),
                new_name=str(a.get("name") or a.get("new_name") or ""),
                target_product_id=str(a.get("product_id") or a.get("target_product_id") or ""),
                active_mode=str(a.get("active_mode") or ""),
                activate=bool(a.get("activate", True)),
            )
            return {
                "ok": True,
                "task": rec,
                "active_task": self.tasks.get_active_task(),
                "tasks_state": self.tasks.list_tasks(),
                "products_state": self.products.list_products(),
            }
        if m == "task_select":
            rec = self.tasks.select_task(str(a.get("task_id") or ""))
            return {
                "ok": True,
                "task": rec,
                "active_task": rec,
                "settings": rec["settings"],
                "tasks_state": self.tasks.list_tasks(),
                "products_state": self.products.list_products(),
            }
        if m == "task_update":
            rec = self.tasks.update_task(
                str(a.get("task_id") or ""),
                name=a.get("name"),
                product_id=a.get("product_id"),
                settings_patch=a.get("settings") if isinstance(a.get("settings"), dict) else None,
                clone_state_patch=a.get("clone_state") if isinstance(a.get("clone_state"), dict) else None,
                last_outputs=a.get("last_outputs") if isinstance(a.get("last_outputs"), list) else None,
            )
            return {
                "ok": True,
                "task": rec,
                "active_task": self.tasks.get_active_task(),
                "tasks_state": self.tasks.list_tasks(),
                "products_state": self.products.list_products(),
            }
        if m == "task_delete":
            del_tid = str(a.get("task_id") or "")
            if del_tid:
                try:
                    self.remix_engine.purge_recompose_cache(del_tid)
                except Exception:
                    pass
            tstate = self.tasks.delete_task(del_tid)
            return {
                "ok": True,
                "active_task": tstate["active_task"],
                "settings": tstate["active_task"]["settings"],
                "tasks_state": tstate,
                "products_state": self.products.list_products(),
            }

        # 1c. Font Library RPCs (Bundled SIL Open-Source + Windows System + Custom Imported)
        if m == "fonts_list":
            return self.fonts.list_fonts()
        if m == "fonts_import":
            paths = list(a.get("paths") or a.get("font_paths") or [])
            return {"ok": True, "fonts_state": self.fonts.import_custom_fonts(paths)}

        # 2. License & System Environment Check RPCs (Always ungated so pre-login users can inspect & repair)
        if m == "license_status":
            return self.license.get_status(refresh=bool(a.get("refresh", False)), refresh_notices=bool(a.get("refresh_notices", False)))
        if m in ("license_login", "license_activate"):
            return self.license.login(str(a.get("card_key") or a.get("cardKey") or ""))
        if m == "license_renew":
            return self.license.renew(str(a.get("card_key") or a.get("cardKey") or ""))
        if m in ("license_logout_local", "license_logout"):
            return self.license.logout_local()
        if m in ("license_ack_announcement", "ack_announcement"):
            return self.license.ack_announcement(
                a.get("revision", ""),
                str(a.get("id") or a.get("notice_id") or ""),
            )
        if m == "system_env_check":
            from .system_diagnostics import run_system_check
            return run_system_check(str(a.get("install_root") or ""))
        if m == "system_env_install_start":
            from .system_diagnostics import start_env_install_task
            return start_env_install_task(
                target=str(a.get("target") or "qwen3_full"),
                channel=str(a.get("channel") or "auto"),
                install_root=str(a.get("install_root") or ""),
            )
        if m == "system_env_install_status":
            from .system_diagnostics import get_env_install_status
            return get_env_install_status()
        if m == "system_env_install_cancel":
            from .system_diagnostics import cancel_env_install_task
            return cancel_env_install_task()

        # 3. Product Shelf & 6-Slot Shot Library (Isolated across products, shared across tasks of same product)
        if m == "product_list":
            return self.products.list_products()
        if m == "product_create":
            ref_imgs = list(a.get("ref_images") or a.get("image_paths") or a.get("paths") or [])
            create_name = str(a["name"]).strip() if ("name" in a and a.get("name") is not None) else "新款带货商品"
            prod = self.products.create_product(
                name=create_name,
                selling_points=a.get("selling_points") or "",
                target_audience=str(a.get("target_audience") or ""),
                pain_points=str(a.get("pain_points") or ""),
                cta_offer=str(a.get("cta_offer") or "点左下角小黄车趁活动入手"),
                brand_hotwords=str(a.get("brand_hotwords") or ""),
                ref_images=ref_imgs,
            )
            task = self.tasks.ensure_task_for_product(prod["id"], activate=True)
            return {
                "ok": True,
                "product": prod,
                "products_state": self.products.list_products(),
                "active_task": task,
                "settings": task["settings"],
                "tasks_state": self.tasks.list_tasks(),
            }
        if m == "product_create_from_image":
            img_p = str(a.get("image_path") or (a.get("image_paths") or a.get("paths") or [""])[0] or "")
            prod = self.products.create_product_from_hero_image(
                img_p,
                name=str(a.get("name") or ""),
                parse_ocr=bool(a.get("parse_ocr", False)),
            )
            extra = list((a.get("image_paths") or a.get("paths") or [])[1:])
            if extra:
                prod = self.products.add_reference_images(prod["id"], extra, role="product")
            task = self.tasks.ensure_task_for_product(prod["id"], activate=True)
            return {
                "ok": True,
                "product": prod,
                "products_state": self.products.list_products(),
                "active_task": task,
                "settings": task["settings"],
                "tasks_state": self.tasks.list_tasks(),
            }
        if m == "product_select":
            prod = self.products.set_active_product(str(a.get("product_id") or ""))
            task = self.tasks.ensure_task_for_product(prod["id"], activate=True)
            return {
                "ok": True,
                "product": prod,
                "products_state": self.products.list_products(),
                "active_task": task,
                "settings": task["settings"],
                "tasks_state": self.tasks.list_tasks(),
            }
        if m == "product_update":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            patch_payload = a.get("patch") if isinstance(a.get("patch"), dict) else a
            prod = self.products.update_product(pid, patch_payload)
            return {
                "ok": True,
                "product": prod,
                "products_state": self.products.list_products(),
                "tasks_state": self.tasks.list_tasks(),
            }
        if m == "product_delete":
            del_pid = str(a.get("product_id") or "")
            pstate = self.products.delete_product(del_pid)
            fb_pid = str(pstate.get("active_product_id") or "")
            self.tasks.reassign_or_clean_deleted_product(del_pid, fb_pid)
            tstate = self.tasks.list_tasks()
            return {
                "ok": True,
                "products_state": pstate,
                "active_task": tstate["active_task"],
                "settings": tstate["active_task"]["settings"],
                "tasks_state": tstate,
            }
        if m == "product_add_images":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            img_paths = list(a.get("paths") or a.get("image_paths") or ([a["image_path"]] if a.get("image_path") else []))
            prod = self.products.add_reference_images(
                pid,
                img_paths,
                role=str(a.get("role") or "product"),
                angle_label=str(a.get("label") or ""),
                img_role=str(a.get("img_role") or ""),
            )
            return {"ok": True, "product": prod, "products_state": self.products.list_products()}
        if m in ("product_ai_extract_details", "clone_v2_extract_product_details"):
            pid_det = str(a.get("product_id") or self.products.get_active_product()["id"])
            det_res = self.clone_v2.ai_extract_product_details(
                product_id=pid_det,
                vision_profile_id=str(a.get("vision_profile_id") or ""),
                rewrite_profile_id=str(a.get("rewrite_profile_id") or a.get("profile_id") or ""),
                preserve_user_name=bool(a.get("preserve_user_name", False)),
            )
            det_res["products_state"] = self.products.list_products()
            return det_res
        if m in ("product_import_folder", "product_add_image_folder"):
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            res_fld = self.products.import_images_from_folder(
                pid,
                str(a.get("folder_path") or a.get("path") or ""),
                create_new_product=bool(a.get("create_new_product", a.get("create_new", False))),
            )
            if res_fld.get("created_new"):
                task = self.tasks.ensure_task_for_product(res_fld["product"]["id"], activate=True)
                res_fld["active_task"] = task
                res_fld["settings"] = task["settings"]
                res_fld["tasks_state"] = self.tasks.list_tasks()
            res_fld["products_state"] = self.products.list_products()
            return res_fld
        if m == "product_set_image_tag":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.set_image_tag(
                pid,
                str(a.get("image_id") or ""),
                tag_role=str(a.get("tag_role") or a.get("img_role") or "feature"),
                custom_label=str(a.get("label") or ""),
            )
            return {"ok": True, "product": prod, "products_state": self.products.list_products()}
        if m == "product_open_image_folder":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.get_product(pid) or self.products.get_active_product()
            src_fld = str((prod or {}).get("source_image_folder") or "").strip()
            target_dir = Path(src_fld) if (src_fld and Path(src_fld).is_dir()) else (self.products.product_dir(prod["id"]) / "refs")
            target_dir.mkdir(parents=True, exist_ok=True)
            return {"ok": True, "folder_path": str(target_dir.resolve())}
        if m == "product_set_hero_image":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.set_hero_image(
                pid,
                image_id=str(a.get("image_id") or ""),
                image_path=str(a.get("image_path") or ""),
            )
            return {"ok": True, "product": prod, "products_state": self.products.list_products()}
        if m == "product_update_image_label":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.update_image_label(
                pid,
                str(a.get("image_id") or ""),
                str(a.get("label") or ""),
                role=str(a.get("role") or "product"),
            )
            return {"ok": True, "product": prod, "products_state": self.products.list_products()}
        if m == "product_remove_image":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.remove_reference_image(
                pid,
                str(a.get("image_id") or ""),
                role=str(a.get("role") or "product"),
                clear_metadata_when_empty=bool(a.get("clear_metadata_when_empty", True)),
                preserve_name=bool(a.get("preserve_name", False)),
            )
            return {"ok": True, "product": prod, "products_state": self.products.list_products()}
        if m == "product_purify_images":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            res_pur = self.products.purify_product_images(pid)
            return res_pur | {"products_state": self.products.list_products()}
        if m == "check_shot_pool":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            return self.remix_engine.check_shot_pool_readiness(pid)
        if m == "product_parse_detail_image":
            parsed = self.products.parse_detail_page_image(
                str(a.get("image_path") or ""),
                image_base64=str(a.get("image_base64") or ""),
                filename=str(a.get("filename") or "clipboard.png"),
            )
            resolved_img = str(parsed.get("image_path") or a.get("image_path") or "")
            if a.get("auto_create"):
                prod = self.products.create_product(
                    name=parsed["name"],
                    selling_points=parsed["selling_points"],
                    ref_images=[resolved_img] if resolved_img else [],
                )
                task = self.tasks.ensure_task_for_product(prod["id"], activate=True)
                parsed["product"] = prod
                parsed["products_state"] = self.products.list_products()
                parsed["active_task"] = task
                parsed["tasks_state"] = self.tasks.list_tasks()
            elif a.get("attach_to_product_id") and resolved_img:
                prod = self.products.add_reference_images(
                    str(a["attach_to_product_id"]),
                    [resolved_img],
                    role="product",
                    angle_label="详情截图",
                )
                parsed["product"] = prod
                parsed["products_state"] = self.products.list_products()
            return parsed
        if m == "product_ingest_videos":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            paths = list(a.get("paths") or a.get("video_paths") or [])
            if a.get("async_job"):
                return self.start_job("ingest_videos", "拆镜导入实拍素材", lambda upd: self.remix_engine.ingest_external_videos_to_library(pid, paths))
            res = self.remix_engine.ingest_external_videos_to_library(pid, paths)
            return res | {"product": self.products.get_product(pid), "products_state": self.products.list_products()}
        if m == "product_update_shot":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.update_shot(pid, str(a.get("shot_id") or ""), slot=a.get("slot"), description=a.get("description"), keywords=a.get("keywords"))
            return {"ok": True, "product": prod, "products_state": self.products.list_products()}
        if m == "product_delete_shot":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.delete_shot(pid, str(a.get("shot_id") or ""))
            return {"ok": True, "product": prod, "products_state": self.products.list_products()}

        # 4. Compliance Radar
        if m == "compliance_scan":
            from .video_compliance_engine import get_compliance_lexicon

            lex_c = get_compliance_lexicon(self.store, include_homophones=True)
            custom_map = {w["term"]: w["replacement"] for w in (lex_c.get("custom_words") or []) if w.get("term")}
            return scan_compliance(str(a.get("text") or ""), custom_replacements=custom_map or None)

        # 5. Models & Balance
        if m == "models_list":
            return self.model_hub.list_profiles()
        if m == "models_save":
            prof_in = a.get("profile") if isinstance(a.get("profile"), dict) else a
            key_in = str(a.get("api_key") or prof_in.get("api_key") or "")
            saved = self.model_hub.save_profile(prof_in, api_key=key_in)
            full_state = self.model_hub.list_profiles()
            return {"ok": True, "profile": saved} | full_state
        if m == "models_delete":
            res_del = self.model_hub.delete_profile(str(a.get("profile_id") or a.get("id") or ""))
            full_state = self.model_hub.list_profiles()
            return res_del | full_state
        if m == "models_test":
            return self.model_hub.test_model_profile(str(a.get("profile_id") or a.get("id") or ""))
        if m == "models_sync_peer":
            res_sync = self.model_hub.sync_keys_from_peer_guagua()
            full_state = self.model_hub.list_profiles()
            bal = {}
            try:
                if any(p.get("has_key") for p in full_state.get("video") or []):
                    bal = self.model_hub.check_wenew_balance()
            except Exception:
                bal = {}
            return res_sync | full_state | ({"balance_state": bal} if bal else {})
        if m == "check_balance":
            return self.model_hub.check_wenew_balance(str(a.get("profile_id") or ""))
        if m == "doubao_pool_status":
            return self.model_hub.get_doubao_pool_status(
                refresh_remote=bool(a.get("refresh", True)),
                include_accounts=bool(a.get("include_accounts", True)),
            )
        if m == "doubao_pool_save":
            return self.model_hub.save_doubao_pool_config(
                api_key=str(a.get("api_key") or ""),
                gateway=str(a.get("gateway") or ""),
                takeover_all=bool(a.get("takeover_all", True)),
                chat_model=str(a.get("chat_model") or "doubao-seed-2-1-lite-260915"),
                image_model=str(a.get("image_model") or "doubao-seedream-5-0-flash-260915"),
                video_model=str(a.get("video_model") or "doubao-seedance-2.0-fast"),
                verify_online=bool(a.get("verify_online", True)),
            )
        if m == "doubao_pool_disconnect":
            return self.model_hub.disconnect_doubao_pool(clear_key=bool(a.get("clear_key", False)))
        if m == "recover_paid_jobs":
            act = str(a.get("action") or "list").strip().lower()
            if act == "list":
                raw_jobs = self.store.read("paid-video-jobs", {})
                items = [
                    v for v in (raw_jobs.values() if isinstance(raw_jobs, dict) else [])
                    if isinstance(v, dict) and str(v.get("status") or "").lower() not in {"completed", "succeeded", "done", "cancelled"}
                ]
                return {"ok": True, "jobs": items, "recovered": []}
            if hasattr(self.model_hub, "recover_pending_video_jobs"):
                rec_list = self.model_hub.recover_pending_video_jobs()
                return {"ok": True, "recovered": rec_list, "jobs": rec_list, "message": f"已完成核查并恢复 {len(rec_list)} 条云端视频任务"}
            return {"ok": True, "recovered": [], "jobs": []}

        # 6. Voice & Zero-Shot Cloning
        if m == "voice_list":
            return self.voice_hub.list_voices_and_providers()
        if m == "voice_start_qwen":
            from .voice_hub import ensure_local_qwen_started
            return ensure_local_qwen_started()
        if m == "voice_clone_create":
            return self.voice_hub.create_cloned_voice(
                name=str(a.get("name") or "自定义克隆带货音色"),
                sample_audio_path=str(a.get("sample_audio_path") or a.get("audio_path") or ""),
                prompt_text=str(a.get("prompt_text") or ""),
            )
        if m == "voice_clone_delete":
            return self.voice_hub.delete_cloned_voice(str(a.get("voice_id") or ""))
        if m == "voice_audition":
            st = self.get_settings()
            aud_dir = DATA / "auditions"
            aud_dir.mkdir(parents=True, exist_ok=True)
            out_wav = aud_dir / f"audition_{uuid.uuid4().hex[:8]}.wav"
            sample_txt = str(a.get("text") or "这款好物亲测巨顺手，点击左下角小黄车趁活动赶紧带两件回家！")
            syn = self.voice_hub.synthesize(
                sample_txt,
                out_wav,
                provider=str(a.get("provider") or st.get("speech_provider") or "auto_qwen_or_edge"),
                voice_id=str(a.get("voice_id") or st.get("voice_id") or ""),
                rate_pct=int(a.get("rate_pct", st.get("tts_rate_pct", 15))),
                trim_breath_pauses=bool(a.get("trim_breath_pauses", st.get("trim_breath_pauses", True))),
            )
            return syn | {"audio_url": out_wav.resolve().as_uri()}
        if m == "prepare_narration":
            st = self.save_settings(a.get("settings") or {})
            txt = str(a.get("text") or st.get("narration_text") or "").strip()
            if not txt:
                raise ValueError("请先填写或生成后段旁白文案")
            safe_txt, hits = auto_sanitize_script(txt)
            prep_dir = DATA / "prepared-audio"
            prep_dir.mkdir(parents=True, exist_ok=True)
            out_wav = prep_dir / f"narration_{uuid.uuid4().hex[:8]}.wav"
            syn = self.voice_hub.synthesize(
                safe_txt,
                out_wav,
                provider=st["speech_provider"],
                voice_id=st["voice_id"],
                rate_pct=int(st["tts_rate_pct"]),
                trim_breath_pauses=bool(st["trim_breath_pauses"]),
                max_pause_ms=int(st["max_pause_ms"]),
            )
            cues = self.voice_hub.align_subtitles(
                out_wav,
                safe_txt,
                model_name=st["asr_model"],
                hotwords=st["hotwords"],
                max_chars=int(st["subtitle_max_chars"]),
            )
            return {
                "ok": True,
                "audio_path": str(out_wav),
                "audio_url": out_wav.resolve().as_uri(),
                "duration": syn.get("duration", cues[-1]["end"] if cues else 0.0),
                "captions": cues,
                "sanitized_text": safe_txt,
                "compliance_hits": hits,
            }

        # 7. Clone Studio & Direct Script Studio
        if m == "clone_analyze":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            return self.clone_studio.analyze_reference_video(str(a.get("video_path") or ""), pid)
        if m == "clone_generate_scripts":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st_clone = self.get_settings()["clone"] | a
            return self.clone_studio.generate_scripts(
                product_id=pid,
                submode=str(st_clone.get("submode") or "video_clone"),
                breakdown=a.get("breakdown"),
                user_script=str(a.get("user_script") or ""),
                script_genre=str(st_clone.get("script_genre") or "seed_6step"),
                strength=str(st_clone.get("strength") or "high"),
                person_mode=str(st_clone.get("person_mode") or "keep"),
                person_prompt=str(st_clone.get("person_prompt") or ""),
                scene_mode=str(st_clone.get("scene_mode") or "keep"),
                scene_prompt=str(st_clone.get("scene_prompt") or ""),
                duration_mode=str(st_clone.get("duration_mode") or "follow"),
                custom_duration_sec=float(st_clone.get("custom_duration_sec") or 30.0),
                fission_count=int(st_clone.get("fission_count") or 1),
                script_fidelity=str(a.get("script_fidelity") or st_clone.get("script_fidelity") or "keep_1to1_aligned"),
                persona_preset=str(a.get("persona_preset") or st_clone.get("persona_preset") or ""),
                scene_preset=str(a.get("scene_preset") or st_clone.get("scene_preset") or ""),
            )
        if m == "clone_prepare_storyboards":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            cfg = {"product_id": pid, "settings": self.get_settings()} | a
            if a.get("async_job", True):
                return self.start_job("clone_storyboards", "生成 15 宫格叙事分镜图", lambda upd: self.clone_studio.prepare_storyboards(cfg))
            return self.clone_studio.prepare_storyboards(cfg)
        if m == "clone_redraw_storyboard":
            return self.clone_studio.redraw_storyboard(
                str(a.get("run_id") or ""),
                variant_idx=int(a.get("variant_idx") or 0),
                segment_idx=int(a.get("segment_idx") or 0),
                cell_index=int(a["cell_index"]) if a.get("cell_index") is not None else None,
                custom_instruction=str(a.get("custom_instruction") or ""),
            )
        if m == "clone_confirm_produce":
            rid = str(a.get("run_id") or "")
            if a.get("async_job", True):
                return self.start_job("clone_produce", "并发生成 H3 视频并合成带货成片", lambda upd: self.clone_studio.confirm_and_produce(rid, settings_override=a.get("settings")))
            return self.clone_studio.confirm_and_produce(rid, settings_override=a.get("settings"))
        if m == "clone_rescue_audio":
            return self.clone_studio.rescue_single_utterance_audio(
                str(a.get("run_id") or ""),
                int(a.get("segment_idx") or 0),
                float(a.get("start_sec") or 0.0),
                float(a.get("end_sec") or 1.5),
                str(a.get("correct_text") or ""),
            )
        if m == "clone_get_run":
            return self.clone_studio.get_run(str(a.get("run_id") or ""))
        if m == "clone_recompose":
            rid = str(a.get("run_id") or "")
            v_idx = int(a.get("variant_idx") or 0)
            st_ov = a.get("settings") if isinstance(a.get("settings"), dict) else None
            caps_ov = a.get("captions") if isinstance(a.get("captions"), list) else None
            if a.get("async_job", False):
                return self.start_job(
                    "clone_recompose",
                    "8秒极速重压更新成片包装",
                    lambda upd: self.clone_studio.recompose_from_cached_segments(rid, variant_idx=v_idx, settings_override=st_ov, edited_captions=caps_ov),
                )
            return self.clone_studio.recompose_from_cached_segments(rid, variant_idx=v_idx, settings_override=st_ov, edited_captions=caps_ov)
        if m == "clone_finalize_cleanup":
            return self.clone_studio.finalize_and_purge_run(str(a.get("run_id") or ""))

        # 7b. Clone Studio V2 (1:1 Reference Viral Cloner + Cross-Product Rewriter + Multi-Video Batch Queue)
        if m == "ensure_web_preview":
            return self.ensure_web_playable_video(
                str(a.get("video_path") or a.get("path") or ""),
                max_duration_sec=float(a.get("max_duration_sec") or 180.0),
                poster_only=bool(a.get("poster_only", False)),
            )
        if m == "clone_v2_parse_link":
            raw_in = str(
                a.get("local_path")
                or a.get("video_path")
                or a.get("url")
                or a.get("share_text")
                or a.get("raw")
                or ""
            ).strip()
            parsed_res = self.clone_v2.parse_share_link(
                raw_in,
                download=bool(a.get("download", True)),
                save_dir=a.get("save_dir"),
            )
            vp_parsed = str(parsed_res.get("video_path") or "").strip()
            if vp_parsed and Path(vp_parsed).is_file():
                try:
                    prev_meta = self.ensure_web_playable_video(vp_parsed, poster_only=True)
                    if prev_meta.get("webm_ready") and prev_meta.get("preview_video_path"):
                        parsed_res["preview_video_path"] = prev_meta["preview_video_path"]
                    if not parsed_res.get("cover_path") and prev_meta.get("cover_path"):
                        parsed_res["cover_path"] = prev_meta["cover_path"]
                    if prev_meta.get("duration") and not parsed_res.get("duration"):
                        parsed_res["duration"] = prev_meta["duration"]
                except Exception:
                    pass
            return parsed_res
        if m == "clone_v2_save_mask":
            mask_p = self._save_base64_mask(str(a.get("data_url") or a.get("image_base64") or ""))
            return {"ok": True, "mask_path": mask_p, "path": mask_p}
        if m == "clone_v2_trim_preview":
            vp_t = str(a.get("video_path") or a.get("ref_video_path") or "").strip()
            t_st = float(a.get("trim_start_sec") or 0.0)
            t_ed_raw = a.get("trim_end_sec")
            t_ed = float(t_ed_raw) if (t_ed_raw is not None and str(t_ed_raw).strip() != "" and float(t_ed_raw) > 0) else None
            t_res = self.clone_v2.prepare_trimmed_reference(vp_t, trim_start_sec=t_st, trim_end_sec=t_ed)
            try:
                prev_m = self.ensure_web_playable_video(str(t_res["video_path"]))
                t_res["preview_video_path"] = prev_m.get("preview_video_path") or t_res["video_path"]
            except Exception:
                t_res["preview_video_path"] = t_res["video_path"]
            return t_res
        if m == "clone_v2_build_shots":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            if a.get("rewrite_spoken_only") and a.get("run_id"):
                return self.clone_v2.update_shot_table(
                    str(a["run_id"]),
                    product_id=pid,
                    script_strategy=str(a.get("script_strategy") or "cross_product_rewrite"),
                    custom_script=str(a.get("custom_script") or ""),
                    mention_prompt=str(a.get("mention_prompt") or ""),
                    re_rewrite=True,
                )
            assets = a.get("assets") if isinstance(a.get("assets"), dict) else {}
            person_cfg = assets.get("person") if isinstance(assets.get("person"), dict) else {}
            prod_cfg = assets.get("product") if isinstance(assets.get("product"), dict) else {}
            scene_cfg = assets.get("scene") if isinstance(assets.get("scene"), dict) else {}

            vp = str(a.get("video_path") or a.get("ref_video_path") or a.get("share_url") or a.get("url") or "").strip()
            person_img = str(a.get("person_image") or (person_cfg.get("image_path") if person_cfg.get("enabled", True) else "") or "")
            prod_enabled = bool(a.get("replace_product", prod_cfg.get("enabled", True) if isinstance(prod_cfg, dict) and "enabled" in prod_cfg else True))
            prod_imgs = list(a.get("product_images") or [])
            if not prod_imgs and prod_enabled and prod_cfg.get("image_path"):
                prod_obj_b = self.products.get_product(pid) or {}
                known_paths_b = {
                    str(Path(str(r.get("path") or r.get("clean_path") or "")).resolve())
                    for r in (prod_obj_b.get("ref_images") or [])
                    if isinstance(r, dict) and (r.get("path") or r.get("clean_path"))
                }
                cand_p_b = str(Path(str(prod_cfg["image_path"])).resolve()) if Path(str(prod_cfg["image_path"])).exists() else str(prod_cfg["image_path"])
                if cand_p_b not in known_paths_b:
                    prod_imgs = [str(prod_cfg["image_path"])]
            scene_img = str(a.get("scene_image") or (scene_cfg.get("image_path") if scene_cfg.get("enabled", True) else "") or "")
            raw_mask = str(a.get("mask_image") or a.get("mask_path") or prod_cfg.get("mask_path") or "").strip()
            mask_img = self._save_base64_mask(raw_mask) if raw_mask.startswith("data:") else raw_mask
            submode = str(a.get("clone_submode") or a.get("submode") or "object_swap")

            t_st_b = float(a.get("trim_start_sec") or 0.0)
            t_ed_b_raw = a.get("trim_end_sec")
            t_ed_b = float(t_ed_b_raw) if (t_ed_b_raw is not None and str(t_ed_b_raw).strip() != "" and float(t_ed_b_raw) > 0) else None

            # Sync inline product name & detail_summary edits (including explicit empty clears!) before building shots / generating comparison grid
            prod_patch_b: dict[str, Any] = {}
            if "product_name_override" in a and a.get("product_name_override") is not None:
                prod_patch_b["name"] = str(a.get("product_name_override") or "").strip()
            if "detail_summary_override" in a and a.get("detail_summary_override") is not None:
                ds_ov = str(a.get("detail_summary_override") or "").strip()
                prod_patch_b["detail_summary"] = ds_ov
                if not ds_ov:
                    prod_patch_b["selling_points"] = []
            if prod_patch_b and pid:
                try:
                    self.products.update_product(pid, prod_patch_b)
                except Exception:
                    pass

            gen_grid_cmp = bool(a.get("generate_grid_compare", False))
            use_ai_rd = bool(a.get("use_ai_redraw", False))
            img_eng_b = str(a.get("image_engine") or "auto")
            img_prof_b = str(a.get("image_profile_id") or "")

            # Instant 0ms pre-flight check of selected image engine BEFORE spawning background job
            from .providers import ModelHub as _RealModelHub

            if (gen_grid_cmp or use_ai_rd) and getattr(self.model_hub.generate_images_auto, "__func__", None) is _RealModelHub.generate_images_auto:
                pre_eng = self.model_hub.ensure_image_engine_ready(preferred=img_eng_b, profile_id=img_prof_b)
            else:
                pre_eng = {"profile_name": "AI 生图引擎"}

            def _do_build(_upd: Any = None) -> dict[str, Any]:
                mono_lock = threading.Lock()
                mono_state = {"pct": 0}

                def _mono_upd(payload: dict[str, Any]) -> None:
                    if not callable(_upd) or not isinstance(payload, dict):
                        return
                    out_p = dict(payload)
                    if "progress" in out_p and out_p["progress"] is not None:
                        with mono_lock:
                            cur_v = int(out_p["progress"])
                            if cur_v < mono_state["pct"]:
                                cur_v = mono_state["pct"]
                            else:
                                mono_state["pct"] = cur_v
                            out_p["progress"] = cur_v
                    _upd(out_p)

                _mono_upd({"progress": 10, "phase": f"正在多线程拆解原视频镜头与版式（已就绪生图引擎：{pre_eng.get('profile_name', '自动')}）…"})
                built_run = self.clone_v2.build_shot_table(
                    video_path=vp,
                    product_id=pid,
                    clone_submode=submode,
                    script_strategy=str(a.get("script_strategy") or "cross_product_rewrite"),
                    custom_script=str(a.get("custom_script") or ""),
                    person_image=person_img,
                    product_images=prod_imgs or None,
                    scene_image=scene_img,
                    mask_image=mask_img,
                    mention_prompt=str(a.get("mention_prompt") or ""),
                    generate_previews=bool(a.get("generate_previews", True)),
                    use_ai_redraw=use_ai_rd,
                    image_engine=img_eng_b,
                    image_profile_id=img_prof_b,
                    vision_profile_id=str(a.get("vision_profile_id") or ""),
                    rewrite_profile_id=str(a.get("rewrite_profile_id") or ""),
                    style_instruction=str(a.get("style_instruction") or ""),
                    persona_preset_id=str(a.get("persona_preset_id") or (person_cfg.get("preset_id") if isinstance(person_cfg, dict) else "") or "mom_warm"),
                    replace_product=prod_enabled,
                    trim_start_sec=t_st_b,
                    trim_end_sec=t_ed_b,
                    fast_visual_stage=bool(gen_grid_cmp and not a.get("produce_immediately", False)),
                    on_progress=_mono_upd,
                )
                if gen_grid_cmp:
                    built_run = self.clone_v2.generate_storyboard_comparison(
                        built_run["run_id"],
                        image_engine=img_eng_b,
                        image_profile_id=img_prof_b,
                        force_regenerate=True,
                        on_progress=_mono_upd,
                    )
                return built_run

            if a.get("async_job", False):
                lbl_job = "生成 1:1 左右复刻对比宫格图" if gen_grid_cmp else "拉片拆解分镜与跨品话术"
                return self.start_job("clone_v2_build_shots", lbl_job, _do_build)
            return _do_build()
        if m == "clone_v2_extract_copy":
            pid_ex = str(a.get("product_id") or self.products.get_active_product()["id"])
            t_st_ex = float(a.get("trim_start_sec") or 0.0)
            t_ed_ex_raw = a.get("trim_end_sec")
            t_ed_ex = float(t_ed_ex_raw) if (t_ed_ex_raw is not None and str(t_ed_ex_raw).strip() != "" and float(t_ed_ex_raw) > 0) else None
            vp_ex = str(a.get("ref_video_path") or a.get("video_path") or "")
            su_ex = str(a.get("share_url") or a.get("url") or "")
            rt_ex = str(a.get("ref_title") or "")

            def _do_extract(upd: Any = None) -> dict[str, Any]:
                return self.clone_v2.extract_reference_copy(
                    ref_video_path=vp_ex,
                    share_url=su_ex,
                    ref_title=rt_ex,
                    product_id=pid_ex,
                    trim_start_sec=t_st_ex,
                    trim_end_sec=t_ed_ex,
                    on_progress=upd,
                )

            if a.get("async_job", False):
                return self.start_job("clone_v2_extract_copy", "提取原视频语音与字幕文案", _do_extract)
            return _do_extract()
        if m == "clone_v2_proofread_copy":
            pid_pr = str(a.get("product_id") or self.products.get_active_product()["id"])
            return self.clone_v2.ai_proofread_copy(
                script_text=str(a.get("script_text") or a.get("text") or ""),
                ocr_hints=a.get("ocr_hints") if isinstance(a.get("ocr_hints"), list) else None,
                ref_title=str(a.get("ref_title") or ""),
                product_id=pid_pr,
                rewrite_profile_id=str(a.get("rewrite_profile_id") or a.get("profile_id") or ""),
            )
        if m == "clone_v2_ai_rewrite_copy":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod_patch_rw: dict[str, Any] = {}
            if "product_name_override" in a and a.get("product_name_override") is not None:
                prod_patch_rw["name"] = str(a.get("product_name_override") or "").strip()
            if "detail_summary_override" in a and a.get("detail_summary_override") is not None:
                ds_rw = str(a.get("detail_summary_override") or "").strip()
                prod_patch_rw["detail_summary"] = ds_rw
                if not ds_rw:
                    prod_patch_rw["selling_points"] = []
            if prod_patch_rw and pid:
                try:
                    self.products.update_product(pid, prod_patch_rw)
                except Exception:
                    pass
            t_st_rw = float(a.get("trim_start_sec") or 0.0)
            t_ed_rw_raw = a.get("trim_end_sec")
            t_ed_rw = float(t_ed_rw_raw) if (t_ed_rw_raw is not None and str(t_ed_rw_raw).strip() != "" and float(t_ed_rw_raw) > 0) else None
            return self.clone_v2.ai_rewrite_product_copy(
                run_id=str(a.get("run_id") or ""),
                product_id=pid,
                ref_video_path=str(a.get("ref_video_path") or a.get("video_path") or ""),
                ref_title=str(a.get("ref_title") or ""),
                rewrite_profile_id=str(a.get("rewrite_profile_id") or a.get("profile_id") or ""),
                style_instruction=str(a.get("style_instruction") or a.get("prompt") or ""),
                source_script=str(a.get("source_script") or ""),
                trim_start_sec=t_st_rw,
                trim_end_sec=t_ed_rw,
            )
        if m == "clone_v2_upscale_video":
            src_v = str(a.get("video_path") or a.get("src_video") or "").strip()
            out_v = str(a.get("output_path") or a.get("out_video") or "").strip()
            if not out_v and src_v:
                sp = Path(src_v)
                out_v = str(sp.with_name(f"{sp.stem}_1080p_sr{sp.suffix}"))
            return self.model_hub.upscale_video(
                src_v,
                out_v,
                mode=str(a.get("mode") or "local_cas"),
                target_width=int(a.get("target_width") or 1080),
                target_height=int(a.get("target_height") or 1920),
                profile_id=str(a.get("profile_id") or a.get("upscale_profile_id") or ""),
            )
        if m == "clone_v2_get_run":
            return self.clone_v2.get_run(str(a.get("run_id") or ""))
        if m == "clone_v2_forensics":
            from .forensics_1to1 import analyze_video_forensics, lint_forensic_prompt
            vp_f = str(a.get("video_path") or a.get("ref_video_path") or "").strip()
            if not vp_f or not Path(vp_f).is_file():
                raise ValueError(f"未找到用于 1:1 取证的视频文件：{vp_f}")
            rid_f = str(a.get("run_id") or f"forensics_{Path(vp_f).stem[:18]}")
            wdir = DATA / "clone_v2_work" / re.sub(r"[^A-Za-z0-9._\-]", "_", rid_f)
            f_res = analyze_video_forensics(vp_f, wdir)
            if a.get("prompt_text"):
                f_res["prompt_lint"] = lint_forensic_prompt(
                    str(a["prompt_text"]),
                    duration_sec=float(f_res.get("duration_sec") or 15.0),
                    ref_image_paths=list(a.get("ref_image_paths") or []),
                )
            return f_res
        if m == "clone_v2_update_shots":
            rid = str(a.get("run_id") or "")
            norm_shots = None
            if isinstance(a.get("shots"), list):
                norm_shots = []
                for row in a["shots"]:
                    if not isinstance(row, dict):
                        continue
                    r_cp = copy.deepcopy(row)
                    tt = dict(r_cp.get("technique_tags") or {})
                    if r_cp.get("framing"):
                        tt["shot_size"] = str(r_cp["framing"])
                    if r_cp.get("camera_move"):
                        tt["camera_movement"] = str(r_cp["camera_move"])
                    if r_cp.get("lighting"):
                        tt["lighting"] = str(r_cp["lighting"])
                    if r_cp.get("sfx"):
                        tt["sfx_hint"] = str(r_cp["sfx"])
                    if tt:
                        r_cp["technique_tags"] = tt
                    norm_shots.append(r_cp)
            call_kw = {k: v for k, v in a.items() if k not in {"run_id", "shots"}}
            if norm_shots is not None:
                call_kw["shots"] = norm_shots
            return self.clone_v2.update_shot_table(rid, **call_kw)
        if m == "clone_v2_redraw_shot":
            rid = str(a.get("run_id") or "")
            s_idx = int(a.get("shot_index") or 0)
            shot_in = a.get("shot") if isinstance(a.get("shot"), dict) else {}
            if rid and shot_in:
                self.clone_v2.update_shot_table(
                    rid,
                    shot_index=s_idx,
                    patch={
                        "action": shot_in.get("action"),
                        "spoken_line": shot_in.get("spoken_line"),
                        "lock_real_product": shot_in.get("lock_real_product"),
                    },
                )
            lock_ov = a.get("lock_real_product")
            if lock_ov is None and "lock_real_product" in shot_in:
                lock_ov = bool(shot_in["lock_real_product"])
            return self.clone_v2.redraw_shot_preview(
                rid,
                s_idx,
                prompt_override=str(a.get("prompt_override") or ""),
                lock_real_product=bool(lock_ov) if lock_ov is not None else None,
                use_ai_redraw=bool(a.get("use_ai_redraw", True)),
                image_engine=str(a.get("image_engine") or "auto"),
                image_profile_id=str(a.get("image_profile_id") or ""),
            )
        if m == "clone_v2_generate_grid_compare":
            rid_gc = str(a.get("run_id") or "").strip()
            pid_gc = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod_patch_gc: dict[str, Any] = {}
            if "product_name_override" in a and a.get("product_name_override") is not None:
                prod_patch_gc["name"] = str(a.get("product_name_override") or "").strip()
            if "detail_summary_override" in a and a.get("detail_summary_override") is not None:
                ds_gc = str(a.get("detail_summary_override") or "").strip()
                prod_patch_gc["detail_summary"] = ds_gc
                if not ds_gc:
                    prod_patch_gc["selling_points"] = []
            if prod_patch_gc and pid_gc:
                try:
                    self.products.update_product(pid_gc, prod_patch_gc)
                except Exception:
                    pass
            eng_gc = str(a.get("image_engine") or "auto")
            prof_gc = str(a.get("image_profile_id") or "")
            from .providers import ModelHub as _RealModelHubGc

            if getattr(self.model_hub.generate_images_auto, "__func__", None) is _RealModelHubGc.generate_images_auto:
                self.model_hub.ensure_image_engine_ready(preferred=eng_gc, profile_id=prof_gc)
            if isinstance(a.get("shots"), list) and a["shots"] and rid_gc:
                self.dispatch_rpc("clone_v2_update_shots", {"run_id": rid_gc, "product_id": pid_gc, "shots": a["shots"]})

            def _do_grid_cmp(upd_gc: Any = None) -> dict[str, Any]:
                return self.clone_v2.generate_storyboard_comparison(
                    rid_gc,
                    image_engine=eng_gc,
                    image_profile_id=prof_gc,
                    force_regenerate=bool(a.get("force_regenerate", True)),
                    on_progress=upd_gc,
                )

            if a.get("async_job", False):
                return self.start_job("clone_v2_generate_grid_compare", "重新生成 1:1 左右复刻对比图", _do_grid_cmp)
            return _do_grid_cmp()
        if m == "clone_v2_redraw_grid_cell":
            rid_rc = str(a.get("run_id") or "").strip()
            pid_rc = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod_patch_rc: dict[str, Any] = {}
            if "product_name_override" in a and a.get("product_name_override") is not None:
                prod_patch_rc["name"] = str(a.get("product_name_override") or "").strip()
            if "detail_summary_override" in a and a.get("detail_summary_override") is not None:
                ds_rc = str(a.get("detail_summary_override") or "").strip()
                prod_patch_rc["detail_summary"] = ds_rc
                if not ds_rc:
                    prod_patch_rc["selling_points"] = []
            if prod_patch_rc and pid_rc:
                try:
                    self.products.update_product(pid_rc, prod_patch_rc)
                except Exception:
                    pass
            if isinstance(a.get("shots"), list) and a["shots"] and rid_rc:
                self.dispatch_rpc("clone_v2_update_shots", {"run_id": rid_rc, "product_id": pid_rc, "shots": a["shots"]})
            seg_i_rc = int(a.get("seg_index") or 1)
            cell_i_rc = int(a.get("cell_index") or 1)
            hint_rc = str(a.get("custom_hint") or "")
            eng_rc = str(a.get("image_engine") or "auto")
            prof_rc = str(a.get("image_profile_id") or "")
            mask_url_rc = str(a.get("mask_data_url") or "")
            base_src_rc = str(a.get("base_source") or "swapped")
            bind_prod_rc = bool(a.get("bind_product_ref", True))
            custom_patch_rc = str(a.get("custom_patch_image") or "")
            from .providers import ModelHub as _RealModelHubRc

            if getattr(self.model_hub.generate_images_auto, "__func__", None) is _RealModelHubRc.generate_images_auto:
                self.model_hub.ensure_image_engine_ready(preferred=eng_rc, profile_id=prof_rc)

            def _do_cell_rc(_upd_rc: Any = None) -> dict[str, Any]:
                return self.clone_v2.redraw_grid_cell(
                    rid_rc,
                    seg_index=seg_i_rc,
                    cell_index=cell_i_rc,
                    custom_hint=hint_rc,
                    image_engine=eng_rc,
                    image_profile_id=prof_rc,
                    mask_data_url=mask_url_rc,
                    base_source=base_src_rc,
                    bind_product_ref=bind_prod_rc,
                    custom_patch_image=custom_patch_rc,
                )

            if a.get("async_job", False):
                job_lbl_rc = f"圈图局部重绘第 {cell_i_rc:02d} 格并拼回宫格" if mask_url_rc else f"局部重绘第 {cell_i_rc:02d} 格并拼回宫格"
                return self.start_job("clone_v2_redraw_grid_cell", job_lbl_rc, _do_cell_rc)
            return _do_cell_rc()
        if m == "clone_v2_undo_grid_cell":
            return self.clone_v2.undo_grid_cell(
                str(a.get("run_id") or "").strip(),
                seg_index=int(a.get("seg_index") or 1),
                cell_index=int(a.get("cell_index") or 1),
            )
        if m == "clone_v2_produce":
            rid = str(a.get("run_id") or "").strip()
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod_patch_p: dict[str, Any] = {}
            if "product_name_override" in a and a.get("product_name_override") is not None:
                prod_patch_p["name"] = str(a.get("product_name_override") or "").strip()
            if "detail_summary_override" in a and a.get("detail_summary_override") is not None:
                ds_p = str(a.get("detail_summary_override") or "").strip()
                prod_patch_p["detail_summary"] = ds_p
                if not ds_p:
                    prod_patch_p["selling_points"] = []
            if prod_patch_p and pid:
                try:
                    self.products.update_product(pid, prod_patch_p)
                except Exception:
                    pass
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            assets_p = a.get("assets") if isinstance(a.get("assets"), dict) else {}
            person_p_cfg = assets_p.get("person") if isinstance(assets_p.get("person"), dict) else {}
            prod_p_cfg = assets_p.get("product") if isinstance(assets_p.get("product"), dict) else {}
            scene_p_cfg = assets_p.get("scene") if isinstance(assets_p.get("scene"), dict) else {}
            person_img_p = str(a.get("person_image") or (person_p_cfg.get("image_path") if person_p_cfg.get("enabled", True) else "") or "")
            prod_enabled_p = bool(a.get("replace_product", prod_p_cfg.get("enabled", True) if isinstance(prod_p_cfg, dict) and "enabled" in prod_p_cfg else True))
            prod_imgs_p = list(a.get("product_images") or [])
            if not prod_imgs_p and prod_enabled_p and prod_p_cfg.get("image_path"):
                prod_obj_p = self.products.get_product(pid) or {}
                known_paths_p = {
                    str(Path(str(r.get("path") or r.get("clean_path") or "")).resolve())
                    for r in (prod_obj_p.get("ref_images") or [])
                    if isinstance(r, dict) and (r.get("path") or r.get("clean_path"))
                }
                cand_p_p = str(Path(str(prod_p_cfg["image_path"])).resolve()) if Path(str(prod_p_cfg["image_path"])).exists() else str(prod_p_cfg["image_path"])
                if cand_p_p not in known_paths_p:
                    prod_imgs_p = [str(prod_p_cfg["image_path"])]
            scene_img_p = str(a.get("scene_image") or (scene_p_cfg.get("image_path") if scene_p_cfg.get("enabled", True) else "") or "")
            raw_mask_p = str(a.get("mask_image") or a.get("mask_path") or prod_p_cfg.get("mask_path") or "").strip()
            mask_img_p = self._save_base64_mask(raw_mask_p) if raw_mask_p.startswith("data:") else raw_mask_p
            submode_p = str(a.get("clone_submode") or a.get("submode") or "object_swap")

            st_in = a.get("settings") if isinstance(a.get("settings"), dict) else {}
            clone_st = st_in.get("clone") if isinstance(st_in.get("clone"), dict) else {}
            exp_dir = a.get("export_dir") or st_in.get("output_dir")
            v_prof = str(a.get("video_profile_id") or clone_st.get("video_profile_id") or "")
            qual = str(a.get("quality") or clone_st.get("video_quality") or "768p")
            v_id = str(a.get("voice_id") or st_in.get("voice_id") or "")
            auto_15g = a.get("auto_15grid") if a.get("auto_15grid") is not None else clone_st.get("auto_15grid_1to1", True)
            up_en = a.get("upscale_enabled") if a.get("upscale_enabled") is not None else clone_st.get("upscale_enabled", False)
            up_mode = str(a.get("upscale_mode") or clone_st.get("upscale_mode") or "local_cas")
            up_prof = str(a.get("upscale_profile_id") or clone_st.get("upscale_profile_id") or "")
            img_eng = str(a.get("image_engine") or clone_st.get("image_engine") or "auto")
            img_prof = str(a.get("image_profile_id") or clone_st.get("image_profile_id") or "")
            dance_ch = str(a.get("dance_motion_channel") or clone_st.get("dance_motion_channel") or "grid_beat")
            mot_prof = str(a.get("motion_profile_id") or clone_st.get("motion_profile_id") or "")
            dance_music = a.get("dance_keep_music") if a.get("dance_keep_music") is not None else clone_st.get("dance_keep_music", True)

            t_st_p = float(a.get("trim_start_sec") or 0.0)
            t_ed_p_raw = a.get("trim_end_sec")
            t_ed_p = float(t_ed_p_raw) if (t_ed_p_raw is not None and str(t_ed_p_raw).strip() != "" and float(t_ed_p_raw) > 0) else None

            from .providers import ModelHub as _RealModelHubProd

            if v_prof and v_prof != "local_kenburns_fast" and getattr(self.model_hub.submit_and_poll_h3_video, "__func__", None) is _RealModelHubProd.submit_and_poll_h3_video:
                self.model_hub._resolve_profile("video", v_prof)
            if (not rid) and bool(auto_15g) and getattr(self.model_hub.generate_images_auto, "__func__", None) is _RealModelHubProd.generate_images_auto:
                self.model_hub.ensure_image_engine_ready(preferred=img_eng, profile_id=img_prof)

            def _do_produce(upd: Any = None) -> dict[str, Any]:
                eff_rid = rid
                if not eff_rid:
                    if upd:
                        upd({"progress": 5, "phase": "正在按所选区间自动裁剪参考视频并拆解分镜…"})
                    vp_auto = str(a.get("ref_video_path") or a.get("video_path") or a.get("share_url") or "").strip()
                    built = self.clone_v2.build_shot_table(
                        video_path=vp_auto,
                        product_id=pid,
                        clone_submode=submode_p,
                        script_strategy=str(a.get("script_strategy") or "cross_product_rewrite"),
                        custom_script=str(a.get("custom_script") or ""),
                        person_image=person_img_p,
                        product_images=prod_imgs_p or None,
                        scene_image=scene_img_p,
                        mask_image=mask_img_p,
                        mention_prompt=str(a.get("mention_prompt") or ""),
                        image_engine=img_eng,
                        image_profile_id=img_prof,
                        vision_profile_id=str(a.get("vision_profile_id") or ""),
                        rewrite_profile_id=str(a.get("rewrite_profile_id") or ""),
                        style_instruction=str(a.get("style_instruction") or ""),
                        persona_preset_id=str(a.get("persona_preset_id") or (person_p_cfg.get("preset_id") if isinstance(person_p_cfg, dict) else "") or "mom_warm"),
                        replace_product=prod_enabled_p,
                        trim_start_sec=t_st_p,
                        trim_end_sec=t_ed_p,
                    )
                    eff_rid = built["run_id"]
                elif isinstance(a.get("shots"), list) and a["shots"]:
                    self.dispatch_rpc("clone_v2_update_shots", {"run_id": eff_rid, "product_id": pid, "shots": a["shots"]})

                out_p_res = self.clone_v2.produce_single_v2(
                    eff_rid,
                    task_id=tid,
                    video_profile_id=v_prof,
                    quality=qual,
                    voice_id=v_id,
                    export_dir=exp_dir,
                    auto_15grid=bool(auto_15g),
                    upscale_enabled=bool(up_en),
                    upscale_mode=up_mode,
                    upscale_profile_id=up_prof,
                    image_engine=img_eng,
                    image_profile_id=img_prof,
                    dance_motion_channel=dance_ch,
                    motion_profile_id=mot_prof,
                    dance_keep_music=bool(dance_music),
                    clone_keep_ref_bgm=(
                        bool(a["clone_keep_ref_bgm"])
                        if a.get("clone_keep_ref_bgm") is not None
                        else (bool(st_in["clone_keep_ref_bgm"]) if "clone_keep_ref_bgm" in st_in else None)
                    ),
                    broll_hardcut_lock=(
                        bool(a["broll_hardcut_lock"])
                        if a.get("broll_hardcut_lock") is not None
                        else (bool(st_in["broll_hardcut_lock"]) if "broll_hardcut_lock" in st_in else None)
                    ),
                    on_progress=upd,
                )
                try:
                    ws_cur = self.store.read("workspace-settings", {})
                    if isinstance(ws_cur, dict):
                        ws_cur["last_clone_v2_run_id"] = str(out_p_res.get("run_id") or eff_rid)
                        self.store.write("workspace-settings", ws_cur)
                except Exception:
                    pass
                return out_p_res

            if a.get("async_job", False):
                return self.start_job("clone_v2_produce", "生成 1:1 爆款复刻成片", _do_produce)
            return _do_produce()
        if m == "clone_v2_export_jianying_draft":
            return self.clone_v2.export_clone_v2_jianying_draft(
                run_id=str(a.get("run_id") or "").strip(),
                draft_root=str(a.get("draft_root") or "").strip(),
                auto_detect_jianying=bool(a.get("auto_detect_jianying", True)),
            )
        if m == "clone_v2_batch_enqueue":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            rad_in = a.get("radar_items") if isinstance(a.get("radar_items"), list) else None
            if not rad_in and isinstance(a.get("item_ids"), list) and a["item_ids"]:
                wanted = {str(x) for x in a["item_ids"]}
                rad_in = [it for it in self.radar_hub.list_items()["items"] if str(it.get("id")) in wanted]
            norm_rad: list[dict[str, Any]] = []
            for r_it in rad_in or []:
                if isinstance(r_it, dict):
                    norm_rad.append({
                        "title": r_it.get("title") or "",
                        "video_path": r_it.get("local_video_path") or r_it.get("video_path") or r_it.get("local_path") or "",
                        "source_url": r_it.get("share_url") or r_it.get("video_url") or r_it.get("source_url") or r_it.get("url") or "",
                        "cover_path": r_it.get("cover_path") or r_it.get("cover_url") or "",
                    })
            res_eq = self.clone_v2.batch_enqueue(
                share_links_text=str(a.get("share_links_text") or ""),
                video_paths=list(a.get("video_paths") or a.get("paths") or []) or None,
                folder_path=str(a.get("folder_path") or ""),
                radar_items=norm_rad or None,
                product_id=pid,
                script_strategy=str(a.get("script_strategy") or "cross_product_rewrite"),
                clone_submode=str(a.get("clone_submode") or a.get("submode") or "object_swap"),
                persona_rotation=bool(a.get("persona_rotation", a.get("persona_rotate", True))),
                custom_script=str(a.get("custom_script") or ""),
                person_image=str(a.get("person_image") or ""),
                product_images=list(a.get("product_images") or []) or None,
                scene_image=str(a.get("scene_image") or ""),
                dance_motion_channel=str(a.get("dance_motion_channel") or ""),
                motion_profile_id=str(a.get("motion_profile_id") or ""),
                dance_keep_music=bool(a.get("dance_keep_music", True)),
                trim_start_sec=float(a.get("trim_start_sec") or 0.0),
                trim_end_sec=float(a["trim_end_sec"]) if (a.get("trim_end_sec") is not None and str(a.get("trim_end_sec")).strip() != "" and float(a["trim_end_sec"]) > 0) else None,
                replace_existing=bool(a.get("replace_existing", False)),
            )
            return res_eq | {"queue": res_eq["items"]}
        if m == "clone_v2_batch_list":
            res_bl = self.clone_v2.batch_list(
                product_id=str(a.get("product_id") or ""),
                status=str(a.get("status") or ""),
            )
            return res_bl | {"queue": res_bl["items"]}
        if m == "clone_v2_batch_remove":
            res_rm = self.clone_v2.batch_remove(
                str(a.get("item_id") or ""),
                item_ids=a.get("item_ids"),
                clear_completed=bool(a.get("clear_completed", False)),
                clear_all=bool(a.get("clear_all", False)),
            )
            return res_rm | {"queue": res_rm["items"]}
        if m in ("clone_v2_batch_clear_done", "clone_v2_batch_clear"):
            clear_all_flag = bool(a.get("clear_all", m == "clone_v2_batch_clear"))
            res_cl = self.clone_v2.batch_remove(
                clear_completed=not clear_all_flag,
                clear_all=clear_all_flag,
            )
            return res_cl | {"queue": res_cl["items"]}
        if m == "clone_v2_batch_build_compare":
            pid_bc = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod_patch_bc: dict[str, Any] = {}
            if "product_name_override" in a and a.get("product_name_override") is not None:
                prod_patch_bc["name"] = str(a.get("product_name_override") or "").strip()
            if "detail_summary_override" in a and a.get("detail_summary_override") is not None:
                ds_bc = str(a.get("detail_summary_override") or "").strip()
                prod_patch_bc["detail_summary"] = ds_bc
                if not ds_bc:
                    prod_patch_bc["selling_points"] = []
            if prod_patch_bc and pid_bc:
                try:
                    self.products.update_product(pid_bc, prod_patch_bc)
                except Exception:
                    pass
            assets_bc = a.get("assets") if isinstance(a.get("assets"), dict) else {}
            person_cfg_bc = assets_bc.get("person") if isinstance(assets_bc.get("person"), dict) else {}
            prod_cfg_bc = assets_bc.get("product") if isinstance(assets_bc.get("product"), dict) else {}
            scene_cfg_bc = assets_bc.get("scene") if isinstance(assets_bc.get("scene"), dict) else {}
            person_img_bc = str(a.get("person_image") or (person_cfg_bc.get("image_path") if person_cfg_bc.get("enabled", True) else "") or "")
            prod_enabled_bc = bool(a.get("replace_product", prod_cfg_bc.get("enabled", True) if isinstance(prod_cfg_bc, dict) and "enabled" in prod_cfg_bc else True))
            prod_imgs_bc = list(a.get("product_images") or [])
            if not prod_imgs_bc and prod_enabled_bc and prod_cfg_bc.get("image_path"):
                prod_obj_bc = self.products.get_product(pid_bc) or {}
                known_paths_bc = {
                    str(Path(str(r.get("path") or r.get("clean_path") or "")).resolve())
                    for r in (prod_obj_bc.get("ref_images") or [])
                    if isinstance(r, dict) and (r.get("path") or r.get("clean_path"))
                }
                cand_p_bc = str(Path(str(prod_cfg_bc["image_path"])).resolve()) if Path(str(prod_cfg_bc["image_path"])).exists() else str(prod_cfg_bc["image_path"])
                if cand_p_bc not in known_paths_bc:
                    prod_imgs_bc = [str(prod_cfg_bc["image_path"])]
            scene_img_bc = str(a.get("scene_image") or (scene_cfg_bc.get("image_path") if scene_cfg_bc.get("enabled", True) else "") or "")
            raw_mask_bc = str(a.get("mask_image") or a.get("mask_path") or prod_cfg_bc.get("mask_path") or "").strip()
            mask_img_bc = self._save_base64_mask(raw_mask_bc) if raw_mask_bc.startswith("data:") else raw_mask_bc
            img_eng_bc = str(a.get("image_engine") or "auto")
            img_prof_bc = str(a.get("image_profile_id") or "")
            from .providers import ModelHub as _RealModelHubBc
            if getattr(self.model_hub.generate_images_auto, "__func__", None) is _RealModelHubBc.generate_images_auto:
                self.model_hub.ensure_image_engine_ready(preferred=img_eng_bc, profile_id=img_prof_bc)

            t_st_bc = float(a.get("trim_start_sec") or 0.0)
            t_ed_bc_raw = a.get("trim_end_sec")
            t_ed_bc = float(t_ed_bc_raw) if (t_ed_bc_raw is not None and str(t_ed_bc_raw).strip() != "" and float(t_ed_bc_raw) > 0) else None
            items_bc = list(a.get("items") or [])

            def _do_batch_cmp(upd: Any = None) -> dict[str, Any]:
                return self.clone_v2.batch_build_compare_grids(
                    items=items_bc,
                    product_id=pid_bc,
                    force_regenerate=bool(a.get("force_regenerate", False)),
                    clone_submode=str(a.get("clone_submode") or a.get("submode") or "cross_product"),
                    script_strategy=str(a.get("script_strategy") or "cross_product_rewrite"),
                    person_image=person_img_bc,
                    product_images=prod_imgs_bc or None,
                    scene_image=scene_img_bc,
                    mask_image=mask_img_bc,
                    mention_prompt=str(a.get("mention_prompt") or ""),
                    image_engine=img_eng_bc,
                    image_profile_id=img_prof_bc,
                    vision_profile_id=str(a.get("vision_profile_id") or ""),
                    rewrite_profile_id=str(a.get("rewrite_profile_id") or ""),
                    style_instruction=str(a.get("style_instruction") or ""),
                    persona_preset_id=str(a.get("persona_preset_id") or (person_cfg_bc.get("preset_id") if isinstance(person_cfg_bc, dict) else "") or "mom_warm"),
                    replace_product=prod_enabled_bc,
                    trim_start_sec=t_st_bc,
                    trim_end_sec=t_ed_bc,
                    on_progress=upd,
                )

            if a.get("async_job", True):
                return self.start_job("clone_v2_batch_build_compare", "多线程并发生成批量 1:1 复刻对比图", _do_batch_cmp)
            return _do_batch_cmp()
        if m == "clone_v2_batch_run":
            pid_b = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod_patch_b: dict[str, Any] = {}
            if "product_name_override" in a and a.get("product_name_override") is not None:
                prod_patch_b["name"] = str(a.get("product_name_override") or "").strip()
            if "detail_summary_override" in a and a.get("detail_summary_override") is not None:
                ds_b = str(a.get("detail_summary_override") or "").strip()
                prod_patch_b["detail_summary"] = ds_b
                if not ds_b:
                    prod_patch_b["selling_points"] = []
            if prod_patch_b and pid_b:
                try:
                    self.products.update_product(pid_b, prod_patch_b)
                except Exception:
                    pass
            st_in = a.get("settings") if isinstance(a.get("settings"), dict) else {}
            exp_dir = a.get("export_dir") or st_in.get("output_dir")
            workers = int(a.get("max_workers") or a.get("concurrency") or 3)
            v_prof = str(a.get("video_profile_id") or (st_in.get("clone") or {}).get("video_profile_id") or "")
            img_eng_b_run = str(a.get("image_engine") or (st_in.get("clone") or {}).get("image_engine") or "auto")
            img_prof_b_run = str(a.get("image_profile_id") or (st_in.get("clone") or {}).get("image_profile_id") or "")
            qual = str(a.get("quality") or (st_in.get("clone") or {}).get("video_quality") or "768p")
            req_ids = list(a.get("item_ids") or []) or None
            req_items_ov = list(a.get("items") or []) if isinstance(a.get("items"), list) else None

            def _do_batch(upd: Any = None) -> dict[str, Any]:
                out_b = self.clone_v2.batch_run(
                    item_ids=req_ids,
                    item_overrides=req_items_ov,
                    max_workers=workers,
                    video_profile_id=v_prof,
                    image_engine=img_eng_b_run,
                    image_profile_id=img_prof_b_run,
                    quality=qual,
                    export_dir=exp_dir,
                    auto_15grid=bool(a["auto_15grid"]) if a.get("auto_15grid") is not None else None,
                    upscale_enabled=bool(a["upscale_enabled"]) if a.get("upscale_enabled") is not None else None,
                    upscale_mode=str(a.get("upscale_mode") or ""),
                    upscale_profile_id=str(a.get("upscale_profile_id") or ""),
                    product_id=pid_b,
                    clone_submode=str(a.get("clone_submode") or a.get("submode") or ""),
                    script_strategy=str(a.get("script_strategy") or ""),
                    custom_script=str(a["custom_script"]) if a.get("custom_script") is not None else None,
                    person_image=str(a["person_image"]) if a.get("person_image") is not None else None,
                    product_images=list(a["product_images"]) if isinstance(a.get("product_images"), list) else None,
                    scene_image=str(a["scene_image"]) if a.get("scene_image") is not None else None,
                    replace_product=bool(a["replace_product"]) if a.get("replace_product") is not None else None,
                    persona_rotation=bool(a["persona_rotate"]) if a.get("persona_rotate") is not None else None,
                    dance_motion_channel=str(a.get("dance_motion_channel") or ""),
                    motion_profile_id=str(a.get("motion_profile_id") or ""),
                    dance_keep_music=bool(a["dance_keep_music"]) if a.get("dance_keep_music") is not None else None,
                    trim_start_sec=float(a["trim_start_sec"]) if a.get("trim_start_sec") is not None else None,
                    trim_end_sec=float(a["trim_end_sec"]) if (a.get("trim_end_sec") is not None and str(a.get("trim_end_sec")).strip() != "") else None,
                    rewrite_profile_id=str(a.get("rewrite_profile_id") or ""),
                    vision_profile_id=str(a.get("vision_profile_id") or ""),
                    style_instruction=str(a.get("style_instruction") or ""),
                    on_progress=upd,
                )
                return out_b | {"queue": out_b.get("all_items") or out_b.get("items", [])}

            if a.get("async_job", False):
                return self.start_job("clone_v2_batch_run", f"多视频 {workers} 路并发 1:1 复刻", _do_batch)
            return _do_batch()

        # 7c. Multi-Platform Viral Ranking Hub (千川 / 罗盘 / 百应 / 快手磁力金牛 / 微信视频号 / 蝉妈妈)
        if m == "radar_platforms":
            return {
                "ok": True,
                "platforms": self.radar_hub.RADAR_PLATFORMS,
                "categories": self.radar_hub.RADAR_CATEGORIES,
            }
        if m == "radar_extension_status":
            overlay_st = self.radar_hub.get_external_overlay_status() if hasattr(self.radar_hub, "get_external_overlay_status") else {}
            return {
                "ok": True,
                "mode": "external_overlay",
                "zero_install": True,
                "auto_mount_edge": True,
                "auto_mount_chrome": True,
                "auto_mount_builtin": True,
                "live_http_port": int(self.live_mcp_port or MCP_PORT),
                "state": dict(self._browser_ext_state) | overlay_st,
            }
        if m == "radar_account_sessions":
            bi_st = None
            if self._radar_browser_controller is not None:
                try:
                    bi_st = self._radar_browser_controller("radar_browser_status", {})
                except Exception:
                    bi_st = None
            return self.radar_hub.get_account_sessions(builtin_status=bi_st)
        if m == "radar_query_ranking":
            return self.radar_hub.query_platform_ranking(
                platform=str(a.get("platform") or "buyin"),
                sub_board=str(a.get("sub_board") or ""),
                category=str(a.get("category") or "全部"),
                sort_by=str(a.get("sort_by") or ""),
                keyword=str(a.get("keyword") or ""),
                explicit_subboard=bool(a.get("explicit_subboard", False)),
                builtin_controller=self._radar_browser_controller,
            )
        if m == "radar_preview_video":
            import urllib.parse as _up

            local_cand = str(a.get("video_path") or a.get("path") or "").strip()
            item_id = str(a.get("item_id") or "").strip()
            v_url = str(a.get("video_url") or a.get("url") or "").strip()
            dec_key = str(a.get("decode_key") or "").strip()
            cov_local = ""

            if item_id:
                hit_items = [x for x in self.radar_hub._load_items() if str(x.get("id") or "") == item_id]
                if hit_items:
                    hit = hit_items[0]
                    if not local_cand or not Path(local_cand).is_file():
                        cand_lp = str(hit.get("local_video_path") or hit.get("uncut_output_path") or "").strip()
                        if cand_lp and Path(cand_lp).is_file():
                            local_cand = cand_lp
                    if not dec_key and hit.get("decode_key"):
                        dec_key = str(hit.get("decode_key") or "")
                    if not v_url:
                        v_url = str(hit.get("video_url") or hit.get("share_url") or "")
                    cp_hit = str(hit.get("cover_path") or "").strip()
                    if cp_hit and Path(cp_hit).is_file():
                        cov_local = cp_hit

            if v_url.lower().startswith("file://"):
                import urllib.request as _ur

                fp_loc = Path(_ur.url2pathname(_up.urlparse(v_url).path))
                if fp_loc.is_file():
                    local_cand = str(fp_loc.resolve())
                    v_url = ""
            elif v_url and not v_url.lower().startswith(("http://", "https://")) and Path(v_url).is_file():
                local_cand = str(Path(v_url).resolve())
                v_url = ""

            has_local_file = bool(local_cand and Path(local_cand).is_file())
            has_remote_url = v_url.lower().startswith(("http://", "https://"))

            # Zero-wait progressive HTTP WebM streaming when LiveHttpMcpServer is running (< 5ms RPC response!)
            if getattr(self, "live_http_started", False) and int(getattr(self, "live_mcp_port", 0) or 0) > 0 and (has_local_file or has_remote_url):
                qp: dict[str, str] = {}
                if item_id:
                    qp["item_id"] = item_id
                if has_local_file:
                    resolved_lp = Path(local_cand).resolve()
                    qp["video_path"] = str(resolved_lp)
                    try:
                        qp["v"] = str(resolved_lp.stat().st_mtime_ns)
                    except OSError:
                        pass
                elif has_remote_url:
                    qp["video_url"] = v_url
                if dec_key:
                    qp["decode_key"] = dec_key
                q_str = _up.urlencode(qp)
                stream_url = f"http://127.0.0.1:{self.live_mcp_port}/api/preview.webm?{q_str}"
                cover_http_url = f"http://127.0.0.1:{self.live_mcp_port}/api/cover.jpg?{q_str}"
                return {
                    "ok": True,
                    "streaming": True,
                    "stream_url": stream_url,
                    "preview_url": stream_url,
                    "playable_path": "",
                    "preview_video_path": "",
                    "webm_path": "",
                    "video_path": local_cand if has_local_file else "",
                    "local_video_path": local_cand if has_local_file else "",
                    "local_path": local_cand if has_local_file else "",
                    "cover_path": cov_local,
                    "cover_url": cover_http_url,
                    "poster_path": cov_local,
                    "poster_url": cover_http_url,
                }

            # Headless / CLI synchronous fallback when LiveHttpMcpServer is not started
            if not has_local_file and item_id:
                dl_r = self.radar_hub.download_items([item_id], max_workers=1)
                dl_list = [x for x in (dl_r.get("items") or dl_r.get("downloaded") or []) if isinstance(x, dict) and str(x.get("id") or "") == item_id] or list(dl_r.get("downloaded") or [])
                if dl_list and dl_list[0].get("local_video_path") and Path(dl_list[0]["local_video_path"]).is_file():
                    local_cand = str(dl_list[0]["local_video_path"])
                    has_local_file = True

            if not has_local_file and has_remote_url:
                dl_u = self.uncut_fission.parse_and_download_links(raw_text=v_url, decode_key=dec_key)
                dl_arr = dl_u.get("downloaded") or []
                if dl_arr:
                    first_p = str(dl_arr[0].get("path") or dl_arr[0].get("local_video_path") or "")
                    if first_p and Path(first_p).is_file():
                        local_cand = first_p
                        has_local_file = True

            if has_local_file:
                if dec_key:
                    from .uncut_fission_engine import decrypt_wechat_channels_file
                    p_obj = Path(local_cand)
                    decrypt_wechat_channels_file(p_obj, p_obj, decode_key=dec_key)
                return self.ensure_web_playable_video(local_cand)

            raise ValueError("未能获取到可播放的本地或在线无水印视频流，请先下载该条目")
        if m == "radar_browser_prefs":
            return {"ok": True} | self.radar_hub.get_browser_preferences()
        if m == "radar_save_browser_pref":
            return self.radar_hub.save_browser_preferences(
                preferred_browser=str(a.get("preferred_browser") or a.get("browser") or ""),
                custom_browser_exe=a.get("custom_browser_exe") if "custom_browser_exe" in a else None,
            )
        if m == "radar_launch_system_browser":
            raw_pid = str(a.get("platform_id") or a.get("platform") or "qianchuan").strip()
            pid_alias = {"jinniu": "kuaishou_jinniu", "kuaishou_shop": "kuaishou_jinniu", "wx_channels": "wechat_channels"}
            return self.radar_hub.launch_system_browser(
                platform_id=pid_alias.get(raw_pid, raw_pid),
                url=str(a.get("url") or ""),
                cdp_port=int(a.get("cdp_port") or 0),
                preferred_browser=str(a.get("preferred_browser") or ""),
                custom_browser_exe=str(a.get("custom_browser_exe") or ""),
                enable_autopilot=bool(a.get("enable_autopilot", True)),
            )
        if m == "radar_autopilot_sniff":
            return self.radar_hub.autopilot_jump_and_sniff(
                cdp_url=str(a.get("cdp_url") or a.get("endpoint") or ""),
                platform_id=str(a.get("platform_id") or a.get("platform") or "compass"),
                tab_id=str(a.get("tab_id") or ""),
            )
        if m in ("radar_list", "radar_list_items"):
            res_rl = self.radar_hub.list_items(
                platform=str(a.get("platform") or "all"),
                keyword=str(a.get("keyword") or ""),
                category=str(a.get("category") or ""),
                sub_board=str(a.get("sub_board") or ""),
                sort_by=str(a.get("sort_by") or ""),
            )
            res_rl["products"] = self.radar_hub.build_product_groups(res_rl.get("items") or [])
            res_rl["live_mcp_port"] = int(self.live_mcp_port) if getattr(self, "live_http_started", False) else 0
            res_rl["overlay_status"] = self.radar_hub.get_external_overlay_status()
            res_rl["sync_revision"] = res_rl["overlay_status"].get("sync_revision", 0)
            res_rl["auto_harvest_enabled"] = bool(res_rl["overlay_status"].get("auto_harvest_enabled", False))
            if self._radar_browser_controller is not None:
                try:
                    bst = self._radar_browser_controller("radar_browser_status", {})
                    res_rl["browser_open"] = bool(bst.get("opened"))
                    res_rl["browser_status"] = bst
                except Exception:
                    pass
            return res_rl
        if m == "radar_product_groups":
            base_rl = self.radar_hub.list_items(
                platform=str(a.get("platform") or "all"),
                keyword=str(a.get("keyword") or ""),
                category=str(a.get("category") or ""),
                sub_board=str(a.get("sub_board") or ""),
                sort_by=str(a.get("sort_by") or ""),
            )
            return {"ok": True, "products": self.radar_hub.build_product_groups(base_rl.get("items") or [])}
        if m in ("radar_get_harvest_prefs", "radar_get_auto_harvest"):
            return self.radar_hub.get_harvest_prefs()
        if m in ("radar_set_harvest_prefs", "radar_set_auto_harvest"):
            enabled = bool(a.get("auto_harvest_enabled", a.get("enabled", True)))
            res_hp = self.radar_hub.set_harvest_prefs(enabled)
            self._broadcast("radar_harvest_prefs_changed", {"auto_harvest_enabled": enabled, "source": "rpc"})
            return res_hp
        if m in ("radar_clear_items", "radar_delete_items"):
            clear_all_r = bool(a.get("clear_all", m == "radar_clear_items" and not a.get("item_ids")))
            return self.radar_hub.delete_items(item_ids=a.get("item_ids"), clear_all=clear_all_r)
        if m == "radar_update_item_duration":
            return self.radar_hub.update_item_duration(
                item_id=str(a.get("item_id") or ""),
                duration=float(a.get("duration") or 0.0),
            )
        if m == "radar_cdp_probe":
            return self.radar_hub.probe_local_cdp(
                cdp_url=str(a.get("cdp_url") or a.get("endpoint") or "http://127.0.0.1:9222")
            )
        if m == "radar_cdp_sniff":
            return self.radar_hub.sniff_local_cdp(
                cdp_url=str(a.get("cdp_url") or a.get("endpoint") or "http://127.0.0.1:9222"),
                tab_id=str(a.get("tab_id") or a.get("target_id") or ""),
                platform=str(a.get("platform") or "auto"),
            )
        if m == "radar_ingest_sniffed":
            raw_p = a.get("payload") if a.get("payload") is not None else (a.get("items") if a.get("items") is not None else a)
            return self.radar_hub.ingest_sniffed_items(raw_p, platform=str(a.get("platform") or "auto"))
        if m == "radar_import_data":
            return self.radar_hub.import_table_or_links(
                file_path=str(a.get("file_path") or ""),
                raw_text=str(a.get("raw_text") or ""),
                platform=str(a.get("platform") or "compass"),
            )
        if m == "radar_download_items":
            req_dl_ids = list(a.get("item_ids") or [])
            dl_out_dir = a.get("out_dir")
            dl_workers = int(a.get("max_workers") or 3)
            if a.get("async_job", False):
                return self.start_job(
                    "radar_download",
                    f"批量无水印下载 ({len(req_dl_ids)} 条)",
                    lambda upd: self.radar_hub.download_items(req_dl_ids, out_dir=dl_out_dir, max_workers=dl_workers, on_progress=upd),
                )
            return self.radar_hub.download_items(req_dl_ids, out_dir=dl_out_dir, max_workers=dl_workers)
        if m == "radar_check_downloaded_file":
            return self.radar_hub.verify_or_mark_local_file(
                item_id=str(a.get("item_id") or ""),
                fallback_path=str(a.get("path") or ""),
            )
        if m == "radar_run_uncut":
            def _do_radar_uncut(upd: Any = None) -> dict[str, Any]:
                res_uc = self.radar_hub.run_uncut_batch(
                    item_ids=a.get("item_ids"),
                    video_paths=a.get("video_paths"),
                    mode=str(a.get("mode") or "lossless_scrub"),
                    floating_watermark=str(a.get("floating_watermark") or ""),
                    out_dir=a.get("out_dir"),
                    prefix=str(a.get("prefix") or "一刀不剪"),
                    max_workers=int(a.get("max_workers") or 3),
                    on_progress=upd,
                )
                res_uc["items"] = self.radar_hub.list_items()["items"]
                res_uc["output_dir"] = res_uc["out_dir"]
                return res_uc

            if a.get("async_job", False):
                return self.start_job("radar_uncut", "一刀不剪批量洗码", _do_radar_uncut)
            return _do_radar_uncut()
        if m == "radar_plugin_action":
            return self.radar_hub.workspace_hub.handle_plugin_action(
                str(a.get("plugin_action") or a.get("action") or ""),
                a.get("payload") if isinstance(a.get("payload"), dict) else a,
            )
        if m == "radar_workspace_command":
            cmd_name = str(a.get("command") or a.get("cmd") or "").strip()
            if cmd_name == "get_extension_info":
                ext_dir = self.radar_hub.workspace_hub.extension_dir
                return {
                    "ok": True,
                    "extension_dir": str(ext_dir),
                    "manifest_path": str(ext_dir / "manifest.json"),
                    "readme_path": str(ext_dir / "安装说明.txt"),
                }
            return self.radar_hub.workspace_hub.trigger_top_bar_command(
                cmd=cmd_name,
                platform_id=str(a.get("platform_id") or a.get("platform") or ""),
            )
        if m in (
            "radar_browser_status",
            "radar_browser_open",
            "radar_browser_close",
            "radar_browser_sniff",
            "radar_browser_eval",
            "radar_embed_open",
            "radar_embed_status",
            "radar_embed_sync_rect",
            "radar_embed_set_visible",
            "radar_embed_popout",
            "radar_embed_reembed",
            "radar_embed_reposition",
            "radar_embed_close_tab",
        ):
            if m == "radar_browser_open":
                raw_bp = str(a.get("platform_id") or a.get("platform") or "qianchuan")
                bp_alias = {"jinniu": "kuaishou_jinniu", "kuaishou_shop": "kuaishou_jinniu", "wx_channels": "wechat_channels"}
                a["platform_id"] = bp_alias.get(raw_bp, raw_bp)
            if self._radar_browser_controller is not None:
                return self._radar_browser_controller(m, a)
            if m in ("radar_browser_sniff", "radar_browser_eval"):
                raise ValueError("当前处于无界面服务模式；请使用本机 Edge/Chrome 调试模式或在桌面主程序操作")
            return {
                "ok": True,
                "opened": False,
                "visible": False,
                "headless": True,
                "platforms": self.radar_hub.RADAR_PLATFORMS,
            }

        # 7d. Crow Video v2.6.1 4-Matrix 1-to-N Dedup & 3s Hook Fission Hub (`uncut_*`)
        if m in ("uncut_state", "uncut_get_state", "uncut_list_materials"):
            return self.uncut_fission.get_state()
        if m in ("uncut_add_materials", "uncut_import_from_radar"):
            raw_paths = list(a.get("paths") or a.get("video_paths") or [])
            radar_ids = list(a.get("radar_item_ids") or a.get("item_ids") or [])
            peer_to_dl: list[dict[str, Any]] = []
            generic_remote_to_dl: list[tuple[str, str]] = []
            if isinstance(a.get("items"), list):
                for it_obj in a["items"]:
                    if isinstance(it_obj, dict):
                        lp_c = str(it_obj.get("local_video_path") or it_obj.get("local_path") or it_obj.get("path") or "").strip()
                        it_id = str(it_obj.get("id") or "").strip()
                        if lp_c and Path(lp_c).is_file():
                            raw_paths.append(lp_c)
                        elif it_id.startswith("rad_"):
                            radar_ids.append(it_id)
                        elif it_id.startswith(("pv_", "pvid_")) or it_obj.get("peer_id") or it_obj.get("target_id"):
                            peer_rec = self.shop_monitor.find_peer_video(it_id) if it_id else None
                            merged_peer = {**(peer_rec or {}), **it_obj}
                            ex_lp = str(merged_peer.get("local_path") or merged_peer.get("local_video_path") or "").strip()
                            if ex_lp and Path(ex_lp).is_file():
                                raw_paths.append(ex_lp)
                            else:
                                peer_to_dl.append(merged_peer)
                        else:
                            rem_u = str(it_obj.get("video_url") or it_obj.get("share_url") or it_obj.get("url") or "").strip()
                            if rem_u.startswith(("http://", "https://")):
                                generic_remote_to_dl.append((rem_u, str(it_obj.get("decode_key") or a.get("decode_key") or "")))
            if peer_to_dl:
                dl_peer_res = self._download_peer_monitor_items(peer_to_dl)
                for rec_d in dl_peer_res.get("downloaded") or []:
                    if rec_d.get("local_path") and Path(str(rec_d["local_path"])).is_file():
                        raw_paths.append(str(rec_d["local_path"]))
            for rem_u, rem_k in generic_remote_to_dl:
                try:
                    dl_g = self.uncut_fission.parse_and_download_links(raw_text=rem_u, decode_key=rem_k)
                    for m_it in dl_g.get("added_items") or []:
                        if m_it.get("path") and Path(str(m_it["path"])).is_file():
                            raw_paths.append(str(m_it["path"]))
                except Exception:
                    pass
            folder_str = str(a.get("folder_path") or a.get("folder") or "")
            eff_replace = bool(a.get("replace_existing", False)) and bool(raw_paths or radar_ids or folder_str)
            return self.uncut_fission.add_materials(
                paths=raw_paths,
                folder_path=folder_str,
                radar_item_ids=radar_ids,
                decode_key=str(a.get("decode_key") or ""),
                replace_existing=eff_replace,
            )
        if m == "uncut_scan_wechat_cache":
            return self.uncut_fission.scan_wechat_pc_cache(
                max_files=int(a.get("max_files") or 25),
                auto_import=bool(a.get("auto_import", True)),
            )
        if m in ("uncut_remove_material", "uncut_remove_materials", "uncut_delete_materials", "uncut_clear_materials"):
            clear_flag = bool(a.get("clear_all", m == "uncut_clear_materials"))
            m_ids = list(a.get("material_ids") or a.get("item_ids") or [])
            single_id = str(a.get("material_id") or a.get("id") or "").strip()
            if single_id and single_id not in m_ids:
                m_ids.append(single_id)
            return self.uncut_fission.remove_materials(material_ids=m_ids or None, clear_all=clear_flag)
        if m == "uncut_self_check_diff":
            from .uncut_fission_engine import classify_visual_diff_grade, compute_visual_diff_pct

            sp = Path(str(a.get("src_path") or a.get("source_path") or "")).resolve()
            op = Path(str(a.get("out_path") or a.get("output_path") or "")).resolve()
            pct = compute_visual_diff_pct(sp, op)
            return {
                "ok": True,
                "src_path": str(sp),
                "out_path": str(op),
                "visual_diff_pct": round(float(pct), 2),
                "grade": classify_visual_diff_grade(pct),
            }
        if m == "uncut_inspect_cover_image":
            return self.uncut_fission.inspect_cover_image(
                str(a.get("path") or a.get("image_path") or "")
            )
        if m == "uncut_regen_fingerprint":
            import random as _rnd
            return {
                "ok": True,
                "batch_code": str(a.get("batch_code") or f"B{time.strftime('%Y%m%d')}"),
                "fingerprint_seed": str(a.get("fingerprint_seed") or _rnd.randint(100000, 999999)),
            }
        if m in ("uncut_get_logs", "uncut_logs"):
            return self.uncut_fission.get_logs(limit=int(a.get("limit") or 150))
        if m in ("uncut_clear_logs", "clear_uncut_logs"):
            return self.uncut_fission.clear_logs()
        if m in ("uncut_cache_stats", "cache_stats"):
            return self.uncut_fission.get_cache_stats(force_all_downloads=bool(a.get("include_downloads", False)))
        if m in ("uncut_clear_cache",):
            return self.uncut_fission.clear_cache(include_downloads=bool(a.get("include_downloads", False)))
        if m == "uncut_read_links_txt":
            from .uncut_fission_engine import read_links_txt_file
            return read_links_txt_file(str(a.get("path") or a.get("file_path") or ""))
        if m == "uncut_get_link_queue":
            return {"ok": True, "queue": self.uncut_fission.get_link_queue()}
        if m == "uncut_clear_link_queue":
            return self.uncut_fission.clear_link_queue(status_filter=str(a.get("status") or "all"))
        if m in ("uncut_parse_and_download_links", "uncut_parse_and_download_link"):
            links_txt = str(a.get("raw_text") or a.get("text") or a.get("url") or "").strip()
            if not links_txt and isinstance(a.get("links") or a.get("urls"), list):
                links_txt = "\n".join(str(x) for x in (a.get("links") or a.get("urls") or []))
            d_key = str(a.get("decode_key") or "").strip()
            n_ret = int(a.get("auto_retries") if a.get("auto_retries") is not None else 2)
            if a.get("async_job", False):
                return self.start_job(
                    "uncut_download_links",
                    "原画母流无水印批量溯源下载",
                    lambda upd: self.uncut_fission.parse_and_download_links(
                        raw_text=links_txt,
                        decode_key=d_key,
                        auto_retries=n_ret,
                        on_progress=upd,
                    ),
                )
            return self.uncut_fission.parse_and_download_links(raw_text=links_txt, decode_key=d_key, auto_retries=n_ret)
        if m in ("uncut_preview_6s", "preview_fission_6s"):
            raw_str_p = str(a.get("strength") or a.get("v3_strength") or "medium").strip().lower()
            str_map_p = {"standard": "medium", "heavy": "strong", "normal": "medium"}
            norm_str_p = str_map_p.get(raw_str_p, raw_str_p if raw_str_p in ("light", "medium", "strong") else "medium")
            hooks_prev = a.get("hook_texts") or a.get("hook_3s_texts") or a.get("custom_hooks")
            return self.uncut_fission.preview_fission_6s(
                material_id=str(a.get("material_id") or ""),
                video_path=str(a.get("video_path") or a.get("path") or ""),
                mode=str(a.get("mode") or "enhanced"),
                strength=norm_str_p,
                target_platform=str(a.get("target_platform") or "all_three"),
                matrix=a.get("matrix") if isinstance(a.get("matrix"), dict) else None,
                hook_texts=hooks_prev if isinstance(hooks_prev, list) else None,
                floating_watermark=str(a.get("floating_watermark") or ""),
                ambient_sticker_enabled=bool(a.get("ambient_sticker_enabled", False)),
                ambient_frequency=str(a.get("ambient_frequency") or "advanced"),
                ambient_count=int(a.get("ambient_count") or 3),
                ambient_selected_ids=a.get("ambient_selected_ids") if isinstance(a.get("ambient_selected_ids"), list) else None,
                face_shield_enabled=bool(a.get("face_shield_enabled", False)),
                face_shield_style=str(a.get("face_shield_style") or "avatar"),
                face_avatar_id=str(a.get("face_avatar_id") or "av_shorthair_cat"),
                face_shield_coverage=str(a.get("face_shield_coverage") or "full"),
                real_camera_gps_enabled=bool(a.get("real_camera_gps_enabled", False)),
                custom_cover_enabled=bool(a.get("custom_cover_enabled", False)),
                custom_cover_path=str(a.get("custom_cover_path") or ""),
                custom_cover_fit=str(a.get("custom_cover_fit") or "blur"),
                dynamic_breath_enabled=bool(a.get("dynamic_breath_enabled", False)),
                wave_feather_frame_enabled=bool(a.get("wave_feather_frame_enabled", False)),
                ab_ghost_enabled=bool(a.get("ab_ghost_enabled", False)),
                ab_ghost_source=str(a.get("ab_ghost_source") or "builtin"),
                ab_video_folder=str(a.get("ab_video_folder") or ""),
                ab_ghost_alpha=float(a.get("ab_ghost_alpha") if a.get("ab_ghost_alpha") is not None else 0.04),
                ab_bgm_enabled=bool(a.get("ab_bgm_enabled", False)),
                ab_bgm_folder=str(a.get("ab_bgm_folder") or ""),
                ab_bgm_volume=float(a.get("ab_bgm_volume") if a.get("ab_bgm_volume") is not None else 0.10),
                qianchuan_auto_fit=bool(a.get("qianchuan_auto_fit", True)),
                qianchuan_fit_mode=str(a.get("qianchuan_fit_mode") or "blur"),
            )
        if m == "uncut_run_fission":
            raw_str = str(a.get("strength") or a.get("v3_strength") or "medium").strip().lower()
            str_map = {"standard": "medium", "heavy": "strong", "normal": "medium"}
            norm_strength = str_map.get(raw_str, raw_str if raw_str in ("light", "medium", "strong") else "medium")
            var_cnt = int(a.get("variants_per_video") or a.get("fission_count") or a.get("count_per_video") or 1)
            out_fmt = str(a.get("export_format") or a.get("output_format") or a.get("format") or "mp4")
            hooks_in = a.get("hook_texts") or a.get("hook_3s_texts") or a.get("custom_hooks")
            seed_raw = str(a.get("base_seed") or a.get("fingerprint_seed") or "0").strip()
            seed_int = int(re.sub(r"\D", "", seed_raw) or "0") % 100000000
            out_dir_in = a.get("out_dir") or a.get("output_dir")

            def _do_fission(upd: Any = None) -> dict[str, Any]:
                return self.uncut_fission.run_fission_batch(
                    material_ids=a.get("material_ids"),
                    video_paths=a.get("video_paths") or a.get("paths"),
                    radar_item_ids=a.get("radar_item_ids"),
                    mode=str(a.get("mode") or "enhanced"),
                    strength=norm_strength,
                    target_platform=str(a.get("target_platform") or a.get("platform") or "all_three"),
                    variants_per_video=var_cnt,
                    export_format=out_fmt,
                    naming_rule=str(a.get("naming_rule") or "spec_number"),
                    prefix=str(a.get("prefix") or "素材"),
                    out_dir=out_dir_in,
                    matrix=a.get("matrix") if isinstance(a.get("matrix"), dict) else None,
                    batch_code=str(a.get("batch_code") or ""),
                    base_seed=seed_int,
                    hook_texts=list(hooks_in) if isinstance(hooks_in, list) else None,
                    floating_watermark=str(a.get("floating_watermark") or ""),
                    max_workers=int(a.get("max_workers") or 3),
                    ambient_sticker_enabled=bool(a.get("ambient_sticker_enabled", False)),
                    ambient_frequency=str(a.get("ambient_frequency") or "advanced"),
                    ambient_count=int(a.get("ambient_count") or 3),
                    ambient_selected_ids=a.get("ambient_selected_ids") if isinstance(a.get("ambient_selected_ids"), list) else None,
                    face_shield_enabled=bool(a.get("face_shield_enabled", False)),
                    face_shield_style=str(a.get("face_shield_style") or "avatar"),
                    face_avatar_id=str(a.get("face_avatar_id") or "av_shorthair_cat"),
                    face_shield_coverage=str(a.get("face_shield_coverage") or "full"),
                    real_camera_gps_enabled=bool(a.get("real_camera_gps_enabled", False)),
                    custom_cover_enabled=bool(a.get("custom_cover_enabled", False)),
                    custom_cover_path=str(a.get("custom_cover_path") or ""),
                    custom_cover_fit=str(a.get("custom_cover_fit") or "blur"),
                    dynamic_breath_enabled=bool(a.get("dynamic_breath_enabled", False)),
                    wave_feather_frame_enabled=bool(a.get("wave_feather_frame_enabled", False)),
                    ab_ghost_enabled=bool(a.get("ab_ghost_enabled", False)),
                    ab_ghost_source=str(a.get("ab_ghost_source") or "builtin"),
                    ab_video_folder=str(a.get("ab_video_folder") or ""),
                    ab_ghost_alpha=float(a.get("ab_ghost_alpha") if a.get("ab_ghost_alpha") is not None else 0.04),
                    ab_bgm_enabled=bool(a.get("ab_bgm_enabled", False)),
                    ab_bgm_folder=str(a.get("ab_bgm_folder") or ""),
                    ab_bgm_volume=float(a.get("ab_bgm_volume") if a.get("ab_bgm_volume") is not None else 0.10),
                    qianchuan_auto_fit=bool(a.get("qianchuan_auto_fit", True)),
                    qianchuan_fit_mode=str(a.get("qianchuan_fit_mode") or "blur"),
                    batch_subfolder=bool(a.get("batch_subfolder", False)),
                    embed_cover=bool(a.get("embed_cover", True)),
                    write_manifest_csv=bool(a.get("write_manifest_csv", False)),
                    on_progress=upd,
                )

            if a.get("async_job", False):
                return self.start_job("uncut_fission", f"一刀不剪 · 1改{var_cnt} 批量去重裂变", _do_fission)
            return _do_fission()
        if m == "uncut_export_manifest_csv":
            return self.uncut_fission.export_manifest_csv(
                outputs=a.get("outputs") if isinstance(a.get("outputs"), list) else None,
                out_dir=a.get("out_dir") or a.get("output_dir"),
                batch_code=str(a.get("batch_code") or ""),
                output_path=str(a.get("output_path") or ""),
            )

        # 7e. Peer Shop/Creator Viral Monitor & Shunbao Ad Campaign Monitor (`shop_monitor_*` / `monitor_*`)
        if m in ("shop_monitor_state", "shop_monitor_get_state", "monitor_state", "shop_monitor_list"):
            return self._format_monitor_state(self.shop_monitor.get_state())
        if m in ("shop_monitor_add_peer", "monitor_add_peer", "peer_monitor_add"):
            raw_plat = str(a.get("platform") or "douyin").strip().lower()
            plat_map = {
                "douyin_shop": "douyin",
                "kuaishou_shop": "kuaishou_jinniu",
                "kuaishou": "kuaishou_jinniu",
                "jinniu": "kuaishou_jinniu",
                "wx_channels": "wechat_channels",
                "chanmama_shop": "chanmama",
            }
            st = self.shop_monitor.add_peer_target(
                name=str(a.get("name") or "监控同行店铺"),
                platform=plat_map.get(raw_plat, raw_plat),
                url_or_id=str(a.get("url_or_id") or a.get("url_or_handle") or a.get("url") or a.get("home_url") or ""),
                category=str(a.get("category") or a.get("category_note") or ""),
                note=str(a.get("note") or a.get("category_note") or ""),
            )
            return self._format_monitor_state(st)
        if m in ("shop_monitor_remove_peer", "shop_monitor_delete_peer", "monitor_remove_peer"):
            tid = str(a.get("target_id") or a.get("peer_id") or a.get("id") or "")
            return self._format_monitor_state(self.shop_monitor.remove_peer_target(tid))
        if m in ("shop_monitor_toggle_peer", "monitor_toggle_peer"):
            tid = str(a.get("target_id") or a.get("peer_id") or a.get("id") or "")
            en = a.get("enabled") if isinstance(a.get("enabled"), bool) else None
            return self._format_monitor_state(self.shop_monitor.toggle_peer_target(tid, enabled=en))
        if m in ("shop_monitor_check_peers", "shop_monitor_poll_peers", "shop_monitor_patrol", "monitor_check_peers"):
            tid = str(a.get("target_id") or a.get("peer_id") or "")
            inj = a.get("injected_items") if isinstance(a.get("injected_items"), list) else None
            if a.get("async_job", False):
                return self.start_job(
                    "monitor_check_peers",
                    "同行店铺/达人上新爆款巡检",
                    lambda upd: self._format_monitor_state(
                        self.shop_monitor.check_peer_targets(target_id=tid, injected_items=inj, on_progress=upd)
                    ),
                )
            return self._format_monitor_state(self.shop_monitor.check_peer_targets(target_id=tid, injected_items=inj))
        if m in ("shop_monitor_mark_read", "monitor_mark_read", "peer_monitor_mark_read"):
            vids = a.get("video_ids") if isinstance(a.get("video_ids"), list) else None
            tid = str(a.get("target_id") or a.get("peer_id") or "")
            if tid == "all":
                tid = ""
            return self._format_monitor_state(self.shop_monitor.mark_peer_videos_read(video_ids=vids, target_id=tid))
        if m in ("shop_monitor_delete_videos", "monitor_delete_videos", "peer_monitor_delete_videos"):
            vids_del = a.get("video_ids") if isinstance(a.get("video_ids"), list) else []
            return self._format_monitor_state(
                self.shop_monitor.delete_peer_videos(
                    video_ids=vids_del,
                    clear_all=bool(a.get("clear_all", False)),
                )
            )
        if m in ("shop_monitor_download_videos", "monitor_download_videos"):
            items_in = a.get("items") if isinstance(a.get("items"), list) else []
            if not items_in and isinstance(a.get("video_ids"), list) and a["video_ids"]:
                wanted_vids = {str(x).strip() for x in a["video_ids"] if str(x).strip()}
                all_pvs = self.shop_monitor.get_state().get("peer_videos") or []
                items_in = [
                    pv for pv in all_pvs
                    if str(pv.get("id") or "") in wanted_vids or str(pv.get("video_id") or "") in wanted_vids
                ]
            if a.get("async_job", False):
                return self.start_job(
                    "peer_monitor_download",
                    f"拉取同行无水印原视频 ({len(items_in)} 条)",
                    lambda upd: self._download_peer_monitor_items(items_in, on_progress=upd),
                )
            return self._download_peer_monitor_items(items_in)
        if m == "shop_monitor_verify_file":
            return self.shop_monitor.verify_peer_video_file(
                str(a.get("video_id") or a.get("id") or ""),
                fallback_path=str(a.get("path") or ""),
            )
        if m in ("shop_monitor_save_rule", "shop_monitor_add_rule", "promo_monitor_save_rule", "monitor_save_rule"):
            rule_in = dict(a.get("rule") if isinstance(a.get("rule"), dict) else a)
            p_raw = str(rule_in.get("platform") or "qianchuan").lower()
            p_map = {"qianchuan_global": "qianchuan"}
            rule_in["platform"] = p_map.get(p_raw, p_raw)
            if "matchMode" in rule_in and "match_mode" not in rule_in:
                rule_in["match_mode"] = rule_in["matchMode"]
            act_raw = str(rule_in.get("action") or "pause_plan").lower()
            act_map = {"pause_campaign": "pause_plan", "strong_alert": "alert_only"}
            rule_in["action"] = act_map.get(act_raw, act_raw)
            if "actionValue" in rule_in and "action_value" not in rule_in:
                try:
                    rule_in["action_value"] = float(rule_in["actionValue"] or 0.0)
                except Exception:
                    rule_in["action_value"] = 0.0
            norm_conds = []
            for c_obj in (rule_in.get("conditions") or []):
                if not isinstance(c_obj, dict):
                    continue
                m_key = str(c_obj.get("metric") or "cost").lower()
                if m_key == "net_roi":
                    m_key = "roi"
                op_key = str(c_obj.get("op") or c_obj.get("operator") or "gt").lower()
                try:
                    val_f = float(c_obj.get("value") or 0.0)
                except Exception:
                    val_f = 0.0
                norm_conds.append({"metric": m_key, "op": op_key, "value": val_f})
            if norm_conds:
                rule_in["conditions"] = norm_conds
            return self._format_monitor_state(self.shop_monitor.save_ad_rule(rule_in))
        if m in ("shop_monitor_toggle_rule", "promo_monitor_toggle_rule", "monitor_toggle_rule"):
            rid = str(a.get("rule_id") or a.get("id") or "")
            en = a.get("enabled") if isinstance(a.get("enabled"), bool) else None
            return self._format_monitor_state(self.shop_monitor.toggle_ad_rule(rid, enabled=en))
        if m in ("shop_monitor_delete_rule", "promo_monitor_delete_rule", "monitor_delete_rule"):
            rid = str(a.get("rule_id") or a.get("id") or "")
            return self._format_monitor_state(self.shop_monitor.delete_ad_rule(rid))
        if m in ("shop_monitor_check_rules", "shop_monitor_check_rules_now", "promo_monitor_check_now", "monitor_check_rules", "monitor_run_ad_check"):
            snap = a.get("plans_snapshot") if isinstance(a.get("plans_snapshot"), list) else None
            rid = str(a.get("rule_id") or "")
            manual_pop = bool(a.get("manual", True))
            return self._format_monitor_state(
                self.shop_monitor.evaluate_ad_rules(plans_snapshot=snap, rule_id=rid, auto_pop_login=manual_pop)
            )
        if m in ("shop_monitor_set_scheduler", "shop_monitor_update_scheduler", "promo_monitor_set_scheduler", "monitor_set_schedule", "shop_monitor_start_timer", "shop_monitor_stop_timer"):
            mins = int(a.get("interval_minutes") or a.get("interval_min") or a.get("check_interval_min") or 15)
            if m == "shop_monitor_start_timer":
                auto_run = True
            elif m == "shop_monitor_stop_timer":
                auto_run = False
            else:
                auto_run = bool(a.get("auto_running", a.get("running", a.get("enabled", False))))
            return self._format_monitor_state(self.shop_monitor.set_schedule(interval_minutes=mins, auto_running=auto_run))
        if m in ("shop_monitor_clear_logs", "promo_monitor_clear_logs"):
            return self._format_monitor_state(self.shop_monitor.clear_exec_logs())

        # 8. Smart Remix, Video Illustration, Video Story & JianYing Draft
        if m == "ai_title_variants":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            return self.generate_ai_title_variants(pid, count=int(a.get("count") or 8))
        if m == "fission_copy":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            return self.remix_engine.fission_copywriting(pid, base_copy=str(a.get("base_copy") or ""), count=int(a.get("count") or 10))
        if m in ("produce_remix", "render_preview"):
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st = self.save_settings(a.get("settings") or {}, task_id=tid)
            st = copy.deepcopy(st)
            if m == "render_preview":
                st["batch_count"] = 1
                st["output_dir"] = str(self.store.root / "previews")
                st["prefix"] = "live_preview"
                st["resume_skip_existing"] = False
                st["allow_image_fallback"] = True
                if str(a.get("preview_res") or st.get("preview_res") or "540p") == "540p":
                    st["width"] = max(360, (int(st.get("width", 1080)) // 2 // 2) * 2)
                    st["height"] = max(360, (int(st.get("height", 1920)) // 2 // 2) * 2)
                    st["quality_enhance"] = False
            else:
                st["_recompose_cache_key"] = tid
                if a.get("allow_image_fallback") is not None:
                    st["allow_image_fallback"] = bool(a.get("allow_image_fallback"))
            scripts = a.get("scripts")
            if a.get("async_job", m != "render_preview"):
                return self.start_job("smart_remix", "智能带货混剪批量合成", lambda upd: self.remix_engine.produce_smart_remix(pid, st, scripts=scripts, on_progress=upd))
            res = self.remix_engine.produce_smart_remix(pid, st, scripts=scripts)
            if res.get("outputs"):
                first_mp4 = str(res["outputs"][0])
                res["video_path"] = first_mp4
                res["preview_url"] = Path(first_mp4).resolve().as_uri()
                first_item = (res.get("items") or [{}])[0]
                if first_item.get("captions"):
                    self.store.write("last-captions", first_item["captions"])
            return res
        if m == "illustration_preview_cutaways":
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st = self.get_settings()
            src_v = str(a.get("source_video") or st.get("illustration_source_video") or "")
            return self.remix_engine.preview_illustration_cutaways(
                pid,
                src_v,
                keep_intro_sec=float(a.get("keep_intro_sec") if a.get("keep_intro_sec") is not None else st.get("illustration_keep_intro_sec", 5.0)),
                ratio_pct=int(a.get("ratio_pct") if a.get("ratio_pct") is not None else st.get("illustration_ratio_pct", 75)),
                settings=st,
            )
        if m == "produce_illustration":
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st_patch = dict(a.get("settings") or {})
            if a.get("source_video"):
                st_patch["illustration_source_video"] = a["source_video"]
            if a.get("keep_intro_sec") is not None:
                st_patch["illustration_keep_intro_sec"] = a["keep_intro_sec"]
            if a.get("ratio_pct") is not None:
                st_patch["illustration_ratio_pct"] = a["ratio_pct"]
            if a.get("style"):
                st_patch["illustration_style"] = a["style"]
            st = copy.deepcopy(self.save_settings(st_patch, task_id=tid))
            st["_recompose_cache_key"] = tid
            cnt = int(a.get("count") or st.get("batch_count") or 1)
            if a.get("async_job", True):
                return self.start_job("illustration", "带货视频插画批量合成", lambda upd: self.remix_engine.produce_video_illustration(pid, st, count=cnt, on_progress=upd))
            return self.remix_engine.produce_video_illustration(pid, st, count=cnt)
        if m == "story_generate_3x3_grid":
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st = self.get_settings(tid)
            nar = str(a.get("narration_text") if a.get("narration_text") is not None else st.get("narration_text") or "")

            def _do_grid(_upd: Any = None) -> dict[str, Any]:
                res_g = self.remix_engine.generate_story_3x3_grid(
                    pid,
                    narration_text=nar,
                    persona_preset=str(a.get("persona_preset") or "mom_warm"),
                    scene_preset=str(a.get("scene_preset") or "cozy_home"),
                    custom_instruction=str(a.get("custom_instruction") or ""),
                    preferred_engine=str(a.get("image_engine") or st.get("image_engine") or "auto"),
                    profile_id=str(a.get("profile_id") or ""),
                    _mock_grid_path=str(a.get("_mock_grid_path") or ""),
                )
                self.save_settings(
                    {"story_images": [res_g["grid_path"]], "story_grid_3x3": True, "narration_text": res_g["narration_text"]},
                    task_id=tid,
                )
                return res_g

            if a.get("async_job", True) and not a.get("_mock_grid_path"):
                return self.start_job("story_grid_3x3", "AI生成 9:16 锁脸九宫格故事图", _do_grid)
            return _do_grid()
        if m == "story_redraw_3x3_grid":
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st = self.get_settings(tid)
            gpath = str(a.get("grid_path") or (st.get("story_images") or [""])[0] or "")
            c_idx = int(a["cell_index"]) if a.get("cell_index") is not None else None

            def _do_redraw(_upd: Any = None) -> dict[str, Any]:
                res_r = self.remix_engine.redraw_story_3x3_grid(
                    pid,
                    gpath,
                    cell_index=c_idx,
                    custom_instruction=str(a.get("custom_instruction") or ""),
                    preferred_engine=str(a.get("image_engine") or st.get("image_engine") or "auto"),
                    profile_id=str(a.get("profile_id") or ""),
                    _mock_grid_path=str(a.get("_mock_grid_path") or ""),
                )
                self.save_settings({"story_images": [res_r["grid_path"]], "story_grid_3x3": True}, task_id=tid)
                return res_r

            if a.get("async_job", False):
                return self.start_job("story_grid_redraw", "局部重绘九宫格故事图", _do_redraw)
            return _do_redraw()
        if m == "produce_video_story":
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st_patch = dict(a.get("settings") or {})
            if a.get("intro_video") is not None:
                st_patch["story_intro_video"] = a["intro_video"]
            if a.get("images") is not None:
                st_patch["story_images"] = a["images"]
            if a.get("narration_text") is not None:
                st_patch["narration_text"] = a["narration_text"]
            st = copy.deepcopy(self.save_settings(st_patch, task_id=tid))
            st["_recompose_cache_key"] = tid
            if a.get("async_job", True):
                return self.start_job("video_story", "视频图文运镜合成", lambda upd: self.remix_engine.produce_video_story(pid, st, on_progress=upd))
            return self.remix_engine.produce_video_story(pid, st)
        if m == "task_recompose_output":
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            rid = str(a.get("run_id") or "")
            st_patch = a.get("settings") if isinstance(a.get("settings"), dict) else None
            caps_ov = a.get("captions") if isinstance(a.get("captions"), list) else None
            if rid:
                if isinstance(st_patch, dict) and rid.startswith("cv2_"):
                    st_patch = copy.deepcopy(st_patch)
                    if "clone_keep_ref_bgm" in st_patch:
                        if bool(st_patch.get("clone_keep_ref_bgm")):
                            try:
                                cv2_r = self.clone_v2.get_run(rid)
                                wdir = self.clone_v2._run_work_dir(rid)
                                stem_p = self.clone_v2._extract_ref_instrumental_bgm_stem(
                                    str(cv2_r.get("video_path") or ""),
                                    wdir / "ref_bgm_stem.wav",
                                )
                                if stem_p:
                                    st_patch["bgm_enabled"] = True
                                    st_patch["bgm_path"] = stem_p
                            except Exception:
                                pass
                        else:
                            st_patch["bgm_path"] = ""
                # Scope `st_patch` strictly to this 1:1 Clone run so per-run titles/watermark edits NEVER pollute global `workspace-settings.json`!
                return self.clone_studio.recompose_from_cached_segments(
                    rid,
                    variant_idx=int(a.get("variant_idx") or 0),
                    settings_override=st_patch,
                    edited_captions=caps_ov,
                )
            if st_patch:
                self.save_settings(st_patch, task_id=tid)
            return self.remix_engine.recompose_cached_output(tid, settings_override=st_patch, edited_captions=caps_ov)
        if m == "task_finalize_cleanup":
            tid = str(a.get("task_id") or self.tasks.get_active_task()["id"])
            rid = str(a.get("run_id") or "")
            released_mb = 0.0
            outputs_kept: list[str] = []
            if rid:
                c_res = self.clone_studio.finalize_and_purge_run(rid)
                released_mb += float(c_res.get("released_mb") or 0.0)
                outputs_kept.extend(c_res.get("outputs") or [])
                if rid.startswith("cv2_"):
                    try:
                        cv2_run = self.clone_v2.get_run(rid)
                        if cv2_run.get("output_path") and cv2_run["output_path"] not in outputs_kept:
                            outputs_kept.append(str(cv2_run["output_path"]))
                        cv2_wdir = self.clone_v2._run_work_dir(rid)
                        for sub_cv2 in ("segments", "broll_cutaways", "broll_ref_cells", "ascii_refs", "upscaled"):
                            sd_p = cv2_wdir / sub_cv2
                            if sd_p.is_dir():
                                for f_cv2 in sd_p.rglob("*"):
                                    if f_cv2.is_file():
                                        try:
                                            released_mb += f_cv2.stat().st_size / (1024 * 1024)
                                        except OSError:
                                            pass
                                shutil.rmtree(sd_p, ignore_errors=True)
                    except Exception:
                        pass
            r_res = self.remix_engine.purge_recompose_cache(tid)
            released_mb += float(r_res.get("released_mb") or 0.0)
            for sub in ("render-work", "previews", "auditions", "prepared-audio"):
                d = self.store.root / sub
                if d.is_dir():
                    for f in d.rglob("*"):
                        if f.is_file():
                            try:
                                released_mb += f.stat().st_size / (1024 * 1024)
                            except OSError:
                                pass
                    shutil.rmtree(d, ignore_errors=True)
            return {"ok": True, "task_id": tid, "run_id": rid, "cache_retained": False, "released_mb": round(released_mb, 2), "outputs": outputs_kept}
        if m in ("export_draft", "export_jianying_draft"):
            if str(a.get("run_id") or "").strip().startswith("cv2_"):
                return self.clone_v2.export_clone_v2_jianying_draft(
                    run_id=str(a.get("run_id") or "").strip(),
                    draft_root=str(a.get("draft_root") or "").strip(),
                    auto_detect_jianying=bool(a.get("auto_detect_jianying", True)),
                )
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            st = self.get_settings()
            return self.remix_engine.export_jianying_draft(pid, a.get("plan") or {"settings": st}, st.get("draft_output_dir") or (OUTPUTS / "剪映草稿"))
        if m in ("generate_covers_and_hashtags", "generate_covers"):
            pid = str(a.get("product_id") or self.products.get_active_product()["id"])
            prod = self.products.get_product(pid)
            from .media_engine import render_cover_image
            cov_dir = DATA / "covers"
            cov_dir.mkdir(parents=True, exist_ok=True)
            src_img = ""
            if prod and prod.get("ref_images"):
                src_img = prod["ref_images"][0]["path"]
            elif prod and prod.get("shots"):
                from .media_engine import extract_thumbnail
                src_img = extract_thumbnail(prod["shots"][0]["path"], cov_dir / "shot_base.jpg", 0.5)
            covers = {}
            p_nm_cov = str((prod or {}).get("name") or "").strip()
            title_short = str(a.get("title") or (p_nm_cov[:10] if p_nm_cov else "好物必入"))
            req_aspects = list(a.get("aspects") or ["9:16", "3:4", "4:3", "1:1"])
            if src_img and Path(src_img).is_file():
                for asp in req_aspects:
                    if asp in ASPECTS:
                        safe_tag = asp.replace(":", "x")
                        covers[asp] = str(render_cover_image(src_img, cov_dir / f"cover_{safe_tag}_{pid}.jpg", title_short, asp))
            pts = " · ".join((prod.get("selling_points") or [])[:3]) if prod else ""
            pname = p_nm_cov or "好物"
            post_copy = f"{pname}真的绝了！{pts} #好物推荐 #居家必备 #高性价比 #{re.sub(r'[^0-9A-Za-z\u4e00-\u9fa5]', '', pname)[:8]}"
            return {"ok": True, "covers": covers, "cover_dir": str(cov_dir), "post_copy": post_copy}

        if m == "import_narration_txt":
            raw_txt = str(a.get("text") or "")
            if not raw_txt and a.get("path"):
                tp = Path(str(a["path"]))
                if tp.is_file():
                    raw_txt = tp.read_text(encoding="utf-8", errors="replace")
            blocks = [b.strip() for b in re.split(r"\n\s*\n+", raw_txt) if b.strip()]
            if len(blocks) <= 1:
                blocks = [ln.strip() for ln in raw_txt.splitlines() if ln.strip()]
            sanitized = [auto_sanitize_script(b)[0] for b in blocks[:200]]
            st = self.save_settings({
                "narration_batch_items": sanitized,
                "narration_text": sanitized[0] if sanitized else "",
                "batch_count": max(1, len(sanitized)),
            })
            return {"ok": True, "items": sanitized, "count": len(sanitized), "settings": st}
        if m == "preview_patch_caption":
            idx = int(a.get("index") or 0)
            new_text = str(a.get("text") or "").strip()
            old_text = str(a.get("old_text") or "").strip()
            cues = list(a.get("captions") or self.store.read("last-captions", []) or [])
            if 0 <= idx < len(cues):
                if not old_text:
                    old_text = str(cues[idx].get("text") or "").strip()
                cues[idx]["text"] = new_text
                self.store.write("last-captions", cues)
            st = self.get_settings()
            if old_text and new_text and old_text in str(st.get("narration_text") or ""):
                st = self.save_settings({"narration_text": str(st["narration_text"]).replace(old_text, new_text, 1)})
            video_out = ""
            if a.get("rerender_preview", True):
                try:
                    pid = str(a.get("product_id") or self.products.get_active_product()["id"])
                    prev_st = copy.deepcopy(st)
                    prev_st["batch_count"] = 1
                    prev_st["output_dir"] = str(self.store.root / "previews")
                    prev_st["prefix"] = "live_preview"
                    prev_st["resume_skip_existing"] = False
                    prev_st["allow_image_fallback"] = True
                    prev_st["width"] = max(360, (int(prev_st.get("width", 1080)) // 2 // 2) * 2)
                    prev_st["height"] = max(360, (int(prev_st.get("height", 1920)) // 2 // 2) * 2)
                    prev_st["quality_enhance"] = False
                    r_prev = self.remix_engine.produce_smart_remix(pid, prev_st)
                    if r_prev.get("outputs"):
                        video_out = str(r_prev["outputs"][0])
                except Exception:
                    video_out = ""
            return {"ok": True, "index": idx, "text": new_text, "captions": cues, "video_path": video_out, "settings": st}
        if m == "job_pause":
            jid = str(a.get("job_id") or "")
            with self._lock:
                rec = self._jobs.get(jid)
                if rec:
                    rec["paused"] = not bool(rec.get("paused"))
                    return copy.deepcopy(rec)
            return {"ok": True, "job_id": jid}

        # 9. Jobs, Cache & MCP Info
        if m == "job_status":
            return self.get_job(str(a.get("job_id") or ""))
        if m == "job_list":
            return {"ok": True, "jobs": self.list_jobs()}
        if m == "job_cancel":
            return self.cancel_job(str(a.get("job_id") or ""))
        if m == "mcp_info":
            return self.mcp_info()
        if m in ("clean_temp_cache", "cache_clear"):
            return self.uncut_fission.clear_cache(include_downloads=bool(a.get("include_downloads", False)))
        if m == "telemetry_get_logs":
            return self.get_unified_telemetry_logs(limit=int(a.get("limit") or 160))
        if m == "telemetry_clear_logs":
            return self.clear_unified_telemetry_logs()
        if m in ("log_window_toggle", "log_window_open", "log_window_close", "log_window_status"):
            return {"ok": True, "visible": False, "supported": False}
        if m == "log_window_clear":
            return self.clear_unified_telemetry_logs()

        # 10. Shenji-Replicated Selection Self-Pick Pool, Product Video Insight, ROI, Stickers & Multi-Product Mix
        if m == "radar_sync_ping":
            ov = self.radar_hub.get_external_overlay_status()
            sp_items, _ = self.radar_hub._load_self_picks()
            return {
                "ok": True,
                "sync_revision": ov.get("sync_revision", 0),
                "total_items": len(self.radar_hub._load_items()),
                "self_picks_count": len(sp_items),
                "overlay_status": ov,
                "live_mcp_port": int(self.live_mcp_port) if getattr(self, "live_http_started", False) else 0,
            }
        if m == "self_pick_list":
            return self.radar_hub.self_pick_list(
                source=str(a.get("source") or ""),
                group=str(a.get("group") or ""),
                status=str(a.get("status") or ""),
                keyword=str(a.get("keyword") or ""),
            )
        if m == "self_pick_add":
            prods = a.get("products") if isinstance(a.get("products"), list) else [a]
            return self.radar_hub.self_pick_add(prods, default_group=str(a.get("group") or "默认分组"))
        if m == "self_pick_update":
            pids = list(a.get("pick_ids") or ([a["pick_id"]] if a.get("pick_id") else []))
            return self.radar_hub.self_pick_update(pids, a.get("updates") if isinstance(a.get("updates"), dict) else a)
        if m == "self_pick_delete":
            pids = list(a.get("pick_ids") or ([a["pick_id"]] if a.get("pick_id") else []))
            return self.radar_hub.self_pick_delete(pids)
        if m == "self_pick_manage_group":
            return self.radar_hub.self_pick_manage_group(
                action=str(a.get("action") or "create"),
                name=str(a.get("name") or ""),
                new_name=str(a.get("new_name") or ""),
            )
        if m == "self_pick_export_csv":
            return self.radar_hub.self_pick_export_csv(
                pick_ids=a.get("pick_ids") if isinstance(a.get("pick_ids"), list) else None,
                output_path=str(a.get("output_path") or ""),
            )
        if m == "radar_export_csv":
            return self.radar_hub.radar_export_csv(
                item_ids=a.get("item_ids") if isinstance(a.get("item_ids"), list) else None,
                platform=str(a.get("platform") or ""),
                category=str(a.get("category") or ""),
                keyword=str(a.get("keyword") or ""),
                output_path=str(a.get("output_path") or ""),
            )
        if m == "self_pick_add_by_link":
            return self.radar_hub.self_pick_add_by_link(
                str(a.get("text") or a.get("url") or ""),
                group=str(a.get("group") or "默认分组"),
            )
        if m == "self_pick_search_1688":
            qs = list(a.get("queries") or ([a["query"]] if a.get("query") else []))
            return self.radar_hub.open_1688_sourcing_tabs(
                qs,
                open_browser=bool(a.get("open_browser", False)),
                builtin_controller=self._radar_browser_controller,
            )
        if m in ("radar_search_1688_image", "self_pick_search_1688_image"):
            return self.radar_hub.search_1688_by_image(
                image_path=str(a.get("image_path") or ""),
                image_url=str(a.get("image_url") or a.get("cover_url") or ""),
                video_path=str(a.get("video_path") or ""),
                item_id=str(a.get("item_id") or ""),
                pick_id=str(a.get("pick_id") or ""),
                fallback_keyword=str(a.get("fallback_keyword") or a.get("product_name") or a.get("title") or ""),
                open_browser=bool(a.get("open_browser", True)),
                builtin_controller=self._radar_browser_controller,
            )
        if m == "compass_convert_index":
            from .radar_uncut_hub import convert_compass_index
            return convert_compass_index(
                index_value=a.get("index_value") if a.get("index_value") is not None else a.get("index"),
                kind=str(a.get("kind") or "gmv"),
                unit_price=a.get("unit_price") or a.get("price") or 0.0,
                scale_factor=float(a.get("scale_factor") or 1.0),
            )
        if m == "qianchuan_push_videos":
            v_paths = list(a.get("video_paths") or ([a["video_path"]] if a.get("video_path") else []))
            return self.radar_hub.push_videos_to_qianchuan(
                video_paths=v_paths or None,
                open_browser=bool(a.get("open_browser", True)),
                auto_repair_geometry=bool(a.get("auto_repair_geometry", True)),
                builtin_controller=self._radar_browser_controller,
            )
        if m == "qianchuan_open_cleaner":
            return self.radar_hub.open_qianchuan_waste_cleaner(
                open_browser=bool(a.get("open_browser", True)),
                builtin_controller=self._radar_browser_controller,
            )
        if m == "radar_open_1688_login":
            return self.radar_hub.open_1688_login_window(
                builtin_controller=self._radar_browser_controller,
            )
        if m == "radar_open_product_url":
            return self.radar_hub.open_product_detail_url(
                product_url=str(a.get("product_url") or a.get("url") or ""),
                product_id=str(a.get("product_id") or ""),
                product_name=str(a.get("product_name") or a.get("title") or ""),
                platform=str(a.get("platform") or "buyin"),
                share_url=str(a.get("share_url") or ""),
                aweme_id=str(a.get("aweme_id") or ""),
                builtin_controller=self._radar_browser_controller,
            )
        if m in ("radar_product_insight", "product_insight_videos"):
            return self.radar_hub.product_insight_videos(
                product_id=str(a.get("product_id") or ""),
                product_name=str(a.get("product_name") or ""),
                platform=str(a.get("platform") or "compass"),
                period=str(a.get("period") or "7d"),
                builtin_controller=self._radar_browser_controller,
            )
        if m in ("roi_calculate", "calculate_breakeven_roi"):
            from .shenji_mix_engine import calculate_breakeven_roi
            return calculate_breakeven_roi(a)
        if m in ("sticker_catalog", "list_stickers"):
            from .sticker_engine import ensure_builtin_stickers
            return {"ok": True, **ensure_builtin_stickers()}
        if m in ("sticker_import", "import_custom_stickers"):
            from .sticker_engine import import_custom_stickers
            paths = list(a.get("paths") or ([a["path"]] if a.get("path") else []))
            return import_custom_stickers(paths, category=str(a.get("category") or "ambient"))
        if m in ("sticker_delete", "delete_custom_sticker"):
            from .sticker_engine import delete_custom_sticker
            return delete_custom_sticker(str(a.get("sticker_id") or a.get("id") or ""))
        if m == "shenji_mix_save_project":
            from .shenji_mix_engine import save_shenji_mix_project
            return save_shenji_mix_project(a, target_path=str(a.get("target_path") or ""))
        if m == "shenji_mix_load_project":
            from .shenji_mix_engine import load_shenji_mix_project
            return load_shenji_mix_project(str(a.get("path") or a.get("file_path") or ""))
        if m == "shenji_mix_run":
            from .shenji_mix_engine import run_shenji_multi_product_mix

            def _do_sj_mix(upd: Any = None, cancel_chk: Any = None) -> dict[str, Any]:
                def _prog(pct: int, msg: str) -> None:
                    if callable(upd):
                        try:
                            upd({"progress": pct, "phase": msg})
                        except TypeError:
                            upd(pct, msg)

                return run_shenji_multi_product_mix(
                    a,
                    store=self.store,
                    progress_cb=_prog,
                    is_cancelled=cancel_chk,
                )

            if a.get("async_job", False):
                return self.start_job("shenji_mix", "多商品极速混剪 · 贴纸与人脸遮挡", lambda upd: _do_sj_mix(upd))
            return _do_sj_mix()
        if m == "watermark_preview_frame":
            from .shenji_mix_engine import extract_watermark_preview_frame
            return extract_watermark_preview_frame(
                str(a.get("video_path") or a.get("path") or ""),
                time_sec=float(a.get("time_sec") or 1.0),
            )
        if m == "watermark_remove_batch":
            from .shenji_mix_engine import remove_box_watermarks_batch

            def _do_wm_rm(upd: Any = None) -> dict[str, Any]:
                def _prog(pct: int, msg: str) -> None:
                    if callable(upd):
                        try:
                            upd({"progress": pct, "phase": msg})
                        except TypeError:
                            upd(pct, msg)

                return remove_box_watermarks_batch(a, progress_cb=_prog)

            if a.get("async_job", False):
                return self.start_job("watermark_remove", "多区域框选智能去水印", _do_wm_rm)
            return _do_wm_rm()
        if m in ("material_health_inspect", "inspect_materials_health"):
            from .shenji_mix_engine import inspect_materials_health
            paths = list(a.get("paths") or a.get("video_paths") or ([a["path"]] if a.get("path") else []))
            return inspect_materials_health(paths)
        if m in ("material_health_fix", "fix_materials_for_qianchuan"):
            from .shenji_mix_engine import fix_materials_for_qianchuan

            paths = list(a.get("paths") or a.get("video_paths") or ([a["path"]] if a.get("path") else []))
            fit_m = str(a.get("fit_mode") or "blur")
            out_d = str(a.get("output_dir") or a.get("out_dir") or "")

            def _do_qc_fix(upd: Any = None) -> dict[str, Any]:
                def _prog(pct: int, msg: str) -> None:
                    if callable(upd):
                        try:
                            upd({"progress": pct, "phase": msg})
                        except TypeError:
                            upd(pct, msg)

                return fix_materials_for_qianchuan(paths, fit_mode=fit_m, output_dir=out_d, progress_cb=_prog)

            if a.get("async_job", False):
                return self.start_job("material_health_fix", "千川投流素材一键修复为 1080×1920 标准规格", _do_qc_fix)
            return _do_qc_fix()

        # 10b. Smart Video Keyframe Extractor (`爆款视频抽图` -> `video_frames_*`)
        if m == "video_frames_extract":
            from .video_frames_engine import extract_smart_video_frames

            v_paths = list(a.get("video_paths") or a.get("paths") or ([a["path"]] if a.get("path") else []))
            n_fpv = int(a.get("frames_per_video") if a.get("frames_per_video") is not None else 9)
            rm_wm = bool(a.get("remove_watermark", True))
            rm_sub = bool(a.get("remove_subtitles", False))
            out_d = str(a.get("out_dir") or a.get("output_dir") or "")

            def _do_vf(upd: Any = None) -> dict[str, Any]:
                def _prog(pct: int, msg: str) -> None:
                    if callable(upd):
                        try:
                            upd({"progress": pct, "phase": msg})
                        except TypeError:
                            upd(pct, msg)

                return extract_smart_video_frames(
                    v_paths,
                    frames_per_video=n_fpv,
                    remove_watermark=rm_wm,
                    remove_subtitles=rm_sub,
                    out_dir=out_d or None,
                    progress_cb=_prog,
                )

            if a.get("async_job", False):
                return self.start_job("video_frames_extract", "爆款视频智能去重抽图与无痕擦字", _do_vf)
            return _do_vf()
        if m == "video_frames_delete":
            from .config import OUTPUTS as _OUT_ROOT

            img_paths = list(a.get("image_paths") or a.get("paths") or [])
            deleted = 0
            safe_root = (_OUT_ROOT / "视频智能抽图").resolve()
            for ip in img_paths:
                p = Path(str(ip or "").strip())
                if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                    try:
                        rp = p.resolve()
                        if safe_root in rp.parents or rp.parent.is_dir():
                            rp.unlink(missing_ok=True)
                            deleted += 1
                    except OSError:
                        pass
            return {"ok": True, "deleted": deleted}
        if m == "video_frames_save_to_product":
            img_paths = [str(x).strip() for x in (a.get("image_paths") or []) if str(x).strip() and Path(str(x).strip()).is_file()]
            if not img_paths:
                raise ValueError("请先勾选至少 1 张需要存入商品库的抽图")
            pid = str(a.get("product_id") or "").strip()
            listing = self.products.list_products()
            if not pid:
                pid = str(listing.get("active_product_id") or "")
            if not pid and listing.get("items"):
                pid = str(listing["items"][0].get("id") or "")
            if not pid:
                created = self.products.create_product("抽图提取商品", ref_images=img_paths)
                return {"ok": True, "product_id": created["id"], "product_name": created["name"], "saved_count": len(img_paths)}
            updated = self.products.add_reference_images(
                pid,
                img_paths,
                role="product",
                img_role=str(a.get("img_role") or "feature"),
            )
            return {"ok": True, "product_id": updated["id"], "product_name": updated.get("name", ""), "saved_count": len(img_paths)}

        # 10c. Dual-Track Video Compliance Scanner & Mute/Beep/Blur Exporter (`video_compliance_*`)
        if m == "video_compliance_lexicon":
            from .video_compliance_engine import get_compliance_lexicon

            lex = get_compliance_lexicon(self.store, include_homophones=bool(a.get("homophones", True)))
            lex.pop("rules_map", None)
            return lex
        if m == "video_compliance_save_words":
            from .video_compliance_engine import save_custom_banned_words

            return save_custom_banned_words(
                self.store,
                words_input=a.get("words") if a.get("words") is not None else str(a.get("text") or ""),
                mode=str(a.get("mode") or "append"),
            )
        if m == "video_compliance_scan":
            from .video_compliance_engine import scan_videos_compliance

            v_paths = list(a.get("video_paths") or a.get("paths") or ([a["path"]] if a.get("path") else []))
            sc_mode = str(a.get("scope") or "both")
            homo = bool(a.get("homophones", True))

            def _do_vc_scan(upd: Any = None) -> dict[str, Any]:
                def _prog(pct: int, msg: str) -> None:
                    if callable(upd):
                        try:
                            upd({"progress": pct, "phase": msg})
                        except TypeError:
                            upd(pct, msg)

                return scan_videos_compliance(
                    v_paths,
                    scope=sc_mode,
                    homophones=homo,
                    store=self.store,
                    voice_hub=self.voice_hub,
                    progress_cb=_prog,
                )

            if a.get("async_job", False):
                return self.start_job("video_compliance_scan", "视频违规词语音+画面双轨扫描", _do_vc_scan)
            return _do_vc_scan()
        if m == "video_compliance_export":
            from .video_compliance_engine import export_compliance_repaired_video

            return export_compliance_repaired_video(
                str(a.get("video_path") or a.get("path") or ""),
                hits=list(a.get("hits") or []),
                out_dir=a.get("out_dir") or a.get("output_dir") or None,
            )
        if m == "video_compliance_export_batch":
            from .video_compliance_engine import export_compliance_repaired_batch

            batch_items = list(a.get("items") or [])
            out_d_b = a.get("out_dir") or a.get("output_dir") or None
            return export_compliance_repaired_batch(batch_items, out_dir=out_d_b)

        # 11. AutoClip Dual-Engine Smart Slicer, Dual-Taxonomy Clip Library & Shuffle Remix (`auto_clip_*`)
        if m == "auto_clip_probe_sources":
            v_paths = list(a.get("video_paths") or a.get("paths") or ([a["path"]] if a.get("path") else []))
            return self.auto_clip.probe_sources(
                video_paths=v_paths,
                folder_path=str(a.get("folder_path") or a.get("folder") or ""),
            )
        if m in ("auto_clip_state", "auto_clip_list"):
            return self.auto_clip.get_state(
                scope=str(a.get("scope") or "product"),
                product_id=str(a.get("product_id") or ""),
                slot_filter=str(a.get("slot_filter") or a.get("slot") or "all"),
                shot_type_filter=str(a.get("shot_type_filter") or a.get("shot_type") or "all"),
                source_filter=str(a.get("source_filter") or a.get("source_id") or "all"),
                keyword=str(a.get("keyword") or ""),
            )
        if m == "auto_clip_slice":
            v_paths = list(a.get("video_paths") or a.get("paths") or ([a["path"]] if a.get("path") else []))

            def _do_ac_slice(upd: Any = None) -> dict[str, Any]:
                def _chk_cancel() -> bool:
                    if callable(upd):
                        upd({})
                    return False

                return self.auto_clip.slice_videos(
                    video_paths=v_paths,
                    folder_path=str(a.get("folder_path") or a.get("folder") or ""),
                    scope=str(a.get("scope") or "product"),
                    product_id=str(a.get("product_id") or ""),
                    engine_mode=str(a.get("engine_mode") or "hybrid"),
                    min_clip_sec=float(a.get("min_clip_sec") or 1.2),
                    max_clip_sec=float(a.get("max_clip_sec") or 7.5),
                    mad_threshold=float(a.get("mad_threshold") or 24.0),
                    trim_edge_sec=float(a.get("trim_edge_sec") if a.get("trim_edge_sec") is not None else 0.08),
                    drop_platform_outro=bool(a.get("drop_platform_outro", True)),
                    smart_portrait_crop=bool(a.get("smart_portrait_crop", False)),
                    run_ocr=bool(a.get("run_ocr", True)),
                    on_progress=upd,
                    is_cancelled=_chk_cancel if callable(upd) else None,
                )

            if a.get("async_job", False):
                return self.start_job("auto_clip_slice", "双引擎智能自动切片与分类入库", _do_ac_slice)
            return _do_ac_slice()
        if m == "auto_clip_update":
            return self.auto_clip.update_clip(
                str(a.get("clip_id") or a.get("id") or ""),
                scope=str(a.get("scope") or "product"),
                product_id=str(a.get("product_id") or ""),
                slot=a.get("slot"),
                shot_type=a.get("shot_type"),
                transcript=a.get("transcript"),
            )
        if m in ("auto_clip_delete", "auto_clip_clear"):
            c_ids = list(a.get("clip_ids") or ([a["clip_id"]] if a.get("clip_id") else []))
            return self.auto_clip.delete_clips(
                clip_ids=c_ids or None,
                scope=str(a.get("scope") or "product"),
                product_id=str(a.get("product_id") or ""),
                clear_all=bool(a.get("clear_all", m == "auto_clip_clear")),
            )
        if m == "auto_clip_sync_shots":
            c_ids = list(a.get("clip_ids") or [])
            return self.auto_clip.sync_clips_to_product_shots(
                clip_ids=c_ids or None,
                scope=str(a.get("scope") or "product"),
                product_id=str(a.get("product_id") or ""),
                target_product_id=str(a.get("target_product_id") or ""),
            )
        if m == "auto_clip_preview_shuffle":
            return self.auto_clip.preview_shuffle_plan(
                clip_ids=list(a.get("clip_ids") or []) or None,
                scope=str(a.get("scope") or "product"),
                product_id=str(a.get("product_id") or ""),
                shuffle_rule=str(a.get("shuffle_rule") or "odd_even"),
                variant_count=int(a.get("variant_count") or 1),
                lock_first_clip=bool(a.get("lock_first_clip", False)),
                lock_last_clip=bool(a.get("lock_last_clip", False)),
                seed=int(a["seed"]) if a.get("seed") is not None else None,
                custom_indices=a.get("custom_indices") if isinstance(a.get("custom_indices"), list) else None,
            )
        if m == "auto_clip_generate_script":
            return self.auto_clip.generate_selling_script(
                scope=str(a.get("scope") or "product"),
                product_id=str(a.get("product_id") or ""),
                clip_ids=list(a.get("clip_ids") or []) or None,
                target_duration_sec=float(a.get("target_duration_sec") or 15.0),
                selling_focus=str(a.get("selling_focus") or ""),
            )
        if m == "auto_clip_clear_outputs":
            return self.auto_clip.clear_outputs(
                scope=str(a.get("scope") or "product"),
                product_id=str(a.get("product_id") or ""),
            )
        if m == "auto_clip_run_shuffle":
            def _do_ac_shuffle(upd: Any = None) -> dict[str, Any]:
                def _chk_cancel() -> bool:
                    if callable(upd):
                        upd({})
                    return False

                return self.auto_clip.run_shuffle_produce(
                    clip_ids=list(a.get("clip_ids") or []) or None,
                    video_paths=list(a.get("video_paths") or a.get("paths") or []) or None,
                    scope=str(a.get("scope") or "product"),
                    product_id=str(a.get("product_id") or ""),
                    shuffle_rule=str(a.get("shuffle_rule") or "odd_even"),
                    variant_count=int(a.get("variant_count") or 1),
                    lock_first_clip=bool(a.get("lock_first_clip", False)),
                    lock_last_clip=bool(a.get("lock_last_clip", False)),
                    custom_indices=a.get("custom_indices") if isinstance(a.get("custom_indices"), list) else None,
                    audio_mode=str(a.get("audio_mode") or "reuse_original"),
                    reuse_submode=str(a.get("reuse_submode") or "av_sync"),
                    narration_text=str(a.get("narration_text") or ""),
                    voice_provider=str(a.get("voice_provider") or "auto_qwen_or_edge"),
                    voice_id=str(a.get("voice_id") or "zh-CN-XiaoxiaoNeural"),
                    rate_pct=int(a.get("rate_pct") if a.get("rate_pct") is not None else 15),
                    burn_subtitles=bool(a.get("burn_subtitles", True)),
                    subtitle_preset=str(a.get("subtitle_preset") or "ecom_yellow"),
                    aspect=str(a.get("aspect") or "9:16"),
                    fit_mode=str(a.get("fit_mode") or "blur"),
                    qianchuan_auto_fit=bool(a.get("qianchuan_auto_fit", True)),
                    dedup_enhanced=bool(a.get("dedup_enhanced", False)),
                    real_camera_gps_enabled=bool(a.get("real_camera_gps_enabled", False)),
                    dynamic_breath_enabled=bool(a.get("dynamic_breath_enabled", False)),
                    wave_feather_frame_enabled=bool(a.get("wave_feather_frame_enabled", False)),
                    ab_ghost_enabled=bool(a.get("ab_ghost_enabled", False)),
                    ab_bgm_enabled=bool(a.get("ab_bgm_enabled", False)),
                    ab_bgm_volume=float(a.get("ab_bgm_volume") if a.get("ab_bgm_volume") is not None else 0.10),
                    output_dir=str(a.get("output_dir") or a.get("out_dir") or ""),
                    prefix=str(a.get("prefix") or "切片重组"),
                    seed=int(a["seed"]) if a.get("seed") is not None else None,
                    on_progress=upd,
                    is_cancelled=_chk_cancel if callable(upd) else None,
                )

            if a.get("async_job", False):
                return self.start_job("auto_clip_shuffle", "切片打乱重组与双音频防重导出", _do_ac_shuffle)
            return _do_ac_shuffle()

        raise ValueError(f"未知的接口方法：{m}")
