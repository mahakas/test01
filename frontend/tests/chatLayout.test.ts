import { describe, expect, it } from "vitest";
import { shouldHideSuggestions } from "@/lib/chatLayout";

describe("shouldHideSuggestions", () => {
  it("keeps suggested prompts visible while the draft fits the normal composer", () => {
    expect(shouldHideSuggestions(40, 180)).toBe(false);
    expect(shouldHideSuggestions(180, 180)).toBe(false);
  });

  it("hides suggested prompts only after the draft exceeds the normal composer height", () => {
    expect(shouldHideSuggestions(181, 180)).toBe(true);
    expect(shouldHideSuggestions(420, 180)).toBe(true);
  });

  it("restores suggested prompts when editing makes the draft fit again", () => {
    expect(shouldHideSuggestions(90, 180)).toBe(false);
  });

  it("keeps suggested prompts hidden after a message is sent in the conversation", () => {
    expect(shouldHideSuggestions(40, 180, true)).toBe(true);
    expect(shouldHideSuggestions(90, Number.NaN, true)).toBe(true);
  });

  it("does not hide suggested prompts when a valid normal composer height is unavailable", () => {
    expect(shouldHideSuggestions(250, Number.NaN)).toBe(false);
    expect(shouldHideSuggestions(250, 0)).toBe(false);
  });
});
