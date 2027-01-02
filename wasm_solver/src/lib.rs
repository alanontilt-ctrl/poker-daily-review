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
    threads: usize,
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

#[derive(Clone)]
struct StoredNodeLock {
    history: Vec<usize>,
    breadcrumbs: Vec<String>,
    player: usize,
    label: String,
    strategy: Vec<f32>, // length = num_actions * num_hands; -1.0 = unlocked hand
}

#[derive(Serialize)]
struct LockSummary {
    index: usize,
    history: Vec<usize>,
    breadcrumbs: Vec<String>,
    player: usize,
    label: String,
    locked_hands: usize,
    total_hands: usize,
}

#[derive(Serialize)]
struct LockPreviewCell {
    hand: String,
    weight: f32,
    locked: bool,
    freqs: Vec<f32>,
}

#[derive(Serialize)]
struct LockPreviewResult {
    player: usize,
    actions: Vec<ActionInfo>,
    agg_freqs: Vec<f32>,
    locked_hands: usize,
    total_hands: usize,
    cells: Vec<LockPreviewCell>,
}

#[derive(Deserialize)]
struct CustomLockTargets {
    targets: Vec<f32>,
    #[serde(default = "default_smart_eq")]
    smart_equity: bool,
}

fn default_smart_eq() -> bool {
    true
}

#[derive(Serialize)]
struct NodeState {
    node_type: String,
    player: i32,
    finalized: bool,
    iteration: u32,
    board: Vec<String>,
    history: Vec<usize>,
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
    baseline_root_ev_oop: Option<f32>,
    baseline_root_ev_ip: Option<f32>,
    is_locked_node: bool,
    active_locks: Vec<LockSummary>,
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

fn normalize_hand_probs(probs: &mut [f32]) {
    let sum: f32 = probs.iter().map(|&x| x.max(0.0)).sum();
    if sum > 1e-6 {
        for x in probs.iter_mut() {
            *x = x.max(0.0) / sum;
        }
    } else if !probs.is_empty() {
        let u = 1.0 / probs.len() as f32;
        for x in probs.iter_mut() {
            *x = u;
        }
    }
}

/// Allocate target aggregate action frequencies across hands sorted by equity
/// (Fold -> weakest, Check/Call -> middle, Bet/Raise/AllIn -> strongest).
fn build_equity_sorted_lock(
    actions: &[Action],
    nw: &[f32],
    eq: &[f32],
    targets: &[f32],
) -> Vec<f32> {
    let num_actions = actions.len();
    let num_hands = nw.len();
    let mut strat = vec![0.0f32; num_actions * num_hands];

    let mut norm_t: Vec<f32> = targets.iter().map(|&x| x.max(0.0)).collect();
    if norm_t.len() != num_actions {
        norm_t = vec![1.0 / num_actions as f32; num_actions];
    }
    normalize_hand_probs(&mut norm_t);

    // Order actions from passive/weakest to most aggressive/strongest
    let mut act_order: Vec<usize> = (0..num_actions).collect();
    act_order.sort_by_key(|&ai| match actions[ai] {
        Action::Fold => (0, 0),
        Action::Check => (1, 0),
        Action::Call => (2, 0),
        Action::Bet(a) => (3, a),
        Action::Raise(a) => (4, a),
        Action::AllIn(a) => (5, a),
        _ => (6, 0),
    });

    // Sort hands by ascending equity
    let mut hand_order: Vec<usize> = (0..num_hands).collect();
    hand_order.sort_by(|&a, &b| eq[a].partial_cmp(&eq[b]).unwrap_or(std::cmp::Ordering::Equal));

    let total_w: f64 = nw.iter().map(|&w| w.max(0.0) as f64).sum();
    if total_w <= 1e-9 {
        for hi in 0..num_hands {
            for ai in 0..num_actions {
                strat[ai * num_hands + hi] = norm_t[ai];
            }
        }
        return strat;
    }

    // Cumulative thresholds in [0, total_w]
    let mut cum_bounds: Vec<(usize, f64, f64)> = Vec::with_capacity(num_actions);
    let mut acc_t = 0.0f64;
    for &ai in &act_order {
        let next_t = acc_t + (norm_t[ai] as f64) * total_w;
        cum_bounds.push((ai, acc_t, next_t));
        acc_t = next_t;
    }

    let mut cur_w = 0.0f64;
    for &hi in &hand_order {
        let w = nw[hi].max(0.0) as f64;
        if w <= 1e-12 {
            // Zero-weight hand: assign by its nearest rank position so strategy stays valid
            for ai in 0..num_actions {
                strat[ai * num_hands + hi] = norm_t[ai];
            }
            continue;
        }
        let h_start = cur_w;
        let h_end = cur_w + w;
        cur_w = h_end;

        for &(ai, b_start, b_end) in &cum_bounds {
            let overlap = (h_end.min(b_end) - h_start.max(b_start)).max(0.0);
            if overlap > 0.0 {
                strat[ai * num_hands + hi] = (overlap / w) as f32;
            }
        }
        // Normalize numerical rounding
        let mut s = 0.0f32;
        for ai in 0..num_actions {
            s += strat[ai * num_hands + hi];
        }
        if s > 1e-6 {
            for ai in 0..num_actions {
                strat[ai * num_hands + hi] /= s;
            }
        } else {
            for ai in 0..num_actions {
                strat[ai * num_hands + hi] = norm_t[ai];
            }
        }
    }

    strat
}

#[cfg(all(target_arch = "wasm32", feature = "wasm-parallel"))]
mod rayon_adapter;
#[cfg(all(target_arch = "wasm32", feature = "wasm-parallel"))]
pub use rayon_adapter::init_thread_pool;

#[wasm_bindgen]
pub fn has_simd() -> bool {
    cfg!(target_feature = "simd128")
}

#[wasm_bindgen]
pub fn has_threads() -> bool {
    cfg!(all(
        target_arch = "wasm32",
        feature = "wasm-parallel",
        target_feature = "atomics"
    ))
}

fn current_thread_count() -> usize {
    #[cfg(feature = "parallel")]
    {
        rayon::current_num_threads()
    }
    #[cfg(not(feature = "parallel"))]
    {
        1
    }
}

#[wasm_bindgen]
pub struct BrowserSolver {
    game: Option<PostFlopGame>,
    use_comp: bool,
    iteration: u32,
    finalized: bool,
    breadcrumbs: Vec<String>,
    root_eq_cache: Option<(Vec<f32>, Vec<f32>)>,
    baseline_root_ev: Option<[f32; 2]>,
    locks: Vec<StoredNodeLock>,
    pending_lock_history: Vec<usize>,
    pending_lock_strategy: Vec<f32>,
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
            use_comp: false,
            iteration: 0,
            finalized: false,
            breadcrumbs: Vec::new(),
            root_eq_cache: None,
            baseline_root_ev: None,
            locks: Vec::new(),
            pending_lock_history: Vec::new(),
            pending_lock_strategy: Vec::new(),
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

