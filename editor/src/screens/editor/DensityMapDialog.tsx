import { useEffect, useMemo, useRef } from 'react';
import { Dialog } from '../../components/ui';
import { DENSITY_STOPS, densityColor, densityGrid, tooDenseShare } from '../../render/densityMap';
import { useEditor } from '../../store/editor';

/** The design coloured by how closely its needle points are packed (design menu). */
export function DensityMapDialog({ onClose }: { onClose(): void }) {
  const plan = useEditor((s) => s.plan);
  const grid = useMemo(() => (plan ? densityGrid(plan) : null), [plan]);
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || !grid) return;
    c.width = grid.cols;
    c.height = grid.rows;
    const ctx = c.getContext('2d');
    if (!ctx) return;
    const img = ctx.createImageData(grid.cols, grid.rows);
    grid.values.forEach((v, i) => {
      if (!v) return;
      const [r, g, b] = densityColor(v);
      img.data.set([r, g, b, 255], i * 4);
    });
    ctx.putImageData(img, 0, 0);
  }, [grid]);
  const share = grid ? tooDenseShare(grid) : 0;
  return (
    <Dialog title="Density map" onClose={onClose}>
      <div className="density-map">
        {grid ? (
          <>
            <canvas ref={ref} className="density-canvas" style={{ aspectRatio: `${grid.cols} / ${grid.rows}` }} aria-label="Density map of the design" role="img" />
            <ul className="density-legend" aria-label="Needle points per square millimetre">
              {DENSITY_STOPS.map((s) => (
                <li key={s.label}>
                  <span className="swatch-dot" style={{ background: `rgb(${s.rgb.join(',')})` }} />
                  {s.label} <span className="meta">({s.at}+ per mm²)</span>
                </li>
              ))}
            </ul>
            <p className="meta" role="status">
              {share > 0.005
                ? `${Math.round(share * 100)} % of the stitched area is too dense. Open up the spacing there, or remove stitches hidden underneath.`
                : 'No part of the design is packed too densely.'}
            </p>
          </>
        ) : (
          <p className="meta">Add some stitches first.</p>
        )}
      </div>
    </Dialog>
  );
}
