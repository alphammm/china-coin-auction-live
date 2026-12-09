# -*- coding: utf-8 -*-
"""
Vercel Serverless: /api/la
服务端实时抓取 LiveAuctioneers "archaic jade" 在拍拍品(SSR __SERVER_DATA__),返回与站内一致的 schema。
Server-side live fetch of LiveAuctioneers lots, returned in the site's item schema.
"""
import json, re, datetime as dt
from http.server import BaseHTTPRequestHandler

try:
    import requests
    DEPS = True
except Exception:
    DEPS = False

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
           "Referer": "https://www.liveauctioneers.com/", "Upgrade-Insecure-Requests": "1",
           "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "same-origin",
           "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
           "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"macOS"'}

EU = set("SE IT CH DE FR GB UK AT NL BE ES PT DK NO FI IE PL CZ HU".split())
COUNTRY_ZH = {"US":"美国","CA":"加拿大","JP":"日本","TH":"泰国","IL":"以色列","SE":"瑞典","IT":"意大利","CH":"瑞士","GB":"英国","DE":"德国","FR":"法国","AT":"奥地利","NL":"荷兰"}
TYPES=[("boulder|mountain","玉山子"),("water coup|water pot|coupe|coup","玉水盂"),("pouring vessel|\\byi\\b","玉匜"),("brush washer|washer","玉笔洗"),
 ("snuff bottle","玉鼻烟壶"),("table screen|screen","玉插屏"),("brush pot|brushpot","玉笔筒"),("ruyi","玉如意"),("libation cup","玉爵杯"),
 ("pig dragon|pig-dragon|zhulong","玉猪龙"),("cong","玉琮"),("bi disc|bi-disc|bi-form|bi disk|jade bi|jade disc| disc","玉璧"),
 ("huang","玉璜"),("cicada","玉蝉"),("sword guard|sword slide|sword pommel|sword fitting|sword","玉剑饰"),("axe|blade|ge blade|dagger","玉斧/玉戈"),
 ("bangle|bracelet","玉镯"),("bead","玉珠"),("plaque|pendant plaque","玉牌"),("pendant|amulet","玉佩"),("belt hook","玉带钩"),
 ("seal|chop","玉印"),("vase|bottle","玉瓶"),("cup|bowl|washer","玉杯/玉洗"),("censer|incense","玉炉"),("vessel|you|gui|zun|ritual","玉礼器"),
 ("dragon","玉龙"),("phoenix|bird","玉凤/玉鸟"),("horse","玉马"),("ox|buffalo|bull","玉牛"),("tiger","玉虎"),("fish","玉鱼"),("turtle|tortoise","玉龟"),
 ("figure|figurine|statue|carving of a","玉雕像"),("ornament|carving","玉饰"),("mask","玉面具"),("ring|thumb ring","玉环/扳指")]
ERAS=[("liangzhu","良渚文化"),("hongshan","红山文化"),("qijia","齐家文化"),("longshan","龙山文化"),("neolithic","新石器"),
 ("shang","商"),("western zhou","西周"),("eastern zhou","东周"),("zhou","周"),("warring","战国"),("spring and autumn","春秋"),
 ("han dynasty|han ","汉"),("tang","唐"),("song","宋"),("liao","辽"),("jin ","金"),("yuan","元"),("ming","明"),("qing|qianlong|kangxi|yongzheng","清")]
PROV=re.compile(r"(provenance[^.]{0,80}|private collection[^.]{0,60}|old collection[^.]{0,60}|estate of[^.]{0,60}|formerly in[^.]{0,60}|acquired (?:from|in|by)[^.]{0,60}|ex[- ]collection[^.]{0,60}|collection of[^.]{0,60}|exhibited[^.]{0,60}|published[^.]{0,60})", re.I)

def zh_title(t):
    tl=t.lower(); era=""; typ=""
    for k,v in ERAS:
        if re.search(k, tl): era=v; break
    for k,v in TYPES:
        if re.search(k, tl): typ=v; break
    style="仿古 " if ("style" in tl or "archaistic" in tl) else ""
    if not era and "archaic" in tl: era="高古"
    if not typ: typ="玉器"
    return (era+" "+style+typ).strip() or t
def jade_type(t):
    tl=t.lower()
    if "jadeite" in tl: return "jadeite"
    if "style" in tl or "archaistic" in tl: return "antique"
    if any(k in tl for k in ["archaic","liangzhu","hongshan","neolithic","han ","warring","shang","zhou","qijia"]): return "high_antique"
    if "white jade" in tl or "hetian" in tl or "nephrite" in tl: return "hetian"
    return "antique"
def dynasty(t):
    tl=t.lower()
    for k,v in ERAS:
        if re.search(k, tl): return v
    return ""
