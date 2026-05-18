from __future__ import annotations
import asyncio
import time
from urllib.parse import urljoin, urlparse, urlunparse, parse_qs, urlencode
from bs4 import BeautifulSoup
import httpx
from skills.seo.models import PageData, ScanConfig
from core.logger import get_logger

log = get_logger("seo.crawler")

# Schemes and extensions to skip
SKIP_EXTENSIONS = {
    ".pdf", ".zip", ".gz", ".tar", ".rar", ".exe", ".dmg",
    ".mp3", ".mp4", ".avi", ".mov", ".wmv", ".flv",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
}
SKIP_SCHEMES = {"mailto", "tel", "javascript", "data", "ftp"}


class Crawler:
    def __init__(self, config: ScanConfig):
        self.config = config
        self.target_parsed = urlparse(config.target)
        self.target_origin = f"{self.target_parsed.scheme}://{self.target_parsed.netloc}"
        self.visited: set[str] = set()
        self.external_urls: set[str] = set()
        self.queue: asyncio.Queue[str] = asyncio.Queue()

    def normalize_url(self, url: str) -> str:
        """Normalize URL: lowercase scheme+host, strip fragment, strip tracking params."""
        parsed = urlparse(url)
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()
        path = parsed.path
        # Strip fragments
        fragment = ""
        # Strip common tracking query params
        query = parsed.query
        if query:
            params = parse_qs(query, keep_blank_values=True)
            tracking = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
                        "utm_content", "fbclid", "gclid", "mc_cid", "mc_eid"}
            filtered = {k: v for k, v in params.items() if k.lower() not in tracking}
            query = urlencode(filtered, doseq=True) if filtered else ""
        return urlunparse((scheme, netloc, path, parsed.params, query, fragment))

    def is_internal(self, url: str) -> bool:
        parsed = urlparse(url)
        return parsed.netloc.lower() == self.target_parsed.netloc.lower()

    def should_crawl(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme in SKIP_SCHEMES:
            return False
        ext = parsed.path.rsplit(".", 1)[-1].lower() if "." in parsed.path.split("/")[-1] else ""
        if f".{ext}" in SKIP_EXTENSIONS:
            return False
        return True

    def extract_links(self, html: str, base_url: str) -> tuple[set[str], set[str]]:
        """Extract and categorize links from HTML. Returns (internal, external)."""
        soup = BeautifulSoup(html, "html.parser")
        internal: set[str] = set()
        external: set[str] = set()

        for tag in soup.find_all("a", href=True):
            href = tag["href"].strip()
            if not href or href.startswith("#"):
                continue
            parsed = urlparse(href)
            if parsed.scheme in SKIP_SCHEMES:
                continue
            absolute = urljoin(base_url, href)
            normalized = self.normalize_url(absolute)
            if not self.should_crawl(normalized):
                continue
            if self.is_internal(normalized):
                internal.add(normalized)
            else:
                external.add(normalized)
        return internal, external

    async def _fetch_url(self, url: str) -> dict:
        """Fetch a URL and return raw response data."""
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=self.config.timeout_s,
            headers={"User-Agent": self.config.user_agent},
            verify=False,
        ) as client:
            start = time.monotonic()
            response = await client.get(url)
            elapsed_ms = int((time.monotonic() - start) * 1000)

            redirect_chain = [str(r.url) for r in response.history] if response.history else []

            return {
                "url": url,
                "status_code": response.status_code,
                "content_type": response.headers.get("content-type", ""),
                "html": response.text if "text/html" in response.headers.get("content-type", "") else "",
                "headers": dict(response.headers),
                "response_time_ms": elapsed_ms,
                "redirect_chain": redirect_chain,
                "final_url": str(response.url),
            }

    async def _process_url(self, url: str) -> PageData | None:
        """Fetch and process a single URL."""
        if url in self.visited or len(self.visited) >= self.config.max_pages:
            return None
        self.visited.add(url)

        try:
            data = await self._fetch_url(url)
        except Exception as e:
            log.warning(f"Failed to fetch {url}: {e}")
            return PageData(url=url, status_code=0, response_time_ms=0)

        page = PageData(
            url=data["url"],
            status_code=data["status_code"],
            content_type=data["content_type"],
            response_time_ms=data["response_time_ms"],
            html=data["html"],
            headers=data["headers"],
            redirect_chain=data["redirect_chain"],
            final_url=data["final_url"],
        )

        if page.is_html and page.html:
            internal, external = self.extract_links(page.html, page.final_url or page.url)
            self.external_urls.update(external)
            for link in internal:
                if link not in self.visited and len(self.visited) < self.config.max_pages:
                    await self.queue.put(link)
        return page

    async def crawl(self) -> list[PageData]:
        """Crawl the target site. Returns list of PageData for all discovered pages."""
        log.info(f"Starting crawl of {self.config.target} (max {self.config.max_pages} pages)")
        pages: list[PageData] = []

        await self.queue.put(self.config.target)
        semaphore = asyncio.Semaphore(self.config.concurrent_requests)

        async def worker():
            while True:
                try:
                    url = self.queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                async with semaphore:
                    page = await self._process_url(url)
                    if page:
                        pages.append(page)
                self.queue.task_done()

        # Process in waves until queue is empty
        while not self.queue.empty() and len(self.visited) < self.config.max_pages:
            tasks = []
            batch_size = min(self.queue.qsize(), self.config.concurrent_requests)
            for _ in range(batch_size):
                tasks.append(asyncio.create_task(worker()))
            if tasks:
                await asyncio.gather(*tasks)
            await asyncio.sleep(0.01)  # Let new URLs enqueue

        log.info(f"Crawl complete: {len(pages)} pages, {len(self.external_urls)} external URLs")
        return pages
