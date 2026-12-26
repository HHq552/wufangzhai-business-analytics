"""生成项目一全部 15 张分析图表（GitHub 展示用 SVG 转曲 + 本地高清 PNG）。"""
from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from matplotlib.patches import FancyBboxPatch

from src.config import PROCESSED_DIR, DATA_DIR, PALETTE, setup_matplotlib, save_fig

setup_matplotlib()
AN_DIR = PROCESSED_DIR / "analysis"
MET_DIR = PROCESSED_DIR / "metrics"

C_MAIN = PALETTE["main"]
C_ACC = PALETTE["accent"]
C_GOLD = PALETTE["gold"]
C_NEU = PALETTE["neutral"]
C_PURP = "#8A7CA5"


def footnote(fig, text: str):
    fig.text(0.01, -0.03, text, fontsize=8.2, color="#4B5563", ha="left", va="top")


def clean_spines(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


# 01 31季主营收入全景 + 同比
def fig01(main31):
    fig, ax1 = plt.subplots(figsize=(13, 5.8))
    ax2 = ax1.twinx()
    x = np.arange(len(main31))
    colors = [C_GOLD if q == 2 else (C_MAIN if q in (1, 3) else "#C9B6A6") for q in main31["quarter"]]
    ax1.bar(x, main31["main_revenue_wan"] / 10000.0, color=colors, width=0.72, label="单季主营收入（左轴，亿元）")
    ax2.plot(x[3:], main31["revenue_yoy_pct"].iloc[3:], color=C_ACC, marker="o", ms=4, lw=1.8, label="单季主营同比（右轴，%）")
    ax2.axhline(0, color=C_ACC, lw=0.8, ls=":")
    # 招股书披露区间底色
    ax1.axvspan(-0.6, 11.5, color="#EFF6FF", alpha=0.7, zorder=0)
    ax1.text(5.5, 17.8, "招股书披露区间（2019–2021）", ha="center", fontsize=9, color="#1D4ED8")

    ax1.set_xticks(x)
    ax1.set_xticklabels([f"{lbl[2:4]}Q{lbl[-1]}" for lbl in main31["quarter_key"]], fontsize=8.2)
    ax1.set_ylabel("单季主营收入（亿元）")
    ax2.set_ylabel("单季同比（%）", color=C_ACC)
    ax2.tick_params(axis="y", colors=C_ACC)
    ax1.set_ylim(0, 20.5)
    ax2.set_ylim(-78, 102)
    clean_spines(ax1)
    ax2.spines["top"].set_visible(False)

    # 标注关键年份Q1位置与极值
    for i, r in main31.iterrows():
        if r.quarter == 2:
            ax1.text(i, r.main_revenue_wan / 10000.0 + 0.3, f"{r.main_revenue_wan/10000:.1f}", ha="center", fontsize=7.8, color="#7C4A03", fontweight="bold")

    i_26q3 = main31.index[main31.quarter_key == "2026Q3"][0]
    ax2.annotate("2026Q3 +18.2%\n单季拐点", xy=(i_26q3, 18.19), xytext=(i_26q3 - 4.8, 56),
                 arrowprops=dict(arrowstyle="->", color=C_ACC), fontsize=9, fontweight="bold", color=C_ACC, bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="none", alpha=0.92))
    i_25q3 = main31.index[main31.quarter_key == "2025Q3"][0]
    ax2.annotate("2025Q3 -14.9%\n中秋落Q4+端午早", xy=(i_25q3, -14.92), xytext=(i_25q3 - 8.5, -56),
                 arrowprops=dict(arrowstyle="->", color=C_MAIN), fontsize=8.8, color=C_MAIN, bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="none", alpha=0.92))

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper right", ncol=1, fontsize=9)
    ax1.set_title("五芳斋单季主营收入 31 季全景（2019Q1–2026Q3）：Q2 端午旺季独大，节令错位主导单季波动", pad=14)
    footnote(fig, "注：黄色为Q2（端午旺季），红色为Q1/Q3，米色为Q4。2019Q1–2021Q4取自招股说明书，2022Q1起取自各期经营数据公告产品加总；主营收入不受运输费重分类影响。")
    fig.tight_layout()
    save_fig(fig, "fig01_revenue_seasonality_31q")
    plt.close(fig)


# 02 节令漂移：端午缓冲天数与中秋落季对收入同比的关系
def fig02(hol_imp, main31):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.4), gridspec_kw={"width_ratios": [1, 1.08]})
    hol_imp = hol_imp.dropna(subset=["q2_main_rev_yoy_pct"]).reset_index(drop=True)
    years = hol_imp["fiscal_year"].astype(str).tolist()
    buf = hol_imp["duanwu_days_before_q2_end"].values
    q1y = hol_imp["q1_main_rev_yoy_pct"].values
    q2y = hol_imp["q2_main_rev_yoy_pct"].values
    x = np.arange(len(years))
    ax1.bar(x - 0.2, q1y, width=0.38, color=C_ACC, alpha=0.88, label="Q1 主营同比")
    ax1.bar(x + 0.2, q2y, width=0.38, color=C_MAIN, alpha=0.9, label="Q2 主营同比")
    ax1.axhline(0, color="#333", lw=0.8)
    ax1.set_xticks(x)
    ax1.set_xticklabels(years)
    ax1.set_ylabel("单季主营同比（%）")
    ax1.set_title("端午公历漂移年份的 Q1/Q2 同比分化", loc="left")
    for i, (b, y_) in enumerate(zip(buf, years)):
        pass
    ax1b = ax1.twinx()
    ax1b.plot(x, buf, color="#1F2937", marker="D", ms=5, lw=1.5, ls="--", label="端午距6/30天数（右轴）")
    ax1b.set_ylabel("端午距 Q2 末（6月30日）天数", color="#1F2937")
    ax1b.set_ylim(0, 42)
    for i, b in enumerate(buf):
        ax1b.annotate(f"{int(b)}天", xy=(i, b), xytext=(0, 6), textcoords="offset points", ha="center", fontsize=8, fontweight="bold", color="#1F2937")
    clean_spines(ax1)
    ax1b.spines["top"].set_visible(False)
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1b.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=8.2)

    # 右图：Q3 主营同比按中秋落 Q3 还是 Q4 分组（2019–2026）
    q3y = hol_imp["q3_main_rev_yoy_pct"].values
    ma_q = hol_imp["midautumn_quarter"].values
    cols3 = [C_GOLD if mq == 4 else C_ACC for mq in ma_q]
    ax2.bar(x, q3y, color=cols3, width=0.58)
    ax2.axhline(0, color="#333", lw=0.8)
    ax2.set_xticks(x)
    ax2.set_xticklabels(years)
    ax2.set_ylabel("Q3 单季主营同比（%）")
    ax2.set_title("Q3 同比与中秋是否落在 Q3 的关系", loc="left")
    for i, (v, mq, md) in enumerate(zip(q3y, ma_q, hol_imp["midautumn_date"])):
        va = "bottom" if v >= 0 else "top"
        off = 0.8 if v >= 0 else -0.8
        ax2.text(i, v + off, f"{v:.1f}%\n(中秋{md[5:]})", ha="center", va=va, fontsize=7.8, fontweight="bold",
                 color="#7C4A03" if mq == 4 else C_ACC)
    ax2.set_ylim(min(q3y) - 12, max(q3y) + 15)
    clean_spines(ax2)
    from matplotlib.patches import Patch
    ax2.legend(handles=[Patch(color=C_ACC, label="中秋落在 Q3（9月）"), Patch(color=C_GOLD, label="中秋落在 Q4（10月）")], loc="upper right", fontsize=8.8)
    fig.suptitle("节令错位效应：2025 端午最早（5/31）+ 中秋落 Q4 致 Q3 承压，2026 端午推迟19天 + 中秋回 Q3 现共振回补", y=1.02, fontsize=12.5, fontweight="bold")
    footnote(fig, "注：左图虚线为6月30日减端午日期（天数越多代表端午越早、Q2内销售确认缓冲越长）；2019年因缺2018基数未画同比；2020Q1低值为疫情期间门店停摆冲击。")
    fig.tight_layout()
    save_fig(fig, "fig02_festival_shift_vs_yoy")
    plt.close(fig)


