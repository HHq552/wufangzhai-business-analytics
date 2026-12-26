"""构建并用 nbclient 真实执行 2 个分析 Notebook（保存真实 stdout 与图表输出）。

只读取仓库内 data/processed/ 与 data/external/ 下的 CSV，clone 后无需原始 PDF 即可复跑：
    python3 -m scripts.build_notebooks
"""
from __future__ import annotations
from pathlib import Path
import nbformat as nbf
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[1]
NB_DIR = ROOT / "notebooks"
NB_DIR.mkdir(exist_ok=True)


def build_and_run(stem: str, cells: list[tuple[str, str]]) -> None:
    nb = nbf.v4.new_notebook()
    nb.metadata["kernelspec"] = {"display_name": "Python 3", "language": "python", "name": "python3"}
    nb.metadata["language_info"] = {"name": "python", "version": "3.12"}
    for kind, src in cells:
        nb.cells.append(nbf.v4.new_markdown_cell(src.strip()) if kind == "md" else nbf.v4.new_code_cell(src.strip()))
    client = NotebookClient(nb, timeout=180, kernel_name="python3", resources={"metadata": {"path": str(ROOT)}})
    client.execute()
    out = NB_DIR / f"{stem}.ipynb"
    nbf.write(nb, str(out))
    n_exec = sum(1 for c in nb.cells if c.cell_type == "code" and c.execution_count is not None)
    print(f"[nb] {out.name}: {len(nb.cells)} cells, {n_exec} code cells executed -> {out.stat().st_size/1024:.0f} KB", flush=True)


SETUP = """
%matplotlib inline
import warnings
warnings.filterwarnings('ignore')
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

plt.rcParams['font.sans-serif'] = ['Noto Sans CJK SC', 'Microsoft YaHei', 'SimHei', 'Arial Unicode MS', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['figure.dpi'] = 90
pd.set_option('display.max_columns', 20)
pd.set_option('display.width', 150)

P = Path('data/processed')
M = P / 'metrics'
A = P / 'analysis'
E = Path('data/external')
assert (P / 'operating_revenue_quarterly.csv').exists(), '请在项目根目录下运行'
print('数据目录加载成功:', P.resolve())
"""


