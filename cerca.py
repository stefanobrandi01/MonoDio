import json,re,os,time,hashlib,math,html
from datetime import datetime,timezone
from urllib.parse import urljoin,urlparse
import requests
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36","Accept-Language":"it-IT,it;q=0.9"}
def rd(p,d):
    try: return json.load(open(p,encoding="utf-8"))
    except Exception: return d
CFG=rd("config.json",{}); OLD=rd("annunci.json",[]); NOW=datetime.now(timezone.utc).isoformat()
ZONE=CFG["zone"]; BUD=CFG["budget"]
def mk(fonte,url,**k):
    a={"id":fonte[:3].lower()+hashlib.md5(url.split("?")[0].encode()).hexdigest()[:10],"fonte":fonte,"url":url,"pubblicato":NOW}
    a.update({x:y for x,y in k.items() if y not in (None,"")}); return a
def prezzo(x):
    if isinstance(x,dict): x=x.get("value") or x.get("raw")
    m=re.search(r"\d[\d.]*",str(x or "")); return int(m.group().replace(".","")) if m else None
def zona(t):
    t=t.lower(); return next((z for z in ZONE if z.lower() in t),"")
def extra(t):
    d={}
    m=re.search(r"cauzione[^\d]{0,30}(\d[\d.]*)",t,re.I)
    if m: d["cauzione"]=int(m.group(1).replace(".",""))
    m=re.search(r"disponibil\w*[^\d]{0,15}(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})",t,re.I)
    if m:
        y=int(m.group(3)); y+=2000 if y<100 else 0
        d["disponibile_dal"]="%04d-%02d-%02d"%(y,int(m.group(2)),int(m.group(1)))
    m=re.search(r"(\d{2,3})\s*(?:mq|m²|m2)",t,re.I)
    if m: d["mq"]=int(m.group(1))
    return d
def walk(o,out):
    if isinstance(o,dict):
        u=next((o[k] for k in("url","link","href","absoluteUrl") if isinstance(o.get(k),str) and "/" in o[k]),None)
        p=o.get("price") or o.get("prezzo") or (o.get("offers") or {}).get("price") if isinstance(o.get("offers",{}),dict) else o.get("price")
        if u and prezzo(p): out.append((u,o,prezzo(p)))
        for v in o.values(): walk(v,out)
    elif isinstance(o,list):
        for v in o: walk(v,out)
def portale(p):
    r=requests.get(p["url"],headers=UA,timeout=30); r.raise_for_status()
    found=[]
    for b in re.findall(r'<script[^>]*(?:application/ld\+json|id="__NEXT_DATA__")[^>]*>(.*?)</script>',r.text,re.S):
        try: walk(json.loads(b),found)
        except Exception: pass
    host=urlparse(p["url"]).netloc; res={}
    for u,o,pr in found:
        u=urljoin(p["url"],u)
        if urlparse(u).netloc!=host or len(urlparse(u).path)<12 or pr>BUD or u in res: continue
        t=json.dumps(o,ensure_ascii=False); ad=o.get("address")
        ind=ad if isinstance(ad,str) else (ad or {}).get("streetAddress")
        geo=o.get("geo") or {}
        desc=o.get("description") if isinstance(o.get("description"),str) else ""
        a=mk(p["fonte"],u,titolo=o.get("name") or o.get("title"),prezzo=pr,zona=zona(t),indirizzo=ind,descrizione=desc[:600],
             lat=geo.get("latitude") or o.get("latitude"),lon=geo.get("longitude") or o.get("longitude"),**extra(desc+" "+t))
        res[u]=a
    return list(res.values())
def telegram(c):
    r=requests.get("https://t.me/s/"+c,headers=UA,timeout=30); r.raise_for_status(); out=[]
    for blk in r.text.split('data-post="')[1:]:
        post=blk.split('"')[0]; m=re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>',blk,re.S)
        if not m: continue
        t=html.unescape(re.sub(r"<[^>]+>"," ",re.sub(r"<br\s*/?>","\n",m.group(1)))).strip()
        if not re.search(r"monolocal",t,re.I): continue
        pr=re.search(r"(\d{3,4})\s*(?:€|euro|eur)",t,re.I); pr=int(pr.group(1)) if pr else None
        if pr and pr>BUD: continue
        d=re.search(r'datetime="([^"]+)"',blk)
        out.append(mk("Telegram","https://t.me/"+post,titolo=t[:70],prezzo=pr,zona=zona(t),descrizione=t[:600],pubblicato=d.group(1) if d else NOW,**extra(t)))
    return out
