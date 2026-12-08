"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  CheckCircle2,
  ClipboardList,
  Copy,
  GraduationCap,
  Plus,
  RefreshCw,
  UserMinus,
  Users,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import { buttonClass, cardClass } from "@/components/ui";

type Classroom = {
  id: string;
  title: string;
  description: string;
  subject_title: string | null;
  grade_number: number | null;
  book_id: number | null;
  book_title: string | null;
  join_code: string | null;
  is_active: boolean;
  is_archived: boolean;
  max_members: number;
  member_count: number;
  assignment_count: number;
};

type Member = {
  member_id: string;
  user_id: string;
  full_name: string;
  masked_phone: string | null;
  grade_level: number | null;
  joined_at: string | null;
};

type Assignment = {
  id: string;
  title: string;
  instructions_md: string;
  assignment_type: string;
  chapter_number: number | null;
  max_score: number;
  due_at: string | null;
  status: string;
  submission_count: number;
  graded_count: number;
};

type Submission = {
  id: string;
  student_id: string;
  student_name: string | null;
  student_phone_masked: string | null;
  content_md: string;
  status: string;
  score: number | null;
  feedback_fa: string | null;
  submitted_at: string | null;
};

type CollectiveReport = {
  summary: {
    active_students: number;
    assignments_count: number;
    submissions_count: number;
    submission_rate_pct: number;
    class_avg_out_of_20: number | null;
  };
  weak_skills: Array<{ skill_key: string; avg_p_know: number; student_count: number }>;
  students: Array<{
    student_id: string;
    full_name: string;
    submitted_count: number;
    graded_count: number;
    avg_score_out_of_20: number | null;
    avg_bkt_p_know: number | null;
  }>;
};

