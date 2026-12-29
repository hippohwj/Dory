#!/usr/bin/env python3
"""
config/runs.csv: the settings of every run in final-report/data, one line a run, read from the result sets
themselves, with the figure or table each run is in.

    python final-report/scripts/list_runs.py [--check]

--check compares the file with the result sets and with the figures' CSVs, and writes nothing.
"""

import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1]
DATA, OUT = REPORT / "data", REPORT / "config" / "runs.csv"
COLUMNS = ["experiment", "used_in", "line", "database", "tasks_per_min", "oltp_per_s", "skewness", "warehouses", "delay_s",
           "calls_without_retries", "calls_after_search", "clients", "requests", "arrival_seconds", "deadline_s",
           "in_flight_limit", "seed", "set", "run_id"]
DATABASE = {"pg": "PostgreSQL", "2pl": "SQL Server, disk-based tables", "occ": "SQL Server, memory-optimized tables"}
LINE = {("pg", "plain"): "Plain", ("pg", "nocc"): "Plain", ("pg", "long-ssi"): "Long-SSI", ("pg", "postgres"): "Long-SSI",
        ("2pl", "long-ssi"): "Long-2PL", ("2pl", "long-2pl"): "Long-2PL", ("occ", "long-ssi"): "Long-OCC",
        ("occ", "long-occ"): "Long-OCC", ("occ", "long-cache"): "Long-OCC + Cache",
        ("occ", "long-occ-cache"): "Long-OCC + Cache", ("pg", "dory-c2"): "Dory",
        ("2pl", "dory-c2"): "Dory (2PL)", ("occ", "dory-c2"): "Dory (OCC)", ("2pl", "dory-2pl"): "Dory (2PL)",
        ("occ", "dory-occ"): "Dory (OCC)"}
ABLATION = {"base": "Base", "reduction": "+ Observation reduction", "full": "+ Early repair (Dory)"}
ABLATION_TPCC = {("dory", "off"): "base", ("dory-c2", "off"): "reduction", ("dory-c2", "repair"): "full"}
NOT_DRAWN = "not drawn"
LIMIT = "each load alone, up to its limit"
HIGH = "Table beside Figure 9"  # the T-line at 32 and 64 requests a minute, eval-e8-high-* and eval-e10-high-*
SEVEN = "Seven-point Figure 9"  # seven points a line for task 8, eval-e8-seven-*
LONGER = "300 s deadline (text under Figure 6)"  # Long-2PL and Long-OCC at 64 a minute, eval-e1-wide-dl300-*


def jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def number(value: float) -> float | int:
    value = round(value, 3)
    return int(value) if value == int(value) else value


def used_in_e1(experiment: str, line: str, rate: float, h: float, again: set) -> str:
    """Figure 6 and Table 3 (32 a minute); eval-e1-wide's runs take the place of the others' at the same point."""

    if experiment != "e1-wide" and (line, rate, h) in again:
        return f"{NOT_DRAWN}: eval-e1-wide has this point"
    where = ["Figure 6 (a)(b)"] if experiment != "e1-skew-64" and h == .9 and rate >= 4 else []
    if rate == 64:
        where.append("Figure 6 (c)(d)")
    if rate == 32:
        where.append("Table 3")
    if line == "Dory":
        where += ["Dory backends"] if h == .9 or (rate, h) == (64, 1) else []
    return "; ".join(where) or NOT_DRAWN


