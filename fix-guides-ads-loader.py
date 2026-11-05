#!/usr/bin/env python3
"""
fix-guides-ads-loader.py — repair the guides AdSense loader (2026-11-05).

BUG (reproduced in a real Chromium against the live GitHub Pages pages):
  Every guides page carried a loader whose ad units were NEVER submitted to
  AdSense — 0 of 3 <ins class="adsbygoogle"> elements ever received
  data-adsbygoogle-status="done" and the page made 0 pagead/ads requests.
  It failed SILENTLY (no console error), so the pages just showed empty space.

  Cause 1 — stale queue reference:
    var q=(window.adsbygoogle=window.adsbygoogle||[]);   // captured at parse time
    ...q.push({})                                        // writes to a dead array
    adsbygoogle.js REPLACES window.adsbygoogle with a new object once it loads
    (measured: captured = Array, live = object, identity = false), so the array
    held by `q` is never read again and every push is a no-op.
    Fix: re-read the live object at push time — adQueue().

  Cause 2 — sweep() killed below-the-fold units permanently:
    sweep() set display:none on any wrapper without an iframe. A display:none
    element never fires IntersectionObserver, so its lazy push never ran, and a
    forced push threw
      TagError: adsbygoogle.push() error: No slot size for availableWidth=0
    Fix: sweep() only collapses units that were already pushed, and pushOne()
    un-hides the wrapper right before pushing so AdSense can measure it.

BEHAVIOUR THAT MUST NOT CHANGE (verified):
  - consent advertising === false  -> every .wtw-gad is removed, no ads script
  - consent unknown / non-personalized (npa) -> requestNonPersonalizedAds = 1
  - ATF height:100px / rect min-height:280px reserved boxes (zero CLS)
  - collapse-if-unfilled (on-screen units are never collapsed)
  - lazy push via IntersectionObserver + the no-IO fallback
  - everything outside the loader <script> is byte-identical

Usage:
  python fix-guides-ads-loader.py            # dry run (default)
  python fix-guides-ads-loader.py --apply    # rewrite the *.html files
"""
import glob
import os
import re
import sys

MARKER = "<!-- WTW-ADS-LOADER -->"

OLD_BLOCK = """<!-- WTW-ADS-LOADER -->
<script>
(function(){
  var KEY='wheretowatch-cookie-consent',cons=null;
  try{cons=JSON.parse(localStorage.getItem(KEY)||'null');}catch(e){}
  var adv=cons?(typeof cons.advertising==='boolean'?cons.advertising:true):null;
  if(adv===false){
    try{document.querySelectorAll('.wtw-gad').forEach(function(w){w.remove();});}catch(e){}
    return;
  }
  var npa=(adv!==true);
  var q=(window.adsbygoogle=window.adsbygoogle||[]);
  if(npa){try{q.requestNonPersonalizedAds=1;}catch(e){}}
  function pushOne(ins){
    if(!ins||ins.getAttribute('data-pushed'))return;
    ins.setAttribute('data-pushed','1');
    try{q.push({});}catch(e){}
  }
  function sweep(){
    document.querySelectorAll('.wtw-gad').forEach(function(w){
      if(!w.querySelector('iframe')){
        var r=w.getBoundingClientRect();
        if(!(r.bottom>0&&r.top<window.innerHeight)){w.style.display='none';}
      }
    });
  }
  function lazy(){
    var units=Array.prototype.slice.call(document.querySelectorAll('ins.adsbygoogle[data-wtw]'));
    if(!('IntersectionObserver' in window)){units.forEach(pushOne);setTimeout(sweep,2500);return;}
    var io=new IntersectionObserver(function(es){
      es.forEach(function(en){
        if(en.isIntersecting){
          var box=en.target;
          pushOne(box.querySelector('ins.adsbygoogle'));
          try{io.unobserve(box);}catch(e){}
        }
      });
    },{rootMargin:'300px 0px'});
    units.forEach(function(u){io.observe(u.closest('.wtw-gad')||u);});
    setTimeout(sweep,4000);setTimeout(sweep,9000);
  }
  function boot(){
    var s=document.createElement('script');
    s.async=true;s.crossOrigin='anonymous';
    s.src='https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-2167344122409975';
    s.onload=lazy;s.onerror=function(){};
    document.head.appendChild(s);
  }
  if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',boot);}else{boot();}
})();
</script>"""

