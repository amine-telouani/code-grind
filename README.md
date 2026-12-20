# CodeGrind

A LeetCode-style practice app with **3,396 interview problems** in one flat list. It's a static site that runs offline with no build step and no dependencies.

The problem set comes from [liquidslr/leetcode-company-wise-problems](https://github.com/liquidslr/leetcode-company-wise-problems). That repo groups problems by company. CodeGrind merges every list, removes duplicates, and drops the company grouping, so you get a single problem bank.

| Easy | Medium | Hard | Topics |
|-----:|-------:|-----:|-------:|
| 813  | 1,808  | 775  | 174    |

## Features

**Problem list**
- Search by title
- Filter by difficulty, status (Todo / Attempted / Solved / Starred) and topic. Picking several topics shows problems that have all of them.
- Sort by popularity, title or difficulty
- 🎲 Random: picks an unsolved problem from the current filter
- Star problems to build your own list

**Problem workspace**
- Difficulty, topic tags, and similar problems based on shared topics
- A button that opens the full problem statement and judge on LeetCode
- A code editor for Python, JavaScript, TypeScript, Java, C++, Go, Rust and C#. It auto-indents, pairs brackets, supports Tab / Shift+Tab, and autosaves.
- A notes tab and a timer for each problem
- Prev / Next follow your current filtered list
- A resizable split view

**Progress**
- Solved counts by difficulty and by topic
- Recently solved problems
- Export / import your progress as JSON

Progress, notes and code are saved in your browser's `localStorage`. Nothing leaves your machine.

## Running it

Open `index.html` in a browser.

Or serve the folder:

```bash
python -m http.server 5173
# then open http://localhost:5173
```

### Keyboard shortcuts

| Key | Action |
|-----|--------|
| `/` | Focus search |
| `R` | Random problem |
| `Ctrl` + `S` | Save code |
| `Esc` | Back to the list |

## Popularity score

Each source list gives every problem a frequency. A problem's popularity is the sum of its frequencies across all lists, scaled so the top problem (Two Sum) scores 100.

## Refreshing the problem data

`data/problems.js` is generated from the source repo. To rebuild it:

```bash
git clone --depth 1 https://github.com/liquidslr/leetcode-company-wise-problems src-data
python tools/build_data.py src-data data/problems.js
```

## Project structure

```
index.html            page shell and view templates
styles.css            dark theme
app.js                routing, list, workspace, editor, progress
data/problems.js      generated problem dataset (window.PROBLEMS)
tools/build_data.py   merges the source CSVs into data/problems.js
```

## Notes

- The source data has titles, links, difficulty and topics, but no problem statements. Use **Open problem on LeetCode** to read the full statement and submit.
- Starter code is a generic stub, not the problem's real function signature.
- The source repo's acceptance-rate column is unreliable, so CodeGrind doesn't show it.

Problem titles and links belong to LeetCode. This project isn't affiliated with LeetCode.
