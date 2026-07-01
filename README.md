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
> guarantee a globally perfect solution. See `solver.js` for what it actually
> searches and its current limits.

## Use it in the browser

It's static — just an HTML page and ES modules, no build step. Serve the folder
and open it (ES-module imports don't work over `file://`):

```bash
python -m http.server 8000      # or: npx serve .
# then open http://localhost:8000/
```

Paste the goal multiset as CSV into the Goal box, set the divisor cap, and Run.
You can also paste a full factory-planner export (see `sample-problem.csv`): the
page detects every item whose output is split among two or more consumers and
solves each as its own problem (goal = the consumer shares over a common
denominator).

Hosted build lives on GitHub Pages at `https://<user>.github.io/ffy-splitter/`.

## Command-line tests

The solver is a pure module (`solver.js`), so the self-test runs under Node with
no dependencies:

```bash
node --test        # or: npm test
```

Each of the pinned cases must solve to its expected split count and divisor sum;
the runner exits non-zero on any regression.

For programmatic use, `import { solve } from "./solver.js"`. Its signature,
defaults, and output format are documented inline in the source.

## Files

| File | Purpose |
|------|---------|
| `solver.js` | the solver engine + formatter (pure ES module, no DOM/Node deps) |
| `solver.test.js` | `node:test` self-test over the pinned cases |
| `parser.js` | turns a factory-planner CSV export into split problems (pure module) |
| `parser.test.js` | `node:test` checks the parser against `sample-problem.csv` |
| `sample-problem.csv` | an example export containing five split problems |
| `index.html` | the page (two text boxes + Run) |
| `app.js` | browser glue: reads inputs, calls the solver, writes the result |
| `package.json` | marks the package as ESM and wires `npm test` |
| `README.md` | this file |
