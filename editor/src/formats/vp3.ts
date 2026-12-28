/**
 * Husqvarna Viking / Pfaff VP3 writer.
 *
 * Ported from pyembroidery's Vp3Writer
 * (MIT License, Copyright (c) 2018 Tatarize).
 *
 * Encoding choices:
 * - VP3 has no jump command: jumps are folded into the next stitch, which
 *   uses the long form (80 01 dx16 dy16 80 02) when beyond +-127.
 * - TRIM: 80 03. END: 80 03 (explicit final trim).
 * - COLOR_CHANGE: starts a new color block. STOP: a new color block with the
 *   same thread (the machine pauses at each block).
 * Units in the header are 1/1000 mm (0.1 mm * 100).
 */
import type { StitchPattern } from '../model/types';
import { CMD } from '../model/types';
import type { Extents, NormThread, ReadThread, Rec } from './util';
import { ByteWriter, RecordSink, finishRead, normalize, recExtents, rgbToHex } from './util';

const PRODUCER = 'Produced by     Software Ltd';

function string16(w: ByteWriter, s: string): void {
  w.u16be(s.length * 2);
  w.utf16be(s);
}

/** UTF-8 string with a 16-bit big-endian byte length. */
function string8(w: ByteWriter, s: string): void {
  const b = new TextEncoder().encode(s);
  w.u16be(b.length);
  w.bytes(b);
}

/** Reserves a 32-bit "distance to end of block" field; returns a patcher. */
function placeholder(w: ByteWriter): () => void {
  const at = w.length;
  w.u32be(0);
  return () => w.setU32be(at, w.length - at - 4);
}

function colorBlocks(recs: Rec[]): Rec[][] {
  const out: Rec[][] = [];
  let start = 0;
  for (let i = 0; i < recs.length; i++) {
    if (recs[i].c === CMD.COLOR_CHANGE) {
      out.push(recs.slice(start, i));
      start = i;
    }
  }
  out.push(recs.slice(start));
  return out;
}

function writeStitches(w: ByteWriter, recs: Rec[], fx: number, fy: number): void {
  w.u8(0).u8(1).u8(0);
  const done = placeholder(w);
  w.u8(0x0a).u8(0xf6).u8(0x00);
  let lx = fx, ly = fy;
  for (const r of recs) {
    if (r.c === CMD.END || r.c === CMD.TRIM) {
      w.u8(0x80).u8(0x03);
      if (r.c === CMD.END) break;
      continue;
    }
    if (r.c !== CMD.STITCH) continue; // jumps fold into the next stitch
    const dx = r.x - lx;
    const dy = r.y - ly;
    lx += dx;
    ly += dy;
    if (dx >= -127 && dx <= 127 && dy >= -127 && dy <= 127) {
      w.i8(dx).i8(dy);
    } else {
      w.u8(0x80).u8(0x01).u16be(dx).u16be(dy).u8(0x80).u8(0x02);
    }
  }
  done();
}

function writeThread(w: ByteWriter, t: NormThread): void {
  w.u8(1).u8(0); // single color, no transition
  w.u24be(t.rgb);
  w.bytes([0, 0, 0, 5, 0x28]); // no parts, no length, rayon 40wt
  string8(w, t.chartCode ?? '');
  string8(w, t.name || t.hex);
  string8(w, t.brand ?? '');
}

function writeColorBlock(w: ByteWriter, first: boolean, cx: number, cy: number, recs: Rec[], t: NormThread): void {
  w.u8(0).u8(5).u8(0);
  const done = placeholder(w);
  let fx = 0, fy = 0, lx = 0, ly = 0;
  if (recs.length) {
    fx = first ? 0 : recs[0].x;
    fy = first ? 0 : recs[0].y;
    lx = recs[recs.length - 1].x;
    ly = recs[recs.length - 1].y;
  }
  w.u32be(Math.trunc(fx - cx) * 100);
  w.u32be(Math.trunc(-(fy - cy)) * 100);
  writeThread(w, t);
  w.u32be(Math.trunc(lx - fx) * 100);
  w.u32be(Math.trunc(-(ly - fy)) * 100);
  writeStitches(w, recs, fx, fy);
  w.u8(0);
  done();
}

function writeDesign(w: ByteWriter, e: Extents, blocks: Rec[][], threads: NormThread[]): void {
  w.u8(0).u8(3).u8(0);
  const done = placeholder(w);
  const width = e.maxX - e.minX;
  const height = e.maxY - e.minY;
  const hw = width / 2;
  const hh = height / 2;
  const cx = e.maxX - hw;
  const cy = e.maxY - hh;
  w.u32be(Math.trunc(cx) * 100);
  w.u32be(Math.trunc(cy) * -100);
  w.u8(0).u8(0).u8(0);
  w.u32be(Math.trunc(hw) * -100);
  w.u32be(Math.trunc(hw) * 100);
  w.u32be(Math.trunc(hh) * -100);
  w.u32be(Math.trunc(hh) * 100);
  w.u32be(width * 100);
  w.u32be(height * 100);
  string16(w, '');
  w.u8(0x64).u8(0x64);
  w.u32be(4096).u32be(0).u32be(0).u32be(4096);
  w.ascii('xxPP').u8(1).u8(0);
  string16(w, PRODUCER);
  w.u16be(blocks.length);
  blocks.forEach((b, i) => writeColorBlock(w, i === 0, cx, cy, b, threads[i] ?? threads[threads.length - 1]));
  done();
}

