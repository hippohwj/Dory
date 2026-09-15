#!/usr/bin/env python3
"""Step 3 of TUTORIAL.md — verify the LLM provider responds.

Defaults to OpenAI gpt-4o-mini (cheapest path for the smoke test).
"""
import argparse
import sys
from dotenv import load_dotenv

load_dotenv()

import litellm  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--model", default="gpt-4o-mini-2024-07-18")
parser.add_argument("--provider", default="openai")
args = parser.parse_args()

print(f"Testing {args.provider}/{args.model} ...")
try:
    res = litellm.completion(
        model=args.model,
        custom_llm_provider=args.provider,
        messages=[{"role": "user", "content": "Reply with the single word OK."}],
        max_tokens=10,
    )
    content = (res.choices[0].message.content or "").strip()
    print(f"Response: {content!r}")
    if "OK" in content.upper():
        print("LLM verified.")
        sys.exit(0)
    print("Got a response but it didn't contain 'OK'. The model is reachable; check the prompt.")
    sys.exit(0)
except Exception as e:
    print(f"LLM call failed — {type(e).__name__}: {e}")
    print()
    print("Next steps:")
    print(f"  - Ensure the right API key for '{args.provider}' is set in .env.")
    print("    (OPENAI_API_KEY for openai, TOGETHERAI_API_KEY for together_ai, etc.)")
    print("  - Confirm the model name is valid for the provider.")
    sys.exit(1)
