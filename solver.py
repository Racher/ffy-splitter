"""Split/merge game solver.

The game
--------
The HAND starts as a single number equal to ``sum(GOAL)``; the GOAL is a fixed
target multiset.  Each turn transforms HAND toward GOAL.

Win condition
    ``HAND`` can be partitioned into the (current) ``GOAL`` multiset *without any
    more splits* -- i.e. HAND's elements group so each group sums to one GOAL
    element (HAND is a refinement of GOAL).

A turn is one merge-pad-split:
    1. pick a small group M of cards from HAND (1..MERGE_MAX of them);
    2. on the first split only, optionally pad with a feedback ``f`` in
       ``0..max(divisors)-1`` -- this adds ``f`` to the merge sum and appends
       a new bucket of value ``f`` to GOAL;
    3. let ``S = sum(M) + f``, pick a divisor ``d`` from ``divisors`` with
       ``d | S``, and replace M by ``d`` copies of ``S // d``.

A size-1 group is an ordinary split; size 2 is a *limited merge* -- merging a
pair before splitting (e.g. ``[3,2]=5 /5 -> [1,1,1,1,1]``) is more powerful,
and capping the group at MERGE_MAX cards keeps the branching small. Feedback
is restricted to the first split as an empirical optimisation: it does not
change the optima of any tested case.

Search
------
Depth-first branch-and-bound over hand multisets. The cost of a solution is
the *lexicographic* tuple ``(n_splits, sum_of_divisors)``: fewest splits first,
then smallest total of the divisors used among those minimum-split solutions.

Step-1 feedback ``f`` is enumerated as an *outer* loop in ``solve``: for each
``f`` in ``0..max(divisors)-1`` we pad the start hand to ``(sum(GOAL)+f,)``
and augment GOAL with one bucket of value ``f``, then run a feedback-free
DFS. The best ``(n_splits, divsum)`` so far is carried into subsequent
``f`` iterations as a bound, so later ``f`` searches abort once they can no
longer improve.

Each DFS frame is ``(hand, depth, divsum, prev_rank, path)``. Moves are
ranked by ``dividend * 10000 - divisor`` and emitted in ascending rank, with
an early break when the rank exceeds the previous frame's. This forces a
non-increasing dividend along the path (and within ties, larger divisors
first), pruning pure reorderings.
"""

import sys
from collections import Counter
from collections.abc import Iterable, Iterator

Hand = tuple[int, ...]          # sorted-descending multiset of ints
DIVISOR_MAX = 3                 # default inclusive upper limit; divisors are 2..N
MIN_DIVISOR = 2                 # smallest meaningful divisor
MERGE_MAX = 2                   # largest card group merged before a split (1 = no merges)


def _divisor_range(divisor_max: int) -> tuple[int, ...]:
    """Expand an inclusive upper limit N into the divisor tuple ``(2, 3, ..., N)``."""
    return tuple(range(MIN_DIVISOR, divisor_max + 1))

SplitMove = tuple[tuple[int, ...], int, int, int]   # (merged group, divisor, piece, feedback)
# solve() result: (n_splits, step-1 feedback or None, list of (hand_after, move))
Solution = tuple[int, int | None, list[tuple[Hand, SplitMove]]]


def _combos_with_replacement(values: list[int], size: int) -> Iterator[tuple[int, ...]]:
    """All ``size``-length combinations drawn from ``values`` with repeats
    allowed, in input order -- a drop-in for
    itertools.combinations_with_replacement. Yields tuples.
    """
    n = len(values)

    def build(start: int, combo: list[int]) -> Iterator[tuple[int, ...]]:
        if len(combo) == size:
            yield tuple(combo)
            return
        for i in range(start, n):
            combo.append(values[i])
            yield from build(i, combo)       # ``i`` (not i+1) allows repeats
            combo.pop()

    yield from build(0, [])


# --------------------------------------------------------------------------- #
# Win condition: does HAND refine GOAL?                                        #
# --------------------------------------------------------------------------- #
def refines(hand: Hand, goal: Iterable[int]) -> bool:
    """True iff hand can be partitioned into groups whose sums are exactly goal.

    Backtracking that places the largest hand element first into a bin with
    enough remaining capacity; bins are kept sorted so equal-capacity bins are
    tried once and memoisation is effective.
    """
    bins0 = tuple(sorted(goal, reverse=True))
    if sum(hand) != sum(bins0) or len(hand) < len(bins0):
        return False
    hv = sorted(hand, reverse=True)
    if hv and bins0 and hv[0] > bins0[0]:   # one piece already too big for any bin
        return False

    memo: dict[tuple[int, tuple[int, ...]], bool] = {}
    n = len(hv)

    def place(i: int, caps: tuple[int, ...]) -> bool:
        # Every element placed => all capacity used (sums are equal) => done.
        if i == n:
            return True
        cached = memo.get((i, caps))
        if cached is not None:
            return cached
        v = hv[i]
        tried: set[int] = set()
        caps_list = list(caps)
        result = False
        for j, c in enumerate(caps_list):
            if c >= v and c not in tried:
                tried.add(c)
                caps_list[j] = c - v
                if place(i + 1, tuple(sorted(caps_list, reverse=True))):
                    result = True
                    break
                caps_list[j] = c
        memo[(i, caps)] = result
        return result

    return place(0, bins0)


