"""Judge support for compiled languages: C, C++, C# and Rust.

For each run we generate a driver program around the user's code. The test
inputs are parsed here (in Python) and written into the driver as typed
literals, so no language needs its own JSON parser. The driver calls the
solution for every test case and prints:

    @@CG_BEGIN <k>@@
    ...anything the user printed...
    @@CG_END <k>@@{"ms": <float>, "output": <json>}   or   {"ms": ..., "error": "..."}

run() compiles, executes and returns the same shape as runner/harness.py:
{"results": [{"output"|"error", "ms", "stdout"}, ...]} or {"compileError": str}.
"""
import json, os, re, shutil, signal, subprocess, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, 'cache')
LANGS = ('c', 'cpp', 'csharp', 'rust', 'java')
SNIPPET_KEY = {'c': 'c', 'cpp': 'cpp', 'csharp': 'csharp', 'rust': 'rust', 'java': 'java'}
COMPILE_TIMEOUT = 90
RUN_TIMEOUT = 10
MAX_STDOUT = 10_000
BASES = {'integer', 'long', 'double', 'boolean', 'string', 'character', 'void', 'ListNode', 'TreeNode'}
INT_MIN, LLONG_MIN = -2 ** 31, -2 ** 63


class Unsupported(Exception):
    pass


# ------------------------------------------------------------------ types
def ptype(t):
    """'list<integer[]>' -> ('list', ('arr', ('base', 'integer')))"""
    t = (t or '').strip()
    if t.endswith('[]'):
        return ('arr', ptype(t[:-2]))
    m = re.fullmatch(r'list<(.+)>', t)
    if m:
        return ('list', ptype(m.group(1)))
    if t in BASES:
        return ('base', t)
    raise Unsupported(f'type "{t}"')


def is_seq(T):
    return T[0] in ('arr', 'list')


def depth(T):
    return 1 + depth(T[1]) if is_seq(T) else 0


def leaf(T):
    return leaf(T[1]) if is_seq(T) else T[1]


def snake(name):
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', name).lower()


def split_top(s, sep=','):
    """Split on sep, ignoring separators nested in <>, (), []."""
    out, d, cur = [], 0, ''
    for ch in s:
        if ch in '<([':
            d += 1
        elif ch in '>)]':
            d -= 1
        if ch == sep and d == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return [x.strip() for x in out]


def parse_inputs(meta, raw):
    lines = raw.replace('\r', '').split('\n')
    n = 2 if 'classname' in meta else len(meta.get('params', []))
    while len(lines) > n and not lines[-1].strip():
        lines.pop()
    if len(lines) < n:
        raise ValueError(f'Expected {n} input line(s), got {len(lines)}')
    vals = []
    for i, line in enumerate(lines[:n]):
        try:
            vals.append(json.loads(line))
        except ValueError:
            raise ValueError(f'Input line {i + 1} is not valid: {line[:80]!r}')
    return vals


def c_escape_bytes(s):
    out = []
    for b in str(s).encode('utf-8'):
        c = chr(b)
        out.append(c if 32 <= b < 127 and c not in '"\\?' else '\\%03o' % b)
    return '"' + ''.join(out) + '"'


def c_char(ch):
    ch = str(ch)
    if len(ch) != 1:
        raise ValueError(f'Expected a single character, got {ch!r}')
    b = ch.encode('utf-8')
    if len(b) == 1 and 32 <= b[0] < 127 and ch not in "'\\":
        return f"'{ch}'"
    return "'\\%03o'" % b[0]


def num(v, kind):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f'Expected a number, got {json.dumps(v)}')
    if kind == 'double':
        r = repr(float(v))
        if r in ('inf', '-inf', 'nan'):
            raise ValueError('Infinite values are not supported')
        return r
    if v != int(v):
        raise ValueError(f'Expected an integer, got {v}')
    return str(int(v))


# ================================================================== C++
CPP_PRELUDE = r'''#include "cg.h"
using namespace std;
struct ListNode { int val; ListNode *next; ListNode() : val(0), next(nullptr) {} ListNode(int x) : val(x), next(nullptr) {} ListNode(int x, ListNode *next) : val(x), next(next) {} };
struct TreeNode { int val; TreeNode *left; TreeNode *right; TreeNode() : val(0), left(nullptr), right(nullptr) {} TreeNode(int x) : val(x), left(nullptr), right(nullptr) {} TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {} };
'''

CPP_DRIVER_HEAD = r'''
static ListNode* _cgL(const vector<int>& v) { ListNode d; ListNode* c = &d; for (int x : v) { c->next = new ListNode(x); c = c->next; } return d.next; }
static TreeNode* _cgT(const vector<optional<int>>& v) {
  if (v.empty() || !v[0]) return nullptr;
  TreeNode* root = new TreeNode(*v[0]); deque<TreeNode*> q{root}; size_t i = 1;
  while (!q.empty() && i < v.size()) {
    TreeNode* n = q.front(); q.pop_front();
    if (i < v.size() && v[i]) { n->left = new TreeNode(*v[i]); q.push_back(n->left); } i++;
    if (i < v.size() && v[i]) { n->right = new TreeNode(*v[i]); q.push_back(n->right); } i++;
  }
  return root;
}
static string _cgE(const string& s) {
  string o = "\""; for (unsigned char c : s) { switch (c) { case '"': o += "\\\""; break; case '\\': o += "\\\\"; break;
    case '\n': o += "\\n"; break; case '\r': o += "\\r"; break; case '\t': o += "\\t"; break;
    default: if (c < 0x20) { char b[8]; snprintf(b, 8, "\\u%04x", c); o += b; } else o += (char)c; } }
  return o + "\"";
}
static string _cgJ(int x) { return to_string(x); }
static string _cgJ(long x) { return to_string(x); }
static string _cgJ(long long x) { return to_string(x); }
static string _cgJ(unsigned x) { return to_string(x); }
static string _cgJ(unsigned long x) { return to_string(x); }
static string _cgJ(unsigned long long x) { return to_string(x); }
static string _cgJ(double x) { if (std::isnan(x) || std::isinf(x)) return "null"; ostringstream o; o << setprecision(15) << x; return o.str(); }
static string _cgJ(float x) { return _cgJ((double)x); }
static string _cgJ(bool x) { return x ? "true" : "false"; }
static string _cgJ(char c) { return _cgE(string(1, c)); }
static string _cgJ(const string& s) { return _cgE(s); }
static string _cgJ(const char* s) { return s ? _cgE(s) : "null"; }
static string _cgJ(ListNode* h) { string o = "["; int n = 0; for (; h; h = h->next) { if (n++) o += ","; o += to_string(h->val); if (n > 200000) throw runtime_error("linked list output looks cyclic"); } return o + "]"; }
static string _cgJ(TreeNode* r) {
  if (!r) return "[]"; vector<string> out; deque<TreeNode*> q{r};
  while (!q.empty()) { TreeNode* n = q.front(); q.pop_front(); if (!n) { out.push_back("null"); continue; } out.push_back(to_string(n->val)); q.push_back(n->left); q.push_back(n->right); }
  while (!out.empty() && out.back() == "null") out.pop_back();
  string o = "["; for (size_t i = 0; i < out.size(); i++) { if (i) o += ","; o += out[i]; } return o + "]";
}
template <class T> static string _cgJ(const vector<T>& v) { string o = "["; bool f = true; for (const auto& x : v) { if (!f) o += ","; f = false; o += _cgJ(x); } return o + "]"; }
static void _cgBegin(int k) { cout.flush(); fflush(stdout); printf("\n@@CG_BEGIN %d@@\n", k); fflush(stdout); }
static void _cgEnd(int k, const string& o, const string& e, chrono::steady_clock::time_point t0) {
  double ms = chrono::duration<double, milli>(chrono::steady_clock::now() - t0).count();
  cout.flush(); fflush(stdout);
  string body = e.empty() ? "\"output\":" + o : "\"error\":" + _cgE(e);
  printf("\n@@CG_END %d@@{\"ms\":%.3f,%s}\n", k, ms, body.c_str()); fflush(stdout);
}
#define _CG_CASE(K, ...) { _cgBegin(K); auto _t0 = chrono::steady_clock::now(); string _o, _e; \
  try { __VA_ARGS__ } catch (const exception& ex) { _e = string("Exception: ") + ex.what(); } catch (...) { _e = "Unknown exception thrown"; } \
  _cgEnd(K, _o, _e, _t0); }
'''


