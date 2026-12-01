export function shouldHideSuggestions(
  contentHeight: number,
  normalMaxHeight: number,
  messageSentInConversation = false
): boolean {
  if (messageSentInConversation) return true;
  if (!Number.isFinite(contentHeight) || !Number.isFinite(normalMaxHeight) || normalMaxHeight <= 0) {
    return false;
  }

  return contentHeight > normalMaxHeight;
}
