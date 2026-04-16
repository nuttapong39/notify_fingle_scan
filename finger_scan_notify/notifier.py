import requests
import json
from datetime import datetime
from database import get_api_config, add_notify_log

SCAN_TYPE_MAP = {
    '0': 'checkin', '1': 'checkin', '2': 'checkin', '3': 'checkin',
    '4': 'checkout', '5': 'checkout',
}

EMPLOYEE_TYPE_COLOR = {
    'ข้าราชการ':                '#1A56E8',
    'พนักงานราชการ':             '#7C3AED',
    'พนักงานกระทรวงสาธารณสุข':  '#0891B2',
    'ลูกจ้างรายวัน':             '#D97706',
    'ลูกจ้างประจำ':              '#059669',
}

def _emp_color(emp_type):
    for k, v in EMPLOYEE_TYPE_COLOR.items():
        if k in (emp_type or ''):
            return v
    return '#475569'

def _dt(scan_row):
    dt = scan_row.get('SCAN_DATE_TIME')
    if dt and hasattr(dt, 'strftime'):
        return dt.strftime('%d/%m/%Y'), dt.strftime('%H:%M:%S')
    s = str(dt) if dt else ''
    parts = s.split(' ')
    return (parts[0] if parts else '-'), (parts[1][:8] if len(parts) > 1 else '-')

def _scan_label(scan_row):
    k = SCAN_TYPE_MAP.get(str(scan_row.get('SCAN_TYPE', '')), 'checkin')
    return ('เข้างาน', True) if k == 'checkin' else ('ออกงาน', False)

# ═══════════════════════════════════════════════════════════════
#  LINE NOTIFY
# ═══════════════════════════════════════════════════════════════
LINE_NOTIFY_URL = 'https://notify-api.line.me/api/notify'

def build_line_message(scan_row):
    """Build text message for Line Notify"""
    label, is_checkin = _scan_label(scan_row)
    icon = '🟢' if is_checkin else '🔴'
    name     = (scan_row.get('HR_FULLNAME') or 'ไม่ระบุ').strip()
    position = (scan_row.get('HR_POSITION_NAME') or '').strip()
    dept_sub = (scan_row.get('HR_DEP_SUB_NAME') or '').strip()
    emp_type = (scan_row.get('HR_PERSON_TYPE_NAME') or '').strip()
    input_type = (scan_row.get('ISINPUT') or 'FACESCAN').strip()
    day_name = (scan_row.get('DAY_TYPE_NAME') or '').strip()
    date_str, time_str = _dt(scan_row)
    api_cfg  = get_api_config()
    hosp     = api_cfg.get('hospital_name', 'โรงพยาบาลเชียงกลาง')

    msg = (
        f"\n{icon} {label}"
        f"\n{'─'*25}"
        f"\n🏥 {hosp}"
        f"\n👤 {name}"
        f"\n💼 {position}"
        f"\n📂 {dept_sub}"
        f"\n🏷  {emp_type}"
        f"\n{'─'*25}"
        f"\n📅 {date_str} ({day_name})"
        f"\n🕐 {time_str}"
        f"\n📱 {input_type}"
    )
    return msg

def send_line_notify(line_token, scan_row):
    """Send via Line Notify API"""
    scan_id     = scan_row.get('ID', 0)
    person_id   = scan_row.get('PERSON_ID', 0)
    person_name = (scan_row.get('HR_FULLNAME') or '').strip()
    label, _    = _scan_label(scan_row)
    dt          = scan_row.get('SCAN_DATE_TIME')
    dt_str      = dt.strftime('%Y-%m-%d %H:%M:%S') if hasattr(dt, 'strftime') else str(dt)
    message     = build_line_message(scan_row)

    try:
        resp = requests.post(
            LINE_NOTIFY_URL,
            headers={'Authorization': f'Bearer {line_token}'},
            data={'message': message},
            timeout=15
        )
        success      = resp.status_code == 200
        status       = 'success' if success else 'error'
        response_txt = resp.text[:500]
        http_code    = resp.status_code
    except requests.exceptions.ConnectionError as e:
        success, http_code, status = False, 0, 'error'
        response_txt = f'Connection error: {str(e)[:200]}'
    except requests.exceptions.Timeout:
        success, http_code, status = False, 0, 'error'
        response_txt = 'Timeout'
    except Exception as e:
        success, http_code, status = False, 0, 'error'
        response_txt = str(e)[:200]

    add_notify_log(scan_id, person_id, person_name, label, dt_str,
                   'LINE_NOTIFY', status, http_code, response_txt)
    return success, http_code, response_txt


