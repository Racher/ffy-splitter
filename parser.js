// Problem-export parser — pure ES module (no DOM, no Node APIs).
//
// Turns a factory-planner CSV export into split problems the solver can take.
// Each item whose output is shared among >= 2 consumers is one problem; its
// goal multiset is the consumer shares scaled to a common denominator (so they
// sum to that denominator), reduced to lowest terms.
//
// parseProblems(text) -> [ { name, goal:number[] }, ... ]   (empty if not an export)

function gcd(a, b) {
  a = Math.abs(a);
  b = Math.abs(b);
  while (b) { [a, b] = [b, a % b]; }
  return a || 1;
}

function lcm(a, b) {
  return Math.abs((a / gcd(a, b)) * b);
}

function reduce(num, den) {
  const g = gcd(num, den);
  return { num: num / g, den: den / g };
}

// "9/29" | "0.4" | "3" -> { num, den } in lowest terms, or null if unparseable.
function parseRational(s) {
  s = s.trim().replace(/^=/, "");
  if (!s) return null;
  if (s.includes("/")) {
    const [a, b] = s.split("/");
    const num = Number(a), den = Number(b);
    if (!Number.isFinite(num) || !Number.isFinite(den) || den === 0) return null;
    return reduce(num, den);
  }
  if (s.includes(".")) {
    const den = 10 ** (s.split(".")[1].length);
    const num = Math.round(Number(s) * den);
    if (!Number.isFinite(num)) return null;
    return reduce(num, den);
  }
  const num = Number(s);
  if (!Number.isFinite(num)) return null;
  return { num, den: 1 };
}

// "consumer-name:9/29" -> rational share, or null.
function parseShare(entry) {
  entry = entry.trim();
  if (!entry) return null;
  const idx = entry.lastIndexOf(":");
  return parseRational(idx === -1 ? entry : entry.slice(idx + 1));
}

// [shares] -> integer numerators summing to the common denominator, reduced.
function sharesToGoal(shares) {
  let denom = 1;
  for (const s of shares) denom = lcm(denom, s.den);
  let nums = shares.map((s) => s.num * (denom / s.den));
  const g = nums.reduce((acc, x) => gcd(acc, x), 0);
  nums = nums.map((x) => x / g);
  if (nums.some((x) => !Number.isInteger(x) || x <= 0)) return null;
  return nums;
}

// Minimal RFC4180-style CSV: comma-separated fields, double-quoted fields may
// contain commas/newlines, "" is an escaped quote. Returns rows of string cells.
export function parseCsvRows(text) {
  const rows = [];
  let row = [];
  let field = "";
  let inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i++; }
        else inQuotes = false;
      } else field += ch;
      continue;
    }
    if (ch === '"') inQuotes = true;
    else if (ch === ",") { row.push(field); field = ""; }
    else if (ch === "\n") { row.push(field); rows.push(row); row = []; field = ""; }
    else if (ch !== "\r") field += ch;
  }
  row.push(field);
  rows.push(row);
  return rows.filter((r) => !(r.length === 1 && r[0].trim() === ""));
}

export function parseProblems(text) {
  const rows = parseCsvRows(text);

  // Locate the header row by its "Targets" column; bail if there isn't one.
  let headerIdx = -1, itemIdx = 0, targetsIdx = -1;
  for (let r = 0; r < rows.length; r++) {
    const cols = rows[r].map((c) => c.trim());
    const ti = cols.indexOf("Targets");
    if (ti !== -1) {
      headerIdx = r;
      targetsIdx = ti;
      const ii = cols.indexOf("Item");
      itemIdx = ii === -1 ? 0 : ii;
      break;
    }
  }
  if (headerIdx === -1) return [];

  const problems = [];
  for (let r = headerIdx + 1; r < rows.length; r++) {
    const cols = rows[r];
    const name = (cols[itemIdx] || "").trim();
    const targets = (cols[targetsIdx] || "").trim();
    if (!targets) continue;
    const shares = targets.split(",").map(parseShare).filter((s) => s !== null);
    if (shares.length < 2) continue;              // one consumer => no split
    const goal = sharesToGoal(shares);
    if (goal) problems.push({ name, goal });
  }
  return problems;
}