def task8(directory: Path, database: str, experiment: str, again: set) -> list[dict]:
    config = json.loads((directory / "config.json").read_text())
    rows = []
    for r in jsonl(directory / "runs.jsonl"):
        # As in plot_eval_section7.kept: Figure 9's Long-SSI runs with failed requests, which count as not booked.
        assert r["valid"] or r["method"] == "long-ssi" and directory.name in ("eval-e8-pg", "eval-e8-seven-pg") and all(
            re.fullmatch(r"\d+ failed", p) for p in r["problems"]), (directory.name, r["run_id"])
        line, policy = LINE.get((database, r["method"]), ""), r["policy"]
        row = {"line": line, "skewness": f"h = {policy.split(':')[1]}" if ":" in policy else policy,
               "deadline_s": number(config["deadline_seconds"]), "seed": r["seed"], "run_id": r["run_id"],
               "requests": r["workers"] * r["requests_per_worker"]}
        if experiment.startswith(("e1", "e8")):
            ol = r["hybrid_ol"]
            rate, h = number(ol["rate"] * 60), float(policy.split(":")[1])
            row |= {"tasks_per_min": rate, "requests": ol["requests"], "in_flight_limit": ol["in_flight_limit"],
                    "arrival_seconds": number(ol["requests"] / ol["rate"])}
            if experiment in ("e1-dory", "e1-dory-h1"):
                row["used_in"] = "Dory backends"
            elif experiment == "e1-wide-dl300":
                row["used_in"] = LONGER
            elif experiment.startswith("e1"):
                row["used_in"] = used_in_e1(experiment, line, rate, h, again)
            else:
                row["line"] = "Dory (PG)" if line == "Dory" else line
                row["used_in"] = LIMIT + " (Figure 9)" if experiment.endswith("-limit") else "each load alone (Figure 9)"
                if ol["streams"]:
                    row["oltp_per_s"] = number(ol["streams"] / ol["think"])
                    row["used_in"] = "Figure 9, Plain in its table only" if line == "Plain" else "Figure 9"
                if experiment == "e8-high":
                    row["used_in"] = HIGH
                elif experiment == "e8-seven":
                    row["used_in"] = SEVEN + (", Plain in its table only" if line == "Plain" else "")
        else:
            row["clients"] = r["workers"]
            if experiment == "e5":
                row |= {"delay_s": r["reasoning_seconds"], "used_in": "Figure 7 (a)"}
            elif experiment == "e6":
                row |= {"calls_without_retries": r["calls_per_task"], "used_in": "Figure 7 (c)"}
            else:
                row |= {"line": ABLATION[r["line"]], "calls_without_retries": r["history"] + 3,
                        "calls_after_search": r["position"], "used_in": "Figure 8"}
        rows.append(row)
    return rows


def oltp_task8(directory: Path, experiment: str) -> list[dict]:
    return [{"line": "OLTP alone", "oltp_per_s": number(r["streams"] / r["think"]), "seed": r["seed"],
             "skewness": f"h = {r['policy'].split(':')[1]}", "arrival_seconds": number(r["seconds_asked"]),
             "used_in": LIMIT + " (Figure 9)" if experiment.endswith("-limit") else "each load alone (Figure 9)",
             "run_id": r["run_id"]}
            for r in jsonl(directory / "oltp_alone.jsonl")]


