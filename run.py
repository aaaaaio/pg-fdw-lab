"""Build a three-node FDW lab, run interleaved queries and collect separate traces."""
import argparse
from contextlib import ExitStack
import csv
import json
import os
from pathlib import Path
import platform
import random
import statistics
import time

from cluster import ROOT, nodes, connect, psycopg
from observe import relay, sample, traffic

CASES = {"A": ("detail", 100), "B": ("detail", 5000),
         "C": ("partial", 100), "D": ("partial", 5000)}


def source(name):
    return (ROOT / "sql" / (name + ".sql")).read_text(encoding="utf8")


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def setup(db, base, password):
    db.execute("CREATE EXTENSION postgres_fdw")
    for route, offset in [("direct", 0), ("meter", 2)]:
        for i in (1, 2):
            server = f"{route}_{i}"
            db.execute(f"""CREATE SERVER {server} FOREIGN DATA WRAPPER postgres_fdw
                OPTIONS (host '127.0.0.1', port '{base + i + offset}', dbname 'postgres',
                         sslmode 'disable', gssencmode 'disable')""")
            db.execute(f"""CREATE USER MAPPING FOR lab SERVER {server}
                OPTIONS (user 'lab', password '{password}')""")
        for size in (100, 5000):
            schema = f"{route}_{size}"
            db.execute(f"CREATE SCHEMA {schema}")
            for i in (1, 2):
                db.execute(f"""CREATE FOREIGN TABLE {schema}.sales_{i} (sku int, cents int)
                    SERVER {route}_{i} OPTIONS (schema_name 'public', table_name 'sales',
                                              fetch_size '{size}')""")


def query(db, case, route="direct"):
    name, size = CASES[case]
    db.execute(f"SET search_path TO {route}_{size}, public")
    return source(name)


def scans(plan):
    if plan["Node Type"] == "Foreign Scan":
        yield plan
    for child in plan.get("Plans", []):
        yield from scans(child)


def scenario(args, groups, db, shards, observer, links):
    out = args.out / str(groups)
    out.mkdir()
    for i, shard in enumerate(shards, 1):
        shard.execute("DROP TABLE IF EXISTS sales")
        shard.execute(source("data").format(rows=args.rows, groups=groups, shard=i))
        shard.execute("VACUUM ANALYZE sales")
    reference = db.execute(query(db, "A")).fetchall()
    save(out / "top20.json", reference)
    for case in CASES:
        if db.execute(query(db, case)).fetchall() != reference:
            raise ValueError(f"{case}: warm-up mismatch")
    rng = random.Random(2026)
    times = {case: [] for case in CASES}
    with (out / "timings.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["round", "position", "case", "ms"])
        for r in range(args.rounds):
            for idx, case in enumerate(rng.sample(list(CASES), len(CASES))):
                sql = query(db, case)
                start = time.perf_counter_ns()
                result = db.execute(sql).fetchall()
                elapsed = (time.perf_counter_ns() - start) / 1e6
                if result != reference:
                    raise ValueError(f"{case}: result mismatch")
                times[case].append(elapsed)
                writer.writerow([r + 1, idx + 1, case, elapsed])
            print(groups, r + 1, {k: round(v[-1], 1) for k, v in times.items()}, flush=True)
    events, wire = [], []
    for case, (name, size) in CASES.items():
        sql = query(db, case)
        plan = db.execute("EXPLAIN (ANALYZE, BUFFERS, VERBOSE, FORMAT JSON) " + sql).fetchone()[0][0]
        save(out / f"{case}.json", plan)
        remote = list(scans(plan["Plan"]))
        if len(remote) != 2 or any(("GROUP BY" in p["Remote SQL"]) != (name == "partial")
                                   for p in remote):
            raise ValueError("Unexpected pushdown plan; inspect Remote SQL")
        for t, kind, event in sample(db, observer, sql, reference):
            events.append([case, t, kind, event])
        for row in traffic(db, query(db, case, "meter"), reference, links, size):
            wire.append([case, *row])
    for name, header, rows in [
        ("samples", ["case", "elapsed_ms", "wait_type", "wait_event"], events),
        ("wire", ["case", "shard", "fetches", "request_bytes", "response_bytes"], wire)
    ]:
        with (out / f"{name}.csv").open("w", newline="") as f:
            csv.writer(f).writerows([header, *rows])
    print("median ms", {k: round(statistics.median(v), 2) for k, v in times.items()})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=300000)
    parser.add_argument("--groups", nargs="+", type=int, default=[1000, 30000, 300000])
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--base", type=int, default=55420)
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / time.strftime("%Y%m%d-%H%M%S"))
    args = parser.parse_args()
    if not (1 <= args.rounds and 1024 <= args.base <= 65531 and
            all(20 <= g <= args.rows <= 10000000 for g in args.groups)
            and len(set(args.groups)) == len(args.groups)):
        parser.error("Check port range, rounds, distinct groups and 20 <= groups <= rows <= 10M")
    args.out.mkdir(parents=True, exist_ok=False)
    with ExitStack() as stack:
        pw = stack.enter_context(nodes(args.base))
        links = [stack.enter_context(relay(args.base + i + 2, args.base + i)) for i in (1, 2)]
        db, s1, s2, observer = [stack.enter_context(connect(args.base + i, pw)) for i in (0, 1, 2, 0)]
        setup(db, args.base, pw)
        save(args.out / "environment.json", dict(
            os=platform.platform(), python=platform.python_version(), psycopg=psycopg.__version__,
            logical_cpus=os.cpu_count(), postgres=db.execute("SELECT version()").fetchone()[0],
            rows_per_shard=args.rows, groups=args.groups, rounds=args.rounds, seed=2026,
            settings=dict(db.execute("""SELECT name, setting FROM pg_settings WHERE name IN
                ('max_parallel_workers_per_gather','jit','work_mem','shared_buffers','block_size')"""))))
        for groups in args.groups:
            scenario(args, groups, db, [s1, s2], observer, links)
    print("Output:", args.out)


if __name__ == "__main__":
    main()
