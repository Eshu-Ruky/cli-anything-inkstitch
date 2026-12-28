import { useEffect, useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { SegmentedControl, toast } from '../../components/ui';
import { placeDesign, places, wishFor, type Look } from '../../host';
import { useEditor } from '../../store/editor';

/** Put the design on the product of the page the editor is in (a cap, …). Shows only there. */
export function PlaceButton() {
  const target = places();
  const project = useEditor((s) => s.project)!;
  const plan = useEditor((s) => s.plan);
  const planFor = useEditor((s) => s.planFor);
  const [open, setOpen] = useState(false);
  const [spot, setSpot] = useState('');
  const [look, setLook] = useState<Look>('flat');
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', away);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);
  if (!target) return null;
  const toggle = () => {
    const wish = wishFor(project.id);
    setSpot(target.spots.some((x) => x.id === wish?.place) ? wish!.place! : target.spots[0].id);
    setLook(wish?.look ?? (project.objects.some((o) => o.visible && o.params.puff) ? 'puff' : 'flat'));
    setOpen(!open);
  };
  const ready = !!plan?.stitchCount && planFor === project;
  const put = () => {
    try {
      placeDesign(project, plan!, spot, look);
      setOpen(false);
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'error');
    }
  };
  return (
    <div className="menu-wrap" ref={ref}>
      <button className="btn" aria-haspopup="dialog" aria-expanded={open} disabled={!plan?.stitchCount} onClick={toggle}>
        <Icon name="shirt" small />
        {target.label}
      </button>
      {open && (
        <div className="popover place-pop" role="dialog" aria-label={target.label}>
          <span className="label-caps">Where</span>
          <SegmentedControl<string> label="Where" value={spot} onChange={setSpot} options={target.spots.map((x) => ({ value: x.id, label: x.label }))} />
          <span className="label-caps">Look</span>
          <SegmentedControl<Look> label="Look" value={look} onChange={setLook} options={[{ value: 'flat', label: 'Flat' }, { value: 'puff', label: '3D puff' }]} />
          <button className="btn pri" disabled={!ready} onClick={put}>
            {target.label}
          </button>
        </div>
      )}
    </div>
  );
}
