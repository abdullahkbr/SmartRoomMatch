import { describe, expect, it } from 'vitest';

import { addProduct, asPlacement, hasSize, moveTo, nextPlacementId, previewMove, removePlacement, rotateBy, setPlacements, totalPrice, type CatalogueProduct } from '../editor';
import { footprint, overlaps } from '../geometry';
import { emptyState, piece } from './helpers';

const sofa: CatalogueProduct = { id: 7, name: 'Sofa', category: 'Living Room', subcategory: 'sofas', price: 500, width_cm: 200, depth_cm: 90, height_cm: 85, model_url: null, image_url: './a.png', dims_source: 'verified' };

describe('adding furniture', () => {
  it('converts centimetres to metres and gives each addition its own record', () => {
    const one = addProduct(emptyState(), sofa);
    expect(one.ok).toBe(true);
    if (!one.ok) return;
    const two = addProduct(one.state, sofa);
    expect(two.ok).toBe(true);
    if (!two.ok) return;
    const [a, b] = two.state.placements;
    expect(a.width_m).toBe(2);
    expect(a.depth_m).toBe(0.9);
    expect(a.product_id).toBe(7);
    expect(a.placement_id).not.toBe(b.placement_id);
    expect(two.state.placements).toHaveLength(2);
  });
  it('never places the second piece on the first, whatever way round it is turned', () => {
    const one = addProduct(emptyState(), sofa);
    if (!one.ok) throw new Error('first add failed');
    const two = addProduct(one.state, sofa);
    if (!two.ok) throw new Error('second add failed');
    const [a, b] = two.state.placements;
    expect(overlaps(footprint(a), footprint(b))).toBe(false);
    expect([a.x, a.z]).not.toEqual([b.x, b.z]);
  });
  it('refuses a product with no size, or one that does not fit', () => {
    expect(addProduct(emptyState(), { ...sofa, width_cm: null })).toMatchObject({ ok: false });
    expect(addProduct(emptyState(), { ...sofa, width_cm: 900, depth_cm: 900 })).toMatchObject({ ok: false });
    expect(hasSize({ width_cm: 1, depth_cm: 1, height_cm: 0 })).toBe(false);
  });
  it('does not change the state it was given', () => {
    const state = emptyState();
    addProduct(state, sofa);
    expect(state.placements).toEqual([]);
  });
  it('numbers placement ids past the ones in use', () => {
    expect(nextPlacementId([piece({ placement_id: 'f1' }), piece({ placement_id: 'f2' })])).toBe('f3');
    expect(nextPlacementId([piece({ placement_id: 'f2' })])).toBe('f1');
    expect(asPlacement(sofa, { x: 1, z: 1, rotation_deg: 0 }, 'Z1', 'f4')).toMatchObject({ placement_id: 'f4', zone_id: 'Z1', origin: 'added' });
  });
});

describe('moving', () => {
  it('moves to an allowed spot and refuses a blocked one with the reason', () => {
    const a = piece({ placement_id: 'f1', x: 1.5, z: 1 });
    const b = piece({ placement_id: 'f2', name: 'Chair', x: 4, z: 3, width_m: 1, depth_m: 1 });
    const state = emptyState({ placements: [a, b] });
    const ok = moveTo(state, 'f1', { x: 2, z: 1 });
    expect(ok.ok && ok.state.placements[0]).toMatchObject({ x: 2, z: 1 });
    const blocked = moveTo(state, 'f1', { x: 4, z: 3 });
    expect(blocked).toEqual({ ok: false, reason: 'It would overlap the Chair.' });
  });
  it('keeps a dragged piece inside the room', () => {
    const state = emptyState({ placements: [piece()] });
    const preview = previewMove(state, 'f1', { x: -10, z: 50 })!;
    expect(preview.at.x).toBe(1);
    expect(preview.at.z).toBe(3.5);
    expect(preview.check.ok).toBe(true);
  });
  it('reports a missing piece', () => {
    expect(moveTo(emptyState(), 'nope', { x: 1, z: 1 })).toMatchObject({ ok: false });
    expect(previewMove(emptyState(), 'nope', { x: 1, z: 1 })).toBeNull();
  });
});

describe('rotating', () => {
  it('turns a piece and wraps the angle', () => {
    const state = emptyState({ placements: [piece({ rotation_deg: 270 })] });
    const r = rotateBy(state, 'f1', 90);
    expect(r.ok && r.state.placements[0].rotation_deg).toBe(0);
    const left = rotateBy(emptyState({ placements: [piece()] }), 'f1', -90);
    expect(left.ok && left.state.placements[0].rotation_deg).toBe(270);
  });
  it('nudges a turned piece back inside a wall instead of refusing', () => {
    const state = emptyState({ placements: [piece({ x: 2, z: 0.5 })] }); // 2 x 1 against the back wall
    const r = rotateBy(state, 'f1', 90); // now 1 x 2: needs z >= 1
    expect(r.ok).toBe(true);
    expect(r.ok && r.state.placements[0].z).toBeGreaterThanOrEqual(1);
  });
  it('refuses a turn that would hit another piece, with the reason', () => {
    const a = piece({ placement_id: 'f1', x: 2, z: 2 });
    const b = piece({ placement_id: 'f2', name: 'Table', x: 2, z: 3.2, width_m: 1, depth_m: 1 });
    const r = rotateBy(emptyState({ placements: [a, b] }), 'f1', 90);
    expect(r.ok).toBe(false);
    expect(!r.ok && r.reason).toContain('No room to turn it here.');
  });
  it('treats a full turn as nothing to do', () => {
    const state = emptyState({ placements: [piece()] });
    expect(rotateBy(state, 'f1', 360)).toEqual({ ok: true, state });
  });
  it('turns by 15 degrees and checks the box around the piece', () => {
    const r = rotateBy(emptyState({ placements: [piece()] }), 'f1', 15);
    expect(r.ok && r.state.placements[0].rotation_deg).toBe(15);
  });
});

describe('removing and replacing', () => {
  it('removes only the chosen piece', () => {
    const state = emptyState({ placements: [piece({ placement_id: 'f1' }), piece({ placement_id: 'f2', x: 4 })] });
    const r = removePlacement(state, 'f1');
    expect(r.ok && r.state.placements.map((p) => p.placement_id)).toEqual(['f2']);
    expect(removePlacement(state, 'zzz')).toMatchObject({ ok: false });
  });
  it('replaces every piece with copies', () => {
    const list = [piece()];
    const next = setPlacements(emptyState(), list);
    expect(next.placements).toEqual(list);
    expect(next.placements[0]).not.toBe(list[0]);
  });
  it('adds up the price', () => {
    expect(totalPrice([piece({ price: 100 }), piece({ price: 250.5 })])).toBe(350.5);
  });
});
