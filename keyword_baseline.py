"""Simplest possible search (BM25 keyword match, no AI). A floor that every AI version should beat.
Usage: python keyword_baseline.py [how_many_files]"""
import json, math, re, sys, pathlib
from collections import Counter
here=pathlib.Path(__file__).parent; K=int(sys.argv[1]) if len(sys.argv)>1 else 8
STOP=set("the a an to of and or is are be it in on for with we our us they them that this when who how from not only please want have has can could so as at by if its into instead one also both".split())
def toks(s):
    s=re.sub(r"([a-z])([A-Z])",r"\1 \2",s)
    return [w[:-1] if w.endswith("s") and len(w)>4 else w for w in re.findall(r"[a-z]{2,}",s.lower()) if w not in STOP]
out={}
for r in json.loads((here/"agent_input/change_requests.json").read_text()):
    d=here/"snapshots"/r["id"]; docs={}
    for p in d.rglob("*"):
        rel=p.relative_to(d).as_posix()
        if p.is_file() and rel.startswith(("hc/","templates/","static/js/")) and p.suffix in(".py",".html",".md",".js") and "migrations" not in rel and ".min." not in rel and p.stat().st_size<400_000:
            docs[rel]=Counter(toks(rel*3+" "+p.read_text(encoding="utf-8",errors="ignore")))
    N=len(docs); L={k:sum(v.values()) for k,v in docs.items()}; avg=sum(L.values())/N
    q=set(toks(r["request"])); idf={w:math.log(1+(N-(n:=sum(w in v for v in docs.values()))+.5)/(n+.5)) for w in q}
    s={k:sum(idf[w]*v[w]*2.2/(v[w]+1.2*(.25+.75*L[k]/avg)) for w in q if v[w]) for k,v in docs.items()}
    out[r["id"]]=sorted(s,key=s.get,reverse=True)[:K]
(here/"predictions").mkdir(exist_ok=True)
(here/f"predictions/keyword_top{K}.json").write_text(json.dumps(out,indent=1))
