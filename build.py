#!/usr/bin/env python3
"""Rebuild capturethesun.com as a static site.

Reads the crawled copy of the old Classic-ASP site in _mirror/, keeps its text,
photos and documents, and writes a modern static site to site/.

    python build.py            # build
    python -m http.server -d site 8080
"""
import datetime, glob, html, json, os, re, shutil, struct
import urllib.parse as up

ROOT = os.path.dirname(os.path.abspath(__file__))
MIR, SRC, OUT = (os.path.join(ROOT, d) for d in ("_mirror", "src", "site"))
BASE = "https://www.capturethesun.com"
# ponytail: the form still posts to the old ASP mailer; swap this for a form
# service (or keep the .asp on the server) when the old site is retired.
FORM_ACTION = BASE + "/contact/contactformmail.asp"
# DEMO_PREFIX=/repo-name builds a preview for a sub-path host (GitHub Pages project site):
# links get the prefix, every page is noindex, and the contact form does not send.
DEMO = os.environ.get("DEMO_PREFIX", "").rstrip("/")
FORM_DEMO = ' onsubmit="alert(\'Preview site: this form is not connected.\');return false"' if DEMO else ""
YEAR = datetime.date.today().year
YEARS = YEAR - 1977
PHONE, TEL, EMAIL = "(973) 691-8483", "+19736918483", "info@capturethesun.com"
GOOGLE_REVIEW = "https://g.page/r/CcCPnwWSS8BZEAI/review"
FACEBOOK = "https://www.facebook.com/SolarLivingInc"
ANGI = "https://www.angi.com/companylist/us/nj/fair-lawn/solar-living%2C-inc-reviews-374068.htm"
DEFAULT_OG = "/images/photogallery/lebanon-pool.jpg"

SECTIONS = {"pools": "Solar Pool Heating", "hotwater": "Solar Hot Water", "photovoltaics": "Solar Electric",
            "hybrid": "Hybrid Systems", "components": "Components", "support": "Product Support",
            "about": "About", "dictionary": "Solar Dictionary"}
NAV = [("Pool Heating", "/pools/"), ("Hot Water", "/hotwater/"), ("Solar Electric", "/photovoltaics/"),
       ("Hybrid", "/hybrid/"), ("Components", "/components/"),
       ("Resources", [("Incentives", "/incentives/"), ("Promotions", "/promotion/"), ("Financing", "/financing/"),
                      ("Product Support", "/support/"), ("Solar Dictionary", "/dictionary/")]),
       ("About", [("Who We Are", "/about/"), ("Services", "/about/services/"), ("Service Area", "/about/service-area/"),
                  ("Installation Quality", "/about/quality/"), ("Contact Us", "/contact/")])]
STATIC_MAP = {"/about/servicearea.asp": "/about/service-area/", "/about/services.asp": "/about/services/",
              "/about/newaddress.asp": "/about/new-address/", "/about/press": "/about/"}

ARTICLES, CATS, PARTS = {}, {}, set()   # old ids -> new slugs, filled before any link is rewritten
PAGES = []                   # (url, title) of everything written, for sitemap.xml
REDIRECTS = {}               # old url -> new url
CASE = {}                    # lower-cased asset url -> url as the file is really named

# ---------------------------------------------------------------- helpers
esc = lambda s: html.escape(html.unescape(s), quote=True)
slug = lambda s: re.sub(r"[^a-z0-9]+", "-", html.unescape(s).lower()).strip("-")
text = lambda h: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()
ARROW = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'
CHEV = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>'
PDF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></svg>'


def real(u):
    """The old IIS server ignored case in URLs; static hosts do not."""
    return CASE.get(u.lower(), u)


def read(rel):
    b = open(os.path.join(MIR, rel), "rb").read()
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:      # a few old pages are really Windows-1252
        return b.decode("cp1252")


def body(t):
    i, j = t.find('<div id="content">'), t.find('<div id="footer">')
    return re.sub(r"<!--.*?-->", "", t[i + 18:j], flags=re.S)