def nb1():
    cells = [
        ("md", """# 01 渠道增长拆解、经销商网络换血与 Point-in-Time 收入回测

**项目**：五芳斋全渠道经营与供应链成本分析（真实公开披露数据，非模拟）
**口径范围**：2019Q1–2026Q3 共 31 季主营收入；2022Q1–2026Q3 共 19 季产品/渠道/地区三维边际明细；17 个互斥经销商流量窗口（57 个月）。

回答三个业务问题：
1. 2026Q3 单季同比 +18.19% 的“拐点”含金量如何？真引擎还是小基数幻觉？
2. 经销商数量净减少，渠道效率是改善还是恶化？
3. 站在每个季度末（严格受披露时滞约束），节日错位与动量特征能否跑赢季节朴素？"""),
        ("code", SETUP),
        ("md", "## 1. 三维单季收入面板与 2026Q3 增长结构\n口径：单季主营 = 产品 4 项（或渠道 5 项、地区 9 项）之和；增长贡献(pp) = 分项同比增量 / 去年同季主营合计。"),
        ("code", """opq = pd.read_csv(P / 'operating_revenue_quarterly.csv')
main31 = pd.read_csv(A / 'main_revenue_31q.csv')

piv = opq.groupby(['quarter_key', 'dimension'])['revenue_quarter_wan'].sum().unstack()
assert np.allclose(piv['product'], piv['channel'], atol=1e-6)
assert np.allclose(piv['product'], piv['region'], atol=1e-6)
print(f"三维单季加总一致性：最大差 {(piv['product']-piv['channel']).abs().max():.2e} 万元")

q3 = opq[(opq.quarter_key == '2026Q3') & (opq.dimension == 'channel')].copy()
show = q3[['item_std', 'revenue_quarter_wan', 'revenue_quarter_yoy_pct', 'delta_revenue_wan_yoy', 'growth_contribution_pp']].sort_values('delta_revenue_wan_yoy', ascending=False)
show.columns = ['渠道', '2026Q3单季收入(万元)', '单季同比(%)', '同比增量(万元)', '拉动主营增长(pp)']
print(show.round(2).to_string(index=False))

fig, ax = plt.subplots(figsize=(8.5, 3.4))
ax.bar(show['渠道'], show['同比增量(万元)'], color=['#B5482D' if v >= 0 else '#4C7C78' for v in show['同比增量(万元)']])
ax.axhline(0, color='#333', lw=0.8)
for i, v in enumerate(show['同比增量(万元)']):
    ax.text(i, v + (120 if v >= 0 else -380), f'{v:,.0f}', ha='center', fontsize=9, fontweight='bold')
ax.set_title('2026Q3 各渠道同比收入增量（万元）——电商单项拉动 +5,737.5 万元')
ax.set_ylabel('万元')
plt.tight_layout(); plt.show()"""),
        ("md", """### 业务解读
- **累计钝化、单季爆发**：2026 前三季累计主营同比仍为 **-2.38%**，但 Q3 单季主营 44,841.18 万元、同比 **+18.19%**（动量差 +20.57pp）。
- **渠道分化**：电子商务单季 23,160.94 万元（+32.93%，拉动主营 **+15.12pp**）；商超单季同比 **-32.51%**（贡献 -1.61pp）而累计同比 +17.77%。
- **红线**：公司不披露“产品 × 渠道”交叉表，不能把“月饼 +32.49%”说成“电商月饼增速”。"""),
        ("md", "## 2. 小基数陷阱：同比增速不等于真实拉动"),
        ("code", """sb = pd.read_csv(A / 'small_base_trap_examples.csv')
print(sb[['quarter_key', 'dimension', 'item_std', 'revenue_quarter_wan', 'yoy_pct', 'delta_revenue_wan', 'growth_contribution_pp', 'case_tag']].round(3).to_string(index=False))

big_yoy = opq[(opq['revenue_quarter_yoy_pct'].abs() > 100) & (opq['quarter_key'] >= '2023Q1')]
print(f"\\n同比超100%的细项共 {len(big_yoy)} 条，平均绝对增长贡献 {big_yoy['growth_contribution_pp'].abs().mean():.3f} pp")"""),
        ("md", "## 3. 经销商网络换血：数量收缩，单商效率如何？\n2022Q1–Q3 采用 9 个月合并窗口折算月均流量；境外经销商在 2026Q3 首次单列，历史期以全国减境内七大区残差补齐并校验。"),
        ("code", """iv = pd.read_csv(P / 'dealer_flow_intervals.csv')
nat = iv[iv['is_total']].reset_index(drop=True)
assert nat['months'].sum() == 57
assert ((nat['start_dealers'] + nat['added'] - nat['removed']) == nat['end_dealers']).all()
print(f"17 个窗口（{int(nat['months'].sum())} 个月）守恒校验通过；累计新增 {int(nat['added'].sum())} 家次，累计退出 {int(nat['removed'].sum())} 家次")

fig, ax1 = plt.subplots(figsize=(9.5, 3.5))
x = np.arange(len(nat))
ax1.bar(x - 0.2, nat['added_per_month'], width=0.38, color='#2F5D62', label='月均新增(家/月)')
ax1.bar(x + 0.2, -nat['removed_per_month'], width=0.38, color='#B5482D', label='月均退出(家/月)')
ax1.axhline(0, color='#333', lw=0.8)
ax1.set_xticks(x); ax1.set_xticklabels(nat['interval_label'], rotation=35, ha='right', fontsize=8)
ax1.set_ylabel('月均流量（家/月）')
ax2 = ax1.twinx()
ax2.plot(x, nat['end_dealers'], color='#111827', marker='o', lw=1.8)
ax2.set_ylabel('期末经销商数（家）'); ax2.set_ylim(450, 780)
plt.tight_layout(); plt.show()

dp = pd.read_csv(A / 'single_dealer_productivity.csv')
print(dp[['fiscal_year', 'dealer_channel_revenue_wan', 'dealer_avg', 'avg_revenue_per_dealer_wan', 'dealer_rev_share_in_main_pct']].round(2).to_string(index=False))"""),
        ("md", """### 渠道诊断结论
1. **高换手、净收缩**：期末经销商从 2022 年初 669 家升至 2023Q3 峰值 737 家后降至 2026Q3 的 550 家（较年初净减 119 家、较峰值净减 25.4%），但累计新增与退出均在千家量级，呈现 Q1 集中淘汰、Q2 集中补招的季节性换血。
2. **单商出货强度未崩塌**：单商年均批发额 2022–2025 为 119.15 → 127.94 → 113.13 → **121.65 万元/家**（2025 回升 +7.5%）。经销商渠道收入下滑主要是数量基数收缩，而非单商提货额持续恶化（该口径为公司批发出货，非终端 POS 动销）。"""),
        ("md", """## 4. Point-in-Time 无泄漏季度收入回测（2023Q3–2026Q3，13 季）
回测纪律：
- 时点 `as_of = 预测季最后一天`，只使用 `disclosure_date <= as_of` 的公告 YTD 差分重建单季。
- 实测时滞：站在 2023Q1 季末（2023-03-31），2022 年报尚未披露（2023-04-29 披露），最近已知单季主营停留在 **2021Q4**！因此统一测试区间取 `t-4` 已知的 13 个季度。
- 目标为对数同比 `log(y_t / y_{t-4})`，避免 Q2 体量平方误差“绑架”最小二乘；alpha 仅在训练折内部 CV 选择。"""),
        ("code", """met = pd.read_csv(A / 'backtest_metrics.csv').sort_values('MAPE_pct')
pred = pd.read_csv(A / 'backtest_predictions.csv')
print(met[['model', 'MAE_wan', 'MAPE_pct', 'RMSE_wan', 'mean_bias_wan', 'Q1_MAPE_pct', 'Q2_MAPE_pct', 'Q3_MAPE_pct']].round(2).to_string(index=False))

qks = sorted(pred['quarter_key'].unique())
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.4), gridspec_kw={'width_ratios': [1.5, 1]})
x = np.arange(len(qks))
ax1.plot(x, [pred[pred.quarter_key == q]['actual_wan'].iloc[0]/10000 for q in qks], color='black', lw=2.5, marker='o', label='实际')
for name, col in [('季节朴素SNaive(y_t-4)', '#888888'), ('RidgeCV节日日历错位(对数同比)', '#B5482D')]:
    ax1.plot(x, [pred[(pred.quarter_key==q)&(pred.model==name)]['predicted_wan'].iloc[0]/10000 for q in qks], '--', color=col, label=name[:14])
ax1.set_xticks(x); ax1.set_xticklabels(qks, rotation=45, fontsize=7.5); ax1.set_ylabel('亿元'); ax1.legend(fontsize=8)
ax2.barh(range(len(met)), met['MAPE_pct'], color='#B5482D', height=0.55)
ax2.set_yticks(range(len(met))); ax2.set_yticklabels([m[:12] for m in met['model']], fontsize=8)
ax2.invert_yaxis(); ax2.set_xlabel('全期 MAPE (%)')
plt.tight_layout(); plt.show()"""),
        ("md", """### 模型诚实评估
- **节日错位特征修正 Q3 尾部**：`RidgeCV节日日历错位` 全期 MAPE **11.64%**（优于 SNaive 12.74%），**Q3 MAPE 从 17.58% 降至 4.92%**；但非 Q3 季 MAPE 14.63% 弱于 SNaive 的 10.59%。
- **动量模型降低整体误差但放大 Q1 扰动**：`RidgeCV日历+滞后动量` MAE 5,966.80 万元、RMSE 8,595.89 万元（最低），平均偏差 -1,117 万元最无偏，但 Q1 MAPE 28.73%。
- **趋势外推失效**：对数同比 OLS 季节+趋势 MAPE 17.14%、正偏差 +4,581 万元（线性增长假设高估平台期收入）。
- **事后解释 ≠ 实时预测**：31 季对数收入事后 OLS R²=0.9514（Q2 约为 Q1 的 6.03 倍），但节日公历偏移线性系数全样本 p>0.5 不显著——单年故事性强不等于跨周期线性因果稳健。"""),
    ]
    build_and_run("01_channel_dealer", cells)