export default function TeacherWorkspace() {
  const { user, authReady, authFetch, openLoginModal } = useAppContext();
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [selectedRoomId, setSelectedRoomId] = useState<string | null>(null);
  const [subTab, setSubTab] = useState<"assignments" | "members" | "report">("assignments");
  const [members, setMembers] = useState<Member[]>([]);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [selectedAsgnId, setSelectedAsgnId] = useState<string | null>(null);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [report, setReport] = useState<CollectiveReport | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // Create classroom form
  const [roomTitle, setRoomTitle] = useState("");
  const [roomSubject, setRoomSubject] = useState("");
  const [roomGrade, setRoomGrade] = useState("10");

  // Create assignment form
  const [asgnTitle, setAsgnTitle] = useState("");
  const [asgnType, setAsgnType] = useState("homework");
  const [asgnInstructions, setAsgnInstructions] = useState("");
  const [asgnMaxScore, setAsgnMaxScore] = useState("20");

  // Grade draft state
  const [gradeDraft, setGradeDraft] = useState<Record<string, { score: string; feedback: string }>>({});

  const allowedRole = user && ["teacher", "admin", "super_admin"].includes(user.role);

  const loadRooms = useCallback(async () => {
    if (!allowedRole) return;
    setLoading(true);
    try {
      const res = await authFetch("/api/v1/teacher/me", { method: "GET" });
      if (res.ok) {
        const data = (await res.json()) as { classrooms?: Classroom[] };
        const list = data.classrooms ?? [];
        setClassrooms(list);
        setSelectedRoomId((prev) => (prev && list.some((r) => r.id === prev) ? prev : list[0]?.id ?? null));
      }
    } finally {
      setLoading(false);
    }
  }, [allowedRole, authFetch]);

  const loadRoomDetail = useCallback(
    async (roomId: string) => {
      if (!allowedRole) return;
      const [mRes, aRes, rRes] = await Promise.all([
        authFetch(`/api/v1/teacher/classrooms/${encodeURIComponent(roomId)}/members`, { method: "GET" }),
        authFetch(`/api/v1/teacher/classrooms/${encodeURIComponent(roomId)}/assignments`, { method: "GET" }),
        authFetch(`/api/v1/teacher/classrooms/${encodeURIComponent(roomId)}/report`, { method: "GET" }),
      ]);
      if (mRes.ok) setMembers(((await mRes.json()) as { items?: Member[] }).items ?? []);
      if (aRes.ok) setAssignments(((await aRes.json()) as { items?: Assignment[] }).items ?? []);
      if (rRes.ok) setReport((await rRes.json()) as CollectiveReport);
    },
    [allowedRole, authFetch],
  );

  useEffect(() => {
    if (!allowedRole) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadRooms();
    });
    return () => {
      cancelled = true;
    };
  }, [allowedRole, loadRooms]);

  useEffect(() => {
    if (!selectedRoomId || !allowedRole) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadRoomDetail(selectedRoomId);
    });
    return () => {
      cancelled = true;
    };
  }, [allowedRole, loadRoomDetail, selectedRoomId]);

  if (!authReady) return <div className={cardClass("account")}>در حال بررسی نشست…</div>;

  if (!user) {
    return (
      <div className={cardClass("account")} style={{ textAlign: "center", padding: 32 }}>
        <GraduationCap size={30} style={{ margin: "0 auto 12px" }} />
        <h1>پنل معلم درسیار</h1>
        <p style={{ opacity: 0.75, marginBottom: 16 }}>
          برای مدیریت کلاس‌ها، ارسال تکلیف و مشاهدهٔ کارنامهٔ جمعی وارد حساب معلم شوید.
        </p>
        <button type="button" className={buttonClass("primary")} onClick={() => openLoginModal()}>
          ورود به پنل معلم
        </button>
      </div>
    );
  }

  if (!allowedRole) {
    return (
      <div className={cardClass("account")} role="alert" style={{ display: "grid", gap: 12 }}>
        <h2>دسترسی ویژهٔ معلمان</h2>
        <p style={{ margin: 0 }}>
          این بخش ویژهٔ حساب‌های با نقش <strong>معلم (Teacher)</strong> است. دانش‌آموزان می‌توانند
          از بخش «کلاس‌های من» با کد عضویت به کلاس بپیوندند.
        </p>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Link href="/app/classes" className={buttonClass("primary")}>
            کلاس‌های من (دانش‌آموز)
          </Link>
          <Link href="/app" className={buttonClass("outline")}>
            بازگشت به فضای مطالعه
          </Link>
        </div>
      </div>
    );
  }

  const activeRoom = classrooms.find((r) => r.id === selectedRoomId) ?? null;

  const handleCreateRoom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!roomTitle.trim()) return;
    setBanner(null);
    const res = await authFetch("/api/v1/teacher/classrooms", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: roomTitle.trim(),
        subject_title: roomSubject.trim() || null,
        grade_number: roomGrade ? Number(roomGrade) : null,
      }),
    });
    if (res.ok) {
      const data = (await res.json()) as { classroom: Classroom };
      setRoomTitle("");
      setRoomSubject("");
      setBanner(`کلاس «${data.classroom.title}» با کد عضویت ${data.classroom.join_code} ساخته شد.`);
      setSelectedRoomId(data.classroom.id);
      void loadRooms();
    }
  };

  const handleRegenerateCode = async (roomId: string) => {
    const res = await authFetch(`/api/v1/teacher/classrooms/${encodeURIComponent(roomId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ regenerate_join_code: true }),
    });
    if (res.ok) {
      setBanner("کد عضویت جدید تولید شد؛ کد قبلی دیگر معتبر نیست.");
      void loadRooms();
    }
  };

  const handleRemoveMember = async (studentId: string) => {
    if (!selectedRoomId) return;
    const res = await authFetch(
      `/api/v1/teacher/classrooms/${encodeURIComponent(selectedRoomId)}/members/${encodeURIComponent(studentId)}`,
      { method: "DELETE" },
    );
    if (res.ok) {
      setBanner("دانش‌آموز از کلاس حذف شد.");
      void loadRoomDetail(selectedRoomId);
      void loadRooms();
    }
  };

  const handleCreateAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRoomId || !asgnTitle.trim()) return;
    setBanner(null);
    const res = await authFetch(
      `/api/v1/teacher/classrooms/${encodeURIComponent(selectedRoomId)}/assignments`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: asgnTitle.trim(),
          assignment_type: asgnType,
          instructions_md: asgnInstructions.trim(),
          max_score: Number(asgnMaxScore) || 20,
          status: "published",
        }),
      },
    );
    if (res.ok) {
      setAsgnTitle("");
      setAsgnInstructions("");
      setBanner("تکلیف منتشر شد و برای اعضای فعال کلاس اعلان ارسال گردید.");
      void loadRoomDetail(selectedRoomId);
      void loadRooms();
    }
  };

  const handleLoadSubmissions = async (asgnId: string) => {
    setSelectedAsgnId(asgnId);
    const res = await authFetch(`/api/v1/teacher/assignments/${encodeURIComponent(asgnId)}/submissions`, {
      method: "GET",
    });
    if (res.ok) {
      const data = (await res.json()) as { items?: Submission[] };
      setSubmissions(data.items ?? []);
    }
  };

  const handleGrade = async (subId: string) => {
    const draft = gradeDraft[subId];
    if (!draft || draft.score === "") return;
    const res = await authFetch(`/api/v1/teacher/submissions/${encodeURIComponent(subId)}/grade`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ score: Number(draft.score), feedback_fa: draft.feedback || null }),
    });
    if (res.ok && selectedAsgnId && selectedRoomId) {
      setBanner("نمره و بازخورد ثبت شد و اعلان آن برای دانش‌آموز ارسال گردید.");
      void handleLoadSubmissions(selectedAsgnId);
      void loadRoomDetail(selectedRoomId);
    }
  };

  const totalStudents = classrooms.reduce((acc, r) => acc + r.member_count, 0);
  const totalAssignments = classrooms.reduce((acc, r) => acc + r.assignment_count, 0);

  return (
    <div dir="rtl" style={{ display: "grid", gap: 16 }}>
      <section
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
          gap: 12,
        }}
      >
        <div className={cardClass("account")}>
          <div style={{ fontSize: 12, opacity: 0.7 }}>کلاس‌های فعال</div>
          <strong style={{ fontSize: 24 }}>{classrooms.length}</strong>
        </div>
        <div className={cardClass("account")}>
          <div style={{ fontSize: 12, opacity: 0.7 }}>مجموع دانش‌آموزان</div>
          <strong style={{ fontSize: 24 }}>{totalStudents}</strong>
        </div>
        <div className={cardClass("account")}>
          <div style={{ fontSize: 12, opacity: 0.7 }}>تکالیف و آزمون‌ها</div>
          <strong style={{ fontSize: 24 }}>{totalAssignments}</strong>
        </div>
      </section>

      {banner ? (
        <div
          role="status"
          style={{
            padding: "10px 14px",
            borderRadius: 10,
            background: "color-mix(in srgb, var(--color-success) 10%, transparent)",
            border: "1px solid rgba(22,163,74,0.3)",
            fontSize: 13,
          }}
        >
          {banner}
        </div>
      ) : null}

      <section className={cardClass("account")}>
        <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>ایجاد کلاس جدید</h2>
        <form onSubmit={(e) => void handleCreateRoom(e)} style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          <input
            value={roomTitle}
            onChange={(e) => setRoomTitle(e.target.value)}
            placeholder="عنوان کلاس (مثلاً ریاضی دهم — شعبه الف)"
            required
            style={{ flex: "2 1 220px", padding: "8px 12px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          />
          <input
            value={roomSubject}
            onChange={(e) => setRoomSubject(e.target.value)}
            placeholder="درس (اختیاری)"
            style={{ flex: "1 1 140px", padding: "8px 12px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          />
          <select
            aria-label="پایه تحصیلی"
            value={roomGrade}
            onChange={(e) => setRoomGrade(e.target.value)}
            style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          >
            {Array.from({ length: 12 }, (_, i) => i + 1).map((g) => (
              <option key={g} value={g}>
                پایه {g}
              </option>
            ))}
          </select>
          <button type="submit" className={buttonClass("primary")}>
            <Plus size={15} /> ساخت کلاس
          </button>
        </form>
      </section>

      {loading ? (
        <div className={cardClass("account")}>در حال بارگذاری کلاس‌ها…</div>
      ) : classrooms.length === 0 ? (
        <div className={cardClass("account")} style={{ textAlign: "center", padding: 28, opacity: 0.75 }}>
          هنوز کلاسی نساخته‌اید. از فرم بالا اولین کلاس خود را ایجاد کنید.
        </div>
      ) : (
        <div style={{ display: "grid", gap: 14 }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {classrooms.map((r) => (
              <button
                key={r.id}
                type="button"
                className={r.id === selectedRoomId ? buttonClass("primary") : buttonClass("outline")}
                onClick={() => {
                  setSelectedRoomId(r.id);
                  setSelectedAsgnId(null);
                  setSubmissions([]);
                }}
              >
                {r.title} ({r.member_count})
              </button>
            ))}
          </div>

          {activeRoom ? (
            <section className={cardClass("account")} style={{ display: "grid", gap: 14 }}>
              <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 12 }}>
                <div>
                  <h2 style={{ margin: 0, fontSize: 18 }}>{activeRoom.title}</h2>
                  <div style={{ fontSize: 13, opacity: 0.75 }}>
                    {activeRoom.subject_title ? `${activeRoom.subject_title} · ` : ""}
                    {activeRoom.grade_number ? `پایه ${activeRoom.grade_number}` : "همه پایه‌ها"}
                  </div>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
                  <span
                    style={{
                      padding: "6px 12px",
                      borderRadius: 8,
                      background: "color-mix(in srgb, var(--color-info) 10%, transparent)",
                      fontFamily: "monospace",
                      fontWeight: 700,
                      letterSpacing: 1,
                    }}
                    dir="ltr"
                  >
                    {activeRoom.join_code}
                  </span>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    onClick={() => {
                      if (activeRoom.join_code) void navigator.clipboard?.writeText(activeRoom.join_code);
                      setBanner("کد عضویت کپی شد.");
                    }}
                  >
                    <Copy size={14} /> کپی کد
                  </button>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    onClick={() => void handleRegenerateCode(activeRoom.id)}
                  >
                    <RefreshCw size={14} /> کد جدید
                  </button>
                </div>
              </div>

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", borderBottom: "1px solid rgba(0,0,0,0.08)", paddingBottom: 10 }}>
                <button
                  type="button"
                  className={subTab === "assignments" ? buttonClass("primary") : buttonClass("outline")}
                  onClick={() => setSubTab("assignments")}
                >
                  <ClipboardList size={14} /> تکالیف و تصحیح ({assignments.length})
                </button>
                <button
                  type="button"
                  className={subTab === "members" ? buttonClass("primary") : buttonClass("outline")}
                  onClick={() => setSubTab("members")}
                >
                  <Users size={14} /> دانش‌آموزان ({members.length})
                </button>
                <button
                  type="button"
                  className={subTab === "report" ? buttonClass("primary") : buttonClass("outline")}
                  onClick={() => setSubTab("report")}
                >
                  <BarChart3 size={14} /> کارنامهٔ جمعی و BKT
                </button>
              </div>

              {subTab === "assignments" ? (
                <div style={{ display: "grid", gap: 14 }}>
                  <form onSubmit={(e) => void handleCreateAssignment(e)} style={{ display: "grid", gap: 8 }}>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                      <input
                        value={asgnTitle}
                        onChange={(e) => setAsgnTitle(e.target.value)}
                        placeholder="عنوان تکلیف یا آزمون کلاسی…"
                        required
                        style={{ flex: "2 1 220px", padding: "8px 12px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                      />
                      <select
                        value={asgnType}
                        onChange={(e) => setAsgnType(e.target.value)}
                        style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                      >
                        <option value="homework">تکلیف تشریحی</option>
                        <option value="quiz">آزمون کلاسی</option>
                        <option value="reading">مطالعه</option>
                        <option value="project">پروژه</option>
                      </select>
                      <input
                        type="number"
                        step="0.5"
                        min={1}
                        max={100}
                        value={asgnMaxScore}
                        onChange={(e) => setAsgnMaxScore(e.target.value)}
                        aria-label="سقف نمره"
                        style={{ width: 90, padding: "8px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                      />
                    </div>
                    <textarea
                      rows={2}
                      value={asgnInstructions}
                      onChange={(e) => setAsgnInstructions(e.target.value)}
                      placeholder="شرح و دستورالعمل تکلیف…"
                      style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                    />
                    <div>
                      <button type="submit" className={buttonClass("primary")}>
                        <Plus size={14} /> انتشار تکلیف
                      </button>
                    </div>
                  </form>

                  {assignments.length === 0 ? (
                    <p style={{ opacity: 0.7 }}>هنوز تکلیفی برای این کلاس ثبت نشده است.</p>
                  ) : (
                    assignments.map((a) => (
                      <div
                        key={a.id}
                        style={{
                          padding: 12,
                          borderRadius: 10,
                          border: "1px solid rgba(0,0,0,0.1)",
                          display: "grid",
                          gap: 8,
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                          <div>
                            <strong>{a.title}</strong> ·{" "}
                            <span style={{ fontSize: 12, opacity: 0.75 }}>
                              سقف {a.max_score} · {a.submission_count} ارسال ({a.graded_count} تصحیح‌شده)
                            </span>
                          </div>
                          <button
                            type="button"
                            className={buttonClass("outline")}
                            onClick={() => void handleLoadSubmissions(a.id)}
                          >
                            مشاهدهٔ پاسخ‌ها و نمره‌دهی
                          </button>
                        </div>
                        {selectedAsgnId === a.id ? (
                          <div style={{ display: "grid", gap: 8, paddingTop: 8, borderTop: "1px dashed rgba(0,0,0,0.12)" }}>
                            {submissions.length === 0 ? (
                              <div style={{ fontSize: 12.5, opacity: 0.7 }}>هنوز پاسخی ارسال نشده است.</div>
                            ) : (
                              submissions.map((sub) => {
                                const draft = gradeDraft[sub.id] ?? {
                                  score: sub.score !== null ? String(sub.score) : "",
                                  feedback: sub.feedback_fa ?? "",
                                };
                                return (
                                  <div
                                    key={sub.id}
                                    style={{
                                      padding: 10,
                                      borderRadius: 8,
                                      background: "rgba(0,0,0,0.03)",
                                      display: "grid",
                                      gap: 6,
                                    }}
                                  >
                                    <div style={{ fontSize: 13 }}>
                                      <strong>{sub.student_name ?? "دانش‌آموز"}</strong>{" "}
                                      {sub.status === "graded" ? (
                                        <span style={{ color: "var(--color-success)", fontSize: 12 }}>
                                          <CheckCircle2 size={13} style={{ display: "inline" }} /> نمره: {sub.score}/{a.max_score}
                                        </span>
                                      ) : null}
                                    </div>
                                    <div style={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{sub.content_md}</div>
                                    <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                                      <input
                                        type="number"
                                        step="0.25"
                                        min={0}
                                        max={a.max_score}
                                        placeholder="نمره"
                                        value={draft.score}
                                        onChange={(e) =>
                                          setGradeDraft((prev) => ({
                                            ...prev,
                                            [sub.id]: { ...draft, score: e.target.value },
                                          }))
                                        }
                                        style={{ width: 90, padding: "5px 8px", borderRadius: 6, border: "1px solid rgba(0,0,0,0.2)" }}
                                      />
                                      <input
                                        type="text"
                                        placeholder="بازخورد معلم…"
                                        value={draft.feedback}
                                        onChange={(e) =>
                                          setGradeDraft((prev) => ({
                                            ...prev,
                                            [sub.id]: { ...draft, feedback: e.target.value },
                                          }))
                                        }
                                        style={{ flex: 1, minWidth: 160, padding: "5px 8px", borderRadius: 6, border: "1px solid rgba(0,0,0,0.2)" }}
                                      />
                                      <button
                                        type="button"
                                        className={buttonClass("primary")}
                                        onClick={() => void handleGrade(sub.id)}
                                      >
                                        ثبت نمره
                                      </button>
                                    </div>
                                  </div>
                                );
                              })
                            )}
                          </div>
                        ) : null}
                      </div>
                    ))
                  )}
                </div>
              ) : subTab === "members" ? (
                <div style={{ display: "grid", gap: 8 }}>
                  {members.length === 0 ? (
                    <p style={{ opacity: 0.7 }}>
                      هنوز دانش‌آموزی عضو نشده است. کد <strong>{activeRoom.join_code}</strong> را در اختیار دانش‌آموزان قرار دهید.
                    </p>
                  ) : (
                    members.map((m) => (
                      <div
                        key={m.member_id}
                        style={{
                          padding: "8px 12px",
                          borderRadius: 8,
                          border: "1px solid rgba(0,0,0,0.08)",
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                        }}
                      >
                        <span>
                          <strong>{m.full_name}</strong> · <span dir="ltr">{m.masked_phone}</span>
                        </span>
                        <button
                          type="button"
                          className={buttonClass("outline")}
                          onClick={() => void handleRemoveMember(m.user_id)}
                        >
                          <UserMinus size={14} /> حذف
                        </button>
                      </div>
                    ))
                  )}
                </div>
              ) : report ? (
                <div style={{ display: "grid", gap: 14 }}>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
                    <div style={{ padding: 12, borderRadius: 10, background: "color-mix(in srgb, var(--color-info) 8%, transparent)" }}>
                      <div style={{ fontSize: 12, opacity: 0.75 }}>میانگین کلاس (از ۲۰)</div>
                      <strong style={{ fontSize: 22 }}>
                        {report.summary.class_avg_out_of_20 ?? "—"}
                      </strong>
                    </div>
                    <div style={{ padding: 12, borderRadius: 10, background: "color-mix(in srgb, var(--color-success) 8%, transparent)" }}>
                      <div style={{ fontSize: 12, opacity: 0.75 }}>نرخ تحویل تکالیف</div>
                      <strong style={{ fontSize: 22 }}>{report.summary.submission_rate_pct}٪</strong>
                    </div>
                    <div style={{ padding: 12, borderRadius: 10, background: "rgba(124,58,237,0.08)" }}>
                      <div style={{ fontSize: 12, opacity: 0.75 }}>پاسخ‌های ثبت‌شده</div>
                      <strong style={{ fontSize: 22 }}>{report.summary.submissions_count}</strong>
                    </div>
                  </div>

                  {report.weak_skills.length > 0 ? (
                    <div>
                      <h3 style={{ margin: "0 0 8px", fontSize: 14 }}>نقاط ضعف جمعی کلاس (BKT)</h3>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                        {report.weak_skills.map((sk) => (
                          <span
                            key={sk.skill_key}
                            style={{
                              padding: "4px 10px",
                              borderRadius: 999,
                              fontSize: 12,
                              background: sk.avg_p_know < 0.5 ? "color-mix(in srgb, var(--color-danger) 12%, transparent)" : "color-mix(in srgb, var(--color-warning) 14%, transparent)",
                            }}
                          >
                            {sk.skill_key}: {Math.round(sk.avg_p_know * 100)}٪ ({sk.student_count} نفر)
                          </span>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  <div style={{ overflowX: "auto" }}>
                    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                      <thead>
                        <tr style={{ textAlign: "right", borderBottom: "1px solid rgba(0,0,0,0.12)" }}>
                          <th style={{ padding: 8 }}>دانش‌آموز</th>
                          <th style={{ padding: 8 }}>ارسالی</th>
                          <th style={{ padding: 8 }}>تصحیح‌شده</th>
                          <th style={{ padding: 8 }}>میانگین (از ۲۰)</th>
                          <th style={{ padding: 8 }}>تسلط BKT</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.students.map((st) => (
                          <tr key={st.student_id} style={{ borderBottom: "1px solid rgba(0,0,0,0.06)" }}>
                            <td style={{ padding: 8 }}>{st.full_name}</td>
                            <td style={{ padding: 8 }}>{st.submitted_count}</td>
                            <td style={{ padding: 8 }}>{st.graded_count}</td>
                            <td style={{ padding: 8 }}>{st.avg_score_out_of_20 ?? "—"}</td>
                            <td style={{ padding: 8 }}>
                              {st.avg_bkt_p_know !== null ? `${Math.round(st.avg_bkt_p_know * 100)}٪` : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </section>
          ) : null}
        </div>
      )}
    </div>
  );
}
