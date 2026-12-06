"use client";

import AccountShell from "@/components/AccountShell";
import LivingBookWorkspace from "@/components/LivingBookWorkspace";

export default function LivingBookPage() {
  return (
    <AccountShell
      title="کتاب زندهٔ فصل"
      subtitle="یک فصل را انتخاب کن تا مفاهیم، فلش‌کارت‌ها و آزمون همان فصل، با ارجاع به صفحه‌های چاپی کتاب، آماده شود."
    >
      <LivingBookWorkspace />
    </AccountShell>
  );
}
