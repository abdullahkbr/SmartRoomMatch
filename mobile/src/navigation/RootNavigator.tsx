import { DefaultTheme, NavigationContainer, type Theme } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';

import { useAuth } from '../auth';
import { LoadingView } from '../components';
import { AccountSettingsScreen, CameraScreen, CartScreen, CheckoutScreen, OrderConfirmationScreen, OrderDetailScreen, PaymentScreen, ProductDetailScreen, ReceiptScreen, RoomViewerScreen, SavedDesignsScreen, ScanResultScreen, SessionProblemScreen } from '../screens';
import { colors, typography } from '../theme';
import type { RootStackParamList } from '../types/navigation';
import { AuthNavigator } from './AuthNavigator';
import { TabNavigator } from './TabNavigator';

const Stack = createNativeStackNavigator<RootStackParamList>();

/** React Navigation's colours, set to the RoomFit palette. */
const navigationTheme: Theme = {
  ...DefaultTheme,
  colors: {
    ...DefaultTheme.colors,
    primary: colors.accent,
    background: colors.background,
    card: colors.surface,
    text: colors.text,
    border: colors.border,
    notification: colors.danger,
  },
};

/**
 * Which screens exist depends on who is signed in, so a signed-out customer
 * cannot reach a protected screen by any route: it is not registered for them.
 *
 *  restoring    -> a loading screen (the stored session is being checked)
 *  unreachable  -> "cannot check your sign-in" with Try again
 *  signedOut    -> Login / Register
 *  signedIn     -> the tabs, with the room viewer stacked above them
 *
 * Signing out or an expired session moves to signedOut and the navigator swaps by itself.
 */
export function RootNavigator() {
  const { status } = useAuth();

  if (status === 'restoring') return <LoadingView label="Checking your sign-in…" />;
  if (status === 'unreachable') return <SessionProblemScreen />;

  return (
    <NavigationContainer theme={navigationTheme}>
      {status === 'signedOut' ? (
        <AuthNavigator />
      ) : (
        <Stack.Navigator
          screenOptions={{
            headerStyle: { backgroundColor: colors.background },
            headerTitleStyle: { ...typography.subheading, color: colors.text },
            headerTintColor: colors.accentDark,
            headerShadowVisible: false,
          }}
        >
          <Stack.Screen name="Tabs" component={TabNavigator} options={{ headerShown: false }} />
          <Stack.Screen name="RoomViewer" component={RoomViewerScreen} options={{ title: 'Room viewer' }} />
          <Stack.Screen name="ProductDetail" component={ProductDetailScreen} options={{ title: 'Product' }} />
          <Stack.Screen name="Camera" component={CameraScreen} options={{ title: 'Take a photo' }} />
          <Stack.Screen name="ScanResult" component={ScanResultScreen} options={{ title: 'Room analysis' }} />
          <Stack.Screen name="AccountSettings" component={AccountSettingsScreen} options={{ title: 'Account settings' }} />
          <Stack.Screen name="SavedDesigns" component={SavedDesignsScreen} options={{ title: 'Saved designs' }} />
          <Stack.Screen name="Cart" component={CartScreen} options={{ title: 'Your cart' }} />
          <Stack.Screen name="Checkout" component={CheckoutScreen} options={{ title: 'Checkout' }} />
          <Stack.Screen name="Payment" component={PaymentScreen} options={{ title: 'Payment' }} />
          <Stack.Screen name="OrderDetail" component={OrderDetailScreen} options={{ title: 'Order' }} />
          <Stack.Screen name="Receipt" component={ReceiptScreen} options={{ title: 'Receipt' }} />
          <Stack.Screen name="OrderConfirmation" component={OrderConfirmationScreen} options={{ title: 'Order placed', headerBackVisible: false, gestureEnabled: false }} />
        </Stack.Navigator>
      )}
    </NavigationContainer>
  );
}
