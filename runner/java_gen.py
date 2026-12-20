"""Java support for the compiled-language runner (see compiled.py).

The user's code goes in Solution.java and the generated driver in CgMain.java.
Each test case becomes its own static method, which keeps every method under
the JVM's 64 KB code limit.
"""
import glob, os, re, shutil, subprocess

JAVA_IMPORTS = ('import java.util.*; import java.util.stream.*; import java.util.function.*; '
                'import java.math.*; import java.util.concurrent.*; import java.util.concurrent.atomic.*;')

JAVA_DRIVER_HEAD = r'''import java.util.*; import java.io.*; import java.math.*;
class ListNode { int val; ListNode next; ListNode() {} ListNode(int val) { this.val = val; } ListNode(int val, ListNode next) { this.val = val; this.next = next; } }
class TreeNode { int val; TreeNode left; TreeNode right; TreeNode() {} TreeNode(int val) { this.val = val; } TreeNode(int val, TreeNode left, TreeNode right) { this.val = val; this.left = left; this.right = right; } }
final class CgJ {
  static ListNode L(int[] v) { ListNode d = new ListNode(); ListNode c = d; for (int x : v) { c.next = new ListNode(x); c = c.next; } return d.next; }
  static TreeNode T(Integer[] v) {
    if (v.length == 0 || v[0] == null) return null;
    TreeNode root = new TreeNode(v[0]); ArrayDeque<TreeNode> q = new ArrayDeque<>(); q.add(root); int i = 1;
    while (!q.isEmpty() && i < v.length) { TreeNode n = q.poll();
      if (i < v.length && v[i] != null) { n.left = new TreeNode(v[i]); q.add(n.left); } i++;
      if (i < v.length && v[i] != null) { n.right = new TreeNode(v[i]); q.add(n.right); } i++; }
    return root;
  }
  static String E(String s) { StringBuilder o = new StringBuilder("\""); for (char c : s.toCharArray()) { switch (c) { case '"': o.append("\\\""); break; case '\\': o.append("\\\\"); break; case '\n': o.append("\\n"); break; case '\r': o.append("\\r"); break; case '\t': o.append("\\t"); break; default: if (c < 0x20) o.append(String.format("\\u%04x", (int) c)); else o.append(c); } } return o.append('"').toString(); }
  static String JL(ListNode h) { StringJoiner j = new StringJoiner(",", "[", "]"); int n = 0; for (; h != null && n <= 200000; h = h.next, n++) j.add(Integer.toString(h.val)); return j.toString(); }
  static String JT(TreeNode r) {
    if (r == null) return "[]"; ArrayList<String> o = new ArrayList<>(); ArrayDeque<Object> q = new ArrayDeque<>(); q.add(r);
    while (!q.isEmpty()) { Object x = q.poll(); if (x == Boolean.FALSE) { o.add("null"); continue; } TreeNode n = (TreeNode) x; o.add(Integer.toString(n.val)); q.add(n.left == null ? Boolean.FALSE : n.left); q.add(n.right == null ? Boolean.FALSE : n.right); }
    while (!o.isEmpty() && o.get(o.size() - 1).equals("null")) o.remove(o.size() - 1);
    return "[" + String.join(",", o) + "]";
  }
  static String D(double d) { if (Double.isNaN(d) || Double.isInfinite(d)) return "null"; return Double.toString(d); }
  static String J(Object o) {
    if (o == null) return "null";
    if (o instanceof String) return E((String) o);
    if (o instanceof Character) return E(o.toString());
    if (o instanceof Boolean || o instanceof Integer || o instanceof Long || o instanceof Short || o instanceof Byte || o instanceof BigInteger) return o.toString();
    if (o instanceof Double) return D((Double) o);
    if (o instanceof Float) return D((Float) o);
    if (o instanceof ListNode) return JL((ListNode) o);
    if (o instanceof TreeNode) return JT((TreeNode) o);
    StringJoiner j = new StringJoiner(",", "[", "]");
    if (o instanceof int[]) { for (int x : (int[]) o) j.add(Integer.toString(x)); return j.toString(); }
    if (o instanceof long[]) { for (long x : (long[]) o) j.add(Long.toString(x)); return j.toString(); }
    if (o instanceof double[]) { for (double x : (double[]) o) j.add(D(x)); return j.toString(); }
    if (o instanceof boolean[]) { for (boolean x : (boolean[]) o) j.add(Boolean.toString(x)); return j.toString(); }
    if (o instanceof char[]) { for (char x : (char[]) o) j.add(E(String.valueOf(x))); return j.toString(); }
    if (o instanceof Object[]) { for (Object x : (Object[]) o) j.add(J(x)); return j.toString(); }
    if (o instanceof Iterable) { for (Object x : (Iterable<?>) o) j.add(J(x)); return j.toString(); }
    if (o instanceof Map) { StringJoiner m = new StringJoiner(",", "{", "}"); for (Map.Entry<?, ?> e : ((Map<?, ?>) o).entrySet()) m.add(E(String.valueOf(e.getKey())) + ":" + J(e.getValue())); return m.toString(); }
    return E(o.toString());
  }
  static String Err(Throwable t) {
    String msg = t.getClass().getSimpleName() + (t.getMessage() != null ? ": " + t.getMessage() : "");
    if (t instanceof StackOverflowError) msg = "StackOverflowError: recursion too deep";
    for (StackTraceElement e : t.getStackTrace()) if ("Solution.java".equals(e.getFileName())) { msg += " (line " + e.getLineNumber() + ")"; break; }
    return msg;
  }
  static void begin(int k) { System.out.flush(); System.out.print("\n@@CG_BEGIN " + k + "@@\n"); System.out.flush(); }
  static void end(int k, String o, String e, long t0) {
    double ms = (System.nanoTime() - t0) / 1e6; System.out.flush();
    String body = e == null ? "\"output\":" + o : "\"error\":" + E(e);
    System.out.print("\n@@CG_END " + k + "@@{\"ms\":" + String.format(Locale.ROOT, "%.3f", ms) + "," + body + "}\n"); System.out.flush();
  }
}
'''


