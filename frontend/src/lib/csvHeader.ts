/** Column names from the first line of a CSV file (RFC 4180 quoting). */
export async function readCsvHeader(file: File): Promise<string[]> {
  const head = await file.slice(0, 64 * 1024).text();
  const text = head.replace(/^﻿/, "");
  const cols: string[] = [];
  let cur = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        cur += '"';
        i++;
      } else if (ch === '"') {
        quoted = false;
      } else {
        cur += ch;
      }
    } else if (ch === '"') {
      quoted = true;
    } else if (ch === ",") {
      cols.push(cur.trim());
      cur = "";
    } else if (ch === "\n" || ch === "\r") {
      break;
    } else {
      cur += ch;
    }
  }
  cols.push(cur.trim());
  return cols.filter((c) => c.length > 0);
}
