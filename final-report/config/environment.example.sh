# The variables the run scripts read. Copy it, fill in the <...>, and source it from the repository's root.
# Passwords and keys are yours: none is in this repository.
#
# The task 8 experiments (E1, E5 to E8) and the TPC-C ones (E3, E10) use database servers of their own:
# databases.md says how they were made.

ROOT=$(pwd)
export PYTHONPATH=$ROOT/tau-bench/src:$ROOT/tau-bench/external/tau2-bench/src:$ROOT/dory-openai-agents:$ROOT/dory-core:$ROOT/toolspec:$ROOT/dory-dbos
export PY='<a Python 3.12 with requirements.txt>'
export VM_TYPE='<the machine type, for environment.json>'          # Standard_D8s_v4 in the runs

# --- Task 8 on PostgreSQL (set pg, and E7) ---
export TAU2_DB_BACKEND=postgres
export TAU2_POSTGRES_HOST=127.0.0.1 TAU2_POSTGRES_PORT=55432 TAU2_POSTGRES_USER=dory
export TAU2_POSTGRES_PASSWORD='<password>'
export TAU2_POSTGRES_ODBC_DRIVER='PostgreSQL Unicode' TAU2_POSTGRES_MAINTENANCE_DATABASE=postgres
# Leave TASK8_DATABASE unset: each set has a database of its own (tau2_task8, tau2_task8_ulock, tau2_task8_occ).

# --- Task 8 on SQL Server (sets 2pl and occ): set this for them, and unset it for pg.
# The script itself sets TASK8_MSSQL_UPDATE_LOCKS=1 (2pl) or TASK8_MSSQL_TABLES=memory (occ).
# export TASK8_DATABASE_URL='mssql+pyodbc://<user>:<password>@127.0.0.1:51433/master?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes'

# --- TPC-C (E3, E10) ---
export PGHOST=127.0.0.1 PGPORT=55433 PGUSER=dory PGPASSWORD='<password>'
export CROSS_MSSQL_URL='mssql+pyodbc://<user>:<password>@127.0.0.1:51434/master?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes'
export GO_TPC_OPEN='<go-tpc-open, built by agent-tpcc/openai_agents/go-tpc-open/build.sh>'

# --- The databases' containers, whose limits and CPU time the runs record ---
export DB_CONTAINER='<the PostgreSQL container of the experiment>' MSSQL_DB_CONTAINER='<the TPC-C SQL Server container>'

# --- The LLM replay ---
# Nothing to set: no model is called and no key is needed. Build its files once:
# final-report/scripts/eval-calibration-run.sh build-replay. LLM_REPLAY.md says how to use another recording
# (CALIBRATION=FILE, HISTORY_CALIBRATION=FILE).
