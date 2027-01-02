# PokerBankrollTracker 每日公开牌局库、内置浏览器 GTO 求解器 & 每周 100–1200BB 周报

通过 **GitHub Actions** 全自动抓取 [PokerBankrollTracker](https://pokerbankrolltracker.net/) 公开牌局，静态站点免费托管在 **GitHub Pages (`/docs`)**，内置基于 **Rust + WebAssembly (`b-inary/postflop-solver`)** 的浏览器本地 GTO 翻后求解器（按 **9人桌现金局 · 5% 抽水 · 5BB Cap · No-Flop-No-Drop** 预设）。

## 核心功能模块

1. **每日自动抓取（零 AI 费用 · 自动过滤 >1200BB）** — `.github/workflows/daily_scrape.yml`
   - 每天北京时间 `00:15` 自动抓取前一日上传的 **50/100**、**100/200**、**200/400+** 公开牌局，自动剔除底池 **> 1200BB** 的异常超大底池。
   - **完全无每日 AI 复盘（零费用）**，纯牌谱归档页提供中文行动线、代码校验硬数据、一键复制/下载 GTO Wizard HH，以及**内置浏览器本地 GTO 求解器**。
2. **⚡ 网页内置浏览器本地 GTO 求解器（纯本地 CPU 运算 · 零费用）**
   - 每手翻后牌局旁直接点击 **`⚡ 本地求解`**，在浏览器后台 Web Worker 中运行编译自 Rust 开源引擎 [`b-inary/postflop-solver`](https://github.com/b-inary/postflop-solver)（AGPL-3.0）的 WebAssembly 求解器（DCFR + 精确花色同构）。
   - 自动注入 **9-Max Cash · 5% 抽水 · 5BB Cap** 的对应位置 OOP/IP 起始范围、Flop/Turn/River 起始底池与有效后手；支持实时收敛进度、Hero 具体手牌精确策略与 EV/胜率、13×13 策略热力图与花色组合明细，以及交互式动作树和转/河牌发牌推演。
3. **每周 100–1200BB 大底池深度周报 (`docs/weekly.html`)** — `.github/workflows/weekly_report.yml`
   - 每周一北京时间 `08:00` 自动汇总过去 7 天 `50/100` 与 `100/200` 中底池 **100–1200BB** 的大底池牌谱，按底池从大到小编号 `[01]`、`[02]` ...，调用 Claude Sonnet 5.6（深度思考）提炼重点复核手牌与高频专题。
4. **2026 年度分级别玩家池倾向规律 (`docs/pool_2026.html`)** — `.github/workflows/backfill_2026_pool.yml`
   - 分别统计 `50/100` 与 `100/200` 两个级别的 2026 全年宏观玩家池行为特征（严格不分析单一手牌）。

---

## 核心配置（Secrets & 知识库）

- **`OPENROUTER_API_KEY`**（推荐）：周报与 2026 玩家池报告默认调用 `anthropic/claude-sonnet-5.6`（开启深度推理）。
- **`GEMINI_API_KEY`**（备用）：未配 OpenRouter 时自动回退。
- **私人扑克知识库 (`knowledge/`)**：`pool_profile.md`、`player_db.json`、`solver_lessons.json`。

## 开源许可说明

内置 WebAssembly 求解器封装（`wasm_solver/`）基于 [b-inary/postflop-solver](https://github.com/b-inary/postflop-solver) 构建，遵循 **GNU AGPL-3.0-or-later** 许可协议，详见 [`docs/wasm-solver/LICENSE.txt`](docs/wasm-solver/LICENSE.txt)。
