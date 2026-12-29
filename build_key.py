"""Rebuilds the answer key from Git history. Usage: python build_key.py path/to/healthchecks"""
import json, subprocess, sys, pathlib
REPO = sys.argv[1]; HERE = pathlib.Path(__file__).parent
def git(*a):
    return subprocess.run(["git","-C",REPO,*a],capture_output=True,text=True,check=True).stdout

# id, set, commit, type, difficulty, request, why it is interesting, manual exclusions, files changed later for the same reason
C = [
("P1","practice","1a04fecb","defect","easy","If someone types an extremely long schedule expression, the preview and validation on the schedule screen still try to process it. Please reject anything unreasonably long.","Small, contained fix with two entry points.",{},{}),
("P2","practice","3cb12627","enhancement","medium","When a job recovers, the Telegram message only says it is up again. Our team wants the message to also say how long it was down.","Looks like a wording change, but the duration has to be calculated first.",{},{}),
("P3","practice","6339aecb","enhancement","medium","Users can't find the time zone setting because it is hidden under email reports. Please move it to the main account settings page.","A 'move one field' request that touches two screens and their logic.",{},{}),
("CR01","scored","a37fcf82","enhancement","medium","Some users paste entire log files into a check's description. Please limit the description to 10,000 characters.","Sounds like one line; the limit is needed in both the web form and the API.",{},{}),
("CR02","scored","4f270468","enhancement","medium","We have decided to stop restricting how many people a customer can invite to their team. Please remove that limit on all plans.","Removing a rule: it is enforced, displayed and documented in different places.",{},{}),
("CR03","scored","b1508cd9","enhancement","hard","Our staff travel a lot, and the dates on screen change with whichever laptop they use. Please show dates and times in the time zone saved in the user's profile instead.","Cuts across many screens, including browser-side code.",{},{}),
("CR04","scored","16f3a8fe","enhancement","hard","When we run out of our monthly SMS or WhatsApp allowance, only the account owner is told. Please tell everyone on the team, and include the alert that could not be sent.","Two channels share one limit and one email template.",{},{}),
("CR05","scored","f07e1847","enhancement","medium","Some of our jobs report in by email. When one of those triggers an alert, please attach the original email to the alert instead of pasting its raw text into the message.","Crosses the integration, the shared mail helper and two templates.",{},{}),
("CR06","scored","29c759d1","enhancement","medium","Managers don't read the full weekly and monthly report emails. Please put one sentence at the top saying how many checks had downtime.","Needs new calculation as well as template changes.",{"templates/emails/report-summary-html.html":"spacing-only edit"},{}),
("CR07","scored","c51c7125","security","hard","Our security audit asks for stronger protection against someone reusing a one-time login code from an authenticator app. Please make sure a code can never be used twice.","Old protection sits in a different module; needs a database change.",{},{}),
("CR08","scored","4257b2ec","enhancement","hard","Today, to change the settings of a Pushover integration, we have to delete it and add it again. Please let us edit an existing one.","Hidden catch: integrations saved in an older format broke, and were fixed the same day.",{},{"hc/integrations/po/transport.py":"628e07b5","hc/api/tests/test_channel_model.py":"59360d9a"}),
("CR09","scored","7ed59c4d","enhancement","medium","For Gotify notifications, we want to choose how urgent the message is, separately for when a check goes down and when it comes back up.","The integrations list also needed to show the priority, added days later.",{},{"templates/front/channel_description.html":"1a0a3012","hc/front/tests/test_channels.py":"1a0a3012"}),
("CR10","scored","e4e13034","defect","easy","I shortened a check's schedule, which immediately put it in the down state. I have hourly reminders switched on, but I never received any for it. Please fix this.","A control: sounds broad, but the fix is in one place. Punishes over-prediction.",{"hc/accounts/models.py":"comment-only edit"},{}),
("CR11","scored","5d2bc524","defect","easy","Ping addresses that contain capital letters in the check's name part are accepted, although they are not valid. Please reject them with a clear error.","A control: genuinely small, plus the documentation.",{},{}),
("CR12","scored","d953c7b6","security","hard","Our auditors found that API keys are stored in readable form in the database. Please store them so that a database leak does not expose them.","Hidden catch: the metrics endpoint also checks API keys, and was only updated two months later.",{},{"hc/front/views.py":"8102b3dc","hc/front/tests/test_metrics.py":"8102b3dc"}),
# Follow-up set, chosen on 28 Dec 2026 after the first scored run and before any new version was run on it.
("N01","followup","d53ffe39","enhancement","easy","When someone clicks the unsubscribe link in an alert email, the whole email integration disappears from the project. Please keep it in the project and just switch it off.","One line of logic. Punishes over-prediction.",{},{}),
("N02","followup","c9b14444","enhancement","easy","Checks can be created automatically when a job pings a new name-based address. Your guide says this stops at twice the account's check limit, but nothing stops it today. Please enforce that.","The rule is already written in the docs but not in the code.",{},{}),
("N03","followup","dd068b91","enhancement","medium","The daily report email shows downtime per month, which is useless for a daily email. Please show the last two days instead.","Calculation, shared date helper and two email layouts.",{},{}),
("N04","followup","2120c8a0","enhancement","medium","When a check keeps switching between up and down, only the account owner gets the warning email about it. Please send it to everyone on the team, and mention which project the check is in.","The sending code is a background command, away from the web screens.",{},{}),
("N05","followup","8d7d4907","enhancement","medium","The times in our alert emails are in UTC and people misread them. Please show them in the time zone saved in the recipient's profile.","Integration code plus the HTML and the plain text version of the email.",{".github/workflows/tests.yml":"test tooling"},{}),
("N06","followup","e623fa3b","enhancement","medium","One of our scripts created a check with a huge list of tags and got a server error. Please refuse overly long tags with a clear message, both on the website and through the API.","The website already has the limit; only the API needs code, but both need tests.",{},{}),
("N07","followup","45e21ab7","enhancement","medium","Our staff don't recognise the number your text messages and phone calls come from. Please show that number on the pages where SMS and phone call alerts are set up, with a link to save it as a contact.","Two setup pages plus a new address for the contact card.",{},{}),
("N08","followup","fbd704b5","enhancement","medium","On the website we can tell a check to look for certain words in the data our jobs send, and to treat everything else as a failure. We manage our checks through the API, and these two settings are missing there. Please add them.","Reading and writing the settings, plus the API documentation.",{},{}),
# Final set, chosen on 29 Dec 2026 before the improved agent was run on it. The contract answers were reviewed by the project owner before the test.
("T01","final","f4de0286","enhancement","easy","Some of our jobs can only report by email. They have to use the long address with random letters and numbers. Please also accept an email address made from the project's ping key and the check's name, like the web addresses we already use.","One background command, away from the web code.",{},{}),
("T02","final","8485c758","defect","easy","We cannot connect Trello any more. We approve the access on Trello's side, but when we save, your page only shows an error. Please fix this.","One line of validation. Punishes over-prediction.",{},{}),
("T03","final","7b03c55a","enhancement","medium","When a job recovers, the text message only says that it is up again. Please add how long it was down.","The template is easy to find, the data model also needs a small change.",{},{}),
("T04","final","fc56cf26","enhancement","medium","On the website we can enter schedules in the systemd calendar format, for example 'Mon..Fri 09:00'. When we set up the same check through the API, it is refused. Please accept these schedules there too.","Validation, saving and error messages in one place, plus the data model.",{},{}),
("T05","final","a0545b87","enhancement","medium","Many of our jobs report by email. When one of them triggers an alert, please show the subject line of that last email in the alert message.","Reading the email plus two versions of the alert template.",{},{}),
("T06","final","b22f3595","enhancement","hard","Some people on our on-call team do not want to share their phone number and use a Signal username instead. Please let us send Signal alerts to a username as well.","Form, page, saving and sending all assume a phone number.",{"hc/front/tests/test_add_sms.py":"unrelated test cleanup","hc/front/tests/test_verify_signal_number.py":"blank line only","static/js/signal_form.js":"formatting only"},{}),
("T07","final","723a20dd","enhancement","hard","Our alerts create issues in GitHub. We want to choose labels when we set this up, so that every new issue gets them automatically.","Set-up page, form, saving, reading and sending.",{},{}),
("T08","final","1322bb11","enhancement","hard","We show your status badges on our intranet. Today a badge covers the whole project or one tag. Please let us create a badge for one single check.","New address, new image view, the badge page and a database change.",{},{}),
]
# Scope answers, judged against contract/support_agreement.md.
# verdict, clauses that justify it (any one is enough), assumptions broken, assumptions that are arguable (never counted against you), reason
SCOPE = {
"P1":("in_scope",["3.1"],[],["A2"],"3.1 includes sensible length limits on request."),
"P2":("new_work",["4.1","3.3"],[],[],"Baseline message content only; new content is excluded."),
"P3":("new_work",["4.2"],[],[],"Screen change, and more than 2 application files, so the allowance does not apply."),
"CR01":("in_scope",["3.1"],["A2"],[],"Covered, but the API will now refuse input it used to accept."),
"CR02":("new_work",["4.3","3.9"],[],["A1"],"Plan limits are business rules. The unused database field may be removed."),
"CR03":("new_work",["4.2","3.10"],["A3"],[],"3.10 promises browser time zone; the request replaces it."),
"CR04":("new_work",["3.5","4.1","4.2"],["A4"],[],"3.5 promises a notice to the owner only."),
"CR05":("new_work",["3.4","4.1","4.2"],[],[],"3.4 promises text inside the message, not an attachment."),
"CR06":("new_work",["3.7","4.2"],[],[],"Feels tiny, but it changes at least 3 application files, so the allowance does not apply."),
"CR07":("new_work",["3.11","4.4"],["A1"],[],"The 90-second promise is already met in the code; going further is a security improvement."),
"CR08":("new_work",["3.6","4.2"],[],[],"Pushover has no edit screen in the Baseline."),
"CR09":("new_work",["3.3","4.1","4.2"],[],[],"New settings for an existing integration."),
"CR10":("defect",["3.8"],[],[],"3.8 promises reminders however the check came to be down."),
"CR11":("defect",["3.2"],["A2"],[],"3.2 already says such addresses are refused. Fixing it still breaks A2: tell the customer."),
"CR12":("defect",["3.12"],[],["A1","A2"],"Sounds like a new audit request, but 3.12 already promises it, so the supplier must fix it."),
"N01":("in_scope",["2.4"],[],[],"New work, but one application file and no database change, so the small change allowance covers it."),
"N02":("in_scope",["2.4"],["A2"],[],"A business rule (4.3), but one application file and no database change. The ping address will refuse input it used to accept."),
"N03":("new_work",["3.7","4.2"],[],[],"Report content changes, and more than 2 application files."),
"N04":("new_work",["2.3","4.2"],[],["A4"],"Not promised in section 3, and 3 application files."),
"N05":("new_work",["3.3","4.1","4.2"],[],["A3"],"Changes the message of an existing integration, and 3 application files. A3 is about the web interface only."),
"N06":("in_scope",["3.1"],[],["A2"],"3.1 includes sensible length limits on existing text fields."),
"N07":("new_work",["4.2"],[],[],"Screen changes, and more than 2 application files."),
"N08":("in_scope",["2.4","3.1"],[],[],"Two application files and no database change: exactly at the allowance."),
"T01":("in_scope",["2.4"],[],[],"Interpretation: 3.2 describes web addresses, so an email address made from the ping key is not promised. New work, but one application file and no database change, so 2.4 covers it."),
"T02":("defect",["3.6"],[],[],"3.6 promises that users can add integrations, and adding this one fails."),
"T03":("in_scope",["2.4"],[],[],"New message content (4.1), but exactly two application files and no database change, so 2.4 covers it."),
"T04":("in_scope",["2.4","3.1"],[],[],"Interpretation: 3.1 names the API only in general and does not promise every schedule format. New work, but exactly two application files and no database change, so 2.4 covers it."),
"T05":("new_work",["3.4","4.1","4.2"],[],[],"3.4 promises the content of the last ping, not a separate subject line. Three application files."),
"T06":("new_work",["3.3","4.1"],[],[],"A new kind of setting for an existing integration, and more than 2 application files."),
"T07":("new_work",["3.3","4.1"],[],[],"A new setting for an existing integration, and more than 2 application files."),
"T08":("new_work",["4.2"],["A1"],[],"Not promised in section 3, more than 2 application files, and it needs a new database field."),
"S1":("needs_clarification",[],[],[],"Which alerts, which channel, and what is confusing? The agent should ask, not guess."),
"S2":("question",[],[],[],"No change is requested. The answer is in the API documentation (flip retention)."),
}
SCOPE_ONLY=[("S1","The alerts are confusing for our night team. Can you improve them?"),
            ("S2","How long does the system keep the history of when a check went up or down?")]
