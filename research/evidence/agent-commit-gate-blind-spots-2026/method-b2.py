import subprocess,os,json,shutil
B=os.path.join(os.environ['TMPDIR'],'gate','r3')
def sh(a):
    p=subprocess.run(a,cwd=B,capture_output=True,text=True); return p.returncode,(p.stdout+p.stderr).strip()
def fresh(gi=''):
    if os.path.isdir(B): shutil.rmtree(B)
    os.makedirs(B+"/logs"); sh(['git','init','-q','-b','main'])
    sh(['git','config','user.email','a@b.c']); sh(['git','config','user.name','t'])
    open(B+'/t.txt','w').write('b\n')
    if gi: open(B+'/.gitignore','w').write(gi)
    sh(['git','add','-A']); sh(['git','commit','-q','-m','base'])
    open(B+'/logs/run.log','w').write('x\n')
out=[]
# case 1: rule in repo .gitignore, plus negation
for gi,label,setup in [('logs/\n!logs/keep.json\n','repo .gitignore',None),
                       ('','.git/info/exclude',lambda: open(B+'/.git/info/exclude','a').write('logs/\n')),
                       ('','core.excludesFile',None)]:
    fresh(gi)
    if label=='core.excludesFile':
        p=B+'_gx'; open(p,'w').write('logs/\n'); sh(['git','config','core.excludesFile',p])
    if setup: setup()
    rc,o=sh(['git','check-ignore','-v','logs/run.log']); out.append({'case':label,'rc':rc,'out':o})
    rc,o=sh(['git','check-ignore','-v','logs/keep.json']); out.append({'case':label+'(keep.json)',"rc":rc,'out':o})
# negation vs parent rule: repo .gitignore with logs/ and !logs/keep.json
fresh('logs/\n!logs/keep.json\n'); open(B+'/logs/keep.json','w').write('{}')
for args in (['git','check-ignore','-v','logs/keep.json'],['git','check-ignore','-v','--no-index','logs/keep.json'],['git','status','--porcelain','logs/keep.json'],['git','ls-files','-o','--exclude-standard']):
    rc,o=sh(args); out.append({'case':'negation','cmd':' '.join(args),'rc':rc,'out':o})
# two-assertion gate after add -A
TA=[]
for st,path in [('S1 untracked','new.txt'),('S2 staged','new.txt'),('S3 modified','tracked.txt'),('S4 deleted','src/keep.py'),('S5 ignored','logs/run.log'),('S6 negated','logs/keep.json')]:
    fresh('logs/\n!logs/keep.json\n')
    os.makedirs(B+'/src',exist_ok=True)
    if st=='S1 untracked': open(B+'/'+path,'w').write('a\n')
    if st=='S2 staged': open(B+'/'+path,'w').write('a\n'); sh(['git','add',path])
    if st=='S3 modified': open(B+'/tracked.txt','a').write('c\n'); path='tracked.txt'
    if st=='S4 deleted': os.remove(B+'/t.txt'); path='t.txt'
    if st=='S5 ignored': open(B+'/'+path,'w').write('x\n')
    if st=='S6 negated': open(B+'/'+path,'w').write('{}\n')
    add_rc,_=sh(['git','add','-A'])
    a1rc,a1out=sh(['git','ls-files','--error-unmatch',path])
    d_rc,_=sh(['git','diff','--quiet','HEAD'])
    c_rc,_=sh(['git','commit','-q','-m','x'])
    tree=sh(['git','ls-tree','-r','--name-only','HEAD'])[1]
    TA.append({'state':st,'path':path,'add_rc':add_rc,'assert1_tracked_rc':a1rc,'assert2_diffHEAD_rc':d_rc,'commit_rc':c_rc,'in_commit':path in tree.split('\n')})
json.dump({'B2':out,'two_assertion':TA,'at':sh(['date','-u','+%Y-%m-%dT%H:%M:%SZ'])[1]},open('b2.json','w'),indent=1)
print('B2:')
for o in out: print(' ',o['case'],'|',o.get('cmd','check-ignore'),'=> rc',o['rc'],'|',o['out'][:100])
print('\ntwo-assertion gate (path = the artifact the agent claims):')
for t in TA: print(' ',t['state'],t['path'],'tracked_rc',t['assert1_tracked_rc'],'diffHEAD_rc',t['assert2_diffHEAD_rc'],'in_commit',t['in_commit'])
