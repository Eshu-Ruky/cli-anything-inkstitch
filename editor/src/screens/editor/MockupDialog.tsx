import { useMemo, useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { Dialog, SegmentedControl, toast } from '../../components/ui';
import { downloadBytes, fileBaseName } from '../../export/export';
import { designImage } from '../../render/stitchRender';
import { useEditor } from '../../store/editor';

/**
 * Try the design on a garment. Every garment is drawn in millimetres, so the
 * design sits on it at its real sewn size. Shapes and placements are our own.
 */

type Placement = { id: string; label: string; x: number; y: number; maxW: number; maxH: number };
type Garment = {
  id: string;
  label: string;
  w: number;
  h: number;
  /** Main fabric outline. */
  body: string;
  /** Pieces drawn on top in the same colour (collar, brim, pocket…). */
  parts?: string[];
  /** Seams and folds, drawn as faint lines. */
  seams?: string[];
  placements: Placement[];
  defaultColor: string;
};

const TEE_BODY =
  'M380,40 Q450,100 520,40 L640,62 L862,214 L792,326 L712,276 L712,778 Q450,794 188,778 L188,276 L108,326 L38,214 L260,62 Z';
const TEE_NECK = 'M380,40 Q450,100 520,40 Q450,122 380,40 Z';

const GARMENTS: Garment[] = [
  {
    id: 'tee',
    label: 'T-shirt',
    w: 900,
    h: 810,
    body: TEE_BODY,
    parts: [TEE_NECK],
    seams: ['M712,276 L640,62', 'M188,276 L260,62', 'M792,326 L862,214 L840,200 L770,312', 'M108,326 L38,214 L60,200 L130,312', 'M188,752 Q450,768 712,752'],
    placements: [
      { id: 'left-chest', label: 'Left chest', x: 590, y: 240, maxW: 100, maxH: 100 },
      { id: 'center-chest', label: 'Centre chest', x: 450, y: 330, maxW: 280, maxH: 280 },
    ],
    defaultColor: '#F4F2EC',
  },
  {
    id: 'polo',
    label: 'Polo',
    w: 900,
    h: 810,
    body: TEE_BODY,
    parts: [
      // collar flaps and placket
      'M380,40 L330,120 L440,150 L450,108 Z',
      'M520,40 L570,120 L460,150 L450,108 Z',
      'M432,108 L468,108 L468,250 L432,250 Z',
    ],
    seams: ['M712,276 L640,62', 'M188,276 L260,62', 'M792,326 L862,214 L840,200 L770,312', 'M108,326 L38,214 L60,200 L130,312', 'M188,752 Q450,768 712,752', 'M380,40 Q450,70 520,40'],
    placements: [{ id: 'left-chest', label: 'Left chest', x: 600, y: 250, maxW: 90, maxH: 90 }],
    defaultColor: '#1C2B4A',
  },
  {
    id: 'hoodie',
    label: 'Hoodie',
    w: 1000,
    h: 900,
    body: 'M400,90 Q500,150 600,90 L740,110 Q820,140 850,260 L950,780 L860,800 L790,420 L790,860 Q500,876 210,860 L210,420 L140,800 L50,780 L150,260 Q180,140 260,110 Z',
    parts: [
      // hood lying behind the neck, then the pocket
      'M330,100 Q340,10 500,10 Q660,10 670,100 Q600,170 500,170 Q400,170 330,100 Z',
      'M330,610 L670,610 L720,800 L280,800 Z',
    ],
    seams: ['M440,160 L430,260', 'M560,160 L570,260', 'M380,615 L330,800', 'M620,615 L670,800', 'M210,820 Q500,836 790,820', 'M150,260 L210,420', 'M850,260 L790,420', 'M140,800 L50,780 L58,748 L146,770', 'M860,800 L950,780 L942,748 L854,770'],
    placements: [
      { id: 'center-chest', label: 'Centre chest', x: 500, y: 380, maxW: 280, maxH: 200 },
      { id: 'left-chest', label: 'Left chest', x: 640, y: 290, maxW: 100, maxH: 100 },
    ],
    defaultColor: '#3B3F47',
  },
  {
    id: 'cap',
    label: 'Cap',
    w: 340,
    h: 250,
    body: 'M30,178 Q36,46 170,34 Q304,46 310,178 Z',
    parts: ['M18,178 Q170,156 322,178 Q330,232 170,240 Q10,232 18,178 Z', 'M164,30 a6,6 0 1 0 12,0 a6,6 0 1 0 -12,0'],
    seams: ['M170,36 L170,176', 'M100,50 Q80,110 92,176', 'M240,50 Q260,110 248,176', 'M30,190 Q170,170 310,190'],
    placements: [{ id: 'front', label: 'Front', x: 170, y: 118, maxW: 110, maxH: 60 }],
    defaultColor: '#0F1420',
  },
  {
    id: 'tote',
    label: 'Tote bag',
    w: 480,
    h: 620,
    body: 'M40,170 L440,170 L440,600 L40,600 Z',
    parts: ['M120,172 Q120,20 240,20 Q360,20 360,172 L330,172 Q330,50 240,50 Q150,50 150,172 Z'],
    seams: ['M40,186 L440,186', 'M40,584 L440,584'],
    placements: [{ id: 'center', label: 'Centre', x: 240, y: 390, maxW: 250, maxH: 250 }],
    defaultColor: '#E9DFC9',
  },
  {
    id: 'towel',
    label: 'Towel',
    w: 440,
    h: 680,
    body: 'M20,20 L420,20 L420,660 L20,660 Z',
    parts: ['M20,520 L420,520 L420,560 L20,560 Z'],
    seams: ['M20,40 L420,40', 'M20,640 L420,640'],
    placements: [{ id: 'above-border', label: 'Above the border', x: 220, y: 440, maxW: 200, maxH: 120 }],
    defaultColor: '#FFFFFF',
  },
];

const COLORS: { name: string; hex: string }[] = [
  { name: 'White', hex: '#F4F2EC' },
  { name: 'Black', hex: '#15171C' },
  { name: 'Navy', hex: '#1C2B4A' },
  { name: 'Heather grey', hex: '#9EA2A8' },
  { name: 'Charcoal', hex: '#3B3F47' },
  { name: 'Red', hex: '#B3222C' },
  { name: 'Forest', hex: '#22432F' },
  { name: 'Royal', hex: '#2649A8' },
  { name: 'Natural', hex: '#E9DFC9' },
  { name: 'Pink', hex: '#E7A9BB' },
];

function shade(hex: string, f: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = (v: number) => Math.max(0, Math.min(255, Math.round(f < 0 ? v * (1 + f) : v + (255 - v) * f)));
  return `rgb(${ch(n >> 16)},${ch((n >> 8) & 255)},${ch(n & 255)})`;
}

function isLight(hex: string): boolean {
  const n = parseInt(hex.slice(1), 16);
  return 0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255) > 150;
}

