# Hand-off: `spreadsheet-friendly` branch

## Status

Diverged from the JS translation on master. Parked here for now, not actively being pursued to completion.

## What changed in the algorithm

`solver.py`'s search was rewritten in three stages, each removing a
different kind of hidden state (a recursion-threaded cache, or a carried
"best so far") in favour of a list/sort/dedupe/filter shaped step:

1. **`refines()` (the win check).** Used to be recursive backtracking
   memoised on `(i, remaining_caps)`. Now: process GOAL's bins
   largest-capacity-first, holding a *set* of distinct "remaining hand"
   states; filling one bin expands every current state by every distinct
   sub-multiset summing to that bin's capacity and replaces it with the
   remainder, deduplicating the resulting states before the next bin. No
   cache — the per-bin dedupe collapses convergent branches the same way a
   memo would, just as a bulk step instead of one threaded through
   recursion.

2. **`solve()`'s outer feedback loop.** Step-1 feedback `f` pads the start
   hand and adds a bucket to GOAL, so each `f` is genuinely its own packing
   problem — a hand reached under one `f` is never compared to one reached
   under a different `f`. `solve` keeps one frontier per `f`, all starting
   at depth 0, each tagged with its own goal.

3. **Incremental depth limit.** Depth advances one level at a time, in
   lock-step across every `f`'s frontier: at each depth, every frontier is
   checked against its own goal before any frontier is expanded further.
   Once *any* `f` has a solution at depth `d`, no frontier is ever expanded
   to `d+1` — a solution at depth `d` always wins lexicographically over
   anything requiring more splits. This was a measured win, not just a
   cleanup: for goals whose true answer is shallower than `max_turns`, the
   previous fixed-depth version generated 10-15x more rows than needed,
   entirely wasted, since the deepest tree level could never win.

Net effect: nowhere in the core search is there a recursion-threaded cache
or a "best so far" bound carried across iterations — every stage is either
a plain expand-then-dedupe pass over the current frontier, or a sort/filter
over a small pooled set of candidates.

## What's verified

- All 5 self-test cases (`python solver.py`) still pass, with identical
  `(n_splits, divsum)` costs and traces as before any of this rewrite.
- Spot-checked against an independent naive recomputation of the same
  restricted search (every `f`, every hand, no dedup shortcuts) across
  60-80 randomized `(goal, divisors, max_turns)` combinations at two
  different points in the rewrite — zero mismatches either time. This is a
  regression check on the rewrite, not evidence of global optimality: the
  brute force shared the solver's move-set restrictions (`MERGE_MAX`,
  first-turn-only feedback).
- Roughly 2.3x faster overall on the 5 self-test cases after the
  incremental depth limit, versus the (still-correct, but wasteful)
  fixed-depth-per-`f` version that preceded it.

## What's not done

- **The actual Sheets port hasn't started.** Everything above is
  Python-side redesign meant to make a future port mechanical rather than a
  redesign — no spreadsheet exists yet.
- `sheets-translatable-python.md` is another iteration of contemplating and formalizing the topic
