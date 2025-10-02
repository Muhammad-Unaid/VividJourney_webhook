
# import requests
# from bs4 import BeautifulSoup
# from urllib.parse import urljoin
# from .models import PageContent


# def scrape_basic_pages(domain):
#     # 🧹 purana data clear
#     PageContent.objects.all().delete()
    
#     pages = [
#         "/",              # Home
#         "/about-us/",     # About page
#         "/services/",     # Services page
#         "/our-packages/", # Our Packages page
#         "/why-us/",       # Why Us page
#         "/contact/",      # Contact page
#     ]

#     headers = {
#         "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
#     }

#     for path in pages:
#         url = urljoin(domain, path)
#         try:
#             res = requests.get(url, headers=headers, timeout=10)
#             if res.status_code != 200:
#                 print(f"❌ Failed: {url}")
#                 continue

#             soup = BeautifulSoup(res.text, "html.parser")

#             # remove unwanted tags (scripts, styles)
#             for script in soup(["script", "style", "noscript"]):
#                 script.decompose()

#             text = soup.get_text(" ", strip=True)

#             if text.strip():
#                 PageContent.objects.update_or_create(
#                     url=url,
#                     defaults={"content": text[:5000]}  # save first 5000 chars
#                 )
#                 print(f"✅ Scraped: {url}")
#             else:
#                 print(f"⚠️ No text found: {url}")

#         except Exception as e:
#             print(f"Error scraping {url}: {e}")


import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urlunparse
import re
from .models import PageContent

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def clean_url(url):
    """Normalize URL: remove duplicate slashes in path, ensure trailing slash."""
    parsed = urlparse(url)
    cleaned_path = re.sub(r'/{2,}', '/', parsed.path)
    if not cleaned_path.endswith('/'):
        cleaned_path = cleaned_path + '/'
    return urlunparse((parsed.scheme, parsed.netloc, cleaned_path, '', '', ''))


def fetch_text_from_url(url):
    """Fetch page and return visible text (scripts/styles removed). Returns None on failure."""
    try:
        res = requests.get(url, headers=HEADERS, timeout=10)
        if res.status_code != 200:
            return None
        soup = BeautifulSoup(res.text, "html.parser")
        # remove script/style/noscript
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = soup.get_text(" ", strip=True)
        return text.strip() or None
    except Exception:
        return None


def gather_candidate_pages(domain):
    """
    Try sitemap first, fallback to homepage links.
    Return a set of cleaned absolute URLs to consider scraping.
    """
    pages = set()
    # try sitemap variants
    for sitemap_path in ("/sitemap.xml", "/sitemap_index.xml"):
        try:
            sitemap_url = urljoin(domain, sitemap_path)
            resp = requests.get(sitemap_url, headers=HEADERS, timeout=8)
            if resp.status_code == 200 and ("<urlset" in resp.text or "<sitemapindex" in resp.text):
                soup = BeautifulSoup(resp.text, "xml")
                for loc in soup.find_all("loc"):
                    u = loc.text.strip()
                    if u:
                        pages.add(clean_url(u))
                if pages:
                    return pages
        except Exception:
            pass

    # fallback: extract links from homepage and filter common keywords
    try:
        resp = requests.get(domain, headers=HEADERS, timeout=8)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                full = urljoin(domain, href)
                full = clean_url(full)
                # keep pages that likely matter (you can expand keywords)
                if any(k in full.lower() for k in ["/about", "/service", "/contact", "/package", "/our-packages", "/why-us"]):
                    pages.add(full)
    except Exception:
        pass

    # always include homepage
    pages.add(clean_url(domain))
    return pages


def scrape_and_sync(domain):
    """
    Main entry:
    - Finds candidate pages (sitemap or homepage extraction)
    - For each URL: fetch text, if URL exists compare content -> update if changed;
      if URL not exists -> create.
    - Returns list of (url, action) where action in ("created","updated","skipped","failed")
    """
    domain = domain.rstrip("/")  # ensure no trailing slash for consistency
    if not domain.startswith("http"):
        domain = "https://" + domain

    candidate_pages = gather_candidate_pages(domain)
    results = []

    for url in sorted(candidate_pages):
        # normalize
        url = clean_url(url)
        text = fetch_text_from_url(url)
        if text is None:
            results.append((url, "failed"))
            continue

        # keep maximum length to store (adjust as needed)
        store_text = text[:5000]

        try:
            existing = PageContent.objects.filter(url=url).first()
            if not existing:
                PageContent.objects.create(url=url, content=store_text)
                results.append((url, "created"))
            else:
                if existing.content != store_text:
                    existing.content = store_text
                    existing.save()
                    results.append((url, "updated"))
                else:
                    results.append((url, "skipped"))  # unchanged
        except Exception as e:
            results.append((url, "error"))
    return results
