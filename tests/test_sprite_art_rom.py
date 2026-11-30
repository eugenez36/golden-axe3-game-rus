"""ROM-gated: the sprite art 080000-0EA6B8, walked the way the game reads it.

Three structures of the game decide where each character's tiles are and which
palette line draws them:

* the DMA lists: 008D16 queues an object's frame through the pointer table
  008CA6 (20 lists, by object +$17); each frame is 6-byte entries
  [length lo, length hi, source lo, mid, hi (in words), VRAM tile];
* the class table 030D66 (read at 00779E): each class's list and palette line;
* the RAM-art table 00C320 (read at 00C310): the Nemesis blocks unpacked to
  FF0000 for the classes whose lists read Work RAM;
* the stage load lists (6-byte entries [VRAM address][Nemesis block]) and the
  power-on load at 0002A2: the blocks unpacked straight into VRAM.

The map's segments must agree with all three: every ROM entry of a list starts
inside its character's block on a whole tile, and each block's display palette
is the line its class is drawn with.
"""

import pytest

from ga3 import nemesis

pytestmark = pytest.mark.rom

LIST_TABLE = 0x008CA6  # lea $8ca6(pc),a4 at 008D48
CLASS_TABLE = 0x030D66  # lea $30d66.l,a4 at 00779E
RAM_ART_TABLE = 0x00C320  # movea.l $c320(pc,d0.w),a0 at 00C310
RAM = 0xFF0000

# list number -> the segment holding its tiles (None: it reads Work RAM)
LIST_SEGMENT = {
    0: "art_proud", 1: "art_proud", 2: None, 3: "art_kain", 4: "art_chronos",
    5: "art_class5", 6: "art_sarah", 7: "art_class6", 8: None, 9: None, 10: None,
    11: "art_class10", 12: "art_class11", 13: None, 14: None, 15: "art_class11",
    16: "art_objects", 17: "art_objects", 19: "art_list19",
}  # fmt: skip
# palette line (object +$0D bits 0-1) -> the display palette of a block drawn with it
LINE_PALETTE = {0: "pal_lines/1", 1: "pal_lines/0", 2: "pal_pool/0"}


def _offsets(rom, base):
    """Word offsets from ``base``; the table ends where its lowest target starts."""
    offs, at, low = [], base, None
    while low is None or at < low:
        offs.append(rom.u16(at))
        low = min(low or base + offs[-1], base + offs[-1])
        at += 2
    return offs


def _entry(rom, at):
    """(source, length in bytes) of a DMA entry, or None past a frame's last entry."""
    b = rom.data[at : at + 6]
    length = (b[1] << 8 | b[0]) * 2
    src = (b[4] << 16 | b[3] << 8 | b[2]) * 2
    # register 23 bit 7 would turn the transfer into a fill or a copy: not an entry
    if not length or b[4] & 0x80 or not (0x080000 <= src < 0x100000 or src >= RAM):
        return None
    return src, length


def _list_entries(rom, n):
    """Every DMA entry of list ``n``: each frame runs to the next frame or a non-entry."""
    base = rom.u32(LIST_TABLE + 4 * n)
    starts = sorted({base + off for off in _offsets(rom, base)})
    out = []
    for i, at in enumerate(starts):
        stop = starts[i + 1] if i + 1 < len(starts) else None
        while stop is None or at < stop:
            e = _entry(rom, at)
            if e is None:
                break
            out.append(e)
            at += 6
    return out


def _classes(rom):
    """(list, palette line) of each class, as 00779E copies them to +$17 and +$0D."""
    return [
        (rom.data[CLASS_TABLE + off + 18], rom.data[CLASS_TABLE + off + 19])
        for off in _offsets(rom, CLASS_TABLE)
    ]


def test_the_code_reads_the_tables_where_the_test_looks(baserom):
    assert baserom.u16(0x008D48) == 0x49FA  # lea d16(pc),a4
    assert 0x008D4A + (baserom.u16(0x008D4A) - 0x10000) == LIST_TABLE
    assert baserom.u16(0x00779E) == 0x49F9 and baserom.u32(0x0077A0) == CLASS_TABLE
    assert baserom.u32(0x0077C0) == 0x115C0017  # move.b (a4)+,$17(a0)
    assert baserom.u32(0x0077CE) == 0x1140000D  # move.b d0,$d(a0)
    assert baserom.u16(0x00C310) == 0x207B  # movea.l d8(pc,d0.w),a0
    assert 0x00C312 + baserom.data[0x00C313] == RAM_ART_TABLE


