import { describe, expect, it } from "vitest";
import { ADMIN_TAB_KEYS } from "@/components/AdminSideNav";
import { ADMIN_TAB_METADATA } from "@/components/adminTabMetadata";

describe("admin tab heading metadata", () => {
  it("defines nonempty title and description for every registered tab", () => {
    expect(Object.keys(ADMIN_TAB_METADATA).sort()).toEqual([...ADMIN_TAB_KEYS].sort());
    for (const key of ADMIN_TAB_KEYS) {
      expect(ADMIN_TAB_METADATA[key].title, `${key} title`).toBeTruthy();
      expect(ADMIN_TAB_METADATA[key].description, `${key} description`).toBeTruthy();
    }
  });

  it("identifies the providers tab instead of inheriting appearance copy", () => {
    expect(ADMIN_TAB_METADATA.providers.title).toContain("ارائه‌دهنده");
    expect(ADMIN_TAB_METADATA.providers.title).not.toBe(ADMIN_TAB_METADATA.appearance.title);
    expect(ADMIN_TAB_METADATA.providers.description).toContain("مدل");
  });
});
