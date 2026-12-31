#!/usr/bin/env python3
"""Figure 6 (a)(b)'s point of 32 tasks/min on the real gpt-4o, beside the same point's LLM replay runs.

Six methods, one run of 65 requests each (eval-task8-run.sh SET real-32; data/eval-real-32-<set>-<method>), against Figure
6's runs of the point, by the same measures (plot_eval_section7.e1_row and cost_columns). Every set keeps, beside the
runner's files, calls.csv: each model call's class, latency, tokens and errors. A request opens its connection to the
model at its first call; that time was measured (connect_seconds) and is taken out of the real runs' latencies here, as the
recorded calls of the replay come from connections already open (a timed-out request's latency stays its deadline).
data/eval-real-32-replay-calls.csv has the replay runs' calls, for the P95 of one call.

Writes figures/real-gpt-4o.pdf, .png and .csv, and real-gpt-4o-latency.*: how long one call takes, the real model's calls of
the six runs together against the replay's, and step by step. Calls no model.

usage: python final-report/scripts/plot_eval_real.py [--calls DIR]   (--calls: first write DIR/<set>/calls.csv from model_calls.jsonl)
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from matplotlib.colors import to_rgb
from matplotlib.patches import Patch

import plot_eval_section7 as s7

plt, ev = s7.plt, s7.ev
RATE = 32
CALL_FIELDS = ["request_id", "stage", "start", "model_seconds", "connect_seconds", "prompt_tokens", "cached_tokens",
               "completion_tokens", "retries", "error", "served_model", "agreed"]
PANELS = [("booked_per_min", "Bookings/min", "Throughput", "{:.1f}", 10, 40),
          ("latency_mean_s", "Mean latency (s)", "Latency", "{:.3g}", 50, 200),
          ("tokens_per_success", "Tokens/success (K)", "Tokens per succeeded task", "{:.3g}", 200, 600),
          ("usd_per_success", "Cost/success ($)", "GPT-4o cost per succeeded task", "{:.3f}", .2, .8)]


def write_calls(directory: Path) -> None:
    """calls.csv of every real set in a directory: model_calls.jsonl without the answers."""

    for path in sorted(directory.glob("eval-real-32-*/model_calls.jsonl")):
        with (path.parent / "calls.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, CALL_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(s7.jsonl(path))


def real_row(name: str, set_name: str, method: str) -> dict | None:
    directory = s7.TASK8 / f"eval-real-{RATE}-{set_name}-{method}"
    runs = [r for r in s7.jsonl(directory / "runs.jsonl") if r["method"] == method]
    if not runs:
        return None
    if len(runs) != 1 or not runs[0]["valid"] or runs[0]["llm"] != "real":
        raise SystemExit(f"{directory}: not one valid run of the real model")
    row = s7.e1_row("real", name, RATE, f"real-{RATE}", f"{set_name}-{method}", method, runs[0])
    requests = s7.task8_requests(f"real-{RATE}", f"{set_name}-{method}", method, runs[0]["run_id"])
    with (directory / "calls.csv").open() as f:
        calls = list(csv.DictReader(f))
    connect: dict[str, float] = defaultdict(float)
    for c in calls:
        connect[c["request_id"]] += float(c["connect_seconds"] or 0)
    latency = [q["latency"] - (0 if q["outcome"] == "timed_out" else connect[q["request_id"]]) for q in requests]
    done = [float(c["model_seconds"]) - float(c["connect_seconds"] or 0) for c in calls if not c["error"]]
    return {**row, "latency_mean_s": round(statistics.mean(latency), 3),
            "latency_p95_s": round(s7.percentile(latency, .95), 3), "latency_with_connecting_s": row["latency_mean_s"],
            "connect_s_per_request": round(sum(connect.values()) / len(requests), 3),
            "call_mean_s": round(statistics.mean(done), 3), "call_p95_s": round(s7.percentile(done, .95), 3),
            "calls": len(calls), "calls_cut_by_deadline": sum(c["error"] == "DeadlineExceeded" for c in calls),
            "retried_calls": sum(int(c["retries"] or 0) > 0 for c in calls)}


def replay_row(name: str, set_name: str, method: str) -> dict:
    [(_, _, runs)] = s7.e1_runs("e1-rate", set_name, method, lambda rate, h: h == .9 and round(rate) == RATE)
    [r] = runs
    row = s7.e1_row("replay", name, RATE, "e1-rate", set_name, method, r)
    requests = s7.task8_requests("e1-rate", set_name, method, r["run_id"])
    usage = [q["model_usage"] for q in requests]
    calls = sum(u["calls"] for u in usage)
    with (s7.TASK8 / f"eval-real-{RATE}-replay-calls.csv").open() as f:
        mine = [c for c in csv.DictReader(f) if (c["method"], c["run_id"]) == (method, r["run_id"])]
    if len(mine) != calls:
        raise SystemExit(f"{r['run_id']} {method}: {len(mine)} calls in the file, {calls} in the run")
    done = [float(c["seconds"]) for c in mine if not c["error"]]
    return {**row, "call_mean_s": round(sum(u["seconds"] for u in usage) / calls, 3),
            "call_p95_s": round(s7.percentile(done, .95), 3), "calls": calls,
            "calls_cut_by_deadline": len(mine) - len(done)}


def pale(color: str) -> tuple[float, ...]:
    """The line's color mixed with white: its LLM replay bar."""

    return tuple(1 - .32 * (1 - c) for c in to_rgb(color))


