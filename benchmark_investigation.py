"""Compare investigation modes against the same synthetic audit evidence."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from app import new_audit
from audit import read_batch
from investigation import investigate

ROOT = Path(__file__).resolve().parent


def matches(card, expected):
    ticket, title, evidence = expected
    return title.casefold() in card["title"].casefold() and any(
        source["ticket"] == ticket and evidence.casefold() in source["text"].casefold()
        for source in card["sources"]
    )


def run(cases, use_model):
    runs = []
    for case in cases:
        with (ROOT / case["file"]).open(encoding="utf-8-sig", newline="") as stream:
            audit = new_audit(read_batch(stream, "", ""), case["file"], use_model=False)
        start = perf_counter()
        result = investigate(audit, case["question"], use_model=use_model)
        elapsed = perf_counter() - start
        cards, expected = result["cards"], case["expected"]
        missed = [item for item in expected if not any(matches(card, item) for card in cards)]
        first = next((i for i, card in enumerate(cards, 1) if any(matches(card, item) for item in expected)), None)
        correct = not missed and (
            not case.get("abstain") or (not cards and case["abstain"] in result["message"])
        )
        runs.append({"id": case["id"], "correct": correct, "first": first, "missed": missed,
                     "hits": len(expected) - len(missed), "expected": len(expected), "seconds": elapsed,
                     "mode": result["mode"]})
        print(f"{case['id']:24s} {'PASS' if correct else 'MISS':4s}  "
              f"first relevant: {first or '-'}  {elapsed:.2f}s  {result['mode']}")
        for ticket, title, evidence in missed:
            print(f"  Missing: {ticket} | {title} | {evidence}")
    positive = [row for row in runs if row["expected"]]
    print(f"Cases {sum(row['correct'] for row in runs)}/{len(runs)} | "
          f"citation recall@6 {sum(row['hits'] for row in runs)}/{sum(row['expected'] for row in runs)} | "
          f"relevant in top 3 {sum(row['first'] is not None and row['first'] <= 3 for row in positive)}/{len(positive)} | "
          f"median {median(row['seconds'] for row in runs):.2f}s")
    if use_model:
        print(f"Model used for {sum(row['mode'] == 'Model-assisted prioritization' for row in positive)}/{len(positive)} "
              "positive cases; remaining cases fell back to the ranker.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("ranker", "model", "both"), default="ranker")
    args = parser.parse_args()
    cases = json.loads((ROOT / "auditor_questions.json").read_text(encoding="utf-8-sig"))
    for mode in (("ranker", "model") if args.mode == "both" else (args.mode,)):
        print(f"\n{mode.upper()}")
        run(cases, use_model=mode == "model")
