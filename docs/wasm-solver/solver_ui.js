/* In-Browser Local Postflop GTO Solver Controller
 * Powered by compiled Rust/WASM b-inary/postflop-solver running in a Web Worker.
 * Configured for 9-Max Cash Game · 5% Rake · 5 BB Cap (No-Flop-No-Drop).
 */
(function () {
  const storeEl = document.getElementById('solverStore');
  if (!storeEl) return;

  let SOLVER_STORE = {};
  try {
    SOLVER_STORE = JSON.parse(storeEl.textContent || '{}');
  } catch (e) {
    console.error('[WASM Solver] Failed to parse solverStore JSON:', e);
    return;
  }

  const SUIT_SYM = { s: '♠', h: '♥', d: '♦', c: '♣' };
  const SUIT_RED = { h: true, d: true };

  function isMobileDevice() {
    const ua = navigator.userAgent || '';
    if (navigator.userAgentData && typeof navigator.userAgentData.mobile === 'boolean') {
      return navigator.userAgentData.mobile;
    }
    const isTouchIpad = navigator.platform === 'MacIntel' && (navigator.maxTouchPoints || 0) > 1;
    return (
      isTouchIpad ||
      /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(ua)
    );
  }

  // Bet sizing presets: tuned for fast browser WASM solving (incl. mobile SIMD mode)
  const TREE_PRESETS = {
    mobile_fast: {
      label: '📱 手机极速 Flop 树（低内存 ≤110MB · 3–10秒）',
      flop_bet_oop: '',
      flop_raise_oop: '75%',
      flop_bet_ip: '50%',
      flop_raise_ip: '',
      turn_bet_oop: '75%',
      turn_raise_oop: '',
      turn_bet_ip: '75%',
      turn_raise_ip: '',
      river_bet_oop: '75%',
      river_raise_oop: '',
      river_bet_ip: '75%',
      river_raise_ip: '',
      disable_turn_donk: true,
      disable_river_donk: true,
      max_flop_raises: 1,
      auto_fit: true,
      max_mem_mb: 110,
      add_allin_threshold: 0.5,
      force_allin_threshold: 0.3,
      merging_threshold: 0.3,
    },
    flop_lite: {
      label: '轻量 Flop 树（无转河Donk · 限1次加注 · 自动内存拟合）',
      flop_bet_oop: '50%',
      flop_raise_oop: '60%',
      flop_bet_ip: '33%, 75%',
      flop_raise_ip: '60%',
      turn_bet_oop: '75%',
      turn_raise_oop: '',
      turn_bet_ip: '75%',
      turn_raise_ip: '',
      river_bet_oop: '75%',
      river_raise_oop: '',
      river_bet_ip: '75%',
      river_raise_ip: '',
      disable_turn_donk: true,
      disable_river_donk: true,
      max_flop_raises: 1,
      auto_fit: true,
      max_mem_mb: 240,
      add_allin_threshold: 0.8,
      force_allin_threshold: 0.25,
      merging_threshold: 0.2,
    },
    fast: {
      label: '均衡 Flop 树（中短 SPR 翻牌含后街加注）',
      flop_bet_oop: '33%, 75%',
      flop_raise_oop: '50%',
      flop_bet_ip: '33%, 75%',
      flop_raise_ip: '50%',
      turn_bet_oop: '66%',
      turn_raise_oop: '50%',
      turn_bet_ip: '66%',
      turn_raise_ip: '50%',
      river_bet_oop: '66%, 125%',
      river_raise_oop: '50%',
      river_bet_ip: '66%, 125%',
      river_raise_ip: '50%',
      disable_turn_donk: true,
      disable_river_donk: true,
      max_flop_raises: 1,
      auto_fit: true,
      add_allin_threshold: 1.2,
      force_allin_threshold: 0.2,
      merging_threshold: 0.15,
    },
    standard: {
      label: '标准树（推荐 Turn/River，1秒内收敛）',
      flop_bet_oop: '33%, 75%',
      flop_raise_oop: '50%',
      flop_bet_ip: '33%, 75%',
      flop_raise_ip: '50%',
      turn_bet_oop: '50%, 100%',
      turn_raise_oop: '50%',
      turn_bet_ip: '50%, 100%',
      turn_raise_ip: '50%',
      river_bet_oop: '33%, 75%, 125%',
      river_raise_oop: '50%',
      river_bet_ip: '33%, 75%, 125%',
      river_raise_ip: '50%',
      disable_turn_donk: false,
      disable_river_donk: false,
      max_flop_raises: 0,
      auto_fit: true,
      add_allin_threshold: 1.5,
      force_allin_threshold: 0.15,
      merging_threshold: 0.1,
    },
    deep: {
      label: '深筹多尺度（Turn/River 精细复盘）',
      flop_bet_oop: '25%, 50%, 100%',
      flop_raise_oop: '50%',
      flop_bet_ip: '25%, 50%, 100%',
      flop_raise_ip: '50%',
      turn_bet_oop: '33%, 75%, 125%',
      turn_raise_oop: '60%',
      turn_bet_ip: '33%, 75%, 125%',
      turn_raise_ip: '60%',
      river_bet_oop: '33%, 75%, 125%, 175%',
      river_raise_oop: '75%',
      river_bet_ip: '33%, 75%, 125%, 175%',
      river_raise_ip: '75%',
      disable_turn_donk: false,
      disable_river_donk: false,
      max_flop_raises: 0,
      auto_fit: true,
      add_allin_threshold: 1.5,
      force_allin_threshold: 0.15,
      merging_threshold: 0.1,
    },
  };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (m) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    })[m]);
  }

  function renderCardChip(card, extraCls) {
    if (!card || card.length !== 2) return `<span class="card-chip suit-s">${esc(card || '-')}</span>`;
    const r = card[0].toUpperCase();
    const s = card[1].toLowerCase();
    const suitCls = SUIT_SYM[s] ? 'suit-' + s : 'suit-s';
    const extra = extraCls ? ' ' + extraCls : '';
    return `<span class="card-chip ${suitCls}${extra}">${esc(r)}${SUIT_SYM[s] || s}</span>`;
  }

  function renderCardsRow(cards, extraCls) {
    if (!cards || !cards.length) return '<span class="muted">-</span>';
    return '<span class="cards-wrap">' + cards.map((c) => renderCardChip(c, extraCls)).join('') + '</span>';
  }

  function renderRealLineHtml(spec) {
    const streets = spec.real_streets || [];
    if (!streets.length) {
      if (!spec.real_line_summary) return '';
      return `<div class="gto-real-title">📝 实战行动参考</div><div class="mono" style="font-size:12px;margin-top:4px">${esc(spec.real_line_summary)}</div>`;
    }

    const headBadges = [];
    if (spec.hero_cards && spec.hero_cards.length === 4) {
      const hc = [spec.hero_cards.slice(0, 2), spec.hero_cards.slice(2, 4)];
      const hSide = spec.hero_player === 0 ? spec.oop.pos : spec.hero_player === 1 ? spec.ip.pos : '';
      headBadges.push(
        `<span class="gto-real-hand-tag hero">★ Hero${hSide ? ' (' + esc(hSide) + ')' : ''} ${renderCardsRow(hc)}</span>`
      );
    }
    (spec.villain_showdown || []).forEach((v) => {
      headBadges.push(
        `<span class="gto-real-hand-tag">对手 ${esc(v.pos)} 亮牌 ${renderCardsRow(v.cards)}</span>`
      );
    });

    const rowsHtml = streets
      .map((st) => {
        const skey = st.key || 'flop';
        const isNewSingle = skey === 'turn' || skey === 'river';
        const cardsHtml =
          st.cards && st.cards.length
            ? (isNewSingle ? '<span class="muted" style="font-weight:800;font-size:11px">+</span>' : '') +
              renderCardsRow(st.cards, isNewSingle ? 'new-card' : '')
            : '';
        const potHtml = st.pot_bb != null && skey !== 'pre'
          ? `<span class="gto-pot-pill">池 ${Number(st.pot_bb).toFixed(1)} BB</span>`
          : '';

        const actsHtml = (st.actions || [])
          .map((a) => {
            const heroTag = a.is_hero ? '<span class="hero-star">Hero</span>' : '';
            const amtTxt = a.amt_bb != null ? ` <span class="mono">${Number(a.amt_bb).toFixed(1)}BB</span>` : '';
            const pctTxt = a.pct_pot != null ? ` <span class="gto-act-pct">(${a.pct_pot}%)</span>` : '';
            return `<span class="gto-act-pill k-${esc(a.kind)} ${a.is_hero ? 'hero' : ''}">
              ${heroTag}<span class="pos">${esc(a.pos)}</span> ${esc(a.verb)}${amtTxt}${pctTxt}
            </span>`;
          })
          .join('<span class="gto-act-arrow">›</span>');

        return `<div class="gto-real-row st-${esc(skey)}">
          <span class="gto-st-badge st-${esc(skey)}">${esc(st.label)}</span>
          ${cardsHtml}
          ${potHtml}
          <div class="gto-real-acts">${actsHtml || '<span class="muted" style="font-size:11.5px">无行动</span>'}</div>
        </div>`;
      })
      .join('');

    return `
      <div class="gto-real-head">
        <div class="gto-real-title">
          <span>📝 实战行动参考</span>
          ${headBadges.join('')}
        </div>
      </div>
      <div class="gto-real-rows">${rowsHtml}</div>`;
  }

  function handClassFromCombo(comboStr) {
    if (!comboStr || comboStr.length !== 4) return '';
    const order = '23456789TJQKA';
    const r1 = comboStr[0].toUpperCase();
    const s1 = comboStr[1].toLowerCase();
    const r2 = comboStr[2].toUpperCase();
    const s2 = comboStr[3].toLowerCase();
    const i1 = order.indexOf(r1);
    const i2 = order.indexOf(r2);
    if (i1 < 0 || i2 < 0) return '';
    if (i1 === i2) return r1 + r2;
    const hi = i1 > i2 ? r1 : r2;
    const lo = i1 > i2 ? r2 : r1;
    return hi + lo + (s1 === s2 ? 's' : 'o');
  }

  function actionColor(act, idx, actions) {
    if (!act) return '#64748b';
    if (act.kind === 'Fold') return '#3b82f6';
    if (act.kind === 'Check' || act.kind === 'Call') return '#10b981';
    if (act.kind === 'AllIn') return '#991b1b';
    // Bet / Raise palette from warm orange (smaller) -> crimson (larger)
    const betActs = (actions || []).filter((a) => a.kind === 'Bet' || a.kind === 'Raise');
    const pos = betActs.findIndex((a) => a.index === act.index);
    const palette = ['#f59e0b', '#ef4444', '#dc2626', '#b91c1c'];
    return palette[Math.min(Math.max(0, pos), palette.length - 1)];
  }

  function fmtBB(units) {
    if (units == null || Number.isNaN(Number(units))) return '-';
    return (Number(units) / 10.0).toFixed(2);
  }

  function fmtChips(units, bb) {
    if (units == null || !bb) return '';
    const chips = Math.round((Number(units) / 10.0) * bb);
    return `${chips.toLocaleString()}`;
  }

  // --- Hand Category Breakdown Engine (GTO Wizard style Made Hands + Draws) ---
  const HC_RANK_MAP = {
    '2': 2, '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, '8': 8,
    '9': 9, T: 10, J: 11, Q: 12, K: 13, A: 14,
  };
  const HC_SUIT_MAP = { s: 0, h: 1, d: 2, c: 3 };

  const HC_MADE_DEFS = [
    { key: 'sf', label: '同花顺', color: '#7c3aed' },
    { key: 'quads', label: '四条', color: '#7c3aed' },
    { key: 'fh', label: '葫芦', color: '#9333ea' },
    { key: 'flush', label: '同花', color: '#dc2626' },
    { key: 'straight', label: '顺子', color: '#ea580c' },
    { key: 'set', label: '暗三 (Set)', color: '#d97706' },
    { key: 'trips', label: '明三 (Trips)', color: '#d97706' },
    { key: 'two_pair', label: '两对', color: '#ca8a04' },
    { key: 'overpair', label: '超对', color: '#059669' },
    { key: 'tp_good', label: '顶对·强踢', color: '#0d9488' },
    { key: 'tp_weak', label: '顶对·弱踢', color: '#14b8a6' },
    { key: 'pp_below_top', label: '顶二间口袋对', color: '#0284c7' },
    { key: 'second_pair', label: '第二对', color: '#2563eb' },
    { key: 'weak_pair', label: '弱对 / 低对', color: '#6366f1' },
    { key: 'ace_high', label: 'A 高牌', color: '#64748b' },
    { key: 'air', label: '其他高牌/空气', color: '#94a3b8' },
  ];

  const HC_DRAW_DEFS = [
    { key: 'combo_draw', label: '同花+顺子双听', color: '#dc2626' },
    { key: 'nfd', label: '坚果听花 (NFD)', color: '#ea580c' },
    { key: 'fd', label: '听同花 (FD)', color: '#f59e0b' },
    { key: 'oesd', label: '两头顺 / 双卡顺', color: '#0284c7' },
    { key: 'gutshot', label: '卡顺听牌', color: '#6366f1' },
    { key: 'bdfd', label: '后门听花 (双花)', color: '#14b8a6' },
    { key: 'overcards', label: '纯两张高张', color: '#8b5cf6' },
    { key: 'made_no_draw', label: '纯成牌 (无听牌)', color: '#059669' },
    { key: 'no_draw', label: '无成牌无听牌', color: '#94a3b8' },
  ];

  function hcParseCard(str) {
    if (!str || str.length !== 2) return null;
    const r = HC_RANK_MAP[str[0].toUpperCase()];
    const s = HC_SUIT_MAP[str[1].toLowerCase()];
    if (!r || s == null) return null;
    return { r, s };
  }

  function hcBestStraightHi(rankMask) {
    const m = rankMask | (rankMask & (1 << 14) ? 1 << 1 : 0);
    for (let hi = 14; hi >= 5; hi--) {
      const need = 0x1f << (hi - 4);
      if ((m & need) === need) return hi;
    }
    return 0;
  }

  function hcAnalyzeBoard(boardStrs) {
    const cards = (boardStrs || []).map(hcParseCard).filter(Boolean);
    const rankCounts = new Int8Array(15);
    const suitCounts = new Int8Array(4);
    const suitMasks = new Int32Array(4);
    const suitMinRank = [99, 99, 99, 99];
    let rankMask = 0;

    for (let i = 0; i < cards.length; i++) {
      const c = cards[i];
      rankCounts[c.r]++;
      suitCounts[c.s]++;
      suitMasks[c.s] |= 1 << c.r;
      if (c.r < suitMinRank[c.s]) suitMinRank[c.s] = c.r;
      rankMask |= 1 << c.r;
    }

    const distinctDesc = [];
    const pairsDesc = [];
    const tripsDesc = [];
    const quadsDesc = [];
    for (let r = 14; r >= 2; r--) {
      if (rankCounts[r] > 0) distinctDesc.push(r);
      if (rankCounts[r] === 2) pairsDesc.push(r);
      else if (rankCounts[r] === 3) tripsDesc.push(r);
      else if (rankCounts[r] === 4) quadsDesc.push(r);
    }

    let boardFhTrip = 0;
    let boardFhPair = 0;
    if (tripsDesc.length > 0) {
      boardFhTrip = tripsDesc[0];
      for (let r = 14; r >= 2; r--) {
        if (r !== boardFhTrip && rankCounts[r] >= 2) {
          boardFhPair = r;
          break;
        }
      }
    }

    const boardStraightHi = cards.length >= 5 ? hcBestStraightHi(rankMask) : 0;

    // Highest unseen rank for each suit (for exact Nut Flush Draw detection even when Ace of suit is on board)
    const suitTopUnseen = [14, 14, 14, 14];
    for (let s = 0; s < 4; s++) {
      for (let r = 14; r >= 2; r--) {
        if ((suitMasks[s] & (1 << r)) === 0) {
          suitTopUnseen[s] = r;
          break;
        }
      }
    }

    return {
      len: cards.length,
      cards,
      rankCounts,
      suitCounts,
      suitMasks,
      suitMinRank,
      suitTopUnseen,
      rankMask,
      distinctDesc,
      maxRank: distinctDesc[0] || 0,
      pairsDesc,
      tripsDesc,
      quadsDesc,
      boardFhTrip,
      boardFhPair,
      boardStraightHi,
    };
  }

  function hcClassifyCombo(comboStr, b) {
    if (!comboStr || comboStr.length !== 4 || !b || b.len < 3) {
      return { made: 'air', draw: 'no_draw' };
    }
    const h0 = hcParseCard(comboStr.slice(0, 2));
    const h1 = hcParseCard(comboStr.slice(2, 4));
    if (!h0 || !h1) return { made: 'air', draw: 'no_draw' };

    const allCounts = new Int8Array(b.rankCounts);
    const holeCounts = new Int8Array(15);
    allCounts[h0.r]++;
    allCounts[h1.r]++;
    holeCounts[h0.r]++;
    holeCounts[h1.r]++;

    const allRankMask = b.rankMask | (1 << h0.r) | (1 << h1.r);
    const holeSuit = [0, 0, 0, 0];
    holeSuit[h0.s]++;
    holeSuit[h1.s]++;

    // 1. Check Straight Flush & Flush (requiring hole card participation)
    let isSf = false;
    let isFlush = false;
    for (let s = 0; s < 4; s++) {
      if (holeSuit[s] === 0) continue;
      const tot = b.suitCounts[s] + holeSuit[s];
      if (tot >= 5) {
        let sm = b.suitMasks[s];
        if (h0.s === s) sm |= 1 << h0.r;
        if (h1.s === s) sm |= 1 << h1.r;
        const sfAll = hcBestStraightHi(sm);
        const sfBoard = b.suitCounts[s] >= 5 ? hcBestStraightHi(b.suitMasks[s]) : 0;
        if (sfAll > 0 && sfAll > sfBoard) {
          isSf = true;
          break;
        }
        if (sfBoard === 0) {
          if (b.suitCounts[s] < 5) {
            isFlush = true;
          } else {
            const maxHoleS = Math.max(h0.s === s ? h0.r : 0, h1.s === s ? h1.r : 0);
            if (maxHoleS > b.suitMinRank[s]) {
              isFlush = true;
            }
          }
        }
      }
    }

    let made = '';
    if (isSf) {
      made = 'sf';
    }

    // 2. Quads (must use >= 1 hole card)
    if (!made) {
      for (let r = 14; r >= 2; r--) {
        if (allCounts[r] === 4 && holeCounts[r] >= 1) {
          made = 'quads';
          break;
        }
      }
    }

    // 3. Full House (must improve over board FH if board already has FH)
    if (!made) {
      let tripR = 0;
      let pairR = 0;
      for (let r = 14; r >= 2; r--) {
        if (allCounts[r] >= 3) {
          tripR = r;
          break;
        }
      }
      if (tripR > 0) {
        for (let r = 14; r >= 2; r--) {
          if (r !== tripR && allCounts[r] >= 2) {
            pairR = r;
            break;
          }
        }
      }
      if (tripR > 0 && pairR > 0) {
        const boardHasFh = b.boardFhTrip > 0 && b.boardFhPair > 0;
        if (
          !boardHasFh ||
          tripR > b.boardFhTrip ||
          (tripR === b.boardFhTrip && pairR > b.boardFhPair)
        ) {
          made = 'fh';
        }
      }
    }

    // 4. Flush
    if (!made && isFlush) {
      made = 'flush';
    }

    // 5. Straight (must strictly beat any 5-card board straight)
    const stAll = hcBestStraightHi(allRankMask);
    if (!made && stAll > 0 && stAll > b.boardStraightHi) {
      made = 'straight';
    }

    // 6. Set / Trips (must use >= 1 hole card)
    if (!made) {
      for (let r = 14; r >= 2; r--) {
        if (allCounts[r] === 3 && holeCounts[r] >= 1) {
          made = holeCounts[r] === 2 ? 'set' : 'trips';
          break;
        }
      }
    }

    // 7. Two Pair / Pairs / High Card (board-structure aware)
    const classifyTopKicker = (kickR) => {
      let better = 0;
      for (let rk = 14; rk > kickR; rk--) {
        if (b.rankCounts[rk] === 0) better++;
      }
      return better <= 2 ? 'tp_good' : 'tp_weak';
    };

    if (!made) {
      const topB = b.distinctDesc[0] || 0;
      const secB = b.distinctDesc[1] || 0;
      const isPocket = h0.r === h1.r;

      if (b.quadsDesc.length > 0 || b.tripsDesc.length > 0) {
        // Any improvement (quads/fh) already caught above; remaining hands play board
        made = Math.max(h0.r, h1.r) === 14 ? 'ace_high' : 'air';
      } else if (b.pairsDesc.length === 0) {
        // Unpaired board
        if (isPocket) {
          if (h0.r > topB) made = 'overpair';
          else if (secB && h0.r > secB) made = 'pp_below_top';
          else made = 'weak_pair';
        } else {
          const hit0 = b.rankCounts[h0.r] === 1;
          const hit1 = b.rankCounts[h1.r] === 1;
          if (hit0 && hit1) {
            made = 'two_pair';
          } else if (hit0 || hit1) {
            const pairR = hit0 ? h0.r : h1.r;
            const kickR = hit0 ? h1.r : h0.r;
            if (pairR === topB) made = classifyTopKicker(kickR);
            else if (secB && pairR === secB) made = 'second_pair';
            else made = 'weak_pair';
          } else {
            made = Math.max(h0.r, h1.r) === 14 ? 'ace_high' : 'air';
          }
        }
      } else if (b.pairsDesc.length === 1) {
        // Single-paired board
        const bp = b.pairsDesc[0];
        if (isPocket) {
          if (h0.r > topB) made = 'overpair';
          else if (secB && h0.r > secB) made = 'pp_below_top';
          else made = 'weak_pair';
        } else {
          const hit0 = b.rankCounts[h0.r] === 1;
          const hit1 = b.rankCounts[h1.r] === 1;
          if (hit0 && hit1) {
            if (Math.min(h0.r, h1.r) > bp) {
              made = 'two_pair';
            } else {
              const hiHit = Math.max(h0.r, h1.r);
              if (hiHit === topB) made = 'tp_weak';
              else if (secB && hiHit === secB) made = 'second_pair';
              else made = 'weak_pair';
            }
          } else if (hit0 || hit1) {
            const pairR = hit0 ? h0.r : h1.r;
            const kickR = hit0 ? h1.r : h0.r;
            if (pairR === topB) made = classifyTopKicker(kickR);
            else if (secB && pairR === secB) made = 'second_pair';
            else made = 'weak_pair';
          } else {
            made = Math.max(h0.r, h1.r) === 14 ? 'ace_high' : 'air';
          }
        }
      } else {
        // Two-pair board (e.g. K K 7 7 2)
        const bpLo = b.pairsDesc[1];
        if (isPocket) {
          if (h0.r > topB) made = 'overpair';
          else if (h0.r > bpLo) made = 'pp_below_top';
          else made = 'air'; // counterfeited by board two-pair
        } else {
          const hit0 = b.rankCounts[h0.r] === 1;
          const hit1 = b.rankCounts[h1.r] === 1;
          const bestHit = Math.max(hit0 ? h0.r : 0, hit1 ? h1.r : 0);
          if (bestHit > bpLo) {
            const kickR = bestHit === h0.r ? h1.r : h0.r;
            if (bestHit === topB) made = classifyTopKicker(kickR);
            else made = 'second_pair';
          } else {
            made = Math.max(h0.r, h1.r) === 14 ? 'ace_high' : 'air';
          }
        }
      }
    }

    // 8. Draw Classification (Flop & Turn only)
    let draw = made === 'ace_high' || made === 'air' ? 'no_draw' : 'made_no_draw';
    if (b.len === 3 || b.len === 4) {
      const strongMadeFlush = made === 'sf' || made === 'quads' || made === 'fh' || made === 'flush';
      const strongMadeStraight = strongMadeFlush || made === 'straight';

      let hasFD = false;
      let isNfd = false;
      if (!strongMadeFlush) {
        for (let s = 0; s < 4; s++) {
          if (holeSuit[s] >= 1 && holeSuit[s] + b.suitCounts[s] === 4) {
            hasFD = true;
            const topAvail = b.suitTopUnseen[s];
            if ((h0.s === s && h0.r === topAvail) || (h1.s === s && h1.r === topAvail)) {
              isNfd = true;
            }
          }
        }
      }

      let strRanks = 0;
      if (!strongMadeStraight) {
        for (let r = 2; r <= 14; r++) {
          if ((allRankMask & (1 << r)) !== 0 || allCounts[r] >= 4) continue;
          const nextAll = hcBestStraightHi(allRankMask | (1 << r));
          if (nextAll > 0) {
            const nextBoard = b.len >= 4 ? hcBestStraightHi(b.rankMask | (1 << r)) : 0;
            if (nextAll > nextBoard) strRanks++;
          }
        }
      }
      const isOesd = strRanks >= 2;
      const isGutshot = strRanks === 1;
      const isBdfd =
        b.len === 3 &&
        !strongMadeFlush &&
        !hasFD &&
        h0.s === h1.s &&
        b.suitCounts[h0.s] === 1;
      const isOvercards =
        (made === 'ace_high' || made === 'air') &&
        Math.min(h0.r, h1.r) > b.maxRank;

      if (hasFD && (isOesd || isGutshot)) draw = 'combo_draw';
      else if (hasFD && isNfd) draw = 'nfd';
      else if (hasFD) draw = 'fd';
      else if (isOesd) draw = 'oesd';
      else if (isGutshot) draw = 'gutshot';
      else if (isBdfd) draw = 'bdfd';
      else if (isOvercards) draw = 'overcards';
    }

    return { made, draw };
  }

  function computeCategoryBreakdown(st) {
    if (!st || !st.board || st.board.length < 3 || !st.matrix) return null;
    const b = hcAnalyzeBoard(st.board);
    const hasStrat = st.node_type === 'player' && st.player === st.matrix_player && (st.actions || []).length > 0;
    const numActions = hasStrat ? st.actions.length : 0;
    const heroKey =
      st.hero && st.hero.player === st.matrix_player && st.hero.cards
        ? st.hero.cards.toLowerCase()
        : '';

    const makeBuckets = (defs) => {
      const map = {};
      defs.forEach((d) => {
        map[d.key] = {
          key: d.key,
          label: d.label,
          color: d.color,
          weight: 0,
          eqSum: 0,
          evSum: 0,
          evWeight: 0,
          freqSums: new Float64Array(numActions),
          combos: [],
          cellMatchCount: {}, // matrix cell idx -> matching combos count
          cellTotalCount: {}, // matrix cell idx -> total active combos count
          hasHero: false,
        };
      });
      return map;
    };

    const madeMap = makeBuckets(HC_MADE_DEFS);
    const drawMap = makeBuckets(HC_DRAW_DEFS);

    let totalWeight = 0;
    let totalEqSum = 0;
    let totalEvSum = 0;
    let totalEvWeight = 0;
    const totalFreqSums = new Float64Array(numActions);

    for (let ci = 0; ci < st.matrix.length; ci++) {
      const cell = st.matrix[ci];
      const combos = cell.combos || [];
      if (!combos.length) continue;

      let cellActive = 0;
      for (let k = 0; k < combos.length; k++) {
        if ((combos[k].w || 0) > 1e-9) cellActive++;
      }
      if (cellActive === 0) continue;

      for (let k = 0; k < combos.length; k++) {
        const cb = combos[k];
        const w = Number(cb.w || 0);
        if (w <= 1e-9) continue;

        const cls = hcClassifyCombo(cb.c, b);
        const isHeroCombo = heroKey && cb.c.toLowerCase() === heroKey;

        totalWeight += w;
        totalEqSum += w * (cb.eq || 0);
        if (cb.ev != null) {
          totalEvSum += w * cb.ev;
          totalEvWeight += w;
        }
        if (hasStrat && cb.freqs) {
          for (let a = 0; a < numActions; a++) {
            totalFreqSums[a] += w * (cb.freqs[a] || 0);
          }
        }

        const addTo = (bucket) => {
          if (!bucket) return;
          bucket.weight += w;
          bucket.eqSum += w * (cb.eq || 0);
          if (cb.ev != null) {
            bucket.evSum += w * cb.ev;
            bucket.evWeight += w;
          }
          if (hasStrat && cb.freqs) {
            for (let a = 0; a < numActions; a++) {
              bucket.freqSums[a] += w * (cb.freqs[a] || 0);
            }
          }
          bucket.combos.push(cb);
          bucket.cellMatchCount[ci] = (bucket.cellMatchCount[ci] || 0) + 1;
          bucket.cellTotalCount[ci] = cellActive;
          if (isHeroCombo) bucket.hasHero = true;
        };

        addTo(madeMap[cls.made]);
        if (b.len <= 4) addTo(drawMap[cls.draw]);
      }
    }

    const finalizeList = (defs, map) =>
      defs
        .map((d) => {
          const bk = map[d.key];
          if (!bk || bk.weight <= 1e-6) return null;
          const freqs = [];
          for (let a = 0; a < numActions; a++) {
            freqs.push(bk.freqSums[a] / bk.weight);
          }
          bk.combos.sort((x, y) => {
            if (x.ev != null && y.ev != null && Math.abs(y.ev - x.ev) > 1e-4) return y.ev - x.ev;
            return (y.eq || 0) - (x.eq || 0);
          });
          return {
            key: bk.key,
            label: bk.label,
            color: bk.color,
            combosCount: bk.weight,
            pct: totalWeight > 0 ? (bk.weight / totalWeight) * 100 : 0,
            freqs,
            eq: bk.eqSum / bk.weight,
            ev: bk.evWeight > 0 ? bk.evSum / bk.evWeight : null,
            combos: bk.combos,
            cellMatchCount: bk.cellMatchCount,
            cellTotalCount: bk.cellTotalCount,
            hasHero: bk.hasHero,
          };
        })
        .filter(Boolean);

    const totalFreqs = [];
    for (let a = 0; a < numActions; a++) {
      totalFreqs.push(totalWeight > 0 ? totalFreqSums[a] / totalWeight : 0);
    }

    return {
      boardLen: b.len,
      hasDraws: b.len === 3 || b.len === 4,
      hasStrat,
      totalCombos: totalWeight,
      totalFreqs,
      totalEq: totalWeight > 0 ? totalEqSum / totalWeight : 0,
      totalEv: totalEvWeight > 0 ? totalEvSum / totalEvWeight : null,
      made: finalizeList(HC_MADE_DEFS, madeMap),
      draw: b.len <= 4 ? finalizeList(HC_DRAW_DEFS, drawMap) : [],
    };
  }

  // Expose pure evaluator for automated verification
  window.__gtoClassifyCombo = function (comboStr, boardArr) {
    return hcClassifyCombo(comboStr, hcAnalyzeBoard(boardArr));
  };

  // --- Visual 13x13 Interactive Range Studio Helpers ---
  const RE_RANKS = ['A', 'K', 'Q', 'J', 'T', '9', '8', '7', '6', '5', '4', '3', '2'];
  const RE_CELL_META = [];
  const RE_HAND_TO_IDX = {};

  (function initRangeMeta() {
    for (let r = 0; r < 13; r++) {
      for (let c = 0; c < 13; c++) {
        const idx = r * 13 + c;
        const isPair = r === c;
        const isSuited = r < c;
        const hiIdx = Math.min(r, c);
        const loIdx = Math.max(r, c);
        const name = isPair
          ? RE_RANKS[r] + RE_RANKS[c]
          : RE_RANKS[hiIdx] + RE_RANKS[loIdx] + (isSuited ? 's' : 'o');
        const combos = isPair ? 6 : isSuited ? 4 : 12;
        const rHi = 14 - hiIdx;
        const rLo = 14 - loIdx;
        const gap = rHi - rLo;
        let score;
        if (isPair) {
          score = 32 + rHi * 3.8;
        } else {
          score =
            rHi * 2.5 +
            rLo * 1.45 +
            (isSuited ? 9.8 : 0) +
            (rHi === 14 && isSuited && rLo <= 5 ? 9.5 : 0) +
            (gap === 1 ? 6.8 : gap === 2 ? 3.6 : gap === 3 ? 1.2 : -gap * 1.1) +
            (rHi >= 11 && rLo >= 10 ? 5.5 : 0);
        }
        RE_CELL_META.push({ idx, r, c, name, combos, isPair, isSuited, score });
        RE_HAND_TO_IDX[name.toUpperCase()] = idx;
      }
    }
  })();

  const RE_ORDER_BY_STRENGTH = RE_CELL_META.slice()
    .sort((a, b) => b.score - a.score)
    .map((m) => m.idx);

  const QUICK_RANGE_PRESETS = {
    utg_rfi: {
      label: 'UTG Open (~12%)',
      pio: 'AA,KK,QQ,JJ,TT,99,88,77,66:0.5,AKs,AQs,AJs,ATs,A9s:0.25,A5s:0.5,A4s:0.25,KQs,KJs,KTs,QJs,QTs:0.5,JTs,T9s:0.5,AKo,AQo,AJo:0.5,KQo:0.5',
    },
    hj_rfi: {
      label: 'HJ Open (~19%)',
      pio: 'AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33:0.5,AKs,AQs,AJs,ATs,A9s,A8s,A7s:0.5,A6s:0.5,A5s,A4s,A3s,A2s,KQs,KJs,KTs,K9s,K8s:0.5,QJs,QTs,Q9s,JTs,J9s,T9s,T8s:0.5,98s,87s:0.75,76s:0.5,65s:0.25,AKo,AQo,AJo,ATo,KQo,KJo,QJo:0.5',
    },
    co_rfi: {
      label: 'CO Open (~27%)',
      pio: 'AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33,22,AKs,AQs,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,KQs,KJs,KTs,K9s,K8s,K7s:0.5,K6s:0.5,QJs,QTs,Q9s,Q8s:0.5,JTs,J9s,J8s:0.5,T9s,T8s,98s,97s:0.5,87s,76s,65s:0.75,54s:0.5,AKo,AQo,AJo,ATo,A9o:0.5,KQo,KJo,KTo:0.75,QJo,QTo:0.5,JTo:0.5',
    },
    btn_rfi: {
      label: 'BTN Open (~42%)',
      pio: 'AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33,22,AKs,AQs,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,KQs,KJs,KTs,K9s,K8s,K7s,K6s,K5s,K4s:0.75,K3s:0.5,K2s:0.5,QJs,QTs,Q9s,Q8s,Q7s:0.75,Q6s:0.5,Q5s:0.5,JTs,J9s,J8s,J7s:0.5,T9s,T8s,T7s:0.5,98s,97s,87s,86s:0.5,76s,75s:0.5,65s,54s,AKo,AQo,AJo,ATo,A9o,A8o,A7o:0.5,A5o:0.5,KQo,KJo,KTo,K9o:0.75,QJo,QTo,Q9o:0.5,JTo,J9o:0.5,T9o:0.5',
    },
    sb_rfi: {
      label: 'SB Open (~34%)',
      pio: 'AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33,22:0.5,AKs,AQs,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,KQs,KJs,KTs,K9s,K8s,K7s:0.75,K6s:0.75,K5s:0.5,QJs,QTs,Q9s,Q8s:0.75,JTs,J9s,J8s:0.5,T9s,T8s:0.75,98s,87s,76s:0.75,65s:0.5,54s:0.5,AKo,AQo,AJo,ATo,A9o:0.75,A8o:0.5,KQo,KJo,KTo,QJo,QTo:0.5,JTo:0.5',
    },
    bb_vs_ep: {
      label: 'BB 防守 vs 前位 (~22%)',
      pio: 'TT:0.5,99,88,77,66,55,44,33,22,AQs:0.5,AJs,ATs,A9s,A8s,A7s,A6s,A5s:0.5,A4s:0.75,A3s,A2s,KQs:0.75,KJs,KTs,K9s,K8s:0.5,QJs,QTs,Q9s,Q8s:0.5,JTs,J9s,J8s:0.5,T9s,T8s:0.75,98s,97s:0.5,87s,76s,65s,54s,AQo:0.75,AJo,ATo,KQo,KJo:0.75,QJo:0.5',
    },
    bb_vs_lp: {
      label: 'BB 防守 vs 后位 (~36%)',
      pio: '99:0.5,88,77,66,55,44,33,22,AJs:0.5,ATs,A9s,A8s,A7s,A6s,A5s:0.5,A4s:0.5,A3s,A2s,KQs:0.5,KJs,KTs,K9s,K8s,K7s,K6s,K5s:0.75,K4s:0.5,K3s:0.5,QJs,QTs,Q9s,Q8s,Q7s:0.75,Q6s:0.5,JTs,J9s,J8s,J7s:0.5,T9s,T8s,T7s:0.75,98s,97s,87s,86s:0.75,76s,75s:0.5,65s,54s,43s:0.5,AQo:0.5,AJo,ATo,A9o,A8o:0.75,A7o:0.5,KQo,KJo,KTo,K9o:0.75,QJo,QTo,Q9o:0.5,JTo,J9o:0.5,T9o:0.5',
    },
    tbet_ep: {
      label: '3-Bet vs 前位 (~6%)',
      pio: 'AA,KK,QQ,JJ:0.75,TT:0.25,AKs,AQs:0.5,AJs:0.25,A5s:0.75,A4s:0.5,KQs:0.5,KJs:0.25,QJs:0.25,JTs:0.25,T9s:0.25,AKo,AQo:0.5',
    },
    tbet_lp: {
      label: '3-Bet vs 后位 (~11%)',
      pio: 'AA,KK,QQ,JJ,TT:0.75,99:0.5,AKs,AQs,AJs:0.75,ATs:0.5,A5s,A4s,A3s:0.5,A2s:0.5,KQs,KJs:0.75,KTs:0.5,QJs:0.5,QTs:0.5,JTs:0.5,T9s:0.5,98s:0.25,87s:0.25,AKo,AQo,AJo:0.5,KQo:0.5',
    },
    call_3b: {
      label: '跟注 3-Bet (~9%)',
      pio: 'QQ:0.5,JJ,TT,99,88,77:0.75,66:0.5,AKs:0.25,AQs,AJs,ATs,A5s:0.5,A4s:0.5,KQs,KJs,KTs:0.75,QJs,QTs:0.5,JTs,T9s:0.75,98s:0.5,87s:0.5,AKo:0.5,AQo:0.75',
    },
    fbet: {
      label: '4-Bet 范围 (~3.5%)',
      pio: 'AA,KK,QQ:0.5,JJ:0.25,AKs:0.75,A5s:0.5,A4s:0.25,KQs:0.25,AKo:0.75,AQo:0.25',
    },
    tight_call: {
      label: '紧手/老实人跟注 (~11%)',
      pio: 'JJ:0.25,TT,99,88,77,66,55:0.5,AQs:0.75,AJs,ATs,KQs,KJs,QJs,JTs,T9s:0.5,AQo:0.75,AJo:0.5,KQo:0.5',
    },
    loose_fish: {
      label: '松鱼/娱乐玩家宽跟注 (~48%)',
      pio: 'JJ:0.5,TT,99,88,77,66,55,44,33,22,AQs:0.5,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,KQs,KJs,KTs,K9s,K8s,K7s,K6s,K5s,K4s,K3s,K2s,QJs,QTs,Q9s,Q8s,Q7s,Q6s,Q5s,Q4s,JTs,J9s,J8s,J7s,J6s,T9s,T8s,T7s,T6s,98s,97s,96s,87s,86s,76s,75s,65s,64s,54s,43s,AQo:0.5,AJo,ATo,A9o,A8o,A7o,A6o,A5o,A4o,KQo,KJo,KTo,K9o,K8o,QJo,QTo,Q9o,JTo,J9o,T9o,98o',
    },
    super_wide: {
      label: '超松任意牌 (~70%)',
      pio: '22+,A2s+,K2s+,Q2s+,J2s+,T4s+,95s+,84s+,74s+,63s+,53s+,43s,A2o+,K5o+,Q7o+,J7o+,T7o+,97o+,86o+,76o,65o',
    },
  };

  function presetOptionsHtml() {
    let html = '<option value="">⚡ 套用常用 9人桌范围 ▾</option><option value="__default__">↺ 还原此手牌默认范围</option>';
    Object.keys(QUICK_RANGE_PRESETS).forEach((k) => {
      html += `<option value="${k}">${esc(QUICK_RANGE_PRESETS[k].label)}</option>`;
    });
    return html;
  }

  function parsePioToWeights(pioStr) {
    const weights = new Float32Array(169);
    const extras = [];
    const tokens = String(pioStr || '').split(',');
    const rankIdx = (ch) => RE_RANKS.indexOf(ch.toUpperCase());

    const setHand = (h, w) => {
      const idx = RE_HAND_TO_IDX[h.toUpperCase()];
      if (idx != null) weights[idx] = w;
    };

    tokens.forEach((raw) => {
      const t = raw.trim();
      if (!t) return;
      let expr = t;
      let w = 1.0;
      const colon = t.indexOf(':');
      if (colon >= 0) {
        expr = t.slice(0, colon).trim();
        const parsedW = parseFloat(t.slice(colon + 1));
        w = Number.isFinite(parsedW) ? Math.max(0, Math.min(1, parsedW)) : 1.0;
      }
      if (!expr) return;

      // Exact singleton (AA, AKs, AKo)
      if (RE_HAND_TO_IDX[expr.toUpperCase()] != null) {
        setHand(expr, w);
        return;
      }
      // Generic pairless 2-char non-pair (e.g., AK -> AKs + AKo)
      if (expr.length === 2 && rankIdx(expr[0]) >= 0 && rankIdx(expr[1]) >= 0 && expr[0].toUpperCase() !== expr[1].toUpperCase()) {
        const i1 = rankIdx(expr[0]);
        const i2 = rankIdx(expr[1]);
        const hi = RE_RANKS[Math.min(i1, i2)];
        const lo = RE_RANKS[Math.max(i1, i2)];
        setHand(hi + lo + 's', w);
        setHand(hi + lo + 'o', w);
        return;
      }
      // Plus range: TT+, ATs+, KJo+
      if (expr.endsWith('+')) {
        const base = expr.slice(0, -1);
        const r1 = rankIdx(base[0] || '');
        const r2 = rankIdx(base[1] || '');
        const suf = (base[2] || '').toLowerCase();
        if (r1 >= 0 && r2 >= 0) {
          if (r1 === r2) {
            for (let i = r1; i >= 0; i--) setHand(RE_RANKS[i] + RE_RANKS[i], w);
            return;
          }
          const hi = Math.min(r1, r2);
          const lo = Math.max(r1, r2);
          for (let j = lo; j > hi; j--) {
            if (!suf || suf === 's') setHand(RE_RANKS[hi] + RE_RANKS[j] + 's', w);
            if (!suf || suf === 'o') setHand(RE_RANKS[hi] + RE_RANKS[j] + 'o', w);
          }
          return;
        }
      }
      // Dash range: QQ-77, A9s-A5s, 98s-65s
      if (expr.includes('-')) {
        const [a, b] = expr.split('-', 2).map((x) => x.trim());
        const a1 = rankIdx((a || '')[0] || '');
        const a2 = rankIdx((a || '')[1] || '');
        const b1 = rankIdx((b || '')[0] || '');
        const b2 = rankIdx((b || '')[1] || '');
        const suf = ((a || '')[2] || (b || '')[2] || '').toLowerCase();
        if (a1 >= 0 && a2 >= 0 && b1 >= 0 && b2 >= 0) {
          if (a1 === a2 && b1 === b2) {
            const loI = Math.min(a1, b1);
            const hiI = Math.max(a1, b1);
            for (let i = loI; i <= hiI; i++) setHand(RE_RANKS[i] + RE_RANKS[i], w);
            return;
          }
          if (a1 === b1) {
            const loI = Math.min(a2, b2);
            const hiI = Math.max(a2, b2);
            for (let j = loI; j <= hiI; j++) {
              if (j === a1) continue;
              const hi = RE_RANKS[Math.min(a1, j)];
              const lo = RE_RANKS[Math.max(a1, j)];
              if (!suf || suf === 's') setHand(hi + lo + 's', w);
              if (!suf || suf === 'o') setHand(hi + lo + 'o', w);
            }
            return;
          }
          if (a2 - a1 === b2 - b1) {
            const gap = a2 - a1;
            const loI = Math.min(a1, b1);
            const hiI = Math.max(a1, b1);
            for (let i = loI; i <= hiI; i++) {
              const j = i + gap;
              if (j >= 0 && j < 13 && i !== j) {
                const hi = RE_RANKS[Math.min(i, j)];
                const lo = RE_RANKS[Math.max(i, j)];
                if (!suf || suf === 's') setHand(hi + lo + 's', w);
                if (!suf || suf === 'o') setHand(hi + lo + 'o', w);
              }
            }
            return;
          }
        }
      }
      // Preserve specific suit combos (e.g. AsKh) safely
      extras.push(t);
    });
    return { weights, extras };
  }

  function serializeWeightsToPio(weights, extras) {
    const parts = [];
    for (let i = 0; i < 169; i++) {
      const w = weights[i];
      if (w > 0.005) {
        const name = RE_CELL_META[i].name;
        if (Math.abs(w - 1.0) < 0.005) {
          parts.push(name);
        } else {
          parts.push(`${name}:${Number(w.toFixed(2))}`);
        }
      }
    }
    (extras || []).forEach((x) => {
      if (x) parts.push(x);
    });
    return parts.join(',');
  }

  function calcWeightsStats(weights) {
    let combos = 0;
    for (let i = 0; i < 169; i++) {
      if (weights[i] > 0.005) combos += RE_CELL_META[i].combos * weights[i];
    }
    const pct = (combos / 1326.0) * 100.0;
    return { combos: Math.round(combos * 10) / 10, pct: Math.round(pct * 10) / 10 };
  }

  function weightsForTopPct(targetPct) {
    const out = new Float32Array(169);
    const goalCombos = (Math.max(0, Math.min(100, targetPct)) / 100.0) * 1326.0;
    let acc = 0;
    for (let k = 0; k < RE_ORDER_BY_STRENGTH.length; k++) {
      const idx = RE_ORDER_BY_STRENGTH[k];
      const c = RE_CELL_META[idx].combos;
      if (acc + c <= goalCombos + 0.01) {
        out[idx] = 1.0;
        acc += c;
      } else if (acc < goalCombos) {
        const frac = (goalCombos - acc) / c;
        const snapped = Math.round(frac * 4) / 4;
        if (snapped > 0) out[idx] = snapped;
        break;
      } else {
        break;
      }
    }
    return out;
  }

  // Inject modal DOM once
  const modalHtml = `
  <div class="gto-backdrop" id="gtoSolverModal" role="dialog" aria-modal="true" aria-label="浏览器本地 GTO 求解器">
    <div class="gto-modal">
      <div class="gto-head">
        <div>
          <h3 id="gtoTitle">⚡ 浏览器本地 GTO 求解器</h3>
          <div class="gto-head-sub" id="gtoSub">9-Max Cash · 5% 抽水 · 5 BB Cap (No-Flop-No-Drop) · Rust WASM 本地实时运算</div>
        </div>
        <div class="gto-head-actions">
          <button type="button" class="gto-close" id="gtoToggleSetupBtn">⚙️ 参数/范围</button>
          <button type="button" class="gto-close" id="gtoCloseBtn">✕ 关闭</button>
        </div>
      </div>

      <div class="gto-scroll">
        <div class="gto-notice-bar" id="gtoNotices"></div>

        <div class="gto-setup-card" id="gtoSetupCard">
          <div class="gto-setup-top">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <span style="font-size:12px;font-weight:800;color:#475569">起始街：</span>
              <div class="gto-street-tabs" id="gtoStreetTabs">
                <button type="button" class="gto-street-btn" data-street="flop">Flop 翻牌</button>
                <button type="button" class="gto-street-btn" data-street="turn">Turn 转牌</button>
                <button type="button" class="gto-street-btn" data-street="river">River 河牌</button>
              </div>
              <span id="gtoBoardPreview"></span>
            </div>
            <div class="gto-run-controls">
              <button type="button" class="gto-btn-run" id="gtoRunBtn">▶ 开始浏览器本地求解</button>
              <button type="button" class="gto-btn-stop" id="gtoStopBtn">⏹ 停止并计算 EV</button>
            </div>
          </div>

          <div class="gto-setup-fields">
            <div class="gto-params-row">
              <div class="gto-field">
                <label for="gtoPotInp">起始底池 Pot (BB)</label>
                <input type="number" step="0.5" min="1" id="gtoPotInp" />
              </div>
              <div class="gto-field">
                <label for="gtoStackInp">有效后手 Stack (BB)</label>
                <input type="number" step="1" min="1" id="gtoStackInp" />
              </div>
              <div class="gto-field">
                <label for="gtoRakeInp">抽水 Rake (%)</label>
                <input type="number" step="0.5" min="0" max="20" id="gtoRakeInp" value="5" />
              </div>
              <div class="gto-field">
                <label for="gtoCapInp">抽水封顶 Cap (BB)</label>
                <input type="number" step="0.5" min="0" max="50" id="gtoCapInp" value="5" />
              </div>
              <div class="gto-field">
                <label for="gtoPresetSel">下注树预设</label>
                <select id="gtoPresetSel">
                  ${isMobileDevice() ? '<option value="mobile_fast">📱 手机极速 Flop 树（低内存超快）</option>' : ''}
                  <option value="flop_lite" selected>轻量 Flop 树（电脑推荐）</option>
                  <option value="fast">均衡 Flop 树（中短 SPR）</option>
                  <option value="standard">标准树（Turn/River 推荐）</option>
                  <option value="deep">深筹多尺度（精细）</option>
                </select>
              </div>
              <div class="gto-field">
                <label for="gtoAccSel">目标收敛精度</label>
                <select id="gtoAccSel">
                  ${isMobileDevice() ? '<option value="1.5">极速 1.5% Pot（手机推荐）</option>' : ''}
                  <option value="1.0" selected>快速 1.0% Pot（Flop 推荐）</option>
                  <option value="0.5">均衡 0.5% Pot（Turn/River 推荐）</option>
                  <option value="0.2">高精度 0.2% Pot</option>
                </select>
              </div>
            </div>

            <div class="gto-ranges-grid">
              <div class="gto-range-card" id="gtoOopCard">
                <div class="gto-rc-top">
                  <span class="gto-rc-title" id="gtoOopLbl">OOP 范围</span>
                  <span class="gto-rc-stat" id="gtoOopMeta">0 combos (0%)</span>
                </div>
                <div class="gto-rc-meter"><div class="gto-rc-meter-fill" id="gtoOopMeter" style="width:0%"></div></div>
                <div class="gto-rc-tools">
                  <button type="button" class="gto-mini-btn primary gto-open-re-btn" data-side="0">🎨 选牌矩阵</button>
                  <select class="gto-preset-rng-sel" data-side="0" aria-label="OOP 预设范围">${presetOptionsHtml()}</select>
                  <button type="button" class="gto-mini-btn gto-nudge-rng" data-side="0" data-delta="-12" title="收紧 12%">收紧</button>
                  <button type="button" class="gto-mini-btn gto-nudge-rng" data-side="0" data-delta="12" title="放宽 12%">放宽</button>
                </div>
              </div>

              <div class="gto-range-card" id="gtoIpCard">
                <div class="gto-rc-top">
                  <span class="gto-rc-title" id="gtoIpLbl">IP 范围</span>
                  <span class="gto-rc-stat" id="gtoIpMeta">0 combos (0%)</span>
                </div>
                <div class="gto-rc-meter"><div class="gto-rc-meter-fill" id="gtoIpMeter" style="width:0%"></div></div>
                <div class="gto-rc-tools">
                  <button type="button" class="gto-mini-btn primary gto-open-re-btn" data-side="1">🎨 选牌矩阵</button>
                  <select class="gto-preset-rng-sel" data-side="1" aria-label="IP 预设范围">${presetOptionsHtml()}</select>
                  <button type="button" class="gto-mini-btn gto-nudge-rng" data-side="1" data-delta="-12" title="收紧 12%">收紧</button>
                  <button type="button" class="gto-mini-btn gto-nudge-rng" data-side="1" data-delta="12" title="放宽 12%">放宽</button>
                </div>
              </div>
            </div>

            <div class="gto-range-editor" id="gtoRangeEditor">
              <div class="gto-re-header">
                <div class="gto-re-side-tabs">
                  <button type="button" class="gto-re-side-btn active" data-side="0" id="gtoReTab0">OOP 范围</button>
                  <button type="button" class="gto-re-side-btn" data-side="1" id="gtoReTab1">IP 范围</button>
                </div>
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                  <span class="muted" style="font-size:11.5px;font-weight:600">点击或按住拖动涂抹选牌</span>
                  <button type="button" class="gto-mini-btn" id="gtoReCloseBtn">✓ 完成收起</button>
                </div>
              </div>

              <div class="gto-re-layout">
                <div class="gto-re-matrix" id="gtoReMatrix"></div>
                <div class="gto-re-controls">
                  <div>
                    <div class="gto-re-sec-lbl"><span>🖌️ 权重画笔（再次点击同权格即擦除）</span></div>
                    <div class="gto-brush-row" id="gtoReBrushes">
                      <button type="button" class="gto-brush-btn active" data-w="1"><span class="gto-brush-swatch" style="background:#0f766e"></span>100%</button>
                      <button type="button" class="gto-brush-btn" data-w="0.75"><span class="gto-brush-swatch" style="background:#2563eb"></span>75%</button>
                      <button type="button" class="gto-brush-btn" data-w="0.5"><span class="gto-brush-swatch" style="background:#0ea5e9"></span>50%</button>
                      <button type="button" class="gto-brush-btn" data-w="0.25"><span class="gto-brush-swatch" style="background:#6366f1"></span>25%</button>
                      <button type="button" class="gto-brush-btn" data-w="0"><span class="gto-brush-swatch" style="background:#cbd5e1"></span>0% 擦除</button>
                    </div>
                  </div>

                  <div class="gto-slider-wrap">
                    <div class="gto-re-sec-lbl">
                      <span>📏 按牌力强度快选范围宽度</span>
                      <span class="mono" style="color:#2563eb;font-weight:800" id="gtoReSliderVal">25.0%</span>
                    </div>
                    <input type="range" min="0" max="100" step="1" value="25" id="gtoReSlider" />
                  </div>

                  <div>
                    <div class="gto-re-sec-lbl"><span>⚡ 一键增减整类牌型（按当前画笔权重）</span></div>
                    <div class="gto-group-row" id="gtoReGroups">
                      <button type="button" class="gto-mini-btn" data-grp="pairs">全部对子 22+</button>
                      <button type="button" class="gto-mini-btn" data-grp="bigpairs">大对子 TT+</button>
                      <button type="button" class="gto-mini-btn" data-grp="suited_a">同花A A2s+</button>
                      <button type="button" class="gto-mini-btn" data-grp="broadway_s">同花大牌</button>
                      <button type="button" class="gto-mini-btn" data-grp="sc">同花连张</button>
                      <button type="button" class="gto-mini-btn" data-grp="broadway_o">非同花大牌</button>
                      <button type="button" class="gto-mini-btn" data-grp="hero" id="gtoReHeroBtn" style="display:none">★ 补入 Hero 底牌</button>
                    </div>
                  </div>

                  <div style="display:flex;gap:6px;flex-wrap:wrap">
                    <button type="button" class="gto-mini-btn" id="gtoReResetBtn">↺ 还原默认</button>
                    <button type="button" class="gto-mini-btn" id="gtoReAllBtn">全选 100%</button>
                    <button type="button" class="gto-mini-btn" id="gtoReClearBtn">清空 0%</button>
                  </div>
                </div>
              </div>
            </div>

            <details class="gto-pio-details" id="gtoPioDetails">
              <summary>📝 高级：查看 / 粘贴 Pio 文本格式（与上方矩阵实时双向同步）</summary>
              <div class="gto-pio-raw-grid">
                <div class="gto-range-col">
                  <label for="gtoOopRange">OOP Pio 范围文本</label>
                  <textarea id="gtoOopRange" spellcheck="false"></textarea>
                </div>
                <div class="gto-range-col">
                  <label for="gtoIpRange">IP Pio 范围文本</label>
                  <textarea id="gtoIpRange" spellcheck="false"></textarea>
                </div>
              </div>
            </details>
          </div>
        </div>

        <div class="gto-real-line" id="gtoRealLine" style="display:none"></div>
        <div class="gto-error-box" id="gtoErrorBox"></div>

        <div class="gto-progress-box" id="gtoProgressBox">
          <div class="gto-prog-top">
            <span id="gtoProgStatus">正在初始化 Rust WASM 求解引擎...</span>
            <span class="mono" id="gtoProgMetrics"></span>
          </div>
          <div class="gto-prog-track"><div class="gto-prog-bar" id="gtoProgBar"></div></div>
        </div>

        <div id="gtoResultArea" style="display:none">
          <div class="gto-exploit-bar" id="gtoExploitBar"></div>
          <div class="gto-nav-bar">
            <div class="gto-crumbs" id="gtoCrumbs"></div>
            <div class="gto-node-meta">
              <span id="gtoPotNow" class="mono" style="font-weight:800"></span>
              <button type="button" class="btn btn-sm" id="gtoBackBtn">← 上一步</button>
              <button type="button" class="btn btn-sm" id="gtoRootBtn">↺ 回到起点</button>
            </div>
          </div>

          <div class="gto-workspace">
            <div class="gto-col-left">
              <div class="gto-panel gto-hero-card" id="gtoHeroPanel" style="display:none"></div>
              <div class="gto-panel" id="gtoActionPanel"></div>
              <div class="gto-lock-studio" id="gtoLockStudio"></div>
              <div class="gto-panel" id="gtoBreakdownPanel" style="display:none"></div>
              <div class="gto-panel" id="gtoComboPanel">
                <div class="gto-panel-title">
                  <span id="gtoComboTitle">🔍 手牌组合明细（点击或悬停右侧 13×13 矩阵）</span>
                </div>
                <div id="gtoComboBody" class="muted" style="font-size:12px">点击右侧矩阵中任意有范围权重的格，可查看不同花色组合的精确频率、EV 与胜率。</div>
              </div>
            </div>

            <div class="gto-col-right">
              <div class="gto-matrix-wrap">
                <div class="gto-matrix-head">
                  <div style="font-size:13px;font-weight:800" id="gtoMatrixTitle">📊 13×13 范围策略矩阵</div>
                  <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                    <div class="gto-mode-tabs" id="gtoViewPlayerTabs" style="display:none">
                      <button type="button" class="gto-mode-btn" data-vp="0">OOP</button>
                      <button type="button" class="gto-mode-btn" data-vp="1">IP</button>
                    </div>
                    <div class="gto-mode-tabs" id="gtoMatrixModeTabs">
                      <button type="button" class="gto-mode-btn active" data-mode="strat">策略</button>
                      <button type="button" class="gto-mode-btn" data-mode="ev">EV</button>
                      <button type="button" class="gto-mode-btn" data-mode="eq">胜率</button>
                    </div>
                  </div>
                </div>
                <div class="gto-matrix" id="gtoMatrixGrid"></div>
                <div class="gto-legend" id="gtoMatrixLegend"></div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="gto-foot">
        <span id="gtoFootHw">⚡ 纯本地浏览器 CPU 求解（DCFR + 精确同构剪枝 · 5% 抽水 / 5BB Cap）· 不消耗云端额度</span>
        <span>
          开源引擎：<a href="https://github.com/b-inary/postflop-solver" target="_blank" rel="noopener">b-inary/postflop-solver</a>
          (AGPL-3.0) · <a href="wasm-solver/LICENSE.txt" target="_blank" rel="noopener">许可与源码说明</a>
        </span>
      </div>
    </div>
  </div>`;

  document.body.insertAdjacentHTML('beforeend', modalHtml);

  const modal = document.getElementById('gtoSolverModal');
  const titleEl = document.getElementById('gtoTitle');
  const subEl = document.getElementById('gtoSub');
  const noticesEl = document.getElementById('gtoNotices');
  const setupCard = document.getElementById('gtoSetupCard');
  const boardPreviewEl = document.getElementById('gtoBoardPreview');
  const potInp = document.getElementById('gtoPotInp');
  const stackInp = document.getElementById('gtoStackInp');
  const rakeInp = document.getElementById('gtoRakeInp');
  const capInp = document.getElementById('gtoCapInp');
  const presetSel = document.getElementById('gtoPresetSel');
  const accSel = document.getElementById('gtoAccSel');
  const oopLbl = document.getElementById('gtoOopLbl');
  const oopMeta = document.getElementById('gtoOopMeta');
  const oopMeter = document.getElementById('gtoOopMeter');
  const oopCard = document.getElementById('gtoOopCard');
  const oopRangeEl = document.getElementById('gtoOopRange');
  const ipLbl = document.getElementById('gtoIpLbl');
  const ipMeta = document.getElementById('gtoIpMeta');
  const ipMeter = document.getElementById('gtoIpMeter');
  const ipCard = document.getElementById('gtoIpCard');
  const ipRangeEl = document.getElementById('gtoIpRange');
  const rangeEditorEl = document.getElementById('gtoRangeEditor');
  const reMatrixEl = document.getElementById('gtoReMatrix');
  const reTab0 = document.getElementById('gtoReTab0');
  const reTab1 = document.getElementById('gtoReTab1');
  const reSlider = document.getElementById('gtoReSlider');
  const reSliderVal = document.getElementById('gtoReSliderVal');
  const reHeroBtn = document.getElementById('gtoReHeroBtn');
  const runBtn = document.getElementById('gtoRunBtn');
  const stopBtn = document.getElementById('gtoStopBtn');
  const realLineEl = document.getElementById('gtoRealLine');
  const errorBox = document.getElementById('gtoErrorBox');
  const progBox = document.getElementById('gtoProgressBox');
  const progStatus = document.getElementById('gtoProgStatus');
  const progMetrics = document.getElementById('gtoProgMetrics');
  const progBar = document.getElementById('gtoProgBar');
  const resultArea = document.getElementById('gtoResultArea');
  const exploitBar = document.getElementById('gtoExploitBar');
  const crumbsEl = document.getElementById('gtoCrumbs');
  const potNowEl = document.getElementById('gtoPotNow');
  const heroPanel = document.getElementById('gtoHeroPanel');
  const actionPanel = document.getElementById('gtoActionPanel');
  const lockStudio = document.getElementById('gtoLockStudio');
  const breakdownPanel = document.getElementById('gtoBreakdownPanel');
  const comboTitle = document.getElementById('gtoComboTitle');
  const comboBody = document.getElementById('gtoComboBody');
  const matrixTitle = document.getElementById('gtoMatrixTitle');
  const matrixGrid = document.getElementById('gtoMatrixGrid');
  const matrixLegend = document.getElementById('gtoMatrixLegend');
  const viewPlayerTabs = document.getElementById('gtoViewPlayerTabs');
  const footHwEl = document.getElementById('gtoFootHw');

  function formatAccelTag(threads, simd) {
    const t = Number(threads || 1);
    if (t >= 2) return `多核 ${t} 线程${simd ? ' + SIMD' : ''}`;
    if (simd) return '单核 SIMD';
    return '标量模式';
  }

  function refreshFooterHw(threads, simd) {
    if (!footHwEl) return;
    if (threads != null) {
      const icon = threads >= 2 ? '🚀' : '⚡';
      footHwEl.textContent = `${icon} 纯本地浏览器 CPU 求解（${formatAccelTag(threads, simd)} · DCFR · 5% 抽水 / 5BB Cap）· 不消耗云端额度`;
      return;
    }
    const hw = Number(navigator.hardwareConcurrency || 1);
    const mtReady = window.crossOriginIsolated === true && typeof SharedArrayBuffer !== 'undefined' && hw >= 2;
    const cap = Math.min(isMobileDevice() ? 4 : 12, hw);
    footHwEl.textContent = mtReady
      ? `🚀 多核并行就绪（最多 ${cap} 线程 + SIMD · DCFR · 5% 抽水 / 5BB Cap）· 不消耗云端额度`
      : `⚡ 纯本地浏览器 CPU 求解（单核 SIMD 回退 · DCFR · 5% 抽水 / 5BB Cap）· 不消耗云端额度`;
  }
  refreshFooterHw(null, true);

  let worker = null;
  let currentSpec = null;
  let selectedStreet = 'flop';
  let currentState = null;
  let matrixMode = 'strat';
  let viewPlayerOverride = -1;
  let pinnedCellHand = null;
  let isSolving = false;

  // Hand Category Breakdown state
  let breakdownTab = 'made'; // 'made' | 'draw'
  let currentBreakdown = null;
  let pinnedCategoryKey = null;
  let hoveredCategoryKey = null;

  // Node Locking studio state
  let lockPreview = null;
  let lockPresetActive = 'existing_or_gto';
  let lockLabelPending = '自定义锁定';
  let lockSmartEquity = true;
  let lockPaintActionIdx = 0; // -1 means unlock hand (-1.0)
  let lockSliderTargets = [];
  let lockSliderTimer = null;

  // Interactive visual range editor state
  const rangeState = [
    { weights: new Float32Array(169), extras: [] },
    { weights: new Float32Array(169), extras: [] },
  ];
  let editorSide = 0; // 0 = OOP, 1 = IP
  let brushWeight = 1.0;
  let isPaintingRange = false;
  let dragPaintWeight = 1.0;

  function setSideFromPio(side, pioStr, syncTextarea) {
    const parsed = parsePioToWeights(pioStr);
    rangeState[side].weights = parsed.weights;
    rangeState[side].extras = parsed.extras;
    if (syncTextarea !== false) {
      const ta = side === 0 ? oopRangeEl : ipRangeEl;
      ta.value = pioStr;
    }
    updateRangeSummaryUI();
    if (rangeEditorEl.classList.contains('open') && editorSide === side) {
      renderRangeEditorMatrix();
    }
  }

  function syncSideToTextarea(side) {
    const ta = side === 0 ? oopRangeEl : ipRangeEl;
    ta.value = serializeWeightsToPio(rangeState[side].weights, rangeState[side].extras);
    updateRangeSummaryUI();
  }

  function updateRangeSummaryUI() {
    const s0 = calcWeightsStats(rangeState[0].weights);
    const s1 = calcWeightsStats(rangeState[1].weights);
    oopMeta.textContent = `${s0.combos} combos (${s0.pct}%)`;
    oopMeter.style.width = `${Math.min(100, s0.pct)}%`;
    ipMeta.textContent = `${s1.combos} combos (${s1.pct}%)`;
    ipMeter.style.width = `${Math.min(100, s1.pct)}%`;

    const p0 = currentSpec ? currentSpec.oop.pos : 'OOP';
    const p1 = currentSpec ? currentSpec.ip.pos : 'IP';
    reTab0.textContent = `OOP · ${p0} (${s0.pct}%)`;
    reTab1.textContent = `IP · ${p1} (${s1.pct}%)`;

    const curStats = editorSide === 0 ? s0 : s1;
    reSlider.value = String(Math.round(curStats.pct));
    reSliderVal.textContent = `${curStats.pct.toFixed(1)}% (${curStats.combos} 组合)`;

    const isOpen = rangeEditorEl.classList.contains('open');
    oopCard.classList.toggle('editing', isOpen && editorSide === 0);
    ipCard.classList.toggle('editing', isOpen && editorSide === 1);
  }

  function weightFillBg(w, side) {
    if (w <= 0.005) return '#f1f5f9';
    const col = side === 0 ? '#0f766e' : '#2563eb';
    const pct = Math.round(w * 100);
    if (pct >= 99) return col;
    return `linear-gradient(to top, ${col} ${pct}%, #e2e8f0 ${pct}%)`;
  }

  function renderRangeEditorMatrix() {
    const weights = rangeState[editorSide].weights;
    const heroCls =
      currentSpec && currentSpec.hero_player === editorSide && currentSpec.hero_cards
        ? handClassFromCombo(currentSpec.hero_cards)
        : '';

    if (heroCls) {
      reHeroBtn.style.display = 'inline-block';
      reHeroBtn.textContent = `★ 补入 Hero (${heroCls})`;
    } else {
      reHeroBtn.style.display = 'none';
    }

    reTab0.classList.toggle('active', editorSide === 0);
    reTab1.classList.toggle('active', editorSide === 1);

    let html = '';
    for (let i = 0; i < 169; i++) {
      const m = RE_CELL_META[i];
      const w = weights[i];
      const inR = w > 0.005;
      const isHero = heroCls && m.name === heroCls;
      const wTxt = inR && w < 0.99 ? `${Math.round(w * 100)}%` : '';
      html += `<div class="gto-re-cell ${inR ? 'in-range' : ''} ${m.isPair ? 'pair' : ''} ${isHero ? 'hero-mark' : ''}" data-ri="${i}" style="background:${weightFillBg(w, editorSide)}" title="${m.name}: ${Math.round(w * 100)}%">
        <span>${m.name}</span>
        ${wTxt ? `<span class="gto-re-w">${wTxt}</span>` : ''}
      </div>`;
    }
    reMatrixEl.innerHTML = html;
    updateRangeSummaryUI();
  }

  function paintCellIndex(idx, targetW) {
    if (idx < 0 || idx >= 169) return;
    const weights = rangeState[editorSide].weights;
    if (Math.abs(weights[idx] - targetW) < 0.005) return;
    weights[idx] = targetW;
    const cellEl = reMatrixEl.children[idx];
    if (cellEl) {
      const m = RE_CELL_META[idx];
      const inR = targetW > 0.005;
      cellEl.classList.toggle('in-range', inR);
      cellEl.style.background = weightFillBg(targetW, editorSide);
      cellEl.title = `${m.name}: ${Math.round(targetW * 100)}%`;
      const wTxt = inR && targetW < 0.99 ? `${Math.round(targetW * 100)}%` : '';
      cellEl.innerHTML = `<span>${m.name}</span>${wTxt ? `<span class="gto-re-w">${wTxt}</span>` : ''}`;
    }
    syncSideToTextarea(editorSide);
  }

  function openRangeEditor(side) {
    if (rangeEditorEl.classList.contains('open') && editorSide === side) {
      rangeEditorEl.classList.remove('open');
      updateRangeSummaryUI();
      return;
    }
    editorSide = side;
    rangeEditorEl.classList.add('open');
    renderRangeEditorMatrix();
  }

  function applyGroupToggle(groupKey) {
    const weights = rangeState[editorSide].weights;
    const indices = [];
    for (let i = 0; i < 169; i++) {
      const m = RE_CELL_META[i];
      if (groupKey === 'pairs' && m.isPair) indices.push(i);
      else if (groupKey === 'bigpairs' && m.isPair && m.r <= 4) indices.push(i); // TT+
      else if (groupKey === 'suited_a' && m.isSuited && m.r === 0) indices.push(i); // A2s+
      else if (groupKey === 'broadway_s' && m.isSuited && m.r <= 4 && m.c <= 4) indices.push(i);
      else if (groupKey === 'broadway_o' && !m.isSuited && !m.isPair && m.r <= 4 && m.c <= 4) indices.push(i);
      else if (groupKey === 'sc' && m.isSuited && m.c - m.r === 1 && m.r >= 3 && m.r <= 9) indices.push(i); // JTs..54s
    }
    if (groupKey === 'hero') {
      const hc = currentSpec && currentSpec.hero_cards ? handClassFromCombo(currentSpec.hero_cards) : '';
      const hIdx = RE_HAND_TO_IDX[hc.toUpperCase()];
      if (hIdx != null) {
        weights[hIdx] = 1.0;
        syncSideToTextarea(editorSide);
        renderRangeEditorMatrix();
      }
      return;
    }
    if (!indices.length) return;
    // If all already >= brushWeight (and brush > 0), toggle them off to 0; otherwise paint brushWeight
    const allAlready = brushWeight > 0 && indices.every((i) => Math.abs(weights[i] - brushWeight) < 0.02);
    const target = allAlready ? 0 : brushWeight;
    indices.forEach((i) => {
      weights[i] = target;
    });
    syncSideToTextarea(editorSide);
    renderRangeEditorMatrix();
  }

  function ensureWorker() {
    if (worker) return worker;
    worker = new Worker('wasm-solver/solver_worker.js?v=12', { type: 'module' });
    worker.onmessage = (e) => handleWorkerMsg(e.data || {});
    worker.onerror = (err) => {
      isSolving = false;
      updateRunButtons();
      showError('Web Worker / WASM 加载失败：' + (err.message || '请确认网络可访问 wasm-solver/poker_wasm_solver_bg.wasm'));
    };
    return worker;
  }

  function showError(msg) {
    if (!msg) {
      errorBox.classList.remove('visible');
      errorBox.textContent = '';
      return;
    }
    errorBox.textContent = '⚠️ ' + msg;
    errorBox.classList.add('visible');
  }

  function updateRunButtons() {
    runBtn.disabled = isSolving;
    runBtn.textContent = isSolving ? '⏳ 本地求解运算中...' : '▶ 开始浏览器本地求解';
    stopBtn.classList.toggle('visible', isSolving);
  }

  function applyStreetDefaults(street) {
    if (!currentSpec) return;
    selectedStreet = street;
    const stInfo = (currentSpec.streets || {})[street] || {};
    document.querySelectorAll('#gtoStreetTabs .gto-street-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.street === street);
    });

    const boardCards = stInfo.board || [];
    boardPreviewEl.innerHTML = renderCardsRow(boardCards);
    potInp.value = stInfo.pot_bb != null ? stInfo.pot_bb : 6.0;
    stackInp.value = stInfo.stack_bb != null ? stInfo.stack_bb : 95.0;

    // Auto-select best preset for speed vs richness (mobile uses low-RAM ultra-fast Flop preset)
    const mobile = isMobileDevice();
    if (street === 'flop') {
      presetSel.value = mobile ? 'mobile_fast' : 'flop_lite';
      accSel.value = mobile ? '1.5' : '1.0';
    } else {
      presetSel.value = 'standard';
      accSel.value = mobile ? '1.0' : '0.5';
    }
  }

  function openSolver(key) {
    const spec = SOLVER_STORE[String(key)];
    if (!spec) return;
    if (isSolving && worker) {
      worker.postMessage({ type: 'stop' });
      isSolving = false;
      updateRunButtons();
    }

    currentSpec = spec;
    currentState = null;
    currentBreakdown = null;
    pinnedCellHand = null;
    pinnedCategoryKey = null;
    hoveredCategoryKey = null;
    breakdownTab = 'made';
    viewPlayerOverride = -1;
    showError('');
    progBox.classList.remove('visible');
    resultArea.style.display = 'none';
    breakdownPanel.style.display = 'none';
    exploitBar.classList.remove('visible');
    lockStudio.classList.remove('open');
    lockPreview = null;
    setupCard.classList.remove('collapsed');

    titleEl.innerHTML = `⚡ 浏览器本地 GTO 求解 · Hand #${esc(spec.hid)} <span class="badge" style="background:rgba(255,255,255,.16);color:#fff">${esc(spec.stakes)}</span>`;
    subEl.innerHTML =
      `<span>9-Max Cash · 抽水 ${spec.rake_pct}% / Cap ${spec.rake_cap_bb} BB (No-Flop-No-Drop)</span>` +
      `<span>· ${esc(spec.pot_type || '')}</span>` +
      `<span>· OOP ${esc(spec.oop.label)} vs IP ${esc(spec.ip.label)}</span>`;

    // Notices
    const nParts = [];
    if (isMobileDevice()) {
      const mtMobile = window.crossOriginIsolated === true && typeof SharedArrayBuffer !== 'undefined';
      nParts.push(
        `<div class="gto-pill-info">📱 已自动启用手机极速模式（${mtMobile ? '多核并行 + WASM SIMD 加速' : 'WASM SIMD 向量加速'} + ≤110MB 低内存树）；若要 1 秒内秒解后街，直接点上方「Turn 转牌」或「River 河牌」。</div>`
      );
    }
    if (spec.is_multiway) {
      nParts.push(
        `<div class="gto-pill-warn">⚠️ 原局为 ${spec.n_flop_players} 人底池；浏览器求解器为 2 人精准博弈，已自动提取 Hero 与主对抗对手 (${esc(spec.oop.pos)} vs ${esc(spec.ip.pos)}) 近似求解。</div>`
      );
    }
    if (spec.hero_injected) {
      nParts.push(
        `<div class="gto-pill-info">✨ Hero 底牌 ${esc(spec.hero_cards)} 不在标准 9-Max GTO 默认范围中，已自动补入对应范围以便精确计算其 GTO 频率与 EV。</div>`
      );
    }
    if (!spec.can_solve) {
      nParts.push(
        `<div class="gto-pill-warn">⚠️ 该手牌在翻前已结束（无公共牌），仅支持翻后（Flop/Turn/River）求解。</div>`
      );
    }
    noticesEl.innerHTML = nParts.join('');

    // Enable/disable street buttons
    const streets = spec.streets || {};
    document.querySelectorAll('#gtoStreetTabs .gto-street-btn').forEach((b) => {
      const st = b.dataset.street;
      b.disabled = !(streets[st] && streets[st].available);
    });

    // Pick best initial street: Turn if available (instant <0.5s!) else River else Flop
    // Wait: if Flop exists, default to Flop when user wants Flop-start, OR if Turn exists let's default to Flop with 1-click Turn/River switch!
    const defaultSt = streets.flop && streets.flop.available
      ? 'flop'
      : streets.turn && streets.turn.available
      ? 'turn'
      : 'river';
    applyStreetDefaults(defaultSt);

    rakeInp.value = spec.rake_pct != null ? spec.rake_pct : 5;
    capInp.value = spec.rake_cap_bb != null ? spec.rake_cap_bb : 5;

    oopLbl.textContent = `OOP · ${spec.oop.label}${spec.hero_player === 0 ? ' ★Hero' : ''} (${spec.oop.role_label})`;
    ipLbl.textContent = `IP · ${spec.ip.label}${spec.hero_player === 1 ? ' ★Hero' : ''} (${spec.ip.role_label})`;

    rangeEditorEl.classList.remove('open');
    document.querySelectorAll('.gto-preset-rng-sel').forEach((sel) => {
      sel.value = '';
    });
    setSideFromPio(0, spec.oop.pio_range || '', true);
    setSideFromPio(1, spec.ip.pio_range || '', true);

    const realHtml = renderRealLineHtml(spec);
    if (realHtml) {
      realLineEl.style.display = 'block';
      realLineEl.innerHTML = realHtml;
    } else {
      realLineEl.style.display = 'none';
    }

    runBtn.disabled = !spec.can_solve;
    modal.classList.add('open');
  }

  function startSolve() {
    if (!currentSpec || !currentSpec.can_solve) return;
    showError('');

    const streets = currentSpec.streets || {};
    const flopCards = (streets.flop && streets.flop.board) || [];
    const turnCards = (streets.turn && streets.turn.board) || [];
    const riverCards = (streets.river && streets.river.board) || [];

    if (flopCards.length < 3) {
      showError('缺少有效翻牌公共牌，无法构建翻后求解树');
      return;
    }

    const potBB = Math.max(1, Number(potInp.value) || 6);
    const stackBB = Math.max(0.5, Number(stackInp.value) || 95);
    const rakePct = Math.max(0, Math.min(50, Number(rakeInp.value) || 0));
    const capBB = Math.max(0, Number(capInp.value) || 0);
    const preset = TREE_PRESETS[presetSel.value] || TREE_PRESETS.flop_lite;
    const targetExplPct = Number(accSel.value) || 0.5;

    // Scale everything to 0.1 BB integer units (1 BB = 10 units) for safe i32 precision
    const config = {
      street: selectedStreet,
      flop: flopCards.slice(0, 3).join(''),
      turn: selectedStreet === 'turn' || selectedStreet === 'river' ? (turnCards[3] || '') : '',
      river: selectedStreet === 'river' ? (riverCards[4] || '') : '',
      oop_range: oopRangeEl.value.trim(),
      ip_range: ipRangeEl.value.trim(),
      starting_pot: Math.max(2, Math.round(potBB * 10)),
      effective_stack: Math.max(1, Math.round(stackBB * 10)),
      rake_rate: rakePct / 100.0,
      rake_cap: capBB * 10.0,
      flop_bet_oop: preset.flop_bet_oop,
      flop_raise_oop: preset.flop_raise_oop,
      flop_bet_ip: preset.flop_bet_ip,
      flop_raise_ip: preset.flop_raise_ip,
      turn_bet_oop: preset.turn_bet_oop,
      turn_raise_oop: preset.turn_raise_oop,
      turn_bet_ip: preset.turn_bet_ip,
      turn_raise_ip: preset.turn_raise_ip,
      river_bet_oop: preset.river_bet_oop,
      river_raise_oop: preset.river_raise_oop,
      river_bet_ip: preset.river_bet_ip,
      river_raise_ip: preset.river_raise_ip,
      disable_turn_donk: !!preset.disable_turn_donk,
      disable_river_donk: !!preset.disable_river_donk,
      max_flop_raises: preset.max_flop_raises || 0,
      auto_fit: preset.auto_fit !== false,
      max_mem_mb: preset.max_mem_mb || (isMobileDevice() ? 110 : 240),
      add_allin_threshold: preset.add_allin_threshold,
      force_allin_threshold: preset.force_allin_threshold,
      merging_threshold: preset.merging_threshold,
    };

    const mobile = isMobileDevice();
    const maxIters =
      selectedStreet === 'flop'
        ? presetSel.value === 'mobile_fast' || mobile
          ? 56
          : 96
        : selectedStreet === 'turn'
        ? 140
        : 180;

    isSolving = true;
    pinnedCellHand = null;
    pinnedCategoryKey = null;
    hoveredCategoryKey = null;
    viewPlayerOverride = -1;
    updateRunButtons();
    progBox.classList.add('visible');
    progStatus.textContent = '⏳ 正在构建下注树与分配 WASM 内存...';
    progMetrics.textContent = '';
    progBar.style.width = '6%';

    const w = ensureWorker();
    w.postMessage({
      type: 'solve',
      config,
      heroCards: currentSpec.hero_cards || '',
      heroPlayer: currentSpec.hero_player,
      targetExplPct,
      maxIters,
      isMobile: mobile,
    });
  }

  function handleWorkerMsg(msg) {
    if (msg.type === 'inited') {
      const info = msg.info || {};
      const modeTxt = info.compressed ? '16-bit 压缩' : '32-bit 浮点';
      const threads = Number(info.threads || 1);
      const accelTag = `${threads >= 2 ? '🚀 ' : info.simd ? '⚡ ' : ''}${formatAccelTag(threads, info.simd)} · `;
      const autoTag = info.auto_adjusted && info.applied_profile ? ` · ${info.applied_profile}` : '';
      refreshFooterHw(threads, info.simd);
      progStatus.textContent = `${accelTag}DCFR 求解中（OOP ${info.oop_combos} vs IP ${info.ip_combos} · ${info.memory_mb} MB ${modeTxt}${autoTag}）`;
      progMetrics.textContent = '启动迭代中...';
      progBar.style.width = '12%';
      setupCard.classList.add('collapsed');
      resultArea.style.display = 'block';
      return;
    }

    if (msg.type === 'progress') {
      const iter = msg.iteration || 0;
      const maxI = msg.maxIters || 96;
      const sec = ((msg.elapsedMs || 0) / 1000).toFixed(1);
      const pct = Math.min(96, Math.max(12, Math.round((iter / maxI) * 100)));
      progBar.style.width = pct + '%';
      const explTxt =
        typeof msg.exploitability_pct === 'number'
          ? `误差 ${msg.exploitability_pct.toFixed(2)}% Pot · `
          : '';
      progMetrics.textContent = `Iter ${iter}/${maxI} · ${explTxt}${sec}s`;
      return;
    }

    if (msg.type === 'lock_preview') {
      lockPreview = msg.preview;
      if (lockPreview && Array.isArray(lockPreview.agg_freqs)) {
        lockSliderTargets = lockPreview.agg_freqs.slice();
      }
      renderLockStudio();
      return;
    }

    if (msg.type === 'lock_resolving') {
      const info = msg.info || {};
      const threads = Number(msg.threads || 1);
      const accelTag = `${threads >= 2 ? '🚀 ' : msg.simd ? '⚡ ' : ''}${formatAccelTag(threads, msg.simd)} · `;
      isSolving = true;
      updateRunButtons();
      lockStudio.classList.remove('open');
      progBox.classList.add('visible');
      progBar.style.width = '12%';
      progStatus.textContent = info.has_locks
        ? `🔒 ${accelTag}正在基于节点锁定重算最大剥削策略（已锁 ${(info.locks || []).length} 节点）...`
        : `🔓 ${accelTag}正在还原无锁定纯 GTO 均衡解...`;
      progMetrics.textContent = '重算迭代中...';
      return;
    }

    if (msg.type === 'done') {
      isSolving = false;
      updateRunButtons();
      const sec = ((msg.elapsedMs || 0) / 1000).toFixed(2);
      const expl = Number(msg.exploitability_pct || 0);
      const threads = Number(msg.threads || 1);
      const accelParen = `（${formatAccelTag(threads, msg.simd)}）`;
      refreshFooterHw(threads, msg.simd);
      progBar.style.width = '100%';
      if (msg.hasLocks) {
        progStatus.textContent = msg.stoppedByUser
          ? `🔒 剥削重解已停止并封存 EV${accelParen}`
          : `🔒 剥削策略重算完成${accelParen}（对比上方 GTO 基准 EV 增益，可自由点树核验）`;
        progMetrics.textContent = `Iter ${msg.iteration} · 剥削方残差 ${expl.toFixed(2)}% Pot · 用时 ${sec}s`;
      } else {
        progStatus.textContent = msg.stoppedByUser
          ? `✅ 已停止并完成 EV 封存${accelParen}（可点击下方动作与发牌推演）`
          : `✅ 本地 GTO 求解完成${accelParen}（已封存全树精确 EV 与策略）`;
        progMetrics.textContent = `Iter ${msg.iteration} · 最终误差 ${expl.toFixed(2)}% Pot · 用时 ${sec}s`;
      }
      return;
    }

    if (msg.type === 'node') {
      currentState = msg.state;
      renderNodeState(currentState);
      return;
    }

    if (msg.type === 'error') {
      isSolving = false;
      updateRunButtons();
      progBox.classList.remove('visible');
      setupCard.classList.remove('collapsed');
      let errMsg = msg.message || '求解失败';
      if (errMsg.includes('超出浏览器单页安全上限')) {
        errMsg += '（建议：选择「轻量 Flop 树」，或直接切换到上方 Turn / River 街 1 秒出解）';
      }
      showError(errMsg);
    }
  }

  function renderNodeState(st) {
    if (!st || !currentSpec) return;
    const bb = Number(currentSpec.bb || 0);
    const oopName = `OOP (${currentSpec.oop.pos})`;
    const ipName = `IP (${currentSpec.ip.pos})`;

    // Breadcrumbs
    const crumbParts = [`<span class="gto-crumb root">起点 ${selectedStreet.toUpperCase()}</span>`];
    (st.breadcrumbs || []).forEach((b) => {
      crumbParts.push(`<span class="muted">›</span><span class="gto-crumb">${esc(b)}</span>`);
    });
    crumbsEl.innerHTML = crumbParts.join('');

    // Exploit mode banner (shown whenever >= 1 node lock is active)
    renderExploitBar(st, oopName, ipName);
    // Close lock studio when navigating away from the previewed node
    lockStudio.classList.remove('open');

    const curPotBB = (st.current_pot / 10.0).toFixed(1);
    const remStackBB = ((st.effective_stack - Math.max(st.total_bet_oop, st.total_bet_ip)) / 10.0).toFixed(1);
    potNowEl.innerHTML = `${renderCardsRow(st.board)} · 底池 ${curPotBB} BB · 后手 ${remStackBB} BB`;

    // Hero Strategy Card
    renderHeroPanel(st, bb, oopName, ipName);

    // Actions or Chance Card Picker or Terminal
    renderActionPanel(st, bb, oopName, ipName);

    // Hand Category Breakdown (Made Hands + Draws)
    currentBreakdown = computeCategoryBreakdown(st);
    if (currentBreakdown && !currentBreakdown.hasDraws && breakdownTab === 'draw') {
      breakdownTab = 'made';
    }
    hoveredCategoryKey = null;
    const activeCatList = getActiveBreakdownList();
    if (pinnedCategoryKey && !activeCatList.some((x) => x.key === pinnedCategoryKey)) {
      pinnedCategoryKey = null;
    }
    renderBreakdownPanel(st, bb, oopName, ipName);

    // Matrix View (applies pinned category filter if active)
    renderMatrix(st, bb, oopName, ipName);

    // Update combo panel for pinned category or pinned matrix cell
    if (pinnedCategoryKey) {
      const cat = activeCatList.find((x) => x.key === pinnedCategoryKey);
      if (cat) {
        renderCategoryComboPanel(cat, st);
      } else {
        pinnedCategoryKey = null;
        resetComboPanel(st);
      }
    } else if (pinnedCellHand) {
      const found = (st.matrix || []).find((c) => c.hand === pinnedCellHand && c.weight > 0);
      if (found) {
        renderComboPanel(found, st, bb);
      } else {
        pinnedCellHand = null;
        resetComboPanel(st);
      }
    } else {
      resetComboPanel(st);
    }
  }

  function getActiveBreakdownList() {
    if (!currentBreakdown) return [];
    return breakdownTab === 'draw' && currentBreakdown.hasDraws
      ? currentBreakdown.draw
      : currentBreakdown.made;
  }

  function findBreakdownItem(key) {
    if (!key) return null;
    return getActiveBreakdownList().find((x) => x.key === key) || null;
  }

  function applyMatrixCategoryHighlight() {
    const activeKey = hoveredCategoryKey || pinnedCategoryKey;
    const item = findBreakdownItem(activeKey);
    const cells = matrixGrid.querySelectorAll('.gto-cell');
    cells.forEach((el) => {
      el.classList.remove('cat-dim', 'cat-match');
      const oldBadge = el.querySelector('.gto-cell-part');
      if (oldBadge) oldBadge.remove();
      if (!item || el.classList.contains('empty')) return;
      const ci = Number(el.dataset.ci);
      const matched = item.cellMatchCount[ci] || 0;
      const tot = item.cellTotalCount[ci] || 0;
      if (matched > 0) {
        el.classList.add('cat-match');
        if (tot > 1 && matched < tot) {
          el.insertAdjacentHTML('beforeend', `<span class="gto-cell-part">${matched}/${tot}</span>`);
        }
      } else {
        el.classList.add('cat-dim');
      }
    });
  }

  function renderBreakdownPanel(st, bb, oopName, ipName) {
    if (!currentBreakdown || currentBreakdown.totalCombos <= 1e-6) {
      breakdownPanel.style.display = 'none';
      return;
    }
    breakdownPanel.style.display = 'block';
    const mpName = st.matrix_player === 0 ? oopName : ipName;
    const bd = currentBreakdown;
    const list = getActiveBreakdownList();
    const actions = st.actions || [];

    const fmtStratBar = (freqs) => {
      if (bd.hasStrat && actions.length) {
        const segs = actions
          .map((a, i) => {
            const pct = (freqs[i] || 0) * 100;
            const col = actionColor(a, i, actions);
            const txt = pct >= 14 ? `${Math.round(pct)}%` : '';
            return `<div class="gto-bd-seg" style="width:${pct.toFixed(1)}%;background:${col}" title="${esc(a.label)} ${pct.toFixed(1)}%">${txt}</div>`;
          })
          .join('');
        return `<div class="gto-bd-bar">${segs}</div>`;
      }
      return '';
    };

    const fmtRowTooltip = (item) => {
      const base = `${item.label} · ${item.combosCount.toFixed(1)} 组合 (${item.pct.toFixed(1)}%) · 均胜率 ${(item.eq * 100).toFixed(1)}%` +
        (item.ev != null ? ` · EV ${fmtBB(item.ev)} BB` : '');
      if (!bd.hasStrat || !actions.length) return base;
      const acts = actions
        .map((a, i) => `${a.label} ${((item.freqs[i] || 0) * 100).toFixed(1)}%`)
        .join(' / ');
      return `${base}\n${acts}`;
    };

    const rowsHtml = list
      .map((item) => {
        const isActive = pinnedCategoryKey === item.key;
        const heroBadge = item.hasHero ? '<span class="gto-cat-hero">★Hero</span>' : '';
        const barHtml = bd.hasStrat
          ? fmtStratBar(item.freqs)
          : `<div class="gto-bd-eqbar"><div class="gto-bd-eqfill" style="width:${Math.round(item.eq * 100)}%;background:hsl(${Math.round(item.eq * 145)},65%,40%)"></div></div>`;
        const evTxt = item.ev != null ? ` <span class="ev-val">${fmtBB(item.ev)}</span>` : '';
        return `<div class="gto-bd-row ${isActive ? 'active' : ''}" data-cat="${esc(item.key)}" title="${esc(fmtRowTooltip(item))}">
          <div class="gto-bd-name">
            <span class="gto-bd-tier-dot" style="background:${item.color}"></span>
            <span>${esc(item.label)}</span>${heroBadge}
          </div>
          <div class="gto-bd-share">${item.combosCount.toFixed(1)} <span class="pct">${item.pct.toFixed(1)}%</span></div>
          <div>${barHtml}</div>
          <div class="gto-bd-stat">${(item.eq * 100).toFixed(0)}%${evTxt}</div>
        </div>`;
      })
      .join('');

    const totBarHtml = bd.hasStrat
      ? fmtStratBar(bd.totalFreqs)
      : `<div class="gto-bd-eqbar"><div class="gto-bd-eqfill" style="width:${Math.round(bd.totalEq * 100)}%;background:#0f766e"></div></div>`;
    const totEvTxt = bd.totalEv != null ? ` <span class="ev-val">${fmtBB(bd.totalEv)}</span>` : '';

    const tabBtns = bd.hasDraws
      ? `<div class="gto-mode-tabs" id="gtoBdTabs">
          <button type="button" class="gto-mode-btn ${breakdownTab === 'made' ? 'active' : ''}" data-bdt="made">成牌强度</button>
          <button type="button" class="gto-mode-btn ${breakdownTab === 'draw' ? 'active' : ''}" data-bdt="draw">听牌结构</button>
        </div>`
      : '<span class="muted" style="font-size:11px;font-weight:700">河牌成牌分布</span>';

    const clearBtn = pinnedCategoryKey
      ? `<button type="button" class="gto-mini-btn" id="gtoBdClearBtn">✕ 清除高亮</button>`
      : '';

    breakdownPanel.innerHTML = `
      <div class="gto-bd-head">
        <div style="font-size:13px;font-weight:800;color:#0f172a">📊 牌力分类拆解 · ${esc(mpName)}</div>
        <div class="gto-bd-controls">
          ${clearBtn}
          ${tabBtns}
        </div>
      </div>
      <div class="gto-bd-hint">
        <span>悬停任意牌力可在右侧 13×13 矩阵高亮对应手牌，点击锁定并在下方查看精确组合</span>
        <span>单位：组合数 · 占比% · ${bd.totalEv != null ? '胜率 / EV(BB)' : '胜率'}</span>
      </div>
      <div class="gto-bd-table">
        <div class="gto-bd-hdr">
          <div>牌力类别</div>
          <div>组合 / 占比</div>
          <div>${bd.hasStrat ? '动作频率分布' : '牌力胜率条'}</div>
          <div class="gto-bd-col-stat" style="text-align:right">胜率${bd.totalEv != null ? ' / EV' : ''}</div>
        </div>
        ${rowsHtml}
        <div class="gto-bd-total">
          <div>全部范围合计</div>
          <div class="gto-bd-share">${bd.totalCombos.toFixed(1)} <span class="pct">100%</span></div>
          <div>${totBarHtml}</div>
          <div class="gto-bd-stat">${(bd.totalEq * 100).toFixed(0)}%${totEvTxt}</div>
        </div>
      </div>`;

    const tabsWrap = breakdownPanel.querySelector('#gtoBdTabs');
    if (tabsWrap) {
      tabsWrap.querySelectorAll('.gto-mode-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          const nextTab = btn.dataset.bdt;
          if (nextTab === breakdownTab) return;
          breakdownTab = nextTab;
          pinnedCategoryKey = null;
          hoveredCategoryKey = null;
          renderBreakdownPanel(st, bb, oopName, ipName);
          applyMatrixCategoryHighlight();
          if (!pinnedCellHand) resetComboPanel(st);
        });
      });
    }

    const clearEl = breakdownPanel.querySelector('#gtoBdClearBtn');
    if (clearEl) {
      clearEl.addEventListener('click', () => {
        pinnedCategoryKey = null;
        hoveredCategoryKey = null;
        renderBreakdownPanel(st, bb, oopName, ipName);
        applyMatrixCategoryHighlight();
        resetComboPanel(st);
      });
    }

    breakdownPanel.querySelectorAll('.gto-bd-row').forEach((rowEl) => {
      const catKey = rowEl.dataset.cat;
      rowEl.addEventListener('mouseenter', () => {
        hoveredCategoryKey = catKey;
        applyMatrixCategoryHighlight();
      });
      rowEl.addEventListener('mouseleave', () => {
        hoveredCategoryKey = null;
        applyMatrixCategoryHighlight();
      });
      rowEl.addEventListener('click', () => {
        pinnedCellHand = null;
        matrixGrid.querySelectorAll('.gto-cell.selected').forEach((x) => x.classList.remove('selected'));
        pinnedCategoryKey = pinnedCategoryKey === catKey ? null : catKey;
        hoveredCategoryKey = null;
        renderBreakdownPanel(st, bb, oopName, ipName);
        applyMatrixCategoryHighlight();
        if (pinnedCategoryKey) {
          const cat = findBreakdownItem(pinnedCategoryKey);
          if (cat) renderCategoryComboPanel(cat, st);
        } else {
          resetComboPanel(st);
        }
      });
    });
  }

  function renderCategoryComboPanel(cat, st) {
    if (!cat) return;
    const eqPct = (cat.eq * 100).toFixed(1);
    const evStr = cat.ev != null ? `均 EV ${fmtBB(cat.ev)} BB` : 'EV 待封存';
    const maxShow = 48;
    const shown = cat.combos.slice(0, maxShow);
    const extraNote = cat.combos.length > maxShow ? `（显示前 ${maxShow} / ${cat.combos.length} 组合）` : `（${cat.combos.length} 组合）`;
    comboTitle.textContent = `🔍 牌力筛选：${cat.label}（${cat.combosCount.toFixed(1)} 组合 · 占 ${cat.pct.toFixed(1)}% · 胜率 ${eqPct}% · ${evStr}）${extraNote}`;
    comboBody.innerHTML = renderComboItemsHtml(shown, st);
  }

  function renderHeroPanel(st, bb, oopName, ipName) {
    const hero = st.hero;
    if (!hero) {
      heroPanel.style.display = 'none';
      return;
    }
    heroPanel.style.display = 'block';
    const heroSide = hero.player === 0 ? oopName : ipName;
    const eqPct = (hero.equity * 100).toFixed(1);
    const evStr =
      hero.ev != null
        ? `${fmtBB(hero.ev)} BB` + (bb ? ` (${fmtChips(hero.ev, bb)})` : '')
        : '收敛封存后显示';
    const turnNote = hero.in_acting_range
      ? '<span class="badge badge-teal">当前轮到 Hero 决策</span>'
      : st.node_type === 'player'
      ? `<span class="badge">当前轮到对手 (${st.player === 0 ? oopName : ipName}) 行动</span>`
      : '';

    let stratHtml = '';
    if (hero.in_acting_range && st.actions && st.actions.length) {
      const segs = st.actions
        .map((a, i) => {
          const f = (hero.freqs[i] || 0) * 100;
          const col = actionColor(a, i, st.actions);
          return `<div class="gto-agg-seg" style="width:${f.toFixed(1)}%;background:${col}" title="${esc(a.label)} ${f.toFixed(1)}%"></div>`;
        })
        .join('');

      let bestEv = -1e9;
      if (hero.action_evs && hero.action_evs.length) {
        hero.action_evs.forEach((v) => {
          if (v > bestEv) bestEv = v;
        });
      }

      const rows = st.actions
        .map((a, i) => {
          const f = (hero.freqs[i] || 0) * 100;
          const col = actionColor(a, i, st.actions);
          const aev = hero.action_evs ? hero.action_evs[i] : null;
          const isBest = aev != null && Math.abs(aev - bestEv) < 0.05;
          const evCell =
            aev != null
              ? `<span class="mono" style="color:${isBest ? '#0f766e' : '#334155'}">${fmtBB(aev)} BB${isBest ? ' ★' : ''}</span>`
              : '<span class="muted">计算中...</span>';
          return `<tr>
            <td><span class="gto-dot" style="background:${col}"></span>${esc(a.label)}</td>
            <td class="mono">${f.toFixed(1)}%</td>
            <td>${evCell}</td>
          </tr>`;
        })
        .join('');

      stratHtml = `
        <div class="gto-agg-bar" style="margin-top:8px">${segs}</div>
        <table class="gto-hero-table">
          <thead><tr><th>动作</th><th>GTO 频率</th><th>动作 EV</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>`;
    } else if (st.node_type === 'player') {
      stratHtml = `<div class="muted" style="font-size:12px;margin-top:4px">点击下方对手动作（例如 Check 或 Bet），即可进入下一节点查看 Hero 面对该动作时的精确应对策略！</div>`;
    }

    const cardsPair = [hero.cards.slice(0, 2), hero.cards.slice(2, 4)];
    heroPanel.innerHTML = `
      <div class="gto-hero-top">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          <strong style="font-size:13.5px">🎯 Hero 精确策略</strong>
          ${renderCardsRow(cardsPair)}
          <span class="badge badge-purple">${esc(heroSide)}</span>
          ${turnNote}
        </div>
        <div class="gto-hero-stats">
          <span>胜率 <strong class="mono">${eqPct}%</strong></span>
          <span>综合 EV <strong class="mono" style="color:#0f766e">${esc(evStr)}</strong></span>
        </div>
      </div>
      ${stratHtml}`;
  }

  function renderActionPanel(st, bb, oopName, ipName) {
    const eqOop = (st.range_eq_oop * 100).toFixed(1);
    const eqIp = (st.range_eq_ip * 100).toFixed(1);
    const evOop = st.range_ev_oop != null ? `EV ${fmtBB(st.range_ev_oop)} BB` : '';
    const evIp = st.range_ev_ip != null ? `EV ${fmtBB(st.range_ev_ip)} BB` : '';
    const rangeBar = `<div style="font-size:11.5px;color:#475569;margin-bottom:9px;display:flex;flex-wrap:wrap;gap:10px">
      <span><strong>${esc(oopName)}</strong> 胜率 ${eqOop}% ${evOop}</span>
      <span>|</span>
      <span><strong>${esc(ipName)}</strong> 胜率 ${eqIp}% ${evIp}</span>
    </div>`;

    if (st.node_type === 'player') {
      const actor = st.player === 0 ? oopName : ipName;
      const segs = (st.actions || [])
        .map((a, i) => {
          const pct = (a.agg_freq * 100).toFixed(1);
          const col = actionColor(a, i, st.actions);
          return `<div class="gto-agg-seg" style="width:${pct}%;background:${col}" title="${esc(a.label)} ${pct}%"></div>`;
        })
        .join('');

      const btns = (st.actions || [])
        .map((a, i) => {
          const pct = (a.agg_freq * 100).toFixed(1);
          const col = actionColor(a, i, st.actions);
          const chipSub = a.amount > 0 && bb ? ` <span class="muted" style="font-size:11px;font-weight:600">(${fmtChips(a.amount, bb)})</span>` : '';
          return `<button type="button" class="gto-act-btn" data-act-idx="${a.index}" style="border-left-color:${col}">
            <div class="gto-act-name">${esc(a.label)}${chipSub}</div>
            <div class="gto-act-freq" style="color:${col}">${pct}%</div>
          </button>`;
        })
        .join('');

      const lockBtnHtml =
        st.finalized && !isSolving
          ? `<button type="button" class="gto-btn-lock ${st.is_locked_node ? 'locked' : ''}" id="gtoOpenLockBtn">${
              st.is_locked_node ? '🔒 编辑已锁定策略' : '🔒 锁定当前节点（剥削求解）'
            }</button>`
          : `<span class="muted" style="font-size:11.5px;font-weight:600">${st.finalized ? '已封存 EV' : '实时预览中'}</span>`;

      actionPanel.innerHTML = `
        <div class="gto-panel-title">
          <span>🌳 ${esc(actor)} 整体范围动作（点击进入下一节点）</span>
          ${lockBtnHtml}
        </div>
        ${rangeBar}
        <div class="gto-agg-bar">${segs}</div>
        <div class="gto-act-grid">${btns}</div>`;

      const openLockBtn = actionPanel.querySelector('#gtoOpenLockBtn');
      if (openLockBtn) {
        openLockBtn.addEventListener('click', () => {
          if (lockStudio.classList.contains('open')) {
            lockStudio.classList.remove('open');
            return;
          }
          lockPresetActive = 'existing_or_gto';
          lockLabelPending = '自定义锁定';
          lockPaintActionIdx = 0;
          lockStudio.classList.add('open');
          lockStudio.innerHTML = '<div class="muted" style="font-size:12px">正在加载当前节点策略...</div>';
          if (worker) {
            worker.postMessage({ type: 'preview_lock', presetKey: 'existing_or_gto' });
          }
        });
      }

      actionPanel.querySelectorAll('.gto-act-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          if (!worker) return;
          pinnedCategoryKey = null;
          hoveredCategoryKey = null;
          worker.postMessage({
            type: 'play',
            actionIdx: Number(btn.dataset.actIdx),
            heroCards: currentSpec.hero_cards || '',
            heroPlayer: currentSpec.hero_player,
            viewPlayer: viewPlayerOverride,
          });
        });
      });
      return;
    }

    if (st.node_type === 'chance') {
      const nextIsTurn = (st.board || []).length === 3;
      const streets = currentSpec.streets || {};
      const actualCard = nextIsTurn
        ? ((streets.turn && streets.turn.board) || [])[3] || ''
        : ((streets.river && streets.river.board) || [])[4] || '';
      const actualObj = (st.possible_cards || []).find(
        (c) => c.card.toLowerCase() === actualCard.toLowerCase()
      );

      const quickActualBtn = actualObj
        ? `<button type="button" class="btn btn-sm btn-primary gto-pick-actual" data-cid="${actualObj.id}">★ 发实战${nextIsTurn ? '转牌' : '河牌'} (${esc(actualObj.card)})</button>`
        : '';

      const cardsHtml = (st.possible_cards || [])
        .map((c) => {
          const s = c.card[1].toLowerCase();
          const suitCls = SUIT_SYM[s] ? 'suit-' + s : 'suit-s';
          const isAct = actualCard && c.card.toLowerCase() === actualCard.toLowerCase();
          return `<button type="button" class="gto-card-pick ${suitCls} ${isAct ? 'actual' : ''}" data-cid="${c.id}" title="发牌 ${esc(c.card)}">${esc(c.card[0])}${SUIT_SYM[s] || s}</button>`;
        })
        .join('');

      actionPanel.innerHTML = `
        <div class="gto-panel-title">
          <span>🃏 请选择下一张${nextIsTurn ? '转牌 Turn' : '河牌 River'}继续推演</span>
          ${quickActualBtn}
        </div>
        ${rangeBar}
        <div class="gto-chance-grid">${cardsHtml}</div>`;

      actionPanel.querySelectorAll('[data-cid]').forEach((btn) => {
        btn.addEventListener('click', () => {
          if (!worker) return;
          pinnedCategoryKey = null;
          hoveredCategoryKey = null;
          worker.postMessage({
            type: 'play',
            actionIdx: Number(btn.dataset.cid),
            heroCards: currentSpec.hero_cards || '',
            heroPlayer: currentSpec.hero_player,
            viewPlayer: viewPlayerOverride,
          });
        });
      });
      return;
    }

    // Terminal node
    actionPanel.innerHTML = `
      <div class="gto-panel-title"><span>🏁 终点节点（弃牌结束或摊牌结算）</span></div>
      ${rangeBar}
      <div class="muted" style="font-size:12.5px">可点击上方「← 上一步」或「↺ 回到起点」查看其他动作分支。</div>`;
  }

  function triggerLockResolve(cmd, extra) {
    if (!worker || !currentSpec) return;
    const mobile = isMobileDevice();
    const targetExplPct = selectedStreet === 'flop' ? (mobile ? 1.5 : 1.0) : 0.5;
    const maxIters = selectedStreet === 'flop' ? (mobile ? 48 : 64) : 100;
    worker.postMessage(
      Object.assign(
        {
          type: cmd,
          street: selectedStreet,
          heroCards: currentSpec.hero_cards || '',
          heroPlayer: currentSpec.hero_player,
          targetExplPct,
          maxIters,
          isMobile: mobile,
        },
        extra || {}
      )
    );
  }

  function renderExploitBar(st, oopName, ipName) {
    const locks = st.active_locks || [];
    if (!locks.length) {
      exploitBar.classList.remove('visible');
      exploitBar.innerHTML = '';
      return;
    }

    let deltaHtml = '';
    if (
      (st.history || []).length === 0 &&
      st.range_ev_oop != null &&
      st.baseline_root_ev_oop != null &&
      st.range_ev_ip != null &&
      st.baseline_root_ev_ip != null
    ) {
      const dOop = (st.range_ev_oop - st.baseline_root_ev_oop) / 10.0;
      const dIp = (st.range_ev_ip - st.baseline_root_ev_ip) / 10.0;
      const fmtD = (v) => (v >= 0 ? `+${v.toFixed(2)}` : v.toFixed(2));
      deltaHtml =
        `<span class="gto-ev-delta ${dOop < -0.005 ? 'neg' : ''}">${esc(oopName)} EV ${fmtD(dOop)} BB</span>` +
        `<span class="gto-ev-delta ${dIp < -0.005 ? 'neg' : ''}">${esc(ipName)} EV ${fmtD(dIp)} BB</span>`;
    }

    const chipsHtml = locks
      .map((l) => {
        const who = l.player === 0 ? oopName : ipName;
        const pathTxt = (l.breadcrumbs || []).length ? l.breadcrumbs.join(' › ') : '起点';
        return `<span class="gto-lock-chip">
          <button type="button" class="gto-jump-lock" data-li="${l.index}" title="点击跳转查看此锁定节点">🔒 ${esc(who)} · ${esc(pathTxt)} [${esc(l.label)}]</button>
          <button type="button" class="gto-rm-lock" data-li="${l.index}" title="解除该节点锁定并重算">✕</button>
        </span>`;
      })
      .join('');

    exploitBar.innerHTML = `
      <div class="gto-exp-top">
        <div class="gto-exp-title">
          <span>🔒 剥削求解模式生效（已锁 ${locks.length} 个节点）</span>
          ${deltaHtml}
        </div>
        <button type="button" class="gto-mini-btn" id="gtoClearAllLocksBtn">🔓 清除全部锁定并还原 GTO</button>
      </div>
      <div class="gto-lock-chips">${chipsHtml}</div>`;

    exploitBar.classList.add('visible');

    exploitBar.querySelector('#gtoClearAllLocksBtn').addEventListener('click', () => {
      triggerLockResolve('clear_locks_resolve', {});
    });
    exploitBar.querySelectorAll('.gto-rm-lock').forEach((btn) => {
      btn.addEventListener('click', () => {
        triggerLockResolve('remove_lock_resolve', { lockIdx: Number(btn.dataset.li) });
      });
    });
    exploitBar.querySelectorAll('.gto-jump-lock').forEach((btn) => {
      btn.addEventListener('click', () => {
        const l = locks[Number(btn.dataset.li)];
        if (l && worker && currentSpec) {
          pinnedCategoryKey = null;
          hoveredCategoryKey = null;
          worker.postMessage({
            type: 'jump_history',
            history: l.history,
            heroCards: currentSpec.hero_cards || '',
            heroPlayer: currentSpec.hero_player,
            viewPlayer: viewPlayerOverride,
          });
        }
      });
    });
  }

  function renderLockStudio() {
    if (!lockPreview || !currentState || !currentSpec) return;
    const p = lockPreview;
    const actions = p.actions || [];
    const who =
      p.player === 0 ? `OOP (${currentSpec.oop.pos})` : `IP (${currentSpec.ip.pos})`;

    const hasFold = actions.some((a) => a.kind === 'Fold');
    const hasRaise = actions.some((a) => a.kind === 'Raise' || a.kind === 'AllIn');
    const hasBet = actions.some((a) => a.kind === 'Bet' || a.kind === 'AllIn');

    const presets = [];
    if (hasFold) {
      presets.push({ key: 'overfold', label: '🛡️ 偏紧爱弃牌 (+10%)' });
      presets.push({ key: 'calling_station', label: '📞 跟注站 (少弃少加)' });
      presets.push({ key: 'bluff_catcher', label: '🎯 爱抓鸡 (边缘牌多跟)' });
      presets.push({ key: 'whale', label: '🐳 鲸鱼 (宽跟+乱加)' });
      if (hasRaise) {
        presets.push({ key: 'value_only_raise', label: '🏔️ 加注偏价值 (少诈唬)' });
        presets.push({ key: 'aggro_raise', label: '🔥 激进 (+8%加注)' });
      }
    } else if (hasBet) {
      presets.push({ key: 'no_bluff', label: '🧊 下注偏少诈唬' });
      presets.push({ key: 'over_bet', label: '🔥 激进 (+10%下注)' });
      presets.push({ key: 'whale_bet', label: '🐳 鲸鱼 (爱乱打)' });
      presets.push({ key: 'passive_check', label: '🐢 偏被动爱过牌 (-10%)' });
    }
    presets.push({ key: 'current_gto', label: '↺ 按当前 GTO' });
    presets.push({ key: 'unlock_all', label: '🔓 全部不锁' });

    const presetsHtml = presets
      .map(
        (pr) =>
          `<button type="button" class="gto-ls-preset-btn ${lockPresetActive === pr.key ? 'active' : ''}" data-pk="${pr.key}" data-lbl="${esc(pr.label)}">${esc(pr.label)}</button>`
      )
      .join('');

    // Preview aggregate bar
    const prevSegs = actions
      .map((a, i) => {
        const pct = ((p.agg_freqs[i] || 0) * 100).toFixed(1);
        return `<div class="gto-agg-seg" style="width:${pct}%;background:${actionColor(a, i, actions)}"></div>`;
      })
      .join('');

    // Global action sliders
    const slidersHtml = actions
      .map((a, i) => {
        const pctVal = Math.round((lockSliderTargets[i] != null ? lockSliderTargets[i] : p.agg_freqs[i] || 0) * 100);
        const col = actionColor(a, i, actions);
        return `<div class="gto-ls-srow">
          <span><span class="gto-dot" style="background:${col}"></span>${esc(a.label)}</span>
          <input type="range" min="0" max="100" step="1" value="${pctVal}" class="gto-ls-slider" data-ai="${i}" />
          <span class="mono" style="text-align:right;color:${col}" id="gtoLsPct${i}">${pctVal}%</span>
        </div>`;
      })
      .join('');

    // Single-hand partial lock brushes & 13x13 grid
    const paintBrushes =
      actions
        .map(
          (a, i) =>
            `<button type="button" class="gto-mini-btn ${lockPaintActionIdx === i ? 'active' : ''}" data-pa="${i}"><span class="gto-dot" style="background:${actionColor(a, i, actions)}"></span>100% ${esc(a.label)}</button>`
        )
        .join('') +
      `<button type="button" class="gto-mini-btn ${lockPaintActionIdx === -1 ? 'active' : ''}" data-pa="-1">🔓 自由求解(解锁单牌)</button>`;

    const handCellsHtml = (p.cells || [])
      .map((cell, ci) => {
        if (cell.weight <= 0) {
          return `<div class="gto-ls-hcell empty">${esc(cell.hand)}</div>`;
        }
        const stops = [];
        let acc = 0;
        actions.forEach((a, ai) => {
          const pct = (cell.freqs[ai] || 0) * 100;
          const col = actionColor(a, ai, actions);
          stops.push(`${col} ${acc.toFixed(1)}% ${(acc + pct).toFixed(1)}%`);
          acc += pct;
        });
        const bg = `linear-gradient(90deg, ${stops.join(', ')})`;
        return `<div class="gto-ls-hcell ${cell.locked ? 'is-locked' : ''}" data-ci="${ci}" style="background:${bg}" title="${esc(cell.hand)} (${cell.locked ? '已锁定' : '自由求解'})">${esc(cell.hand)}</div>`;
      })
      .join('');

    const detailsOpen = lockStudio.querySelector('#gtoLsDetails')?.open ? ' open' : '';

    lockStudio.innerHTML = `
      <div class="gto-ls-head">
        <strong style="font-size:13px;color:#92400e">🔒 节点锁定剥削设置 · ${esc(who)}</strong>
        <button type="button" class="gto-mini-btn" id="gtoLsCancelBtn">✕ 取消</button>
      </div>
      <div style="font-size:11.5px;font-weight:700;color:#78350f;margin-bottom:5px">⚡ 一键套用线下对手常见漏洞（按牌力强弱智能分配）：</div>
      <div class="gto-ls-presets">${presetsHtml}</div>
      <div class="gto-agg-bar" style="margin-bottom:8px">${prevSegs}</div>
      <div class="gto-ls-sliders">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;flex-wrap:wrap">
          <span style="font-size:11.5px;font-weight:800;color:#475569">🎚️ 整体动作频率微调（总和自动 100%）</span>
          <label style="font-size:11.5px;font-weight:600;color:#334155;display:inline-flex;align-items:center;gap:4px;cursor:pointer">
            <input type="checkbox" id="gtoLsSmartEq" ${lockSmartEquity ? 'checked' : ''} /> 按牌力合理分配
          </label>
        </div>
        ${slidersHtml}
      </div>
      <details id="gtoLsDetails" style="margin-bottom:10px"${detailsOpen}>
        <summary style="font-size:12px;font-weight:700;color:#92400e;cursor:pointer">🎨 进阶：点击 13×13 矩阵精锁 / 解锁单手牌型（金框 = 已锁定）</summary>
        <div style="display:flex;flex-wrap:wrap;gap:5px;margin-top:7px">${paintBrushes}</div>
        <div class="gto-ls-hand-grid">${handCellsHtml}</div>
      </details>
      <div class="gto-ls-actions">
        <span style="font-size:11.5px;color:#78350f;font-weight:700">已锁定 <strong>${p.locked_hands} / ${p.total_hands}</strong> 组合 · 标签：${esc(lockLabelPending)}</span>
        <button type="button" class="gto-btn-apply-lock" id="gtoLsApplyBtn">🚀 应用锁定并重算剥削最优解</button>
      </div>`;

    lockStudio.querySelector('#gtoLsCancelBtn').addEventListener('click', () => {
      lockStudio.classList.remove('open');
    });

    lockStudio.querySelectorAll('.gto-ls-preset-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        lockPresetActive = btn.dataset.pk;
        lockLabelPending = btn.dataset.lbl.replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+/, '').trim() || '自定义锁定';
        if (worker) {
          worker.postMessage({ type: 'preview_lock', presetKey: lockPresetActive });
        }
      });
    });

    lockStudio.querySelector('#gtoLsSmartEq').addEventListener('change', (e) => {
      lockSmartEquity = !!e.target.checked;
      if (lockPresetActive === 'custom_targets' && worker) {
        worker.postMessage({
          type: 'preview_lock',
          presetKey: 'custom_targets',
          customJson: JSON.stringify({ targets: lockSliderTargets, smart_equity: lockSmartEquity }),
        });
      }
    });

    lockStudio.querySelectorAll('.gto-ls-slider').forEach((inp) => {
      inp.addEventListener('input', () => {
        const ai = Number(inp.dataset.ai);
        const newV = Math.max(0, Math.min(1, Number(inp.value) / 100.0));
        const n = actions.length;
        const arr = lockSliderTargets.length === n ? lockSliderTargets.slice() : p.agg_freqs.slice();
        arr[ai] = newV;
        const remTarget = Math.max(0, 1.0 - newV);
        let otherSum = 0;
        for (let j = 0; j < n; j++) if (j !== ai) otherSum += Math.max(0, arr[j]);
        for (let j = 0; j < n; j++) {
          if (j !== ai) {
            arr[j] = otherSum > 1e-5 ? (Math.max(0, arr[j]) / otherSum) * remTarget : remTarget / Math.max(1, n - 1);
          }
          const sl = lockStudio.querySelector(`.gto-ls-slider[data-ai="${j}"]`);
          const lbl = lockStudio.querySelector(`#gtoLsPct${j}`);
          const pct = Math.round(arr[j] * 100);
          if (sl && j !== ai) sl.value = String(pct);
          if (lbl) lbl.textContent = pct + '%';
        }
        lockSliderTargets = arr;
        lockPresetActive = 'custom_targets';
        lockLabelPending = '滑块自定义频率';
        clearTimeout(lockSliderTimer);
        lockSliderTimer = setTimeout(() => {
          if (worker) {
            worker.postMessage({
              type: 'preview_lock',
              presetKey: 'custom_targets',
              customJson: JSON.stringify({ targets: lockSliderTargets, smart_equity: lockSmartEquity }),
            });
          }
        }, 90);
      });
    });

    lockStudio.querySelectorAll('[data-pa]').forEach((btn) => {
      btn.addEventListener('click', () => {
        lockPaintActionIdx = Number(btn.dataset.pa);
        lockStudio.querySelectorAll('[data-pa]').forEach((b) => b.classList.toggle('active', b === btn));
      });
    });

    lockStudio.querySelectorAll('.gto-ls-hcell:not(.empty)').forEach((el) => {
      el.addEventListener('click', () => {
        const ci = Number(el.dataset.ci);
        let actionFreqs = null;
        if (lockPaintActionIdx >= 0 && lockPaintActionIdx < actions.length) {
          actionFreqs = actions.map((_, idx) => (idx === lockPaintActionIdx ? 1.0 : 0.0));
        }
        lockPresetActive = 'custom_hand';
        lockLabelPending = '单牌精锁';
        if (worker) {
          worker.postMessage({ type: 'paint_lock', handIdx: ci, actionFreqs });
        }
      });
    });

    lockStudio.querySelector('#gtoLsApplyBtn').addEventListener('click', () => {
      triggerLockResolve('commit_lock_resolve', { label: lockLabelPending });
    });
  }

  function renderMatrix(st, bb, oopName, ipName) {
    const mpName = st.matrix_player === 0 ? oopName : ipName;
    matrixTitle.textContent = `📊 ${mpName} · 13×13 矩阵`;

    // Show OOP/IP switcher only on chance or terminal nodes
    if (st.node_type !== 'player') {
      viewPlayerTabs.style.display = 'inline-flex';
      viewPlayerTabs.querySelectorAll('.gto-mode-btn').forEach((b) => {
        b.classList.toggle('active', Number(b.dataset.vp) === st.matrix_player);
      });
    } else {
      viewPlayerTabs.style.display = 'none';
    }

    const heroClass =
      st.hero && st.hero.player === st.matrix_player
        ? handClassFromCombo(st.hero.cards)
        : '';

    // Precompute EV range for EV heatmap mode
    let minEv = Infinity;
    let maxEv = -Infinity;
    (st.matrix || []).forEach((cell) => {
      if (cell.weight > 0 && cell.ev != null) {
        if (cell.ev < minEv) minEv = cell.ev;
        if (cell.ev > maxEv) maxEv = cell.ev;
      }
    });
    if (!Number.isFinite(minEv)) {
      minEv = 0;
      maxEv = 1;
    }

    const cellsHtml = (st.matrix || [])
      .map((cell, idx) => {
        const isHero = heroClass && cell.hand === heroClass;
        const isSel = pinnedCellHand && cell.hand === pinnedCellHand;
        if (cell.weight <= 0) {
          return `<div class="gto-cell empty ${isHero ? 'hero-cell' : ''}" data-ci="${idx}"><span>${esc(cell.hand)}</span></div>`;
        }

        let bg = '#64748b';
        let sub = '';
        if (matrixMode === 'strat' && cell.freqs && cell.freqs.length && st.actions && st.actions.length) {
          const stops = [];
          let acc = 0;
          st.actions.forEach((a, ai) => {
            const pct = (cell.freqs[ai] || 0) * 100;
            const col = actionColor(a, ai, st.actions);
            stops.push(`${col} ${acc.toFixed(1)}% ${(acc + pct).toFixed(1)}%`);
            acc += pct;
          });
          bg = `linear-gradient(90deg, ${stops.join(', ')})`;
          // Show dominant freq %
          const maxF = Math.max(...cell.freqs);
          sub = Math.round(maxF * 100) + '%';
        } else if (matrixMode === 'ev') {
          if (cell.ev != null) {
            const t = maxEv > minEv ? (cell.ev - minEv) / (maxEv - minEv) : 0.5;
            const hue = Math.round(t * 145); // 0=red .. 145=emerald
            bg = `hsl(${hue}, 70%, 38%)`;
            sub = (cell.ev / 10.0).toFixed(1);
          } else {
            bg = '#475569';
            sub = '...';
          }
        } else {
          // Equity mode (or chance/terminal fallback)
          const eq = Math.max(0, Math.min(1, cell.eq || 0));
          const hue = Math.round(eq * 145);
          bg = `hsl(${hue}, 65%, 38%)`;
          sub = Math.round(eq * 100) + '%';
        }

        return `<div class="gto-cell ${isHero ? 'hero-cell' : ''} ${isSel ? 'selected' : ''}" data-ci="${idx}" style="background:${bg}" title="${esc(cell.hand)}">
          <span>${esc(cell.hand)}</span>
          <span class="gto-cell-sub">${esc(sub)}</span>
        </div>`;
      })
      .join('');

    matrixGrid.innerHTML = cellsHtml;

    // Legend
    if (matrixMode === 'strat' && st.actions && st.actions.length) {
      matrixLegend.innerHTML = st.actions
        .map(
          (a, i) =>
            `<span><span class="gto-dot" style="background:${actionColor(a, i, st.actions)}"></span>${esc(a.label)}</span>`
        )
        .join('') + (heroClass ? `<span>🟨 金框 = Hero (${esc(heroClass)})</span>` : '');
    } else if (matrixMode === 'ev') {
      matrixLegend.innerHTML = '<span>颜色由红到绿表示 EV 由低到高（数值单位：BB）</span>';
    } else {
      matrixLegend.innerHTML = '<span>颜色由红到绿表示当前节点对阵对手范围的胜率 Equity (%)</span>';
    }

    // Bind hover & click for combo inspector
    matrixGrid.querySelectorAll('.gto-cell:not(.empty)').forEach((el) => {
      const ci = Number(el.dataset.ci);
      const cell = st.matrix[ci];
      el.addEventListener('mouseenter', () => {
        if (!pinnedCellHand && !pinnedCategoryKey) renderComboPanel(cell, st, bb);
      });
      el.addEventListener('click', () => {
        if (pinnedCategoryKey) {
          pinnedCategoryKey = null;
          hoveredCategoryKey = null;
          renderBreakdownPanel(st, bb, oopName, ipName);
          applyMatrixCategoryHighlight();
        }
        pinnedCellHand = pinnedCellHand === cell.hand ? null : cell.hand;
        matrixGrid.querySelectorAll('.gto-cell.selected').forEach((x) => x.classList.remove('selected'));
        if (pinnedCellHand) {
          el.classList.add('selected');
          renderComboPanel(cell, st, bb);
        } else {
          resetComboPanel(st);
        }
      });
    });

    applyMatrixCategoryHighlight();
  }

  function resetComboPanel(st) {
    comboTitle.textContent = '🔍 花色组合明细（悬停或点击右侧 13×13 矩阵或上方牌力行）';
    comboBody.innerHTML = '<span class="muted" style="font-size:12px">鼠标移到任意牌型格可预览不同花色组合；点击矩阵格或上方牌力分类行可锁定明细。</span>';
  }

  function renderComboItemsHtml(combos, st) {
    const heroKey =
      st && st.hero && st.hero.player === st.matrix_player && st.hero.cards
        ? st.hero.cards.toLowerCase()
        : '';
    const items = (combos || [])
      .map((cb) => {
        const pair = [cb.c.slice(0, 2), cb.c.slice(2, 4)];
        const isHero = heroKey && cb.c.toLowerCase() === heroKey;
        let bar = '';
        let freqTxt = '';
        if (cb.freqs && cb.freqs.length && st.actions && st.actions.length) {
          bar =
            '<div class="gto-combo-bar">' +
            st.actions
              .map((a, i) => {
                const p = (cb.freqs[i] || 0) * 100;
                return `<div style="width:${p.toFixed(1)}%;background:${actionColor(a, i, st.actions)}"></div>`;
              })
              .join('') +
            '</div>';
          freqTxt = st.actions
            .map((a, i) => {
              const p = Math.round((cb.freqs[i] || 0) * 100);
              return p >= 1 ? `${a.kind === 'Check' ? '过' : a.kind === 'Call' ? '跟' : a.kind === 'Fold' ? '弃' : a.kind === 'AllIn' ? '推' : (a.amount / 10).toFixed(0) + 'B'}:${p}%` : '';
            })
            .filter(Boolean)
            .join(' ');
        }
        const cbEv = cb.ev != null ? `${fmtBB(cb.ev)}BB` : '';
        const wNote = cb.w != null && cb.w < 0.99 ? ` · ${Math.round(cb.w * 100)}%` : '';
        return `<div class="gto-combo-item" style="${isHero ? 'border-color:#f59e0b;background:#fffbeb' : ''}">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:4px">
            <span>${renderCardsRow(pair)}${isHero ? ' <span class="gto-cat-hero">★</span>' : ''}</span>
            <span class="mono muted" style="font-size:10.5px">${(cb.eq * 100).toFixed(0)}% ${cbEv}${wNote}</span>
          </div>
          ${bar}
          <div class="mono" style="font-size:10.5px;color:#334155">${esc(freqTxt)}</div>
        </div>`;
      })
      .join('');
    return `<div class="gto-combo-grid">${items}</div>`;
  }

  function renderComboPanel(cell, st, bb) {
    if (!cell) return;
    const eqPct = (cell.eq * 100).toFixed(1);
    const evStr = cell.ev != null ? `EV ${fmtBB(cell.ev)} BB` : 'EV 待封存';
    comboTitle.textContent = `🔍 ${cell.hand} 明细（均胜率 ${eqPct}% · ${evStr} · ${cell.combos.length} 组合）`;
    comboBody.innerHTML = renderComboItemsHtml(cell.combos, st);
  }

  // Event wiring
  document.querySelectorAll('.open-solver-btn').forEach((btn) => {
    btn.addEventListener('click', () => openSolver(btn.dataset.solverKey));
  });

  document.querySelectorAll('#gtoStreetTabs .gto-street-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (!btn.disabled) applyStreetDefaults(btn.dataset.street);
    });
  });

  document.getElementById('gtoToggleSetupBtn').addEventListener('click', () => {
    setupCard.classList.toggle('collapsed');
  });

  // Visual Range Studio event wiring
  function ensureHeroInSideIfNeeded(side) {
    if (!currentSpec || currentSpec.hero_player !== side || !currentSpec.hero_cards) return;
    const hc = handClassFromCombo(currentSpec.hero_cards);
    const hIdx = RE_HAND_TO_IDX[hc.toUpperCase()];
    if (hIdx != null && rangeState[side].weights[hIdx] <= 0.005) {
      rangeState[side].weights[hIdx] = 1.0;
    }
  }

  document.querySelectorAll('.gto-open-re-btn').forEach((btn) => {
    btn.addEventListener('click', () => openRangeEditor(Number(btn.dataset.side)));
  });

  document.querySelectorAll('.gto-preset-rng-sel').forEach((sel) => {
    sel.addEventListener('change', () => {
      const side = Number(sel.dataset.side);
      const val = sel.value;
      if (!val || !currentSpec) return;
      if (val === '__default__') {
        setSideFromPio(side, side === 0 ? currentSpec.oop.pio_range : currentSpec.ip.pio_range, true);
      } else if (QUICK_RANGE_PRESETS[val]) {
        setSideFromPio(side, QUICK_RANGE_PRESETS[val].pio, false);
        ensureHeroInSideIfNeeded(side);
        syncSideToTextarea(side);
        if (rangeEditorEl.classList.contains('open') && editorSide === side) {
          renderRangeEditorMatrix();
        }
      }
      sel.value = '';
    });
  });

  document.querySelectorAll('.gto-nudge-rng').forEach((btn) => {
    btn.addEventListener('click', () => {
      const side = Number(btn.dataset.side);
      const delta = Number(btn.dataset.delta || 0);
      const cur = calcWeightsStats(rangeState[side].weights).pct;
      const nextPct = Math.max(2, Math.min(100, Math.round(cur + delta)));
      rangeState[side].weights = weightsForTopPct(nextPct);
      rangeState[side].extras = [];
      ensureHeroInSideIfNeeded(side);
      syncSideToTextarea(side);
      if (rangeEditorEl.classList.contains('open') && editorSide === side) {
        renderRangeEditorMatrix();
      }
    });
  });

  reTab0.addEventListener('click', () => {
    editorSide = 0;
    renderRangeEditorMatrix();
  });
  reTab1.addEventListener('click', () => {
    editorSide = 1;
    renderRangeEditorMatrix();
  });
  document.getElementById('gtoReCloseBtn').addEventListener('click', () => {
    rangeEditorEl.classList.remove('open');
    updateRangeSummaryUI();
  });

  document.querySelectorAll('#gtoReBrushes .gto-brush-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      brushWeight = Number(btn.dataset.w);
      document
        .querySelectorAll('#gtoReBrushes .gto-brush-btn')
        .forEach((b) => b.classList.toggle('active', b === btn));
    });
  });

  reSlider.addEventListener('input', () => {
    const pct = Number(reSlider.value || 0);
    rangeState[editorSide].weights = weightsForTopPct(pct);
    rangeState[editorSide].extras = [];
    syncSideToTextarea(editorSide);
    renderRangeEditorMatrix();
  });

  document.querySelectorAll('#gtoReGroups .gto-mini-btn').forEach((btn) => {
    btn.addEventListener('click', () => applyGroupToggle(btn.dataset.grp));
  });

  document.getElementById('gtoReResetBtn').addEventListener('click', () => {
    if (!currentSpec) return;
    setSideFromPio(
      editorSide,
      editorSide === 0 ? currentSpec.oop.pio_range : currentSpec.ip.pio_range,
      true
    );
  });
  document.getElementById('gtoReAllBtn').addEventListener('click', () => {
    rangeState[editorSide].weights.fill(1.0);
    rangeState[editorSide].extras = [];
    syncSideToTextarea(editorSide);
    renderRangeEditorMatrix();
  });
  document.getElementById('gtoReClearBtn').addEventListener('click', () => {
    rangeState[editorSide].weights.fill(0.0);
    rangeState[editorSide].extras = [];
    syncSideToTextarea(editorSide);
    renderRangeEditorMatrix();
  });

  reMatrixEl.addEventListener('pointerdown', (e) => {
    const cell = e.target.closest('.gto-re-cell');
    if (!cell) return;
    e.preventDefault();
    const ri = Number(cell.dataset.ri);
    const curW = rangeState[editorSide].weights[ri] || 0;
    dragPaintWeight = brushWeight > 0 && Math.abs(curW - brushWeight) < 0.02 ? 0 : brushWeight;
    isPaintingRange = true;
    paintCellIndex(ri, dragPaintWeight);
  });
  reMatrixEl.addEventListener('pointermove', (e) => {
    if (!isPaintingRange) return;
    const hit = document.elementFromPoint(e.clientX, e.clientY);
    const cell = hit && hit.closest ? hit.closest('.gto-re-cell') : null;
    if (cell && reMatrixEl.contains(cell)) {
      paintCellIndex(Number(cell.dataset.ri), dragPaintWeight);
    }
  });
  window.addEventListener('pointerup', () => {
    isPaintingRange = false;
  });
  window.addEventListener('pointercancel', () => {
    isPaintingRange = false;
  });

  oopRangeEl.addEventListener('input', () => setSideFromPio(0, oopRangeEl.value, false));
  ipRangeEl.addEventListener('input', () => setSideFromPio(1, ipRangeEl.value, false));

  runBtn.addEventListener('click', startSolve);
  stopBtn.addEventListener('click', () => {
    if (worker && isSolving) {
      worker.postMessage({ type: 'stop' });
      progStatus.textContent = '⏹ 正在停止迭代并封存精确 EV...';
    }
  });

  document.getElementById('gtoBackBtn').addEventListener('click', () => {
    if (!worker || !currentSpec) return;
    pinnedCellHand = null;
    pinnedCategoryKey = null;
    hoveredCategoryKey = null;
    worker.postMessage({
      type: 'back',
      heroCards: currentSpec.hero_cards || '',
      heroPlayer: currentSpec.hero_player,
      viewPlayer: viewPlayerOverride,
    });
  });

  document.getElementById('gtoRootBtn').addEventListener('click', () => {
    if (!worker || !currentSpec) return;
    pinnedCellHand = null;
    pinnedCategoryKey = null;
    hoveredCategoryKey = null;
    worker.postMessage({
      type: 'root',
      heroCards: currentSpec.hero_cards || '',
      heroPlayer: currentSpec.hero_player,
      viewPlayer: viewPlayerOverride,
    });
  });

  document.querySelectorAll('#gtoMatrixModeTabs .gto-mode-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      matrixMode = btn.dataset.mode;
      document
        .querySelectorAll('#gtoMatrixModeTabs .gto-mode-btn')
        .forEach((b) => b.classList.toggle('active', b === btn));
      if (currentState) {
        renderMatrix(
          currentState,
          Number(currentSpec.bb || 0),
          `OOP (${currentSpec.oop.pos})`,
          `IP (${currentSpec.ip.pos})`
        );
      }
    });
  });

  viewPlayerTabs.querySelectorAll('.gto-mode-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      viewPlayerOverride = Number(btn.dataset.vp);
      if (worker && currentSpec) {
        worker.postMessage({
          type: 'refresh',
          heroCards: currentSpec.hero_cards || '',
          heroPlayer: currentSpec.hero_player,
          viewPlayer: viewPlayerOverride,
        });
      }
    });
  });

  function closeModal() {
    if (isSolving && worker) {
      worker.postMessage({ type: 'stop' });
      isSolving = false;
      updateRunButtons();
    }
    modal.classList.remove('open');
  }

  document.getElementById('gtoCloseBtn').addEventListener('click', closeModal);
  modal.addEventListener('click', (e) => {
    if (e.target === modal) closeModal();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && modal.classList.contains('open')) closeModal();
  });
})();
