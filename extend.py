"""Supplementary batch, concurrency and asymmetric pushdown experiments."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime
import random
from statistics import median
import threading
import time

from cluster import ROOT, connect, nodes, Path
from run import setup, save, source, scans

QUERIES = {k: source(v) for k, v in zip("BDH", ["detail", "partial", "hybrid"])}
SIZES = [100, 250, 500, 1000, 2500, 5000, 10000, 25000]


def display(name, lines):
    print("\033[2J\033[H" if CAPTURE else "", end="")
    print(f"\033[1;36m{datetime.now():%H:%M:%S}   pg-fdw-lab / {name}\033[0m")
    print("-" * 78)
    print("\n".join(lines))
    print(f"\033[1;32m[OK] {name}\033[0m", flush=True)
    if CAPTURE:
        time.sleep(1.1)


def load(shards, pair):
    for i, (db, g) in enumerate(zip(shards, pair), 1):
        db.execute("DROP TABLE IF EXISTS sales")
        db.execute(source("data").format(rows=300000, groups=g, shard=i))
        db.execute("VACUUM ANALYZE sales")


def timed(db, k, expected):
    start = time.perf_counter_ns()
    result = db.execute(QUERIES[k]).fetchall()
    ms = (time.perf_counter_ns() - start) / 1e6
    if result != expected:
        raise ValueError("Ordered result mismatch")
    return ms


def plan(db, sql, out):
    obj = db.execute("EXPLAIN (ANALYZE, VERBOSE, BUFFERS, FORMAT JSON) " + sql).fetchone()[0][0]
    save(out, obj)
    return obj["Plan"]


def batch(db, out, expected, rng):
    values = {(n, k): [] for n in SIZES for k in "BD"}
    with (out / "batch.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["round", "size", "case", "ms"])
        for r in range(7):
            for n, k in rng.sample(list(values), len(values)):
                for i in (1, 2):
                    db.execute(f"ALTER FOREIGN TABLE sales_{i} OPTIONS (SET fetch_size '{n}')")
                ms = timed(db, k, expected)
                if r:
                    values[n, k].append(ms)
                    w.writerow([r, n, k, ms])
    for i in (1, 2):
        db.execute(f"ALTER FOREIGN TABLE sales_{i} OPTIONS (SET fetch_size '5000')")
    display("batch", ["groups/shard = 1000    rows/shard = 300000    repeats = 6",
                      "fetch_size     detail ms    partial ms     ratio"] +
            [f"{n:10}   {median(values[n,'B']):11.2f}   {median(values[n,'D']):11.2f}   "
             f"{median(values[n,'B'])/median(values[n,'D']):6.2f}x" for n in SIZES])


def concurrent(dbs, out, expected, rng):
    points = [(n, k) for n in (1, 2, 4, 8) for k in "BD"]
    summary = {p: [] for p in points}
    with ThreadPoolExecutor(max_workers=8) as pool, (out / "clients.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["round", "clients", "case", "slot", "step", "ms", "wall_ms"])
        for r in range(1, 6):
            for n, k in rng.sample(points, len(points)):
                gate = threading.Barrier(n, timeout=15)

                def worker(db):
                    gate.wait()
                    start = time.perf_counter_ns()
                    times = [timed(db, k, expected) for _ in range(3)]
                    return start, times, time.perf_counter_ns()

                results = list(pool.map(worker, dbs[:n]))
                wall = (max(x[2] for x in results) - min(x[0] for x in results)) / 1e6
                summary[n,k].append(3000 * n / wall)
                for i, (_, times, _) in enumerate(results):
                    for j, ms in enumerate(times):
                        writer.writerow([r, n, k, i+1, j+1, ms, wall])
                f.flush()
    display("clients", ["mode: closed loop / 3 queries per session / 5 rounds",
                        "clients    detail qps   partial qps   speedup"] +
            [f"{n:7}   {median(summary[n,'B']):11.2f}   {median(summary[n,'D']):11.2f}   "
             f"{median(summary[n,'D'])/median(summary[n,'B']):6.2f}x" for n in (1,2,4,8)])


def mixed(db, shards, out, rng):
    rows = []
    with (out / "mixed.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["g1", "g2", "round", "case", "ms"])
        for g in (1000, 30000, 150000, 300000):
            load(shards, (g, 300000))
            expected = db.execute(QUERIES["B"]).fetchall()
            values = {k: [] for k in QUERIES}
            for k in values:
                p = plan(db, QUERIES[k], out / f"mixed-{g}-{k}.json")
                flags = ["GROUP BY" in x["Remote SQL"] for x in scans(p)]
                if sum(flags) != {"B": 0, "D": 2, "H": 1}[k]:
                    raise ValueError(flags)
                timed(db, k, expected)
            for r in range(1, 9):
                for k in rng.sample(list(values), 3):
                    ms = timed(db, k, expected)
                    w.writerow([g, 300000, r, k, ms])
                    values[k].append(ms)
            rows.append(f"{g:8}    300000   " + "".join(f"{median(v):12.2f}" for v in values.values()))
    display("mixed", ["B: detail   D: both partial   H: only shard 1 partial",
                      "  G1          G2         B (ms)      D (ms)      H (ms)", *rows,
                      "8 interleaved rounds per pair; ordered Top 20 matched."])


def main(out, base):
    rng = random.Random(2028)
    out.mkdir(parents=True, exist_ok=False)
    with ExitStack() as stack:
        pw = stack.enter_context(nodes(base))
        db, *shards = [stack.enter_context(connect(base + i, pw)) for i in (0,1,2)]
        setup(db, base, pw)
        db.execute("SET search_path TO direct_5000, public")
        load(shards, (1000,1000))
        info = [s.execute("SELECT inet_server_port(),pg_backend_pid(),current_setting('server_version')").fetchone()
                for s in (db,*shards)]
        counts = [s.execute("SELECT count(*),count(distinct sku),sum(cents) FROM sales").fetchone() for s in shards]
        save(out / "nodes.json", {"nodes":info, "counts":counts})
        display("nodes", ["SELECT inet_server_port(), pg_backend_pid(), current_setting('server_version');",
                          "role           port      pid   version"] +
                [f"{role:12}  {port:5}  {pid:7}   {v}" for role,(port,pid,v) in zip(["coordinator","shard_1","shard_2"],info)]
                + ["", "SELECT count(*), count(distinct sku), sum(cents) FROM sales;"]
                + [f"shard_{i}   rows={n:>7}  groups={g:>5}  total={v:>13}" for i,(n,g,v) in enumerate(counts,1)])
        expected = db.execute(QUERIES["B"]).fetchall()
        log = []
        for k in "BD":
            p = plan(db, QUERIES[k], out / f"direct-{k}.json")
            log.append(f"{k}    Limit: {p['Actual Rows']} rows   root time: {p['Actual Total Time']:.3f} ms")
            for i, scan in enumerate(scans(p), 1):
                log.append(f"  srv{i}  {scan['Actual Rows']:6} rows   {scan['Remote SQL']}")
            for i, shard in enumerate(shards,1):
                plan(shard, list(scans(p))[i-1]["Remote SQL"], out / f"worker-{i}-{k}.json")
        display("plans", ["EXPLAIN (ANALYZE, VERBOSE, BUFFERS, FORMAT JSON)", *log,
                          f"Top 1: sku={expected[0][0]}  revenue={expected[0][1]} cents"])
        batch(db, out, expected, rng)
        with ExitStack() as pool:
            dbs = [pool.enter_context(connect(base, pw)) for _ in range(8)]
            for client in dbs:
                client.execute("SET search_path TO direct_5000, public")
                for k in "BD":
                    timed(client, k, expected)
            concurrent(dbs, out, expected, rng)
        mixed(db, shards, out, rng)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--base", type=int, default=55420)
    cli.add_argument("--out", type=Path, default=ROOT / "runs" / time.strftime("extra-%Y%m%d-%H%M%S"))
    cli.add_argument("--capture", action="store_true")
    args = cli.parse_args()
    CAPTURE = args.capture
    main(args.out, args.base)
