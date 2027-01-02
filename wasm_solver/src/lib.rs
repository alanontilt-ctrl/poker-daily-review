use postflop_solver::*;
use serde::{Deserialize, Serialize};
use wasm_bindgen::prelude::*;

const RANKS: [char; 13] = [
    '2', '3', '4', '5', '6', '7', '8', '9', 'T', 'J', 'Q', 'K', 'A',
];
const SUITS: [char; 4] = ['c', 'd', 'h', 's'];
const MATRIX_RANKS: [char; 13] = [
    'A', 'K', 'Q', 'J', 'T', '9', '8', '7', '6', '5', '4', '3', '2',
];

// Practical memory guards for browser wasm32 linear memory (bytes)
const UNCOMPRESSED_LIMIT_BYTES: u64 = 96 * 1024 * 1024;
const DEFAULT_AUTO_FIT_TARGET_MB: u64 = 240;
const COMPRESSED_LIMIT_BYTES: u64 = 360 * 1024 * 1024;

#[derive(Deserialize, Clone)]
struct InitConfig {
    street: String,
    flop: String,
    #[serde(default)]
    turn: String,
    #[serde(default)]
    river: String,
    oop_range: String,
    ip_range: String,
    starting_pot: i32,
    effective_stack: i32,
    #[serde(default = "default_rake_rate")]
    rake_rate: f64,
    #[serde(default)]
    rake_cap: f64,
    #[serde(default)]
    flop_bet_oop: String,
    #[serde(default)]
    flop_raise_oop: String,
    #[serde(default)]
    flop_bet_ip: String,
    #[serde(default)]
    flop_raise_ip: String,
    #[serde(default)]
    turn_bet_oop: String,
    #[serde(default)]
    turn_raise_oop: String,
    #[serde(default)]
    turn_bet_ip: String,
    #[serde(default)]
    turn_raise_ip: String,
    #[serde(default)]
    river_bet_oop: String,
    #[serde(default)]
    river_raise_oop: String,
    #[serde(default)]
    river_bet_ip: String,
    #[serde(default)]
    river_raise_ip: String,
    #[serde(default)]
    disable_turn_donk: bool,
    #[serde(default)]
    disable_river_donk: bool,
    #[serde(default)]
    max_flop_raises: usize,
    #[serde(default = "default_auto_fit")]
    auto_fit: bool,
    #[serde(default)]
    max_mem_mb: Option<u64>,
    #[serde(default = "default_add_allin")]
    add_allin_threshold: f64,
    #[serde(default = "default_force_allin")]
    force_allin_threshold: f64,
    #[serde(default = "default_merging")]
    merging_threshold: f64,
}

fn default_rake_rate() -> f64 {
    0.05
}
fn default_auto_fit() -> bool {
    true
}
fn default_add_allin() -> f64 {
    1.5
}
fn default_force_allin() -> f64 {
    0.15
}
fn default_merging() -> f64 {
    0.1
}

#[derive(Serialize)]
struct InitResult {
    oop_combos: usize,
    ip_combos: usize,
    memory_mb: f64,
    compressed: bool,
    starting_pot: i32,
    effective_stack: i32,
    rake_rate: f64,
    rake_cap: f64,
    initial_exploitability_pct: f32,
    auto_adjusted: bool,
    applied_profile: String,
    simd: bool,
}

#[derive(Serialize)]
struct StepResult {
    iteration: u32,
    exploitability: Option<f32>,
    exploitability_pct: Option<f32>,
}

#[derive(Serialize)]
struct ActionInfo {
    index: usize,
    kind: String,
    amount: i32,
    label: String,
    agg_freq: f32,
}

#[derive(Serialize)]
struct ChanceCardInfo {
    id: u8,
    card: String,
}

#[derive(Serialize)]
struct ComboBreakdown {
    c: String,
    w: f32,
    freqs: Vec<f32>,
    ev: Option<f32>,
    eq: f32,
}

#[derive(Serialize)]
struct MatrixCell {
    hand: String,
    weight: f32,
    freqs: Vec<f32>,
    ev: Option<f32>,
    eq: f32,
    combos: Vec<ComboBreakdown>,
}

#[derive(Serialize)]
struct HeroResult {
    cards: String,
    player: usize,
    in_acting_range: bool,
    weight: f32,
    equity: f32,
    ev: Option<f32>,
    freqs: Vec<f32>,
    action_evs: Option<Vec<f32>>,
}

#[derive(Serialize)]
struct NodeState {
    node_type: String,
    player: i32,
    finalized: bool,
    iteration: u32,
    board: Vec<String>,
    breadcrumbs: Vec<String>,
    starting_pot: i32,
    effective_stack: i32,
    total_bet_oop: i32,
    total_bet_ip: i32,
    current_pot: i32,
    actions: Vec<ActionInfo>,
    possible_cards: Vec<ChanceCardInfo>,
    range_eq_oop: f32,
    range_eq_ip: f32,
    range_ev_oop: Option<f32>,
    range_ev_ip: Option<f32>,
    hero: Option<HeroResult>,
    matrix_player: usize,
    matrix: Vec<MatrixCell>,
}

struct TreeProfileSpec {
    label: &'static str,
    flop_bet_oop: String,
    flop_raise_oop: String,
    flop_bet_ip: String,
    flop_raise_ip: String,
    turn_bet_oop: String,
    turn_raise_oop: String,
    turn_bet_ip: String,
    turn_raise_ip: String,
    river_bet_oop: String,
    river_raise_oop: String,
    river_bet_ip: String,
    river_raise_ip: String,
    disable_turn_donk: bool,
    disable_river_donk: bool,
    max_flop_raises: usize,
    add_allin_threshold: f64,
    force_allin_threshold: f64,
    merging_threshold: f64,
}

