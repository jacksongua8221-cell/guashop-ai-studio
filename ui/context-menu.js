/* ==========================================================================
   瓜瓜带货大师 · 全局中文业务右键菜单 (context-menu.js)
   彻底替代 Chromium 默认英文系统右键菜单，支持选品榜、一刀不剪、输入框剪贴板与全局快捷操作
   ========================================================================== */
(function () {
  "use strict";

  let menuEl = null;

  function getG() {
    return window.GuaShop || null;
  }

  function ensureStylesAndDom() {
    if (!document.getElementById("gsContextMenuStyles")) {
      const st = document.createElement("style");
      st.id = "gsContextMenuStyles";
      st.textContent = `
        .gs-ctx-menu {
          position: fixed;
          z-index: 99999;
          min-width: 214px;
          max-width: 280px;
          background: #FFFFFF;
          border: 1px solid #CBD5E1;
          border-radius: 10px;
          padding: 5px;
          box-shadow: 0 12px 28px rgba(15, 23, 42, 0.16), 0 2px 6px rgba(15, 23, 42, 0.08);
          font-size: 12.5px;
          color: #0F172A;
          user-select: none;
          animation: gsCtxFadeIn 0.1s ease-out;
        }
        @keyframes gsCtxFadeIn {
          from { opacity: 0; transform: scale(0.97); }
          to { opacity: 1; transform: scale(1); }
        }
        .gs-ctx-header {
          padding: 5px 9px 4px;
          font-size: 11px;
          font-weight: 700;
          color: #64748B;
          border-bottom: 1px solid #F1F5F9;
          margin-bottom: 3px;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .gs-ctx-item {
          width: 100%;
          border: none;
          background: transparent;
          border-radius: 7px;
          padding: 7px 10px;
          display: flex;
          align-items: center;
          gap: 8px;
          text-align: left;
          font-size: 12.5px;
          font-weight: 500;
          color: #1E293B;
          cursor: pointer;
          transition: background-color 0.1s ease, color 0.1s ease;
        }
        .gs-ctx-item:hover {
          background: #EFF6FF;
          color: #1D4ED8;
        }
        .gs-ctx-item.is-primary {
          font-weight: 700;
          color: #1E40AF;
        }
        .gs-ctx-item.is-danger {
          color: #DC2626;
        }
        .gs-ctx-item.is-danger:hover {
          background: #FEF2F2;
          color: #B91C1C;
        }
        .gs-ctx-ico {
          width: 17px;
          text-align: center;
          font-size: 12.5px;
          flex-shrink: 0;
        }
        .gs-ctx-ico:empty {
          display: none;
        }
        .gs-ctx-sep {
          height: 1px;
          background: #E2E8F0;
          margin: 4px 6px;
        }
      `;
      document.head.appendChild(st);
    }
    if (!menuEl) {
      menuEl = document.createElement("div");
      menuEl.id = "gsContextMenu";
      menuEl.className = "gs-ctx-menu";
      menuEl.hidden = true;
      document.body.appendChild(menuEl);
    }
    return menuEl;
  }

  function closeMenu() {
    if (menuEl) {
      menuEl.hidden = true;
      menuEl.innerHTML = "";
    }
  }

  function insertTextIntoInput(el, text) {
    if (!el) return;
    el.focus();
    const val = String(el.value || "");
    const start = typeof el.selectionStart === "number" ? el.selectionStart : val.length;
    const end = typeof el.selectionEnd === "number" ? el.selectionEnd : val.length;
    el.value = val.slice(0, start) + text + val.slice(end);
    const caret = start + text.length;
    try {
      el.setSelectionRange(caret, caret);
    } catch (_) {}
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function buildActionsForTarget(target) {
    const G = getG();
    const actions = [];
    let header = "";

    const editable = target && target.closest ? target.closest('input:not([type="checkbox"]):not([type="radio"]):not([type="range"]):not([type="file"]), textarea, [contenteditable="true"]') : null;
    if (editable && !editable.disabled && !editable.readOnly) {
      header = "输入框编辑";
      const getSel = () => {
        if (typeof editable.selectionStart === "number" && editable.selectionStart !== editable.selectionEnd) {
          return String(editable.value || "").slice(editable.selectionStart, editable.selectionEnd);
        }
        return String(editable.value || "");
      };
      actions.push({
        icon: "",
        label: "粘贴剪贴板内容",
        primary: true,
        run: async () => {
          const txt = G && typeof G.readClipboard === "function" ? await G.readClipboard() : "";
          if (txt) insertTextIntoInput(editable, txt);
          else if (G) G.toast("剪贴板当前无文本内容", true);
        },
      });
      actions.push({
        icon: "",
        label: "复制内容",
        run: async () => {
          const s = getSel();
          if (s && G && G.copyToClipboard) {
            await G.copyToClipboard(s);
            G.toast("已复制到剪贴板");
          }
        },
      });
      actions.push({
        icon: "",
        label: "剪切选中内容",
        run: async () => {
          if (typeof editable.selectionStart === "number" && editable.selectionStart !== editable.selectionEnd) {
            const s = getSel();
            if (G && G.copyToClipboard) await G.copyToClipboard(s);
            insertTextIntoInput(editable, "");
          } else if (editable.value) {
            if (G && G.copyToClipboard) await G.copyToClipboard(editable.value);
            editable.value = "";
            editable.dispatchEvent(new Event("input", { bubbles: true }));
            editable.dispatchEvent(new Event("change", { bubbles: true }));
          }
        },
      });
      actions.push({
        icon: "",
        label: "全选输入框",
        run: () => {
          editable.focus();
          if (typeof editable.select === "function") editable.select();
        },
      });
      actions.push({ sep: true });
      actions.push({
        icon: "",
        label: "清空此输入框",
        danger: true,
        run: () => {
          editable.value = "";
          editable.focus();
          editable.dispatchEvent(new Event("input", { bubbles: true }));
          editable.dispatchEvent(new Event("change", { bubbles: true }));
        },
      });
      return { header, actions };
    }

    // 0.5 产品图片卡片右键菜单（新手4步向导 / 商品多角度细节图抽屉通用）
    const prodImgCard = target && target.closest ? target.closest("[data-prod-img-id]") : null;
    if (prodImgCard && prodImgCard.dataset.prodImgId) {
      const imgId = prodImgCard.dataset.prodImgId;
      const prodId = prodImgCard.dataset.prodId || "";
      const imgPath = prodImgCard.dataset.imgPath || "";
      const curRole = prodImgCard.dataset.imgRole || "";
      const curLabel = prodImgCard.dataset.imgLabel || "产品图";
      const W = window.GuaWizard;

      const applyTag = async (tagRole, customLabel = "") => {
        if (W && typeof W.setProductImageTag === "function") {
          await W.setProductImageTag(imgId, tagRole, customLabel, prodId);
        } else if (G && typeof G.rpc === "function") {
          const res = await G.rpc("product_set_image_tag", {
            product_id: prodId,
            image_id: imgId,
            tag_role: tagRole,
            label: customLabel,
          });
          G.applyProductsState(res);
          window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
          G.toast(`已更新图片标签`);
        }
      };

      header = `产品图片 · ${String(curLabel).slice(0, 16)}`;
      actions.push({
        icon: "",
        label: curRole === "hero" ? "设为主图（当前已为主图）" : "设为主图（置顶封面与外观基准）",
        primary: curRole !== "hero",
        run: () => applyTag("hero", "正面主图"),
      });
      actions.push({
        icon: "",
        label: curRole === "feature" ? "设为特点图（当前已选）" : "设为特点图（核心功能 / 卖点特写）",
        primary: curRole === "hero",
        run: () => applyTag("feature", "特点图"),
      });
      actions.push({
        icon: "",
        label: curRole === "detail" ? "设为细节图（当前已选）" : "设为细节图（材质纹理 / 局部细节）",
        run: () => applyTag("detail", "细节图"),
      });
      actions.push({
        icon: "",
        label: curRole === "spec" ? "设为规格 / 背面图（当前已选）" : "设为规格 / 背面 / 内页图",
        run: () => applyTag("spec", "规格/背面图"),
      });
      actions.push({
        icon: "",
        label: curRole === "package" ? "设为包装 / 配件图（当前已选）" : "设为包装 / 配件全家福",
        run: () => applyTag("package", "包装配件图"),
      });
      actions.push({
        icon: "",
        label: "自定义图片标签文字...",
        run: async () => {
          const txt = window.prompt("请输入该图片的自定义卖点/部位标签（如：三档数显屏特写、防滑掌心细节）：", curLabel.replace(/^[]\s*/, ""));
          if (txt && txt.trim()) {
            await applyTag(curRole || "feature", txt.trim());
          }
        },
      });
      actions.push({ sep: true });
      if (imgPath) {
        actions.push({
          icon: "",
          label: "放大查看高清原图",
          run: () => {
            if (W && typeof W.previewProductImage === "function") {
              W.previewProductImage(imgPath, curLabel);
            }
          },
        });
      }
      actions.push({
        icon: "",
        label: "打开本产品图片文件夹",
        run: () => {
          if (W && typeof W.openProductImageFolder === "function") {
            W.openProductImageFolder(prodId);
          } else if (G && typeof G.rpc === "function") {
            G.rpc("product_open_image_folder", { product_id: prodId }, { silent: true });
          }
        },
      });
      actions.push({
        icon: "",
        label: "导入整个产品图文件夹...",
        run: () => {
          if (W && typeof W.importProductFolder === "function") {
            W.importProductFolder(false);
          }
        },
      });
      actions.push({ sep: true });
      actions.push({
        icon: "",
        label: "删除此张产品图",
        danger: true,
        run: () => {
          if (W && typeof W.removeProductImage === "function") {
            W.removeProductImage(imgId, prodId);
          } else if (G && typeof G.rpc === "function") {
            G.rpc("product_remove_image", { product_id: prodId, image_id: imgId, role: "product" }).then((res) => {
              G.applyProductsState(res);
              window.dispatchEvent(new CustomEvent("guashop:product-images-changed"));
            });
          }
        },
      });
      return { header, actions };
    }

    // 1. 全网爆款选品榜 Video Card or Product Row
    const radarVidCard = target && target.closest ? target.closest(".sbr-vid-card[data-vid-id]") : null;
    const radarProdRow = target && target.closest ? target.closest(".sbr-prod-row[data-prod-key]") : null;
    if ((radarVidCard || radarProdRow) && window.GuaRadarUncut) {
      const RU = window.GuaRadarUncut;
      const item = radarVidCard
        ? RU.getItemById(radarVidCard.dataset.vidId)
        : RU.getFirstItemByGroupKey(radarProdRow.dataset.prodKey);
      if (item) {
        header = `选品榜 · ${String(item.title || "").slice(0, 18)}`;
        actions.push({
          icon: "",
          label: "高清直连秒播预览",
          primary: true,
          run: () => RU.openVideoPreviewModal(item),
        });
        actions.push({
          icon: "",
          label: "送入一刀不剪裂变（仅此 1 条）",
          run: () => RU.sendItemsToFission([item.id]),
        });
        actions.push({
          icon: "",
          label: "送入智能切片 · 自动拆镜分类入库",
          run: async () => {
            if (!window.GuaAutoClip || typeof window.GuaAutoClip.importAndSlicePaths !== "function") return;
            let lp = item.local_video_path || item.uncut_output_path || "";
            if (!lp && G && typeof G.rpc === "function") {
              G.toast("正在先下载无水印原片，完成后自动进入智能切片...");
              const dl = await G.rpc("radar_download_items", { item_ids: [item.id], max_workers: 1 });
              const arr = (dl && (dl.items || dl.downloaded)) || [];
              const hit = arr.find((x) => x && x.id === item.id) || arr[0];
              lp = (hit && hit.local_video_path) || "";
            }
            if (lp) {
              await window.GuaAutoClip.importAndSlicePaths([lp], { switchTab: true });
            } else if (G) {
              G.toast("未能获取到本地原片文件，请先点击下载该视频", true);
            }
          },
        });
        if (typeof RU.sendItemsToWatermarkBox === "function") {
          actions.push({
            icon: "",
            label: "送去可视化多框去水印（擦台标/字幕）",
            run: () => RU.sendItemsToWatermarkBox([item.id]),
          });
        }
        actions.push({
          icon: "",
          label: "送入 1:1 爆款复刻",
          run: () => RU.sendItemsToClone([item.id]),
        });
        actions.push({ sep: true });
        if (window.GuaShenjiTools) {
          const SJ = window.GuaShenjiTools;
          actions.push({
            icon: "",
            label: "查看商品详情页（持久化登录浏览器）",
            run: () => SJ.viewProductDetail(item),
          });
          actions.push({
            icon: "",
            label: "复制商品链接",
            run: () => SJ.copyProductLink(item),
          });
          actions.push({
            icon: "",
            label: "加入「商品自选库」并查 1688 货源",
            run: () => SJ.addProductToSelfPicks(item),
          });
          if (typeof RU.addPeerToShopMonitor === "function") {
            actions.push({
              icon: "",
              label: "将该店铺/达人加入同行上新监控",
              run: () => RU.addPeerToShopMonitor(item),
            });
          }
          actions.push({ sep: true });
        }
        if (typeof RU.exportCurrentRadarCsv === "function") {
          actions.push({
            icon: "",
            label: "导出当前选品榜为 Excel/CSV 表格",
            run: () => RU.exportCurrentRadarCsv(),
          });
        }
        actions.push({
          icon: "",
          label: "在平台搜同款爆款视频",
          run: () => RU.searchSameStyle(item),
        });
        actions.push({
          icon: "",
          label: "复制标题 / 无水印视频链接",
          run: () => RU.copyItemTitleOrLink(item),
        });
        if (item.status === "downloaded" || item.status === "uncut_done") {
          actions.push({
            icon: "",
            label: "打开已下载本地视频文件",
            primary: true,
            run: () => RU.openDownloadedFile && RU.openDownloadedFile(item.id, false),
          });
          actions.push({
            icon: "",
            label: "在资源管理器中定位该文件",
            run: () => RU.openDownloadedFile && RU.openDownloadedFile(item.id, true),
          });
        } else if (item.status === "file_missing") {
          actions.push({
            icon: "",
            label: "源文件不存在 · 立即重新下载",
            primary: true,
            run: () => RU.downloadByIds([item.id]),
          });
        } else {
          actions.push({
            icon: "",
            label: "无水印下载原片到本地",
            run: () => RU.downloadByIds([item.id]),
          });
        }
        actions.push({ sep: true });
        const selCnt = typeof RU.getSelectedVisibleCount === "function" ? RU.getSelectedVisibleCount() : 0;
        if (selCnt > 1 && typeof RU.deleteSelectedVisible === "function") {
          actions.push({
            icon: "",
            label: `一键删除已勾选 (${selCnt} 条)`,
            danger: true,
            run: () => RU.deleteSelectedVisible(),
          });
        }
        actions.push({
          icon: "",
          label: "从榜单列表移除此条",
          danger: true,
          run: () => RU.deleteItemById(item.id),
        });
        return { header, actions };
      }
    }

    // 1.5  商品自选库 Product Row
    const spRow = target && target.closest ? target.closest(".sj-sp-row[data-sp-row-id]") : null;
    if (spRow && window.GuaShenjiTools) {
      const SJ = window.GuaShenjiTools;
      const pickId = spRow.dataset.spRowId;
      const rec = (SJ.state && Array.isArray(SJ.state.selfPicks)) ? SJ.state.selfPicks.find((x) => x.pick_id === pickId) : null;
      if (rec) {
        header = `自选商品 · ${String(rec.display_product_name || rec.product_name || "").slice(0, 18)}`;
        actions.push({
          icon: "",
          label: "查看商品详情页",
          primary: true,
          run: () => SJ.viewProductDetail(rec),
        });
        actions.push({
          icon: "",
          label: "复制商品链接",
          run: () => SJ.copyProductLink(rec),
        });
        actions.push({
          icon: "",
          label: "去 1688 查找同款源头货源",
          run: () => SJ.search1688ForQueries([rec.display_product_name || rec.clean_keyword || rec.product_name]),
        });
        actions.push({
          icon: "",
          label: "商品透视 · 深挖全部带货短视频",
          run: () => SJ.openProductInsightModal(rec),
        });
        actions.push({ sep: true });
        actions.push({
          icon: "",
          label: "从商品自选库删除此款",
          danger: true,
          run: async () => {
            if (G && G.rpc) {
              await G.rpc("self_pick_delete", { pick_ids: [pickId] });
              await SJ.refreshSelfPicks();
              if (window.GuaRadarUncut && window.GuaRadarUncut.renderInPlace) window.GuaRadarUncut.renderInPlace();
              G.toast("已从商品自选库移除该商品");
            }
          },
        });
        return { header, actions };
      }
    }

    // 2. 一刀不剪 · 爆款裂变 Material Card
    const ufMatCard = target && target.closest ? target.closest(".uf-mat-card[data-mat-id]") : null;
    if (ufMatCard && window.GuaUncutFission) {
      const UF = window.GuaUncutFission;
      const mat = UF.getMaterialById(ufMatCard.dataset.matId);
      if (mat) {
        header = `待裂变原片 · ${String(mat.name || "").slice(0, 18)}`;
        actions.push({
          icon: "",
          label: "高清秒播预览此视频",
          primary: true,
          run: () => UF.openVideoPreviewModal(mat),
        });
        actions.push({
          icon: "",
          label: "仅勾选此 1 条去重（取消其他）",
          run: () => UF.selectOnlyMaterialById(mat.id),
        });
        if (mat.path && typeof UF.sendMaterialToWatermarkById === "function") {
          actions.push({
            icon: "",
            label: "先送去可视化多框去水印",
            run: () => UF.sendMaterialToWatermarkById(mat.id),
          });
        }
        if (mat.path && window.GuaShenjiTools && typeof window.GuaShenjiTools.openVideosInMaterialQc === "function") {
          actions.push({
            icon: "",
            label: "送去千川投流素材体检",
            run: () => window.GuaShenjiTools.openVideosInMaterialQc([mat.path], true),
          });
        }
        actions.push({
          icon: "",
          label: "送入 1:1 爆款复刻",
          run: () => UF.sendMaterialToCloneById(mat.id),
        });
        if (mat.path && window.GuaAutoClip && typeof window.GuaAutoClip.importAndSlicePaths === "function") {
          actions.push({
            icon: "",
            label: "送入智能切片 · 自动拆镜分类入库",
            run: () => window.GuaAutoClip.importAndSlicePaths([mat.path], { switchTab: true }),
          });
        }
        actions.push({ sep: true });
        if (mat.path) {
          actions.push({
            icon: "",
            label: "在资源管理器中定位原片",
            run: () => UF.revealLocalFile(mat.path),
          });
          actions.push({
            icon: "",
            label: "复制本地文件路径",
            run: async () => {
              if (G && G.copyToClipboard) {
                await G.copyToClipboard(mat.path);
                G.toast("已复制原片本地路径");
              }
            },
          });
        }
        actions.push({
          icon: "",
          label: "从待裂变列表移除此条",
          danger: true,
          run: () => UF.removeMaterialById(mat.id),
        });
        return { header, actions };
      }
    }

    // 3. 一刀不剪 · 爆款裂变 Output Row
    const ufOutRow = target && target.closest ? target.closest(".uf-out-row[data-out-id]") : null;
    if (ufOutRow && window.GuaUncutFission) {
      const UF = window.GuaUncutFission;
      const out = UF.getOutputById(ufOutRow.dataset.outId);
      if (out) {
        header = `裂变成片 · ${String(out.name || "").slice(0, 18)}`;
        actions.push({
          icon: "",
          label: "预览裂变成片",
          primary: true,
          run: () => UF.openVideoPreviewModal(out),
        });
        actions.push({
          icon: "",
          label: "送入 1:1 爆款复刻",
          run: () => UF.sendOutputToClone(out),
        });
        if (out.output_path && window.GuaShenjiTools && typeof window.GuaShenjiTools.openVideosInMaterialQc === "function") {
          actions.push({
            icon: "",
            label: "送去千川投流素材体检",
            run: () => window.GuaShenjiTools.openVideosInMaterialQc([out.output_path], true),
          });
        }
        if (typeof UF.exportCurrentManifestCsv === "function") {
          actions.push({
            icon: "",
            label: "导出本批次千川投流核验清单 CSV",
            run: () => UF.exportCurrentManifestCsv(),
          });
        }
        if (out.output_path) {
          actions.push({
            icon: "",
            label: "在资源管理器定位成片",
            run: () => UF.revealLocalFile(out.output_path),
          });
          actions.push({
            icon: "",
            label: "复制成片路径",
            run: async () => {
              if (G && G.copyToClipboard) {
                await G.copyToClipboard(out.output_path);
                G.toast("已复制成片路径");
              }
            },
          });
        }
        return { header, actions };
      }
    }

    // 3.5. 店铺监控 · 同行最新爆款带货视频动态 (.sm-video-row[data-sm-vid-id])
    const smVidRow = target && target.closest ? target.closest(".sm-video-row[data-sm-vid-id]") : null;
    if (smVidRow && window.GuaShopMonitor && typeof window.GuaShopMonitor.getPeerVideoById === "function") {
      const SM = window.GuaShopMonitor;
      const pv = SM.getPeerVideoById(smVidRow.dataset.smVidId);
      if (pv) {
        header = `同行监控 · ${String(pv.title || "").slice(0, 18)}`;
        actions.push({
          icon: "",
          label: "高清直连秒播预览",
          primary: true,
          run: () => SM.openVideoPreviewModal(pv),
        });
        actions.push({
          icon: "",
          label: "送入一刀不剪裂变",
          run: () => SM.sendVideosToUncut([pv]),
        });
        actions.push({
          icon: "",
          label: "送去可视化多框去水印",
          run: () => SM.sendPeerVideoToWatermark(pv.id),
        });
        actions.push({
          icon: "",
          label: "送入 1:1 爆款换品复刻",
          run: () => SM.sendVideoToClone(pv),
        });
        actions.push({ sep: true });
        if (pv.download_status === "downloaded") {
          actions.push({
            icon: "",
            label: "打开已下载本地原片",
            primary: true,
            run: () => SM.openDownloadedPeerVideo(pv.id, false),
          });
          actions.push({
            icon: "",
            label: "在资源管理器中定位文件",
            run: () => SM.openDownloadedPeerVideo(pv.id, true),
          });
        } else {
          actions.push({
            icon: "",
            label: pv.download_status === "file_missing" ? "源文件不存在 · 立即重新下载" : "无水印下载原片到本地",
            run: () => SM.downloadPeerVideosByIds([pv.id]),
          });
        }
        actions.push({ sep: true });
        actions.push({
          icon: "",
          label: "从同行监控动态删除此条",
          danger: true,
          run: () => SM.deletePeerVideoById(pv.id),
        });
        return { header, actions };
      }
    }

    // 3d. AutoClip Library Clip Card (`ac-clip-card`)
    const acCard = target && target.closest ? target.closest(".ac-clip-card[data-clip-id]") : null;
    if (acCard && window.GuaAutoClip && window.GuaAutoClip.state) {
      const AC = window.GuaAutoClip;
      const cid = acCard.dataset.clipId || "";
      const clipObj = (AC.state.allItems || []).find((x) => x.id === cid);
      if (clipObj) {
        header = `智能切片 · #${clipObj.seq_index || 1} (${clipObj.slot_label || ""})`;
        actions.push({
          icon: "",
          label: AC.state.activePreviewClipId === cid ? "关闭原地视频预览" : "原地播放预览此切片",
          primary: true,
          run: () => {
            AC.state.activePreviewClipId = AC.state.activePreviewClipId === cid ? "" : cid;
            AC.render();
          },
        });
        actions.push({
          icon: "",
          label: AC.state.selectedIds.includes(cid) ? "取消勾选参与打乱" : "勾选加入打乱序列",
          run: () => {
            if (AC.state.selectedIds.includes(cid)) {
              AC.state.selectedIds = AC.state.selectedIds.filter((x) => x !== cid);
            } else {
              AC.state.selectedIds.push(cid);
            }
            AC.render();
          },
        });
        actions.push({
          icon: "",
          label: "打乱送入多商品智能混剪",
          run: () => AC.sendShuffledClipsToRemix("shenji_multi"),
        });
        actions.push({
          icon: "",
          label: "在资源管理器中定位切片文件",
          run: () => {
            if (G && clipObj.path) G.rpc("reveal_file", { path: clipObj.path, file_path: clipObj.path }, { silent: true }).catch(() => {});
          },
        });
        actions.push({ sep: true });
        actions.push({
          icon: "",
          label: "从切片库删除此切片",
          danger: true,
          run: async () => {
            if (!G) return;
            const prod = typeof G.getActiveProduct === "function" ? G.getActiveProduct() : null;
            await G.rpc("auto_clip_delete", {
              clip_ids: [cid],
              scope: AC.state.scope,
              product_id: (prod && prod.id) || "",
            });
            await AC.refreshState();
            G.toast("已从切片库删除该切片");
          },
        });
        return { header, actions };
      }
    }

    // 3e. 多轨剪辑时间线框选裁切层右键菜单 (`.timeline-trim-selection` / `#timelineTracksArea`)
    const trimBox = target && target.closest ? target.closest(".timeline-trim-selection[data-cut-idx]") : null;
    const timelineArea = target && target.closest ? target.closest("#timelineTracksArea") : null;
    if ((trimBox || timelineArea) && G) {
      const cuts = Array.isArray(G.state && G.state.settings && G.state.settings.timeline_cuts)
        ? G.state.settings.timeline_cuts
        : [];
      header = trimBox
        ? `时间线裁切段 · ${trimBox.dataset.cutStart || ""}s – ${trimBox.dataset.cutEnd || ""}s`
        : "多轨剪辑时间线";
      if (trimBox && typeof G.removeTimelineCutAt === "function") {
        const cIdx = Number(trimBox.dataset.cutIdx);
        actions.push({
          icon: "",
          label: `取消选择此裁切段 (${trimBox.dataset.cutStart}s–${trimBox.dataset.cutEnd}s)`,
          primary: true,
          run: () => G.removeTimelineCutAt(cIdx),
        });
      }
      if (typeof G.canUndo === "function" && G.canUndo("timeline")) {
        actions.push({
          icon: "",
          label: "撤回上一步时间线操作 (Ctrl+Z)",
          run: () => G.undoLast("timeline"),
        });
      }
      if (cuts.length && typeof G.clearTimelineCuts === "function") {
        actions.push({ sep: true });
        actions.push({
          icon: "",
          label: `清除全部 ${cuts.length} 段裁切区间`,
          danger: true,
          run: () => G.clearTimelineCuts(),
        });
      }
      if (actions.length) {
        return { header, actions };
      }
    }

    // 4. Generic Page / Selected Text / Global Workbench Actions
    const selTxt = String((window.getSelection && window.getSelection().toString()) || "").trim();
    header = "瓜瓜带货大师 · 快捷操作";
    if (selTxt) {
      actions.push({
        icon: "",
        label: `复制选中文字：“${selTxt.slice(0, 10)}${selTxt.length > 10 ? "..." : ""}”`,
        primary: true,
        run: async () => {
          if (G && G.copyToClipboard) {
            await G.copyToClipboard(selTxt);
            G.toast("已复制选中文本");
          }
        },
      });
      actions.push({ sep: true });
    }

    if (G && typeof G.canUndo === "function" && G.canUndo()) {
      actions.push({
        icon: "",
        label: "撤回上一步操作 (Ctrl+Z)",
        primary: true,
        run: () => G.undoLast(),
      });
      actions.push({ sep: true });
    }

    actions.push({
      icon: "",
      label: "刷新当前模块数据",
      run: async () => {
        if (window.GuaRadarUncut && document.querySelector("#panel-radar_uncut.is-active")) {
          await window.GuaRadarUncut.refreshList();
        } else if (window.GuaUncutFission && document.querySelector("#panel-uncut_fission.is-active")) {
          await window.GuaUncutFission.refreshState();
        } else if (window.GuaAutoClip && document.querySelector("#panel-auto_clip.is-active")) {
          await window.GuaAutoClip.refreshState();
        } else if (G && typeof G.bootstrapApp === "function") {
          await G.bootstrapApp();
        }
        if (G) G.toast("已刷新当前面板数据");
      },
    });
    actions.push({
      icon: "",
      label: "打开成品导出目录 (成片导出)",
      run: () => {
        if (G && typeof G.rpc === "function") {
          G.rpc("open_folder", {}, { silent: true }).catch(() => {});
        }
      },
    });
    actions.push({
      icon: "",
      label: "一键安全清理临时缓存",
      run: async () => {
        if (window.GuaUncutFission && typeof window.GuaUncutFission.handleCleanCache === "function") {
          await window.GuaUncutFission.handleCleanCache();
        } else if (G && typeof G.rpc === "function") {
          const r = await G.rpc("clean_temp_cache", {}, { silent: true });
          G.toast(`缓存已清理（释放 ${Number((r && r.released_mb) || 0).toFixed(2)} MB）`);
        }
      },
    });
    actions.push({ sep: true });
    actions.push({
      icon: "",
      label: "打开模型与豆包账号池配置",
      run: () => {
        const mBtn = document.getElementById("btnOpenModelsModal");
        if (mBtn) mBtn.click();
      },
    });

    return { header, actions };
  }

  function renderMenuAt(clientX, clientY, spec) {
    const el = ensureStylesAndDom();
    if (!spec || !Array.isArray(spec.actions) || !spec.actions.length) {
      closeMenu();
      return;
    }

    el.innerHTML = "";
    if (spec.header) {
      const hd = document.createElement("div");
      hd.className = "gs-ctx-header";
      hd.textContent = spec.header;
      el.appendChild(hd);
    }

    spec.actions.forEach((act) => {
      if (act.sep) {
        const sep = document.createElement("div");
        sep.className = "gs-ctx-sep";
        el.appendChild(sep);
        return;
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "gs-ctx-item" + (act.primary ? " is-primary" : "") + (act.danger ? " is-danger" : "");
      btn.innerHTML = `<span class="gs-ctx-ico">${act.icon || "•"}</span><span>${act.label}</span>`;
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        closeMenu();
        if (typeof act.run === "function") {
          Promise.resolve(act.run()).catch(() => {});
        }
      });
      el.appendChild(btn);
    });

    el.style.left = "0px";
    el.style.top = "0px";
    el.hidden = false;

    const rect = el.getBoundingClientRect();
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    const left = Math.max(8, Math.min(clientX, vw - rect.width - 10));
    const top = Math.max(8, Math.min(clientY, vh - rect.height - 10));
    el.style.left = `${left}px`;
    el.style.top = `${top}px`;
  }

  function openAt(targetEl, x, y) {
    const spec = buildActionsForTarget(targetEl || document.body);
    renderMenuAt(Number(x || 120), Number(y || 120), spec);
  }

  document.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    if (menuEl && menuEl.contains(e.target)) return;
    const spec = buildActionsForTarget(e.target);
    renderMenuAt(e.clientX, e.clientY, spec);
  });

  document.addEventListener("mousedown", (e) => {
    if (menuEl && !menuEl.hidden && !menuEl.contains(e.target)) {
      closeMenu();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeMenu();
  });

  window.addEventListener("resize", closeMenu);
  window.addEventListener("scroll", closeMenu, true);

  window.GuaContextMenu = {
    openAt,
    close: closeMenu,
  };
})();