def tpcc(directory: Path, database: str, experiment: str) -> list[dict]:
    rows = []
    for r in jsonl(directory / "agents.jsonl") + jsonl(directory / "cross.jsonl"):
        together = "oltp_rate" in r
        rate, s = number((r["agent_rate"] if together else r["rate"]) * 60), r["skewness"]
        ablation = experiment == "e7"
        line = ABLATION[ABLATION_TPCC[r["method"], r["early_validation"]]] if ablation else LINE[database, r["method"]]
        row = {"line": line, "tasks_per_min": rate, "skewness": f"s = {s:g}", "warehouses": r["warehouses"],
               "deadline_s": number(r["deadline_s"]),
               "requests": r["agent"]["planned"] if together else r["planned"], "seed": r["seed"],
               "arrival_seconds": number(r["seconds"]), "in_flight_limit": r["max_inflight"], "run_id": r["run"]}
        if together:
            row |= {"line": "Dory (PG)" if line == "Dory" else line, "oltp_per_s": number(r["oltp_rate"]),
                    "used_in": "Figure 9 TPC-C, Plain in its table only" if line == "Plain" else "Figure 9 TPC-C"}
            if experiment == "e10-high":
                row["used_in"] = HIGH + " TPC-C"
            elif s != 1.5:
                row["used_in"] = "skewness check (Figure 9 TPC-C)"
            elif line == "Dory (OCC)":
                row["used_in"] = "Dory backends TPC-C"
            elif line in ("Dory", "Dory (2PL)") and rate == 4:
                row["used_in"] += "; Dory backends TPC-C"
        elif ablation:
            row["used_in"] = "Figure 8 TPC-C"
        elif experiment == "e10-agents":
            row |= {"line": "Dory (PG)" if line == "Dory" else line, "used_in": "each load alone (Figure 9 TPC-C)"}
        else:
            one = r["warehouses"] == 1  # (a)(b) and Table 3; (c)(d) are at 8 (plot_eval_section7.E3_SKEW_WAREHOUSES)
            where = ["Figure 6 TPC-C (a)(b)"] if one and s == 1.5 and 4 <= rate <= 128 else []
            where += ["Figure 6 TPC-C (c)(d)"] if r["warehouses"] == 8 and rate == 64 else []
            where += ["Table 3 TPC-C"] if one and s == 1.5 and rate == 32 else []
            if line.startswith("Dory") and where and one:
                where = [w for w in where if line == "Dory"] + ["Dory backends TPC-C"]
            row["used_in"] = "; ".join(where) or NOT_DRAWN
        rows.append(row)
    for r in jsonl(directory / "oltp.jsonl"):
        rows.append({"line": "OLTP alone", "oltp_per_s": number(r["rate"]), "warehouses": r["warehouses"], "arrival_seconds": number(r["seconds"]),
                     "used_in": (LIMIT if experiment.endswith("-limit") else "each load alone") + " (Figure 9 TPC-C)",
                     "run_id": r["run"]})
    return rows


def collect() -> list[dict]:
    again = {(LINE[d.name.rsplit("-", 1)[1], r["method"]], number(r["hybrid_ol"]["rate"] * 60),
              float(r["policy"].split(":")[1])) for d in DATA.glob("eval-e1-wide-[po2]*/") for r in jsonl(d / "runs.jsonl")}
    rows = []
    for directory in sorted(p for p in DATA.iterdir() if p.is_dir()):
        name = directory.name
        database = re.search(r"-(pg|2pl|occ)(-|$)", name)[1]
        if name.startswith("eval-ablation"):
            read = tpcc(directory, database, "e7") if "-tpcc-" in name else task8(directory, database, "e7", again)
            experiment, found = "E7", read
        else:
            experiment = re.match(r"eval-(.*?)(-s[\d.]+)?-(pg|2pl|occ)", name)[1]
            if experiment.startswith("e8-oltp"):
                found = oltp_task8(directory, experiment)
            elif experiment.startswith(("e3", "e10")):
                found = tpcc(directory, database, experiment)
            else:
                found = task8(directory, database, experiment, again)
            experiment = re.match(r"e\d+", experiment)[0].upper()
        assert found, f"no run read from {name}"
        rows += [{"experiment": experiment, "database": DATABASE[database], "set": name, **r} for r in found]
    return sorted(rows, key=lambda r: int(r["experiment"][1:]))


