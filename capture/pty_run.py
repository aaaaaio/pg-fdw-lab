"""Stream a live Windows pseudo-console to xterm.js without shell automation."""
import sys
from select import select
from winpty import PtyProcess

proc = PtyProcess.spawn([sys.executable, "-u", "extend.py", "--capture", "--out", sys.argv[1]],
                        dimensions=(16, 86))
while True:
    if not select([proc.fileobj], [], [], 0.35)[0]:
        if not proc.isalive():
            break
        continue
    try:
        block = proc.read(4096)
    except EOFError:
        break
    if not block:
        break
    sys.stdout.buffer.write(block.encode("utf8"))
    sys.stdout.buffer.flush()
sys.exit(proc.exitstatus or 0)
