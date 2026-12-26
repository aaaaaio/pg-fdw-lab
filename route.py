"""Evaluate a fixed cardinality rule on distributions not used to choose the rule."""
import argparse
import csv
from pathlib import Path
import random
import time
from contextlib import ExitStack

from cluster import ROOT, connect, nodes
from run import setup, source, save

THRESHOLD = 0.1 ** 0.5  # log midpoint between the main experiment's 10% and 100%
PAIRS = [(10000, 10000), (75000, 75000), (150000, 150000),
         (240000, 240000), (1000, 300000)]
STATS = """
SELECT c.reltuples, s.n_distinct
FROM pg_stats s JOIN pg_class c ON c.oid = 'public.sales'::regclass
WHERE s.schemaname='public' AND s.tablename='sales' AND s.attname='sku'
"""


def choose(shards):
    total = distinct = 0
    for db in shards:
        row = db.execute(STATS).fetchone()
        if not row or row[0] <= 0 or not row[1]:
            return "B", None
        n, d = row
        total += n
        distinct += d if d > 0 else -n * d
    ratio = distinct / total
    return ("D" if ratio <= THRESHOLD else "B"), ratio


def run(out, base, rounds):
    out.mkdir(parents=True, exist_ok=False)
    rng = random.Random(2027)
    queries = {"B": source("detail"), "D": source("partial")}
    with ExitStack() as stack:
        pw = stack.enter_context(nodes(base))
        db, *shards = [stack.enter_context(connect(base + i, pw)) for i in (0, 1, 2)]
        setup(db, base, pw)
        db.execute("SET search_path TO direct_5000, public")
        f = stack.enter_context((out / "routes.csv").open("w", newline=""))
        writer = csv.writer(f)
        writer.writerow(["g1", "g2", "round", "policy", "chosen", "estimate", "lookup_ms", "ms"])
        for pair in PAIRS:
            for i, (shard, g) in enumerate(zip(shards, pair), 1):
                shard.execute("DROP TABLE IF EXISTS sales")
                shard.execute(source("data").format(groups=g, rows=300000, shard=i))
                shard.execute("VACUUM ANALYZE sales")
            reference = db.execute(queries["B"]).fetchall()
            if db.execute(queries["D"]).fetchall() != reference:
                raise ValueError("Warm-up mismatch")
            estimate = choose(shards)
            print(pair, estimate)
            save(out / f"{pair[0]}-{pair[1]}.json", {
                "stats": [s.execute(STATS).fetchone() for s in shards],
                "threshold": THRESHOLD, "top20": reference})
            for r in range(1, rounds + 1):
                for policy in rng.sample(["B", "D", "R"], 3):
                    start = time.perf_counter_ns()
                    chosen, ratio = choose(shards) if policy == "R" else (policy, None)
                    lookup = (time.perf_counter_ns() - start) / 1e6 if policy == "R" else 0
                    result = db.execute(queries[chosen]).fetchall()
                    elapsed = (time.perf_counter_ns() - start) / 1e6
                    if result != reference:
                        raise ValueError(f"{pair} {policy}: mismatch")
                    writer.writerow([*pair, r, policy, chosen, ratio, lookup, elapsed])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=ROOT / "runs" / time.strftime("routes-%Y%m%d-%H%M%S"))
    p.add_argument("--base", type=int, default=55420)
    p.add_argument("--rounds", type=int, default=10)
    args = p.parse_args()
    if args.rounds < 1 or not 1024 <= args.base <= 65531:
        p.error("Invalid port or rounds")
    run(args.out, args.base, args.rounds)
