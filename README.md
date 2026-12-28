# Path Examinations Internal App

Internal web dashboard for managing academic staff members.

### Approved absence rescheduling in Attendance

Onsite, Online and Online at exam centre Post controls include **4. Rescheduled
candidates with approved absences**, below the review-results notification checkbox.
Only Confirmed candidates appear. Editing unlocks once every documentation review
is Confirmed/Declined and all institutions have been notified. The table preserves
candidate, institution, absent modules, destination (including next-year options)
and applicable credit, with separate mandatory Considerations.

Considerations save when leaving the field. **Mark as updated** records a manual
Sinapsis reassignment; **Rescheduled on Sinapsis ×** reopens it. Empty or unsaved
Considerations cannot be confirmed. Changed destination, modules, credit, candidate
details or Considerations invalidate an earlier confirmation; reopening a review
also clears it. Earlier workflow gates lock this step without deleting comments.
Pending confirmations keep Attendance in progress with ADMIN's action; completing
every approved candidate removes that action. Sessions with only declined cases
or no absences retain their existing completion rules.
The pending Sinapsis action receives the shared Overdue chip from five calendar
days before the current calendar year's last session with format Online, inclusive
at midnight GMT−3, and remains overdue thereafter until completed. With no Online
session in that year, no such chip is added. Onsite and Online at exam centre dates
do not change that threshold. List rendering and live Attendance updates share it.

The existing Attendance edit permission, CSRF and session locks apply. Candidate
versions and Attendance revisions reject stale edits. New actions record the actor,
changes and timestamps in Attendance history. Additive startup migrations preserve
existing reviews and credit and leave the new confirmations pending. Post, My actions
and Quality control share the same completion state; documentation deadlines retain
their own completion milestone while the Sinapsis handoff is pending.

### Consolidated approved rescheduling counts

Each Attendance block in Post controls, and the Attendance column heading, includes
a detail icon for global rescheduling quantities. The same read-only modal appears
in Onsite and Online towers (including Online at exam centre). It combines all origin
years and formats, independently of the page's year and search filters, and includes
only `review_status == Confirmed`; Sinapsis reassignment may still be pending.

Each destination has a matrix of exam levels and absent skills/modules, a unique
candidate total per level, module totals and a final unique total for that destination.
Repeated source reports for the same candidate number merge their modules; numbers
retain leading zeros. A person in several modules/levels is counted once in a
destination's unique total, so level/module cells need not add up to that figure.
The response contains quantities and destination metadata, never candidate names,
numbers, documents or review notes.

Exact destinations group by session ID. Next-July and next-November/December options
group by period, format and the origin session's year plus one, with the exact date
marked pending. They remain separate from dated destinations until explicitly
reassigned. Missing/deleted destinations or incomplete level/module data stay visible
with descriptive labels rather than silently dropping Confirmed records. With no
Confirmed candidates, the icon opens an explicit empty state.

The GET-only endpoint uses existing tower view permissions, two narrow batch SELECTs,
no Attendance controls/events mutations and private/no-store responses. Counts reload
on open, manual refresh and every 30 seconds while the modal is visible.

### Fee payments bulk Excel download

Staff payments → Fee payments includes **Download all fees (Excel)** for the selected
year, including archived years, all pagination pages and all payment statuses. Each
currency has its own worksheet with exactly **Staff member**, **Account ID** and
**Total sum**. Account IDs are literal text (including leading zeros and long bank
identifiers), missing IDs leave blank cells, and names/IDs are never Excel formulas.
Amounts use the same integer already displayed by Fee payments, stored as numeric
cells with format `0`, without grouping separators or currency symbols. The export
uses the full list before pagination and does not change invoice/payment flags.
Existing Staff payments view permissions apply. The GET response is private/no-store;
an empty year produces a valid workbook containing the three column headers.

### Session reports score summary

Quality control → Session reports ends with a score summary for the displayed
sessions: a combined average and separate organisation, candidate experience,
communication/support and overall-experience averages. Search and status/attention
filters update the footer in place; year and format keep their existing scope.
Submitted exam-centre and external-institution responses have equal weight;
unanswered sessions are excluded, and an empty selection shows dashes. Averages
are calculated from individual ratings before rounding to one decimal place.

### Staff monitoring

Quality control → Staff monitoring lists active Examiners, RSG! members (counted as
Examiners) and Supervisors. Annual and complete-history scopes count only Confirmed
assignments on past/current examination dates, once per person and session. Onsite,
Online and Online at exam centre remain separate; Remote supervisor is identified.
The existing Quality control view/edit permissions apply to all monitoring routes.

Automatic English analysis uses the recorded individual assessment criteria and
explicitly staff-linked, nondeleted Onsite package-review discrepancies. Serious
criteria trigger Significant improvement required; repeated weaknesses in the same
dimension across distinct sessions do too. Other concerns trigger Improvement
required. Strong performance requires at least two individually assessed sessions,
Remarkable overall assessments and no recorded concerns. Missing evidence is never
scored as positive or negative. Resolution of a materials discrepancy does not erase
the learning need or assign resolution work to the staff member.

Original report comments and institutional feedback are available only in the
internal evidence workspace. General Path satisfaction and session-wide issues do
not automatically rate every assigned staff member. Moderators can add individually
attributable observations in professional English and edit the overall assessment,
dimensions, strengths, priorities and development plan. The automatic narrative is
deterministic and evidence-led; no external AI service receives personnel data.

