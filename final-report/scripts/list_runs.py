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
ABLATION = {"ssi": "Long-SSI", "base": "Dory-Base", "repair": "Base + early repair",
            "reduction": "Base + observation reduction", "full": "Dory (both)"}
ABLATION_TASK8 = {"pushdown": "reduction", "early": "full"}  # as plot_eval_ablation.TASK8
ABLATION_TPCC = {("postgres", None): "ssi", ("dory", "off"): "base", ("dory", "repair"): "repair",
                 ("dory-c2", "off"): "reduction", ("dory-c2", "repair"): "full"}
NOT_DRAWN = "not drawn"
LIMIT = "each load alone, up to its limit"
HIGH = "Table beside Figure 9"  # the T-line at 32 and 64 requests a minute, eval-e8-high-* and eval-e10-high-*
REAL = "real GPT-4o beside Figure 6"  # one point of (a)(b) again on the real model, eval-real-32-<set>-<method>
SEVEN = "Seven-point Figure 9"  # seven points a line, eval-e8-seven-* and eval-e10-seven-*


def jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def number(value: float) -> float | int:
    value = round(value, 3)
    return int(value) if value == int(value) else value


def deadline(config: dict, run_id: str) -> float:
    """A task 8 run's deadline: config.json names the runs put into the set afterwards, with what differs for them."""

    others = [x["settings"] for x in config.get("other_runs", []) if run_id in x["run_ids"]]
    return ({"deadline_seconds": config["deadline_seconds"]} | (others[0] if others else {}))["deadline_seconds"]


def used_in_e1(experiment: str, line: str, rate: float, h: float) -> str:
    """Figure 6 and Table 3 (32 a minute)."""

    where = ["Figure 6 (a)(b)"] if experiment != "e1-skew-64" and h == .9 and rate >= 4 else []
    if rate == 64:
        where.append("Figure 6 (c)(d)")
    if rate == 32:
        where.append("Table 3")
    if line == "Dory":
        where += ["Dory backends"] if h == .9 or (rate, h) == (64, 1) else []
    return "; ".join(where) or NOT_DRAWN