def cpp_type(T):
    if is_seq(T):
        return f'vector<{cpp_type(T[1])}>'
    return {'integer': 'int', 'long': 'long long', 'double': 'double', 'boolean': 'bool', 'string': 'string',
            'character': 'char', 'ListNode': 'ListNode*', 'TreeNode': 'TreeNode*'}[T[1]]


def cpp_lit(v, T):
    if is_seq(T):
        if not isinstance(v, list):
            raise ValueError(f'Expected a list, got {json.dumps(v)}')
        return f'{cpp_type(T)}{{{", ".join(cpp_lit(x, T[1]) for x in v)}}}'
    b = T[1]
    if b == 'integer':
        return 'INT_MIN' if v == INT_MIN else num(v, b)
    if b == 'long':
        return 'LLONG_MIN' if v == LLONG_MIN else num(v, b) + 'LL'
    if b == 'double':
        return num(v, b)
    if b == 'boolean':
        return 'true' if v else 'false'
    if b == 'string':
        return f'string({c_escape_bytes(v)})'
    if b == 'character':
        return c_char(v)
    if b == 'ListNode':
        return f'_cgL(vector<int>{{{", ".join(cpp_lit(x, ("base", "integer")) for x in (v or []))}}})'
    if b == 'TreeNode':
        return f'_cgT(vector<optional<int>>{{{", ".join("nullopt" if x is None else cpp_lit(x, ("base", "integer")) for x in (v or []))}}})'
    raise Unsupported(b)


def cpp_args(values, params):
    decls, names = [], []
    for i, (v, p) in enumerate(zip(values, params)):
        T = ptype(p.get('type'))
        decls.append(f'{cpp_type(T)} _a{i} = {cpp_lit(v, T)};')
        names.append(f'_a{i}')
    return ' '.join(decls), ', '.join(names)


def gen_cpp(meta, snippet, cases):
    out = []
    for k, vals in cases:
        if 'classname' in meta:
            body = gen_cpp_design(meta, vals)
        else:
            decls, args = cpp_args(vals, meta['params'])
            ret = meta.get('return', {}).get('type', 'void')
            idx = (meta.get('output') or {}).get('paramindex')
            call = f'_s.{meta["name"]}({args})'
            if idx is not None:
                body = f'{decls} Solution _s; {call}; _o = _cgJ(_a{idx});'
            elif ret == 'void':
                body = f'{decls} Solution _s; {call}; _o = "null";'
            else:
                body = f'{decls} Solution _s; auto _r = {call}; _o = _cgJ(_r);'
        out.append(f'  _CG_CASE({k}, {body})')
    return 'int main() {\n' + '\n'.join(out) + '\n  return 0;\n}\n'


def gen_cpp_design(meta, vals):
    ops, args = vals
    cls = meta['classname']
    methods = {m['name']: m for m in meta.get('methods', [])}
    parts = [f'{cls}* _obj = nullptr; vector<string> _out;']
    for j, (op, a) in enumerate(zip(ops, args)):
        if j == 0:
            decls, names = cpp_args(a, meta.get('constructor', {}).get('params', []))
            parts.append(f'{{ {decls} _obj = new {cls}({names}); _out.push_back("null"); }}')
            continue
        m = methods.get(op)
        if not m:
            raise ValueError(f'Unknown operation "{op}"')
        decls, names = cpp_args(a, m.get('params', []))
        if m.get('return', {}).get('type', 'void') == 'void':
            parts.append(f'{{ {decls} _obj->{op}({names}); _out.push_back("null"); }}')
        else:
            parts.append(f'{{ {decls} _out.push_back(_cgJ(_obj->{op}({names}))); }}')
    parts.append('{ string _t = "["; for (size_t _i = 0; _i < _out.size(); _i++) { if (_i) _t += ","; _t += _out[_i]; } _o = _t + "]"; }')
    return ' '.join(parts)


_pch_lock = threading.Lock()


def cpp_pch_dir(gpp):
    """Precompile <bits/stdc++.h> once (cuts each compile from ~2s to under 1s)."""
    d = os.path.join(CACHE, 'pch')
    gch = os.path.join(d, 'cg.h.gch')
    with _pch_lock:
        if not os.path.exists(os.path.join(d, 'cg.h')):
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, 'cg.h'), 'w') as f:
                f.write('#include <bits/stdc++.h>\n')
        if not os.path.exists(gch):
            run_proc([gpp, '-std=c++17', '-O2', '-x', 'c++-header', '-o', gch, os.path.join(d, 'cg.h')], COMPILE_TIMEOUT, d)
    return d


# ================================================================== C
C_PRELUDE = r'''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <limits.h>
#include <math.h>
#include <ctype.h>
#include <stdint.h>
#include <time.h>
struct ListNode { int val; struct ListNode *next; };
struct TreeNode { int val; struct TreeNode *left; struct TreeNode *right; };
'''

