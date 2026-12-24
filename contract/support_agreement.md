# Application Support Agreement: PulseWatch

*Fictional document, written for a training project. The companies are invented. "PulseWatch" stands in for the open-source project Healthchecks; its authors have no part in this agreement.*

**Customer:** Aldermoor Example Clinics · **Supplier:** Tidewell Example Software · **Term:** 12 months, fixed monthly fee

## 1. Definitions
- **1.1 Baseline:** PulseWatch as it was running when the request was received.
- **1.2 Defect:** PulseWatch does not behave as section 3 says it does.
- **1.3 Application file:** a file of program code, page template or browser script. Tests, documentation, styling and images do not count.

## 2. Commercial terms
- **2.1** Correcting Defects is covered by the monthly fee.
- **2.2** Work listed as included in section 3 is covered by the monthly fee.
- **2.3** Everything else is new work. It needs a change request approved by the Customer before it starts.
- **2.4 Small change allowance:** new work that touches **no more than 2 Application files** and needs **no database change** is covered by the monthly fee. The Supplier must show the list of affected files.

## 3. What the Supplier supports
- **3.1 Checks.** Users can create, edit and delete checks in the web interface and through the API. Included: adding sensible length limits to existing text fields when the Customer asks.
- **3.2 Receiving pings.** PulseWatch accepts pings at a check's unique address or its name-based address. Name-based addresses use lowercase letters, digits, hyphens and underscores only; any other address is refused with an error.
- **3.3 Alerts.** Alerts are sent through the integrations present in the Baseline, using the message content and the settings each integration has in the Baseline.
- **3.4 Email alerts.** An alert email shows the content of the last ping as text inside the message.
- **3.5 Usage limits.** When a monthly SMS, WhatsApp or phone call limit is reached, PulseWatch tells the account owner.
- **3.6 Integrations.** Users can add, test and remove integrations. The integrations that can also be edited are those with an edit screen in the Baseline.
- **3.7 Reports.** Daily, weekly and monthly report emails are sent in the Baseline layout.
- **3.8 Reminders.** A user who has switched on hourly or daily reminders receives them whenever at least one of their checks is down, however it came to be down.
- **3.9 Teams.** Users can invite team members up to the limit of their plan.
- **3.10 Date display.** The web interface shows dates in the time zone of the user's browser, or in the time zone of the check.
- **3.11 Login codes.** A one-time login code is refused if it is used again within its 90-second validity.
- **3.12 Stored credentials.** Passwords, API keys and other access credentials that PulseWatch issues or accepts for its own access are stored so that they cannot be read back from the database.

## 4. Not included
- **4.1** New integrations, and new settings or message content for existing integrations.
- **4.2** Changes to screens, navigation, email layouts or report content.
- **4.3** Changes to plan limits, pricing or other business rules.
- **4.4** Security improvements beyond what section 3 promises, including audit recommendations.

## 5. Assumptions behind the fixed fee
If a request breaks one of these, the Supplier must say so in the change request.
- **A1** The database structure does not change.
- **A2** The API and ping addresses keep accepting every input they accept in the Baseline, because the Customer's own systems depend on them.
- **A3** Dates in the web interface are formatted by the browser, not by the server or by user settings.
- **A4** Notices about usage limits go to one person per account.

## 6. Change requests
A change request states what was asked, why it is or is not covered (with clause numbers), what it affects (with evidence), which assumptions it breaks, and what is still unknown. It does not contain an effort or price estimate; the Supplier's delivery manager adds those.
