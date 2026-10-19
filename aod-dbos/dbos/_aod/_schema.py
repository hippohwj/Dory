"""aod_meta tables on the business database (design Appendix B). The binding's
migrate() runs DDL.

workflow_status  AoD's status of each AoD workflow: the owner_xid of the
                 execution that owns it, budgets, and the outcome, which
                 commits in V together with the workflow's writes.
step_outputs     every step call of every trace: input and result, for
                 transactions and steps alike (§7).
"""

from __future__ import annotations

DDL = """
CREATE SCHEMA IF NOT EXISTS aod_meta;

CREATE TABLE IF NOT EXISTS aod_meta.workflow_status (
  tenant_id text NOT NULL,
  workflow_id text NOT NULL,
  name text NOT NULL,
  input_digest bytea NOT NULL,
  input_bytes bytea NOT NULL,
  code_version text NOT NULL,
  policy_version text NOT NULL,
  owner_xid text NOT NULL,
  status text NOT NULL CHECK
    (status IN ('PENDING','SUCCESS','ERROR','CANCELLED')),
  error_reason text,
  attempts_used integer NOT NULL DEFAULT 0,
  max_attempts integer NOT NULL,
  step_executions_used integer NOT NULL DEFAULT 0,
  max_step_executions integer NOT NULL,
  deadline_at timestamptz NOT NULL,
  output_codec text,
  output_bytes bytea,
  completed_at timestamptz,
  PRIMARY KEY (tenant_id, workflow_id),
  CHECK (attempts_used >= 0 AND attempts_used <= max_attempts),
  CHECK (step_executions_used >= 0
     AND step_executions_used <= max_step_executions),
  CHECK (status <> 'SUCCESS'
     OR (output_codec IS NOT NULL AND output_bytes IS NOT NULL
         AND completed_at IS NOT NULL)),
  CHECK (error_reason IS DISTINCT FROM 'BUSINESS_ERROR'
     OR (status = 'ERROR' AND output_codec IS NOT NULL
         AND output_bytes IS NOT NULL AND completed_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS aod_meta.step_outputs (
  tenant_id text NOT NULL,
  workflow_id text NOT NULL,
  trace_no integer NOT NULL,
  step_id integer NOT NULL,
  kind text NOT NULL CHECK (kind IN ('transaction','step')),
  function_name text NOT NULL,
  contract_version text,
  input_hash bytea NOT NULL,
  input_bytes bytea NOT NULL,
  output_codec text,
  output_bytes bytea,
  error_bytes bytea,
  created_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, workflow_id, trace_no, step_id),
  FOREIGN KEY (tenant_id, workflow_id)
    REFERENCES aod_meta.workflow_status,
  CHECK (kind = 'transaction' OR contract_version IS NOT NULL)
);

"""
