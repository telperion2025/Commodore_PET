# Commodore PET Emulator — Milestone Ladder

The S0-S7 stages of `docs/pet/design-spec.md` broken into 96 milestones,
each with a concrete acceptance test.  Checked items are done on `main`;
unmarked items are open.  Confidence marks follow the house convention
([C] confirmed, [S] sourced, [TBD] to be determined).

## S0 — Curation

- [x] **1.** Design spec committed as the first commit (`docs/pet/design-spec.md`)
- [x] **2.** Curated reference file `resources/pet.md` (zimmers, VICE PETdoc, Dormann suite)
- [x] **3.** ROM set identification + md5 manifest (`docs/pet/rom-manifest.md`)
- [x] **4.** Waterloo/SuperPET ROM set fingerprinted and staged
- [x] **5.** Port tables deliverable `docs/pet/port-tables.md` (2001 vs 40xx PIA/VIA/CRTC allocation; 2026-11-28 corrections: PIA flag bits are CRA/CRB bits 7/6, VIA T1-low read clears IFR bit6)
- [ ] **6.** Keyboard matrices extracted (chiclet vs graphics vs business)
- [ ] **7.** CRTC chip variant + power-up register defaults per model
- [ ] **8.** Cassette block law captured (pulse widths, checksum, header) from ROM disassembly
- [ ] **9.** D80 container format fingerprinted (8050/8250 geometry, BAM, directory law)
- [ ] **10.** S0 exit gate: no open [TBD] left in design-spec sections 1-2

## S1 — 6502 core + Rung A

- [x] **11.** 6502 core: documented opcode set, table-driven, bus-agnostic (`pet6502/core.py`)
- [x] **12.** Illegal opcode set (LAX/SAX/DCP/ISC/SLO/SRE/RLA/RRA, NOP modes, KIL)
- [x] **13.** Decimal-mode law per Bruce Clark (ADC/SBC flag semantics)
- [x] **14.** PIA/VIA models with correct CRA/CRB bit-7 edge law (`pet/io.py`)
- [x] **15.** Bus2001 memory map (4/8K RAM, screen/char interleave, 2001 ROM layout)
- [x] **16.** PET screen-code law (0x00-0x1F shifted-letter set) verified by real boot
- [x] **17.** 2001 cold boot to `*** COMMODORE BASIC ***` / `READY.`
- [x] **18.** 3032 variant (BASIC 2, authentic banner)
- [x] **19.** RAM sizing law (7167 bytes free on 8K, etc.)
- [x] **20.** Dormann functional suite green as conformance gate (headless checkpoint mode) — `tests/test_functional.py` runs the vendored suite (as `.bin.b64`; the push tooling carries text only) to the success trap $3469 in ~31M steps; the gate caught a real binary-ADC flag bug (N/V computed from the decimal intermediate with D=0) now fixed per Bruce Clark
- [x] **21.** 6502 cycle-count suite pass (base counts for all 256 opcodes
  checked against a curated NMOS table from masswerk data via xoofx/Asm6502
  with NMOS overrides; branch 2/3/4 law, read-class +1 page-cross penalty,
  stores/RMW fixed-cycle, IRQ/NMI 7. Fixed a Python closure late-binding bug
  that had given every rmw_family opcode the last mode's cycle count — SLO
  was 8 everywhere and LAX/SAX 4. Verified: 168 tests, 8 skips.)
- [x] **22.** `PRINT 9` → ` 9` via the ROM editor (S1 acceptance gate; `tests/test_keyboard.py`, real BASIC 1 ROM)

## S2 — Keyboard + editor

