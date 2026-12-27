"""Smoke test for exercise pages: renders every question of every set (several runs)
and checks content consistency. Usage: python3 selftest.py <index.html>..."""
import glob, html, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

CAMPUS_STUB = """<script>window.Campus={progress:()=>({}),setProgress(){},answer(){},result(){},flagged:()=>false,report:()=>Promise.resolve(true),repeatCard:()=>null,init(){},start(){}};
window.I18n={t:k=>k,has:()=>true,name:v=>v,percent:x=>Math.round(x*100)+" %",number:x=>String(x),date:x=>String(x),time:x=>String(x),days:n=>String(n),locale:"en",locales:["en"],ready:Promise.resolve({})};</script>"""
PROBE = r'''
window.onerror=(m,src,l)=>{document.body.setAttribute("data-test","ERR "+m+" @"+l)};
go("module", MODULES[0]);
(function(){
 const out=[], probs=[]; let nq=0;
 try{
  for (const m of MODULES){
   go("learn",m);
   for (const s of m.sets){
    if (s.tier !== undefined && !(Number.isInteger(s.tier) && s.tier >= 1)) probs.push(s.id+": tier must be a whole number from 1 (ADR-0020)");
    for (let run=0; run<6; run++){
     const qs=s.qs();
     runQuiz(m,s,qs,false);
     qs.forEach((q,i)=>{
      current.idx=i; showQ(); nq++;
      if(!TYPES[q.t]) probs.push(s.id+": unknown type "+q.t);
      if(q.t==="mc"){ if(new Set(q.o).size!==q.o.length) probs.push(s.id+": duplicate mc option in «"+q.q.replace(/<[^>]+>/g,"")+"» "+JSON.stringify(q.o)); }
      if(q.t==="in"){ const sol=(q.nospace||/</.test(q.sol||"")||/ Fr\.$/.test(q.sol||"")) ? q.a[0] : (q.sol||q.a[0]); const typed = q.nospace ? sol.replace(/([+\-=])/g," $1 ").replace(/\s+/g," ").trim() : sol; const chk = q.nospace ? typed.replace(/\s+/g,"").replace(/−/g,"-").replace(/[·*]/g,"") : (q.num ? (q.sol||q.a[0]).trim().replace(/\s*[^\d\s,.\-−][^\d]*$/,"") : typed); if(checkText(chk,q.a)!=="ok") probs.push(s.id+": sol not accepted «"+sol+"» "+JSON.stringify(q.a)); }
      if(q.t==="match"){ const l=q.pairs.map(p=>p[0]), r=q.pairs.map(p=>p[1]); if(new Set(l).size!==l.length||new Set(r).size!==r.length) probs.push(s.id+": duplicate match side "+JSON.stringify(q.pairs)); }
      if(q.t==="tap"){ const toks=q.s.split(" ").map(t=>t.replace(/[.,!?;:«»]/g,"").toLowerCase()); q.a.forEach(a=>{ if(!toks.includes(a)) probs.push(s.id+": tap answer not in sentence: "+a+" | "+q.s); }); }
      if(q.t==="sort"){ q.items.forEach(([w,c])=>{ if(!q.cats.includes(c)) probs.push(s.id+": sort cat "+c); }); }
     });
    }
   }
  }
  out.push("questions rendered: "+nq);
 }catch(e){ out.push("ERR "+e.stack); }
 out.push(probs.length? "PROBLEMS:\n  "+[...new Set(probs)].join("\n  ") : "no problems");
 document.body.setAttribute("data-test", out.join(" | "));
})();
'''

def find_browser():
    """Chromium from the PATH, else the newest one installed by Playwright (see README)."""
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        if shutil.which(name):
            return shutil.which(name)
    found = []
    for cache in (os.environ.get("PLAYWRIGHT_BROWSERS_PATH"), "~/.cache/ms-playwright", "~/Library/Caches/ms-playwright"):
        for pattern in ("chromium_headless_shell-*/*/*headless*shell", "chromium-*/chrome-linux*/chrome",
                        "chromium-*/chrome-mac*/*.app/Contents/MacOS/*"):
            found += glob.glob(os.path.join(os.path.expanduser(cache or "/nonexistent"), pattern))
    found = [f for f in found if os.path.isfile(f) and os.access(f, os.X_OK)]
    return max(found, key=lambda f: int((re.search(r"-(\d+)/", f) or [0, 0])[1]), default=None)


def check(path):
    src = open(path, encoding="utf-8").read()
    assert src.count('\nCampus.start();\n') == 1, path
    page = src.replace('<script src="../../i18n.js"></script>', '').replace('<script src="../../campus.js"></script>', CAMPUS_STUB).replace('\nCampus.start();\n', "\n" + PROBE.replace('go("module", MODULES[0]);', 'Campus.init(); go("module", MODULES[0]);', 1) + "\n")
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(page); tmp = f.name
    try:
        dom = subprocess.run([BROWSER, "--headless", "--disable-gpu", "--dump-dom", "file://" + tmp],
                             capture_output=True, text=True, timeout=120).stdout
    except subprocess.TimeoutExpired:
        return "NO RESULT (timeout)"
    finally:
        os.unlink(tmp)
    m = re.search(r'data-test="([^"]*)"', dom)
    return html.unescape(m.group(1)) if m else "NO RESULT"


# exit status: 0 = every page without problems, 1 = problems or no result, 2 = no browser or no page
BROWSER = find_browser()
if __name__ == "__main__":
    if sys.argv[1:] == ["--browser"]:
        print(BROWSER or "none"); sys.exit(0 if BROWSER else 2)
    if not BROWSER:
        print("selftest: no Chromium found (chromium, google-chrome or: playwright install chromium)", file=sys.stderr); sys.exit(2)
    if not sys.argv[1:]:
        print("selftest: no pages given", file=sys.stderr); sys.exit(2)
    ok = True
    with ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) // 2))) as pool:   # one browser per page, a few at a time
        for path, result in zip(sys.argv[1:], pool.map(check, sys.argv[1:])):
            print("==", os.path.basename(os.path.dirname(path)) + ":", result)
            ok = ok and result.endswith("no problems")
    sys.exit(0 if ok else 1)
