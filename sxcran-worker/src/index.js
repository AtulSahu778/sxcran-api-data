const BASE_URL = "https://sxcran.ac.in";
const GH_PAGES_API_BASE = "https://atulsahu778.github.io/sxcran-api-data/api";
const USER_AGENT = "Mozilla/5.0 (compatible; sxcran-worker-api/1.0)";
const UPSTREAM_TIMEOUT_MS = 15000;

const TTL = {
  TOP_NOTICES: 300, // 5 min
  LATEST_DOCS: 300, // 5 min
  OVERVIEW: 1200, // 20 min
  HOLIDAYS: 3600, // 1 hr
  FILE_PROXY: 86400, // 24 hr (notice IDs are immutable)
  GH_PROXY: 600, // 10 min (matches GitHub Pages max-age)
};

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

const GH_PROXY_ENDPOINTS = new Set([
  "question-bank",
  "syllabus",
  "faculty",
  "directory",
  "fees",
  "clubs",
]);

function decodeEntities(raw) {
  if (!raw) return "";
  return String(raw)
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&#x([0-9a-f]+);/gi, (_, hex) => String.fromCodePoint(Number.parseInt(hex, 16)))
    .replace(/&#(\d+);/g, (_, dec) => String.fromCodePoint(Number.parseInt(dec, 10)));
}

function stripHtml(raw) {
  if (!raw) return "";
  return decodeEntities(String(raw).replace(/<[^>]*>/g, " "))
    .replace(/\s+/g, " ")
    .trim();
}

function absUrl(href) {
  if (!href) return null;
  const trimmed = decodeEntities(href).trim();
  if (!trimmed) return null;
  if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
    return trimmed;
  }
  if (trimmed.startsWith("/")) {
    return `${BASE_URL}${trimmed}`;
  }
  return `${BASE_URL}/${trimmed}`;
}

function cacheControl(seconds) {
  return `public, max-age=${seconds}, s-maxage=${seconds}`;
}

function jsonResponse(data, { status = 200, headers = {}, isHead = false } = {}) {
  const body = isHead ? null : JSON.stringify(data);
  return new Response(body, {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
      ...headers,
    },
  });
}

async function fetchUpstream(url, init = {}) {
  const startedAt = Date.now();
  const headers = {
    "User-Agent": USER_AGENT,
    ...(init.headers || {}),
  };
  const response = await fetch(url, {
    ...init,
    headers,
    signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
  });
  const durationMs = Date.now() - startedAt;
  if (!response.ok) {
    console.error(
      JSON.stringify({
        message: "upstream request failed",
        url,
        upstream_status: response.status,
        duration_ms: durationMs,
      })
    );
    throw new Error(`Upstream returned HTTP ${response.status} for ${url}`);
  }
  console.log(
    JSON.stringify({
      message: "upstream fetch ok",
      url,
      upstream_status: response.status,
      duration_ms: durationMs,
    })
  );
  return response;
}

async function getCachedJson(origin, canonicalPath, ttlSeconds, fetcher, ctx) {
  const cacheKey = new Request(`${origin}${canonicalPath}`, { method: "GET" });
  const cache = caches.default;
  const cached = await cache.match(cacheKey);
  if (cached) {
    const data = await cached.json();
    return { data, cacheStatus: "HIT" };
  }

  const data = await fetcher();
  const toCache = jsonResponse(data, {
    headers: { "Cache-Control": cacheControl(ttlSeconds) },
  });
  ctx.waitUntil(cache.put(cacheKey, toCache));
  return { data, cacheStatus: "MISS" };
}

function normalizeNotice(row) {
  const id = row.id ?? null;
  const descHtml = row.nDescription || "";
  return {
    id,
    type: row.nType ?? null,
    date: row.approver_Date ?? null,
    description_text: stripHtml(descHtml),
    description_html: descHtml,
    filename: row.nFileName ?? null,
    department: row.department ?? null,
    download_url: id !== null ? `${BASE_URL}/Home/GetFile?id=${id}` : null,
    has_embedded_pdf: Boolean(row.files),
  };
}

