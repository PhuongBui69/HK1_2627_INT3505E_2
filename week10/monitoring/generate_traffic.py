"""Generate a bounded workload against the local Compose Flask container."""

import argparse
import getpass
import json
import time
from collections import Counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4


def send(method, path, *, token=None, data=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    body = json.dumps(data).encode() if data is not None else None
    request = Request(f"http://127.0.0.1:8000{path}", data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=3) as response:
            return response.status, json.load(response) if response.status != 204 else None
    except HTTPError as exc:
        with exc:
            return exc.code, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--seconds", type=int, default=120, choices=range(30, 301), metavar="30-300")
    args = parser.parse_args()

    status, session = send("POST", "/auth/login", data={
        "email": args.email, "password": getpass.getpass("Demo password: "),
    })
    if status != 200:
        raise SystemExit(f"Demo login failed with HTTP {status}.")
    token = session["access_token"]
    status, post = send(
        "POST", "/posts", token=token, data={"content": "RED dashboard demo", "visibility": "private"}
    )
    if status != 201:
        raise SystemExit(f"Demo post creation failed with HTTP {status}.")

    interval_by_phase = (0.40, 0.12, 0.24, 0.16)
    start = time.monotonic()
    counts = Counter({200: 1, 201: 1})
    sequence = 0
    try:
        while (elapsed := time.monotonic() - start) < args.seconds:
            phase = int(4 * elapsed / args.seconds)
            if sequence % 29 == 0:
                status, _ = send("PATCH", f"/posts/{post['id']}", token=token, data={
                    "content": f"RED dashboard demo, revision {sequence}",
                })
            else:
                post_id = uuid4() if sequence % 13 == 0 else post["id"]
                status, _ = send("GET", f"/posts/{post_id}", token=token)
            counts[status] += 1
            sequence += 1
            time.sleep(interval_by_phase[phase])
    finally:
        status, _ = send("DELETE", f"/posts/{post['id']}", token=token)
        counts[status] += 1
        print("HTTP counts:", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()