def imgsize(path):
    """(w, h) of a png/gif/jpeg without third-party libraries, else None."""
    try:
        d = open(path, "rb").read()
    except OSError:
        return None
    if d[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", d[16:24])
    if d[:3] == b"GIF":
        return struct.unpack("<HH", d[6:10])
    i = 2
    while d[:2] == b"\xff\xd8" and i + 9 < len(d):
        if d[i] != 0xFF:
            i += 1
            continue
        if d[i + 1] in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", d[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    return None


def remap(href, page):
    """Old-site link (relative to old page path) -> new clean URL."""
    href = html.unescape(href.strip())
    if href.startswith(("mailto:", "tel:", "#", "javascript:")):
        return href
    u = up.urlsplit(up.urljoin(BASE + page, href))
    if u.netloc.replace("www.", "") != "capturethesun.com":
        return href
    path, q, frag = u.path or "/", dict(up.parse_qsl(u.query)), ("#" + u.fragment if u.fragment else "")
    low = path.lower()
    if low.endswith("productdetail.asp"):
        key = slug(q.get("cat", "") + "-" + q.get("part", ""))
        if key in PARTS:
            return f"/components/p/{key}/"
        return f"/components/c/{CATS[q['cat']]}/" if q.get("cat") in CATS else "/components/"   # discontinued part
    if low.endswith("cataloglist.asp"):
        if q.get("srchsub") in CATS:
            return f"/components/c/{CATS[q['srchsub']]}/"
        return "/components/" + (f"?q={up.quote(q['srchkeyword'])}" if q.get("srchkeyword") else "")
    if low.endswith("packagedetail.asp"):
        return f"/components/packages/{slug(q.get('pkgid', ''))}/"
    if low.endswith("packagelist.asp"):
        return "/components/packages/"
    if low.endswith("showphoto.asp"):
        d = path.rsplit("/", 1)[0] + "/"
        if d == "/support/":
            d = f"/support/{ARTICLES['102']}/"
        return f"{d}#photo-{q.get('photo', '1')}"
    if low.endswith("article.asp"):
        return f"/support/{ARTICLES[q['article']]}/" if q.get("article") in ARTICLES else "/support/"
    if low.rstrip("/") in ("/dictionary", "/dictionary/default.asp"):
        return "/dictionary/" + (f"#{q['dict']}" if q.get("dict") else "")
    if low.rstrip("/") in STATIC_MAP:
        return STATIC_MAP[low.rstrip("/")] + frag
    if low.endswith("/default.asp"):
        path = path[:-11]
    if re.search(r"\.\w{2,5}$", path) and not low.endswith(".asp"):
        return up.quote(path) + frag            # image / pdf: same path as before
    if not path.endswith("/"):
        path += "/"
    return path + ("?" + up.urlencode(q) if q and path == "/contact/" else "") + frag


def figure(n, full, title, desc):
    s = imgsize(os.path.join(MIR, up.unquote(full).lstrip("/"))) or (730, 480)
    return (f'<figure class="shot" id="photo-{n}"><a href="{esc(full)}" data-lightbox data-title="{esc(title)}" '
            f'data-desc="{esc(desc)}"><img src="{esc(full)}" alt="{esc(title)} – {esc(desc)[:110]}" width="{s[0]}" '
            f'height="{s[1]}" loading="lazy" decoding="async"></a><figcaption><strong>{title}</strong>'
            f'<span>{desc}</span></figcaption></figure>')


def clean(c, page):
    """Old content HTML -> tidy HTML with new links, lazy images, grids instead of layout tables."""
    c = re.sub(r"""\s+on(?:click|mouseover|mouseout|change)\s*=\s*(?:'[^']*'|"[^"]*")""", "", c, flags=re.I)
    c = re.sub(r"<p>(?:&nbsp;|\s)*</p>", "", c)
    c = re.sub(r'<a name="([^"]*)">\s*</a>', r'<span id="\1"></span>', c)
    c = re.sub(r"<(/?)h1\b", r"<\1h2", c, flags=re.I)

    def table(m):
        t = m.group(0)
        if 'class="gallery"' in t:           # photo thumbnails -> lightbox grid of the full-size photos
            figs = []
            for n, thumb, title, desc in re.findall(
                    r'<td class="gallery">\s*<a href="showphoto\.asp\?photo=(\d+)">\s*<img class="gallerythumb" src="([^"]*)"'
                    r'[^>]*></a><br>\s*<strong>(.*?)</strong><br>\s*<small>(.*?)</small>', t, flags=re.S):
                full = thumb.replace("thumb_", "")
                if not os.path.exists(os.path.join(MIR, full.lstrip("/"))):
                    full = thumb
                figs.append(figure(n, full, title.strip(), desc.strip()))
            return '<div class="gallery">' + "".join(figs) + "</div>"
        if 'class="frontpage' in t:           # image-link tables -> tiles
            return '<div class="tiles">' + "".join(re.findall(r"<a\b[^>]*>.*?</a>", t, flags=re.S)) + "</div>"
        t = re.sub(r"<table\b[^>]*>", "<table>", t, count=1)
        return f'<div class="table-wrap">{t}</div>'
    c = re.sub(r"<table\b[^>]*>.*?</table>", table, c, flags=re.S | re.I)

    def attr(m):
        k, v = m.group(1).lower(), m.group(3)
        if "data-lightbox" in m.string[max(0, m.start() - 4):m.end() + 20] or v.startswith("data:"):
            return m.group(0)
        new = remap(v, page)
        out = f'{k}="{html.escape(new, quote=True)}"'
        if k == "href" and re.match(r"https?://", new):
            out += ' target="_blank" rel="noopener"'
        return out
    c = re.sub(r"""\b(href|src)\s*=\s*(["'])(.*?)\2""", attr, c, flags=re.I | re.S)

    def img(m):
        tag = re.sub(r"\s*/?>$", "", m.group(0))
        if "loading=" in tag:
            return m.group(0)
        src = re.search(r'src="([^"]*)"', tag)
        if src and src.group(1).startswith("/") and not re.search(r"\b(width|height)\s*[=:]", tag):
            s = imgsize(os.path.join(MIR, up.unquote(src.group(1)).lstrip("/")))
            if s:
                tag += f' width="{s[0]}" height="{s[1]}"'
        if "alt=" not in tag:
            tag += ' alt=""'
        return tag + ' loading="lazy" decoding="async">'
    return re.sub(r"<img\b[^>]*>", img, c, flags=re.I)


def split_h1(c):
    """Pull the page title out of the content; images that lived inside the <h1> stay in the content."""
    m = re.search(r"<h1[^>]*>(.*?)</h1>", c, flags=re.S | re.I) or \
        re.search(r"<div class=['\"]resultshead1['\"]>(.*?)</div>", c, flags=re.S)
    if not m:
        return "", c
    imgs = "".join(re.findall(r"(?:<a\b[^>]*>\s*)?<img\b[^>]*>(?:\s*</a>)?", m.group(1)))
    return text(m.group(1)), c[:m.start()] + (f"<p>{imgs}</p>" if imgs and "class=" not in imgs else imgs) + c[m.end():]


def describe(content, title):
    for p in re.findall(r"<(?:p|li)\b[^>]*>(.*?)</(?:p|li)>", content, flags=re.S):
        d = text(p)
        if len(d) > 70:
            return d if len(d) <= 158 else d[:156].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return f"{title} – Solar Living, Inc., installing solar pool heating, solar hot water and solar electric systems in NJ, NY, PA and CT since 1977."


def first_image(content):
    m = re.search(r'(?:src|href)="(/[^"]+\.jpe?g)"', content)
    return up.unquote(m.group(1)) if m else DEFAULT_OG


def subnav_of(t, page):
    """Section menu the old site showed in its left column."""
    m = re.sub(r"<!--.*?-->", "", t[t.find('<div id="menu">'):t.find('<div id="content">')], flags=re.S)
    head = re.search(r'navmenuhead">(.*?)</div>', m)
    if not head or "&nbsp;" in head.group(1):
        return []
    return [(remap(h, page), x.strip()) for h, x in re.findall(r'<a class="navmenu" href="([^"]+)">-(.*?)-</a>', m)
            if "Return To" not in x]


# ---------------------------------------------------------------- template
MARK = re.search(r'<g id="Logo".*?</g>\s*(?=<g id="Text")', open(os.path.join(MIR, "images/header/header-logo-2021.svg"), encoding="utf-8").read(), flags=re.S).group(0)
MARK = MARK.replace("rgb(35,31,32)", "currentColor").replace("stroke:black", "stroke:currentColor")
LOGO = f'<svg viewBox="17 12 98 76" role="img" aria-label="Solar Living logo">{MARK}</svg>'

BUSINESS = {
    "@type": "HomeAndConstructionBusiness", "@id": BASE + "/#business", "name": "Solar Living, Inc.",
    "alternateName": "Solar Living", "slogan": "Capture the sun", "url": BASE + "/", "telephone": "+1-973-691-8483",
    "email": EMAIL, "foundingDate": "1977", "logo": BASE + "/images/favicon/favicon-192.png",
    "image": BASE + DEFAULT_OG, "priceRange": "$$",
    "description": f"Installer of solar pool heating, solar hot water and photovoltaic systems in New Jersey, New York, Pennsylvania and Connecticut for {YEARS} years.",
    "address": {"@type": "PostalAddress", "postOfficeBoxNumber": "1174", "addressLocality": "Fair Lawn",
                "addressRegion": "NJ", "postalCode": "07410", "addressCountry": "US"},
    "geo": {"@type": "GeoCoordinates", "latitude": 40.9404, "longitude": -74.1318},
    "areaServed": [{"@type": "State", "name": s} for s in ("New Jersey", "New York", "Pennsylvania", "Connecticut")],
    "sameAs": [FACEBOOK, ANGI],
    "knowsAbout": ["Solar pool heating", "Solar domestic hot water", "Photovoltaics", "Hybrid solar energy systems"],
}


def nav_html(url):
    def link(label, href):
        cur = ' aria-current="page"' if href == url or (href != "/" and url.startswith(href) and href.count("/") == 2) else ""
        return f'<a href="{href}"{cur}>{label}</a>'
    out = []
    for label, target in NAV:
        if isinstance(target, str):
            out.append(f"<li>{link(label, target)}</li>")
        else:
            out.append(f'<li class="has-sub"><button type="button" aria-haspopup="true">{label}{CHEV}</button><ul class="sub">'
                       + "".join(f"<li>{link(a, b)}</li>" for a, b in target) + "</ul></li>")
    return "".join(out)


def cta():
    return f'''<section class="wrap" aria-label="Get started"><div class="cta" data-reveal>
<div><h2>Put the sun to work for you.</h2><p>Call us anytime or schedule a free, no-hassle site visit. {YEARS} years of experience comes standard.</p></div>
<div class="hero-actions"><a class="btn btn-sun" href="/contact/">Contact us {ARROW}</a><a class="btn btn-ghost" href="tel:{TEL}">{PHONE}</a></div>
<div class="sun" aria-hidden="true" style="width:18rem;height:18rem;right:-6rem;top:-8rem"><i class="rays"></i></div></div></section>'''


def write(url, title, desc, main, crumbs=(), jsonld=(), og=None, seo_title=None, index=True):
    """Wrap <main> content in the site shell and write site/<url>index.html."""
    graph = [BUSINESS, *jsonld]
    if crumbs:
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": html.unescape(n), "item": BASE + u}
            for i, (n, u) in enumerate([("Home", "/"), *crumbs])]})
    full_title = seo_title or f"{html.unescape(title)} | Solar Living, Inc."
    og = BASE + up.quote(og or DEFAULT_OG)
    foot_nav = "".join(f'<li><a href="{u}">{n}</a></li>' for n, u in NAV[:5] if isinstance(u, str))
    page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{BASE}{url}">
{'' if index and not DEMO else '<meta name="robots" content="noindex,follow">'}
<meta property="og:type" content="website">
<meta property="og:site_name" content="Solar Living, Inc.">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{BASE}{url}">
<meta property="og:image" content="{og}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#071625">
<meta name="geo.region" content="US-NJ">
<meta name="geo.placename" content="Fair Lawn, New Jersey">
<meta name="geo.position" content="40.9404;-74.1318">
<meta name="google-site-verification" content="6410gr2pE8utF4TWBIFFuTYPFe26ptELQZYjmmZER_s">
<link rel="icon" href="/images/favicon/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="192x192" href="/images/favicon/favicon-192.png">
<link rel="apple-touch-icon" href="/images/favicon/favicon-180.png">
<link rel="preload" href="/assets/fonts/outfit.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/inter.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/assets/site.css">
<script>matchMedia("(prefers-reduced-motion: reduce)").matches||document.documentElement.classList.add("js")</script>
<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, separators=(",", ":"))}</script>
<script src="/assets/site.js" defer></script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<div class="progress" aria-hidden="true"></div>
<header class="site-header">
<div class="wrap bar">
<a class="brand" href="/" aria-label="Solar Living, Inc. – home">{LOGO}<span>Solar Living<small>capture the sun&trade;</small></span></a>
<nav class="nav" id="nav" aria-label="Main"><ul>{nav_html(url)}</ul></nav>
<a class="btn btn-sun head-cta" href="tel:{TEL}">{PHONE}</a>
<button class="burger" type="button" aria-label="Menu" aria-controls="nav" aria-expanded="false"><span></span><span></span><span></span></button>
</div>
</header>
<main id="main">
{main}
{cta() if url != "/contact/" else ""}
</main>
<footer class="site-footer">
<div class="wrap">
<div class="fgrid">
<div><a class="brand" href="/">{LOGO}<span>Solar Living<small>capture the sun&trade;</small></span></a>
<address>Solar Living, Inc.<br>P.O. Box 1174<br>Fair Lawn, NJ 07410<br><a href="tel:{TEL}">{PHONE}</a><br><a href="mailto:{EMAIL}">{EMAIL}</a></address>
<div class="social"><a href="{GOOGLE_REVIEW}" target="_blank" rel="noopener">Review us on Google</a><a href="{FACEBOOK}" target="_blank" rel="noopener">Facebook</a><a href="{ANGI}" target="_blank" rel="noopener">Angi</a></div></div>
<div><h2>Solar</h2><ul>{foot_nav}</ul></div>
<div><h2>Resources</h2><ul>{"".join(f'<li><a href="{u}">{n}</a></li>' for n, u in NAV[5][1])}</ul></div>
<div><h2>Company</h2><ul>{"".join(f'<li><a href="{u}">{n}</a></li>' for n, u in NAV[6][1])}<li><a href="/sitemap/">Site Map</a></li></ul></div>
</div>
<div class="legal"><span>Copyright 2001–{YEAR} Solar Living, Inc.</span><span>Solar hot water, solar pool heating &amp; photovoltaics for NJ, NY, PA &amp; CT</span></div>
</div>
</footer>
</body>
</html>
'''
    dest = os.path.join(OUT, url.lstrip("/"), "index.html")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        f.write(re.sub(r"\n{2,}", "\n", page))
    if index:
        PAGES.append((url, html.unescape(title)))


def inner(url, title, content, crumbs, sub=(), kicker="", wide=False, **kw):
    """Standard inner page: dark title band, optional section tabs, migrated content."""
    trail = "".join(f'<a href="{u}">{n}</a><span aria-hidden="true">/</span>' for n, u in [("Home", "/"), *crumbs[:-1]])
    tabs = ""
    if sub:
        tabs = '<nav class="subnav" aria-label="Section"><div class="wrap">' + "".join(
            f'<a href="{u}"{" aria-current=page" if u == url else ""}>{n}</a>' for u, n in sub) + "</div></nav>"
    main = f'''<section class="page-hero"><div class="wrap">