export function writeVp3(p: StitchPattern): Uint8Array {
  const norm = normalize(p, { maxJump: 3200, maxStitch: 255, fullJump: false, stopAsColorChange: true });
  const threads: NormThread[] = norm.threads.length
    ? norm.threads
    : [{ hex: '#000000', name: 'Black', rgb: 0, chartCode: null, brand: null }];
  const w = new ByteWriter(1024 + norm.recs.length * 2);
  w.ascii('%vsm%').u8(0);
  string16(w, PRODUCER);
  w.u8(0).u8(2).u8(0);
  const done = placeholder(w);
  string16(w, '');
  const blocks = colorBlocks(norm.recs);
  const e = recExtents(norm.recs);
  w.u32be(e.maxX * 100);
  w.u32be(e.minY * -100);
  w.u32be(e.minX * 100);
  w.u32be(e.maxY * -100);
  const ends = norm.recs.filter((r) => r.c === CMD.END).length;
  w.u32be(norm.recs.length - ends);
  w.u8(0);
  w.u8(blocks.length);
  w.u8(12);
  w.u8(0);
  w.u8(1); // one design
  writeDesign(w, e, blocks, threads);
  done();
  return w.toBytes();
}

/**
 * VP3 reader. Ported from heatstitch's VP3 parser (MIT License, Copyright (c) 2026 Daniel Pfeffer),
 * which follows pyembroidery (MIT). Header positions are in 0.001 mm with y up; stitch deltas are in
 * 0.1 mm with y down. VP3 has no jumps: a move is a long stitch. Thread colours are real RGB with
 * brand and catalog number.
 */
export function readVp3(bytes: Uint8Array): StitchPattern {
  const short = 'VP3: file too short';
  const sig = '%vsm%';
  for (let k = 0; k < sig.length; k++) if (bytes[k] !== sig.charCodeAt(k)) throw new Error('VP3: missing %vsm% signature');
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let i = 6;
  const need = (n: number) => {
    if (i + n > bytes.length) throw new Error(short);
  };
  const u8 = () => (need(1), bytes[i++]);
  const u16 = () => (need(2), (i += 2), view.getUint16(i - 2, false));
  const i32 = () => (need(4), (i += 4), view.getInt32(i - 4, false));
  const u32 = () => (need(4), (i += 4), view.getUint32(i - 4, false));
  const skipString = () => {
    const n = u16();
    need(n);
    i += n;
  };
  const string8 = () => {
    const n = u16();
    need(n);
    i += n;
    return new TextDecoder().decode(bytes.subarray(i - n, i)).trim();
  };

  skipString(); // "Produced by ..."
  i += 7;
  skipString(); // settings
  i += 32;
  const centerX = i32() / 100;
  const centerY = -i32() / 100;
  i += 27;
  skipString();
  i += 24;
  skipString();
  const count = u16();

  const sink = new RecordSink();
  const threads: ReadThread[] = [];
  const s8 = (v: number) => (v > 127 ? v - 256 : v);
  for (let k = 0; k < count; k++) {
    i += 3;
    const blockLen = u32();
    const blockEnd = i + blockLen;
    if (blockEnd > bytes.length) throw new Error('VP3: color block out of range');
    const sx = Math.round(i32() / 100 + centerX);
    const sy = Math.round(-i32() / 100 + centerY);
    if (k > 0) sink.add(CMD.COLOR_CHANGE);
    if (sx !== sink.x || sy !== sink.y) sink.add(CMD.JUMP, sx - sink.x, sy - sink.y);
    const tones = u8();
    i += 1; // transition
    let rgb = [0, 0, 0];
    for (let t = 0; t < tones; t++) {
      need(3);
      rgb = [bytes[i], bytes[i + 1], bytes[i + 2]];
      i += 6;
    }
    i += 2; // thread type, weight
    const catalog = string8();
    const name = string8();
    const brand = string8();
    const hex = rgbToHex((rgb[0] << 16) | (rgb[1] << 8) | rgb[2]);
    threads.push({ hex, name: name || hex, chartCode: catalog || null, brand: brand || undefined });
    i += 15 + 3;
    let p = i;
    while (p + 1 < blockEnd) {
      const b0 = bytes[p], b1 = bytes[p + 1];
      p += 2;
      if (b0 !== 0x80) {
        sink.add(CMD.STITCH, s8(b0), s8(b1));
      } else if (b1 === 0x01) {
        if (p + 4 > blockEnd) break;
        const dx = view.getInt16(p, false);
        const dy = view.getInt16(p + 2, false);
        p += 6; // the long stitch is followed by 0x80 0x02
        sink.add(CMD.STITCH, dx, dy);
      } else if (b1 === 0x03) {
        sink.add(CMD.TRIM);
      }
    }
    i = blockEnd;
  }
  return finishRead(sink, threads, 'Untitled');
}