# 03 渠道结构 2019–2025 年度 + 2026前三季度
def fig03(ipo_ch, seg_fin, ch_ytd):
    years = list(range(2019, 2026))
    ch_order = ["经销商", "电子商务", "连锁门店", "商超", "其他"]
    mat = {c: [] for c in ch_order}
    for y in years:
        tot_y = 0.0
        vals = {}
        for c in ch_order:
            if y <= 2021:
                v = float(ipo_ch[(ipo_ch.fiscal_year == y) & (ipo_ch.item_std == c)]["revenue_wan"].iloc[0])
            else:
                v = float(seg_fin[(seg_fin.fiscal_year == y) & (seg_fin.dimension == "channel") & (seg_fin.item_std == c) & (seg_fin.caliber.str.startswith("年报当期"))]["revenue_wan"].iloc[0])
            vals[c] = v
            tot_y += v
        for c in ch_order:
            mat[c].append(vals[c] / tot_y * 100.0)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.4), gridspec_kw={"width_ratios": [2.5, 1]})
    x = np.arange(len(years) + 1)
    labels = [str(y) for y in years] + ["2026\n前三季"]
    # 2026 前三季
    tot26 = sum(ytd_lookup(ch_ytd, 2026, 3, "channel", c) for c in ch_order)
    for c in ch_order:
        v26 = ytd_lookup(ch_ytd, 2026, 3, "channel", c) / tot26 * 100.0
        mat[c].append(v26)
    bottom = np.zeros(len(x))
    for c in ch_order:
        vals = np.array(mat[c])
        ax1.bar(x, vals, bottom=bottom, color=PALETTE[c], width=0.65, label=c, edgecolor="white", lw=0.5)
        for xi, (v, b) in enumerate(zip(vals, bottom)):
            if v >= 5.5:
                ax1.text(xi, b + v / 2, f"{v:.1f}%", ha="center", va="center", fontsize=8.2,
                         color="white" if c in ("经销商", "连锁门店") else "#1F2937", fontweight="bold")
        bottom += vals
    ax1.axvline(5.5, color="#6B7280", ls="--", lw=1)
    ax1.text(5.5, 103, "左：招股书口径  |  右：年报口径", ha="center", fontsize=8.2, color="#4B5563")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylim(0, 108)
    ax1.set_ylabel("渠道收入占主营收入比重（%）")
    ax1.set_title("2019–2026 渠道收入结构迁移（100% 堆叠）", loc="left")
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=5, fontsize=8.8)
    clean_spines(ax1)

    # 右：经销商与电子商务年度收入金额（亿元）
    dx = np.arange(len(years))
    d_rev = [float(ipo_ch[(ipo_ch.fiscal_year == y) & (ipo_ch.item_std == "经销商")]["revenue_wan"].iloc[0]) / 10000 if y <= 2021
             else float(seg_fin[(seg_fin.fiscal_year == y) & (seg_fin.dimension == "channel") & (seg_fin.item_std == "经销商") & (seg_fin.caliber.str.startswith("年报当期"))]["revenue_wan"].iloc[0]) / 10000 for y in years]
    e_rev = [float(ipo_ch[(ipo_ch.fiscal_year == y) & (ipo_ch.item_std == "电子商务")]["revenue_wan"].iloc[0]) / 10000 if y <= 2021
             else float(seg_fin[(seg_fin.fiscal_year == y) & (seg_fin.dimension == "channel") & (seg_fin.item_std == "电子商务") & (seg_fin.caliber.str.startswith("年报当期"))]["revenue_wan"].iloc[0]) / 10000 for y in years]
    ax2.plot(dx, d_rev, marker="o", color=PALETTE["经销商"], lw=2, label="经销商（亿元）")
    ax2.plot(dx, e_rev, marker="s", color=PALETTE["电子商务"], lw=2, label="电子商务（亿元）")
    for i in (0, 3, 5, 6):
        ax2.text(i, d_rev[i] + 0.22, f"{d_rev[i]:.2f}", ha="center", fontsize=7.5, color=PALETTE["经销商"])
        ax2.text(i, e_rev[i] - 0.45, f"{e_rev[i]:.2f}", ha="center", fontsize=7.5, color="#B45309")
    ax2.set_xticks(dx)
    ax2.set_xticklabels(years, fontsize=8.5)
    ax2.set_ylim(3, 11.5)
    ax2.set_ylabel("年度渠道收入（亿元）")
    ax2.set_title("两大渠道收入金额走势", loc="left")
    ax2.legend(loc="upper right", fontsize=8.2)
    clean_spines(ax2)
    footnote(fig, "注：渠道'电子商务'含B2C/线上等业务，与地区分部中与七大区互斥的'电商'项口径不同，不可混同；2019–2021取招股书，2022–2025取年报，2026取前三季经营公告。")
    fig.tight_layout()
    save_fig(fig, "fig03_channel_structure_7yr")
    plt.close(fig)


