#===----------------------------qnn_runner.py-----------------------------===//
# Part of the Startup-Demos Project, under the MIT License
# See https://github.com/qualcomm/Startup-Demos/blob/main/LICENSE.txt
# for license information.
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: MIT License
#===-----------------------------------------------------------------------===//

"""Invoke the official qnn-net-run executable and report offline metrics."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from offline_inputs import PreparedInputs


class RunnerError(RuntimeError):
    """Raised after qnn-net-run fails and its logs have been preserved."""


@dataclass(frozen=True)
class RunnerConfig:
    executable: Path
    backend: Path
    context_binary: Path
    input_list: Path
    qnn_output_dir: Path


@dataclass(frozen=True)
class RunnerResult:
    command: tuple[str, ...]
    returncode: int
    duration_seconds: float
    stdout_log: Path
    stderr_log: Path


def resolve_qnn_net_run(
    explicit: Path | None, environment: Mapping[str, str] | None = None
) -> Path:
    """Resolve qnn-net-run without selecting an ambiguous SDK platform."""

    if explicit is not None:
        candidate = Path(explicit).expanduser()
        if not candidate.is_file():
            raise FileNotFoundError(f"qnn-net-run is not a file: {candidate}")
        return candidate.resolve()

    from_path = shutil.which("qnn-net-run")
    if from_path:
        return Path(from_path).resolve()

    env = os.environ if environment is None else environment
    qairt_root = env.get("QAIRT_ROOT")
    if qairt_root:
        bin_dir = Path(qairt_root).expanduser() / "bin"
        candidates = sorted(
            path.resolve()
            for path in bin_dir.glob("*/qnn-net-run*")
            if path.is_file() and path.name in {"qnn-net-run", "qnn-net-run.exe"}
        )
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1:
            raise FileNotFoundError(
                "multiple qnn-net-run candidates under QAIRT_ROOT; pass --qnn-net-run"
            )

    raise FileNotFoundError(
        "qnn-net-run not found; pass --qnn-net-run or configure PATH/QAIRT_ROOT"
    )


def build_command(config: RunnerConfig) -> list[str]:
    """Build the stable qnn-net-run file-input command."""

    return [
        str(config.executable),
        "--backend",
        str(config.backend),
        "--retrieve_context",
        str(config.context_binary),
        "--input_list",
        str(config.input_list),
        "--output_dir",
        str(config.qnn_output_dir),
        "--use_native_input_files",
        "--profiling_level",
        "client",
        "--keep_num_outputs",
        "0",
    ]


def run_benchmark(config: RunnerConfig, report_dir: Path) -> RunnerResult:
    """Run qnn-net-run once, preserving stdout and stderr before returning."""

    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    config.qnn_output_dir.mkdir(parents=True, exist_ok=True)
    command = build_command(config)

    started = time.perf_counter()
    completed = subprocess.run(
        command,
        cwd=config.qnn_output_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    duration = time.perf_counter() - started

    stdout_log = report_dir / "qnn-net-run.stdout.log"
    stderr_log = report_dir / "qnn-net-run.stderr.log"
    stdout_log.write_text(completed.stdout or "", encoding="utf-8")
    stderr_log.write_text(completed.stderr or "", encoding="utf-8")
    if completed.returncode != 0:
        raise RunnerError(
            f"qnn-net-run failed with exit code {completed.returncode}; "
            f"see {stdout_log} and {stderr_log}"
        )

    return RunnerResult(
        command=tuple(command),
        returncode=completed.returncode,
        duration_seconds=duration,
        stdout_log=stdout_log,
        stderr_log=stderr_log,
    )


def build_metrics(prepared: PreparedInputs, result: RunnerResult) -> dict:
    """Build metrics whose timing scope is explicit and reproducible."""

    if prepared.preprocessing_seconds <= 0 or result.duration_seconds <= 0:
        raise ValueError("preprocessing and runner durations must be positive")
    return {
        "mode": "offline-multi-stream",
        "streams": len(prepared.frame_counts),
        "frame_counts": prepared.frame_counts,
        "real_frames": prepared.real_frames,
        "padded_frames": prepared.padded_frames,
        "batch_size": prepared.batch_size,
        "executions": prepared.executions,
        "preprocessing_seconds": prepared.preprocessing_seconds,
        "preprocessing_fps": prepared.real_frames / prepared.preprocessing_seconds,
        "runner_wall_seconds": result.duration_seconds,
        "offline_process_fps": prepared.real_frames / result.duration_seconds,
        "effective_stream_fps": {
            stream: frames / result.duration_seconds
            for stream, frames in prepared.frame_counts.items()
        },
        "timing_scope": (
            "qnn-net-run process wall time; includes context and input overhead"
        ),
        "runner_stdout_log": str(result.stdout_log),
        "runner_stderr_log": str(result.stderr_log),
    }


def write_metrics(metrics: dict, path: Path) -> None:
    """Write deterministic machine-readable metrics."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(metrics, sort_keys=True, indent=2) + "\n", encoding="utf-8")
