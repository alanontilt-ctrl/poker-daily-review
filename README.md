# PokerBankrollTracker 每日公开牌局抓取 & 每周 100+BB AI 深度复盘周报

通过 **GitHub Actions** 全自动抓取 [PokerBankrollTracker](https://pokerbankrolltracker.net/) 公开牌局，静态站点免费托管在 **GitHub Pages (`/docs`)**，全项目零第三方 Python 依赖（仅用 Python 3.12 标准库）。

## 自动运行节奏（省钱 + 高密度学习）

1. **每日自动抓取（零 AI 费用）** — `.github/workflows/daily_scrape.yml`
   - 每天北京时间 `00:15` 自动抓取前一日上传的 **50/100**、**100/200**、**200/400+** 公开牌局。
   - **默认不调用任何 AI API（零费用）**，仅运行确定性数学引擎（`scripts/hand_facts.py`）计算有效筹码、Flop/Turn/River SPR、逐街底池/赔率/MDF、精确踢脚与阻断牌，并生成中文行动线、官方回放直链、**一键复制/下载 GTO Wizard HH** 与 `🔥 100+BB` 标记。
2. **每周 100+BB AI 深度周报** — `.github/workflows/weekly_report.yml`
   - 每周一北京时间 `08:00`（支持随时手动触发）自动汇总过去 7 天所有 **`50/100` 与 `100/200` 中底池 ≥ 100BB** 的重磅牌谱。
   - 仅调用一次 **OpenRouter + Claude Sonnet 5.6（开启 Extended Thinking 深度推理）**，输出杂志级排版周报（`docs/weekly.html`）：
     - 按底池 BB 数从大到小自动分配 **`[01]`、`[02]` ... 连续编号**。
     - 周报正文、高频主题卡片、Top 重点核验清单里的每一个 `[01]` 编号都是**可点击跳转徽章**，一键直达底部对应完整牌谱卡片（含逐街行动线、底池赔率、GTO Wizard HH 一键复制/下载、官方回放原链）。

---

## 核心配置（Secrets & 知识库）

### 1. API Key（GitHub Repository Secrets）
进入仓库 **Settings → Secrets and variables → Actions → Repository secrets**：
- **`OPENROUTER_API_KEY`**（推荐）：周报默认调用 `anthropic/claude-sonnet-5.6`（开启深度推理，自动回退 `5.5` / `4.6`）。
- **`GEMINI_API_KEY`**（备用）：未配 OpenRouter 时自动回退至 `gemini-helium` / `gemini-3.5-flash-lite`。

### 2. 可持续进化的私人扑克知识库（`knowledge/`）
在 GitHub 网页直接编辑以下 3 个文件，下一次周报会自动注入给 Claude：
- [`knowledge/pool_profile.md`](knowledge/pool_profile.md)：线下 50/100 与 100/200 牌池常规规律（抽水、Ante/Straddle、群体倾向）
- [`knowledge/player_db.json`](knowledge/player_db.json)：熟人/常客玩家画像库（按昵称/别名自动匹配）
- [`knowledge/solver_lessons.json`](knowledge/solver_lessons.json)：你在 GTO Wizard 核验过的历史标准答案与经验笔记

---

## 如何配合 GTO Wizard 核验？

1. 每周打开 `weekly.html`，先浏览 Claude 提炼的 **本周核心规律** 与 **Top 100+BB 重点核验清单**。
2. 点击任意 `[01]` 编号跳转到对应牌谱，点 **📋 复制 GTO Wizard HH** 或 **⬇️ 下载 .txt**。
3. 打开 [GTO Wizard Hand Analyzer](https://app.gtowizard.com/analyze/v4/uploads)，按 `Ctrl+V` 粘贴或上传 `.txt` 即可查看精确 Solver 频率与 EV，随后把结论记入 `knowledge/solver_lessons.json`。

---

## 项目结构

```text
.github/workflows/
  daily_scrape.yml                   # 每日 00:15 零 AI 费用抓牌与网页构建
  weekly_report.yml                  # 每周一 08:00 100+BB AI 深度周报
knowledge/
  pool_profile.md                    # 牌池基准画像
  player_db.json                     # 熟人玩家倾向库
  solver_lessons.json                # GTO Wizard 实测经验库
scripts/
  daily_scrape.py                    # 锚点+二分定位 -> 顺序抓取 -> 网页生成
  hand_parser.py                     # 解析 rpStart JSON -> 中文行动线与 PokerStars HH
  hand_facts.py                      # 确定性数学/牌力/底池审计/对手备注引擎
  knowledge_loader.py                # 知识库加载与动态检索
  ai_reviewer.py                     # OpenRouter Claude Sonnet / Gemini 推理与合规校验
  site_builder.py                    # 首页与每日牌局静态页面生成
  weekly_report.py                   # 每周 100+BB 编号周报生成器
data/                                # 每日牌局 JSON、状态游标与周报缓存
docs/                                # GitHub Pages 静态站点输出（index.html / weekly.html 等）
```
