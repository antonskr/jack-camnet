#!/bin/sh
# Cross-compile the native stage for camera architectures with zig.
# zig is installed from pypi: python3 -m pip install --user ziglang
set -e
cd "$(dirname "$0")/.."
ZIG=${ZIG:-$(python3 -c "import ziglang,os;print(os.path.join(os.path.dirname(ziglang.__file__),'zig'))")}
mkdir -p dist
for target in mipsel-linux-musleabi mips-linux-musleabi arm-linux-musleabi \
              arm-linux-musleabihf aarch64-linux-musl; do
  arch=$(echo "$target" | cut -d- -f1)
  echo "build $arch"
  "$ZIG" cc -Os -static -s -target "$target" -o "dist/agent-$arch" worm/native/agent.c
done
"$ZIG" cc -Os -s -o dist/agent-macos worm/native/agent.c
ls -lh dist
