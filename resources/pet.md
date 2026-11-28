# PET Reference Collection (Stage 0 curation)

Curated external references for the PET emulator. Confidence marks: [C] verified this session (2026-11-28, pages opened and read), [S] from established knowledge, [TBD] not yet verified. Nothing copyrighted is committed to the repo; all binaries are linked, and ROMs are user-supplied locally under md5 verification.

## 1. Firmware / ROM sets [C]

Primary source: **zimmers.net firmware directory** — https://www.zimmers.net/anonftp/pub/cbm/firmware/computers/pet/
Contains the canonical Commodore ROM dumps with original part numbers:

- **BASIC 2**: `basic-2-c000.901465-01.bin`, `basic-2-d000.901465-02.bin` (each 4K; also available as 6540-020/021 and 6540-022/023 chip pairs)
- **BASIC 4**: `basic-4-b000.901465-19.bin` (original) / `...-23` (patched), `basic-4-c000.901465-20.bin`, `basic-4-d000.901465-21.bin`
- **KERNAL 2**: `kernal-2.901465-03.bin` (4K; also 6540-025/026) · **KERNAL 4**: `kernal-4.901465-22.bin`
- **Screen editors** — one per machine config, each 2K:
  - BASIC 2: `edit-2-b.901474-01` (business keyboard, no CRTC) / `edit-2-n.901447-24` (normal keyboard, no CRTC)
  - BASIC 4 no-CRTC: `edit-4-b.901474-02` / `edit-4-n.901447-29`
  - BASIC 4 CRTC 40-col: `edit-4-40-n-50Hz.901498-01` / `edit-4-40-n-60Hz.901499-01` (+ business-keyboard variants)
  - BASIC 4 CRTC 80-col: `edit-4-80-b-50Hz.901474-04` (multiple dated copies) / `edit-4-80-b-60Hz.901474-03`
- **Character generators**: `characters-1.901447-08` (BASIC 1), `characters-2.901447-10` (BASIC 2/4, the VIC-20-like set with £ for backslash), plus national variants (German, Norwegian 901447-14, Swedish/Finnish, Japanese 901447-12)
- **BASIC 1 ROMs for the 2001 are NOT in this directory** [TBD] — likely under the `other/`/SuperPET trees or the demodisk archives; locate and md5 them in S0 before Rung A.
- `Commodore ROM Genealogy.pdf` — ROM part-number genealogy from the PET Users Club magazine.
- Subdirectories: `8096/`, `8296/`, `SuperPET/` (MMF 9000), `petdiag/` (diagnostics), `drives/` (disk drive firmware), `schematics/`, `source/`.
- Two key text documents in the same directory (small, factual hardware notes by William Levak):
  - `PET-Interfaces.txt` — where the interface chips are mapped in PET address space (the port-table starting point)
  - `PET-board.txt` — PET components and main-board variants
  - `PET-parts.txt` — parts information

## 2. Disassemblies / reverse-engineered source [C]

**zimmers src directory** — http://www.zimmers.net/anonftp/pub/cbm/src/pet/index.html

- `basic.zip` — **reverse-engineered source for PET BASIC versions 1, 2 and 4** (the highest-value item in the collection; the TRS-80 "kiwisincebirth ROM source" analogue)
- `pet_rom4_disassembly.txt` — PET BASIC and KERNAL 4.0 ROM disassembly (~250K)
- `rom-1.html` + `rom-1.hdr` — PET 2001 BASIC and KERNAL ROM disassembly
- `Basic_4.0_listing.pdf` — BASIC 4.0 disassembly + KERNAL by Nico de Vries (28.9M)
- `pet2001_kernal_oct79.pdf` — PET 2001 OS source listing (uploaded by Chuck Hutchins)
- `pet_basic_41_src.pdf` — PET BASIC 4.1 source listing (Chuck Hutchins)
- `edit-4-40-n-60hz-901499-01.dis.txt` — commented disassembly of the 40-column editor ROM by Steve J. Gray (in the firmware directory)
- `basic50.d80.gz` — "Basic 50" source on a D80 disk image

## 3. Technical documentation (hardware / architecture) [C]

- **PETdoc.txt** (Seibert/Valta/Fachat, the VICE PET documentation) — https://6502.org/users/andre/petindex/local/PETdoc.txt ; also at https://github.com/noop-dev/VICE_emu/blob/master/vice/doc/html/plain/PETdoc.txt . Key facts already extracted [C]:
  - Early (non-CRTC) 2001 boards had video RAM on the CPU clock producing visible "snow"; a board revision added faster video RAM.
  - CRTC-era boards (6545) sold as Fat-40 (1K video RAM) and 80-column (2K video RAM); **the 80-column mode is achieved by shifted video address lines + an extra latch + doubled pixel clock, so the CRTC registers still indicate 40 columns on an 8032** — a trap our CRTC model must honour.
  - Some CRTC models are vulnerable to the "PET killer poke" (CRTC register poke that can kill the monitor) — must be emulated harmlessly.
  - Memory architecture: RAM in the lower 32K; screen area at $8000; two (BASIC 4) or three (older) 4K expansion ROM sockets at $9xxx/$Axxx/$Bxxx; system ROM above $B000 (BASIC 4) / $C000; I/O area at $E800-$F000 on older PETs, reduced to $E800-$E900 on some later 8032s (extra editor space).
  - 8096/8296 add bank switching (up to 128K); SuperPET 9000 = 6809 + 6551 ACIA expansion (out of ladder scope).
