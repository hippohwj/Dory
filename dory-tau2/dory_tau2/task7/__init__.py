"""The task-7 contention experiment on τ²'s airline domain, with the metrics
of the earlier AoD report, for Dory three ways: dory-tau2, dory-dbos and
dory-langgraph.

    python -m dory_tau2.task7 run --database-url postgresql+psycopg://... --output DIR
    python -m dory_tau2.task7 report DIR

workload.py defines the workflows, core.py, dbos_app.py and
langgraph_app.py run them, trace.py measures Dory from its events,
evaluation.py checks the results and report.py writes comparison.md.
"""
