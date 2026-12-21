import io, os, time, urllib.parse
from pathlib import Path
import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "frontend/public/images"
CATS = [
    (1, "PAPER", "纸品", "paper"),
    (2, "CLEAN", "清洁用品", "clean"),
    (3, "STORAGE", "收纳用品", "storage"),
    (4, "CARE", "个人护理", "care"),
    (5, "KITCHEN", "厨房用品", "kitchen"),
    (6, "BATH", "洗浴用品", "bath"),
    (7, "TABLEWARE", "餐饮器具", "tableware"),
    (8, "HOME", "居家日用", "home"),
]
P = [
 (1,"S1",1,"抽纸","9.90","3层 120抽×6包","提",1,"tissue-01","soft pack facial tissue"),
 (2,"S2",2,"洗衣液","39.90","2kg 家庭装","瓶",10,"laundry-01","modern laundry detergent bottle with handle"),
 (3,"S3",3,"收纳盒","19.90","中号 28L 带盖","个",0,"box-01","light translucent storage box with lid"),
 (4,"S4",1,"卷纸","24.90","4层 10卷装","提",60,"roll-01","toilet paper rolls package"),
 (5,"S5",1,"厨房纸","16.90","2卷 吸油吸水","提",45,"kitchen-towel-01","kitchen paper towel rolls"),
 (6,"S6",1,"手帕纸","9.90","10包便携装","条",80,"pocket-tissue-01","pocket tissue packs"),
 (7,"S7",1,"湿厕纸","19.90","80抽×3包","组",35,"flushable-wipe-01","flushable wet toilet wipes packs"),
 (8,"S8",1,"棉柔巾","22.90","100抽 加厚","包",50,"cotton-towel-01","soft cotton face towel box"),
 (9,"S9",2,"洗洁精","15.90","1.5kg 柠檬香","瓶",70,"dish-soap-01","dishwashing liquid bottle"),
 (10,"S10",2,"垃圾袋","12.90","45×50cm 100只","卷",90,"trash-bag-01","roll of garbage bags"),
 (11,"S11",2,"海绵擦","8.90","5片装 双面","包",100,"sponge-01","kitchen cleaning sponges"),
 (12,"S12",2,"地板清洁剂","29.90","1L 清新香型","瓶",40,"floor-cleaner-01","floor cleaner bottle"),
 (13,"S13",2,"衣物去渍笔","18.90","20ml 便携","支",55,"stain-pen-01","stain remover pen"),
 (14,"S14",3,"衣架","29.90","10只装 防滑","组",65,"hanger-01","set of modern clothes hangers"),
 (15,"S15",3,"挂钩","9.90","6只装 强力粘","板",85,"hook-01","adhesive wall hooks"),
 (16,"S16",3,"密封袋","14.90","中号 30只","盒",75,"zip-bag-01","resealable food storage bags"),
 (17,"S17",3,"抽屉分隔板","25.90","4片组合","套",30,"drawer-divider-01","drawer organizer dividers"),
 (18,"S18",3,"脏衣篮","49.90","55L 可折叠","个",22,"laundry-basket-01","foldable laundry basket"),
 (19,"S19",2,"厨房纸", None, None, None, None, None, None), # placeholder removed below
]
# rebuild full list cleanly
P = [
 (1,"S1",1,"抽纸","9.90","3层 120抽×6包","提",1,"tissue-01","soft pack facial tissue box"),
 (2,"S2",2,"洗衣液","39.90","2kg 家庭装","瓶",10,"laundry-01","modern laundry detergent bottle with handle"),
 (3,"S3",3,"收纳盒","19.90","中号 28L 带盖","个",0,"box-01","light translucent storage box with lid"),
 (4,"S4",1,"卷纸","24.90","4层 10卷装","提",60,"roll-01","toilet paper rolls package"),
 (5,"S5",1,"厨房纸","16.90","2卷 吸油吸水","提",45,"kitchen-towel-01","kitchen paper towel rolls"),
 (6,"S6",1,"手帕纸","9.90","10包便携装","条",80,"pocket-tissue-01","pocket tissue packs"),
 (7,"S7",1,"湿厕纸","19.90","80抽×3包","组",35,"flushable-wipe-01","flushable wet wipes packs"),
 (8,"S8",1,"棉柔巾","22.90","100抽 加厚","包",50,"cotton-towel-01","soft cotton face towel box"),
 (9,"S9",2,"洗洁精","15.90","1.5kg 柠檬香","瓶",70,"dish-soap-01","dishwashing liquid bottle"),
 (10,"S10",2,"垃圾袋","12.90","45×50cm 100只","卷",90,"trash-bag-01","roll of garbage bags"),
 (11,"S11",2,"海绵擦","8.90","5片装 双面","包",100,"sponge-01","kitchen cleaning sponges"),
 (12,"S12",2,"地板清洁剂","29.90","1L 清新香型","瓶",40,"floor-cleaner-01","floor cleaner bottle"),
 (13,"S13",2,"衣物去渍笔","18.90","20ml 便携","支",55,"stain-pen-01","stain remover pen"),
 (14,"S14",3,"衣架","29.90","10只装 防滑","组",65,"hanger-01","set of modern clothes hangers"),
 (15,"S15",3,"挂钩","9.90","6只装 强力粘","板",85,"hook-01","adhesive wall hooks"),
 (16,"S16",3,"密封袋","14.90","中号 30只","盒",75,"zip-bag-01","resealable food storage bags"),
 (17,"S17",3,"抽屉分隔板","25.90","4片组合","套",30,"drawer-divider-01","drawer organizer dividers"),
 (18,"S18",3,"脏衣篮","49.90","55L 可折叠","个",22,"laundry-basket-01","foldable laundry basket"),
 (19,"S19",4,"牙刷","12.90","4支装 软毛","组",95,"toothbrush-01","set of toothbrushes"),
 (20,"S20",4,"牙膏","19.90","120g 清新薄荷","支",70,"toothpaste-01","toothpaste tube"),
 (21,"S21",4,"漱口水","24.90","500ml 清新","瓶",48,"mouthwash-01","mouthwash bottle"),
 (22,"S22",4,"牙线棒","15.90","50支装","盒",66,"floss-01","dental floss picks box"),
 (23,"S23",4,"梳子","16.90","气垫按摩款","把",44,"comb-01","cushion hair brush"),
 (24,"S24",4,"指甲剪","14.90","不锈钢 便携","个",78,"nail-clipper-01","stainless steel nail clipper"),
 (25,"S25",5,"砧板","59.90","中号 抗菌款","块",26,"cutting-board-01","wooden cutting board"),
 (26,"S26",5,"锅铲","29.90","硅胶 耐高温","把",37,"spatula-01","silicone kitchen spatula"),
 (27,"S27",5,"削皮器","12.90","不锈钢 多功能","个",88,"peeler-01","stainless steel peeler"),
 (28,"S28",5,"保鲜膜","18.90","30cm×60m","卷",52,"cling-film-01","cling film roll"),
 (29,"S29",5,"隔热手套","22.90","加厚 防烫","副",41,"oven-mitt-01","fabric oven mitt"),
 (30,"S30",5,"沥水篮","26.90","双层 可折叠","个",33,"drain-basket-01","collapsible colander basket"),
 (31,"S31",6,"毛巾","24.90","70×34cm 纯棉","条",64,"towel-01","folded soft cotton towel"),
 (32,"S32",6,"浴巾","59.90","70×140cm 加厚","条",28,"bath-towel-01","folded bath towel"),
 (33,"S33",6,"洗发水","49.90","500ml 柔顺","瓶",46,"shampoo-01","shampoo bottle"),
 (34,"S34",6,"沐浴露","39.90","500ml 清新","瓶",50,"body-wash-01","body wash bottle"),
 (35,"S35",6,"护发素","45.90","400ml 滋润","瓶",39,"conditioner-01","hair conditioner bottle"),
 (36,"S36",6,"洗手液","19.90","500ml 泡沫泵","瓶",72,"hand-soap-01","foaming hand soap pump bottle"),
 (37,"S37",7,"玻璃杯","19.90","350ml 耐热","个",68,"glass-01","clear glass tumbler"),
 (38,"S38",7,"饭盒","39.90","分格 1000ml","个",42,"lunch-box-01","bento lunch box with compartments"),
 (39,"S39",7,"筷子","16.90","10双装 防滑","组",74,"chopsticks-01","set of reusable chopsticks"),
 (40,"S40",7,"陶瓷碗","29.90","4只装 4.5寸","组",36,"ceramic-bowl-01","set of ceramic bowls"),
 (41,"S41",7,"陶瓷盘","34.90","2只装 8寸","组",31,"ceramic-plate-01","set of ceramic plates"),
 (42,"S42",7,"保温杯","89.90","500ml 不锈钢","个",24,"thermos-01","stainless steel insulated bottle"),
 (43,"S43",8,"折叠伞","39.90","晴雨两用","把",47,"umbrella-01","foldable umbrella"),
 (44,"S44",8,"室内拖鞋","29.90","防滑 软底","双",58,"slippers-01","pair of indoor slippers"),
 (45,"S45",8,"门垫","35.90","60×90cm 吸水","块",27,"door-mat-01","doormat"),
 (46,"S46",8,"粘毛滚筒","14.90","可撕式 带替换","个",63,"lint-roller-01","lint roller"),
 (47,"S47",8,"购物袋","12.90","大号 可折叠","个",77,"shopping-bag-01","foldable reusable shopping bag"),
 (48,"S48",8,"衣物防尘罩","19.90","3只装 加厚","组",49,"garment-bag-01","set of garment dust covers"),
]
assert len(P)==48 and len({x[0] for x in P})==48

