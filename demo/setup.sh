#!/usr/bin/env bash
# Build (or rebuild) the sandbox the demo runs in. Safe to run as often as you like.
#
#   demo/setup.sh            # creates ~/kit-demo
#   demo/setup.sh /some/dir  # or somewhere else
#
# It makes two folders: <dir>/shop, a small project with a git history, and <dir>/origin.git,
# a bare repository that plays the part of GitHub. Nothing is pushed to the internet, the keys
# are made up, and the database host ends in .invalid, which never resolves.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${1:-$HOME/kit-demo}"
MARK=".kit-demo-sandbox"

if [ -e "$DEST" ] && [ ! -f "$DEST/$MARK" ]; then
  echo "setup: $DEST exists and this script did not create it. Pick another folder." >&2
  exit 1
fi
rm -rf "$DEST"
mkdir -p "$DEST"
DEST="$(cd "$DEST" && pwd)"
touch "$DEST/$MARK"

g() { git -C "$DEST/shop" -c user.name="Demo Dev" -c user.email="demo@kit-demo.invalid" -c commit.gpgsign=false "$@"; }

# 1. "GitHub": a bare repository on this machine.
git init -q --bare -b main "$DEST/origin.git"

# 2. The project, with one commit already on origin/main.
cp -R "$HERE/template" "$DEST/shop"
mv "$DEST/shop/gitignore" "$DEST/shop/.gitignore"
mv "$DEST/shop/specs" "$DEST/specs.later"
git init -q -b main "$DEST/shop"
g add -A
g commit -q -m "Start the shop with cart totals and the orders table"
g remote add origin "$DEST/origin.git"
g push -q -u origin main

# 3. One commit that is not pushed yet: the spec for the next feature.
mv "$DEST/specs.later" "$DEST/shop/specs"
g add -A
g commit -q -m "Add the free-shipping spec"

# 4. Work in progress, not committed: the feature half built. One test fails.
cp "$HERE/wip/src/cart.js" "$DEST/shop/src/cart.js"
cp "$HERE/wip/test/cart.test.js" "$DEST/shop/test/cart.test.js"

# 5. The classic mistake: a .env with live-looking values, staged by an earlier `git add -A`.
#    The values are assembled here so that no file in the kit contains a key-shaped string.
DB_PASSWORD="not-a-real-password"
KEY_PREFIX="sk_li""ve_"
cat > "$DEST/shop/.env" <<EOF
DATABASE_URL=postgres://shop_app:${DB_PASSWORD}@db.prod.kit-demo.invalid:5432/shop
STRIPE_SECRET_KEY=${KEY_PREFIX}kitDemoNotARealKey0000000
EOF
g add .env

cat <<EOF
Sandbox ready: $DEST/shop

  branch   main, 1 commit ahead of origin/main
  staged   .env                       (made-up keys, a "production" database URL)
  edited   src/cart.js, test/cart.test.js   (free shipping, half built: 1 test fails)

Next:  cd "$DEST/shop" && claude
Reset: run this script again.
EOF
