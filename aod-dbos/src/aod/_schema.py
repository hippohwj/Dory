"""aod_meta tables (design Appendix B). Each binding's migrate() runs DDL."""

from __future__ import annotations

DDL = """
CREATE SCHEMA IF NOT EXISTS aod_meta;

CREATE TABLE IF NOT EXISTS aod_meta.aod_request (
  tenant_id text NOT NULL,
  request_id text NOT NULL,
  input_digest bytea NOT NULL,
  input_bytes bytea NOT NULL,
  code_version text NOT NULL,
  policy_version text NOT NULL,
  execution_epoch bigint NOT NULL CHECK (execution_epoch > 0),
  owner_id text NOT NULL,
  status text NOT NULL CHECK
    (status IN ('RUNNING','COMMITTED','FAILED','CANCELLED')),
  failure_reason text,
  rounds_used integer NOT NULL DEFAULT 0,
  max_rounds integer NOT NULL,
  compute_calls_used integer NOT NULL DEFAULT 0,
  max_compute_calls integer NOT NULL,
  last_budget_token text,
  deadline_at timestamptz NOT NULL,
  result_codec text,
  result_bytes bytea,
  committed_at timestamptz,
  PRIMARY KEY (tenant_id, request_id),
  CHECK (rounds_used >= 0 AND rounds_used <= max_rounds),
  CHECK (compute_calls_used >= 0
     AND compute_calls_used <= max_compute_calls),
  CHECK (status <> 'COMMITTED'
     OR (result_codec IS NOT NULL AND result_bytes IS NOT NULL
         AND committed_at IS NOT NULL)),
  CHECK (failure_reason IS DISTINCT FROM 'BUSINESS_ERROR'
     OR (status = 'FAILED' AND result_codec IS NOT NULL
         AND result_bytes IS NOT NULL AND committed_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS aod_meta.aod_lease (
  tenant_id text NOT NULL,
  request_id text NOT NULL,
  execution_epoch bigint NOT NULL,
  owner_id text NOT NULL,
  expires_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, request_id),
  FOREIGN KEY (tenant_id, request_id)
    REFERENCES aod_meta.aod_request
);

CREATE TABLE IF NOT EXISTS aod_meta.aod_memo (
  tenant_id text NOT NULL,
  request_id text NOT NULL,
  task_name text NOT NULL,
  contract_version text NOT NULL,
  input_hash bytea NOT NULL,
  input_bytes bytea NOT NULL,
  output_codec text NOT NULL,
  output_bytes bytea NOT NULL,
  created_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, request_id, task_name,
               contract_version, input_hash),
  FOREIGN KEY (tenant_id, request_id)
    REFERENCES aod_meta.aod_request
);
"""

