# MultiProfile Browser Hub

<p align="center">
  <img src="static/app_icon.png" alt="MultiProfile Browser Hub" width="84" />
</p>

<p align="center">
  <strong>轻量、绿色便携、100% 本地离线的跨平台多配置 Chromium 浏览器隔离工作台</strong><br/>
  <sub>Lightweight · Portable · 100% Offline · Zero Subscription · Windows / macOS / Linux</sub>
</p>

<p align="center">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-10b981?style=flat-square" />
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-3b82f6?style=flat-square" />
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-6366f1?style=flat-square" />
  <img alt="Offline UI" src="https://img.shields.io/badge/UI-100%25%20Offline%20Zero%20CDN-0d9488?style=flat-square" />
</p>

[中文说明](#中文说明) | [核心差异与优势](#为什么选择-multiprofile-browser-hub与同类工具的核心差异) | [界面预览](#界面预览) | [快速开始](#快速开始) | [English](#english)

---

## 中文说明

**MultiProfile Browser Hub** 是一款面向前端多环境调试、QA 联调测试、多工作区会话隔离与隐私保护学习的开源多配置浏览器管理工具。无需繁琐配置、无需注册云账号、无需付费订阅，解压即可在 **Windows / macOS (Apple Silicon & Intel) / Linux** 上独立运行多个完全隔离的 Chromium 浏览器实例。

---

## 为什么选择 MultiProfile Browser Hub？（与同类工具的核心差异）

市面上常见的多开/隔离浏览器要么是动辄几百 MB 的收费云端客户端，要么是需要手动配环境、重装系统就报错的脚本工具。本项目针对这些痛点做了深度工程重构：

| 对比维度 | MultiProfile Browser Hub (本项目) | 传统商业多开浏览器 | 普通开源脚本 |
| :--- | :--- | :--- | :--- |
| **安装包体积** | **Windows 完整免安装便携包仅 ~18.5 MB** | 通常 300 MB ~ 1 GB+ | 需自行装 Python / Node 及上百 MB 驱动 |
| **隐私与数据归属** | **100% 本地离线存储**，无需注册登录，零云端上报 | 强制登录厂商账号，配置上传云端 | 参差不齐 |
| **使用成本** | **MIT 协议永久免费开源**，无环境数量限制 | 按环境数/团队人数按月订阅收费 | 免费但功能零散 |
| **重装系统 / 跨机拷贝** | **全相对路径 + 自愈启动器**：自动修复失效路径、清理残留 `SingletonLock`、自动避开 Windows 保留/占用端口 | 依赖云端同步或重装客户端 | 拷到新电脑或重装系统后常直接打不开 |
| **底层 CDP 引擎** | **自研纯 Python 轻量 RFC-6455 CDP 引擎**，零第三方驱动依赖，启动更快、优雅关窗确保 Cookie 落盘 | 私有魔改内核，更新慢、资源占用高 | 依赖 Playwright/Selenium 驱动，体积臃肿 |
| **断网 / 内网可用性** | **前端 100% 本地化（零外部 CDN）**，深浅双主题断网秒开 | 断网无法登录客户端 | 常见引用外部 Tailwind/FontAwesome CDN 导致断网界面错乱 |
| **一站式效率工具** | 内置 **离线 TOTP 2FA 保险库** + **HTTP/SOCKS5 代理测速** + **Cookie 域查看器** + **JSON 备份迁移** | 往往需配合外部插件或升级付费版 | 仅提供单一启动功能 |

---

## 界面预览

### 深邃暗夜工作台（默认主题）
![Workspace Dark](docs/screenshots/workspace-dark.png)

### 简约明亮主题（一键切换）
![Workspace Light](docs/screenshots/workspace-light.png)

### 本地离线 2FA (TOTP) 令牌保险库
![TOTP Vault](docs/screenshots/totp-vault.png)

---

## 核心功能一览

- **全独立浏览器沙箱**：每个配置独享独立 `User-Data-Dir`（Cookies / LocalStorage / Cache 零串联）与动态分配的远程调试端口，支持错峰批量多开与 CDP 优雅关闭。
- **可自定义测试环境参数**：支持为每个测试配置设置操作系统标识、窗口分辨率、User-Agent、语言、WebRTC 策略及确定性 WebGL / Canvas / Audio 测试参数。
- **极速本地存储感知**：内置文件锁预检与 `mtime` 缓存，毫秒级统计每个环境的 Cookies 数量与域名分布，并支持一键清理单个沙箱缓存。
- **本地离线 TOTP (2FA) 保险库**：内置 RFC 6238 TOTP 算法，每秒平滑倒计时刷新，点击卡片即复制，密钥仅存本机。
- **标准代理配置与测速**：支持 HTTP / HTTPS / SOCKS5（含账密认证）代理配置，内置真实出口 IP 与延迟检测。
- **完整运维体验**：支持配置克隆（自动换新参数）、批量修改分组/代理、文本批量导入导出、完整 JSON 跨平台备份与一键恢复，以及跨平台运行环境自检面板。

---

## 快速开始

### 方式一：下载 Releases 免安装压缩包（最推荐）
直接前往右侧 **[Releases](../../releases)** 页面下载对应系统压缩包并完整解压：

- **Windows (Win 10 / Win 11)**：
  1. 下载 `MultiProfile-Browser-Hub-Windows-Portable.zip`（**内置精简便携 Python 3.12 与全部依赖，无需安装 Python**）。
  2. 解压后双击 **`install_windows.bat`**（自动校验环境并创建桌面快捷方式，兼容 OneDrive 桌面）。
  3. 日常使用直接双击桌面快捷方式或 **`start_windows.bat`**。
- **macOS (Apple Silicon M1/M2/M3/M4 & Intel)**：
  1. 下载 `MultiProfile-Browser-Hub-macOS-Portable.zip`（已内置 Unix `0755` 执行权限）。
  2. 解压后双击 **`Mac_Install_and_Start.command`**（首次如提示“无法验证开发者”，右键选择“打开”即可）。
  3. 脚本会自动初始化独立虚拟环境 `runtime_mac` 并在桌面生成带图标的 **`MultiProfile Browser Hub.app`**。
- **Linux**：
  1. 下载 `MultiProfile-Browser-Hub-Linux-Portable.zip` 并解压。
  2. 终端执行 `./start_linux.sh`。

### 方式二：从源码运行
```bash
git clone https://github.com/mapleleafpzw/MultiProfile-Browser-Hub.git
cd MultiProfile-Browser-Hub
python3 -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app_runner.py
```

---

## 合规与免责声明

本项目为通用多配置浏览器隔离与本地开发测试工具，采用 MIT 协议开源：
1. 本项目**仅限用于个人网页开发调试、多环境 QA 测试、浏览器会话隔离与隐私保护技术学习**。
2. 所有配置、备忘与 2FA 密钥均仅保存在用户本机 `data/` 目录中，软件不会向任何第三方服务器上传数据。
3. 严禁将本项目用于任何违反所在国家/地区法律法规、侵害他人合法权益或违反目标网站服务条款（ToS）的用途。因不当使用产生的一切责任由使用者自行承担。

---

## English

**MultiProfile Browser Hub** is a lightweight, portable, 100% offline, cross-platform (**Windows / macOS / Linux**) isolated Chromium workspace manager designed for web development, multi-environment QA testing, and browser session isolation.

### Why MultiProfile Browser Hub?
- **Ultra-Lightweight Portable Bundle (~18.5 MB on Windows)**: Ships with a slim bundled Python 3.12 runtime — extract and run without installing Python or 500 MB+ Electron binaries.
- **100% Local & Privacy-First**: Zero cloud accounts, zero telemetry, zero subscription fees (MIT licensed).
- **Self-Healing Portable Architecture**: Relative storage paths, automatic stale `SingletonLock` cleanup, dynamic free-port allocation, and cross-machine copy-and-run portability.
- **Pure-Python Lightweight CDP Engine**: Built-in minimal RFC-6455 WebSocket CDP client (zero Playwright/Selenium driver bloat) for per-profile environment overrides and clean graceful shutdown.
- **Zero-CDN Offline UI**: Bundled Vue 3 with Dark & Light themes, offline TOTP (2FA) vault, HTTP/HTTPS/SOCKS5 proxy connectivity tester, cookie domain inspector, and JSON backup/restore.

### License
[MIT License](LICENSE)
