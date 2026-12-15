# Deploy — รันทั้งระบบด้วย Docker และขึ้นเซิร์ฟเวอร์

> สถานะ: Phase 6 · การตัดสินใจที่เกี่ยวข้อง: [ADR-018](Decisions.md)

ระบบทั้งหมดเป็น **image เดียว** (`Dockerfile` ที่ root): React ที่ build แล้ว + FastAPI
เสิร์ฟผ่าน `api.server` — หน้าเว็บอยู่ที่ `/`, API อยู่ที่ `/api` (path เดียวกับตอน dev), เช็คสุขภาพที่ `/healthz`
ตอนเริ่ม container จะ: รัน `alembic upgrade head` → (ถ้า `UPI_SEED_DEMO=1`) โหลดองค์กร "Demo (ข้อมูลจำลอง)" ที่มีทั้ง 2 โดเมน → เปิดเซิร์ฟเวอร์

## 1. บนเครื่องตัวเอง

```bash
docker compose --profile app up -d --build
open http://localhost:8000
```

- port ผูกกับ `127.0.0.1` เท่านั้น เครื่องอื่นในวงแลนเข้าไม่ได้ จึงไม่บังคับรหัสผ่าน (`UPI_ALLOW_NO_LOGIN=1`)
- DB: migration รันด้วย owner (`upi`) แต่แอปต่อด้วย `upi_app` ซึ่ง **ไม่ใช่ superuser** (สร้างโดย `docker/db-init/01-app-role.sh`) → row-level security กรองข้อมูลข้ามองค์กรจริง
  - volume เดิมที่สร้างก่อน Phase 6 ยังไม่มี `upi_app` → ลบแล้วสร้างใหม่: `docker compose down -v`
- `docker compose up -d` (ไม่มี `--profile app`) ยังได้แค่ PostgreSQL เหมือนเดิม สำหรับพัฒนาแบบแก้โค้ดสด

## 2. เปิดจาก iPad ผ่านคอมตัวเอง + Tailscale (ตัวเลือกที่เลือกใช้ 2026-12-15)

แอปรันบนคอม (Windows) แล้ว iPad เข้าผ่าน Tailscale ซึ่งเป็นเครือข่ายส่วนตัวของบัญชีคุณเอง — ไม่ออกอินเทอร์เน็ตสาธารณะ
port ของแอปยังผูกกับ `127.0.0.1` เหมือนเดิม; `tailscale serve` เป็นตัวส่งต่อให้เฉพาะเครื่องในบัญชีเดียวกัน (มี HTTPS ให้ด้วย)

1. ติดตั้ง **Docker Desktop** (ใช้ WSL 2) และ **Git** บนคอม · ตั้ง Docker Desktop ให้ "Start when you sign in"
2. PowerShell:
   ```powershell
   git clone https://github.com/Matcha070/Process_intelligence.git
   cd Process_intelligence
   docker compose --profile app up -d --build      # ครั้งแรกใช้เวลาหลายนาที
   ```
   เปิด http://localhost:8000 บนคอมดูก่อนว่าขึ้น (มีองค์กร "Demo (ข้อมูลจำลอง)")
3. ติดตั้ง **Tailscale** บนคอมและบน iPad (App Store) แล้วล็อกอิน **บัญชีเดียวกัน** ทั้งสองเครื่อง
4. PowerShell บนคอม:
   ```powershell
   tailscale serve --bg 8000
   ```
   ครั้งแรก Tailscale อาจให้ลิงก์ไปเปิดใช้ HTTPS/Serve ในหน้า admin — กดตามนั้น แล้วรันคำสั่งเดิมอีกครั้ง
   คำสั่งจะแสดง URL แบบ `https://<ชื่อคอม>.<tailnet>.ts.net` → เปิดใน Safari บน iPad (ต้องเปิดแอป Tailscale บน iPad ให้เชื่อมต่ออยู่)
5. **ห้ามใช้ `tailscale funnel`** — คำสั่งนั้นเปิดให้คนทั้งอินเทอร์เน็ตเข้าได้ ซึ่งแอปยังไม่มี login จริง
6. อัปเดตโค้ดภายหลัง: `git pull` แล้ว `docker compose --profile app up -d --build` · ปิด: `docker compose --profile app down` (ข้อมูลยังอยู่) · เลิกแชร์: `tailscale serve reset`

