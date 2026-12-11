# PET ROM Manifest

Binaries may be committed for development per the repo's ROM/disk-image policy
(see README). This manifest stays the md5 fingerprint record for every image,
committed or local-only.

| File | md5 | status |
|---|---|---|
| rom-1-c000.901447-09.bin | 9eaf58aa938083ad74117a81ac460e37 | committed (revised BASIC 1 C000 chip; preferred by the loader over -01) |


**Committed sets (2026-12-11):** PET 2001 (BASIC 1), PET 3032 (BASIC 2),
PET 4032 / 8032 / 8096 (BASIC 4) and the SuperPET Waterloo set are all in
`roms/`, every file md5-matched against the tables below. The BASIC 2/4 chips
were taken from VICE's `data/PET` directory: VICE ships BASIC as combined
images (`basic-2.901465-01-02.bin` = $C000+$D000, `basic-4.901465-23-20-21.bin`
= $B000+$C000+$D000), split here into the per-chip files at 4K boundaries.
VICE's `edit-4-80-b-50Hz.901474-04_.bin` is the `-0283` dump recorded below
(its `edit-4-80-b-50Hz.901474-04.bin` is a different dump, md5
6f6d732cc4376a3514d0e6e6e0b24d96, not used).

Source: zimmers.net firmware directory (https://www.zimmers.net/anonftp/pub/cbm/firmware/computers/pet/).
Place files under `roms/` locally. md5s recorded 2026-11-28.

## PET 2001 (BASIC 1, original 2K chips)
| File | md5 |
|---|---|
| rom-1-c000.901447-01.bin | b45778bdc95d67ccb475008718f4466b |
| rom-1-c800.901447-02.bin | d03ee896c37ad1bd86773655948e1174 |
| rom-1-d000.901447-03.bin | e13b5675386beb93e8397df891113f5b |
| rom-1-d800.901447-04.bin | 673b61a8fe11cd5d7e4003f81a2d8453 |
| rom-1-e000.901447-05.bin | ef9bd0e62dfc47eb463fef20d0344826 |
| rom-1-f000.901447-06.bin | 2d44afcab9713ad4d11118a9e7429a81 |
| rom-1-f800.901447-07.bin | 9e1357c33c0d5a4a89b263f0c3c317ff |
| characters-1.901447-08.bin | 29a82eb54e73ebc5673c718c489b174b |

## PET 3032 (BASIC 2, no CRTC)
| File | md5 |
|---|---|
| basic-2-c000.901465-01.bin | 6b13eb6a7e4a2e15f3fff18461ce9c0d |
| basic-2-d000.901465-02.bin | 8b7779f1afe3a6542bd17f6b80917d67 |
| edit-2-n.901447-24.bin | cb8e8404c0b28eda10469792dfd1dbc2 |
| kernal-2.901465-03.bin | 51a38bfef8f9e72cb64bf7d874b4c8c6 |

## PET 4032 (BASIC 4, CRTC 40-column) / 8032 (BASIC 4, 80-column)
| File | md5 |
|---|---|
| basic-4-b000.901465-23.bin | 43b3a9f5e1c762af0b3bb6cc71aafb84 |
| basic-4-c000.901465-20.bin | 398217f35fa50417c7e84883a93a349b |
| basic-4-d000.901465-21.bin | ab780e94772dca756a0678a17b5bc3a2 |
| edit-4-40-n-50Hz.901498-01.bin | b76d756e7ac8752ae0035f3ce5f1383c |
| edit-4-80-b-50Hz.901474-04-0283.bin | 3a0e2ef328040aa30b30a8134426879a |
| kernal-4.901465-22.bin | 16ec21443ea5431ab63d511061054e6f |
| characters-2.901447-10.bin | 9880432e633b15998d58884ff34c4e70 |

## Boot status with these ROMs (2026-11-28, pure Python)
- **2001 (BASIC 1)**: `*** COMMODORE BASIC ***` / ` 7167 BYTES FREE` / `READY.` ✓
- **3032 (BASIC 2)**: `### COMMODORE BASIC ###` / ` 31743 BYTES FREE` / `READY.` ✓
- **4032 (BASIC 4, 40-col)**: `*** COMMODORE BASIC 4.0 ***` / ` 31743 BYTES FREE` / `READY.` ✓
- **8032 (BASIC 4, 80-col)**: `*** COMMODORE BASIC 4.0 ***` / ` 31743 BYTES FREE` / `READY.` ✓
(7167 = 8K − 1K screen − 1; 31743 = 32K − 1K screen − 1 — authentic power-up figures.)

## PET 8096 expansion (uses the 8032 BASIC 4 set; banking needs no extra ROM)

## SuperPET / MMF 9000 (Waterloo set, zimmers SuperPET/ directory)
| File | md5 | size |
|---|---|---|
| waterloo-a000.901898-01.bin | 6eb1c1bfa6ce1444737794432966dfcc | 4K |
| waterloo-b000.901898-02.bin | 537498d75ecf761d4991f9ebd85129ca | 4K |
| waterloo-c000.901898-03.bin | 3e8dd04902dc9fee172084698f84695f | 4K |
| waterloo-d000.901898-04.bin | 80f4d2351ee19673820989919c7c1e9b | 4K |
| waterloo-e000.901897-01.bin | a740ff5d0d1132ab18cfc1974fca908d | 2K |
| waterloo-f000.901898-05.bin | 049e2d26fde71a741f6075ecbf0a432d | 4K |
| characters.901640-01.bin | dd30641d9e6a221edd725d1e529dcbdb | 4K |

## Boot status with these ROMs (2026-11-29 update)
- **8096 (Rung D)**: boots as BASIC 4.0 to `READY.` with banking never enabled by the ROM; all banking laws verified bus-level (block select, write-protect, screen/I-O peek-through, $FFF0 write-only) ✓
- **SuperPET (Rung E)**: Waterloo ROM set staged via `load_superpet_roms()` (64K 6809-space image); 6809 core is the next stage.
