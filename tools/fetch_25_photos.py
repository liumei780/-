import io, json, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import requests
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend/public/images/products25"
OUT.mkdir(parents=True, exist_ok=True)
ITEMS = [
 ("S1",1,"facial tissue box"),("S4",4,"toilet paper rolls"),("S5",5,"paper towel roll"),
 ("S2",2,"laundry detergent bottle"),("S9",9,"dish soap bottle"),("S11",11,"kitchen sponge"),
 ("S3",3,"plastic storage box"),("S14",14,"clothes hangers"),("S15",15,"wall hooks adhesive"),
 ("S16",16,"ziplock bag"),("S19",19,"toothbrush"),("S20",20,"toothpaste tube"),
 ("S24",24,"nail clipper"),("S25",25,"wooden cutting board"),("S26",26,"silicone spatula"),
 ("S29",29,"oven mitt"),("S31",31,"cotton towel folded"),("S33",33,"shampoo bottle"),
 ("S36",36,"hand soap pump bottle"),("S37",37,"drinking glass water"),("S39",39,"chopsticks"),
 ("S40",40,"ceramic bowl"),("S43",43,"folding umbrella"),("S44",44,"house slippers"),
 ("S47",47,"reusable shopping bag"),
]
HEAD={"User-Agent":"daily-shop-course-project/1.0 (educational)"}
API="https://commons.wikimedia.org/w/api.php"

def search(q):
    try:
        r=requests.get(API,params={"action":"query","generator":"search","gsrsearch":q+" filetype:bitmap","gsrnamespace":6,"gsrlimit":8,"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1000,"format":"json"},headers=HEAD,timeout=25)
        pages=r.json().get("query",{}).get("pages",{})
        out=[]
        for p in sorted(pages.values(), key=lambda x:x.get("index",99)):
            ii=p.get("imageinfo",[{}])[0]; url=ii.get("thumburl") or ii.get("url")
            title=p.get("title","")
            bad=["logo","icon","map","diagram","chart","poster","sign","drawing","illustration","cartoon","clipart"]
            if url and not any(b in title.lower() for b in bad) and not url.lower().endswith((".svg",".gif",".tif")):
                meta=ii.get("extmetadata",{})
                out.append((url,title,ii.get("descriptionurl",""),meta.get("Artist",{}).get("value",""),meta.get("LicenseShortName",{}).get("value","")))
        return out
    except Exception:
        return []

def fetch(item):
    sku,pid,q=item
    dest=OUT/f"{sku}.webp"
    if dest.exists() and dest.stat().st_size>5000: return None
    for query in [q, q+" white background", q+" product"]:
        for url,title,page,artist,lic in search(query):
            try:
                r=requests.get(url,headers=HEAD,timeout=40)
                if r.status_code==200 and len(r.content)>4000:
                    im=Image.open(io.BytesIO(r.content)); im=ImageOps.exif_transpose(im).convert("RGB")
                    im=ImageOps.fit(im,(900,900),method=Image.LANCZOS)
                    im.save(dest,"WEBP",quality=86,method=4)
                    print("OK",sku,title,flush=True)
                    return {"sku":sku,"productId":pid,"query":q,"title":title,"page":page,"artist":artist,"license":lic,"file":f"/images/products25/{sku}.webp"}
            except Exception:
                continue
        time.sleep(0.3)
    print("MISSING",sku,flush=True)
    return {"sku":sku,"productId":pid,"query":q,"missing":True}

def main():
    with ThreadPoolExecutor(max_workers=4) as ex:
        res=list(ex.map(fetch,ITEMS))
    (ROOT/"docs/image-sources-25.json").write_text(json.dumps([r for r in res if r], ensure_ascii=False, indent=2), encoding="utf-8")
    print("done", len([r for r in res if r and not r.get("missing")]))

if __name__=="__main__": main()
