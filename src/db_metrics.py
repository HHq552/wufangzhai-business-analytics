"""DuckDB SQL 指标层执行器。

将清洗后的 CSV 注册为 DuckDB 视图，执行 `sql/*.sql` 中的分析查询，
把结果写入 `data/processed/metrics/*.csv`（随仓库一起提交，面试官无需安装 DuckDB 也可直接查看 SQL 产出）。
并对关键 SQL 计算结果与 Python 解析层指标做数值一致性交叉核验。
"""
from __future__ import annotations

import duckdb
import pandas as pd

from src.config import DATA_DIR, EXTERNAL_DIR, PROCESSED_DIR, ROOT, SQL_DIR

METRICS_DIR = PROCESSED_DIR / "metrics"

VIEW_MAP = {
    "v_operating_revenue_quarterly": PROCESSED_DIR / "operating_revenue_quarterly.csv",
    "v_operating_revenue_ytd_standardized": PROCESSED_DIR / "operating_revenue_ytd_standardized.csv",
    "v_operating_overlap_consistency": PROCESSED_DIR / "operating_overlap_consistency.csv",
    "v_dealer_flow_intervals": PROCESSED_DIR / "dealer_flow_intervals.csv",
    "v_dealer_flow_ytd": PROCESSED_DIR / "dealer_flow_ytd.csv",
    "v_quarterly_financials": PROCESSED_DIR / "quarterly_financials.csv",
    "v_balance_sheet_endpoints": PROCESSED_DIR / "balance_sheet_endpoints.csv",
    "v_annual_segment_finance": PROCESSED_DIR / "annual_segment_finance.csv",
    "v_annual_cost_structure": PROCESSED_DIR / "annual_cost_structure.csv",
    "v_product_supply_annual": PROCESSED_DIR / "product_supply_annual.csv",
    "v_product_unit_economics": PROCESSED_DIR / "product_unit_economics.csv",
    "v_selling_expense_annual": PROCESSED_DIR / "selling_expense_annual.csv",
    "v_concentration_annual": PROCESSED_DIR / "concentration_annual.csv",
    "v_platform_fee_ecommerce_annual": PROCESSED_DIR / "platform_fee_ecommerce_annual.csv",
    "v_accounting_policy_restatement": PROCESSED_DIR / "accounting_policy_restatement.csv",
    "v_cost_reclass_bridge_2022ytd": PROCESSED_DIR / "cost_reclass_bridge_2022ytd.csv",
    "v_ipo_product_annual_base": PROCESSED_DIR / "ipo_product_annual_base.csv",
    "v_ipo_channel_revenue_unrestated": PROCESSED_DIR / "ipo_channel_revenue_unrestated.csv",
    "v_ipo_capacity_utilization_quarterly": PROCESSED_DIR / "ipo_capacity_utilization_quarterly.csv",
    "v_ipo_outsourcing_unit_cost": PROCESSED_DIR / "ipo_outsourcing_unit_cost.csv",
    "v_validation_operating": PROCESSED_DIR / "validation_operating.csv",
    "v_validation_filings": PROCESSED_DIR / "validation_filings.csv",
    "v_holiday_calendar": EXTERNAL_DIR / "holiday_calendar.csv",
    "v_weather_quarterly": EXTERNAL_DIR / "weather_quarterly_jiaxing.csv",
    "v_weather_duanwu_window": EXTERNAL_DIR / "weather_duanwu_window.csv",
}


def build_duckdb_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(database=":memory:")
    for view, path in VIEW_MAP.items():
        if not path.exists():
            raise FileNotFoundError(f"缺少指标层输入文件 {path}，请先运行解析器与外部数据脚本")
        path_posix = str(path).replace("'", "''")
        con.execute(
            f"CREATE OR REPLACE VIEW {view} AS SELECT * FROM read_csv_auto('{path_posix}', header=true, sample_size=-1, ignore_errors=false)"
        )
    return con


def main() -> None:
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    con = build_duckdb_connection()
    sql_files = sorted(SQL_DIR.glob("*.sql"))
    assert sql_files, "sql/ 目录下未找到 SQL 文件"
    for sf in sql_files:
        sql_txt = sf.read_text(encoding="utf-8")
        df = con.execute(sql_txt).df()
        out_path = METRICS_DIR / f"{sf.stem}.csv"
        df.to_csv(out_path, index=False, encoding="utf-8-sig")
        print(f"[SQL] {sf.name:42s} -> {out_path.relative_to(ROOT)} shape={df.shape}")

    # 跨引擎交叉核验：SQL 计算同比与增长贡献 vs Python 解析层数值
    m01 = pd.read_csv(METRICS_DIR / "01_channel_growth_contribution.csv")
    sub = m01.dropna(subset=["yoy_pct_sql", "yoy_pct_parsed_ref"])
    max_yoy_diff = (sub["yoy_pct_sql"] - sub["yoy_pct_parsed_ref"]).abs().max()
    sub2 = m01.dropna(subset=["growth_contribution_pp_sql", "growth_contribution_pp_ref"])
    max_c_diff = (sub2["growth_contribution_pp_sql"] - sub2["growth_contribution_pp_ref"]).abs().max()
    print(f"SQL vs Python 交叉核验: 同比最大差={max_yoy_diff:.6f} pp, 增长贡献最大差={max_c_diff:.6f} pp")
    assert max_yoy_diff < 0.01, f"同比交叉核验差异过大: {max_yoy_diff}"
    assert max_c_diff < 0.01, f"增长贡献交叉核验差异过大: {max_c_diff}"

    # 重分类桥方向误判校验：朴素同比为正、可比同比为负
    b05 = pd.read_csv(METRICS_DIR / "05_unit_cost_restatement_bridge.csv")
    naive_y = float(b05.loc[0, "apparent_yoy_naive_pct"])
    true_y = float(b05.loc[0, "true_comparable_yoy_pct"])
    assert naive_y > 4 and true_y < 0, f"重分类方向误判信号异常: naive={naive_y}, true={true_y}"
    print(f"重分类还原校验: 2022粽子单位成本表观同比 {naive_y:+.2f}% vs 还原后真实可比同比 {true_y:+.2f}%")
    con.close()


if __name__ == "__main__":
    main()
