-- 01 渠道单季增长拆解：同比、环比、占比、对主营增长贡献(pp)，并与解析层交叉核验
-- 增长贡献(pp) = (本季该渠道收入 - 去年同季该渠道收入) / 去年同季主营收入合计 * 100
WITH ch AS (
    SELECT fiscal_year, quarter, fiscal_year * 4 + quarter AS qseq,
           quarter_key, item_std, revenue_quarter_wan,
           revenue_quarter_yoy_pct AS yoy_pct_ref, growth_contribution_pp AS contrib_pp_ref
    FROM v_operating_revenue_quarterly
    WHERE dimension = 'channel'
),
main_rev AS (
    SELECT fiscal_year, quarter, fiscal_year * 4 + quarter AS qseq,
           SUM(revenue_quarter_wan) AS main_rev_q
    FROM v_operating_revenue_quarterly
    WHERE dimension = 'product'
    GROUP BY fiscal_year, quarter
),
dim_tot AS (
    SELECT fiscal_year, quarter, SUM(revenue_quarter_wan) AS channel_total_q
    FROM ch
    GROUP BY fiscal_year, quarter
)
SELECT
    c.quarter_key,
    c.item_std AS channel,
    ROUND(c.revenue_quarter_wan, 2) AS revenue_quarter_wan,
    ROUND(m.main_rev_q, 2) AS main_revenue_quarter_wan,
    ROUND(c.revenue_quarter_wan / t.channel_total_q * 100, 4) AS share_within_channel_pct,
    ROUND((c.revenue_quarter_wan / ly.revenue_quarter_wan - 1) * 100, 4) AS yoy_pct_sql,
    ROUND(c.yoy_pct_ref, 4) AS yoy_pct_parsed_ref,
    ROUND((c.revenue_quarter_wan / pq.revenue_quarter_wan - 1) * 100, 4) AS qoq_pct_sql,
    ROUND(c.revenue_quarter_wan - ly.revenue_quarter_wan, 2) AS delta_revenue_wan_yoy,
    ROUND((c.revenue_quarter_wan - ly.revenue_quarter_wan) / ml.main_rev_q * 100, 4) AS growth_contribution_pp_sql,
    ROUND(c.contrib_pp_ref, 4) AS growth_contribution_pp_ref
FROM ch c
LEFT JOIN ch ly ON c.qseq = ly.qseq + 4 AND c.item_std = ly.item_std
LEFT JOIN ch pq ON c.qseq = pq.qseq + 1 AND c.item_std = pq.item_std
LEFT JOIN main_rev m ON c.qseq = m.qseq
LEFT JOIN main_rev ml ON c.qseq = ml.qseq + 4
LEFT JOIN dim_tot t ON c.qseq = t.fiscal_year * 4 + t.quarter
ORDER BY c.qseq, c.item_std;
