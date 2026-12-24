<div align="center">

<img src="assets/brand/guashop_logo.png" width="82" height="82" alt="GuaShop AI Studio Logo" />

# 瓜瓜带货大师 · GuaShop AI Studio

**全品类电商短视频 AI 1:1 爆款复刻 · 全网选品透视 · 一刀不剪硬件裂变工作台**

<p>
  <img src="https://img.shields.io/badge/Release-v1.0.0-2563EB?style=flat-square" alt="Release v1.0.0" />
  <img src="https://img.shields.io/badge/Python-3.10%20~%203.12-0F172A?style=flat-square&logo=python&logoColor=white" alt="Python 3.10-3.12" />
  <img src="https://img.shields.io/badge/Desktop-PySide6%20%2B%20Edge%20Core-059669?style=flat-square" alt="PySide6 Desktop" />
  <img src="https://img.shields.io/badge/Protocol-HTTP%20%26%20Stdio%20MCP-7C3AED?style=flat-square" alt="MCP Server" />
  <img src="https://img.shields.io/badge/License-GNU%20AGPL--3.0-DC2626?style=flat-square" alt="AGPL-3.0" />
  <img src="https://img.shields.io/badge/WeChat-Jack775555-16A34A?style=flat-square&logo=wechat&logoColor=white" alt="WeChat Jack775555" />
</p>

<p>
  <a href="#核心能力矩阵">核心能力矩阵</a> &nbsp;|&nbsp;
  <a href="#系统架构管线">系统架构管线</a> &nbsp;|&nbsp;
  <a href="#界面实景总览">界面实景总览</a> &nbsp;|&nbsp;
  <a href="#快速部署启动">快速部署启动</a> &nbsp;|&nbsp;
  <a href="#模型与豆包账号池并发接入">模型与豆包账号池</a> &nbsp;|&nbsp;
  <a href="#外置浏览器插件与全局-mcp">浏览器插件与 MCP</a>
</p>

<br/>

<img src="docs/assets/hero_showcase.png" width="100%" alt="GuaShop AI Studio Hero Showcase" />

</div>

<br/>

---

## 核心能力矩阵

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>01 / AI 1:1 爆款复刻引擎</h3>
      <p>从原片逐帧结构取证到目标新商品视觉锁定，实现先验图、后出片的可控工业化复刻闭环：</p>
      <ul>
        <li><b>常驻多线程极速拆解与双流校准</b>：常驻多线程池并发执行硬切/运镜检测、<code>YuNet</code> 5 关键点人脸锁位与四象限 <code>RapidOCR</code> 去字幕去角标，20 秒级原片无字底版提取仅需约 4~6 秒；同步结合 <code>Faster-Whisper</code> 自动校准同音错字。</li>
        <li><b>商品主图去海报字与 1:1 换人换品</b>：自动剥离电商主图顶部平面海报横幅并提取纯净实物主体，逐格原位锁定原片全景/中景/手部微距景别与身体姿态，1:1 替换目标新人物与新商品。</li>
        <li><b>左右对比宫格与画笔圈选重绘</b>：提交生视频前先生成「左原片无字底版 vs 右替换复刻宫格」，支持对任意单格圈选涂抹局部重绘（支持 <code>Ctrl+Z</code> 逐笔撤回与自定义贴图替换）。</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>02 / 全网选品榜与 30 天决策透视</h3>
      <p>将主流电商选品后台直接装进本地工作台，消除频繁切屏与驱动风控干扰：</p>
      <ul>
        <li><b>原生 Edge 内核零风控内嵌工作区</b>：支持抖音电商罗盘、巨量百应、巨量千川、蝉妈妈、快手磁力金牛、微信视频号直接内嵌与独立本机 Cookie 留存。</li>
        <li><b>行内近 30 天四栏决策数据透视</b>：一键展开销售渠道结构、受众人群画像（登录百应后跨标签自动补齐）、内容转化率与达人月销表现。</li>
        <li><b>外置 MV3 插件同步 + 1688 搜同款</b>：外部 Edge / Chrome 浏览任意榜单可直推本地复刻或裂变队列，内置一键 1688 以图搜同款货源与保本 ROI 双口径测算。</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>03 / 一刀不剪 · 千川首发硬件裂变</h3>
      <p>面向巨量千川投流与多平台矩阵分发的高吞吐音视频异化管线：</p>
      <ul>
        <li><b>多平台首发防重参数包</b>：针对抖音/巨量千川、快手、视频号内置正向微加速、动态连续微呼吸推拉、频域暗水印粉碎、真机 GPS 与二进制机型原子注入、第 0 帧海报压入及 YuNet 人脸追踪遮挡。</li>
        <li><b>多批次 FIFO 排队与双通道日志</b>：持续送入新素材自动排队不顶替在跑任务，页面内黑底控制台与独立外挂日志长窗口同步输出转码进度与 <code>128-bit dHash</code> 差异度验重结果。</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>04 / 多账号多线程并发 & 全局 MCP</h3>
      <p>兼顾大批量矩阵并发吞吐与外部 AI Agent 自动化编排接入：</p>
      <ul>
        <li><b>豆包账号池多号多线程调度</b>：长视频自动切分多段，单条多段与批量队列均通过全局并发信号量同时调度多个空闲账号并行生图、生视频，异常账号自动隔离换号补齐。</li>
        <li><b>本机 DPAPI 密钥保险箱</b>：本仓库不预置任何私人密钥，用户配置的 API Key 全程经 Windows DPAPI 硬件级加密存储于本地 <code>data/</code>。</li>
        <li><b>HTTP + Stdio 双模 MCP 服务</b>：内置标准 Model Context Protocol 服务端（<code>mcp_server.py</code>），支持 Codex CLI、Claude Desktop 等外部智能体全权限调用。</li>
      </ul>
    </td>
  </tr>
