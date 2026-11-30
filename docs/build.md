# Build pipeline

```text
baserom/ga3.bin ──ga3 extract──▶ assets/ ──ga3 build──▶ build/ga3.bin + build/ga3.ips
                                    ▲                          │
                              your edits                 ga3 verify ── roms.sha1
```

Everything is driven by `rom_map.yml`. Each segment names a type; the type
selects a handler in `src/ga3/assets/` that knows how to extract that byte range
into files and how to put the files back.

## Extract

`ga3 extract` (or `make extract`) reads the base ROM, checks its SHA-1 against
the map, and writes every segment:

| Type                           | Written                                                                                                                                                                                             | Committed   |
|--------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------|
| `header`                       | `assets/header/vectors.yml`, `header.yml`                                                                                                                                                           | yes         |
| `text`                         | `assets/text/<segment>.txt`, one record per string                                                                                                                                                  | yes         |
| `nemesis`                      | `<path>` (the exact `.nem` block) + the same stem as `.4bpp` (decoded)                                                                                                                              | `.nem` only |
| `nemesis` + `format: font_art` | `assets/gfx/font/font.txt` (art) + `assets/gfx/nemesis/font.nem`                                                                                                                                    | both        |
| `table`                        | YAML with named values                                                                                                                                                                              | yes         |
| `tiles4bpp`                    | indexed PNG sheets, 512 tiles each                                                                                                                                                                  | yes         |
| `palette`                      | `assets/palettes/<segment>.pal`: 16 colours a palette, `#RRGGBB` and the CRAM word                                                                                                                  | yes         |
| `pcm`, `raw`                   | verbatim                                                                                                                                                                                            | yes         |
| `code`, `data`                 | verbatim `.m68k`; with `strings`, also `assets/text/<segment>.txt`                                                                                                                                  | `.txt` only |
| gaps (`unknown`)               | `assets/raw/unknown_XXXXXX.raw`, ≤ 64 KiB each                                                                                                                                                      | no          |
| `free`                         | nothing (the map records the fill byte)                                                                                                                                                             | —           |
| `patch`                        | nothing (built by `ga3.patches` / `ga3.m68k`); inputs `text/menu_items.txt`, `patches/*.s`, `text/difficulty.txt`, `text/options.txt`, `text/menus.txt`, `data/hero_panel.yml`, `gfx/screens/*.png` | `.txt` only |
| `constants:` (not a segment)   | `assets/<constants.path>` (`data/gameplay.yml`), one value per constant                                                                                                                             | yes         |

`--only SEGMENT…` restricts to named segments; `--png` also renders Nemesis
previews into `build/preview/`; `--rom PATH` extracts from another image
(used once, to port the legacy IPS edits). An explicit `--rom` is used as is,
with a note on stderr when its SHA-1 differs from the map's; only the default
`baserom/ga3.bin` is refused on a mismatch.

## Build

`ga3 build` copies the base ROM into memory and, in map order, asks every
handler to place its asset:

- **Passthrough** types (`code`, `data`, `unknown`) leave the base ROM's bytes
  alone — unless a local `.m68k`/`.raw` file exists, in which case it is copied
  in. That is how a hand-patched routine gets into the build. `free` ranges are
  never written; the build only checks that they still hold their fill byte.
- **Text** records are encoded with the table, checked for length and range,
  and space-padded. Growing a string is refused.
