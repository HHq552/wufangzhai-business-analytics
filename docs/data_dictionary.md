# 数据字典与口径说明（Data Dictionary）

本项目所有 CSV 均为 UTF-8（部分带 BOM `utf-8-sig`）编码。金额未特别说明时单位均为 **万元人民币**，重量为 **吨**，单位价格为 **元/kg**，比率为**百分数数值**（如 `18.19` 表示 18.19%，`pp` 表示百分点差值）。

## 1. 元数据与校验表

### `data/manifest.csv`（35 行，35 份官方 PDF 清单）
| 字段 | 说明 |
|---|---|
| `ann_id` | 巨潮公告唯一 ID |
| `disclosure_date` | 正式披露日期（`YYYY-MM-DD`），**Point-in-Time 回测信息截断的唯一依据** |
| `category` | `招股说明书` / `年报` / `半年报` / `季报` / `经营数据公告` |
| `period_label` | 报告期标签（招股书为文本说明） |
| `title` / `source_url` / `file_path` | 公告标题、巨潮静态 PDF 直链、本地相对路径（`data/raw/` 不入库） |
| `size_bytes` / `sha256` | 下载文件字节数与 SHA256 指纹（保证文件未被篡改） |

### `data/processed/validation_operating.csv`（742 行）与 `validation_filings.csv`（379 行）
- 字段：`check_name`（校验名称）、`period_label`（报告期）、`group_key`（维度/分组键）、`passed`（布尔值，**两表全部 100% 为 True**，共 **1,121 项**）、`note`（尾差/口径备注，如扣非归母 13.74 万元审计重分类尾差说明）等。
- 保证：主键无重复（`parse_operating` 已去重）；`parse_operating.py` 与 `parse_filings.py` 末尾均带 fail-fast 断言，存在未通过校验即抛 `AssertionError` 拒绝落盘。

## 2. 经营数据公告解析表（三维面板与经销商流量）

### `operating_revenue_ytd_disclosed.csv`（362 行）与 `operating_revenue_ytd_standardized.csv`（342 行）
- 粒度：一份经营公告 × 一个维度 × 一个细项的**年初至报告期末累计（YTD）**披露值。
- 核心字段：`ann_id, fiscal_year, cum_quarter`（1/2/3/4，4 表示全年累计）`, dimension`（`product` / `channel` / `region`）、`item_std`（标准项名）、`revenue_ytd_wan`（本期累计万元）及可比上期列（标准化表含 `revenue_ytd_lastyear_wan` / 同比）。
- **口径隔离**：
  - `channel`（5 项互斥）：`连锁门店`、`电子商务`、`商超`、`经销商`、`其他`；
  - `product`（4 项互斥）：`粽子系列`、`月饼系列`、`餐食系列`、`蛋制品、糕点及其他`；
  - `region`（9 项互斥，注意包含 `电商`）：`华东`、`华北`、`华中`、`华南`、`西南`、`西北`、`东北`、`境外`、`电商`。
  - **`channel` 的 `电子商务` 与 `region` 的 `电商` 不可混同！**

### `operating_revenue_quarterly.csv`（342 行，2022Q1–2026Q3 共 19 个单季 × 各维度非合计明细）
| 字段 | 说明 |
|---|---|
| `quarter_key` | 单季标签，如 `2026Q3` |
| `revenue_quarter_wan` | 单季主营收入（YTD 差分或单季直接披露） |
| `revenue_ytd_wan` | 对应累计收入（方便核对） |
| `value_source` | 单季取数方式说明（直接披露或累计差分） |
| `revenue_quarter_yoy_pct` | 单季同比（%）；**2022 年部分季度因原公告无同口径可比列为 NaN**，在 `analysis/main_revenue_31q.csv` 中已用招股书基数补齐 2020Q1–2026Q3 连续同比 |
| `delta_revenue_wan_yoy` | 单季同比绝对增量（万元） |
| `share_within_dimension_pct` | 占本维度主营合计的比重（%） |
| `growth_contribution_pp` | 对当季主营整体增长的拉动（百分点）；各分项加总严格等于整体同比 |

- 合计校验：任一 `quarter_key` 下，`product` 4 项之和 = `channel` 5 项之和 = `region` 9 项之和（最大浮点误差 ~1e-11 万元）。

