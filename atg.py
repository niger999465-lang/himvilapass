import hashlib
import json
import os
import random
import threading
import time
from datetime import datetime
import requests
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

# ================= CẤU HÌNH HỆ THỐNG =================
CLIENT_ID = "1f8e272153474730a28cd2a870cfd710"
CLIENT_SECRET = "a60f50ebfefba4437b93bb5da071eb87"
USERNAME = "thocnguyen465@gmail.com"
PASSWORD = "Minhhuy465"
BASE_URL = "https://euapi.ttlock.com"
LOCK_ID = 19913623
TG_BOT_TOKEN = "8466009277:8466009277:AAGUHPAgeNCZ_E7p_2DUd3oGEg9795FR2K8"
TG_CHAT_ID = "8593804261"
WEB_ADMIN_PIN = "915316"

DATA_FILE = "homestay_lock_data.json"
lock_mutex = threading.Lock()


def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "access_token": "",
        "token_expire_at": 0,
        "current_pass": None,
        "auto_rotate": True,
        "rotate_days": 7,
        "history": []
    }


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_valid_token(data):
    now = int(time.time())
    if data.get("access_token") and now < data.get("token_expire_at", 0) - 3600:
        return data["access_token"]

    md5_pass = hashlib.md5(PASSWORD.encode("utf-8")).hexdigest().lower()
    res = requests.post(
        f"{BASE_URL}/oauth2/token",
        data={
            "clientId": CLIENT_ID,
            "clientSecret": CLIENT_SECRET,
            "username": USERNAME,
            "password": md5_pass,
        },
        timeout=15
    ).json()

    if "access_token" in res:
        data["access_token"] = res["access_token"]
        data["token_expire_at"] = now + int(res.get("expires_in", 7776000))
        save_data(data)
        return res["access_token"]
    raise RuntimeError(f"Lỗi lấy token TTLock: {res}")


def fmt_ms(ms):
    if not ms:
        return "Không giới hạn"
    try:
        return datetime.fromtimestamp(int(ms) / 1000).strftime("%H:%M %d/%m/%Y")
    except Exception:
        return str(ms)


def ttlock_delete_pass(token, pwd_id):
    return requests.post(
        f"{BASE_URL}/v3/keyboardPwd/delete",
        data={
            "clientId": CLIENT_ID,
            "accessToken": token,
            "lockId": LOCK_ID,
            "keyboardPwdId": pwd_id,
            "deleteType": 2,
            "date": int(time.time() * 1000),
        },
        timeout=15
    ).json()


def ttlock_remote_unlock(token):
    return requests.post(
        f"{BASE_URL}/v3/lock/unlock",
        data={
            "clientId": CLIENT_ID,
            "accessToken": token,
            "lockId": LOCK_ID,
            "date": int(time.time() * 1000),
        },
        timeout=15
    ).json()


def rotate_passcode(trigger_by="Thủ công trên Web", custom_pin=None):
    with lock_mutex:
        data = load_data()
        token = get_valid_token(data)
        days = int(data.get("rotate_days", 7))

        now_ms = int(time.time() * 1000)
        end_ms = now_ms + (days * 24 * 60 * 60 * 1000)
        new_pin = custom_pin if custom_pin else str(random.randint(100000, 999999))

        add_res = requests.post(
            f"{BASE_URL}/v3/keyboardPwd/add",
            data={
                "clientId": CLIENT_ID,
                "accessToken": token,
                "lockId": LOCK_ID,
                "keyboardPwd": new_pin,
                "keyboardPwdName": f"Villa_{datetime.now().strftime('%d%m_%H%M')}",
                "keyboardPwdType": 3,
                "startDate": now_ms,
                "endDate": end_ms,
                "addType": 2,
                "date": now_ms,
            },
            timeout=15
        ).json()

        if "keyboardPwdId" not in add_res:
            return {"ok": False, "error": f"TTLock từ chối tạo pass: {add_res}"}

        old_pass = data.get("current_pass")
        delete_status = "Không có mã cũ"
        if old_pass and old_pass.get("pwd_id"):
            del_res = ttlock_delete_pass(token, old_pass["pwd_id"])
            delete_status = "Đã xóa mã cũ" if del_res.get("errcode") == 0 else f"Xóa mã cũ: {del_res}"

        start_str = fmt_ms(now_ms)
        end_str = fmt_ms(end_ms)

        record = {
            "pwd_id": add_res["keyboardPwdId"],
            "pin": new_pin,
            "start_at": start_str,
            "end_at": end_str,
            "end_ms": end_ms,
            "trigger_by": trigger_by,
            "delete_status": delete_status
        }

        data["current_pass"] = record
        data["history"].insert(0, record)
        data["history"] = data["history"][:30]
        save_data(data)

        return {"ok": True, "record": record}