Moderated versions save separately for each person/period, with an immutable history
of saved snapshots and optimistic revision checks. Source changes refresh automatic
analysis and mark a saved version for review without replacing its wording. Open
reports check for updates every minute; unsaved edits are retained on conflict or
network failure. PDFs require a current, saved moderated version and contain its
saved executive brief, dimension ratings, aggregate evidence counts and complete
participation register in the same PDF. It stays concise but may exceed two pages
when required to include all sessions with readable type. Evidence counts are
period-wide; register rows contain only date, session name, format and role. Feedback
never identifies the session or evaluator behind an observation, whether positive
or negative. The PDF includes the Path logo, assessment colours, profile photo (or
initials), name, roles and city. Original quotations, evaluator identities and
internal notes remain excluded. Moderators edit short, generalised PDF copy
separately from the detailed internal analysis, with explicit length budgets and
checks against identifying source labels in feedback text. Existing private cases
remain fully traceable internally. Profile photos are bounded, metadata-free images
from public HTTPS URLs; unavailable or restricted photos fall back to initials.
Senior members receive an editable context recognising their expertise, role-model
responsibility and the more exacting review expected of a team reference. The flag
does not itself inflate or lower a rating; changing it requires renewed moderation.
New tables are created by the
existing additive startup `db.create_all()` path; existing source records are intact.

Install `requirements-dev.txt` for PDF text extraction checks and run
`python -m unittest tests.test_staff_monitoring` for the focused regression suite.

### Onsite session overview

Quality control → Onsite session overview opens a read-only, single-screen annual
presentation for horizontal TVs. EN/ES and full-screen controls stay on the page;
changing year and refreshing data (every minute) do not leave full screen.
The default light palette uses blue and teal accents, segmented countdowns, and
a shaded animated globe with continents and a travelling route marker.
The sun/moon control switches to a dark palette and remembers the choice on that
browser, when local storage is available.
Countdowns show days, hours, minutes and seconds in Argentina time (GMT−3).
The first countdown uses the earliest staff start on the year's first Onsite date;
only after that time does the second count down to the latest staff end on its last
Onsite date. All sessions sharing a boundary date and all time ranges belonging to
Examiners, Supervisors and remote Supervisors are included. Interns and Emergency
contacts never contribute to or block either countdown.
Declined/cancelled assignments are excluded;
overnight ranges end the next day. Missing boundary schedules show a pending state
instead of assuming midnight or moving to a different session.

After the final countdown, four animated cards show distinct configured cities × 3,
Onsite sessions × 3, the fixed annual growth of 12%, and satisfaction. Satisfaction
uses only the submitted "Overall experience with Path" ratings from exam-centre
and external-institution feedback for every Onsite session in the selected year,
regardless of organiser. Each response has equal weight; the displayed feedback
count is submitted responses × 3, while the average uses the actual ratings.
The rating is shown to one decimal without a /10 suffix; no responses show a dash
and an EN/ES empty-state label. New or corrected feedback refreshes in place.
City/province pairs are
normalised for case and whitespace; blank cities are excluded with a notice.
The presentation respects reduced-motion preferences and uses the existing
Quality control view permission. It creates no operational records or notifications.

## Stack

- Python 3
- Flask
- Flask-SQLAlchemy
- SQLite
- HTML, CSS and vanilla JavaScript

## Folder Structure

```text
.
├── app/
│   ├── static/
│   │   ├── css/styles.css
│   │   └── js/app.js
│   ├── templates/
│   │   ├── base.html
│   │   ├── login.html
│   │   └── staff/
│   │       ├── _badges.html
│   │       ├── _form.html
│   │       └── index.html
│   ├── __init__.py
│   ├── models.py
│   ├── routes.py
│   └── validators.py
├── instance/
├── requirements.txt
├── run.py
└── .env.example
```

## Local Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Generate a real password hash before using the app beyond local testing:

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('replace-with-a-strong-password', method='pbkdf2:sha256'))"
```

Paste the generated value into `ADMIN_PASSWORD_HASH` in `.env`, set a long random `SECRET_KEY`, then run:

```bash
flask run --host 127.0.0.1 --port 5001
```

You can also run:

```bash
python run.py
```

Open `http://127.0.0.1:5001`.

## Render Free Deploy

This repository includes `render.yaml` for deploying the Flask app as a Render
web service.

1. Push the project to a GitHub repository.
2. In Render, create a new Blueprint or Web Service from that repository.
3. Use the free instance type for the first test deploy.
4. Keep the generated build command:

```bash
pip install -r requirements.txt
```

5. Keep the generated start command:

```bash
gunicorn run:app --bind 0.0.0.0:$PORT
```

6. Configure these environment variables in Render:

```text
SECRET_KEY=<long-random-secret>
ADMIN_USERNAME=<admin-user>
ADMIN_PASSWORD_HASH=<generated-werkzeug-password-hash>
DATABASE_URL=sqlite:///academic_staff.db
```

Generate the password hash locally with:

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('replace-with-a-strong-password', method='pbkdf2:sha256'))"
```

Important: Render's free web service filesystem is ephemeral. With the current
SQLite setup, this is appropriate for an online demo/test deployment only. For
real operational data, use a paid Render service with a persistent disk or
migrate the application to a managed database before storing production data.

For first local testing only, if no valid `ADMIN_PASSWORD_HASH` is configured, the fallback credentials are:

```text
admin / admin123
```

## Security Notes

### Google notification account connection

The administrator-only **Email connection** page is available at
`/integrations/google`. It authorizes the designated Google Workspace mailbox
with offline access and the `gmail.send`, `openid`, and `email` scopes. Connecting
does not send messages. New requests entering **Management review** notify
`pablo.demarchi@pathexaminations.com` from the configured sender alias. This
includes Submitted, Pending approval, and Resubmitted requests; already-approved
requests and completed card payments do not trigger a review notification.

Emails include Approve, Reject, and Mark discrepancy links. Links open an
authenticated confirmation page and never change payment status on GET. Review
permissions, CSRF, pending amounts and required comments are enforced. Links from
an earlier submission cannot approve a later resubmission of the same request.

Each review event has one persistent delivery record. Known failures are available
under **Email connection → Retry unsent notifications**. Ambiguous deliveries
(for example, a timeout while sending) are excluded from retries to avoid duplicate
messages; check Gmail's Sent folder before resolving them. Tests never send real
emails. Links use the origin of `GOOGLE_OAUTH_REDIRECT_URI`; optionally set
`PORTAL_BASE_URL` to the production HTTPS origin to override it.

Configure these environment variables on each server:

```text
GOOGLE_OAUTH_CLIENT_ID=<OAuth web client ID>
GOOGLE_OAUTH_CLIENT_SECRET=<OAuth web client secret>
GOOGLE_OAUTH_REDIRECT_URI=https://portal.pathinternalportal.com/integrations/google/callback
GMAIL_ACCOUNT_EMAIL=pablo.demarchi@pathexaminations.com
GMAIL_FROM_EMAIL=no-reply@pathexaminations.com
GMAIL_TOKEN_FILE=<absolute path on persistent server storage>
```

For local authorization, register
`http://127.0.0.1:5001/integrations/google/callback` as an additional authorized
redirect URI in Google Cloud, and use that value locally. Keep the production URI
registered too. Open the connection page on the same host as the configured URI.

