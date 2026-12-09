#!/usr/bin/env python3
"""
把 jade/ 下拍品数据里的外链照片下载为本地缩略图。

为什么：Artifact 面板的 CSP 只允许加载页面自己的文件
（img-src 'self' data: blob:），外链拍品照一张都显示不出来；
部署版改用本地缩略图也更快，且不受图床防盗链影响。

做法：读 auctions.json / live-jade.json 的 image 字段 → 下载 →
缩到最长边 480px、JPEG q75 → 存 jade/img/<sha1 前 16 位>.jpg →
把条目的 image 改写成本地相对路径，原地址保留在 image_src。
下载失败的条目保持外链不动，页面照旧可用。重复运行是幂等的。
"""
import hashlib
import io
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

import requests
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # jade/
IMG_DIR = os.path.join(ROOT, "img")
FILES = ["auctions.json", "live-jade.json"]
MAX_SIDE = 480
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")
REFERER = {
    "p1.liveauctioneers.com": "https://www.liveauctioneers.com/",
    "image.invaluable.com": "https://www.invaluable.com/",
}


def local_name(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".jpg"


def fetch(url: str):
    dest = os.path.join(IMG_DIR, local_name(url))
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return url, True, "cached"
    headers = {"User-Agent": UA, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}
    host = urlparse(url).netloc
    if host in REFERER:
        headers["Referer"] = REFERER[host]
    err = "unknown"
    for attempt in range(3):
        try:
            r = requests.get(url, headers=headers, timeout=25)
            if r.status_code != 200 or not r.content:
                err = f"HTTP {r.status_code}"
            else:
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                im.thumbnail((MAX_SIDE, MAX_SIDE))
                im.save(dest, "JPEG", quality=75, optimize=True, progressive=True)
                return url, True, f"{os.path.getsize(dest) // 1024}KB"
        except Exception as e:                                   # noqa: BLE001
            err = type(e).__name__
        time.sleep(1 + attempt)
    return url, False, err


def main() -> int:
    os.makedirs(IMG_DIR, exist_ok=True)
    docs, refs = {}, []
    for f in FILES:
        with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
            d = json.load(fh)
        docs[f] = d
        for it in d.get("items", []):
            u = it.get("image_src") or it.get("image")
            if isinstance(u, str) and u.startswith("http"):
                refs.append(u)
    uniq = list(dict.fromkeys(refs))
    print(f"待处理 {len(uniq)} 张（被 {len(refs)} 个条目引用）", flush=True)

    ok, fail = {}, {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for fut in as_completed([ex.submit(fetch, u) for u in uniq]):
            u, good, note = fut.result()
            (ok if good else fail)[u] = note

    for f, d in docs.items():
        n = 0
        for it in d.get("items", []):
            src = it.get("image_src") or it.get("image")
            if src in ok:
                it["image_src"] = src
                it["image"] = "img/" + local_name(src)
                n += 1
        with open(os.path.join(ROOT, f), "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, separators=(",", ":"))
        print(f"{f}: {n} 条改为本地图片", flush=True)

    by_host = Counter(urlparse(u).netloc for u in fail)
    print(f"成功 {len(ok)} / 失败 {len(fail)}；失败按域名：{dict(by_host)}")
    for u, why in list(fail.items())[:10]:
        print(f"  ✗ {why}  {u}")
    files = [x for x in os.listdir(IMG_DIR) if x.endswith(".jpg")]
    total = sum(os.path.getsize(os.path.join(IMG_DIR, x)) for x in files)
    print(f"jade/img 共 {len(files)} 张，{total / 1e6:.1f} MB")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
