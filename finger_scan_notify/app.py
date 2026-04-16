import os
import threading
import time
import json as _json
from datetime import datetime
import requests as _req
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from database import (
    init_db, get_db_config, save_db_config, get_api_config, save_api_config,
    get_all_tokens, save_token, delete_token, toggle_token,
    get_recent_scans_from_mysql, get_today_stats,
    get_new_scans_from_mysql, get_last_scan_id, update_last_scan_id,
    get_max_scan_id, get_notify_logs, test_mysql_connection, get_token_by_person_id
)
from notifier import (process_new_scan, send_line_notify, send_moph_alert,
                      build_flex_message, build_line_message, LINE_NOTIFY_URL)

app = Flask(__name__)
app.secret_key = 'ckhospital-fingle-notify-2025'

# ── Monitor state ─────────────────────────────────────────────
monitor_status = {
    'running': False, 'last_check': None,
    'last_new_count': 0, 'total_notified': 0,
    'errors': 0, 'connected': False, 'last_error': None
}

def monitor_loop():
    while monitor_status['running']:
        try:
            last_id   = get_last_scan_id()
            new_scans = get_new_scans_from_mysql(last_id)
            monitor_status['last_check'] = datetime.now().strftime('%H:%M:%S')
            monitor_status['connected']  = True
            monitor_status['last_error'] = None
            if new_scans:
                max_id = last_id
                for scan in new_scans:
                    sid = scan.get('ID', 0)
                    if sid > max_id: max_id = sid
                    token_row = get_token_by_person_id(scan.get('PERSON_ID'))
                    if token_row:
                        success, result = process_new_scan(scan, token_row)
                        if success:
                            monitor_status['total_notified'] += 1
                        elif result not in ('skipped', 'no_token', 'no_keys'):
                            monitor_status['errors'] += 1
                if max_id > last_id:
                    update_last_scan_id(max_id)
                monitor_status['last_new_count'] = len(new_scans)
            else:
                monitor_status['last_new_count'] = 0
        except Exception as e:
            monitor_status['connected']  = False
            monitor_status['errors']    += 1
            monitor_status['last_error'] = str(e)

        interval = int(get_db_config().get('poll_interval', 10))
        for _ in range(interval * 2):
            if not monitor_status['running']: break
            time.sleep(0.5)


def _do_start_monitor():
    """เริ่ม monitor loop — ใช้ได้ทั้งจาก route และ auto-start ตอน startup"""
    if monitor_status['running']:
        return
    if get_last_scan_id() == 0:
        max_id = get_max_scan_id()
        if max_id > 0:
            update_last_scan_id(max_id)
    monitor_status.update({'running': True, 'errors': 0, 'last_error': None})
    threading.Thread(target=monitor_loop, daemon=True).start()

# ── Routes ─────────────────────────────────────────────────────
@app.route('/')
def index(): return redirect(url_for('dashboard'))

@app.route('/dashboard')
def dashboard():
    data   = get_today_stats()
    recent = get_recent_scans_from_mysql(50)
    for r in recent:
        if r.get('SCAN_DATE_TIME') and hasattr(r['SCAN_DATE_TIME'], 'strftime'):
            r['SCAN_DATE_TIME'] = r['SCAN_DATE_TIME'].strftime('%d/%m/%Y %H:%M:%S')
    return render_template('dashboard.html',
                           stats=data.get('stats',{}), hourly=data.get('hourly',[]),
                           dept=data.get('dept',[]), trend=data.get('trend',[]),
                           recent=recent, monitor=monitor_status,
                           today=datetime.now().strftime('%d/%m/%Y'))

@app.route('/api/dashboard-data')
def api_dashboard_data():
    data   = get_today_stats()
    recent = get_recent_scans_from_mysql(20)
    for r in recent:
        if r.get('SCAN_DATE_TIME') and hasattr(r['SCAN_DATE_TIME'], 'strftime'):
            r['SCAN_DATE_TIME'] = r['SCAN_DATE_TIME'].strftime('%d/%m/%Y %H:%M:%S')
    return jsonify({
        'stats': data.get('stats',{}), 'hourly': data.get('hourly',[]),
        'dept':  data.get('dept',[]),
        'trend': [{**t,'d':str(t.get('d',''))} for t in data.get('trend',[])],
        'recent': recent, 'monitor': monitor_status
    })