# 04 2026Q3 单季拐点金额桥瀑布 + 分产品同比序列
def fig04(opq):
    qks = ["2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"]
    prods = ["粽子系列", "月饼系列", "蛋制品、糕点及其他"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.3), gridspec_kw={"width_ratios": [1.08, 1]})
    x = np.arange(len(qks))
    w = 0.26
    for pi, prod in enumerate(prods):
        ds = [float(opq[(opq.quarter_key == q) & (opq.dimension == "product") & (opq.item_std == prod)]["delta_revenue_wan_yoy"].iloc[0]) / 100.0 for q in qks]
        ax1.bar(x + (pi - 1) * w, ds, width=w * 0.94, color=PALETTE[prod], label=f"{prod}增量（百万）")
    ax1.axhline(0, color="#333", lw=0.8)
    ax1.set_xticks(x)
    ax1.set_xticklabels(qks, fontsize=8.4)
    ax1.set_ylim(-36, 68)
    ax1.set_ylabel("单季同比绝对增量（百万元）")
    ax1b = ax1.twinx()
    tot_yoy = []
    for q in qks:
        s4 = opq[(opq.quarter_key == q) & (opq.dimension == "product")]
        tot_yoy.append(float(s4["delta_revenue_wan_yoy"].sum()) / (float(s4["revenue_quarter_wan"].sum()) - float(s4["delta_revenue_wan_yoy"].sum())) * 100)
    ax1b.plot(x, tot_yoy, color="#1F2937", marker="o", lw=2, label="主营整体同比（%，右轴）")
    ax1b.set_ylim(-25, 30)
    ax1b.set_ylabel("主营整体同比（%）", color="#1F2937")
    ax1b.tick_params(axis="y", colors="#1F2937")
    ax1b.spines["top"].set_visible(False)
    ax1.set_title("产品单季同比绝对增量（柱）与主营同比（线）", loc="left")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1b.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=7.8, ncol=2)
    clean_spines(ax1)

    # 右：2026Q3 主营金额桥（2025Q3 -> 2026Q3，万元）
    p_all = ["粽子系列", "月饼系列", "蛋制品、糕点及其他"]
    base_25q3 = sum(float(opq[(opq.quarter_key == "2025Q3") & (opq.dimension == "product") & (opq.item_std == p)]["revenue_quarter_wan"].iloc[0]) for p in p_all)
    deltas = [float(opq[(opq.quarter_key == "2026Q3") & (opq.dimension == "product") & (opq.item_std == p)]["delta_revenue_wan_yoy"].iloc[0]) for p in p_all]
    end_26q3 = sum(float(opq[(opq.quarter_key == "2026Q3") & (opq.dimension == "product") & (opq.item_std == p)]["revenue_quarter_wan"].iloc[0]) for p in p_all)
    # 餐食系列也纳入（虽然为0/极小，检查p_all是否覆盖全部4个产品）
    all_4 = ["粽子系列", "月饼系列", "餐食系列", "蛋制品、糕点及其他"]
    deltas = [float(opq[(opq.quarter_key == "2026Q3") & (opq.dimension == "product") & (opq.item_std == p)]["delta_revenue_wan_yoy"].iloc[0]) for p in all_4]
    labels_w = ["2025Q3\n主营", "粽子\n+8.5%", "月饼\n+32.5%", "餐食", "蛋制品等\n+45.4%", "2026Q3\n主营"]
    running = base_25q3
    xs = np.arange(len(labels_w))
    ax2.bar(0, base_25q3 / 10000, color=C_ACC, width=0.62)
    ax2.text(0, base_25q3 / 10000 + 0.12, f"{base_25q3/10000:.2f}亿", ha="center", fontsize=8.5, fontweight="bold")
    for i, d in enumerate(deltas, start=1):
        h = d / 10000
        bottom = running / 10000 if h >= 0 else (running / 10000 + h)
        col = C_MAIN if h >= 0 else "#4C7C78"
        ax2.bar(i, abs(h), bottom=bottom, color=col if abs(h) > 0.001 else "#E5E7EB", width=0.62)
        ax2.text(i, bottom + abs(h) + 0.12, f"{h:+.2f}亿" if abs(h) >= 0.005 else "0.00", ha="center", fontsize=8, fontweight="bold", color=col)
        running += d
    ax2.bar(5, end_26q3 / 10000, color=C_MAIN, width=0.62)
    ax2.text(5, end_26q3 / 10000 + 0.12, f"{end_26q3/10000:.2f}亿", ha="center", fontsize=8.5, fontweight="bold")
    for i in range(len(xs) - 1):
        yv = (base_25q3 if i == 0 else (base_25q3 + sum(deltas[:i]))) / 10000
        ax2.plot([xs[i] + 0.31, xs[i + 1] - 0.31], [yv, yv], color="#9CA3AF", ls=":", lw=1)
    ax2.set_xticks(xs)
    ax2.set_xticklabels(labels_w, fontsize=8.2)
    ax2.set_ylim(0, 5.4)
    ax2.set_ylabel("单季主营收入（亿元）")
    ax2.set_title(f"2026Q3 主营同比 +18.19% 增量桥（+{(end_26q3-base_25q3)/10000:.2f}亿）", loc="left")
    clean_spines(ax2)
    footnote(fig, "注：右图按产品边际披露严格加总，2026Q3各产品同比均为正值；不存在产品×渠道交叉矩阵披露，因此不能将月饼+32.5%直接解读为'电商月饼'增速。")
    fig.tight_layout()
    save_fig(fig, "fig04_2026q3_inflection_bridge")
    plt.close(fig)


# 05 小基数陷阱：同比 vs 真实增长贡献
def fig05(sb):
    # 挑选同比倍数极高但贡献微小的真实案例 + 真实大贡献项
    cases = [
        ("2024Q2\n月饼(产品)", 13358.33, 0.0196, "32.1万元"),
        ("2024Q1\n东北(地区)", 8860.71, 0.1246, "24.8万元"),
        ("2025Q1\n月饼(产品)", 723.39, 0.2217, "42.7万元"),
        ("2026Q3\n粽子(产品)", 8.49, 4.1036, "+1,556.9万元"),
        ("2026Q3\n经销商(渠道)", 13.48, 2.8101, "+1,066.2万元"),
        ("2026Q3\n月饼(产品)", 32.49, 10.5810, "+4,014.5万元"),
        ("2026Q3\n电子商务(渠道)", 32.93, 15.1223, "+5,737.5万元"),
    ]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), sharey=True)
    ypos = np.arange(len(cases))[::-1]
    labs = [c[0] for c in cases]
    yoys = [c[1] for c in cases]
    contribs = [c[2] for c in cases]
    cols = ["#B91C1C" if c < 0.3 else C_ACC for c in contribs]
    ax1.barh(ypos, [min(v, 140) for v in yoys], color=cols, height=0.58, alpha=0.88)
    for yp, v in zip(ypos, yoys):
        txt = f"{v:,.0f}%" + ("（截断显示）" if v > 140 else "")
        ax1.text(min(v, 140) + 2, yp, txt, va="center", fontsize=8.8, fontweight="bold", color="#7F1D1D" if v > 1000 else "#1F2937")
    ax1.set_xlim(0, 235)
    ax1.set_yticks(ypos)
    ax1.set_yticklabels(labs, fontsize=9)
    ax1.set_xlabel("单季同比增速（%，>140%截断显示）")
    ax1.set_title("只看同比增速：前三个案例“暴涨百倍”", loc="left")
    clean_spines(ax1)

    ax2.barh(ypos, contribs, color=cols, height=0.58)
    for yp, c, (_, _, _, delta_s) in zip(ypos, contribs, cases):
        ax2.text(c + 0.18, yp, f"{c:+.3f}pp（绝对增量 {delta_s}）", va="center", fontsize=8.5, fontweight="bold", color="#7F1D1D" if c < 0.3 else C_ACC)
    ax2.set_xlim(0, 31)
    ax2.axvline(0, color="#333", lw=0.8)
    ax2.set_xlabel("对当季主营收入增长的贡献（百分点 pp）")
    ax2.set_title("看真实增长贡献：拉动引擎一目了然", loc="left")
    clean_spines(ax2)
    fig.suptitle("小基数陷阱：同比 +13,358% 的月饼只拉动主营 +0.020pp，不到电商渠道贡献（+15.12pp）的零头", y=1.02, fontsize=12.2, fontweight="bold")
    footnote(fig, "注：红色为典型小基数高增速项（增长贡献<0.25pp），青色为真实贡献驱动项；增长贡献pp = 细分项同比绝对增量 / 去年同季主营收入合计 × 100。")
    fig.tight_layout()
    save_fig(fig, "fig05_small_base_trap_vs_contribution")
    plt.close(fig)