def gen_sql():
    code_by_id = {c[0]: c for c in CATS}
    sql5 = """-- V005 商品图片/规格/单位与订单行快照字段（增量）
SET NAMES utf8mb4;
USE daily_shop;
ALTER TABLE product
  ADD COLUMN image_path VARCHAR(255) NULL COMMENT '商品图片相对路径',
  ADD COLUMN spec VARCHAR(128) NULL COMMENT '规格',
  ADD COLUMN unit VARCHAR(16) NULL COMMENT '计价单位';
ALTER TABLE order_item
  ADD COLUMN spec_snapshot VARCHAR(128) NULL COMMENT '规格快照',
  ADD COLUMN unit_snapshot VARCHAR(16) NULL COMMENT '单位快照',
  ADD COLUMN image_path_snapshot VARCHAR(255) NULL COMMENT '图片路径快照';
"""
    lines = ["-- V006 八类 48 款商品目录（保留原 1-3 号商品、价格、实验库存）", "SET NAMES utf8mb4;", "USE daily_shop;"]
    for cid, code, name, slug in CATS:
        lines.append(f"INSERT IGNORE INTO category (id, code, name) VALUES ({cid}, '{code}', '{name}');")
    # update existing three
    for pid, sku, cid, name, price, spec, unit, stock, slug, prompt in P[:3]:
        path = f"/images/products/{code_by_id[cid][3]}/{slug}.webp"
        lines.append(f"UPDATE product SET image_path='{path}', spec='{spec}', unit='{unit}' WHERE id={pid};")
    for pid, sku, cid, name, price, spec, unit, stock, slug, prompt in P[3:]:
        path = f"/images/products/{code_by_id[cid][3]}/{slug}.webp"
        lines.append(f"INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES ({pid}, '{sku}', {cid}, '{name}', {price}, 1, '{path}', '{spec}', '{unit}');")
        lines.append(f"INSERT IGNORE INTO inventory (product_id, available) VALUES ({pid}, {stock});")
        if stock > 0:
            lines.append(f"INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES ({pid}, NULL, 4, 'INIT', {stock}, {stock}, '初始入库', 'INIT:{pid}');")
    # ensure existing 1-3 inventory untouched; V006 also updates paths for existing
    Path('db/migrations/V005__product_media_snapshot.sql').write_text(sql5, encoding='utf-8')
    Path('db/migrations/V006__catalog_48.sql').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    sql7 = """-- V007 到店收款结算字段与约束
SET NAMES utf8mb4;
USE daily_shop;
ALTER TABLE shop_order
  ADD COLUMN settled_at DATETIME(3) NULL COMMENT '收款交付时间(UTC)',
  ADD COLUMN settled_by BIGINT NULL COMMENT '经办店员',
  ADD COLUMN settled_amount DECIMAL(12,2) NULL COMMENT '实收金额',
  ADD CONSTRAINT fk_order_settled_by FOREIGN KEY (settled_by) REFERENCES app_user (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT ck_order_settled CHECK (
    (settled_at IS NULL AND settled_by IS NULL AND settled_amount IS NULL)
    OR (settled_at IS NOT NULL AND settled_by IS NOT NULL AND settled_amount IS NOT NULL
        AND status = 'COMPLETED' AND settled_amount = total_amount)
  );
"""
    Path('db/migrations/V007__order_settlement.sql').write_text(sql7, encoding='utf-8')
    # catalog json for images/reference
    import json
    catalog = [dict(id=p[0], sku=p[1], category_id=p[2], category=code_by_id[p[2]][2], name=p[3], price=p[4], spec=p[5], unit=p[6], stock=p[7], slug=p[8], prompt=p[9], image=f"/images/products/{code_by_id[p[2]][3]}/{p[8]}.webp") for p in P]
    (ROOT/'docs/catalog-48.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding='utf-8')
    print('SQL and catalog json written')

def download(url, dest, size=(512,512)):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 2000: return
    for attempt in range(6):
        try:
            r = requests.get(url, timeout=90)
            if r.status_code != 200:
                time.sleep(3 + attempt * 2)
                continue
            if r.status_code == 200 and len(r.content) > 1500:
                im = Image.open(io.BytesIO(r.content)).convert('RGB')
                im = im.resize(size, Image.LANCZOS)
                im.save(dest, 'WEBP', quality=84, method=4)
                return
        except Exception as e:
            time.sleep(4)
    print('FAILED', dest)

def gen_images():
    from concurrent.futures import ThreadPoolExecutor
    code_by_id = {c[0]: c for c in CATS}
    tasks = []
    for pid, sku, cid, name, price, spec, unit, stock, slug, prompt in P:
        dest = IMG / f"products/{code_by_id[cid][3]}/{slug}.webp"
        p = f"clean studio product photograph of {prompt}, centered, warm white background, soft natural light, modern minimalist Japanese home goods style, no text, no logo, no watermark, square composition"
        tasks.append((f"https://image.pollinations.ai/prompt/{urllib.parse.quote(p)}?width=512&height=512&nologo=true&seed={1000+pid}", dest, (640,640)))
    scenes = [
        ("welcome", "cozy sunlit wooden table with a beige woven basket filled with unbranded daily household goods, folded towels, tissue box and pump soap bottle, warm cream wall, soft afternoon side light, no people, no text, no logo, photographic, horizontal composition", (1280,820)),
        ("shop-scene", "bright modern home interior with daily household essentials neatly arranged on wooden shelves, towels, storage baskets, cleaning bottles, warm sunlight, cozy lifestyle photography, no people, no text, no logo", (1280,720)),
    ]
    for slug, prompt, size in scenes:
        tasks.append((f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}?width={size[0]}&height={size[1]}&nologo=true&seed=7049", IMG / f"home/{slug}.webp", size))
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(lambda t: download(*t), tasks))
    print('images generated')

if __name__ == '__main__':
    gen_sql()
    gen_images()
