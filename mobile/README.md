# RoomFit mobile (foundation)

React Native + Expo + TypeScript. A standalone project: everything it needs is in this
folder, and it does not import or change the website (`../frontend`) or the backend
(`../backend`). It talks to the existing FastAPI server over HTTP, like the website does.

**Status:** foundation plus customer sign-in. Navigation shell, placeholder screens,
configuration, theme, a typed API client, and the sign-in / register / session flow. No
shopping, favourites, scanning, payment or 3D feature exists yet.

**Sign-in policy.** In this app sign-in is mandatory: a signed-out phone sees only Login and
Register. On the website accounts stay optional (guests can browse and check out); the two
platforms' policies are independent.

## What is in here

```
mobile/
├── App.tsx, index.ts          entry point
├── app.json, package.json, tsconfig.json
├── .env.example               copy to .env and fill in (never commit .env)
└── src/
    ├── navigation/            RootNavigator (stack) + TabNavigator (5 tabs)
    ├── screens/               Home, Shop, Scanner, Favorites, Account, RoomViewer (placeholders)
    ├── components/            Button, Screen, ScreenPlaceholder, ConnectionStatus
    ├── api/                   client.ts (GET/POST/PUT/PATCH/DELETE/upload), errors.ts, routes.ts, auth.ts
    ├── config/                env.ts (reads .env), urls.ts (pure URL helpers)
    ├── theme/                 colors, spacing, typography (from the website's CSS variables)
    ├── storage/               kv (AsyncStorage) and secure (SecureStore), keys
    ├── hooks/                 useBackendStatus (GET /health)
    └── types/                 navigation and API types
```

### Why React Navigation (and not Expo Router)

The project layout you approved separates `navigation/` and `screens/`, which is how React
Navigation is organised: navigators are ordinary components, typed route parameters live in
one file, and screens know nothing about routing. Expo Router would put routes in
`src/app/` and make file names the navigation structure, which does not fit that layout. The
screens here are plain components, so switching later would be a small, local change.
The Expo template's own notes recommend Expo Router; that is a default, not a requirement.

Navigation: a bottom-tab bar (Home, Shop, Scan, Favorites, Account) inside a native stack.
The room viewer is a stack screen above the tabs, because it takes the whole screen and is
reached from several places (Scan, Account designs, Home). It already accepts the two values
the website's room page uses, a scan id and an optional saved design id.

## Local development on your Wi-Fi

You need: the PC and the phone on the **same Wi-Fi network**, Node.js on the PC, and the
**Expo Go** app on the phone (Google Play).

### 1. Find the PC's LAN IPv4 address (Windows)

1. Open PowerShell or Command Prompt and run: `ipconfig`
2. Find the adapter that is connected to your Wi-Fi (usually "Wireless LAN adapter Wi-Fi").
3. Read its **IPv4 Address**, for example `192.168.x.y`. That is what replaces `YOUR_PC_LAN_IP`.
   Ignore adapters named "vEthernet", "VirtualBox", "VMware", "Bluetooth" or "Loopback"; and an
   address starting with `169.254` means that adapter has no network.

PowerShell alternative: `Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -like '*Wi-Fi*' } | Select-Object IPAddress`

The address can change when you reconnect (the router hands them out). If the app stops
reaching the PC one day, run `ipconfig` again and update `.env`.

### 2. Set the app's environment variables

```
cd smartroomfit\mobile
copy .env.example .env
```

Edit `.env` and put your address in both lines:

```
EXPO_PUBLIC_API_BASE_URL=http://192.168.x.y:8000
EXPO_PUBLIC_WEB_BASE_URL=http://192.168.x.y:5500
```

Use the address from step 1, not `localhost` or `127.0.0.1` (on a phone those are the phone
itself). The app shows a red notice on its Home screen while these are unset, still the
placeholder, or point at localhost. `.env` is ignored by Git. Changes need an Expo restart
with a cleared cache: `npx expo start --clear`.

### 3. Start the existing backend so the phone can reach it

`backend\start.bat` binds to `127.0.0.1`, which only the PC itself can reach, so for phone
testing start it yourself with `--host 0.0.0.0` (the same command with one change):

```
cd smartroomfit\backend
venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Two things to know:

- `0.0.0.0` means anyone on the same Wi-Fi can reach the API. Use a network you trust, and
  stop the server when you are done.
- A normal backend start does what it always does with your `.env`: it connects to the real
  database, creates any missing tables (the recent verification, account and rate-limit
  tables are created the first time), and starts the unpaid-order expiry sweep. Nothing about
  the mobile app changes that.

Check it from the PC: open `http://localhost:8000/health`, expect `{"status":"healthy"}`.

### 4. Start the website server (only if you need it)

The foundation app only calls the backend, so you can skip this for now. Later, product
images and 3D models come from the website, so serve the frontend on the LAN too:

