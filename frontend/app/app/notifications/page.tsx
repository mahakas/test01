"use client";

import AccountShell from "@/components/AccountShell";
import NotificationsWorkspace from "@/components/NotificationsWorkspace";

export default function NotificationsPage() {
  return (
    <AccountShell
      title="مرکز اعلان‌ها"
      subtitle="صندوق پیام‌های درون‌برنامه، وضعیت ارسال ایمیل/پیامک و تأیید دوطرفهٔ اتصال والدین."
    >
      <NotificationsWorkspace />
    </AccountShell>
  );
}
