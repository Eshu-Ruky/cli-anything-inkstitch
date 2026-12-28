/**
 * Singer XXX writer.
 *
 * Ported from pyembroidery's XxxWriter
 * (MIT License, Copyright (c) 2018 Tatarize).
 *
 * Encoding choices:
 * - STITCH: dx, -dy as signed bytes when |d| < 124, else 7D dx16 -dy16.
 * - JUMP: 7F 01 dx -dy. TRIM: 7F 03 00 00.
 * - COLOR_CHANGE: 7F 08 00 00. STOP: same, with the thread repeated.
 * - END: 7F 7F 02 14 after the stitch data, followed by the color table.
 */
import type { StitchPattern } from '../model/types';
import { CMD } from '../model/types';
import type { ReadThread } from './util';
import { ByteWriter, RecordSink, defaultThread, finishRead, normalize, recExtents, rgbToHex } from './util';

export const XXX_MAX = 124;

export function writeXxx(p: StitchPattern): Uint8Array {
  const norm = normalize(p, { maxJump: XXX_MAX, maxStitch: XXX_MAX, fullJump: false, stopAsColorChange: true });
  const recs = norm.recs;
  const e = recExtents(recs);
  const last = recs[recs.length - 1];
  const w = new ByteWriter(512 + recs.length * 4);

  // Header (0x100 bytes including the end-of-stitches pointer).
  w.fill(0, 0x17);
  w.u32le(recs.length - 1); // END is not counted
  w.fill(0, 0x0c);
  w.u32le(norm.threads.length);
  w.u16le(0);
  w.u16le(e.maxX - e.minX);
  w.u16le(e.maxY - e.minY);
  w.u16le(last.x);
  w.u16le(-last.y);
  w.u16le(-e.minX);
  w.u16le(e.maxY);
  w.fill(0, 0x42);
  w.u16le(0).u16le(0);
  w.fill(0, 0x73);
  w.u16le(0x20);
  w.fill(0, 0x08);
  const endPtr = w.length;
  w.u32le(0);

  let px = 0, py = 0;
  for (const r of recs) {
    const dx = r.x - px;
    const dy = r.y - py;
    px = r.x;
    py = r.y;
    if (r.c === CMD.END) break;
    switch (r.c) {
      case CMD.COLOR_CHANGE:
      case CMD.STOP:
        w.u8(0x7f).u8(0x08).i8(dx).i8(-dy);
        break;
      case CMD.STITCH:
        if (dx > -124 && dx < 124 && dy > -124 && dy < 124) w.i8(dx).i8(-dy);
        else w.u8(0x7d).u16le(dx).u16le(-dy);
        break;
      case CMD.TRIM:
        w.u8(0x7f).u8(0x03).i8(dx).i8(-dy);
        break;
      case CMD.JUMP:
        w.u8(0x7f).u8(0x01).i8(dx).i8(-dy);
        break;
    }
  }
  w.setU32le(endPtr, w.length);
  w.u8(0x7f).u8(0x7f).u8(0x02).u8(0x14);

  // Color table.
  w.u8(0).u8(0);
  for (const t of norm.threads) w.u8(0).u8(t.rgb >> 16).u8(t.rgb >> 8).u8(t.rgb);
  for (let i = norm.threads.length; i < 21; i++) w.u32le(0);
  w.u32le(0xffffff00);
  w.u8(0).u8(1);
  return w.toBytes();
}

/**
 * Singer XXX reader. Ported from heatstitch's XXX parser (MIT License, Copyright (c) 2026 Daniel
 * Pfeffer), which follows pyembroidery's XxxReader (MIT). Two bytes per stitch; 0x7F starts a
 * four-byte command (01 jump, 03 cut plus an optional move, 08 or 0A..17 colour change, 7F or 18
 * end), 0x7D a long stitch and 0x7E a long jump with 16-bit deltas. The thread colours follow the
 * end record as 00 RR GG BB entries.
 */
export function readXxx(bytes: Uint8Array): StitchPattern {
  const START = 0x100;
  if (bytes.length < START) throw new Error('XXX: file too short');
  const s8 = (v: number) => (v > 127 ? v - 256 : v);
  const s16 = (lo: number, hi: number) => {
    const v = lo | (hi << 8);
    return v > 0x7fff ? v - 0x10000 : v;
  };
  const count = bytes[0x27] | (bytes[0x28] << 8);
  const sink = new RecordSink();
  let blocks = 1;
  let i = START;
  let ended = false;
  while (i + 1 < bytes.length) {
    const b1 = bytes[i];
    if (b1 === 0x7d || b1 === 0x7e) {
      if (i + 4 >= bytes.length) break;
      const dx = s16(bytes[i + 1], bytes[i + 2]);
      const dy = -s16(bytes[i + 3], bytes[i + 4]);
      i += 5;
      sink.add(b1 === 0x7d ? CMD.STITCH : CMD.JUMP, dx, dy);
      continue;
    }
    const b2 = bytes[i + 1];
    i += 2;
    if (b1 !== 0x7f) {
      sink.add(CMD.STITCH, s8(b1), -s8(b2));
      continue;
    }
    if (i + 1 >= bytes.length) break;
    const dx = s8(bytes[i]);
    const dy = -s8(bytes[i + 1]);
    i += 2;
    if (b2 === 0x01) sink.add(CMD.JUMP, dx, dy);
    else if (b2 === 0x03) {
      sink.add(CMD.TRIM);
      if (dx || dy) sink.add(CMD.JUMP, dx, dy);
    } else if (b2 === 0x08 || (b2 >= 0x0a && b2 <= 0x17)) {
      sink.add(CMD.COLOR_CHANGE);
      if (dx || dy) sink.add(CMD.JUMP, dx, dy);
      blocks++;
    } else if (b2 === 0x7f || b2 === 0x18) {
      ended = true;
      break;
    }
  }
  const palette: ReadThread[] = [];
  let at = i + 2;
  while (ended && palette.length < count && at + 3 < bytes.length) {
    const hex = rgbToHex((bytes[at + 1] << 16) | (bytes[at + 2] << 8) | bytes[at + 3]);
    palette.push({ hex, name: hex });
    at += 4;
  }
  const threads = Array.from({ length: blocks }, (_, k) => palette[k] ?? defaultThread(k));
  return finishRead(sink, threads, 'Untitled');
}