C_DRIVER_HEAD = r'''
static char* _cg_b; static size_t _cg_n, _cg_cap;
static void _cg_put(const char* s) { size_t l = strlen(s); if (_cg_n + l + 1 > _cg_cap) { _cg_cap = (_cg_n + l + 1) * 2; _cg_b = (char*)realloc(_cg_b, _cg_cap); } memcpy(_cg_b + _cg_n, s, l + 1); _cg_n += l; }
static void _cg_int(long long x) { char t[32]; snprintf(t, 32, "%lld", x); _cg_put(t); }
static void _cg_dbl(double x) { char t[64]; if (isnan(x) || isinf(x)) { _cg_put("null"); return; } snprintf(t, 64, "%.15g", x); _cg_put(t); }
static void _cg_bool(bool x) { _cg_put(x ? "true" : "false"); }
static void _cg_str(const char* s) {
  if (!s) { _cg_put("null"); return; }
  _cg_put("\""); char t[8];
  for (const unsigned char* p = (const unsigned char*)s; *p; p++) {
    if (*p == '"') _cg_put("\\\""); else if (*p == '\\') _cg_put("\\\\"); else if (*p == '\n') _cg_put("\\n");
    else if (*p < 0x20) { snprintf(t, 8, "\\u%04x", *p); _cg_put(t); } else { t[0] = (char)*p; t[1] = 0; _cg_put(t); }
  }
  _cg_put("\"");
}
static void _cg_chr(char c) { char t[2] = {c, 0}; _cg_str(t); }
static struct ListNode* _cg_L(int* v, int n) { struct ListNode d; d.next = NULL; struct ListNode* c = &d; for (int i = 0; i < n; i++) { c->next = (struct ListNode*)calloc(1, sizeof(struct ListNode)); c = c->next; c->val = v[i]; } return d.next; }
static struct TreeNode* _cg_T(int* v, bool* has, int n) {
  if (n == 0 || !has[0]) return NULL;
  struct TreeNode** q = (struct TreeNode**)malloc(sizeof(void*) * (n + 1)); int qh = 0, qt = 0, i = 1;
  struct TreeNode* root = (struct TreeNode*)calloc(1, sizeof(struct TreeNode)); root->val = v[0]; q[qt++] = root;
  while (qh < qt && i < n) {
    struct TreeNode* x = q[qh++];
    if (i < n && has[i]) { x->left = (struct TreeNode*)calloc(1, sizeof(struct TreeNode)); x->left->val = v[i]; q[qt++] = x->left; } i++;
    if (i < n && has[i]) { x->right = (struct TreeNode*)calloc(1, sizeof(struct TreeNode)); x->right->val = v[i]; q[qt++] = x->right; } i++;
  }
  free(q); return root;
}
static void _cg_list(struct ListNode* h) { _cg_put("["); int n = 0; for (; h; h = h->next) { if (n++) _cg_put(","); _cg_int(h->val); if (n > 200000) break; } _cg_put("]"); }
static void _cg_tree(struct TreeNode* r) {
  if (!r) { _cg_put("[]"); return; }
  size_t cap = 64, qh = 0, qt = 0; struct TreeNode** q = (struct TreeNode**)malloc(sizeof(void*) * cap); q[qt++] = r;
  long last = -1; size_t cnt = 0; char** parts = NULL; (void)parts;
  /* first pass: collect BFS order with NULLs */
  while (qh < qt) { struct TreeNode* x = q[qh++]; if (x) { if (qt + 2 > cap) { cap *= 2; q = (struct TreeNode**)realloc(q, sizeof(void*) * cap); } q[qt++] = x->left; q[qt++] = x->right; } }
  for (size_t i = 0; i < qt; i++) if (q[i]) last = (long)i;
  _cg_put("[");
  for (long i = 0; i <= last; i++) { if (i) _cg_put(","); if (q[i]) _cg_int(q[i]->val); else _cg_put("null"); cnt++; }
  _cg_put("]"); free(q);
}
static void _cg_begin(int k) { fflush(stdout); printf("\n@@CG_BEGIN %d@@\n", k); fflush(stdout); _cg_n = 0; _cg_put(""); }
static void _cg_end(int k, clock_t t0) { double ms = (double)(clock() - t0) * 1000.0 / CLOCKS_PER_SEC; fflush(stdout); printf("\n@@CG_END %d@@{\"ms\":%.3f,\"output\":%s}\n", k, ms, _cg_b); fflush(stdout); }
'''

C_SCALAR = {'integer': 'int', 'long': 'long long', 'double': 'double', 'boolean': 'bool', 'character': 'char'}


def c_scalar_lit(v, b):
    if b == 'integer':
        return 'INT_MIN' if v == INT_MIN else num(v, b)
    if b == 'long':
        return 'LLONG_MIN' if v == LLONG_MIN else num(v, b) + 'LL'
    if b == 'double':
        return num(v, b)
    if b == 'boolean':
        return 'true' if v else 'false'
    if b == 'character':
        return c_char(v)
    raise Unsupported(b)


def c_decl(name, v, T):
    """C declarations for one argument. Defines name, nameSize and nameColSize as needed."""
    d = depth(T)
    lf = leaf(T)
    if d == 0:
        if lf == 'string':
            return f'char {name}_buf[] = {c_escape_bytes(v)}; char* {name} = {name}_buf;'
        if lf == 'ListNode':
            vals = ', '.join(c_scalar_lit(x, 'integer') for x in v or []) or '0'
            return f'struct ListNode* {name} = _cg_L((int[]){{{vals}}}, {len(v or [])});'
        if lf == 'TreeNode':
            v = v or []
            vals = ', '.join('0' if x is None else c_scalar_lit(x, 'integer') for x in v) or '0'
            has = ', '.join('false' if x is None else 'true' for x in v) or 'false'
            return f'struct TreeNode* {name} = _cg_T((int[]){{{vals}}}, (bool[]){{{has}}}, {len(v)});'
        return f'{C_SCALAR[lf]} {name} = {c_scalar_lit(v, lf)};'
    if not isinstance(v, list):
        raise ValueError(f'Expected a list, got {json.dumps(v)}')
    if d == 1:
        n = len(v)
        if lf == 'string':
            bufs = ' '.join(f'char {name}_s{i}[] = {c_escape_bytes(x)};' for i, x in enumerate(v))
            ptrs = ', '.join(f'{name}_s{i}' for i in range(n))
            return f'{bufs} char* {name}_d[] = {{{ptrs + ", " if ptrs else ""}NULL}}; char** {name} = {name}_d; int {name}Size = {n};'
        if lf == 'ListNode':
            items = ', '.join(c_decl_expr_list(x) for x in v)
            return f'struct ListNode* {name}_d[] = {{{items + ", " if items else ""}NULL}}; struct ListNode** {name} = {name}_d; int {name}Size = {n};'
        if lf not in C_SCALAR:
            raise Unsupported(f'{lf} list')
        ct = C_SCALAR[lf]
        items = ', '.join(c_scalar_lit(x, lf) for x in v)
        return f'{ct} {name}_d[] = {{{items + ", " if items else ""}0}}; {ct}* {name} = {name}_d; int {name}Size = {n};'
    if d == 2:
        if lf == 'string':
            rows = []
            for i, row in enumerate(v):
                bufs = ' '.join(f'char {name}_r{i}_{j}[] = {c_escape_bytes(x)};' for j, x in enumerate(row))
                ptrs = ', '.join(f'{name}_r{i}_{j}' for j in range(len(row)))
                rows.append(f'{bufs} char* {name}_r{i}[] = {{{ptrs + ", " if ptrs else ""}NULL}};')
            ct = 'char*'
        elif lf in C_SCALAR:
            ct = C_SCALAR[lf]
            rows = [f'{ct} {name}_r{i}[] = {{{", ".join(c_scalar_lit(x, lf) for x in row) + ", " if row else ""}0}};'
                    for i, row in enumerate(v)]
        else:
            raise Unsupported(f'{lf} matrix')
        ptrs = ', '.join(f'{name}_r{i}' for i in range(len(v)))
        cols = ', '.join(str(len(row)) for row in v)
        return (' '.join(rows) + f' {ct}* {name}_d[] = {{{ptrs + ", " if ptrs else ""}NULL}}; {ct}** {name} = {name}_d;'
                f' int {name}Size = {len(v)}; int {name}_cs[] = {{{cols + ", " if cols else ""}0}}; int* {name}ColSize = {name}_cs;')
    raise Unsupported('3-dimensional input')


def c_decl_expr_list(v):
    vals = ', '.join(c_scalar_lit(x, 'integer') for x in v or []) or '0'
    return f'_cg_L((int[]){{{vals}}}, {len(v or [])})'


def c_ser(expr, T, size, cols, lvl=0):
    """C statements appending expr (of LeetCode type T) as JSON to the buffer."""
    if not is_seq(T):
        b = T[1]
        return {'integer': f'_cg_int({expr});', 'long': f'_cg_int({expr});', 'double': f'_cg_dbl({expr});',
                'boolean': f'_cg_bool({expr});', 'character': f'_cg_chr({expr});', 'string': f'_cg_str({expr});',
                'ListNode': f'_cg_list({expr});', 'TreeNode': f'_cg_tree({expr});', 'void': '_cg_put("null");'}[b]
    i = f'_i{lvl}'
    if size is None:
        raise Unsupported('array return without a size')
    inner_size = cols(i) if cols else None
    inner = c_ser(f'{expr}[{i}]', T[1], inner_size, None, lvl + 1)
    return f'_cg_put("["); for (int {i} = 0; {i} < ({size}); {i}++) {{ if ({i}) _cg_put(","); {inner} }} _cg_put("]");'


