#===--------------------------offline_inputs.py---------------------------===//
# Part of the Startup-Demos Project, under the MIT License
# See https://github.com/qualcomm/Startup-Demos/blob/main/LICENSE.txt
# for license information.
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: MIT License
#===-----------------------------------------------------------------------===//

"""Prepare graph-native inputs for the offline multi-stream benchmark."""

from __future__ import annotations

import json
import math
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np


_SUPPORTED_DTYPES = {
    np.dtype("float32"),
    np.dtype("uint8"),
    np.dtype("int8"),
    np.dtype("uint16"),
    np.dtype("int16"),
    np.dtype("int32"),
}


@dataclass(frozen=True)
class QuantParams:
    """Affine quantization parameters where real = (q - zero_point) * scale."""

    scale: float
    zero_point: int


@dataclass(frozen=True)
class ModelInputSpec:
    """The single NHWC input accepted by the offline benchmark."""

    name: str
    shape: tuple[int, int, int, int]
    dtype: np.dtype
    quant: QuantParams | None

    @property
    def batch_size(self) -> int:
        return self.shape[0]

    @property
    def height(self) -> int:
        return self.shape[1]

    @property
    def width(self) -> int:
        return self.shape[2]

    @property
    def bytes_per_batch(self) -> int:
        return int(np.prod(self.shape)) * self.dtype.itemsize


@dataclass(frozen=True)
class PreparedInputs:
    """Native input batches and counts prepared for one qnn-net-run invocation."""

    input_list: Path
    frame_counts: dict[str, int]
    real_frames: int
    padded_frames: int
    executions: int
    batch_size: int
    preprocessing_seconds: float


