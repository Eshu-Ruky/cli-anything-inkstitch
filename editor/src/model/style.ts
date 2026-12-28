import { areasOf } from '../engine/geom';
import type { AdvancedParams, ObjectParams, StitchObject, StitchType } from './types';

/** Stitch settings copied from one object, to paste onto others ("match properties"). */
export interface CopiedStyle {
  type: StitchType;
  params: ObjectParams;
  advanced: AdvancedParams;
  /** The object they came from (its id, and its name for the button's tooltip). */
  fromId: string;
  fromName: string;
}

export function copyStyle(o: StitchObject): CopiedStyle | null {
  if (o.type === 'stitches') return null;
  return { type: o.type, params: structuredClone(o.params), advanced: structuredClone(o.advanced), fromId: o.id, fromName: o.name };
}

/** Whether an object's shape can take a stitch type. */
export function canTake(o: StitchObject, type: StitchType): boolean {
  if (o.type === 'stitches' || type === 'stitches') return false;
  const closed = areasOf(o.geometry).length > 0;
  if (type === 'tatami' || type === 'contour') return closed || o.geometry.kind === 'satin';
  if (type === 'applique') return closed && !o.text;
  return true;
}

/**
 * Paste copied settings onto an object. The shape, thread, lettering and sewing points stay.
 * If the shape can't take the copied stitch type (a line can't be a fill), it keeps its own
 * type and only the settings that apply to both are pasted.
 */
export function pasteStyle(o: StitchObject, style: CopiedStyle): StitchObject {
  if (o.type === 'stitches') return o;
  const type = canTake(o, style.type) ? style.type : o.type;
  const params: ObjectParams = { ...structuredClone(style.params) };
  // A satin column's width comes from its rails; a satin border's width is a setting.
  if (o.geometry.kind === 'satin') {
    if (o.params.width === undefined) delete params.width;
    else params.width = o.params.width;
  } else if (type === 'satin' && params.width === undefined) params.width = o.params.width ?? 30;
  return { ...o, type, params, advanced: structuredClone(style.advanced) };
}