The connection uses a private token file with mode `0600`; locally this defaults
to `instance/google_gmail_token.json` and is excluded from Git. Production needs
persistent storage and a stable `SECRET_KEY`; an ephemeral Render filesystem
will lose the connection on restart or redeploy. Reconnecting replaces the stored
authorization only after verifying the account and send permission. The alias
must already be enabled in Gmail's **Accounts → Send mail as** settings.

- The app binds to `127.0.0.1` by default for local isolation.
- Access requires login.
- Passwords are checked with Werkzeug password hashing.
- Session cookies are HTTP-only and SameSite=Lax.
- Forms include CSRF token validation.
- Security headers reduce clickjacking, MIME sniffing and unnecessary browser permissions.
- No file uploads are accepted. CV only stores validated `http` or `https` links, reducing malware exposure.
- Archived records are never deleted from the database.
- For production use, place the app behind HTTPS, use a real identity provider or stronger user management, rotate secrets, keep dependencies updated, and restrict access with firewall/VPN/IP allowlists.

## Brand Palette

The authorised Path International Examinations palette is defined in `app/static/css/styles.css` under the `:root` variables:

- `--path-blue-303up`
- `--path-black`
- `--path-cyan`
- `--path-violet-grey`
- `--path-warm-grey`
- `--path-sage`
- `--path-ochre`
- `--path-red`

The badge and interface colours use these variables and their light tints, so the final hex values can be adjusted centrally if official digital values are provided later.

## Logo

Only the exact authorised logo source should be used. Do not redraw, trace, recolour or recreate it in SVG/CSS.

The original Illustrator file is stored unchanged in:

```text
app/static/img/path-logo-original.ai
```

The browser-facing image is:

```text
app/static/img/path-logo-web.png
```

The sidebar uses the white transparent version:

```text
app/static/img/path-logo-white-transparent.png
```

Both were generated from the original `.ai` preview for web display and are referenced directly in the layout without stretching.

## Data Model

`AcademicStaff` stores status, title, full name, roles, contact details, start year, address fields, Google Maps location point, CV link, profile picture link, timestamped interview history, account fields, creation date and update date.

`PotentialEntry` stores pre-selection candidates before they become academic staff members. Potential entries can be edited, annotated with timestamped interview notes, rejected into a hidden audit view, or accepted into the main academic staff list.

Dates are stored in UTC and displayed in GMT-3 using `DD/MM/YYYY HH`.


## Finance files in Google Drive

Drive storage is optional and uses the existing Google connection. Enable Google
Drive API and Google Picker API in the OAuth client's Cloud project. Configure
`GOOGLE_PICKER_API_KEY` and `GOOGLE_CLOUD_PROJECT_NUMBER` on each server. Restrict
the browser key to Google Picker API and the portal's origin plus
`https://docs.google.com/*` (add localhost origins separately for local Picker use).

A superadmin opens **Email connection**, selects **Connect Google Drive**, and
authorizes the designated account with the additional `drive.file` scope. Existing
Gmail authorization remains in place if this authorization is cancelled or refused.
Then use **Choose and authorize folder** for the two independent Finance destinations:
**Supporting documentation** and **Payment receipts**. The selected folder must allow
this Google account to add children. Folder settings persist in the portal database
and can be changed later without changing application code. Future menus can register
separate destination keys using the same connection.

Until a destination is selected, that document category keeps using portal storage.
Once configured, a Drive failure rejects the upload instead of silently saving it
locally. New Drive files are prefixed with the payment request number. They retain
the folder's Drive permissions; the application does not make documents public.
Finance users open documents through authenticated portal download links which also
check the payment request's visibility. Earlier local files are not migrated and
continue to use the existing download route. Uploads from rolled-back transactions
are moved to Drive trash; committed documents remain in Drive when a request is deleted.

### Finance completion emails

Payment completed, Invoice issued, Rejected and Needs correction (displayed as
With discrepancy) transitions queue an English status email to
the requester's account email in the same database transaction. Delivery starts
after commit using the existing Gmail connection. A unique record per transition event and
an atomic sending claim prevent duplicate notices on repeated saves. A request resubmitted and marked
with a discrepancy again receives a new notice for that transition.
Existing completed requests are not backfilled. Email failures do not roll back
the saved finance operation; pending/failed notices can be retried from Email
connection. Unknown deliveries require checking Gmail Sent before any retry.

Status emails include both the English and Spanish WhatsApp messages directly in
the HTML and plain-text versions. Each has its own copy-and-paste instruction.
The content is generated by the card's existing copy helpers and saved with the
status transition, including WhatsApp asterisks, line breaks and document URLs.
No portal visit is needed to copy the text; authenticated document URLs still
require the recipient to have access when opening a document. Older email links
continue to work through the restricted copy page. Reasons are included when
recorded on the status event.

### Daily Finance agenda

