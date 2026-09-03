#!/usr/bin/env python3
"""在固定历史报告图片上运行 DeepSeek-OCR-2 客观信息抽取基准。

本脚本不读取 raw，不改写 canonical 语料；所有模型输出只写入独立 benchmark
cache。官方模型代码只提供 CUDA 路径，因此 Apple Silicon 运行时会创建一个
可审计的代码镜像，并只把硬编码设备调用改为当前模型设备。
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import platform
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

MODEL_REVISION = "aaa02f3811945a91062062994c5c4a3f4c0af2b0"
DEFAULT_MODEL_DIR = Path(".data/cache/panyue_agent_market_research_training_deepseek_ocr2/model")
DEFAULT_COMPAT_DIR = Path(".data/cache/panyue_agent_market_research_training_deepseek_ocr2/model_mps_compat")
DEFAULT_OUTPUT_ROOT = Path(".data/cache/panyue_agent_market_research_training_ocr_benchmark")

PROMPTS = {
    "free": "<image>\nFree OCR.",
    "markdown": "<image>\n<|grounding|>Convert the document to markdown.",
}

SAMPLES = {
    "A4_P1": ".data/static/http/e919d49a6d55e6000b47fedc86d544699ae55989368b30fa41769d91a1d6f766/asset.png",
    "A4_P2": ".data/static/http/152a0cd1ea50383547a73f70afcb39d0ce7a3099fcd94965373a6f1de9d4ee8c/asset.png",
    "A5_P1": ".data/static/http/58f025b775d629cd6f84e4794334961986374194a6207321f72e6ceccb195198/asset.png",
    "A5_P2": ".data/static/http/246a5094d1753b9a091b147aa7737dd5d9a8421cadf076f8036921b68a48ba35/asset.png",
    "A8_P2": ".data/static/http/42df59cbb0140f535d8e5a048f17dc93461c9f4a44c2de19dc8236be5b80d9f3/asset.png",
    "A8_P5": ".data/static/http/5f2ed328da055f88ed7401b1e84d7d38e63af855a0d22b9b9d624b3fc0283818/asset.png",
    "A9_P3": ".data/static/http/ad02b54309437e490c69bc7a76322b5cfb73b5c547e734e7ede83d0c645e9c13/asset.png",
    "A9_P6": ".data/static/http/62141135801394d8b6c1a7cfcc48bfa030dbede5e20cd8c093784bad68c4ec0c/asset.png",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _atomic_write_json(path: Path, value: Any) -> None:
    _atomic_write_text(
        path,
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def _load_sample_paths(sample_manifest_path: Path) -> dict[str, str]:
    payload = json.loads(sample_manifest_path.read_text(encoding="utf-8"))
    rows = payload.get("samples") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("sample manifest 必须是 JSON 数组或包含 samples 数组")

    sample_paths: dict[str, str] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"sample manifest 第 {index} 行不是对象")
        sample_id = row.get("sample_id")
        relative_path = row.get("relative_path")
        if not isinstance(sample_id, str) or not sample_id:
            raise ValueError(f"sample manifest 第 {index} 行缺少 sample_id")
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError(f"sample manifest 第 {index} 行缺少 relative_path")
        if sample_id in sample_paths:
            raise ValueError(f"sample manifest sample_id 重复: {sample_id}")
        sample_paths[sample_id] = relative_path
    return sample_paths


def _sample_manifest(
    project_root: Path,
    sample_paths: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    records = []
    for sample_id, relative_path in (sample_paths or SAMPLES).items():
        path = (project_root / relative_path).resolve()
        try:
            path.relative_to(project_root)
        except ValueError as exc:
            raise ValueError(f"sample manifest 路径必须位于项目内: {sample_id}: {path}") from exc
        if not path.is_file():
            raise FileNotFoundError(f"样本不存在: {sample_id}: {path}")
        with Image.open(path) as image:
            width, height = image.size
            image_format = image.format
        records.append(
            {
                "sample_id": sample_id,
                "relative_path": relative_path,
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
                "width": width,
                "height": height,
                "format": image_format,
            }
        )
    return records


def _prepare_mps_compat_model(source_dir: Path, target_dir: Path) -> dict[str, Any]:
    """创建不复制大权重的 MPS 兼容镜像，并记录全部源代码替换。"""
    required = [
        "config.json",
        "model-00001-of-000001.safetensors",
        "modeling_deepseekocr2.py",
    ]
    missing = [name for name in required if not (source_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(f"模型下载不完整，缺少: {missing}")

    target_dir.mkdir(parents=True, exist_ok=True)
    for source in source_dir.iterdir():
        if source.name == ".cache":
            continue
        target = target_dir / source.name
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        elif source.suffix == ".safetensors":
            if target.exists() or target.is_symlink():
                target.unlink()
            target.symlink_to(os.path.relpath(source, target.parent))
        else:
            shutil.copy2(source, target)

    source_code_path = source_dir / "modeling_deepseekocr2.py"
    target_code_path = target_dir / "modeling_deepseekocr2.py"
    source_code = source_code_path.read_text(encoding="utf-8")
    patched_code = source_code
    replacements: list[dict[str, str | int]] = []

    def replace_once(old: str, new: str, expected: int = 1) -> None:
        nonlocal patched_code
        count = patched_code.count(old)
        if count != expected:
            raise RuntimeError(f"兼容补丁锚点数量异常: expected={expected}, actual={count}, anchor={old!r}")
        patched_code = patched_code.replace(old, new)
        replacements.append({"from": old, "to": new, "count": count})

    replace_once(
        "inputs_embeds[idx].masked_scatter_(images_seq_mask[idx].unsqueeze(-1).cuda(), images_in_this_batch)",
        "inputs_embeds[idx].masked_scatter_(images_seq_mask[idx].unsqueeze(-1).to(inputs_embeds.device), images_in_this_batch)",
    )
    replace_once(
        "        self.disable_torch_init()\n\n        os.makedirs(output_path, exist_ok=True)",
        "        self.disable_torch_init()\n"
        "        device = next(self.parameters()).device\n\n"
        "        os.makedirs(output_path, exist_ok=True)",
    )
    infer_anchor = "    def infer("
    prefix, infer_code = patched_code.split(infer_anchor, maxsplit=1)
    cuda_call_count = infer_code.count(".cuda()")
    if cuda_call_count == 0:
        raise RuntimeError("没有找到 infer() 中的硬编码 .cuda()")
    infer_code = infer_code.replace(".cuda()", ".to(device)")
    replacements.append(
        {
            "from": ".cuda() within infer()",
            "to": ".to(device)",
            "count": cuda_call_count,
        }
    )
    autocast_old = 'torch.autocast("cuda", dtype=torch.bfloat16)'
    autocast_count = infer_code.count(autocast_old)
    if autocast_count != 2:
        raise RuntimeError(f"infer() autocast 锚点数量异常: {autocast_count}")
    infer_code = infer_code.replace(
        autocast_old,
        "torch.autocast(device_type=device.type, dtype=torch.bfloat16)",
    )
    replacements.append(
        {
            "from": autocast_old,
            "to": "torch.autocast(device_type=device.type, dtype=torch.bfloat16)",
            "count": autocast_count,
        }
    )
    token_old = "max_new_tokens=8192"
    token_count = infer_code.count(token_old)
    if token_count != 2:
        raise RuntimeError(f"max_new_tokens 锚点数量异常: {token_count}")
    infer_code = infer_code.replace(
        token_old,
        'max_new_tokens=int(os.environ.get("AQH_OCR_MAX_NEW_TOKENS", "8192"))',
    )
    replacements.append(
        {
            "from": token_old,
            "to": 'max_new_tokens=int(os.environ["AQH_OCR_MAX_NEW_TOKENS"])',
            "count": token_count,
        }
    )
    patched_code = prefix + infer_anchor + infer_code
    _atomic_write_text(target_code_path, patched_code)

    manifest = {
        "schema_version": "deepseek_ocr2_compat_patch.v1",
        "model_revision": MODEL_REVISION,
        "source_dir": str(source_dir),
        "target_dir": str(target_dir),
        "source_code_sha256": _sha256(source_code_path),
        "target_code_sha256": _sha256(target_code_path),
        "weight_sha256": _sha256(source_dir / "model-00001-of-000001.safetensors"),
        "replacements": replacements,
    }
    _atomic_write_json(target_dir / "AQH_MPS_PATCH_MANIFEST.json", manifest)
    return manifest


class _MemoryMonitor:
    def __init__(self) -> None:
        self.peak_rss_bytes = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> _MemoryMonitor:
        import psutil

        process = psutil.Process()

        def monitor() -> None:
            while not self._stop.wait(0.1):
                self.peak_rss_bytes = max(
                    self.peak_rss_bytes,
                    process.memory_info().rss,
                )

        self._thread = threading.Thread(target=monitor, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)


def _resolve_device(torch_module: Any, requested: str) -> str:
    if requested != "auto":
        return requested
    if torch_module.cuda.is_available():
        return "cuda"
    if torch_module.backends.mps.is_available():
        return "mps"
    return "cpu"


def run_deepseek(args: argparse.Namespace) -> None:
    if args.device in {"auto", "mps"}:
        # DeepSeek-OCR-2 的视觉编码器包含 MPS 尚未实现的抗锯齿双三次上采样；
        # PyTorch 官方错误信息指定使用此开关回退到 CPU。
        os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

    import torch
    import transformers
    from transformers import AutoModel, AutoTokenizer

    project_root = Path(args.project_root).resolve()
    source_dir = (project_root / args.model_dir).resolve()
    compat_dir = (project_root / args.compat_dir).resolve()
    output_root = (project_root / args.output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    sample_paths = SAMPLES
    if args.sample_manifest:
        manifest_path = (project_root / args.sample_manifest).resolve()
        sample_paths = _load_sample_paths(manifest_path)
    sample_manifest = _sample_manifest(project_root, sample_paths)
    selected = set(args.sample_id or sample_paths)
    unknown = selected.difference(sample_paths)
    if unknown:
        raise ValueError(f"未知 sample_id: {sorted(unknown)}")
    samples = [row for row in sample_manifest if row["sample_id"] in selected]
    _atomic_write_json(output_root / "samples.json", sample_manifest)

    patch_manifest = _prepare_mps_compat_model(source_dir, compat_dir)
    device = _resolve_device(torch, args.device)
    dtype = torch.bfloat16
    model_dir = source_dir if device == "cuda" else compat_dir
    compatibility_backend = {
        "cuda": "official_cuda",
        "mps": "mps_patch",
        "cpu": "cpu_patch",
    }[device]

    os.environ["AQH_OCR_MAX_NEW_TOKENS"] = str(args.max_new_tokens)
    os.environ.setdefault(
        "HF_HOME",
        str(project_root / ".data/cache/panyue_agent_market_research_training_deepseek_ocr2/hf_home"),
    )
    load_started = time.perf_counter()
    with _MemoryMonitor() as load_memory:
        tokenizer = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
        model = AutoModel.from_pretrained(
            model_dir,
            trust_remote_code=True,
            use_safetensors=True,
            low_cpu_mem_usage=True,
            torch_dtype=dtype,
            _attn_implementation="eager",
        )
        model = model.eval().to(device)
    load_seconds = time.perf_counter() - load_started

    run_manifest = {
        "schema_version": "ocr_benchmark_run.v1",
        "model": "deepseek-ai/DeepSeek-OCR-2",
        "model_revision": MODEL_REVISION,
        "compatibility_backend": compatibility_backend,
        "device": device,
        "dtype": str(dtype),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "load_seconds": load_seconds,
        "load_peak_rss_bytes": load_memory.peak_rss_bytes,
        "max_new_tokens": args.max_new_tokens,
        "pytorch_enable_mps_fallback": os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK"),
        "patch_manifest": patch_manifest,
        "sample_ids": [row["sample_id"] for row in samples],
        "prompt_modes": args.prompt_mode,
    }
    _atomic_write_json(
        output_root / "run_manifests" / f"{compatibility_backend}.json",
        run_manifest,
    )

    for prompt_mode in args.prompt_mode:
        prompt = PROMPTS[prompt_mode]
        for sample in samples:
            sample_id = sample["sample_id"]
            record_path = (
                output_root / "records" / "deepseek_ocr2" / compatibility_backend / prompt_mode / f"{sample_id}.json"
            )
            if record_path.is_file() and not args.force:
                print(f"SKIP {prompt_mode}/{sample_id}")
                continue
            image_path = project_root / sample["relative_path"]
            model_output_dir = (
                output_root / "model_outputs" / "deepseek_ocr2" / compatibility_backend / prompt_mode / sample_id
            )
            diagnostic = io.StringIO()
            started = time.perf_counter()
            error = None
            output = None
            with _MemoryMonitor() as memory:
                try:
                    with contextlib.redirect_stdout(diagnostic):
                        output = model.infer(
                            tokenizer,
                            prompt=prompt,
                            image_file=str(image_path),
                            output_path=str(model_output_dir),
                            base_size=1024,
                            image_size=768,
                            crop_mode=True,
                            save_results=False,
                            eval_mode=True,
                        )
                except Exception as exc:  # 失败同样需要持久化
                    error = f"{type(exc).__name__}: {exc}"
            elapsed = time.perf_counter() - started
            raw_path = output_root / "raw" / "deepseek_ocr2" / compatibility_backend / prompt_mode / f"{sample_id}.txt"
            log_path = output_root / "logs" / "deepseek_ocr2" / compatibility_backend / prompt_mode / f"{sample_id}.log"
            _atomic_write_text(raw_path, (output or "") + "\n")
            _atomic_write_text(log_path, diagnostic.getvalue())
            record = {
                "schema_version": "ocr_benchmark_record.v1",
                "sample": sample,
                "backend": "deepseek_ocr2",
                "compatibility_backend": compatibility_backend,
                "prompt_mode": prompt_mode,
                "prompt": prompt,
                "max_new_tokens": args.max_new_tokens,
                "status": "ok" if error is None else "failed",
                "error": error,
                "elapsed_seconds": elapsed,
                "peak_rss_bytes": memory.peak_rss_bytes,
                "output_chars": len(output or ""),
                "raw_output_path": str(raw_path.relative_to(project_root)),
                "diagnostic_log_path": str(log_path.relative_to(project_root)),
            }
            _atomic_write_json(record_path, record)
            print(f"{record['status'].upper()} {prompt_mode}/{sample_id} {elapsed:.3f}s chars={record['output_chars']}")
            if error is not None and args.fail_fast:
                raise RuntimeError(error)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", default=str(Path.cwd()))
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    parser.add_argument("--compat-dir", default=str(DEFAULT_COMPAT_DIR))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument(
        "--sample-id",
        action="append",
        help="可重复；默认运行 manifest 中的全部图片。",
    )
    parser.add_argument(
        "--sample-manifest",
        help="可选 JSON manifest；每行提供 sample_id 和项目内 relative_path。",
    )
    parser.add_argument(
        "--prompt-mode",
        action="append",
        choices=sorted(PROMPTS),
        help="可重复；默认同时运行 free 和 markdown。",
    )
    parser.add_argument(
        "--device",
        choices=["auto", "cuda", "mps", "cpu"],
        default="auto",
    )
    parser.add_argument("--max-new-tokens", type=int, default=2048)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--fail-fast", action="store_true")
    args = parser.parse_args()
    if not args.prompt_mode:
        args.prompt_mode = ["free", "markdown"]
    return args


if __name__ == "__main__":
    run_deepseek(parse_args())
