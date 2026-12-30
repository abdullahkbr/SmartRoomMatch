import { GLView, type ExpoWebGLRenderingContext } from 'expo-gl';
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { AppState, StyleSheet, Text, View, type GestureResponderEvent, type LayoutChangeEvent } from 'react-native';

import { colors, spacing, typography } from '../theme';
import { defaultView, orbitBy, panBy, topView, zoomBy, type OrbitView } from './camera';
import { previewMove } from './editor';
import { createRoomScene, type ModelStatus, type PreviewState, type RoomScene } from './scene';
import type { BuiltRoom, EditorState } from './types';

export interface RoomCanvasHandle {
  resetView(): void;
  topView(): void;
}

interface Props {
  built: BuiltRoom;
  state: EditorState;
  selectedId: string | null;
  /** Pieces that no longer stand validly (shown with a red outline). */
  invalid: ReadonlySet<string>;
  showZones: boolean;
  /** False while another screen is in front: the scene stops drawing. */
  active: boolean;
  resolveBackend: (path: string) => string;
  resolveModel: (path: string) => string | null;
  onSelect: (id: string | null) => void;
  /** A drag ended on an allowed spot. */
  onCommitMove: (id: string, at: { x: number; z: number }) => void;
  /** A drag ended where the piece cannot stand (it snaps back): why. */
  onBlocked: (reason: string) => void;
  onWarning: (message: string) => void;
  onModelStatus: (placementId: string, status: ModelStatus) => void;
}

/** A touch must travel this far (points) before it counts as a drag or an orbit rather than a tap. */
const SLOP = 6;

type Gesture =
  | { kind: 'none' }
  | { kind: 'orbit'; x: number; y: number; moved: boolean }
  | { kind: 'piece'; id: string; x: number; y: number; started: boolean; offset: { x: number; z: number } }
  | { kind: 'pinch'; distance: number; mx: number; my: number };

/**
 * The live 3D room. One finger on empty space orbits the camera; one finger on a piece selects it and
 * drags it along the floor; two fingers pinch to zoom and slide to pan. A drag shows green where the
 * piece may stand and red where it may not, and a red drop snaps back. Everything is freed on unmount.
 */
