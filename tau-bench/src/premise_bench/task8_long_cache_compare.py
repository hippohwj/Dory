"""
hybrid-ol's runner (task8_hybrid_ol_compare) with long-ssi-facts beside its
own methods: the long transaction with a prompt cache and dory-facts' facts
(task8_long_cache, started with --hybrid-ol in its process). The runner is
not changed; this process only adds the method to its methods
(task8_hybrid_ol_compare.METHODS) and to the methods that must pass the
consistency check (task8_compare.PROTECTED, as long-ssi does). The command
line is the runner's: name the method with --methods. Summarize a result
set that holds it with this module too, since the runner alone does not
know it. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_long_cache_compare run --stage hybrid-ol-cross \\
        --methods long-ssi-facts --output results/hybrid-ol-...
"""

from __future__ import annotations

from premise_bench import task8_compare as compare
from premise_bench import task8_hybrid_ol_compare as hybrid_ol_compare

# task8_long_cache.METHOD (not imported here, since that module migrates the
# business database when it is imported).
NAME = "long-ssi-facts"
METHODS: dict[str, tuple[str, list[str]]] = {NAME: ("premise_bench.task8_long_cache", ["--hybrid-ol"])}


def install() -> None:
    """The method in the runner's tables, in this process; again does nothing."""

    hybrid_ol_compare.METHODS.update(METHODS)
    if NAME not in compare.PROTECTED:
        compare.PROTECTED = (*compare.PROTECTED, NAME)


def main() -> None:
    install()
    hybrid_ol_compare.main()


if __name__ == "__main__":
    main()
