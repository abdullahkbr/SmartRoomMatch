import { useIsFocused } from '@react-navigation/native';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Image, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { api } from '../api';
import { useCart } from '../cart';
import { cartMessage } from '../cart/messages';
import { useColors } from '../colors';
import { Banner, Button, CategoryChips, ColorChips, FavoriteButton, StateMessage, TextField } from '../components';
import { scanSession } from '../scanner';
import { cleanDesignName, createDesign, defaultDesignName, getDesign, updateDesign } from '../designs';
import { isApiError } from '../api/errors';
import { catalogue, formatPrice, productImage, useCategories, useProductList } from '../products';
import {
  addProduct, autoLayout, buildRoom, convertInput, hasSize, layoutMatches, layoutPayload, loadLayout, moveTo, parseRoomSize, placementConflicts, removePlacement,
  restorePlacements, rotateBy, RoomCanvas, saveLayout, setPlacements, suggestCorners, totalPrice,
  type BuiltRoom, type SavedLayout, type CatalogueProduct, type CornerSuggestion, type EditorState, type ModelStatus, type RoomCanvasHandle, type SizeField, type Unit,
} from '../room';
import { colors, MIN_TOUCH, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

type Tab = 'add' | 'selected' | 'room';
type Notice = { text: string; tone: 'error' | 'info' };
const HISTORY_LIMIT = 30;
/** The most furniture pieces a saved layout may hold (the backend refuses more). */
const MAX_PIECES = 200;
const MODEL_NOTE: Record<ModelStatus, string> = {
  loading: 'Loading the 3D model…',
  model: '3D model',
  box: 'Size box (no 3D model available)',
  too_large: 'Size box (the 3D model is too large for the phone)',
};

/**
 * The 3D room: the scan becomes a room at its real size, furniture can be added, moved, turned and
 * removed with the website's placement rules, the server can arrange the empty spaces, and the layout
 * can be saved for this scan. The room's size and back-wall corners come from the backend; the corners
 * are the backend's suggestion (they cannot be dragged on the phone yet).
 */
export function RoomViewerScreen({ navigation, route }: RootStackScreenProps<'RoomViewer'>) {
  const designIdParam = route.params?.designId ?? null;
  const uploadIdParam = route.params?.uploadId ?? '';
  // The scan this room is made from. For a saved design it is the design's own scan, known once the design is read.
  const [uploadId, setUploadId] = useState(uploadIdParam);
  const focused = useIsFocused();
  const { height: windowHeight } = useWindowDimensions();

  // What was chosen on the scanner for this scan (colour, room size), so the room starts from the same choices.
  const [scanChoices] = useState(() => {
    const s = scanSession.getState();
    return s.result && s.result.uploadId === uploadIdParam ? s.choices : null;
  });
  const [unit, setUnit] = useState<Unit>(scanChoices?.roomSize?.unit ?? 'm');
  const [sizeText, setSizeText] = useState<Record<SizeField, string>>(scanChoices?.roomSize ? { width: scanChoices.roomSize.width, length: scanChoices.roomSize.length, height: scanChoices.roomSize.height } : { width: '', length: '', height: '' });
  const [sizeError, setSizeError] = useState<{ field: SizeField; text: string } | null>(null);
  const [step, setStep] = useState<'setup' | 'working' | 'review' | 'editor'>(designIdParam ? 'working' : 'setup');
  const [workingText, setWorkingText] = useState(designIdParam ? 'Opening your design…' : '');
  // Account design being edited (null: a scan that has not been saved to the account), and why a design could not be opened.
  const [designId, setDesignId] = useState<number | null>(null);
  const [designName, setDesignName] = useState('');
  // The furniture colour preference: from the scanner, or the saved layout or design. Saved with the layout.
  const [color, setColor] = useState<string | null>(scanChoices?.color ?? null);
  const [designProblem, setDesignProblem] = useState<string | null>(null);
  const [nameText, setNameText] = useState('');
  const [nameError, setNameError] = useState<string | null>(null);
  const [accountDirty, setAccountDirty] = useState(false);
  const [savingAccount, setSavingAccount] = useState(false);
  const savingAccountRef = useRef(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [pending, setPending] = useState<{ suggestion: CornerSuggestion; size: Extract<ReturnType<typeof parseRoomSize>, { ok: true }> } | null>(null);

  const [built, setBuilt] = useState<BuiltRoom | null>(null);
  const [state, setState] = useState<EditorState | null>(null);
  const history = useRef<EditorState[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('add');
  const [notice, setNotice] = useState<Notice | null>(null);
  const [showZones, setShowZones] = useState(true);
  const [modelStatus, setModelStatus] = useState<Record<string, ModelStatus>>({});
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [arranging, setArranging] = useState(false);
  const [category, setCategory] = useState<string | null>(scanChoices?.category ?? null);
  const [zoneReasons, setZoneReasons] = useState<Record<string, string>>({});
  const canvas = useRef<RoomCanvasHandle>(null);
  const cart = useCart();
  const categories = useCategories();
  const colorOptions = useColors(category);
  const list = useProductList({ category });

  const say = useCallback((text: string, tone: Notice['tone'] = 'info') => setNotice({ text, tone }), []);

  // ── Setting up and building the room ───────────────────────────────────

  const toggleUnit = (next: Unit) => {
    if (next === unit) return;
    setSizeText((t) => ({ width: convertInput(t.width, unit, next), length: convertInput(t.length, unit, next), height: convertInput(t.height, unit, next) }));
    setUnit(next);
  };

  /** Show a built room in the editor, with the pieces and zones to start from. */
  const openEditor = (room: BuiltRoom, start: { placements: EditorState['placements']; zones?: EditorState['zones'] }, design: { id: number; name: string } | null, startColor: string | null) => {
    history.current = [];
    setBuilt(room);
    setState({ room: room.dimensions, openings: room.openings, obstacles: room.objects, zones: start.zones?.length ? start.zones : room.zones, placements: start.placements });
    setSelectedId(null);
    setDirty(false);
    setAccountDirty(false);
    setDesignId(design?.id ?? null);
    setDesignName(design?.name ?? '');
    setColor(startColor);
    setNameText(design?.name ?? defaultDesignName());
    setNameError(null);
    setStep('editor');
  };

  /** A saved design: its own scan, room size, corners, zones, furniture and colour, read from the account. */
  const openDesign = async (id: number) => {
    setStep('working');
    setWorkingText('Opening your design…');
    setDesignProblem(null);
    let design: Awaited<ReturnType<typeof getDesign>>;
    try {
      design = await getDesign(api, id);
    } catch (e) {
      setDesignProblem(isApiError(e) && e.status === 404 ? 'This design is no longer in your account.' : describe(e));
      return setStep('setup');
    }
    if (uploadIdParam && design.uploadId !== uploadIdParam) {
      setDesignProblem('This design belongs to a different scan.');
      return setStep('setup');
    }
    setUploadId(design.uploadId);
    const layout: SavedLayout = design.layout;
    try {
      setWorkingText('Rebuilding your room…');
      // The corners the design was made with are used as they are; only an older design without them asks the server again.
      let corners = layout.corners;
      let vanishingPoint: number[] | undefined;
      let cornerSource = 'user';
      if (!corners) {
        const s = await suggestCorners(api, design.uploadId, { unit: 'm', width: layout.room.width, length: layout.room.length, height: layout.room.height });
        corners = s.corners;
        vanishingPoint = s.vanishingPoint;
        cornerSource = s.cornerSource;
      }
      const room = await buildRoom(api, { uploadId: design.uploadId, unit: 'm', width: layout.room.width, length: layout.room.length, height: layout.room.height, corners, vanishingPoint, cornerSource });
      openEditor(room, { placements: restorePlacements(layout), zones: layout.zones }, { id: design.id, name: design.name }, layout.color);
      say(`Opened your design “${design.name}”.`);
    } catch (e) {
      const gone = isApiError(e) && (e.status === 404 || e.status === 410);
      setDesignProblem(gone ? 'The scan this design was made from is no longer on the RoomFit server, so the room cannot be rebuilt. The design is still in your account.' : `The design could not be opened: ${describe(e)}`);
      setStep('setup');
    }
  };

  useEffect(() => {
    if (designIdParam !== null) void openDesign(designIdParam);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [designIdParam]);

  const finishBuild = async (suggestion: CornerSuggestion, size: Extract<ReturnType<typeof parseRoomSize>, { ok: true }>) => {
    setStep('working');
    setWorkingText('Building your 3D room. This can take a minute…');
    setProblem(null);
    try {
      const room = await buildRoom(api, {
        uploadId,
        unit: size.unit,
        width: size.input.width,
        length: size.input.length,
        height: size.input.height,
        corners: suggestion.corners,
        vanishingPoint: suggestion.vanishingPoint,
        cornerSource: suggestion.cornerSource,
      });
      const initial: EditorState = { room: room.dimensions, openings: room.openings, obstacles: room.objects, zones: room.zones, placements: [] };
      // The layout saved for this scan comes back as it was left, if it was made for this same room.
      const saved = await loadLayout(api, uploadId);
      let restored = false;
      if (saved.layout && layoutMatches(saved.layout, room.dimensions, room.corners)) {
        initial.zones = saved.layout.zones.length ? saved.layout.zones : initial.zones;
        initial.placements = restorePlacements(saved.layout);
        restored = initial.placements.length > 0;
      }
      // A colour chosen on the scanner wins; otherwise the one saved with the layout comes back.
      openEditor(room, { placements: initial.placements, zones: initial.zones }, null, scanChoices?.color ?? saved.layout?.color ?? null);
      if (restored) say('Opened the layout you saved for this room.');
      else if (saved.failed) say('Your saved layout could not be read, so the room starts empty.', 'error');
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'The room could not be built.');
      setStep('setup');
    }
  };

  const startBuild = async () => {
    if (!uploadId) return;
    const parsed = parseRoomSize(sizeText, unit);
    if (!parsed.ok) return setSizeError({ field: parsed.field, text: parsed.error });
    setSizeError(null);
    setProblem(null);
    setStep('working');
    setWorkingText('Reading your scan…');
    try {
      const suggestion = await suggestCorners(api, uploadId, { unit: parsed.unit, width: parsed.input.width, length: parsed.input.length, height: parsed.input.height });
      if (suggestion.needsReview) {
        setPending({ suggestion, size: parsed });
        setStep('review');
        return;
      }
      await finishBuild(suggestion, parsed);
    } catch (e) {
      setProblem(describe(e));
      setStep('setup');
    }
  };

  // ── Editing ────────────────────────────────────────────────────────────

  const commit = useCallback((next: EditorState) => {
    setState((prev) => {
      if (prev) {
        history.current.push(prev);
        if (history.current.length > HISTORY_LIMIT) history.current.shift();
      }
      return next;
    });
    setDirty(true);
    setAccountDirty(true);
  }, []);

  const undo = () => {
    const last = history.current.pop();
    if (!last) return;
    setState(last);
    setDirty(true);
    setAccountDirty(true);
    if (selectedId && !last.placements.some((p) => p.placement_id === selectedId)) setSelectedId(null);
    say('Undone.');
  };

  const selected = useMemo(() => state?.placements.find((p) => p.placement_id === selectedId) ?? null, [state, selectedId]);
  const invalid = useMemo(() => new Set(state ? placementConflicts(state).map((c) => c.placement_id) : []), [state]);

  const onSelect = useCallback((id: string | null) => {
    setSelectedId(id);
    if (id) setTab('selected');
  }, []);

  const onCommitMove = useCallback(
    (id: string, at: { x: number; z: number }) => {
      if (!state) return;
      const result = moveTo(state, id, at);
      if (result.ok) commit(result.state);
      else say(result.reason, 'error');
    },
    [state, commit, say],
  );

  const addToRoom = (product: CatalogueProduct) => {
    if (!state) return;
    if (state.placements.length >= MAX_PIECES) return say(`A room can hold at most ${MAX_PIECES} pieces.`, 'error');
    const result = addProduct(state, product, null);
    if (!result.ok) return say(result.reason, 'error');
    commit(result.state);
    setSelectedId(result.placementId ?? null);
    setTab('selected');
    say(`${product.name} added. Drag it to move it.`);
  };

  const rotate = (delta: number) => {
    if (!state || !selected) return;
    const result = rotateBy(state, selected.placement_id, delta);
    if (result.ok) commit(result.state);
    else say(result.reason, 'error');
  };

  const remove = () => {
    if (!state || !selected) return;
    const result = removePlacement(state, selected.placement_id);
    if (result.ok) {
      commit(result.state);
      setSelectedId(null);
      setTab('add');
    }
  };

  const runAutoLayout = async () => {
    if (!state || arranging) return;
    if (!state.zones.length) return say('There are no empty spaces in this room to arrange furniture in.', 'error');
    setArranging(true);
    setNotice(null);
    try {
      const result = await autoLayout(api, uploadId, state, category, color);
      setZoneReasons(result.zoneReasons);
      if (!result.placements.length) {
        say(category ? `Nothing in ${category} fits these spaces. Try another room type.` : 'Nothing in the catalogue fits these spaces.', 'info');
        return;
      }
      commit(setPlacements(state, result.placements));
      setSelectedId(null);
      const unfilled = result.unfilledZones.length ? ` Nothing suitable fits ${result.unfilledZones.join(', ')}.` : '';
      say(`The server suggested ${result.placements.length} piece${result.placements.length === 1 ? '' : 's'}. You can still move, turn or remove them.${unfilled}`);
    } catch (e) {
      say(describe(e), 'error');
    } finally {
      setArranging(false);
    }
  };

  const confirmAutoLayout = () => {
    if (state && state.placements.length) {
      Alert.alert('Arrange automatically?', 'This replaces the furniture now in the room with the server\'s suggestion. You can undo it.', [
        { text: 'Cancel', style: 'cancel' },
        { text: 'Arrange', onPress: () => void runAutoLayout() },
      ]);
    } else void runAutoLayout();
  };

  const save = async () => {
    if (!state || !built || saving) return;
    setSaving(true);
    try {
      await saveLayout(api, uploadId, layoutPayload(state, built, color));
      setDirty(false);
      say('Layout saved for this scan on the RoomFit server. It is not in your account: use “Save to my account” for that.');
    } catch (e) {
      say(`Could not save: ${describe(e)}`, 'error');
    } finally {
      setSaving(false);
    }
  };

  /** Save to the account: update the design being edited, or create a new one. Never both at once, never a false success. */
  const saveToAccount = async (mode: 'update' | 'new') => {
    if (!state || !built || savingAccountRef.current) return;
    let name = '';
    if (mode === 'new') {
      const cleaned = cleanDesignName(nameText);
      if (!cleaned.ok) return setNameError(cleaned.error);
      name = cleaned.name;
    }
    setNameError(null);
    savingAccountRef.current = true;
    setSavingAccount(true);
    const layout = layoutPayload(state, built, color);
    try {
      if (mode === 'update' && designId !== null) {
        await updateDesign(api, designId, { layout });
        setAccountDirty(false);
        say(`Design “${designName}” updated in your account.`);
      } else {
        const created = await createDesign(api, { name, uploadId, layout });
        setDesignId(created.id);
        setDesignName(created.name);
        setNameText(created.name);
        setAccountDirty(false);
        say(`Saved “${created.name}” to your account.`);
      }
    } catch (e) {
      if (mode === 'update' && isApiError(e) && e.status === 404) {
        setDesignId(null); // deleted elsewhere: the next save makes a new one
        say('This design is no longer in your account. Save it again as a new design.', 'error');
      } else {
        say(`Could not save to your account: ${describe(e)}`, 'error');
      }
    } finally {
      savingAccountRef.current = false;
      setSavingAccount(false);
    }
  };

  const addSelectedToCart = () => {
    if (!selected) return;
    const product = catalogue.peek(selected.product_id);
    if (!product) return say('Open the product page to add it to your cart.', 'info');
    const m = cartMessage(cart.add(product, 1));
    say(`${selected.name}: ${m.text}`, m.tone);
  };

  // ── Screens ────────────────────────────────────────────────────────────

  if (!uploadId && designIdParam === null) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <StateMessage icon="scan-outline" title="No scan is open" message="Scan a room first, then open it in 3D." action={{ title: 'Go to the scanner', onPress: () => navigation.navigate('Tabs', { screen: 'Scanner' }) }} />
      </SafeAreaView>
    );
  }

  if (designIdParam !== null && step === 'setup') {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <StateMessage icon="alert-circle-outline" title="This design could not be opened" message={designProblem ?? undefined} action={{ title: 'Back to saved designs', onPress: () => navigation.goBack() }} />
        <View style={styles.pad}>
          <Button title="Try again" variant="ghost" onPress={() => void openDesign(designIdParam)} />
        </View>
      </SafeAreaView>
    );
  }

  if (step === 'working') {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <View style={styles.center} accessibilityLiveRegion="polite">
          <ActivityIndicator size="large" color={colors.accent} />
          <Text style={styles.body}>{workingText}</Text>
        </View>
      </SafeAreaView>
    );
  }

  if (step === 'review' && pending) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <ScrollView contentContainerStyle={styles.content}>
          <Text style={styles.title}>Check the room outline</Text>
          <Banner tone="info" message="The server is not sure it found the back wall correctly. The 3D room may look off." />
          {pending.suggestion.reviewReasons.map((r) => (
            <Text key={r} style={styles.muted}>
              • {r}
            </Text>
          ))}
          <Text style={styles.muted}>You cannot move the corners on the phone yet. You can build the room from the server's outline, or scan again with the back wall fully in view.</Text>
          <Button title="Build the room anyway" onPress={() => void finishBuild(pending.suggestion, pending.size)} />
          <Button title="Change the room size" variant="outline" onPress={() => setStep('setup')} />
          <Button title="Scan again" variant="ghost" onPress={() => navigation.navigate('Tabs', { screen: 'Scanner' })} />
        </ScrollView>
      </SafeAreaView>
    );
  }

  if (step === 'setup' || !built || !state) {
    if (!uploadId) return null;
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          <Text style={styles.title} accessibilityRole="header">
            Your room's size
          </Text>
          <Text style={styles.muted}>The 3D room is built at real size from your scan, so the server needs the room's width, length and ceiling height. You do not need to upload the photo again.</Text>
          <View style={styles.unitRow}>
            {(['m', 'ft'] as const).map((u) => (
              <Pressable key={u} onPress={() => toggleUnit(u)} accessibilityRole="button" accessibilityState={{ selected: unit === u }} style={[styles.unit, unit === u && styles.unitOn]}>
                <Text style={[styles.unitText, unit === u && styles.unitTextOn]}>{u === 'm' ? 'Metres' : 'Feet'}</Text>
              </Pressable>
            ))}
          </View>
          {(['width', 'length', 'height'] as const).map((f) => (
            <TextField
              key={f}
              label={`${f === 'height' ? 'Ceiling height' : f === 'width' ? 'Width (left to right)' : 'Length (front to back)'} (${unit})`}
              value={sizeText[f]}
              onChangeText={(t) => setSizeText((s) => ({ ...s, [f]: t.replace(/[^0-9.]/g, '') }))}
              keyboardType="decimal-pad"
              maxLength={6}
              error={sizeError?.field === f ? sizeError.text : null}
              placeholder={unit === 'm' ? (f === 'height' ? '2.8' : f === 'width' ? '3.7' : '4.3') : f === 'height' ? '9' : f === 'width' ? '12' : '14'}
            />
          ))}
          {problem ? <Banner message={problem} /> : null}
          <Button title="Build my 3D room" onPress={() => void startBuild()} />
        </ScrollView>
      </SafeAreaView>
    );
  }

  const panelHeight = Math.round(windowHeight * 0.4);
  const products = list.products.filter((p) => hasSize(p) && (!color || p.color === color));
  const conflicts = invalid.size;

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <View style={styles.canvasWrap}>
        <RoomCanvas
          ref={canvas}
          built={built}
          state={state}
          selectedId={selectedId}
          invalid={invalid}
          showZones={showZones}
          active={focused}
          resolveBackend={(p) => api.url(p)}
          resolveModel={(p) => productImage(p)}
          onSelect={onSelect}
          onCommitMove={onCommitMove}
          onBlocked={(r) => say(r, 'error')}
          onWarning={(m) => say(m, 'info')}
          onModelStatus={(id, s) => setModelStatus((prev) => (prev[id] === s ? prev : { ...prev, [id]: s }))}
        />
        <View style={styles.tools} pointerEvents="box-none">
          <Tool label="Reset" onPress={() => canvas.current?.resetView()} />
          <Tool label="Top view" onPress={() => canvas.current?.topView()} />
          <Tool label={showZones ? 'Hide spaces' : 'Show spaces'} onPress={() => setShowZones((v) => !v)} />
          <Tool label="Undo" onPress={undo} />
        </View>
      </View>

      <View style={[styles.panel, { height: panelHeight }]}>
        <View style={styles.tabs}>
          {(['add', 'selected', 'room'] as const).map((t) => (
            <Pressable key={t} onPress={() => setTab(t)} accessibilityRole="tab" accessibilityState={{ selected: tab === t }} style={[styles.tab, tab === t && styles.tabOn]}>
              <Text style={[styles.tabText, tab === t && styles.tabTextOn]}>{t === 'add' ? 'Add furniture' : t === 'selected' ? (selected ? 'Selected' : 'Selected (none)') : 'Room'}</Text>
            </Pressable>
          ))}
        </View>
        {notice ? <Banner tone={notice.tone} message={notice.text} /> : null}

        {tab === 'add' ? (
          <ScrollView contentContainerStyle={styles.panelContent}>
            <CategoryChips categories={categories} selected={category} onSelect={setCategory} />
            {color ? <Text style={styles.muted}>Showing {color.toLowerCase()} furniture. Choose “Any colour” under Room to see other colours.</Text> : null}
            {list.status === 'loading' ? <ActivityIndicator color={colors.accent} /> : null}
            {list.status === 'error' ? <StateMessage icon="cloud-offline-outline" title="Could not load furniture" message={list.error ?? undefined} action={{ title: 'Try again', onPress: list.retry }} /> : null}
            {list.status === 'ready' && products.length === 0 ? <Text style={styles.muted}>{color ? `No ${color.toLowerCase()} furniture with a recorded size here. Try another room type or any colour.` : 'No furniture with a recorded size here. Try another room type.'}</Text> : null}
            {products.slice(0, 40).map((p) => (
              <View key={p.id} style={styles.item}>
                <Image source={{ uri: productImage(p.image_url) ?? undefined }} style={styles.thumb} accessibilityLabel={p.name} />
                <View style={styles.itemText}>
                  <Text style={styles.itemName} numberOfLines={2}>
                    {p.name}
                  </Text>
                  <Text style={styles.price}>{formatPrice(list.offers.get(p.id)?.sale_price ?? p.price)}</Text>
                  <Text style={styles.muted}>
                    {Math.round(p.width_cm ?? 0)} × {Math.round(p.depth_cm ?? 0)} × {Math.round(p.height_cm ?? 0)} cm
                  </Text>
                </View>
                <Button title="Add" onPress={() => addToRoom(p)} style={styles.addBtn} accessibilityLabel={`Add ${p.name} to the room`} />
              </View>
            ))}
            {products.length > 40 ? <Text style={styles.muted}>Showing the first 40. Pick a room type to narrow the list.</Text> : null}
          </ScrollView>
        ) : null}

        {tab === 'selected' ? (
          <ScrollView contentContainerStyle={styles.panelContent}>
            {!selected ? (
              <Text style={styles.muted}>Tap a piece in the room to select it. Drag it to move it. Green means it fits there, red means it does not and it snaps back.</Text>
            ) : (
              <>
                <Text style={styles.itemName}>{selected.name}</Text>
                <Text style={styles.price}>{formatPrice(selected.price)}</Text>
                <Text style={styles.muted}>
                  {Math.round(selected.width_m * 100)} × {Math.round(selected.depth_m * 100)} × {Math.round(selected.height_m * 100)} cm{selected.dims_source === 'estimated' ? ' (estimated size)' : ''} · turned {selected.rotation_deg}°
                  {selected.zone_id ? ` · in space ${selected.zone_id}` : ''}
                </Text>
                <Text style={styles.muted}>{MODEL_NOTE[modelStatus[selected.placement_id] ?? (selected.model_url ? 'loading' : 'box')]}</Text>
                {invalid.has(selected.placement_id) ? <Banner message="This piece no longer fits where it stands. Move, turn or remove it." /> : null}
                <View style={styles.row}>
                  <Button title="↺ 90°" variant="outline" onPress={() => rotate(-90)} style={styles.grow} accessibilityLabel="Turn left 90 degrees" />
                  <Button title="↻ 90°" variant="outline" onPress={() => rotate(90)} style={styles.grow} accessibilityLabel="Turn right 90 degrees" />
                </View>
                <View style={styles.row}>
                  <Button title="−15°" variant="outline" onPress={() => rotate(-15)} style={styles.grow} accessibilityLabel="Turn left 15 degrees" />
                  <Button title="+15°" variant="outline" onPress={() => rotate(15)} style={styles.grow} accessibilityLabel="Turn right 15 degrees" />
                </View>
                <View style={styles.row}>
                  <Button title="Add to cart" onPress={addSelectedToCart} style={styles.grow} />
                  <FavoriteButton productId={selected.product_id} productName={selected.name} size={MIN_TOUCH} onError={(m) => say(m, 'error')} />
                </View>
                <Button title="Product details" variant="outline" onPress={() => navigation.navigate('ProductDetail', { productId: selected.product_id })} />
                <Button title="Remove from room" variant="ghost" onPress={remove} />
              </>
            )}
          </ScrollView>
        ) : null}

        {tab === 'room' ? (
          <ScrollView contentContainerStyle={styles.panelContent}>
            <Text style={styles.itemName}>
              {built.dimensions.width.toFixed(1)} × {built.dimensions.length.toFixed(1)} m, {built.dimensions.height.toFixed(1)} m high
            </Text>
            <Text style={styles.muted}>
              {state.placements.length} piece{state.placements.length === 1 ? '' : 's'} · {formatPrice(totalPrice(state.placements))} · {state.zones.length} empty space{state.zones.length === 1 ? '' : 's'}
              {conflicts ? ` · ${conflicts} need attention` : ''}
            </Text>
            {built.warnings.map((w) => (
              <Text key={w} style={styles.muted}>
                • {w}
              </Text>
            ))}
            <Text style={styles.label}>Colour preference</Text>
            <ColorChips options={colorOptions} selected={color} onSelect={(c) => { setColor(c); setDirty(true); setAccountDirty(true); }} />
            <Text style={styles.muted}>{color ? `Furniture is filtered to ${color.toLowerCase()}, and the automatic arrangement uses it. It is saved with your layout.` : 'Any colour. Pick one to filter furniture and guide the automatic arrangement.'}</Text>
            <Text style={styles.label}>Arrange automatically</Text>
            <CategoryChips categories={categories} selected={category} onSelect={setCategory} />
            <Button title="Arrange the empty spaces" onPress={confirmAutoLayout} loading={arranging} />
            {Object.entries(zoneReasons).map(([zone, why]) => (
              <Text key={zone} style={styles.muted}>
                {zone}: {why}
              </Text>
            ))}
            <Text style={styles.label}>Save to my account</Text>
            {designId !== null ? (
              <>
                <Text style={styles.muted}>
                  Editing “{designName}”.{accountDirty ? ' You have unsaved changes.' : ''}
                </Text>
                <Button title="Update this design" onPress={() => void saveToAccount('update')} loading={savingAccount} disabled={savingAccount} />
              </>
            ) : null}
            <TextField label="Design name" value={nameText} onChangeText={(t) => { setNameText(t); setNameError(null); }} maxLength={100} error={nameError} />
            <Button title={designId !== null ? 'Save as a new design' : 'Save to my account'} variant={designId !== null ? 'outline' : 'primary'} onPress={() => void saveToAccount('new')} loading={savingAccount} disabled={savingAccount} />
            <Text style={styles.label}>Save for this scan only</Text>
            <Button title={dirty ? 'Save layout for this scan' : 'Save layout for this scan (nothing new)'} variant="outline" onPress={() => void save()} loading={saving} />
            <Text style={styles.muted}>A scan layout is kept on the RoomFit server for this scan, whoever opens it. A design in your account is yours, can be renamed and deleted, and appears under Account, Saved designs.</Text>
          </ScrollView>
        ) : null}
      </View>
    </SafeAreaView>
  );
}

