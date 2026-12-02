# La Jefatura / AI CEO Mission Control — Upgrade & Developer Review Handoff

**Date:** 2026-11-24  
**Scope:** Production bug fixes (Phase 1) + Unified Private & Business Executive OS v2 (Phase 2) + Full 2026 Competitive/OSS Audit  
**Synced Repos:**
- Primary Suite (`:8931`, tunneled via `lajefatura.pocketscribe.online`): `C:\Users\jasme\la-jefatura-suite`
- Personal / Standalone Mirror (`:8940`): `C:\Users\jasme\ai-ceo-personal`
- Full Research & Competitor Audit Report: `docs/CEO_MISSION_CONTROL_AUDIT_2026.md` (present in both repos)

---

## 1. Phase 1 — Silent Production Bug Fixes (Verified & Resolved)

All bugs below were discovered by inspecting the live server code and verifying actual runtime behavior:

| # | Module | Bug Found | Fix Implemented |
|---|---|---|---|
| 1 | `server/spark_followup_engine.py` | `_dispatch_to_channel()` called `voice_calls_engine.initiate_call(...)` which did not exist (`AttributeError`), and silently swallowed dispatch errors with `ok = True`. | Switched to `voice_calls_engine.initiate_ai_phone_call(...)`, fixed honest `ok=False` error reporting, and wired real `channel="sms"` dispatch through `text_messaging.send_text_message(..., channel="sms")`. |
| 2 | `server/voice_calls_engine.py` | (a) Inbound live transfer (`_try_twilio_transfer_to_ceo`) only handled Twilio SIDs, silently failing on Telnyx `v3:...` call control IDs.<br>(b) `handle_inbound_ceo_action("schedule_callback")` passed invalid kwargs (`time_str=`, `duration_min=`, `kind=`, `location=`, `db_path=`) to `knowledge_store.add_event(...)`, silently failing via `except Exception: pass`. | (a) Added `_try_telnyx_transfer_to_ceo()` calling `POST https://api.telnyx.com/v2/calls/{call_control_id}/actions/transfer`.<br>(b) Added `initiate_call()` compatibility wrapper.<br>(c) Fixed `knowledge_store.add_event(...)` signature (`title`, `date`, `time_`, `duration`, `company`, `notes`, `source`). |
| 3 | `server/comms_brain.py` | (a) Email sending hardcoded `Subject: Re: [Company]` instead of extracting the real email thread subject.<br>(b) Checked `gmail_configured` instead of `gmail_connected` and returned fake `"SENT"` (`sandbox-brevo-...`) when SMTP/Brevo was unconfigured.<br>(c) Contained a hardcoded Telegram bot token. | (a) Added `_extract_thread_subject()` to preserve real `Re: <subject>`.<br>(b) Fixed Gmail SMTP + added Hotmail/Outlook (`STARTTLS 587`) & Hostinger (`SSL 465`) routing via `google_workspace.send_provider_smtp()`.<br>(c) Raises honest delivery error when unconfigured instead of faking `"SENT"`.<br>(d) Removed hardcoded Telegram token (loads strictly from `.env` / `os.environ`). |
| 4 | `server/ceo_action_brain.py` | `draft_or_send_email()` inserted into a mismatched `comms_drafts` UUID schema that `comms_brain.approve_and_send()` (integer PK `drafts`) could not send. | Rewired `draft_or_send_email()` to create real entries via `comms_brain` (`comms_log` + `drafts`) and call `comms_brain.approve_and_send()` when `send_immediately=True`. |
| 5 | `server/text_messaging.py` | (a) Destructive startup migration `UPDATE text_messages SET channel='telegram' WHERE channel='whatsapp'` overwrote historical WhatsApp rows.<br>(b) Hardcoded live Telegram bot tokens in source code.<br>(c) SMS channel had no real carrier transport.<br>(d) In `ai-ceo-personal`, `_fetch_bridge_status()` falsely reported `whatsapp_connected: true` from stale `wa_multidevice_state.json` when port `8941` was offline. | (a) Removed destructive SQL overwrite.<br>(b) Removed all hardcoded Telegram tokens (strict `.env` lookup).<br>(c) Implemented real `_dispatch_via_telnyx_sms()` (`POST https://api.telnyx.com/v2/messages`) with honest `delivered` status.<br>(d) Fixed `_fetch_bridge_status()` to report `connection: "offline"` & `bridge_reachable: False` when bridge is unreachable. |
| 6 | `server/google_workspace.py` | (a) IMAP sync used unstable sequence numbers instead of IMAP `UID`s.<br>(b) All inbound mail (including newsletters/receipts) triggered draft noise.<br>(c) Sent Mail was never ingested for real CEO voice learning.<br>(d) `.ics` parser only imported the first `VEVENT` per feed.<br>(e) In `ai-ceo-personal`, `get_google_account_status()` returned hardcoded fake `"Just now"` accounts. | (a) Upgraded to stable IMAP `UID` search/fetch.<br>(b) Added `classify_email_gatekeeper()` (`vip_human` vs `newsletter_digest` vs `automated_receipt`) to quarantine noise.<br>(c) Ingests up to 6 recent Sent Mail messages (`out_owner`) for CEO voice learning.<br>(d) Parses all `.ics` `VEVENT`s in `-7d..+60d` with deduplication.<br>(e) Added `send_provider_smtp()` for Hotmail/Outlook & Hostinger.<br>(f) Replaced fake status in `ai-ceo-personal` with real `.env` credential checks. |

