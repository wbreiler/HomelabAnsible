"""Forced SSH command. The queue authorizes by kernel peer UID."""
import socket
import sys

with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(5)
    client.connect("/run/nash-runner/control")
    client.sendall(sys.stdin.buffer.readline(4096))
    sys.stdout.buffer.write(client.makefile("rb").readline(1048576))
