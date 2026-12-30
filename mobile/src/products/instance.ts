import { api } from '../api';
import { config } from '../config';
import { createCatalogue } from './catalogue';
import { imageUrl } from './view';

/** The app's one catalogue, loading through the app's one API client. */
export const catalogue = createCatalogue({ api });

/** The address to load a product's picture from (see view.imageUrl). */
export const productImage = (path: string): string | null => imageUrl(path, config.webBaseUrl, config.apiBaseUrl);