</table>

---

## 系统架构管线

<div align="center">
  <img src="docs/assets/architecture.svg" width="100%" alt="GuaShop AI Studio End-to-End Architecture" />
</div>

---

## 界面实景总览

<div align="center">
  <p><b>1:1 爆款复刻 · 左原片无字底版 vs 右 AI 替换复刻宫格（支持单格圈选涂抹重绘与逐镜台词微调）</b></p>
  <img src="docs/assets/ui_clone_compare.png" width="100%" alt="1:1 Storyboard Left-Right Comparison & Brush Inpaint" />
</div>

<br/>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <p><b>全网爆款选品榜 · 内嵌罗盘与近 30 天四栏决策透视</b></p>
      <img src="docs/assets/ui_radar_insight.png" width="100%" alt="Embedded Compass & 30-Day Product Decision Insight" />
    </td>
    <td width="50%" align="center" valign="top">
      <p><b>一刀不剪 · 千川首发硬件去重裂变与实时遥测日志</b></p>
      <img src="docs/assets/ui_uncut_fission.png" width="100%" alt="Uncut Hardware Fission Pipeline" />
    </td>
  </tr>
</table>

<br/>

<div align="center">
  <p><b>模型配置中心 · 豆包账号池三通道并发接入与实时可用号监控看板</b></p>
  <img src="docs/assets/ui_doubao_pool.png" width="88%" alt="Doubao Account Pool 3-Channel Concurrency Center" />
</div>

---

## 快速部署启动

### 环境要求
- **操作系统**：Windows 10 / Windows 11 (64-bit)
- **运行环境**：Python `3.10 ~ 3.12`（安装时勾选 `Add Python to PATH`）及系统自带 Microsoft Edge 浏览器
- **可选加速**：NVIDIA 独立显卡（自动启用 `h264_nvenc` 硬件编码与本地 `Faster-Whisper` / `Qwen3-TTS` CUDA 加速）

### 方式一：双击一键部署并启动（推荐）
1. 克隆或下载本仓库到本地非系统盘目录（如 `D:\guashop-ai-studio`）：
   ```powershell
   git clone https://github.com/jacksongua8221-cell/guashop-ai-studio.git
   cd guashop-ai-studio
   ```
2. 双击根目录下的 **`启动工作台.cmd`**（首次运行将自动创建独立 `.venv` 虚拟环境并安装 `requirements.txt` 全部依赖，随后直接拉起桌面工作台）。
3. 启动后可点击左下角 **「环境检测」**，一键检查或自动下载补齐 FFmpeg、Faster-Whisper 语音模型及可选的本地 Qwen3-TTS 零样本声音克隆环境。

### 方式二：命令行手动运行
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

---

## 模型与豆包账号池并发接入

点击工作台右上角 **「模型」** 按钮即可统一管理所有 AI 通道（所有密钥仅加密保存在用户本机）：