The authenticated `/internal/jobs/finance-agenda` job sends a single English agenda
to finance@pathexaminations.com at/after 06:30 Argentina (fixed GMT-3). Render cron
activation is described in DEPLOY_RENDER.md; it does not depend on portal visits.
No email is sent on days without actionable work.

The agenda includes unarchived approved/scheduled/delayed payments due today or
overdue, and unarchived Requested/Processing invoice/Invoice scheduled invoices
whose scheduled (or requested) date is today or overdue. Invoices without a date
are treated as actionable now. Completed, cancelled, rejected, held, discrepancy
and pending-management payments are excluded. The old SMTP approval-time notice
is replaced by this agenda.

After 06:30, creating or rescheduling an actionable request for today triggers an
immediate Gmail notice after commit. Approving a previously pending payment for
today also triggers it. Per-day coverage prevents duplicate mentions when the
cron is repeated, when a card is edited, or when cron and a late notice overlap.
Each day starts fresh for work still outstanding. Delivery errors and uncertain
outcomes follow the same admin retry policy as other finance notifications.

### Permanent Finance request numbering

`FinanceSequence` persists separate annual PAY and INVOICE counters; cancellation,
archiving and deletion never reset a committed counter. Atomic SQLite upserts
reserve numbers in the request transaction, so concurrent writers cannot allocate
the same number. A rolled-back creation does not count as an issued request.
Initialization uses numeric suffixes from existing requests (including legacy BILL)
and retained completion/agenda email snapshots. Numbers deleted before this change
with no surviving record cannot be reconstructed. Existing request numbers remain
unchanged.

Request and event IDs also use persistent counters, seeded from current records and
retained notification/Drive references. This prevents a deleted request's previous
notification coverage from suppressing a new request's email if SQLite would
otherwise reuse its primary key.

### Staff portal invoices

Invoicing instructions in the staff portal accept exactly one file per upload,
validated in the browser and on the server. Each upload is linked to the portal
share and exam year; the share must include a confirmed matching assignment for
that year. CSRF is required. Files use a separately authorized Staff invoices
Drive destination (proposed folder 1_VrUoXNBbVT_hSo_vAbL7prSj8hBAUNV).
Authorize it once in Email connection, using Google Picker, after deployment.
Uploads fail visibly if it is not configured; they never silently use local
storage or a Finance payment/invoice folder. Staff can access their own uploaded
file through the private portal. Only one active invoice per staff portal and year is allowed, including a database
unique constraint. Staff payments shows Invoice (View ×) and Verification. Viewing
opens a same-origin preview modal, dismissible via its × or the backdrop. Removing
an invoice requires staff_payments edit permission and CSRF, moves the file to the
Drive trash, and only then deletes the record and unlocks a new portal upload. A
failed trash operation keeps the association and upload lock intact.

The common Staff feedback and invoice deadline is 27 hours before the configured
next staff payment date at 5:00 pm GMT-3 (2:00 pm on the previous calendar day).
The same 27-hour instruction is used in invitation details and generated official
email copies. If no payment date is configured, it says To be confirmed.

### Staff invoice annulment notifications

After Drive confirms moving a staff invoice to the trash, its removal and an email
notification record are committed together. The English Path email tells the staff
member that errors were found, asks them to contact Administration for verification
and directs them to reload the corrected invoice in their portal within the stated
deadlines. It goes to the member's configured email, not to Finance.

There is one notification per Drive file ID, claimed atomically before sending.
Failed Drive operations retain the invoice and never queue this email. Email
failures keep the completed annulment and appear in Email connection. Confirmed
failures can be retried there; ambiguous delivery must be checked in Gmail Sent
before any retry. Missing staff email is reported as a failed notification.

Examiner guidelines are configured per certification year with separate Onsite
and Online URLs. Existing guideline URLs remain assigned to Onsite. Missing
format-specific links show a disabled Open resource and Available soon in the
staff portal, without preventing invitations. Online at exam centre permits
Supervisors and Interns, but no Examiners. Startup cleanup and session format
changes remove Examiner assignments and their portal submissions for that format.

Automatic Payee payment notifications are opt-in per payment request. Existing
requests and contacts default to No. Selecting a saved Payee preloads its preference
and email for new payments; each payment stores its own copy. On completion, the
Payee receives a receipt email in the selected EN/SP language, and the requester email reports whether
Gmail confirmed that send. Receipt-only random links require no portal login and
never grant access to another payment's uploads or supporting documentation.
Known delivery failures can be retried from API integrations independently of the
requester notification; unknown delivery outcomes require checking Gmail first.

Payee notification language is required when enabling automatic payment notices.
The choice is stored per Payee and copied to each payment. Existing enabled
payments and already queued notices retain English after the language upgrade.

Invoice requests use the same opt-in controls under Client. Client defaults
include email and required EN/SP language; each invoice keeps its own snapshot.
Existing invoices and clients default to No, without retroactive notifications.
On Invoice issued, the Client receives the invoice document links in the selected
language, and the requester email reports the delivery outcome. Public links only
expose that invoice's proof documents and stop working when it is cancelled or
archived. Client notices can be retried independently from API integrations.

Intern assignments are unpaid: startup cleanup removes all stored Intern fee
components, and assignment saves keep them empty. Interns are excluded from cost
totals, Staff payments and portal invoicing; a person's paid assignments in other
roles remain unchanged. Adding an Intern activates Logistics for instructions,
without requiring a Logistics folder or an initial concept. The card preserves
the selected Logistics type; activating the section never selects a type
automatically. The portal Instructions section shows
all assigned, sanitised instructions with titles and the aggregate In progress /
Confirmed status. Interns can accept or decline invitations in all three formats;
arrival is 50 minutes early for physical sessions and connection is 15 minutes
early for Online sessions.