- [x] **23.** 2001 chiclet matrix in `pet/keyboard.py` — empirically captured from the real BASIC 1 editor (boot fresh, hold one position, read the echoed screen byte; cross-checked against the documented PET scan matrix at 6502.org/users/andre/petindex/keyboards.html [C])
- [x] **24.** Ghost-key law (matrix diode/short behaviour): the 2001 matrix has no diodes — a column reads low when connected to the scanned row through any chain of pressed keys (`pet.keyboard.ghost_columns`, bipartite connectivity, wired into the PIA1 PB scan). Verified at bus level (rectangle, diagonal-pair, transitive-chain, shift-lock-mask laws) and empirically through the real ROM: holding Q(2,0)+E(2,1)+W(3,0) types E and R — R is the ghost at (3,1), W blocked by its ambiguous row. Verified: 177 tests, 8 skips.
- [x] **25.** SHIFT / case law [C]: unshifted letters write the shifted-letter screen set $00-$1F, shift+letters the ASCII set $40-$5F (both render uppercase — BASIC 1 is uppercase-only); both shift keys (8,0)/(8,5) verified
- [x] **26.** 40xx graphics-keyboard matrix — `MATRIX_4032`/`KEYMAP_4032` (delivered empirically in milestone 47) cross-checked against PETdoc and curated as the S0 artifact `docs/pet/keyboard-matrices.md` [C, milestone 26]: PETdoc's 3032/4032 graphics-matrix table agrees on every letter, digit, special-key and punctuation position EXCEPT four — (0,4)/(1,4)/(1,3)/(1,2), where PETdoc lists `[`/`]`/`|`/`\` but the real 901498-01 editor echoes `(`/`)`/`\`($1C)/`'` (probe: hold each position + SHIFT on the booted editor, read the echo; shift+ the disputed keys give graphics glyphs $68/$69/$67, and `[`/`]` actually live at (9,1)/(8,2), blank in PETdoc's table). ROM echo is ground truth; PETdoc's legends most likely describe a different editor variant (3032 `edit-2-n.901447-24` [TBD]) or a corrupt plain-text column alignment. Positions (the switch layout) are not in dispute. Verified: 271 tests, 5 skips (1 new: Test4032KeyboardEmpirical.test_petdoc_disputed_positions).
- [x] **27.** 8032 business-keyboard matrix (keypad + repeat keys; unshifted set already verified via the Waterloo monitor) — `MATRIX_8032`/`KEYMAP_8032`/`SHIFTED_8032` in pet/keyboard.py, extracted EMPIRICALLY by holding every (row,col) on the booted 8032 (editor 901474-04) and diffing the screen [C]; PETdoc's two business tables disagree with each other and the ROM (e.g. both put legends where the ROM echoes different codes) — the ROM wins, table curated in docs/pet/keyboard-matrices.md. Laws [C]: letters unshifted $01-$1A screen set, shift+letter ASCII; @[\]^ and `<-` echo $00/$1B-$1F BOTH ways (unlike the 4032); ; : - , . / shift to + * = < > ?; the digits are a calculator block (1 4 7 0 / 2 5 8 / 3 6 9) duplicated on a pure keypad; shift+calculator digits = !"#$%&'(). RETURN at (3,4) — NOT (6,5): type_text now takes the RETURN position per keymap, and Machine.type_text gained shift support (SHIFTED_8032) so `"`, `?` etc. type through the real editor. Specials [C]: both SHIFTs hide the cursor while held; DEL (4,7); TAB (4,0) row-end jump; HOME (8,4) to screen 0 with reverse-video cursor over the cell; RVS (8,0); REPEAT (7,6) auto-repeat; ESC (2,0)/STOP (9,4) inert at READY; (6,5) scrolls the screen one row (PETdoc {25}, key TBD); seven positions inert in the boot editor (PETdoc {04}..{21}, TBD). End-to-end: PRINT 9 and 10 PRINT"HELLO"/RUN both evaluate via type_text on the 8032. Verified: 280 tests, 5 skips (9 new: Test8032MatrixStructure + Test8032KeyboardEmpirical).
- [x] **28.** `type_text` API on Machine2001 (`press`/`release`/`type_text`, 10x8 active-low matrix, 60k-cycle hold law); 40xx/8032 keymaps pending milestones 26/27
- [x] **29.** Line editor: cursor, insert/delete behaviour verified against ROM — empirically pinned in `tests/test_editor.py` (10 tests, all against the booted BASIC 1 ROM): the cursor is the underlying cell rendered in reverse video ($80|char, blank = $A0); typing OVERWRITES in place (the 2001 has no insert mode — no INST key on the chiclet matrix); DEL deletes the char left of the cursor and closes up the line, at col0 it wraps to the previous row's last cell; SHIFT reverses cursor direction (SHIFT+CRSR-RIGHT = LEFT, SHIFT+CRSR-DOWN = UP); CRSR-DOWN keeps the column; HOME → cell 0; movers are silent. End-to-end: PRIMT9 fixed to PRINT9 by overwrite, RETURN → " 9". Verified: 187 tests, 8 skips.
- [x] **30.** Screen editor: SHIFT+scroll, HOME/CLR law — empirically pinned in `tests/test_editor.py` (TestScreenEditor): SHIFT+HOME clears the screen and homes the cursor at cell 0 (machine stays usable after); CRSR-DOWN at the bottom row scrolls the screen up one row, cursor keeping row and column; typing in the bottom-right cell scrolls too (cursor → 24,0); CRSR-RIGHT wraps to the next row at col 0; the 2001 editor scrolls UP only — SHIFT+CRSR-DOWN (up) at row 0 is a no-op (no scroll-down, full masked screen diff empty). HOME alone moves the cursor only (milestone 29). Verified: 192 tests, 8 skips.
- [x] **31.** Acceptance: `10 PRINT "HELLO"` / `RUN` on the 2001 (`tests/test_keyboard.py`, full program entry + LIST-free RUN through the ROM editor)
- [x] **32.** Same acceptance on the 3032 — the milestone-49 S4 gate on the BASIC 2, no-CRTC machine (edit-2-n.901447-24 editor, 32K Bus2001) [C, single fresh-boot session: authentic `### COMMODORE BASIC ###` / ` 31743 BYTES FREE` banner, boot 20M steps, type `10 PRINT"HELLO"`, RUN (prints HELLO), then immediate PRINT 9 (prints ` 9`); READY. after both]. ROM unblock [C]: the BASIC 2 set (basic-2-c000.901465-01 / basic-2-d000.901465-02 / edit-2-n.901447-24 / kernal-2.901465-03) recovered from a public GitHub mirror of the zimmers firmware directory, md5-matched against the manifest. Keymap law [C, empirical hold-every-(row,col) probe on the booted 3032]: the 3032 uses the SAME graphics matrix as the 4032 — letters echo the shifted-letter screen set $01-$1A, digits/punctuation echo ASCII, `@[\]^_` echo $00/$1B-$1F, and the four PETdoc-disputed positions (0,4)/(1,4)/(1,3)/(1,2) echo `(` `)` `\`($1C) `'` exactly like the 901498-01 editor (two different ROM editors agreeing settles it: PETdoc's legends there describe neither editor — corrupt-column theory from milestone 26 confirmed). Machine._keymap now selects KEYMAP_4032 for a 32K Bus2001 (the 3032), RETURN (6,5) / SHIFT (8,0) unchanged; Bus40xx subclasses excluded from the branch so the 4032/8032 selection is untouched. Verified: 294 tests, 5 skips (4 new: Test3032BASICAcceptance + TestKeymapSelection.test_3032_graphics).
- [x] **33.** Same acceptance on the 8032 — the milestone-49 gate (S4) on Rung C [C, single fresh-boot session: boot 20M steps, type `10 PRINT"HELLO"` (through the shifted-quote path), RUN (prints HELLO), then immediate PRINT 9 (prints ` 9`); READY. after both]. Pre-proven by the milestone-27 type_text work; this is the formal acceptance record — no new emulation code. Note the shifted characters (`"`), the business RETURN (3,4) and the 80-column screen all participate in the gate. Verified: 282 tests, 5 skips (2 new: Test8032BASICAcceptance in tests/test_keyboard.py).
- [x] **34.** Key-matrix unit tests for all three layouts — the per-layout structure suites (TestMatrix2001, Test4032MatrixStructure, Test8032MatrixStructure) were already in place; milestone 34 adds the cross-layout tier in tests/test_keyboard.py, all ROM-independent (0.01s): `TestMatrixCrossLayout` asserts the 10x8 grid is complete on every layout, the shared special laws (STOP (9,4), exactly two SHIFTs, exactly one RETURN per layout), the documented divergences (RETURN (6,5) chiclet/graphics vs (3,4) business; SHIFT (8,0)/(8,5) vs (6,0)/(6,6)), full-uppercase-set typeability per layout (incl. the 8032's SHIFTED map), and no duplicate glyph labels (the 8032's calculator-block/keypad digit duplication as the documented exception); `TestKeymapSelection` asserts Machine.type_text picks the right keymap + RETURN + SHIFT positions per bus (2001 chiclet / 4032 graphics / 8032 business, shifted map only on the 8032). The empirical per-layout echo tiers (TestTypeThroughEditor, Test4032KeyboardEmpirical, Test8032KeyboardEmpirical) sit above these as the ROM-level proof. Verified: 290 tests, 5 skips (8 new).

