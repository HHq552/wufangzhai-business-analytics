# 五芳斋全渠道经营与供应链成本分析（Wufangzhai Business & Supply Chain Analytics）

> 面向数据分析实习作品集的真实数据项目：基于**巨潮资讯 35 份官方 PDF**（招股说明书、年报、半年报、季报、经营数据公告），还原五芳斋（603237.SH）**统一会计口径**下的渠道/产品/地区三维经营面板、经销商流量、单位毛利成本与供应链季节性，并完成 **Point-in-Time 无泄漏季度收入回测**。
>
> **零模拟数据** | 1,121 项自动化勾稽 100% 通过 | SQL（DuckDB）与 Python 交叉核验误差为 0 | pytest 8/8 通过 | 可一键复现

---

## 一、核心结论速览（全部为真实披露计算值）

1. **2026Q3 单季拐点 vs 累计钝化**：2026Q3 单季主营收入 **44,841.18 万元，同比 +18.19%**，但 2026 前三季度累计主营同比仍为 **-2.38%**（动量差 **+20.57pp**）。第一拉动引擎是渠道电子商务（单季 23,160.94 万元，+32.93%，单项拉动主营 **+15.12pp**）与月饼系列（16,369.10 万元，+32.49%，贡献 +10.58pp）。拐点高度依赖中秋跨季回补（2026 中秋 9/25 回 Q3，2025 中秋 10/6 落 Q4），内生需求持续性仍需 Q4 验证。
2. **会计重分类的方向误判（8.52pp）**：2022 年新收入准则将运输履约成本从销售费用重分类进营业成本（2021 年重分类额 **13,836.12 万元**，销售费用率由 **27.10%** 机械降至 **22.32%**）。若不还原，2022 粽子单位成本同比表观 **+6.09%**（误判为涨价），重述可比后实际 **-2.43%**（真实降本），方向完全相反。
3. **经销商“高换手、净收缩”，单商出货强度未崩**：经销商从 2022 年初 669 家升至 2023Q3 峰值 737 家后降至 2026Q3 末 **550 家**（净减 119 家 / 较峰值 -25.4%），但 17 个互斥窗口（57 个月）累计新增约 947 家次、退出约 1,066 家次，呈“Q1 集中淘汰、Q2 补招”节奏。单商年均批发额 2022–2025 为 119.15 → 127.94 → 113.13 → **121.65 万元/家**（2025 逆势 +7.5%）。
4. **小基数陷阱与利润季节性**：2024Q2 月饼同比 **+13,358.3%**，但绝对增量仅 32.06 万元、对主营贡献仅 **+0.020pp**；而 2025Q2 单季归母净利 2.40 亿元，为当年全年归母净利（1.22 亿元）的 **197.1%**，Q1/Q3/Q4 全部亏损。招股书产能利用率显示成品产能 Q2 高达 **190%–225%** 超负荷运转，Q3 淡季不足 **13%**。
5. **Point-in-Time 回测诚实结果（2023Q3–2026Q3 共 13 季）**：`RidgeCV节日日历错位(对数同比)` 全期 MAPE **11.64%**（优于季节朴素 12.74%），**Q3 单季 MAPE 从 17.58% 降至 4.92%**；`日历+滞后动量` RMSE 最低（8,595.89 万元）但 Q1 扰动大。事后解释 OLS R²=0.951，但节日公历偏移线性主效应全样本不显著（p>0.5）——**描述故事强 ≠ 跨周期线性因果稳健**。

---

## 二、可视化精选（15 张 SVG 见 `docs/figures/`）

![31季主营收入全景](docs/figures/fig01_revenue_seasonality_31q.svg)

![会计重分类还原桥](docs/figures/fig10_accounting_reclassification_bridge.svg)

![小基数陷阱对比](docs/figures/fig05_small_base_trap_vs_contribution.svg)

![经销商换血流量](docs/figures/fig07_dealer_flow_turnover.svg)

![Point-in-Time 回测](docs/figures/fig14_point_in_time_backtest.svg)

| 全部 15 张图表索引 | 文件 |
|---|---|
| 01 31 季主营收入全景与同比 | `fig01_revenue_seasonality_31q.svg` |
| 02 节令漂移与 Q1/Q2/Q3 同比分化 | `fig02_festival_shift_vs_yoy.svg` |
| 03 七年渠道收入结构与两大渠道金额 | `fig03_channel_structure_7yr.svg` |
| 04 产品绝对增量与 2026Q3 增长桥瀑布 | `fig04_2026q3_inflection_bridge.svg` |
| 05 小基数高增速 vs 真实增长贡献 | `fig05_small_base_trap_vs_contribution.svg` |
| 06 渠道与地理区域单季同比热力图 | `fig06_channel_region_yoy_heatmap.svg` |
| 07 经销商 17 窗口月均流量与存量 | `fig07_dealer_flow_turnover.svg` |
| 08 单商年均批发额与渠道占比 | `fig08_single_dealer_efficiency.svg` |
| 09 合同负债/存货先行蓄水对照 | `fig09_contract_liability_leading_signal.svg` |
| 10 会计重分类单位成本方向误判 | `fig10_accounting_reclassification_bridge.svg` |
| 11 粽子/月饼可比单位经济性 | `fig11_unit_economics_comparable.svg` |
| 12 自产委外与产能利用率季节性 | `fig12_supply_chain_capacity_seasonality.svg` |
| 13 电商规模、平台费率与毛利率 | `fig13_platform_fee_and_ecom_margin.svg` |
| 14 Point-in-Time 回测预测与误差 | `fig14_point_in_time_backtest.svg` |
| 15 归母净利极端季节与成本构成 | `fig15_profit_seasonality_cost_mix.svg` |

