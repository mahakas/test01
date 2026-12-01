import type { Metadata } from "next";
import ImmersiveReaderPage from "@/components/ImmersiveReaderPage";

export const metadata: Metadata = {
  title: "مطالعهٔ غوطه‌ور | درسیار",
  robots: { index: false, follow: false },
};

export default async function StudyPage({
  params,
  searchParams,
}: {
  params: Promise<{ bookId: string }>;
  searchParams: Promise<{ page?: string }>;
}) {
  const { bookId } = await params;
  const { page } = await searchParams;
  const requested = page && /^\d+$/.test(page.trim()) ? Number(page.trim()) : null;
  return <ImmersiveReaderPage bookId={bookId} initialPage={requested} />;
}
