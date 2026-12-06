"use client";

import AccountShell from "@/components/AccountShell";
import LearningProgressWorkspace from "@/components/LearningProgressWorkspace";

export default function LearningProgressPage() {
  return (
    <AccountShell
      title="پیشرفت آموزشی من"
      subtitle="نمای مبتنی بر شواهد: چه اهدافی در ساختار کتاب تعریف شده، برای کدام‌ها شاهد واقعی ثبت شده و پوشش شواهد کجاست. «شاهد ثبت‌شده» معادل «تسلط» نیست."
    >
      <LearningProgressWorkspace />
    </AccountShell>
  );
}
