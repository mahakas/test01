"use client";

import AdminBookQaQueueCard from "@/components/admin/AdminBookQaQueueCard";
import AdminBookReviewSection from "@/components/admin/AdminBookReviewSection";
import AdminBookStatusCard from "@/components/admin/AdminBookStatusCard";
import AdminBookUploadCard from "@/components/admin/AdminBookUploadCard";
import { useAdminBooksState, type PendingBookJump } from "@/components/admin/useAdminBooksState";

export default function AdminBooksWorkspace({
  activeToken,
  onUnauthorized,
  diffMarkersEnabled,
  codeFontSize,
  pendingJump,
  onClearPendingJump,
  onOverviewDirty,
}: {
  activeToken: string | null;
  onUnauthorized: () => void;
  diffMarkersEnabled: boolean;
  codeFontSize?: number;
  pendingJump: PendingBookJump;
  onClearPendingJump: () => void;
  onOverviewDirty: () => void;
}) {
  const state = useAdminBooksState({
    activeToken,
    onUnauthorized,
    diffMarkersEnabled,
    pendingJump,
    onClearPendingJump,
    onOverviewDirty,
  });

  return (
    <>
      <AdminBookQaQueueCard state={state} />
      <div className="admin-grid">
        <AdminBookUploadCard state={state} />
        <AdminBookStatusCard state={state} />
      </div>
      <AdminBookReviewSection state={state} codeFontSize={codeFontSize} />
    </>
  );
}
