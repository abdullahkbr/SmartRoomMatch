"""Set opening stock quantities."""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

from app.db.models import Product
from app.db.session import SessionLocal


def show(db) -> None:
    products = db.query(Product).order_by(Product.subcategory, Product.name).all()
    by_type: dict[str, list[Product]] = {}
    for p in products:
        by_type.setdefault(p.subcategory or "—", []).append(p)

    print(f"{len(products)} products\n")
    for subcategory, items in sorted(by_type.items()):
        units = sum(int(p.stock or 0) for p in items)
        zeros = sum(1 for p in items if int(p.stock or 0) == 0)
        flag = "  <- none in stock" if zeros == len(items) else ""
        print(f"  {subcategory:<18} {len(items):>3} products  {units:>5} units"
              f"  {zeros:>3} at zero{flag}")
    total = sum(int(p.stock or 0) for p in products)
    at_zero = sum(1 for p in products if int(p.stock or 0) == 0)
    print(f"\n  {'TOTAL':<18} {len(products):>3} products  {total:>5} units  {at_zero:>3} at zero")


def apply(db, changes: dict[int, int], *, assume_yes: bool) -> None:
    """`changes` maps product id to its new quantity."""
    if not changes:
        print("Nothing to change.")
        return

    products = {p.id: p for p in db.query(Product).filter(Product.id.in_(changes)).all()}
    rows = []
    for pid, qty in changes.items():
        product = products.get(pid)
        if product is None:
            print(f"  ! product {pid} not found — skipped")
            continue
        before = int(product.stock or 0)
        if before != qty:
            rows.append((product, before, qty))

    if not rows:
        print("Every product already has the quantity you asked for.")
        return

    print(f"\n{len(rows)} product(s) will change:\n")
    for product, before, after in rows[:40]:
        print(f"  #{product.id:<4} {product.name[:44]:<46} {before:>4} -> {after}")
    if len(rows) > 40:
        print(f"  … and {len(rows) - 40} more")

    if not assume_yes:
        reply = input("\nApply these changes? [y/N] ").strip().lower()
        if reply != "y":
            print("Cancelled — nothing written.")
            return

    for product, _before, after in rows:
        product.stock = after
    db.commit()
    print(f"\nUpdated {len(rows)} product(s).")


def main() -> int:
    ap = argparse.ArgumentParser(description="Set opening stock quantities.")
    ap.add_argument("--show", action="store_true", help="print current stock and exit")
    ap.add_argument("--all", type=int, metavar="N", help="set every product to N")
    ap.add_argument("--missing", type=int, metavar="N",
                    help="set only products currently at 0 to N")
    ap.add_argument("--type", action="append", default=[], metavar="SUBCATEGORY=N",
                    help="set one furniture type, repeatable")
    ap.add_argument("--id", action="append", default=[], metavar="ID=N",
                    help="set one product by id, repeatable")
    ap.add_argument("--csv", metavar="FILE",
                    help="CSV with product_id,quantity or name,quantity")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        if args.show or not any([args.all is not None, args.missing is not None,
                                 args.type, args.id, args.csv]):
            show(db)
            return 0

        changes: dict[int, int] = {}
        products = db.query(Product).all()

        if args.all is not None:
            changes.update({p.id: max(0, args.all) for p in products})

        if args.missing is not None:
            changes.update({p.id: max(0, args.missing)
                            for p in products if int(p.stock or 0) == 0})

        for pair in args.type:
            subcategory, _, value = pair.partition("=")
            qty = max(0, int(value))
            matched = [p for p in products if (p.subcategory or "") == subcategory.strip()]
            if not matched:
                print(f"  ! no products of type '{subcategory}'")
            changes.update({p.id: qty for p in matched})

        for pair in args.id:
            pid, _, value = pair.partition("=")
            changes[int(pid)] = max(0, int(value))

        if args.csv:
            path = Path(args.csv)
            if not path.exists():
                print(f"CSV not found: {path}")
                return 1
            by_name = {p.name.strip().lower(): p.id for p in products}
            with path.open(newline="", encoding="utf-8") as fh:
                for row in csv.reader(fh):
                    if len(row) < 2 or not row[0].strip():
                        continue
                    key, value = row[0].strip(), row[1].strip()
                    if not value.lstrip("-").isdigit():
                        continue          # header line
                    qty = max(0, int(value))
                    if key.isdigit():
                        changes[int(key)] = qty
                    elif key.lower() in by_name:
                        changes[by_name[key.lower()]] = qty
                    else:
                        print(f"  ! no product named '{key}' — skipped")

        apply(db, changes, assume_yes=args.yes)
        print()
        show(db)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
