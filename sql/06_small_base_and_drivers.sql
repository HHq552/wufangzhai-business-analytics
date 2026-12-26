-- 06 “高增速声量 vs 真实增长贡献”对照：找出同比翻倍但对主营拉动极弱的小基数陷阱，并对标真正主引擎
WITH all_items AS (
    SELECT dimension, item_std, quarter_key, fiscal_year, quarter,
           revenue_quarter_wan, revenue_quarter_yoy_pct AS yoy_pct,
           delta_revenue_wan_yoy, growth_contribution_pp AS contrib_pp,
           share_within_dimension_pct AS share_pct
    FROM v_operating_revenue_quarterly
    WHERE revenue_quarter_yoy_pct IS NOT NULL
),
ranked_hype AS (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY quarter_key ORDER BY yoy_pct DESC NULLS LAST) AS yoy_rank_in_quarter,
           ROW_NUMBER() OVER (PARTITION BY quarter_key ORDER BY contrib_pp DESC NULLS LAST) AS contrib_rank_in_quarter
    FROM all_items
),
top_contrib AS (
    SELECT * FROM ranked_hype
)
SELECT
    '小基数高增速陷阱(yoy_top且贡献<0.5pp)' AS sample_type,
    h.quarter_key, h.dimension, h.item_std,
    ROUND(h.revenue_quarter_wan, 2) AS revenue_quarter_wan,
    ROUND(h.yoy_pct, 2) AS yoy_pct,
    ROUND(h.delta_revenue_wan_yoy, 2) AS delta_revenue_wan,
    ROUND(h.contrib_pp, 4) AS growth_contribution_pp,
    h.yoy_rank_in_quarter,
    NULL AS contrib_rank_in_quarter
FROM ranked_hype h
WHERE h.yoy_pct > 100 AND ABS(h.contrib_pp) < 0.5 AND h.yoy_rank_in_quarter <= 3
UNION ALL
SELECT
    '真实主增长引擎(当季贡献Top3)' AS sample_type,
    c.quarter_key, c.dimension, c.item_std,
    ROUND(c.revenue_quarter_wan, 2) AS revenue_quarter_wan,
    ROUND(c.yoy_pct, 2) AS yoy_pct,
    ROUND(c.delta_revenue_wan_yoy, 2) AS delta_revenue_wan,
    ROUND(c.contrib_pp, 4) AS growth_contribution_pp,
    c.yoy_rank_in_quarter,
    c.contrib_rank_in_quarter
FROM top_contrib c
WHERE c.contrib_rank_in_quarter <= 3 AND c.quarter_key >= '2025Q1'
ORDER BY quarter_key, sample_type DESC, growth_contribution_pp DESC;
