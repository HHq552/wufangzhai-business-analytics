"""解析 17 期《主要经营数据公告》PDF：产品、渠道、地区分部收入及经销商数量变动。

核心口径处理：
1. 全部使用 pdfplumber 结构化表格解析并跨页拼接，记录每一行所在 PDF 页码；
2. 2022 年前三季度渠道表为旧层级口径（直营/经销及其子项），其余公告为新扁平五类口径。
   旧口径映射：连锁门店=其中：零售，电子商务=电商，商超=商超，其他=其他，经销商=经销合计
   （注意：旧口径“连锁加盟”2,088.45 万元在“经销”之下，归入新口径“经销商”而非“连锁门店”）。
3. 累计收入（YTD）还原单季收入：
   - 2022Q1、2022H1、2022前三季度：取次年（2023）对应期公告的“上年同期”可比列（新口径），
     并用 2022 公告当期列（产品、地区及旧渠道映射后）做交叉勾稽；
   - 2022年度至2026前三季度：取各期公告当期列；
   - 对全部重叠期做“本期公告当期列 vs 次年公告可比列”一致性审计，输出差异明细。
4. 经销商流量：上市前未披露 2022Q1/Q2 流量，因此单期流量按 16 个自然单季 + 1 个
   “2022Q1-Q3 九个月合并区间”构成 17 个互斥连续窗口，并给出月均增减强度，绝不伪造 2022Q1/Q2 流量。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pdfplumber

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import (
    CHANNEL_FLAT_MAP,
    DATA_DIR,
    PRODUCT_MAP,
    REGION_GEO,
    REGION_MAP,
    TOTAL_LABELS,
    clean_cell,
    parse_yoy_pct,
    to_count,
    to_float,
)

CUM_Q_FROM_LABEL = {"第一季度": 1, "半年度": 2, "前三季度": 3, "年度": 4}
PERIOD_SUFFIX = {1: "Q1", 2: "H1", 3: "Q1-Q3", 4: "FY"}

OLD_CHANNEL_GROUP = {"直营": "直营（旧口径汇总）", "经销": "经销商"}
OLD_CHANNEL_SUBITEMS = {
    "其中：普通经销": "普通经销",
    "线上经销": "线上经销",
    "高速经销": "高速经销",
    "连锁加盟": "连锁加盟",
}


def period_label_to_key(label: str) -> tuple[int, int, str]:
    """'2026-前三季度' -> (2026, 3, '2026Q1-Q3')"""
    y_s, kind = label.split("-", 1)
    q = CUM_Q_FROM_LABEL[kind]
    y = int(y_s)
    return y, q, f"{y}{PERIOD_SUFFIX[q]}"


def classify_op_table(first_row: list) -> str | None:
    joined = "".join(clean_cell(c) for c in first_row)
    if not joined:
        return None
    if clean_cell(first_row[0]) == "产品类别" or ("产品类别" in joined and "同比" in joined):
        return "product"
    if clean_cell(first_row[0]) == "销售渠道" or ("销售渠道" in joined and "同比" in joined):
        return "channel"
    c0 = clean_cell(first_row[0])
    if c0 in ("区域", "地区分部"):
        if "期初" in joined and ("增加" in joined or "增" in joined):
            return "dealer"
        return "region"
    return None


def row_matches_dimension(label: str, kind: str) -> bool:
    if not label:
        return False
    if label.startswith("注"):
        return False
    if label in TOTAL_LABELS:
        return True
    if kind == "product":
        return label in PRODUCT_MAP
    if kind == "channel":
        return label in CHANNEL_FLAT_MAP or label in OLD_CHANNEL_GROUP or label in OLD_CHANNEL_SUBITEMS or label in ("其中：零售", "电商")
    if kind == "region":
        return label in REGION_MAP
    if kind == "dealer":
        return label in REGION_MAP
    return False


def normalize_revenue_row(row: list) -> list | None:
    """将表格行规范为 [label, curr, prior, yoy]，兼容 pdfplumber 偶发多出的空列。"""
    cells = [clean_cell(c) for c in row]
    # 去掉尾部全空单元格
    while cells and cells[-1] == "":
        cells.pop()
    if not cells:
        return None
    label = cells[0]
    nums = [c for c in cells[1:] if re.search(r"\d", c) or c in ("-", "—", "不适用")]
    if len(cells) >= 4 and cells[1] and re.search(r"\d", cells[1]):
        return [label, cells[1], cells[2], cells[3] if len(cells) > 3 else ""]
    if len(nums) >= 3:
        return [label, nums[0], nums[1], nums[2]]
    return None


def parse_one_announcement(row_meta: pd.Series) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    path = DATA_DIR.parent / row_meta["file_path"]
    label = row_meta["period_label"]
    fy, cq, pkey = period_label_to_key(label)
    ann_id = str(row_meta["ann_id"])
    src_url = row_meta["source_url"]
    disc_date = row_meta["disclosure_date"]

    rev_rows: list[dict] = []
    dealer_rows: list[dict] = []
    cross_checks: list[dict] = []
    last_kind: str | None = None

    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            ptxt = re.sub(r"\s+", "", page.extract_text() or "")
            unit_m = re.search(r"单位[：:](万元|元)", ptxt)
            unit_scale = 1.0
            if unit_m and unit_m.group(1) == "元":
                unit_scale = 1e-4  # 元 -> 万元

            for tb in page.extract_tables():
                if not tb:
                    continue
                kind = classify_op_table(tb[0])
                start_idx = 0
                if kind is not None:
                    last_kind = kind
                    start_idx = 1  # 跳过表头行
                    # 有些跨页表前两行都是表头（产品类别 2026半年度 ... 下面无第二行表头，若有则继续跳过）
                    if len(tb) > 1 and clean_cell(tb[1][0]) in ("产品类别", "销售渠道", "区域", "地区分部"):
                        start_idx = 2
                else:
                    kind = last_kind
                    if kind is None:
                        continue
                    # 续表或无表头片段：必须至少有一行能被该维度识别，防止误拼接注脚表
                    body_labels = [clean_cell(r[0]) for r in tb if r and clean_cell(r[0])]
                    if not any(row_matches_dimension(lb, kind) for lb in body_labels):
                        continue

                table_labels = {clean_cell(r[0]) for r in tb if r and clean_cell(r[0])}
                if kind == "channel":
                    if ("直营" in table_labels and "经销" in table_labels) or "其中：普通经销" in table_labels or (fy == 2022 and cq == 3):
                        table_taxonomy = "hierarchical_2022q3"
                    else:
                        table_taxonomy = "flat_v2"
                else:
                    table_taxonomy = "standard"

                for raw_r in tb[start_idx:]:
                    if not raw_r:
                        continue
                    c0 = clean_cell(raw_r[0])
                    if not c0 or c0 in ("产品类别", "销售渠道", "区域", "地区分部") or c0.startswith("注"):
                        continue

                    if kind in ("product", "channel", "region"):
                        norm = normalize_revenue_row(raw_r)
                        if norm is None or not row_matches_dimension(norm[0], kind):
                            continue
                        item_raw, curr_s, prior_s, yoy_s = norm
                        curr = to_float(curr_s) * unit_scale
                        prior = to_float(prior_s) * unit_scale
                        yoy = parse_yoy_pct(yoy_s)

                        is_total = item_raw in TOTAL_LABELS
                        row_type = "total" if is_total else "item"
                        is_flat_component = True
                        taxonomy = "standard"

                        if kind == "product":
                            item_std = PRODUCT_MAP.get(item_raw, item_raw)
                            group_label = "产品"
                        elif kind == "region":
                            item_std = REGION_MAP.get(item_raw, item_raw)
                            group_label = "电商终端零售分部" if item_std == "电商" else "地理区域"
                        else:  # channel
                            taxonomy = table_taxonomy
                            group_label = "渠道"
                            if taxonomy == "hierarchical_2022q3":
                                if item_raw in OLD_CHANNEL_GROUP:
                                    # 旧口径“直营”为父项；旧口径“经销”映射为新口径“经销商”合计
                                    item_std = "直营（旧口径汇总）" if item_raw == "直营" else "经销商"
                                    row_type = "group" if item_raw == "直营" else "item"
                                    is_flat_component = item_raw == "经销"
                                elif item_raw == "其中：零售":
                                    item_std, row_type, is_flat_component = "连锁门店", "item", True
                                elif item_raw == "电商":
                                    item_std, row_type, is_flat_component = "电子商务", "item", True
                                elif item_raw in ("商超", "其他"):
                                    item_std, row_type, is_flat_component = item_raw, "item", True
                                elif item_raw in OLD_CHANNEL_SUBITEMS:
                                    item_std, row_type, is_flat_component = OLD_CHANNEL_SUBITEMS[item_raw], "subitem", False
                                else:
                                    item_std, row_type, is_flat_component = item_raw, "subitem", False
                            else:
                                if item_raw in CHANNEL_FLAT_MAP:
                                    item_std = CHANNEL_FLAT_MAP[item_raw]
                                    row_type = "total" if is_total else "item"
                                    is_flat_component = True
                                elif item_raw.startswith("其中："):
                                    item_std = item_raw.replace("其中：", "", 1)
                                    row_type, is_flat_component = "subitem", False
                                else:
                                    item_std = item_raw
                                    row_type, is_flat_component = ("total" if is_total else "subitem"), False

                        # 单位归一到万元后保留足够精度（原值万元本身两位小数）
                        curr = round(curr, 4)
                        prior = round(prior, 4)
                        rev_rows.append({
                            "ann_id": ann_id,
                            "disclosure_date": disc_date,
                            "period_label": label,
                            "period_key": pkey,
                            "fiscal_year": fy,
                            "cum_quarter": cq,
                            "dimension": kind,
                            "item_raw": item_raw,
                            "item_std": item_std,
                            "item_group_label": group_label,
                            "row_type": row_type,
                            "is_flat_component": is_flat_component,
                            "taxonomy": taxonomy,
                            "revenue_curr_wan": curr,
                            "revenue_prior_wan": prior,
                            "yoy_disclosed": yoy,
                            "pdf_page": pno,
                            "unit_scale_to_wan": unit_scale,
                            "source_url": src_url,
                        })

                    elif kind == "dealer":
                        if c0 not in REGION_MAP and c0 not in TOTAL_LABELS:
                            continue
                        if len(raw_r) < 5:
                            continue
                        vals = [to_count(raw_r[j]) for j in range(1, 5)]
                        start_c, added, removed, end_c = vals
                        region_std = "全国合计" if c0 in TOTAL_LABELS else REGION_MAP.get(c0, c0)
                        dealer_rows.append({
                            "ann_id": ann_id,
                            "disclosure_date": disc_date,
                            "period_label": label,
                            "period_key": pkey,
                            "fiscal_year": fy,
                            "cum_quarter": cq,
                            "region_raw": c0,
                            "region": region_std,
                            "is_total": c0 in TOTAL_LABELS,
                            "start_dealers": start_c,
                            "added_cum": added,
                            "removed_cum": removed,
                            "end_dealers": end_c,
                            "net_change_cum": end_c - start_c,
                            "flow_identity_diff": (start_c + added - removed) - end_c if not any(np.isnan(vals)) else np.nan,
                            "pdf_page": pno,
                            "source_url": src_url,
                        })

    # 单份公告内横向勾稽记录
    rdf = pd.DataFrame(rev_rows)
    for kind in ("product", "channel", "region"):
        sub = rdf[rdf["dimension"] == kind]
        comp = sub[(sub["row_type"] == "item") & (sub["is_flat_component"])] if kind == "channel" else sub[sub["row_type"] == "item"]
        tot_rows = sub[sub["row_type"] == "total"]
        if len(tot_rows) == 0 or len(comp) == 0:
            continue
        tot = tot_rows.iloc[0]
        for field in ("revenue_curr_wan", "revenue_prior_wan"):
            diff = comp[field].sum() - tot[field]
            cross_checks.append({
                "check_name": f"op_{kind}_sum_vs_total_{field}",
                "period_label": label,
                "group_key": kind,
                "expected": tot[field],
                "actual": round(comp[field].sum(), 4),
                "abs_diff": round(abs(diff), 4),
                "passed": bool(abs(diff) <= 0.05),
            })
        # 同比复算与披露值比对（剔除基数为0或极端小基数）
        for _, r in comp.iterrows():
            if r["revenue_prior_wan"] > 0 and not np.isnan(r["yoy_disclosed"]):
                calc_yoy = r["revenue_curr_wan"] / r["revenue_prior_wan"] - 1.0
                err_pct_pt = abs(calc_yoy - r["yoy_disclosed"]) * 100
                cross_checks.append({
                    "check_name": "op_disclosed_yoy_vs_recalc_pp",
                    "period_label": label,
                    "group_key": f"{kind}:{r['item_std']}",
                    "expected": round(r["yoy_disclosed"] * 100, 4),
                    "actual": round(calc_yoy * 100, 4),
                    "abs_diff": round(err_pct_pt, 4),
                    "passed": bool(err_pct_pt <= 0.05),
                })

    ddf = pd.DataFrame(dealer_rows)
    if len(ddf) > 0:
        tot_d = ddf[ddf["is_total"]]
        reg_d = ddf[~ddf["is_total"]]
        for _, trow in tot_d.iterrows():
            rsub = reg_d[reg_d["period_key"] == trow["period_key"]]
            for col in ("start_dealers", "added_cum", "removed_cum", "end_dealers"):
                s = rsub[col].sum()
                t = trow[col]
                cross_checks.append({
                    "check_name": f"dealer_region_sum_{col}",
                    "period_label": label,
                    "group_key": trow["period_key"],
                    "expected": t,
                    "actual": s,
                    "abs_diff": abs(s - t),
                    "passed": bool(abs(s - t) < 1e-6),
                })
        for _, drow in ddf.iterrows():
            cross_checks.append({
                "check_name": "dealer_flow_identity",
                "period_label": label,
                "group_key": f"{drow['period_key']}:{drow['region']}",
                "expected": drow["end_dealers"],
                "actual": drow["start_dealers"] + drow["added_cum"] - drow["removed_cum"],
                "abs_diff": abs(drow["flow_identity_diff"]),
                "passed": bool(abs(drow["flow_identity_diff"]) < 1e-6),
            })

    return rev_rows, dealer_rows, cross_checks


def build_operating_tables() -> dict[str, pd.DataFrame]:
    manifest = pd.read_csv(DATA_DIR / "manifest.csv")
    ops = manifest[manifest["category"] == "经营数据公告"].copy()
    ops["sort_cq"] = ops["period_label"].map(lambda s: CUM_Q_FROM_LABEL[s.split("-")[1]])
    ops["sort_y"] = ops["period_label"].str[:4].astype(int)
    ops = ops.sort_values(["sort_y", "sort_cq"])
    assert len(ops) == 17, f"预期 17 期经营数据公告，实际 {len(ops)} 期"

    all_rev, all_dealer, all_checks = [], [], []
    for _, meta in ops.iterrows():
        r, d, c = parse_one_announcement(meta)
        all_rev.extend(r)
        all_dealer.extend(d)
        all_checks.extend(c)

    rev_long = pd.DataFrame(all_rev)
    dealer_long = pd.DataFrame(all_dealer)
    checks_df = pd.DataFrame(all_checks)

    # 1) 重叠期一致性审计：本期公告当期累计 vs 次年同期公告的上年同期可比列
    comp_long = rev_long[rev_long["row_type"] == "item"].copy()
    assert not comp_long.duplicated(subset=["dimension", "item_std", "period_key"]).any(), "同一期同一维度存在重复项！"

    cur = comp_long[["dimension", "item_std", "fiscal_year", "cum_quarter", "period_key", "revenue_curr_wan"]].copy()
    cur["next_fy"] = cur["fiscal_year"] + 1
    prior_next = comp_long[["dimension", "item_std", "fiscal_year", "cum_quarter", "revenue_prior_wan"]].rename(
        columns={"fiscal_year": "next_fy", "revenue_prior_wan": "next_year_comparative_wan"}
    )
    overlap = cur.merge(prior_next, on=["dimension", "item_std", "next_fy", "cum_quarter"], how="inner")
    overlap = overlap.drop(columns=["next_fy"])
    overlap["abs_diff_wan"] = (overlap["revenue_curr_wan"] - overlap["next_year_comparative_wan"]).abs().round(4)
    overlap["within_0p01_wan"] = overlap["abs_diff_wan"] <= 0.01

    # 2) 构建规范累计序列（19 个累计时点：2022Q1..2026Q3）
    canon_rows = []
    # 2022 前三个累计期用 2023 可比列；其余用当期列
    target_pairs = [(2022, 1), (2022, 2), (2022, 3)] + [
        (y, q) for y in range(2022, 2027) for q in range(1, 5) if (y, q) >= (2022, 4) and (y, q) <= (2026, 3)
    ]
    for fy, cq in target_pairs:
        pkey = f"{fy}{PERIOD_SUFFIX[cq]}"
        for dim in ("product", "channel", "region"):
            if (fy, cq) in [(2022, 1), (2022, 2), (2022, 3)]:
                sub = comp_long[
                    (comp_long["dimension"] == dim)
                    & (comp_long["period_key"] == f"{fy+1}{PERIOD_SUFFIX[cq]}")
                ].copy()
                sub["target_fy"] = fy
                sub["revenue_wan"] = sub["revenue_prior_wan"]
                sub["value_source"] = f"{fy+1}年同期公告可比列（revenue_prior）"
                # 修正 fiscal_year 列语义为目标所属财年
                sub["cum_quarter_target"] = cq
            else:
                sub = comp_long[
                    (comp_long["dimension"] == dim)
                    & (comp_long["period_key"] == pkey)
                ].copy()
                sub["target_fy"] = fy
                sub["revenue_wan"] = sub["revenue_curr_wan"]
                sub["value_source"] = f"{pkey}公告当期列（revenue_curr）"
                sub["cum_quarter_target"] = cq
            for _, r in sub.iterrows():
                canon_rows.append({
                    "dimension": dim,
                    "item_std": r["item_std"],
                    "fiscal_year": fy,
                    "cum_quarter": cq,
                    "ytd_period_key": pkey,
                    "revenue_ytd_wan": round(r["revenue_wan"], 4),
                    "item_group_label": r["item_group_label"],
                    "taxonomy": "flat_v2" if dim == "channel" else "standard",
                    "value_source": r["value_source"],
                    "source_url": r["source_url"],
                    "pdf_page": r["pdf_page"],
                })

    ytd = pd.DataFrame(canon_rows).sort_values(["dimension", "item_std", "fiscal_year", "cum_quarter"]).reset_index(drop=True)

    # 旧口径映射值与 2023前三季度可比列额外交叉验证（渠道）
    old_ch = rev_long[(rev_long["period_key"] == "2022Q1-Q3") & (rev_long["dimension"] == "channel") & (rev_long["is_flat_component"]) & (rev_long["row_type"] == "item")]
    std_ch_22q3 = ytd[(ytd["dimension"] == "channel") & (ytd["ytd_period_key"] == "2022Q1-Q3")]
    for item, val in zip(std_ch_22q3["item_std"], std_ch_22q3["revenue_ytd_wan"]):
        old_val = old_ch[old_ch["item_std"] == item]["revenue_curr_wan"]
        if len(old_val):
            ov = float(old_val.iloc[0])
            checks_df = pd.concat([checks_df, pd.DataFrame([{
                "check_name": "2022Q3_old_channel_mapping_vs_2023comparative",
                "period_label": "2022-前三季度",
                "group_key": item,
                "expected": ov,
                "actual": val,
                "abs_diff": round(abs(ov - val), 4),
                "passed": bool(abs(ov - val) <= 0.01),
            }])], ignore_index=True)

    # 3) 累计差分还原 19 个单季度
    q_rows = []
    for (dim, item), g in ytd.groupby(["dimension", "item_std"]):
        g = g.sort_values(["fiscal_year", "cum_quarter"]).reset_index(drop=True)
        prev_cum: dict[int, float] = {}
        prev_row: dict[int, pd.Series] = {}
        for _, r in g.iterrows():
            y, cq = int(r["fiscal_year"]), int(r["cum_quarter"])
            ytd_val = r["revenue_ytd_wan"]
            if cq == 1:
                q_val = ytd_val
            else:
                ytd_val_prev = prev_cum.get(y)
                q_val = ytd_val - ytd_val_prev if ytd_val_prev is not None else np.nan
            # 用自连接取去年同季，避免排序依赖
            q_rows.append({
                "dimension": dim,
                "item_std": item,
                "item_group_label": r["item_group_label"],
                "fiscal_year": y,
                "quarter": cq,
                "quarter_key": f"{y}Q{cq}",
                "quarter_end_date": pd.Timestamp(year=y, month=cq * 3, day=1) + pd.offsets.MonthEnd(0),
                "revenue_quarter_wan": round(q_val, 4) if not np.isnan(q_val) else np.nan,
                "revenue_ytd_wan": ytd_val,
                "value_source": r["value_source"],
                "source_url": r["source_url"],
            })
            prev_cum[y] = ytd_val

    qdf = pd.DataFrame(q_rows).sort_values(["dimension", "item_std", "fiscal_year", "quarter"]).reset_index(drop=True)
    qdf["revenue_quarter_yoy_pct"] = np.nan
    qdf["revenue_quarter_qoq_pct"] = np.nan
    qdf["delta_revenue_wan_yoy"] = np.nan
    qdf["share_within_dimension_pct"] = np.nan
    qdf["growth_contribution_pp"] = np.nan

    # 按维度/项目建立快速查找
    lookup = qdf.set_index(["dimension", "item_std", "fiscal_year", "quarter"])["revenue_quarter_wan"].to_dict()
    tot_lookup = {}
    for (dim, y, q), g in qdf.groupby(["dimension", "fiscal_year", "quarter"]):
        tot_lookup[(dim, y, q)] = g["revenue_quarter_wan"].sum()

    for idx, r in qdf.iterrows():
        dim, item, y, q = r["dimension"], r["item_std"], int(r["fiscal_year"]), int(r["quarter"])
        rv = r["revenue_quarter_wan"]
        last_y = lookup.get((dim, item, y - 1, q), np.nan)
        prev_q = lookup.get((dim, item, y, q - 1), np.nan)
        if prev_q is np.nan or (isinstance(prev_q, float) and np.isnan(prev_q)):
            prev_q = lookup.get((dim, item, y - 1, 4), np.nan)
        if not np.isnan(last_y) and last_y != 0:
            qdf.at[idx, "revenue_quarter_yoy_pct"] = (rv / last_y - 1.0) * 100.0
            delta = rv - last_y
            qdf.at[idx, "delta_revenue_wan_yoy"] = delta
            base_tot = tot_lookup.get((dim, y - 1, q), np.nan)
            if base_tot and not np.isnan(base_tot):
                qdf.at[idx, "growth_contribution_pp"] = (delta / base_tot) * 100.0
        if not np.isnan(prev_q) and prev_q != 0:
            qdf.at[idx, "revenue_quarter_qoq_pct"] = (rv / prev_q - 1.0) * 100.0
        cur_tot = tot_lookup.get((dim, y, q), np.nan)
        if cur_tot and not np.isnan(cur_tot):
            qdf.at[idx, "share_within_dimension_pct"] = rv / cur_tot * 100.0

    # 保存季度末日期为字符串
    qdf["quarter_end_date"] = pd.to_datetime(qdf["quarter_end_date"]).dt.strftime("%Y-%m-%d")

    # 4) 经销商流量窗口（16 个自然单季 + 1 个 2022Q1-Q3 合并区间）
    # 境外经销商在 2026 年前三季度公告中首次单列（期初 0、新增 8、退出 0、期末 8）。
    # 为使 8 个区域在全部 17 个互斥窗口闭合，对未单列境外的历史期间以“全国合计 − 境内七大区”残差补齐境外序列，
    # 并用 2026 前三季度直接单列的境外数据验证残差法结果完全一致。
    GEO7 = ["华东", "华北", "华中", "华南", "西南", "西北", "东北"]
    dl_parts = [dealer_long]
    for pkey, g in dealer_long.groupby("period_key"):
        tot_sub = g[g["is_total"]]
        if tot_sub.empty:
            continue
        trow = tot_sub.iloc[0]
        geo_sub = g[(~g["is_total"]) & (g["region"].isin(GEO7))]
        ovr_sub = g[g["region"] == "境外"]
        if len(geo_sub) != 7:
            continue
        res_vals = {
            col: float(trow[col] - geo_sub[col].sum())
            for col in ("start_dealers", "added_cum", "removed_cum")
        }
        res_end = float(trow["end_dealers"] - geo_sub["end_dealers"].sum())
        if len(ovr_sub):
            drow = ovr_sub.iloc[0]
            for label_k, ev, av in (
                ("start", res_vals["start_dealers"], drow["start_dealers"]),
                ("added", res_vals["added_cum"], drow["added_cum"]),
                ("removed", res_vals["removed_cum"], drow["removed_cum"]),
                ("end", res_end, drow["end_dealers"]),
            ):
                all_checks.append({
                    "check_name": "overseas_residual_eq_direct_disclosure",
                    "period_label": str(drow["period_label"]),
                    "group_key": f"{pkey}:境外:{label_k}",
                    "expected": float(av), "actual": float(ev),
                    "abs_diff": abs(float(ev) - float(av)),
                    "passed": bool(abs(float(ev) - float(av)) < 1e-6),
                })
        else:
            rdict = dict(trow)
            rdict.update({
                "region_raw": "境外（全国减境内七大区残差补齐）",
                "region": "境外", "is_total": False,
                "start_dealers": res_vals["start_dealers"], "added_cum": res_vals["added_cum"],
                "removed_cum": res_vals["removed_cum"],
                "net_change_cum": res_vals["added_cum"] - res_vals["removed_cum"],
                "end_dealers": res_end,
                "flow_identity_diff": res_vals["start_dealers"] + res_vals["added_cum"] - res_vals["removed_cum"] - res_end,
            })
            dl_parts.append(pd.DataFrame([rdict]))
    dealer_flow_base = pd.concat(dl_parts, ignore_index=True)

    dealer_nat_total = dealer_flow_base[dealer_flow_base["is_total"]].sort_values(["fiscal_year", "cum_quarter"]).copy()
    ytd_map = {
        (int(r["fiscal_year"]), int(r["cum_quarter"])): r for _, r in dealer_nat_total.iterrows()
    }
    flow_rows = []
    # 全国合计与区域分别处理
    for (is_tot, reg), g in dealer_flow_base.groupby(["is_total", "region"]):
        dmap = {(int(r["fiscal_year"]), int(r["cum_quarter"])): r for _, r in g.iterrows()}
        # 9M 窗口 2022Q1-Q3
        if (2022, 3) in dmap:
            r3 = dmap[(2022, 3)]
            months = 9
            flow_rows.append({
                "interval_label": "2022Q1-Q3",
                "start_year": 2022, "start_q": 1, "end_year": 2022, "end_q": 3,
                "window_type": "9M_window", "months": months,
                "region": reg, "is_total": is_tot,
                "start_dealers": r3["start_dealers"], "added": r3["added_cum"],
                "removed": r3["removed_cum"], "end_dealers": r3["end_dealers"],
                "net_change": r3["end_dealers"] - r3["start_dealers"],
                "avg_dealers": (r3["start_dealers"] + r3["end_dealers"]) / 2.0,
                "added_per_month": r3["added_cum"] / months,
                "removed_per_month": r3["removed_cum"] / months,
                "removed_rate_annualized": (r3["removed_cum"] / ((r3["start_dealers"] + r3["end_dealers"]) / 2.0)) * (12.0 / months) if (r3["start_dealers"] + r3["end_dealers"]) > 0 else np.nan,
                "source_url": r3["source_url"],
            })
        for y in range(2022, 2027):
            for q in range(1, 5):
                if (y, q) not in dmap:
                    continue
                if y == 2022 and q <= 3:
                    continue  # 已由 2022Q1-Q3 合并窗口覆盖，避免重复
                r = dmap[(y, q)]
                if q == 1:
                    add_q, rem_q = r["added_cum"], r["removed_cum"]
                    start_d = r["start_dealers"]
                else:
                    if (y, q - 1) not in dmap:
                        continue
                    rp = dmap[(y, q - 1)]
                    add_q, rem_q = r["added_cum"] - rp["added_cum"], r["removed_cum"] - rp["removed_cum"]
                    start_d = rp["end_dealers"]
                end_d = r["end_dealers"]
                avg_d = (start_d + end_d) / 2.0
                flow_rows.append({
                    "interval_label": f"{y}Q{q}",
                    "start_year": y, "start_q": q, "end_year": y, "end_q": q,
                    "window_type": "quarter", "months": 3,
                    "region": reg, "is_total": is_tot,
                    "start_dealers": start_d, "added": add_q, "removed": rem_q,
                    "end_dealers": end_d, "net_change": end_d - start_d,
                    "avg_dealers": avg_d,
                    "added_per_month": add_q / 3.0,
                    "removed_per_month": rem_q / 3.0,
                    "removed_rate_annualized": (rem_q / avg_d) * 4.0 if avg_d else np.nan,
                    "source_url": r["source_url"],
                })
    dealer_flow_q = pd.DataFrame(flow_rows).sort_values(["region", "start_year", "start_q"]).reset_index(drop=True)

    # 5) 附加经销商与渠道交叉勾稽
    # 期初连续性：Q1 期初存量 == 上年年报期末存量
    for (y, q), r in ytd_map.items():
        if q == 1 and (y - 1, 4) in ytd_map:
            prev_end = ytd_map[(y - 1, 4)]["end_dealers"]
            all_checks.append({
                "check_name": "dealer_begin_eq_prev_fy_end",
                "period_label": r["period_label"],
                "group_key": r["period_key"],
                "expected": prev_end,
                "actual": r["start_dealers"],
                "abs_diff": abs(prev_end - r["start_dealers"]),
                "passed": bool(prev_end == r["start_dealers"]),
            })
    # 单季各维度合计加总一致性：产品合计 = 渠道合计 = 地区合计
    for y in range(2022, 2027):
        for q in range(1, 5):
            tp = tot_lookup.get(("product", y, q), np.nan)
            tc = tot_lookup.get(("channel", y, q), np.nan)
            tr = tot_lookup.get(("region", y, q), np.nan)
            if not np.isnan(tp):
                for dim_name, tv in (("channel", tc), ("region", tr)):
                    all_checks.append({
                        "check_name": "quarter_total_product_eq_dim",
                        "period_label": f"{y}Q{q}",
                        "group_key": f"product_vs_{dim_name}",
                        "expected": round(tp, 4),
                        "actual": round(tv, 4),
                        "abs_diff": round(abs(tp - tv), 4),
                        "passed": bool(abs(tp - tv) <= 0.05),
                    })

    # 互斥区间逐窗口分区域加总闭合、月份总长 57 个月、期初衔接连续性
    iv_tot = dealer_flow_q[dealer_flow_q["is_total"]].sort_values(["start_year", "start_q"])
    iv_reg = dealer_flow_q[~dealer_flow_q["is_total"]]
    for col in ("start_dealers", "added", "removed", "end_dealers"):
        for _, trow in iv_tot.iterrows():
            sub = iv_reg[iv_reg["interval_label"] == trow["interval_label"]]
            ev, av = float(trow[col]), float(sub[col].sum())
            all_checks.append({
                "check_name": f"dealer_interval_region_sum_{col}",
                "period_label": str(trow["interval_label"]),
                "group_key": f"interval:{trow['interval_label']}:{col}",
                "expected": ev, "actual": av, "abs_diff": abs(ev - av),
                "passed": bool(abs(ev - av) < 1e-6),
            })
    m_sum = int(iv_tot["months"].sum())
    all_checks.append({
        "check_name": "dealer_interval_total_months_eq_57",
        "period_label": "2022Q1-2026Q3", "group_key": "national_months_sum",
        "expected": 57.0, "actual": float(m_sum), "abs_diff": abs(m_sum - 57.0), "passed": m_sum == 57,
    })
    iv_rows = iv_tot.to_dict("records")
    for a, b in zip(iv_rows[:-1], iv_rows[1:]):
        all_checks.append({
            "check_name": "dealer_interval_start_eq_prev_end",
            "period_label": str(b["interval_label"]), "group_key": f"chain:{b['interval_label']}",
            "expected": float(a["end_dealers"]), "actual": float(b["start_dealers"]),
            "abs_diff": abs(float(a["end_dealers"]) - float(b["start_dealers"])),
            "passed": bool(abs(float(a["end_dealers"]) - float(b["start_dealers"])) < 1e-6),
        })
    checks_df = pd.concat([checks_df, pd.DataFrame(all_checks)], ignore_index=True).drop_duplicates(
        subset=["check_name", "period_label", "group_key"], keep="first"
    ).reset_index(drop=True)

    # 清理累计表的冗余辅助列
    return {
        "operating_revenue_ytd_disclosed": rev_long,
        "operating_revenue_ytd_standardized": ytd,
        "operating_revenue_quarterly": qdf,
        "operating_overlap_consistency": overlap,
        "dealer_flow_ytd": dealer_long,
        "dealer_flow_intervals": dealer_flow_q,
        "validation_operating": checks_df,
    }


def main():
    out = build_operating_tables()
    from src.config import PROCESSED_DIR
    for name, df in out.items():
        df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")
        print(f"saved {name}.csv shape={df.shape}")

    v = out["validation_operating"]
    print("\n勾稽测试通过率：", round(v["passed"].mean() * 100, 2), f"% ({int(v['passed'].sum())}/{len(v)})")
    if (~v["passed"]).any():
        print("未通过项明细：")
        print(v[~v["passed"]].head(30).to_string(index=False))
        raise AssertionError(f"{int((~v['passed']).sum())} 项经营勾稽未通过")
    ov = out["operating_overlap_consistency"]
    print("\n重叠期当期列 vs 次年可比列：共", len(ov), "对，<=0.01万元占比", round(ov["within_0p01_wan"].mean() * 100, 2), "%，最大差", ov["abs_diff_wan"].max())
    print(ov.sort_values("abs_diff_wan", ascending=False).head(8).to_string(index=False))


if __name__ == "__main__":
    main()
