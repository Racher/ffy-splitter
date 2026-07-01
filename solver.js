// Split/merge game solver — pure ES module (no DOM, no Node APIs).
//
// Direct port of the original solver.py. See README.md for the game rules.
// Data shapes:
//   hand / goal / group : number[] sorted descending (a multiset)
//   move                : [group, divisor, piece, feedback]
//   solve() result      : [n_splits, step1_feedback_or_null, [[hand_after, move], ...]]

export const DIVISOR_MAX = 3;   // default inclusive upper limit; divisors are 2..N
export const MIN_DIVISOR = 2;   // smallest meaningful divisor
export const MERGE_MAX = 2;     // largest card group merged before a split (1 = no merges)

function divisorRange(divisorMax) {
  // Expand an inclusive upper limit N into [2, 3, ..., N].
  const out = [];
  for (let d = MIN_DIVISOR; d <= divisorMax; d++) out.push(d);
  return out;
}

function sortedDesc(values) {
  return [...values].sort((a, b) => b - a);
}

function sum(xs) {
  let s = 0;
  for (const x of xs) s += x;
  return s;
}

function arrEq(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

// itertools.combinations_with_replacement(values, size): all size-length
// combinations drawn from `values` with repeats allowed, in input order.
function* combosWithReplacement(values, size) {
  const n = values.length;
  const combo = [];
  function* build(start) {
    if (combo.length === size) { yield combo.slice(); return; }
    for (let i = start; i < n; i++) {
      combo.push(values[i]);
      yield* build(i);              // `i` (not i+1) allows repeats
      combo.pop();
    }
  }
  yield* build(0);
}

// --------------------------------------------------------------------------- //
// Win condition: does HAND refine GOAL?                                        //
// --------------------------------------------------------------------------- //
// True iff hand can be partitioned into groups whose sums are exactly goal.
// Backtracking that places the largest hand element first into a bin with
// enough remaining capacity; bins are kept sorted so equal-capacity bins are
// tried once and memoisation is effective. The memo is keyed by a string
// because JS Maps can't key on an array by value.
export function refines(hand, goal) {
  const bins0 = sortedDesc(goal);
  const hv = sortedDesc(hand);
  if (sum(hv) !== sum(bins0) || hv.length < bins0.length) return false;
  if (hv.length && bins0.length && hv[0] > bins0[0]) return false;  // one piece too big

  const memo = new Map();
  const n = hv.length;

  function place(i, caps) {
    // Every element placed => all capacity used (sums are equal) => done.
    if (i === n) return true;
    const key = i + "|" + caps.join(",");
    const cached = memo.get(key);
    if (cached !== undefined) return cached;
    const v = hv[i];
    const tried = new Set();
    const capsList = caps.slice();
    let result = false;
    for (let j = 0; j < capsList.length; j++) {
      const c = capsList[j];
      if (c >= v && !tried.has(c)) {
        tried.add(c);
        capsList[j] = c - v;
        if (place(i + 1, sortedDesc(capsList))) { result = true; break; }
        capsList[j] = c;
      }
    }
    memo.set(key, result);
    return result;
  }

  return place(0, bins0);
}

// --------------------------------------------------------------------------- //
// Move generation: hand-shape branching, feedback-free.                       //
// --------------------------------------------------------------------------- //
// Yields [new_hand, [group, divisor, piece, 0]] for each legal split. A move
// takes a small group of cards (size 1..MERGE_MAX), sums them to S, picks a
// divisor d with d | S, and replaces the group by d copies of S / d. The
// trailing 0 is the feedback field; feedback is the outer loop's concern.
function* splitNeighbors(hand, divisors) {
  const n = hand.length;
  const base = new Map();
  for (const x of hand) base.set(x, (base.get(x) || 0) + 1);
  const values = sortedDesc([...base.keys()]);
  const maxSize = n === 1 ? 1 : Math.min(MERGE_MAX, n - 1);

  for (let size = 1; size <= maxSize; size++) {
    for (const group of combosWithReplacement(values, size)) {
      // group must be available in the hand
      const need = new Map();
      for (const v of group) need.set(v, (need.get(v) || 0) + 1);
      let available = true;
      for (const [v, c] of need) {
        if (c > (base.get(v) || 0)) { available = false; break; }
      }
      if (!available) continue;

      const s = sum(group);
      for (const d of divisors) {
        if (s % d !== 0) continue;
        const piece = s / d;                 // exact: d divides s
        const next = new Map(base);          // copy the counts
        for (const v of group) next.set(v, next.get(v) - 1);
        next.set(piece, (next.get(piece) || 0) + d);
        const newHand = [];
        for (const x of sortedDesc([...next.keys()])) {
          const c = next.get(x);
          for (let k = 0; k < c; k++) newHand.push(x);
        }
        if (arrEq(newHand, hand)) continue;
        yield [newHand, [group, d, piece, 0]];
      }
    }
  }
}

// --------------------------------------------------------------------------- //
// DFS with branch-and-bound.                                                   //
// --------------------------------------------------------------------------- //
function costLess(a, b) {
  // Lexicographic (n_splits, divsum) comparison: a < b.
  if (a[0] !== b[0]) return a[0] < b[0];
  return a[1] < b[1];
}

function moveRank(mv) {
  // Canonical rank: larger dividend ranks higher; within a dividend, larger
  // divisor ranks lower. Siblings emit in ascending rank to prune reorderings.
  const group = mv[0], d = mv[1];
  return sum(group) * 10000 - d;
}

// Lexicographically cheapest feedback-free path (depth <= limit) refining
// goal, or null. costBound (if given) seeds the bound so the outer feedback
// loop's previous best prunes searches that cannot improve on it.
function bestPath(startHand, goal, divisors, limit, costBound) {
  let best = null;
  let improved = false;
  let bound = costBound ?? null;

  function go(hand, depth, divsum, prevRank, path) {
    if (refines(hand, goal)) {
      const cand = [depth, divsum];
      if (bound === null || costLess(cand, bound)) {
        best = [depth, divsum, path.slice()];
        bound = cand;
        improved = true;
      }
      return;
    }
    if (depth >= limit) return;
    const moves = [...splitNeighbors(hand, divisors)];
    moves.sort((m1, m2) => moveRank(m1[1]) - moveRank(m2[1]));
    for (const [newHand, mv] of moves) {
      const r = moveRank(mv);
      if (r > prevRank) break;                 // rest are even larger
      const d = mv[1];
      const newDivsum = divsum + d;
      if (bound !== null) {
        const bd = bound[0], bs = bound[1];
        if (depth + 1 > bd) continue;
        if (depth + 1 === bd && newDivsum >= bs) continue;
      }
      path.push([newHand, mv]);
      go(newHand, depth + 1, newDivsum, r, path);
      path.pop();
    }
  }

  go(startHand, 0, 0, Infinity, []);
  return improved ? best : null;
}

// --------------------------------------------------------------------------- //
// Top-level solve: outer feedback loop, feedback-free DFS per f.              //
// --------------------------------------------------------------------------- //
// Lexicographically best solution, or null: fewest splits first, then smallest
// total of the divisors used. `divisors` is the inclusive upper limit N of the
// allowed divisor range (2..N). `maxTurns` caps the number of splits searched.
export function solve(goal, maxTurns = 4, divisors = DIVISOR_MAX) {
  const divisorSet = divisorRange(divisors);
  const goalT = sortedDesc(goal);
  const baseSum = sum(goalT);

  let best = null;
  let bestCost = null;
  for (let f = 0; f < divisors; f++) {         // divisors is the top of 2..N
    const startHand = [baseSum + f];
    const augmented = goalT.slice();
    if (f) augmented.push(f);
    const g0 = sortedDesc(augmented);
    const limit = bestCost === null ? maxTurns : bestCost[0];
    const result = bestPath(startHand, g0, divisorSet, limit, bestCost);
    if (result === null) continue;
    const nSplits = result[0], divsum = result[1];
    let path = result[2];
    bestCost = [nSplits, divsum];
    if (path.length && f) {
      // The first move's group is [baseSum+f] -- the padded start hand.
      // Re-render as the unpadded card with f promoted into the move's
      // feedback field so compactSolution shows e.g. "(61+f2)/7".
      const firstHandAfter = path[0][0];
      const d0 = path[0][1][1];
      const piece0 = path[0][1][2];
      path = [[firstHandAfter, [[baseSum], d0, piece0, f]], ...path.slice(1)];
    }
    best = [nSplits, f ? f : null, path];
  }
  return best;
}

// --------------------------------------------------------------------------- //
// Solution formatting and inspection                                           //
// --------------------------------------------------------------------------- //
// The crucial part of a solution as a one-liner, e.g. "[(30)/5,(3+2)/5]".
export function compactSolution(solution) {
  const path = solution[2];
  const terms = [];
  for (const [, move] of path) {
    const sub = move[0], d = move[1], f = move[3];
    let body = sub.join("+");
    if (f) body = body + "+f" + f;
    terms.push("(" + body + ")/" + d);
  }
  return "[" + terms.join(",") + "]";
}

// [n_splits, divisor_sum] summarising a solve() result.
export function solutionCost(solution) {
  const nSplits = solution[0];
  const path = solution[2];
  let total = 0;
  for (const [, move] of path) total += move[1];
  return [nSplits, total];
}

// Self-test fixtures: goal + divisor cap pinned to expected (splits, divsum),
// or splits=null when no solution exists within maxTurns. Used by solver.test.js.
export const CASES = [
  { goal: [1, 1, 1, 1, 1, 1, 1, 1],            divisors: 3, splits: 4, divsum: 12 },
  { goal: [6, 6, 6, 3, 2, 2, 1, 1, 1, 1, 1],   divisors: 5, splits: 4, divsum: 15 },
  { goal: [20, 9, 18, 8, 6],                   divisors: 8, splits: 3, divsum: 13 },
  { goal: [8, 6, 16, 25, 8, 17],               divisors: 8, splits: 3, divsum: 17 },
  { goal: [8, 6, 1, 4, 3, 4, 3],               divisors: 8, splits: 3, divsum: 15 },
];
