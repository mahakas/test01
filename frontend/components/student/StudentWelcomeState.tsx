"use client";

import type React from "react";
import { ArrowUp, GraduationCap, Phone } from "lucide-react";
import { formatNumber } from "@/lib/i18n";
import type { BookOption, PublicPlansPayload, StudentUser } from "@/lib/types";
import { buttonClass } from "@/components/ui";

export type StudentWelcomeStateProps = {
  lang: "fa" | "en";
  authReady: boolean;
  plansPayload: PublicPlansPayload | null;
  selectedBook: BookOption | undefined;
  currentUser: StudentUser | null;
  hideSuggestions: boolean;
  suggestions: string[];
  setDraft: React.Dispatch<React.SetStateAction<string>>;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  openLoginModal: (notice?: string) => void;
};

export default function StudentWelcomeState({
  lang,
  authReady,
  plansPayload,
  selectedBook,
  currentUser,
  hideSuggestions,
  suggestions,
  setDraft,
  inputRef,
  openLoginModal,
}: StudentWelcomeStateProps) {
  return (
            <div className="welcome-state">
              <span className="eyebrow">
                {lang === "en" ? "YOUR STUDY SPACE" : "فضای یادگیری تو"}
              </span>
              <h1>
                {selectedBook
                  ? lang === "en"
                    ? "What would you like to learn?"
                    : "چی می‌خواهی یاد بگیری؟"
                  : lang === "en"
                    ? "Choose your class and textbook"
                    : "اول کلاس و کتابت را انتخاب کن"}
              </h1>
              <p>
                {selectedBook
                  ? lang === "en"
                    ? "Ask, attach an exercise photo, or use your voice. Answers are grounded in this textbook."
                    : "بپرس، عکس تمرین بفرست یا با صدا بگو؛ پاسخ از همین کتاب پیدا می‌شود."
                  : lang === "en"
                    ? "Select a grade and book in Today’s Class to start asking questions."
                    : "از بخش کلاس امروز پایه و کتاب را انتخاب کن تا پرسشت را بپرسی."}
              </p>
              {authReady && !currentUser && (
                <div className="auth-gate-banner">
                  <div>
                    <b>
                      {lang === "en"
                        ? "Sign in via SMS to start learning"
                        : "ورود پیامکی برای شروع یادگیری"}
                    </b>
                    <span>
                      {lang === "en"
                        ? `Enter your mobile number to receive ${formatNumber(
                            plansPayload?.starter_tokens ?? 15000,
                            lang
                          )} starter tokens.`
                        : `با شماره موبایل وارد شو و ${formatNumber(
                            plansPayload?.starter_tokens ?? 15000,
                            lang
                          )} توکن هدیهٔ شروع دریافت کن.`}
                    </span>
                  </div>
                  <button
                    type="button"
                    className={buttonClass("primary")}
                    onClick={() => openLoginModal()}
                  >
                    <Phone size={15} /> {lang === "en" ? "SMS Login" : "ورود با پیامک"}
                  </button>
                </div>
              )}
              {selectedBook && (
                <div className="suggestion-grid">
                  {suggestions.map((text) => (
                    <button
                      key={text}
                      onClick={() => {
                        setDraft(text);
                        inputRef.current?.focus();
                      }}
                    >
                      <span>{text}</span>
                      <ArrowUp size={15} />
                    </button>
                  ))}
                </div>
              )}
            </div>
  );
}
