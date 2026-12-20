// Runs a LeetCode-style JavaScript solution against test inputs.
// Usage: node harness.js job.json   (same job format as harness.py)
'use strict';
const fs = require('fs');
const vm = require('vm');
const util = require('util');

const MARKER = '@@CODEGRIND_RESULT@@';
const MAX_STDOUT = 10000;
const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const { meta, code, inputs } = job;

function ListNode(val, next) { this.val = val === undefined ? 0 : val; this.next = next === undefined ? null : next; }
function TreeNode(val, left, right) {
  this.val = val === undefined ? 0 : val;
  this.left = left === undefined ? null : left;
  this.right = right === undefined ? null : right;
}

const buildList = vals => { const head = new ListNode(); let cur = head; for (const v of vals || []) { cur.next = new ListNode(v); cur = cur.next; } return head.next; };
const toList = node => {
  const out = [];
  while (node) { out.push(node.val); node = node.next; if (out.length > 200000) throw new Error('Linked list output looks cyclic (over 200000 nodes)'); }
  return out;
};
const buildTree = vals => {
  if (!vals || !vals.length || vals[0] === null) return null;
  const root = new TreeNode(vals[0]); const q = [root]; let i = 1;
  for (let k = 0; k < q.length && i < vals.length; k++) {
    const n = q[k];
    if (vals[i] !== null && vals[i] !== undefined) { n.left = new TreeNode(vals[i]); q.push(n.left); } i++;
    if (i < vals.length && vals[i] !== null) { n.right = new TreeNode(vals[i]); q.push(n.right); } i++;
  }
  return root;
};
const treeToList = root => {
  if (!root) return [];
  const out = [], q = [root];
  for (let k = 0; k < q.length; k++) {
    const n = q[k];
    if (!n) { out.push(null); continue; }
    out.push(n.val); q.push(n.left || null); q.push(n.right || null);
  }
  while (out.length && out[out.length - 1] === null) out.pop();
  return out;
};

const isColl = (t, w) => t === `${w}[]` || t === `list<${w}>`;
function toArg(v, t) {
  t = (t || '').trim();
  if (t === 'ListNode') return buildList(v);
  if (t === 'TreeNode') return buildTree(v);
  if (isColl(t, 'ListNode')) return v.map(buildList);
  if (isColl(t, 'TreeNode')) return v.map(buildTree);
  return v;
}
function plain(v) {
  if (v === undefined) return null;
  if (v instanceof ListNode) return toList(v);
  if (v instanceof TreeNode) return treeToList(v);
  if (Array.isArray(v)) return v.map(plain);
  if (util.types.isSet(v)) return [...v].map(plain);
  if (util.types.isMap(v)) return Object.fromEntries([...v].map(([k, x]) => [String(k), plain(x)]));
  if (typeof v === 'bigint') return Number(v);
  if (v && typeof v === 'object') {
    if ('val' in v && 'next' in v) return toList(v);
    if ('val' in v && ('left' in v || 'right' in v)) return treeToList(v);
    const o = {}; for (const k of Object.keys(v)) o[k] = plain(v[k]); return o;
  }
  return v;
}

function unsupportedType() {
  let types = [];
  if (meta.classname) {
    types = (meta.constructor && meta.constructor.params || []).map(p => p.type);
    for (const m of meta.methods || []) types.push(...(m.params || []).map(p => p.type), (m.return || {}).type);
  } else {
    types = (meta.params || []).map(p => p.type).concat([(meta.return || {}).type]);
  }
  for (const t of types) {
    const bare = String(t || '').replace('[]', '').replace('list<', '').replace('>', '');
    if (bare.endsWith('Node') && bare !== 'ListNode' && bare !== 'TreeNode') return t;
  }
  return null;
}

function parseLines(text, n) {
  const lines = String(text).replace(/\r/g, '').split('\n');
  while (lines.length > n && lines[lines.length - 1].trim() === '') lines.pop();
  if (lines.length < n) throw new Error(`Expected ${n} input line(s), got ${lines.length}`);
  return lines.slice(0, n).map((l, i) => {
    try { return JSON.parse(l); } catch { throw new Error(`Input line ${i + 1} is not valid: ${l.slice(0, 80)}`); }
  });
}

function errText(e) {
  if (!(e instanceof Object) || !e.stack) return String(e);
  const lines = String(e.stack).split('\n');
  const head = lines[0];
  const frames = lines.filter(l => l.includes('solution.js')).slice(0, 6)
    .map(l => l.replace(/\(?solution\.js:(\d+):(\d+)\)?/, 'line $1:$2').trim());
  return head + (frames.length ? '\n  ' + frames.join('\n  ') : '');
}