def nb2():
    cells = [
        ("md", """# 02 会计口径还原、单位毛利成本与供应链季节性分析

聚焦财务口径陷阱与供应链物理约束：
1. 运输履约成本重分类如何扭曲跨期毛利率与单位成本？
2. 重述可比口径下粽子与月饼的量价利变化。
3. 自产/委外、双口径产销率与产能利用率的季节性刚性。
4. 平台费率、渠道毛利率与经销商打款先行信号。"""),
        ("code", SETUP),
        ("md", "## 1. 运输履约成本重分类：8.52 个百分点的方向误判\n2021 年重分类 **13,836.12 万元**（成本增加、销售费用等额减少，收入不变）。2022 三季报原口径成本 124,860.08 万元与重述后差异通过次年可比列还原，保证四季加总严格等于年报。"),
        ("code", """r = pd.read_csv(P / 'accounting_policy_restatement.csv').iloc[0]
b05 = pd.read_csv(M / '05_unit_cost_restatement_bridge.csv').iloc[0]
print(f"2021 重分类金额: {r['cost_increase_wan']:,.2f} 万元")
print(f"2021 销售费用率: {r['selling_exp_ratio_unrestated_pct']:.2f}% -> {r['selling_exp_ratio_restated_pct']:.2f}% (机械变化 {r['mechanical_gm_impact_pp']:+.2f}pp)")
print(f"2021 粽子单位成本: 原口径 {b05['unit_cost21_unrestated_yuan_per_kg']:.4f} -> 重述 {b05['unit_cost21_restated_yuan_per_kg']:.4f} 元/kg")
print(f"2022 粽子单位成本: {b05['unit_cost22_yuan_per_kg']:.4f} 元/kg")
print(f"未还原表观同比 {b05['apparent_yoy_naive_pct']:+.2f}%  vs  重述可比同比 {b05['true_comparable_yoy_pct']:+.2f}%  (误判差 {b05['misjudgment_gap_pp']:.2f} pp)")

fig, ax = plt.subplots(figsize=(6.5, 3.2))
vals = [b05['apparent_yoy_naive_pct'], b05['true_comparable_yoy_pct']]
bars = ax.bar(['未重述直接对比(错误)', '重述后可比对比(正确)'], vals, color=['#B5482D', '#2F5D62'], width=0.45)
ax.axhline(0, color='#333'); ax.set_ylim(-5, 9)
for b, v in zip(bars, vals):
    ax.text(b.get_x()+b.get_width()/2, v + (0.35 if v > 0 else -1.2), f'{v:+.2f}%', ha='center', fontweight='bold', fontsize=11)
ax.set_title('会计口径未还原导致“成本上升”的反向误判')
plt.tight_layout(); plt.show()"""),
        ("md", "## 2. 可比单位经济性：量价利拆解（2021 重述 – 2025）\n毛利率为产品主营毛利率（分母不含其他业务收入）。"),
        ("code", """ue = pd.read_csv(P / 'product_unit_economics_comparable.csv')
print(ue[['item_std', 'fiscal_year', 'sales_volume_tons', 'unit_price_yuan_per_kg', 'unit_cost_yuan_per_kg', 'unit_gp_yuan_per_kg', 'gross_margin_pct']].round(2).to_string(index=False))

fig, axes = plt.subplots(1, 2, figsize=(10, 3.3))
for ax, prod in zip(axes, ['粽子系列', '月饼系列']):
    g = ue[ue.item_std == prod].sort_values('fiscal_year')
    x = np.arange(len(g))
    ax.plot(x, g['unit_price_yuan_per_kg'], '-o', color='#B5482D', label='单位售价')
    ax.plot(x, g['unit_cost_yuan_per_kg'], '-s', color='#2F5D62', label='单位成本(含履约)')
    ax.plot(x, g['unit_gp_yuan_per_kg'], '--^', color='#D99B26', label='单位毛利')
    ax.set_xticks(x); ax.set_xticklabels(g['fiscal_year'])
    ax.set_title(f'{prod}（元/kg）'); ax.legend(fontsize=8)
plt.tight_layout(); plt.show()"""),
        ("md", """### 产品盈利质量解读
- **粽子**：单位成本 2024 降至 20.49 元/kg（-5.96%）推动毛利率达 44.16% 高点；2025 单位成本 +2.56%、售价微降，毛利率回落至 39.78%。
- **月饼**：单位售价从 82.72 元/kg 跌至 57.84 元/kg（累计跌约 30%），2021–2024 降价快于降本（成本 62.90→47.67 元/kg）使毛利率压至 16.92%，2025 靠成本进一步降至 45.52 元/kg 修复至 21.29%。"""),
        ("md", "## 3. 供应链：自产/委外、双口径产销率与产能季节性\n**口径红线**：年报“生产量”仅为自产产量！自产口径产销率（2025 为 **117.00%**）不含委外供给，**不等于供不应求**；含委外口径产销率为 **97.72%**。"),
        ("code", """supply = pd.read_csv(P / 'product_supply_annual.csv')
z = supply[supply.product_short == '粽子']
print(z[['fiscal_year', 'own_production_tons', 'outsourced_production_tons', 'sales_volume_tons', 'self_supply_share_pct', 'sell_through_self_caliber_pct', 'sell_through_incl_outsourcing_pct']].round(2).to_string(index=False))

cap = pd.read_csv(P / 'ipo_capacity_utilization_quarterly.csv')
print('\\n招股书成品产能利用率(%)：')
print(cap.pivot(index='quarter', columns='fiscal_year', values='utilization_finished_pct').round(2).to_string())

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.3))
x = np.arange(len(z))
ax1.bar(x, z['own_production_tons']/1000, color='#2F5D62', label='自产(千吨)')
ax1.bar(x, z['outsourced_production_tons']/1000, bottom=z['own_production_tons']/1000, color='#D99B26', label='委外(千吨)')
ax1.set_xticks(x); ax1.set_xticklabels(z['fiscal_year']); ax1.set_title('粽子产量结构（千吨）'); ax1.legend(fontsize=8)
for qi, qv in enumerate([1, 2, 3, 4]):
    sub = cap[cap.quarter == qv].sort_values('fiscal_year')
    ax2.bar(np.arange(len(sub)) + (qi - 1.5) * 0.2, sub['utilization_finished_pct'], width=0.19, label=f'Q{qv}')
ax2.axhline(100, color='k', ls='--', lw=0.8)
ax2.set_xticks(range(3)); ax2.set_xticklabels([2019, 2020, 2021]); ax2.set_title('产能利用率：Q2 190-225% vs Q3 不足13%')
ax2.legend(fontsize=8, ncol=4)
plt.tight_layout(); plt.show()"""),
        ("md", "### 成本结构口径提醒\n年报成本表“占总成本比例”列分母为合并总成本（粽子各项相加约 69%），分析单品结构须按 `amount_curr_wan` 内部归一化。"),
        ("code", """cs = pd.read_csv(P / 'annual_cost_structure.csv')
piv = cs[cs.entity == '粽子系列'].pivot_table(index='fiscal_year', columns='cost_item', values='amount_curr_wan')
print('粽子单品内部成本构成（金额归一化，%）：')
print((piv.div(piv.sum(axis=1), axis=0) * 100).round(2).to_string())"""),
        ("md", "## 4. 电商费用效率、渠道毛利与合同负债先行信号\n渠道“电子商务”与地区“电商”口径不同（2021 分别为 85,101.80 万元与 55,420.22 万元），不可混同。"),
        ("code", """plat = pd.read_csv(P / 'platform_fee_ecommerce_annual.csv')
print('平台费率与电商毛利率：')
print(plat[['fiscal_year', 'ecom_revenue_wan', 'platform_fee_ratio_pct', 'ecom_gm_pct']].round(2).to_string(index=False))

seg = pd.read_csv(P / 'annual_segment_finance.csv')
s25 = seg[(seg.fiscal_year == 2025) & (seg.dimension == 'channel') & (~seg.is_total)]
print('\\n2025 分渠道毛利率(含运输履约)：')
print(s25[['item_std', 'revenue_wan', 'gross_margin_pct', 'gm_change_pp']].sort_values('gross_margin_pct', ascending=False).round(2).to_string(index=False))

q1q2 = pd.read_csv(M / '04b_q1_prepayment_vs_q2_revenue.csv')
print('\\nQ1 末合同负债蓄水与当年 Q2 收入对照：')
print(q1q2[['fiscal_year', 'q1_end_contract_liab_wan', 'q1_contract_liab_yoy_pct', 'q2_main_rev_yoy_pct', 'q2_zongzi_rev_yoy_pct']].round(2).to_string(index=False))"""),
        ("md", """### 渠道盈利与先行指标结论
1. **毛利分层**：2025 连锁门店毛利率 57.27%（+1.16pp），但经销商（35.31%，-2.93pp）与电商（36.45%，-2.36pp）毛利率下滑拖累主营整体毛利率至 37.64%（-1.99pp）。
2. **平台费率**：由 2019 的 13.76% 降至 2022–2024 的 9.25%–9.65%，2025 回升至 **10.58%**。
3. **蓄水信号（仅 n=3）**：2026Q1 末合同负债 31,099.27 万元（同比 **-18.39%**）、存货 -20.07% → 2026Q2 主营 -5.88%。2024–2026 三年方向一致，但小样本不作因果推断。"""),
        ("md", "## 5. 数据质量审计汇总\n解析脚本内置 fail-fast：任一勾稽断言不通过即拒绝落盘。"),
        ("code", """v_op = pd.read_csv(P / 'validation_operating.csv')
v_fi = pd.read_csv(P / 'validation_filings.csv')
print(f"经营公告勾稽: {int(v_op['passed'].sum())}/{len(v_op)}；财报/招股书勾稽: {int(v_fi['passed'].sum())}/{len(v_fi)}")
assert v_op['passed'].all() and v_fi['passed'].all()
print("全部 1,121 项自动化勾稽校验 100% 通过。")"""),
    ]
    build_and_run("02_margin_supply_chain", cells)


def main() -> None:
    nb1()
    nb2()


if __name__ == "__main__":
    main()
