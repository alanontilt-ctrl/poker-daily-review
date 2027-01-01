# PokerBankrollTracker 每日公开牌局 & 50/100 · 100/200 AI 深度复盘

每天北京时间 `00:15` 通过 **GitHub Actions** 自动抓取 [PokerBankrollTracker](https://pokerbankrolltracker.net/) 前一日上传的公开牌局：
- **50/100 级别（AI 复盘）**：自动解析完整逐街行动线 + 调用 **LLM API（Gemini / OpenAI 兼容接口）** 生成 **GTO 框架 + 线下 50/100 实战剥削复盘** + **一键导出 GTO Wizard HH**
- **100/200 级别（AI 复盘）**：自动解析完整逐街行动线 + 生成 **GTO 框架 + 线下 100/200 实战剥削复盘** + **一键导出 GTO Wizard HH**
- **200/400+ 级别**：含 200/400、300/600、500/1000、1000/2000+ 公开牌局汇总（支持底牌/公共牌预览、已看/收藏进度与一键复制 HH）

全项目零第三方 Python 依赖（仅用 Python 3.12 标准库），静态页面自动托管在 **GitHub Pages (`/docs`)**，完全免费。

---

## 快速上线步骤（5 分钟完成）

### 1. 创建 GitHub 仓库并推送本项目
在 GitHub 新建一个公开仓库（例如 `poker-daily-review`），将本文件夹内的全部文件上传或推送到 `main` 分支。

### 2. 开启 GitHub Pages
进入仓库 **Settings → Pages**：
- **Source**: `Deploy from a branch`
- **Branch**: `main` / `/docs`
- 点击 **Save**，约 1 分钟后即可通过 `https://<你的用户名>.github.io/<仓库名>/` 访问。

### 3. 配置 AI 复盘 API Key（三选一，推荐 OpenRouter + Claude Sonnet）
进入仓库 **Settings → Secrets and variables → Actions → Repository secrets**，点击 **New repository secret**：

- **方案 A：OpenRouter 双模型分层（推荐，自动优先使用）**
  - Secret 名称：`OPENROUTER_API_KEY`
  - Secret 值：从 [OpenRouter Keys](https://openrouter.ai/keys) 获取的 API Key（`sk-or-v1-...`）
  - **大底池（50/100 与 100/200 中 Pot ≥ 50BB）**：默认 **`anthropic/claude-sonnet-5.6`**（自动回退 `5.5` / `4.6`；可在 Variables 改 `OPENROUTER_MODEL`）
  - **小底池（Pot < 50BB）**：默认 **`deepseek/deepseek-chat`**（成本仅约 Sonnet 的 1/10；可在 Variables 改 `OPENROUTER_CHEAP_MODEL` 或 `BIG_POT_BB_THRESHOLD`）

- **方案 B：使用 Google Gemini API**
  - Secret 名称：`GEMINI_API_KEY`
  - Secret 值：从 [Google AI Studio](https://aistudio.google.com/apikey) 获取的 API Key
  - 默认模型：`gemini-helium`（支持自动回退 `gemini-3.5-flash-lite`；如需指定，可在 Variables 里设置 `GEMINI_MODEL`）

- **方案 C：使用 DeepSeek / OpenAI 等兼容接口**
  - Secret 名称：`OPENAI_API_KEY`
  - 如使用 DeepSeek / OpenRouter，可在 **Variables** 里额外设置：
    - `OPENAI_BASE_URL`（例如 `https://api.deepseek.com/v1`）
    - `OPENAI_MODEL`（例如 `deepseek-chat` 或 `gpt-4o-mini`）

> 未配置 API Key 时抓取与静态站点仍会正常运行，100/200 页面会展示完整行动线并提示“待复盘”；后续补齐 Key 后，在 Actions 手动触发勾选 `rebuild_only` 即可零重复抓取直接补全 AI 复盘。

### 4. 手动试跑一次
进入仓库 **Actions → Daily Poker Scrape & 100/200 AI Review → Run workflow**：
- 留空 `date` 即抓昨天（北京时间）；也可手动填任意日期如 `2026-12-31`。
- 以后每天北京时间 `00:15` 会自动运行并更新网页。

---

## 如何安全配合你的 GTO Wizard 账号使用？

> **为什么不在 GitHub Actions 里直接登录/爬取 GTO Wizard？**  
> GTO Wizard 没有公开自动化 API，在云端脚本里存账号 Cookie 或高频爬取存在**触发风控、封禁付费账号**的风险。

本项目采用更安全高效的 **“AI 每日全自动初筛 + GTO Wizard 一键精准核验”** 工作流：
1. 每天早上打开你的网站，先看 AI 已经写好的 100/200 逐街复盘、评分与关键标签（如 `大底池 ≥50BB`、`决策点`、`河牌抓鸡`）。
2. 每手 100/200 复盘卡片里都附带了 **GTO Wizard 查库指引** 与 **📋 复制 GTO Wizard HH** 按钮。
3. 遇到想看精确 Solver 频率和 EV Loss 的重点牌局，点一下 **复制 HH** → 点 **打开 GTO Wizard ↗**（用你浏览器里已登录的账号）→ 在 Hand Analyzer 里粘贴导入即可秒出精确解。

---

## 项目结构

```text
.github/workflows/daily_scrape.yml   # GitHub Actions 定时任务与自动发布
scripts/
  daily_scrape.py                    # 主入口：锚点+二分定位 -> 顺序抓取 -> 100/200 复盘 -> 生成网页
  hand_parser.py                     # 解析 rpStart JSON -> 中文行动线、SPR、PokerStars HH 导出
  ai_reviewer.py                     # Gemini / OpenAI 兼容 API 复盘模块（带本地 JSON 缓存）
  site_builder.py                    # 静态网页生成器
data/
  state.json                         # 上次抓取 Hand-ID 游标
  manifest.json                      # 每日目录索引
  hands_YYYY-MM-DD.json              # 每日结构化牌局数据
  reviews_50_100_YYYY-MM-DD.json     # 每日 50/100 AI 复盘缓存
  reviews_100_200_YYYY-MM-DD.json    # 每日 100/200 AI 复盘缓存
docs/                                # GitHub Pages 静态站点输出目录
```