# 06 渠道与地理大区单季同比热力图
def fig06(opq):
    qks = [f"{y}Q{q}" for y in range(2024, 2027) for q in range(1, 5) if f"{y}Q{q}" <= "2026Q3"]
    chs = ["电子商务", "经销商", "连锁门店", "商超", "其他"]
    regs = ["华东", "华北", "华中", "华南", "西南", "西北", "东北", "境外"]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12.5, 8.4), gridspec_kw={"height_ratios": [5, 8]})
    for ax, items, dim, ttl in (
        (ax1, chs, "channel", "分渠道单季收入同比（%）"),
        (ax2, regs, "region", "分地理区域单季收入同比（%，剔除地区口径中的'电商'项）"),
    ):
        mat = np.full((len(items), len(qks)), np.nan)
        annot = np.empty((len(items), len(qks)), dtype=object)
        for i, it in enumerate(items):
            for j, qk in enumerate(qks):
                s = opq[(opq.quarter_key == qk) & (opq.dimension == dim) & (opq.item_std == it)]["revenue_quarter_yoy_pct"]
                v = float(s.iloc[0]) if len(s) and not pd.isna(s.iloc[0]) else np.nan
                mat[i, j] = np.clip(v, -60, 65) if not np.isnan(v) else np.nan
                annot[i, j] = f"{v:+.1f}%" if not np.isnan(v) and abs(v) < 100 else (f"{v:,.0f}%*" if not np.isnan(v) else "—")
        im = ax.imshow(mat, aspect="auto", cmap="RdYlGn_r", vmin=-60, vmax=65)
        ax.set_xticks(range(len(qks)))
        ax.set_xticklabels(qks, fontsize=8.8)
        ax.set_yticks(range(len(items)))
        ax.set_yticklabels(items, fontsize=9.5)
        for i in range(len(items)):
            for j in range(len(qks)):
                val = mat[i, j]
                tc = "white" if (not np.isnan(val) and (val > 42 or val < -42)) else "#111827"
                ax.text(j, i, annot[i, j], ha="center", va="center", fontsize=8.2 if len(annot[i, j]) < 8 else 6.8, color=tc, fontweight="bold")
        ax.set_title(ttl, loc="left", pad=8)
        ax.grid(False)
        ax.spines[:].set_visible(False)
        # 突出 2026Q3 列
        j26 = qks.index("2026Q3")
        ax.add_patch(plt.Rectangle((j26 - 0.5, -0.5), 1, len(items), fill=False, edgecolor=C_MAIN, lw=2.4))
    fig.suptitle("边际增长热力图：渠道电商化与区域分化并存（红框为 2026Q3 单季拐点）", y=0.995, fontsize=13, fontweight="bold")
    footnote(fig, "注：色阶限制在 [-60%, +65%]；带 * 单元格为极端小基数超界值（如2024Q1东北+8,860.7%但绝对增量仅24.8万元），不代表大体量扩张。")
    fig.tight_layout()
    save_fig(fig, "fig06_channel_region_yoy_heatmap")
    plt.close(fig)


# 07 经销商互斥窗口月均流量与期末存量
def fig07(iv):
    t = iv[iv["is_total"]].reset_index(drop=True)
    fig, ax1 = plt.subplots(figsize=(12.8, 5.4))
    x = np.arange(len(t))
    ax1.bar(x - 0.18, t["added_per_month"], width=0.36, color=C_ACC, label="月均新增经销商（家/月，左轴）")
    ax1.bar(x + 0.18, -t["removed_per_month"], width=0.36, color=C_MAIN, label="月均退出经销商（家/月，取负，左轴）")
    ax1.axhline(0, color="#333", lw=0.8)
    ax1.set_xticks(x)
    ax1.set_xticklabels(t["interval_label"], rotation=35, ha="right", fontsize=8.8)
    ax1.set_ylabel("月均经销商流量（家/月）")
    ax1.set_ylim(-62, 55)

    ax2 = ax1.twinx()
    ax2.plot(x, t["end_dealers"], color="#1F2937", marker="o", lw=2, ms=5, label="期末经销商总数（家，右轴）")
    ax2.set_ylabel("期末经销商总数（家）", color="#1F2937")
    ax2.set_ylim(450, 780)
    for i in [0, 4, 8, 13, 16]:
        ax2.text(i, t.loc[i, "end_dealers"] + 8, f"{int(t.loc[i, 'end_dealers'])}", ha="center", fontsize=8.5, fontweight="bold", color="#1F2937")
    ax1.text(0.02, 0.93, "2022Q1-Q3 为9个月窗口\n（按月均流量折算可比）", transform=ax1.transAxes, fontsize=8.5, color="#374151",
             bbox=dict(boxstyle="round,pad=0.35", fc="#F3F4F6", ec="none"))
    clean_spines(ax1)
    ax2.spines["top"].set_visible(False)
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=9)
    ax1.set_title("经销商网络“大换血”：Q1 节后集中淘汰旧商、Q2 旺季前补招新商，期末总数自峰值 737 降至 550 家", pad=12)
    footnote(fig, "注：2023Q3退出数为0系公告前三季度累计退出数减上半年累计退出数差分所得（真实披露）；全国分区域加总已含2026Q3首次单列的境外经销商8家。")
    fig.tight_layout()
    save_fig(fig, "fig07_dealer_flow_turnover")
    plt.close(fig)