Onsite Final checks opens Return of exam materials only after the session's
shipment recipient confirms participation and the exam is at most 29 calendar
days away. Sinapsis checks opens as well within
eight Argentine business days of the exam. Return is due at the earlier of ten
calendar days after both Return opening conditions first hold or seven calendar
days before the exam; existing confirmed recipients start their new clock at
upgrade if within the 29-day window, or when that window opens otherwise.
Sinapsis is due four Argentine business days before the exam, with every required
check marked Checked. Both deadlines expire after the end of the due date in
GMT-3. Return's clock survives recipient changes and confirmation resets.
Replacing the recipient preserves the configuration but requires an explicit
Confirm return review before it counts as complete. Management and Admin actions
are independent; Final communications has been removed from this modal.

Immediate and combined return dispatch use one private Drive shipping-label file
per option, stored in folder `1bzB2g3XWlISXh606AzCQtvKdJPpDvtJD`. Combined return
sessions share the same file. Deleting it moves it to Drive trash before removing
every portal reference; a Drive error retains the saved file and configuration.
Legacy dispatch label links are cleared on upgrade; drop-off addresses remain.

Session readiness requires the visible Package preparation status to be Completed,
and Final checks to be Completed (Return configured completely, any recipient
change reviewed, and all Sinapsis checks checked). Legacy package Quality checked
and Communications no longer determine session readiness. Existing Schedule,
Staffing, Logistics, Shipment, Finance and incident requirements still apply.

### Quality control

`/quality-control` is restricted to an authenticated Superadmin. The navigation
entry is below the two session control towers. Select any session year and filter
by format, session name or Needs attention (overdue work, process issues or active
incidents). Filtering is immediate; no modals from the operational towers are
preloaded. Each concatenated session keeps its own row; shared schedules use the
same primary session as the towers, and Shipment identifies the shared bundle.

The nine process cells cover Date, Registrations, Schedule, Staffing, Package,
Shipment, Logistics, Finance and Final checks. Registrations uses the latest
monthly total, never the sum of cumulative months. Onsite-only cells are marked
Not applicable for online formats; travel Logistics applies to Online at exam
centre but not Online. Interns activate Logistics. Colours have explicit rules:
muted red for not started, strong red for an issue/overdue task, yellow for
progress, sky blue for a concrete final pending step, green for complete, grey
for blocked. Nearly complete does not claim a numerical 90%: Schedule awaits
review, Staffing only awaits confirmations, Package has one section left,
Shipment awaits recipient review, Logistics has one concept left, Finance only
awaits institution verification, or Final checks has Return complete and one
Sinapsis check left.

The earlier `quality_process_timing` data is retained as a frozen legacy record for
rollback. Live readiness no longer displays the old elapsed-time calculations.

### Process timing

Quality control keeps its menu name and now has Live readiness / Process timing
tabs. Process timing offers By session / By process, using the same filters and
source readiness cells. No operational completion, applicability, colour or
filter rule is changed. The former Process times button is replaced by the new tab.

Data-preserving migration `migrate_process_timing()` adds only the optional
`exam_session_incident.affected_block` column/index (default `general`). Normal
`db.create_all()` creates `process_clock`, `process_clock_session`,
`process_interval` and `process_clock_incident`. Existing tables/history are not
dropped. General session incidents affect no clock. Specific incidents affect
the matching process; shared schedules and bundles share incident context.

Persistent clocks cache closed interval totals. Their sole open interval adds
elapsed UTC seconds at read time. A partial unique index prevents two open
intervals per clock. Row locks (PostgreSQL) or an initial write (SQLite) serialize
updates; interval closing, totals and source changes share a transaction.
Rollback restores all of them. Category priority is N/A / Completed / Blocked
first, then Incident time, Waiting external, Path time. Blocked and completed
periods never contribute. Multiple simultaneous incidents count once. A completed
clock that reopens resumes accumulation without counting the completed gap.
Retired ownership keeps its intervals and stops accumulating. Metadata for N/A
may exist but no N/A interval is created or counted.

Automatic waits: Schedule Sent for review (Institution), Staffing official
invitations when no internal vacancy/pending action or institution notification
remains, and Shipment after dispatch / before delivery (Courier), then recipient
review (Recipient). A decline restores Path time if internal replacement work is
needed. Manual waits require Superadmin, CSRF, a reason and a note for Other.
Resume clears only a manual wait: an automatic wait or active incident still wins.
Completion/N/A clears obsolete manual waiting instructions. The manual endpoint
uses a revision check to reject stale tabs, and never changes source block status.

Operational save and bulk update/delete hooks record transitions without an open
page. Startup reconciles current source state without replaying old history.
`/internal/jobs/process-timing` additionally reconciles calendar gates. It accepts
`QUALITY_TIMING_JOB_TOKEN` (fallback: existing `FINANCE_AGENDA_JOB_TOKEN`). The
existing daily Finance agenda job invokes it internally, so no additional cron
is required where that job already runs. The optional command is
`python scripts/reconcile_process_timing.py`. Known Final checks openings are
recorded at 00:00 GMT-3 even if the scheduled call runs later; an incident created
later that morning is classified only from its actual change time.

Historical category splits are never inferred from old elapsed-time snapshots.
Existing active/completed processes show Insufficient timing data; their new
intervals are preserved as a partial measurement. A known creation date may be
shown for Date without claiming a complete historical duration. New processes or
processes first enabled after an observed blocked baseline can be measured fully.
Only fully covered, completed clocks enter medians. Every component uses the same
cohort; component medians need not sum to the median total. Schedule group IDs
and bundle IDs deduplicate filtered summaries. Group membership changes retain
old clocks separately; new shared groups with prior activity are conservative
about coverage rather than merging unknown histories.

Live readiness never fetches timing intervals. Process timing loads only clock
summaries and open intervals in batches; detailed history is requested per cell,
100 intervals at a time. No Drive/files, operational modals or external services
are loaded. Days/hours are calendar time, not working hours; exact seconds are
retained internally.

