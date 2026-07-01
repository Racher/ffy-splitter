// Parser self-test against the real sample export. Run with:  node --test
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseProblems } from "./parser.js";
import { solve } from "./solver.js";

const csv = readFileSync(new URL("./sample-problem.csv", import.meta.url), "utf8");
const problems = parseProblems(csv);
const byName = Object.fromEntries(problems.map((p) => [p.name, p.goal]));
const sortDesc = (a) => [...a].sort((x, y) => y - x);

test("extracts the 5 split problems from the export", () => {
  assert.equal(problems.length, 5);
});

const expected = {
  "robotic-parts": [4, 3, 3],
  "organic-polymer": [9, 20],
  "ai-controller-circuit": [6, 18, 9, 20],
  "low-density-structure": [9, 18, 6, 8, 20],
  "medium-density-structure": [8, 6, 10, 1, 4],
};
for (const [name, goal] of Object.entries(expected)) {
  test(`goal multiset for ${name}`, () => {
    assert.deepEqual(sortDesc(byName[name]), sortDesc(goal));
  });
}

test("low-density-structure is exactly solver CASE 2", () => {
  assert.deepEqual(sortDesc(byName["low-density-structure"]), [20, 18, 9, 8, 6]);
});

test("plain (non-export) text yields no problems", () => {
  assert.deepEqual(parseProblems("8,6,16,25,8,17"), []);
});

test("every parsed problem solves within 4 turns, divisors 2..8", () => {
  for (const p of problems) {
    assert.ok(solve(p.goal, 4, 8) !== null, `${p.name} did not solve`);
  }
});
