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

/**
 * The «ادامهٔ یادگیری» dashboard is the empty-state of the chat page: it shows
 * while the current conversation has no messages and disappears as soon as the
 * student sends the first one. «گفت‌وگوی تازه» (and opening a different grade /
 * book) clears the conversation, which brings the dashboard back; opening an
 * existing conversation with messages keeps it hidden.
 */
export function shouldShowHomeDashboard(messages: readonly unknown[]): boolean {
  return messages.length === 0;
}