def c_funcs(snippet):
    funcs = {}
    for m in re.finditer(r'^[ \t]*([A-Za-z_][\w \t\*]*?)\b([A-Za-z_]\w*)\s*\(([^()]*)\)\s*\{', snippet, re.M):
        params = []
        for p in split_top(m.group(3)):
            pm = re.match(r'(.*?)([A-Za-z_]\w*)\s*$', p)
            if pm and p != 'void':
                params.append((pm.group(1).strip(), pm.group(2)))
        funcs[m.group(2)] = (m.group(1).strip(), params)
    return funcs


def c_call_args(cparams, meta_params, var_prefix='_a', obj=None):
    names = {p['name']: i for i, p in enumerate(meta_params)}
    out = []
    for ctype, pname in cparams:
        if pname in names:
            out.append(f'{var_prefix}{names[pname]}')
        elif pname.endswith('ColSize') and pname[:-7] in names:
            out.append(f'{var_prefix}{names[pname[:-7]]}ColSize')
        elif pname.endswith('Size') and pname[:-4] in names:
            out.append(f'{var_prefix}{names[pname[:-4]]}Size')
        elif pname == 'returnSize':
            out.append('&_rs')
        elif pname == 'returnColumnSizes':
            out.append('&_rcs')
        elif obj and pname == 'obj':
            out.append(obj)
        else:
            raise Unsupported(f'C parameter "{pname}"')
    return ', '.join(out)


def c_ret_ser(expr, T, ctype_ret):
    d = depth(T)
    if d == 0:
        return c_ser(expr, T, None, None)
    if d == 1:
        return c_ser(expr, T, '_rs', None)
    return c_ser(expr, T, '_rs', lambda i: f'_rcs[{i}]')


def gen_c(meta, snippet, cases):
    funcs = c_funcs(snippet)
    out = []
    for k, vals in cases:
        if 'classname' in meta:
            body = gen_c_design(meta, funcs, vals)
        else:
            name = meta['name']
            if name not in funcs:
                raise Unsupported(f'C function {name}')
            cret, cparams = funcs[name]
            params = meta['params']
            decls = ' '.join(c_decl(f'_a{i}', v, ptype(p['type'])) for i, (v, p) in enumerate(zip(vals, params)))
            call = f'{name}({c_call_args(cparams, params)})'
            T = ptype(meta.get('return', {}).get('type', 'void'))
            idx = (meta.get('output') or {}).get('paramindex')
            if idx is not None:
                PT = ptype(params[idx]['type'])
                ser = c_ser(f'_a{idx}', PT, f'_a{idx}Size' if depth(PT) else None,
                            (lambda i, idx=idx: f'_a{idx}ColSize[{i}]') if depth(PT) > 1 else None)
                body = f'{decls} int _rs = 0; int* _rcs = NULL; {call}; {ser}'
            elif T == ('base', 'void'):
                body = f'{decls} int _rs = 0; int* _rcs = NULL; {call}; _cg_put("null");'
            else:
                body = f'{decls} int _rs = 0; int* _rcs = NULL; {cret} _r = {call}; {c_ret_ser("_r", T, cret)}'
        out.append(f'  {{ _cg_begin({k}); clock_t _t0 = clock(); {{ {body} }} _cg_end({k}, _t0); }}')
    return 'int main(void) {\n' + '\n'.join(out) + '\n  return 0;\n}\n'


def gen_c_design(meta, funcs, vals):
    ops, args = vals
    cls = meta['classname']
    lower = {n.lower(): n for n in funcs}
    create = lower.get((cls + 'Create').lower())
    if not create:
        raise Unsupported(f'C constructor {cls}Create')
    methods = {m['name']: m for m in meta.get('methods', [])}
    parts = [f'{cls}* _obj = NULL; _cg_put("[");']
    for j, (op, a) in enumerate(zip(ops, args)):
        sep = '_cg_put(",");' if j else ''
        if j == 0:
            mp = meta.get('constructor', {}).get('params', [])
            decls = ' '.join(c_decl(f'_c{j}_{i}', v, ptype(p['type'])) for i, (v, p) in enumerate(zip(a, mp)))
            parts.append(f'{{ {decls} int _rs = 0; int* _rcs = NULL; _obj = {create}({c_call_args(funcs[create][1], mp, f"_c{j}_")}); _cg_put("null"); }}')
            continue
        m = methods.get(op)
        fname = lower.get((cls + op).lower())
        if not m or not fname:
            raise ValueError(f'Unknown operation "{op}"')
        mp = m.get('params', [])
        cret, cparams = funcs[fname]
        decls = ' '.join(c_decl(f'_c{j}_{i}', v, ptype(p['type'])) for i, (v, p) in enumerate(zip(a, mp)))
        call = f'{fname}({c_call_args(cparams, mp, f"_c{j}_", obj="_obj")})'
        T = ptype(m.get('return', {}).get('type', 'void'))
        if T == ('base', 'void'):
            parts.append(f'{{ {sep} {decls} int _rs = 0; int* _rcs = NULL; {call}; _cg_put("null"); }}')
        else:
            parts.append(f'{{ {sep} {decls} int _rs = 0; int* _rcs = NULL; {cret} _r = {call}; {c_ret_ser("_r", T, cret)} }}')
    parts.append('_cg_put("]");')
    return ' '.join(parts)