def jtype(T, boxed=False):
    if T[0] == 'arr':
        return f'{jtype(T[1])}[]'
    if T[0] == 'list':
        return f'List<{jtype(T[1], True)}>'
    b = T[1]
    if boxed:
        return {'integer': 'Integer', 'long': 'Long', 'double': 'Double', 'boolean': 'Boolean', 'string': 'String',
                'character': 'Character', 'ListNode': 'ListNode', 'TreeNode': 'TreeNode'}[b]
    return {'integer': 'int', 'long': 'long', 'double': 'double', 'boolean': 'boolean', 'string': 'String',
            'character': 'char', 'ListNode': 'ListNode', 'TreeNode': 'TreeNode'}[b]


def java_str(s, quote='"'):
    out = []
    for ch in str(s):
        o = ord(ch)
        if ch == quote or ch == '\\':
            out.append('\\' + ch)
        elif ch == '\n':
            out.append('\\n')
        elif ch == '\r':
            out.append('\\r')
        elif ch == '\t':
            out.append('\\t')
        elif o < 0x20:
            out.append('\\%03o' % o)
        elif o < 127:
            out.append(ch)
        else:  # \u escapes are expanded before lexing, which is safe for anything but quotes/backslash/newlines
            b = ch.encode('utf-16-be', 'surrogatepass')
            out.extend('\\u%04x' % int.from_bytes(b[i:i + 2], 'big') for i in range(0, len(b), 2))
    return quote + ''.join(out) + quote


def make(C):
    """Bind helpers from compiled.py (passed in to avoid a circular import)."""
    num, is_seq, ptype, Unsupported = C.num, C.is_seq, C.ptype, C.Unsupported

    def jlit(v, T):
        if is_seq(T):
            if not isinstance(v, list):
                raise ValueError(f'Expected a list, got {v!r}')
            items = ', '.join(jlit(x, T[1]) for x in v)
            if T[0] == 'arr':
                return f'new {jtype(T)}{{{items}}}'
            el = jtype(T[1], True)
            return f'new ArrayList<{el}>(Arrays.<{el}>asList({items}))'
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
            return java_str(v)
        if b == 'character':
            if not isinstance(v, str) or len(v) != 1:
                raise ValueError(f'Expected a single character, got {v!r}')
            return java_str(v, "'")
        if b == 'ListNode':
            return f'CgJ.L(new int[]{{{", ".join(num(x, "integer") for x in (v or []))}}})'
        if b == 'TreeNode':
            return f'CgJ.T(new Integer[]{{{", ".join("null" if x is None else num(x, "integer") for x in (v or []))}}})'
        raise Unsupported(b)

    def jargs(values, params, prefix):
        decls, names = [], []
        for i, (v, p) in enumerate(zip(values, params)):
            T = ptype(p.get('type'))
            decls.append(f'{jtype(T)} {prefix}{i} = {jlit(v, T)};')
            names.append(f'{prefix}{i}')
        return ' '.join(decls), ', '.join(names)

    def jjson(expr, T):
        if T == ('base', 'ListNode'):
            return f'CgJ.JL({expr})'
        if T == ('base', 'TreeNode'):
            return f'CgJ.JT({expr})'
        return f'CgJ.J({expr})'

    def gen_java(meta, snippet, cases):
        methods_src, calls = [], []
        for k, vals in cases:
            if 'classname' in meta:
                ops, args = vals
                cls = meta['classname']
                ms = {m['name']: m for m in meta.get('methods', [])}
                parts = [f'{cls} _obj = null; List<String> _out = new ArrayList<>();']
                for j, (op, a) in enumerate(zip(ops, args)):
                    if j == 0:
                        d, n = jargs(a, meta.get('constructor', {}).get('params', []), f'_c{j}_')
                        parts.append(f'{{ {d} _obj = new {cls}({n}); _out.add("null"); }}')
                        continue
                    m = ms.get(op)
                    if not m:
                        raise ValueError(f'Unknown operation "{op}"')
                    d, n = jargs(a, m.get('params', []), f'_c{j}_')
                    T = ptype(m.get('return', {}).get('type', 'void'))
                    if T == ('base', 'void'):
                        parts.append(f'{{ {d} _obj.{op}({n}); _out.add("null"); }}')
                    else:
                        parts.append(f'{{ {d} _out.add({jjson(f"_obj.{op}({n})", T)}); }}')
                parts.append('return "[" + String.join(",", _out) + "]";')
                body = ' '.join(parts)
            else:
                d, n = jargs(vals, meta['params'], '_a')
                idx = (meta.get('output') or {}).get('paramindex')
                T = ptype(meta.get('return', {}).get('type', 'void'))
                call = f'new Solution().{meta["name"]}({n})'
                if idx is not None:
                    body = f'{d} {call}; return {jjson(f"_a{idx}", ptype(meta["params"][idx]["type"]))};'
                elif T == ('base', 'void'):
                    body = f'{d} {call}; return "null";'
                else:
                    body = f'{d} return {jjson(call, T)};'
            methods_src.append(f'  static String case{k}() throws Throwable {{ {body} }}')
            calls.append(f'    {{ CgJ.begin({k}); long _t0 = System.nanoTime(); String _o = null, _e = null; '
                         f'try {{ _o = case{k}(); }} catch (Throwable _t) {{ _e = CgJ.Err(_t); }} CgJ.end({k}, _o, _e, _t0); }}')
        return ('public class CgMain {\n' + '\n'.join(methods_src) + '\n'
                '  static void run() {\n' + '\n'.join(calls) + '\n  }\n'
                '  public static void main(String[] args) throws Exception {\n'
                '    Thread t = new Thread(null, CgMain::run, "main", 512L * 1024 * 1024); t.start(); t.join(); System.out.flush();\n'
                '  }\n}\n')

    return gen_java