<table>
  <tr>
    <td width="52%" valign="top">
      <h4>通道 A：豆包账号池一键三通道并发（推荐）</h4>
      <ul>
        <li>在 <b>「模型配置中心 / 豆包账号池」</b> 弹窗内点击 <b>「前往豆包账号池获取密钥 (web.008.chat)」</b>，直接访问 <a href="https://web.008.chat">https://web.008.chat</a>。</li>
        <li>填入 1 个账号池密钥（<code>sk-u...</code>）并点击 <b>「保存并一键接入三通道」</b>，即可同步接通：
          <ol>
            <li><b>多模态对话与商品实拍图识图</b></li>
            <li><b>Seedream 2K 无水印对比宫格生图</b>（多号并发）</li>
            <li><b>Seedance 2.0 无水印视频生成</b>（多段并发 + 失败自动换号补齐）</li>
          </ol>
        </li>
        <li>如需开通账号池或咨询高并发额度，可添加作者微信：<b><code>Jack775555</code></b>。</li>
      </ul>
    </td>
    <td width="48%" valign="top">
      <h4>通道 B：官方公开 API 与本地模型</h4>
      <ul>
        <li><b>文字与多模态识图</b>：火山引擎方舟（<code>ark.cn-beijing.volces.com</code>）、DeepSeek 官方 API、阿里云百炼（Qwen-Plus / Qwen-VL）、硅基流动、Gemini、OpenAI 兼容网关。</li>
        <li><b>生图与视频生成</b>：火山方舟 Seedream / Seedance、Gemini 多图参考生图、OpenAI GPT-Image、Sub2API / NewAPI / SRAPI 等全协议多图参考中转网关（内置一键连通性测试）、阿里云百炼 Wan2.2 动作复刻及本地 ChatGPT 订阅版 <code>Codex CLI</code>。</li>
        <li><b>语音合成与字幕对齐</b>：内置免费 <code>Edge-TTS</code> 多音色合成与离线 <code>Faster-Whisper</code> 逐字对齐，支持接入本地 <code>Qwen3-TTS</code> 声音克隆、火山语音、MiniMax 与阿里云语音。</li>
      </ul>
    </td>
  </tr>
</table>

---

## 外置浏览器插件与全局 MCP

### 1. 安装外置 Edge / Chrome MV3 同步插件
1. 在 Edge 地址栏打开 `edge://extensions/`（或 Chrome 打开 `chrome://extensions/`），开启 **「开发人员模式」**。
2. 点击 **「加载解压缩的扩展」**，选择仓库内的 `extensions/guashop-helper` 目录。
3. 浏览抖音、罗盘、百应、千川、蝉妈妈、快手或视频号时，可直接将单条或整页无水印源视频一键推入本地工作台。

### 2. 接入全局 MCP 协议服务
工作台运行时默认在本地 `http://127.0.0.1:18790/mcp` 暴露标准 Streamable HTTP MCP 接口；亦可双击 **`一键接入全局MCP.cmd`**（或执行 `mcp_server.py`）以 Stdio 模式挂载至外部 AI 编程助手：
```powershell
codex mcp add guashop -- "D:\guashop-ai-studio\.venv\Scripts\python.exe" "D:\guashop-ai-studio\mcp_server.py"
```

---

## 工程目录结构

```text
guashop-ai-studio/
├── guashop_app/             # Python 核心引擎（1:1取证复刻、选品工作区、一刀不剪硬件管线、多通道模型与语音中枢、PySide6桌面壳）
├── ui/                      # 原生桌面前端界面（模块化 HTML5 / CSS3 / Vanilla JS，零前端构建打包负担）
├── extensions/
│   └── guashop-helper/      # 标准 Chromium / Edge Manifest V3 外置浏览器同步扩展
├── assets/                  # 内置 SIL OFL 开源商用字体、多层带货音效、透明贴纸与离线 YuNet 人脸检测模型
├── docs/
│   └── assets/              # 架构流程图与 2x 高分屏工作台界面预览资产
├── tests/                   # 隐私安全边界、零密钥默认态与桌面 UI 启动自动化测试套件
├── main.py                  # 桌面工作台主入口
├── mcp_server.py            # HTTP + Stdio 双模全局 MCP 协议服务端
├── requirements.txt         # Python 运行时依赖清单
├── install_env.ps1          # 虚拟环境与国内镜像自动回退安装脚本
├── 启动工作台.cmd            # Windows 一键部署启动入口
└── LICENSE                  # GNU Affero General Public License v3.0
```

---

## 开源协议与作者联系

- **作者联系**：微信 **`Jack775555`**（点击软件顶栏 `by微信：Jack775555` 可直接复制，欢迎交流电商短视频 AI 自动化与豆包账号池通道接入）
- **开源许可**：本项目采用 **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)** 协议开源。任何修改、二次开发、打包分发或通过网络提供基于本项目的衍生服务，均须采用相同 `AGPL-3.0` 协议完整公开源码，并完整保留原作者版权声明与联系标识（`Copyright (C) 2026 Jack Lee · by微信：Jack775555`），严禁抹除署名进行闭源商业倒卖。