# ================================================================== Rust
RUST_PRELUDE = r'''
#[derive(PartialEq, Eq, Clone, Debug)]
pub struct ListNode { pub val: i32, pub next: Option<Box<ListNode>> }
impl ListNode { #[inline] pub fn new(val: i32) -> Self { ListNode { next: None, val } } }
#[derive(Debug, PartialEq, Eq)]
pub struct TreeNode { pub val: i32, pub left: Option<Rc<RefCell<TreeNode>>>, pub right: Option<Rc<RefCell<TreeNode>>> }
impl TreeNode { #[inline] pub fn new(val: i32) -> Self { TreeNode { val, left: None, right: None } } }
pub struct Solution;
use std::rc::*;
use std::cell::*;
use std::collections::*;
use std::cmp::*;

fn _cg_l(v: Vec<i32>) -> Option<Box<ListNode>> { let mut h: Option<Box<ListNode>> = None; for &x in v.iter().rev() { let mut n = Box::new(ListNode::new(x)); n.next = h; h = Some(n); } h }
fn _cg_t(v: Vec<Option<i32>>) -> Option<Rc<RefCell<TreeNode>>> {
    if v.is_empty() || v[0].is_none() { return None; }
    let root = Rc::new(RefCell::new(TreeNode::new(v[0].unwrap())));
    let mut q = std::collections::VecDeque::new(); q.push_back(root.clone()); let mut i = 1;
    while let Some(n) = q.pop_front() {
        if i >= v.len() { break; }
        if let Some(x) = v[i] { let c = Rc::new(RefCell::new(TreeNode::new(x))); n.borrow_mut().left = Some(c.clone()); q.push_back(c); } i += 1;
        if i < v.len() { if let Some(x) = v[i] { let c = Rc::new(RefCell::new(TreeNode::new(x))); n.borrow_mut().right = Some(c.clone()); q.push_back(c); } } i += 1;
    }
    Some(root)
}
fn _cg_e(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() { match c { '"' => o.push_str("\\\""), '\\' => o.push_str("\\\\"), '\n' => o.push_str("\\n"), '\r' => o.push_str("\\r"), '\t' => o.push_str("\\t"),
        c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)), c => o.push(c) } }
    o.push('"'); o
}
trait CgJ { fn cgj(&self) -> String; }
impl CgJ for i32 { fn cgj(&self) -> String { self.to_string() } }
impl CgJ for i64 { fn cgj(&self) -> String { self.to_string() } }
impl CgJ for u32 { fn cgj(&self) -> String { self.to_string() } }
impl CgJ for u64 { fn cgj(&self) -> String { self.to_string() } }
impl CgJ for usize { fn cgj(&self) -> String { self.to_string() } }
impl CgJ for i128 { fn cgj(&self) -> String { self.to_string() } }
impl CgJ for f64 { fn cgj(&self) -> String { if self.is_finite() { format!("{}", self) } else { "null".into() } } }
impl CgJ for f32 { fn cgj(&self) -> String { (*self as f64).cgj() } }
impl CgJ for bool { fn cgj(&self) -> String { self.to_string() } }
impl CgJ for char { fn cgj(&self) -> String { _cg_e(&self.to_string()) } }
impl CgJ for String { fn cgj(&self) -> String { _cg_e(self) } }
impl CgJ for &str { fn cgj(&self) -> String { _cg_e(self) } }
impl CgJ for () { fn cgj(&self) -> String { "null".into() } }
impl<T: CgJ> CgJ for Vec<T> { fn cgj(&self) -> String { format!("[{}]", self.iter().map(|x| x.cgj()).collect::<Vec<_>>().join(",")) } }
impl CgJ for Option<Box<ListNode>> { fn cgj(&self) -> String {
    let mut o = Vec::new(); let mut c = self.as_ref(); while let Some(n) = c { o.push(n.val.to_string()); if o.len() > 200000 { break; } c = n.next.as_ref(); }
    format!("[{}]", o.join(",")) } }
impl CgJ for Option<Rc<RefCell<TreeNode>>> { fn cgj(&self) -> String {
    let mut out: Vec<String> = Vec::new(); let mut q = std::collections::VecDeque::new(); q.push_back(self.clone());
    while let Some(n) = q.pop_front() { match n { None => out.push("null".into()), Some(r) => { let b = r.borrow(); out.push(b.val.to_string()); q.push_back(b.left.clone()); q.push_back(b.right.clone()); } } }
    while out.last().map(|s| s == "null").unwrap_or(false) { out.pop(); }
    format!("[{}]", out.join(",")) } }
static _CG_PANIC: std::sync::Mutex<String> = std::sync::Mutex::new(String::new());
fn _cg_begin(k: usize) { use std::io::Write; let _ = std::io::stdout().flush(); println!("\n@@CG_BEGIN {}@@", k); let _ = std::io::stdout().flush(); }
fn _cg_end(k: usize, r: std::thread::Result<String>, t0: std::time::Instant) {
    use std::io::Write; let ms = t0.elapsed().as_secs_f64() * 1000.0; let _ = std::io::stdout().flush();
    let body = match r { Ok(s) => format!("\"output\":{}", s), Err(_) => format!("\"error\":{}", _cg_e(&_CG_PANIC.lock().unwrap())) };
    println!("\n@@CG_END {}@@{{\"ms\":{:.3},{}}}", k, ms, body); let _ = std::io::stdout().flush();
}
'''


def rust_lit(v, T):
    if is_seq(T):
        if not isinstance(v, list):
            raise ValueError(f'Expected a list, got {json.dumps(v)}')
        return f'vec![{", ".join(rust_lit(x, T[1]) for x in v)}]'
    b = T[1]
    if b in ('integer', 'long'):
        return num(v, b)
    if b == 'double':
        r = num(v, b)
        return r if ('.' in r or 'e' in r) else r + '.0'
    if b == 'boolean':
        return 'true' if v else 'false'
    if b == 'string':
        return f'String::from({rust_str(v)})'
    if b == 'character':
        if not isinstance(v, str) or len(v) != 1:
            raise ValueError(f'Expected a single character, got {json.dumps(v)}')
        return "'\\u{%x}'" % ord(v)
    if b == 'ListNode':
        return f'_cg_l(vec![{", ".join(num(x, "integer") for x in (v or []))}])'
    if b == 'TreeNode':
        return f'_cg_t(vec![{", ".join("None" if x is None else "Some(" + num(x, "integer") + ")" for x in (v or []))}])'
    raise Unsupported(b)


def rust_str(s):
    return '"' + ''.join(c if (32 <= ord(c) < 127 and c not in '"\\') else '\\u{%x}' % ord(c) for c in str(s)) + '"'


def rust_fns(snippet):
    fns = {}
    for m in re.finditer(r'fn\s+(\w+)\s*\(', snippet):
        start = m.end()
        d, i = 1, start
        while i < len(snippet) and d:
            d += {'(': 1, ')': -1}.get(snippet[i], 0)
            i += 1
        params = []
        for p in split_top(snippet[start:i - 1]):
            if re.fullmatch(r'&?\s*(mut\s+)?self', p) or ':' not in p:
                continue
            name, ty = p.split(':', 1)
            params.append((name.strip().replace('mut ', ''), ty.strip()))
        fns[m.group(1)] = params
    return fns


def rust_args(values, meta_params, rparams, prefix):
    decls, names = [], []
    for i, (v, p) in enumerate(zip(values, meta_params)):
        T = ptype(p.get('type'))
        rty = rparams[i][1] if i < len(rparams) else ''
        base_ty = re.sub(r'^&\s*(mut\s+)?', '', rty)
        ann = f': {base_ty}' if base_ty else ''
        decls.append(f'let mut {prefix}{i}{ann} = {rust_lit(v, T)};')
        if rty.startswith('&mut'):
            names.append(f'&mut {prefix}{i}')
        elif rty.startswith('&'):
            names.append(f'&{prefix}{i}')
        else:
            names.append(f'{prefix}{i}')
    return ' '.join(decls), ', '.join(names)


def gen_rust(meta, snippet, cases):
    fns = rust_fns(snippet)
    out = []
    for k, vals in cases:
        if 'classname' in meta:
            body = gen_rust_design(meta, fns, vals)
        else:
            name = snake(meta['name'])
            if name not in fns:
                name = next((n for n in fns if n.replace('_', '') == meta['name'].lower()), None)
                if not name:
                    raise Unsupported(f'Rust function {snake(meta["name"])}')
            decls, args = rust_args(vals, meta['params'], fns[name], '_a')
            idx = (meta.get('output') or {}).get('paramindex')
            if idx is not None:
                body = f'{decls} Solution::{name}({args}); _a{idx}.cgj()'
            else:
                body = f'{decls} let _r = Solution::{name}({args}); _r.cgj()'
        out.append(f'    {{ _cg_begin({k}); let _t0 = std::time::Instant::now(); '
                   f'let _r = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| -> String {{ {body} }})); _cg_end({k}, _r, _t0); }}')
    return ('fn _cg_main() {\n' + '\n'.join(out) + '\n}\n'
            'fn main() {\n'
            '    std::panic::set_hook(Box::new(|info| {\n'
            '        let msg = if let Some(s) = info.payload().downcast_ref::<&str>() { s.to_string() } else if let Some(s) = info.payload().downcast_ref::<String>() { s.clone() } else { "panic".to_string() };\n'
            '        let loc = info.location().map(|l| if l.file().ends_with("main.rs") { format!(" (line {})", l.line()) } else { String::new() }).unwrap_or_default();\n'
            '        *_CG_PANIC.lock().unwrap() = format!("panicked: {}{}", msg, loc);\n'
            '    }));\n'
            '    std::thread::Builder::new().stack_size(256 << 20).spawn(_cg_main).unwrap().join().ok();\n'
            '}\n')


