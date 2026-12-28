"""Deterministic progress-emitting stage used by the stdout-buffer experiment.

Emits TOTAL numbered progress lines on stdout (or stderr / a log file), one
tick per emitted line on a dedicated control pipe so the harness can kill at a
deterministic progress index regardless of how the arm under test buffers.
Standard library only, no network, no model.
"""
import logging
import os
import signal
import sys
import time

MODE = os.environ["MODE"]
TOTAL = int(os.environ.get("TOTAL", "200"))
SLEEP = float(os.environ.get("SLEEP", "0.003"))
CTL = int(os.environ["ROCKB_CTL_FD"])
LOGFILE = os.environ.get("LOGFILE", "")


def progress(i):
    return "PROGRESS %04d stage=parse item=alpha%03d" % (i, i)


def tick():
    os.write(CTL, b"x")


def handler(signum, frame):
    sys.stdout.flush()
    sys.stderr.flush()
    for h in logging.getLogger("stage").handlers:
        h.flush()
    os._exit(143)


if MODE == "reconfigure":
    sys.stdout.reconfigure(line_buffering=True)
if MODE == "sigterm_handler":
    signal.signal(signal.SIGTERM, handler)

if MODE == "logging_stream":
    log = logging.getLogger("stage")
    log.setLevel(logging.INFO)
    log.addHandler(logging.StreamHandler(sys.stderr))

    def emit(i):
        log.info(progress(i))
elif MODE == "logging_file":
    log = logging.getLogger("stage")
    log.setLevel(logging.INFO)
    log.addHandler(logging.FileHandler(LOGFILE, mode="w"))

    def emit(i):
        log.info(progress(i))
else:
    def emit(i):
        print(progress(i))

for i in range(1, TOTAL + 1):
    emit(i)
    tick()
    if SLEEP:
        time.sleep(SLEEP)
emit(9999)
tick()
