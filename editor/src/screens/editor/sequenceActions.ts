import { toast } from '../../components/ui';
import { backgroundEngine } from '../../engine/client';
import { jumpCost, shortestOrder } from '../../model/sequence';
import { fmtLenCompact } from '../../model/units';
import { useEditor } from '../../store/editor';

/**
 * "Shorten jumps": reorder objects within each colour so each one starts next to where the
 * last one ended, then keep the new order only if the real stitches jump less.
 */
export async function shortenJumps(): Promise<void> {
  const s = useEditor.getState();
  const project = s.project;
  if (!project) return;
  const objects = shortestOrder(project);
  const same = objects.every((o, i) => o === project.objects[i]);
  if (!same) {
    const engine = backgroundEngine();
    const [before, after] = await Promise.all([
      s.plan && s.planFor === project ? Promise.resolve({ plan: s.plan }) : engine.run(project),
      engine.run({ ...project, objects }),
    ]);
    const a = jumpCost(before.plan);
    const b = jumpCost(after.plan);
    // The design may have changed while the engine worked.
    if (useEditor.getState().project === project && b.length < a.length * 0.97) {
      useEditor.getState().update((p) => ({ ...p, objects }));
      const fewer = a.trims - b.trims;
      const u = project.units;
      toast(`Jumps cut from ${fmtLenCompact(a.length, u)} to ${fmtLenCompact(b.length, u)} ${u}${fewer > 0 ? `, ${fewer} fewer trim${fewer === 1 ? '' : 's'}` : ''}.`);
      return;
    }
  }
  toast('The sewing order already has about the shortest jumps.');
}