def gen_rust_design(meta, fns, vals):
    ops, args = vals
    cls = meta['classname']
    methods = {m['name']: m for m in meta.get('methods', [])}
    parts = ['let mut _out: Vec<String> = Vec::new();']
    for j, (op, a) in enumerate(zip(ops, args)):
        if j == 0:
            decls, names = rust_args(a, meta.get('constructor', {}).get('params', []), fns.get('new', []), f'_c{j}_')
            parts.append(f'{decls} let mut _obj = {cls}::new({names}); _out.push("null".to_string());')
            continue
        m = methods.get(op)
        rn = snake(op)
        if not m or rn not in fns:
            raise ValueError(f'Unknown operation "{op}"')
        decls, names = rust_args(a, m.get('params', []), fns[rn], f'_c{j}_')
        parts.append(f'{{ {decls} let _v = _obj.{rn}({names}); _out.push(_v.cgj()); }}')
    parts.append('format!("[{}]", _out.join(","))')
    return ' '.join(parts)


# ================================================================== C#
CS_USINGS = 'using System; using System.Collections; using System.Collections.Generic; using System.Linq; using System.Text; using System.Numerics;\n'

CS_DRIVER_HEAD = r'''using System; using System.Collections; using System.Collections.Generic; using System.Diagnostics; using System.Globalization; using System.Text;
public class ListNode { public int val; public ListNode next; public ListNode(int val = 0, ListNode next = null) { this.val = val; this.next = next; } }
public class TreeNode { public int val; public TreeNode left; public TreeNode right; public TreeNode(int val = 0, TreeNode left = null, TreeNode right = null) { this.val = val; this.left = left; this.right = right; } }
public static class _CG {
  public static ListNode L(int[] v) { ListNode d = new ListNode(); var c = d; foreach (var x in v) { c.next = new ListNode(x); c = c.next; } return d.next; }
  public static TreeNode T(int?[] v) {
    if (v.Length == 0 || v[0] == null) return null;
    var root = new TreeNode(v[0].Value); var q = new Queue<TreeNode>(); q.Enqueue(root); int i = 1;
    while (q.Count > 0 && i < v.Length) { var n = q.Dequeue();
      if (i < v.Length && v[i] != null) { n.left = new TreeNode(v[i].Value); q.Enqueue(n.left); } i++;
      if (i < v.Length && v[i] != null) { n.right = new TreeNode(v[i].Value); q.Enqueue(n.right); } i++; }
    return root;
  }
  public static string E(string s) { var o = new StringBuilder("\""); foreach (var c in s) { switch (c) { case '"': o.Append("\\\""); break; case '\\': o.Append("\\\\"); break; case '\n': o.Append("\\n"); break; case '\r': o.Append("\\r"); break; case '\t': o.Append("\\t"); break; default: if (c < 0x20) o.Append("\\u" + ((int)c).ToString("x4")); else o.Append(c); break; } } return o.Append('"').ToString(); }
  public static string JL(ListNode h) { var o = new List<string>(); for (; h != null && o.Count <= 200000; h = h.next) o.Add(h.val.ToString(CultureInfo.InvariantCulture)); return "[" + string.Join(",", o) + "]"; }
  public static string JT(TreeNode r) {
    if (r == null) return "[]"; var o = new List<string>(); var q = new Queue<TreeNode>(); q.Enqueue(r);
    while (q.Count > 0) { var n = q.Dequeue(); if (n == null) { o.Add("null"); continue; } o.Add(n.val.ToString(CultureInfo.InvariantCulture)); q.Enqueue(n.left); q.Enqueue(n.right); }
    while (o.Count > 0 && o[o.Count - 1] == "null") o.RemoveAt(o.Count - 1);
    return "[" + string.Join(",", o) + "]";
  }
  public static string J(object o) {
    switch (o) {
      case null: return "null";
      case string s: return E(s);
      case char c: return E(c.ToString());
      case bool b: return b ? "true" : "false";
      case double d: return double.IsFinite(d) ? d.ToString("R", CultureInfo.InvariantCulture) : "null";
      case float f: return J((double)f);
      case decimal m: return m.ToString(CultureInfo.InvariantCulture);
      case ListNode l: return JL(l);
      case TreeNode t: return JT(t);
      case IFormattable n when o.GetType().IsPrimitive: return n.ToString(null, CultureInfo.InvariantCulture);
      case IEnumerable e: { var parts = new List<string>(); foreach (var x in e) parts.Add(J(x)); return "[" + string.Join(",", parts) + "]"; }
    }
    return E(o.ToString());
  }
  public static string Err(Exception ex) {
    var msg = ex.GetType().Name + ": " + ex.Message;
    foreach (var line in (ex.StackTrace ?? "").Split('\n')) { var i = line.IndexOf("solution.cs:line "); if (i >= 0) { msg += " (line " + line.Substring(i + 17).Trim() + ")"; break; } }
    return msg;
  }
  public static void Begin(int k) { Console.Out.Flush(); Console.Write("\n@@CG_BEGIN " + k + "@@\n"); Console.Out.Flush(); }
  public static void End(int k, string o, string e, Stopwatch sw) {
    Console.Out.Flush();
    var body = e == null ? "\"output\":" + o : "\"error\":" + E(e);
    Console.Write("\n@@CG_END " + k + "@@{\"ms\":" + sw.Elapsed.TotalMilliseconds.ToString("F3", CultureInfo.InvariantCulture) + "," + body + "}\n"); Console.Out.Flush();
  }
}
'''


def cs_type(T):
    if T[0] == 'arr':
        return f'{cs_type(T[1])}[]'
    if T[0] == 'list':
        return f'IList<{cs_type(T[1])}>'
    return {'integer': 'int', 'long': 'long', 'double': 'double', 'boolean': 'bool', 'string': 'string',
            'character': 'char', 'ListNode': 'ListNode', 'TreeNode': 'TreeNode'}[T[1]]


def cs_str(s):
    return '"' + ''.join(c if (32 <= ord(c) < 127 and c not in '"\\') else '\\u%04x' % ord(c)
                         for c in str(s).encode('utf-16', 'surrogatepass').decode('utf-16')) + '"'


def cs_lit(v, T):
    if is_seq(T):
        if not isinstance(v, list):
            raise ValueError(f'Expected a list, got {json.dumps(v)}')
        items = ', '.join(cs_lit(x, T[1]) for x in v)
        if T[0] == 'arr':
            inner = cs_type(T[1])
            # new int[][] { ... } needs the element type spelled as "int[]" -> "new int[][]"
            return f'new {inner}[] {{ {items} }}'
        return f'new List<{cs_type(T[1])}> {{ {items} }}'
    b = T[1]
    if b == 'integer':
        return num(v, b)
    if b == 'long':
        return num(v, b) + 'L'
    if b == 'double':
        r = num(v, b)
        return r if ('.' in r or 'e' in r) else r + '.0'
    if b == 'boolean':
        return 'true' if v else 'false'
    if b == 'string':
        return cs_str(v)
    if b == 'character':
        if not isinstance(v, str) or len(v) != 1:
            raise ValueError(f'Expected a single character, got {json.dumps(v)}')
        return "'\\u%04x'" % ord(v)
    if b == 'ListNode':
        return f'_CG.L(new int[] {{ {", ".join(num(x, "integer") for x in (v or []))} }})'
    if b == 'TreeNode':
        return f'_CG.T(new int?[] {{ {", ".join("null" if x is None else num(x, "integer") for x in (v or []))} }})'
    raise Unsupported(b)


def cs_methods(snippet):
    return set(re.findall(r'public\s+(?:virtual\s+|override\s+|static\s+)?[\w<>\[\],\s?]+?\s+(\w+)\s*\(', snippet))


