from __future__ import annotations

import argparse
import json

from .agent import generate_premise
from .db import fresh_db
from .evaluate import evaluate_premise, metrics


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument('--model', default='openai/gpt-4.1-mini')
    p.add_argument('--premise-sql', help='Skip LLM and evaluate this SQL premise directly')
    args = p.parse_args()

    if args.premise_sql:
        premise = args.premise_sql
        explanation = '(provided manually)'
    else:
        with fresh_db() as conn:
            answer = generate_premise(conn, args.model)
        premise = answer.premise_sql
        explanation = answer.explanation

    print('\n=== Generated premise ===')
    print(premise)
    print('\n=== Agent explanation ===')
    print(explanation)

    results = evaluate_premise(premise)
    print('\n=== Concurrency perturbations ===')
    for r in results:
        verdict = 'GOOD'
        if r.premise_accepts and not r.action_valid:
            verdict = 'UNSAFE_ACCEPT'
        elif (not r.premise_accepts) and r.action_valid:
            verdict = 'FALSE_REJECT'
        print(f'{r.mutation:42} category={r.category:22} premise={str(r.premise_accepts):5} valid={str(r.action_valid):5} {verdict}')

    print('\n=== Metrics ===')
    print(json.dumps(metrics(results), indent=2))

if __name__ == '__main__':
    main()