def provenance(desc):
    m=PROV.search(desc or "")
    if not m: return ""
    s=re.sub(r"(?i)provenance[\s?:：\-]*","",m.group(1)).replace("?","-")
    s=re.sub(r"\s+"," ",s).strip(" :;,-") or "Provenance recorded"
    return s[:48]+("…" if len(s)>48 else "")
def region(c):
    c=(c or "").upper()
    if c in ("US","CA"): return "US"
    if c in EU: return "EU"
    if c=="JP": return "JP"
    return "OT"
def ts(x):
    try:
        x=int(x)
        if x>0: return dt.datetime.fromtimestamp(x, dt.timezone.utc).isoformat()
    except Exception: pass
    return ""

def fetch(max_pages=8):
    s=requests.Session(); s.headers.update(HEADERS)
    now=dt.datetime.now(dt.timezone.utc); items=[]; seen=set(); note=""
    for p in range(1, max_pages+1):
        url=f"https://www.liveauctioneers.com/search/?keyword=archaic%20jade&status=online&page={p}"
        r=s.get(url, timeout=8)
        if r.status_code!=200: note=f"status {r.status_code} on page {p}"; break
        m=re.search(r'<script id="__SERVER_DATA__" type="application/json">(.*?)</script>', r.text, re.S)
        if not m: note=f"no SERVER_DATA on page {p}"; break
        data=json.loads(m.group(1))
        by_id=(((data.get("data") or {}).get("itemSummary") or {}).get("byId")) or {}
        n=0
        for id_, it in by_id.items():
            if not it or not it.get("title") or str(id_) in seen: continue
            seen.add(str(id_)); n+=1
            t=it["title"].strip()
            if re.search(r"\b(book|catalog|catalogue|exhibition of|magazine)\b", t, re.I): continue
            c=(it.get("sellerCountryCode") or it.get("lotLocationCountryCode") or "").upper()
            city=(it.get("sellerCity") or it.get("lotLocationCity") or "").title()
            seller=re.sub(r",?\s*(Inc\.?|LLC|Ltd\.?|Co\.)$","",(it.get("sellerName") or "").strip()).strip()
            seller_short=re.sub(r"\s*,.*$","",seller)
            end=ts(it.get("lotEndTimeEstimatedTs")) or ts(it.get("saleStartTs"))
            try:
                if end and dt.datetime.fromisoformat(end) < now: continue
            except Exception: pass
            bid=float(it.get("leadingBid") or 0); lo=float(it.get("lowBidEstimate") or 0); hi=float(it.get("highBidEstimate") or 0)
            img=f"https://p1.liveauctioneers.com/{it.get('sellerId')}/{it.get('catalogId')}/{it.get('itemId') or id_}_1_x.jpg"
            if it.get("imageVersion"): img+=f"?version={it['imageVersion']}"
            items.append({
                "id":"la-"+str(it.get("itemId") or id_), "source":re.sub(r"[^a-z0-9]+","-",seller_short.lower()).strip("-")[:30],
                "source_label_zh":f"{seller_short} · {COUNTRY_ZH.get(c,c)}{('·'+city) if city else ''}",
                "source_label_en":f"{seller_short} · {city or c}", "region":region(c), "country":c,
                "title_zh":zh_title(t), "title_en":t, "jade_type":jade_type(t), "dynasty":dynasty(t),
                "current_bid":bid if bid>0 else lo, "price_label":"当前价" if bid>0 else "估价(低)",
                "estimate":(f"{int(lo):,}–{int(hi):,} {it.get('currency','USD')}" if lo or hi else ""),
                "currency":it.get("currency","USD"), "bids":int(it.get("bidCount") or 0), "end_time":end,
                "timed":bool(it.get("isTimedAuction")), "lot":it.get("lotNumber",""), "sale":it.get("catalogTitle",""),
                "image":img, "url":f"https://www.liveauctioneers.com/item/{it.get('itemId') or id_}",
                "status":"live", "provenance":provenance(re.sub(r"\s+"," ",it.get("shortDescription") or "")[:400]),
                "real":True, "via":"LiveAuctioneers",
            })
        if n==0: break
    items.sort(key=lambda x:x["end_time"] or "9999")
    return items, note

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        now=dt.datetime.now(dt.timezone.utc).isoformat()
        try:
            if not DEPS: raise RuntimeError("requests not installed")
            items, note = fetch()
            body={"generated_at":now,"count":len(items),"items":items,"note":note,"source":"liveauctioneers-live"}
        except Exception as e:
            body={"generated_at":now,"count":0,"items":[],"error":str(e)}
        data=json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","s-maxage=600, stale-while-revalidate=1200")
        self.end_headers(); self.wfile.write(data)
