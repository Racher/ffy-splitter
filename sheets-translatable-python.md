# Sheets-Translatable Python (STP) — Rules

A restricted Python dialect that translates mechanically and reversibly to a single
Google Sheets formula built from `LET`, `LAMBDA`, `REDUCE`, `SCAN`, `MAP`, `SORT`,
`FILTER`, `MATCH`, `MMULT`, `MINVERSE`, etc. Write and debug solvers in Python;
translate to a formula; optionally delete the source and recover it later from the
formula.

Normative keywords: MUST / MUST NOT / SHOULD.

---

## 1. Core model

- A program is a **pure expression DAG**. No mutation, no I/O, no side effects,
  no nondeterminism (volatile functions like `NOW`, `RAND` are forbidden).
- The only data types are **scalars** (float64, string, boolean) and
  **rectangular 2-D arrays of scalars**. There are no ints (Sheets numbers are
  doubles — integer keys beyond 2^53 are unsafe), no None, no dicts, no sets,
  no tuples, no nested lists, no objects.
- One top-level `def` ↔ one Sheets `LAMBDA` (usable inline or as a Named
  Function). Its parameters ↔ range/scalar arguments.
- The function body is a sequence of **single assignments** followed by one
  `return`. Each assignment ↔ one `LET` binding, in the same order (which MUST
  be a topological order of the DAG). This is SSA: every name is assigned
  exactly once; no reassignment, no augmented assignment, no tuple unpacking.

```python
def f(t):            #  =LAMBDA(t, LET(
    a = sort_(t, 1, True)     #    a, SORT(t, 1, TRUE),
    b = choosecols_(a, 2)     #    b, CHOOSECOLS(a, 2),
    return sum_(b)            #    SUM(b)))
```

## 2. The shim library is the bijection

All computation goes through a shim module (`sheetlib`) whose functions map
1:1 to Sheets functions and **copy the Sheets argument order and 1-based
indexing exactly**. In Python the shim is implemented over numpy (2-D object
or float arrays), so STP code runs and is testable with pytest. The translator
is then a syntax transform, not a compiler.

Naming convention: Sheets name, lowercased, with a trailing underscore
(avoids clobbering Python builtins like `filter`, `map`, `sorted`). The
translator holds one name table; anything not in the table is a translation
error.

| sheetlib | Sheets | Notes |
|---|---|---|
| `reduce_(init, seq, fn)` | `REDUCE` | fn = `lambda acc, x: ...`; acc may be an array |
| `scan_(init, seq, fn)` | `SCAN` | intermediate results |
| `map_(a, [b, ...], fn)` | `MAP` | elementwise, multi-array |
| `byrow_(a, fn)` / `bycol_(a, fn)` | `BYROW` / `BYCOL` | row/col aggregation |
| `makearray_(r, c, fn)` | `MAKEARRAY` | build when output size is known |
| `sequence_(r, c=1, start=1, step=1)` | `SEQUENCE` | index generator |
| `filter_(a, cond)` | `FILTER` | **errors when empty** — see §6 |
| `sort_(a, c1, asc1, ...)` | `SORT` | multi-key |
| `sortn_(a, n, mode, c, asc)` | `SORTN` | top-k = beam search |
| `unique_(a)` | `UNIQUE` | |
| `vstack_(...)` / `hstack_(...)` | `VSTACK` / `HSTACK` | append is copy, O(n) |
| `chooserows_(a, idx)` / `choosecols_(a, idx)` | `CHOOSEROWS` / `CHOOSECOLS` | idx may be an array → gather/permute |
| `index_(a, r, c)` | `INDEX` | 1-based |
| `rows_(a)` / `columns_(a)` | `ROWS` / `COLUMNS` | |
| `tocol_(a)` / `torow_(a)` / `wraprows_(a, n)` | `TOCOL` / `TOROW` / `WRAPROWS` | reshape |
| `match_` / `xmatch_` / `xlookup_` | `MATCH` / `XMATCH` / `XLOOKUP` | array search_key → array result |
| `mmult_(a, b)` / `minverse_(a)` / `transpose_(a)` | `MMULT` / `MINVERSE` / `TRANSPOSE` | numbers only; errors poison |
| `sum_`, `min_`, `max_`, `sumproduct_`, `countif_`, `sumif_`, `mod_`, `floor_`, `roundup_`, `abs_` | same | scalar aggregates / math |
| `a if c else b` | `IF` | c MUST be a scalar boolean; lazy in both languages — see §5 |
| `ifs_` / `iferror_` / `na_()` | `IFS` / `IFERROR` / `NA` | scalar conditions; `iferror_` fallback must be a cheap constant |
| `not_(x)` | `NOT` (elementwise via `MAP` or `=FALSE`) | see §5 booleans |
| `concat_(a, b)` / `textjoin_` / `split_` | `&` / `TEXTJOIN` / `SPLIT` | string escape hatch |
| `lambda p: expr` | `LAMBDA(p, expr)` | closures over LET names are fine both ways |

