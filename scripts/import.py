#!/usr/bin/env python3
"""Import paintings from raw/ into the site.

  scripts/import.py            add new files to _data/works.yml, build missing images
  scripts/import.py --force    rebuild every image (e.g. after changing the watermark)
  scripts/import.py --review   list entries that still have a `review` note

Existing entries in _data/works.yml are never modified, only new ones are appended.
To drop a work from the site set `hidden: true`; a deleted entry would be re-imported.
"""
import hashlib, os, re, subprocess, sys, unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RAW, DATA = ROOT / "raw", ROOT / "_data/works.yml"
FULL, THUMB, IMG = ROOT / "assets/works", ROOT / "assets/thumbs", ROOT / "assets/img"
WATERMARK = "https://redka.su"
FONT = "DejaVu-Sans"
SRGB = "/usr/share/color/icc/ghostscript/srgb.icc"
JOBS = max(1, (os.cpu_count() or 4) - 2)
IN_STOCK = "в наличии"
CATEGORIES = {"корабли": "korabli", "Севастополь": "sevastopol", "фантастика": "fantastika",
              "КОТЫ": "koty", "Натюрморты": "natyurmorty"}
EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}

# Photos of the artist, used on the about page instead of the gallery.
PORTRAITS = {"Ник Редька 02": "portrait", "Редька Николай Николаевич": "plein-air"}
SKIP = {"IMGP5513"}  # snapshot with another person

# Filed only under "в наличии": category chosen by looking at the picture.
GUESSED = {"Чёрное море, Крым. На стоянке": "korabli"}
# Same painting photographed twice (checked by eye). The first one is kept.
MERGE = [
    ("Вуазен на Графской пристани", "Делане-Бельвиль у Гравской"),
    ("БК Александр Второй", "Броненосцы Севастополя"),
    ("Севастополь. ХМ 40х30 см, 2009", "СЕВАСТОПОЛЬ. ХМ 40х30 см, 2011"),
    ("Красные розы", "Розочки аленькие"),
    ("Севастополь, мыс Николаевский", "Мыс Николаевский"),
    ("Севастополь, Первый гордской", "Первый Севастопольский (Циганский)"),
    ("Балаклава, Водолазка. ХМ30", "Яик, Водолазка"),
    ("Черноморские шаланды, За час", "За час до Рассвета"),
    ("Севастопольский морской котик Пызик", "Севастопольский рыженнький"),
    ("Веечер на Севастопольском", "вечер на рейде 98"),
    ("Луна, рейд Севастополя", "Рейд Севастополя Луна"),
    ("Звёздный мост. ХМ 70х100", "Звёздный мост. ХМ 7-0"),
]
# Look alike, not confirmed.
SIMILAR = [
    ("Сапун- Гора, первый виноматериал", "Полуторка на Сапун"),
    ("ИСХОД. ХМ 40х60", "Исход. хМ 60х80 см, 2022"),
    ("Средний Черноморский сейнер. хМ", "Средний Черноморский Сейнер. ХМ"),
    ("Самолёт Калинина над", "самолёт Калинина. Хм"),
    ("Весна на Херсонесе", "Весна в Херсонесе"),
    ("Севастополь, Первый гордской", "Первый севастопольский тоннель (цыганский)"),
    ("Одиночное плавание", "Под звёздами, среди волн"),
    ("Херсонес, Владимирский собор", "Владимирский собор на Херсонесе"),
    ("Люська", "Собацюндра"),
    ("Крым, Чёрное море, луна", "Крым, Чёрное море Луна"),
]
NOTES = {"в увольнение, мсх 08": "на фото впечатана подпись с телефоном",
         "Фестиваль фантастики 2007": "афиша, а не картина; на ней указан 2006 год"}

MATERIAL = re.compile(r"(?<![а-яё])([хж]\s*-?\s*м(?:-орг)?)(?![а-яё])|(?<=\.)м(?=\s*\d)", re.I)
SIZE = re.compile(r"(?<!\d)(\d{1,3})\s*[хxъ]\s*(\d{1,3})(?:\s*[хx]\s*(\d{1,3}))?(?!\d)", re.I)
YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
TRANSLIT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    "a b v g d e e zh z i y k l m n o p r s t u f kh ts ch sh sch _ y _ e yu ya".replace("_", "").split(" ")))


def stem(path):
    name = unicodedata.normalize("NFC", path.name)
    name = "" if name.startswith(".") else os.path.splitext(name)[0]
    return re.sub(r"\s+", " ", name).strip()


