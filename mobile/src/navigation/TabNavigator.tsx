import { Ionicons } from '@expo/vector-icons';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { StyleSheet, View } from 'react-native';

import { HeaderCartButton } from '../components';
import { AccountScreen, FavoritesScreen, HomeScreen, ScannerScreen, ShopScreen } from '../screens';
import { colors, radius, shadows, typography } from '../theme';
import type { RootStackParamList, TabParamList } from '../types/navigation';

const ICON_SIZE = 22;

const Tab = createBottomTabNavigator<TabParamList>();

type IconName = keyof typeof Ionicons.glyphMap;
const ICONS: Record<keyof TabParamList, { off: IconName; on: IconName }> = {
  Home: { off: 'home-outline', on: 'home' },
  Shop: { off: 'storefront-outline', on: 'storefront' },
  Scanner: { off: 'scan-outline', on: 'scan' },
  Favorites: { off: 'heart-outline', on: 'heart' },
  Account: { off: 'person-outline', on: 'person' },
};

/** The five main areas, always one tap away. */
export function TabNavigator() {
  return (
    <Tab.Navigator
      screenOptions={({ route }) => ({
        tabBarActiveTintColor: colors.accentDark,
        tabBarActiveBackgroundColor: 'transparent',
        tabBarInactiveTintColor: colors.textMuted,
        tabBarStyle: styles.tabBar,
        tabBarLabelStyle: styles.tabLabel,
        headerStyle: styles.header,
        headerTitleStyle: styles.headerTitle,
        headerShadowVisible: false,
        tabBarHideOnKeyboard: true,
        // One size for every icon; the active tab sits in a soft olive pill.
        tabBarIcon: ({ focused, color }) => (
          <View style={[styles.pill, focused && styles.pillActive]}>
            <Ionicons name={focused ? ICONS[route.name].on : ICONS[route.name].off} size={ICON_SIZE} color={color} />
          </View>
        ),
      })}
    >
      <Tab.Screen name="Home" component={HomeScreen} options={{ title: 'RoomFit', headerShown: false }} />
      <Tab.Screen name="Shop" component={ShopScreen} options={({ navigation }) => ({ headerRight: () => <HeaderCartButton onPress={() => navigation.getParent<NativeStackNavigationProp<RootStackParamList>>()?.navigate('Cart')} /> })} />
      <Tab.Screen name="Scanner" component={ScannerScreen} options={{ title: 'Scan' }} />
      <Tab.Screen name="Favorites" component={FavoritesScreen} />
      <Tab.Screen name="Account" component={AccountScreen} />
    </Tab.Navigator>
  );
}

const styles = StyleSheet.create({
  // The navigator adds the bottom safe-area inset to this height itself.
  tabBar: { backgroundColor: colors.offWhite, borderTopWidth: 0, paddingTop: 6, ...shadows.raised },
  tabLabel: { ...typography.caption, fontWeight: '600' },
  pill: { width: 56, height: 30, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center' },
  pillActive: { backgroundColor: colors.accentSoft },
  header: { backgroundColor: colors.background },
  headerTitle: { ...typography.subheading, color: colors.text },
});
