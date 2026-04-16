# 🏥 Finger Scan Notify — โรงพยาบาลเชียงกลาง

ระบบแจ้งเตือนการสแกนเข้า-ออกงานผ่าน **MOPH Alert API**  
อ้างอิงจากตาราง `fingle_scan` ในฐานข้อมูล `hosoffice`

---

## ⚙️ การติดตั้ง

### ความต้องการระบบ
- Python 3.8+
- เข้าถึงฐานข้อมูล MariaDB/MySQL (`hosoffice`)
- Token จาก MOPH Alert (ของแต่ละบุคคล)

### ติดตั้ง dependencies
```bash
pip3 install -r requirements.txt
```

### เริ่มต้นใช้งาน
```bash
# วิธีที่ 1: รัน script
bash run.sh

# วิธีที่ 2: รันตรง
python3 app.py
```

เปิด Browser ที่: **http://localhost:5050**

---

## 📋 โครงสร้างตาราง fingle_scan (hosoffice)

| Column | ประเภท | คำอธิบาย |
|--------|--------|-----------|
| `ID` | INT | Primary Key (ใช้ track record ใหม่) |
| `PERSON_ID` | INT | รหัสบุคลากร (match กับ Token) |
| `SCAN_DATE_TIME` | DATETIME | วันเวลาที่สแกน |
| `HR_FULLNAME` | VARCHAR | ชื่อ-สกุลผู้สแกน |
| `SCAN_TYPE` | VARCHAR | `0-3` = เข้างาน, `4-5` = ออกงาน |
| `HR_POSITION_NAME` | VARCHAR | ตำแหน่ง |
| `HR_DEP_NAME` | VARCHAR | กลุ่มงาน |
| `HR_DEP_SUB_NAME` | VARCHAR | งานย่อย |
| `ISINPUT` | VARCHAR | วิธีบันทึก (FACESCAN ฯลฯ) |

---

## 🔑 การตั้งค่า Token

1. ไปที่ **ตั้งค่า → จัดการ Token**
2. กด **เพิ่ม Token**
3. กรอก:
   - **Person ID** — PERSON_ID จากตาราง
   - **ชื่อ-สกุล** — เพื่อให้ระบุได้ง่าย
   - **MOPH Alert Token** — Token เฉพาะของบุคคลนั้น
   - เลือกว่าจะแจ้งเตือนเฉพาะ เข้างาน / ออกงาน / ทั้งคู่

---

## 🔗 MOPH Alert API

```
POST {API_URL}
Authorization: Bearer {TOKEN}
Content-Type: application/json

{
  "message": "🟢 เข้างาน\n👤 ชื่อ\n🕐 เวลา"
}
```

ตั้งค่า API URL ได้ที่ **ตั้งค่า → MOPH Alert API**

---

## 🔄 การทำงานของ Monitor

1. กด **▶ เริ่ม Monitor** บน Dashboard
2. ระบบจะ poll ฐานข้อมูลทุก N วินาที (default: 30 วินาที)
3. เมื่อพบ record ใหม่ → ค้นหา Token ของ PERSON_ID นั้น
4. ถ้ามี Token → ส่ง MOPH Alert ทันที
5. บันทึก log ทุกครั้งที่ส่ง

---

## 📁 โครงสร้างไฟล์

```
finger_scan_notify/
├── app.py              # Flask main application
├── database.py         # DB functions (MySQL + SQLite)
├── notifier.py         # MOPH Alert API sender
├── requirements.txt
├── run.sh              # Startup script
├── templates/
│   ├── base.html       # Base layout + sidebar
│   ├── dashboard.html  # Main dashboard
│   ├── config_database.html
│   ├── config_api.html
│   ├── config_tokens.html
│   └── logs.html
└── data/
    └── app_config.db   # SQLite (สร้างอัตโนมัติ)
```

---

## 💡 Tips

- **Reset Last ID**: หากต้องการให้ส่งแจ้งเตือนย้อนหลัง ให้กด Reset แล้วเริ่ม Monitor ใหม่
- **ทดสอบ Token**: กดปุ่ม 🔔 ข้างแต่ละ Token เพื่อทดสอบส่งข้อความ
- **Log**: ดูประวัติการส่งได้ที่หน้า "Log การแจ้งเตือน"

---

**พัฒนาโดย:** IT Department — โรงพยาบาลเชียงกลาง จ.น่าน