# ── Config DB ─────────────────────────────────────────────────
@app.route('/config/database', methods=['GET','POST'])
def config_database():
    if request.method == 'POST':
        host = request.form.get('host','').strip()
        port = request.form.get('port','3306').strip()
        user = request.form.get('username','').strip()
        pw   = request.form.get('password','')
        db   = request.form.get('database_name','').strip()
        tbl  = request.form.get('table_name','fingle_scan').strip()
        itv  = request.form.get('poll_interval','30').strip()
        if 'test' in request.form:
            ok, msg = test_mysql_connection(host, port, user, pw, db)
            return jsonify({'success': ok, 'message': msg})
        save_db_config(host, port, user, pw, db, tbl, itv)
        flash('บันทึกการตั้งค่าฐานข้อมูลเรียบร้อย', 'success')
        return redirect(url_for('config_database'))
    return render_template('config_database.html', cfg=get_db_config())

# ── Config API ────────────────────────────────────────────────
@app.route('/config/api', methods=['GET','POST'])
def config_api():
    if request.method == 'POST':
        save_api_config(request.form.get('moph_api_url','').strip(),
                        request.form.get('hospital_name','').strip(),
                        request.form.get('hospital_logo','').strip())
        flash('บันทึกการตั้งค่า API เรียบร้อย', 'success')
        return redirect(url_for('config_api'))
    return render_template('config_api.html', cfg=get_api_config())

# ── Tokens ────────────────────────────────────────────────────
@app.route('/config/tokens')
def config_tokens():
    return render_template('config_tokens.html', tokens=get_all_tokens())

@app.route('/api/tokens', methods=['POST'])
def api_save_token():
    d        = request.get_json()
    pid      = d.get('person_id')
    provider = (d.get('provider') or 'LINE_NOTIFY').upper()
    if not pid:
        return jsonify({'success':False, 'message':'กรุณากรอก Person ID'})
    if provider == 'LINE_NOTIFY' and not (d.get('line_token','').strip()):
        return jsonify({'success':False, 'message':'กรุณากรอก Line Notify Token'})
    if provider == 'MOPH_ALERT' and not (d.get('client_key','').strip()):
        return jsonify({'success':False, 'message':'กรุณากรอก Client Key และ Secret Key'})
    try:
        save_token(pid, d.get('person_name',''), provider,
                   d.get('line_token',''), d.get('client_key',''), d.get('secret_key',''),
                   d.get('department',''),
                   int(d.get('notify_checkin',1)), int(d.get('notify_checkout',1)))
        return jsonify({'success':True, 'message':'บันทึกเรียบร้อย'})
    except Exception as e:
        return jsonify({'success':False, 'message':str(e)})

@app.route('/api/tokens/<int:tid>', methods=['DELETE'])
def api_delete_token(tid):
    delete_token(tid)
    return jsonify({'success':True})

@app.route('/api/tokens/<int:tid>/toggle', methods=['POST'])
def api_toggle_token(tid):
    toggle_token(tid, int(request.get_json().get('active',1)))
    return jsonify({'success':True})

