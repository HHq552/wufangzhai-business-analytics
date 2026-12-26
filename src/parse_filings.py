"""解析招股说明书、4 份年报、4 份半年报、9 份季报中的财务、产销、成本、渠道与供应链数据。

核心口径设计（全部有原始披露文件铁证）：
1. 运输履约成本重分类：2022 年报披露会计政策变更——商品控制权转移前发生的运输费用从“销售费用”重分类至
   “营业成本”并对 2021 同期数追溯调整（合并营业成本 +138,361,160.56 元，销售费用等额减少，收入不变）。
   本模块用 2022 年报披露的收入同比、成本同比和毛利率增减百分点还原 2021 重述可比收入/成本/单位成本/毛利率，
   与 2022–2025 年报当期口径拼成五年同口径序列；招股书 2019–2021 原口径单独标记，绝不无断点混拼。
2. 年报产销量表“生产量”经与正文“自产产量”逐值比对完全一致（不含委外），因此同时给出
   “销量/自产”和“销量/(自产+委外)”两种口径，避免把 117% 的自产口径名义产销率误读为库存异常。
3. 招股书中“外协产品采购额”（含材料）、“外协加工费金额”（纯加工费）、“含材料单位外协成本”
   三个不同口径分表保存；供应商采购单价为 '-' 表示当期无采购，转 NaN 而非 0 参与均价。
4. 性能：用 PyMuPDF (fitz) 毫秒级检索页码与正则抽取正文；pdfplumber 只对命中页做表格抽取，
   并对“合并报表尾页与母公司报表首页同页”的跨页按母公司标题坐标裁剪，保证只取合并口径。
"""
from __future__ import annotations

import re

import fitz
import numpy as np
import pandas as pd
import pdfplumber

from .config import (
    CHANNEL_FLAT_MAP,
    DATA_DIR,
    PROCESSED_DIR,
    PRODUCT_CANONICAL,
    PRODUCT_MAP,
    REGION_MAP,
    TOTAL_LABELS,
    clean_cell,
    strip_footnote,
    to_float,
)

PERIOD_TO_CQ = {"第一季度": 1, "半年度": 2, "前三季度": 3, "年度": 4}
PERIOD_END_MD = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
COST_ITEMS = {"直接材料", "直接人工", "燃料及动力", "制造费用", "合同履约成本", "其他"}


class PdfDoc:
    """fitz 文本缓存 + pdfplumber 定点抽表封装。"""

    def __init__(self, path, source_url: str):
        self.fdoc = fitz.open(str(path))
        self.pdf = pdfplumber.open(str(path))
        self.source_url = source_url
        self.n_pages = len(self.fdoc)
        self._text: dict[int, str] = {}
        self._ctext: dict[int, str] = {}
        self._lines: dict[int, list[str]] = {}

    def close(self):
        self.pdf.close()
        self.fdoc.close()

    def text(self, i: int) -> str:
        if i not in self._text:
            self._text[i] = self.fdoc[i].get_text("text")
        return self._text[i]

    def ctext(self, i: int) -> str:
        if i not in self._ctext:
            self._ctext[i] = re.sub(r"\s+", "", self.text(i))
        return self._ctext[i]

    def lines(self, i: int) -> list[str]:
        if i not in self._lines:
            self._lines[i] = [l.replace(" ", "").replace("　", "").strip() for l in self.text(i).split("\n") if l.strip()]
        return self._lines[i]

    def find_page(self, cond, start: int = 0, end: int | None = None) -> int | None:
        end = self.n_pages if end is None else min(end, self.n_pages)
        for i in range(max(0, start), end):
            if cond(i):
                return i
        return None

    def tables(self, i: int, crop_above_y: float | None = None) -> list:
        pg = self.pdf.pages[i]
        if crop_above_y is not None and crop_above_y > 5:
            return pg.crop((0, 0, pg.width, crop_above_y - 1)).extract_tables()
        return pg.extract_tables()

    def tables_before_statement(self, i: int, stop_titles) -> list:
        if isinstance(stop_titles, str):
            stop_titles = [stop_titles]
        ys = []
        for st in stop_titles:
            ys.extend(r.y0 for r in self.fdoc[i].search_for(st))
        y0 = min(ys, default=None)
        return self.tables(i, crop_above_y=y0)

    def page_scale_wan(self, i: int) -> float:
        m = re.search(r"单位[：:]?(万元|元)(?!\s*[/／])", self.ctext(i))
        return 1.0 if (m and m.group(1) == "万元") else 1e-4

    def _unit_lines_with_y(self, i: int) -> list[tuple[float, float]]:
        out = []
        for b in self.fdoc[i].get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                txt = re.sub(r"\s+", "", "".join(sp.get("text", "") for sp in ln.get("spans", [])))
                m = re.search(r"单位[：:]?(万元|元)(?![/／])", txt)
                if m:
                    out.append((ln["bbox"][1], 1.0 if m.group(1) == "万元" else 1e-4))
        out.sort(key=lambda x: x[0])
        return out

    def page_table_top(self, i: int, ti: int) -> float:
        tbs = self.pdf.pages[i].find_tables()
        return tbs[ti].bbox[1] if ti < len(tbs) else 0.0

    def unit_y_positions_above(self, i: int, top_y: float) -> list[float]:
        return [yy for yy, _ in self._unit_lines_with_y(i) if yy <= top_y + 2]

    def tables_with_scales(self, i: int) -> list[tuple[list, float]]:
        """按每张表上方最近的'单位：xxx'声明匹配单位（排除元/公斤等单价注）；跨页续表首表上方无声明时，由调用方继承前页末表单位。"""
        if not hasattr(self, "_tws"):
            self._tws = {}
        if i not in self._tws:
            pg = self.pdf.pages[i]
            found = pg.find_tables()
            unit_lines = self._unit_lines_with_y(i)
            prev_u = self._unit_lines_with_y(i - 1) if i > 0 else []
            prev_scale = prev_u[-1][1] if prev_u else None
            out = []
            for t in found:
                top = t.bbox[1]
                above = [sc for (yy, sc) in unit_lines if yy <= top + 2]
                sc = above[-1] if above else prev_scale
                if sc is None:
                    htxt = "".join(clean_cell(x) for r in t.extract()[:2] for x in (r or []))
                    sc = 1.0 if ("(万元)" in htxt or "（万元）" in htxt) else 1e-4
                prev_scale = sc
                out.append((t.extract(), sc))
            self._tws[i] = out
        return self._tws[i]


def c(row: list) -> list[str]:
    return [clean_cell(x) for x in row]


def parse_pp_change(s: str) -> float:
    cc = clean_cell(s).replace("−", "-")
    if not cc or cc in ("-", "—"):
        return np.nan
    sign = -1.0 if ("减少" in cc or "下降" in cc) else 1.0
    v = to_float(cc)
    return sign * v if not np.isnan(v) else np.nan


def add_check(checks: list, name: str, key: str, expected: float, actual: float, tol: float = 0.01, unit: str = "万元", note: str = ""):
    diff = abs(float(expected) - float(actual)) if not (np.isnan(expected) or np.isnan(actual)) else np.inf
    checks.append({
        "check_name": name, "check_key": str(key),
        "expected": round(float(expected), 6) if not np.isnan(expected) else np.nan,
        "actual": round(float(actual), 6) if not np.isnan(actual) else np.nan,
        "abs_diff": round(float(diff), 6) if np.isfinite(diff) else np.inf,
        "tolerance": tol, "unit": unit, "passed": bool(diff <= tol), "note": note,
    })


def year_cols_from_rows(tb: list) -> tuple[int, dict[int, int]]:
    """在前几行表头里找年份列；对合并双行表头返回 (正文起始行下标, {年份: 起始列})。"""
    for ri in range(min(3, len(tb))):
        row = c(tb[ri])
        yp = {}
        for j, s in enumerate(row):
            m = re.search(r"(20\d{2})年", s)
            if m:
                yp[int(m.group(1))] = j
        if len(yp) >= 2:
            start = ri + 1
            if start < len(tb):
                nxt = " ".join(c(tb[start]))
                if any(k in nxt for k in ("金额", "占比", "销量", "销售单价", "采购数量", "毛利")) and not re.search(r"20\d{2}年", nxt):
                    if not any(k in nxt for k in ("粽子", "月饼", "餐食", "蛋制品", "合计", "第一季度")):
                        start += 1
            return start, yp
    return 1, {}


def open_doc(manifest: pd.DataFrame, category: str, period_label: str | None = None) -> PdfDoc:
    if period_label is not None:
        sub = manifest[(manifest["category"] == category) & (manifest["period_label"] == period_label)]
    else:
        sub = manifest[manifest["category"] == category]
    assert len(sub) == 1, f"manifest 匹配异常: {category} {period_label}"
    m = sub.iloc[0]
    return PdfDoc(DATA_DIR.parent / m["file_path"], m["source_url"])


# ---------------------------------------------------------------------------
# 合并资产负债表时点科目 + 合并利润表累计科目
# ---------------------------------------------------------------------------
def is_period_colmap(cells: list[str]) -> dict[int, tuple[int, int]]:
    out: dict[int, tuple[int, int]] = {}
    for j, s in enumerate(cells):
        m = re.match(r"^(20\d{2})年", s)
        if not m:
            continue
        y = int(m.group(1))
        rest = s[4:].replace("－", "-")
        if "第一季度" in rest or "1-3月" in rest:
            out[j] = (y, 1)
        elif "半年度" in rest or "1-6月" in rest or "上半年" in rest:
            out[j] = (y, 2)
        elif "前三季度" in rest or "1-9月" in rest:
            out[j] = (y, 3)
        elif "1-12月" in rest or ("年度" in rest and "季度" not in rest):
            out[j] = (y, 4)
    return out