### `operating_overlap_consistency.csv`（234 行）
- 相邻报告期重叠可比列（例如 2023 中报披露的“上年同期”与 2022 中报原披露）交叉核对，最大差异 **0.0 万元**（收入端无重述）。

### `dealer_flow_ytd.csv`（137 行）与 `dealer_flow_intervals.csv`（153 行 = 17 窗口 ×（全国+8区域））
- `dealer_flow_ytd` 保留公告直接披露的年初以来累计新增/退出数（境外仅 2026 前三季度有单独披露行）。
- `dealer_flow_intervals` 字段：
  - `interval_label`（如 `2023Q1`、`2022Q1-Q3`），`start_year, start_q, end_year, end_q`，`months`（窗口月数，2022Q1-Q3 合并窗口为 **9**，17 窗口合计 **57**）；
  - `region`（`全国合计` 为 `is_total=True`，8 个细分区域为华东/华北/华中/华南/西南/西北/东北/境外）；
  - `start_dealers, added, removed, end_dealers, net_change`（满足 `期初+新增-退出=期末`）；
  - `avg_dealers`、`added_per_month`、`removed_per_month`（月均流量，消除 9 个月与 3 个月窗口长度差异）、`removed_rate_annualized`。
- 境外序列处理：2026 前三季度首次单列境外（期末 8 家），历史未单列期用“全国 − 境内七大区”残差补齐，并通过 `overseas_residual_eq_direct_disclosure` 断言与直接披露值完全相等。

## 3. 财报与招股书解析表（利润、成本、重述与供应链）

### `quarterly_financials.csv`（19 行，2022Q1–2026Q3）
- `revenue_total_wan`（合并利润表**营业收入总额**，含其他业务收入）、`operating_cost_total_wan`、`selling_expense_wan`、`gross_profit_total_wan`、`gross_margin_overall_pct`（**整体毛利率**，分母为营业收入总额，不同于 `annual_segment_finance` 的产品/渠道主营毛利率）、`net_profit_parent_wan`、`deducted_np_wan`、`cfo_wan`（经营现金流净额，差分单季）。
- 资产负债表时点字段：`inventory_end_wan, contract_liab_end_wan, ar_end_wan, bs_disclosed_flag`。2022Q1/Q2 未披露资产负债表，`bs_disclosed_flag=False` 且对应字段为 NaN（不插值）。

### `annual_segment_finance.csv`（120 行，2022–2025 年度分部主营收入与成本）
- 字段：`fiscal_year, dimension`（`product/channel/region/industry`）`, item_std, is_total`（注意剔除 `item_std='合计'` 的汇总行再求明细和）`, revenue_wan, cost_wan, gross_margin_pct, gm_change_pp, caliber`。
- `caliber` 有两种：`年报当期口径（含运输合同履约成本）` 和 `2021重述可比口径（含运输合同履约成本，由2022年报同比反推）`。

### `accounting_policy_restatement.csv`（1 行）与 `cost_reclass_bridge_2022ytd.csv`
- 2021 运费重分类桥：`cost_increase_wan=13836.12`、`selling_exp_decrease_wan`、`selling_exp_ratio_unrestated_pct=27.10`、`selling_exp_ratio_restated_pct=22.32`、`mechanical_gm_impact_pp=-4.7839` 等。

### `product_unit_economics_comparable.csv`（10 行，粽子/月饼 2021 重述 + 2022–2025 同口径量价利）
- `unit_price_yuan_per_kg`（收入/销量）、`unit_cost_yuan_per_kg`（成本/销量，含运输履约）、`unit_gp_yuan_per_kg`、`gross_margin_pct`。
- 2021 重述单位成本验证：`2022单位成本 / (1 + 2022成本同比)` 与披露重述成本核对。

### `product_supply_annual.csv`（8 行，粽子与月饼 2022–2025）
- `own_production_tons`（**自产生产量**，年报“生产量”口径）、`outsourced_production_tons`（委外产量，月饼未完整单列委外吨数故 NaN）、`sales_volume_tons`、`end_inventory_tons`。
- `self_supply_share_pct`（自产/(自产+委外)）、`sell_through_self_caliber_pct`（销量/自产产量，**2025 粽子 117.00%，不等于供不应求**）、`sell_through_incl_outsourcing_pct`（**2025 粽子 97.72%**）。

