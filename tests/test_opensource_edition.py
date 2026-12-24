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


if __name__ == "__main__":
    unittest.main()