# ═══════════════════════════════════════════════════════════════
#  MOPH ALERT  (Flex Message)
# ═══════════════════════════════════════════════════════════════
def build_flex_message(scan_row, hospital_name, hospital_logo):
    """Dark-theme Flex Message — logo อยู่บน header, ขนาดเล็กลง (kilo)"""
    label, is_checkin = _scan_label(scan_row)

    if is_checkin:
        icon          = '🟢'
        status_bar_bg = '#16A34A'   # vivid green — เข้างาน
        accent        = '#1D8CF8'
        time_color    = '#22C55E'
    else:
        icon          = '🔴'
        status_bar_bg = '#DC2626'   # vivid red — ออกงาน
        accent        = '#F97316'
        time_color    = '#F97316'

    name       = (scan_row.get('HR_FULLNAME') or 'ไม่ระบุ').strip()
    position   = (scan_row.get('HR_POSITION_NAME') or '-').strip()
    emp_type   = (scan_row.get('HR_PERSON_TYPE_NAME') or '-').strip()
    dept_main  = (scan_row.get('HR_DEP_NAME') or '-').strip()
    dept_sub   = (scan_row.get('HR_DEP_SUB_NAME') or '-').strip()
    input_type = (scan_row.get('ISINPUT') or 'FACESCAN').strip()
    day_name   = (scan_row.get('DAY_TYPE_NAME') or '').strip()
    date_str, time_str = _dt(scan_row)

    hosp = (hospital_name or '').strip()
    if not hosp or '\ufffd' in hosp:
        hosp = 'โรงพยาบาลเชียงกลาง'

    logo_url = (hospital_logo or '').strip() or \
               'https://www.ckhospital.net/home/PDF/Logo_ck.png'

    emp_color = _emp_color(emp_type)

    def sep():
        return {"type": "separator", "margin": "sm", "color": "#1E3A5F"}

    def row(lbl, val, col='#CBD5E1', bold=False):
        v = (val or '-').strip() or '-'
        return {
            "type": "box", "layout": "horizontal", "margin": "sm",
            "contents": [
                {"type": "text", "text": lbl, "size": "xxs",
                 "color": "#94A3B8", "flex": 3, "gravity": "center"},
                {"type": "text", "text": v, "size": "xxs", "color": col,
                 "flex": 7, "gravity": "center", "wrap": True,
                 "weight": "bold" if bold else "regular"}
            ]
        }

    bubble = {
        "type": "bubble", "size": "kilo",
        # ── Header: dark bg + logo centered + hospital name
        "header": {
            "type": "box", "layout": "vertical",
            "backgroundColor": "#0A1628",
            "paddingTop": "16px", "paddingBottom": "12px",
            "paddingStart": "12px", "paddingEnd": "12px",
            "contents": [
                {
                    "type": "box", "layout": "horizontal",
                    "contents": [
                        {"type": "filler"},
                        {
                            "type": "box", "layout": "vertical",
                            "cornerRadius": "100px",
                            "width": "48px", "height": "48px",
                            "flex": 0,
                            "contents": [{
                                "type": "image", "url": logo_url,
                                "size": "full", "aspectMode": "cover",
                                "aspectRatio": "1:1"
                            }]
                        },
                        {"type": "filler"}
                    ]
                },
                {
                    "type": "text", "text": hosp,
                    "size": "xxs", "color": "#94A3B8",
                    "align": "center", "margin": "sm"
                }
            ]
        },
        "body": {
            "type": "box", "layout": "vertical",
            "backgroundColor": "#0D1B2E", "paddingAll": "0px",
            "contents": [
                # ── Status bar (vivid green = เข้างาน / vivid red = ออกงาน)
                {
                    "type": "box", "layout": "horizontal",
                    "backgroundColor": status_bar_bg,
                    "paddingTop": "10px", "paddingBottom": "10px",
                    "contents": [
                        {"type": "filler"},
                        {
                            "type": "text",
                            "text": f"{icon}  {label}",
                            "size": "md", "color": "#FFFFFF",
                            "weight": "bold", "align": "center"
                        },
                        {"type": "filler"}
                    ]
                },
                # ── Name block
                {
                    "type": "box", "layout": "vertical",
                    "paddingStart": "14px", "paddingEnd": "14px",
                    "paddingTop": "12px", "paddingBottom": "4px",
                    "contents": [
                        {"type": "text", "text": name, "size": "md",
                         "color": "#F1F5F9", "weight": "bold", "wrap": True},
                        {"type": "text", "text": position, "size": "xs",
                         "color": "#60A5FA", "margin": "xs", "wrap": True}
                    ]
                },
                # ── Accent line
                {"type": "separator", "margin": "sm", "color": accent},
                # ── Info rows
                {
                    "type": "box", "layout": "vertical",
                    "paddingStart": "14px", "paddingEnd": "14px",
                    "paddingTop": "8px", "paddingBottom": "4px",
                    "spacing": "none",
                    "contents": [
                        row("🏥 กลุ่มงาน", dept_main),
                        sep(),
                        row("📂 งาน", dept_sub),
                        sep(),
                        {
                            "type": "box", "layout": "horizontal", "margin": "sm",
                            "contents": [
                                {"type": "text", "text": "👤 ประเภท", "size": "xxs",
                                 "color": "#94A3B8", "flex": 3, "gravity": "center"},
                                {
                                    "type": "box", "layout": "vertical", "flex": 7,
                                    "contents": [{
                                        "type": "box", "layout": "vertical",
                                        "backgroundColor": "#1A2540",
                                        "cornerRadius": "6px",
                                        "paddingStart": "6px", "paddingEnd": "6px",
                                        "paddingTop": "2px", "paddingBottom": "2px",
                                        "contents": [{
                                            "type": "text", "text": emp_type or '-',
                                            "size": "xxs", "color": emp_color, "weight": "bold"
                                        }]
                                    }]
                                }
                            ]
                        },
                        sep(),
                        row("📱 บันทึกจาก", input_type, "#94A3B8"),
                    ]
                },
                {"type": "separator", "margin": "sm", "color": "#1E3A5F"},
                # ── Date / Time
                {
                    "type": "box", "layout": "horizontal", "paddingAll": "10px",
                    "contents": [
                        {
                            "type": "box", "layout": "vertical", "flex": 1,
                            "contents": [
                                {"type": "text", "text": "📅 วันที่",
                                 "size": "xxs", "color": "#64748B"},
                                {"type": "text",
                                 "text": f"{date_str} ({day_name})" if day_name else date_str,
                                 "size": "xs", "color": "#E2E8F0",
                                 "weight": "bold", "margin": "xs", "wrap": True}
                            ]
                        },
                        {"type": "separator", "color": "#1E3A5F"},
                        {
                            "type": "box", "layout": "vertical",
                            "flex": 1, "paddingStart": "10px",
                            "contents": [
                                {"type": "text", "text": "🕐 เวลา",
                                 "size": "xxs", "color": "#64748B"},
                                {"type": "text", "text": time_str,
                                 "size": "lg", "color": time_color,
                                 "weight": "bold", "margin": "xs"}
                            ]
                        }
                    ]
                },
                # ── Footer
                {
                    "type": "box", "layout": "horizontal",
                    "backgroundColor": "#060E1C", "paddingAll": "8px",
                    "contents": [
                        {
                            "type": "box", "layout": "vertical",
                            "cornerRadius": "50px",
                            "width": "20px", "height": "20px",
                            "flex": 0,
                            "contents": [{
                                "type": "image", "url": logo_url,
                                "size": "full", "aspectMode": "cover",
                                "aspectRatio": "1:1"
                            }]
                        },
                        {"type": "text", "text": hosp, "size": "xxs",
                         "color": "#475569", "gravity": "center", "margin": "sm"},
                        {"type": "filler"},
                        {"type": "text", "text": "MOPH Alert", "size": "xxs",
                         "color": "#334155", "gravity": "center"}
                    ]
                }
            ]
        }
    }

    alt_text = f"{icon} {label} - {name} {time_str}"
    return [{
        "type": "flex", "altText": alt_text,
        "contents": bubble
    }]


