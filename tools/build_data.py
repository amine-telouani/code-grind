import csv, json, sys, os, glob
src, out = sys.argv[1], sys.argv[2]
probs = {}
for f in glob.glob(os.path.join(src, '*', '*.csv')):
    with open(f, encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            link = (r.get('Link') or '').strip().rstrip('/')
            if not link: continue
            slug = link.split('/problems/')[-1].split('/')[0]
            p = probs.setdefault(slug, {'slug': slug, 'title': r['Title'].strip(),
                 'difficulty': r['Difficulty'].strip().capitalize(), 'topics': set(), 'hits': 0, 'freq': 0.0})
            p['topics'].update(t.strip() for t in (r.get('Topics') or '').split(',') if t.strip())
            p['hits'] += 1
            try: p['freq'] += float(r.get('Frequency') or 0)
            except ValueError: pass
items = list(probs.values())
mx = max(p['freq'] for p in items) or 1
for p in items:
    p['topics'] = sorted(p['topics'])
    p['popularity'] = round(100 * p['freq'] / mx, 1)
    del p['hits'], p['freq']
items.sort(key=lambda p: -p['popularity'])
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, 'w', encoding='utf-8') as fh:
    fh.write('window.PROBLEMS = ' + json.dumps(items, separators=(',', ':'), ensure_ascii=False) + ';\n')
from collections import Counter
print(len(items), Counter(p['difficulty'] for p in items), len({t for p in items for t in p['topics']}))
print(items[:3])
