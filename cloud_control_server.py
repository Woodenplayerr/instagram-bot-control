import os
import hashlib
import json
import secrets
import sys
import time
from functools import wraps

from flask import Flask, jsonify, render_template_string, request, session, redirect

app = Flask(__name__)

PASSWORD = os.getenv("WEB_PASSWORD", "")
app.secret_key = os.getenv("WEB_SECRET") or hashlib.sha256(PASSWORD.encode()).hexdigest()

STATE_FILE = "/tmp/bot_state.json"


def _load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {"active": True, "last_seen": 0, "bot_status": "offline"}


def _save_state(s):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(s, f)
    except Exception:
        pass

FAIL_LIMIT = 5
FAIL_WINDOW = 60
_attempts = []

LOGIN_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Login</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, sans-serif;
    background: #0f0f0f; color: #fff;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    min-height: 100vh; gap: 1rem; padding: 2rem;
  }
  form { display: flex; flex-direction: column; gap: 1rem; width: 300px; }
  input {
    padding: 1rem; border-radius: 8px; border: 1px solid #333;
    background: #1a1a1a; color: #fff; font-size: 1rem;
  }
  button {
    padding: 1rem; border-radius: 8px; border: none;
    background: #22c55e; color: #fff; font-size: 1rem; font-weight: bold;
    cursor: pointer;
  }
  .error { color: #ef4444; font-size: 0.9rem; }
  h1 { font-size: 1.5rem; opacity: 0.7; }
</style>
</head>
<body>
  <h1>🔐 Bot Control</h1>
  <form method="POST">
    <input type="password" name="password" placeholder="Enter password" autofocus>
    <button type="submit">Login</button>
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
  </form>
</body>
</html>"""

CONTROL_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Bot Control</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, sans-serif;
    background: #0f0f0f; color: #fff;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    min-height: 100vh; gap: 2rem; padding: 2rem;
  }
  h1 { font-size: 1.5rem; opacity: 0.7; }
  .dot { display: inline-block; width: 12px; height: 12px; border-radius: 50%; margin-right: 6px; }
  .dot-alive { background: #22c55e; box-shadow: 0 0 10px #22c55e; }
  .dot-dead { background: #ef4444; box-shadow: 0 0 10px #ef4444; }
  .dot-offline { background: #666; }
  .toggle {
    width: 200px; height: 200px; border-radius: 50%;
    border: none; font-size: 1.5rem; font-weight: bold;
    cursor: pointer; transition: all 0.3s;
    display: flex; align-items: center; justify-content: center;
  }
  .on { background: #22c55e; color: #fff; box-shadow: 0 0 60px rgba(34,197,94,0.4); }
  .on:hover { transform: scale(1.05); box-shadow: 0 0 80px rgba(34,197,94,0.6); }
  .off { background: #ef4444; color: #fff; box-shadow: 0 0 60px rgba(239,68,68,0.4); }
  .off:hover { transform: scale(0.95); box-shadow: 0 0 80px rgba(239,68,68,0.6); }
  .status { font-size: 1.2rem; opacity: 0.6; }
  .connection { font-size: 0.9rem; margin-top: -1rem; }
  .logout {
    position: fixed; top: 1rem; right: 1rem;
    padding: 0.5rem 1rem; border-radius: 6px; border: 1px solid #333;
    background: transparent; color: #fff; cursor: pointer; text-decoration: none;
    font-size: 0.9rem;
  }
  .logout:hover { background: #1a1a1a; }
</style>
</head>
<body>
  <a class="logout" href="/logout">Logout</a>
  <h1>🤖 Bot Control</h1>
  <button class="toggle {{ cls }}" onclick="toggle()">{{ label }}</button>
  <div class="connection" id="connection">Checking...</div>
  <div class="status" id="status">Loading...</div>
  <script>
    async function toggle() {
      const r = await fetch('/toggle');
      const d = await r.json();
      location.reload();
    }
    async function refresh() {
      const r = await fetch('/status');
      const d = await r.json();
      document.getElementById('status').textContent = 'Toggle: ' + (d.active ? 'ON' : 'OFF');
      const now = Math.floor(Date.now() / 1000);
      const conn = document.getElementById('connection');
      if (d.last_seen && (now - d.last_seen) < 30) {
        conn.innerHTML = '<span class="dot dot-alive"></span>Bot connected & running';
      } else if (d.last_seen && (now - d.last_seen) < 120) {
        conn.innerHTML = '<span class="dot dot-dead"></span>Bot disconnected ' + Math.floor((now - d.last_seen)) + 's ago';
      } else {
        conn.innerHTML = '<span class="dot dot-offline"></span>Bot offline (PC off?)';
      }
    }
    refresh();
    setInterval(refresh, 3000);
  </script>
</body>
</html>"""


def _rate_limited():
    now = time.time()
    global _attempts
    _attempts = [t for t in _attempts if now - t < FAIL_WINDOW]
    return len(_attempts) >= FAIL_LIMIT


def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect("/login")
        return f(*args, **kwargs)
    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect("/")
    error = None
    if request.method == "POST":
        if _rate_limited():
            error = "Too many attempts. Try again later."
        elif request.form.get("password") == PASSWORD:
            session["logged_in"] = True
            session.permanent = True
            return redirect("/")
        else:
            _attempts.append(time.time())
            error = "Wrong password"
    return render_template_string(LOGIN_HTML, error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/")
@login_required
def index():
    state = _load_state()
    active = state.get("active", True)
    return render_template_string(
        CONTROL_HTML, cls="on" if active else "off",
        label="🟢 ON" if active else "🔴 OFF"
    )


@app.route("/status")
@login_required
def get_status():
    return jsonify(_load_state())


@app.route("/toggle")
@login_required
def toggle():
    state = _load_state()
    state["active"] = not state.get("active", True)
    _save_state(state)
    return jsonify(state)


# Public API — no auth, for the local bot to poll
@app.route("/api/status")
def api_status():
    state = _load_state()
    s = dict(state)
    s["_bot_alive"] = bool(state.get("last_seen")) and (time.time() - state["last_seen"] < 30)
    return jsonify(s)


@app.route("/api/heartbeat", methods=["POST"])
def heartbeat():
    state = _load_state()
    state["last_seen"] = time.time()
    state["bot_status"] = request.json.get("status", "running") if request.is_json else "running"
    _save_state(state)
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    print(f"Cloud control server starting on port {port}")
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True)