<nav class="crumbs" aria-label="Breadcrumb">{trail}<span>{crumbs[-1][0]}</span></nav>
{f'<p class="kicker">{kicker}</p>' if kicker else ''}<h1{' class="long"' if len(html.unescape(title)) > 44 else ''}>{title}</h1></div>
<div class="sun" aria-hidden="true"><i class="rays"></i><i class="core"></i></div></section>
{tabs}
<section class="wrap content"><div class="prose{' wide' if wide else ''}">{content}</div></section>'''
    kw.setdefault("og", first_image(content))
    write(url, title, kw.pop("desc", None) or describe(content, html.unescape(title)), main, crumbs, **kw)


# ---------------------------------------------------------------- content pages
def testimonials(c):
    out = []
    for chunk in re.split(r"<hr\s*/?>", c):
        if not text(chunk):
            continue
        chunk = re.sub(r"(?:<br>\s*)?<small><strong><em>(.*?)</em></strong></small>", r"<cite>\1</cite>", chunk, flags=re.S)
        out.append(f'<blockquote class="quote">{chunk}</blockquote>')
    return "".join(out)


def content_pages():
    files = [f for f in glob.glob("**/index.html", root_dir=MIR, recursive=True)] + \
            ["about/servicearea.asp", "about/services.asp", "about/newaddress.asp"] + \
            glob.glob("support/article.asp@*", root_dir=MIR)
    raw = {}
    for f in files:
        f = f.replace("\\", "/")
        top = f.split("/")[0]
        if top in ("index.html", "components", "contact", "dictionary", "sitemap"):
            continue
        if f.startswith("support/article"):
            old = "/support/article.asp?article=" + re.search(r"article=(\d+)", f).group(1)
        else:
            old = "/" + (f[:-10] if f.endswith("index.html") else f)
        t = read(f)
        title, c = split_h1(body(t))
        raw[old] = (t, title, c)
    for old, (t, title, c) in raw.items():        # article slugs must exist before links are rewritten
        if "article.asp" in old:
            ARTICLES[old.rsplit("=", 1)[1]] = slug(title)
    titles = {remap(old, "/"): title for old, (t, title, c) in raw.items()}
    for old, (t, title, c) in sorted(raw.items()):
        url = remap(old, "/")
        page = old.split("?")[0]
        if url.endswith("/testimonials/"):
            c = testimonials(c)
        c = re.sub(r"<p><small><em>(Last updated[^<]*)</em></small></p>", r'<p class="updated">\1</p>', clean(c, page))
        if url == "/about/service-area/":
            c = c.replace(' loading="lazy"', "")
        parts = url.strip("/").split("/")
        crumbs = []
        for i in range(1, len(parts) + 1):
            u = "/" + "/".join(parts[:i]) + "/"
            if u in titles:
                crumbs.append((SECTIONS.get(parts[0], titles[u]) if i == 1 else titles[u], u))
        crumbs[-1] = (title, url)
        kicker = SECTIONS.get(parts[0], "") if len(parts) > 1 else ""
        wide = 'class="gallery"' in c or 'class="tiles"' in c
        old_title = re.sub(r"\s*\|?\s*Solar Living, Inc\.?\s*\|?\s*", "", text(re.search(r"<title>(.*?)</title>", t, flags=re.S).group(1)))
        inner(url, title, c, crumbs, subnav_of(t, page), kicker, wide, seo_title=f"{old_title or title} | Solar Living, Inc.")
        if old != url:
            REDIRECTS[old] = url


def dictionary():
    cats = {}
    for key in ("dhw", "pool", "pv"):
        for term in re.findall(r'font-weight: bold;">(.*?)</span>', body(read(f"dictionary/default.asp@dict={key}.html"))):
            cats.setdefault(term, []).append(key)
    names = {"dhw": "Solar Hot Water", "pool": "Solar Pool Heat", "pv": "Solar Electric"}
    entries, defined = [], []
    for term, definition in re.findall(r'font-weight: bold;">(.*?)</span>(?:&nbsp;)*(.*?)<br><small>', body(read("dictionary/index.html")), flags=re.S):
        tags = "".join(f'<span class="tag {k}">{names[k]}</span>' for k in cats.get(term, []))
        entries.append(f'<div class="term" id="{slug(term)}" data-cats="{" ".join(cats.get(term, []))}"><dt>{term}</dt><dd>{definition.strip()}<br>{tags}</dd></div>')
        defined.append({"@type": "DefinedTerm", "name": text(term), "description": text(definition)})
    content = f'''<p>Plain-English definitions of {len(entries)} solar energy terms. Search, or filter by the kind of system you are researching.</p>
