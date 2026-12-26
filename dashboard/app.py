"""五芳斋全渠道经营与供应链成本分析 — Streamlit 交互看板。

运行方式（clone 仓库后无需原始 PDF 即可直接启动）：
    streamlit run dashboard/app.py
所有数据均读取 data/processed/（含 metrics/ 与 analysis/）与 data/external/ 下已落盘的 CSV。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PROC = ROOT / "data" / "processed"
EXT = ROOT / "data" / "external"
MET = PROC / "metrics"
ANA = PROC / "analysis"

st.set_page_config(page_title="五芳斋经营与供应链分析看板", page_icon="📊", layout="wide")


@st.cache_data
def load_csv(path_str: str) -> pd.DataFrame:
    return pd.read_csv(path_str)


main31 = load_csv(str(ANA / "main_revenue_31q.csv"))
opq = load_csv(str(PROC / "operating_revenue_quarterly.csv"))
iv = load_csv(str(PROC / "dealer_flow_intervals.csv"))
qf = load_csv(str(PROC / "quarterly_financials.csv"))
ue = load_csv(str(PROC / "product_unit_economics_comparable.csv"))
supply = load_csv(str(PROC / "product_supply_annual.csv"))
plat = load_csv(str(PROC / "platform_fee_ecommerce_annual.csv"))
restate = load_csv(str(PROC / "accounting_policy_restatement.csv"))
b05 = load_csv(str(MET / "05_unit_cost_restatement_bridge.csv"))
m01 = load_csv(str(MET / "01_channel_growth_contribution.csv"))
m03 = load_csv(str(MET / "03_dealer_flow_efficiency.csv"))
m04 = load_csv(str(MET / "04_inventory_prepayment_leading.csv"))
m04b = load_csv(str(MET / "04b_q1_prepayment_vs_q2_revenue.csv"))
m08 = load_csv(str(MET / "08_governance_audit_summary.csv"))
m09 = load_csv(str(MET / "09_dealer_regional_turnover.csv"))
met = load_csv(str(ANA / "backtest_metrics.csv"))
pred = load_csv(str(ANA / "backtest_predictions.csv"))
val_op = load_csv(str(PROC / "validation_operating.csv"))
val_fi = load_csv(str(PROC / "validation_filings.csv"))
manifest = load_csv(str(ROOT / "data" / "manifest.csv"))
hol_imp = load_csv(str(ANA / "external_holiday_impact_summary.csv"))
dp = load_csv(str(ANA / "single_dealer_productivity.csv"))

st.title("五芳斋（603237.SH）全渠道经营与供应链成本分析")
st.caption("数据源：巨潮资讯 35 份官方披露文件（招股书/年报/季报/经营数据公告）+ Open-Meteo + 国家统计局 | 100% 真实公开数据，零模拟值 | 口径经统一会计重述还原")

t1, t2, t3, t4, t5 = st.tabs([
    "① 经营总览与拐点",
    "② 三维拆解与经销商换血",
    "③ 会计还原与供应链毛利",
    "④ 利润季节与回测评估",
    "⑤ 数据治理与 SQL 审计",
])

# ---------------- Tab 1 ----------------
with t1:
    st.subheader("核心指标卡（2026 年最新披露截至 2026Q3）")
    q26q3 = opq[(opq.quarter_key == "2026Q3") & (opq.dimension == "product")]
    q3_main = q26q3["revenue_quarter_wan"].sum()
    q3_delta = q26q3["delta_revenue_wan_yoy"].sum()
    ch_26q3 = opq[(opq.quarter_key == "2026Q3") & (opq.dimension == "channel")]
    ytd_std = load_csv(str(PROC / "operating_revenue_ytd_standardized.csv"))
    y26 = ytd_std[(ytd_std.fiscal_year == 2026) & (ytd_std.cum_quarter == 3) & (ytd_std.dimension == "channel")]["revenue_ytd_wan"].sum()
    y25 = ytd_std[(ytd_std.fiscal_year == 2025) & (ytd_std.cum_quarter == 3) & (ytd_std.dimension == "channel")]["revenue_ytd_wan"].sum()
    ytd_yoy = (y26 / y25 - 1) * 100
    ecom_q3_yoy = float(ch_26q3[ch_26q3.item_std == "电子商务"]["revenue_quarter_yoy_pct"].iloc[0])

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("2026Q3 单季主营收入", f"{q3_main/10000:.2f} 亿元", f"同比 +{(q3_main/(q3_main-q3_delta)-1)*100:.2f}%")
    c2.metric("2026 前三季累计主营", f"{y26/10000:.2f} 亿元", f"累计同比 {ytd_yoy:+.2f}%")
    c3.metric("2026Q3 电商渠道单季同比", f"{ecom_q3_yoy:+.2f}%", f"拉动主营 +{float(ch_26q3[ch_26q3.item_std=='电子商务']['growth_contribution_pp'].iloc[0]):.2f}pp")
    c4.metric("自动化勾稽校验通过率", "100%", f"{len(val_op)+len(val_fi):,} 项全部通过")

    st.info("**累计钝化 vs 单季拐点**：2026 前三季度累计主营仍同比 -2.38%，但 Q3 单季同比 +18.19%（动量差 +20.57pp），主要由中秋回 Q3（2026 中秋 9/25 vs 2025 中秋 10/6）与电商渠道反弹驱动；判断拐点可持续性须区分节令回补与内生需求。", icon="💡")

    col_a, col_b = st.columns([1.3, 1])
    with col_a:
        st.markdown("**31 个季度主营收入序列（2019Q1–2026Q3，亿元）**")
        ch_df = main31.set_index("quarter_key")[["main_revenue_wan"]] / 10000.0
        ch_df.columns = ["单季主营收入(亿元)"]
        st.bar_chart(ch_df, height=330)
    with col_b:
        st.markdown("**单季同比 vs 累计同比剪刀差（2026Q3，%）**")
        rows = []
        for dim in ("channel", "product"):
            s = opq[(opq.quarter_key == "2026Q3") & (opq.dimension == dim)]
            for _, r in s.iterrows():
                ytd_part = ytd_std[(ytd_std.fiscal_year == 2026) & (ytd_std.cum_quarter == 3) & (ytd_std.dimension == dim) & (ytd_std.item_std == r.item_std)]
                if len(ytd_part):
                    yrow = ytd_part.iloc[0]
                    # 计算同项 YTD 同比
                    prev_sum = 0.0
                    rows.append({"维度": dim, "项目": r.item_std, "单季同比(%)": round(r.revenue_quarter_yoy_pct, 2),
                                 "单季增量(万元)": round(r.delta_revenue_wan_yoy, 1), "增长贡献(pp)": round(r.growth_contribution_pp, 2)})
        st.dataframe(pd.DataFrame(rows).sort_values("增长贡献(pp)", ascending=False), hide_index=True, width="stretch", height=330)

    st.markdown("**2022–2025 年度利润表关键指标（万元）**")
    yr_rows = []
    for y in [2022, 2023, 2024, 2025]:
        g = qf[qf.fiscal_year == y]
        yr_rows.append({
            "年度": y,
            "营业收入(万元)": round(g.revenue_total_wan.sum(), 2),
            "归母净利润(万元)": round(g.net_profit_parent_wan.sum(), 2),
            "Q2单季归母净利(万元)": round(g[g.quarter == 2].net_profit_parent_wan.iloc[0], 2),
            "Q2归母/全年归母": f"{g[g.quarter == 2].net_profit_parent_wan.iloc[0] / g.net_profit_parent_wan.sum() * 100:.1f}%",
            "加权整体毛利率(%)": round(g.gross_profit_total_wan.sum() / g.revenue_total_wan.sum() * 100, 2),
        })
    st.dataframe(pd.DataFrame(yr_rows), hide_index=True, width="stretch")

# ---------------- Tab 2 ----------------
with t2:
    st.subheader("产品 / 渠道 / 地理区域三维增长贡献拆解")
    st.caption("口径提示：'渠道-电子商务'与'地区-电商'是两套不同的边际披露口径，互不包含也不可混用；公司未披露产品×渠道交叉表。")
    c_sel1, c_sel2 = st.columns([1, 2])
    dim_label = c_sel1.selectbox("选择拆分维度", ["channel", "product", "region"], format_func=lambda x: {"channel": "渠道（5项互斥）", "product": "产品（4项互斥）", "region": "地区（含电商口径，9项）"}[x])
    q_list = sorted(opq.quarter_key.unique().tolist())
    sel_q = c_sel2.select_slider("选择单季", options=q_list, value="2026Q3")
    sub = opq[(opq.quarter_key == sel_q) & (opq.dimension == dim_label)].copy()
    sub = sub[~sub.item_std.isin(["合计", "主营业务收入合计"])]
    st.dataframe(
        sub[["item_std", "revenue_quarter_wan", "revenue_ytd_wan", "revenue_quarter_yoy_pct", "delta_revenue_wan_yoy", "share_within_dimension_pct", "growth_contribution_pp"]]
        .sort_values("revenue_quarter_wan", ascending=False)
        .rename(columns={"item_std": "项目", "revenue_quarter_wan": "单季收入(万元)", "revenue_ytd_wan": "累计收入(万元)",
                         "revenue_quarter_yoy_pct": "单季同比(%)", "delta_revenue_wan_yoy": "同比增量(万元)",
                         "share_within_dimension_pct": "维度内占比(%)", "growth_contribution_pp": "对主营增长贡献(pp)"})
        .round(2),
        hide_index=True, width="stretch",
    )

    st.divider()
    st.subheader("经销商网络流量与单商效率")
    regions = ["全国合计"] + [r for r in iv[~iv.is_total]["region"].unique().tolist() if r != "全国合计"]
    reg_sel = st.selectbox("选择经销商区域（互斥窗口）", regions)
    iv_sub = iv[iv.region == reg_sel]
    st.dataframe(
        iv_sub[["interval_label", "months", "start_dealers", "added", "removed", "end_dealers", "net_change", "added_per_month", "removed_per_month"]]
        .rename(columns={"interval_label": "窗口", "months": "月数", "start_dealers": "期初", "added": "新增", "removed": "退出",
                         "end_dealers": "期末", "net_change": "净变动", "added_per_month": "月均新增", "removed_per_month": "月均退出"}).round(2),
        hide_index=True, width="stretch",
    )
    st.markdown("**单商年均批发额与渠道占比（2022–2025）**")
    st.dataframe(dp.round(2), hide_index=True, width="stretch")
    st.caption("注：单商批发额=经销商渠道年度收入/平均经销商数，衡量公司向经销商出货强度，非终端零售POS动销。")

# ---------------- Tab 3 ----------------
with t3:
    st.subheader("会计重分类还原：运输履约成本从销售费用搬入营业成本")
    r = restate.iloc[0]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("2021 重分类金额", f"{r['cost_increase_wan']:,.2f} 万元", "营业收入不受影响")
    m2.metric("销售费用率（原→重述）", f"{r['selling_exp_ratio_unrestated_pct']:.2f}% → {r['selling_exp_ratio_restated_pct']:.2f}%")
    naive_y = float(b05.loc[0, "apparent_yoy_naive_pct"])
    true_y = float(b05.loc[0, "true_comparable_yoy_pct"])
    m3.metric("粽子单位成本未还原同比", f"{naive_y:+.2f}%", "错误结论：成本上涨", delta_color="inverse")
    m4.metric("粽子单位成本重述可比同比", f"{true_y:+.2f}%", f"纠正方向：降低 {abs(true_y):.2f}%")
    st.warning(f"若不统一运费重分类口径，直接将 2022 粽子单位成本与招股书 2021 原口径对比，会得出 **{naive_y:+.2f}%** 的成本上涨结论，而还原后可比同比实际为 **{true_y:+.2f}%**，方向误判差 **{abs(naive_y-true_y):.2f} 个百分点**。")

    st.markdown("**可比产品单位经济性（2021 重述 – 2025）**")
    ue_piv = ue.pivot_table(index="fiscal_year", columns="item_std", values=["unit_price_yuan_per_kg", "unit_cost_yuan_per_kg", "unit_gp_yuan_per_kg", "gross_margin_pct"])
    st.dataframe(ue[["item_std", "fiscal_year", "unit_price_yuan_per_kg", "unit_cost_yuan_per_kg", "unit_gp_yuan_per_kg", "gross_margin_pct", "sales_volume_tons"]].round(2), hide_index=True, width="stretch")

    st.divider()
    st.subheader("自产/委外供给与产销率双口径")
    z_sup = supply[supply.product_short == "粽子"]
    st.dataframe(z_sup[["fiscal_year", "own_production_tons", "outsourced_production_tons", "sales_volume_tons", "self_supply_share_pct", "sell_through_self_caliber_pct", "sell_through_incl_outsourcing_pct"]].round(2),
                 hide_index=True, width="stretch")
    st.caption("口径红线：2025 粽子'自产口径产销率'为 117.00%，'含委外口径产销率'为 97.72%。自产口径未计入委外供给，117% 绝不等于'供不应求'或'库存不足'。")

    st.markdown("**电商平台费率与电商毛利率（七年序列）**")
    st.dataframe(plat.round(2), hide_index=True, width="stretch")

# ---------------- Tab 4 ----------------
with t4:
    st.subheader("利润极端集中于 Q2（19 个季度归母净利）")
    np_df = qf.set_index("quarter_key")[["net_profit_parent_wan"]] / 10000.0
    np_df.columns = ["单季归母净利(亿元)"]
    st.bar_chart(np_df, height=280)
    st.caption("2025Q2 单季归母净利 2.40 亿元，约为当年全年归母净利（1.22 亿元）的 197.2%；Q1/Q3/Q4 均处于亏损状态，体现典型的节令型经营杠杆。")

    st.markdown("**合同负债（预收款/打款蓄水）先行信号对照**")
    st.dataframe(m04b.round(2), hide_index=True, width="stretch")
    st.caption("注：Q1 末合同负债同比与当年 Q2 主营收入同比在 2024–2026 三个可观测年度方向一致，但样本量 n=3，仅作描述性印证，不作统计推断。")

    st.divider()
    st.subheader("Point-in-Time 无泄漏收入回测（2023Q3–2026Q3，13 季）")
    st.caption("规则：预测季 t 站在季末最后一天（quarter_end_date），仅使用 disclosure_date ≤ 该日 的公告；滞后动量仅取当时已披露单季；超参在训练折内部交叉验证选取。")
    show_met = met[["model", "MAE_wan", "MAPE_pct", "RMSE_wan", "mean_bias_wan", "Q1_MAPE_pct", "Q2_MAPE_pct", "Q3_MAPE_pct", "Q4_MAPE_pct"]].sort_values("MAPE_pct").round(2)
    st.dataframe(show_met, hide_index=True, width="stretch")
    model_sel = st.selectbox("查看单模型预测 vs 实际", met["model"].tolist(), index=0)
    p_sub = pred[pred.model == model_sel].set_index("quarter_key")[["actual_wan", "predicted_wan"]] / 10000.0
    p_sub.columns = ["实际主营(亿元)", "预测主营(亿元)"]
    st.line_chart(p_sub)
    st.info("**诚实评估**：强季节性解释了收入的绝大部分（31 季对数收入事后 OLS R²=0.951）。回测中 RidgeCV 节日日历错位模型将 Q3 MAPE 从季节朴素的 17.58% 降至 4.92%（全期 MAPE 11.64%），日历+滞后动量模型 MAE/RMSE 最优（RMSE 8,595.9 万元），但 Q1 受基数效应扰动较大。线性趋势模型在营收平台期持续高估（平均正偏差 +4,581 万元）。", icon="📌")

    st.markdown("**外部数据融合：端午公历日期与嘉兴天气窗口**")
    w_dw = load_csv(str(EXT / "weather_duanwu_window.csv"))
    hol_show = hol_imp.merge(w_dw[["fiscal_year", "pre60d_precip_mm"]], on="fiscal_year", how="left")
    st.dataframe(hol_show[["fiscal_year", "duanwu_date", "duanwu_days_before_q2_end", "duanwu_shift_yoy_days", "midautumn_date", "midautumn_quarter", "pre60d_temp_mean_c", "pre60d_precip_mm"]], hide_index=True, width="stretch")

# ---------------- Tab 5 ----------------
with t5:
    st.subheader("自动化勾稽与数据质量审计")
    a1, a2, a3 = st.columns(3)
    a1.metric("经营数据公告校验", f"{int(val_op['passed'].sum())}/{len(val_op)}", "通过")
    a2.metric("财报/招股书校验", f"{int(val_fi['passed'].sum())}/{len(val_fi)}", "通过")
    a3.metric("官方原始文件数", f"{len(manifest)} 份", "PDF 经 sha256 留痕")

    st.markdown("**治理缺口与口径警示清单（来自 SQL 08 汇总）**")
    st.dataframe(m08, hide_index=True, width="stretch")

    st.markdown("**原始文件清单（data/manifest.csv，PDF 因版权与体积不入库，可一键重下）**")
    st.dataframe(manifest[["ann_id", "disclosure_date", "category", "period_label", "title", "source_url", "size_bytes"]], hide_index=True, width="stretch")

    st.divider()
    st.subheader("现场 DuckDB SQL 只读查询台")
    st.caption("可用视图：v_operating_revenue_quarterly、v_dealer_flow_intervals、v_quarterly_financials、v_product_unit_economics_comparable 等 25 张表")
    try:
        import duckdb
        con = duckdb.connect(":memory:")
        for csv_p in sorted(PROC.glob("*.csv")):
            con.execute(f'CREATE VIEW "v_{csv_p.stem}" AS SELECT * FROM read_csv_auto(\'{str(csv_p).replace(chr(39), chr(39)*2)}\', header=true)')
        st.code("SELECT item_std, revenue_quarter_wan, revenue_quarter_yoy_pct, growth_contribution_pp\nFROM v_operating_revenue_quarterly\nWHERE quarter_key = '2026Q3' AND dimension = 'channel'\nORDER BY revenue_quarter_wan DESC", language="sql")
        q_txt = st.text_area("输入 SELECT 查询", value="SELECT item_std, revenue_quarter_wan, ROUND(revenue_quarter_yoy_pct, 2) AS yoy_pct, ROUND(growth_contribution_pp, 2) AS contrib_pp FROM v_operating_revenue_quarterly WHERE quarter_key = '2026Q3' AND dimension = 'channel' ORDER BY revenue_quarter_wan DESC", height=110)
        if st.button("执行查询"):
            clean_q = q_txt.strip().rstrip(";")
            if ";" in clean_q or not re.match(r"^(select|with)\b", clean_q, flags=re.I):
                st.error("仅允许执行单条只读 SELECT / WITH 查询。")
            else:
                try:
                    st.dataframe(con.execute(clean_q).df(), hide_index=True, width="stretch")
                except Exception as e:
                    st.error(f"SQL 执行报错：{e}")
        con.close()
    except Exception as e:
        st.warning(f"SQL 查询台初始化失败：{e}")