@app.route('/api/test-notify/<int:tid>', methods=['POST'])
def api_test_notify(tid):
    from database import get_sqlite_conn
    conn = get_sqlite_conn()
    row  = conn.execute("SELECT * FROM person_tokens WHERE id=?", (tid,)).fetchone()
    conn.close()
    if not row:
        return jsonify({'success':False, 'message':'ไม่พบข้อมูล'})
    row = dict(row)
    test_scan = {
        'ID':0, 'PERSON_ID': row['person_id'],
        'HR_FULLNAME':        row['person_name'] or 'ทดสอบระบบ',
        'HR_POSITION_NAME':   'นักวิชาการคอมพิวเตอร์',
        'HR_DEP_NAME':        row['department'] or 'กลุ่มงานสารสนเทศ',
        'HR_DEP_SUB_NAME':    row['department'] or 'งานสารสนเทศทางการแพทย์',
        'HR_PERSON_TYPE_NAME':'พนักงานกระทรวงสาธารณสุข',
        'SCAN_TYPE':          '0',
        'SCAN_DATE_TIME':     datetime.now(),
        'DAY_TYPE_NAME':      ['อาทิตย์','จันทร์','อังคาร','พุธ','พฤหัสบดี','ศุกร์','เสาร์'][datetime.now().weekday()],
        'ISINPUT':'FACESCAN'
    }
    provider = (row.get('provider') or 'LINE_NOTIFY').upper()
    if provider == 'LINE_NOTIFY':
        token = (row.get('line_token') or row.get('token') or '').strip()
        if not token:
            return jsonify({'success':False,'message':'ไม่พบ Line Token','provider':'LINE_NOTIFY'})
        success, code, resp = send_line_notify(token, test_scan)
        try: resp_json = _json.loads(resp)
        except: resp_json = None
        return jsonify({'success':success,'http_code':code,'response_raw':resp,'response_json':resp_json,'provider':'LINE_NOTIFY'})
    else:
        client_key = (row.get('client_key') or '').strip()
        secret_key = (row.get('secret_key') or '').strip()
        if not client_key:
            return jsonify({'success':False,'message':'ไม่พบ Client Key','provider':'MOPH_ALERT'})
        # ใช้ send_moph_alert ตรงๆ — headers และ encoding เหมือนกับ monitor loop
        success, http_code, response_txt = send_moph_alert(client_key, secret_key, test_scan)
        try: resp_json = _json.loads(response_txt)
        except: resp_json = None
        return jsonify({'success':success,'http_code':http_code,
                        'response_raw':response_txt,'response_json':resp_json,'provider':'MOPH_ALERT'})

# ── Debug ─────────────────────────────────────────────────────
@app.route('/debug')
def debug_page():
    return render_template('debug.html', tokens=get_all_tokens(), api_cfg=get_api_config())

@app.route('/api/debug-send', methods=['POST'])
def api_debug_send():
    d          = request.get_json()
    provider   = (d.get('provider') or 'LINE_NOTIFY').upper()
    api_url    = d.get('api_url','').strip()
    scan_type  = d.get('scan_type','0')

    api_cfg    = get_api_config()
    hosp_name  = api_cfg.get('hospital_name','โรงพยาบาลเชียงกลาง')
    hosp_logo  = api_cfg.get('hospital_logo','')

    test_scan = {
        'ID':0,'PERSON_ID':0,
        'HR_FULLNAME':'ทดสอบระบบ ('+provider+')',
        'HR_POSITION_NAME':'นักวิชาการคอมพิวเตอร์',
        'HR_DEP_NAME':'กลุ่มงานสารสนเทศ',
        'HR_DEP_SUB_NAME':'งานสารสนเทศทางการแพทย์',
        'HR_PERSON_TYPE_NAME':'พนักงานกระทรวงสาธารณสุข',
        'SCAN_TYPE': scan_type,
        'SCAN_DATE_TIME': datetime.now(),
        'DAY_TYPE_NAME': ['อาทิตย์','จันทร์','อังคาร','พุธ','พฤหัสบดี','ศุกร์','เสาร์'][datetime.now().weekday()],
        'ISINPUT':'FACESCAN'
    }

    if provider == 'LINE_NOTIFY':
        line_token = d.get('line_token','').strip()
        if not line_token:
            return jsonify({'error':'กรุณากรอก Line Notify Token'})
        message  = build_line_message(test_scan)
        payload_str = f'message={message}'
        headers  = {'Authorization': f'Bearer {line_token[:8]}...'}
        try:
            r = _req.post(LINE_NOTIFY_URL,
                          headers={'Authorization': f'Bearer {line_token}'},
                          data={'message': message}, timeout=15)
            try: resp_json = r.json()
            except: resp_json = None
            return jsonify({'http_code':r.status_code,'success':r.status_code==200,
                            'response_raw':r.text,'response_json':resp_json,
                            'payload':payload_str,'url':LINE_NOTIFY_URL,
                            'headers_sent':headers,'provider':'LINE_NOTIFY'})
        except Exception as e:
            return jsonify({'http_code':0,'success':False,'response_raw':str(e),
                            'payload':payload_str,'provider':'LINE_NOTIFY'})

    else:  # MOPH_ALERT
        client_key = d.get('client_key','').strip()
        secret_key = d.get('secret_key','').strip()
        if not client_key or not secret_key or not api_url:
            return jsonify({'error':'กรุณากรอก URL, Client Key และ Secret Key'})
        messages    = build_flex_message(test_scan, hosp_name, hosp_logo)
        payload     = {"messages": messages}
        payload_str = _json.dumps(payload, ensure_ascii=False, indent=2)
        headers_show = {'client-key': client_key[:8]+'...', 'secret-key': secret_key[:8]+'...',
                        'Content-Type': 'application/json'}
        try:
            r = _req.post(api_url,
                          headers={'client-key':client_key,'secret-key':secret_key,'Content-Type':'application/json'},
                          json=payload, timeout=15)
            try: resp_json = r.json()
            except: resp_json = None
            return jsonify({'http_code':r.status_code,'success':r.status_code==200,
                            'response_raw':r.text[:2000],'response_json':resp_json,
                            'payload':payload_str[:4000],'url':api_url,
                            'headers_sent':headers_show,'provider':'MOPH_ALERT'})
        except Exception as e:
            return jsonify({'http_code':0,'success':False,'response_raw':str(e),
                            'payload':payload_str[:2000],'provider':'MOPH_ALERT'})