An enabled process that has never started is represented by non-counting metadata
`Not started`, not `Blocked`; it has no open timing interval. This is especially
important for Finance before its first review. The UI identifies it as Unblocked
and awaiting first activity. Actual dependency blocks remain Blocked. Once a
process has begun, deleting its current review/positions does not undo that fact.
Finance availability uses the same `session_preparation_unlocked()` helper and
session-owned workflow as the tower, independently of the shared Schedule shown
for a concatenated group.

Availability labels now share the tower's Package gate and the bundle-wide
Shipment gate. Shipment loads recipients and Package readiness for all members,
including sessions outside the selected year, in batches. SEMI-UNBLOCKED remains
editable for its allowed planning work and is not presented as fully unblocked.
Staffing explicitly names the institution-notification task when participation
counts are already fully confirmed. Process timing has a separate colour legend
for responsibility categories. Opening a timing detail fetches current operational
status/availability for every session sharing that clock; reassigned clocks ask
for Refresh instead of attributing an old process to a session that moved.

### Reopening session reports and institution feedback

Quality control → Session reports → open a session → Form access provides a
separate reopening switch for the end-of-session report, the main institution's
feedback where applicable, and each active external institution's feedback.
Viewing follows the Quality control view permission; switching requires its edit
permission and CSRF. Forms cannot be reopened before the exam date. A reopening
lasts until manually closed or successfully submitted again, with no notifications.

Reopened submitted forms load saved answers and update the existing response.
Their completed state remains counted while editing. Existing eligibility,
confirmed staff roles, active institutions, journey token validity, Onsite feedback
prerequisites, and all form validations still apply. Shared Onsite reports retain
role ownership and only the remote Supervisor can submit the final report.
Browser drafts are scoped to the reopening revision; stale final submissions are
rejected. Changed return instructions still require a current acknowledgement.

The additive `session_form_access` and `session_form_event` tables are created by
the normal startup `db.create_all()`; existing answers and tables are preserved.
No historical submissions are fabricated. First corrections retain the prior
saved response in the history; later submissions and switch actions are audited
with an actor and timestamp. The session detail includes expandable answer history.
Session-row locks serialize switches and final saves, so grant consumption, answer
updates, linked Attendance reconciliation, and history commit together.

Admin My actions includes one row per expired, never-submitted session report or
required institution feedback, across all three formats and the selected year.
Each row names the form (and the external institution where applicable), asks
Management to reopen it, and links to the session detail in Quality control.
A manually reopened form instead asks Admin to contact the appropriate staff or
institution to submit it, including previously completed forms reopened for edits.
Successful submission removes the action. Manual closure removes it when an older
submission exists; a never-submitted, expired form returns to the reopen request.
Inactive external institutions and non-applicable main feedback are excluded;
missing external configuration retains its existing configuration workflow.
Reopening a completed form does not mark its original submission overdue. Both
My actions and its live counter use these same rules, with batched state queries.

For Online and Online at exam centre sessions organised by Path Examinations,
Exam centre feedback is not required. Only configured active external institutions
contribute feedback requirements. With none configured, Quality control shows
Not applicable, excludes the session from feedback-pending filters, and does not
block completion on feedback. Onsite retains its existing configuration rules.

### Reimbursement Under review status

Staff payments → Reimbursement approval offers Approve / Under review / Reject.
Under review can only be selected for an expense Pending, with the same edit
permission, CSRF, revision and request-replay checks as approval/rejection. Its
optional note is recorded in the existing reimbursement audit event and is visible
in the staff portal. No notification is sent and no schema migration is required.

Under review remains in the approval queue and its counters, preserving the amount,
receipts, and existing unpaid staff edit/delete rules. It creates no payment batch
or allocation, and contributes nothing to Approved totals. It can subsequently be
approved or rejected; already approved/rejected expenses cannot directly switch to
Under review. Existing completed-payment history and paid-record locks are retained.

Reimbursements start as Pending (red Path tag); Under review remains yellow.
The idempotent startup migration renames existing In review records to Pending,
increments their revision to invalidate stale requests, and leaves audit events,
receipts and completed-payment history unchanged. Pending payment-batch badges
retain their existing styling; the red badge applies to pending expense reviews.

### Annual Team feedback

Dashboard provides an annual review for each active ADMIN user, starting in 2026.
MANAGEMENT accesses the same reviews through Quality control → Team feedback,
with one shared MANAGEMENT assessment per person/year. This department-only view
is available independently of permissions for other Quality control views; ADMIN
and other departments cannot access its list, even with general QC permissions.

ADMIN and MANAGEMENT complete their own sections in either order. Before both
parts are submitted, each department receives only its own answers and history.
Only MANAGEMENT can access the complete comparison after both submissions; ADMIN
continues to see its own part. This restriction is enforced by server projections,
including drafts and previous snapshots, rather than by hiding HTML controls.

The Spanish questionnaire follows Feedback.docx: nine categorical ratings per
part, at least one complete three-field achievement for ADMIN, optional comments,
up to three MANAGEMENT development priorities and optional masked dd/mm/yyyy dates.
There is no calculated overall score. The form includes section navigation,
required/optional progress, a final summary, automatic draft saves, Cancel,
Save for later and Submit. Cancel preserves already saved drafts and confirms
before discarding pending edits. The year selector preserves access to prior years.

Submitted parts are read-only. MANAGEMENT can reopen ADMIN without clearing
answers, or explicitly reopen its own assessment for editing. A reopening hides
the combined response until both current parts are submitted. Existing MANAGEMENT
answers remain intact; later ADMIN updates prompt a review acknowledgement.
Department revisions prevent concurrent tabs/managers from overwriting each other.
Snapshots record drafts, submissions, reopenings, acknowledgements and actors;
the UI shows the latest 100 events allowed by the current disclosure rule.

Three new tables (team_feedback, team_feedback_part, team_feedback_history) are
created additively by the existing startup create_all workflow. Existing session
feedback and staff feedback data are independent and are not rewritten.

