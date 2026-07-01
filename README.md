# split-solver

A solver for a small number puzzle. Given a target `GOAL` multiset, it searches
for the fewest turns that transform the starting `HAND` into a multiset that can
be "bin-filled with exact sums" into `GOAL`.

## The puzzle

The rules are parameterised by a divisor cap `N` (the solver's `divisors`
argument, default 3; the self-test cases use caps from 3 to 8).

- **Start:** `HAND = [sum(GOAL)]` (a single card).
- **Win:** `HAND` can be partitioned into `GOAL` — group `HAND`'s cards so each
  group sums to one element of `GOAL` (i.e. `HAND` refines `GOAL`).

Each turn:

1. Select a `CARD` (a value in `HAND`) for merging then splitting.
2. *(optional)* Choose a `feedback` value `f` in `0..N-1`; add `f` to the
   selected card, and also append `f` as a new bucket to `GOAL` (so `sum(HAND)`
   and `sum(GOAL)` stay equal, as they are throughout the puzzle).
3. *(optional)* Merge other cards from `HAND` onto the selected card.
4. Pick a divisor `d` in `2..N` with `d ∣ S` (where `S` is the merged value) and
   split: replace the merged card with `d` copies of `S / d`.

The winning tie-breakers are, in order:

1. fewest turns, then
2. smallest sum of the divisors used.

## What the solver actually searches

The search is exhaustive over its move set — level-synchronised over hand
multisets, deepening only after confirming no shallower solution exists — but
the move set itself is deliberately restricted to keep the state space small
(with the eventual spreadsheet port's performance in mind):

- a merge group (steps 1+3) is at most `MERGE_MAX = 2` cards, where the game
  allows any number;
- feedback (step 2) is only tried on the first turn.

So a position whose optimum genuinely needs a 3+-card merge or feedback after
turn 1 would be missed. In practice the restrictions haven't changed the
optimum on any tested case, and the solver is good enough for the problems it
was built for.

## Quick start

```bash
python solver.py
```

Runs the built-in self-test cases, printing `PASS`/`FAIL` per case. Exits
non-zero if any case regresses, so it doubles as a regression test.
Requires Python 3.10+.

For programmatic use, import `solve` from `solver.py`. Note that `divisors` is
the inclusive *cap* `N` of the range `2..N` (an int, not a collection), and it
also sets the feedback range to `0..N-1`. The signature, defaults, and output
format are documented inline in the source.

## Branch note: `spreadsheet-friendly`

On this branch the solver was rewritten so that every stage of the search is a
plain expand / sort / dedupe / filter pass over explicit tables — no
recursion-threaded caches, no "best so far" bound carried across iterations —
specifically so that a future port to a single Google Sheets formula is
mechanical rather than a redesign. The port itself has not started. See
`HANDOFF.md` for what changed, what's verified, and what's not done, and
`sheets-translatable-python.md` for the rules of the restricted Python dialect
("STP") the port would target.

## Files

| File | Purpose |
|------|---------|
| `solver.py` | the solver (engine + formatter + self-test `main()`) |
| `HANDOFF.md` | branch status: what changed in the algorithm, what's verified, what's not |
| `sheets-translatable-python.md` | rules for "STP", a restricted Python dialect that translates 1:1 to a Google Sheets formula |
| `README.md` | this file |