def cs_name(name, available):
    for n in available:
        if n.lower() == name.lower():
            return n
    return name[:1].upper() + name[1:]


def cs_args(values, params, prefix):
    decls, names = [], []
    for i, (v, p) in enumerate(zip(values, params)):
        T = ptype(p.get('type'))
        decls.append(f'{cs_type(T)} {prefix}{i} = {cs_lit(v, T)};')
        names.append(f'{prefix}{i}')
    return ' '.join(decls), ', '.join(names)


def cs_json(expr, T):
    if T == ('base', 'ListNode'):
        return f'_CG.JL({expr})'
    if T == ('base', 'TreeNode'):
        return f'_CG.JT({expr})'
    return f'_CG.J({expr})'


def gen_cs(meta, snippet, cases):
    avail = cs_methods(snippet)
    out = []
    for k, vals in cases:
        if 'classname' in meta:
            body = gen_cs_design(meta, avail, vals)
        else:
            name = cs_name(meta['name'], avail)
            decls, args = cs_args(vals, meta['params'], '_a')
            idx = (meta.get('output') or {}).get('paramindex')
            T = ptype(meta.get('return', {}).get('type', 'void'))
            call = f'new Solution().{name}({args})'
            if idx is not None:
                body = f'{decls} {call}; _o = {cs_json(f"_a{idx}", ptype(meta["params"][idx]["type"]))};'
            elif T == ('base', 'void'):
                body = f'{decls} {call}; _o = "null";'
            else:
                body = f'{decls} var _r = {call}; _o = {cs_json("_r", T)};'
        out.append(f'    {{ _CG.Begin({k}); var _sw = Stopwatch.StartNew(); string _o = null, _e = null; '
                   f'try {{ {body} }} catch (Exception _ex) {{ _e = _CG.Err(_ex); }} _CG.End({k}, _o, _e, _sw); }}')
    return ('public static class _CGMain {\n'
            '  public static void Main() { var th = new System.Threading.Thread(Run, 256 * 1024 * 1024); th.Start(); th.Join(); }\n'
            '  static void Run() {\n' + '\n'.join(out) + '\n  }\n}\n')


def gen_cs_design(meta, avail, vals):
    ops, args = vals
    cls = meta['classname']
    methods = {m['name']: m for m in meta.get('methods', [])}
    parts = [f'{cls} _obj = null; var _out = new List<string>();']
    for j, (op, a) in enumerate(zip(ops, args)):
        if j == 0:
            decls, names = cs_args(a, meta.get('constructor', {}).get('params', []), f'_c{j}_')
            parts.append(f'{{ {decls} _obj = new {cls}({names}); _out.Add("null"); }}')
            continue
        m = methods.get(op)
        if not m:
            raise ValueError(f'Unknown operation "{op}"')
        decls, names = cs_args(a, m.get('params', []), f'_c{j}_')
        name = cs_name(op, avail)
        T = ptype(m.get('return', {}).get('type', 'void'))
        if T == ('base', 'void'):
            parts.append(f'{{ {decls} _obj.{name}({names}); _out.Add("null"); }}')
        else:
            parts.append(f'{{ {decls} _out.Add({cs_json(f"_obj.{name}({names})", T)}); }}')
    parts.append('_o = "[" + string.Join(",", _out) + "]";')
    return ' '.join(parts)


_dotnet_lock = threading.Lock()


def dotnet_tfm(dotnet):
    try:
        v = subprocess.run([dotnet, '--version'], capture_output=True, text=True, timeout=30).stdout.strip()
        return f'net{int(v.split(".")[0])}.0'
    except Exception:
        return 'net8.0'


# ================================================================== processes
SECRET_ENV = re.compile(r'PASSWORD|SECRET|TOKEN|API_?KEY|CREDENTIAL|PRIVATE', re.I)


def clean_env():
    """Environment for compilers and user programs, without the server's secrets."""
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    # .NET's W^X protection double-maps code through a large file, which trips the
    # 64 MB file-size limit on Linux (SIGXFSZ). Turn it off for judged programs.
    env['DOTNET_EnableWriteXorExecute'] = '0'
    return env


def _user_limits():  # runs in the child just before exec (POSIX only)
    import resource
    for name, value in (('RLIMIT_CORE', 0), ('RLIMIT_FSIZE', 64 << 20), ('RLIMIT_CPU', 30),
                        ('RLIMIT_NPROC', 4096), ('RLIMIT_STACK', 512 << 20)):
        try:
            res = getattr(resource, name)
            soft, hard = resource.getrlimit(res)
            v = value if hard == resource.RLIM_INFINITY else min(value, hard)
            resource.setrlimit(res, (v, hard if name in ('RLIMIT_STACK',) else v))
        except (ValueError, OSError, AttributeError):
            pass


def run_proc(cmd, timeout, cwd, limits=False):
    """subprocess.run, but secrets are scrubbed, user programs get resource limits on POSIX,
    and a timeout kills the whole process group (not just the direct child)."""
    posix = os.name == 'posix'
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8',
                         errors='replace', env=clean_env(), start_new_session=posix,
                         preexec_fn=_user_limits if (posix and limits) else None)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL) if posix else p.kill()
        except OSError:
            pass
        p.communicate()
        raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


# ================================================================== running
def tool(lang):
    if lang == 'java':
        return java_gen.find_javac()
    names = {'c': ['gcc'], 'cpp': ['g++'], 'rust': ['rustc'], 'csharp': ['dotnet']}[lang]
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def tool_status():
    return {lang: bool(tool(lang)) for lang in LANGS}


INSTALL_HINT = {
    'c': 'Install GCC (for example MSYS2 with mingw-w64-ucrt-x86_64-gcc) and make sure gcc is on PATH.',
    'cpp': 'Install G++ (for example MSYS2 with mingw-w64-ucrt-x86_64-gcc) and make sure g++ is on PATH.',
    'rust': 'Install Rust from https://rustup.rs and make sure rustc is on PATH.',
    'csharp': 'Install the .NET SDK from https://dotnet.microsoft.com/download.',
    'java': 'Install a JDK (17 or newer), or set JAVA_HOME to an existing one.',
}

CRASH_CODES = {3221225477: 'Segmentation fault (access violation): check for out-of-bounds or null pointer access',
               3221225725: 'Stack overflow: check for unbounded recursion',
               3221225620: 'Integer division by zero',
               -11: 'Segmentation fault: check for out-of-bounds or null pointer access (or very deep recursion)',
               -6: 'Aborted', -8: 'Floating point exception (division by zero?)',
               -9: 'Killed: the program probably used too much memory', -24: 'CPU time limit exceeded',
               -25: 'Output file too large', 134: 'Aborted', 137: 'Killed: the program probably used too much memory'}


def clean_compiler_output(text, work):
    text = text.replace(work + os.sep, '').replace(work.replace('\\', '/') + '/', '').replace(work, '')
    text = re.sub(r'\s*\[[^\]]*cgrunner\.csproj\]', '', text)
    lines = [l for l in text.splitlines() if l.strip() and 'warning' not in l.lower()[:200] or 'error' in l.lower()]
    return '\n'.join(lines).strip()[-5000:]


def strip_comments(src):
    src = re.sub(r'/\*.*?\*/', '', src or '', flags=re.S)
    return re.sub(r'//[^\n]*', '', src)


