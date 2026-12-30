import { Ionicons } from '@expo/vector-icons';
import * as ImagePicker from 'expo-image-picker';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Image, StyleSheet, Text, View } from 'react-native';

import { api } from '../api';
import { useAuth } from '../auth';
import { useColors } from '../colors';
import { Banner, Button, CategoryChips, ColorChips, Screen, TextField } from '../components';
import { convertInput, parseOptionalRoomSize, type Field as SizeField, type Unit } from '../room/size';
import { useCategories } from '../products';
import {
  classifyScanError, fetchStage, fileSize, formatSize, imageProblem, newProgressId, resolveMimeType, scanSession, stageStep, stageText, uploadFileName, uploadScan,
  useScanSession, UNSUPPORTED_MESSAGE, MAX_UPLOAD_MB, type PickedImage,
} from '../scanner';
import { colors, radius, spacing, typography } from '../theme';
import type { TabScreenProps } from '../types/navigation';

const POLL_MS = 1500;

type Phase =
  | { kind: 'idle' }
  /** The photo is being sent; `fraction` is how much of it the phone has really sent. */
  | { kind: 'uploading'; fraction: number }
  /** The server has the photo and is analysing it; `stage` is the step it reports (null until it does). */
  | { kind: 'analysing'; stage: string | null; step: { step: number; of: number } | null };

const TIPS = [
  'Stand back so the floor, walls and any furniture you want to replace are in view.',
  'Use good, even light, and keep the phone level.',
  'Hold still for a sharp photo. Avoid close-ups of one object.',
];

