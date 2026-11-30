# [Startup_Demo](../../../)/[Others](../../)/[IoT-Robotics](../)/[MultiStream_NPU_Benchmark](./)

# Offline Multi-Stream NPU Benchmark

Prepare frames from multiple video files and benchmark a cached QNN context
with the official QAIRT `qnn-net-run` executable.

This is an **offline** benchmark. Each video is treated as a logical stream and
frames are interleaved round-robin before inference. It does not measure live,
concurrent video decoding or end-to-end camera latency.

`offline_process_fps` uses the `qnn-net-run` process wall time and includes
context loading, input loading, and runner overhead. Use the retained QNN client
profile for lower-level timing; do not interpret this metric as pure NPU FPS.

## Table of Contents

- [1. Overview](#1-overview)
  - [Architecture](#architecture)
- [2. Features](#2-features)
- [3. Requirements](#3-requirements)
  - [3.1 Platform](#31-platform)
  - [3.2 Model](#32-model)
  - [3.3 Tools and SDK](#33-tools-and-sdk)
- [4. Setup Instructions](#4-setup-instructions)
  - [4.1 Git Configuration](#41-git-configuration)
  - [4.2 Clone the Repository](#42-clone-the-repository)
  - [4.3 Install Python Dependencies](#43-install-python-dependencies)
  - [4.4 Place the Model Context and Metadata](#44-place-the-model-context-and-metadata)
  - [4.5 Configure QAIRT](#45-configure-qairt)
  - [4.6 Verify the Environment](#46-verify-the-environment)
- [5. Running the Benchmark](#5-running-the-benchmark)
- [6. Outputs and Timing](#6-outputs-and-timing)
- [7. Sample App Reference Images](#7-sample-app-reference-images)
- [8. Bounded Device Smoke Test](#8-bounded-device-smoke-test)
- [References](#references)

# 1. Overview

The benchmark decodes a bounded number of frames from each video, preprocesses
them into the model's native tensor format, and invokes `qnn-net-run` once with
a cached QNN context. Multiple videos are logical streams: the launcher reads
one frame from each active source in round-robin order and packs frames into the
context's fixed batch size.

The launcher reports metrics only. It does not decode model outputs, draw
detections, or generate annotated media.

## Architecture

```mermaid
flowchart LR
    V1[Video 1] --> RR[Round-robin frame staging]
    V2[Video 2] --> RR
    VN[Video N] --> RR
    RR --> PP[Letterbox, BGR to RGB, native conversion]
    PP --> RAW[Native raw batches and input list]
    RAW --> QNR[Official qnn-net-run]
    CTX[Cached QNN context] --> QNR
    QNR --> OUT[Metrics, logs, and QNN client profile]
```

# 2. Features

- **Official QNN runner** — inference is performed only by QAIRT's
  `qnn-net-run`; the project contains no custom QNN C/C++ wrapper.
- **Deterministic logical streams** — independent videos are interleaved
  round-robin, including duplicate paths treated as distinct streams.
- **Native model input** — centered letterboxing, BGR-to-RGB conversion, and
  affine quantization use the matching AI Hub metadata.
- **Fixed-batch support** — only the final incomplete batch is padded, and
  padded entries are excluded from processed-frame metrics.
- **Bounded storage** — `--frames-per-stream` and a free-space guard limit raw
  tensor staging.
- **Reproducible reports** — metrics, standard output, standard error, and the
  QNN client profile are copied into a persistent output directory.
- **Safe cleanup** — the launcher removes only its generated
  `offline-multistream-*` directory unless `--keep-artifacts` is selected.

# 3. Requirements

## 3.1 Platform

A Linux Qualcomm target with a supported Hexagon NPU, a compatible cached QNN
context, and sufficient temporary storage. Example targets include:

- RB3 Gen 2
- Rubik Pi 3
- AIBox QCS6490
- AIBox QCS8550

The context, HTP libraries, and DSP architecture must match the selected target.

## 3.2 Model

Use a cached QNN context binary and its matching Qualcomm AI Hub
`metadata.json`. The metadata must describe exactly one model file with exactly
one NHWC RGB input.

Supported native input types are `float32`, `uint8`, `int8`, `uint16`, `int16`,
and `int32`. Integer inputs require a positive affine quantization scale; both
the scale and zero point are used when writing native tensor batches.

Keep the context and metadata from the same AI Hub export. A context compiled
for another SoC or unrelated metadata is not a valid combination.

## 3.3 Tools and SDK

- Python 3.10 or newer
- `numpy` and `opencv-python`
- Qualcomm AI Runtime SDK (QAIRT)
- `qnn-net-run`
- An HTP backend such as `libQnnHtp.so`
- One or more readable video files

# 4. Setup Instructions

Complete these setup steps on the host or target where the benchmark will run.

## 4.1 Git Configuration

Configure Git before cloning or contributing changes. See
[Setup Git](../../../Hardware/Tools.md#git-setup).

## 4.2 Clone the Repository

```bash
git clone -n --depth=1 --filter=tree:0 \
  https://github.com/Qualcomm-InnovationLab/Startup-Demos.git
cd Startup-Demos
git sparse-checkout set --no-cone \
  /Others/IoT-Robotics/MultiStream_NPU_Benchmark/
git checkout
```

## 4.3 Install Python Dependencies

```bash
python3 -m pip install numpy opencv-python
```

## 4.4 Place the Model Context and Metadata

Place the matching context and metadata together under a model directory:

```text
MultiStream_NPU_Benchmark/
└── models/
    └── yolox-qnn_dlc-w8a8/
        ├── yolox.dlc
        └── metadata.json
```

See the [AI Hub model-selection reference](#ai-hub-model-selection) for an
example of selecting and downloading a target-specific model export.

## 4.5 Configure QAIRT

Use the host backend/stub libraries and DSP skeleton from the same QAIRT build.
Configure the target's `LD_LIBRARY_PATH` and `ADSP_LIBRARY_PATH` according to
the installed QAIRT package. A mixed installation can fail during device
creation before the context is loaded.

Example layout:

```bash
export QAIRT_ROOT=/opt/qcom/qairt-sdk
export LD_LIBRARY_PATH="$QAIRT_ROOT/lib/aarch64-oe-linux-gcc11.2:$LD_LIBRARY_PATH"
export ADSP_LIBRARY_PATH="$QAIRT_ROOT/lib/hexagon-v73/unsigned"
```

Adjust the host toolchain and Hexagon architecture directories for the target.

## 4.6 Verify the Environment

```bash
python3 -c "import cv2, numpy; print(cv2.__version__, numpy.__version__)"
"$QAIRT_ROOT/bin/aarch64-oe-linux-gcc11.2/qnn-net-run" --version
test -f models/yolox-qnn_dlc-w8a8/yolox.dlc
test -f models/yolox-qnn_dlc-w8a8/metadata.json
```

# 5. Running the Benchmark

Run two videos as two logical streams:

```bash
python3 run_streams.py \
  --source videos/camera-a.mp4 \
  --source videos/camera-b.mp4 \
  --ctx-bin models/yolox-qnn_dlc-w8a8/yolox.dlc \
  --metadata models/yolox-qnn_dlc-w8a8/metadata.json \
  --backend "$QAIRT_ROOT/lib/aarch64-oe-linux-gcc11.2/libQnnHtp.so" \
  --qnn-net-run "$QAIRT_ROOT/bin/aarch64-oe-linux-gcc11.2/qnn-net-run" \
  --frames-per-stream 100 \
  --output-dir benchmark-output
```

When `--qnn-net-run` is omitted, the launcher checks `PATH`, then accepts one
unambiguous candidate under `QAIRT_ROOT/bin/*/`.

### Key flags

| Option | Required/default | Purpose |
|---|---|---|
| `--source VIDEO` | required, repeatable | Add one video as a logical stream. |
| `--ctx-bin FILE` | required | Cached QNN context binary. |
| `--metadata FILE` | required | Matching AI Hub metadata. |
| `--backend FILE` | required | QNN backend shared library. |
| `--qnn-net-run FILE` | discovered | Explicit official runner executable. |
| `--frames-per-stream N` | `100` | Maximum decoded frames per source. |
| `--output-dir DIR` | `benchmark-output` | Persistent reports and QNN profile. |
| `--work-dir DIR` | system temporary directory | Parent for one unique run directory. |
| `--metrics-json FILE` | `<output-dir>/metrics.json` | Alternate metrics destination. |
| `--keep-artifacts` | off | Retain native inputs and temporary runner files. |

# 6. Outputs and Timing

The output directory contains:

- `metrics.json` unless `--metrics-json` selects another path
- `qnn-net-run.stdout.log` and `qnn-net-run.stderr.log`
- `qnn-output/`, including the QNN client profiling artifact emitted by the
  installed runner

Metrics include real and padded frame counts, executions, batch size,
per-stream counts, preprocessing time, runner wall time, aggregate offline
process FPS, and effective per-stream FPS.

`offline_process_fps` is `real_frames / runner_wall_seconds`. It includes
context loading, input loading, and runner overhead and is not a device-only
latency or pure NPU throughput measurement.

By default, native `.raw` inputs and the run-specific temporary directory are
removed after reports are copied. `--keep-artifacts` prints and retains the
exact generated directory for diagnostics. Existing output and work directories
are never recursively removed.

# 7. Sample App Reference Images

The three original project images are retained for model-selection and visual
reference. The dashboard and annotated grid illustrate the earlier interactive
sample; the current offline benchmark produces metrics and profiles only.

### AI Hub model selection

![Qualcomm AI Hub model selection](./assets/download_yolox.png)

### Dashboard sample

![Multi-stream dashboard sample](./assets/app_sample.png)

### Multi-stream display sample

![Annotated multi-stream display sample](./assets/run_streams_display.png)

# 8. Bounded Device Smoke Test

Before a device run, confirm the architecture, free space under `/tmp`,
Python/OpenCV/NumPy versions, runner path, backend path, matching context and
metadata, and readable videos. Use a unique directory under `/tmp`, then run a
small two-source workload:

```bash
python3 run_streams.py \
  --source /data/video-a.mp4 \
  --source /data/video-b.mp4 \
  --ctx-bin /data/models/yolox.dlc \
  --metadata /data/models/metadata.json \
  --backend "$QAIRT_ROOT/lib/aarch64-oe-linux-gcc11.2/libQnnHtp.so" \
  --qnn-net-run "$QAIRT_ROOT/bin/aarch64-oe-linux-gcc11.2/qnn-net-run" \
  --frames-per-stream 10 \
  --work-dir /tmp \
  --output-dir /tmp/offline-multistream-report \
  --keep-artifacts
```

For two sources containing at least ten frames each, verify:

- `real_frames == 20`
- `executions == ceil(real_frames / batch_size)`
- `padded_frames == executions * batch_size - real_frames`
- Runner standard-output and standard-error logs exist
- The QNN client profile exists
- `timing_scope` identifies process wall time

Resolve the retained run directory and confirm it begins with
`/tmp/offline-multistream-` before removing only that directory.

# References

- [Qualcomm AI Hub](https://aihub.qualcomm.com/)
- [Qualcomm AI Hub Models](https://github.com/quic/ai-hub-models)
- [Qualcomm AI Runtime SDK](https://qpm.qualcomm.com/#/main/tools/details/Qualcomm_AI_Runtime_SDK)