- **zimmers schematics** — http://www.zimmers.net/anonftp/pub/cbm/schematics/computers/pet/ (with per-model subdirs incl. `2001/` and `2001N/`); mirrored at commodore.ca.
- **6502.org PET index (André Fachat)** — https://6502.org/users/andre/petindex/ — the classic PET technical-documentation hub.

## 4. Manuals (user/owner/service) [C]

- **zimmers PET manuals directory** — http://www.zimmers.net/anonftp/pub/cbm/manuals/pet/ — the canonical scanned-manual archive (user guides, service manuals, German Bedienungshandbuch, etc.). Copyright note on the page: personal-use download only.
- PET 2001-8 User Manual (Internet Archive): https://archive.org/details/PET_2001-8_Personal_Computer_User_Manual_1978-10_Commodore
- Commodore PET 2001 User Manual PDF: https://www.commodore.ca/wp-content/uploads/2018/11/Commodore_PET_2001_User_Manual.pdf
- PET Service Kit, June 1978 (PDF): https://vintagecomputer.ca/files/Commodore/PET%202001/PET%20Service%20Kit%20-%20June%201978.pdf
- Dave Dunfield's PET page (classiccmp mirror) — user manuals, CBM Series 2001/8000 user guides, dual-floppy manual, BASIC 4.0 manual: http://dunfield.classiccmp.org/pet/ (page blocks automated readers; browse manually).

## 5. Disk images / preserved software [C]

- **zimmers PET software tree** — https://www.zimmers.net/anonftp/pub/cbm/pet/ALLFILES.html (whole-tree index; includes games and utilities)
- **Demo disks** — http://www.zimmers.net/anonftp/pub/cbm/demodisks/pet/index.html :
  - `system-2001.zoo` / `system_2001-8050.d80.gz` — early software disk, mostly games for "new ROMs" (BASIC 2-era)
  - `4032UTIL.LNX` — PET 4032 utilities disk (needs LYNX to unpack)
  - `8296d-systemdisk.d82.gz` (+ .lha) — 8296 system disk (8250-format image)
  - `execudesk.d80.gz`, `cbm970009.d64.gz`, 64K memory-expansion system disk
  - `petdisk/` — Datatronic AB software collection (Sweden, early 1980s)
- Drive-firmware references (for the S6 virtual 4040/8050): https://www.zimmers.net/anonftp/pub/cbm/firmware/computers/pet/drives/
- Container note [S]: PET disk images are D80/D82 (8050/8250 IEEE-488 drives) and D64-variant dialects; container law is an S6 TBD after fingerprinting, TRS-80-style.

## 6. 6502 CPU core validation [C]

- **Klaus Dormann 6502/65C02 functional tests** — https://github.com/Klaus2m5/6502_65C02_functional_tests (the ZEXDOC analogue): `bin_files/6502_functional_test.bin` loads at a chosen base (default $0400 in his config; must be relocated per suite instructions), runs to a success trap; traps on first mismatch with PC identifying the test.
- Complements: 6502 decimal-mode tests and cycle-count suites from the same ecosystem [TBD, pick at S1].

## 7. Emulator oracles (read-only reference) [C]

- **VICE** — https://vice-emu.sourceforge.io/ ; PET driver sources and PETdoc in the repo tree (e.g. https://github.com/noop-dev/VICE_emu/blob/master/vice/doc/html/plain/PETdoc.txt). Read as the trs80gp/xtrs-style oracle for: CRTC register behaviour, VIA/PIA port allocation, keyboard matrices, IEEE-488 timing, disk containers.
- py65? Not used — no wrapper doctrine.

## 8. S0 TODOs derived from this curation

1. Locate + md5 **BASIC 1 / KERNAL 1 / editor 1** ROMs for the 2001 (the firmware directory carries BASIC 2/4 but not the 1977 set).
2. Read `PET-Interfaces.txt` + `PET-board.txt` (fetch from the firmware dir) and turn them into `docs/pet/port-tables.md`, separating 2001 vs 4032/8032 allocations.
3. Extract keyboard matrices (chiclet 2001 vs full-stroke/graphic) from VICE source + PETdoc.
4. Recover the Datasette pulse law empirically from the ROM write routine (Ace method) once S1 boots.
5. Decide D80/D82 vs D64 container support for S6 after inspecting the demodisk images with a fingerprint tool.