## S3 — Cassette

- [x] **35.** ROM SAVE routine capture: pulse law recorded from the write routine (Ace method) — [C] captured from the booted 2001 kernal by tracing the interrupt-driven writer: write line = VIA ORB ($E840) bit 3 toggled per pulse, widths via T2 latch per pulse ($E848/$E849): leader $78, data-0 $60, data-1 $B0, marker $0110. Block = leader (54271/10751 pulses) → 9-unit countdown $89..$81 → 192 raw data byte units (marker pair + sync pair + LSB-first bit/complement pairs + 2-pair $0265-checksum trailer) → $F6=XOR-of-block unit → end run. Law documented in `pet/cassette.py`, enforced by `tests/test_cassette.py` (SAVE"ZZZZZZZZ" waveform decoded end to end, incl. trailer checksum law and both blocks). Also: PIA1 PA bit 4 = cassette sense (pulled low when pressed; the old stub hardwired 0xF0 so the $F85D wait could never exit) and the VIA gained a T2/ACR model (required — one pulse per T2 IRQ). Verified: 201 tests, 8 skips.
- [x] **36.** Datasette motor/sense line model completed (`pet/cassette.py`) — [C] empirical: sense = PIA1 PA bit 4 (device 1) / bit 5 (device 2), active low; the 2001 kernal never drives a motor relay (PB4 constant 1 across all ~74k ORB writes of a traced SAVE; PB5 toggling is the video-sync input read back via the $FC11 read-modify-write)
- [x] **37.** Tape encode: SAVE a BASIC program to a container from real ROM output — [C] copy law discovered: every block is written TWICE (kernal $FD=2; copy 1 countdown $89..$81, copy 2 $09..$01), so SAVE = header x2 then the program block x2 from $0400 (short final block, raw RAM bytes + XOR-of-data unit); header data = 01, start lo/hi, end lo/hi, filename, spaces. PTAP v1 container (magic, u16 version, u32 pulse count, per-pulse u16 T2 latch) in `pet/cassette.py` (encode_container/decode_container); `tests/test_cassette.py` verifies a full 4-copy SAVE"PROG" of 10 PRINT"HI" end to end from the container. Verified: 215 tests, 8 skips.
- [x] **38.** Tape decode: leader/sync/block/checksum reader — read_tape in pet/cassette.py walks a latch stream (or PTAP container) end to end: leader floor, marker/sync unit structure, countdown identification ($89.. = copy 1, $09.. = copy 2), the $0265 trailer-parity law spanning countdown+data+XOR units, the per-copy XOR-of-data unit, end-run delimiters, copy-pair matching and header parsing (filename, start/end). Raises ValueError on any law violation; returns a Tape (blocks, pairs, filename, start, end, data payload). Tests: real 4-copy SAVE"PROG" reconstructs the tokenized 10 PRINT"HI" line, container-direct read, a fully synthetic tape round trip, and rejection of corrupt pulses / wrong XOR / missing leader / unpaired copies. Verified: 222 tests, 8 skips.
- [x] **39.** LOAD round trip on the 2001 — Bus2001.play_tape(latches) replays a captured SAVE latch stream as a physical tape: one level period = latch + 56 cycles, the read line strobes PIA1 CA2 per pulse and falling edges set IRQA2, which drives the kernal load handler ($F95F measures T2 between edges, restarts T2 to $FFFF per entry, the $F98C-$F9B8 band chain classifies leader/short/marker windows, $E7 adapts ±1 per window, $F92E arms the VIA T1 watchdog, $EB flags block-found and $0266/$026C stage the phase-2 decode). Two laws settled the decode [C]: the read line idles HIGH (the writer's first EOR #$08 drops ORB bit 3 from 1), and the two gap latches ($3400/$3410, armed by bare STA $E849 at $F8F6 with no EOR) advance tape time without toggling the line — gap entries phantom-flip the reader's pulse-pair parity and deadlock the program-block decode; with both laws, all four block markers land on odd toggle-events (54272/62514/81508/82630). Tests: full SAVE"PROG"/LOAD"PROG" two-machine round trip (RAM byte-identical, screen shows SEARCHING/FOUND/LOADING/READY), idle-high law, gap no-toggle law, header search-buffer retention, and the no-tape SEARCHING-forever error path. Verified: 228 tests, 8 skips.
- [ ] **40.** LOAD round trip on the 4032 (BASIC 2 header conventions)
- [x] **41.** LOAD round trip on the 8032 (BASIC 4 header conventions) — `Test8032TapeRoundTrip` in tests/test_cassette.py [C]: the BASIC 4 kernal SAVE/LOAD waveform is the same law as the 4032 (m48), re-verified on the 8032 — the latch stream opens with the $3400 motor-start gap, one bare-gap entry before the second leader, $78 leader (>60k pulses), $B0/$60 data pairs, $0110 block markers. `play_tape` needed NO reader changes (machine-independent: PIA1 CA2 falling-edge windows + VIA T2 watchdog decode); the capture replays on a second fresh-boot 8032 through the business-keyboard typed `LOAD"PROG"` (shifted-quote path). Screen sequence PRESS PLAY ON TAPE #1 / SEARCHING FOR PROG / FOUND PROG / LOADING / READY. all present; RAM $0400 byte-identical between saver and loader (00 0B 04 0A 00 99 22 48 49 22 00 …, BASIC 4 $AA program tail). Verified: 297 tests, 5 skips (3 new).
- [x] **42.** VERIFY round trip — [C] the 2001 BASIC 1 kernal has VERIFY: with the program resident in RAM and the saved tape played back, the full sequence prints PRESS PLAY ON TAPE #1 / SEARCHING FOR PROG / FOUND PROG / VERIFYING / OK / READY., and the RAM image is left byte-identical (VERIFY never writes to the program area). Reuses the milestone-39 play_tape harness; covered in tests/test_cassette.py TestVerifyAndErrors.
- [x] **43.** Edge cases — [C] empirical, live-path (tests/test_cassette.py TestVerifyAndErrors): +20000 extra leader pulses before the first block still load (the reader resyncs on the block leader); a tape truncated after the header copies leaves the machine in SEARCHING forever (FOUND PROG only prints once a program block completes, so a header-only tape finds nothing at all); a data pulse flipped in program copy 1 alone still LOADs (classic Commodore copy-retry: a bad copy is abandoned for the next); the same data corruption in BOTH copies fails the $0265 trailer parity and prints ?LOAD ERROR then READY. — the real BASIC 1 error message is ?LOAD ERROR, not the generic ?ERROR the ladder guessed
- [x] **44.** S3 exit — golden tapes committed under tests/golden/: prog-hi.ptap.b64 (the PTAP v1 container of the 83754-latch SAVE"PROG" of 10 PRINT"HI", base64 because the push tooling carries text only) plus MANIFEST.txt with the container sha256 (0a905fae...) and the decoded payload. Tests (TestGoldenTapes) verify the committed golden decodes, hashes and reads back the tokenized program, and that the committed artifact itself LOADs on a fresh machine. S3 on the 2001 is closed: capture (35) → motor/sense (36) → encode (37) → decode (38) → LOAD (39) → VERIFY (42) → errors (43) → golden (44). 235 tests, 8 skips.

## S4 — Rung B (4032)

- [x] **45.** 4032 bus (Bus40xx, 32K, 1K screen, I/O remap)
- [x] **46.** BASIC 2 boot to `READY.`
- [x] **47.** 4032 keyboard remap verified — MATRIX_4032/KEYMAP_4032 in pet/keyboard.py: the graphics keyboard descends from the chiclet (same PIA1 PA row-select / PB active-low column scan) and keeps every special key at its chiclet position (HOME (0,6), CRSR (0,7)/(1,6), DEL (1,7), RETURN (6,5), both SHIFTs (8,0)/(8,5), STOP (9,4), REVERSE (9,0)) [C, petindex cross-check + empirical]. Glyph law [C, verified by holding each position on the booted BASIC 4 editor and reading the echoed byte]: letters echo the shifted-letter set $01-$1A with shift+letter giving ASCII $41-$5A (the 2001 milestone-25 law); @[\]^_ echo $00/$1B-$1F; digits/punctuation echo ASCII; shift+digit and shift+punctuation give distinct PET graphics glyphs ($60-$7F — dedicated punctuation keys, not shifted digits: shift+! = $61, shift+1 = $71, shift+, = $6C, shift+space = $60). Machine.type_text auto-selects the keymap (Bus40xx with a 1K screen = 4032; 8032 business keyboard pending milestone 27). Also noted [C]: holds longer than ~120k cycles cross the BASIC 4 editor's auto-repeat boundary and double-echo — type_text's 60k hold law matters on Rung B too. End-to-end: PRINT 9 evaluates on the real editor. Verified: 242 tests, 5 skips (7 new).
- [x] **48.** Tape round trip at 32K (S3 acceptance on Rung B) — the BASIC 4 kernal SAVE uses the same waveform + gap law as the 2001 (milestone 39), re-verified empirically [C]: captured latch stream shows the $3400 motor-start gap, $78 leader, $B0/$60 data pairs, $0110 block markers, and one bare-gap entry ($3478, before the second leader, same ≥$1000 no-toggle class as the 2001's $3410). No reader changes were needed: play_tape replays the capture on a second 4032 and the kernal's own LOAD handler (PIA1 CA2 falling-edge windows, VIA T2 watchdog) decodes it. Screen sequence PRESS PLAY / SEARCHING FOR PROG / FOUND PROG / LOADING / READY. all present; RAM $0400 byte-identical between saver and loader (00 0B 04 0A 00 99 22 48 49 22 00 …; note BASIC 4 fills the program tail with $AA where BASIC 1 used $24). Verified: 245 tests, 5 skips (3 new, tests/test_cassette.py Test4032TapeRoundTrip).
- [x] **49.** `PRINT 9` + `10 PRINT "HELLO"`/RUN acceptance on 4032 — the full S4 acceptance on Rung B, on the real BASIC 4 interpreter [C, single session: boot (20M steps), type `10 PRINT"HELLO"`, `RUN`, then immediate `PRINT 9`]: the program stores, RUN executes it and prints HELLO, immediate PRINT 9 prints ` 9`, and the editor returns to READY. after both. No new emulation code — milestone 47's keymap and hold law carry the whole gate; this is the acceptance record. Verified: 247 tests, 5 skips (2 new, Test4032BASICAcceptance in tests/test_keyboard.py: RUN/HELLO/READY and PRINT 9).
- [x] **50.** Port-table conformance test for Rung B vs PETdoc — `tests/test_ports.py` (23 tests, raw-bus, no boot) asserts the curated PETdoc law in `docs/pet/port-tables.md` on the 4032 bus [C]: chip-select decode (offset bit 4 PIA1 / bit 5 PIA2 / bit 6 VIA / bit 7 CRTC; register = offset & 3 / & $0F, incl. the $E815-style aliases and the overlapping-select AND-on-read law, e.g. $E85D = VIA IFR AND PIA1 CRB); PIA1 PA = row select + cassette-sense bits pulled low when PLAY pressed, PB = active-low row data through the ghost-key matrix; 6821 DDR gating (CRA bit 2); VIA T1 counter/latch split (6522 regs 4-7) with the [C] read-T1C-lo-clears-IFR-bit-6 law; IFR/IER law; PB bit 5 = video sync in; PB6/PB7 (NRFD/DAV) read HIGH when released (bus-terminator law); PB3 = cassette write line; CRTC address/data register pair incl. the bit-7 alias decode ($E8A0/$E8A1); memory map (RAM, screen at $8000, not mirrored past $83FF on the 4032, ROM writes ignored). One conformance fix to pet/io.py: the VIA now implements T1 latch-only registers 6/7 (readback + latch-without-reload writes), previously returning $FF and discarding writes. Verified: 270 tests, 5 skips (23 new).

## S5 — Rung C (8032)

- [x] **51.** 8032 boot (BASIC 4, 2K screen)
- [x] **52.** Screen decoding for 80-col
- [x] **53.** CRTC register model: programmable 80x25 reprogram honored (`pet/crtc.py` real model) — real MOS 6545 register model in `pet/crtc.py` (18-register file, per-register write masks, address/data pair, full readback per the port-test law), replacing the Bus40xx inline stub. Empirical capture [C, boot spy on $E880/$E881, 36 writes each]: both editors push the full R0-R17 file at power-up; geometry derives from the program — columns (R1), rows (R6), scanlines/char (R9+1), start address (R12/R13), cursor (R14/R15). THE 40-COL TRAP honoured [S PETdoc, confirmed by capture]: the 8032 programs R1=$28 like the 4032 — 80 columns come from the board's shifted video address lines + doubled fetch, so display_columns = R1 x 2 with two_byte_fetch=True (wired by 2K screen). START-ADDRESS MAP [C]: R12/R13=$1000 == screen offset 0; byte offset = (start-$1000) x (2 on the 8032); one editor row = +40 raw = +40/+80 bytes. Reprogram is honoured: a live R1 or R12/R13 change moves the derived geometry and `Machine.screen_text` reads through the CRTC window (wrapping through screen RAM). The PET killer poke is harmless by construction. Note [C]: the 901498-01 editor soft-scrolls (copy) — R12/R13 unchanged after 30 PRINTs; the window law governs any program that uses it. Verified: 310 tests, 5 skips (11 new: tests/test_crtc.py, model + boot-capture tiers).
- [x] **54.** CRTC power-up defaults per S0 curation — the captured power-up register programs curated into `docs/pet/port-tables.md` (full R0-R17 tables for the 4032 901498-01 and the 8032 901474-04, the 40-col trap and the start-address map recorded as the S0 artifacts; the 6545 powers up undefined, so the ROM program is the default that matters). Pinned by tests/test_crtc.py `TestCRTCBootProgram` (both boots reproduce the table exactly). Verified: 310 tests, 5 skips (with milestone 53).
- [ ] **55.** Screen clear residue rows at boot (CRTC-dependent loop) verified
- [x] **56.** Business-keyboard acceptance on 8032 — `Test8032KeyboardAcceptance` in tests/test_keyboard.py, the formal record [C]. The keyboard itself was already proven piecewise: the matrix extracted empirically (m27), the BASIC gate typed through it (m33), the typed LOAD round tripped (m41), and the cross-layout structure/keymap-selection tiers are ROM-free (m34). This gate closes the loop with lines that exercise the SHIFTED map — keys with no unshifted legend — on the real editor, single fresh-boot session: `?` types as SHIFT (6,0) + `/` (8,6) and BASIC evaluates it as PRINT (prints HELLO); `*` types as shift+`;` (9,5) and `PRINT 6*7` prints ` 42`; READY. after both. No new emulation code. Verified: 299 tests, 5 skips (2 new).
- [ ] **57.** BASIC 4 disk commands fail gracefully without device (`?DEVICE NOT PRESENT`)
- [ ] **58.** Rung C full S1-S5 gates green on 8032

## S6 — IEEE-488 disk

- [x] **59.** Protocol ground truth decoded from the Waterloo ROM (inverted data, handshake lines)
- [x] **60.** VIA PB released-high law (bus terminators)
- [x] **61.** `IEEE488Device` + `VirtualDrive` skeleton (`pet/ieee488.py`)
- [x] **62.** Presence law (NDAC/NRFD low after ATN, else "Device not present")
- [x] **63.** Byte-out handshake (controller side verified end-to-end)
- [x] **64.** Byte-in handshake, LISTEN/TALK transaction with device 8
- [x] **65.** Synthetic `setup` (64 bytes) served and read back (`tests/test_ieee488.py`)
- [x] **66.** D64 container parser: geometry, BAM title, directory chain, T/S file reads (`pet/d64.py`, `tests/test_d64.py`)
- [x] **67.** D80 container parser (8050 dialect per Schepers: 77-track zones 29/27/25/23, header 39/0, dir from 39/1 with entries at byte 0, fields +2 vs D64; D82 [TBD]) + `VirtualDrive.mount_image/mount_d64/mount_d80` container mounting (`pet/d80.py`, `pet/ieee488.py`, `tests/test_d80.py`, `tests/test_ieee488.py`)
- [ ] **68.** File-name resolution law completed (`disk/1. <name>`, `,PRG` secondary addresses) against a real image
- [ ] **69.** Waterloo image acquisition + fingerprint (zimmers `pub/cbm/pet/SuperPET/`: Waterloo-Language-1/2.d64, sp9000lang.d80, the No6702 variants) under the disk-image policy
- [ ] **70.** Serve the genuine `setup` file from Waterloo-Language-1.d64 through the handshake
- [ ] **71.** Waterloo file-image format decoded (what the monitor expects after the read — the current S6 [TBD])
- [ ] **72.** Boot a Waterloo language (BASIC first) from disk — the Rung E headline acceptance
- [ ] **73.** Same for at least one more language (FORTRAN or Pascal)
- [ ] **74.** 6502-side device 8 wiring (BASIC 4 LOAD/DIRECTORY on the 8032)
- [ ] **75.** D64/D80 write path (SAVE to disk from BASIC 4)

## S7 — Frontend + polish

- [ ] **76.** Headless controller API finalized (frame scheduler, interrupt cadence ledger)
- [ ] **77.** Tkinter GUI: ROM picker per rung with md5 gate
- [ ] **78.** GUI: keyboard window + keysym tables for all three matrices
- [ ] **79.** GUI: tape mount/record with auto-play on loader entry
- [ ] **80.** GUI: monitor window classifying idle loops (Ace law)
- [ ] **81.** GUI: screenshot pipeline (PPM/SVG, white-on-green)
- [ ] **82.** State snapshots (save/restore full machine state)
- [ ] **83.** Cross-run determinism test (golden boot logs per rung)
- [ ] **84.** Speed: profile and keep boot under the accepted budget
- [ ] **85.** S7 exit: full ladder demonstrable from the GUI, every rung

## Rung D — 8096

- [x] **86.** $FFF0 control-register bus law (`pet/bus_8096.py`)
- [x] **87.** Boot-as-8032 verified (ROM never enables banking at power-up)
- [ ] **88.** Banking law exercised: BASIC program >32K with block select + write-protect bits
- [ ] **89.** I/O and screen peek-through bits verified under banking

## Rung E — SuperPET residuals

- [x] **90.** MC6809 core with lockstep-verified semantics
- [x] **91.** 6809-space bus + Waterloo boot to menu
- [x] **92.** Keyboard command dispatch (`Loading 'disk/1. ...'` → `Program not found` → redraw)
- [ ] **93.** 6702 dongle law (blocked on evidence; No6702 disk variants are the workaround)
- [ ] **94.** CPU switching via $EFF8 syslatch (blocked on a driver program; no ROM evidence)
- [ ] **95.** $9xxx banked RAM exercised (64K RAM test under the bank register)
- [ ] **96.** 6809 cycle counts + functional-suite gate (Dormann analogue)

## Reading the ladder

The critical path to the headline result (a Waterloo language booting on
the SuperPET) is **67 → 70 → 71 → 72**: D80 parser, real image served,
post-load format decoded, language boots.  Items 93/94 are parked pending
evidence; the No6702 language-disk variants sidestep the dongle law
entirely (milestone 69).
