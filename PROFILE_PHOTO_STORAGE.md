# Doctor profile photo storage

Doctor photos reuse the existing `profile-photos` Supabase Storage bucket. Upload and removal now go through the authenticated Django doctor-photo endpoint. Django checks the active verified doctor identity, caps upload bytes and decoded dimensions, verifies actual JPEG/PNG/WebP content, strips metadata by re-encoding to WebP, and writes a random object under that Supabase user's UUID prefix using the server-side Storage credential. Direct profile-URL edits are rejected. The browser never receives the Storage secret.

The client performs early MIME and 5 MiB checks; the server independently validates the bytes and size. Replacement updates the profile after the new sanitized object is stored and then removes the prior object only if its configured-origin path belongs to the same Supabase UID. Removal clears the profile URL first and attempts to remove only an owned object. Cleanup failure is reported; the profile URL is not restored to a deleted or uncertain object. Oversized request-body limits must also be set at the production ingress.

## Required provider configuration check

Before enabling this in a deployment, verify the existing bucket is public for profile-photo reads, deny direct client inserts/updates/deletes for authenticated users, set allowed MIME types to `image/webp`, and set the bucket limit to 5 MiB or lower. Server-side service-role writes bypass Storage RLS, so the Django endpoint's user ownership and verified-doctor checks are critical. Inspect only non-secret policy/settings metadata; do not put the server key in the browser. This repository does not change Supabase settings or claim that the live bucket policy was verified.

No secret key is used by the browser flow and no live provider settings were changed during implementation.