    pub fn jump_to_history(&mut self, history_json: &str) -> Result<(), JsValue> {
        self.jump_to_history_inner(history_json)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn preview_lock_preset(
        &mut self,
        preset_key: &str,
        custom_targets_json: &str,
    ) -> Result<String, JsValue> {
        self.preview_lock_preset_inner(preset_key, custom_targets_json)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn paint_lock_hand(
        &mut self,
        hand_idx_169: usize,
        action_freqs_json: &str,
    ) -> Result<String, JsValue> {
        self.paint_lock_hand_inner(hand_idx_169, action_freqs_json)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn commit_lock_and_reset(&mut self, label: &str) -> Result<String, JsValue> {
        self.commit_lock_and_reset_inner(label)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn remove_lock_and_reset(&mut self, lock_idx: usize) -> Result<String, JsValue> {
        self.remove_lock_and_reset_inner(lock_idx)
            .map_err(|e| JsValue::from_str(&e))
    }

    pub fn clear_all_locks_and_reset(&mut self) -> Result<String, JsValue> {
        self.clear_all_locks_and_reset_inner()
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
    fn locked_players_mask(&self) -> u8 {
        let mut mask = 0u8;
        for l in &self.locks {
            mask |= 1u8 << (l.player & 1);
        }
        mask
    }

    fn compute_effective_exploitability(&self, game: &PostFlopGame) -> f32 {
        let mask = self.locked_players_mask();
        if mask == 0 {
            return compute_exploitability(game);
        }
        // When only one player is locked, measure the FREE (exploiting) player's
        // residual exploitability so DCFR stops early once the counter-strategy converges!
        let mes_ev = compute_mes_ev(game);
        let cur_ev = compute_current_ev(game);
        if mask == 1 {
            // OOP locked -> measure IP's residual gap
            (mes_ev[1] - cur_ev[1]).max(0.0)
        } else if mask == 2 {
            // IP locked -> measure OOP's residual gap
            (mes_ev[0] - cur_ev[0]).max(0.0)
        } else {
            ((mes_ev[0] - cur_ev[0]) + (mes_ev[1] - cur_ev[1])).max(0.0) * 0.5
        }
    }

    fn build_lock_summaries(&self) -> Vec<LockSummary> {
        self.locks
            .iter()
            .enumerate()
            .map(|(i, l)| {
                let num_hands = if let Some(ref g) = self.game {
                    g.private_cards(l.player).len()
                } else {
                    0
                };
                let num_actions = if num_hands > 0 {
                    l.strategy.len() / num_hands
                } else {
                    0
                };
                let mut locked_hands = 0usize;
                for h in 0..num_hands {
                    let any_pos = (0..num_actions).any(|a| l.strategy[a * num_hands + h] > 0.0);
                    if any_pos {
                        locked_hands += 1;
                    }
                }
                LockSummary {
                    index: i,
                    history: l.history.clone(),
                    breadcrumbs: l.breadcrumbs.clone(),
                    player: l.player,
                    label: l.label.clone(),
                    locked_hands,
                    total_hands: num_hands,
                }
            })
            .collect()
    }

    fn reset_and_reapply_locks(&mut self, prev_histories: &[Vec<usize>]) -> Result<String, String> {
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        // Re-allocate memory resets State::Solved -> State::MemoryAllocated and zeroes regrets/strategy
        game.allocate_memory(self.use_comp);
        game.back_to_root();

        // Explicitly unlock all previously locked nodes (allocate_memory retains is_locked flags!)
        for h in prev_histories {
            game.apply_history(h);
            if !game.is_terminal_node() && !game.is_chance_node() {
                game.unlock_current_strategy();
            }
        }
        game.back_to_root();

        for l in &self.locks {
            game.apply_history(&l.history);
            if !game.is_terminal_node() && !game.is_chance_node() {
                game.lock_current_strategy(&l.strategy);
            }
        }
        game.back_to_root();

        self.iteration = 0;
        self.finalized = false;
        self.breadcrumbs.clear();

        let summaries = self.build_lock_summaries();
        serde_json::to_string(&serde_json::json!({
            "locks": summaries,
            "locked_players_mask": self.locked_players_mask(),
            "has_locks": !self.locks.is_empty(),
        }))
        .map_err(|e| e.to_string())
    }

    fn build_lock_preview_json(&mut self) -> Result<String, String> {
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        if game.is_terminal_node() || game.is_chance_node() {
            return Err("只能在玩家行动节点上设置策略锁定".to_string());
        }
        game.cache_normalized_weights();

        let p = game.current_player();
        let raw_actions = game.available_actions();
        let num_actions = raw_actions.len();
        let p_cards = game.private_cards(p);
        let num_hands = p_cards.len();
        let nw = game.normalized_weights(p);
        let rw = game.weights(p);
        let cur_strat = game.strategy();

        if self.pending_lock_strategy.len() != num_actions * num_hands {
            return Err("待锁定策略尺寸不匹配".to_string());
        }

        // Effective preview strategy: locked hands use pending_lock, unlocked hands fall back to current strategy
        let mut eff_strat = vec![0.0f32; num_actions * num_hands];
        let mut hand_is_locked = vec![false; num_hands];
        let mut locked_hands = 0usize;

        for h in 0..num_hands {
            let mut sum_pos = 0.0f32;
            for a in 0..num_actions {
                let v = self.pending_lock_strategy[a * num_hands + h];
                if v > 0.0 {
                    sum_pos += v;
                }
            }
            if sum_pos > 1e-6 {
                hand_is_locked[h] = true;
                locked_hands += 1;
                for a in 0..num_actions {
                    let v = self.pending_lock_strategy[a * num_hands + h].max(0.0);
                    eff_strat[a * num_hands + h] = v / sum_pos;
                }
            } else {
                for a in 0..num_actions {
                    eff_strat[a * num_hands + h] = cur_strat[a * num_hands + h];
                }
            }
        }

        let total_w: f64 = nw.iter().map(|&x| x as f64).sum();
        let total_rw: f64 = rw.iter().map(|&x| x as f64).sum();
        let mut actions_out = Vec::with_capacity(num_actions);
        let mut agg_freqs = Vec::with_capacity(num_actions);

        for (ai, &act) in raw_actions.iter().enumerate() {
            let (kind, amount, label) = format_action(act);
            let agg = if total_w > 1e-9 {
                let mut sum_f = 0.0f64;
                for h in 0..num_hands {
                    sum_f += (nw[h] as f64) * (eff_strat[ai * num_hands + h] as f64);
                }
                (sum_f / total_w) as f32
            } else if total_rw > 1e-9 {
                let mut sum_f = 0.0f64;
                for h in 0..num_hands {
                    sum_f += (rw[h] as f64) * (eff_strat[ai * num_hands + h] as f64);
                }
                (sum_f / total_rw) as f32
            } else if num_hands > 0 {
                let mut sum_f = 0.0f64;
                for h in 0..num_hands {
                    sum_f += eff_strat[ai * num_hands + h] as f64;
                }
                (sum_f / num_hands as f64) as f32
            } else {
                1.0 / num_actions as f32
            };
            agg_freqs.push(agg);
            actions_out.push(ActionInfo {
                index: ai,
                kind,
                amount,
                label,
                agg_freq: agg,
            });
        }

        let mut cell_w = vec![0.0f64; 169];
        let mut cell_locked_w = vec![0.0f64; 169];
        let mut cell_freqs = vec![vec![0.0f64; num_actions]; 169];

        for h in 0..num_hands {
            let w_val = if nw[h] > 0.0 {
                nw[h] as f64
            } else if rw[h] > 0.0 {
                rw[h] as f64 * 1e-6
            } else {
                continue;
            };
            let (c1, c2) = p_cards[h];
            let (row, col) = hand_matrix_index(c1, c2);
            let ci = row * 13 + col;
            cell_w[ci] += w_val;
            if hand_is_locked[h] {
                cell_locked_w[ci] += w_val;
            }
            for a in 0..num_actions {
                cell_freqs[ci][a] += w_val * (eff_strat[a * num_hands + h] as f64);
            }
        }

        let mut cells = Vec::with_capacity(169);
        for row in 0..13 {
            for col in 0..13 {
                let ci = row * 13 + col;
                let tw = cell_w[ci];
                let freqs = if tw > 0.0 {
                    cell_freqs[ci].iter().map(|&v| (v / tw) as f32).collect()
                } else {
                    Vec::new()
                };
                cells.push(LockPreviewCell {
                    hand: matrix_hand_name(row, col),
                    weight: tw as f32,
                    locked: tw > 0.0 && cell_locked_w[ci] > tw * 0.1,
                    freqs,
                });
            }
        }

        let out = LockPreviewResult {
            player: p,
            actions: actions_out,
            agg_freqs,
            locked_hands,
            total_hands: num_hands,
            cells,
        };
        serde_json::to_string(&out).map_err(|e| e.to_string())
    }

    fn preview_lock_preset_inner(
        &mut self,
        preset_key: &str,
        custom_targets_json: &str,
    ) -> Result<String, String> {
        let (history, p, actions, num_hands, nw, eq, cur_strat) = {
            let game = self
                .game
                .as_mut()
                .ok_or_else(|| "求解器尚未初始化".to_string())?;
            if game.is_terminal_node() || game.is_chance_node() {
                return Err("只能在玩家行动节点上设置策略锁定".to_string());
            }
            game.cache_normalized_weights();
            let p = game.current_player();
            let actions = game.available_actions();
            let num_hands = game.private_cards(p).len();
            let nw = game.normalized_weights(p).to_vec();
            let eq = if game.history().is_empty() {
                if let Some((ref c0, ref c1)) = self.root_eq_cache {
                    if p == 0 { c0.clone() } else { c1.clone() }
                } else {
                    game.equity(p)
                }
            } else {
                game.equity(p)
            };
            let cur_strat = game.strategy();
            (game.history().to_vec(), p, actions, num_hands, nw, eq, cur_strat)
        };

        let num_actions = actions.len();
        let fold_idx = actions.iter().position(|a| matches!(a, Action::Fold));
        let check_idx = actions.iter().position(|a| matches!(a, Action::Check));
        let call_idx = actions.iter().position(|a| matches!(a, Action::Call));
        let bet_indices: Vec<usize> = actions
            .iter()
            .enumerate()
            .filter_map(|(i, a)| {
                if matches!(a, Action::Bet(_) | Action::AllIn(_)) {
                    Some(i)
                } else {
                    None
                }
            })
            .collect();
        let raise_indices: Vec<usize> = actions
            .iter()
            .enumerate()
            .filter_map(|(i, a)| {
                if matches!(a, Action::Raise(_) | Action::AllIn(_)) {
                    Some(i)
                } else {
                    None
                }
            })
            .collect();

        // Compute current aggregate frequencies
        let total_w: f64 = nw.iter().map(|&x| x as f64).sum();
        let mut cur_agg = vec![0.0f32; num_actions];
        for ai in 0..num_actions {
            if total_w > 1e-9 {
                let mut s = 0.0f64;
                for h in 0..num_hands {
                    s += (nw[h] as f64) * (cur_strat[ai * num_hands + h] as f64);
                }
                cur_agg[ai] = (s / total_w) as f32;
            } else if num_hands > 0 {
                let mut s = 0.0f64;
                for h in 0..num_hands {
                    s += cur_strat[ai * num_hands + h] as f64;
                }
                cur_agg[ai] = (s / num_hands as f64) as f32;
            } else {
                cur_agg[ai] = 1.0 / num_actions as f32;
            }
        }

        let mut strat: Vec<f32> = match preset_key {
            "existing_or_gto" => {
                if let Some(ex) = self.locks.iter().find(|l| l.history == history) {
                    ex.strategy.clone()
                } else {
                    cur_strat.clone()
                }
            }
            "current_gto" => cur_strat.clone(),
            "unlock_all" => vec![-1.0f32; num_actions * num_hands],
            "custom_targets" => {
                let parsed: CustomLockTargets = serde_json::from_str(custom_targets_json)
                    .map_err(|e| format!("自定义频率参数错误: {e}"))?;
                if parsed.smart_equity {
                    build_equity_sorted_lock(&actions, &nw, &eq, &parsed.targets)
                } else {
                    let mut norm = parsed.targets.clone();
                    normalize_hand_probs(&mut norm);
                    let mut out = vec![0.0f32; num_actions * num_hands];
                    for h in 0..num_hands {
                        for ai in 0..num_actions {
                            out[ai * num_hands + h] = norm[ai];
                        }
                    }
                    out
                }
            }
            // ---- Facing Bet Presets (realistic live-cash tendencies) ----
            "overfold" => {
                let mut tgt = cur_agg.clone();
                if let Some(fi) = fold_idx {
                    let new_f = (tgt[fi] + 0.10).clamp(0.10, 0.85);
                    let rem_old = (1.0 - tgt[fi]).max(1e-5);
                    let rem_new = 1.0 - new_f;
                    for ai in 0..num_actions {
                        if ai == fi {
                            tgt[ai] = new_f;
                        } else {
                            tgt[ai] = tgt[ai] / rem_old * rem_new;
                        }
                    }
                    // Gently trim bluff-raises (25%) shifted to Call
                    for &ri in &raise_indices {
                        if let Some(ci) = call_idx {
                            let shift = tgt[ri] * 0.25;
                            tgt[ri] -= shift;
                            tgt[ci] += shift;
                        }
                    }
                }
                build_equity_sorted_lock(&actions, &nw, &eq, &tgt)
            }
            "calling_station" => {
                let mut out = cur_strat.clone();
                if let (Some(fi), Some(ci)) = (fold_idx, call_idx) {
                    for h in 0..num_hands {
                        let e = eq[h];
                        let mut probs: Vec<f32> =
                            (0..num_actions).map(|a| out[a * num_hands + h]).collect();
                        // Classic passive calling station: folds less, calls wider, rarely raises
                        if e >= 0.25 {
                            probs[ci] += probs[fi] * 0.45;
                            probs[fi] *= 0.55;
                        } else {
                            probs[ci] += probs[fi] * 0.18;
                            probs[fi] *= 0.82;
                        }
                        if e < 0.78 {
                            for &ri in &raise_indices {
                                probs[ci] += probs[ri] * 0.65;
                                probs[ri] *= 0.35;
                            }
                        }
                        normalize_hand_probs(&mut probs);
                        for a in 0..num_actions {
                            out[a * num_hands + h] = probs[a];
                        }
                    }
                }
                out
            }
            "bluff_catcher" => {
                let mut out = cur_strat.clone();
                if let (Some(fi), Some(ci)) = (fold_idx, call_idx) {
                    for h in 0..num_hands {
                        let e = eq[h];
                        let mut probs: Vec<f32> =
                            (0..num_actions).map(|a| out[a * num_hands + h]).collect();
                        // Hero-caller / 爱抓鸡: specifically refuses to fold bluff-catchers (20%–58% eq),
                        // while still folding true air and keeping normal raise frequencies.
                        if (0.20..=0.58).contains(&e) {
                            probs[ci] += probs[fi] * 0.60;
                            probs[fi] *= 0.40;
                        } else if e < 0.20 {
                            probs[ci] += probs[fi] * 0.05;
                            probs[fi] *= 0.95;
                        }
                        normalize_hand_probs(&mut probs);
                        for a in 0..num_actions {
                            out[a * num_hands + h] = probs[a];
                        }
                    }
                }
                out
            }
            "whale" => {
                let mut out = cur_strat.clone();
                if let (Some(fi), Some(ci)) = (fold_idx, call_idx) {
                    let splash_ri = raise_indices.first().copied();
                    for h in 0..num_hands {
                        let e = eq[h];
                        let mut probs: Vec<f32> =
                            (0..num_actions).map(|a| out[a * num_hands + h]).collect();
                        // Loose splashy VIP / 鲸鱼: calls wide even with weak junk AND splashes extra raises
                        if e >= 0.18 {
                            probs[ci] += probs[fi] * 0.52;
                            probs[fi] *= 0.48;
                        } else {
                            probs[ci] += probs[fi] * 0.28;
                            probs[fi] *= 0.72;
                        }
                        if let Some(ri) = splash_ri {
                            let boost = if e < 0.65 { 0.06f32 } else { 0.04f32 };
                            let avail = (probs[fi] + probs[ci]).max(0.0);
                            let add = boost.min(avail * 0.5);
                            if avail > 1e-5 && add > 0.0 {
                                probs[fi] -= add * (probs[fi] / avail);
                                probs[ci] -= add * (probs[ci] / avail);
                                probs[ri] += add;
                            }
                        }
                        normalize_hand_probs(&mut probs);
                        for a in 0..num_actions {
                            out[a * num_hands + h] = probs[a];
                        }
                    }
                }
                out
            }
            "value_only_raise" => {
                let mut out = cur_strat.clone();
                for h in 0..num_hands {
                    if eq[h] < 0.65 {
                        let mut probs: Vec<f32> =
                            (0..num_actions).map(|a| out[a * num_hands + h]).collect();
                        let mut removed = 0.0f32;
                        for &ri in &raise_indices {
                            let cut = probs[ri] * 0.70;
                            removed += cut;
                            probs[ri] -= cut;
                        }
                        if removed > 0.0 {
                            if let (Some(ci), Some(fi)) = (call_idx, fold_idx) {
                                if eq[h] >= 0.30 {
                                    probs[ci] += removed;
                                } else {
                                    probs[fi] += removed;
                                }
                            } else if let Some(ci) = call_idx {
                                probs[ci] += removed;
                            }
                        }
                        normalize_hand_probs(&mut probs);
                        for a in 0..num_actions {
                            out[a * num_hands + h] = probs[a];
                        }
                    }
                }
                out
            }
            "aggro_raise" => {
                let mut tgt = cur_agg.clone();
                if let Some(&ri) = raise_indices.first() {
                    let boost = 0.08f32.min((1.0 - tgt[ri]) * 0.5);
                    let rem_old = (1.0 - tgt[ri]).max(1e-5);
                    let rem_new = (1.0 - tgt[ri] - boost).max(0.0);
                    for ai in 0..num_actions {
                        if ai == ri {
                            tgt[ai] += boost;
                        } else {
                            tgt[ai] = tgt[ai] / rem_old * rem_new;
                        }
                    }
                }
                build_equity_sorted_lock(&actions, &nw, &eq, &tgt)
            }
            "all_fold" => {
                let mut out = vec![0.0f32; num_actions * num_hands];
                if let Some(fi) = fold_idx {
                    for h in 0..num_hands {
                        out[fi * num_hands + h] = 1.0;
                    }
                }
                out
            }
            "all_call" => {
                let mut out = vec![0.0f32; num_actions * num_hands];
                if let Some(ci) = call_idx {
                    for h in 0..num_hands {
                        out[ci * num_hands + h] = 1.0;
                    }
                }
                out
            }
            // ---- Unopened / Check-Bet Presets (realistic live-cash tendencies) ----
            "no_bluff" => {
                let mut out = cur_strat.clone();
                if let Some(chi) = check_idx {
                    for h in 0..num_hands {
                        if eq[h] < 0.52 {
                            let mut probs: Vec<f32> =
                                (0..num_actions).map(|a| out[a * num_hands + h]).collect();
                            for &bi in &bet_indices {
                                let cut = probs[bi] * 0.70;
                                probs[chi] += cut;
                                probs[bi] -= cut;
                            }
                            normalize_hand_probs(&mut probs);
                            for a in 0..num_actions {
                                out[a * num_hands + h] = probs[a];
                            }
                        }
                    }
                }
                out
            }
            "over_bet" => {
                let mut tgt = cur_agg.clone();
                if let Some(chi) = check_idx {
                    let cut = (tgt[chi] * 0.25).min(0.10);
                    tgt[chi] -= cut;
                    if !bet_indices.is_empty() {
                        let bet_sum: f32 = bet_indices.iter().map(|&bi| tgt[bi]).sum();
                        if bet_sum > 1e-4 {
                            for &bi in &bet_indices {
                                tgt[bi] += cut * (tgt[bi] / bet_sum);
                            }
                        } else {
                            let add_each = cut / bet_indices.len() as f32;
                            for &bi in &bet_indices {
                                tgt[bi] += add_each;
                            }
                        }
                    }
                }
                build_equity_sorted_lock(&actions, &nw, &eq, &tgt)
            }
            "whale_bet" => {
                let mut out = cur_strat.clone();
                if let Some(chi) = check_idx {
                    if !bet_indices.is_empty() {
                        // Compute raw weighted shift first so total extra bet stays <= 14% (realistic, non-extreme)
                        let mut raw_shift_w = 0.0f64;
                        let denom_w = if total_w > 1e-9 {
                            total_w
                        } else {
                            num_hands.max(1) as f64
                        };
                        for h in 0..num_hands {
                            let hw = if total_w > 1e-9 { nw[h] as f64 } else { 1.0 };
                            let frac = if eq[h] < 0.60 { 0.22 } else { 0.10 };
                            raw_shift_w += hw * (out[chi * num_hands + h] as f64) * frac;
                        }
                        let raw_shift = (raw_shift_w / denom_w) as f32;
                        let scale = if raw_shift > 0.14 { 0.14 / raw_shift } else { 1.0 };

                        // Distribute extra whale stabs across bet sizes (mix of existing proportions + uniform splash)
                        let bet_sum: f32 = bet_indices.iter().map(|&bi| cur_agg[bi]).sum();
                        let n_bets = bet_indices.len() as f32;
                        let weights_b: Vec<f32> = bet_indices
                            .iter()
                            .map(|&bi| {
                                if bet_sum > 1e-4 {
                                    0.5 * (cur_agg[bi] / bet_sum) + 0.5 / n_bets
                                } else {
                                    1.0 / n_bets
                                }
                            })
                            .collect();

                        for h in 0..num_hands {
                            let mut probs: Vec<f32> =
                                (0..num_actions).map(|a| out[a * num_hands + h]).collect();
                            let frac = (if eq[h] < 0.60 { 0.22f32 } else { 0.10f32 }) * scale;
                            let shift = probs[chi] * frac;
                            probs[chi] -= shift;
                            for (k, &bi) in bet_indices.iter().enumerate() {
                                probs[bi] += shift * weights_b[k];
                            }
                            normalize_hand_probs(&mut probs);
                            for a in 0..num_actions {
                                out[a * num_hands + h] = probs[a];
                            }
                        }
                    }
                }
                out
            }
            "passive_check" => {
                let mut tgt = cur_agg.clone();
                if let Some(chi) = check_idx {
                    let bet_sum: f32 = bet_indices.iter().map(|&bi| tgt[bi]).sum();
                    let shift = (bet_sum * 0.30).min(0.12);
                    if bet_sum > 1e-4 && shift > 0.0 {
                        let ratio = shift / bet_sum;
                        for &bi in &bet_indices {
                            tgt[bi] -= tgt[bi] * ratio;
                        }
                        tgt[chi] += shift;
                    }
                }
                build_equity_sorted_lock(&actions, &nw, &eq, &tgt)
            }
            "range_bet" => {
                let mut out = vec![0.0f32; num_actions * num_hands];
                if let Some(&bi) = bet_indices.first() {
                    for h in 0..num_hands {
                        out[bi * num_hands + h] = 1.0;
                    }
                }
                out
            }
            "range_check" => {
                let mut out = vec![0.0f32; num_actions * num_hands];
                if let Some(chi) = check_idx {
                    for h in 0..num_hands {
                        out[chi * num_hands + h] = 1.0;
                    }
                }
                out
            }
            other => {
                return Err(format!("未知锁定预设: {other}"));
            }
        };

        // Ensure player matches length
        if strat.len() != num_actions * num_hands {
            strat = cur_strat;
        }
        let _ = p;
        self.pending_lock_history = history;
        self.pending_lock_strategy = strat;
        self.build_lock_preview_json()
    }

    fn paint_lock_hand_inner(
        &mut self,
        hand_idx_169: usize,
        action_freqs_json: &str,
    ) -> Result<String, String> {
        if hand_idx_169 >= 169 {
            return Err("无效牌型索引".to_string());
        }
        let (p_cards, num_actions, history) = {
            let game = self
                .game
                .as_ref()
                .ok_or_else(|| "求解器尚未初始化".to_string())?;
            if game.is_terminal_node() || game.is_chance_node() {
                return Err("只能在玩家行动节点修改锁定".to_string());
            }
            let p = game.current_player();
            (
                game.private_cards(p).to_vec(),
                game.available_actions().len(),
                game.history().to_vec(),
            )
        };
        let num_hands = p_cards.len();
        if self.pending_lock_history != history
            || self.pending_lock_strategy.len() != num_actions * num_hands
        {
            self.preview_lock_preset_inner("existing_or_gto", "")?;
        }

        let target_opt: Option<Vec<f32>> = serde_json::from_str(action_freqs_json)
            .map_err(|e| format!("动作频率解析失败: {e}"))?;

        let target_row = hand_idx_169 / 13;
        let target_col = hand_idx_169 % 13;

        for (h, &(c1, c2)) in p_cards.iter().enumerate() {
            let (r, c) = hand_matrix_index(c1, c2);
            if r == target_row && c == target_col {
                match target_opt {
                    None => {
                        for a in 0..num_actions {
                            self.pending_lock_strategy[a * num_hands + h] = -1.0;
                        }
                    }
                    Some(ref freqs) => {
                        let mut norm = freqs.clone();
                        if norm.len() == num_actions {
                            normalize_hand_probs(&mut norm);
                            for a in 0..num_actions {
                                self.pending_lock_strategy[a * num_hands + h] = norm[a];
                            }
                        }
                    }
                }
            }
        }
        self.build_lock_preview_json()
    }

    fn commit_lock_and_reset_inner(&mut self, label: &str) -> Result<String, String> {
        let (history, breadcrumbs, player, expected_len) = {
            let game = self
                .game
                .as_ref()
                .ok_or_else(|| "求解器尚未初始化".to_string())?;
            if game.is_terminal_node() || game.is_chance_node() {
                return Err("只能在玩家行动节点锁定策略".to_string());
            }
            let p = game.current_player();
            let expected = game.available_actions().len() * game.private_cards(p).len();
            (
                game.history().to_vec(),
                self.breadcrumbs.clone(),
                p,
                expected,
            )
        };

        if self.pending_lock_history != history || self.pending_lock_strategy.len() != expected_len
        {
            return Err("当前没有可提交的节点锁定策略，请先选择一个预设或编辑频率".to_string());
        }

        let prev_histories: Vec<Vec<usize>> =
            self.locks.iter().map(|l| l.history.clone()).collect();
        let any_locked = self.pending_lock_strategy.iter().any(|&v| v > 0.0);
        if !any_locked {
            // Removing lock at this node if user unlocked everything
            self.locks.retain(|l| l.history != history);
        } else {
            let entry = StoredNodeLock {
                history: history.clone(),
                breadcrumbs,
                player,
                label: if label.trim().is_empty() {
                    "自定义锁定".to_string()
                } else {
                    label.trim().to_string()
                },
                strategy: self.pending_lock_strategy.clone(),
            };
            if let Some(pos) = self.locks.iter().position(|l| l.history == history) {
                self.locks[pos] = entry;
            } else {
                self.locks.push(entry);
            }
        }

        self.reset_and_reapply_locks(&prev_histories)
    }

    fn remove_lock_and_reset_inner(&mut self, lock_idx: usize) -> Result<String, String> {
        let prev_histories: Vec<Vec<usize>> =
            self.locks.iter().map(|l| l.history.clone()).collect();
        if lock_idx < self.locks.len() {
            self.locks.remove(lock_idx);
        }
        self.reset_and_reapply_locks(&prev_histories)
    }

    fn clear_all_locks_and_reset_inner(&mut self) -> Result<String, String> {
        let prev_histories: Vec<Vec<usize>> =
            self.locks.iter().map(|l| l.history.clone()).collect();
        self.locks.clear();
        self.pending_lock_history.clear();
        self.pending_lock_strategy.clear();
        self.reset_and_reapply_locks(&prev_histories)
    }

    fn jump_to_history_inner(&mut self, history_json: &str) -> Result<(), String> {
        let hist: Vec<usize> =
            serde_json::from_str(history_json).map_err(|e| format!("路径解析失败: {e}"))?;
        self.reset_to_root_inner()?;
        for action_idx in hist {
            self.play_action_inner(action_idx)?;
        }
        Ok(())
    }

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
            threads: current_thread_count(),
        };

        self.game = Some(game);
        self.use_comp = use_comp;
        self.iteration = 0;
        self.finalized = false;
        self.breadcrumbs.clear();
        self.root_eq_cache = None;
        self.baseline_root_ev = None;
        self.locks.clear();
        self.pending_lock_history.clear();
        self.pending_lock_strategy.clear();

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
            let expl = self.compute_effective_exploitability(game);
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
        let final_expl_pct = {
            let game = self
                .game
                .as_ref()
                .ok_or_else(|| "求解器尚未初始化".to_string())?;
            let expl = self.compute_effective_exploitability(game);
            let pot = game.tree_config().starting_pot as f32;
            if pot > 0.0 { (expl / pot) * 100.0 } else { 0.0 }
        };

        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        if !self.finalized {
            finalize(game);
            self.finalized = true;
        }
        game.back_to_root();
        game.cache_normalized_weights();
        self.breadcrumbs.clear();

        // Snapshot unlocked GTO baseline root EVs once for exploit comparison!
        if self.locks.is_empty() && self.baseline_root_ev.is_none() {
            let e0 = game.expected_values(0);
            let e1 = game.expected_values(1);
            let r0 = compute_average(&e0, game.normalized_weights(0));
            let r1 = compute_average(&e1, game.normalized_weights(1));
            self.baseline_root_ev = Some([r0, r1]);
        }

        Ok(format!(
            "{{\"finalized\":true,\"iteration\":{},\"exploitability_pct\":{:.4},\"has_locks\":{}}}",
            self.iteration,
            final_expl_pct,
            !self.locks.is_empty()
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
        let active_locks = self.build_lock_summaries();
        let game = self
            .game
            .as_mut()
            .ok_or_else(|| "求解器尚未初始化".to_string())?;
        game.cache_normalized_weights();

        let hist_vec = game.history().to_vec();
        let is_root = hist_vec.is_empty();
        let is_locked_node = self.locks.iter().any(|l| l.history == hist_vec);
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
            let p_rw = game.weights(p);
            let total_w: f64 = p_nw.iter().map(|&x| x as f64).sum();
            let total_rw: f64 = p_rw.iter().map(|&x| x as f64).sum();

            for (ai, &act) in raw_actions.iter().enumerate() {
                let (kind, amount, label) = format_action(act);
                let row_offset = ai * num_hands;
                let agg_freq = if total_w > 1e-9 {
                    let mut sum_f = 0.0f64;
                    for hi in 0..num_hands {
                        sum_f += (p_nw[hi] as f64) * (strategy_vec[row_offset + hi] as f64);
                    }
                    (sum_f / total_w) as f32
                } else if total_rw > 1e-9 {
                    let mut sum_f = 0.0f64;
                    for hi in 0..num_hands {
                        sum_f += (p_rw[hi] as f64) * (strategy_vec[row_offset + hi] as f64);
                    }
                    (sum_f / total_rw) as f32
                } else if num_hands > 0 {
                    let mut sum_f = 0.0f64;
                    for hi in 0..num_hands {
                        sum_f += strategy_vec[row_offset + hi] as f64;
                    }
                    (sum_f / num_hands as f64) as f32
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
            history: hist_vec,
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
            baseline_root_ev_oop: self.baseline_root_ev.map(|v| v[0]),
            baseline_root_ev_ip: self.baseline_root_ev.map(|v| v[1]),
            is_locked_node,
            active_locks,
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
    fn test_node_locking_exploit_resolve() {
        let mut solver = BrowserSolver::new();
        let cfg = serde_json::json!({
            "street": "river",
            "flop": "Kh9c6d",
            "turn": "8h",
            "river": "2s",
            "oop_range": "AA,KK,QQ,JJ,TT,AKs,AQs,AJs,KQs,KJs,QJs,JTs,T9s,AKo,AQo,A5s",
            "ip_range": "AA,KK,QQ,JJ,TT,99,88,AKs,AQs,AJs,ATs,KQs,KJs,QJs,JTs,T9s,98s,AKo,AQo",
            "starting_pot": 120,
            "effective_stack": 300,
            "rake_rate": 0.05,
            "rake_cap": 50.0,
            "river_bet_oop": "75%",
            "river_raise_oop": "50%",
            "river_bet_ip": "75%",
            "river_raise_ip": "50%"
        });
        solver.init_game_inner(&cfg.to_string()).unwrap();
        solver.step_inner(100, true).unwrap();
        solver.finalize_game_inner().unwrap();

        let base_json = solver.get_node_state_inner("AsAh", 0, -1).unwrap();
        let base_st: serde_json::Value = serde_json::from_str(&base_json).unwrap();
        let base_oop_ev = base_st["range_ev_oop"].as_f64().unwrap();
        let base_oop_bet = base_st["actions"][1]["agg_freq"].as_f64().unwrap();

        // Verify Check/Bet presets work cleanly
        for pk in ["no_bluff", "over_bet", "whale_bet", "passive_check"] {
            let pj = solver.preview_lock_preset_inner(pk, "").unwrap();
            let pv: serde_json::Value = serde_json::from_str(&pj).unwrap();
            let sum: f64 = pv["agg_freqs"].as_array().unwrap().iter().map(|v| v.as_f64().unwrap()).sum();
            assert!((sum - 1.0).abs() < 1e-2, "preset {pk} agg_freqs sum={sum}");
        }

        // Step into OOP Bet -> IP facing bet, verify new realistic facing-bet presets
        solver.play_action_inner(1).unwrap();
        for pk in ["overfold", "calling_station", "bluff_catcher", "whale", "value_only_raise", "aggro_raise"] {
            let pj = solver.preview_lock_preset_inner(pk, "").unwrap();
            let pv: serde_json::Value = serde_json::from_str(&pj).unwrap();
            let sum: f64 = pv["agg_freqs"].as_array().unwrap().iter().map(|v| v.as_f64().unwrap()).sum();
            assert!((sum - 1.0).abs() < 1e-2, "preset {pk} agg_freqs sum={sum}");
        }
        let prev_json = solver.preview_lock_preset_inner("all_fold", "").unwrap();
        let prev_val: serde_json::Value = serde_json::from_str(&prev_json).unwrap();
        assert!((prev_val["agg_freqs"][0].as_f64().unwrap() - 1.0).abs() < 1e-3);

        solver.commit_lock_and_reset_inner("IP全弃测试").unwrap();
        let step_res: serde_json::Value =
            serde_json::from_str(&solver.step_inner(80, true).unwrap()).unwrap();
        // Free player (OOP) exploitability should converge smoothly under 0.5% pot!
        assert!(step_res["exploitability_pct"].as_f64().unwrap() < 0.5);
        solver.finalize_game_inner().unwrap();

        let exp_json = solver.get_node_state_inner("AsAh", 0, -1).unwrap();
        let exp_st: serde_json::Value = serde_json::from_str(&exp_json).unwrap();
        let exp_oop_ev = exp_st["range_ev_oop"].as_f64().unwrap();
        let exp_oop_bet = exp_st["actions"][1]["agg_freq"].as_f64().unwrap();
        println!(
            "Node Lock Test: base_oop_ev={base_oop_ev:.2} -> exp_oop_ev={exp_oop_ev:.2} | bet {base_oop_bet:.2} -> {exp_oop_bet:.2}"
        );
        assert!(exp_oop_ev > base_oop_ev + 5.0);
        // OOP massively over-bets to exploit 100% fold, while still trapping nuts via Check
        assert!(exp_oop_bet > base_oop_bet + 0.15);
        assert_eq!(exp_st["active_locks"].as_array().unwrap().len(), 1);

        // Clear all locks and re-solve -> returns to baseline GTO
        solver.clear_all_locks_and_reset_inner().unwrap();
        solver.step_inner(100, true).unwrap();
        solver.finalize_game_inner().unwrap();
        let restored: serde_json::Value =
            serde_json::from_str(&solver.get_node_state_inner("AsAh", 0, -1).unwrap()).unwrap();
        assert!((restored["range_ev_oop"].as_f64().unwrap() - base_oop_ev).abs() < 1.0);
        assert_eq!(restored["active_locks"].as_array().unwrap().len(), 0);
    }
}