def run(lang, code, meta, snippet, inputs, work):
    snippet = strip_comments(snippet)
    exe = tool(lang)
    if not exe:
        return {'compileError': f'No {lang} compiler found. ' + INSTALL_HINT[lang]}

    # parse every input up front; bad inputs become per-case errors
    pre, cases = {}, []
    for k, raw in enumerate(inputs):
        try:
            cases.append((k, parse_inputs(meta, raw)))
        except ValueError as e:
            pre[k] = {'error': str(e), 'ms': 0, 'stdout': ''}

    try:
        if lang == 'cpp':
            src = CPP_PRELUDE + '#line 1 "solution.cpp"\n' + code + '\n#line 1 "driver.cpp"\n' + CPP_DRIVER_HEAD + gen_cpp(meta, snippet, cases)
        elif lang == 'c':
            src = C_PRELUDE + '#line 1 "solution.c"\n' + code + '\n#line 1 "driver.c"\n' + C_DRIVER_HEAD + gen_c(meta, snippet, cases)
        elif lang == 'rust':
            src = code + '\n' + RUST_PRELUDE + gen_rust(meta, snippet, cases)
        elif lang == 'java':
            src = None
            java_driver = gen_java(meta, snippet, cases)
        else:
            src = None
            cs_solution = CS_USINGS + '#line 1 "solution.cs"\n' + code + '\n'
            cs_driver = CS_DRIVER_HEAD + gen_cs(meta, snippet, cases)
    except Unsupported as e:
        return {'compileError': f'The local {lang} runner does not support this problem yet ({e}).'}
    except ValueError as e:
        return {'compileError': f'Bad test case: {e}'}

    try:
        if lang == 'java':
            proc = java_gen.compile_and_run(exe, code, java_driver, work, COMPILE_TIMEOUT, execute, clean_compiler_output)
        elif lang == 'csharp':
            with _dotnet_lock:
                proc = compile_and_run_cs(exe, cs_solution, cs_driver)
        else:
            proc = compile_and_run_native(lang, exe, src, work)
    except subprocess.TimeoutExpired as e:
        return {'tle': True} if getattr(e, 'cg_stage', '') == 'run' else {'compileError': 'Compilation timed out.'}
    if isinstance(proc, dict):
        return proc
    return collect(proc, inputs, pre, lang)


def compile_and_run_native(lang, exe, src, work):
    ext = {'c': 'c', 'cpp': 'cpp', 'rust': 'rs'}[lang]
    path = os.path.join(work, 'main.' + ext)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(src)
    binary = os.path.join(work, 'prog.exe' if os.name == 'nt' else 'prog')
    if lang == 'cpp':
        cmd = [exe, '-std=c++17', '-O2', '-I', cpp_pch_dir(exe), '-o', binary, path]
    elif lang == 'c':
        cmd = [exe, '-std=gnu11', '-O2', '-o', binary, path, '-lm']
    else:
        cmd = [exe, '--edition', '2021', '-C', 'opt-level=2', '-A', 'warnings', '-o', binary, path]
    if os.name == 'nt' and lang in ('c', 'cpp'):
        cmd[1:1] = ['-static', '-Wl,--stack,268435456']
    c = run_proc(cmd, COMPILE_TIMEOUT, work)
    if c.returncode != 0:
        msg = clean_compiler_output(c.stderr + c.stdout, work)
        if lang == 'rust':
            msg = msg.replace('main.rs', 'solution.rs')
        return {'compileError': msg or 'Compilation failed.'}
    return execute([binary], work)


def compile_and_run_cs(exe, solution, driver):
    d = os.path.join(CACHE, 'dotnet')
    os.makedirs(d, exist_ok=True)
    proj = os.path.join(d, 'cgrunner.csproj')
    if not os.path.exists(proj):
        with open(proj, 'w', encoding='utf-8') as f:
            f.write(f'''<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType><TargetFramework>{dotnet_tfm(exe)}</TargetFramework>
    <Nullable>disable</Nullable><ImplicitUsings>disable</ImplicitUsings><InvariantGlobalization>true</InvariantGlobalization>
    <LangVersion>latest</LangVersion><AllowUnsafeBlocks>true</AllowUnsafeBlocks><DebugType>portable</DebugType>
    <NoWarn>$(NoWarn);CS8632;CS0168;CS0219;CS0162;CS0414;CS0649;CS0169;CS1998;CS8981</NoWarn>
  </PropertyGroup>
</Project>
''')
    # The file name must match the #line "solution.cs" directive exactly: on Linux the
    # compiler opens that path, and file names are case-sensitive.
    old = os.path.join(d, 'Solution.cs')
    if os.path.exists(old):
        os.remove(old)  # left over from an older version; would be compiled twice on Linux
    for name, text in (('solution.cs', solution), ('Driver.cs', driver)):
        with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
            f.write(text)
    restored = os.path.exists(os.path.join(d, 'obj', 'project.assets.json'))
    cmd = [exe, 'build', '-c', 'Release', '-nologo', '-v', 'q', '-clp:NoSummary;ErrorsOnly'] + (['--no-restore'] if restored else [])
    c = run_proc(cmd, COMPILE_TIMEOUT, d)
    if c.returncode != 0:
        lines = [l for l in (c.stdout + c.stderr).splitlines() if 'error' in l]
        msg = clean_compiler_output('\n'.join(dict.fromkeys(lines)), d)
        msg = re.sub(r'^.*?(solution\.cs|Solution\.cs|Driver\.cs)', r'\1', msg, flags=re.M)
        return {'compileError': msg or 'Build failed.'}
    tfm = re.search(r'<TargetFramework>(.*?)<', open(proj, encoding='utf-8').read()).group(1)
    dll = os.path.join(d, 'bin', 'Release', tfm, 'cgrunner.dll')
    return execute([exe, dll], d)


def execute(cmd, cwd):
    try:
        return run_proc(cmd, RUN_TIMEOUT, cwd, limits=True)
    except subprocess.TimeoutExpired as e:
        e.cg_stage = 'run'
        raise


def collect(proc, inputs, pre, lang):
    out = proc.stdout
    results = {}
    pattern = re.compile(r'\n?@@CG_BEGIN (\d+)@@\n(.*?)\n@@CG_END \1@@(\{.*?\})\n', re.S)
    for m in pattern.finditer(out):
        k = int(m.group(1))
        try:
            r = json.loads(m.group(3))
        except ValueError:
            r = {'error': 'The program printed output the judge could not read.'}
        r['stdout'] = m.group(2).strip('\n')[:MAX_STDOUT]
        results[k] = r
    crashed_at = None
    begins = [int(x) for x in re.findall(r'@@CG_BEGIN (\d+)@@', out)]
    for k in begins:
        if k not in results:
            crashed_at = k
            tail = out.split(f'@@CG_BEGIN {k}@@', 1)[1].strip('\n')
            reason = CRASH_CODES.get(proc.returncode, f'The program crashed (exit code {proc.returncode})')
            err = (proc.stderr or '').strip()
            if lang == 'rust' and err:
                err = err.replace('main.rs', 'solution.rs')
            results[k] = {'error': reason + (f'\n{err[-1500:]}' if err else ''), 'ms': 0, 'stdout': tail[:MAX_STDOUT]}
    final = []
    for k in range(len(inputs)):
        if k in pre:
            final.append(pre[k])
        elif k in results:
            final.append(results[k])
        else:
            why = 'Not run: the program crashed on an earlier test case.' if crashed_at is not None else \
                ('The program exited before running this test case.' + (f'\n{proc.stderr.strip()[-1500:]}' if proc.stderr.strip() else ''))
            final.append({'error': why, 'ms': 0, 'stdout': ''})
    return {'results': final}


import java_gen  # noqa: E402  (runner/java_gen.py; imported last because it reuses helpers defined above)
gen_java = java_gen.make(__import__(__name__))
