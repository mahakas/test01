"use client";

import { useEffect, type ReactNode } from "react";

import {
  ADMIN_PREFERENCES_STORAGE_KEY,
  applyPreferencesToDocument,
  normalizePreferencesClient,
} from "@/lib/preferences";

/**
 * Applies the admin appearance preferences (cached by the admin panel's own
 * appearance controls) to standalone admin sub-apps (/admin/education,
 * /admin/roles, /admin/providers, /admin/observability) that render outside the
 * main admin shell. Without it those pages ignored light/dark preferences
 * entirely (found by visual QA: no data-theme attribute at all).
 */
export default function AdminThemeBoot({ children }: { children: ReactNode }) {
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(ADMIN_PREFERENCES_STORAGE_KEY);
      const prefs = raw
        ? normalizePreferencesClient(JSON.parse(raw) as Partial<Parameters<typeof normalizePreferencesClient>[0]>)
        : null;
      if (prefs) {
        applyPreferencesToDocument(
          prefs,
          window.matchMedia("(prefers-color-scheme: dark)").matches
        );
      }
    } catch {
      /* ignore storage restrictions */
    }
  }, []);

  return <>{children}</>;
}
