"""Quick test of the contract step alone: old against new, on the same file lists.

It does not search any code. It takes the files that the agent already found in the saved test runs, asks the
old and the new contract step about them, and marks both answers. Run it with:
    uv run --no-project python compare_contract.py
Stop it any time with Ctrl+C and start it again: finished answers are kept.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import evaluate
from investigator.config import get_model
from investigator.llm import RunMeter
from investigator.run_one import model_error_message
from investigator.scope import count_application_files

ROOT = Path(__file__).resolve().parent
KEY = ROOT / "answer_key_DO_NOT_SHOW_AGENT" / "answer_key.json"
STEPS = ("old", "new")


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def database_changed(key: dict[str, Any]) -> str:
    """Taken from the real change and given to both steps, so that only the contract step is compared."""
    return "yes" if any("/migrations/" in json.dumps(item) for item in key.get("new_files_not_scored") or []) else "no"


def build_cases(root: Path, keys: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    texts = {row["id"]: row["request"] for name in ("scored", "followup") for row in evaluate.load_requests(root, name)}
    cases = []
    for set_name in ("scored", "followup"):
        for run in (1, 2, 3):
            path = root / "predictions" / f"agent-{set_name}-run{run}-details.json"
            if not path.is_file():
                print(f"Not found, skipped: {path.name}")
                continue
            for request_id, detail in load(path).items():
                key = keys.get(request_id)
                if not key or not key.get("must_find"):
                    continue
                impacts = [dict(item) for item in detail.get("reasons") or []]
                real = [{"file": item["file"], "change_needed": "must_change"} for item in key["must_find"]]
                found, needed = count_application_files(impacts), count_application_files(real)
                want = key["scope"]
                # Defects and included work are covered whatever the number of files.
                count_matters = want["verdict"] == "new_work" or (
                    want["verdict"] == "in_scope" and not any(c.startswith("3.") for c in want["clauses"])
                )
                cases.append(
                    {
                        "name": f"{request_id}-run{run}",
                        "id": request_id,
                        "request": texts[request_id],
                        "assumed": str(detail.get("triage_assumed") or ""),
                        "impacts": impacts,
                        "db": database_changed(key),
                        # Same side of the 2-file limit as the real change? If not, the search caused the error.
                        "files_ok": not count_matters or (0 < found <= 2) == (needed <= 2),
                    }
                )
    return cases


_STEP_LOCK = threading.Lock()


class SlowDown:
    """Keeps all AI calls together under the limit of the account, and waits if the limit is still hit."""

    def __init__(self, ask: Any, per_minute: int, wait: float = 30, tries: int = 6) -> None:
        self.ask, self.gap, self.wait, self.tries = ask, 60 / max(1, per_minute), wait, tries
        self.lock, self.next_at = threading.Lock(), 0.0
        self.waited = threading.local()

    def _my_turn(self) -> None:
        with self.lock:
            at = max(time.monotonic(), self.next_at)
            self.next_at = at + self.gap
        pause = max(0.0, at - time.monotonic())
        self.waited.seconds = getattr(self.waited, "seconds", 0.0) + pause
        time.sleep(pause)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        for attempt in range(self.tries):
            self._my_turn()
            try:
                return self.ask(*args, **kwargs)
            except Exception as exc:
                text = str(exc).lower()
                if attempt == self.tries - 1 or not ("429" in text or "rate limit" in text):
                    raise
                print(f"  Limit of the account reached, waiting {self.wait:.0f} seconds", flush=True)
                with self.lock:
                    self.next_at = max(self.next_at, time.monotonic() + self.wait)


def judge(step: str, case: dict[str, Any], model: Any) -> dict[str, Any]:
    meter = RunMeter()
    slow = evaluate.invoke_structured if isinstance(evaluate.invoke_structured, SlowDown) else None
    if slow:
        slow.waited.seconds = 0.0
    started = time.perf_counter()
    scope = evaluate.run_scope(model, case["request"], case["assumed"], case["impacts"], case["db"], "", meter)
    return {
        "verdict": scope.get("verdict"),
        "clauses": scope.get("clauses"),
        "broken_assumptions": scope.get("broken_assumptions"),
        "reason": scope.get("reason"),
        "unknown": scope.get("unknown"),
        "parts": scope.get("parts") or [],
        # Without the time that this test waits because of the limit of the account.
        "seconds": round(time.perf_counter() - started - (slow.waited.seconds if slow else 0.0), 1),
        **meter.as_dict(),
    }


def run(root: Path, cases: list[dict[str, Any]], out: Path, model: Any, workers: int = 2) -> dict[str, Any]:
    saved: dict[str, Any] = load(out) if out.is_file() else {}
    for step in STEPS:
        os.environ["CONTRACT_STEP"] = step
        todo = [case for case in cases if f"{step}/{case['name']}" not in saved]
        print(f"\n{step} contract step: {len(todo)} to do, {len(cases) - len(todo)} already done", flush=True)
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = {pool.submit(judge, step, case, model): case for case in todo}
            for job in as_completed(jobs):
                case = jobs[job]
                done += 1
                try:
                    answer = job.result()
                except Exception as exc:
                    print(f"  {done}/{len(todo)} {case['name']}: error, {model_error_message(exc)}", flush=True)
                    continue
                with _STEP_LOCK:
                    saved[f"{step}/{case['name']}"] = answer
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
                print(f"  {done}/{len(todo)} {case['name']}", flush=True)
    os.environ.pop("CONTRACT_STEP", None)
    return saved


def report(cases: list[dict[str, Any]], saved: dict[str, Any], keys: dict[str, dict[str, Any]]) -> None:
    ids = list(dict.fromkeys(case["id"] for case in cases))
    right = {step: Counter() for step in STEPS}
    total: Counter = Counter()
    fair, fair_total = Counter(), 0
    wrong: list[str] = []
    hits, needed, claimed = Counter(), 0, Counter()
    missing = 0
    for case in cases:
        answers = {step: saved.get(f"{step}/{case['name']}") for step in STEPS}
        if not all(answers.values()):
            missing += 1
            continue
        want = keys[case["id"]]["scope"]
        must, arguable = set(want["assumptions_broken"]), set(want["assumptions_arguable"])
        total[case["id"]] += 1
        needed += len(must)
        fair_total += case["files_ok"]
        for step, answer in answers.items():
            good = answer["verdict"] == want["verdict"]
            right[step][case["id"]] += good
            fair[step] += good and case["files_ok"]
            told = set(answer.get("broken_assumptions") or [])
            hits[step] += len(told & must)
            claimed[step] += len(told - must - arguable)
            if not good:
                why = "" if case["files_ok"] else " (the file list was already wrong)"
                wrong.append(f"{step}  {case['name']}: said {answer['verdict']}, should be {want['verdict']}{why}")
    print(f"\n{'ID':6}{'Should be':12}{'Old':>8}{'New':>8}")
    for i in ids:
        if total[i]:
            print(f"{i:6}{keys[i]['scope']['verdict']:12}{right['old'][i]:>4} of {total[i]}{right['new'][i]:>4} of {total[i]}")
    n = sum(total.values())
    print("\nSUMMARY")
    print(f"{'':44}{'Old':>10}{'New':>10}")
    rows = [
        ("Contract answers right", *(f"{sum(right[s].values())} of {n}" for s in STEPS)),
        ("  only where the file list was good enough", *(f"{fair[s]} of {fair_total}" for s in STEPS)),
        ("Broken assumptions found", *(f"{hits[s]} of {needed}" for s in STEPS)),
        ("Assumptions claimed wrongly", *(str(claimed[s]) for s in STEPS)),
    ]
    for label, field in (("AI calls", "model_calls"), ("Tokens", None), ("Seconds", "seconds")):
        values = []
        for step in STEPS:
            got = [saved[f"{step}/{c['name']}"] for c in cases if f"{step}/{c['name']}" in saved]
            amount = sum(a[field] if field else a["input_tokens"] + a["output_tokens"] for a in got) / max(1, len(got))
            values.append(f"{amount:,.0f}" if field is None else f"{amount:.1f}")
        rows.append((f"{label} per request", *values))
    for label, old, new in rows:
        print(f"{label:44}{old:>10}{new:>10}")
    print("\nWRONG ANSWERS")
    print("\n".join(sorted(wrong)) or "none")
    if missing:
        print(f"\n{missing} cases are not finished. Run the same command again.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--round", type=int, default=1, help="Use a new number to repeat the whole test.")
    parser.add_argument("--report", action="store_true", help="Only show the saved result.")
    parser.add_argument("--per-minute", type=int, default=15, help="AI calls per minute. New accounts may send 20.")
    args = parser.parse_args(argv)
    keys = {row["id"]: row for row in load(KEY)}
    cases = build_cases(ROOT, keys)
    if not cases:
        print("No saved agent runs were found in the predictions folder.")
        return 1
    out = ROOT / "predictions" / f"contract-step-round{args.round}.json"
    first = ROOT / "predictions" / "contract-step-round1.json"
    if args.round > 1 and not args.report and not out.is_file() and first.is_file():
        # The old step has not changed, so its answers from round 1 count again.
        old = {name: answer for name, answer in load(first).items() if name.startswith("old/")}
        out.write_text(json.dumps(old, indent=1, ensure_ascii=False), encoding="utf-8")
    evaluate.invoke_structured = SlowDown(evaluate.invoke_structured, args.per_minute)
    saved = (load(out) if out.is_file() else {}) if args.report else run(ROOT, cases, out, get_model())
    report(cases, saved, keys)
    print(f"\nAll answers with their reasons: {out.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
