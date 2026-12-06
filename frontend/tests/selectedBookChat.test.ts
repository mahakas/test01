import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

describe("selected-book-only chat contract", () => {
  const studentApp = [
    readFileSync(join(process.cwd(), "components", "StudentApp.tsx"), "utf-8"),
    readFileSync(join(process.cwd(), "components", "student", "useStudentChatTurns.ts"), "utf-8"),
    readFileSync(join(process.cwd(), "components", "student", "StudentMessageList.tsx"), "utf-8"),
    readFileSync(join(process.cwd(), "components", "student", "StudentCurriculumStrip.tsx"), "utf-8"),
  ].join("\n");
  const streamClient = readFileSync(
    join(process.cwd(), "lib", "tutorStream.ts"),
    "utf-8"
  );

  it("does not expose cross-grade chat controls or send multi-grade fields", () => {
    expect(studentApp).not.toMatch(/multiGrades|grade_numbers|book_ids|Search across grades|جستجو در پایه‌های دیگر/);
    const streamRequest = studentApp.match(
      /const started = await startTutorStream\([\s\S]*?\n      \}\);/
    )?.[0];
    expect(streamRequest).toBeTruthy();
    expect(streamRequest).toContain("grade_number: gradeNumber");
    expect(streamRequest).toContain("book_id: Number(bookId)");
    expect(streamRequest).not.toMatch(/grade_numbers|book_ids/);
    expect(streamClient).not.toMatch(/grade_numbers|book_ids/);
  });

  it("marks image/audio textbook refusals so the selected-book notice is rendered", () => {
    expect(studentApp).toContain("noAnswer: result.no_answer === true");
    expect(studentApp).toContain("noAnswerReason: result.no_answer_reason");
    expect(studentApp).toContain("در متن کتاب انتخاب‌شده برای این پرسش پشتوانه‌ای پیدا نشد");
  });
});
