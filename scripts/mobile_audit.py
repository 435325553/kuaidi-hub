import asyncio, os
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8011"
OUT = r"<PROJECT_DIR>/docs/screens/mobile-web"
CHROME = r"<CHROME_PATH>"
TABS = ["快递", "上报快递", "上报说明", "上报 Key", "查询设置"]
SIZES = [(320,640),(360,780),(375,667),(390,844),(412,915),(430,932),(540,720),(600,960),(640,900),(641,900),(667,375),(700,900),(768,1024),(820,1180),(1024,768)]

async def overflow(page):
    return await page.evaluate("""() => {
      const vw = window.innerWidth;
      const over = [];
      document.querySelectorAll('body *').forEach(el => {
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        if (r.width > 0 && r.right > vw + 1 && cs.position !== 'fixed') {
          let p = el.parentElement, inScroll = false;
          while (p) { const s = getComputedStyle(p); if (['auto','scroll','hidden'].includes(s.overflowX)) { inScroll = true; break; } p = p.parentElement; }
          if (inScroll) return;
          const s = (typeof el.className === 'string' && el.className) ? el.className : el.tagName;
          if (over.length < 5) over.push(s.slice(0,40) + '[' + Math.round(r.left) + '→' + Math.round(r.right) + ']');
        }
      });
      return { sw: document.documentElement.scrollWidth, iw: vw, over };
    }""")

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, headless=True)
        for w, h in SIZES:
            mobile = w <= 640
            ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if mobile else 1,
                is_mobile=mobile, has_touch=mobile,
                user_agent="Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36" if mobile else None)
            page = await ctx.new_page()
            await page.goto(BASE, wait_until="networkidle")
            await page.wait_for_timeout(600)
            bad = []
            for t in TABS:
                await page.evaluate("""(t) => { [...document.querySelectorAll('nav.nav button')].find(b => b.textContent.includes(t)).click(); }""", t)
                await page.wait_for_timeout(450)
                o = await overflow(page)
                if o['sw'] > o['iw'] or o['over']:
                    bad.append((t, o['sw'], o['iw'], o['over']))
            print(f"{w}x{h}: " + ("OK" if not bad else "; ".join(f"{t} sw={sw}/{iw} {ov}" for t,sw,iw,ov in bad)))
            await ctx.close()
        await b.close()

asyncio.run(main())
