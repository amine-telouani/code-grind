"""Run a tiny solution through the judge in every language (no network needed).

    python tools/selftest.py            # all languages whose toolchain is installed
    python tools/selftest.py --strict   # fail if any language is missing (used by the Dockerfile)

Also warms the caches: builds the C++ precompiled header and restores the C# project.
"""
import json, os, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'runner'))
import compiled  # noqa: E402

META = {'name': 'addAll', 'params': [{'name': 'nums', 'type': 'integer[]'}, {'name': 'k', 'type': 'integer'}],
        'return': {'type': 'integer'}}
INPUTS = ['[1,2,3]\n4', '[]\n-7']
EXPECTED = [10, -7]
CODE = {
    'python': 'class Solution:\n    def addAll(self, nums: List[int], k: int) -> int:\n        return sum(nums) + k\n',
    'javascript': 'var addAll = function(nums, k) { return nums.reduce((a, b) => a + b, 0) + k; };\n',
    'java': 'class Solution {\n    public int addAll(int[] nums, int k) { int s = k; for (int x : nums) s += x; return s; }\n}\n',
    'cpp': 'class Solution {\npublic:\n    int addAll(vector<int>& nums, int k) { int s = k; for (int x : nums) s += x; return s; }\n};\n',
    'c': 'int addAll(int* nums, int numsSize, int k) {\n    int s = k; for (int i = 0; i < numsSize; i++) s += nums[i]; return s;\n}\n',
    'rust': 'impl Solution {\n    pub fn add_all(nums: Vec<i32>, k: i32) -> i32 { nums.iter().sum::<i32>() + k }\n}\n',
    'csharp': 'public class Solution {\n    public int AddAll(int[] nums, int k) { int s = k; foreach (var x in nums) s += x; return s; }\n}\n',
}


def run_harness(lang, code):
    import shutil
    exe = sys.executable if lang == 'python' else shutil.which('node')
    if not exe:
        return None
    script = os.path.join(ROOT, 'runner', 'harness.py' if lang == 'python' else 'harness.js')
    with tempfile.TemporaryDirectory() as tmp:
        job = os.path.join(tmp, 'job.json')
        with open(job, 'w', encoding='utf-8') as f:
            json.dump({'code': code, 'meta': META, 'inputs': INPUTS}, f)
        cmd = [exe, '-I', script, job] if lang == 'python' else [exe, script, job]
        p = compiled.run_proc(cmd, 60, tmp, limits=True)
    return json.loads(p.stdout.split('@@CODEGRIND_RESULT@@', 1)[1])


def main():
    strict = '--strict' in sys.argv
    failed = False
    for lang, code in CODE.items():
        t0 = time.time()
        if lang in ('python', 'javascript'):
            res = run_harness(lang, code)
            if res is None:
                print(f'{lang:11} SKIP (not installed)')
                failed |= strict
                continue
        else:
            if not compiled.tool(lang):
                print(f'{lang:11} SKIP (not installed)')
                failed |= strict
                continue
            with tempfile.TemporaryDirectory() as tmp:
                res = compiled.run(lang, code, META, code, INPUTS, tmp)
        outs = [r.get('output') for r in res.get('results', [])]
        ok = outs == EXPECTED
        detail = '' if ok else f'  got {res.get("compileError") or res.get("results")}'
        print(f'{lang:11} {"OK  " if ok else "FAIL"} {time.time() - t0:5.1f}s{detail}', flush=True)
        failed |= not ok
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
