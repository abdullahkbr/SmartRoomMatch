import type { BottomTabScreenProps } from '@react-navigation/bottom-tabs';
import type { CompositeScreenProps, NavigatorScreenParams } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';

/** What the confirmation screen shows, all from the server's reply to the order. */
export interface OrderConfirmationParams {
  /** Defaults to Cash on Delivery. Safepay confirmations are shown only after the backend verified the payment. */
  paymentMethod?: 'cod' | 'safepay';
  orderId: number;
  total: number;
  items: { name: string; quantity: number; price: number }[];
  /** Null when not known (a Safepay order resumed later). */
  emailSent: boolean | null;
  /** Echoed from the form, for "Delivering to". */
  customerName: string;
  shippingAddress: string;
}

/** Signed-out screens: the only ones reachable until the customer signs in. */
export type AuthStackParamList = {
  Login: { email?: string } | undefined;
  Register: undefined;
};

export type AuthStackScreenProps<T extends keyof AuthStackParamList> = NativeStackScreenProps<AuthStackParamList, T>;

/** The five tabs. */
export type TabParamList = {
  Home: undefined;
  /** `category` opens the shop on one room (from Home); `nonce` makes a repeat of the same choice count as new. */
  Shop: { category?: string; nonce?: number } | undefined;
  Scanner: undefined;
  Favorites: undefined;
  Account: undefined;
};

/** The stack above the tabs: full-screen screens reached from them. */
export type RootStackParamList = {
  Tabs: NavigatorScreenParams<TabParamList> | undefined;
  /** The scan's id (32 hex characters) and, optionally, a saved design to open. The website uses the same two values. */
  RoomViewer: { uploadId?: string; designId?: number } | undefined;
  ProductDetail: { productId: number };
  /** The live camera. The photo taken goes to the Scan tab through the in-memory scan session, not through navigation. */
  Camera: undefined;
  /** The analysis of the scan in progress, read from the in-memory scan session; only its id is passed. */
  ScanResult: { uploadId: string };
  /** Profile name and password: the only account settings the backend supports. */
  AccountSettings: undefined;
  /** The customer's saved designs. */
  SavedDesigns: undefined;
  Cart: undefined;
  Checkout: undefined;
  /** Only the order number: its phone is read from secure storage, never passed through navigation. */
  OrderDetail: { orderId: number };
  Receipt: { orderId: number };
  OrderConfirmation: OrderConfirmationParams;
  /** The waiting Safepay payment is read from secure storage, never passed in: no phone number travels in navigation. */
  Payment: { autoStart?: boolean } | undefined;
};

export type RootStackScreenProps<T extends keyof RootStackParamList> = NativeStackScreenProps<RootStackParamList, T>;

export type TabScreenProps<T extends keyof TabParamList> = CompositeScreenProps<
  BottomTabScreenProps<TabParamList, T>,
  NativeStackScreenProps<RootStackParamList>
>;