def load_input_spec(path: str | Path) -> ModelInputSpec:
    """Load one model's one NHWC RGB input from AI Hub metadata."""

    metadata_path = Path(path)
    raw = json.loads(metadata_path.read_text(encoding="utf-8"))
    model_files = raw.get("model_files") or {}
    if len(model_files) != 1:
        raise ValueError("metadata must describe exactly one model file")

    inputs = next(iter(model_files.values())).get("inputs") or {}
    if len(inputs) != 1:
        raise ValueError("benchmark supports exactly one input tensor")

    name, value = next(iter(inputs.items()))
    shape = tuple(int(dimension) for dimension in value.get("shape", ()))
    if len(shape) != 4 or shape[-1] != 3 or min(shape, default=0) <= 0:
        raise ValueError("benchmark requires one NHWC RGB input")

    try:
        dtype = np.dtype(value.get("dtype", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"unsupported input dtype: {value.get('dtype')!r}") from exc
    if dtype not in _SUPPORTED_DTYPES:
        raise ValueError(f"unsupported input dtype: {dtype}")

    quantization = value.get("quantization_parameters") or {}
    quant = None
    if "scale" in quantization:
        scale = float(quantization["scale"])
        if scale <= 0:
            raise ValueError("input requires a positive quantization scale")
        quant = QuantParams(scale=scale, zero_point=int(quantization.get("zero_point", 0)))

    return ModelInputSpec(name=name, shape=shape, dtype=dtype, quant=quant)


def preprocess_frame(frame_bgr: np.ndarray, spec: ModelInputSpec) -> np.ndarray:
    """Center-letterbox one BGR frame and convert it to graph-native NHWC."""

    if frame_bgr.ndim != 3 or frame_bgr.shape[2] != 3:
        raise ValueError("video frame must have three BGR channels")
    if np.issubdtype(spec.dtype, np.integer) and spec.quant is None:
        raise ValueError("integer input requires quantization metadata")

    source_height, source_width = frame_bgr.shape[:2]
    scale = min(spec.width / source_width, spec.height / source_height)
    resized_width = max(1, round(source_width * scale))
    resized_height = max(1, round(source_height * scale))
    resized_bgr = cv2.resize(
        frame_bgr, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR
    )
    resized_rgb = cv2.cvtColor(resized_bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0

    canvas = np.zeros((spec.height, spec.width, 3), dtype=np.float32)
    pad_left = (spec.width - resized_width) // 2
    pad_top = (spec.height - resized_height) // 2
    canvas[
        pad_top : pad_top + resized_height,
        pad_left : pad_left + resized_width,
    ] = resized_rgb

    if np.issubdtype(spec.dtype, np.floating):
        return canvas.astype(spec.dtype, copy=False)

    assert spec.quant is not None
    limits = np.iinfo(spec.dtype)
    quantized = np.rint(canvas / spec.quant.scale) + spec.quant.zero_point
    return np.clip(quantized, limits.min, limits.max).astype(spec.dtype)


def _iter_round_robin(
    captures: list[cv2.VideoCapture], frames_per_stream: int
) -> Iterator[tuple[int, np.ndarray]]:
    counts = [0] * len(captures)
    active = [True] * len(captures)
    while any(active):
        for index, capture in enumerate(captures):
            if not active[index]:
                continue
            if counts[index] >= frames_per_stream:
                active[index] = False
                continue
            ok, frame = capture.read()
            if not ok:
                active[index] = False
                continue
            counts[index] += 1
            yield index, frame


def prepare_inputs(
    sources: list[Path],
    spec: ModelInputSpec,
    frames_per_stream: int,
    work_dir: Path,
) -> PreparedInputs:
    """Interleave video frames and write graph-native raw tensor batches."""

    if not sources:
        raise ValueError("at least one video source is required")
    if frames_per_stream <= 0:
        raise ValueError("frames_per_stream must be positive")

    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    requested_frames = len(sources) * frames_per_stream
    requested_executions = math.ceil(requested_frames / spec.batch_size)
    required_bytes = requested_executions * spec.bytes_per_batch
    free_bytes = shutil.disk_usage(work_dir).free
    if required_bytes * 1.10 > free_bytes:
        raise OSError(
            f"insufficient space: need {required_bytes} bytes plus 10% safety margin; "
            f"{free_bytes} free"
        )

    captures: list[cv2.VideoCapture] = []
    started = time.perf_counter()
    labels = [f"stream_{index}:{source}" for index, source in enumerate(sources)]
    frame_counts = dict.fromkeys(labels, 0)
    batches: list[Path] = []
    pending: list[np.ndarray] = []
    real_frames = 0
    padded_frames = 0

    def write_batch(frames: list[np.ndarray]) -> None:
        batch_path = (work_dir / f"batch_{len(batches):06d}.raw").resolve()
        np.stack(frames, axis=0).tofile(batch_path)
        batches.append(batch_path)

    try:
        for source in sources:
            capture = cv2.VideoCapture(str(source))
            captures.append(capture)
            if not capture.isOpened():
                raise ValueError(f"cannot open video source: {source}")

        for stream_index, frame in _iter_round_robin(captures, frames_per_stream):
            pending.append(preprocess_frame(frame, spec))
            frame_counts[labels[stream_index]] += 1
            real_frames += 1
            if len(pending) == spec.batch_size:
                write_batch(pending)
                pending = []

        if real_frames == 0:
            raise ValueError("no frames decoded from video sources")
        if pending:
            native_zero = preprocess_frame(
                np.zeros((spec.height, spec.width, 3), dtype=np.uint8), spec
            )
            padded_frames = spec.batch_size - len(pending)
            pending.extend(native_zero.copy() for _ in range(padded_frames))
            write_batch(pending)
    finally:
        for capture in captures:
            capture.release()

    input_list = (work_dir / "input_list.txt").resolve()
    input_list.write_text(
        "".join(f"{batch_path}\n" for batch_path in batches), encoding="utf-8"
    )
    elapsed = time.perf_counter() - started
    return PreparedInputs(
        input_list=input_list,
        frame_counts=frame_counts,
        real_frames=real_frames,
        padded_frames=padded_frames,
        executions=len(batches),
        batch_size=spec.batch_size,
        preprocessing_seconds=elapsed,
    )
