"use client";

import AccountShell from "@/components/AccountShell";
import StudentClassesWorkspace from "@/components/StudentClassesWorkspace";

export default function StudentClassesPage() {
  return (
    <AccountShell
      title="کلاس‌های من"
      subtitle="عضویت در کلاس‌های معلم با کد دعوت، مشاهدهٔ تکالیف، ارسال پاسخ و دریافت بازخورد."
    >
      <StudentClassesWorkspace />
    </AccountShell>
  );
}
