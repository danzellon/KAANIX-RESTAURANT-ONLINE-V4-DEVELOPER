"""Restaurant role defaults and per-user tri-state permission evaluation."""
from functools import wraps

ROLE_LABELS={"OWNER":"Owner","ADMIN":"Administrator","MANAGER":"Manager","CASHIER":"Cashier","WAITER":"Waiter","RIDER":"Rider","KITCHEN":"Kitchen Staff","ACCOUNTANT":"Accountant","INVENTORY":"Inventory Staff","VIEWER":"Read-only (legacy)"}

GROUPS=[
 ("Dashboard",[("dashboard.view","View dashboard")]),
 ("Restaurant POS",[("pos.view","Open POS"),("pos.checkout","Complete checkout"),("pos.discount","Apply discounts"),("pos.comp","Authorize complimentary items"),("pos.payment_methods","Use payment methods")]),
 ("Dine-In / Tables",[("dine.view","View tables and orders"),("dine.edit","Create and edit orders"),("dine.assign","Assign tables and waiters"),("dine.settle","Settle bills"),("dine.cancel","Cancel placed items")]),
 ("Delivery",[("delivery.view","View delivery assignments"),("delivery.edit","Create and edit delivery orders"),("delivery.assign","Assign delivery riders"),("delivery.settle","Settle delivery payments"),("delivery.fulfill","Update delivery fulfillment"),("delivery.collect","Record rider COD collection"),("delivery.handover","Receive rider cash"),("delivery.manage","Manage riders and delivery zones")]),
 ("Kitchen",[("kds.view","View Kitchen KDS"),("kds.update","Start/ready tickets"),("kds.print","Print KOT"),("kds.reprint","Reprint KOT")]),
 ("Sales",[("sales.view","View sales and receipts"),("sales.print","Print receipts"),("sales.return","Create returns/refunds"),("sales.approve","Approve protected sales actions")]),
 ("POS Sessions",[("sessions.view","View POS sessions"),("sessions.manage","Open/close sessions and cash drawer")]),
 ("Products & Stock",[("products.view","View products/categories"),("products.edit","Create/edit products and categories"),("products.cost","View cost prices"),("stock.adjust","Adjust/damage stock"),("stock.transfer","Transfer stock")]),
 ("Kitchen Inventory",[("recipes.view","View recipes/BOM"),("recipes.edit","Edit recipes/BOM"),("production.view","View production/wastage"),("production.post","Post production/wastage")]),
 ("Purchases & Vendors",[("purchases.view","View purchases/vendors"),("purchases.edit","Create/edit purchases"),("purchases.post","Post/return purchases"),("vendors.pay","Record vendor payments")]),
 ("Customers",[("customers.view","View customers"),("customers.edit","Create/edit customers"),("customers.credit","View customer credit"),("customers.pay","Record customer payments")]),
 ("Expenses",[("expenses.view","View expenses"),("expenses.edit","Create/edit expenses")]),
 ("Reports",[("reports.view","View reports"),("reports.export","Export reports")]),
 ("Administration",[("branches.manage","Manage branches"),("users.manage","Manage users and permissions"),("activity.view","View activity logs"),("settings.manage","Manage settings"),("migration.manage","Run data imports")]),
]
ALL_PERMISSIONS={key for _,rows in GROUPS for key,_ in rows}
def _set(*values):return set(values)
ROLE_DEFAULTS={
 "OWNER":set(ALL_PERMISSIONS),"ADMIN":set(ALL_PERMISSIONS),
 "MANAGER":ALL_PERMISSIONS-_set("users.manage","branches.manage","migration.manage"),
 "CASHIER":_set("dashboard.view","pos.view","pos.checkout","pos.payment_methods","dine.view","dine.edit","dine.assign","dine.settle","delivery.view","delivery.edit","delivery.assign","delivery.settle","delivery.fulfill","delivery.handover","sales.view","sales.print","sessions.view","sessions.manage","customers.view","customers.edit"),
 "WAITER":_set("dashboard.view","dine.view","dine.edit","dine.assign","kds.view","sales.print","customers.view"),
 "RIDER":_set("dashboard.view","delivery.view","delivery.fulfill","delivery.collect"),
 "KITCHEN":_set("dashboard.view","kds.view","kds.update","kds.print","kds.reprint","recipes.view","production.view"),
 "ACCOUNTANT":_set("dashboard.view","sales.view","customers.view","customers.credit","customers.pay","purchases.view","vendors.pay","expenses.view","expenses.edit","reports.view","reports.export","sessions.view"),
 "INVENTORY":_set("dashboard.view","products.view","products.edit","products.cost","stock.adjust","stock.transfer","recipes.view","recipes.edit","production.view","production.post","purchases.view","purchases.edit","purchases.post"),
 "VIEWER":_set("dashboard.view","sales.view","products.view","customers.view","purchases.view","reports.view"),
}

def has_permission(user,key):
 if not user or key not in ALL_PERMISSIONS:return False
 if user.role=="OWNER":return True
 override=(getattr(user,"permission_overrides",None) or {}).get(key,"DEFAULT")
 if override=="ALLOW":return True
 if override=="DENY":return False
 return key in ROLE_DEFAULTS.get(user.role,set())

