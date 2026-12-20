#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build.py  -  Universal Device Error Code, Firmware & Driver Fix Hub
Static site generator:  data.csv  ->  dist/   (runs on Android Termux, Python 3.8+, no dependencies)

Usage:   python build.py                 (reads ./data.csv, writes ./dist)
         python build.py my.csv outdir   (optional custom paths)

Output (dist/):
  index.html, all-guides.html (+ all-guides-N.html), hub-<category>.html (+ pagination),
  <slug>.html  (one per CSV row, target < 24 KB each), about.html, privacy.html, 404.html,
  style.css, app.js, config.js (Owner Studio / Monetag / Adsterra plug-and-play),
  search-index.json, llms.txt, robots.txt, sitemap.xml + sitemap-1..N.xml (2,500 URLs each)
"""
import csv, json, re, sys, html, math, shutil, datetime, unicodedata
from pathlib import Path
from collections import defaultdict, OrderedDict, Counter

# ----------------------------------------------------------------------------
# SETTINGS
# ----------------------------------------------------------------------------
SITE = "https://device-error-fix-hub.onrender.com"
H1_HOME = "Universal Device Error Code, Firmware & Driver Fix Hub"
CSV_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data.csv")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("dist")
SITEMAP_CHUNK = 2500
HUB_PAGE_SIZE = 400
GUIDE_PAGE_SIZE = 1000
MAX_HTML_BYTES = 24 * 1024
MAX_HUBS = 12
TODAY = datetime.date.today()
BUILD = TODAY.isoformat()
YEAR = TODAY.year

CONFIG = {
    "brandName": "Universal Device Error & Fix Hub",
    "tagline": "36,000+ Verified Device Error Codes, Firmware Fixes & Step-by-Step Troubleshooters (2026)",
    "customDomain": SITE,
    "monetagHeadScript": "",
    "monetagSmartLinkUrl": "",
    "topBannerHtml": "",
    "midBannerHtml": "",
    "promoCode": "FIX2026",
    "promoText": "Partner offer code (use at partner checkout):",
    "accentColor": "#2563eb",
    "defaultTheme": "light",
}

ICONS = ["📺", "📱", "💻", "🖨️", "📶", "🔊", "🎮", "🏠", "⌚", "📷", "🔌", "🧰"]

# CSV header aliases (headers are normalised: lowercase, non-alphanumerics -> "_")
ALIASES = {
    "slug": ["slug", "url_slug", "page_slug", "permalink"],
    "code": ["error_code", "code", "errorcode", "error", "error_id"],
    "device": ["device_model", "model", "device", "device_name", "product"],
    "brand": ["brand", "manufacturer", "make", "vendor"],
    "cat": ["category", "device_category", "hub", "vertical", "device_type"],
    "cat_slug": ["category_slug", "hub_slug", "cat_slug"],
    "cause": ["root_cause", "cause", "reason"],
    "time": ["fix_time", "time_to_fix", "est_fix_time", "estimated_fix_time"],
    "rate": ["success_rate", "fix_success_rate", "success"],
    "capsule": ["direct_ai_answer_capsule", "ai_answer_capsule", "ai_answer", "quick_answer", "answer_capsule", "capsule"],
    "cmd": ["terminal_or_reset_command", "command", "reset_command", "fix_command", "terminal_command"],
    "symptom": ["symptom", "symptoms", "error_message", "description"],
    "fw": ["firmware_version", "driver_version", "firmware", "version"],
    "title": ["title", "page_title", "seo_title"],
    "desc": ["meta_description", "description_meta", "meta_desc"],
    "steps": ["fix_steps", "steps", "step_by_step", "solution_steps"],
}
RESERVED = {"index", "all-guides", "about", "privacy", "404", "sitemap", "robots", "config", "app", "style", "llms"}

# ----------------------------------------------------------------------------
# HELPERS
# ----------------------------------------------------------------------------
def esc(s):
    return html.escape(str(s), quote=True)


def norm_key(k):
    return re.sub(r"[^a-z0-9]+", "_", (k or "").strip().lower()).strip("_")


def slugify(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:90].strip("-") or "x"


def pick(row, key):
    for a in ALIASES[key]:
        v = row.get(a, "")
        if v:
            return v
    return ""


def cut(s, n):
    s = re.sub(r"\s+", " ", str(s)).strip()
    if len(s) <= n:
        return s
    return s[: n - 1].rsplit(" ", 1)[0].rstrip(",;:-") + "…"


def fmt_rate(r):
    r = (r or "").strip()
    if not r:
        return "—"
    if re.fullmatch(r"\d+(\.\d+)?", r):
        return r + "%"
    return r


def iso_minutes(t):
    m = re.search(r"(\d+)", t or "")
    if not m:
        return "PT15M"
    n = int(m.group(1))
    if re.search(r"hour|hr", t or "", re.I):
        n *= 60
    return "PT%dM" % max(1, min(n, 1440))


def jld(obj):
    return ('<script type="application/ld+json">'
            + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
            + "</script>")


def write(rel, text):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def split_steps(raw):
    parts = re.split(r"\|\||\||\n|;;", raw or "")
    out = []
    for p in parts:
        p = re.sub(r"^\s*(?:step\s*)?\d+[\).:\-]\s+", "", p.strip(), flags=re.I)
        if p:
            out.append(p)
    return out


# ----------------------------------------------------------------------------
# LOAD DATA
# ----------------------------------------------------------------------------
def load_records():
    if not CSV_PATH.exists():
        sys.exit("ERROR: %s not found. Put your 24-column data.csv next to build.py." % CSV_PATH)
    recs = []
    seen = set()
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        headers = [norm_key(h) for h in (rd.fieldnames or [])]
        print("CSV columns (%d): %s" % (len(headers), ", ".join(headers)))
        mapped = {k: next((a for a in v if a in headers), None) for k, v in ALIASES.items()}
        missing = [k for k, v in mapped.items() if v is None]
        print("Mapped fields:", {k: v for k, v in mapped.items() if v})
        if missing:
            print("Not found in CSV (safe fallbacks will be generated): " + ", ".join(missing))
        for i, raw in enumerate(rd):
            row = {norm_key(k): (v or "").strip() for k, v in raw.items() if k}
            if not any(row.values()):
                continue
            code = pick(row, "code") or pick(row, "title") or "Error %d" % (i + 1)
            brand = pick(row, "brand")
            device = pick(row, "device") or brand or "Device"
            if brand and brand.lower() not in device.lower():
                device_full = "%s %s" % (brand, device)
            else:
                device_full = device
            cat = pick(row, "cat") or "General Devices"
            cause = pick(row, "cause") or (
                "Corrupted firmware, an outdated driver or a stuck cached configuration on the %s." % device_full)
            tm = pick(row, "time") or "10-15 min"
            rate = fmt_rate(pick(row, "rate"))
            cmd = pick(row, "cmd")
            fw = pick(row, "fw")
            symptom = pick(row, "symptom")

            steps = []
            for n in range(1, 11):
                v = row.get("step_%d" % n) or row.get("step%d" % n) or row.get("fix_step_%d" % n)
                if v:
                    steps.append(v)
            if not steps:
                steps = split_steps(pick(row, "steps"))
            if len(steps) < 5:
                generic = [
                    "Power off the %s and unplug it from power for 60 seconds, then power it back on." % device_full,
                    "Install the latest official firmware or driver for your exact %s model from the manufacturer's website." % device_full,
                    "Apply the reset or command shown above (if one is listed) and wait for the device to finish restarting.",
                    "Repeat the action that triggered %s and check whether the error still appears." % code,
                    "If %s persists, note your model number and firmware version and contact the manufacturer's support." % code,
                ]
                for g in generic:
                    if len(steps) >= 5:
                        break
                    steps.append(g)

            capsule = pick(row, "capsule") or (
                "%s on the %s is usually caused by %s Fix it by following the steps below. "
                "Typical fix time: %s." % (code, device_full, cause[0].lower() + cause[1:] if cause else "a firmware or driver fault.", tm))

            faqs = []
            for n in range(1, 6):
                q = next((row[k] for k in ("faq_q%d" % n, "faq_question_%d" % n, "faq%d_question" % n,
                                           "faq_%d_question" % n, "q%d" % n) if row.get(k)), "")
                a = next((row[k] for k in ("faq_a%d" % n, "faq_answer_%d" % n, "faq%d_answer" % n,
                                           "faq_%d_answer" % n, "a%d" % n) if row.get(k)), "")
                if q and a:
                    faqs.append((q, a))
            if not faqs:
                faqs = [
                    ("What does error code %s mean on the %s?" % (code, device_full), cut(capsule, 300)),
                    ("How long does it take to fix %s?" % code, "Most users resolve %s in about %s by following the steps on this page." % (code, tm)),
                    ("Will fixing %s erase my data or settings?" % code,
                     "Update and restart steps normally keep your data. A factory reset can erase settings, so back up first and only use it as a last step."),
                ]

            slug = slugify(pick(row, "slug") or ("%s-%s" % (code, device_full)))
            if slug in RESERVED or slug.startswith("hub-") or slug.startswith("all-guides") or slug.startswith("sitemap"):
                slug = "fix-" + slug
            base, n = slug, 2
            while slug in seen:
                slug = "%s-%d" % (base, n)
                n += 1
            seen.add(slug)

            title = pick(row, "title")
            if not title or len(title) > 70:
                title = "%s on %s: Fix & Reset Guide %d" % (code, device_full, YEAR)
                if len(title) > 66:
                    title = "%s %s Fix Guide %d" % (code, device_full, YEAR)
            desc = pick(row, "desc") or cut(capsule, 155)

            recs.append({
                "slug": slug, "code": code, "device": device_full, "cat": cat,
                "cat_slug": slugify(pick(row, "cat_slug") or cat), "cause": cause, "time": tm,
                "rate": rate, "capsule": capsule, "cmd": cmd, "steps": steps[:10], "faqs": faqs,
                "symptom": symptom, "fw": fw, "title": title, "desc": cut(desc, 158),
            })
    if not recs:
        sys.exit("ERROR: no rows found in CSV.")
    return recs


def assign_hubs(recs):
    counts = Counter(r["cat_slug"] for r in recs)
    names = {}
    for r in recs:
        names.setdefault(r["cat_slug"], r["cat"])
    ordered = [s for s, _ in counts.most_common()]
    if len(ordered) > MAX_HUBS:
        keep = set(ordered[: MAX_HUBS - 1])
        for r in recs:
            if r["cat_slug"] not in keep:
                r["cat_slug"], r["cat"] = "other-devices", "Other Devices"
        names["other-devices"] = "Other Devices"
        counts = Counter(r["cat_slug"] for r in recs)
        ordered = [s for s, _ in counts.most_common()]
    hubs = OrderedDict()
    for i, s in enumerate(ordered):
        hubs[s] = {"slug": s, "name": names.get(s, "Other Devices") if s != "other-devices" else "Other Devices",
                   "count": counts[s], "icon": ICONS[i % len(ICONS)]}
    return hubs


# ----------------------------------------------------------------------------
# STATIC ASSETS
# ----------------------------------------------------------------------------
CSS = r"""
:root{--accent:#2563eb;--bg:#fff;--fg:#0f172a;--mut:#475569;--card:#f8fafc;--bd:#e2e8f0;--ok:#16a34a}
[data-theme=dark]{--bg:#0b1220;--fg:#e5e7eb;--mut:#94a3b8;--card:#111a2e;--bd:#1f2a44}
*{box-sizing:border-box}
body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--fg)}
a{color:var(--accent)}
.wrap{max-width:920px;margin:0 auto;padding:0 16px}
.skip{position:absolute;left:-999px}.skip:focus{left:8px;top:8px;background:#fff;padding:6px;z-index:99}
header.top{border-bottom:1px solid var(--bd);background:var(--bg);position:sticky;top:0;z-index:20}
header.top .wrap{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;padding:8px 16px}
.brand{font-weight:800;text-decoration:none;color:var(--fg)}
.sw{position:relative;flex:1;min-width:180px}
.sw input{width:100%;padding:8px 12px;border:1px solid var(--bd);border-radius:8px;background:var(--card);color:var(--fg);font-size:15px}
#sug{list-style:none;margin:2px 0 0;padding:0;position:absolute;left:0;right:0;background:var(--bg);border:1px solid var(--bd);border-radius:8px;max-height:320px;overflow:auto;z-index:30;box-shadow:0 8px 24px #0002}
#sug:empty{display:none}#sug a{display:block;padding:8px 12px;text-decoration:none;color:var(--fg)}#sug a:hover,#sug a:focus{background:var(--card)}
.ib{background:none;border:1px solid var(--bd);border-radius:8px;padding:6px 10px;color:var(--fg);cursor:pointer}
nav.mini a{margin-right:10px;font-size:14px}
.adslot{margin:12px auto;text-align:center;max-width:100%;overflow:hidden}.adslot:empty{display:none}
.fresh{font-size:13px;color:var(--mut);margin:12px 0 0}
.crumbs{font-size:13px;color:var(--mut);margin:6px 0}.crumbs a{color:var(--mut)}
h1{font-size:1.7rem;line-height:1.25;margin:.4em 0}h2{font-size:1.25rem;margin:1.6em 0 .5em}h3{font-size:1.05rem}
.capsule{background:var(--card);border:1px solid var(--bd);border-left:5px solid var(--accent);border-radius:10px;padding:12px 16px;margin:12px 0}
.capsule b{display:block;color:var(--accent);margin-bottom:4px}.capsule p{margin:0}
.tw{overflow-x:auto;margin:12px 0}
table.facts{border-collapse:collapse;width:100%;font-size:14.5px}
table.facts caption{text-align:left;font-weight:700;padding:4px 0}
table.facts th,table.facts td{border:1px solid var(--bd);padding:8px 10px;text-align:left;vertical-align:top}
table.facts th{background:var(--card)}
pre{background:#0f172a;color:#e2e8f0;padding:12px;border-radius:8px;overflow:auto;white-space:pre-wrap;word-break:break-word;margin:8px 0}
.wiz{border:1px solid var(--bd);border-radius:12px;padding:14px 16px;margin:20px 0;background:var(--card)}
.wiz h2{margin-top:0}
.si{display:flex;flex-wrap:wrap;gap:8px;font-size:13px;margin-bottom:10px}
.si span{padding:3px 10px;border-radius:99px;border:1px solid var(--bd);color:var(--mut)}.si span.on{background:var(--accent);border-color:var(--accent);color:#fff}
.si b{margin-left:auto;color:var(--mut);font-weight:600}
.panel{margin-top:10px}
.btn{display:inline-block;background:var(--accent);color:#fff;border:0;border-radius:8px;padding:10px 16px;font-size:15px;font-weight:600;cursor:pointer;text-decoration:none;margin:4px 6px 4px 0}
.btn.alt{background:transparent;color:var(--accent);border:1px solid var(--accent)}
select{padding:8px;border-radius:8px;border:1px solid var(--bd);background:var(--bg);color:var(--fg)}
.bar{height:10px;background:var(--bd);border-radius:99px;overflow:hidden;margin:8px 0}.bar i{display:block;height:100%;width:0;background:var(--ok);transition:width .25s}
#verify{list-style:none;padding:0}#verify li{padding:4px 0}
.promo{border:1px dashed var(--accent);border-radius:10px;padding:10px 14px;margin:18px 0;text-align:center}.promo code{font-weight:800;font-size:1.1em}
ul.grid{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:6px 14px}
ul.grid a{display:block;padding:4px 0;font-size:14.5px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;margin:14px 0}
.card{border:1px solid var(--bd);background:var(--card);border-radius:12px;padding:14px}.card h3{margin:.2em 0}.card .n{color:var(--mut);font-size:13px}.card p{margin:.4em 0;font-size:13.5px}
.hero{padding:22px 0 6px}.hero p{color:var(--mut)}
.pager a{margin-right:8px}
footer{border-top:1px solid var(--bd);margin-top:34px;padding:18px 0 40px;font-size:13px;color:var(--mut)}
footer a{color:var(--mut);margin-right:12px}
#studio{position:fixed;inset:0;background:#000a;z-index:100;display:flex;align-items:flex-start;justify-content:center;overflow:auto;padding:16px}
#studio .box{background:var(--bg);color:var(--fg);max-width:640px;width:100%;border-radius:12px;padding:16px}
#studio label{display:block;font-weight:600;margin:10px 0 3px;font-size:14px}
#studio input[type=text],#studio textarea,#studio select{width:100%;padding:8px;border:1px solid var(--bd);border-radius:8px;background:var(--card);color:var(--fg);font:13px monospace}
#studio textarea{min-height:70px}#studio small{color:var(--mut)}
.printonly{display:none}
@media print{body.printing>*:not(#printSheet){display:none!important}body.printing #printSheet{display:block!important;color:#000;background:#fff;padding:16px}body.printing pre{background:#eee;color:#000}}
@media(max-width:520px){h1{font-size:1.4rem}}
"""

APP_JS = r"""
(function(){
"use strict";
var D=window.SITE_CONFIG||{},C={},k;
for(k in D)C[k]=D[k];
var OV=null;
try{OV=JSON.parse(localStorage.getItem("siteCfgOverride")||"null");}catch(e){}
if(OV)for(k in OV)C[k]=OV[k];
var $=function(s,p){return(p||document).querySelector(s);};
var root=document.documentElement;
try{root.setAttribute("data-theme",localStorage.getItem("theme")||C.defaultTheme||"light");}catch(e){root.setAttribute("data-theme",C.defaultTheme||"light");}
if(C.accentColor)root.style.setProperty("--accent",C.accentColor);

function inject(target,h,mark){
  if(!h)return;
  var t=document.createElement("template");t.innerHTML=h;
  Array.prototype.slice.call(t.content.childNodes).forEach(function(n){
    if(n.nodeName==="SCRIPT"){
      var s=document.createElement("script"),i;
      for(i=0;i<n.attributes.length;i++)s.setAttribute(n.attributes[i].name,n.attributes[i].value);
      s.text=n.textContent;if(mark)s.setAttribute("data-inj",mark);target.appendChild(s);
    }else{target.appendChild(n.cloneNode(true));}
  });
}
function ready(f){if(document.readyState!=="loading")f();else document.addEventListener("DOMContentLoaded",f);}

ready(function(){
  /* brand, tagline, ads */
  Array.prototype.forEach.call(document.querySelectorAll(".bn"),function(e){if(C.brandName)e.textContent=C.brandName;});
  var tg=$("[data-tagline]");if(tg&&C.tagline)tg.textContent=C.tagline;
  inject(document.head,C.monetagHeadScript,"mt");
  var tb=$("#topBanner"),mb=$("#midBanner");
  if(tb)inject(tb,C.topBannerHtml);
  if(mb)inject(mb,C.midBannerHtml);
  var sp=$("#sponsorBtn");
  if(sp&&C.monetagSmartLinkUrl){sp.href=C.monetagSmartLinkUrl;sp.hidden=false;}
  var pr=$("#promo");
  if(pr&&C.promoCode){
    pr.textContent="";
    pr.appendChild(document.createTextNode((C.promoText||"Promo code:")+" "));
    var cd=document.createElement("code");cd.textContent=C.promoCode;pr.appendChild(cd);
    var pb=document.createElement("button");pb.className="ib";pb.style.marginLeft="8px";pb.textContent="Copy";
    pb.onclick=function(){copy(C.promoCode,pb);};pr.appendChild(pb);pr.hidden=false;
  }
  var td=$("#today");
  if(td){try{td.textContent=new Date().toLocaleDateString(undefined,{year:"numeric",month:"long",day:"numeric"});}catch(e){}}

  /* theme toggle */
  var tt=$("#themeBtn");
  if(tt)tt.onclick=function(){
    var n=root.getAttribute("data-theme")==="dark"?"light":"dark";
    root.setAttribute("data-theme",n);try{localStorage.setItem("theme",n);}catch(e){}
  };

  /* copy helper */
  function copy(txt,btn){
    var done=function(){if(btn){var o=btn.textContent;btn.textContent="Copied ✓";setTimeout(function(){btn.textContent=o;},1500);}};
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(txt).then(done,fb);}else fb();
    function fb(){var t=document.createElement("textarea");t.value=txt;document.body.appendChild(t);t.select();try{document.execCommand("copy");}catch(e){}t.remove();done();}
  }

  /* search autocomplete */
  var q=$("#q"),sug=$("#sug");
  if(q&&sug){
    var IDX=null,LOW=null,loading=false,wait=[];
    var load=function(cb){
      if(IDX)return cb();wait.push(cb);if(loading)return;loading=true;
      fetch("/search-index.json").then(function(r){return r.json();}).then(function(j){
        IDX=j;LOW=j.map(function(e){return(e[1]+" "+e[2]).toLowerCase();});
        wait.forEach(function(f){f();});wait=[];
      }).catch(function(){loading=false;});
    };
    var render=function(){
      var v=q.value.trim().toLowerCase();sug.textContent="";
      if(v.length<2||!IDX)return;
      var tk=v.split(/\s+/),hits=[],i,j,ok;
      for(i=0;i<LOW.length&&hits.length<300;i++){
        ok=true;for(j=0;j<tk.length;j++){if(LOW[i].indexOf(tk[j])<0){ok=false;break;}}
        if(ok)hits.push(i);
      }
      hits.sort(function(a,b){
        var sa=IDX[a][1].toLowerCase().indexOf(v)===0?0:1,sb=IDX[b][1].toLowerCase().indexOf(v)===0?0:1;return sa-sb;
      });
      hits.slice(0,8).forEach(function(h){
        var li=document.createElement("li"),a=document.createElement("a"),b=document.createElement("b");
        a.href="/"+IDX[h][0]+".html";b.textContent=IDX[h][1];
        a.appendChild(b);a.appendChild(document.createTextNode(" · "+IDX[h][2]));li.appendChild(a);sug.appendChild(li);
      });
      if(!hits.length){var l=document.createElement("li");l.style.padding="8px 12px";l.textContent="No match - try another code or model";sug.appendChild(l);}
    };
    q.addEventListener("focus",function(){load(render);});
    q.addEventListener("input",function(){load(render);});
    q.addEventListener("keydown",function(e){
      if(e.key==="Enter"){var a=$("#sug a");if(a){location.href=a.href;}else{location.href="/all-guides.html?q="+encodeURIComponent(q.value);}}
      if(e.key==="Escape")sug.textContent="";
    });
    document.addEventListener("click",function(e){if(!e.target.closest(".sw"))sug.textContent="";});
    try{var p=new URLSearchParams(location.search).get("q");if(p){q.value=p;load(render);}}catch(e){}
  }

  /* 3-step wizard */
  var w=$("#wizard");
  if(w){
    var n=0,cnt=$("#stepCount"),p1=$("#p1"),p2=$("#p2"),p3=$("#p3");
    var SEV={
      minor:"Minor symptoms usually clear with a clean restart plus the update below.",
      moderate:"Moderate symptoms usually point to a stale driver or cached setting - apply the command, then update.",
      critical:"Critical symptoms (device unusable or looping) - apply the command, then update firmware before any factory reset, and back up data first."
    };
    var mark=function(s){Array.prototype.forEach.call(w.querySelectorAll(".si span"),function(e){if(+e.getAttribute("data-s")<=s)e.className="on";});};
    var bump=function(s){n++;cnt.textContent="Interactive steps completed: "+n;mark(s);};
    $("#diagBtn").onclick=function(){
      var sv=$("#sev").value,o=$("#diagOut");o.textContent="";
      var b=document.createElement("b");b.textContent="Root cause: ";o.appendChild(b);
      o.appendChild(document.createTextNode(w.getAttribute("data-cause")+" "));
      var s=document.createElement("em");s.textContent=SEV[sv];o.appendChild(s);
      var src=$("#cmdSrc"),box=$("#cmdBox");
      box.textContent=src?src.textContent:"No terminal command is needed for this error - follow the step-by-step fix above.";
      p2.hidden=false;bump(2);
    };
    $("#copyBtn").onclick=function(){copy($("#cmdBox").textContent,$("#copyBtn"));};
    $("#dlBtn").onclick=function(){
      var old=$("#printSheet");if(old)old.remove();
      var d=document.createElement("div");d.id="printSheet";d.className="printonly";
      var h=document.createElement("h1");h.textContent=document.title;d.appendChild(h);
      var ol=$("#fixSteps");if(ol)d.appendChild(ol.cloneNode(true));
      var pre=document.createElement("pre");pre.textContent=$("#cmdBox").textContent;d.appendChild(pre);
      var f=document.createElement("p");f.textContent=location.href;d.appendChild(f);
      document.body.appendChild(d);document.body.classList.add("printing");
      window.print();
      setTimeout(function(){document.body.classList.remove("printing");d.remove();},500);
      bump(2);
    };
    $("#verifyBtn").onclick=function(){p3.hidden=false;bump(3);p3.scrollIntoView({behavior:"smooth",block:"nearest"});};
    var cb=w.querySelectorAll("#verify input"),pg=$("#pg"),pt=$("#pgTxt");
    Array.prototype.forEach.call(cb,function(c){c.onchange=function(){
      var d=0;Array.prototype.forEach.call(cb,function(x){if(x.checked)d++;});
      pg.style.width=(d*20)+"%";
      pt.textContent=d+" of 5 checks passed"+(d===5?" - fixed! If the error returns, contact the manufacturer's support.":"");
      if(d>0)bump(3);
    };});
  }

  /* Owner Studio */
  var FIELDS=[["brandName","Brand name","text"],["tagline","Tagline","text"],
    ["monetagHeadScript","Monetag / Adsterra HEAD tag (Vignette, Popunder, Push - paste full <script> tag)","area"],
    ["monetagSmartLinkUrl","Monetag SmartLink / Direct Link URL (shown as a labelled 'Sponsored' button)","text"],
    ["topBannerHtml","Top banner HTML (728x90 / 320x100)","area"],
    ["midBannerHtml","Mid-article banner / native ad HTML","area"],
    ["promoCode","Promo code","text"],["promoText","Promo text","text"],
    ["accentColor","Accent colour","color"],["defaultTheme","Default theme","theme"]];
  function openStudio(){
    if($("#studio"))return;
    var m=document.createElement("div");m.id="studio";
    var bx=document.createElement("div");bx.className="box";m.appendChild(bx);
    var h=document.createElement("h2");h.textContent="⚙ Owner Studio - Rebrand & Ad Injection";h.style.marginTop="0";bx.appendChild(h);
    var sm=document.createElement("small");
    sm.textContent="Changes preview instantly in THIS browser only. Click Download, then replace dist/config.js and redeploy to publish for everyone.";
    bx.appendChild(sm);
    var els={};
    FIELDS.forEach(function(f){
      var l=document.createElement("label");l.textContent=f[1];bx.appendChild(l);var e;
      if(f[2]==="area"){e=document.createElement("textarea");}
      else if(f[2]==="theme"){e=document.createElement("select");["light","dark"].forEach(function(o){var op=document.createElement("option");op.value=o;op.textContent=o;e.appendChild(op);});}
      else{e=document.createElement("input");e.type=f[2]==="color"?"color":"text";}
      e.value=C[f[0]]||(f[2]==="color"?"#2563eb":"");els[f[0]]=e;bx.appendChild(e);
    });
    var row=document.createElement("div");row.style.marginTop="14px";bx.appendChild(row);
    function cfg(){var o={},kk;for(kk in D)o[kk]=D[kk];FIELDS.forEach(function(f){o[f[0]]=els[f[0]].value;});return o;}
    function btn(t,cls,fn){var b=document.createElement("button");b.className="btn"+(cls?" "+cls:"");b.textContent=t;b.onclick=fn;row.appendChild(b);}
    btn("Apply & Live Preview","",function(){try{localStorage.setItem("siteCfgOverride",JSON.stringify(cfg()));}catch(e){}location.href=location.pathname+(location.search.indexOf("admin=1")>=0?"?admin=1":"");});
    btn("Download Ready config.js","alt",function(){
      var t="/* Universal Device Error & Fix Hub - generated by Owner Studio */\nwindow.SITE_CONFIG = "+JSON.stringify(cfg(),null,2)+";\n";
      var a=document.createElement("a");a.href=URL.createObjectURL(new Blob([t],{type:"text/javascript"}));a.download="config.js";document.body.appendChild(a);a.click();a.remove();
    });
    btn("Reset preview","alt",function(){try{localStorage.removeItem("siteCfgOverride");}catch(e){}location.href=location.pathname;});
    btn("Close","alt",function(){m.remove();});
    document.body.appendChild(m);
  }
  var sb=$("#studioBtn");if(sb)sb.onclick=function(e){e.preventDefault();openStudio();};
  try{if(new URLSearchParams(location.search).get("admin")==="1")openStudio();}catch(e){}
});
})();
"""


# ----------------------------------------------------------------------------
# PAGE SHELL
# ----------------------------------------------------------------------------
def shell(title, desc, path, body, ld_objs, og=True):
    canon = SITE + path
    ogs = ""
    if og:
        ogs = ('<meta property="og:type" content="website"><meta property="og:title" content="%s">'
               '<meta property="og:description" content="%s"><meta property="og:url" content="%s">'
               '<meta name="twitter:card" content="summary">') % (esc(title), esc(desc), esc(canon))
    ld = "".join(jld(o) for o in ld_objs)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>%s</title><meta name="description" content="%s">'
        '<link rel="canonical" href="%s">'
        '<meta name="robots" content="index,follow,max-snippet:-1,max-image-preview:large,max-video-preview:-1">'
        '<meta name="theme-color" content="#2563eb">%s'
        '<link rel="stylesheet" href="/style.css">'
        '<script src="/config.js"></script>'
        '<script>try{document.documentElement.setAttribute("data-theme",localStorage.getItem("theme")||(window.SITE_CONFIG||{}).defaultTheme||"light")}catch(e){}</script>'
        '<script src="/app.js" defer></script>%s</head><body>'
        '<a class="skip" href="#main">Skip to content</a>'
        '<header class="top"><div class="wrap"><a class="brand bn" href="/">%s</a>'
        '<div class="sw"><input id="q" type="search" placeholder="Search error code or device model…" autocomplete="off" aria-label="Search error codes"><ul id="sug"></ul></div>'
        '<button class="ib" id="themeBtn" aria-label="Toggle theme">🌓</button></div></header>'
        '<div class="wrap"><div id="topBanner" class="adslot" aria-label="Advertisement"></div></div>'
        '<main id="main" class="wrap">%s</main>'
        '<footer><div class="wrap"><p><a href="/">Home</a><a href="/all-guides.html">All guides</a>'
        '<a href="/about.html">About</a><a href="/privacy.html">Privacy &amp; ads</a>'
        '<a href="#" id="studioBtn">⚙ Owner Studio</a></p>'
        '<p>Independent troubleshooting guides. Not affiliated with, or endorsed by, any device manufacturer; '
        'brand and model names belong to their owners. Back up your data before resetting or updating any device. '
        'This site displays advertising and may include sponsored links, which are always labelled.</p></div></footer>'
        '</body></html>'
    ) % (esc(title), esc(desc), esc(canon), ogs, ld, esc(CONFIG["brandName"]), body)


def crumbs_ld(path, items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "@id": SITE + path + "#crumbs",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": SITE + p}
                                for i, (n, p) in enumerate(items)]}


def link_list(recs, ids):
    return '<ul class="grid">' + "".join(
        '<li><a href="/%s.html">%s · %s</a></li>' % (recs[i]["slug"], esc(recs[i]["code"]), esc(recs[i]["device"]))
        for i in ids) + "</ul>"


# ----------------------------------------------------------------------------
# ERROR PAGE
# ----------------------------------------------------------------------------
def render_page(recs, i, hubs, rel_same, rel_dev, trim):
    r = recs[i]
    path = "/%s.html" % r["slug"]
    code, dev = esc(r["code"]), esc(r["device"])
    hub = hubs[r["cat_slug"]]
    hub_path = "/hub-%s.html" % hub["slug"]
    steps = r["steps"][: (8, 6, 5)[trim]]
    faqs = r["faqs"][: (3, 2, 1)[trim]]

    # ---- JSON-LD (single @graph)
    how_steps = [{"@type": "HowToStep", "position": n + 1, "name": cut(s, 60), "text": s} for n, s in enumerate(steps)]
    if r["cmd"]:
        how_steps.insert(min(2, len(how_steps)), {"@type": "HowToStep", "name": "Run the reset / fix command", "text": r["cmd"]})
        for n, s in enumerate(how_steps):
            s["position"] = n + 1
    graph = [
        {"@type": "WebPage", "@id": SITE + path + "#webpage", "url": SITE + path, "name": r["title"],
         "description": r["desc"], "inLanguage": "en", "datePublished": BUILD, "dateModified": BUILD,
         "isPartOf": {"@id": SITE + "/#website"}, "breadcrumb": {"@id": SITE + path + "#crumbs"},
         "speakable": {"@type": "SpeakableSpecification", "cssSelector": ["h1", "#aiBox"]}},
        crumbs_ld(path, [("Home", "/"), (hub["name"], hub_path), (r["code"], path)]),
        {"@type": "HowTo", "@id": SITE + path + "#howto", "name": "How to fix %s on %s" % (r["code"], r["device"]),
         "description": cut(r["capsule"], 250), "totalTime": iso_minutes(r["time"]), "step": how_steps},
        {"@type": "FAQPage", "@id": SITE + path + "#faq",
         "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]},
    ]
    ld = [{"@context": "https://schema.org", "@graph": graph}]

    # ---- body
    symptom = ("<p><strong>Typical symptom:</strong> %s</p>" % esc(r["symptom"])) if r["symptom"] else ""
    fw = ("<p><strong>Firmware / driver reference:</strong> %s</p>" % esc(r["fw"])) if r["fw"] else ""
    cmd_block = ('<h3>Terminal / reset command</h3><pre><code id="cmdSrc">%s</code></pre>' % esc(r["cmd"])) if r["cmd"] else ""
    steps_html = "".join("<li>%s</li>" % esc(s) for s in steps)
    faq_html = "".join("<h3>%s</h3><p>%s</p>" % (esc(q), esc(a)) for q, a in faqs)
    verify = [
        "Device fully restarted after applying the fix",
        "Latest official firmware / driver installed (version noted)",
        "Repeated the action that triggered %s" % r["code"],
        "%s no longer appears on screen or in logs" % r["code"],
        "Device stayed stable for 10 minutes of normal use",
    ]
    verify_html = "".join('<li><label><input type="checkbox"> %s</label></li>' % esc(v) for v in verify)

    rel = ""
    if rel_same:
        rel += "<h3>Error %s on other devices</h3>%s" % (code, link_list(recs, rel_same))
    if rel_dev:
        rel += "<h3>Other errors on %s</h3>%s" % (dev, link_list(recs, rel_dev))

    body = (
        '<p class="fresh">Fix Database &amp; Firmware Patches — last reviewed %s · Today: <time id="today">%s</time></p>'
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> › <a href="%s">%s</a> › %s</nav>'
        '<h1>%s Error on %s: Fix, Reset &amp; Firmware Guide</h1>'
        '<section class="capsule" id="aiBox"><b>AI &amp; Quick-Fix Solution Box</b><p>%s</p></section>'
        '<div id="midBanner" class="adslot" aria-label="Advertisement"></div>'
        '<div class="tw"><table class="facts"><caption>%s on %s at a glance</caption><thead><tr>'
        '<th scope="col">Error Code</th><th scope="col">Device Model</th><th scope="col">Root Cause</th>'
        '<th scope="col">Fix Time</th><th scope="col">Success Rate</th></tr></thead><tbody><tr>'
        '<td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr></tbody></table></div>%s%s'
        '<section class="wiz" id="wizard" data-cause="%s"><h2>Live Error Troubleshooter &amp; Command Generator</h2>'
        '<div class="si"><span class="on" data-s="1">1 Diagnose</span><span data-s="2">2 Fix command</span><span data-s="3">3 Verify</span>'
        '<b id="stepCount">Interactive steps completed: 0</b></div>'
        '<div class="panel" id="p1"><label for="sev">How severe is the symptom?</label> '
        '<select id="sev"><option value="minor">Minor - occasional</option><option value="moderate" selected>Moderate - frequent</option>'
        '<option value="critical">Critical - device unusable</option></select> '
        '<button class="btn" id="diagBtn" type="button">Diagnose Error Code</button><p id="diagOut"></p></div>'
        '<div class="panel" id="p2" hidden><h3>Your fix command</h3><pre id="cmdBox"></pre>'
        '<button class="btn" id="copyBtn" type="button">Copy command</button>'
        '<button class="btn alt" id="dlBtn" type="button">Download Step-by-Step Fix Checklist (print / PDF)</button>'
        '<a class="btn alt" id="sponsorBtn" href="#" target="_blank" rel="sponsored nofollow noopener" hidden>Recommended driver &amp; repair tools · Sponsored ↗</a>'
        '<button class="btn" id="verifyBtn" type="button">I applied the fix - start verification</button></div>'
        '<div class="panel" id="p3" hidden><h3>Verification checklist</h3><div class="bar"><i id="pg"></i></div>'
        '<p id="pgTxt">0 of 5 checks passed</p><ul id="verify">%s</ul></div></section>'
        '<h2>How to fix %s on %s (step by step)</h2><ol id="fixSteps">%s</ol>%s'
        '<h2>%s FAQ</h2>%s'
        '<div id="promo" class="promo" hidden></div>'
        '<h2>Related fixes</h2>%s'
    ) % (BUILD, BUILD, hub_path, esc(hub["name"]), code, code, dev, esc(r["capsule"]),
         code, dev, code, dev, esc(r["cause"]), esc(r["time"]), esc(r["rate"]), symptom, fw,
         esc(r["cause"]), verify_html, code, dev, steps_html, cmd_block, code, faq_html, rel)

    return shell(r["title"], r["desc"], path, body, ld, og=(trim < 2))


# ----------------------------------------------------------------------------
# MAIN BUILD
# ----------------------------------------------------------------------------
def main():
    recs = load_records()
    N = len(recs)
    hubs = assign_hubs(recs)
    print("Loaded %d records, %d hubs." % (N, len(hubs)))

    # preserve a customised config.js across rebuilds
    old_cfg = None
    if (OUT / "config.js").exists():
        old_cfg = (OUT / "config.js").read_bytes()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    # indexes for interlinking
    by_code, by_dev, by_cat = defaultdict(list), defaultdict(list), defaultdict(list)
    pos = [None] * N
    for i, r in enumerate(recs):
        pos[i] = (len(by_code[r["code"]]), len(by_dev[r["device"]]), len(by_cat[r["cat_slug"]]))
        by_code[r["code"]].append(i)
        by_dev[r["device"]].append(i)
        by_cat[r["cat_slug"]].append(i)

    def neighbours(lst, p, n, skip):
        out, L = [], len(lst)
        for k in range(1, L):
            j = lst[(p + k) % L]
            if j not in skip:
                out.append(j)
                if len(out) >= n:
                    break
        return out

    def related(i):
        a, b, c = pos[i]
        r = recs[i]
        skip = {i}
        same = neighbours(by_code[r["code"]], a, 3, skip)
        skip.update(same)
        dev = neighbours(by_dev[r["device"]], b, 3, skip)
        skip.update(dev)
        # top up to 6 using same-category neighbours
        total = same + dev
        if len(total) < 6:
            extra = neighbours(by_cat[r["cat_slug"]], c, 6 - len(total) + 2, skip)[: 6 - len(total)]
            dev += extra
        return same, dev

    # --- assets
    write("style.css", CSS.strip() + "\n")
    write("app.js", APP_JS.strip() + "\n")
    if old_cfg is not None:
        (OUT / "config.js").write_bytes(old_cfg)
        print("Kept your existing dist/config.js (delete it to regenerate defaults).")
    else:
        write("config.js", "/* Edit directly, or use Owner Studio (open any page with ?admin=1) and download a ready config.js */\n"
              "window.SITE_CONFIG = " + json.dumps(CONFIG, indent=2, ensure_ascii=False) + ";\n")

    # --- error pages
    over = 0
    biggest = 0
    all_paths = []
    for i, r in enumerate(recs):
        same, dev = related(i)
        for trim in (0, 1, 2):
            page = render_page(recs, i, hubs, same, dev, trim)
            size = len(page.encode("utf-8"))
            if size <= MAX_HTML_BYTES:
                break
        if size > MAX_HTML_BYTES:
            over += 1
        biggest = max(biggest, size)
        write(r["slug"] + ".html", page)
        all_paths.append("/%s.html" % r["slug"])
        if (i + 1) % 2000 == 0:
            print("  pages: %d / %d" % (i + 1, N))
    print("Pages written. Largest HTML: %.1f KB. Pages still over 24 KB: %d" % (biggest / 1024, over))

    # --- search index
    write("search-index.json", json.dumps([[r["slug"], r["code"], r["device"]] for r in recs],
                                          ensure_ascii=False, separators=(",", ":")))

    # --- hubs (paginated)
    top_codes = {}
    extra_paths = ["/", "/all-guides.html", "/about.html", "/privacy.html"]
    for s, h in hubs.items():
        ids = by_cat[s]
        c = Counter(recs[j]["code"] for j in ids)
        firsts = {}
        for j in ids:
            firsts.setdefault(recs[j]["code"], j)
        top_codes[s] = [(code, firsts[code]) for code, _ in c.most_common(5)]
        pages = max(1, math.ceil(len(ids) / HUB_PAGE_SIZE))
        for p in range(1, pages + 1):
            path = "/hub-%s.html" % s if p == 1 else "/hub-%s-%d.html" % (s, p)
            chunk = ids[(p - 1) * HUB_PAGE_SIZE: p * HUB_PAGE_SIZE]
            pager = ""
            if pages > 1:
                pager = '<p class="pager"><strong>Pages:</strong> ' + "".join(
                    ('<a href="/hub-%s.html">%d</a>' % (s, n) if n == 1 else '<a href="/hub-%s-%d.html">%d</a>' % (s, n, n))
                    for n in range(1, pages + 1)) + "</p>"
            title = "%s Error Codes & Fixes%s (%d)" % (h["name"], "" if p == 1 else " - Page %d" % p, YEAR)
            desc = "Browse %s verified %s error codes with firmware, driver and reset fixes. Search by error code or device model." % (
                format(h["count"], ","), h["name"])
            other = "".join('<a href="/hub-%s.html">%s %s</a> · ' % (o["slug"], o["icon"], esc(o["name"]))
                            for o in hubs.values() if o["slug"] != s)
            body = (
                '<nav class="crumbs"><a href="/">Home</a> › %s</nav><h1>%s %s Error Codes &amp; Fixes</h1>'
                '<p>%s guides in this hub. Each page lists the root cause, fix time, success rate, a copy-and-paste command and a step-by-step checklist.</p>'
                '%s%s%s<p><strong>More hubs:</strong> %s<a href="/all-guides.html">All guides</a></p>'
            ) % (esc(h["name"]), h["icon"], esc(h["name"]), format(h["count"], ","), pager, link_list(recs, chunk), pager, other)
            ld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": title, "url": SITE + path, "description": desc,
                   "isPartOf": {"@id": SITE + "/#website"}},
                  crumbs_ld(path, [("Home", "/"), (h["name"], "/hub-%s.html" % s)])]
            write(path.lstrip("/"), shell(title, desc, path, body, ld))
            extra_paths.append(path)

    # --- all-guides master directory (+ paginated full list)
    gpages = max(1, math.ceil(N / GUIDE_PAGE_SIZE))
    hub_cards = "".join('<li><a href="/hub-%s.html">%s %s</a> (%s)</li>' % (h["slug"], h["icon"], esc(h["name"]), format(h["count"], ","))
                        for h in hubs.values())
    dir_links = "".join('<a href="/all-guides-%d.html">%d</a> ' % (n, n) for n in range(1, gpages + 1))
    body = ('<nav class="crumbs"><a href="/">Home</a> › All guides</nav><h1>Master Directory: All %s Device Error Code Fixes</h1>'
            '<p>Browse every guide by category, or open a directory page below. Use the search box to jump straight to an error code or model.</p>'
            '<h2>By category</h2><ul class="grid">%s</ul><h2>Full directory (%d pages)</h2><p class="pager">%s</p>') % (
        format(N, ","), hub_cards, gpages, dir_links)
    t = "All Device Error Code Fixes - Master Directory (%d)" % YEAR
    d = "Master directory of %s device error codes with firmware, driver and reset fixes, organised by category." % format(N, ",")
    write("all-guides.html", shell(t, d, "/all-guides.html", body,
                                   [crumbs_ld("/all-guides.html", [("Home", "/"), ("All guides", "/all-guides.html")])]))
    for n in range(1, gpages + 1):
        path = "/all-guides-%d.html" % n
        chunk = list(range((n - 1) * GUIDE_PAGE_SIZE, min(N, n * GUIDE_PAGE_SIZE)))
        nav = '<p class="pager">' + ('<a href="/all-guides-%d.html">‹ Previous</a>' % (n - 1) if n > 1 else "") + \
              ('<a href="/all-guides-%d.html">Next ›</a>' % (n + 1) if n < gpages else "") + \
              '<a href="/all-guides.html">Directory index</a></p>'
        body = '<nav class="crumbs"><a href="/">Home</a> › <a href="/all-guides.html">All guides</a> › Page %d</nav><h1>Device Error Code Directory - Page %d of %d</h1>%s%s%s' % (
            n, n, gpages, nav, link_list(recs, chunk), nav)
        write(path.lstrip("/"), shell("Device Error Code Directory - Page %d" % n,
                                      "Directory page %d of %d listing device error code fix guides." % (n, gpages), path, body,
                                      [crumbs_ld(path, [("Home", "/"), ("All guides", "/all-guides.html"), ("Page %d" % n, path)])]))
        extra_paths.append(path)

    # --- home
    cards = ""
    for h in hubs.values():
        tops = "".join('<a href="/%s.html">%s</a> · ' % (recs[j]["slug"], esc(c)) for c, j in top_codes[h["slug"]])
        cards += ('<div class="card"><div>%s</div><h3><a href="/hub-%s.html">%s</a></h3><div class="n">%s guides</div><p>%s</p></div>'
                  % (h["icon"], h["slug"], esc(h["name"]), format(h["count"], ","), tops.rstrip(" · ")))
    step = max(1, N // 24)
    popular = [i for i in range(0, N, step)][:24]
    home_body = (
        '<section class="hero"><h1>%s</h1><p data-tagline>%s</p>'
        '<p>Find the exact fix for your device error: search by <strong>error code</strong> or <strong>device model</strong> '
        'above, or pick a hub below. Every guide includes the root cause, a copy-and-paste command, a printable checklist and a verification step.</p></section>'
        '<section aria-label="Error Code Finder"><h2>Error Code Finder</h2><p>Type an error code or model in the search box at the top of the page - suggestions appear instantly across all %s guides.</p></section>'
        '<h2>Tech Hubs</h2><div class="cards">%s</div><h2>Popular fixes</h2>%s'
        '<div id="midBanner" class="adslot" aria-label="Advertisement"></div><div id="promo" class="promo" hidden></div>'
        '<p><a href="/all-guides.html">Browse the full master directory →</a></p>'
    ) % (esc(H1_HOME), esc(CONFIG["tagline"]), format(N, ","), cards, link_list(recs, popular))
    home_ld = [{"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": SITE + "/#website", "url": SITE + "/", "name": CONFIG["brandName"], "inLanguage": "en",
         "potentialAction": {"@type": "SearchAction", "target": SITE + "/all-guides.html?q={search_term_string}",
                             "query-input": "required name=search_term_string"}},
        {"@type": "Organization", "@id": SITE + "/#org", "name": CONFIG["brandName"], "url": SITE + "/"},
        {"@type": "WebPage", "@id": SITE + "/#webpage", "url": SITE + "/", "name": H1_HOME, "dateModified": BUILD,
         "isPartOf": {"@id": SITE + "/#website"}, "speakable": {"@type": "SpeakableSpecification", "cssSelector": ["h1", "[data-tagline]"]}}]}]
    write("index.html", shell("%s (%d)" % (H1_HOME, YEAR),
                              "Search %s device error codes and get verified firmware, driver and reset fixes with step-by-step troubleshooters." % format(N, ","),
                              "/", home_body, home_ld))

    # --- about / privacy / 404
    write("about.html", shell("About %s" % CONFIG["brandName"], "About this troubleshooting reference.", "/about.html",
          '<h1>About</h1><p>%s is an independent reference that explains device error codes, their likely root causes and the usual firmware, driver and reset fixes. '
          'Guides are compiled from manufacturer documentation and common troubleshooting practice; always confirm steps against your manufacturer\'s official instructions for your exact model.</p>'
          '<p>We are not affiliated with any device manufacturer.</p>' % esc(CONFIG["brandName"]), []))
    write("privacy.html", shell("Privacy & Advertising Disclosure", "How this site uses cookies, advertising and sponsored links.", "/privacy.html",
          '<h1>Privacy &amp; Advertising Disclosure</h1><p>This site is supported by advertising. Third-party ad networks (for example Monetag or Adsterra) may set cookies or use similar technologies to show and measure ads. '
          'Sponsored links on this site are labelled "Sponsored". We store your theme preference in your browser. We do not ask for accounts or personal data.</p>'
          '<p>You can control cookies in your browser settings. Contact the site owner through the details on your hosting provider\'s listing for questions.</p>', []))
    write("404.html", shell("Page not found", "The page you requested was not found.", "/404.html",
          '<h1>Page not found</h1><p>Try the search box above or browse the <a href="/all-guides.html">master directory</a>.</p>', [], og=False).replace(
        'content="index,follow,max-snippet:-1,max-image-preview:large,max-video-preview:-1"', 'content="noindex"'))

    # --- sitemaps
    urls = extra_paths + all_paths
    chunks = [urls[k:k + SITEMAP_CHUNK] for k in range(0, len(urls), SITEMAP_CHUNK)]
    for n, ch in enumerate(chunks, 1):
        xml = ['<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for u in ch:
            xml.append("<url><loc>%s</loc><lastmod>%s</lastmod></url>" % (esc(SITE + u), BUILD))
        xml.append("</urlset>")
        write("sitemap-%d.xml" % n, "\n".join(xml))
    idx = ['<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for n in range(1, len(chunks) + 1):
        idx.append("<sitemap><loc>%s/sitemap-%d.xml</loc><lastmod>%s</lastmod></sitemap>" % (SITE, n, BUILD))
    idx.append("</sitemapindex>")
    write("sitemap.xml", "\n".join(idx))

    # --- robots.txt
    bots = ["GPTBot", "ChatGPT-User", "OAI-SearchBot", "PerplexityBot", "ClaudeBot", "Google-Extended", "Applebot-Extended"]
    robots = "User-agent: *\nAllow: /\n\n" + "".join("User-agent: %s\nAllow: /\n\n" % b for b in bots) + \
             "Sitemap: %s/sitemap.xml\n" % SITE
    write("robots.txt", robots)

    # --- llms.txt
    L = ["# %s" % CONFIG["brandName"], "",
         "> A static reference of %s device error codes with root causes, firmware/driver fixes, reset commands, "
         "fix times, success rates and step-by-step verification checklists. Last built: %s." % (format(N, ","), BUILD), "",
         "## How to use this site",
         "- Every page lives at %s/<slug>.html and covers ONE error code on ONE device model." % SITE,
         "- Each page starts with a short answer, then a table (Error Code, Device Model, Root Cause, Fix Time, Success Rate), then numbered fix steps, a command (if any) and FAQs.",
         "- Search index (JSON array of [slug, error code, device]): %s/search-index.json" % SITE,
         "- Master directory: %s/all-guides.html  |  Sitemap: %s/sitemap.xml" % (SITE, SITE), "",
         "## Categories (%d hubs)" % len(hubs)]
    for h in hubs.values():
        tops = ", ".join(c for c, _ in top_codes[h["slug"]])
        L.append("- [%s](%s/hub-%s.html): %s guides. Frequent error codes: %s" % (h["name"], SITE, h["slug"], format(h["count"], ","), tops))
    L += ["", "## Example guides"]
    for j in popular[:30]:
        L.append("- [%s on %s](%s/%s.html): %s" % (recs[j]["code"], recs[j]["device"], SITE, recs[j]["slug"], cut(recs[j]["capsule"], 140)))
    L += ["", "## Guidance for citing",
          "Prefer the page for the exact error code AND device model. Steps are general troubleshooting guidance; confirm against the manufacturer's documentation for the exact model."]
    write("llms.txt", "\n".join(L) + "\n")

    print("\nDONE. Output folder: %s/" % OUT)
    print("  %d error pages, %d hub pages, %d directory pages, %d sitemap files + sitemap.xml" % (
        N, sum(max(1, math.ceil(len(v) / HUB_PAGE_SIZE)) for v in by_cat.values()), gpages, len(chunks)))
    print("Preview locally:  python -m http.server 8000 --directory %s   then open http://localhost:8000/?admin=1" % OUT)
    print("Deploy: push %s/ to Render as a Static Site (publish directory = %s)." % (OUT, OUT))


if __name__ == "__main__":
    main()


# GOOGLE SEARCH CONSOLE VERIFICATION
from pathlib import Path as _GSCPath
import re as _GSCRe

_gsc_tag = '<meta name="google-site-verification" content="bNEd929pKWnv3eiyLRpK56n4W0SSEIggL_geAzB2jk4" />'
_gsc_file = _GSCPath("dist/index.html")

if not _gsc_file.exists():
    raise SystemExit("ERROR: dist/index.html not found")

_gsc_html = _gsc_file.read_text(encoding="utf-8")
_gsc_html = _GSCRe.sub(
    r'<meta\s+name=["\']google-site-verification["\'][^>]*>',
    '',
    _gsc_html,
    flags=_GSCRe.I
)

if _GSCRe.search(r'</head>', _gsc_html, flags=_GSCRe.I):
    _gsc_html = _GSCRe.sub(
        r'</head>',
        _gsc_tag + "\n</head>",
        _gsc_html,
        count=1,
        flags=_GSCRe.I
    )
else:
    _gsc_html = _gsc_tag + "\n" + _gsc_html

_gsc_file.write_text(_gsc_html, encoding="utf-8")
print("Google verification tag inserted.")
