"""一键复现管线：PDF 下载(可跳过本地已有) -> 解析与勾稽 -> SQL 指标层 -> 建模 -> 15 张图表。

用法：
    python3 -m scripts.run_all                 # 默认本地已有 PDF 不重复下载
    python3 -m scripts.run_all --refresh       # 强制重新下载 35 份巨潮官方 PDF
    python3 -m scripts.run_all --with-notebooks # 额外用 nbclient 实跑并更新 2 个 Notebook
"""
from __future__ import annotations
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_step(mod: str) -> None:
    print(f"\n=== [run_all] python -m {mod} ===", flush=True)
    subprocess.run([sys.executable, "-m", mod], cwd=ROOT, check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="强制重新下载全部 PDF")
    ap.add_argument("--with-notebooks", action="store_true", help="实跑 Jupyter Notebook")
    args = ap.parse_args()

    import pandas as pd
    manifest = pd.read_csv(ROOT / "data" / "manifest.csv")
    need_dl = args.refresh or any(not (ROOT / p).exists() for p in manifest["file_path"])
    if need_dl:
        cmd = [sys.executable, "-m", "src.download_cninfo"] + (["--force"] if args.refresh else [])
        print(f"\n=== [run_all] {' '.join(cmd)} ===", flush=True)
        subprocess.run(cmd, cwd=ROOT, check=True)
    else:
        print("=== [run_all] 本地 35 份 PDF 已齐备，跳过网络下载（--refresh 可强制重下） ===")

    for mod in ["src.parse_operating", "src.parse_filings", "src.fetch_external", "src.db_metrics", "src.analysis", "src.make_charts"]:
        run_step(mod)

    if args.with_notebooks:
        run_step("scripts.build_notebooks")

    print("\n=== [run_all] 运行 pytest 自动化勾稽与无泄漏测试 ===")
    subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q"], cwd=ROOT, check=True)
    print("=== [run_all] 全链路复现完成！ ===")


if __name__ == "__main__":
    main()
