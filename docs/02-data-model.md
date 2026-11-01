# 02 — Data Model & Finance Logic

## 1. Source events (Kafka → bronze)

### `pos.orders.v1` → bronze `orders` + `order_items`
1 message ต่อบิล ณ เวลาที่เปิดบิล key = `order_id`

| field | type | หมายเหตุ |
|---|---|---|
| event_id | uuid | ใช้ dedupe (Kafka at-least-once) |
| order_id | `BKK01-20261101-0042` | สาขา-วัน-ลำดับ อ่านแล้วรู้เลย |
| branch_id, order_ts, order_date | | `order_ts` เป็น event time เสมอ |
| channel / sub_channel | `walk_in` → `dine_in\|takeaway`, `delivery` → `GRAB\|LINEMAN\|SHOPEE` | |
| platform_id, platform_order_ref | | ref ของ platform ใช้ reconcile กับ settlement |
| gross_amount_thb | ราคาป้าย × qty (รวม VAT) | |
| discount_amount_thb = platform_funded + merchant_funded | | ส่วนลดที่ platform ออกไม่กระทบรายได้ร้าน |
| net_amount_thb | ลูกค้าจ่ายจริง | **ไม่ใช่รายได้ร้าน** สำหรับ delivery |
| payment_method / payment_fee_thb | cash, promptpay, card, platform | |
| status | `created` เสมอ | สถานะจริงดูจาก status events |
| items[] | line_no, product_id, qty, unit_price_thb (snapshot) | ไม่มี cost — ต้อง join master |

### `pos.order_status.v1` → bronze `order_status_events`
```
walk_in :  created ─► completed            (99%)
                    └► voided               (~1.2%)
delivery:  created ─► accepted ─► ready_for_pickup ─► completed
                               └► cancelled (~2.5%)
```
late-arriving ได้ (producer `--late-rate`) → partition `dt` = วันของ event ไม่ใช่วันบิล

### Batch sources
- `branch_daily_costs` (ERP-lite): ingredients (actual COGS รวมของเสีย), labor, rent, utilities — 4 แถว/สาขา/วัน
- `platform_settlements` + `platform_settlement_lines`: statement รายรอบ (Grab 7 วัน, LINE MAN 7 วัน, Shopee 14 วัน) มี `line_type` ∈ payout, payout_adjusted, adjustment, duplicate_payout
- `hq_supply_invoices`: HQ ขายวัตถุดิบให้แฟรนไชส์รายเดือน (+12% markup)

## 2. Dimensional model (marts)

```
 dim_date ──┐
 dim_branch ─┼──► fct_orders (grain: บิล, incremental, partition order_date)
 dim_product ┘        │
 dim_product_price_history (SCD2)      ├──► fct_sales_daily (วัน × สาขา × ช่องทาง, spine ครบทุกวัน)
                                       ├──► fct_branch_pnl_monthly (เดือน × สาขา)
                                       ├──► fct_franchise_royalty_monthly (เดือน × สาขาแฟรนไชส์)
                                       ├──► fct_hq_pnl_monthly (เดือน)
                                       ├──► fct_delivery_reconciliation (ออเดอร์ delivery) ─► rpt_delivery_recon_summary
                                       ├──► rpt_product_mix_daily
                                       └──► rpt_hourly_sales_profile
```

## 3. นิยามการเงิน (ตกลงกับบัญชีก่อนเขียน SQL!)

