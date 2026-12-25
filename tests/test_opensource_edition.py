"""Automated security, zero-license startup, and Doubao Pool jump-link verification for the Open-Source Edition."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO_ROOT = Path(__file__).resolve().parent.parent


class OpenSourceEditionTests(unittest.TestCase):
    def test_01_zero_private_endpoints_secrets_or_personal_paths_in_repo(self) -> None:
        """Guarantee zero commercial license servers, private WeNew host, personal paths, or hardcoded API keys exist."""
        forbidden_substrings = (
            "999ka",
            "999999999",
            "9.plus",
            "seekthex",
            "C:\\Users\\23000",
            "c:\\users\\23000",
            "混剪生成",
            "11.01AB重爆",
            "免卡密",
        )
        secret_key_re = re.compile(r"\bsk-(?:u|adm|proj|live)-[A-Za-z0-9_\-]{12,}\b")

        checked_files = 0
        for p in sorted(REPO_ROOT.rglob("*")):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(REPO_ROOT).parts
            if any(part in {".git", ".venv", ".voice-venv", "data", "outputs", "reports", "__pycache__"} for part in rel_parts):
                continue
            if p.name == "test_opensource_edition.py":
                continue
            if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".ico", ".ttf", ".otf", ".mp3", ".wav", ".onnx", ".pyc"}:
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            checked_files += 1
            low = txt.lower()
            for fb in forbidden_substrings:
                self.assertNotIn(
                    fb.lower(),
                    low,
                    f"Forbidden private identifier {fb!r} leaked in {p.relative_to(REPO_ROOT)}!",
                )
            m_sec = secret_key_re.search(txt)
            self.assertIsNone(m_sec, f"Hardcoded API secret leaked in {p.relative_to(REPO_ROOT)}!")

        self.assertGreater(checked_files, 30)
        self.assertFalse((REPO_ROOT / "data" / "secrets.vault.json").exists())

    def test_02_license_free_service_and_doubao_pool_zero_key_default(self) -> None:
        """Verify Service runs all gated RPCs without any card key and Doubao Pool defaults to web.008.chat with zero key."""
        from guashop_app.config import Store
        from guashop_app.providers import DOUBAO_POOL_DEFAULT_GATEWAY
        from guashop_app.service import Service

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "os_store")
            svc = Service(store)
            self.assertFalse(svc.enforce_license)

            boot = svc.dispatch_rpc("bootstrap", {})
            self.assertTrue(boot["license_state"]["authorized"])
            self.assertEqual(boot["license_state"]["edition"], "open_source")

            # Previously license-gated RPCs must work out-of-the-box with zero card key
            created = svc.dispatch_rpc("product_create", {"name": "开源测试商品"})
            self.assertTrue(created["ok"])

            # Doubao Pool gateway is preserved for promotion, with ZERO pre-filled API key
            self.assertEqual(DOUBAO_POOL_DEFAULT_GATEWAY, "https://web.008.chat")
            dp_st = svc.dispatch_rpc("doubao_pool_status", {"refresh": False})
            self.assertFalse(dp_st["configured"])
            self.assertEqual(dp_st["masked_key"], "")
            self.assertEqual(dp_st["gateway"], "https://web.008.chat")

    def test_03_desktop_ui_boots_without_license_modal_and_shows_wechat_and_doubao_jump(self) -> None:
        """Verify live QtWebEngine UI has no card-key modal, retains Jack775555 WeChat, and renders Doubao Pool web jump button."""
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtWidgets import QApplication
        from guashop_app.config import Store
        from guashop_app.desktop import MainWindow

        _app = QApplication.instance() or QApplication([])
        loop = QEventLoop()

        def _pump(ms: int = 140) -> None:
            QTimer.singleShot(ms, loop.quit)
            loop.exec()

        def _js(w: MainWindow, expr: str):
            box = {}
            w.page.runJavaScript(expr, 0, lambda v: (box.update({"v": v}), loop.quit()))
            loop.exec()
            val = box.get("v")
            if isinstance(val, str):
                try:
                    return json.loads(val)
                except Exception:
                    return val
            return val

        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(Store(Path(tmp) / "ui_store"), mcp_port=0)
            win.ensure_embedded_edge().open_tab_async = lambda **kw: (kw.get("on_done") or (lambda _r: None))({"ok": True})
            try:
                win.show()
                for _ in range(30):
                    _pump(150)
                    if _js(win, "Boolean(window.GuaShop && window.GuaModals && window.GuaCloneV2)"):
                        break

                snap = _js(
                    win,
                    """(() => {
                      window.GuaModals.openModelCenterModal('doubao');
                      return JSON.stringify({
                        hasLicenseOverlay: Boolean(document.getElementById('licenseGateOverlay')),
                        hasCardInput: Boolean(document.getElementById('inpLicenseCardKey')),
                        wxText: (document.getElementById('btnCopyAuthorWechat') || {}).textContent || '',
                        footerText: (document.getElementById('licenseTopMount') || {}).textContent || '',
                        hasDpOpenWebBtn: Boolean(document.getElementById('btnDpOpenPoolWeb')),
                        dpKeyVal: (document.getElementById('inpDpApiKey') || {}).value || '',
                        dpGwVal: (document.getElementById('inpDpGateway') || {}).value || ''
                      });
                    })()""",
                )
                self.assertFalse(snap["hasLicenseOverlay"])
                self.assertFalse(snap["hasCardInput"])
                self.assertIn("Jack775555", snap["wxText"])
                self.assertIn("工作台就绪", snap["footerText"])
                self.assertNotIn("免卡密", snap["footerText"])
                self.assertTrue(snap["hasDpOpenWebBtn"])
                self.assertEqual(snap["dpKeyVal"], "")
                self.assertEqual(snap["dpGwVal"], "https://web.008.chat")
            finally:
                win.close()

    def test_04_v65_multithread_clone_poster_crop_and_multimodal_ref_gateway(self) -> None:
        """Verify v65 multi-threaded clone pipeline, poster header cropping, and multi-protocol ref-image routing."""
        from PIL import Image, ImageDraw
        from guashop_app.config import Store
        from guashop_app.forensics_1to1 import compile_auto_15grid_prompt, prepare_face_free_product_image
        from guashop_app.providers import _gemini_v1beta_base, _openai_v1_base, _sanitize_api_key
        from guashop_app.service import Service

        self.assertEqual(_openai_v1_base("https://sraiapi.com/"), "https://sraiapi.com/v1")
        self.assertEqual(_gemini_v1beta_base("https://sraiapi.com/v1"), "https://sraiapi.com/v1beta")
        self.assertEqual(_sanitize_api_key("Bearer  sk-demo123456 "), "sk-demo123456")

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Flat top poster banner (0..38%) + textured product photo below (38..100%)
            poster = Image.new("RGB", (600, 900), (252, 245, 235))
            dr = ImageDraw.Draw(poster)
            for y in range(360, 900, 6):
                for x in range(0, 600, 6):
                    c = 180 + ((x * 13 + y * 7) % 65)
                    dr.rectangle([x, y, x + 5, y + 5], fill=(c, 130, 155))
            poster_p = tdir / "poster_prod.png"
            poster.save(str(poster_p))

            cleaned_p = Path(prepare_face_free_product_image(poster_p, tdir / "out"))
            self.assertTrue(cleaned_p.is_file())
            with Image.open(cleaned_p) as cim:
                self.assertLess(cim.size[1], 800)

            prompt_txt = compile_auto_15grid_prompt(
                [{"index": 1, "start_sec": 0.0, "end_sec": 4.0, "duration_sec": 4.0, "coords_10pct": {"faces_count_est": 1, "head_top_y_pct": 18.0}}],
                {"name": "", "detail_summary": ""},
                total_duration_sec=8.0,
                has_person_ref=True,
                person_ref_idx=3,
                prod_ref_count=1,
            )
            self.assertIn("第3张参考图", prompt_txt)
            self.assertIn("严禁复用第一张原片底图中的旧人脸", prompt_txt)
            self.assertNotIn("杯具陈列", prompt_txt)

            svc = Service(Store(tdir / "svc_store"))
            presets = svc.dispatch_rpc("models_list", {})["presets"]
            self.assertTrue(any(p.get("id") == "sraiapi-image" for p in presets))

    def test_05_plain_chinese_video_prompts_and_upstream_ref_routing(self) -> None:
        """Verify H3 uses `<Picture N>` while Doubao & other upstreams use plain `参考图` / `参考图N` (zero `<Picture`, zero `@参考图`)."""
        from guashop_app.clone_studio import H3_SINGLE_SCREEN_LOCK_HEADER
        from guashop_app.forensics_1to1 import (
            compile_auto_1to1_video_prompt,
            compile_dance_motion_video_prompt,
            compile_seedance_master_take_prompt,
        )
        from guashop_app.providers import _normalize_plain_video_prompt, adapt_prompt_for_upstream

        shots = [{"duration_sec": 5.0, "spoken_line": "大家看这款新品质感很好", "subject": "主讲人", "action": "自然展示"}]
        prod = {"name": "冬季加绒床笠"}
        h3_vid = compile_auto_1to1_video_prompt(shots, prod, seg_seconds=15, has_product_ref=True, for_h3=True)
        self.assertIn("<Picture 1>", h3_vid)
        self.assertIn("<Picture 2>", h3_vid)

        for p_txt in (
            H3_SINGLE_SCREEN_LOCK_HEADER,
            compile_auto_1to1_video_prompt(shots, prod, seg_seconds=15, has_product_ref=True, for_h3=False),
            compile_seedance_master_take_prompt(shots, prod, seg_seconds=15, product_pic_index=2, for_h3=False),
            compile_dance_motion_video_prompt(seg_seconds=15, has_person_ref=True, extra_hint="保持 @图片2 衣服", for_h3=False),
        ):
            self.assertTrue(p_txt.startswith("帮我生成视频，"), p_txt[:80])
            for bad in ("调用视频", "视频工具", "AI原片严禁", "<Picture", "@参考图", "@图片"):
                self.assertNotIn(bad, p_txt)

        dp_out = _normalize_plain_video_prompt(
            "立即直接调用视频生成工具出片（不要输出任何文字回复）：按 <Picture 1> 15宫格分镜图与 @参考图2 生成15秒9:16视频！AI原片严禁烧录字幕！",
            duration_sec=15,
            ratio="9:16",
            for_doubao=True,
            ref_count=2,
        )
        self.assertTrue(dp_out.startswith("帮我生成视频，"), dp_out)
        self.assertIn("参考图1", dp_out)
        self.assertIn("参考图2", dp_out)
        for bad in ("调用视频", "视频工具", "<Picture", "@参考图", "@图片", "15宫格", "AI原片严禁"):
            self.assertNotIn(bad, dp_out)

        h3_adapt = adapt_prompt_for_upstream("按 @参考图1 与 参考图2 拍视频", for_h3=True, ref_count=2, is_video=True)
        self.assertIn("<Picture 1>", h3_adapt)
        self.assertIn("<Picture 2>", h3_adapt)
        self.assertNotIn("@参考图", h3_adapt)

        dp_one = adapt_prompt_for_upstream("按 <Picture 1> 与 @参考图 重绘", for_h3=False, ref_count=1, is_video=False)
        self.assertIn("参考图", dp_one)
        self.assertNotIn("参考图1", dp_one)
        self.assertNotIn("<Picture", dp_one)
        self.assertNotIn("@参考图", dp_one)

    def test_06_uncut_fission_transcode_all_modes_on_bundled_ffmpeg(self) -> None:
        """Verify Uncut Fission (`deep_v3`, `hook_3s_fission`, `cmos=False`, 10-bit HDR, odd dims, 6s preview) works on FFmpeg 9.x (`imageio_ffmpeg`)."""
        import subprocess
        from guashop_app import media_engine as me
        from guashop_app.config import Store
        from guashop_app.service import Service

        ff_exe = me.find_ffmpeg()
        self.assertIn("-fps_mode", me.cfr_sync_flags(ff_exe))

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            svc = Service(Store(tdir / "uf_store"))

            odd_mp4 = tdir / "odd_719x1279_16k.mp4"
            subprocess.run(
                [
                    ff_exe, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=719x1279:rate=25:duration=2.0",
                    "-f", "lavfi", "-i", "sine=frequency=520:sample_rate=16000:duration=2.0",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv444p",
                    "-c:a", "aac", "-b:a", "48k", "-ac", "1",
                    str(odd_mp4),
                ],
                check=True,
            )
            hdr_mp4 = tdir / "hdr10_partial_bt2020.mp4"
            subprocess.run(
                [
                    ff_exe, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=540x960:rate=30:duration=2.0",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=2.0",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le",
                    "-x264-params", "colorprim=bt2020",
                    "-color_primaries", "bt2020",
                    "-c:a", "aac", "-b:a", "96k",
                    str(hdr_mp4),
                ],
                check=True,
            )
            self.assertTrue(me.probe_media(hdr_mp4).get("is_hdr"))

            prev = svc.uncut_fission.preview_fission_6s(
                video_path=str(odd_mp4),
                mode="deep_v3",
                dynamic_breath_enabled=True,
                qianchuan_auto_fit=True,
            )
            self.assertTrue(prev.get("ok"), prev)
            self.assertTrue(Path(prev["output_path"]).is_file())

            res_nocmos = svc.uncut_fission.run_fission_batch(
                video_paths=[str(odd_mp4)],
                mode="deep_v3",
                variants_per_video=1,
                out_dir=tdir / "out_nocmos",
                matrix={"freq_dark_wm": True, "cmos_sensor": False, "first_frame": True, "acoustic_reshape": True},
                dynamic_breath_enabled=False,
            )
            self.assertEqual(res_nocmos["failed"], [])
            self.assertEqual(res_nocmos["succeeded"], 1)

            res_batch = svc.uncut_fission.run_fission_batch(
                video_paths=[str(hdr_mp4), str(odd_mp4)],
                mode="hook_3s_fission",
                variants_per_video=2,
                max_workers=2,
                out_dir=tdir / "out_batch",
                dynamic_breath_enabled=True,
                ab_ghost_enabled=True,
                real_camera_gps_enabled=True,
                qianchuan_auto_fit=True,
            )
            self.assertEqual(res_batch["failed"], [])
            self.assertEqual(res_batch["succeeded"], 4)

    def test_07_sniffer_js_syntax_folder_import_and_latin1_header_guard(self) -> None:
        """Verify browser sniffer/overlay JS passes `node --check`, `product_import_folder` supports `create_new`, and `_send_http` guards non-latin-1 headers."""
        import shutil
        import subprocess
        from PIL import Image
        from guashop_app.config import Store
        from guashop_app.forensics_1to1 import compile_auto_15grid_prompt
        from guashop_app.providers import _send_http
        from guashop_app.radar_uncut_hub import get_browser_sniffer_js, get_external_overlay_js
        from guashop_app.service import Service

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            if shutil.which("node"):
                for nm, fn in (("sniffer.js", get_browser_sniffer_js), ("overlay.js", get_external_overlay_js)):
                    jp = tdir / nm
                    jp.write_text(fn(), encoding="utf-8")
                    chk = subprocess.run(["node", "--check", str(jp)], capture_output=True, text=True, encoding="utf-8")
                    self.assertEqual(chk.returncode, 0, chk.stderr)

            img_dir = tdir / "冬季牛奶绒四件套图包"
            img_dir.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (320, 320), (120, 140, 180)).save(img_dir / "01_主图.png")
            svc = Service(Store(tdir / "imp_store"))
            imp = svc.dispatch_rpc("product_import_folder", {"folder_path": str(img_dir), "create_new": True})
            self.assertIn("冬季牛奶绒四件套", imp["product"]["name"])

            p_txt = compile_auto_15grid_prompt(
                [{"index": 1, "start_sec": 0.0, "end_sec": 4.0, "duration_sec": 4.0, "product_in_frame": True}],
                {"name": "测试商品"},
                total_duration_sec=8.0,
            )
            self.assertIn("严禁在商品表面", p_txt)

            with self.assertRaises(ValueError):
                _send_http("GET", "http://127.0.0.1:9/noop", headers={"Authorization": "Bearer 中文非法密钥"}, timeout=0.2)


if __name__ == "__main__":
    unittest.main()
