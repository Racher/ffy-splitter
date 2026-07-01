// Browser glue: read inputs, call the solver, write the result. The solver and
// the export parser are pure modules that know nothing about the DOM.
import { solve, compactSolution, solutionCost } from "./solver.js";
import { parseProblems } from "./parser.js";

const $ = (id) => document.getElementById(id);

// Parse a plain goal list: split on any run of commas/whitespace/newlines.
function parseCsv(text) {
  return text
    .split(/[\s,]+/)
    .filter((t) => t.length)
    .map(Number);
}

function formatSolution(goal, solution, divisors, turns) {
  const sortedGoal = [...goal].sort((a, b) => b - a).join(", ");
  if (solution === null) {
    return `goal     = [${sortedGoal}]\n` +
           `no solution within ${turns} turns (divisors 2..${divisors})`;
  }
  const [nSplits, divsum] = solutionCost(solution);
  const feedback = solution[1];
  return [
    `goal     = [${sortedGoal}]`,
    `splits   = ${nSplits}   divsum = ${divsum}   feedback = ${feedback ?? "none"}`,
    `solution = ${compactSolution(solution)}`,
  ].join("\n");
}

function run() {
  const out = $("out");
  const text = $("goal").value;
  const divisors = Number($("divisors").value);
  const turns = Number($("turns").value);

  if (!Number.isInteger(divisors) || divisors < 2) {
    out.value = "Divisor cap must be a whole number >= 2.";
    return;
  }
  if (!Number.isInteger(turns) || turns < 1) {
    out.value = "Max turns must be a whole number >= 1.";
    return;
  }

  const t0 = performance.now();

  // If the pasted text is a factory-planner export, solve every split problem.
  const problems = parseProblems(text);
  if (problems.length) {
    const blocks = problems.map((p) => {
      const solution = solve(p.goal, turns, divisors);
      return `# ${p.name}\n${formatSolution(p.goal, solution, divisors, turns)}`;
    });
    const ms = (performance.now() - t0).toFixed(1);
    out.value = blocks.join("\n\n") + `\n\n(${problems.length} problems, ${ms} ms)`;
    return;
  }

  // Otherwise treat it as a single plain goal list.
  const goal = parseCsv(text);
  if (!goal.length || goal.some((x) => !Number.isInteger(x) || x <= 0)) {
    out.value = "Enter a goal of positive whole numbers (CSV), or paste a problem export.";
    return;
  }
  const solution = solve(goal, turns, divisors);
  const ms = (performance.now() - t0).toFixed(1);
  out.value = `${formatSolution(goal, solution, divisors, turns)}\n\n(${ms} ms)`;
}

$("run").addEventListener("click", run);
$("goal").addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") run();
});
