#===----------------------------run_streams.py-----------------------------===//
# Part of the Startup-Demos Project, under the MIT License
# See https://github.com/qualcomm/Startup-Demos/blob/main/LICENSE.txt
# for license information.
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: MIT License
#===-----------------------------------------------------------------------===//

"""Prepare logical video streams offline and benchmark them with qnn-net-run."""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from offline_inputs import load_input_spec, prepare_inputs
from qnn_runner import (
    RunnerConfig,
    RunnerError,
    build_metrics,
    resolve_qnn_net_run,
    run_benchmark,
    write_metrics,
)


_RUN_PREFIX = "offline-multistream-"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the intentionally narrow offline benchmark interface."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        action="append",
        required=True,
        type=Path,
        metavar="VIDEO",
        help="video file to treat as one logical stream; repeat for more streams",
    )
    parser.add_argument("--ctx-bin", required=True, type=Path, metavar="FILE")
    parser.add_argument("--metadata", required=True, type=Path, metavar="FILE")
    parser.add_argument("--backend", required=True, type=Path, metavar="FILE")
    parser.add_argument("--qnn-net-run", type=Path, metavar="FILE")
    parser.add_argument("--frames-per-stream", type=int, default=100, metavar="N")
    parser.add_argument(
        "--output-dir", type=Path, default=Path("benchmark-output"), metavar="DIR"
    )
    parser.add_argument("--work-dir", type=Path, metavar="DIR")
    parser.add_argument("--metrics-json", type=Path, metavar="FILE")
    parser.add_argument("--keep-artifacts", action="store_true")
    return parser.parse_args(argv)


def _require_file(path: Path, label: str) -> Path:
    candidate = path.expanduser()
    if not candidate.is_file():
        raise ValueError(f"{label} is not a file: {candidate}")
    return candidate.resolve()


def _copy_run_reports(run_dir: Path, output_dir: Path) -> None:
    report_dir = run_dir / "runner-report"
    for log_name in ("qnn-net-run.stdout.log", "qnn-net-run.stderr.log"):
        source = report_dir / log_name
        if source.is_file():
            shutil.copy2(source, output_dir / log_name)

    qnn_output = run_dir / "qnn-output"
    if qnn_output.is_dir():
        shutil.copytree(qnn_output, output_dir / "qnn-output", dirs_exist_ok=True)


def _remove_generated_run_dir(run_dir: Path, expected_parent: Path) -> None:
    resolved = run_dir.resolve()
    if resolved.parent != expected_parent.resolve() or not resolved.name.startswith(
        _RUN_PREFIX
    ):
        raise RuntimeError(f"refusing to remove unexpected run directory: {resolved}")
    shutil.rmtree(resolved)


def main(argv: list[str] | None = None) -> int:
    """Run the offline benchmark and return a process-style exit code."""

    args = parse_args(argv)
    run_dir: Path | None = None
    run_parent: Path | None = None

    try:
        sources = [_require_file(path, "source") for path in args.source]
        context_binary = _require_file(args.ctx_bin, "context binary")
        metadata = _require_file(args.metadata, "metadata")
        backend = _require_file(args.backend, "backend")
        executable = resolve_qnn_net_run(args.qnn_net_run)
        if args.frames_per_stream <= 0:
            raise ValueError("frames-per-stream must be positive")

        output_dir = args.output_dir.expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        metrics_path = (
            args.metrics_json.expanduser().resolve()
            if args.metrics_json is not None
            else output_dir / "metrics.json"
        )

        if args.work_dir is not None:
            run_parent = args.work_dir.expanduser().resolve()
            run_parent.mkdir(parents=True, exist_ok=True)
            run_dir = Path(
                tempfile.mkdtemp(prefix=_RUN_PREFIX, dir=str(run_parent))
            ).resolve()
        else:
            run_dir = Path(tempfile.mkdtemp(prefix=_RUN_PREFIX)).resolve()
            run_parent = run_dir.parent

        spec = load_input_spec(metadata)
        prepared = prepare_inputs(
            sources, spec, args.frames_per_stream, run_dir / "inputs"
        )
        result = run_benchmark(
            RunnerConfig(
                executable=executable,
                backend=backend,
                context_binary=context_binary,
                input_list=prepared.input_list,
                qnn_output_dir=run_dir / "qnn-output",
            ),
            run_dir / "runner-report",
        )
        _copy_run_reports(run_dir, output_dir)

        metrics = build_metrics(prepared, result)
        metrics["runner_stdout_log"] = str(output_dir / "qnn-net-run.stdout.log")
        metrics["runner_stderr_log"] = str(output_dir / "qnn-net-run.stderr.log")
        write_metrics(metrics, metrics_path)
        print(
            f"offline benchmark complete: {prepared.real_frames} frames, "
            f"{metrics['offline_process_fps']:.2f} process FPS"
        )
        return 0
    except (OSError, ValueError, RunnerError, RuntimeError) as exc:
        if run_dir is not None:
            output_dir = args.output_dir.expanduser().resolve()
            output_dir.mkdir(parents=True, exist_ok=True)
            _copy_run_reports(run_dir, output_dir)
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        if run_dir is not None and args.keep_artifacts:
            print(f"artifacts retained at: {run_dir}")
        elif run_dir is not None and run_parent is not None and run_dir.exists():
            _remove_generated_run_dir(run_dir, run_parent)


if __name__ == "__main__":
    raise SystemExit(main())