def scheduled_check():
    data = load_data()
    if not data.get("auto_rotate", True):
        return
    curr = data.get("current_pass")
    now_ms = int(time.time() * 1000)
    if not curr or now_ms >= (curr.get("end_ms", 0) - 15 * 60 * 1000):
        print(f"[{datetime.now()}] Đến hạn tự động đổi pass...")
        rotate_passcode(trigger_by="Tự động 7 ngày")


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Him’s Villa — Smart Lock Control</title>
  <style>
    :root {
      --bg: #0b0f17;
      --surface: #121826;
      --surface-2: #182134;
      --border: #25324d;
      --text: #eef2ff;
      --muted: #8b9bb8;
      --primary: #6366f1;
      --primary-hover: #4f46e5;
      --emerald: #10b981;
      --rose: #f43f5e;
      --amber: #f59e0b;
    }
    * { box-sizing: border-box; font-family: "Inter", system-ui, -apple-system, sans-serif; }
    body {
      margin: 0;
      background: radial-gradient(circle at top, #172038 0%, var(--bg) 55%);
      color: var(--text);
      min-height: 100vh;
      padding: 24px 16px;
    }
    .app { max-width: 960px; margin: 0 auto; }
    .topbar {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 12px; margin-bottom: 20px;
    }
    .brand h1 { margin: 0; font-size: 1.45rem; letter-spacing: -0.02em; }
    .brand p { margin: 4px 0 0; color: var(--muted); font-size: 0.88rem; }
    .pill {
      display: inline-flex; align-items: center; gap: 7px;
      background: rgba(16, 185, 129, 0.12); color: #34d399;
      border: 1px solid rgba(16, 185, 129, 0.28);
      padding: 6px 12px; border-radius: 999px; font-size: 0.8rem; font-weight: 600;
    }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--emerald); }
    .grid-2 { display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 16px; margin-bottom: 16px; }
    @media (max-width: 780px) { .grid-2 { grid-template-columns: 1fr; } }
    .panel {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 20px;
      box-shadow: 0 12px 30px rgba(0,0,0,0.28);
    }
    .panel-title {
      font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.06em;
      color: var(--muted); font-weight: 700; margin-bottom: 12px;
      display: flex; align-items: center; justify-content: space-between;
    }
    .hero-pin {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 20px;
      text-align: center;
    }
    .pin-display {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 2.5rem; font-weight: 800; letter-spacing: 7px;
      color: #a5b4fc; margin: 6px 0;
    }
    .sub { color: var(--muted); font-size: 0.85rem; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 14px; }
    button {
      border: none; border-radius: 10px; padding: 10px 14px;
      font-size: 0.9rem; font-weight: 600; cursor: pointer;
      transition: transform 0.06s ease, opacity 0.15s ease, background 0.15s ease;
    }
    button:active { transform: scale(0.98); }
    button:hover { opacity: 0.92; }
    .btn-primary { background: var(--primary); color: #fff; }
    .btn-primary:hover { background: var(--primary-hover); }
    .btn-emerald { background: var(--emerald); color: #052e16; }
    .btn-subtle { background: var(--surface-2); color: var(--text); border: 1px solid var(--border); }
    .btn-sm { padding: 6px 10px; font-size: 0.8rem; border-radius: 8px; }
    .btn-danger { background: rgba(244, 63, 94, 0.15); color: #fda4af; border: 1px solid rgba(244, 63, 94, 0.35); }
    .field { margin-bottom: 12px; }
    .field label { display: block; font-size: 0.82rem; color: var(--muted); margin-bottom: 6px; }
    input {
      width: 100%; background: var(--surface-2); color: var(--text);
      border: 1px solid var(--border); border-radius: 10px;
      padding: 10px 12px; font-size: 0.92rem; outline: none;
    }
    input:focus { border-color: var(--primary); }
    .action-stack { display: flex; flex-direction: column; gap: 9px; margin-top: 14px; }
    .toast {
      margin-top: 12px; padding: 10px 12px; border-radius: 10px;
      background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.3);
      color: #fcd34d; font-size: 0.86rem; min-height: 38px;
      display: flex; align-items: center;
    }
    .tabs {
      display: flex; gap: 8px; border-bottom: 1px solid var(--border);
      padding-bottom: 12px; margin-bottom: 14px; flex-wrap: wrap;
    }
    .tab-btn { background: transparent; color: var(--muted); padding: 8px 14px; border-radius: 9px; }
    .tab-btn.active { background: var(--surface-2); color: var(--text); border: 1px solid var(--border); }
    .tab-pane { display: none; }
    .tab-pane.active { display: block; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.86rem; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid rgba(37, 50, 77, 0.65); }
    th { color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 700; letter-spacing: 2px; }
    .ops { display: flex; gap: 6px; flex-wrap: wrap; }
  </style>
</head>
<body>
  <div class="app">
    <div class="topbar">
      <div class="brand">
        <h1>Him’s Villa Lock</h1>
        <p>Lock ID: 19913623 • Chu kỳ tự động đổi pass: 7 ngày</p>
      </div>
      <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
        <span class="pill"><span class="dot"></span> Gateway Online</span>
        <button class="btn-subtle btn-sm" onclick="refreshAll()">↻ Làm mới</button>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="panel-title"><span>Mật khẩu tuần hiện tại</span></div>
        <div class="hero-pin">
          <div class="sub">MÃ MỞ CỬA ĐANG DÙNG</div>
          <div class="pin-display" id="currPin">••••••</div>
          <div class="sub" id="currTime">Đang tải dữ liệu...</div>
          <div class="btn-row">
            <button class="btn-subtle btn-sm" onclick="toggleMainPin()">👁️ Hiện / Che</button>
            <button class="btn-subtle btn-sm" onclick="copyMainPin()">📋 Copy Mã</button>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-title"><span>Điều khiển nhanh</span></div>
        <div class="field">
          <label>PIN quản trị web</label>
          <input type="password" id="adminPin" placeholder="Nhập PIN (mặc định 123456)" />
        </div>
        <div class="field">
          <label>Mã cửa mới (tùy chọn 6–8 số, trống = ngẫu nhiên)</label>
          <input type="text" id="customPin" maxlength="8" placeholder="VD: 849201" />
        </div>
        <div class="action-stack">
          <button class="btn-primary" onclick="rotateNow()">🔄 Tạo Pass Mới (7 Ngày)</button>
          <button class="btn-emerald" onclick="unlockDoor()">🔓 Mở Cửa Từ Xa</button>
        </div>
        <div class="toast" id="msg">Sẵn sàng.</div>
      </div>
    </div>

    <div class="panel">
      <div class="tabs">
        <button class="tab-btn active" id="tab-btn-pwds" onclick="switchTab('pwds')">🔑 Tất cả Pass trên khóa</button>
        <button class="tab-btn" id="tab-btn-records" onclick="switchTab('records')">🕒 Lịch sử mở cửa</button>
        <button class="tab-btn" id="tab-btn-history" onclick="switchTab('history')">📜 Lịch sử đổi pass</button>
      </div>

      <div class="tab-pane active" id="tab-pwds">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Tên / ID</th>
                <th>Mã PIN</th>
                <th>Hiệu lực</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody id="pwdBody"><tr><td colspan="4" class="sub">Đang tải...</td></tr></tbody>
          </table>
        </div>
      </div>

      <div class="tab-pane" id="tab-records">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Thời gian</th>
                <th>Người mở / Loại</th>
                <th>Trạng thái</th>
              </tr>
            </thead>
            <tbody id="recordBody"><tr><td colspan="3" class="sub">Đang tải...</td></tr></tbody>
          </table>
        </div>
      </div>

      <div class="tab-pane" id="tab-history">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Mã PIN</th>
                <th>Hết hạn</th>
                <th>Nguồn tạo</th>
                <th>Xóa mã cũ</th>
              </tr>
            </thead>
            <tbody id="historyBody"><tr><td colspan="4" class="sub">Chưa có lịch sử</td></tr></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <script>
    let realMainPin = "";
    let mainPinVisible = false;
    let revealedPwdIds = new Set();

    function setMsg(text) {
      document.getElementById("msg").innerText = text;
    }

    function getAdminPin() {
      return document.getElementById("adminPin").value.trim();
    }

    function switchTab(name) {
      for (const id of ["pwds", "records", "history"]) {
        document.getElementById("tab-" + id).classList.toggle("active", id === name);
        document.getElementById("tab-btn-" + id).classList.toggle("active", id === name);
      }
    }

    function renderMainPin() {
      const el = document.getElementById("currPin");
      if (!realMainPin) {
        el.innerText = "CHƯA CÓ";
        return;
      }
      el.innerText = mainPinVisible ? realMainPin : "•".repeat(realMainPin.length);
    }

    function toggleMainPin() {
      if (!realMainPin) return;
      mainPinVisible = !mainPinVisible;
      renderMainPin();
    }

    function copyMainPin() {
      if (!realMainPin) return;
      navigator.clipboard.writeText(realMainPin);
      setMsg(`Đã copy mã ${realMainPin}`);
    }

    async function loadStatus() {
      const res = await fetch("/api/status");
      const data = await res.json();
      if (data.current_pass) {
        realMainPin = data.current_pass.pin;
        document.getElementById("currTime").innerText =
          `${data.current_pass.start_at} → ${data.current_pass.end_at}`;
      } else {
        realMainPin = "";
        document.getElementById("currTime").innerText = "Chưa có mã tuần hiện tại";
      }
      renderMainPin();

      document.getElementById("historyBody").innerHTML = (data.history || []).map(item => `
        <tr>
          <td><span class="mono">${item.pin}</span></td>
          <td>${item.end_at}</td>
          <td>${item.trigger_by}</td>
          <td class="sub">${item.delete_status || "-"}</td>
        </tr>
      `).join("") || `<tr><td colspan="4" class="sub">Chưa có lịch sử</td></tr>`;
    }

    async function loadPasswords() {
      const tbody = document.getElementById("pwdBody");
      const res = await fetch("/api/passwords");
      const data = await res.json();
      if (!data.ok) {
        tbody.innerHTML = `<tr><td colspan="4" style="color:#fda4af">${data.error}</td></tr>`;
        return;
      }
      const list = data.list || [];
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="sub">Không có passcode nào trên khóa</td></tr>`;
        return;
      }
      tbody.innerHTML = list.map(p => {
        const id = p.keyboardPwdId;
        const code = p.keyboardPwd || "N/A";
        const shown = revealedPwdIds.has(id);
        const masked = shown ? code : "•".repeat(String(code).length);
        return `
          <tr>
            <td><b>${p.keyboardPwdName || "Pass #" + id}</b><div class="sub">ID: ${id}</div></td>
            <td><span class="mono">${masked}</span></td>
            <td>
              <div>${p.startDateStr}</div>
              <div class="sub">đến ${p.endDateStr}</div>
            </td>
            <td>
              <div class="ops">
                <button class="btn-subtle btn-sm" onclick="toggleRowPin(${id})">${shown ? "🙈 Che" : "👁️ Hiện"}</button>
                <button class="btn-danger btn-sm" onclick="deletePass(${id})">🗑️ Xóa</button>
              </div>
            </td>
          </tr>
        `;
      }).join("");
    }

    function toggleRowPin(id) {
      if (revealedPwdIds.has(id)) revealedPwdIds.delete(id);
      else revealedPwdIds.add(id);
      loadPasswords();
    }

    async function deletePass(pwdId) {
      const adminPin = getAdminPin();
      if (!adminPin) {
        setMsg("⚠️ Nhập PIN quản trị web trước khi xóa pass.");
        return;
      }
      if (!confirm(`Xóa passcode ID ${pwdId} khỏi khóa?`)) return;
      setMsg(`Đang xóa pass ID ${pwdId}...`);
      const res = await fetch("/api/passwords/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ admin_pin: adminPin, keyboard_pwd_id: pwdId })
      });
      const data = await res.json();
      setMsg(data.ok ? `✅ Đã xóa pass ID ${pwdId}` : `❌ ${data.error}`);
      if (data.ok) {
        loadPasswords();
        loadStatus();
      }
    }

    async function unlockDoor() {
      const adminPin = getAdminPin();
      if (!adminPin) {
        setMsg("⚠️ Nhập PIN quản trị web trước khi mở cửa từ xa.");
        return;
      }
      if (!confirm("Xác nhận mở khóa cửa Him’s Villa từ xa ngay bây giờ?")) return;
      setMsg("Đang gửi lệnh mở cửa qua Gateway Wi-Fi...");
      const res = await fetch("/api/unlock", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ admin_pin: adminPin })
      });
      const data = await res.json();
      setMsg(data.ok ? "✅ Đã gửi lệnh mở cửa thành công!" : `❌ ${data.error}`);
      setTimeout(loadRecords, 1500);
    }

    async function loadRecords() {
      const tbody = document.getElementById("recordBody");
      const res = await fetch("/api/records");
      const data = await res.json();
      if (!data.ok) {
        tbody.innerHTML = `<tr><td colspan="3" style="color:#fda4af">${data.error}</td></tr>`;
        return;
      }
      const list = data.list || [];
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="3" class="sub">Chưa có bản ghi mở cửa</td></tr>`;
        return;
      }
      tbody.innerHTML = list.map(r => `
        <tr>
          <td>${r.lockDateStr}</td>
          <td><b>${r.username || "Khóa / PIN"}</b><div class="sub">${r.keyboardPwd || r.recordTypeDesc || ""}</div></td>
          <td>${r.successText}</td>
        </tr>
      `).join("");
    }

    async function rotateNow() {
      const adminPin = getAdminPin();
      const customPin = document.getElementById("customPin").value.trim();
      setMsg("Đang đổi pass qua Gateway Wi-Fi...");
      const res = await fetch("/api/rotate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ admin_pin: adminPin, custom_pin: customPin || null })
      });
      const data = await res.json();
      if (data.ok) {
        setMsg(`✅ Đã đổi sang mã ${data.record.pin}`);
        document.getElementById("customPin").value = "";
        refreshAll();
      } else {
        setMsg(`❌ ${data.error}`);
      }
    }

    function refreshAll() {
      loadStatus();
      loadPasswords();
      loadRecords();
    }

    refreshAll();
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/status")
def api_status():
    return jsonify(load_data())


