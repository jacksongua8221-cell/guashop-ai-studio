"""Millisecond offline e-commerce advertising law & platform risk scanner + one-click safe replacer."""
from __future__ import annotations

import re
from typing import Any

# Built-in Douyin / Kuaishou / Channels / Xiaohongshu e-commerce prohibited & high-risk lexicon
# Format: banned_term -> (category, safe_high_converting_replacement)
BUILTIN_RULES: dict[str, tuple[str, str]] = {
    # 广告法极限词 (Ad Law Extreme Claims)
    "全网第一": ("极限违禁词", "口碑爆款"),
    "全国第一": ("极限违禁词", "人气热销款"),
    "行业第一": ("极限违禁词", "高配实力款"),
    "销量第一": ("极限违禁词", "回头客都在囤"),
    "全网最低": ("极限违禁词", "源头实在价"),
    "史上最低": ("极限违禁词", "活动诚意价"),
    "全网最便宜": ("极限违禁词", "性价比拉满"),
    "最便宜": ("极限违禁词", "巨划算"),
    "最好用": ("极限违禁词", "巨顺手"),
    "最保暖": ("极限违禁词", "暖呼呼锁温"),
    "最强": ("极限违禁词", "硬核高能"),
    "顶级": ("极限违禁词", "旗舰高配"),
    "国家级": ("极限违禁词", "严苛品控"),
    "绝对": ("极限违禁词", "实打实"),
    "100%防水": ("虚假绝对化", "暴雨级防泼水"),
    "百分百防水": ("虚假绝对化", "雨雪天防泼水"),
    "100%有效": ("虚假绝对化", "亲测真管用"),
    "100%纯棉": ("材质严谨提示", "高支亲肤棉"),
    "永久不坏": ("虚假绝对化", "耐造抗用"),
    "永久续航": ("虚假绝对化", "大容量长续航"),
    "终身保修": ("虚假绝对化", "售后贴心保障"),
    "零差评": ("虚假绝对化", "老客好评不断"),
    "秒杀全网": ("极限违禁词", "同价位很难打"),
    "独一无二": ("极限违禁词", "少见的贴心设计"),
    "万能": ("极限违禁词", "多场景一物多用"),
    # 医疗/功效红线词 (Medical / Efficacy Claims on Non-Medical Goods)
    "根治": ("医疗违规词", "舒缓"),
    "治好": ("医疗违规词", "呵护"),
    "治疗": ("医疗违规词", "日常养护"),
    "药效": ("医疗违规词", "舒适体感"),
    "排毒": ("医疗违规词", "清爽净澈"),
    "风湿": ("医疗敏感词", "天冷关节怕凉"),
    "关节炎": ("医疗敏感词", "膝盖怕冷酸胀"),
    # 平台站外导流/违禁促单词 (Platform Traffic Violation)
    "加微信": ("站外导流违规", "看下方详情"),
    "加V": ("站外导流违规", "看商品卡"),
    "无效退款": ("诱导承诺违规", "放心入手体验"),
    "假一赔万": ("夸张承诺违规", "正品品质保障"),
}


def scan_compliance(
    text: str,
    *,
    custom_replacements: dict[str, str] | None = None,
    whitelist: list[str] | None = None,
) -> dict[str, Any]:
    """Scan copywriting text in <1ms and return hit list + ready-to-apply safe version."""
    src = str(text or "")
    if not src.strip():
        return {"ok": True, "hit_count": 0, "hits": [], "safe_text": src}

    white_set = {w.strip() for w in (whitelist or []) if str(w).strip()}
    rules = dict(BUILTIN_RULES)
    for k, v in (custom_replacements or {}).items():
        ks = str(k).strip()
        if ks:
            rules[ks] = ("自定义拦截词", str(v).strip() or "优选")

    # Sort longest terms first so "全网最低" matches before "最低"
    ordered_terms = [t for t in sorted(rules.keys(), key=len, reverse=True) if t not in white_set]
    hits: list[dict[str, Any]] = []
    safe_text = src

    for term in ordered_terms:
        cat, rep = rules[term]
        matches = list(re.finditer(re.escape(term), safe_text))
        if matches:
            hits.append({
                "term": term,
                "category": cat,
                "replacement": rep,
                "count": len(matches),
            })
            safe_text = safe_text.replace(term, rep)

    return {
        "ok": len(hits) == 0,
        "hit_count": sum(h["count"] for h in hits),
        "hits": hits,
        "original_text": src,
        "safe_text": safe_text,
    }


def auto_sanitize_script(text: str, *, custom_replacements: dict[str, str] | None = None) -> tuple[str, list[dict[str, Any]]]:
    res = scan_compliance(text, custom_replacements=custom_replacements)
    return res["safe_text"], res["hits"]
