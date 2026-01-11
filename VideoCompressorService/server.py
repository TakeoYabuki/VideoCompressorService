import socket
import threading
import os
import json
import subprocess
import uuid
import shutil

HOST = "0.0.0.0"
PORT = 9000
SAVE_DIR = "temp"
CHUNK = 1400

MAX_STORAGE = 4 * 1024**4   # 4TB

os.makedirs(SAVE_DIR, exist_ok=True)

ip_locks = set()
lock = threading.Lock()


# ------------------ storage utils ------------------

def get_dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            fp = os.path.join(root, f)
            total += os.path.getsize(fp)
    return total


# ------------------ protocol utils ------------------

def recv_exact(conn, size):
    data = b""
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            raise Exception("connection closed")
        data += chunk
    return data


def send_error(conn, code, message, solution):
    err = {
        "error_code": code,
        "message": message,
        "solution": solution
    }
    error_json = json.dumps(err).encode()

    header = (
        len(error_json).to_bytes(2, "big") +
        b"\x00" +
        (0).to_bytes(5, "big")
    )
    conn.sendall(header + error_json)


# ------------------ ffmpeg ------------------

def process_video(input_path, meta):
    output_type = meta.get("output_type", "mp4")
    out_path = input_path + "_out." + output_type

    cmd = ["ffmpeg", "-y", "-i", input_path]

    if meta.get("compress"):
        cmd += ["-crf", "28"]

    if "resolution" in meta:
        cmd += ["-s", meta["resolution"]]

    if "aspect" in meta:
        cmd += ["-aspect", meta["aspect"]]

    if output_type == "mp3":
        cmd += ["-vn", "-ab", "192k"]

    if output_type in ["gif", "webm"] and "time" in meta:
        start, end = meta["time"]
        cmd = ["ffmpeg", "-y", "-i", input_path, "-ss", start, "-to", end]

    cmd.append(out_path)

    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    return out_path


# ------------------ client handler ------------------

def handle_client(conn, addr):
    ip = addr[0]

    with lock:
        if ip in ip_locks:
            send_error(conn, 429, "Too many requests", "Wait until current job finishes")
            conn.close()
            return
        ip_locks.add(ip)

    input_path = output_path = None

    try:
        header = recv_exact(conn, 8)

        json_size = int.from_bytes(header[0:2], "big")
        media_size = header[2]
        payload_size = int.from_bytes(header[3:8], "big")

        meta = json.loads(recv_exact(conn, json_size))
        media_type = recv_exact(conn, media_size).decode()

        # ---- 4TB storage limit ----
        if get_dir_size(SAVE_DIR) + payload_size > MAX_STORAGE:
            send_error(conn, 507, "Storage full", "Server is at 4TB capacity")
            return

        uid = str(uuid.uuid4())
        input_path = os.path.join(SAVE_DIR, uid + "." + media_type)

        with open(input_path, "wb") as f:
            remaining = payload_size
            while remaining > 0:
                data = conn.recv(min(CHUNK, remaining))
                if not data:
                    raise Exception("incomplete upload")
                f.write(data)
                remaining -= len(data)

        output_path = process_video(input_path, meta)

        media_out = output_path.split(".")[-1]
        media_bytes = media_out.encode()

        payload_size = os.path.getsize(output_path)

        header = (
            (0).to_bytes(2, "big") +
            len(media_bytes).to_bytes(1, "big") +
            payload_size.to_bytes(5, "big")
        )
        conn.sendall(header + media_bytes)

        with open(output_path, "rb") as f:
            while True:
                data = f.read(CHUNK)
                if not data:
                    break
                conn.sendall(data)

    except Exception as e:
        send_error(conn, 500, "Processing error", str(e))

    finally:
        if input_path and os.path.exists(input_path):
            os.remove(input_path)
        if output_path and os.path.exists(output_path):
            os.remove(output_path)

        with lock:
            ip_locks.discard(ip)

        conn.close()


# ------------------ server loop ------------------

sock = socket.socket()
sock.bind((HOST, PORT))
sock.listen()
print("MMP server running")

while True:
    conn, addr = sock.accept()
    threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
