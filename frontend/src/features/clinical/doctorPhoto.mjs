const PHOTO_TYPES = new Map([
  ["image/jpeg", "jpg"], ["image/png", "png"], ["image/webp", "webp"],
]);
export const MAX_DOCTOR_PHOTO_BYTES = 5 * 1024 * 1024;

export function doctorPhotoError(file) {
  if (!file || !PHOTO_TYPES.has(file.type)) return "Choose a JPEG, PNG, or WebP profile photo.";
  if (!Number.isSafeInteger(file.size) || file.size < 1 || file.size > MAX_DOCTOR_PHOTO_BYTES) {
    return "Profile photos must be between 1 byte and 5 MiB.";
  }
  return "";
}

export function doctorPhotoExtension(file) {
  return PHOTO_TYPES.get(file?.type) ?? "";
}

export function ownedDoctorPhotoPath(rawUrl, supabaseUrl, userId) {
  if (typeof rawUrl !== "string" || !userId) return "";
  try {
    const url = new URL(rawUrl);
    const base = new URL(supabaseUrl);
    const prefix = `/storage/v1/object/public/profile-photos/${userId}/`;
    const path = decodeURIComponent(url.pathname);
    const name = path.startsWith(prefix) ? path.slice(prefix.length) : "";
    if (url.protocol !== "https:" || url.origin !== base.origin || url.username || url.password || url.hash
      || !name || name.includes("/") || name === "." || name === ".." || !/\.(?:jpg|jpeg|png|webp)$/i.test(name)) return "";
    return `${userId}/${name}`;
  } catch { return ""; }
}