<div class="tools"><input class="search" id="dict-q" type="search" placeholder="Search terms…" aria-label="Search the solar dictionary">
<button class="filter" data-cat="" aria-pressed="true">All terms</button><button class="filter" data-cat="dhw">Solar Hot Water</button><button class="filter" data-cat="pool">Solar Pool Heating</button><button class="filter" data-cat="pv">Solar Electric</button></div>
<p class="results-note" aria-live="polite"></p>
<dl class="terms">{"".join(entries)}</dl>'''
    inner("/dictionary/", "Solar Dictionary", content, [("Solar Dictionary", "/dictionary/")],
          desc=f"Solar dictionary: {len(entries)} solar hot water, solar pool heating and photovoltaic terms explained in plain English by Solar Living, Inc.",
          jsonld=[{"@type": "DefinedTermSet", "name": "Solar Dictionary", "hasDefinedTerm": defined}])
    for key in ("dhw", "pool", "pv"):
        REDIRECTS[f"/dictionary/default.asp?dict={key}"] = f"/dictionary/#{key}"


def contact():
    intro = text(re.search(r"<p>(.*?)<form", body(read("contact/index.html")), flags=re.S).group(1))
    states = "".join(f"<option>{s}</option>" for s in "NJ NY PA CT AK AL AR AZ CA CO DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT NC ND NE NH NM NV OH OK OR RI SC SD TN TX UT VA VT WA WI WV WY".split())
    interests = [("Domestic Hot Water", "Domestic Hot Water", "hotwater"), ("Pool Heating", "Pool Heating", "pool"),
                 ("Electric", "Electric (Photovoltaic)", "pv"), ("Parts", "Parts / Do It Yourself", "parts"),
                 ("Service", "Service", "service"), ("Financing", "Financing", "finance"), ("Referrals", "Referrals Program", "referral")]
    content = f'''<div class="contact">
