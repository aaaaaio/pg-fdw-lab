"""Recompute additional statistics and independently reconstruct each ordered Top 20."""
from pathlib import Path
from statistics import median, quantiles
from itertools import product
from random import Random
import json
import argparse
from summarize import records

ROOT = Path(__file__).resolve().parent / "evidence"


def oracle(pair):
    totals = [0] * (max(pair) + 1)
    for shard, g in enumerate(pair, 1):
        for i in range(1, 300001):
            totals[1 + (i-1) % g] += 100 + (i*7919 + 104729*shard) % 99991
    order = sorted(range(1, len(totals)), key=lambda s: (-totals[s], s))
    return [[k, totals[k]] for k in order[:21]]


def audit(root):
    for g in (1000, 30000, 300000):
        actual = json.loads((root / str(g) / "top20.json").read_text())
        ref = oracle([g,g])
        if actual != ref[:20]:
            raise ValueError(g)
        print("Top20 match", g, "rank 20 & 21:", ref[19:])
    for p in sorted((root / "holdout").glob("*.json")):
        if oracle(list(map(int,p.stem.split("-"))))[:20] != json.loads(p.read_text())["top20"]:
            raise ValueError(p.name)
        print("Top20 match", p.stem)


def paired(root):
    rng = Random(2029)
    for g in (1000,30000,300000):
        data = records(root / str(g) / "timings.csv")
        ms = {(int(r["round"]),r["case"]):float(r["ms"]) for r in data}
        for a,b in ("AD","BD","CD"):
            diffs = [ms[i,a]-ms[i,b] for i in range(1,13)]
            boot = [median(rng.choices(diffs,k=12)) for _ in range(10000)]
            q = quantiles(boot,n=1000,method="inclusive")
            yield g,a+b,median(diffs),q[24],q[974],sum(x>0 for x in diffs)


def clients(folder):
    data = records(folder / "clients.csv")
    for n,k in product([1,2,4,8],"BD"):
        subset = [r for r in data if int(r["clients"]) == n and r["case"] == k]
        if len(subset) != n*3*5:
            raise ValueError("Incomplete clients.csv")
        walls = {int(r["round"]):float(r["wall_ms"]) for r in subset}
        lat = [float(r["ms"]) for r in subset]
        yield n,k,median(3000*n/t for t in walls.values()),median(lat),quantiles(lat,n=100,method="inclusive")[94]


def series(folder, name, field, cases):
    data = records(folder / (name + ".csv"))
    for x in sorted({int(r[field]) for r in data}):
        yield [x] + [median(float(r["ms"]) for r in data if int(r[field]) == x and r["case"] == k)
                     for k in cases]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root",type=Path,nargs="?",default=ROOT)
    base = p.parse_args().root
    audit(base)
    for row in paired(base):
        print("paired", *[round(x,3) if isinstance(x,float) else x for x in row])
    for name in ("extra","repeat"):
        folder = base / name
        if not folder.exists():
            continue
        for tag,rows in [("batch",series(folder,"batch","size","BD")),
                         ("clients",clients(folder)),("mixed",series(folder,"mixed","g1","BDH"))]:
            for row in rows:
                print(name,tag,*[round(v,2) if isinstance(v,float) else v for v in row])
