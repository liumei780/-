import json, math, random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
ROOT=Path(__file__).resolve().parent.parent
cat=json.loads((ROOT/'docs/catalog-48.json').read_text(encoding='utf-8'))
PAL=[(244,194,48),(45,50,56),(47,95,158),(196,86,58),(55,120,110),(166,120,80),(120,90,150),(200,150,120)]
def bg(w,h):
    im=Image.new('RGB',(w,h),(248,244,235))
    d=ImageDraw.Draw(im)
    for y in range(h):
        t=y/max(1,h-1); c=(int(252-10*t),int(248-12*t),int(238-14*t)); d.line([(0,y),(w,y)],fill=c)
    sh=Image.new('RGBA',(w,h),(0,0,0,0)); sd=ImageDraw.Draw(sh)
    sd.ellipse([w*0.16,h*0.78,w*0.84,h*0.90],fill=(60,50,30,55)); sh=sh.filter(ImageFilter.GaussianBlur(w//30)); im=Image.alpha_composite(im.convert('RGBA'),sh).convert('RGB')
    return im
def rr(d,box,r,fill,outline=None,width=1): d.rounded_rectangle(box,radius=r,fill=fill,outline=outline,width=width)
def product(item):
    w=h=640; im=bg(w,h); d=ImageDraw.Draw(im,'RGBA'); rng=random.Random(item['id'])
    col=PAL[item['id']%len(PAL)]; accent=PAL[(item['id']+3)%len(PAL)]; light=tuple(min(255,c+70) for c in col); dark=tuple(max(0,c-45) for c in col)
    name=item['name']; cx=w//2
    if any(k in name for k in ['抽纸','卷纸','厨房纸','手帕纸','湿厕纸','棉柔巾','垃圾袋','保鲜膜','密封袋','粘毛滚筒']):
        rr(d,[180,210,460,490],24,light,dark,4); rr(d,[205,235,435,350],16,(255,255,255),dark,3)
        d.ellipse([255,215,385,285],fill=(255,255,255),outline=dark,width=4); d.polygon([(300,250),(320,120),(370,230)],fill=(255,255,255),outline=dark)
        d.rectangle([230,390,410,430],fill=accent); d.ellipse([285,395,355,465],fill=(255,255,255),outline=dark,width=3)
        if '卷' in name or '垃圾袋' in name or '保鲜膜' in name:
            d.rectangle([190,280,450,410],fill=light,outline=dark,width=4); d.ellipse([190,235,450,335],fill=(255,255,255),outline=dark,width=4); d.ellipse([250,260,390,310],fill=dark)
    elif any(k in name for k in ['液','剂','笔','洗发','沐浴','护发','洗手','牙膏','漱口','清洁','洗洁']):
        rr(d,[235,170,405,510],34,col,dark,5); rr(d,[265,110,375,175],14,dark); rr(d,[270,240,370,420],18,light,outline=dark,width=3)
        d.ellipse([290,270,350,330],fill=(255,255,255)); d.rectangle([255,430,385,445],fill=dark)
        if '泵' in name or '洗手' in name: d.rectangle([310,70,330,115],fill=dark); d.rectangle([310,70,390,88],fill=dark)
    elif any(k in name for k in ['盒','收纳','保鲜']):
        rr(d,[170,230,470,480],22,(245,245,240),dark,5); rr(d,[160,190,480,260],18,col,dark,5); rr(d,[250,330,390,400],10,accent,None)
        d.line([(200,260),(200,470)],fill=(255,255,255,120),width=8)
    elif any(k in name for k in ['衣架','挂钩','筷子','牙线','指甲']):
        for i in range(3):
            x=220+i*70; d.arc([x-35,170, x+35,260],200,340,fill=dark,width=10); d.line([(x,250),(x,500)],fill=col,width=12)
    elif any(k in name for k in ['毛巾','浴巾','棉柔','拖鞋','门垫','防尘']):
        for i in range(4):
            y=200+i*65; rr(d,[170,y,470,y+55],28,col if i%2==0 else light,dark,3)
        rr(d,[230,180,410,470],40,(255,255,255,70),dark,2)
    elif any(k in name for k in ['杯','碗','盘','盒','保温']):
        if '保温' in name or '玻璃' in name or '杯' in name:
            rr(d,[245,150,395,500],26,col,dark,5); rr(d,[240,120,400,175],20,dark); d.rectangle([275,260,365,410],fill=(255,255,255,70),outline=dark,width=2)
        else:
            d.ellipse([160,260,480,470],fill=light,outline=dark,width=5); d.ellipse([220,300,420,420],fill=(255,255,255),outline=dark,width=3)
    elif '伞' in name:
        d.pieslice([150,170,490,510],180,360,fill=col,outline=dark,width=5); d.line([(320,340),(320,540)],fill=dark,width=8); d.arc([300,510,350,560],0,180,fill=dark,width=8)
    elif any(k in name for k in ['砧板','锅铲','削皮','沥水']):
        rr(d,[180,150,460,520],26,(222,190,140),dark,5); d.ellipse([210,180,260,230],fill=(248,244,235),outline=dark,width=3)
        if '砧板' not in name: d.rectangle([300,110,340,420],fill=dark)
    elif any(k in name for k in ['牙刷','梳','海绵','隔热']):
        rr(d,[220,150,400,500],35,col,dark,5)
        for i in range(6): d.line([(250+i*25,180),(250+i*25,280)],fill=(255,255,255),width=5)
    else:
        rr(d,[190,180,450,500],28,col,dark,5); d.ellipse([240,230,400,390],fill=light,outline=dark,width=4)
    # subtle top highlight
    d.ellipse([210,150,360,230],fill=(255,255,255,40))
    out=ROOT/'frontend/public'/item['image'].lstrip('/'); out.parent.mkdir(parents=True,exist_ok=True)
    im.save(out,'WEBP',quality=86,method=4)
def scene(path,kind):
    w,h=(1280,820) if kind=='welcome' else (1280,720); im=Image.new('RGB',(w,h),(250,236,190)); d=ImageDraw.Draw(im,'RGBA')
    for y in range(h):
        t=y/h; d.line([(0,y),(w,y)],fill=(int(248-14*t),int(232-20*t),int(174-26*t)))
    # window light
    d.rectangle([80,40,360,h-80],fill=(255,250,225,90)); d.rectangle([840,60,1180,420],fill=(255,249,220,80))
    # table
    d.rectangle([0,int(h*0.72),w,h],fill=(176,128,82)); d.rectangle([0,int(h*0.72),w,int(h*0.75)],fill=(206,160,110))
    if kind=='welcome':
        # woven basket
        d.polygon([(330,h*0.50),(820,h*0.50),(760,h*0.78),(390,h*0.78)],fill=(206,164,108),outline=(140,100,60)); d.arc([360,h*0.34,790,h*0.66],180,360,fill=(140,100,60),width=14)
        for i in range(7): d.line([(380+i*55,h*0.52),(410+i*55,h*0.76)],fill=(180,136,84),width=3)
        # folded towels
        for i,c in enumerate([(244,220,190),(190,210,220),(236,200,160)]): d.rounded_rectangle([430+i*20, int(h*0.39)+i*18,650+i*20, int(h*0.49)+i*18],18,fill=c,outline=(150,120,90),width=2)
        # soap pump
        d.rounded_rectangle([690,int(h*0.30),790,int(h*0.56)],22,fill=(233,224,205),outline=(120,100,80),width=4); d.rectangle([728,int(h*0.25),752,int(h*0.32)],fill=(50,50,55)); d.rectangle([728,int(h*0.24),790,int(h*0.265)],fill=(50,50,55))
        # tissue box
        d.rounded_rectangle([220,int(h*0.55),400,int(h*0.72)],16,fill=(255,250,240),outline=(160,140,110),width=4); d.ellipse([280,int(h*0.53),340,int(h*0.58)],fill=(255,255,255))
    else:
        # shelves with goods
        for sy in [int(h*0.22),int(h*0.50)]:
            d.rectangle([140,sy,1140,sy+18],fill=(140,96,58))
            for i,c in enumerate([(244,194,48),(212,205,190),(70,90,120),(190,120,80),(240,230,210)]):
                x=200+i*180; d.rounded_rectangle([x,sy-120,x+110,sy],18,fill=c,outline=(90,80,70),width=3); d.rectangle([x+25,sy-85,x+85,sy-45],fill=(255,255,255,70))
    out=ROOT/'frontend/public/images/home'/f'{kind}.webp'; out.parent.mkdir(parents=True,exist_ok=True); im.save(out,'WEBP',quality=88)
for it in cat: product(it)
scene(None,'welcome'); scene(None,'shop-scene')
print('fallback images done')
