# Clothify Marketplace — FAQ & Policy Knowledge Base

เอกสารฐานความรู้ตั้งต้นสำหรับ **FAQ Agent** (Migrated จาก `backend/app/services/ai_service.py`)

> หมายเหตุ: หัวข้อที่มีป้าย `[PLACEHOLDER]` เป็นโครงสร้างที่รอทีมธุรกิจยืนยันรายละเอียดเพิ่มเติมในภายหลัง Agent ต้องไม่แต่งตัวเลขหรือเงื่อนไขที่ไม่ได้ระบุในเอกสารนี้

---

## Warranty Policy (นโยบายการรับประกันสินค้า)
Keywords: warranty, claim, defect, broken, damaged, torn, รับประกัน, เคลม, ชำรุด, เสียหาย, ตำหนิ, สินค้ามีปัญหา

Products are eligible for warranty claims within 30 days of delivery. Claims require proof of purchase and clear evidence of manufacturing defects.

- สินค้ามีสิทธิ์ยื่นเคลมการรับประกันภายใน **30 วันหลังได้รับสินค้า**
- ต้องแนบ **หลักฐานการสั่งซื้อ** และ **หลักฐานที่ชัดเจนของข้อบกพร่องจากการผลิต (manufacturing defect)**

---

## Refund Policy (นโยบายการคืนเงินและการคืนสินค้า)
Keywords: refund, return, money back, claim approval, คืนเงิน, คืนสินค้า, ขอเงินคืน, อนุมัติเคลม

Refunds are processed only after the seller approves the claim. AI recommendations are advisory and do not execute refunds directly.

- การคืนเงินจะดำเนินการ **หลังจากผู้ขาย (Seller) อนุมัติคำขอเคลมแล้วเท่านั้น**
- คำแนะนำจาก AI เป็นเพียงข้อมูลประกอบการพิจารณา (advisory) และ **ไม่สามารถดำเนินการคืนเงินโดยตรงได้**

---

## Shipping Policy (นโยบายการจัดส่งและการติดตามพัสดุ)
Keywords: shipping, delivery, track, tracking, delay, courier, จัดส่ง, ส่งของ, กี่วัน, พัสดุ, ติดตาม, ล่าช้า

Standard shipping takes 3-5 business days. If tracking shows no update for more than 48 hours, a logistics ticket is automatically created.

- การจัดส่งมาตรฐานใช้เวลา **3-5 วันทำการ**
- หากสถานะพัสดุไม่มีการอัปเดตเกิน **48 ชั่วโมง** ระบบจะสร้าง **Logistics Support Ticket** ให้อัตโนมัติ

> `[PLACEHOLDER]` ค่าจัดส่ง (shipping fee) และพื้นที่จัดส่งพิเศษ — รอยืนยันอัตราค่าบริการจากทีมปฏิบัติการ

---

## Registration & Account (การสมัครสมาชิกและบัญชีผู้ใช้)
Keywords: register, sign up, account, login, sign in, seller, studio, สมัครสมาชิก, สมัคร, บัญชี, เข้าสู่ระบบ, เปิดร้าน

- ลูกค้าสามารถสมัครสมาชิกและเข้าสู่ระบบด้วยอีเมลและรหัสผ่านผ่านหน้า **Register / Sign In**
- บัญชีเดียวกันสามารถเปิดร้าน **Seller Studio** ได้ผ่านขั้นตอนสมัครเป็นผู้ขาย (กำหนดชื่อร้านที่ยังไม่ซ้ำ)

> `[PLACEHOLDER]` นโยบายการลืมรหัสผ่าน (password reset) และการลบบัญชี — รอยืนยันขั้นตอนจากทีมผลิตภัณฑ์

---

## Ordering & Sizing (การสั่งซื้อและการเลือกไซซ์)
Keywords: order process, how to order, cart, bag, checkout, size, variant, วิธีสั่งซื้อ, สั่งซื้ออย่างไร, ตะกร้า, ไซซ์, ขนาด

- เลือกสินค้าและ **ไซซ์/variant** ที่ต้องการจากหน้ารายละเอียดสินค้า แล้วกดเพิ่มลงใน **Shopping Bag**
- สต็อกที่จำหน่ายจริงอ้างอิงจากจำนวนคงเหลือระดับ variant (`Stock.available_quantity`) เท่านั้น
- เมื่อสร้างคำสั่งซื้อ ระบบจะตัดสต็อกระดับ variant ทันทีเพื่อป้องกันการสั่งเกินจำนวน

> `[PLACEHOLDER]` ตารางไซซ์ (Size Guide) มาตรฐานของแต่ละหมวดหมู่ — รอยืนยันจากแต่ละร้านค้า/atelier

---

## Payment & Slip Verification (การชำระเงินและการตรวจสอบสลิป)
Keywords: payment, pay, slip, transfer, bank, promptpay, ชำระเงิน, จ่ายเงิน, โอนเงิน, สลิป, ตรวจสลิป

- คำสั่งซื้อที่สร้างใหม่จะอยู่ในสถานะ `PENDING_PAYMENT` จนกว่าการชำระเงินจะได้รับการยืนยันเป็น `PAID`
- กรณีอัปโหลดหลักฐานการโอนเงิน (สลิป) ระบบจะบันทึกเป็นสถานะ `UPLOADED` เพื่อรอการตรวจสอบยอดเงินและบัญชีปลายทางก่อนยืนยัน

> `[PLACEHOLDER]` ช่องทางการชำระเงินจริง (Payment Gateway / บัญชีธนาคารปลายทางทางการ) และกำหนดเวลาชำระเงินก่อนหมดอายุ — รอยืนยันจากทีมการเงิน

---

## Cancellation Policy (นโยบายการยกเลิกคำสั่งซื้อ)
Keywords: cancel, cancellation, ยกเลิก, ยกเลิกออเดอร์, ยกเลิกคำสั่งซื้อ

- ลูกค้าสามารถยกเลิกได้เฉพาะคำสั่งซื้อที่อยู่ในสถานะ `PENDING_PAYMENT` (ยังไม่ชำระเงินและยังไม่จัดส่ง)
- เมื่อยกเลิกสำเร็จ ระบบจะคืนจำนวนสต็อกระดับ variant กลับเข้าระบบอัตโนมัติ
- คำสั่งซื้อที่ชำระเงินแล้ว (`PAID`) หรือเริ่มจัดส่งแล้วไม่สามารถกดยกเลิกด้วยตนเองได้ กรุณาติดต่อฝ่ายสนับสนุนหรือยื่นเคลมตามเงื่อนไข

> `[PLACEHOLDER]` ขั้นตอนการขอยกเลิกกรณีฉุกเฉินหลังชำระเงินแล้วแต่ยังไม่จัดส่ง — รอยืนยันจากทีมปฏิบัติการ
