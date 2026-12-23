"""Multi-Task State Manager (`task_hub.py`) — Product-Bound Tasks & One-Click Task Cloning.

Architecture rules:
  1. Different products (`product_id` A vs `product_id` B) have 100% isolated asset & 6-slot shot pools in `ProductHub`.
  2. Each task binds to a `product_id` and holds its own independent right-side functional mode (`active_mode`),
     copywriting, voice, font/style/layout settings, BGM, intro trim, and AI Clone / Script Studio state (`clone_state`).
  3. Multiple tasks created or cloned (`复制任务`) under the SAME `product_id` automatically share that product's
     primary hero image, multi-angle detail images, selling points, and 6-slot shot library!
"""
from __future__ import annotations

import copy
import re
import uuid
from typing import Any

from .config import ASPECTS, DATA, Store, default_workspace_settings, now_iso
from .product_hub import ProductHub


MODE_SHORT_LABELS: dict[str, str] = {
    "radar_uncut": "全网选品榜",
    "uncut_fission": "一刀不剪",
    "shop_monitor": "店铺监控",
    "clone": "AI爆款复刻",
    "script_gen": "AI脚本直生",
    "remix": "智能混剪",
    "illustration": "视频插画",
    "video_story": "视频图文",
    "library": "商品镜头库",
}


def _deep_merge_settings(base: dict[str, Any], patch: dict[str, Any] | None) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(copy.deepcopy(v))
        else:
            out[k] = copy.deepcopy(v)
    if out.get("aspect") in ASPECTS and out.get("aspect") != "custom":
        w, h = ASPECTS[out["aspect"]]
        out["width"], out["height"] = w, h
    return out


