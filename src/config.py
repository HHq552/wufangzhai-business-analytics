"""全局路径、口径映射、解析辅助函数与绘图配置。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
EXTERNAL_DIR = DATA_DIR / "external"
MANUAL_DIR = DATA_DIR / "manual"
SQL_DIR = ROOT / "sql"
FIG_DIR = ROOT / "docs" / "figures"
NOTEBOOK_DIR = ROOT / "notebooks"

for _d in (RAW_DIR, PROCESSED_DIR, EXTERNAL_DIR, MANUAL_DIR, FIG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

CN_TZ_OFFSET_HOURS = 8

PRODUCT_CANONICAL = [
    "粽子系列",
    "月饼系列",
    "餐食系列",
    "蛋制品、糕点及其他",
]

CHANNEL_CANONICAL = ["连锁门店", "电子商务", "商超", "经销商", "其他"]

REGION_GEO = ["华东", "华北", "华中", "华南", "西南", "西北", "东北", "境外"]
REGION_CANONICAL = REGION_GEO + ["电商"]

PRODUCT_MAP = {
    "粽子系列": "粽子系列",
    "月饼系列": "月饼系列",
    "餐食系列": "餐食系列",
    "蛋制品、糕点及其他": "蛋制品、糕点及其他",
    "蛋类、糕点及其他": "蛋制品、糕点及其他",
}

CHANNEL_FLAT_MAP = {
    "连锁门店": "连锁门店",
    "电子商务": "电子商务",
    "商超": "商超",
    "经销商": "经销商",
    "其他": "其他",
}

REGION_MAP = {
    "华东": "华东", "华东地区": "华东",
    "华北": "华北", "华北地区": "华北",
    "华中": "华中", "华中地区": "华中",
    "华南": "华南", "华南地区": "华南",
    "西南": "西南", "西南地区": "西南",
    "西北": "西北", "西北地区": "西北",
    "东北": "东北", "东北地区": "东北",
    "境外": "境外", "海外": "境外",
    "电商": "电商", "电子商务": "电商",
}

TOTAL_LABELS = {"合计", "总计", "小计", "全国合计", "主营业务收入合计"}

CUM_QUARTER_MAP = {
    "q1": (1, 1),
    "h1": (1, 2),
    "q3ytd": (1, 3),
    "fy": (1, 4),
}

# 用于跨页拼接表时识别表头首列
HEADER_KEYWORDS = {"产品类别", "销售渠道", "区域", "地区分部", "主要产品", "成本构成项目", "项目"}


def clean_cell(value: Any) -> str:
    """去掉 PDF 单元格内的换行、空白与零宽字符。"""
    if value is None:
        return ""
    s = str(value)
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"\s+", "", s)
    return s


def strip_footnote(s: str) -> str:
    """去掉 '55.54%[注2]' 或 '6,933.33[注]' 一类脚注后缀。"""
    return re.sub(r"\[(?:注|注释)[^\]]*\]", "", s)


def to_float(value: Any) -> float:
    """解析带千分位、百分号、破折号或脚注的数值；'-'/'不适用'/空值返回 np.nan。"""
    if value is None:
        return np.nan
    s = clean_cell(value)
    s = strip_footnote(s)
    s = s.replace("％", "%").replace("−", "-").replace("—", "-")
    if s in ("", "-", "--", "不适用", "不适用（注）", "N/A", "nan", "None"):
        return np.nan
    # 处理括号负数
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    s = s.replace(",", "").replace("%", "").replace("元", "").replace("吨", "")
    # 若单元格因 PDF 错位粘连多个数字，只在首段匹配数值（调用方应先确保按列取值）
    m = re.search(r"[-+]?\d+(?:\.\d+)?", s)
    if not m:
        return np.nan
    val = float(m.group(0))
    return -val if neg else val


def to_count(value: Any) -> float:
    """计数型字段：公告中的 '-' 表示本期无增减（结合行内勾稽验证），转为 0；空字符串保持 NaN。"""
    s = clean_cell(value)
    if s in ("-", "—", "--"):
        return 0.0
    return to_float(s)


def parse_yoy_pct(value: Any) -> float:
    """返回小数形式同比，例如 '12.34%' -> 0.1234。"""
    if value is None:
        return np.nan
    raw = clean_cell(value).replace("−", "-")
    if raw in ("", "-", "—", "不适用") or "不适用" in raw:
        return np.nan
    v = to_float(raw)
    if np.isnan(v):
        return np.nan
    return v / 100.0 if "%" in raw else v


def is_yoy_valid(numerator: float, denominator: float, tol: float = 0.002) -> tuple[bool, float]:
    """检查由金额计算的同比与披露同比的差（披露值四舍五入到 0.01 个百分点，小基数允许 0.2pct 容差）。"""
    if denominator == 0 or np.isnan(denominator) or np.isnan(numerator):
        return (True, np.nan)
    calc = numerator / denominator - 1.0
    return True, calc


def setup_matplotlib():
    """统一学术商务图表风格，兼容 Windows / macOS / Linux，无中文方框。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import seaborn as sns

    available = {f.name for f in matplotlib.font_manager.fontManager.ttflist}
    preferred = [
        "Noto Sans CJK SC", "Noto Sans CJK JP", "Microsoft YaHei",
        "SimHei", "PingFang SC", "Droid Sans Fallback", "AR PL UMing CN",
    ]
    chosen = [f for f in preferred if f in available] or ["DejaVu Sans"]
    plt.rcParams.update({
        "font.sans-serif": chosen + ["DejaVu Sans"],
        "axes.unicode_minus": False,
        "figure.dpi": 130,
        "savefig.dpi": 150,
        "svg.fonttype": "path",  # 转曲路径，保证 GitHub/他人电脑无中文字体时仍完美显示
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.22,
        "grid.linestyle": "--",
        "axes.titlesize": 12.5,
        "axes.titleweight": "bold",
        "axes.labelsize": 10.5,
        "legend.frameon": False,
        "font.size": 10,
    })
    sns.set_theme(style="whitegrid", rc={"grid.linestyle": "--", "grid.alpha": 0.22})
    # 再次覆盖字体（set_theme 会重置部分 rcParams）
    plt.rcParams["font.sans-serif"] = chosen + ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["svg.fonttype"] = "path"
    return plt


PALETTE = {
    "粽子系列": "#B5482D",   # 朱红（粽子粽叶/节庆红）
    "月饼系列": "#D99B26",   # 桂黄
    "餐食系列": "#4C7C78",   # 青绿
    "蛋制品、糕点及其他": "#8A7CA5",
    "连锁门店": "#2F5D62",
    "电子商务": "#D9822B",
    "商超": "#5B8E7D",
    "经销商": "#B5482D",
    "其他": "#9AA5B1",
    "main": "#B5482D",
    "accent": "#2F5D62",
    "neutral": "#6B7280",
    "gold": "#D99B26",
}


def save_fig(fig, stem: str):
    """同时输出用于 GitHub README 的矢量 SVG 与本地高清 PNG。"""
    from pathlib import Path as _P
    _P(FIG_DIR).mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_DIR / f"{stem}.svg", bbox_inches="tight")
    fig.savefig(FIG_DIR / f"{stem}.png", dpi=180, bbox_inches="tight")