/** The room scanner: take a photo or choose one, check it, send it to the RoomFit server and open the analysis. */
export function ScannerScreen({ navigation }: TabScreenProps<'Scanner'>) {
  const { customer } = useAuth();
  const session = useScanSession();
  const categories = useCategories();
  const [category, setCategory] = useState<string | null>(null);
  const [color, setColor] = useState<string | null>(null);
  const [unit, setUnit] = useState<Unit>('m');
  const [size, setSize] = useState<Record<SizeField, string>>({ width: '', length: '', height: '' });
  const [sizeError, setSizeError] = useState<{ field: SizeField; text: string } | null>(null);
  const colorOptions = useColors(category, category !== null);
  // A colour belongs to a room: choosing another room starts the colour again.
  const chooseRoom = (c: string | null) => {
    setCategory(c);
    setColor(null);
  };
  const chooseUnit = (next: Unit) => {
    if (next === unit) return;
    setSize((t) => ({ width: convertInput(t.width, unit, next), length: convertInput(t.length, unit, next), height: convertInput(t.height, unit, next) }));
    setUnit(next);
  };
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });
  const [message, setMessage] = useState<{ text: string; tone: 'error' | 'info' } | null>(null);
  const [opening, setOpening] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const run = useRef(0);

  const picked = session.picked;
  const busy = phase.kind !== 'idle';

  // Leaving the app's scan screen for good (sign-out, unmount) stops a running upload.
  useEffect(() => () => abort.current?.abort(), []);

  const setPicked = useCallback(
    (image: PickedImage) => {
      if (!customer) return;
      const problem = imageProblem(image);
      if (problem) return setMessage({ text: problem, tone: 'error' });
      setMessage(null);
      scanSession.pick(customer.id, image);
    },
    [customer],
  );

  const chooseFromGallery = async () => {
    if (busy || opening) return;
    setOpening(true);
    setMessage(null);
    try {
      // The system photo picker: it shows only what the customer selects and needs no broad storage permission.
      const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsEditing: false, allowsMultipleSelection: false, quality: 0.9, exif: false });
      if (result.canceled || !result.assets[0]) return;
      const asset = result.assets[0];
      const mimeType = resolveMimeType(asset.mimeType, asset.fileName ?? asset.uri);
      if (!mimeType) return setMessage({ text: UNSUPPORTED_MESSAGE, tone: 'error' });
      const size = asset.fileSize ?? (await fileSize(asset.uri));
      setPicked({ uri: asset.uri, width: asset.width, height: asset.height, mimeType, size, source: 'gallery' });
    } catch {
      setMessage({ text: 'Could not open your gallery. If you turned off photo access for RoomFit, turn it on in your phone settings.', tone: 'error' });
    } finally {
      setOpening(false);
    }
  };

  const discard = () => {
    if (busy) return;
    scanSession.clear();
    setMessage(null);
  };

  const analyse = async () => {
    if (!picked || !customer || busy) return;
    const problem = imageProblem(picked);
    if (problem) return setMessage({ text: problem, tone: 'error' });

    const parsedSize = parseOptionalRoomSize(size, unit);
    if (!parsedSize.ok) return setSizeError({ field: parsedSize.field, text: parsedSize.error });
    setSizeError(null);

    const mine = ++run.current;
    const controller = new AbortController();
    abort.current = controller;
    const progressId = newProgressId();
    setMessage(null);
    setPhase({ kind: 'uploading', fraction: 0 });
    let sent = false;

    // Ask the server which step the scan is on, once the photo has arrived. Only its own answers are shown.
    const timer = setInterval(async () => {
      if (!sent || mine !== run.current) return;
      const stage = await fetchStage(api, progressId);
      if (!stage || mine !== run.current) return;
      setPhase({ kind: 'analysing', stage: stage.stage, step: stageStep(stage.stage, stage.stages) });
    }, POLL_MS);

    try {
      const result = await uploadScan(
        api,
        { uri: picked.uri, name: uploadFileName(picked.mimeType), type: picked.mimeType },
        {
          category,
          color,
          roomM: parsedSize.metres,
          roomUnit: unit,
          progressId,
          signal: controller.signal,
          onUploadProgress: (fraction) => {
            if (mine !== run.current) return;
            if (fraction >= 1) {
              sent = true;
              setPhase((p) => (p.kind === 'analysing' ? p : { kind: 'analysing', stage: null, step: null }));
            } else setPhase({ kind: 'uploading', fraction });
          },
        },
      );
      if (mine !== run.current) return;
      scanSession.finish(customer.id, result, picked.uri, { category, color, roomSize: parsedSize.metres ? { unit, ...size } : null });
      navigation.navigate('ScanResult', { uploadId: result.uploadId });
    } catch (e) {
      if (mine !== run.current) return;
      const failure = classifyScanError(e);
      setMessage(failure.kind === 'cancelled' ? { text: 'Scan cancelled. Nothing was saved.', tone: 'info' } : { text: failure.message, tone: 'error' });
    } finally {
      clearInterval(timer);
      if (mine === run.current) {
        abort.current = null;
        setPhase({ kind: 'idle' });
      }
    }
  };

  const cancel = () => abort.current?.abort();

  const openCamera = () => {
    if (busy) return;
    setMessage(null);
    navigation.navigate('Camera');
  };

  return (
    <Screen>
      <View style={styles.hero}>
        <Ionicons name="scan-outline" size={34} color={colors.accentDark} />
        <Text style={styles.title} accessibilityRole="header">
          Scan your room
        </Text>
        <Text style={styles.text}>Take or choose a photo of your room. The RoomFit server analyses it and suggests furniture that suits the space.</Text>
      </View>

      {picked ? (
        <View style={styles.card}>
          <Image source={{ uri: picked.uri }} style={[styles.preview, { aspectRatio: Math.min(1.8, Math.max(0.6, picked.width / picked.height)) }]} resizeMode="cover" accessibilityLabel="The photo to analyse" />
          <Text style={styles.meta}>
            {picked.source === 'camera' ? 'Taken with the camera' : 'From your gallery'} · {picked.width}×{picked.height}
            {picked.size !== null ? ` · ${formatSize(picked.size)}` : ''}
          </Text>
        </View>
      ) : null}

      {message ? <Banner message={message.text} tone={message.tone} /> : null}

      {phase.kind !== 'idle' ? (
        <View style={styles.card} accessibilityLiveRegion="polite">
          {phase.kind === 'uploading' ? (
            <>
              <Text style={styles.status}>Sending your photo… {Math.round(phase.fraction * 100)}%</Text>
              <View style={styles.track} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: Math.round(phase.fraction * 100) }}>
                <View style={[styles.fill, { width: `${Math.round(phase.fraction * 100)}%` }]} />
              </View>
            </>
          ) : (
            <>
              <View style={styles.analysing}>
                <ActivityIndicator color={colors.accent} />
                <Text style={styles.status}>{phase.stage ? stageText(phase.stage) : 'Your photo has arrived. Waiting for the analysis…'}</Text>
              </View>
              {phase.step ? (
                <Text style={styles.meta}>
                  Step {phase.step.step} of {phase.step.of}. This can take a minute.
                </Text>
              ) : null}
            </>
          )}
          <Button title="Cancel" variant="outline" onPress={cancel} />
        </View>
      ) : picked ? (
        <View style={styles.actions}>
          <Text style={styles.label}>Which room is it for? (optional)</Text>
          <CategoryChips categories={categories} selected={category} onSelect={chooseRoom} />
          {category ? (
            <>
              <Text style={styles.label}>Colour preference (optional)</Text>
              <ColorChips options={colorOptions} selected={color} onSelect={setColor} />
            </>
          ) : null}
          <Text style={styles.label}>Room size (optional)</Text>
          <Text style={styles.meta}>Giving the size helps the server judge what fits, and fills in the 3D room's size for you.</Text>
          <View style={styles.unitRow}>
            {(['m', 'ft'] as const).map((u) => (
              <Button key={u} title={u === 'm' ? 'Metres' : 'Feet'} variant={unit === u ? 'primary' : 'outline'} onPress={() => chooseUnit(u)} style={styles.unitBtn} />
            ))}
          </View>
          {(['width', 'length', 'height'] as const).map((f) => (
            <TextField
              key={f}
              label={`${f === 'height' ? 'Ceiling height' : f === 'width' ? 'Width' : 'Length'} (${unit})`}
              value={size[f]}
              onChangeText={(t) => {
                setSize((v) => ({ ...v, [f]: t.replace(/[^0-9.]/g, '') }));
                setSizeError(null);
              }}
              keyboardType="decimal-pad"
              maxLength={6}
              error={sizeError?.field === f ? sizeError.text : null}
            />
          ))}
          <Button title="Analyse this room" onPress={() => void analyse()} />
          <Button title="Choose another photo" variant="outline" onPress={() => void chooseFromGallery()} loading={opening} />
          <Button title="Take a new photo" variant="outline" onPress={openCamera} />
          <Button title="Discard this photo" variant="ghost" onPress={discard} />
        </View>
      ) : (
        <View style={styles.actions}>
          <Button title="Take a photo" onPress={openCamera} accessibilityLabel="Take a photo of your room with the camera" />
          <Button title="Choose from gallery" variant="outline" onPress={() => void chooseFromGallery()} loading={opening} accessibilityLabel="Choose a room photo from your gallery" />
          {session.result ? <Button title="View your last analysis" variant="ghost" onPress={() => navigation.navigate('ScanResult', { uploadId: session.result!.uploadId })} /> : null}
        </View>
      )}

      {!busy ? (
        <View style={styles.card}>
          <Text style={styles.label}>For a useful scan</Text>
          {TIPS.map((t) => (
            <View key={t} style={styles.tip}>
              <Ionicons name="checkmark-circle-outline" size={18} color={colors.accentDark} />
              <Text style={styles.tipText}>{t}</Text>
            </View>
          ))}
          <Text style={styles.meta}>JPEG, PNG or WebP, up to {MAX_UPLOAD_MB} MB. The photo is sent to the RoomFit server when you tap Analyse.</Text>
        </View>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { gap: spacing.sm },
  title: { ...typography.display, color: colors.ink },
  text: { ...typography.body, color: colors.textSecondary },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, padding: spacing.lg, gap: spacing.md },
  preview: { width: '100%', borderRadius: radius.md, backgroundColor: colors.sand },
  meta: { ...typography.caption, color: colors.textSecondary },
  actions: { gap: spacing.md },
  label: { ...typography.subheading, color: colors.text },
  status: { ...typography.body, color: colors.text, flexShrink: 1 },
  analysing: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  track: { height: 8, borderRadius: radius.pill, backgroundColor: colors.accentSoft, overflow: 'hidden' },
  fill: { height: 8, backgroundColor: colors.accent },
  unitRow: { flexDirection: 'row', gap: spacing.sm },
  unitBtn: { flex: 1 },
  tip: { flexDirection: 'row', gap: spacing.sm, alignItems: 'flex-start' },
  tipText: { ...typography.small, color: colors.textSecondary, flex: 1 },
});
