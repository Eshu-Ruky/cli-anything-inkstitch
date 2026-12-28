import { objectsBounds, scaleObject, translateObject } from './transform';
import type { StitchObject } from './types';

/** Objects scaled together to `width`, or less where they would be taller than `maxHeight`, and centered. */
export function fitGeometry(objs: StitchObject[], width: number, maxHeight: number): StitchObject[] {
  const b = objectsBounds(objs);
  if (!b || b.maxX <= b.minX || b.maxY <= b.minY) return objs;
  const s = Math.min(width / (b.maxX - b.minX), maxHeight / (b.maxY - b.minY));
  const cx = (b.minX + b.maxX) / 2;
  const cy = (b.minY + b.maxY) / 2;
  return objs.map((o) => translateObject(scaleObject(o, s, s, cx, cy), -Math.round(cx), -Math.round(cy)));
}