---

## 2. Phase 2 — Unified Private + Business Executive OS v2 (`server/unified_life_os.py`)

New module added to **both** `la-jefatura-suite` and `ai-ceo-personal` and wired into `scripts/demo_server.py`:

### New HTTP Endpoints (Live on `:8931` and `:8940`)

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/os/space?space=all\|business\|personal` | Unified Private Life + 6-Company Portfolio overview (personal tasks, habits, VIP family/personal contacts, business tasks, upcoming events, scoped memory). |
| `GET` | `/api/os/memory?space=all&q=&limit=40` | Scoped temporal executive memory (`executive_memory` table) separating `personal` vs `business` facts with optional expiry. |
| `POST` | `/api/os/memory` | Remember (`action="remember"`) or forget (`action="forget"`) a scoped executive memory fact. |
| `POST` | `/api/os/personal_task` | Add (`action="add"`) or toggle (`action="toggle"`) a private-life task (`family`, `health`, `home`, `finance`, `travel`, `life`). |
| `POST` | `/api/os/personal_contact` | Upsert a private VIP contact (family, doctor, lawyer, concierge, birthday, notes). |
| `GET` | `/api/os/gatekeeper?limit=40` | Spark/Cora-style Email Gatekeeper summary separating `vip_human` mail from quarantined `newsletter_digest` and `automated_receipt` items. |
| `GET` | `/api/os/meeting_prep?hours=24` | 30-minute Pre-Meeting Dossier generator combining upcoming events, recent comms history, open tasks, and scoped memory for each attendee/company. |
| `POST` | `/api/os/timeblock` | Motion-style conflict-aware auto-timeblocking (`apply=false` for dry-run preview, `apply=true` to insert non-overlapping deep-work blocks into `events`). |
| `GET` | `/api/calendar.ics` | Live RFC-5545 iCalendar feed (`text/calendar`) for 1-click subscription from Apple Calendar, Google Calendar, or Outlook. |
| `POST` | `/api/os/walk_and_talk` | Mobile "Walk-and-Talk" voice/text intake that classifies private vs business intent, captures tasks/memories/follow-ups, and returns an executive summary. |
| `GET` | `/api/os/browser_tasks` | List approval-gated web portal automation tasks (`browser_tasks` table, designed for `browser-use` / Playwright execution). |
| `POST` | `/api/os/browser_task` | Queue a new approval-gated browser automation task (e.g., carrier portal, invoice download, county permit check) with `requires_approval=true` by default. |

---

## 3. Developer Review Checklist

For the reviewing developer:

1. **Run the Automated Regression & Feature Test Suite** (uses an isolated temp SQLite DB — never touches live `data/mc.db`):
   ```powershell
   & "C:\Users\jasme\AppData\Local\hermes\hermes-agent\venv\Scripts\python.exe" C:\Users\jasme\la-jefatura-suite\scripts\test_mission_control_upgrades.py
   ```
2. **Inspect Code Changes:**
   ```powershell
   git -C C:\Users\jasme\la-jefatura-suite status
   git -C C:\Users\jasme\la-jefatura-suite diff --stat
   git -C C:\Users\jasme\ai-ceo-personal status
   git -C C:\Users\jasme\ai-ceo-personal diff --stat
   ```
3. **Verify UI Constraints Preserved:**
   - Theme #3 (`limestone`) remains locked (`#ljThemePick` not re-added).
   - `#ljCountryClockTicker` and `#ljMainFooter` (Sitio Web / Instagram Studio) untouched.
4. **Verify No Secrets in Source:**
   - Confirm zero hardcoded Telegram bot tokens remain in `server/text_messaging.py` and `server/comms_brain.py`.
   - Never commit `.env`, `data/*.secret.json`, or `data/mc.db`.

---

## 4. Remaining Owner / Ops Actions (External Credentials)

1. **Rotate Exposed Telegram Bot Tokens in `@BotFather`:** Two tokens that were previously hardcoded in `text_messaging.py` / `comms_brain.py` have been removed from source code; revoke & regenerate them in `@BotFather` and update `.env` (`TELEGRAM_BOT_TOKEN`).
2. **Google Workspace / Calendar Sync:** Add Google OAuth 2.0 credentials or private iCal URL (`GOOGLE_CALENDAR_ICS_URL`) + Gmail App Password (`GMAIL_APP_PASSWORD`) in `.env` for live Gmail/Calendar sync.
3. **Telnyx 10DLC SMS:** Confirm `TELNYX_API_KEY` and `TELNYX_FROM_NUMBER` in `.env` have an approved 10DLC campaign for US outbound SMS.
4. **Optional Phase 3 Upgrades (see `docs/CEO_MISSION_CONTROL_AUDIT_2026.md`):**
   - Install `browser-use` + Playwright worker to execute approved `/api/os/browser_tasks` items (instead of `OpenMausBot`).
   - Connect Frigate NVR for local AI camera object detection (replacing basic OpenCV motion/YOLO stubs).
   - Run WhatsApp Baileys bridge on port `8941` if live WhatsApp Multi-Device messaging is needed on `ai-ceo-personal`.
