# assets/gfx/nemesis

The 19 Nemesis-compressed tile blocks of the ROM, one `.nem` each, exactly as
long as the block in the image (0–2 bytes of zero word-alignment padding are
described in `rom_map.yml`, not stored here).

Editing workflow:

1. `ga3 extract --only SEG…` writes the decoded tiles of those blocks next to
   them as `.4bpp` (gitignored; a bare `ga3 extract` also overwrites the edited
   text, font and constants); with `--png` it also writes previews of every
   block into `build/preview/`.
2. Edit the `.4bpp` (or render it to a PNG with `ga3 tiles render --file …`,
   edit, and import back with `ga3 tiles import --indexed`).
3. `ga3 build` recompresses only blocks whose tiles changed and refuses a block
   that no longer fits its slot. Unchanged blocks are written back byte for byte:
   our packer's output differs from SEGA's, so recompressing would break
   identity. On the five sprite blocks (`nem_09F760`, `nem_0BB990`,
   `nem_0D8EAE`, `nem_0DDF9A`, `nem_0E4662`) it is 14–652 bytes larger, so
   an edited one has to fit as it is.

When a `.4bpp` exists it is the source of truth for that block's tiles and the
`.nem` is only reused if it still decodes to them; a stale `.4bpp` therefore
wins over an edited `.nem`. Delete it (or re-run `ga3 extract`) after editing a
`.nem` directly. The build log names the file each recompressed block came from.

Names are the ROM offset until a block's purpose is confirmed in-game; rename the
file and the `path:` in `rom_map.yml` together when you prove one (the load order
in `docs/evidence/logs/nemdec.log` is the starting point). The font is the
exception: `font.nem` is *derived* from `../font/font.txt` by `ga3 assets refresh`.