def task8(directory: Path, database: str, experiment: str) -> list[dict]:
    config = json.loads((directory / "config.json").read_text())
    rows = []
    for r in jsonl(directory / "runs.jsonl"):
        # As in plot_eval_section7.kept: Figure 9's Long-SSI runs with failed requests, which count as not booked.
        assert r["valid"] or r["method"] == "long-ssi" and directory.name in ("eval-e8-pg", "eval-e8-seven-pg") and all(
            re.fullmatch(r"\d+ failed", p) for p in r["problems"]), (directory.name, r["run_id"])
        line, policy = LINE.get((database, r["method"]), ""), r["policy"]
        row = {"line": line, "skewness": f"h = {policy.split(':')[1]}" if ":" in policy else policy,
               "deadline_s": number(deadline(config, r["run_id"])), "seed": r["seed"], "run_id": r["run_id"],
               "requests": r["workers"] * r["requests_per_worker"]}
        if experiment.startswith(("e1", "e8", "real")):
            ol = r["hybrid_ol"]
            rate, h = number(ol["rate"] * 60), float(policy.split(":")[1])
            row |= {"tasks_per_min": rate, "requests": ol["requests"], "in_flight_limit": ol["in_flight_limit"],
                    "arrival_seconds": number(ol["requests"] / ol["rate"])}
            if experiment.startswith("real"):
                assert r["llm"] == "real", (directory.name, r["llm"])
                row["used_in"] = REAL
            elif experiment in ("e1-dory", "e1-dory-h1"):
                row["used_in"] = "Dory backends"
            elif experiment.startswith("e1"):
                row["used_in"] = used_in_e1(experiment, line, rate, h)
            else:
                row["line"] = "Dory (PG)" if line == "Dory" else line
                row["used_in"] = LIMIT + " (Figure 9)" if experiment.endswith("-limit") else "each load alone (Figure 9)"
                if ol["streams"]:
                    row["oltp_per_s"] = number(ol["streams"] / ol["think"])
                    row["used_in"] = "Figure 9, Plain in its table only" if line == "Plain" else "Figure 9"
                if experiment == "e8-high":
                    row["used_in"] = HIGH
                elif experiment == "e8-seven":
                    row["used_in"] = SEVEN
        else:
            row["clients"] = r["workers"]
            if experiment == "e5":
                row |= {"delay_s": r["reasoning_seconds"], "used_in": "Figure 7 (a)"}
            elif experiment == "e6":
                row |= {"calls_without_retries": r["calls_per_task"], "used_in": "Figure 7 (c)"}
            else:
                row |= {"line": ABLATION[ABLATION_TASK8.get(r["line"], r["line"])], "calls_without_retries": r["history"] + 3,
                        "calls_after_search": r["position"], "used_in": "Figure 8"}
                ol = r["hybrid_ol"]  # the tasks arrive at a rate; there are no OLTP transactions
                row |= {"clients": "", "tasks_per_min": number(ol["rate"] * 60), "in_flight_limit": ol["in_flight_limit"],
                        "arrival_seconds": number(ol["requests"] / ol["rate"])}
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
        line = ABLATION[ABLATION_TPCC[r["method"], r.get("early_validation")]] if ablation else LINE[database, r["method"]]
        row = {"line": line, "tasks_per_min": rate, "skewness": f"s = {s:g}", "warehouses": r["warehouses"],
               "deadline_s": number(r["deadline_s"]),
               "requests": r["agent"]["planned"] if together else r["planned"], "seed": r["seed"],
               "arrival_seconds": number(r["seconds"]), "in_flight_limit": r["max_inflight"], "run_id": r["run"]}
        if together:
            row |= {"line": "Dory (PG)" if line == "Dory" else line, "oltp_per_s": number(r["oltp_rate"]),
                    "used_in": "Figure 9 TPC-C, Plain in its table only" if line == "Plain" else "Figure 9 TPC-C"}
            if experiment == "e10-high":
                row["used_in"] = HIGH + " TPC-C"
            elif experiment == "e10-seven":
                row["used_in"] = SEVEN + " TPC-C"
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
            # Figure 8's Long-SSI bars are Figure 6's runs of the same points.
            where += ["Figure 8 TPC-C"] if r["warehouses"] == 8 and rate == 64 and line == "Long-SSI" and s >= 1 else []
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
    rows = []
    for directory in sorted(p for p in DATA.iterdir() if p.is_dir()):
        name = directory.name
        if name.endswith("-lakebase"):  # Dory on Lakebase: in no figure or table of the report
            continue
        database = re.search(r"-(pg|2pl|occ)(-|$)", name)[1]
        if name.startswith("eval-ablation"):
            read = tpcc(directory, database, "e7") if "-tpcc-" in name else task8(directory, database, "e7")
            experiment, found = "E7", read
        else:
            experiment = re.match(r"eval-(.*?)(-s[\d.]+)?-(pg|2pl|occ)", name)[1]
            if experiment.startswith("e8-oltp"):
                found = oltp_task8(directory, experiment)
            elif experiment.startswith(("e3", "e10")):
                found = tpcc(directory, database, experiment)
            else:
                found = task8(directory, database, experiment)
            experiment = "E1" if experiment.startswith("real") else re.match(r"e\d+", experiment)[0].upper()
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
    same("Figure 6", Counter((panels[r["panel"]], r["line"], run) for r in figure("e1-scaling")
                             for run in r["run_id"].split(" | ")),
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
    same("Real GPT-4o", Counter(r["run_id"] for r in figure("real-gpt-4o") if r["model"] == "real"),
         Counter(r["run_id"] for r in rows if r["used_in"] == REAL))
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
         Counter((r["line"], float(r["skewness"][4:])) for r in rows if "Figure 8 TPC-C" in r["used_in"]))
    for name, experiment, what in (("e8-hybrid", "E8", "Figure 9"), ("e10-hybrid-tpcc", "E10", "Figure 9 TPC-C"),
                                   ("e8-hybrid-high", "E8", HIGH), ("e10-hybrid-high-tpcc", "E10", HIGH + " TPC-C"),
                                   ("e8-hybrid-seven", "E8", SEVEN), ("e10-hybrid-seven-tpcc", "E10", SEVEN + " TPC-C")):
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
