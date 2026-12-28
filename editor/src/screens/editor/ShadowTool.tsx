import { useState } from 'react';
import { Icon } from '../../components/Icon';
import { NumberInput, SegmentedControl } from '../../components/ui';
import type { ShadowDirection } from '../../model/shadow';
import { fromDisplay, toDisplay } from '../../model/units';
import { useEditor } from '../../store/editor';

const COLORS = ['#2b2b2b', '#5a5a5a', '#1f2a44', '#4a2c5e', '#7a1f2b'];

/**
 * "Shadow": a folded row under the object's settings (Ruky wants the studio
 * uncluttered). Open it, pick the side, how far and the colour, then Add.
 */
export function ShadowTool({ ids }: { ids: string[] }) {
  const units = useEditor((s) => s.project!.units);
  const [open, setOpen] = useState(false);
  const [direction, setDirection] = useState<ShadowDirection>('down-right');
  const [distance, setDistance] = useState(15); // 1.5 mm
  const [hex, setHex] = useState(COLORS[0]);

  return (
    <>
      <button className="disclosure" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? 'chevron-down' : 'chevron-right'} small />
        <span>
          <span className="d-title">Shadow</span>
          {!open && <span className="d-sub">A darker copy behind, to make it stand out</span>}
        </span>
      </button>
      {open && (
        <div className="shadow-tool">
          <SegmentedControl<ShadowDirection>
            label="Shadow direction"
            grid
            value={direction}
            onChange={setDirection}
            options={[
              { value: 'down-right', label: <span aria-label="Down and right">↘</span> },
              { value: 'down-left', label: <span aria-label="Down and left">↙</span> },
              { value: 'up-right', label: <span aria-label="Up and right">↗</span> },
              { value: 'up-left', label: <span aria-label="Up and left">↖</span> },
            ]}
          />
          <div className="prop-line">
            <span className="prop-label">Distance</span>
            <div className="num-fixed">
              <NumberInput
                label="Shadow distance"
                value={toDisplay(distance, units)}
                unit={units}
                decimals={units === 'mm' ? 1 : 2}
                min={toDisplay(5, units)}
                max={toDisplay(60, units)}
                onChange={(v) => setDistance(Math.round(fromDisplay(v, units)))}
              />
            </div>
          </div>
          <div className="prop-line">
            <span className="prop-label">Colour</span>
            <div className="shadow-colors" role="radiogroup" aria-label="Shadow colour">
              {COLORS.map((c) => (
                <button
                  key={c}
                  role="radio"
                  aria-checked={hex === c}
                  aria-label={c}
                  className="shadow-swatch"
                  style={{ background: c }}
                  onClick={() => setHex(c)}
                />
              ))}
              <label className="shadow-swatch custom" title="Any colour">
                <input type="color" aria-label="Any shadow colour" value={hex} onChange={(e) => setHex(e.target.value)} />
              </label>
            </div>
          </div>
          <button className="btn small pri" onClick={() => useEditor.getState().addShadow(ids, direction, distance, hex)}>
            Add shadow
          </button>
        </div>
      )}
    </>
  );
}
