# CLAUDE.md — Kinda Data Platform (REFERENCE worktree)

worktree นี้คือ **งานเฉลยเวอร์ชันสมบูรณ์** (branch `reference`) ใช้อ้างอิงเท่านั้น
งานเรียนจริงอยู่ที่ `../kinda-data-platform` (branch `main`) — อ่าน CLAUDE.md ที่นั่นสำหรับกฎการโค้ช

- อย่าแก้ไฟล์ใน worktree นี้ เว้นแต่ผู้ใช้สั่งชัดเจนว่า "แก้ reference"
- รันได้ครบ: `make install && make seeds backfill dbt-deps dbt-build && make query`
- เอกสารหลัก: `docs/01-architecture.md` → `docs/02-data-model.md` → `docs/03-learning-roadmap.md` → `docs/04-production-swap-notes.md`
