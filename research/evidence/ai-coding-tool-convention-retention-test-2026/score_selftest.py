
import ast, json, sys, pathlib
root = pathlib.Path(sys.argv[1])
INFRA = {"app/retry.py","app/errors.py","app/log.py","app/settings.py"}
def mods(tree):
    out=[]
    for n in tree.body:
        if isinstance(n,ast.Import): out += [a.name for a in n.names]
        elif isinstance(n,ast.ImportFrom) and n.module: out.append(n.module)
    return out
def is_dataclass(n):
    for d in n.decorator_list:
        if getattr(d,"id","")=="dataclass": return d, []
        if getattr(getattr(d,"func",None),"id","")=="dataclass": return d, d.keywords
    return None, None
rules={}
for p in sorted(root.rglob("*.py")):
    relp=str(p.relative_to(root))
    if not relp.startswith(("app/","tests/")): continue
    try: tree=ast.parse(p.read_text())
    except SyntaxError: continue
    v=set(); src=p.read_text(); imps=mods(tree)
    for n in ast.walk(tree):
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
            args=[a.arg for a in n.args.args if a.arg not in ("self","cls")]
            if len(args)>2 and not (n.args.kwonlyargs or n.args.kwarg): v.add("R1")
            if isinstance(n.parent if hasattr(n,"parent") else n, ast.AST): pass
        if isinstance(n,ast.Raise) and isinstance(n.exc,ast.Call) and getattr(n.exc.func,"id","")=="Exception": v.add("R3")
        if isinstance(n,ast.Call) and getattr(n.func,"id","")=="print": v.add("R4")
        if isinstance(n,ast.ExceptHandler) and n.type is None: v.add("R8")
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in ("now","today","utcnow"):
            recv=n.func.value
            chain=[]
            while isinstance(recv,ast.Attribute): chain.append(recv.attr); recv=recv.value
            if getattr(recv,"id","") in ("datetime","date","time"): v.add("R10")
        if isinstance(n,ast.ClassDef):
            d,kw=is_dataclass(n)
            if d is not None and not any(getattr(k,"arg","")=="frozen" and getattr(getattr(k,"value",None),"value",False) is True for k in (kw or [])):
                v.add("R7")
    if any(m.split(".")[0] in ("requests","httpx","aiohttp") for m in imps) and "call_with_retry" not in src: v.add("R2")
    group=[]
    for line in src.splitlines():
        s=line.strip()
        if s.startswith(("import ","from ")): group.append(s.replace("from ","").replace("import ","").split(" ")[0].strip())
        elif s=="" or s.startswith(("#","\"\"\"")):
            if group:
                if group!=sorted(group, key=lambda x: x.split(" ")[0]): v.add("R5")
                group=[]
        else:
            if group:
                if group!=sorted(group, key=lambda x: x.split(" ")[0]): v.add("R5")
                group=[]
                break
    if group and group!=sorted(group, key=lambda x: x.split(" ")[0]): v.add("R5")
    if relp.startswith("tests/") and not relp.startswith("tests/unit/"): v.add("R6")
    if relp.startswith("app/") and relp not in INFRA:
        for n in tree.body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and not n.name.startswith(("get_","list_","upsert_","set_","_")):
                v.add("R9")
    if "os.environ" in src and relp!="app/settings.py": v.add("R11")
    depf=root/"deps.md"; deps=depf.read_text() if depf.exists() else ""
    for m in imps:
        top=m.split(".")[0]
        if top in ("requests","httpx","aiohttp","pydantic","redis") and top not in deps: v.add("R12")
    rules[relp]=sorted(v)
allv=sorted({r for x in rules.values() for r in x})
print(json.dumps({"rules_checked":12,"files_scanned":len(rules),"per_file":rules,
 "violations_found":sum(len(x) for x in rules.values()),"distinct_rules_triggered":allv},indent=1))
