"""Runs a LeetCode-style Python solution against test inputs.

Usage: python harness.py job.json
job.json = {"code": str, "meta": LeetCode metaData, "inputs": [str, ...]}
Prints @@CODEGRIND_RESULT@@ followed by JSON results to stdout.
"""
import io, json, sys, threading, time, traceback
from contextlib import redirect_stdout

MARKER = '@@CODEGRIND_RESULT@@'
MAX_STDOUT = 10_000
REAL_STDOUT = sys.stdout


class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next

    def __repr__(self):
        return f'ListNode({to_list(self)})'


class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right

    def __repr__(self):
        return f'TreeNode({tree_to_list(self)})'


def build_list(vals):
    head = cur = ListNode()
    for v in vals or []:
        cur.next = ListNode(v)
        cur = cur.next
    return head.next


def to_list(node):
    out, seen = [], 0
    while node is not None:
        out.append(node.val)
        node = node.next
        seen += 1
        if seen > 200_000:
            raise RuntimeError('Linked list output looks cyclic (over 200000 nodes)')
    return out


def build_tree(vals):
    if not vals or vals[0] is None:
        return None
    root = TreeNode(vals[0])
    queue, i = [root], 1
    for node in queue:
        if i >= len(vals):
            break
        if vals[i] is not None:
            node.left = TreeNode(vals[i])
            queue.append(node.left)
        i += 1
        if i < len(vals) and vals[i] is not None:
            node.right = TreeNode(vals[i])
            queue.append(node.right)
        i += 1
    return root


def tree_to_list(root):
    if root is None:
        return []
    out, queue = [], [root]
    for node in queue:
        if node is None:
            out.append(None)
            continue
        out.append(node.val)
        queue.append(node.left)
        queue.append(node.right)
    while out and out[-1] is None:
        out.pop()
    return out


def elem(t, wrapper):
    """'list<ListNode>' / 'ListNode[]' -> True if t is a collection of wrapper."""
    return t in (f'{wrapper}[]', f'list<{wrapper}>')


def to_arg(value, t):
    t = (t or '').strip()
    if t == 'ListNode':
        return build_list(value)
    if t == 'TreeNode':
        return build_tree(value)
    if elem(t, 'ListNode'):
        return [build_list(v) for v in value]
    if elem(t, 'TreeNode'):
        return [build_tree(v) for v in value]
    return value


def plain(v):
    if isinstance(v, ListNode):
        return to_list(v)
    if isinstance(v, TreeNode):
        return tree_to_list(v)
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return sorted((plain(x) for x in v), key=lambda x: json.dumps(x))
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


def unsupported_type(meta):
    types = []
    if 'classname' in meta:
        types += [p.get('type', '') for p in meta.get('constructor', {}).get('params', [])]
        for m in meta.get('methods', []):
            types += [p.get('type', '') for p in m.get('params', [])] + [m.get('return', {}).get('type', '')]
    else:
        types += [p.get('type', '') for p in meta.get('params', [])] + [meta.get('return', {}).get('type', '')]
    for t in types:
        bare = t.replace('[]', '').replace('list<', '').replace('>', '')
        if bare.endswith('Node') and bare not in ('ListNode', 'TreeNode'):
            return t
    return None


def parse_lines(text, n):
    lines = [l for l in text.replace('\r', '').split('\n')]
    while lines and lines[-1].strip() == '' and len(lines) > n:
        lines.pop()
    if len(lines) < n:
        raise ValueError(f'Expected {n} input line(s), got {len(lines)}')
    out = []
    for i, line in enumerate(lines[:n]):
        try:
            out.append(json.loads(line))
        except ValueError:
            raise ValueError(f'Input line {i + 1} is not valid: {line[:80]!r}')
    return out


def user_tb(e):
    frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == 'solution.py']
    lines = [f'  Line {f.lineno}, in {f.name}\n    {f.line}' for f in frames[-6:]]
    return ('Traceback (most recent call last):\n' + '\n'.join(lines) + '\n' if lines else '') + \
        f'{type(e).__name__}: {e}'


def run_one(g, meta, raw):
    if 'classname' in meta:
        ops, args = parse_lines(raw, 2)
        cls = g.get(meta['classname'])
        if cls is None:
            raise NameError(f"class {meta['classname']} is not defined")
        methods = {m['name']: m for m in meta.get('methods', [])}
        ctor_params = meta.get('constructor', {}).get('params', [])
        obj, out = None, []
        for op, a in zip(ops, args):
            if obj is None:
                obj = cls(*[to_arg(v, p.get('type')) for v, p in zip(a, ctor_params)])
                out.append(None)
                continue
            m = methods.get(op, {})
            res = getattr(obj, op)(*[to_arg(v, p.get('type')) for v, p in zip(a, m.get('params', []))])
            out.append(plain(res))
        return out

    params = meta.get('params', [])
    values = parse_lines(raw, len(params))
    args = [to_arg(v, p.get('type')) for v, p in zip(values, params)]
    name = meta['name']
    sol = g.get('Solution')
    fn = getattr(sol(), name, None) if sol else g.get(name)
    if fn is None:
        raise NameError(f'Could not find {"Solution." if sol else ""}{name}(). Keep the method name from the starter code.')
    res = fn(*args)
    idx = (meta.get('output') or {}).get('paramindex')
    if idx is not None:  # in-place problems: the answer is the mutated argument
        res = args[idx]
    return plain(res)


def main():
    with open(sys.argv[1], encoding='utf-8') as f:
        job = json.load(f)
    meta, code = job['meta'], job['code']
    result = {'results': []}

    bad = unsupported_type(meta)
    if bad:
        result['compileError'] = f'The local runner cannot build the custom type "{bad}" this problem uses.'
        return result

    prelude = ('from typing import *\nimport collections, heapq, math, bisect, itertools, functools, string, re, random, operator\n'
               'from collections import *\nfrom heapq import *\nfrom math import *\nfrom bisect import *\n'
               'from itertools import *\nfrom functools import *\n')
    g = {'__name__': '__solution__', 'ListNode': ListNode, 'TreeNode': TreeNode}
    exec(prelude, g)
    try:
        compiled = compile(code, 'solution.py', 'exec')
    except SyntaxError as e:
        result['compileError'] = f'SyntaxError: {e.msg}\n  Line {e.lineno}: {(e.text or "").rstrip()}'
        return result
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            exec(compiled, g)
    except Exception as e:
        result['compileError'] = user_tb(e)
        return result

    for raw in job['inputs']:
        buf = io.StringIO()
        r = {}
        t0 = time.perf_counter()
        try:
            with redirect_stdout(buf):
                r['output'] = run_one(g, meta, raw)
        except RecursionError as e:
            r['error'] = 'RecursionError: maximum recursion depth exceeded'
        except Exception as e:
            r['error'] = user_tb(e)
        r['ms'] = round((time.perf_counter() - t0) * 1000, 2)
        r['stdout'] = buf.getvalue()[:MAX_STDOUT]
        result['results'].append(r)
    return result


if __name__ == '__main__':
    sys.setrecursionlimit(200_000)
    for mb in (256, 128, 64, 32):
        try:
            threading.stack_size(mb * 1024 * 1024)
            break
        except ValueError:
            pass
    box = {}

    def target():
        try:
            box['res'] = main()
        except Exception as e:
            box['res'] = {'compileError': f'Runner error: {type(e).__name__}: {e}'}

    th = threading.Thread(target=target)
    th.start()
    th.join()
    REAL_STDOUT.write('\n' + MARKER + json.dumps(box.get('res', {'compileError': 'Runner crashed'})))
    REAL_STDOUT.flush()
