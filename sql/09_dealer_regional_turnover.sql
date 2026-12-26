-- 09 分区域经销商换血（周转）分析：累计新增、累计退出、换血比、净流入区域排名
-- 基于互斥窗口（剔除跨期重叠累计，只累计互斥区间）：剔除2022Q1-Q3超长窗口观察2023Q1以来可比换血
WITH reg AS (
    SELECT region, months, start_dealers, added, removed, net_change, end_dealers, interval_label, start_year, start_q, end_q
    FROM v_dealer_flow_intervals
    WHERE is_total = FALSE
)
SELECT
    region,
    SUM(added) AS total_added_since_2022q1,
    SUM(removed) AS total_removed_since_2022q1,
    SUM(net_change) AS cumulative_net_change,
    ROUND(SUM(removed) * 1.0 / NULLIF(SUM(added), 0), 3) AS removal_to_addition_ratio,
    SUM(CASE WHEN (start_year > 2022 OR (start_year = 2022 AND start_q > 1)) AND months = 3 THEN added ELSE 0 END) AS added_2023q1_onwards_std_q,
    SUM(CASE WHEN (start_year > 2022 OR (start_year = 2022 AND start_q > 1)) AND months = 3 THEN removed ELSE 0 END) AS removed_2023q1_onwards_std_q,
    MAX(CASE WHEN start_year = 2026 AND end_q = 3 THEN end_dealers END) AS end_dealers_2026q3
FROM reg
GROUP BY region
ORDER BY cumulative_net_change ASC;
