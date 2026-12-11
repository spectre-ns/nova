"""A text summary of a profiling run's results (profiling branch only). Usage: python tests/prof/summarize.py <dir>

Reads every ``*.jsonl`` the plugin (tests/prof/nova_prof.py) wrote in <dir>, the cProfile files in <dir>/cprofile,
and <dir>/collect.jsonl (each test's kind of hub), and prints: each test's setup, call and teardown with the timers
that make them up; the same grouped by the kind of hub a test starts from and by whether its process had that hub
already (steady), read it from a file (first use: unpickled and filled) or built it; and, from cProfile, the
functions that take the setup and teardown of each group, per test.
"""
import json
import pstats
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path


def kind_of(r):
    lab = r["labels"].get("setup", {})
    fx = set(r.get("fixturenames") or r["fixtures"])
    if "conftest.snapshot_onto" in lab:
        k = "snapshot_onto (on the demo hub)"
    elif "conftest.openteams_demo" in lab:
        k = "openteams SBIR demo"
    elif "worked" in fx:
        k = "worked hub"
    elif "hub" in fx:
        k = "workshop demo hub"
    elif "conftest.snapshot_hub" in lab:
        k = "other snapshot_hub"
    elif "Hub.__init__" in lab:
        k = "Hub() made directly"
    else:
        k = "no hub in setup"
    if "conftest._snapshot" in lab:
        s = "built"
    elif "pickle.loads" in lab or "conftest._fill" in lab:
        s = "first use (unpickle + fill)"
    else:
        s = "steady"
    return k, s


def med(xs):
    return statistics.median(xs) if xs else 0.0


def rng(xs):
    if not xs:
        return "-"
    return f"{med(xs):6.3f} [{min(xs):.3f}-{max(xs):.3f}]"


def per_test(runs):
    print("=" * 120)
    print("EACH TEST (seconds): setup / call / teardown, then the setup and teardown timers (inclusive, total/calls)")
    for name, rows in runs.items():
        if name.startswith("cijob"):  # hundreds of tests: only in the totals and the groups
            continue
        print(f"\n--- run {name}")
        for r in rows:
            k, s = kind_of(r)
            print(f"#{r['seq']:<3} {r['setup']:.3f} / {r['call']:.3f} / {r['teardown']:.3f}  [{k}; {s}]  "
                  f"{r['test'].split('::')[-1][:80]}")
            for ph in ("setup", "teardown"):
                lab = r["labels"].get(ph, {})
                if lab:
                    print(f"      {ph}: " + ", ".join(f"{k2}={v[0]:.3f}/{v[1]}" for k2, v in
                                                     sorted(lab.items(), key=lambda x: -x[1][0]) if v[0] >= 0.002))
                m = r["mongo"].get(ph, {})
                if m:
                    print(f"      {ph} mongo: {sum(v[0] for v in m.values()):.3f}s server time, "
                          f"{sum(v[1] for v in m.values())} commands: " +
                          ", ".join(f"{k2} {v[0]:.3f}/{v[1]}" for k2, v in
                                    sorted(m.items(), key=lambda x: -x[1][0])[:8]))


def grouped(runs):
    print("\n" + "=" * 120)
    print("BY KIND OF HUB AND STATE, over every run: median [min-max] seconds per test")
    groups = defaultdict(list)
    for name, rows in runs.items():
        if "cprofile" in name:  # its times carry the profiler's overhead
            continue
        for r in rows:
            groups[(name.split("-")[0],) + kind_of(r)].append(r)
    for (fam, k, s), rows in sorted(groups.items()):
        print(f"\n### [{fam} runs] {k}; {s}: {len(rows)} tests")
        for ph in ("setup", "call", "teardown"):
            print(f"  {ph:9s} wall      {rng([r[ph] for r in rows])}")
        for ph in ("setup", "teardown", "call"):
            labels = sorted({lb for r in rows for lb in r["labels"].get(ph, {})})
            vals = {lb: [r["labels"].get(ph, {}).get(lb, [0.0, 0])[0] for r in rows] for lb in labels}
            for lb in sorted(labels, key=lambda x: -med(vals[x])):
                if max(vals[lb]) >= 0.002:
                    calls = med([r["labels"].get(ph, {}).get(lb, [0, 0])[1] for r in rows])
                    print(f"  {ph:9s} {lb:34s} {rng(vals[lb])}  ({calls:g} calls)")
            cmds = sorted({c for r in rows for c in r["mongo"].get(ph, {})})
            tot = [sum(v[0] for v in r["mongo"].get(ph, {}).values()) for r in rows]
            n = [sum(v[1] for v in r["mongo"].get(ph, {}).values()) for r in rows]
            if cmds:
                print(f"  {ph:9s} mongo server time {rng(tot)} over {med(n):g} commands (median): " +
                      ", ".join(f"{c} {med([r['mongo'].get(ph, {}).get(c, [0, 0])[1] for r in rows]):g}x/"
                                f"{med([r['mongo'].get(ph, {}).get(c, [0, 0])[0] for r in rows]) * 1000:.1f}ms"
                                for c in sorted(cmds, key=lambda c: -med([r['mongo'].get(ph, {}).get(c, [0, 0])[0]
                                                                           for r in rows]))[:9]))
        for lb in ("setup",):
            fx = sorted({f for r in rows for f in r["fixtures"]})
            vals = {f: [r["fixtures"].get(f, 0.0) for r in rows] for f in fx}
            print("  fixtures' own setup: " + ", ".join(f"{f} {rng(vals[f])}" for f in sorted(fx, key=lambda f: -med(vals[f]))
                                                       if max(vals[f]) >= 0.002))