@app.route("/api/passwords")
def api_passwords():
    try:
        data = load_data()
        token = get_valid_token(data)
        res = requests.get(
            f"{BASE_URL}/v3/lock/listKeyboardPwd",
            params={
                "clientId": CLIENT_ID,
                "accessToken": token,
                "lockId": LOCK_ID,
                "pageNo": 1,
                "pageSize": 50,
                "orderBy": 1,
                "date": int(time.time() * 1000),
            },
            timeout=15
        ).json()

        if "list" not in res:
            return jsonify({"ok": False, "error": f"TTLock báo: {res}"})

        formatted = []
        for item in res["list"]:
            item["startDateStr"] = fmt_ms(item.get("startDate"))
            item["endDateStr"] = fmt_ms(item.get("endDate"))
            formatted.append(item)

        return jsonify({"ok": True, "list": formatted})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/passwords/delete", methods=["POST"])
def api_delete_password():
    body = request.get_json(silent=True) or {}
    if body.get("admin_pin") != WEB_ADMIN_PIN:
        return jsonify({"ok": False, "error": "Sai PIN quản trị web!"}), 403

    pwd_id = body.get("keyboard_pwd_id")
    if not pwd_id:
        return jsonify({"ok": False, "error": "Thiếu keyboard_pwd_id"}), 400

    try:
        data = load_data()
        token = get_valid_token(data)
        res = ttlock_delete_pass(token, pwd_id)
        if res.get("errcode", -1) != 0:
            return jsonify({"ok": False, "error": f"Xóa thất bại: {res}"})

        if data.get("current_pass") and data["current_pass"].get("pwd_id") == pwd_id:
            data["current_pass"] = None
            save_data(data)

        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/unlock", methods=["POST"])
