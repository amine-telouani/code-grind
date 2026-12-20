"""Build data/problems.js from liquidslr/leetcode-company-wise-problems.

Usage: python tools/build_data.py <path-to-cloned-repo> data/problems.js [--offline]

Merges every company CSV into one deduplicated list (company info is dropped),
then enriches each problem with its number, premium flag and acceptance rate
from LeetCode's public problem list (skip with --offline).
"""
import csv, glob, json, os, sys, time, urllib.request

GQL = 'https://leetcode.com/graphql'
LIST_QUERY = '''query q($skip:Int,$limit:Int){ questionList(categorySlug: "", limit: $limit, skip: $skip, filters: {}) {
  total: totalNum data { questionFrontendId isPaidOnly titleSlug acRate } } }'''


def gql(query, variables):
    req = urllib.request.Request(GQL, data=json.dumps({'query': query, 'variables': variables}).encode(),
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0',
                                          'Referer': 'https://leetcode.com/problemset/'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)['data']


def fetch_meta():
    meta, skip, total = {}, 0, None
    while total is None or skip < total:
        d = gql(LIST_QUERY, {'skip': skip, 'limit': 100})['questionList']
        total = d['total']
        for q in d['data']:
            meta[q['titleSlug']] = q
        skip += 100
        print(f'  meta {min(skip, total)}/{total}', end='\r', flush=True)
        time.sleep(0.3)
    print()
    return meta


def main():
    src, out = sys.argv[1], sys.argv[2]
    offline = '--offline' in sys.argv
    probs = {}
    for f in glob.glob(os.path.join(src, '*', '*.csv')):
        with open(f, encoding='utf-8', newline='') as fh:
            for r in csv.DictReader(fh):
                link = (r.get('Link') or '').strip().rstrip('/')
                if not link:
                    continue
                slug = link.split('/problems/')[-1].split('/')[0]
                p = probs.setdefault(slug, {'slug': slug, 'title': r['Title'].strip(),
                                            'difficulty': r['Difficulty'].strip().capitalize(),
                                            'topics': set(), 'freq': 0.0})
                p['topics'].update(t.strip() for t in (r.get('Topics') or '').split(',') if t.strip())
                try:
                    p['freq'] += float(r.get('Frequency') or 0)
                except ValueError:
                    pass

    items = list(probs.values())
    mx = max(p['freq'] for p in items) or 1
    meta = {} if offline else fetch_meta()
    for p in items:
        p['topics'] = sorted(p['topics'])
        p['popularity'] = round(100 * p.pop('freq') / mx, 1)
        m = meta.get(p['slug'])
        if m:
            p['id'] = int(m['questionFrontendId']) if m['questionFrontendId'].isdigit() else m['questionFrontendId']
            p['paid'] = bool(m['isPaidOnly'])
            p['acRate'] = round(m['acRate'], 1)
    items.sort(key=lambda p: -p['popularity'])

    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write('window.PROBLEMS = ' + json.dumps(items, separators=(',', ':'), ensure_ascii=False) + ';\n')
    paid = sum(1 for p in items if p.get('paid'))
    print(f'{len(items)} problems written to {out} ({paid} premium, {sum(1 for p in items if "id" in p)} with metadata)')


if __name__ == '__main__':
    main()
