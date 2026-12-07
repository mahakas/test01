import type { Metadata } from "next";
import ParentSchoolWorkspace from "@/components/ParentSchoolWorkspace";

export const metadata: Metadata = {
  title: "مدرسه والدین | درسیار",
  description:
    "دوره‌های آموزشی والدین، چک‌لیست‌های خانگی، آزمونک‌های تثبیت و مشاور هوشمند والدین درسیار.",
};

export default function ParentSchoolPage() {
  return <ParentSchoolWorkspace />;
}
