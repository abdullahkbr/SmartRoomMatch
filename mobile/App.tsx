import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { AuthProvider, session } from './src/auth';
import { CartProvider, cartStore } from './src/cart';
import { FavoritesProvider, favoritesStore } from './src/favorites';
import { RootNavigator } from './src/navigation';

export default function App() {
  return (
    <SafeAreaProvider>
      <AuthProvider session={session}>
        <CartProvider store={cartStore}>
          <FavoritesProvider store={favoritesStore}>
            <RootNavigator />
          </FavoritesProvider>
        </CartProvider>
      </AuthProvider>
      <StatusBar style="dark" />
    </SafeAreaProvider>
  );
}
