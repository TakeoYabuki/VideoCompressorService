import socket
import json
import os

SERVER = ("127.0.0.1", 9000)
CHUNK = 1400

video_path = input("video file path: ").strip()
if not os.path.exists(video_path):
    raise Exception("file not found")

media_type = video_path.split(".")[-1]
payload_size = os.path.getsize(video_path)

meta = {}

# --- compress ---
meta["compress"] = input("compress? (y/n): ").lower() == "y"

# --- resolution ---
res = input("resolution (ex 1280x720 or blank): ").strip()
if res:
    meta["resolution"] = res

# --- aspect ---
aspect = input("aspect ratio (ex 16:9 or blank): ").strip()
if aspect:
    meta["aspect"] = aspect

# --- output type ---
output = input("output type (mp4/mp3/gif/webm): ").strip()
if output:
    meta["output_type"] = output

# --- time range for gif/webm ---
if output in ["gif", "webm"]:
    start = input("start time (ex 00:00:05): ")
    end = input("end time (ex 00:00:10): ")
    meta["time"] = [start, end]

json_bytes = json.dumps(meta).encode()
media_bytes = media_type.encode()

header = (
    len(json_bytes).to_bytes(2, "big") +
    bytes([len(media_bytes)]) +
    payload_size.to_bytes(5, "big")
)

sock = socket.socket()
sock.connect(SERVER)
sock.sendall(header + json_bytes + media_bytes)

# ---- send file ----
with open(video_path, "rb") as f:
    while True:
        data = f.read(CHUNK)
        if not data:
            break
        sock.sendall(data)

# ---- receive response ----
header = sock.recv(8)
json_size = int.from_bytes(header[0:2], "big")
media_size = header[2]
payload_size = int.from_bytes(header[3:8], "big")

# ---- error ----
if json_size > 0:
    err = json.loads(sock.recv(json_size))
    print("ERROR:", err)
    exit()

media_type = sock.recv(media_size).decode()

out_path = "result." + media_type
with open(out_path, "wb") as f:
    remaining = payload_size
    while remaining > 0:
        data = sock.recv(min(CHUNK, remaining))
        f.write(data)
        remaining -= len(data)

print("Saved:", out_path)
sock.close()
