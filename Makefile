# FRIDAY build, test and run targets. Run everything from the VS Code terminal (see docs/VSCODE_GUIDE.md).
# Targets that need macOS tools say so. Everything else runs on any system with Python 3.11+.

PY_RESOLVED := $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)
PY ?= $(PY_RESOLVED)   # prefers the project .venv when it exists
VENV_PY ?= .venv/bin/python   # needs: python3 -m venv .venv && .venv/bin/pip install tree-sitter tree-sitter-swift
SCHEME := FRIDAY
DERIVED := build
APP_BUNDLE := $(DERIVED)/Build/Products/Debug/FRIDAY.app
SWIFT_SRC := $(shell find app/FRIDAY -name '*.swift')

.PHONY: help check test-engine project-check syntax-check typecheck generate build run clean

help:
	@echo "FRIDAY targets:"
	@echo "  make check          engine tests + project consistency check + Swift syntax (any OS)"
	@echo "  make test-engine    Python engine tests (any OS)"
	@echo "  make project-check  paths, stale references, Python 3.9 syntax (any OS)"
	@echo "  make syntax-check   Swift syntax parse, needs: .venv with tree-sitter-swift (any OS)"
	@echo "  make typecheck      Swift type check with Command Line Tools (macOS)"
	@echo "  make generate       create FRIDAY.xcodeproj from project.yml (macOS, needs xcodegen)"
	@echo "  make build          build FRIDAY.app with xcodebuild (macOS, needs full Xcode.app)"
	@echo "  make run            build, then open FRIDAY.app (macOS)"
	@echo "  make clean          remove build output and the generated project (any OS)"

check: test-engine project-check

test-engine:
	cd engine && $(PY) -m pytest -q

project-check:
	$(PY) tools/check_project.py

syntax-check:
	$(VENV_PY) tools/swift_syntax_check.py app/FRIDAY

typecheck:
	xcrun --sdk macosx swiftc -typecheck -parse-as-library $(SWIFT_SRC)

generate:
	xcodegen generate

build: generate
	xcodebuild -project FRIDAY.xcodeproj -scheme $(SCHEME) -configuration Debug \
		-destination 'platform=macOS' -derivedDataPath $(DERIVED) build

run: build
	open $(APP_BUNDLE)

clean:
	rm -rf $(DERIVED) FRIDAY.xcodeproj
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