function filterNotices(items, searchParams) {
  let out = items;
  const noticeType = searchParams.get("type");
  const search = searchParams.get("q");
  const limitRaw = searchParams.get("limit");

  if (noticeType) {
    const tLow = noticeType.toLowerCase();
    out = out.filter((item) => String(item.type || "").toLowerCase().includes(tLow));
  }
  if (search) {
    const sLow = search.toLowerCase();
    out = out.filter(
      (item) =>
        (item.description_text || "").toLowerCase().includes(sLow) ||
        (item.filename || "").toLowerCase().includes(sLow)
    );
  }
  if (limitRaw !== null) {
    const limit = Number.parseInt(limitRaw, 10);
    if (Number.isFinite(limit) && limit > 0) {
      out = out.slice(0, limit);
    }
  }
  return out;
}

function filterHolidays(items, searchParams) {
  let out = items;
  const year = searchParams.get("year");
  const month = searchParams.get("month");
  const search = searchParams.get("q");

  if (year) {
    out = out.filter((item) => String(item.year || "") === year.trim());
  }
  if (month) {
    const mLow = month.toLowerCase();
    out = out.filter((item) => String(item.month || "").toLowerCase().includes(mLow));
  }
  if (search) {
    const sLow = search.toLowerCase();
    out = out.filter(
      (item) =>
        String(item.occasion || "").toLowerCase().includes(sLow) ||
        String(item.month || "").toLowerCase().includes(sLow) ||
        String(item.date || "").toLowerCase().includes(sLow)
    );
  }
  return out;
}

function parseOverview(html) {
  const stats = [];
  const statsRe = /data-num="([^"]+)"[^>]*>[\s\S]*?<\/h2[^>]*>\s*<p[^>]*>([\s\S]*?)<\/p>/gi;
  let m;
  while ((m = statsRe.exec(html)) !== null) {
    stats.push({
      value: m[1].trim(),
      label: stripHtml(m[2]),
    });
  }

  const seenMarquee = new Set();
  const latestNotices = [];
  const marqueeRe = /<marquee[\s\S]*?<\/marquee>/gi;
  let mq;
  while ((mq = marqueeRe.exec(html)) !== null) {
    const linkRe = /<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/gi;
    let a;
    while ((a = linkRe.exec(mq[0])) !== null) {
      const title = stripHtml(a[2]);
      const url = absUrl(a[1]);
      if (!title || !url || seenMarquee.has(url)) continue;
      seenMarquee.add(url);
      latestNotices.push({ title, url });
    }
  }

  const routeSet = new Set();
  const routeRe = /href="(\/[A-Z][a-zA-Z]+\/[a-zA-Z0-9_]+[^"]*)"/g;
  let r;
  while ((r = routeRe.exec(html)) !== null) {
    routeSet.add(r[1]);
  }
  const routes = Array.from(routeSet).sort();

  const titleMatch = html.match(/<title>([\s\S]*?)<\/title>/i);

  return {
    source: `${BASE_URL}/`,
    fetched_at: new Date().toISOString(),
    title: titleMatch ? stripHtml(titleMatch[1]) : "St. Xavier's College, Ranchi",
    stats,
    latest_notices: latestNotices,
    routes_count: routes.length,
    routes,
  };
}

function parseAnnouncementDocs(html) {
  const docs = [];
  const seen = new Set();
  const re = /<a[^>]+href="([^"]*(?:\.pdf|\/doc\/)[^"]*)"[^>]*>([\s\S]*?)<\/a>/gi;
  let m;
  while ((m = re.exec(html)) !== null) {
    const rawHref = decodeEntities(m[1]).trim();
    const url = absUrl(rawHref);
    if (!url || seen.has(url)) continue;
    seen.add(url);
    const title = stripHtml(m[2]) || rawHref.split("/").pop() || rawHref;
    docs.push({ title, url, path: rawHref });
  }
  return docs;
}

