"""
One method of hybrid-ol in this process: task8_hybrid_ol.install() (the
agents' arrival rate from TASK8_HYBRID_OL_RATE, their first arrival from
TASK8_HYBRID_OL_START, at the release without it, and the OLTP loop from
TASK8_HYBRID_OL_OLTP, open without it), then the method's unchanged module
as its command line runs it (python -m premise_bench.task8_isos ...), with
the arguments that follow; --b-oltp SPEC gives the OLTP threads or streams
(threads, think, mix). task8_hybrid_ol_compare starts it the way
task8_compare starts the method modules. From tau-bench/:

    TASK8_HYBRID_OL_RATE=0.8 PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_hybrid_ol_method --method dory-facts \\
        --manifest manifest.json --run-id RUN --out results.json --variant dory-facts \\
        --b-oltp '{"threads": 16, "think": 15, "mix": {"seat_hold": 34, "price_change": 33, "ops_retime": 33}}'
"""

from __future__ import annotations

import runpy
import sys

from premise_bench import task8_hybrid_ol

# method -> the module task8_compare runs it with
MODULES = {
    "plain": "premise_bench.task8_isos",
    "long-ssi": "premise_bench.task8_dbos_cc",
    "dory": "premise_bench.task8_dory",
    "dory-facts": "premise_bench.task8_dory",
}


def split_method(argv: list[str]) -> tuple[str, list[str]]:
    """--method NAME out of the arguments, and the arguments left for the method's command line."""

    rest, method = [], None
    items = iter(argv)
    for arg in items:
        if arg == "--method":
            method = next(items, None)
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1]
        else:
            rest.append(arg)
    if method not in MODULES:
        raise SystemExit(f"--method: one of {', '.join(MODULES)}")
    return method, rest


def main() -> None:
    method, rest = split_method(sys.argv[1:])
    try:
        task8_hybrid_ol.install()
    except ValueError as e:
        raise SystemExit(str(e))
    module = MODULES[method]
    sys.argv = [module, *rest]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