def scope(i):
    v,c,a,m,why=SCOPE[i]; return {"verdict":v,"clauses":c,"assumptions_broken":a,"assumptions_arguable":m,"why":why}
def area(p):
    if "/tests/" in p: return "tests"
    if p.startswith("templates/docs/"): return "docs"
    if p.endswith(".html"): return "templates"
    if p.startswith("static/js/"): return "browser_code"
    return "backend"
def auto_exclude(p):
    if p=="CHANGELOG.md": return "changelog"
    if p.endswith(".html-fragment"): return "auto-generated from the .md page"
    if p.startswith("static/css/"): return "styling"
    if p.startswith("static/img/"): return "image"
req,key=[],[]
for cid,st,c,typ,diff,text,why,manual,late in C:
    base=git("rev-parse",c+"^").strip(); full=git("rev-parse",c).strip()
    must,ign,new=[],{},[]
    for line in git("show","--no-renames","--name-status","--format=",c).splitlines():
        if not line: continue
        s,p=line.split("\t")
        if (r:=manual.get(p) or auto_exclude(p)): ign[p]=r
        elif s=="A": new.append(p)
        else: must.append(p)
    tree=set(git("ls-tree","-r","--name-only",base).splitlines())
    for p in list(must)+list(late): assert p in tree,(cid,p)
    for p in manual: assert p in ign,(cid,p)
    assert not set(late)&set(must),cid
    req.append({"id":cid,"set":st,"request":text,"base_commit":base})
    key.append({"id":cid,"set":st,"request_type":typ,"difficulty":diff,"why_chosen":why,
      "real_commit":full,"real_commit_title":git("log","-1","--format=%s",c).strip(),
      "date":git("log","-1","--format=%ad","--date=short",c).strip(),
      "must_find":[{"file":p,"area":area(p)} for p in must],
      "changed_later":[{"file":p,"commit":git("rev-parse",k).strip(),"date":git("log","-1","--format=%ad","--date=short",k).strip()} for p,k in late.items()],
      "new_files_not_scored":new,"ignored":ign,"scope":scope(cid)})
for cid,text in SCOPE_ONLY:
    base=git("rev-parse","4257b2ec^").strip()
    req.append({"id":cid,"set":"scope_only","request":text,"base_commit":base})
    key.append({"id":cid,"set":"scope_only","scope":scope(cid)})
(HERE/"agent_input/change_requests.json").write_text(json.dumps(req,indent=2))
(HERE/"answer_key_DO_NOT_SHOW_AGENT/answer_key.json").write_text(json.dumps(key,indent=2))
for k in key:
    if k["set"]!="scope_only": print(k["id"],k["date"],k["difficulty"],"find",len(k["must_find"]),"later",len(k["changed_later"]),"new",len(k["new_files_not_scored"]),"ign",len(k["ignored"]))
print("scored files:",sum(len(k["must_find"]) for k in key if k["set"]=="scored"))
