#!/usr/bin/env python3
"""
BCHD 樣本數量更新腳本
從 HTTP 伺服器讀取所有 platemap.csv
分為 BCHD / non-BCHD 兩個工作頁，持續更新至 Excel 檔案

用法:
  python update_BCHD_count.py           # 持續更新（每 30 秒）
  python update_BCHD_count.py --once    # 執行一次後結束
"""

import csv
import io
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

try:
    from openpyxl import load_workbook, Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:
    print("[錯誤] 需要 openpyxl，請執行: pip install openpyxl")
    sys.exit(1)

# ==================== 設定 ====================
SERVER = "http://192.168.0.93:7414/zarr_RD/"
OUTPUT = r"/path/to/BCHD_v3.xlsx"  # 修改為本機路徑
MAPPING_FILE = r"D:\janice_unsupervised\AcroCyte臨床樣本收案管理記錄(依日期).xlsx"   # 修改為本機路徑
INTERVAL = 30  # 更新間隔（秒）
# ===============================================


def fetch(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def list_plates():
    html = fetch(SERVER)
    folders = []
    for m in re.finditer(r'<a\s+href="([^"]+)"', html):
        href = urllib.parse.unquote(m.group(1))
        if href.endswith("/") and href != "../" and not href.startswith("/"):
            folders.append(href.rstrip("/"))
    return folders


def get_platemap(folder):
    ef = urllib.parse.quote(folder)
    html = fetch(f"{SERVER}{ef}/")
    for m in re.finditer(r'<a\s+href="([^"]+)"', html):
        fn = urllib.parse.unquote(m.group(1))
        if fn.endswith("_platemap.csv"):
            return fetch(f"{SERVER}{ef}/{urllib.parse.quote(fn)}")
    return None


# ---------------------------------------------------------------------------
# 對照表: iso_id -> { sample_id, is_bchd }
# ---------------------------------------------------------------------------
def load_mapping():
    """
    讀取對照表 Excel，建立 iso_id -> { sample_id, is_bchd } 字典
    ISO id 在第一欄，Case number (sample_id) 在第二欄
    判斷 is_bchd: Case number 是否包含 "BCHD"
    """
    mapping = {}
    try:
        wb = load_workbook(MAPPING_FILE, read_only=True, data_only=True)
        for name in wb.sheetnames:
            ws = wb[name]
            row1 = [str(c.value).upper() if c.value else "" for c in next(ws.iter_rows(max_row=1))]
            if not any("ISO" in v for v in row1):
                continue
            # 找到有 ISO id 的 sheet
            for row in ws.iter_rows(min_row=2, values_only=True):
                iso_raw = row[0]
                case_raw = row[1] if len(row) > 1 else None
                if not iso_raw:
                    continue
                iso_id = str(iso_raw).strip()
                if iso_id in ("", "-"):
                    continue
                case_id = str(case_raw).strip() if case_raw else ""
                is_bchd = "BCHD" in case_id.upper() if case_id else False
                mapping[iso_id] = {"sample_id": case_id, "is_bchd": is_bchd}
            break  # 只取第一個匹配的 sheet
        wb.close()
    except Exception as e:
        print(f"  [警告] 對照表讀取失敗: {e}")
    return mapping


# ---------------------------------------------------------------------------
# 解析 Condition
# ---------------------------------------------------------------------------
def parse_condition(cond, mapping):
    """
    解析 Condition 字串:
      1. 先比對 mapping 中的 iso_id (Condition 是否以某個 iso_id 開頭)
      2. 若匹配，用 mapping 決定 sample_id 與 is_bchd
      3. 若未匹配，從 Condition 直接判斷
    回傳 (iso_id, sample_id, day, is_bchd, has_isoRG)
    """
    if not cond:
        return None

    parts = cond.split("-")
    if len(parts) < 2:
        return None

    # 提取天數
    m = re.match(r"[Dd](\d+)", parts[1])
    if not m:
        return None
    day = f"D{m.group(1)}"

    # 嘗試用 mapping 中所有 iso_id 做前綴比對
    # iso_id 格式: 260xxB (可能含尾部空白)
    first_part = parts[0].strip()
    matched_iso = None
    if first_part in mapping:
        matched_iso = first_part
    else:
        # 嘗試去掉尾部可能的空白/特殊字符再比對
        for iso_id in mapping:
            if first_part == iso_id.strip():
                matched_iso = iso_id
                break

    if matched_iso:
        info = mapping[matched_iso]
        sample_id = info["sample_id"]
        is_bchd = info["is_bchd"]
        iso_id_out = matched_iso
    else:
        # 無對照，直接從 Condition 判斷
        iso_id_out = ""
        sample_id = first_part
        is_bchd = "BCHD" in cond.upper()

    has_iso = "isoRG" in cond
    return iso_id_out, sample_id, day, is_bchd, has_iso


# ---------------------------------------------------------------------------
# 分析所有 plate
# ---------------------------------------------------------------------------
def analyze(mapping):
    """
    回傳:
      bchd_pivot:  { (iso_id, sample_id, day): {"no": int, "iso": int} }
      other_pivot: { (iso_id, sample_id, day): {"no": int, "iso": int} }
      sorted_days: sorted list of days
    """
    bchd_pivot = {}
    other_pivot = {}
    all_days = set()

    for folder in list_plates():
        csv_text = get_platemap(folder)
        if not csv_text:
            continue
        reader = csv.DictReader(io.StringIO(csv_text))
        for row in reader:
            cond = (row.get("Condition") or "").strip()
            parsed = parse_condition(cond, mapping)
            if not parsed:
                continue

            iso_id, sample_id, day, is_bchd, has_iso = parsed
            all_days.add(day)
            key = (iso_id, sample_id, day)

            target = bchd_pivot if is_bchd else other_pivot
            if key not in target:
                target[key] = {"no": 0, "iso": 0}
            if has_iso:
                target[key]["iso"] += 1
            else:
                target[key]["no"] += 1

    sorted_days = sorted(all_days, key=lambda d: int(d[1:]))
    return bchd_pivot, other_pivot, sorted_days


def ratio_str(no, iso):
    return f"{no}/{iso}"


# ---------------------------------------------------------------------------
# 寫入 Excel
# ---------------------------------------------------------------------------
def write_sheet(ws, pivot, sorted_days):
    """將 pivot 寫入 worksheet"""
    hdr_font = Font(bold=True, size=11)
    hdr_fill = PatternFill("solid", fgColor="D9E1F2")
    center = Alignment(horizontal="center")

    # 表頭
    headers = ["iso_id", "sample_id"] + sorted_days
    for c, h in enumerate(headers, 1):
        cell = ws.cell(1, c, h)
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = center

    # 以 (iso_id, sample_id) 為列分組，保持順序
    row_keys = []
    seen = set()
    for iso_id, sample_id, day in sorted(pivot.keys(), key=lambda x: (x[1], x[0])):
        rk = (iso_id, sample_id)
        if rk not in seen:
            seen.add(rk)
            row_keys.append(rk)

    # 逐列寫入
    r = 2
    total_by_day = {d: {"no": 0, "iso": 0} for d in sorted_days}

    for iso_id, sample_id in row_keys:
        ws.cell(r, 1, iso_id)
        ws.cell(r, 2, sample_id)

        for ci, day in enumerate(sorted_days, 3):
            key = (iso_id, sample_id, day)
            if key in pivot:
                d = pivot[key]
                cell = ws.cell(r, ci, ratio_str(d["no"], d["iso"]))
                cell.number_format = "@"
                cell.alignment = center
                total_by_day[day]["no"] += d["no"]
                total_by_day[day]["iso"] += d["iso"]
        r += 1

    # 總計列
    r += 1
    ws.cell(r, 2, "總計").font = Font(bold=True)
    for ci, day in enumerate(sorted_days, 3):
        t = total_by_day[day]
        cell = ws.cell(r, ci, ratio_str(t["no"], t["iso"]))
        cell.number_format = "@"
        cell.alignment = center
        cell.font = Font(bold=True)

    # 更新資訊
    r += 2
    ws.cell(r, 1, f"最後更新: {datetime.now():%Y-%m-%d %H:%M:%S}")
    ws.cell(r + 1, 1, f"Sample 數: {len(row_keys)}")

    # 自動欄寬
    for col in ws.columns:
        mx = max(len(str(c.value or "")) for c in col) + 4
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(mx, 40)


def write_excel(bchd_pivot, other_pivot, sorted_days):
    wb = Workbook()

    ws_bchd = wb.active
    ws_bchd.title = "BCHD"
    write_sheet(ws_bchd, bchd_pivot, sorted_days)

    ws_other = wb.create_sheet("non-BCHD")
    write_sheet(ws_other, other_pivot, sorted_days)

    Path(OUTPUT).parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUTPUT)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    once = "--once" in sys.argv
    print("BCHD 樣本統計 (雙工作頁 + 對照表)")
    print(f"伺服器:     {SERVER}")
    print(f"對照表:     {MAPPING_FILE}")
    print(f"輸出:       {OUTPUT}")
    print(f"模式:       {'單次執行' if once else f'持續更新 (每 {INTERVAL} 秒)'}")
    print("-" * 60)

    # 載入對照表
    print("讀取對照表...")
    mapping = load_mapping()
    bchd_count = sum(1 for v in mapping.values() if v["is_bchd"])
    print(f"  對照表: {len(mapping)} 筆 (其中 {bchd_count} 筆為 BCHD)")

    while True:
        try:
            print(f"[{datetime.now():%H:%M:%S}] 更新中...")
            bchd_pivot, other_pivot, sorted_days = analyze(mapping)
            bchd_samples = len({(k[0], k[1]) for k in bchd_pivot})
            other_samples = len({(k[0], k[1]) for k in other_pivot})
            print(f"  BCHD: {bchd_samples} 個 sample | non-BCHD: {other_samples} 個 sample")
            print(f"  時間點: {sorted_days}")
            write_excel(bchd_pivot, other_pivot, sorted_days)
            print(f"  已寫入 {OUTPUT}")
            if once:
                break
            print(f"  下次更新: {INTERVAL} 秒後\n")
            time.sleep(INTERVAL)
        except KeyboardInterrupt:
            print("\n已停止")
            break
        except Exception as e:
            print(f"  錯誤: {e}")
            if once:
                break
            time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
