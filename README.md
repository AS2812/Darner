This pre-release mirrors the `v2026.12.02.03-test` build announced for testing on December 3, 2026. The executable labels itself `v2026.12.02.03-playtest`. The GitHub tag contains the release record. The build source revision remains unverified.

## Fixes

- Corrected buffer views that start at an offset, restoring neon signs and their glow.
- Ordered texture uploads and heap refreshes with submissions to address brief black flashes and disappearing posters. Failed background copies no longer mark textures ready.
- Restored the sky on ray misses for affected windows and glass. Fixed a GPU hang with the translucent stats panel in the top-right position.
- Corrected the version shown after an update and included it in the game window title.
- Enabled 1440p output for the Series S profile. Added a fallback for FSR frame generation on AMD GPUs without RDNA 4.
- Improved memory accounting, GPU resource retirement, fallback descriptor allocation, and the depth-plane copy used by frame generation.
- Reduced CPU work in buffer lookups, descriptor copies, texture decoding, and initial full-screen pipeline creation.

## New

- Optional HDR10 output, PlayStation button prompts, and an AMD CAS sharpening option alongside NIS.
- An option to replace default bindings with `bindings.ini`, finer fog-cap settings, and pipeline wait measurements in frame CSVs.
- Experimental options for texture catch-up, stall reporting, shared-memory pressure, and DLSS camera planes remain opt-in.

## Known issues

- Textures and geometry can appear late during fast travel when VRAM is full. Series S and lower texture quality can help.
- Rooms can darken abruptly with ray tracing off. Mouse turns can snap with frame generation enabled.
- Frame generation on 8 GB cards can spill textures into system memory. High system memory use and some RTX 50-series device hangs remain under investigation.

## File

- `darner.v2026.12.02.03-test.exe`
- SHA-256 `59ec4f75bcd2c1dd2988b60b935fb902dc4fbc608e2739e91c335b403ef76f9b`

