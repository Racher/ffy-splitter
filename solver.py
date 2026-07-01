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
Level-synchronised over hand multisets, not recursive branch-and-bound or
memoisation: every step is a plain list/dict operation over "the current
depth's reachable hands," and depth only ever advances after confirming no
shallower solution exists. The cost of a solution is the *lexicographic*
tuple ``(n_splits, sum_of_divisors)``: fewest splits first, then smallest
total of the divisors used among those minimum-split solutions.

Step-1 feedback ``f`` pads the start hand to ``(sum(GOAL)+f,)`` and augments
GOAL with one bucket of value ``f``, for each ``f`` in ``0..max(divisors)-1``.
Each ``f`` is its own independent packing problem (refining one ``f``'s goal
says nothing about another's), so a hand is only ever compared against
other hands from the *same* ``f``. ``solve`` keeps one "frontier" (hand ->
cheapest divsum reaching it) per ``f``, all starting at depth 0; at each
depth it checks every ``f``'s frontier against that ``f``'s own goal, and
only expands every frontier by one more split (``_expand_frontier``) if
none refine yet. No bound or cache is carried between ``f`` values, between
depths, or between ``refines``'s own bin-by-bin steps -- see
``_expand_frontier``, ``refines``, and ``solve``.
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
def _submultisets_summing_to(state: tuple[int, ...], target: int) -> Iterator[tuple[int, ...]]:
    """Every distinct sub-multiset of ``state`` summing to exactly ``target``.

    Each distinct value present in ``state`` is decided on once -- how many
    of its copies (0..available) to take -- so no permutation of the same
    sub-multiset is ever produced twice.
    """
    counts = sorted(Counter(state).items(), reverse=True)   # [(value, avail), ...] desc
    n = len(counts)
    chosen: list[int] = []

    def build(idx: int, remaining: int) -> Iterator[tuple[int, ...]]:
        if remaining == 0:
            yield tuple(chosen)
            return
        if idx == n:
            return
        value, avail = counts[idx]
        max_take = min(avail, remaining // value)
        for take in range(max_take, -1, -1):
            chosen.extend([value] * take)
            yield from build(idx + 1, remaining - value * take)
            del chosen[len(chosen) - take:]

    yield from build(0, target)


def _remove(state: tuple[int, ...], sub: tuple[int, ...]) -> tuple[int, ...]:
    """``state`` with the elements of sub-multiset ``sub`` removed."""
    remainder = Counter(state)
    remainder.subtract(sub)
    return tuple(sorted((v for v, k in remainder.items() for _ in range(k)), reverse=True))


def refines(hand: Hand, goal: Iterable[int]) -> bool:
    """True iff hand can be partitioned into groups whose sums are exactly goal.

    Bin-by-bin table walk, not recursive backtracking: process goal's
    capacities largest-first, holding the *set* of distinct "remaining hand"
    multisets still reachable. Filling one bin expands every current state
    by every distinct sub-multiset summing to that bin's capacity
    (``_submultisets_summing_to``) and replaces it with what's left; the
    resulting states are deduplicated before the next bin. This is a
    table-shaped restatement of memoised backtracking: the per-bin dedupe
    collapses branches from different upstream choices that converge on the
    same remaining hand -- exactly what a recursive memo cache would
    collapse -- but as a plain expand-then-remove-duplicates step with no
    cache threaded through recursion. hand refines goal iff the empty hand
    survives after the last bin.
    """
    caps = sorted(goal, reverse=True)
    if sum(hand) != sum(caps) or len(hand) < len(caps):
        return False
    hv = sorted(hand, reverse=True)
    if hv and caps and hv[0] > caps[0]:   # one piece already too big for any bin
        return False

    states = {tuple(hv)}
    for c in caps:
        next_states = {_remove(state, sub)
                       for state in states
                       for sub in _submultisets_summing_to(state, c)}
        if not next_states:
            return False
        states = next_states
    return () in states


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
# One level of frontier at a time: expand, dedupe, check, only then deepen.    #
# --------------------------------------------------------------------------- #
# hand -> (divsum, trace) for every hand reachable in *exactly* the current
# number of splits, deduped to the cheapest divsum per hand.
Frontier = dict[Hand, tuple[int, list[tuple[Hand, SplitMove]]]]


def _expand_frontier(frontier: Frontier, divisors: tuple[int, ...]) -> Frontier:
    """One more split from every hand in ``frontier``, deduped to the
    cheapest divsum per resulting hand.

    Plain expand-then-keep-cheapest pass, no cache carried between calls --
    each call only ever looks at the frontier handed to it.
    """
    next_frontier: Frontier = {}
    for hand, (divsum, path) in frontier.items():
        for new_hand, mv in _split_neighbors(hand, divisors):
            new_divsum = divsum + mv[1]
            cur = next_frontier.get(new_hand)
            if cur is None or new_divsum < cur[0]:
                next_frontier[new_hand] = (new_divsum, path + [(new_hand, mv)])
    return next_frontier


# --------------------------------------------------------------------------- #
# Top-level solve: every f's frontier advances one depth at a time.           #
# --------------------------------------------------------------------------- #
def solve(goal: Iterable[int], max_turns: int = 4,
          divisors: int = DIVISOR_MAX) -> Solution | None:
    """Lexicographically best solution, or None. "Best" is
    ``(n_splits, sum_of_divisors)``: fewest splits first, then the smallest
    total of the divisors used among those minimum-split solutions.

    Step-1 feedback pads the start hand to ``(sum(goal)+f,)`` and gives the
    goal an extra bucket of value ``f``, for each ``f`` in
    ``0..max(divisors)-1``. Each ``f`` is its *own* packing problem --
    refining the goal reached under ``f=1`` says nothing about ``f=3``'s
    (different) goal -- so a hand is only ever compared against hands from
    the *same* ``f``.

    Depth advances one level at a time, in lock-step across every ``f``:
      1. Every ``f`` starts with a one-hand frontier (the padded start hand).
      2. At each depth, check every current frontier hand (across all ``f``)
         against its own goal; if any refine, the cheapest by
         ``(divsum, f)`` wins outright -- a solution at this depth always
         beats anything requiring more splits, so there is no reason to
         look deeper.
      3. Otherwise, ``_expand_frontier`` advances every ``f``'s frontier by
         one more split and the loop repeats, up to ``max_turns``.

    This is an incremental depth limit rather than a single search to a
    fixed ``max_turns``: once *any* ``f`` finds a solution at depth ``d``,
    the frontiers are never expanded to ``d+1`` -- for goals whose answer is
    shallower than ``max_turns``, this skips generating the (frequently much
    larger) unused deeper levels entirely.

    ``divisors`` is the inclusive upper limit N of the allowed divisor range;
    the solver may split using any divisor in ``2..N``. ``max_turns`` caps
    the number of splits searched.
    """
    divisor_set = _divisor_range(divisors)
    goal_t: Hand = tuple(sorted(goal, reverse=True))
    base_sum = sum(goal_t)

    goal_by_f: dict[int, Hand] = {
        f: tuple(sorted(goal_t + ((f,) if f else ()), reverse=True))
        for f in range(divisor_set[-1])}
    frontier_by_f: dict[int, Frontier] = {
        f: {(base_sum + f,): (0, [])} for f in goal_by_f}

    for depth in range(max_turns + 1):
        winners = sorted(
            (divsum, f, hand, path)
            for f, frontier in frontier_by_f.items()
            for hand, (divsum, path) in frontier.items()
            if refines(hand, goal_by_f[f]))
        if winners:
            divsum, f, hand, path = winners[0]
            if path and f:
                # The first move's group is (base_sum+f,) -- the padded
                # start hand. Re-render as the unpadded card with f promoted
                # into the move's feedback field so compact_solution shows
                # e.g. "(61+f2)/7" rather than "(63)/7".
                first_hand_after, (_orig, d0, piece0, _) = path[0]
                path = [(first_hand_after, ((base_sum,), d0, piece0, f))] + path[1:]
            return depth, f if f else None, path
        if depth == max_turns:
            return None
        frontier_by_f = {f: _expand_frontier(frontier, divisor_set)
                          for f, frontier in frontier_by_f.items()}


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
