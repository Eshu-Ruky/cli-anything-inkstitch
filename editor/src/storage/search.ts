import type { ProjectSummary } from './db';

export type DesignSort = 'recent' | 'name' | 'most-stitches' | 'fewest-stitches' | 'largest' | 'smallest';

const area = (p: ProjectSummary) => (p.size ? p.size.w * p.size.h : 0);

/**
 * Saved designs that match a search, in the chosen order. The search matches the name, the
 * file name and thread names, numbers and colours (several words must all match). Words like
 * "<100mm", ">80mm", "<5000" or ">10k" filter by the longest side or by stitch count.
 */
export function searchDesigns(list: ProjectSummary[], query: string, sort: DesignSort = 'recent'): ProjectSummary[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const out = list.filter((p) => {
    const hay = [p.name, p.fileName ?? '', ...(p.threads ?? [])].join(' ').toLowerCase();
    return words.every((w) => {
      const m = /^([<>])(\d+(?:\.\d+)?)(k|mm|cm|in)?$/.exec(w);
      if (!m) return hay.includes(w);
      const n = Number(m[2]);
      const unit = m[3];
      if (unit === 'k' || !unit) {
        const v = unit === 'k' ? n * 1000 : n;
        const sc = p.stitchCount ?? 0;
        return m[1] === '<' ? sc < v : sc > v;
      }
      const side = p.size ? Math.max(p.size.w, p.size.h) : 0; // 0.1 mm
      const v = n * (unit === 'mm' ? 10 : unit === 'cm' ? 100 : 254);
      return m[1] === '<' ? side < v : side > v;
    });
  });
  const by: Record<DesignSort, (a: ProjectSummary, b: ProjectSummary) => number> = {
    recent: (a, b) => b.updatedAt - a.updatedAt,
    name: (a, b) => a.name.localeCompare(b.name),
    'most-stitches': (a, b) => (b.stitchCount ?? 0) - (a.stitchCount ?? 0),
    'fewest-stitches': (a, b) => (a.stitchCount ?? 0) - (b.stitchCount ?? 0),
    largest: (a, b) => area(b) - area(a),
    smallest: (a, b) => area(a) - area(b),
  };
  return out.sort(by[sort]);
}
