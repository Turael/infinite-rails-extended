"""Local restart control for the Linux viewer and its embedded TCP bridge."""
import argparse
import os
from pathlib import Path
import select
import socket
import struct
import sys

# Abstract sockets disappear on exit. Scope requests to this user and checkout.
project = Path(__file__).resolve().parents[1].stat()
ADDRESS = f"\0infinite-rails-{os.getuid()}-{project.st_dev}-{project.st_ino}"


def same_user(peer):
    credentials = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    return struct.unpack("3i", credentials)[1] == os.getuid()


def serve(http):
    with socket.socket(socket.AF_UNIX) as control:
        control.bind(ADDRESS)
        control.listen()
        while True:
            ready, _, _ = select.select([http, control], [], [])
            if http in ready:
                http.handle_request()
            if control in ready:
                with control.accept()[0] as peer:
                    if not same_user(peer):
                        continue
                    peer.settimeout(1)
                    try:
                        command = peer.recv(1)
                        if command not in (b"C", b"R"):
                            continue
                        peer.sendall(b"OK")
                    except OSError:
                        continue
                    if command == b"R":
                        break
    http.server_close()
    os.execv(sys.executable, [sys.executable, sys.argv[0], "--no-browser"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    import gleisplan, viewer_events  # Verify imports before requesting a restart.

    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        try:
            client.connect(ADDRESS)
            if not same_user(client):
                sys.exit("Unexpected server owner.")
            client.sendall(b"C" if args.check else b"R")
            if client.recv(2, socket.MSG_WAITALL) != b"OK":
                sys.exit("Unexpected server response.")
        except OSError as error:
            sys.exit(f"Linux webapp unavailable ({error}). Start it with ./start-webapp.sh")
    print("Webapp running." if args.check else "Restart requested.")