fn card_to_str(c: Card) -> String {
    let r = (c >> 2) as usize;
    let s = (c & 3) as usize;
    if r < 13 && s < 4 {
        format!("{}{}", RANKS[r], SUITS[s])
    } else {
        "??".to_string()
    }
}

fn hole_to_str(c1: Card, c2: Card) -> String {
    let hi = c1.max(c2);
    let lo = c1.min(c2);
    format!("{}{}", card_to_str(hi), card_to_str(lo))
}

fn parse_hero_pair(s: &str) -> Option<(Card, Card)> {
    let cleaned: String = s.chars().filter(|c| !c.is_whitespace()).collect();
    if cleaned.len() != 4 {
        return None;
    }
    let c1 = card_from_str(&cleaned[0..2]).ok()?;
    let c2 = card_from_str(&cleaned[2..4]).ok()?;
    if c1 == c2 {
        return None;
    }
    Some((c1.min(c2), c1.max(c2)))
}

fn parse_bet_options(bet: &str, raise: &str) -> Result<BetSizeOptions, String> {
    let b = bet.trim();
    let r = raise.trim();
    if b.is_empty() && r.is_empty() {
        return Ok(BetSizeOptions::default());
    }
    BetSizeOptions::try_from((b, r))
}

fn collect_excess_flop_raises(
    tree: &mut ActionTree,
    max_raises: usize,
    raises_so_far: usize,
    to_remove: &mut Vec<Vec<Action>>,
) {
    if tree.is_terminal_node() || tree.is_chance_node() {
        return;
    }
    let actions = tree.available_actions().to_vec();
    for act in actions {
        match act {
            Action::Raise(_) => {
                if raises_so_far >= max_raises {
                    let mut line = tree.history().to_vec();
                    line.push(act);
                    to_remove.push(line);
                } else if tree.play(act).is_ok() {
                    collect_excess_flop_raises(tree, max_raises, raises_so_far + 1, to_remove);
                    let _ = tree.undo();
                }
            }
            Action::Check | Action::Bet(_) => {
                if tree.play(act).is_ok() {
                    collect_excess_flop_raises(tree, max_raises, raises_so_far, to_remove);
                    let _ = tree.undo();
                }
            }
            _ => {}
        }
    }
}

fn prune_flop_raises(tree: &mut ActionTree, max_raises: usize) {
    if max_raises == 0 {
        return;
    }
    tree.back_to_root();
    let mut lines = Vec::new();
    collect_excess_flop_raises(tree, max_raises, 0, &mut lines);
    tree.back_to_root();
    for line in lines {
        let _ = tree.remove_line(&line);
    }
    tree.back_to_root();
}

fn build_game_from_profile(
    card_config: &CardConfig,
    initial_state: BoardState,
    starting_pot: i32,
    effective_stack: i32,
    rake_rate: f64,
    rake_cap: f64,
    prof: &TreeProfileSpec,
) -> Result<PostFlopGame, String> {
    let flop_oop = parse_bet_options(&prof.flop_bet_oop, &prof.flop_raise_oop)
        .map_err(|e| format!("Flop OOP 尺度错误: {e}"))?;
    let flop_ip = parse_bet_options(&prof.flop_bet_ip, &prof.flop_raise_ip)
        .map_err(|e| format!("Flop IP 尺度错误: {e}"))?;
    let turn_oop = parse_bet_options(&prof.turn_bet_oop, &prof.turn_raise_oop)
        .map_err(|e| format!("Turn OOP 尺度错误: {e}"))?;
    let turn_ip = parse_bet_options(&prof.turn_bet_ip, &prof.turn_raise_ip)
        .map_err(|e| format!("Turn IP 尺度错误: {e}"))?;
    let river_oop = parse_bet_options(&prof.river_bet_oop, &prof.river_raise_oop)
        .map_err(|e| format!("River OOP 尺度错误: {e}"))?;
    let river_ip = parse_bet_options(&prof.river_bet_ip, &prof.river_raise_ip)
        .map_err(|e| format!("River IP 尺度错误: {e}"))?;

    let turn_donk_sizes = if prof.disable_turn_donk {
        Some(DonkSizeOptions::default())
    } else {
        None
    };
    let river_donk_sizes = if prof.disable_river_donk {
        Some(DonkSizeOptions::default())
    } else {
        None
    };

    let tree_config = TreeConfig {
        initial_state,
        starting_pot,
        effective_stack,
        rake_rate,
        rake_cap,
        flop_bet_sizes: [flop_oop, flop_ip],
        turn_bet_sizes: [turn_oop, turn_ip],
        river_bet_sizes: [river_oop, river_ip],
        turn_donk_sizes,
        river_donk_sizes,
        add_allin_threshold: prof.add_allin_threshold,
        force_allin_threshold: prof.force_allin_threshold,
        merging_threshold: prof.merging_threshold,
    };

    let mut action_tree =
        ActionTree::new(tree_config).map_err(|e| format!("下注树构建失败: {e}"))?;
    if initial_state == BoardState::Flop && prof.max_flop_raises > 0 {
        prune_flop_raises(&mut action_tree, prof.max_flop_raises);
    }

    PostFlopGame::with_config(card_config.clone(), action_tree)
        .map_err(|e| format!("牌局初始化失败: {e}"))
}

