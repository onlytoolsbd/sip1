from flask import Flask, request, jsonify, session, redirect, url_for, render_template_string
from pyVoIP.VoIP import VoIPPhone, CallState
import time
import os
import random
import json
import threading
from functools import wraps

app = Flask(__name__)
app.secret_key = os.urandom(24)

# Persistent User Storage (Use /data for Render persistence)
USERS_FILE = '/data/users.json' if os.path.exists('/data') else 'users.json'
SIP_SERVER = "103.129.202.202"

def load_users():
    if not os.path.exists(USERS_FILE):
        save_users({})
        return {}
    with open(USERS_FILE, 'r') as f:
        return json.load(f)

def save_users(users):
    with open(USERS_FILE, 'w') as f:
        json.dump(users, f, indent=4)

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = request.args.get('user')
        password = request.args.get('pass')
        users = load_users()
        if not user or not password or users.get(user, {}).get('password') != password:
            return jsonify({"status": "error", "message": "Unauthorized"}), 401
        return f(*args, **kwargs)
    return decorated

def _background_call_logic(target, sip_user, sip_pass):
    print(f"\n[BG] STARTING CALL: {target} using {sip_user}")
    phone = None
    try:
        # Use sipPort=0 to let the OS pick an available local port
        phone = VoIPPhone(SIP_SERVER, 5060, sip_user, sip_pass, sipPort=0)
        phone.start()
        # Fast registration wait
        time.sleep(1.5) 
        
        print(f"[BG] Dialing {target}...")
        call = phone.call(target)
        
        start_time = time.time()
        ringing_at = 0
        
        while (time.time() - start_time < 45):
            state = call.state
            
            if state == CallState.RINGING:
                if ringing_at == 0:
                    print(f"[BG] RINGING DETECTED!")
                    ringing_at = time.time()
                if time.time() - ringing_at >= 10: 
                    print(f"[BG] Ring time limit reached.")
                    break
            
            if state == CallState.ANSWERED:
                print(f"[BG] !!! ANSWERED !!!")
                break 
            
            if state == CallState.ENDED:
                break
            
            time.sleep(0.1) # Fast polling
        
        # Proper Cleanup
        if phone:
            try:
                if call: call.hangup()
                time.sleep(0.5)
                phone.stop()
                print(f"[BG] SIP Connection closed for {sip_user}")
            except: pass
            
    except Exception as e:
        print(f"[BG] ERROR during call logic: {e}")
        if phone: 
            try: phone.stop()
            except: pass

@app.route('/')
def index():
    return "Local SIP API is Running."

@app.route('/call')
@require_auth
def make_call():
    target = request.args.get('num')
    user = request.args.get('user')
    if not target: return jsonify({"status": "error", "message": "Missing 'num'"}), 400
    
    users = load_users()
    u_data = users.get(user)
    
    # Start call in background thread for "Fast Response"
    threading.Thread(target=_background_call_logic, args=(target, u_data['sip_user'], u_data['sip_pass']), daemon=True).start()
    
    return jsonify({"status": "ok", "message": f"Call initiated for {target}", "caller": u_data['sip_user']})

@app.route('/call_random_user')
def call_random_user():
    target = request.args.get('num')
    if not target: return jsonify({"status": "error", "message": "Missing 'num'"}), 400
    
    users = load_users()
    if not users: return jsonify({"status": "error", "message": "No accounts registered"}), 400
    
    u_data = random.choice(list(users.values()))
    
    # Start call in background thread
    threading.Thread(target=_background_call_logic, args=(target, u_data['sip_user'], u_data['sip_pass']), daemon=True).start()
    
    return jsonify({"status": "ok", "message": f"Call initiated via {u_data['sip_user']}", "target": target})

@app.route('/call_all')
def call_all_users():
    target = request.args.get('num')
    if not target: return jsonify({"status": "error", "message": "Missing 'num'"}), 400
    
    users = load_users()
    if not users: return jsonify({"status": "error", "message": "No accounts registered"}), 400
    
    count = 0
    for user_id, u_data in users.items():
        threading.Thread(target=_background_call_logic, args=(target, u_data['sip_user'], u_data['sip_pass']), daemon=True).start()
        count += 1
        time.sleep(0.1) # Fast stagger
    
    return jsonify({"status": "ok", "message": f"Calls initiated from {count} accounts", "target": target})

@app.route('/call_direct')
def call_direct():
    target = request.args.get('num')
    sip_user = request.args.get('user')
    sip_pass = request.args.get('pass')
    
    if not all([target, sip_user, sip_pass]):
        return jsonify({"status": "error", "message": "Missing parameters (num, user, pass)"}), 400
    
    threading.Thread(target=_background_call_logic, args=(target, sip_user, sip_pass), daemon=True).start()
    
    return jsonify({"status": "ok", "message": f"Direct call initiated for {target} via {sip_user}"})