Helper `def`s below the top-level function translate to `LET`-bound lambdas
(`LET(helper, LAMBDA(x, ...), ...)`) in dependency order, or to Named Functions
when shared across formulas. Lambdas MUST NOT be recursive (Sheets `LAMBDA`
cannot reference itself).

**Deliberately excluded: `QUERY`.** It embeds a second language (breaks the
bijection without a second parser and a Python query engine), silently blanks
minority-type cells per column (destroys mixed payload/sentinel columns with
no error), and adds no expressive power over
`choosecols_`/`filter_`/`sort_`/`sortn_`/`unique_`/indicator-`mmult_`.
Permitted only at the input boundary: a QUERY cell preparing the raw data into
the clean `@param` input range, outside the round-trip guarantee. Revisit only
if a large group-by benchmarks materially faster in QUERY than in §7.4.

## 3. Forbidden Python

No `if`/`for`/`while` statements, no comprehensions, no slicing, no `try`, no
recursion, no classes, no imports other than `sheetlib`, no builtins other than
arithmetic operators and shim calls, no `and`/`or`/`not` keywords, no f-strings.
Conditionals are the native ternary `a if c else b` with a **scalar** boolean
condition (lazy, permitted as an expression); there is no elementwise `IF` in
the dialect — select with mask arithmetic or `map_` (§5); iteration is
`reduce_`/`scan_`/`map_`;
slicing is `chooserows_`/`choosecols_` with `sequence_`.

Operators (translated directly): `+ - * /`, `**` ↔ `^`, comparisons
`== != < <= > >=` ↔ `= <> < <= > >=`. Everything else must be a shim call.

## 4. Encoding data structures

| Python concept | STP encoding |
|---|---|
| dict | table: key column(s) + value columns; lookup via `xmatch_`/`xlookup_` |
| set | sorted deduped column (`unique_` after `sort_`) |
| tuple / record | fixed-width row; document column meaning in comments |
| list of records | table (rows) |
| priority queue | table kept sorted by priority; pop = row 1, push = `vstack_` + `sort_` |
| graph | edge list `[from, to, weight]` or dense adjacency matrix (enables `mmult_`) |
| memo dict | best-per-key table maintained by sort-dedupe (§7.2) |
| ragged / nested data | pad to rectangle with a sentinel, or serialize a row to a delimited string in one cell (`textjoin_`/`split_`) — last resort, hurts speed and reversibility |
| composite key | `concat_` with a separator that cannot occur in keys, or multi-key sort + row-index comparison |

## 5. Semantic gotchas (both sides must agree)

- **1-based indexing everywhere.** The shim is 1-based in Python too.
- **All numbers are doubles.** `mod_`/`floor_` on floats; beware 2^53.
- **Elementwise booleans:** `AND`/`OR` aggregate to a scalar in Sheets, so they
  are banned. Inside `filter_` conditions, elementwise AND = `*`, OR = `+`
  then `> 0`, inline (see lifting rules below); everywhere else booleans
  combine inside `map_` lambdas as scalar comparisons and ternaries. The shim
  implements `*`/`+` on booleans as 0/1 arithmetic to match.
- **String equality is case-insensitive in Sheets** (`=`); use `exact_` ↔
  `EXACT` for case-sensitive comparison. The shim's `==` on strings MUST mirror
  the case-insensitive behavior.
