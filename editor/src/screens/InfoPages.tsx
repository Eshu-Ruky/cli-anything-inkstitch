import { useEffect, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Icon } from '../components/Icon';
import { PageFooter, PageHeader } from '../components/PageChrome';
import { openTour } from '../components/tour/tourState';
import { BASED_ON, BRAND_NAME, BRAND_SITE, PRODUCT_NAME, SITE } from '../brand';

declare const __APP_VERSION__: string;
const VERSION = typeof __APP_VERSION__ === 'string' ? __APP_VERSION__ : '1.0.0';

function InfoLayout({ title, lead, children }: { title: string; lead: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} — ${BRAND_NAME}`;
  }, [title]);
  return (
    <div className="page-shell">
      <PageHeader />
      <main className="page-main info">
        <div>
          <Link to="/" className="back-link">
            <Icon name="arrow-left" small />
            Your designs
          </Link>
          <h1>{title}</h1>
          <p className="lead">{lead}</p>
        </div>
        {children}
        <ContactCard />
      </main>
      <PageFooter />
    </div>
  );
}

function ContactCard() {
  if (!BRAND_SITE) return null;
  return (
    <section className="contact-card" aria-labelledby="contact">
      <h2 id="contact">Get in touch</h2>
      <div className="contact-grid">
        <a className="contact-item" href={BRAND_SITE} target="_blank" rel="noreferrer">
          <Icon name="info" />
          <span>
            <b>{BRAND_NAME}</b>
            <span className="meta">{BRAND_SITE.replace(/^https?:\/\//, '')}</span>
          </span>
        </a>
      </div>
    </section>
  );
}

const SHORTCUTS: [string, string][] = [
  ['V', 'Select'],
  ['A', 'Node edit (drag points of the selected shape)'],
  ['P', 'Pen — click points; click the first point or press Enter to close a fill, double-click to finish a line'],
  ['R', 'Run stitch line'],
  ['Drag with Pen, Run or Fill', 'Draw freehand; end near the start to close the shape'],
  ['Select a fill and a line together', 'Curve the fill along the line: its rows bend to follow it'],
  ['Select lettering and a line together', 'Put the text on the line: the letters follow it (any shape you draw)'],
  ['Select several run lines', 'Sew the lines in one pass (redwork): one run, no jumps or trims'],
  ['S', 'Satin column — click left and right rail points, Enter to finish'],
  ['F', 'Fill shape — click points, Enter to close; or choose "Click an area" and click inside lines or shapes to fill the space they close in'],
  ['U', 'Shapes — drag a rectangle; hold Shift for a circle'],
  ['T', 'Lettering — click where the text goes, then type'],
  ['Enter / double-click', 'Edit the selected lettering in place'],
  ['K', 'Knife — drag a line across a shape to cut it in two (Shift: straight or 45°). With objects selected, only those are cut'],
  ['M', 'Measure — drag to measure a distance'],
  ['I', 'Import: SVG artwork directly, or an image to trace (or use as a backdrop)'],
  ['⌘/Ctrl Z · ⇧⌘/Ctrl Z', 'Undo · Redo'],
  ['Delete / Backspace', 'Delete the selected objects'],
  ['⌘/Ctrl D', 'Duplicate the selection'],
  ['⌥⌘C · ⌥⌘V (Ctrl+Alt)', 'Copy one object\'s stitch settings · paste them onto the selection'],
  ['⌘/Ctrl G', 'Group the selection (⇧ to ungroup)'],
  ['⌘/Ctrl S / O', 'Save / open a .xtatami file (⇧⌘S: save as)'],
  ['Arrow keys', 'Nudge 0.1 mm (Shift: 1 mm)'],
  ['Space + drag, or middle mouse', 'Pan the canvas'],
  ['⌘/Ctrl + scroll, + / −', 'Zoom'],
  ['0', 'Fit the hoop to the screen'],
  ['G', 'Show or hide the grid (snap and smart snap are next to the zoom controls)'],
  ['Hold ⌘/Ctrl while dragging', 'Move or resize without snapping'],
  ['1 · 2 · 3 · 4', 'Artwork · Objects · Stitches · Realistic view'],
  ['Escape', 'Cancel the current drawing / clear selection'],
];

export function HelpPage() {
  return (
    <InfoLayout title="Help" lead="Everything you need to go from artwork to a stitch file your machine can sew.">
      <section className="info-section">
        <button className="btn page" onClick={openTour}>
          <Icon name="play" small /> Take the tour
        </button>
      </section>
      <section className="info-section">
        <h2>Quick start: logo to stitch file</h2>
        <ol>
          <li>
            On <Link to="/">Your designs</Link>, choose <b>New design</b>. Pick your machine, hoop and fabric — the fabric preset sets density, underlay and
            pull compensation for you.
          </li>
          <li>
            Choose <b>Import artwork…</b> and pick an SVG (or a DXF drawing from a CAD program, which keeps its real size). Each filled shape becomes a tatami fill, each line becomes a run stitch, and thick strokes become satin
            columns. Colors come from the SVG.
          </li>
          <li>Select an object to change its stitch type (Run, Satin, Tatami, Contour), angle, density and stitch length in the Properties panel.</li>
          <li>Drag rows in the Sequence panel to change the sewing order, or press <b>Auto-order by color</b> to reduce color changes.</li>
          <li>
            Switch to <b>Realistic</b> to preview the thread, then press <b>Simulate</b> to watch it sew.
          </li>
          <li>
            Press <b>Export</b>, pick your format (your machine's format is marked) and download. Copy the file to a USB stick and open it from your machine's USB
            menu.
          </li>
        </ol>
      </section>

      <section className="info-section">
        <h2>Tracing a photo or drawing</h2>
        <p>
          Import a PNG or JPG (Import → Image) and it opens in the tracer. Trace it into stitches, or choose <b>Use as backdrop</b> to draw over it by hand; the
          Backdrop section on the right sets its opacity, visibility and lock. Use the Pen, Fill and Satin tools to
          draw on top, then hide the backdrop. Or use <b>Trace image</b>: in Colors mode it reduces the image to the colors it really contains; in Threshold mode it makes black-and-white line art with an adjustable contrast cut-off. It traces at high resolution, then turns wide areas into fills and
          narrow ones into satin, dropping tiny specks. <b>Cross stitch</b> mode turns the image into a grid of crosses, and <b>Photo</b> mode shades it with
          rows of zigzag (in color, or mono with one thread). <b>Flash</b> makes a quick one-thread photo in a rectangle, oval or circle with a satin frame,
          and <b>One line</b> draws the photo as a single running line that never crosses itself. Brightness and contrast adjust any photo first.
          Before tracing, <b>Clean up picture</b> lets you crop it and erase parts you don’t want sewn, and clicking a found color lets you merge it into
          another color or leave it out.
        </p>
      </section>

      <section className="info-section">
        <h2>Stitch types</h2>
        <dl className="info-dl">
          <dt>Run</dt>
          <dd>A line of stitches along a path. Styles: single, triple (bean), stem, chain, candlewick, E and V (appliqué edges) and motif.</dd>
          <dt>Satin</dt>
          <dd>Smooth zigzag between two rails — best for borders and lettering 1–10 mm wide. Very wide satin is split automatically. On a filled shape, <b>Follow strokes</b> sews it as columns along its strokes (best for small lettering).</dd>
          <dt>Tatami</dt>
          <dd>Rows of staggered stitches for large areas. Drag the round knob on the canvas to set the fill angle. <b>Pattern</b> swaps the rows for radial, spiral, concentric circles, net, zigzag net, cross-hatch, lines, motifs, stipple, echo or cross stitch; <b>Random shift</b> hides the brick lines of plain rows.</dd>
          <dt>Contour</dt>
          <dd>Rows that follow the outline inward, for an organic, textured look.</dd>
          <dt>Appliqué</dt>
          <dd>Placement line, stop to place fabric, tack-down (run or zigzag), stop to trim, then a cover edge (satin, zigzag, E, V or none). <b>Stops</b> picks two stops, one (for a pre-cut piece, or fabric laid over the hoop first) or none. <b>Fabric color</b> shows the fabric under the stitches. <b>Leave edges under later shapes</b> skips the cover where another piece is sewn over it (partial appliqué). <b>Cut file</b> downloads the fabric piece at true size as SVG, DXF or PLT, or as a mirrored PDF for fusible web.</dd>
          <dt>Laydown</dt>
          <dd>Design section → Fabric → <b>What to use with this fabric</b> → <b>Add laydown under the design</b>: a light open mesh sewn first so towel loops and fleece pile lie flat. It works under opened stitch files too.</dd>
          <dt>Machine stop</dt>
          <dd>Advanced → <b>Stop before</b> pauses the machine before an object without changing colour, for example to add foam or a patch.</dd>
          <dt>More stitch controls</dt>
          <dd>Advanced → <b>Shortest stitch</b> merges tiny stitches; <b>Sew the line</b> (runs) goes there and back, or there, back and there, for bolder lines; <b>Saved style</b> keeps a set of settings under a name and applies it in one click; <b>Fill in the holes</b> closes a shape's holes. Design → <b>Trims</b> sets how long a jump must be before the thread is cut.</dd>
          <dt>Specialty stitches</dt>
          <dd>Shapes tool → <b>Eyelet</b> (a satin ring round a hole) or <b>Buttonhole</b> (two satin bars and a bar tack at each end); cut them open after sewing. Satin columns have <b>Satin style</b>: open zigzag, S-stitch, swirl or fur, plus <b>Auto spacing</b> that follows the width. Tatami <b>Texture</b> adds embossed diamonds, basket weave and scales. Run <b>Style → Couching</b> zigzags over a cord laid on the line. Advanced → <b>Second underlay</b> adds another underlay pass.</dd>
          <dt>Checking and organising</dt>
          <dd>Design menu → <b>Density map</b> colours the design by how tightly it is stitched, so packed spots show in red before you sew. Design → <b>Turn the hoop 90°</b> for a wide design: the machine file is turned back so it sews in the hoop as the machine holds it; hoop the garment sideways. <b>More lettering → Split into letters</b> makes each letter its own object, so each can take a colour. On Home, search finds designs by name, thread colour or number, and by size or stitches (for example <code>&lt;100mm</code> or <code>&gt;10k</code>), and the list can be sorted.</dd>
          <dt>More digitizing tools</dt>
          <dd>Select a fill and a line together for <b>Carve the line into the fill</b> (a groove in the stitching) or <b>Use the line as the motif</b> (your own repeat for motif fills and runs). Fill pattern <b>Tartan</b> weaves plaid stripes; give a copy another colour and press the turn button next to it for the second set of stripes. Advanced → <b>Round the corners</b> rounds every corner; with Node edit, double-click one point to round just that corner. Satin lines have Advanced → <b>Corners</b> (lap over for square corners) and <b>End spacing</b> (satin that opens up along the column). Select several objects of one colour and choose <b>Branch them</b>: the thread runs inside the shapes from one to the next instead of being cut. <b>Continue the line</b> picks up an open line where it ends. In an opened stitch file, Node edit drags single stitches (zoom in to see them); Alt-click removes one. Export → <b>Team names</b> makes one file per name.</dd>
          <dt>Slant and envelope</dt>
          <dd>Arrange → <b>Slant and envelope</b> leans shapes sideways or bends them in an arch, valley, bulge, pinch, wave, flag, rise, fall, peak, bridge or cone. Lettering has the same shapes under Warp, and <b>More lettering</b> adds Slant, letters top to bottom, and the order the letters are sewn in.</dd>
        </dl>
        <p>
          <b>Arrange</b> (right panel) flips, aligns, distributes and groups objects, copies them around a circle or in a grid, adds echo lines, and fills the
          hoop around them with a quilting background. <b>Region to line</b> (Advanced) turns a fill into one spiral run. The Design section can <b>remove hidden
          stitches</b> under later objects. Import → <b>Design library</b> adds ready-made shapes and frames.
        </p>
      </section>

      <section className="info-section">
        <h2>Lettering</h2>
        <p>
          Pick the Lettering tool (T) and click on the canvas, then type straight onto the design. Press Enter or click away when you are done; Escape
          undoes your typing. Double-click any lettering (or select it and press Enter) to edit it again.
        </p>
        <p>
          The Lettering settings in the right panel set the font, weight, height and spacing, the baseline (straight, arc, circle or spiral) and a warp.
          With the Lettering tool active, <b>Monogram</b> adds three grouped initials, with an ornament (laurel wreath, scrolls, diamonds or stars) and a border (circle, oval, square, diamond, shield or wavy) if you like. Add your own font file from the font picker. The font list includes every Google Font,
          each shown in its own typeface. Search by name or filter by style. Google Fonts load when you pick them; the built-in fonts also work offline. Keep
          letters at least 5 mm tall; smaller text loses detail and shows a warning.
        </p>
      </section>

      <section className="info-section">
        <h2>Warnings</h2>
        <p>The badge in the status bar checks your design as you work:</p>
        <ul>
          <li>
            <b>Outside the hoop</b> — the machine will refuse the file. Use <b>Scale to fit</b> or choose a larger hoop.
          </li>
          <li>
            <b>Density hotspot</b> — layered stitching that can pucker the fabric. Remove overlap or lower the density.
          </li>
          <li>
            <b>Needle break risk</b> — the needle keeps hitting the same spot, or goes through many layers of stitching. Space knots apart, remove hidden
            stitches, lower the density, or use a larger sharp needle and sew slower.
          </li>
          <li>
            <b>Lace not connected</b> — on the free-standing lace fabric, parts that touch nothing else fall away when the stabilizer washes out.
          </li>
          <li>
            <b>Short stitches</b> — stitches under 1 mm that can break thread. Increase the stitch length or simplify the shape.
          </li>
          <li>
            <b>Lettering too small</b> — text under 5 mm tall.
          </li>
        </ul>
      </section>

      <section className="info-section">
        <h2>File formats</h2>
        <dl className="info-dl">
          <dt>PES</dt>
          <dd>Brother, Baby Lock</dd>
          <dt>DST</dt>
          <dd>Tajima and most commercial machines. Does not store colors — print the color sheet.</dd>
          <dt>JEF</dt>
          <dd>Janome</dd>
          <dt>EXP</dt>
          <dd>Bernina (no colors stored)</dd>
          <dt>VP3</dt>
          <dd>Husqvarna Viking, Pfaff</dd>
          <dt>XXX</dt>
          <dd>Singer</dd>
          <dt>HUS</dt>
          <dd>Older Husqvarna Viking</dd>
        </dl>
        <p>
          You can also open DST, PES, PEC, JEF, EXP, VP3 and XXX files to view and recolor them. They open as stitches only, so shapes cannot be edited.
        </p>
      </section>

      <section className="info-section">
        <h2>Big designs, names and lace</h2>
        <p>
          The <b>Free-standing lace</b> fabric adds a lattice underlay and warns about parts that do
          not touch the rest. Opened stitch files can be turned into editable objects with <b>Make editable</b>; each part keeps its original stitches until you reshape it or change its settings.
        </p>
      </section>

      <section className="info-section">
        <h2>Keyboard shortcuts</h2>
        <table className="shortcuts">
          <tbody>
            {SHORTCUTS.map(([k, v]) => (
              <tr key={k}>
                <th scope="row">
                  <kbd>{k}</kbd>
                </th>
                <td>{v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="info-section">
        <h2>Where are my designs?</h2>
        <p>
          Designs are saved automatically in this browser (IndexedDB). Clearing site data or using a private window removes them. To back
          up or move a design, <b>Save</b> it (<kbd>⌘S</kbd>) as a <b>.xtatami</b> file. Open it again with <b>Open file</b> (<kbd>⌘O</kbd>) and carry on where you
          left off; in Chrome and Edge, later saves go straight back to the same file.
        </p>
      </section>

      <section className="info-section">
        <h2>Tips for clean sewing</h2>
        <ul>
          <li>Always test-sew on a scrap of the same fabric with the same stabilizer.</li>
          <li>Use a cut-away stabilizer on knits and a tear-away on stable wovens.</li>
          <li>Sew background fills first and details on top; the sequence list is the sewing order.</li>
          <li>Satin wider than about 8 mm snags — it is split automatically, or use a fill.</li>
        </ul>
      </section>
    </InfoLayout>
  );
}

export function AboutPage() {
  return (
    <InfoLayout title={`About the ${PRODUCT_NAME}`} lead={`The embroidery design studio of ${BRAND_NAME}. It runs entirely in your browser.`}>
      <section className="info-section">
        <h2>What it is</h2>
        <p>
          The studio turns artwork into machine-ready stitch files (PES, DST, JEF, EXP, VP3, XXX and HUS) with nothing to install. You edit shapes and their
          properties; stitches regenerate live. Fabric presets give beginners clean results, and advanced settings are there when you need them.
        </p>
      </section>
      <section className="info-section">
        <h2>Where your designs live</h2>
        <p>
          Designs you make here are saved in this browser, and the editor's stitches are made on your device. {SITE.upload === false ? 'So is artwork you import.' : 'Artwork you import goes to our digitizing engine, which sends the stitches back to edit here.'} {SITE.notes?.about ?? `When you save a machine file, the design goes to ${BRAND_NAME}, where you download it.`}
        </p>
      </section>
      <section className="info-section">
        <h2>Built on tatami.ninja</h2>
        <p>
          This studio is built on {BASED_ON}, used and changed with the author's permission (December 2026). Thank you, Anam.
        </p>
      </section>
      <section className="info-section">
        <h2>Credits</h2>
        <ul>
          <li>Geist and Geist Mono fonts by Vercel — SIL Open Font License 1.1.</li>
          <li>Lettering fonts: Google Fonts (served by Google Fonts and Fontsource; each under its own open license). Built-in: Oswald and Pacifico (SIL Open Font License 1.1), Roboto Slab (Apache License 2.0), Geist Bold.</li>
          <li>Stitch-file writers and readers follow pyembroidery by Tatarize (MIT License).</li>
          <li>VP3 and XXX readers ported from heatstitch by Daniel Pfeffer (MIT License).</li>
          <li>Polygon offsetting and boolean operations by Clipper (Angus Johnson, Boost Software License).</li>
          <li>opentype.js (MIT), jsPDF (MIT), React (MIT), Zustand (MIT), idb (ISC).</li>
        </ul>
      </section>
      <section className="info-section">
        <h2>Version</h2>
        <p className="mono">{PRODUCT_NAME} {VERSION}</p>
      </section>
    </InfoLayout>
  );
}
