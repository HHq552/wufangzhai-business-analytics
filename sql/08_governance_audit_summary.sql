-- 08 数据治理审计摘要：勾稽通过率、跨期可比列一致性、披露缺口清单
WITH audit_stats AS (
    SELECT '经营数据公告跨期/表内勾稽' AS check_domain, COUNT(*) AS total_checks,
           SUM(CASE WHEN passed THEN 1 ELSE 0 END) AS passed_checks,
           ROUND(SUM(CASE WHEN passed THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS pass_rate_pct,
           MAX(CASE WHEN ABS(expected - actual) < 1e12 THEN ABS(expected - actual) END) AS max_abs_diff
    FROM v_validation_operating
    UNION ALL
    SELECT '定期报告与招股书勾稽' AS check_domain, COUNT(*) AS total_checks,
           SUM(CASE WHEN passed THEN 1 ELSE 0 END) AS passed_checks,
           ROUND(SUM(CASE WHEN passed THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS pass_rate_pct,
           MAX(CASE WHEN ABS(expected - actual) < 1e12 THEN ABS(expected - actual) END) AS max_abs_diff
    FROM v_validation_filings
)
SELECT '勾稽测试通过率' AS audit_section, check_domain AS item,
       total_checks AS metric_value_1, passed_checks AS metric_value_2, pass_rate_pct AS pct_value,
       CAST(max_abs_diff AS VARCHAR) AS note
FROM audit_stats
UNION ALL
SELECT '跨公告重叠期可比列一致性', '本期与次年同期公告可比列对比组数',
       CAST(COUNT(*) AS INTEGER), CAST(SUM(CASE WHEN within_0p01_wan THEN 1 ELSE 0 END) AS INTEGER),
       ROUND(SUM(CASE WHEN within_0p01_wan THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2),
       '最大绝对差 = ' || CAST(MAX(abs_diff_wan) AS VARCHAR) || ' 万元'
FROM v_operating_overlap_consistency
UNION ALL
SELECT '主动披露的口径/披露缺口', '2022Q1与2022Q2资产负债表', NULL, NULL, NULL,
       '上市前季报未公开披露资产负债表，对应时点字段保持NaN（17个可得时点为2022Q3–2026Q3），不插值伪造'
UNION ALL
SELECT '主动披露的口径/披露缺口', '2022Q1与2022Q2全国经销商流量', NULL, NULL, NULL,
       '以17个互斥窗口披露（含1个9个月窗口），提供月均新增/月均退出以便可比，不伪造单季拆分'
UNION ALL
SELECT '主动披露的口径/披露缺口', '产品×渠道交叉收入矩阵', NULL, NULL, NULL,
       '公司只披露边际产品、边际渠道、边际地区表，不披露产品×渠道交叉明细，不将月饼增速写成“电商月饼增速”'
UNION ALL
SELECT '主动披露的口径/披露缺口', '地区分部“电商” vs 渠道“电子商务”', NULL, NULL, NULL,
       '地区分部中“电商”与七大区+境外互斥加总为主营收入；渠道“电子商务”与门店/商超/经销商/其他互斥加总，两者不可混同'
UNION ALL
SELECT '主动披露的口径/披露缺口', '扣非归母单季与累计差分尾差', NULL, NULL, NULL,
       '2023年扣非归母累计差分与年报分季度表单季数存在13.74万元审计分类尾差（约0.04%）；营收、归母净利、营业成本差分严格闭合'
ORDER BY audit_section, item;