def totals(runs):
    print("\n" + "=" * 120)
    print("TOTALS PER RUN (seconds summed over its tests): where the time goes")
    for name, rows in runs.items():
        if not rows:
            continue
        su, ca, td = (sum(r[ph] for r in rows) for ph in ("setup", "call", "teardown"))
        all_ = su + ca + td or 1.0
        print(f"\n--- {name}: {len(rows)} tests; setup {su:.1f} ({su / all_:.0%}), call {ca:.1f} ({ca / all_:.0%}), "
              f"teardown {td:.1f} ({td / all_:.0%})")
        states = Counter(kind_of(r) for r in rows)
        for (k, s), n in states.most_common():
            sel = [r for r in rows if kind_of(r) == (k, s)]
            print(f"    {n:4d} {k}; {s}: setup {sum(r['setup'] for r in sel):.1f}, "
                  f"teardown {sum(r['teardown'] for r in sel):.1f}")
        for ph, tot in (("setup", su), ("teardown", td), ("call", ca)):
            agg = defaultdict(float)
            for r in rows:
                for lb, v in r["labels"].get(ph, {}).items():
                    agg[lb] += v[0]
            m = sum(sum(v[0] for v in r["mongo"].get(ph, {}).values()) for r in rows)
            print(f"  {ph}: mongo server time {m:.1f}; " + ", ".join(
                f"{lb} {v:.1f}" for lb, v in sorted(agg.items(), key=lambda x: -x[1]) if v >= 0.05 * max(tot, 0.01)))


def short(fn):
    file, line, name = fn
    for cut in ("/site-packages/", "/nova/nova/", "/tests/", "/lib/python3"):
        if cut in file:
            file = file.split(cut, 1)[1]
            break
    return f"{file}:{line}({name})"


def profiles(d, runs):
    pdir = d / "cprofile"
    if not pdir.is_dir():
        return
    print("\n" + "=" * 120)
    print("cPROFILE, per test (seconds, averaged over the tests of a group; cProfile adds overhead to Python-heavy parts)")
    index = {}
    for rows in runs.values():
        for r in rows:
            index[(r["pid"], r["seq"])] = r
    groups = defaultdict(list)
    for f in sorted(pdir.glob("*.prof")):
        pid, seq = f.name.split("-")[:2]
        phase = f.stem.rsplit("-", 1)[1]
        r = index.get((int(pid), int(seq)))
        if r is None:
            continue
        groups[(kind_of(r), phase)].append(f)
    for ((k, s), phase), files in sorted(groups.items()):
        st = pstats.Stats(*[str(f) for f in files])
        n = len(files)
        total = st.total_tt / n
        print(f"\n### {k}; {s}; {phase}: {n} tests, {total:.3f} s profiled per test")
        rows = sorted(st.stats.items(), key=lambda kv: -kv[1][3])
        print("  by cumulative time (s/test, calls/test):")
        shown = 0
        for fn, (cc, nc, tt, ct, _) in rows:
            if shown >= 45 or ct / n < 0.002:
                break
            if fn[0] == "~" and fn[2].startswith("<method 'disable'"):
                continue
            print(f"    {ct / n:7.3f} {nc / n:8.0f}  {short(fn)}")
            shown += 1
        print("  by own time (s/test, calls/test):")
        for fn, (cc, nc, tt, ct, _) in sorted(st.stats.items(), key=lambda kv: -kv[1][2])[:25]:
            print(f"    {tt / n:7.3f} {nc / n:8.0f}  {short(fn)}")


def collected(d, runs):
    f = d / "collect.jsonl"
    if not f.exists():
        return
    rows = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    print("\n" + "=" * 120)
    print(f"THE SUITE: {len(rows)} tests collected; by what their fixtures (and the functions of tests/ those call) start")
    c = Counter()
    for r in rows:
        fx = set(r["fixtures"])
        kinds = set(r["kinds"])
        if "snapshot_onto" in kinds:
            k = "snapshot_onto"
        elif "openteams_demo" in kinds:
            k = "openteams_demo"
        elif "worked" in fx:
            k = "worked hub (hub fixture)"
        elif "hub" in fx:
            k = "workshop demo hub (hub fixture)"
        elif "snapshot_hub" in kinds:
            k = "other snapshot_hub"
        elif "Hub" in kinds:
            k = "Hub(...) made in a fixture or the test"
        else:
            k = "none of these seen"
        c[k] += 1
    for k, v in c.most_common():
        print(f"  {v:5d}  {k}")


def main():
    d = Path(sys.argv[1])
    runs = {}
    for f in sorted(d.glob("*.jsonl")):
        if f.name == "collect.jsonl":
            continue
        runs[f.stem] = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    per_test(runs)
    totals(runs)
    grouped(runs)
    collected(d, runs)
    profiles(d, runs)


if __name__ == "__main__":
    main()
