import test from "node:test";
import assert from "node:assert/strict";
import { doctorPhotoError, doctorPhotoExtension, ownedDoctorPhotoPath } from "../src/features/clinical/doctorPhoto.mjs";

test("doctor photos accept only supported image types under the size limit", () => {
  assert.equal(doctorPhotoError({ type: "image/png", size: 1024 }), "");
  assert.equal(doctorPhotoExtension({ type: "image/webp" }), "webp");
  assert.match(doctorPhotoError({ type: "application/pdf", size: 1024 }), /JPEG, PNG, or WebP/);
  assert.match(doctorPhotoError({ type: "image/png", size: 0 }), /between 1 byte/);
  assert.match(doctorPhotoError({ type: "image/png", size: 5 * 1024 * 1024 + 1 }), /5 MiB/);
});

test("doctor photo cleanup path is limited to the authenticated user's public photo object", () => {
  const root = "https://synthetic.supabase.co";
  const own = `${root}/storage/v1/object/public/profile-photos/user-1/doctor.webp?t=12`;
  assert.equal(ownedDoctorPhotoPath(own, root, "user-1"), "user-1/doctor.webp");
  assert.equal(ownedDoctorPhotoPath(`${root}/storage/v1/object/public/profile-photos/user-2/doctor.webp`, root, "user-1"), "");
  assert.equal(ownedDoctorPhotoPath("https://attacker.invalid/profile-photos/user-1/doctor.webp", root, "user-1"), "");
  assert.equal(ownedDoctorPhotoPath(`${root}/storage/v1/object/public/profile-photos/user-1/%2e%2e%2fother.png`, root, "user-1"), "");
});
