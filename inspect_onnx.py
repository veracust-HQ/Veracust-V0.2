#!/usr/bin/env python3
"""
Veracust Enterprise ONNX Diagnostic & Profiling Suite.
Performs graph inspection, dry-run smoke testing, and CPU latency profiling.
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort


def format_bytes(size_bytes: int) -> str:
    """Format file size in human-readable units."""
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} TB"


def get_numpy_dtype(onnx_type: str) -> np.dtype:
    """Map ONNX tensor element types to NumPy data types."""
    mapping = {
        "tensor(float)": np.float32,
        "tensor(float16)": np.float16,
        "tensor(double)": np.float64,
        "tensor(int64)": np.int64,
        "tensor(int32)": np.int32,
        "tensor(int8)": np.int8,
        "tensor(uint8)": np.uint8,
    }
    return mapping.get(onnx_type, np.float32)


def inspect_and_benchmark(
    model_path: Path,
    benchmark_runs: int = 30,
    warmup_runs: int = 5,
    sample_rate: int = 16000,
    duration_sec: float = 1.0,
) -> dict[str, Any]:
    """Inspects ONNX structure and performs a functional dry-run with latency metrics."""
    if not model_path.is_file():
        raise FileNotFoundError(f"Target model not found: {model_path.resolve()}")

    file_size = model_path.stat().st_size

    # Configure single-thread optimized session for consistent CPU benchmarking
    session_opts = ort.SessionOptions()
    session_opts.intra_op_num_threads = 1
    session_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

    session = ort.InferenceSession(
        str(model_path),
        sess_options=session_opts,
        providers=["CPUExecutionProvider"],
    )

    # 1. Graph Inspection
    inputs_meta = []
    for item in session.get_inputs():
        inputs_meta.append({
            "name": item.name,
            "shape": item.shape,
            "type": item.type,
        })

    outputs_meta = []
    for item in session.get_outputs():
        outputs_meta.append({
            "name": item.name,
            "shape": item.shape,
            "type": item.type,
        })

    meta = session.get_modelmeta()
    model_metadata = {
        "producer": meta.producer_name or "N/A",
        "version": meta.version,
        "description": meta.description or "N/A",
        "custom_metadata": meta.custom_metadata_map,
    }

    # 2. Dynamic Input Synthesis for Dry-Run
    primary_input = session.get_inputs()[0]
    dtype = get_numpy_dtype(primary_input.type)

    # Calculate shape: Handle dynamic axes (strings or -1)
    num_samples = int(sample_rate * duration_sec)
    resolved_shape = []
    for dim in primary_input.shape:
        if isinstance(dim, int) and dim > 0:
            resolved_shape.append(dim)
        else:
            # Default dynamic batch to 1, sequence length to target sample count
            resolved_shape.append(num_samples if len(resolved_shape) > 0 else 1)

    dummy_input = np.random.uniform(-0.8, 0.8, size=resolved_shape).astype(dtype)
    feed_dict = {primary_input.name: dummy_input}

    # 3. Functional Dry-Run & Numerical Integrity Check
    outputs = session.run(None, feed_dict)
    primary_output = outputs[0]

    has_nan = bool(np.isnan(primary_output).any())
    has_inf = bool(np.isinf(primary_output).any())

    if has_nan or has_inf:
        raise ValueError(
            f"Numerical corruption detected in model output: NaN={has_nan}, Inf={has_inf}"
        )

    # 4. Latency Benchmarking (CPU Profiling)
    for _ in range(warmup_runs):
        session.run(None, feed_dict)

    latencies_ms: list[float] = []
    for _ in range(benchmark_runs):
        t0 = time.perf_counter()
        session.run(None, feed_dict)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    p50 = statistics.median(latencies_ms)
    mean_lat = statistics.mean(latencies_ms)
    p95 = (
        statistics.quantiles(latencies_ms, n=20)[18]
        if len(latencies_ms) >= 20
        else max(latencies_ms)
    )

    return {
        "file": {
            "name": model_path.name,
            "path": str(model_path.resolve()),
            "size": format_bytes(file_size),
        },
        "environment": {
            "onnxruntime_version": ort.__version__,
            "active_providers": session.get_providers(),
        },
        "metadata": model_metadata,
        "inputs": inputs_meta,
        "outputs": outputs_meta,
        "dry_run": {
            "synthetic_input_shape": list(dummy_input.shape),
            "output_shape": list(primary_output.shape),
            "output_sample": np.round(primary_output.flatten()[:4], 4).tolist(),
            "numerical_integrity": "PASSED (No NaN/Inf)",
        },
        "performance": {
            "warmup_runs": warmup_runs,
            "benchmark_runs": benchmark_runs,
            "latency_p50_ms": round(p50, 2),
            "latency_mean_ms": round(mean_lat, 2),
            "latency_p95_ms": round(p95, 2),
            "throughput_samples_per_sec": round(1000.0 / mean_lat, 1),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Veracust Enterprise ONNX Model Profiler & Inspector"
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=Path("deepfake_model_int8.onnx"),
        help="Path to the ONNX model file (default: deepfake_model_int8.onnx)",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=30,
        help="Number of inference benchmarking runs (default: 30)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output raw JSON instead of human-readable console report",
    )
    args = parser.parse_args()

    try:
        report = inspect_and_benchmark(model_path=args.model, benchmark_runs=args.runs)
    except Exception as exc:
        print(f"[-] Diagnostic Failed: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(report, indent=2))
        return

    # Formatted Console Summary
    print("=" * 60)
    print(" VERACUST ONNX MODEL DIAGNOSTIC & BENCHMARK REPORT")
    print("=" * 60)
    print(f"File Name        : {report['file']['name']} ({report['file']['size']})")
    print(f"Location         : {report['file']['path']}")
    print(f"ORT Version      : {report['environment']['onnxruntime_version']}")
    print(f"Active Provider  : {report['environment']['active_providers'][0]}")

    print("\n--- MODEL TENSORS ---")
    for inp in report["inputs"]:
        print(f"Input  : '{inp['name']}' | Shape: {inp['shape']} | Type: {inp['type']}")
    for out in report["outputs"]:
        print(f"Output : '{out['name']}' | Shape: {out['shape']} | Type: {out['type']}")

    print("\n--- DRY-RUN VERIFICATION ---")
    print(f"Input Shape Tested : {report['dry_run']['synthetic_input_shape']}")
    print(f"Output Shape       : {report['dry_run']['output_shape']}")
    print(f"Sample Output      : {report['dry_run']['output_sample']}")
    print(f"Integrity Status   : {report['dry_run']['numerical_integrity']}")

    print("\n--- CPU LATENCY BENCHMARK ---")
    perf = report["performance"]
    print(f"Benchmarked Runs   : {perf['benchmark_runs']} iterations")
    print(f"Median (p50)       : {perf['latency_p50_ms']} ms")
    print(f"Average (Mean)     : {perf['latency_mean_ms']} ms")
    print(f"95th Percentile    : {perf['latency_p95_ms']} ms")
    print(f"Max Capacity       : ~{perf['throughput_samples_per_sec']} live inferences/sec/core")
    print("=" * 60)
    print("[+] Inspection & Performance Verification Completed Successfully.")


if __name__ == "__main__":
    main()