หมายเหตุ: คอมต้องเปิดอยู่และไม่ sleep ตอนใช้จาก iPad; `restart: unless-stopped` ทำให้แอปกลับมาเองหลังรีบูต (เมื่อ Docker Desktop เปิด)
Typhoon key ใส่ในหน้าเว็บ แท็บ "ถาม AI" → ตั้งค่า AI ได้เลย (เก็บแบบเข้ารหัส key เข้ารหัสอยู่ใน volume `appdata`)

## 3. ขึ้นเซิร์ฟเวอร์สาธารณะ (ถ้าต้องการภายหลัง)

**ยังไม่มีระบบ login จริง** (เลือกองค์กรจาก header, ใครก็ใส่/ลบ Typhoon key ได้) ดังนั้นตัวที่ออกอินเทอร์เน็ต
**ต้องตั้งรหัสผ่านรวม** — เซิร์ฟเวอร์จะไม่ยอมเริ่มถ้าไม่ตั้ง (ยกเว้นตั้ง `UPI_ALLOW_NO_LOGIN=1` เอง ซึ่งห้ามทำบนเซิร์ฟเวอร์สาธารณะ)

| ตัวแปร | ค่า | หมายเหตุ |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://USER:PW@HOST:5432/DB` | role ที่**ไม่ใช่ superuser** (managed Postgres ส่วนใหญ่เป็นแบบนี้อยู่แล้ว); ถ้าได้ URL แบบ `postgres://` ให้เปลี่ยนหัวเป็น `postgresql+psycopg://` |
| `MIGRATION_DATABASE_URL` | (ไม่ต้องใส่ถ้าใช้ user เดียวกัน) | owner ของตาราง; RLS เป็นแบบ FORCE จึงกรอง owner ด้วย |
| `UPI_BASIC_AUTH_USER` / `UPI_BASIC_AUTH_PASSWORD` | ตั้งเอง | Safari บน iPad จะถามครั้งเดียวแล้วจำ |
| `UPI_SECRET_KEY` | Fernet key | เข้ารหัส Typhoon key ที่ใส่จากหน้าเว็บ — ต้องคงที่ข้าม deploy ไม่งั้นต้องใส่ key ใหม่ (สร้างด้วย `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`) |
| `UPI_SEED_DEMO` | `1` | โหลดข้อมูลจำลองถ้ายังไม่มี (รันซ้ำได้ ไม่ซ้ำข้อมูล) |
| `TYPHOON_API_KEY` | (ไม่บังคับ) | หรือใส่ในหน้าเว็บ แท็บ "ถาม AI" → ตั้งค่า AI |
| `PORT` | host ตั้งให้เอง | default 8000 |

ห้ามส่งรหัสผ่าน/API key ในแชตหรือ commit ลง repo — ใส่ในหน้า environment variables ของ host เท่านั้น

### ตัวเลือก host

| ตัวเลือก | เหมาะเมื่อ | ข้อควรรู้ |
|---|---|---|
| **Render** (Web Service จาก Dockerfile + Render Postgres) | อยากได้ URL `https://….onrender.com` เปิดจากที่ไหนก็ได้ | แพ็กฟรี: เว็บหลับหลังไม่มีคนใช้ ~15 นาที (ตื่นช้า ~1 นาที), RAM 512 MB อาจไม่พอสำหรับ PM4Py/Simulation, **Postgres ฟรีหมดอายุใน 30 วัน** — ใช้โชว์ได้ แต่ถ้าใช้ยาวควรเป็นแพ็กเสียเงิน |
| **เครื่องตัวเอง + Tailscale** | ใช้คนเดียว อยากให้เป็นส่วนตัวที่สุด | ดูหัวข้อ 2 — ไม่ต้องตั้งรหัสผ่านเพราะไม่ออกอินเทอร์เน็ตสาธารณะ แต่คอมต้องเปิดอยู่ |
| Fly.io / Railway / VPS | ต้องการเครื่องที่ไม่หลับ | มีค่าใช้จ่ายรายเดือน; ใช้ image เดียวกันและตัวแปรชุดเดียวกัน |

## 4. CI

`.github/workflows/ci.yml` รันทุก push และ PR: `ruff check` + `ruff format --check`, ตรวจว่า `backend/core` ไม่มีชื่อโดเมน (กฎ R1),
`pytest` กับ PostgreSQL 16 จริง (API test สลับเป็น role ที่ไม่ใช่ superuser เอง), build frontend, และ build Docker image
