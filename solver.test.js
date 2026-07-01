// Self-test: every case must solve to its expected (splits, divsum), or to
// null when `splits` is null. Run with:  node --test   (or:  npm test)
import test from "node:test";
import assert from "node:assert/strict";
import { solve, solutionCost, compactSolution, CASES } from "./solver.js";

for (const [i, c] of CASES.entries()) {
  test(`case ${i}: goal=[${c.goal}] divisors=2..${c.divisors}`, () => {
    const expected = c.splits === null ? null : [c.splits, c.divsum];
    const solution = solve(c.goal, 4, c.divisors);
    const got = solution === null ? null : solutionCost(solution);
    assert.deepEqual(
      got,
      expected,
      `expected ${JSON.stringify(expected)}, got ${JSON.stringify(got)}` +
        (solution ? `  ${compactSolution(solution)}` : ""),
    );
  });
}
