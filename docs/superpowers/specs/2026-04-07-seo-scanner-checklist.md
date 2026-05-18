# the toolkit SEO Scanner — Complete Checklist

> Research compilation for building an SEO scanner that matches/exceeds Screaming Frog.
> Scoped for WP-to-Static migrations deployed to Cloudflare Pages.

---

## Summary

| Category | Checks | Priority |
|----------|--------|----------|
| 1. Response Codes & Crawl | 15 | P0 |
| 2. URL Structure | 11 | P0 |
| 3. Page Titles | 9 | P0 |
| 4. Meta Descriptions | 8 | P0 |
| 5. Headings (H1/H2) | 11 | P0 |
| 6. Canonical Tags | 10 | P0 |
| 7. Links (Internal/External) | 11 | P0 |
| 8. Images | 11 | P0 |
| 9. Redirects | 8 | P0 |
| 10. Robots & Directives | 10 | P0 |
| 11. XML Sitemap | 6 | P0 |
| 12. Security & HTTPS | 14 | P1 |
| 13. Structured Data / Schema | 10 | P1 |
| 14. Open Graph & Social | 8 | P1 |
| 15. Hreflang / i18n | 12 | P2 |
| 16. JavaScript Rendering | 16 | P1 |
| 17. Content Quality | 11 | P2 |
| 18. Core Web Vitals | 9 | P1 |
| 19. Mobile UX | 11 | P1 |
| 20. Accessibility (SEO-relevant) | 10 | P2 |
| 21. Performance & Resources | 14 | P2 |
| 22. Cloudflare Pages Specific | 12 | P0 |
| 23. WP-to-Static Migration Specific | 14 | P0 |
| **TOTAL** | **~250** | |

---

## 1. Response Codes & Crawl (15 checks)

### Errors
- [ ] Internal pages returning 4XX (broken pages)
- [ ] Internal pages returning 5XX (server errors)
- [ ] Internal pages with no response (timeout)
- [ ] Internal redirect loops (A→B→A)

### Warnings
- [ ] Internal redirects (3XX) — should be direct links
- [ ] Internal redirect chains (A→B→C, 2+ hops)
- [ ] Meta refresh redirects
- [ ] JavaScript redirects (window.location)
- [ ] External links returning 4XX (broken outbound)
- [ ] External links returning 5XX
- [ ] External links with no response
- [ ] Pages blocked by robots.txt
- [ ] Blocked resources (CSS/JS/images blocked by robots.txt)
- [ ] Soft 404s (200 status but "not found" content)
- [ ] Response time > 2s (slow TTFB)

---

## 2. URL Structure (11 checks)

