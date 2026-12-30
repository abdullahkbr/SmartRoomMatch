/** The size in bytes of a file on this phone, or null when it cannot be read. */
export async function fileSize(uri: string): Promise<number | null> {
  try {
    const blob = await (await fetch(uri)).blob();
    return blob.size;
  } catch {
    return null;
  }
}
