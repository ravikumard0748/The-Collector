from app.config.settings import settings


def build_dynamic_page_script() -> str:
    labels = [
        "load more",
        "show more",
        "view more",
        "see more",
        "explore more",
        "next",
    ]
    labels_js = ", ".join(f'"{label}"' for label in labels)
    return f"""
    (async () => {{
      const sleep = (ms) => new Promise(resolve => setTimeout(resolve, ms));
      const labels = [{labels_js}];
      const maxScrolls = {settings.max_scrolls};
      const scrollDelay = {settings.scroll_delay_ms};
      let clicks = 0;
      let scrolls = 0;
      let staleRounds = 0;
      let lastHeight = 0;

      async function clickExpandableButtons() {{
        const candidates = Array.from(document.querySelectorAll('button, a, [role="button"], input[type="button"], input[type="submit"]'));
        let clicked = 0;
        for (const el of candidates) {{
          const text = ((el.innerText || el.value || el.getAttribute('aria-label') || '') + '').trim().toLowerCase();
          if (!text || !labels.some(label => text.includes(label))) continue;
          const rect = el.getBoundingClientRect();
          const visible = rect.width > 0 && rect.height > 0 && !el.disabled;
          if (!visible) continue;
          el.scrollIntoView({{ behavior: 'instant', block: 'center' }});
          await sleep(200);
          el.click();
          clicked += 1;
          clicks += 1;
          await sleep(scrollDelay);
        }}
        return clicked;
      }}

      for (let i = 0; i < maxScrolls; i++) {{
        await clickExpandableButtons();
        window.scrollTo(0, document.body.scrollHeight);
        scrolls += 1;
        await sleep(scrollDelay);
        const height = document.body.scrollHeight;
        if (height <= lastHeight) staleRounds += 1;
        else staleRounds = 0;
        lastHeight = height;
        if (staleRounds >= 2) break;
      }}
      window.__collectorStats = {{ scrolls, clicks }};
    }})();
    """
