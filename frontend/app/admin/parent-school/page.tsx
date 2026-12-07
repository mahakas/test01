import type { Metadata } from "next";
import { AdminParentSchoolStandaloneBody } from "@/components/AdminParentSchoolPanel";

export const metadata: Metadata = {
  title: "مدیریت مدرسه والدین | درسیار",
  robots: { index: false, follow: false },
};

export default function AdminParentSchoolPage() {
  return <AdminParentSchoolStandaloneBody />;
}
