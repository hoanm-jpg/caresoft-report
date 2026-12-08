"""Kéo ticket / chat / cuộc gọi từ CareSoft, map tài khoản + giờ -> CTV theo lịch trực,
xuất 3 file tổng hợp trong out/ cho dashboard.

Chạy:  python3 build.py            (làm mới 7 ngày gần nhất, giữ cache các ngày cũ)
       python3 build.py --days 40  (cửa sổ báo cáo 40 ngày)
       python3 build.py --refresh 40  (kéo lại toàn bộ 40 ngày)
"""
import argparse
import collections
import json
import os
import re
import sys
import time
from datetime import datetime, date, timedelta

import cs_api
import schedule

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
OUT = os.path.join(HERE, "out")
FIELD_NGUOI_XU_LI = 5850  # custom field "Người tiếp nhận/xử lí"
DONE = {"closed", "solved"}
NO_DUTY = "Không có người trực"
OTHER = "TK ngoài lịch CTV"
UNASSIGNED = "Chưa gán tài khoản"


def acc_key(s):
    """'Hotline 10' / 'hotline05' / 'Zalo_4' -> 'hotline10' / 'hotline5' / 'zalo4'"""
    s = re.sub(r"[^a-z0-9]", "", (s or "").lower())
    m = re.match(r"^([a-z]+)0*(\d+)$", s)
    return m.group(1) + m.group(2) if m else s


def acc_label(k):
    m = re.match(r"^([a-z]+)(\d+)$", k)
    return f"{m.group(1).capitalize()} {m.group(2)}" if m else (k or "(không có TK)")


