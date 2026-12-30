import { Ionicons } from '@expo/vector-icons';
import { CameraView, useCameraPermissions } from 'expo-camera';
import { useRef, useState } from 'react';
import { ActivityIndicator, Image, Linking, Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useAuth } from '../auth';
import { Banner, Button, StateMessage } from '../components';
import { fileSize, imageProblem, scanSession, type PickedImage } from '../scanner';
import { colors, MIN_TOUCH, radius, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

type Shot = { uri: string; width: number; height: number };

/**
 * The phone's live camera: a real preview, a shutter, and a review step with Retake / Use this photo.
 * "Use this photo" hands the picture to the Scan tab, which shows it again before anything is sent.
 * It is a single photograph: no video is recorded and nothing is analysed live.
 */
export function CameraScreen({ navigation }: RootStackScreenProps<'Camera'>) {
  const { customer } = useAuth();
  const [permission, requestPermission] = useCameraPermissions();
  const camera = useRef<CameraView>(null);
  const [ready, setReady] = useState(false);
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [shot, setShot] = useState<Shot | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [accepting, setAccepting] = useState(false);

  if (!permission) {
    return (
      <SafeAreaView style={styles.light} edges={['left', 'right', 'bottom']}>
        <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Checking camera access" />
      </SafeAreaView>
    );
  }

  if (!permission.granted) {
    return (
      <SafeAreaView style={styles.light} edges={['left', 'right', 'bottom']}>
        <StateMessage
          icon="camera-outline"
          title="Camera access is needed"
          message={
            permission.canAskAgain
              ? 'RoomFit needs the camera to photograph your room. The photo is sent to RoomFit only when you choose to analyse it.'
              : 'Camera access is turned off for RoomFit. Turn it on in your phone settings, or choose a photo from your gallery instead.'
          }
          action={permission.canAskAgain ? { title: 'Allow camera', onPress: () => void requestPermission() } : { title: 'Open settings', onPress: () => void Linking.openSettings() }}
        />
        <View style={styles.pad}>
          <Button title="Use a gallery photo instead" variant="ghost" onPress={() => navigation.goBack()} />
        </View>
      </SafeAreaView>
    );
  }

  if (unavailable) {
    return (
      <SafeAreaView style={styles.light} edges={['left', 'right', 'bottom']}>
        <StateMessage icon="videocam-off-outline" title="The camera is not available" message={`${unavailable} You can choose a photo from your gallery instead.`} action={{ title: 'Back', onPress: () => navigation.goBack() }} />
      </SafeAreaView>
    );
  }

  const take = async () => {
    if (!camera.current || !ready || capturing) return;
    setCapturing(true);
    setProblem(null);
    try {
      // High quality JPEG: the server shrinks it itself, so nothing is lost by sending a good one.
      const picture = await camera.current.takePictureAsync({ quality: 0.9 });
      setShot({ uri: picture.uri, width: picture.width, height: picture.height });
    } catch {
      setProblem('The photo could not be taken. Please try again.');
    } finally {
      setCapturing(false);
    }
  };

  const accept = async () => {
    if (!shot || !customer || accepting) return;
    setAccepting(true);
    setProblem(null);
    try {
      const size = await fileSize(shot.uri);
      const image: PickedImage = { uri: shot.uri, width: shot.width, height: shot.height, mimeType: 'image/jpeg', size, source: 'camera' };
      const found = imageProblem(image);
      if (found) return setProblem(found);
      scanSession.pick(customer.id, image);
      navigation.goBack(); // to the Scan tab, which shows the photo and waits for "Analyse"
    } finally {
      setAccepting(false);
    }
  };

  if (shot) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <Image source={{ uri: shot.uri }} style={styles.review} resizeMode="contain" accessibilityLabel="The photo you took" />
        <View style={styles.pad}>
          {problem ? <Banner message={problem} /> : null}
          <Button title="Use this photo" onPress={() => void accept()} loading={accepting} />
          <Button title="Retake" variant="outline" onPress={() => { setShot(null); setProblem(null); }} disabled={accepting} />
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <View style={styles.previewWrap}>
        <CameraView
          ref={camera}
          style={styles.preview}
          facing="back"
          onCameraReady={() => setReady(true)}
          onMountError={(e) => setUnavailable(e.message || 'The camera could not be started.')}
          accessibilityLabel="Camera preview"
        />
        {!ready ? (
          <View style={styles.starting} pointerEvents="none">
            <ActivityIndicator color={colors.onAccent} />
            <Text style={styles.startingText}>Starting the camera…</Text>
          </View>
        ) : null}
      </View>
      <View style={styles.controls}>
        {problem ? <Banner message={problem} /> : <Text style={styles.hint}>Stand in a doorway or corner so the floor and walls are in view.</Text>}
        <Pressable
          onPress={() => void take()}
          disabled={!ready || capturing}
          accessibilityRole="button"
          accessibilityLabel="Take photo"
          accessibilityState={{ disabled: !ready || capturing, busy: capturing }}
          style={({ pressed }) => [styles.shutter, (!ready || capturing) && styles.shutterOff, pressed && styles.pressed]}
        >
          {capturing ? <ActivityIndicator color={colors.accentDark} /> : <Ionicons name="camera" size={30} color={colors.accentDark} />}
        </Pressable>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.ink },
  light: { flex: 1, backgroundColor: colors.background },
  loading: { marginTop: spacing.xxl },
  pad: { padding: spacing.lg, gap: spacing.md },
  previewWrap: { flex: 1, overflow: 'hidden' },
  preview: { flex: 1 },
  starting: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center', gap: spacing.sm, backgroundColor: colors.ink },
  startingText: { ...typography.small, color: colors.onAccent },
  controls: { alignItems: 'center', gap: spacing.md, padding: spacing.lg, backgroundColor: colors.ink },
  hint: { ...typography.small, color: colors.sandDeep, textAlign: 'center' },
  shutter: { width: 72, height: 72, borderRadius: radius.pill, backgroundColor: colors.offWhite, borderWidth: 4, borderColor: colors.accent, alignItems: 'center', justifyContent: 'center', minHeight: MIN_TOUCH },
  shutterOff: { opacity: 0.5 },
  pressed: { opacity: 0.85 },
  review: { flex: 1, backgroundColor: colors.ink },
});
