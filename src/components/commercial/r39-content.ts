// Authored prose may use a different language from the controls. Only
// annotate unambiguous samples. Never translate legal text or project IDs.
export function proseLanguage(text?: string) {
  if (!text) return undefined;
  const sample = text.slice(0, 512);
  if (/[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(sample))
    return undefined;
  const han = sample.match(/\p{Script=Han}/gu)?.length ?? 0;
  if (han >= 2 && han * 3 >= (sample.match(/[a-z]/gi)?.length ?? 0))
    return "zh";
  // Do not assume that every Latin identifier or name is English.
  if (
    !han &&
    /\b(the|for|and|from|with|into|your|must|shall|approved|before)\b/i.test(
      sample,
    ) &&
    (sample.match(/[a-z]+/gi)?.length ?? 0) >= 3
  )
    return "en";
  return undefined;
}