- **`IF` is scalar-only in this dialect**, and lazy in both languages
  (measured): only the taken branch evaluates, so guard idioms
  (`index_(t, 2, 1) if rows_(t) > 1 else fallback`) are correct as well as
  cheap. Canonical elementwise select is
  `map_(c, a, b, lambda ci, ai, bi: ai if ci else bi)`; mask arithmetic
  `c * a + (1 - c) * b` is an optimization only where array arithmetic is
  verified to broadcast (accumulator in step bodies, filter conditions).
  Banning array-`IF` also makes reversal unambiguous: every `IF` is the
  ternary.
- **Empty `FILTER` returns `#N/A`**, not an empty array — see the sentinel-row
  invariant in §6.
- **`ARRAYFORMULA` is banned.** Its lifting is per-parameter and
  signature-dependent (measured: it iterates `MATCH`'s scalar-role first
  parameter but preserves the range-role second parameter), so wrapping is not
  semantics-preserving and cannot be emitted mechanically. Explicit
  `MAP`/`LAMBDA` measured no slower. The translator never emits it; reversal
  rejects formulas containing it.
- **Implicit elementwise lifting exists in exactly one place: the `filter_`
  condition, written inline.** `FILTER` array-evaluates its condition argument
  (`FILTER(a, a <> 0)`), but a `LET`-bound condition does not lift (measured:
  `c, a <> 3` binds a scalar). Rule: comparison operators on arrays are legal
  only syntactically inside a `filter_` argument — anywhere else is a lint
  error; use `map_`. Elementwise AND/OR in filter predicates is `*`/`+`
  inline: `filter_(a, (a != 0) * (b < 3))`.
- **Everywhere else, elementwise work is explicit**: `map_` (multi-array for
  binary ops), `byrow_`/`bycol_`, `makearray_`. Array-key lookups do not lift
  (measured: `XMATCH` with an array search key does not) — wrap in `map_`.
  Bare operator broadcasting on arrays is verified only for arithmetic on the
  accumulator inside `SCAN`/`REDUCE` step bodies; do not rely on it in any
  other position without testing that exact context.
- Errors propagate like NaN and poison `MMULT`; contain them at the source with
  `iferror_`.
- Dates are numbers; blank cells coerce to 0 or "" depending on context — keep
  input ranges dense and typed.

## 6. The sentinel-row invariant

Every intermediate *table* carries one **sentinel row** (key = `"~~~"` or
similar, cost = `9e99`) so that `filter_` can never return empty, `sort_`
pushes it to the bottom, and dedupe keeps it harmlessly. Strip it only in the
final `return`. This one convention removes nearly all `iferror_` plumbing
from search loops.

## 7. Control-flow rewrites (named patterns)

### 7.1 `while` → bounded fixpoint
Replace unknown-bound loops with `reduce_` over `sequence_(MAX_ITERS)` where
the step function is a pass-through once done:

```python
def fixpoint(state0):
    step = lambda acc, i: acc if done(acc) else advance(acc)
    return reduce_(state0, sequence_(MAX_ITERS), step)
```

Wasted iterations after convergence are near-free: scalar `IF` short-circuits
(measured), so `advance` never runs and `acc` flows through uncopied.
Pick `MAX_ITERS` from problem bounds; if unknown, run once, inspect with
`scan_`, and raise it. If the loop needs several state variables, pack them
into one array (e.g. row 1 = metadata `[iter, done_flag, best_cost]`, rows 2+ =
data) — `REDUCE` carries exactly one accumulator.

### 7.2 Memoisation / Dijkstra → frontier + sort-dedupe-filter
The batch replacement for memo dicts and priority queues. State = table of
`[key..., cost, payload...]`. Each iteration:

1. **Expand**: cross-join frontier rows with all actions (§7.3), producing
   candidate rows.
2. **Merge**: `vstack_` candidates onto the settled table.
3. **Dedupe-best**: sort by `(key asc, cost asc)`, keep the first row per key
   (idiom below).
4. **Prune**: `filter_` out rows over budget / dominated; optionally `sortn_`
   to a beam width k (turns exact search into beam search when the state space
   explodes).
