#!/bin/bash
# Reference solution (oracle): applies the reviewed patch to click at the pinned commit.
set -euo pipefail
cd /app
git apply /solution/solution.patch
echo "applied solution.patch"
