"""
The eval harness: measures how well the review bot matches what human
reviewers actually flagged.

Feed it a small labeled set of historical PRs where you already know
what a human reviewer flagged (see ../../datasets/eval_set.example.json
for the format), run the bot on the same diffs, and score
precision/recall/noise.

Usage (run from backend/):
    python scripts/eval_harness.py --dataset ../datasets/eval_set.json
"""

import argparse
import json
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.github_service import get_pr_changed_files
from app.services.rag_engine import retrieve_context, generate_review


def fuzzy_match(bot_issue: dict, human_issue: dict) -> bool:
    same_file = bot_issue.get("file", "").endswith(human_issue["file"]) or \
                human_issue["file"].endswith(bot_issue.get("file", ""))
    line_close = abs((bot_issue.get("line") or 0) - human_issue["line"]) <= 3
    return same_file and line_close


def evaluate(dataset_path: str):
    with open(dataset_path) as f:
        dataset = json.load(f)

    total_human = 0
    total_bot = 0
    true_positives = 0

    for case in dataset:
        repo, pr_number = case["repo"], case["pr_number"]
        human_comments = case["human_comments"]
        total_human += len(human_comments)

        changed_files = get_pr_changed_files(repo, pr_number)
        bot_issues = []
        for cf in changed_files:
            if not cf.patch:
                continue
            retrieved = retrieve_context(repo, cf.patch)
            bot_issues.extend(generate_review(cf.filename, cf.patch, retrieved))

        total_bot += len(bot_issues)

        matched_human = set()
        for bi in bot_issues:
            for i, hi in enumerate(human_comments):
                if i not in matched_human and fuzzy_match(bi, hi):
                    matched_human.add(i)
                    true_positives += 1
                    break

    precision = true_positives / total_bot if total_bot else 0
    recall = true_positives / total_human if total_human else 0
    noise_rate = 1 - precision if total_bot else 0

    print(f"PRs evaluated:     {len(dataset)}")
    print(f"Human comments:    {total_human}")
    print(f"Bot comments:      {total_bot}")
    print(f"Matched (TP):      {true_positives}")
    print(f"Precision:         {precision:.2%}")
    print(f"Recall:            {recall:.2%}")
    print(f"Noise rate:        {noise_rate:.2%}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    args = parser.parse_args()
    evaluate(args.dataset)