def api_unlock():
    body = request.get_json(silent=True) or {}
    if body.get("admin_pin") != WEB_ADMIN_PIN:
        return jsonify({"ok": False, "error": "Sai PIN quản trị web!"}), 403

    try:
        data = load_data()
        token = get_valid_token(data)
        res = ttlock_remote_unlock(token)
        if res.get("errcode", -1) == 0:
            return jsonify({"ok": True})
        return jsonify({"ok": False, "error": f"Mở cửa từ xa lỗi: {res}"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/records")
def api_records():
    try:
        data = load_data()
        token = get_valid_token(data)
        res = requests.get(
            f"{BASE_URL}/v3/lockRecord/list",
            params={
                "clientId": CLIENT_ID,
                "accessToken": token,
                "lockId": LOCK_ID,
                "pageNo": 1,
                "pageSize": 25,
                "date": int(time.time() * 1000),
            },
            timeout=15
        ).json()

        if "list" not in res:
            return jsonify({"ok": False, "error": f"TTLock báo: {res}"})

        rows = []
        for r in res["list"]:
            rows.append({
                "lockDateStr": fmt_ms(r.get("lockDate")),
                "username": r.get("username") or r.get("keyboardPwdName") or "Khóa / PIN",
                "keyboardPwd": f"Mã: {r['keyboardPwd']}" if r.get("keyboardPwd") else "",
                "recordTypeDesc": r.get("recordType", ""),
                "successText": "✅ Thành công" if r.get("success") == 1 else "❌ Thất bại"
            })

        return jsonify({"ok": True, "list": rows})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/rotate", methods=["POST"])
def api_rotate():
    body = request.get_json(silent=True) or {}
    if body.get("admin_pin") != WEB_ADMIN_PIN:
        return jsonify({"ok": False, "error": "Sai PIN quản trị web!"}), 403

    custom_pin = body.get("custom_pin")
    if custom_pin and (not custom_pin.isdigit() or not (6 <= len(custom_pin) <= 8)):
        return jsonify({"ok": False, "error": "Mã cửa phải là 6-8 chữ số!"}), 400

    result = rotate_passcode(trigger_by="Thủ công trên Web", custom_pin=custom_pin)
    return jsonify(result)


if __name__ == "__main__":
    scheduler = BackgroundScheduler()
    scheduler.add_job(scheduled_check, "interval", minutes=10)
    scheduler.start()
    app.run(host="0.0.0.0", port=5000, debug=False)
