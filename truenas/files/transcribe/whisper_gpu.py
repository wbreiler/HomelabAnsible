"""Hold one GPU lease until the CUDA child exits and releases its allocations."""
import array
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import sysconfig


def transcribe(job):
    from worker import save

    save(job / "status", "Waiting for the RTX 5050\n")
    with socket.socket(socket.AF_UNIX) as lease:
        lease.connect("/gpu-queue/whisper.sock")
        message, handles, _, _ = lease.recvmsg(1, socket.CMSG_SPACE(array.array("i").itemsize))
        descriptors = array.array("i")
        for level, kind, data in handles:
            if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                descriptors.frombytes(data)
        try:
            if message != b"G" or len(descriptors) != 1:
                raise RuntimeError("GPU lease unavailable")
            vendor = Path(sysconfig.get_path("purelib")) / "nvidia"
            libs = [str(path) for path in sorted(vendor.glob("*/lib"))]
            if os.getenv("LD_LIBRARY_PATH"):
                libs.append(os.environ["LD_LIBRARY_PATH"])
            env = dict(os.environ, LD_LIBRARY_PATH=":".join(libs))
            subprocess.run([sys.executable, __file__, str(job)], env=env, check=True,
                           pass_fds=(descriptors[0], lease.fileno()))
        finally:
            for fd in descriptors:
                os.close(fd)


def run(job):
    from faster_whisper.audio import decode_audio
    from worker import RATE, recognize, save

    save(job / "status", "Decoding audio\n")
    if (job / "local-web-ready").exists():
        from browser_audio import read_audio
        audio = read_audio(job / "audio", collect=True)
    else:
        audio = decode_audio(str(job / "audio"), sampling_rate=RATE)
    rows = recognize(job, audio)
    if not rows:
        raise ValueError("No speech detected")
    save(job / "transcript.json", json.dumps(dict(provider="local", segments=rows), ensure_ascii=False))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
