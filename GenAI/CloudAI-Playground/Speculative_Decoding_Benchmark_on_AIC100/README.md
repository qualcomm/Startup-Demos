# [Startup_Demo](../../../)/[GenAI](../../)/[Cloud AI Playground](../)/[Speculative Decoding Benchmark on AIC100](./)
# Speculative Decoding Benchmark on AIC100

This README is self-contained — everything needed to get the sample,
understand it, run it, validate it, and benchmark it is on this page.

## 📘Table of Contents
- [🧭Overview](#1overview)
- [✨Features](#2features)
- [🐳Hardware / Software Requirements](#3hardware--software-requirements)
- [⚙️Environment Setup](#4️environment-setup)
- [⚡Quick Validation](#5quick-validation)
- [🔄Complete Workflow](#6complete-workflow)
- [📦Benchmark Outputs](#7benchmark-outputs)
- [📂Repository Structure](#8repository-structure)
- [🛠️Troubleshooting](#9️troubleshooting)
- [🔧Customization](#10customization)
- [✅Summary](#11summary)

---
## 1.🧭Overview

This sample benchmarks the performance impact of **Speculative Decoding**
on Qualcomm Cloud AI 100 (AIC100), comparing three decoding modes for the
same target LLM (`meta-llama/Llama-3.1-8B-Instruct`):

- **Baseline** — standard autoregressive decoding, no speculation.
- **Draft-model Speculative Decoding (SpD)** — a smaller draft model
  (`meta-llama/Llama-3.2-1B-Instruct`) proposes candidate tokens that the
  target model verifies.
- **Prompt Lookup Decoding (PLD)** — candidate tokens come from n-gram
  matches within the input prompt itself, requiring no separate draft
  model.

All three are officially supported vLLM/QAIC features
(`--speculative-config`), configured through standard vLLM server flags
— not experimental or patched code. Baseline, Draft SD, and PLD have all
been functionally validated end-to-end on real AIC100 Ultra hardware.

```mermaid
flowchart LR
    Client["run_benchmark.py (inside the container)"]

    subgraph Servers["vLLM Endpoints (run one at a time)"]
        S1[":8000\nBaseline"]
        S2[":8001\nDraft-model SD"]
        S3[":8002\nPrompt Lookup"]
    end

    D1["QAIC accel1 (device-group 1)"]

    Client -->|benchmark_serving.py| S1
    Client -->|benchmark_serving.py| S2
    Client -->|benchmark_serving.py| S3

    S1 --> D1
    S2 --> D1
    S3 --> D1

    D1 -->|Tokens + usage.ttft_in_ms| S1
    D1 -->|Tokens + usage.ttft_in_ms| S2
    D1 -->|Tokens + usage.ttft_in_ms| S3
```

All three modes share the same QAIC device (`device-group: 1`) and run
sequentially — one server at a time. Running each mode on its own,
separate device at the same time is a possible future extension, but is
not what this sample runs today.

---
## 2.✨Features

This sample benchmarks three officially supported vLLM/QAIC decoding
modes for the same target LLM (`meta-llama/Llama-3.1-8B-Instruct`), all
validated end-to-end on real AIC100 Ultra hardware:

- **Baseline decoding benchmark** — standard autoregressive decoding, no
  speculation; the comparison point for the other two modes.
- **Draft-model speculative decoding benchmark** — a smaller draft model
  proposes candidate tokens that the target model verifies.
- **Prompt Lookup Decoding (PLD) benchmark** — candidate tokens come
  from n-gram matches within the input prompt itself, no separate draft
  model needed.
- **Automated benchmark workflow** — `run_benchmark.py` drives the SDK's
  `benchmark_serving.py` against a running server and saves raw results
  to `results/`.
- **TTFT / throughput analysis** — `analyze_results.py` turns the raw
  results into a comparison table/CSV and, if `matplotlib` is available,
  a TTFT bar chart.
- **End-to-end validation on AIC100** — every mode is launched, verified,
  and benchmarked with the same repeatable steps (see
  [Chapter 6](#6complete-workflow)).

![Speculative Decoding Benchmark on AIC100 — architecture and workflow](images/spd_architecture.svg)

**How to read this diagram:**

- **Left — what you see.** Your terminal is a shell opened with
  `docker exec` into the `spd-bench` container. It shows the two
  benchmark commands (`run_benchmark.py`, then `analyze_results.py`)
  and the comparison of the three modes you get back. The bar chart
  uses the example numbers from
  [Chapter 7 — Result Analysis Example](#result-analysis-example).
- **Right — what happens on the AIC100 host.** Follow the arrows:
  1. `run_benchmark.py --mode {mode}` sends chat requests
     (`POST /v1/chat/completions`) to the vLLM server and records the
     generated tokens and their timing.
  2. The vLLM server runs `Llama-3.1-8B-Instruct` on the AIC100 Ultra
     card.
  3. Each run saves one JSON file per mode in `results/`.
  4. `analyze_results.py` reads those files, prints the comparison
     table in your terminal, and saves it as `comparison.csv` (plus a
     TTFT chart if `matplotlib` is installed).
- **Three colored tags, one server.** Baseline (`:8000`), Draft SD
  (`:8001`), and PLD (`:8002`) are three ways to start the *same*
  server. You start only one at a time, and all three use the same
  AIC100 card. That keeps the comparison fair: the only thing that
  changes between runs is the decoding mode. The full per-mode loop is
  in [Chapter 6](#6complete-workflow).
- **Kept simple on purpose.** Details such as server flags and config
  fields are left out of the picture. They are covered in the mode
  sections below and in [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode).

Each mode is described in detail below.

### 🧱Baseline Mode

Standard autoregressive decoding — no speculative decoding — used as
the comparison point for the other two modes. No `--speculative-config`
flag is passed for this mode; the server runs the target model
(`meta-llama/Llama-3.1-8B-Instruct`) directly. The other two modes
layer their own `--speculative-config` on top of this same set of
server flags.

| Setting | Value |
|---|---|
| Config file | `configs/baseline.yaml` (port/model reference for `run_benchmark.py`) |
| Port | 8000 |
| `max-model-len` | 4096 |
| `max-num-seqs` | 16 |
| `quantization` | mxfp6 |

**Actual startup command:** kept in one place to avoid repeating it
across sections — see [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode).

### 🌱Draft Model Speculative Decoding Mode

A smaller draft model (`meta-llama/Llama-3.2-1B-Instruct`) proposes
candidate tokens, which the target model verifies in a single forward
pass using vLLM's `typical_acceptance_sampler`. Verification runs
inside the same server process as the target model — no separate
service to manage.

| Setting | Value |
|---|---|
| Config file | `configs/draft_sd.yaml` (port/model reference for `run_benchmark.py`) |
| Port | 8001 |
| Draft model | `meta-llama/Llama-3.2-1B-Instruct` |
| `num_speculative_tokens` | 3 |
| `acceptance_method` | `typical_acceptance_sampler` |

All other server flags (`max-model-len`, `block-size`, `quantization`,
etc.) are identical to [Baseline Mode above](#baseline-mode) — only the
added `--speculative-config` differs.

**Actual startup command:** see [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode).

### 🔍Prompt Lookup Decoding (PLD) Mode

Candidate tokens come from n-gram matches within the input prompt itself
— no separate draft model needed. This mode works best on repetitive or
echo-like text (e.g. summarization, editing).

| Setting | Value |
|---|---|
| Config file | `configs/pld.yaml` (port/model reference for `run_benchmark.py`) |
| Port | 8002 |
| `method` | `ngram` |
| `num_speculative_tokens` | 3 |
| `prompt_lookup_max` / `prompt_lookup_min` | 4 / 1 |

All other server flags are identical to [Baseline Mode above](#baseline-mode)
— only the `--speculative-config` payload differs, and PLD additionally
requires the `TORCH_COMPILE_DISABLE=1` environment variable explained
below.

**Actual startup command:** see [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode).

#### Why `TORCH_COMPILE_DISABLE=1` is required

PLD's token-acceptance step (vLLM's rejection sampler) compiles part of
its code with Torch Inductor the first time it runs, which needs a
working C++ compiler on the machine. The standard Cloud AI SDK container
does not ship a C++ compiler, so without this variable, PLD's **first**
real inference request fails with an error like:

```
torch._inductor.exc.InductorError: InvalidCxxCompiler: No working C++
compiler found in torch._inductor.config.cpp.cxx: (None, 'g++')
```

`TORCH_COMPILE_DISABLE=1` is a PyTorch environment variable that turns
off this compilation step and runs the same code in plain (eager) mode
instead — no compiler needed, no behavior change.

**When you need it:** every time you launch the PLD server (port 8002)
on the standard container image. You do **not** need it for Baseline or
Draft SD — they never hit this code path.

---
## 3.🐳Hardware / Software Requirements

### Hardware

| Component | Value |
|---|---|
| Accelerator | Qualcomm Cloud AI 100 Ultra (AIC100 Ultra) |
| Device | `device-group: 1` (single shared QAIC device, one server at a time) |

### Software

- Ubuntu Linux host
- Python 3 and `git` on the host
- Docker
- Qualcomm Cloud AI SDK (Platform & Apps), version supporting
  `--speculative-config`
- vLLM (OpenAI-compatible serving, bundled in the Cloud AI SDK container
  under a pre-built virtual environment at `/opt/vllm-env`)
- Hugging Face account/token with access to the target and draft models
- `pandas`, `matplotlib`, `pyyaml` — needed by `run_benchmark.py` /
  `analyze_results.py` (installed via `requirements.txt`, see
  [Chapter 4](#4️environment-setup)). Without `matplotlib`,
  `analyze_results.py` still writes `results/comparison.csv` and skips
  the chart with a warning.

### Validated Environment

| Component | Version |
|---|---|
| Hardware | AIC100 Ultra |
| Cloud AI Container | `ghcr.io/quic/cloud_ai_inference_ubuntu22:1.21.6.0` |
| vLLM | 0.10.1.2 |

---
## 4.⚙️Environment Setup

### Step 0 — Get the Sample

**Where:** Host machine, in a terminal outside any container.

```bash
git clone -n --depth=1 --filter=tree:0 https://github.com/qualcomm/Startup-Demos.git
cd Startup-Demos
git sparse-checkout set --no-cone /GenAI/CloudAI-Playground/Speculative_Decoding_Benchmark_on_AIC100/
git checkout
cd GenAI/CloudAI-Playground/Speculative_Decoding_Benchmark_on_AIC100
```

Every command in the rest of this README assumes your current directory
is this sample folder (`Speculative_Decoding_Benchmark_on_AIC100`)
unless a step says otherwise.

### Step 1 — Verify the QAIC device

**Where:** Host machine.

```bash
sudo /opt/qti-aic/tools/qaic-util -t 1
```

### Step 2 — Pull and launch the container

**Where:** Host machine, from the sample directory (so `$(pwd)` below
points at it).

```bash
docker pull ghcr.io/quic/cloud_ai_inference_ubuntu22:1.21.6.0

docker run -dit --name spd-bench --device=/dev/accel/accel1 \
  -p 8000:8000 -p 8001:8001 -p 8002:8002 \
  -v "$(pwd):/workspace/spd-bench" \
  ghcr.io/quic/cloud_ai_inference_ubuntu22:1.21.6.0

docker exec -it spd-bench bash
```

The `-v` mount makes this sample directory visible inside the container
at `/workspace/spd-bench` — that's how the container-side scripts
(`run_benchmark.py`, `analyze_results.py`) get access to `configs/`,
`prompts/`, and write to `results/`. One container is reused for all
three modes; you don't need to relaunch it between them.

### Step 3 — Enter the sample directory and activate the vLLM environment

**Where:** Inside the container (the shell opened by `docker exec` above).

```bash
cd /workspace/spd-bench
source /opt/vllm-env/bin/activate
```

### Step 4 — Install Python dependencies

**Where:** Inside the container, from `/workspace/spd-bench`, with the
vLLM environment activated.

```bash
pip install -r requirements.txt
```

This installs `pandas`, `matplotlib`, and `pyyaml` into the same
environment vLLM runs in — required for `run_benchmark.py` and
`analyze_results.py`.

### Step 5 — Log in to Hugging Face

**Where:** Inside the container.

```bash
huggingface-cli login
```

If you haven't already, request access to
[meta-llama/Llama-3.1-8B-Instruct](https://huggingface.co/meta-llama/Llama-3.1-8B-Instruct)
and
[meta-llama/Llama-3.2-1B-Instruct](https://huggingface.co/meta-llama/Llama-3.2-1B-Instruct)
before continuing — both are gated models.

### Step 6 — Create the logs and results directories

**Where:** Inside the container, from `/workspace/spd-bench`.

```bash
mkdir -p logs results
```

The server launch commands in [Chapter 6](#6complete-workflow) redirect
their output into `logs/`; `run_benchmark.py` creates `results/` itself
if it's missing, but creating both now avoids a "No such file or
directory" error the first time you launch a server.

---
## 5.⚡Quick Validation

**Goal:** confirm the sample works before running the full three-mode
benchmark. Uses Baseline only, since it needs no extra setup.

Follow [Chapter 6](#6complete-workflow) for the **Baseline** mode only
(port 8000): run Chapter 6 Steps 1–3, skip the benchmark and analysis
(Steps 4–5), then stop the server with Step 6:

1. **Start the server** — [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode), Baseline
   command.
2. **Wait for readiness** — [Chapter 6 Step 2](#step-2--verify-server-readiness).
3. **Send a validation request** — [Chapter 6 Step 3](#step-3--send-a-curl-validation-request);
   expect a non-empty `choices[0].message.content` and a `usage` block
   containing `ttft_in_ms` (full example in
   [Chapter 7 — Expected Output Example](#expected-output-example)).
4. **Stop the server** — [Chapter 6 Step 6](#step-6--stop-the-server).

If all four steps succeed, the environment is working. Continue with
[Chapter 6](#6complete-workflow) and run the full Steps 1–6 loop for each
mode — starting again with Baseline, then Draft SD, then PLD.

### Validation Checklist

Use this checklist while running [Chapter 6](#6complete-workflow) for each
mode:

- [ ] Container started (`docker run` / `docker exec` succeeded)
- [ ] Model downloaded (server log shows the model finished loading)
- [ ] Server ready (`curl http://localhost:PORT/v1/models` returns the model ID)
- [ ] curl request succeeded (Step 3 returns a non-empty `choices[0].message.content`)
- [ ] Benchmark completed (`run_benchmark.py --execute` exits without error)
- [ ] Results generated (a new JSON file appears in `results/`, and `analyze_results.py` prints its row)

---
## 6.🔄Complete Workflow

All three modes share one QAIC device, so only one server runs at a
time. Repeat this loop once per mode (Baseline, then Draft SD, then
PLD). Assumes [Chapter 4](#4️environment-setup) is already done.

### Step 1 — Start the server for this mode

**Where:** Inside the container, from `/workspace/spd-bench`, vLLM
environment activated, `logs/`/`results/` created
([Chapter 4 Step 6](#step-6--create-the-logs-and-results-directories)).

**Purpose:** Launch the vLLM OpenAI-compatible endpoint for the mode
you're testing.

**Expected result:** The command returns immediately (it launches in
the background) and prints a PID; `logs/{mode}_server.log` fills with
model-loading progress.

Baseline (port 8000):

```bash
/opt/vllm-env/bin/python3 -m vllm.entrypoints.openai.api_server \
  --host 0.0.0.0 --port 8000 --device-group 1 \
  --model meta-llama/Llama-3.1-8B-Instruct \
  --max-model-len 4096 --block-size 16 --quantization mxfp6 \
  --kv-cache-dtype auto --disable-sliding-window --max-num-seqs 16 \
  > logs/baseline_server.log 2>&1 &
echo $! > logs/baseline.pid
```

Draft SD (port 8001):

```bash
/opt/vllm-env/bin/python3 -m vllm.entrypoints.openai.api_server \
  --host 0.0.0.0 --port 8001 --device-group 1 \
  --model meta-llama/Llama-3.1-8B-Instruct \
  --max-model-len 4096 --block-size 16 --quantization mxfp6 \
  --kv-cache-dtype auto --disable-sliding-window --max-num-seqs 16 \
  --speculative-config '{"model": "meta-llama/Llama-3.2-1B-Instruct", "num_speculative_tokens": 3, "acceptance_method": "typical_acceptance_sampler"}' \
  > logs/draft_sd_server.log 2>&1 &
echo $! > logs/draft_sd.pid
```

PLD (port 8002 — note the required environment variable,
[Chapter 2 — Prompt Lookup Decoding (PLD) Mode](#prompt-lookup-decoding-pld-mode)):

```bash
TORCH_COMPILE_DISABLE=1 /opt/vllm-env/bin/python3 -m vllm.entrypoints.openai.api_server \
  --host 0.0.0.0 --port 8002 --device-group 1 \
  --model meta-llama/Llama-3.1-8B-Instruct \
  --max-model-len 4096 --block-size 16 --quantization mxfp6 \
  --kv-cache-dtype auto --disable-sliding-window --max-num-seqs 16 \
  --speculative-config '{"method": "ngram", "num_speculative_tokens": 3, "prompt_lookup_max": 4, "prompt_lookup_min": 1}' \
  > logs/pld_server.log 2>&1 &
echo $! > logs/pld.pid
```

### Step 2 — Verify server readiness

**Where:** Same shell as Step 1 — the server now runs in the
background, so this shell is free.

**Purpose:** Confirm the server finished loading before sending traffic.

**Expected result:** JSON containing the model ID for this mode. If it
never returns successfully, check `logs/{mode}_server.log` for the
actual startup error.

```bash
curl -s http://localhost:PORT/v1/models
```

(Use `8000` / `8001` / `8002` for the mode you started.)

### Step 3 — Send a curl validation request

**Where:** Same shell.

**Purpose:** Confirm the endpoint answers real inference requests.

**Expected result:** A JSON response with a non-empty
`choices[0].message.content` (full example in
[Chapter 7 — Expected Output Example](#expected-output-example)).

```bash
curl -s http://localhost:PORT/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "meta-llama/Llama-3.1-8B-Instruct",
    "messages": [{"role": "user", "content": "In one sentence, what is speculative decoding?"}],
    "max_tokens": 64
  }'
```

### Step 4 — Run the benchmark

**Where:** Same shell, from `/workspace/spd-bench`.

**Purpose:** Send `NUM_PROMPTS` prompts (default 1) from the prompt
dataset to the running server and save the raw result.

**Expected result:** A new JSON file appears under `results/` (see
[Chapter 7 — Benchmark Execution Example](#benchmark-execution-example)).

```bash
python3 run_benchmark.py --execute --mode baseline   # or draft_sd / pld
```

### Step 5 — Analyze results

**Where:** Same shell.

**Purpose:** Summarize whatever result files exist so far into a
comparison table.

**Expected result:** `results/comparison.csv` is written (see
[Chapter 7 — Result Analysis Example](#result-analysis-example)).

```bash
python3 analyze_results.py
```

### Step 6 — Stop the server

**Where:** Same shell.

**Purpose:** Free the port and the shared QAIC device before starting
the next mode.

```bash
kill "$(cat logs/baseline.pid)"    # or logs/draft_sd.pid / logs/pld.pid
```

If the PID file is missing, find and stop it manually:

```bash
pkill -f "api_server.*port PORT"
```

Repeat Steps 1–6 for the next mode. Once all three modes have been run,
`results/` has one JSON file per mode, and `analyze_results.py` will
additionally render `results/ttft_comparison.png` (if `matplotlib` is
installed).

---
## 7.📦Benchmark Outputs

### Benchmark Execution Example

**Where:** Inside the container, from `/workspace/spd-bench`.

Without `--execute`, `run_benchmark.py` only prints the command it would
run, without contacting any server:

```bash
$ python3 run_benchmark.py --mode baseline
[baseline] endpoint=http://localhost:8000
[baseline] command: /opt/vllm-env/bin/python3 /opt/qti-aic/integrations/vllm/benchmarks/benchmark_serving.py --backend openai-chat --base-url http://localhost:8000 --endpoint /v1/chat/completions --model meta-llama/Llama-3.1-8B-Instruct --dataset-name custom --dataset-path prompts/long_context_repetitive.jsonl --custom-skip-chat-template --num-prompts 1 --max-concurrency 1 --custom-output-len 128 --save-result --result-filename results/baseline_long_context_repetitive_c1_20260902_071353.json
[baseline] dry-run: not executed. Would write -> results/baseline_long_context_repetitive_c1_20260902_071353.json
```

With `--execute`, it runs that exact command against the live server —
`benchmark_serving.py` prints its own progress while it runs — and saves
the JSON output:

```bash
$ python3 run_benchmark.py --execute --mode baseline
[baseline] endpoint=http://localhost:8000
[baseline] command: /opt/vllm-env/bin/python3 /opt/qti-aic/integrations/vllm/benchmarks/benchmark_serving.py ...
... (benchmark_serving.py's own request/progress output) ...
[baseline] saved -> results/baseline_long_context_repetitive_c1_20260902_071353.json
```

The prompt count, output length, and concurrency for this run are fixed
inside `run_benchmark.py` (`NUM_PROMPTS = 1`, `OUTPUT_LEN = 128`,
`CONCURRENCY = 1`) — edit those constants near the top of the file if
you want a larger run.

### Result Analysis Example

**Where:** Inside the container, from `/workspace/spd-bench`.

```bash
python3 analyze_results.py
```

| Mode | TTFT mean (ms) ↓ | TTFT p99 (ms) ↓ | TPOT mean (ms) ↓ | Throughput (tok/s) ↑ | Request throughput (req/s) ↑ |
|---|---|---|---|---|---|
| baseline | 5638.24 | 5638.24 | 93.63 | 3.67 | 0.118 |
| draft_sd | 8965.22 | 8965.22 | 117.76 | 2.48 | 0.080 |
| pld | 5672.99 | 5672.99 | 83.29 | 3.79 | 0.122 |

↓ lower is better, ↑ higher is better. The source result file for each
row is recorded in `results/comparison.csv`.

#### Modes

TTFT = Time To First Token — the time from sending the request to
receiving the first output token. TPOT = Time Per Output Token — the
average time between each subsequent token.

- `baseline` — standard autoregressive decoding, no speculation.
- `draft_sd` — speculative decoding using a separate draft model.
- `pld` — Prompt Lookup Decoding.

#### Compared with baseline

| Mode | TTFT Δ (lower is better) | TPOT Δ (lower is better) | Throughput Δ (higher is better) |
|---|---|---|---|
| baseline | – (reference) | – (reference) | – (reference) |
| draft_sd | +59.0% | +25.8% | -32.4% |
| pld | +0.6% | -11.0% | +3.3% |

*Derived from the example output above.*

#### How to interpret this example

- In this single-request example, `draft_sd`'s TTFT is about 59% higher
  than `baseline`'s (8965.22 ms vs. 5638.24 ms) and its throughput is
  about 32% lower (2.48 vs. 3.67 tok/s); `pld`'s TTFT and throughput are
  both close to `baseline`'s (+0.6% and +3.3%).
- `ttft_p99_ms` equals `ttft_mean_ms` for every mode here because each
  run sends a single prompt — with more prompts, p99 would reflect a
  real distribution.
- These numbers come from a single request per mode and are a functional
  demonstration, not a statistically representative performance
  measurement — increase `NUM_PROMPTS` in `run_benchmark.py` for a
  workload-representative comparison.

<details>
<summary>Raw terminal output</summary>

```bash
$ python3 analyze_results.py
    mode                                     source_file  ttft_mean_ms  ttft_p99_ms  tpot_mean_ms  throughput_tok_s  request_throughput_req_s
baseline  results/baseline_long_context_repetitive_c1_...       5638.24      5638.24         93.63              3.67                     0.118
draft_sd  results/draft_sd_long_context_repetitive_c1_...       8965.22      8965.22        117.76              2.48                     0.080
     pld  results/pld_long_context_repetitive_c1_...            5672.99      5672.99         83.29              3.79                     0.122

Saved comparison CSV -> results/comparison.csv
Saved TTFT comparison chart -> results/ttft_comparison.png
```

</details>

If `matplotlib` isn't installed, the last line of the raw output above
is replaced with a warning and the CSV is still written:

```
matplotlib not installed in this environment — skipping chart
generation (comparison.csv was still written). Install it into
the same venv vLLM runs in to enable the chart.
```

Files produced:

| File | Contents |
|---|---|
| `results/comparison.csv` | One row per mode with TTFT, TPOT, and throughput |
| `results/ttft_comparison.png` | Bar chart comparing mean TTFT across modes (requires `matplotlib`) |

### Expected Output Example

#### Example Request

**Where:** Inside the container (or the host — port 8000 is published
by `docker run`, so both work).

```bash
curl -s http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "meta-llama/Llama-3.1-8B-Instruct",
    "messages": [{"role": "user", "content": "In one sentence, what is speculative decoding?"}],
    "max_tokens": 64
  }'
```

#### Example Response

```json
{
  "id": "chatcmpl-62ac6d8e2c3446faa78a2e5353405e3c",
  "object": "chat.completion",
  "model": "meta-llama/Llama-3.1-8B-Instruct",
  "choices": [{
    "index": 0,
    "message": {
      "role": "assistant",
      "content": "Speculative decoding is a technique used in computer architecture and compiler design to predict the outcome of a sequence of instructions and prepare for possible execution paths, reducing the time and energy required for actual execution."
    },
    "finish_reason": "stop"
  }],
  "usage": {
    "prompt_tokens": 44,
    "completion_tokens": 40,
    "total_tokens": 84,
    "ttft_in_ms": 5653.906583786011,
    "e2e_inference_in_ms": 9787.451267242432,
    "queue_wait_time_in_ms": 0.3972053527832031
  }
}
```

> **Note:** The response text varies between runs, and the model may interpret
> "speculative decoding" as CPU speculative execution. The validation request in
> [Chapter 6 Step 3](#step-3--send-a-curl-validation-request) only checks that the
> endpoint returns non-empty content; it does not check answer accuracy.

---
## 8.📂Repository Structure

| Path | Purpose |
|---|---|
| `configs/baseline.yaml` | Baseline mode. `server_args.port` (8000) and `server_args.model` are read by `run_benchmark.py`; the other fields only mirror the server flags in [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode), for reference. Does **not** launch the server — see note below. |
| `configs/draft_sd.yaml` | Draft SD mode. `server_args.port` (8001) and `server_args.model` are read by `run_benchmark.py`; the other fields (including the draft-model settings) only mirror the server flags in [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode), for reference. Same note applies. |
| `configs/pld.yaml` | PLD mode. `server_args.port` (8002) and `server_args.model` are read by `run_benchmark.py`; the other fields (including the n-gram settings) only mirror the server flags in [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode), for reference. Same note applies. |
| `prompts/long_context_repetitive.jsonl` | A 5-prompt dataset; `run_benchmark.py` sends `NUM_PROMPTS` of them per run (default 1) — long, repetitive text, the workload PLD is designed for |
| `run_benchmark.py` | Sends benchmark requests to a running server (via the SDK's `benchmark_serving.py`) and saves raw JSON results to `results/` |
| `analyze_results.py` | Reads the JSON results and produces `results/comparison.csv` and (if `matplotlib` is installed) `results/ttft_comparison.png` |
| `results/` | Benchmark output — created automatically the first time you run `run_benchmark.py`; not shipped in the repo |
| `logs/` | Server logs and PID files (`{mode}_server.log`, `{mode}.pid`) written by the background server-launch commands in [Chapter 6](#6complete-workflow); created manually via `mkdir -p logs results` ([Chapter 4 Step 6](#step-6--create-the-logs-and-results-directories)), not by any Python script. Gitignored. |
| `requirements.txt` | Python packages needed by `run_benchmark.py` / `analyze_results.py`: `pandas`, `matplotlib`, `pyyaml` |
| `images/spd_architecture.svg` | Architecture and workflow diagram shown in [Chapter 2](#2features); also used as the `picture` in `project.yaml` |
| `project.yaml` | Sample metadata used by the repository's sample catalog; its fields follow the repository's project YAML schema |

**How the `configs/*.yaml` files are actually used:** `run_benchmark.py`
loads the file for the mode you pass with `--mode` and reads only two
fields from it — `server_args.port` and `server_args.model` — to build
the client command it sends to the already-running server. The files do
**not** launch the server itself; the flags shown in
[Chapter 2](#2features) (Baseline through PLD Mode) are what must match
the server you launch via the commands in
[Chapter 6](#6complete-workflow).

---
## 9.🛠️Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| `curl http://localhost:PORT/v1/models` connection refused or times out | Server still starting / downloading the model, or it crashed on startup | Wait and retry; if it never comes up, check `logs/{mode}_server.log` for the actual error |
| Server launch command exits immediately with `No such file or directory: 'logs/...'` | `logs/` wasn't created before launching the server | Run `mkdir -p logs results` ([Chapter 4 Step 6](#step-6--create-the-logs-and-results-directories)) first |
| `401 Unauthorized` during `huggingface-cli login` or model download | Invalid or expired Hugging Face token | Generate a new token with read access at huggingface.co/settings/tokens and log in again |
| `403 Forbidden` downloading `meta-llama/Llama-3.1-8B-Instruct` or `Llama-3.2-1B-Instruct` | Gated model access not yet granted to your Hugging Face account | Open the model page on Hugging Face and request access, then retry |
| `Address already in use` when launching the server | A server from a previous mode is still running on that port | Stop the previous server ([Chapter 6 Step 6](#step-6--stop-the-server)) before starting the next mode |
| `ModuleNotFoundError` running `benchmark_serving.py` from `run_benchmark.py` | `run_benchmark.py` was run without the vLLM environment activated | Run `source /opt/vllm-env/bin/activate` ([Chapter 4 Step 3](#step-3--enter-the-sample-directory-and-activate-the-vllm-environment)) before `python3 run_benchmark.py` |
| PLD crashes on its first real request with `InvalidCxxCompiler` (visible in `logs/pld_server.log`) | `TORCH_COMPILE_DISABLE=1` was not set before launching PLD | Launch PLD with `TORCH_COMPILE_DISABLE=1` as shown in [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode) (see [Chapter 2 — Prompt Lookup Decoding (PLD) Mode](#prompt-lookup-decoding-pld-mode) for why it's required) |
| `results/ttft_comparison.png` is never created | `matplotlib` isn't installed in the environment running `analyze_results.py` | Re-run `pip install -r requirements.txt` inside the activated vLLM environment ([Chapter 4 Step 4](#step-4--install-python-dependencies)) |
| `analyze_results.py` says "no result file found... skipping" for a mode | `run_benchmark.py --execute` hasn't been run yet for that mode | Complete [Chapter 6 Step 4](#step-4--run-the-benchmark) for that mode before analyzing |
| Container can't see `configs/`, `prompts/`, or `run_benchmark.py` | Missing or incorrect `-v` mount on `docker run` | Re-check the `-v "$(pwd):/workspace/spd-bench"` flag in [Chapter 4 Step 2](#step-2--pull-and-launch-the-container) — `$(pwd)` must be the sample directory when you run it |

---
## 10.🔧Customization

This section collects the places you can adjust without changing the
benchmark methodology, server flags, or validation steps described
elsewhere in this README.

**Benchmark load** (`run_benchmark.py`):

| Constant | Default | Effect |
|---|---|---|
| `NUM_PROMPTS` | 1 | Number of prompts sent per run |
| `OUTPUT_LEN` | 128 | Max generated tokens per request |
| `CONCURRENCY` | 1 | Concurrent requests |

These are fixed near the top of `run_benchmark.py` — edit them for a
larger, more workload-representative run (see
[Chapter 7 — Benchmark Execution Example](#benchmark-execution-example)
and [Chapter 7 — Result Analysis Example](#result-analysis-example)).

**Prompt dataset:** `prompts/long_context_repetitive.jsonl` — a
5-prompt dataset; each run sends `NUM_PROMPTS` of them (default 1); see
[Chapter 8](#8repository-structure).

**Server / mode configuration (`configs/*.yaml`):** `run_benchmark.py`
reads `server_args.port` and `server_args.model` from the config file
for the mode you pass with `--mode`; it does not launch the server
itself (see [Chapter 8](#8repository-structure) for the full
explanation).

**Draft SD settings:** draft model, `num_speculative_tokens`,
`acceptance_method` — see
[Chapter 2 — Draft Model Speculative Decoding Mode](#draft-model-speculative-decoding-mode).

**PLD settings:** `method`, `num_speculative_tokens`,
`prompt_lookup_max` / `prompt_lookup_min` — see
[Chapter 2 — Prompt Lookup Decoding (PLD) Mode](#prompt-lookup-decoding-pld-mode).

---
## 11.✅Summary

- The server is launched via
  `python -m vllm.entrypoints.openai.api_server` (see
  [Chapter 6 Step 1](#step-1--start-the-server-for-this-mode)) — this is the exact command used
  in the official hardware validation that produced the numbers in
  [Chapter 7 — Result Analysis Example](#result-analysis-example).
  `vllm serve` is a separate CLI subcommand that was never confirmed to
  work on this container/build and is not used anywhere in this sample.
- Speculative decoding (both Draft-model SpD and PLD) runs on AIC100
  Ultra via standard `--speculative-config` flags on that same server.
- PLD requires `TORCH_COMPILE_DISABLE=1` to run on the standard Cloud AI
  Container (1.21.6.0); Baseline and Draft SD don't need it.
- `configs/*.yaml` tell `run_benchmark.py` which port/model to target —
  they don't launch the server; you pass matching flags to the server
  command yourself.
- All three modes share one QAIC device and must be run one at a time —
  stop the current server before starting the next mode's.
- The benchmark numbers in this README come from a single request per
  mode — a functional demonstration, not a performance verdict. Edit
  `NUM_PROMPTS` in `run_benchmark.py` for a more representative
  comparison.
