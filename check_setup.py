"""Checks whether this laptop is ready for the project. It changes nothing and never prints your keys.

  Step 1 (any time):          python check_setup.py
  Step 2 (after installing):  uv run --no-project python check_setup.py

Each line says OK, MISSING, or OPTIONAL. MISSING lines show the command that fixes them."""
import json, os, platform, shutil, subprocess, sys, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WIN, MAC = os.name == "nt", sys.platform == "darwin"
missing = []


def pick(win, mac, linux=None):
    return win if WIN else mac if MAC else (linux or mac)


def show(state, name, detail="", fix=""):
    print("  %-9s %-28s %s" % (state, name, detail))
    if state == "MISSING":
        missing.append(name)
    if fix and state != "OK":
        print("            fix: " + fix)


def run(*cmd):
    exe = shutil.which(cmd[0])
    if not exe:
        return None
    try:
        r = subprocess.run([exe] + list(cmd[1:]), capture_output=True, text=True, timeout=25)
        out = (r.stdout or r.stderr).strip()
        return out.splitlines()[0] if r.returncode == 0 and out else ("" if r.returncode == 0 else None)
    except Exception:
        return None


def reach(url):
    try:
        urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "setup-check"}), timeout=12)
        return True, ""
    except urllib.error.HTTPError:
        return True, ""          # the site answered, which is all we need
    except Exception as e:
        return False, type(e).__name__ + ": " + str(getattr(e, "reason", e))[:90]


print("\n1. THIS COMPUTER")
show("OK", "System", platform.platform())
free = shutil.disk_usage(str(HERE)).free / 1e9
show("OK" if free > 5 else "MISSING", "Free disk space", "%.0f GB free (5 GB needed)" % free,
     "" if free > 5 else "free up some space")

print("\n2. TOOLS")
uv = run("uv", "--version")
show("OK" if uv else "MISSING", "uv (installs Python for you)", uv or "",
     pick('powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"',
          "curl -LsSf https://astral.sh/uv/install.sh | sh") + "   then open a NEW terminal")
git = run("git", "--version")
show("OK" if git else "MISSING", "Git", git or "",
     pick("winget install --id Git.Git -e", "xcode-select --install", "sudo apt install git") + "   then open a NEW terminal")
if git:
    who, mail = run("git", "config", "--global", "user.name"), run("git", "config", "--global", "user.email")
    show("OK" if who and mail else "MISSING", "Git name and email", "" if not (who and mail) else "set",
         'git config --global user.name "Your Name"   and   git config --global user.email "you@example.com"')
agents = [n for n in ("codex", "claude", "cursor") if shutil.which(n)]
show("OK" if agents else "OPTIONAL", "Coding agent (terminal)", ", ".join(agents) or "none found; fine if you use one inside VS Code or a desktop app")
show("OK" if shutil.which("code") else "OPTIONAL", "VS Code", "" if shutil.which("code") else "not found in the terminal; fine if you open it from the menu")

print("\n3. INTERNET ACCESS (company laptops often block these)")
for label, url in (("Python packages", "https://pypi.org/simple/langgraph/"), ("GitHub", "https://github.com"),
                   ("Search model download", "https://huggingface.co")):
    ok, why = reach(url)
    need = "OPTIONAL" if "model" in label else "MISSING"   # RAG can fall back to keyword search
    show("OK" if ok else need, label, "" if ok else why, "" if ok else "try another network, or a personal laptop if this one is managed by your company")

print("\n4. PROJECT PACKAGES")
in_venv = sys.prefix != sys.base_prefix
v = sys.version_info
show("OK" if v >= (3, 12) else "MISSING", "Python", platform.python_version() + (" (project environment)" if in_venv else " (not the project environment)"),
     "uv venv --python 3.13")