NEW_BLOCK = """<!-- WTW-ADS-LOADER -->
<script>
(function(){
  var KEY='wheretowatch-cookie-consent',cons=null;
  try{cons=JSON.parse(localStorage.getItem(KEY)||'null');}catch(e){}
  var adv=cons?(typeof cons.advertising==='boolean'?cons.advertising:true):null;
  if(adv===false){
    try{document.querySelectorAll('.wtw-gad').forEach(function(w){w.remove();});}catch(e){}
    return;
  }
  var npa=(adv!==true);
  // Re-read window.adsbygoogle at push time: adsbygoogle.js replaces the queue
  // object when it loads, so a reference captured before boot would be dead and
  // every push silently lost (the original guides bug).
  function adQueue(){
    var a=(window.adsbygoogle=window.adsbygoogle||[]);
    if(npa){try{a.requestNonPersonalizedAds=1;}catch(e){}}
    return a;
  }
  function pushOne(ins){
    if(!ins||ins.getAttribute('data-pushed'))return;
    // sweep() may have collapsed this wrapper before it was pushed; an <ins> in
    // a display:none box measures 0px wide and AdSense refuses it with
    // "No slot size for availableWidth=0". Un-hide before pushing.
    var w=ins.closest('.wtw-gad');
    if(w){w.style.display='';}
    ins.setAttribute('data-pushed','1');
    try{adQueue().push({});}catch(e){}
  }
  function sweep(){
    document.querySelectorAll('.wtw-gad').forEach(function(w){
      // Never collapse a unit that has not been pushed yet: display:none stops
      // IntersectionObserver from ever firing, which would kill the unit for good.
      var ins=w.querySelector('ins.adsbygoogle');
      if(!ins||!ins.getAttribute('data-pushed'))return;
      if(!w.querySelector('iframe')){
        var r=w.getBoundingClientRect();
        if(!(r.bottom>0&&r.top<window.innerHeight)){w.style.display='none';}
      }
    });
  }
  function lazy(){
    var units=Array.prototype.slice.call(document.querySelectorAll('ins.adsbygoogle[data-wtw]'));
    if(!('IntersectionObserver' in window)){units.forEach(pushOne);setTimeout(sweep,2500);return;}
    var io=new IntersectionObserver(function(es){
      es.forEach(function(en){
        if(en.isIntersecting){
          var box=en.target;
          pushOne(box.querySelector('ins.adsbygoogle'));
          try{io.unobserve(box);}catch(e){}
        }
      });
    },{rootMargin:'300px 0px'});
    units.forEach(function(u){io.observe(u.closest('.wtw-gad')||u);});
    setTimeout(sweep,4000);setTimeout(sweep,9000);
  }
  function boot(){
    var s=document.createElement('script');
    s.async=true;s.crossOrigin='anonymous';
    s.src='https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-2167344122409975';
    s.onload=lazy;s.onerror=function(){};
    document.head.appendChild(s);
  }
  if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',boot);}else{boot();}
})();
</script>"""

# Locate the loader block: from the marker to its own closing </script>.
BLOCK_RE = re.compile(r"<!-- WTW-ADS-LOADER -->\r?\n<script>.*?</script>", re.DOTALL)


def norm(text):
    """Compare blocks independent of line-ending style."""
    return text.replace("\r\n", "\n")


def process(path, apply):
    with open(path, "rb") as f:
        raw = f.read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    body = raw[3:] if bom else raw
    nl = "\r\n" if b"\r\n" in body else "\n"
    html = body.decode("utf-8")

    if MARKER not in html:
        return (os.path.basename(path), "no-loader", 0, 0)

    m = BLOCK_RE.search(html)
    if not m:
        return (os.path.basename(path), "UNPARSEABLE", 0, 0)

    found = m.group(0)
    want_old = OLD_BLOCK.replace("\n", nl)
    want_new = NEW_BLOCK.replace("\n", nl)

    if found == want_new:
        return (os.path.basename(path), "already-fixed", 0, 0)
    if norm(found) != norm(OLD_BLOCK):
        return (os.path.basename(path), "UNKNOWN-BLOCK", 0, 0)

    out = html[: m.start()] + want_new + html[m.end():]

    # Safety: everything outside the loader block must be byte-identical.
    if html[: m.start()] != out[: m.start()] or html[m.end():] != out[m.start() + len(want_new):]:
        return (os.path.basename(path), "SPLICE-MISMATCH", 0, 0)

    if apply:
        data = (b"\xef\xbb\xbf" if bom else b"") + out.encode("utf-8")
        with open(path, "wb") as f:
            f.write(data)

    return (os.path.basename(path), "fixed" if apply else "would-fix", len(found), len(want_new))


def main():
    apply = "--apply" in sys.argv
    root = os.path.dirname(os.path.abspath(__file__))
    files = sorted(glob.glob(os.path.join(root, "*.html")))
    fixed = skipped = bad = 0
    for path in files:
        try:
            name, status, before, after = process(path, apply)
        except Exception as e:
            print(f"{os.path.basename(path)}: ERROR {e}")
            bad += 1
            continue
        delta = f" ({before}->{after} bytes)" if before else ""
        print(f"{name}: {status}{delta}")
        if status in ("fixed", "would-fix"):
            fixed += 1
        elif status in ("already-fixed", "no-loader"):
            skipped += 1
        else:
            bad += 1
    print(f"\n{fixed} {'fixed' if apply else 'to fix'}, {skipped} skipped, {bad} problems")
    if bad:
        sys.exit(2)


if __name__ == "__main__":
    main()
