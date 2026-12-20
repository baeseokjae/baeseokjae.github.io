import ctypes, json, os, subprocess, sys, time
PY=sys.executable; HERE=os.path.dirname(os.path.abspath(__file__)); CHILD=os.path.join(HERE,"child.py")
rows=[]
cmds={"stdin":[PY,CHILD,"stdin"],"bashread":["/bin/bash","-c",'read -r line; echo "READ_OK:$line"'],"devtty":[PY,CHILD,"devtty"]}
for mode,cmd in cmds.items():
    for t in range(3):
        t0=time.monotonic()
        try:
            p=subprocess.run(cmd,stdin=subprocess.PIPE,capture_output=True,timeout=2.0)
            rows.append({"mode":mode,"trial":t,"api":"subprocess.run(stdin=PIPE)","elapsed_s":round(time.monotonic()-t0,3),
                "still_running_at_budget":False,"exit_code":p.returncode,"stdout_bytes":len(p.stdout),
                "stderr_bytes":len(p.stderr),"stdout_head":p.stdout[:80].decode("utf8","backslashreplace"),
                "stderr_head":p.stderr[:80].decode("utf8","backslashreplace")})
        except subprocess.TimeoutExpired:
            rows.append({"mode":mode,"trial":t,"api":"subprocess.run(stdin=PIPE)","elapsed_s":round(time.monotonic()-t0,3),
                "still_running_at_budget":True,"exit_code":None,"stdout_bytes":None,"stderr_bytes":None,
                "stdout_head":"","stderr_head":""})
json.dump(rows,open(os.path.join(HERE,"evidence","pipe_stdin_supplement.json"),"w"),indent=1)
for r in rows: print(r["mode"],r["trial"],r["elapsed_s"],r["exit_code"],r["still_running_at_budget"],repr(r["stdout_head"]),repr(r["stderr_head"]))
