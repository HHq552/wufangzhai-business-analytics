-- 10 产品单位经济量价利拆解（2021重述可比 + 2022–2025 年报同口径）与平台费率七年序列
SELECT
    p.fiscal_year,
    p.item_std AS product,
    ROUND(p.revenue_wan, 2) AS revenue_wan,
    ROUND(p.sales_volume_tons, 2) AS sales_volume_tons,
    ROUND(p.unit_price_yuan_per_kg, 3) AS unit_price_yuan_per_kg,
    ROUND(p.unit_cost_yuan_per_kg, 3) AS unit_cost_yuan_per_kg,
    ROUND(p.unit_gp_yuan_per_kg, 3) AS unit_gp_yuan_per_kg,
    ROUND(p.gross_margin_pct, 2) AS gross_margin_pct,
    ROUND((p.unit_price_yuan_per_kg / LAG(p.unit_price_yuan_per_kg) OVER (PARTITION BY p.item_std ORDER BY p.fiscal_year) - 1) * 100, 2) AS price_yoy_pct,
    ROUND((p.unit_cost_yuan_per_kg / LAG(p.unit_cost_yuan_per_kg) OVER (PARTITION BY p.item_std ORDER BY p.fiscal_year) - 1) * 100, 2) AS cost_yoy_pct,
    ROUND((p.unit_gp_yuan_per_kg / LAG(p.unit_gp_yuan_per_kg) OVER (PARTITION BY p.item_std ORDER BY p.fiscal_year) - 1) * 100, 2) AS unit_gp_yoy_pct,
    ROUND(p.gross_margin_pct - LAG(p.gross_margin_pct) OVER (PARTITION BY p.item_std ORDER BY p.fiscal_year), 2) AS gm_change_pp
FROM v_product_unit_economics p
WHERE p.item_std IN ('粽子系列', '月饼系列')
  AND (p.caliber LIKE '2021重述%' OR p.caliber LIKE '年报当期%')
ORDER BY p.item_std, p.fiscal_year;
