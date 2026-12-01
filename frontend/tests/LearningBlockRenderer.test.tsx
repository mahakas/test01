import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LearningBlockRenderer from "@/components/LearningBlockRenderer";

vi.mock("@/components/MathContent", () => ({
  default: ({ content }: { content: string }) => <span>{content}</span>,
}));

describe("LearningBlockRenderer quiz interaction", () => {
  it("shows wrong-answer feedback and explanation, then resets options for another attempt", async () => {
    const user = userEvent.setup();
    render(
      <LearningBlockRenderer
        blocks={[
          {
            type: "quiz_item",
            content: "کدام گزینه درست است؟",
            metadata: {
              options: ["گزینه A", "گزینه B", "گزینه C"],
              answer_index: 1,
              explanation: "دلیل پاسخ در کتاب آمده است.",
            },
          },
        ]}
      />,
    );

    const optionA = screen.getByRole("button", { name: "گزینه A" });
    const optionB = screen.getByRole("button", { name: "گزینه B" });
    await user.click(optionA);

    expect(screen.getByRole("status")).toHaveTextContent("پاسخ نادرست است.");
    expect(optionA).toHaveClass("wrong");
    expect(optionB).toHaveClass("correct");
    expect(screen.getByText("دلیل پاسخ در کتاب آمده است.")).toBeInTheDocument();
    expect(optionA).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "تلاش دوباره برای این سؤال" }));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.queryByText("دلیل پاسخ در کتاب آمده است.")).not.toBeInTheDocument();
    expect(optionA).toBeEnabled();
    expect(optionB).toBeEnabled();
    expect(optionA).not.toHaveClass("wrong");
    expect(optionB).not.toHaveClass("correct");

    await user.click(optionB);
    expect(screen.getByRole("status")).toHaveTextContent("پاسخ درست است.");
  });
});
