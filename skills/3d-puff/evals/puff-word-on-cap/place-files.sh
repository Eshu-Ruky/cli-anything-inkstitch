#!/usr/bin/env bash
set -eu
here="$(dirname "$0")"
cp -R "$here/files/." .
# The font is OFL and already in the repository; don't duplicate 690 KB here.
cp "$here/../../../../tests/fixtures/fonts/Lato-Black.ttf" .