export function MockupDialog({ onClose }: { onClose(): void }) {
  const project = useEditor((s) => s.project)!;
  const plan = useEditor((s) => s.plan)!;
  const art = useMemo(() => designImage(project, plan, 8), [project, plan]);
  const [garmentId, setGarmentId] = useState('tee');
  const garment = GARMENTS.find((g) => g.id === garmentId)!;
  const [colors, setColors] = useState<Record<string, string>>({});
  const color = colors[garment.id] ?? garment.defaultColor;
  const [placeIds, setPlaceIds] = useState<Record<string, string>>({});
  const place = garment.placements.find((p) => p.id === placeIds[garment.id]) ?? garment.placements[0];
  const svgRef = useRef<SVGSVGElement>(null);

  // Real design size, without the 1 mm padding the picture carries.
  const dw = art ? art.wMm - 2 : 0;
  const dh = art ? art.hMm - 2 : 0;
  const tooBig = dw > place.maxW + 0.5 || dh > place.maxH + 0.5;
  const outline = shade(color, isLight(color) ? -0.28 : 0.22);
  const seam = shade(color, isLight(color) ? -0.14 : 0.12);

  const savePng = async () => {
    const svg = svgRef.current;
    if (!svg) return;
    try {
      const xml = new XMLSerializer().serializeToString(svg);
      const img = new Image();
      img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(xml)}`;
      await img.decode();
      const px = Math.min(2400, Math.round(garment.w * 2.4));
      const c = document.createElement('canvas');
      c.width = px;
      c.height = Math.round((px * garment.h) / garment.w);
      const ctx = c.getContext('2d')!;
      ctx.fillStyle = '#F4F5F7';
      ctx.fillRect(0, 0, c.width, c.height);
      ctx.drawImage(img, 0, 0, c.width, c.height);
      const url = c.toDataURL('image/png');
      const bin = atob(url.split(',')[1]);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      downloadBytes(bytes, `${fileBaseName(project)}-${garment.id}-mockup.png`, 'image/png');
    } catch {
      toast('Could not save the picture.', 'error');
    }
  };

  return (
    <Dialog
      title="Try it on a garment"
      onClose={onClose}
      maxWidth={1040}
      footer={
        <>
          <span className="mockup-note">
            Shown at real size: {dw.toFixed(0)} × {dh.toFixed(0)} mm.
          </span>
          <span style={{ flex: 1 }} />
          <button className="btn" onClick={onClose}>
            Close
          </button>
          <button className="btn pri" onClick={savePng} disabled={!art}>
            <Icon name="download" small /> Save picture
          </button>
        </>
      }
    >
      <div className="mockup">
        <div className="mockup-stage">
          <svg
            ref={svgRef}
            xmlns="http://www.w3.org/2000/svg"
            viewBox={`0 0 ${garment.w} ${garment.h}`}
            role="img"
            aria-label={`${garment.label} mock-up, ${place.label.toLowerCase()}`}
          >
            <defs>
              <linearGradient id="mk-sheen" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor="#fff" stopOpacity=".16" />
                <stop offset=".45" stopColor="#fff" stopOpacity="0" />
                <stop offset="1" stopColor="#000" stopOpacity=".22" />
              </linearGradient>
              <filter id="mk-knit" x="0" y="0" width="100%" height="100%">
                <feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="4" />
                <feColorMatrix values="0 0 0 0 .5  0 0 0 0 .5  0 0 0 0 .5  0 0 0 .09 0" />
                <feComposite in2="SourceGraphic" operator="in" />
              </filter>
              <filter id="mk-shadow" x="-10%" y="-10%" width="120%" height="120%">
                <feDropShadow dx=".4" dy=".7" stdDeviation=".6" floodColor="#000" floodOpacity=".35" />
              </filter>
              <clipPath id="mk-clip">
                <path d={garment.body} />
                {garment.parts?.map((d, i) => <path key={i} d={d} />)}
              </clipPath>
            </defs>
            <g stroke={outline} strokeWidth={Math.max(1.5, garment.w / 380)} strokeLinejoin="round">
              <path d={garment.body} fill={color} />
              {garment.parts?.map((d, i) => <path key={i} d={d} fill={shade(color, isLight(color) ? -0.05 : 0.05)} />)}
            </g>
            <g clipPath="url(#mk-clip)">
              <rect width={garment.w} height={garment.h} fill="#808080" filter="url(#mk-knit)" />
              <rect width={garment.w} height={garment.h} fill="url(#mk-sheen)" />
            </g>
            <g fill="none" stroke={seam} strokeWidth={Math.max(1, garment.w / 600)} strokeDasharray="4 3">
              {garment.seams?.map((d, i) => <path key={i} d={d} />)}
            </g>
            {art && (
              <image
                href={art.url}
                x={place.x - art.wMm / 2}
                y={place.y - art.hMm / 2}
                width={art.wMm}
                height={art.hMm}
                filter="url(#mk-shadow)"
              />
            )}
          </svg>
        </div>
        <div className="mockup-side">
          <div className="mockup-label">Garment</div>
          <SegmentedControl
            label="Garment"
            grid
            className="mockup-garments"
            value={garment.id}
            onChange={setGarmentId}
            options={GARMENTS.map((g) => ({ value: g.id, label: g.label }))}
          />
          <div className="mockup-label">Colour</div>
          <div className="mockup-colors" role="group" aria-label="Fabric colour">
            {COLORS.map((c) => (
              <button
                key={c.hex}
                className="mockup-color"
                style={{ background: c.hex }}
                aria-label={c.name}
                title={c.name}
                aria-pressed={c.hex === color}
                onClick={() => setColors({ ...colors, [garment.id]: c.hex })}
              />
            ))}
          </div>
          {garment.placements.length > 1 && (
            <>
              <div className="mockup-label">Placement</div>
              <SegmentedControl
                label="Placement"
                value={place.id}
                onChange={(v) => setPlaceIds({ ...placeIds, [garment.id]: v })}
                options={garment.placements.map((p) => ({ value: p.id, label: p.label }))}
              />
            </>
          )}
          <div className={`mockup-fit${tooBig ? ' warn' : ''}`}>
            <Icon name={tooBig ? 'error' : 'check'} small />
            <span>
              {tooBig
                ? `Bigger than usual for ${place.label.toLowerCase()} on a ${garment.label.toLowerCase()} (up to about ${place.maxW} × ${place.maxH} mm).`
                : `A usual size for ${place.label.toLowerCase()} (up to about ${place.maxW} × ${place.maxH} mm).`}
            </span>
          </div>
          <p className="prop-hint">The garment is drawn to scale for an adult size L, so the design shows at the size it will sew.</p>
        </div>
      </div>
    </Dialog>
  );
}
