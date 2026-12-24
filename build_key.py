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
