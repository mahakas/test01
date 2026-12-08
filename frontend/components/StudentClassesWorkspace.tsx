"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ClipboardList, KeyRound, Send, Users } from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import { buttonClass, cardClass } from "@/components/ui";

type JoinedRoom = {
  id: string;
  title: string;
  teacher_name: string | null;
  subject_title: string | null;
  grade_number: number | null;
  assignment_count: number;
};

type StudentAssignment = {
  id: string;
  title: string;
  instructions_md: string;
  assignment_type: string;
  max_score: number;
  status: string;
  my_submission?: {
    id: string;
    content_md: string;
    status: string;
    score: number | null;
    feedback_fa: string | null;
  };
};

export default function StudentClassesWorkspace() {
  const { user, authReady, authFetch, openLoginModal } = useAppContext();
  const [rooms, setRooms] = useState<JoinedRoom[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [assignments, setAssignments] = useState<StudentAssignment[]>([]);
  const [joinCode, setJoinCode] = useState("");
  const [draftByAsgn, setDraftByAsgn] = useState<Record<string, string>>({});
  const [banner, setBanner] = useState<string | null>(null);

  const loadRooms = useCallback(async () => {
    if (!user) return;
    const res = await authFetch("/api/v1/classes", { method: "GET" });
    if (res.ok) {
      const list = ((await res.json()) as { items?: JoinedRoom[] }).items ?? [];
      setRooms(list);
      setSelectedId((prev) => (prev && list.some((r) => r.id === prev) ? prev : list[0]?.id ?? null));
    }
  }, [authFetch, user]);

  const loadAssignments = useCallback(
    async (roomId: string) => {
      if (!user) return;
      const res = await authFetch(`/api/v1/classes/${encodeURIComponent(roomId)}/assignments`, {
        method: "GET",
      });
      if (res.ok) {
        setAssignments(((await res.json()) as { items?: StudentAssignment[] }).items ?? []);
      }
    },
    [authFetch, user],
  );

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadRooms();
    });
    return () => {
      cancelled = true;
    };
  }, [loadRooms, user]);

  useEffect(() => {
    if (!user || !selectedId) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadAssignments(selectedId);
    });
    return () => {
      cancelled = true;
    };
  }, [loadAssignments, selectedId, user]);

  if (!authReady) return <div className={cardClass("account")}>در حال بررسی نشست…</div>;
  if (!user) {
    return (
      <div className={cardClass("account")} style={{ textAlign: "center", padding: 32 }}>
        <Users size={28} style={{ margin: "0 auto 12px" }} />
        <h2>کلاس‌های من</h2>
        <button type="button" className={buttonClass("primary")} onClick={() => openLoginModal()}>
          ورود به حساب
        </button>
      </div>
    );
  }

  const handleJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!joinCode.trim()) return;
    setBanner(null);
    const res = await authFetch("/api/v1/classes/join", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ join_code: joinCode.trim() }),
    });
    const data = (await res.json().catch(() => ({}))) as { detail?: string; classroom?: JoinedRoom };
    if (!res.ok) {
      setBanner(data.detail ?? "کد عضویت معتبر نیست.");
      return;
    }
    setJoinCode("");
    setBanner(`با موفقیت به کلاس «${data.classroom?.title ?? ""}» پیوستید.`);
    if (data.classroom?.id) setSelectedId(data.classroom.id);
    void loadRooms();
  };

  const handleSubmit = async (asgnId: string) => {
    const content = (draftByAsgn[asgnId] ?? "").trim();
    if (!content) return;
    const res = await authFetch(`/api/v1/classes/assignments/${encodeURIComponent(asgnId)}/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content_md: content }),
    });
    if (res.ok && selectedId) {
      setBanner("پاسخ تکلیف با موفقیت برای معلم ارسال شد.");
      void loadAssignments(selectedId);
    }
  };

  return (
    <div dir="rtl" style={{ display: "grid", gap: 16 }}>
      <section className={cardClass("account")}>
        <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>عضویت در کلاس با کد دعوت معلم</h2>
        <form onSubmit={(e) => void handleJoin(e)} style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          <input
            value={joinCode}
            onChange={(e) => setJoinCode(e.target.value)}
            placeholder="مثلاً DR-A1B2C3"
            dir="ltr"
            required
            style={{ width: 200, padding: "8px 12px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          />
          <button type="submit" className={buttonClass("primary")}>
            <KeyRound size={14} /> پیوستن به کلاس
          </button>
        </form>
      </section>

      {banner ? (
        <div
          role="status"
          style={{
            padding: "10px 14px",
            borderRadius: 10,
            background: "color-mix(in srgb, var(--color-info) 10%, transparent)",
            border: "1px solid rgba(37,99,235,0.28)",
            fontSize: 13,
          }}
        >
          {banner}
        </div>
      ) : null}

      {rooms.length === 0 ? (
        <div className={cardClass("account")} style={{ textAlign: "center", padding: 28, opacity: 0.75 }}>
          هنوز در هیچ کلاسی عضو نشده‌اید.
        </div>
      ) : (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {rooms.map((r) => (
              <button
                key={r.id}
                type="button"
                className={r.id === selectedId ? buttonClass("primary") : buttonClass("outline")}
                onClick={() => setSelectedId(r.id)}
              >
                {r.title} {r.teacher_name ? `— ${r.teacher_name}` : ""}
              </button>
            ))}
          </div>

          <section style={{ display: "grid", gap: 12 }}>
            {assignments.length === 0 ? (
              <div className={cardClass("account")} style={{ opacity: 0.75 }}>
                <ClipboardList size={16} style={{ display: "inline" }} /> هنوز تکلیفی در این کلاس منتشر نشده است.
              </div>
            ) : (
              assignments.map((a) => {
                const sub = a.my_submission;
                return (
                  <article key={a.id} className={cardClass("account")} style={{ display: "grid", gap: 8 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                      <strong>{a.title}</strong>
                      <span style={{ fontSize: 12, opacity: 0.75 }}>سقف نمره: {a.max_score}</span>
                    </div>
                    {a.instructions_md ? (
                      <p style={{ margin: 0, fontSize: 13.5, whiteSpace: "pre-wrap" }}>{a.instructions_md}</p>
                    ) : null}
                    {sub?.status === "graded" ? (
                      <div style={{ padding: 10, borderRadius: 8, background: "color-mix(in srgb, var(--color-success) 10%, transparent)", fontSize: 13 }}>
                        <CheckCircle2 size={14} style={{ display: "inline" }} />{" "}
                        <strong>
                          نمره: {sub.score} از {a.max_score}
                        </strong>
                        {sub.feedback_fa ? <div>بازخورد معلم: {sub.feedback_fa}</div> : null}
                      </div>
                    ) : (
                      <div style={{ display: "grid", gap: 6 }}>
                        <textarea
                          rows={3}
                          placeholder="پاسخ خود را بنویسید…"
                          value={draftByAsgn[a.id] ?? sub?.content_md ?? ""}
                          onChange={(e) =>
                            setDraftByAsgn((prev) => ({ ...prev, [a.id]: e.target.value }))
                          }
                          style={{ padding: 8, borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                        />
                        <div>
                          <button
                            type="button"
                            className={buttonClass("primary")}
                            onClick={() => void handleSubmit(a.id)}
                          >
                            <Send size={14} /> {sub ? "به‌روزرسانی پاسخ" : "ارسال پاسخ"}
                          </button>
                        </div>
                      </div>
                    )}
                  </article>
                );
              })
            )}
          </section>
        </>
      )}
    </div>
  );
}
