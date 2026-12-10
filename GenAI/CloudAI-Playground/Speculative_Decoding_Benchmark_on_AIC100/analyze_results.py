#===-- analyze_results.py -------------------------------------------------===//
# Part of the Startup-Demos Project, under the MIT License
# See https://github.com/qualcomm/Startup-Demos/blob/main/LICENSE.txt
# for license information.
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: MIT License
#===----------------------------------------------------------------------===//

import csv
import glob
import json
import os

import pandas as pd

OUT_DIR = "results"
MODES = ["baseline", "draft_sd", "pld"]

METRIC_FIELDS = {
    "ttft_mean_ms": ["mean_ttft_ms", "ttft_mean_ms"],
    "ttft_p99_ms": ["p99_ttft_ms", "ttft_p99_ms"],
    "tpot_mean_ms": ["mean_tpot_ms", "tpot_mean_ms"],
    "throughput_tok_s": ["output_throughput", "throughput_tok_s"],
    "request_throughput_req_s": ["request_throughput", "request_throughput_req_s"],
}


def find_latest_result(mode):
    pattern = os.path.join(OUT_DIR, f"{mode}_*.json")
    matches = sorted(glob.glob(pattern))
    return matches[-1] if matches else None


def extract_metric(data, candidate_keys):
    for key in candidate_keys:
        if key in data:
            return data[key]
    return None


def load_mode_result(mode):
    path = find_latest_result(mode)
    if path is None:
        print(f"[{mode}] no result file found under {OUT_DIR}/ — skipping "
              f"(run_benchmark.py has not been executed yet for this mode).")
        return None

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    row = {"mode": mode, "source_file": path}
    for field, candidates in METRIC_FIELDS.items():
        row[field] = extract_metric(data, candidates)
    return row


def save_csv(rows, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def plot_ttft_comparison(rows, out_png):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed in this environment — skipping chart "
              "generation (comparison.csv was still written). Install it into "
              "the same venv vLLM runs in to enable the chart.")
        return False

    modes = [r["mode"] for r in rows]
    ttft_mean = [r["ttft_mean_ms"] or 0 for r in rows]

    plt.figure()
    plt.bar(modes, ttft_mean)
    plt.xlabel("Decoding mode")
    plt.ylabel("TTFT mean (ms)")
    plt.title("TTFT Comparison — long_context_repetitive, output_len=128, concurrency=1")
    plt.grid(True, axis="y", linestyle="--", alpha=0.6)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.tight_layout()
    plt.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close()
    return True


def main():
    rows = [load_mode_result(mode) for mode in MODES]
    rows = [r for r in rows if r is not None]

    if not rows:
        print("No result files found for any mode. Run "
              "'run_benchmark.py --execute' first.")
        return

    df = pd.DataFrame(rows)
    print(df.to_string(index=False))

    csv_path = os.path.join(OUT_DIR, "comparison.csv")
    save_csv(rows, csv_path)
    print(f"\nSaved comparison CSV -> {csv_path}")

    if len(rows) == len(MODES):
        png_path = os.path.join(OUT_DIR, "ttft_comparison.png")
        if plot_ttft_comparison(rows, png_path):
            print(f"Saved TTFT comparison chart -> {png_path}")
    else:
        missing = set(MODES) - {r["mode"] for r in rows}
        print(f"Skipping chart generation — missing results for: {sorted(missing)}")


if __name__ == "__main__":
    main()
