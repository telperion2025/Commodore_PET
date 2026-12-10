"""Waterloo file-image block format (milestone 71).

What the SuperPET microMonitor expects to receive after the IEEE-488
read: the loaded file is a sequence of fixed-header blocks, terminated
by an end block.  Decoded empirically from the genuine Waterloo disks
(m69 set: sp9000lang.d80, sp9000tut.d80, the v1 and v2 language d64s)
and cross-checked [S] against the working SuperPET emulator badline
(elektronaut/badline, waterloo_traps_spec.rb, PR #819), whose synthetic
menu-loaded program uses exactly this layout.

Block record (milestone 71 [C, empirical]):

    byte 0-1   load address, BIG-ENDIAN (the m70 note read the LOADER
               header 70 00 as $0070; the endian law corrects it: $7000)
    byte 2-3   byte count of the data, BIG-ENDIAN
    byte 4     flag: $00 = flat load at the stated address (LOADER at
               $7000); $01 = load through the 4K bank window at $9000
    byte 5     bank number (0..15) for flag-$01 blocks: the SuperPET's
               64K board is 16 banks of 4K mapped one at a time at $9000
               through the bank latch at $EFFC.  Flag-$00 blocks carry 0.
    byte 6..   data (count bytes)

End block (the load terminator): 00 00 00 00 02 00 (address 0000,
count 0000).  Every genuine program file carries one further trailing
byte after the end block (LOADER: 01, EDIT: ff, BASIC: 97, ...); its
semantics stay [TBD] â badline's synthetic file omits it and the
loader still completes the load, so the parser accepts 0 or 1 trailing
byte and reports it.

Non-program files (APL workspaces apl.* with headers 0a 82 / 00 36,
text files, hd.map) are NOT block images; parse_file_image raises
WaterlooFormatError on them.
"""

END_BLOCK = b"\x00\x00\x00\x00\x02\x00"
FLAG_FLAT = 0x00
FLAG_BANK = 0x01
BANK_WINDOW = 0x9000
BANK_SIZE = 0x1000


class WaterlooFormatError(ValueError):
    """The bytes are not a Waterloo block-format file image."""


class Block(object):
    """One load record: address, count, flag, bank, data."""

    __slots__ = ("addr", "count", "flag", "bank", "data")

    def __init__(self, addr, count, flag, bank, data):
        self.addr = addr
        self.count = count
        self.flag = flag
        self.bank = bank
        self.data = data

    def __eq__(self, other):
        return (isinstance(other, Block)
                and (self.addr, self.count, self.flag, self.bank, self.data)
                 == (other.addr, other.count, other.flag, other.bank,
                    other.data))

    def __repr__(self):
        return "Block(addr=$%04x count=%d flag=%%02x bank=%d%" % (
            self.addr, self.count, self.flag, self.bank)


def parse_file_image(data):
    """Parse a Waterloo block-format file image.

    Returns (blocks, trailing) where blocks is the list of Block
    records (in file order, end block excluded) and trailing is the
    0-2 bytes after the end block (b"" when the file ends with the
    end block, badline-style).

    Raises WaterlooFormatError on a malformed or non-block image.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise WaterlooFormatError("[H[XYÙH]\ÝH]\ÈB]HH]\Ê]JBÙHØÚÜÈH×BÚ[HYNYÙ
È[]JNZ\ÙHØ]\ÛÑÜX]\ÜØÚÈXY\[Ø]Y]ÙÙ]	Y	HÙBXY\H]VÛÙÙ
ÈBYXY\OHSÐÐÒÎÙ
ÏHXZÂYH
XY\ÌH
HXY\ÌWBÛÝ[H
XY\ÌH
HXY\Ì×BYÈHXY\ÍB[ÈHXY\ÍWBYYOHÜÛÝ[OHZ\ÙHØ]\ÛÑÜX]\ÜYØÚÈXY\	\È]ÙÙ]	Y	H
XY\^

KÙJBYÙ
È
ÈÛÝ[[]JNZ\ÙHØ]\ÛÑÜX]\ÜØÚÈ]H[Ø]Y]ÙÙ]	Y	HÙBØÚÜË\[
ØÚÊYÛÝ[YË[Ë]VÛÙ
ÈÙ
È
ÈÛÝ[JJBÙ
ÏH
ÈÛÝ[\ÝH[]JHHÙY\ÝZ\ÙHØ]\ÛÑÜX]\ÜY]\ÈY\H[ØÚÈ	H\Ý
BZ[[ÈH]VÛÙB]\ØÚÜËZ[[ÂY\×ØØÚ×Ú[XYÙJ]JNÚX\ÛYÙ\ÈH\ÝØÚÈXY\ÛÚÈÙ[Z[OÂHÙ[Z[HÙÜ[H[\ÈÛHMH\ÚÜÈÜ[Ú]H]ÐQTØÚÈ
Y	Ì
HÜH[ÙYÙ\[ØÚÈ
Y	LYÈJKYÝ\Ú[Ý[ÙJ]K
]\Ë]X\^JJHÜ[]JH]\[ÙB]HH]\Ê]JBYH
]VÌH
H]VÌWB]\Y[
ÌL
H[]VÍH[
JB