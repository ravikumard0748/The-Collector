import asyncio
import json

from app.services.crawler import Crawl4AIService
from app.services.extractor import EntityExtractor
from app.schemas.scrape import ScrapeMode
from app.config.settings import settings


async def main():
    crawler = Crawl4AIService()
    extractor = EntityExtractor()

    crawl_result = await crawler.crawl("https://www.startupindia.gov.in/content/sih/en/search.html?roles=Incubator&page=0")
    print(f"Pages: {len(crawl_result.pages)}")
    for i, page in enumerate(crawl_result.pages):
        print(f"Page {i}: {len(page.markdown or page.text or page.html)} chars")

    content = extractor._build_content(crawl_result, ScrapeMode.incubator)
    print(f"\nTotal content chars: {len(content)}")
    
    with open("C:\\Users\\RDN11\\Desktop\\The Collector\\debug_content.txt", "w", encoding="utf-8") as f:
        f.write(content)
    print("Content written to debug_content.txt")
    
    print("\n=== FIRST 3000 CHARS OF CONTENT ===")
    print(content[:3000])
    
    print("\n=== LAST 1000 CHARS OF CONTENT ===")
    print(content[-1000:])


if __name__ == "__main__":
    asyncio.run(main())