fn format_action(act: Action) -> (String, i32, String) {
    match act {
        Action::Fold => ("Fold".to_string(), 0, "弃牌 Fold".to_string()),
        Action::Check => ("Check".to_string(), 0, "过牌 Check".to_string()),
        Action::Call => ("Call".to_string(), 0, "跟注 Call".to_string()),
        Action::Bet(a) => ("Bet".to_string(), a, format!("下注 {:.1} BB", a as f64 / 10.0)),
        Action::Raise(a) => ("Raise".to_string(), a, format!("加注 {:.1} BB", a as f64 / 10.0)),
        Action::AllIn(a) => ("AllIn".to_string(), a, format!("全下 {:.1} BB", a as f64 / 10.0)),
        Action::Chance(c) => ("Chance".to_string(), c as i32, card_to_str(c)),
        Action::None => ("None".to_string(), 0, "None".to_string()),
    }
}

fn hand_matrix_index(c1: Card, c2: Card) -> (usize, usize) {
    let hi = c1.max(c2);
    let lo = c1.min(c2);
    let r_hi = (hi >> 2) as usize;
    let s_hi = (hi & 3) as usize;
    let r_lo = (lo >> 2) as usize;
    let s_lo = (lo & 3) as usize;
    let idx_hi = 12 - r_hi;
    let idx_lo = 12 - r_lo;
    if r_hi == r_lo {
        (idx_hi, idx_hi)
    } else if s_hi == s_lo {
        (idx_hi, idx_lo)
    } else {
        (idx_lo, idx_hi)
    }
}

fn matrix_hand_name(row: usize, col: usize) -> String {
    if row == col {
        format!("{}{}", MATRIX_RANKS[row], MATRIX_RANKS[col])
    } else if row < col {
        format!("{}{}s", MATRIX_RANKS[row], MATRIX_RANKS[col])
    } else {
        format!("{}{}o", MATRIX_RANKS[col], MATRIX_RANKS[row])
    }
}

#[wasm_bindgen]
pub fn has_simd() -> bool {
    cfg!(target_feature = "simd128")
}

#[wasm_bindgen]
pub struct BrowserSolver {
    game: Option<PostFlopGame>,
    iteration: u32,
    finalized: bool,
    breadcrumbs: Vec<String>,
    // Root equities are invariant throughout DCFR solving; caching avoids
    // repeating 990-board Flop equity evaluation during live previews.
    root_eq_cache: Option<(Vec<f32>, Vec<f32>)>,
}

impl Default for BrowserSolver {
    fn default() -> Self {
        Self::new()
    }
}

#[wasm_bindgen]
impl BrowserSolver {
    #[wasm_bindgen(constructor)]
    pub fn new() -> BrowserSolver {
        #[cfg(target_arch = "wasm32")]
        console_error_panic_hook::set_once();
        BrowserSolver {
            game: None,
            iteration: 0,
            finalized: false,
            breadcrumbs: Vec::new(),
            root_eq_cache: None,
        }
    }