---

## 三、技术架构与数据管线

```mermaid
flowchart LR
    A["巨潮资讯 35 份官方 PDF<br/>manifest.csv 含 URL/SHA256"] --> B["PDF 解析层<br/>pdfplumber + PyMuPDF"]
    A --> C["统一会计口径还原<br/>运输履约重分类 / 2022YTD 重述"]
    B --> D["标准化 CSV 层<br/>data/processed (58 张表)"]
    C --> D
    E["外部数据<br/>农历节日 / Open-Meteo / 统计局旬价"] --> D
    D --> F["DuckDB SQL 指标层<br/>11 个 SQL + 交叉核验"]
    D --> G["Point-in-Time 回测与 OLS<br/>scikit-learn / statsmodels"]
    F --> H["Streamlit 5-Tab 交互看板"]
    G --> I["15 张 SVG + 2 个实跑 Notebook"]
    D --> J["勾稽与质量测试<br/>1,121 项校验 + pytest 8/8"]
```

## 四、仓库结构

```text
wufangzhai-business-analytics/
├── README.md                         # 项目门面与核心洞察
├── requirements.txt                  # 依赖清单
├── data/
│   ├── manifest.csv                  # 35 份 PDF 官方 URL、披露日、SHA256
│   ├── processed/                    # 解析与口径还原后的 58 张 CSV（含 validation）
│   │   ├── metrics/                  # DuckDB SQL 输出指标表
│   │   └── analysis/                 # 31 季序列、回测预测/指标、单商效率等
│   └── external/                     # 节日日历、天气、统计局旬价与来源元数据
├── sql/                              # 11 个业务指标 SQL
├── src/                              # 下载、解析、重分类、SQL、建模、绘图代码
├── notebooks/
│   ├── 01_channel_dealer.ipynb       # 已实跑：渠道/小基数/经销商/回测（带输出与图表）
│   └── 02_margin_supply_chain.ipynb  # 已实跑：重分类/单位毛利/供应链/平台费（带输出）
├── dashboard/app.py                  # Streamlit 5-Tab 看板（含只读 DuckDB 查询台）
├── scripts/                          # run_all 一键复现、build_notebooks 实跑脚本
├── tests/test_validation.py          # pytest 勾稽/口径/PIT无泄漏/看板冒烟测试
└── docs/
    ├── business_report.md            # 深度业务分析报告
    ├── data_dictionary.md            # 数据字典与口径红线
    ├── resume_and_interview.md       # 简历文案（3 版本）+ 15 个面试追问与回答
    └── figures/                      # 15 张出版级 SVG（文字转曲，跨平台不乱码）
```

## 五、快速开始（无需下载原始 PDF 即可运行看板、SQL、图表与测试）

仓库已包含解析后的全部 CSV 和 SVG，PDF 因版权与体积不入库（可通过脚本一键重下）。

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 运行自动化测试（约 15 秒）
pytest -q

# 3. 启动 Streamlit 交互看板
streamlit run dashboard/app.py

# 4. 一键完整复现（本地无 PDF 时自动下载 35 份官方 PDF -> 解析 -> SQL -> 建模 -> 绘图 -> 测试）
python3 -m scripts.run_all

# 可选：强制重新下载 PDF 并实跑 Notebook
python3 -m scripts.run_all --refresh --with-notebooks
```

## 六、业务与会计口径红线（面试加分项）

- **渠道 `电子商务` ≠ 地区 `电商`**：前者与连锁门店/商超/经销商/其他互斥（2021 收入 85,101.80 万元）；后者与七大区及境外互斥（2021 收入 55,420.22 万元）。
- **不披露产品 × 渠道交叉表**：不能把“月饼 +32.5%”和“电商 +32.9%”拼成“电商月饼增速”。
- **自产口径产销率 ≠ 总供需**：年报“生产量”仅为自产产量。2025 粽子自产口径产销率 117.00%，含委外口径为 97.72%，117% 不代表供不应求。
- **成本占比分母陷阱**：年报成本构成表披露的“占总成本比例”分母为合并总成本（粽子分项相加约 69%），单品内部结构须按金额归一化。
- **披露缺口不插值**：2022Q1/Q2 资产负债表未公开披露（上市前），保留 NaN；扣非归母差分与年报单季表在 2023 存在 13.74 万元非经常性损益审计重分类尾差（占累计 0.046%），已在 `validation_filings.csv` 的 `note` 列如实标注，营收/成本/销售费用/归母净利严标准（0.05 万元）100% 通过。

## 七、数据权属与许可

- 代码采用 MIT License；财务与经营数据版权归浙江五芳斋实业股份有限公司所有，均来自公开披露文件，仅用于学习与研究。
- 天气数据来自 [Open-Meteo](https://open-meteo.com/)（CC BY 4.0，坐标：嘉兴 30.75°N, 120.75°E）；节日公历日期由 `lunardate` 推算并与官方节假日安排核对；旬价来自国家统计局流通领域重要生产资料市场价格（仅抓取公开索引可见的最近 5 个旬，未插值伪造历史缺失旬）。
- 业务报告与面试话术详见 `docs/` 目录。
