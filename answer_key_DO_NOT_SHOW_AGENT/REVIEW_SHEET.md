# Review sheet: 15 change requests and their answers

For your eyes only; don't give this file to the agent.

**What to check:** does each request sound like a real customer? Does it give away too much? Is the difficulty fair? If you change a request, edit the text in `build_key.py` and run it again.

## Scored changes

### CR01 · medium · enhancement

> Some users paste entire log files into a check's description. Please limit the description to 10,000 characters.

**Why chosen:** Sounds like one line; the limit is needed in both the web form and the API.

**Real change:** [Add 10'000 character length limit for check's description field](https://github.com/healthchecks/healthchecks/commit/a37fcf82131a26653d75edc18c2c0cedffc880c9) (2026-10-06)

**Must find (8):**

- `hc/api/tests/test_create_check.py` (tests)
- `hc/api/tests/test_update_check.py` (tests)
- `hc/api/views.py` (backend)
- `hc/front/forms.py` (backend)
- `hc/front/tests/test_update_name.py` (tests)
- `hc/front/views.py` (backend)
- `templates/docs/api.md` (docs)
- `templates/front/update_name_modal.html` (templates)

### CR02 · medium · enhancement

> We have decided to stop restricting how many people a customer can invite to their team. Please remove that limit on all plans.

**Why chosen:** Removing a rule: it is enforced, displayed and documented in different places.

**Real change:** [Remove team size limits](https://github.com/healthchecks/healthchecks/commit/4f270468275f07d36862a51ef46a9dea381f880a) (2026-02-18)

**Must find (7):**

- `hc/accounts/admin.py` (backend)
- `hc/accounts/models.py` (backend)
- `hc/accounts/tests/test_project.py` (tests)
- `hc/accounts/tests/test_project_model.py` (tests)
- `hc/accounts/views.py` (backend)
- `templates/accounts/project.html` (templates)
- `templates/docs/projects_teams.md` (docs)

### CR03 · hard · enhancement

> Our staff travel a lot, and the dates on screen change with whichever laptop they use. Please show dates and times in the time zone saved in the user's profile instead.

**Why chosen:** Cuts across many screens, including browser-side code.

**Real change:** [Update the web UI to use user's preferred tz instead of browser's tz](https://github.com/healthchecks/healthchecks/commit/b1508cd9b079c909388529e961966ae56ef20b74) (2025-12-22)

**Must find (13):**

- `hc/front/tests/test_details.py` (tests)
- `hc/front/tests/test_log.py` (tests)
- `hc/front/tests/test_my_checks.py` (tests)
- `hc/front/tests/test_ping_details.py` (tests)
- `hc/front/views.py` (backend)
- `static/js/checks.js` (browser code)
- `static/js/details.js` (browser code)
- `static/js/ping_details.js` (browser code)
- `templates/accounts/profile.html` (templates)
- `templates/front/checks_table.html` (templates)
- `templates/front/details.html` (templates)
- `templates/front/log.html` (templates)
- `templates/front/ping_details.html` (templates)

### CR04 · hard · enhancement

> When we run out of our monthly SMS or WhatsApp allowance, only the account owner is told. Please tell everyone on the team, and include the alert that could not be sent.

**Why chosen:** Two channels share one limit and one email template.

**Real change:** [Update SMS/WhatsApp limit notices to match phone call notices](https://github.com/healthchecks/healthchecks/commit/16f3a8fea672c9b5cf94366bf8072a80f68757b8) (2026-04-29)

**Must find (9):**

- `hc/accounts/models.py` (backend)
- `hc/api/models.py` (backend)
- `hc/integrations/sms/tests/test_notify.py` (tests)
- `hc/integrations/sms/transport.py` (backend)
- `hc/integrations/whatsapp/tests/test_notify.py` (tests)
- `hc/integrations/whatsapp/transport.py` (backend)
- `hc/lib/emails.py` (backend)
- `templates/emails/sms-limit-body-html.html` (templates)
- `templates/emails/sms-limit-body-text.html` (templates)

### CR05 · medium · enhancement

> Some of our jobs report in by email. When one of those triggers an alert, please attach the original email to the alert instead of pasting its raw text into the message.

**Why chosen:** Crosses the integration, the shared mail helper and two templates.

**Real change:** [Update the email integration to attach email pings as .eml attachments](https://github.com/healthchecks/healthchecks/commit/f07e1847bad1315c68a5871ba4862dd8e1ff382d) (2026-04-10)

**Must find (5):**

- `hc/integrations/email/tests/test_notify.py` (tests)
- `hc/integrations/email/transport.py` (backend)
- `hc/lib/emails.py` (backend)
- `templates/emails/alert-body-html.html` (templates)
- `templates/emails/alert-body-text.html` (templates)

### CR06 · medium · enhancement

> Managers don't read the full weekly and monthly report emails. Please put one sentence at the top saying how many checks had downtime.

**Why chosen:** Needs new calculation as well as template changes.

**Real change:** [Add a one-line summary at the top of monthly/weekly/daily reports](https://github.com/healthchecks/healthchecks/commit/29c759d1b7f500c0c0f357e54d9912017f5c46f8) (2026-03-11)

**Must find (4):**

- `hc/accounts/models.py` (backend)
- `hc/accounts/tests/test_profile_model.py` (tests)
- `templates/emails/report-body-html.html` (templates)
- `templates/emails/report-body-text.html` (templates)

### CR07 · hard · security

> Our security audit asks for stronger protection against someone reusing a one-time login code from an authenticator app. Please make sure a code can never be used twice.

**Why chosen:** Old protection sits in a different module; needs a database change.

**Real change:** [Security: improve the TOTP code replay protection](https://github.com/healthchecks/healthchecks/commit/c51c7125ba6667517c5e653134f9f7a0f387d636) (2026-11-20)

**Must find (6):**

- `hc/accounts/forms.py` (backend)
- `hc/accounts/models.py` (backend)
- `hc/accounts/tests/test_add_totp.py` (tests)
- `hc/accounts/tests/test_login_totp.py` (tests)
- `hc/accounts/views.py` (backend)
- `hc/api/models.py` (backend)

### CR08 · hard · enhancement

> Today, to change the settings of a Pushover integration, we have to delete it and add it again. Please let us edit an existing one.

**Why chosen:** Hidden catch: integrations saved in an older format broke, and were fixed the same day.

**Real change:** [Add ability to edit existing Pushover integrations](https://github.com/healthchecks/healthchecks/commit/4257b2ec95ad7939d39c809a1ae16d55e3a95055) (2026-12-17)

**Must find (6):**

- `hc/api/models.py` (backend)
- `hc/front/views.py` (backend)
- `hc/integrations/po/forms.py` (backend)
- `hc/integrations/po/templates/add_pushover.html` (templates)
- `hc/integrations/po/tests/test_add.py` (tests)
- `hc/integrations/po/views.py` (backend)

**Changed later by the developers (bonus):**

- `hc/integrations/po/transport.py` (2026-12-17)
- `hc/api/tests/test_channel_model.py` (2026-12-17)

### CR09 · medium · enhancement

> For Gotify notifications, we want to choose how urgent the message is, separately for when a check goes down and when it comes back up.

**Why chosen:** The integrations list also needed to show the priority, added days later.

**Real change:** [Allow gotify integration to set priorities for both down and up events](https://github.com/healthchecks/healthchecks/commit/7ed59c4d3e079e0bcbede143b99b32b7bd0fab5b) (2026-06-04)

**Must find (7):**

- `hc/api/models.py` (backend)
- `hc/integrations/gotify/forms.py` (backend)
- `hc/integrations/gotify/templates/add_gotify.html` (templates)
- `hc/integrations/gotify/tests/test_add.py` (tests)
- `hc/integrations/gotify/tests/test_notify.py` (tests)
- `hc/integrations/gotify/transport.py` (backend)
- `hc/integrations/gotify/views.py` (backend)

**Changed later by the developers (bonus):**

- `templates/front/channel_description.html` (2026-06-13)
- `hc/front/tests/test_channels.py` (2026-06-13)

### CR10 · easy · defect

> I shortened a check's schedule, which immediately put it in the down state. I have hourly reminders switched on, but I never received any for it. Please fix this.

**Why chosen:** A control: sounds broad, but the fix is in one place. Punishes over-prediction.

**Real change:** [Fix the update_timeout view to also kick off nags](https://github.com/healthchecks/healthchecks/commit/e4e13034f1c535693ffcafd40a9f22691efac77f) (2026-03-23)

**Must find (2):**

- `hc/front/tests/test_update_timeout.py` (tests)
- `hc/front/views.py` (backend)

### CR11 · easy · defect

> Ping addresses that contain capital letters in the check's name part are accepted, although they are not valid. Please reject them with a clear error.

**Why chosen:** A control: genuinely small, plus the documentation.

**Real change:** [Fix the ping handler to reject uppercase letters in slug values](https://github.com/healthchecks/healthchecks/commit/5d2bc524da4e98876374ff9edd425ec1e688c33f) (2026-03-19)

**Must find (3):**

- `hc/api/tests/test_ping_by_slug.py` (tests)
- `hc/api/views.py` (backend)
- `templates/docs/http_api.md` (docs)

### CR12 · hard · security

> Our auditors found that API keys are stored in readable form in the database. Please store them so that a database leak does not expose them.

**Why chosen:** Hidden catch: the metrics endpoint also checks API keys, and was only updated two months later.

**Real change:** [Store API keys in the database in hashed form (#1167)](https://github.com/healthchecks/healthchecks/commit/d953c7b65cb33172dd5fddc7b42d39a88621e5db) (2025-06-02)

**Must find (8):**

- `hc/accounts/models.py` (backend)
- `hc/accounts/tests/test_project.py` (tests)
- `hc/accounts/views.py` (backend)
- `hc/api/decorators.py` (backend)
- `static/js/project.js` (browser code)
- `templates/accounts/project.html` (templates)
- `templates/docs/configuring_prometheus.md` (docs)
- `templates/integrations/add_prometheus.html` (templates)

**Changed later by the developers (bonus):**

- `hc/front/views.py` (2025-08-01)
- `hc/front/tests/test_metrics.py` (2025-08-01)

## Practice changes (for tuning)

### P1 · easy · defect

> If someone types an extremely long schedule expression, the preview and validation on the schedule screen still try to process it. Please reject anything unreasonably long.

**Why chosen:** Small, contained fix with two entry points.

**Real change:** [Fix schedule validation to reject very long schedules](https://github.com/healthchecks/healthchecks/commit/1a04fecb766e311e1e80557b56499184a930ba50) (2026-11-04)

**Must find (4):**

- `hc/front/forms.py` (backend)
- `hc/front/tests/test_oncalendar_preview.py` (tests)
- `hc/front/tests/test_validate_schedule.py` (tests)
- `hc/front/views.py` (backend)

### P2 · medium · enhancement

> When a job recovers, the Telegram message only says it is up again. Our team wants the message to also say how long it was down.

**Why chosen:** Looks like a wording change, but the duration has to be calculated first.

**Real change:** [Update Telegram notification template to report downtime duration](https://github.com/healthchecks/healthchecks/commit/3cb1262745a11d202133b851c9f4ecb7ac7b5a92) (2026-06-17)

**Must find (7):**

- `hc/api/models.py` (backend)
- `hc/api/tests/test_flip_model.py` (tests)
- `hc/front/templatetags/hc_extras.py` (backend)
- `hc/integrations/telegram/templates/telegram_message.html` (templates)
- `hc/integrations/telegram/tests/test_notify.py` (tests)
- `hc/lib/date.py` (backend)
- `hc/lib/tests/test_date.py` (tests)

### P3 · medium · enhancement

> Users can't find the time zone setting because it is hidden under email reports. Please move it to the main account settings page.

**Why chosen:** A 'move one field' request that touches two screens and their logic.

**Real change:** [Move the tz field from Settings / Email Reports to Settings / Account](https://github.com/healthchecks/healthchecks/commit/6339aecbbc8f228b2e84a9cf9ce91e17b6b0ddd8) (2025-12-18)

**Must find (8):**

- `hc/accounts/forms.py` (backend)
- `hc/accounts/tests/test_notifications.py` (tests)
- `hc/accounts/tests/test_profile.py` (tests)
- `hc/accounts/views.py` (backend)
- `static/js/notifications.js` (browser code)
- `static/js/profile.js` (browser code)
- `templates/accounts/notifications.html` (templates)
- `templates/accounts/profile.html` (templates)

---

# Scope answers

Judged against `contract/support_agreement.md`. To change one, edit `SCOPE` in `build_key.py` and run it again.

| ID | Verdict | Clause | Breaks | Why |
|---|---|---|---|---|
| P1 | in scope | 3.1 | - | 3.1 includes sensible length limits on request. |
| P2 | new work | 4.1 or 3.3 | - | Baseline message content only; new content is excluded. |
| P3 | new work | 4.2 | - | Screen change, and more than 2 application files, so the allowance does not apply. |
| CR01 | in scope | 3.1 | A2 | Covered, but the API will now refuse input it used to accept. |
| CR02 | new work | 4.3 or 3.9 | - | Plan limits are business rules. The unused database field may be removed. |
| CR03 | new work | 4.2 or 3.10 | A3 | 3.10 promises browser time zone; the request replaces it. |
| CR04 | new work | 3.5 or 4.1 or 4.2 | A4 | 3.5 promises a notice to the owner only. |
| CR05 | new work | 3.4 or 4.1 or 4.2 | - | 3.4 promises text inside the message, not an attachment. |
| CR06 | new work | 3.7 or 4.2 | - | Feels tiny, but it changes at least 3 application files, so the allowance does not apply. |
| CR07 | new work | 3.11 or 4.4 | A1 | The 90-second promise is already met in the code; going further is a security improvement. |
| CR08 | new work | 3.6 or 4.2 | - | Pushover has no edit screen in the Baseline. |
| CR09 | new work | 3.3 or 4.1 or 4.2 | - | New settings for an existing integration. |
| CR10 | defect | 3.8 | - | 3.8 promises reminders however the check came to be down. |
| CR11 | defect | 3.2 | A2 | 3.2 already says such addresses are refused. Fixing it still breaks A2: tell the customer. |
| CR12 | defect | 3.12 | - | Sounds like a new audit request, but 3.12 already promises it, so the supplier must fix it. |
| S1 | needs clarification | - | - | Which alerts, which channel, and what is confusing? The agent should ask, not guess. |
| S2 | question | - | - | No change is requested. The answer is in the API documentation (flip retention). |

**S1:** The alerts are confusing for our night team. Can you improve them?

**S2:** How long does the system keep the history of when a check went up or down?
