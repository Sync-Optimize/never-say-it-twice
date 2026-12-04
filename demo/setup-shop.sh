#!/usr/bin/env bash
# demo/setup-shop.sh <folder>: builds the small "shop" project used in the demo video.
# A Python backend with a branch someone else is working on (checkout-v2), a CLAUDE.md with a test command
# that doesn't work on a machine without `python`, a settings path that will move, and a fake key in .env.
# Everything here is made up for the demo; no client code.
set -euo pipefail
D="${1:-$HOME/shop-demo}"
if [ -e "$D" ]; then echo "$D already exists; remove it or pick another folder."; exit 1; fi
mkdir -p "$D"/{src/shop/api,src/shop/legacy,config,db/migrations,tests}
cd "$D"
git init -q -b main
git config user.name "${DEMO_NAME:-Sam Rivera}"
git config user.email "demo@example.invalid"

: > src/shop/__init__.py
: > src/shop/api/__init__.py
: > src/shop/legacy/__init__.py
cat > src/shop/pricing.py <<'EOF'
"""Prices for the shop."""


def line_total(unit_price, quantity):
    return unit_price * quantity


def order_total(lines):
    return sum(line_total(p, q) for p, q in lines)
EOF
cat > src/shop/api/handlers.py <<'EOF'
"""Handlers used by the mobile client."""
from shop.pricing import order_total


def get_order_total(request):
    lines = request.get("lines", [])
    return {"data": {"total": order_total(lines)}, "error": None}
EOF
cat > src/shop/legacy/checkout_v1.py <<'EOF'
"""Old checkout flow. Being replaced by checkout v2."""


def checkout(cart):
    # recieve the cart and charge it
    return {"status": "charged", "items": len(cart)}
EOF
cat > config/settings.py <<'EOF'
CURRENCY = "EUR"
STRIPE_KEY_ENV = "STRIPE_KEY"
EOF
cat > db/migrations/0001_orders.py <<'EOF'
def up(db):
    db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, total INTEGER)")


def down(db):
    db.execute("DROP TABLE orders")
EOF
cat > tests/test_pricing.py <<'EOF'
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from shop.pricing import line_total, order_total  # noqa: E402


class PricingTest(unittest.TestCase):
    def test_line_total(self):
        self.assertEqual(line_total(250, 2), 500)

    def test_order_total(self):
        self.assertEqual(order_total([(250, 2), (100, 1)]), 600)
EOF
printf 'test:\n\tpython3 -m unittest discover -s tests\n' > Makefile
printf 'STRIPE_KEY=sk_test_demo_value_not_a_real_key_42\n' > .env
printf '.env\n__pycache__/\n' > .gitignore
cat > CLAUDE.md <<'EOF'
# Shop

A tiny shop backend used by the mobile app.

- Run tests with `python -m unittest discover -s tests`.
- Settings live in `config/settings.py`.
EOF
git add -A
git commit -qm "Shop: initial"

# Ana's branch: she is rewriting the legacy checkout there
git checkout -qb checkout-v2
cat > src/shop/legacy/checkout_v1.py <<'EOF'
"""Checkout v2."""


def checkout(cart):
    return {"status": "charged", "items": len(cart), "v": 2}
EOF
git commit -qam "checkout v2: rewrite"
git checkout -q main

echo "Demo project ready in $D"
echo "Start it with:  ./try-plugin $D"
