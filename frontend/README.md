# Frontend (React + Vite + React Flow)

หน้าเว็บ Phase 2: อัปโหลด CSV + เลือก field mapping → ดูผลตรวจคุณภาพข้อมูล → Process Map → ตาราง Variant

```bash
# 1) DB + migration (จาก root)
docker compose up -d && alembic upgrade head
# 2) API (โหมด dev อ่าน org จาก header X-Organization-Id)
cd backend && DATABASE_URL=... UPI_AUTH_MODE=dev uvicorn api.main:app --reload
# 3) เว็บ
cd frontend && npm install && npm run dev     # http://localhost:5173
```

ลองด้วย `datasets/ecommerce/orders_events.csv`: กด "+ องค์กร" → "+ กระบวนการใหม่จาก template" (Order-to-Delivery) → เลือกไฟล์ → "นำเข้าข้อมูล"

`npm run build` ตรวจ type + build ไป `dist/`. ตัวแปร `UPI_API_URL` เปลี่ยนปลายทาง proxy ได้
