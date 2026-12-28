# The browser embroidery editor

One editor for every site: My Digitize Studio (`/studio`) and Model Studio. It
runs in the browser: drawing, lettering, stitch generation, the realistic thread
view, machine-file export, design tabs and the garment mock-up all happen on the
visitor's device. On save, the site makes the final stitches with
`document import-design`.

Built on [tatami.ninja](https://github.com/theanam/tatami.ninja) by Anam Ahmed,
used with the author's permission. **Not under this repository's license: read
[NOTICE.md](NOTICE.md).** Keep the credit in the footer and on the About page.

## Working on it

Node 22 or newer.

```sh
cd editor
npm ci
npm run dev          # http://localhost:5182
npm run typecheck
npm test             # unit tests (vitest)
npm run test:e2e     # in a real browser (playwright)
npm run build:site   # writes src/cli_anything_inkstitch/editor_app
```

After a change here, run `npm run build:site` and commit the result: CI fails if
the built copy is out of date. The sites update from the built copy.

## On a site

```sh
cli-anything-inkstitch editor install --out web/public/studio --base /studio/ --site editor-site.json
```

`editor-site.json` is kept in the site's own repository, so its look stays when
the editor is updated. Every key is optional (`src/brand.ts`):

| Key | What |
|---|---|
| `name`, `product`, `url` | the site's name, what it calls the editor, its address |
| `title`, `description` | the page's title and description |
| `logo` | SVG markup, or an `.svg` file next to the JSON; also the tab icon |
| `theme` | design tokens from `src/styles/tokens.css`, e.g. `{"--sb-accent": "#D14000"}` |
| `notes` | `home`, `saving`, `tour`, `tourChip`, `about`: what saving costs and where a design goes |

Before a new version goes live, check the installed copy in a real browser. It
draws a shape, saves it, and checks what the site would receive; the last folder
gets the saved design, to sew with the site's own code:

```sh
node scripts/site-check.mjs web/public/studio /studio/ /tmp/saved
```

The site answers `/studio-config` with `{"apiUrl": ..., "everythingFree": ...}`.
Designs are kept in the visitor's browser under the site's own address, so each
site has to serve the editor itself.