```
gross_amount              = Σ qty × unit_price                     (ราคาเมนูไทยรวม VAT 7%)
merchant_funded_discount  = ส่วนลดที่ร้านรับผิดชอบ
revenue_incl_vat          = gross − merchant_funded_discount        ← "net sales" ที่ร้านมีสิทธิ์รับ
revenue_ex_vat            = revenue_incl_vat / 1.07                 ← รายได้ทางบัญชี
output_vat                = revenue_incl_vat − revenue_ex_vat

platform_commission       = revenue_incl_vat × GP%   (Grab 30 / LINE MAN 32 / Shopee 28)
platform_commission_vat   = commission × 7%          (input VAT ขอคืนได้ถ้าจด VAT — ไม่ใส่เป็นต้นทุนใน P&L)
expected_platform_payout  = revenue_incl_vat − commission − commission_vat

cogs_theoretical          = Σ qty × unit_cost (จาก BOM)            ← ควรเป็น
cogs_actual               = ingredients จาก ERP                      ← ซื้อจริง (รวมของเสีย 3–7%)
cogs_variance             = actual − theoretical                     ← ตัวชี้วัดของเสีย/รั่วไหล

contribution_margin (บิล) = revenue_ex_vat − cogs_theoretical − commission − payment_fee

P&L รายเดือน (สาขา):
  revenue_ex_vat
− cogs_actual − platform_commission − payment_fee        = gross_profit
− labor − rent − utilities − royalty − marketing_fee     = operating_profit

Royalty (แฟรนไชส์):
  royalty_due   = max(min_royalty, net_sales_ex_vat × royalty_pct)
  marketing_fee = net_sales_ex_vat × marketing_fee_pct
  invoice       = (royalty_due + marketing_fee) × 1.07   ครบกำหนดวันที่ N ของเดือนถัดไป

HQ contribution = own-store operating profit + royalty + marketing fund + supply margin (12/112 ของยอดขายวัตถุดิบ)
```

### บิลไหนนับเป็นรายได้?
เฉพาะ `final_status = completed` (`is_revenue_recognized`) — voided/cancelled ยังอยู่ใน `fct_orders` เพื่อวิเคราะห์ แต่ไม่รวมในยอด

## 4. Reconciliation states

| recon_status | ความหมาย | action |
|---|---|---|
| matched | จ่ายตรง ±0.05 | — |
| matched_after_adjustment | รอบแรกจ่ายขาด รอบถัดไปจ่ายเพิ่มครบ | — |
| amount_mismatch | ยอดต่าง | ตรวจ GP% / ปัดเศษ; เปิดเคสถ้า > 5 บาท |
| duplicate_paid | จ่ายซ้ำ | คืนเงิน platform (payable) |
| missing_from_platform | รอบตัดยอดผ่านแล้วแต่ไม่จ่าย | เปิดเคสทวง (receivable) |
| pending_settlement | ยังไม่ถึงรอบจ่าย | รอ |
| unknown_order | platform จ่ายให้ออเดอร์ที่ POS ไม่มี | สอบสวน (POS ล่ม? ทุจริต?) |

ผลจากข้อมูลจำลอง 12 เดือน: matched 98.6%, ตามเก็บได้ ~63k บาท, ต้องคืน ~16k บาท — ตัวเลขระดับนี้คือสิ่งที่ทีมบัญชีร้าน 5 สาขาจะเจอจริง

## 5. Incremental strategy ของ `fct_orders`

```sql
where partition_date >= (select max(order_date) from fct_orders) - 3 days
```
- re-process ย้อน 3 วัน ทุกคืน → late status events ถูกรวม, merge/delete+insert ด้วย `order_id`
- BigQuery: partition by `order_date` + cluster `branch_id, channel` → query เดือนเดียว scan แค่ 30 partitions
- full refresh: `dbt build --full-refresh -s fct_orders+` (ทำเมื่อเปลี่ยน logic การเงิน)

## 6. ข้อมูลจำลอง 12 เดือน (2025-11-01 → 2026-10-31)

| | จำนวน |
|---|---|
| บิล | ~487k (≈ 265/สาขา/วัน) |
| รายการสินค้า | ~734k |
| status events | ~1.3M |
| รายได้รวม ex-VAT | ≈ 56M บาท/ปี (≈ 0.9M/สาขา/เดือน) |
| food cost | ≈ 37% |
| statement | 133 ใบ / 164k บรรทัด |

seasonality: ธ.ค. สูงสุด, สงกรานต์เชียงใหม่พุ่ง/กรุงเทพตก, ชุมพรโลว์ซีซั่นหน้าฝน, ปรับราคาขนมปัง 1 พ.ค. 2026 (SCD2), โปร GRAB20 มี.ค.–พ.ค.