### Errors
- [ ] URLs containing spaces
- [ ] Multiple consecutive slashes in URL path
- [ ] Broken anchor fragments (#id target doesn't exist on page)

### Warnings
- [ ] Non-ASCII characters in URL
- [ ] Uppercase characters in URL
- [ ] Repetitive path segments (/blog/blog/)
- [ ] Query parameters in URL (duplicate content risk)
- [ ] GA/UTM tracking parameters in internal links

### Opportunities
- [ ] Underscores in URL (hyphens preferred)
- [ ] URLs over 115 characters
- [ ] URL depth > 4 levels

---

## 3. Page Titles (9 checks)

### Errors
- [ ] Missing `<title>` tag
- [ ] Multiple `<title>` tags
- [ ] `<title>` outside `<head>`

### Warnings
- [ ] Duplicate titles (same title on multiple pages)
- [ ] Title over 60 characters
- [ ] Title under 30 characters
- [ ] Title pixel width over 561px (SERP truncation)
- [ ] Title pixel width under 200px
- [ ] Title identical to H1

---

## 4. Meta Descriptions (8 checks)

### Errors
- [ ] Multiple meta descriptions on same page
- [ ] Meta description outside `<head>`

### Warnings
- [ ] Missing meta description
- [ ] Duplicate meta descriptions across pages
- [ ] Over 155 characters
- [ ] Under 70 characters
- [ ] Over 985 pixels (SERP truncation)
- [ ] Under 400 pixels

---

## 5. Headings — H1 & H2 (11 checks)

### Errors
- [ ] Missing H1
- [ ] Multiple H1 tags

### Warnings
- [ ] H1 over 70 characters
- [ ] Duplicate H1 across pages
- [ ] Image alt text used as sole H1 content
- [ ] Non-sequential heading order (H1 → H3 skipping H2)
- [ ] Missing H2
- [ ] Multiple H2 tags (debatable, flag as info)
- [ ] H2 over 70 characters
- [ ] Duplicate H2 across pages
- [ ] Empty heading tags (H1-H6 with no text)

---

## 6. Canonical Tags (10 checks)

### Errors
- [ ] Conflicting canonicals (HTML `<link>` and HTTP header disagree)
- [ ] Canonical points to non-indexable URL (4XX, 5XX, noindex, redirected)
- [ ] Canonical contains fragment (#)
- [ ] Canonical outside `<head>`
- [ ] Canonical points to old WordPress domain (migration-specific)

### Warnings
- [ ] Missing canonical tag
- [ ] Canonical is relative URL (should be absolute)
- [ ] Multiple canonical tags (even if same value)
- [ ] Self-referencing canonical missing
- [ ] Canonical URL doesn't match actual page URL (unintentional canonicalization)

---

## 7. Links — Internal & External (11 checks)

### Errors
- [ ] Outlinks to localhost or dev/staging URLs

### Warnings
- [ ] Pages with zero internal outlinks (dead-end pages)
- [ ] Internal nofollow links (wasting PageRank)
- [ ] Pages with > 100 internal outlinks (equity dilution)
- [ ] Pages with high external outlinks (> 25)
- [ ] Mixed follow/nofollow internal links to same target
- [ ] Non-descriptive anchor text ("click here", "read more", "learn more")
- [ ] Internal links with empty anchor text

### Opportunities
- [ ] Pages with crawl depth > 3 (buried content)
- [ ] Orphan pages (no internal links pointing to them)
- [ ] Internal links pointing to redirected URLs (update to final destination)

---

## 8. Images (11 checks)

### Errors
- [ ] Missing alt attribute entirely
- [ ] Missing alt text (attribute present but empty, on non-decorative images)

### Warnings
- [ ] Images over 100KB (unoptimized)
- [ ] Images over 200KB (severely unoptimized)
- [ ] Alt text over 100 characters
- [ ] Missing width/height attributes (causes CLS)
- [ ] Rendered size differs significantly from intrinsic size (wasted bytes)
- [ ] Images using old formats (PNG/JPG where WebP/AVIF would save > 30%)
- [ ] Broken image URLs (4XX/5XX)

### Opportunities
- [ ] Missing lazy loading on below-fold images
- [ ] Missing `fetchpriority="high"` on LCP image

---

## 9. Redirects (8 checks)

### Errors
- [ ] Redirect loops
- [ ] Redirect chains > 3 hops
- [ ] 302 (temporary) where 301 (permanent) should be used

### Warnings
- [ ] HTTP → HTTPS redirect chain (http→https→www→final = 3 hops)
- [ ] Internal links pointing to redirected URLs
- [ ] Redirect target returns non-200
- [ ] Meta refresh redirects (not proper 301)
- [ ] JavaScript redirects (window.location, not crawlable)

---

## 10. Robots & Directives (10 checks)

### Errors
- [ ] `<meta robots>` outside `<head>`
- [ ] Robots.txt blocks important pages
- [ ] Robots.txt blocks CSS/JS/images needed for rendering

### Warnings
- [ ] Noindex on pages that should be indexed
- [ ] Nofollow on internal pages
- [ ] robots="none" (equivalent to noindex+nofollow)
- [ ] X-Robots-Tag in HTTP headers conflicting with meta robots
- [ ] Missing robots.txt
- [ ] Robots.txt has leftover WordPress rules (/wp-admin/, /wp-includes/)
- [ ] Robots.txt missing Sitemap directive

---

## 11. XML Sitemap (6 checks)

### Errors
- [ ] Sitemap contains URLs returning non-200
- [ ] Sitemap contains noindexed URLs
- [ ] Sitemap over 50,000 URLs or 50MB

### Warnings
- [ ] Indexable pages missing from sitemap
- [ ] Sitemap contains redirected URLs
- [ ] Sitemap not referenced in robots.txt

---

## 12. Security & HTTPS (14 checks)

### Errors
- [ ] Pages served over HTTP (not HTTPS)
- [ ] Mixed content (HTTPS page loading HTTP resources)
- [ ] Form action URL is HTTP
- [ ] SSL certificate expired or expiring within 30 days

### Warnings
- [ ] Missing HSTS header (Strict-Transport-Security)
- [ ] HSTS not preload-eligible
- [ ] Missing Content-Security-Policy header
- [ ] Missing X-Content-Type-Options header
- [ ] Missing X-Frame-Options header
- [ ] Missing Referrer-Policy header
- [ ] Unsafe cross-origin links (target="_blank" without rel="noopener")
- [ ] Protocol-relative resource URLs (//example.com)
- [ ] Incomplete certificate chain
- [ ] TLS 1.0/1.1 still enabled (outdated)

---

## 13. Structured Data / Schema (10 checks)

### Errors
- [ ] JSON-LD parse errors (malformed JSON)
- [ ] Schema.org validation errors (wrong types/properties)
- [ ] Google Rich Results validation errors

### Warnings
- [ ] Missing structured data entirely
- [ ] Missing recommended properties (e.g., LocalBusiness without geo, openingHours)
- [ ] Schema-HTML mismatch (schema says rating 4.8, page shows 4.5)
- [ ] Conflicting schemas (two Organization schemas with different data)
- [ ] Breadcrumb schema doesn't match visible breadcrumbs
- [ ] Deprecated schema types (FAQ on non-authoritative sites)
- [ ] Self-referencing @id/url mismatches

---

## 14. Open Graph & Social Tags (8 checks)

### Errors
- [ ] Missing og:title
- [ ] Missing og:description
- [ ] Missing og:image (no social preview)

### Warnings
- [ ] og:url points to old WordPress domain
- [ ] og:image URL broken or returns non-200
- [ ] og:image too small (< 1200x630 for optimal sharing)
- [ ] Missing twitter:card meta tag
- [ ] Missing og:type

---

## 15. Hreflang / Internationalization (12 checks)

### Errors
- [ ] Hreflang URLs return non-200
- [ ] Missing return links (bidirectional confirmation)
- [ ] Incorrect language/region codes
- [ ] Non-canonical return links
- [ ] Noindex on hreflang return pages
- [ ] Hreflang outside `<head>`
- [ ] Multiple entries for same language/region

### Warnings
- [ ] Missing self-reference hreflang
- [ ] Missing x-default
- [ ] Hreflang not using canonical URL
- [ ] Unlinked hreflang URLs
- [ ] Inconsistent language confirmation links

---

## 16. JavaScript Rendering (16 checks)

### Errors
- [ ] Content only visible after JS execution (not in raw HTML)
- [ ] Noindex in raw HTML but not in rendered (or vice versa)
- [ ] Canonical mismatch between raw HTML and rendered DOM
- [ ] Pages using old AJAX crawling scheme (#!)

### Warnings
- [ ] Blocked JS/CSS resources (robots.txt)
- [ ] Links only discoverable via JavaScript (not in HTML source)
- [ ] Title only appears after JS rendering
- [ ] Meta description only appears after JS rendering
- [ ] H1 only appears after JS rendering
- [ ] Canonical only appears after JS rendering
- [ ] JavaScript console errors on page
- [ ] > 20% of visible text only appears after JS execution
- [ ] Page title updated/changed by JavaScript
- [ ] Meta description updated/changed by JavaScript
- [ ] H1 updated/changed by JavaScript
- [ ] Hydration mismatch (SSR vs client render differ)

---

## 17. Content Quality (11 checks)

### Warnings
- [ ] Thin content (< 300 words of unique body text)
- [ ] Exact duplicate pages (same content hash)
- [ ] Near-duplicate pages (> 70% similarity)
- [ ] Lorem ipsum placeholder text detected
- [ ] Low text-to-HTML ratio (< 10%)
- [ ] Spelling errors in critical elements (title, H1, meta description)

### Opportunities
- [ ] Readability score too difficult (Flesch-Kincaid < 30)
- [ ] No visible publish/modified date
- [ ] High boilerplate ratio (> 80% shared content across pages)
- [ ] Non-descriptive image alt text ("image", "IMG_2034.jpg", "photo")
- [ ] Content significantly thinner than competitor average

---

## 18. Core Web Vitals (9 checks)

### Errors (Poor)
- [ ] LCP > 4.0s
- [ ] CLS > 0.25
- [ ] INP > 500ms

### Warnings (Needs Improvement)
- [ ] LCP > 2.5s
- [ ] CLS > 0.1
- [ ] INP > 200ms
- [ ] TTFB > 800ms
- [ ] FCP > 1.8s
- [ ] TBT > 200ms

*For each: identify the specific element/resource causing the issue.*

---

## 19. Mobile UX (11 checks)

### Errors
- [ ] Missing viewport meta tag
- [ ] Content wider than viewport (horizontal scrolling)

### Warnings
- [ ] Tap targets too small (< 48x48 CSS pixels)
- [ ] Tap targets too close together (< 8px gap)
- [ ] Font size < 12px requiring pinch-zoom
- [ ] Content hidden on mobile via CSS display:none
- [ ] Intrusive interstitials / full-screen popups
- [ ] Mobile page speed significantly worse than desktop
- [ ] Touch-unfriendly navigation (hover-only menus)
- [ ] Mobile content differs from desktop (mobile-first indexing risk)
- [ ] Viewport zoom disabled (user-scalable=no)

---

## 20. Accessibility — SEO-Relevant (10 checks)

### Warnings
- [ ] Missing alt text on images (also in Images section — critical)
- [ ] Empty links (`<a>` with no text or aria-label)
- [ ] Missing form labels
- [ ] Insufficient color contrast ratio
- [ ] Missing `lang` attribute on `<html>`
- [ ] Duplicate element IDs
- [ ] Missing skip-to-content link
- [ ] Invalid ARIA roles/attributes
- [ ] Video without captions/transcript
- [ ] Non-keyboard-accessible interactive elements

*Full WCAG audit (83+ axe-core checks) available as optional deep scan.*

---

## 21. Performance & Resource Optimization (14 checks)

### Warnings
- [ ] Render-blocking CSS/JS in `<head>` without async/defer
- [ ] Unused CSS > 50% (coverage analysis)
- [ ] Unused JavaScript > 50%
- [ ] No gzip/brotli compression on text resources
- [ ] No Cache-Control headers on static assets
- [ ] Missing font-display: swap (FOIT risk)
- [ ] Loading unused font weights/styles
- [ ] DOM size > 1500 elements
- [ ] Third-party scripts adding > 250ms to load

### Opportunities
- [ ] Missing preconnect/preload for critical resources
- [ ] Missing dns-prefetch for third-party origins
- [ ] Critical CSS not inlined for above-fold
- [ ] Missing fetchpriority="high" on LCP resource
- [ ] Missing Speculation Rules for instant navigation

---

## 22. Cloudflare Pages Specific (12 checks)

### Errors
- [ ] `*.pages.dev` subdomain indexable (missing X-Robots-Tag: noindex)
- [ ] Custom 404 page returns 200 status (soft 404)
- [ ] _redirects file exceeds 2,000 static + 100 dynamic limit

### Warnings
- [ ] Trailing slash mismatch (Pages forces trailing slashes via 308)
- [ ] Preview deployments publicly accessible and indexable
- [ ] _headers rules overridden by _redirects (order conflict)
- [ ] Missing _headers file entirely
- [ ] Missing _redirects file entirely
- [ ] No Cache-Control headers for static assets in _headers
- [ ] Security headers not set in _headers
- [ ] No custom 404.html page
- [ ] Bulk Redirects not configured for overflow beyond _redirects limit

---

## 23. WP-to-Static Migration Specific (14 checks)

### Errors
- [ ] Canonical tags still pointing to old WordPress domain
- [ ] og:url still pointing to old WordPress domain
- [ ] og:image URLs pointing to old WordPress domain
- [ ] Internal links pointing to old WordPress domain
- [ ] JSON-LD schema URLs referencing old domain

### Warnings
- [ ] WordPress artifact URLs in HTML (/wp-json/, /wp-admin/, /wp-content/, /xmlrpc.php, /wp-login.php)
- [ ] Query parameter URLs from WordPress (?p=123, ?page_id=X)
- [ ] Missing redirect map from old WordPress URLs (SEO plugin redirects not exported)
- [ ] Missing XML sitemap (no generation step in pipeline)
- [ ] Missing robots.txt (no generation step in pipeline)
- [ ] Script stripping removed JSON-LD structured data
- [ ] Image srcset variants not downloaded (only src captured)
- [ ] CSS/JS files contain hardcoded old domain references
- [ ] Inline style background-image URLs pointing to old domain

---

## Implementation Phases

### Phase 1 — Core Scanner (P0 checks, ~95 checks)
Categories: Response Codes, URLs, Titles, Meta Descriptions, Headings, Canonicals, Links, Images, Redirects, Robots, Sitemap, CF Pages Specific, Migration Specific

**Engine:** Fast HTTP crawler + HTML parser (cheerio/node-html-parser)
**Speed target:** 50+ pages/second

### Phase 2 — Security & Rich Data (P1 checks, ~68 checks)
Categories: Security/HTTPS, Structured Data, OG/Social, JS Rendering, CWV, Mobile UX

**Engine:** Add Puppeteer for JS rendering + Lighthouse for CWV
**Speed target:** 5-10 pages/second (browser overhead)

### Phase 3 — Content & Quality (P2 checks, ~58 checks)
Categories: Hreflang, Content Quality, Accessibility, Performance

**Engine:** Add axe-core, readability scoring, near-duplicate detection
**Speed target:** 3-5 pages/second

### Phase 4 — Intelligence Layer
- Impact/priority scoring per issue (not just "error found" but "this affects X pages")
- Auto-fix capability for fixable issues
- Crawl comparison (diff between runs)
- Report generation

---

## Tech Stack (Recommended)

| Component | Tool | Why |
|-----------|------|-----|
| HTTP Crawling | `undici` or `got` | Fast, modern, handles redirects |
| HTML Parsing | `cheerio` | jQuery-like, fast, lightweight |
| JS Rendering | `puppeteer` | Already in use for visual-compare |
| CWV Measurement | `lighthouse` (Node API) or PSI API | Per-page CWV scores |
| Accessibility | `@axe-core/puppeteer` | Industry standard, runs in browser context |
| Schema Validation | Custom + Google Rich Results API | Validate against Google's actual requirements |
| Content Extraction | `@mozilla/readability` | Strip boilerplate, get main content |
| Duplicate Detection | `simhash` or `minhash` | Near-duplicate clustering |
| Sitemap Parsing | `fast-xml-parser` | Parse sitemap_index.xml and sub-sitemaps |
| Report Output | JSON + HTML | Machine-readable + human-readable |

---

## What This Beats Screaming Frog On

1. **Core Web Vitals** — SF has zero CWV measurement
2. **Schema validation** — SF detects presence only, not correctness
3. **Cloudflare Pages awareness** — SF knows nothing about _headers, _redirects, pages.dev
4. **Migration-aware** — checks for old domain references, WP artifacts, missing redirects
5. **Auto-fix capability** — SF only reports, never fixes
6. **Content quality** — thin content, duplicates, readability beyond simple word count
7. **Accessibility** — SF added basic axe-core, we can go deeper
8. **Mobile UX** — SF just switches user-agent, we test real viewport/tap targets
9. **Priority scoring** — SF lists everything equally, we score by impact
10. **Integrated pipeline** — runs as part of deploy workflow, not separate tool