class TaskHub:
    """Manages per-product and multi-cloned production tasks (`tasks-index.json`)."""

    def __init__(self, store: Store | None = None, product_hub: ProductHub | None = None) -> None:
        self.store = store or Store(DATA)
        self.products = product_hub or ProductHub(self.store)

    def _load_state(self) -> dict[str, Any]:
        raw = self.store.read("tasks-index", None)
        if isinstance(raw, dict) and isinstance(raw.get("items"), list) and raw["items"]:
            raw.setdefault("active_task_id", raw["items"][0].get("id", ""))
            return raw

        # Bootstrap initial task from legacy `workspace-settings.json` if present
        active_prod = self.products.get_active_product()
        legacy_settings = self.store.read("workspace-settings", {})
        merged = _deep_merge_settings(
            default_workspace_settings(),
            legacy_settings if isinstance(legacy_settings, dict) else {},
        )
        if merged.get("prefix") in ("", "带货成片") and active_prod.get("name"):
            merged["prefix"] = re.sub(r'[\\/:*?"<>|\s]+', "_", active_prod["name"])[:18] or "带货成片"
        tid = f"task_{uuid.uuid4().hex[:10]}"
        mode_lbl = MODE_SHORT_LABELS.get(str(merged.get("active_mode") or "clone"), "AI爆款复刻")
        first_task = {
            "id": tid,
            "name": f"任务1 · {mode_lbl}",
            "product_id": active_prod["id"],
            "settings": merged,
            "clone_state": {},
            "last_outputs": [],
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        state = {"active_task_id": tid, "items": [first_task]}
        self.store.write("tasks-index", state)
        return state

    def _save_state(self, state: dict[str, Any]) -> dict[str, Any]:
        self.store.write("tasks-index", state)
        # Mirror active task settings to `workspace-settings.json` for legacy/test compatibility
        active = self._find_task(state, state.get("active_task_id", ""))
        if active:
            self.store.write("workspace-settings", active["settings"])
        return state

    @staticmethod
    def _find_task(state: dict[str, Any], task_id: str) -> dict[str, Any] | None:
        for item in state.get("items") or []:
            if item.get("id") == task_id:
                return item
        return None

    def _normalize_task(self, task: dict[str, Any], products_map: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
        task["settings"] = _deep_merge_settings(default_workspace_settings(), task.get("settings") or {})
        task.setdefault("clone_state", {})
        task.setdefault("last_outputs", [])
        pid = str(task.get("product_id") or "")
        prod = (products_map or {}).get(pid) or self.products.get_product(pid)
        if not prod:
            prod = self.products.get_active_product()
            task["product_id"] = prod["id"]
        prod_nm = str(prod.get("name") or "").strip()
        st = task["settings"]
        if "手套" not in prod_nm:
            if st.get("prefix") == "冬季加热手套":
                st["prefix"] = re.sub(r'[\\/:*?"<>|\s]+', "_", prod_nm)[:18] if prod_nm else "带货成片"
            if st.get("titles") == ["冬天骑车接娃冻手？", "三档速热手套太香了", ""]:
                st["titles"] = ["", "", ""]
            if str(st.get("narration_text") or "").startswith("普通棉手套笨重打滑，一沾雨雪里面全湿透"):
                st["narration_text"] = ""
        mode_key = str(st.get("active_mode") or "clone")
        task["active_mode"] = mode_key
        task["mode_label"] = MODE_SHORT_LABELS.get(mode_key, "AI爆款复刻")
        task["product_name"] = prod_nm or "未命名商品"
        return task

    def _next_task_seq_for_product(self, items: list[dict[str, Any]], product_id: str) -> int:
        cnt = sum(1 for t in items if t.get("product_id") == product_id)
        return cnt + 1

    def list_tasks(self, *, product_id: str = "") -> dict[str, Any]:
        state = self._load_state()
        prods_info = self.products.list_products()
        prods_map = {p["id"]: p for p in prods_info.get("items") or []}
        active_prod = prods_info.get("active_product") or {}
        if active_prod.get("id"):
            prods_map[active_prod["id"]] = active_prod

        changed = False
        for t in state["items"]:
            prev_pid = t.get("product_id")
            prev_pnm = t.get("product_name")
            prev_pfx = (t.get("settings") or {}).get("prefix")
            self._normalize_task(t, prods_map)
            if (
                t.get("product_id") != prev_pid
                or t.get("product_name") != prev_pnm
                or (t.get("settings") or {}).get("prefix") != prev_pfx
            ):
                changed = True

        active_task = self._find_task(state, state.get("active_task_id", ""))
        if not active_task:
            active_task = state["items"][0]
            state["active_task_id"] = active_task["id"]
            changed = True

        if changed:
            self._save_state(state)

        items = state["items"]
        filtered = [t for t in items if t.get("product_id") == product_id] if product_id else list(items)
        return {
            "active_task_id": active_task["id"],
            "active_task": copy.deepcopy(active_task),
            "items": copy.deepcopy(filtered),
            "all_count": len(items),
        }

    def get_active_task(self) -> dict[str, Any]:
        return self.list_tasks()["active_task"]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        if not task_id:
            return None
        state = self._load_state()
        t = self._find_task(state, task_id)
        return copy.deepcopy(self._normalize_task(t)) if t else None

    def ensure_task_for_product(self, product_id: str, *, activate: bool = True) -> dict[str, Any]:
        """Select the latest task for `product_id`, or auto-create `任务1` if this product has no tasks yet."""
        prod = self.products.get_product(product_id)
        if not prod:
            raise ValueError(f"未找到商品档案：{product_id}")
        state = self._load_state()
        candidates = [t for t in state["items"] if t.get("product_id") == product_id]
        if candidates:
            chosen = candidates[0]
            self._normalize_task(chosen)
            if activate:
                state["active_task_id"] = chosen["id"]
                self.products.set_active_product(product_id)
                self._save_state(state)
            return copy.deepcopy(chosen)
        return self.create_task(product_id=product_id, activate=activate)

    def create_task(
        self,
        *,
        product_id: str = "",
        name: str = "",
        active_mode: str = "clone",
        settings: dict[str, Any] | None = None,
        activate: bool = True,
    ) -> dict[str, Any]:
        prod = self.products.get_product(product_id) if product_id else self.products.get_active_product()
        if not prod:
            prod = self.products.get_active_product()
        state = self._load_state()
        seq = self._next_task_seq_for_product(state["items"], prod["id"])
        mode_key = active_mode if active_mode in MODE_SHORT_LABELS else "clone"
        st = _deep_merge_settings(default_workspace_settings(), settings or {})
        st["active_mode"] = mode_key
        if not (settings and settings.get("prefix")):
            p_clean = str(prod.get("name") or "").strip()
            raw_pfx = f"{p_clean}_任务{seq}" if p_clean else f"任务{seq}"
            st["prefix"] = re.sub(r'[\\/:*?"<>|\s]+', "_", raw_pfx).strip("_")[:24] or f"任务{seq}"
        clean_name = str(name or "").strip() or f"任务{seq} · {MODE_SHORT_LABELS.get(mode_key, 'AI爆款复刻')}"
        tid = f"task_{uuid.uuid4().hex[:10]}"
        rec = {
            "id": tid,
            "name": clean_name,
            "product_id": prod["id"],
            "settings": st,
            "clone_state": {},
            "last_outputs": [],
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        self._normalize_task(rec)
        state["items"].insert(0, rec)
        if activate:
            state["active_task_id"] = tid
            self.products.set_active_product(prod["id"])
        self._save_state(state)
        return copy.deepcopy(rec)

    def clone_task(
        self,
        task_id: str = "",
        *,
        new_name: str = "",
        target_product_id: str = "",
        active_mode: str = "",
        activate: bool = True,
    ) -> dict[str, Any]:
        """Duplicate an existing task (sharing the same product's asset & shot library by default, with independent settings)."""
        state = self._load_state()
        src = self._find_task(state, task_id or state.get("active_task_id", ""))
        if not src:
            src = state["items"][0]
        self._normalize_task(src)

        dest_pid = target_product_id or src["product_id"]
        prod = self.products.get_product(dest_pid) or self.products.get_active_product()
        seq = self._next_task_seq_for_product(state["items"], prod["id"])

        cloned_settings = copy.deepcopy(src["settings"])
        if active_mode and active_mode in MODE_SHORT_LABELS:
            cloned_settings["active_mode"] = active_mode
        mode_lbl = MODE_SHORT_LABELS.get(str(cloned_settings.get("active_mode") or "clone"), "AI爆款复刻")
        raw_base_pfx = str(cloned_settings.get("prefix") or prod.get("name") or "").strip() or "带货成片"
        base_prefix = re.sub(r"_副本\d*$", "", raw_base_pfx).strip("_") or "带货成片"
        cloned_settings["prefix"] = f"{base_prefix[:18]}_副本{seq}"

        clean_name = str(new_name or "").strip()
        if not clean_name:
            base_title = re.sub(r"\s*·\s*副本\d*$", "", str(src.get("name") or f"任务{seq}"))
            if active_mode and active_mode in MODE_SHORT_LABELS:
                clean_name = f"任务{seq} · {mode_lbl}（复制）"
            else:
                clean_name = f"{base_title} · 副本{seq}"

        tid = f"task_{uuid.uuid4().hex[:10]}"
        cloned_cs = copy.deepcopy(src.get("clone_state") or {})
        # Clear paid video outputs on cloned task while keeping script/breakdown handy
        cloned_cs.pop("last_produced_video", None)
        rec = {
            "id": tid,
            "name": clean_name,
            "product_id": prod["id"],
            "settings": cloned_settings,
            "clone_state": cloned_cs,
            "last_outputs": [],
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        self._normalize_task(rec)
        state["items"].insert(0, rec)
        if activate:
            state["active_task_id"] = tid
            self.products.set_active_product(prod["id"])
        self._save_state(state)
        return copy.deepcopy(rec)

    def select_task(self, task_id: str) -> dict[str, Any]:
        state = self._load_state()
        t = self._find_task(state, task_id)
        if not t:
            raise ValueError(f"未找到任务：{task_id}")
        self._normalize_task(t)
        state["active_task_id"] = t["id"]
        self.products.set_active_product(t["product_id"])
        self._save_state(state)
        return copy.deepcopy(t)

    def update_task(
        self,
        task_id: str = "",
        *,
        name: str | None = None,
        product_id: str | None = None,
        settings_patch: dict[str, Any] | None = None,
        clone_state_patch: dict[str, Any] | None = None,
        last_outputs: list[str] | None = None,
    ) -> dict[str, Any]:
        state = self._load_state()
        tid = task_id or state.get("active_task_id", "")
        t = self._find_task(state, tid)
        if not t:
            t = state["items"][0]
        if name is not None and str(name).strip():
            t["name"] = str(name).strip()
        if product_id:
            prod = self.products.get_product(product_id)
            if prod:
                t["product_id"] = prod["id"]
                if state.get("active_task_id") == t["id"]:
                    self.products.set_active_product(prod["id"])
        if settings_patch:
            prev_mode = t.get("settings", {}).get("active_mode")
            t["settings"] = _deep_merge_settings(t.get("settings") or default_workspace_settings(), settings_patch)
            new_mode = t["settings"].get("active_mode")
            # Auto-refresh default task badge suffix if user hasn't customized task name
            if new_mode and new_mode != prev_mode and re.match(r"^任务\d+\s*·\s*", str(t.get("name") or "")):
                prefix_num = str(t["name"]).split("·")[0].strip()
                t["name"] = f"{prefix_num} · {MODE_SHORT_LABELS.get(new_mode, '智能混剪')}"
        if clone_state_patch is not None:
            cs = dict(t.get("clone_state") or {})
            cs.update(copy.deepcopy(clone_state_patch))
            t["clone_state"] = cs
        if last_outputs is not None:
            t["last_outputs"] = list(last_outputs)[:30]
        t["updated_at"] = now_iso()
        self._normalize_task(t)
        self._save_state(state)
        return copy.deepcopy(t)

    def delete_task(self, task_id: str) -> dict[str, Any]:
        state = self._load_state()
        target = self._find_task(state, task_id)
        if not target:
            return self.list_tasks()
        pid = target.get("product_id", "")
        state["items"] = [x for x in state["items"] if x.get("id") != task_id]
        if not state["items"]:
            # Always keep at least one clean task
            self._save_state({"active_task_id": "", "items": []})
            self.create_task(product_id=pid, activate=True)
            return self.list_tasks()
        if state.get("active_task_id") == task_id:
            same_prod = [x for x in state["items"] if x.get("product_id") == pid]
            chosen = same_prod[0] if same_prod else state["items"][0]
            state["active_task_id"] = chosen["id"]
            self.products.set_active_product(chosen["product_id"])
        self._save_state(state)
        return self.list_tasks()

    def reassign_or_clean_deleted_product(self, deleted_product_id: str, fallback_product_id: str) -> None:
        state = self._load_state()
        kept = [x for x in state["items"] if x.get("product_id") != deleted_product_id]
        if not kept and fallback_product_id:
            state["items"] = []
            self._save_state(state)
            self.create_task(product_id=fallback_product_id, activate=True)
            return
        state["items"] = kept
        if state["items"] and not self._find_task(state, state.get("active_task_id", "")):
            state["active_task_id"] = state["items"][0]["id"]
        self._save_state(state)
