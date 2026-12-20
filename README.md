# CodeGrind

A LeetCode-style practice app you run on your own machine. Pick a problem, read the statement, write your solution, and press **Run** to check it against test cases, all in one place.

It has **3,396 interview problems** in one flat list, taken from [liquidslr/leetcode-company-wise-problems](https://github.com/liquidslr/leetcode-company-wise-problems). That repo groups problems by company. CodeGrind merges every list, removes duplicates and drops the company grouping.

| Easy | Medium | Hard | Can be run locally |
|-----:|-------:|-----:|-----------------:|
| 813  | 1,808  | 775  | ~2,800           |

## Quick start

You need **Python 3.9+**. Each other language needs its usual toolchain on your `PATH`:

| Language | Needs | Typical run time |
|---|---|---|
| Python 3 | nothing extra | instant |
| JavaScript | [Node.js](https://nodejs.org) | instant |
| Java | a JDK, 17 or newer. Found through `JAVA_HOME`, `PATH`, or the usual install folders (`Program Files\Java`, Adoptium, Microsoft, Zulu, Corretto, IntelliJ's `~/.jdks`); the newest is used | ~1.5 s |
| C++ (C++17) | `g++`, e.g. [MSYS2](https://www.msys2.org) `mingw-w64-ucrt-x86_64-gcc` | ~1–2 s |
| C (GNU11) | `gcc`, same package | ~0.5 s |
| Rust (2021) | `rustc`, from [rustup.rs](https://rustup.rs) | ~1.5 s |
| C# | the [.NET SDK](https://dotnet.microsoft.com/download) | ~2–3 s |

The language menu only offers languages that can actually run: ones with a LeetCode starter for that problem and a toolchain on this machine.

```bash
python server.py
```

On Windows you can double-click `start.bat` instead.

The app opens at http://127.0.0.1:5173. Opening `index.html` directly still shows the problem list, but statements and Run need the server.

## Features

**Solving**
- Full problem statements with examples, images and constraints, plus the problem's hints
- The real starter code for each problem
- **Run** (`Ctrl+Enter`) runs your code locally against test cases in **Python, JavaScript, Java, C++, C, Rust or C#**. You get a LeetCode-style verdict: Accepted, Wrong Answer, Runtime Error, Compile Error or Time Limit Exceeded.
- For each test case: the input, your output, the expected output, anything you printed, and the error with line numbers
- Test cases work like LeetCode's Testcase tab. The examples come pre-filled with their expected answers. You can edit them, add your own and give them expected outputs. Custom cases are saved for each problem.
- Linked lists (`ListNode`), binary trees (`TreeNode`), class-design problems (LRU Cache and similar) and in-place problems (Rotate Image and similar) are converted for you, just like on LeetCode, in every runnable language. That includes C's pointer-plus-size conventions (`int* nums, int numsSize, int* returnSize`, `returnColumnSizes`) and the `NumArray* numArrayCreate(...)` style for C design problems.
- Crashes are reported per test case: segfaults and stack overflows (C/C++), panics (Rust) and exceptions (Java, C++, C#, including `StackOverflowError`), with the line in your code where possible. Compile errors point at your file and line, for example `Solution.java:3` or `solution.cpp:4:22`.
- Java works the way it does on LeetCode: `java.util.*`, streams and the other usual imports are available, and `public class LRUCache extends LinkedHashMap<…>` works as-is.
- Answers that can come in any order are accepted in any order
- When every test case passes, the problem is marked solved automatically
- The editor auto-indents, pairs brackets and autosaves. There's also a timer and a notes tab for each problem.

**Browsing**
- Search by title or problem number
- Filter by difficulty, status (Todo / Attempted / Solved / Starred) and topic
- "Only problems I can run" (on by default) hides premium and SQL/shell/concurrency problems
- Sort by popularity, title or difficulty
- 🎲 Random: picks an unsolved problem from the current filter

**Progress:** solved counts by difficulty and by topic, recently solved problems, and JSON export / import.

Progress, notes and code are saved in your browser's `localStorage`.

### Keyboard shortcuts

| Key | Action |
|-----|--------|
| `Ctrl` + `Enter` | Run code |
| `Ctrl` + `S` | Save code |
| `/` | Focus search |
| `R` | Random problem |
| `Esc` | Back to the list |

## How it works

```
browser  ──►  server.py  ──►  LeetCode public API (statement, examples, starter code)
                 │              cached in ./cache/ after the first visit
                 ├──►  runner/harness.py | runner/harness.js      (Python, JavaScript)
                 └──►  runner/compiled.py → javac / gcc / g++ / rustc / dotnet  (Java, C, C++, Rust, C#)
                        runs your code on each test case in a subprocess (10 s limit)
```

- **Statements** are fetched from LeetCode's public API the first time you open a problem, then cached in `cache/`. The cache is git-ignored, so problem content is never committed.
- **Expected outputs** come from the examples in each statement. Custom test cases have an expected output only if you enter one.
- **Judging:** the server converts each input to real arguments, calls your function or class, and compares the result with the expected output. Floats match within a tolerance of 1e-5.
- **Compiled languages:** `runner/compiled.py` generates a driver program around your code. The test inputs are written into it as typed literals (`vector<int>{2,7,11,15}`, `vec![...]`, `int[] {...}` plus a size), so no language needs a JSON parser. The driver calls your solution once per test case and prints each result as JSON. C++ uses a precompiled `<bits/stdc++.h>` (built once into `cache/pch/`), and C# builds a small project in `cache/dotnet/`.

### Limits

- **Your code is checked against the example cases and any cases you add, not against LeetCode's hidden test cases.** Passing here means your code is right on those inputs. It doesn't prove it handles every edge case or is fast enough.
- Run supports **Python, JavaScript, Java, C++, C, Rust and C#**. Those are the only languages the menu offers.
- C++ includes all of `<bits/stdc++.h>`. C has the standard headers but not LeetCode's `uthash`. In Rust, only the standard library is available.
- **Premium problems** (501) show no statement, because LeetCode only gives that content to Premium accounts.
- **SQL, shell and concurrency problems**, and problems with a custom judge (graph `Node`, random pointers, interactive APIs), can't be run locally. The app tells you when that's the case.
- Some problems accept several correct answers ("return any valid…"). A different valid answer can show as Wrong Answer.
- In JavaScript, `MinPriorityQueue`, `MaxPriorityQueue` and `PriorityQueue` are available, like on LeetCode. Other preloaded libraries (lodash) aren't.

## Run it in the cloud for free: GitHub Codespaces

No install and no server to manage: a GitHub Codespace is a cloud machine with all 7 languages set up. It's free for personal GitHub accounts (120 core-hours a month, about 60 hours on the default 2-core machine).

1. On this repo's GitHub page, click **Code → Codespaces → Create codespace on main**.
2. The first time, the toolchain image builds (about 5–10 minutes), then `tools/selftest.py` checks every language.
3. CodeGrind starts automatically and opens in a new browser tab. If the tab doesn't open, go to the **Ports** tab and click the globe icon next to **5173**.

Next time, reopen the same codespace from **Code → Codespaces**. It starts in under a minute and the app starts with it.

**One-click launch on Windows:** `tools/open-codegrind.ps1` wakes the codespace through the GitHub CLI, waits until the app answers, and opens it in your browser. That takes about 15 seconds from a stopped codespace. Make a desktop shortcut to it with the target below (use `tools\codegrind.ico` as its icon). It needs `gh` signed in with the codespace permission (`gh auth refresh -h github.com -s codespace`).

```
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<repo>\tools\open-codegrind.ps1"
```

- **Private:** the app's address only works for your signed-in GitHub account. Forwarded ports are private by default, so keep port 5173 set to private.
- **It sleeps:** a codespace stops after about 30 minutes of inactivity. Your code and notes are kept in your browser; the codespace keeps its files until you delete it.
- **Free hours:** check usage under GitHub **Settings → Billing**. Without a payment method on file, GitHub stops codespaces when the free hours run out instead of charging you.
- **Inside a codespace,** the server accepts only that codespace's own forwarded address (`<name>-5173.app.github.dev`) besides localhost.

## Deploying (private, password protected)

CodeGrind can run online, but **only behind a password**. It runs submitted code and serves LeetCode's problem statements, so it must stay a private, single-user tool. The server enforces this: it won't listen on a public interface unless `CODEGRIND_PASSWORD` is set (12+ characters). With a password set, every page and API call requires signing in. Sessions last 30 days and end when you change the password.

Vercel and other serverless hosts won't work because the judge needs real compilers. Use one of these:

### Option A: a container host (Fly.io, Render, Railway, Google Cloud Run, a VPS…)

The `Dockerfile` installs Python, Node.js, OpenJDK 17, GCC/G++, Rust and the .NET 8 SDK. During the build, `tools/selftest.py --strict` runs a solution in all 7 languages, so a broken toolchain fails the build instead of the live app.

```bash
docker build -t codegrind .
docker run -p 8080:8080 -e CODEGRIND_PASSWORD='use-a-long-random-password' codegrind
```

On a host: deploy the repo with its Dockerfile, set the secret `CODEGRIND_PASSWORD`, and give the service **at least 1 GB of RAM** (Rust and C# builds need it). The server listens on `$PORT` (default 8080). Expect a large image (about 3 GB). The problem cache inside the container is temporary, so statements are re-fetched after a restart.

### Option B: your own PC through Cloudflare Tunnel

The app keeps running on your machine, with the compilers you already have, and gets a public HTTPS address:

```powershell
$env:CODEGRIND_PASSWORD = 'use-a-long-random-password'
python server.py --no-browser
cloudflared tunnel --url http://127.0.0.1:5173
```

`cloudflared` prints a `https://….trycloudflare.com` address. It changes on every start; a named tunnel on your own domain keeps it fixed. The site is only up while your PC and both commands are running.

### Limits when deployed

- Each run has a 10 s wall-clock limit, plus on Linux 30 s of CPU, 64 MB of output files and 4096 processes, and its process tree is killed on timeout. Code runs as an unprivileged user without access to the server's secrets. That's enough for a private tool, not for letting strangers run code.
- LeetCode may block or challenge requests from cloud servers. If statements fail to load on a host, Option B (your home connection) is the fallback.

## Security

Locally, the server listens on `127.0.0.1` only. Because it executes code, the run endpoint rejects requests from other websites: it checks the Origin and Host headers and requires a custom header. With `CODEGRIND_PASSWORD` set, it also requires a signed session cookie, and logins are throttled. Server-side files (`*.py`, `Dockerfile`, `cache/`, `runner/`, `tools/`) aren't served.

## Refreshing the problem list

`data/problems.js` is generated from the source repo plus LeetCode's public problem list, which supplies problem numbers, premium flags and acceptance rates:

```bash
git clone --depth 1 https://github.com/liquidslr/leetcode-company-wise-problems src-data
python tools/build_data.py src-data data/problems.js
```

## Project structure

```
server.py             local server: static files, problem API + cache, code runner
start.bat             Windows launcher
index.html            page shell and view templates
styles.css            dark theme
app.js                routing, list, workspace, editor, test cases, results
runner/harness.py     Python judge harness
runner/harness.js     JavaScript judge harness (Node vm sandbox)
runner/compiled.py    C / C++ / Rust / C# driver generators and the shared compile-and-run logic
runner/java_gen.py    Java driver generator and JDK discovery
data/problems.js      generated problem list (window.PROBLEMS)
tools/build_data.py   builds data/problems.js
tools/selftest.py     runs a solution in every language (used by the Docker build and Codespaces)
tools/codespace-start.sh  starts the app inside a GitHub Codespace
tools/open-codegrind.ps1  Windows launcher: wakes the codespace and opens the app
.devcontainer/        GitHub Codespaces setup (builds the Dockerfile's toolchains stage)
Dockerfile            container with all 7 toolchains, for private deployment
```

Problem statements and titles belong to LeetCode. This project isn't affiliated with LeetCode. It fetches public problem data for personal practice and doesn't redistribute statements.
