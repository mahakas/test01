"use client";

import AccountShell from "@/components/AccountShell";
import TeacherWorkspace from "@/components/TeacherWorkspace";

export default function TeacherPage() {
  return (
    <AccountShell
      title="پنل معلم"
      subtitle="مدیریت کلاس‌ها با کد عضویت اختصاصی، انتشار و تصحیح تکالیف و کارنامهٔ جمعی متصل به BKT."
    >
      <TeacherWorkspace />
    </AccountShell>
  );
}