async function fetchTopNotices() {
  const upstream = await fetchUpstream(`${BASE_URL}/Home/ShowTopNotice`, {
    method: "POST",
    headers: {
      "Content-Length": "0",
      Accept: "application/json",
    },
  });
  const payload = await upstream.json();
  const rawRows = Array.isArray(payload) ? payload : payload.data || [];
  const items = rawRows.map(normalizeNotice);
  return {
    source: `${BASE_URL}/Home/ShowTopNotice`,
    method: "POST",
    total_available: rawRows.length,
    count: items.length,
    items,
  };
}

async function fetchOverview() {
  const upstream = await fetchUpstream(`${BASE_URL}/`, {
    method: "GET",
    headers: { Accept: "text/html" },
  });
  const html = await upstream.text();
  return parseOverview(html);
}

async function fetchLatestDocs(origin, ctx) {
  // Fetch both HTML pages in parallel for 5-min freshness; also warm /api/overview cache
  const [overviewRes, annRes] = await Promise.all([
    fetchUpstream(`${BASE_URL}/`, {
      method: "GET",
      headers: { Accept: "text/html" },
    }),
    fetchUpstream(`${BASE_URL}/InformationCorner/Announcement`, {
      method: "GET",
      headers: { Accept: "text/html" },
    }),
  ]);
  const [homeHtml, annHtml] = await Promise.all([overviewRes.text(), annRes.text()]);
  const overview = parseOverview(homeHtml);
  const staticDocs = parseAnnouncementDocs(annHtml);

  const overviewCacheKey = new Request(`${origin}/api/overview`, { method: "GET" });
  ctx.waitUntil(
    caches.default.put(
      overviewCacheKey,
      jsonResponse(overview, { headers: { "Cache-Control": cacheControl(TTL.OVERVIEW) } })
    )
  );

  return {
    source: `${BASE_URL}/ & /InformationCorner/Announcement`,
    marquee_count: overview.latest_notices.length,
    static_docs_count: staticDocs.length,
    marquee_notices: overview.latest_notices,
    static_docs: staticDocs,
  };
}

