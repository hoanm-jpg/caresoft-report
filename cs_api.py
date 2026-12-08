"""Client đọc API CareSoft (chỉ GET). Đọc domain/token từ .env cùng thư mục."""
import json, os, time, urllib.request, urllib.parse, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))

def _env():
    """Ưu tiên biến môi trường (GitHub Actions), không có thì đọc file .env cùng thư mục."""
    env = {k: os.environ[k].strip() for k in ("CARESOFT_DOMAIN", "CARESOFT_API_TOKEN") if os.environ.get(k)}
    p = os.path.join(HERE, ".env")
    if len(env) < 2 and os.path.exists(p):
        for l in open(p, encoding="utf-8"):
            if "=" in l and not l.lstrip().startswith("#"):
                k, v = l.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip("\"'"))
    if not env.get("CARESOFT_DOMAIN") or not env.get("CARESOFT_API_TOKEN"):
        raise SystemExit("Thiếu CARESOFT_DOMAIN hoặc CARESOFT_API_TOKEN")
    return env

_E = _env()
BASE = f"https://api.caresoft.vn/{_E['CARESOFT_DOMAIN']}/api/v1/"

def get(path, **params):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + _E["CARESOFT_API_TOKEN"],
        "Content-Type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 4:
                time.sleep(2 * (attempt + 1)); continue
            raise
        except (urllib.error.URLError, OSError):  # gồm cả socket.timeout
            if attempt < 4:
                time.sleep(2 * (attempt + 1)); continue
            raise

def get_all(path, key, count=500, max_pages=400, **params):
    out, page = [], 1
    while page <= max_pages:
        d = get(path, page=page, count=count, **params)
        rows = d.get(key) or []
        out.extend(rows)
        if len(rows) < count or len(out) >= (d.get("numFound") or 0):
            break
        page += 1
        time.sleep(0.15)
    return out