def clean_title(t):
    t = re.sub(r"\s+", " ", t).strip(" ,;")
    t = re.sub(r"\s+([,.;:!])", r"\1", t)
    t = re.sub(r"([,.!])(?=[А-ЯЁа-яё\d])", r"\1 ", t)
    t = re.sub(r"\.{2,}$", "…", t).rstrip(" .,;").replace("…", "...")
    t = re.sub(r"\bC(?=[а-яё])", "С", t)  # latin C
    letters = [c for c in t if c.isalpha()]
    if len(letters) > 4 and sum(c.isupper() for c in letters) > len(letters) * 0.8:
        t = t.lower()
    t = re.sub(r"\bсевастопол(ь|я|ю|е|ем)\b", r"Севастопол\1", t)
    return t[:1].upper() + t[1:]


def parse(name):
    """Return (title, material, size, year, problems)."""
    s = re.sub(r"(?<=\d)[оО]+(?=\d|\s*см)", lambda m: "0" * len(m[0]), name)
    problems = []
    if not s or re.match(r"(DSC_|рр \(|\d{8}_)", s):
        return "Без названия", None, None, None, ["нет названия"]
    m, z = MATERIAL.search(s), SIZE.search(s)
    cuts = [x.start() for x in (m, z) if x]
    if not cuts:
        cuts = [x.start() for x in [YEAR.search(s)] if x and x.end() > len(s) - 5]
    cut = min(cuts, default=len(s))
    title, tail = clean_title(s[:cut]), s[cut:]
    if m is None:
        material = None
        problems.append("материал не указан")
    elif "орг" in m[0].lower():
        material = "оргалит, масло"
        problems.append("материал записан как «Х-М-орг», проверить")
    elif len(m[0]) == 1:
        material = "масло"
    else:
        material = "холст, масло"
        if m[0].lower().startswith("ж"):
            problems.append("материал записан как «ЖМ»")
    size = None
    if z:
        nums = [int(n) for n in z.groups() if n]
        if all(10 <= n <= 200 for n in nums):
            size = "×".join(map(str, nums)) + " см"
    if not size:
        problems.append("размер не указан или с опечаткой")
    y = YEAR.search(tail)
    year = int(y[1]) if y and 1970 <= int(y[1]) <= 2026 else None
    if not year:
        problems.append("год не указан или с опечаткой")
    if "похищена" in title.lower():
        problems.append("в названии пометка о похищении")
    return title or "Без названия", material, size, year, problems


def slugify(t):
    s = "".join(TRANSLIT.get(c, c) for c in t.lower())
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60].strip("-") or "rabota"


def rel(p):
    return str(p.relative_to(RAW))


def folders(p):
    return [x.strip() for x in p.relative_to(RAW).parts[:-1]]


def collect():
    files = sorted(p for p in RAW.rglob("*") if p.is_file() and p.suffix.strip().lower() in EXTS | {""})
    files = [p for p in files if p.suffix or p.name.lower() == ".jpg"]
    files = [p for p in files if stem(p) not in SKIP and stem(p) not in PORTRAITS]
    with ThreadPoolExecutor(JOBS) as ex:
        hashes = list(ex.map(lambda p: hashlib.md5(p.read_bytes()).hexdigest(), files))
    groups = {}
    for p, h in zip(files, hashes):
        groups.setdefault(h, []).append(p)
    groups = list(groups.values())

    def find(prefix):
        prefix = re.sub(r"\s+", " ", prefix)
        return next((g for g in groups if any(stem(p).startswith(prefix) for p in g)), None)

    keep = {}
    for a, b in MERGE:
        ga, gb = find(a), find(b)
        if ga is None or gb is None:
            print(f"MERGE rule not matched: {a} / {b}", file=sys.stderr)
        elif ga is not gb:
            keep[id(ga)] = [p for p in ga if stem(p).startswith(re.sub(r"\s+", " ", a))][0]
            ga.extend(gb)
            groups = [g for g in groups if g is not gb]
    return groups, keep


def entry(group, preferred, used):
    def rank(p):
        return (p != preferred, len(parse(stem(p))[4]), IN_STOCK in folders(p), rel(p))
    group = sorted(group, key=rank)
    main = group[0]
    title, material, size, year, problems = parse(stem(main))
    cats = [CATEGORIES[folders(p)[0]] for p in group if folders(p)[0] in CATEGORIES and len(folders(p)) == 1]
    if not cats:  # raw/Севастополь/в наличии
        cats = [CATEGORIES[folders(p)[0]] for p in group if folders(p)[0] in CATEGORIES]
    if not cats:
        cats = [next((c for k, c in GUESSED.items() if stem(main).startswith(k)), "sevastopol")]
        problems.append("категория выбрана по изображению")
    seen = {(title.lower(), size, year)}
    for p in group[1:]:
        t, _, s, y, _ = parse(stem(p))
        if (t.lower(), s, y) not in seen:
            seen.add((t.lower(), s, y))
            problems.append("другая подпись к этой же картине: " + stem(p))
    for a, b in SIMILAR:
        for x, other in ((a, b), (b, a)):
            if any(stem(p).startswith(re.sub(r"\s+", " ", x)) for p in group):
                problems.append("возможно, та же картина, что и: " + other)
    problems += [n for k, n in NOTES.items() if any(stem(p).startswith(k) for p in group)]
    base = slugify(title)
    slug, n = base, 2
    while slug in used:
        slug, n = f"{base}-{n}", n + 1
    used.add(slug)
    e = {"id": slug, "title": title, "material": material, "size": size, "year": year,
         "categories": list(dict.fromkeys(cats)),
         "tags": [IN_STOCK] if any(IN_STOCK in folders(p) for p in group) else [],
         "source": rel(main)}
    if problems:
        e["review"] = "; ".join(problems)
    return e