async function fetchHolidays() {
  const upstream = await fetchUpstream(`${BASE_URL}/Home/ShowHolidayList`, {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  const payload = await upstream.json();
  const rawRows = Array.isArray(payload) ? payload : payload.data || [];
  const items = rawRows.map((r) => ({
    sn: r.sn ?? null,
    year: r.years ?? null,
    month: r.monthName ?? null,
    occasion: r.holidayFor ?? null,
    date: r.dates ?? null,
    days: r.days ?? null,
    no_of_days: r.noOfDays ?? null,
  }));
  return {
    source: `${BASE_URL}/Home/ShowHolidayList`,
    method: "GET",
    total_available: rawRows.length,
    count: items.length,
    items,
  };
}

async function handleFileProxy(fileId, origin, isHead, ctx) {
  if (!fileId || !/^\d+$/.test(fileId)) {
    return jsonResponse(
      { error: "Invalid or missing file id. Expected numeric id, e.g. /api/file?id=30361" },
      { status: 400, isHead }
    );
  }

  const cacheKey = new Request(`${origin}/api/file?id=${fileId}`, { method: "GET" });
  const cache = caches.default;
  const cached = await cache.match(cacheKey);
  if (cached) {
    const headers = new Headers(cached.headers);
    headers.set("X-Cache", "HIT");
    headers.set("X-Source", "live");
    return new Response(isHead ? null : cached.body, {
      status: cached.status,
      headers,
    });
  }

  const upstreamUrl = `${BASE_URL}/Home/GetFile?id=${fileId}`;
  const upstream = await fetchUpstream(upstreamUrl, {
    method: "GET",
    headers: { Accept: "application/pdf,*/*" },
  });

  const headers = new Headers({
    "Content-Type": upstream.headers.get("Content-Type") || "application/pdf",
    "Cache-Control": cacheControl(TTL.FILE_PROXY),
    "X-Cache": "MISS",
    "X-Source": "live",
    ...CORS_HEADERS,
  });
  const disposition = upstream.headers.get("Content-Disposition");
  headers.set("Content-Disposition", disposition || `inline; filename="notice-${fileId}.pdf"`);
  const contentLength = upstream.headers.get("Content-Length");
  if (contentLength) {
    headers.set("Content-Length", contentLength);
  }

  if (isHead) {
    return new Response(null, { status: upstream.status, headers });
  }

  const response = new Response(upstream.body, {
    status: upstream.status,
    headers,
  });
  ctx.waitUntil(cache.put(cacheKey, response.clone()));
  return response;
}

async function handleGhPagesProxy(slug, origin, isHead, ctx) {
  const canonicalUrl = `${origin}/api/${slug}.json`;
  const cacheKey = new Request(canonicalUrl, { method: "GET" });
  const cache = caches.default;
  const cached = await cache.match(cacheKey);
  if (cached) {
    const headers = new Headers(cached.headers);
    headers.set("X-Cache", "HIT");
    headers.set("X-Source", "github-pages");
    return new Response(isHead ? null : cached.body, {
      status: cached.status,
      headers,
    });
  }

  const upstreamUrl = `${GH_PAGES_API_BASE}/${slug}.json`;
  const upstream = await fetchUpstream(upstreamUrl, {
    method: "GET",
    headers: { Accept: "application/json" },
  });

  const headers = new Headers({
    "Content-Type": upstream.headers.get("Content-Type") || "application/json; charset=utf-8",
    "Cache-Control": cacheControl(TTL.GH_PROXY),
    "X-Cache": "MISS",
    "X-Source": "github-pages",
    ...CORS_HEADERS,
  });
  const contentLength = upstream.headers.get("Content-Length");
  if (contentLength) {
    headers.set("Content-Length", contentLength);
  }
  const lastModified = upstream.headers.get("Last-Modified");
  if (lastModified) {
    headers.set("Last-Modified", lastModified);
  }

  if (isHead) {
    return new Response(null, { status: upstream.status, headers });
  }

  const response = new Response(upstream.body, {
    status: upstream.status,
    headers,
  });
  ctx.waitUntil(cache.put(cacheKey, response.clone()));
  return response;
}

function getEndpointIndex() {
  return {
    service: "sxcran-api",
    live_endpoints: [
      {
        paths: ["/api/top-notices", "/api/top-notices.json"],
        cache_ttl_seconds: TTL.TOP_NOTICES,
        query_params: ["q", "type", "limit"],
      },
      {
        paths: ["/api/latest-docs", "/api/latest-docs.json"],
        cache_ttl_seconds: TTL.LATEST_DOCS,
      },
      {
        paths: ["/api/overview", "/api/overview.json"],
        cache_ttl_seconds: TTL.OVERVIEW,
      },
      {
        paths: ["/api/holidays", "/api/holidays.json"],
        cache_ttl_seconds: TTL.HOLIDAYS,
        query_params: ["year", "month", "q"],
      },
      {
        paths: ["/api/file?id=<id>", "/api/file/<id>"],
        cache_ttl_seconds: TTL.FILE_PROXY,
        description: "Streaming PDF proxy for sxcran.ac.in/Home/GetFile?id=<id>",
      },
    ],
    github_pages_passthrough: Array.from(GH_PROXY_ENDPOINTS).map((slug) => ({
      paths: [`/api/${slug}`, `/api/${slug}.json`],
      cache_ttl_seconds: TTL.GH_PROXY,
      upstream: `${GH_PAGES_API_BASE}/${slug}.json`,
    })),
    health: "/api/health",
    notes:
      "Full /Home/ShowNoticeEvents (~156 MB raw) and /Examination/ShowExam (~57 MB raw) embed base64 PDFs and are intentionally excluded from live Worker proxying.",
  };
}

export default {
  async fetch(request, _env, ctx) {
    const url = new URL(request.url);
    const isHead = request.method === "HEAD";

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    if (request.method !== "GET" && !isHead) {
      return jsonResponse({ error: "Method not allowed" }, { status: 405, isHead });
    }

    const pathname = url.pathname.length > 1 ? url.pathname.replace(/\/+$/, "") : "/";

    if (pathname === "/" || pathname === "/api") {
      return jsonResponse(getEndpointIndex(), { isHead });
    }

    if (pathname === "/api/health") {
      return jsonResponse(
        { ok: true, service: "sxcran-api", timestamp: new Date().toISOString() },
        { isHead }
      );
    }

    try {
      // Streaming PDF proxy: /api/file?id=30361 or /api/file/30361
      if (pathname === "/api/file") {
        return await handleFileProxy(url.searchParams.get("id"), url.origin, isHead, ctx);
      }
      if (pathname.startsWith("/api/file/")) {
        const fileId = pathname.slice("/api/file/".length);
        return await handleFileProxy(fileId, url.origin, isHead, ctx);
      }

      // Normalize /api/<slug> and /api/<slug>.json
      const match = pathname.match(/^\/api\/([a-z0-9-]+)(?:\.json)?$/);
      if (!match) {
        return jsonResponse(
          { error: "Not found", index: "/" },
          { status: 404, isHead }
        );
      }

      const slug = match[1];

      if (slug === "top-notices") {
        const { data, cacheStatus } = await getCachedJson(
          url.origin,
          "/api/top-notices",
          TTL.TOP_NOTICES,
          fetchTopNotices,
          ctx
        );
        const hasFilters =
          url.searchParams.has("q") ||
          url.searchParams.has("type") ||
          url.searchParams.has("limit");
        const body = hasFilters
          ? (() => {
              const filtered = filterNotices(data.items, url.searchParams);
              return { ...data, count: filtered.length, items: filtered };
            })()
          : data;
        return jsonResponse(body, {
          isHead,
          headers: {
            "Cache-Control": cacheControl(TTL.TOP_NOTICES),
            "X-Cache": cacheStatus,
            "X-Source": "live",
          },
        });
      }

      if (slug === "latest-docs") {
        const { data, cacheStatus } = await getCachedJson(
          url.origin,
          "/api/latest-docs",
          TTL.LATEST_DOCS,
          () => fetchLatestDocs(url.origin, ctx),
          ctx
        );
        return jsonResponse(data, {
          isHead,
          headers: {
            "Cache-Control": cacheControl(TTL.LATEST_DOCS),
            "X-Cache": cacheStatus,
            "X-Source": "live",
          },
        });
      }

      if (slug === "overview") {
        const { data, cacheStatus } = await getCachedJson(
          url.origin,
          "/api/overview",
          TTL.OVERVIEW,
          fetchOverview,
          ctx
        );
        return jsonResponse(data, {
          isHead,
          headers: {
            "Cache-Control": cacheControl(TTL.OVERVIEW),
            "X-Cache": cacheStatus,
            "X-Source": "live",
          },
        });
      }

      if (slug === "holidays") {
        const { data, cacheStatus } = await getCachedJson(
          url.origin,
          "/api/holidays",
          TTL.HOLIDAYS,
          fetchHolidays,
          ctx
        );
        const hasFilters =
          url.searchParams.has("year") ||
          url.searchParams.has("month") ||
          url.searchParams.has("q");
        const body = hasFilters
          ? (() => {
              const filtered = filterHolidays(data.items, url.searchParams);
              return { ...data, count: filtered.length, items: filtered };
            })()
          : data;
        return jsonResponse(body, {
          isHead,
          headers: {
            "Cache-Control": cacheControl(TTL.HOLIDAYS),
            "X-Cache": cacheStatus,
            "X-Source": "live",
          },
        });
      }

      if (GH_PROXY_ENDPOINTS.has(slug)) {
        return await handleGhPagesProxy(slug, url.origin, isHead, ctx);
      }

      return jsonResponse(
        { error: "Not found", index: "/" },
        { status: 404, isHead }
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : "Unknown error";
      console.error(
        JSON.stringify({
          message: "worker handler error",
          path: pathname,
          error: message,
        })
      );
      return jsonResponse(
        { error: "Upstream fetch failed", detail: message },
        { status: 502, isHead }
      );
    }
  },
};
