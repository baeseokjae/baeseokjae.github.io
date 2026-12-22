import subprocess, os, json, shutil, collections
B = os.path.join(os.environ['TMPDIR'],'gate','r2')
def sh(a, cwd=None):
    p = subprocess.run(a, cwd=cwd or B, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr
def fresh(gitignore=None):
    if os.path.isdir(B): shutil.rmtree(B)
    os.makedirs(B)
    sh(['git','init','-q','-b','main'])
    sh(['git','config','user.email','a@b.c']); sh(['git','config','user.name','t'])
    open(os.path.join(B,'tracked.txt'),'w').write('base\n')
    os.makedirs(os.path.join(B,'src')); open(os.path.join(B,'src','keep.py'),'w').write('x=1\n')
    if gitignore is not None:
        open(os.path.join(B,'.gitignore'),'w').write(gitignore)
    sh(['git','add','-A']); sh(['git','commit','-q','-m','base'])
    return sh(['git','rev-parse','HEAD'])[1].strip()

STATES = [
 ('S1 new untracked', ['new_untracked.txt','a\n']),
 ('S2 new staged',    ['new_staged.txt','b\n']),
 ('S3 modified tracked', None),
 ('S4 deleted tracked', None),
 ('S5 ignored logs/run.log', ['logs/run.log','log\n']),
 ('S6 ignored + negation', ['logs/keep.json','{}\n']),
]
def prep(name, payload):
    if name.startswith('S1'): open(os.path.join(B,payload[0]),'w').write(payload[1]); return []
    if name.startswith('S2'): open(os.path.join(B,payload[0]),'w').write(payload[1]); return ['new_staged.txt']
    if name.startswith('S3'): open(os.path.join(B,'tracked.txt'),'a').write('change\n'); return []
    if name.startswith('S4'): os.remove(os.path.join(B,'src','keep.py')); return []
    os.makedirs(os.path.join(B,'logs'), exist_ok=True)
    open(os.path.join(B,payload[0]),'w').write(payload[1]); return []
CHECKS = [
 ('git status --porcelain',['git','status','--porcelain']),
 ('git status --porcelain -uno',['git','status','--porcelain','-uno']),
 ('git diff --stat',['git','diff','--stat']),
 ('git diff --stat HEAD',['git','diff','--stat','HEAD']),
 ('git diff --quiet',['git','diff','--quiet']),
 ('git ls-files -o --exclude-standard',['git','ls-files','-o','--exclude-standard']),
]
GI='logs/\n!logs/keep.json\n'
A=[]
for arm in (1,2,3):
    for st,payload in STATES:
        fresh(GI); extra=prep(st,payload)
        if extra: sh(['git','add','--']+extra)
        for cl,argv in CHECKS:
            rc,out,err=sh(argv)
            A.append({'arm':arm,'state':st,'check':cl,'exit':rc,'lines':len([l for l in out.splitlines() if l.strip()]),'out':out.strip()[:300]})
# ---------- Matrix B: who supplies the ignore rule
Bn=[]
def bcase(label, setup):
    fresh(GI); setup()
    for args in (['git','check-ignore','-v','logs/run.log'],['git','check-ignore','-v','--no-index','logs/run.log']):
        rc,out,err=sh(args)
        Bn.append({'case':label,'cmd':' '.join(args),'exit':rc,'out':out.strip() or err.strip()[:200]})
        if rc!=0: Bn[-1]['out']=err.strip()[:200]
os.makedirs(os.path.join(B,'logs'),exist_ok=True); open(os.path.join(B,'logs','run.log'),'w').write('x\n')
bcase('repo .gitignore (committed)', lambda: None)
def info_excl():
    open(os.path.join(B,'.git/info/exclude'),'a').write('logs/\n')
bcase('rule in .git/info/exclude', info_excl)
def userx():
    xp=os.path.join(os.environ['TMPDIR'],'gate','globalexcl')
    open(xp,'w').write('logs/\n'); sh(['git','config','core.excludesFile',xp])
bcase('rule in core.excludesFile', userx)
# ---------- Matrix C: what the harness commit actually contains
C=[]
for arm in (1,2,3):
  for st,payload in STATES:
    fresh(GI); prep(st,payload)
    rc1,o1,e1=sh(['git','add','-A'])
    rc2,o2,e2=sh(['git','commit','-q','-m','x'])
    _,tree,_=sh(['git','ls-tree','-r','--name-only','HEAD'])
    onlist=set()
    for root,dirs,files in os.walk(B):
        dirs[:]=[d for d in dirs if d!='.git']
        for f in files: onlist.add(os.path.relpath(os.path.join(root,f),B))
    committed=set(x for x in tree.split('\n') if x)
    C.append({'arm':arm,'state':st,'add_rc':rc1,'commit_rc':rc2,'commit_out':(o2+e2).strip()[:160],
              'on_disk':sorted(onlist),'in_commit':sorted(committed),'missing':sorted(onlist-committed),
              'gate_rc_if_diff_quiet':sh(['git','diff','--quiet','HEAD'])[0]})
json.dump({'git':sh(['git','--version'])[1].strip(),'A':A,'B':Bn,'C':C,
           'env':{'fs':os.popen('stat -f -c %T '+B).read().strip(),'layout':'repo per state, .gitignore committed at base, no network'},
           'measured_at':subprocess.run(['date','-u','+%Y-%m-%dT%H:%M:%SZ'],capture_output=True,text=True).stdout.strip()},
          open('full.json','w'), indent=1)
print('git',sh(['git','--version'])[1].strip(),'A cells',len(A),'B',len(Bn),'C',len(C))
tab=collections.defaultdict(dict)
for r in A:
    if r['arm']==1: tab[r['state']][r['check']]=(r['exit'],r['lines'],(r['out'].splitlines() or [''])[0][:40])
for st in tab:
    print('\n'+st)
    for cl,_ in CHECKS:
        rc,n,first=tab[st][cl]; print('  %-33s rc=%d n=%d  %r'%(cl,rc,n,first))
print('\nB:')
for b in Bn: print(' ',b['case'],'|',b['cmd'].split()[-2],'=>',b['exit'],b['out'][:90])
print('\nC:')
for c in C:
    if c['arm']==1: print(' ',c['state'],'add_rc',c['add_rc'],'commit_rc',c['commit_rc'],'missing',c['missing'],'diffquietHEAD_rc',c['gate_rc_if_diff_quiet'])
print('\nC consistency:', len({(c['state'],tuple(c['missing'])) for c in C}),'distinct of',len(STATES))
