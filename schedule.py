"""Đọc lịch trực CTV từ Google Sheet và tra: ngày + giờ + tài khoản -> CTV đang trực.

Cột sheet: A ngày | B ca | C CTV | D chat (Caresoft) | E hotline (Caresoft)
           | F ticket sale order | G đổi TTTK | H check ticket sale open
"""
import csv
import io
import re
import urllib.request
from datetime import datetime, date, time

import os


def _sheet_url():
    """Link sheet lịch trực lấy từ biến môi trường SCHEDULE_SHEET_ID (+ SCHEDULE_SHEET_GID) hoặc file .env.
    Không ghi ID sheet vào mã nguồn vì repo là công khai."""
    cfg = {k: os.environ.get(k, "").strip() for k in ("SCHEDULE_SHEET_ID", "SCHEDULE_SHEET_GID")}
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not cfg["SCHEDULE_SHEET_ID"] and os.path.exists(p):
        for l in open(p, encoding="utf-8"):
            if "=" in l and not l.lstrip().startswith("#"):
                k, v = l.split("=", 1)
                if k.strip() in cfg and not cfg[k.strip()]:
                    cfg[k.strip()] = v.strip()
    if not cfg["SCHEDULE_SHEET_ID"]:
        raise SystemExit("Thiếu SCHEDULE_SHEET_ID")
    return (f"https://docs.google.com/spreadsheets/d/{cfg['SCHEDULE_SHEET_ID']}/export?format=csv"
            f"&gid={cfg['SCHEDULE_SHEET_GID'] or '0'}")


SHIFT_RE = re.compile(r"^\s*([A-Z]+\d+)\s*:\s*(\d{1,2})[:h](\d{2})\s*-\s*(\d{1,2})[:h](\d{2})")
TIME_RE = r"(\d{1,2})\s*[:;h]\s*(\d{2})?"


def norm_account(s):
    """'Zalo 1 (Ticket Open)' -> 'zalo 1'"""
    s = re.sub(r"\(.*", "", s or "", flags=re.S)
    return re.sub(r"\s+", " ", s).strip().lower()


def _t(h, m):
    return time(int(h), int(m or 0))


def _parse_ctv(raw, start, end):
    """Tách tên CTV và ghi chú giờ: '(làm từ 9:00)', '(làm đến 10:00)', '(làm từ 9:00 - 11:00)'."""
    raw = raw.strip()
    m = re.match(r"^([^\s(]+)\s*(.*)$", raw, re.S)
    name, note = m.group(1), m.group(2).strip()
    low = note.lower()
    if "làm" in low or low.startswith("(tới"):
        rng = re.search(r"từ\s*" + TIME_RE + r"\s*-\s*" + TIME_RE, low)
        frm = re.search(r"từ\s*" + TIME_RE, low)
        to = re.search(r"(?:đến|tới)\s*" + TIME_RE, low)
        if rng:
            start, end = _t(rng.group(1), rng.group(2)), _t(rng.group(3), rng.group(4))
        elif frm:
            start = _t(frm.group(1), frm.group(2))
        elif to:
            end = _t(to.group(1), to.group(2))
    return name.lower(), note, start, end


def load(url=None):
    """Trả về list ca trực: {date, shift, start, end, ctv, note, chat, hotline, ticket, extra[]}."""
    with urllib.request.urlopen(url or _sheet_url(), timeout=60) as r:
        text = r.read().decode("utf-8")
    out, cur_date, cur_shift = [], None, None
    for row in csv.reader(io.StringIO(text)):
        row = (row + [""] * 10)[:10]
        if row[0].strip():
            try:
                cur_date = datetime.strptime(row[0].strip(), "%d/%m/%Y").date()
                cur_shift = None
            except ValueError:
                pass
        m = SHIFT_RE.match(row[1])
        if m:
            cur_shift = (m.group(1), _t(m.group(2), m.group(3)), _t(m.group(4), m.group(5)))
        if not row[2].strip() or not cur_date or not cur_shift:
            continue
        code, start, end = cur_shift
        name, note, start, end = _parse_ctv(row[2], start, end)
        out.append({
            "date": cur_date, "shift": code, "start": start, "end": end,
            "ctv": name, "note": note,
            "chat": norm_account(row[3]), "hotline": norm_account(row[4]),
            "ticket": norm_account(row[5]),
            "extra": [a for a in (norm_account(row[6]), norm_account(row[7])) if a],
        })
    return out


def build_index(slots):
    idx = {}
    for s in slots:
        idx.setdefault(s["date"], []).append(s)
    return idx


def lookup(idx, when, account, kind="chat"):
    """CTV trực tài khoản `account` tại thời điểm `when` (datetime giờ VN).

    kind: 'chat' | 'hotline' | 'ticket' — chọn cột tài khoản tương ứng.
    Trả về list slot khớp (rỗng = không có người trực). Nếu nhiều ca chồng giờ
    trên cùng tài khoản, slot bắt đầu muộn nhất đứng đầu.
    """
    acc = norm_account(account)
    t = when.time()
    hits = [s for s in idx.get(when.date(), [])
            if s[kind] == acc and s["start"] <= t < s["end"]]
    return sorted(hits, key=lambda s: s["start"], reverse=True)


if __name__ == "__main__":
    slots = load()
    idx = build_index(slots)
    today = date.today()
    print(f"{len(slots)} ca trực, từ {slots[0]['date']} đến {slots[-1]['date']}")
    for s in idx.get(today, []):
        print(f"{s['shift']:4} {s['start']:%H:%M}-{s['end']:%H:%M} {s['ctv']:10} "
              f"chat={s['chat']:10} hotline={s['hotline']:10} {s['note']}")
    # trùng giờ trên cùng tài khoản
    over = 0
    for d, ss in idx.items():
        for i, a in enumerate(ss):
            for b in ss[i + 1:]:
                if a["chat"] and a["chat"] == b["chat"] and a["start"] < b["end"] and b["start"] < a["end"]:
                    over += 1
                    if d >= date(2026, 11, 1):
                        print("TRÙNG", d, a["chat"], a["shift"], a["ctv"], b["shift"], b["ctv"])
    print("số cặp ca trùng giờ cùng tài khoản:", over)
