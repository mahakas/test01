"use client";

import AccountShell from "@/components/AccountShell";
import LearningAnalyticsWorkspace from "@/components/LearningAnalyticsWorkspace";

export default function LearningAnalyticsPage() {
  return (
    <AccountShell
      title="تحلیل یادگیری"
      subtitle="نمای داده‌محورِ فعالیت شخصی شما: مرور فلش‌کارت‌ها، آزمون‌های ثبت‌شده و روزهای فعال، بر پایهٔ دفتر رویدادهای یادگیری."
    >
      <LearningAnalyticsWorkspace />
    </AccountShell>
  );
}
