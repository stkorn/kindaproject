# ADR-007: ส่ง reference data จาก config เข้า dbt

- สถานะ: Accepted
- วันที่: 2026-11-08

## บริบท
`fct_orders` (ADR-006) ต้องใช้ `gp_rate` ของแต่ละช่องทาง และ mart อื่นต้องใช้ `royalty_rate`, ข้อมูลสาขา และต้นทุนเมนู
ค่าทั้งหมดนี้อยู่ใน `config/business.yaml` ซึ่ง generator ใช้อยู่แล้ว แต่ dbt อ่าน YAML เป็นตารางไม่ได้

ถ้าค่าเดียวกันอยู่สองที่ แล้วแก้ที่เดียว ตัวเลขจะไม่ตรงกันโดยไม่มีอะไรเตือน
เช่น `royalty_rate` ใน dbt ไม่ตรงกับสัญญาที่แก้ใน config จะทำให้เรียกเก็บเงินแฟรนไชส์ผิด ซึ่งกระทบเงินของบริษัทอื่น

## ทางเลือก
1. **dbt seed (CSV เขียนมือ)**: เป็นวิธีมาตรฐานของ dbt แต่ค่าอยู่สองที่
2. **generator export config เป็นไฟล์ที่ dbt อ่านได้**: `business.yaml` เป็นต้นทางเดียว แต่ต้องเขียนโค้ดเพิ่มและมีขั้นตอนก่อน `dbt build`
3. **`vars:` ใน `dbt_project.yml`**: ค่าอยู่สองที่เช่นกัน และใช้ join แบบตารางไม่ได้

## ตัดสินใจ
เลือก **2**
- export ตอน `make generate` พร้อมกับบิล คำสั่งเดียวทำให้ `data/` ครบ
- เขียนเป็น `data/reference/<entity>.parquet` ไฟล์เดียวต่อ entity ไม่แบ่ง partition
- dbt อ่านผ่าน source `reference` ด้วย `external_location` แบบเดียวกับ bronze
- เขียนทับทั้งไฟล์ทุกครั้ง ผลเหมือนเดิมเมื่อ config ไม่เปลี่ยน

| ไฟล์ | คอลัมน์ | หนึ่งแถว |
|---|---|---|
| `franchisees` | `franchisee_id`, `franchisee_name`, `royalty_rate` | แฟรนไชส์หนึ่งราย |
| `cities` | `city_id`, `city_name`, `region` | เมืองหนึ่งเมือง |
| `branches` | `branch_id`, `branch_name`, `city_id`, `franchisee_id` | สาขาหนึ่งสาขา |
| `branch_channels` | `branch_id`, `channel_id` | สาขาหนึ่งเปิดช่องทางหนึ่ง (bridge, PK คู่) |
| `channels` | `channel_id`, `channel_name`, `gp_rate`, `settlement_type`, `settlement_days`, `settlement_weekday` | ช่องทางหนึ่ง |
| `menu` | `menu_id`, `menu_name`, `price_incl_vat_thb`, `cost_thb` | เมนูหนึ่งรายการ |

กติกาการแปลงจาก YAML:
- **id เป็น string** ตรงกับที่ bronze อ้างถึง เพื่อให้ join ได้โดยไม่ต้องแปลง
- **อัตราเป็น `decimal(5,4)` และเงินเป็น `decimal(10,2)`** เพราะต้องคูณกับเงิน (ADR-004, ADR-006)
- **object เดียวแบนเป็นคอลัมน์ที่มีคำนำหน้า**: `settlement` กลายเป็น `settlement_type`, `settlement_days` และ `settlement_weekday` โดยคอลัมน์ที่ไม่เกี่ยวกับ type นั้นเป็น null
- **list แยกเป็นตาราง**: `branches[].channels` กลายเป็น `branch_channels` แทนที่จะเป็นคอลัมน์ `channel_1`, `channel_2` (repeating group, ADR-003)
- ไม่ใช้รหัสแบบ `d1`/`w1` ใน settlement เพราะ `weekly` หมายถึงวันโอนในสัปดาห์ ไม่ใช่ระยะเวลา และต้องแกะข้อความทุกครั้งที่ใช้ใน SQL

**ไม่ export**:
- `normal_daily_bills`: เป็นพารามิเตอร์ของการจำลอง ไม่ใช่ข้อเท็จจริงทางธุรกิจ
- `seasonality`: ใช้เฉพาะ generator
- `closed`: กฎ `public_holiday` ต้องใช้ library `holidays` ซึ่ง dbt คำนวณเองไม่ได้

## ผลที่ตามมา
- แก้ค่าที่ `business.yaml` ที่เดียว แล้ว `make generate` กับ `dbt build` ได้ตัวเลขตรงกันทุกชั้น
- แก้ reference data ต้อง generate บิลใหม่ทั้งปีด้วย แต่ใช้เวลาราว 7 วินาทีและได้บิลเดิมทุกใบ จึงไม่เป็นปัญหา
- `accepted_values` ของ `channel_id` ใน staging เปลี่ยนเป็น `relationships` ไปที่ dimension ได้ เพิ่มช่องทางแล้วไม่ต้องแก้ test
- test ใหม่ที่ทำได้:
  - PK ไม่ซ้ำทุกตาราง (`branch_channels` ใช้คู่ `(branch_id, channel_id)`)
  - FK จาก `branches` ไป `cities` และ `franchisees`, จาก `branch_channels` ไป `branches` และ `channels`
  - บิลทุกใบมาจากช่องทางที่สาขานั้นเปิดอยู่: `(branch_id, channel_id)` ของบิลต้องมีใน `branch_channels`
- **คำถามเปิด**: `cost` ใน config รวม VAT หรือไม่ ต้องตัดสินใจก่อนทำ P&L แล้วตั้งชื่อคอลัมน์ให้บอกชัด

**ทบทวนเมื่อ**: ต้องการ test "ไม่มีบิลในวันที่ร้านปิด" (export ปฏิทินวันปิดที่คำนวณแล้ว เช่น `branch_closed_days`),
ราคาหรืออัตราเปลี่ยนกลางปีจนต้องเก็บประวัติ (SCD type 2), หรือ reference data มาจากระบบ master data จริงแทน YAML
