from django.db import migrations


LEGACY_COLUMN_DEFAULTS = {
    "model_generation_error": ("", "''"),
    "model_generation_progress": (0, "0"),
    "model_generation_status": ("", "''"),
    "model_generation_task_id": ("", "''"),
}


def set_legacy_column_defaults(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return

    table_name = "store_product"
    with connection.cursor() as cursor:
        table_names = connection.introspection.table_names(cursor)
        if table_name not in table_names:
            return
        columns = {
            column.name
            for column in connection.introspection.get_table_description(
                cursor, table_name
            )
        }

    quoted_table = connection.ops.quote_name(table_name)
    for column_name, (default_value, sql_default) in LEGACY_COLUMN_DEFAULTS.items():
        if column_name not in columns:
            continue
        quoted_column = connection.ops.quote_name(column_name)
        schema_editor.execute(
            f"ALTER TABLE {quoted_table} ALTER COLUMN {quoted_column} "
            f"SET DEFAULT {sql_default}"
        )
        schema_editor.execute(
            f"UPDATE {quoted_table} SET {quoted_column} = %s "
            f"WHERE {quoted_column} IS NULL",
            [default_value],
        )


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0006_product_model_3d"),
    ]

    operations = [
        migrations.RunPython(
            set_legacy_column_defaults,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