```
cd smartroomfit\frontend
python -m http.server 5500 --bind 0.0.0.0
```

(or your usual Live Server, set to listen on all interfaces). Note: the website's own pages
call the API at `127.0.0.1:8000` (`frontend/config.js`), so opening the website in the
phone's browser would not reach the backend. That does not affect this app; it matters later
if the room editor is shown inside the app, and will be handled then, with your approval.

### 5. Install and start Expo

```
cd smartroomfit\mobile
npm install
npx expo start --clear
```

### 6. Open the app on your Android phone

1. Phone on the same Wi-Fi as the PC.
2. Open **Expo Go**, choose **Scan QR code**, and scan the QR code in the terminal.
   (Or type the `exp://192.168.x.y:8081` address shown under the code.)
3. The Home screen should say **Connected to the RoomFit server**. If it says it cannot reach
   the server, see below.

If Expo Go reports that the project needs a newer or older Expo Go, install the Expo Go
version that supports this project's SDK (shown in `package.json` as `expo`).

### 7. Troubleshooting

First test the backend from the phone's own browser: `http://192.168.x.y:8000/health`.
If that fails, the app cannot work either, and the cause is the network, not the app.

- **Different networks.** Phone on mobile data, a guest Wi-Fi, or a router with "client/AP
  isolation" will not see the PC. Use the same ordinary Wi-Fi for both.
- **Windows Firewall.** The first time a program listens, Windows asks to allow it; if that
  was dismissed or set to "Public", connections are blocked. Allow inbound TCP 8000 (backend),
  5500 (website) and 8081 (Expo) on your **Private** network. In PowerShell **as
  Administrator**:
  `New-NetFirewallRule -DisplayName "RoomFit dev" -Direction Inbound -Protocol TCP -LocalPort 8000,5500,8081 -Action Allow -Profile Private`
  Remove it when you are finished:
  `Remove-NetFirewallRule -DisplayName "RoomFit dev"`
- **Network profile.** Settings > Network & internet > Wi-Fi > your network > set the profile
  to **Private**. Public profiles block incoming connections by default.
- **VPN or antivirus.** Turn off a VPN while testing; some security suites have their own firewall.
- **Wrong address.** Re-run `ipconfig`; check there is no typo, no `http://` missing, and no
  trailing path. The port is 8000 for the backend, 5500 for the website.
- **Changed `.env` but nothing happened.** Stop Expo and run `npx expo start --clear`.
- **Expo cannot be reached (QR scans but loads forever).** The phone must reach port 8081 on
  the PC, so the firewall rule above matters. `npx expo start --lan` forces the LAN address.

## Moving to HTTPS hosting later

Change the two values in `.env` (for example `https://api.example.com`). No code changes:
the client and every URL come from `src/config`. Plain `http://` addresses work in Expo Go
on a LAN; a built Android app (APK or store) blocks plain http by default, so a hosted
backend should be https, or the build needs the `usesCleartextTraffic` setting.

## Authentication (src/auth)

- `session.ts` holds the logic (sign in, register, restore, sign out) with its dependencies passed in; `index.ts` creates the one live session and registers it with the API client; `AuthContext.tsx` shares it with screens.
- It uses the existing backend routes `POST /api/account/login`, `/register`, `/logout` and `GET /api/account/me`. No backend change was needed.
- The token is kept only in Expo SecureStore (`src/storage/secure.ts`); the password is never stored. On launch the stored token is checked with `/me`: a rejected token is deleted, while an unreachable server keeps it and offers "Try again".
- `RootNavigator` registers screens by sign-in state, so a signed-out phone has no route to the tabs.

## Checks

- `npm test` runs the logic tests (Vitest; plain Node, no phone needed).
- `npm run typecheck` runs the TypeScript compiler over the project.
- `npm run doctor` checks the project's Expo dependency versions.

## Dependencies

Added with `npx expo install`, so versions match the Expo SDK: `@react-navigation/native`,
`@react-navigation/bottom-tabs`, `@react-navigation/native-stack`,
`react-native-screens`, `react-native-safe-area-context`, `@expo/vector-icons` (tab icons),
`@react-native-async-storage/async-storage` and `expo-secure-store` (storage, not used yet).

## Shop and product pages (src/products)

- **Endpoints used (all public, unchanged):** `GET /api/products` (`category`, `q`), `GET /api/products/categories`, `GET /api/products/{id}`, `GET /api/discounts/active`.
- The backend has no pagination, so the list loads whole; answers are reused for a minute and a pull-to-refresh asks again.
- Product pictures: `./assets/...` paths are loaded from `EXPO_PUBLIC_WEB_BASE_URL` (the website serves them, so the website must be running for pictures to show). Admin uploads stored as `http://127.0.0.1:8000/...` are loaded from `EXPO_PUBLIC_API_BASE_URL` instead.
- The backend has no description field and one picture per product; the page shows only what is recorded.
