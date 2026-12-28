import { describe, expect, it } from 'vitest';
import { svgHasPicture } from './svgPicture';

const PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';

describe('svgHasPicture', () => {
  it('finds a picture wrapped in an SVG (Canva, converters)', () => {
    expect(svgHasPicture(`<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 10 10"><image width="10" height="10" xlink:href="${PNG}"/></svg>`)).toBe(true);
    expect(svgHasPicture(`<svg xmlns="http://www.w3.org/2000/svg"><g><image href="${PNG}"/></g></svg>`)).toBe(true);
  });
  it('leaves shape-only SVGs alone', () => {
    expect(svgHasPicture('<svg xmlns="http://www.w3.org/2000/svg"><circle r="5"/></svg>')).toBe(false);
    expect(svgHasPicture('<svg xmlns="http://www.w3.org/2000/svg"><text>image</text></svg>')).toBe(false);
  });
  it('ignores files that are not SVG', () => {
    expect(svgHasPicture('<image')).toBe(false);
  });
});
