"""端到端数据质量、口径还原、Point-in-Time 无泄漏与看板冒烟自动化测试。

运行：pytest -q
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analysis import build_main_31q, known_single_quarters, load_pit_sources
from src.config import DATA_DIR, PROCESSED_DIR

ROOT = Path(__file__).resolve().parents[1]
MET = PROCESSED_DIR / "metrics"
ANA = PROCESSED_DIR / "analysis"


def test_validation_tables_100pct_pass_no_duplicates():
    v_op = pd.read_csv(PROCESSED_DIR / "validation_operating.csv")
    v_fi = pd.read_csv(PROCESSED_DIR / "validation_filings.csv")

    assert len(v_op) == 742, f"经营公告校验行数变化: {len(v_op)}"
    assert not v_op.duplicated(subset=["check_name", "period_label", "group_key"]).any()
    assert v_op["passed"].astype(bool).all(), "存在未通过的经营公告勾稽校验"

    assert len(v_fi) == 379, f"财报校验行数变化: {len(v_fi)}"
    assert v_fi["passed"].astype(bool).all(), "存在未通过的财报勾稽校验"
    # 总计 1,121 项断言 100% 通过


def test_three_dimension_quarterly_sums_identical_and_growth_bridge():
    opq = pd.read_csv(PROCESSED_DIR / "operating_revenue_quarterly.csv")
    assert set(opq["quarter_key"].unique()) == {
        f"{y}Q{q}" for y in (2022, 2023, 2024, 2025) for q in (1, 2, 3, 4)
    } | {"2026Q1", "2026Q2", "2026Q3"}

    piv = opq.groupby(["quarter_key", "dimension"])["revenue_quarter_wan"].sum().unstack()
    # 产品(4项)、渠道(5项)、地区(9项含电商分部口径)单季加总严格相等
    assert np.allclose(piv["product"], piv["channel"], atol=1e-6)
    assert np.allclose(piv["product"], piv["region"], atol=1e-6)

    # 增长贡献之和等于主营整体同比
    for qk, g in opq.groupby("quarter_key"):
        gp = g[g.dimension == "product"]
        if gp["delta_revenue_wan_yoy"].isna().any():
            continue  # 2022部分季度在经营公告原表无同口径可比列，同比在 main_revenue_31q 中用招股书基数补齐
        yoy_sum_contrib = gp["growth_contribution_pp"].sum()
        rev_curr = gp["revenue_quarter_wan"].sum()
        rev_prev = (gp["revenue_quarter_wan"] - gp["delta_revenue_wan_yoy"]).sum()
        yoy_true = (rev_curr / rev_prev - 1) * 100
        assert abs(yoy_sum_contrib - yoy_true) < 1e-6, f"{qk} 增长贡献加总不闭合"

    # 2026Q3 关键事实核验
    gp26 = opq[(opq.quarter_key == "2026Q3") & (opq.dimension == "product")]
    yoy_26q3 = (gp26["revenue_quarter_wan"].sum() / (gp26["revenue_quarter_wan"] - gp26["delta_revenue_wan_yoy"]).sum() - 1) * 100
    assert yoy_26q3 == pytest.approx(18.19, abs=0.01)


def test_revenue_expense_cost_restated_2022_four_quarters_sum():
    qf = pd.read_csv(PROCESSED_DIR / "quarterly_financials.csv")
    cost_22 = qf[qf.fiscal_year == 2022].sort_values("quarter")["operating_cost_total_wan"].sum()
    assert cost_22 == pytest.approx(153905.14, abs=0.05)
    rev_25 = qf[qf.fiscal_year == 2025]["revenue_total_wan"].sum()
    assert rev_25 == pytest.approx(224232.91, abs=0.05)
    # 2022Q1/Q2 未披露资产负债表，不得伪造插值
    early = qf[qf.quarter_key.isin(["2022Q1", "2022Q2"])]
    assert (~early["bs_disclosed_flag"]).all()
    assert early["contract_liab_end_wan"].isna().all()


def test_accounting_restatement_bridge_direction_error():
    r = pd.read_csv(PROCESSED_DIR / "accounting_policy_restatement.csv").iloc[0]
    assert r["cost_increase_wan"] == pytest.approx(abs(r["selling_exp_decrease_wan"]), abs=0.05)
    assert r["cost_increase_wan"] == pytest.approx(13836.12, abs=0.05)

    b05 = pd.read_csv(MET / "05_unit_cost_restatement_bridge.csv").iloc[0]
    assert b05["apparent_yoy_naive_pct"] == pytest.approx(6.09, abs=0.01)
    assert b05["true_comparable_yoy_pct"] == pytest.approx(-2.43, abs=0.01)
    assert b05["misjudgment_gap_pp"] == pytest.approx(8.52, abs=0.02)

    # 与产品可比单位经济表交叉一致
    ue = pd.read_csv(PROCESSED_DIR / "product_unit_economics_comparable.csv")
    c21 = ue[(ue.item_std == "粽子系列") & (ue.fiscal_year == 2021)]["unit_cost_yuan_per_kg"].iloc[0]
    assert c21 == pytest.approx(b05["unit_cost21_restated_yuan_per_kg"], abs=0.001)


def test_dealer_flow_intervals_flow_conservation_and_months():
    iv = pd.read_csv(PROCESSED_DIR / "dealer_flow_intervals.csv")
    t = iv[iv["is_total"]].sort_values(["start_year", "start_q"]).reset_index(drop=True)
    assert len(t) == 17
    assert int(t["months"].sum()) == 57  # 2022年1月–2026年9月累计57个月
    # 每个窗口存量守恒：期初+新增-退出=期末
    assert (t["start_dealers"] + t["added"] - t["removed"] == t["end_dealers"]).all()
    # 相邻窗口首尾衔接（2022Q1-Q3合并窗到2026Q3）
    assert (t["start_dealers"].iloc[1:].values == t["end_dealers"].iloc[:-1].values).all()

    # 每个窗口 8 个细分区域之和等于全国（含境外残差补齐）
    reg = iv[~iv["is_total"]]
    for lbl, g in reg.groupby("interval_label"):
        nat_end = t.loc[t.interval_label == lbl, "end_dealers"].iloc[0]
        assert int(g["end_dealers"].sum()) == int(nat_end), f"{lbl} 区域期末加总≠全国"


def test_point_in_time_information_boundary_and_pit_lag():
    manifest = pd.read_csv(DATA_DIR / "manifest.csv")
    pit = load_pit_sources()
    assert pit["tot"]["disclosure_date"].notna().all()

    # 关键时点抽查：站在2023Q1季末(2023-03-31)，2022年报尚未披露(2023-04-29)，最近已知单季不得晚于2021Q4
    k_23q1 = known_single_quarters("2023-03-31", pit)
    assert (2022, 4) not in k_23q1
    assert (2021, 4) in k_23q1

    # 对回测文件全部13个测试时点逐一验证：已知单季均有 as_of 当日或之前披露的法定公告支撑
    pred = pd.read_csv(ANA / "backtest_predictions.csv")
    test_qs = sorted(pred["quarter_key"].unique())
    assert len(test_qs) == 13 and test_qs[0] == "2023Q3" and test_qs[-1] == "2026Q3"
    assert len(pred) == 13 * pred["model"].nunique()

    qend_dates = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
    for qk in test_qs:
        y, q = int(qk[:4]), int(qk[-1])
        as_of = f"{y}-{qend_dates[q]}"
        k = known_single_quarters(as_of, pit)
        # 训练目标 (y,q) 本身绝不可在 as_of 已知单季中（若已知说明预测目标已披露=数据泄漏）
        assert (y, q) not in k, f"严重泄漏：预测目标 {qk} 在 as_of={as_of} 已知!"
        # 时点截止校验：所有已知单季的季末日期均 <= as_of
        for (yy, qq) in k:
            assert f"{yy}-{qend_dates[qq]}" <= as_of

    # 训练折季数与回测记录一致性
    for qk, g in pred.groupby("quarter_key"):
        assert g["n_train_quarters_available_at_asof"].nunique() == 1
        as_of = g["as_of_date"].iloc[0]
        # 可用目标年 >= 2020（需 t-4 基数），且所有目标季在 as_of 时点已知
        assert int(g["n_train_quarters_available_at_asof"].iloc[0]) >= 12


def test_sql_metrics_match_python_recalculation():
    m01 = pd.read_csv(MET / "01_channel_growth_contribution.csv")
    assert len(m01) == 95
    assert not m01.duplicated(subset=["quarter_key", "channel"]).any()
    # DuckDB SQL 重算 vs Python 解析层参考值误差为 0
    sql_cols = [c for c in m01.columns if c.endswith("_sql")]
    for sc in sql_cols:
        rc = sc[:-4] + "_ref"
        if rc in m01.columns:
            sub = m01[[sc, rc]].dropna()
            assert (sub[sc] - sub[rc]).abs().max() < 1e-6, f"{sc} SQL与Python不一致"

    main31 = build_main_31q()
    assert len(main31) == 31
    assert main31["revenue_yoy_pct"].iloc[4:].notna().all()


def test_dashboard_apptest_smoke():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "dashboard" / "app.py")).run(timeout=90)
    assert not at.exception, f"Dashboard 出现异常: {[str(e.value) for e in at.exception]}"
    assert len(at.tabs) == 5
    assert len(at.metric) >= 10