5. Repeat via §7.1 for depth `D` (this is your incremental-depth DFS).

Dedupe-best idiom — per-row first-occurrence lookup via `map_` (array-key
`XMATCH` does not lift, §5); rows that are their own first occurrence are the
minima after the sort. The comparison sits inline in the `filter_` condition,
the one sanctioned lifting context:

```python
def best_per_key(t):
    s = sort_(t, 1, True, 2, True)          # key asc, cost asc
    k = choosecols_(s, 1)
    first = map_(k, lambda ki: xmatch_(ki, k, 0))
    return filter_(s, sequence_(rows_(s)) == first)
```

```
=LAMBDA(t, LET(
  s, SORT(t, 1, TRUE, 2, TRUE),
  k, CHOOSECOLS(s, 1),
  first, MAP(k, LAMBDA(ki, XMATCH(ki, k, 0))),
  FILTER(s, SEQUENCE(ROWS(s)) = first)
))
```

### 7.3 Cross join (expand frontier × actions)
For tables A (n rows) and B (m rows), enumerate all n·m pairs by index
arithmetic:

```python
def cross(a, b):
    m = rows_(b)
    s = sequence_(rows_(a) * m)
    ai = map_(s, lambda x: roundup_(x / m))
    bi = map_(s, lambda x: mod_(x - 1, m) + 1)
    return hstack_(chooserows_(a, ai), chooserows_(b, bi))
```

(`roundup_`/`mod_` are scalar functions and don't lift — hence `map_`;
`chooserows_` accepts index arrays natively.)

### 7.4 Group-by aggregate via MMULT
An indicator matrix multiply beats a per-key loop:

```python
def group_sum(keys, vals):            # keys n×1, vals n×1
    u = unique_(keys)
    ind = makearray_(rows_(keys), rows_(u),
        lambda i, j: (index_(keys, i, 1) == index_(u, j, 1)) * 1)
    return hstack_(u, mmult_(transpose_(ind), vals))
```

(n·|u| lambda calls to build the indicator, then one `mmult_`; still beats a
per-key `sumif_` loop when |u| is large, and the indicator is reusable for
count/min/max variants.)

### 7.5 Linear solve (recipe/flow balance, factoriolab-style)
Square recipe matrix A, demand b: `x = mmult_(minverse_(A), b)`.
Rectangular → least squares: `mmult_(minverse_(mmult_(transpose_(A), A)), mmult_(transpose_(A), b))`.

### 7.6 Reachability / path counting
`reduce_` over `sequence_(depth)` with `acc = mmult_(acc, adj)`; clip to 0/1
with `map_(acc, lambda x: (x > 0) * 1)` for reachability.

### 7.7 Subset enumeration (small bin packing)
For n ≤ ~20 items, enumerate all masks and score them in one matrix multiply:

```python
def subset_weights(w):                       # w: n×1
    n = rows_(w)
    bits = makearray_(2 ** n, n,
        lambda m, j: mod_(floor_((m - 1) / 2 ** (j - 1)), 2))
    return mmult_(bits, w)                   # weight of every subset
```

Then `filter_`/`sortn_` for feasibility and optimum. For larger n, fall back
to the frontier pattern (§7.2) with `(capacity_left, cost)` keys.

## 8. Performance rules

### Empirical cost model (measured; mechanism inferred — re-verify on engine changes)

- The `REDUCE`/`SCAN` **accumulator is updated in place** (linear, single-
  consumer dataflow), so carrying a large table in `acc` is cheap and
  pass-through iterations (`acc if done else ...`) cost only the `done` test —
  scalar `IF` short-circuits, so the losing branch never executes and the
  winning `acc` is not copied.
- **Arrays passed as lambda arguments are reallocated on every call** — but
  only calls that actually execute; untaken scalar-`IF` branches evaluate
  nothing.
  Captured `LET` bindings are immutable shared references — no copy.
  Predictive rule: linear flow → mutate in place; argument passing → copy;
  capture → reference. (So `byrow_` copies a row per call: mild. Passing the
  whole frontier into a helper per iteration: fatal.)
