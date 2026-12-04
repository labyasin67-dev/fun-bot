export async function renderQuote(opts: {
  authorName: string; content: string; authorAvatar?: string | null; attachmentUrl?: string | null;
}): Promise<Buffer | null> {
  // Image rendering is not available in the Node.js migration.
  // Quotes are delivered as text embeds instead.
  return null
}