def test_every_rom_entry_starts_on_a_whole_tile_of_its_block(project, baserom):
    crossing = []
    for n, name in LIST_SEGMENT.items():
        entries = _list_entries(baserom, n)
        assert entries, f"list {n} is empty"
        rom_entries = [(s, ln) for s, ln in entries if s < RAM]
        if name is None:
            assert not rom_entries, f"list {n} should read Work RAM only"
            continue
        seg = project.map.by_name(name)
        for src, length in rom_entries:
            assert seg.start <= src < seg.end, f"list {n}: {src:06X} outside {name}"
            assert (src - seg.start) % 32 == 0, f"list {n}: {src:06X} not on a tile of {name}"
            if src + length > seg.end:
                crossing.append((n, src, length))
    # Sarah's one long entry reads three of Kain's first tiles
    assert crossing == [(6, 0x0AD250, 0x120)]


def test_the_sprite_blocks_tile_080000_to_0EA6B8(project):
    segs = [s for s in project.map.segments if 0x080000 <= s.start < 0x0EA6B8]
    assert segs[0].start == 0x080000 and segs[-1].end == 0x0EA6B8
    for a, b in zip(segs, segs[1:], strict=False):
        assert a.end == b.start, f"gap or overlap between {a.name} and {b.name}"
    assert {s.type for s in segs} == {"tiles4bpp", "nemesis"}


def test_each_block_shows_the_palette_line_its_class_is_drawn_with(project, baserom):
    classes = _classes(baserom)
    assert len(classes) == 15  # the classes of walk_speed and move_speed
    lines = {}
    for lst, line in classes:
        lines.setdefault(lst, set()).add(line)
    lines[0] = lines[1]  # list 0 is list 1's pointer, used without a class
    lines[15] = lines[12]  # list 15 is list 12's pointer
    lines[16] = lines[17] = {2}  # 007E0C / 007E88: move.b #2,$d(a0)
    assert baserom.u32(0x007E12) == 0x117C0002 and baserom.u16(0x007E16) == 0x000D
    assert baserom.u32(0x007E8E) == 0x117C0002 and baserom.u16(0x007E92) == 0x000D
    lines[19] = {2}  # 0061B8-0061C0: andi.b #4,d0; ori.b #2,d0; move.b d0,$d(a0)
    assert baserom.u32(0x0061BC) == 0x00000002 and baserom.u32(0x0061C0) == 0x1140000D
    assert baserom.u32(0x0061D8) == 0x117C0013  # move.b #$13,$17(a0)
    for n, name in LIST_SEGMENT.items():
        if name is None:
            continue
        (line,) = lines[n]
        assert project.map.by_name(name).get("palette") == LINE_PALETTE[line], name


def test_the_ram_art_blocks_are_what_the_ram_lists_read(project, baserom):
    blocks = [baserom.u32(RAM_ART_TABLE + 4 * i) for i in range(5)]
    reads = {0: [10], 1: [8], 2: [9], 3: [2], 4: [13, 14]}  # $C77E -> lists
    for i, start in enumerate(blocks):
        seg = project.map.by_name(f"nem_{start:06X}")
        assert seg.type == "nemesis" and seg.start == start
        tiles = nemesis.info(baserom.data, start)["tiles"]
        assert tiles == seg.get("tiles")
        for n in reads[i]:
            top = max(s + ln for s, ln in _list_entries(baserom, n))
            assert top == RAM + 32 * tiles, f"list {n} reads up to {top:06X}"


def test_the_vram_blocks_are_where_the_load_entries_send_them(project, baserom):
    # stage load lists: [word VRAM address][long Nemesis block]
    for entry, vram in ((0x0356EA, 0x5780), (0x035406, 0xF780), (0x035506, 0x2640)):
        assert baserom.u16(entry) == vram
        seg = project.map.by_name(f"nem_{baserom.u32(entry + 2):06X}")
        assert seg.type == "nemesis"
    # power-on: VRAM D000 (command 50000003), lea $e9626.l,a0, jmp 0FFB24 (NemDec to VRAM)
    assert baserom.u16(0x000298) == 0x23FC and baserom.u32(0x00029A) == 0x50000003
    assert baserom.u16(0x0002A2) == 0x41F9
    assert project.map.by_name(f"nem_{baserom.u32(0x0002A4):06X}").type == "nemesis"
    assert baserom.u16(0x0002A8) == 0x4EF9 and baserom.u32(0x0002AA) == 0x0FFB24
