#!/usr/bin/env python3
"""Child program with three input-consuming modes. Stdlib only.

modes:
  stdin    - read stdin to EOF, report byte count on stdout
  bashread - handled by bash wrapper in the driver, not by this script
  devtty   - open /dev/tty, write 'Password: ', read one line
"""
import errno
import os
import sys


def read_stdin():
    data = sys.stdin.readline()
    n = len(data)
    sys.stdout.write("STDIN_EOF_BYTES=%d\n" % n)
    sys.stdout.flush()
    return 0


def read_devtty():
    try:
        fd = os.open("/dev/tty", os.O_RDWR)
    except OSError as exc:
        sys.stderr.write("DEVTTY_OPEN_FAILED errno=%d name=%s msg=%s\n"
                         % (exc.errno, errno.errorcode.get(exc.errno, "?"), exc.strerror))
        sys.stderr.flush()
        return 6
    os.write(fd, b"Password: ")
    line = os.read(fd, 4096)
    os.write(fd, b"\n")
    os.close(fd)
    sys.stdout.write("DEVTTY_READ_BYTES=%d\n" % len(line))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "stdin"
    if mode == "stdin":
        sys.exit(read_stdin())
    if mode == "devtty":
        sys.exit(read_devtty())
    sys.stderr.write("UNKNOWN_MODE %s\n" % mode)
    sys.exit(2)
