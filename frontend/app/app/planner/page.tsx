"use client";

import AccountShell from "@/components/AccountShell";
import PlannerWorkspace from "@/components/PlannerWorkspace";

export default function PlannerPage() {
  return (
    <AccountShell
      title="برنامه‌ریز مطالعهٔ هفتگی"
      subtitle="تولید و پیگیری برنامهٔ ۷روزه متصل به فلش‌کارت‌های FSRS، مهارت‌های BKT، بانک اشتباهات و تاریخ امتحانات."
    >
      <PlannerWorkspace />
    </AccountShell>
  );
}
