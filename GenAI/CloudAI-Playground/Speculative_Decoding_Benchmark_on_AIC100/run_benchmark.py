#===-- run_benchmark.py ---------------------------------------------------===//
# Part of the Startup-Demos Project, under the MIT License
# See https://github.com/qualcomm/Startup-Demos/blob/main/LICENSE.txt
# for license information.
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: MIT License
#===----------------------------------------------------------------------===//

import argparse
import os
import subprocess
import sys
from datetime import datetime

import yaml

BENCHMARK_SERVING_PATH = "/opt/qti-aic/integrations/vllm/benchmarks/benchmark_serving.py"

CONFIGS_DIR = "configs"
PROMPTS_DIR = "prompts"
OUT_DIR = "results"

MODES = ["baseline", "draft_sd", "pld"]

PROMPT_CATEGORY = "long_context_repetitive"
OUTPUT_LEN = 128
CONCURRENCY = 1
NUM_PROMPTS = 1

RUN_TAG = None  # set in main() — Date/time not resolvable at import time


def load_config(mode):
    path = os.path.join(CONFIGS_DIR, f"{mode}.yaml")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_benchmark_command(mode, config, prompt_file, out_json):
    port = config["server_args"]["port"]
    model = config["server_args"]["model"]

    return [
        sys.executable,
        BENCHMARK_SERVING_PATH,
        "--backend", "openai-chat",
        "--base-url", f"http://localhost:{port}",
        "--endpoint", "/v1/chat/completions",
        "--model", model,
        "--dataset-name", "custom",
        "--dataset-path", prompt_file,
        "--custom-skip-chat-template",
        "--num-prompts", str(NUM_PROMPTS),
        "--max-concurrency", str(CONCURRENCY),
        "--custom-output-len", str(OUTPUT_LEN),
        "--save-result",
        "--result-filename", out_json,
    ]


def run_mode(mode):
    config = load_config(mode)
    prompt_file = os.path.join(PROMPTS_DIR, f"{PROMPT_CATEGORY}.jsonl")
    out_json = os.path.join(
        OUT_DIR, f"{mode}_{PROMPT_CATEGORY}_c{CONCURRENCY}_{RUN_TAG}.json"
    )
    os.makedirs(OUT_DIR, exist_ok=True)

    cmd = build_benchmark_command(mode, config, prompt_file, out_json)
    print(f"[{mode}] endpoint=http://localhost:{config['server_args']['port']}")
    print(f"[{mode}] command: {' '.join(cmd)}")
    return cmd, out_json


def main():
    global RUN_TAG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=MODES,
        help="Run a single mode instead of all three (baseline/draft_sd/pld).",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually run benchmark_serving.py against a live server. "
             "Omit this flag to only print the command that would run, "
             "without contacting any server.",
    )
    args = parser.parse_args()

    RUN_TAG = datetime.now().strftime("%Y%m%d_%H%M%S")
    modes = [args.mode] if args.mode else MODES

    for mode in modes:
        cmd, out_json = run_mode(mode)
        if not args.execute:
            print(f"[{mode}] dry-run: not executed. Would write -> {out_json}\n")
        else:
            subprocess.run(cmd, check=True)
            print(f"[{mode}] saved -> {out_json}\n")


if __name__ == "__main__":
    main()
