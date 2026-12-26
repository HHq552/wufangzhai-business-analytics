-- 02 单季拐点 vs 累计钝化：单季同比、YTD累计同比及动量差(momentum_gap_pp = 单季同比 - 累计同比)
WITH q AS (
    SELECT dimension, item_std, fiscal_year, quarter, quarter_key,
           fiscal_year * 4 + quarter AS qseq, revenue_quarter_wan, revenue_ytd_wan
    FROM v_operating_revenue_quarterly
    WHERE (dimension = 'product' AND item_std IN ('粽子系列', '月饼系列'))
       OR (dimension = 'channel' AND item_std IN ('电子商务', '经销商', '连锁门店', '商超'))
),
with_main AS (
    SELECT dimension, item_std, fiscal_year, quarter, quarter_key, qseq, revenue_quarter_wan, revenue_ytd_wan
    FROM q
    UNION ALL
    SELECT 'main_total' AS dimension, '主营业务收入合计' AS item_std, fiscal_year, quarter, quarter_key,
           fiscal_year * 4 + quarter AS qseq,
           SUM(revenue_quarter_wan) AS revenue_quarter_wan,
           SUM(revenue_ytd_wan) AS revenue_ytd_wan
    FROM v_operating_revenue_quarterly
    WHERE dimension = 'product'
    GROUP BY fiscal_year, quarter, quarter_key
)
SELECT
    a.quarter_key,
    a.dimension,
    a.item_std,
    a.fiscal_year,
    a.quarter,
    ROUND(a.revenue_quarter_wan, 2) AS revenue_quarter_wan,
    ROUND(a.revenue_ytd_wan, 2) AS revenue_ytd_wan,
    ROUND((a.revenue_quarter_wan / lyq.revenue_quarter_wan - 1) * 100, 2) AS yoy_single_quarter_pct,
    ROUND((a.revenue_ytd_wan / lyy.revenue_ytd_wan - 1) * 100, 2) AS yoy_ytd_pct,
    ROUND((a.revenue_quarter_wan / lyq.revenue_quarter_wan - 1) * 100
        - (a.revenue_ytd_wan / lyy.revenue_ytd_wan - 1) * 100, 2) AS momentum_gap_pp
FROM with_main a
LEFT JOIN with_main lyq
    ON a.dimension = lyq.dimension AND a.item_std = lyq.item_std AND a.qseq = lyq.qseq + 4
LEFT JOIN with_main lyy
    ON a.dimension = lyy.dimension AND a.item_std = lyy.item_std
   AND a.fiscal_year = lyy.fiscal_year + 1 AND a.quarter = lyy.quarter
ORDER BY a.qseq, a.dimension, a.item_std;