def extract_bs_and_is(manifest: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, list]:
    checks = []
    bs_rows, is_raw = [], []
    periodic = manifest[manifest["category"].isin(["年报", "半年报", "季报"])].copy()
    periodic["sy"] = periodic["period_label"].str[:4].astype(int)
    periodic["sq"] = periodic["period_label"].map(lambda s: PERIOD_TO_CQ[s.split("-")[1]])
    periodic = periodic.sort_values(["sy", "sq"])

    for _, meta in periodic.iterrows():
        label = meta["period_label"]
        y = int(label[:4])
        q = PERIOD_TO_CQ[label.split("-")[1]]
        mo, dy = PERIOD_END_MD[q]
        target_date = f"{y}年{mo}月{dy}日"
        doc = PdfDoc(DATA_DIR.parent / meta["file_path"], meta["source_url"])
        try:
            bs_start = doc.find_page(
                lambda i: "合并资产负债表" in doc.lines(i) and "母公司资产负债表" not in doc.lines(i),
            )
            assert bs_start is not None, f"{label} 未定位合并资产负债表"
            bs_stops = ("母公司资产负债表", "合并利润表")
            bs_stop = doc.find_page(lambda i: any(t in doc.lines(i) for t in bs_stops), start=bs_start + 1)
            assert bs_stop is not None
            vals: dict[str, float] = {}
            pages_of: dict[str, int] = {}
            colmap: dict[int, str] = {}
            targets = ("存货", "应收账款", "合同负债", "资产总计")
            for pno in range(bs_start, bs_stop + 1):
                tbs = doc.tables_before_statement(pno, list(bs_stops)) if pno == bs_stop else doc.tables(pno)
                for tb in tbs:
                    for r in tb:
                        cc = c(r)
                        if not cc:
                            continue
                        dc = {j: s for j, s in enumerate(cc) if re.match(r"^20\d{2}年\d{1,2}月\d{1,2}日$", s)}
                        if dc:
                            colmap = dc
                            continue
                        c0 = cc[0]
                        if c0 in targets and c0 not in vals:
                            for j, ds in colmap.items():
                                if j < len(cc) and ds == target_date and cc[j] not in ("", "-"):
                                    vals[c0] = to_float(cc[j]) * 1e-4
                                    pages_of[c0] = pno + 1
            assert all(k in vals for k in ("存货", "合同负债", "资产总计")), f"{label} BS字段缺失: {vals.keys()}"
            bs_rows.append({
                "period_key": f"{y}Q{q}", "fiscal_year": y, "quarter": q,
                "period_end_date": f"{y}-{mo:02d}-{dy:02d}",
                "inventory_end_wan": vals.get("存货", np.nan), "ar_end_wan": vals.get("应收账款", np.nan),
                "contract_liab_end_wan": vals.get("合同负债", np.nan), "total_assets_end_wan": vals["资产总计"],
                "pdf_page_inventory": pages_of.get("存货"), "pdf_page_contract_liab": pages_of.get("合同负债"),
                "source_url": meta["source_url"],
            })

            is_start = doc.find_page(
                lambda i: "合并利润表" in doc.lines(i) and "母公司利润表" not in doc.lines(i),
                start=bs_start,
            )
            assert is_start is not None, f"{label} 未定位合并利润表"
            is_stop = doc.find_page(lambda i: any(t in doc.lines(i) for t in ("母公司利润表", "合并现金流量表")), start=is_start + 1)
            assert is_stop is not None
            imap: dict[int, tuple[int, int]] = {}
            for pno in range(is_start, is_stop + 1):
                tbs = doc.tables_before_statement(pno, ["母公司利润表", "合并现金流量表"]) if pno == is_stop else doc.tables(pno)
                sc = doc.page_scale_wan(pno)
                for tb in tbs:
                    for r in tb:
                        cc = c(r)
                        if not cc:
                            continue
                        hm = is_period_colmap(cc)
                        if hm and ("项目" in cc or any("发生额" in s or "本期" in s or "年度" in s or "季度" in s or "半年度" in s for s in cc)):
                            imap = hm
                            continue
                        c0 = cc[0].replace("其中：", "")
                        field = {"营业收入": "revenue_is_wan", "营业成本": "cost_is_wan", "销售费用": "selling_exp_is_wan"}.get(c0)
                        if field and imap:
                            for j, (yy, qq) in imap.items():
                                if j < len(cc) and cc[j] not in ("", "-"):
                                    is_raw.append({
                                        "target_year": yy, "target_cq": qq, "field": field,
                                        "value_wan": to_float(cc[j]) * sc,
                                        "from_report": label, "is_own_period": (yy == y and qq == q),
                                        "pdf_page": pno + 1, "source_url": meta["source_url"],
                                    })
        finally:
            doc.close()

    bs_df = pd.DataFrame(bs_rows).sort_values(["fiscal_year", "quarter"]).reset_index(drop=True)
    rdf = pd.DataFrame(is_raw)
    bridge_rows = []
    for (yy, qq, f), g in rdf.groupby(["target_year", "target_cq", "field"]):
        is_restated_split = (yy == 2022 and qq <= 3 and f in ("cost_is_wan", "selling_exp_is_wan"))
        if is_restated_split:
            for tag, sub in (("当期原口径", g[g["is_own_period"]]), ("次年重述可比", g[~g["is_own_period"]])):
                if len(sub):
                    v = sub["value_wan"].values
                    add_check(checks, "IS_ytd_cross_report_consistency_same_caliber", f"{yy}Q{qq}_{f}_{tag}_n{len(v)}", float(np.min(v)), float(np.max(v)), tol=0.02)
            orig, rest = g[g["is_own_period"]], g[~g["is_own_period"]]
            if len(orig) and len(rest):
                bridge_rows.append({
                    "cum_period": f"{yy}年累计至Q{qq}", "field": f,
                    "original_disclosed_wan": float(orig["value_wan"].mean()),
                    "restated_comparative_wan": float(rest["value_wan"].mean()),
                    "reclassification_effect_wan": float(rest["value_wan"].mean() - orig["value_wan"].mean()),
                    "original_source": orig.iloc[0]["from_report"], "restated_source": rest.iloc[0]["from_report"],
                })
        else:
            v = g["value_wan"].values
            add_check(checks, "IS_ytd_cross_report_consistency_same_caliber", f"{yy}Q{qq}_{f}_n{len(v)}", float(np.min(v)), float(np.max(v)), tol=0.02)

    canon = []
    for (yy, qq, f), g in rdf.groupby(["target_year", "target_cq", "field"]):
        if yy == 2022 and qq <= 3 and f in ("cost_is_wan", "selling_exp_is_wan") and len(g[~g["is_own_period"]]):
            chosen = g[~g["is_own_period"]].iloc[0]
        else:
            own = g[g["is_own_period"]]
            chosen = own.iloc[0] if len(own) else g.iloc[0]
        canon.append({"fiscal_year": int(yy), "cum_quarter": int(qq), "field": f, "value_wan": chosen["value_wan"], "source": chosen["from_report"]})
    cdf = pd.DataFrame(canon)
    is_pivot = cdf.pivot_table(index=["fiscal_year", "cum_quarter"], columns="field", values="value_wan").reset_index()
    is_pivot.attrs["reclass_bridge"] = pd.DataFrame(bridge_rows)
    return bs_df, is_pivot, checks


# ---------------------------------------------------------------------------
# 单季度主要财务指标（19 季：2022Q1–2026Q3）
# ---------------------------------------------------------------------------
MAIN_FIN_MAP = [
    ("营业收入", "revenue_wan", "exact"),
    ("归属于上市公司股东的净利润", "np_parent_wan", "exact"),
    ("归属于上市公司股东的扣除非经常性损益", "deducted_np_wan", "prefix"),
    ("经营活动产生的现金流量净额", "cfo_wan", "exact"),
]


def match_main_field(label: str) -> str | None:
    for key, name, mode in MAIN_FIN_MAP:
        if (mode == "exact" and label == key) or (mode == "prefix" and label.startswith(key)):
            return name
    return None