<form class="form" method="post" action="{FORM_ACTION}" name="CONTACT"{FORM_DEMO}>
<p class="full" style="margin:0">{intro}</p>
<input class="hide" name="_recipients" type="text" value="{EMAIL}" tabindex="-1" aria-hidden="true">
<input class="hide" name="_subject" type="text" value="Solar Living Website: Contact Information" tabindex="-1" aria-hidden="true">
<input class="hide" name="_continueUrl" type="text" value="/" tabindex="-1" aria-hidden="true">
<input class="hide" name="_requiredfields" type="text" value="First Name, Last Name, CONTACT" tabindex="-1" aria-hidden="true">
<textarea class="hide" name="_extrainfo" tabindex="-1" aria-hidden="true"></textarea>
<label>First name<input type="text" name="First Name" autocomplete="given-name" required></label>
<label>Last name<input type="text" name="Last Name" autocomplete="family-name" required></label>
<label class="full">Street address<input type="text" name="Address 1" autocomplete="address-line1"></label>
<label class="full">Address line 2<input type="text" name="Address 2" autocomplete="address-line2"></label>
<label class="c3">City<input type="text" name="City" autocomplete="address-level2"></label>
<label class="c1">State<select name="State" autocomplete="address-level1"><option value="">–</option>{states}</select></label>
<label class="c2">ZIP<input type="text" name="ZIP" inputmode="numeric" autocomplete="postal-code"></label>
<label>Phone number<input type="tel" name="Telephone" autocomplete="tel"></label>
<label>Email address<input type="email" name="Email" autocomplete="email"></label>
<fieldset><legend>Select the products/services that you are interested in</legend><div class="checks">
{"".join(f'<label><input type="checkbox" name="{n}" value="YES" data-interest="{k}">{l}</label>' for n, l, k in interests)}</div></fieldset>
<fieldset><legend>How would you like to be contacted?</legend><div class="checks">
<label><input type="radio" name="CONTACT" value="Call Me" required>Please call me</label>
<label><input type="radio" name="CONTACT" value="EMail Me">Please email me</label>
<label><input type="radio" name="CONTACT" value="Mail Me">Please mail me information</label></div></fieldset>
<label class="full">Questions / comments<textarea name="Comments" rows="5"></textarea></label>
<div class="full"><button class="btn btn-sun" type="submit" name="_B1" value="Submit Information">Submit information {ARROW}</button></div>
</form>
<aside class="info-card"><h2>Solar Living, Inc.</h2><dl>
<div><dt>Call</dt><dd><a href="tel:{TEL}">{PHONE}</a></dd></div>
<div><dt>Email</dt><dd><a href="mailto:{EMAIL}">{EMAIL}</a></dd></div>
<div><dt>Mail</dt><dd>P.O. Box 1174<br>Fair Lawn, NJ 07410</dd></div>
<div><dt>Service area</dt><dd>New Jersey, New York, Pennsylvania &amp; Connecticut<br><a href="/about/service-area/">View the coverage map</a></dd></div>
</dl></aside></div>'''
    inner("/contact/", "Contact Us", content, [("Contact Us", "/contact/")], wide=True, og=DEFAULT_OG,
          desc=f"Contact Solar Living, Inc. at {PHONE} for solar pool heating, solar hot water and solar electric installation, service or parts in NJ, NY, PA and CT.",
          jsonld=[{"@type": "ContactPage", "url": BASE + "/contact/", "about": {"@id": BASE + "/#business"}}])
    REDIRECTS["/contact/default.asp"] = "/contact/"


# ---------------------------------------------------------------- component catalog
ORDER = f'''<aside class="order"><h2>Please call to place your order: <a href="tel:{TEL}">{PHONE}</a></h2>
<p>To protect your information and ensure you get the components you require, please contact us at {PHONE} to place your order.
Internet special pricing is valid for all phone orders for components. Prices do not include shipping, delivery, or labor.
All normally stocked items ship from our NJ warehouse.</p>
<p class="cc"><img alt="Solar Living accepts Visa" src="/images/cc-visa50x32.gif" width="50" height="32" loading="lazy"><img alt="Solar Living accepts MasterCard" src="/images/cc-master50x32.gif" width="50" height="32" loading="lazy"><img alt="Solar Living accepts Discover" src="/images/cc-discover50x32.gif" width="50" height="32" loading="lazy"></p></aside>'''

def money(m):
    return f"${m.group(1)}" if m and float(m.group(1).replace(",", "")) > 0 else ""


def catalog():
    idx = body(read("components/index.html"))
    cats = re.findall(r"srchsub=(\w+)&amp;filter=[^\"]+\"><img alt='' class='noborder icon70' src=\"([^\"]+)\"><br>\s*(.*?)</a>", idx, flags=re.S)
    cats = [(code, real(icon), name) for code, icon, name in cats]
    for code, icon, name in cats:
        CATS[code] = slug(name)
    crumb0 = ("Components", "/components/")
    search, n_products = [], 0

    for code, icon, catname in cats:
        catname = catname.strip()
        curl = f"/components/c/{CATS[code]}/"
        rows, seen = [], set()
        for blk in re.split(r'<td class="listparticon"', read(f"components/_full_{code}.html"))[1:]:
            m = re.search(r"productdetail\.asp\?cat=([\w-]+)&(?:amp;)?part=([^'\"&> ]+)", blk)
            p = re.search(r"<p><strong><small>(.*?)</small></strong>(.*?)</p>", blk, flags=re.S)
            name = re.search(r'<a class="dbresults" href="productdetail[^"]*">(.*?)</a>', blk, flags=re.S)
            if not (m and p and name) or m.groups() in seen:
                continue
            seen.add(m.groups())
            sku, rest = p.group(1), p.group(2)
            mfr = re.search(r"<small><em>By (.*?)</em></small>", rest)
            special = "Special Order Item" in rest
            desc = text(re.split(r"<small>|<span", rest)[0])
            price = money(re.search(r"\$\s*([\d,]+\.\d\d)", blk))
            unit = re.search(r"\$\s*[\d,]+\.\d\d\s*/\s*([^<\r\n]+)", blk)
            unit = unit.group(1).strip() if unit else "Each"
            ico = re.search(r"<img[^>]*src='([^']+)'", blk)
            ico = real(ico.group(1)) if ico else icon
            name = text(name.group(1))
            purl = f"/components/p/{slug(m.group(1) + '-' + m.group(2))}/"
            badge = '<span class="badge">Special order</span>' if special else ""
            ptxt = f'{price}<small>per {unit.lower()}</small>' if price else "<small>Call for price</small>"
            rows.append(f'<a class="prod" href="{purl}"><img src="{esc(ico)}" alt="" width="70" height="70" loading="lazy">'
                        f'<div><span class="sku">{sku}</span>{badge}<h3>{esc(name)}</h3><p>{esc(desc)}</p></div><div class="price">{ptxt}</div></a>')
            search.append({"n": name, "s": sku, "u": purl, "i": ico, "c": catname, "p": price,
                           "t": f"{name} {sku} {catname} {mfr.group(1) if mfr else ''}".lower()})
            product(m.group(1), m.group(2), purl, name, sku, desc, price, unit, ico, mfr.group(1) if mfr else "",
                    special, catname, curl)
            n_products += 1
        inner(curl, catname, f'<p class="results-note">{len(rows)} part{"s" * (len(rows) != 1)} in this category</p><div class="plist">{"".join(rows)}</div>{ORDER}',
              [crumb0, (catname, curl)], kicker="Component Catalog", wide=True, og=None,
              desc=f"{text(catname)}: {len(rows)} parts with prices and spec sheets from the Solar Living solar component catalog. Call {PHONE} to order.")
        REDIRECTS[f"/components/cataloglist.asp?srchsub={code}"] = curl

    # packages
    plist = body(read("components/packagelist.asp"))
    pk_rows = []
    for blk in re.split(r'<td class="listparticon"', plist)[1:]:
        pid = up.unquote(re.search(r"pkgid=([^\"]+)", blk).group(1))
        name = text(re.search(r'<td class="listpartname">(.*?)</td>', blk, flags=re.S).group(1))
        p = re.search(r"<p><strong><small>(.*?)</small></strong>(.*?)</p>", blk, flags=re.S)
        price = money(re.search(r"\$\s*([\d,]+\.\d\d)", blk))
        ico = re.search(r'<img[^>]*src="([^"]+)"', blk).group(1)
        purl = f"/components/packages/{slug(pid)}/"
        pk_rows.append(f'<a class="prod" href="{purl}"><img src="{esc(ico)}" alt="" width="70" height="70" loading="lazy"><div><span class="sku">{p.group(1)}</span>'
                       f'<h3>{esc(name)}</h3><p>{esc(text(p.group(2)))}</p></div><div class="price">{price}<small>package MSRP</small></div></a>')
        f = "components/packagedetail.asp@pkgid=" + re.sub(r"[^\w=.-]", "_", up.quote(pid, safe="")) + ".html"
        if not os.path.exists(os.path.join(MIR, f)):
            f = glob.glob("components/packagedetail.asp@pkgid=" + pid.replace("-", "*") + ".html", root_dir=MIR)[0]
        title, c = split_h1(body(read(f)))
        inner(purl, title, clean(c, "/components/packagedetail.asp") + ORDER, [crumb0, ("System Packages", "/components/packages/"), (title, purl)],
              kicker="System Package", og=None)
        REDIRECTS[f"/components/packagedetail.asp?pkgid={pid}"] = purl
    inner("/components/packages/", "System Packages", f'<div class="plist">{"".join(pk_rows)}</div>{ORDER}',
          [crumb0, ("System Packages", "/components/packages/")], kicker="Component Catalog", wide=True, og=None,
          desc="Complete solar domestic hot water and solar pool heating system packages – parts lists and MSRP pricing from Solar Living, Inc.")
    REDIRECTS["/components/packagelist.asp"] = "/components/packages/"

    # catalog home
    tiles = '<a class="cat" href="/components/packages/"><img src="/components/ssep_images/ui-icons/icon-package.jpg" alt="" width="70" height="70">System Packages</a>' + "".join(
        f'<a class="cat" href="/components/c/{CATS[code]}/"><img src="{esc(icon)}" alt="" width="70" height="70" loading="lazy">{name.strip()}</a>' for code, icon, name in cats)
    content = f'''<p>Parts and kits for do-it-yourself installations and repairs: {n_products} solar components across {len(cats)} categories, with prices, spec sheets and manuals.</p>
