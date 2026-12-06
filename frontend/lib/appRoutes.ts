/**
 * Single source of truth for canonical `/app/*` user-panel routing and legacy
 * root-level redirects (Phase 2 — T2.1).
 *
 * Kept free of React/Next runtime imports so both `next.config.ts` and Vitest
 * can consume the exact same redirect contract.
 */

export type LegacyRouteRedirect = {
  source: string;
  destination: string;
  permanent: boolean;
};

export const USER_APP_ROOT = "/app";
export const PARENT_PORTAL_ROOT = "/app/parent";
export const ACCOUNT_ROOT = "/app/account";

export const LEGACY_USER_ROUTE_REDIRECTS: LegacyRouteRedirect[] = [
  { source: "/flashcards", destination: "/app/flashcards", permanent: false },
  { source: "/exams", destination: "/app/exams", permanent: false },
  { source: "/teacher", destination: "/app/teacher", permanent: false },
  { source: "/classes", destination: "/app/classes", permanent: false },
  { source: "/planner", destination: "/app/planner", permanent: false },
  { source: "/notifications", destination: "/app/notifications", permanent: false },
  { source: "/study/:bookId", destination: "/app/study/:bookId", permanent: false },
  { source: "/mastery", destination: "/app/mastery", permanent: false },
  { source: "/podcast", destination: "/app/podcast", permanent: false },
  { source: "/notebook", destination: "/app/notebook", permanent: false },
  { source: "/living-book", destination: "/app/living-book", permanent: false },
  { source: "/deep-solve", destination: "/app/deep-solve", permanent: false },
  { source: "/mistakes", destination: "/app/mistakes", permanent: false },
  { source: "/progress", destination: "/app/progress", permanent: false },
  { source: "/analytics", destination: "/app/analytics", permanent: false },
  { source: "/parent", destination: "/app/parent", permanent: false },
  { source: "/parent/:path*", destination: "/app/parent/:path*", permanent: false },
  { source: "/account", destination: "/app/account", permanent: false },
  { source: "/account/:path*", destination: "/app/account/:path*", permanent: false },
];
