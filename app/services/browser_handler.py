from app.config.settings import settings


def build_dynamic_page_script() -> str:
    return f"""
    (async () => {{
      const sleep = (ms) => new Promise(resolve => setTimeout(resolve, ms));
      const maxScrolls = {settings.max_scrolls};
      const scrollDelay = {settings.scroll_delay_ms};
      let totalClicks = 0;
      let scrolls = 0;

      async function waitForContent(maxWait = 4000) {{
        const start = Date.now();
        let lastHeight = document.body.scrollHeight;
        while (Date.now() - start < maxWait) {{
          await sleep(300);
          const newHeight = document.body.scrollHeight;
          if (newHeight > lastHeight) {{
            await sleep(800);
            return true;
          }}
        }}
        return false;
      }}

      async function clickLoadMore() {{
        const direct = document.getElementById('loadmoreicon');
        if (direct) {{
          const rect = direct.getBoundingClientRect();
          if (rect.width > 0 && rect.height > 0 && !direct.classList.contains('disabled')) {{
            direct.scrollIntoView({{ behavior: 'instant', block: 'center' }});
            await sleep(150);
            direct.click();
            totalClicks += 1;
            await waitForContent();
            return true;
          }}
        }}
        return false;
      }}

      for (let i = 0; i < maxScrolls; i++) {{
        const clicked = await clickLoadMore();
        if (!clicked) break;
        await sleep(500);
      }}
      window.__collectorStats = {{ scrolls, clicks: totalClicks }};
    }})();
    """
