# PET Disk Manifest

Binaries may be committed for development per the repo's ROM/disk-image policy
(see README). This manifest is the md5 fingerprint record for every floppy
image, committed or local-only. All entries verified byte-exact against the
GitHub blobs (git blob SHA match) after fetch, 2026-12-10.

Source: zimmers.net SuperPET directory (https://www.zimmers.net/anonftp/pub/cbm/pet/SuperPET/),
downloaded 2026-12-09 as gzip into a private mirror, gunzipped and committed
from the local checkout (commit 9aad3b4). Personal-use emulation policy [C].

## Waterloo SuperPET disks (D80, 533,248 bytes = 8250/8251 drive image)

| File | md5 | git blob sha | zimmers source | server date |
|---|---|---|---|---|
| sp9000lang.d80 | 99816fe3a442b313ec0607efa3bae6e7 | 873e27f832de5d4bfcfb19ab8d334e768704776c | sp9000lang.d80.gz ("Standard Waterloo SuperPET Language Disk") | 2018-03-09 |
| sp9000tut.d80 | 1c0a17ec128320b3249d6480576193af | 30e36275230807f7cba603be50aa42d0d9b88ef1 | sp9000tut.d80.gz ("Waterloo language tutorial files disk") | 2018-03-09 |

## Waterloo language disks, v1 (D64, 174,848 bytes = 4040/2031 drive image)

| File | md5 | git blob sha | zimmers source | server date |
|---|---|---|---|---|
| Waterloo-Language-1.d64 | 1c6272fd48527312fb32ca38932871c0 | f57da98234dcd380d5ad0c18189a725df5706c59 | Waterloo-Language-1.d64.gz (first version) | 2009-08-18 |
| Waterloo-Language-2.d64 | a69343bfec16fe96a30735ed7cb46fc3 | 2a81f67c9bb77bab8c3ccb69282aac4ec8e813ff | Waterloo-Language-2.d64.gz (first version) | 2009-08-18 |
| Waterloo-Tutorial.d64 | 36c2215ee35612a3a8e2416bc360012b | e1359d62c630a7a3adcf49331bbf2859068692d9 | Waterloo-Tutorial.d64.gz (first version; with the two v1 language disks and watlib.exp forms a complete set) | 2009-08-18 |

## Waterloo language disks, v2 (D64)

| File | md5 | git blob sha | zimmers source | server date |
|---|---|---|---|---|
| Waterloo2-Language-No6702-1.d64 | 684586f09e6292fa92c3aeca14a42ff0 | 9a3358c95019718fbdc0c968ddace5e9c32905fe | Waterloo2-Language-No6702-1.d64.gz (Language disk 1, second version, MOS 6702 dongle check removed, by Dave E. Roberts; Basic v1.1, editor v1.1, Fortran v1.1, Pascal v1.1) | 2024-02-07 |
| Waterloo2-Language-No6702-2.d64 | 3c577141ee62dfddb515766a8485cdee | fa21970c94c47cc208990c491fc6f2535d317ec5 | Waterloo2-Language-No6702-2.d64.gz (Language disk 2, second version, dongle check removed; APL v1.1, COBOL v1.0, development v1.1, watlib.exp, fpplib.exp, APL v1.0-to-v1.1 conversion) | 2024-02-07 |
| Waterloo2-Tutorial.d64 | 5162e1dfc9d8e9703f7c50291e858907 | 685d8777dccb5384ea3aab39a12239bdebda9371 | Waterloo2-Tutorial.d64.gz (second version: APL v1.1 and COBOL examples) | 2009-08-18 |

## Notes

- The No6702 variants are the pragmatic m70+ boot candidates: the standard v2
  disks check the MOS 6702 dongle at $EFF8, whose law is not yet emulated
  (evidence-blocked, milestones 93/94). The D80 pair (sp9000lang/sp9000tut)
  is the native SuperPET drive format for the m70 setup-serving and m71
  file-image-reversal work.
- D80 = 533,248 bytes (CBM 8250 dual-density drive); D64 = 174,848 bytes
  (standard 170K CBM drive image). Both sizes match exactly on every file.
- Waterloo 6702-dongle and SuperPET firmware ROMs (see rom-manifest.md) are
  separate artefacts; no disk image here substitutes for them.
- md5s recorded 2026-12-10 from the restored blobs; all eight also verified
  against the GitHub git blob SHAs byte-for-byte.