function Tool({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={({ pressed }) => [styles.tool, pressed && { opacity: 0.8 }]}>
      <Text style={styles.toolText}>{label}</Text>
    </Pressable>
  );
}

function describe(e: unknown): string {
  return e instanceof Error && e.message ? e.message : 'Something went wrong. Please try again.';
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  pad: { padding: spacing.lg },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: spacing.lg, padding: spacing.xl },
  content: { padding: spacing.lg, gap: spacing.md, paddingBottom: spacing.xxl },
  title: { ...typography.display, color: colors.ink },
  body: { ...typography.body, color: colors.text, textAlign: 'center' },
  muted: { ...typography.small, color: colors.textSecondary },
  label: { ...typography.subheading, color: colors.text, marginTop: spacing.sm },
  unitRow: { flexDirection: 'row', gap: spacing.sm },
  unit: { flex: 1, minHeight: MIN_TOUCH, alignItems: 'center', justifyContent: 'center', borderRadius: radius.md, borderWidth: 1, borderColor: colors.borderStrong, backgroundColor: colors.surface },
  unitOn: { backgroundColor: colors.accent, borderColor: colors.accent },
  unitText: { ...typography.button, color: colors.accentDark },
  unitTextOn: { color: colors.onAccent },
  canvasWrap: { flex: 1 },
  tools: { position: 'absolute', top: spacing.sm, left: spacing.sm, right: spacing.sm, flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  tool: { backgroundColor: colors.surface, borderRadius: radius.pill, paddingHorizontal: spacing.md, minHeight: 36, justifyContent: 'center', ...shadows.card },
  toolText: { ...typography.caption, color: colors.accentDark, fontWeight: '700' },
  panel: { backgroundColor: colors.surface, borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, paddingTop: spacing.sm, ...shadows.raised },
  tabs: { flexDirection: 'row', paddingHorizontal: spacing.md, gap: spacing.sm, marginBottom: spacing.sm },
  tab: { flex: 1, minHeight: 40, alignItems: 'center', justifyContent: 'center', borderRadius: radius.md },
  tabOn: { backgroundColor: colors.accentSoft },
  tabText: { ...typography.small, color: colors.textSecondary, fontWeight: '600' },
  tabTextOn: { color: colors.accentDark },
  panelContent: { padding: spacing.md, gap: spacing.sm, paddingBottom: spacing.xl },
  item: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  thumb: { width: 56, height: 56, borderRadius: radius.md, backgroundColor: colors.sand },
  itemText: { flex: 1 },
  itemName: { ...typography.subheading, color: colors.text },
  price: { ...typography.small, color: colors.accentDark, fontWeight: '700' },
  addBtn: { paddingHorizontal: spacing.md, minWidth: 64 },
  row: { flexDirection: 'row', gap: spacing.sm, alignItems: 'center' },
  grow: { flex: 1 },
});