# ── Monitor ───────────────────────────────────────────────────
@app.route('/monitor/start', methods=['POST'])
def monitor_start():
    if monitor_status['running']:
        return jsonify({'success':False,'message':'Monitor กำลังทำงานอยู่แล้ว'})
    _do_start_monitor()
    return jsonify({'success':True,'message':'เริ่มต้น Monitor แล้ว',
                    'last_scan_id': get_last_scan_id()})

@app.route('/monitor/stop', methods=['POST'])
def monitor_stop():
    monitor_status['running'] = False
    return jsonify({'success':True,'message':'หยุด Monitor แล้ว'})

@app.route('/monitor/reset', methods=['POST'])
def monitor_reset():
    update_last_scan_id(0)
    return jsonify({'success':True,'message':'Reset Last Scan ID แล้ว'})

@app.route('/monitor/set-last-id', methods=['POST'])
def monitor_set_last_id():
    """ตั้งค่า last_scan_id สำหรับทดสอบ — ระบบจะดึง scan ที่ ID > ค่านี้"""
    scan_id = int(request.get_json().get('scan_id', 0))
    update_last_scan_id(scan_id)
    return jsonify({'success':True,'last_scan_id':scan_id,
                    'message':f'ตั้งค่า last_scan_id={scan_id} แล้ว monitor จะดึง ID > {scan_id}'})

@app.route('/monitor/status')
def monitor_status_api():
    return jsonify({**monitor_status, 'last_scan_id': get_last_scan_id()})

# ── Logs ──────────────────────────────────────────────────────
@app.route('/logs')
def logs():
    return render_template('logs.html', logs=get_notify_logs(500))

@app.route('/api/logs')
def api_logs():
    return jsonify(get_notify_logs(100))

# ── Main ──────────────────────────────────────────────────────
if __name__ == '__main__':
    init_db()
    # Auto-start monitor ทันทีที่ app เริ่มทำงาน
    _do_start_monitor()
    print("="*55)
    print("  Finger Scan Notify — โรงพยาบาลเชียงกลาง")
    print("  http://localhost:5050")
    print("  MOPH Alert Monitor: AUTO-STARTED")
    print(f"  Poll interval: {get_db_config().get('poll_interval', 10)} วินาที")
    print("="*55)
    app.run(host='0.0.0.0', port=5050, debug=False)
