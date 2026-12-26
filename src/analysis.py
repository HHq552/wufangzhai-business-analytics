"""业务分析、Point-in-Time 无泄漏回测与节令解释性建模。

核心方法论：
1. 用招股书 2019Q1–2021Q4 直接披露的分季主营收入 + 2022Q1–2026Q3 季度经营公告产品维度加总，
   构建 31 个连续单季度主营收入序列（主营收入不受运输费用重分类影响，2019–2026 收入口径一致）。
2. Point-in-Time（时点无偏）回测：
   站在每个测试季度末 `as_of = quarter_end_date(t)` 往回看，只允许使用 `manifest.disclosure_date <= as_of`
   已经公开披露的经营数据公告和招股书来重建当期可知的单季收入序列 `K(as_of)`。
   模型训练样本与滞后特征只能取自 `K(as_of)` 与预测期公历日历（公历农历日期事前天文确定）。
   测试区间为 2023Q3–2026Q3 共 13 个季度（此前 2023Q1/Q2 在严格季末时点 `t-4` 单季尚未公开披露，
   为保证所有基线与主模型在同一组测试点上公平可比，统一评估区间从 2023Q3 起，并把 2023Q1/Q2 信息可用性写入审计表）。
3. 明确区分“事前实时预测（out-of-sample backtest）”与“事后解释回归（in-sample explanatory OLS）”。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge, RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
import statsmodels.api as sm

from src.config import DATA_DIR, EXTERNAL_DIR, PROCESSED_DIR

ANALYSIS_DIR = PROCESSED_DIR / "analysis"

QEND_MAP = {1: "{y}-03-31", 2: "{y}-06-30", 3: "{y}-09-30", 4: "{y}-12-31"}


def load_pit_sources() -> dict:
    manifest = pd.read_csv(DATA_DIR / "manifest.csv")
    ops_meta = manifest[manifest["category"] == "经营数据公告"]
    ytd_dis = pd.read_csv(PROCESSED_DIR / "operating_revenue_ytd_disclosed.csv")
    tot = ytd_dis[
        (ytd_dis["dimension"] == "product")
        & (ytd_dis["item_std"].isin(["合计", "总计"]))
    ].drop_duplicates("ann_id").copy()
    # 关联正式公告披露日期（以 manifest 为准）
    tot = tot.drop(columns=["disclosure_date"], errors="ignore").merge(
        ops_meta[["ann_id", "disclosure_date"]], on="ann_id", how="left"
    )
    ipo_q = pd.read_csv(PROCESSED_DIR / "ipo_quarterly_main_revenue.csv")
    ipo_date = str(manifest[manifest["category"] == "招股说明书"]["disclosure_date"].iloc[0])
    return {"tot": tot, "ipo_q": ipo_q, "ipo_date": ipo_date}


def known_single_quarters(as_of: str, pit: dict) -> dict[tuple[int, int], float]:
    """站在 as_of 日期（含当日之前已披露公告），返回所有可精确确定的单季主营收入 {(year, q): rev_wan}。"""
    ts = pd.Timestamp(as_of)
    sub = pit["tot"][pit["tot"]["disclosure_date"] <= as_of]
    known_ytd: dict[tuple[int, int], float] = {}
    for _, r in sub.iterrows():
        y, cq = int(r["fiscal_year"]), int(r["cum_quarter"])
        known_ytd[(y, cq)] = float(r["revenue_curr_wan"])
        py, pcq = y - 1, cq
        if not pd.isna(r["revenue_prior_wan"]):
            # 同一 (y,cq) 重叠期可比列与当期列差异已为 0，用当期优先覆盖键
            if (py, pcq) not in known_ytd:
                known_ytd[(py, pcq)] = float(r["revenue_prior_wan"])
    qmap: dict[tuple[int, int], float] = {}
    if as_of >= pit["ipo_date"]:
        for _, r in pit["ipo_q"].iterrows():
            qmap[(int(r["fiscal_year"]), int(r["quarter"]))] = float(r["main_revenue_wan"])
    for y in range(2022, 2027):
        for q in range(1, 5):
            if q == 1 and (y, 1) in known_ytd:
                qmap[(y, 1)] = known_ytd[(y, 1)]
            elif q == 2 and (y, 2) in known_ytd and (y, 1) in known_ytd:
                qmap[(y, 2)] = known_ytd[(y, 2)] - known_ytd[(y, 1)]
            elif q == 3 and (y, 3) in known_ytd and (y, 2) in known_ytd:
                qmap[(y, 3)] = known_ytd[(y, 3)] - known_ytd[(y, 2)]
            elif q == 4 and (y, 4) in known_ytd and (y, 3) in known_ytd:
                qmap[(y, 4)] = known_ytd[(y, 4)] - known_ytd[(y, 3)]
    return qmap


def calendar_features_for(y: int, q: int, hol_map: dict) -> dict[str, float]:
    """用于对数同比 log(y_t / y_{t-4}) 的错位特征（基准 SNaive 即预测对数同比=0）。"""
    h = hol_map[y]
    h_prev = hol_map.get(y - 1)
    days_pre_q2 = float(h["duanwu_days_before_q2_end"])
    ma_in_q4 = float(h["midautumn_in_q4_flag"])
    # 中秋相对去年的跨季迁移（如2020中秋在Q4→2021回Q3，2025中秋在Q4→2026回Q3）
    prev_ma_in_q4 = float(h_prev["midautumn_in_q4_flag"]) if h_prev is not None else 0.0
    prev_duanwu_days = float(h_prev["duanwu_days_before_q2_end"]) if h_prev is not None else 18.0
    duanwu_days_chg_vs_ly = days_pre_q2 - prev_duanwu_days
    ma_shift_q3_vs_ly = (ma_in_q4 if q == 3 else 0.0) - (prev_ma_in_q4 if q == 3 else 0.0)
    return {
        "q2_duanwu_window_idx": (days_pre_q2 - 18.0) if q == 2 else 0.0,
        "q2_duanwu_days_chg_vs_ly": duanwu_days_chg_vs_ly if q == 2 else 0.0,
        "q3_ma_q4_vs_lastyear": -ma_shift_q3_vs_ly if q == 3 else 0.0,  # 今年中秋落Q4而去年在Q3 → 今年Q3月饼承压
        "q3_duanwu_spillover_idx": (-duanwu_days_chg_vs_ly) if q == 3 else 0.0,  # 端午推迟→Q2未确认余量可能后移至Q3
        "q1_preholiday_shift_idx": (-duanwu_days_chg_vs_ly) if q == 1 else 0.0,
        "q4_ma_in_q4_absorb": ma_in_q4 if q == 4 else 0.0,
    }


FEATURE_COLS_CAL = [
    "q2_duanwu_window_idx", "q2_duanwu_days_chg_vs_ly",
    "q3_ma_q4_vs_lastyear", "q3_duanwu_spillover_idx", "q1_preholiday_shift_idx",
    "q4_ma_in_q4_absorb",
]


def last_known_yoy(k: dict[tuple[int, int], float], target: tuple[int, int]) -> float:
    keys = sorted([kk for kk in k if kk < target], key=lambda x: x[0] * 4 + x[1], reverse=True)
    for y, q in keys:
        if (y - 1, q) in k and k[(y - 1, q)] > 0:
            return (k[(y, q)] / k[(y - 1, q)] - 1.0) * 100.0
    return 0.0


def build_feature_matrix(k: dict, targets: list[tuple[int, int]], hol_map: dict, use_momentum: bool, target_yoy_map: dict | None = None) -> pd.DataFrame:
    """构建 log(y_t / y_{t-4}) 训练/预测特征表。训练样本要求 (y-1, q) 也在 K(as_of) 内已知，杜绝任何未披露值。"""
    rows = []
    for y, q in targets:
        if (y, q) not in k or (y - 1, q) not in k or k[(y - 1, q)] <= 0:
            continue
        fd = calendar_features_for(y, q, hol_map)
        if use_momentum:
            fd["yoy_last_known"] = last_known_yoy(k, (y, q))
        fd["target_log_ratio"] = np.log(k[(y, q)] / k[(y - 1, q)])
        fd["y_lag4_wan"] = k[(y - 1, q)]
        fd["target_key"] = f"{y}Q{q}"
        rows.append(fd)
    return pd.DataFrame(rows)


def run_backtest(main31: pd.DataFrame, hol: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    pit = load_pit_sources()
    hol_map = {int(r["fiscal_year"]): r for _, r in hol.iterrows()}
    actual_map = {(int(r.fiscal_year), int(r.quarter)): float(r.main_revenue_wan) for _, r in main31.iterrows()}

    test_quarters = [(y, q) for y in range(2023, 2027) for q in range(1, 5) if (y, q) <= (2026, 3)]
    audit_rows = []
    for y, q in test_quarters:
        as_of = QEND_MAP[q].format(y=y)
        k = known_single_quarters(as_of, pit)
        kqs = sorted(k.keys(), key=lambda x: x[0] * 4 + x[1])
        last_k = kqs[-1] if kqs else (0, 0)
        audit_rows.append({
            "target_quarter_key": f"{y}Q{q}", "as_of_quarter_end": as_of,
            "n_known_single_quarters": len(k), "last_known_quarter": f"{last_k[0]}Q{last_k[1]}",
            "last_known_lag_quarters": ((y - last_k[0]) * 4 + (q - last_k[1])),
            "yoy_of_last_known_available": (last_k[0] - 1, last_k[1]) in k,
            "t_minus_4_available": (y - 1, q) in k,
            "in_official_backtest_set": (y, q) >= (2023, 3),
        })
    audit_df = pd.DataFrame(audit_rows)

    pred_rows = []
    for y, q in test_quarters:
        if (y, q) < (2023, 3):
            continue
        qkey = f"{y}Q{q}"
        as_of = QEND_MAP[q].format(y=y)
        k = known_single_quarters(as_of, pit)
        k_sorted = sorted(k.keys(), key=lambda x: x[0] * 4 + x[1])
        actual = actual_map[(y, q)]

        # 训练目标：只用 K(as_of) 中已知的单季；特征同理基于 K(as_of)
        all_known_targets = k_sorted
        # 基线 1：季节朴素 SNaive (y_{t-4})
        snaive_pred = k.get((y - 1, q), np.nan)
        # 基线 2：趋势修正季节朴素（取最近最多 4 个已知且有同比的季度增速均值作为漂移系数）
        yoy_list = []
        for yy, qq in reversed(k_sorted):
            if (yy - 1, qq) in k and k[(yy - 1, qq)] > 0:
                yoy_list.append(k[(yy, qq)] / k[(yy - 1, qq)])
            if len(yoy_list) >= 4:
                break
        drift_ratio = float(np.mean(yoy_list)) if yoy_list else 1.0
        drift_pred = snaive_pred * drift_ratio

        # 对数同比目标 (log(y_t / y_{t-4}))，消除 Q2 大体量对损失函数的主导；SNaive 等价于预测对数同比=0
        y_lag4 = float(k[(y - 1, q)])

        # 模型 3：比例 OLS（季节哑变量 + 线性趋势，预测对数同比，只用已知历史训练）
        tr_base = build_feature_matrix(k, all_known_targets, hol_map, use_momentum=False)
        Xtr_b = pd.DataFrame([{
            "q2": float(int(tk.split("Q")[1]) == 2), "q3": float(int(tk.split("Q")[1]) == 3), "q4": float(int(tk.split("Q")[1]) == 4),
            "trend": (int(tk.split("Q")[0]) - 2019 + int(tk.split("Q")[1]) / 4.0),
        } for tk in tr_base["target_key"]])
        ytr_b = tr_base["target_log_ratio"].values
        xt_b = pd.DataFrame([{"q2": float(q == 2), "q3": float(q == 3), "q4": float(q == 4), "trend": (y - 2019 + q / 4.0)}])
        ols_m = LinearRegression().fit(Xtr_b.values, ytr_b)
        ols_pred = y_lag4 * float(np.exp(np.clip(ols_m.predict(xt_b.values)[0], -1.0, 1.0)))

        # 模型 4：RidgeCV 节日日历错位对数同比模型（alpha 在训练折内部 LOOCV 选取，无测试集调参泄漏）
        tr_cal = build_feature_matrix(k, all_known_targets, hol_map, use_momentum=False)
        te_cal = build_feature_matrix({**k, (y, q): y_lag4}, [(y, q)], hol_map, use_momentum=False)
        alphas = [0.01, 0.1, 1.0, 10.0, 50.0, 200.0]
        pipe_cal = Pipeline([("scaler", StandardScaler()), ("ridge", RidgeCV(alphas=alphas))])
        pipe_cal.fit(tr_cal[FEATURE_COLS_CAL].values, tr_cal["target_log_ratio"].values)
        pred_lr_cal = float(np.clip(pipe_cal.predict(te_cal[FEATURE_COLS_CAL].values)[0], -1.0, 1.0))
        ridge_cal_pred = y_lag4 * float(np.exp(pred_lr_cal))

        # 模型 5：RidgeCV 节日日历 + 滞后已知动量
        tr_mom = build_feature_matrix(k, all_known_targets, hol_map, use_momentum=True)
        te_mom = build_feature_matrix({**k, (y, q): y_lag4}, [(y, q)], hol_map, use_momentum=True)
        mom_cols = FEATURE_COLS_CAL + ["yoy_last_known"]
        pipe_mom = Pipeline([("scaler", StandardScaler()), ("ridge", RidgeCV(alphas=alphas))])
        pipe_mom.fit(tr_mom[mom_cols].values, tr_mom["target_log_ratio"].values)
        pred_lr_mom = float(np.clip(pipe_mom.predict(te_mom[mom_cols].values)[0], -1.0, 1.0))
        ridge_mom_pred = y_lag4 * float(np.exp(pred_lr_mom))

        models_preds = {
            "季节朴素SNaive(y_t-4)": snaive_pred,
            "漂移修正季节朴素": drift_pred,
            "对数同比OLS季节+趋势": ols_pred,
            "RidgeCV节日日历错位(对数同比)": ridge_cal_pred,
            "RidgeCV日历+滞后动量(对数同比)": ridge_mom_pred,
        }
        for mname, pv in models_preds.items():
            pred_rows.append({
                "quarter_key": qkey, "fiscal_year": y, "quarter": q, "as_of_date": as_of,
                "model": mname, "actual_wan": actual, "predicted_wan": pv,
                "error_wan": pv - actual, "abs_error_wan": abs(pv - actual),
                "ape_pct": abs(pv - actual) / actual * 100.0,
                "n_train_quarters_available_at_asof": len(all_known_targets),
            })

    pred_df = pd.DataFrame(pred_rows)
    # 信息泄漏强制审计断言：训练时点可知季数必须不超过 28（2019Q1至测试季前）；as_of 不早于实际季内
    assert all(int(r["n_train_quarters_available_at_asof"]) < (int(r["fiscal_year"]) - 2019) * 4 + int(r["quarter"]) for _, r in pred_df.iterrows()), "存在目标季之后的训练样本！"
    assert pred_df["predicted_wan"].notna().all() and (pred_df["predicted_wan"] > 0).all()

    metric_rows = []
    for mname, g in pred_df.groupby("model"):
        mae = g["abs_error_wan"].mean()
        mape = g["ape_pct"].mean()
        rmse = float(np.sqrt((g["error_wan"] ** 2).mean()))
        bias = g["error_wan"].mean()
        # 剔除端午错位最剧烈季度（Q3 单季受中秋跨季影响最大）的稳健子样本 MAPE
        non_q3 = g[g["quarter"] != 3]
        metric_rows.append({
            "model": mname, "n_test_quarters": len(g),
            "MAE_wan": round(mae, 2), "MAPE_pct": round(mape, 2), "RMSE_wan": round(rmse, 2),
            "mean_bias_wan": round(bias, 2),
            "MAPE_excl_Q3_pct": round(non_q3["ape_pct"].mean(), 2),
            "Q1_MAPE_pct": round(g[g.quarter == 1]["ape_pct"].mean(), 2),
            "Q2_MAPE_pct": round(g[g.quarter == 2]["ape_pct"].mean(), 2),
            "Q3_MAPE_pct": round(g[g.quarter == 3]["ape_pct"].mean(), 2),
            "Q4_MAPE_pct": round(g[g.quarter == 4]["ape_pct"].mean(), 2),
        })
    met_df = pd.DataFrame(metric_rows).sort_values("MAPE_pct").reset_index(drop=True)
    return pred_df, met_df, audit_df


def run_explanatory_ols(main31: pd.DataFrame, hol: pd.DataFrame, weather_q: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """事后解释性回归（非实时预测）：解释 2019Q1–2026Q3 单季主营收入的季节与节日跨季漂移结构。"""
    hol_map = {int(r["fiscal_year"]): r for _, r in hol.iterrows()}
    df = main31.merge(weather_q, on="quarter_key", how="left", suffixes=("", "_w"))
    rows = []
    for _, r in df.iterrows():
        y, q = int(r["fiscal_year"]), int(r["quarter"])
        h = hol_map[y]
        rows.append({
            "q2_flag": int(q == 2), "q3_flag": int(q == 3), "q4_flag": int(q == 4),
            "duanwu_late_compress_q2": (18.0 - float(h["duanwu_days_before_q2_end"])) if q == 2 else 0.0,
            "midautumn_in_q4_for_q3": int(q == 3 and int(h["midautumn_in_q4_flag"]) == 1),
            "spring_shift_for_q1": float(h["spring_festival_shift_yoy_days"]) if q == 1 else 0.0,
        })
    X = pd.DataFrame(rows)
    y = np.log(df["main_revenue_wan"].values)  # 对数收入：系数可直接解释为近似百分比弹性
    Xc = sm.add_constant(X)
    model = sm.OLS(y, Xc).fit(cov_type="HC1")  # 异方差稳健标准误
    coef_df = pd.DataFrame({
        "term": list(model.params.index),
        "coef_log_points": model.params.values,
        "multiplier_exp_coef": np.exp(model.params.values),
        "pct_diff_vs_base": (np.exp(model.params.values) - 1.0) * 100.0,
        "robust_se_hc1": model.bse.values,
        "t_value": model.tvalues.values,
        "p_value": model.pvalues.values,
    })
    meta = {
        "model_type": "In-sample explanatory OLS on log(main revenue) with HC1 robust SE — NOT a real-time forecast",
        "n_obs": int(model.nobs), "r_squared": round(float(model.rsquared), 4),
        "adj_r_squared": round(float(model.rsquared_adj), 4),
    }
    return coef_df, meta


def build_main_31q() -> pd.DataFrame:
    ipoq = pd.read_csv(PROCESSED_DIR / "ipo_quarterly_main_revenue.csv")
    opq = pd.read_csv(PROCESSED_DIR / "operating_revenue_quarterly.csv")
    rows = []
    for _, r in ipoq.iterrows():
        rows.append({
            "quarter_key": r["quarter_key"], "fiscal_year": int(r["fiscal_year"]), "quarter": int(r["quarter"]),
            "main_revenue_wan": round(float(r["main_revenue_wan"]), 2),
            "source_scope": "招股说明书直接披露单季主营收入", "source_url": r["source_url"],
        })
    sub = opq[opq["dimension"] == "product"].groupby(["fiscal_year", "quarter", "quarter_key", "quarter_end_date", "source_url"], as_index=False)["revenue_quarter_wan"].sum()
    for _, r in sub.iterrows():
        rows.append({
            "quarter_key": r["quarter_key"], "fiscal_year": int(r["fiscal_year"]), "quarter": int(r["quarter"]),
            "main_revenue_wan": round(float(r["revenue_quarter_wan"]), 2),
            "source_scope": "季度经营数据公告4类产品收入加总（与合计勾稽一致）", "source_url": r["source_url"],
        })
    df = pd.DataFrame(rows).sort_values(["fiscal_year", "quarter"]).reset_index(drop=True)
    assert len(df) == 31 and df["main_revenue_wan"].notna().all()
    df["revenue_yoy_pct"] = np.nan
    df["revenue_qoq_pct"] = np.nan
    for i, r in df.iterrows():
        prev_y = df[(df.fiscal_year == r.fiscal_year - 1) & (df.quarter == r.quarter)]
        if len(prev_y):
            df.at[i, "revenue_yoy_pct"] = round((r.main_revenue_wan / prev_y.iloc[0].main_revenue_wan - 1.0) * 100, 2)
        if i > 0:
            df.at[i, "revenue_qoq_pct"] = round((r.main_revenue_wan / df.at[i - 1, "main_revenue_wan"] - 1.0) * 100, 2)
    return df


def build_extra_analysis(main31: pd.DataFrame, hol: pd.DataFrame, weather_win: pd.DataFrame) -> dict[str, pd.DataFrame]:
    out = {}
    opq = pd.read_csv(PROCESSED_DIR / "operating_revenue_quarterly.csv")

    # 1) 小基数陷阱典型案例 + 当季真引擎
    ex_keys = [
        ("2024Q2", "product", "月饼系列"),
        ("2024Q1", "region", "东北"),
        ("2025Q1", "product", "月饼系列"),
        ("2024Q2", "channel", "连锁门店"),
        ("2026Q3", "product", "月饼系列"),
        ("2026Q3", "channel", "电子商务"),
        ("2026Q3", "channel", "经销商"),
        ("2026Q3", "product", "粽子系列"),
    ]
    ex_rows = []
    for qk, dim, it in ex_keys:
        s = opq[(opq.quarter_key == qk) & (opq.dimension == dim) & (opq.item_std == it)]
        if len(s):
            r = s.iloc[0]
            ex_rows.append({
                "quarter_key": qk, "dimension": dim, "item_std": it,
                "revenue_quarter_wan": r["revenue_quarter_wan"],
                "yoy_pct": r["revenue_quarter_yoy_pct"],
                "delta_revenue_wan": r["delta_revenue_wan_yoy"],
                "growth_contribution_pp": r["growth_contribution_pp"],
                "share_within_dimension_pct": r["share_within_dimension_pct"],
                "case_tag": "小基数高增速（同比惊人但绝对拉动极小）" if abs(r["growth_contribution_pp"] or 0) < 0.5 and abs(r["revenue_quarter_yoy_pct"] or 0) > 100 else "主增长引擎（绝对增量贡献显著）",
            })
    out["small_base_trap_examples"] = pd.DataFrame(ex_rows)

    # 2) 单商年均贡献测算（经销商渠道年度收入 / 当年平均经销商数）
    ch_ytd = pd.read_csv(PROCESSED_DIR / "operating_revenue_ytd_standardized.csv")
    iv = pd.read_csv(PROCESSED_DIR / "dealer_flow_intervals.csv")
    iv_tot = iv[iv["is_total"]]
    dealer_yr_rows = []
    for y in range(2022, 2026):
        fy = ytd_lookup(ch_ytd, y, 4, "channel", "经销商")
        ecom = ytd_lookup(ch_ytd, y, 4, "channel", "电子商务")
        s_start = iv_tot[(iv_tot.start_year == y) & (iv_tot.end_q == 1)]["start_dealers"]
        start_n = float(s_start.iloc[0]) if len(s_start) else float(iv_tot[(iv_tot.interval_label == "2022Q1-Q3")]["start_dealers"].iloc[0])
        # 年末期末取 Q4 窗口期末；对于 2022 取 2022Q4 期末
        q4w = iv_tot[(iv_tot.end_year == y) & (iv_tot.end_q == 4)]
        if len(q4w):
            end_n = float(q4w.iloc[0]["end_dealers"])
        avg_n = (start_n + end_n) / 2.0
        dealer_yr_rows.append({
            "fiscal_year": y, "dealer_channel_revenue_wan": round(fy, 2), "ecom_channel_revenue_wan": round(ecom, 2),
            "dealer_start": start_n, "dealer_end": end_n, "dealer_avg": avg_n,
            "avg_revenue_per_dealer_wan": round(fy / avg_n, 2) if avg_n else np.nan,
            "dealer_rev_share_in_main_pct": np.nan,
        })
    dfr = pd.DataFrame(dealer_yr_rows)
    for i, r in dfr.iterrows():
        y = int(r.fiscal_year)
        main_fy = ch_ytd[(ch_ytd.dimension == "product") & (ch_ytd.fiscal_year == y) & (ch_ytd.cum_quarter == 4)]["revenue_ytd_wan"].sum()
        dfr.at[i, "dealer_rev_share_in_main_pct"] = round(r.dealer_channel_revenue_wan / main_fy * 100, 2)
    out["single_dealer_productivity"] = dfr

    # 3) 2026 渠道/产品边际拐点象限（累计同比 vs 单季同比）
    m2 = pd.read_csv(PROCESSED_DIR / "metrics" / "02_ytd_vs_single_quarter_divergence.csv")
    c26 = m2[(m2.quarter_key == "2026Q3")].copy()
    # 补 2022–2025 渠道收入 CAGR
    cagr_map = {}
    for dim, it in c26[["dimension", "item_std"]].drop_duplicates().values:
        if dim == "main_total":
            r22 = main31[main31.fiscal_year == 2022]["main_revenue_wan"].sum()
            r25 = main31[main31.fiscal_year == 2025]["main_revenue_wan"].sum()
        else:
            v22 = ytd_lookup(ch_ytd, 2022, 4, dim, it)
            v25 = ytd_lookup(ch_ytd, 2025, 4, dim, it)
            r22, r25 = v22, v25
        cagr_map[(dim, it)] = round(((r25 / r22) ** (1 / 3) - 1) * 100, 2) if r22 and r25 else np.nan
    c26["rev_cagr_2022_2025_pct"] = [cagr_map.get((d, i)) for d, i in zip(c26["dimension"], c26["item_std"])]
    out["channel_growth_matrix_2026"] = c26

    # 4) 节令外部冲击汇总（2019–2026 年端午缓冲天数、偏移、天气与 Q1–Q3 同比）
    rows_h = []
    for _, h in hol.iterrows():
        y = int(h.fiscal_year)
        sub_y = main31[main31.fiscal_year == y].set_index("quarter")["revenue_yoy_pct"]
        ww = weather_win[weather_win.fiscal_year == y]
        pre30t = float(ww.iloc[0]["pre30d_temp_mean_c"]) if len(ww) else np.nan
        pre60t = float(ww.iloc[0]["pre60d_temp_mean_c"]) if len(ww) else np.nan
        rows_h.append({
            "fiscal_year": y, "duanwu_date": h.duanwu_date,
            "duanwu_days_before_q2_end": h.duanwu_days_before_q2_end,
            "duanwu_shift_yoy_days": h.duanwu_shift_yoy_days,
            "midautumn_date": h.midautumn_date, "midautumn_quarter": h.midautumn_quarter,
            "pre60d_temp_mean_c": pre60t, "pre30d_temp_mean_c": pre30t,
            "q1_main_rev_yoy_pct": float(sub_y.get(1, np.nan)),
            "q2_main_rev_yoy_pct": float(sub_y.get(2, np.nan)),
            "q3_main_rev_yoy_pct": float(sub_y.get(3, np.nan)),
        })
    out["external_holiday_impact_summary"] = pd.DataFrame(rows_h)
    return out


def ytd_lookup(df: pd.DataFrame, y: int, cq: int, dim: str, item: str) -> float:
    s = df[(df.fiscal_year == y) & (df.cum_quarter == cq) & (df.dimension == dim) & (df.item_std == item)]
    return float(s.iloc[0]["revenue_ytd_wan"]) if len(s) else np.nan


def main() -> None:
    import json
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    main31 = build_main_31q()
    hol = pd.read_csv(EXTERNAL_DIR / "holiday_calendar.csv")
    weather_q = pd.read_csv(EXTERNAL_DIR / "weather_quarterly_jiaxing.csv")
    weather_win = pd.read_csv(EXTERNAL_DIR / "weather_duanwu_window.csv")

    main31.to_csv(ANALYSIS_DIR / "main_revenue_31q.csv", index=False, encoding="utf-8-sig")
    pred_df, met_df, audit_df = run_backtest(main31, hol)
    pred_df.to_csv(ANALYSIS_DIR / "backtest_predictions.csv", index=False, encoding="utf-8-sig")
    met_df.to_csv(ANALYSIS_DIR / "backtest_metrics.csv", index=False, encoding="utf-8-sig")
    audit_df.to_csv(ANALYSIS_DIR / "backtest_information_audit.csv", index=False, encoding="utf-8-sig")

    coef_df, ols_meta = run_explanatory_ols(main31, hol, weather_q)
    coef_df.to_csv(ANALYSIS_DIR / "explanatory_seasonality_ols.csv", index=False, encoding="utf-8-sig")
    (ANALYSIS_DIR / "explanatory_ols_meta.json").write_text(json.dumps(ols_meta, ensure_ascii=False, indent=2), encoding="utf-8")

    extra = build_extra_analysis(main31, hol, weather_win)
    for name, d in extra.items():
        d.to_csv(ANALYSIS_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")
        print(f"saved analysis/{name}.csv shape={d.shape}")

    print("\n=== Point-in-Time 回测指标（测试集 2023Q3–2026Q3 共13季，严格按披露日过滤训练样本） ===")
    print(met_df.to_string(index=False))
    print("\n=== 事后解释回归（对数收入，HC1 稳健标准误，非实时预测） ===")
    print(f"R2={ols_meta['r_squared']}, Adj R2={ols_meta['adj_r_squared']}, N={ols_meta['n_obs']}")
    print(coef_df.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
