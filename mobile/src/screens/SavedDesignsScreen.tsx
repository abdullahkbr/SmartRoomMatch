import { useFocusEffect } from '@react-navigation/native';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, RefreshControl, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Banner, Button, StateMessage, TextField } from '../components';
import { cleanDesignName, roomText, useDesigns, type DesignSummary } from '../designs';
import { formatOrderDate } from '../orders';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

/** The customer's saved room designs, read from their account: open, rename or delete each one. */
export function SavedDesignsScreen({ navigation }: RootStackScreenProps<'SavedDesigns'>) {
  const { status, designs, error, refreshing, busy, refresh, retry, rename, remove } = useDesigns();
  const [renaming, setRenaming] = useState<{ id: number; text: string; error: string | null } | null>(null);
  const [notice, setNotice] = useState<{ text: string; tone: 'error' | 'info' } | null>(null);

  // Coming back from the room viewer (where a design may have been saved) shows the latest list.
  const firstFocus = useState({ done: false })[0];
  useFocusEffect(
    useCallback(() => {
      if (firstFocus.done) retry();
      firstFocus.done = true;
    }, [firstFocus, retry]),
  );

  const open = (d: DesignSummary) => {
    setNotice(null);
    navigation.push('RoomViewer', { designId: d.id, uploadId: d.uploadId });
  };

  const saveName = async () => {
    if (!renaming) return;
    const cleaned = cleanDesignName(renaming.text);
    if (!cleaned.ok) return setRenaming({ ...renaming, error: cleaned.error });
    const result = await rename(renaming.id, cleaned.name);
    if (result.ok) {
      setRenaming(null);
      setNotice({ text: 'Design renamed.', tone: 'info' });
    } else {
      setRenaming((r) => (r ? { ...r, error: result.message } : r));
    }
  };

  const confirmDelete = (d: DesignSummary) =>
    Alert.alert(`Delete “${d.name}”?`, 'This removes the design from your account. The scan itself is not affected.', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: async () => {
          const result = await remove(d.id);
          setNotice(result.ok ? { text: 'Design deleted.', tone: 'info' } : { text: `Could not delete it: ${result.message}`, tone: 'error' });
        },
      },
    ]);

  let empty;
  if (status === 'loading') empty = <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading your designs" />;
  else if (status === 'error') empty = <StateMessage icon="cloud-offline-outline" title="Could not load your designs" message={error ?? undefined} action={{ title: 'Try again', onPress: retry }} />;
  else
    empty = (
      <StateMessage
        icon="albums-outline"
        title="No saved designs yet"
        message="Scan a room, arrange furniture in 3D, then choose “Save to my account”."
        action={{ title: 'Scan a room', onPress: () => navigation.navigate('Tabs', { screen: 'Scanner' }) }}
      />
    );

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <FlatList
        data={status === 'ready' ? designs : []}
        keyExtractor={(d) => String(d.id)}
        contentContainerStyle={styles.content}
        ItemSeparatorComponent={() => <View style={{ height: spacing.md }} />}
        ListHeaderComponent={
          <View style={styles.banners}>
            {error && status === 'ready' ? <Banner message={`Could not refresh: ${error}`} /> : null}
            {notice ? <Banner tone={notice.tone} message={notice.text} /> : null}
          </View>
        }
        ListEmptyComponent={empty}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} colors={[colors.accent]} tintColor={colors.accent} />}
        renderItem={({ item: d }) => {
          const working = busy.has(d.id);
          const editing = renaming?.id === d.id;
          const when = formatOrderDate(d.updatedAt ?? d.createdAt);
          const meta = [roomText(d.room), `${d.pieces} piece${d.pieces === 1 ? '' : 's'}`, when ? `${d.updatedAt ? 'Updated' : 'Saved'} ${when}` : ''].filter(Boolean).join(' · ');
          return (
            <View style={styles.card}>
              {editing ? (
                <>
                  <TextField label="Design name" value={renaming.text} onChangeText={(t) => setRenaming({ ...renaming, text: t, error: null })} maxLength={100} error={renaming.error} autoFocus />
                  <View style={styles.row}>
                    <Button title="Save name" onPress={() => void saveName()} loading={working} style={styles.grow} />
                    <Button title="Cancel" variant="outline" onPress={() => setRenaming(null)} disabled={working} style={styles.grow} />
                  </View>
                </>
              ) : (
                <>
                  <Text style={styles.name} numberOfLines={2}>
                    {d.name}
                  </Text>
                  {meta ? <Text style={styles.meta}>{meta}</Text> : null}
                  <Button title="Open in 3D" onPress={() => open(d)} disabled={working} accessibilityLabel={`Open ${d.name} in 3D`} />
                  <View style={styles.row}>
                    <Button title="Rename" variant="outline" onPress={() => setRenaming({ id: d.id, text: d.name, error: null })} disabled={working} style={styles.grow} accessibilityLabel={`Rename ${d.name}`} />
                    <Button title="Delete" variant="outline" onPress={() => confirmDelete(d)} loading={working} style={styles.grow} accessibilityLabel={`Delete ${d.name}`} />
                  </View>
                </>
              )}
            </View>
          );
        }}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  content: { padding: spacing.lg, flexGrow: 1 },
  loading: { marginTop: spacing.xxl },
  banners: { gap: spacing.md, marginBottom: spacing.md },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.md, ...shadows.card },
  name: { ...typography.subheading, color: colors.text },
  meta: { ...typography.small, color: colors.textSecondary },
  row: { flexDirection: 'row', gap: spacing.md },
  grow: { flex: 1, paddingHorizontal: spacing.md },
});
