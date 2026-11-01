"""kinda_sim — POS & finance data simulator for the Kinda bakery franchise.

Modules
-------
catalog     โหลด config YAML (สาขา, เมนู, สัญญา franchise, platform)
patterns    สูตรคำนวณปริมาณบิลต่อวัน (seasonality, วันในสัปดาห์, วันพิเศษ)
orders      สร้างบิลขายและ event สถานะของแต่ละวัน
costs       สร้างต้นทุนรายวันของสาขา (วัตถุดิบ, ค่าแรง, ค่าเช่า, สาธารณูปโภค)
settlements สร้างใบแจ้งยอดโอนเงินจาก delivery platform (มี noise สำหรับฝึก reconciliation)
writers     เขียน Parquet ลง data lake ตาม layout bronze/<table>/dt=YYYY-MM-DD/
backfill    CLI: สร้างประวัติย้อนหลัง
producer    CLI: ยิง event แบบ real-time เข้า Kafka
"""

__version__ = "0.1.0"
