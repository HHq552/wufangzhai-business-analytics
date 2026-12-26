WITH bs_q AS (
    SELECT q.fiscal_year, q.quarter, q.quarter_key,
           q.inventory_end_wan, q.contract_liab_end_wan, q.ar_end_wan,
           q.operating_cost_total_wan, q.revenue_total_wan, q.selling_expense_wan
    FROM v_quarterly_financials q
    WHERE q.inventory_end_wan IS NOT NULL
)
-- 单独输出全部可得时点，并给 Q1 末时点对齐当年 Q2 同比
SELECT
    b.quarter_key,
    b.quarter,
    ROUND(b.inventory_end_wan, 2) AS inventory_end_wan,
    ROUND(b.contract_liab_end_wan, 2) AS contract_liab_end_wan,
    ROUND(b.contract_liab_end_wan / NULLIF(b.revenue_total_wan, 0), 3) AS contract_liab_to_quarter_rev,
    ROUND(b.inventory_end_wan / NULLIF(b.operating_cost_total_wan, 0) * 90.0, 1) AS inventory_days_on_period_cost,
    ROUND((b.inventory_end_wan / prev_y.inv - 1) * 100, 2) AS inventory_yoy_pct,
    ROUND((b.contract_liab_end_wan / prev_y.cl - 1) * 100, 2) AS contract_liab_yoy_pct
FROM bs_q b
LEFT JOIN (
    SELECT fiscal_year, quarter, inventory_end_wan AS inv, contract_liab_end_wan AS cl
    FROM bs_q
) prev_y ON b.fiscal_year = prev_y.fiscal_year + 1 AND b.quarter = prev_y.quarter
ORDER BY b.fiscal_year, b.quarter;
