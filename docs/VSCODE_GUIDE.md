# Working on FRIDAY in VS Code

You can edit, test and run FRIDAY from VS Code. You do not need to open the Xcode IDE. Some steps
still need Xcode.app installed, because `xcodebuild` ships with it. Command Line Tools are not enough.

## 1. One-time setup

1. Install Homebrew, then the tools:
   ```sh
   brew install xcodegen python@3.12
   brew install --cask visual-studio-code
   ```
   Also install full Xcode.app from the App Store, open it once to accept the licence, then run:
   ```sh
   sudo xcode-select -s /Applications/Xcode.app/Contents/Developer
   ```
2. Open the project: `File › Open Folder…` and choose the folder that contains `Makefile`.
3. Accept the recommended extensions when VS Code asks (`.vscode/extensions.json`):
   - Python and Pylance (engine code and tests)
   - Swift (syntax highlighting for `app/FRIDAY`). This extension does not compile Swift.
4. Create the project virtual environment in the VS Code terminal (`Terminal › New Terminal`):
   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -r engine/requirements-dev.txt
   .venv/bin/pip install tree-sitter tree-sitter-swift
   ```
   The last line is only for the Swift syntax check. The core engine needs no packages.
5. Pick the interpreter: `Cmd+Shift+P` › "Python: Select Interpreter" › `.venv/bin/python`.
   `.vscode/settings.json` already points there.

## 2. Running things

Use `Cmd+Shift+P` › "Tasks: Run Task", or the Terminal. These are the tasks in `.vscode/tasks.json`:

| Task | What it does | Needs |
|---|---|---|
| FRIDAY: check (engine tests + project) | Runs the engine tests and the layout and wiring check. **Default test task** | any OS, Python 3.11+ |
| FRIDAY: engine tests | Runs the engine test suite | any OS |
| FRIDAY: project check | Checks the layout, Swift to engine wiring, stale paths, Python 3.9 syntax | any OS |
| FRIDAY: Swift typecheck (macOS) | `swiftc -typecheck` over the Swift sources | macOS with Command Line Tools |
| FRIDAY: generate Xcode project (macOS) | Runs XcodeGen to create `FRIDAY.xcodeproj` | macOS, xcodegen |
| FRIDAY: build app (macOS) | `xcodebuild` to create `build/…/FRIDAY.app`. **Default build task** (`Cmd+Shift+B`) | macOS, full Xcode.app |
| FRIDAY: run app (macOS) | Builds, then opens FRIDAY.app | macOS |
| FRIDAY: clean | Removes build output and the generated project | any OS |

The same commands work in any terminal from the project folder: `make check`, `make build`, `make run`.
Run `make help` to list them.

## 3. Testing in the editor

With the Python extension, the Testing view (flask icon) lists the engine tests. They run from the
`engine` folder (`python.testing.cwd` in settings), so imports resolve the same way as `make test-engine`.

Expected result on the tested setup: 232 passed, 4 skipped.

## 4. Editing the Swift code

- Sources are in `app/FRIDAY`, grouped by folder. Add new files there. XcodeGen picks them up on the
  next `make generate`. Do not edit the generated `FRIDAY.xcodeproj` by hand, because it is recreated.
- Change the project settings in `project.yml`, then run `make generate`.
- Keep one concern per file. The project check rejects any Swift file over 900 lines.
- Before a Mac build, run `make typecheck` (Command Line Tools) and `make syntax-check` for a faster
  check of the Swift source.

## 5. Common problems

- **Engine tests can't import `friday_engine`**: run them with the Testing view or `make test-engine`,
  not by running a file from another folder.
- **`make build` says xcodebuild is missing or fails with "requires Xcode"**: Xcode.app is not selected.
  Run the `xcode-select` command in step 1.
- **`make generate` says xcodegen is not found**: run `brew install xcodegen`.
- **`make syntax-check` fails with a missing module**: install the parser into `.venv` (step 4).
- **The build succeeds but the engine doesn't start**: see the Troubleshooting section of `README.md`.