def send_moph_alert(client_key, secret_key, scan_row):
    """Send via MOPH Alert — headers และ JSON encoding ตรงกับ PHP fracture"""
    import json as _json
    api_cfg   = get_api_config()
    api_url   = api_cfg.get('moph_api_url') or api_cfg.get('api_url',
                    'https://morpromt2f.moph.go.th/api/notify/send?messages=yes')
    hosp_name = api_cfg.get('hospital_name', '')
    hosp_logo = api_cfg.get('hospital_logo', '')

    scan_id     = scan_row.get('ID', 0)
    person_id   = scan_row.get('PERSON_ID', 0)
    person_name = (scan_row.get('HR_FULLNAME') or '').strip()
    label, _    = _scan_label(scan_row)
    dt          = scan_row.get('SCAN_DATE_TIME')
    dt_str      = dt.strftime('%Y-%m-%d %H:%M:%S') if hasattr(dt, 'strftime') else str(dt)

    messages = build_flex_message(scan_row, hosp_name, hosp_logo)
    # encode ด้วย ensure_ascii=False เหมือน PHP JSON_UNESCAPED_UNICODE
    body = _json.dumps({"messages": messages}, ensure_ascii=False)

    try:
        resp = requests.post(
            api_url,
            headers={
                'client-key':   client_key,
                'secret-key':   secret_key,
                'Content-Type': 'application/json; charset=UTF-8',
                'Accept':       'application/json',
            },
            data=body.encode('utf-8'),
            timeout=15
        )
        success      = resp.status_code == 200
        status       = 'success' if success else 'error'
        response_txt = resp.text[:500]
        http_code    = resp.status_code
    except requests.exceptions.ConnectionError as e:
        success, http_code, status = False, 0, 'error'
        response_txt = f'Connection error: {str(e)[:200]}'
    except requests.exceptions.Timeout:
        success, http_code, status = False, 0, 'error'
        response_txt = 'Timeout'
    except Exception as e:
        success, http_code, status = False, 0, 'error'
        response_txt = str(e)[:200]

    add_notify_log(scan_id, person_id, person_name, label, dt_str,
                   'MOPH_ALERT', status, http_code, response_txt)
    return success, http_code, response_txt


# ═══════════════════════════════════════════════════════════════
#  Unified process
# ═══════════════════════════════════════════════════════════════
def process_new_scan(scan_row, token_row):
    """Route to correct provider based on token_row.provider"""
    label, is_checkin = _scan_label(scan_row)
    is_checkout = not is_checkin

    if is_checkin  and not token_row.get('notify_checkin', 1):
        return False, 'skipped'
    if is_checkout and not token_row.get('notify_checkout', 1):
        return False, 'skipped'

    provider = (token_row.get('provider') or 'LINE_NOTIFY').upper()

    if provider == 'LINE_NOTIFY':
        line_token = (token_row.get('line_token') or token_row.get('token') or '').strip()
        if not line_token:
            return False, 'no_token'
        success, code, resp = send_line_notify(line_token, scan_row)
        return success, resp

    elif provider == 'MOPH_ALERT':
        client_key = (token_row.get('client_key') or '').strip()
        secret_key = (token_row.get('secret_key') or '').strip()
        if not client_key or not secret_key:
            return False, 'no_keys'
        success, code, resp = send_moph_alert(client_key, secret_key, scan_row)
        return success, resp

    return False, f'unknown_provider:{provider}'
