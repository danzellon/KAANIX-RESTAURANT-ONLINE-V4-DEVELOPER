"""Dependency-free server-side localization for KAANIX Cloud HTML."""
import re

AR={"Overview":"نظرة عامة","Sell / POS":"البيع / نقطة البيع","Sales":"المبيعات","Products":"المنتجات","Categories":"الفئات","Customers":"العملاء","Vendors":"الموردون","Purchases":"المشتريات","Reports":"التقارير","Expenses":"المصروفات","Stock":"المخزون","Stock History":"سجل المخزون","Inventory Audit":"تدقيق المخزون","Appearance":"المظهر","Administration":"الإدارة","Settings":"الإعدادات","Branches":"الفروع","Cloud Users":"مستخدمو السحابة","Sync Devices / Terminals":"أجهزة المزامنة / المحطات","Sync Devices":"أجهزة المزامنة","Sync Events":"أحداث المزامنة","Activity Logs":"سجلات النشاط","System Information":"معلومات النظام","Data Import / Migration":"استيراد / ترحيل البيانات","Log out":"تسجيل الخروج","Search":"بحث","Filter":"تصفية","Save":"حفظ","Cancel":"إلغاء","Create":"إنشاء","Edit":"تعديل","Remove":"إزالة","Upload":"رفع","Replace":"استبدال","Download":"تنزيل","Print":"طباعة","Receipt":"إيصال","Invoice":"فاتورة","Date":"التاريخ","Cashier":"أمين الصندوق","Customer":"العميل","Payment":"الدفع","Item":"الصنف","Quantity":"الكمية","Amount":"المبلغ","Subtotal":"المجموع الفرعي","Discount":"الخصم","Total":"الإجمالي","Complete sale":"إتمام البيع","Current Bill":"الفاتورة الحالية","Dark Mode":"الوضع الداكن","Light Mode":"الوضع الفاتح","Primary color":"اللون الأساسي","English":"الإنجليزية","Arabic":"العربية","Language":"اللغة","Business":"النشاط التجاري","Business Settings":"إعدادات النشاط","POS Settings":"إعدادات نقطة البيع","Receipt / Invoice":"الإيصال / الفاتورة","Inventory":"المخزون","Customers & Credit":"العملاء والائتمان","Purchases & Vendors":"المشتريات والموردون","All Settings":"كل الإعدادات","No records found.":"لا توجد سجلات.","Previous":"السابق","Next":"التالي","Name":"الاسم","Phone":"الهاتف","Address":"العنوان","Branch":"الفرع","Status":"الحالة","Actions":"الإجراءات","Active":"نشط","Inactive":"غير نشط","Thank you for shopping with us.":"شكراً لتسوقكم معنا.","Print 80mm receipt":"طباعة إيصال 80 مم","Walk-in Customer":"عميل نقدي","Import history":"سجل الاستيراد","Preview":"معاينة","Apply import":"تنفيذ الاستيراد","Valid":"صالح","Warnings":"تحذيرات","Errors":"أخطاء"}

def translate(value,language="en"):
    if language!="ar" or value is None:return value
    text=str(value);trim=text.strip();translated=AR.get(trim)
    if translated:return text.replace(trim,translated)
    # Longer UI sentences and server errors often contain a known label rather
    # than equalling it. Replace longest phrases first without touching markup.
    for source,target in sorted(AR.items(),key=lambda item:len(item[0]),reverse=True):
        if len(source)>=4:text=text.replace(source,target)
    return text

def localize_html(value,language):
    if language!="ar":return value
    value=re.sub(r">([^<>]+)<",lambda m:">"+translate(m.group(1),language)+"<",value)
    for attr in ("placeholder","title","aria-label"):
        value=re.sub(fr'({attr}=")([^\"]+)(")',lambda m:m.group(1)+translate(m.group(2),language)+m.group(3),value)
    return value
