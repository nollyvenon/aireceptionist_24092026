# VoiceDesk AI mobile

The Flutter client for the VoiceDesk AI backend. One codebase builds for Android, iOS and web. It covers the
dashboard, calls, leads, deals, inbox and notifications, with push alerts on Android and iOS.

## Configuration

Every value comes from `--dart-define`, so no secret is committed to the repository.

| Define | Default | Purpose |
| --- | --- | --- |
| `API_BASE_URL` | `http://localhost:8000/api` | Backend root, including `/api`. Paths in the app start with `/v1/`. |
| `PUSH_ENABLED` | `false` | Turns push registration on. Needs the four Firebase values below. |
| `FIREBASE_PROJECT_ID` | empty | Firebase project of the workspace's push sender. |
| `FIREBASE_API_KEY` | empty | Web API key from the Firebase project settings. |
| `FIREBASE_APP_ID` | empty | App id of this platform's Firebase app. |
| `FIREBASE_MESSAGING_SENDER_ID` | empty | Sender id from Cloud Messaging settings. |

Push stays off unless `PUSH_ENABLED=true` and all four Firebase values are set. With push off, the notifications
screen says push is not set up and the unread feed still works.

## Run locally

```powershell
flutter pub get
flutter run -d chrome --dart-define=API_BASE_URL=http://localhost:8000/api
```

Start the backend first with `CRM_MODULE_ENABLED=true` and `MESSAGING_MODULE_ENABLED=true`. The leads, deals and
inbox screens need those modules.

## Push notifications

Backend (`backend/.env`):

- `FCM_PROJECT_ID`: the Firebase project id.
- `FCM_SERVICE_ACCOUNT_FILE`: path to the service account JSON. Keep the file out of the repository.

Firebase project:

- Enable Cloud Messaging.
- Android: add the Android app and place its `google-services.json` in `android/app/`.
- iOS: add the iOS app, place its `GoogleService-Info.plist` in `ios/Runner/`, and upload an APNs auth key under
  Project settings, Cloud Messaging.

The Dart side initialises Firebase from the four dart-defines. The native Gradle and Xcode projects still need
the platform files above, from the same Firebase project.

Build with push on:

```powershell
flutter run -d <device> --dart-define=PUSH_ENABLED=true --dart-define=FIREBASE_PROJECT_ID=<id> --dart-define=FIREBASE_API_KEY=<key> --dart-define=FIREBASE_APP_ID=<app-id> --dart-define=FIREBASE_MESSAGING_SENDER_ID=<sender-id> --dart-define=API_BASE_URL=<url>
```

## Offline reads

Lists and detail screens are saved on the device (Hive box `voicedesk_read_cache`). When the server cannot be
reached, the last saved copy is shown with an offline banner. A server refusal is never hidden behind a saved copy.
Writes are not queued while offline; they fail with a message and nothing is sent later. Signing out clears the
saved copies and this device's push registration.

## Tests and checks

```powershell
flutter analyze
flutter test --coverage
flutter test integration_test
```

`flutter test --coverage` writes `coverage/lcov.info`. Every changed file in `lib/` is held to 90% line coverage.
`lib/features/notifications/data/firebase_push_gateway.dart` is covered too: its tests replace the Firebase core
platform with a fake and answer the messaging channel with canned responses, so no device or Firebase project is
needed. Run the coverage suite with `flutter test --coverage -j 1`: on the development machine the default parallel
run with coverage stopped making progress twice, while the one-file-at-a-time run completed.

## Platform folders

This repository does not commit the Android, iOS or web runner folders. Generate them once from this directory:

```powershell
flutter create --platforms=android,ios,web --project-name voicedesk_mobile .
```

The command adds a template `test/widget_test.dart` that does not match this app. Delete that file. The command
leaves `lib/`, `integration_test/` and `pubspec.yaml` unchanged. It may rewrite `pubspec.lock`; review that diff
before committing it.

## Known gaps

- Contacts and Appointments are placeholder screens from the base app. Profile, Security and Language are not
  yet implemented.
- Only inbound-message pushes are sent. Call-event pushes are not wired.
- Recording playback is not included.
- Offline writes are not queued.