export const RoomCanvas = forwardRef<RoomCanvasHandle, Props>(function RoomCanvas(props, ref) {
  const [failure, setFailure] = useState<string | null>(null);
  const sceneRef = useRef<RoomScene | null>(null);
  const viewRef = useRef<OrbitView | null>(null);
  const size = useRef({ w: 1, h: 1 });
  const gesture = useRef<Gesture>({ kind: 'none' });
  const origin = useRef({ x: 0, y: 0 });
  const preview = useRef<(PreviewState & { check: { ok: boolean; reason?: string } }) | null>(null);
  const latest = useRef(props);
  latest.current = props;

  const apply = (view: OrbitView) => {
    viewRef.current = view;
    sceneRef.current?.setView(view);
  };

  const sync = useCallback(() => {
    const p = latest.current;
    const pv = preview.current;
    sceneRef.current?.syncFurniture(p.state.placements, p.selectedId, p.invalid, pv ? { id: pv.id, x: pv.x, z: pv.z, rotation_deg: pv.rotation_deg, valid: pv.valid } : null);
  }, []);

  useImperativeHandle(ref, () => ({
    resetView: () => apply(defaultView(latest.current.built.dimensions, size.current.w / size.current.h)),
    topView: () => apply(topView(latest.current.built.dimensions, size.current.w / size.current.h)),
  }));

  // Keep the scene in step with the editor.
  useEffect(sync, [props.state.placements, props.selectedId, props.invalid, sync]);
  useEffect(() => sceneRef.current?.setZones(props.state.zones), [props.state.zones]);
  useEffect(() => sceneRef.current?.setZonesVisible(props.showZones), [props.showZones]);

  // Draw only while this screen is in front and the app is open.
  const appActive = useRef(AppState.currentState === 'active');
  const updatePause = useCallback(() => {
    if (latest.current.active && appActive.current) sceneRef.current?.resume();
    else sceneRef.current?.pause();
  }, []);
  useEffect(updatePause, [props.active, updatePause]);
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => {
      appActive.current = s === 'active';
      updatePause();
    });
    return () => sub.remove();
  }, [updatePause]);

  // Free the scene when the screen goes away.
  useEffect(
    () => () => {
      sceneRef.current?.dispose();
      sceneRef.current = null;
    },
    [],
  );

  const onContextCreate = useCallback((gl: ExpoWebGLRenderingContext) => {
    try {
      const p = latest.current;
      const scene = createRoomScene({
        gl,
        room: p.built,
        resolveBackend: p.resolveBackend,
        resolveModel: p.resolveModel,
        onWarning: (m) => latest.current.onWarning(m),
        onModelStatus: (id, s) => latest.current.onModelStatus(id, s),
      });
      sceneRef.current = scene;
      const aspect = gl.drawingBufferWidth / gl.drawingBufferHeight;
      scene.setAspect(aspect);
      apply(defaultView(p.built.dimensions, aspect));
      sync();
      scene.setZonesVisible(p.showZones);
      updatePause();
    } catch {
      setFailure('The 3D view could not start on this phone.');
    }
  }, [sync, updatePause]);

  // ── Touch ──────────────────────────────────────────────────────────────

  const touchesOf = (e: GestureResponderEvent) => e.nativeEvent.touches.map((t) => ({ x: t.pageX, y: t.pageY, lx: t.locationX, ly: t.locationY }));
  const local = (t: { x: number; y: number }) => ({ x: t.x - origin.current.x, y: t.y - origin.current.y });

  const finishPiece = (g: Extract<Gesture, { kind: 'piece' }>, cancelled: boolean) => {
    const pv = preview.current;
    preview.current = null;
    if (g.started && pv && !cancelled) {
      if (pv.check.ok) latest.current.onCommitMove(g.id, { x: pv.x, z: pv.z });
      else latest.current.onBlocked(pv.check.reason || 'It does not fit there.');
    }
    sync(); // a refused or cancelled drop snaps back
  };

  const onTouchStart = (e: GestureResponderEvent) => {
    const scene = sceneRef.current;
    const touches = touchesOf(e);
    if (!scene || touches.length === 0) return;
    const g = gesture.current;
    if (touches.length >= 2) {
      if (g.kind === 'piece') finishPiece(g, true);
      const [a, b] = touches;
      gesture.current = { kind: 'pinch', distance: Math.hypot(a.x - b.x, a.y - b.y), mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2 };
      return;
    }
    const t = touches[0];
    origin.current = { x: t.x - t.lx, y: t.y - t.ly };
    const p = local(t);
    const { w, h } = size.current;
    const id = scene.pick(p.x, p.y, w, h);
    if (id) {
      const piece = latest.current.state.placements.find((q) => q.placement_id === id);
      const floor = scene.floorPoint(p.x, p.y, w, h);
      latest.current.onSelect(id);
      gesture.current = piece && floor ? { kind: 'piece', id, x: t.x, y: t.y, started: false, offset: { x: floor.x - piece.x, z: floor.z - piece.z } } : { kind: 'none' };
    } else {
      gesture.current = { kind: 'orbit', x: t.x, y: t.y, moved: false };
    }
  };

  const onTouchMove = (e: GestureResponderEvent) => {
    const scene = sceneRef.current;
    const view = viewRef.current;
    const touches = touchesOf(e);
    const g = gesture.current;
    if (!scene || !view || touches.length === 0) return;
    const { w, h } = size.current;
    const room = latest.current.built.dimensions;

    if (g.kind === 'pinch' && touches.length >= 2) {
      const [a, b] = touches;
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      let next = view;
      if (g.distance > 0 && distance > 0) next = zoomBy(next, distance / g.distance, room);
      next = panBy(next, mx - g.mx, my - g.my, h, room);
      gesture.current = { kind: 'pinch', distance, mx, my };
      apply(next);
      return;
    }
    const t = touches[0];
    if (g.kind === 'orbit') {
      const dx = t.x - g.x, dy = t.y - g.y;
      const moved = g.moved || Math.hypot(dx, dy) > SLOP;
      gesture.current = { ...g, x: t.x, y: t.y, moved };
      if (moved) apply(orbitBy(view, dx, dy));
    } else if (g.kind === 'piece') {
      const started = g.started || Math.hypot(t.x - g.x, t.y - g.y) > SLOP;
      gesture.current = { ...g, started };
      if (!started) return;
      const p = local(t);
      const floor = scene.floorPoint(p.x, p.y, w, h);
      if (!floor) return;
      const result = previewMove(latest.current.state, g.id, { x: floor.x - g.offset.x, z: floor.z - g.offset.z });
      if (!result) return;
      const piece = latest.current.state.placements.find((q) => q.placement_id === g.id)!;
      preview.current = { id: g.id, x: result.at.x, z: result.at.z, rotation_deg: piece.rotation_deg, valid: result.check.ok, check: result.check };
      sync();
    }
  };

  const onTouchEnd = (e: GestureResponderEvent) => {
    const remaining = e.nativeEvent.touches.length;
    const g = gesture.current;
    if (remaining >= 2) return;
    if (remaining === 1 && g.kind === 'pinch') {
      gesture.current = { kind: 'none' }; // the other finger is lifted: nothing more until all are
      return;
    }
    if (remaining > 0) return;
    gesture.current = { kind: 'none' };
    if (g.kind === 'piece') finishPiece(g, false);
    else if (g.kind === 'orbit' && !g.moved) latest.current.onSelect(null); // a tap on empty space
  };

  const onTouchCancel = () => {
    const g = gesture.current;
    gesture.current = { kind: 'none' };
    if (g.kind === 'piece') finishPiece(g, true);
  };

  const onLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    size.current = { w: Math.max(1, width), h: Math.max(1, height) };
  };

  if (failure) {
    return (
      <View style={styles.failure}>
        <Text style={styles.failureText}>{failure}</Text>
      </View>
    );
  }

  return (
    <View style={styles.root} onLayout={onLayout} onTouchStart={onTouchStart} onTouchMove={onTouchMove} onTouchEnd={onTouchEnd} onTouchCancel={onTouchCancel}>
      <GLView style={styles.gl} onContextCreate={onContextCreate} accessibilityLabel="3D view of your room. Drag to look around, pinch to zoom." />
    </View>
  );
});

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.backgroundAlt },
  gl: { flex: 1 },
  failure: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: spacing.xl, backgroundColor: colors.backgroundAlt },
  failureText: { ...typography.body, color: colors.danger, textAlign: 'center' },
});
