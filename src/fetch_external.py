"""外部公开数据融合：农历节令日历、Open-Meteo 嘉兴气象、国家统计局流通领域旬价（尽力抓取）。

口径与合规声明：
1. 农历端午(五月初五)、中秋(八月十五)、春节(正月初一)公历日期由 `lunardate` 天文历法计算，确定性、可离线复现。
   国务院办公厅放假通知参考链接记录在元数据中（用于业务背景核对，不直接作为数值特征）。
2. 气象数据来自 Open-Meteo Historical Archive API（CC BY 4.0），坐标为五芳斋总部所在地浙江嘉兴（30.75N, 120.75E）。
   气象是外部经营环境参考变量，实时预测模型不将其作为事前未知特征使用（避免信息泄漏）。
3. 国家统计局流通领域生产资料旬价：抓取 `生猪（外三元）`（元/千克）和 `稻米（粳稻米）`（元/吨）。
   代理红线：粳稻米 ≠ 糯米；生猪（外三元）出栏价 ≠ 纯精肉/脊膘分割采购价。只做方向性宏观成本参考，不插值伪造缺失旬次。
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from lunardate import LunarDate

from src.config import DATA_DIR, EXTERNAL_DIR

TODAY = dt.date.today()
GOV_HOLIDAY_URLS = {
    2025: "https://www.gov.cn/zhengce/content/202410/content_6986382.htm",
    2026: "https://www.gov.cn/zhengce/content/202511/content_7047099.htm",
}


def build_holiday_calendar(start_year: int = 2019, end_year: int = 2026) -> pd.DataFrame:
    rows = []
    for y in range(start_year, end_year + 1):
        dw = LunarDate(y, 5, 5).toSolarDate()
        ma = LunarDate(y, 8, 15).toSolarDate()
        sf = LunarDate(y, 1, 1).toSolarDate()
        dw_d, ma_d, sf_d = dt.date(dw.year, dw.month, dw.day), dt.date(ma.year, ma.month, ma.day), dt.date(sf.year, sf.month, sf.day)
        dw_prev = LunarDate(y - 1, 5, 5).toSolarDate()
        dw_prev_d = dt.date(dw_prev.year, dw_prev.month, dw_prev.day)
        ma_prev = LunarDate(y - 1, 8, 15).toSolarDate()
        ma_prev_d = dt.date(ma_prev.year, ma_prev.month, ma_prev.day)
        sf_prev = LunarDate(y - 1, 1, 1).toSolarDate()
        sf_prev_d = dt.date(sf_prev.year, sf_prev.month, sf_prev.day)
        q2_end = dt.date(y, 6, 30)
        q3_end = dt.date(y, 9, 30)
        rows.append({
            "fiscal_year": y,
            "spring_festival_date": sf_d.isoformat(),
            "spring_festival_doy": sf_d.timetuple().tm_yday,
            "spring_festival_shift_yoy_days": sf_d.timetuple().tm_yday - sf_prev_d.timetuple().tm_yday,
            "duanwu_date": dw_d.isoformat(),
            "duanwu_doy": dw_d.timetuple().tm_yday,
            "duanwu_days_before_q2_end": (q2_end - dw_d).days,
            "duanwu_shift_yoy_days": dw_d.timetuple().tm_yday - dw_prev_d.timetuple().tm_yday,
            "midautumn_date": ma_d.isoformat(),
            "midautumn_quarter": int(np.ceil(ma_d.month / 3)),
            "midautumn_in_q3_flag": int(ma_d.month <= 9),
            "midautumn_in_q4_flag": int(ma_d.month >= 10),
            "midautumn_shift_yoy_days": ma_d.timetuple().tm_yday - ma_prev_d.timetuple().tm_yday,
            "midautumn_days_before_q3_end": (q3_end - ma_d).days if ma_d.month <= 9 else np.nan,
            "gov_holiday_notice_url": GOV_HOLIDAY_URLS.get(y, ""),
        })
    return pd.DataFrame(rows)


def build_quarterly_exog_calendar(hol: pd.DataFrame) -> pd.DataFrame:
    """构建 2019Q1–2026Q3 共31个季度的节前已知日历特征（公历日期事前已知，不构成未来信息泄漏）。"""
    rows = []
    hmap = {int(r.fiscal_year): r for _, r in hol.iterrows()}
    for y in range(2019, 2027):
        for q in range(1, 5):
            if (y, q) > (2026, 3):
                continue
            h = hmap[y]
            rows.append({
                "quarter_key": f"{y}Q{q}", "fiscal_year": y, "quarter": q,
                "q1_flag": int(q == 1), "q2_flag": int(q == 2), "q3_flag": int(q == 3), "q4_flag": int(q == 4),
                "duanwu_doy": float(h.duanwu_doy),
                "duanwu_days_before_q2_end": float(h.duanwu_days_before_q2_end),
                "duanwu_shift_yoy_days": float(h.duanwu_shift_yoy_days),
                "duanwu_late_yoy_flag": int(h.duanwu_shift_yoy_days > 10),
                "midautumn_in_q3_flag": float(h.midautumn_in_q3_flag),
                "midautumn_in_q4_flag": float(h.midautumn_in_q4_flag),
                "midautumn_days_before_q3_end": float(h.midautumn_days_before_q3_end) if not pd.isna(h.midautumn_days_before_q3_end) else np.nan,
                "spring_festival_shift_yoy_days": float(h.spring_festival_shift_yoy_days),
                # 仅作用于对应业务季的交互特征，避免非相关季度噪声
                "q2_duanwu_days_before_q2_end": float(h.duanwu_days_before_q2_end) if q == 2 else 0.0,
                "q3_midautumn_in_q3": float(h.midautumn_in_q3_flag) if q == 3 else 0.0,
                "q4_midautumn_in_q4": float(h.midautumn_in_q4_flag) if q == 4 else 0.0,
            })
    return pd.DataFrame(rows)


def fetch_weather_jiaxing(start_date: str = "2019-01-01") -> tuple[pd.DataFrame, dict]:
    end_target = min(TODAY - dt.timedelta(days=5), dt.date(2026, 12, 20))
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": 30.75, "longitude": 120.75,
        "start_date": start_date, "end_date": end_target.isoformat(),
        "daily": "temperature_2m_mean,precipitation_sum",
        "timezone": "Asia/Shanghai",
    }
    r = None
    last_exc = None
    for attempt in range(4):
        try:
            r = requests.get(url, params=params, timeout=45)
            r.raise_for_status()
            last_exc = None
            break
        except requests.RequestException as exc:  # noqa: PERF203
            last_exc = exc
            time.sleep(2 + attempt * 3)
    if last_exc is not None or r is None:
        raise RuntimeError(f"Open-Meteo 重试4次仍失败: {last_exc}")
    js = r.json()
    daily = js["daily"]
    df = pd.DataFrame({
        "date": pd.to_datetime(daily["time"]),
        "temp_mean_c": daily["temperature_2m_mean"],
        "precip_mm": daily["precipitation_sum"],
    })
    meta = {
        "source": "Open-Meteo Historical Weather API",
        "source_url": r.url,
        "license": "CC BY 4.0 (Weather data by Open-Meteo.com)",
        "location": "浙江省嘉兴市（五芳斋总部所在地）30.75N, 120.75E",
        "start_date": start_date, "end_date": end_target.isoformat(),
        "rows": len(df), "fetched_at_utc8": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    return df, meta


def aggregate_weather(daily: pd.DataFrame, hol: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    d = daily.copy()
    d["fiscal_year"] = d["date"].dt.year
    d["quarter"] = d["date"].dt.quarter
    d["rainy_day_flag"] = (d["precip_mm"] > 0.1).astype(int)
    qg = d.groupby(["fiscal_year", "quarter"], as_index=False).agg(
        temp_mean_c=("temp_mean_c", "mean"),
        precip_total_mm=("precip_mm", "sum"),
        rainy_days=("rainy_day_flag", "sum"),
        days_count=("date", "count"),
    )
    qg["quarter_key"] = qg["fiscal_year"].astype(str) + "Q" + qg["quarter"].astype(str)
    # 用真实季度日历天数精确计算完整性标记
    import calendar
    def qdays(y, q):
        return sum(calendar.monthrange(y, m)[1] for m in range((q - 1) * 3 + 1, q * 3 + 1))
    qg["days_expected"] = [qdays(int(y), int(q)) for y, q in zip(qg["fiscal_year"], qg["quarter"])]
    qg["coverage_complete_flag"] = qg["days_count"] == qg["days_expected"]
    qg = qg.drop(columns=["days_expected"])

    win_rows = []
    for _, h in hol.iterrows():
        y = int(h.fiscal_year)
        dw = dt.date.fromisoformat(h.duanwu_date)
        sub60 = d[(d["date"].dt.date >= dw - dt.timedelta(days=60)) & (d["date"].dt.date <= dw)]
        sub30 = d[(d["date"].dt.date >= dw - dt.timedelta(days=30)) & (d["date"].dt.date <= dw)]
        win_rows.append({
            "fiscal_year": y, "duanwu_date": h.duanwu_date,
            "pre60d_temp_mean_c": round(float(sub60["temp_mean_c"].mean()), 2) if len(sub60) else np.nan,
            "pre60d_precip_mm": round(float(sub60["precip_mm"].sum()), 1) if len(sub60) else np.nan,
            "pre30d_temp_mean_c": round(float(sub30["temp_mean_c"].mean()), 2) if len(sub30) else np.nan,
            "pre30d_precip_mm": round(float(sub30["precip_mm"].sum()), 1) if len(sub30) else np.nan,
            "pre60d_days_observed": int(len(sub60)),
        })
    return qg.drop(columns=["days_count"]), pd.DataFrame(win_rows)


def fetch_nbs_price_10day(max_pages: int = 35, time_budget_sec: float = 50.0) -> tuple[pd.DataFrame, dict]:
    """尽力抓取国家统计局流通领域重要生产资料市场价格旬报（网页表格解析）。"""
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (compatible; AcademicPortfolioResearch/1.0)"})
    t0 = time.time()
    article_urls: dict[str, str] = {}
    seed_urls = [
        "https://www.stats.gov.cn/sj/zxfb/",
        "https://www.stats.gov.cn/sj/zxfb/202610/t20261023_1965679.html",
        "https://www.stats.gov.cn/sj/zxfb/202610/t20261008_1965465.html",
    ]
    # 1) 从 zxfb 列表页抓取标题含“流通领域”的文章链接
    try:
        r = session.get("https://www.stats.gov.cn/sj/zxfb/", timeout=12)
        r.encoding = r.apparent_encoding or "utf-8"
        for href, txt in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r.text, flags=re.S):
            clean_txt = re.sub(r"<[^>]+>", "", txt).strip()
            if "流通领域" in clean_txt and "旬" in clean_txt:
                if href.startswith("/"):
                    full = "https://www.stats.gov.cn" + href
                elif not href.startswith("http"):
                    full = "https://www.stats.gov.cn/sj/zxfb/" + href
                else:
                    full = href
                article_urls[full] = clean_txt
    except Exception as exc:  # noqa: BLE001
        pass

    records = []
    fetched_articles = 0
    errors = []
    all_urls = list(seed_urls) + [u for u in article_urls.keys() if u not in seed_urls]
    seen_art = set()
    for u in all_urls[: max_pages * 2]:
        if len(records) > 0 and fetched_articles >= max_pages:
            break
        if time.time() - t0 > time_budget_sec:
            break
        if u in seen_art:
            continue
        seen_art.add(u)
        try:
            r = session.get(u, timeout=12)
            if r.status_code != 200 or b"<html" not in r.content[:3000].lower() and b"<table" not in r.content[:20000].lower():
                continue
            r.encoding = r.apparent_encoding or "utf-8"
            title_m = re.search(r"(\d{4})年(\d{1,2})月(上|中|下)旬流通领域", re.sub(r"\s+", "", r.text))
            if not title_m:
                continue
            yy, mm, xun = int(title_m.group(1)), int(title_m.group(2)), title_m.group(3)
            start_day = {"上": 1, "中": 11, "下": 21}[xun]
            import calendar
            end_day = {"上": 10, "中": 20, "下": calendar.monthrange(yy, mm)[1]}[xun]
            from io import StringIO
            tables = pd.read_html(StringIO(r.text))
            matched_table = None
            for tb in tables:
                flat = tb.astype(str).apply(lambda col: col.str.contains("生猪|稻米", na=False)).any().any() or tb.astype(str).apply(
                    lambda s: s.str.contains("生猪", na=False).any()
                ).any()
                txt_all = " ".join(tb.astype(str).to_numpy().ravel())
                if "生猪" in txt_all and ("外三元" in txt_all):
                    matched_table = tb
                    break
            if matched_table is None:
                continue
            fetched_articles += 1
            for _, row in matched_table.iterrows():
                vals = [str(v).strip() for v in row.tolist() if str(v) != "nan"]
                if not vals:
                    continue
                name = re.sub(r"\s+", "", vals[0])
                unit = vals[1] if len(vals) > 1 else ""
                num_candidates = [v for v in vals[1:] if re.match(r"^[\d,]+(\.\d+)?$", v.replace("—", "").replace("―", ""))]
                if not num_candidates:
                    continue
                price = float(num_candidates[0].replace(",", ""))
                item_key = None
                if "生猪" in name and "外三元" in name:
                    item_key, cat, scale_kg = "生猪（外三元）", "畜产品/猪肉成本代理", 1.0
                    unit_canon = "元/千克"
                elif "粳稻米" in name or (name == "稻米" and "稻米" in name):
                    item_key, cat, scale_kg = "稻米（粳稻米）", "粮食/糯米风险参照（非糯米）", 0.001
                    unit_canon = "元/吨"
                else:
                    continue
                price_yuan_per_kg = price * scale_kg
                records.append({
                    "period_start": dt.date(yy, mm, start_day).isoformat(),
                    "period_end": dt.date(yy, mm, end_day).isoformat(),
                    "year": yy, "month": mm, "xun": xun,
                    "item": item_key, "category": cat,
                    "price_native": price, "unit_native": unit_canon,
                    "price_yuan_per_kg": round(price_yuan_per_kg, 4),
                    "source_url": u,
                })
            time.sleep(0.2)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{u}: {type(exc).__name__}")

    df = pd.DataFrame(records)
    if len(df):
        df = df.sort_values(["item", "period_start"]).drop_duplicates(["item", "period_start"], keep="first").reset_index(drop=True)
    meta = {
        "source": "国家统计局《流通领域重要生产资料市场价格变动情况》旬报（公开网页）",
        "index_url": "https://www.stats.gov.cn/sj/zxfb/",
        "articles_matched": fetched_articles, "rows": int(len(df)),
        "coverage_period": f"{df['period_start'].min()} 至 {df['period_end'].max()}" if len(df) else "无（索引页仅含近期或反爬限制）",
        "limitations": "统计局索引页主要展示近期发布，历史分页索引不纳入完整抓取；粳稻米非糯米、外三元生猪非分割肉采购价；不插值伪造缺失旬次，仅作方向性代理参考。",
        "fetched_at_utc8": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    return df, meta


def main() -> None:
    EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    hol = build_holiday_calendar(2019, 2026)
    qcal = build_quarterly_exog_calendar(hol)
    hol.to_csv(EXTERNAL_DIR / "holiday_calendar.csv", index=False, encoding="utf-8-sig")
    qcal.to_csv(EXTERNAL_DIR / "quarterly_exog_calendar.csv", index=False, encoding="utf-8-sig")
    print(f"holiday_calendar: {hol.shape}, quarterly_exog_calendar: {qcal.shape}")

    meta_all = {"holiday_calendar": {
        "method": "lunardate 天文历法计算农历五月初五（端午）、八月十五（中秋）、正月初一（春节）对应公历日期",
        "duanwu_days_before_q2_end_definition": "Q2最后一日（6月30日）减去端午公历日期（天），数值越大代表端午越早、Q2内确认收入缓冲越长",
        "shift_yoy_days_definition": "今年节日公历年内日序(doy)减去年节日公历年内日序：正数代表比去年推迟，负数代表比去年提前（如2026端午+19天、2025端午-11天）",
        "gov_holiday_reference_urls": list(GOV_HOLIDAY_URLS.values()),
    }}

    daily_cache = EXTERNAL_DIR / "weather_daily_jiaxing.csv"
    w_daily, w_meta = None, None
    try:
        w_daily, w_meta = fetch_weather_jiaxing("2019-01-01")
        w_daily_out = w_daily.assign(date=w_daily["date"].dt.strftime("%Y-%m-%d"))
        w_daily_out.to_csv(daily_cache, index=False, encoding="utf-8-sig")
        w_meta["status"] = "fetched_live_and_cached"
    except Exception as exc:  # noqa: BLE001
        if daily_cache.exists() and len(pd.read_csv(daily_cache)) > 1000:
            w_daily = pd.read_csv(daily_cache)
            w_daily["date"] = pd.to_datetime(w_daily["date"])
            w_meta = {
                "source": "Open-Meteo Historical Weather API（读取上次成功缓存的原始日度CSV）",
                "source_url": "https://archive-api.open-meteo.com/v1/archive",
                "license": "CC BY 4.0 (Weather data by Open-Meteo.com)",
                "rows": int(len(w_daily)),
                "start_date": w_daily["date"].min().strftime("%Y-%m-%d"),
                "end_date": w_daily["date"].max().strftime("%Y-%m-%d"),
                "status": f"fallback_to_local_cache_due_to: {type(exc).__name__}",
            }
            print(f"Open-Meteo 实时接口异常，启用本地缓存 {len(w_daily)} 行: {exc}")
        else:
            w_meta = {"status": "failed", "error": str(exc)}
            print(f"Open-Meteo 抓取失败且无缓存（节假日历不受影响）: {exc}")
    if w_daily is not None:
        wq, ww = aggregate_weather(w_daily, hol)
        wq.to_csv(EXTERNAL_DIR / "weather_quarterly_jiaxing.csv", index=False, encoding="utf-8-sig")
        ww.to_csv(EXTERNAL_DIR / "weather_duanwu_window.csv", index=False, encoding="utf-8-sig")
        print(f"Open-Meteo daily: {len(w_daily)}, quarterly: {len(wq)}, duanwu_window: {len(ww)}")
    meta_all["open_meteo_weather"] = w_meta

    try:
        nbs, nbs_meta = fetch_nbs_price_10day()
        nbs.to_csv(EXTERNAL_DIR / "nbs_price_10day.csv", index=False, encoding="utf-8-sig")
        meta_all["nbs_price_10day"] = nbs_meta
        print(f"NBS 10-day prices: {nbs.shape}, meta={nbs_meta['coverage_period']}")
    except Exception as exc:  # noqa: BLE001
        meta_all["nbs_price_10day"] = {"status": "failed", "error": str(exc), "note": "外部旬价为可选辅助参考，核心结论不依赖该表"}
        pd.DataFrame(columns=["period_start", "period_end", "item", "price_native", "price_yuan_per_kg", "source_url"]).to_csv(
            EXTERNAL_DIR / "nbs_price_10day.csv", index=False, encoding="utf-8-sig"
        )
        print(f"NBS 旬价抓取跳过: {exc}")

    (EXTERNAL_DIR / "external_sources.json").write_text(
        json.dumps(meta_all, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
