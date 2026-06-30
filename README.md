# split-solver

A solver for a small number puzzle. Given a target `GOAL` multiset, it searches
for the fewest turns that transform the starting `HAND` into a multiset that can
be "bin-filled with exact sums" into `GOAL`.

## The puzzle

- **Start:** `HAND = [sum(GOAL)]` (a single card).
- **Win:** `HAND` can be partitioned into `GOAL` — group `HAND`'s cards so each
  group sums to one element of `GOAL` (i.e. `HAND` refines `GOAL`).

Each turn:

1. Select a `CARD` (a value in `HAND`) for merging then splitting.
2. *(optional)* Choose a `feedback` value `f` in `0..7`; add `f` to the selected
   card, and also append `f` as a new bucket to `GOAL` (so `sum(HAND)` and
   `sum(GOAL)` stay equal, as they are throughout the puzzle).
3. *(optional)* Merge other cards from `HAND` onto the selected card.
4. Pick a divisor `d` in `2..8` with `d ∣ S` (where `S` is the merged value) and
   split: replace the merged card with `d` copies of `S / d`.

The winning tie-breakers are, in order:

1. fewest turns, then
2. smallest sum of the divisors used.

> The current solver applies a few compromises for tractability and does **not**
> guarantee a globally perfect solution. See `solver.py` for what it actually
> searches and its current limits.

## Quick start

```bash
python solver.py
```

Runs the built-in self-test cases, printing `PASS`/`FAIL` per case. Exits
non-zero if any case regresses, so it doubles as a regression test.

For programmatic use, import `solve` from `solver.py`. Its signature, defaults,
and output format are documented inline in the source.

## Files

| File | Purpose |
|------|---------|
| `solver.py` | the solver (engine + formatter + self-test `main()`) |
| `README.md` | this file |
