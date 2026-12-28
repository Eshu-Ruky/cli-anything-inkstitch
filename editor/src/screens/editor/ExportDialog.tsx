import { useEffect, useMemo, useState } from 'react';
import { Icon } from '../../components/Icon';
import { Dialog, Select, toast } from '../../components/ui';
import { saveDesign } from '../../storage/projectFile';
import { appliqueCutSvg } from '../../export/cutFile';
import { colorBlockStats, colorSheetPdf, downloadBytes, encodeFormat, fileBaseName } from '../../export/export';
import { FORMATS } from '../../formats';
import type { FileFormat } from '../../model/types';
import { fmtInt, fmtLen, sewMinutes } from '../../model/units';
import { FLAT_HOOPS, getMachine, hoopLabel, LONG_HOOPS, THREAD_CHARTS } from '../../presets';
import { generatePlan } from '../../engine/plan';
import { sectionProject, splitDesign } from '../../model/split';
import { planPositions, positionProject, shiftOf, shiftWords } from '../../model/positions';
import { backgroundEngine } from '../../engine/client';
import { designImage } from '../../render/stitchRender';
import { SITE } from '../../brand';
import { engineDesign } from '../../export/engineDesign';
import { exportToSite, siteConfig } from '../../site';
import { nameProjects, parseNames } from '../../export/batch';
import { useEditor } from '../../store/editor';

// The formats the site's order makes (api/app/routers/studio.py); the zip has all of them.
// The common four show; the rest fold under "More formats" (Ruky: no clutter).
const COMMON: FileFormat[] = ['PES', 'DST', 'JEF', 'EXP'];
const MORE: FileFormat[] = ['VP3', 'XXX', 'HUS'];
const ORDER: FileFormat[] = [...COMMON, ...MORE];

const POSITION_HELP =
  'Some machines put every design they open in the middle, and PES files do not say where the middle was. On such a machine, move each design on the screen by the amount above before you sew. Try it on a scrap first.';

