"use client";

import AccountShell from "@/components/AccountShell";
import ExamsWorkspace from "@/components/ExamsWorkspace";

export default function ExamsPage() {
  return (
    <AccountShell
      title="آزمون جامع هوشمند"
      subtitle="آزمون‌های چهارگزینه‌ای، کوتاه‌پاسخ، تشریحی با روبریک مصوب، جای‌خالی و تطبیقی با ثبت خودکار شواهد تسلط (BKT)."
    >
      <ExamsWorkspace />
    </AccountShell>
  );
}