- **Canonical hot loop**: iterate over an index sequence, never over the data;
  helpers take only `acc`, scalars, and indices, and reach big tables through
  closure (`chooserows_` on a captured table):

  ```
  LET(actions, <big static table>,
    REDUCE(init, SEQUENCE(depth), LAMBDA(acc, i, step(acc))))
  ```

- `SCAN` pads ragged accumulator widths out to a rectangle, and a final native
  `choosecols_` is cheap — so scratch/debug columns in the accumulator are
  fine; strip them at the end rather than contorting state to stay minimal.
- Ragged-width scaling (re-measured after an invalid first run): padding costs
  **linearly in padded area** (rows × max width) with a tiny constant
  (~10ns/cell — ~25% over a narrow control at 5000×100). Widening **late**
  costs ≈2× widening early at identical padded area — an extra re-layout pass
  when the buffer grows after committing narrow. Rule: establish maximum width
  at iteration 1 or in the init value; scratch columns are cheap but not free,
  so drop truly huge scratch blocks before the loop ends if they aren't needed
  in later iterations.
- Per-iteration **call overhead dominates array arithmetic**: a scalar
  `if_` + `index_` step measured ~2× slower than a 100-column elementwise add.
  But `map_`-with-lambda measured no slower than `ARRAYFORMULA`-lifted
  evaluation of scalar functions — lifting is a per-element loop internally,
  so there is no vectorized path being given up. Net rule: vectorized
  arithmetic on the accumulator is the fast path where available; for scalar
  functions, explicit `map_` is the default elementwise vehicle at no
  penalty.

### General rules

- The accumulator chain itself is not copied, but each step's `sort_` /
  `filter_` / `vstack_` results are freshly built arrays — per-iteration cost
  scales with table size, so dedupe/prune is still not optional; it is the
  performance model.
- Prefer whole-array ops (`mmult_`, indicator matrices, `sumproduct_`,
  `countif_`) over `map_` with a per-element lambda; prefer `makearray_` when
  the output size is known over growing with `vstack_`.
- Keep inputs on a separate tab; a single-cell `LET` formula recomputes wholly
  on any dependency edit, so isolate it from volatile sheet regions.
- Limits to design around: formula length (~50k chars — split into Named
  Functions), `LET` binding-pair caps, `LAMBDA` nesting depth, and total
  cell/compute budget. If a formula times out, lower `MAX_ITERS`/beam width or
  precompute static tables into a hidden range.

## 9. Translator and reversibility spec

Round-trip guarantee: `to_formula(to_python(F)) == F` and
`to_python(to_formula(P)) == canon(P)`, where `canon` is the canonical
formatter. Requirements:

1. **Canonical forms.** One `LET` binding per line ↔ one assignment per line;
   fixed operator spacing; names pass through unchanged (snake_case is legal in
   both). The name table in §2 is the entire vocabulary.
2. **Comments survive.** A Python comment line `# text` becomes an unused LET
   binding `note_N, "text"` (and back). Trailing comments attach to the
   preceding binding as `note_<name>, "text"`.
3. **Helpers.** Each helper `def` ↔ one `LET`-bound `LAMBDA` (inline) or one
   Named Function (if marked `# @named`), so a formula alone reconstructs the
   full module.
4. **Signature ↔ ranges.** Top-level parameters map positionally to the ranges
   passed at the call site; a `# @param name: A2:D100` comment records the
   binding so the deleted-source workflow keeps the wiring.
5. **No information outside the formula.** Anything the reverse translation
   needs MUST be encoded in the formula itself (names, notes, structure) —
   never in a side manifest.
6. **Testing.** Because sheetlib runs in Python, keep pytest cases with small
   fixtures. Two standing properties: (a) round-trip idempotence on every
   committed function; (b) paste-parity — translated formula over the same
   input range yields the same table (spot-check manually or via the Sheets
   API).

## 10. Workflow

1. Prototype freely in normal Python until the algorithm is right.
2. Port to STP: SSA it, swap data structures per §4, rewrite control flow per
   §7 (this is the step that was painful ad hoc — the patterns above are the
   checklist).
3. Run pytest on sheetlib fixtures.
4. `to_formula`, paste, verify parity.
5. Optionally delete the source; `to_python` recovers it from the cell.