# --------------------------------------------------------------------------- #
# Move generation: hand-shape branching, feedback-free.                       #
# --------------------------------------------------------------------------- #
def _split_neighbors(hand: Hand, divisors: tuple[int, ...]) -> Iterator[tuple[Hand, SplitMove]]:
    """Yield ``(new_hand, (group, divisor, piece, 0))`` for each legal split.

    A move takes a small ``group`` of cards (size 1..MERGE_MAX), sums them
    to S, picks a divisor ``d`` with ``d | S``, and replaces the group by
    ``d`` copies of ``S / d``. The trailing 0 is the feedback field of the
    move record, kept for SplitMove uniformity; feedback is the outer loop's
    concern (see ``solve``).

    Branching cuts based on hand shape:
      * Single-card hand: only size 1 (a merge needs >= 2 cards).
      * Single-value hand with k > 1 duplicates: only the count matters, so
        try sizes 1..MERGE_MAX but never all k (that just resets the hand to
        a different first divisor).
      * Mixed hand (>= 2 distinct values): sizes 1..min(MERGE_MAX, n-1).
    """
    n = len(hand)
    base = Counter(hand)
    values = sorted(base, reverse=True)
    max_size = 1 if n == 1 else min(MERGE_MAX, n - 1)
    for size in range(1, max_size + 1):
        for group in _combos_with_replacement(values, size):
            if any(group.count(v) > base[v] for v in set(group)):
                continue                          # group not available in the hand
            s = sum(group)
            for d in divisors:
                if s % d != 0:
                    continue
                piece = s // d
                new = base.copy()
                for v in group:
                    new[v] -= 1
                new[piece] += d
                new_hand = tuple(sorted(
                    (x for x, c in new.items() for _ in range(c)), reverse=True))
                if new_hand == hand:
                    continue
                yield new_hand, (group, d, piece, 0)


# --------------------------------------------------------------------------- #
# DFS with branch-and-bound.                                                   #
# --------------------------------------------------------------------------- #
def _best_path(start_hand: Hand, goal: Hand, divisors: tuple[int, ...],
               limit: int, cost_bound: tuple[int, int] | None = None
               ) -> tuple[int, int, list[tuple[Hand, SplitMove]]] | None:
    """Lexicographically cheapest feedback-free path (depth <= ``limit``)
    refining ``goal``, or None.

    Depth-first search with branch-and-bound on ``(n_splits, divsum)``:
    every move whose ``(depth+1, divsum+d)`` cannot beat the best-so-far is
    cut. ``cost_bound`` (if given) seeds the bound so the outer feedback
    loop's previous best prunes searches that cannot improve on it; None is
    returned when no path strictly beats that seed.

    Canonical-ordering cut: each move has a rank ``dividend * 10000 - divisor``
    (so larger dividend ranks higher, and within the same dividend a larger
    divisor ranks lower). Sibling moves are emitted in ascending rank with an
    early break when the rank exceeds the predecessor's, forcing a
    non-increasing dividend along the path.
    """
    best: tuple[int, int, list[tuple[Hand, SplitMove]]] | None = None
    improved = False

    def move_rank(mv: SplitMove) -> int:
        group, d, _piece, _f = mv
        return sum(group) * 10000 - d

    bound = cost_bound

    def go(hand: Hand, depth: int, divsum: int, prev_rank: int,
           path: list[tuple[Hand, SplitMove]]) -> None:
        nonlocal best, improved, bound
        if refines(hand, goal):
            cand = (depth, divsum)
            if bound is None or cand < bound:
                best = (depth, divsum, list(path))
                bound = cand
                improved = True
            return
        if depth >= limit:
            return
        moves = sorted(_split_neighbors(hand, divisors), key=lambda m: move_rank(m[1]))
        for new_hand, mv in moves:
            r = move_rank(mv)
            if r > prev_rank:
                break                             # rest are even larger
            d = mv[1]
            new_divsum = divsum + d
            if bound is not None:
                bd, bs = bound
                if depth + 1 > bd:
                    continue
                if depth + 1 == bd and new_divsum >= bs:
                    continue
            path.append((new_hand, mv))
            go(new_hand, depth + 1, new_divsum, r, path)
            path.pop()

    go(start_hand, 0, 0, sys.maxsize, [])
    return best if improved else None