let stdoutBuf = [];
const fmt = args => args.map(a => typeof a === 'string' ? a : util.inspect(a, { depth: 4, breakLength: Infinity })).join(' ');
const sandboxConsole = {};
for (const k of ['log', 'info', 'warn', 'error', 'debug']) sandboxConsole[k] = (...a) => stdoutBuf.push(fmt(a));
// Minimal stand-ins for @datastructures-js/priority-queue, which LeetCode preloads for JavaScript.
class PriorityQueue {
  constructor(compare, values) {
    if (compare && typeof compare === 'object' && !Array.isArray(compare)) compare = compare.compare;
    this._cmp = compare || ((a, b) => (a < b ? -1 : a > b ? 1 : 0)); this._h = [];
    for (const v of values || []) this.enqueue(v);
  }
  size() { return this._h.length; }
  isEmpty() { return this._h.length === 0; }
  front() { return this._h.length ? this._h[0] : null; }
  enqueue(v) {
    const h = this._h; h.push(v); let i = h.length - 1;
    while (i > 0) { const p = (i - 1) >> 1; if (this._cmp(h[i], h[p]) >= 0) break; [h[i], h[p]] = [h[p], h[i]]; i = p; }
    return this;
  }
  push(v) { return this.enqueue(v); }
  dequeue() {
    const h = this._h; if (!h.length) return null; const top = h[0]; const last = h.pop();
    if (h.length) {
      h[0] = last; let i = 0;
      for (;;) {
        const l = 2 * i + 1, r = l + 1; let m = i;
        if (l < h.length && this._cmp(h[l], h[m]) < 0) m = l;
        if (r < h.length && this._cmp(h[r], h[m]) < 0) m = r;
        if (m === i) break; [h[i], h[m]] = [h[m], h[i]]; i = m;
      }
    }
    return top;
  }
  pop() { return this.dequeue(); }
  toArray() { return [...this._h].sort(this._cmp); }
  clear() { this._h = []; }
}
const keyed = (opt, sign) => {
  const get = typeof opt === 'function' ? opt : opt && opt.priority ? opt.priority : (x => x);
  return (a, b) => sign * (get(a) - get(b) || (get(a) < get(b) ? -1 : get(a) > get(b) ? 1 : 0));
};
class MinPriorityQueue extends PriorityQueue { constructor(opt, values) { super(keyed(opt, 1), values); } }
class MaxPriorityQueue extends PriorityQueue { constructor(opt, values) { super(keyed(opt, -1), values); } }

const ctx = vm.createContext({ console: sandboxConsole, ListNode, TreeNode, PriorityQueue, MinPriorityQueue, MaxPriorityQueue });

const lookup = name => {
  if (!/^[A-Za-z_$][\w$]*$/.test(name)) return undefined;
  return vm.runInContext(`typeof ${name} === 'undefined' ? undefined : ${name}`, ctx);
};

function runOne(raw) {
  if (meta.classname) {
    const [ops, args] = parseLines(raw, 2);
    const Cls = lookup(meta.classname);
    if (typeof Cls !== 'function') throw new Error(`${meta.classname} is not defined`);
    const methods = Object.fromEntries((meta.methods || []).map(m => [m.name, m]));
    const ctorParams = (meta.constructor && meta.constructor.params) || [];
    let obj = null; const out = [];
    ops.forEach((op, i) => {
      const a = args[i] || [];
      if (obj === null) { obj = new Cls(...a.map((v, j) => toArg(v, (ctorParams[j] || {}).type))); out.push(null); return; }
      const m = methods[op] || {};
      if (typeof obj[op] !== 'function') throw new Error(`${meta.classname}.${op} is not a function`);
      out.push(plain(obj[op](...a.map((v, j) => toArg(v, ((m.params || [])[j] || {}).type)))));
    });
    return out;
  }
  const params = meta.params || [];
  const vals = parseLines(raw, params.length);
  const args = vals.map((v, i) => toArg(v, params[i].type));
  const fn = lookup(meta.name);
  if (typeof fn !== 'function') throw new Error(`Could not find function ${meta.name}(). Keep the function name from the starter code.`);
  let res = fn(...args);
  const idx = meta.output && meta.output.paramindex;
  if (idx !== undefined && idx !== null) res = args[idx];
  return plain(res);
}

function main() {
  const result = { results: [] };
  const bad = unsupportedType();
  if (bad) { result.compileError = `The local runner cannot build the custom type "${bad}" this problem uses.`; return result; }
  try {
    new vm.Script(code, { filename: 'solution.js' });
  } catch (e) {
    const m = String(e.stack || '').match(/solution\.js:(\d+)/);
    result.compileError = `${e.name}: ${e.message}${m ? `\n  Line ${m[1]}` : ''}`;
    return result;
  }
  try { vm.runInContext(code, ctx, { filename: 'solution.js', timeout: 8000 }); }
  catch (e) { result.compileError = errText(e); return result; }

  for (const raw of inputs) {
    stdoutBuf = [];
    const r = {}; const t0 = process.hrtime.bigint();
    try { r.output = runOne(raw); }
    catch (e) { r.error = e instanceof RangeError && /call stack/.test(e.message) ? 'RangeError: Maximum call stack size exceeded' : errText(e); }
    r.ms = Math.round(Number(process.hrtime.bigint() - t0) / 1e4) / 100;
    r.stdout = stdoutBuf.join('\n').slice(0, MAX_STDOUT);
    result.results.push(r);
  }
  return result;
}

let res;
try { res = main(); } catch (e) { res = { compileError: 'Runner error: ' + (e && e.message) }; }
process.stdout.write('\n' + MARKER + JSON.stringify(res));
