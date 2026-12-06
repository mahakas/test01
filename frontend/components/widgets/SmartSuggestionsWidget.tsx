"use client";

import Link from "next/link";
import { Flame, Mic, PlayCircle, Sparkles } from "lucide-react";
import type { SmartSuggestionsWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: SmartSuggestionsWidgetData;
  onContinueChat: (chatId: string) => void;
  onContinueExam: (examId: string) => void;
  onStart: () => void;
};

export default function SmartSuggestionsWidget({
  lang,
  data,
  onContinueChat,
  onContinueExam,
  onStart,
}: Props) {
  const en = lang === "en";
  const streakDays = data.streak?.current_days ?? 0;
  const active7 = data.streak?.active_last_7_days ?? 0;

  return (
    <div className="widget-smart">
      {/* Real consecutive-day streak strictly from learning_events — never fabricated */}
      <div className="widget-streak-strip">
        <Flame size={16} />
        {streakDays > 0 ? (
          <span>
            {en
              ? `${formatNumber(streakDays, lang)}-day study streak (${formatNumber(active7, lang)} of last 7 days active)`
              : `${formatNumber(streakDays, lang)} روز فعالیت متوالی (${formatNumber(active7, lang)} روز در هفتهٔ اخیر)`}
          </span>
        ) : (
          <span>
            {en
              ? "No study activity recorded yet — start one lesson today to begin tracking."
              : "هنوز فعالیت پیوسته‌ای ثبت نشده است؛ با اولین مطالعهٔ امروز ثبت می‌شود."}
          </span>
        )}
      </div>

      <div className="widget-smart-cols">
        <div className="widget-smart-col">
          <div className="widget-subhead">
            <Sparkles size={13} />
            <span>{en ? "Next recommended steps" : "پیشنهاد گام بعدی"}</span>
          </div>
          {data.suggestions.length > 0 ? (
            <div className="home-plan-list">
              {data.suggestions.map((s, i) => {
                const label = en ? s.label_en : s.label_fa;
                if (s.action === "continue_exam" && s.target_id) {
                  return (
                    <button
                      key={`${s.kind}-${i}`}
                      type="button"
                      className="home-plan-chip"
                      onClick={() => onContinueExam(s.target_id!)}
                    >
                      <PlayCircle size={14} />
                      {label}
                    </button>
                  );
                }
                if (s.action === "continue_chat" && s.target_id) {
                  return (
                    <button
                      key={`${s.kind}-${i}`}
                      type="button"
                      className="home-plan-chip"
                      onClick={() => onContinueChat(s.target_id!)}
                    >
                      <PlayCircle size={14} />
                      {label}
                    </button>
                  );
                }
                return (
                  <Link key={`${s.kind}-${i}`} href={s.href || "/app"} className="home-plan-chip">
                    <Sparkles size={14} />
                    {label}
                  </Link>
                );
              })}
            </div>
          ) : (
            <div className="home-empty">
              <p className="home-note">
                {en
                  ? "Pick a textbook to start a conversation, quiz, or review."
                  : "برای دریافت پیشنهادهای دقیق‌تر، اولین درس را از کتابت شروع کن."}
              </p>
              <button type="button" className="home-cta" onClick={onStart}>
                {en ? "Pick a textbook" : "انتخاب کتاب"}
              </button>
            </div>
          )}
        </div>

        {/* Podcast mini-list shown ONLY when the audio_podcast capability is enabled */}
        {data.podcast_enabled && (
          <div className="widget-smart-col">
            <div className="widget-subhead">
              <Mic size={13} />
              <span>{en ? "Audio podcasts" : "پادکست‌های آموزشی"}</span>
            </div>
            {data.recent_podcasts.length > 0 ? (
              <ul className="home-saved-list widget-list">
                {data.recent_podcasts.map((ep) => (
                  <li key={ep.id}>
                    <Link href="/app/podcast">
                      <Mic size={14} />
                      <span className="home-recent-title">{ep.title}</span>
                      <span className="home-recent-meta">
                        {ep.status === "ready"
                          ? ep.duration_seconds
                            ? `${formatNumber(Math.max(1, Math.round(ep.duration_seconds / 60)), lang)} ${en ? "min" : "دقیقه"}`
                            : en
                              ? "Ready"
                              : "آماده"
                          : ep.status}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="home-note">
                {en
                  ? "Turn any textbook chapter into a two-host educational podcast."
                  : "هنوز پادکستی نساخته‌ای؛ هر فصل را به گفت‌وگوی صوتی تبدیل کن."}
              </p>
            )}
            <Link href="/app/podcast" className="widget-inline-link">
              <Mic size={13} />
              {en ? "Open podcast studio" : "استودیو پادکست"}
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