# 08 单商提货强度与经销商渠道收入
def fig08(dp):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.6, 5.0))
    x = np.arange(len(dp))
    yrs = dp["fiscal_year"].astype(str).tolist()
    ax1.bar(x, dp["dealer_channel_revenue_wan"] / 10000.0, color=C_MAIN, width=0.5, alpha=0.88, label="经销商渠道年收入（亿元）")
    ax1.set_ylim(0, 11)
    ax1.set_xticks(x)
    ax1.set_xticklabels(yrs)
    ax1.set_ylabel("经销商渠道年收入（亿元）", color=C_MAIN)
    ax1b = ax1.twinx()
    ax1b.plot(x, dp["dealer_end"], color="#1F2937", marker="o", lw=2, label="年末经销商数量（家）")
    ax1b.set_ylim(450, 800)
    ax1b.set_ylabel("年末经销商数量（家）")
    for xi, v in zip(x, dp["dealer_end"]):
        ax1b.text(xi, v + 12, f"{int(v)}家", ha="center", fontsize=8.8, fontweight="bold")
    ax1.set_title("经销商渠道收入与年末经销商数量", loc="left")
    clean_spines(ax1)
    ax1b.spines["top"].set_visible(False)

    ax2.bar(x, dp["avg_revenue_per_dealer_wan"], color=C_ACC, width=0.5, alpha=0.9, label="单商年均批发额（万元/家）")
    ax2.set_ylim(0, 150)
    ax2.set_xticks(x)
    ax2.set_xticklabels(yrs)
    ax2.set_ylabel("按年均经销商数折算（万元/家）")
    for xi, v in zip(x, dp["avg_revenue_per_dealer_wan"]):
        ax2.text(xi, v + 2.5, f"{v:.1f}", ha="center", fontsize=9.5, fontweight="bold", color=C_ACC)
    ax2b = ax2.twinx()
    ax2b.plot(x, dp["dealer_rev_share_in_main_pct"], color=C_GOLD, marker="s", lw=2, label="经销商收入占主营比重（%）")
    ax2b.set_ylim(30, 38)
    ax2b.set_ylabel("占主营收入比重（%）", color="#7C4A03")
    ax2.set_title("单商年均出货强度：2025 逆势回升 +7.5%", loc="left")
    clean_spines(ax2)
    ax2b.spines["top"].set_visible(False)
    footnote(fig, "注：单商年均出货强度=经销商渠道年度收入/[(年初数+年末数)/2]，衡量公司向经销商批发确认收入强度，不等同于终端零售POS动销；2025收入降幅收窄主因数量为基数收缩。")
    fig.tight_layout()
    save_fig(fig, "fig08_single_dealer_efficiency")
    plt.close(fig)


# 09 合同负债/存货先行蓄水信号
def fig09(bs_iv, q1q2):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={"width_ratios": [1.5, 1]})
    x = np.arange(len(bs_iv))
    ax1.plot(x, bs_iv["inventory_end_wan"] / 10000.0, marker="o", color=C_ACC, lw=2, label="期末存货（亿元）")
    ax1.plot(x, bs_iv["contract_liab_end_wan"] / 10000.0, marker="s", color=C_MAIN, lw=2, label="期末合同负债（亿元，经销商打款蓄水）")
    q1_idx = [i for i, q in enumerate(bs_iv["quarter"]) if q == 1]
    for i in q1_idx:
        ax1.annotate(f"Q1末\n{bs_iv.loc[i,'contract_liab_end_wan']/10000:.2f}亿", xy=(i, bs_iv.loc[i, "contract_liab_end_wan"] / 10000.0),
                     xytext=(i - 0.3, bs_iv.loc[i, "contract_liab_end_wan"] / 10000.0 + 0.75), fontsize=8, fontweight="bold", color=C_MAIN)
    ax1.set_xticks(x)
    ax1.set_xticklabels(bs_iv["quarter_key"], rotation=35, ha="right", fontsize=8.2)
    ax1.set_ylim(0, 6.3)
    ax1.set_ylabel("金额（亿元）")
    ax1.set_title("合同负债与存货在每年 Q1 末同步冲顶（端午备货打款）", loc="left")
    ax1.legend(loc="upper right", fontsize=8.5)
    clean_spines(ax1)

    yrs = q1q2["fiscal_year"].astype(str).tolist()
    xx = np.arange(len(yrs))
    ax2.plot(xx - 0.14, q1q2["q1_contract_liab_yoy_pct"], marker="o", color=C_MAIN, lw=2, label="上年Q1末合同负债同比(%)")
    ax2.plot(xx + 0.14, q1q2["q2_main_rev_yoy_pct"], marker="s", color=C_ACC, lw=2, label="当年Q2主营收入同比(%)")
    for i in range(len(yrs)):
        ax2.text(xx[i] - 0.14, q1q2.loc[i, "q1_contract_liab_yoy_pct"] - 1.5, f"{q1q2.loc[i,'q1_contract_liab_yoy_pct']:.1f}%", ha="center", fontsize=8, color=C_MAIN, fontweight="bold")
        ax2.text(xx[i] + 0.14, q1q2.loc[i, "q2_main_rev_yoy_pct"] + 1.3, f"{q1q2.loc[i,'q2_main_rev_yoy_pct']:.1f}%", ha="center", fontsize=8, color=C_ACC, fontweight="bold")
    ax2.axhline(0, color="#333", lw=0.8)
    ax2.set_xticks(xx)
    ax2.set_xticklabels(yrs)
    ax2.set_ylim(-25, 8)
    ax2.set_ylabel("同比增速（%）")
    ax2.set_title("Q1末蓄水 vs 当年Q2收入（n=3）", loc="left")
    ax2.legend(loc="lower left", fontsize=8)
    clean_spines(ax2)
    footnote(fig, "注：左图含2022Q3–2026Q3共17个已披露资产负债表时点（上市前2022Q1/Q2未披露，未插值）；右图仅3个可比年度样本，展示方向一致的描述性印证，不作因果推断。")
    fig.tight_layout()
    save_fig(fig, "fig09_contract_liability_leading_signal")
    plt.close(fig)