# --------------------------------------------------------------------------- #
# Top-level solve: outer feedback loop, feedback-free DFS per f.              #
# --------------------------------------------------------------------------- #
def solve(goal: Iterable[int], max_turns: int = 4,
          divisors: int = DIVISOR_MAX) -> Solution | None:
    """Lexicographically best solution, or None. "Best" is
    ``(n_splits, sum_of_divisors)``: fewest splits first, then the smallest
    total of the divisors used among those minimum-split solutions.

    Step-1 feedback is enumerated as an outer loop: for each ``f`` in
    ``0..max(divisors)-1``, the start hand is padded to ``(sum(goal)+f,)``
    and the goal gains a bucket of value ``f``, then a feedback-free DFS
    refines that augmented goal. The best ``(n_splits, divsum)`` so far is
    carried into subsequent searches as a cost bound so later ``f`` aborts
    early once it can no longer improve.

    ``divisors`` is the inclusive upper limit N of the allowed divisor range;
    the solver may split using any divisor in ``2..N``. ``max_turns`` caps
    the number of splits searched.
    """
    divisor_set = _divisor_range(divisors)
    goal_t: Hand = tuple(sorted(goal, reverse=True))
    base_sum = sum(goal_t)

    best: Solution | None = None
    best_cost: tuple[int, int] | None = None
    for f in range(divisor_set[-1]):
        start_hand: Hand = (base_sum + f,)
        g0 = tuple(sorted(goal_t + ((f,) if f else ()), reverse=True))
        limit = max_turns if best_cost is None else best_cost[0]
        result = _best_path(start_hand, g0, divisor_set, limit, best_cost)
        if result is None:
            continue
        n_splits, divsum, path = result
        best_cost = (n_splits, divsum)
        if path and f:
            # The first move's group is (base_sum+f,) -- the padded start
            # hand. Re-render as the unpadded card with f promoted into the
            # move's feedback field so compact_solution shows e.g.
            # "(61+f2)/7" rather than "(63)/7".
            first_hand_after, (_orig, d0, piece0, _) = path[0]
            path = [(first_hand_after, ((base_sum,), d0, piece0, f))] + path[1:]
        best = (n_splits, f if f else None, path)
    return best


# --------------------------------------------------------------------------- #
# Solution formatting and inspection                                           #
# --------------------------------------------------------------------------- #
def compact_solution(solution: Solution) -> str:
    """The crucial part of a solution as a one-liner, e.g. ``[(30)/5,(3+2)/5]``.

    Each term is one merge-pad-split in turn order -- the merged card group
    joined with ``+``, then ``+f<value>`` if the step used a feedback pad,
    then ``/<divisor>``. A plain (size-1) split renders as ``(v)/d``, a
    limited merge as ``(a+b)/d``, and a step with feedback as
    ``(a+b+f2)/d``. A zero-split solution is ``[]``.
    """
    _n_splits, _f, path = solution
    terms = []
    for _, (sub, d, _piece, f) in path:
        body = "+".join(map(str, sub))
        if f:
            body = f"{body}+f{f}"
        terms.append(f"({body})/{d}")
    return "[" + ",".join(terms) + "]"


def solution_cost(solution: Solution) -> tuple[int, int]:
    """(n_splits, divisor_sum) summarising a solve() result."""
    n_splits, _f, path = solution
    return n_splits, sum(d for _, (_, d, _, _) in path)


# --------------------------------------------------------------------------- #
# Self-test                                                                   #
# --------------------------------------------------------------------------- #
# Each case fixes the goal and the divisor cap (the start hand is always
# [sum(goal)]; the outer feedback loop may pad it by f) and pins the expected
# minimum split count and divisor sum -- or splits=None when no solution
# exists within max_turns. `python solver.py` checks the solver still
# reproduces them.
CASES = [
    dict(goal=[1] * 8,                           divisors=3, splits=4, divsum=12),
    dict(goal=[6, 6, 6, 3, 2, 2, 1, 1, 1, 1, 1], divisors=5, splits=4, divsum=15),
    dict(goal=[20, 9, 18, 8, 6],                 divisors=8, splits=3, divsum=13),
    dict(goal=[8, 6, 16, 25, 8, 17],             divisors=8, splits=3, divsum=17),
    dict(goal=[8, 6, 1, 4, 3, 4, 3],             divisors=8, splits=3, divsum=15),
]


def main() -> None:
    """Self-test: every case must solve to its expected split count and
    divisor sum (or to no solution, when ``splits`` is None). Prints PASS/FAIL
    per case and exits non-zero if any regress."""
    failures = 0
    for i, case in enumerate(CASES):
        goal, divisors = case["goal"], case["divisors"]
        expected = None if case["splits"] is None else (case["splits"], case["divsum"])
        solution = solve(goal=goal, divisors=divisors)
        got = None if solution is None else solution_cost(solution)
        ok = got == expected
        exp_str = "no solution" if expected is None else f"splits={expected[0]} divsum={expected[1]}"
        got_str = "no solution" if got is None else f"splits={got[0]} divsum={got[1]}"
        print(f"[{'PASS' if ok else 'FAIL'}] case {i}: "
              f"goal={list(goal)} divisors=2..{divisors}")
        print(f"        expected {exp_str}  |  got {got_str}")
        if solution is not None:
            print(f"        {compact_solution(solution)}")
        if not ok:
            failures += 1
    print(f"\n{len(CASES) - failures}/{len(CASES)} cases passed.")
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
