# Checks every `cli-anything-inkstitch ...` invocation and --flag named in
# skills/*/SKILL.md and skills/*/references/*.md against the real Click tree and
# the mined param schema. Run from the repository root (P9-3).
"""Check every `cli-anything-inkstitch ...` invocation in skills/*/SKILL.md
resolves to a real Click command and every --flag exists on it."""
import re, shlex, sys, glob, json
import click
from cli_anything_inkstitch.cli import root

GLOBAL = {o for p in root.params for o in p.opts}
def schema_params():
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        s = load_schema()
    except Exception:
        try:
            import subprocess
            out = subprocess.run(["cli-anything-inkstitch","--json","schema","list-params"],capture_output=True,text=True).stdout
            s = json.loads(out)
        except Exception:
            return None
    names=set()
    for stv in s['stitch_types'].values(): names|=set(stv.get('params',{}))
    return names
    def walk(o):
        if isinstance(o,dict):
            for k,v in o.items():
                if k in ("name","param") and isinstance(v,str): names.add(v)
                walk(v)
        elif isinstance(o,list):
            for v in o: walk(v)
    walk(s); return names
SP = schema_params()

def cmds_in(text):
    out=[]
    # code blocks
    for blk in re.findall(r"```[a-z]*\n(.*?)```", text, re.S):
        blk = blk.replace("\\\n"," ")
        for ln in blk.splitlines():
            ln = ln.split(" #")[0]
            for m in re.finditer(r"cli-anything-inkstitch(\s[^|;&]*)?", ln):
                if not ln.lstrip().startswith("#"): out.append(m.group(0))
    for m in re.finditer(r"`(cli-anything-inkstitch [^`]+)`", text):
        out.append(m.group(1))
    groups='|'.join(root.commands)
    for m in re.finditer(r"`((?:%s) [a-z][^`]*)`"%groups, text):
        out.append('cli-anything-inkstitch '+m.group(1))
    for blk in re.findall(r"```[a-z]*\n(.*?)```", text, re.S):
        blk = re.sub(r"\\\n\s*"," ",blk)
        for ln in blk.splitlines():
            s=ln.strip().lstrip('#').strip()
            s=re.sub(r"^(Adjust with|Or bulk-pad|then):\s*","",s)
            if re.match(r"(%s) [a-z]"%groups, s): out.append('cli-anything-inkstitch '+s.split(' #')[0])
    return out

problems=[]; n=0
for f in sorted(glob.glob("skills/*/SKILL.md")+glob.glob("skills/*/references/*.md")):
    t=open(f).read()
    for c in cmds_in(t):
        n+=1
        try: toks=shlex.split(c)
        except ValueError: toks=c.split()
        toks=toks[1:]
        cmd=root; path=[]
        i=0
        while i<len(toks):
            tk=toks[i]
            if tk.startswith("-"):
                i+=1
                # global options taking value
                if tk in ("-p","--project","--inkstitch-binary") and isinstance(cmd,click.Group): i+=1
                if not isinstance(cmd,click.Group): break
                continue
            if isinstance(cmd,click.Group):
                sub=cmd.commands.get(tk)
                if sub is None:
                    if tk.startswith("<") or tk.startswith("$") or tk in ("...",): break
                    problems.append((f,c,f"unknown command '{tk}' under '{' '.join(path) or 'root'}'")); cmd=None; break
                cmd=sub; path.append(tk); i+=1
            else: break
        if cmd is None: continue
        if isinstance(cmd,click.Group):
            if path: problems.append((f,c,f"'{' '.join(path)}' is a group, no subcommand")) if len(toks)>len(path) and not toks[len(path)].startswith('-') else None
            continue
        opts={o for p in cmd.params for o in p.opts+getattr(p,'secondary_opts',[])}|GLOBAL
        allow_extra = cmd.context_settings.get("ignore_unknown_options") or cmd.context_settings.get("allow_extra_args")
        for tk in toks:
            if tk.startswith("--"):
                fl=tk.split("=")[0]
                if fl in opts or fl=="--help": continue
                if allow_extra:
                    nm=fl[2:]
                    if SP is not None and nm not in SP and nm.replace('-','_') not in SP:
                        problems.append((f,c,f"param '{nm}' not in engine schema"))
                    continue
                problems.append((f,c,f"unknown flag {fl} on '{' '.join(path)}'"))
print(f"{n} invocations checked; schema params: {len(SP) if SP else None}")
seen=set()
for f,c,p in problems:
    k=(f,p)
    if k in seen: continue
    seen.add(k); print(f"{f}: {p}\n    {c.strip()[:140]}")