def stazioni():
    s=rd("stazioni.json",None)
    if s: return s
    q='[out:json][timeout:60];area["name"="Milano"]["boundary"="administrative"]->.a;(node(area.a)["station"="subway"];node(area.a)["railway"="station"]["subway"="yes"];);out;'
    r=requests.post("https://overpass-api.de/api/interpreter",data={"data":q},headers=UA,timeout=90)
    s=[{"n":e["tags"].get("name","Metro"),"lat":e["lat"],"lon":e["lon"]} for e in r.json()["elements"]]
    json.dump(s,open("stazioni.json","w",encoding="utf-8"),ensure_ascii=False); return s
def dist(a,b,c,d):
    p=math.pi/180; h=math.sin((c-a)*p/2)**2+math.cos(a*p)*math.cos(c*p)*math.sin((d-b)*p/2)**2
    return 12742000*math.asin(math.sqrt(h))
def metro(a,ST,budget):
    la,lo=a.pop("lat",None),a.pop("lon",None)
    if "metro" in a: return budget
    try:
        if not la and a.get("indirizzo") and budget>0:
            r=requests.get("https://nominatim.openstreetmap.org/search",params={"q":a["indirizzo"]+", Milano","format":"json","limit":1},headers={"User-Agent":"MonoDio/1.0"},timeout=20).json()
            budget-=1; time.sleep(1.1)
            if r: la,lo=float(r[0]["lat"]),float(r[0]["lon"])
        if la and lo and ST:
            s=min(ST,key=lambda x:dist(float(la),float(lo),x["lat"],x["lon"])); m=dist(float(la),float(lo),s["lat"],s["lon"])
            a["metro"]={"n":s["n"],"min":max(1,round(m*1.3/80)),"m":round(m)}
    except Exception: pass
    return budget
ads={a["id"]:a for a in OLD}; now_ids=set(); stato=[]; okf=set(); nuovi=[]
jobs=[("portale",p["fonte"],p) for p in CFG["portali"]]+[("tg","Telegram: "+c,c) for c in CFG.get("telegram_canali",[])]
for tipo,nome,arg in jobs:
    try:
        lst=portale(arg) if tipo=="portale" else telegram(arg)
        stato.append({"nome":nome,"ok":len(lst)>0,"n":len(lst),"errore":"" if lst else "Nessun annuncio riconosciuto (pagina cambiata o protetta)"})
        if lst and tipo=="portale": okf.add(nome)
        for a in lst:
            now_ids.add(a["id"])
            if a["id"] in ads:
                o=ads[a["id"]]; o.pop("stato",None); o.update({k:v for k,v in a.items() if k not in("pubblicato","metro")})
            else: ads[a["id"]]=a; nuovi.append(a)
    except Exception as e: stato.append({"nome":nome,"ok":False,"n":0,"errore":str(e)[:140]})
for a in ads.values():
    if a["fonte"] in okf and a["id"] not in now_ids: a["stato"]="non_disponibile"
try: ST=stazioni()
except Exception: ST=[]
bud=15
for a in ads.values(): bud=metro(a,ST,bud)
json.dump(sorted(ads.values(),key=lambda a:a.get("pubblicato",""),reverse=True),open("annunci.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump({"aggiornato":NOW,"fonti":stato,"nuovi":len(nuovi)},open("stato.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
T,C=os.environ.get("TG_TOKEN"),os.environ.get("TG_CHAT")
if T and C and nuovi:
    for a in nuovi[:5]:
        txt="🏠 %s · %s €\n%s\n%s"%(a.get("zona") or "Milano",a.get("prezzo") or "?",a.get("fonte"),a["url"])
        requests.post("https://api.telegram.org/bot%s/sendMessage"%T,data={"chat_id":C,"text":txt},timeout=20)
    if len(nuovi)>5: requests.post("https://api.telegram.org/bot%s/sendMessage"%T,data={"chat_id":C,"text":"+ altri %d annunci su MonoDio"%(len(nuovi)-5)},timeout=20)
print(json.dumps(stato,ensure_ascii=False,indent=1),"nuovi:",len(nuovi))