# 10 会计重分类：单位成本方向误判与公司费用率桥
def fig10(b05, restate):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.8, 5.0))
    naive_y = float(b05.loc[0, "apparent_yoy_naive_pct"])
    true_y = float(b05.loc[0, "true_comparable_yoy_pct"])
    gap = float(b05.loc[0, "misjudgment_gap_pp"])
    ax1.bar([0, 1], [naive_y, true_y], color=[C_MAIN, C_ACC], width=0.48)
    ax1.axhline(0, color="#333", lw=1)
    ax1.text(0, naive_y + 0.25, f"{naive_y:+.2f}%\n（误判为成本上涨）", ha="center", fontsize=10, fontweight="bold", color=C_MAIN)
    ax1.text(1, true_y - 0.3, f"{true_y:+.2f}%\n（真实可比下降）", ha="center", va="top", fontsize=10, fontweight="bold", color=C_ACC)
    ax1.text(0.5, 10.6, f"口径失真幅度达 {gap:.2f} 个百分点\n结论方向完全相反！", ha="center", va="center", fontsize=10, fontweight="bold",
             bbox=dict(boxstyle="round,pad=0.4", fc="#FEF3C7", ec=C_GOLD))
    ax1.set_xticks([0, 1])
    ax1.set_xticklabels(["未重述直接对比\n(2022年报 vs 招股书2021原口径)", "重述还原可比对比\n(2021成本还原含运费履约)"], fontsize=9)
    ax1.set_ylim(-5.8, 12.6)
    ax1.set_ylabel("粽子单位成本同比（%）")
    ax1.set_title("会计重分类陷阱：单位成本方向误判", loc="left")
    clean_spines(ax1)

    r = restate.iloc[0]
    metrics_names = ["综合/整体毛利率影响(pp)", "销售费用率影响(pp)"]
    # 右图直接画销售费用率两时点坡道 + 成本桥金额
    xs2 = [0, 1]
    v_unrest = float(r["selling_exp_ratio_unrestated_pct"])
    v_rest = float(r["selling_exp_ratio_restated_pct"])
    gm_drop = abs(float(r["mechanical_gm_impact_pp"]))
    ax2.plot(xs2, [v_unrest, v_rest], marker="o", ms=9, lw=3, color=C_MAIN, label="销售费用率重分类前→后")
    ax2.fill_between(xs2, [v_unrest, v_unrest], [v_unrest, v_rest], color=C_MAIN, alpha=0.12)
    ax2.text(0, v_unrest + 0.8, f"招股书原口径：{v_unrest:.2f}%", ha="center", fontsize=10, fontweight="bold")
    ax2.text(1, v_rest - 1.6, f"2022年报追溯重述：{v_rest:.2f}%", ha="center", fontsize=10, fontweight="bold", color=C_MAIN)
    ax2.text(0.5, 28.9, f"机械下降 {gm_drop:.2f}pp（费用搬家，非费用率真实改善）", ha="center", fontsize=9.2, fontweight="bold",
             bbox=dict(boxstyle="round,pad=0.35", fc="#EFF6FF", ec=C_ACC))
    ax2.set_xticks(xs2)
    ax2.set_xticklabels(["2021年（重分类前）", "2021年（追溯重述后）"], fontsize=9.5)
    ax2.set_xlim(-0.4, 1.4)
    ax2.set_ylim(18, 31.5)
    ax2.set_ylabel("销售费用率（销售费用 / 营业收入，%）")
    ax2.set_title(f"运输费重分类 {float(r['cost_increase_wan']):,.0f} 万元：收入不变", loc="left")
    clean_spines(ax2)
    footnote(fig, "注：财政部新收入准则将销售商品相关的运输履约成本由销售费用重分类至营业成本并追溯2021同期数；因此跨2022年前后比较毛利率/成本/销售费用率必须统一口径。")
    fig.tight_layout()
    save_fig(fig, "fig10_accounting_reclassification_bridge")
    plt.close(fig)


# 11 粽子与月饼可比量价利
def fig11(ue):
    fig, axes = plt.subplots(2, 1, figsize=(12.5, 8.4), sharex=True)
    for ax, prod in zip(axes, ["粽子系列", "月饼系列"]):
        g = ue[ue["item_std"] == prod].sort_values("fiscal_year")
        x = np.arange(len(g))
        ax.plot(x, g["unit_price_yuan_per_kg"], marker="o", color=C_MAIN, lw=2.2, label="单位售价（元/kg）")
        ax.plot(x, g["unit_cost_yuan_per_kg"], marker="s", color=C_ACC, lw=2.2, label="单位成本（元/kg，含运输履约）")
        ax.plot(x, g["unit_gp_yuan_per_kg"], marker="^", color=C_GOLD, lw=2, ls="--", label="单位毛利（元/kg）")
        for xi, (p, c) in enumerate(zip(g["unit_price_yuan_per_kg"], g["unit_cost_yuan_per_kg"])):
            ax.text(xi, p + (max(g["unit_price_yuan_per_kg"]) * 0.03), f"{p:.1f}", ha="center", fontsize=8.5, color=C_MAIN, fontweight="bold")
            ax.text(xi, c - (max(g["unit_price_yuan_per_kg"]) * 0.07), f"{c:.1f}", ha="center", fontsize=8.5, color=C_ACC, fontweight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels([f"{int(y)}" + ("\n(重述可比)" if int(y) == 2021 else "") for y in g["fiscal_year"]], fontsize=9.5)
        ax.set_ylim(0, max(g["unit_price_yuan_per_kg"]) * 1.24)
        ax.set_ylabel(f"{prod[:2]}（元/kg）")
        ax.set_title(f"{prod}：毛利率 {g['gross_margin_pct'].iloc[0]:.2f}% → 期末 {g['gross_margin_pct'].iloc[-1]:.2f}%", loc="left")
        ax.legend(loc="upper right", ncol=3, fontsize=9)
        clean_spines(ax)
    fig.suptitle("同口径单位经济性（已还原运费履约重分类）：粽子 2024 成本回落增厚毛利，月饼单价四年下探约三成", y=0.995, fontsize=12.8, fontweight="bold")
    footnote(fig, "注：2021年单位成本按2022年报披露的成本同比反推重述成本再除以2021实际销量计算，与2022–2025年报口径一致；单位售价=产品主营收入/销量。")
    fig.tight_layout()
    save_fig(fig, "fig11_unit_economics_comparable")
    plt.close(fig)


# 12 自产委外、产销率双口径与季节性产能利用率
def fig12(supply, cap):
    z = supply[supply["product_short"] == "粽子"].sort_values("fiscal_year").reset_index(drop=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.4), gridspec_kw={"width_ratios": [1, 1.15]})
    x = np.arange(len(z))
    ax1.bar(x, z["own_production_tons"] / 1000.0, color=C_ACC, width=0.52, label="自产生产量（千吨）")
    ax1.bar(x, z["outsourced_production_tons"] / 1000.0, bottom=z["own_production_tons"] / 1000.0, color=C_GOLD, width=0.52, label="委外生产量（千吨）")
    for xi, (o, s) in enumerate(zip(z["own_production_tons"] / 1000.0, z["self_supply_share_pct"])):
        ax1.text(xi, o / 2, f"{o:.1f}", ha="center", va="center", color="white", fontsize=8.8, fontweight="bold")
        ax1.text(xi, (o * 1000 + z.loc[xi, "outsourced_production_tons"]) / 1000 + 1.0, f"自产占比 {s:.1f}%", ha="center", fontsize=8.5, fontweight="bold", color="#1F2937")
    ax1.set_xticks(x)
    ax1.set_xticklabels(z["fiscal_year"].astype(str))
    ax1.set_ylim(0, 66)
    ax1.set_ylabel("粽子产量（千吨）")
    ax1.set_title("粽子产量结构：自产为主，自产率升至 83.5%", loc="left")
    ax1.legend(loc="upper left", fontsize=8.5)
    clean_spines(ax1)

    # 右：分季度产能利用率（成品口径）分组柱
    years_c = [2019, 2020, 2021]
    qs = [1, 2, 3, 4]
    w = 0.2
    for qi, qv in enumerate(qs):
        vals = [float(cap[(cap.fiscal_year == y) & (cap.quarter == qv)]["utilization_finished_pct"].iloc[0]) for y in years_c]
        xs = np.arange(len(years_c)) + (qi - 1.5) * w
        bars = ax2.bar(xs, vals, width=w * 0.92, color=[C_ACC, C_MAIN, C_GOLD, "#8A7CA5"][qi], label=f"Q{qv}")
        for b, v in zip(bars, vals):
            ax2.text(b.get_x() + b.get_width() / 2, v + 3, f"{v:.0f}", ha="center", fontsize=8, fontweight="bold")
    ax2.axhline(100, color="#333", ls="--", lw=0.9)
    ax2.text(2.38, 104, "100% 设计产能线", fontsize=8, color="#333", ha="right")
    ax2.set_xticks(range(len(years_c)))
    ax2.set_xticklabels(["2019年", "2020年", "2021年"])
    ax2.set_ylim(0, 255)
    ax2.set_ylabel("成品产能利用率（%）")
    ax2.set_title("招股书产能利用率：Q2 超负荷 190%–225%，Q3 不足 13%", loc="left")
    ax2.legend(loc="upper right", ncol=4, fontsize=8.5)
    clean_spines(ax2)
    footnote(fig, "注：年报'生产量'正文口径为自产产量；自产口径产销率(2025为117%)不能与含委外口径产销率(97.7%)混用，前者不含委外供给故不等于终端供需缺口。")
    fig.tight_layout()
    save_fig(fig, "fig12_supply_chain_capacity_seasonality")
    plt.close(fig)