def draw(rows: list[dict]) -> plt.Figure:
    """Four panels, a pair of bars a method in Figure 6's colors: pale the LLM replay, full the real model."""

    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55, "xtick.labelsize": 6.4,
                         "ytick.labelsize": 7.3, "legend.fontsize": 7.8, "pdf.fonttype": 42})
    at = {(r["line"], r["model"]): r for r in rows}
    fig, axes = plt.subplots(2, 2, figsize=(7, 4.1))
    fig.subplots_adjust(left=.07, right=.995, bottom=.115, top=.925, wspace=.19, hspace=.52)
    for ax, (column, ylabel, what, form, step, top), letter in zip(axes.flat, PANELS, "abcd"):
        for x, (name, color, *_) in enumerate(s7.LINES):
            for side, (model, fill) in ((-1, ("replay", pale(color))), (1, ("real", color))):
                value = at[name, model][column]
                ax.bar(x + side * .205, value, width=.39, color=fill, edgecolor="#161616", linewidth=.45)
                ax.annotate(form.format(value).removeprefix("0"), (x + side * .215, value), xytext=(0, 1.6), textcoords="offset points",
                            ha="center", fontsize=5.4)
        ax.set_ylim(0, top)
        ev.labels(ax, "y", [round(k * step, 1) for k in range(round(top / step) + 1)])
        ax.set_xticks(range(len(s7.LINES)), [line[0].replace(" + ", "\n+ ") for line in s7.LINES])
        ax.set_xlim(-.55, len(s7.LINES) - .45)
        ev.setup(ax, f"({letter}) {what}", ylabel)
    fig.legend(handles=[Patch(facecolor=c, edgecolor="#161616", linewidth=.45, label=n)
                        for n, c in (("LLM replay (pale)", pale("#4d4d4d")), ("Real GPT-4o (full color)", "#4d4d4d"))],
               loc="upper center", ncol=2, frameon=False, handlelength=1.3, bbox_to_anchor=(.53, 1.005))
    return fig


STEPS = [("lookup_user", "Look up\nthe user"), ("pick_history", "Open the last\nreservation"), ("search_params", "Search\nflights"),
         ("confirm_booking", "Book"), ("final_response", "Reply")]
QUANTILES = [("p5", .05), ("p25", .25), ("p50", .5), ("p75", .75), ("p90", .9), ("p95", .95), ("p99", .99)]


def call_latencies() -> dict[tuple[str, str], list[float]]:
    """Seconds of every completed call of the six methods' runs, by model and step ("all" for every step), connecting left out."""

    found: dict[tuple[str, str], list[float]] = defaultdict(list)

    def add(model: str, step: str, seconds: float) -> None:
        found[model, step].append(seconds)
        found[model, "all"].append(seconds)

    for _, _, _, set_name, method, _ in s7.LINES:
        with (s7.TASK8 / f"eval-real-{RATE}-{set_name}-{method}" / "calls.csv").open() as f:
            for c in csv.DictReader(f):
                if not c["error"]:
                    add("real", c["stage"], float(c["model_seconds"]) - float(c["connect_seconds"] or 0))
    with (s7.TASK8 / f"eval-real-{RATE}-replay-calls.csv").open() as f:
        for c in csv.DictReader(f):
            if not c["error"]:
                add("replay", c["stage"], float(c["seconds"]))
    return found


def latency_rows(found: dict[tuple[str, str], list[float]]) -> list[dict]:
    return [{"model": model, "step": step, "calls": len(v), "mean_s": round(statistics.mean(v), 3),
             **{f"{name}_s": round(s7.percentile(v, q), 3) for name, q in QUANTILES}, "max_s": round(max(v), 3),
             "over_4s": round(sum(x > 4 for x in v) / len(v), 4)}
            for step in ("all", *(name for name, _ in STEPS)) for model in ("real", "replay") for v in [found[model, step]]]


