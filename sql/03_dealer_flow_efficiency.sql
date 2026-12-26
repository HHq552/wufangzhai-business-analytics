-- 03 全国经销商流量窗口效率：窗口月数归一化的月均新增/月均退出、窗口流失率与年化流失率
SELECT
    interval_label,
    window_type,
    months,
    start_dealers,
    added,
    removed,
    net_change,
    end_dealers,
    ROUND(added_per_month, 2) AS added_per_month,
    ROUND(removed_per_month, 2) AS removed_per_month,
    ROUND(net_change / months, 2) AS net_change_per_month,
    ROUND(removed * 100.0 / NULLIF(start_dealers, 0), 2) AS removed_rate_window_pct,
    ROUND((removed / months) * 12.0 / NULLIF(start_dealers, 0) * 100, 2) AS removed_rate_annualized_simple_pct,
    CASE WHEN net_change > 0 THEN '净扩张' WHEN net_change = 0 THEN '净持平' ELSE '净收缩' END AS window_phase
FROM v_dealer_flow_intervals
WHERE is_total = TRUE
ORDER BY start_year, start_q;