# 13 电商收入、平台费率与毛利率剪刀差
def fig13(plat):
    fig, ax1 = plt.subplots(figsize=(12, 5.2))
    x = np.arange(len(plat))
    ax1.bar(x, plat["ecom_revenue_wan"] / 10000.0, color="#F3C6A0", width=0.52, label="电子商务渠道收入（亿元，左轴）")
    ax1.set_xticks(x)
    ax1.set_xticklabels(plat["fiscal_year"].astype(str))
    ax1.set_ylim(0, 12)
    ax1.set_ylabel("电子商务渠道收入（亿元）")
    clean_spines(ax1)

    ax2 = ax1.twinx()
    ax2.plot(x, plat["platform_fee_ratio_pct"], marker="o", lw=2.2, color=C_MAIN, label="第三方平台费率（平台费/电商收入，%，右轴）")
    gm_sub = plat.dropna(subset=["ecom_gm_pct"])
    gx = [i for i, v in enumerate(plat["ecom_gm_pct"]) if not pd.isna(v)]
    ax2.plot(gx, gm_sub["ecom_gm_pct"], marker="s", lw=2.2, color=C_ACC, label="电商毛利率（%，重述后口径，右轴）")
    for xi, v in zip(x, plat["platform_fee_ratio_pct"]):
        ax2.text(xi, v + 1.1, f"{v:.2f}%", ha="center", fontsize=8.5, fontweight="bold", color=C_MAIN)
    for xi, v in zip(gx, gm_sub["ecom_gm_pct"]):
        ax2.text(xi, v - 3.2, f"{v:.1f}%", ha="center", fontsize=8.5, fontweight="bold", color=C_ACC)
    ax2.set_ylim(0, 48)
    ax2.set_ylabel("费率 / 毛利率（%）")
    ax2.spines["top"].set_visible(False)
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=9)
    ax1.set_title("线上渠道七年费用效率：平台费率从 13.76% 降至 9%–11% 区间，2025 小幅反弹至 10.58%", pad=12)
    footnote(fig, "注：第三方平台费与电商收入不受运输费重分类影响故七年可比；平台费率=第三方平台费/电子商务渠道收入，分子含平台推广与佣金等为近似代理指标；毛利率从2021重述起展示。")
    fig.tight_layout()
    save_fig(fig, "fig13_platform_fee_and_ecom_margin")
    plt.close(fig)


# 14 Point-in-Time 回测预测与误差对比
def fig14(pred, met):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.3), gridspec_kw={"width_ratios": [1.55, 1]})
    qks = sorted(pred["quarter_key"].unique())
    x = np.arange(len(qks))
    act = [pred[pred.quarter_key == q]["actual_wan"].iloc[0] / 10000.0 for q in qks]
    ax1.plot(x, act, color="#111827", lw=2.8, marker="o", ms=6, label="实际单季主营收入")
    for mname, col, mk in [
        ("季节朴素SNaive(y_t-4)", C_NEU, "s"),
        ("RidgeCV节日日历错位(对数同比)", C_MAIN, "^"),
        ("RidgeCV日历+滞后动量(对数同比)", C_ACC, "d"),
    ]:
        ys = [pred[(pred.quarter_key == q) & (pred.model == mname)]["predicted_wan"].iloc[0] / 10000.0 for q in qks]
        ax1.plot(x, ys, lw=1.6, ls="--" if mname.startswith("季节") else "-", marker=mk, ms=4, color=col, label=mname, alpha=0.9)
    ax1.set_xticks(x)
    ax1.set_xticklabels(qks, rotation=40, ha="right", fontsize=8.2)
    ax1.set_ylabel("单季主营收入（亿元）")
    ax1.set_title("样本外回测：实际 vs 预测（2023Q3–2026Q3）", loc="left")
    ax1.set_ylim(0, 21.5)
    ax1.legend(loc="upper center", fontsize=7.8, ncol=2)
    clean_spines(ax1)

    m_order = met.sort_values("MAPE_pct", ascending=True)
    yy = np.arange(len(m_order))
    ax2.barh(yy + 0.17, m_order["MAPE_pct"], height=0.32, color=C_MAIN, alpha=0.9, label="全期13季 MAPE")
    ax2.barh(yy - 0.17, m_order["Q3_MAPE_pct"], height=0.32, color=C_ACC, alpha=0.9, label="其中 Q3 单季 MAPE")
    for yi, (m, q3) in enumerate(zip(m_order["MAPE_pct"], m_order["Q3_MAPE_pct"])):
        ax2.text(m + 0.3, yi + 0.17, f"{m:.1f}%", va="center", fontsize=8.2, color=C_MAIN, fontweight="bold")
        ax2.text(q3 + 0.3, yi - 0.17, f"{q3:.1f}%", va="center", fontsize=8.2, color=C_ACC, fontweight="bold")
    ax2.set_yticks(yy)
    ax2.set_yticklabels([m.replace("(对数同比)", "") for m in m_order["model"]], fontsize=8.5)
    ax2.invert_yaxis()
    ax2.set_xlim(0, 27)
    ax2.set_xlabel("平均绝对百分比误差 MAPE（%，越低越好）")
    ax2.set_title("模型误差对比：节日错位特征专治 Q3 跨季摆动", loc="left")
    ax2.legend(loc="upper right", fontsize=8.5)
    clean_spines(ax2)
    footnote(fig, "注：Point-in-Time 口径，每折仅用 disclosure_date <= 预测季末 的已披露公告重建训练集，滞后特征只用当时可知单季，alpha 在训练折内部 CV 选取，无未来信息泄漏。")
    fig.tight_layout()
    save_fig(fig, "fig14_point_in_time_backtest")
    plt.close(fig)


