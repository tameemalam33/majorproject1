export const MAX_DOCTOR_PHOTO_BYTES: number;
export function doctorPhotoError(file: File | undefined | null): string;
export function doctorPhotoExtension(file: File | undefined | null): string;
export function ownedDoctorPhotoPath(rawUrl: string | undefined, supabaseUrl: string, userId: string): string;
