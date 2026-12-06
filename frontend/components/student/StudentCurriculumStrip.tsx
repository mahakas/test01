"use client";

import type React from "react";
import Link from "next/link";
import { BookOpen, GraduationCap } from "lucide-react";
import ThemedSelect from "@/components/ThemedSelect";
import type {
  BookOption,
  BranchOption,
  ChatMessage,
  FieldOption,
  GradeOption,
} from "@/lib/types";

export type StudentCurriculumStripProps = {
  lang: "fa" | "en";
  grades: GradeOption[];
  branches: BranchOption[];
  fields: FieldOption[];
  setFields: React.Dispatch<React.SetStateAction<FieldOption[]>>;
  books: BookOption[];
  setBooks: React.Dispatch<React.SetStateAction<BookOption[]>>;
  gradeNumber: number | null;
  selectGradeNumber: (nextGrade: number | null) => void;
  branchCode: string;
  setBranchCode: React.Dispatch<React.SetStateAction<string>>;
  majorCode: string;
  setMajorCode: React.Dispatch<React.SetStateAction<string>>;
  bookId: string;
  setBookId: React.Dispatch<React.SetStateAction<string>>;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setHasSentMessageInConversation: React.Dispatch<React.SetStateAction<boolean>>;
  setActiveChatId: React.Dispatch<React.SetStateAction<string | null>>;
  setMessageError: React.Dispatch<React.SetStateAction<string>>;
  selectedBook: BookOption | undefined;
  isUpperSecondary: boolean;
  hasMajor: boolean;
  branchRequiresField: boolean;
  curriculumError: string;
};

export default function StudentCurriculumStrip(props: StudentCurriculumStripProps) {
  const {
    lang,
    grades,
    branches,
    fields,
    setFields,
    books,
    setBooks,
    gradeNumber,
    selectGradeNumber,
    branchCode,
    setBranchCode,
    majorCode,
    setMajorCode,
    bookId,
    setBookId,
    setMessages,
    setHasSentMessageInConversation,
    setActiveChatId,
    setMessageError,
    selectedBook,
    isUpperSecondary,
    hasMajor,
    branchRequiresField,
    curriculumError,
  } = props;

  return (
        <section className="curriculum-strip" id="today-class">
          <div className="strip-heading">
            <span className="strip-icon">
              <BookOpen size={17} />
            </span>
            <div>
              <b>{lang === "en" ? "Today's Class" : "کلاس امروزت"}</b>
              <span>
                {lang === "en"
                  ? "Pick your textbook so the tutor answers strictly from it."
                  : "کتابت را انتخاب کن تا معلم دقیقاً با همان منبع کمکت کند."}
              </span>
            </div>
          </div>
          <div className="selector-row">
            <ThemedSelect
              label={lang === "en" ? "Grade" : "پایه"}
              value={gradeNumber !== null ? String(gradeNumber) : ""}
              placeholder={lang === "en" ? "Select Grade" : "انتخاب پایه"}
              options={grades.map((grade) => ({
                value: String(grade.number),
                label: grade.title,
              }))}
              onChange={(nextVal) => {
                if (!nextVal) return;
                const nextGrade = Number(nextVal);
                selectGradeNumber(nextGrade);
                setBranchCode(nextGrade >= 10 ? "theoretical" : "");
                setMajorCode("");
                setBooks([]);
                setBookId("");
                setMessages([]);
                setHasSentMessageInConversation(false);
                setActiveChatId(null);
                setMessageError("");
              }}
            />
            {isUpperSecondary && (
              <ThemedSelect
                label={lang === "en" ? "Branch" : "شاخه"}
                value={branchCode}
                placeholder={lang === "en" ? "Select Branch" : "انتخاب شاخه"}
                emptyOptionLabel={lang === "en" ? "Select Branch" : "انتخاب شاخه"}
                options={branches.map((branch) => ({
                  value: branch.code,
                  label: branch.title,
                }))}
                onChange={(nextVal) => {
                  setBranchCode(nextVal);
                  setMajorCode("");
                  setFields([]);
                  setBooks([]);
                  setBookId("");
                  setMessages([]);
                  setHasSentMessageInConversation(false);
                  setActiveChatId(null);
                  setMessageError("");
                }}
              />
            )}
            {isUpperSecondary && (branchCode === "theoretical" || fields.length > 0) && (
              <ThemedSelect
                label={lang === "en" ? "Field" : "رشته"}
                value={majorCode}
                placeholder={lang === "en" ? "Select Field" : "انتخاب رشته"}
                emptyOptionLabel={lang === "en" ? "Select Field" : "انتخاب رشته"}
                options={fields.map((field) => ({
                  value: field.code,
                  label: field.title,
                }))}
                disabled={!fields.length}
                onChange={(nextVal) => {
                  setMajorCode(nextVal);
                  setBooks([]);
                  setBookId("");
                  setMessages([]);
                  setHasSentMessageInConversation(false);
                  setActiveChatId(null);
                  setMessageError("");
                }}
              />
            )}
            <ThemedSelect
              label={lang === "en" ? "Book" : "کتاب"}
              value={bookId}
              className="book-select"
              placeholder={
                books.length
                  ? lang === "en"
                    ? "Select Textbook"
                    : "انتخاب کتاب"
                  : lang === "en"
                  ? "No textbooks available"
                  : "کتابی در دسترس نیست"
              }
              emptyOptionLabel={
                books.length
                  ? lang === "en"
                    ? "Select Textbook"
                    : "انتخاب کتاب"
                  : undefined
              }
              options={books.map((book) => ({
                value: String(book.id),
                label: [
                  book.title,
                  book.academic_year_code,
                  book.edition_label,
                  book.print_year ? String(book.print_year) : null,
                ].filter(Boolean).join(" — "),
              }))}
              disabled={!books.length}
              onChange={(nextVal) => {
                setBookId(nextVal);
                setMessages([]);
                setHasSentMessageInConversation(false);
                setActiveChatId(null);
                setMessageError("");
              }}
            />
          </div>
          {curriculumError && (
            <div className="notice-error">
              {curriculumError} ·{" "}
              {lang === "en"
                ? "Verify backend & database are running."
                : "مطمئن شو بک‌اند و دیتابیس اجرا هستند."}
            </div>
          )}
        </section>

  );
}