# 15 利润季节性与粽子成本构成
def fig15(qf, cs):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={"width_ratios": [1.5, 1]})
    x = np.arange(len(qf))
    np_y = qf["net_profit_parent_wan"] / 10000.0
    cols = [C_MAIN if v >= 0 else "#94A3B8" for v in np_y]
    ax1.bar(x, np_y, color=cols, width=0.7)
    ax1.axhline(0, color="#333", lw=0.9)
    ax1.set_xticks(x)
    ax1.set_xticklabels([k if k.endswith("Q2") else k[2:] for k in qf["quarter_key"]], rotation=45, ha="right", fontsize=8)
    ax1.set_ylabel("单季归母净利润（亿元）")
    for i, v in enumerate(np_y):
        if v > 1:
            ax1.text(i, v + 0.08, f"{v:.2f}", ha="center", fontsize=8.2, fontweight="bold", color=C_MAIN)
    ax1.set_ylim(-1.3, 3.9)
    ax1.set_title("利润季节极端集中：仅 Q2 大额盈利，其余三季全部亏损", loc="left")
    clean_spines(ax1)

    z = cs[cs["entity"] == "粽子系列"]
    items_c = ["直接材料", "直接人工", "制造费用", "合同履约成本"]
    years_c = sorted(z["fiscal_year"].unique())
    mat = np.zeros((len(years_c), len(items_c)))
    for yi, yv in enumerate(years_c):
        sub = z[z.fiscal_year == yv].set_index("cost_item")["amount_curr_wan"]
        vals = np.array([float(sub.get(it, 0.0)) for it in items_c])
        mat[yi] = vals / vals.sum() * 100.0
    cols_c = [C_ACC, C_GOLD, "#8A7CA5", C_MAIN]
    bottom = np.zeros(len(years_c))
    xx = np.arange(len(years_c))
    for ci, it in enumerate(items_c):
        ax2.bar(xx, mat[:, ci], bottom=bottom, color=cols_c[ci], width=0.55, label=it)
        for xi, v in enumerate(mat[:, ci]):
            if v > 4.5:
                ax2.text(xi, bottom[xi] + v / 2, f"{v:.1f}%", ha="center", va="center", fontsize=8.5, color="white", fontweight="bold")
        bottom += mat[:, ci]
    ax2.set_xticks(xx)
    ax2.set_xticklabels(years_c)
    ax2.set_ylim(0, 103)
    ax2.set_ylabel("粽子单品内部成本构成（%）")
    ax2.set_title("粽子成本内部结构（按金额归一化）", loc="left")
    ax2.legend(loc="upper center", bbox_to_anchor=(0.5, -0.11), ncol=2, fontsize=8.5)
    clean_spines(ax2)
    footnote(fig, "注：年报披露成本表中的'占总成本比例'列分母为公司合并总成本而非粽子单品成本（粽子各项相加约69%），此处严格按粽子各项成本金额归一化至100%。")
    fig.tight_layout()
    save_fig(fig, "fig15_profit_seasonality_cost_mix")
    plt.close(fig)


def ytd_lookup(df: pd.DataFrame, y: int, cq: int, dim: str, item: str) -> float:
    s = df[(df.fiscal_year == y) & (df.cum_quarter == cq) & (df.dimension == dim) & (df.item_std == item)]
    return float(s.iloc[0]["revenue_ytd_wan"]) if len(s) else 0.0


def main() -> None:
    main31 = pd.read_csv(AN_DIR / "main_revenue_31q.csv")
    hol_imp = pd.read_csv(AN_DIR / "external_holiday_impact_summary.csv")
    ipo_ch = pd.read_csv(PROCESSED_DIR / "ipo_channel_revenue_unrestated.csv")
    seg_fin = pd.read_csv(PROCESSED_DIR / "annual_segment_finance.csv")
    ch_ytd = pd.read_csv(PROCESSED_DIR / "operating_revenue_ytd_standardized.csv")
    opq = pd.read_csv(PROCESSED_DIR / "operating_revenue_quarterly.csv")
    sb = pd.read_csv(AN_DIR / "small_base_trap_examples.csv")
    iv = pd.read_csv(PROCESSED_DIR / "dealer_flow_intervals.csv")
    dp = pd.read_csv(AN_DIR / "single_dealer_productivity.csv")
    bs_iv = pd.read_csv(MET_DIR / "04_inventory_prepayment_leading.csv")
    q1q2 = pd.read_csv(MET_DIR / "04b_q1_prepayment_vs_q2_revenue.csv")
    b05 = pd.read_csv(MET_DIR / "05_unit_cost_restatement_bridge.csv")
    restate = pd.read_csv(PROCESSED_DIR / "accounting_policy_restatement.csv")
    ue = pd.read_csv(PROCESSED_DIR / "product_unit_economics_comparable.csv")
    supply = pd.read_csv(PROCESSED_DIR / "product_supply_annual.csv")
    cap = pd.read_csv(PROCESSED_DIR / "ipo_capacity_utilization_quarterly.csv")
    plat = pd.read_csv(PROCESSED_DIR / "platform_fee_ecommerce_annual.csv")
    pred = pd.read_csv(AN_DIR / "backtest_predictions.csv")
    met = pd.read_csv(AN_DIR / "backtest_metrics.csv")
    qf = pd.read_csv(PROCESSED_DIR / "quarterly_financials.csv")
    cs = pd.read_csv(PROCESSED_DIR / "annual_cost_structure.csv")

    for fn, args in [
        (fig01, (main31,)),
        (fig02, (hol_imp, main31)),
        (fig03, (ipo_ch, seg_fin, ch_ytd)),
        (fig04, (opq,)),
        (fig05, (sb,)),
        (fig06, (opq,)),
        (fig07, (iv,)),
        (fig08, (dp,)),
        (fig09, (bs_iv, q1q2)),
        (fig10, (b05, restate)),
        (fig11, (ue,)),
        (fig12, (supply, cap)),
        (fig13, (plat,)),
        (fig14, (pred, met)),
        (fig15, (qf, cs)),
    ]:
        fn(*args)
        print(f"[chart] {fn.__name__} generated")


if __name__ == "__main__":
    main()
