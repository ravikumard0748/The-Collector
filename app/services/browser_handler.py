from app.config.settings import settings


def build_dynamic_page_script() -> str:
    """Generate the in-page JavaScript used to fully expand dynamic content.

    The script reliably handles three common patterns used by incubator /
    startup directories:

    1. Infinite / lazy scroll -- new items are appended as the user scrolls.
    2. In-page "load more" buttons -- a button (of almost any tag, id, class,
       aria-label or role) that appends more content without navigating away.
    3. A mix of the two, where the button only appears after scrolling.

    It keeps clicking load-more buttons (re-detecting each time so it survives
    React/Vue re-renders) until none remain or until new content stops
    appearing, then performs a final scroll pass so the last items are rendered.
    Real counters are returned and surfaced through ``window.__collectorStats``.
    """
    return f"""
    return (async () => {{
      const stats = {{ scrolls: 0, clicks: 0, items: 0, scrollHeight: 0 }};
      try {{
        const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
        const MAX_SCROLLS = {settings.max_scrolls};
        const MAX_CLICKS = {settings.max_dynamic_clicks};
        const SCROLL_PAUSE = {settings.scroll_delay_ms};
        const STALL_LIMIT = {settings.dynamic_stall_limit};
        const CLICK_TIMEOUT = {settings.dynamic_click_timeout_ms};

        // Keywords that indicate an in-page "reveal more" control.
        const KEYWORDS = [
          "load more", "show more", "view more", "see more", "explore more",
          "load additional", "view all", "show all", "all results", "more results",
          "more posts", "more items", "load older", "older posts", "keep reading",
          "load next", "show next", "view next", "view additional", "display more",
          "continue", "expand", "show less"
        ];
        // Keywords that usually mean full-page pagination (navigates away).
        const NAV_KEYWORDS = ["next page", "previous page", "go to page", "page "];

        const getText = (el) =>
          (el.innerText || el.textContent || el.getAttribute("aria-label") ||
           el.value || el.title || "").toString().toLowerCase().trim();

        const isVisible = (el) => {{
          if (!el) return false;
          const cs = window.getComputedStyle(el);
          if (cs.display === "none" || cs.visibility === "hidden" || cs.opacity === "0") return false;
          const rect = el.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0;
        }};

        const isExhausted = (el) => {{
          const txt = getText(el);
          return /(no more|none? left|end of|nothing more|all loaded|no further|that's all|you'?ve reached|no additional|last page|no more results)/.test(txt);
        }};

        const isDisabled = (el) => {{
          if (el.disabled) return true;
          if (el.hasAttribute("disabled")) return true;
          const attrs = (el.id + " " + (el.getAttribute("class") || "")).toLowerCase();
          if (/(disabled|inactive|is-disabled)/.test(attrs)) return true;
          if (isExhausted(el)) return true;
          return false;
        }};

        const scoreButton = (el) => {{
          const text = getText(el);
          if (!text) return -1;
          let score = 0;
          for (const kw of KEYWORDS) if (text.includes(kw)) score += 10;
          const sig = (el.id + " " + (el.getAttribute("class") || "")).toLowerCase();
          if (/load[-_]?more|show[-_]?more|view[-_]?more|see[-_]?more|more[-_]?(results|posts|items)/.test(sig)) score += 8;
          if (/loadmore|showmore|viewmore|seemore/.test(sig)) score += 6;
          for (const nk of NAV_KEYWORDS) if (text.includes(nk)) score -= 25;
          return score;
        }};

        const findLoadMore = () => {{
          const selector = [
            "button", "a",
            "[role='button']", "[role='link']",
            "[onclick]", "[data-load]", "[data-more]",
            "[data-load-more]", "[data-loadmore]", "[data-show-more]",
            "[data-view-more]", "[data-load-more-btn]", ".load-more",
            "#loadmoreicon", ".show-more", ".view-more", ".see-more"
          ].join(",");
          const nodes = document.querySelectorAll(selector);
          let best = null;
          let bestScore = 0;
          nodes.forEach((el) => {{
            if (!isVisible(el) || isDisabled(el)) return;
            const tag = el.tagName.toLowerCase();
            if (tag === "a") {{
              const href = el.getAttribute("href") || "";
              // Skip links that navigate to a real URL (real pagination).
              if (href && !/^(#|javascript:|mailto:|tel:)/i.test(href)) return;
            }}
            const s = scoreButton(el);
            if (s > bestScore) {{ bestScore = s; best = el; }}
          }});
          return bestScore > 0 ? best : null;
        }};

        const domCount = () => document.querySelectorAll("body *").length;
        const bodyHeight = () => document.body.scrollHeight;

        const waitForGrowth = async (prevCount, prevHeight, timeout) => {{
          const start = Date.now();
          return new Promise((resolve) => {{
            let done = false;
            const finish = (val) => {{ if (!done) {{ done = true; clearInterval(iv); obs.disconnect(); resolve(val); }} }};
            const obs = new MutationObserver(() => {{
              if (domCount() > prevCount + 2 || bodyHeight() > prevHeight + 5) finish(true);
            }});
            obs.observe(document.body, {{ childList: true, subtree: true }});
            const iv = setInterval(() => {{
              if (domCount() > prevCount + 2 || bodyHeight() > prevHeight + 5) finish(true);
              else if (Date.now() - start > timeout) finish(false);
            }}, 300);
          }});
        }};

        const doScroll = async () => {{
          const before = bodyHeight();
          window.scrollTo(0, before);
          stats.scrolls += 1;
          await sleep(SCROLL_PAUSE);
          return bodyHeight() > before + 5;
        }};

        // Phase 1: reveal lazy / infinite-scroll content.
        for (let i = 0; i < MAX_SCROLLS; i++) {{
          const grew = await doScroll();
          if (!grew && !findLoadMore()) {{
            let extra = 0;
            while (extra < 3 && !findLoadMore()) {{
              if (!(await doScroll())) extra += 1; else break;
            }}
            if (!findLoadMore()) break;
          }}
        }}

        // Phase 2: click in-page load-more buttons until exhausted.
        let stalled = 0;
        while (stats.clicks < MAX_CLICKS) {{
          let btn = findLoadMore();
          if (!btn) {{
            let revealed = false;
            for (let s = 0; s < 3; s++) {{
              await doScroll();
              if (findLoadMore()) {{ revealed = true; break; }}
            }}
            if (!revealed) break;
            continue;
          }}
          const prevCount = domCount();
          const prevHeight = bodyHeight();
          try {{ btn.scrollIntoView({{ behavior: "instant", block: "center" }}); }} catch (e) {{}}
          await sleep(200);
          try {{ btn.click(); }} catch (e) {{}}
          stats.clicks += 1;
          const grew = await waitForGrowth(prevCount, prevHeight, CLICK_TIMEOUT);
          if (!grew) {{
            stalled += 1;
            if (stalled >= STALL_LIMIT) break;
          }} else {{
            stalled = 0;
          }}
          await sleep(SCROLL_PAUSE);
        }}

        // Phase 3: final scroll so the very last items are rendered.
        for (let i = 0; i < Math.min(MAX_SCROLLS, 5); i++) await doScroll();
      }} catch (err) {{
        window.__collectorError = String(err && err.stack ? err.stack : err);
      }}
      stats.items = document.querySelectorAll("body *").length;
      stats.scrollHeight = document.body.scrollHeight;
      window.__collectorStats = stats;
      return stats;
    }})();
    """