def fetch_day(d, agents):
    lo, hi = f"{d}T00:00:00Z", f"{d}T23:59:59Z"
    tk = cs_api.get_all("tickets", "tickets", created_since=lo, created_to=hi)
    seen, tickets = set(), []
    for t in tk:
        if t["ticket_id"] in seen:
            continue
        seen.add(t["ticket_id"])
        name = ""
        for f in t.get("custom_fields") or []:
            if f["id"] == FIELD_NGUOI_XU_LI:
                name = (f.get("value") or "").strip().lower()
        tickets.append({"t": t["created_at"][:19], "acc": (t.get("assignee") or {}).get("username") or "",
                        "src": t.get("ticket_source") or "", "st": t.get("ticket_status") or "", "by": name,
                        "u": (t.get("updated_at") or "")[:19]})
    chats = [{"t": c["start_time"].replace(" ", "T"), "acc": c.get("agent_name") or "",
              "miss": c.get("chat_status") != "LBL_CHAT_STATUS_MEET"}
             for c in cs_api.get_all("chats", "chats", start_time_since=lo, start_time_to=hi)]
    calls = []
    for c in cs_api.get_all("calls", "calls", start_time_since=lo, start_time_to=hi):
        if c.get("call_type") != 0:  # 0 = gọi vào, 1 = gọi ra
            continue
        aid = c.get("last_agent_id") or (c.get("agent_id") or "").split(",")[0]
        calls.append({"t": c["start_time"].replace(" ", "T"), "acc": agents.get(str(aid), ""),
                      "miss": c.get("call_status") != "meetAgent"})
    return {"tickets": tickets, "chats": chats, "calls": calls}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=62, help="số ngày trong báo cáo")
    ap.add_argument("--refresh", type=int, default=7, help="số ngày gần nhất kéo lại từ API")
    ap.add_argument("--budget", type=float, default=0, help="số phút tối đa dành cho việc kéo API (0 = không giới hạn)")
    a = ap.parse_args()
    os.makedirs(RAW, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)

    today = date.today()
    days = [today - timedelta(days=i) for i in range(a.days - 1, -1, -1)]
    agents = {str(x["agent_id"]): x["username"] for x in cs_api.get("agents")["agents"]}

    # Kéo ngày mới nhất trước; hết quỹ thời gian thì dừng, lần chạy sau kéo tiếp các ngày cũ hơn.
    t0 = time.time()
    for d in reversed(days):
        p = os.path.join(RAW, f"{d}.json")
        if (today - d).days < a.refresh or not os.path.exists(p):
            if a.refresh == 0 and not os.path.exists(p):
                raise SystemExit(f"thiếu cache ngày {d}")
            if a.budget and time.time() - t0 > a.budget * 60:
                print("hết quỹ thời gian, các ngày còn lại để lần chạy sau", flush=True)
                break
            data = fetch_day(d, agents)
            json.dump(data, open(p, "w"), ensure_ascii=False)
            if not os.environ.get("CI"):  # log trên GitHub là công khai: không in số liệu
                print(f"{d}: {len(data['tickets'])} ticket, {len(data['chats'])} chat, {len(data['calls'])} gọi vào", flush=True)
            else:
                print(f"{d}: xong", flush=True)
    # Báo cáo dùng dãy ngày liên tục tính từ hôm nay trở về trước mà đã có dữ liệu.
    have = []
    for d in reversed(days):
        if not os.path.exists(os.path.join(RAW, f"{d}.json")):
            break
        have.append(d)
    if not have:
        raise SystemExit("chưa kéo được ngày nào")
    days = have[::-1]
    print(f"báo cáo gồm {len(days)} ngày", flush=True)
    raw = {d: json.load(open(os.path.join(RAW, f"{d}.json"))) for d in days}

    slots = schedule.load()
    idx = schedule.build_index(slots)
    ctv_accounts = set()
    for s in slots:
        if s["date"] >= days[0]:
            ctv_accounts |= {acc_key(s[k]) for k in ("chat", "hotline", "ticket") if s[k]}
    ctv_names = sorted({s["ctv"] for s in slots if s["date"] >= days[0]})

    def place(ev, kind):
        """-> (tài khoản, nhóm, ca, CTV)"""
        k = acc_key(ev["acc"])
        when = datetime.fromisoformat(ev["t"])
        if not k:
            return "(không có TK)", UNASSIGNED, "", ""
        if k not in ctv_accounts:
            return acc_label(k), OTHER, "", ""
        hits = [s for s in idx.get(when.date(), [])
                if acc_key(s[kind]) == k and s["start"] <= when.time() < s["end"]]
        if not hits:
            return acc_label(k), "TK CTV", NO_DUTY, ""
        s = max(hits, key=lambda s: s["start"])
        return acc_label(k), "TK CTV", s["shift"], s["ctv"]

    tk = collections.Counter(); tk_done = collections.Counter(); tk_named = collections.Counter(); tk_filled = collections.Counter()
    ch = collections.Counter(); ch_miss = collections.Counter()
    cl = collections.Counter(); cl_miss = collections.Counter()
    for d in days:
        ds = d.isoformat()
        for t in raw[d]["tickets"]:
            kind = "chat" if t["src"] == "Chat" else "hotline" if t["src"].startswith("Voice") else "ticket"
            acc, grp, shift, ctv = place(t, kind)
            key = (ds, acc, grp, shift, ctv, t["src"], t["st"])
            tk[key] += 1
            tk_done[key] += t["st"] in DONE
            tk_named[key] += bool(ctv) and ctv in re.split(r"[^a-z0-9]+", t["by"])
            tk_filled[key] += bool(t["by"])  # trường "Người tiếp nhận/xử lí" có ghi tên (bất kỳ ai)
        for c in raw[d]["chats"]:
            key = (ds,) + place(c, "chat")
            ch[key] += 1; ch_miss[key] += c["miss"]
        for c in raw[d]["calls"]:
            key = (ds,) + place(c, "hotline")
            cl[key] += 1; cl_miss[key] += c["miss"]

    now = datetime.now().astimezone().isoformat(timespec="seconds")
    meta = [{"label": "Nguồn", "value": "API CareSoft (tickets, chats, calls) + Google Sheet lịch trực CTV"},
            {"label": "Khoảng ngày", "value": f"{days[0]} → {days[-1]}"},
            {"label": "Cập nhật lúc", "value": now},
            {"label": "Cách map", "value": "tài khoản tiếp nhận + giờ phát sinh → CTV trực theo lịch; ca trùng giờ tính cho người vào ca sau"},
            {"label": "build.py", "value": open(os.path.join(HERE, "build.py"), encoding="utf-8").read(),
             "type": "code", "lang": "python"}]

    web = {}

    def dump(name, rows):
        json.dump({"rows": rows, "meta": meta}, open(os.path.join(OUT, name), "w"), ensure_ascii=False)
        web[name.split(".")[0]] = rows
        print(name, "xong")

    dump("tickets.json", [dict(zip(("date", "account", "group", "shift", "ctv", "source", "status"), k),
                               n=v, done=tk_done[k], named=tk_named[k], filled=tk_filled[k]) for k, v in sorted(tk.items())])
    dump("chats.json", [dict(zip(("date", "account", "group", "shift", "ctv"), k), n=v, missed=ch_miss[k])
                        for k, v in sorted(ch.items())])
    dump("calls.json", [dict(zip(("date", "account", "group", "shift", "ctv"), k), n=v, missed=cl_miss[k])
                        for k, v in sorted(cl.items())])
    info = {"updated": now, "from": str(days[0]), "to": str(days[-1]), "ctv": ctv_names,
            "accounts": sorted(acc_label(k) for k in ctv_accounts)}
    json.dump(info, open(os.path.join(OUT, "info.json"), "w"), ensure_ascii=False)

    # File web độc lập: nhúng dữ liệu vào mẫu, mở bằng trình duyệt nào cũng được.
    web["info"] = info
    tpl = open(os.path.join(HERE, "web_template.html"), encoding="utf-8").read()
    a0, a1 = tpl.index("/*DATA*/"), tpl.index("/*END*/") + len("/*END*/")
    payload = json.dumps(web, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    with open(os.path.join(HERE, "dashboard.html"), "w", encoding="utf-8") as f:
        f.write(tpl[:a0] + payload + tpl[a1:])
    print("dashboard.html đã cập nhật")


if __name__ == "__main__":
    sys.exit(main())
