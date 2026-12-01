import ast
import json
from pathlib import Path
import unittest
from decimal import Decimal
from datetime import date

from app.taxes import calculate_tax


ROOT = Path(__file__).resolve().parents[1]


class FinalReleaseContractTests(unittest.TestCase):
    def test_python_source_compiles(self):
        paths = [p for p in ROOT.rglob("*.py") if ".testdeps" not in p.parts]
        self.assertGreater(len(paths), 70)
        for path in paths:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    def test_release_versions_and_latest_migration_are_packaged(self):
        manifest = json.loads((ROOT / "release-manifest.json").read_text(encoding="utf-8"))
        version = manifest["release_version"]
        self.assertIn(version, (ROOT / "app/release.py").read_text(encoding="utf-8"))
        self.assertIn(version.replace(".", "-"), (ROOT / "app/web/static/pos-sw.js").read_text(encoding="utf-8"))
        builder = (ROOT / "build_release.py").read_text(encoding="utf-8")
        self.assertIn("0050_delivery_fulfillment_cod.py", builder)
        self.assertIn("0051_restaurant_line_discounts.py", builder)

    def test_delivery_schema_and_custody_are_migrated(self):
        migration = (ROOT / "migrations/versions/0050_delivery_fulfillment_cod.py").read_text(encoding="utf-8")
        self.assertIn('down_revision="0049_waiter_delivery_orders"', migration)
        for token in ("online_delivery_zones", "fulfillment_status", "payment_status", "online_rider_cash_events"):
            self.assertIn(token, migration)
        line_discount = (ROOT / "migrations/versions/0051_restaurant_line_discounts.py").read_text(encoding="utf-8")
        self.assertIn('down_revision="0050_delivery_fulfillment_cod"', line_discount)
        self.assertIn("discount_amount", line_discount)

    def test_cod_is_not_cashier_drawer_cash_until_handover(self):
        source = (ROOT / "app/connected_restaurant.py").read_text(encoding="utf-8")
        collect = source[source.index("def collect_delivery_cod"):source.index("def handover_rider_cash")]
        handover = source[source.index("def handover_rider_cash"):source.index("def settle_dine_order")]
        self.assertNotIn("CloudDrawerMovement(", collect)
        self.assertIn('category="RIDER_CASH"', collect)
        self.assertIn("CloudDrawerMovement(", handover)
        self.assertIn('movement_kind="RIDER_CASH_HANDOVER"', handover)
        self.assertIn("with_for_update()", handover)
        self.assertNotIn("func.sum(OnlineRiderCashEvent.amount),0)).where(OnlineRiderCashEvent.company_id==g.web_user.company_id,OnlineRiderCashEvent.rider_user_id==rider.id).with_for_update()", handover)

    def test_delivery_ui_receipt_and_customer_contracts(self):
        delivery = (ROOT / "app/web/templates/delivery_orders.html").read_text(encoding="utf-8")
        pos = (ROOT / "app/web/templates/pos.html").read_text(encoding="utf-8")
        receipt = (ROOT / "app/web/templates/sale_receipt.html").read_text(encoding="utf-8")
        self.assertIn("current_user.role=='RIDER'", delivery)
        self.assertIn("data-phone-key", pos)
        self.assertIn("quick-customer-email", pos)
        self.assertIn("Delivery charge", receipt)
        self.assertIn("Outstanding receivable", receipt)
        for label in ("Dine-in", "Walk-in", "Takeaway", "Pickup", "Delivery"):
            self.assertIn(label, pos)
        self.assertNotIn("Line Item Discount", pos)

    def test_release_has_no_environment_secrets(self):
        for name in (".env", "*.db", "*.sqlite", "*.backup", "*.key", "*.pem"):
            self.assertFalse(any(ROOT.glob(name)), f"unsafe release-root artifact: {name}")
        example = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("REPLACE_AT_DEPLOYMENT", example)
        self.assertNotIn("postgresql://postgres:", example.lower())

    def test_configured_tax_is_precise_scoped_and_supports_inclusive_prices(self):
        base={"tax_enabled":True,"tax_name":"GST","tax_rate":"15","tax_order_types":"WALK_IN,DELIVERY","tax_branch_ids":"2","tax_effective_from":"2026-01-01","tax_effective_to":"2026-12-31"}
        tax,total,_=calculate_tax(base,Decimal("100.00"),"WALK_IN",2,date(2026,10,14))
        self.assertEqual((tax,total),(Decimal("15.00"),Decimal("115.00")))
        tax,total,_=calculate_tax(base,Decimal("100.00"),"DINE_IN",2,date(2026,10,14))
        self.assertEqual((tax,total),(Decimal("0.00"),Decimal("100.00")))
        inclusive=dict(base,tax_inclusive=True)
        tax,total,_=calculate_tax(inclusive,Decimal("115.00"),"DELIVERY",2,date(2026,10,14))
        self.assertEqual((tax,total),(Decimal("15.00"),Decimal("115.00")))


if __name__ == "__main__":
    unittest.main()
