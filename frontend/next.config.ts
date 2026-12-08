import type { NextConfig } from "next";
import { LEGACY_USER_ROUTE_REDIRECTS } from "./lib/appRoutes";

const backendOrigin = process.env.BACKEND_ORIGIN ?? "http://127.0.0.1:8000";
const allowedDevOrigins = (process.env.NEXT_ALLOWED_DEV_ORIGINS ?? "")
  .split(",")
  .map((origin) => origin.trim())
  .filter(Boolean);

/**
 * Frame policy for the app shell.
 *
 * Production keeps `DENY` (clickjacking is the default risk). Hosted preview
 * environments (E2B / Codespaces) show the app inside an iframe on a different
 * origin, so they need the opposite: opt in with PREVIEW_FRAME_ANCESTORS, e.g.
 * `https://*.e2b.app https://*.github.dev`. Never set it on a production host.
 */
const previewFrameAncestors = (process.env.PREVIEW_FRAME_ANCESTORS ?? "")
  .split(/[\s,]+/)
  .map((origin) => origin.trim())
  .filter(Boolean);

/** Other preview services (e.g. the API preview on :8000) that may call this app. */
const previewCorsOrigin = (process.env.PREVIEW_CORS_ORIGIN ?? "").trim();

const nextConfig: NextConfig = {
  output: "standalone",
  ...(allowedDevOrigins.length > 0 ? { allowedDevOrigins } : {}),
  experimental: {
    // Leave room for multipart overhead; the backend enforces the 100 MiB cap.
    proxyClientMaxBodySize: "110mb",
    proxyTimeout: 120_000,
  },
  async headers() {
    const framePolicy =
      previewFrameAncestors.length > 0
        ? [
            // A permissive CSP frame-ancestors wins over X-Frame-Options in modern
            // browsers; SAMEORIGIN is kept as the legacy hint rather than DENY.
            {
              key: "Content-Security-Policy",
              value: `frame-ancestors 'self' ${previewFrameAncestors.join(" ")}`,
            },
            { key: "X-Frame-Options", value: "SAMEORIGIN" },
          ]
        : [
            // Default: nothing may frame the app (CSP wins; XFO for old browsers).
            { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
            { key: "X-Frame-Options", value: "DENY" },
          ];
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          ...framePolicy,
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=(self)" },
          { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
          // HSTS is only honored over HTTPS, so this is safe for local HTTP too.
          // No preload: it is effectively irreversible and needs an ops decision.
          { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
        ],
      },
      ...(previewCorsOrigin
        ? [
            {
              // The standalone API preview (:8000) is a different origin from the
              // app preview (:3000); browser calls between them need this.
              source: "/api/:path*",
              headers: [
                { key: "Access-Control-Allow-Origin", value: previewCorsOrigin },
                { key: "Access-Control-Allow-Credentials", value: "true" },
                { key: "Vary", value: "Origin" },
              ],
            },
          ]
        : []),
    ];
  },
  async redirects() {
    return LEGACY_USER_ROUTE_REDIRECTS;
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendOrigin}/api/:path*` }];
  },
};

export default nextConfig;