def draw_latency(found: dict[tuple[str, str], list[float]]) -> plt.Figure:
    """(a) the share of calls done within a time; (b) each step's P5 to P95, P25 to P75 and median."""

    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55, "xtick.labelsize": 7,
                         "ytick.labelsize": 7.3, "legend.fontsize": 7.8, "pdf.fonttype": 42})
    ink = {"real": "#303030", "replay": "#8a8a8a"}
    fig, (left, right) = plt.subplots(1, 2, figsize=(7, 2.45), width_ratios=(1, 1.45))
    fig.subplots_adjust(left=.07, right=.995, bottom=.27, top=.89, wspace=.2)
    for model, style in (("replay", (0, (4, 1.6))), ("real", "-")):
        v = sorted(found[model, "all"])
        left.plot([0, *v], [100 * i / len(v) for i in range(len(v) + 1)], color=ink[model], linewidth=1.3, linestyle=style,
                  drawstyle="steps-post")
    left.annotate("Real GPT-4o", (2.05, 53), xytext=(-5, 0), textcoords="offset points", ha="right", va="center", fontsize=7.3)
    left.annotate("LLM replay", (2.95, 76), xytext=(6, -3), textcoords="offset points", ha="left", va="center", fontsize=7.3)
    left.set_xlim(0, 6)
    left.set_ylim(0, 100)
    ev.labels(left, "y", [0, 25, 50, 75, 100])
    left.set_xticks(range(7))
    ev.setup(left, "Latency of one call (s)\n(a) All calls", "Calls completed (%)")
    for x, (step, _) in enumerate(STEPS):
        for side, model in ((-1, "replay"), (1, "real")):
            v, at = found[model, step], x + side * .19
            low, q1, middle, q3, high = (s7.percentile(v, q) for q in (.05, .25, .5, .75, .95))
            right.plot([at, at], [low, high], color=ink[model], linewidth=.9, zorder=2)
            right.bar(at, q3 - q1, bottom=q1, width=.3, color=pale("#4d4d4d") if model == "replay" else "#4d4d4d",
                      edgecolor="#161616", linewidth=.45, zorder=3)
            right.plot([at - .15, at + .15], [middle, middle], color="#161616" if model == "replay" else "white", linewidth=1.2, zorder=4)
    right.set_ylim(0, 5)
    ev.labels(right, "y", list(range(6)))
    right.set_xticks(range(len(STEPS)), [label for _, label in STEPS])
    right.set_xlim(-.55, len(STEPS) - .45)
    ev.setup(right, "(b) Each call of a task", "Latency of one call (s)")
    fig.legend(handles=[Patch(facecolor=c, edgecolor="#161616", linewidth=.45, label=n)
                        for n, c in (("LLM replay", pale("#4d4d4d")), ("Real GPT-4o", "#4d4d4d"))],
               loc="upper right", ncol=2, frameon=False, handlelength=1.3, bbox_to_anchor=(.99, 1.02))
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--calls", type=Path)
    given = parser.parse_args()
    if given.calls:
        write_calls(given.calls)
    rows = []
    for name, _, _, set_name, method, _ in s7.LINES:
        for row in (replay_row(name, set_name, method), real_row(name, set_name, method)):
            if row:
                tokens = (row["prompt_tokens_per_success"] or 0) + (row["completion_tokens_per_success"] or 0)
                rows.append({"line": name, "model": row.pop("panel"), **{k: v for k, v in row.items() if k != "line"},
                             "tokens_per_success": round(tokens / 1000, 2)})
    columns = list(dict.fromkeys(k for r in rows for k in r))
    with (s7.OUT / "real-gpt-4o.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, columns)
        writer.writeheader()
        writer.writerows(rows)
    s7.save(draw(rows), "real-gpt-4o")
    for r in rows:
        print(r["line"], r["model"], {k: r.get(k) for k in ("booked_per_min", "latency_mean_s", "latency_p95_s", "success_rate", "calls",
              "call_mean_s", "calls_per_success", "tokens_per_success", "usd_per_success", "inference_s", "other_s", "outcomes")})
    print(json.dumps(Counter(r["model"] for r in rows)))
    found = call_latencies()
    of_calls = latency_rows(found)
    with (s7.OUT / "real-gpt-4o-latency.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, list(of_calls[0]))
        writer.writeheader()
        writer.writerows(of_calls)
    s7.save(draw_latency(found), "real-gpt-4o-latency")


if __name__ == "__main__":
    main()
