# StudioFlow Pilot — Studio Owner & Staff Workflow Guide

**Audience:** Pilot Studio Owner, Manager, Staff  
**Scope:** Non-financial operational workflow (DressRent + Studio Scheduling + Photo Production + Photo Delivery + Notifications + Operations Dashboard)

## 1. Studio Owner Onboarding Checklist

1. **Sign In & Verify Branding:**
   - Open the StudioFlow Console and sign in with your Owner account.
   - Open **Branding Settings** to set Studio Name, approved Logo URL, and accessible Primary/Accent/Surface colors.
   - Verify the branded header updates immediately and carries into the Customer Photo Portal.
2. **Provision Studio Team:**
   - Open **Staff** and generate invite links for Manager, Staff, and Cashier roles.
   - Confirm disabled or role-downgraded staff members lose restricted tabs immediately.
3. **Publish Studio Service Packages:**
   - Open **Service Packages**, create a draft package (duration, required room/photographer/makeup resources, included edited & delivered photo counts, informational VND reference price), and **Publish** version 1.
   - Note: Published versions are immutable; future edits create version 2 without altering historical bookings.

## 2. Daily Studio Booking & Production Workflow

4. **Book a Studio Service Session:**
   - Open **Service Bookings**, select the customer, published package version, time window, and studio resources, then create a draft.
   - Click **Confirm** to atomically lock all assigned resources (PostgreSQL exclusion constraints guarantee zero double-booking).
   - If a schedule change is needed, use **Reschedule** with a reason — previous session history is preserved and a distinct reschedule notification is recorded.
5. **Run Photo Production & Album Delivery:**
   - Complete the studio session, then open **Photo Production** and create a production job linked to the confirmed booking.
   - Open **Photo Delivery**, create a customer album, upload finished photos, **Publish** the album, and generate an expiring customer access link.
   - Return to **Photo Production**, link the published album, update edited photo count, advance status through `in_progress` -> `ready_for_review` -> `ready_for_delivery`, and click **Finalize Delivery** once the delivery readiness checklist shows zero blockers.
6. **Customer Portal Experience:**
   - Share the generated `#grant=...` portal link with the customer (out-of-band; links are never stored inside notifications).
   - Customers view branded previews, mark favorite photos, and download individual photos or a bounded ZIP archive.
   - Staff can revoke any customer access link immediately from **Photo Delivery**.

## 3. Notifications & Operations Dashboard

7. **Notification Center:**
   - All active studio members can view the **Notifications** in-app feed and mark notifications read.
   - Owners and Managers can configure per-event channel preferences (In-App / Simulated Mock Email), trigger **Scan Operational Reminders** (expiring album links & overdue rental returns), inspect the outbox queue, and retry dead-lettered events.
8. **Operations Dashboard (Owner & Manager Only):**
   - Open **Operations Dashboard** to inspect 7-day upcoming sessions, resource utilization (excluding drafts/cancellations), production staff workload, average delivery turnaround (`N/A` until jobs are delivered), overdue rental returns, and open blocking incidents.
   - Click **Inspect** on any Actionable Attention Item to jump straight into Custody, Production, or Notifications.

## 4. Explicit Operational Boundaries

- **DressRent Financial Confirmation:** Remains intentionally disabled (`RENTAL_CONFIRMATION_POLICY_APPROVED=false`) until deposit, cancellation, and late-fee policies are approved by studio leadership.
- **No Automatic External Customer Messaging:** Real SMTP email, Zalo, and SMS sending remain disabled in this pilot phase.
- **No Revenue / Profit Claims:** Operations Dashboard metrics are strictly operational and do not assert verified financial revenue or profit.
