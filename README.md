# 🏥 Health Quest: What's the Matter?
**บอร์ดเกมเดินหมากภาษาอังกฤษ ชั้นมัธยมศึกษาปีที่ 3 (Real-time Multiplayer)**

## สาระการเรียนรู้ที่ครอบคลุม
1. **คำศัพท์อาการเจ็บป่วย (12 คำ):** `headache`, `stomachache`, `toothache`, `backache`, `earache`, `fever`, `cough`, `sore throat`, `runny nose`, `cold`, `dizzy`, `rash`
2. **โครงสร้างประโยคและสำนวนภาษา:**
   - การถามอาการ: `What's the matter (with you)?` / `What's wrong (with you)?` / `Are you okay?`
   - การบอกอาการ: `Subject + have / has + a(n) + [symptom].` และ `Subject + feel / feels + [adjective].`
3. **หน้าที่ทางภาษา (Language Functions):** การถามไถ่และแสดงความห่วงใยเมื่อผู้อื่นไม่สบาย และการบอกอาการเจ็บป่วยของตนเองและผู้อื่น

## ฟีเจอร์หลัก
- **Real-time Multiplayer:** สร้างห้องด้วยรหัส 4 หลัก เข้าร่วมได้สูงสุด **6 คน** (มีโหมดครูผู้ชมเพื่อเปิดให้เด็กเข้าเล่นได้ครบ 6 คน)
- **จับเวลา 30 นาที (ปรับได้):** พร้อมช่วง **🔥 Fever Time (5 นาทีสุดท้าย)** คะแนน `+` และ `-` คูณ 2 เท่าทุกช่อง!
- **กระดานวงรอบ 24 ช่อง:** Symptom Check, Grammar Clinic (เลือกตอบ + เรียงประโยค), Doctor's Chat, Pharmacy Card (การ์ดสุ่มพลิกเกม), Emergency Duel (ดวลตอบไวพร้อมกันทั้งห้อง), Quarantine, Vitamin Station, Virus Trap และ Final Checkup
- **เสียงเอฟเฟกต์ + เสียงอ่านภาษาอังกฤษ (TTS):** ช่วยฝึกการออกเสียงคำศัพท์และประโยค
- **สรุปผลการเรียนรู้ท้ายเกม:** โพเดียมผู้ชนะ รางวัลพิเศษ และรายการคำถามที่ตอบผิดบ่อยเพื่อทบทวนหน้าชั้นเรียน

## วิธีเปิดใช้งาน
1. **ดับเบิลคลิกไฟล์ `start_game.bat`** (Windows)
   - หรือรันผ่าน Terminal:
     ```powershell
     .\.venv\Scripts\python.exe -m uvicorn server.main:app --host 0.0.0.0 --port 8000
     ```
2. เปิดเบราว์เซอร์ไปที่ `http://localhost:8000`
3. หากเล่นในห้องเรียนผ่าน **Wi-Fi วงเดียวกัน** ให้นักเรียนเข้าตามลิงก์ IP ที่แสดงบนหน้าจอห้องรอ (เช่น `http://192.168.x.x:8000/?room=XXXX`)
