-- 08 数据治理审计摘要：勾稽通过率、跨期可比列一致性、披露缺口清单
WITH audit_stats AS (
    SELECT '经营数据公告跨期/表内勾稽' AS check_domain, COUNT(*) AS total_checks,
           SUM(CASE WHEN passed THEN 1 ELSE 0 END) AS passed_checks,
           ROUND(SUM(CASE WHEN passed THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS pass_rate_pct
    FROM v_validation_operating
    UNION ALL
    SELECT '定期报告与招股书勾稽', COUNT(*),
           SUM(CASE WHEN passed THEN 1 ELSE 0 END),
           ROUND(SUM(CASE WHEN passed THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2)
    FROM v_validation_filings
)
SELECT '勾稽测试通过率' AS audit_section, check_domain AS item,
       total_checks AS metric_value_1, passed_checks AS metric_value_2, pass_rate_pct AS pct_value,
       '' AS note
FROM audit_stats
UNION ALL
SELECT '跨公告重叠期可比列一致性', '本期与次年同期公告可比列对比组数',
       CAST(COUNT(*) AS INTEGER), CAST(SUM(CASE WHEN within_0p01_wan THEN 1 ELSE 0 END) AS INTEGER),
       ROUND(SUM(CASE WHEN within_0p01_wan THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2),
       '最大绝对差 = ' || CAST(MAX(abs_diff_wan) AS VARCHAR) || ' 万元'
FROM v_operating_overlap_consistency
ORDER BY audit_section, item;