### `annual_cost_structure.csv`（72 行）
- `entity`（产品或行业对象）、`cost_item`（直接材料/直接人工/制造费用/合同履约成本等）、`amount_curr_wan`（本期金额，万元）、`share_curr_pct`（**年报直接披露的占总成本比例，分母是公司合并总成本而非单品成本！**）。分析单品内部结构时，请对 `amount_curr_wan` 在同一 `entity × fiscal_year` 内归一化至 100%。

### 招股书与平台费用系列
- `ipo_quarterly_main_revenue.csv`（12 行，2019Q1–2021Q4 分季主营收入 `main_revenue_wan` 与占比）。
- `ipo_capacity_utilization_quarterly.csv`（12 行，`utilization_finished_pct` 成品产能利用率，Q2 超 190%，Q3 不足 13%；`utilization_boiling_semi_pct` 烧煮半成品口径仅 2021 Q1/Q2 披露）。
- `ipo_channel_revenue_unrestated.csv`（15 行，2019–2021 渠道收入，收入端不受运费重分类影响可直接与年报渠道收入拼连续序列）。
- `ipo_outsourcing_product_purchase.csv`（外协产品采购额，含材料）、`ipo_outsourcing_fee.csv`（外协加工费，纯服务费）、`ipo_outsourcing_unit_cost.csv`（单位外协综合成本）：**三种口径不可混算**。
- `store_network_annual.csv`（直营店/合作经营店年末数、新开、关闭）、`concentration_annual.csv`（前五大客户与供应商集中度，关联占比均为 0）、`platform_fee_ecommerce_annual.csv`（2019–2025 电商收入、平台费率 `platform_fee_ratio_pct`、2021 起重述电商毛利率 `ecom_gm_pct`）。

## 4. SQL 与建模输出表

### `data/processed/metrics/*.csv`（DuckDB SQL 生成）
- `01_channel_growth_contribution`：渠道单季收入、占比、`yoy_pct_sql` 与参考值 `yoy_pct_parsed_ref`（差为 0）、`growth_contribution_pp_sql`（与参考差为 0）。
- `02_ytd_vs_single_quarter_divergence`：累计同比 vs 单季同比及 `momentum_gap_pp`（单季同比 − 累计同比）。
- `03_dealer_flow_efficiency`：17 个全国窗口月均流量与年化流失率。
- `04_inventory_prepayment_leading` / `04b_q1_prepayment_vs_q2_revenue`：资产负债表存货/合同负债指标与 Q1 末蓄水→Q2 收入对照（仅 3 个可比年，n=3）。
- `05_unit_cost_restatement_bridge`：2021→2022 粽子单位成本未还原 +6.09% vs 重述 -2.43%、`misjudgment_gap_pp ≈ 8.52`。
- `06_small_base_and_drivers` / `07_margin_and_channel_profit` / `08_governance_audit_summary` / `09_dealer_regional_turnover` / `10_unit_economics_decomposition`：小基数对照、渠道毛利、治理审计摘要、区域换手闭合、量价利分解。

### `data/processed/analysis/*.csv`
- `main_revenue_31q.csv`（31 行，2019Q1–2026Q3 主营收入与同比）、`backtest_predictions.csv`（13 季 × 5 模型 = 65 行预测明细）、`backtest_metrics.csv`（MAE/MAPE/RMSE/Bias 及各季 MAPE）、`backtest_information_audit.csv`（各预测时点已知单季数与最近已知季度）、`explanatory_seasonality_ols.csv` 与 `explanatory_ols_meta.json`（事后 OLS 系数与 R²=0.9514）、`small_base_trap_examples.csv`、`single_dealer_productivity.csv`、`channel_growth_matrix_2026.csv`、`external_holiday_impact_summary.csv`。

## 5. 外部数据表（`data/external/`）
- `holiday_calendar.csv`（2019–2026）：春节/端午/中秋公历日期、`duanwu_days_before_q2_end`、`duanwu_shift_yoy_days`、`midautumn_in_q4_flag` 等。
- `weather_daily_jiaxing.csv`（2,911 行）：Open-Meteo 嘉兴日度均温与降水（CC BY 4.0）。`weather_duanwu_window.csv`（端午前 [-60,0] 与 [-30,0] 窗口聚合）。
- `nbs_price_10day.csv`（10 行）：统计局公开索引可见的最近 5 个旬生猪外三元与粳稻旬价，**未插值缺失历史旬，不可当作糯米/精肉采购价直接回归**。
- `external_sources.json`：外部数据源抓取状态、时间与局限声明。
