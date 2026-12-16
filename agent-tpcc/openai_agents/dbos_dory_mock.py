"""
His Dory agent on DBOS (../mini_dory_agent1_history.py, the program of his
interference experiment) as it is, with his mock model (../mock_llm.py) in
place of the endpoint: the dory-dbos method of run_interference.sh, to set
beside the dory method of tpcc_agents.py.

His program reads the model's endpoint from OPENAI_BASE_URL and
OPENROUTER_API_KEY and has no mock of its own. This runs its entry point
(parse_args, DBOS.launch, main, DBOS.destroy) with its create_client
replaced by mock_llm.create_mock_client (MOCK_LLM_DELAY seconds a call),
counts the model calls, and writes his summary with model_calls added to
--out. His program appends its summary to baseline_tpcc_dory_history.txt in
the working directory; this runs it in a new temporary one and reads it
back from there. The other arguments are his: --k, --concurrency,
--skewness.

    PYTHONPATH=../dory-dbos:../dory-core MOCK_LLM_DELAY=3 \\
    TPCC_DATABASE_URL=postgresql+psycopg://... DORY_SYSTEM_DATABASE_URL=postgresql+psycopg://... \\
    python openai_agents/dbos_dory_mock.py --k 3 --concurrency 20 --skewness 1.2 --out summary.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

AGENT_TPCC = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True, help="where to write his summary, with model_calls")
    ours, his_args = parser.parse_known_args()
    out = Path(ours.out).resolve()

    sys.path.insert(0, str(AGENT_TPCC))
    os.environ.setdefault("OPENAI_MODEL", "mock")
    import mock_llm  # noqa: E402
    import mini_dory_agent1_history as his  # noqa: E402  (constructs DBOS with his config)
    from dbos import DBOS  # noqa: E402

    calls = [0]
    lock = threading.Lock()

    def create_client():
        client = mock_llm.create_mock_client()
        create = client.chat.completions.create

        async def counted(*args, **kwargs):
            with lock:
                calls[0] += 1
            return await create(*args, **kwargs)

        client.chat.completions.create = counted
        return client

    his.create_client = create_client
    sys.argv = [str(AGENT_TPCC / "mini_dory_agent1_history.py"), *his_args]
    os.chdir(tempfile.mkdtemp(prefix="dory-dbos-"))

    his.parse_args()
    DBOS.launch()
    loops = []
    try:
        loops = his.main()
    finally:
        DBOS.destroy()
        for loop in loops:
            if not loop.is_closed():
                loop.close()

    summary = json.loads(Path("baseline_tpcc_dory_history.txt").read_text(encoding="utf-8"))
    summary["model_calls"] = calls[0]
    out.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