<div class="tools"><input class="search" id="cat-q" type="search" placeholder="Search parts by name, catalog number or manufacturer…" aria-label="Search the component catalog"></div>
<p class="results-note" aria-live="polite"></p><div class="plist" id="cat-results"></div>
<div class="cats" id="cat-browse">{tiles}</div>{ORDER}'''
    inner("/components/", "Solar Energy Component Catalog", content, [crumb0], wide=True, og=None,
          desc=f"Solar component catalog: {n_products} solar panels, pool collectors, pump stations, tanks, controls and plumbing parts with prices. Order from Solar Living at {PHONE}.")
    with open(os.path.join(OUT, "components", "search.json"), "w", encoding="utf-8") as f:
        json.dump(search, f, ensure_ascii=False, separators=(",", ":"))
    return n_products


def product(cat, part, url, name, sku, desc, price, unit, icon, mfr, special, catname, caturl):
    f = "components/productdetail.asp@" + re.sub(r"[^\w=.-]", "_", f"cat={cat}&part={part}") + ".html"
    used, docs, more = "", [], []
    if os.path.exists(os.path.join(MIR, f)):
        t = body(read(f))
        d = re.search(r'<td class="detaildetails"><p>(.*?)</p>', t, flags=re.S)
        desc = text(d.group(1)) if d and text(d.group(1)) else desc
        u = re.search(r'Used In:</td>\s*<td class="field">(.*?)</td>', t, flags=re.S)
        used = text(u.group(1)) if u else ""
        docs = re.findall(r"<td class=\"detailother\">.*?href='([^']+)'[^>]*>(.*?)</a>\s*<small><em>\((.*?)\)</em></small>", t, flags=re.S)
        more = re.findall(r'<td class="partsimages"[^>]*>\s*<a[^>]*href="([^"]+)"><img[^>]*alt="([^"]*)"></a>', t, flags=re.S)
    rows = [("Catalog number", f'<span class="sku">{sku}</span>'), ("Manufacturer", esc(mfr)), ("Used in", esc(used)),
            ("Category", f'<a href="{caturl}">{catname}</a>'), ("Availability", "Special order item" if special else "")]
    table = "".join(f'<tr><td class="label">{k}</td><td>{v}</td></tr>' for k, v in rows if v)
    ptxt = f'{price}<small>per {unit.lower()}</small>' if price else "<small>Call for price</small>"
    content = f'''<div class="pdp"><div class="shotbox"><img src="{esc(more[0][0] if more else icon)}" alt="{esc(name)}"></div><div>
<p>{esc(desc)}</p><div class="price">{ptxt}</div>
<p><a class="btn btn-sun" href="tel:{TEL}">Call to order: {PHONE}</a> <a class="btn btn-line" href="/contact/?interest=parts">Ask about this part {ARROW}</a></p>
<div class="table-wrap"><table>{table}</table></div>'''
    if docs:
        content += "<h2>Additional information</h2><ul class=\"docs\">" + "".join(
            f'<li><a href="{esc(remap(h, "/components/"))}" target="_blank" rel="noopener">{PDF}<span>{text(n)}</span><small>{s}</small></a></li>' for h, n, s in docs) + "</ul>"
    if more:
        content += "<h2>More images</h2><div class=\"gallery\">" + "".join(figure(f"m{i}", h, a, "") for i, (h, a) in enumerate(more, 1)) + "</div>"
    content += "</div></div>" + ORDER
    ld = {"@type": "Product", "name": name, "sku": sku, "description": desc, "category": text(catname),
          "image": BASE + up.quote(icon), "url": BASE + url}
    if mfr:
        ld["brand"] = {"@type": "Brand", "name": html.unescape(mfr)}
    if price:
        ld["offers"] = {"@type": "Offer", "price": price[1:].replace(",", ""), "priceCurrency": "USD", "url": BASE + url,
                        "availability": "https://schema.org/" + ("BackOrder" if special else "InStock"),
                        "seller": {"@id": BASE + "/#business"}}
    inner(url, esc(name), content, [("Components", "/components/"), (catname, caturl), (esc(name), url)], kicker=catname, wide=True,
          og=icon, jsonld=[ld], seo_title=f"{name} ({sku}) | Solar Living, Inc.",
          desc=describe(f"<p>{esc(name)} ({sku}): {esc(desc)} Order from Solar Living, Inc. at {PHONE}.</p>", name))
    REDIRECTS[f"/components/productdetail.asp?cat={cat}&part={part}"] = url


# ---------------------------------------------------------------- home
def home():
    quotes = []
    for chunk in re.split(r"<hr\s*/?>", split_h1(body(read("pools/testimonials/index.html")))[1]):
        m = re.search(r"<p>(.*?)<br>\s*<small><strong><em>(.*?)</em></strong></small>", chunk, flags=re.S)
        if m and "<p>" not in m.group(1) and 60 < len(text(m.group(1))) < 330 and "<a" not in m.group(1):
            quotes.append(f'<blockquote class="quote"><p>“{text(m.group(1))}”</p><cite>{text(m.group(2))}</cite></blockquote>')
    quotes = quotes[:8]
    svc = [("/pools/", "Solar Pool Heating", "/images/photogallery/lebanon-pool.jpg",
            "A properly sized system can keep your pool 15 degrees warmer than normal and allow comfortable swimming from mid-May until mid-September."),
           ("/hotwater/", "Solar Hot Water", "/images/photogallery/hartman.jpg",
            "Reduce the energy required for domestic hot water by 50% to 70% and pay back your investment in five to ten years."),
           ("/photovoltaics/", "Solar Electric (PV)", "/images/photogallery/pennington-pv.jpg",
            "A solar electric system on your home or business saves you money every month on your electric bill and produces clean energy."),
           ("/hybrid/", "Hybrid Systems", "/images/photogallery/fairlawnhybrid.jpg",
            "Utilize multiple solar technologies to maximize your savings and further reduce your dependency on local utilities.")]
    cards = "".join(f'<a class="card" href="{u}"><div class="ph"><img src="{i}" alt="{n} installation by Solar Living" width="730" height="480" loading="lazy" decoding="async"></div>'
                    f'<div class="tx"><h3>{n}</h3><p>{d}</p><span class="more">Learn more {ARROW}</span></div></a>' for u, n, i, d in svc)
    ic = lambda d: f'<span class="ic"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{d}</svg></span>'
    main = f'''<section class="hero">
