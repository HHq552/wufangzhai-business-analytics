-- 07 年度盈利、自产委外与集中度多维概览（2022–2025 同口径，含运输履约成本）
WITH prod AS (
    SELECT fiscal_year, item_std, revenue_wan, cost_wan, gross_margin_pct
    FROM v_annual_segment_finance
    WHERE dimension = 'product' AND caliber LIKE '年报当期%'
),
ch AS (
    SELECT fiscal_year, item_std, revenue_wan, cost_wan, gross_margin_pct
    FROM v_annual_segment_finance
    WHERE dimension = 'channel' AND caliber LIKE '年报当期%'
),
main_tot AS (
    SELECT fiscal_year, SUM(revenue_wan) AS main_rev, SUM(cost_wan) AS main_cost
    FROM prod
    GROUP BY fiscal_year
)
SELECT
    p.fiscal_year,
    p.item_std AS product,
    ROUND(p.revenue_wan, 2) AS product_revenue_wan,
    ROUND(p.gross_margin_pct, 2) AS product_gm_pct,
    ROUND(p.revenue_wan / m.main_rev * 100, 2) AS share_of_main_revenue_pct,
    ROUND((1 - m.main_cost / m.main_rev) * 100, 2) AS main_overall_gm_pct,
    ROUND((SELECT gross_margin_pct FROM ch c WHERE c.fiscal_year = p.fiscal_year AND c.item_std = '电子商务'), 2) AS ecom_channel_gm_pct,
    ROUND((SELECT gross_margin_pct FROM ch c WHERE c.fiscal_year = p.fiscal_year AND c.item_std = '连锁门店'), 2) AS retail_store_gm_pct,
    ROUND((SELECT gross_margin_pct FROM ch c WHERE c.fiscal_year = p.fiscal_year AND c.item_std = '经销商'), 2) AS dealer_channel_gm_pct,
    ROUND(s.self_supply_share_pct, 2) AS zongzi_self_supply_share_pct,
    ROUND(s.sell_through_self_caliber_pct, 2) AS zongzi_sell_through_self_pct,
    ROUND(s.sell_through_incl_outsourcing_pct, 2) AS zongzi_sell_through_incl_outsource_pct,
    c.top5_customer_share_pct,
    c.top5_supplier_share_pct
FROM prod p
JOIN main_tot m ON p.fiscal_year = m.fiscal_year
LEFT JOIN v_product_supply_annual s ON s.fiscal_year = p.fiscal_year AND s.product_short LIKE '粽子%'
LEFT JOIN v_concentration_annual c ON c.fiscal_year = p.fiscal_year
ORDER BY p.fiscal_year, p.item_std;
