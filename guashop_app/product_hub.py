"""Single-SKU Product Shelf & 6-Slot E-Commerce Semantic Shot Library (`product_hub.py`).

Enforces strict SKU isolation: each product owns its own reference images (front, back, detail,
active-state, wearing scale), persona/scene anchors, selling-point lexicon, and 6-slot shot pool:
  01 `hook`     — 开头钩子 (First 3s visual shock / scroll stopper)
  02 `pain`     — 痛点放大 (Relatable problem / discomfort close-up)
  03 `doubt`    — 反面质疑 (Bad-case competitor comparison / common skepticism)
  04 `solution` — 方案演示 (Core product mechanism, close-up feature demo)
  05 `proof`    — 信任背书 (Durability test, measurement, real-life proof)
  06 `cta`      — 结尾CTA  (Multi-pack bundle showcase, cart callout)
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shutil
import uuid
from typing import Any

from .config import DATA, IMAGE_EXTS, SIX_SLOTS, SLOT_IDS, SLOT_LABELS, VIDEO_EXTS, Store, now_iso

SLOT_KEYWORD_HINTS: dict[str, tuple[str, ...]] = {
    "hook": ("开头", "钩子", "最怕", "注意", "别买", "摔", "突然", "第一眼", "震惊", "hook"),
    "pain": ("痛点", "冻", "疼", "麻烦", "难受", "发僵", "冷", "酸", "烦", "困扰", "pain"),
    "doubt": ("普通", "劣质", "以前", "传统", "质疑", "湿透", "打滑", "不耐用", "踩坑", "智商税", "doubt"),
    "solution": ("开机", "档", "发热", "控温", "材质", "方案", "升级", "核心", "演示", "加绒", "功能", "solution"),
    "proof": ("实测", "防滑", "防水", "防泼水", "测试", "触屏", "扫码", "续航", "耐磨", "好评", "背书", "proof"),
    "cta": ("下单", "左下角", "小黄车", "购物车", "带两双", "带一套", "带回去", "划算", "活动", "拍一发", "cta"),
}


def classify_slot_by_text(text: str, *, position_ratio: float = 0.5) -> tuple[str, list[str]]:
    """Deterministically classify a shot description/subtitle into one of the 6 e-commerce slots + keywords."""
    clean = str(text or "").strip()
    extracted_kw = extract_selling_keywords(clean)
    best_slot = ""
    best_score = 0
    for slot_id, hints in SLOT_KEYWORD_HINTS.items():
        score = sum(2 if h in clean.lower() else 0 for h in hints)
        if score > best_score:
            best_score = score
            best_slot = slot_id
    if best_slot:
        return best_slot, extracted_kw
    # Fallback by narrative timeline position
    if position_ratio <= 0.14:
        return "hook", extracted_kw
    if position_ratio <= 0.28:
        return "pain", extracted_kw
    if position_ratio <= 0.40:
        return "doubt", extracted_kw
    if position_ratio <= 0.72:
        return "solution", extracted_kw
    if position_ratio <= 0.88:
        return "proof", extracted_kw
    return "cta", extracted_kw


def extract_selling_keywords(text: str) -> list[str]:
    """Extract high-signal e-commerce feature & number tokens from a sentence."""
    src = str(text or "").strip()
    if not src:
        return []
    found: list[str] = []
    # Number + unit tokens (e.g., 40度, 3档, 1分钟, 5000毫安, 两双)
    for m in re.finditer(r"(\d+(?:\.\d+)?\s*(?:度|℃|档|秒|分钟|小时|天|倍|折|毫安|W|w|g|克|斤|米|层)|[一二三四五六七八九十两]+\s*(?:档|双|套|件|层|秒|分钟))", src):
        tok = re.sub(r"\s+", "", m.group(0))
        if tok and tok not in found:
            found.append(tok)
    feature_lexicon = (
        "防滑点胶", "防滑", "防泼水", "防水", "触屏", "扫码", "加绒", "锁温", "发热", "速热",
        "控温", "蓝光", "红光", "红蓝光", "长续航", "续航", "透气", "耐磨", "轻便", "防风",
        "开机", "换挡", "免摘", "小黄车", "左下角", "买菜", "骑车", "接娃",
    )
    for kw in feature_lexicon:
        if kw in src and kw not in found:
            found.append(kw)
    return found[:8]


_RAPID_OCR_SINGLETON: Any = None


def _get_rapid_ocr() -> Any:
    global _RAPID_OCR_SINGLETON
    if _RAPID_OCR_SINGLETON is None:
        from rapidocr_onnxruntime import RapidOCR
        _RAPID_OCR_SINGLETON = RapidOCR()
    return _RAPID_OCR_SINGLETON


def purify_product_reference_image(image_path: str | Path, out_path: str | Path) -> dict[str, Any]:
    """Extract OCR selling keywords from a product reference image while strictly preserving 100% of original image dimensions (zero auto-crop)."""
    from PIL import Image

    src = Path(image_path)
    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    ocr_lines: list[str] = []

    with Image.open(str(src)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size

        if h >= 240 and w >= 240:
            try:
                ocr = _get_rapid_ocr()
                res, _ = ocr(str(src))
                for row in (res or []):
                    txt, conf = str(row[1] or "").strip(), float(row[2] or 0.0)
                    if len(txt) < 2 or conf < 0.50:
                        continue
                    ocr_lines.append(txt)
            except Exception:
                pass

        # NEVER auto-crop product photos (e.g. square 1:1 main images with top/bottom text),
        # so lids, bases, and packaging stay 100% intact!
        if src.resolve() != dst.resolve():
            rgb.save(str(dst), format="PNG")

    return {
        "clean_path": str(src.resolve()),
        "was_cropped": False,
        "ocr_lines": ocr_lines[:24],
        "selling_keywords": extract_selling_keywords("；".join(ocr_lines)),
    }


class ProductHub:
    """Manages isolated per-SKU product profiles, multi-angle reference images, and 6-slot shot pools."""

    def __init__(self, store: Store | None = None):
        self.store = store or Store(DATA)
        self.products_root = self.store.root / "products"
        self.products_root.mkdir(parents=True, exist_ok=True)

    def _load_index(self) -> dict[str, Any]:
        idx = self.store.read("products-index", {"active_product_id": "", "items": []})
        if not isinstance(idx, dict):
            idx = {"active_product_id": "", "items": []}
        idx.setdefault("items", [])
        idx.setdefault("active_product_id", "")
        return idx

    def _save_index(self, idx: dict[str, Any]) -> dict[str, Any]:
        deduped: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for row in idx.get("items") or []:
            rid = str(row.get("id") or "").strip()
            if not rid or rid in seen_ids:
                continue
            seen_ids.add(rid)
            deduped.append(row)
        idx["items"] = deduped
        return self.store.write("products-index", idx)

    def product_dir(self, product_id: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9._\-]", "_", str(product_id).strip())
        d = self.products_root / safe
        (d / "refs").mkdir(parents=True, exist_ok=True)
        (d / "personas").mkdir(parents=True, exist_ok=True)
        (d / "scenes").mkdir(parents=True, exist_ok=True)
        (d / "shots").mkdir(parents=True, exist_ok=True)
        return d

    def list_products(self) -> dict[str, Any]:
        idx = self._load_index()
        items = idx["items"]
        if not items:
            default_prod = self.create_product(
                name="",
                selling_points=[],
                target_audience="",
                pain_points="",
                cta_offer="点左下角小黄车趁活动入手",
            )
            return self._load_index() | {"active_product": default_prod}
        active_id = idx.get("active_product_id") or items[0]["id"]
        active = self.get_product(active_id) or items[0]
        idx_refreshed = self._load_index()
        return {"active_product_id": active["id"], "items": idx_refreshed["items"], "active_product": active}

    @staticmethod
    def _heal_stale_contradicted_product_name(data: dict[str, Any]) -> bool:
        """Clear stale leftover product names (e.g. demo heated gloves or an old brand name contradicted by a newly extracted unbranded `detail_summary`)."""
        if not isinstance(data, dict):
            return False
        cur_name = str(data.get("name") or "").strip()
        if not cur_name:
            return False
        changed = False
        if cur_name.startswith("示例商品"):
            data["name"] = ""
            if "三档智能控温" in " ".join(str(x) for x in (data.get("selling_points") or [])):
                data["selling_points"] = []
                data["target_audience"] = ""
                data["pain_points"] = ""
            return True
        det = str(data.get("detail_summary") or "").strip()
        if det and det.startswith("无品牌") and (cur_name not in det):
            data["name"] = ""
            bh = str(data.get("brand_hotwords") or "").strip()
            if bh:
                kept_bh = [x.strip() for x in re.split(r"[,，]+", bh) if x.strip() and x.strip() != cur_name]
                data["brand_hotwords"] = ",".join(kept_bh)
            changed = True
        return changed

    def get_product(self, product_id: str) -> dict[str, Any] | None:
        if not product_id:
            return None
        pfile = self.product_dir(product_id) / "product.json"
        if not pfile.is_file():
            return None
        import json
        try:
            data = json.loads(pfile.read_text(encoding="utf-8"))
            healed_crop = self._heal_cropped_ref_images(data)
            healed_name = self._heal_stale_contradicted_product_name(data)
            enriched = self._enrich_counts(data)
            if healed_crop or healed_name:
                from .config import atomic_json
                atomic_json(pfile, enriched)
                if healed_name:
                    idx = self._load_index()
                    for row in idx.get("items") or []:
                        if row.get("id") == enriched.get("id"):
                            row["name"] = enriched.get("name", "")
                    self._save_index(idx)
            return enriched
        except Exception:
            return None

    def get_active_product(self) -> dict[str, Any]:
        info = self.list_products()
        return info["active_product"]

    def set_active_product(self, product_id: str) -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        idx = self._load_index()
        idx["active_product_id"] = prod["id"]
        self._save_index(idx)
        return prod

    def create_product(
        self,
        *,
        name: str,
        selling_points: list[str] | str = "",
        target_audience: str = "",
        pain_points: str = "",
        cta_offer: str = "点左下角小黄车趁活动入手",
        brand_hotwords: str = "",
        ref_images: list[str] | None = None,
    ) -> dict[str, Any]:
        clean_name = str(name or "").strip() if name is not None else "未命名带货商品"
        pid = f"prod_{uuid.uuid4().hex[:10]}"
        pdir = self.product_dir(pid)
        pts = (
            [str(x).strip() for x in selling_points if str(x).strip()]
            if isinstance(selling_points, list)
            else [x.strip() for x in re.split(r"[\n,，;；]+", str(selling_points or "")) if x.strip()]
        )
        slot_weights = {s_id: round(def_w * 100) for s_id, _, def_w in SIX_SLOTS}
        prod: dict[str, Any] = {
            "id": pid,
            "name": clean_name,
            "selling_points": pts,
            "target_audience": str(target_audience or "").strip(),
            "pain_points": str(pain_points or "").strip(),
            "cta_offer": str(cta_offer or "").strip(),
            "brand_hotwords": str(brand_hotwords or "").strip(),
            "detail_summary": "",
            "package_form": "",
            "price_offer": "",
            "ref_images": [],
            "persona_images": [],
            "scene_images": [],
            "slot_weights": slot_weights,
            "shots": [],
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        self._save_product(prod)
        if ref_images:
            prod = self.add_reference_images(pid, ref_images)
        idx = self._load_index()
        idx["active_product_id"] = pid
        self._save_index(idx)
        return prod

    def update_product(self, product_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        old_name = str(prod.get("name") or "").strip()
        has_name_patch = ("name" in patch and patch["name"] is not None)
        new_name_in = str(patch.get("name") or "").strip() if has_name_patch else old_name

        # If product is renamed or cleared to a different item (including when old_name was "" or shared a generic word like "冻干"/"笔"),
        # purge ALL stale specs/hotwords/package_form/selling_points that were NOT explicitly passed in `patch`!
        if has_name_patch and new_name_in != old_name:
            old_cn = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", old_name.lower())
            new_cn = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", new_name_in.lower())
            is_minor_same_item_edit = bool(old_cn and new_cn and (old_cn in new_cn or new_cn in old_cn))
            if not is_minor_same_item_edit:
                if "selling_points" not in patch:
                    prod["selling_points"] = []
                for stale_k in ("target_audience", "pain_points", "brand_hotwords", "detail_summary", "package_form", "price_offer"):
                    if stale_k not in patch:
                        prod[stale_k] = ""
                if "cta_offer" not in patch:
                    prod["cta_offer"] = "点击左下角小黄车趁活动入手"

        for k in ("name", "target_audience", "pain_points", "cta_offer", "brand_hotwords", "detail_summary", "package_form", "price_offer"):
            if k in patch and patch[k] is not None:
                prod[k] = str(patch[k]).strip()
        if "detail_summary" in patch and not str(patch.get("detail_summary") or "").strip():
            if "package_form" not in patch:
                prod["package_form"] = ""
            if "price_offer" not in patch:
                prod["price_offer"] = ""
            if "brand_hotwords" not in patch:
                prod["brand_hotwords"] = str(prod.get("name") or "").strip()[:18]
        if "selling_points" in patch:
            sp = patch["selling_points"]
            prod["selling_points"] = (
                [str(x).strip() for x in sp if str(x).strip()]
                if isinstance(sp, list)
                else [x.strip() for x in re.split(r"[\n,，;；]+", str(sp or "")) if x.strip()]
            )
        if "slot_weights" in patch and isinstance(patch["slot_weights"], dict):
            for s_id in SLOT_IDS:
                if s_id in patch["slot_weights"]:
                    prod["slot_weights"][s_id] = max(0, min(100, int(patch["slot_weights"][s_id])))
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def delete_product(self, product_id: str) -> dict[str, Any]:
        idx = self._load_index()
        idx["items"] = [x for x in idx["items"] if x.get("id") != product_id]
        pdir = self.product_dir(product_id)
        if pdir.exists() and pdir.parent == self.products_root:
            shutil.rmtree(pdir, ignore_errors=True)
        if idx.get("active_product_id") == product_id:
            idx["active_product_id"] = idx["items"][0]["id"] if idx["items"] else ""
        self._save_index(idx)
        return self.list_products()

    def add_reference_images(
        self,
        product_id: str,
        image_paths: list[str],
        *,
        role: str = "product",  # product | persona | scene
        angle_label: str = "",
        img_role: str = "",
    ) -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        pdir = self.product_dir(product_id)
        sub = {"product": "refs", "persona": "personas", "scene": "scenes"}.get(role, "refs")
        bucket_key = {"product": "ref_images", "persona": "persona_images", "scene": "scene_images"}.get(role, "ref_images")
        bucket: list[dict[str, Any]] = list(prod.get(bucket_key) or [])
        default_labels = ["主图", "补充细节图", "详情卖点图", "规格/背面图", "使用场景图", "包装配件图"]
        default_roles = ["hero", "supplement", "detail_spec", "spec", "scene_use", "package"]
        explicit_role_labels = {
            "hero": "主图",
            "supplement": "补充细节图",
            "detail_spec": "详情卖点图",
            "feature": "特点图",
            "detail": "细节图",
            "spec": "规格/背面图",
            "scene_use": "使用场景图",
            "package": "包装配件图",
        }
        req_img_role = str(img_role or "").strip().lower()

        def _infer_img_role_and_label(file_stem: str, idx_in_bucket: int) -> tuple[str, str]:
            if req_img_role in explicit_role_labels:
                return req_img_role, (str(angle_label or "").strip() or explicit_role_labels[req_img_role])
            low_s = str(file_stem or "").lower()
            if any(k in low_s for k in ("详情", "长图", "参数页", "卖点页", "海报", "detail_page", "poster")):
                return "detail_spec", "详情卖点图"
            if any(k in low_s for k in ("主图", "封面", "正面", "hero", "main", "cover")):
                return "hero", "主图"
            if any(k in low_s for k in ("补充", "侧面", "内物", "颗粒", "质地", "supplement", "extra")):
                return "supplement", "补充细节图"
            if any(k in low_s for k in ("特点", "卖点", "亮点", "功能", "核心", "feature", "point")):
                return "feature", "特点图"
            if any(k in low_s for k in ("细节", "特写", "微距", "材质", "做工", "detail", "close")):
                return "detail", "细节图"
            if any(k in low_s for k in ("规格", "参数", "尺寸", "背面", "反面", "spec", "size", "back")):
                return "spec", "规格/背面图"
            if any(k in low_s for k in ("包装", "配件", "礼盒", "清单", "全家福", "pack", "box")):
                return "package", "包装配件图"
            if angle_label:
                return ("hero" if idx_in_bucket == 0 else "supplement"), angle_label
            if idx_in_bucket < len(default_labels):
                return default_roles[idx_in_bucket], default_labels[idx_in_bucket]
            return "supplement", f"补充细节图{idx_in_bucket + 1}"

        # Expand any folder paths passed inside `image_paths` so users can drop/select an entire product image folder!
        expanded_files: list[Path] = []
        for raw_p in image_paths or []:
            clean_s = str(raw_p or "").strip().strip('"')
            if not clean_s:
                continue
            cand_p = Path(clean_s)
            if cand_p.is_dir():
                for child in sorted(cand_p.rglob("*")):
                    if child.is_file() and not child.name.startswith(".") and child.suffix.lower() in IMAGE_EXTS:
                        expanded_files.append(child)
            elif cand_p.is_file() and cand_p.suffix.lower() in IMAGE_EXTS:
                expanded_files.append(cand_p)

        auto_purify = os.environ.get("GUASHOP_SKIP_IMAGE_PURIFY") != "1"
        extracted_ocr_lines: list[str] = []
        for sp in expanded_files:
            digest = hashlib.sha1(sp.read_bytes()).hexdigest()[:12]
            if any(x.get("sha1") == digest for x in bucket):
                continue
            dst = pdir / sub / f"{role}_{digest}{sp.suffix.lower()}"
            if sp.resolve() != dst.resolve():
                shutil.copy2(str(sp), str(dst))
            clean_path_str = str(dst)
            was_cropped = False
            if role == "product" and auto_purify:
                clean_dst = pdir / sub / f"clean_{digest}.png"
                try:
                    pur = purify_product_reference_image(dst, clean_dst)
                    clean_path_str = str(pur["clean_path"])
                    was_cropped = bool(pur["was_cropped"])
                    extracted_ocr_lines.extend(pur.get("ocr_lines") or [])
                except Exception:
                    clean_path_str = str(dst)
            inferred_role, lbl = _infer_img_role_and_label(sp.stem, len(bucket))
            bucket.append({
                "id": f"img_{digest}",
                "path": str(dst),
                "clean_path": clean_path_str,
                "purified_cropped": was_cropped,
                "img_role": inferred_role,
                "label": lbl,
                "orig_name": sp.name,
                "sha1": digest,
                "added_at": now_iso(),
            })
        prod[bucket_key] = bucket[:36]
        if role == "product" and not prod.get("selling_points") and extracted_ocr_lines:
            pts_auto = [ln for ln in extracted_ocr_lines if 4 <= len(ln) <= 30][:5]
            if not pts_auto:
                pts_auto = extract_selling_keywords("；".join(extracted_ocr_lines))[:5]
            if pts_auto:
                prod["selling_points"] = pts_auto
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def purify_product_images(self, product_id: str) -> dict[str, Any]:
        """Purify all reference images of an existing product (stripping top/bottom ad banners) and enrich selling points."""
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        pdir = self.product_dir(product_id)
        cropped_cnt = 0
        ocr_lines: list[str] = []
        for item in prod.get("ref_images") or []:
            src = Path(str(item.get("path") or ""))
            if not src.is_file():
                continue
            digest = str(item.get("sha1") or hashlib.sha1(src.read_bytes()).hexdigest()[:12])
            clean_dst = pdir / "refs" / f"clean_{digest}.png"
            pur = purify_product_reference_image(src, clean_dst)
            item["clean_path"] = str(pur["clean_path"])
            item["purified_cropped"] = bool(pur["was_cropped"])
            if pur["was_cropped"]:
                cropped_cnt += 1
            ocr_lines.extend(pur.get("ocr_lines") or [])
        if not prod.get("selling_points") and ocr_lines:
            pts = [ln for ln in ocr_lines if 4 <= len(ln) <= 30][:5]
            if pts:
                prod["selling_points"] = pts
        prod["updated_at"] = now_iso()
        saved = self._save_product(prod)
        return {"ok": True, "product": saved, "cropped_count": cropped_cnt, "ocr_lines": ocr_lines[:20]}

    def set_hero_image(self, product_id: str, *, image_id: str = "", image_path: str = "") -> dict[str, Any]:
        """Promote an existing detail image or a newly uploaded image to `ref_images[0]` (primary SKU hero cover)."""
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        if image_path:
            prod = self.add_reference_images(product_id, [image_path], role="product", angle_label="正面主图")
            sp = Path(str(image_path).strip())
            if sp.is_file():
                digest = hashlib.sha1(sp.read_bytes()).hexdigest()[:12]
                image_id = f"img_{digest}"
        refs = list(prod.get("ref_images") or [])
        if image_id and refs:
            chosen = [x for x in refs if x.get("id") == image_id]
            others = [x for x in refs if x.get("id") != image_id]
            if chosen:
                chosen[0]["label"] = chosen[0].get("label") or "正面主图"
                prod["ref_images"] = chosen + others
                prod["updated_at"] = now_iso()
                return self._save_product(prod)
        return prod

    def update_image_label(self, product_id: str, image_id: str, label: str, *, role: str = "product") -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        bucket_key = {"product": "ref_images", "persona": "persona_images", "scene": "scene_images"}.get(role, "ref_images")
        for item in prod.get(bucket_key) or []:
            if item.get("id") == image_id:
                item["label"] = str(label or "细节图").strip()
                break
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def set_image_tag(self, product_id: str, image_id: str, *, tag_role: str = "feature", custom_label: str = "") -> dict[str, Any]:
        """Set right-click semantic role (`hero`=主图, `feature`=特点图, `detail`=细节图, `spec`=规格/背面图, `package`=包装配件图)."""
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        role_map = {
            "hero": "主图",
            "supplement": "补充细节图",
            "detail_spec": "详情卖点图",
            "feature": "特点图",
            "detail": "细节图",
            "spec": "规格/背面图",
            "scene_use": "使用场景图",
            "package": "包装配件图",
        }
        clean_role = str(tag_role or "feature").strip().lower()
        if clean_role not in role_map:
            clean_role = "feature"
        lbl = str(custom_label or "").strip() or role_map[clean_role]

        refs: list[dict[str, Any]] = list(prod.get("ref_images") or [])
        target_item: dict[str, Any] | None = None
        for idx_i, item in enumerate(refs):
            if item.get("id") == image_id:
                item["img_role"] = clean_role
                item["label"] = lbl
                target_item = item
            elif clean_role == "hero" and (idx_i == 0 or item.get("img_role") == "hero" or item.get("label") in ("主图", "正面主图")):
                item["img_role"] = "feature"
                if item.get("label") in ("主图", "正面主图", ""):
                    item["label"] = "特点图"

        if clean_role == "hero" and target_item is not None:
            others = [x for x in refs if x.get("id") != image_id]
            refs = [target_item, *others]
        elif clean_role != "hero" and refs and refs[0].get("id") == image_id and len(refs) > 1:
            # Demoting current slot-0 hero: promote next available image to hero so slot 0 stays hero
            nxt = refs[1]
            nxt["img_role"] = "hero"
            if nxt.get("label") in ("", "特点图", "细节图"):
                nxt["label"] = "主图"
            refs = [nxt, refs[0], *refs[2:]]

        if len(refs) > 2:
            role_prio = {"hero": 0, "supplement": 1, "feature": 2, "detail": 3, "spec": 4, "scene_use": 5, "package": 6, "detail_spec": 7}
            tail = sorted(
                enumerate(refs[1:]),
                key=lambda pair: (role_prio.get(str(pair[1].get("img_role") or "detail"), 3), pair[0]),
            )
            refs = [refs[0], *[pair[1] for pair in tail]]

        prod["ref_images"] = refs
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def import_images_from_folder(self, product_id: str, folder_path: str, *, create_new_product: bool = False) -> dict[str, Any]:
        """Import an entire folder of product images (1 product = 1 folder), auto-naming product if requested or currently empty demo."""
        fp = Path(str(folder_path or "").strip().strip('"'))
        if not fp.is_dir():
            raise ValueError(f"未找到产品图片文件夹：{folder_path}")
        imgs = [
            str(p.resolve())
            for p in sorted(fp.rglob("*"))
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in IMAGE_EXTS
        ]
        if not imgs:
            raise ValueError(f"该文件夹内未找到有效商品图片（支持 jpg/png/webp/bmp）：{fp}")

        folder_title = re.sub(r"[_\-]+", " ", fp.name).strip() or "新款带货商品"
        prod = self.get_product(product_id) if product_id else self.get_active_product()
        created_new = False
        if create_new_product or prod is None:
            prod = self.create_product(name=folder_title, ref_images=imgs)
            created_new = True
        else:
            before_cnt = len(prod.get("ref_images") or [])
            if before_cnt == 0 and str(prod.get("name") or "").startswith("示例商品"):
                prod["name"] = folder_title
                self._save_product(prod)
            prod = self.add_reference_images(prod["id"], imgs, role="product")

        prod["source_image_folder"] = str(fp.resolve())
        prod["updated_at"] = now_iso()
        saved = self._save_product(prod)
        return {
            "ok": True,
            "created_new": created_new,
            "imported_count": len(imgs),
            "folder_path": str(fp.resolve()),
            "product": saved,
        }

    def create_product_from_hero_image(self, image_path: str, *, name: str = "", parse_ocr: bool = False) -> dict[str, Any]:
        """One-step shelf creation: upload 1 primary product image first, then optionally enrich details later."""
        sp = Path(str(image_path or "").strip())
        if not sp.is_file() or sp.suffix.lower() not in IMAGE_EXTS:
            raise ValueError(f"请选择有效的商品主图文件（支持 jpg/png/webp）：{image_path}")
        derived_name = str(name or "").strip()
        pts: list[str] = []
        if parse_ocr:
            try:
                parsed = self.parse_detail_page_image(str(sp))
                derived_name = derived_name or str(parsed.get("name") or "").strip()
                pts = list(parsed.get("selling_points") or [])
            except Exception:
                pass
        if not derived_name:
            stem_clean = re.sub(r"[_\-\s]+", " ", sp.stem).strip()
            if re.fullmatch(r"[0-9a-fA-F_\-\s]{8,}", stem_clean) or stem_clean.lower().startswith(("img", "dsc", "wechat", "screen", "image")):
                idx_cnt = len(self._load_index().get("items") or []) + 1
                derived_name = f"带货商品 {idx_cnt:02d}"
            else:
                derived_name = stem_clean[:24]
        return self.create_product(name=derived_name, selling_points=pts, ref_images=[str(sp)])

    def remove_reference_image(
        self,
        product_id: str,
        image_id: str,
        *,
        role: str = "product",
        clear_metadata_when_empty: bool = True,
        preserve_name: bool = False,
    ) -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        bucket_key = {"product": "ref_images", "persona": "persona_images", "scene": "scene_images"}.get(role, "ref_images")
        kept = []
        for item in prod.get(bucket_key) or []:
            if item.get("id") == image_id:
                p = Path(item.get("path") or "")
                if p.is_file() and self.product_dir(product_id) in p.parents:
                    p.unlink(missing_ok=True)
            else:
                kept.append(item)
        prod[bucket_key] = kept
        if bucket_key == "ref_images" and len(kept) == 0 and clear_metadata_when_empty:
            if not preserve_name:
                prod["name"] = ""
            prod["selling_points"] = []
            prod["detail_summary"] = ""
            prod["package_form"] = ""
            prod["price_offer"] = ""
            prod["pain_points"] = ""
            prod["target_audience"] = ""
            prod["brand_hotwords"] = str(prod.get("name") or "").strip()[:18] if preserve_name else ""
            prod["cta_offer"] = "点击左下角小黄车趁活动入手"
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def parse_detail_page_image(self, image_path: str = "", *, image_base64: str = "", filename: str = "clipboard.png") -> dict[str, Any]:
        """Extract product name, selling points, pain points & numbers from a detail-page image or `Ctrl+V` base64 screenshot via local RapidOCR."""
        p = Path(str(image_path or "").strip()) if image_path else None
        if (p is None or not p.is_file()) and image_base64:
            import base64
            raw_b64 = str(image_base64).strip()
            if "," in raw_b64 and raw_b64.startswith("data:"):
                raw_b64 = raw_b64.split(",", 1)[1]
            clip_dir = self.store.root / "clipboard"
            clip_dir.mkdir(parents=True, exist_ok=True)
            ext = Path(filename or "clipboard.png").suffix.lower()
            if ext not in IMAGE_EXTS:
                ext = ".png"
            data_bytes = base64.b64decode(raw_b64)
            digest = hashlib.sha1(data_bytes).hexdigest()[:10]
            p = clip_dir / f"paste_{digest}{ext}"
            p.write_bytes(data_bytes)
        if p is None or not p.is_file():
            raise ValueError("未找到详情页截图文件")
        lines: list[str] = []
        try:
            ocr = _get_rapid_ocr()
            res, _ = ocr(str(p))
            for row in (res or []):
                txt = str(row[1]).strip()
                if len(txt) >= 2:
                    lines.append(txt)
        except Exception:
            lines = [p.stem]

        joined = "；".join(lines)
        kws = extract_selling_keywords(joined)
        name_guess = lines[0][:22] if lines else p.stem[:22]
        points = [ln for ln in lines[1:8] if 4 <= len(ln) <= 32][:5]
        if not points and kws:
            points = kws[:5]
        return {
            "ok": True,
            "image_path": str(p),
            "name": name_guess,
            "selling_points": points,
            "keywords": kws,
            "raw_ocr_lines": lines[:20],
        }

    def register_shot(
        self,
        product_id: str,
        *,
        clip_path: str,
        duration: float,
        slot: str = "solution",
        description: str = "",
        keywords: list[str] | None = None,
        has_speech: bool = False,
        source_kind: str = "ai_clean",  # ai_clean | manual_real
    ) -> dict[str, Any]:
        """Register a clean single-shot video clip into the product's 6-slot library."""
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        sp = Path(str(clip_path or "").strip())
        if not sp.is_file() or sp.suffix.lower() not in VIDEO_EXTS:
            raise ValueError(f"无效的镜头视频文件：{clip_path}")
        eff_slot = slot if slot in SLOT_IDS else classify_slot_by_text(description)[0]
        pdir = self.product_dir(product_id)
        digest = hashlib.sha1(f"{sp.stat().st_size}:{sp.read_bytes()[:65536].hex()}".encode("utf-8")).hexdigest()[:12]
        shots: list[dict[str, Any]] = list(prod.get("shots") or [])
        for existing in shots:
            if existing.get("sha1") == digest and Path(existing.get("path", "")).is_file():
                return prod
        dst = pdir / "shots" / f"{eff_slot}_{digest}{sp.suffix.lower()}"
        if sp.resolve() != dst.resolve():
            shutil.copy2(str(sp), str(dst))
        kws = list(keywords) if keywords else extract_selling_keywords(description)
        shot_entry = {
            "id": f"shot_{digest}",
            "path": str(dst),
            "slot": eff_slot,
            "slot_label": SLOT_LABELS.get(eff_slot, eff_slot),
            "duration": round(float(duration), 2),
            "description": str(description or "").strip() or SLOT_LABELS.get(eff_slot, "产品镜头"),
            "keywords": kws,
            "has_speech": bool(has_speech),
            "source_kind": source_kind,
            "sha1": digest,
            "created_at": now_iso(),
        }
        shots.append(shot_entry)
        prod["shots"] = shots
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def update_shot(self, product_id: str, shot_id: str, *, slot: str | None = None, description: str | None = None, keywords: list[str] | None = None) -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        for s in prod.get("shots") or []:
            if s.get("id") == shot_id:
                if slot and slot in SLOT_IDS:
                    s["slot"] = slot
                    s["slot_label"] = SLOT_LABELS[slot]
                if description is not None:
                    s["description"] = str(description).strip()
                if keywords is not None:
                    s["keywords"] = [str(k).strip() for k in keywords if str(k).strip()]
                break
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def delete_shot(self, product_id: str, shot_id: str) -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        kept = []
        for s in prod.get("shots") or []:
            if s.get("id") == shot_id:
                p = Path(s.get("path") or "")
                if p.is_file() and self.product_dir(product_id) in p.parents:
                    p.unlink(missing_ok=True)
            else:
                kept.append(s)
        prod["shots"] = kept
        prod["updated_at"] = now_iso()
        return self._save_product(prod)

    def match_shots_for_sentence(
        self,
        product_id: str,
        sentence: str,
        *,
        preferred_slot: str = "",
        needed_sec: float = 2.5,
        used_shot_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Two-level semantic + slot shot matcher with strict frame/shot anti-duplication."""
        prod = self.get_product(product_id)
        if not prod:
            return []
        all_shots = [s for s in (prod.get("shots") or []) if Path(s.get("path") or "").is_file()]
        if not all_shots:
            return []
        used = used_shot_ids if used_shot_ids is not None else set()
        target_slot, sent_kws = classify_slot_by_text(sentence)
        if preferred_slot in SLOT_IDS:
            target_slot = preferred_slot

        def _score(shot: dict[str, Any]) -> tuple[int, int, float]:
            not_used = 0 if shot["id"] in used else 1
            kw_overlap = sum(
                3 for kw in sent_kws
                if kw in (shot.get("keywords") or []) or kw in str(shot.get("description") or "")
            )
            slot_match = 2 if shot.get("slot") == target_slot else 0
            return (not_used, kw_overlap + slot_match, float(shot.get("duration") or 0.0))

        ranked = sorted(all_shots, key=_score, reverse=True)
        picked: list[dict[str, Any]] = []
        acc = 0.0
        for cand in ranked:
            picked.append(cand)
            used.add(cand["id"])
            acc += max(0.8, float(cand.get("duration") or 2.0))
            if acc >= needed_sec:
                break
        return picked

    @staticmethod
    def _heal_cropped_ref_images(prod: dict[str, Any]) -> bool:
        """Restore any legacy auto-cropped product reference images back to their full uncropped original file."""
        changed = False
        for entry in (prod.get("ref_images") or []):
            if not isinstance(entry, dict):
                continue
            orig_p = str(entry.get("path") or "").strip()
            clean_p = str(entry.get("clean_path") or "").strip()
            if orig_p and Path(orig_p).is_file():
                resolved_orig = str(Path(orig_p).resolve())
                if entry.get("purified_cropped") or clean_p != resolved_orig:
                    entry["path"] = resolved_orig
                    entry["clean_path"] = resolved_orig
                    entry["purified_cropped"] = False
                    changed = True
        return changed

    def _enrich_counts(self, prod: dict[str, Any]) -> dict[str, Any]:
        self._heal_cropped_ref_images(prod)
        shots = [s for s in (prod.get("shots") or []) if Path(s.get("path") or "").is_file()]
        prod["shots"] = shots
        slot_counts = {s_id: 0 for s_id in SLOT_IDS}
        for s in shots:
            sid = s.get("slot")
            if sid in slot_counts:
                slot_counts[sid] += 1
        prod["slot_counts"] = slot_counts
        prod["total_shots"] = len(shots)
        prod["ref_count"] = len(prod.get("ref_images") or [])
        return prod

    def _summary_row(self, prod: dict[str, Any]) -> dict[str, Any]:
        prod = self._enrich_counts(prod)
        refs = prod.get("ref_images") or []
        return {
            "id": prod["id"],
            "name": prod["name"],
            "cover": refs[0]["path"] if refs else "",
            "ref_count": len(refs),
            "total_shots": prod["total_shots"],
            "slot_counts": prod["slot_counts"],
            "updated_at": prod.get("updated_at") or now_iso(),
        }

    def _save_product(self, prod: dict[str, Any]) -> dict[str, Any]:
        prod = self._enrich_counts(prod)
        pfile = self.product_dir(prod["id"]) / "product.json"
        from .config import atomic_json
        atomic_json(pfile, prod)
        idx = self._load_index()
        summary = self._summary_row(prod)
        replaced = False
        for i, row in enumerate(idx["items"]):
            if row.get("id") == prod["id"]:
                idx["items"][i] = summary
                replaced = True
                break
        if not replaced:
            idx["items"].insert(0, summary)
        if not idx.get("active_product_id"):
            idx["active_product_id"] = prod["id"]
        self._save_index(idx)
        return prod
