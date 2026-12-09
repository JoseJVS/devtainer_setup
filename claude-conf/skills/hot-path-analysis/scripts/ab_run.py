#!/usr/bin/env python3
"""Same-session, interleaved A/B timing of two commands.

Usage:
  ab_run.py --a "CMD_A" --b "CMD_B" --out DIR [--rounds 4] [--metric REGEX ...]
            [--prefix "taskset -c 4"] [--env K=V ...] [--warmup 1]

Runs A and B alternately in repeated ABBA blocks (A B B A A B B A ...), so slow drifts
(thermal, frequency, background load) hit both sides equally. A round runs each
side once: --rounds 8 gives 8 runs per side. Pass the same command as --a and
--b for an A-vs-A run: its spread is the noise band a real A/B must exceed. Each run's stdout
and stderr are saved under DIR/runs/. Every --metric is a regex with one
capture group, searched line by line (^ and $ anchor lines; e.g.
'wall_ms ([0-9.]+)' or '^([0-9]+),,cpu_core/cycles/u' for perf stat -x,); without --metric the wall time of
the whole command is used. Prints per metric: median, min, max per side and
the ratio median(B)/median(A) (> 1 = B larger: slower for times, faster for
throughput metrics), and the range of the paired
per-round ratios B/A (each round's A and B run back to back), and writes
DIR/summary.txt; --out - writes nothing and prints only.
With 2 samples per side, one disturbed run moves the median: rerun the
affected command alone with more rounds before concluding.
"""
import argparse, os, re, shlex, statistics, subprocess, sys, time

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--a', required=True); ap.add_argument('--b', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rounds', type=int, default=4, help='ABBA rounds; each round runs each side once')
    ap.add_argument('--metric', action='append', default=[])
    ap.add_argument('--prefix', default='', help='pinning/launcher prefix, e.g. "taskset -c 4"')
    ap.add_argument('--env', action='append', default=[], metavar='K=V')
    ap.add_argument('--warmup', type=int, default=1, help='untimed runs per side first')
    o = ap.parse_args()
    if o.rounds < 1:
        sys.exit('--rounds must be at least 1')
    for rx in o.metric:
        if re.compile(rx).groups < 1:
            sys.exit(f'--metric {rx!r} needs one capture group around the number')
    for e in o.env:
        if '=' not in e:
            sys.exit(f'--env {e!r} must be KEY=VALUE')
    save = o.out != '-'
    if save:
        os.makedirs(os.path.join(o.out, 'runs'), exist_ok=True)
    env = dict(os.environ, **dict(e.split('=', 1) for e in o.env))
    cmds = {'A': o.a, 'B': o.b}
    def run(side):
        # the prefix (pinning) must apply to the whole command line, including
        # 'VAR=x cmd', 'cd d && cmd' or 'a; b': run it through sh -c
        full = (o.prefix + ' sh -c ' + shlex.quote(cmds[side])) if o.prefix else cmds[side]
        t0 = time.perf_counter()
        p = subprocess.run(full, shell=True, env=env, capture_output=True, text=True)
        dt = time.perf_counter() - t0
        if p.returncode != 0:
            sys.exit(f'{side} failed ({p.returncode}): {full}\n{p.stderr[-2000:]}')
        return p.stdout + p.stderr, dt
    for side in 'AB':
        for _ in range(o.warmup):
            run(side)
    order = []
    for r in range(o.rounds):
        order += ['A', 'B'] if r % 2 == 0 else ['B', 'A']
    samples = {'A': [], 'B': []}
    for k, side in enumerate(order):
        text, dt = run(side)
        if save:
            with open(os.path.join(o.out, 'runs', f'{k:03d}_{side}.txt'), 'w') as f:
                f.write(text)
        vals = {'wall_s': dt}
        for rx in o.metric:
            m = re.search(rx, text, re.M)   # ^ and $ match at line boundaries
            if not m:
                sys.exit(f'metric {rx!r} not found in run {k} ({side})')
            vals[rx] = float(m.group(1))
        samples[side].append(vals)
    keys = o.metric or ['wall_s']
    lines = [f'A: {o.a}', f'B: {o.b}', f'prefix: {o.prefix!r}; order: {" ".join(order)}']
    for key in keys:
        a = [v[key] for v in samples['A']]; b = [v[key] for v in samples['B']]
        ma, mb = statistics.median(a), statistics.median(b)
        if ma == 0 or 0 in a:
            lines.append(f'{key}: A median {ma:.6g}, B median {mb:.6g} (ratio undefined: zero in A)')
            continue
        paired = sorted(y / x for x, y in zip(a, b))
        lines.append(f'{key}: A median {ma:.6g} [{min(a):.6g}..{max(a):.6g}]  '
                     f'B median {mb:.6g} [{min(b):.6g}..{max(b):.6g}]  B/A {mb / ma:.4f}  '
                     f'paired B/A [{paired[0]:.4f}..{paired[-1]:.4f}] n={len(paired)}')
    text = '\n'.join(lines)
    print(text)
    if save:
        with open(os.path.join(o.out, 'summary.txt'), 'w') as f:
            f.write(text + '\n')

main()
