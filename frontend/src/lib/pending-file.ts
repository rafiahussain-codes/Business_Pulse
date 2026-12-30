/** A file chosen on the home page before signing in. Kept only while the page stays open. */
let pending: File | null = null;

export function keepFile(file: File) {
  pending = file;
}

export function takeFile(): File | null {
  const file = pending;
  pending = null;
  return file;
}

export const hasPendingFile = () => pending !== null;
