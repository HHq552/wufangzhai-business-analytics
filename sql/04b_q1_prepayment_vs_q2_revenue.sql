-- 04b Q1 末打款蓄水指标（合同负债）对当年 Q2 收入的先行指示对照（n=4，描述性小样本，不作因果宣称）
WITH bs_q1 AS (
    SELECT fiscal_year, contract_liab_end_wan, inventory_end_wan
    FROM v_quarterly_financials
    WHERE quarter = 1 AND inventory_end_wan IS NOT NULL
),
main_q AS (
    SELECT fiscal_year, quarter, SUM(revenue_quarter_wan) AS rev_wan
    FROM v_operating_revenue_quarterly
    WHERE dimension = 'product'
    GROUP BY fiscal_year, quarter
),
zz_q AS (
    SELECT fiscal_year, quarter, revenue_quarter_wan AS zongzi_rev_wan
    FROM v_operating_revenue_quarterly
    WHERE dimension = 'product' AND item_std = '粽子系列'
)
SELECT
    q1.fiscal_year,
    ROUND(q1.contract_liab_end_wan, 2) AS q1_end_contract_liab_wan,
    ROUND((q1.contract_liab_end_wan / l1.contract_liab_end_wan - 1) * 100, 2) AS q1_contract_liab_yoy_pct,
    ROUND(q1.inventory_end_wan, 2) AS q1_end_inventory_wan,
    ROUND((q1.inventory_end_wan / l1.inventory_end_wan - 1) * 100, 2) AS q1_inventory_yoy_pct,
    ROUND(m2.rev_wan, 2) AS q2_main_rev_wan,
    ROUND((m2.rev_wan / l2.rev_wan - 1) * 100, 2) AS q2_main_rev_yoy_pct,
    ROUND(z2.zongzi_rev_wan, 2) AS q2_zongzi_rev_wan,
    ROUND((z2.zongzi_rev_wan / lz.zongzi_rev_wan - 1) * 100, 2) AS q2_zongzi_rev_yoy_pct
FROM bs_q1 q1
LEFT JOIN bs_q1 l1 ON q1.fiscal_year = l1.fiscal_year + 1
LEFT JOIN main_q m2 ON q1.fiscal_year = m2.fiscal_year AND m2.quarter = 2
LEFT JOIN main_q l2 ON m2.fiscal_year = l2.fiscal_year + 1 AND l2.quarter = 2
LEFT JOIN zz_q z2 ON q1.fiscal_year = z2.fiscal_year AND z2.quarter = 2
LEFT JOIN zz_q lz ON z2.fiscal_year = lz.fiscal_year + 1 AND lz.quarter = 2
WHERE (q1.contract_liab_end_wan / l1.contract_liab_end_wan - 1) IS NOT NULL
ORDER BY q1.fiscal_year;
