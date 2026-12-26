-- 05 会计政策重分类还原桥：2022 粽子单位成本同比的“未还原误判” vs “还原后可比”
-- 招股书2021为运费重分类前原口径（单位成本不含运输履约成本），2022年报分部表已含运输履约成本。
-- 用2022年报披露的粽子成本同比反推2021重述可比成本，再除以2021实际销量（销量不受运费重分类影响）。
WITH p21_ipo AS (
    SELECT revenue_wan AS rev21_unrest, cost_wan AS cost21_unrest, sales_volume_tons AS vol21,
           unit_price_yuan_per_kg AS up21_unrest, unit_cost_yuan_per_kg AS uc21_unrest, gross_margin_pct AS gm21_unrest
    FROM v_ipo_product_annual_base
    WHERE fiscal_year = 2021 AND item_std = '粽子系列'
),
seg22 AS (
    SELECT revenue_wan AS rev22, cost_wan AS cost22, cost_yoy_pct AS cost_yoy_disclosed_pct
    FROM v_annual_segment_finance
    WHERE fiscal_year = 2022 AND dimension = 'product' AND item_std = '粽子系列' AND caliber LIKE '年报当期%'
),
seg21_rest AS (
    SELECT revenue_wan AS rev21_rest, cost_wan AS cost21_rest, gross_margin_pct AS gm21_rest
    FROM v_annual_segment_finance
    WHERE fiscal_year = 2021 AND dimension = 'product' AND item_std = '粽子系列' AND caliber LIKE '2021重述%'
)
SELECT
    ROUND(p.vol21 / 10.0, 2) AS vol21_wan_kg,
    ROUND(p.uc21_unrest, 4) AS unit_cost21_unrestated_yuan_per_kg,
    ROUND(s21.cost21_rest * 10.0 / p.vol21, 4) AS unit_cost21_restated_yuan_per_kg,
    ROUND(s22.cost22 * 10.0 / (SELECT sales_volume_tons FROM v_product_supply_annual WHERE fiscal_year = 2022 AND product_short LIKE '粽子%'), 4) AS unit_cost22_yuan_per_kg,
    ROUND(p.uc21_unrest * 0 + (s22.cost22 / (1 + s22.cost_yoy_disclosed_pct / 100.0)) * 10.0 / p.vol21, 4) AS unit_cost21_implied_recheck,
    ROUND(((SELECT cost22 FROM seg22) * 10.0 / (SELECT sales_volume_tons FROM v_product_supply_annual WHERE fiscal_year = 2022 AND product_short LIKE '粽子%') / p.uc21_unrest - 1) * 100, 2) AS apparent_yoy_naive_pct,
    ROUND(((SELECT cost22 FROM seg22) * 10.0 / (SELECT sales_volume_tons FROM v_product_supply_annual WHERE fiscal_year = 2022 AND product_short LIKE '粽子%') / (s21.cost21_rest * 10.0 / p.vol21) - 1) * 100, 2) AS true_comparable_yoy_pct,
    ROUND((
        ((SELECT cost22 FROM seg22) * 10.0 / (SELECT sales_volume_tons FROM v_product_supply_annual WHERE fiscal_year = 2022 AND product_short LIKE '粽子%') / p.uc21_unrest - 1) * 100
      - ((SELECT cost22 FROM seg22) * 10.0 / (SELECT sales_volume_tons FROM v_product_supply_annual WHERE fiscal_year = 2022 AND product_short LIKE '粽子%') / (s21.cost21_rest * 10.0 / p.vol21) - 1) * 100
    ), 2) AS misjudgment_gap_pp,
    ROUND(p.gm21_unrest, 2) AS gm21_unrest_pct,
    ROUND(s21.gm21_rest, 2) AS gm21_rest_pct,
    ROUND(s21.gm21_rest - p.gm21_unrest, 2) AS gm_reclassification_drag_pp
FROM p21_ipo p
CROSS JOIN seg22 s22
CROSS JOIN seg21_rest s21;
