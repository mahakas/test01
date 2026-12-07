import type { Metadata } from "next";
import AdminCatalogVerificationPanel from "@/components/AdminCatalogVerificationPanel";

export const metadata: Metadata = {
  title: "راستی‌آزمایی و ورود رسمی کاتالوگ آموزشی | درسیار",
  robots: { index: false, follow: false },
};

export default function Page() {
  return <AdminCatalogVerificationPanel />;
}