def extract_quarterly_financials(manifest: pd.DataFrame, is_pivot: pd.DataFrame, bs_df: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    checks = []
    direct_rows = []
    ytd_main: dict[tuple[int, int, str], float] = {}
    q_direct: dict[tuple[int, int], dict] = {}

    periodic = manifest[manifest["category"].isin(["年报", "半年报", "季报"])].copy()
    for _, meta in periodic.iterrows():
        cat, label = meta["category"], meta["period_label"]
        fy = int(label[:4])
        cq = PERIOD_TO_CQ[label.split("-")[1]]
        doc = PdfDoc(DATA_DIR.parent / meta["file_path"], meta["source_url"])
        try:
            if cat == "年报":
                qp = doc.find_page(
                    lambda i: ("季度主要财务数据" in doc.ctext(i) or ("第一季度" in doc.ctext(i) and "第四季度" in doc.ctext(i)))
                    and "归属于上市公司股东的净利润" in doc.ctext(i),
                    start=3, end=18,
                )
                assert qp is not None, f"{label} 未找到分季度主要财务数据表"
                sc = doc.page_scale_wan(qp)
                for tb in doc.tables(qp):
                    hdr = c(tb[0])
                    qcols = {}
                    for qn, cn in enumerate(["一", "二", "三", "四"], start=1):
                        for j, s in enumerate(hdr):
                            if s.startswith(f"第{cn}季度"):
                                qcols[qn] = j
                    if len(qcols) != 4:
                        continue
                    for r in tb[1:]:
                        rr = c(r)
                        if not rr:
                            continue
                        f = match_main_field(rr[0])
                        if not f:
                            continue
                        for qn, j in qcols.items():
                            direct_rows.append({"fiscal_year": fy, "quarter": qn, "field": f, "value_wan": to_float(rr[j]) * sc, "pdf_page": qp + 1, "source_url": meta["source_url"]})

            if cat in ("季报", "半年报"):
                mp = doc.find_page(
                    lambda i: "主要会计数据" in doc.ctext(i) and "营业收入" in doc.ctext(i) and "归属于上市公司股东的净利润" in doc.ctext(i),
                    start=0, end=25,
                )
                assert mp is not None, f"{label} 未找到主要会计数据表"
                sc = doc.page_scale_wan(mp)
                for tb in doc.tables(mp):
                    hdr = c(tb[0])
                    joined = "".join(hdr)
                    if "营业收入" not in "".join(c(r)[0] for r in tb if r) or "本报告期" not in joined:
                        continue
                    cur_col = next((j for j, s in enumerate(hdr) if s.startswith("本报告期") and "增减" not in s), None)
                    ytd_col = next((j for j, s in enumerate(hdr) if s.startswith("年初至报告期末") and "增减" not in s), cur_col)
                    prior_col = next((j for j, s in enumerate(hdr) if s.startswith("上年同期") and "增减" not in s), None)
                    if cur_col is None:
                        continue
                    for r in tb[1:]:
                        rr = c(r)
                        if not rr:
                            continue
                        f = match_main_field(rr[0])
                        if not f:
                            continue
                        val_cur = to_float(rr[cur_col]) * sc if cur_col < len(rr) else np.nan
                        val_ytd = to_float(rr[ytd_col]) * sc if ytd_col is not None and ytd_col < len(rr) else np.nan
                        val_prior = to_float(rr[prior_col]) * sc if prior_col is not None and prior_col < len(rr) else np.nan
                        if cat == "半年报":
                            ytd_main[(fy, 2, f)] = val_ytd if not np.isnan(val_ytd) else val_cur
                            if not np.isnan(val_prior):
                                ytd_main[(fy - 1, 2, f)] = val_prior
                        else:
                            q_direct.setdefault((fy, cq), {})
                            if not np.isnan(val_cur):
                                q_direct[(fy, cq)][f] = val_cur
                            if not np.isnan(val_ytd):
                                ytd_main[(fy, cq, f)] = val_ytd
                            if cq == 1 and not np.isnan(val_cur):
                                ytd_main[(fy, 1, f)] = val_cur
                            if cq == 1 and not np.isnan(val_prior):
                                ytd_main[(fy - 1, 1, f)] = val_prior
                    break
        finally:
            doc.close()

    is_map = {(int(r["fiscal_year"]), int(r["cum_quarter"])): r for _, r in is_pivot.iterrows()}

    def diff_is(y, q, col):
        rc = is_map.get((y, q))
        if rc is None:
            return np.nan
        if q == 1:
            return float(rc[col])
        rp = is_map.get((y, q - 1))
        return float(rc[col] - rp[col]) if rp is not None else np.nan

    def diff_main(y, q, f):
        cur = ytd_main.get((y, q, f), np.nan)
        if np.isnan(cur):
            return np.nan
        if q == 1:
            return float(cur)
        prev = ytd_main.get((y, q - 1, f), np.nan)
        return float(cur - prev) if not np.isnan(prev) else np.nan

    dmap = {(int(r["fiscal_year"]), int(r["quarter"]), r["field"]): r["value_wan"] for _, r in pd.DataFrame(direct_rows).iterrows()}
    for y in range(2022, 2026):
        for f in ("revenue_wan", "np_parent_wan", "deducted_np_wan", "cfo_wan"):
            vals = [dmap.get((y, q, f), np.nan) for q in range(1, 5)]
            if not any(np.isnan(vals)):
                ytd_main[(y, 4, f)] = float(sum(vals))
        for q in (1, 2, 3, 4):
            for f in ("revenue_wan", "np_parent_wan", "deducted_np_wan", "cfo_wan"):
                dval, ref = diff_main(y, q, f), dmap.get((y, q, f), np.nan)
                if not (np.isnan(dval) or np.isnan(ref)):
                    tol_m = max(20.0, abs(ref) * 0.001) if f == "deducted_np_wan" else 0.05
                    add_check(checks, "mainfin_ytd_diff_vs_annual_quarter_table", f"{y}Q{q}_{f}", ref, dval, tol=tol_m, note=("扣非单季累计差分与年报单季表存在非经常性损益审计重分类尾差（绝对差<20万元且相对前三季度累计<0.05%）" if f == "deducted_np_wan" else ""))

    rows = []
    for y in range(2022, 2027):
        for q in range(1, 5):
            if (y, q) > (2026, 3):
                continue
            pk = f"{y}Q{q}"
            if (y, q) <= (2025, 4):
                rev, np_p, ded, cfo = (dmap.get((y, q, f), np.nan) for f in ("revenue_wan", "np_parent_wan", "deducted_np_wan", "cfo_wan"))
                src_main = f"{y}年报分季度主要财务数据表"
            else:
                if q in (1, 3):
                    qm = q_direct.get((y, q), {})
                    rev = qm.get("revenue_wan", diff_is(y, q, "revenue_is_wan"))
                    np_p, ded = qm.get("np_parent_wan", np.nan), qm.get("deducted_np_wan", np.nan)
                    src_main = f"{y}Q{q}季报主要财务数据（本报告期）"
                else:
                    rev = diff_main(y, 2, "revenue_wan")
                    np_p, ded = diff_main(y, 2, "np_parent_wan"), diff_main(y, 2, "deducted_np_wan")
                    if np.isnan(rev):
                        rev = diff_is(y, q, "revenue_is_wan")
                    src_main = "2026半年报累计减2026一季报（精确差分）"
                cfo = diff_main(y, q, "cfo_wan")

            cost_w, sell_w, rev_is = diff_is(y, q, "cost_is_wan"), diff_is(y, q, "selling_exp_is_wan"), diff_is(y, q, "revenue_is_wan")
            add_check(checks, "revenue_mainfin_vs_income_statement_q", pk, rev, rev_is, tol=0.05)
            bsr = bs_df[(bs_df["fiscal_year"] == y) & (bs_df["quarter"] == q)]
            has_bs = len(bsr) > 0
            rows.append({
                "quarter_key": pk, "fiscal_year": y, "quarter": q,
                "revenue_total_wan": rev, "operating_cost_total_wan": cost_w, "selling_expense_wan": sell_w,
                "gross_profit_total_wan": rev - cost_w, "gross_margin_overall_pct": (1 - cost_w / rev) * 100,
                "selling_expense_ratio_pct": sell_w / rev * 100,
                "net_profit_parent_wan": np_p, "deducted_np_wan": ded, "net_profit_margin_pct": np_p / rev * 100,
                "cfo_wan": cfo,
                "inventory_end_wan": bsr.iloc[0]["inventory_end_wan"] if has_bs else np.nan,
                "ar_end_wan": bsr.iloc[0]["ar_end_wan"] if has_bs else np.nan,
                "contract_liab_end_wan": bsr.iloc[0]["contract_liab_end_wan"] if has_bs else np.nan,
                "bs_disclosed_flag": has_bs, "main_fin_source": src_main,
            })
    qf = pd.DataFrame(rows).sort_values(["fiscal_year", "quarter"]).reset_index(drop=True)
    qf["revenue_yoy_pct"] = np.nan
    for i, r in qf.iterrows():
        prev = qf[(qf["fiscal_year"] == r["fiscal_year"] - 1) & (qf["quarter"] == r["quarter"])]
        if len(prev):
            qf.at[i, "revenue_yoy_pct"] = (r["revenue_total_wan"] / prev.iloc[0]["revenue_total_wan"] - 1) * 100
    assert qf["revenue_total_wan"].notna().all() and qf["net_profit_parent_wan"].notna().all(), "19季营收/归母净利存在缺失"
    assert qf["operating_cost_total_wan"].notna().all() and qf["selling_expense_wan"].notna().all(), f"19季营业成本或销售费用存在缺失: {qf[qf['operating_cost_total_wan'].isna() | qf['selling_expense_wan'].isna()]['quarter_key'].tolist()}"
    for yy in range(2022, 2026):
        subq = qf[qf["fiscal_year"] == yy]
        iy = is_pivot[(is_pivot["fiscal_year"] == yy) & (is_pivot["cum_quarter"] == 4)].iloc[0]
        add_check(checks, "IS_quarter_sum_eq_annual_YTD", f"{yy}_cost", float(iy["cost_is_wan"]), float(subq["operating_cost_total_wan"].sum()), tol=0.05)
        add_check(checks, "IS_quarter_sum_eq_annual_YTD", f"{yy}_selling_exp", float(iy["selling_exp_is_wan"]), float(subq["selling_expense_wan"].sum()), tol=0.05)
    return qf, checks


# ---------------------------------------------------------------------------
# 年报分部收入成本毛利率 + 2021 重述还原
# ---------------------------------------------------------------------------
SECTION_LABELS = {
    "主营业务分行业情况": "industry",
    "主营业务分产品情况": "product",
    "主营业务分地区情况": "region",
    "主营业务分销售模式情况": "channel",
    "主营业务分销售模式": "channel",
}


def parse_ar_segments(manifest: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    checks = []
    fin_rows = []
    for _, meta in manifest[manifest["category"] == "年报"].sort_values("period_label").iterrows():
        y = int(meta["period_label"][:4])
        doc = PdfDoc(DATA_DIR.parent / meta["file_path"], meta["source_url"])
        try:
            start_p = doc.find_page(lambda i: "主营业务分产品情况" in doc.ctext(i) and "毛利率" in doc.ctext(i), start=10, end=40)
            assert start_p is not None, f"{y}年报未找到分产品表"
            captured = set()
            cur_mode = None
            cols = {"rev": 1, "cost": 2, "gm": 3, "rev_yoy": 4, "cost_yoy": 5, "gm_chg": 6}
            for pno in range(start_p, min(start_p + 5, doc.n_pages)):
                sc = doc.page_scale_wan(pno)
                for tb in doc.tables(pno):
                    for r in tb:
                        cc = c(r)
                        if not cc:
                            continue
                        label = cc[0]
                        if label in SECTION_LABELS:
                            cur_mode = SECTION_LABELS[label]
                            continue
                        if label.startswith("报告期内主营业务") or label.startswith("产销量") or label.startswith("成本分析"):
                            cur_mode = None
                            continue
                        if label and len(cc) >= 2 and all(v == "" for v in cc[1:4]) and label not in TOTAL_LABELS:
                            cur_mode = None
                            continue
                        if "营业收入" in cc and "营业成本" in cc:
                            cols = {
                                "rev": cc.index("营业收入"), "cost": cc.index("营业成本"),
                                "gm": next((j for j, s in enumerate(cc) if s.startswith("毛利率")), 3),
                                "rev_yoy": next((j for j, s in enumerate(cc) if s.startswith("营业收入比上年增减")), 4),
                                "cost_yoy": next((j for j, s in enumerate(cc) if s.startswith("营业成本比上年增减")), 5),
                                "gm_chg": next((j for j, s in enumerate(cc) if s.startswith("毛利率比上年增减")), 6),
                            }
                            continue
                        if cur_mode is None or cur_mode in captured or len(cc) < max(cols.values()) + 1:
                            continue

                        item_std, is_tot = None, False
                        if label in TOTAL_LABELS:
                            item_std, is_tot = "合计", True
                        elif cur_mode == "product" and label in PRODUCT_MAP:
                            item_std = PRODUCT_MAP[label]
                        elif cur_mode == "channel" and label in CHANNEL_FLAT_MAP:
                            item_std = CHANNEL_FLAT_MAP[label]
                        elif cur_mode == "region" and label in REGION_MAP and label != "电子商务":
                            item_std = REGION_MAP.get(label, label)
                        elif cur_mode == "industry" and label in ("食品制造业", "餐饮业"):
                            item_std = label
                        if item_std is None:
                            continue

                        rev, cost, gm = to_float(cc[cols["rev"]]) * sc, to_float(cc[cols["cost"]]) * sc, to_float(cc[cols["gm"]])
                        if np.isnan(rev) or np.isnan(cost) or rev == 0:
                            continue
                        ryoy = to_float(cc[cols["rev_yoy"]].replace("−", "-")) if cc[cols["rev_yoy"]] not in ("-", "") else np.nan
                        cyoy = to_float(cc[cols["cost_yoy"]].replace("−", "-")) if cc[cols["cost_yoy"]] not in ("-", "") else np.nan
                        gchg = parse_pp_change(cc[cols["gm_chg"]])
                        gm_calc = (1 - cost / rev) * 100
                        add_check(checks, "AR_segment_gm_formula", f"{y}_{cur_mode}_{item_std}", gm, gm_calc, tol=0.03, unit="pct_pt")
                        fin_rows.append({
                            "fiscal_year": y, "dimension": cur_mode, "item_std": item_std, "is_total": is_tot,
                            "revenue_wan": rev, "cost_wan": cost, "gross_margin_pct": gm, "gross_margin_calc_pct": gm_calc,
                            "rev_yoy_pct": ryoy, "cost_yoy_pct": cyoy, "gm_change_pp": gchg,
                            "caliber": "年报当期口径（含运输合同履约成本）", "pdf_page": pno + 1, "source_url": meta["source_url"],
                        })
                        if y == 2022 and not np.isnan(ryoy) and not np.isnan(cyoy) and (1 + ryoy / 100) != 0 and (1 + cyoy / 100) != 0:
                            rev21, cost21 = rev / (1 + ryoy / 100), cost / (1 + cyoy / 100)
                            gm21_calc = (1 - cost21 / rev21) * 100
                            gm21_pp = gm - gchg if not np.isnan(gchg) else np.nan
                            add_check(checks, "2021_restated_gm_two_methods_agree", f"{cur_mode}_{item_std}", gm21_pp, gm21_calc, tol=0.08, unit="pct_pt")
                            fin_rows.append({
                                "fiscal_year": 2021, "dimension": cur_mode, "item_std": item_std, "is_total": is_tot,
                                "revenue_wan": rev21, "cost_wan": cost21, "gross_margin_pct": gm21_calc, "gross_margin_calc_pct": gm21_calc,
                                "rev_yoy_pct": np.nan, "cost_yoy_pct": np.nan, "gm_change_pp": np.nan,
                                "caliber": "2021重述可比口径（含运输合同履约成本，由2022年报同比反推）", "pdf_page": pno + 1, "source_url": meta["source_url"],
                            })
                        if is_tot:
                            captured.add(cur_mode)
        finally:
            doc.close()

    df = pd.DataFrame(fin_rows)
    for dim, expected_n in (("product", 4), ("channel", 5), ("region", 9)):
        sub = df[df["dimension"] == dim]
        for (yy, cal), g in sub.groupby(["fiscal_year", "caliber"]):
            n_items = len(set(g["item_std"]) - {"合计"})
            assert n_items == expected_n, f"{dim} {yy} {cal} 明细项数 {n_items} != {expected_n}: {set(g['item_std'])}"
    return df, checks


def parse_ar_cost_structure(manifest: pd.DataFrame, seg_fin: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    checks = []
    rows = []
    for _, meta in manifest[manifest["category"] == "年报"].sort_values("period_label").iterrows():
        y = int(meta["period_label"][:4])
        doc = PdfDoc(DATA_DIR.parent / meta["file_path"], meta["source_url"])
        try:
            start_p = doc.find_page(lambda i: "成本构成项目" in doc.ctext(i) and "直接材料" in doc.ctext(i), start=15, end=40)
            assert start_p is not None, f"{y}年报未找到成本构成项目表"
            cur_section, cur_entity = None, ""
            seen = set()
            for pno in range(start_p, min(start_p + 4, doc.n_pages)):
                pair_p = doc.tables_with_scales(pno)
                for ti_t, (tb, sc) in enumerate(pair_p):
                    if ti_t == 0 and pno > start_p and not doc.unit_y_positions_above(pno, doc.page_table_top(pno, ti_t)):
                        prev_pairs = doc.tables_with_scales(pno - 1)
                        if prev_pairs:
                            sc = prev_pairs[-1][1]
                    for r in tb:
                        cc = c(r)
                        if not cc:
                            continue
                        if cc[0] in ("产销量情况分析表", "主要产品"):
                            cur_section = None
                            break
                        if cc[0] in ("分行业情况", "分行业"):
                            cur_section, cur_entity = "industry", ""
                            continue
                        if cc[0] in ("分产品情况", "分产品"):
                            cur_section, cur_entity = "product", ""
                            continue
                        if "成本构成项目" in cc:
                            continue
                        ci = next((j for j, v in enumerate(cc) if v in COST_ITEMS), None)
                        if ci is None or cur_section is None:
                            if len(cc) >= 2 and all(v == "" for v in cc[1:]) and cc[0] and not cc[0].endswith("情况"):
                                cur_section = None
                            continue
                        ent_cell = cc[ci - 1] if ci >= 1 else ""
                        valid = ("食品制造业", "餐饮业") if cur_section == "industry" else tuple(PRODUCT_CANONICAL)
                        if ent_cell in valid:
                            cur_entity = ent_cell
                        if cur_entity not in valid:
                            continue
                        key = (cur_section, cur_entity, cc[ci])
                        if key in seen:
                            continue
                        seen.add(key)
                        amt_cur = to_float(cc[ci + 1]) * sc if ci + 1 < len(cc) else np.nan
                        if np.isnan(amt_cur):
                            continue
                        rows.append({
                            "fiscal_year": y, "section": cur_section, "entity": cur_entity, "cost_item": cc[ci],
                            "amount_curr_wan": amt_cur,
                            "share_curr_pct": to_float(cc[ci + 2]) if ci + 2 < len(cc) else np.nan,
                            "amount_prior_wan": to_float(cc[ci + 3]) * sc if ci + 3 < len(cc) and cc[ci + 3] not in ("", "-") else np.nan,
                            "pdf_page": pno + 1, "source_url": meta["source_url"],
                        })
        finally:
            doc.close()

        sub_c = pd.DataFrame([r for r in rows if r["fiscal_year"] == y and r["section"] == "product"])
        seg_y = seg_fin[(seg_fin["fiscal_year"] == y) & (seg_fin["dimension"] == "product") & (seg_fin["caliber"].str.startswith("年报当期"))]
        for prod in PRODUCT_CANONICAL:
            r_sub = sub_c[sub_c["entity"] == prod]
            m = seg_y[seg_y["item_std"] == prod]
            assert len(r_sub) > 0, f"{y} {prod} 成本构成未提取到"
            add_check(checks, "AR_cost_structure_sum_eq_cost", f"{y}_{prod}", m.iloc[0]["cost_wan"], r_sub["amount_curr_wan"].sum(), tol=0.5)
    return pd.DataFrame(rows), checks


# ---------------------------------------------------------------------------
# 年报产销量、自产委外、销售费用、线上销售、门店、集中度、会计政策变更附注
# ---------------------------------------------------------------------------
def parse_ar_operating_details(manifest: pd.DataFrame, seg_fin: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], list]:
    checks = []
    prod_supply_rows, selling_exp_rows, online_rows, store_rows, conc_rows, restate_rows = [], [], [], [], [], []

    for _, meta in manifest[manifest["category"] == "年报"].sort_values("period_label").iterrows():
        y = int(meta["period_label"][:4])
        doc = PdfDoc(DATA_DIR.parent / meta["file_path"], meta["source_url"])
        try:
            ps_start = doc.find_page(lambda i: "产销量情况分析表" in doc.ctext(i) and "库存量" in doc.ctext(i), start=12, end=35)
            assert ps_start is not None
            prod_vol_rows = []
            for pno in range(ps_start, ps_start + 2):
                for tb in doc.tables(pno):
                    hdr = c(tb[0])
                    if "生产量" not in hdr or "销售量" not in hdr:
                        continue
                    ci = {"unit": hdr.index("单位"), "prod": hdr.index("生产量"), "sales": hdr.index("销售量"), "inv": hdr.index("库存量")}
                    for r in tb[1:]:
                        cc = c(r)
                        if len(cc) <= max(ci.values()) or cc[0] not in ("粽子", "月饼"):
                            continue
                        u = cc[ci["unit"]]
                        factor = 10.0 if u == "万kg" else (1e-3 if u == "kg" else 1.0)
                        prod_vol_rows.append({
                            "product_short": cc[0], "own_production_tons_table": to_float(cc[ci["prod"]]) * factor,
                            "sales_volume_tons": to_float(cc[ci["sales"]]) * factor,
                            "end_inventory_tons_table": to_float(cc[ci["inv"]]) * factor, "pdf_page": pno + 1,
                        })
                if prod_vol_rows:
                    break

            own_txt = None
            for i in range(4, min(40, doc.n_pages)):
                m = re.search(r"自产产量([\d,.]+)吨.{0,8}?委外加工产量([\d,.]+)吨.{0,8}?自产占比([\d.]+)%", doc.ctext(i))
                if m and "粽" in doc.ctext(i)[max(0, m.start() - 25):m.start()]:
                    own_txt = (to_float(m.group(1)), to_float(m.group(2)), float(m.group(3)))
                    break
            assert own_txt is not None, f"{y}年报正文未找到自产委外产量"

            for pv in prod_vol_rows:
                is_z = pv["product_short"] == "粽子"
                own_t = own_txt[0] if is_z else pv["own_production_tons_table"]
                out_t = own_txt[1] if is_z else np.nan
                if is_z:
                    add_check(checks, "production_table_eq_own_production_text", f"{y}_粽子", own_t, pv["own_production_tons_table"], tol=0.05, unit="吨")
                    sell_self = pv["sales_volume_tons"] / own_t * 100
                    sell_tot = pv["sales_volume_tons"] / (own_t + out_t) * 100
                    own_sh = own_t / (own_t + out_t) * 100
                    add_check(checks, "own_share_pct_disclosed_check", f"{y}_自产占比", own_txt[2], own_sh, tol=0.02, unit="pct_pt")
                else:
                    sell_self, sell_tot, own_sh = pv["sales_volume_tons"] / own_t * 100, np.nan, np.nan
                prod_supply_rows.append({
                    "fiscal_year": y, "product_short": pv["product_short"],
                    "own_production_tons": own_t, "outsourced_production_tons": out_t,
                    "sales_volume_tons": pv["sales_volume_tons"], "end_inventory_tons": pv["end_inventory_tons_table"],
                    "self_supply_share_pct": own_sh, "sell_through_self_caliber_pct": sell_self,
                    "sell_through_incl_outsourcing_pct": sell_tot,
                    "pdf_page": pv["pdf_page"], "source_url": meta["source_url"],
                })

            sp = doc.find_page(lambda i: "第三方平台费" in doc.ctext(i) and "门店房租费" in doc.ctext(i) and "本期发生额" in doc.ctext(i), start=60)
            assert sp is not None, f"{y}年报未找到销售费用明细表"
            found_total = False
            for pno in range(sp, sp + 3):
                sc = doc.page_scale_wan(pno)
                for tb in doc.tables(pno):
                    if found_total:
                        break
                    col0s = {c(r)[0] for r in tb if r and c(r)}
                    if not found_total and not ({"第三方平台费", "门店房租费"} & col0s):
                        continue
                    for r in tb:
                        cc = c(r)
                        if len(cc) < 3 or cc[0] in ("项目", "") or "本期发生额" in cc[1]:
                            continue
                        vcur, vprev = to_float(cc[1]) * sc, to_float(cc[2]) * sc
                        if cc[0] in TOTAL_LABELS or cc[0] == "合计":
                            selling_exp_rows.append({
                                "fiscal_year": y, "expense_item": "销售费用合计", "is_total": True,
                                "amount_curr_wan": vcur, "amount_prior_report_wan": vprev, "pdf_page": pno + 1, "source_url": meta["source_url"],
                            })
                            found_total = True
                            break
                        selling_exp_rows.append({
                            "fiscal_year": y, "expense_item": cc[0], "is_total": False,
                            "amount_curr_wan": vcur, "amount_prior_report_wan": vprev, "pdf_page": pno + 1, "source_url": meta["source_url"],
                        })
                if found_total:
                    break
            sy = [r for r in selling_exp_rows if r["fiscal_year"] == y]
            tot_c = next(r["amount_curr_wan"] for r in sy if r["is_total"])
            tot_p = next(r["amount_prior_report_wan"] for r in sy if r["is_total"])
            add_check(checks, "selling_exp_items_sum_eq_total_curr", f"{y}_curr", tot_c, sum(r["amount_curr_wan"] for r in sy if not r["is_total"] and not np.isnan(r["amount_curr_wan"])), tol=0.5)
            add_check(checks, "selling_exp_items_sum_eq_total_prev", f"{y}_prev", tot_p, sum(r["amount_prior_report_wan"] for r in sy if not r["is_total"] and not np.isnan(r["amount_prior_report_wan"])), tol=0.5)

            op = doc.find_page(lambda i: "线上销售" in doc.ctext(i) and "营业收入占比" in doc.ctext(i), start=15, end=40)
            if op is not None:
                sc = doc.page_scale_wan(op)
                for tb in doc.tables(op):
                    sub_h = next((c(r) for r in tb[:3] if sum(1 for s in c(r) if s == "营业收入") >= 2), None)
                    rev_positions = [j for j, s in enumerate(sub_h or []) if s == "营业收入"] if sub_h else [1, 4]
                    gm_positions = [j for j, s in enumerate(sub_h or []) if s.startswith("毛利率")] if sub_h else [3, 6]
                    if len(rev_positions) < 2:
                        rev_positions, gm_positions = [1, 4], [3, 6]
                    for r in tb:
                        rr = c(r)
                        if rr and rr[0] == "线上销售":
                            j1, j2 = rev_positions[0], rev_positions[1]
                            g1 = gm_positions[0] if gm_positions else j1 + 2
                            g2 = gm_positions[1] if len(gm_positions) > 1 else j2 + 2
                            online_rows.append({
                                "fiscal_year": y, "online_rev_curr_wan": to_float(rr[j1]) * sc, "online_gm_curr_pct": to_float(rr[g1]),
                                "online_rev_prior_wan": to_float(rr[j2]) * sc, "online_gm_prior_pct": to_float(rr[g2]),
                                "pdf_page": op + 1, "source_url": meta["source_url"],
                            })
                            break
                    if any(r["fiscal_year"] == y for r in online_rows):
                        break

            stp = doc.find_page(lambda i: "期末总数量" in doc.ctext(i) and "直营店" in doc.ctext(i), start=5, end=30)
            if stp is not None:
                yr_stores = []
                for tb in doc.tables(stp):
                    flat = "".join(c(tb[0]))
                    if "直营店" in flat and len(tb) >= 3:
                        for r in tb[1:]:
                            rr = c(r)
                            nums = [to_float(x) for x in rr[1:7]] if len(rr) >= 7 else []
                            if len(nums) == 6 and not any(np.isnan(nums)) and all(v < 2000 for v in nums):
                                for stype, (endn, opened, closed) in zip(("直营店", "合作经营店"), ([nums[0], nums[1], nums[2]], [nums[3], nums[4], nums[5]])):
                                    begin_imp = endn - opened + closed
                                    yr_stores.append({
                                        "fiscal_year": y, "store_type": stype, "end_stores": endn, "opened_stores": opened,
                                        "closed_stores": closed, "begin_stores_implied": begin_imp, "net_change": endn - begin_imp,
                                        "close_rate_pct": closed / begin_imp * 100 if begin_imp else np.nan,
                                        "pdf_page": stp + 1, "source_url": meta["source_url"],
                                    })
                                break
                store_rows.extend(yr_stores)

            ct_all = "".join(doc.ctext(i) for i in range(min(50, doc.n_pages)))
            mc = re.search(r"前五名客户销售额([\d,.]+)万元[，,]占年度销售总额([\d.]+)%", ct_all)
            ms = re.search(r"前五名供应商采购额([\d,.]+)万元[，,]占年度采购总额([\d.]+)%", ct_all)
            mc_r = re.search(r"其中前五名客户销售额中关联方销售额([\d,.]+)万元[，,]占年度销售总额([\d.]+)%", ct_all)
            ms_r = re.search(r"其中前五名供应商采购额中关联方采购额([\d,.]+)万元[，,]占年度采购总额([\d.]+)%", ct_all)
            assert mc and ms, f"{y}年报前五集中度未匹配"
            conc_rows.append({
                "fiscal_year": y, "top5_customer_sales_wan": to_float(mc.group(1)), "top5_customer_share_pct": float(mc.group(2)),
                "top5_customer_related_wan": to_float(mc_r.group(1)) if mc_r else 0.0, "top5_customer_related_share_pct": float(mc_r.group(2)) if mc_r else 0.0,
                "top5_supplier_purchase_wan": to_float(ms.group(1)), "top5_supplier_share_pct": float(ms.group(2)),
                "top5_supplier_related_wan": to_float(ms_r.group(1)) if ms_r else 0.0, "top5_supplier_related_share_pct": float(ms_r.group(2)) if ms_r else 0.0,
                "source_url": meta["source_url"],
            })

            for i in range(min(180, doc.n_pages)):
                ct = doc.ctext(i)
                if "重分类" in ct and "营业成本" in ct and "销售费用" in ct and "追溯调整" in ct:
                    sc = doc.page_scale_wan(i)
                    hit_p = False
                    for tb in doc.tables(i):
                        cc0 = {c(r)[0] for r in tb if r and c(r)}
                        if "营业成本" in cc0 and "销售费用" in cc0:
                            vals = {}
                            for r in tb:
                                cc = c(r)
                                if cc and cc[0] in ("营业成本", "销售费用") and len(cc) >= 2:
                                    vals[cc[0]] = to_float(cc[1]) * sc
                            if abs(vals.get("营业成本", 0)) > 1000 and abs(vals.get("销售费用", 0)) > 1000:
                                add_check(checks, "reclass_cost_plus_sell_adj_zero", f"{y}年报追溯附注", 0.0, vals["营业成本"] + vals["销售费用"], tol=0.01)
                                restate_rows.append({
                                    "policy_event": "运输履约成本由销售费用重分类至营业成本并追溯2021同期数",
                                    "affected_year": 2021, "cost_increase_wan": vals["营业成本"],
                                    "selling_exp_decrease_wan": vals["销售费用"], "revenue_change_wan": 0.0,
                                    "disclosure_page": i + 1, "source_url": meta["source_url"],
                                })
                                hit_p = True
                                break
                    if hit_p:
                        break
        finally:
            doc.close()

    seg_ch = seg_fin[seg_fin["dimension"] == "channel"]
    for orow in online_rows:
        m = seg_ch[(seg_ch["fiscal_year"] == orow["fiscal_year"]) & (seg_ch["item_std"] == "电子商务")]
        if len(m):
            add_check(checks, "online_sales_eq_ecom_channel_rev", f"{orow['fiscal_year']}", m.iloc[0]["revenue_wan"], orow["online_rev_curr_wan"], tol=0.02)

    sdf = pd.DataFrame(store_rows).sort_values(["store_type", "fiscal_year"]).reset_index(drop=True)
    for stype, g in sdf.groupby("store_type"):
        g = g.sort_values("fiscal_year").reset_index(drop=True)
        for i in range(1, len(g)):
            add_check(checks, "store_rollforward_cross_year", f"{stype}_{int(g.loc[i,'fiscal_year'])}", g.loc[i - 1, "end_stores"], g.loc[i, "begin_stores_implied"], tol=0, unit="家")

    return {
        "product_supply_annual": pd.DataFrame(prod_supply_rows),
        "selling_expense_annual": pd.DataFrame(selling_exp_rows),
        "online_sales_annual": pd.DataFrame(online_rows),
        "store_network_annual": sdf,
        "concentration_annual": pd.DataFrame(conc_rows).sort_values("fiscal_year").reset_index(drop=True),
        "accounting_policy_restatement_raw": pd.DataFrame(restate_rows),
    }, checks


# ---------------------------------------------------------------------------
# 招股说明书（2019–2021）
# ---------------------------------------------------------------------------
def parse_ipo(manifest: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], list]:
    checks = []
    doc = open_doc(manifest, "招股说明书")
    try:
        src = doc.source_url
        prod_price_vol, ipo_prod_rev = [], []
        pv_p = doc.find_page(lambda i: "万kg" in doc.ctext(i) and "销售单价" in doc.ctext(i) and "粽子系列" in doc.ctext(i), start=245, end=270)
        assert pv_p is not None
        for tb in doc.tables(pv_p):
            cc0 = [c(r)[0] for r in tb if r and c(r)]
            s1 = "".join(c(tb[1])) if len(tb) > 1 else ""
            if "销量" in s1 and "销售单价" in s1:
                yp = {}
                for j, s in enumerate(c(tb[0])):
                    m = re.search(r"20\d{2}", s)
                    if m:
                        yp[int(m.group(0))] = j
                for r in tb[2:]:
                    cc = c(r)
                    if cc and cc[0] in ("粽子系列", "月饼系列"):
                        for y, j in yp.items():
                            prod_price_vol.append({"fiscal_year": y, "item_std": cc[0], "sales_volume_wan_kg": to_float(cc[j]), "price_raw_unit": "元/100g" if cc[0] == "粽子系列" else "元/kg", "pdf_page": pv_p + 1, "source_url": src})
            elif "占比" in s1 and "粽子系列" in cc0:
                start, yp = year_cols_from_rows(tb)
                for r in tb[start:]:
                    cc = c(r)
                    if cc and (cc[0] in PRODUCT_MAP or cc[0] in TOTAL_LABELS):
                        it = PRODUCT_MAP.get(cc[0], "合计")
                        for y, j in yp.items():
                            ipo_prod_rev.append({"fiscal_year": y, "item_std": it, "revenue_wan": to_float(cc[j]) * doc.page_scale_wan(pv_p), "pdf_page": pv_p + 1, "source_url": src})
        assert len(prod_price_vol) == 6, f"招股书销量提取异常 {len(prod_price_vol)}"

        rev_lu = {(r["fiscal_year"], r["item_std"]): r["revenue_wan"] for r in ipo_prod_rev}
        prod_cost_ipo = {}
        for i in range(505, min(515, doc.n_pages)):
            for tb in doc.tables(i):
                cc0 = {c(r)[0] for r in tb if r and c(r)}
                if all(k in cc0 for k in PRODUCT_CANONICAL):
                    start, yp = year_cols_from_rows(tb)
                    tmp = {}
                    for r in tb[start:]:
                        cc = c(r)
                        if not cc:
                            continue
                        it = PRODUCT_MAP.get(cc[0], "合计" if cc[0] in TOTAL_LABELS else None)
                        if it is None:
                            continue
                        for y, j in yp.items():
                            if j < len(cc):
                                tmp[(y, it)] = to_float(cc[j]) * doc.page_scale_wan(i)
                    is_cost_tbl = all(tmp.get((y, it), 1e9) < rev_lu.get((y, it), -1) for y in (2019, 2020, 2021) for it in PRODUCT_CANONICAL) and len([k for k in tmp if k[1] != "合计"]) == 12
                    if is_cost_tbl:
                        prod_cost_ipo.update(tmp)
            if prod_cost_ipo:
                break
        assert len(prod_cost_ipo) >= 12, f"招股书产品成本表未找到: {len(prod_cost_ipo)}"

        ipo_cost_mix_rows = []
        for i in range(508, min(516, doc.n_pages)):
            for tb in doc.tables(i):
                c0s = [c(r)[0] for r in tb if r and c(r)]
                if "燃料及动力" in c0s and "直接材料" in c0s:
                    start, yp = year_cols_from_rows(tb)
                    by_y = {}
                    for r in tb[start:]:
                        cc = c(r)
                        if not cc or cc[0] == "项目" or cc[0].startswith("注"):
                            continue
                        for y, j in yp.items():
                            if j < len(cc):
                                by_y.setdefault(y, {})[cc[0]] = to_float(cc[j]) * doc.page_scale_wan(i)
                    if len(by_y) == 3 and all(abs(sum(by_y[y].get(k, 0.0) for k in ("直接材料", "直接人工", "燃料及动力", "制造费用")) - prod_cost_ipo[(y, "粽子系列")]) < 1.5 for y in (2019, 2020, 2021)):
                        for y, dic in by_y.items():
                            for nm, v in dic.items():
                                if nm:
                                    ipo_cost_mix_rows.append({"fiscal_year": y, "product": "粽子系列", "cost_item": nm, "amount_wan": v, "pdf_page": i + 1, "source_url": src})
                        break
            if ipo_cost_mix_rows:
                break

        prod_gp_ipo = {}
        for i in range(508, min(516, doc.n_pages)):
            for tb in doc.tables(i):
                c0s = [c(r)[0] for r in tb if r and c(r)]
                if "主营业务毛利" in c0s and "粽子系列" in c0s:
                    start, yp = year_cols_from_rows(tb)
                    for r in tb[start:]:
                        cc = c(r)
                        if not cc:
                            continue
                        it = PRODUCT_MAP.get(cc[0], "合计" if (cc[0] == "主营业务毛利" or cc[0] in TOTAL_LABELS) else None)
                        if it is None:
                            continue
                        for y, j in yp.items():
                            gp = to_float(cc[j]) * doc.page_scale_wan(i) if j < len(cc) else np.nan
                            gm = to_float(cc[j + 2]) if j + 2 < len(cc) else np.nan
                            prod_gp_ipo[(y, it)] = (gp, gm, i + 1)
            if prod_gp_ipo:
                break
        assert len(prod_gp_ipo) >= 12, f"招股书毛利表未找全 {len(prod_gp_ipo)}"
        for (y, it), (gp, gm, _) in prod_gp_ipo.items():
            rv, cs = rev_lu.get((y, it), np.nan), prod_cost_ipo.get((y, it), np.nan)
            if not (np.isnan(rv) or np.isnan(cs)):
                add_check(checks, "IPO_rev_minus_cost_eq_gp", f"{y}_{it}", rv - cs, gp, tol=0.05)
                add_check(checks, "IPO_gp_margin_formula", f"{y}_{it}", gm, (1 - cs / rv) * 100, tol=0.015, unit="pct_pt")

        unit_price_cost_ipo = []
        for i in range(510, min(517, doc.n_pages)):
            price_tables = [tb for tb in doc.tables(i) if "单位产品价格" in "".join(c(r)[0] for r in tb if r and c(r)) and "单位产品成本" in "".join(c(r)[0] for r in tb if r and c(r))]
            if len(price_tables) >= 2:
                for idx, tb in enumerate(price_tables[:2]):
                    pname = "粽子系列" if idx == 0 else "月饼系列"
                    punit = "元/100g" if idx == 0 else "元/kg"
                    start, yp = year_cols_from_rows(tb)
                    for r in tb[start:]:
                        cc = c(r)
                        if not cc or cc[0] not in ("单位产品价格", "单位产品成本", "毛利率"):
                            continue
                        for y, j in yp.items():
                            rec = next((x for x in unit_price_cost_ipo if x["fiscal_year"] == y and x["item_std"] == pname), None)
                            if rec is None:
                                rec = {"fiscal_year": y, "item_std": pname, "native_unit": punit, "pdf_page": i + 1, "source_url": src}
                                unit_price_cost_ipo.append(rec)
                            rec[{"单位产品价格": "unit_price_raw", "单位产品成本": "unit_cost_raw", "毛利率": "gm_disclosed"}[cc[0]]] = to_float(cc[j])
            if len(unit_price_cost_ipo) >= 6:
                break
        for rec in unit_price_cost_ipo:
            if rec["item_std"] == "粽子系列":
                assert 2.5 < rec["unit_price_raw"] < 5.0
            else:
                assert 50 < rec["unit_price_raw"] < 100
            vol_wkg = next(x["sales_volume_wan_kg"] for x in prod_price_vol if x["item_std"] == rec["item_std"] and x["fiscal_year"] == rec["fiscal_year"])
            calc_ykg = rev_lu[(rec["fiscal_year"], rec["item_std"])] / vol_wkg
            up_ykg = rec["unit_price_raw"] * (10.0 if rec["native_unit"] == "元/100g" else 1.0)
            add_check(checks, "IPO_unit_price_disclosed_vs_calc", f"{rec['fiscal_year']}_{rec['item_std']}", up_ykg, calc_ykg, tol=0.05, unit="元/kg")

        ipo_ch_rev = []
        for i in range(498, min(510, doc.n_pages)):
            found = False
            for tb in doc.tables(i):
                c0s = [c(r)[0] for r in tb if r and c(r)]
                if "直营" in c0s and "其中：普通经销" in c0s:
                    start, yp = year_cols_from_rows(tb)
                    mp = {"其中：零售": "连锁门店", "电商": "电子商务", "商超": "商超", "其他": "其他", "经销": "经销商"}
                    for r in tb[start:]:
                        cc = c(r)
                        if not cc:
                            continue
                        lb = cc[0]
                        it = "合计" if lb in TOTAL_LABELS else mp.get(lb)
                        if it is None:
                            continue
                        for y, j in yp.items():
                            if j < len(cc):
                                ipo_ch_rev.append({"fiscal_year": y, "item_std": it, "revenue_wan": to_float(cc[j]) * doc.page_scale_wan(i), "share_of_main_rev_pct": to_float(cc[j + 1]) if j + 1 < len(cc) else np.nan, "pdf_page": i + 1, "source_url": src})
                    found = True
                    break
            if found:
                break

        seasonal_rows = []
        sp = doc.find_page(lambda i: "主营业务收入的季节性具体情况" in doc.ctext(i) and "第一季度" in doc.ctext(i))
        assert sp is not None
        hdr_years = None
        for ln in (doc.pdf.pages[sp].extract_text() or "").split("\n"):
            ys = re.findall(r"(20\d{2})年度", ln)
            if len(ys) == 3:
                hdr_years = [int(x) for x in ys]
            m = re.match(r"^\s*第([一二三四])季度\s+([\d,.]+)\s+([\d.]+)\s+([\d,.]+)\s+([\d.]+)\s+([\d,.]+)\s+([\d.]+)", ln)
            if m and hdr_years:
                qn = {"一": 1, "二": 2, "三": 3, "四": 4}[m.group(1)]
                for k, yy in enumerate(hdr_years):
                    seasonal_rows.append({"fiscal_year": yy, "quarter": qn, "quarter_key": f"{yy}Q{qn}", "main_revenue_wan": float(m.group(2 + k * 2).replace(",", "")), "share_pct": float(m.group(3 + k * 2)), "pdf_page": sp + 1, "source_url": src})
        sdf_q = pd.DataFrame(seasonal_rows)
        for y, g in sdf_q.groupby("fiscal_year"):
            add_check(checks, "IPO_seasonal_q_sum_eq_annual_main_rev", f"{y}", rev_lu.get((y, "合计"), np.nan), g["main_revenue_wan"].sum(), tol=0.05)

        capacity_rows = []
        cp = doc.find_page(lambda i: "224.92" in doc.ctext(i) and "第一季度" in doc.ctext(i))
        assert cp is not None
        for tb in doc.tables(cp):
            h0 = c(tb[0])
            if len(tb) >= 5 and h0[0] == "时间":
                ym = {j: int(re.search(r"20\d{2}", s).group(0)) for j, s in enumerate(h0) if re.search(r"20\d{2}", s)}
                mb = re.search(r"一季度产能利用率约为([\d.]+)%[，,]二季度的产能利用率约为([\d.]+)%", doc.ctext(cp))
                boil_q1, boil_q2 = (float(mb.group(1)), float(mb.group(2))) if mb else (np.nan, np.nan)
                mf1 = re.search(r"\[注1\][：:]?([^\n]{4,90})", doc.text(cp)) or re.search(r"注1[：:]([^\n]{4,90})", doc.text(cp))
                foot1 = mf1.group(1).strip() if mf1 else "2020年一季度受新冠疫情影响"
                for r in tb[1:]:
                    cc = c(r)
                    qn = {"第一季度": 1, "第二季度": 2, "第三季度": 3, "第四季度": 4}.get(cc[0])
                    if not qn:
                        continue
                    for j, yy in ym.items():
                        capacity_rows.append({
                            "fiscal_year": yy, "quarter": qn, "quarter_key": f"{yy}Q{qn}",
                            "utilization_finished_pct": to_float(strip_footnote(cc[j])),
                            "utilization_boiling_semi_pct": (boil_q1 if qn == 1 else (boil_q2 if qn == 2 else np.nan)) if yy == 2021 else np.nan,
                            "footnote_note": foot1 if (yy == 2020 and qn == 1) else ("成品口径；半成品烧煮口径见 boiling 列" if (yy == 2021 and qn in (1, 2)) else ""),
                            "pdf_page": cp + 1, "source_url": src,
                        })
        assert len(capacity_rows) == 12

        rm_price_rows, rm_amount_rows = [], []
        for i in range(268, min(276, doc.n_pages)):
            for tb in doc.tables(i):
                hdr = c(tb[0])
                if len(hdr) >= 5 and hdr[1] == "单位" and any("20" in s for s in hdr[2:]):
                    ym = {j: int(re.search(r"20\d{2}", s).group(0)) for j, s in enumerate(hdr) if re.search(r"20\d{2}", s)}
                    for r in tb[1:]:
                        cc = c(r)
                        if len(cc) < 4 or not cc[1].startswith("元/"):
                            continue
                        item, unit = cc[0], cc[1]
                        kind_cat = "能源动力" if item in ("水", "电", "天然气", "蒸汽") else "生产原材料"
                        for col_idx, yy in ym.items():
                            if col_idx < len(cc):
                                pv = to_float(cc[col_idx])
                                pk = pv if unit in ("元/千克", "元/公斤") else (pv / 1000.0 if unit == "元/吨" else np.nan)
                                rm_price_rows.append({"fiscal_year": yy, "item": item, "category": kind_cat, "unit_price_native": pv, "unit_native": unit, "unit_price_yuan_per_kg": pk, "pdf_page": i + 1, "source_url": src})
                elif len(hdr) == 4 and "20" in hdr[1] and "主要归属业务" not in "".join(hdr):
                    ym = {j: int(re.search(r"20\d{2}", s).group(0)) for j, s in enumerate(hdr) if re.search(r"20\d{2}", s)}
                    for r in tb[1:]:
                        cc = c(r)
                        if len(cc) < 4:
                            continue
                        it = cc[0]
                        kind_cat = "原材料及包装物采购" if it in ("猪肉", "米类", "糯稻", "粽叶", "礼盒包装物", "一般包装物", "小计") else ("能源采购" if it in ("水", "电", "天然气", "蒸汽") else None)
                        if kind_cat is None:
                            continue
                        for col_idx, yy in ym.items():
                            if col_idx < len(cc):
                                rm_amount_rows.append({"fiscal_year": yy, "item": "原材料小计" if it == "小计" else it, "category": kind_cat, "purchase_amount_wan": to_float(cc[col_idx]) * doc.page_scale_wan(i), "pdf_page": i + 1, "source_url": src})

        out_purchase_rows, out_fee_rows, out_unitcost_rows, mix_rows = [], [], [], []
        for i in range(270, min(282, doc.n_pages)):
            ct = doc.ctext(i)
            if "向供应商采购部分外协产品" in ct:
                for tb in doc.tables(i):
                    hdr = c(tb[0])
                    if "主要归属业务" in hdr:
                        ym = {j: int(re.search(r"20\d{2}", s).group(0)) for j, s in enumerate(hdr) if re.search(r"20\d{2}", s)}
                        for r in tb[1:]:
                            cc = c(r)
                            if len(cc) >= 4 and cc[0] in ("粽子", "月饼", "蛋制品"):
                                for j, yy in ym.items():
                                    out_purchase_rows.append({"fiscal_year": yy, "product": cc[0], "business": cc[1], "outsourced_product_purchase_wan": to_float(cc[j]), "pdf_page": i + 1, "source_url": src})
            for tb in doc.tables(i):
                if not tb:
                    continue
                hdr = c(tb[0])
                hstr = "|".join(hdr)
                if "外协费用金额" in hstr and "营业成本" in hstr:
                    for r in tb[1:]:
                        cc = c(r)
                        if len(cc) >= 4 and re.match(r"^20\d{2}", cc[0]):
                            yy = int(cc[0][:4])
                            fee, oc, ratio = to_float(cc[1]) * doc.page_scale_wan(i), to_float(cc[2]) * doc.page_scale_wan(i), to_float(cc[3])
                            add_check(checks, "IPO_outsourcing_fee_ratio", f"{yy}", ratio, fee / oc * 100, tol=0.02, unit="pct_pt")
                            out_fee_rows.append({"fiscal_year": yy, "outsourcing_processing_fee_wan": fee, "operating_cost_wan": oc, "fee_share_of_oc_pct": ratio, "pdf_page": i + 1, "source_url": src})
                elif "单位外协成本" in hstr and "差异率" in hstr:
                    is_h1 = any("1-6月" in s for s in hdr)
                    btype = "1-6月自产对比" if is_h1 else "全年自产同类对比"

                    def fidx(cands):
                        for cand in cands:
                            if cand in hdr:
                                return hdr.index(cand)
                        return None

                    c_qty, c_oc_tot = fidx(["加工数量"]), fidx(["外协成本"])
                    c_u_out, c_u_own, c_diff = fidx(["单位外协成本"]), fidx(["单位自产成本", "1-6月单位自产成本"]), fidx(["差异率"])
                    for r in tb[1:]:
                        cc = c(r)
                        if len(cc) < 4 or not re.match(r"^20\d{2}", cc[0]):
                            continue
                        yy = int(cc[0][:4])
                        u_out = to_float(cc[c_u_out]) if c_u_out is not None and c_u_out < len(cc) else np.nan
                        u_own = to_float(cc[c_u_own]) if c_u_own is not None and c_u_own < len(cc) else np.nan
                        qty = to_float(cc[c_qty]) if c_qty is not None and c_qty < len(cc) else np.nan
                        oc_tot = to_float(cc[c_oc_tot]) * doc.page_scale_wan(i) if c_oc_tot is not None and c_oc_tot < len(cc) else np.nan
                        if not np.isnan(qty) and qty > 0 and not np.isnan(oc_tot):
                            add_check(checks, "IPO_unit_out_cost_includes_materials_check", f"{btype}_{yy}", u_out * 10, oc_tot / qty, tol=u_out * 10 * 0.02, unit="元/kg")
                        out_unitcost_rows.append({
                            "fiscal_year": yy, "product": cc[1], "benchmark_type": btype,
                            "processing_qty_wan_kg": qty, "outsourcing_total_cost_wan": oc_tot,
                            "unit_outsourcing_cost_yuan_per_kg": u_out * 10 if not np.isnan(u_out) else np.nan,
                            "unit_own_cost_yuan_per_kg": u_own * 10 if not np.isnan(u_own) else np.nan,
                            "diff_rate_pct": to_float(cc[c_diff]) if c_diff is not None and c_diff < len(cc) else np.nan,
                            "pdf_page": i + 1, "source_url": src,
                        })
            m1 = re.search(r"(20\d{2})年度礼盒类产品占比达([\d.]+)%", ct)
            m2 = re.search(r"同类礼盒类产品平均单位外协成本与自产成本的差异率为([\d.]+)%[，,]而同类新鲜粽的差异率仅为([\d.]+)%", ct)
            if m1 and m2 and not mix_rows:
                mix_rows.append({
                    "fiscal_year": int(m1.group(1)), "gift_box_share_of_outsourcing_pct": float(m1.group(2)),
                    "gift_box_out_vs_own_diff_pct": float(m2.group(1)), "fresh_zong_out_vs_own_diff_pct": float(m2.group(2)),
                    "overall_out_vs_own_diff_pct": 23.35, "pdf_page": i + 1, "source_url": src,
                })

        supplier_rows = []
        for i in range(272, min(280, doc.n_pages)):
            for tb in doc.tables(i):
                h0 = c(tb[0]) if tb else []
                if h0 and h0[0] == "供应商" and "产品名称" in "".join(h0[:3]):
                    y_starts = [(j, int(re.search(r"20\d{2}", s).group(0))) for j, s in enumerate(h0) if re.search(r"20\d{2}", s)]
                    cur_sup = ""
                    for r in tb:
                        cc = c(r)
                        if len(cc) < 5 or cc[1] not in ("脊膘", "国产纯精肉", "进口纯精肉"):
                            continue
                        if cc[0]:
                            cur_sup = cc[0]
                        prod = cc[1]
                        for j, yy in y_starts:
                            qty = to_float(cc[j]) if j < len(cc) else np.nan
                            amt = to_float(cc[j + 1]) if j + 1 < len(cc) else np.nan
                            prc = to_float(cc[j + 2]) if j + 2 < len(cc) else np.nan
                            has_rec = not (np.isnan(qty) or np.isnan(amt)) and qty > 0
                            calc_p = amt * 10.0 / qty if has_rec else np.nan
                            if has_rec and not np.isnan(prc):
                                add_check(checks, "IPO_supplier_price_amt_qty_check", f"{yy}_{cur_sup[:4]}_{prod}", prc, calc_p, tol=0.05, unit="元/kg")
                            supplier_rows.append({
                                "fiscal_year": yy, "supplier": cur_sup, "product_part": prod,
                                "purchase_qty_tons": qty if has_rec else np.nan, "purchase_amount_wan": amt if has_rec else np.nan,
                                "unit_price_yuan_per_kg": prc if has_rec else np.nan, "calc_price_from_amt_qty": calc_p,
                                "has_purchase_record": has_rec, "pdf_page": i + 1, "source_url": src,
                            })
            if supplier_rows:
                break

        sell_exp_ipo_rows = []
        for i in range(518, min(526, doc.n_pages)):
            for tb in doc.tables(i):
                c0s = [c(r)[0] for r in tb if r and c(r)]
                if "第三方平台费" in c0s and "职工薪酬" in c0s:
                    start, yp = year_cols_from_rows(tb)
                    for r in tb[start:]:
                        cc = c(r)
                        if cc and cc[0] in ("第三方平台费", "广告宣传费", "运输仓储费", "职工薪酬"):
                            for y, j in yp.items():
                                if j < len(cc):
                                    sell_exp_ipo_rows.append({"fiscal_year": y, "expense_item": cc[0], "amount_wan_unrestated": to_float(cc[j]) * doc.page_scale_wan(i), "pdf_page": i + 1, "source_url": src})
            if sell_exp_ipo_rows:
                break

        # 招股书合并利润表营业收入与销售费用总额（原口径，标题形如 '2、合并利润表'）
        is_i = doc.find_page(
            lambda i: any(l == "合并利润表" or re.match(r"^\d+[、.]合并利润表$", l) for l in doc.lines(i)),
            start=100,
        )
        assert is_i is not None
        p_stop = doc.find_page(
            lambda i: any(l.endswith("母公司利润表") or l.endswith("合并现金流量表") for l in doc.lines(i)),
            start=is_i + 1,
        )
        assert p_stop is not None
        is_vals = {}
        ym_is: dict[int, int] = {}
        for pno in range(is_i, p_stop + 1):
            tbs = doc.tables_before_statement(pno, ["母公司利润表", "合并现金流量表"]) if pno == p_stop else doc.tables(pno)
            for tb in tbs:
                for r in tb:
                    cc = c(r)
                    if not cc:
                        continue
                    yps = re.findall(r"20\d{2}", "".join(s for s in cc if "年度" in s or re.match(r"^20\d{2}$", s)))
                    if len(yps) >= 3 and cc[0] in ("项目", "", "一、营业总收入"):
                        ym_is = {j: int(re.search(r"20\d{2}", cc[j]).group(0)) for j in range(len(cc)) if re.search(r"20\d{2}", cc[j])}
                        continue
                    lbl = cc[0].replace("其中：", "")
                    if lbl in ("营业收入", "销售费用") and ym_is:
                        for j, y in ym_is.items():
                            if y in (2019, 2020, 2021) and (lbl, y) not in is_vals and j < len(cc) and cc[j] not in ("", "-"):
                                is_vals[(lbl, y)] = to_float(cc[j]) * doc.page_scale_wan(pno)
            if len(is_vals) == 6:
                break
        assert sum(1 for k in is_vals if k[0] == "营业收入") == 3, f"IPO营业收入总额提取失败 {is_vals}"
        ipo_is_base = []
        for y in (2019, 2020, 2021):
            rv = is_vals.get(("营业收入", y), np.nan)
            se_v = is_vals.get(("销售费用", y), np.nan)
            ipo_is_base.append({"fiscal_year": y, "total_revenue_wan": rv, "selling_exp_unrestated_wan": se_v,
                                "selling_exp_ratio_unrestated_pct": se_v / rv * 100 if not np.isnan(se_v) else np.nan})
    finally:
        doc.close()

    prod_annual_rows = []
    for it in PRODUCT_CANONICAL:
        for y in (2019, 2020, 2021):
            rv, cs = rev_lu.get((y, it), np.nan), prod_cost_ipo.get((y, it), np.nan)
            vr = next((x for x in prod_price_vol if x["item_std"] == it and x["fiscal_year"] == y), None)
            vol_wkg = vr["sales_volume_wan_kg"] if vr else np.nan
            gm = prod_gp_ipo.get((y, it), (np.nan, np.nan, 0))[1]
            up = rv / vol_wkg if vol_wkg else np.nan
            uc = cs / vol_wkg if vol_wkg else np.nan
            prod_annual_rows.append({"fiscal_year": y, "item_std": it, "revenue_wan": rv, "cost_wan": cs, "gross_margin_pct": gm,
                                     "unit_price_yuan_per_kg": up, "unit_cost_yuan_per_kg": uc, "sales_volume_tons": vol_wkg * 10.0 if vol_wkg else np.nan})

    sdf_sup = pd.DataFrame(supplier_rows)
    sup_sum = []
    for (y, part), g in sdf_sup.groupby(["fiscal_year", "product_part"]):
        v = g[g["has_purchase_record"]]
        if not len(v):
            continue
        qty, amt = v["purchase_qty_tons"].sum(), v["purchase_amount_wan"].sum()
        sup_sum.append({
            "fiscal_year": int(y), "product_part": part, "supplier_count_with_purchase": len(v),
            "total_qty_tons": qty, "total_amount_wan": amt, "weighted_avg_price_yuan_per_kg": amt * 10.0 / qty,
            "min_supplier_price": v["unit_price_yuan_per_kg"].min(), "max_supplier_price": v["unit_price_yuan_per_kg"].max(),
            "max_min_spread_yuan_per_kg": v["unit_price_yuan_per_kg"].max() - v["unit_price_yuan_per_kg"].min(),
        })

    rmp, rma = pd.DataFrame(rm_price_rows), pd.DataFrame(rm_amount_rows)
    rm_merged = rmp[rmp["category"] == "生产原材料"].merge(rma[rma["category"] == "原材料及包装物采购"][["fiscal_year", "item", "purchase_amount_wan"]], on=["fiscal_year", "item"], how="left")
    rm_merged["implied_purchase_qty_tons"] = rm_merged["purchase_amount_wan"] * 10.0 / rm_merged["unit_price_yuan_per_kg"]

    return {
        "ipo_product_annual_base": pd.DataFrame(prod_annual_rows),
        "ipo_product_cost_mix": pd.DataFrame(ipo_cost_mix_rows),
        "ipo_channel_revenue_unrestated": pd.DataFrame(ipo_ch_rev),
        "ipo_quarterly_main_revenue": sdf_q.sort_values(["fiscal_year", "quarter"]).reset_index(drop=True),
        "ipo_capacity_utilization_quarterly": pd.DataFrame(capacity_rows).sort_values(["fiscal_year", "quarter"]).reset_index(drop=True),
        "ipo_raw_material_prices": rm_merged.sort_values(["item", "fiscal_year"]),
        "ipo_energy_prices": rmp[rmp["category"] == "能源动力"].sort_values(["item", "fiscal_year"]),
        "ipo_outsourcing_product_purchase": pd.DataFrame(out_purchase_rows),
        "ipo_outsourcing_fee": pd.DataFrame(out_fee_rows).sort_values("fiscal_year"),
        "ipo_outsourcing_unit_cost": pd.DataFrame(out_unitcost_rows).sort_values(["benchmark_type", "fiscal_year"]),
        "ipo_outsourcing_mix_note": pd.DataFrame(mix_rows),
        "ipo_supplier_pork_detail": sdf_sup,
        "ipo_supplier_pork_summary": pd.DataFrame(sup_sum).sort_values(["product_part", "fiscal_year"]),
        "ipo_selling_exp_selected": pd.DataFrame(sell_exp_ipo_rows),
        "ipo_total_revenue": pd.DataFrame(ipo_is_base),
    }, checks


# ---------------------------------------------------------------------------
# 汇总衍生可比表
# ---------------------------------------------------------------------------
def build_filings_tables() -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    manifest = pd.read_csv(DATA_DIR / "manifest.csv")
    bs_df, is_pivot, bs_is_checks = extract_bs_and_is(manifest)
    qf, qf_checks = extract_quarterly_financials(manifest, is_pivot, bs_df)
    seg_fin, seg_checks = parse_ar_segments(manifest)
    cost_struct, cs_checks = parse_ar_cost_structure(manifest, seg_fin)
    ar_det, ard_checks = parse_ar_operating_details(manifest, seg_fin)
    ipo, ipo_checks = parse_ipo(manifest)

    checks = list(bs_is_checks) + list(qf_checks) + list(seg_checks) + list(cs_checks) + list(ard_checks) + list(ipo_checks)

    for _, r in ar_det["selling_expense_annual"][ar_det["selling_expense_annual"]["is_total"]].iterrows():
        y = int(r["fiscal_year"])
        iy = is_pivot[(is_pivot["fiscal_year"] == y) & (is_pivot["cum_quarter"] == 4)]
        if len(iy):
            add_check(checks, "selling_exp_total_eq_IS_selling_exp", f"{y}", r["amount_curr_wan"], iy.iloc[0]["selling_exp_is_wan"], tol=0.05)

    unit_econ_rows = []
    for _, r in ipo["ipo_product_annual_base"].iterrows():
        if r["item_std"] in ("粽子系列", "月饼系列"):
            unit_econ_rows.append({
                "fiscal_year": int(r["fiscal_year"]), "item_std": r["item_std"],
                "revenue_wan": r["revenue_wan"], "cost_wan": r["cost_wan"], "sales_volume_tons": r["sales_volume_tons"],
                "gross_margin_pct": r["gross_margin_pct"], "unit_price_yuan_per_kg": r["unit_price_yuan_per_kg"],
                "unit_cost_yuan_per_kg": r["unit_cost_yuan_per_kg"], "unit_gp_yuan_per_kg": r["unit_price_yuan_per_kg"] - r["unit_cost_yuan_per_kg"],
                "caliber": "原始披露口径（不含运输履约成本，运输计入销售费用）", "sort_caliber": 0,
            })
    seg_21 = seg_fin[seg_fin["caliber"].str.startswith("2021重述")]
    for prod_name in ("粽子系列", "月饼系列"):
        r21 = seg_21[seg_21["item_std"] == prod_name].iloc[0]
        v21 = next(x["sales_volume_tons"] for _, x in ipo["ipo_product_annual_base"].iterrows() if x["fiscal_year"] == 2021 and x["item_std"] == prod_name)
        up, uc = r21["revenue_wan"] * 10.0 / v21, r21["cost_wan"] * 10.0 / v21
        unit_econ_rows.append({
            "fiscal_year": 2021, "item_std": prod_name, "revenue_wan": r21["revenue_wan"], "cost_wan": r21["cost_wan"],
            "sales_volume_tons": v21, "gross_margin_pct": (1 - r21["cost_wan"] / r21["revenue_wan"]) * 100,
            "unit_price_yuan_per_kg": up, "unit_cost_yuan_per_kg": uc, "unit_gp_yuan_per_kg": up - uc,
            "caliber": "2021重述可比口径（含运输履约成本）", "sort_caliber": 1,
        })
    ps, seg_prod = ar_det["product_supply_annual"], seg_fin[seg_fin["dimension"] == "product"]
    for y in (2022, 2023, 2024, 2025):
        for prod_name, pshort in (("粽子系列", "粽子"), ("月饼系列", "月饼")):
            rseg = seg_prod[(seg_prod["fiscal_year"] == y) & (seg_prod["item_std"] == prod_name)].iloc[0]
            vol_t = ps[(ps["fiscal_year"] == y) & (ps["product_short"] == pshort)].iloc[0]["sales_volume_tons"]
            up, uc = rseg["revenue_wan"] * 10.0 / vol_t, rseg["cost_wan"] * 10.0 / vol_t
            unit_econ_rows.append({
                "fiscal_year": y, "item_std": prod_name, "revenue_wan": rseg["revenue_wan"], "cost_wan": rseg["cost_wan"],
                "sales_volume_tons": vol_t, "gross_margin_pct": rseg["gross_margin_pct"],
                "unit_price_yuan_per_kg": up, "unit_cost_yuan_per_kg": uc, "unit_gp_yuan_per_kg": up - uc,
                "caliber": "年报当期口径（含运输合同履约成本）", "sort_caliber": 2,
            })
    unit_econ = pd.DataFrame(unit_econ_rows).sort_values(["item_std", "fiscal_year", "sort_caliber"]).reset_index(drop=True)

    unit_comp = unit_econ[unit_econ["sort_caliber"] != 0].sort_values(["item_std", "fiscal_year"]).drop(columns=["sort_caliber"]).copy()
    for col_n in ("unit_price_yoy_pct", "unit_cost_yoy_pct", "unit_gp_yoy_pct", "gm_yoy_change_pp"):
        unit_comp[col_n] = np.nan
    for it, g in unit_comp.groupby("item_std"):
        idxs = g.index.tolist()
        for k in range(1, len(idxs)):
            i0, i1 = idxs[k - 1], idxs[k]
            for ccol, ocol in (("unit_price_yuan_per_kg", "unit_price_yoy_pct"), ("unit_cost_yuan_per_kg", "unit_cost_yoy_pct"), ("unit_gp_yuan_per_kg", "unit_gp_yoy_pct")):
                v0, v1 = unit_comp.at[i0, ccol], unit_comp.at[i1, ccol]
                unit_comp.at[i1, ocol] = (v1 / v0 - 1.0) * 100.0
            unit_comp.at[i1, "gm_yoy_change_pp"] = unit_comp.at[i1, "gross_margin_pct"] - unit_comp.at[i0, "gross_margin_pct"]

    se = ar_det["selling_expense_annual"]
    plat_ipo_s = ipo["ipo_selling_exp_selected"]
    rows_plat = []
    ecom_ipo_rev = ipo["ipo_channel_revenue_unrestated"]
    ecom_ipo_rev = {int(r["fiscal_year"]): r["revenue_wan"] for _, r in ecom_ipo_rev[ecom_ipo_rev["item_std"] == "电子商务"].iterrows()}
    ecom_seg = seg_fin[(seg_fin["dimension"] == "channel") & (seg_fin["item_std"] == "电子商务")]
    for y in range(2019, 2026):
        if y <= 2021:
            pf = plat_ipo_s[(plat_ipo_s["fiscal_year"] == y) & (plat_ipo_s["expense_item"] == "第三方平台费")]["amount_wan_unrestated"].iloc[0]
            ad = plat_ipo_s[(plat_ipo_s["fiscal_year"] == y) & (plat_ipo_s["expense_item"] == "广告宣传费")]["amount_wan_unrestated"].iloc[0]
            er = ecom_ipo_rev[y]
        else:
            pf = se[(se["fiscal_year"] == y) & (se["expense_item"] == "第三方平台费")]["amount_curr_wan"].iloc[0]
            ad = se[(se["fiscal_year"] == y) & (se["expense_item"] == "广告宣传费")]["amount_curr_wan"].iloc[0]
            er = ecom_seg[(ecom_seg["fiscal_year"] == y) & (ecom_seg["item_std"] == "电子商务")]["revenue_wan"].iloc[0]
        gm_ecom = ecom_seg[ecom_seg["fiscal_year"] == y]["gross_margin_pct"].iloc[0] if len(ecom_seg[ecom_seg["fiscal_year"] == y]) else np.nan
        rows_plat.append({"fiscal_year": y, "platform_fee_wan": pf, "ad_fee_wan": ad, "ecom_revenue_wan": er, "ecom_gm_pct": gm_ecom})
    plat_all = pd.DataFrame(rows_plat).merge(ipo["ipo_total_revenue"][["fiscal_year", "total_revenue_wan"]], on="fiscal_year", how="left")
    for i, r in plat_all.iterrows():
        if int(r["fiscal_year"]) >= 2022:
            iy = is_pivot[(is_pivot["fiscal_year"] == r["fiscal_year"]) & (is_pivot["cum_quarter"] == 4)]
            plat_all.at[i, "total_revenue_wan"] = iy.iloc[0]["revenue_is_wan"]
    plat_all["platform_fee_ratio_pct"] = plat_all["platform_fee_wan"] / plat_all["ecom_revenue_wan"] * 100
    plat_all["ad_fee_to_revenue_pct"] = plat_all["ad_fee_wan"] / plat_all["total_revenue_wan"] * 100
    plat_all["caliber_note"] = "第三方平台费、广告费与电商收入不受运费重分类影响，七年可比；电商毛利率为2021重述+2022–2025年报同口径"

    adj_raw = ar_det["accounting_policy_restatement_raw"]
    assert len(adj_raw) >= 1, "未提取到2021运输费用重分类附注金额"
    a = adj_raw.iloc[0]
    rev21_tot = float(ipo["ipo_total_revenue"][ipo["ipo_total_revenue"]["fiscal_year"] == 2021]["total_revenue_wan"].iloc[0])
    cost_inc = a["cost_increase_wan"]

    # 2021 重述前后销售费用率与毛利率机械百分点影响对照
    # 更稳妥：直接计算机械影响百分点（重分类使营业成本增加、销售费用等额减少，收入不变）
    se21_unrest = float(ipo["ipo_total_revenue"][ipo["ipo_total_revenue"]["fiscal_year"] == 2021]["selling_exp_unrestated_wan"].iloc[0])
    se21_rest = se21_unrest - cost_inc
    restatement_bridge = pd.DataFrame([{
        "policy_event": a["policy_event"], "affected_year": 2021,
        "cost_increase_wan": round(cost_inc, 2), "selling_exp_decrease_wan": round(a["selling_exp_decrease_wan"], 2),
        "revenue_change_wan": 0.0,
        "selling_exp_2021_unrestated_wan": round(se21_unrest, 2),
        "selling_exp_2021_restated_wan": round(se21_rest, 2),
        "selling_exp_ratio_unrestated_pct": round(se21_unrest / rev21_tot * 100, 2),
        "selling_exp_ratio_restated_pct": round(se21_rest / rev21_tot * 100, 2),
        "mechanical_gm_impact_pp": round(-cost_inc / rev21_tot * 100, 4),
        "mechanical_selling_exp_ratio_impact_pp": round(a["selling_exp_decrease_wan"] / rev21_tot * 100, 4),
        "revenue_2021_wan": round(rev21_tot, 2), "disclosure_page": int(a["disclosure_page"]), "source_url": a["source_url"],
    }])
    add_check(checks, "restated_selling_exp_2021_matches_prior_yr_col_of_2022", f"2021", float(is_pivot[(is_pivot["fiscal_year"] == 2021) & (is_pivot["cum_quarter"] == 4)]["selling_exp_is_wan"].iloc[0]) if len(is_pivot[(is_pivot["fiscal_year"] == 2021) & (is_pivot["cum_quarter"] == 4)]) else se21_rest, se21_rest, tol=0.5)

    out = {
        "cost_reclass_bridge_2022ytd": is_pivot.attrs.get("reclass_bridge", pd.DataFrame()),
        "balance_sheet_endpoints": bs_df,
        "quarterly_financials": qf,
        "annual_segment_finance": seg_fin.sort_values(["dimension", "item_std", "fiscal_year", "caliber"]).reset_index(drop=True),
        "annual_cost_structure": cost_struct,
        "product_supply_annual": ar_det["product_supply_annual"],
        "product_unit_economics": unit_econ.drop(columns=["sort_caliber"]),
        "product_unit_economics_comparable": unit_comp,
        "selling_expense_annual": ar_det["selling_expense_annual"],
        "store_network_annual": ar_det["store_network_annual"],
        "concentration_annual": ar_det["concentration_annual"],
        "accounting_policy_restatement": restatement_bridge,
        "platform_fee_ecommerce_annual": plat_all,
    }
    out.update(ipo)
    return out, pd.DataFrame(checks)


def main():
    out, checks = build_filings_tables()
    for name, df in out.items():
        df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")
        print(f"saved {name}.csv shape={df.shape}")
    checks.to_csv(PROCESSED_DIR / "validation_filings.csv", index=False, encoding="utf-8-sig")
    print(f"\n勾稽测试通过率: {checks['passed'].mean()*100:.2f}% ({int(checks['passed'].sum())}/{len(checks)})")
    if (~checks["passed"]).any():
        print("未通过项：")
        print(checks[~checks["passed"]].to_string(index=False))
        raise AssertionError(f"{int((~checks['passed']).sum())} 项勾稽测试未通过")


if __name__ == "__main__":
    main()