### Online post-control results

Online and Online at exam centre Post controls include Results from the session
exam date, including when Marking is still Pending. MANAGEMENT (or Superadmin)
updates one Marking state for all session modules: Pending, In progress or
Completed. Completed confirms both correction and final results uploaded to
Sinapsis. The existing Digitalised exams folder is available; a missing folder
shows an explanation and does not block Marking. Online has no Digitalisation
bundle shortcut or dependency.

Moderation waits for all results in the concatenated session group. MANAGEMENT
moderates, then ADMIN completes Results release by releasing the results and
checking their visibility in each institution’s Sinapsis profile, before notifying
institutions using the same shared workflow as Onsite. Reopening completed
Marking requires confirmation and clears moderation, Results release and
notification confirmations for the group in the same transaction, preserving
history. Marking has its own actor/timestamp history and revision checks. My
actions lists pending/in-progress online Marking for MANAGEMENT and links directly
to Online Results; completed marking gives way to the existing shared moderation
release and notification actions. The new online_results_marking and
online_results_marking_event tables are created by the existing startup schema
initialisation, with no rewrite of Onsite digitalisation records.

### Results release

All Onsite, Online and Online at exam centre Results workflows follow Moderation
→ Results release → Institution notification. ADMIN or Superadmin confirms release
only after moderation, and notification controls and server writes remain locked
until release is completed. My actions and Post controls show the release action
before the notification action. Reopening release requires confirmation and clears
all notification marks for the concatenated group while retaining moderation and
history. Reopening moderation or Marking also clears release. Results remains In
progress until institution notification is completed.

Startup migration adds released_at and released_by to results_communication.
Legacy moderated groups with recorded notification progress retain it and have
release marked as preserved, with a migration audit event. Groups with moderation
only must perform release. The migration runs once and never restores a release
that was intentionally reopened.

### Shareable exam results celebration

The bilingual Exam results card in main and external Session journeys opens a
public vertical congratulations animation after Results release is completed for
the entire concatenated group. It uses existing public/external-public journey
links; institutional journey tokens cannot open the public animation. Public
pages expose only the session name, exam date and selected institution name.
External institutions choose among configured active institutions (with Attendance
institution records as a fallback). Names and language carry through to the
public link, matching social preview image, and downloaded video.

The original silent 720×1280 animation can be paused, respects reduced motion and
exports an 8-second video in the browser. MP4 is preferred when supported, with
WebM as a fallback; a PNG is also available. Unsupported browsers retain link and
image sharing. Native sharing falls back to copying the public link. The public
page, status endpoint and PNG recheck the live release gate; download rechecks it
before recording. Reopening Marking/moderation/release, revoking a public link or
removing its external institution disables subsequent access. Previously saved
files and third-party social previews cannot be withdrawn. No candidate names,
individual marks, private links, audio or new schema are involved.

### Certificate issuance

Certificate issuance is a separate menu immediately below Online session control
tower. Management, Admin and Logistics have an independent Users permission;
existing eligible users receive access on startup without overwriting explicit
permission rows. The existing SQLite permission constraint migration expands to
include certificate_issuance. Four new tables store annual groups, institutions,
audit events and short-lived import previews.

Full-width group cards keep Institutions, Digital certificates, Paper certificates,
Delivery & label, and Registration fees in fixed columns, including Not applicable
placeholders. Status colours and filters distinguish issuance, dispatch, missing
labels and payment progress. Groups support free institution names, exam year,
paper/digital/both, ceremony/domestic/international delivery, shipping payment and
payment of the total Registration fees collected. All applicable controls start
Pending. An institution name is unique per exam year, case/spacing normalized,
including archived groups. Configuration changes confirm affected resets and
retain history. Agreed ceremonies accept up to three dd/mm/yyyy dates and GMT-3
times. International delivery requires ID/phone and either a home address or branch
name after the delivery option is chosen. Paper certificates tracks Pending,
Verified and Issued; Dispatched is tracked under Delivery & label.

Domestic and international label completion requires a single PDF (up to 20 MB) saved to the fixed
existing return-label Drive folder 1bzB2g3XWlISXh606AzCQtvKdJPpDvtJD. The filename is
all institution names joined by ` + `, followed by ` - Certificate delivery YEAR.pdf`.
Viewing is permission checked. Replacement uploads first, then moves the old PDF
to Drive trash; deletion also trashes the file before clearing its reference and
resetting the label state. Failed database commits restore the previous file, and
uncommitted uploads use the existing Drive cleanup. No Finance payments or messages
are sent by changing a tracking status.

The downloadable Excel template includes styled Instructions, blank Groups and
separate Examples sheets, frozen headings, dropdowns and alternating row colours.
One row represents one group, with institution names separated by semicolons or
line breaks. Imports support .xlsx files up to 10 MB and 1,000 rows. Preview shows
all configuration, blocked errors and duplicates, with row selection/exclusion.
Preview is stored server-side, bound to the user and selected year, expires after
one hour and is single use. Confirmation revalidates against current groups and
creates the selected rows atomically; it never overwrites existing groups.

Digital certificates also supports To be determined. An empty Digital certificates
cell in Excel imports as undecided, distinct from No; the card lets editors decide
Yes or No later. Yes starts tracking at Pending. Groups may have no paper and an
undecided or negative digital decision. Changing a digital decision with recorded
progress requires confirmation and retains history. The additive digital_decided
column migration preserves all existing Yes/No values and progress.

Delivery type includes Does not apply in the editor, filters and Excel template.
It has no delivery controls or shipping charge, independently of Paper certificates
tracking. The template permits blank Digital certificates cells and includes an
example of an undecided group with Does not apply delivery.

