"""Marks predictions against the answer key.
Usage: python score.py predictions/agent.json [predictions/rag.json ...]     (--practice for P1-P3, --followup for N01-N08, --final for T01-T08)

A prediction file maps each request to its result:
  {"CR01": {"files": ["hc/api/views.py"], "verdict": "in_scope", "clauses": ["3.1"], "assumptions": ["A2"]}, ...}
A plain list of files also works if a version does not judge scope.

Found        = share of the really changed files that were predicted (recall)
Correct      = share of the predictions that were right (precision)
False alarms = predicted files that were not needed
Later        = files the developers only changed afterwards, found by the agent (bonus)
Ignored files (changelog, styling...) never help or hurt."""
import json, sys, pathlib
here=pathlib.Path(__file__).parent
args=[a for a in sys.argv[1:] if not a.startswith("--")]
if not args: sys.exit(__doc__)
want="practice" if "--practice" in sys.argv else "followup" if "--followup" in sys.argv else "final" if "--final" in sys.argv else "scored"
allkeys=json.loads((here/"answer_key_DO_NOT_SHOW_AGENT/answer_key.json").read_text(encoding="utf-8"))
key=[k for k in allkeys if k["set"]==want]
skey=key+([k for k in allkeys if k["set"]=="scope_only"] if want=="scored" else [])
snaps=here/"snapshots"
def norm(p):
    p=p.strip().replace("\\","/")
    return p[2:] if p.startswith("./") else p
def entry(pred,i):
    v=pred.get(i,[]); return v if isinstance(v,dict) else {"files":v}
summary=[]; scopes=[]
for path in args:
    pred=json.loads(pathlib.Path(path).read_text(encoding="utf-8")); name=pathlib.Path(path).stem
    print(f"\n=== {name} ===\n{'ID':5} {'Level':7} {'Found':>8} {'Correct':>8} {'False alarms':>13} {'Later':>6}  Missed")
    R=P=fa=lf=lt=inv=0; areas={}
    for k in key:
        must={m["file"]:m["area"] for m in k["must_find"]}; later={x["file"] for x in k["changed_later"]}
        neutral=set(k["ignored"])|later|set(k["new_files_not_scored"])
        got={norm(p) for p in entry(pred,k["id"]).get("files",[])}
        hit=got&set(must); wrong=got-set(must)-neutral
        base=snaps/k["id"]
        if base.exists(): inv+=sum(not (base/p).exists() for p in wrong)
        r=len(hit)/len(must); p=len(hit)/(len(hit)+len(wrong)) if hit or wrong else 0
        for f,a in must.items(): areas.setdefault(a,[0,0]); areas[a][1]+=1; areas[a][0]+=f in hit
        R+=r;P+=p;fa+=len(wrong);lf+=len(got&later);lt+=len(later)
        miss=sorted(set(must)-hit); more=f" +{len(miss)-3} more" if len(miss)>3 else ""
        print(f"{k['id']:5} {k['difficulty']:7} {len(hit):>3} of {len(must):<2} {p:>8.0%} {len(wrong):>13} {len(got&later) if later else '-':>6}  {', '.join(miss[:3])}{more}")
    n=len(key); R/=n;P/=n
    print("By area: "+", ".join(f"{a} {x}/{y}" for a,(x,y) in sorted(areas.items())))
    summary.append((name,R,P,2*R*P/(R+P) if R+P else 0,fa/n,f"{lf}/{lt}",inv))
    if any("verdict" in entry(pred,k["id"]) for k in skey):
        ok=cl=clt=ah=an=ax=asked=helped=0; wrongs=[]
        for k in skey:
            e=entry(pred,k["id"]); s=k["scope"]; v=e.get("verdict"); good=v==s["verdict"]; ok+=good
            q=e.get("asked") or []; asked+=bool(q); helped+=(not good) and s["verdict"] in q
            if not good: wrongs.append(f"{k['id']}: said {v}, should be {s['verdict']}")
            if s["clauses"]: clt+=1; cl+=good and bool(set(e.get("clauses",[]))&set(s["clauses"]))
            a=set(e.get("assumptions",[])); b=set(s["assumptions_broken"])
            an+=len(b); ah+=len(a&b); ax+=len(a-b-set(s["assumptions_arguable"]))
        scopes.append((name,f"{ok}/{len(skey)}",f"{cl}/{clt}",f"{ah}/{an}",ax,wrongs,asked,helped))
print(f"\nIMPACT\n{'Version':22} {'Found':>7} {'Correct':>8} {'F1':>6} {'False alarms/change':>20} {'Later':>6} {'Invented':>9}")
for s in summary: print(f"{s[0]:22} {s[1]:>7.0%} {s[2]:>8.0%} {s[3]:>6.2f} {s[4]:>20.1f} {s[5]:>6} {s[6]:>9}")
if scopes:
    print(f"\nSCOPE\n{'Version':22} {'Verdict right':>14} {'Right + clause':>15} {'Broken assumptions found':>25} {'Wrongly claimed':>16}")
    for s in scopes:
        print(f"{s[0]:22} {s[1]:>14} {s[2]:>15} {s[3]:>25} {s[4]:>16}")
        for w in s[5]: print("   "+w)
        if s[6]: print(f"   Asked the person one question in {s[6]} requests. Wrong answer, but the question names the right one: {s[7]}")
