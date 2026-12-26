"""从巨潮资讯（CNINFO）自动拉取五芳斋公告元数据并下载 PDF。

实测要点（写进代码注释，便于复现排错）：
1. CNINFO `hisAnnouncement/query` 的 `pageSize` 应设为 <= 30（设 50 会出现跨页重复记录）；
2. 不要依赖 `searchkey="主要经营数据"`：部分沪市自愿公告标题省略“主要”或带“关于”，
   实测仅返回 13/17 期。正确做法为拉全量列表后本地正则过滤并按 announcementId 去重；
3. `static.cninfo.com.cn` PDF 直链可直接下载（无 JS 验证页），下载后校验 `%PDF` 魔数并原子写入；
4. 公告时间戳换算固定使用 UTC+8，避免 UTC 服务器上披露日期偏移一天。

用法：
    python -m src.download_cninfo
    python -m src.download_cninfo --start-date 2022-08-01 --end-date 2026-12-26
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import pathlib
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

if __package__ in (None, ""):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from src.config import DATA_DIR, RAW_DIR
else:
    from .config import DATA_DIR, RAW_DIR

TZ_CN = timezone(timedelta(hours=8))
CNINFO_HOME = "http://www.cninfo.com.cn/"
CNINFO_SEARCH = "http://www.cninfo.com.cn/new/information/topSearch/query"
CNINFO_QUERY = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
CNINFO_STATIC = "https://static.cninfo.com.cn/"


def classify_announcement(title: str) -> tuple[str, str] | None:
    """返回 (category, period_label)；非目标公告返回 None。"""
    clean = re.sub(r"\s+", "", title)
    short = clean.replace("浙江五芳斋实业股份有限公司", "").replace("五芳斋", "").lstrip(":：")

    if "经营数据" in clean and "募集资金" not in clean:
        # 归一化累计期间标签，便于后续程序对齐，例如 2022-前三季度
        m = re.search(r"(20\d{2})年(第一季度|半年度|前三季度|第三季度|年度)", short)
        if not m:
            return None
        y, label = m.group(1), m.group(2)
        label = label.replace("第三季度", "前三季度").replace("年度", "年度")
        return "经营数据公告", f"{y}-{label}"

    if "招股说明书" in clean and "摘要" not in clean and "招股意向书" not in clean and "申报稿" not in clean:
        return "招股说明书", "IPO正式稿"

    m = re.search(r"(20\d{2})年(年度报告|半年度报告|第一季度报告|第三季度报告)$", short)
    if m and "摘要" not in short:
        y, kind = m.group(1), m.group(2)
        mapping = {
            "年度报告": ("年报", f"{y}-年度"),
            "半年度报告": ("半年报", f"{y}-半年度"),
            "第一季度报告": ("季报", f"{y}-第一季度"),
            "第三季度报告": ("季报", f"{y}-前三季度"),
        }
        return mapping[kind]
    return None


def fetch_all_announcements(session: requests.Session, org_id: str, start_date: str, end_date: str) -> list[dict]:
    seen: dict[str, dict] = {}
    page = 1
    while True:
        payload = {
            "pageNum": str(page),
            "pageSize": "30",
            "column": "sse",
            "tabName": "fulltext",
            "plate": "sh",
            "stock": f"603237,{org_id}",
            "searchkey": "",
            "secid": "",
            "category": "",
            "trade": "",
            "seDate": f"{start_date}~{end_date}",
            "sortName": "",
            "sortType": "",
            "isHLtitle": "false",
        }
        r = session.post(CNINFO_QUERY, data=payload, timeout=30)
        r.raise_for_status()
        j = r.json()
        anns = j.get("announcements") or []
        if not anns:
            break
        for a in anns:
            seen[str(a["announcementId"])] = a
        if len(seen) >= int(j.get("totalAnnouncement") or 0):
            break
        page += 1
        time.sleep(0.25)
    return [seen[k] for k in sorted(seen, key=lambda k: seen[k]["announcementTime"])]


def run(start_date: str = "2022-08-01", end_date: str | None = None, force: bool = False) -> pathlib.Path:
    if end_date is None:
        end_date = datetime.now(TZ_CN).strftime("%Y-%m-%d")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Referer": "http://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/notice",
        "X-Requested-With": "XMLHttpRequest",
    })
    session.get(CNINFO_HOME, timeout=15)

    org_resp = session.post(CNINFO_SEARCH, data={"keyWord": "603237", "maxNum": 10}, timeout=15).json()
    org_id = next((x["orgId"] for x in org_resp if x.get("code") == "603237"), org_resp[0]["orgId"])

    anns = fetch_all_announcements(session, org_id, start_date, end_date)
    manifest: list[dict] = []

    for a in anns:
        ann_id = str(a["announcementId"])
        title = a["announcementTitle"].replace("<em>", "").replace("</em>", "").strip()
        cls = classify_announcement(title)
        if cls is None:
            continue
        category, period_label = cls
        dt = datetime.fromtimestamp(a["announcementTime"] / 1000, tz=TZ_CN).strftime("%Y-%m-%d")
        url = CNINFO_STATIC + a["adjunctUrl"]
        rel_path = pathlib.Path("data") / "raw" / f"{dt}_{ann_id}.pdf"
        abs_path = pathlib.Path.cwd() / rel_path
        if not abs_path.is_absolute():
            abs_path = DATA_DIR.parent / rel_path

        need_download = force or not abs_path.exists()
        if not need_download:
            existing = abs_path.read_bytes()
            need_download = existing[:4] != b"%PDF"

        if need_download:
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    r = session.get(url, timeout=90)
                    r.raise_for_status()
                    if r.content[:4] != b"%PDF":
                        raise ValueError(f"返回内容非 PDF（前16字节：{r.content[:16]!r}）")
                    tmp = abs_path.with_suffix(".pdf.tmp")
                    tmp.write_bytes(r.content)
                    tmp.replace(abs_path)
                    last_err = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    time.sleep(1.5 * (attempt + 1))
            if last_err is not None:
                raise RuntimeError(f"下载失败：{title} ({url})") from last_err
            time.sleep(0.2)

        content = abs_path.read_bytes()
        sha = hashlib.sha256(content).hexdigest()
        manifest.append({
            "ann_id": ann_id,
            "disclosure_date": dt,
            "category": category,
            "period_label": period_label,
            "title": title,
            "source_url": url,
            "file_path": rel_path.as_posix(),
            "size_bytes": len(content),
            "sha256": sha,
        })
        print(f"[{len(manifest):02d}] {dt} | {category:6s} | {period_label:14s} | {size_mb(content):.2f} MB")

    manifest.sort(key=lambda x: (x["category"], x["period_label"], x["disclosure_date"]))
    out_csv = DATA_DIR / "manifest.csv"
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(manifest[0].keys()))
        writer.writeheader()
        writer.writerows(manifest)

    counts: dict[str, int] = {}
    for row in manifest:
        counts[row["category"]] = counts.get(row["category"], 0) + 1
    print(f"\n共获取并校验 {len(manifest)} 份 PDF：{counts}")
    print(f"清单保存至：{out_csv}")
    return out_csv


def size_mb(content: bytes) -> float:
    return len(content) / (1024 * 1024)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="下载五芳斋公开披露 PDF 并生成 data/manifest.csv")
    parser.add_argument("--start-date", default="2022-08-01")
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--force", action="store_true", help="忽略本地缓存强制重下")
    args = parser.parse_args()
    run(args.start_date, args.end_date, args.force)
