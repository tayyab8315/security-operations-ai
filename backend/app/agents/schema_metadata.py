"""Read-only, admin-only metadata from the reviewed business catalog."""
from app.database.models import Role
from app.schema_catalog.service import load_catalog


def answer_metadata(role, operation, language, table=None, *, catalog=None):
    # Authorize before loading or disclosing any metadata.
    if role != Role.admin.value:
        return {"denial": True, "data": [], "final_answer": {
            "roman_urdu": "Database schema ki maloomat sirf administrator ke liye hai.",
            "urdu": "ڈیٹابیس کے اسکیما کی معلومات صرف منتظم کے لیے ہیں۔",
        }.get(language, "Database schema metadata is restricted to administrators.")}

    if operation not in ("table_count", "table_list", "column_list"):
        return {"data": [], "final_answer": "Please specify whether you need the table count, table list or visible columns."}
    catalog = catalog if catalog is not None else load_catalog()
    allowed = [name for name in catalog.table_names()
               if catalog.role_can_access_table(Role.admin, name)]
    if operation == "table_count":
        n = len(allowed)
        answer = {
            "roman_urdu": f"Reviewed database catalog mein {n} authorized tables hain.",
            "urdu": f"جائزہ شدہ ڈیٹابیس کیٹلاگ میں {n} مجاز ٹیبلز ہیں۔",
        }.get(language, f"The reviewed database catalog contains {n} authorized tables.")
        return {"final_answer": answer, "data": [{"authorized_table_count": n}]}
    if operation == "table_list":
        return {"final_answer": {
            "roman_urdu": "Ye reviewed database catalog ke authorized tables hain.",
            "urdu": "یہ جائزہ شدہ ڈیٹابیس کیٹلاگ کے مجاز ٹیبلز ہیں۔",
        }.get(language, "These are the authorized tables in the reviewed database catalog."),
                "data": [{"table_name": name} for name in allowed]}
    if table not in allowed:
        return {"data": [], "final_answer": {
            "roman_urdu": "Is naam ka authorized table reviewed catalog mein nahi mila.",
            "urdu": "اس نام کا مجاز ٹیبل کیٹلاگ میں نہیں ملا۔",
        }.get(language, "No authorized table with that name was found in the reviewed catalog.")}
    columns = catalog.visible_columns(Role.admin, table)
    return {"final_answer": {
        "roman_urdu": f"{table} ke authorized columns ye hain.",
        "urdu": f"{table} کے مجاز کالم یہ ہیں۔",
    }.get(language, f"These are the authorized columns of {table}."),
            "data": [{"column_name": col.name, "data_type": col.type} for col in columns]}
