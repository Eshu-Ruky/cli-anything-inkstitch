/**
 * The design as the final stitch engine reads it (CLI `document import-design`): the project
 * itself, with this editor's own stitches beside each object. The engine makes the final
 * stitches from the shapes and settings; an object with a stitch it has no equal for (a motif
 * fill, chain stitch, …) is sewn from these instead, so it comes out as shown here.
 */
import { usesKeptStitches } from '../engine/kept';
import { CMD, type Project, type StitchObject, type StitchPlan } from '../model/types';

export interface SewnStitches {
  /** Flat [x, y, cmd, …], like Geometry 'stitches'. */
  data: number[];
  /** Sew these even where the engine could make its own (an imported part that was not edited). */
  always?: boolean;
}

export type EngineDesign = Omit<Project, 'objects' | 'backdrop'> & { objects: (StitchObject & { sewn?: SewnStitches })[] };

export function engineDesign(project: Project, plan: StitchPlan): EngineDesign {
  const { backdrop: _picture, ...rest } = project;
  return {
    ...rest,
    objects: project.objects.map((o, i) => {
      if (!o.visible || o.geometry.kind === 'stitches') return o;
      // Its stitches are in `sewn`; the originals would only make the file bigger.
      const { kept: _kept, ...plain } = o;
      const stat = plan.objectStats[i];
      const data: number[] = [];
      for (let k = stat.start; k < stat.end; k++) {
        const c = plan.cmds[k];
        const own = plan.obj[k] === i;
        // The move to the object is a connector, but its landing point is where the first stitch goes in.
        if (own ? c !== CMD.COLOR_CHANGE && c !== CMD.END : c === CMD.JUMP) data.push(plan.xs[k], plan.ys[k], c);
      }
      // Nothing sewn here (too small, or too big for any hoop): the final file has nothing there either.
      if (!stat.stitches) return { ...plain, visible: false };
      return { ...plain, sewn: { data, ...(usesKeptStitches(o) ? { always: true } : {}) } };
    }),
  };
}
