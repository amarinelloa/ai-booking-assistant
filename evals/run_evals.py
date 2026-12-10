"""
Run the evaluation set against the real Gemini model.

    python -m evals.run_evals                 # every case once
    python -m evals.run_evals --repeat 3      # each case 3 times (models vary from run to run)
    python -m evals.run_evals --only booking  # cases whose name contains "booking"
    python -m evals.run_evals --list          # list the cases

Needs GOOGLE_API_KEY. Nothing real is booked or sent: the calendar, email and
Google Tasks are replaced by fakes. Each run costs a few dozen Gemini requests.
Exit code 0 means every case passed at least --min-pass-rate of its runs.
"""

from __future__ import annotations

import argparse
import sys
import time

from booking_assistant import config
from evals.cases import build_cases
from evals.harness import run_case


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeat", type=int, default=1, help="runs per case (default 1)")
    parser.add_argument("--only", default="", help="run only cases whose name contains this text")
    parser.add_argument("--min-pass-rate", type=float, default=1.0, help="share of runs that must pass (default 1.0)")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds to wait between cases (for rate limits)")
    parser.add_argument("--list", action="store_true", help="list the cases and exit")
    args = parser.parse_args(argv)

    cases = [c for c in build_cases() if args.only in c.name]
    if args.list:
        for case in cases:
            print(f"{case.name:45} {case.description}")
        return 0
    if not cases:
        print(f"No case name contains {args.only!r}. Use --list to see them.")
        return 2
    if not config.GOOGLE_API_KEY:
        print("GOOGLE_API_KEY is not set. Add it to .env to run the evaluation set.")
        return 2

    print(f"Model: {config.GEMINI_MODEL}. {len(cases)} case(s) x {args.repeat} run(s).\n")
    failing = []
    for case in cases:
        results = []
        for _ in range(args.repeat):
            results.append(run_case(case))
            time.sleep(args.pause)
        passed = sum(r.passed for r in results)
        ok = passed / len(results) >= args.min_pass_rate
        print(f"{'PASS' if ok else 'FAIL'}  {case.name}  ({passed}/{len(results)})")
        for result in results:
            if not result.passed:
                for problem in [result.error] if result.error else result.problems:
                    print(f"      - {problem}")
                print(result.transcript())
        if not ok:
            failing.append(case.name)

    print(f"\n{len(cases) - len(failing)}/{len(cases)} cases passed.")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