# --- UI TEMPLATES ---
ADMIN_LOGIN_HTML = """
<!DOCTYPE html>
<html>
<head><title>Login</title>
<style>
    body { font-family: sans-serif; background: #f0f2f5; display: flex; justify-content: center; align-items: center; height: 100vh; }
    .card { background: white; padding: 2rem; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
    input { width: 100%; padding: 10px; margin: 10px 0; border: 1px solid #ddd; border-radius: 4px; box-sizing: border-box; }
    button { width: 100%; padding: 10px; background: #1877f2; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold; }
</style>
</head>
<body>
    <div class="card">
        <h2>Local Admin</h2>
        {% if error %}<p style="color:red;">{{ error }}</p>{% endif %}
        <form method="post" action="/admin/login">
            <input type="password" name="password" placeholder="Password" required>
            <button type="submit">Login</button>
        </form>
    </div>
</body>
</html>
"""

ADMIN_DASHBOARD_HTML = """
<!DOCTYPE html>
<html>
<head><title>Dashboard</title>
<style>
    body { font-family: sans-serif; background: #f0f2f5; padding: 20px; }
    .container { max-width: 800px; margin: 0 auto; }
    .card { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); margin-bottom: 20px; }
    input { padding: 8px; margin: 5px; border: 1px solid #ddd; border-radius: 4px; }
    button { padding: 8px 15px; background: #1877f2; color: white; border: none; border-radius: 4px; cursor: pointer; }
    table { width: 100%; border-collapse: collapse; margin-top: 20px; }
    th, td { text-align: left; padding: 12px; border-bottom: 1px solid #eee; }
    .code { background: #eee; padding: 5px; border-radius: 4px; font-family: monospace; font-size: 12px; }
</style>
</head>
<body>
    <div class="container">
        <h1>SIP Controller (Fast Mode)</h1>
        <div class="card">
            <h3>Add New Account</h3>
            <form method="post" action="/admin/add_user">
                <input type="text" name="sip_user" placeholder="SIP Number" required>
                <input type="text" name="sip_pass" placeholder="SIP Password" required>
                <button type="submit">Save</button>
            </form>
        </div>
        <div class="card">
            <h3>API Links (Instant Response)</h3>
            <p>Random: <span class="code">http://127.0.0.1:5000/call_random_user?num=TARGET</span></p>
            <p>Call All: <span class="code">http://127.0.0.1:5000/call_all?num=TARGET</span></p>
            <p>Direct: <span class="code">http://127.0.0.1:5000/call_direct?num=TARGET&user=SIP_USER&pass=SIP_PASS</span></p>
        </div>
        <div class="card">
            <h3>Accounts</h3>
            <table>
                <tr><th>SIP Number</th><th>Password</th><th>Action</th></tr>
                {% for user, data in users.items() %}
                <tr>
                    <td>{{ user }}</td>
                    <td>{{ data.sip_pass }}</td>
                    <td>
                        <form method="post" action="/admin/delete_user/{{ user }}" style="display:inline;">
                            <button type="submit" style="background:#dc3545">Delete</button>
                        </form>
                    </td>
                </tr>
                {% endfor %}
            </table>
        </div>
    </div>
</body>
</html>
"""

@app.route('/admin')
def admin_panel():
    if session.get('logged_in'):
        return render_template_string(ADMIN_DASHBOARD_HTML, users=load_users())
    return render_template_string(ADMIN_LOGIN_HTML)

@app.route('/admin/login', methods=['POST'])
def admin_login():
    if request.form.get('password') == "admin123":
        session['logged_in'] = True
        return redirect(url_for('admin_panel'))
    return render_template_string(ADMIN_LOGIN_HTML, error="Invalid Password")

@app.route('/admin/logout')
def admin_logout():
    session.pop('logged_in', None)
    return redirect(url_for('admin_panel'))

@app.route('/admin/add_user', methods=['POST'])
def add_user():
    if not session.get('logged_in'): return redirect(url_for('admin_panel'))
    sip_u = request.form.get('sip_user')
    sip_p = request.form.get('sip_pass')
    if sip_u and sip_p:
        users = load_users()
        users[sip_u] = {"password": sip_p, "sip_user": sip_u, "sip_pass": sip_p}
        save_users(users)
    return redirect(url_for('admin_panel'))

@app.route('/admin/delete_user/<username>', methods=['POST'])
def delete_user(username):
    if not session.get('logged_in'): return redirect(url_for('admin_panel'))
    users = load_users()
    if username in users:
        del users[username]
        save_users(users)
    return redirect(url_for('admin_panel'))

if __name__ == "__main__":
    # Render provides PORT environment variable
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)
