import re

with open('app/services/extractor.py', 'r', encoding='utf-8-sig') as f:
    text = f.read()

old_block = '''    def _build_content(self, crawl_result: CrawlResult, mode: ScrapeMode) -> str:


old_block += '        pages = crawl_result.pages\n'
old_block += '        if not pages:\n'
old_block += '            return ""\n'
old_block += '\n'
old_block += '        per_page = settings.llm_content_token_budget // len(pages)\n'
old_block += '        page_blocks: list[str] = []\n'
old_block += '\n'
old_block += '        for page in pages:\n'
old_block += '            body = page.markdown or page.text or page.html\n'
old_block += '            if not body:\n'
old_block += '                continue\n'
old_block += '\n'
old_block += '            relevant_lines = self._sample_lines(body, per_page)\n'
old_block += '            selected = "\n".join(relevant_lines).strip()\n'
old_block += '\n'
old_block += '            page_blocks.append(f"Source URL: {page.url}\\n\\n{selected}")\n'
old_block += '\n'
old_block += '        content = "\\n\\n--- PAGE BREAK ---\\n\\n".join(page_blocks)\n'
old_block += '        return content\n'
old_block += '\n'
old_block += '    def _normalize_line(self, line: str) -> str:\n'
old_block += '        return " ".join(line.split())\n'
old_block += '\n'
old_block += '    def _sample_lines(self, body: str, max_chars: int) -> list[str]:\n'
old_block += '        keywords = self._keywords_for_mode()\n'
old_block += '        return self._keyword_guided_sample(body, max_chars, keywords)\n'
old_block += '\n'
old_block += '    def _keyword_guided_sample(self, body: str, max_chars: int, keywords: tuple[str, ...]) -> list[str]:\n'
old_block += '        lines = [line.strip() for line in body.splitlines() if line.strip()]\n'
old_block += '        if not lines:\n'
old_block += '            return []\n'
old_block += '\n'
old_block += '        keyword_indices: list[int] = []\n'
old_block += '        lowered_keywords = [k.lower() for k in keywords]\n'
old_block += '        for idx, line in enumerate(lines):\n'
old_block += '            lowered = line.lower()\n'
old_block += '            if any(keyword in lowered for keyword in lowered_keywords):\n'
old_block += '                keyword_indices.append(idx)\n'
old_block += '\n'
old_block += '        if not keyword_indices:\n'
old_block += '            return self._uniform_sample(lines, max_chars)\n'
old_block += '\n'
old_block += '        selected_indices: set[int] = set()\n'
old_block += '        window_before = 3\n'
old_block += '        window_after = 8\n'
old_block += '        for idx in keyword_indices:\n'
old_block += '            start = max(0, idx - window_before)\n'
old_block += '            end = min(len(lines), idx + window_after + 1)\n'
old_block += '            selected_indices.update(range(start, end))\n'
old_block += '\n'
old_block += '        ordered_indices = sorted(selected_indices)\n'
old_block += '        sampled: list[str] = []\n'
old_block += '        total = 0\n'
old_block += '        seen: set[str] = set()\n'
old_block += '        for idx in ordered_indices:\n'
old_block += '            normalized = self._normalize_line(lines[idx])\n'
old_block += '            if not normalized or normalized in seen:\n'
old_block += '                continue\n'
old_block += '            if total + len(normalized) > max_chars:\n'
old_block += '                break\n'
old_block += '            sampled.append(normalized)\n'
old_block += '            seen.add(normalized)\n'
old_block += '            total += len(normalized)\n'
old_block += '        return sampled\n'
old_block += '\n'
old_block += '    def _uniform_sample(self, lines: list[str], max_chars: int) -> list[str]:\n'
old_block += '        sampled: list[str] = []\n'
old_block += '        total = 0\n'
old_block += '        seen: set[str] = set()\n'
old_block += '        for line in lines:\n'
old_block += '            normalized = self._normalize_line(line)\n'
old_block += '            if not normalized or normalized in seen:\n'
old_block += '                continue\n'
old_block += '            if total + len(normalized) > max_chars:\n'
old_block += '                break\n'
old_block += '            sampled.append(normalized)\n'
old_block += '            seen.add(normalized)\n'
old_block += '            total += len(normalized)\n'
old_block += '        return sampled\n'
old_block += '\n'
old_block += '    def _keywords_for_mode(self) -> tuple[str, ...]:\n'
old_block += '        return (\n'
old_block += '            "incubator", "incubation", "accelerator", "startup", "company",\n'
old_block += '            "mentor", "host institute", "sector", "industry", "city", "state",\n'
old_block += '            "website", "description", "about", "name", "profile", "contact",\n'
old_block += '        )\n'

new_block = '''    def _build_content(self, crawl_result: CrawlResult, mode: ScrapeMode) -> str:
        pages = crawl_result.pages
        if not pages:
            return ""

        page_blocks: list[str] = []

        for page in pages:
            body = page.markdown or page.text or page.html
            if not body:
                continue

            page_blocks.append(f"Source URL: {page.url}\\n\\n{body}")

        content = "\\n\\n--- PAGE BREAK ---\\n\\n".join(page_blocks)
        return content'''

if old_block in text:
    text = text.replace(old_block, new_block)
    with open('app/services/extractor.py', 'w', encoding='utf-8') as f:
        f.write(text)
    print('Replaced _build_content and removed sampling methods')
else:
    print('OLD BLOCK NOT FOUND - checking what is there...')
    print(text[5000:7000])
