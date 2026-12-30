import { createContext, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from 'react';

import type { AuthSession, AuthState, Customer } from './session';

export interface AuthContextValue extends AuthState {
  signIn(email: string, password: string): Promise<Customer>;
  register(input: { name: string; email: string; password: string }): Promise<Customer>;
  signOut(): Promise<void>;
  /** Show an edited profile after the server confirmed it. */
  updateCustomer(customer: Customer): void;
  /** Check the stored session again (after "unreachable"). */
  retry(): Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/** Starts the session check once at launch and shares the session with every screen. */
export function AuthProvider({ session, children }: { session: AuthSession; children: ReactNode }) {
  const state = useSyncExternalStore(session.subscribe, session.getState, session.getState);

  useEffect(() => {
    void session.restore(); // a second call (development double-mount) shares the first
  }, [session]);

  const value = useMemo<AuthContextValue>(
    () => ({
      ...state,
      signIn: session.signIn,
      register: session.register,
      signOut: session.signOut,
      updateCustomer: session.updateCustomer,
      retry: session.restore,
    }),
    [state, session],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>.');
  return value;
}
