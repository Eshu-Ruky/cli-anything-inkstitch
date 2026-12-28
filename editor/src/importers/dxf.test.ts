import { describe, expect, it } from 'vitest';
import { dxfToSvg, parseDxf } from './dxf';
import { importSvg } from './svg';

const dxf = (units: number, entities: string) =>
  ['0', 'SECTION', '2', 'HEADER', '9', '$INSUNITS', '70', String(units), '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES', entities, '0', 'ENDSEC', '0', 'EOF'].join('\n');

const square = ['0', 'LWPOLYLINE', '8', '0', '90', '4', '70', '1', '10', '0', '20', '0', '10', '40', '20', '0', '10', '40', '20', '40', '10', '0', '20', '40'].join('\n');
const circle = ['0', 'CIRCLE', '62', '1', '10', '100', '20', '20', '40', '10'].join('\n');
const lines = ['0', 'LINE', '10', '0', '20', '60', '11', '30', '21', '60', '0', 'LINE', '10', '30', '20', '60', '11', '30', '21', '80'].join('\n');

describe('DXF import', () => {
  it('reads closed polylines, circles and joins loose lines', () => {
    const d = parseDxf(dxf(4, [square, circle, lines].join('\n')));
    expect(d.unitMm).toBe(1);
    const closed = d.paths.filter((p) => p.closed);
    const open = d.paths.filter((p) => !p.closed);
    expect(closed).toHaveLength(2);
    expect(open).toHaveLength(1);
    expect(open[0].points).toHaveLength(3);
  });

  it('keeps the real size (inches) and makes closed shapes fills, lines runs', () => {
    // A 1 x 1 inch square and a short line, drawn in inches.
    const sq = ['0', 'LWPOLYLINE', '90', '4', '70', '1', '10', '0', '20', '0', '10', '1', '20', '0', '10', '1', '20', '1', '10', '0', '20', '1'].join('\n');
    const ln = ['0', 'LINE', '10', '0', '20', '1.5', '11', '1', '21', '1.5'].join('\n');
    const svg = dxfToSvg(dxf(1, sq + '\n' + ln));
    const res = importSvg(svg, { hoop: { width: 1000, height: 1000 }, threads: [] });
    const fill = res.objects.find((o) => o.type === 'tatami')!;
    const xs = (fill.geometry as { points: [number, number][] }).points.map((p) => p[0]);
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(254, -1);
    expect(res.objects.some((o) => o.type === 'run')).toBe(true);
  });

  it('turns bulges into arcs', () => {
    // Two points with a bulge of 1 = a half circle.
    const half = ['0', 'LWPOLYLINE', '90', '2', '70', '0', '10', '0', '20', '0', '42', '1', '10', '20', '20', '0'].join('\n');
    const d = parseDxf(dxf(4, half));
    const ys = d.paths[0].points.map((p) => p[1]);
    expect(Math.min(...ys)).toBeCloseTo(-10, 0);
  });

  it('says when there is nothing to sew', () => {
    expect(() => parseDxf(dxf(4, ''))).toThrow(/No lines/);
    expect(() => parseDxf('0\nEOF\n')).toThrow(/no drawing/);
  });
});