<div class="sun" aria-hidden="true"><i class="rays"></i><i class="core"></i></div>
<div class="wrap">
<div class="hero-load">
<p class="kicker">Solar Living, Inc. · Since 1977</p>
<h1>Capture the <em>sun.</em></h1>
<p class="lede">Providing unmatched quality and excellence in Solar Hot Water, Solar Pool Heating, and Photovoltaics for {YEARS} years.</p>
<div class="hero-actions"><a class="btn btn-sun" href="/contact/">Schedule a free site visit {ARROW}</a><a class="btn btn-ghost" href="tel:{TEL}">Call {PHONE}</a></div>
<ul class="hero-trust"><li>New Jersey</li><li>New York</li><li>Pennsylvania</li><li>Connecticut</li></ul>
</div>
<div class="collage" aria-hidden="true">
<figure><img src="/images/photogallery/chester-pergola-above.jpg" alt="" width="730" height="480" fetchpriority="high"><figcaption>Pool heating · Chester, NJ</figcaption></figure>
<figure><img src="/images/photogallery/pennington-pv.jpg" alt="" width="717" height="480"><figcaption>Solar electric · Pennington, NJ</figcaption></figure>
<figure><img src="/images/photogallery/hartman.jpg" alt="" width="721" height="480"><figcaption>Hot water · Allentown, PA</figcaption></figure>
</div>
</div>
</section>

<div class="wrap"><div class="stats">
<div class="stat"><b data-count="{YEARS}">{YEARS}</b><span>years in business, continuously since 1977</span></div>
<div class="stat"><b data-count="1500" data-suffix="+">1,500+</b><span>new hot water and pool heating systems installed</span></div>
<div class="stat"><b data-count="1000" data-suffix="+">1,000+</b><span>additional systems we maintain</span></div>
<div class="stat"><b data-count="4">4</b><span>states served: NJ, NY, PA &amp; CT</span></div>
</div></div>

<section class="section"><div class="wrap">
<div class="section-head" data-reveal><p class="kicker">What we install</p><h2>Solar energy solutions for your home or business</h2>
<p>New installations, plus service and repair of all brands of solar domestic hot water, solar pool, and photovoltaic systems.</p></div>
<div class="cards">{cards}</div>
</div></section>

<section class="section alt"><div class="wrap split">
<div><div data-reveal><p class="kicker" style="color:#c25a00">Why Solar Living</p><h2>It’s your house. Neatness counts.</h2>
<p style="color:var(--muted)">Decades of experience and an attitude of treating your house as if it were our own allow us to give you a clean and attractive installation at no additional cost.</p></div>
<ul class="points">
<li>{ic('<path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/><circle cx="12" cy="12" r="4"/>')}<div><h3>Quality products, manufactured in the U.S.A.</h3><p>Domestically produced solar equipment from leading manufacturers such as Aquatherm Industries, SunEarth, Sharp, Rheem, Steca, and Goldline Controls.</p></div></li>
<li>{ic('<path d="M12 3 4 6v6c0 5 3.4 8 8 9 4.6-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>')}<div><h3>We stand behind every product</h3><p>Comprehensive warranties for all our customers, on both parts and labor. Every system is engineered from the start to provide years of trouble-free operation.</p></div></li>
<li>{ic('<path d="M3 21h18M5 21V8l7-5 7 5v13M9 21v-6h6v6"/>')}<div><h3>The largest solar pool heating dealer in the quad state area</h3><p>With over 1500 solar pool heating systems installed across NY, NJ, PA &amp; CT.</p></div></li>
</ul>
<p style="margin-top:2rem" data-reveal><a class="btn btn-line" href="/about/quality/">See our installation quality {ARROW}</a></p></div>
<div class="versus" data-reveal>
<figure><img src="/about/quality/overhang-theirs.jpg" alt="A competitor's solar pool panel installation hanging over the roof edge" loading="lazy" width="350" height="263"><figcaption>Competitor’s solution</figcaption></figure>
<figure><img src="/about/quality/overhang-ours.jpg" alt="Solar Living's neat solar pool panel installation" loading="lazy" width="350" height="263"><figcaption>Our solution</figcaption></figure>
</div>
</div></section>

<section class="section"><div class="wrap">
<div class="section-head" data-reveal><p class="kicker">Helpful right now</p><h2>Incentives, financing &amp; support</h2></div>
<div class="cards">
<a class="card" href="/incentives/"><div class="tx"><h3>Solar incentives</h3><p>Current rebates and the federal tax credit you can receive when your system is professionally installed.</p><span class="more">See incentives {ARROW}</span></div></a>
<a class="card" href="/financing/"><div class="tx"><h3>Financing</h3><p>A variety of financing options for solar pool heating, solar hot water, and solar electric.</p><span class="more">Ask us about financing {ARROW}</span></div></a>
<a class="card" href="/support/{ARTICLES['100']}/"><div class="tx"><h3>IRS tax forms</h3><p>IRS Form 5695, the Residential Energy tax credit form, and how to file it with your return.</p><span class="more">Get the form {ARROW}</span></div></a>
<a class="card" href="/support/{ARTICLES['102']}/"><div class="tx"><h3>3-way valve help</h3><p>Goldline diverter valve not functioning as expected? Check one small switch first.</p><span class="more">Fix it {ARROW}</span></div></a>
</div>
</div></section>

<section class="section dark"><div class="wrap">
<div class="section-head" data-reveal><p class="kicker">Testimonials</p><h2>Don’t take our word for it</h2><p>Read what our customers have to say.</p></div></div>
<div class="quotes"><div class="track">{"".join(quotes)}{"".join(quotes).replace('<blockquote class="quote"', '<blockquote class="quote" aria-hidden="true"')}</div></div>
<div class="wrap" style="margin-top:2.2rem" data-reveal><a class="btn btn-ghost" href="/pools/testimonials/">More testimonials {ARROW}</a></div>
</section>

<section class="section"><div class="wrap area">
<a href="/about/service-area/" data-reveal><img src="/about/Solar-Living-Service-Jan2011-Thumb.jpg" alt="Solar Living coverage map and display of installed jobs" loading="lazy" width="{(imgsize(os.path.join(MIR, 'about/Solar-Living-Service-Jan2011-Thumb.jpg')) or (300, 300))[0]}" height="{(imgsize(os.path.join(MIR, 'about/Solar-Living-Service-Jan2011-Thumb.jpg')) or (300, 300))[1]}"></a>
<div data-reveal><p class="kicker" style="color:#c25a00">Service area</p><h2>Serving New Jersey, New York, Pennsylvania &amp; Connecticut</h2>
<p style="color:var(--muted)">Solar Living&trade; has been providing service, design, and installation of solar thermal pool heating and domestic hot water systems continuously since 1977.</p>
<ul class="chips"><li>New installations</li><li>Service &amp; repair of all brands</li><li>Parts &amp; DIY kits</li><li>Home-sale inspections</li><li>Emergency backup power</li><li>Energy audits</li><li>Energy consultations</li></ul>
<p style="margin-top:1.6rem"><a class="btn btn-line" href="/about/services/">All services {ARROW}</a></p></div>
</div></section>

