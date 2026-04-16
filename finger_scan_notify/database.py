import sqlite3
import os
import mysql.connector
from mysql.connector import Error

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'app_config.db')

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # ── db_config ─────────────────────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS db_config (
        id INTEGER PRIMARY KEY,
        host TEXT DEFAULT '192.168.1.250',
        port INTEGER DEFAULT 3306,
        username TEXT DEFAULT 'root',
        password TEXT DEFAULT '',
        database_name TEXT DEFAULT 'hosoffice',
        table_name TEXT DEFAULT 'fingle_scan',
        poll_interval INTEGER DEFAULT 10,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    # ── api_config (MOPH Alert settings) ─────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS api_config (
        id INTEGER PRIMARY KEY,
        moph_api_url TEXT DEFAULT 'https://morpromt2f.moph.go.th/api/notify/send?messages=yes',
        hospital_name TEXT DEFAULT 'โรงพยาบาลเชียงกลาง',
        hospital_logo TEXT DEFAULT 'https://morpromt2c.moph.go.th/image/image_3771a3e8-57d0-4fe0-b0f8-3c97427eb201.png',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    # ── person_tokens — รองรับทั้ง MOPH Alert + Line Notify ──
    # provider: 'MOPH_ALERT' | 'LINE_NOTIFY'
    c.execute('''CREATE TABLE IF NOT EXISTS person_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        person_id INTEGER NOT NULL UNIQUE,
        person_name TEXT,
        provider TEXT DEFAULT 'LINE_NOTIFY',
        line_token TEXT,
        client_key TEXT,
        secret_key TEXT,
        department TEXT,
        notify_checkin INTEGER DEFAULT 1,
        notify_checkout INTEGER DEFAULT 1,
        active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    # ── notify_logs ───────────────────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS notify_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scan_id INTEGER,
        person_id INTEGER,
        person_name TEXT,
        scan_type TEXT,
        scan_datetime TEXT,
        provider TEXT,
        status TEXT,
        http_code INTEGER,
        response TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    # ── monitor_state ─────────────────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS monitor_state (
        id INTEGER PRIMARY KEY,
        last_scan_id INTEGER DEFAULT 0,
        last_checked TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    # ── defaults ──────────────────────────────────────────────
    c.execute("INSERT OR IGNORE INTO db_config (id) VALUES (1)")
    c.execute("INSERT OR IGNORE INTO api_config (id) VALUES (1)")
    c.execute("INSERT OR IGNORE INTO monitor_state (id, last_scan_id) VALUES (1, 0)")

    # ── Migration: ถ้า person_tokens เดิมมี 'token' column ──
    existing_cols = [row[1] for row in c.execute("PRAGMA table_info(person_tokens)").fetchall()]
    if 'token' in existing_cols and 'line_token' not in existing_cols:
        try:
            c.execute("ALTER TABLE person_tokens ADD COLUMN line_token TEXT")
            c.execute("ALTER TABLE person_tokens ADD COLUMN provider TEXT DEFAULT 'LINE_NOTIFY'")
            c.execute("ALTER TABLE person_tokens ADD COLUMN client_key TEXT")
            c.execute("ALTER TABLE person_tokens ADD COLUMN secret_key TEXT")
            # copy old token → line_token
            c.execute("UPDATE person_tokens SET line_token = token, provider = 'LINE_NOTIFY'")
        except Exception:
            pass

    # Migration: add provider if missing
    if 'provider' not in existing_cols:
        try:
            c.execute("ALTER TABLE person_tokens ADD COLUMN provider TEXT DEFAULT 'LINE_NOTIFY'")
            c.execute("ALTER TABLE person_tokens ADD COLUMN line_token TEXT")
            c.execute("ALTER TABLE person_tokens ADD COLUMN client_key TEXT")
            c.execute("ALTER TABLE person_tokens ADD COLUMN secret_key TEXT")
        except Exception:
            pass

    # Migration: api_config rename column
    api_cols = [row[1] for row in c.execute("PRAGMA table_info(api_config)").fetchall()]
    if 'api_url' in api_cols and 'moph_api_url' not in api_cols:
        try:
            c.execute("ALTER TABLE api_config ADD COLUMN moph_api_url TEXT")
            c.execute("UPDATE api_config SET moph_api_url = api_url")
        except Exception:
            pass

    # Migration: notify_logs add provider column
    log_cols = [row[1] for row in c.execute("PRAGMA table_info(notify_logs)").fetchall()]
    if 'provider' not in log_cols:
        try:
            c.execute("ALTER TABLE notify_logs ADD COLUMN provider TEXT")
        except Exception:
            pass

    conn.commit()
    conn.close()

# ── SQLite helpers ────────────────────────────────────────────
def get_sqlite_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ── DB Config ─────────────────────────────────────────────────
def get_db_config():
    conn = get_sqlite_conn()
    row = conn.execute("SELECT * FROM db_config WHERE id=1").fetchone()
    conn.close()
    return dict(row) if row else {}

def save_db_config(host, port, username, password, database_name, table_name, poll_interval):
    conn = get_sqlite_conn()
    conn.execute("""UPDATE db_config SET host=?,port=?,username=?,password=?,
                    database_name=?,table_name=?,poll_interval=?,updated_at=CURRENT_TIMESTAMP
                    WHERE id=1""",
                 (host, int(port), username, password, database_name, table_name, int(poll_interval)))
    conn.commit(); conn.close()

# ── API Config ────────────────────────────────────────────────
def get_api_config():
    conn = get_sqlite_conn()
    row = conn.execute("SELECT * FROM api_config WHERE id=1").fetchone()
    conn.close()
    return dict(row) if row else {}

def save_api_config(moph_api_url, hospital_name, hospital_logo):
    conn = get_sqlite_conn()
    conn.execute("""UPDATE api_config SET moph_api_url=?,hospital_name=?,hospital_logo=?,
                    updated_at=CURRENT_TIMESTAMP WHERE id=1""",
                 (moph_api_url, hospital_name, hospital_logo))
    conn.commit(); conn.close()

# ── Token CRUD ────────────────────────────────────────────────
def get_all_tokens():
    conn = get_sqlite_conn()
    rows = conn.execute("SELECT * FROM person_tokens ORDER BY person_name").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_token_by_person_id(person_id):
    conn = get_sqlite_conn()
    row = conn.execute("SELECT * FROM person_tokens WHERE person_id=? AND active=1", (person_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def save_token(person_id, person_name, provider, line_token, client_key, secret_key,
               department, notify_checkin, notify_checkout):
    conn = get_sqlite_conn()
    conn.execute("""INSERT INTO person_tokens
                    (person_id,person_name,provider,line_token,client_key,secret_key,
                     department,notify_checkin,notify_checkout)
                    VALUES (?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(person_id) DO UPDATE SET
                        person_name=excluded.person_name,
                        provider=excluded.provider,
                        line_token=excluded.line_token,
                        client_key=excluded.client_key,
                        secret_key=excluded.secret_key,
                        department=excluded.department,
                        notify_checkin=excluded.notify_checkin,
                        notify_checkout=excluded.notify_checkout,
                        updated_at=CURRENT_TIMESTAMP""",
                 (int(person_id), person_name, provider, line_token or '', client_key or '',
                  secret_key or '', department, int(notify_checkin), int(notify_checkout)))
    conn.commit(); conn.close()

def delete_token(token_id):
    conn = get_sqlite_conn()
    conn.execute("DELETE FROM person_tokens WHERE id=?", (token_id,))
    conn.commit(); conn.close()

def toggle_token(token_id, active):
    conn = get_sqlite_conn()
    conn.execute("UPDATE person_tokens SET active=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                 (active, token_id))
    conn.commit(); conn.close()

# ── Monitor state ─────────────────────────────────────────────
def get_last_scan_id():
    conn = get_sqlite_conn()
    row = conn.execute("SELECT last_scan_id FROM monitor_state WHERE id=1").fetchone()
    conn.close()
    return row['last_scan_id'] if row else 0

def update_last_scan_id(scan_id):
    conn = get_sqlite_conn()
    conn.execute("UPDATE monitor_state SET last_scan_id=?,last_checked=CURRENT_TIMESTAMP WHERE id=1", (scan_id,))
    conn.commit(); conn.close()

# ── Notify logs ───────────────────────────────────────────────
def add_notify_log(scan_id, person_id, person_name, scan_type, scan_datetime,
                   provider, status, http_code, response):
    conn = get_sqlite_conn()
    conn.execute("""INSERT INTO notify_logs
                    (scan_id,person_id,person_name,scan_type,scan_datetime,provider,status,http_code,response)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                 (scan_id, person_id, person_name, scan_type, scan_datetime,
                  provider, status, http_code, response))
    conn.commit(); conn.close()

def get_notify_logs(limit=300):
    conn = get_sqlite_conn()
    rows = conn.execute("SELECT * FROM notify_logs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ── MySQL helpers ─────────────────────────────────────────────
def get_mysql_connection():
    cfg = get_db_config()
    if not cfg: return None
    try:
        return mysql.connector.connect(
            host=cfg['host'], port=int(cfg['port']),
            user=cfg['username'], password=cfg['password'],
            database=cfg['database_name'],
            connection_timeout=10, charset='utf8mb4')
    except Error:
        return None

def test_mysql_connection(host, port, username, password, database_name):
    try:
        c = mysql.connector.connect(host=host, port=int(port), user=username,
                                    password=password, database=database_name,
                                    connection_timeout=10, charset='utf8mb4')
        c.close()
        return True, "เชื่อมต่อสำเร็จ ✅"
    except Error as e:
        return False, str(e)

def _tbl():
    return get_db_config().get('table_name', 'fingle_scan')

def get_recent_scans_from_mysql(limit=100):
    conn = get_mysql_connection()
    if not conn: return []
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(f"""SELECT ID,PERSON_ID,SCAN_DATE_TIME,HR_FULLNAME,HR_POSITION_NAME,
                               HR_DEP_NAME,HR_DEP_SUB_NAME,HR_PERSON_TYPE_NAME,SCAN_TYPE,
                               DAY_TYPE_NAME,ISINPUT,ISCONFIRM
                        FROM `{_tbl()}` ORDER BY ID DESC LIMIT %s""", (limit,))
        rows = cur.fetchall(); cur.close(); conn.close()
        return rows
    except Exception:
        return []

def get_new_scans_from_mysql(last_id):
    conn = get_mysql_connection()
    if not conn: return []
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(f"""SELECT ID,PERSON_ID,SCAN_DATE_TIME,HR_FULLNAME,HR_POSITION_NAME,
                               HR_DEP_NAME,HR_DEP_SUB_NAME,HR_PERSON_TYPE_NAME,SCAN_TYPE,
                               DAY_TYPE_NAME,ISINPUT,ISCONFIRM
                        FROM `{_tbl()}` WHERE ID > %s ORDER BY ID ASC""", (last_id,))
        rows = cur.fetchall(); cur.close(); conn.close()
        return rows
    except Exception:
        return []

def get_max_scan_id():
    conn = get_mysql_connection()
    if not conn: return 0
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT COALESCE(MAX(ID),0) FROM `{_tbl()}`")
        row = cur.fetchone(); cur.close(); conn.close()
        return row[0] if row else 0
    except Exception:
        return 0

def get_today_stats():
    conn = get_mysql_connection()
    if not conn: return {}
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(f"""SELECT
            COUNT(DISTINCT PERSON_ID) as total_person,
            COUNT(*) as total_scan,
            SUM(CASE WHEN SCAN_TYPE IN ('0','1','2','3') THEN 1 ELSE 0 END) as checkin,
            SUM(CASE WHEN SCAN_TYPE IN ('4','5') THEN 1 ELSE 0 END) as checkout
            FROM `{_tbl()}` WHERE DATE(SCAN_DATE_TIME)=CURDATE()""")
        stats = cur.fetchone() or {}
        cur.execute(f"""SELECT HOUR(SCAN_DATE_TIME) as hr, COUNT(*) as cnt
            FROM `{_tbl()}` WHERE DATE(SCAN_DATE_TIME)=CURDATE()
            GROUP BY HOUR(SCAN_DATE_TIME) ORDER BY hr""")
        hourly = cur.fetchall()
        cur.execute(f"""SELECT HR_DEP_NAME, COUNT(*) as cnt
            FROM `{_tbl()}` WHERE DATE(SCAN_DATE_TIME)=CURDATE()
            GROUP BY HR_DEP_NAME ORDER BY cnt DESC LIMIT 10""")
        dept = cur.fetchall()
        cur.execute(f"""SELECT DATE(SCAN_DATE_TIME) as d, COUNT(*) as cnt
            FROM `{_tbl()}` WHERE SCAN_DATE_TIME >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
            GROUP BY DATE(SCAN_DATE_TIME) ORDER BY d""")
        trend = cur.fetchall()
        for row in trend:
            if hasattr(row.get('d'), 'strftime'):
                row['d'] = row['d'].strftime('%Y-%m-%d')
        cur.close(); conn.close()
        return {'stats': stats, 'hourly': hourly, 'dept': dept, 'trend': trend}
    except Exception:
        return {}
