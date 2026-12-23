# Build FRIDAY without installing Xcode locally

The local Command Line Tools SDK on the current machine has a missing IOKit header, so local Swift typechecking/building cannot be trusted until that SDK is repaired. This workflow builds on a GitHub-hosted macOS runner with Xcode already installed; it does not require the Xcode IDE or SDK download on the development Mac.

## One-time setup

1. Create a **private** GitHub repository for this project.
2. From the project root, commit and push the source, including `.github/workflows/macos-build.yml` and the corrected `project.yml`.
3. On GitHub, open **Actions → FRIDAY macOS build → Run workflow** (or push to `main`).
4. Wait for the job to finish. Download the `FRIDAY-macOS-app` artifact and unzip `FRIDAY-macOS.zip`.
5. Open `FRIDAY.app` on the Mac. For an unsigned/ad-hoc local build, macOS may block the first launch; use Finder's Open flow and grant the requested privacy permissions only after confirming the app is the build you intended.

## What this proves

A green job proves Xcode compiled and packaged the app and that the Python engine package was included at `Contents/Resources/friday_engine`. It does **not** prove microphone, speech recognition, Screen Recording, Accessibility, Ollama, or desktop automation works on the user's Mac. Those require local runtime checks.
