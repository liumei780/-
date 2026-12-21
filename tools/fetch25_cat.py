import io,json,requests,time
from pathlib import Path
from PIL import Image,ImageOps
ROOT=Path(__file__).resolve().parent.parent; OUT=ROOT/'frontend/public/images/products25'
items=[('S1','Tissues_(paper)'),('S2','Laundry_detergents'),('S14','Clothes_hangers'),('S16','Ziploc_bags'),('S20','Toothpaste'),('S24','Nail_clippers'),('S25','Cutting_boards'),('S26','Spatulas'),('S29','Oven_mitts'),('S31','Towels'),('S33','Shampoos'),('S37','Drinking_glasses'),('S39','Chopsticks'),('S40','Bowls'),('S44','Slippers')]
H={'User-Agent':'daily-shop-course/1.0'}
def get(cat):
 try:
  r=requests.get('https://commons.wikimedia.org/w/api.php',params={'action':'query','generator':'categorymembers','gcmtitle':'Category:'+cat,'gcmtype':'file','gcmlimit':8,'prop':'imageinfo','iiprop':'url|extmetadata','iiurlwidth':1000,'format':'json'},headers=H,timeout=15)
  pages=r.json().get('query',{}).get('pages',{})
  for p in pages.values():
   ii=p.get('imageinfo',[{}])[0]; url=ii.get('thumburl') or ii.get('url'); t=p.get('title','')
   if url and not url.lower().endswith(('.svg','.gif')) and not any(x in t.lower() for x in ['logo','map','icon','diagram','drawing','poster']):
    return url,t,ii.get('descriptionurl',''),ii.get('extmetadata',{}).get('LicenseShortName',{}).get('value','')
 except Exception: pass
 return None
for sku,cat in items:
 dest=OUT/f'{sku}.webp'
 if dest.exists() and dest.stat().st_size>5000: continue
 try:
  res=get(cat)
  if res:
   r=requests.get(res[0],headers=H,timeout=30); im=Image.open(io.BytesIO(r.content)); im=ImageOps.exif_transpose(im).convert('RGB'); im=ImageOps.fit(im,(900,900),method=Image.LANCZOS); im.save(dest,'WEBP',quality=86)
   print('OK',sku,res[1])
  else: print('MISS',sku,cat)
 except Exception as e: print('ERR',sku,e)
