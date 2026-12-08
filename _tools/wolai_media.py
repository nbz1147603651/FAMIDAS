#!/usr/bin/env python3
"""
wolai_media.py — 下载 Wolai 知识库中的图片/视频/附件到本地，并生成 media_map.json。

用法: python wolai_media.py <out_dir>
产物:
    <out_dir>/media/<blockId>__<kind>.<ext>   本地文件
    <out_dir>_media_map.json                  { "blockId|kind": "media/xxx.png", ... }
"""
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

API = "https://api.wolai.com/v1/file/getSignedDisplayUrl"
H = {
    "Origin": "https://www.wolai.com",
    "Referer": "https://www.wolai.com/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36",
}
_tls = threading.local()
LOCK = threading.Lock()
STATS = {"signed": 0, "downloaded": 0, "failed": 0, "bytes": 0}


def sess():
    if getattr(_tls, "s", None) is None:
        s = requests.Session()
        s.headers.update(H)
        _tls.s = s
    return _tls.s


def first_path(v):
    if isinstance(v, list) and v and isinstance(v[0], list) and v[0]:
        return str(v[0][0])
    if isinstance(v, list) and v and isinstance(v[0], str):
        return v[0]
    return ""


def safe_name(name, bid, kind):
    base = os.path.basename(name) or (kind + ".bin")
    base = re.sub(r'[\\/:*?"<>|]', "_", base)
    stem, ext = os.path.splitext(base)
    if len(stem) > 50:
        stem = stem[:50]
    return f"{bid}__{kind}__{stem}{ext}"


def fetch_one(task):
    bid, kind, filename, bucket = task
    out_dir = task_out_dir
    try:
        r = sess().post(API, data={"filename": filename, "bucket": bucket, "blockId": bid}, timeout=60)
        j = r.json()
        if j.get("code") != 1000:
            with LOCK:
                STATS["failed"] += 1
            return None
        url = j.get("data")
        if not url:
            with LOCK:
                STATS["failed"] += 1
            return None
        with LOCK:
            STATS["signed"] += 1
        resp = sess().get(url, timeout=120)
        if resp.status_code != 200 or not resp.content:
            with LOCK:
                STATS["failed"] += 1
            return None
        fname = safe_name(filename, bid, kind)
        path = os.path.join(out_dir, fname)
        with open(path, "wb") as f:
            f.write(resp.content)
        with LOCK:
            STATS["downloaded"] += 1
            STATS["bytes"] += len(resp.content)
        return (f"{bid}|{kind}", f"media/{fname}")
    except Exception:
        with LOCK:
            STATS["failed"] += 1
        return None


def main():
    global task_out_dir
    out_dir = sys.argv[1]
    raw_dir = os.path.join(out_dir, "_raw")
    media_dir = os.path.join(out_dir, "media")
    os.makedirs(media_dir, exist_ok=True)
    task_out_dir = media_dir

    tasks = []
    for fn in sorted(os.listdir(raw_dir)):
        if not fn.endswith(".json"):
            continue
        d = json.load(open(os.path.join(raw_dir, fn), encoding="utf-8"))
        for k, v in d.items():
            val = v.get("value") or {}
            t = val.get("type")
            attrs = val.get("attributes") or {}
            if t == "image":
                p = first_path(attrs.get("img"))
                b = first_path(attrs.get("bucket"))
                if p and b:
                    tasks.append((k, "img", p, b))
            elif t == "video":
                p = first_path(attrs.get("video"))
                b = first_path(attrs.get("bucket"))
                if p and b:
                    tasks.append((k, "video", p, b))
            elif t == "file":
                p = first_path(attrs.get("file"))
                b = first_path(attrs.get("bucket"))
                if p and b:
                    tasks.append((k, "file", p, b))
    print("media tasks: %d" % len(tasks), flush=True)

    media_map = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for i, res in enumerate(ex.map(fetch_one, tasks), 1):
            if res:
                media_map[res[0]] = res[1]
            if i % 50 == 0:
                print("  %d/%d  %s" % (i, len(tasks), STATS), flush=True)

    mp = os.path.join(out_dir, "_media_map.json")
    with open(mp, "w", encoding="utf-8") as f:
        json.dump(media_map, f, ensure_ascii=False, indent=1)
    print("done:", STATS, "->", mp, flush=True)


if __name__ == "__main__":
    main()
