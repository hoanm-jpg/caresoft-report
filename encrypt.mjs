// Mã hoá dashboard.html bằng mật khẩu (AES-256-GCM, khoá dẫn xuất PBKDF2-SHA256).
// Trang đăng lên web chỉ chứa dữ liệu đã mã hoá; trình duyệt giải mã khi nhập đúng mật khẩu.
// Dùng: REPORT_PASSWORD=... node encrypt.mjs dashboard.html site/index.html
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { randomBytes, pbkdf2Sync, createCipheriv } from "node:crypto";

const [src, dst] = process.argv.slice(2);
const password = process.env.REPORT_PASSWORD || "";
if (!src || !dst) { console.error("Dùng: node encrypt.mjs <vào.html> <ra.html>"); process.exit(2); }
if (password.length < 8) { console.error("Thiếu REPORT_PASSWORD (tối thiểu 8 ký tự) — không đăng trang chưa khoá."); process.exit(1); }

const ITER = 250000;
const salt = randomBytes(16), iv = randomBytes(12);
const key = pbkdf2Sync(password, salt, ITER, 32, "sha256");
const cipher = createCipheriv("aes-256-gcm", key, iv);
const body = Buffer.concat([cipher.update(readFileSync(src)), cipher.final(), cipher.getAuthTag()]);
const b64 = (b) => b.toString("base64");

const page = `<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Báo cáo tổng đài CTV</title>
<style>
:root{--bg:#f6f7f9;--panel:#fff;--fg:#17202a;--muted:#5d6b7a;--line:#dfe4ea;--accent:#2563a8;--bad:#b3261e}
@media (prefers-color-scheme:dark){:root{--bg:#12161b;--panel:#1b2129;--fg:#e8edf2;--muted:#9aa7b5;--line:#2c3540;--accent:#6aa7e8;--bad:#f2867f}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
form{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:24px;width:min(360px,calc(100vw - 32px));display:flex;flex-direction:column;gap:12px}
h1{font-size:18px;margin:0}
input[type=password]{font:inherit;padding:9px 12px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg)}
button{font:inherit;padding:9px 12px;border:0;border-radius:8px;background:var(--accent);color:#fff;cursor:pointer}
label.r{font-size:13px;color:var(--muted);display:flex;gap:6px;align-items:center}
p{margin:0;font-size:13px;color:var(--bad);min-height:1.2em}
</style>
</head>
<body>
<form id="f">
  <h1>Báo cáo tổng đài CTV</h1>
  <label for="pw">Mật khẩu</label>
  <input id="pw" type="password" autocomplete="current-password" autofocus required>
  <label class="r"><input id="keep" type="checkbox"> Ghi nhớ trên máy này</label>
  <button>Xem báo cáo</button>
  <p id="msg" role="alert"></p>
</form>
<script>
const P = {salt: "${b64(salt)}", iv: "${b64(iv)}", iter: ${ITER}, data: "${b64(body)}"};
const bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
async function unlock(pw) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({name: "PBKDF2", salt: bytes(P.salt), iterations: P.iter, hash: "SHA-256"}, base, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
  const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: bytes(P.iv)}, key, bytes(P.data));
  return new TextDecoder().decode(plain);
}
function show(html) { document.open(); document.write(html); document.close(); }
const msg = document.getElementById("msg");
document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const pw = document.getElementById("pw").value;
  msg.textContent = "";
  try {
    const html = await unlock(pw);
    if (document.getElementById("keep").checked) { try { localStorage.setItem("report_pw", pw); } catch {} }
    show(html);
  } catch { msg.textContent = "Mật khẩu không đúng."; }
});
(async () => {
  let saved = null;
  try { saved = localStorage.getItem("report_pw"); } catch {}
  if (!saved) return;
  try { show(await unlock(saved)); } catch { try { localStorage.removeItem("report_pw"); } catch {} }
})();
</script>
</body>
</html>
`;
mkdirSync(dirname(dst), { recursive: true });
writeFileSync(dst, page);
console.log("Đã khoá trang:", dst);