ready = False
if v >= (3, 8):
    from importlib import metadata
    want = [l.strip().split("==") for l in (HERE / "requirements.txt").read_text(encoding="utf-8").splitlines() if "==" in l]
    bad = []
    for pkg, ver in want:
        try:
            have = metadata.version(pkg)
            if have != ver:
                bad.append("%s is %s, expected %s" % (pkg, have, ver))
        except metadata.PackageNotFoundError:
            bad.append(pkg + " not installed")
    ready = not any("not installed" in b for b in bad)
    show("OK" if not bad else "MISSING", "LangChain, LangGraph etc.", "%d of %d correct" % (len(want) - len(bad), len(want)),
         "uv venv --python 3.13   then   uv pip install -r requirements.txt")
    for b in bad[:12]:
        print("            - " + b)

print("\n5. DOES LANGGRAPH REALLY WORK? (no key needed)")
if ready and v >= (3, 12):
    try:
        sys.path.insert(0, str(HERE / "examples"))
        import verified_patterns
        trail = verified_patterns.run()
        show("OK", "Agent loop, pause, resume", " > ".join(trail))
    except Exception as e:
        show("MISSING", "Agent loop, pause, resume", type(e).__name__ + ": " + str(e)[:150], "send me this line")
else:
    print("  skipped   install the packages first")

print("\n6. YOUR MODEL")
env = {}
if (HERE / ".env").exists():
    for line in (HERE / ".env").read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, val = line.split("=", 1)
            env[k.strip()] = val.strip().strip("\"'")
    show("OK", ".env file")
else:
    show("MISSING", ".env file", "", pick("copy .env.example .env", "cp .env.example .env") + "   then fill in your key")
have = all(env.get(k) for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"))
if (HERE / ".env").exists():
    show("OK" if have else "MISSING", "Model settings", env.get("LLM_MODEL", "") if have else "", "fill in LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in .env")
if have and ready:
    try:
        from langchain_openai import ChatOpenAI
        from pydantic import BaseModel

        class Answer(BaseModel):
            """The capital city."""
            city: str

        def search_code(query: str) -> str:
            """Search the project source code for a piece of text."""
            return ""

        llm = ChatOpenAI(base_url=env["LLM_BASE_URL"], api_key=env["LLM_API_KEY"], model=env["LLM_MODEL"], timeout=60, max_retries=1)
        llm.invoke("Reply with the word ready.")
        show("OK", "Model replies")
        r = llm.bind_tools([search_code]).invoke("Use the search_code tool to look for 'timezone'.")
        show("OK" if r.tool_calls else "MISSING", "Model can call tools", "", "" if r.tool_calls else "choose a model whose page says it supports function or tool calling")
        a = llm.with_structured_output(Answer, method="function_calling").invoke("What is the capital of India?")
        show("OK" if a else "MISSING", "Model can fill in a form", a.city if a else "", "" if a else "choose a different model")
    except Exception as e:
        msg = str(e).replace(env["LLM_API_KEY"], "***")
        show("MISSING", "Model test", type(e).__name__ + ": " + msg[:170], "401 = wrong key, 404 = wrong model name, 402 or 429 = no credit or too many requests")

print("\n7. PROJECT DATA")
show("OK" if (HERE / "healthchecks" / ".git").exists() else "MISSING", "Healthchecks source", "", "git clone https://github.com/healthchecks/healthchecks")
ids = [r["id"] for r in json.loads((HERE / "agent_input" / "change_requests.json").read_text(encoding="utf-8"))]
n = sum((HERE / "snapshots" / i).exists() for i in ids)
show("OK" if n == len(ids) else "MISSING", "Snapshots", "%d of %d" % (n, len(ids)), "uv run --no-project python make_snapshots.py healthchecks snapshots")
show("OK" if env.get("GITHUB_TOKEN") and env.get("GITHUB_REPO") else "OPTIONAL", "GitHub issue creation", "" if env.get("GITHUB_TOKEN") else "not set; the app will do a dry run")

print("\n" + ("READY. Everything required is in place." if not missing else "NOT READY YET. Still missing: " + ", ".join(missing)) + "\n")