    pub fn init_game(&mut self, config_json: &str) -> Result<String, JsValue> {
        self.init_game_inner(config_json)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn step(&mut self, iterations: u32) -> Result<String, JsValue> {
        self.step_inner(iterations, true)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn step_fast(&mut self, iterations: u32, check_expl: bool) -> Result<String, JsValue> {
        self.step_inner(iterations, check_expl)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn finalize_game(&mut self) -> Result<String, JsValue> {
        self.finalize_game_inner()
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn play_action(&mut self, action_idx: usize) -> Result<(), JsValue> {
        self.play_action_inner(action_idx)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn step_back(&mut self) -> Result<(), JsValue> {
        self.step_back_inner().map_err(|e| JsValue::from_str(&e))
    }

    pub fn reset_to_root(&mut self) -> Result<(), JsValue> {
        self.reset_to_root_inner()
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn get_node_state(
        &mut self,
        hero_cards: &str,
        hero_player_hint: i32,
        view_player_override: i32,
    ) -> Result<String, JsValue> {
        self.get_node_state_inner(hero_cards, hero_player_hint, view_player_override)
            .map_err(|e| JsValue::from_str(&e))
    }
}

impl BrowserSolver {
    fn init_game_inner(&mut self, config_json: &str) -> Result<String, String> {
        let cfg: InitConfig =
            serde_json::from_str(config_json).map_err(|e| format!("配置 JSON 解析失败: {e}"))?;

        let oop_range: Range = cfg
            .oop_range
            .parse()
            .map_err(|e| format!("OOP 范围格式无效: {e}"))?;
        let ip_range: Range = cfg
            .ip_range
            .parse()
            .map_err(|e| format!("IP 范围格式无效: {e}"))?;

        let flop = flop_from_str(cfg.flop.trim())
            .map_err(|e| format!("翻牌 Flop 解析失败 ({}): {e}", cfg.flop))?;

        let (initial_state, turn_card, river_card) = match cfg.street.to_lowercase().as_str() {
            "flop" => (BoardState::Flop, NOT_DEALT, NOT_DEALT),
            "turn" => {
                let t = card_from_str(cfg.turn.trim())
                    .map_err(|e| format!("转牌 Turn 解析失败 ({}): {e}", cfg.turn))?;
                (BoardState::Turn, t, NOT_DEALT)
            }
            "river" => {
                let t = card_from_str(cfg.turn.trim())
                    .map_err(|e| format!("转牌 Turn 解析失败 ({}): {e}", cfg.turn))?;
                let r = card_from_str(cfg.river.trim())
                    .map_err(|e| format!("河牌 River 解析失败 ({}): {e}", cfg.river))?;
                (BoardState::River, t, r)
            }
            other => {
                return Err(format!(
                    "不支持的起始街道: {other}（仅支持 flop / turn / river）"
                ));
            }
        };

        let card_config = CardConfig {
            range: [oop_range, ip_range],
            flop,
            turn: turn_card,
            river: river_card,
        };

        let starting_pot = cfg.starting_pot.max(2);
        let effective_stack = cfg.effective_stack.max(1);
        let rake_rate = cfg.rake_rate.clamp(0.0, 0.5);
        let rake_cap = cfg.rake_cap.max(0.0);

        let target_mb = cfg
            .max_mem_mb
            .unwrap_or(DEFAULT_AUTO_FIT_TARGET_MB)
            .clamp(40, 320);
        let target_bytes = target_mb * 1024 * 1024;
        let hard_limit_bytes = if cfg.max_mem_mb.is_some() {
            (target_mb + 90).min(360) * 1024 * 1024
        } else {
            COMPRESSED_LIMIT_BYTES
        };

        let requested = TreeProfileSpec {
            label: "所选预设树",
            flop_bet_oop: cfg.flop_bet_oop.clone(),
            flop_raise_oop: cfg.flop_raise_oop.clone(),
            flop_bet_ip: cfg.flop_bet_ip.clone(),
            flop_raise_ip: cfg.flop_raise_ip.clone(),
            turn_bet_oop: cfg.turn_bet_oop.clone(),
            turn_raise_oop: cfg.turn_raise_oop.clone(),
            turn_bet_ip: cfg.turn_bet_ip.clone(),
            turn_raise_ip: cfg.turn_raise_ip.clone(),
            river_bet_oop: cfg.river_bet_oop.clone(),
            river_raise_oop: cfg.river_raise_oop.clone(),
            river_bet_ip: cfg.river_bet_ip.clone(),
            river_raise_ip: cfg.river_raise_ip.clone(),
            disable_turn_donk: cfg.disable_turn_donk,
            disable_river_donk: cfg.disable_river_donk,
            max_flop_raises: cfg.max_flop_raises,
            add_allin_threshold: cfg.add_allin_threshold,
            force_allin_threshold: cfg.force_allin_threshold,
            merging_threshold: cfg.merging_threshold,
        };

        let mut candidates: Vec<TreeProfileSpec> = vec![requested];
        if initial_state == BoardState::Flop && cfg.auto_fit {
            candidates.push(TreeProfileSpec {
                label: "自动精简 Flop 树（无转河Donk · IP 2尺度 · 限1次加注）",
                flop_bet_oop: "50%".to_string(),
                flop_raise_oop: "60%".to_string(),
                flop_bet_ip: "33%, 75%".to_string(),
                flop_raise_ip: "60%".to_string(),
                turn_bet_oop: "75%".to_string(),
                turn_raise_oop: "".to_string(),
                turn_bet_ip: "75%".to_string(),
                turn_raise_ip: "".to_string(),
                river_bet_oop: "75%".to_string(),
                river_raise_oop: "".to_string(),
                river_bet_ip: "75%".to_string(),
                river_raise_ip: "".to_string(),
                disable_turn_donk: true,
                disable_river_donk: true,
                max_flop_raises: 1,
                add_allin_threshold: 0.8,
                force_allin_threshold: 0.25,
                merging_threshold: 0.2,
            });
            candidates.push(TreeProfileSpec {
                label: "自动紧凑 Flop 树（OOP过牌给IP · IP 2尺度 · 保留Check-Raise）",
                flop_bet_oop: "".to_string(),
                flop_raise_oop: "75%".to_string(),
                flop_bet_ip: "33%, 75%".to_string(),
                flop_raise_ip: "".to_string(),
                turn_bet_oop: "75%".to_string(),
                turn_raise_oop: "".to_string(),
                turn_bet_ip: "75%".to_string(),
                turn_raise_ip: "".to_string(),
                river_bet_oop: "75%".to_string(),
                river_raise_oop: "".to_string(),
                river_bet_ip: "75%".to_string(),
                river_raise_ip: "".to_string(),
                disable_turn_donk: true,
                disable_river_donk: true,
                max_flop_raises: 1,
                add_allin_threshold: 0.7,
                force_allin_threshold: 0.3,
                merging_threshold: 0.25,
            });
            candidates.push(TreeProfileSpec {
                label: "自动极速 Flop 树（手机/深筹专享 · 50%单尺度+Check-Raise）",
                flop_bet_oop: "".to_string(),
                flop_raise_oop: "75%".to_string(),
                flop_bet_ip: "50%".to_string(),
                flop_raise_ip: "".to_string(),
                turn_bet_oop: "75%".to_string(),
                turn_raise_oop: "".to_string(),
                turn_bet_ip: "75%".to_string(),
                turn_raise_ip: "".to_string(),
                river_bet_oop: "75%".to_string(),
                river_raise_oop: "".to_string(),
                river_bet_ip: "75%".to_string(),
                river_raise_ip: "".to_string(),
                disable_turn_donk: true,
                disable_river_donk: true,
                max_flop_raises: 1,
                add_allin_threshold: 0.5,
                force_allin_threshold: 0.3,
                merging_threshold: 0.3,
            });
            candidates.push(TreeProfileSpec {
                label: "自动超轻 Flop 树（极速保底 · 单尺度 Bet/Call）",
                flop_bet_oop: "".to_string(),
                flop_raise_oop: "".to_string(),
                flop_bet_ip: "50%".to_string(),
                flop_raise_ip: "".to_string(),
                turn_bet_oop: "75%".to_string(),
                turn_raise_oop: "".to_string(),
                turn_bet_ip: "75%".to_string(),
                turn_raise_ip: "".to_string(),
                river_bet_oop: "75%".to_string(),
                river_raise_oop: "".to_string(),
                river_bet_ip: "75%".to_string(),
                river_raise_ip: "".to_string(),
                disable_turn_donk: true,
                disable_river_donk: true,
                max_flop_raises: 1,
                add_allin_threshold: 0.35,
                force_allin_threshold: 0.35,
                merging_threshold: 0.35,
            });
        }

        let mut chosen_game: Option<PostFlopGame> = None;
        let mut chosen_label = String::new();
        let mut auto_adjusted = false;
        let mut last_comp_bytes: u64 = 0;

        for (ci, prof) in candidates.iter().enumerate() {
            let game = build_game_from_profile(
                &card_config,
                initial_state,
                starting_pot,
                effective_stack,
                rake_rate,
                rake_cap,
                prof,
            )?;

            if game.private_cards(0).is_empty() || game.private_cards(1).is_empty() {
                return Err(
                    "有效范围为空（所有组合均被公共牌阻挡），请适当放宽 OOP 或 IP 范围".to_string(),
                );
            }

            let (_, mem_comp) = game.memory_usage();
            last_comp_bytes = mem_comp;

            let limit_for_tier = if ci + 1 < candidates.len() {
                target_bytes
            } else {
                hard_limit_bytes
            };

            if mem_comp <= limit_for_tier {
                chosen_game = Some(game);
                chosen_label = prof.label.to_string();
                auto_adjusted = ci > 0;
                break;
            }
        }

        let mut game = match chosen_game {
            Some(g) => g,
            None => {
                return Err(format!(
                    "即使精简至超轻翻牌树，当前范围内存仍约 {:.0} MB（上限 {} MB）。请适当收窄 OOP/IP 范围，或直接切换至 Turn / River 街 1 秒出解。",
                    last_comp_bytes as f64 / (1024.0 * 1024.0),
                    hard_limit_bytes / (1024 * 1024)
                ));
            }
        };

        let oop_combos = game.private_cards(0).len();
        let ip_combos = game.private_cards(1).len();
        let (mem_uncomp, mem_comp) = game.memory_usage();
        // On mobile low-mem target, prefer 16-bit compressed above 32MB to halve cache traffic & RAM
        let uncomp_limit = if target_mb <= 140 {
            32 * 1024 * 1024
        } else {
            UNCOMPRESSED_LIMIT_BYTES
        };
        let (use_comp, mem_bytes) = if mem_uncomp <= uncomp_limit {
            (false, mem_uncomp)
        } else {
            (true, mem_comp)
        };

        game.allocate_memory(use_comp);

        let res = InitResult {
            oop_combos,
            ip_combos,
            memory_mb: (mem_bytes as f64 / (1024.0 * 1024.0) * 10.0).round() / 10.0,
            compressed: use_comp,
            starting_pot,
            effective_stack,
            rake_rate,
            rake_cap,
            initial_exploitability_pct: 100.0,
            auto_adjusted,
            applied_profile: chosen_label,
            simd: cfg!(target_feature = "simd128"),
        };

        self.game = Some(game);
        self.iteration = 0;
        self.finalized = false;
        self.breadcrumbs.clear();
        self.root_eq_cache = None;

        serde_json::to_string(&res).map_err(|e| e.to_string())
    }

    fn step_inner(&mut self, iterations: u32, check_expl: bool) -> Result<String, String> {
        let game = self
            .game
            .as_ref()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        if self.finalized {
            return Err("求解器已完成封存，请重新初始化再继续迭代".to_string());
        }

        let n = iterations.max(1);
        for _ in 0..n {
            solve_step(game, self.iteration);
            self.iteration += 1;
        }

        let (expl_opt, expl_pct_opt) = if check_expl {
            let expl = compute_exploitability(game);
            let pot = game.tree_config().starting_pot as f32;
            let pct = if pot > 0.0 { (expl / pot) * 100.0 } else { 0.0 };
            (Some(expl), Some(pct))
        } else {
            (None, None)
        };

        let res = StepResult {
            iteration: self.iteration,
            exploitability: expl_opt,
            exploitability_pct: expl_pct_opt,
        };
        serde_json::to_string(&res).map_err(|e| e.to_string())
    }

    fn finalize_game_inner(&mut self) -> Result<String, String> {
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        let final_expl_pct = {
            let expl = compute_exploitability(game);
            let pot = game.tree_config().starting_pot as f32;
            if pot > 0.0 { (expl / pot) * 100.0 } else { 0.0 }
        };
        if !self.finalized {
            finalize(game);
            self.finalized = true;
        }
        game.back_to_root();
        game.cache_normalized_weights();
        self.breadcrumbs.clear();
        Ok(format!(
            "{{\"finalized\":true,\"iteration\":{},\"exploitability_pct\":{:.4}}}",
            self.iteration, final_expl_pct
        ))
    }

    fn play_action_inner(&mut self, action_idx: usize) -> Result<(), String> {
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        if game.is_terminal_node() {
            return Err("当前已是终点节点，无法继续向下导航".to_string());
        }

        let crumb = if game.is_chance_node() {
            let card = action_idx as Card;
            let mask = game.possible_cards();
            if card >= 52 || (mask & (1u64 << card)) == 0 {
                return Err("该转牌/河牌不可发（与公共牌或范围冲突）".to_string());
            }
            let street_tag = if game.current_board().len() == 3 {
                "Turn"
            } else {
                "River"
            };
            format!("{} {}", street_tag, card_to_str(card))
        } else {
            let acts = game.available_actions();
            if action_idx >= acts.len() {
                return Err("无效动作索引".to_string());
            }
            let who = if game.current_player() == 0 { "OOP" } else { "IP" };
            let (_, _, lbl) = format_action(acts[action_idx]);
            format!("{} {}", who, lbl)
        };

        game.play(action_idx);
        self.breadcrumbs.push(crumb);
        Ok(())
    }

    fn step_back_inner(&mut self) -> Result<(), String> {
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        let mut hist = game.history().to_vec();
        if hist.pop().is_some() {
            game.apply_history(&hist);
            self.breadcrumbs.pop();
        }
        Ok(())
    }

    fn reset_to_root_inner(&mut self) -> Result<(), String> {
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        game.back_to_root();
        self.breadcrumbs.clear();
        Ok(())
    }

    fn get_node_state_inner(
        &mut self,
        hero_cards: &str,
        hero_player_hint: i32,
        view_player_override: i32,
    ) -> Result<String, String> {
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        game.cache_normalized_weights();

        let is_root = game.history().is_empty();
        let is_terminal = game.is_terminal_node();
        let is_chance = game.is_chance_node();
        let node_type = if is_terminal {
            "terminal"
        } else if is_chance {
            "chance"
        } else {
            "player"
        };

        let acting_player: i32 = if is_terminal || is_chance {
            -1
        } else {
            game.current_player() as i32
        };

        let matrix_player: usize = if acting_player >= 0 {
            acting_player as usize
        } else if view_player_override == 0 || view_player_override == 1 {
            view_player_override as usize
        } else if hero_player_hint == 0 || hero_player_hint == 1 {
            hero_player_hint as usize
        } else {
            0
        };

        let board: Vec<String> = game.current_board().into_iter().map(card_to_str).collect();
        let starting_pot = game.tree_config().starting_pot;
        let effective_stack = game.tree_config().effective_stack;
        let total_bet = game.total_bet_amount();
        let current_pot = starting_pot + total_bet[0] + total_bet[1];

        let (eq_oop, eq_ip) = if is_root {
            if let Some((ref c0, ref c1)) = self.root_eq_cache {
                (c0.clone(), c1.clone())
            } else {
                let e0 = game.equity(0);
                let e1 = game.equity(1);
                self.root_eq_cache = Some((e0.clone(), e1.clone()));
                (e0, e1)
            }
        } else {
            (game.equity(0), game.equity(1))
        };

        let nw_oop = game.normalized_weights(0);
        let nw_ip = game.normalized_weights(1);
        let range_eq_oop = compute_average(&eq_oop, nw_oop);
        let range_eq_ip = compute_average(&eq_ip, nw_ip);

        let (ev_oop_opt, ev_ip_opt, range_ev_oop, range_ev_ip) = if self.finalized {
            let e0 = game.expected_values(0);
            let e1 = game.expected_values(1);
            let r0 = compute_average(&e0, nw_oop);
            let r1 = compute_average(&e1, nw_ip);
            (Some(e0), Some(e1), Some(r0), Some(r1))
        } else {
            (None, None, None, None)
        };

        let mut actions_out: Vec<ActionInfo> = Vec::new();
        let mut possible_cards_out: Vec<ChanceCardInfo> = Vec::new();
        let mut strategy_vec: Vec<f32> = Vec::new();
        let mut action_evs_vec: Option<Vec<f32>> = None;

        if node_type == "player" {
            let p = acting_player as usize;
            let raw_actions = game.available_actions();
            let num_actions = raw_actions.len();
            let num_hands = game.private_cards(p).len();
            strategy_vec = game.strategy();
            if self.finalized {
                action_evs_vec = Some(game.expected_values_detail(p));
            }

            let p_nw = game.normalized_weights(p);
            let total_w: f64 = p_nw.iter().map(|&x| x as f64).sum();

            for (ai, &act) in raw_actions.iter().enumerate() {
                let (kind, amount, label) = format_action(act);
                let mut sum_f = 0.0f64;
                if total_w > 0.0 {
                    let row_offset = ai * num_hands;
                    for hi in 0..num_hands {
                        sum_f += (p_nw[hi] as f64) * (strategy_vec[row_offset + hi] as f64);
                    }
                }
                let agg_freq = if total_w > 0.0 {
                    (sum_f / total_w) as f32
                } else if num_actions > 0 {
                    1.0 / num_actions as f32
                } else {
                    0.0
                };
                actions_out.push(ActionInfo {
                    index: ai,
                    kind,
                    amount,
                    label,
                    agg_freq,
                });
            }
        } else if node_type == "chance" {
            let mask = game.possible_cards();
            for rank in (0u8..13).rev() {
                for suit in (0u8..4).rev() {
                    let cid = rank * 4 + suit;
                    if (mask & (1u64 << cid)) != 0 {
                        possible_cards_out.push(ChanceCardInfo {
                            id: cid,
                            card: card_to_str(cid),
                        });
                    }
                }
            }
        }

        // Build 13x13 matrix for `matrix_player`
        let mp_cards = game.private_cards(matrix_player);
        let mp_num = mp_cards.len();
        let mp_nw = game.normalized_weights(matrix_player);
        let mp_w = game.weights(matrix_player);
        let mp_eq = if matrix_player == 0 { &eq_oop } else { &eq_ip };
        let mp_ev = if matrix_player == 0 {
            ev_oop_opt.as_deref()
        } else {
            ev_ip_opt.as_deref()
        };
        let has_strat = node_type == "player" && acting_player == matrix_player as i32;
        let num_actions = actions_out.len();

        let mut cell_weight = vec![0.0f64; 169];
        let mut cell_eq_sum = vec![0.0f64; 169];
        let mut cell_ev_sum = vec![0.0f64; 169];
        let mut cell_freqs_sum = vec![vec![0.0f64; num_actions]; 169];
        let mut cell_combos: Vec<Vec<ComboBreakdown>> = (0..169).map(|_| Vec::new()).collect();

        for i in 0..mp_num {
            let nw = mp_nw[i];
            let rw = mp_w[i];
            if nw <= 0.0 && rw <= 0.0 {
                continue;
            }
            let (c1, c2) = mp_cards[i];
            let (row, col) = hand_matrix_index(c1, c2);
            let idx = row * 13 + col;
            let w_used = if nw > 0.0 { nw as f64 } else { rw as f64 * 1e-6 };

            cell_weight[idx] += w_used;
            cell_eq_sum[idx] += w_used * (mp_eq[i] as f64);
            if let Some(ev_slice) = mp_ev {
                cell_ev_sum[idx] += w_used * (ev_slice[i] as f64);
            }

            let mut c_freqs = Vec::with_capacity(if has_strat { num_actions } else { 0 });
            if has_strat {
                for a in 0..num_actions {
                    let f = strategy_vec[a * mp_num + i];
                    c_freqs.push(f);
                    cell_freqs_sum[idx][a] += w_used * (f as f64);
                }
            }

            cell_combos[idx].push(ComboBreakdown {
                c: hole_to_str(c1, c2),
                w: rw,
                freqs: c_freqs,
                ev: mp_ev.map(|s| s[i]),
                eq: mp_eq[i],
            });
        }

        let mut matrix: Vec<MatrixCell> = Vec::with_capacity(169);
        for row in 0..13 {
            for col in 0..13 {
                let idx = row * 13 + col;
                let tw = cell_weight[idx];
                let freqs = if has_strat && tw > 0.0 {
                    cell_freqs_sum[idx].iter().map(|&v| (v / tw) as f32).collect()
                } else {
                    Vec::new()
                };
                let ev = if mp_ev.is_some() && tw > 0.0 {
                    Some((cell_ev_sum[idx] / tw) as f32)
                } else {
                    None
                };
                let eq = if tw > 0.0 {
                    (cell_eq_sum[idx] / tw) as f32
                } else {
                    0.0
                };
                let mut combos = Vec::new();
                std::mem::swap(&mut combos, &mut cell_combos[idx]);
                matrix.push(MatrixCell {
                    hand: matrix_hand_name(row, col),
                    weight: tw as f32,
                    freqs,
                    ev,
                    eq,
                    combos,
                });
            }
        }

        let hero_out = parse_hero_pair(hero_cards).and_then(|target| {
            let search_order: Vec<usize> = if hero_player_hint == 0 {
                vec![0, 1]
            } else if hero_player_hint == 1 {
                vec![1, 0]
            } else if acting_player >= 0 {
                vec![acting_player as usize, (acting_player as usize) ^ 1]
            } else {
                vec![0, 1]
            };

            for p in search_order {
                let p_cards = game.private_cards(p);
                if let Some(pos) = p_cards.iter().position(|&pair| pair == target) {
                    let p_num = p_cards.len();
                    let in_acting = node_type == "player" && acting_player == p as i32;
                    let freqs = if in_acting {
                        (0..num_actions)
                            .map(|a| strategy_vec[a * p_num + pos])
                            .collect()
                    } else {
                        Vec::new()
                    };
                    let action_evs = if in_acting {
                        action_evs_vec.as_ref().map(|evd| {
                            (0..num_actions).map(|a| evd[a * p_num + pos]).collect()
                        })
                    } else {
                        None
                    };
                    let eq = if p == 0 { eq_oop[pos] } else { eq_ip[pos] };
                    let ev = if p == 0 {
                        ev_oop_opt.as_ref().map(|v| v[pos])
                    } else {
                        ev_ip_opt.as_ref().map(|v| v[pos])
                    };
                    return Some(HeroResult {
                        cards: hole_to_str(target.0, target.1),
                        player: p,
                        in_acting_range: in_acting,
                        weight: game.weights(p)[pos],
                        equity: eq,
                        ev,
                        freqs,
                        action_evs,
                    });
                }
            }
            None
        });

        let state = NodeState {
            node_type: node_type.to_string(),
            player: acting_player,
            finalized: self.finalized,
            iteration: self.iteration,
            board,
            breadcrumbs: self.breadcrumbs.clone(),
            starting_pot,
            effective_stack,
            total_bet_oop: total_bet[0],
            total_bet_ip: total_bet[1],
            current_pot,
            actions: actions_out,
            possible_cards: possible_cards_out,
            range_eq_oop,
            range_eq_ip,
            range_ev_oop,
            range_ev_ip,
            hero: hero_out,
            matrix_player,
            matrix,
        };

        serde_json::to_string(&state).map_err(|e| e.to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_river_raked_solve_and_hero_lookup() {
        let mut solver = BrowserSolver::new();
        let cfg = serde_json::json!({
            "street": "river",
            "flop": "Kh9c6d",
            "turn": "8h",
            "river": "2s",
            "oop_range": "AA,KK,QQ,JJ,TT,AKs,AQs,AJs,KQs,KJs,QJs,JTs,T9s,AKo,AQo,A5s:0.5",
            "ip_range": "AA,KK,QQ,JJ,TT,99,88,AKs,AQs,AJs,ATs,KQs,KJs,QJs,JTs,T9s,98s,AKo,AQo",
            "starting_pot": 120,
            "effective_stack": 400,
            "rake_rate": 0.05,
            "rake_cap": 50.0,
            "river_bet_oop": "50%, 100%",
            "river_raise_oop": "50%",
            "river_bet_ip": "50%, 100%",
            "river_raise_ip": "50%"
        });
        let init_json = solver.init_game_inner(&cfg.to_string()).unwrap();
        let init_val: serde_json::Value = serde_json::from_str(&init_json).unwrap();
        assert!(init_val["oop_combos"].as_u64().unwrap() > 10);

        let step_no_expl = solver.step_inner(40, false).unwrap();
        let v1: serde_json::Value = serde_json::from_str(&step_no_expl).unwrap();
        assert!(v1["exploitability_pct"].is_null());

        let step_with_expl = solver.step_inner(40, true).unwrap();
        let v2: serde_json::Value = serde_json::from_str(&step_with_expl).unwrap();
        assert_eq!(v2["iteration"].as_u64().unwrap(), 80);
        assert!(v2["exploitability_pct"].as_f64().unwrap() < 2.0);

        solver.finalize_game_inner().unwrap();
        let state_json = solver.get_node_state_inner("AsAh", 0, -1).unwrap();
        let st: serde_json::Value = serde_json::from_str(&state_json).unwrap();
        assert_eq!(st["hero"]["cards"], "AsAh");
        assert!(st["hero"]["ev"].as_f64().is_some());
    }

    #[test]
    fn test_mobile_low_mem_deep_btn_vs_bb_srp() {
        let mut solver = BrowserSolver::new();
        let btn_range = "AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33,22,AKs,AQs,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,KQs,KJs,KTs,K9s,K8s,K7s,K6s,K5s,K4s:0.75,K3s:0.5,K2s:0.5,QJs,QTs,Q9s,Q8s,Q7s:0.75,Q6s:0.5,Q5s:0.5,JTs,J9s,J8s,J7s:0.5,T9s,T8s,T7s:0.5,98s,97s,87s,86s:0.5,76s,75s:0.5,65s,54s,AKo,AQo,AJo,ATo,A9o,A8o,A7o:0.5,A5o:0.5,KQo,KJo,KTo,K9o:0.75,QJo,QTo,Q9o:0.5,JTo,J9o:0.5,T9o:0.5";
        let bb_range = "99:0.5,88,77,66,55,44,33,22,AJs:0.5,ATs,A9s,A8s,A7s,A6s,A5s:0.5,A4s:0.5,A3s,A2s,KQs:0.5,KJs,KTs,K9s,K8s,K7s,K6s,K5s:0.75,K4s:0.5,K3s:0.5,QJs,QTs,Q9s,Q8s,Q7s:0.75,Q6s:0.5,JTs,J9s,J8s,J7s:0.5,T9s,T8s,T7s:0.75,98s,97s,87s,86s:0.75,76s,75s:0.5,65s,54s,43s:0.5,AQo:0.5,AJo,ATo,A9o,A8o:0.75,A7o:0.5,KQo,KJo,KTo,K9o:0.75,QJo,QTo,Q9o:0.5,JTo,J9o:0.5,T9o:0.5";
        let cfg = serde_json::json!({
            "street": "flop",
            "flop": "Ks9d4c",
            "oop_range": bb_range,
            "ip_range": btn_range,
            "starting_pot": 65,
            "effective_stack": 970,
            "rake_rate": 0.05,
            "rake_cap": 50.0,
            "flop_bet_oop": "",
            "flop_raise_oop": "75%",
            "flop_bet_ip": "50%",
            "flop_raise_ip": "",
            "turn_bet_oop": "75%",
            "turn_raise_oop": "",
            "turn_bet_ip": "75%",
            "turn_raise_ip": "",
            "river_bet_oop": "75%",
            "river_raise_oop": "",
            "river_bet_ip": "75%",
            "river_raise_ip": "",
            "disable_turn_donk": true,
            "disable_river_donk": true,
            "max_flop_raises": 1,
            "auto_fit": true,
            "max_mem_mb": 110,
            "add_allin_threshold": 0.5,
            "force_allin_threshold": 0.3,
            "merging_threshold": 0.3
        });
        let init_json = solver.init_game_inner(&cfg.to_string()).unwrap();
        let init_val: serde_json::Value = serde_json::from_str(&init_json).unwrap();
        let mem_mb = init_val["memory_mb"].as_f64().unwrap();
        println!("Mobile 100BB BTN vs BB SRP Flop: memory_mb={mem_mb}, profile={}", init_val["applied_profile"]);
        assert!(mem_mb <= 200.0, "Mobile memory too high: {mem_mb} MB");

        solver.step_inner(4, false).unwrap();
        solver.finalize_game_inner().unwrap();
        let st_json = solver.get_node_state_inner("AsKd", 1, -1).unwrap();
        let st: serde_json::Value = serde_json::from_str(&st_json).unwrap();
        assert!(st["hero"]["ev"].as_f64().is_some());
    }
}