# ---------------------------------------------------------------- finding a JDK
def _version_key(path):
    nums = re.findall(r'\d+', os.path.basename(os.path.dirname(os.path.dirname(path))))
    return [int(n) for n in nums[:3]] or [0]


def find_javac():
    exe = 'javac.exe' if os.name == 'nt' else 'javac'
    home = os.environ.get('JAVA_HOME')
    if home and os.path.exists(os.path.join(home, 'bin', exe)):
        return os.path.join(home, 'bin', exe)
    p = shutil.which('javac')
    if p:
        return p
    found = []
    if os.name == 'nt':
        pf = [os.environ.get('ProgramFiles', r'C:\Program Files'), os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')]
        patterns = [os.path.join(b, v, '*', 'bin', exe) for b in pf
                    for v in ('Java', 'Eclipse Adoptium', 'Microsoft', 'Zulu', 'Amazon Corretto', 'BellSoft', 'Semeru', 'OpenJDK')]
        patterns.append(os.path.join(os.path.expanduser('~'), '.jdks', '*', 'bin', exe))
    else:
        patterns = ['/usr/lib/jvm/*/bin/javac', '/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/javac',
                    os.path.join(os.path.expanduser('~'), '.sdkman', 'candidates', 'java', '*', 'bin', 'javac'),
                    os.path.join(os.path.expanduser('~'), '.jdks', '*', 'bin', 'javac')]
    for pat in patterns:
        found += glob.glob(pat)
    found = [f for f in found if os.path.exists(os.path.join(os.path.dirname(f), 'java.exe' if os.name == 'nt' else 'java'))]
    return max(found, key=_version_key) if found else None


def java_for(javac):
    d = os.path.dirname(javac)
    return os.path.join(d, 'java.exe' if os.name == 'nt' else 'java')


def prepare_solution(code):
    # Solution.java may hold several classes, so none of them can be public; strip "public"
    # from top-level class declarations (same line count, so error line numbers still match).
    code = re.sub(r'^(\s*)public\s+(?=(?:final\s+|abstract\s+)*(?:class|interface|enum|record)\s)', r'\1', code, flags=re.M)
    return JAVA_IMPORTS + code  # imports share line 1 with the user's first line


def compile_and_run(javac, solution_code, driver, work, compile_timeout, execute, clean):
    with open(os.path.join(work, 'Solution.java'), 'w', encoding='utf-8') as f:
        f.write(prepare_solution(solution_code))
    with open(os.path.join(work, 'CgMain.java'), 'w', encoding='utf-8') as f:
        f.write(JAVA_DRIVER_HEAD + driver)
    out = os.path.join(work, 'out')
    c = subprocess.run([javac, '-encoding', 'UTF-8', '-nowarn', '-Xlint:none', '-d', out,
                        'Solution.java', 'CgMain.java'],
                       cwd=work, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=compile_timeout)
    if c.returncode != 0:
        msg = clean(c.stderr + c.stdout, work)
        msg = '\n'.join(l for l in msg.splitlines() if not re.match(r'^(Note:|\d+ errors?$)', l))
        return {'compileError': msg or 'Compilation failed.'}
    return execute([java_for(javac), '-XX:+UseSerialGC', '-XX:TieredStopAtLevel=1', '-Dfile.encoding=UTF-8',
                    '-Dstdout.encoding=UTF-8', '-cp', out, 'CgMain'], work)