def permission_required(key,login_required):
 def decorator(view):
  @wraps(view)
  @login_required
  def wrapped(*args,**kwargs):
   from flask import abort,g
   if not has_permission(g.web_user,key):abort(403)
   return view(*args,**kwargs)
  return wrapped
 return decorator

ENDPOINT_PERMISSIONS={
 "dashboard":"dashboard.view","business_dashboard":"dashboard.view","pos_page":"pos.view","create_sale":"pos.checkout","pos_waiters":"dine.assign",
 "pos_lock":"pos.view","pos_lock_page":"pos.view","pos_unlock":"pos.view",
 "dine_in_page":"dine.view","dine_order_page":"dine.view","connected_kds_page":"kds.view","connected_kds_snapshot":"kds.view","print_kitchen_ticket":"kds.print",
 "delivery_page":"delivery.view","open_delivery_order":"delivery.edit","assign_delivery_rider":"delivery.assign","delivery_order_page":"delivery.view","create_delivery_zone":"delivery.manage","transition_delivery":"delivery.fulfill","collect_delivery_cod":"delivery.collect","handover_rider_cash":"delivery.handover",
 "sales_page":"sales.view","sale_detail":"sales.view","sale_receipt":"sales.print","refund_receipt":"sales.print","refund_page":"sales.return",
 "users_page":"users.manage","create_user":"users.manage","edit_user":"users.manage","toggle_user":"users.manage","reset_password":"users.manage","user_permissions":"users.manage","reset_user_permissions":"users.manage",
 "branches_admin":"branches.manage","branch_edit":"branches.manage","branch_toggle":"branches.manage","activity_admin":"activity.view","migration_center":"migration.manage",
 "settings_index":"settings.manage","settings_section":"settings.manage","payment_methods_admin":"settings.manage","system_info":"settings.manage",
 "products_page":"products.view","product_detail":"products.view","categories_page":"products.view","product_image":"products.view","product_barcode_svg":"products.view","pos_products":"products.view","pos_barcode":"products.view",
 "product_create":"products.edit","product_edit":"products.edit","product_toggle":"products.edit","category_quick_create":"products.edit","category_edit":"products.edit","category_toggle":"products.edit","barcode_labels":"products.edit","product_import":"products.edit","product_import_template":"products.edit","product_export":"reports.export",
 "stock_page":"products.view","stock_history":"products.view","restaurant_stock_history":"products.view","inventory_audit_page":"products.view","warehouse_stock_api":"products.view","create_warehouse":"products.edit","create_uom":"products.edit","stock_adjust":"stock.adjust","stock_adjustment":"stock.adjust","transfer":"stock.transfer",
 "restaurant_operations_page":"production.view","save_recipe":"recipes.edit","production":"production.post","wastage":"production.post","operations_report":"production.view",
 "purchases_page":"purchases.view","purchase_detail":"purchases.view","purchase_detail_v4":"purchases.view","purchase_report":"purchases.view","vendors_page":"purchases.view","vendor_detail":"purchases.view","vendor_statement":"purchases.view","outstanding_vendors":"purchases.view","purchase_product_search":"purchases.view","purchase_vendor_search":"purchases.view",
 "purchase_create":"purchases.edit","purchase_edit_v4":"purchases.edit","purchase_post":"purchases.post","purchase_return":"purchases.post","vendor_create":"purchases.edit","vendor_edit":"purchases.edit","vendor_toggle":"purchases.edit","vendor_payment":"vendors.pay","vendor_payment_reverse":"vendors.pay","vendor_statement_csv":"reports.export",
 "customers_page":"customers.view","customer_detail":"customers.view","customer_statement":"customers.credit","outstanding_customers":"customers.credit","customer_udhar_report":"customers.credit","pos_customers":"customers.view","customer_create":"customers.edit","customer_edit":"customers.edit","customer_toggle":"customers.edit","pos_customer_create":"customers.edit","customer_payment":"customers.pay","customer_payment_reverse":"customers.pay","customer_statement_csv":"reports.export",
 "expenses_page":"expenses.view","expense_report":"expenses.view","reports_index":"reports.view","sales_report":"reports.view","profit_report":"reports.view","stock_report":"reports.view","payment_report":"reports.view","top_customers_report":"reports.view","top_items_report":"reports.view","vendor_payables_report":"reports.view",
 "pos_session_page":"sessions.view","terminals_admin":"settings.manage","terminal_change":"settings.manage","devices_page":"settings.manage","events_page":"activity.view","backups_admin":"settings.manage","business_logo":"settings.manage",
 "open_dine_order":"dine.edit","open_service_order":"pos.checkout","restaurant_order_context":"pos.view","add_dine_line":"dine.edit","place_dine_order":"dine.edit","create_floor":"branches.manage","create_table":"dine.edit","pos_tables":"dine.view","settle_dine_order":"dine.settle","cancel_dine_line":"dine.cancel","transition_kds":"kds.update","connected_refund":"sales.return","connected_refund_page":"sales.return","connected_refund_source":"sales.return","sale_return":"sales.return",
 "assign_dine_waiter":"dine.assign",
 "migration_apply":"migration.manage","migration_preview":"migration.manage","migration_template":"migration.manage","migration_errors":"migration.manage",
}
