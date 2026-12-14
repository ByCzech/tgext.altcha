# License notices for the ALTCHA widget distribution

The ALTCHA 3.9.0 files in the adjacent `altcha/` directory are unchanged
upstream distribution files from tag `v3.9.0`, commit
`9139b1d851633ee942743789724d8b849df6fc44`:

https://github.com/altcha-org/altcha/tree/9139b1d851633ee942743789724d8b849df6fc44

The original ALTCHA MIT license and provenance are in
`../altcha/LICENSE.txt` and `../altcha/UPSTREAM`. These additional notices
preserve licensing for code bundled in the distribution. They do not
change the LGPL license of the original tgext.altcha integration.

| Component | Version | Licensing / notice |
|---|---|---|
| Svelte runtime | 5.60.2 | MIT; svelte-LICENSE.txt |
| clsx | 2.1.1 | MIT; clsx-LICENSE.txt |
| esm-env (Svelte environment flags) | 1.2.2 | MIT; esm-env-LICENSE.txt |
| hash-wasm | 4.13.0 | MIT; hash-wasm-LICENSE.txt |
| hash-wasm Argon2 implementation | 4.13.0 | MIT; original C credit to Go crypto; Go BSD-3-Clause and patent notices retained |
| hash-wasm BLAKE2b implementation | 4.13.0 | CC0-1.0 selected from the original alternative license choices; original notice retained |
| hash-wasm scrypt implementation | 4.13.0 | BSD-2-Clause; original C notice retained |
| hash-wasm SHA-256 implementation | 4.13.0 | ISC-style permissive notice; original C notice retained |

Versions were taken from the pinned ALTCHA `package-lock.json`; license
and C header files were extracted from the exact npm package tarballs
with SHA-512 integrity verified against that lockfile. These are preserved
as separate notices (the BLAKE2b header line endings are normalized to
LF), not modifications of the upstream distribution.

The shipped main/external widget bundles include Svelte and clsx.
The standalone `workers/argon2id.js` embeds Argon2 and BLAKE2b WASM;
`workers/scrypt.js` embeds SHA-256 and scrypt WASM. Both use hash-wasm.
Those workers remain part of the original local widget resources even
though the initial Python backend offers only PBKDF2.

The hash-wasm Argon2 C file identifies Go crypto as its basis but does
not pin an ancestral Go revision. The retained Go license and patent
notice were obtained from https://github.com/golang/crypto at commit
`6ecee1051c3c52658128f86fbb2038772783b9a5`. The Argon2 Go source also
carries the 2017 Go Authors copyright. The actual derivation code
distributed here is the unchanged hash-wasm worker shipped by ALTCHA.

Build/test-only npm tooling and the upstream playground are not
distributed as runtime dependencies. See the pinned source and lockfile
for the full upstream development dependency inventory.
