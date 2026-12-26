"""Recompute report numbers with the Python standard library alone."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median, quantiles


def records(path):
    with path.open(newline="", encoding="utf8") as f:
        return list(csv.DictReader(f))


def nodes(p):
    yield p
    for child in p.get("Plans", []):
        yield from nodes(child)


def main_results(root):
    env = json.loads((root / "environment.json").read_text())
    for g in env["groups"]:
        folder = root / str(g)
        times, samples, wire = [records(folder / f"{file}.csv")
                                for file in ("timings", "samples", "wire")]
        for case in "ABCD":
            ms = [float(r["ms"]) for r in times if r["case"] == case]
            if len(ms) != env["rounds"]:
                raise ValueError(f"Missing timings {case}, {g}")
            q1, mid, q3 = quantiles(ms, n=4, method="inclusive") if len(ms) > 1 else ms * 3
            active = [r for r in samples if r["case"] == case]
            legs = [r for r in wire if r["case"] == case]
            plan = json.loads((folder / f"{case}.json").read_text())["Plan"]
            scans = [p for p in nodes(plan) if p["Node Type"] == "Foreign Scan"]
            agg = next(p for p in nodes(plan) if p["Node Type"] == "Aggregate")
            yield dict(groups=g, case=case, median_ms=mid, q1=q1, q3=q3,
                       rows=sum(p["Actual Rows"] * p["Actual Loops"] for p in scans),
                       fetches=sum(int(r["fetches"]) for r in legs),
                       rx=sum(int(r["response_bytes"]) for r in legs),
                       extension=sum(r["wait_event"] == "Extension" for r in active),
                       samples=len(active), scan_ms=sum(p["Actual Total Time"] * p["Actual Loops"]
                                                       for p in scans),
                       root_ms=plan["Actual Total Time"], peak_kib=agg.get("Peak Memory Usage"))


def routes(file):
    data = records(file)
    for g1, g2 in dict.fromkeys((r["g1"], r["g2"]) for r in data):
        group = [r for r in data if r["g1"] == g1 and r["g2"] == g2]
        med = {k: median(float(r["ms"]) for r in group if r["policy"] == k) for k in "BDR"}
        choice = next(r for r in group if r["policy"] == "R")
        yield dict(g1=g1, g2=g2, ratio=float(choice["estimate"] or 0), chosen=choice["chosen"], **med)


def show(rows):
    for i, row in enumerate(rows):
        if i == 0:
            print(" ".join(row))
        print(" ".join(f"{v:.4f}" if isinstance(v, float) else str(v) for v in row.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).parent / "evidence")
    args = parser.parse_args()
    if (args.root / "environment.json").exists():
        show(main_results(args.root))
    route = args.root / "holdout" / "routes.csv"
    if not route.exists():
        route = args.root / "routes.csv"
    if route.exists():
        rows = list(routes(route))
        show(rows)
        print("Equal-weight means of medians:", {k: round(sum(r[k] for r in rows) / len(rows), 3)
                                                for k in "BDR"})
        print("Lookup median (ms):", median(float(r["lookup_ms"]) for r in records(route)
                                             if r["policy"] == "R"))
