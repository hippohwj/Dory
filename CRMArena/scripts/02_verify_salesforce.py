#!/usr/bin/env python3
"""Step 2 of TUTORIAL.md — verify Salesforce connectivity for each org type.

Exits 0 if at least one org connects successfully, 1 if all fail.
"""
import pathlib
import sys

# Self-bootstrap: add project root to sys.path so we don't depend on
# `pip install -e .` having registered the package successfully (the
# setuptools editable-install path-file can fail silently on some setups).
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from crm_sandbox.env.connect_sandbox import SalesforceConnector  # noqa: E402

ORG_TYPES = ["b2b", "b2c", "original"]
results: dict[str, str] = {}

for org in ORG_TYPES:
    print(f"\n[{org}] connecting ...")
    try:
        sf = SalesforceConnector(org_type=org)
        rows, status = sf.run_query("SELECT Id, Name FROM Account LIMIT 1")
        if status == 1:
            sample = rows[0] if rows else "(no rows)"
            print(f"[{org}] OK — sample: {sample}")
            results[org] = "ok"
        else:
            print(f"[{org}] query failed: {rows}")
            results[org] = f"query_failed: {rows}"
    except ValueError as e:
        print(f"[{org}] skipped — {e}")
        results[org] = "no_credentials"
    except Exception as e:
        print(f"[{org}] connection failed — {type(e).__name__}: {e}")
        results[org] = f"connection_failed: {type(e).__name__}"

print("\n--- summary ---")
for org, status in results.items():
    marker = "OK" if status == "ok" else "FAIL"
    print(f"  [{org:<8}] {marker}  ({status})")

ok_count = sum(1 for s in results.values() if s == "ok")
if ok_count == 0:
    print("\nNo org connected. Next steps:")
    print("  - Verify .env has correct SALESFORCE_*_USERNAME / PASSWORD / SECURITY_TOKEN.")
    print("  - Try the credentials in README.md (newer than .env.example).")
    print("  - If still failing, the shared sandbox may be rotated — see TUTORIAL.md.")
    sys.exit(1)
else:
    print(f"\n{ok_count}/{len(ORG_TYPES)} orgs reachable. Proceed to 03_verify_llm.py.")
    sys.exit(0)