def convert(args):
    env = dict(os.environ, MAGICK_THREAD_LIMIT="1")
    r = subprocess.run(["convert", *map(str, args)], capture_output=True, text=True, env=env)
    return r.returncode, r.stderr.strip()


def source_args(src, hint):
    # Resize before the profile conversion: converting full-size pixels is slow.
    # "[0]" = first page of TIFF. The jpeg hint makes decoding much faster.
    a = ["-define", f"jpeg:size={hint}x{hint}", f"{src}[0]", "-auto-orient", "-resize", "800x800>",
         "-background", "white", "-alpha", "remove", "-alpha", "off"]
    if os.path.exists(SRGB):
        a += ["-profile", SRGB]  # converts Adobe RGB files, no-op for sRGB
    return a


def build(work, force):
    src, full, thumb = RAW / work["source"], FULL / f"{work['id']}.jpg", THUMB / f"{work['id']}.jpg"
    if not force and full.exists() and thumb.exists():
        return None
    if not src.exists():
        return f"missing source: {src}"
    code, err = convert(source_args(src, 1600) + [
        "-strip", "-interlace", "Plane", "-sampling-factor", "4:2:0",
        "(", "+clone", "-resize", "440x440>", "-quality", "78", "-write", thumb.with_suffix(".tmp.jpg"), "+delete", ")",
        "-font", FONT, "-pointsize", "13", "-gravity", "SouthWest",
        "-fill", "#0009", "-annotate", "+11+7", WATERMARK,
        "-fill", "#fffc", "-annotate", "+10+8", WATERMARK, "-quality", "84", full.with_suffix(".tmp.jpg")])
    if code:
        return f"{src}: {err}"
    for p in (thumb, full):  # rename last, so an interrupted run leaves no broken files
        p.with_suffix(".tmp.jpg").replace(p)
    return None


def main():
    works = yaml.safe_load(DATA.read_text()) if DATA.exists() else []
    works = works or []
    if "--review" in sys.argv:
        todo = [w for w in works if w.get("review")]
        for w in todo:
            print(f"{w['id']}\n    {w['title']} | {w['source']}\n    {w['review']}")
        print(f"\n{len(todo)} of {len(works)}")
        return
    known, used = {w["source"] for w in works}, {w["id"] for w in works}
    groups, keep = collect()
    new = [entry(g, keep.get(id(g)), used) for g in groups if not any(rel(p) in known for p in g)]
    if new:
        with DATA.open("a") as f:
            for e in new:
                f.write(yaml.safe_dump([e], allow_unicode=True, sort_keys=False, width=1000,
                                       default_flow_style=None) + "\n")
    for d in (FULL, THUMB, IMG):
        d.mkdir(parents=True, exist_ok=True)
    force = "--force" in sys.argv
    works += new
    with ThreadPoolExecutor(JOBS) as ex:
        errors = [e for e in ex.map(lambda w: build(w, force), works) if e]
    for p in RAW.rglob("*"):
        if stem(p) in PORTRAITS and (force or not (IMG / f"{PORTRAITS[stem(p)]}.jpg").exists()):
            convert(source_args(p, 1600) + ["-strip", "-quality", "84",
                                            IMG / f"{PORTRAITS[stem(p)]}.jpg"])
    # Thumbnail proportions for the layout, so the page does not jump while loading.
    out = subprocess.run(["identify", "-ping", "-format", "%t: [%w, %h]\n", *map(str, sorted(THUMB.glob("*.jpg")))],
                         capture_output=True, text=True, check=True).stdout
    (ROOT / "_data/dims.yml").write_text("# generated by scripts/import.py\n" +
        re.sub(r"^(.*?): ", r'"\1": ', out, flags=re.M))
    print(f"added {len(new)}, total {len(works)}, to review {sum('review' in w for w in works)}, errors {len(errors)}")
    print("\n".join(errors))


if __name__ == "__main__":
    main()
