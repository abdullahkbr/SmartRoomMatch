/**
 * Checking a photo before it is sent, against the backend's own limits
 * (backend/app/config.py and services/image_validator.py): JPEG, PNG or WebP,
 * at most 10 MB, not empty. The server checks again and has the last word.
 * Pure of React Native.
 */
export const MAX_UPLOAD_MB = 10;
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

const TYPE_EXT: Record<string, string> = { 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp' };
const EXT_TYPE: Record<string, string> = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp' };

export interface PickedImage {
  /** A file on this phone (cache or gallery). Never sent anywhere except in the upload itself. */
  uri: string;
  width: number;
  height: number;
  mimeType: string;
  /** Bytes, when known. */
  size: number | null;
  source: 'camera' | 'gallery';
}

/** The image type from what the picker reported, falling back to the file extension; null when it is not one the backend accepts. */
export function resolveMimeType(mimeType: string | null | undefined, uriOrName: string | null | undefined): string | null {
  const reported = (mimeType ?? '').toLowerCase().trim();
  if (reported === 'image/jpg') return 'image/jpeg';
  if (reported in TYPE_EXT) return reported;
  if (reported) return null; // a type that is not supported (HEIC, GIF, ...)
  const ext = /\.([A-Za-z0-9]+)(?:[?#].*)?$/.exec(uriOrName ?? '')?.[1]?.toLowerCase();
  return ext && ext in EXT_TYPE ? EXT_TYPE[ext] : null;
}

/** A plain file name with an extension the backend accepts (it checks the extension as well as the type). */
export const uploadFileName = (mimeType: string): string => `room-scan.${TYPE_EXT[mimeType] ?? 'jpg'}`;

export const UNSUPPORTED_MESSAGE = 'This photo type is not supported. Please use a JPEG, PNG or WebP photo.';
export const TOO_LARGE_MESSAGE = `This photo is larger than ${MAX_UPLOAD_MB} MB. Please choose a smaller one, or take a new photo.`;
export const EMPTY_MESSAGE = 'This photo could not be read. Please try another one.';

/** A problem with the photo, or null when it can be sent. */
export function imageProblem(image: Pick<PickedImage, 'mimeType' | 'size' | 'width' | 'height'>): string | null {
  if (!(image.mimeType in TYPE_EXT)) return UNSUPPORTED_MESSAGE;
  if (image.size !== null && image.size <= 0) return EMPTY_MESSAGE;
  if (image.size !== null && image.size > MAX_UPLOAD_BYTES) return TOO_LARGE_MESSAGE;
  if (!(image.width > 0) || !(image.height > 0)) return EMPTY_MESSAGE;
  return null;
}

/** "3.2 MB" */
export function formatSize(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
