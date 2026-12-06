import { NextResponse, type NextRequest } from "next/server";

/** Old role views (`/?sicht=…`, removed in v2) and the page that now answers their question. */
export const LEGACY_VIEWS: Record<string, string> = {
  uebersicht: "/",
  projektierer: "/wind",
  gutachter: "/daten",
  bank: "/",
  betrieb: "/betrieb",
};

/** Target of an old `/?sicht=…` link, or null. Only the start page ever had views. */
export function legacyTarget(pathname: string, sicht: string | null): string | null {
  if (pathname !== "/" || sicht === null) return null;
  return Object.hasOwn(LEGACY_VIEWS, sicht) ? LEGACY_VIEWS[sicht]! : "/";
}

/**
 * Per-request CSP nonce. Next.js reads the nonce from the request's CSP header and adds it to
 * its own inline scripts. No third-party origins are allowed; fonts are self-hosted by next/font.
 * Inline style attributes (chart geometry) are allowed via style-src-attr only.
 */
export function proxy(request: NextRequest) {
  const target = legacyTarget(request.nextUrl.pathname, request.nextUrl.searchParams.get("sicht"));
  if (target !== null) {
    const url = request.nextUrl.clone();
    url.pathname = target;
    url.searchParams.delete("sicht");
    return NextResponse.redirect(url, 308);
  }

  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const dev = process.env.NODE_ENV === "development";
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' 'nonce-${nonce}'${dev ? " 'unsafe-inline'" : ""}`,
    "style-src-attr 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    `connect-src 'self'${dev ? " ws:" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: [
    {
      source: "/((?!_next/static|_next/image|icon.svg|health).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
