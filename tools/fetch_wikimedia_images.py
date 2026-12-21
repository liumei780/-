import io, json, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
from PIL import Image, ImageOps
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_catalog_assets as g

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "frontend/public/images"
API = "https://commons.wikimedia.org/w/api.php"
HEAD = {"User-Agent": "daily-shop-course-project/1.0 (educational image fetch)"}

def search(query, limit=3):
    r = requests.get(API, params={
        "action": "query", "generator": "search", "gsrsearch": query + " filetype:bitmap",
        "gsrnamespace": 6, "gsrlimit": limit, "prop": "imageinfo",
        "iiprop": "url|extmetadata", "iiurlwidth": 800, "format": "json"
    }, headers=HEAD, timeout=30)
    pages = r.json().get("query", {}).get("pages", {})
    items = []
    for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        ii = p.get("imageinfo", [{}])[0]
        url = ii.get("thumburl") or ii.get("url")
        if url:
            items.append((url, p.get("title", ""), ii.get("descriptionurl", "")))
    return items

def crop_square(im, size=(640, 640)):
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    if w / h > 1.25:
        new_w = int(h * 1.15)
        left = (w - new_w) // 2
        im = im.crop((left, 0, left + new_w, h))
    elif h / w > 1.25:
        new_h = int(w * 1.15)
        top = (h - new_h) // 2
        im = im.crop((0, top, w, top + new_h))
    return im.resize(size, Image.LANCZOS)

def fetch_one(task):
    url, dest, size = task
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 3000:
        return None
    for attempt in range(2):
        try:
            r = requests.get(url, headers=HEAD, timeout=45)
            if r.status_code == 200 and len(r.content) > 3000:
                im = Image.open(io.BytesIO(r.content))
                if size[0] != size[1]:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    im = ImageOps.fit(im, size, method=Image.LANCZOS)
                else:
                    im = crop_square(im, size)
                im.save(dest, "WEBP", quality=84, method=4)
                return True
        except Exception:
            time.sleep(0.5)
    print("FAILED", dest)
    return False

def main():
    catalog = json.loads((ROOT / "docs/catalog-48.json").read_text(encoding="utf-8"))
    sources = []
    tasks = []
    # extra search terms tailored per name
    extra = {
        "抽纸":"facial tissue box", "卷纸":"toilet paper rolls", "厨房纸":"paper towel roll",
        "手帕纸":"pocket tissue", "湿厕纸":"wet wipes pack", "棉柔巾":"cotton pads",
        "洗衣液":"laundry detergent bottle", "洗洁精":"dishwashing liquid", "垃圾袋":"trash bags roll",
        "海绵擦":"cleaning sponge", "地板清洁剂":"floor cleaner bottle", "衣物去渍笔":"stain remover pen",
        "收纳盒":"plastic storage box", "衣架":"clothes hangers", "挂钩":"adhesive hooks",
        "密封袋":"ziplock bag", "抽屉分隔板":"drawer organizer", "脏衣篮":"laundry basket",
        "牙刷":"toothbrush", "牙膏":"toothpaste tube", "漱口水":"mouthwash bottle",
        "牙线棒":"dental floss", "梳子":"hair brush", "指甲剪":"nail clipper",
        "砧板":"cutting board", "锅铲":"kitchen spatula", "削皮器":"vegetable peeler",
        "保鲜膜":"plastic wrap roll", "隔热手套":"oven mitt", "沥水篮":"colander",
        "毛巾":"folded towel", "浴巾":"bath towel", "洗发水":"shampoo bottle",
        "沐浴露":"body wash bottle", "护发素":"hair conditioner bottle", "洗手液":"hand soap dispenser",
        "玻璃杯":"drinking glass", "饭盒":"lunch box", "筷子":"chopsticks", "陶瓷碗":"ceramic bowl",
        "陶瓷盘":"ceramic plate", "保温杯":"insulated water bottle", "折叠伞":"folding umbrella",
        "室内拖鞋":"house slippers", "门垫":"door mat", "粘毛滚筒":"lint roller",
        "购物袋":"reusable shopping bag", "衣物防尘罩":"garment bag"
    }
    for item in catalog:
        dest = ROOT / "frontend/public" / item["image"].lstrip("/")
        tasks.append((item, dest))
    for item, dest in tasks:
        if dest.exists() and dest.stat().st_size > 3000:
            sources.append({"file": item["image"], "source": "Wikimedia Commons", "title": "(existing)"})
            continue
        q = extra.get(item["name"], item["name"]) + " household product"
        found = None
        for query in [q, extra.get(item["name"], item["name"]), item["name"] + " white background"]:
            try:
                cand = search(query, 3)
            except Exception:
                cand = []
            for url, title, page in cand:
                if url.lower().endswith((".svg", ".gif", ".tif", ".tiff")) or "logo" in title.lower() or "map" in title.lower():
                    continue
                found = (url, title, page)
                break
            if found:
                break
        if found:
            ok = fetch_one((found[0], dest, (640, 640)))
            if ok:
                sources.append({"file": item["image"], "source": "Wikimedia Commons", "title": found[1], "page": found[2]})
                print("OK", item["name"], found[1])
                continue
        # fallback: fetch generic query for category
        try:
            cand = search(item["category"] + " household", 5)
        except Exception:
            cand = []
        for url, title, page in cand:
            if url.lower().endswith((".svg", ".gif")):
                continue
            if fetch_one((url, dest, (640, 640))):
                sources.append({"file": item["image"], "source": "Wikimedia Commons", "title": title, "page": page, "fallback": True})
                print("FALLBACK", item["name"], title)
                break
    # scenes
    for slug, queries, size in [
        ("welcome", ["household cleaning products basket", "laundry basket towels", "cleaning supplies"], (1280, 820)),
        ("shop-scene", ["household goods shelves", "cleaning products shelf", "towels shelf"], (1280, 720)),
    ]:
        dest = IMG / f"home/{slug}.webp"
        if dest.exists() and dest.stat().st_size > 3000:
            continue
        for query in queries:
            try:
                cand = search(query, 3)
            except Exception:
                cand = []
            done = False
            for url, title, page in cand:
                if url.lower().endswith((".svg", ".gif")):
                    continue
                if fetch_one((url, dest, size)):
                    sources.append({"file": f"/images/home/{slug}.webp", "source": "Wikimedia Commons", "title": title, "page": page})
                    print("SCENE", slug, title)
                    done = True
                    break
            if done:
                break
    (ROOT / "docs/image-sources.json").write_text(json.dumps(sources, ensure_ascii=False, indent=2), encoding="utf-8")
    print("done sources", len(sources))

if __name__ == "__main__":
    main()