<section class="section alt"><div class="wrap">
<div class="section-head" data-reveal style="margin-inline:auto;text-align:center"><h2>Angi Super Service Award winner</h2><p>Recognized in 2014, 2015, 2017, 2018 and 2019.</p></div>
<div class="awards">{"".join(f'<a href="{ANGI}" target="_blank" rel="noopener"><img src="/images/angieslist-ssa{y}.{e}" alt="Solar Living awarded the Angie’s List Super Service Award for {y}" loading="lazy"></a>' for y, e in ((2019, "svg"), (2018, "svg"), (2017, "svg"), (2015, "png"), (2014, "png")))}</div>
</div></section>
<div style="height:clamp(3rem,6vw,5rem)"></div>'''
    write("/", "Solar Living, Inc.", f"Solar Living, Inc. – quality installer of solar hot water, solar pool heating and solar electric (PV) systems in New Jersey, New York, Pennsylvania and Connecticut for {YEARS} years.",
          main, seo_title="Solar Living, Inc. | Solar Pool Heating, Solar Hot Water & PV Installer – NJ, NY, PA, CT",
          jsonld=[{"@type": "WebSite", "@id": BASE + "/#website", "url": BASE + "/", "name": "Solar Living, Inc.", "publisher": {"@id": BASE + "/#business"}}])


# ---------------------------------------------------------------- site map, robots, 404, redirects
def extras():
    groups = {}
    for url, title in PAGES:
        if not url.startswith(("/components/p/", "/components/c/", "/components/packages/")) or url == "/components/packages/":
            groups.setdefault(url.strip("/").split("/")[0], []).append((url, title))
    blocks = ""
    for top, items in groups.items():
        items.sort()
        blocks += f'<h2>{SECTIONS.get(top, items[0][1]) if top else "Home"}</h2><ul>' + "".join(f'<li><a href="{u}">{esc(t)}</a></li>' for u, t in items) + "</ul>"
    inner("/sitemap/", "Site Map", blocks, [("Site Map", "/sitemap/")], og=DEFAULT_OG, desc="Every page on capturethesun.com: solar pool heating, solar hot water, solar electric, hybrid systems, components, support and company information.")
    write("/404/", "Page not found", "Page not found.", f'''<section class="page-hero" style="padding-bottom:6rem"><div class="wrap"><p class="kicker">404</p>
<h1>That page has gone behind a cloud.</h1><p class="lede" style="margin-top:1rem">Try the <a href="/sitemap/" style="color:#fff">site map</a>, or head back to the <a href="/" style="color:#fff">home page</a>.</p></div>
<div class="sun" aria-hidden="true"><i class="rays"></i><i class="core"></i></div></section>''', index=False)
    shutil.copy(os.path.join(OUT, "404", "index.html"), os.path.join(OUT, "404.html"))
    today = datetime.date.today().isoformat()
    with open(os.path.join(OUT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(
            f"<url><loc>{BASE}{u}</loc><lastmod>{today}</lastmod></url>\n" for u, _ in sorted(PAGES)) + "</urlset>\n")
    with open(os.path.join(OUT, "robots.txt"), "w") as f:
        f.write(f"User-agent: *\nAllow: /\n\nSitemap: {BASE}/sitemap.xml\n")
    with open(os.path.join(ROOT, "redirects.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("old_url,new_url\n" + "".join(f"{o},{n}\n" for o, n in sorted(REDIRECTS.items())))


def assets():
    """Photos, PDFs and icons keep their old URLs; only the HTML is replaced."""
    for dp, _, fs in os.walk(MIR):
        for fn in fs:
            if fn.lower().endswith((".html", ".asp", ".json", ".css")):
                continue
            src = os.path.join(dp, fn)
            dst = os.path.join(OUT, os.path.relpath(src, MIR))
            url = "/" + os.path.relpath(src, MIR).replace(os.sep, "/")
            CASE[url.lower()] = url
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(src, dst)
    os.makedirs(os.path.join(OUT, "assets", "fonts"), exist_ok=True)
    for f in ("site.css", "site.js", "fonts/outfit.woff2", "fonts/inter.woff2"):
        shutil.copyfile(os.path.join(SRC, f), os.path.join(OUT, "assets", f))


def check():
    """Every internal link and image in the built site must resolve to a file."""
    bad = set()
    files = {"/" + os.path.relpath(os.path.join(dp, fn), OUT).replace(os.sep, "/")      # exact case, even on Windows
             for dp, _, fs in os.walk(OUT) for fn in fs}
    for f in glob.glob("**/*.html", root_dir=OUT, recursive=True):
        t = open(os.path.join(OUT, f), encoding="utf-8").read()
        for u in set(re.findall(r'(?:href|src)="(/[^"#?]*)', t)):
            p = up.unquote(u)
            if p not in files and p.rstrip("/") + "/index.html" not in files:
                bad.add((u, f))
    for u, f in sorted(bad)[:40]:
        print("  BROKEN", u, "in", f)
    return len(bad)


def prefix():
    """Put DEMO in front of every root-absolute link, after check() has verified them."""
    for f in glob.glob("**/*", root_dir=OUT, recursive=True):
        pat = {".html": r"""((?:href|src)="|url\()/(?!/)""", ".css": r"(url\()/(?!/)", ".js": r"(fetch\(')/(?!/)",
               ".json": r'(":")/(?!/)'}.get(os.path.splitext(f)[1])
        if pat:
            path = os.path.join(OUT, f)
            t = open(path, encoding="utf-8", newline="").read()
            open(path, "w", encoding="utf-8", newline="").write(re.sub(pat, lambda m: m[1] + DEMO + "/", t))


if __name__ == "__main__":
    for d in glob.glob(os.path.join(OUT, "**", "index.html"), recursive=True):
        os.remove(d)                                  # stale pages only; assets are synced incrementally
    os.makedirs(OUT, exist_ok=True)
    for old, t in ((f, read(f)) for f in glob.glob("support/article.asp@*", root_dir=MIR)):
        ARTICLES[re.search(r"article=(\d+)", old).group(1)] = slug(split_h1(body(t))[0])
    for code, name in re.findall(r"srchsub=(\w+)&amp;filter=[^\"]+\"><img[^>]*><br>\s*(.*?)</a>", read("components/index.html"), flags=re.S):
        CATS[code] = slug(name)
    for f in glob.glob("components/_full_*.html", root_dir=MIR):
        PARTS.update(slug(c + "-" + p) for c, p in re.findall(r"productdetail\.asp\?cat=([\w-]+)&(?:amp;)?part=([^'\"&> ]+)", read(f)))
    assets()
    content_pages()
    dictionary()
    contact()
    n = catalog()
    home()
    extras()
    broken = check()
    if DEMO:
        prefix()
    print(f"{len(PAGES)} pages ({n} products), {len(REDIRECTS)} redirects mapped, {broken} broken internal links")
