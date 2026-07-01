import os
import hashlib
import secrets
import sys
import time
from functools import wraps

from flask import Flask, jsonify, render_template_string, request, session, redirect, send_file
import io

app = Flask(__name__)

PASSWORD = os.getenv("WEB_PASSWORD", "")
app.secret_key = os.getenv("WEB_SECRET") or hashlib.sha256(PASSWORD.encode()).hexdigest()

_state = {"active": True}

FAIL_LIMIT = 5
FAIL_WINDOW = 60
_attempts = []

LOGIN_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#0a0a0b">
<title>Bot Control</title>
<style>
  *, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #0a0a0b; color: #fff;
    display: flex; align-items: center; justify-content: center;
    min-height: 100vh; padding: 2rem;
  }
  .card {
    background: #141416; border-radius: 20px; padding: 2.5rem 2rem;
    width: 100%; max-width: 360px; border: 1px solid #222;
  }
  .logo { font-size: 2.5rem; text-align: center; margin-bottom: 0.5rem; }
  h1 { font-size: 1.2rem; text-align: center; color: #888; font-weight: 500; margin-bottom: 2rem; }
  form { display: flex; flex-direction: column; gap: 1rem; }
  input {
    width: 100%; padding: 1rem; border-radius: 12px; border: 1px solid #2a2a2c;
    background: #1c1c1e; color: #fff; font-size: 1rem; outline: none;
    transition: border-color 0.2s;
  }
  input:focus { border-color: #22c55e; }
  input::placeholder { color: #555; }
  button {
    width: 100%; padding: 1rem; border-radius: 12px; border: none;
    background: #22c55e; color: #fff; font-size: 1rem; font-weight: 600;
    cursor: pointer; transition: opacity 0.2s;
  }
  button:hover { opacity: 0.85; }
  button:active { transform: scale(0.98); }
  .error { color: #ef4444; font-size: 0.85rem; text-align: center; margin-top: 0.5rem; }
</style>
</head>
<body>
  <div class="card">
    <div class="logo">🤖</div>
    <h1>Bot Control</h1>
    <form method="POST">
      <input type="password" name="password" placeholder="Enter password" autofocus>
      <button type="submit">Unlock</button>
      {% if error %}<div class="error">{{ error }}</div>{% endif %}
    </form>
  </div>
</body>
</html>"""

CONTROL_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#0a0a0b">
<title>Bot Control</title>
<style>
  *, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #0a0a0b; color: #fff;
    display: flex; align-items: center; justify-content: center;
    min-height: 100vh; min-height: 100dvh; padding: 2rem;
  }
  .card {
    background: #141416; border-radius: 24px; padding: 2.5rem 2rem;
    width: 100%; max-width: 380px; border: 1px solid #222;
    text-align: center;
  }
  .logo { font-size: 2.5rem; margin-bottom: 0.25rem; }
  h1 { font-size: 1rem; color: #666; font-weight: 500; margin-bottom: 2rem; letter-spacing: 0.3px; }

  .status-badge {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 6px 16px; border-radius: 20px; font-size: 0.85rem; font-weight: 500;
    margin-bottom: 2.5rem;
  }
  .badge-on { background: rgba(34,197,94,0.12); color: #22c55e; }
  .badge-off { background: rgba(239,68,68,0.12); color: #ef4444; }
  .badge-dot {
    width: 8px; height: 8px; border-radius: 50%; display: inline-block;
  }
  .badge-on .badge-dot { background: #22c55e; box-shadow: 0 0 8px #22c55e; }
  .badge-off .badge-dot { background: #ef4444; }

  .toggle-track {
    width: 72px; height: 40px; border-radius: 20px; border: none;
    cursor: pointer; position: relative; transition: background 0.3s;
    margin: 0 auto 2rem; display: block;
  }
  .toggle-track:active { transform: scale(0.96); }
  .track-on { background: #22c55e; }
  .track-off { background: #2a2a2c; }
  .toggle-thumb {
    width: 32px; height: 32px; border-radius: 50%; background: #fff;
    position: absolute; top: 4px; transition: left 0.3s cubic-bezier(0.4, 0, 0.2, 1);
    box-shadow: 0 2px 4px rgba(0,0,0,0.3);
  }
  .track-on .toggle-thumb { left: 36px; }
  .track-off .toggle-thumb { left: 4px; }

  .status-text { font-size: 0.9rem; color: #555; margin-top: 0.5rem; }

  .logout {
    position: fixed; top: 1.25rem; right: 1.25rem;
    padding: 8px 16px; border-radius: 10px; border: 1px solid #222;
    background: transparent; color: #555; cursor: pointer; text-decoration: none;
    font-size: 0.85rem; transition: all 0.2s;
  }
  .logout:hover { border-color: #444; color: #888; }
</style>
</head>
<body>
  <a class="logout" href="/logout">Logout</a>
  <div class="card">
    <div class="logo">🤖</div>
    <h1>Instagram Bot</h1>
    <div class="status-badge {{ badge_cls }}">
      <span class="badge-dot"></span><span id="badge-label">{{ badge_label }}</span>
    </div>
    <button class="toggle-track {{ track_cls }}" id="track" onclick="toggle()">
      <span class="toggle-thumb"></span>
    </button>
    <div class="status-text" id="status">Synced</div>
  </div>
  <script>
    async function toggle() {
      const track = document.getElementById('track');
      const r = await fetch('/toggle');
      const d = await r.json();
      const active = d.active;
      track.className = 'toggle-track ' + (active ? 'track-on' : 'track-off');
      const badge = document.querySelector('.status-badge');
      badge.className = 'status-badge ' + (active ? 'badge-on' : 'badge-off');
      document.getElementById('badge-label').textContent = active ? 'Active' : 'Paused';
      document.getElementById('status').textContent = active ? 'Bot is replying to DMs' : 'Bot is paused';
    }
    setInterval(async () => {
      const r = await fetch('/status');
      const d = await r.json();
      const active = d.active;
      document.getElementById('status').textContent = active ? 'Bot is replying to DMs' : 'Bot is paused';
    }, 3000);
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


# Simple SVG icon for PWA (green robot face)
ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" rx="100" fill="#141416"/>
  <text x="256" y="360" font-size="300" text-anchor="middle" font-family="emoji">🤖</text>
</svg>"""


@app.route("/manifest.json")
def manifest():
    return jsonify({
        "name": "Bot Control",
        "short_name": "BotCtrl",
        "description": "Control your Instagram AI bot",
        "start_url": "/",
        "display": "standalone",
        "theme_color": "#0a0a0b",
        "background_color": "#0a0a0b",
        "icons": [
            {"src": "/icon.svg", "sizes": "512x512", "type": "image/svg+xml", "purpose": "any"}
        ]
    })


@app.route("/icon.svg")
def icon():
    return send_file(io.BytesIO(ICON_SVG.encode()), mimetype="image/svg+xml")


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
    active = _state.get("active", True)
    return render_template_string(
        CONTROL_HTML,
        badge_cls="badge-on" if active else "badge-off",
        badge_label="Active" if active else "Paused",
        track_cls="track-on" if active else "track-off"
    )


@app.route("/status")
@login_required
def get_status():
    return jsonify(_state)


@app.route("/toggle")
@login_required
def toggle():
    _state["active"] = not _state.get("active", True)
    return jsonify(_state)


@app.route("/api/status")
def api_status():
    return jsonify(_state)


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    print(f"Cloud control server starting on port {port}")
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True)
