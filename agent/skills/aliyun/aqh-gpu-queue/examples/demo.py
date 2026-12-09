"""队列内短时 CUDA 自检；不是业务训练或性能基准。"""
import json
import os


def main():
    # 防止把环境自检误当成本机/CPU训练或管理员裸Pod执行。
    kind = os.environ.get("AQH_GPU_JOB_KIND")
    if os.geteuid() == 0 or not os.environ.get("AQH_GPU_JOB_ID") or kind not in {"smoke", "train", "shell"}:
        raise RuntimeError("请在本人 aqh-gpu 作业或获分配的 shell 内运行此示例")
    if not os.environ.get("CUDA_VISIBLE_DEVICES"):
        raise RuntimeError("未收到队列分配的 CUDA_VISIBLE_DEVICES")

    import torch

    count = torch.cuda.device_count()
    if not torch.cuda.is_available() or count < 1:
        raise RuntimeError("队列作业内没有可用 CUDA 设备")
    if not torch.__version__.startswith("2.9."):
        raise RuntimeError("请检查是否使用指定 torch29-cu128 GPU 底座")
    # smoke 与正式入口保持相同命令；通过真实队列注入的 kind 缩短自检。
    steps = 2 if kind == "smoke" else 10
    report = {"job_id": os.environ["AQH_GPU_JOB_ID"], "kind": kind,
              "uid": os.geteuid(), "torch": torch.__version__,
              "cuda": torch.version.cuda, "visible_count": count, "devices": []}
    for index in range(count):
        device = torch.device("cuda", index)
        with torch.cuda.device(device):
            x = torch.randn(256, 256, device=device, dtype=torch.bfloat16)
            for _ in range(steps):
                y = x @ x.T
            torch.cuda.synchronize(device)
            if not torch.isfinite(y).all().item():
                raise RuntimeError("CUDA 运算返回非有限值")
            report["devices"].append({"logical_index": index,
                                       "name": torch.cuda.get_device_name(index),
                                       "capability": list(torch.cuda.get_device_capability(index)),
                                       "peak_bytes": torch.cuda.max_memory_allocated(index)})
            del x, y
    print(json.dumps(report, ensure_ascii=False), flush=True)
    print("QUEUE_DEMO_PASS", flush=True)


if __name__ == "__main__":
    main()
