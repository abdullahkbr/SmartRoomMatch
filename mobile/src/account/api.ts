/**
 * The account settings the backend supports (backend/app/api/account.py), and nothing else:
 *
 *   PATCH /api/account/me         body { name }  -> { id, name, email, created_at }   (the display name only)
 *   POST  /api/account/password   body { current_password, new_password } -> 204
 *         403 "Your current password is not right." · 422 with the rule that failed · 429 after too many wrong tries.
 *         The server signs out the customer's other devices; this session stays signed in.
 *
 * There is no e-mail change, phone number, account deletion or preference route, so none is offered.
 */
import type { ApiClient } from '../api/client';
import { ApiError } from '../api/errors';
import { routes } from '../api/routes';
import type { Customer } from '../auth';

export type AccountApi = Pick<ApiClient, 'patch' | 'post'>;

export async function renameCustomer(api: AccountApi, name: string): Promise<Customer> {
  const raw = (await api.patch<unknown>(routes.account.me, { name })) as Partial<Customer> | null;
  if (!raw || typeof raw.id !== 'number' || typeof raw.name !== 'string' || typeof raw.email !== 'string') {
    throw new ApiError('invalid_response', 'The server sent a profile the app could not read.');
  }
  return { id: raw.id, name: raw.name, email: raw.email, created_at: raw.created_at ?? null };
}

export async function changePassword(api: AccountApi, currentPassword: string, newPassword: string): Promise<void> {
  await api.post<unknown>(routes.account.password, { current_password: currentPassword, new_password: newPassword });
}