Delivery & label places Dispatched after Label issued (or Payment received and
label issued for paid shipping). Label uploads complete label issuance,
never dispatch. Ceremonies with paper certificates retain a Pending/Dispatched control in Delivery
& label. Domestic and international shipping use the same request/label/dispatch
sequence. Dispatch filters and
counters use that column. Existing Paper Dispatched records migrate to Paper
Issued + Delivery Dispatched with an audit event, without touching the PDF.
Replacing or deleting a label preserves an already recorded dispatch; a missing
PDF remains visible separately. Label issued uses the existing light-blue style.

### Certificate initial WhatsApp message

Institution cards provide Copy initial message and a separate manual Sent checkbox.
The Spanish message names every institution and includes domestic address data,
international DAC alternatives (ID and phone for both), the appropriate shipping
payment link, and the Registration fees section only when applicable. Fee details
remain a manual attachment; the message does not create a payment or send WhatsApp
messages. Groups without applicable sections use a greeting and closing without
announcing an empty information section.

Registration fees payment date is configured per exam year in Certificate issuance.
2026 starts with 15 February 2027; other years require their own date before fee
messages can be copied or marked Sent. The date is rendered with Spanish weekday
and month names. Clearing an agreed date blocks fee messages until a date is set.

Copying fetches current text without marking Sent. Sent records user, timestamp
and a text snapshot in group history. Status controls and digital-certificate
choices do not change Sent. Configuration edits that change message content or
move its exam year confirm before clearing Sent. Annual payment-date edits confirm
before resetting affected Sent groups and their dependent delivery/fee controls
to Pending, preserving PDFs, Paper/Digital progress and history, and bump group
revisions so stale messages cannot be marked Sent. New nullable Sent columns are
added before existing group migrations; annual dates use the new
certificate_issuance_settings table, preserving existing progress.

Marking Sent automatically sets domestic/international paper shipping to Address
request sent (or Payment and address request sent when shipping is charged), and
applicable Registration fees to Beneficiary details request sent. Request statuses
are locked until Sent; label issuance requires the request step and a saved PDF;
Dispatched requires label issuance. Payment scheduled requires the beneficiary
request step. Disabled options in the interface are also validated by the API.
Payment information sent is removed. Corrections to earlier non-Pending steps are
allowed; return to Pending by unchecking Sent. Clearing Sent resets both applicable
controls; advanced progress requires confirmation, retaining PDFs and audit history.
Re-marking an already Sent message preserves advanced statuses and its timestamp.

### Certificate institution notifications

Notify institution appears below Copy initial message with an independent Sent
checkbox. Its WhatsApp message is paper-only, digital-only or combined. The digital
choice must be decided. Digital messages require Released (or Institution(s)
notified); paper delivery messages require Delivery & label Dispatched. A group
with both formats waits for both milestones. Paper ceremonies and Does not apply
are excluded from delivery announcements, while their released digital certificates
can still be notified. Domestic messages use Correo Argentino tracking and
international messages use DAC. The tracking number is left blank for manual entry.

Copying always fetches current server-generated text and never marks Sent. Marking
notification Sent records user, timestamp and the exact text in history, and moves
applicable digital certificates to Institution(s) notified. Clearing this Sent
returns them to Released. Direct selection of Institution(s) notified uses the same
eligibility checks and Sent record. Regressing a notified prerequisite or changing
notification-relevant group details requires confirmation before clearing Sent;
PDFs and history are preserved. The button disappears when prerequisites are lost.

Message settings includes an annual optional summer recess notice and return date.
2026 defaults to 18 January 2027; other years default to no recess notice. The
Spanish return date includes weekday and year. Disabling the notice also removes
the summer greeting. Changing the text of sent notifications confirms their reset
and invalidates old group revisions. Existing annual payment settings and progress
are preserved by additive notification/recess column migrations; no notifications
are inferred as sent during migration.

### Printed certificates records

Paper certificates requires a single PDF record before Issued can be saved. Choosing
Issued without a record opens Upload certificates record; canceling or a failed
upload keeps the previous status. Uploading a valid PDF (up to 20 MB) saves it to
Drive folder `1SdqOh1LWxyWzWg0Ha7M1327Tfq6EPDzV`, named
`Institution A + Institution B - Printed certificates record.pdf`, and completes
Issued. The record is independent of the shipping label and works for every
delivery type, including Ceremony and Does not apply.

Users can view, replace and delete the record with the existing Certificate
issuance permission. Replacement sends the old file to Drive trash. Deleting the
record returns Issued to Verified; returning Paper certificates to Verified or
Pending also trashes and removes the record, so a new PDF is required to issue
again. Disabling Paper certificates confirms and trashes the record. Changing
institution names renames the existing Drive file while preserving its ID and
folder. Failed database updates restore previous files and names, and failed new
uploads use the existing uncommitted-file cleanup. An additive nullable foreign
key migration preserves existing group progress without inventing records.

### Download Marking records by row

Digitalisation process provides Download all inside each row's Marking record
column, both internally and in the shared portal. The ZIP contains only the
current Marking record Excel files for that row; Results records, Extra help and
other modules/rows are excluded. Read-only and Completed in Sinapsis rows retain
download access. Empty rows disable the button. External downloads require an
active share token and a shipped, non-deleted bundle; internal downloads require
the existing menu view permission.

ZIP filenames identify the session and module. Original workbook names are
preserved where safe, separators are flattened and duplicates receive numbered
suffixes. The server streams each authorized Drive file into a temporary ZIP and
returns it only when every file has been retrieved successfully. Failures close
the temporary archive and show a retryable error without returning a partial ZIP.
Downloads do not change statuses, verification or history. The external button,
progress and errors follow the portal's English/Spanish selector.

Certificate issuance folders are listed in API integrations → Google Drive file
storage as Certificate issuance · Shipping labels and Certificate issuance ·
Printed certificates records. Choose and authorize folder grants Picker access
to each designated destination. Certificate labels share the existing Return
shipping labels folder; that Final checks entry remains available for its own
workflow. Folder IDs are shared with the certificate upload routes, and the server
rejects authorization of a different folder for either certificate destination.
