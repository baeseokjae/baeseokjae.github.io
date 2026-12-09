#!/usr/bin/env python3
"""Bounded file-descriptor leak probe (stdlib only). Runs each cell in a forked
child with a lowered RLIMIT_NOFILE so the harness process is untouched."""
import json, os, resource, subprocess, sys, time

OUT = sys.argv[1]
LIMITS = [64, 256, 1024]
TRIALS = 3

def fdcount():
    return len(os.listdir('/proc/self/fd'))

def cell(mode, limit):
    base = fdcount()
    first_fail = None
    rows = []
    procs = []
    start = time.time()
    n = 200 if mode == 'retain_pipes' else 60
    for i in range(1, n + 1):
        before = fdcount()
        err = None
        try:
            if mode == 'retain_pipes':
                p = subprocess.Popen(['true'], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                procs.append(p)
            elif mode == 'devnull':
                p = subprocess.Popen(['true'], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                procs.append(p)
            elif mode == 'run_capture':
                subprocess.run(['true'], capture_output=True)
            elif mode == 'close_join':
                p = subprocess.Popen(['true'], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                for f in (p.stdin, p.stdout, p.stderr):
                    f.close()
                p.wait()
        except OSError as exc:
            err = {'errno': exc.errno, 'strerror': exc.strerror, 'repr': repr(exc)}
            if first_fail is None:
                first_fail = {'call': i, 'fds': before, 'error': err}
        after = fdcount()
        rows.append({'call': i, 'before': before, 'after': after, 'delta': after - before,
                     'error': err})
        if err and mode != 'retain_pipes':
            break
        if mode == 'retain_pipes' and first_fail and i >= first_fail['call'] + 2:
            break
    # does gc reclaim handles still referenced by the registry?
    gc_before = fdcount()
    import gc
    gc.collect()
    gc_after = fdcount()
    # what fails first after exhaustion: open() or pipe()?
    post = None
    if first_fail:
        try:
            os.open('/dev/null', os.O_RDONLY)
            post = {'open': 'ok'}
        except OSError as exc:
            post = {'open': {'errno': exc.errno, 'strerror': exc.strerror}}
    # drop the registry, then gc: are the pipe fds reclaimed?
    procs.clear()
    gc.collect()
    drop_after = fdcount()
    for p in list(procs):
        try: p.kill()
        except Exception: pass
    return {'mode': mode, 'limit': limit, 'base_fds': base,
            'end_fds_with_registry': gc_before, 'fds_after_gc_with_registry': gc_after,
            'fds_after_gc_registry_dropped': drop_after,
            'first_failure': first_fail, 'post_exhaustion_open': post,
            'observed_calls': len(rows), 'elapsed_s': round(time.time() - start, 3),
            'rows_sample': rows[:3] + rows[-3:] if len(rows) > 6 else rows}

def run_isolated(mode, limit, tag):
    path = f'{OUT}.{tag}.json'
    pid = os.fork()
    if pid == 0:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (limit, limit))
            data = cell(mode, limit)
            with open(path, 'w') as fh:
                json.dump(data, fh)
        except BaseException as exc:
            with open(path, 'w') as fh:
                json.dump({'fatal': repr(exc), 'mode': mode, 'limit': limit}, fh)
        os._exit(0)
    os.waitpid(pid, 0)
    with open(path) as fh:
        return json.load(fh)

def main():
    data = {
        'host_python': sys.version,
        'platform': sys.platform,
        'soft_limit_inherited': resource.getrlimit(resource.RLIMIT_NOFILE)[0],
        'hard_limit_inherited': resource.getrlimit(resource.RLIMIT_NOFILE)[1],
        'method': 'fork + RLIMIT_NOFILE lowered in child; fds counted via /proc/self/fd',
        'cells': [],
    }
    for mode in ('run_capture', 'retain_pipes', 'devnull', 'close_join'):
        for limit in LIMITS:
            if mode != 'retain_pipes' and limit != 64:
                continue
            for t in range(TRIALS):
                data['cells'].append(run_isolated(mode, limit, f'{mode}-{limit}-{t}'))
    with open(OUT, 'w') as fh:
        json.dump(data, fh, indent=2)
    print(json.dumps({'out': OUT, 'cells': len(data['cells'])}))

if __name__ == '__main__':
    main()
