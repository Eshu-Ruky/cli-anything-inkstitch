# Design Studio

The embroidery design studio customers use at **mydigitizestudio.com/studio**.
It runs entirely in the browser: drawing, lettering, stitch generation, the
realistic thread view, machine-file export, design tabs and the garment
mock-up all happen on the visitor's device.

## Credits

- Built on [tatami.ninja](https://github.com/theanam/tatami.ninja) by Anam Ahmed,
  used and changed with the author's written permission (December 2026).
  Keep this credit and the one on the studio's About page.
- VP3 and XXX readers ported from [heatstitch](https://github.com/pfedan/heatstitch)
  by Daniel Pfeffer (MIT License).
- Other libraries and fonts are listed on the studio's About page.

## Working on it

Node 22 or newer.

```sh
cd studio
npm ci
npm run dev          # http://localhost:5182
npm run typecheck
npm test             # unit tests (vitest)
npm run build:site   # writes the built studio into ../web/public/studio
```

The website serves the built files from `web/public/studio` (see the `/studio`
rewrite in `web/next.config.ts`). After changing anything here, run
`npm run build:site` and commit the result; CI fails if the built copy is out
of date.