- **Palette** files are read word for word: a colour may be the CRAM word,
  `#RRGGBB` (snapped to the VDP's eight levels) or both in agreement; a
  word with bits 0, 4, 8 or 12–15 set, a wrong count or a missing `line` is
  refused.
- **Nemesis** blocks are the identity-sensitive case. Our packer produces
  smaller output than SEGA's on the 14 small blocks and larger on the five
  sprite blocks, so recompressing an unchanged block would change the image.
  The handler therefore decodes the committed `.nem`, compares with the
  current tiles (`.4bpp` or the font art) and writes the `.nem` verbatim when
  they match. Only edited blocks are recompressed, and a block that no longer
  fits its slot fails the build with the overflow count.
  The `.4bpp` next to a block, when present, is the source of truth for its
  tiles (the build note says which file it used); delete a stale one after
  editing the `.nem` directly.
- **Patch** segments are placed in a slot carved out of verified free space.
  `menu_version` and `menu_items` are generated by `ga3.patches`: the first
  assembles a routine and replaces the six bytes at `hook` with `jmp start.l`,
  the second writes the item strings and repoints the `lea`/`moveq` that read
  them. `kill_counter`, `hero_panel`, `difficulty` and `options` are assembled
  from `assets/patches/*.s` by `ga3.m68k`, one section per slot
  ([patches.md](patches.md)); `strings:` puts a strings file
  (`text/difficulty.txt`, `text/options.txt`) into its own section, and
  `hero_panel` reads `data/hero_panel.yml`. Every edit
  outside a slot is first checked against the bytes the base ROM must hold
  there (`hook_bytes`, `*_was`, `hooks`), so a map that drifted from the code
  fails the build instead of corrupting it; after the build the pipeline checks
  that no later segment overwrote a patch.
- **Header** `auto` fields (checksum, ROM end) are computed last.

Then `build/ga3.bin` is written, an IPS patch against the base ROM is produced,
applied back as a self-check, and saved as `build/ga3.ips`.

### The version in the main menu

`menu_version` draws `V X.YY.ZZZ` (for example `V 0.37.400`) at the bottom
right of the main menu. The version is `ga3.__version__` (`src/ga3/__init__.py`,
kept equal to `pyproject.toml`; `tests/test_version.py` checks both and the
zero-padded form), so a version bump changes the image: rebuild, run
`ga3 verify --update` and commit `roms.sha1` with the bump. Allowed characters
are those of the font: digits, `.`, `-`, Latin `V` (slot `0x40`) and the
Cyrillic letters; the build refuses anything else. `emu/scenes/menu.txt` and
`menu_options.txt` show it.

## Verify

`ga3 verify` checks `baserom/ga3.bin` and `build/ga3.bin` against `roms.sha1`
and re-applies the IPS. `ga3 verify --update` records new or changed hashes,
but only when nothing else is wrong (a missing file or an IPS that does not
reproduce the build still fails); do that in the same commit as any asset
change. `make verify` also runs
`sha1sum -c roms.sha1` so the manifest works without Python.

## Derived-but-committed files

`ga3 assets refresh` regenerates `assets/text/encoding.tbl` (from
`src/ga3/table.py`), `assets/gfx/nemesis/font.nem` (from `font.txt`) and
`docs/rom_map.md`. CI runs it and fails if the result differs from what is
committed.

## Byte identity, in numbers

| Commit                        | `build/ga3.bin`                                                                                                                                               |
|-------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------|
| pristine assets               | `e9538c05…` = the base ROM                                                                                                                                    |
| translation edits ported      | `d2329d84…`; differs from the base only at the checksum, `0179F3–017A0A`, `01D861–01DBA5`, `0EBBDC`, `0EBC29–0EBC2E`                                          |
| menu version (0.3.6)          | `be7f3b21…`; adds the routine at `0116B6–0116E1`, the hook at `014F86` and glyph `V` in the font                                                              |
| text proofreading (#6)        | `77895c70…`; text fixes, glyph `ё`, the main-menu items relocated to `0116F6–011716`                                                                          |
| kill counter (#11)            | `d47cd65f…`; code at `011716–011800`, `05AEAA–05AFC6`, `05B30A–05B41A`, hooks at `000E04`, `000E74`, `00C7F8`, `00F006`, `00F8BC`, `014FF6`                   |
| kill counter to 999 (#21)     | `1bc128b9…`; also «РАНГ» (#16), no counter in a duel (#17), the owner's splash year and header note (#19)                                                     |
| release 0.37.400              | `012e83d2…`; only the menu version line changes                                                                                                               |
| bhi in the kill counter (#25) | `5d074317…`; the kill-counter hooks decide death with `bhi`                                                                                                   |
| 2 MiB build (#27)             | `9ed2e2ff…`; the image grows to 2 MiB of `FF`, the header's ROM end and checksum follow                                                                       |
| hero stats (#28)              | `ac945792…`; patch `hero_panel` at `100000–101FFF`, hook at `016278`                                                                                          |
| slash glyph (#29)             | `b93320b1…`; glyph `/` in slot `3E`, hit / super as «6/18»                                                                                                    |
| difficulty «ЖЕСТЬ)» (#31)     | `58dd06a9…`; patch `difficulty` at `102000–10227F`, hooks at `0152E4`, `00C1BE`, `00C1F6`, `00C1FE`, `00BDBA`, `00C66E`, `00C650`, `00E552`                   |
| БАНКИ МАГИИ (#32)             | `40e686ff…`; patch `options` at `102280–1023FF`, hooks at `0150FE`, `01525A`, `0152C8`, `01543C`, `00E476`; `potions` 0; МЕНЮ's row in `menu.txt`             |
| release 0.37.500              | `5d8d9737…`; against `main`, only the menu version line changes                                                                                               |
| difficulty «ЖЕСТЬ»            | `bcac7c68…`; the smiley at `102011` becomes a space (and the checksum)                                                                                        |
| ЖЕСТЬ copies at the edge      | `bfb7f0db…`; patch `difficulty` section `place` at `102400–1026FF`, `spawn` changed; no new hook                                                              |
| kill counter tiles at DF00    | `253d1795…`; `kill_counter` hud: digits at VRAM `DF00` (tiles `6F8–6FD`), uploaded again every 256 frames                                                     |
| ЖЕСТЬ twice the potions       | `c7528fb0…`; patch `difficulty` section `drop` at `102700–10275F`, hook at `0098B8`                                                                           |
| release 0.37.600              | `440fdd3c…`; against `main`, only the menu version line changes                                                                                               |
| menus in the banner's style   | `c747d542…`; patch `menus` at `102760–10491F`, hooks at `0155BC`, `015842`, `014DDE`, `014388`, `0151CA`, `014EF4`, `0150A8`, `0150CA`, `01598A` and pointers |
| options: 100 ВРАГОВ           | `593b97af…`; a life every 100 kills (patches `options`, `kill_counter`), seven options items, slots at `104920–104BFF`, pointers at `0153D6`, `015422`        |
| release 0.37.700              | `9e8c0a63…`; against `main`, only the menu version line changes                                                                                               |
| prisoners per life            | `87d71ceb…`; patch `kill_counter` section `bonus` reads the game's operand at `010401` for its icons (+4 bytes)                                               |
| release 0.37.800              | `37748e0c…`; against `main`, only the menu version line changes                                                                                               |

`ga3 map --check` confirms the map against the base ROM: Nemesis header fields,
exact block sizes, zero padding, free-space fill bytes, patch hooks and slots, the reset vector, the
header serial and checksum, and that every committed asset file exists.
`ga3 map --check-assets` runs only that last part and needs no ROM (CI uses
it). `ga3 map` prints coverage; `unknown` is the metric to drive down.

## rom_map.yml keys

Every segment has `name`, `start`, `end` (or `size`), `type` and, for asset
types, `path` (relative to `assets/`). Optional keys by type:

| Type           | Keys                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
|----------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| any            | `note` (free text), `evidence` (how the address was proven)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `text`         | `min_len` — shortest run of printable bytes that counts as a string (default 4); `prose` — `[[start, end], ...]` holding real text, the only records `text lint`/`preview` look at; `lint_allow` — `{0xOFFSET: [rule, ...]}` findings kept on purpose                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `code`, `data` | `strings` — `[[offset, length], ...]` of text embedded in the code, with `strings_path` (its strings file); those spans are built from the file, the rest stays a passthrough. `frame_wait` — address of the per-frame VBlank wait (`ga3 lag` breaks on it)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `table`        | `format` (`u8`/`u16`/`u32`), `fields` (one name per entry), `max_hud` (warn when an edited value exceeds it)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `nemesis`      | `tiles`, `xor` (both checked against the block header); with `format: font_art` also `blob` (the derived `.nem`), `first_byte`, `bg`, `ink`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `tiles4bpp`    | `sheet_tiles` (tiles per PNG, default 512), `cols` (default 32), `prefix` (file stem), `palette` (`NAME[/INDEX]` from `assets/palettes/`, or `gray`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `palette`      | `script` — every palette is a whole-line palette script (`F0 \| line`, `00`, 16 words), kept as `[palette N line L]`; `labels` — one comment per palette                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `free`         | `fill` — the byte the whole range must hold                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `patch`        | `routine` (builder in `ga3.patches`), `hook` + `hook_bytes` (six base-ROM bytes, hex, replaced by `jmp`), `fill` (of the free space it occupies); `menu_version` adds `return_to`, `vram_end` (plane A cell just past the text), `attr` (tile attribute word); `menu_items` instead takes `strings_path`, `item_width`, `items`, `items_lea`/`items_was` and `header_lea`/`header_was`/`header_item` (lea displacement words and the strings they pointed at), `width_imm`/`width_was` (the `moveq` that sets the width); an assembled patch takes `patch` (its entry under the top-level `patches:` key: `source`, `symbols`, `hooks`, optionally `glyphs`, `strings` (`{section, path, label}`), `panel` (`{section, art, data, vram, max_tiles}`)) and `section` (the source section placed in this slot) |

The `rom:` block records `title`, `serial`, `size`, `sha1`, `md5`,
`header_checksum` and `entry_point` of the **base** dump; `size`, `sha1`,
`serial`, `header_checksum` and `entry_point` are enforced. `build_size`
(optional, a multiple of 128 KiB up to 4 MiB) expands the built image: the new
bytes are `FF`, segments may lie up to it (the map declares them `free`), the
header's ROM end and checksum follow on save, and the IPS describes the new
space with RLE records (a 1 MiB expansion costs about 140 bytes). This
image uses `build_size: 0x200000`. `palettes:` lists the
emulator CRAM captures under `assets/palettes/` (not build inputs).

`constants:` holds numbers that sit inside code as instruction operands
(`move.b #2,$13c(a0)` sets the spare lives), which a one-byte segment would cut
in half. `path` names the asset file (`data/gameplay.yml`); under `values`,
each constant has `format` (`u8` / `u16`), `sites` — one
`[instruction address, "base-ROM bytes of the instruction", operand offset]`
per instruction that carries it — and `evidence` (required), `note`,
`max_hud` (a warning above it) and `max` (a hard limit: a larger value is
refused by `ga3 balance set` and by the build). `extract` writes the values; `build` checks every instruction
against its base-ROM bytes, writes the operand and notes each changed value;
`map --check` compares the map with the base ROM. `ga3 balance set NAME VALUE`
edits a value; the table is in [rom_map.md](rom_map.md#constants-instruction-operands-values-in-assetsdatagameplayyml).
A site may also be a plain data byte (the magic damage table `0x00F91A`, the
heroes' attack records at `0x0EED40`): the mechanism is the same, the bytes
around the operand are checked and the operand written. A site ending in
`quick` (`[0x0103FA, "5B 29 01 3E", 0, quick]`) is an `addq` / `subq`: the
value is the 3-bit count inside the opcode word (1..8, so `max` is at most 8). `ga3 balance show`
prints every `table` segment's values as well, and `ga3 balance set
TABLE.FIELD VALUE` (`walk_speed.kain_x 0x200`) edits one field of its asset
file; the hero panel (patch `hero_panel`) derives its numbers from these files.
A table may carry `range: [lo, hi]` (a value outside is refused by `balance set`
and by the build) and `hex: true` (values written as `0x..`): `stage_music`,
the song of each stage, has both ([sound.md](sound.md)). A constant takes the
same two keys, `range` instead of `max` (and not on `quick` sites): the songs
of the bosses and of the scenes (`boss_song_1`, `ending_song` …) are constants
with `range: [0x81, 0x9B]`.

## Releases

A release is a merged `quest/release-X.YY.ZZZ` branch (version in
`pyproject.toml` and `ga3.__version__`, the CHANGELOG section, the README
roadmap line, `roms.sha1` and a row above), an annotated tag `vX.YY.ZZZ` on the
merge commit, and a GitHub release whose notes are the CHANGELOG section and
whose files are the build itself: `ga3-X.YY.ZZZ.bin` (`build/ga3.bin`, for
anyone who just wants to play) and `ga3-X.YY.ZZZ.ips` (`build/ga3.ips`, for a
dump of the base translation). The image is never committed; the release page
is the only place it lives.

```sh
make dist                        # build/dist/ga3-X.YY.ZZZ.bin, .ips, .sha256 (after make verify)
git tag -a vX.YY.ZZZ -F notes.txt && git push origin vX.YY.ZZZ
gh release create vX.YY.ZZZ build/dist/ga3-X.YY.ZZZ.* --title X.YY.ZZZ --notes-file notes.md
```

The `.sha256` file lets a player check the download; the `.bin` of a release
is also the `build/ga3.bin` hash recorded in `roms.sha1` at that tag.

## Command reference

Global options come first: `--root PATH` (default: `$GA3_ROOT` if set, else walk
up from the working directory to `rom_map.yml`), `--rom PATH` (another image
instead of `baserom/ga3.bin`), `--version`. Hex offsets are written with or
without `0x`. Set `GA3_DEBUG=1` to see a traceback instead of `error: …`.

| Command                                                                                                                                     | Does                                                                                                                        |
|---------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| `extract [--only SEG…] [--png] [--rom PATH]`                                                                                                | take the ROM apart into `assets/`; `--png` renders Nemesis previews                                                         |
| `build [-o FILE] [--no-ips] [--rom PATH]`                                                                                                   | rebuild the image (and the IPS) from `assets/`                                                                              |
| `verify [--update]`                                                                                                                         | hashes against `roms.sha1`, IPS against the build                                                                           |
| `map [--check \| --check-assets \| --markdown \| --list]`                                                                                   | coverage, validation, the Markdown table                                                                                    |
| `assets [refresh]`                                                                                                                          | regenerate `encoding.tbl`, `font.nem`, `docs/rom_map.md`                                                                    |
| `asm`                                                                                                                                       | Capstone listings of every `code` segment (`[disasm]` extra)                                                                |
| `info [FILE]`                                                                                                                               | header, checksum and SHA-1 of an image                                                                                      |
| `diff A B [--limit N]`                                                                                                                      | byte differences between two images                                                                                         |
| `patch make ORIG PATCHED -o FILE` / `patch apply ORIG IPS -o FILE`                                                                          | IPS in both directions                                                                                                      |
| `tiles render OFF COUNT [-o PNG] [--palette REF] [--cols N] [--scale N] [--grid] [--file IMG]`                                              | tiles as an RGB PNG                                                                                                         |
| `tiles ascii OFF COUNT [--cols N] [--file IMG]`                                                                                             | tiles in the terminal                                                                                                       |
| `tiles import PNG -o RAW [--indexed]`                                                                                                       | PNG back to 4bpp bytes                                                                                                      |
| `pals [--limit N]`                                                                                                                          | heuristic palette search (leads, not facts)                                                                                 |
| `nemesis unpack OFF [-o RAW] [--file IMG]` / `nemesis pack RAW -o NEM [--xor auto\|on\|off] [--no-slack]` / `nemesis size OFF [--file IMG]` | the codec by hand                                                                                                           |
| `text export` / `text verify`                                                                                                               | re-extract the strings files from the ROM (discards edits) / check them against the table and the ROM                       |
| `text lint` / `text preview [--changed] [-o DIR] [--scale N]`                                                                               | mechanical checks of the prose (no ROM) / render the prose with the current font art                                        |
| `font info` / `font export-art` / `font export-png [-o PNG] [--scale N]`                                                                    | margin and free slots / re-extract the art / render the current art                                                         |
| `balance show` / `balance set-hp V V V V`                                                                                                   | every table segment and constant by name; the four HP slots                                                                 |
| `balance set NAME VALUE` / `balance set TABLE.FIELD VALUE`                                                                                  | one gameplay constant (`lives`, `kain_super`, `magic_l2` …) or table field (`walk_speed.kain_x`), with range and HUD checks |
| `disasm ADDR [-n N] [--back N] [--file IMG]`                                                                                                | an m68000 listing window (`[disasm]` extra)                                                                                 |
| `ramsearch corr\|value\|decreasing …`                                                                                                       | find variables in Work RAM dumps (see docs/emulator.md)                                                                     |
| `emu SCRIPT [-- extra headless args]`                                                                                                       | run a scene against `build/ga3.bin`                                                                                         |
| `lag SCENE [--overclock PCT ...] [-v]`                                                                                                      | frames the main loop missed while the scene runs, optionally at several 68000 clocks (`docs/emulator.md`)                   |

`--file IMG` on the inspection commands reads any file (a `.4bpp`, a dump)
without a project; `--palette REF` is `NAME[/INDEX]` from `assets/palettes/`
or a hex ROM offset (a `.pal` file wins over a look-alike such as `cafe`).