def text(rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, restval="", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def check(rows: list[dict]) -> None:
    """Every point of the figures' CSVs has the runs this table says it has."""

    def figure(name: str) -> list[dict]:
        with (REPORT / "figures" / f"{name}.csv").open(newline="") as file:
            return list(csv.DictReader(file))

    def same(what: str, drawn: Counter, listed: Counter) -> None:
        if drawn != listed:
            raise SystemExit(f"{what}: in the figure only {drawn - listed}, in runs.csv only {listed - drawn}")
        print(f"{what}: {sum(drawn.values())} points, the same runs")

    def of(where: str, experiments: str) -> list[dict]:
        return [r for r in rows if where in r["used_in"] and r["experiment"] in experiments.split()
                and NOT_DRAWN not in r["used_in"]]

    panels = {"rate": "Figure 6 (a)(b)", "skew": "Figure 6 (c)(d)"}
    same("Figure 6", Counter((panels[r["panel"]], r["line"], r["run_id"]) for r in figure("e1-scaling")),
         Counter((w, r["line"], r["run_id"]) for w in panels.values() for r in of(w, "E1")))
    same("Dory backends", Counter((float(r["x"]), r["run_id"]) for r in figure("e1-backends")),
         Counter((float(r["tasks_per_min"]), r["run_id"]) for r in of("Dory backends", "E1")))
    same("Dory backends TPC-C", Counter({(r["line"].replace("SSI", "PG"), float(r["oltp_per_s"])): int(r["repetitions"])
                                         for r in figure("e10-backends-tpcc")}),
         Counter((r["line"], float(r["oltp_per_s"])) for r in of("Dory backends TPC-C", "E10")))
    same("Dory backends TPC-C, the requests alone",
         Counter({(r["line"].replace(" (SSI)", ""), float(r["x"])): int(r["repetitions"])
                  for r in figure("e3-backends-tpcc")}),
         Counter((r["line"], float(r["tasks_per_min"])) for r in of("Dory backends TPC-C", "E3")))
    panels = {"rate": "Figure 6 TPC-C (a)(b)", "skew": "Figure 6 TPC-C (c)(d)"}
    same("Figure 6 TPC-C", Counter((panels[r["panel"]], r["line"], float(r["x"])) for r in figure("e3-scaling-tpcc")),
         Counter((w, r["line"], float(r["tasks_per_min"] if "(a)" in w else r["skewness"][4:]))
                 for w in panels.values() for r in of(w, "E3")))
    panels = {"delay": "Figure 7 (a)", "calls": "Figure 7 (c)"}
    same("Figure 7", Counter((panels[r["panel"]], r["line"], float(r["x"])) for r in figure("e5-e6-sensitivity")),
         Counter((r["used_in"], r["line"], float(r.get("delay_s") or r["calls_without_retries"]))
                 for r in of("Figure 7", "E5 E6")))
    same("Figure 8", Counter((ABLATION[r["line"]], int(r["position"]), int(s)) for r in figure("ablation")
                             for s in r["seeds"].split(",")),
         Counter((r["line"], r["calls_after_search"], r["seed"]) for r in rows if r["used_in"] == "Figure 8"))
    same("Figure 8 TPC-C", Counter({(ABLATION[r["line"]], float(r["skewness"])): int(r["runs"])
                                    for r in figure("ablation-tpcc")}),
         Counter((r["line"], float(r["skewness"][4:])) for r in rows if r["used_in"] == "Figure 8 TPC-C"))
    for name, experiment, what in (("e8-hybrid", "E8", "Figure 9"), ("e10-hybrid-tpcc", "E10", "Figure 9 TPC-C"),
                                   ("e8-hybrid-high", "E8", HIGH), ("e10-hybrid-high-tpcc", "E10", HIGH + " TPC-C"),
                                   ("e8-hybrid-seven", "E8", SEVEN)):
        same(what,
             Counter({(r["line"], float(r["tasks_per_min"]), float(r["oltp_per_s"])): int(r.get("repetitions", 1))
                      for r in figure(name)}),
             Counter((r["line"], float(r["tasks_per_min"]), float(r["oltp_per_s"])) for r in rows
                     if r["experiment"] == experiment and r["used_in"].startswith(what)))


if __name__ == "__main__":
    found = collect()
    if sys.argv[1:] == ["--check"]:
        if OUT.read_text() != text(found):
            raise SystemExit(f"{OUT.name} is not what the result sets say: run list_runs.py")
        check(found)
    else:
        OUT.write_text(text(found))
    print(len(found), "runs:", dict(Counter(r["experiment"] for r in found)))