export function ExportDialog({ onClose }: { onClose(): void }) {
  const project = useEditor((s) => s.project)!;
  const plan = useEditor((s) => s.plan)!;
  const warnings = useEditor((s) => s.warnings);
  const machineFormat = project.machine.defaultFormat;
  const [format, setFormat] = useState<FileFormat>(machineFormat && ORDER.includes(machineFormat) ? machineFormat : 'PES');
  const [moreFormats, setMoreFormats] = useState(!!machineFormat && MORE.includes(machineFormat));
  const [name, setName] = useState(fileBaseName(project));
  const [sheet, setSheet] = useState(true);
  const [json, setJson] = useState(false);
  const hasApplique = project.objects.some((o) => o.visible && o.type === 'applique');
  const [cut, setCut] = useState(true);
  const [thumb, setThumb] = useState<string | undefined>();
  const [sending, setSending] = useState(false);
  const [allFree, setAllFree] = useState(false);
  useEffect(() => {
    let alive = true;
    void siteConfig().then((c) => alive && setAllFree(c.everythingFree));
    return () => {
      alive = false;
    };
  }, []);
  useEffect(() => {
    let alive = true;
    void backgroundEngine()
      .run(project, { thumbnail: { width: 480, height: 360 } })
      .then((r) => alive && setThumb(r.thumbnail));
    return () => {
      alive = false;
    };
  }, [project]);
  const info = FORMATS[format];
  const b = plan.bounds;
  const w = b ? b.maxX - b.minX : 0;
  const h = b ? b.maxY - b.minY : 0;
  const units = project.units;
  const outOfHoop = warnings.find((x) => x.kind === 'out-of-hoop');
  // A design bigger than its hoop can be sewn in several hoopings, lined up by small crosses.
  const [splitHoop, setSplitHoop] = useState<string>(project.hoop.id);
  // A long hoop that clips on at several places: one file for each place, and no crosses.
  const long = LONG_HOOPS.find((x) => x.id === splitHoop);
  const ownLong = long?.id === project.hoop.id;
  const positions = useMemo(() => (long && (outOfHoop || ownLong) ? planPositions(project, long, ownLong ? !!project.hoopTurned : undefined) : null), [long, ownLong, outOfHoop, project]);
  const positioned = useMemo(() => (positions && long && positions.positions.length > 1 ? positions.positions.map((p) => positionProject(project, positions, p, long)) : []), [positions, long, project]);
  const [positionNotes, setPositionNotes] = useState<string[]>([]);
  useEffect(() => {
    let alive = true;
    setPositionNotes([]);
    if (positions && positioned.length)
      void Promise.all(positioned.map((sp) => backgroundEngine().run(sp))).then((rs) => {
        if (!alive) return;
        const lines = rs.map((r, i) => {
          const { letter } = positions.positions[i];
          const shift = shiftWords(shiftOf(r.plan.bounds, positions.turned));
          return `File ${i + 1}: position ${letter}${shift ? `, ${shift} from the middle` : ', in the middle'}`;
        });
        setPositionNotes(lines);
      });
    return () => {
      alive = false;
    };
  }, [positions, positioned]);
  const hoopFor = long ? undefined : splitHoop === project.hoop.id ? project.hoop : FLAT_HOOPS.find((x) => x.id === splitHoop);
  const split = useMemo(() => (outOfHoop && hoopFor ? splitDesign(project, hoopFor) : null), [outOfHoop, project, hoopFor]);
  const splitting = !!(split && hoopFor && split.sections.length > 1);
  const hoopChoices = [...(LONG_HOOPS.some((x) => x.id === project.hoop.id) ? [] : [project.hoop]), ...FLAT_HOOPS.filter((x) => x.id !== project.hoop.id && x.width >= project.hoop.width * 0.6)];
  // Team names: the same design once per name, from one lettering object.
  const letterings = project.objects.filter((o) => o.visible && o.text);
  const [teamOpen, setTeamOpen] = useState(false);
  const [teamText, setTeamText] = useState(letterings[0]?.id ?? '');
  const [teamList, setTeamList] = useState('');
  const teamNames = teamOpen && !splitting && !positioned.length ? parseNames(teamList) : [];
  const team = teamNames.length >= 2 && letterings.some((o) => o.id === teamText);
  const machine = getMachine(project.machine.brand);
  const chart = THREAD_CHARTS.find((c) => c.id === project.threadChart)?.name ?? 'Madeira';
  const blocks = colorBlockStats(project, plan);
  // A site without a preview page gives the file right here.
  const go = SITE.download === 'here' ? 'Download' : 'Continue to download';
  const size = `${fmtLen(w, units)} × ${fmtLen(h, units)} ${units}`;

  // Saving a machine file is paid, the first one free (Ruky, 2026-12-21): the design goes
  // to the site, which shows its price, the free claim or checkout, then the download.
  const download = async () => {
    setSending(true);
    try {
      const base = name.trim() || 'design';
      const img = designImage(project, plan, 8);
      const picture = img ? await (await fetch(img.url)).blob() : null;
      const sections = splitting ? split!.sections.map((sec) => {
        // A section for another (upright) hoop is not turned.
        const sp = { ...sectionProject(project, split!, sec, hoopFor!), hoopTurned: hoopFor === project.hoop ? project.hoopTurned : undefined };
        return { project: sp, plan: generatePlan(sp) };
      }) : positioned.map((sp) => ({ project: sp, plan: generatePlan(sp) }));
      const named = team ? await nameProjects(project, teamText, teamNames.slice(0, 100)) : [];
      const next = await exportToSite(encodeFormat('VP3', project, plan), picture, base, format, {
        project: engineDesign(project, plan),
        hoopingProjects: sections.length ? sections.map((x) => engineDesign(x.project, x.plan)) : undefined,
        team: named.length
          ? named.map((x) => {
              const pl = generatePlan(x.project);
              return { name: x.name, project: engineDesign(x.project, pl), vp3: encodeFormat('VP3', x.project, pl), hus: format === 'HUS' ? encodeFormat('HUS', x.project, pl) : undefined };
            })
          : undefined,
        hus: format === 'HUS' ? encodeFormat('HUS', project, plan) : undefined,
        hoopings: sections.length ? sections.map((x) => encodeFormat('VP3', x.project, x.plan)) : undefined,
        hoopingsHus: sections.length && format === 'HUS' ? sections.map((x) => encodeFormat('HUS', x.project, x.plan)) : undefined,
      });
      if (sheet) downloadBytes(await colorSheetPdf(project, plan, thumb, positioned.length ? [...positionNotes, POSITION_HELP] : []), `${base}-color-sheet.pdf`, 'application/pdf');
      if (hasApplique && cut) {
        const svg = appliqueCutSvg(project.objects.filter((o) => o.visible));
        if (svg) downloadBytes(svg, `${base}-applique-cut.svg`, 'image/svg+xml');
      }
      if (json) await saveDesign(project);
      if ('page' in next) window.location.assign(next.page);
      else {
        downloadBytes(new Uint8Array(await next.file.arrayBuffer()), next.fileName, next.file.type || 'application/octet-stream');
        toast(`Downloaded ${next.fileName}`);
        onClose();
      }
    } catch (e) {
      toast(`Could not continue: ${e instanceof Error ? e.message : String(e)}`, 'error');
      setSending(false);
    }
  };

  return (
    <Dialog
      title="Export design"
      onClose={onClose}
      footer={
        <>
          <Icon name="usb" className="muted-icon" />
          <span className="usb-hint">Copy the file to a USB stick, then open it from your machine's USB menu.</span>
          <div className="spacer" />
          <button className="btn page" onClick={onClose}>
            Cancel
          </button>
          <button className="btn page pri" onClick={download} disabled={!plan.stitchCount || sending}>
            <Icon name="export" small />
            {sending ? (SITE.download === 'here' ? 'Making your file…' : 'Saving your design…') : team ? `${go} ${teamNames.length} ${format} names` : positioned.length ? `${go} ${positioned.length} ${format} positions` : splitting ? `${go} ${split!.sections.length} ${format} hoopings` : `${go} ${format}`}
          </button>
        </>
      }
    >
      <div className="export-body">
        <div className="export-left">
          <h3 className="ex-h">File format</h3>
          <div className="format-grid" role="group" aria-label="File format">
            {(moreFormats ? ORDER : COMMON.includes(format) ? COMMON : [...COMMON, format]).map((f) => (
              <button
                key={f}
                className={`opt fmt${format === f ? ' on' : ''}`}
                aria-pressed={format === f}
                data-autofocus={format === f ? true : undefined}
                onClick={() => setFormat(f)}
              >
                <span className="fmt-top">
                  <span className="fmt-ext">{f}</span>
                  {machineFormat === f && <span className="pill-accent">Your machine</span>}
                </span>
                <span className="meta">{FORMATS[f].machines}</span>
              </button>
            ))}
          </div>
          {!moreFormats && (
            <button className="btn small more-formats" onClick={() => setMoreFormats(true)}>
              More formats (VP3, XXX, HUS)
            </button>
          )}
          {(outOfHoop || ownLong) && (
            <div className="ex-split">
              <label htmlFor="hooping" className="ex-h">
                Hooping
              </label>
              {outOfHoop && <Select
                id="hooping"
                value={splitHoop}
                onChange={setSplitHoop}
                options={[
                  { value: 'none', label: 'One hooping (too big)' },
                  ...LONG_HOOPS.map((x) => ({ value: x.id, label: `Long ${hoopLabel(x)} mm hoop, ${x.positions} positions` })),
                  ...hoopChoices.map((x) => ({ value: x.id, label: `Split for the ${hoopLabel(x)} mm hoop` })),
                ]}
              />}
              {long && (
                <div className="meta split-note" role="status">
                  {!positions ? (
                    <p>This hoop cannot reach all of the design. Make it smaller, or split it into hoopings.</p>
                  ) : positioned.length ? (
                    <>
                      <p>
                        {positioned.length} files, one for each place the hoop clips on (a is the top one). Hoop once with the design in the middle of the hoop{positions.turned ? ', lying on its side' : ''}, then move only the hoop. You get a zip with the files in sewing order.
                      </p>
                      {positionNotes.map((n) => (
                        <p key={n}>{n}</p>
                      ))}
                      <p>{POSITION_HELP}</p>
                      {positions.check.length > 0 && <p>{positions.check.length === 1 ? 'One object does' : `${positions.check.length} objects do`} not divide well between the positions, so check {positions.check.length === 1 ? 'it' : 'them'}: {positions.check.map((id) => project.objects.find((o) => o.id === id)?.name).join(', ')}.</p>}
                    </>
                  ) : (
                    <p>Fits in one position: clip the hoop on at {positions.positions[0].letter}{positions.turned ? ', with the design lying on its side' : ''}.</p>
                  )}
                </div>
              )}
              {split && (
                <p className="meta split-note" role="status">
                  {split.sections.length === 1
                    ? 'Fits in one hooping.'
                    : `${split.sections.length} hoopings (${split.cols} × ${split.rows}), each starting with small crosses to line it up with the last one. You get a zip with one file per hooping.`}
                  {split.oversize.length > 0 && ` ${split.oversize.length} object${split.oversize.length === 1 ? ' is' : 's are'} too big for one hooping, so check them.`}
                </p>
              )}
            </div>
          )}
          {letterings.length > 0 && !splitting && !positioned.length && (
            <div className="ex-team">
              <button
                type="button"
                className="disclosure"
                aria-expanded={teamOpen}
                onClick={() => setTeamOpen((v) => !v)}
              >
                <Icon name={teamOpen ? 'chevron-down' : 'chevron-right'} small />
                <span>
                  <span className="d-title">Team names</span>
                  {!teamOpen && <span className="d-sub">One file per name, for shirts and bags</span>}
                </span>
              </button>
              {teamOpen && (
                <>
                  {letterings.length > 1 && (
                    <Select
                      id="teamtext"
                      aria-label="Lettering to change"
                      value={teamText}
                      onChange={setTeamText}
                      options={letterings.map((o) => ({ value: o.id, label: `Change “${o.text!.content.split('\n')[0]}”` }))}
                    />
                  )}
                  <textarea
                    className="team-names"
                    aria-label="Names, one per line"
                    placeholder={'Names, one per line\nAlex\nSam\nJordan'}
                    rows={5}
                    value={teamList}
                    onChange={(e) => setTeamList(e.target.value)}
                    onKeyDown={(e) => e.stopPropagation()}
                  />
                  <p className="meta" role="status">
                    {teamNames.length >= 2
                      ? `${Math.min(teamNames.length, 100)} names: you get a zip with one ${format} file per name.`
                      : 'Add two or more names. Each file is the whole design with that name in place of the lettering.'}
                  </p>
                </>
              )}
            </div>
          )}
          {(outOfHoop && !splitting && !positioned.length) || (long && !positions) ? (
            <div className="compat bad" role="alert">
              <Icon name="error" />
              <div>
                <b>Too big for the hoop</b>
                <p>
                  The design ({size}) does not fit the {hoopLabel(project.hoop)} mm hoop. Your machine will refuse the file — scale it to fit or choose a larger hoop first.
                </p>
              </div>
            </div>
          ) : (
            <div className="compat ok">
              <Icon name="check-circle" />
              <div>
                <b>{machineFormat === format && project.machine.brand !== 'other' ? `Ready for your ${machine.name}` : `Ready to export as ${format}`}</b>
                <p>
                  {positioned.length ? `The design (${size}) is shared out over the ${hoopLabel(long!)} mm hoop. ` : splitting ? `The design (${size}) is split to fit the ${hoopLabel(hoopFor!)} mm hoop. ` : `The design (${size}) fits the ${hoopLabel(project.hoop)} mm hoop. `}
                  {info.keepsColors
                    ? `${format} keeps your thread colors.`
                    : `${format} does not store thread colors, so your machine shows its own. Use the color sheet to pick threads.`}
                </p>
              </div>
            </div>
          )}
          <label htmlFor="fname" className="ex-h">
            File name
          </label>
          <div className="fname">
            <input id="fname" value={name} onChange={(e) => setName(e.target.value.replace(/[\\/:*?"<>|]/g, ''))} onKeyDown={(e) => e.stopPropagation()} />
            <span className="mono ext">.{info.ext}</span>
          </div>
          <p className="ex-price-note">
            <Icon name="check-circle" small />{' '}
            {allFree
              ? 'Every machine file is free while we test the site. Sign in to download.'
              : (SITE.notes?.saving ?? 'Next: see your design and download the file.')}
          </p>
          <label className="check">
            <input type="checkbox" checked={sheet} onChange={(e) => setSheet(e.target.checked)} />
            Also download a printable color sheet (PDF)
          </label>
          {hasApplique && (
            <label className="check">
              <input type="checkbox" checked={cut} onChange={(e) => setCut(e.target.checked)} />
              Appliqué cut file (SVG)
            </label>
          )}
          <label className="check">
            <input type="checkbox" checked={json} onChange={(e) => setJson(e.target.checked)} />
            Also save the editable design (.xtatami)
          </label>
        </div>
        <div className="export-right">
          <h3 className="ex-h">Summary</h3>
          {thumb ? <img className="ex-thumb" src={thumb} alt={`Preview of ${project.name}`} /> : <div className="ex-thumb" />}
          <dl className="ex-stats">
            <dt>Stitches</dt>
            <dd className="mono">{fmtInt(plan.stitchCount)}</dd>
            <dt>Size</dt>
            <dd className="mono">{size}</dd>
            <dt>Sew time</dt>
            <dd className="mono">≈ {Math.max(1, Math.round(sewMinutes(plan.stitchCount, project.spm ?? 800)))} min</dd>
            <dt>Trims</dt>
            <dd className="mono">{plan.trims}</dd>
          </dl>
          <div className="meta thread-order-h">Thread order · {chart}</div>
          <ol className="thread-order">
            {blocks.map((t, i) => (
              <li key={`${t.id}-${i}`}>
                <span className="meta idx">{i + 1}</span>
                <span className="swatch-dot" style={{ background: t.hex }} />
                <span className="t-name">{t.name}</span>
                <span className="meta mono">{t.chartCode ?? '—'}</span>
              </li>
            ))}
          </ol>
          {blocks.some((t) => !t.chartCode) && <p className="meta small-note">Add {chart} thread numbers by double-clicking a thread in the Threads strip.</p>}
        </div>
      </div>
    </Dialog>
  );
}
